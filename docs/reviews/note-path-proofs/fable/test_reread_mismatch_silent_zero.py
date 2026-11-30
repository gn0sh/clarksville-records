"""sender/tags-silent-zero (second hole): deliver ends non-zero ("no-tags") when the LISTING shows confirmed
subscribers with no note- tag, because "a green run would hide it". The same doubt on the per-subscriber re-read
(GET /subscribers/{id}, just before each stamp) is not guarded: when that answer does not carry the same tags as
the listing row for anyone (platform-facts: how the API returns `tags` is still unverified, "checked by the sender's
first real run"), or answers 404, stamp() skips every recipient, no email is created, and the run ends `sent`,
exit 0, "emails created 0". The first live morning would look green and reach nobody.
"""
import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
from sender import deliver, settings as settings_mod  # noqa: E402
from test_morning_sender_deliver import Fake, SECRET  # noqa: E402

PLAN = Path("/tmp/claude-0/rf-out/q2/2026-11-26/plan.json")           # the real Nov 26 plan
NOW = datetime(2026, 11, 26, 4, 40, tzinfo=ZoneInfo("America/Chicago"))


class DetailWithoutTags(Fake):
    """The listing carries tag names; the one-subscriber answer does not (or carries them in another form)."""
    def subscriber(self, subscriber_id):
        row = super().subscriber(subscriber_id)
        row.pop("tags", None)
        return row


class DetailNotFound(Fake):
    def subscriber(self, subscriber_id):
        self._hit("subscriber")
        return None


def _run(fake):
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    lines = []
    res = deliver.run(plan, settings_mod.load(ROOT / "config" / "site.yml"), provider=fake, live=True,
                      stamp_secret=SECRET, now=NOW, sleep=lambda _s: None, out=lines.append)
    return res, lines


def test_every_recipient_skipped_at_the_reread_is_a_green_run_with_no_email():
    people = [{"id": f"sub-{n}", "type": "regular", "tags": ["note-seats", "note-budget", f"note-ward-{n + 1}"],
               "metadata": {}} for n in range(5)]
    for kind in (DetailWithoutTags, DetailNotFound):
        fake = kind(copy.deepcopy(people))
        res, lines = _run(fake)
        print(kind.__name__, lines)
        assert fake.calls.count("subscriber") == 5 and "set_metadata" not in fake.calls and fake.created == []
        assert res == deliver.Outcome(0, "sent", 0, 0)          # green; 5 people were due the day's one edition
    # control: the same people with a matching re-read get the email
    ok = Fake(copy.deepcopy(people))
    assert _run(ok)[0] == deliver.Outcome(0, "sent", 1, 5)


def test_same_through_the_real_adapter_over_a_fake_http_layer():
    """sender/buttondown.py accepts a one-subscriber answer with no `tags` key (only a present `tags` is checked) and
    turns a 404 into None, so the hole is in the shipped adapter + deliver pair, not only in the tests' fake."""
    from sender import buttondown
    from test_morning_sender_buttondown import FakeHTTP, Resp
    people = [{"id": f"sub-{n}", "type": "regular", "tags": ["note-seats", f"note-ward-{n + 1}"], "metadata": {},
               "email_address": f"p{n}@example.com"} for n in range(3)]
    for answer in (lambda p: Resp(200, {k: v for k, v in p.items() if k != "tags"}), lambda p: Resp(404, {"detail": "Not found."})):
        http = FakeHTTP(people, faults={("GET", "/subscribers/{id}"): [answer(p) for p in people]})
        key = "made-up-test-key-not-a-real-one-36ch"
        provider = buttondown.Buttondown(key, opener=http, sleep=lambda _s: None, monotonic=lambda: 0.0)
        plan = json.loads(PLAN.read_text(encoding="utf-8"))
        lines = []
        res = deliver.run(plan, settings_mod.load(ROOT / "config" / "site.yml"), provider=provider, live=True,
                          stamp_secret=key.encode(), now=NOW, sleep=lambda _s: None, out=lines.append)
        methods = [(m, FakeHTTP.route(u.split("?")[0].split("api.buttondown.com")[1])) for m, u, *_ in http.requests]
        print(lines, methods)
        assert res == deliver.Outcome(0, "sent", 0, 0)
        assert ("POST", "/emails") not in methods and not any(m == "PATCH" for m, _ in methods)
