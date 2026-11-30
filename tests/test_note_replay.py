"""scripts/note-replay.py, the morning note's end-to-end rehearsal (feature note-reliability).

The fast tests check the day lines, the day picking, the plan-folder rules, the staged dry run and the fake delivery
on the fixture site. The real-data test builds the real site (about 45 s a build) and runs only when data/ is exactly
records-data 63b9d03 (its fingerprint below), so it never asserts specific records on a later collection
(docs/architecture/real-data-tests-invariant.md, I-pin): on any other data/ it skips."""
import copy
import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

from sender import plan as plan_mod
from test_morning import D, inputs  # noqa: F401
from test_morning_sender_deliver import settings as shipped_settings
from test_morning_sender_plan import cfg_with, msite  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("note_replay", ROOT / "scripts" / "note-replay.py")
nr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nr)

# data/ as filled by scripts/fetch-data.sh from records-data 63b9d03 (note-replay prints its first 12 hex)
PINNED_DATA = "1ba0630b68a0e625b85b0d7dd4c67c39d4b4184622ddcf783a3159499e67ab9d"


# ------------------------------------------------------------------------------------------------ day lines
def test_the_day_lines():
    d = date(2026, 11, 26)
    ok = {"reason": "ok", "send": True, "editions": [{"key": "a"}, {"key": "b"}]}
    assert nr.verdict(d, ok, 3) == "2026-11-26: SENT-WOULD 2 edition(s), 3 entries"
    assert nr.verdict(d, {"reason": "quiet", "editions": []}, 0) == "2026-11-26: NOTHING NEW (quiet)"
    assert nr.verdict(d, {"reason": "backfill", "editions": []}, 40) == "2026-11-26: NOTHING NEW (backfill)"
    assert nr.verdict(d, failed=("plan", "\n  sender plan: no note file\nmore")) == \
        "2026-11-26: FAIL plan: sender plan: no note file"
    assert nr.verdict(d, failed=("build", "")) == "2026-11-26: FAIL build: failed"
    # a rehearsal of a disabled sender that still wrote editions would send once switched on
    assert nr.verdict(d, {"reason": "disabled", "editions": [{"key": "a"}]}, 1).startswith("2026-11-26: SENT-WOULD 1")
    assert nr.verdict(d, {"reason": "disabled", "editions": []}, 0) == \
        "2026-11-26: FAIL plan: unexpected plan reason 'disabled'"


def test_picking_the_days():
    today = date(2026, 11, 29)
    assert nr.pick_days(None, None, today) == [date(2026, 11, 23 + i) for i in range(7)]
    assert nr.pick_days(2, None, today) == [date(2026, 11, 28), today]
    assert nr.pick_days(None, ["2026-11-29", "2026-11-25", "2026-11-29"], today) == [date(2026, 11, 25), today]
    for bad in ((0, None), (None, ["2026-13-01"]), (None, ["26-11-2026"])):
        with pytest.raises(ValueError):
            nr.pick_days(*bad, today)


def test_first_line_and_fingerprint(tmp_path):
    assert nr.first_line("\n\n  a\nb") == "a" and nr.first_line("", "none") == "none"
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "f.json").write_text("1")
    one = nr.data_fingerprint(tmp_path)
    (tmp_path / "x" / "f.json").write_text("2")
    assert nr.data_fingerprint(tmp_path) != one and len(one) == 64


# ------------------------------------------------------------------------------------------------ the stages
def test_the_plan_folder_rules(tmp_path):
    day = tmp_path / "plans" / "2026-11-26"
    day.mkdir(parents=True)
    (day / "plan.json").write_text("{}")
    (day / "edition-0258a3b4b746.html").write_text("x")
    nr.validate_plan_dir(tmp_path / "plans")
    (day / "notes.txt").write_text("x")
    with pytest.raises(nr.StageFailed, match="file not allowed"):
        nr.validate_plan_dir(tmp_path / "plans")
    (day / "notes.txt").unlink()
    (tmp_path / "plans" / "2026-11-27").mkdir()
    with pytest.raises(nr.StageFailed, match="one day folder"):
        nr.validate_plan_dir(tmp_path / "plans")


def test_the_staged_sender_runs_without_site_packages(tmp_path):
    """The dry run as the note job runs it: staged copy, -I -S, cwd outside the checkout. An unreadable plan is its
    own failure line (and the staged sender imported with no PyYAML to get there)."""
    lib = nr.stage_sender(tmp_path / "lib")
    names = sorted(p.name for p in (lib / "py" / "sender").iterdir())
    assert "__main__.py" in names and "deliver.py" in names and all(n.endswith(".py") for n in names)
    assert (lib / "site.yml").read_bytes() == (ROOT / "config" / "site.yml").read_bytes()
    bad = tmp_path / "plan.json"
    bad.write_text("not json")
    with pytest.raises(nr.StageFailed) as exc:
        nr.run_dry(lib, bad, tmp_path)
    assert exc.value.stage == "deliver" and "cannot be read" in exc.value.text


