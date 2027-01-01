"""按明确选择导出当前工作区题库与逐次记录，独立于会话和文件备份。"""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from deeptutor.services.workspace.models import WorkspaceError

# 使用显式字段，防止新增的消息、附件路径或其他内部字段进入可读明细。
_COLUMNS = {
    "notebook_entries": (
        "id origin_type question_id source question question_type options_json correct_answer "
        "user_answer explanation difficulty result is_correct resolved assessment_type "
        "mastery_path_id knowledge_point_id created_at updated_at"
    ),
    "notebook_answer_history": "history_id entry_id request_id recorded_at snapshot_json",
    "assessment_attempts": (
        "attempt_id notebook_entry_id question_id source assessment_type result mastery_path_id "
        "knowledge_point_id occurred_at assessment_json"
    ),
    "practice_review_state": (
        "entry_id is_mistake first_wrong_at due_at interval_days ease streak lapses "
        "review_count last_review_at version"
    ),
    "practice_review_events": "entry_id request_id rating answer reviewed_at outcome_json",
    "diagnostic_runs": "run_id entry_id lesson revision state_json created_at updated_at",
    "diagnostic_edges": "lesson prerequisite dependent",
}
_ATTEMPT_FIELDS = (
    "question", "question_type", "options", "correct_answer", "user_answer", "image_count",
    "result", "initial_result", "hints_used", "response_time", "independent", "legacy", "attempt_count",
)
_DETAILS = {
    "snapshot_json": ("snapshot", _ATTEMPT_FIELDS),
    "assessment_json": ("assessment", _ATTEMPT_FIELDS),
    "outcome_json": ("outcome", (
        "is_mistake", "correct", "rating", "self_report", "mastered", "due_at",
        "interval_days", "ease", "streak", "lapses", "review_count", "last_review_at", "version",
    )),
    "options_json": ("options", None),
    "state_json": ("state", None),
}


def _study_record(value):
    """题库明细仅展示学习记录，不公开待答题的答案、命题种子与重试标识。"""
    if isinstance(value, list):
        return [_study_record(item) for item in value]
    if isinstance(value, dict):
        return {
            key: _study_record(item)
            for key, item in value.items()
            if key not in {"pending", "operations", "start_request", "request_id"}
        }
    return value


def _visible_fields(row: sqlite3.Row) -> dict:
    record = dict(row)
    for source, (name, fields) in _DETAILS.items():
        if source not in record:
            continue
        try:
            value = json.loads(record.pop(source) or "{}")
        except (ValueError, TypeError) as exc:
            raise WorkspaceError("题库记录格式异常，未完成导出。请先检查原始记录。") from exc
        if not isinstance(value, dict):
            raise WorkspaceError("题库记录格式异常，未完成导出。请先检查原始记录。")
        if source == "state_json":
            value = _study_record(value)
        record[name] = value if fields is None else {k: value[k] for k in fields if k in value}
    return record


def export_records(database: Path, target: Path) -> dict[str, int]:
    """读取一致的只读快照。按行输出，旧库不存在的逐次记录保留为空。"""
    if database.is_symlink() or not database.is_file():
        raise WorkspaceError("当前工作区没有可供导出的本机题库。")
    target.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "notebook_entries" not in tables:
            raise WorkspaceError("当前工作区没有可供导出的本机题库。")
        with target.open("x", encoding="utf-8", newline="\n") as output:
            output.write('{"version":1')
            for table, fields in _COLUMNS.items():
                counts[table] = 0
                output.write(f',\n  "{table}": [')
                if table in tables:
                    columns = {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}
                    names = ", ".join(k for k in fields.split() if k in columns)
                    for row in conn.execute(f'SELECT {names} FROM "{table}" ORDER BY rowid'):  # nosec B608 - 仅固定字段
                        output.write(",\n    " if counts[table] else "\n    ")
                        json.dump(_visible_fields(row), output, ensure_ascii=False, allow_nan=False)
                        counts[table] += 1
                output.write("\n  ]")
            output.write("\n}\n")
    return counts
