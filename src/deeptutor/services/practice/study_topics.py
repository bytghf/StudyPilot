"""知识点语义和提问性质由模型决定，本地只验证范围、格式和写入条件。"""
from __future__ import annotations

import asyncio
from contextlib import closing
import json
import logging
from pathlib import Path
import re
import sqlite3

from . import subject_files
from .question_signals import _UNSAFE
from .question_memory import _preferences
from .subject_recall import preference

_log = logging.getLogger(__name__)


def valid_topic(name):
    return (isinstance(name, str) and name == name.strip() and len(name) <= 32
            and re.fullmatch(r"[\w\u4e00-\u9fff][\w .·+()（）/\-、与]*", name) is not None
            and not _UNSAFE.search(name.casefold()))


def parse(raw):
    if not isinstance(raw, str) or len(raw) > 512:
        return None
    try:
        data = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
    except ValueError:
        return None
    if not isinstance(data, dict) or set(data) != {"subject", "topic", "kind"}:
        return None
    if (data["subject"] not in ("408", "math", "other")
            or data["kind"] not in ("question", "confused", "mistake", "resolved")
            or not valid_topic(data["topic"])):
        return None
    return data


def _exchange(db, wid, session, leaf, signal=None):
    """发送前和写入前分别核验。禁用、删除、切换科目和用户标记均优先。"""
    from .study_memory import _read
    location = subject_files._location(db, wid)
    if not location:
        return
    state = json.loads(_read(location[0] / "记忆进度.json", "{}"))
    mode = "rw" if signal else "ro"
    with closing(sqlite3.connect(Path(db).absolute().as_uri() + "?mode=" + mode, uri=True, timeout=2)) as c, c:
        c.execute("BEGIN IMMEDIATE" if signal else "BEGIN")
        enabled, after = _preferences(c, wid)
        if not enabled or not preference(c, wid):
            return
        row = c.execute("""
            SELECT u.id, substr(u.content,1,1200), substr(a.content,1,600),
                   json_array_length(u.metadata_json,'$.request_snapshot.materialSources')
            FROM messages a JOIN messages u ON u.id=a.parent_message_id
            JOIN sessions s ON s.id=u.session_id
            WHERE a.id=? AND a.session_id=? AND u.session_id=a.session_id
              AND a.role='assistant' AND u.role='user' AND u.id>?
              AND json_extract(a.metadata_json,'$.study_deepseek')=1
              AND json_extract(u.metadata_json,'$.study_topic')=1
              AND json_extract(u.metadata_json,'$.study_memory')=1
              AND s.deleted_at IS NULL AND json_extract(s.preferences_json,'$.workspace_id')=?
              AND COALESCE(json_extract(s.preferences_json,'$.archived'),0)=0
              AND NOT EXISTS(SELECT 1 FROM question_memory WHERE message_id=u.id)
        """, (leaf, session, max(after or 0, state.get("after", 0)), wid)).fetchone()
        if not row:
            return
        mid, question, answer, course = row
        if signal is None:
            return "学生：" + question + "\n答疑开头（仅作指代背景）：" + answer
        c.execute("INSERT INTO question_memory(message_id,subject,topic,kind) VALUES(?,?,?,?)",
                  (mid, signal["subject"], signal["topic"], signal["kind"]))
        # 不从课件或选区提取题名。普通问答保留原有本机短题展示。
        label = not course and subject_files.question_label(question, {}, None, signal)
        c.execute("INSERT OR IGNORE INTO subject_question(message_id,label) VALUES(?,?)",
                  (mid, "source" if label else ""))
    subject_files.sync(db)


async def identify(args):
    from deeptutor.services.session.turns.deepseek_study import answer
    try:
        prompt = await asyncio.to_thread(_exchange, *args)
        if not prompt:
            return
        raw = await answer(prompt, identify=True)
        signal = parse(raw)
        if signal:
            await asyncio.to_thread(_exchange, *args, signal)
    except Exception:
        _log.warning("本轮知识点识别未完成，未使用本地猜测。")
