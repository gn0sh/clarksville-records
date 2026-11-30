"""The fixes' regression tests: each FAILS at 772552d and should pass once its bug is fixed.
Run from the repo root: RECORDS_SITE_URL=https://daylight.gnoshcodes.com/ python -m pytest -q <this file> -p no:cacheprovider
"""
import copy
import json
import os
import pickle
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
from sender import __main__ as cli, deliver, settings as settings_mod  # noqa: E402
from sitegen import config, morning  # noqa: E402
from test_morning_sender_deliver import Fake, SECRET  # noqa: E402

TZ = ZoneInfo("America/Chicago")


def test_wanted_a_morning_nobody_can_select_is_quiet_not_a_failed_note(tmp_path):
    """plan-contract/send-true-no-edition"""
    url = "https://www.cmcrpc.com/wp-content/uploads/2024/09/Agenda-9-23-2024-Common-Design-Review.pdf"
    p = pickle.load(open("/tmp/claude-0/rf-out/docs.pkl", "rb"))
    doc = next(d for d in p["docs"] if d["url"] == url)
    day = date(2026, 11, 26)
    note = morning.day(day, [doc], {url: datetime(2026, 11, 25, 12, 0, tzinfo=TZ)}, config.SITE,
                       data_as_of="2026-11-25", meetings=p["meetings"])
    (tmp_path / "site" / "morning").mkdir(parents=True)
    (tmp_path / "site" / "morning" / f"{day}.json").write_text(json.dumps(note, ensure_ascii=False), encoding="utf-8")
    assert cli.main(["plan", "--rehearse", "--site", str(tmp_path / "site"), "--out", str(tmp_path / "out"),
                     "--date", str(day)]) == 0
    plan_path = tmp_path / "out" / str(day) / "plan.json"
    assert cli.main(["deliver", "--plan", str(plan_path), "--config", str(ROOT / "config" / "site.yml")]) == 0


def test_wanted_recipients_due_but_none_stamped_is_not_a_green_run():
    """sender-silent-zero/reread-mismatch"""
    class DetailWithoutTags(Fake):
        def subscriber(self, subscriber_id):
            row = super().subscriber(subscriber_id)
            row.pop("tags", None)
            return row
    plan = json.loads(Path("/tmp/claude-0/rf-out/q2/2026-11-26/plan.json").read_text(encoding="utf-8"))
    people = [{"id": f"sub-{n}", "type": "regular", "tags": ["note-seats", f"note-ward-{n + 1}"], "metadata": {}}
              for n in range(5)]
    res = deliver.run(plan, settings_mod.load(ROOT / "config" / "site.yml"), provider=DetailWithoutTags(people),
                      live=True, stamp_secret=SECRET, now=datetime(2026, 11, 26, 4, 40, tzinfo=TZ),
                      sleep=lambda _s: None, out=lambda _l: None)
    assert res.code != 0, res


def test_wanted_the_deliver_step_refuses_a_send_switch_that_is_not_exactly_true(tmp_path):
    """note-lock/switch-case-silent-dry-run: the job's `if:` let it run (== ignores case), so anything but exactly
    'true' here must stop the step, as the deploy lock's step does."""
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "daily-update.yml").read_text(encoding="utf-8"))
    run = next(s for s in wf["jobs"]["note"]["steps"] if s["name"] == "Deliver the morning note")["run"]
    lib = tmp_path / "lib"; lib.mkdir(); bin_ = tmp_path / "bin"; bin_.mkdir()
    (bin_ / "python").write_text("#!/bin/sh\nexit 0\n"); (bin_ / "python").chmod(0o755)
    digest = subprocess.run(["bash", "-c", "cd \"$1\" && { find . -printf '%y %m %p\\n' | LC_ALL=C sort && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum; } | sha256sum", "_", str(lib)],
                            capture_output=True, text=True).stdout.split()[0]
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "NOTE_LIB": str(lib), "NOTE_LIB_SUM": digest, "PLAN": "/x/plan.json",
           "GITHUB_EVENT_NAME": "workflow_dispatch", "SEND_NOTE": "true", "COLLECT": "true", "DISPATCH_ACTOR": "gn0sh",
           "TRIGGERING_ACTOR": "gn0sh", "MORNING_NOTE_SEND": "True"}
    assert subprocess.run(["bash", "-e", "-c", run], env=env, capture_output=True, text=True).returncode != 0
