"""tools/national/request_report.py (task B12): counts, aliases, ignored ids, no key or email out, no file written,
errors. No network: the Buttondown adapter gets the FakeHTTP opener of the adapter's own tests, and any socket use
fails."""
import builtins
import io
import os
import socket
from collections import Counter

import pytest

import sitegen.national as national
from test_morning_sender_buttondown import FakeHTTP, Resp
from tools.national import counting
from tools.national import request_report as rr

KEY_STEP = ("$env:BUTTONDOWN_API_KEY = [Net.NetworkCredential]::new('', "
            '(Read-Host -AsSecureString "Buttondown key")).Password')

KEY = "bd_secretkey_0123456789abcdef"
KNOWN = {"place-4748000": "place-4748000", "county-47125": "county-47125", "place-1": "place-1",
         "place-1old": "place-1"}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a test tried to open a real connection")
    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, refuse)


def row(n, tags, type_="regular"):
    return {"id": f"sub_{n:04d}", "email_address": f"person{n}@example.com", "type": type_, "tags": tags,
            "metadata": {}, "creation_date": "2026-11-18T10:00:00Z"}


def run(http, capsys, env=None):
    code = rr.main([], env={rr.KEY_ENV: KEY} if env is None else env, opener=http)
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def test_counts_confirmed_only_aliases_once_and_ignores_unknown():
    rows = [row(1, ["req-place-4748000", "note-x"]),
            row(2, ["req-place-4748000", "req-county-47125", "req-place-4748000"]),
            row(3, ["req-place-4748000"], "unactivated"),
            row(4, ["req-bogus", "req-"]),
            row(5, ["req-county-47125", "req-evil-1"]),
            row(6, ["req-place-1", "req-place-1old"]),       # an id and its `also` alias: one request
            row(7, ["req-place-1old"]),
            {"junk": 1}]
    t = rr.count_requests(rows, KNOWN)
    assert dict(t.counts) == {"place-4748000": 2, "county-47125": 2, "place-1": 2}
    assert t.ignored == 3 and t.subscribers == 6 and not t.others


def test_valid_ids_not_in_the_directory_are_counted_in_their_own_section():
    # 13.11: a Not covered yet government has no directory entry; its requests were dropped as unknown before
    rows = [row(1, ["req-place-4164900", "req-place-4748000", "req-place-41649"]),
            row(2, ["req-place-4164900", "req-sdu-4703030"]),
            row(3, ["req-place-4164900"], "unactivated")]
    t = rr.count_requests(rows, KNOWN)
    assert dict(t.counts) == {"place-4748000": 1}
    assert dict(t.others) == {"place-4164900": 2, "sdu-4703030": 1} and t.ignored == 1
    out = rr.render(t, {"place-4748000": "Clarksville"})
    lines = out.splitlines()
    head = lines.index("not in the directory (valid ids with no entry yet):")
    assert lines[head + 1:] == ["    2  place-4164900", "    1  sdu-4703030"]
    assert lines[head - 1] == "    1  place-4748000  Clarksville" and "place-41649\n" not in out


def test_the_report_applies_the_tag_cap_too():
    many = [f"req-place-{4100000 + i:07d}" for i in range(21)]
    t = rr.count_requests([row(1, many + ["req-place-4748000"]), row(2, ["req-place-4748000"])], KNOWN)
    assert dict(t.counts) == {"place-4748000": 1} and not t.others and t.ignored == 22 and t.capped == 1


def test_the_report_caps_distinct_governments_not_tags():
    """us13-counts/tag-stuffing: an entry's `also` id is the same government, so 21 tags naming 20 governments count."""
    others = [f"req-place-{4100000 + i:07d}" for i in range(19)]
    t = rr.count_requests([row(1, others + ["req-place-1", "req-place-1old"])], KNOWN)
    assert dict(t.counts) == {"place-1": 1} and len(t.others) == 19 and t.capped == 0 and t.ignored == 0
    t = rr.count_requests([row(1, others + ["req-place-1", "req-place-1old", "req-place-4748000"])], KNOWN)
    assert not t.counts and not t.others and t.capped == 1 and t.ignored == 22


