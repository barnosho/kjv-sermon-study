"""Follow compatible data releases from the original project, even in a fork."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import sqlite3
import sys
import time
import urllib.request
from contextlib import redirect_stdout

from tools import snapshot
from tools.snapshot import check

# Never use a fork's remotes, working branch or a URL supplied by a manifest.
UPSTREAM = "https://raw.githubusercontent.com/barnosho/kjv-sermon-study/main/snapshot.json"
PIN = snapshot.MANIFEST
MAX_BYTES = snapshot.MANIFEST_LIMIT
FAILURES = (OSError, ValueError, http.client.HTTPException, sqlite3.Error)


def version(m):
    return int(m["tag"].removeprefix("library-v"))


def validate(m):
    """Bound downloads and restrict the release format before using remote fields."""
    check(isinstance(m, dict) and isinstance(m.get("tag"), str)
          and re.fullmatch(r"library-v[1-9][0-9]{0,8}", m["tag"]) and version(m) >= 2,
          "Invalid library release tag.")
    fmt = m.get("reader_format", 1 if version(m) == 2 else None)
    check(type(fmt) is int and fmt == 1, "This library needs an updated reader. Sync the reader first.")

    def sha(value):
        return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)

    check(sha(m.get("inventory_sha256")) and sha(m.get("zip_sha256")), "Invalid release checksums.")
    for key in ("recordings", "passages", "files", "supplemental", "caption_files",
                "expanded_bytes", "download_bytes"):
        check(type(m.get(key)) is int and 0 < m[key] <= 16 * 1024**3, f"Invalid {key}.")
    check(m["files"] == m["caption_files"] + len(snapshot.REQUIRED)
          and m["supplemental"] <= m["recordings"] <= m["caption_files"] < 100_000,
          "Inconsistent coverage in release manifest.")
    parts = m.get("parts")
    check(isinstance(parts, list) and 1 <= len(parts) <= 128, "Invalid release parts.")
    for i, part in enumerate(parts, 1):
        check(isinstance(part, dict) and part.get("name") == f"library.zip.{i:03}"
              and type(part.get("size")) is int and 0 < part["size"] <= 64 * 1024**2
              and sha(part.get("sha256")), "Invalid download part.")
    check(sum(p["size"] for p in parts) == m["download_bytes"], "Inconsistent download size.")
    return m


def parse(stream):
    raw = stream.read(MAX_BYTES + 1)
    check(len(raw) <= MAX_BYTES, "Oversized release manifest.")
    try:
        return validate(json.loads(raw))
    except RecursionError as err:
        raise ValueError("Invalid release manifest.") from err


def fetch():
    request = urllib.request.Request(UPSTREAM, headers={"User-Agent": "kjv-sermon-study/2"})
    with urllib.request.urlopen(request, timeout=8) as response:
        return parse(response)


def newer(a, b):
    if version(a) == version(b):
        check(a["inventory_sha256"] == b["inventory_sha256"] and a["zip_sha256"] == b["zip_sha256"],
              "Conflicting checksums for the same release. Keeping the current data.")
        fields = ("recordings", "passages", "files", "supplemental", "caption_files",
                  "expanded_bytes", "download_bytes")

        def parts(manifest):
            return [(p["name"], p["size"], p["sha256"]) for p in manifest["parts"]]

        check(all(a[key] == b[key] for key in fields) and parts(a) == parts(b),
              "Conflicting metadata for the same release.")
    else:
        check(a["inventory_sha256"] != b["inventory_sha256"] and a["zip_sha256"] != b["zip_sha256"],
              "Conflicting release tags for the same library.")
    return b if version(b) > version(a) else a


def local_manifest():
    """A verified install can be newer than the checkout. Never read a backup."""
    pin = validate(PIN)
    path = snapshot.LIB / "release.json"
    if not path.exists() and not path.is_symlink():
        return pin  # Original v2 installs predate receipts.
    check(not snapshot.LIB.is_symlink() and not path.is_symlink() and path.is_file(),
          "Invalid installed release receipt.")
    with path.open("rb") as stream:
        active = parse(stream)
    check(hashlib.sha256(snapshot.installed_inventory()).hexdigest() == active["inventory_sha256"],
          "Installed release receipt does not match the inventory.")
    newer(pin, active)  # Reject conflicting hashes for the same version.
    return active


def select(m):
    snapshot.MANIFEST = m
    snapshot.CACHE = snapshot.ROOT / (".snapshot-" + m["zip_sha256"])


def setup(folder, *, repair=False):
    active = local_manifest()
    select(active if repair else newer(active, PIN))
    if folder is None and offline():
        check(not repair, "Offline repair requires setup --repair --from-dir DIR with the installed release parts.")
        snapshot.verify()
        return
    snapshot.install(folder, previous=active["inventory_sha256"], repair=repair)


def offline():
    return os.environ.get("KJV_STUDY_OFFLINE") == "1"


def start():
    """Always check once when the agent opens a chat. Never fetch reader code."""
    active = local_manifest()
    target = newer(active, PIN)
    state = "Checked GitHub"
    if offline():
        select(active)
        snapshot.require_current(check_indexes=True)
        state = "Offline"
    else:
        try:
            target = newer(target, fetch())
        except FAILURES as err:
            print(f"Could not check for new sermons ({err}).", file=sys.stderr)
            state = "Update unconfirmed"
        select(target)
        try:
            snapshot.require_current(check_indexes=True)
        except ValueError:
            try:
                snapshot.install(previous=active["inventory_sha256"])
                snapshot.require_current()
            except FAILURES as err:
                select(active)
                try:
                    snapshot.require_current(check_indexes=True)
                except FAILURES as previous:
                    if snapshot.LIB.exists():
                        raise ValueError(f"Update failed ({err}). Existing library unavailable ({previous}).") from None
                    raise err from None
                print(f"Update failed ({err}). Using the previous library.", file=sys.stderr)
                state = "Update pending"
        _remember(state == "Checked GitHub")
    m = snapshot.MANIFEST
    print(f"{state}. {m['tag']} ready with {m['recordings']:,} transcripts and {m['passages']:,} passages.")


def _remember(success):
    # Only for direct CLI searches and agents that skip start. No user or query data.
    stamp = snapshot.ROOT / ".snapshot-checked"
    try:
        if not stamp.is_symlink() and (not stamp.exists() or stamp.is_file()):
            stamp.write_text("ok" if success else "retry", encoding="ascii")
    except OSError:
        pass  # The library is also usable in a read-only checkout.


def _due():
    stamp = snapshot.ROOT / ".snapshot-checked"
    try:
        if stamp.is_symlink() or not stamp.is_file() or stamp.stat().st_size > 5:
            return True
        seconds = 86400 if stamp.read_bytes() == b"ok" else 600
        return not 0 <= time.time() - stamp.stat().st_mtime < seconds
    except OSError:
        return True


def prepare(*, study):
    """One fallback check per day for study commands. Keep stdout machine-readable."""
    select(local_manifest())
    if study and not offline() and (_due() or not snapshot.LIB.exists()):
        with redirect_stdout(sys.stderr):
            start()
    snapshot.require_current()
