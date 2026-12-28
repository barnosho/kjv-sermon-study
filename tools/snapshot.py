"""Install a checksummed, read-only study snapshot. No GitHub account required."""

import hashlib
import http.client
import json
import re
import shutil
import sqlite3
import stat
import tempfile
import time
import urllib.request
import zipfile
from contextlib import closing
from pathlib import Path

from tools.core import LIB, ROOT, connect

RELEASES = "https://github.com/barnosho/kjv-sermon-study/releases/download"
MANIFEST = json.loads((ROOT / "snapshot.json").read_bytes())
CACHE = ROOT / (".snapshot-" + MANIFEST["zip_sha256"])
REQUIRED = {
    "study.sqlite3", "catalog.jsonl", "labels.jsonl", "review.jsonl", "topics.json",
    "arguments/arguments.sqlite3", "arguments/evidence.sqlite3",
}
BLOCK = 1024 * 1024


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
                check(free > need + 128 * BLOCK, "Allow 3 GB of free space for setup.")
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
          "Unexpected inventory. Use a fresh checkout for a different snapshot.")
    files = json.loads(raw)
    check(len(files) == MANIFEST["files"] and REQUIRED <= files.keys(), "Incomplete inventory.")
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
    with closing(connect(root / "study.sqlite3")) as c:
        count = c.execute(
            "SELECT count(*) FROM sermons WHERE local=1 AND duplicate_of IS NULL AND excluded IS NULL"
        ).fetchone()[0]
        passages = c.execute("SELECT count(*) FROM passages").fetchone()[0]
        check(count == MANIFEST["recordings"] and passages == MANIFEST["passages"],
              "Coverage differs from the pinned library.")
        check(c.execute("SELECT 1 FROM spoken WHERE spoken MATCH 'faith' LIMIT 1").fetchone(),
              "Full-text search failed.")
    return f"{count:,} indexed transcripts and {passages:,} passages"


def verify():
    preflight()
    path = LIB / "inventory.json"
    check(path.is_file() and not LIB.is_symlink() and not path.is_symlink(),
          "No managed library here. Run python3 bible.py setup in a fresh checkout.")
    files = inventory(path.read_bytes())
    for name, (size, sha) in files.items():
        p = LIB / name
        check(p.is_file() and p.resolve() == p, f"Missing or linked file {name}")
        with p.open("rb") as src:
            check(digest(src, size) == sha, f"Checksum failed for {name}")
    print(f"Verified {len(files):,} files. Ready with {probe(LIB)}.")


def install(folder=None):
    if LIB.exists() or LIB.is_symlink():
        verify()
        return
    preflight()
    assemble(folder)
    print("Checking and installing the library ...", flush=True)
    with tempfile.TemporaryDirectory(prefix=".snapshot-stage-", dir=ROOT) as temp:
        dest = Path(temp) / "library"
        dest.mkdir()
        try:
            unpack(dest)
        except zipfile.BadZipFile as err:
            raise ValueError(f"Damaged archive ({err})") from err
        summary = probe(dest)
        check(not LIB.exists() and not LIB.is_symlink(), "Library already exists.")
        dest.rename(LIB)
    CACHE.unlink()
    print(f"Ready with {summary}.")
