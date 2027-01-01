"""DeepSeek 本轮可见的分支问答、侧栏选文和按需课件片段。"""
import asyncio
from dataclasses import asdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile

from deeptutor.services.material_access import MaterialDenied, _contains_full_text
from deeptutor.services.session.material_context import (
    _history_sources, collect_documents, document_history_ids, resolve_reader_selection,
)
from deeptutor.services.session.source_inventory import load_source_user_messages
from .study_reader import CourseReader

GRANTS = Path(__file__).resolve().parents[5] / "data/launcher01/deepseek-courses.json"
_LOOKUP = re.compile(r"课件|讲义|原文|教材|幻灯片|老师.{0,5}(?:讲|说|写)|PDF|PPT|第\s*\d+\s*页", re.I)


def _approved(ref):
    # 授权只跟随这一台设备、知识库、相对文件名和原件版本。
    try:
        if GRANTS.resolve() != GRANTS or GRANTS.stat().st_size > 1024 * 1024:
            return False
        rows = json.loads(GRANTS.read_text("utf8"))
        return isinstance(rows, list) and [ref.kb, ref.filename, ref.sha256] in rows
    except (OSError, ValueError):
        return False


@lru_cache(maxsize=8)
def _pages(path, digest):
    """首次查阅后只在本机内存缓存。按内容摘要失效，后续不反复解析。"""
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise MaterialDenied()
    if path.suffix.lower() == ".pdf":
        import pymupdf
        with pymupdf.open(stream=raw, filetype="pdf") as pdf:
            return tuple(page.get_text(sort=True).strip() for page in pdf)
    from defusedxml.ElementTree import fromstring
    from io import BytesIO
    with ZipFile(BytesIO(raw)) as slides:
        names = sorted((name for name in slides.namelist()
                        if re.fullmatch(r"ppt/slides/slide\d+.xml", name)),
                       key=lambda name: int(re.search(r"\d+", name)[0]))
        return tuple("\n".join("".join(p.itertext()) for p in
                               fromstring(slides.read(name)).findall(".//{*}p")) for name in names)


@lru_cache(maxsize=8)
def _outline(path, digest):
    # 就地提取每页第一个短标题，作为检索片段的章节背景，不另发模型请求。
    titles = []
    for text in _pages(path, digest):
        title = next((s.strip() for s in text.splitlines()[:4]
                      if 3 <= len(s.strip()) <= 42 and not s.strip().isdigit()), "")
        titles.append(title)
    return tuple(titles)


def _search(originals, question):
    # 检索仅定位原文，不使用检索词给学生建立知识点档案。
    query = re.sub(r"课件|讲义|教材|原文|请问|怎么|为什么|解释|讲解|一下|什么|根据|老师|里的|关于", " ", question)
    parts = re.findall(r"[一-鿿]{2,}|[a-z0-9]{2,}", query.casefold()[:300])
    terms = {word[i:i+size] for word in parts if not word.isascii()
             for size in range(2, min(7, len(word))+1) for i in range(len(word)-size+1)}
    terms.update(word for word in parts if word.isascii())
    if not terms:
        return ""
    ranked = []
    for ref, path in originals.items():
        titles = _outline(path, ref.sha256)
        for page, text in enumerate(_pages(path, ref.sha256), 1):
            flat = " ".join(text.split())
            compact = flat.casefold().replace(" ", "")
            hits = [(len(term), compact.find(term), min(3, compact.count(term)))
                    for term in terms if term in compact]
            if not hits:
                continue
            # 长短语、重复命中和正文优先于目录中孤立的词。围绕最长命中取片段。
            size, pos, _ = max(hits, key=lambda v: (v[0], -v[1]))
            offsets = [i for i, ch in enumerate(flat) if ch != " "]
            start = max(0, offsets[min(pos, len(offsets)-1)] - 180)
            score = sum((n-1)**2 * (1 + .4*(freq-1)) for n, _, freq in hits)
            score *= .65 + .35 * min(len(compact)/240, 1)
            marker = f"第{page}页" if path.suffix.lower() == ".pdf" else "幻灯片片段"
            title = titles[page-1] if start else ""
            ranked.append((score, size, ref, page, f"{ref.filename} {marker} {title}：{flat[start:start+720]}"))
    if not ranked:
        return ""
    ranked.sort(key=lambda row: row[0], reverse=True)
    top, longest, best_ref, best_page, _ = ranked[0]
    # 同一概念跨相邻两页展开时，优先保留连续正文，压低远处目录或提纲的权重。
    def relevant(score, length, ref, page):
        adjacent = ref == best_ref and abs(page - best_page) == 1
        return score >= top * (.50 if adjacent else .70) and length >= min(longest, 3)
    return "\n".join(line for score, size, ref, page, line in ranked[:5]
                     if relevant(score, size, ref, page))


