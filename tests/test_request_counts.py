"""tools/national/request_counts.py and tools/national/counting.py (tasks B-US13-1, B-US13-5 and B-US13-6;
architecture daylight-national 13.4, 13.5, 13.13 and 13.14 (I-counts, part B), ADR 0016; security reviews
docs/reviews/security-us13-request-counts-design.md #2, #3, #6, Q4, docs/reviews/security-us13-implementation.md
M1 fix a, L1, and docs/reviews/security-us13-b5-delta.md cap-decrement and 5000-hold).

No network: the Buttondown adapter gets the FakeHTTP opener of the adapter's own tests, and any socket use fails.
The key is a made-up string; no test reaches Buttondown."""
from __future__ import annotations

import ast
import json
import os
import random
import re
import socket
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from sender import buttondown as bd
from test_morning_sender_buttondown import FakeHTTP, Resp
from tools.national import counting
from tools.national import request_counts as rc

ROOT = Path(__file__).resolve().parents[1]
KEY = "bd_countskey_0123456789abcdef"
TZ = ZoneInfo("America/Chicago")
AT = datetime(2026, 12, 9, 15, 43, tzinfo=TZ)        # a Wednesday afternoon, outside the note window
TODAY = "2026-12-09"
P1, P2, P3, C1, S1 = "place-4164900", "place-4748000", "place-0644000", "county-47125", "sdu-4703030"
HOSTILE = ["req-place-4164900\n::error::pwned", "::error::x", "req-\n::warning::y", "req-place-41649000",
           "req-place-416490", "req-PLACE-4164900", "req-place-4164900 ", "req-../../x", "req-sdu-4703030%0a"]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a test tried to open a real connection")
    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, refuse)


def row(n, tags, type_="regular"):
    return {"id": f"sub_{n:04d}", "email_address": f"person{n}@example.com", "type": type_, "tags": tags,
            "metadata": {}, "creation_date": "2026-11-18T10:00:00Z"}


def people(spec):
    """[(count, tags), ...] -> rows: `count` regular subscribers each tagged `tags`."""
    out, n = [], 0
    for count, tags in spec:
        for _ in range(count):
            n += 1
            out.append(row(n, list(tags)))
    return out


def fake(rows=(), newsletters=403, emails=403, **kw):
    faults = kw.pop("faults", {})
    faults.setdefault(("GET", "/newsletters"), [Resp(newsletters, {"detail": "person1@example.com"})])
    faults.setdefault(("GET", "/emails"), [Resp(emails, {"detail": "person1@example.com"})])
    return FakeHTTP(rows, faults=faults, page_size=kw.pop("page_size", 50), **kw)


REVIEWED = (P1, P2, P3, C1, S1)


def requested_text(ids) -> str:
    """requested.yml in canonical form with one row per id (the values are never read by the counts job)."""
    lines = ["# Most requested", "schema: daylight-requested/1", "places:" if ids else "places: []"]
    for gid in ids:
        lines += [f"  - id: {gid}", "    name: Somewhere", "    state: TN", "    checked: 2026-12-01",
                  "    checked_url: https://www.census.gov/x"]
    return "\n".join(lines) + "\n"


def requested_file(tmp_path, ids=REVIEWED, text=None):
    p = tmp_path / "req" / "requested.yml"
    p.parent.mkdir(exist_ok=True)
    p.write_text(requested_text(ids) if text is None else text, encoding="utf-8", newline="")
    return p


def prev_file(tmp_path, counts, taken="2026-12-02", **extra):
    doc = {"schema": counting.SCHEMA, "taken": taken, "floor": counting.FLOOR, "counts": counts, **extra}
    p = tmp_path / "prev" / "requests.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


def run(http, capsys, tmp_path, previous=None, env=None, now=AT, extra=(), reviewed=REVIEWED):
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    argv = ["--out", str(out), *(["--previous", str(previous)] if previous else ["--no-previous"]),
            "--requested", str(requested_file(tmp_path, reviewed)), *extra]
    sleeps = []
    code = rc.main(argv, env={rc.KEY_ENV: KEY} if env is None else env, opener=http, now=now, sleep=sleeps.append)
    cap = capsys.readouterr()
    written = out / "requests.json"
    return code, cap.out, cap.err, (json.loads(written.read_text()) if written.exists() else None)


# ------------------------------------------------------------------------------------------------ only GETs
def test_a_run_makes_only_gets_newsletters_and_emails_first_then_the_subscribers(capsys, tmp_path):
    http = fake(people([(5, [f"req-{P1}"])]))
    code, out, err, doc = run(http, capsys, tmp_path)
    assert code == 0, err
    assert {m for m, *_ in http.requests} == {"GET"}
    assert [urlpath(u) for _m, u, *_ in http.requests[:2]] == ["/v1/newsletters", "/v1/emails"]
    assert all(urlpath(u).startswith("/v1/subscribers") for _m, u, *_ in http.requests[2:])
    assert all(h["authorization"] == f"Token {KEY}" for _m, _u, h, *_ in http.requests)
    assert doc == {"schema": "daylight-requests/1", "taken": TODAY, "floor": 5, "counts": {P1: 5}}


def urlpath(u):
    return re.sub(r"\?.*$", "", u.replace(bd.API_BASE, "/v1"))


def test_the_client_is_read_only_so_a_patch_or_post_is_refused_before_any_request(monkeypatch, capsys, tmp_path):
    made = []
    real = rc.Buttondown

    def spy(*a, **k):
        c = real(*a, **k)
        made.append((c, k))
        return c
    monkeypatch.setattr(rc, "Buttondown", spy)
    http = fake(people([(5, [f"req-{P1}"])]))
    assert run(http, capsys, tmp_path)[0] == 0
    (c, kw), = made
    assert c.read_only is True and kw["min_interval"] == rc.MIN_INTERVAL == 0.5
    before = len(http.requests)
    for call in (lambda: c.set_metadata("sub_0001", {"note_edition": "x"}, "k"),
                 lambda: c.create_email({"subject": "s", "body": "b", "status": "draft"}, "k"),
                 lambda: c.unschedule("em1", "k"), lambda: c.send_draft("em1", ["sub_0001"], "k")):
        with pytest.raises(bd.ProviderError):
            call()
    assert len(http.requests) == before


def test_the_counts_job_paces_at_two_requests_a_second(monkeypatch, capsys, tmp_path):
    sleeps, clock = [], [0.0]
    http = fake(people([(3, [f"req-{P1}"])]), page_size=2)
    real = rc.Buttondown
    monkeypatch.setattr(rc, "Buttondown", lambda *a, **k: real(*a, **{**k, "monotonic": lambda: clock[0]}))
    code = rc.main(["--out", str(tmp_path), "--no-previous", "--requested", str(requested_file(tmp_path))],
                   env={rc.KEY_ENV: KEY}, opener=http, now=AT, sleep=sleeps.append)
    capsys.readouterr()
    assert code == 0
    assert len(http.requests) == 7 and sleeps == [pytest.approx(0.5)] * 6


# ------------------------------------------------------------------------------------------------ key scope
@pytest.mark.parametrize("status", [200, 201, 204, 302, 404])
def test_a_key_not_refused_at_newsletters_is_too_broad_and_no_subscriber_is_read(capsys, tmp_path, status):
    http = fake(people([(9, [f"req-{P1}"])]), newsletters=status)
    code, out, err, doc = run(http, capsys, tmp_path)
    assert code == 2 and doc is None and out == ""
    assert err.startswith("error: key too broad")
    assert [urlpath(u) for _m, u, *_ in http.requests] == ["/v1/newsletters"]


