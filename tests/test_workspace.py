"""Exercise the public Make commands in an isolated tooling checkout."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]


class WorkspaceTests(unittest.TestCase):
    # Create a disposable tooling checkout for each test
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # A space in the checkout path exercises quoting in the Make recipes
        self.workspace = Path(temp.name) / "tooling workspace"
        self.workspace.mkdir()
        shutil.copy2(ROOT / "Makefile", self.workspace)
        shutil.copytree(ROOT / "tools", self.workspace / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "templates", self.workspace / "templates")
        self.mods = self.workspace / "mods"

    # Run Make from either checkout and include its output when the exit status is unexpected
    def make(self, *args, directory=None, success=True):
        env = os.environ.copy()
        # Clear inherited Make and mod settings so each invocation selects its own target
        for key in ("MOD", "NAMESPACE", "MAKEFLAGS", "GAME_PROJECT", "CHANGE_NOTE", "MOD_ARGS", "COUNT", "SMOKE", "FIXTURE_NOTE"):
            env.pop(key, None)
        result = subprocess.run(["make", *args], cwd=directory or self.workspace, env=env,
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode == 0, success, result.stdout)
        return result.stdout

    # Check that template creation makes an independent repository and protects existing files
    def test_template_owns_its_repository_and_preserves_existing_files(self):
        self.make("template", "MOD=DomeKeeper-newmod", "NAMESPACE=ModAuthor")
        mod = self.mods / "DomeKeeper-newmod"
        # Git can find an enclosing repository so compare the resolved top level with the mod folder
        repo = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=mod, text=True)
        self.assertEqual(Path(repo.strip()).resolve(), mod.resolve())
        manifest = json.loads((mod / "src/manifest.json").read_text())
        self.assertEqual((manifest["namespace"], manifest["name"]), ("ModAuthor", "newmod"))
        self.assertEqual(manifest["extra"]["godot"]["tags"], ["v5"])
        # Use an edited listing to detect accidental replacement on a second template run
        (mod / "workshop/item.vdf").write_text("my edited listing")
        self.make("template", "MOD=DomeKeeper-newmod", success=False)
        self.assertEqual((mod / "workshop/item.vdf").read_text(), "my edited listing")
        # A parent path or a missing mod name must fail before creating another directory
        self.make("template", "MOD=../OtherMod", success=False)
        self.make("template", success=False)
        self.assertFalse((self.workspace / "OtherMod").exists())

    # Build two mods and verify that packaging, Workshop staging and sync use the selected one
    def test_packaging_sync_and_workshop_use_the_selected_checkout(self):
        first = self.mods / "DomeKeeper-first"
        second = self.mods / "DomeKeeper-second"
        self.make("template", "MOD=DomeKeeper-first")
        # A sole mod is the default
        self.make("package")
        first_archive = first / "dist/DomeKeeper-first-0.1.0.zip"
        original = first_archive.read_bytes()
        # Adding a second manifest makes an unqualified selection ambiguous
        self.make("template", "MOD=DomeKeeper-second", "NAMESPACE=OtherAuthor")
        self.assertIn("Select a mod", self.make("package", success=False))
        self.make("prepare", "MOD=DomeKeeper-missing", success=False)
        self.assertFalse((second / "dist").exists())

        (second / "src/content.txt").write_text("second mod asset")
        # The included Makefile also works in a workspace path containing spaces
        self.make("package", directory=second)
        self.make("prepare", "MOD=DomeKeeper-second", "CHANGE_NOTE=Second mod release")
        workshop = second / "dist/workshop"
        zip_name = "OtherAuthor-second-0.1.0.zip"
        # The Workshop payload should contain exactly the archive named by the second manifest
        self.assertEqual([p.name for p in (workshop / "content").iterdir()], [zip_name])
        with ZipFile(workshop / "content" / zip_name) as archive:
            prefix = "mods-unpacked/OtherAuthor-second/"
            # Check the complete set of loader paths so extra files also fail the test
            self.assertEqual(set(archive.namelist()), {prefix + name for name in
                             ("content.txt", "manifest.json", "mod_main.gd")})
            manifest = json.loads(archive.read(prefix + "manifest.json"))
            self.assertEqual(manifest["extra"]["godot"]["tags"], ["v5"])
            self.assertEqual(archive.read(prefix + "content.txt"), b"second mod asset")
        self.assertTrue((second / "dist" / zip_name).is_file())
        self.assertIn("Second mod release", (workshop / "item.vdf").read_text())
        self.assertEqual((workshop / "preview.png").read_bytes(), (second / "workshop/preview.png").read_bytes())
        # Compare the first archive byte for byte after staging the second mod
        self.assertEqual(first_archive.read_bytes(), original)
        self.assertFalse((first / "dist/workshop").exists())

        # Place the fake recovery outside the tooling checkout to exercise the public sync command
        recovery = self.workspace.parent / "game recovery"
        recovery.mkdir()
        (recovery / "project.godot").touch()
        self.make("sync", "MOD=DomeKeeper-second", f"GAME_PROJECT={recovery}")
        unpacked = recovery / "mods-unpacked"
        self.assertEqual([p.name for p in unpacked.iterdir()], ["OtherAuthor-second"])
        self.assertEqual((unpacked / "OtherAuthor-second/content.txt").read_text(), "second mod asset")


    # Check mod argument forwarding, preview player limits and the default roster size
    def test_preview_and_smoke_forward_mod_arguments_without_tooling_knowing_their_names(self):
        self.make("template", "MOD=DomeKeeper-options")
        options = self.mods / "DomeKeeper-options/tests/smoke_options.py"
        # Use a temporary mod hook to report parsed arguments before the game starts
        options.write_text(r"""import os

