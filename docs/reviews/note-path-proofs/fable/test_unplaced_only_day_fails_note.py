"""plan-contract/send-true-no-edition: a day whose only new entries nobody can select (a real RPC agenda whose zoning
cases print no district or ward) makes the plan stage write `send: true, reason: ok` with no edition; the deliver
stage's own check then refuses that plan ("send is true with no edition"), exit 2: the note job fails at "Check the
plan (dry run, no secret)" and note-failed opens "Daily update: morning note failed" on a morning with nothing to send.

Needs /tmp/claude-0/rf-out/docs.pkl (capture_docs.py: what the real build hands morning.write).
Run from the repo root: RECORDS_SITE_URL=https://daylight.gnoshcodes.com/ python -m pytest -q <this file> -p no:cacheprovider -s
"""
import json
import pickle
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT)]

from sender import __main__ as cli, deliver, plan as plan_mod, settings as settings_mod  # noqa: E402
from sitegen import config, morning  # noqa: E402

URL = "https://www.cmcrpc.com/wp-content/uploads/2024/09/Agenda-9-23-2024-Common-Design-Review.pdf"
D = date(2026, 11, 26)


def test_real_rpc_agenda_alone_gives_a_plan_the_deliver_stage_refuses(tmp_path, capsys):
    p = pickle.load(open("/tmp/claude-0/rf-out/docs.pkl", "rb"))
    doc = next(d for d in p["docs"] if d["url"] == URL)
    when = datetime(2026, 11, 25, 12, 0, tzinfo=ZoneInfo("America/Chicago"))        # inside Nov 26's window
    note = morning.day(D, [doc], {URL: when}, config.SITE, data_as_of="2026-11-25", meetings=p["meetings"])
    assert note["backfill"] is False and note["entries"], "a normal day with entries"
    assert all(e["lists"] == ["zoning"] and e["district"] is None and e["ward"] is None for e in note["entries"])
    (tmp_path / "site" / "morning").mkdir(parents=True)
    (tmp_path / "site" / "morning" / f"{D}.json").write_text(json.dumps(note, ensure_ascii=False), encoding="utf-8")
    # the update job's step: python -m sender plan --rehearse --site build/site --out build/morning-send
    assert cli.main(["plan", "--rehearse", "--site", str(tmp_path / "site"), "--out", str(tmp_path / "out"),
                     "--date", str(D)]) == 0
    plan_path = tmp_path / "out" / str(D) / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert plan["send"] is True and plan["reason"] == "ok" and plan["editions"] == [] and plan["signatures"] == {}
    # the note job's step "Check the plan (dry run, no secret)": python -m sender deliver --plan ... --config ...
    capsys.readouterr()
    code = cli.main(["deliver", "--plan", str(plan_path), "--config", str(ROOT / "config" / "site.yml")])
    out = capsys.readouterr().out
    print(out)
    assert code == 2 and "the plan file is not valid (send is true with no edition); nothing sent" in out
    # what it should be: a quiet morning (exit 0), as for a note with no entries
