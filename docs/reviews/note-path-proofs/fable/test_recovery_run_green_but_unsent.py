"""day-claim/recovery-collects-again: the only send route needs collect=true (note job `if:`; runbook "When the note
job fails": recovery = one more run with collect and send_note true). So the recovery run always collects and
rebuilds the note. If the first run died after creating some of the day's emails and the rebuilt note differs at all
(one more document fetched in the window, a moved page number in a link), the recovery run reads the day as
"claimed by an earlier, different plan": exit 0, nothing created. The note job is green and the editions the first
run never reached go to nobody.
"""
import copy
import sys
from pathlib import Path

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
from sender import deliver  # noqa: E402
from test_morning import D, inputs  # noqa: E402,F401
from test_morning_sender_plan import msite  # noqa: E402,F401
from test_morning_sender_deliver import Fake, go, people, plan  # noqa: E402,F401


def test_recovery_after_a_partial_send_is_green_and_sends_nothing(plan):  # noqa: F811
    fake = Fake(people(plan), fail={"create_email": [None, deliver.ProviderError("timeout")]})
    first, text1 = go(plan, fake)
    assert (first.code, first.status, first.editions) == (1, "failed", 1), text1       # 1 of 3 editions created
    wanted = {e["key"] for e in plan["editions"]
              if any(k == e["key"] for k in plan["signatures"].values())}
    # the recovery run collected again: the same day's note, one document more (any change gives another digest)
    again = copy.deepcopy(plan)
    again["note_sha256"] = "f" * 64
    fake.fail = {}
    second, text2 = go(again, fake)
    print(text1, text2, sep="\n")
    assert second == deliver.Outcome(0, "claimed", 0, 0)
    assert len(fake.created) == 1 and len(wanted) > 1          # the other editions were never created, by either run
