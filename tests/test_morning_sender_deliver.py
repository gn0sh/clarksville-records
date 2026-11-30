# ruff: noqa: E501
"""The morning note sender's deliver stage against an in-memory fake provider (T4.4: sender/deliver.py; ADR 0004).
No test opens a connection: this package has no provider client. Every subscriber here is made up, with an
address at example.com, and the tests assert that none of it ever reaches the output."""
import contextlib
import copy
import dataclasses
import io
import re
import socket
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from conftest import shipped_with
from qa.fake_provider import Fake  # noqa: F401  (one copy: scripts/note-replay.py runs against it too)
from sitegen import config
from sender import common, deliver, plan as plan_mod, render, settings as settings_mod
from test_morning import D, inputs  # noqa: F401
from test_morning_sender_plan import TEST_HOSTS, cfg_with, msite  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
TZ = ZoneInfo("America/Chicago")
DAY = D.isoformat()
AT_5 = datetime(2026, 11, 11, 5, 0, tzinfo=TZ)            # the run ends before send_at (07:00)
SECRET_BODY = "RESPONSE-BODY-WITH-jane.roe@example.com"
SECRET = b"made-up-test-key-not-a-real-one-32b"   # the HMAC key of the stamps (live: the provider's API key)
OTHER_SECRET = b"another-made-up-test-key-of-32-bytes"


def stamp(key: str, day: str = DAY) -> str:
    return deliver.stamp_value(day, key, SECRET)


def settings(**kw) -> settings_mod.Settings:
    base = settings_mod.load(ROOT / "config" / "site.yml")
    hosts = base.link_hosts + tuple(TEST_HOSTS.split(","))
    return dataclasses.replace(base, **{"enabled": True, "canary_only": False, "link_hosts": hosts, **kw})


def sub(n: int, lists=("budget",), district=None, ward=None, type_="regular", **meta) -> dict:
    """A made-up subscriber as a provider would return one, with the fields the sender must never keep. The lists
    and seats are the form's tags (common.list_tag, seat_tag_prefix); `meta` is other metadata, and a tag the
    sender did not define ("vip") rides along to show it is ignored."""
    tags = [common.list_tag(k) for k in lists] + ["vip"]
    if district is not None:
        tags.append(f"{common.seat_tag_prefix('district')}{district}")
    if ward is not None:
        tags.append(f"{common.seat_tag_prefix('ward')}{ward}")
    return {"id": f"sub-{n:04d}-secret", "email_address": f"person{n}@example.com", "type": type_, "tags": tags,
            "metadata": dict(meta), "ip_address": "192.0.2.10", "notes": "made-up fixture person"}


@pytest.fixture(scope="module")
def plan(msite):  # noqa: F811
    return plan_mod.build(msite, D, cfg_with())["plan"]


def key_for(plan, lists, district=None, ward=None) -> str:
    return plan["signatures"][common.signature(lists, district, ward)]


def people(plan) -> list[dict]:
    """Made-up subscribers over three editions, and three who must get nothing."""
    assert len({key_for(plan, ["budget"]), key_for(plan, ["contracts"]), key_for(plan, ["budget", "contracts"])}) == 3
    return [sub(1, ["budget"]), sub(2, ["budget"], district=7), sub(3, ["contracts"]),
            sub(4, ["budget", "contracts"], ward=3, favourite="blue"),
            sub(5, ["budget"], type_="unactivated"), sub(6, ["contracts"], type_="unsubscribed"),
            sub(7, [])]                                                # confirmed, but picked no list


def go(plan, provider, s=None, now=AT_5, live=True, sleeps=None, canary_ids=None, secret=SECRET, clock=None):
    lines = []
    res = deliver.run(plan, s or settings(), provider=provider, live=live, now=now, canary_ids=canary_ids,
                      stamp_secret=secret, clock=clock,
                      sleep=(sleeps.append if sleeps is not None else lambda _s: None), out=lines.append)
    return res, "\n".join(lines)


# ------------------------------------------------------------------ nothing happens unless everything says go
def test_without_live_no_provider_call_at_all(plan):
    fake = Fake(people(plan))
    res, text = go(plan, fake, live=False)
    assert res == deliver.Outcome(0, "dry-run") and fake.calls == []
    assert "dry run, no connection opened, nothing sent" in text and f"{len(plan['editions'])} edition(s)" in text


def test_live_with_send_false_makes_no_provider_call(plan):
    for reason in ("quiet", "backfill", "disabled"):
        fake = Fake(people(plan))
        res, _ = go({**plan, "send": False, "reason": reason}, fake)
        assert (res.code, res.status, res.editions) == (0, "no-send", 0) and fake.calls == []


def test_a_disabled_config_sends_nothing_even_with_a_send_true_plan(plan, tmp_path):
    fake = Fake(people(plan))
    res, text = go(plan, fake, s=settings(enabled=False))
    assert (res.code, res.status, res.editions, res.recipients) == (0, "disabled", 0, 0) and fake.calls == []
    assert "emails created 0; recipients in total 0" in text
    off = settings_mod.load(shipped_with(tmp_path, enabled=False))     # the shipped file with the switch off
    off = dataclasses.replace(off, link_hosts=settings().link_hosts, canary_only=False)   # (the made-up site's links)
    assert off.enabled is False and go(plan, fake, s=off)[0].status == "disabled" and fake.calls == []


def test_live_without_a_provider_sends_nothing(plan):
    res, _ = go(plan, None)
    assert (res.code, res.status) == (2, "no-provider")


@pytest.mark.parametrize("now", [AT_5 - timedelta(days=1), AT_5 + timedelta(days=1),
                                 datetime(2026, 11, 12, 5, 30, tzinfo=ZoneInfo("UTC"))])   # 23:30 on Nov 11, Central
def test_a_plan_for_another_day_sends_nothing(plan, now):
    fake = Fake(people(plan))
    if now.tzinfo.key == "UTC":
        res, _ = go(plan, fake, now=now)
        assert (res.code, res.status) == (3, "missed") and fake.calls == []            # still Nov 11 in the site's zone, but late
        return
    res, _ = go(plan, fake, now=now)
    assert (res.code, res.status) == (2, "wrong-date") and fake.calls == []      # F9: non-zero, so it is seen


def test_the_day_is_judged_in_the_sites_zone_not_utc(plan):
    """00:30 Central on Nov 11 is 06:30 UTC on Nov 11; 23:30 Central on Nov 10 is 05:30 UTC on Nov 11."""
    fake = Fake(people(plan))
    assert go(plan, fake, now=datetime(2026, 11, 11, 5, 30, tzinfo=ZoneInfo("UTC")))[0].status == "wrong-date"
    assert fake.calls == []
    assert go(plan, fake, now=datetime(2026, 11, 11, 6, 30, tzinfo=ZoneInfo("UTC")))[0].status == "sent"


def test_past_latest_send_is_missed_and_sends_nothing(plan):
    fake = Fake(people(plan))
    res, text = go(plan, fake, now=datetime(2026, 11, 11, 10, 1, tzinfo=TZ))
    assert (res.code, res.status) == (deliver.MISSED_EXIT, "missed") and deliver.MISSED_EXIT == 3 and fake.calls == [] and "missed" in text
    assert go(plan, Fake(people(plan)), now=datetime(2026, 11, 11, 10, 0, tzinfo=TZ))[0].status == "late"   # no margin left
    assert go(plan, Fake(people(plan)), now=datetime(2026, 11, 11, 9, 55, tzinfo=TZ))[0].status == "sent"


def test_a_clock_without_a_zone_sends_nothing(plan):
    fake = Fake(people(plan))
    assert go(plan, fake, now=datetime(2026, 11, 11, 5, 0))[0].code == 2 and fake.calls == []


def test_a_plan_with_another_time_zone_sends_nothing(plan):
    fake = Fake(people(plan))
    assert go({**plan, "timezone": "Pacific/Kiritimati"}, fake)[0].code == 2 and fake.calls == []


def test_max_editions_counts_only_editions_with_a_recipient_before_the_first_write(plan):
    """The plan holds every edition any shape could get (199 on day D); max_editions bounds the emails this run
    would create, so it counts the editions that have a recipient, and stops before any write."""
    assert len(plan["editions"]) > 3
    for mode in ("stamp", "ids"):
        fake = Fake(people(plan))                          # people(): three editions with a recipient
        res, text = go(plan, fake, s=settings(mode=mode, max_editions=2))
        assert (res.code, res.status, res.editions) == (2, "over-limit", 0) and "max_editions" in text
        assert fake.calls == ["emails", "subscribers"]     # listings only: no stamp, no email
        assert go(plan, Fake(people(plan)), s=settings(mode=mode, max_editions=3))[0].editions == 3
    shipped = settings_mod.load(ROOT / "config" / "site.yml").max_editions
    assert go(plan, Fake(people(plan)), s=settings(max_editions=shipped))[0].status == "sent"


def busy_day(plan, n: int = 190) -> list[dict]:
    """n made-up subscribers, each alone in an edition of their own: the busiest day we have measured (day D's real
    RPC agenda, 27 cases printing 7 districts and 3 wards, plans 199 editions) with the whole list on."""
    first = {}
    for sig, key in sorted(plan["signatures"].items()):
        first.setdefault(key, sig)
    assert len(first) >= n
    out = []
    for i, sig in enumerate(sorted(first.values())[:n]):
        lists, d, w = sig.split("|")
        out.append(sub(i + 1, lists.split(","), None if d == "-" else int(d), None if w == "-" else int(w)))
    return out


@pytest.mark.parametrize("mode", ["stamp", "ids"])
def test_a_190_edition_day_is_sent_whole_with_the_shipped_limits(plan, mode):
    """sender/max-editions-busy-day: with the old cap (80) a busy day with the whole list on sent nothing. With the
    shipped limits all 190 editions go, each once, to exactly its one person, and a second run sends nothing more."""
    import yaml
    shipped = settings_mod.load(ROOT / "config" / "site.yml")
    fake = Fake(busy_day(plan))
    res, text = go(plan, fake, s=settings(mode=mode))
    assert (res.code, res.status, res.editions, res.recipients) == (0, "sent", 190, 190), text
    assert len({p["metadata"]["note_edition"] for p in fake.created}) == len(fake.created) == 190
    if mode == "stamp":
        assert sorted(len(fake.audience(p)) for p in fake.created) == [1] * 190
        assert set().union(*(fake.audience(p) for p in fake.created)) == set(fake.subs)
    else:
        assert sorted(len(ids) for _, ids in fake.sent_drafts) == [1] * 190
    # sender/run-time-budget: the run fits the note job. Every request at the client's pace (buttondown.py
    # MIN_INTERVAL, read from the file: this suite never imports the client): the busy day in under half the
    # timeout, and a run at both caps (2 listings, 1 request per email, 3 per recipient: read by id, re-read, stamp)
    # inside it at that pace only (with a 0.4 s round trip the caps do not fit: test_morning_sender_buttondown.py
    # test_the_run_time_budget_counts_the_round_trip)
    pace = float(re.search(r"(?m)^MIN_INTERVAL = ([0-9.]+)", (ROOT / "sender" / "buttondown.py").read_text()).group(1))
    job = yaml.safe_load((ROOT / ".github" / "workflows" / "daily-update.yml").read_text(encoding="utf-8"))
    budget = job["jobs"]["note"]["timeout-minutes"] * 60 / 2
    assert pace > 0 and len(fake.calls) * pace < budget
    assert (2 + shipped.max_editions + 3 * shipped.max_recipients) * pace < budget * 2
    again, _ = go(plan, fake, s=settings(mode=mode))
    assert (again.status, again.editions, len(fake.created)) == ("sent", 0, 190)      # never twice


