# tests/test_scan.py
import json
from pathlib import Path

import cc_logs
from vibe_insights import scan


def _write_session(home, root_name, project, sid, lines):
    d = Path(home) / root_name / "projects" / project
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{sid}.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    return f


def _assistant(sid, ts, inp, out, cwd):
    return {"type": "assistant", "sessionId": sid, "timestamp": ts, "cwd": cwd,
            "message": {"model": "claude-opus-4-7",
                        "usage": {"input_tokens": inp, "output_tokens": out}}}


def test_private_source_walls_from_personal(tmp_path):
    _write_session(tmp_path, ".claude-work", "projA", "w1",
                   [_assistant("w1", "2026-05-20T10:00:00Z", 50, 5, "C:/work/A")])
    _write_session(tmp_path, ".claude-personal", "projB", "p1",
                   [_assistant("p1", "2026-05-21T10:00:00Z", 80, 8, "C:/me/B")])
    sources = [
        {"path": str(tmp_path / ".claude-work"), "private": True},
        {"path": str(tmp_path / ".claude-personal"), "private": False},
    ]
    records = scan.build_records(sources, machine="m")
    out = tmp_path / "data"
    counts = scan.write_indexes(records, out, "m")
    personal = json.loads((out / "synced" / "m" / "index.json").read_text())["sessions"]
    private = json.loads((out / "index.private.local.json").read_text())["sessions"]
    assert counts == {"personal": 1, "private": 1}
    assert [s["session_id"] for s in personal] == ["p1"]
    assert all(s["account"] == "personal" for s in personal)
    assert [s["session_id"] for s in private] == ["w1"]
    assert not (out / "synced" / "m" / "index.private.local.json").exists()


def test_private_repos_reclassify_by_repo(tmp_path):
    _write_session(tmp_path, ".claude", "proj", "s_personal",
                   [_assistant("s_personal", "2026-05-20T12:00:00Z", 10, 1, "C:/x/my-hub")])
    _write_session(tmp_path, ".claude", "proj2", "s_priv",
                   [_assistant("s_priv", "2026-05-20T12:00:00Z", 10, 1, "C:/x/employer-api")])
    sources = [{"path": str(tmp_path / ".claude"), "private": False}]
    recs = scan.build_records(sources, machine="m", private_repos=["employer-api"])
    by_id = {r.session_id: r for r in recs.values()}
    assert by_id["s_personal"].walled is False and by_id["s_personal"].account == "personal"
    assert by_id["s_priv"].walled is True and by_id["s_priv"].account == "private"


def _private_and_personal_sources(tmp_path):
    """One private source and one personal source. Each holds a session in a
    repo that is NOT on private_repos; the personal source also holds a
    session in the listed repo `side-gig`."""
    _write_session(tmp_path, ".claude-work", "projA", "w_unlisted",
                   [_assistant("w_unlisted", "2026-05-20T10:00:00Z", 50, 5, "C:/work/client-app")])
    _write_session(tmp_path, ".claude-personal", "projB", "p_unlisted",
                   [_assistant("p_unlisted", "2026-05-21T10:00:00Z", 80, 8, "C:/me/my-hub")])
    _write_session(tmp_path, ".claude-personal", "projC", "p_listed",
                   [_assistant("p_listed", "2026-05-22T10:00:00Z", 20, 2, "C:/me/side-gig")])
    return [
        {"path": str(tmp_path / ".claude-work"), "private": True},
        {"path": str(tmp_path / ".claude-personal"), "private": False},
    ]


def test_private_source_stays_private_when_private_repos_is_set(tmp_path):
    # Review X5-1b: a non-empty private_repos used to reclassify every record
    # by repo name alone, dropping the source wall.
    sources = _private_and_personal_sources(tmp_path)
    recs = scan.build_records(sources, machine="m", private_repos=["side-gig"])
    by_id = {r.session_id: r for r in recs.values()}
    # private source, repo not on the list: still private
    assert by_id["w_unlisted"].walled is True
    assert by_id["w_unlisted"].account == "private"
    # personal source, repo not on the list: personal
    assert by_id["p_unlisted"].walled is False
    assert by_id["p_unlisted"].account == "personal"
    # personal source, listed repo: the list adds privacy
    assert by_id["p_listed"].walled is True
    assert by_id["p_listed"].account == "private"


