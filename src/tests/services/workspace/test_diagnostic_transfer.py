"""用隔离账号验证诊断记录在题库导出、聊天副本、跨工作区迁移中的归属。"""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from deeptutor.multi_user.models import CurrentUser, UserScope
from deeptutor.multi_user.paths import get_account_path_service, user_context
from deeptutor.services.practice.diagnostics import DiagnosticStore
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.workspace import ContentWorkspaceService, WorkspaceError
from deeptutor.services.workspace.context import workspace_context
from deeptutor.services.workspace.data_migration import (
    export_data,
    export_path,
    migrate_data,
    preview,
)
from deeptutor.services.workspace.session_transfer import session_conflicts, transfer_sessions


def _start(path, name, entry_id=None):
    command = dict(action="start", request_id=f"private-{name}", lesson="paging", entry_id=entry_id)
    return DiagnosticStore(path).view(command=command)["current"]["run_id"]


def _read(path):
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        runs = {row[0]: row[1:] for row in conn.execute("SELECT * FROM diagnostic_runs")}
        edges = set(conn.execute("SELECT * FROM diagnostic_edges"))
        return runs, edges


def _bank(workspace):
    report = export_data(workspace, ["question_bank"])
    with zipfile.ZipFile(export_path(report["id"])) as archive:
        assert set(archive.namelist()) == {"manifest.json", "question_bank/records.json"}
        manifest = json.loads(archive.read("manifest.json"))
        raw = archive.read("question_bank/records.json")
        digest = manifest["sha256"]["question_bank"]["records.json"]
        assert hashlib.sha256(raw).hexdigest() == digest
        assert b"private-" not in raw
        records = json.loads(raw)
        for table in ("diagnostic_runs", "diagnostic_edges"):
            assert len(records[table]) == report["plan"]["question_bank_counts"][table]
        return records


class DiagnosticTransferTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("DEEPTUTOR_WORKSPACE_ROOT", None)
        user = CurrentUser("dx-test", "test", "admin", UserScope("admin", "dx-test", self.base))
        self.enterContext(user_context(user))
        self.enterContext(workspace_context())
        get_account_path_service().ensure_all_directories()
        self.dest = ContentWorkspaceService().create_workspace("转入")["workspace_id"]
        source = get_sqlite_session_store()
        self.source = source.db_path
        with workspace_context(self.dest):
            self.target = get_sqlite_session_store().db_path
        assert self.source != self.target
        assert all(p.resolve().is_relative_to(self.base) for p in (self.source, self.target))

        self.question = "页内偏移多少位？ /api/reading/1?dt_workspace=original"
        self.ids = {}
        for name in ("move", "keep"):
            sid = source._create_session_sync(name)["id"]
            if name == "move":
                self.selected = {sid}
            source._upsert_notebook_entries_sync(
                sid, [{"question_id": name, "question": self.question, "user_answer": "11"}]
            )
            with closing(sqlite3.connect(self.source)) as conn:
                entry = conn.execute("SELECT id FROM notebook_entries WHERE session_id=?", (sid,))
                entry_id = entry.fetchone()[0]
            self.ids[name] = _start(self.source, name, entry_id)
        with closing(sqlite3.connect(self.source)) as conn, conn:
            detached = conn.execute(
                "INSERT INTO notebook_entries(origin_type,origin_ref,question_id,question,"
                "created_at,updated_at) VALUES ('document_analysis','other','free','独立原题',1,1)"
            ).lastrowid
            conn.execute("INSERT INTO diagnostic_edges VALUES ('paging','offset','index')")
        self.ids["detached"] = _start(self.source, "detached", detached)
        self.ids["standalone"] = _start(self.source, "standalone")
        self.existing = _start(self.target, "target")
        self.answer = dict(
            action="answer", request_id="private-answer", run_id=self.ids["move"],
            revision=1, independent=True, answer="10",
        )
        self.current = DiagnosticStore(self.source).view(command=self.answer)["current"]

    def test_question_bank_is_explicit_scoped_and_sanitized(self):
        source, target = _bank(""), _bank(self.dest)
        runs = {r["run_id"]: r["state"] for r in source["diagnostic_runs"]}
        assert set(runs) == set(self.ids.values())
        for state in runs.values():
            assert not {"pending", "operations", "start_request", "request_id"} & state.keys()
        assert runs[self.ids["move"]]["source"] == self.question
        assert runs[self.ids["move"]]["attempts"] == self.current["attempts"]
        assert [r["run_id"] for r in target["diagnostic_runs"]] == [self.existing]
        added = dict(lesson="paging", prerequisite="offset", dependent="index")
        assert added in source["diagnostic_edges"] and added not in target["diagnostic_edges"]

    def test_chat_snapshot_omits_workspace_data(self):
        report = export_data("", ["chat"])
        snapshot = self.base / "snapshot.db"
        with zipfile.ZipFile(export_path(report["id"])) as archive:
            assert "question_bank/records.json" not in archive.namelist()
            raw = archive.read(f"sessions/{self.source.name}")
            for name in ("standalone", "detached"):
                assert self.ids[name].encode() not in raw
            snapshot.write_bytes(raw)
        runs, edges = _read(snapshot)
        assert set(runs) == {self.ids["move"], self.ids["keep"]}
        assert not edges
        assert ("paging", "offset", "index") in _read(self.source)[1]

    def test_move_preserves_full_state_and_only_selected_links(self):
        before, source_edges = _read(self.source)
        other, target_edges = _read(self.target)
        assert not preview("", self.dest, ["chat"], session_ids=self.selected)["blockers"]
        result = migrate_data("", self.dest, ["chat"], session_ids=self.selected)
        assert result["status"] == "completed"
        moved = self.ids["move"]
        other[moved] = before.pop(moved)
        assert _read(self.source) == (before, source_edges)
        assert _read(self.target) == (other, target_edges)
        target = DiagnosticStore(self.target)
        assert target.view(command=self.answer)["current"] == self.current
        next_answer = dict(self.answer, revision=2, request_id="private-again", answer="2,3")
        assert len(target.view(command=next_answer)["current"]["attempts"]) == 2

    def test_duplicate_run_blocked_in_preview_and_transfer(self):
        with closing(sqlite3.connect(self.target)) as conn, conn:
            conn.execute("UPDATE diagnostic_runs SET run_id=?", (self.ids["move"],))
        before = _read(self.source), _read(self.target)
        plan = preview("", self.dest, ["chat"], session_ids=self.selected)
        assert any("diagnostic_runs" in item for item in plan["blockers"])
        with self.assertRaisesRegex(WorkspaceError, "diagnostic_runs"):
            transfer_sessions(self.source, self.target, self.selected, self.dest)
        assert before == (_read(self.source), _read(self.target))

    def test_legacy_preview_and_export_do_not_create_tables(self):
        with closing(sqlite3.connect(self.target)) as conn, conn:
            conn.executescript("DROP TABLE diagnostic_runs; DROP TABLE diagnostic_edges;")
        assert not session_conflicts(self.source, self.target, self.selected)
        records = _bank(self.dest)
        assert records["diagnostic_runs"] == records["diagnostic_edges"] == []
        with closing(sqlite3.connect(self.target)) as conn:
            assert not conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'diagnostic_%'"
            ).fetchall()
        assert transfer_sessions(self.source, self.target, self.selected, self.dest) == 1
        assert set(_read(self.target)[0]) == {self.ids["move"]}

    def test_legacy_source_keeps_destination_diagnostics(self):
        with closing(sqlite3.connect(self.source)) as conn, conn:
            conn.executescript("DROP TABLE diagnostic_runs; DROP TABLE diagnostic_edges;")
        existing = _read(self.target)
        report = export_data("", ["chat"])
        with zipfile.ZipFile(export_path(report["id"])) as archive:
            assert f"sessions/{self.source.name}" in archive.namelist()
        assert not session_conflicts(self.source, self.target, self.selected)
        assert transfer_sessions(self.source, self.target, self.selected, self.dest) == 1
        assert _read(self.target) == existing
