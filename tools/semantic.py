"""Semantic ranking of titles on a Mac with Apple's local English sentence embeddings."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from itertools import chain

from tools import supplements
from tools.core import LIB, ROOT, catalog

BIN = LIB / "meaning"
CODE = ROOT / "tools" / "meaning.swift"
VECS = LIB / "titles.vectors"


def eligible():
    from tools.audit import read_labels

    names = {x["id"]: x["title"] for x in read_labels()}
    for r in chain(catalog(), supplements.catalog()):
        r["title"] = names.get(r["id"], r["title"])
        if r["vtt_url"] and not r["excluded"] and r["title"]:
            key = hashlib.sha256((r["id"] + "|" + r["title"]).encode()).hexdigest()[:16]
            yield key, r


def build():
    if not shutil.which("swiftc"):
        raise SystemExit("Vector ranking requires Swift on macOS. Other searches work without it.")
    if not BIN.exists() or CODE.stat().st_mtime > BIN.stat().st_mtime:
        subprocess.run(["swiftc", "-O", str(CODE), "-o", str(BIN)], check=True)
    rows = "".join(json.dumps(dict(id=k, title=r["title"])) + "\n" for k, r in eligible())
    subprocess.run([BIN, "build", VECS], input=rows, text=True, check=True)


def rank(q):
    if not BIN.is_file() or not VECS.is_file():
        raise ValueError("Run python3 bible.py vectors on macOS first.")
    ids = {k: r["id"] for k, r in eligible()}
    result = subprocess.run([BIN, "search", VECS, q], capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    for line in result.stdout.splitlines():
        key, score = line.split()
        if key in ids:
            yield ids[key], float(score)