def test_render_header_and_order():
    t = counting.Tally(counts=Counter({"b": 1, "a": 3}), ignored=2, subscribers=5)
    out = rr.render(t, {"a": "A town"})
    assert "advisory: anyone can tag a known email" in out.splitlines()[0]
    assert f"{rr.IGNORED_LABEL}: 2" in out
    assert out.index("A town") < out.index("  b")
    assert out.splitlines()[-2:] == ["not in the directory (valid ids with no entry yet):", "none"]


def test_through_the_adapter_every_page_regular_only(capsys):
    http = FakeHTTP([row(1, ["req-county-47125"]), row(2, ["req-county-47125", "req-zzz"]),
                     row(3, ["req-county-47125"], "unactivated"), row(4, [])], page_size=2)
    code, out, err = run(http, capsys)
    assert code == 0, err
    assert "confirmed subscribers read: 3" in out and f"{rr.IGNORED_LABEL}: 1" in out
    assert "    2  county-47125  Montgomery County Commission" in out
    assert len(http.calls("GET", "/subscribers")) == 2
    for method, url, headers, _body, _t in http.requests:
        assert method == "GET" and url.startswith("https://api.buttondown.com/v1/subscribers")
        assert "type=" not in url and headers["authorization"] == f"Token {KEY}"


def test_a_short_listing_fails_and_does_not_undercount(capsys):
    # the provider says 9 subscribers but the pages hold 2: the report must fail, never print a smaller count
    short = Resp(200, {"results": [row(1, ["req-county-47125"]), row(2, ["req-county-47125"])], "next": None,
                       "count": 9})
    code, out, err = run(FakeHTTP(faults={("GET", "/subscribers"): [short]}), capsys)
    assert code == 1 and out == ""
    assert err == "error: could not read the subscriber list from Buttondown\n"


@pytest.mark.parametrize("fault, text", [
    (Resp(401, {"detail": "bad token person1@example.com"}), "Buttondown refused the key (check it)"),
    (Resp(500, {"detail": "person1@example.com"}), "could not read the subscriber list from Buttondown"),
    (Resp(429, {}, headers={"Retry-After": "30"}), "Buttondown asked to slow down; try again in a minute"),
    (Resp(200, raw=b"<html>person1@example.com</html>", ctype="text/html"),
     "could not read the subscriber list from Buttondown"),
    (Resp(200, {"results": [], "next": "https://api.buttondown.com:abc/v1/subscribers?page=2", "count": 0}),
     "could not read the subscriber list from Buttondown"),
    (Resp(200, {"results": [], "next": "https://evil.example/v1/subscribers?page=2", "count": 0}),
     "could not read the subscriber list from Buttondown"),
    (OSError("connection reset to person1@example.com " + KEY), "could not read the subscriber list from Buttondown"),
])
def test_adapter_errors_exit_1_with_fixed_text(capsys, fault, text):
    code, out, err = run(FakeHTTP(faults={("GET", "/subscribers"): [fault]}), capsys)
    assert code == 1 and out == "" and err == f"error: {text}\n"


