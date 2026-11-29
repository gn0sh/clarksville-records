"""Static checks of the Windows launcher Brian double-clicks for the Q2 tag probe (scripts/pc/digest-tag-probe.cmd).
No cmd.exe here: these pin its properties by text, so an edit cannot quietly break them (national/tag-probe-pick)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CMD = (ROOT / "scripts" / "pc" / "digest-tag-probe.cmd").read_bytes()
TEXT = CMD.decode("ascii")                           # ASCII only: fails on any other byte
LINES = TEXT.split("\r\n")
PY = r'"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -I tools\national\tag_probe.py'
REAL = PY + " --pick"


def code_lines():
    return [ln for ln in LINES if ln.strip() and not ln.lower().startswith(("rem ", "@echo off"))]


def test_ascii_and_crlf_only():
    assert CMD.isascii()
    assert b"\n" in CMD and CMD.count(b"\n") == CMD.count(b"\r\n") and CMD.count(b"\r") == CMD.count(b"\r\n")
    assert CMD.endswith(b"\r\n")


def test_runs_from_the_repo_root_it_lives_in():
    assert code_lines()[:2] == ["setlocal", r'cd /d "%~dp0..\.."']
    assert (ROOT / "tools" / "national" / "tag_probe.py").is_file()       # what that root holds


def test_one_real_run_with_pick_and_no_separate_dry_run():
    # one run, so the key is typed once; that run shows the dry run's preview before its "yes" (test_tag_probe.py)
    code = code_lines()
    assert code.count(REAL) == 1 and "--dry-run" not in TEXT
    assert sum("python.exe" in ln and "-I " in ln for ln in code) == 1
    assert code[code.index(REAL) + 1] == "goto end"


def test_reads_nothing_and_never_handles_the_key():
    low = TEXT.lower()
    for bad in ("set /p", "buttondown_api_key", "key=", "choice ", "powershell", "read-host", "%*", "%1",
                "bypass", "setx", ">", "curl", "certutil"):
        assert bad not in low, bad
    # the only variables it expands are the Python path; no "set NAME=" at all
    assert set(re.findall(r"%([A-Za-z_]+)%", TEXT)) == {"LOCALAPPDATA"}
    assert not re.search(r"(?im)^\s*set\s", TEXT)


def test_pauses_at_the_end_so_the_window_stays_open():
    code = code_lines()
    assert code[-1] == "pause" and code.index(":end") < len(code) - 1
    assert TEXT.startswith("@echo off\r\n")
