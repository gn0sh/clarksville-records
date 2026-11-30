#!/usr/bin/env python3
"""Rehearse the morning note end to end on the real data, for the last N days (feature note-reliability).

    python scripts/note-replay.py [--days 7 | --date YYYY-MM-DD ...] [--data data] [--keep DIR] [--full]

For each day D it runs what the daily workflow runs (.github/workflows/daily-update.yml, the "Plan the morning note"
step of the update job and the note job), with no network and no secret:

1. build: the site from data/ with sitegen.build.build(data/facts.json, out, target="pages", today=D), in its own
   process, with RECORDS_SITE_URL and RECORDS_BUILD_TARGET set as the workflow sets them. By default the site is
   built ONCE, for the last day, and each earlier day's morning/<D>.json is sitegen.morning.day() over the inputs that
   build gave morning.write() (the same function write() calls for its keep_days files; a note write() also wrote
   must match it byte for byte). --full builds the site once per day instead (about 45 s each).
2. plan: `python -m sender plan --rehearse --site <site> --out <plans> --date D`, as the plan step runs it.
3. validate: the note job's "Validate the plan files" rules (one day folder, plan.json and edition-<12 hex>.html|.txt
   only, at most MAX_PLAN_BYTES in total).
4. deliver: the dry run, as the note job runs it: sender/'s top-level *.py and config/site.yml staged into a new
   folder outside the checkout, then `python -I -S -X pycache_prefix=<empty> -c ... deliver --plan P --config
   <staged site.yml>` (no --live: it opens no connection; -S: no site-packages, so no PyYAML).
5. fake: sender.deliver.run(live=True) through the real Buttondown adapter (sender/buttondown.py) over an HTTP-level
   fake (qa/fake_buttondown.py) of the in-memory provider the tests use (qa/fake_provider.py), with the clock frozen
   at D 06:50 site time and made-up confirmed subscribers carrying note- tags (one per edition). The fake's listing
   answers `tags: []` as the live one does, so the adapter's reads by id must find the tags
   (sender/listing-tags-empty). So the whole guard chain runs: the claim, the listing and each read by id, the
   recipients, the stamps, each edition's create and its echo check. Each created email must reach exactly its
   subscriber, and a second run of the same plan must create nothing.

One line per day:  D: SENT-WOULD n edition(s), m entries  |  D: NOTHING NEW (quiet|backfill|unselectable)  |
D: FAIL <stage>: <first error line>. Exit 1 when any day failed, 2 on a usage error (no data/, a bad date).
Standard library and this repository's modules only. Nothing is written outside a temporary folder (or --keep).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pickle
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# as the workflow's build and plan steps set them (daily-update.yml, update job)
BUILD_ENV = {"RECORDS_SITE_URL": "https://daylight.gnoshcodes.com/", "RECORDS_BUILD_TARGET": "pages"}
# never handed to a child: the rehearsal must never hold the provider key or the canary ids
SECRET_ENV = ("BUTTONDOWN_API_KEY", "MORNING_NOTE_CANARY_IDS")
FAKE_AT = time(6, 50)        # the frozen clock of the fake delivery, site time (the 03:07 clock's run ends before 07:00)
FAKE_SECRET = b"note-replay-made-up-stamp-secret-not-a-key"     # >= deliver.MIN_SECRET bytes; never a real key
BUILD_TIMEOUT = 1200         # seconds for one site build
STEP_TIMEOUT = 300           # seconds for the plan or the deliver step (the workflow gives the plan 5 minutes)
DRY_RUN_LINE = "dry run, no connection opened, nothing sent"
_EDITION_FILE = re.compile(r"edition-[0-9a-f]{12}\.(html|txt)")
_SENDER_FILE = re.compile(r"[A-Za-z0-9_]+\.py")
# the note job's deliver steps, word for word (daily-update.yml "Check the plan (dry run, no secret)")
_STAGED_MAIN = ("import sys; sys.path.insert(0, sys.argv[1]); from sender.__main__ import main; "
                "sys.exit(main(sys.argv[2:]))")


class StageFailed(Exception):
    def __init__(self, stage: str, text: str):
        super().__init__(text)
        self.stage = stage
        self.text = text


# ------------------------------------------------------------------------------------------------ pure helpers
def first_line(text: str | None, fallback: str = "no output") -> str:
    """The first non-empty line of a tool's output, stripped, for the one-line verdict."""
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()
    return fallback


