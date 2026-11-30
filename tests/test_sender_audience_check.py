"""`python -m sender audience-check` (sender/audience.py; sender/listing-tags-empty): read-only, counts only.

No network: the adapter gets the adapter tests' FakeHTTP (whose listing answers `tags: []`, as the live one does) as
its opener, and any socket use fails. Fixture people are made up."""
from __future__ import annotations

import socket

import pytest

import sender.__main__ as main_mod
from sender import audience
from sender import buttondown as bd
from test_morning_sender_buttondown import KEY, FakeHTTP, Resp
from test_morning_sender_deliver import settings, sub


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a test tried to open a real connection")
    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, refuse)


def rows():
    return [sub(1, ["budget"]), sub(2, ["budget", "zoning"], district=7), sub(3, ["contracts"], ward=3,
                                                                           favourite="blue"),
            sub(4, ["budget"], type_="unactivated"), sub(5, [])]


@pytest.fixture()
def http(monkeypatch):
    h = FakeHTTP(rows())
    monkeypatch.setattr(bd, "make_opener", lambda: h)
    monkeypatch.setattr(bd.time_mod, "sleep", lambda _s: None)
    monkeypatch.delenv(bd.KEY_ENV, raising=False)
    return h


def run(capsys, http, env_key=KEY):
    import os
    if env_key is not None:
        os.environ[bd.KEY_ENV] = env_key
    try:
        code = main_mod.main(["audience-check"])
    finally:
        os.environ.pop(bd.KEY_ENV, None)
    cap = capsys.readouterr()
    text = cap.out + cap.err
    for s in rows():                  # never an id, an address, another tag, metadata or the key
        assert s["id"] not in text and s["email_address"] not in text
    for leak in ("@", "sub-", "vip", "favourite", "blue", "192.0.2.10", "made-up fixture person", KEY):
        assert leak not in text, leak
    assert {m for m, *_ in http.requests} <= {"GET"}
    return code, cap.out, cap.err


def test_ok_counts_the_audience_from_the_reads_by_id_with_get_only(capsys, http):
    code, out, _err = run(capsys, http)
    assert code == 0
    assert out.splitlines() == [
        "audience check: read-only (GET only), nothing written and nothing sent",
        "listing rows: 5 (carrying any tag in the listing itself: 0)",
        "gone between the listing and the read by id: 0",
        "rows read by id: 5; confirmed (type regular): 4",
        "confirmed with a note- tag (read by id): 3",
        "per list: note-zoning 1, note-seats 0, note-budget 2, note-contracts 1",
        "with a district: 1; with a ward: 1; distinct shapes (signatures) with a list: 3",
        "RESULT: OK"]
    assert len(http.calls("GET", "/subscribers")) == 3 and len(http.calls("GET", "/subscribers/{id}")) == 5  # 2 a page
    assert http.calls() == http.calls("GET")


def test_no_note_tag_in_any_read_by_id_is_no_tags(capsys, http):
    for r in http.subs.values():
        r["tags"] = ["vip"]
    code, out, _err = run(capsys, http)
    assert code == 2 and out.splitlines()[-1] == "RESULT: NO-TAGS"
    assert "confirmed with a note- tag (read by id): 0" in out


def test_seat_tags_only_is_no_list_tags(capsys, http):
    """receipt/none-due-masks-tag-loss: seat tags arrived and no list tag did; deliver would end "no-list-tags"."""
    for r in http.subs.values():
        r["tags"] = [t for t in r["tags"] if t.startswith(("note-district-", "note-ward-"))] or ["note-ward-1"]
    code, out, _err = run(capsys, http)
    assert code == 2 and out.splitlines()[-1] == "RESULT: NO-LIST-TAGS"
    assert "confirmed with a note- tag (read by id): 4" in out and "note-budget 0" in out


def test_no_confirmed_subscriber_is_empty(capsys, http):
    for r in http.subs.values():
        r["type"] = "unactivated"
    code, out, _err = run(capsys, http)
    assert code == 2 and out.splitlines()[-1] == "RESULT: EMPTY"


@pytest.mark.parametrize("bad", [None, "", "short", "a key with spaces in it okay", KEY + "\nX-Evil: 1"])
def test_a_missing_or_malformed_key_reads_nothing_and_is_never_printed(capsys, http, bad):
    code, _out, err = run(capsys, http, env_key=bad)
    assert code == 2 and http.requests == [] and bd.KEY_ENV in err
    if bad:
        assert bad not in err


def test_a_failed_read_names_the_adapters_step_only(capsys, http):
    http.faults[("GET", "/subscribers/{id}")] = [None, Resp(500, raw=b"jane.roe@example.com sub-0002-secret",
                                                            ctype="text/plain")]
    code, out, _err = run(capsys, http)
    assert code == 1 and out.strip() == "audience check: failed: GET /subscribers/{id}: HTTP 500"


def test_the_check_refuses_a_client_that_can_write():
    lines = []
    writable = bd.Buttondown(KEY, opener=FakeHTTP(rows()))
    assert audience.check(writable, settings(), out=lines.append) == 2 and "not read-only" in lines[0]


def test_the_command_builds_a_read_only_adapter(monkeypatch, http):
    made = []
    real = bd.Buttondown

    def spy(*a, **k):
        made.append(k.get("read_only"))
        return real(*a, **k)
    monkeypatch.setattr(bd, "Buttondown", spy)
    monkeypatch.setenv(bd.KEY_ENV, KEY)
    main_mod.main(["audience-check"])
    assert made == [True]


def _ask_key(monkeypatch, tty: bool, typed: str):
    asked, made = [], []
    real = bd.Buttondown

    def spy(*a, **k):
        made.append((a[0] if a else k.get("key"), k.get("read_only")))
        return real(*a, **k)
    monkeypatch.setattr(bd, "Buttondown", spy)
    monkeypatch.delenv(bd.KEY_ENV, raising=False)
    monkeypatch.setattr(main_mod.sys.stdin, "isatty", lambda: tty, raising=False)
    import getpass
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": asked.append(prompt) or typed)
    return asked, made


def test_ask_key_reads_the_key_typed_hidden_and_never_prints_it(monkeypatch, capsys, http):
    """scripts/pc/check-note-audience.cmd: with --ask-key on a terminal and no variable, the key is typed hidden."""
    asked, made = _ask_key(monkeypatch, True, KEY + "\n")
    main_mod.main(["audience-check", "--ask-key"])
    out, err = capsys.readouterr()
    assert len(asked) == 1 and made == [(KEY, True)] and KEY not in out + err


@pytest.mark.parametrize("argv,tty", [(["audience-check"], True), (["audience-check", "--ask-key"], False)])
def test_no_prompt_without_ask_key_or_off_a_terminal(monkeypatch, capsys, argv, tty):
    asked, made = _ask_key(monkeypatch, tty, KEY)
    assert main_mod.main(argv) == 2 and asked == [] and made == []
    assert bd.KEY_ENV in capsys.readouterr().err


def test_the_pc_launcher_runs_the_read_only_check_with_ask_key():
    from pathlib import Path
    raw = (Path(__file__).resolve().parents[1] / "scripts" / "pc" / "check-note-audience.cmd").read_bytes()
    text = raw.decode("ascii")
    assert "\r\n" in text and "\n" not in text.replace("\r\n", "")
    runs = [ln for ln in text.splitlines() if ln.startswith("\"%LOCALAPPDATA%")]
    assert runs == ['"%LOCALAPPDATA%\\Programs\\Python\\Python312\\python.exe" -m sender audience-check --ask-key']
