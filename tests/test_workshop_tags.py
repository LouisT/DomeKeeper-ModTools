"""Check the Steam tag-only flow with a fake binding and no Steam login."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class WorkshopTagTests(unittest.TestCase):
    # Run the tag update checks in a disposable Godot project with a fake Steam client
    @unittest.skipUnless(shutil.which("godot"), "stock Godot is not installed")
    def test_mock_never_submits_during_preview_or_failed_validation(self):
        with tempfile.TemporaryDirectory() as work:
            project = Path(work)
            (project / "project.godot").write_text("config_version=5\n")
            shutil.copy2(ROOT / "tools/workshop_tags.gd", project)
            shutil.copy2(ROOT / "tests/fixtures/workshop_tags.gd", project / "probe.gd")
            result = subprocess.run(["godot", "--headless", "--path", work, "--script", "res://probe.gd",
                                     "--log-file", str(project / "test.log")],
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("Workshop tags mock PASS", result.stdout)