@pytest.mark.parametrize("status", [200, 201, 204, 302, 404])
def test_key_scope_unenforced_emails_not_refused_is_too_broad_newsletters_403_alone_is_not_enough(capsys, tmp_path,
                                                                                                  status):
    """us13-counts/key-scope-unenforced (security L1): /newsletters 403 alone is not enough; /emails must be refused
    too, else exit 2 "key too broad" with no subscriber read."""
    http = fake(people([(9, [f"req-{P1}"])]), emails=status)
    code, out, err, doc = run(http, capsys, tmp_path)
    assert (code, doc, out) == (2, None, "")
    assert err == "error: key too broad: GET /emails was not refused (want Subscribers: Read only)\n"
    assert [urlpath(u) for _m, u, *_ in http.requests] == ["/v1/newsletters", "/v1/emails"]


@pytest.mark.parametrize("status", [500, 502, 503, 599])
def test_key_scope_unenforced_a_5xx_at_emails_exits_5_and_reads_no_subscriber(capsys, tmp_path, status):
    http = fake(people([(9, [f"req-{P1}"])]), emails=status)
    code, out, err, doc = run(http, capsys, tmp_path)
    assert (code, doc, out) == (5, None, "") and err == "error: Buttondown error (GET /emails: HTTP 5xx)\n"
    assert [urlpath(u) for _m, u, *_ in http.requests] == ["/v1/newsletters", "/v1/emails"]


def test_key_scope_unenforced_a_401_at_emails_exits_2_refused_and_reads_no_subscriber(capsys, tmp_path):
    http = fake(people([(9, [f"req-{P1}"])]), emails=401)
    code, out, err, doc = run(http, capsys, tmp_path)
    assert (code, doc, out) == (2, None, "") and err == "error: Buttondown refused the key\n"
    assert [urlpath(u) for _m, u, *_ in http.requests] == ["/v1/newsletters", "/v1/emails"]


def test_key_scope_unenforced_a_failed_connection_at_emails_exits_5_with_fixed_text(capsys, tmp_path):
    http = fake(people([(9, [f"req-{P1}"])]), faults={("GET", "/emails"): [OSError("reset person1@example.com")]})
    code, out, err, doc = run(http, capsys, tmp_path)
    assert (code, doc, out) == (5, None, "") and err == "error: Buttondown error (GET /emails)\n"
    assert not any(urlpath(u).startswith("/v1/subscribers") for _m, u, *_ in http.requests)


@pytest.mark.parametrize("status", [500, 502, 503, 599])
def test_a_5xx_at_newsletters_is_a_buttondown_error_not_a_broad_key(capsys, tmp_path, status):
    """us13-counts/key-scope-unenforced: an outage exits 5, so it never sends Brian to rotate a good key."""
    http = fake(people([(9, [f"req-{P1}"])]), newsletters=status)
    code, out, err, doc = run(http, capsys, tmp_path)
    assert (code, doc, out) == (5, None, "") and err == "error: Buttondown error (GET /newsletters: HTTP 5xx)\n"
    assert [urlpath(u) for _m, u, *_ in http.requests] == ["/v1/newsletters"]


def test_a_refused_key_at_newsletters_exits_2_refused(capsys, tmp_path):
    http = fake(people([(9, [f"req-{P1}"])]), newsletters=401)
    code, out, err, doc = run(http, capsys, tmp_path)
    assert (code, doc, out) == (2, None, "") and err == "error: Buttondown refused the key\n"
    assert len(http.requests) == 1


@pytest.mark.parametrize("env", [{}, {rc.KEY_ENV: ""}, {rc.KEY_ENV: "short"}, {rc.KEY_ENV: "has space in it 0123456"}])
def test_a_missing_or_unusable_key_exits_2_before_any_request(capsys, tmp_path, env):
    http = fake()
    code, out, err, doc = run(http, capsys, tmp_path, env=env)
    assert (code, doc, out, http.requests) == (2, None, "", [])
    assert "short" not in err and "space" not in err


# ------------------------------------------------------------------------------------------------ counting
def test_one_count_per_subscriber_per_id_regular_only():
    rows = [row(1, [f"req-{P1}", f"req-{P1}", f"req-{C1}", "note-budget"]),
            row(2, [f"req-{P1}"]),
            row(3, [f"req-{P1}"], "unactivated"),
            row(4, [f"req-{P1}"], "unsubscribed"),
            row(5, [f"req-{P1}"], "premium"),
            row(6, ["req-bogus", "req-"]),
            {"id": "x", "type": "regular"},                 # no tags
            "junk"]
    t = counting.tally(rows)
    assert t.counts == Counter({P1: 2, C1: 1}) and t.ignored == 2 and t.subscribers == 4


def test_an_id_counts_only_with_its_layers_exact_geoid_length():
    t = counting.tally([row(1, [f"req-{x}" for x in (P1, C1, S1, "place-41649", "county-471250", "cousub-4712500000",
                                                      "sds-4700001", "sde-470000", "town-4164900")])])
    assert set(t.counts) == {P1, C1, S1, "cousub-4712500000", "sds-4700001"} and t.ignored == 4


def test_the_id_rule_is_the_builders():
    from sitegen import national_guards as ng
    assert counting.GEOID_DIGITS == ng.GEOID_DIGITS and counting.ID_RE.pattern == ng.ID_RE.pattern
    for gid in (P1, C1, S1, "place-41649", "place-416490000", "sdu-470303", "x", "", None, 7, "place-4164900\n"):
        assert (counting.id_layer(gid) is None) == (ng.id_layer(gid) is None), gid


@pytest.mark.parametrize("n, counted", [(20, True), (21, False)])
def test_tag_stuffing_more_than_20_valid_ids_counts_for_none(n, counted):
    ids = [f"place-{4100000 + i:07d}" for i in range(n)]
    t = counting.tally([row(1, [f"req-{i}" for i in ids] + ["req-junk"]), row(2, [f"req-{P1}"])])
    if counted:
        assert set(t.counts) == set(ids) | {P1} and t.ignored == 1 and t.capped == 0
    else:
        assert t.counts == Counter({P1: 1}) and t.ignored == 1 + n and t.capped == 1



# ------------------------------------------------------------------------------------------------ floor
def test_an_id_under_5_never_appears_in_the_file_or_the_log(capsys, tmp_path):
    rows = people([(7, [f"req-{P1}"]), (4, [f"req-{P2}"]), (5, [f"req-{C1}"]), (1, [f"req-{S1}"])])
    code, out, err, doc = run(fake(rows), capsys, tmp_path)
    assert code == 0, err
    assert doc["counts"] == {P1: 7, C1: 5}
    text = out + err + json.dumps(doc)
    assert P2 not in text and S1 not in text
    assert out.splitlines() == [f"request counts: 2 governments at 5 or more; taken {TODAY}",
                                f"new {C1} 5", f"new {P1} 7"]


def test_floor_is_5_and_the_file_never_holds_a_count_under_it():
    assert counting.FLOOR == 5
    assert counting.at_floor(Counter({P1: 5, P2: 4, C1: 0})) == {P1: 5}
    with pytest.raises(ValueError):
        counting.dump_requests(TODAY, {P1: 4}, reviewed=REVIEWED)
    with pytest.raises(ValueError):
        counting.dump_requests(TODAY, {"place-1": 9}, reviewed=REVIEWED + ("place-1",))


# ------------------------------------------------------------------------------------------------ guards
@pytest.mark.parametrize("prev, rows", [
    ({P1: 9, C1: 9}, []),                                                       # emptied
    ({P1: 9, C1: 9}, people([(4, [f"req-{P1}"])])),                             # under the floor: emptied
    ({P1: 10, C1: 10}, people([(9, [f"req-{P1}"])])),                           # 9 < 20 / 2
])
def test_an_empty_or_halved_set_is_held_with_nothing_written(capsys, tmp_path, prev, rows):
    code, out, err, doc = run(fake(rows), capsys, tmp_path, previous=prev_file(tmp_path, prev))
    assert (code, doc, out) == (3, None, "")
    assert err.startswith("held: drop") and "counts_accept_drop" in err


