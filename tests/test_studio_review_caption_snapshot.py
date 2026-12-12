"""Review preserves the effective style across the second worker invocation."""
from contextlib import ExitStack
import importlib
import os
from unittest import TestCase
from unittest.mock import patch

from worker import editorial, studio

with patch.dict(os.environ, {"SUPABASE_URL": "https://example.invalid",
                             "SUPABASE_SERVICE_ROLE_KEY": "fixture-only"}):
    runner = importlib.import_module("worker.runner")


class ReviewCaptionSnapshotTests(TestCase):
    def test_waiting_review_keeps_style_and_does_not_debit_twice(self):
        settings = {"caption": "adaptive", "instruction": "Abertura completa.",
                    "focus": "podcast", "profile": "Entrevistas", "review_first": True}
        job = {"id": "job", "project_id": "project", "user_id": "owner", "requested_clips": 1}
        segments = [{"start": 0, "end": 80, "text": "A conversa começa aqui."}]
        approved = None
        preference = "dynamic"
        held = []
        rendered = []
        operations = []

        def table(name, where):
            if name == "projects":
                return [{"source_path": "owner/project/source.mp4", "studio_settings": settings}]
            if name == "studio_edit_plans":
                self.assertEqual(where["user_id"], "eq.owner")
                return [{"approved": approved, "transcript": segments}] if approved else []
            self.assertEqual(name, "video_outputs")
            self.assertEqual(where["user_id"], "eq.owner")
            self.assertEqual(where["editorial_report->>focus"], "eq.podcast")
            self.assertEqual(where["editorial_report->>profile"], "eq.Entrevistas")
            operations.append("lookup")
            return [{"editorial_feedback": {"next_caption": preference}}]

        def rpc(name, args):
            operations.append(name)
            if name == "studio_hold_for_review":
                held.append(args["p_candidates"])
            if name == "studio_resume_plan":
                return True
            if name == "complete_editorial_job":
                return {"status": "completed"}

        def render(_source, _lower, _music, dest, clip, _segments, effective, *_):
            rendered.append((effective["caption"], clip["start"], clip["end"]))
            dest.write_bytes(b"fixture")

        with ExitStack() as mock:
            for module, name, kwargs in [
                (runner, "table", {"side_effect": table}),
                (runner, "rpc", {"side_effect": rpc}),
                (runner, "update", {"return_value": [{}]}),
                (runner, "download_storage", {}),
                (runner, "duration", {"return_value": 82}),
                (runner, "request", {}),
                (editorial, "transcribe", {"return_value": segments}),
                (editorial, "select_contextual_clips", {"return_value": segments}),
                (studio, "direct", {"return_value": (segments, "local")}),
                (studio, "research_sources", {"return_value": {}}),
                (studio, "probe_source", {"return_value": {}}),
                (studio, "render", {"side_effect": render}),
            ]:
                mock.enter_context(patch.object(module, name, **kwargs))

            runner.process(job)
            self.assertEqual(held[0][0].get("effective_caption"), "dynamic")
            self.assertEqual(settings["caption"], "adaptive")
            self.assertEqual(operations, ["reserve_job_minutes", "lookup", "studio_hold_for_review"])
            # Preserve a manual trim and simulate newer feedback from another cut.
            approved = [held[0][0] | {"start": 1, "end": 78}]
            preference = "clean"
            operations.clear()
            runner.process(job)
            self.assertEqual(operations, ["studio_resume_plan", "complete_editorial_job"])
            self.assertEqual(rendered[-1], ("dynamic", 1, 78))

            approved = None
            runner.process(job | {"id": "new"})
            self.assertEqual(held[-1][0]["effective_caption"], "clean")

            # Legacy plans had no snapshot. Keep the previous fallback.
            approved = [{"start": 1, "end": 78, "director": "local"}]
            runner.process(job)
            self.assertEqual(rendered[-1], ("clean", 1, 78))

            settings["caption"] = "classic"
            approved = [held[0][0]]
            runner.process(job)
            self.assertEqual(rendered[-1], ("classic", 0, 80))
