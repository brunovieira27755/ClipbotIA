from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from worker import editorial


class WhisperReuseTests(TestCase):
    def setUp(self):
        editorial._whisper_model.cache_clear()
        self.addCleanup(editorial._whisper_model.cache_clear)

    def test_two_jobs_share_weights_but_not_content_or_timestamps(self):
        model = Mock()
        model.transcribe.side_effect = [
            (iter([SimpleNamespace(start=0, end=2, text="primeira gravação")]), None),
            (iter([SimpleNamespace(start=5, end=7, text="outra gravação")]), None),
        ]
        factory = Mock(return_value=model)
        with patch.dict("sys.modules", {"faster_whisper": SimpleNamespace(WhisperModel=factory)}):
            first = editorial.transcribe(Path("first.mp4"))
            second = editorial.transcribe(Path("second.mp4"))
        self.assertEqual(factory.call_count, 1)
        self.assertEqual(model.transcribe.call_count, 2)
        self.assertEqual(first[0]["text"], "primeira gravação")
        self.assertEqual(second[0]["text"], "outra gravação")
        self.assertEqual((first[0]["start"], second[0]["start"]), (0, 5))
        for call in model.transcribe.call_args_list:
            self.assertEqual(call.kwargs, dict(beam_size=3, vad_filter=True, word_timestamps=True, language="pt"))