def test_exactly_half_is_not_held(capsys, tmp_path):
    code, _out, err, doc = run(fake(people([(10, [f"req-{P1}"])])), capsys, tmp_path,
                               previous=prev_file(tmp_path, {P1: 10, C1: 10}))
    assert code == 0, err
    assert doc["counts"] == {P1: 10}


def test_counts_accept_drop_writes_the_drop(capsys, tmp_path):
    code, out, err, doc = run(fake([]), capsys, tmp_path, previous=prev_file(tmp_path, {P1: 9}),
                              env={rc.KEY_ENV: KEY, rc.ACCEPT_ENV: "true"})
    assert code == 0, err
    assert doc["counts"] == {}
    assert "drop accepted" in out


@pytest.mark.parametrize("value, code", [("false", 3), ("", 3), ("True", 1), ("yes", 1), ("1", 1)])
def test_counts_accept_drop_must_be_exactly_true_or_false(capsys, tmp_path, value, code):
    http = fake([])
    c, out, err, doc = run(http, capsys, tmp_path, previous=prev_file(tmp_path, {P1: 9}),
                           env={rc.KEY_ENV: KEY, rc.ACCEPT_ENV: value})
    assert (c, doc) == (code, None)
    if code == 1:
        assert http.requests == [] and value not in err.replace("error: ", "").split()


def test_no_previous_with_an_empty_set_writes_an_empty_file(capsys, tmp_path):
    """--no-previous (the first count, N holds no file): nothing to compare with, so an empty set is written."""
    code, out, err, doc = run(fake([]), capsys, tmp_path)
    assert code == 0, err
    assert doc == {"schema": counting.SCHEMA, "taken": TODAY, "floor": 5, "counts": {}}


def test_previous_with_an_empty_set_is_held(capsys, tmp_path):
    code, out, err, doc = run(fake([]), capsys, tmp_path, previous=prev_file(tmp_path, {P1: 9}))
    assert (code, doc, out) == (3, None, "") and err.startswith("held: drop")


@pytest.mark.parametrize("args", [[], ["--previous", "{prev}", "--no-previous"], ["--no-previous", "--no-previous=1"],
                                  ["--previous"]], ids=["neither", "both", "no-previous-with-value", "previous-no-file"])
def test_exactly_one_of_previous_or_no_previous_else_exit_1_before_any_request(capsys, tmp_path, args):
    """us13-counts/zero-out-guard: leaving --previous out can never turn the drop guard off by itself."""
    prev = prev_file(tmp_path, {P1: 9})
    out = tmp_path / "out"
    out.mkdir()
    http = fake([])
    argv = ["--out", str(out), "--requested", str(requested_file(tmp_path))] + [a.format(prev=prev) for a in args]
    c = rc.main(argv, env={rc.KEY_ENV: KEY}, opener=http, now=AT, sleep=lambda s: None)
    cap = capsys.readouterr()
    assert (c, cap.out, cap.err) == (1, "", "error: bad arguments (see --help)\n")
    assert http.requests == [] and os.listdir(out) == []


def test_new_and_jump_lines(capsys, tmp_path):
    rows = people([(10, [f"req-{P1}"]), (14, [f"req-{C1}"]), (9, [f"req-{S1}"]), (6, [f"req-{P3}"])])
    prev = prev_file(tmp_path, {P1: 5, C1: 8, S1: 9, P3: 7})
    code, out, err, doc = run(fake(rows), capsys, tmp_path, previous=prev)
    assert code == 0, err
    # P1 rose 5 = max(5, 5): a jump; C1 rose 6 < max(5, 8): none; S1 same; P3 fell
    assert out.splitlines() == [f"request counts: 4 governments at 5 or more; taken {TODAY}",
                                f"jump {P1} 5 -> 10"]


def test_the_note_window_is_checked_again_before_each_read_by_id(capsys, tmp_path):
    """us13-counts/note-window: a run that starts at 23:59 and reaches 00:00 site time mid-read stops there with
    exit 4 and writes nothing; no read by id happens inside the window."""
    late, midnight = datetime(2026, 12, 9, 23, 59, 58, tzinfo=TZ), datetime(2026, 12, 10, 0, 0, 1, tzinfo=TZ)
    times = iter([late, late, late, late])          # the start and the first three reads by id
    http = fake(people([(6, [f"req-{P1}"])]))
    out = tmp_path / "out"
    out.mkdir()
    c = rc.main(["--out", str(out), "--no-previous", "--requested", str(requested_file(tmp_path))],
                env={rc.KEY_ENV: KEY}, opener=http, clock=lambda: next(times, midnight), sleep=lambda s: None)
    cap = capsys.readouterr()
    assert (c, cap.out) == (4, "") and cap.err.startswith("note window")
    assert os.listdir(out) == []
    assert sum(urlpath(u).startswith("/v1/subscribers/") for _m, u, *_ in http.requests) == 3


@pytest.mark.parametrize("hh, mm, code", [(0, 0, 4), (6, 50, 4), (9, 59, 4), (10, 0, 0), (23, 59, 0)])
def test_the_note_window_exits_4_before_anything(capsys, tmp_path, hh, mm, code):
    http = fake(people([(5, [f"req-{P1}"])]))
    when = datetime(2026, 12, 9, hh, mm, tzinfo=TZ).astimezone(timezone.utc)   # the guard reads site time
    c, out, err, doc = run(http, capsys, tmp_path, now=when)
    assert c == code
    if code == 4:
        assert doc is None and http.requests == [] and err.startswith("note window")


def test_note_window_and_zone_are_pinned_to_the_morning_note_config():
    cfg = yaml.safe_load((ROOT / "config" / "site.yml").read_text(encoding="utf-8"))
    assert rc.SITE_TZ == cfg["site_timezone"]
    assert rc.NOTE_WINDOW == ("00:00", cfg["morning_note"]["sender"]["latest_send"])
    assert cfg["morning_note"]["sender"]["send_at"] < rc.NOTE_WINDOW[1]


# ------------------------------------------------------------------------------------------------ previous file
def _bad_previous(tmp_path):
    good = {"schema": counting.SCHEMA, "taken": "2026-12-02", "floor": 5, "counts": {P1: 9}}
    docs = [
        {**good, "schema": "daylight-requests/2"}, {**good, "floor": 4}, {**good, "floor": True},
        {**good, "taken": "2026-13-01"}, {**good, "taken": "2026-12-2"}, {**good, "taken": "2026-12-10"},
        {**good, "counts": {P1: "9"}}, {**good, "counts": {P1: 9.0}}, {**good, "counts": {P1: True}},
        {**good, "counts": {"place-41": 9}}, {**good, "counts": {"x\n::error::y": 9}}, {**good, "counts": [P1]},
        {**good, "extra": 1}, {k: v for k, v in good.items() if k != "taken"}, [good], None,
        {**good, "counts": {f"place-{i:07d}": 5 for i in range(5001)}},
    ]
    raws = [json.dumps(d).encode() for d in docs]
    raws += [b"", b"{", b"\xff\xfe", b"[" * 100 + b"]" * 100,
             json.dumps({**good, "counts": {P1: 9}, "pad": "x" * 300_000}).encode()]
    return raws


def test_the_previous_file_is_validated_with_the_builders_rules_invalid_exits_3(capsys, tmp_path):
    for i, raw in enumerate(_bad_previous(tmp_path)):
        p = tmp_path / f"bad{i}.json"
        p.write_bytes(raw)
        http = fake(people([(9, [f"req-{P1}"])]))
        code, out, err, doc = run(http, capsys, tmp_path, previous=p)
        assert (code, doc, out, http.requests) == (3, None, "", []), raw[:80]
        assert err == "held: the previous requests.json is not valid\n"


