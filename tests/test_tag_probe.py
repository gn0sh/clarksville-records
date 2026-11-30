"""tools/national/tag_probe.py (Q2, risk R-A): ADDS, REPLACES with restore, NO-CHANGE and the late re-check,
metadata checks, restore failure, --restore-tags, refusals, no address or key in the output or on disk, the form
host pinned. No network: the adapter and the form post get a fake opener built on the adapter tests' FakeHTTP, and
any socket use fails. Fixture people are made up."""
import builtins
import hashlib
import io
import os
import re
import socket
import urllib.request
from urllib.parse import parse_qs, parse_qsl, unquote, urlsplit

import pytest

from test_morning_sender_buttondown import FakeHTTP, Resp
from tools.national import tag_probe as tp

KEY = "bd_secretkey_0123456789abcdef"
ADDR = "probe.person@example.com"
SUB = "sub_0001"
TAGS = ["note-zoning", "note-ward-3", "req-county-47125"]
META = {"note_edition": "2026-11-18.abc.def"}
FIX_CMD = 'python -I tools\\national\\tag_probe.py --restore-tags "note-ward-3,note-zoning,req-county-47125"'
MASKED = "pro***@example.com (no + part)"
MATCHED = f"matched exactly one subscriber: {MASKED}\n"
REAL_TEAM = tp.TEAM_INBOX_SHA256
GMAIL_ADDR = "probe.person@gmail.com"                 # placeholders only: the real team inboxes are never here


def sha(address):
    return hashlib.sha256(tp.bare(address).encode()).hexdigest()


@pytest.fixture(autouse=True)
def team_allowlist(monkeypatch):
    """The allowlist, monkeypatched to placeholder addresses (national/tag-probe-hidden-typo)."""
    monkeypatch.setattr(tp, "TEAM_INBOX_SHA256", frozenset({sha(ADDR), sha(GMAIL_ADDR)}))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a test tried to open a real connection")
    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, refuse)


def person(tags=TAGS, type_="regular", email=ADDR, id_=SUB, meta=META):
    return {"id": id_, "email_address": email, "type": type_, "tags": list(tags), "metadata": dict(meta),
            "creation_date": "2026-11-18T10:00:00Z"}


class FakeButtondown(FakeHTTP):
    """FakeHTTP plus the lookup by address, PATCH of tags and the public form on buttondown.com.
    `form`: what a re-submit does to the tags ("adds", "replaces", "none", "other"); `lag`: reads of the subscriber
    after the post before it shows; `post_meta` / `patch_meta`: the metadata the post / a tags PATCH leaves (None:
    untouched); `post_type`: the type the post leaves; `location`: the 302's Location. `listing`: what the
    listing's `email_address` filter does ("exact"; "ignore": every row; "plus": "+" parts and case dropped on both
    sides, so a +variant comes back too; "plus_only": only the rows that are a +variant, the Nov 29 suspicion).
    `by_email`: the row GET /subscribers/{email} answers (default: the one with that address). `form_lands`:
    which record the form post changes: "exact" (the row with exactly the posted address) or "variant" (another row
    of the same inbox: "+" part, capitals or Gmail dots; national/tag-probe/form-resolves-variant). `list_tags`:
    what the listing does with `tags` ("keep"; "drop": the key is left out of every list row, the Nov 30 suspicion;
    "null"; "empty": `tags: []` on every row, the live shape Brian's --inspect saw on Nov 30); the read by id always
    carries them."""

    def __init__(self, subscribers=(), form="adds", lag=0, patch_fault=None, form_status=302, post_meta=None,
                 patch_meta=None, post_type=None, patch_ignores=False,
                 location="https://buttondown.com/daylight/subscribed", listing="exact", by_email=None,
                 form_lands="exact", list_tags="keep", **kw):
        super().__init__(subscribers, **kw)
        self.listing, self.by_email, self.form_lands, self.list_tags = listing, by_email, form_lands, list_tags
        self.form, self.lag, self.patch_fault, self.form_status = form, lag, patch_fault, form_status
        self.post_meta, self.patch_meta, self.post_type = post_meta, patch_meta, post_type
        self.patch_ignores, self.location = patch_ignores, location
        self.form_posts, self.pending = [], None

    def open(self, req, timeout=None):
        u = urlsplit(req.full_url)
        if u.netloc == "buttondown.com":
            assert u.scheme == "https" and u.path == "/api/emails/embed-subscribe/daylight"
            fields = parse_qsl(req.data.decode("ascii"))
            self.form_posts.append((req.get_method(), fields, {k.lower(): v for k, v in req.header_items()}, timeout))
            email = fields[0][1]
            if self.form_lands == "variant":
                row = next((r for r in self.subs.values() if r["email_address"] != email
                            and self._bare(r["email_address"]) == self._bare(email)), None)
            else:
                row = next((r for r in self.subs.values() if r["email_address"] == email), None)
            if row is not None:
                new = {"adds": row["tags"] + ["req-probe"], "replaces": ["req-probe"], "none": row["tags"],
                       "other": ["note-zoning"]}[self.form]
                self.pending = [self.lag, row, new]
                self._settle()
            headers = {"Location": self.location} if self.location else {}
            return Resp(self.form_status, raw=b"<html>you are subscribed, " + email.encode() + b"</html>",
                        ctype="text/html", headers=headers)
        return super().open(req, timeout)

    def _settle(self):
        if self.pending is not None:
            if self.pending[0] <= 0:
                row = self.pending[1]
                row["tags"] = list(self.pending[2])
                if self.post_meta is not None:
                    row["metadata"] = dict(self.post_meta)
                if self.post_type is not None:
                    row["type"] = self.post_type
                self.pending = None
            else:
                self.pending[0] -= 1

    @staticmethod
    def _bare(address):
        local, _, domain = address.lower().partition("@")
        local = local.split("+")[0]
        if domain in ("gmail.com", "googlemail.com"):
            local, domain = local.replace(".", ""), "gmail.com"
        return local + "@" + domain

    def answer(self, method, u, body):
        route, ident = self.route(u.path), unquote(u.path.rstrip("/").split("/")[-1])
        if (method, route) == ("GET", "/subscribers"):
            rows = list(self.subs.values())
            want = parse_qs(u.query).get("email_address", [None])[0]
            if want is not None and self.listing != "ignore":
                keep = {"exact": lambda e: e == want,
                        "plus": lambda e: self._bare(e) == self._bare(want),
                        "plus_only": lambda e: e != want and self._bare(e) == self._bare(want)}[self.listing]
                rows = [r for r in rows if keep(r["email_address"])]
            if self.list_tags == "drop":
                rows = [{k: v for k, v in r.items() if k != "tags"} for r in rows]
            elif self.list_tags == "null":
                rows = [{**r, "tags": None} for r in rows]
            elif self.list_tags == "empty":
                rows = [{**r, "tags": []} for r in rows]
            return self._page(rows, "/subscribers", u.query)
        if (method, route) == ("GET", "/subscribers/{id}"):
            if "@" in ident:
                row = self.by_email or next((r for r in self.subs.values() if r["email_address"] == ident), None)
                return Resp(200, row) if row else Resp(404, {"detail": "Not found."})
            self._settle()
        if (method, route) == ("PATCH", "/subscribers/{id}") and "tags" in body:
            assert set(body) == {"tags"}
            if self.patch_fault is not None:
                return self.patch_fault
            row = self.subs[ident]
            if self.patch_ignores:
                return Resp(200, {**row, "tags": list(body["tags"])})     # echoes the list, stores nothing
            row["tags"] = list(body["tags"])
            if self.patch_meta is not None:
                row["metadata"] = dict(self.patch_meta)
            return Resp(200, row)
        return super().answer(method, u, body)


def no_address_in(text):
    """Neither the address nor the key in the output; an "@" only in the masked form (`pro***@example.com`)."""
    for s in (ADDR, KEY, META["note_edition"], "probe.person", "probe.persn"):
        assert s not in text
    assert "@" not in re.sub(r"\*\*\*@", "", text)


def run(http, capsys, argv=(), answers=("yes", "yes"), address=ADDR, env=None):
    sleeps, asked, typed, prompts = [], [], [address], []
    replies = list(answers)

    def confirm(text):
        asked.append(text)
        return replies.pop(0) if replies else ""

    def ask(prompt):
        prompts.append(prompt)
        if typed == [None]:
            raise AssertionError("asked for an address under --pick")
        return typed.pop(0)

    code = tp.main(list(argv), env={tp.KEY_ENV: KEY} if env is None else env, opener=http,
                   ask=ask, confirm=confirm, sleep=sleeps.append, monotonic=lambda: 1000.0)
    cap = capsys.readouterr()
    no_address_in(cap.out + cap.err)
    assert len(prompts) <= 1                       # one hidden address entry per run
    for r in getattr(http, "requests", []):        # never the lookup by address in a path
        assert not re.search(r"/subscribers/[^/?]*(@|%40)", r[1])
    return code, cap.out, cap.err, sleeps, asked


def verdicts(out):
    return [ln for ln in out.splitlines() if ln.startswith("VERDICT")]


def V(kind):
    return f"VERDICT (server-side post): {tp.VERDICTS[kind]}"


