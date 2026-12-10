"""Offline service-boundary tests for the worker's transactional transitions."""
import importlib
import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

with patch.dict(os.environ, {
    "SUPABASE_URL": "https://example.invalid", "SUPABASE_SERVICE_ROLE_KEY": "fixture-only",
}):
    runner = importlib.import_module("worker.runner")

JOB = {"id": "job", "project_id": "project", "user_id": "testuser", "requested_clips": 2}


class WorkerRecoveryTests(unittest.TestCase):
    def test_worker_reports_only_a_safe_category_and_one_rpc(self):
        with patch.object(runner, "rpc", return_value={"status": "failed"}) as rpc:
            runner.record_failure(JOB, RuntimeError("fixture private transcript"))
            rpc.assert_called_once_with(
                "record_editorial_job_failure", {"p_job_id": "job", "p_failure": "processing"}
            )

    def test_sweep_continues_when_stale_job_sweep_fails_without_logging_error_payload(self):
        output = io.StringIO()
        with redirect_stdout(output), patch.object(
            runner, "rpc", side_effect=[RuntimeError("fixture private data"), 2, None]
        ) as rpc:
            runner.recover_jobs()
        self.assertEqual(
            [call.args for call in rpc.call_args_list],
            [("fail_stale_edit_jobs", {}), ("repair_editorial_job_refunds", {}), ("studio_expire_plans", {})],
        )
        self.assertNotIn("fixture private data", output.getvalue())

    def test_failed_second_upload_never_publishes_output_rows(self):
        editorial = self.fixture_editorial()
        with self.external_boundaries(editorial, [b"ok", RuntimeError("interrupted")]) as mocks:
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                runner.process(JOB)
        self.assertEqual([call.args[0] for call in mocks.rpc.call_args_list], ["reserve_job_minutes"])
        self.assertEqual([call.args[0] for call in mocks.table.call_args_list], ["projects"])

    def test_completed_job_publishes_whole_batch_via_rpc(self):
        editorial = self.fixture_editorial()
        with self.external_boundaries(editorial, [b"ok", b"ok"]) as mocks:
            runner.process(JOB)
        _, complete = mocks.rpc.call_args_list
        self.assertEqual(complete.args[0], "complete_editorial_job")
        self.assertEqual(
            complete.args[1], {
                "p_job_id": "job",
                "p_outputs": [
                    {"storage_path": "testuser/project/job/cut_1.mp4", "duration_seconds": 80},
                    {"storage_path": "testuser/project/job/cut_2.mp4", "duration_seconds": 80},
                ],
            },
        )
        self.assertEqual([call.args[0] for call in mocks.table.call_args_list], ["projects"])
        editorial.select_contextual_clips.assert_called_once_with([], 200, 2, 80, use_gpt=True)

    def test_ten_cuts_commit_once_with_sequential_paths_and_progress(self):
        from worker import editorial as real_editorial
        editorial = self.fixture_editorial()
        editorial.select_contextual_clips = real_editorial.select_contextual_clips
        def transcribe(path, model, *, duration, on_progress):
            for fraction in (0.01, 0.1, 0.11, 0.5, 1):
                on_progress(fraction)
            self.assertEqual(duration, 1200)
            return [{"start": 120*i, "end": 120*i+80, "text": "Uma passagem completa."}
                    for i in range(10)]
        editorial.transcribe.side_effect = transcribe
        with self.external_boundaries(editorial, [b"ok"] * 10) as mocks, \
                patch.object(runner, "duration", return_value=1200), \
                patch.dict(os.environ, {"RABBIT_GPT_ENABLED": "0"}):
            runner.process(JOB | {"requested_clips": 10})
        self.assertEqual(mocks.request.call_count, 10)
        self.assertEqual([c.args[0] for c in mocks.rpc.call_args_list],
                         ["reserve_job_minutes", "complete_editorial_job"])
        outputs = mocks.rpc.call_args.args[1]["p_outputs"]
        self.assertEqual([c["storage_path"] for c in outputs],
                         [f"testuser/project/job/cut_{i}.mp4" for i in range(1, 11)])
        updates = [c.args[2]["progress"] for c in mocks.update.call_args_list if "progress" in c.args[2]]
        self.assertEqual(updates[:6], [15, 16, 17, 24, 34, 35])
        self.assertEqual(updates[-1], 95)

    @staticmethod
    def fixture_editorial():
        return SimpleNamespace(
            write_srt=Mock(),
            render_clip=Mock(side_effect=lambda _, dest, *args: Path(dest).write_bytes(b"fixture")),
            transcribe=Mock(return_value=[]),
            select_contextual_clips=Mock(return_value=[{"start": 0, "end": 80}, {"start": 98, "end": 178}]),
        )

    @staticmethod
    def external_boundaries(editorial, storage_responses):
        from contextlib import contextmanager, ExitStack

        @contextmanager
        def run():
            with ExitStack() as stack:
                stack.enter_context(patch.dict(sys.modules, {"worker.editorial": editorial}))
                for name, spec in {
                    "download_storage": {},
                    "duration": {"return_value": 200},
                    "table": {"return_value": [{"source_path": "testuser/project/source.mp4"}]},
                    "update": {"return_value": [{}]},
                    "request": {"side_effect": storage_responses},
                    "rpc": {"side_effect": [{"status": "reserved"}, {"status": "completed"}]},
                }.items():
                    stack.enter_context(patch.object(runner, name, **spec))
                yield SimpleNamespace(rpc=runner.rpc, table=runner.table,
                                      request=runner.request, update=runner.update)

        return run()


if __name__ == "__main__":
    unittest.main()