def test_main_output_has_no_email_or_key_and_writes_nothing(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    national.load_directory()              # warm imports first, so no import writes a cache while open is patched
    real_open, real_io_open, real_os_open = builtins.open, io.open, os.open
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

    monkeypatch.setattr(builtins, "open", guard(real_open))
    monkeypatch.setattr(io, "open", guard(real_io_open))
    monkeypatch.setattr(os, "open", os_guard)
    http = FakeHTTP([row(1, ["req-bogus"]), row(2, ["req-county-47125"])])
    code, out, err = run(http, capsys)
    monkeypatch.undo()
    assert code == 0 and writes == []
    for s in ("person1@example.com", "person2@example.com", KEY, "@"):
        assert s not in out + err
    assert list(tmp_path.iterdir()) == []


def test_main_needs_key(capsys):
    assert rr.main([], env={}) == 2
    assert rr.main([], env={rr.KEY_ENV: "short"}) == 2
    assert "short" not in capsys.readouterr().err


def test_a_bad_directory_exits_1_with_its_message(capsys, monkeypatch):
    def bad(*a, **k):
        raise national.NationalConfigError("config/national/directory.yml: entry 1: gov: bad id 'x'")
    monkeypatch.setattr(national, "load_directory", bad)
    code, out, err = run(FakeHTTP(), capsys)
    assert code == 1 and out == ""
    assert err == "error: config/national/directory.yml: entry 1: gov: bad id 'x'\n"


def test_an_also_alias_counts_for_its_canonical_id(capsys, monkeypatch):
    real = national.load_directory()
    gov = real.govs[0]["gov"]
    monkeypatch.setattr(national, "load_directory",
                        lambda *a, **k: national.Directory(govs=real.govs, alias={"place-0000001": gov}))
    code, out, _err = run(FakeHTTP([row(1, ["req-place-0000001", f"req-{gov}"]), row(2, ["req-place-0000001"])]),
                          capsys)
    assert code == 0
    assert f"    2  {gov}  " in out and "place-0000001" not in out
    assert f"{rr.IGNORED_LABEL}: 0" in out


def test_help_says_brians_pc_and_the_powershell_steps(capsys):
    with pytest.raises(SystemExit):
        rr.main(["--help"])
    out = " ".join(capsys.readouterr().out.split())
    assert "Brian's PC" in out and rr.KEY_ENV in out and "anyone can tag" in out
    assert KEY_STEP in out and "Remove-Item Env:BUTTONDOWN_API_KEY" in out
    assert "python -I tools\\national\\request_report.py" in out and "pip install -r requirements.txt" in out
    assert "BUTTONDOWN_API_KEY=" not in out and "MaskInput" not in out


def test_docstring_steps_never_put_the_key_on_a_command_line():
    doc = rr.__doc__
    assert "BUTTONDOWN_API_KEY=" not in doc and "Standard library only" not in doc
    for step in (KEY_STEP,
                 "python -I tools\\national\\request_report.py", "Remove-Item Env:BUTTONDOWN_API_KEY",
                 "python -m pip install -r requirements.txt"):
        assert step in doc


# --- "waiting for review" (B-US13-5; I-counts, architecture 13.14 row 5) -----------------------------------------
def test_an_id_at_5_or_more_with_no_row_is_marked_waiting_for_review_in_both_sections():
    t = counting.Tally(counts=Counter({"place-4748000": 7, "county-47125": 5, "place-1": 4}),
                       others=Counter({"place-4164900": 6, "sdu-4703030": 9, "place-4100001": 4}), subscribers=9)
    out = rr.render(t, {"place-4748000": "Clarksville"}, reviewed={"county-47125", "sdu-4703030"})
    lines = out.splitlines()
    assert "    7  place-4748000  Clarksville  (waiting for review)" in lines
    assert "    5  county-47125" in lines                      # reviewed: no mark
    assert "    4  place-1" in lines                           # under the floor: no mark
    assert "    6  place-4164900  (waiting for review)" in lines
    assert "    9  sdu-4703030" in lines and "    4  place-4100001" in lines
    assert out.count(rr.WAITING) == 2


def test_main_marks_waiting_ids_from_the_checkouts_requested_yml(capsys, monkeypatch):
    seen = []

    def fake_requested(*a, **k):
        seen.append(k.get("directory"))
        return (national.RequestedPlace("county-47125", "Montgomery County, Tennessee", "TN", None, "x"),)
    monkeypatch.setattr(national, "load_requested", fake_requested)
    rows = [row(n, ["req-county-47125", "req-place-4164900"]) for n in range(1, 6)]
    code, out, err = run(FakeHTTP(rows, page_size=10), capsys)
    assert code == 0, err
    assert seen and seen[0] is not None                     # loaded against the same directory
    assert "    5  place-4164900  (waiting for review)" in out.splitlines()
    assert "    5  county-47125  Montgomery County Commission" in out.splitlines()


def test_a_bad_requested_file_exits_1_with_its_message(capsys, monkeypatch):
    def bad(*a, **k):
        raise national.NationalConfigError("config/national/requested.yml: file: places: not in the canonical form")
    monkeypatch.setattr(national, "load_requested", bad)
    code, out, err = run(FakeHTTP(), capsys)
    assert (code, out) == (1, "") and err.startswith("error: config/national/requested.yml: file: places:")


def test_nothing_in_the_job_or_the_build_uses_the_waiting_list():
    """Only Brian's screen shows which ids wait: the counts job, the counting module, the builder and the site checks
    neither import request_report nor print a waiting mark or number."""
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    files = [root / "tools" / "national" / "request_counts.py", root / "tools" / "national" / "counting.py",
             root / "qa" / "site_checks.py", *sorted((root / "sitegen").glob("*.py"))]
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert "waiting for review" not in text and "WAITING" not in text, f
        tree = ast.parse(text)
        mods = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not any("request_report" in m for m in mods), f