def test_adds_restores_and_posts_exactly_the_page_fields(capsys):
    http = FakeButtondown([person()], form="adds")
    code, out, err, sleeps, _a = run(http, capsys)
    assert code == 0, err
    assert verdicts(out) == [V("ADDS")]
    assert "metadata: unchanged" in out
    assert "RESTORED (tags, metadata and type equal the snapshot; 3 tags)" in out
    assert http.subs[SUB]["tags"] == TAGS
    (method, fields, headers, timeout), = http.form_posts
    assert method == "POST" and fields == [("email", ADDR), ("tag", "req-probe")]
    assert headers["content-type"].startswith("application/x-www-form-urlencoded") and "authorization" not in headers
    assert headers["origin"] == "https://daylight.gnoshcodes.com" and "referer" not in headers
    assert timeout == tp.TIMEOUT
    assert "form post (server-side): HTTP 302, Location /daylight\n" in out and "subscribed" not in out
    patch, = http.calls("PATCH")
    assert patch[3] == {"tags": TAGS} and "x-idempotency-key" in patch[2]
    assert "after:  4 tags (note-ward-3, note-zoning, req-county-47125, req-probe; req-probe: present)" in out
    assert sleeps and all(s == tp.READ_GAP or s < 1 for s in sleeps)
    # the restore is checked by a fresh read after the PATCH
    assert http.calls()[-1][0] == "GET" and http.calls()[-2][0] == "PATCH"
    # L4: after RESTORED, the later dry-run and the fix line (a change may still land)
    assert out.index("RESTORED") < out.index(tp.AFTER_POST + "\n") < out.index(FIX_CMD)
    assert "manual fix (only if a later --dry-run shows req-probe)" in out


def test_replaces_restores_the_note_tags(capsys):
    http = FakeButtondown([person()], form="replaces", lag=2)
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 0
    assert verdicts(out) == [V("REPLACES")]
    assert "after:  1 tags (req-probe; req-probe: present)" in out
    assert "RESTORED" in out and http.subs[SUB]["tags"] == TAGS


def test_no_change_rechecks_once_and_patches_nothing(capsys):
    http = FakeButtondown([person()], form="none")
    code, out, _err, sleeps, asked = run(http, capsys)
    assert code == 0
    assert verdicts(out) == [V("NO-CHANGE")]
    assert "inconclusive until R-B's live-page post" in out and "does not answer R-A at all" not in out
    assert "UNCHANGED (tags, metadata and type equal the snapshot; nothing to restore)" in out
    assert "manual fix (only if a later --dry-run shows req-probe)" in out and FIX_CMD in out
    assert out.index("UNCHANGED") < out.index(tp.AFTER_POST) < out.index(FIX_CMD) and out.count(FIX_CMD) == 1
    assert http.calls("PATCH") == [] and len(http.form_posts) == 1
    assert len(asked) == 2 and "2 minutes" in asked[1]
    assert sum(sleeps) >= tp.READS * tp.READ_GAP + tp.RECHECK_WAIT
    assert len(http.calls("GET", "/subscribers/{id}")) == 1 + tp.READS + 2 + 1


def test_a_late_change_is_caught_by_the_recheck_and_restored(capsys):
    http = FakeButtondown([person()], form="replaces", lag=tp.READS + 1)     # shows only after the first reads
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 0 and "no change seen yet" in out
    assert verdicts(out) == [V("REPLACES")]
    assert "RESTORED" in out and http.subs[SUB]["tags"] == TAGS


def test_a_late_change_without_the_recheck_is_left_to_the_fix_line(capsys):
    http = FakeButtondown([person()], form="replaces", lag=tp.READS + 5)
    code, out, _err, _s, asked = run(http, capsys, answers=("yes", "no"))
    assert code == 0 and verdicts(out) == [V("NO-CHANGE")] and len(asked) == 2
    assert FIX_CMD in out and http.calls("PATCH") == []


def test_a_late_change_seen_only_by_the_last_read_is_restored(capsys):
    http = FakeButtondown([person()], form="replaces", lag=tp.READS + 1)
    code, out, _err, _s, _a = run(http, capsys, answers=("yes", "no"))
    assert code == 0 and verdicts(out) == [V("NO-CHANGE")]
    assert "a late change showed in the last read: restoring" in out and "RESTORED" in out
    assert len(http.calls("PATCH")) == 1 and http.subs[SUB]["tags"] == TAGS


def test_other_change_is_unclear_and_restored(capsys):
    http = FakeButtondown([person()], form="other")
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 0 and verdicts(out) == [V("UNCLEAR")]
    assert "RESTORED" in out and http.subs[SUB]["tags"] == TAGS


def test_metadata_dropped_by_the_post_is_reported_and_exits_3(capsys):
    http = FakeButtondown([person()], form="adds", post_meta={})
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 3 and verdicts(out) == [V("ADDS")]
    assert "metadata: CHANGED (1 keys before, 0 after; note_edition lost)" in out
    assert "RESTORE INCOMPLETE (the tags are the original ones; see below)" in out
    assert tp.METADATA_FIX in out and "RESTORED" not in out
    assert http.subs[SUB]["tags"] == TAGS
    assert tp.AFTER_POST in out and FIX_CMD in out              # the tags fix for a late change, after the post


def test_metadata_dropped_by_the_restore_patch_is_reported_and_exits_3(capsys):
    http = FakeButtondown([person()], form="replaces", patch_meta={})
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 3 and verdicts(out) == [V("REPLACES")]
    assert "metadata: unchanged" in out                      # the post kept it
    assert "metadata: CHANGED (1 keys before, 0 after; note_edition lost) (in the restore's echo)" in out
    assert "metadata: CHANGED (1 keys before, 0 after; note_edition lost) (fresh read)" in out
    assert "RESTORE INCOMPLETE" in out and tp.METADATA_FIX in out and "RESTORED" not in out


def test_the_metadata_fix_says_run_when_no_note_is_scheduled():
    assert "Run this probe only when no morning note is scheduled" in tp.METADATA_FIX


def test_the_fresh_read_after_a_restore_waits_first(capsys):
    events = []

    class Logged(FakeButtondown):
        def open(self, req, timeout=None):
            events.append(req.get_method())
            return super().open(req, timeout)
    http = Logged([person()], form="replaces")
    code = tp.main([], env={tp.KEY_ENV: KEY}, opener=http, ask=lambda _p: ADDR, confirm=lambda _t: "yes",
                   sleep=lambda s: events.append(s), monotonic=lambda: 1000.0)
    capsys.readouterr()
    assert code == 0
    i = events.index("PATCH")
    tail = events[i + 1:]                    # the adapter's own 0.2 s pacing may sit between them
    assert tail[0] == tp.READ_GAP and tail[-1] == "GET" and tail.count("GET") == 1


def test_a_type_change_prints_the_fix_and_exits_3(capsys):
    http = FakeButtondown([person()], form="adds", post_type="unactivated")
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 3
    assert "type: CHANGED to unactivated, not regular" in out and tp.TYPE_FIX in out and "RESTORED" not in out


@pytest.mark.parametrize("fault", [Resp(500, {"detail": ADDR}), Resp(200, {"id": SUB, "type": "regular",
                                                                           "tags": ["req-probe"]})])
def test_restore_failure_prints_the_exact_fix(capsys, fault):
    http = FakeButtondown([person()], form="replaces", patch_fault=fault)
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 3
    assert "RESTORE FAILED (could not write the tags): now 1 tags (req-probe; req-probe: present)" in out
    assert FIX_CMD in out and out.count(FIX_CMD) == 1 and tp.AFTER_POST in out
    assert ("or in Buttondown, open this subscriber and set its tags to exactly these 3: note-ward-3, note-zoning, "
            "req-county-47125 (remove req-probe if it is there)") in out


def test_a_patch_echo_that_was_not_stored_fails_on_the_fresh_read(capsys):
    http = FakeButtondown([person()], form="replaces", patch_ignores=True)
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 3 and "RESTORE FAILED (a fresh read shows other tags)" in out and "RESTORED" not in out


def test_a_rate_limit_before_the_patch_is_waited_out(capsys):
    http = FakeButtondown([person()], form="replaces",
                          faults={("PATCH", "/subscribers/{id}"): [Resp(429, {}, headers={"Retry-After": "17"})]})
    code, out, _err, sleeps, _a = run(http, capsys)
    assert code == 0 and "RESTORED" in out and 17.0 in sleeps
    assert len(http.calls("PATCH")) == 2
    assert http.calls("PATCH")[0][2]["x-idempotency-key"] == http.calls("PATCH")[1][2]["x-idempotency-key"]


def test_a_read_failure_after_the_post_still_restores(capsys):
    http = FakeButtondown([person()], form="replaces",
                          faults={("GET", "/subscribers/{id}"): [None, Resp(500, {})]})
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 0 and "could not read the subscriber after the post" in out and verdicts(out) == []
    assert "RESTORED" in out and http.subs[SUB]["tags"] == TAGS


