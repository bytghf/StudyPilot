"""真题目录、封存、校对与纸质导出。文件只在选择的工作区内处理。"""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.datastructures import UploadFile

from deeptutor.services.practice import paper_backtest, paper_results
from deeptutor.services.practice.paper_compose import compose_fresh
from deeptutor.services.practice.papers import PaperStore, example
from deeptutor.services.practice.storage import ReviewConflict
from deeptutor.services.session import get_sqlite_session_store


router = APIRouter(prefix="/papers")
_NO_CACHE = {"Cache-Control": "private, no-store"}
Subject = Literal["408", "math1", "math2"]
Mode = Literal["real", "sample"]
Year = Annotated[int, Query(ge=1980, le=2100)]
PaperId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class PaperBase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class PaperIdentity(PaperBase):
    edition: int = Field(1, ge=1, le=999)
    subject: Subject
    year: int = Field(ge=1980, le=2100)
    mode: Mode
    id: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    revision: int | None = Field(None, ge=1)


class PaperSeal(PaperIdentity):
    sealed: bool


class PaperItem(PaperBase):
    number: str = Field(min_length=1, max_length=20)
    kind: Label
    points: float = Field(gt=0, le=150, multiple_of=0.5)
    chapter: Label
    topic: Label
    question: str = Field(min_length=1, max_length=6000)
    answer: str = Field("", max_length=6000)
    explanation: str = Field("", max_length=6000)
    page: int = Field(ge=1, le=9999)


class PaperDraft(PaperIdentity):
    title: str = Field(min_length=1, max_length=120)
    structure: str = Field(min_length=1, max_length=60)
    items: list[PaperItem] = Field(min_length=1, max_length=200)


async def _call(response: Response, fn, *args, **kwargs):
    response.headers.update(_NO_CACHE)
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc), headers=_NO_CACHE) from None
    except LookupError as exc:
        raise HTTPException(404, str(exc), headers=_NO_CACHE) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc), headers=_NO_CACHE) from None


async def _store():
    return await asyncio.to_thread(PaperStore, get_sqlite_session_store().db_path)


PUBLIC_YEARS = (2009, 2010, 2011, 2012, 2013, 2014, 2015)


@router.get("")
async def paper_catalog(response: Response):
    data = await _call(response, (await _store()).catalog)
    return {**data, "public_years": PUBLIC_YEARS}


@router.get("/public-408")
async def public_outline(year: Year, response: Response):
    """只读用户选中的那一年，封存校验先于打开本地资源。"""
    if year not in PUBLIC_YEARS:
        raise HTTPException(404, "该年份暂未提供结构标注。", headers=_NO_CACHE)
    store = await _store()
    key = ("408", year, "real")
    version = await _call(response, store.preview_version, *key)
    from importlib.resources import files

    resource = files("deeptutor.services.practice") / "paper_data" / f"history408-{year}.json"
    data = await asyncio.to_thread(resource.read_bytes)
    draft = PaperDraft.model_validate_json(data)
    if (draft.subject, draft.year, draft.mode) != key:
        raise HTTPException(422, "公开卷标注与年份不符。", headers=_NO_CACHE)
    if await _call(response, store.preview_version, *key) != version:
        raise HTTPException(409, "目录已变化，请重新选择。", headers=_NO_CACHE)
    return draft.model_dump(exclude_none=True)


@router.get("/example")
async def paper_example(subject: Subject, year: Year, response: Response):
    store = await _store()
    await _call(response, store.preview_version, subject, year, "sample")
    return await _call(response, example, subject, year)


@router.post("/seal")
async def mark_sealed(change: PaperSeal, response: Response):
    return await _call(response, (await _store()).seal, **change.model_dump())


@router.post("/save")
async def save_paper(draft: PaperDraft, response: Response):
    return await _call(response, (await _store()).save, **draft.model_dump())


@router.post("/preview")
async def preview_file(
    request: Request, response: Response, subject: Subject, year: Year, mode: Mode,
    edition: int = Query(1, ge=1, le=999),
):
    # 上传先查目录，再解析 multipart。封存卷连预览提取器也不能进入。
    store = await _store()
    key = (subject, year, mode, edition)
    version = await _call(response, store.preview_version, *key)
    from deeptutor.services.practice.paper_import import MAX_BYTES, preview_paper

    size = request.headers.get("content-length", "")
    if not size.isdecimal() or len(size) > 10 or int(size) > MAX_BYTES + 65536:
        raise HTTPException(413, "请上传不超过 10 MiB 的文件。", headers=_NO_CACHE)
    async with request.form(max_files=1, max_fields=0) as form:
        upload = form.get("file")
        if not isinstance(upload, UploadFile) or not upload.filename:
            raise HTTPException(422, "请选择一个试卷文件。", headers=_NO_CACHE)
        content = await upload.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise HTTPException(413, "试卷不能超过 10 MiB。", headers=_NO_CACHE)
        result = await _call(response, preview_paper, upload.filename, content)
    if await _call(response, store.preview_version, *key) != version:
        raise HTTPException(409, "预览期间卷库已更新，请刷新后重试。", headers=_NO_CACHE)
    return result


class PaperPlan(PaperBase):
    subject: Subject
    mode: Mode
    structure: str = Field(min_length=1, max_length=60)
    year: int = Field(ge=1980, le=2100)
    k: int = Field(ge=1, le=30)


@router.get("/backtests")
async def plans(response: Response):
    return await _call(response, paper_backtest.list_plans, await _store())


