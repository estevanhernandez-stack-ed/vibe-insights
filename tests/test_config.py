# tests/test_config.py
import json
from pathlib import Path

import pytest

from vibe_insights import config

from tests.spellings import SPELLINGS, respell


def _make_home(tmp_path, name, with_projects=True):
    d = tmp_path / name
    (d / "projects").mkdir(parents=True) if with_projects else d.mkdir()
    return d


def test_discover_sources_defaults_all_personal(tmp_path):
    _make_home(tmp_path, ".claude")
    _make_home(tmp_path, ".claude-personal")
    _make_home(tmp_path, ".claude-server-commander", with_projects=False)
    sources = config.discover_sources(home=tmp_path)
    by_path = {Path(s["path"]).name: s for s in sources}
    # No more ".claude == work" — every discovered source is personal by default.
    assert by_path[".claude"]["private"] is False
    assert by_path[".claude-personal"]["private"] is False
    # no projects/ dir => not a source
    assert ".claude-server-commander" not in by_path


def test_build_config_new_schema(tmp_path):
    _make_home(tmp_path, ".claude-personal")
    cfg = config.build_config(home=tmp_path, machine="testbox",
                              data_dir=tmp_path / ".vibe-insights")
    assert cfg["machine"] == "testbox"
    assert cfg["dataDir"].endswith(".vibe-insights")
    assert cfg["advanced"]["sources"] == [
        {"path": str(tmp_path / ".claude-personal"), "private": False}
    ]
    assert cfg["advanced"]["private_repos"] == []
    # legacy keys are gone from freshly-built config
    assert "homes" not in cfg and "work_repos" not in cfg


def test_build_config_includes_decisions_default(tmp_path):
    _make_home(tmp_path, ".claude-personal")
    cfg = config.build_config(home=tmp_path, machine="m", data_dir=tmp_path / ".vi")
    assert cfg["decisions"] == {"source": "none"}


def test_build_config_includes_voice_default(tmp_path):
    _make_home(tmp_path, ".claude-personal")
    cfg = config.build_config(home=tmp_path, machine="m", data_dir=tmp_path / ".vi")
    assert cfg["voice"] is None


def test_normalize_new_schema_passthrough():
    cfg = {"machine": "m", "dataDir": "/d",
           "decisions": {"source": "none"}, "voice": None,
           "advanced": {"sources": [{"path": "/h/.claude-work", "private": True}],
                        "private_repos": ["employer/api"]}}
    norm = config.normalize_config(cfg)
    assert norm["sources"] == [{"path": "/h/.claude-work", "private": True}]
    assert norm["private_repos"] == ["employer/api"]
    assert norm["machine"] == "m" and norm["dataDir"] == "/d"


def test_normalize_legacy_schema_maps_walled_to_private():
    legacy = {"machine": "m", "dataDir": "/d",
              "homes": [{"path": "/h/.claude", "account": "work", "walled": True},
                        {"path": "/h/.claude-personal", "account": "personal", "walled": False}],
              "work_repos": ["employer/api"],
              "decisions": {"source": "none"}, "voice": None}
    norm = config.normalize_config(legacy)
    assert norm["sources"] == [{"path": "/h/.claude", "private": True},
                               {"path": "/h/.claude-personal", "private": False}]
    assert norm["private_repos"] == ["employer/api"]