def test_an_unexpected_exception_after_the_post_still_restores(capsys):
    http = FakeButtondown([person()], form="replaces",
                          faults={("GET", "/subscribers/{id}"): [None, RuntimeError("boom " + ADDR)]})
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 0 and "an unexpected error" in out and "boom" not in out
    assert "RESTORED" in out and http.subs[SUB]["tags"] == TAGS


def test_ctrl_c_after_the_post_still_restores(capsys):
    http = FakeButtondown([person()], form="replaces",
                          faults={("GET", "/subscribers/{id}"): [None, KeyboardInterrupt()]})
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 0 and "interrupted: restoring" in out and "RESTORED" in out


def test_a_refused_form_post_is_reported(capsys):
    http = FakeButtondown([person()], form="none", form_status=400, location=None)
    code, out, _err, _s, _a = run(http, capsys, answers=("yes", "no"))
    assert code == 0 and "form post (server-side): HTTP 400, Location (none) (Buttondown refused it)" in out
    assert "does not answer R-A at all" in out
    assert verdicts(out) == [V("NO-CHANGE")]


@pytest.mark.parametrize("loc, shown", [
    ("https://buttondown.com/daylight?email=" + ADDR, "(other path)"),
    ("https://buttondown.com/daylight/" + ADDR, "(other path)"),
    ("https://buttondown.com/daylight/probe.person%40example.com", "(other path)"),
    ("https://buttondown.com/daylight/x#frag", "(other path)"),
    ("https://buttondown.com/da ylight", "(other path)"),
    ("https://buttondown.com/", "(other path)"),
    ("https://buttondown.com/../x", "(other path)"),
    ("https://buttondown.com/daylight/subscribed/tok_9f8e7d6c5b4a", "/daylight"),
    ("/daylight/confirmed", "/daylight"),
    ("https://buttondown.com/daylight", "/daylight"),
])
def test_the_location_is_a_path_or_not_shown(loc, shown):
    assert tp.location_path(loc) == shown


def test_unsafe_tag_names_are_printed_escaped():
    assert tp.describe(["note-a", "evil\x1b[2J", "Big Tag"]) == \
        "3 tags ('Big Tag', 'evil\\x1b[2J', note-a; req-probe: absent)"
    lines = tp.manual_fix(["note-a", "Big Tag"])
    assert len(lines) == 1 and "--restore-tags" not in lines[0] and "'Big Tag'" in lines[0]


@pytest.mark.parametrize("subs, text", [
    ([], "Buttondown's listing returned no subscriber with exactly that address"),
    ([person(type_="unactivated")], "that subscriber is not confirmed"),
    ([person(tags=[])], "that subscriber has no tags"),
    ([person(tags=["req-county-47125"])], "that subscriber has no note- tag"),
    ([person(tags=["note-zoning", "req-probe"])], "already has req-probe"),
])
def test_refusals_post_and_change_nothing(capsys, subs, text):
    http = FakeButtondown(subs)
    code, out, err, _s, _a = run(http, capsys)
    assert code == 1 and text in err and "nothing was" in err and "changed" in err
    assert out == ("" if not subs else MATCHED)
    assert http.form_posts == [] and http.calls("PATCH") == []


# national/tag-probe-exact-match: Nov 29, a team inbox typed, the tags of its "+digest1" variant shown
PLUS = "probe.person+digest1@example.com"
PLUS_SUB = "sub_0002"


def plus_person(tags=("req-county-41047", "req-place-4164900", "req-sdu-4110820")):
    return person(tags=tags, email=PLUS, id_=PLUS_SUB, meta={})


@pytest.mark.parametrize("argv", [[], ["--dry-run"], ["--restore-tags", "note-zoning"]])
def test_a_plus_variant_alone_is_refused_in_every_mode(capsys, argv):
    http = FakeButtondown([plus_person()], listing="plus", by_email=plus_person())
    code, out, err, _s, asked = run(http, capsys, argv)
    assert code == 1 and out == "" and asked == []
    assert "Buttondown's listing returned no subscriber with exactly that address (a +tag variant" in err
    assert "nothing was posted or changed" in err
    assert http.form_posts == [] and http.calls("PATCH") == [] and http.calls("GET", "/subscribers/{id}") == []


def test_a_listing_that_answers_only_the_plus_variant_is_refused(capsys):
    http = FakeButtondown([person(), plus_person()], listing="plus_only")
    code, out, err, _s, _a = run(http, capsys, ["--dry-run"])
    assert code == 1 and out == "" and "exactly that address" in err and http.calls("GET", "/subscribers/{id}") == []


@pytest.mark.parametrize("listing", ["exact", "plus", "ignore"])
def test_the_exact_match_is_picked_beside_a_plus_variant_but_never_posted(capsys, listing):
    # GET by address would answer the +variant (the suspicion); the probe never asks it and picks the exact row, but
    # the form could land on the variant, so it refuses to post (national/tag-probe/form-resolves-variant)
    http = FakeButtondown([plus_person(), person()], listing=listing, by_email=plus_person(), page_size=1)
    code, out, err, _s, asked = run(http, capsys)
    assert code == 1 and out == MATCHED and asked == []
    assert "1 other subscriber shares that inbox" in err and "nothing was posted or changed" in err
    ids = {urlsplit(r[1]).path.rsplit("/", 1)[-1] for r in http.calls("GET", "/subscribers/{id}")}
    assert ids == {SUB}                                       # every read by the exact match's id
    assert http.form_posts == [] and http.calls("PATCH") == []


def test_restore_tags_beside_a_plus_variant_writes_only_the_exact_row(capsys):
    http = FakeButtondown([plus_person(), person(tags=["req-probe"])], listing="plus", page_size=1)
    code, out, _err, _s, _a = run(http, capsys, ["--restore-tags", ",".join(TAGS)], answers=("yes",))
    assert code == 0 and "RESTORED" in out and http.form_posts == []
    assert [urlsplit(r[1]).path for r in http.calls("PATCH")] == [f"/v1/subscribers/{SUB}"]
    assert set(http.subs[SUB]["tags"]) == set(TAGS) and http.subs[PLUS_SUB]["tags"] == list(plus_person()["tags"])
    assert all("email_address=" in urlsplit(r[1]).query for r in http.calls("GET", "/subscribers"))   # no full list


def test_two_exact_matches_are_refused(capsys):
    twin = person(id_="sub_0003", email="probe.person@EXAMPLE.com")      # the domain's case does not count
    http = FakeButtondown([person(), twin], listing="ignore")
    code, out, err, _s, asked = run(http, capsys)
    assert code == 1 and out == "" and asked == []
    assert "2 subscribers have exactly that address" in err and "nothing was posted or changed" in err
    assert http.form_posts == [] and http.calls("PATCH") == []


def test_another_case_in_the_local_part_is_not_a_match(capsys):
    http = FakeButtondown([person(email="Probe.Person@example.com")], listing="ignore")
    code, _out, err, _s, _a = run(http, capsys, ["--dry-run"])
    assert code == 1 and "exactly that address" in err


def test_a_read_by_id_answering_another_address_is_refused(capsys):
    http = FakeButtondown([person()], faults={("GET", "/subscribers/{id}"): [Resp(200, person(email=PLUS))]})
    code, out, err, _s, _a = run(http, capsys)
    assert code == 1 and out == ""
    assert err == "error: could not read the matched subscriber (nothing was posted or changed)\n"
    assert http.form_posts == []


def test_a_reread_after_the_post_answering_another_address_still_ends_closed(capsys):
    http = FakeButtondown([person()], form="replaces",
                          faults={("GET", "/subscribers/{id}"): [None] + [Resp(200, person(email=PLUS))] * 20})
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 3 and "could not read the subscriber after the post" in out and "RESTORE FAILED" in out
    assert http.subs[SUB]["tags"] == TAGS                    # the restore PATCH went to the exact match's id


def test_a_patch_echo_with_another_address_is_not_a_restore(capsys):
    http = FakeButtondown([person()], form="replaces",
                          patch_fault=Resp(200, {**person(email=PLUS), "tags": TAGS}))
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 3 and "RESTORE FAILED (could not write the tags)" in out


@pytest.mark.parametrize("said, typed, same", [
    ("a.b@example.com", "a.b@example.com", True),
    ("a.b@EXAMPLE.com", "a.b@example.com", True),
    ("a.b+x@example.com", "a.b@example.com", False),
    ("a.b@example.com", "a.b+x@example.com", False),
    ("A.b@example.com", "a.b@example.com", False),
    (" a.b@example.com", "a.b@example.com", False),
    ("a.b@example.com.evil", "a.b@example.com", False),
    (None, "a.b@example.com", False),
    ("a@b@example.com", "a@b@example.com", False),
    ("a.b@exampl\u212a.com", "a.b@examplk.com", False),   # Kelvin sign is not "k"
])
def test_same_address(said, typed, same):
    assert tp.same_address(said, typed) is same


@pytest.mark.parametrize("address, shown", [
    ("team@example.test", "tea***@example.test (no + part)"),
    ("team+x@Example.test", "tea***@example.test (has a + part)"),
    ("ab@example.com", "a***@example.com (no + part)"),
    ("a@example.com", "***@example.com (no + part)"),
])
def test_mask_never_shows_the_whole_local_part(address, shown):
    assert tp.mask(address) == shown


