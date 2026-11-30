# ruff: noqa: E501, F811
"""Regression tests for the note-path reviews of 2026-11-29 (docs/reviews/note-path-code-review-opus.md F1, F3, F4,
F9; docs/reviews/note-path-bug-sweep-fable.md bugs 1, 2, 3, 6). Each test names its problem key and failed on
772552d. Fixture data and the in-memory fake provider only: no connection, every subscriber made up."""
import copy
import json
from collections import Counter
from datetime import datetime

import pytest

from qa.fake_provider import Fake
from sender import common, deliver, plan as plan_mod
from sender.__main__ import main
from sitegen import morning, morning_page
from test_morning import D, inputs  # noqa: F401
from test_morning_sender_deliver import (DAY, SECRET, TZ, busy_day, go, people, settings, sub,  # noqa: F401
                                         plan)
from test_morning_sender_plan import ROOT, cfg_with, msite, read_note, site_with  # noqa: F401

SAMPLE = json.loads((ROOT / "site" / "fixtures" / "morning.sample.json").read_text(encoding="utf-8"))
NO_SEATS = {"district": None, "ward": None}


class Recording(Fake):
    """The fake provider, also noting who each email reaches when it is created (stamp mode: who holds its stamp)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.at_create = {}

    def create_email(self, payload, idempotency_key):
        row = super().create_email(payload, idempotency_key)
        self.at_create[self.email_rows[-1]["id"]] = self.audience(payload)
        return row


def emails_per_person(fake: Fake) -> Counter:
    """How many of the day's going emails reach each subscriber, counted both ways the provider could read the
    stamp filter: when each email was created (Recording) and now (at its publish time). The larger count."""
    now, then = Counter(), Counter()
    for row in fake.email_rows:
        if row["status"] in deliver.SENDING and row["metadata"].get("note_date") == DAY:
            now.update(fake.audience(row))
            then.update(getattr(fake, "at_create", {}).get(row["id"], set()))
    return now | then


# ------------------------------------------------------------------ audience-reach/default-signup-seatless (fix 1)
def test_seatless_default_picks_select_every_zoning_and_seats_entry():
    """audience-reach/default-signup-seatless: the form's default boxes (zoning, seats) with no saved seats took
    nothing on any day. Now, as the site's feeds do, every entry on those lists."""
    assert morning_page.DEFAULT_PICKS == ("zoning", "seats")
    ids = lambda lists, seats: [e["id"] for e in morning.select(SAMPLE, lists, seats)]  # noqa: E731
    on = lambda key: [e["id"] for e in SAMPLE["entries"] if key in e["lists"]]  # noqa: E731
    assert ids(["zoning"], NO_SEATS) == on("zoning") and ids(["zoning"], None) == on("zoning")
    assert ids(["seats"], NO_SEATS) == on("seats")
    assert set(ids(list(morning_page.DEFAULT_PICKS), NO_SEATS)) == set(on("zoning")) | set(on("seats"))
    # one seat stored: the printed-seat match as before (district 7 only: no ward-only case, no council vote)
    assert "rpc/item/Z-3-2024/rpc-2024-12-17" not in ids(["zoning"], {"district": 7, "ward": None})
    assert "council-a/vote/rc-1" not in ids(["seats"], {"district": 7, "ward": None})


def test_seatless_default_signup_has_an_edition_and_is_mailed(plan):
    """audience-reach/default-signup-seatless: the plan gives the default shape an edition, and three subscribers
    tagged exactly as the form posts them (note-zoning, note-seats, no seat tag) each get one email."""
    shape = common.signature(morning_page.DEFAULT_PICKS, None, None)
    assert shape == "seats,zoning|-|-" and shape in plan["signatures"]
    rows = [sub(n, ["zoning", "seats"]) for n in range(1, 4)]
    fake = Recording(rows)
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions, res.recipients) == (0, "sent", 1, 3), text
    assert emails_per_person(fake) == Counter({r["id"]: 1 for r in rows})


