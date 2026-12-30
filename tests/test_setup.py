"""Small, offline checks for recovery and integrity protections."""

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import snapshot, updates


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def database(path, sid, extra_sql=""):
    with closing(sqlite3.connect(path)) as c:
        c.executescript("""
            CREATE TABLE sources(id, url, digest, availability);
            CREATE TABLE arguments(id, sid, speaker, claim, status, marker, refs, anchor);
            CREATE TABLE moves(sid, start, pivot, relation, connector);
            CREATE TABLE meta(key, value);
            INSERT INTO meta VALUES ('version', '1');
            CREATE TABLE verses(book_id, book, chapter, verse, text);
            INSERT INTO verses VALUES (1, 'Genesis', 1, 1, 'faith');
            CREATE VIRTUAL TABLE kjv_search USING fts5(text);
            INSERT INTO kjv_search VALUES ('faith');
            CREATE TABLE sermons(id, digest, local, duplicate_of, excluded, title,
                                 preacher, folder, duration, url, vtt_url, issue);
            CREATE TABLE refs(passage, book_id, chapter, verse, kind);
            CREATE TABLE passages(id, sermon, start, stop, body);
            CREATE VIRTUAL TABLE spoken USING fts5(text);
            INSERT INTO spoken VALUES ('faith');
        """)
        c.execute("INSERT INTO sermons(id,digest,local) VALUES (?, ?, 1)", (sid * 16, "digest-" + sid))
        c.execute("INSERT INTO passages VALUES (1, ?, 0, 1, 'faith')", (sid * 16,))
        c.executescript(extra_sql)
        c.commit()
    return path.read_bytes()


class InstallerTests(unittest.TestCase):
    def test_existing_unmanaged_library_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "notes"
            marker.write_bytes(b"keep")
            with patch.multiple(snapshot, ROOT=root, LIB=root), self.assertRaisesRegex(ValueError, "managed"):
                snapshot.install()
            self.assertEqual(marker.read_bytes(), b"keep")

    def test_invalid_path_even_with_matching_inventory_hash(self):
        files = {name: [1, sha256(b"x")] for name in snapshot.REQUIRED}
        files["captions/ab/../../outside"] = [1, sha256(b"x")]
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