def test_the_fake_delivery_runs_the_whole_guard_chain(msite):  # noqa: F811
    plan = plan_mod.build(msite, D, cfg_with())["plan"]
    s = shipped_settings()          # the shipped settings with the fixture site's link hosts
    summary = nr.run_fake(plan, D, settings=s)
    n = len(plan["editions"])
    assert summary == f"sent {n} edition(s) to {n} made-up subscriber(s); re-run created none" and n > 1
    quiet = {**plan, "send": False, "reason": "quiet", "editions": [], "signatures": {}}
    assert nr.run_fake(quiet, D, settings=s) == "no-send, no provider call"
    # a broken plan is a failure of this stage, never a pass
    bad = copy.deepcopy(plan)
    bad["editions"][0]["subject"] = "Something else entirely"
    with pytest.raises(nr.StageFailed) as exc:
        nr.run_fake(bad, D, settings=s)
    assert exc.value.stage == "fake" and "not valid" in exc.value.text


def test_the_fake_delivery_goes_through_the_adapters_reads_by_id(msite, monkeypatch):  # noqa: F811
    """sender/listing-tags-empty: the rehearsal runs the real adapter over a listing that answers `tags: []`, as the
    live one does, so an adapter that took the tags from the listing fails it ("no-tags"), as it failed live."""
    from qa.fake_buttondown import Opener
    from sender import buttondown
    plan = plan_mod.build(msite, D, cfg_with())["plan"]
    s = shipped_settings()
    seen = []
    real_open = Opener.open
    monkeypatch.setattr(Opener, "open", lambda self, req, timeout=None: seen.append(req.get_method()) or
                        real_open(self, req, timeout))
    assert nr.run_fake(plan, D, settings=s).startswith("sent ")
    assert seen and set(seen) <= {"GET", "PATCH", "POST"}

    def from_the_listing(self):
        return [buttondown._reduce_subscriber(r, "GET", "/subscribers") for r in self._listing("/subscribers")]
    monkeypatch.setattr(buttondown.Buttondown, "subscribers", from_the_listing)
    with pytest.raises(nr.StageFailed) as exc:
        nr.run_fake(plan, D, settings=s)
    assert exc.value.stage == "fake" and "no-tags" in exc.value.text


def test_the_fake_subscribers_cover_each_edition_once(msite):  # noqa: F811
    plan = plan_mod.build(msite, D, cfg_with())["plan"]
    s = shipped_settings()
    rows, want = nr.fake_subscribers(plan, s, most=3)
    assert len(want) == 3 and len(rows) == 5 and len(set(want.values())) == 3
    assert all(r["email_address"].endswith("@example.com") for r in rows)
    assert {r["type"] for r in rows} == {"regular", "unactivated"}


# ------------------------------------------------------------------------------------------------ replay()
def _stub(monkeypatch, fail=None):
    """Every stage stubbed; `fail`: {day: (stage function name, text)}."""
    fail = fail or {}
    calls = []

    def hit(name, d):
        calls.append((name, d))
        if d in fail and fail[d][0] == name:
            raise nr.StageFailed({"run_dry": "deliver", "build_site": "build"}[name], fail[d][1])

    monkeypatch.setattr(nr, "stage_sender", lambda lib: lib)
    monkeypatch.setattr(nr, "build_site", lambda d, out, _inp: hit("build_site", d) or {})
    notes = {date(2026, 11, 25): [], date(2026, 11, 26): [{"id": "a"}]}
    monkeypatch.setattr(nr, "write_day_note", lambda site, d, i: hit("write_day_note", d) or
                        {"entries": notes[d], "counts": {"entries": len(notes[d])}})

    def run_plan(site, plans, d):
        hit("run_plan", d)
        p = plans / d.isoformat() / "plan.json"
        p.parent.mkdir(parents=True)
        reason = "ok" if notes[d] else "quiet"
        p.write_text(json.dumps({"reason": reason, "send": bool(notes[d]),
                                 "editions": [{"key": "k"}] if notes[d] else []}))
        return p

    monkeypatch.setattr(nr, "run_plan", run_plan)
    monkeypatch.setattr(nr, "validate_plan_dir", lambda plans: None)
    monkeypatch.setattr(nr, "run_dry", lambda lib, p, w: hit("run_dry", date.fromisoformat(p.parent.name)))
    monkeypatch.setattr(nr, "run_fake", lambda plan, d: hit("run_fake", d))
    return calls


DAYS = [date(2026, 11, 25), date(2026, 11, 26)]


def test_replay_one_line_per_day(monkeypatch, tmp_path):
    calls = _stub(monkeypatch)
    assert nr.replay(DAYS, tmp_path, out=lambda _x: None) == [
        "2026-11-25: NOTHING NEW (quiet)", "2026-11-26: SENT-WOULD 1 edition(s), 1 entries"]
    assert [c for c in calls if c[0] == "build_site"] == [("build_site", DAYS[-1])]     # one build, for the last day
    assert nr.exit_code(["2026-11-25: NOTHING NEW (quiet)"]) == 0