def test_one_hidden_entry_per_run(capsys):
    http = FakeButtondown([person()])
    prompts = []
    code = tp.main(["--dry-run"], env={tp.KEY_ENV: KEY}, opener=http, ask=lambda p: prompts.append(p) or ADDR,
                   confirm=lambda _t: "yes", sleep=lambda _s: None, monotonic=lambda: 1000.0)
    capsys.readouterr()
    assert code == 0 and len(prompts) == 1 and "shown masked" in prompts[0]


def test_a_lookup_answering_another_subscriber_is_refused(capsys):
    other = person(email="someone.else@example.com")
    http = FakeButtondown([other], listing="ignore")
    code, out, err, _s, _a = run(http, capsys)
    assert code == 1 and out == "" and "exactly that address" in err
    assert http.form_posts == []


def test_no_unless_yes(capsys):
    http = FakeButtondown([person()])
    code, out, _err, _s, asked = run(http, capsys, answers=("y",))
    assert code == 0 and "stopped: nothing was posted or changed" in out
    # what Brian sees before the "yes": the masked match and the tags
    assert out.startswith(MATCHED + "subscriber found: confirmed, 3 tags (note-ward-3, note-zoning, req-county-47125; "
                          "req-probe: absent)\n")
    assert len(asked) == 1
    assert http.form_posts == [] and http.calls("PATCH") == []


def test_dry_run_reads_only(capsys):
    http = FakeButtondown([person()])
    code, out, _err, _s, asked = run(http, capsys, ["--dry-run"])
    assert code == 0 and "dry run: nothing was posted or changed" in out and asked == []
    assert "3 tags (note-ward-3, note-zoning, req-county-47125; req-probe: absent)" in out
    assert "metadata keys: 1" in out and out.startswith(MATCHED)
    assert http.form_posts == [] and [r[0] for r in http.requests] == ["GET", "GET", "GET"]
    lookup, read, full = http.requests[0][1], http.requests[1][1], http.requests[2][1]
    assert urlsplit(lookup).path == "/v1/subscribers" and parse_qs(urlsplit(lookup).query)["email_address"] == [ADDR]
    assert urlsplit(read).path == f"/v1/subscribers/{SUB}"
    assert urlsplit(full).path == "/v1/subscribers" and urlsplit(full).query == ""      # the variant check, unfiltered
    assert tp.AFTER_POST not in out                           # nothing was posted


def test_restore_tags_sets_exactly_the_list_and_rereads(capsys):
    http = FakeButtondown([person(tags=["req-probe"])])
    code, out, _err, _s, asked = run(http, capsys, ["--restore-tags", "note-zoning, note-ward-3,req-county-47125"],
                                     answers=("yes",))
    assert code == 0, out
    assert "RESTORED (tags set to the 3 given: note-ward-3, note-zoning, req-county-47125)" in out
    assert set(http.subs[SUB]["tags"]) == set(TAGS) and http.form_posts == []
    assert len(asked) == 1 and "1 tags now" in asked[0]
    assert out.startswith(MATCHED + "now: 1 tags (req-probe; req-probe: present)\n")
    assert [r[0] for r in http.requests] == ["GET", "GET", "PATCH", "GET"]


def test_restore_tags_works_for_an_unconfirmed_subscriber_but_says_so(capsys):
    http = FakeButtondown([person(tags=["req-probe"], type_="unactivated")])
    code, out, _err, _s, _a = run(http, capsys, ["--restore-tags", "note-zoning"], answers=("yes",))
    assert code == 3 and "RESTORED" in out and tp.TYPE_FIX in out


@pytest.mark.parametrize("raw", ["", "note-a,,note-b", "Note-A", "note a", "note-a;rm"])
def test_restore_tags_refuses_bad_names(capsys, raw):
    http = FakeButtondown([person()])
    code, _out, err, _s, _a = run(http, capsys, ["--restore-tags", raw])
    assert code == 2 and "--restore-tags takes tag names" in err and http.calls("PATCH") == []


def test_restore_tags_failure_prints_the_fix(capsys):
    http = FakeButtondown([person(tags=["req-probe"])], patch_ignores=True)
    code, out, _err, _s, _a = run(http, capsys, ["--restore-tags", "note-zoning"], answers=("yes",))
    assert code == 3 and "RESTORE FAILED (a fresh read shows other tags)" in out and "--restore-tags" in out


def test_restore_tags_and_dry_run_do_not_mix(capsys):
    with pytest.raises(SystemExit):
        tp.main(["--dry-run", "--restore-tags", "note-a"], env={tp.KEY_ENV: KEY}, ask=lambda _p: ADDR)


@pytest.mark.parametrize("address", ["not-an-address", "a/b@example.com", "a..b@example.com", "x@y",
                                     "a@b.com\r\nHost: evil", "a%40b@example.com"])
def test_bad_addresses_are_refused_before_any_request(capsys, address):
    http = FakeButtondown([person()])
    code = tp.main([], env={tp.KEY_ENV: KEY}, opener=http, ask=lambda _p: address, confirm=lambda _t: "yes",
                   sleep=lambda _s: None)
    cap = capsys.readouterr()
    assert code == 2 and http.requests == [] and http.form_posts == []
    assert address not in cap.out + cap.err


def test_needs_key(capsys):
    def no_request(*_a, **_k):
        raise AssertionError("a request without a key")
    for env, typed in (({}, ""), ({}, "short"), ({tp.KEY_ENV: "short"}, KEY)):
        prompts = []
        code = tp.main([], env=env, opener=no_request, ask=lambda _p: ADDR,
                       ask_key=lambda p, typed=typed: prompts.append(p) or typed)
        assert code == 2 and len(prompts) == (0 if env else 1)
    cap = capsys.readouterr()
    assert "short" not in cap.out + cap.err and "or type it when asked (nothing was sent)" in cap.err


def test_a_key_typed_hidden_is_used_when_the_environment_has_none(capsys):
    http = FakeButtondown([person()])
    prompts = []
    code = tp.main(["--dry-run"], env={}, opener=http, ask=lambda _p: ADDR, confirm=lambda _t: "",
                   sleep=lambda _s: None, monotonic=lambda: 1000.0, ask_key=lambda p: prompts.append(p) or KEY)
    cap = capsys.readouterr()
    no_address_in(cap.out + cap.err)
    assert code == 0 and "dry run: nothing was posted or changed" in cap.out
    assert prompts == ["Buttondown API key (typed hidden, never shown or saved): "]
    assert all(r[2].get("authorization") == f"Token {KEY}" for r in http.requests)


@pytest.mark.parametrize("fault, text", [
    (Resp(401, {"detail": ADDR}), "Buttondown refused the key (check it)"),
    (OSError("reset " + ADDR + " " + KEY), "could not look the address up in Buttondown"),
])
def test_lookup_errors_are_fixed_text(capsys, fault, text):
    http = FakeButtondown([person()], faults={("GET", "/subscribers"): [fault]})
    code, out, err, _s, _a = run(http, capsys)
    assert code == 1 and out == "" and err == f"error: {text}\n"


def test_a_lookup_rate_limit_is_waited_out_then_gives_up(capsys):
    limited = Resp(429, {}, headers={"Retry-After": "30"})
    http = FakeButtondown([person()], faults={("GET", "/subscribers"): [limited] * tp.RATE_TRIES})
    code, out, err, sleeps, _a = run(http, capsys)
    assert code == 1 and out == "" and err == "error: Buttondown asked to slow down; try again in a minute\n"
    assert sleeps.count(30.0) == tp.RATE_TRIES - 1


def test_form_post_refuses_a_foreign_host(monkeypatch):
    seen = []

    class Opener:
        def open(self, req, timeout=None):
            seen.append(req)
            raise AssertionError("the post left the pinned host")
    for url in ("https://evil.example/api/emails/embed-subscribe/daylight",
                "http://buttondown.com/api/emails/embed-subscribe/daylight",
                "https://buttondown.com/api/emails/embed-subscribe/other"):
        monkeypatch.setattr(tp, "FORM_URL", url)
        with pytest.raises(tp.ProviderError, match="off the pinned host"):
            tp.post_form(Opener(), ADDR)
    assert seen == []


def test_the_form_post_follows_no_redirect_and_uses_the_adapter_opener():
    od = tp.make_opener()
    assert not any(isinstance(h, (urllib.request.HTTPRedirectHandler, urllib.request.ProxyHandler))
                   for h in od.handlers)
    http = FakeButtondown([person()])
    assert tp.post_form(http, ADDR) == (302, "/daylight")    # the 302 comes back as is; first segment only
    assert http.requests == [] and len(http.form_posts) == 1


def test_connection_failure_of_the_post_is_fixed_text_and_still_checked(capsys):
    class Breaks(FakeButtondown):
        def open(self, req, timeout=None):
            if urlsplit(req.full_url).netloc == "buttondown.com":
                raise OSError("reset " + ADDR)
            return super().open(req, timeout)
    http = Breaks([person()])
    code, out, _err, _s, _a = run(http, capsys, answers=("yes", "no"))
    assert code == 0 and "form post (server-side): the connection failed" in out and "does not answer R-A" in out
    assert verdicts(out) == [V("NO-CHANGE")]