class PackageFixture(unittest.TestCase):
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
        patches = patch.multiple(snapshot, ROOT=self.root, LIB=self.lib, CACHE=self.root / "cache",
                                 MANIFEST=self.package(2), V1_INVENTORY=sha256(old),
                                 verses=lambda: iter([(1, "Genesis", 1, 1, "faith")]))
        patches.start()
        self.addCleanup(patches.stop)

    def package(self, version, extra_sql=""):
        files = {name: b"data" for name in snapshot.REQUIRED}
        for identity in ("a" * 16, "b" * 16):
            files[f"captions/{identity[:2]}/{identity}.vtt.gz"] = b"example"
        files["catalog.jsonl"] = json.dumps({"version": version}).encode()
        files["study.sqlite3"] = database(self.root / f"main-{version}", "a", extra_sql)
        files["supplements/study.sqlite3"] = database(self.root / f"supp-{version}", "b")
        files["arguments/arguments.sqlite3"] = files["study.sqlite3"]
        files["arguments/evidence.sqlite3"] = files["study.sqlite3"]
        raw = json.dumps({k: [len(v), sha256(v)] for k, v in files.items()}).encode()
        part = self.root / "library.zip.001"
        with zipfile.ZipFile(part, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
            archive.writestr("inventory.json", raw)
        package = part.read_bytes()
        return dict(tag=f"library-v{version}", reader_format=1, inventory_sha256=sha256(raw), files=len(files),
                    expanded_bytes=sum(map(len, files.values())), caption_files=2,
                    recordings=2, supplemental=1, passages=2, download_bytes=len(package),
                    zip_sha256=sha256(package),
                    parts=[dict(name=part.name, size=len(package), sha256=sha256(package))])


class UpgradeTests(PackageFixture):
    def test_fresh_install_and_duplicate_check(self):
        self.lib.rename(self.root / "original")
        with self.assertRaisesRegex(ValueError, "start|setup"):
            snapshot.require_current()
        snapshot.install(self.root)
        snapshot.require_current()
        self.assertEqual(json.loads((self.lib / "release.json").read_bytes()), snapshot.MANIFEST)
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
        with self.assertRaisesRegex(ValueError, "start|setup"):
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

    def test_receiptless_v2_then_validated_later_release(self):
        snapshot.install(self.root)
        receipt = self.lib / "release.json"
        v2 = snapshot.MANIFEST["inventory_sha256"]
        receipt.unlink()
        with patch.object(snapshot, "V2_INVENTORY", v2):
            snapshot.MANIFEST = self.package(3)
            snapshot.install(self.root)
            v3 = json.loads(receipt.read_bytes())
            self.assertEqual(v3, snapshot.MANIFEST)
            snapshot.MANIFEST = self.package(4)
            with self.assertRaisesRegex(ValueError, "Unexpected inventory"):
                snapshot.install(self.root, previous=v2)
            self.assertEqual(json.loads(receipt.read_bytes()), v3)
            snapshot.install(self.root, previous=v3["inventory_sha256"])
            snapshot.require_current()
            self.assertEqual(json.loads(receipt.read_bytes()), snapshot.MANIFEST)
            backups = list(self.root.glob(".snapshot-backup-*/library/release.json"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(json.loads(backups[0].read_bytes()), v3)

    def test_refuse_replacing_same_version_pin(self):
        snapshot.MANIFEST["tag"] = "library-v1"
        with self.assertRaisesRegex(ValueError, "same-version"):
            snapshot.install(self.root, previous=snapshot.V1_INVENTORY)
        self.assertEqual(self.notes.read_text(), "keep")

    def test_inventory_changed_before_activation(self):
        def change_library(dest):
            (self.lib / "inventory.json").write_bytes(b"{}")
            return "ready"

        with patch.object(snapshot, "probe", change_library), self.assertRaisesRegex(ValueError, "changed"):
            snapshot.install(self.root)
        self.assertEqual(self.notes.read_text(), "keep")
        self.assertFalse((self.lib / "release.json").exists())

    def test_concurrent_setup_cannot_touch_cache_or_library(self):
        script = """
import sys
from pathlib import Path
from tools import snapshot, updates
snapshot.ROOT = Path(sys.argv[1])
snapshot.LIB = snapshot.ROOT / 'library'
snapshot.CACHE = snapshot.ROOT / 'cache'
try:
    snapshot.install(snapshot.ROOT)
except ValueError as err:
    if "Cannot lock" not in str(err):
        raise
else:
    raise AssertionError("Another process bypassed the lock")
"""
        snapshot.CACHE.write_bytes(b"pending")
        with snapshot.install_lock():
            subprocess.run([sys.executable, "-B", "-c", script, str(self.root)],
                           cwd=Path(snapshot.__file__).resolve().parents[1], check=True, timeout=15)
        self.assertEqual(snapshot.CACHE.read_bytes(), b"pending")
        self.assertEqual(self.notes.read_text(), "keep")
        snapshot.install(self.root)
        snapshot.require_current()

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



class ChatTests(PackageFixture):
    def setUp(self):
        super().setUp()
        self.pin = snapshot.MANIFEST
        for mock in (patch.object(updates, "PIN", self.pin),
                     patch.object(snapshot, "V2_INVENTORY", self.pin["inventory_sha256"]),
                     patch.dict(os.environ, KJV_STUDY_OFFLINE="0")):
            mock.start()
            self.addCleanup(mock.stop)
        snapshot.install(self.root)

    def serve(self, manifest):
        def open_url(request, timeout):
            if request.full_url == updates.UPSTREAM:
                return io.BytesIO(json.dumps(manifest).encode())
            self.assertEqual(request.full_url,
                             f"https://github.com/barnosho/kjv-sermon-study/releases/download/"
                             f"{manifest['tag']}/library.zip.001")
            return (self.root / "library.zip.001").open("rb")
        return patch("urllib.request.urlopen", side_effect=open_url)

    def test_chat_checks_each_time_but_no_reinstall_and_no_query_sent(self):
        with self.serve(self.pin) as web, patch.object(snapshot, "install") as install:
            updates.start()
            updates.prepare(study=True)
            updates.prepare(study=False)
            updates.start()
            self.assertEqual(web.call_count, 2)
            for request in web.call_args_list:
                self.assertEqual(request.args[0].full_url,
                                 "https://raw.githubusercontent.com/barnosho/kjv-sermon-study/main/snapshot.json")
            install.assert_not_called()

    def test_fork_with_old_pin_upgrades_without_changing_checkout(self):
        (self.lib / "release.json").unlink()  # Original v2 installation
        notes = self.root / "AGENTS.md"
        notes.write_text("custom instructions")
        tracked = self.root / "snapshot.json"
        tracked.write_text(json.dumps(self.pin))
        for n in (3, 4):
            release = self.package(n)
            with self.serve(release) as web:
                updates.start()
                self.assertEqual(web.call_count, 2)
            self.assertEqual(updates.local_manifest(), release)
            self.assertEqual(notes.read_text(), "custom instructions")
            self.assertEqual(json.loads(tracked.read_text()), self.pin)
        self.assertEqual(len(list(self.root.glob(".snapshot-backup-*/library"))), 3)
        updates.select(self.pin)  # Simulate another CLI process on the unchanged fork.
        with self.serve(self.pin) as web:
            updates.start()
            self.assertEqual(web.call_count, 1)
        updates.prepare(study=False)
        self.assertEqual(snapshot.MANIFEST["tag"], "library-v4")
        snapshot.verify()
        updates.setup(self.root)
        self.assertEqual(updates.local_manifest(), release)

    def test_first_study_installs_latest_and_fallback_uses_cache(self):
        self.lib.rename(self.root / "previous")
        with self.serve(self.package(3)) as web:
            updates.prepare(study=True)
            updates.prepare(study=True)
            self.assertEqual(web.call_count, 2)
            self.assertEqual(updates.local_manifest()["tag"], "library-v3")
            stamp = self.root / ".snapshot-checked"
            os.utime(stamp, (1, 1))
            updates.prepare(study=True)
            self.assertEqual(web.call_count, 3)

    def test_failed_or_disabled_check_keeps_last_install_and_retries_next_chat(self):
        with patch.object(updates, "fetch", side_effect=OSError("offline")) as web:
            updates.start()
            updates.prepare(study=True)
            updates.start()
            self.assertEqual(web.call_count, 2)
            with patch.dict(os.environ, KJV_STUDY_OFFLINE="1"):
                updates.start()
                updates.prepare(study=True)
                self.assertEqual(web.call_count, 2)
        snapshot.require_current()

    def test_corrupt_download_does_not_replace_searchable_library(self):
        release = self.package(3)
        (self.root / "library.zip.001").write_bytes(b"partial")
        with self.serve(release), patch("time.sleep"):
            updates.start()
        self.assertEqual(updates.local_manifest(), self.pin)
        snapshot.verify()

    def test_explicit_offline_repair_preserves_damaged_receiptless_v2_and_extras(self):
        (self.lib / "release.json").unlink()
        self.notes.write_text("personal")
        (self.lib / "study.sqlite3").write_bytes(b"damaged")
        (self.lib / "supplements/study.sqlite3").unlink()
        backups = set(self.root.glob(".snapshot-backup-*/library"))
        with patch.dict(os.environ, KJV_STUDY_OFFLINE="1"), patch("urllib.request.urlopen") as web:
            with self.assertRaises(ValueError):
                updates.setup(self.root)  # No automatic repair.
            with self.assertRaisesRegex(ValueError, "from-dir"):
                updates.setup(None, repair=True)
            self.assertEqual(set(self.root.glob(".snapshot-backup-*/library")), backups)
            updates.setup(self.root, repair=True)
            web.assert_not_called()
        snapshot.verify()
        backup, = set(self.root.glob(".snapshot-backup-*/library")) - backups
        self.assertEqual((backup / "study.sqlite3").read_bytes(), b"damaged")
        self.assertFalse((backup / "supplements/study.sqlite3").exists())
        self.assertEqual((backup / "my-notes").read_text(), "personal")
        self.assertFalse(self.notes.exists())

    def test_repair_uses_the_installed_release_on_an_older_checkout(self):
        release = self.package(3)
        with self.serve(release):
            updates.start()
        (self.lib / "captions/aa/aaaaaaaaaaaaaaaa.vtt.gz").unlink()
        with self.serve(release) as web:
            updates.setup(None, repair=True)
            self.assertEqual(web.call_count, 1)
        self.assertEqual(updates.local_manifest(), release)
        snapshot.verify()

    def test_repair_refuses_missing_or_unknown_identity_before_download(self):
        self.notes.write_text("personal")
        with patch.object(snapshot, "assemble") as assemble:
            for name in ("inventory.json", "release.json"):
                path = self.lib / name
                raw = path.read_bytes()
                path.write_bytes(b"{}")
                with self.assertRaises(ValueError):
                    updates.setup(self.root, repair=True)
                path.write_bytes(raw)
            (self.lib / "inventory.json").unlink()
            with self.assertRaises(ValueError):
                updates.setup(self.root, repair=True)
            assemble.assert_not_called()
        self.assertEqual(self.notes.read_text(), "personal")

    def test_repair_refuses_linked_caption_directory_even_when_the_file_is_missing(self):
        original = self.root / "elsewhere"
        original.mkdir()
        captions = self.lib / "captions"
        captions.rename(self.root / "original")
        try:
            captions.symlink_to(original, target_is_directory=True)
        except OSError as err:
            self.skipTest(f"Symlinks unavailable ({err})")
        with patch.object(snapshot, "assemble") as assemble, self.assertRaisesRegex(ValueError, "linked"):
            updates.setup(self.root, repair=True)
        assemble.assert_not_called()
        self.assertTrue(captions.is_symlink())

    def test_corrupt_or_interrupted_repair_preserves_the_original_library(self):
        self.notes.write_text("personal")
        damaged = self.lib / "study.sqlite3"
        damaged.write_bytes(b"damaged")
        part = self.root / "library.zip.001"
        data = part.read_bytes()
        part.write_bytes(data[:-1])
        with self.assertRaisesRegex(ValueError, "Could not verify"):
            updates.setup(self.root, repair=True)
        part.write_bytes(data)
        unpack = snapshot.unpack
        rename = Path.rename

        def corrupt(dest):
            unpack(dest)
            (dest / "topics.json").write_bytes(b"oops")

        def interrupt(path, target):
            if path.parent.name.startswith(".snapshot-stage-"):
                raise KeyboardInterrupt
            return rename(path, target)

        with patch.object(snapshot, "unpack", corrupt), self.assertRaisesRegex(ValueError, "Checksum"):
            updates.setup(self.root, repair=True)
        with patch.object(Path, "rename", interrupt), self.assertRaises(KeyboardInterrupt):
            updates.setup(self.root, repair=True)
        self.assertEqual(damaged.read_bytes(), b"damaged")
        self.assertEqual(self.notes.read_text(), "personal")
        self.assertFalse(list(self.root.glob(".snapshot-stage-*")))
        updates.setup(self.root, repair=True)
        snapshot.verify()

    def test_start_rejects_truncated_or_unreadable_active_indexes(self):
        for name in (*snapshot.DATABASES, "arguments/arguments.sqlite3", "arguments/evidence.sqlite3"):
            path = self.lib / name
            good = path.read_bytes()
            for damaged in (good[:-1], bytes(len(good))):
                output = io.StringIO()
                path.write_bytes(damaged)
                with self.subTest(name=name, size=len(damaged)), redirect_stdout(output):
                    with patch.dict(os.environ, KJV_STUDY_OFFLINE="1"):
                        with self.assertRaises((ValueError, sqlite3.Error)):
                            updates.start()
                        if len(damaged) != len(good):
                            with self.assertRaisesRegex(ValueError, "Wrong size"):
                                updates.prepare(study=True)
                    with self.serve(self.pin), self.assertRaises((ValueError, sqlite3.Error)):
                        updates.start()
                    self.assertNotIn("ready with", output.getvalue().lower())
                path.write_bytes(good)

    def test_start_checks_caption_files_without_scanning_them_on_each_search(self):
        path = self.lib / "captions" / "aa" / ("a" * 16 + ".vtt.gz")
        good = path.read_bytes()
        with patch.dict(os.environ, KJV_STUDY_OFFLINE="1"):
            for damaged in (None, good[:-1]):
                with self.subTest(damaged=damaged):
                    if damaged is None:
                        path.unlink()
                    else:
                        path.write_bytes(damaged)
                    updates.prepare(study=True)
                    with self.assertRaisesRegex(ValueError, "captions/aa/"):
                        updates.start()
                    path.write_bytes(good)
            updates.start()

    def test_failed_upgrade_never_reports_a_damaged_fallback_ready(self):
        release = self.package(3)
        path = self.lib / "study.sqlite3"
        size = path.stat().st_size
        for damaged in (None, b"partial", bytes(size)):
            if damaged is None:
                path.unlink()
            else:
                path.write_bytes(damaged)
            output = io.StringIO()
            with self.serve(release), patch.object(snapshot, "assemble", side_effect=ValueError("broken part")):
                with redirect_stdout(output), self.assertRaisesRegex(ValueError, "broken part"):
                    updates.start()
            self.assertNotIn("ready with", output.getvalue().lower())
            self.assertFalse((self.root / ".snapshot-checked").exists())

    def test_conflicting_receipts_and_retagged_manifests_are_rejected(self):
        receipt = self.lib / "release.json"
        changed_part = dict(self.pin["parts"][0], sha256="0" * 64)
        for manifest in (dict(self.pin, passages=999), dict(self.pin, tag="library-v3"),
                         dict(self.pin, parts=[changed_part])):
            with self.subTest(tag=manifest["tag"]):
                receipt.write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError, "Conflicting"):
                    updates.local_manifest()
                receipt.write_text(json.dumps(self.pin))
                with self.serve(manifest), patch.object(snapshot, "install") as install:
                    updates.start()
                    install.assert_not_called()
                self.assertEqual(snapshot.MANIFEST, self.pin)
                self.assertEqual((self.root / ".snapshot-checked").read_text(), "retry")

    def test_optional_part_metadata_is_compatible_with_older_receipts(self):
        annotated = dict(self.pin, parts=[dict(self.pin["parts"][0], description="archive")])
        with patch.object(updates, "PIN", annotated), patch.dict(os.environ, KJV_STUDY_OFFLINE="1"):
            updates.prepare(study=True)
            self.assertEqual(updates.local_manifest(), self.pin)

    def test_locked_cache_after_activation_does_not_revert_to_old_receipt(self):
        release = self.package(3)
        unlink = Path.unlink

        def locked_cache(path, *args, **kwargs):
            if path == snapshot.CACHE:
                raise PermissionError("cache locked")
            return unlink(path, *args, **kwargs)

        warning = io.StringIO()
        with self.serve(release), patch.object(Path, "unlink", locked_cache), redirect_stderr(warning):
            updates.start()
        self.assertIn("cache locked", warning.getvalue())
        self.assertEqual(snapshot.MANIFEST, release)
        self.assertEqual(updates.local_manifest(), release)
        snapshot.verify()

    def test_incompatible_indexes_keep_current_release_even_with_valid_checksums(self):
        for version, sql in enumerate((
            "DELETE FROM meta WHERE key='version'",
            "UPDATE verses SET text='different'",
            "DELETE FROM kjv_search",
            "UPDATE kjv_search SET rowid=42",
            "UPDATE spoken SET rowid=42",
            "UPDATE passages SET sermon=NULL",
            "DROP TABLE refs",
            "ALTER TABLE arguments RENAME COLUMN marker TO old_marker",
            "ALTER TABLE arguments RENAME COLUMN anchor TO old_anchor",
            "ALTER TABLE sermons ADD COLUMN other",
            "UPDATE sermons SET id='cccccccccccccccc'",
            "UPDATE sermons SET id=NULL",
            "UPDATE sermons SET id=123",
            "INSERT INTO sermons(id,local) VALUES('bbbbbbbbbbbbbbbb',0)",
            "INSERT INTO sermons(id,local) VALUES('bad',0)",
            "INSERT INTO sermons(id,local,excluded) VALUES('AAAAAAAAAAAAAAAA',0,'excluded')",
        ), 3):
            with self.subTest(sql=sql), self.serve(self.package(version, sql)):
                updates.start()
                self.assertEqual(updates.local_manifest(), self.pin)
                snapshot.require_current()

    def test_uncaptioned_ids_are_allowed_when_unique(self):
        release = self.package(3, "INSERT INTO sermons(id,local) VALUES('cccccccccccccccc',0)")
        with self.serve(release):
            updates.start()
        self.assertEqual(updates.local_manifest(), release)

    def test_copy_must_link_to_the_owner_of_its_exact_text(self):
        # A copy can precede its original in another catalog.
        with patch.dict(snapshot.MANIFEST, recordings=1):
            with closing(sqlite3.connect(self.lib / "study.sqlite3")) as c:
                c.execute("UPDATE sermons SET duplicate_of=?", ("b" * 16,))
                c.commit()
                with self.assertRaisesRegex(ValueError, "Invalid transcript copy"):
                    snapshot.probe(self.lib)
                c.execute("UPDATE sermons SET digest='digest-b'")
                c.commit()
                snapshot.probe(self.lib)
                c.execute("UPDATE sermons SET duplicate_of=?", ("c" * 16,))
                c.commit()
                with self.assertRaisesRegex(ValueError, "Invalid transcript copy"):
                    snapshot.probe(self.lib)

    def test_unreadable_zip_keeps_current_release(self):
        release = self.package(3)
        for error in (RuntimeError("missing compression module"), NotImplementedError(),
                      EOFError(), zlib.error("invalid compressed data")):
            with self.subTest(error=error), self.serve(release), patch.object(
                zipfile.ZipFile, "open", side_effect=error
            ):
                updates.start()
                self.assertEqual(updates.local_manifest(), self.pin)
                snapshot.require_current()

    def test_unknown_format_and_bad_manifest_do_not_install(self):
        with patch.object(snapshot, "install") as install:
            for changes in (dict(reader_format=2), dict(tag="../invalid"), dict(recordings=True),
                            dict(zip_sha256="../hash"), dict(parts=[]), dict(download_bytes=30),
                            dict(inventory_sha256="a" * 64)):
                with self.subTest(changes=changes), self.serve(dict(self.pin, **changes)):
                    updates.start()
                    snapshot.require_current()
            install.assert_not_called()

    def test_refuse_receipt_not_bound_to_installed_data(self):
        (self.lib / "release.json").write_text(json.dumps(self.package(3)))
        with self.assertRaisesRegex(ValueError, "receipt does not match"):
            updates.prepare(study=False)


if __name__ == "__main__":
    unittest.main()
