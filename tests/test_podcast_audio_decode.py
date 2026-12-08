from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
import importlib.util
import wave

from worker import editorial

class PodcastTranscriptionTests(TestCase):
    def test_optional_local_glossary_is_not_a_global_model_setting(self):
        speech=Mock(return_value=(iter([]),None))
        with patch.object(editorial,"_whisper_model",return_value=Mock(transcribe=speech)):
            with self.assertRaises(RuntimeError):
                editorial.transcribe(Path("source.mp4"),glossary="  João da Silva, LGPD; João da Silva ")
            self.assertEqual(speech.call_args.kwargs["initial_prompt"],"João da Silva, LGPD.")
            with self.assertRaises(RuntimeError):
                editorial.transcribe(Path("next.mp4"))
            self.assertNotIn("initial_prompt",speech.call_args.kwargs)

    @skipUnless(importlib.util.find_spec("faster_whisper"),"requires worker dependencies")
    def test_pinned_pyav_decodes_audio_without_fetching_model(self):
        from faster_whisper.audio import decode_audio
        with TemporaryDirectory() as directory:
            src=Path(directory)/"speech.wav"
            with wave.open(str(src),"wb") as sound:
                sound.setparams((1,2,16000,0,"NONE","not compressed"))
                sound.writeframes(b"\0\0"*16000)
            units=decode_audio(str(src),sampling_rate=16000)
            self.assertEqual(len(units),16000)
