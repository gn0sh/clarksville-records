"""Static checks of the Windows launcher Brian double-clicks for the Q2 tag probe (scripts/pc/digest-tag-probe.cmd).
No cmd.exe here: these pin its properties by text, so an edit cannot quietly break them (national/tag-probe-pick)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CMD = (ROOT / "scripts" / "pc" / "digest-tag-probe.cmd").read_bytes()
TEXT = CMD.decode("ascii")                           # ASCII only: fails on any other byte
LINES = TEXT.split("\r\n")
PY = r'"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -I tools\national\tag_probe.py'
DRY = PY + " --dry-run --pick"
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


def test_dry_run_first_and_the_real_run_only_after_exit_0():
    code = code_lines()
    assert code.count(DRY) == 1 and code.count(REAL) == 1
    dry, real = code.index(DRY), code.index(REAL)
    assert dry < real
    assert code[dry + 1] == 'if not "%ERRORLEVEL%"=="0" goto dryfail'
    # nothing between the check and the real run can jump to it or start it another way
    assert all("python" not in ln.lower() and "goto" not in ln.lower() for ln in code[dry + 2:real])
    assert code.index(":dryfail") > real and code[real + 1] == "goto end"
    assert sum("python.exe" in ln and "-I " in ln for ln in code) == 2      # only these two Python runs


def test_reads_nothing_and_never_handles_the_key():
    low = TEXT.lower()
    for bad in ("set /p", "buttondown_api_key", "key=", "choice ", "powershell", "read-host", "%*", "%1",
                "bypass", "setx", ">", "curl", "certutil"):
        assert bad not in low, bad
    # the only variables it expands are the Python path and the exit code; no "set NAME=" at all
    assert set(re.findall(r"%([A-Za-z_]+)%", TEXT)) == {"LOCALAPPDATA", "ERRORLEVEL"}
    assert not re.search(r"(?im)^\s*set\s", TEXT)


def test_pauses_at_the_end_so_the_window_stays_open():
    code = code_lines()
    assert code[-1] == "pause" and code.index(":end") < len(code) - 1
    assert TEXT.startswith("@echo off\r\n")
