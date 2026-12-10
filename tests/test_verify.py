import contextlib
import io
import tempfile
import unittest
from unittest import mock

from PIL import Image
from pathlib import Path

from quantum_art.cli import main
from quantum_art.render import render_run, verify_run
from quantum_art.utils import read_json, write_json


class VerificationTests(unittest.TestCase):
    def test_interrupted_first_render_resumes(self):
        for interruption in ("preview", "render_spec.json", "artwork_preview.png", "manifest"):
            with self.subTest(interruption=interruption), tempfile.TemporaryDirectory() as temp:
                run = Path(temp)
                write_json(run / "manifest.json", {"confirmed_hardware": True})
                write_json(run / "counts.json", {"counts": {"0": 1, "1": 3}})
                original_link = Path.hardlink_to

                def interrupt_link(target, source):
                    if target.name == interruption:
                        raise OSError("interrupted")
                    original_link(target, source)

                if interruption == "preview":
                    fault = mock.patch.object(Image.Image, "resize", side_effect=OSError("interrupted"))
                elif interruption == "manifest":
                    fault = mock.patch("quantum_art.render.update_manifest", side_effect=OSError("interrupted"))
                else:
                    fault = mock.patch.object(Path, "hardlink_to", interrupt_link)
                with fault, self.assertRaisesRegex(OSError, "interrupted"):
                    render_run(run, size=96, preview_size=32)
                self.assertNotIn("status", read_json(run / "manifest.json"))
                existing = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in run.iterdir()
                            if p.name in {"artwork.png", "artwork_preview.png", "render_spec.json"}}
                if interruption == "preview":
                    self.assertFalse(existing)
                else:
                    with self.assertRaisesRegex(ValueError, "conflicting artwork.png"):
                        render_run(run, size=64, preview_size=32)
                result = render_run(run, size=96, preview_size=32)
                for path, original in existing.items():
                    self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), original)
                manifest = read_json(run / "manifest.json")
                self.assertEqual(manifest["status"], "artwork_rendered")
                self.assertEqual(verify_run(run), manifest["artifact_hashes"]["artwork.png"])
                self.assertEqual(result["render_spec"], read_json(run / "render_spec.json"))

    def test_replay_and_mismatches_leave_files_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            write_json(run / "manifest.json", {"confirmed_hardware": True})
            write_json(run / "counts.json", {"counts": {"0": 1, "1": 3}})
            render_run(run, size=96, preview_size=32)

            def snapshot():
                return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in run.iterdir()}

            def check(expected_status, message):
                before = snapshot()
                output = io.StringIO()
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                    self.assertEqual(main(["verify", str(run)]), expected_status)
                self.assertIn(message, output.getvalue())
                self.assertEqual(before, snapshot())

            before = snapshot()
            with self.assertRaisesRegex(FileExistsError, "verify"):
                render_run(run, size=64, preview_size=16)
            self.assertEqual(before, snapshot())
            check(0, "Verified artwork SHA-256")
            png = run / "artwork.png"
            png.write_bytes(b"altered")
            check(1, "Archived artwork SHA-256 mismatch")
            png.unlink()
            before = snapshot()
            with self.assertRaisesRegex(FileExistsError, "render_spec.json"):
                render_run(run)
            self.assertEqual(before, snapshot())
            check(0, "Verified artwork SHA-256")
            spec_path = run / "render_spec.json"
            spec = read_json(spec_path)
            spec["canonical_artifact"]["sha256"] = "0" * 64
            write_json(spec_path, spec)
            check(1, "Reproduced artwork SHA-256 mismatch")
            write_json(run / "counts.json", {"counts": {"0": 4}})
            check(1, "Archived counts SHA-256 mismatch")
