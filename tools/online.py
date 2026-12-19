"""Build the selected mod and launch the installed copy of Dome Keeper through Steam."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mod import MOD_ID, MOD_ROOT, VERSION, package


# Locate the Steam client and the game's active Mod Loader profile on this platform
def steam_paths():
    if sys.platform == "darwin":
        client = "/Applications/Steam.app/Contents/MacOS/steam_osx"
        data = Path.home() / "Library/Application Support/Godot"
    elif sys.platform == "win32":
        client = Path(os.environ["ProgramFiles(x86)"]) / "Steam/steam.exe"
        data = Path(os.environ["APPDATA"]) / "Godot"
    elif sys.platform.startswith("linux"):
        client = "steam"
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "godot"
    else:
        sys.exit(f"Unsupported Steam platform: {sys.platform}")
    steam = shutil.which(os.environ.get("STEAM_BIN") or str(client))
    if not steam:
        sys.exit("Install the Steam desktop client or set STEAM_BIN to its executable.")
    return steam, data / "app_userdata/Dome Keeper/mod_user_profiles.json"


# First-time mods activate automatically but a previously disabled copy needs its profile flag reset
def enable_mod(profile):
    if not profile.is_file():
        return
    settings = json.loads(profile.read_text(encoding="utf-8"))
    # Only adjust the current profile's entry for the selected mod
    mods = settings["profiles"][settings["current_profile"]]["mod_list"]
    if MOD_ID not in mods or mods[MOD_ID]["is_active"]:
        return
    mods[MOD_ID]["is_active"] = True
    # Replace the profile atomically while preserving every other mod and profile selection
    with tempfile.TemporaryDirectory(dir=profile.parent) as work:
        staged = Path(work) / profile.name
        staged.write_text(json.dumps(settings, indent="\t", ensure_ascii=False) + "\n", encoding="utf-8")
        staged.replace(profile)


# Give Steam a version-specific folder so the loader finds only the freshly built local ZIP
def main():
    steam, profile = steam_paths()
    archive = package(MOD_ROOT / "dist/online" / VERSION)
    enable_mod(profile)
    print(f"Share this build with your friend: {archive}", flush=True)
    # A cold Steam client can stay alive all day so detach it from the invoking terminal
    command = [steam, "-applaunch", "1637320", "--enable-mods", "--log-info", f"--mods-path={archive.parent}"]
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
    # Catch immediate launch failures without waiting for a running Steam client to exit
    try:
        if process.wait(timeout=1):
            raise OSError("Steam rejected the launch request")
    except subprocess.TimeoutExpired:
        pass


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Could not start the online playtest: {error}")