def test_a_busy_day_cut_off_part_way_is_finished_by_a_rerun_without_sending_twice(plan):
    """A run stopped after 100 of 190 emails (a provider error, the job's timeout) leaves those 100 claimed; the
    next run of the same plan creates the other 90 and none of the first 100 again."""
    fake = Fake(busy_day(plan), fail={"create_email": [None] * 100 + [deliver.ProviderError("email create")]})
    res, _ = go(plan, fake)
    assert (res.code, res.status, res.editions, len(fake.created)) == (1, "failed", 100, 100)
    res, _ = go(plan, fake)
    assert (res.code, res.status, res.editions) == (0, "sent", 90)
    editions = [p["metadata"]["note_edition"] for p in fake.created]
    assert len(editions) == len(set(editions)) == 190
    assert sorted(len(fake.audience(p)) for p in fake.created) == [1] * 190


@pytest.mark.parametrize("change", [
    {"schema": "morning-send/0"}, {"date": "2026-11-11\n"}, {"send": "yes"}, {"editions": {}},
    {"signatures": {"budget|-|-": "ffffffffffff"}}, {"signatures": {"*|-|-": None}}, {"note_sha256": "x"},
    {"editions": [{"key": "../../etc", "subject": "s", "body": "b", "entry_ids": ["a"]}]},
    {"editions": [{"key": "0123456789ab", "subject": "s\nBcc: x", "body": "b", "entry_ids": ["a"]}]},
    {"editions": [{"key": "0123456789ab", "subject": "s", "body": "b", "entry_ids": ["a"], "filters": {}}]},
    {"editions": [{"key": "0123456789ab", "subject": "s", "body": "b" * 600_000, "entry_ids": ["a"]}]},
    {"editions": [], "signatures": {}},
    # plan-untrusted/log-injection: the plan comes from the job that parses untrusted PDFs, and the dry run prints
    # its reason and subjects into a public Actions log
    {"reason": "ok\n::error title=INJECTED::x"}, {"reason": "something"}, {"reason": None}, {"reason": "quiet"},
    {"send": False, "reason": "ok"},
    {"date": "\u0662\u0660\u0662\u0666-\u0661\u0661-\u0661\u0661"},          # Arabic-Indic digits match \d
])
def test_a_malformed_plan_sends_nothing(plan, change):
    fake = Fake(people(plan))
    res, text = go({**plan, **change}, fake)
    assert (res.code, res.status) == (2, "bad-plan") and fake.calls == [] and "nothing sent" in text
    assert go([], fake)[0].code == 2 and go(None, fake)[0].code == 2


@pytest.mark.parametrize("subject", ["s\nBcc: x", "s\u2028::error title=INJECTED::x", "s\u0085x", "s\u2029x",
                                     "s\x1b[2Kx", "s\u202ex", "s\x0bx", "s\u200bx", "s\u00a0x", ""])
def test_a_subject_that_is_not_one_printable_line_sends_nothing(plan, subject):
    """Each edition stays valid but for its subject, so the subject check is what refuses it."""
    bad = copy.deepcopy(plan)
    bad["editions"][0]["subject"] = subject
    fake = Fake(people(plan))
    res, text = go(bad, fake)
    assert (res.code, res.status) == (2, "bad-plan") and "subject" in text and fake.calls == []
    assert go(copy.deepcopy(plan), Fake(people(plan)))[0].status == "sent"


@pytest.mark.parametrize("subject", [
    "Daylight morning note, November 12, 2026",                          # another day's
    "Daylight morning note, November 11, 2026 - URGENT: reply with your password",
    "Official notice from the City", "Daylight morning note,  November 11, 2026", "Daylight",
    # note-titles: topics subjects too, read back into the config's phrases and checked against the edition
    "2 lawsuits: your Clarksville morning note", "999 zone changes: your Clarksville morning note",
    "A zone change: your Clarksville morning note - URGENT", "a zone change: your Clarksville morning note"])
@pytest.mark.parametrize("mode", ["stamp", "ids"])
def test_a_subject_other_than_the_one_the_config_gives_sends_nothing(plan, subject, mode):
    """sender/plan-untrusted/subject-unchecked: each subject is rebuilt from the repository's site_name and
    text.subject for the plan's day; a printable but different one (the plan comes from the job that parses
    untrusted PDFs) is refused before any provider call, in every edition and in the dry run too. note-titles: or
    read back into the config's subject phrases (deliver.subject_ok, tests/test_morning_sender_titles.py)."""
    assert all(deliver.subject_ok(settings(), DAY, e["subject"], len(e["entry_ids"])) for e in plan["editions"])
    for i in (0, len(plan["editions"]) - 1):
        bad = copy.deepcopy(plan)
        bad["editions"][i]["subject"] = subject
        fake = Fake(people(plan))
        res, text = go(bad, fake, s=settings(mode=mode))
        assert (res.code, res.status) == (2, "bad-plan") and "subject" in text and fake.calls == []
        assert go(bad, fake, live=False)[0].status == "bad-plan"


def test_the_expected_subject_comes_from_the_repository_config_not_the_plan(plan):
    fake = Fake(people(plan))
    # note-titles: the plan's subjects are topics subjects, read back with the repository's phrases and place
    other = tuple((k, v.replace("morning note", "evening note")) for k, v in settings().subject_text)
    res, _ = go(copy.deepcopy(plan), fake, s=settings(subject_text=other))
    assert (res.code, res.status) == (2, "bad-plan") and fake.calls == []
    res, _ = go(copy.deepcopy(plan), Fake(people(plan)), s=settings(place="Elsewhere"))
    assert res.status == "bad-plan"
    day = copy.deepcopy(plan)       # the day's template form: rebuilt from site_name and text.subject
    for ed in day["editions"]:
        ed["subject"] = f"Daylight morning note, {render.day_words(DAY)}"
    assert go(copy.deepcopy(day), Fake(people(plan)))[0].status == "sent"
    for s in (settings(subject_template="{site_name} note for {date}"), settings(site_name="Elsewhere")):
        assert go(copy.deepcopy(day), Fake(people(plan)), s=s)[0].status == "bad-plan"
    for broken in ({"site_name": ""}, {"subject_template": ""}):
        assert go(copy.deepcopy(plan), Fake(people(plan)), s=settings(**broken))[0].status == "bad-plan"


def test_deliver_rebuilds_the_subject_exactly_as_render_writes_it():
    ctx = {"site_name": "Day  light­", "text": {"subject": "{site_name}\tnote, {date} "}}
    for day in ("2026-01-01", "2026-11-11", "2028-02-29"):
        assert render.subject(ctx, day) == common.subject_line("{site_name}\tnote, {date} ", "Day  light­", day)
    s = settings_mod.load(ROOT / "config" / "site.yml")
    assert (s.site_name, s.subject_template) == (config.SITE["site_name"],
                                                 config.SITE["morning_note"]["sender"]["text"]["subject"])
    assert deliver.expected_subject(s, "2026-13-40") is None


def test_a_signature_with_non_ascii_digits_sends_nothing(plan):
    bad = copy.deepcopy(plan)
    bad["signatures"]["budget|1\u0667|-"] = next(iter(bad["signatures"].values()))
    res, text = go(bad, Fake(people(plan)))
    assert (res.code, res.status) == (2, "bad-plan") and "signature" in text


def test_a_malformed_plan_is_refused_in_the_dry_run_too(plan):
    """The dry run prints the plan's reason and subjects; an injected line must never reach the log."""
    res, text = go({**plan, "reason": "ok\n::error title=INJECTED::x"}, Fake(), live=False)
    assert (res.code, res.status) == (2, "bad-plan") and "INJECTED" not in text


def test_the_shared_patterns_take_ascii_digits_only():
    arabic = "\u0662\u0660\u0662\u0666-\u0661\u0661-\u0661\u0661"
    assert common.DATE_RE.fullmatch(arabic) is None and common.DATE_RE.fullmatch("2026-11-11")
    assert deliver.STAMP_RE.fullmatch(arabic + ".0123456789ab.0123456789abcdef") is None
    assert common.TIME_RE.fullmatch("0\u0667:00") is None and common.TIME_RE.fullmatch("07:00")
    assert common.SIGNATURE_RE.fullmatch("budget|1\u0667|-") is None and common.SIGNATURE_RE.fullmatch("budget|7|-")
    for rx in (common.DATE_RE, common.TIME_RE, common.SIGNATURE_RE, deliver.STAMP_RE):
        assert "\\d" not in rx.pattern


@pytest.mark.parametrize("reason", ["quiet", "backfill", "disabled", "unselectable"])
def test_every_no_send_reason_the_plan_stage_writes_is_accepted(plan, reason):
    assert deliver.REASONS == ("ok", "quiet", "backfill", "disabled", "unselectable")
    res, text = go({**plan, "send": False, "reason": reason}, Fake(), live=False)
    assert res.status == "dry-run" and f"({reason})" in text


# ------------------------------------------------------------------ a normal morning, both modes
def test_stamp_sends_one_scheduled_email_per_edition_to_exactly_its_people(plan):
    fake = Fake(people(plan))
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions, res.recipients) == (0, "sent", 3, 4)
    assert text == f"morning note {DAY}: sent; emails created 3; recipients in total 4"
    by_key = {p["metadata"]["note_edition"]: p for p in fake.created}
    want = {key_for(plan, ["budget"]): {"sub-0001-secret", "sub-0002-secret"},
            key_for(plan, ["contracts"]): {"sub-0003-secret"},
            key_for(plan, ["budget", "contracts"]): {"sub-0004-secret"}}
    assert set(by_key) == {stamp(k) for k in want}
    editions = {e["key"]: e for e in plan["editions"]}
    for key, ids in want.items():
        p = by_key[stamp(key)]
        assert fake.audience(p) == ids
        assert p["filters"]["filters"][0]["value"] == stamp(key)                     # exactly "<D>.<key>.<mac>"
        assert p["status"] == "scheduled" and p["publish_date"] == "2026-11-11T07:00:00-06:00"
        assert p["archival_mode"] == "disabled"
        assert p["metadata"] == {"note_date": DAY, "note_edition": stamp(key), "note_sha256": plan["note_sha256"],
                                 "note_plan": deliver.plan_digest(plan)}
        assert (p["subject"], p["body"]) == (editions[key]["subject"], editions[key]["body"])
        assert sorted(p) == ["archival_mode", "body", "filters", "metadata", "publish_date", "slug", "status", "subject"]
        assert p["slug"] == f"note-{DAY}-{key}"                                    # F4: unique per email
    assert [p["metadata"]["note_edition"] for p in fake.created] == sorted(by_key)    # in key order
    assert not fake.sent_drafts and len(set(fake.keys)) == len(fake.keys) == 7        # 4 stamps + 3 emails


def test_stamp_rereads_each_subscriber_just_before_the_write(plan):
    """L2: each subscriber is read again just before the write, not trusted from the listing. Someone whose shape
    (tags) or type changed since is not stamped (they get nothing today) and is not counted; a change outside our
    tags keeps them in."""
    def change(subs):
        subs["sub-0004-secret"]["tags"].append("another-tag")                     # same shape: kept
        subs["sub-0004-secret"]["metadata"]["favourite"] = "green"
        subs["sub-0002-secret"]["tags"] = ["note-contracts"]                      # another shape: skipped
        subs["sub-0003-secret"]["type"] = "unsubscribed"                           # left: skipped
    fake = Fake(people(plan))
    fake.after_listing = change
    res, _ = go(plan, fake)
    assert (res.status, res.editions, res.recipients) == ("sent", 2, 2)
    assert fake.subs["sub-0004-secret"]["metadata"] == {"note_edition": stamp(key_for(plan, ["budget", "contracts"]))}
    assert "note_edition" not in fake.subs["sub-0002-secret"]["metadata"]
    assert "note_edition" not in fake.subs["sub-0003-secret"]["metadata"]
    assert sorted(sorted(fake.audience(p)) for p in fake.created) == [["sub-0001-secret"], ["sub-0004-secret"]]
    assert fake.calls.count("subscriber") == 4                                     # one re-read per write


def test_a_failed_reread_stops_before_the_write(plan):
    fake = Fake(people(plan), fail={"subscriber": deliver.ProviderError(SECRET_BODY)})
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions) == (1, "failed", 0) and "set_metadata" not in fake.calls
    assert "subscriber re-read" in text and SECRET_BODY not in text


