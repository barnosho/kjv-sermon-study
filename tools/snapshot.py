"""Install a checksummed, read-only study snapshot. No GitHub account required."""

import hashlib
import http.client
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import urllib.request
import zipfile
import zlib
from contextlib import closing, contextmanager
from itertools import zip_longest
from pathlib import Path

from tools.core import LIB, ROOT, connect, verses

RELEASES = "https://github.com/barnosho/kjv-sermon-study/releases/download"
MANIFEST = json.loads((ROOT / "snapshot.json").read_bytes())
CACHE = ROOT / (".snapshot-" + MANIFEST["zip_sha256"])
V1_INVENTORY = "a1f0d8763ae015ccadff350ff13d1a3e99113dbfdf1a1e5e96fcc76dcee30b5e"
V2_INVENTORY = "e0b7d66cea0c830ab697c71e1ae6ffc5e62956cb94ac2d7ea1623a57a8548ba0"
DATABASES = ("study.sqlite3", "supplements/study.sqlite3")
REQUIRED = {
    *DATABASES, "catalog.jsonl", "supplements/catalog.jsonl",
    "labels.jsonl", "review.jsonl", "topics.json",
    "arguments/arguments.sqlite3", "arguments/evidence.sqlite3",
}
BLOCK = 1024 * 1024
MANIFEST_LIMIT = 256 * 1024


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(stream, size, dest=None):
    """Read exactly size bytes, optionally copying them, and reject trailing bytes."""
    h = hashlib.sha256()
    remaining = size
    while remaining:
        block = stream.read(min(BLOCK, remaining))
        check(block, "Incomplete file.")
        h.update(block)
        if dest is not None:
            dest.write(block)
        remaining -= len(block)
    check(not stream.read(1), "Unexpected extra data.")
    return h.hexdigest()


def source(part, folder):
    name = part["name"]
    check(re.fullmatch(r"library\.zip\.\d{3}", name), "Unexpected release filename.")
    if folder is not None:
        return (Path(folder) / name).open("rb")
    url = f"{RELEASES}/{MANIFEST['tag']}/{name}"
    req = urllib.request.Request(url, headers={"User-Agent": "kjv-sermon-study/1"})
    return urllib.request.urlopen(req, timeout=90)


def assemble(folder):
    """Retain verified parts in a single archive between runs."""
    check(not CACHE.is_symlink(), "Refusing a linked download cache.")
    with CACHE.open("r+b" if CACHE.exists() else "x+b") as out:
        offset = 0
        total = len(MANIFEST["parts"])
        for i, part in enumerate(MANIFEST["parts"], 1):
            size = part["size"]
            out.seek(offset)
            if hashlib.sha256(out.read(size)).hexdigest() != part["sha256"]:
                out.seek(offset)
                out.truncate()
                free = shutil.disk_usage(ROOT).free
                need = MANIFEST["download_bytes"] - offset + MANIFEST["expanded_bytes"]
                check(free > need + 128 * BLOCK, "Allow 4 GB of free space for setup.")
                print(f"Getting part {i}/{total} ...", flush=True)
                attempts = 1 if folder is not None else 3
                for attempt in range(attempts):
                    try:
                        with source(part, folder) as incoming:
                            sha = digest(incoming, size, out)
                        check(sha == part["sha256"], "Part checksum mismatch.")
                        break
                    except (OSError, http.client.HTTPException, ValueError) as err:
                        out.seek(offset)
                        out.truncate()
                        if attempt == attempts - 1:
                            raise ValueError(
                                f"Could not verify {part['name']} ({err}). "
                                "Run setup again to resume, or use setup --from-dir DIR."
                            ) from err
                        time.sleep(2 ** attempt)
            offset += size
        out.truncate(offset)
        out.seek(0)
        check(digest(out, MANIFEST["download_bytes"]) == MANIFEST["zip_sha256"],
              "Archive checksum mismatch.")