def course(payload, question, previous=None):
    selected = payload.get("kb_document_scope")
    explicit = bool(selected)
    if not selected:
        # 未限定文件的普通提问沿用按需参考。单份课件不走关键词匹配。
        if not payload.get("knowledge_bases") or re.search(r"(不用|不要|无需).{0,4}(查|参考|翻|课件)", question):
            return None, "", False, None
        explicit = bool(_LOOKUP.search(question))
        reuse = bool(previous and previous.get("materialSources") and
                     re.search(r"^(那|这|它|为什么|继续|再|刚才|前面|这里|举个|换个|还有|所以)", question.strip()))
        if not explicit and not reuse:
            return None, "", False, None
    documents = collect_documents(payload, chat=True)
    if not documents or not documents[0] or not all(map(_approved, documents[0])):
        if not explicit:
            return None, "", False, None
        raise RuntimeError("当前版本尚未获准供 DeepSeek 阅读。请使用 course_access.py 授权相应文件，或取消资料限定。")
    originals, _, metadata = documents
    scope = metadata.get("kb_document_scope")
    if selected and not scope:
        raise MaterialDenied()
    if scope:
        if len(originals) != 1:
            raise MaterialDenied()
        ((ref, path),) = originals.items()
        selection = (selected or {}).get("selection")
        if selection:
            if selection.get("kind") != "text" or re.search(r"第\s*\d+\s*页", question):
                raise RuntimeError("仅支持已确认的文字选区，请勿同时指定其他页码或图片。")
            text, _, _ = resolve_reader_selection(documents, scope, selection)
            return documents, "当前限定选文：" + text[:6000], True, None
        reader = CourseReader(_pages(path, ref.sha256), lambda: _approved(ref) and documents[1]())
        return documents, f"当前限定资料：{ref.filename}\n" + reader.overview(), False, reader

    if not explicit and previous.get("kbDocumentScope") == scope:
        background = "仅参考已核对来源的上一轮讨论，不推测课件原文。"
    else:
        background = _search(originals, question)
    if not background:
        background = "本次未找到相关课件片段，不推测原文。"
    return documents, "课件背景（非全文，不足时说明）：\n" + background, False, None


def transcript(path, allowed, budget, *, course_chat=False):
    pairs = []
    for i, user in enumerate(path):
        if user["role"] != "user" or str(user["id"]) not in allowed:
            continue
        if course_chat and not (user.get("metadata") or {}).get("study_deepseek"):
            continue
        reply = path[i+1] if i+1 < len(path) else {}
        request = "学生：" + user["content"][:3000]
        if reply.get("role") == "assistant" and reply.get("content"):
            pairs.append(request + "\n老师：" + reply["content"][:5000])
        elif course_chat:
            # 停止生成后仍保留同一分支的学生要求，不重放中途停止的回答。
            pairs.append(request + "\n（该轮无完整回答）")
    if course_chat and pairs:
        # 避免长篇讲解挤掉最初的任务，给起始要求单独留出空间。
        first = pairs[0].split("\n老师：", 1)[0]
        if sum(len(p) + 2 for p in pairs) > budget:
            return first + "\n…\n" + _recent(pairs[1:], budget - len(first) - 3)
    return _recent(pairs, budget)


def _recent(pairs, budget):
    kept = []
    for pair in reversed(pairs):
        if len(pair) + 2 > budget:
            break
        kept.append(pair)
        budget -= len(pair) + 2
    return "\n\n".join(reversed(kept))


async def build(store, payload, session, question, parent, explicit, side):
    metadata = {}
    records = []
    documents = None
    reader = None
    isolated = False
    if not explicit and parent is None:
        last = await store.get_last_message(session)
        parent = last["id"] if last else None
    users = await load_source_user_messages(store, session, parent) if parent is not None and not side else []
    if side:
        from deeptutor.services.session.side_passage import resolve_passage
        if (not side.get("quoted_message_id") or side.get("selected_text")
                or payload.get("kb_document_scope") or payload.get("knowledge_bases")):
            raise MaterialDenied()
        records = [dict(item) for item in payload.get("attachments", [])]
        anchor, documents, quote, allowed = await resolve_passage(store, side, records, session)
        metadata.update(study_passage=anchor, side_chat=True)
        if documents and not all(map(_approved, documents[0])):
            raise MaterialDenied()
        main = "\n".join(("学生：" if m["role"] == "user" else "老师：") + m["content"]
                         for m in side["conversation_messages"] if m["role"] in ("user", "assistant"))
        background = "主对话背景：\n" + main[-11000:] + "\n重点解释选文：" + quote
    else:
        previous = (users[-1].get("metadata") or {}).get("request_snapshot") if users else None
        documents, background, isolated, reader = await asyncio.to_thread(course, payload, question, previous)
    originals = documents[0] if documents else {}
    scope = documents[2].get("kb_document_scope") if documents else None
    snapshot = {"materialSources": [asdict(ref) for ref in originals], "materialUnresolved": False,
                "knowledgeBases": sorted({ref.kb for ref in originals}), "capability": "chat"}
    if scope:
        snapshot["kbDocumentScope"] = payload.get("kb_document_scope") or scope
    if not side:
        metadata["request_snapshot"] = snapshot
    history = ""
    if parent is not None and not isolated:
        path = await store.get_messages_for_context(session, parent)
        if not side:
            if scope:
                allowed = document_history_ids(users, documents, scope)
            else:
                allowed = set()
                for row in users:
                    meta = row.get("metadata") or {}
                    snap = meta.get("request_snapshot") or {}
                    if (row.get("attachments") or meta.get("side_chat") or snap.get("kbDocumentScope")
                            or snap.get("materialUnresolved") is not False
                            or snap.get("capability") not in (None, "", "chat")):
                        continue
                    refs = _history_sources(row, set(originals))
                    if refs is not None and refs.issubset(set(originals)):
                        allowed.add(str(row["id"]))
        history = transcript(path, allowed, 11000 if side else 16000, course_chat=reader is not None)
    context = background + ("\n当前分支的近期问答：\n" + history if history else "")
    if documents:
        if not all(map(_approved, originals)) or not await asyncio.to_thread(documents[1]):
            raise MaterialDenied()
        for path in originals.values():
            if path.suffix.lower() == ".pdf" and await asyncio.to_thread(_contains_full_text, path, [context]):
                raise MaterialDenied()
    if len(context) > 27000:
        raise RuntimeError("背景超过可用范围，请缩短选文后重试。")
    return context, metadata, records, reader