def pick_days(days: int | None, dates: list[str] | None, today: date) -> list[date]:
    """The days to replay, oldest first: each --date, or the `days` days ending today. ValueError on a bad date."""
    if dates:
        out = set()
        for d in dates:
            try:
                out.add(date.fromisoformat(d))
            except ValueError:
                raise ValueError(f"--date must be YYYY-MM-DD, got {d!r}") from None
        return sorted(out)
    n = 7 if days is None else days
    if n < 1:
        raise ValueError(f"--days must be 1 or more, got {n}")
    return [today - timedelta(days=back) for back in range(n - 1, -1, -1)]


def verdict(day: date, plan: dict | None = None, entries: int | None = None,
            failed: tuple[str, str] | None = None) -> str:
    """The day's one line. `failed`: (stage, text). Otherwise the plan decides: reason ok (or a rehearsal of a
    disabled sender that still wrote editions) is a would-send; quiet, backfill and unselectable are nothing new; any other
    reason is a failure of the plan stage."""
    d = day.isoformat()
    if failed is not None:
        stage, text = failed
        return f"{d}: FAIL {stage}: {first_line(text, 'failed')}"
    reason = (plan or {}).get("reason")
    editions = len((plan or {}).get("editions") or [])
    if reason in ("quiet", "backfill", "unselectable"):   # unselectable: plan-contract/send-true-no-edition
        return f"{d}: NOTHING NEW ({reason})"
    if reason == "ok" or (reason == "disabled" and editions):
        return f"{d}: SENT-WOULD {editions} edition(s), {entries if entries is not None else 0} entries"
    return f"{d}: FAIL plan: unexpected plan reason {reason!r}"


def data_fingerprint(data_dir: Path) -> str:
    """sha256 over every file under data/ (relative path and content), so a test can tell which records it reads."""
    h = hashlib.sha256()
    for p in sorted(x for x in Path(data_dir).rglob("*") if x.is_file()):
        h.update(p.relative_to(data_dir).as_posix().encode("utf-8") + b"\0")
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def note_text(note: dict) -> str:
    """A note as sitegen.morning.write() puts it on disk."""
    return json.dumps(note, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def child_env(**extra) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV}
    env.update(BUILD_ENV, **extra)
    return env


# ------------------------------------------------------------------------------------------------ 1. build
def _build_child(day: str, out: str, inputs: str) -> int:
    """The child process of build_site(): one real build, keeping what it handed morning.write()."""
    os.environ.update(BUILD_ENV)
    from sitegen import build, morning
    seen = {}
    real_write = morning.write

    def keep(out_dir, today, docs, first, cfg=None, **kw):
        seen.update(docs=docs, first=first, cfg=cfg, **kw)
        return real_write(out_dir, today, docs, first, cfg, **kw)

    morning.write = keep
    try:
        build.build(ROOT / "data" / "facts.json", out, target="pages", today=date.fromisoformat(day))
    finally:
        morning.write = real_write
    if not seen:
        print("the build wrote no morning note (morning_note settings or fetch_manifests missing?)", file=sys.stderr)
        return 2
    Path(inputs).write_bytes(pickle.dumps(seen))
    return 0


def build_site(day: date, out: Path, inputs: Path) -> dict:
    """Build the site for `day` into `out` in a fresh process; returns the inputs morning.write() was given."""
    try:
        r = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_build", day.isoformat(), str(out),
                            str(inputs)], cwd=ROOT, env=child_env(), capture_output=True, text=True,
                           timeout=BUILD_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise StageFailed("build", f"the site build took over {BUILD_TIMEOUT} s") from None
    if r.returncode != 0:
        tail = [x for x in r.stderr.splitlines() if x.strip()]
        raise StageFailed("build", tail[-1] if tail else first_line(r.stdout, f"exit {r.returncode}"))
    return pickle.loads(inputs.read_bytes())


