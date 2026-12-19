"""Stage the Workshop payload and retain the ID SteamCMD writes into its VDF."""
from pathlib import Path
import re
import shutil
import struct
import tempfile

from mod import MOD_ROOT, VERSION, package

LISTING = MOD_ROOT / "workshop/item.vdf"
OUTPUT = MOD_ROOT / "dist/workshop"
UPLOAD = OUTPUT / "item.vdf"
# Capture the field prefix and closing quote separately so an ID change preserves spacing
ITEM_ID = re.compile(r'^([ \t]*"publishedfileid"[ \t]+")([0-9]+)(")', re.I | re.M)


# Read exactly one unsigned 64-bit Workshop ID so an ambiguous listing cannot select an item
def item_id(vdf):
    matches = ITEM_ID.findall(vdf)
    if len(matches) != 1 or int(matches[0][1]) >= 2**64:
        raise ValueError("Expected one valid publishedfileid in the Workshop VDF.")
    return matches[0][1]


# Supply Steam's new-item ID when an unassigned listing omits the field
def read_listing():
    listing = LISTING.read_text(encoding="utf-8")
    if not re.search(r'^\s*"publishedfileid"\s', listing, re.I | re.M):
        # Insert a new-item ID just inside the first Workshop item block
        listing = re.sub(r'^(\s*"workshopitem"\s*\{)', r'\1\n    "publishedfileid" "0"',
                         listing, count=1, flags=re.I)
    return listing


# Recover the ID Steam assigned so a retried upload updates the same listing
def remember_id():
    listing = read_listing()
    saved = item_id(listing)
    if UPLOAD.exists():
        assigned = item_id(UPLOAD.read_text(encoding="utf-8-sig"))
        # Adopt an assigned ID only if it agrees with any ID already recorded in the source listing
        if assigned != "0" and assigned != saved:
            if saved != "0":
                raise ValueError(f"Workshop IDs disagree: {LISTING} has {saved}, {UPLOAD} has {assigned}.")
            pending = LISTING.with_suffix(".vdf.tmp")
            # Replace only the ID digits and commit the formatted listing by rename
            pending.write_text(ITEM_ID.sub(lambda m: m[1] + assigned + m[3], listing), encoding="utf-8")
            pending.replace(LISTING)
            return assigned
    return saved


# Stage the package and listing together so the upload refers to the current build and artwork
def prepare(note):
    # Recover any ID from an interrupted upload before replacing its generated VDF
    remember_id()
    preview = MOD_ROOT / "workshop/preview.png"
    with preview.open("rb") as image:
        header = image.read(24)
    # Inspect the PNG header to check the artwork's format and dimensions before staging it
    if (header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR"
            or header[16:24] != struct.pack(">II", 512, 512)):
        raise ValueError(f"Expected a 512 × 512 PNG at {preview}")

    # Build in a fresh directory so old archives and unrelated files stay out of the upload
    with tempfile.TemporaryDirectory(dir=OUTPUT) as temp:
        stage = Path(temp)
        archive = package(stage / "content")
        shutil.copyfile(preview, stage / "preview.png")
        fields = {"CONTENT": str(OUTPUT / "content"), "PREVIEW": str(OUTPUT / "preview.png"),
                  "CHANGE_NOTE": note or f"Version {VERSION}"}

        # Escape paths and release notes so quotes and newlines remain inside their VDF values
        def escaped(match):
            value = fields[match[1]]
            return value.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n")

        listing = read_listing()
        vdf = re.sub(r"@(CONTENT|PREVIEW|CHANGE_NOTE)@", escaped, listing)
        (stage / "item.vdf").write_text(vdf, encoding="utf-8")
        content = OUTPUT / "content"
        # Swap out the previous content directory before installing this version's single archive
        if content.exists():
            content.rename(stage / "previous-content")
        (stage / "content").rename(content)
        (stage / "preview.png").replace(OUTPUT / "preview.png")
        (stage / "item.vdf").replace(UPLOAD)
        print(f"Prepared {content / archive.name}\nWorkshop VDF: {UPLOAD}")
