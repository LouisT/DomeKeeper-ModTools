"""Install or update the Dome Keeper development tools for this machine."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from workspace import WORKSPACE

CACHE = WORKSPACE / ".local/tools"
REPOSITORIES = {"editor": "DomeKeeperMods/Docs", "gdre": "GDRETools/gdsdecomp"}
# Match the upstream archive for each platform and locate the executable inside it
ASSETS = {
    "Darwin": {
        "editor": ("godot.macos.editor.zip", "macos_tools.app/Contents/MacOS/Godot"),
        "gdre": ("GDRE_tools-{tag}-macos.zip", "Godot RE Tools.app/Contents/MacOS/Godot RE Tools"),
    },
    "Linux": {
        "editor": ("linux.zip", "linux/godot.linux.editor.x86_64"),
        "gdre": ("GDRE_tools-{tag}-linux.zip", "gdre_tools.x86_64"),
    },
    "Windows": {
        "editor": ("windows.zip", "windows/godot.windows.editor.x86_64.exe"),
        "gdre": ("GDRE_tools-{tag}-windows.zip", "gdre_tools.exe"),
    },
}


# Give each platform its own tool cache so a shared checkout can hold all three builds
def cache_dir(system):
    return CACHE / system.lower()


# Honor an explicit editor and fall back to the system Godot when the tool cache is empty
def editor_command():
    if os.environ.get("GODOT_BIN"):
        return os.environ["GODOT_BIN"]
    system = platform.system()
    if system in ASSETS:
        editor = cache_dir(system) / "editor" / ASSETS[system]["editor"][1]
        if editor.is_file():
            return str(editor)
    return "godot"


# Hash large archives in chunks so setup also works on machines with limited memory
def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as source:
        # Read one megabyte at a time until the file returns an empty chunk
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


# Read public release metadata without requiring a GitHub account
def release_json(url):
    request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "DomeKeeper-ModTools"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


# Prefer the upstream latest release and look back only if that release omits this platform
def stable_releases(repo):
    url = f"https://api.github.com/repos/{repo}/releases"
    latest = release_json(url + "/latest")
    yield latest
    page = 1
    while True:
        releases = release_json(f"{url}?per_page=100&page={page}")
        for release in releases:
            # Skip drafts, prereleases and the latest release already yielded above
            if not release["draft"] and not release["prerelease"] and release["id"] != latest["id"]:
                yield release
        if len(releases) < 100:
            return
        page += 1


# Select the OS archive and require GitHub's SHA-256 before trusting any download
def latest_asset(system, tool):
    repo = REPOSITORIES[tool]
    for release in stable_releases(repo):
        tag = release["tag_name"]
        filename = ASSETS[system][tool][0].format(tag=tag)
        for asset in release["assets"]:
            if asset["name"] == filename and asset["state"] == "uploaded":
                checksum = asset.get("digest") or ""
                # Require the complete 64-digit hexadecimal digest before choosing an archive
                if not re.fullmatch(r"sha256:[0-9a-f]{64}", checksum):
                    raise ValueError(f"No SHA-256 for {repo} {tag} archive {filename}")
                return tag, asset["browser_download_url"], checksum.removeprefix("sha256:")
    raise ValueError(f"No stable {tool} archive for {system} in {repo}")


# Reuse a verified archive or replace it only after a complete download matches upstream
def fetch_archive(archive, work, url, expected):
    if archive.is_file() and digest(archive) == expected:
        return
    print(f"Downloading {url}", flush=True)
    download = work / "download.zip"
    with urlopen(url, timeout=60) as source, download.open("wb") as out:
        shutil.copyfileobj(source, out)
    if digest(download) != expected:
        raise ValueError(f"Checksum mismatch for {url}")
    download.replace(archive)


# Let the OS release the installation lock even when setup is interrupted
@contextmanager
def install_lock(path):
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            raise OSError(f"Another setup is updating {path.parent}. Retry once it finishes.") from None
        yield


# Stage the complete installation before switching the executable used by previews and tests
def install(system, tool):
    executable = ASSETS[system][tool][1]
    cache = cache_dir(system)
    target = cache / tool
    binary = target / executable
    cache.mkdir(parents=True, exist_ok=True)
    with install_lock(cache / f".{tool}.lock"):
        tag, url, expected = latest_asset(system, tool)
        marker = target / ".release"
        identity = f"{tag}\n{expected}\n"
        installed = binary.is_file() and os.access(binary, os.X_OK)
        # Reuse the binary only when it is executable and both its release tag and checksum match
        if installed and marker.is_file() and marker.read_text(encoding="utf-8") == identity:
            print(f"{tool} {tag} is current for {system}")
            return binary
        print(f"Installing {tool} {tag} for {system}", flush=True)
        archive = cache / (tool + ".zip")
        with tempfile.TemporaryDirectory(dir=cache) as work:
            temp = Path(work)
            fetch_archive(archive, temp, url, expected)
            extracted = temp / "extracted"
            # Preserve helper permissions in Mac app bundles and use Python's ZIP support elsewhere
            if system == "Darwin":
                subprocess.run(["/usr/bin/unzip", "-qo", archive, "-d", extracted], check=True)
            else:
                with ZipFile(archive) as zipped:
                    zipped.extractall(extracted)
            candidate = extracted / executable
            if not candidate.is_file():
                raise ValueError(f"{url} is missing {executable}")
            if system == "Linux":
                # Restore the executable bits lost during ZIP extraction without changing other permissions
                candidate.chmod(candidate.stat().st_mode | 0o111)
            (extracted / marker.name).write_text(identity, encoding="utf-8")
            # Keep the old installation available for rollback until the replacement rename succeeds
            previous = temp / "previous"
            if target.exists():
                target.rename(previous)
            try:
                extracted.rename(target)
            except OSError:
                if previous.exists():
                    previous.rename(target)
                raise
    return binary


# Check both tools against their latest stable releases for this machine
def setup():
    system, machine = platform.system(), platform.machine().lower()
    # Permit both Mac architectures and require a supported x86 build on other platforms
    if system not in ASSETS or (system != "Darwin" and machine not in {"amd64", "x86_64"}):
        raise ValueError(f"No supported toolchain for {system} {machine}. Use macOS or x86-64 Windows/Linux.")
    for tool in ASSETS[system]:
        print(install(system, tool))


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        setup()
    except (OSError, ValueError, BadZipFile, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
