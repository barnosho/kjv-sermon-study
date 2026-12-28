"""Available filters in the published index of possible reasoning cues."""

from tools.core import LIB

LEADS = LIB / "arguments" / "evidence.sqlite3"
RELATIONS = ("reason", "consequence", "interpretation", "challenge", "contrast", "application")