def test_a_missing_or_linked_previous_file_exits_3(capsys, tmp_path):
    good = prev_file(tmp_path, {P1: 9})
    link = tmp_path / "link.json"
    link.symlink_to(good)
    for p in (tmp_path / "nope.json", link, tmp_path):
        code, out, err, doc = run(fake(), capsys, tmp_path, previous=p)
        assert (code, doc) == (3, None)


def test_a_previous_count_under_the_floor_is_dropped_as_the_builder_drops_it():
    raw = json.dumps({"schema": counting.SCHEMA, "taken": "2026-12-02", "floor": 5,
                      "counts": {P1: 9, P2: 4, C1: -1}}).encode()
    got = counting.parse_requests(raw)
    assert got == counting.RequestCounts(taken="2026-12-02", counts={P1: 9})
    assert counting.parse_requests(raw, today="2026-12-01") is None


# ------------------------------------------------------------------------------------------------ output safety
def test_hostile_tag_text_never_reaches_the_output(capsys, tmp_path):
    rows = people([(6, HOSTILE + [f"req-{P1}"])])
    code, out, err, doc = run(fake(rows), capsys, tmp_path)
    assert code == 0, err
    text = out + err + json.dumps(doc)
    for bad in ("::", "pwned", "\n::", "../", "%0a", "PLACE"):
        assert bad not in text
    assert out.splitlines()[0] == f"request counts: 1 governments at 5 or more; taken {TODAY}"
    assert "ignored" not in out + err             # us13-counts/membership-oracle: not in the public log


def test_only_validated_ids_and_counts_are_printed(capsys, tmp_path):
    rows = people([(5, [f"req-{P1}"]), (6, [f"req-{C1}"])])
    code, out, err, _doc = run(fake(rows), capsys, tmp_path)
    assert code == 0
    for line in out.splitlines()[1:]:
        assert re.fullmatch(r"(new [a-z]+-[0-9]{5,10} [0-9]+|jump [a-z]+-[0-9]{5,10} [0-9]+ -> [0-9]+)", line)


@pytest.mark.parametrize("fault, code, text", [
    (Resp(401, {"detail": "person1@example.com"}), 2, "error: Buttondown refused the key"),
    (Resp(403, {"detail": "person1@example.com"}), 2, "error: Buttondown refused the key"),
    (Resp(500, {"detail": "person1@example.com"}), 5, "error: Buttondown error (GET /subscribers: HTTP 5xx)"),
    (Resp(404, {"detail": "::error::x"}), 5, "error: Buttondown error (GET /subscribers: HTTP 4xx)"),
    (Resp(200, raw=b"<html>person1@example.com</html>", ctype="text/html"), 5,
     "error: Buttondown error (GET /subscribers)"),
    (OSError("reset person1@example.com\n::error::x " + KEY), 5, "error: Buttondown error (GET /subscribers)"),
])
def test_buttondown_errors_have_fixed_text(capsys, tmp_path, fault, code, text):
    http = fake(faults={("GET", "/subscribers"): [fault]})
    c, out, err, doc = run(http, capsys, tmp_path)
    assert (c, out, doc) == (code, "", None) and err == text + "\n"


def test_a_429_beyond_three_waits_exits_5(capsys, tmp_path):
    many = [Resp(429, {}, headers={"Retry-After": "1"}) for _ in range(5)]
    http = fake(people([(5, [f"req-{P1}"])]), faults={("GET", "/subscribers"): many})
    c, out, err, doc = run(http, capsys, tmp_path)
    assert (c, doc) == (5, None) and err == "error: Buttondown asked to slow down (rate limited)\n"


