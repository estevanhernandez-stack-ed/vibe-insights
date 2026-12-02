# tests/test_no_employer_name.py
"""No tracked file names the builder's employer (review X2-2).

This whole repo ships, so the name must not sit in any tracked file, this
one included. The check therefore carries only a SHA-256 digest of the
lower-cased name and compares it against every run of letters of that
length in every tracked file and file path. The digest keeps the string out
of the tree; it is not a secret.
"""
import hashlib
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
NAME_LEN = 6
NAME_SHA256 = "d7ae9de750a5640adf6e724d72643767faa73bca2941781dae9d276ff2d4b4ca"
_WINDOW = re.compile(r"(?=([a-z]{%d}))" % NAME_LEN)


def _tracked_paths() -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=REPO_ROOT,
                             capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout; tracked files cannot be listed")
    return [p for p in out.decode("utf-8").split("\0") if p]


def _names_employer(text: str) -> bool:
    windows = set(_WINDOW.findall(text.lower()))
    return any(hashlib.sha256(w.encode("ascii")).hexdigest() == NAME_SHA256
               for w in windows)


def test_no_tracked_file_names_the_employer():
    paths = _tracked_paths()
    assert paths, "git ls-files returned nothing"
    offenders = []
    for rel in paths:
        f = REPO_ROOT / rel
        if not f.is_file():
            continue
        # latin-1 never fails to decode, and the name is plain ASCII letters
        body = f.read_bytes().decode("latin-1")
        if _names_employer(rel) or _names_employer(body):
            offenders.append(rel)
    # report file paths only, never the matching line
    assert offenders == [], f"tracked files that name the employer: {offenders}"