def test_private_source_stays_private_whatever_the_source_order(tmp_path):
    sources = list(reversed(_private_and_personal_sources(tmp_path)))
    recs = scan.build_records(sources, machine="m", private_repos=["side-gig"])
    by_id = {r.session_id: r for r in recs.values()}
    assert by_id["w_unlisted"].walled is True and by_id["w_unlisted"].account == "private"
    assert by_id["p_unlisted"].walled is False and by_id["p_unlisted"].account == "personal"


def test_empty_private_repos_leaves_the_source_wall_alone(tmp_path):
    sources = _private_and_personal_sources(tmp_path)
    for empty in ((), [], None):
        recs = scan.build_records(sources, machine="m", private_repos=empty)
        by_id = {r.session_id: r for r in recs.values()}
        assert by_id["w_unlisted"].walled is True and by_id["w_unlisted"].account == "private"
        assert by_id["p_unlisted"].walled is False and by_id["p_unlisted"].account == "personal"
        assert by_id["p_listed"].walled is False and by_id["p_listed"].account == "personal"


def test_synced_index_holds_no_private_source_record_when_private_repos_is_set(tmp_path):
    sources = _private_and_personal_sources(tmp_path)
    recs = scan.build_records(sources, machine="m", private_repos=["side-gig"])
    out = tmp_path / "data"
    counts = scan.write_indexes(recs, out, "m")
    synced_file = out / "synced" / "m" / "index.json"
    synced = json.loads(synced_file.read_text(encoding="utf-8"))["sessions"]
    private = json.loads((out / "index.private.local.json").read_text(encoding="utf-8"))["sessions"]
    assert [s["session_id"] for s in synced] == ["p_unlisted"]
    assert sorted(s["session_id"] for s in private) == ["p_listed", "w_unlisted"]
    assert counts == {"personal": 1, "private": 2}
    # nothing from the private source, by id or by repo, anywhere in the synced file
    synced_text = synced_file.read_text(encoding="utf-8")
    assert "w_unlisted" not in synced_text and "client-app" not in synced_text


def test_default_source_is_personal(tmp_path):
    _write_session(tmp_path, ".claude", "proj", "s1",
                   [_assistant("s1", "2026-05-20T12:00:00Z", 10, 1, "C:/x/anything")])
    sources = [{"path": str(tmp_path / ".claude"), "private": False}]
    recs = scan.build_records(sources, machine="m")
    # THE FIX: a lone ~/.claude is personal now, not walled work.
    assert list(recs.values())[0].walled is False
    assert list(recs.values())[0].account == "personal"


def test_personal_burn_reconciles_with_cc_logs(tmp_path, monkeypatch):
    # Only a personal home exists -> cc_logs (which scans .claude + .claude-personal)
    # sees exactly the same data as vibe-insights' personal index.
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    _write_session(tmp_path, ".claude-personal", "projB", "pers1",
                   [_assistant("pers1", "2026-05-21T10:00:00Z", 80, 8, "C:/me/B"),
                    _assistant("pers1", "2026-05-21T10:05:00Z", 20, 2, "C:/me/B")])
    sources = [{"path": str(tmp_path / ".claude-personal"), "private": False}]
    records = scan.build_records(sources, machine="m")
    vi_total = sum(r.human_tokens for r in records.values())

    from datetime import datetime, timezone
    cc_total = sum(cc_logs.tokens_since(datetime(2000, 1, 1, tzinfo=timezone.utc)).values())
    assert vi_total == cc_total == 110


