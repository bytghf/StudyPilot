"""单库写锁、任务日志与对外进度的离线回归。"""

import asyncio
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest

from fastapi import HTTPException

from deeptutor.api.routers.knowledge import _reserve_index_task
from deeptutor.knowledge.indexing_run import (
    IndexingBusyError,
    IndexingRun,
    _lease_is_held,
    acquire_index_lease,
    visible_run,
)
from deeptutor.knowledge.progress_tracker import visible_progress


class ReservationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="sp02-lease-")
        self.addCleanup(temp.cleanup)
        self.kb = Path(temp.name).resolve()
        self.progress = dict(task_id="kb_upload_A", stage="processing_file",
                             timestamp=datetime.now().isoformat(), message="任务 A")

    def reserve(self):
        return _reserve_index_task("llamaindex", self.kb)

    def test_queued_task_busy_before_dispatch_and_during_run(self):
        async def run(task_id):
            self.assertTrue(_lease_is_held(self.kb))
            async with IndexingRun(self.kb, [], action="upload", provider="llamaindex") as owner:
                self.assertEqual(visible_run(self.kb)["task_id"], task_id)
                with self.assertRaises(HTTPException) as rejected, self.reserve():
                    self.fail("不应受理第二个写请求")
                self.assertEqual(rejected.exception.status_code, 409)
                self.assertEqual(visible_run(self.kb)["state"], "running")
                owner.finish("completed")
            self.assertTrue(_lease_is_held(self.kb))

        with self.reserve() as bind:
            job = bind(run)
        with self.assertRaises(IndexingBusyError):
            acquire_index_lease(self.kb)
        asyncio.run(job(task_id="kb_upload_A"))
        self.assertFalse(_lease_is_held(self.kb))

    def test_cancellation_does_not_release_live_worker(self):
        held = []

        async def run(task_id):
            async with IndexingRun(self.kb, [], provider="llamaindex") as owner:
                owner.retain_worker()
                held.append(owner)
                raise asyncio.CancelledError()

        with self.reserve() as bind:
            job = bind(run)
        with self.assertRaises(asyncio.CancelledError):
            asyncio.run(job(task_id="kb_upload_A"))
        try:
            self.assertTrue(_lease_is_held(self.kb))
        finally:
            held[0].release_worker()
        self.assertFalse(_lease_is_held(self.kb))

    def test_rejected_staging_releases_lease(self):
        with self.assertRaises(ValueError), self.reserve():
            raise ValueError("暂存失败")
        self.assertFalse(_lease_is_held(self.kb))

    def test_only_interrupted_matching_owner_reports_error(self):
        with IndexingRun(self.kb, [], task_id="kb_upload_A", provider="llamaindex") as run:
            self.assertEqual(visible_progress(self.progress, self.kb), self.progress)
            journal = {**run.data, "pid": 9999999}
            run.finish("completed")
        snapshot = self.kb / ".indexing-run.json"
        snapshot.write_text(json.dumps(journal), encoding="utf8")
        self.assertEqual(visible_run(self.kb)["state"], "interrupted")
        result = visible_progress(self.progress, self.kb)
        self.assertEqual(result["stage"], "error")
        self.assertEqual(result["error_code"], "knowledge_task_interrupted")
        self.assertTrue(result["retryable"])
        self.assertIn("重建索引", result["message"])
        for other in [
            {**self.progress, "stage": "completed"}, {**self.progress, "task_id": "kb_upload_B"}
        ]:
            self.assertEqual(visible_progress(other, self.kb), other)

    def test_old_single_upload_id_requires_matching_time(self):
        with IndexingRun(self.kb, [], action="upload", provider="llamaindex") as run:
            journal = {**run.data, "pid": 9999999}
            run.finish("completed")
        (self.kb / ".indexing-run.json").write_text(json.dumps(journal), encoding="utf8")
        self.assertEqual(visible_progress(self.progress, self.kb)["stage"], "error")
        stale = {**self.progress, "timestamp": "2010-04-17T16:30:00"}
        self.assertEqual(visible_progress(stale, self.kb), stale)