def inventory(raw):
    check(hashlib.sha256(raw).hexdigest() == MANIFEST["inventory_sha256"],
          "Unexpected inventory. Run python3 bible.py start or install in a fresh checkout.")
    files = json.loads(raw)
    check(isinstance(files, dict) and len(files) == MANIFEST["files"] and REQUIRED <= files.keys(),
          "Incomplete inventory.")
    check(all(isinstance(v, list) and len(v) == 2 and type(v[0]) is int and v[0] >= 0
              and isinstance(v[1], str) and re.fullmatch(r"[a-f0-9]{64}", v[1])
              for v in files.values()), "Invalid inventory entry.")
    check(sum(v[0] for v in files.values()) == MANIFEST["expanded_bytes"], "Wrong total size.")
    for name in files.keys() - REQUIRED:
        check(re.fullmatch(r"captions/([0-9a-f]{2})/\1[0-9a-f]{14}\.vtt\.gz", name),
              "Invalid caption path.")
    check(len(files) - len(REQUIRED) == MANIFEST["caption_files"], "Wrong caption count.")
    return files


def unpack(dest):
    with zipfile.ZipFile(CACHE) as z:
        names = z.namelist()
        check(len(names) == len(set(names)), "Duplicate archive member.")
        check("inventory.json" in names and z.getinfo("inventory.json").file_size < 4 * BLOCK,
              "Missing or invalid inventory.")
        raw = z.read("inventory.json")
        files = inventory(raw)
        check(set(names) == set(files) | {"inventory.json"}, "Unexpected archive contents.")
        for name, (size, sha) in files.items():
            entry = z.getinfo(name)
            check(entry.file_size == size and not stat.S_ISLNK(entry.external_attr >> 16),
                  f"Invalid archive entry {name}")
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(entry) as src, target.open("xb") as out:
                check(digest(src, size, out) == sha, f"Corrupt file {name}")
        (dest / "inventory.json").write_bytes(raw)


def preflight():
    with closing(sqlite3.connect(":memory:")) as c:
        try:
            c.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
        except sqlite3.Error as err:
            raise ValueError("This Python needs SQLite with FTS5 full-text search.") from err


