"""Isolated media preparation for the one-off buyer smoke. No network or money."""
from contextlib import ExitStack
import hashlib
import importlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from media_uploads import PART_BUCKET, PART_BYTES, SINGLE_OBJECT_BYTES, storage_objects


FIXTURE_BYTES = 50_500_000
SOURCE_KEY = "10000000-0000-4000-8000-000000000000/20000000-0000-4000-8000-000000000000/source.mp4"


def build_fixture(path):
    """Use an ISO-BMFF free box to hit the multipart boundary without inflating encoding time."""
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=640x360:rate=24", "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000", "-t", "82", "-c:v", "libx264",
         "-threads", "2", "-preset", "ultrafast", "-crf", "30", "-c:a", "aac",
         "-movflags", "+faststart", str(path)], check=True, timeout=55,
    )
    need = FIXTURE_BYTES - path.stat().st_size
    if need < 8:
        raise AssertionError("Synthetic MP4 is too large to pad to the test boundary")
    with path.open("ab") as out:
        out.write(struct.pack(">I4s", need, b"free"))
        out.truncate(FIXTURE_BYTES)


@skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class InfinitePayStudioFixtureTests(TestCase):
    def test_valid_multipart_fixture_reassembles_and_decodes(self):
        with patch.dict(os.environ, {"SUPABASE_URL": "https://fixture.invalid",
                                     "SUPABASE_SERVICE_ROLE_KEY": "fixture-local-only"}):
            runner = importlib.import_module("worker.runner")
        with TemporaryDirectory() as tmp, ExitStack() as cleanup:
            base = Path(tmp)
            source = base / "buyer-fixture.mp4"
            result = base / "reassembled.mp4"
            build_fixture(source)
            self.assertGreater(source.stat().st_size, SINGLE_OBJECT_BYTES)
            parts = storage_objects(runner.BUCKET_IN, SOURCE_KEY, source.stat().st_size)
            self.assertEqual(parts, [
                (PART_BUCKET, SOURCE_KEY + "/part-0", PART_BYTES),
                (PART_BUCKET, SOURCE_KEY + "/part-1", FIXTURE_BYTES-PART_BYTES),
            ])
            lookup = {}
            with source.open("rb") as fp:
                for bucket, key, size in parts:
                    file = base / key.rsplit("/", 1)[-1]
                    with file.open("wb") as out:
                        todo = size
                        while todo:
                            chunk = fp.read(min(todo, 1024 * 1024))
                            self.assertTrue(chunk)
                            out.write(chunk)
                            todo -= len(chunk)
                    lookup[f"/storage/v1/object/{bucket}/{key}"] = file

            # Exercise the real worker's byte validations with local files.
            from urllib.parse import urlsplit

            def urlopen(req, timeout):
                return lookup[urlsplit(req.full_url).path].open("rb")

            mock = cleanup.enter_context(patch.object(runner, "urlopen", side_effect=urlopen))
            runner.download_storage(SOURCE_KEY, result, declared_size=FIXTURE_BYTES)
            self.assertEqual(mock.call_count, 2)
            self.assertEqual(result.stat().st_size, FIXTURE_BYTES)
            with source.open("rb") as left, result.open("rb") as right:
                self.assertEqual(hashlib.file_digest(left, "sha256").digest(),
                                 hashlib.file_digest(right, "sha256").digest())
            self.assertAlmostEqual(runner.duration(result), 82, places=1)
            subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-ss", "80", "-i",
                 str(result), "-t", "1", "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
                check=True, timeout=20,
            )
            with lookup[f"/storage/v1/object/{PART_BUCKET}/{SOURCE_KEY}/part-1"].open("r+b") as file:
                file.truncate(FIXTURE_BYTES-PART_BYTES-1)
            with self.assertRaises(runner.EditFailure):
                runner.download_storage(SOURCE_KEY, result, declared_size=FIXTURE_BYTES)
