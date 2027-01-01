"""跨专栏只在本机汇总学情，不读取题卷、会话正文或附件。"""
from contextlib import closing
import sqlite3
import time

from deeptutor.services.workspace import get_content_workspace_service, WorkspaceError
from deeptutor.services.workspace.context import workspace_context, current_workspace_id
from deeptutor.services.path_service import get_path_service

from .question_memory import _visible
from .subject_files import current as current_topics


def _topics(wid, now):
    with workspace_context(wid) as scope:
        if scope.archived:
            return []
        db = get_path_service().get_chat_history_db()
        if not db.exists():
            return []
        if db.is_symlink() or not db.resolve().is_relative_to(scope.content_root.resolve()):
            raise WorkspaceError("专栏数据位置异常。")
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            conn.row_factory = sqlite3.Row
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='question_memory'").fetchone():
                return []
            return current_topics(db, wid, _visible(conn, wid), now)


def section_signals(group=None):
    """总览只返回计数，组卷只返回同学科的未处理线索。普通工作区永不参与跨栏读取。"""
    current = current_workspace_id()
    result = []
    now = time.time()
    for row in get_content_workspace_service()._catalog():
        wid = row["workspace_id"]
        if row["kind"] != "workspace" or not row.get("study_group") or row.get("archived"):
            continue
        if group and (wid == current or row["study_group"] != group):
            continue
        try:
            topics = _topics(wid, now)
        except (WorkspaceError, sqlite3.Error, OSError):
            if group:
                raise ValueError("部分专栏暂时无法读取。请检查专栏或关闭跨栏汇总后重试。") from None
            result.append(dict(id=wid, unavailable=True))
            continue
        if group:
            result.extend({k: item[k] for k in ("subject", "topic", "status", "priority", "updated_at")}
                          for item in topics if item["subject"] == group and item["priority"])
        else:
            result.append(dict(id=wid, topics=len(topics),
                               attention=sum(item["priority"] > 0 for item in topics),
                               updated=max((item["updated_at"] for item in topics), default=None)))
    return result