def test_normalize_no_advanced_discovers_personal(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    _make_home(tmp_path, ".claude")
    cfg = {"machine": "m", "dataDir": "/d", "decisions": {"source": "none"}, "voice": None}
    norm = config.normalize_config(cfg)
    assert norm["sources"] == [{"path": str(tmp_path / ".claude"), "private": False}]
    assert norm["private_repos"] == []


def test_load_config_returns_normalized(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({
        "machine": "m", "dataDir": "/d",
        "homes": [{"path": "/h/.claude", "account": "work", "walled": True}],
        "work_repos": ["e/r"], "decisions": {"source": "none"}, "voice": None,
    }), encoding="utf-8")
    cfg = config.load_config(p)
    assert cfg["sources"] == [{"path": "/h/.claude", "private": True}]
    assert cfg["private_repos"] == ["e/r"]


def test_set_private_repo_writes_advanced(tmp_path):
    p = tmp_path / "config.json"
    config.write_config(p, config.build_config(home=tmp_path, machine="m",
                                                data_dir=tmp_path / ".vi"))
    config.set_private(p, repo="owner/api")
    raw = json.loads(p.read_text(encoding="utf-8"))
    assert "owner/api" in raw["advanced"]["private_repos"]


def test_set_private_source_marks_private(tmp_path):
    _make_home(tmp_path, ".claude-work")
    p = tmp_path / "config.json"
    config.write_config(p, config.build_config(home=tmp_path, machine="m",
                                                data_dir=tmp_path / ".vi"))
    config.set_private(p, source=str(tmp_path / ".claude-work"))
    raw = json.loads(p.read_text(encoding="utf-8"))
    src = {s["path"]: s for s in raw["advanced"]["sources"]}
    assert src[str(tmp_path / ".claude-work")]["private"] is True


def test_init_config_preserves_private_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    _make_home(tmp_path, ".claude")
    _make_home(tmp_path, ".claude-work")
    p = tmp_path / "config.json"
    config.write_config(p, config.init_config(p))          # fresh: both personal
    config.set_private(p, source=str(tmp_path / ".claude-work"))
    cfg = config.init_config(p)                            # re-init, NO rediscover
    src = {s["path"]: s["private"] for s in cfg["advanced"]["sources"]}
    assert src[str(tmp_path / ".claude-work")] is True      # preserved
    assert src[str(tmp_path / ".claude")] is False


def test_init_config_folds_in_new_source_as_personal(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    _make_home(tmp_path, ".claude")
    p = tmp_path / "config.json"
    config.write_config(p, config.init_config(p))
    config.set_private(p, source=str(tmp_path / ".claude"))
    _make_home(tmp_path, ".claude-new")                    # appears later
    cfg = config.init_config(p)
    src = {s["path"]: s["private"] for s in cfg["advanced"]["sources"]}
    assert src[str(tmp_path / ".claude")] is True           # preserved
    assert src[str(tmp_path / ".claude-new")] is False      # new -> personal


def test_init_config_rediscover_resets_sources_keeps_repos(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    _make_home(tmp_path, ".claude")
    p = tmp_path / "config.json"
    config.write_config(p, config.init_config(p))
    config.set_private(p, source=str(tmp_path / ".claude"))
    config.set_private(p, repo="owner/api")
    cfg = config.init_config(p, rediscover=True)
    src = {s["path"]: s["private"] for s in cfg["advanced"]["sources"]}
    assert src[str(tmp_path / ".claude")] is False          # rediscover resets source flags
    assert cfg["advanced"]["private_repos"] == ["owner/api"] # but private_repos preserved


def test_init_config_fresh_when_no_file(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    _make_home(tmp_path, ".claude")
    p = tmp_path / "config.json"  # does not exist yet
    cfg = config.init_config(p)
    assert cfg["advanced"]["sources"] == [{"path": str(tmp_path / ".claude"), "private": False}]


# --- review X5-1: a source is the folder, however its path is typed ---------

def _config_with_work_source(home, stored_path=None, private=False):
    """Write a config under the temp home with a personal `.claude` source and
    a `.claude-work` source stored as `stored_path` (default: native path)."""
    _make_home(home, ".claude")
    work = _make_home(home, ".claude-work")
    p = home / "config.json"
    config.write_config(p, {
        "machine": "m", "dataDir": str(home / ".vi"),
        "decisions": {"source": "none"}, "voice": None,
        "advanced": {"sources": [
            {"path": str(home / ".claude"), "private": False},
            {"path": stored_path or str(work), "private": private}],
            "private_repos": []}})
    return p, work


@pytest.mark.parametrize("spelling", SPELLINGS)
def test_source_key_is_the_same_for_every_spelling(temp_home, spelling):
    work = _make_home(temp_home, ".claude-work")
    assert config.source_key(respell(work, temp_home, spelling)) == config.source_key(str(work))
    assert config.source_key(str(work)) != config.source_key(str(temp_home / ".claude"))


@pytest.mark.parametrize("spelling", SPELLINGS)
def test_set_private_source_matches_other_spellings(temp_home, spelling):
    p, work = _config_with_work_source(temp_home)
    config.set_private(p, source=respell(work, temp_home, spelling))
    raw = json.loads(p.read_text(encoding="utf-8"))
    # walled, and the stored path is still the string that was in the file
    assert raw["advanced"]["sources"] == [
        {"path": str(temp_home / ".claude"), "private": False},
        {"path": str(work), "private": True}]


def test_set_private_source_matches_a_tilde_path_stored_in_config(temp_home):
    p, work = _config_with_work_source(temp_home, stored_path="~/.claude-work")
    config.set_private(p, source=str(work))
    raw = json.loads(p.read_text(encoding="utf-8"))
    assert raw["advanced"]["sources"][1] == {"path": "~/.claude-work", "private": True}


def test_set_private_source_no_match_raises_and_writes_nothing(temp_home):
    p, _work = _config_with_work_source(temp_home)
    before = p.read_bytes()
    with pytest.raises(config.SourceNotFound) as exc:
        config.set_private(p, repo="some-repo", source=str(temp_home / ".claude-nope"))
    assert p.read_bytes() == before          # not even the repo was added
    assert ".claude-nope" in str(exc.value)


def test_set_private_source_no_match_leaves_a_legacy_file_unmigrated(temp_home):
    p = temp_home / "config.json"
    p.write_text(json.dumps({
        "machine": "m", "dataDir": str(temp_home / ".vi"),
        "homes": [{"path": str(temp_home / ".claude"), "account": "personal", "walled": False}],
        "work_repos": []}), encoding="utf-8")
    before = p.read_bytes()
    with pytest.raises(config.SourceNotFound):
        config.set_private(p, source=str(temp_home / ".claude-nope"))
    assert p.read_bytes() == before


def test_init_config_does_not_readd_a_tilde_source_as_personal(temp_home):
    # The documented config block: "~/.claude-work" marked private. A later
    # --init used to add the real folder again, as personal.
    p, _work = _config_with_work_source(temp_home, stored_path="~/.claude-work", private=True)
    cfg = config.init_config(p)
    assert cfg["advanced"]["sources"] == [
        {"path": str(temp_home / ".claude"), "private": False},
        {"path": "~/.claude-work", "private": True}]


@pytest.mark.parametrize("spelling", SPELLINGS)
def test_init_config_does_not_readd_a_respelled_source(temp_home, spelling):
    stored = respell(temp_home / ".claude-work", temp_home, spelling)
    p, _work = _config_with_work_source(temp_home, stored_path=stored, private=True)
    cfg = config.init_config(p)
    assert cfg["advanced"]["sources"] == [
        {"path": str(temp_home / ".claude"), "private": False},
        {"path": stored, "private": True}]


def test_one_folder_listed_twice_collapses_and_private_wins(temp_home):
    # What the old --init left behind: the real folder as personal, then the
    # same folder under another spelling as private. Row order must not
    # decide the wall, and the folder must not be scanned twice.
    work = _make_home(temp_home, ".claude-work")
    for rows in ([{"path": str(work), "private": False}, {"path": "~/.claude-work", "private": True}],
                 [{"path": "~/.claude-work", "private": True}, {"path": str(work), "private": False}]):
        norm = config.normalize_config({"machine": "m", "dataDir": "/d",
                                        "advanced": {"sources": rows, "private_repos": []}})
        assert norm["sources"] == [{"path": rows[0]["path"], "private": True}]
