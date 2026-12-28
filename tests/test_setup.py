"""Small, offline checks for recovery and integrity protections."""

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import snapshot


class InstallerTests(unittest.TestCase):
    def test_existing_unmanaged_library_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "notes"
            marker.write_bytes(b"keep")
            with patch.object(snapshot, "LIB", root), self.assertRaisesRegex(ValueError, "managed"):
                snapshot.install()
            self.assertEqual(marker.read_bytes(), b"keep")

    def test_invalid_path_even_with_matching_inventory_hash(self):
        files = {name: [1, ""] for name in snapshot.REQUIRED}
        files["captions/ab/../../outside"] = [1, ""]
        raw = json.dumps(files).encode()
        with patch.dict(snapshot.MANIFEST, inventory_sha256=hashlib.sha256(raw).hexdigest(),
                        files=len(files), expanded_bytes=len(files)):
            with self.assertRaisesRegex(ValueError, "caption path"):
                snapshot.inventory(raw)

    def test_partial_download_resumes_at_failed_part(self):
        def sha(data):
            return hashlib.sha256(data).hexdigest()

        parts = [
            {"name": f"library.zip.{i:03}", "size": len(data), "sha256": sha(data)}
            for i, data in enumerate((b"first", b"second"), 1)
        ]
        package = b"firstsecond"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            cache = folder / "cache"
            with patch.object(snapshot, "CACHE", cache), patch.dict(
                snapshot.MANIFEST, parts=parts, download_bytes=len(package),
                zip_sha256=sha(package), expanded_bytes=10
            ):
                cache.write_bytes(b"firsts")
                second = folder / parts[1]["name"]
                second.write_bytes(b"broken")
                with self.assertRaisesRegex(ValueError, "checksum"):
                    snapshot.assemble(folder)
                self.assertEqual(cache.read_bytes(), b"first")
                second.write_bytes(b"second")
                snapshot.assemble(folder)
                self.assertEqual(cache.read_bytes(), package)

    def test_rejects_truncation_and_trailing_bytes(self):
        for size in (2, 4):
            with self.assertRaises(ValueError):
                snapshot.digest(io.BytesIO(b"abc"), size)


if __name__ == "__main__":
    unittest.main()