def test_seatless_shapes_keep_the_busy_day_plan_under_its_ceiling(msite):  # noqa: F811
    """audience-reach/default-signup-seatless: the seatless shapes add editions on the busy fixture day; keys still
    dedupe (one key per distinct selection) and the files stay under MAX_PLAN_BYTES."""
    built = plan_mod.build(msite, D, cfg_with())
    p = built["plan"]
    keys = [e["key"] for e in p["editions"]]
    assert len(keys) == len(set(keys)) == len(set(p["signatures"].values()))
    rows = {e["key"]: tuple(e["entry_ids"]) for e in p["editions"]}
    assert len(set(rows.values())) == len(rows)
    assert plan_mod.size_of(built) <= common.MAX_PLAN_BYTES
    for lists in (["zoning"], ["seats"], ["zoning", "seats"]):
        assert common.signature(lists, None, None) in p["signatures"]


# ------------------------------------------------------------------ audience-reach/ambiguous-seat-widens (PR #107 L1)
# Seat tags that name no usable district and no usable ward: two districts, out of range (99), malformed (0, 07,
# a suffix). Before the fix each read as "no seat" and so widened to every zoning and seats entry.
UNUSABLE_SEATS = [["note-district-5", "note-district-3"], ["note-district-99"], ["note-ward-99"], ["note-district-0"],
                  ["note-district-07"], ["note-ward-3; x"],
                  ["note-district-5", "note-district-3", "note-ward-1", "note-ward-2"]]


def _tagged(n: int, tags: list) -> dict:
    row = sub(n, [])
    row["tags"] = list(tags)
    return row


def _entries_of(plan, fake: Fake, sid: str) -> set:
    """The entry ids of every email created this run that reaches subscriber `sid` (stamp mode)."""
    by_stamp = {deliver.stamp_value(DAY, ed["key"], SECRET): ed for ed in plan["editions"]}
    return {i for p in fake.created if sid in fake.audience(p)
            for i in by_stamp[p["filters"]["filters"][0]["value"]]["entry_ids"]}


@pytest.mark.parametrize("seat_tags", UNUSABLE_SEATS)
def test_unusable_seat_tags_drop_zoning_and_seats_never_widen(seat_tags):
    s = settings()
    one = lambda tags: deliver.recipient({"id": "a", "type": "regular", "tags": tags, "metadata": {}}, s)  # noqa: E731
    r = one(["note-zoning", *seat_tags])
    assert (r.lists, r.district, r.ward) == ((), None, None)
    r = one(["note-zoning", "note-seats", "note-budget", *seat_tags])
    assert common.signature(r.lists, r.district, r.ward) == "budget|-|-"
    # no seat tag at all: still every zoning and seats entry (audience-reach/default-signup-seatless)
    r = one(["note-zoning", "note-seats"])
    assert common.signature(r.lists, r.district, r.ward) == "seats,zoning|-|-"
    # one usable seat of the two is kept, as before
    r = one(["note-zoning", "note-district-5", "note-district-3", "note-ward-2"])
    assert common.signature(r.lists, r.district, r.ward) == "zoning|-|2"
    r = one(["note-zoning", "note-district-5", "note-ward-99"])
    assert common.signature(r.lists, r.district, r.ward) == "zoning|5|-"


@pytest.mark.parametrize("seat_tags", [["note-district-5", "note-district-3"], ["note-district-99"]])
def test_the_reviewers_case_selects_no_zoning_entry(plan, msite, seat_tags):  # noqa: F811
    """The security review's proof: note-zoning with note-district-5 and note-district-3 (or note-district-99) took
    every zoning entry of the day. Now that person gets no email, and with Budget picked too, only budget entries;
    a seatless subscriber beside them still gets every zoning entry."""
    zoning = {e["id"] for e in read_note(msite)["entries"] if "zoning" in e["lists"]}
    assert zoning
    rows = [_tagged(1, ["note-zoning", *seat_tags]), _tagged(2, ["note-zoning", "note-budget", *seat_tags]),
            _tagged(3, ["note-zoning"])]
    fake = Recording(rows)
    res, text = go(plan, fake)
    assert (res.code, res.status) == (0, "sent"), text
    assert _entries_of(plan, fake, rows[0]["id"]) == set()
    got = _entries_of(plan, fake, rows[1]["id"])
    assert got and not got & zoning and got == set(next(ed["entry_ids"] for ed in plan["editions"]
                                                        if ed["key"] == plan["signatures"]["budget|-|-"]))
    assert zoning <= _entries_of(plan, fake, rows[2]["id"])