def test_write_indexes_uses_private_filename(tmp_path):
    sources = [{"path": str(tmp_path / ".claude-work"), "private": True}]
    _write_session(tmp_path, ".claude-work", "p", "w1",
                   [_assistant("w1", "2026-05-20T10:00:00Z", 1, 1, "C:/w/A")])
    recs = scan.build_records(sources, machine="m")
    counts = scan.write_indexes(recs, tmp_path / "data", "m")
    assert counts == {"personal": 0, "private": 1}
    assert (tmp_path / "data" / "index.private.local.json").exists()
    assert not (tmp_path / "data" / "index.work.local.json").exists()


def test_read_local_private_index_prefers_new_falls_back_to_legacy(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    (d / "index.work.local.json").write_text(
        json.dumps({"sessions": [{"session_id": "legacy"}]}), encoding="utf-8")
    assert [s["session_id"] for s in scan.read_local_private_index(d)] == ["legacy"]
    (d / "index.private.local.json").write_text(
        json.dumps({"sessions": [{"session_id": "fresh"}]}), encoding="utf-8")
    assert [s["session_id"] for s in scan.read_local_private_index(d)] == ["fresh"]


def test_read_local_private_index_missing_returns_empty(tmp_path):
    assert scan.read_local_private_index(tmp_path) == []


def test_subagent_tokens_fold_into_parent(tmp_path):
    import json
    base = tmp_path / ".claude-personal" / "projects" / "C--repo"
    base.mkdir(parents=True)
    (base / "sess.jsonl").write_text(json.dumps(
        {"type": "assistant", "sessionId": "sess", "timestamp": "2026-05-21T10:00:00Z",
         "cwd": "C:/repo", "message": {"model": "claude-opus-4-7",
         "usage": {"input_tokens": 80, "output_tokens": 8}}}) + "\n", encoding="utf-8")
    sub = base / "sess" / "subagents"
    sub.mkdir(parents=True)
    (sub / "agent-1.jsonl").write_text(json.dumps(
        {"type": "assistant", "sessionId": "sess", "timestamp": "2026-05-21T10:01:00Z",
         "message": {"model": "claude-opus-4-7",
         "usage": {"input_tokens": 20, "output_tokens": 2}}}) + "\n", encoding="utf-8")
    sources = [{"path": str(tmp_path / ".claude-personal"), "private": False}]
    records = scan.build_records(sources, machine="m")
    assert len(records) == 1                       # subagent folds into parent, not a new session
    assert records["sess"].human_tokens == 110     # (80+8) + (20+2)


# --- review X5-1: `~` in a configured source path is expanded for scanning ---

def test_tilde_source_path_is_scanned_and_walled(temp_home):
    # The documented config block. "~/.claude-work" used to be read as a
    # relative path, so nothing under it was scanned and nothing was walled.
    _write_session(temp_home, ".claude-work", "projA", "w1",
                   [_assistant("w1", "2026-05-20T10:00:00Z", 50, 5, "C:/work/A")])
    _write_session(temp_home, ".claude", "projB", "p1",
                   [_assistant("p1", "2026-05-21T10:00:00Z", 80, 8, "C:/me/B")])
    sources = [{"path": "~/.claude", "private": False},
               {"path": "~/.claude-work", "private": True}]
    recs = scan.build_records(sources, machine="m")
    by_id = {r.session_id: r for r in recs.values()}
    assert sorted(by_id) == ["p1", "w1"]
    assert by_id["w1"].walled is True and by_id["w1"].account == "private"
    assert by_id["p1"].walled is False and by_id["p1"].account == "personal"
    counts = scan.write_indexes(recs, temp_home / "data", "m")
    assert counts == {"personal": 1, "private": 1}
    synced_text = (temp_home / "data" / "synced" / "m" / "index.json").read_text(encoding="utf-8")
    assert "w1" not in synced_text


def test_locate_session_files_expands_tilde(temp_home):
    f = _write_session(temp_home, ".claude-work", "projA", "w1",
                       [_assistant("w1", "2026-05-20T10:00:00Z", 50, 5, "C:/work/A")])
    assert scan.locate_session_files(["~/.claude-work"]) == {"w1": f}
