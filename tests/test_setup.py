"""Small, offline checks for recovery and integrity protections."""

import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tools import snapshot


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def database(path, sid):
    with closing(sqlite3.connect(path)) as c:
        c.executescript("""
            CREATE TABLE meta(key, value);
            INSERT INTO meta VALUES ('version', '1');
            CREATE TABLE sermons(id, digest, local, duplicate_of, excluded);
            CREATE TABLE passages(body);
            INSERT INTO passages VALUES ('faith');
            CREATE VIRTUAL TABLE spoken USING fts5(text);
            INSERT INTO spoken VALUES ('faith');
        """)
        c.execute("INSERT INTO sermons VALUES (?, ?, 1, NULL, NULL)", (sid, "digest-" + sid))
        c.commit()
    return path.read_bytes()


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
        with patch.dict(snapshot.MANIFEST, inventory_sha256=sha256(raw),
                        files=len(files), expanded_bytes=len(files)):
            with self.assertRaisesRegex(ValueError, "caption path"):
                snapshot.inventory(raw)

    def test_partial_download_resumes_at_failed_part(self):
        parts = [
            {"name": f"library.zip.{i:03}", "size": len(data), "sha256": sha256(data)}
            for i, data in enumerate((b"first", b"second"), 1)
        ]
        package = b"firstsecond"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            cache = folder / "cache"
            with patch.object(snapshot, "CACHE", cache), patch.dict(
                snapshot.MANIFEST, parts=parts, download_bytes=len(package),
                zip_sha256=sha256(package), expanded_bytes=10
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


class UpgradeTests(unittest.TestCase):
    """Run the actual download, extraction and upgrade flow on tiny offline archives."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.lib = self.root / "library"
        self.lib.mkdir()
        self.notes = self.lib / "my-notes"
        self.notes.write_text("keep")
        (self.lib / "study.sqlite3").write_bytes(b"old")
        old = json.dumps({"study.sqlite3": [3, sha256(b"old")]}).encode()
        (self.lib / "inventory.json").write_bytes(old)
        files = {name: b"data" for name in snapshot.REQUIRED}
        files["study.sqlite3"] = database(self.root / "main", "a")
        files["supplements/study.sqlite3"] = database(self.root / "supp", "b")
        raw = json.dumps({k: [len(v), sha256(v)] for k, v in files.items()}).encode()
        part = self.root / "library.zip.001"
        with zipfile.ZipFile(part, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
            archive.writestr("inventory.json", raw)
        package = part.read_bytes()
        manifest = dict(tag="library-v2", inventory_sha256=sha256(raw), files=len(files),
                        expanded_bytes=sum(map(len, files.values())), caption_files=0,
                        recordings=2, supplemental=1, passages=2, download_bytes=len(package),
                        zip_sha256=sha256(package),
                        parts=[dict(name=part.name, size=len(package), sha256=sha256(package))])
        patches = patch.multiple(snapshot, ROOT=self.root, LIB=self.lib, CACHE=self.root / "cache",
                                 MANIFEST=manifest, V1_INVENTORY=sha256(old))
        patches.start()
        self.addCleanup(patches.stop)

    def test_fresh_install_and_duplicate_check(self):
        self.lib.rename(self.root / "original")
        with self.assertRaisesRegex(ValueError, "setup"):
            snapshot.require_current()
        snapshot.install(self.root)
        snapshot.require_current()
        self.assertFalse(list(self.root.glob(".snapshot-backup-*")))
        with closing(sqlite3.connect(self.lib / "supplements/study.sqlite3")) as c:
            c.execute("UPDATE sermons SET digest='digest-a'")
            c.commit()
        with self.assertRaisesRegex(ValueError, "duplicate transcript"):
            snapshot.probe(self.lib)

    def test_upgrade_preserves_entire_v1_and_prior_backups(self):
        older = self.root / ".snapshot-backup-existing" / "library"
        older.mkdir(parents=True)
        (older / "notes").write_bytes(b"prior")
        with self.assertRaisesRegex(ValueError, "setup"):
            snapshot.require_current()
        snapshot.install(self.root)
        snapshot.require_current()
        snapshot.install(self.root)
        backups = set(self.root.glob(".snapshot-backup-*/library")) - {older}
        self.assertEqual(len(backups), 1)
        backup = backups.pop()
        self.assertEqual((older / "notes").read_bytes(), b"prior")
        self.assertEqual((backup / "study.sqlite3").read_bytes(), b"old")
        self.assertEqual((backup / "my-notes").read_text(), "keep")
        self.assertFalse(self.notes.exists())
        (self.lib / "supplements/study.sqlite3").unlink()
        with self.assertRaisesRegex(ValueError, "supplements"):
            snapshot.require_current()

    def test_bad_coverage_keeps_active_library(self):
        snapshot.MANIFEST["supplemental"] = 2
        with self.assertRaisesRegex(ValueError, "supplement count"):
            snapshot.install(self.root)
        self.assertEqual(self.notes.read_text(), "keep")
        self.assertFalse(list(self.root.glob(".snapshot-backup-*")))

    def test_activation_failure_restores_v1(self):
        rename = Path.rename

        def fail_activation(path, target):
            if path.parent.name.startswith(".snapshot-stage-"):
                raise OSError("test failure")
            return rename(path, target)

        with patch.object(Path, "rename", fail_activation), self.assertRaisesRegex(OSError, "test failure"):
            snapshot.install(self.root)
        self.assertEqual(self.notes.read_text(), "keep")
        self.assertEqual((self.lib / "study.sqlite3").read_bytes(), b"old")

    def test_unknown_inventory_is_not_upgraded(self):
        (self.lib / "inventory.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Unexpected inventory"):
            snapshot.install(self.root)
        self.assertEqual(self.notes.read_text(), "keep")

    def test_linked_library_is_not_upgraded(self):
        original = self.root / "original"
        self.lib.rename(original)
        try:
            self.lib.symlink_to(original, target_is_directory=True)
        except OSError as err:
            self.skipTest(f"Symlinks unavailable ({err})")
        with self.assertRaisesRegex(ValueError, "managed"):
            snapshot.install(self.root)
        self.assertTrue(self.lib.is_symlink())
        self.assertEqual(self.notes.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