# ------------------------------------------------------------------ note-claim/recovery-green-no-send (fix 2)
def _rebuilt(plan):
    """The recovery run's plan: the note was collected and rebuilt (another note digest, one edition's body
    changed: a moved page number), and the selection is the same."""
    p = copy.deepcopy(plan)
    p["note_sha256"] = "f" * 64
    a, b = p["editions"][0], p["editions"][1]
    a["body"], b["body"] = b["body"], a["body"]          # other bodies (still bodies render writes), same selection
    return p


def test_recovery_after_a_partial_send_with_a_rebuilt_note_finishes_the_day(plan):
    """note-claim/recovery-green-no-send (Opus F1, Fable bug 6): run 1 creates one edition and fails; the recovery
    run's note digest differs but it selects the same, so it creates the two editions run 1 never reached."""
    fake = Recording(people(plan), fail={"create_email": [None, deliver.ProviderError("boom")]})
    res1, text1 = go(plan, fake)
    assert (res1.code, res1.status, res1.editions) == (1, "failed", 1), text1
    again = _rebuilt(plan)
    assert again["note_sha256"] != plan["note_sha256"] and deliver.plan_digest(again) == deliver.plan_digest(plan)
    res2, text2 = go(again, fake)
    assert (res2.code, res2.status, res2.editions) == (0, "sent", 2), text2
    assert len(fake.created) == 3 and len({p["metadata"]["note_edition"] for p in fake.created}) == 3
    assert set(emails_per_person(fake).values()) == {1}


def test_a_day_claimed_by_a_plan_that_selects_differently_fails_with_exit_3(plan):
    """note-claim/recovery-green-no-send: a true "claimed" (another selection: an entry added to an edition) sends
    nothing, so nobody gets two, and exits CLAIMED_EXIT (3) with a line saying why, so the job fails."""
    fake = Fake(people(plan), fail={"create_email": [None, deliver.ProviderError("boom")]})
    assert go(plan, fake)[0].editions == 1
    other = copy.deepcopy(plan)
    other["editions"][0]["entry_ids"].append("county/item/x/2026-11-16-formal")
    res, text = go(other, fake)
    assert deliver.CLAIMED_EXIT == 3
    assert (res.code, res.status, res.editions) == (3, "claimed", 0) and len(fake.created) == 1
    assert text.startswith(f"morning note {DAY}: claimed (today's emails came from a plan that selects differently")
    assert text.endswith("; emails created 0; recipients in total 0")


def test_never_twice_one_email_a_day_per_subscriber_across_recovery_runs(plan):
    """note-claim/never-twice: whatever the runs (a partial run, a recovery with a rebuilt note, someone who moved
    lists between runs, a run of a different selection, a plain re-run), no subscriber holds two of the day's
    emails."""
    rows = people(plan) + [sub(20, ["budget"]), sub(21, ["contracts"])]
    fake = Recording(rows, fail={"create_email": [None, deliver.ProviderError("boom")]})
    assert go(plan, fake)[0].editions == 1                               # run 1: one edition, then fails
    first = fake.created[0]["metadata"]["note_edition"]
    mover = next(s for s in fake.subs.values() if s["metadata"].get("note_edition") == first)
    mover["tags"] = [common.list_tag("contracts")]                       # between the runs: moves to another edition
    res, _ = go(_rebuilt(plan), fake)                                    # recovery: the rest
    assert (res.status, res.editions) == ("sent", 2)
    assert mover["id"] not in set().union(*(fake.audience(p) for p in fake.created[1:]))
    other = copy.deepcopy(plan)
    other["signatures"] = dict(list(other["signatures"].items())[1:])
    assert go(other, fake)[0].status == "claimed"                        # another selection: nothing
    go(plan, fake)                                                       # a plain re-run: nothing more
    per = emails_per_person(fake)
    assert per and max(per.values()) == 1, per
    assert len(fake.created) == len({p["metadata"]["note_edition"] for p in fake.created})