def test_stamp_write_replaces_the_metadata_with_the_stamp_alone_and_touches_nobody_else(plan):
    """sender/stamp-write-replaces: the provider's PATCH replaces the whole object (T4.0 probe), and the lists and
    seats are tags, so the write is exactly {"note_edition": <stamp>}. A key the public form wrote (a forged
    note_edition, "canary") is dropped by it; the tags are never written."""
    before = {s["id"]: copy.deepcopy(s) for s in people(plan)}
    before["sub-0001-secret"]["metadata"].update(note_edition=f"{DAY}.{'0' * 12}.{'0' * 16}", canary="yes")
    fake = Fake(before.values())
    go(plan, fake)
    four = fake.subs["sub-0004-secret"]
    assert four["metadata"] == {"note_edition": stamp(key_for(plan, ['budget', 'contracts']))}
    assert four["tags"] == before["sub-0004-secret"]["tags"] and "note-ward-3" in four["tags"]
    assert fake.subs["sub-0001-secret"]["metadata"] == {"note_edition": stamp(key_for(plan, ["budget"]))}
    for sid in ("sub-0005-secret", "sub-0006-secret", "sub-0007-secret"):
        assert fake.subs[sid] == before[sid]                           # unconfirmed, unsubscribed, no list: untouched
    for sid, s in fake.subs.items():                                   # only metadata ever changes
        assert {k: v for k, v in s.items() if k != "metadata"} == {k: v for k, v in before[sid].items() if k != "metadata"}


@pytest.mark.parametrize("now, want", [
    (datetime(2026, 11, 11, 8, 15, tzinfo=TZ), "2026-11-11T08:20:00-06:00"),
    (datetime(2026, 11, 11, 6, 57, tzinfo=TZ), "2026-11-11T07:02:00-06:00"),
    (datetime(2026, 11, 11, 6, 55, tzinfo=TZ), "2026-11-11T07:00:00-06:00"),
    (datetime(2026, 11, 11, 9, 55, tzinfo=TZ), "2026-11-11T10:00:00-06:00")])
def test_a_late_run_schedules_the_email_a_margin_ahead(plan, now, want):
    """provider-echo/immediate-after-send_at: never "now", so the echo check (and a take-back) runs before the email
    can leave: publish_date = max(send_at, now + 5 minutes). A run that starts before latest_send still sends."""
    assert deliver.PUBLISH_MARGIN == timedelta(minutes=5)
    fake = Fake(people(plan))
    assert go(plan, fake, now=now)[0].status == "sent"
    assert {p["publish_date"] for p in fake.created} == {want}
    assert {p["status"] for p in fake.created} == {"scheduled"}


def clock_of(*times):
    """A clock that gives these times in turn, then keeps giving the last."""
    left = list(times)
    return lambda: left.pop(0) if len(left) > 1 else left[0]


def test_publish_date_is_worked_out_per_edition_from_the_clock(plan):
    """provider-echo L1: stamping one edition's people can take minutes, so each edition's publish_date comes from
    the clock just before its email is created, not from the run's start."""
    at = lambda h, m: datetime(2026, 11, 11, h, m, tzinfo=TZ)              # noqa: E731
    fake = Fake(people(plan))
    res, _ = go(plan, fake, now=None, clock=clock_of(at(6, 50), at(6, 58), at(7, 10), at(7, 20)))
    assert res.status == "sent"
    assert [p["publish_date"] for p in fake.created] == ["2026-11-11T07:03:00-06:00", "2026-11-11T07:15:00-06:00",
                                                         "2026-11-11T07:25:00-06:00"]


def test_an_edition_that_could_not_leave_by_latest_send_stops_the_run(plan):
    """Under the margin: the email would be scheduled after latest_send, so it is not created; exit 2."""
    at = lambda h, m: datetime(2026, 11, 11, h, m, tzinfo=TZ)              # noqa: E731
    fake = Fake(people(plan))
    res, text = go(plan, fake, now=None, clock=clock_of(at(5, 0), at(5, 1), at(9, 56)))
    assert (res.code, res.status, res.editions) == (2, "late", 1) and len(fake.created) == 1
    assert "latest_send" in text
    fake = Fake(people(plan))
    assert go(plan, fake, now=at(9, 58))[0].status == "late" and fake.created == []


def test_ids_mode_rechecks_latest_send_before_each_draft_and_each_send(plan):
    """sender/never-late/ids-no-recheck: `ids` mails at once, so a run that crosses latest_send part way stops
    there: no further draft is created and no draft is sent after it (exit 2, "late")."""
    at = lambda h, m: datetime(2026, 11, 11, h, m, tzinfo=TZ)              # noqa: E731
    s = settings(mode="ids")
    # the run's start, then edition 1's draft and send, then edition 2's draft: past latest_send
    fake = Fake(people(plan))
    res, text = go(plan, fake, s=s, now=None, clock=clock_of(at(5, 0), at(9, 59), at(10, 0), at(10, 1)))
    assert (res.code, res.status, res.editions) == (2, "late", 1)
    assert len(fake.created) == 1 and len(fake.sent_drafts) == 1 and "latest_send" in text
    # past latest_send between edition 1's draft and its send: the draft is made (it claims the edition), never sent
    fake = Fake(people(plan))
    res, _ = go(plan, fake, s=s, now=None, clock=clock_of(at(5, 0), at(9, 59), at(10, 0) + timedelta(seconds=1)))
    assert (res.code, res.status, res.editions) == (2, "late", 0)
    assert len(fake.created) == 1 and fake.sent_drafts == []
    # in time throughout: all three are sent
    fake = Fake(people(plan))
    assert go(plan, fake, s=s, now=None, clock=clock_of(at(5, 0), at(9, 0)))[0].editions == 3


def test_ids_mode_drafts_then_sends_to_ids_and_never_writes_a_subscriber(plan):
    before = people(plan)
    fake = Fake(before)
    res, _ = go(plan, fake, s=settings(mode="ids"))
    assert (res.status, res.editions, res.recipients) == ("sent", 3, 4)
    assert "set_metadata" not in fake.calls and list(fake.subs.values()) == before
    assert all(p["status"] == "draft" and "filters" not in p and "publish_date" not in p for p in fake.created)
    sent = {fake.created[int(eid.split("-")[1]) - 1]["metadata"]["note_edition"]: ids for eid, ids in fake.sent_drafts}
    assert sent == {f"{DAY}.{key_for(plan, ['budget'])}": ["sub-0001-secret", "sub-0002-secret"],     # ids: no mac
                    f"{DAY}.{key_for(plan, ['contracts'])}": ["sub-0003-secret"],
                    f"{DAY}.{key_for(plan, ['budget', 'contracts'])}": ["sub-0004-secret"]}


def test_an_edition_with_no_recipient_creates_no_email(plan):
    fake = Fake([sub(1, ["budget"])])
    res, _ = go(plan, fake)
    assert (res.editions, res.recipients) == (1, 1) and len(fake.created) == 1
    quiet = {**plan, "signatures": {g: k for g, k in plan["signatures"].items() if g.split("|")[0] != "budget"}}
    fake = Fake([sub(5, ["contracts"], type_="unactivated"), sub(6, ["budget"]), sub(7, []), sub(8, [], district=3)])
    res, _ = go(quiet, fake)
    # receipt/sent-zero-false-failed: confirmed recipients, none of whom an edition selects: its own green status
    assert (res.code, res.status, res.editions) == (0, "none-due", 0) and fake.created == []
    assert "set_metadata" not in fake.calls


@pytest.mark.parametrize("mode", ["stamp", "ids"])
def test_recipients_with_seat_tags_only_end_no_list_tags_not_none_due(plan, mode):
    """receipt/none-due-masks-tag-loss (security delta S1): confirmed recipients who carry seat tags and no list tag
    select no edition, ever, so a form that dropped the list tags would read NOTHING NEW every day under `none-due`.
    The run fails instead (exit 2, its own status, the receipt's FAILED), totals only, before any write."""
    fake = Fake([sub(5, ["budget"], type_="unactivated"), sub(7, [], district=3), sub(8, [], ward=2),
                 sub(9, [], district=4, ward=7)])
    res, text = go(plan, fake, s=settings(mode=mode))
    assert (res.code, res.status, res.editions, res.recipients) == (2, "no-list-tags", 0, 0), text
    assert fake.created == [] and fake.sent_drafts == [] and "set_metadata" not in fake.calls
    assert text.startswith(f"morning note {DAY}: no-list-tags (") and "seat tags only" in text
    assert "sub-000" not in text and "example.com" not in text
    # one confirmed recipient with a list tag is enough: a day whose plan selects none of them is none-due again
    quiet = {**plan, "signatures": {g: k for g, k in plan["signatures"].items() if g.split("|")[0] != "budget"}}
    fake = Fake([sub(6, ["budget"]), sub(7, [], district=3)])
    res = go(quiet, fake, s=settings(mode=mode))[0]
    assert (res.code, res.status) == (0, "none-due")


@pytest.mark.parametrize("mode", ["stamp", "ids"])
def test_recipients_no_edition_selects_end_none_due_not_sent_zero(plan, mode):
    """receipt/sent-zero-false-failed (fresh review, should-fix 2): the plan has editions, the audience is not empty,
    and no subscriber's lists and seats get an edition: deliver ends `none-due` (exit 0, the receipt's NOTHING NEW),
    never `sent` with 0 emails (the receipt's FAILED). Nothing is created, stamped or sent."""
    # the same editions, and no shape that picked budget alone maps to one (its records are not new today)
    quiet = {**plan, "signatures": {g: k for g, k in plan["signatures"].items() if g.split("|")[0] != "budget"}}
    assert quiet["editions"] and len(quiet["signatures"]) < len(plan["signatures"])
    fake = Fake([sub(1, ["budget"]), sub(2, ["budget"], district=4), sub(3, [], ward=2)])
    res, text = go(quiet, fake, s=settings(mode=mode))
    assert (res.code, res.status, res.editions, res.recipients) == (0, "none-due", 0, 0), text
    assert fake.created == [] and fake.sent_drafts == [] and "set_metadata" not in fake.calls
    assert text == (f"morning note {DAY}: none-due (no recipient's lists and seats select an edition of today's "
                    "plan); emails created 0; recipients in total 0")


def test_stamp_mode_runs_the_stray_check_before_none_due(plan, monkeypatch):
    """audience/none-due-skips-stray-check (security delta S2): in `stamp` mode the stray check runs before the
    none-due return, on the held stamps (one of today's stamps among them), with its outcome unchanged: with no
    edition to mail, a stamp of today outside its audience reaches nothing, so the day stays none-due, no write."""
    quiet = {**plan, "signatures": {g: k for g, k in plan["signatures"].items() if g.split("|")[0] != "budget"}}
    held_stamp = stamp(key_for(plan, ["contracts"]))
    fake = Fake([sub(1, ["budget"], note_edition=held_stamp), sub(2, ["budget"])])
    seen = []
    real = deliver._strays

    def spy(held, by_key, expected, done):
        seen.append((sorted(v for _sid, v in held if isinstance(v, str)), dict(by_key), set(done)))
        return real(held, by_key, expected, done)

    monkeypatch.setattr(deliver, "_strays", spy)
    res, text = go(quiet, fake, s=settings(mode="stamp"))
    assert (res.code, res.status, res.editions) == (0, "none-due", 0), text
    assert seen == [([held_stamp], {}, set())]
    assert fake.created == [] and "set_metadata" not in fake.calls
    # ids mode has no stamps, so no stray check
    seen.clear()
    assert go(quiet, Fake([sub(2, ["budget"])]), s=settings(mode="ids"))[0].status == "none-due" and seen == []


def test_a_rerun_after_every_edition_went_stays_sent_not_none_due(plan):
    """receipt/sent-zero-false-failed, control: a second run of a plan whose editions were all created is `sent`
    with 0 new emails (the editions were due and went), not `none-due`; no audience at all stays `sent` 0 too."""
    fake = Fake(people(plan))
    assert go(plan, fake)[0].editions == 3
    assert go(plan, fake, now=AT_5 + timedelta(hours=1))[0].status == "sent"
    res, _ = go(plan, Fake([]))
    assert (res.code, res.status) == (0, "sent")