def test_nothing_written_to_disk(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    writes = []

    def guard(real):
        def opener(file, mode="r", *a, **k):
            if any(c in mode for c in "wax+"):
                writes.append(str(file))
                raise AssertionError("main() opened a file for writing")
            return real(file, mode, *a, **k)
        return opener

    def os_guard(path, flags, *a, **k):
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC):
            writes.append(str(path))
            raise AssertionError("main() opened a file for writing")
        return real_os_open(path, flags, *a, **k)

    real_os_open = os.open
    monkeypatch.setattr(builtins, "open", guard(builtins.open))
    monkeypatch.setattr(io, "open", guard(io.open))
    monkeypatch.setattr(os, "open", os_guard)
    http = FakeButtondown([person()], form="replaces")
    code, out, _err, _s, _a = run(http, capsys)
    monkeypatch.undo()
    assert code == 0 and writes == [] and list(tmp_path.iterdir()) == []
    assert "RESTORED" in out


def test_help_says_once_brians_pc_live_and_restore(capsys):
    with pytest.raises(SystemExit):
        tp.main(["--help"])
    out = " ".join(capsys.readouterr().out.split())
    for s in ("ONCE on Brian's PC", "LIVE daylight newsletter", "ONE team address", "tag=req-probe", "server-side",
              "restores the original tags", "--dry-run", "--restore-tags", "typed hidden, once per run",
              "exactly that address", "shown masked", tp.KEY_STEP,
              "Remove-Item Env:BUTTONDOWN_API_KEY"):
        assert s in out
    assert "BUTTONDOWN_API_KEY=" not in out


def test_docstring_steps_never_put_the_key_on_a_command_line():
    doc = tp.__doc__
    assert "BUTTONDOWN_API_KEY=" not in doc
    for step in (tp.KEY_STEP, "python -I tools\\national\\tag_probe.py --dry-run", "Remove-Item Env:BUTTONDOWN_API_KEY"):
        assert step in doc


def test_verdict_table():
    assert tp.verdict(["a"], ["a"]) == "NO-CHANGE"
    assert tp.verdict(["a"], ["a", "req-probe"]) == "ADDS"
    assert tp.verdict(["a", "b"], ["b", "req-probe"]) == "REPLACES"
    assert tp.verdict(["a"], ["req-probe"]) == "REPLACES"
    assert tp.verdict(["a"], ["a", "req-probe", "c"]) == "UNCLEAR"
    assert tp.verdict(["a"], []) == "UNCLEAR"


def test_zero_match_message_wording_and_never_prints_the_address(capsys):
    code, out, err, _s, _a = run(FakeButtondown([]), capsys)
    assert code == 1 and out == ""
    assert "Buttondown's listing returned no subscriber with exactly that address" in err
    assert "check the spelling and capitals, or look in Buttondown > Subscribers" in err
    assert "nothing was posted or changed" in err
    assert ADDR not in err and ADDR.split("@")[0] not in err


# national/tag-probe/form-resolves-variant: the form may land on another record of the same inbox
VARIANTS = [("probe.person+digest1@example.com", ADDR), ("Probe.Person@example.com", ADDR),
            ("probeperson@gmail.com", GMAIL_ADDR),
            ("probe.person+x@googlemail.com", GMAIL_ADDR)]


def variant(email):
    return person(tags=["note-transit"], email=email, id_="sub_0009", meta={})


@pytest.mark.parametrize("email, typed", VARIANTS)
@pytest.mark.parametrize("argv", [[], ["--dry-run"]])
def test_a_variant_of_the_inbox_is_refused_before_any_post(capsys, email, typed, argv):
    http = FakeButtondown([person(email=typed), variant(email)], form="replaces", form_lands="variant")
    code, out, err, _s, asked = run(http, capsys, argv, address=typed)
    assert code == 1 and asked == [] and out.startswith("matched exactly one subscriber: pro***@")
    assert ("1 other subscriber shares that inbox (the same address apart from a + part, capitals or Gmail dots)"
            in err) and "nothing was posted or changed" in err
    assert email.split("@")[0] not in out + err
    assert http.form_posts == [] and http.calls("PATCH") == []
    assert http.subs["sub_0009"]["tags"] == ["note-transit"]
    assert tp.AFTER_POST not in out


def test_the_variant_fake_shows_what_the_check_prevents(capsys, monkeypatch):
    # without the check the post lands on the variant: its note- tag is replaced while the exact row reads NO-CHANGE
    monkeypatch.setattr(tp.ProbeButtondown, "variants", lambda self, exact_id: 0)
    http = FakeButtondown([person(), variant("probe.person+digest1@example.com")], form="replaces",
                          form_lands="variant")
    code, out, _err, _s, _a = run(http, capsys, answers=("yes", "no"))
    assert code == 0 and verdicts(out) == [V("NO-CHANGE")] and len(http.form_posts) == 1
    assert http.subs["sub_0009"]["tags"] == ["req-probe"]       # silently replaced: why the probe now refuses


def test_two_variants_are_counted_never_named(capsys):
    http = FakeButtondown([person(), variant("probe.person+a@example.com"),
                           {**variant("PROBE.person@example.com"), "id": "sub_0010"}], listing="exact")
    code, _out, err, _s, _a = run(http, capsys)
    assert code == 1 and "2 other subscribers share that inbox" in err and http.form_posts == []


def test_another_domain_is_not_a_variant(capsys):
    http = FakeButtondown([person(), variant("probe.person@example.org"), variant("probeperson@example.com")])
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 0 and "RESTORED" in out


@pytest.mark.parametrize("page", [{"results": [], "next": None, "count": 0},
                                  {"results": [{"id": "sub_0001"}], "next": None, "count": 1},
                                  {"results": ["x"], "next": None, "count": 1}])
def test_a_full_listing_that_cannot_vouch_is_refused(capsys, page):
    http = FakeButtondown([person()], faults={("GET", "/subscribers"): [None, Resp(200, page)]})
    code, out, err, _s, asked = run(http, capsys)
    assert code == 1 and asked == [] and out == MATCHED
    assert err == ("error: could not list the subscribers to check for variants of that inbox "
                   "(nothing was posted or changed)\n")
    assert http.form_posts == [] and http.calls("PATCH") == []


def test_a_full_listing_rate_limit_is_waited_out(capsys):
    limited = Resp(429, {}, headers={"Retry-After": "11"})
    http = FakeButtondown([person()], form="adds", faults={("GET", "/subscribers"): [None, limited]})
    code, out, _err, sleeps, _a = run(http, capsys)
    assert code == 0 and "RESTORED" in out and 11.0 in sleeps


@pytest.mark.parametrize("address, bare_form", [
    ("A.B+x@GMail.com", "ab@gmail.com"),
    ("a.b@googlemail.com", "ab@gmail.com"),
    ("A.B+x+y@Example.test", "a.b@example.test"),
    ("team@example.test", "team@example.test"),
    ("+x@example.test", "@example.test"),
])
def test_bare(address, bare_form):
    assert tp.bare(address) == bare_form


# national/tag-probe-hidden-typo: only the team inboxes (by hash), refused before any request
@pytest.mark.parametrize("argv", [[], ["--dry-run"], ["--restore-tags", "note-a"]])
@pytest.mark.parametrize("address", ["probe.persn@example.com", "probe.person@example.org", "team@example.test"])
def test_an_address_off_the_allowlist_is_refused_before_any_request(capsys, argv, address):
    http = FakeButtondown([person(email=address)], listing="ignore")
    code, out, err, _s, asked = run(http, capsys, argv, address=address)
    assert code == 2 and out == "" and asked == []
    assert err == ("error: that address is not one of the team inboxes this probe may use; check it for a typo "
                   "(nothing was sent)\n")
    assert http.requests == [] and http.form_posts == []


@pytest.mark.parametrize("address", ["Probe.Person+anything@EXAMPLE.com", "probeperson+z@googlemail.com",
                                     "p.r.o.b.e.person@gmail.com"])
def test_the_allowlist_compares_the_bare_form(address):
    assert tp.team_inbox(address)


def test_the_real_allowlist_is_three_hashes_and_no_address():
    assert len(REAL_TEAM) == 3 and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in REAL_TEAM)
    assert sha(ADDR) not in REAL_TEAM and sha("team@example.test") not in REAL_TEAM
    assert "@" not in "".join(REAL_TEAM)


# national/tag-probe/restore-ctrl-c-gap: Ctrl-C or an error while the restore settles or is checked
@pytest.mark.parametrize("boom, why", [(KeyboardInterrupt(), "interrupted"),
                                       (RuntimeError("x " + ADDR), "an unexpected error")])
def test_an_interrupt_while_the_restore_settles_is_restore_failed(capsys, boom, why):
    http = FakeButtondown([person()], form="replaces")

    def sleep(s):
        if http.calls("PATCH"):
            raise boom
    code = tp.main([], env={tp.KEY_ENV: KEY}, opener=http, ask=lambda _p: ADDR, confirm=lambda _t: "yes",
                   sleep=sleep, monotonic=lambda: 1000.0)
    out = capsys.readouterr().out
    no_address_in(out)
    assert code == 3 and "RESTORE FAILED (" in out and why in out and "RESTORED" not in out
    assert out.count(FIX_CMD) == 1 and out.index("RESTORE FAILED") < out.index(FIX_CMD) < out.index(tp.AFTER_POST)


