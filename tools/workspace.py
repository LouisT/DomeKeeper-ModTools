"""Locate shared tools and the independent checkouts under mods/."""
import os
from pathlib import Path
import re

WORKSPACE = Path(__file__).resolve().parents[1]
MODS = WORKSPACE / "mods"
DEFAULT_GAME_PROJECT = WORKSPACE / ".local/game-project"
GAME_PROJECT = Path(os.environ.get("GAME_PROJECT") or DEFAULT_GAME_PROJECT)


# Allow the private setup cache and external recoveries while protecting the tooling and mod sources
def recovery_path(path):
    project = Path(path).expanduser().resolve()
    if project != DEFAULT_GAME_PROJECT and (project.is_relative_to(WORKSPACE) or WORKSPACE.is_relative_to(project)):
        raise ValueError(f"Choose {DEFAULT_GAME_PROJECT} or a GAME_PROJECT directory outside the tooling checkout.")
    return project


# Resolve a single mod folder and reject paths that escape the mods directory
def mod_directory(name):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name):
        raise SystemExit("MOD must be a folder name under mods/, for example MOD=DomeKeeper-newmod.")
    path = MODS / name
    # Check the resolved parent too because an existing folder may be a symlink
    if path.resolve().parent != MODS:
        raise SystemExit(f"Expected {path} to be inside mods/.")
    return path


# Select the requested mod or infer it when exactly one checkout has a manifest
def selected_mod():
    name = os.environ.get("MOD")
    if not name:
        # Ignore hidden staging folders and incomplete checkouts
        available = sorted(mod.name for mod in MODS.glob("*") if not mod.name.startswith(".")
                           and (mod / "src/manifest.json").is_file())
        if len(available) != 1:
            raise SystemExit("Select a mod with MOD=<folder>. Available mods: " + (", ".join(available) or "none"))
        name = available[0]
    path = mod_directory(name)
    if not (path / "src/manifest.json").is_file():
        raise SystemExit(f"No mod manifest at {path / 'src/manifest.json'}. Check MOD={name}.")
    return path