# ------------------------------------------------------------------ note-claim/draft-counts-done (fix 3, Opus F3)
def test_an_edition_taken_back_to_a_draft_is_not_done_on_the_rerun(plan):
    """note-claim/draft-counts-done: run 1's first email fails its echo check and is taken back to a draft. The
    re-run sends the other two editions, never creates the drafted one again (its readers hold its stamp: never
    twice), and ends non-zero ("held"), not "sent"."""
    def echo(row):
        if "filters" in row:
            row["filters"]["filters"][0]["id"] = "rule-1"
        return row
    fake = Recording(people(plan), echo=echo)
    res1, _ = go(plan, fake)
    assert res1.code == 1 and fake.unscheduled and len(fake.created) == 1
    fake.echo = None
    res2, text2 = go(plan, fake)
    assert (res2.code, res2.status, res2.editions) == (2, "held", 2), text2
    drafted = len(fake.at_create["em-1"])                    # its readers hold its stamp and get nothing today
    assert res2.recipients + drafted == 4                     # people(): four confirmed readers over three editions
    assert "a person must look at it" in text2 and text2.endswith(f"; emails created 2; recipients in total {res2.recipients}")
    assert len(fake.created) == 3 and len({p["metadata"]["note_edition"] for p in fake.created}) == 3
    assert [r["status"] for r in fake.email_rows].count("draft") == 1
    assert max(emails_per_person(fake).values()) == 1
    res3, _ = go(plan, fake)                                              # and again: still held, nothing created
    assert (res3.code, res3.status, res3.editions, len(fake.created)) == (2, "held", 0, 3)


def test_ids_mode_still_counts_its_draft_as_the_claim(plan):
    """note-claim/draft-counts-done, scope: in `ids` mode the draft is the email (send-draft), so a draft of ours
    stays done: never twice before never missed."""
    fake = Fake(people(plan))
    assert go(plan, fake, s=settings(mode="ids"))[0].editions == 3
    res, _ = go(plan, fake, s=settings(mode="ids"))
    assert (res.code, res.status, res.editions) == (0, "sent", 0) and len(fake.sent_drafts) == 3


# ------------------------------------------------------------------ sender-silent-zero/reread-mismatch (fix 4)
class NoTagsOnReread(Fake):
    def subscriber(self, subscriber_id):
        row = super().subscriber(subscriber_id)
        if row is not None:
            row.pop("tags", None)
        return row


class NotFoundOnReread(Fake):
    def subscriber(self, subscriber_id):
        super().subscriber(subscriber_id)
        return None


@pytest.mark.parametrize("kind", [NoTagsOnReread, NotFoundOnReread])
def test_recipients_due_but_none_survive_the_reread_is_not_green(plan, kind):
    """sender-silent-zero/reread-mismatch (Fable bug 2): the one-subscriber read lacks the listing's tags (or 404s)
    for everyone: no stamp, no email, and the run must not end "sent", exit 0."""
    fake = kind(people(plan))
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions, res.recipients) == (2, "reread-mismatch", 0, 0), text
    assert "set_metadata" not in fake.calls and fake.created == []


def test_some_recipients_changing_since_the_listing_is_still_a_normal_run(plan):
    """sender-silent-zero/reread-mismatch, control: one person changing their picks is not a provider problem."""
    fake = Fake(people(plan))
    fake.after_listing = lambda subs: subs["sub-0003-secret"].update(tags=[common.list_tag("zoning")])
    res, _ = go(plan, fake)
    assert (res.code, res.status, res.editions) == (0, "sent", 2)


