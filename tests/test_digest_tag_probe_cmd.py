"""Static checks of the Windows launchers Brian double-clicks for the Q2 tag probe (scripts/pc/digest-tag-probe.cmd,
--pick) and the read-only tag check (scripts/pc/check-digest-tags.cmd, --inspect). No cmd.exe here: these pin their
properties by text, so an edit cannot quietly break them (national/tag-probe-pick, national/tag-probe-inspect)."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PY = r'"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -I tools\national\tag_probe.py'
LAUNCHERS = {"digest-tag-probe.cmd": PY + " --pick", "check-digest-tags.cmd": PY + " --inspect"}


def load(name):
    raw = (ROOT / "scripts" / "pc" / name).read_bytes()
    text = raw.decode("ascii")                       # ASCII only: fails on any other byte
    return raw, text, text.split("\r\n")


def code_lines(lines):
    return [ln for ln in lines if ln.strip() and not ln.lower().startswith(("rem ", "@echo off"))]


@pytest.fixture(params=sorted(LAUNCHERS))
def launcher(request):
    return (request.param, *load(request.param))


def test_ascii_and_crlf_only(launcher):
    _name, raw, _text, _lines = launcher
    assert raw.isascii()
    assert b"\n" in raw and raw.count(b"\n") == raw.count(b"\r\n") and raw.count(b"\r") == raw.count(b"\r\n")
    assert raw.endswith(b"\r\n")


def test_runs_from_the_repo_root_it_lives_in(launcher):
    _name, _raw, _text, lines = launcher
    assert code_lines(lines)[:2] == ["setlocal", r'cd /d "%~dp0..\.."']
    assert (ROOT / "tools" / "national" / "tag_probe.py").is_file()       # what that root holds


def test_runs_python_once_with_exactly_its_mode(launcher):
    name, _raw, _text, lines = launcher
    code = code_lines(lines)
    real = LAUNCHERS[name]
    assert code.count(real) == 1
    assert sum("python.exe" in ln and "-I " in ln for ln in code) == 1
    assert code[code.index(real) + 1] == "goto end"


def test_the_probe_is_one_real_run_with_pick_and_no_separate_dry_run():
    # one run, so the key is typed once; that run shows the dry run's preview before its "yes" (test_tag_probe.py)
    _raw, text, _lines = load("digest-tag-probe.cmd")
    assert "--dry-run" not in text and "--inspect" not in text


def test_the_check_runs_only_inspect():
    # read-only: no other mode on its python line (test_tag_probe.py pins that --inspect sends only GETs)
    _raw, text, _lines = load("check-digest-tags.cmd")
    for other in ("--pick", "--dry-run", "--restore-tags"):
        assert other not in text, other
    assert "Read-only" in text and "Nothing was read or changed." in text


def test_reads_nothing_and_never_handles_the_key(launcher):
    _name, _raw, text, _lines = launcher
    low = text.lower()
    for bad in ("set /p", "buttondown_api_key", "key=", "choice ", "powershell", "read-host", "%*", "%1",
                "bypass", "setx", ">", "curl", "certutil"):
        assert bad not in low, bad
    # the only variables it expands are the Python path; no "set NAME=" at all
    assert set(re.findall(r"%([A-Za-z_]+)%", text)) == {"LOCALAPPDATA"}
    assert not re.search(r"(?im)^\s*set\s", text)


def test_pauses_at_the_end_so_the_window_stays_open(launcher):
    _name, _raw, text, lines = launcher
    code = code_lines(lines)
    assert code[-1] == "pause" and code.index(":end") < len(code) - 1
    assert text.startswith("@echo off\r\n")