# ------------------------------------------------------------------ who may be mailed
@pytest.mark.parametrize("type_", ["unactivated", "unsubscribed", "removed", "undeliverable", "spammy", "", None, "REGULAR"])
def test_only_regular_subscribers_are_recipients(plan, type_):
    fake = Fake([sub(1, ["budget"], type_=type_), sub(2, ["budget"])])
    go(plan, fake)
    assert [fake.audience(p) for p in fake.created] == [{"sub-0002-secret"}]
    assert "note_edition" not in fake.subs["sub-0001-secret"]["metadata"]


def test_canary_only_reaches_only_the_ids_the_environment_names(plan, tmp_path):
    """audience/canary-self-set: a subscriber writes their own metadata through the public form, so a canary is
    named only by MORNING_NOTE_CANARY_IDS (the note job's environment), never by metadata."""
    rows = [sub(1, ["budget"]), sub(2, ["budget"]), sub(3, ["contracts"], canary="1"),
            sub(4, ["contracts"], canary=1), sub(5, ["budget"], type_="unactivated")]
    fake = Fake(rows)
    res, _ = go(plan, fake, s=settings(canary_only=True), canary_ids=frozenset({"sub-0002-secret", "sub-0005-secret"}))
    assert (res.editions, res.recipients) == (1, 1)
    assert [fake.audience(p) for p in fake.created] == [{"sub-0002-secret"}]
    # the deliver job's reader honours the switch both ways (Brian, 2026-11-16: the shipped value is false)
    assert settings_mod.load(shipped_with(tmp_path, canary_only=True)).canary_only is True
    assert settings_mod.load(shipped_with(tmp_path, canary_only=False)).canary_only is False


@pytest.mark.parametrize("ids", [None, frozenset()])
def test_canary_only_with_no_canary_list_sends_to_nobody(plan, ids):
    fake = Fake([sub(1, ["budget"], canary="1"), sub(2, ["contracts"], canary="1")])
    res, text = go(plan, fake, s=settings(canary_only=True), canary_ids=ids)
    assert (res.code, res.status, res.editions, res.recipients) == (0, "no-canary", 0, 0)
    assert fake.calls == [] and "MORNING_NOTE_CANARY_IDS" in text


def test_metadata_canary_is_not_read_at_all():
    r = deliver.recipient(sub(1, ["budget"], canary="1"), settings())
    assert not hasattr(r, "canary")
    src = (ROOT / "sender" / "deliver.py").read_text(encoding="utf-8")
    assert 'get("canary")' not in src and "['canary']" not in src


@pytest.mark.parametrize("text, want", [
    (None, None), ("", frozenset()), ("  ", frozenset()), ("a1b2-c3", frozenset({"a1b2-c3"})),
    ("a, b\nc", frozenset({"a", "b", "c"})), ("a\x1cb\r\n", frozenset({"a", "b"})),
    ("a,\x1f\v,b", None)])
def test_the_canary_list_is_read_from_the_environment_text(text, want):
    if want is None and text is not None:                  # an empty entry between ASCII separators: an error
        with pytest.raises(deliver.PlanInvalid):
            deliver.canary_ids(text)
    else:
        assert deliver.canary_ids(text) == want


@pytest.mark.parametrize("text", ["a;b", "a b@example.com", "x" * 65, "a,,b", "\u0661",
                                  # note-job/mask-unicode-ws: Unicode whitespace never separates ids (bash's mask
                                  # step does not split on it), so an id holding one is an error
                                  "a\u00a0b", "\u00a0a", "a\u00a0", "a,\u2003,b", "a\u2028b", "a\x85b",
                                  "a,\u3000b"])
def test_a_malformed_canary_list_is_an_error(text):
    with pytest.raises(deliver.PlanInvalid):
        deliver.canary_ids(text)


def test_the_cli_reads_the_canary_list_from_the_environment(monkeypatch):
    import sender.__main__ as cli
    monkeypatch.setenv("MORNING_NOTE_CANARY_IDS", "abc,def")
    assert cli._canary_from_env() == frozenset({"abc", "def"})
    monkeypatch.delenv("MORNING_NOTE_CANARY_IDS")
    assert cli._canary_from_env() is None


@pytest.mark.parametrize("tags, expect", [
    (["note-budget", "note-district-7; drop"], "budget|-|-"),
    (["note-budget", "note-district-7"], "budget|7|-"),
    (["note-budget", "note-district-22", "note-ward-13"], "budget|-|-"),          # one past the counts
    (["note-budget", "note-district-21", "note-ward-12"], "budget|21|12"),
    (["note-budget", "note-district-0", "note-ward--1"], "budget|-|-"),
    (["note-budget", "note-district-07", "note-ward- 3", "note-ward-3 "], "budget|-|-"),
    (["note-budget", "note-district-5", "note-district-7"], "budget|-|-"),       # two districts: neither counts
    (["note-budget", "note-ward-3", "note-ward-3"], "budget|-|3"),               # the same tag twice is one tag
    (["note-budget", "district-5", "ward-3", "5", "Note-district-5"], "budget|-|-"),
    (["note-zoning", "x", "vip", "zoning"], "zoning|-|-"),
    (["zoning", "budget", "Note-Budget", " note-budget", "note-budget,note-zoning", "note-*"], None),
    (["note-budget"] + [f"note-district-{n}" for n in range(1, 17)], None),      # more than a picker can post
    ([1, None, {"name": "note-budget"}, ["note-budget"]], None),
    ("note-budget", None), ({"note-budget": True}, None), (None, None), ([], None)])
def test_hostile_tags_are_ignored_not_passed_on(plan, tags, expect):
    """sender/tags-untrusted: the public form can add any tag, to any existing address. Whatever arrives, the sender
    works only with its own tag names, a known list key and one whole number in range per seat; the rest is
    treated as not set."""
    s = settings()
    r = deliver.recipient({"id": "sub-0001-secret", "type": "regular", "tags": tags, "metadata": {}}, s)
    got = common.signature(r.lists, r.district, r.ward) if r.lists else None
    assert got == expect
    fake = Fake([{"id": "sub-0001-secret", "type": "regular", "tags": tags, "metadata": {},
                  "email_address": "person1@example.com"}])
    go(plan, fake)
    for p in fake.created:
        assert p["filters"]["filters"][0]["value"] == stamp(plan['signatures'][expect])
    assert bool(fake.created) == (expect in plan["signatures"])


@pytest.mark.parametrize("meta", [{"lists": ["budget"]}, {"lists": "budget", "district": 7, "ward": 3},
                                  {"note-budget": True}, {"tags": ["note-budget"]}, {"canary": "yes"}])
def test_metadata_never_names_an_audience(plan, meta):
    """The form can write metadata on an existing subscriber (T4.0 probe), so lists and seats are read from tags
    only: metadata alone puts nobody on a list, and next to our tags it changes nothing."""
    s = settings()
    assert deliver.recipient({"id": "a", "type": "regular", "metadata": meta}, s).lists == ()
    r = deliver.recipient({"id": "a", "type": "regular", "tags": ["note-contracts"], "metadata": meta}, s)
    assert common.signature(r.lists, r.district, r.ward) == "contracts|-|-"
    fake = Fake([{"id": "sub-0001-secret", "type": "regular", "metadata": meta}])
    res, _ = go(plan, fake)                 # the one confirmed subscriber carries no note- tag (tags-silent-zero)
    assert (res.code, res.status, res.editions) == (2, "no-tags", 0) and fake.created == []
    assert "set_metadata" not in fake.calls


def test_a_subscriber_row_that_is_not_a_record_is_skipped(plan):
    s = settings()
    for raw in (None, "x", [], {"type": "regular"}, {"type": "regular", "id": 7}, {"type": "regular", "id": ""}):
        assert deliver.recipient(raw, s) is None
    assert deliver.recipient({"type": "regular", "id": "a", "metadata": "x", "tags": "x"}, s).lists == ()


def test_the_stamp_is_unguessable_from_the_public_note_and_stable_across_runs():
    """audience/stamp-self-set-race: "<day>.<key>" alone is computable from morning/<D>.json, so the stamp adds
    HMAC-SHA256(secret, "<day>.<key>")[:16]; the same secret gives the same stamp on a re-run."""
    import hashlib
    import hmac
    key = "0123456789ab"
    want = f"{DAY}.{key}." + hmac.new(SECRET, f"{DAY}.{key}".encode(), hashlib.sha256).hexdigest()[:16]
    assert deliver.stamp_value(DAY, key, SECRET) == want == stamp(key)
    assert deliver.STAMP_RE.fullmatch(want) and deliver.stamp_value(DAY, key, OTHER_SECRET) != want
    for secret in (b"", None, "text", SECRET[:31], b"x" * 31, SECRET.decode()):
        with pytest.raises(deliver.PlanInvalid):
            deliver.stamp_value(DAY, key, secret)


@pytest.mark.parametrize("short", [b"", b"x" * 31, SECRET[:31], "a-text-secret-of-more-than-32-chars"])
def test_a_stamp_secret_under_32_bytes_sends_nothing_and_nothing_stands_in(plan, short):
    """Low (b): a short key would make the stamp guessable; no other value is tried in its place."""
    assert len(SECRET) >= 32 and len(OTHER_SECRET) >= 32
    fake = Fake(people(plan))
    res, _ = go(plan, fake, secret=short)
    assert (res.code, res.status) == (2, "no-secret") and fake.calls == []
    assert go(plan, Fake(people(plan)), secret=b"x" * 32)[0].status == "sent"


def test_stamp_mode_without_the_secret_sends_nothing(plan):
    fake = Fake(people(plan))
    res, text = go(plan, fake, secret=None)
    assert (res.code, res.status) == (2, "no-secret") and fake.calls == []
    assert go(plan, Fake(people(plan)), s=settings(mode="ids"), secret=None)[0].status == "sent"   # ids needs none


@pytest.mark.parametrize("value", ["2026-11-11", "x 2026-11-11 y", "2026-11-11.{k}", "2026-11-11.{k}.0000000000000000",
                                   "2026-11-11.ffffffffffff.0123456789abcdef", ["2026-11-11.{k}"], 20261111])
def test_a_value_that_is_not_an_expected_stamp_neither_blocks_the_run_nor_gets_mail(plan, value):
    """Narrowed stray check: only exactly an expected stamp for today counts, so nobody can stop every send by
    putting today's date in their own metadata, and a guessed stamp is mailed nothing."""
    k = key_for(plan, ["budget"])
    value = value.replace("{k}", k) if isinstance(value, str) else [v.replace("{k}", k) for v in value] if isinstance(value, list) else value
    fake = Fake(people(plan) + [sub(9, [], note_edition=value)])                # picked no list: mailed nothing
    res, _ = go(plan, fake)
    assert (res.code, res.status, res.editions) == (0, "sent", 3)
    assert all("sub-0009-secret" not in fake.audience(p) for p in fake.created)


def test_a_subscriber_holding_todays_stamp_outside_its_audience_stops_the_run(plan):
    """audience/stamp-self-set: the stamp value is computable from the public note, so a stranger could set it on
    themselves through the form and the provider's filter would mail them. Any regular subscriber holding a stamp
    for today who is not in that edition's audience stops the run before any write."""
    value = stamp(key_for(plan, ['budget']))
    for rows, s in (([sub(1, ["budget"]), sub(9, ["budget"], note_edition=value)],          # not a canary
                     settings(canary_only=True)),
                    (people(plan) + [sub(9, [], note_edition=value)], settings())):
        fake = Fake(rows)
        res, text = go(plan, fake, s=s, canary_ids=frozenset({"sub-0001-secret"}))
        assert (res.code, res.status, res.editions) == (2, "stray-stamp", 0), text
        assert fake.calls == ["emails", "subscribers"] and "sub-0009" not in text


