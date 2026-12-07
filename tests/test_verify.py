import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from quantum_art.cli import main
from quantum_art.render import render_run
from quantum_art.utils import read_json, write_json


class VerificationTests(unittest.TestCase):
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

            check(0, "Verified artwork SHA-256")
            png = run / "artwork.png"
            png.write_bytes(b"altered")
            check(1, "Archived artwork SHA-256 mismatch")
            png.unlink()
            check(0, "Verified artwork SHA-256")
            spec_path = run / "render_spec.json"
            spec = read_json(spec_path)
            spec["canonical_artifact"]["sha256"] = "0" * 64
            write_json(spec_path, spec)
            check(1, "Reproduced artwork SHA-256 mismatch")
            write_json(run / "counts.json", {"counts": {"0": 4}})
            check(1, "Archived counts SHA-256 mismatch")