# ------------------------------------------------------------------ plan-contract/send-true-no-edition (fix 5)
def test_a_morning_nobody_can_select_is_a_no_send_plan_not_a_failed_note(msite, tmp_path, monkeypatch, capsys):  # noqa: F811
    """plan-contract/send-true-no-edition (Fable bug 3): a note with entries that no shape selects wrote send true
    with no edition, which deliver refuses (exit 2, a false note-failed issue). Now send false, reason
    "unselectable": the dry run and a live run are a no-send, exit 0, with the usual summary line."""
    note = read_note(msite)
    assert note["entries"]
    monkeypatch.setattr(plan_mod, "placed", lambda *_a, **_k: [])     # nobody can select any entry today
    p = plan_mod.build(site_with(tmp_path, note), D, cfg_with())["plan"]
    assert (p["send"], p["reason"], p["editions"], p["signatures"]) == (False, "unselectable", [], {})
    assert deliver.check_plan(p) == p
    res, text = go(p, Fake(people_like()))
    assert (res.code, res.status) == (0, "no-send")
    assert text == f"morning note {DAY}: no-send (the plan says send false); emails created 0; recipients in total 0"
    res, text = go(p, Fake(people_like()), live=False)
    assert res.code == 0 and "plan: send false (unselectable); 0 edition(s)" in text
    (tmp_path / "plan.json").write_text(json.dumps(p), encoding="utf-8")
    capsys.readouterr()
    assert main(["deliver", "--plan", str(tmp_path / "plan.json"), "--config", str(ROOT / "config" / "site.yml")]) == 0


def people_like():
    return [sub(1, ["zoning", "seats"]), sub(2, ["budget"])]


# ------------------------------------------------------------------ note-claim/wrong-date-green (fix 6, Opus F9)
def test_a_plan_for_another_day_is_not_green(plan):
    """note-claim/wrong-date-green (Opus F9): a re-run of yesterday's note job sends nothing and now fails, so it
    is seen; still no provider call."""
    fake = Fake(people(plan))
    res, text = go(plan, fake, now=datetime(2026, 11, 12, 5, 0, tzinfo=TZ))
    assert (res.code, res.status) == (2, "wrong-date") and fake.calls == []
    assert text == f"morning note {DAY}: wrong-date (the plan is not for today; nothing sent); emails created 0; recipients in total 0"


# ------------------------------------------------------------------ provider-identity/duplicate-slug (fix 7, Opus F4)
def test_every_edition_is_created_with_its_own_slug_even_when_subjects_repeat(plan):
    """provider-identity/duplicate-slug (Opus F4): editions share subjects, and Buttondown derives a slug from the
    subject unless given one (EmailCreationErrorCode email_duplicate). Each email carries note-<day>-<key>."""
    fake = Fake(busy_day(plan))
    res, _ = go(plan, fake)
    assert res.status == "sent" and res.editions == 190
    slugs = [p["slug"] for p in fake.created]
    assert len({p["subject"] for p in fake.created}) < len(fake.created)          # subjects do repeat
    assert len(set(slugs)) == len(slugs)
    by_stamp = {deliver.stamp_value(DAY, e["key"], SECRET): e["key"] for e in plan["editions"]}
    for p in fake.created:
        assert p["slug"] == f"note-{DAY}-{by_stamp[p['metadata']['note_edition']]}"
        assert deliver.SLUG_RE.fullmatch(p["slug"]) and len(p["slug"]) <= 100


@pytest.mark.parametrize("stored_slug", ["a-new-record-your-clarksville-morning-note", None, "absent"])
def test_an_email_stored_under_another_slug_is_recorded_not_failed(plan, stored_slug):
    """render/slug-echo-unverified (fresh review, should-fix 1): nothing shows Buttondown echoes the slug, and the
    slug decides no audience, so an email stored under another slug, a null one or none is not taken back: the run
    is sent, and a slug that differs is counted in one line (a count, never the slug that came back)."""
    def echo(row):
        if stored_slug == "absent":
            row.pop("slug", None)
            return row
        return {**row, "slug": stored_slug}
    fake = Fake(people(plan), echo=echo)
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions) == (0, "sent", 3) and not fake.unscheduled
    assert "taken back" not in text and "a-new-record" not in text
    if stored_slug == "absent":
        assert "another slug" not in text
    else:
        assert "note: 3 email(s) came back with another slug than the one sent (or none); not a failure" in text
    assert text.splitlines()[-1].startswith(f"morning note {DAY}: sent;")      # the outcome step reads the last line
    ok = Fake(people(plan))
    res, text = go(plan, ok)
    assert res.status == "sent" and all("slug" in r for r in ok.email_rows) and "another slug" not in text
