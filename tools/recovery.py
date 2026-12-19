"""Recover a private Dome Keeper project and import it with the game's custom editor."""
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from toolchain import ASSETS, cache_dir, editor_command, install_lock
from workspace import GAME_PROJECT, WORKSPACE, recovery_path

PROJECT_FILES = ("project.godot", "game/Game.tscn", "addons/dome_editor_ext/dome_editor_conf.tres",
                 "addons/mod_loader/options/profiles/current.tres")


# Locate the Steam client that owns the installation's library index
def steam_roots():
    home = Path.home()
    if sys.platform == "darwin":
        return [home / "Library/Application Support/Steam"]
    if sys.platform == "win32":
        import winreg
        roots = []
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                roots.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
        except OSError:
            pass
        roots.append(Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam")
        return roots
    # Check the Linux data directory, legacy Steam path and Flatpak installation
    return [Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share") / "Steam",
            home / ".steam/steam", home / ".var/app/com.valvesoftware.Steam/data/Steam"]


# Search the default library and any additional library paths registered with Steam
def steam_libraries():
    libraries = []
    for root in steam_roots():
        libraries.append(root)
        index = root / "steamapps/libraryfolders.vdf"
        if index.is_file():
            # Read quoted library paths and decode escaped quotes and backslashes in the Steam index
            for path in re.findall(r'^\s*"path"\s+"((?:\\.|[^"\\])*)"', index.read_text(encoding="utf-8-sig"), re.M):
                libraries.append(Path(re.sub(r'\\(["\\])', r'\1', path)))
    # Remove duplicate libraries while preserving discovery order
    return list(dict.fromkeys(libraries))


# Find the game pack in a desktop install or inside its macOS application bundle
def game_pack():
    override = os.environ.get("GAME_PCK")
    if override:
        path = Path(override).expanduser().resolve()
        if path.is_file() and path.suffix.lower() == ".pck":
            return path
        raise ValueError(f"GAME_PCK must point to the installed game's .pck file: {path}")
    for library in steam_libraries():
        game = library / "steamapps/common/Dome Keeper"
        # Check both loose game files and the resource directory inside a macOS app
        for folder in [game, game / "Contents/Resources", *game.glob("*.app/Contents/Resources")]:
            if folder.is_dir():
                for path in folder.iterdir():
                    if path.name.lower().replace(" ", "") == "domekeeper.pck" and path.is_file():
                        return path.resolve()
    raise ValueError("Could not find Dome Keeper in the Steam libraries. Install the game or run "
                     'make setup GAME_PCK="/path/to/Dome Keeper.pck".')


# Check the resources used by the smoke launcher and the caches written by the editor import
def imported_project(project):
    return (all((project / name).is_file() for name in PROJECT_FILES)
            and (project / ".godot/global_script_class_cache.cfg").is_file()
            and any((project / ".godot/editor").glob("filesystem_cache*"))
            and (project / ".godot/imported").is_dir())


# Require the mod-enabled game resources before opening the recovered project in the editor
def import_project(project):
    missing = [name for name in PROJECT_FILES if not (project / name).is_file()]
    if missing:
        raise ValueError(f"Recovery is missing {', '.join(missing)}. Use a mod-enabled Dome Keeper build.")
    print("Importing Dome Keeper resources with the custom Godot editor", flush=True)
    subprocess.run([editor_command(), "--headless", "--path", str(project), "--import"], check=True)
    if not imported_project(project):
        raise ValueError(f"Godot did not finish importing the project at {project}. See the import output above.")


# Publish a new recovery only after both GDRE and the editor have finished successfully
def prepare_project(destination):
    project = recovery_path(destination)
    if imported_project(project):
        print(f"Using imported Dome Keeper project: {project}")
        return
    # Import an existing recovery in place so local edits survive setup
    if (project / "project.godot").is_file():
        import_project(project)
    else:
        # Refuse to stage a new recovery over unrelated files
        if project.exists() and (not project.is_dir() or any(project.iterdir())):
            raise ValueError(f"Refusing to overwrite {project}. Set GAME_PROJECT to an empty directory or a recovery.")
        pack = game_pack()
        system = platform.system()
        gdre = cache_dir(system) / "gdre" / ASSETS[system]["gdre"][1]
        project.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".dk-recovery-", dir=project.parent) as temp:
            staged = Path(temp) / "project"
            print(f"Recovering {pack} for {project}", flush=True)
            subprocess.run([str(gdre), "--headless", f"--recover={pack}", f"--output={staged}"], check=True)
            import_project(staged)
            # An existing empty destination must be removed before a directory rename on Windows
            if project.exists():
                project.rmdir()
            staged.rename(project)
    print(f"Ready for preview and smoke tests: {project}")


if __name__ == "__main__":
    try:
        cache = WORKSPACE / ".local"
        cache.mkdir(exist_ok=True)
        with install_lock(cache / ".recovery.lock"):
            prepare_project(GAME_PROJECT)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