# Register a flag known only to this fixture
def add_arguments(parser):
    parser.add_argument("--caption")

# Report both Make variables and parsed flags without starting an editor
def game_arguments(parser, args):
    note = os.environ.get("FIXTURE_NOTE", "")
    parser.exit(0, f"probe: {args.test} | {args.players} | {note} | {args.caption}\n")
""")
        # Pass spaces through both Make variables and quoted mod arguments
        preview = self.make("preview", "MOD=DomeKeeper-options", "COUNT=3", "--",
                            "FIXTURE_NOTE=custom value", "MOD_ARGS=--caption 'two words'")
        self.assertIn("probe: preview | 3 | custom value | two words", preview)
        # Verify the solo override and the default two-player preview independently
        solo = self.make("preview", "MOD=DomeKeeper-options", "COUNT=1", "MOD_ARGS=--keepers assessor")
        self.assertIn("probe: preview | 1 |", solo)
        self.assertIn("probe: preview | 2 |", self.make("preview", "MOD=DomeKeeper-options"))
        # Reject counts just outside the local preview range
        for count in (0, 5):
            with self.subTest(count=count):
                self.make("preview", "MOD=DomeKeeper-options", f"COUNT={count}", success=False)
        # Reject mismatched solo rosters and one-player counts on automated smoke runs
        self.make("preview", "MOD=DomeKeeper-options", "COUNT=1", "MOD_ARGS=--keepers engineer assessor", success=False)
        self.make("smoke", "MOD=DomeKeeper-options", "MOD_ARGS=--players 1", success=False)
        smoke = self.make("smoke", "MOD=DomeKeeper-options", "--",
                          "FIXTURE_NOTE=another value", "MOD_ARGS=--caption 'local run'")
        self.assertIn("probe: local | 2 | another value | local run", smoke)
        # Surface malformed quoting as a launcher argument error
        invalid = self.make("preview", "MOD=DomeKeeper-options",
                            "MOD_ARGS=--caption 'unclosed", success=False)
        self.assertIn("invalid MOD_ARGS", invalid)


if __name__ == "__main__":
    unittest.main()