def test_a_stray_stamp_is_written_over_before_any_email_when_its_holder_gets_another_edition(plan):
    """audience/stamp-rerun-false-stray: a stray in another edition's audience this run (picked contracts, holds
    the budget stamp) is stamped for contracts before any email is created, so the budget email cannot reach them."""
    stranger = sub(9, ["contracts"], note_edition=stamp(key_for(plan, ["budget"])))
    fake = Fake(people(plan) + [stranger])
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions) == (0, "sent", 3), text
    by_key = {p["metadata"]["note_edition"]: fake.audience(p) for p in fake.created}
    assert "sub-0009-secret" not in by_key[stamp(key_for(plan, ["budget"]))]
    assert "sub-0009-secret" in by_key[stamp(key_for(plan, ["contracts"]))]
    assert fake.calls.index("set_metadata") < fake.calls.index("create_email")
    assert fake.calls[2:4] == ["subscriber", "set_metadata"]          # the stranger first, before every edition


def test_a_stray_who_changes_again_before_the_write_over_stops_the_run(plan):
    stranger = sub(9, ["contracts"], note_edition=stamp(key_for(plan, ["budget"])))
    fake = Fake(people(plan) + [stranger])
    fake.after_listing = lambda subs: subs["sub-0009-secret"].update(tags=["note-zoning"])
    res, _ = go(plan, fake)
    assert (res.code, res.status, res.editions) == (2, "stray-stamp", 0) and "create_email" not in fake.calls
    assert "set_metadata" not in fake.calls


@pytest.mark.parametrize("now_picks", [["contracts"], "a new edition", []])
@pytest.mark.parametrize("when", ["before 07:00", "after 07:00, A already sent"])
def test_a_rerun_after_a_stamped_subscriber_changed_lists_is_not_a_stray(plan, now_picks, when):
    """audience/stamp-rerun-false-stray and the invariant "one stamp, one email a day": run 1 stamped sub 1 for the
    budget edition A and created A; sub 1 then changed lists. Run 2 of the same plan neither stops at "stray-stamp"
    nor puts sub 1 in another edition, even one not created yet: they keep A's stamp and get A only. After 07:00 (A
    already sent) the same holds: no second email that day (the run creates nothing at all: "published")."""
    fake = Fake(people(plan))
    assert go(plan, fake)[0].editions == 3
    a = stamp(key_for(plan, ["budget"]))
    if now_picks == "a new edition":        # a shape whose edition run 1 did not create
        done = {p["metadata"]["note_edition"] for p in fake.created}
        sig = next(g for g, k in sorted(plan["signatures"].items()) if stamp(k) not in done)
        lists, d, w = sig.split("|")
        fake.subs["sub-0001-secret"]["tags"] = sub(1, lists.split(","), None if d == "-" else int(d),
                                                   None if w == "-" else int(w))["tags"]
    else:
        fake.subs["sub-0001-secret"]["tags"] = [common.list_tag(k) for k in now_picks]
    now = AT_5
    if when.startswith("after"):
        for row in fake.email_rows:
            row["status"] = "sent"
        now = datetime(2026, 11, 11, 7, 30, tzinfo=TZ)
    writes = fake.calls.count("set_metadata")
    res, text = go(plan, fake, now=now)
    want = "published" if when.startswith("after") else "sent"
    assert (res.code, res.status, res.editions) == (0, want, 0), text
    assert fake.calls.count("set_metadata") == writes                  # sub 1 is never stamped again
    assert fake.subs["sub-0001-secret"]["metadata"] == {"note_edition": a}
    editions = [p["metadata"]["note_edition"] for p in fake.created]
    assert len(editions) == len(set(editions)) == 3
    assert [p for p in fake.created if "sub-0001-secret" in fake.audience(p)] == \
        [p for p in fake.created if p["metadata"]["note_edition"] == a]                       # A only


def test_a_holder_of_a_created_edition_is_left_out_of_a_new_one_with_other_people(plan):
    """The invariant with company: sub 1 (holds A) and a new subscriber pick the same new shape; the new edition is
    created for the new subscriber alone."""
    fake = Fake(people(plan))
    go(plan, fake)
    done = {p["metadata"]["note_edition"] for p in fake.created}
    sig = next(g for g, k in sorted(plan["signatures"].items()) if stamp(k) not in done)
    lists, d, w = sig.split("|")
    shape = (lists.split(","), None if d == "-" else int(d), None if w == "-" else int(w))
    fake.subs["sub-0001-secret"]["tags"] = sub(1, *shape)["tags"]
    fake.subs["sub-0010-secret"] = sub(10, *shape)
    res, _ = go(plan, fake)
    assert (res.status, res.editions, res.recipients) == ("sent", 1, 1)
    assert fake.audience(fake.created[-1]) == {"sub-0010-secret"}


@pytest.mark.parametrize("held", [{"note_edition": "something the form wrote"}, {}])
def test_a_same_plan_run_after_send_at_creates_nothing_when_a_stamp_was_overwritten(plan, held):
    """security/stamp-cleared-after-publish: run 1 (05:00) created the day's editions and stamped their people; at
    07:00 they were published. A form post then overwrote sub 1's stamp and moved them to a shape with no email yet.
    Run 2 of the same plan at 07:20 can no longer see that sub 1 got one, so it creates no edition at all
    ("published", exit 0): no second email, no stamp written, not even the subscriber listing read."""
    fake = Fake(people(plan))
    assert go(plan, fake)[0].editions == 3
    for row in fake.email_rows:
        row["status"] = "sent"
    done = {p["metadata"]["note_edition"] for p in fake.created}
    sig = next(g for g, k in sorted(plan["signatures"].items()) if stamp(k) not in done)
    lists, d, w = sig.split("|")
    shape = (lists.split(","), None if d == "-" else int(d), None if w == "-" else int(w))
    fake.subs["sub-0001-secret"]["tags"] = sub(1, *shape)["tags"]
    fake.subs["sub-0001-secret"]["metadata"] = dict(held)
    calls, created = len(fake.calls), len(fake.created)
    res, text = go(plan, fake, now=datetime(2026, 11, 11, 7, 20, tzinfo=TZ))
    assert (res.code, res.status, res.editions, res.recipients) == (0, "published", 0, 0), text
    assert "already published" in text
    assert len(fake.created) == created and fake.calls[calls:] == ["emails"]
    assert fake.subs["sub-0001-secret"]["metadata"] == held                 # never stamped again
    # the same state before send_at (a rerun of a run cut short) still goes on to the editions not yet created
    assert go(plan, fake, now=datetime(2026, 11, 11, 6, 59, tzinfo=TZ))[0].status == "sent"


def test_the_stamp_idempotency_key_carries_the_stamp_held_now(plan):
    """sender/stamp-idem-replay: the same stamp written over a different held value uses another key, so the
    provider never answers it from memory without writing; over the same held value, the same key."""
    fake = Fake([sub(1, ["budget"])], fail={"create_email": [deliver.ProviderError("x")] * 2})
    go(plan, fake)
    first = fake.keys[-1]
    fake.subs["sub-0001-secret"]["metadata"] = {}                            # held as before run 1: same key
    go(plan, fake)
    assert fake.keys[-1] == first
    fake.subs["sub-0001-secret"]["metadata"] = {"note_edition": "something the form wrote"}
    go(plan, fake)
    assert fake.keys[-2] != first and fake.calls.count("create_email") == 3


@pytest.mark.parametrize("type_", ["premium", "gifted", "trialed", "churning", "past_due", "unactivated", None])
def test_a_stamp_held_by_a_subscriber_of_any_type_counts(plan, type_):
    """L3: the provider's filter may reach receiving types other than "regular" (paying, gifted, trial), which are
    never recipients here, so the stray check reads every row of the listing, whatever its type."""
    value = stamp(key_for(plan, ["budget"]))
    fake = Fake(people(plan) + [sub(9, ["budget"], type_=type_, note_edition=value)])
    res, _ = go(plan, fake)
    assert (res.code, res.status) == (2, "stray-stamp") and "set_metadata" not in fake.calls


def test_a_paying_or_gifted_subscriber_is_never_a_recipient(plan):
    """No paid tier exists; such a subscriber gets nothing (never a wrong email) until the sender learns the type."""
    fake = Fake([sub(1, ["budget"], type_="premium"), sub(2, ["budget"], type_="gifted"), sub(3, ["budget"])])
    res, _ = go(plan, fake)
    assert (res.editions, res.recipients) == (1, 1) and [fake.audience(p) for p in fake.created] == [{"sub-0003-secret"}]


def test_stamps_from_an_earlier_run_of_the_same_plan_or_another_day_are_fine(plan):
    fake = Fake(people(plan), fail={"create_email": [None, deliver.ProviderError("x")]})
    assert go(plan, fake)[0].status == "failed"                             # stamped edition 1 and 2's people
    fake.fail = {}
    assert go(plan, fake)[0].status == "sent"                               # their stamps are in `to`: fine
    old = sub(9, ["budget"], note_edition="2026-11-10.0123456789ab")         # yesterday's stamp
    unconfirmed = sub(8, ["contracts"], type_="unactivated", note_edition="2026-11-11")
    assert go(plan, Fake(people(plan) + [old, unconfirmed]))[0].status == "sent"
    assert go(plan, Fake(people(plan) + [unconfirmed]), s=settings(mode="ids"))[0].status == "sent"


def test_a_subscriber_listed_twice_is_one_recipient(plan):
    row = sub(1, ["budget"])
    for mode in ("stamp", "ids"):
        fake = Fake([row])
        fake.subscribers = lambda: [copy.deepcopy(row), copy.deepcopy(row)]       # a paged listing that overlaps
        res, _ = go(plan, fake, s=settings(mode=mode))
        assert (res.editions, res.recipients) == (1, 1)
        if mode == "stamp":
            assert fake.calls.count("set_metadata") == 1
        else:
            assert fake.sent_drafts[0][1] == ["sub-0001-secret"]


@pytest.mark.parametrize("zone", ["Mars/Olympus", "../../etc/passwd", ""])
def test_an_unknown_time_zone_is_a_clean_error(plan, zone):
    fake = Fake(people(plan))
    res, text = go({**plan, "timezone": zone}, fake, s=settings(timezone=zone))
    assert (res.code, res.status) == (2, "failed") and "time zone" in text and fake.calls == []


def test_the_address_is_dropped_at_the_boundary(plan):
    r = deliver.recipient(sub(1, ["budget"], district=7), settings())
    assert "example.com" not in repr(dataclasses.asdict(r)) and "sub-0001" not in repr(r)
    assert sorted(f.name for f in dataclasses.fields(r)) == ["district", "id", "lists", "ward"]


def test_over_max_recipients_sends_nothing(plan):
    fake = Fake([sub(n, ["budget"]) for n in range(1, 6)])
    res, _ = go(plan, fake, s=settings(max_recipients=4))
    assert (res.code, res.status) == (2, "over-limit") and fake.calls == ["emails", "subscribers"]
    assert go(plan, Fake([sub(n, ["budget"]) for n in range(1, 5)]), s=settings(max_recipients=4))[0].status == "sent"


# ------------------------------------------------------------------ never twice
@pytest.mark.parametrize("mode", ["stamp", "ids"])
def test_a_second_run_of_the_same_plan_sends_nothing_new(plan, mode):
    fake = Fake(people(plan))
    assert go(plan, fake, s=settings(mode=mode))[0].editions == 3
    created, drafts = len(fake.created), len(fake.sent_drafts)
    writes = fake.calls.count("set_metadata")
    res, _ = go(plan, fake, s=settings(mode=mode), now=AT_5 + timedelta(hours=1))
    assert (res.code, res.status, res.editions, res.recipients) == (0, "sent", 0, 0)
    assert (len(fake.created), len(fake.sent_drafts), fake.calls.count("set_metadata")) == (created, drafts, writes)


