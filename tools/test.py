"""Run the selected mod's standalone suite in a disposable Godot project."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mod import GAME_MOD, MOD_ROOT, SOURCE
from toolchain import editor_command


# Keep generated imports and logs out of the checkout on every supported platform
def main():
    with tempfile.TemporaryDirectory() as work:
        project = Path(work)
        shutil.copytree(SOURCE, project / GAME_MOD)
        probe = GAME_MOD / "tests/core.gd"
        shutil.copytree(MOD_ROOT / "tests", project / probe.parent)
        (project / "project.godot").write_text("config_version=5\n")
        # Run the probe by its Godot resource path and propagate its exit status
        return subprocess.run([editor_command(), "--headless", "--log-file", project / "test.log",
                               "--path", project, "--script", f"res://{probe.as_posix()}"]).returncode


if __name__ == "__main__":
    sys.exit(main())