@router.post("/backtests/freeze")
async def freeze_plan(payload: PaperPlan, response: Response):
    return await _call(response, paper_backtest.freeze, await _store(), **payload.model_dump())


@router.post("/backtests/{plan_id}/evaluate")
async def evaluate_plan(plan_id: PaperId, response: Response):
    return await _call(response, paper_backtest.evaluate, await _store(), plan_id)


class PaperComposition(PaperBase):
    subject: Subject
    prefer_questions: bool = Field(False, strict=True)
    include_sections: bool = Field(False, strict=True)
    year: int = Field(ge=1980, le=2100)
    edition: int = Field(1, ge=1, le=999)
    difficulty: Literal["basic", "standard", "challenge"] = "standard"
    focus: Literal["fullmath", "adaptive", "full408", "mixed", "paging", "arq", "integral"]
    basic: int = Field(ge=0, le=40)
    applied: int = Field(ge=0, le=15)


@router.post("/compose")
async def compose_paper(settings: PaperComposition, response: Response):
    store = await _store()
    key = (settings.subject, settings.year, "sample", settings.edition)
    if await _call(response, store.preview_version, *key) is not None:
        raise HTTPException(409, "这个编号已有原创卷，请刷新目录后生成下一套。", headers=_NO_CACHE)
    if settings.focus == "full408":
        await _call(response, store.preview_version, "408", 2010, "real")
    options = settings.model_dump(exclude={"edition", "prefer_questions", "include_sections"})
    if settings.include_sections and not settings.prefer_questions:
        raise HTTPException(422, "请先启用按疑问组卷。", headers=_NO_CACHE)
    if settings.prefer_questions:
        if settings.focus not in ("full408", "fullmath"):
            raise HTTPException(422, "提问记录只用于整卷。", headers=_NO_CACHE)
        from deeptutor.services.practice.question_memory import profile as question_profile
        from deeptutor.services.workspace.context import current_workspace_id

        memory = await _call(response, question_profile, get_sqlite_session_store().db_path,
                             current_workspace_id())
        options["question_topics"] = memory["topics"]
        if settings.include_sections:
            from deeptutor.services.practice.study_sections import section_signals

            group = "408" if settings.subject == "408" else "math"
            options["question_topics"] = memory["topics"] + await _call(response, section_signals, group)
    if settings.focus == "adaptive":
        from deeptutor.services.practice.diagnostics import DiagnosticStore
        profile = await _call(response, DiagnosticStore(get_sqlite_session_store().db_path).view)
        options["profile"] = profile["lessons"]
    result = await _call(response, compose_fresh, store, **options)
    if settings.edition > 1:
        draft = result["draft"]
        draft.update(edition=settings.edition, title=draft["title"] + f" · 第 {settings.edition} 套")
    if settings.focus == "full408":
        await _call(response, store.preview_version, "408", 2010, "real")
    if await _call(response, store.preview_version, *key) is not None:
        raise HTTPException(409, "该年份目录已变化，请重新选择。", headers=_NO_CACHE)
    return result


class PaperScoreKey(PaperBase):
    revision: int = Field(ge=1)
    attempt_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")


class PaperScore(PaperScoreKey):
    scores: list[Annotated[float, Field(ge=0, le=150, multiple_of=0.5)] | None] = Field(
        min_length=1, max_length=200
    )


class PaperRemedy(PaperScoreKey):
    index: int = Field(ge=0, lt=200)
    lesson: Literal["paging", "arq", "integral"]


@router.get("/{paper_id}/scores")
async def read_results(paper_id: PaperId, response: Response, revision: int = Query(ge=1)):
    return await _call(response, paper_results.history, await _store(), paper_id, revision)


@router.post("/{paper_id}/scores")
async def add_result(paper_id: PaperId, body: PaperScore, response: Response):
    return await _call(
        response, paper_results.record_score, await _store(), paper_id, **body.model_dump()
    )


@router.post("/{paper_id}/remedy")
async def open_drill(paper_id: PaperId, body: PaperRemedy, response: Response):
    db = get_sqlite_session_store().db_path
    return await _call(
        response, paper_results.start_diagnosis, await _store(), db, paper_id, **body.model_dump()
    )


@router.get("/{paper_id}")
async def read_paper(paper_id: PaperId, response: Response):
    return await _call(response, (await _store()).detail, paper_id)


@router.get("/{paper_id}/print", response_class=Response)
async def print_paper(paper_id: PaperId, response: Response, solutions: bool = False):
    store = await _store()
    paper = await _call(response, store.detail, paper_id)
    if any("【考点摘要，非原题】" in q["question"] for q in paper["items"]):
        raise HTTPException(422, "仅含结构摘要，请使用原卷或先补齐真实题干。", headers=_NO_CACHE)
    if not paper["items"]:
        raise HTTPException(422, "请先补录题目。", headers=_NO_CACHE)
    try:
        from deeptutor.services.practice.paper_print import render_paper
        pdf = await _call(response, render_paper, paper, solutions=solutions)
    except (ImportError, RuntimeError) as exc:
        raise HTTPException(503, "本机 PDF 排版组件或字体不可用，请检查安装。", headers=_NO_CACHE) from exc
    await _call(response, store.check_version, paper_id, paper["revision"])
    kind = "solutions" if solutions else "paper"
    name = f"StudyPilot-{paper['subject']}-{paper['year']}-{kind}.pdf"
    return Response(
        pdf, media_type="application/pdf",
        headers={**_NO_CACHE, "Content-Disposition": f'attachment; filename="{name}"'},
    )