def test_a_run_that_died_after_edition_1_of_3_finishes_2_and_3_only(plan):
    fake = Fake(people(plan), fail={"create_email": [None, deliver.ProviderError(SECRET_BODY)]})
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions) == (1, "failed", 1) and len(fake.created) == 1
    first = fake.created[0]["metadata"]["note_edition"]
    fake.fail = {}
    res, _ = go(plan, fake)
    assert (res.code, res.status, res.editions) == (0, "sent", 2) and len(fake.created) == 3
    editions = [p["metadata"]["note_edition"] for p in fake.created]
    assert len(set(editions)) == 3 and editions.count(first) == 1


def test_ids_mode_never_resends_a_draft_whose_send_failed(plan):
    """Never twice before never missed: the draft is the claim, so the re-run skips that edition."""
    fake = Fake(people(plan), fail={"send_draft": [deliver.ProviderError("x")]})
    res, _ = go(plan, fake, s=settings(mode="ids"))
    assert (res.code, res.editions) == (1, 0) and len(fake.created) == 1 and fake.sent_drafts == []
    res, _ = go(plan, fake, s=settings(mode="ids"))
    assert res.editions == 2 and len(fake.created) == 3 and len(fake.sent_drafts) == 2


def test_a_day_claimed_by_a_different_note_sends_nothing(plan):
    other = {"id": "em-9", "status": "scheduled", "metadata": {"note_date": DAY, "note_edition": f"{DAY}.aaaaaaaaaaaa", "note_sha256": "0" * 64}}
    fake = Fake(people(plan), emails=[other])
    res, _ = go(plan, fake)
    assert (res.code, res.status, res.editions) == (deliver.CLAIMED_EXIT, "claimed", 0) and fake.calls == ["emails"]
    # one email of ours and one of another plan on the same day: still nothing
    ours = {"id": "em-8", "status": "scheduled", "metadata": {"note_date": DAY, "note_edition": f"{DAY}.bbbbbbbbbbbb", "note_sha256": plan["note_sha256"]}}
    fake = Fake(people(plan), emails=[ours, other])
    assert go(plan, fake)[0].status == "claimed" and fake.calls == ["emails"]


def test_another_plan_of_the_same_note_claims_the_day(plan):
    """sender/claim-plan-identity: a second plan of the same note (other code or config: here one edition lists an
    extra entry) has the same note digest but another plan digest, so it takes nothing of the first plan's as its
    own and sends nothing, and fails (note-claim/recovery-green-no-send: exit 3, so a person sees it)."""
    fake = Fake(people(plan))
    assert go(plan, fake)[0].editions == 3
    other = copy.deepcopy(plan)
    other["editions"][0]["entry_ids"].append("county/item/x/2026-11-16-formal")
    assert deliver.plan_digest(other) != deliver.plan_digest(plan) and other["note_sha256"] == plan["note_sha256"]
    res, _ = go(other, fake)
    assert (res.code, res.status, res.editions, len(fake.created)) == (3, "claimed", 0, 3)
    assert {p["metadata"]["note_plan"] for p in fake.created} == {deliver.plan_digest(plan)}
    assert go(plan, fake)[0].status == "sent" and len(fake.created) == 3          # the first plan: nothing twice


def test_the_claim_lists_emails_since_yesterday_in_the_sites_zone(plan):
    """sender/claim-listing-unbounded: the claim asks for emails created since yesterday, so every email of today is
    in it and the listing does not grow with the history."""
    fake = Fake(people(plan))
    go(plan, fake)
    assert fake.since == "2026-11-10"
    fake = Fake(people(plan))
    go(plan, fake, now=datetime(2026, 11, 11, 0, 30, tzinfo=TZ))         # 06:30 UTC: still Nov 11 in the zone
    assert fake.since == "2026-11-10"


# ------------------------------------------------------------------ sender/tags-silent-zero
def test_confirmed_subscribers_none_with_a_note_tag_end_the_run_non_zero(plan):
    """The form's tags did not arrive (runbook 4a): a green "sent, 0" would hide it, so the run fails, with totals
    only, before any write."""
    fake = Fake([sub(1, []), sub(2, [], favourite="blue"), sub(3, ["budget"], type_="unactivated")])
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions, res.recipients) == (2, "no-tags", 0, 0)
    assert fake.calls == ["emails", "subscribers"] and "sub-000" not in text and "example.com" not in text
    assert text.startswith(f"morning note {DAY}: no-tags (") and "none carries a note- tag" in text
    # nobody confirmed yet is a quiet morning, not a failure; one tagged subscriber is enough to send
    res = go(plan, Fake([sub(3, ["budget"], type_="unactivated")]))[0]
    assert (res.code, res.status) == (0, "sent")
    res = go(plan, Fake([sub(1, []), sub(4, ["budget"])]))[0]
    assert (res.code, res.status, res.editions) == (0, "sent", 1)


def test_emails_of_other_days_and_other_kinds_do_not_claim_the_day(plan):
    rows = [{"id": "em-1", "status": "sent", "metadata": {"note_date": "2026-11-10", "note_sha256": "0" * 64}},
            {"id": "em-2", "status": "sent", "metadata": {}}, {"id": "em-4", "status": "sent", "metadata": None}]
    assert go(plan, Fake(people(plan), emails=rows))[0].editions == 3


def test_a_listed_email_without_a_metadata_key_fails_closed(plan):
    """audience/provider-echo: a listing whose rows lack `metadata` cannot tell a claimed day from a free one."""
    fake = Fake(people(plan), emails=[{"id": "em-3", "status": "sent"}])
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions) == (1, "failed", 0) and fake.calls == ["emails"]
    assert "email listing" in text


def _drop_filter(row):
    row.pop("filters", None)
    return row


@pytest.mark.parametrize("echo", [
    _drop_filter, lambda r: {**r, "filters": {"filters": [], "groups": [], "predicate": "and"}},
    lambda r: {**r, "filters": {**r["filters"], "predicate": "or"}}, lambda r: {**r, "status": "about_to_send"},
    lambda r: {**r, "metadata": {**r["metadata"], "note_sha256": "0" * 64}}, lambda r: r["id"], lambda r: None,
    lambda r: {**r, "id": ""},
    # render/archival-not-echoed: stored on the public archive (any mode but the "disabled" sent)
    lambda r: {**r, "archival_mode": "enabled"}, lambda r: {**r, "archival_mode": None}])
def test_stamp_unschedules_an_email_the_provider_stored_differently(plan, echo):
    """audience/provider-echo: the stored email decides who gets it, so it must echo exactly the filter, status and
    claim deliver sent; otherwise it is taken back to a draft and the run fails before the next edition."""
    fake = Fake(people(plan), echo=echo)
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions) == (1, "failed", 0) and fake.calls.count("create_email") == 1
    assert "email check" in text
    stored = fake.email_rows[0]
    got = echo(copy.deepcopy(stored))
    if (isinstance(got, dict) and got.get("id")) or (isinstance(got, str) and got):
        assert fake.unscheduled == [stored["id"]] and stored["status"] == "draft"
        assert "may still be scheduled" not in text                      # taken back, and confirmed a draft
    else:
        # provider-echo/no-id-silent: no id came back, so nothing can be taken back: the output says so
        assert fake.unscheduled == [] and "an email may still be scheduled" in text


@pytest.mark.parametrize("answer", ["stuck", "none", "other id"])
def test_a_take_back_that_is_not_confirmed_a_draft_is_named(plan, answer):
    fake = Fake(people(plan), echo=_drop_filter)
    if answer == "stuck":
        fake.stuck = True
    real = fake.unschedule
    if answer == "none":
        fake.unschedule = lambda i, k: (real(i, k), None)[1]
    elif answer == "other id":
        fake.unschedule = lambda i, k: {**real(i, k), "id": "em-999"}
    res, text = go(plan, fake)
    assert (res.code, res.status) == (1, "failed") and "an email may still be scheduled" in text


@pytest.mark.parametrize("echo", [lambda r: {**r, "status": "scheduled"},
                                  lambda r: {**r, "filters": {"filters": [], "groups": [], "predicate": "and"}},
                                  lambda r: {**r, "metadata": {}}, lambda r: r["id"],
                                  lambda r: {**r, "archival_mode": "enabled"}])
def test_ids_never_sends_a_draft_the_provider_stored_differently(plan, echo):
    fake = Fake(people(plan), echo=echo)
    res, text = go(plan, fake, s=settings(mode="ids"))
    assert (res.code, res.status, res.editions) == (1, "failed", 0) and fake.sent_drafts == []
    assert "send_draft" not in fake.calls and "email check" in text


def test_a_failed_take_back_is_named_in_the_output(plan):
    fake = Fake(people(plan), echo=_drop_filter, fail={"unschedule": deliver.ProviderError(SECRET_BODY)})
    res, text = go(plan, fake)
    assert (res.code, res.status) == (1, "failed") and "an email may still be scheduled" in text
    assert SECRET_BODY not in text


def test_an_echo_without_an_archival_mode_is_accepted(plan):
    """render/archival-not-echoed: nothing on record shows the create answer carries archival_mode, so it is checked
    only when present (platform-facts: unverified)."""
    for mode in ("stamp", "ids"):
        fake = Fake(people(plan), echo=lambda r: {k: v for k, v in r.items() if k != "archival_mode"})
        res, _ = go(plan, fake, s=settings(mode=mode))
        assert (res.code, res.editions) == (0, 3) and fake.unscheduled == []


def test_a_faithful_echo_sends_and_unschedules_nothing(plan):
    for mode in ("stamp", "ids"):
        fake = Fake(people(plan))
        res, _ = go(plan, fake, s=settings(mode=mode))
        assert (res.code, res.editions) == (0, 3) and fake.unscheduled == [] and "unschedule" not in fake.calls


@pytest.mark.parametrize("failure", [
    {"fail": {"emails": deliver.ProviderError(SECRET_BODY)}}, {"fail": {"emails": TimeoutError(SECRET_BODY)}},
    {"rows": "cut short"}, {"rows": None}, {"rows": [["not", "a", "record"]]},
    {"rows": [{"id": "em-1", "metadata": "unreadable"}]}])
def test_a_failed_or_unreadable_email_listing_sends_nothing_and_fails(plan, failure):
    fake = Fake(people(plan), fail=failure.get("fail"))
    if "rows" in failure:
        fake.emails = lambda since: (fake.calls.append("emails"), failure["rows"])[1]
    res, text = go(plan, fake)
    assert (res.code, res.status, res.editions) == (1, "failed", 0) and fake.calls == ["emails"]
    assert "email listing" in text and SECRET_BODY not in text


def test_a_failed_subscriber_listing_sends_nothing_and_fails(plan):
    fake = Fake(people(plan), fail={"subscribers": deliver.ProviderError(SECRET_BODY)})
    res, text = go(plan, fake)
    assert (res.code, res.status) == (1, "failed") and fake.calls == ["emails", "subscribers"]
    fake = Fake(people(plan))
    fake.subscribers = lambda: None
    assert go(plan, fake)[0].code == 1 and fake.created == []


def test_idempotency_keys_are_stable_per_day_edition_and_step(plan):
    a, b = Fake(people(plan)), Fake(people(plan))
    go(plan, a)
    go(plan, b, now=AT_5 + timedelta(minutes=30))
    assert a.keys == b.keys and len(set(a.keys)) == len(a.keys)
    assert all(len(k) == 36 and "sub-" not in k for k in a.keys)       # a uuid5: no subscriber id inside
    assert deliver.idempotency_key(DAY, "0123456789ab", "email") != deliver.idempotency_key("2026-11-12", "0123456789ab", "email")


# ------------------------------------------------------------------ a stamp email can never go to everyone
@pytest.mark.parametrize("broken", [
    {}, None, {"filters": [], "groups": [], "predicate": "and"},
    {"filters": [{"field": "subscriber.metadata.note_edition", "operator": "equals", "value": ""}], "groups": [], "predicate": "and"},
    {"filters": [{"field": "subscriber.metadata.note_edition", "operator": "not_equals", "value": "X"}], "groups": [], "predicate": "and"},
    {"filters": [{"field": "subscriber.metadata.note_edition", "operator": "equals", "value": "X"}], "groups": [], "predicate": "or"}])