def test_more_than_max_subscribers_exits_5(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(bd, "MAX_SUBSCRIBERS", 3)
    c, out, err, doc = run(fake(people([(4, [f"req-{P1}"])])), capsys, tmp_path)
    assert (c, doc) == (5, None) and err == "error: Buttondown error (GET /subscribers)\n"


def test_an_unexpected_failure_is_one_fixed_line_with_no_traceback(capsys, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError(f"boom person1@example.com {KEY}\n::error::x")
    monkeypatch.setattr(counting, "count_reviewed", boom)
    c, out, err, doc = run(fake(people([(5, [f"req-{P1}"])])), capsys, tmp_path)
    assert (c, out, doc) == (1, "", None) and err == "error: request counts failed\n"


def test_bad_arguments_exit_1_not_2(capsys, tmp_path):
    assert rc.main(["--nope"], env={rc.KEY_ENV: KEY}, opener=fake(), now=AT, sleep=lambda s: None) == 1
    assert rc.main([], env={rc.KEY_ENV: KEY}, opener=fake(), now=AT, sleep=lambda s: None) == 1
    err = capsys.readouterr().err
    assert "--nope" not in err and "Traceback" not in err


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_help_exits_1_never_0_and_reads_nothing(capsys, tmp_path, flag):
    """us13-counts/exit-contract: exit 0 means requests.json was written; --help writes nothing."""
    http = fake()
    out = tmp_path / "out"
    out.mkdir()
    c = rc.main(["--out", str(out), "--no-previous", flag], env={rc.KEY_ENV: KEY}, opener=http, now=AT,
                sleep=lambda s: None)
    cap = capsys.readouterr()
    assert c == 1 and "--no-previous" in cap.out and cap.err == "help printed; nothing counted\n"
    assert http.requests == [] and os.listdir(out) == []


@pytest.mark.parametrize("fail_at", ["write", "fsync", "link", "unlink"])
def test_a_failed_write_leaves_no_file_behind(capsys, tmp_path, monkeypatch, fail_at):
    """us13-counts/exit-contract: the file is written to a temporary name and linked into place; any failure exits 1
    with neither the target nor the temporary file left in the --out folder."""
    real = {"fsync": os.fsync, "link": os.link, "unlink": os.unlink}

    def broken(*a, **k):
        raise OSError("disk full person1@example.com")
    if fail_at == "write":
        real_fdopen = os.fdopen

        class Half:
            def __init__(self, f):
                self.f = f

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()

            def write(self, b):
                self.f.write(b[:10])
                self.f.flush()
                raise OSError("disk full")

            def flush(self):
                pass

            def fileno(self):
                return self.f.fileno()
        monkeypatch.setattr(rc.os, "fdopen", lambda *a, **k: Half(real_fdopen(*a, **k)))
    elif fail_at == "unlink":
        calls = []

        def unlink_once(p):            # the temporary file's removal fails once; the clean-up then removes both
            calls.append(p)
            if len(calls) == 1:
                raise OSError("busy")
            real["unlink"](p)
        monkeypatch.setattr(rc.os, "unlink", unlink_once)
    else:
        monkeypatch.setattr(rc.os, fail_at, broken)
    code, out, err, doc = run(fake(people([(5, [f"req-{P1}"])])), capsys, tmp_path)
    assert (code, out, doc) == (1, "", None) and err == "error: could not create requests.json\n"
    assert os.listdir(tmp_path / "out") == []


def test_the_write_never_replaces_a_file_that_appears_meanwhile(capsys, tmp_path, monkeypatch):
    real_link = os.link

    def racing_link(src, dst):
        Path(dst).write_text("keep")
        return real_link(src, dst)
    monkeypatch.setattr(rc.os, "link", racing_link)
    out = tmp_path / "out"
    out.mkdir()
    code = rc.main(["--out", str(out), "--no-previous", "--requested", str(requested_file(tmp_path))],
                   env={rc.KEY_ENV: KEY}, opener=fake(people([(5, [f"req-{P1}"])])), now=AT, sleep=lambda s: None)
    assert (code, capsys.readouterr().err) == (1, "error: could not create requests.json\n")
    assert os.listdir(out) == ["requests.json"] and (out / "requests.json").read_text() == "keep"


def test_an_existing_output_file_is_never_overwritten(capsys, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "requests.json").write_text("keep")
    http = fake(people([(5, [f"req-{P1}"])]))
    c = rc.main(["--out", str(out), "--no-previous", "--requested", str(requested_file(tmp_path))],
                env={rc.KEY_ENV: KEY}, opener=http, now=AT, sleep=lambda s: None)
    assert capsys.readouterr().err == "error: requests.json is already in the --out folder\n"
    assert c == 1 and (out / "requests.json").read_text() == "keep" and http.requests == []


def test_no_output_holds_an_address_or_the_key(capsys, tmp_path):
    rows = people([(6, [f"req-{P1}"])]) + [row(99, [f"req-{C1}"], "unactivated")]
    code, out, err, doc = run(fake(rows), capsys, tmp_path)
    assert code == 0
    for s in ("@", KEY, "sub_00", "person"):
        assert s not in out + err + json.dumps(doc)
    assert sorted(os.listdir(tmp_path / "out")) == ["requests.json"]


def test_the_written_file_is_exactly_the_contract():
    raw = counting.dump_requests(TODAY, {C1: 5, P1: 7}, reviewed=REVIEWED)
    assert json.loads(raw) == {"schema": "daylight-requests/1", "taken": TODAY, "floor": 5, "counts": {C1: 5, P1: 7}}
    assert counting.parse_requests(raw, today=TODAY) == counting.RequestCounts(TODAY, {C1: 5, P1: 7})
    many = {f"place-{i:07d}": 999_999 for i in range(5000)}
    assert len(counting.dump_requests(TODAY, many, reviewed=many)) < counting.MAX_FILE


# ------------------------------------------------------------------------------------------------ stdlib only
def test_imports_under_isolated_python_with_no_site_packages(tmp_path):
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import tools.national.request_counts; "
            "bad = sorted(m for m in sys.modules if m.split('.')[0] in ('yaml', 'jinja2', 'sitegen', 'requests')); "
            "print(bad)")
    got = subprocess.run([sys.executable, "-I", "-S", "-X", f"pycache_prefix={tmp_path}", "-c", code, str(ROOT)],
                         capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr
    assert got.stdout.strip() == "[]"


def test_counting_and_request_counts_import_no_third_party_module():
    for name in ("counting.py", "request_counts.py"):
        tree = ast.parse((ROOT / "tools" / "national" / name).read_text(encoding="utf-8"))
        mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert mods <= {"__future__", "argparse", "dataclasses", "datetime", "json", "os", "re", "stat", "sys",
                        "collections", "pathlib", "zoneinfo", "collector.safe_json", "sender.buttondown",
                        "sender.deliver", "tools.national", "tools.national.counting", "time"}, mods


# ------------------------------------------------------------------------------------------------ I-counts (B-US13-5)
A, B, C, D = P1, P2, C1, S1          # A and C have a requested.yml row, B and D do not


def _spy_writes(monkeypatch):
    """Every byte request_counts writes through os.fdopen (the temporary file's content)."""
    seen = []
    real = os.fdopen

    class Spy:
        def __init__(self, f):
            self.f = f

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

        def write(self, b):
            seen.append(bytes(b))
            return self.f.write(b)

        def __getattr__(self, name):
            return getattr(self.f, name)

    def spy(fd, mode="r", *a, **k):
        f = real(fd, mode, *a, **k)
        return Spy(f) if "w" in mode else f
    monkeypatch.setattr(rc.os, "fdopen", spy)
    return seen


def test_membership_oracle_only_reviewed_ids_reach_the_file_the_log_and_the_temporary_file(capsys, tmp_path,
                                                                                         monkeypatch):
    """us13-counts/membership-oracle (security M1 fix a): A (row, 6), B (no row, 9), C (row, 3): the file and stdout
    hold only A; the summary says 1; no line names B; B is in no output, exception or temporary file."""
    seen = _spy_writes(monkeypatch)
    rows = people([(6, [f"req-{A}"]), (9, [f"req-{B}"]), (3, [f"req-{C}"])])
    code, out, err, doc = run(fake(rows), capsys, tmp_path, reviewed=(A, C))
    assert code == 0, err
    assert doc["counts"] == {A: 6}
    assert out.splitlines() == [f"request counts: 1 governments at 5 or more; taken {TODAY}", f"new {A} 6"]
    everything = out + err + json.dumps(doc) + b"".join(seen).decode()
    assert seen and B not in everything and C not in everything and " 9" not in out
    assert os.listdir(tmp_path / "out") == ["requests.json"]


def test_membership_oracle_no_exception_text_names_an_unreviewed_id(capsys, tmp_path, monkeypatch):
    """A failure after the tally (here the write) still names no id: one fixed line."""
    monkeypatch.setattr(rc.os, "link", lambda *a: (_ for _ in ()).throw(OSError(f"x {B}")))
    rows = people([(6, [f"req-{A}"]), (9, [f"req-{B}"])])
    code, out, err, doc = run(fake(rows), capsys, tmp_path, reviewed=(A,))
    assert (code, out, doc) == (1, "", None) and B not in err and A not in err


def test_membership_oracle_the_previous_file_is_filtered_to_reviewed_ids_before_the_guard_and_the_lines(capsys,
                                                                                                    tmp_path):
    """A previous file holding B (no row) and D (a row since removed): filtered first, so neither holds the run
    (unfiltered, 6 is under half of 9 + 50) nor gets a line."""
    rows = people([(6, [f"req-{A}"]), (9, [f"req-{B}"]), (50, [f"req-{D}"])])
    prev = prev_file(tmp_path, {B: 9, D: 50})
    code, out, err, doc = run(fake(rows), capsys, tmp_path, previous=prev, reviewed=(A, C))
    assert code == 0, err
    assert doc["counts"] == {A: 6}
    assert out.splitlines() == [f"request counts: 1 governments at 5 or more; taken {TODAY}", f"new {A} 6"]
    assert B not in out + err and D not in out + err and "held" not in err


def test_membership_oracle_an_unreviewed_jump_prints_nothing(capsys, tmp_path):
    rows = people([(6, [f"req-{A}"]), (30, [f"req-{B}"])])
    code, out, err, doc = run(fake(rows), capsys, tmp_path, previous=prev_file(tmp_path, {A: 6, B: 5}),
                              reviewed=(A,))
    assert code == 0, err
    assert out.splitlines() == [f"request counts: 1 governments at 5 or more; taken {TODAY}"]
    assert doc["counts"] == {A: 6}


def test_membership_oracle_no_reviewed_row_writes_an_empty_file_whatever_the_counts(capsys, tmp_path):
    code, out, err, doc = run(fake(people([(40, [f"req-{B}"])])), capsys, tmp_path, reviewed=())
    assert code == 0, err
    assert doc["counts"] == {} and B not in out and "40" not in out


def test_membership_oracle_dump_requests_and_changes_raise_on_an_unreviewed_id():
    with pytest.raises(ValueError) as e:
        counting.dump_requests(TODAY, {A: 6, B: 9}, reviewed={A})
    assert B not in str(e.value)
    with pytest.raises(ValueError) as e:
        counting.changes({}, {A: 6, B: 9}, reviewed={A})
    assert B not in str(e.value)
    with pytest.raises(ValueError):
        counting.changes({B: 9}, {A: 6}, reviewed={A})
    with pytest.raises(TypeError):
        counting.dump_requests(TODAY, {A: 6})            # the reviewed set is never optional
    with pytest.raises(TypeError):
        counting.changes({}, {A: 6})
    assert counting.changes({}, {A: 6}, reviewed={A}) == [f"new {A} 6"]


# --- the strict requested.yml reader (counting.reviewed_ids / parse_reviewed) ------------------------------------
# Shared with tests/test_requested_config.py, which checks load_requested refuses the same texts.
REFUSED_TEXTS = {
    "quoted-id": requested_text([A]).replace(f"  - id: {A}", f'  - id: "{A}"'),
    "single-quoted-id": requested_text([A]).replace(f"  - id: {A}", f"  - id: '{A}'"),
    "flow-row": f"schema: daylight-requested/1\nplaces:\n  - {{id: {A}, name: X, state: OR}}\n",
    "flow-list": f"schema: daylight-requested/1\nplaces: [{{id: {A}}}]\n",
    "space-before-colon": requested_text([A]).replace(f"  - id: {A}", f"  - id : {A}"),
    "tab": requested_text([A]).replace("    name: Somewhere", "    name:\tSomewhere"),
    "tab-indent": requested_text([A]).replace("    name: Somewhere", "\tname: Somewhere"),
    "other-indent": requested_text([A]).replace(f"  - id: {A}", f"- id: {A}"),
    "id-not-first": f"schema: daylight-requested/1\nplaces:\n  - name: X\n    id: {A}\n",
    "second-id": requested_text([A]).replace("    name: Somewhere", f"    id: {C}"),
    "quoted-value": requested_text([A]).replace("    name: Somewhere", '    name: "Some\n  - id: place-4748000\n x"'),
    "block-value": requested_text([A]).replace("    name: Somewhere", "    name: |\n      x"),
    "duplicate-places": requested_text([A]) + "places: []\n",
    "lone-cr": requested_text([A, C]).replace(f"\n  - id: {C}", f"\r  - id: {C}"),
    "line-separator": requested_text([A]).replace("    name: Somewhere", "    name: Some   - id: place-4748000"),
    "bad-id": requested_text(["place-41649"]),
    "duplicate-id": requested_text([A, A]),
    "no-schema": "places: []\n",
    "no-places": "schema: daylight-requested/1\n",
    "document-marker": "---\n" + requested_text([A]),
    "anchor": requested_text([A]).replace("    name: Somewhere", "    name: &n Somewhere"),
}
ACCEPTED_TEXTS = {
    "empty": ("schema: daylight-requested/1\nplaces: []\n", ()),
    "one-row": (requested_text([A]), (A,)),
    "three-rows": (requested_text([A, C, S1]), (A, C, S1)),
    "comments-holding-id": ("# id: place-4748000\nschema: daylight-requested/1\n  # - id: county-47125\nplaces:\n"
                            f"  - id: {A}   # id: place-4748000\n    # id: sdu-4703030\n    name: Somewhere\n"
                            "    state: TN # id: x\n", (A,)),
    "crlf": (requested_text([A, C]).replace("\n", "\r\n"), (A, C)),
}


@pytest.mark.parametrize("name", sorted(REFUSED_TEXTS))
def test_the_reader_refuses_anything_but_canonical_form(name):
    with pytest.raises(counting.RequestedFormError) as e:
        counting.parse_reviewed(REFUSED_TEXTS[name])
    assert "place-" not in str(e.value) and "county-" not in str(e.value)


@pytest.mark.parametrize("name", sorted(ACCEPTED_TEXTS))
def test_the_reader_reads_canonical_form(name):
    text, ids = ACCEPTED_TEXTS[name]
    assert counting.parse_reviewed(text) == ids


def test_the_reader_reads_the_shipped_file_as_the_builder_does():
    from sitegen import national as nat
    got = counting.reviewed_ids(ROOT / "config" / "national" / "requested.yml")
    assert got == tuple(r.id for r in nat.load_requested(directory=nat.load_all()[0]))


@pytest.mark.parametrize("name", ["quoted-id", "flow-row", "space-before-colon", "tab"])
def test_a_refused_requested_file_exits_1_before_any_request(capsys, tmp_path, name):
    http = fake(people([(9, [f"req-{A}"])]))
    p = requested_file(tmp_path, text=REFUSED_TEXTS[name])
    out = tmp_path / "out"
    out.mkdir()
    c = rc.main(["--out", str(out), "--no-previous", "--requested", str(p)], env={rc.KEY_ENV: KEY}, opener=http,
                now=AT, sleep=lambda s: None)
    cap = capsys.readouterr()
    assert (c, cap.out, http.requests, os.listdir(out)) == (1, "", [], [])
    assert cap.err == "error: --requested is not a regular requested.yml in canonical form\n"


def test_a_missing_linked_or_irregular_requested_file_exits_1_with_nothing_read(capsys, tmp_path):
    good = requested_file(tmp_path)
    link = tmp_path / "link.yml"
    link.symlink_to(good)
    fifo = tmp_path / "fifo.yml"
    os.mkfifo(fifo)
    for p in (tmp_path / "nope.yml", link, tmp_path, fifo):
        http = fake(people([(9, [f"req-{A}"])]))
        out = tmp_path / "out"
        out.mkdir(exist_ok=True)
        c = rc.main(["--out", str(out), "--no-previous", "--requested", str(p)], env={rc.KEY_ENV: KEY},
                    opener=http, now=AT, sleep=lambda s: None)
        cap = capsys.readouterr()
        assert (c, cap.out, http.requests, os.listdir(out)) == (1, "", [], []), p
        assert str(p) not in cap.err


def test_requested_is_required_absent_exits_1_before_any_request(capsys, tmp_path):
    http = fake(people([(9, [f"req-{A}"])]))
    out = tmp_path / "out"
    out.mkdir()
    c = rc.main(["--out", str(out), "--no-previous"], env={rc.KEY_ENV: KEY}, opener=http, now=AT, sleep=lambda s: None)
    cap = capsys.readouterr()
    assert (c, cap.out, cap.err) == (1, "", "error: bad arguments (see --help)\n")
    assert http.requests == [] and os.listdir(out) == []


# ------------------------------------------------------------------------------------------------ I-counts B (B-US13-6)
# Architecture 13.13 P4/P5 and 13.14 part B: the job counts each regular subscriber once per reviewed id with no cap
# (B1: adding tags never lowers a written count), and its outputs are blind to unreviewed data (B2).
RA, RB = P1, P2                      # reviewed; 6 and 5 in the base fixture, the victim tagged both
RC = C1                              # reviewed; 4 in the base fixture (not written)
B_REVIEWED = (RA, RB, RC, S1)
VICTIM = "sub_0001"


def unreviewed_ids(n, start=1_000_000):
    """`n` distinct well-formed place ids that are in no requested.yml of these tests (unless a test puts them)."""
    ids = [f"place-{start + i:07d}" for i in range(n)]
    assert not set(ids) & {RA, RB, RC, S1}
    return ids


def base_rows():
    """Reviewed RA at 6, RB at 5 (the victim among both), RC at 4; a non-regular row that counts for nothing."""
    rows = [row(1, [f"req-{RA}", f"req-{RB}", "note-budget"])]
    rows += [row(1 + n, [f"req-{RA}"]) for n in range(1, 6)]
    rows += [row(6 + n, [f"req-{RB}"]) for n in range(1, 5)]
    rows += [row(10 + n, [f"req-{RC}"]) for n in range(1, 5)]
    rows += [row(15, [f"req-{RA}", f"req-{RB}"], "unactivated")]
    assert rows[0]["id"] == VICTIM
    return rows


def job(capsys, tmp_path, rows, reviewed=B_REVIEWED, previous=None, env=None, http=None):
    """One run of the job in its own folder: (exit code, stdout, stderr, the written file's bytes or None)."""
    d = Path(tempfile.mkdtemp(dir=tmp_path))
    out = d / "out"
    out.mkdir()
    req = d / "requested.yml"
    req.write_text(requested_text(reviewed), encoding="utf-8", newline="")
    argv = ["--out", str(out), "--requested", str(req)]
    if previous is None:
        argv.append("--no-previous")
    else:
        p = d / "previous.json"
        p.write_bytes(previous)
        argv += ["--previous", str(p)]
    http = fake(rows) if http is None else http
    code = rc.main(argv, env={rc.KEY_ENV: KEY} if env is None else env, opener=http, now=AT, sleep=lambda s: None)
    cap = capsys.readouterr()
    written = out / "requests.json"
    return code, cap.out, cap.err, (written.read_bytes() if written.exists() else None)


def written_counts(result):
    return json.loads(result[3])["counts"] if result[3] is not None else None


def with_tags(rows, sid, tags):
    return [{**r, "tags": r["tags"] + list(tags)} if r["id"] == sid else r for r in rows]


# --- count_reviewed (unit) -----------------------------------------------------------------------------------------
def test_count_reviewed_counts_regular_subscribers_once_per_reviewed_id():
    rows = [row(1, [f"req-{P1}", f"req-{P1}", f"req-{C1}", "note-budget", f"req-{P2}"]),
            row(2, [f"req-{P1}"]),
            row(3, [f"req-{P1}"], "unactivated"),
            row(4, [f"req-{P1}"], "unsubscribed"),
            row(5, [f"req-{P1}"], "premium"),
            row(6, ["req-bogus", "req-", f"req-{S1}"]),
            {"id": "x", "type": "regular"},                             # no tags
            {"id": "y", "type": "regular", "tags": f"req-{P1}"},         # tags not a list
            {"id": "z", "type": "regular", "tags": [7, None, [f"req-{P1}"]]},
            "junk", None]
    got = counting.count_reviewed(rows, {P1, C1})
    assert type(got) is Counter and got == Counter({P1: 2, C1: 1})


def test_count_reviewed_skips_unreviewed_invalid_and_hostile_tags_and_never_stores_them():
    rows = [row(1, HOSTILE + [f"req-{P2}", "req-place-41649", f"req-{P1}"]), row(2, [f"req-{P1}\n"])]
    assert dict(counting.count_reviewed(rows, {P1})) == {P1: 1}
    # an entry of `reviewed` failing the id rule is never a key, even when a tag names it exactly
    odd = ["place-41649", "PLACE-4164900", f"{P1}\n", f"{P1} ", "x", "", "\n::error::x"]
    got = counting.count_reviewed([row(1, [f"req-{x}" for x in odd] + [f"req-{P1}"])], set(odd) | {P1})
    assert dict(got) == {P1: 1}


def test_count_reviewed_has_no_cap_and_no_ignored_number():
    ids = unreviewed_ids(500)
    rows = [row(1, [f"req-{i}" for i in ids] + ["req-junk"]), row(2, [f"req-{ids[0]}"])]
    got = counting.count_reviewed(rows, ids)
    assert got == Counter({**{i: 1 for i in ids}, ids[0]: 2})
    assert not any(hasattr(got, a) for a in ("ignored", "capped", "others", "subscribers"))


def test_count_reviewed_keys_are_always_a_subset_of_reviewed():
    rows = [row(n, [f"req-{i}" for i in unreviewed_ids(30, 1_000_000 + n)] + [f"req-{P1}"]) for n in range(1, 20)]
    for reviewed in ((), (P1,), (P2,), tuple(unreviewed_ids(3, 1_000_005))):
        assert set(counting.count_reviewed(rows, reviewed)) <= set(reviewed)
    assert counting.count_reviewed(rows, ()) == Counter()


# --- us13-counts/membership-oracle (cap-decrement, P4): adding tags never lowers a written count ------------------
EXTRA_REVIEWED = tuple(f"place-{2_000_000 + i:07d}" for i in range(600))      # reviewed ids at 0 in the base
INVALID = HOSTILE + ["req-", "req-place-41649", "req-county-4712"]


def extra_tags(kind, n):
    if kind == "unreviewed":
        return [f"req-{i}" for i in unreviewed_ids(n)]
    if kind == "reviewed":
        return [f"req-{i}" for i in EXTRA_REVIEWED[:n]]
    if kind == "invalid":
        return [INVALID[k % len(INVALID)] + ("x" * (k // len(INVALID))) for k in range(n)]
    pool = (extra_tags("unreviewed", n) + extra_tags("reviewed", n) + extra_tags("invalid", n)
            + [f"req-{RA}", f"req-{RB}", f"req-{RC}"])
    return [f"req-{RC}"] * (n >= 20) + [pool[(k * 7) % len(pool)] for k in range(n - (n >= 20))]


@pytest.mark.parametrize("kind", ["unreviewed", "reviewed", "invalid", "mix"])
def test_membership_oracle_cap_decrement_adding_tags_never_lowers_a_written_count(capsys, tmp_path, kind):
    """Architecture 13.13 P4: before B-US13-6, 21 valid ids on the victim pushed it over the 20-government cap, so
    RA (6) and RB (5) each dropped by one (RB off the page). Now every written count is >= the base, and RA's and
    RB's are exactly the base (the victim already counts once for each, whatever is added)."""
    reviewed = B_REVIEWED + EXTRA_REVIEWED
    base = job(capsys, tmp_path, base_rows(), reviewed=reviewed)
    assert base[0] == 0, base[2]
    before = written_counts(base)
    assert before == {RA: 6, RB: 5}
    for n in (0, 1, 20, 21, 500):
        added = extra_tags(kind, n)
        assert len(added) == n
        got = job(capsys, tmp_path, with_tags(base_rows(), VICTIM, added), reviewed=reviewed)
        assert got[0] == 0, (n, got[2])
        after = written_counts(got)
        assert all(after.get(gid, 0) >= c for gid, c in before.items()), n
        assert (after[RA], after[RB]) == (6, 5), n
        named = {t[len("req-"):] for t in added}
        assert all(gid in named for gid in after if after[gid] != before.get(gid)), n
        if kind == "mix" and n >= 20:            # the mix names RC: the victim's tag lifts it to the floor
            assert after[RC] == 5, n
        else:
            assert got == base, n                # nothing the added tags name is reviewed and near the floor


def test_membership_oracle_cap_decrement_the_old_attack_with_21_ids_changes_nothing(capsys, tmp_path):
    stuffed = with_tags(base_rows(), VICTIM, [f"req-{i}" for i in unreviewed_ids(21)])
    assert counting.tally(stuffed).counts[RB] == 4          # the report's cap would lower it (P6, accepted there)
    assert job(capsys, tmp_path, stuffed) == job(capsys, tmp_path, base_rows())


def _random_rows(rng, pool):
    types = ["regular"] * 6 + ["unactivated", "unsubscribed", "premium"]
    rows = []
    for n in range(1, rng.randint(1, 25) + 1):
        tags = rng.sample(pool, rng.randint(0, 8))
        rows.append(row(n, tags + rng.sample(tags, rng.randint(0, len(tags))), rng.choice(types)))
    return rows


def test_membership_oracle_property_adding_any_tags_to_one_subscriber_never_lowers_a_written_count(capsys,
                                                                                                    tmp_path):
    """Seeded property test (stdlib random, 200 cases): for a random base, reviewed set and subscriber, adding any
    tags (reviewed, unreviewed, invalid, hostile, other) to that one subscriber never lowers any written count, never
    removes a written id and changes only ids the added tags name; the exit code stays 0."""
    rng = random.Random(20261202)
    valid = [P1, P2, P3, C1, S1, "cousub-4712500000", "sds-4700001", "sde-4700002"] + unreviewed_ids(8)
    pool = [f"req-{i}" for i in valid] * 3 + HOSTILE + ["req-", "req-place-41649", "note-budget", "plain"]
    raised = 0
    for case in range(200):
        reviewed = tuple(rng.sample(valid, rng.randint(0, 8)))
        rows = _random_rows(rng, pool)
        sid = rng.choice(rows)["id"]
        added = rng.sample(pool, rng.randint(0, 25)) + [f"req-{i}" for i in
                                                        unreviewed_ids(rng.randint(0, 30), 3_000_000 + case * 50)]
        rng.shuffle(added)
        base = job(capsys, tmp_path, rows, reviewed=reviewed)
        got = job(capsys, tmp_path, with_tags(rows, sid, added), reviewed=reviewed)
        assert (base[0], got[0]) == (0, 0), (case, base[2], got[2])
        before, after = written_counts(base), written_counts(got)
        assert all(gid in after and after[gid] >= n for gid, n in before.items()), case
        named = {t[len("req-"):] for t in added}
        assert all(gid in named for gid in after if after[gid] != before.get(gid)), case
        raised += after != before
        raw_before = counting.count_reviewed(rows, reviewed)
        raw_after = counting.count_reviewed(with_tags(rows, sid, added), reviewed)
        assert all(raw_after[g] >= n for g, n in raw_before.items()), case
    assert raised >= 10            # the cases reach the floor often enough to test something


# --- us13-counts/membership-oracle (5000-hold, P5): outputs identical whatever unreviewed ids exist -----------------
def spread(rows, ids, holders):
    """`rows` with req- tags for `ids` dealt round-robin over `holders` subscribers: the victim first, then the
    other base rows, then new regular subscribers (so `holders` may exceed len(rows))."""
    rows = [dict(r, tags=list(r["tags"])) for r in rows]
    rows += [row(10_000 + k, []) for k in range(max(0, holders - len(rows)))]
    for k, gid in enumerate(ids):
        rows[k % holders]["tags"].append(f"req-{gid}")
    return rows


def b2_variants():
    """name -> rows; each adds only unreviewed or invalid req- tags, or reviewed tags on rows that are not regular."""
    v = {"none": base_rows()}
    for n, holders in ((1, 1), (21, 1), (21, 21), (5_001, 1), (5_001, 1_000), (20_000, 1), (20_000, 1_000)):
        v[f"{n}-ids-over-{holders}"] = spread(base_rows(), unreviewed_ids(n), holders)
    hostile = INVALID + [f"req-{RA}x", f"req-{RA}\n", f"req- {RA}", "req-x" * 500]
    v["invalid-on-victim"] = with_tags(base_rows(), VICTIM, hostile)
    v["invalid-on-new"] = base_rows() + [row(500 + k, [t]) for k, t in enumerate(hostile)]
    v["reviewed-on-inactive"] = base_rows() + [row(600 + k, [f"req-{RA}", f"req-{RB}", f"req-{RC}", f"req-{S1}"], t)
                                               for k, t in enumerate(["unactivated", "unsubscribed", "premium",
                                                                      "removed", "spammy"] * 4)]
    v["all-at-once"] = spread(v["reviewed-on-inactive"] + [row(500 + k, [t]) for k, t in enumerate(hostile)],
                              unreviewed_ids(20_000), 1_000)
    return v


def prev_bytes(counts):
    return counting.dump_requests("2026-12-02", counts, reviewed=B_REVIEWED)


@pytest.mark.parametrize("setup", ["no-previous", "previous", "held-drop", "accepted-drop"])
def test_membership_oracle_5000_hold_outputs_are_identical_whatever_unreviewed_ids_exist(capsys, tmp_path, setup):
    """I-counts B2: file bytes, stdout, stderr and exit code are byte-identical to the base fixture's with 0, 1, 21,
    5,001 and 20,000 distinct unreviewed ids spread over 1 to 1,000 subscribers (the victim and new ones), with
    invalid req- tags, and with non-regular rows holding reviewed tags. Replaces the B-US13-1 test that held the run
    (exit 3) at more than 5,000 distinct ids."""
    previous, env = {
        "no-previous": (None, None),
        "previous": (prev_bytes({RA: 5, S1: 5}), None),                  # new RB, RA up one, S1 gone
        "held-drop": (prev_bytes({RA: 30, RB: 30}), None),                # exit 3, nothing written
        "accepted-drop": (prev_bytes({RA: 30, RB: 30}), {rc.KEY_ENV: KEY, rc.ACCEPT_ENV: "true"}),
    }[setup]
    base = job(capsys, tmp_path, base_rows(), previous=previous, env=env)
    assert base[0] == (3 if setup == "held-drop" else 0), base[2]
    if base[0] == 0:
        assert written_counts(base) == {RA: 6, RB: 5}
    for name, rows in b2_variants().items():
        assert len(rows) <= bd.MAX_SUBSCRIBERS, name          # P7's volume limits are a separate, stated exception
        assert job(capsys, tmp_path, rows, previous=previous, env=env) == base, name


# --- the 5,000 check is on requested.yml rows ---------------------------------------------------------------------
@pytest.mark.parametrize("n, code", [(5_000, 0), (5_001, 1)])
def test_requested_with_more_than_5000_rows_exits_1_before_any_request(capsys, tmp_path, n, code):
    reviewed = (RA, RB) + tuple(unreviewed_ids(n - 2))
    http = fake(base_rows())
    got = job(capsys, tmp_path, base_rows(), reviewed=reviewed, http=http)
    assert got[0] == code, got[2]
    if code == 0:
        assert written_counts(got) == {RA: 6, RB: 5} and got[2] == ""
    else:
        assert got[1:] == ("", "error: --requested has more than 5000 rows\n", None)
        assert http.requests == []


# --- the job never runs the report's rules ------------------------------------------------------------------------
def _job_tree():
    return ast.parse((ROOT / "tools" / "national" / "request_counts.py").read_text(encoding="utf-8"))


def test_the_job_never_calls_tally(capsys, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the counts job called counting.tally")
    monkeypatch.setattr(counting, "tally", boom)
    got = job(capsys, tmp_path, with_tags(base_rows(), VICTIM, [f"req-{i}" for i in unreviewed_ids(21)]))
    assert got[0] == 0 and written_counts(got) == {RA: 6, RB: 5}
    names = {n.attr for n in ast.walk(_job_tree()) if isinstance(n, ast.Attribute)}
    assert "count_reviewed" in names
    assert not names & {"tally", "Tally", "MAX_IDS_PER_SUBSCRIBER"}


def test_exit_3_is_only_the_drop_guard_or_an_invalid_previous_file():
    texts = [ast.unparse(n.args[1]) for n in ast.walk(_job_tree())
             if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "_Exit" and len(n.args) == 2
             and isinstance(n.args[0], ast.Constant) and n.args[0].value == 3]
    assert len(texts) == 3
    assert all("held: drop" in t or "held: the previous requests.json is not valid" in t for t in texts)


def test_module_texts_match_the_consumer_table():
    from tools.national import request_report as rr
    for doc in (rc.__doc__, counting.__doc__):
        assert "distinct ids" not in doc and "distinct request ids" not in doc and "count_reviewed" in doc
    assert "more than 5,000 rows exits 1" in rc.__doc__
    steps = rc.__doc__[rc.__doc__.index("(3) the count"):rc.__doc__.index("(4) ")]
    assert "no cap" in steps and "20" not in steps
    assert "Brian's report only" in counting.tally.__doc__ and "must never call it" in counting.tally.__doc__
    assert "can exceed" in rr.__doc__ and "can exceed" in counting.__doc__
