"""Isolation checks for the tests that call `collector run` through a fixture with the steps replaced
(collector/tests/test_shrink_guard.py `county`, tests/test_rpc_daily.py `county_run`; problem key
test-isolation/live-fetch-in-run-fixture).

A step the fixture forgot to replace runs for real: online it requests the county's, the city's or YouTube's pages, and
online or offline it rewrites the committed files under data/ (the session guard in conftest.py then fails the whole
suite, on whichever test happens to be last). Two checks, so a step added to cmd_run later cannot slip through:

- run_path_steps(): every step cmd_run calls, read from its source (run_*, cmd_fetch, cmd_build, finance_fetcher;
  bare, on a module, or imported in its body); a fixture must replace each one (unreplaced_steps: still bound to the
  object recorded in ORIGINALS when this module was imported).
- sealed(): while it is active, any network connection or name lookup, any process start, and any write, rename,
  removal or new folder under the real data/ or build/ is refused (raised in the caller) and listed, even when the
  step catches the error, as the steps do ("never raises").
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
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


def _dotted(func: ast.expr) -> str | None:
    """`run_x` or `mod.run_x` (any depth of attributes on a name); None for any other callee."""
    parts = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if not isinstance(func, ast.Name):
        return None
    return ".".join([func.id, *reversed(parts)])


def resolve(name: str):
    """The object a step name of run_path_steps() is bound to now: `pkg.module:attr` for a name cmd_run imports in its
    own body (looked up in that module, as the import is at call time), else from collector/__main__.py's globals."""
    if ":" in name:
        mod, _, name = name.partition(":")
        obj = importlib.import_module(mod)
    else:
        obj = M
    for part in name.split("."):
        obj = getattr(obj, part, None)
    return obj


def _is_step(name: str) -> bool:
    last = name.rsplit(".", 1)[-1].rsplit(":", 1)[-1]
    return last.startswith("run_") or last in STEP_NAMES


def run_path_steps(source: str | None = None) -> list[str]:
    """The steps cmd_run (or `source`) calls: a function named run_* or in STEP_NAMES, called bare (`run_rpc(...)`), on
    a module (`fin_books.run_step(...)`) or by a name the function body imports (`from .fin_books import run_step`)."""
    tree = ast.parse(textwrap.dedent(source if source is not None else inspect.getsource(M.cmd_run)))
    local = {}                                     # names imported inside the function: {alias: "module:attr"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = importlib.util.resolve_name("." * node.level + (node.module or ""), M.__package__)
            for a in node.names:
                local[a.asname or a.name] = f"{mod}:{a.name}"
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and (d := _dotted(node.func)):
            head, _, rest = d.partition(".")
            if head in local:
                d = local[head] + (f".{rest}" if rest else "")
            names.add(d)
    return sorted(n for n in names if _is_step(n) and callable(resolve(n)))


# what each step is bound to before any fixture runs (this module is imported when the test files are collected): a
# step is replaced when its name is bound to another object, wherever the original was defined or imported from
ORIGINALS = {n: resolve(n) for n in run_path_steps()}


def unreplaced_steps(source: str | None = None, originals: dict | None = None) -> list[str]:
    """The run-path steps still bound to their original object (not replaced by the fixture); a step with no recorded
    original counts as unreplaced."""
    originals = ORIGINALS if originals is None else originals
    return [n for n in run_path_steps(source) if n not in originals or resolve(n) is originals[n]]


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