def test_no_stamp_email_is_created_with_an_empty_or_wrong_filter(plan, monkeypatch, broken):
    """Even if the filter builder were broken, the last check before the call refuses the email."""
    def bad(day, key, secret):
        f = copy.deepcopy(broken)
        if isinstance(f, dict) and f.get("filters") and f["filters"][0]["value"] == "X":
            f["filters"][0]["value"] = f"{day}.{key}"
        return f
    monkeypatch.setattr(deliver, "stamp_filter", bad)
    fake = Fake(people(plan))
    res, _ = go(plan, fake)
    assert (res.code, res.status, res.editions) == (1, "failed", 0) and "create_email" not in fake.calls


def test_the_audience_check_accepts_only_the_editions_own_filter():
    key = "0123456789ab"
    good = {"status": "scheduled", "filters": deliver.stamp_filter(DAY, key, SECRET)}
    deliver._check_audience("stamp", good, DAY, key, SECRET)
    for payload in ({**good, "status": "draft"}, {"status": "scheduled"}, {**good, "filters": deliver.stamp_filter("2026-11-10", key, SECRET)},
                    {**good, "filters": deliver.stamp_filter(DAY, key, OTHER_SECRET)}):
        with pytest.raises(deliver.ProviderError):
            deliver._check_audience("stamp", payload, DAY, key, SECRET)
    with pytest.raises(deliver.ProviderError):
        deliver._check_audience("ids", good, DAY, key, SECRET)                 # an ids email carries no filter, and is a draft
    with pytest.raises(deliver.PlanInvalid):
        deliver.stamp_filter(DAY, "not-a-key", SECRET)


# ------------------------------------------------------------------ rate limits
def test_429_is_obeyed_three_tries_then_stop(plan):
    sleeps = []
    fake = Fake(people(plan), fail={"emails": [deliver.RateLimited(2), deliver.RateLimited(7), None]})
    res, _ = go(plan, fake, sleeps=sleeps)
    assert res.status == "sent" and sleeps == [2.0, 7.0] and fake.calls.count("emails") == 3
    sleeps = []
    fake = Fake(people(plan), fail={"emails": [deliver.RateLimited(1)] * 5})
    res, text = go(plan, fake, sleeps=sleeps)
    assert (res.code, res.status, res.editions) == (1, "failed", 0)
    assert fake.calls == ["emails"] * 3 and sleeps == [1.0, 1.0]       # three tries, two waits, then stop


def test_a_retry_after_is_capped_and_never_negative(plan):
    sleeps = []
    fake = Fake(people(plan), fail={"subscribers": [deliver.RateLimited(99999), deliver.RateLimited(-5), None]})
    assert go(plan, fake, sleeps=sleeps)[0].status == "sent" and sleeps == [float(deliver.MAX_WAIT), 0.0]


# ------------------------------------------------------------------ no personal data out
def _secrets(rows) -> list[str]:
    out = [SECRET_BODY, "192.0.2.10", "made-up fixture person"]
    for s in rows:
        out += [s["id"], s["email_address"], s["email_address"].split("@")[0]]
    return out


@pytest.mark.parametrize("mode", ["stamp", "ids"])
@pytest.mark.parametrize("fail", [
    None, {"emails": deliver.ProviderError(SECRET_BODY)}, {"subscribers": deliver.ProviderError(SECRET_BODY)},
    {"set_metadata": deliver.ProviderError(SECRET_BODY)}, {"create_email": deliver.ProviderError(SECRET_BODY)},
    {"send_draft": deliver.ProviderError(SECRET_BODY)}, {"create_email": [None, ValueError(SECRET_BODY)]},
    {"subscribers": KeyError("person1@example.com")}, {"emails": [deliver.RateLimited(1)] * 3},
    "over-limit", "claimed", "missed", "dry-run"])
def test_no_address_id_or_response_body_reaches_the_output(plan, capsys, mode, fail):
    """Across success and each failure path: stdout, stderr and every raised exception's text."""
    rows = people(plan)
    kw = {"s": settings(mode=mode)}
    emails = []
    if fail == "over-limit":
        kw["s"] = settings(mode=mode, max_recipients=1)
    elif fail == "claimed":
        emails = [{"id": "em-9-secret", "status": "sent", "metadata": {"note_date": DAY, "note_sha256": "1" * 64, "who": SECRET_BODY}}]
    elif fail == "missed":
        kw["now"] = datetime(2026, 11, 11, 11, 0, tzinfo=TZ)
    elif fail == "dry-run":
        kw["live"] = False
    fake = Fake(rows, emails=emails, fail=fail if isinstance(fail, dict) else None)
    raised = ""
    try:
        lines = []
        res = deliver.run(plan, kw["s"], provider=fake, live=kw.get("live", True), now=kw.get("now", AT_5),
                          sleep=lambda _s: None, out=lines.append, stamp_secret=SECRET)
        res2 = deliver.run(plan, kw["s"], provider=fake, live=kw.get("live", True), now=kw.get("now", AT_5),
                           sleep=lambda _s: None, stamp_secret=SECRET)                        # and once more, printing for real
    except Exception as exc:  # noqa: BLE001
        raised = f"{exc!r} {exc}"
        res = res2 = None
    cap = capsys.readouterr()
    text = "\n".join(lines) + cap.out + cap.err + raised + repr(res) + repr(res2)
    assert raised == ""                                                 # run() never lets an exception out
    for secret in _secrets(rows) + ["em-9-secret"]:
        assert secret not in text, secret
    assert "@" not in text and "sub-" not in text
    if fail is None:
        assert lines == [f"morning note {DAY}: sent; emails created 3; recipients in total 4"]
    # totals only: no per-edition count and no signature (a signature with one recipient could point at a person)
    if kw.get("live", True):
        assert len(lines) == 1 and not any(sig in text for sig in plan["signatures"])
        assert not any(k in text for k in {e["key"] for e in plan["editions"]})


