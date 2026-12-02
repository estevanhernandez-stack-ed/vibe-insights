# tests/spellings.py
"""Other ways to type one folder, shared by the config, scan and CLI tests."""
import os
from pathlib import Path

import pytest


# Other ways to type one folder. The source wall must treat them all as the
# same source (review X5-1). The last two only mean something on Windows.
SPELLINGS = ["forward-slashes", "trailing-separator", "trailing-forward-slash",
             "tilde", "tilde-trailing-slash", "lower-case-drive", "other-case"]


def respell(path: Path, home: Path, spelling: str) -> str:
    """`path` (which sits under `home`, the temp home) typed another way."""
    native = str(path)
    tilde = "~/" + path.relative_to(home).as_posix()
    if spelling == "forward-slashes":
        return native.replace("\\", "/")
    if spelling == "trailing-separator":
        return native + os.sep
    if spelling == "trailing-forward-slash":
        return native.replace("\\", "/") + "/"
    if spelling == "tilde":
        return tilde
    if spelling == "tilde-trailing-slash":
        return tilde + "/"
    if os.name != "nt":
        pytest.skip("drive letters and case-insensitive paths are Windows-only")
    if spelling == "lower-case-drive":
        assert native[1] == ":"
        return native[0].swapcase() + native[1:]
    if spelling == "other-case":
        return native.swapcase()
    raise ValueError(spelling)
