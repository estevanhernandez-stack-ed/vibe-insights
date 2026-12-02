# tests/conftest.py
from pathlib import Path

import pytest


@pytest.fixture
def temp_home(tmp_path, monkeypatch):
    """A synthetic user home under tmp_path. `~`, os.path.expanduser and
    Path.home() all resolve here, so a test never reaches a real config home."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    assert Path.home() == home
    return home
