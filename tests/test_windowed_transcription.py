"""Long MP4 transcription windows and safe timestamps at audio boundaries."""
from importlib.util import find_spec
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from worker import editorial


def phrase(start, end, text, *words):
    return NS(start=start, end=end, text=text,
              words=[NS(start=a, end=b, word=s) for a, b, s in words])


class WindowedTranscriptionTests(TestCase):
    def test_uses_bounded_audio_windows_and_shifts_words_without_duplicates(self):
        audio = NS(size=100)
        model = Mock()
        model.transcribe.side_effect = [
            (iter([phrase(118, 123, "Primeira frase.", (119, 120, "Primeira"), (120, 123, "frase."))]), None),
            (iter([phrase(6, 11, "Primeira frase."),  # duplicate has no new words
                   # Whisper puts the next words in a segment strictly before
                   # the current core boundary: retain only 124–130 s.
                   phrase(6, 18, "Primeira frase. Próxima frase.", (6, 8, "Primeira"),
                          (8, 11, "frase."), (12, 14, "Próxima"), (14, 18, "frase.")),
                   phrase(120, 123, "Outra ideia.")]), None),
            (iter([phrase(7, 11, "Outra ideia."), phrase(12, 15, "Final completo.")]), None),
        ]
        progress = Mock()
        with patch.object(editorial, "_whisper_model", return_value=model), \
                patch.object(editorial, "_read_audio_window", return_value=audio) as decode:
            segments = editorial.transcribe(Path("source.mp4"), duration=248, on_progress=progress)
        self.assertEqual([call.args[1:] for call in decode.call_args_list],
                         [(0, 128), (112, 248), (232, 248)])
        self.assertEqual([(s["start"], s["end"], s["text"]) for s in segments],
                         [(118, 123, "Primeira frase."), (124, 130, "Próxima frase."),
                          (232, 235, "Outra ideia."), (244, 247, "Final completo.")])
        self.assertEqual(segments[1]["words"],
                         [{"start":124,"end":126,"text":"Próxima"},{"start":126,"end":130,"text":"frase."}])
        self.assertEqual([c.args[0] for c in progress.call_args_list], [120/248, 240/248, 1])
        for call in model.transcribe.call_args_list:
            self.assertIs(call.args[0], audio)
            self.assertEqual(call.kwargs, dict(beam_size=3, vad_filter=True, word_timestamps=True, language="pt"))

    def test_silent_window_does_not_skip_later_speech(self):
        model = Mock()
        model.transcribe.return_value = (iter([phrase(9, 12, "Fala no fim.")]), None)
        with patch.object(editorial, "_whisper_model", return_value=model), \
                patch.object(editorial, "_read_audio_window", side_effect=[NS(size=0), NS(size=160000)]):
            result = editorial.transcribe(Path("source.mp4"), duration=130)
        self.assertEqual(result[0]["start"], 121)
        model.transcribe.assert_called_once()

    @skipUnless(shutil.which("ffmpeg") and find_spec("numpy"), "FFmpeg or NumPy not available")
    def test_real_48khz_aac_seek_decodes_only_requested_window(self):
        import numpy as np
        with TemporaryDirectory() as directory:
            original = Path(directory) / "synthetic.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                            "color=s=64x64:r=5", "-f", "lavfi", "-i",
                            "sine=frequency=440:sample_rate=48000", "-t", "5", "-c:v", "libx264",
                            "-c:a", "aac", str(original)], check=True, timeout=15)
            audio = editorial._read_audio_window(original, 1.375, 3.625)
        self.assertEqual(audio.dtype, np.float32)
        self.assertEqual(audio.size, 36_000)
        self.assertGreater(np.max(np.abs(audio)), 0.03)
