"""Sync or package the mod-owned source tree. Run from any directory."""
import argparse
import json
import os
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from workspace import GAME_PROJECT, recovery_path, selected_mod

MOD_ROOT = selected_mod()
SOURCE = MOD_ROOT / "src"
MANIFEST = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
# Validate manifest components before using them in local directories or archive entries
if not all(re.fullmatch(r"[A-Za-z0-9_]+", MANIFEST[field]) for field in ("namespace", "name")):
    raise ValueError("The manifest namespace and name must be valid Mod Loader identifiers.")
MOD_ID = f"{MANIFEST['namespace']}-{MANIFEST['name']}"
VERSION = MANIFEST["version_number"]
# Require a three-part version with an optional suffix before using it in the ZIP name
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.+-]+)?", VERSION):
    raise ValueError("Invalid release version in src/manifest.json.")
GAME_MOD = Path("mods-unpacked") / MOD_ID


# List mod resources in stable order so local sync and release packages contain the same files
def mod_files():
    files = []
    for directory, folders, names in os.walk(SOURCE):
        # Prune hidden directories and Python caches before the walk descends into them
        folders[:] = [name for name in folders if not name.startswith(".") and name != "__pycache__"]
        for name in names:
            path = Path(directory) / name
            # Exclude generated files and symlinks from both the archive and the unpacked copy
            if path.is_file() and not (name.startswith(".") or name.endswith((".gd.uid", ".pyc")) or path.is_symlink()):
                files.append(path)
    return sorted(files)


# Name the package the same way for every consumer of the build
def package_path(output_dir):
    return output_dir / f"{MOD_ID}-{VERSION}.zip"


# Write a compressed archive with the directory structure expected by the mod loader
def package(output_dir):
    output = package_path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    # Publish only complete ZIPs so a game starting during a rebuild can load either revision
    with TemporaryDirectory(dir=output_dir) as work:
        pending = Path(work) / output.name
        with ZipFile(pending, "w", ZIP_DEFLATED) as archive:
            for file in mod_files():
                archive.write(file, GAME_MOD / file.relative_to(SOURCE))
        pending.replace(output)
    return output


# Dispatch source sync or packaging so both use the same mod file selection
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sync").add_argument("project", nargs="?", type=Path,
                                             default=GAME_PROJECT)
    commands.add_parser("package")
    args = parser.parse_args()
    if args.command == "sync":
        try:
            project = recovery_path(args.project)
        except ValueError as error:
            parser.error(str(error))
        if not (project / "project.godot").is_file():
            parser.error(f"No recovered project at {project}. Run make setup first.")
        for source in mod_files():
            dest = project / GAME_MOD / source.relative_to(SOURCE)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
        print(project / GAME_MOD)
    else:
        print(package(MOD_ROOT / "dist"))


if __name__ == "__main__":
    main()
