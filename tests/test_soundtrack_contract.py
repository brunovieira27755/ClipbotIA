"""API and compatibility contract tests for clip-relative soundtrack settings."""
import unittest
from pydantic import ValidationError
from app.projects import NewProject, SoundtrackSettings
from worker import studio

class SoundtrackContractTests(unittest.TestCase):
    def test_valid_window_rejects_invalid_payloads(self):
        ok = SoundtrackSettings(start_seconds=10, end_seconds=12, volume_percent=25, fade_in_seconds=2)
        self.assertEqual(ok.start_seconds, 10)
        for settings in ({"start_seconds": True}, {"start_seconds": 90}, {"start_seconds": -1},
                         {"start_seconds": 10, "end_seconds": 10}, {"end_seconds": 91},
                         {"end_seconds": 0}, {"end_seconds": 1.5},
                         {"volume_percent": 51}, {"fade_out_seconds": -1}, {"fade_in_seconds": 6}):
            with self.subTest(settings=settings), self.assertRaises(ValidationError):
                SoundtrackSettings.model_validate(settings)

    def test_music_upload_required_only_for_explicit_options(self):
        self.assertIsNone(NewProject(title="Old project", studio_settings={}).studio_settings.soundtrack)
        with self.assertRaises(ValidationError):
            NewProject(title="No music", studio_settings={"soundtrack": {}})
        self.assertEqual(NewProject(title="With music", music_bytes=100,
                                   studio_settings={"soundtrack": {}}).studio_settings.soundtrack.volume_percent, 12)

    def test_legacy_clipping_fades_and_safe_bounds(self):
        legacy = studio.soundtrack_window(None, 80)
        self.assertEqual(studio.soundtrack_filter(1, legacy), "[1:a:0]volume=0.12[bed]")
        short = studio.soundtrack_window({"start_seconds": 72, "end_seconds": 90,
                                          "fade_out_seconds": 5}, 75.5)
        self.assertEqual((short["start_seconds"], short["end_seconds"], short["fade_out_seconds"]), (72,75.5,1.75))
        self.assertIsNone(studio.soundtrack_window({"start_seconds": 88}, 71))
        self.assertIsNone(studio.soundtrack_window({"volume_percent": 0}, 71))
        with self.assertRaises(ValueError):
            studio.soundtrack_window({"start_seconds": "1;attack", "end_seconds": 4}, 5)
