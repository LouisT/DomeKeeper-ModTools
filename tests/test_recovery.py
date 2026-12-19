"""Check Steam discovery and the setup to smoke handoff in disposable projects."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import recovery
import workspace


# Model the game files GDRE must produce before the custom editor can import them
def recovered_files(project):
    # Create only the mod-enabled game resources required by the smoke runner
    for name in recovery.PROJECT_FILES:
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


# Model an editor import which writes its caches without changing the recovered source files
def editor_cache(project):
    cache = project / ".godot"
    (cache / "editor").mkdir(parents=True)
    (cache / "editor/filesystem_cache8").touch()
    (cache / "global_script_class_cache.cfg").touch()
    (cache / "imported").mkdir()


class RecoveryTests(unittest.TestCase):
    # Isolate each Steam library and recovery from the installed game
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    # Verify that a one-player preview uses native solo settings and restores the project on exit
    def test_solo_preview_uses_one_keeper_and_restores_editor_settings(self):
        project = self.root / "game"
        recovered_files(project)
        editor_cache(project)
        settings = project / "addons/dome_editor_ext/dome_editor_conf.tres"
        original = "nmb_of_players = 1\nmultiplayer_mode = 1\n"
        settings.write_text(original)
        mod = self.root / "mod"
        (mod / "tests").mkdir(parents=True)
        archive = mod / "preview.zip"
        archive.touch()
        # Point the launcher at a disposable mod archive and imported project
        package = SimpleNamespace(MOD_ID="Test-Preview", MOD_ROOT=mod, package_path=lambda _: archive)
        with patch.dict(sys.modules, mod=package), patch.object(workspace, "GAME_PROJECT", project):
            import smoke

        # Inspect the launch arguments and temporary editor settings before cleanup runs
        def launch(command, cwd):
            self.assertEqual(cwd, project)
            self.assertIn("--dk-keepers=keeper2", command)
            self.assertIn("--dk-players=1", command)
            self.assertNotIn("--quit-after", command)
            active = settings.read_text()
            self.assertIn("nmb_of_players = 0", active)
            self.assertIn("multiplayer_mode = 0", active)
            self.assertIn('p1_keeper = "keeper2"', active)
            return Mock(**{"wait.return_value": 0, "poll.return_value": 0})

        # Exercise the mixed roster fixture with the same inputs Make exports for a solo preview
        (mod / "tests/smoke_options.py").write_text('MIXED_GAME_SCENARIOS = ("preview",)\n')
        with patch.object(sys, "argv", ["smoke.py", "preview"]), \
                patch.dict(os.environ, COUNT="1", MOD_ARGS="--keepers assessor"), \
                patch.object(subprocess, "Popen", side_effect=launch) as editor, self.assertRaises(SystemExit) as exit:
            smoke.main()
        self.assertEqual(exit.exception.code, 0)
        editor.assert_called_once()
        # Check that the editor file is restored and both temporary files are gone
        self.assertEqual(settings.read_text(), original)
        self.assertFalse((project / "override.cfg").exists())
        self.assertFalse((project / ".domekeeper-smoke.lock").exists())

    # Find a pack inside a macOS application in a secondary Steam library
    def test_discovery_and_explicit_pack(self):
        steam = self.root / "Steam/steamapps"
        library = self.root / "Game library"
        steam.mkdir(parents=True)
        # Model the nested library entry Steam uses for a second installation path
        (steam / "libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n "1"\n {{\n "path" "{library}"\n }}\n}}')
        pack = library / "steamapps/common/Dome Keeper/Game.app/Contents/Resources/Dome Keeper.pck"
        pack.parent.mkdir(parents=True)
        pack.touch()
        # Discover the pack first and then exercise explicit paths with Steam still available
        with patch.object(recovery, "steam_roots", return_value=[steam.parent]), patch.dict(os.environ, GAME_PCK=""):
            self.assertEqual(recovery.game_pack(), pack)
            other = self.root / "custom.pck"
            other.touch()
            with patch.dict(os.environ, GAME_PCK=str(other)):
                self.assertEqual(recovery.game_pack(), other)
            with patch.dict(os.environ, GAME_PCK=str(self.root / "missing.pck")), self.assertRaisesRegex(ValueError, "GAME_PCK"):
                recovery.game_pack()

    # Allow a private project inside the workspace while rejecting mod sources and ancestor directories
    def test_project_location(self):
        root = self.root / "tooling"
        default = root / ".local/game-project"
        with patch.object(workspace, "WORKSPACE", root), patch.object(workspace, "DEFAULT_GAME_PROJECT", default):
            self.assertEqual(workspace.recovery_path(default), default)
            self.assertEqual(workspace.recovery_path(self.root / "external"), self.root / "external")
            # Exercise both source directories and paths that contain the tooling checkout
            for unsafe in (root, root / "mods/mod", root / ".local/tools", self.root):
                with self.subTest(path=unsafe), self.assertRaises(ValueError):
                    workspace.recovery_path(unsafe)

    # A fresh recovery becomes visible only after import and is reused without the game pack on later runs
    def test_generate_once(self):
        target = self.root / "game project"
        target.mkdir()
        pack = self.root / "Dome Keeper.pck"
        pack.touch()

        # Exercise the actual GDRE and Godot argument lists without requiring an installed game
        def run(command, check):
            self.assertTrue(check)
            self.assertIn("--headless", command)
            # Make each fake tool write its outputs exactly where setup requested them
            if f"--recover={pack}" in command:
                recovered_files(Path(command[-1].removeprefix("--output=")))
            else:
                self.assertEqual(command[-1], "--import")
                staged = Path(command[command.index("--path") + 1])
                self.assertFalse(recovery.imported_project(target))
                editor_cache(staged)

        # Remove the pack before the second setup to detect unnecessary recovery or import
        with patch.dict(os.environ, GAME_PCK=str(pack)), patch.object(subprocess, "run", side_effect=run) as execute:
            recovery.prepare_project(target)
            self.assertTrue(recovery.imported_project(target))
            pack.unlink()
            recovery.prepare_project(target)
            self.assertEqual(execute.call_count, 2)

    # Preserve an existing external recovery and import it without locating the original package
    def test_existing_recovery(self):
        target = self.root / "external"
        recovered_files(target)
        user_file = target / "local-edits.gd"
        user_file.write_text("extends Node")
        # Simulate one editor import and fail immediately if setup tries to recover again
        with patch.object(recovery, "game_pack", side_effect=AssertionError), patch.object(subprocess, "run") as execute:
            # Populate only the cache for the project passed to the editor
            execute.side_effect = lambda command, check: editor_cache(Path(command[command.index("--path") + 1]))
            recovery.prepare_project(target)
        execute.assert_called_once()
        self.assertTrue(recovery.imported_project(target))
        self.assertEqual(user_file.read_text(), "extends Node")

    # Reject an editor run that exits successfully without writing the import cache
    def test_incomplete_import_can_be_retried(self):
        target = self.root / "game"

        # Produce the recovered resources but leave the editor import unfinished
        def incomplete_run(command, check):
            if command[-1].startswith("--output="):
                recovered_files(Path(command[-1].removeprefix("--output=")))

        # Keep an incomplete import private until the entire project is ready to use
        with patch.object(recovery, "game_pack", return_value=self.root / "game.pck"), patch.object(subprocess, "run", side_effect=incomplete_run):
            with self.assertRaisesRegex(ValueError, "did not finish importing"):
                recovery.prepare_project(target)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob(".dk-recovery-*")), [])

    # A failed recovery must leave the destination available for retry and preserve unrelated files
    def test_failed_recovery_and_occupied_destination(self):
        target = self.root / "external"
        failure = subprocess.CalledProcessError(1, "gdre")
        # Stop GDRE before it produces a recovery and check that setup removes its temporary output
        with patch.object(recovery, "game_pack", return_value=self.root / "game.pck"), patch.object(subprocess, "run", side_effect=failure):
            with self.assertRaises(subprocess.CalledProcessError):
                recovery.prepare_project(target)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob(".dk-recovery-*")), [])
        target.mkdir()
        (target / "notes").write_text("keep")
        with self.assertRaisesRegex(ValueError, "overwrite"):
            recovery.prepare_project(target)
        self.assertEqual((target / "notes").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
