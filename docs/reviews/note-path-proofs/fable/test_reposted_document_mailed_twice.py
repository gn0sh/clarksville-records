"""note-window/reposted-url-renotifies: "new" is decided per source URL (first_fetched_at by URL, sitegen/morning.py
window rule), so a file the clerk posts again under a new URL is new again. Real data: the city posted the Dec 1
Executive Session agenda as CivicClerk fileId=3368 (first fetched 2026-11-25 03:17 CT, by the clock's run) and again
as fileId=3369 (first fetched 13:14 CT the same day). The Nov 25 note (data commit e760809c) and the Nov 26 note
(data commit 63b9d032) both carry entry city/meeting/2026-12-01-executive/agenda, "Agenda posted", for the same 2112
subscriber shapes, under the subject "A new record".

Needs: /tmp/claude-0/rf-out/y25 (build of records-data e760809c, today=2026-11-25; build_nov25.sh),
/tmp/claude-0/rf-out/y26 (build of the head, today=2026-11-26), and their `python -m sender plan` outputs q25, q2.
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
from sender import deliver, settings as settings_mod  # noqa: E402
from test_morning_sender_deliver import Fake, SECRET  # noqa: E402

OUT = Path("/tmp/claude-0/rf-out")
TZ = ZoneInfo("America/Chicago")
ENTRY = "city/meeting/2026-12-01-executive/agenda"


def _note(site, day):
    return json.loads((OUT / site / "morning" / f"{day}.json").read_text(encoding="utf-8"))


def test_the_same_record_is_new_on_two_consecutive_real_mornings():
    n25, n26 = _note("y25", "2026-11-25"), _note("y26", "2026-11-26")
    assert [e["id"] for e in n25["entries"]] == [ENTRY] == [e["id"] for e in n26["entries"]]
    assert {n25["entries"][0]["recorded"], n26["entries"][0]["recorded"]} == {"Agenda posted"}
    assert "fileId=3368" in n25["entries"][0]["source"]["url"] and "fileId=3369" in n26["entries"][0]["source"]["url"]
    # and the site's own archive of Nov 25, rebuilt a day later, no longer shows what was mailed that day
    assert _note("y26", "2026-11-25")["entries"] == []


def test_one_subscriber_gets_it_on_both_mornings():
    cfg = settings_mod.load(ROOT / "config" / "site.yml")
    person = {"id": "sub-1", "type": "regular", "tags": ["note-seats", "note-ward-3"], "metadata": {}}
    fake = Fake([person])
    got = []
    for folder, day in (("q25", "2026-11-25"), ("q2", "2026-11-26")):
        plan = json.loads((OUT / folder / day / "plan.json").read_text(encoding="utf-8"))
        y, m, d = (int(x) for x in day.split("-"))
        res = deliver.run(plan, cfg, provider=fake, live=True, stamp_secret=SECRET, sleep=lambda _s: None,
                          now=datetime(y, m, d, 4, 40, tzinfo=TZ), out=lambda _l: None)
        assert res == deliver.Outcome(0, "sent", 1, 1)
        got.append((fake.created[-1]["subject"], plan["editions"][0]["entry_ids"], fake.audience(fake.created[-1])))
    print(got)
    assert got[0] == got[1] == ("A new record: your Clarksville morning note", [ENTRY], {"sub-1"})
