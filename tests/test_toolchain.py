"""Check platform release selection and updates without downloading real editors."""
from contextlib import contextmanager
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import toolchain


# Model the release fields supplied by GitHub for an uploaded archive
def release(tag, names, **flags):
    assets = [{"name": name, "browser_download_url": f"https://example.org/{tag}/{name}",
               "digest": "sha256:" + "a" * 64, "state": "uploaded"} for name in names]
    return {"id": tag, "tag_name": tag, "assets": assets, "draft": False, "prerelease": False, **flags}


# Serve a small Linux editor ZIP and its checksum through the same calls used by the installer
@contextmanager
def published_editor(tag, corrupt=False):
    payload = io.BytesIO()
    with ZipFile(payload, "w") as zipped:
        zipped.writestr("linux/godot.linux.editor.x86_64", tag.encode())
    data = payload.getvalue()
    asset = (tag, "https://example.org/editor.zip", hashlib.sha256(data).hexdigest())
    # Keep the advertised digest unchanged when simulating a corrupt download
    with patch.object(toolchain, "latest_asset", return_value=asset) as lookup, patch.object(
        toolchain, "urlopen", return_value=io.BytesIO(b"corrupt" if corrupt else data)
    ) as download:
        yield lookup, download


class ToolchainTests(unittest.TestCase):
    # Check independent release tags and the upstream archive naming conventions on every supported OS
    def test_latest_assets_for_each_platform(self):
        platforms = {"Darwin": ("godot.macos.editor.zip", "macos"),
                     "Linux": ("linux.zip", "linux"), "Windows": ("windows.zip", "windows")}
        editor = release("new-editor", [name for name, _ in platforms.values()])
        gdre = release("v9.8.7", [f"GDRE_tools-v9.8.7-{os}.zip" for _, os in platforms.values()])
        for system, (name, suffix) in platforms.items():
            # Check each platform's editor and recovery archive against independent release metadata
            for tool, metadata, archive in (("editor", editor, name), ("gdre", gdre, f"GDRE_tools-v9.8.7-{suffix}.zip")):
                with self.subTest(system=system, tool=tool), patch.object(toolchain, "release_json", return_value=metadata):
                    tag, url, checksum = toolchain.latest_asset(system, tool)
                    self.assertEqual((tag, url.rsplit("/", 1)[1], checksum), (metadata["tag_name"], archive, "a" * 64))

    # Skip previews and drafts when the preferred release omits this machine's archive
    def test_latest_stable_release_with_a_matching_asset(self):
        latest = release("newest", ["windows.zip"])
        history = [latest, release("beta", ["linux.zip"], prerelease=True),
                   release("draft", ["linux.zip"], draft=True), release("stable", ["linux.zip"])]
        with patch.object(toolchain, "release_json", side_effect=[latest, history]):
            self.assertEqual(toolchain.latest_asset("Linux", "editor")[0], "stable")

    # A matching filename alone cannot authenticate the download
    def test_missing_digest_is_rejected(self):
        metadata = release("latest", ["linux.zip"])
        metadata["assets"][0]["digest"] = None
        with patch.object(toolchain, "release_json", return_value=metadata), self.assertRaisesRegex(ValueError, "SHA-256"):
            toolchain.latest_asset("Linux", "editor")

    # Adopt an installation from the pinned toolchain by verifying its previously cached archive
    def test_update_existing_unversioned_cache(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(toolchain, "CACHE", Path(temp)):
            with published_editor("current") as (_, download):
                binary = toolchain.install("Linux", "editor")
                cache = Path(temp) / "linux"
                (cache / "editor/.release").unlink()
                binary.write_text("old installation")
                # Reextract the verified ZIP even if the preexisting binary has no release metadata
                toolchain.install("Linux", "editor")
                self.assertEqual(binary.read_text(), "current")
                self.assertTrue((cache / "editor/.release").is_file())
                download.assert_called_once()

    # Check installation, automatic updates and reuse of a current release in the same cache
    def test_install_and_update(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(toolchain, "CACHE", Path(temp)):
            with published_editor("first"):
                binary = toolchain.install("Linux", "editor")
            marker = Path(temp) / "linux/editor/.release"
            first_marker = marker.read_text()
            self.assertEqual(binary.read_text(), "first")

            # Reject the damaged archive before changing the installed editor or its release marker
            with published_editor("next", corrupt=True), self.assertRaisesRegex(ValueError, "Checksum"):
                toolchain.install("Linux", "editor")
            self.assertEqual(binary.read_text(), "first")
            self.assertEqual(marker.read_text(), first_marker)

            with published_editor("next") as (lookup, download):
                self.assertEqual(toolchain.install("Linux", "editor"), binary)
                self.assertEqual(binary.read_text(), "next")
                # A second refresh should see the current digest and skip downloading the archive
                self.assertEqual(toolchain.install("Linux", "editor"), binary)
                self.assertEqual(lookup.call_count, 2)
                download.assert_called_once()


if __name__ == "__main__":
    unittest.main()
