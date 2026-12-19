"""Preview or apply tags to an existing Workshop item without uploading content."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from mod import MANIFEST
from toolchain import editor_command
from workshop import item_id, read_listing

APP_ID = 1637320


# Read the manifest's regular tags and refuse unassigned or malformed item IDs
def tag_request(apply):
    listing = read_listing()
    published_id = item_id(listing)
    # Require exactly one app ID entry matching Dome Keeper
    if re.findall(r'^\s*"appid"\s+"([0-9]+)"', listing, re.I | re.M) != [str(APP_ID)]:
        raise ValueError("Expected the Dome Keeper app ID in workshop/item.vdf.")
    if not 0 < int(published_id) < 2**63:
        raise ValueError("An existing Workshop item ID is required; this command never creates items.")
    tags = MANIFEST.get("extra", {}).get("godot", {}).get("tags")
    if not isinstance(tags, list) or not tags:
        raise ValueError("Add the desired regular tags to extra.godot.tags in src/manifest.json.")
    # Check each tag for delimiters, whitespace and the encoded byte limit before submission
    if any(not isinstance(tag, str) or not tag or tag != tag.strip() or "," in tag
           or len(tag.encode("utf-8")) > 255 or not tag.isprintable() for tag in tags):
        raise ValueError("Workshop tags must be nonempty, printable, comma-free, and at most 255 bytes.")
    return {"id": published_id, "tags": tags, "apply": apply}


# Run just the metadata tool, never the game project, mod loader, or uploader scene
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="submit the tag-only update after a fresh owner/tag check")
    args = parser.parse_args()
    request = tag_request(args.apply)
    executable = shutil.which(editor_command())
    if not executable:
        raise ValueError("Run make setup first to install the Steam-enabled Dome Keeper editor.")
    with tempfile.TemporaryDirectory(prefix="dk-workshop-tags-") as temp:
        work = Path(temp)
        (work / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="Dome Keeper Workshop Tags"\n')
        (work / "steam_appid.txt").write_text(str(APP_ID) + "\n", encoding="ascii")
        (work / "request.json").write_text(json.dumps(request), encoding="utf-8")
        shutil.copyfile(Path(__file__).with_suffix(".gd"), work / "workshop_tags.gd")
        return subprocess.run([executable, "--headless", "--path", str(work),
                               "--log-file", str(work / "godot.log"),
                               "--script", "res://workshop_tags.gd"], cwd=work, timeout=75).returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.TimeoutExpired:
        sys.exit("Steam did not finish in time. Run another dry run to check the current tags.")
    except (OSError, ValueError, TypeError) as error:
        sys.exit(f"Workshop tags: {error}")