# ------------------------------------------------------------------ the job that holds the key installs nothing
def test_deliver_imports_with_sitegen_yaml_and_jinja2_blocked():
    import yaml
    shipped = yaml.safe_load((ROOT / "config" / "site.yml").read_text(encoding="utf-8"))["morning_note"]["sender"]
    want = (shipped["enabled"], shipped["mode"], shipped["canary_only"])     # what PyYAML reads from the same file
    # ci/tests-assume-py313: on Python 3.12 `import pathlib` itself loads urllib.parse (3.13 does not), so the network
    # modules count only when loaded after it; urllib.request and urllib.error are checked by exact name.
    code = (
        "import sys\n"
        "class Block:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('sitegen', 'yaml', 'jinja2', 'jsonschema', 'collector', 'requests'):\n"
        "            raise ImportError('blocked: ' + name)\n"
        "sys.meta_path.insert(0, Block())\n"
        "import pathlib\n"
        "before = set(sys.modules)\n"
        "import sender.deliver, sender.settings, sender.common\n"
        "from sender.__main__ import main\n"
        "s = sender.settings.load('config/site.yml')\n"
        f"assert (s.enabled, s.mode, s.canary_only) == {want!r}, (s.enabled, s.mode, s.canary_only)\n"
        "new = set(sys.modules) - before\n"
        "bad = sorted(m for m in sys.modules if m.split('.')[0] in ('sitegen', 'yaml', 'jinja2'))\n"
        "bad += sorted(m for m in new if m.split('.')[0] in ('socket', 'ssl', 'http', 'urllib'))\n"
        "bad += [m for m in ('urllib.request', 'urllib.error') if m in sys.modules]\n"
        "assert not bad, bad\n"
        "print('ok')\n")
    done = subprocess.run([sys.executable, "-S", "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr


def test_the_deliver_stage_opens_no_connection(plan, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the deliver stage tried to open a connection")
    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, refuse)
    assert go(plan, Fake(people(plan)))[0].status == "sent"
    with contextlib.redirect_stdout(io.StringIO()):
        assert deliver.run(plan, settings(), live=False).status == "dry-run"


def test_the_base_provider_does_nothing():
    p = deliver.Provider()
    for call in (lambda: p.emails("2026-11-10"), p.subscribers, lambda: p.set_metadata("a", {}, "k"), lambda: p.create_email({}, "k"),
                 lambda: p.send_draft("a", [], "k"), lambda: p.unschedule("a", "k"), lambda: p.subscriber("a")):
        with pytest.raises(NotImplementedError):
            call()


def test_fixture_subscribers_are_all_at_example_com():
    src = Path(__file__).read_text(encoding="utf-8")
    import re
    assert set(re.findall(r"[A-Za-z0-9._+-]+@([A-Za-z0-9-]+\.[a-z]{2,})", src)) == {"example.com"}
    # no test here reaches a provider whatever the shipped switches say: every live run gets a Fake or None
    assert not re.search(r"(?m)^\s*(?:from sender import .*\bbuttondown\b|import sender\.buttondown)", src)


# ------------------------------------------------------------------ plan-untrusted/body-unchecked
# note/sunrise: render's own tags (common.TAG, LINKS), with the made-up site's links
TAG, INK = common.TAG, common.LINKS["ink"]
P = TAG["line"]
GOOD_BODY = "\n".join([
    TAG["page"], TAG["sheet"], TAG["h1"] + "Daylight</h1>", P + "November 11, 2026</p>", TAG["card"],
    TAG["h3"] + '<a href="https://records.example.com/items/2026.html#i-x' + INK + "A</a></h3>",
    P + "<strong>T</strong></p>",
    TAG["source"] + '<a href="https://www.cmcrpc.com/a.pdf?x=1&amp;y=%7B2%7D' + INK + "Source</a></p>", "</div>",
    TAG["foot"], TAG["foot_first"] + "&#123;why&#125;</p>", "</div>", "</div>", "</div>"]) + "\n"


def _new(line: str) -> str:
    """An old-form test line in render's new forms (note/sunrise): the same text and href in render's exact tags."""
    return re.sub(r'<a href="([^"]*)">', lambda m: f'<a href="{m.group(1)}{INK}', line.replace("<p>", P))


@pytest.mark.parametrize("body", [
    "<script>alert(1)</script>", '<img src="https://records.example.com/x.png">', '<p class="x">x</p>',
    '<a href="https://evil.example/">x</a>', '<a href="http://records.example.com/x">x</a>',
    '<a href="https://user' + '@records.example.com/x">x</a>', '<a href="https://records.example.com:8443/x">x</a>',
    '<a href="javascript:alert(1)">x</a>', "<a>x</a>", '<a href="https://records.example.com/" title="t">x</a>',
    "<p>{{ subscriber.email }}</p>", "<p>{% if x %}</p>", "<p>a}b</p>", "<!-- note -->", "<!DOCTYPE html>",
    "<?php x ?>", '<a href="https://RECORDS.example.com.evil.example/">x</a>', "<style>p{}</style>", "<br/>x<iframe>"])
def test_a_body_that_render_could_not_have_written_sends_nothing(plan, body):
    """The plan crosses from the job that parses untrusted PDFs: deliver accepts only the tags render writes, no
    attribute but an https href on a link host, and no literal brace (render writes braces as references)."""
    s = settings()
    bad = copy.deepcopy(plan)
    bad["editions"][0]["body"] = body
    with pytest.raises(deliver.PlanInvalid, match="body"):
        deliver.check_plan(bad, s.link_hosts)
    fake = Fake(people(plan))
    res, text = go(bad, fake, s=s)
    assert (res.code, res.status) == (2, "bad-plan") and fake.calls == [] and "body" in text


def _with(line: str) -> str:
    """GOOD_BODY with one more line before its last."""
    head, last = GOOD_BODY[:-1].rsplit("\n", 1)
    return f"{head}\n{line}\n{last}\n"


def _withn(line: str) -> str:
    return _with(_new(line))


def test_the_harness_lines_pass_when_their_text_is_fine():
    """So each refusal below is the text's or the tag's, not the harness's (note/sunrise moved every form)."""
    s = settings()
    assert deliver.body_ok(GOOD_BODY, s.link_hosts)
    assert deliver.body_ok(_withn("<p>fine words, and more</p>"), s.link_hosts)
    assert deliver.body_ok(_withn('<p><a href="https://records.example.com/x">x</a></p>'), s.link_hosts)


# M3 (security delta at a168d24): text the old tag-only check let through, then everything it already blocked
TEXT_BYPASSES = [
    _withn("<p>[Confirm](https://evil.example/x)</p>"), _withn("<p>![x](https://evil.example/t.gif)</p>"),
    _withn("<p>[x]: https&#58;//evil.example</p>"), _withn("<p>[x]: https://evil.example</p>"),
    _withn("<p>Sign in at https://evil.example/login</p>"), _withn("<p>Sign in at evil.example/login</p>"),
    _withn("<p>See WWW.evil now</p>"), _withn("<p>mail x&#64;evil.example</p>"), _withn("<p>evil\uff0eexample</p>"),
    _withn("<p>https:&#8203;//evil.example</p>"), _withn("<p>evil.&#x65;xample</p>"),
    _withn("<li>outside a list</li>"), "<ul>\n" + GOOD_BODY, GOOD_BODY + "<ul>\n",
    GOOD_BODY + '<a href="https://evil.example/"', GOOD_BODY + "<img src=https://evil.example/t.gif",
    GOOD_BODY[:-1], GOOD_BODY + "x\n", GOOD_BODY + "\n", GOOD_BODY.replace(TAG["h1"] + "Daylight</h1>\n", ""),
    _withn("<p>a</p><p>b</p>"), _withn("<p>a\x00b</p>"), _withn("<p>a\tb</p>"), _withn("<p>a\u202eb</p>"),
    _withn("<p>&#8238;b</p>"), _withn("<p>&amp;</p>"), _withn("<p>&lt;script&gt;</p>"),
]
REGRESSIONS = [
    _withn('<p><a href="https://user' + '@records.example.com/x">x</a></p>'),
    _withn('<p><a href="javascript&#58;alert(1)">x</a></p>'), _withn('<p><a href="HTTPS://records.example.com/">x</a></p>'),
    _withn('<p><a href="//records.example.com/">x</a></p>'),
    _withn('<p><a href="https://records.example.com.evil.example/">x</a></p>'),
    _withn('<p><a href="https://records.example.com/\tx">x</a></p>'),
    _withn('<p><a href="https://records.example.com/" href="https://evil.example/">x</a></p>'),
    _withn('<p><a href="https://records.example.com/x&#38;y">x</a></p>'),
    _withn('<p><img src="https://records.example.com/x.png"></p>'), _withn("<style>p{}</style>"),
    _withn("<!-- x -->"), _withn("<![CDATA[x]]>"), _withn("<p>x</ p onclick=y>"), _withn("<p>{% if x %}</p>"),
    _withn("    <script>alert(1)</script>"), _withn("<p>    indented</p>"), _withn("<br/>"), _withn("<P>x</P>"),
]


@pytest.mark.parametrize("body", TEXT_BYPASSES + REGRESSIONS)
def test_a_body_is_held_to_the_exact_lines_render_writes(plan, body):
    """plan-untrusted/body-unchecked: each line one of render's own forms, the text between tags free of every
    markup character, address and domain render breaks, and the body ending in a complete line."""
    s = settings()
    assert not deliver.body_ok(body, s.link_hosts)
    bad = copy.deepcopy(plan)
    bad["editions"][0]["body"] = body
    with pytest.raises(deliver.PlanInvalid, match="body"):
        deliver.check_plan(bad, s.link_hosts)


IMG = common.CREDIT_IMAGE
OTHER_IMAGES = [
    common.CREDIT_LINE.replace(IMG, IMG.replace("https://", "http://")),
    common.CREDIT_LINE.replace(IMG, IMG.replace("daylight.gnoshcodes.com", "records.example.com")),
    common.CREDIT_LINE.replace(IMG, IMG.replace("hook-light.png", "hook-dark.png")),
    common.CREDIT_LINE.replace(IMG, IMG.replace(".png", ".svg")), common.CREDIT_LINE.replace(IMG, IMG + "?u=1"),
    common.CREDIT_LINE.replace(IMG, "https://evil.example/t.gif"), common.CREDIT_LINE.replace('width="160"', 'width="1"'),
    common.CREDIT_LINE.replace('alt="gnoshcodes"', 'alt=""'), common.CREDIT_LINE.replace('alt="gnoshcodes"', ""),
    common.CREDIT_LINE.replace("<img ", '<img onerror="x" '), common.CREDIT_LINE.replace("</p>", " </p>"),
    common.CREDIT_LINE.replace("A gnoshcodes project.", "Click here."),
    f'<p>x <img src="{IMG}" alt="gnoshcodes" width="160" height="32"></p>', f'<li><img src="{IMG}"></li>',
    f'<p><img src="{IMG}"></p>', f'<img src="{IMG}" alt="gnoshcodes" width="160" height="32">',
]


def test_the_footer_credit_is_the_one_image_a_body_may_carry(plan):
    """note/credit-logo: the credit line exactly as render writes it passes, in the deliver check and the plan check
    alike (plan.py runs the same body_ok)."""
    s = settings()
    assert common.CREDIT_LINE.count("<img ") == 1 and IMG.startswith("https://") and IMG.endswith(".png")
    assert deliver.body_ok(_with(common.CREDIT_LINE), s.link_hosts)
    assert deliver.body_ok(GOOD_BODY[:-1] + common.CREDIT_LINE + "\n", s.link_hosts) is False   # not on one line
    good = copy.deepcopy(plan)
    good["editions"][0]["body"] = _with(common.CREDIT_LINE)
    deliver.check_plan(good, s.link_hosts, s.link_urls)
    assert all(ed["body"].endswith(common.CREDIT_LINE + "\n</div>\n</div>\n</div>\n") for ed in plan["editions"])


@pytest.mark.parametrize("line", OTHER_IMAGES)
def test_any_other_image_is_refused_in_plan_and_deliver(plan, line):
    s = settings()
    assert not deliver.body_ok(_with(line), s.link_hosts, s.link_urls)
    bad = copy.deepcopy(plan)
    bad["editions"][0]["body"] = _with(line)
    with pytest.raises(deliver.PlanInvalid, match="body"):
        deliver.check_plan(bad, s.link_hosts, s.link_urls)


@pytest.mark.parametrize("href, ok", [("https://tips.example.com/x", True), ("https://tips.example.com/other", False),
                                       ("https://tips.example.com/x?y=1", False), ("https://tips.example.com/x/", False),
                                       ("https://records.example.com/items/2026.html", True)])
def test_the_support_url_is_allowed_exactly_not_its_host(plan, href, ok):
    """Low (a): a page anyone could host on the support link's host is refused; the configured URL passes."""
    hosts = tuple(h for h in settings().link_hosts if h != "tips.example.com")
    urls = settings().link_urls + ("https://tips.example.com/x",)        # the fixture's own support link too
    body = _withn(f'<p>Please help. <a href="{href}">Tips</a></p>')
    assert deliver.body_ok(body, hosts, urls) is ok
    assert not deliver.body_ok(_withn('<p>Please help. <a href="https://tips.example.com/x">Tips</a></p>'), hosts)
    good = copy.deepcopy(plan)
    good["editions"][0]["body"] = body
    if ok:
        deliver.check_plan(good, hosts, urls)
    else:
        with pytest.raises(deliver.PlanInvalid, match="body"):
            deliver.check_plan(good, hosts, urls)


def test_the_run_allows_the_settings_support_url(plan):
    s = dataclasses.replace(settings(), link_hosts=tuple(h for h in settings().link_hosts if h != "tips.example.com"))
    good = copy.deepcopy(plan)
    good["editions"][0]["body"] = _withn('<p>Please help. <a href="https://tips.example.com/x">Tips</a></p>')
    res, _ = go(good, Fake(people(plan)), s=s)
    assert res.status == "bad-plan"
    res, _ = go(good, Fake(people(plan)), s=dataclasses.replace(s, link_urls=s.link_urls + ("https://tips.example.com/x",)))
    assert res.status != "bad-plan"


def test_the_bodies_render_writes_pass_the_check(plan):
    s = settings()
    deliver.check_plan(copy.deepcopy(plan), s.link_hosts, s.link_urls)
    good = copy.deepcopy(plan)
    good["editions"][0]["body"] = GOOD_BODY
    deliver.check_plan(good, s.link_hosts, s.link_urls)
    with pytest.raises(deliver.PlanInvalid, match="body"):
        deliver.check_plan(copy.deepcopy(plan), ("www.cmcrpc.com",), s.link_urls)     # the site host is not one
    with pytest.raises(deliver.PlanInvalid, match="body"):
        deliver.check_plan(copy.deepcopy(plan), s.link_hosts)               # nor is the support link's host


# ------------------------------------------------------------------ the note job's own staged launch, end to end
def test_the_note_jobs_staged_launch_runs_a_full_dry_run(msite, tmp_path):  # noqa: F811
    """main-protect coverage gap (security-n1b-3450b52): the note job's exact steps (stage from git objects, plan
    file check, dry run, deliver with MORNING_NOTE_SEND=true and the sender disabled) over a real plan for day D:
    the isolated `python -I -S -c` launch imports everything check_plan and describe need, reads the staged config
    and exits 0 with the dry-run line. A missing module or a wrong path in the launch fails here, not on the
    first morning."""
    import shutil

    from test_workflow_lock import NOTE_ROUTE_ENV, PY_ENV, _armed, _commit_all, _note_steps, _stage
    work = tmp_path / "work"
    (work / "sender").mkdir(parents=True)
    for f in (ROOT / "sender").glob("*.py"):
        shutil.copy(f, work / "sender" / f.name)
    (work / "config").mkdir()
    # the shipped file with the sender switched off (this test is the disabled path) and the fixture's hosts
    off = shipped_with(tmp_path, enabled=False, hosts=TEST_HOSTS)
    assert settings_mod.load(off).enabled is False
    (work / "config" / "site.yml").write_text(off.read_text(encoding="utf-8"), encoding="utf-8")
    _commit_all(work)
    runner = tmp_path / "runner"
    runner.mkdir()
    staged, lib_env = _stage(work, runner)
    assert staged.returncode == 0, staged.stdout + staged.stderr
    plan_mod.write(runner / "morning-send", plan_mod.build(msite, D, cfg_with()))
    github_env = tmp_path / "github-env"
    github_env.write_text("")
    env = {**PY_ENV, **lib_env, "RUNNER_TEMP": str(runner), "GITHUB_ENV": str(github_env),
           "BUTTONDOWN_API_KEY": "", "MORNING_NOTE_CANARY_IDS": ""}
    v = subprocess.run(["bash", "-c", _note_steps()["Validate the plan files"]["run"]], cwd=work, env=env,
                       capture_output=True, text=True, timeout=120)
    assert v.returncode == 0, v.stdout + v.stderr
    name, plan_path = github_env.read_text().strip().split("=", 1)
    assert name == "PLAN" and plan_path == str(runner / "morning-send" / D.isoformat() / "plan.json")
    # FX1: the Deliver step's day check (the arm job's day == today's site date == the plan's date D)
    armed = _armed(tmp_path, arm_day=D.isoformat(), at=f"{D.isoformat()} 05:30", path=PY_ENV["PATH"])
    for step, send in (("Check the plan (dry run, no secret)", ""), ("Deliver the morning note", "true")):
        r = subprocess.run(["bash", "-c", _note_steps()[step]["run"]], cwd=work, capture_output=True, text=True,
                           env={**env, **NOTE_ROUTE_ENV, **armed, "PLAN": plan_path, "MORNING_NOTE_SEND": send},
                           timeout=120)                    # the clock's run (ADR 0014)
        assert r.returncode == 0, (step, r.stdout, r.stderr)
        assert f"morning note {D.isoformat()}: dry run, no connection opened, nothing sent" in r.stdout, step
        assert "Traceback" not in r.stderr
        assert ("--live was passed but morning_note.sender.enabled is false" in r.stderr) == bool(send), step
    assert not list(Path(lib_env["NOTE_LIB"]).rglob("__pycache__"))            # nothing written beside the sources