def write_day_note(site: Path, day: date, inputs: dict) -> dict:
    """morning/<day>.json from the base build's inputs, as write() would write it for `day`. A file the base build
    already wrote for that day must be byte-identical to it."""
    from sitegen import morning
    kw = {k: v for k, v in inputs.items() if k not in ("docs", "first", "cfg")}
    try:
        note = morning.day(day, inputs["docs"], inputs["first"], inputs.get("cfg"), **kw)
    except Exception as exc:      # noqa: BLE001  any failure is the day's verdict
        raise StageFailed("note", f"{type(exc).__name__}: {exc}") from None
    text = note_text(note)
    path = site / morning.FOLDER / f"{day.isoformat()}.json"
    if path.is_file():
        if path.read_text(encoding="utf-8") != text:
            raise StageFailed("note", f"{path.name}: the build's note differs from morning.day() on its inputs")
    else:
        path.write_text(text, encoding="utf-8")
    return note


# ------------------------------------------------------------------------------------------------ 2-3. plan
def run_plan(site: Path, plans: Path, day: date) -> Path:
    cmd = [sys.executable, "-m", "sender", "plan", "--rehearse", "--site", str(site), "--out", str(plans),
           "--date", day.isoformat()]
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=child_env(), capture_output=True, text=True, timeout=STEP_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise StageFailed("plan", f"over {STEP_TIMEOUT} s") from None
    path = plans / day.isoformat() / "plan.json"
    # a rehearsal of a disabled sender exits 0 on a plan error and writes nothing: no plan.json is a failure too
    if r.returncode != 0 or not path.is_file() or "sender plan:" in r.stderr:
        raise StageFailed("plan", first_line(r.stderr, first_line(r.stdout, f"exit {r.returncode}")))
    return path


def validate_plan_dir(plans: Path) -> None:
    """The note job's "Validate the plan files" step, in Python."""
    from sender.common import MAX_PLAN_BYTES
    for p in plans.rglob("*"):
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            raise StageFailed("validate", f"not a regular file or folder: {p.relative_to(plans)}")
    tops = list(plans.iterdir())
    if len(tops) != 1 or not tops[0].is_dir() or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", tops[0].name):
        raise StageFailed("validate", "expected one day folder")
    total = 0
    for f in tops[0].iterdir():
        if f.is_dir():
            raise StageFailed("validate", "nested folders")
        if f.name != "plan.json" and not _EDITION_FILE.fullmatch(f.name):
            raise StageFailed("validate", f"file not allowed in the plan: {f.name}")
        total += f.stat().st_size
    if total > MAX_PLAN_BYTES:
        raise StageFailed("validate", f"the plan is {total} bytes, over MAX_PLAN_BYTES ({MAX_PLAN_BYTES})")


# ------------------------------------------------------------------------------------------------ 4. dry run
def stage_sender(lib: Path) -> Path:
    """sender/'s top-level regular *.py files and config/site.yml, copied into `lib` as the note job stages them."""
    (lib / "py" / "sender").mkdir(parents=True)
    for f in sorted((ROOT / "sender").iterdir()):
        if f.is_file() and not f.is_symlink() and _SENDER_FILE.fullmatch(f.name):
            shutil.copyfile(f, lib / "py" / "sender" / f.name)
    shutil.copyfile(ROOT / "config" / "site.yml", lib / "site.yml")
    return lib


