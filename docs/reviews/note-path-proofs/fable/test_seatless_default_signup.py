"""audience-reach/default-signup-seatless: a confirmed subscriber who sent the Alerts form as it loads (the two
boxes ticked by default, "Zoning near me" and "My two seats", and no seats saved on the device, so no district or
ward tag) is in no edition on any day, and the live run still ends `sent`, exit 0, with 0 emails.

Run from the repo root:  python -m pytest -q /tmp/claude-0/review-fable-tests/test_seatless_default_signup.py -p no:cacheprovider
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]

from sender import common, deliver, plan as plan_mod, settings as settings_mod  # noqa: E402
from sitegen import morning, morning_page  # noqa: E402
from test_morning_sender_deliver import Fake, SECRET  # noqa: E402

REAL_PLAN = Path("/tmp/claude-0/rf-out/q2/2026-11-26/plan.json")     # python -m sender plan on the real Nov 26 build


def test_the_forms_default_boxes_are_the_two_seat_lists():
    assert morning_page.DEFAULT_PICKS == ("zoning", "seats")


def test_no_note_can_ever_select_anything_for_the_default_picks_without_seats():
    """Structural: with district and ward both None, _seat_match is False for zoning and for seats, whatever the entry."""
    for e in ({"district": 5, "ward": 3, "seat_body": "district"}, {"district": None, "ward": 9, "seat_body": "ward"},
              {"district": None, "ward": None, "seat_body": None}):
        for key in ("zoning", "seats"):
            assert morning._seat_match(e, key, {"district": None, "ward": None}) is False


def test_real_nov_26_plan_sends_the_default_signup_nothing_and_reports_sent():
    plan = json.loads(REAL_PLAN.read_text(encoding="utf-8"))
    assert plan["send"] is True and len(plan["editions"]) == 1
    default_shape = common.signature(morning_page.DEFAULT_PICKS, None, None)
    assert default_shape == "seats,zoning|-|-" and default_shape not in plan["signatures"]
    # three confirmed subscribers exactly as the form posts them: tags note-zoning + note-seats, no seat tag
    people = [{"id": f"sub-{n}", "type": "regular", "tags": ["note-zoning", "note-seats"], "metadata": {}}
              for n in range(3)]
    fake, lines = Fake(people), []
    cfg = settings_mod.load(ROOT / "config" / "site.yml")
    res = deliver.run(plan, cfg, provider=fake, live=True, stamp_secret=SECRET, sleep=lambda _s: None,
                      now=datetime(2026, 11, 26, 4, 40, tzinfo=ZoneInfo("America/Chicago")), out=lines.append)
    print("\n".join(lines))
    # the run is green and says "sent", yet nobody is mailed and nothing was created
    assert res == deliver.Outcome(0, "sent", 0, 0)
    assert fake.created == [] and "create_email" not in fake.calls