def probe(root):
    catalog_ids, owners, copies = set(), {}, []
    # Counts alone cannot detect an archive with a different set of caption IDs.
    captions = {name for name in inventory((root / "inventory.json").read_bytes())
                if name.startswith("captions/")}
    passages = 0
    columns = None
    for name in DATABASES:
        try:
            db = connect(root / name)
        except SystemExit as exc:
            raise ValueError(f"Incompatible release database: {name}") from exc
        with closing(db) as c:
            # The reader combines the two catalogs with SELECT * UNION ALL.
            layout = [r[1] for r in c.execute("PRAGMA table_info(sermons)")]
            if columns is None:
                columns = layout
                indexed = c.execute("SELECT book_id, book, chapter, verse, text FROM verses "
                                    "ORDER BY book_id, chapter, verse")
                check(all(row is not None and tuple(row) == verse
                          for row, verse in zip_longest(indexed, verses())),
                      "Indexed KJV differs from the bundled text.")
                check(c.execute("SELECT 1 FROM kjv_search k JOIN verses v ON v.rowid=k.rowid "
                                "WHERE kjv_search MATCH 'faith' AND v.text LIKE '%faith%' LIMIT 1").fetchone(),
                      "KJV full-text search failed.")
            check(layout == columns, "Incompatible sermon catalog columns.")
            c.execute("SELECT r.book_id, r.chapter, r.verse, r.kind, p.start, p.stop, p.body, "
                      "s.title, s.preacher, s.folder, s.duration, s.url, s.vtt_url, s.issue "
                      "FROM refs r JOIN passages p ON p.id=r.passage JOIN sermons s ON s.id=p.sermon LIMIT 0")
            # ID lookups include uncaptioned listings. A collision there can
            # make a valid recording in the other catalog ambiguous.
            recordings = 0
            for sid, searchable, duplicate, digest_value in c.execute(
                "SELECT id, local=1 AND excluded IS NULL, duplicate_of, digest FROM sermons"
            ):
                check(isinstance(sid, str) and re.fullmatch(r"[a-f0-9]{16}", sid),
                      f"Invalid sermon ID in {name}.")
                check(sid not in catalog_ids, f"Duplicate sermon ID in {name}: {sid}")
                catalog_ids.add(sid)
                if not searchable:
                    continue
                path = f"captions/{sid[:2]}/{sid}.vtt.gz"
                check(path in captions, f"Missing caption in {name}: {sid}")
                captions.remove(path)
                if duplicate is not None:
                    copies.append((sid, duplicate, digest_value))
                    continue
                check(digest_value and digest_value not in owners, "Missing or duplicate transcript digest.")
                owners[digest_value] = sid
                recordings += 1
            if name.startswith("supplements/"):
                check(recordings == MANIFEST["supplemental"], "Unexpected supplement count.")
            passages += c.execute("SELECT count(*) FROM passages").fetchone()[0]
            check(c.execute("SELECT 1 FROM spoken JOIN passages p ON p.id=spoken.rowid "
                            "JOIN sermons s ON s.id=p.sermon WHERE spoken MATCH 'faith' "
                            "AND s.local=1 AND s.excluded IS NULL AND p.body LIKE '%faith%' LIMIT 1").fetchone(),
                  f"Full-text search failed in {name}.")
    # Check the two saved-note indexes before activating a new data format.
    for name, query in (
        ("arguments", "SELECT a.id, a.sid, a.speaker, a.claim, a.status, a.marker, a.refs, a.anchor, "
                      "s.url, s.digest, s.availability FROM arguments a "
                      "JOIN sources s ON s.id=a.sid LIMIT 0"),
        ("evidence", "SELECT sid, start, pivot, relation, connector FROM moves LIMIT 0"),
    ):
        path = root / "arguments" / f"{name}.sqlite3"
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as c:
            c.execute(query)
    check(not captions, "The release contains captions absent from the search catalogs.")
    for sid, original, digest_value in copies:
        check(owners.get(digest_value) == original, f"Invalid transcript copy {sid}.")
    check(len(owners) == MANIFEST["recordings"] and passages == MANIFEST["passages"],
          "Coverage differs from the pinned library.")
    return f"{len(owners):,} indexed transcripts and {passages:,} passages"


def installed_inventory():
    path = LIB / "inventory.json"
    check(not LIB.is_symlink() and not path.is_symlink() and path.is_file()
          and path.stat().st_size < 4 * BLOCK,
          "No managed library here. Run python3 bible.py setup in a fresh checkout.")
    return path.read_bytes()


def require_current(*, check_indexes=False):
    """Check required file sizes for searches and exercise the indexes at startup."""
    if not LIB.exists() and not LIB.is_symlink():
        raise ValueError("Install the study library with python3 bible.py start")
    files = inventory(installed_inventory())
    for name in (files if check_indexes else REQUIRED):
        path = LIB / name
        check(path.is_file() and path.resolve() == path,
              f"Missing or linked file {name}. For missing files run python3 bible.py setup --repair.")
        check(path.stat().st_size == files[name][0],
              f"Wrong size for {name}. Run python3 bible.py setup --repair.")
    if check_indexes:
        probe(LIB)


def verify_files(root, files):
    for name, (size, sha) in files.items():
        p = root / name
        check(p.is_file() and p.resolve() == p, f"Missing or linked file {name}")
        with p.open("rb") as src:
            check(digest(src, size) == sha, f"Checksum failed for {name}")


def verify():
    preflight()
    files = inventory(installed_inventory())
    verify_files(LIB, files)
    print(f"Verified {len(files):,} files. Ready with {probe(LIB)}.")


