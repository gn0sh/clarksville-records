"""Review findings proved against the repo's own fake provider (tests/test_morning_sender_deliver.Fake)."""
import copy
from datetime import datetime
from zoneinfo import ZoneInfo

from test_morning import D, inputs  # noqa: F401
from test_morning_sender_plan import msite  # noqa: F401
from test_morning_sender_deliver import (Fake, plan, people, go, key_for, settings, stamp, SECRET)  # noqa: F401
from sender import deliver

TZ = ZoneInfo("America/Chicago")


def test_echo_mismatch_then_rerun_reports_sent_with_nothing_sent(plan):
    """First live call: the provider's create answer is not byte-equal to what was sent (e.g. one extra key on
    the filter rule). Run 1 takes the email back to a draft and fails (good). The recovery re-run of the same
    plan then sees that draft's claim metadata, counts the edition as done, and exits 0 'sent' with 0 emails."""
    def echo(row):
        if "filters" in row:
            row["filters"]["filters"][0]["id"] = "rule-1"     # any extra field the provider adds
        return row
    p = Fake(people(plan), echo=echo)
    res1, out1 = go(plan, p)
    print(out1)
    assert res1.code == 1 and p.unscheduled          # taken back to draft; run fails
    p.echo = None                                     # even if the provider now echoed exactly
    res2, out2 = go(plan, p)
    print(out2)
    drafts = [r for r in p.email_rows if r["status"] == "draft"]
    scheduled = [r for r in p.email_rows if r["status"] == "scheduled"]
    print("drafts", len(drafts), "scheduled", len(scheduled), "res2", res2)
    assert res2.code == 0 and res2.status == "sent" and res2.editions < 3   # green, editions missing


def test_partial_send_then_recovery_with_a_changed_note_is_green_and_sends_nothing(plan):
    """Run 1 creates the first edition, then the provider fails on the second create. The recovery run (collect
    must be true for the note job) rebuilds the note; any change in it (a moved href, a new record in the window,
    a watch link) changes note_sha256/plan digest. The day is then 'claimed' and the run exits 0."""
    p = Fake(people(plan), fail={"create_email": [None, deliver.ProviderError("boom")]})
    res1, out1 = go(plan, p)
    print(out1)
    assert res1.code == 1 and res1.editions == 1
    plan2 = copy.deepcopy(plan)
    plan2["note_sha256"] = "f" * 64                   # the recovery run's note differs in any byte
    res2, out2 = go(plan2, p)
    print(out2)
    assert res2.code == 0 and res2.status == "claimed"
    assert len(p.created) == 1                        # editions 2 and 3 never sent, run reads green


def test_wrong_date_is_green(plan):
    p = Fake(people(plan))
    res, out = go(plan, p, now=datetime(2026, 11, 12, 5, 0, tzinfo=TZ))
    print(out)
    assert res.code == 0 and res.status == "wrong-date" and not p.created