def run_dry(lib: Path, plan_path: Path, scratch: Path) -> str:
    pc = Path(tempfile.mkdtemp(prefix="pyc-", dir=scratch))
    cmd = [sys.executable, "-I", "-S", "-X", f"pycache_prefix={pc}", "-c", _STAGED_MAIN, str(lib / "py"),
           "deliver", "--plan", str(plan_path), "--config", str(lib / "site.yml")]
    try:     # cwd outside the checkout, as in the note job: nothing may be imported from the working folder
        r = subprocess.run(cmd, cwd=scratch, env=child_env(), capture_output=True, text=True, timeout=STEP_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise StageFailed("deliver", f"over {STEP_TIMEOUT} s") from None
    if r.returncode != 0 or DRY_RUN_LINE not in r.stdout:
        raise StageFailed("deliver", first_line(r.stderr, first_line(r.stdout, f"exit {r.returncode}")))
    return r.stdout


# ------------------------------------------------------------------------------------------------ 5. fake provider
def fake_subscribers(plan: dict, settings, most: int) -> tuple[list[dict], dict]:
    """Made-up confirmed subscribers, one per edition (up to `most`), each with the first shape the plan maps to that
    edition, plus one who picked no list and one unconfirmed (both must get nothing). Returns (rows, {edition key:
    subscriber id})."""
    from sender import common, plan as plan_mod
    want, rows = {}, []
    sigs = plan.get("signatures") or {}
    for lists, district, ward in plan_mod.signatures({"district_count": settings.district_count,
                                                      "ward_count": settings.ward_count}):
        key = sigs.get(common.signature(lists, district, ward))
        if key is None or key in want or len(want) >= most:
            continue
        n = len(rows) + 1
        tags = [common.list_tag(k) for k in lists]
        if district is not None:
            tags.append(f"{common.seat_tag_prefix('district')}{district}")
        if ward is not None:
            tags.append(f"{common.seat_tag_prefix('ward')}{ward}")
        rows.append({"id": f"replay-{n:04d}", "email_address": f"replay{n}@example.com", "type": "regular",
                     "tags": tags, "metadata": {}})
        want[key] = rows[-1]["id"]
    n = len(rows)
    rows.append({"id": f"replay-{n + 1:04d}", "email_address": f"replay{n + 1}@example.com", "type": "regular",
                 "tags": [], "metadata": {}})
    rows.append({"id": f"replay-{n + 2:04d}", "email_address": f"replay{n + 2}@example.com", "type": "unactivated",
                 "tags": [common.list_tag(common.LIST_KEYS[0])], "metadata": {}})
    return rows, want


def run_fake(plan: dict, day: date, settings=None) -> str:
    """deliver.run(live=True) on the fake provider at D 06:50 site time. Returns a short summary; raises StageFailed
    unless every guard passed and the outcome is exactly what the plan says."""
    import dataclasses
    from zoneinfo import ZoneInfo

    from qa.fake_buttondown import Opener
    from qa.fake_provider import Fake
    from sender import buttondown, deliver, settings as settings_mod
    s = settings or settings_mod.load(ROOT / "config" / "site.yml")
    s = dataclasses.replace(s, enabled=True)      # the rehearsal runs the live branch whatever the switch says
    if plan.get("reason") == "disabled" and plan.get("editions"):
        plan = {**plan, "send": True, "reason": "ok"}     # a rehearsed plan of a disabled sender: as if it were on
    now = datetime.combine(day, FAKE_AT, ZoneInfo(s.timezone))
    rows, want = fake_subscribers(plan, s, s.max_editions)
    canary = frozenset(r["id"] for r in rows) if s.canary_only else None
    fake = Fake(rows)
    # the real adapter, over the fake's HTTP: FAKE_SECRET stands in for the key, as the key is the stamps' secret live
    http = Opener(fake)
    provider = buttondown.Buttondown(FAKE_SECRET.decode("ascii"), opener=http, sleep=lambda _s: None,
                                     monotonic=lambda: 0.0)

    def go():
        lines = []
        res = deliver.run(plan, s, provider=provider, live=True, now=now, sleep=lambda _s: None, out=lines.append,
                          canary_ids=canary, stamp_secret=FAKE_SECRET)
        return res, first_line("\n".join(lines))

    res, line = go()
    if not plan.get("send"):
        if res.status != "no-send" or fake.calls or http.requests:
            raise StageFailed("fake", f"a send-false plan gave {res.status} with {len(fake.calls)} provider call(s): {line}")
        return "no-send, no provider call"
    if (res.code, res.status, res.editions, res.recipients) != (0, "sent", len(want), len(want)):
        raise StageFailed("fake", line)
    if http.requests.count(("GET", "/subscribers/{id}")) < len(rows):
        raise StageFailed("fake", "the adapter did not read each listed subscriber by id")
    by_payload = {p["metadata"]["note_edition"]: p for p in fake.created}
    if len(by_payload) != len(want):
        raise StageFailed("fake", f"{len(fake.created)} email(s) created for {len(want)} edition(s)")
    for key, sid in want.items():
        payload = next((p for v, p in by_payload.items()
                        if v == f"{plan['date']}.{key}" or v.startswith(f"{plan['date']}.{key}.")), None)
        if payload is None:
            raise StageFailed("fake", f"no email created for edition {key}")
        if s.mode == "stamp" and fake.audience(payload) != {sid}:
            raise StageFailed("fake", f"edition {key}'s email would not reach exactly its one subscriber")
    created = len(fake.created)
    again, line2 = go()      # the same plan again (a re-run of the morning): never twice
    if again.status != "sent" or again.editions != 0 or len(fake.created) != created:
        raise StageFailed("fake", f"a second run of the same plan: {line2}")
    return f"sent {res.editions} edition(s) to {res.recipients} made-up subscriber(s); re-run created none"


# ------------------------------------------------------------------------------------------------ the replay
def replay(days: list[date], work: Path, full: bool = False, out=print) -> list[str]:
    """Run every stage for every day under `work`; returns the verdict lines (also passed to `out`)."""
    lib = stage_sender(work / "note-lib")
    base_inputs = None
    base_site = work / "site"
    if not full:
        try:
            base_inputs = build_site(days[-1], base_site, work / "inputs-base.pickle")
        except StageFailed as exc:
            lines = [verdict(d, failed=(exc.stage, exc.text)) for d in days]
            for x in lines:
                out(x)
            return lines
    lines = []
    for d in days:
        try:
            if full:
                site = work / f"site-{d.isoformat()}"
                build_site(d, site, work / f"inputs-{d.isoformat()}.pickle")
                note = json.loads((site / "morning" / f"{d.isoformat()}.json").read_text(encoding="utf-8"))
            else:
                site = base_site
                note = write_day_note(site, d, base_inputs)
            plans = work / f"plans-{d.isoformat()}"
            plan_path = run_plan(site, plans, d)
            validate_plan_dir(plans)
            run_dry(lib, plan_path, work)
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            run_fake(plan, d)
            entries = (note.get("counts") or {}).get("entries", len(note.get("entries") or []))
            line = verdict(d, plan, entries)
        except StageFailed as exc:
            line = verdict(d, failed=(exc.stage, exc.text))
        except Exception as exc:      # noqa: BLE001  an unexpected crash is the day's failure, never a lost line
            line = verdict(d, failed=("replay", f"{type(exc).__name__}: {exc}"))
        out(line)
        lines.append(line)
    return lines


def exit_code(lines: list[str]) -> int:
    """1 when any day failed, else 0."""
    return 1 if any(": FAIL " in x for x in lines) else 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["_build"] and len(argv) == 4:
        return _build_child(*argv[1:])
    ap = argparse.ArgumentParser(prog="python scripts/note-replay.py", description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--days", type=int, help="replay the last N days ending today in site_timezone (default 7)")
    g.add_argument("--date", action="append", help="replay this day, YYYY-MM-DD (repeatable)")
    ap.add_argument("--data", default="data", help="the data folder (default data/; only the repository's own)")
    ap.add_argument("--keep", help="keep the sites, plans and staged sender in this folder (made if missing)")
    ap.add_argument("--full", action="store_true", help="build the site once per day (slow) instead of once")
    args = ap.parse_args(argv)
    # tests/env-leak-note-replay: BUILD_ENV goes to the child processes only (child_env()), never into this process's
    # os.environ: main() also runs inside pytest, and a leaked RECORDS_BUILD_TARGET changed later tests' config
    data = Path(args.data)
    data = (data if data.is_absolute() else Path.cwd() / data).resolve()
    if data != (ROOT / "data").resolve():
        # sitegen/config.py reads the councils, agendas and manifests under the repository's data/ by name
        print(f"note-replay: --data must be this repository's data/ ({ROOT / 'data'}): the build reads its other "
              "files there by name", file=sys.stderr)
        return 2
    if not (data / "facts.json").is_file():
        print(f"note-replay: no {data / 'facts.json'}: fill data/ first (bash scripts/fetch-data.sh)", file=sys.stderr)
        return 2
    from sitegen import config
    from sender import plan as plan_mod
    try:
        days = pick_days(args.days, args.date, plan_mod.today(config.SITE))
    except ValueError as exc:
        print(f"note-replay: {exc}", file=sys.stderr)
        return 2
    print(f"note-replay: data {data_fingerprint(data)[:12]}, {len(days)} day(s), "
          f"{'one build per day' if args.full else 'one build for ' + days[-1].isoformat()}", flush=True)
    if args.keep:
        work = Path(args.keep).resolve()
        work.mkdir(parents=True, exist_ok=True)
        if any(work.iterdir()):
            print(f"note-replay: --keep {work} is not empty", file=sys.stderr)
            return 2
        lines = replay(days, work, full=args.full, out=lambda x: print(x, flush=True))
    else:
        with tempfile.TemporaryDirectory(prefix="note-replay-") as tmp:
            lines = replay(days, Path(tmp), full=args.full, out=lambda x: print(x, flush=True))
    return exit_code(lines)


if __name__ == "__main__":
    sys.exit(main())