def prior_files(previous, *, repair):
    """Only explicit same-release repair can tolerate missing managed files."""
    raw = installed_inventory()
    check(hashlib.sha256(raw).hexdigest() == previous, "Library changed during setup.")
    if repair:
        files = inventory(raw)
        receipt = LIB / "release.json"
        if receipt.exists() or receipt.is_symlink():
            check(not receipt.is_symlink() and receipt.is_file() and receipt.stat().st_size <= MANIFEST_LIMIT
                  and json.loads(receipt.read_bytes()) == MANIFEST, "Release receipt changed during repair.")
        else:
            check(previous == V2_INVENTORY and MANIFEST["tag"] == "library-v2", "Missing release receipt.")
    else:
        files = json.loads(raw)
        check(isinstance(files, dict) and "study.sqlite3" in files, "Invalid prior inventory.")
    for name in files:
        path = LIB / name
        check(path.is_relative_to(LIB) and not path.is_symlink() and path.resolve() == path
              and (path.is_file() or (repair and not path.exists())), f"Missing or linked prior file {name}")
    return files


def activate(dest, previous, *, repair=False):
    """Keep the previous managed library intact, even if the second rename fails."""
    backup = None
    if previous is not None:
        prior_files(previous, repair=repair)
        backup = Path(tempfile.mkdtemp(prefix=".snapshot-backup-", dir=ROOT)) / "library"
    try:
        if backup is not None:
            LIB.rename(backup)
        check(not LIB.exists() and not LIB.is_symlink(), "Library already exists.")
        dest.rename(LIB)
    except BaseException:
        if backup is not None and backup.exists() and not (LIB.exists() or LIB.is_symlink()):
            backup.rename(LIB)
        raise
    if backup is not None:
        print(f"Previous library preserved in {backup.relative_to(ROOT)}.")


@contextmanager
def install_lock():
    """Serialize cache and library changes. Closing the handle releases the OS lock."""
    path = ROOT / ".snapshot-install.lock"
    check(not path.is_symlink() and (not path.exists() or path.is_file()),
          "Refusing an invalid setup lock file.")
    # Keep the same lock file between runs so two processes cannot lock different inodes.
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as err:
            raise ValueError("Cannot lock study library. Another setup may be running. Retry shortly.") from err
        yield


@install_lock()
def install(folder=None, *, previous=None, repair=False):
    """Accept legacy pins or a prior inventory hash validated by the update caller."""
    current = None
    if repair:
        current = MANIFEST["inventory_sha256"]
        files = prior_files(current, repair=True)
    elif LIB.exists() or LIB.is_symlink():
        current = hashlib.sha256(installed_inventory()).hexdigest()
        if current == MANIFEST["inventory_sha256"]:
            verify()
            return
        legacy = {V1_INVENTORY: 1, V2_INVENTORY: 2}.get(current)
        if legacy is not None:
            tag = re.fullmatch(r"library-v([1-9][0-9]*)", MANIFEST["tag"])
            check(tag and int(tag[1]) > legacy, "Refusing to replace a newer or same-version library.")
        else:
            check(current == previous, "Unexpected inventory. Use a fresh checkout for a different snapshot.")
    preflight()
    assemble(folder)
    print("Checking and installing the library ...", flush=True)
    with tempfile.TemporaryDirectory(prefix=".snapshot-stage-", dir=ROOT) as temp:
        dest = Path(temp) / "library"
        dest.mkdir()
        try:
            unpack(dest)
        except (zipfile.BadZipFile, RuntimeError, EOFError, zlib.error) as err:
            raise ValueError(f"Damaged or unsupported archive ({str(err) or type(err).__name__})") from err
        if repair:
            verify_files(dest, files)
        summary = probe(dest)
        with (dest / "release.json").open("x", encoding="utf-8") as receipt:
            json.dump(MANIFEST, receipt, indent=2)
            receipt.write("\n")
        activate(dest, current, repair=repair)
    # The new library is active. A locked download cache cannot undo activation.
    try:
        CACHE.unlink(missing_ok=True)
    except OSError as err:
        print(f"Could not remove the download cache ({err}).", file=sys.stderr)
    print(f"Ready with {summary}.")