def test_an_interrupt_anywhere_in_the_restore_check_is_restore_failed(capsys, monkeypatch):
    def broken(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(tp, "_restore_and_check", broken)
    http = FakeButtondown([person()], form="replaces")
    code, out, _err, _s, _a = run(http, capsys)
    assert code == 3 and "RESTORE FAILED (interrupted)" in out and out.count(FIX_CMD) == 1
    assert out.index("RESTORE FAILED") < out.index(FIX_CMD) < out.index(tp.AFTER_POST)


def test_the_after_post_line_follows_a_refused_post_too(capsys):
    http = FakeButtondown([person()], form="none", form_status=400, location=None)
    code, out, _err, _s, _a = run(http, capsys, answers=("yes", "no"))
    assert code == 0 and tp.AFTER_POST in out and FIX_CMD in out


# national/tag-probe-pick: no address typed, the probe picks the one team inbox that qualifies
GMAIL_SUB = "sub_0005"
OTHER = "someone.else@example.org"                     # not a team inbox: never in the table


def gmail_person(tags=TAGS, **kw):
    return person(tags=tags, email=GMAIL_ADDR, id_=GMAIL_SUB, **kw)


def picked(http, capsys, argv=("--pick",), answers=("yes", "yes")):
    """A pick run: with --pick no address prompt at all; the masked table, never an address."""
    code, out, err, sleeps, asked = run(http, capsys, argv, answers=answers, address=None)
    assert "probe.person" not in out + err and "someone.else" not in out + err
    return code, out, err, sleeps, asked


def table(out):
    return [ln for ln in out.splitlines() if re.match(r"  \d+\. ", ln)]


def first_by_hash():
    return min((sha(ADDR), SUB), (sha(GMAIL_ADDR), GMAIL_SUB))


def test_pick_one_qualifying_row_is_used_through_the_exact_path(capsys):
    http = FakeButtondown([person(), person(email=OTHER, id_="sub_0007")])
    code, out, err, _s, asked = picked(http, capsys, ("--dry-run", "--pick"))
    assert code == 0, err
    assert table(out) == [f"  1. {MASKED}: exact rows 1, variants 0, note- tag yes (tags read by id), type regular "
                          "-> qualifies"]
    assert out.startswith("team inbox rows in Buttondown (1, in a fixed order):\n")
    assert "picked row 1: the only one that qualifies\n" + MATCHED in out
    assert "dry run: nothing was posted or changed" in out and asked == []
    # the pick's one unfiltered listing and its read by id of the team row (the other row is not read), then the
    # exact path: filtered lookup, read by id, unfiltered variant check
    paths = [(urlsplit(r[1]).path, urlsplit(r[1]).query) for r in http.requests]
    assert paths == [("/v1/subscribers", ""), (f"/v1/subscribers/{SUB}", ""),
                     ("/v1/subscribers", f"email_address={ADDR.replace('@', '%40')}"),
                     (f"/v1/subscribers/{SUB}", ""), ("/v1/subscribers", "")]
    assert http.form_posts == [] and http.calls("PATCH") == []


def test_pick_is_the_default_when_the_address_prompt_is_left_empty(capsys):
    http = FakeButtondown([person()], form="adds")
    code, out, err, _s, asked = run(http, capsys, address="")
    assert code == 0, err
    assert "picked row 1: the only one that qualifies" in out and "RESTORED" in out
    assert len(asked) == 1 and "Post the live form once" in asked[0]       # the same typed "yes" before the post
    (_m, fields, _h, _t), = http.form_posts
    assert fields == [("email", ADDR), ("tag", "req-probe")]
    assert http.subs[SUB]["tags"] == TAGS


def test_pick_still_needs_yes_before_posting(capsys):
    http = FakeButtondown([person()])
    code, out, _err, _s, asked = picked(http, capsys, answers=("no",))
    assert code == 0 and "stopped: nothing was posted or changed" in out and len(asked) == 1
    assert out.index("picked row 1") < out.index(MATCHED) < out.index("subscriber found: confirmed")
    assert http.form_posts == [] and http.calls("PATCH") == []


def test_pick_one_of_two_rows_qualifies(capsys):
    http = FakeButtondown([person(), gmail_person(tags=["req-county-47125"])])
    code, out, err, _s, _a = picked(http, capsys, ("--dry-run", "--pick"))
    assert code == 0, err
    rows = table(out)
    assert len(rows) == 2 and sum(r.endswith("-> qualifies") for r in rows) == 1
    assert any("pro***@gmail.com (no + part)" in r and "does not qualify (no note- tag)" in r for r in rows)
    assert "the only one that qualifies" in out and MATCHED in out


def test_pick_several_qualifying_uses_the_first_by_hash_and_says_so(capsys):
    http = FakeButtondown([gmail_person(), person()], form="adds")
    code, out, err, _s, _a = picked(http, capsys)
    assert code == 0, err
    first_hash, first_id = first_by_hash()
    rows = table(out)
    assert len(rows) == 2 and all(r.endswith("-> qualifies") for r in rows)
    assert "picked row 1: 2 rows qualify, so the first in the fixed order (sorted by hash) is used" in out
    want = ADDR if first_id == SUB else GMAIL_ADDR
    assert f"matched exactly one subscriber: {tp.mask(want)}" in out
    (_m, fields, _h, _t), = http.form_posts
    assert fields[0] == ("email", want)
    assert [urlsplit(r[1]).path for r in http.calls("PATCH")] == [f"/v1/subscribers/{first_id}"]


def test_pick_order_is_fixed_whatever_the_listing_order(capsys):
    outs = []
    for subs in ([gmail_person(), person()], [person(), gmail_person()]):
        code, out, _err, _s, _a = picked(FakeButtondown(subs), capsys, ("--dry-run", "--pick"))
        assert code == 0
        outs.append(out)
    assert outs[0] == outs[1]


@pytest.mark.parametrize("subs, why", [
    ([person(), variant("probe.person+digest1@example.com")], "1 variant"),
    ([plus_person()], "no note- tag"),
    ([person(tags=["req-county-47125"])], "no note- tag"),
    ([person(type_="unactivated")], "type not regular"),
    ([person(tags=["note-zoning", "req-probe"])], "already has req-probe"),
    ([person(), {**person(email="probe.person@EXAMPLE.com"), "id": "sub_0003"}], "2 exact rows"),
])
def test_pick_refuses_when_nothing_qualifies(capsys, subs, why):
    http = FakeButtondown(subs, form="replaces", form_lands="variant")
    code, out, err, _s, asked = picked(http, capsys)
    assert code == 1 and asked == []
    rows = table(out)
    assert rows and not any(r.endswith("-> qualifies") for r in rows) and any(why in r for r in rows)
    assert "no team inbox row qualifies" in err and "nothing was posted or changed" in err
    # nothing posted, nothing changed, nothing read beyond the one listing and each team row by id
    assert {r[0] for r in http.requests} == {"GET"} and urlsplit(http.requests[0][1]).query == ""
    assert sorted(urlsplit(r[1]).path for r in http.requests[1:]) == sorted(f"/v1/subscribers/{x['id']}" for x in subs)
    assert http.form_posts == [] and http.calls("PATCH") == []
    assert "picked" not in out and "matched" not in out


def test_the_first_team_inbox_case_is_refused_with_both_reasons(capsys):
    # the Nov 29 case: the inbox's only row is its "+digest1" variant beside the exact row without a note- tag
    http = FakeButtondown([person(tags=["req-county-47125"]), plus_person()])
    code, out, err, _s, _a = picked(http, capsys, ("--dry-run", "--pick"))
    assert code == 1 and "no team inbox row qualifies" in err
    rows = table(out)
    assert len(rows) == 2 and all("1 variant" in r and "no note- tag" in r for r in rows)
    assert any("has a + part" in r for r in rows) and any("(no + part)" in r for r in rows)


def test_pick_with_no_team_row_refuses(capsys):
    http = FakeButtondown([person(email=OTHER)])
    code, out, err, _s, _a = picked(http, capsys)
    assert code == 1 and out == "" and "shows no row at a team inbox" in err and "nothing was posted" in err
    assert http.form_posts == [] and len(http.requests) == 1


@pytest.mark.parametrize("fault, text", [
    (Resp(401, {"detail": ADDR}), "Buttondown refused the key (check it)"),
    (OSError("reset " + ADDR + " " + KEY), "could not list the subscribers to pick a team inbox"),
    (Resp(200, {"results": [{"id": "sub_0001"}], "next": None, "count": 1}),
     "could not list the subscribers to pick a team inbox"),
])
def test_pick_listing_errors_are_fixed_text(capsys, fault, text):
    http = FakeButtondown([person()], faults={("GET", "/subscribers"): [fault]})
    code, out, err, _s, _a = picked(http, capsys)
    assert code == 1 and out == "" and err == f"error: {text} (nothing was posted or changed)\n"
    assert http.form_posts == []


@pytest.mark.parametrize("argv, address", [(["--pick", "--restore-tags", "note-a"], None),
                                           (["--restore-tags", "note-a"], "")])
def test_restore_tags_never_picks(capsys, argv, address):
    http = FakeButtondown([person()])
    code, out, err, _s, _a = run(http, capsys, argv, address=address)
    assert code == 2 and out == "" and "--restore-tags needs the address typed" in err
    assert http.requests == [] and http.form_posts == []


def test_the_real_run_shows_the_dry_runs_preview_before_the_yes(capsys):
    # the launcher runs only --pick (the key typed once): everything a dry run prints, bar its last line, comes first
    subs = [gmail_person(tags=["req-county-47125"]), person()]
    _c, dry, _e, _s, _a = picked(FakeButtondown(subs), capsys, ("--dry-run", "--pick"))
    preview = dry[:dry.index("dry run: nothing was posted or changed")]
    seen = []
    http = FakeButtondown(subs)

    def confirm(text):
        seen.append(capsys.readouterr().out)        # what is on screen when the "yes" is asked
        return "no"
    code = tp.main(["--pick"], env={tp.KEY_ENV: KEY}, opener=http, confirm=confirm, sleep=lambda _s: None,
                   monotonic=lambda: 1000.0)
    no_address_in(seen[0] + capsys.readouterr().out)
    assert code == 0 and len(seen) == 1 and seen[0] == preview
    assert "team inbox rows in Buttondown (2" in preview and "picked row" in preview and MATCHED in preview
    assert "3 tags (note-ward-3, note-zoning, req-county-47125; req-probe: absent)" in preview
    assert http.form_posts == [] and http.calls("PATCH") == []


# national/tag-probe-inspect: --inspect is read-only and tells "tags gone" from "the listing omits tags"
def inspected(http, capsys, argv=("--inspect",)):
    code, out, err, sleeps, asked = run(http, capsys, argv, address=None)      # no address prompt at all
    assert asked == []                                                         # no "yes" asked
    assert out.endswith("read-only: nothing was posted or changed\n")
    assert all(r[0] == "GET" and r[3] is None for r in http.requests)          # only GETs, no body
    assert http.form_posts == [] and http.calls("PATCH") == [] and http.calls("POST") == []
    assert "probe.person" not in out + err and "someone.else" not in out + err
    return code, out, err


def test_inspect_reads_only_and_matches(capsys):
    http = FakeButtondown([person(), person(email=OTHER, id_="sub_0007")])
    code, out, err = inspected(http, capsys)
    assert code == 0, err
    paths = [(urlsplit(r[1]).path, urlsplit(r[1]).query) for r in http.requests]
    assert paths == [("/v1/subscribers", ""), (f"/v1/subscribers/{SUB}", "")]      # the other row is not read
    names = "note-ward-3, note-zoning, req-county-47125"
    assert out.splitlines()[1:] == [
        "listing: 2 rows, 2 with a tags key, 0 not an object",
        "list row keys (first row, names only): creation_date, email_address, id, metadata, tags, type",
        "team inbox rows (1, in a fixed order):",
        f"  1. {MASKED}, type regular",
        f"     list:  tags key yes (list), 3 tags, note- 2, req- 1: {names}",
        f"     by id: tags key yes (list), 3 tags, note- 2, req- 1: {names} -> MATCH",
        "summary: 1 team rows: 1 MATCH, 0 DIFFERENT",
        "read-only: nothing was posted or changed",
    ]
    assert http.subs[SUB] == person()                                            # nothing changed


BLIND_ONE = ("the listing lacks note- tags on 1 team row whose read by id shows them: the morning sender reads tags "
             "from this same listing (sender/buttondown.py subscribers()), so it would not see them there")
SENDER_FAILS = ("the listing has 2 rows whose tags are null or not a list of names: the morning sender "
                "(sender/buttondown.py subscribers()) would fail on this listing")


@pytest.mark.parametrize("list_tags, list_line", [
    ("drop", "tags key no, 0 tags, note- 0, req- 0"),
    ("null", "tags key yes (null, not a list), 0 tags, note- 0, req- 0"),
    ("empty", "tags key yes (list), 0 tags, note- 0, req- 0: none"),       # tonight's live shape
])
def test_inspect_a_listing_without_tags_is_different_from_the_read_by_id(capsys, list_tags, list_line):
    http = FakeButtondown([person(), gmail_person(tags=["req-county-47125"])], list_tags=list_tags)
    code, out, err = inspected(http, capsys)
    assert code == 0, err
    assert out.count(f"     list:  {list_line}\n") == 2
    assert "by id: tags key yes (list), 3 tags, note- 2, req- 1: note-ward-3, note-zoning, req-county-47125 " \
           "-> DIFFERENT" in out
    assert "by id: tags key yes (list), 1 tags, note- 0, req- 1: req-county-47125 -> DIFFERENT" in out
    assert "summary: 2 team rows: 0 MATCH, 2 DIFFERENT" in out
    # the blind-spot line whenever the read by id has note- names the list row lacks: missing, null or empty alike
    # (only the first row has note- tags by id)
    assert BLIND_ONE + "\n" in out
    assert (SENDER_FAILS in out) == (list_tags == "null")
    if list_tags == "drop":
        assert "listing: 2 rows, 0 with a tags key" in out
        assert "list row keys (first row, names only): creation_date, email_address, id, metadata, type\n" in out


def test_inspect_a_list_row_with_fewer_note_tags_is_a_blind_spot_too(capsys):
    http = FakeButtondown([person()])
    real = http.answer

    def answer(method, u, body):
        resp = real(method, u, body)
        if u.path == "/v1/subscribers" and method == "GET":
            return Resp(200, {"results": [person(tags=["note-zoning"])], "next": None, "count": 1})
        return resp
    http.answer = answer
    code, out, _err = inspected(http, capsys)
    assert code == 0 and "-> DIFFERENT" in out and BLIND_ONE in out and "would fail" not in out


def test_inspect_null_tags_on_a_row_outside_the_team_still_warns_of_the_sender(capsys):
    http = FakeButtondown([person(email=OTHER)], list_tags="null")
    code, out, _err = inspected(http, capsys)
    assert code == 0 and "no team inbox row in the listing" in out
    assert "the listing has 1 row whose tags are null or not a list of names: the morning sender" in out


def test_inspect_ctrl_c_during_the_reads_by_id_stops_the_run(capsys):
    http = FakeButtondown([person(), gmail_person()], faults={("GET", "/subscribers/{id}"): [KeyboardInterrupt()]})
    code = tp.main(["--inspect"], env={tp.KEY_ENV: KEY}, opener=http, sleep=lambda _s: None, monotonic=lambda: 1.0)
    cap = capsys.readouterr()
    out = cap.out
    assert code == 1 and cap.err == "error: interrupted (read-only: nothing was posted or changed)\n"
    assert KEY not in out + cap.err
    no_address_in(out)
    assert "summary:" not in out and len([r for r in http.requests if "/subscribers/" in r[1]]) == 1
    assert {r[0] for r in http.requests} == {"GET"}


def test_inspect_tags_really_gone_is_a_match(capsys):
    http = FakeButtondown([person(tags=[])])
    code, out, _err = inspected(http, capsys)
    assert code == 0
    assert out.count("tags key yes (list), 0 tags, note- 0, req- 0: none") == 2 and "-> MATCH" in out
    assert "the listing has no tags key" not in out


def test_inspect_by_id_answering_another_address_is_not_compared(capsys):
    http = FakeButtondown([person()])
    real = http.answer

    def answer(method, u, body):
        resp = real(method, u, body)
        if u.path == f"/v1/subscribers/{SUB}":
            return Resp(200, person(email=OTHER))
        return resp
    http.answer = answer
    code, out, _err = inspected(http, capsys)
    assert code == 0 and "by id: answered another subscriber (not compared)" in out
    assert "summary: 1 team rows: 0 MATCH, 0 DIFFERENT, 1 not compared" in out


def test_inspect_hides_a_tag_name_holding_an_at_and_escapes_odd_names(capsys):
    http = FakeButtondown([person(tags=["note-a", "x" + "@example.net", "Note B"])])
    code, out, _err = inspected(http, capsys)
    assert code == 0 and "(a name with an at sign, not shown)" in out and "'Note B'" in out


@pytest.mark.parametrize("fault, text", [
    (Resp(401, {"detail": ADDR}), "Buttondown refused the key (check it)"),
    (OSError("reset " + ADDR + " " + KEY), "could not list the subscribers"),
])
def test_inspect_listing_errors_are_fixed_text_and_still_read_only(capsys, fault, text):
    http = FakeButtondown([person()], faults={("GET", "/subscribers"): [fault]})
    code, out, err = inspected(http, capsys)
    assert code == 1 and err == f"error: {text}\n"


def test_inspect_with_no_team_row(capsys):
    http = FakeButtondown([person(email=OTHER)])
    code, out, _err = inspected(http, capsys)
    assert code == 0 and "no team inbox row in the listing" in out and len(http.requests) == 1


def test_inspect_does_not_mix_with_the_other_modes(capsys):
    for argv in (["--inspect", "--dry-run"], ["--inspect", "--restore-tags", "note-a"]):
        with pytest.raises(SystemExit):
            tp.main(argv, env={tp.KEY_ENV: KEY}, opener=FakeButtondown([person()]))
        capsys.readouterr()


def test_the_read_only_adapter_refuses_every_write_before_sending():
    http = FakeButtondown([person()])
    bd = tp.ReadOnlyButtondown(KEY, opener=tp.GetOnlyOpener(http), sleep=lambda _s: None, monotonic=lambda: 1.0)
    stamp = "2026-11-18." + "a" * 12 + "." + "b" * 16
    for call in (lambda: bd.set_metadata(SUB, {"note_edition": stamp}, "k" * 32),
                 lambda: bd.send_draft("em0001", [SUB], "k" * 32),
                 lambda: bd.unschedule("em0001", "k" * 32),
                 lambda: bd._send("GET", bd._path("GET", "/subscribers/{id}", id=SUB), "/subscribers/{id}",
                                  body={"tags": []})):
        with pytest.raises(tp.ReadOnlyViolation):
            call()
    assert http.requests == []


def test_the_get_only_opener_refuses_a_post_and_another_host():
    http = FakeButtondown([person()])
    op = tp.GetOnlyOpener(http)
    for req in (urllib.request.Request("https://api.buttondown.com/v1/subscribers/sub_0001", data=b"{}",
                                       method="PATCH"),
                urllib.request.Request(tp.FORM_URL, data=b"email=x", method="POST"),
                urllib.request.Request("https://buttondown.com/v1/subscribers", method="GET")):
        with pytest.raises(tp.ReadOnlyViolation):
            op.open(req)
    assert http.requests == [] and http.form_posts == []


def test_inspect_a_write_attempt_is_never_swallowed(capsys, monkeypatch):
    # if inspect ever tried a write, it would end in the ReadOnlyViolation, not a soft "could not" line
    http = FakeButtondown([person()])
    monkeypatch.setattr(tp.ReadOnlyButtondown, "raw_subscriber",
                        lambda self, sid: self._send("PATCH", self._path("PATCH", "/subscribers/{id}", id=sid),
                                                     "/subscribers/{id}", body={"tags": []}))
    with pytest.raises(tp.ReadOnlyViolation):
        tp.main(["--inspect"], env={tp.KEY_ENV: KEY}, opener=http, sleep=lambda _s: None, monotonic=lambda: 1.0)
    capsys.readouterr()
    assert [r[0] for r in http.requests] == ["GET"]


@pytest.mark.parametrize("list_tags", ["empty", "drop", "null"])
def test_pick_reads_the_tags_by_id_whatever_the_listing_says(capsys, list_tags):
    # tonight's live shape ("empty": tags [] on every list row) and its cousins: the read by id decides
    http = FakeButtondown([person(), gmail_person(tags=["req-county-47125"])], list_tags=list_tags)
    code, out, err, _s, _a = picked(http, capsys, ("--dry-run", "--pick"))
    assert code == 0, err
    rows = table(out)
    assert any(r.endswith(f". {MASKED}: exact rows 1, variants 0, note- tag yes (tags read by id), type regular "
                          "-> qualifies") for r in rows)
    assert any("note- tag no (tags read by id)" in r and "does not qualify (no note- tag)" in r for r in rows)
    assert "the only one that qualifies" in out and MATCHED in out
    assert BLIND_ONE in out and (SENDER_FAILS in out) == (list_tags == "null")
    assert http.form_posts == [] and http.calls("PATCH") == []


def test_pick_never_trusts_note_tags_the_listing_shows_but_the_read_by_id_does_not(capsys):
    http = FakeButtondown([person()])
    real = http.answer

    def answer(method, u, body):
        resp = real(method, u, body)
        if u.path == f"/v1/subscribers/{SUB}":
            return Resp(200, person(tags=["req-county-47125"]))
        return resp
    http.answer = answer
    code, out, err, _s, _a = picked(http, capsys)
    assert code == 1 and "no team inbox row qualifies" in err
    assert table(out) == [f"  1. {MASKED}: exact rows 1, variants 0, note- tag no (tags read by id), type regular "
                          "-> does not qualify (no note- tag)"]
    assert http.form_posts == [] and http.calls("PATCH") == []


@pytest.mark.parametrize("by_id, why", [
    (Resp(200, person(email=OTHER)), "the read by id answered another subscriber"),
    (Resp(200, person(id_="sub_0009")), "the read by id answered another subscriber"),
    (Resp(200, person(email="probe.person+x@example.com")), "the read by id answered another subscriber"),
    (Resp(404, {"detail": "Not found."}), "not found by id"),
    (Resp(500, {"detail": ADDR}), "not read by id"),
    (OSError("reset " + ADDR + " " + KEY), "not read by id"),
    (Resp(200, {**person(), "tags": None}), "the read by id is not the documented shape"),
])
def test_pick_a_row_not_read_by_id_does_not_qualify(capsys, by_id, why):
    http = FakeButtondown([person()], faults={("GET", "/subscribers/{id}"): [by_id]})
    code, out, err, _s, _a = picked(http, capsys)
    assert code == 1 and "no team inbox row qualifies" in err and KEY not in out + err
    assert table(out) == [f"  1. {MASKED}: exact rows 1, variants 0, note- tag unknown ({why}), type unknown "
                          f"-> does not qualify ({why}, type not regular)"]
    assert http.form_posts == [] and http.calls("PATCH") == []


def test_pick_ctrl_c_during_the_reads_by_id_stops_before_anything_changes(capsys):
    http = FakeButtondown([person(), gmail_person()], faults={("GET", "/subscribers/{id}"): [KeyboardInterrupt()]})
    code, out, err, _s, asked = picked(http, capsys)
    assert code == 1 and out == "" and asked == []
    assert err == "error: interrupted (nothing was posted or changed)\n"
    assert len(http.requests) == 2 and http.form_posts == [] and http.calls("PATCH") == []


def test_the_pick_only_reads(capsys, monkeypatch):
    # the picker is the read-only adapter: a write from the pick would end in the ReadOnlyViolation
    http = FakeButtondown([person()])
    monkeypatch.setattr(tp.ReadOnlyButtondown, "raw_subscriber",
                        lambda self, sid: self._send("PATCH", self._path("PATCH", "/subscribers/{id}", id=sid),
                                                     "/subscribers/{id}", body={"tags": []}))
    with pytest.raises(tp.ReadOnlyViolation):
        run(http, capsys, ("--pick",), address=None)
    assert [r[0] for r in http.requests] == ["GET"] and http.form_posts == []


def test_the_pick_opener_refuses_anything_but_a_get(capsys, monkeypatch):
    # the pick is read-only at the transport too: its opener is the GET-only one
    seen = []
    real = tp.ReadOnlyButtondown.__init__

    def spy(self, key, **kw):
        seen.append(kw["opener"])
        real(self, key, **kw)
    monkeypatch.setattr(tp.ReadOnlyButtondown, "__init__", spy)
    http = FakeButtondown([person()])
    picked(http, capsys, ("--dry-run", "--pick"))
    op = seen[0]
    assert isinstance(op, tp.GetOnlyOpener)
    for method, data in (("POST", b"x=1"), ("PATCH", b"{}"), ("GET", b"x=1")):
        req = urllib.request.Request("https://api.buttondown.com/v1/subscribers", data=data, method=method)
        with pytest.raises(tp.ReadOnlyViolation):
            op.open(req)


def test_pick_a_read_by_id_without_tags_is_unknown_and_does_not_qualify(capsys):
    body = person()
    del body["tags"]
    http = FakeButtondown([person()], faults={("GET", "/subscribers/{id}"): [Resp(200, body)]})
    code, out, err, _s, _a = picked(http, capsys)
    why = "no tags in the read by id"
    assert code == 1 and "no team inbox row qualifies" in err
    assert table(out) == [f"  1. {MASKED}: exact rows 1, variants 0, note- tag unknown ({why}), type regular "
                          f"-> does not qualify ({why})"]


def test_pick_type_comes_from_the_read_by_id_only(capsys):
    # the listing says regular, the read by id says unactivated: it does not qualify and prints the read's type
    http = FakeButtondown([person()], faults={("GET", "/subscribers/{id}"): [Resp(200, person(type_="unactivated"))]})
    code, out, err, _s, _a = picked(http, capsys)
    assert code == 1 and "no team inbox row qualifies" in err
    assert table(out) == [f"  1. {MASKED}: exact rows 1, variants 0, note- tag yes (tags read by id), type "
                          "unactivated -> does not qualify (type not regular)"]


def test_pick_a_row_not_read_by_id_prints_type_unknown_never_the_list_rows():
    rows = [{"id": SUB, "email_address": ADDR, "type": "regular", "tags": [*TAGS]}]

    def read(_sid):
        raise OSError("down")
    (item,) = tp.pick_rows(rows, read)
    assert item["type"] == "unknown" and not item["ok"] and item["unread"] == "not read by id"
    assert "type unknown" in tp.pick_line(1, item)
