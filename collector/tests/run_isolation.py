"""Isolation checks for the tests that call `collector run` through a fixture with the steps replaced
(collector/tests/test_shrink_guard.py `county`, tests/test_rpc_daily.py `county_run`; problem key
test-isolation/live-fetch-in-run-fixture).

A step the fixture forgot to replace runs for real: online it requests the county's, the city's or YouTube's pages, and
online or offline it rewrites the committed files under data/ (the session guard in conftest.py then fails the whole
suite, on whichever test happens to be last). Two checks, so a step added to cmd_run later cannot slip through:

- run_path_steps(): every step cmd_run calls, read from its source (run_*, cmd_fetch, cmd_build, finance_fetcher);
  a fixture must replace each one (unreplaced_steps).
- sealed(): while it is active, any network connection or name lookup, any process start, and any write, rename,
  removal or new folder under the real data/ or build/ is refused (raised in the caller) and listed, even when the
  step catches the error, as the steps do ("never raises").
"""
from __future__ import annotations

import ast
import inspect
import os
import sys
import textwrap
from contextlib import contextmanager
from pathlib import Path

import collector.__main__ as M

ROOT = Path(__file__).resolve().parents[2]
SEALED = tuple(os.path.realpath(ROOT / d) + os.sep for d in ("data", "build"))
STEP_NAMES = ("cmd_fetch", "cmd_build", "finance_fetcher")       # plus every run_* function

_active: list[list[str]] = []                                    # the violations list of each active seal
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


def run_path_steps() -> list[str]:
    """The collector/__main__.py functions cmd_run calls that are a run step (they fetch, parse or write)."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(M.cmd_run)))
    names = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return sorted(n for n in names if (n.startswith("run_") or n in STEP_NAMES) and callable(getattr(M, n, None)))


def unreplaced_steps() -> list[str]:
    """The run-path steps that are still collector/__main__.py's own functions (not replaced by the fixture)."""
    return [n for n in run_path_steps() if getattr(getattr(M, n), "__module__", None) == M.__name__]


def _sealed_path(p) -> str | None:
    if isinstance(p, int):
        return None
    try:
        s = os.fsdecode(os.fspath(p))
    except TypeError:
        return None
    full = os.path.realpath(s)
    return full if any((full + os.sep).startswith(top) for top in SEALED) else None


def _writes(mode, flags) -> bool:
    if isinstance(mode, str):
        return any(c in mode for c in "wax+")
    return isinstance(flags, int) and bool(flags & _WRITE_FLAGS)


def _hook(event: str, args: tuple) -> None:
    if not _active:
        return
    why = None
    if event in ("socket.connect", "socket.sendto"):
        why = f"network: {event} {args[1]!r}"
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
        why = f"network: {event} {args[0]!r}"
    elif event in ("subprocess.Popen", "os.system", "os.posix_spawn", "os.exec"):
        why = f"process: {event} {args[:2]}"
    elif event == "open" and len(args) >= 3 and _writes(args[1], args[2]):
        p = _sealed_path(args[0])
        why = p and f"write: {p}"
    elif event in ("os.rename", "os.link", "os.symlink"):
        p = _sealed_path(args[0]) or _sealed_path(args[1])
        why = p and f"{event}: {p}"
    elif event in ("os.remove", "os.rmdir", "os.mkdir", "os.truncate", "os.chmod", "os.utime", "shutil.rmtree",
                   "shutil.copyfile", "shutil.move"):
        p = _sealed_path(args[-1] if event in ("shutil.copyfile", "shutil.move") else args[0])
        why = p and f"{event}: {p}"
    if why:
        _active[-1].append(why)
        raise PermissionError(f"run-path test isolation (test-isolation/live-fetch-in-run-fixture): {why}")


sys.addaudithook(_hook)              # an audit hook cannot be removed; it does nothing unless a seal is active


@contextmanager
def sealed():
    """Refuse the network, processes and writes under the real data/ and build/; yields the list of what was tried."""
    tried: list[str] = []
    _active.append(tried)
    try:
        yield tried
    finally:
        _active.pop()
