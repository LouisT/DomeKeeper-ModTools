"""Create a new mod checkout from the bundled starter files."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from workspace import MODS, WORKSPACE, mod_directory


# Create an independent mod repository from the starter files and the requested loader ID
def main():
    folder = os.environ.get("MOD", "")
    destination = mod_directory(folder)
    # Use the first hyphen to split the namespace and normalize later hyphens in the mod name
    prefix, separator, suffix = folder.partition("-")
    namespace = os.environ.get("NAMESPACE") or (prefix if separator else "DomeKeeper")
    name = (suffix if separator else folder).replace("-", "_")
    # Validate both parts of the loader ID before creating any files
    if not all(re.fullmatch(r"[A-Za-z0-9_]{3,}", part) for part in (namespace, name)):
        sys.exit("Use MOD=<namespace>-<name> or MOD=<name>. Mod Loader IDs require at least three "
                 "letters, digits or underscores per component. NAMESPACE can override the prefix.")

    MODS.mkdir(exist_ok=True)
    if destination.exists() or destination.is_symlink():
        sys.exit(f"Mod folder already exists: {destination}")
    # Stage the files and Git metadata beside the destination so one rename exposes the finished mod
    with TemporaryDirectory(prefix=".template-", dir=MODS) as work:
        staged = Path(work) / folder
        shutil.copytree(WORKSPACE / "templates/mod", staged)
        for relative in ("README.md", "src/manifest.json", "workshop/item.vdf"):
            path = staged / relative
            text = path.read_text(encoding="utf-8")
            path.write_text(text.replace("@NAME@", name).replace("@NAMESPACE@", namespace)
                            .replace("@FOLDER@", folder), encoding="utf-8")
        subprocess.run(["git", "init", "--quiet", str(staged)], check=True)
        staged.rename(destination)
    print(f"Created {destination} with Mod Loader ID {namespace}-{name}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