def test_a_failed_stage_fails_its_day_only(monkeypatch, tmp_path):
    _stub(monkeypatch, fail={DAYS[0]: ("run_dry", "sender deliver: boom\nsecond")})
    lines = nr.replay(DAYS, tmp_path, out=lambda _x: None)
    assert lines == ["2026-11-25: FAIL deliver: sender deliver: boom", "2026-11-26: SENT-WOULD 1 edition(s), 1 entries"]
    assert nr.exit_code(lines) == 1


def test_a_failed_build_fails_every_day(monkeypatch, tmp_path):
    _stub(monkeypatch, fail={DAYS[-1]: ("build_site", "BuildError: bad")})
    assert nr.replay(DAYS, tmp_path, out=lambda _x: None) == [
        "2026-11-25: FAIL build: BuildError: bad", "2026-11-26: FAIL build: BuildError: bad"]


def test_full_mode_builds_each_day(monkeypatch, tmp_path):
    calls = _stub(monkeypatch)

    def build(d, out, _inp):
        calls.append(("build_site", d))
        (out / "morning").mkdir(parents=True)
        (out / "morning" / f"{d.isoformat()}.json").write_text(json.dumps({"entries": [], "counts": {"entries": 0}}))
        return {}

    monkeypatch.setattr(nr, "build_site", build)
    nr.replay(DAYS, tmp_path, full=True, out=lambda _x: None)
    assert [c for c in calls if c[0] == "build_site"] == [("build_site", d) for d in DAYS]


def test_main_refuses_another_data_folder(tmp_path, capsys):
    assert nr.main(["--data", str(tmp_path)]) == 2
    assert "this repository's data/" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["--data", "elsewhere"], ["--date", "not-a-day"]])
def test_main_leaves_this_process_s_environment_alone(argv, monkeypatch):
    """tests/env-leak-note-replay (fresh review, should-fix 3): main() set BUILD_ENV in os.environ in-process, so a
    later test reading RECORDS_BUILD_TARGET (test_workflow_lock's launch overrides) saw "pages". BUILD_ENV goes to
    the child processes only."""
    for k in nr.BUILD_ENV:
        monkeypatch.delenv(k, raising=False)
    before = dict(nr.os.environ)
    assert nr.main(argv) == 2
    assert dict(nr.os.environ) == before
    assert all(k not in nr.os.environ for k in nr.BUILD_ENV)
    assert nr.child_env()["RECORDS_BUILD_TARGET"] == "pages"            # the children still get it


# ------------------------------------------------------------------------------------------------ real data
def _pinned_data() -> bool:
    data = ROOT / "data"
    return (data / "facts.json").is_file() and nr.data_fingerprint(data) == PINNED_DATA


@pytest.mark.skipif(not _pinned_data(), reason="data/ is not records-data 63b9d03 (bash scripts/fetch-data.sh at "
                                               "that commit); the ground truth is only for that data")
def test_ground_truth_on_records_data_63b9d03(tmp_path):
    """Nov 25: quiet (the Executive Session agenda has no list entries); Nov 26: one edition, one entry on the
    seats list (the City Council's Dec 1 executive session agenda, fileId=3369); Nov 29: quiet. The one build (for
    Nov 29) gives the same Nov 26 note, byte for byte, as a full build for Nov 26."""
    days = [date(2026, 11, 25), date(2026, 11, 26), date(2026, 11, 29)]
    lines = nr.replay(days, tmp_path / "fast", out=lambda _x: None)
    assert lines == ["2026-11-25: NOTHING NEW (quiet)", "2026-11-26: SENT-WOULD 1 edition(s), 1 entries",
                     "2026-11-29: NOTHING NEW (quiet)"]
    fast = tmp_path / "fast"
    note = json.loads((fast / "site" / "morning" / "2026-11-26.json").read_text(encoding="utf-8"))
    (entry,) = note["entries"]
    assert entry["lists"] == ["seats"] and entry["body"] == "city" and entry["meeting_date"] == "2026-12-01"
    assert entry["meeting"] == "executive session" and "fileId=3369" in entry["source"]["url"]
    plan = json.loads((fast / "plans-2026-11-26" / "2026-11-26" / "plan.json").read_text(encoding="utf-8"))
    assert plan["send"] is True and [e["entry_ids"] for e in plan["editions"]] == [[entry["id"]]]
    quiet = json.loads((fast / "site" / "morning" / "2026-11-25.json").read_text(encoding="utf-8"))
    assert quiet["entries"] == [] and quiet["backfill"] is False
    # the one-build shortcut proven against a real build for that day
    full = tmp_path / "full"
    full.mkdir()
    nr.build_site(date(2026, 11, 26), full / "site", full / "inputs.pickle")
    assert (full / "site" / "morning" / "2026-11-26.json").read_bytes() == \
        (fast / "site" / "morning" / "2026-11-26.json").read_bytes()
