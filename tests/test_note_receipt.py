"""Note reliability (docs/postmortems/morning-note-misses.md, fixes 1 and 2), daily-update.yml:
- the tests job: the full suite runs beside update, off the morning note's path (push, deploy and note never wait on
  it), and opens one fixed-title issue when it fails; every content check that guards the site or the email stays
  blocking in update and note, the real-data privacy tests included (update's "Privacy tests on this run's data");
- the note job's outcome step: deliver's status word, its emails count and the plan's reason as job outputs, each
  checked against a fixed pattern;
- the receipt job (ADR 0015 Amendment R, invariant I-receipt): exactly one SENT / NOTHING NEW / FAILED line per site
  day (plus an "Also" line when only the tests failed) on one fixed-title issue, ending with @gn0sh: every armed send
  run reports its own day unless it has a line, a FAILED waits while the day can still be sent, and a closing check
  posts FAILED for a day from T on that ended with none. Its bash is inline in the step (the job has no checkout), so
  these tests take the step's text from the YAML and run it with stub results, a stub gh that keeps the issue in files
  (and applies the step's --jq filters with the real jq), and a fixed site time; a day simulator runs the real arm
  step and the receipt over a sequence of runs. No test sends a request anywhere."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
WF_PATH = ROOT / ".github" / "workflows" / "daily-update.yml"
WF = yaml.safe_load(WF_PATH.read_text(encoding="utf-8"))
JOBS = WF["jobs"]
NOTE_PATH = ("gate", "update", "push", "deploy", "note")
INSTALL = "Install Playwright and Chromium (browser tests)"
TESTS = "Tests (full suite, about 12 min, default settings)"
BR_ISSUE = "Open or update the browser-tests-skipped issue"
TESTS_ISSUE = "Open or update the tests-failed issue"
PRIVACY = "Privacy tests on this run's data"
# Security review PR #107 M1 (privacy-gate/realdata-tests-off-deploy-path): the real-data privacy tests qa.site_checks
# does not restate, run blocking in update on the fresh data/ and the build/site it deploys.
PRIVACY_TESTS = [
    "tests/test_site_raw_leaks.py::test_real_public_export_has_status_and_check_names_only",
    "tests/test_site_raw_leaks.py::test_real_public_files_carry_no_check_detail",
    "tests/test_site_raw_leaks.py::test_real_public_files_carry_no_unmatched_raw_name",
    "tests/test_transcript_privacy.py::test_committed_transcripts_are_masked_at_rest",
    "tests/test_transcript_privacy.py::test_the_qa_rule_agrees_with_the_masker",
]
RECEIPT_STEP = "Post the morning note receipt"
OUTCOME_STEP = "Record the note's outcome (totals only)"
# ADR 0015 Amendment R1: every first attempt on main (the step decides who speaks)
RECEIPT_IF = "always() && github.ref == 'refs/heads/main' && github.run_attempt == '1'"
DAY = "2026-11-29"


def _steps(job: str) -> dict:
    return {s.get("name"): s for s in JOBS[job]["steps"]}


def _needs(job: str) -> set:
    n = JOBS[job].get("needs") or []
    return {n} if isinstance(n, str) else set(n)


def _upstream(job: str) -> set:
    """Every job `job` waits on, directly or through another job."""
    seen, todo = set(), list(_needs(job))
    while todo:
        j = todo.pop()
        if j not in seen:
            seen.add(j)
            todo += list(_needs(j))
    return seen


def _need_jq():
    if not shutil.which("jq"):
        if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
            pytest.fail("jq is not installed on this CI runner: the receipt tests need it")
        pytest.skip("jq not installed")


# ------------------------------------------------------------------------------------------------ the tests job

def test_the_tests_job_is_off_the_note_path():
    assert JOBS["tests"]["needs"] == "gate"
    for job in ("update", "push", "deploy", "note", "note-failed"):
        assert "tests" not in _upstream(job), job
    # only the receipt waits on it (to add its "Also" line); nothing that publishes or sends
    assert [j for j in JOBS if "tests" in _needs(j)] == ["receipt"]
    assert "if" not in JOBS["tests"] and "continue-on-error" not in JOBS["tests"]


def test_the_tests_job_holds_the_suite_and_update_no_longer_does():
    names = list(_steps("tests"))
    assert names.index(INSTALL) + 1 == names.index(TESTS)
    assert names.index(TESTS) + 1 == names.index(BR_ISSUE)
    assert names.index(BR_ISSUE) + 1 == names.index(TESTS_ISSUE) == len(names) - 1
    # update runs pytest in one step only: the real-data privacy subset (below), never the suite or a browser
    update = "\n".join(json.dumps(s) for s in JOBS["update"]["steps"] if s.get("name") != PRIVACY)
    assert "pytest" not in update and "playwright" not in update.lower() and "steps.browsers" not in update
    for name in (INSTALL, TESTS, BR_ISSUE):
        assert name not in _steps("update"), name
    # the tests see what a local run sees: the gate's S, and D's data/ (scripts/fetch-data.sh)
    co = [s for s in JOBS["tests"]["steps"] if "actions/checkout@" in s.get("uses", "")]
    assert [c["with"] for c in co] == [
        {"ref": "${{ needs.gate.outputs.sha }}", "persist-credentials": False},
        {"ref": "${{ needs.gate.outputs.data_sha }}", "path": ".records-data", "persist-credentials": False}]
    assert _steps("tests")["Put D's data/ into data/"]["run"].replace("tested", "built") == \
        _steps("update")["Put D's data/ into data/"]["run"]
    assert _steps("tests")["Install system tools and Python packages"]["run"] == \
        _steps("update")["Install system tools and Python packages"]["run"]


def test_the_tests_job_is_least_privilege_and_has_a_budget():
    job = JOBS["tests"]
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    assert "secrets." not in str(job) and "environment" not in job
    assert isinstance(job["timeout-minutes"], int) and 90 <= job["timeout-minutes"] <= 180
    # the moved steps keep their own timeouts
    assert _steps("tests")[INSTALL]["timeout-minutes"] == 70 and _steps("tests")[BR_ISSUE]["timeout-minutes"] == 5
    # ci-test/no-step-timeout (fresh review, should-fix 4): the suite has its own timeout, and the install and the
    # suite at their limits still leave the job time to open the tests-failed issue
    steps = _steps("tests")
    assert steps[TESTS]["timeout-minutes"] == 100
    assert sum(steps[n]["timeout-minutes"] for n in (INSTALL, TESTS, BR_ISSUE, TESTS_ISSUE)) <= job["timeout-minutes"]
    assert steps[TESTS_ISSUE]["if"] == "failure()"      # a step timeout fails the step, so the issue still opens


def test_every_check_that_guards_the_site_or_the_email_stays_blocking_in_update():
    steps = _steps("update")
    names = list(steps)
    for name in ("Collect (polite fetch, parse, verify)", "Site checks", "Plan the morning note (dry run, no network)",
                 "Check published facts against the live site (I-pub tripwire)", "Check data age"):
        assert name in steps, name
    assert "continue-on-error" not in steps["Site checks"]
    assert steps["Check published facts against the live site (I-pub tripwire)"]["if"] == "success()"
    assert names.index("Site checks") < names.index("Plan the morning note (dry run, no network)") \
        < names.index("Check published facts against the live site (I-pub tripwire)") < names.index("Upload Pages artifact")
    assert JOBS["update"]["outputs"]["held"] == "${{ steps.tripwire.outputs.held }}"
    assert JOBS["deploy"]["needs"] == ["gate", "update", "push"] and "needs.update.outputs.held == 'no'" in JOBS["deploy"]["if"]
    assert JOBS["note"]["needs"] == ["gate", "update", "deploy", "arm"]     # arm: ADR 0015 decision 4 (PR #98)


def test_the_real_data_privacy_tests_block_in_update_on_the_fresh_data():
    """M1: right after the site checks, before the plan, the tripwire and every upload; blocking (no
    continue-on-error, no if, no rerun), no secret or token, and it reads the site this run built."""
    steps = _steps("update")
    names = list(steps)
    assert names.index("Site checks") + 1 == names.index(PRIVACY) \
        < names.index("Plan the morning note (dry run, no network)")
    assert names.index(PRIVACY) < names.index("Upload refreshed data") < names.index("Upload Pages artifact")
    step = steps[PRIVACY]
    assert set(step) == {"name", "timeout-minutes", "env", "run"}
    assert step["env"] == {"RECORDS_REAL_PUBLIC_SITE": "build/site"} and 5 <= step["timeout-minutes"] <= 15
    assert step["run"].split() == ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", *PRIVACY_TESTS]
    assert "secrets." not in json.dumps(step) and "github.token" not in json.dumps(step) and "--lf" not in step["run"]


def test_every_named_privacy_test_exists_and_reads_the_given_site(tmp_path):
    """A renamed test would make pytest stop with 'not found' (exit 4, which still fails the step); this names it
    first. The raw-leak fixture reads RECORDS_REAL_PUBLIC_SITE when set, and refuses a folder that is no site."""
    for node in PRIVACY_TESTS:
        path, name = node.split("::")
        assert f"\ndef {name}(" in (ROOT / path).read_text(encoding="utf-8"), node
    import test_site_raw_leaks as L
    assert L.REAL_SITE_ENV == "RECORDS_REAL_PUBLIC_SITE"

    def run(site):
        return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", PRIVACY_TESTS[0]],
                              cwd=ROOT, env={**os.environ, "RECORDS_REAL_PUBLIC_SITE": str(site)},
                              capture_output=True, text=True, timeout=300)

    r = run(tmp_path)
    assert r.returncode == 1 and "is not a built site" in r.stdout, r.stdout[-2000:]
    # a made-up site: the test reads its data/facts.json, so a check detail there fails it, and none passes
    (tmp_path / "data").mkdir()
    (tmp_path / "index.html").write_text("<p>x</p>", encoding="utf-8")
    for detail, rc in (("unmatched Qqraw Name", 1), (None, 0)):
        check = {"check": "names", "ok": False, **({"detail": detail} if detail else {})}
        facts = {"roll_calls": [{"id": "rc-x", "verification": {"status": "unverified", "checks": [check]}}],
                 "motions": [], "meetings": []}
        (tmp_path / "data" / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
        r = run(tmp_path)
        assert r.returncode == rc, r.stdout[-2000:]
        assert (rc == 0) or "rc-x" in r.stdout


def test_the_tests_failed_issue_is_fixed_text_and_actions_only():
    step = _steps("tests")[TESTS_ISSUE]
    assert step["if"] == "failure()" and step["timeout-minutes"] == 5
    assert step["env"] == {"GH_TOKEN": "${{ github.token }}", "TESTS_TITLE": "Daily update: tests failed"}
    run = step["run"]
    assert "${{" not in run and "--app github-actions" in run and run.count('--body-file "$body"') == 2


@pytest.mark.parametrize("open_issue,want", [("", "issue create"), ("42", "issue comment 42")])
def test_the_tests_failed_issue_creates_once_then_comments(tmp_path, open_issue, want):
    bindir, calls = tmp_path / "bin", tmp_path / "calls"
    bindir.mkdir()
    (bindir / "gh").write_text(f'#!/bin/bash\necho "gh $*" >> "{calls}"\n'
                               f'if [ "$1 $2" = "issue list" ]; then echo "{open_issue}"; fi\n')
    (bindir / "gh").chmod(0o755)
    step = _steps("tests")[TESTS_ISSUE]
    env = {"PATH": f"{bindir}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "GITHUB_SERVER_URL": "https://github.com",
           "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "7", "GH_TOKEN": "x", "TESTS_TITLE": step["env"]["TESTS_TITLE"]}
    r = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    lines = calls.read_text().splitlines()
    assert "--app github-actions" in lines[0] and want in lines[1]
    assert "actions/runs/7" in (tmp_path / "tests-issue.md").read_text()


# ------------------------------------------------------------------------------------------------ note outcome

def test_the_note_job_outputs_come_from_the_outcome_step():
    assert JOBS["note"]["outputs"] == {k: "${{ steps.outcome.outputs.%s }}" % k
                                       for k in ("status", "emails", "date", "reason", "delivered")}
    names = list(_steps("note"))
    assert names[-1] == OUTCOME_STEP and names[-2] == "Deliver the morning note"
    step = _steps("note")[OUTCOME_STEP]
    assert step["id"] == "outcome" and step["if"] == "always()" and "env" not in step
    deliver = _steps("note")["Deliver the morning note"]["run"]
    assert deliver.rstrip().endswith('"${live[@]}" | tee "$RUNNER_TEMP/deliver.log"')


def _python_bin(tmp_path) -> Path:
    bindir = tmp_path / "pybin"
    bindir.mkdir(exist_ok=True)
    if not (bindir / "python").exists():
        (bindir / "python").symlink_to(sys.executable)
    return bindir


def _outcome(tmp_path, log, plan=None):
    runner = tmp_path / "runner"
    runner.mkdir()
    if log is not None:
        (runner / "deliver.log").write_text(log)
    out = tmp_path / "out"
    env = {"PATH": f"{_python_bin(tmp_path)}:/usr/bin:/bin", "RUNNER_TEMP": str(runner), "GITHUB_OUTPUT": str(out)}
    if plan is not None:
        p = tmp_path / "plan.json"
        p.write_text(plan if isinstance(plan, str) else json.dumps(plan))
        env["PLAN"] = str(p)
    r = subprocess.run(["bash", "-e", "-c", _steps("note")[OUTCOME_STEP]["run"]], cwd=tmp_path, env=env,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
    return dict(ln.split("=", 1) for ln in out.read_text().splitlines())


SUMMARY = "morning note {d}: {s}{why}; emails created {n}; recipients in total {m}"


@pytest.mark.parametrize("log,plan,want", [
    (SUMMARY.format(d=DAY, s="sent", why="", n=2, m=40) + "\n", {"reason": "ok", "send": True},
     {"status": "sent", "emails": "2", "date": DAY, "reason": "ok", "delivered": "yes"}),
    (SUMMARY.format(d=DAY, s="no-send", why=" (the plan says send false)", n=0, m=0), {"reason": "quiet"},
     {"status": "no-send", "emails": "0", "date": DAY, "reason": "quiet", "delivered": "yes"}),
    (SUMMARY.format(d=DAY, s="failed", why=" (the provider call failed at: subscriber listing)", n=1, m=3) + "\n",
     {"reason": "ok"}, {"status": "failed", "emails": "1", "date": DAY, "reason": "ok", "delivered": "yes"}),
    (f"morning note {DAY}: dry run, no connection opened, nothing sent\nplan: send false (quiet); 0 edition(s)\n",
     {"reason": "quiet"}, {"status": "dry-run", "emails": "0", "date": DAY, "reason": "quiet", "delivered": "yes"}),
    # Deliver never ran, or stopped at its bash locks before tee made the log: delivered=no (ADR 0015 R4)
    (None, None, {"status": "none", "emails": "0", "date": "", "reason": "", "delivered": "no"}),
    (None, {"reason": "ok"}, {"status": "none", "emails": "0", "date": "", "reason": "ok", "delivered": "no"}),
    # nothing but deliver's own summary line counts, and a value that does not match its pattern is never written
    ("status=sent\nemails=9\nmorning note 2026-11-29: sent\nmorning note x: sent; emails created 3; recipients in total 3",
     {"reason": "ok\nstatus=sent"}, {"status": "none", "emails": "0", "date": "", "reason": "", "delivered": "yes"}),
    # an empty log still means Deliver started (tee made the file), so it may have written before it stopped
    ("", "{not json", {"status": "none", "emails": "0", "date": "", "reason": "", "delivered": "yes"}),
])
def test_the_outcome_step_reads_totals_only(tmp_path, log, plan, want):
    assert _outcome(tmp_path, log, plan) == want


def test_the_deliver_step_keeps_the_sender_s_exit_code_through_tee(tmp_path):
    """pipefail: a missed or failed send still fails Deliver (note-failed opens its issue) and the log has the line."""
    step = _steps("note")["Deliver the morning note"]
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "a.py").write_text("x = 1\n")
    digest = subprocess.run(["bash", "-c", "cd \"$1\" && { find . -printf '%y %m %p\\n' | LC_ALL=C sort && "
                             "find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum; } | sha256sum",
                             "_", str(lib)], capture_output=True, text=True, check=True).stdout.split()[0]
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "python").write_text(f'#!/bin/bash\necho "{SUMMARY.format(d=DAY, s="missed", why=" (late)", n=0, m=0)}"\n'
                                   'exit 3\n')
    (bindir / "python").chmod(0o755)
    # ADR 0015 (PR #98): Deliver passes --live only on an armed first attempt whose arm day is today's site date and
    # the plan's date; `date` is pinned to DAY so the check is deterministic
    (bindir / "date").write_text(f"#!/bin/bash\necho {DAY}\n")
    (bindir / "date").chmod(0o755)
    plan = tmp_path / "p.json"
    plan.write_text(json.dumps({"date": DAY}))
    runner = tmp_path / "runner"
    runner.mkdir()
    env = {"PATH": f"{bindir}:/usr/bin:/bin", "RUNNER_TEMP": str(runner), "NOTE_LIB": str(lib), "NOTE_LIB_SUM": digest,
           "PLAN": str(plan), "MORNING_NOTE_SEND": "true", "GITHUB_EVENT_NAME": "workflow_dispatch", "SEND_NOTE": "true",
           "COLLECT": "true", "DISPATCH_ACTOR": "gn0sh", "TRIGGERING_ACTOR": "gn0sh", "GITHUB_RUN_ATTEMPT": "1",
           "ARM": "true", "ARM_DAY": DAY, "SITE_TZ": "America/Chicago"}
    r = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 3, r.stdout + r.stderr
    assert "missed (late)" in (runner / "deliver.log").read_text() and "missed (late)" in r.stdout


# ------------------------------------------------------------------------------------------------ the receipt job
# ADR 0015 Amendment R, invariant I-receipt: one line per site day. The step runs here with a stub gh that keeps the
# receipt issue (its body, comments, lock) in files and applies the step's own --jq filters with the real jq, and a
# `date` that answers one fixed instant through the real date (so the site zone and DST apply for real).
RECEIPT = JOBS["receipt"]["steps"][0]
RECEIPT_ENV = RECEIPT["env"]
T = RECEIPT_ENV["CUTOFF_FROM"]                    # the switch day (morning_note.cutoff_from, pinned to the arm env)
BOT = {"login": "github-actions[bot]", "type": "Bot"}
CLOSING = ": no run sent or reported this day"           # the owner's request: the cause in plain words
ALREADY = "already sent by an earlier run"
CLAIMED = "by an earlier run; this run stopped (claimed)"  # receipt/claimed-reads-sent


def _shift(day: str, n: int) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def _site_epoch(wall: str) -> int:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return int(datetime.strptime(wall, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(RECEIPT_ENV["SITE_TZ"])).timestamp())


def test_the_receipt_needs_every_job_and_runs_on_every_first_attempt_on_main():
    job = JOBS["receipt"]
    # R1: arm joins the needs (its send and day); note-missed runs at the start, on its own
    assert job["needs"] == ["gate", "update", "tests", "push", "deploy", "note", "arm"]
    assert set(job["needs"]) == set(JOBS) - {"receipt", "note-failed", "gate-failed", "note-missed"}
    assert " ".join(job["if"].split()) == RECEIPT_IF
    assert isinstance(job["timeout-minutes"], int) and job["timeout-minutes"] <= 5


def test_the_receipt_is_least_privilege_and_runs_no_repository_code():
    job = JOBS["receipt"]
    assert job["permissions"] == {"actions": "read", "issues": "write"}
    assert "environment" not in job and "secrets" not in str(job) and "outputs" not in job
    assert [s.get("uses") for s in job["steps"]] == [None]                  # no checkout, no action at all
    step = job["steps"][0]
    run = step["run"]
    assert "${{" not in run and "python" not in run and "./" not in run
    fixed = ("RECEIPT_TITLE", "SITE_TZ", "ARM_UNTIL", "CUTOFF_FROM")
    assert all(str(v).startswith("${{") or k in fixed for k, v in step["env"].items())
    assert step["env"]["RECEIPT_TITLE"] == "Morning note receipt"
    site = yaml.safe_load((ROOT / "config" / "site.yml").read_text(encoding="utf-8"))
    assert step["env"]["SITE_TZ"] == site["site_timezone"]
    assert "--app github-actions" in run and run.count('--body-file "$body"') == 3
    # one fixed-title lookup, and the lock and unlock-once guard once (receipt/spoofable-public-thread)
    assert run.count("gh issue list") == 1 and run.count("gh issue create") == 1 and run.count("gh issue comment") == 2
    # receipt/closed-issue-rereads-empty: open or closed, and a closed one is reopened (never replaced)
    assert run.count("--state all") == 1 and "--state open" not in run and run.count("gh issue reopen") == 1


def test_the_receipt_reads_the_route_and_the_arm_as_the_note_job_does():
    """R1: the route test reads the same values the Deliver step re-checks, and the arm's two outputs."""
    deliver = _steps("note")["Deliver the morning note"]["env"]
    env = RECEIPT_ENV
    for k in ("ARM", "ARM_DAY", "SEND_NOTE", "COLLECT", "DISPATCH_ACTOR", "TRIGGERING_ACTOR"):
        assert env[k] == deliver[k], k
    assert env["ARM"] == "${{ needs.arm.outputs.send }}" and env["ARM_DAY"] == "${{ needs.arm.outputs.day }}"
    assert env["EVENT"] == "${{ github.event_name }}"
    assert env["NOTE_DELIVERED"] == "${{ needs.note.outputs.delivered }}"
    run = RECEIPT["run"]
    for test in ('[ "${ARM:-}" = true ]', '[ "${EVENT:-}" = schedule ]', '[ "${EVENT:-}" = workflow_dispatch ]',
                 '[ "${SEND_NOTE:-}" = true ]', '[ "${COLLECT:-}" = true ]', '[ "${DISPATCH_ACTOR:-}" = gn0sh ]',
                 '[ "${TRIGGERING_ACTOR:-}" = gn0sh ]', '[ "${GITHUB_RUN_ATTEMPT:-}" != 1 ]'):
        assert test in run, test


GH_STUB = r'''#!{python}
"""A stub gh for the receipt tests: the issue, its comments and its lock live in files under STATE; --jq filters
run through the real jq. Every call is logged, one line each, as "$*"."""
import json, os, re, subprocess, sys
from datetime import datetime, timezone
S = {state!r}
args = sys.argv[1:]
with open(os.path.join(S, "calls"), "a") as f:
    f.write(" ".join(args) + "\n")


def load(name, default):
    p = os.path.join(S, name)
    return json.load(open(p)) if os.path.exists(p) else default


def save(name, value):
    json.dump(value, open(os.path.join(S, name), "w"))


def jq(flt, data):
    r = subprocess.run(["jq", "-r", flt], input=json.dumps(data), capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    sys.exit(r.returncode)


def bad():
    print("unexpected call", file=sys.stderr)
    sys.exit(9)


cfg, issue, comments = load("cfg.json", {{}}), load("issue.json", None), load("comments.json", [])
bot = {{"login": "github-actions[bot]", "type": "Bot"}}
now = datetime.fromtimestamp(int(os.environ["FAKE_EPOCH"]), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
if args[:2] == ["issue", "list"]:
    n = cfg.get("list_failed", 0)
    if n < cfg.get("list_fail", 0):                       # the lookup fails this many times, then answers
        cfg["list_failed"] = n + 1
        save("cfg.json", cfg)
        print("HTTP 502", file=sys.stderr)
        sys.exit(1)
    out = cfg.get("list")
    if out is not None:                                   # what `gh issue list` prints, as it is
        print(out)
        sys.exit(0)
    # --state is honored (open, closed or all), and the step's own --jq runs over the issues it selects
    want = args[args.index("--state") + 1]
    found = [{{"number": issue["number"], "title": issue.get("title", "Morning note receipt"),
               "state": issue.get("state", "OPEN")}}] if issue else []
    found = [i for i in found if want == "all" or i["state"] == want.upper()]
    if "--jq" not in args:
        bad()
    jq(args[args.index("--jq") + 1], found)
elif args[:2] == ["issue", "reopen"] and args[3:] == ["--repo", "o/r"]:
    if cfg.get("reopen_rc", 0):
        print("HTTP 403", file=sys.stderr)
        sys.exit(cfg["reopen_rc"])
    if issue and str(issue["number"]) == args[2]:
        issue["state"] = "OPEN"
        save("issue.json", issue)
elif args[:2] == ["issue", "create"]:
    url = cfg.get("created", "https://github.com/o/r/issues/31")
    m = re.search(r"/([0-9]+)$", url)
    if m and issue is None:
        body = open(args[args.index("--body-file") + 1]).read()
        save("issue.json", {{"number": int(m.group(1)), "user": bot, "body": body, "locked": False, "state": "OPEN",
                             "title": args[args.index("--title") + 1]}})
    print(url)
elif args[:2] == ["issue", "comment"]:
    n = cfg.get("refused", 0)
    if n < cfg.get("refuse_comments", 0):
        cfg["refused"] = n + 1
        save("cfg.json", cfg)
        print("GraphQL: Unable to create comment because issue is locked.", file=sys.stderr)
        sys.exit(1)
    comments.append({{"user": bot, "body": open(args[args.index("--body-file") + 1]).read(), "updated_at": now}})
    save("comments.json", comments)
elif args[:1] == ["api"] and args[1:3] == ["-X", "GET"] and "/actions/runs/" in args[3]:
    jobs = cfg.get("jobs")
    if jobs is None:
        bad()
    if jobs == "FAIL":
        print("HTTP 502", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({{"total_count": len(jobs), "jobs": jobs}}))
elif args[:1] == ["api"] and args[1:3] in (["-X", "PUT"], ["-X", "DELETE"]) and args[3].endswith("/lock") \
        and args[4:] == ["--silent"]:
    if args[2] == "PUT" and cfg.get("lock_rc", 0):
        sys.exit(cfg["lock_rc"])
    if issue:
        issue["locked"] = args[2] == "PUT"
        save("issue.json", issue)
elif args[:2] == ["api", "--paginate"] and len(args) == 5 and args[3] == "--jq":
    m = re.fullmatch(r"repos/o/r/issues/[0-9]+/comments\?since=([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}T00:00:00Z)&per_page=100",
                     args[2])
    if not m:
        bad()
    if cfg.get("read_fail") == "comments":
        print("HTTP 502", file=sys.stderr)
        sys.exit(1)
    jq(args[4], [c for c in comments if c["updated_at"] >= m.group(1)])
elif args[:1] == ["api"] and len(args) == 4 and re.fullmatch(r"repos/o/r/issues/[0-9]+", args[1]) and args[2] == "--jq":
    if args[3] == ".locked":
        out = cfg.get("locked")
        print(out if out is not None else ("true" if issue and issue["locked"] else "false"))
    elif cfg.get("read_fail") == "body":
        print("HTTP 502", file=sys.stderr)
        sys.exit(1)
    else:
        jq(args[3], issue or {{}})
else:
    bad()
'''


class Receipt:
    """A receipt issue kept in files across runs, and the receipt step run against it at a given site time."""

    def __init__(self, root: Path, open_issue="", locked="true", lock_rc=0, refuse_comments=0,
                 created="https://github.com/o/r/issues/31", jobs=None, read_fail=None, comments=(), body=None,
                 state="OPEN", list_fail=0, reopen_rc=0):
        _need_jq()
        self.root = root
        self.state, self.bin = root / "state", root / "bin"
        self.state.mkdir(parents=True)
        self.bin.mkdir()
        cfg = {"lock_rc": lock_rc, "refuse_comments": refuse_comments, "created": created, "read_fail": read_fail,
               "list_fail": list_fail, "reopen_rc": reopen_rc}
        if open_issue and not open_issue.isdigit():
            cfg["list"] = open_issue                          # what `gh issue list` prints, as it is
        if open_issue.isdigit():
            cfg["locked"] = locked                            # what the lock read prints, as it is
            issue = {"number": int(open_issue), "user": BOT, "locked": locked == "true", "state": state,
                     "body": body if body is not None else "SENT: 1 email(s) for 2026-11-20\n\nRun: x\n\n@gn0sh\n"}
            (self.state / "issue.json").write_text(json.dumps(issue))
        (self.state / "comments.json").write_text(json.dumps(
            [{"user": u, "body": b, "updated_at": at} for u, b, at in comments]))
        self.cfg = cfg
        self.jobs(jobs)
        (self.bin / "gh").write_text(GH_STUB.format(python=sys.executable, state=str(self.state)))
        real = shutil.which("date")
        # `date +FORMAT` (one argument) answers FAKE_EPOCH through the real date; any other call is the real date
        (self.bin / "date").write_text("#!/bin/bash\n"
                                       'if [ "$#" = 1 ] && [ "${1#+}" != "$1" ]; then '
                                       f'exec "{real}" -d "@$FAKE_EPOCH" "$1"; fi\n'
                                       f'exec "{real}" "$@"\n')
        # `sleep` (the lookup's one retry) returns at once
        (self.bin / "sleep").write_text(f'#!/bin/bash\necho "sleep $*" >> "{self.state}/sleeps"\n')
        for f in ("gh", "date", "sleep"):
            (self.bin / f).chmod(0o755)
        self.runs = 0

    def jobs(self, jobs):
        self.cfg["jobs"] = jobs
        (self.state / "cfg.json").write_text(json.dumps(self.cfg))

    def calls(self) -> list:
        p = self.state / "calls"
        return p.read_text().splitlines() if p.exists() else []

    def run(self, env_over: dict, at: str, **extra):
        """The step with the given expression values, at site time `at`; returns (result, this run's gh calls)."""
        self.runs += 1
        before = len(self.calls())
        runner = self.root / f"runner{self.runs}"
        runner.mkdir()
        self.body, self.summary = runner / "receipt.md", self.root / f"summary{self.runs}.md"
        env = {k: v for k, v in RECEIPT_ENV.items() if "${{" not in str(v)}
        env.update({"PATH": f"{self.bin}:/usr/bin:/bin", "GH_TOKEN": "x", "RUNNER_TEMP": str(runner),
                    "GITHUB_STEP_SUMMARY": str(self.summary), "GITHUB_SERVER_URL": "https://github.com",
                    "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "77", "GITHUB_RUN_ATTEMPT": "1",
                    "GITHUB_REF": "refs/heads/main", "FAKE_EPOCH": str(_site_epoch(at)), **env_over, **extra})
        assert set(env_over) == {k for k, v in RECEIPT_ENV.items() if "${{" in str(v)} - {"GH_TOKEN"}
        r = subprocess.run(["bash", "-e", "-c", RECEIPT["run"]], env=env, capture_output=True, text=True, timeout=60)
        return r, self.calls()[before:]

    def lines(self) -> list:
        """The first line of every receipt line a reader counts: the issue's body, then each bot comment."""
        out = []
        p = self.state / "issue.json"
        if p.exists():
            out.append(json.loads(p.read_text())["body"].split("\n")[0])
        out += [c["body"].split("\n")[0] for c in json.loads((self.state / "comments.json").read_text())
                if c["user"] == BOT]
        return out


def _route(**over):
    """An armed PC dispatch (send_note and collect true, gn0sh) for DAY whose jobs all succeeded."""
    return {"ARM": "true", "ARM_DAY": DAY, "EVENT": "workflow_dispatch", "SEND_NOTE": "true", "COLLECT": "true",
            "DISPATCH_ACTOR": "gn0sh", "TRIGGERING_ACTOR": "gn0sh",
            "GATE_RESULT": "success", "UPDATE_RESULT": "success", "PUSH_RESULT": "success",
            "DEPLOY_RESULT": "success", "NOTE_RESULT": "success", "TESTS_RESULT": "success", "HELD": "no",
            "DEPLOY_LOCK": "true", "SEND": "true", "NOTE_STATUS": "", "NOTE_EMAILS": "", "NOTE_DATE": "",
            "NOTE_REASON": "", "NOTE_DELIVERED": "", **over}


def _writes(calls: list) -> list:
    """The calls that are not the R2 read (the issue's body and its comments)."""
    return [c for c in calls if not (c.startswith("api --paginate ") or " --jq select(" in c)]


def _job(name, steps, conclusion=None):
    concl = conclusion or ("failure" if any(c == "failure" for _, c in steps) else "success")
    return {"name": name, "status": "completed", "conclusion": concl,
            "steps": [{"name": n, "number": i + 1, "status": "completed", "conclusion": c}
                      for i, (n, c) in enumerate(steps)]}


SETUP = [("Set up job", "success"), ("Check out the gate's commit", "success")]
COLLECT_FAILS = [_job("gate", SETUP), _job("tests", SETUP + [(TESTS, "success")]),
                 _job("update", SETUP + [("Collect city committees (warning only)", "success"),
                                         ("Collect (polite fetch, parse, verify)", "failure"),
                                         ("Rebuild site from committed data", "skipped"), ("Site checks", "skipped"),
                                         ("Open an issue on failure", "success"),
                                         ("Post Check out the gate's commit", "success")]),
                 _job("receipt", [("Set up job", "success")], conclusion=None) | {"status": "in_progress",
                                                                                  "conclusion": None}]
DEPLOY_FAILS = [_job("gate", SETUP), _job("update", SETUP), _job("push", SETUP),
                _job("deploy", [("Set up job", "success"), ("Check the deploy lock is exactly 'true'", "success"),
                                ("Deploy to GitHub Pages", "failure")])]
CANCELLED = [_job("gate", SETUP), _job("update", SETUP + [("Collect (polite fetch, parse, verify)", "cancelled")],
                                       conclusion="cancelled")]
NOTE_FAILS = [_job("note", SETUP + [("Deliver the morning note", "failure"), (OUTCOME_STEP, "success")])]

# Each case is one armed run's own line, at 08:30 on DAY (so a FAILED is final, R4 (i)), on an issue with no line yet.
CASES = {
    # the brief's six
    "update-fails-in-collect": (_route(UPDATE_RESULT="failure", PUSH_RESULT="skipped", DEPLOY_RESULT="skipped",
                                       NOTE_RESULT="skipped"), COLLECT_FAILS,
                                [f"FAILED for {DAY} at update / Collect (polite fetch, parse, verify)"]),
    "nov-29-quiet": (_route(NOTE_STATUS="no-send", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="quiet"), None,
                     [f"NOTHING NEW for {DAY}: no new records on your lists"]),
    "unselectable": (_route(NOTE_STATUS="no-send", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="unselectable"), None,
                     [f"NOTHING NEW for {DAY}: no new records on your lists"]),
    "sent-day": (_route(ARM_DAY="2026-11-26", NOTE_STATUS="sent", NOTE_EMAILS="3", NOTE_DATE="2026-11-26",
                        NOTE_REASON="ok"), None,
                 ["SENT: 3 email(s) for 2026-11-26"]),
    # ADR 0015 R3: deliver's `claimed` (exit 3, so the note job failed) and `published` (exit 0) on a day with no line
    # yet: the day was sent by an earlier run whose own line was lost
    "claimed": (_route(NOTE_RESULT="failure", NOTE_STATUS="claimed", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="ok",
                       NOTE_DELIVERED="yes"), None, [f"SENT for {DAY} {CLAIMED}"]),
    "published": (_route(NOTE_STATUS="published", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="ok",
                         NOTE_DELIVERED="yes"), None, [f"SENT for {DAY}: {ALREADY}"]),
    "tests-only-failure": (_route(TESTS_RESULT="failure", NOTE_STATUS="sent", NOTE_EMAILS="1", NOTE_DATE=DAY,
                                  NOTE_REASON="ok"), None,
                           [f"SENT: 1 email(s) for {DAY}", "Also: the test suite failed (the note was not affected)"]),
    "note-skipped-deploy-failed": (_route(DEPLOY_RESULT="failure", NOTE_RESULT="skipped"), DEPLOY_FAILS,
                                   [f"FAILED for {DAY} at deploy / Deploy to GitHub Pages"]),
    # and the edges around them
    "scheduled-run": (_route(EVENT="schedule", SEND_NOTE="", COLLECT="", DISPATCH_ACTOR="someone",
                             TRIGGERING_ACTOR="someone", NOTE_STATUS="sent", NOTE_EMAILS="2", NOTE_DATE=DAY,
                             NOTE_REASON="ok"), None, [f"SENT: 2 email(s) for {DAY}"]),
    "quiet-and-tests-failed": (_route(TESTS_RESULT="failure", NOTE_STATUS="no-send", NOTE_EMAILS="0", NOTE_DATE=DAY,
                                      NOTE_REASON="backfill"), None,
                               [f"NOTHING NEW for {DAY}: no new records on your lists",
                                "Also: the test suite failed (the note was not affected)"]),
    "sent-zero-emails": (_route(NOTE_STATUS="sent", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="ok"), None,
                         [f"FAILED for {DAY}: deliver reported sent but created no email (deliver: sent, 0 emails "
                          "created)"]),
    # the outcome counts only for the arm's day: another day's word never makes D read SENT
    "sent-for-another-day": (_route(NOTE_STATUS="sent", NOTE_EMAILS="3", NOTE_DATE="2026-11-28", NOTE_REASON="ok"),
                             None, [f"FAILED for {DAY}: the note ran for another day's plan (deliver: sent, 3 emails "
                                    "created)"]),
    "published-for-another-day": (_route(NOTE_STATUS="published", NOTE_EMAILS="0", NOTE_DATE="", NOTE_REASON="ok"),
                                  None, [f"FAILED for {DAY}: the note ran for another day's plan (deliver: published, "
                                         "0 emails created)"]),
    "claimed-but-note-green": (_route(NOTE_STATUS="claimed", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="ok"), None,
                               [f"FAILED for {DAY}: the day was claimed by a plan that selects differently (deliver: "
                                "claimed, 0 emails created)"]),
    # receipt/sent-zero-false-failed: records were new, and no recipient's lists or seats selected an edition
    "none-due": (_route(NOTE_STATUS="none-due", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="ok"), None,
                 [f"NOTHING NEW for {DAY}: no new records on your lists"]),
    "none-due-and-tests-failed": (_route(TESTS_RESULT="failure", NOTE_STATUS="none-due", NOTE_EMAILS="0",
                                         NOTE_DATE=DAY, NOTE_REASON="ok"), None,
                                  [f"NOTHING NEW for {DAY}: no new records on your lists",
                                   "Also: the test suite failed (the note was not affected)"]),
    "none-due-but-note-failed": (_route(NOTE_RESULT="failure", NOTE_STATUS="none-due", NOTE_EMAILS="0", NOTE_DATE=DAY,
                                        NOTE_REASON="ok"), NOTE_FAILS,
                                 [f"FAILED for {DAY} at note / Deliver the morning note"]),
    # receipt/none-due-masks-tag-loss: seat tags only, no list tag; deliver exits 2, so the note job fails
    "no-list-tags": (_route(NOTE_RESULT="failure", NOTE_STATUS="no-list-tags", NOTE_EMAILS="0", NOTE_DATE=DAY,
                            NOTE_REASON="ok"), None,
                     [f"FAILED for {DAY}: subscribers have seat tags but no list tag (deliver: no-list-tags, 0 emails "
                      "created)"]),
    "no-list-tags-even-with-a-green-note": (_route(NOTE_STATUS="no-list-tags", NOTE_EMAILS="0", NOTE_DATE=DAY,
                                                   NOTE_REASON="ok"), None,
                                            [f"FAILED for {DAY}: subscribers have seat tags but no list tag "
                                             "(deliver: no-list-tags, 0 emails created)"]),
    "quiet-but-sender-disabled": (_route(NOTE_STATUS="disabled", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="quiet"),
                                  None, [f"FAILED for {DAY}: the sender is switched off in the site config, "
                                         "morning_note.sender.enabled (deliver: disabled, 0 emails created)"]),
    "missed-note-failed": (_route(NOTE_RESULT="failure", NOTE_STATUS="missed", NOTE_EMAILS="0", NOTE_DATE=DAY,
                                  NOTE_REASON="ok"), None,
                           [f"FAILED for {DAY}: it was past the latest send time, and a note is never sent late "
                            "(deliver: missed, 0 emails created)"]),
    "gate-fails": (_route(GATE_RESULT="failure", UPDATE_RESULT="skipped", TESTS_RESULT="skipped",
                          PUSH_RESULT="skipped", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"),
                   [_job("gate", SETUP + [("Check main's history and the records-data head", "failure")])],
                   [f"FAILED for {DAY} at gate / Check main's history and the records-data head"]),
    "cancelled-run": (_route(UPDATE_RESULT="cancelled", PUSH_RESULT="skipped", DEPLOY_RESULT="skipped",
                             NOTE_RESULT="skipped", TESTS_RESULT="cancelled"), CANCELLED,
                      [f"FAILED for {DAY} at update / Collect (polite fetch, parse, verify) (cancelled)",
                       "Also: the test suite failed (the note was not affected)"]),
    # update held (I-pub tripwire): deploy and note are skipped with no issue of their own; the line names update
    "update-held": (_route(HELD="yes", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), None,
                    [f"FAILED for {DAY}: the published-facts check (I-pub tripwire) held the deploy, so no note"]),
    "update-held-output-missing": (_route(HELD="", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), None,
                                   [f"FAILED for {DAY}: the published-facts check (I-pub tripwire) held the deploy, "
                                    "so no note"]),
    # a deploy lock that is not exactly 'true' passes deploy's case-insensitive `if` and fails its bash check
    "deploy-lock-wrong-case": (_route(DEPLOY_LOCK="True", DEPLOY_RESULT="failure", NOTE_RESULT="skipped"),
                               None, [f"FAILED for {DAY}: the deploy switch is not exactly 'true'"]),
    "deploy-skipped-otherwise": (_route(DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), None,
                                 [f"FAILED for {DAY} at deploy / not run"]),
    # note-switch/case-insensitive: MORNING_NOTE_SEND 'True' runs the note job, which now fails at its first check
    "send-switch-wrong-case": (_route(SEND="True", NOTE_RESULT="failure", NOTE_STATUS="none", NOTE_EMAILS="0",
                                      NOTE_DELIVERED="no"),
                               None, [f"FAILED for {DAY}: the send switch is not exactly 'true' (MORNING_NOTE_SEND)"]),
    "deploy-locked": (_route(DEPLOY_LOCK="", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), None,
                      [f"FAILED for {DAY}: deploy is locked"]),
    "deploy-locked-false": (_route(DEPLOY_LOCK="false", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), None,
                            [f"FAILED for {DAY}: deploy is locked"]),
    "send-switch-off": (_route(SEND="false", NOTE_RESULT="skipped"), None,
                        [f"FAILED for {DAY}: sending is switched off (MORNING_NOTE_SEND)"]),
    "send-switch-unset": (_route(SEND="", NOTE_RESULT="skipped"), None,
                          [f"FAILED for {DAY}: sending is switched off (MORNING_NOTE_SEND)"]),
    # a note skipped while the switch is on: no known cause, so the job (receipt-cause falls back)
    "note-skipped-switch-on": (_route(NOTE_RESULT="skipped"), None, [f"FAILED for {DAY} at note / not run"]),
    "no-tags": (_route(NOTE_RESULT="failure", NOTE_STATUS="no-tags", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="ok",
                       NOTE_DELIVERED="yes"), None,
                [f"FAILED for {DAY}: no confirmed subscriber carries a note- tag; the sign-up form's tags did not "
                 "arrive (deliver: no-tags, 0 emails created)"]),
    "partial-provider-failure": (_route(NOTE_RESULT="failure", NOTE_STATUS="failed", NOTE_EMAILS="2", NOTE_DATE=DAY,
                                        NOTE_REASON="ok", NOTE_DELIVERED="yes"), None,
                                 [f"FAILED for {DAY}: deliver stopped on an error in a mail provider call or the clock "
                                  "(deliver: failed, 2 emails created)"]),
    "jobs-list-unreadable": (_route(PUSH_RESULT="failure", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), "FAIL",
                             [f"FAILED for {DAY} at push / a step the run's jobs list did not name"]),
    # a value that is not a plain word or number is never trusted (and never printed)
    "hostile-outputs": (_route(NOTE_STATUS="sent\n@everyone", NOTE_EMAILS="3; rm -rf /", NOTE_DATE="x\ny",
                               NOTE_REASON="ok"), None,
                        [f"FAILED for {DAY} at note / Deliver the morning note (status none, 0 emails created)"]),
}
AT = f"{DAY} 08:30"


def _receipt(tmp_path, env_over, jobs, at=AT, **issue):
    """One run of the step on a fresh issue state; returns (result, gh calls, body file, summary file)."""
    rec = Receipt(tmp_path, jobs=jobs, **issue)
    r, calls = rec.run(env_over, at)
    return r, calls, rec.body, rec.summary


@pytest.mark.parametrize("case", list(CASES))
def test_the_receipt_classifies_each_run_into_one_line(tmp_path, case):
    env_over, jobs, want = CASES[case]
    r, calls, body, summary = _receipt(tmp_path, env_over, jobs)
    assert r.returncode == 0, r.stdout + r.stderr
    text = body.read_text()
    assert text == "\n".join(want) + "\n\nRun: https://github.com/o/r/actions/runs/77\n\n@gn0sh\n"
    assert summary.read_text() == text
    assert sum(text.startswith(w) for w in ("SENT: ", "SENT for ", "NOTHING NEW for ", "FAILED for ")) == 1
    api = [c for c in calls if c.startswith("api -X GET ")]
    # the jobs list is read only to name a failed step
    assert len(api) == (1 if jobs is not None else 0), calls
    if api:
        assert api[0] == "api -X GET repos/o/r/actions/runs/77/jobs -f per_page=100"
    # one post, and the R2 pattern reads it back as the arm's day's line
    assert [c.split(" ")[:2] for c in calls].count(["issue", "create"]) == 1
    assert _line_day(want[0]) == env_over["ARM_DAY"]


@pytest.mark.parametrize("open_issue,want", [
    ("", ["issue create --repo o/r --title Morning note receipt --body-file {body}",
          "api -X PUT repos/o/r/issues/31/lock --silent"]),
    ("12", ["api repos/o/r/issues/12 --jq .locked", "issue comment 12 --repo o/r --body-file {body}"])])
def test_the_receipt_goes_to_one_fixed_title_issue(tmp_path, open_issue, want):
    env_over, jobs, _ = CASES["nov-29-quiet"]
    r, calls, body, _ = _receipt(tmp_path, env_over, jobs, open_issue=open_issue)
    assert r.returncode == 0, r.stderr
    assert calls[0].startswith("issue list --repo o/r --state all --app github-actions --search ")
    assert _writes(calls)[1:] == [w.format(body=body) for w in want]
    assert body.read_text().rstrip().endswith("@gn0sh")
    assert "::warning::" not in r.stdout


# ------------------------------------------- receipt/closed-issue-rereads-empty (code review at 7cb423c, should-fix 1)
def test_a_closed_receipt_issue_is_found_reopened_and_its_lines_still_count(tmp_path):
    """Someone closed the issue: the lookup still finds it (--state all), reopens it and reads its lines, so a day it
    already holds gets no second line and no second issue is ever created."""
    d = T
    rec = Receipt(tmp_path, open_issue="12", state="CLOSED",
                  comments=[(BOT, f"SENT: 3 email(s) for {d}\n\nRun: x\n\n@gn0sh\n", f"{d}T07:00:00Z")])
    over = _route(ARM_DAY=d, NOTE_STATUS="published", NOTE_EMAILS="0", NOTE_DATE=d, NOTE_REASON="ok",
                  NOTE_DELIVERED="yes")
    r, calls = rec.run(over, f"{d} 09:00")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "issue reopen 12 --repo o/r" in calls
    assert not [c for c in calls if c.startswith(("issue create", "issue comment"))]
    assert f"receipt for {d} already posted" in r.stdout
    assert json.loads((rec.state / "issue.json").read_text())["state"] == "OPEN"
    # the next day's closing check reads the same issue: T has its line, so no FAILED for it
    r, calls = rec.run(_route(ARM="false", ARM_DAY=_shift(d, 1)), f"{_shift(d, 1)} 01:00")
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"Site day {d} has its receipt." in r.stdout and rec.lines()[1:] == [f"SENT: 3 email(s) for {d}"]


def test_a_closed_receipt_issue_gets_the_new_line_as_a_comment_through_the_lock_guard(tmp_path):
    rec = Receipt(tmp_path, open_issue="12", state="CLOSED", locked="false")
    env_over, _, want = CASES["sent-day"]
    r, calls = rec.run(env_over, AT)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _writes(calls)[1:] == ["issue reopen 12 --repo o/r", "api repos/o/r/issues/12 --jq .locked",
                                  "api -X PUT repos/o/r/issues/12/lock --silent",
                                  f"issue comment 12 --repo o/r --body-file {rec.body}"]
    assert rec.lines()[-1] == want[0]


def test_a_receipt_issue_that_cannot_be_reopened_still_gets_its_line(tmp_path):
    rec = Receipt(tmp_path, open_issue="12", state="CLOSED", reopen_rc=1)
    env_over, _, want = CASES["sent-day"]
    r, calls = rec.run(env_over, AT)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "::warning::The receipt issue #12 could not be reopened" in r.stdout
    assert not [c for c in calls if c.startswith("issue create")] and rec.lines()[-1] == want[0]


def test_an_open_receipt_issue_is_not_reopened(tmp_path):
    env_over, jobs, _ = CASES["nov-29-quiet"]
    _, calls, _, _ = _receipt(tmp_path, env_over, jobs, open_issue="12")
    assert not [c for c in calls if c.startswith("issue reopen")]


def test_the_lookup_prefers_the_open_issue_when_a_closed_one_has_the_same_title():
    """The step's own --jq over issues of the title (newest first, as gh lists them): an open one wins."""
    _need_jq()
    flt = re.search(r"--jq '([^']+)'", RECEIPT["run"].split("find_issue() {", 1)[1]).group(1)
    for issues, want in (([{"number": 40, "title": "Morning note receipt", "state": "CLOSED"},
                           {"number": 12, "title": "Morning note receipt", "state": "OPEN"}], "12 OPEN"),
                         ([{"number": 40, "title": "Morning note receipt", "state": "CLOSED"},
                           {"number": 12, "title": "Morning note receipt", "state": "CLOSED"}], "40 CLOSED"),
                         ([{"number": 41, "title": "Morning note receipt (old)", "state": "OPEN"}], ""),
                         ([], "")):
        out = subprocess.run(["jq", "-r", flt], input=json.dumps(issues), capture_output=True, text=True,
                             env={"PATH": "/usr/bin:/bin", "RECEIPT_TITLE": "Morning note receipt"})
        assert out.returncode == 0 and out.stdout.strip() == want, (issues, out.stdout, out.stderr)


# ------------------------------------- receipt/lookup-failure-loses-own-line (code review at 7cb423c, should-fix 2)
def test_a_lookup_that_fails_once_is_retried_and_the_line_posts(tmp_path):
    rec = Receipt(tmp_path, open_issue="12", list_fail=1)
    env_over, _, want = CASES["sent-day"]
    r, calls = rec.run(env_over, AT)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [c.split(" ")[:2] for c in calls].count(["issue", "list"]) == 2
    assert "::warning::The receipt issue could not be looked up; trying once more." in r.stdout
    assert rec.lines()[-1] == want[0] and not [c for c in calls if c.startswith("issue create")]


@pytest.mark.parametrize("open_issue", ["", "12"])
def test_a_lookup_that_fails_twice_writes_the_line_to_the_summary_and_fails_loudly(tmp_path, open_issue):
    """Never a new issue on a failed lookup (there may be one), and the own line is not lost: it is in the step
    summary, and the step fails (::error::)."""
    rec = Receipt(tmp_path, open_issue=open_issue, list_fail=2)
    env_over, _, want = CASES["tests-only-failure"]
    r, calls = rec.run(env_over, AT)
    assert r.returncode == 1
    assert len(calls) == 2 and all(c.startswith("issue list ") for c in calls), calls
    assert "::error::The receipt issue could not be looked up (twice)" in r.stdout
    assert rec.summary.read_text() == \
        "\n".join(want) + "\n\nNot posted: the receipt issue could not be looked up (twice).\n"
    assert (rec.state / "sleeps").read_text() == "sleep 10\n"


def test_a_lookup_that_fails_twice_for_the_closing_check_only_fails_loudly(tmp_path):
    rec = Receipt(tmp_path, list_fail=2)
    r, calls = rec.run(_route(ARM="false", ARM_DAY=_shift(T, 1)), f"{_shift(T, 1)} 01:00")
    assert r.returncode == 1 and len(calls) == 2 and all(c.startswith("issue list ") for c in calls), calls
    assert "::error::The receipt issue could not be looked up (twice)" in r.stdout
    assert not (rec.state / "issue.json").exists()


def test_a_deferred_failed_line_is_not_summarised_as_final_when_the_lookup_fails(tmp_path):
    rec = Receipt(tmp_path, open_issue="12", list_fail=2, jobs="FAIL")
    r, _ = rec.run(_on(UPDATE_FAILS, T), f"{T} 07:30")
    assert r.returncode == 1
    assert rec.summary.read_text() == (f"FAILED for {T} at update / a step the run's jobs list did not name: not posted "
                                       f"yet; a later armed run may still send {T} before 08:00\n\n"
                                       "Not posted: the receipt issue could not be looked up (twice).\n")


def test_the_r2_read_is_the_issue_body_and_bot_comments_since_the_day_before_yesterday(tmp_path):
    env_over, jobs, _ = CASES["nov-29-quiet"]
    r, calls, _, _ = _receipt(tmp_path, env_over, jobs, open_issue="12")
    assert r.returncode == 0, r.stderr
    bot = '.user.login == "github-actions[bot]" and .user.type == "Bot"'
    first = '(.body // "" | split("\\n") | .[0] // "" | rtrimstr("\\r"))'
    assert calls[1:3] == [f"api repos/o/r/issues/12 --jq select({bot}) | {first}",
                          f"api --paginate repos/o/r/issues/12/comments?since={_shift(DAY, -2)}T00:00:00Z&per_page=100"
                          f" --jq .[] | select({bot}) | {first}"]


# ------------------------------------------- receipt/spoofable-public-thread (security review PR #107 L2): the lock
def test_an_unlocked_receipt_issue_is_locked_before_the_comment(tmp_path):
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, body, _ = _receipt(tmp_path, env_over, jobs, open_issue="12", locked="false")
    assert r.returncode == 0, r.stderr
    assert _writes(calls)[1:] == ["api repos/o/r/issues/12 --jq .locked", "api -X PUT repos/o/r/issues/12/lock --silent",
                                  f"issue comment 12 --repo o/r --body-file {body}"]


def test_a_refused_comment_on_the_locked_issue_unlocks_comments_once_and_relocks(tmp_path):
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, body, _ = _receipt(tmp_path, env_over, jobs, open_issue="12", refuse_comments=1)
    assert r.returncode == 0, r.stderr
    comment = f"issue comment 12 --repo o/r --body-file {body}"
    assert _writes(calls)[1:] == ["api repos/o/r/issues/12 --jq .locked", comment,
                                  "api -X DELETE repos/o/r/issues/12/lock --silent", comment,
                                  "api -X PUT repos/o/r/issues/12/lock --silent"]
    assert "::warning::The comment on the locked receipt issue #12 was refused" in r.stdout


def test_a_comment_refused_twice_fails_the_step_loudly(tmp_path):
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, body, _ = _receipt(tmp_path, env_over, jobs, open_issue="12", refuse_comments=2)
    assert r.returncode != 0
    assert [c.split(" ")[0:2] for c in calls].count(["issue", "comment"]) == 2
    # receipt/unlock-left-open (security delta N1): the issue unlocked for the retry is locked again before the exit
    comment = f"issue comment 12 --repo o/r --body-file {body}"
    assert _writes(calls)[1:] == ["api repos/o/r/issues/12 --jq .locked", comment,
                                  "api -X DELETE repos/o/r/issues/12/lock --silent", comment,
                                  "api -X PUT repos/o/r/issues/12/lock --silent"]
    assert "::error::The receipt comment on issue #12 was refused twice; it is locked again." in r.stdout


def test_every_post_goes_through_the_lock_guard(tmp_path):
    """The own line and a closing-check line in one run: each comment is preceded by the lock read, and an issue
    found unlocked is locked before each (receipt/spoofable-public-thread)."""
    rec = Receipt(tmp_path, open_issue="12", locked="false")
    over = _route(ARM_DAY=_shift(T, 1), NOTE_STATUS="sent", NOTE_EMAILS="2", NOTE_DATE=_shift(T, 1), NOTE_REASON="ok")
    r, calls = rec.run(over, f"{_shift(T, 1)} 06:30")
    assert r.returncode == 0, r.stdout + r.stderr
    w = _writes(calls)[1:]
    assert [c.split(" ")[0:3] for c in w] == [["api", "repos/o/r/issues/12", "--jq"],
                                             ["api", "-X", "PUT"], ["issue", "comment", "12"]] * 2
    assert rec.lines()[1:] == [f"SENT: 2 email(s) for {_shift(T, 1)}", f"FAILED for {T}{CLOSING}"]


@pytest.mark.parametrize("open_issue,locked", [("", "true"), ("12", "false"), ("12", "")])
def test_a_failed_lock_is_a_warning_and_the_receipt_still_posts(tmp_path, open_issue, locked):
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, body, _ = _receipt(tmp_path, env_over, jobs, open_issue=open_issue, locked=locked, lock_rc=1)
    assert r.returncode == 0, r.stderr
    num = open_issue or "31"
    assert f"::warning::The receipt issue #{num} could not be locked" in r.stdout
    assert any(c.startswith(("issue create", f"issue comment {num} ")) for c in calls)


@pytest.mark.parametrize("created", ["", "https://github.com/o/r/issues/x", "https://github.com/o/r/issues/1;id"])
def test_a_new_issue_whose_number_is_unread_is_not_locked_blindly(tmp_path, created):
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, _, _ = _receipt(tmp_path, env_over, jobs, created=created)
    assert r.returncode == 0, r.stderr
    assert not [c for c in calls if "/lock" in c]
    assert "::warning::The new receipt issue's number was not read" in r.stdout


def test_a_new_issue_whose_number_is_unread_gets_no_second_issue_in_the_same_run(tmp_path):
    """The own line creates the issue; the closing check's line in the same run is not posted (no second issue,
    no comment on a guessed number); the next run's closing check reports that day."""
    rec = Receipt(tmp_path, created="https://github.com/o/r/issues/x")
    over = _route(ARM_DAY=_shift(T, 1), NOTE_STATUS="sent", NOTE_EMAILS="2", NOTE_DATE=_shift(T, 1), NOTE_REASON="ok")
    r, calls = rec.run(over, f"{_shift(T, 1)} 06:30")
    assert r.returncode == 0, r.stdout + r.stderr
    assert [c.split(" ")[:2] for c in calls].count(["issue", "create"]) == 1
    assert not [c for c in calls if c.startswith(("issue comment", "api -X PUT"))]
    assert f"::warning::Not posted: FAILED for {T}{CLOSING}" in r.stdout


@pytest.mark.parametrize("listed", ["12 --repo evil/x", "12 open", "12 OPEN --repo evil/x", "x OPEN", "12 MERGED",
                                    "12 OPEN\n13 OPEN", "1234567890 OPEN"])
def test_an_open_issue_number_that_is_not_a_number_fails_before_any_call(tmp_path, listed):
    """The lookup's answer must be exactly "<number> OPEN|CLOSED" (receipt-find): nothing else reaches a gh call."""
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, _, _ = _receipt(tmp_path, env_over, jobs, open_issue=listed)
    assert r.returncode != 0 and len(calls) == 1 and calls[0].startswith("issue list ")
    assert "::error::The receipt issue's number is not a number." in r.stdout


def test_the_runbook_says_only_bot_comments_count():
    text = " ".join((ROOT / "docs" / "ops" / "morning-note.md").read_text(encoding="utf-8").split())
    assert "Only comments by `github-actions[bot]` count" in text and "locked" in text


# ------------------------------------------------------------- R1: only armed send runs speak for themselves
NO_OWN = {
    "unarmed": {"ARM": "false"},
    "arm-output-missing": {"ARM": ""},
    "arm-not-exactly-true": {"ARM": "True"},
    "arm-day-not-a-date": {"ARM_DAY": "today"},
    "arm-day-missing": {"ARM_DAY": ""},
    "dispatch-by-someone-else": {"DISPATCH_ACTOR": "someone"},
    "triggered-by-someone-else": {"TRIGGERING_ACTOR": "someone"},
    "send-note-false": {"SEND_NOTE": "false"},
    "send-note-not-exactly-true": {"SEND_NOTE": "True"},
    "collect-false": {"COLLECT": "false"},
    "push-event": {"EVENT": "push"},
    "pull-request-event": {"EVENT": "pull_request"},
}


@pytest.mark.parametrize("case", list(NO_OWN))
def test_a_run_that_is_not_an_armed_send_run_posts_no_line_of_its_own(tmp_path, case):
    """Before T (no closing check yet): such a run makes no gh call at all, whatever its jobs did."""
    rec = Receipt(tmp_path)
    over = _route(NOTE_STATUS="sent", NOTE_EMAILS="3", NOTE_DATE=DAY, NOTE_REASON="ok", **NO_OWN[case])
    r, calls = rec.run(over, f"{DAY} 07:30")
    assert r.returncode == 0, r.stdout + r.stderr
    assert calls == [] and rec.lines() == []
    assert "no line of its own" in r.stdout


@pytest.mark.parametrize("case", ["unarmed", "dispatch-by-someone-else", "push-event"])
def test_a_run_that_is_not_an_armed_send_run_still_runs_the_closing_check(tmp_path, case):
    """From T on such a run posts only for a day with no line (R5), never a line about its own outcome."""
    rec = Receipt(tmp_path, open_issue="12")
    over = _route(ARM_DAY=_shift(T, 1), NOTE_STATUS="sent", NOTE_EMAILS="3", NOTE_DATE=_shift(T, 1),
                  NOTE_REASON="ok", **NO_OWN[case])
    r, _ = rec.run(over, f"{_shift(T, 1)} 06:00")
    assert r.returncode == 0, r.stdout + r.stderr
    assert rec.lines()[1:] == [f"FAILED for {T}{CLOSING}"]


@pytest.mark.parametrize("extra", [{"GITHUB_RUN_ATTEMPT": "2"}, {"GITHUB_RUN_ATTEMPT": ""},
                                   {"GITHUB_REF": "refs/heads/feature"}])
def test_a_rerun_or_a_branch_run_posts_nothing_at_all(tmp_path, extra):
    """The job's `if` again, in bash: neither an own line nor the closing check (I-receipt part 1)."""
    rec = Receipt(tmp_path, open_issue="12")
    over = _route(ARM_DAY=_shift(T, 1), NOTE_STATUS="sent", NOTE_EMAILS="3", NOTE_DATE=_shift(T, 1), NOTE_REASON="ok")
    r, calls = rec.run(over, f"{_shift(T, 1)} 09:00", **extra)
    assert r.returncode == 0 and calls == [] and "no receipt" in r.stdout


# ------------------------------------------------------------- R2: a day with a line gets no second one
@pytest.mark.parametrize("posted", [f"SENT: 3 email(s) for {DAY}", f"SENT for {DAY}: {ALREADY}",
                                    f"SENT for {DAY} {CLAIMED}",
                                    f"NOTHING NEW for {DAY}: no new records on your lists",
                                    f"FAILED for {DAY} at update / Collect (polite fetch, parse, verify)",
                                    f"FAILED for {DAY}: sending is switched off (MORNING_NOTE_SEND)",
                                    f"FAILED for {DAY}{CLOSING}"])
@pytest.mark.parametrize("own", ["sent-day", "claimed", "update-fails-in-collect", "sent-zero-emails"])
def test_a_day_that_already_has_a_line_gets_no_second_one(tmp_path, posted, own):
    env_over, jobs, _ = CASES[own]
    env_over = {**env_over, "ARM_DAY": DAY, "NOTE_DATE": DAY if env_over["NOTE_DATE"] else ""}
    rec = Receipt(tmp_path, open_issue="12", jobs=jobs,
                  comments=[(BOT, f"{posted}\n\nRun: x\n\n@gn0sh\n", f"{DAY}T12:00:00Z")])
    r, calls = rec.run(env_over, AT)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not [c for c in calls if c.startswith(("issue comment", "issue create", "api -X PUT", "api -X DELETE"))]
    assert f"receipt for {DAY} already posted" in r.stdout


def test_the_issue_body_counts_as_a_line(tmp_path):
    env_over, jobs, _ = CASES["nov-29-quiet"]
    rec = Receipt(tmp_path, open_issue="12", body=f"FAILED for {DAY} at gate / x\r\n\r\nRun: x\r\n\r\n@gn0sh\r\n")
    r, calls = rec.run(env_over, AT)
    assert r.returncode == 0 and not [c for c in calls if c.startswith("issue ")][1:]


@pytest.mark.parametrize("posted", [f"SENT: 3 email(s) for {_shift(DAY, -1)}", f"FAILED for {DAY}0 at x",
                                    f"SENT: 3 email(s) for {DAY}x", f"Note: SENT: 3 email(s) for {DAY}",
                                    f"FAILED for  {DAY} at x"])
def test_only_a_line_that_names_the_day_counts(tmp_path, posted):
    env_over, jobs, _ = CASES["nov-29-quiet"]
    rec = Receipt(tmp_path, open_issue="12", comments=[(BOT, posted, f"{DAY}T12:00:00Z")])
    r, _ = rec.run(env_over, AT)
    assert r.returncode == 0, r.stdout + r.stderr
    assert rec.lines()[-1] == f"NOTHING NEW for {DAY}: no new records on your lists"


# ------------------------------------------------------------- R4: a FAILED waits while the day can still be sent
UPDATE_FAILS = dict(UPDATE_RESULT="failure", PUSH_RESULT="skipped", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped")
SWITCH_FAILS = dict(NOTE_RESULT="failure", NOTE_STATUS="none", NOTE_EMAILS="0")


W = T                                             # a day from T on: R5 covers it, so a FAILED may wait
FAILED_LINE = re.compile(r"^FAILED for ([0-9-]{10})( at |: )")
WAITS = [
    (UPDATE_FAILS, "07:30", False),                                        # the note skipped, before 08:00
    (UPDATE_FAILS, "07:59", False),
    (UPDATE_FAILS, "08:00", True),                                         # at ARM_UNTIL: no later run can arm
    (UPDATE_FAILS, "13:00", True),
    ({**SWITCH_FAILS, "NOTE_DELIVERED": "no"}, "07:30", False),            # the note ran, Deliver never started
    ({**SWITCH_FAILS, "NOTE_DELIVERED": "no"}, "08:10", True),
    ({**SWITCH_FAILS, "NOTE_DELIVERED": "yes"}, "07:30", True),            # Deliver started: it may have written
    ({**SWITCH_FAILS, "NOTE_DELIVERED": ""}, "07:30", True),               # the job died before its outcome step
    ({**SWITCH_FAILS, "NOTE_DELIVERED": "No"}, "07:30", True),             # anything but exactly "no"
    ({"NOTE_RESULT": "cancelled", "NOTE_DELIVERED": ""}, "07:30", True),
    ({"NOTE_RESULT": "failure", "NOTE_STATUS": "failed", "NOTE_EMAILS": "2", "NOTE_DATE": "D",
      "NOTE_DELIVERED": "yes"}, "05:00", True),                            # a partial day reads FAILED at once
    ({"NOTE_STATUS": "sent", "NOTE_EMAILS": "0", "NOTE_DATE": "D", "NOTE_DELIVERED": "yes"}, "05:00", True),
]


def _on(over: dict, d: str) -> dict:
    return _route(ARM_DAY=d, **{k: (d if v == "D" else v) for k, v in over.items()})


@pytest.mark.parametrize("over,at,posts", WAITS)
def test_a_failed_line_waits_until_no_later_run_can_send_the_day(tmp_path, over, at, posts):
    rec = Receipt(tmp_path, open_issue="12", jobs="FAIL")
    r, calls = rec.run(_on(over, W), f"{W} {at}")
    assert r.returncode == 0, r.stdout + r.stderr
    posted = [c for c in calls if c.startswith(("issue comment", "issue create"))]
    assert len(posted) == (1 if posts else 0), calls
    if posts:
        assert FAILED_LINE.match(rec.lines()[-1]).group(1) == W
    else:
        assert f"FAILED for {W}" in r.stdout and \
            f": not posted yet; a later armed run may still send {W} before 08:00" in r.stdout


@pytest.mark.parametrize("over,at,posts", WAITS)
def test_before_t_a_failed_line_never_waits(tmp_path, over, at, posts):
    """receipt/deferred-lost-before-T (security L2): R5 never checks a day before T, so a FAILED deferred there would
    be lost when no later armed run comes; before T every FAILED is posted at once."""
    assert DAY < T
    rec = Receipt(tmp_path, open_issue="12", jobs="FAIL")
    r, calls = rec.run(_on(over, DAY), f"{DAY} {at}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert len([c for c in calls if c.startswith(("issue comment", "issue create"))]) == 1, calls
    assert FAILED_LINE.match(rec.lines()[-1]).group(1) == DAY and "not posted yet" not in r.stdout


def test_a_failed_line_for_an_earlier_day_is_posted_at_once(tmp_path):
    """D is the arm's day, not the day the receipt runs: a run armed on D that ends after midnight is past D's 08:00."""
    rec = Receipt(tmp_path, open_issue="12", jobs=COLLECT_FAILS)
    r, _ = rec.run(_route(ARM_DAY=_shift(DAY, -1), **UPDATE_FAILS), f"{DAY} 00:30")
    assert r.returncode == 0, r.stdout + r.stderr
    assert rec.lines()[-1] == f"FAILED for {_shift(DAY, -1)} at update / Collect (polite fetch, parse, verify)"


# ------------------------------------------------------------- R5: the closing check
UNARMED = _route(ARM="false")


def test_closing_check_yesterday_with_no_line_gets_one_failed(tmp_path):
    rec = Receipt(tmp_path, open_issue="12")
    r, _ = rec.run({**UNARMED, "ARM_DAY": _shift(T, 1)}, f"{_shift(T, 1)} 01:00")
    assert r.returncode == 0, r.stdout + r.stderr
    assert rec.lines()[1:] == [f"FAILED for {T}{CLOSING}"]
    body = json.loads((rec.state / "comments.json").read_text())[-1]["body"]
    assert body == f"FAILED for {T}{CLOSING}\n\nRun: https://github.com/o/r/actions/runs/77\n\n@gn0sh\n"
    # and only once: the next run finds it
    r, calls = rec.run({**UNARMED, "ARM_DAY": _shift(T, 1)}, f"{_shift(T, 1)} 04:00")
    assert r.returncode == 0 and not [c for c in calls if c.startswith("issue comment")]
    assert f"Site day {T} has its receipt." in r.stdout


@pytest.mark.parametrize("at,want", [("07:59", []), ("08:00", [T]), ("15:00", [T])])
def test_closing_check_covers_today_only_from_arm_until(tmp_path, at, want):
    rec = Receipt(tmp_path, open_issue="12")
    r, calls = rec.run({**UNARMED, "ARM_DAY": T}, f"{T} {at}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert rec.lines()[1:] == [f"FAILED for {d}{CLOSING}" for d in want]
    if not want:
        assert calls == []                      # yesterday is before T, today still open: nothing to check


def test_closing_check_posts_yesterday_then_today_each_once(tmp_path):
    rec = Receipt(tmp_path, open_issue="12")
    for at in ("09:00", "14:00"):
        r, _ = rec.run({**UNARMED, "ARM_DAY": _shift(T, 1)}, f"{_shift(T, 1)} {at}")
        assert r.returncode == 0, r.stdout + r.stderr
    assert rec.lines()[1:] == [f"FAILED for {T}{CLOSING}", f"FAILED for {_shift(T, 1)}{CLOSING}"]


@pytest.mark.parametrize("at", [f"{_shift(T, -1)} 09:00", f"{_shift(T, -1)} 23:59", f"{T} 00:00", f"{T} 07:00"])
def test_closing_check_never_covers_a_day_before_t(tmp_path, at):
    rec = Receipt(tmp_path, open_issue="12")
    r, calls = rec.run({**UNARMED, "ARM_DAY": at[:10]}, at)
    assert r.returncode == 0, r.stdout + r.stderr
    assert calls == [] and rec.lines()[1:] == []


@pytest.mark.parametrize("user", [{"login": "someone", "type": "User"}, {"login": "dependabot[bot]", "type": "Bot"},
                                  {"login": "github-actions[bot]", "type": "User"},
                                  {"login": "github-actions", "type": "Bot"}])
def test_closing_check_counts_no_comment_but_github_actions_own(tmp_path, user):
    """A person's (or another app's) comment naming the day is not its line: the day still gets its FAILED."""
    rec = Receipt(tmp_path, open_issue="12", comments=[(user, f"SENT: 4 email(s) for {T}\n\n@gn0sh", f"{T}T12:00:00Z")])
    r, _ = rec.run({**UNARMED, "ARM_DAY": _shift(T, 1)}, f"{_shift(T, 1)} 01:00")
    assert r.returncode == 0, r.stdout + r.stderr
    assert rec.lines()[-1] == f"FAILED for {T}{CLOSING}"


def test_an_issue_opened_by_someone_else_is_not_read_as_a_line(tmp_path):
    rec = Receipt(tmp_path, open_issue="12", body=f"SENT: 4 email(s) for {T}")
    issue = json.loads((rec.state / "issue.json").read_text())
    (rec.state / "issue.json").write_text(json.dumps({**issue, "user": {"login": "someone", "type": "User"}}))
    r, _ = rec.run({**UNARMED, "ARM_DAY": _shift(T, 1)}, f"{_shift(T, 1)} 01:00")
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads((rec.state / "comments.json").read_text())[-1]["body"].startswith(f"FAILED for {T}{CLOSING}")


@pytest.mark.parametrize("fail", ["comments", "body"])
def test_a_failed_read_posts_the_own_line_and_skips_the_closing_check(tmp_path, fail):
    rec = Receipt(tmp_path, open_issue="12", read_fail=fail)
    d = _shift(T, 1)
    r, _ = rec.run(_route(ARM_DAY=d, NOTE_STATUS="sent", NOTE_EMAILS="2", NOTE_DATE=d, NOTE_REASON="ok"), f"{d} 09:00")
    assert r.returncode == 0, r.stdout + r.stderr
    assert rec.lines()[1:] == [f"SENT: 2 email(s) for {d}"]      # no FAILED for T, none for today
    assert "::warning::The receipt issue's lines could not be read" in r.stdout


def test_a_failed_read_still_respects_a_line_it_did_read(tmp_path):
    """The body read the day's line before the comments read failed: no duplicate (I-receipt part 1)."""
    d = _shift(T, 1)
    rec = Receipt(tmp_path, open_issue="12", read_fail="comments", body=f"SENT: 1 email(s) for {d}")
    r, calls = rec.run(_route(ARM_DAY=d, NOTE_STATUS="published", NOTE_EMAILS="0", NOTE_DATE=d, NOTE_REASON="ok"),
                       f"{d} 06:00")
    assert r.returncode == 0 and not [c for c in calls if c.startswith("issue comment")]


def test_a_malformed_window_fails_loudly_and_posts_nothing(tmp_path):
    rec = Receipt(tmp_path, open_issue="12")
    for k, v in (("ARM_UNTIL", "8:00"), ("CUTOFF_FROM", "2026-12-2"), ("SITE_TZ", "")):
        r, calls = rec.run(_route(), AT, **{k: v})
        assert r.returncode == 1 and calls == [] and "::error::could not read the site time" in r.stdout, k


# ------------------------------------------------------------- the day simulator (FX9: six days)
def _arm(tmp_path, at: str, event: str) -> dict:
    """The arm job's real step at site time `at`: its send and day outputs."""
    step = JOBS["arm"]["steps"][0]
    out = tmp_path / f"arm-{_site_epoch(at)}-{event}"
    env = {k: v for k, v in step["env"].items() if "${{" not in str(v)}
    env.update({"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "GITHUB_OUTPUT": str(out), "FAKE_EPOCH": str(_site_epoch(at)),
                "EVENT": event, "LINE": ""})
    r = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
    return dict(ln.split("=", 1) for ln in out.read_text().splitlines())


def _outcome_of(kind: str, day: str) -> dict:
    """The note path's results and the note's outputs for one kind of run whose note job ran."""
    ok = dict(GATE_RESULT="success", UPDATE_RESULT="success", PUSH_RESULT="success", DEPLOY_RESULT="success",
              TESTS_RESULT="success", HELD="no", NOTE_RESULT="success", NOTE_DATE=day, NOTE_REASON="ok",
              NOTE_DELIVERED="yes", NOTE_EMAILS="0")
    word, _, n = kind.partition(" ")
    if word == "sent":
        return {**ok, "NOTE_STATUS": "sent", "NOTE_EMAILS": n}
    if word == "published":
        return {**ok, "NOTE_STATUS": "published"}
    if word == "partial":                                 # n emails created, then the provider failed
        return {**ok, "NOTE_RESULT": "failure", "NOTE_STATUS": "failed", "NOTE_EMAILS": n}
    if word == "missed":                                  # deliver refused after latest_send
        return {**ok, "NOTE_RESULT": "failure", "NOTE_STATUS": "missed"}
    if word == "update-fails":
        return {**ok, "UPDATE_RESULT": "failure", "PUSH_RESULT": "skipped", "DEPLOY_RESULT": "skipped",
                "HELD": "", "NOTE_RESULT": "skipped"}
    if word == "gate-fails":
        return {**ok, "GATE_RESULT": "failure", "UPDATE_RESULT": "skipped", "PUSH_RESULT": "skipped",
                "DEPLOY_RESULT": "skipped", "TESTS_RESULT": "skipped", "HELD": "", "NOTE_RESULT": "skipped"}
    raise AssertionError(kind)


class Day:
    """Runs of the workflow over time against one receipt issue: each run's arm step at its start, the note job only
    where the workflow would run it (a send route, armed), then the receipt step at its end."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.rec = Receipt(tmp_path)

    def run(self, start: str, end: str, kind: str, pc: bool = False):
        event = "workflow_dispatch" if pc else "schedule"
        arm = _arm(self.tmp, start, event)
        over = _route(ARM=arm["send"], ARM_DAY=arm["day"], EVENT=event,
                      SEND_NOTE="true" if pc else "", COLLECT="true" if pc else "",
                      DISPATCH_ACTOR="gn0sh" if pc else "someone", TRIGGERING_ACTOR="gn0sh" if pc else "someone")
        res = _outcome_of(kind, arm["day"])
        if arm["send"] != "true" and res["NOTE_RESULT"] != "skipped":
            # the note job's `if` needs the arm: it is skipped, and its outputs are empty
            res.update(NOTE_RESULT="skipped", NOTE_STATUS="", NOTE_EMAILS="", NOTE_DATE="", NOTE_REASON="",
                       NOTE_DELIVERED="")
        over.update(res)
        r, calls = self.rec.run(over, end)
        assert r.returncode == 0, r.stdout + r.stderr
        return arm, r, calls

    def day(self, d: str) -> list:
        return [ln for ln in self.rec.lines() if _line_day(ln) == d]


def _line_day(line: str):
    """The day a line belongs to, by the step's own R2 pattern (ADR 0015 Amendment R2), else None."""
    m = re.match(r"^(SENT: [0-9]{1,6} email\(s\) for|SENT for|NOTHING NEW for|FAILED for) "
                 r"([0-9]{4}-[0-9]{2}-[0-9]{2})([: ]|$)", line)
    return m.group(2) if m else None


def test_day_1_before_t_the_unarmed_pc_run_then_an_armed_0730_run_sends(tmp_path):
    sim, d = Day(tmp_path), _shift(T, -1)
    arm, r, calls = sim.run(f"{d} 03:07", f"{d} 04:30", "sent 3", pc=True)
    assert arm["send"] == "false" and calls == [] and sim.rec.lines() == []        # posts nothing about itself
    arm, _, _ = sim.run(f"{d} 07:30", f"{d} 09:30", "sent 3")
    assert arm == {"send": "true", "day": d}
    assert sim.day(d) == [f"SENT: 3 email(s) for {d}"]
    sim.run(f"{T} 09:00", f"{T} 10:00", "sent 3")                                  # the next day's closing check
    assert sim.day(d) == [f"SENT: 3 email(s) for {d}"]


def test_day_2_after_t_a_0100_run_sends_and_the_pc_run_ends_sent_0(tmp_path):
    sim, d = Day(tmp_path), T
    sim.run(f"{d} 01:00", f"{d} 02:40", "sent 3")
    arm, r, _ = sim.run(f"{d} 03:07", f"{d} 04:40", "sent 0", pc=True)
    assert arm == {"send": "true", "day": d} and f"receipt for {d} already posted" in r.stdout
    sim.run(f"{_shift(d, 1)} 09:00", f"{_shift(d, 1)} 10:00", "sent 1")
    assert sim.day(d) == [f"SENT: 3 email(s) for {d}"]


def test_day_3_after_t_a_0100_run_fails_in_update_and_a_0400_run_sends(tmp_path):
    sim, d = Day(tmp_path), T
    _, r, _ = sim.run(f"{d} 01:00", f"{d} 01:40", "update-fails")
    assert sim.day(d) == [] and "not posted yet" in r.stdout
    sim.run(f"{d} 04:00", f"{d} 05:50", "sent 2")
    sim.run(f"{d} 09:00", f"{d} 10:00", "sent 2")
    sim.run(f"{_shift(d, 1)} 09:00", f"{_shift(d, 1)} 10:00", "sent 1")
    assert sim.day(d) == [f"SENT: 2 email(s) for {d}"]


PARTIAL = "deliver stopped on an error in a mail provider call or the clock (deliver: failed, 2 emails created)"


def test_day_4_a_partial_0100_run_then_a_0710_run_ends_published(tmp_path):
    sim, d = Day(tmp_path), T
    sim.run(f"{d} 01:00", f"{d} 02:10", "partial 2")
    assert sim.day(d) == [f"FAILED for {d}: {PARTIAL}"]
    _, r, _ = sim.run(f"{d} 07:10", f"{d} 08:50", "published")
    assert f"receipt for {d} already posted" in r.stdout
    sim.run(f"{_shift(d, 1)} 09:00", f"{_shift(d, 1)} 10:00", "sent 1")
    assert sim.day(d) == [f"FAILED for {d}: {PARTIAL}"]


def test_day_5_every_run_unarmed_or_failing_before_deliver(tmp_path):
    sim, d = Day(tmp_path), T
    sim.run(f"{d} 01:00", f"{d} 01:40", "update-fails")
    sim.run(f"{d} 03:07", f"{d} 03:20", "gate-fails", pc=True)
    sim.run(f"{d} 05:00", f"{d} 05:30", "update-fails")
    assert sim.day(d) == []                                                  # nothing before 08:00
    arm, _, _ = sim.run(f"{d} 09:10", f"{d} 10:50", "sent 2")                # unarmed: its note never runs
    assert arm["send"] == "false"
    assert sim.day(d) == [f"FAILED for {d}{CLOSING}"]                        # one FAILED from the next run
    _, _, calls = sim.run(f"{d} 15:00", f"{d} 16:30", "sent 2")
    assert not [c for c in calls if c.startswith(("issue comment", "issue create"))]   # none from the run after
    sim.run(f"{_shift(d, 1)} 01:00", f"{_shift(d, 1)} 02:30", "sent 1")
    assert sim.day(d) == [f"FAILED for {d}{CLOSING}"]
    assert sim.day(_shift(d, 1)) == [f"SENT: 1 email(s) for {_shift(d, 1)}"]


def test_day_6_a_0750_run_ends_missed_at_1005(tmp_path):
    sim, d = Day(tmp_path), T
    arm, _, _ = sim.run(f"{d} 07:50", f"{d} 10:05", "missed")
    assert arm == {"send": "true", "day": d}
    assert sim.day(d) == [f"FAILED for {d}: it was past the latest send time, and a note is never sent late (deliver: "
                          "missed, 0 emails created)"]
    sim.run(f"{d} 13:07", f"{d} 14:30", "sent 1")
    sim.run(f"{_shift(d, 1)} 01:00", f"{_shift(d, 1)} 02:00", "sent 1")
    assert len(sim.day(d)) == 1


SWITCH_STEP = "Check the send switch is exactly 'true'"


def test_the_note_job_checks_the_switch_exactly_before_anything_else_runs():
    names = list(_steps("note"))
    assert names[:3] == ["Mask the canary ids", SWITCH_STEP, "Check out this run's commit"]
    assert _steps("note")[SWITCH_STEP]["env"] == {"E": "${{ vars.MORNING_NOTE_SEND }}"}


@pytest.mark.parametrize("value,code", [("true", 0), ("True", 2), ("TRUE", 2), ("", 2), ("false", 2), ("true ", 2)])
def test_the_send_switch_check_fails_loudly_unless_exactly_true(value, code):
    """note-switch/case-insensitive: GitHub's == ignores case, so 'True' passes the job's `if`; Deliver's exact bash
    check would then make a dry run that exits 0 every day. This step fails instead (note-failed, receipt FAILED)."""
    r = subprocess.run(["bash", "-e", "-c", _steps("note")[SWITCH_STEP]["run"]],
                       env={"PATH": "/usr/bin:/bin", "E": value}, capture_output=True, text=True, timeout=10)
    assert r.returncode == code
    assert ("::error::MORNING_NOTE_SEND is not exactly 'true'" in r.stdout) == bool(code)


def test_the_receipt_names_the_arm_s_day_when_the_note_never_ran(tmp_path):
    """R1: D is the arm job's day (the note's date may be empty when the note never ran)."""
    env_over, jobs, want = CASES["update-fails-in-collect"]
    assert env_over["NOTE_DATE"] == "" and env_over["ARM_DAY"] == DAY
    r, _, body, _ = _receipt(tmp_path, env_over, jobs)
    assert r.returncode == 0 and body.read_text().splitlines()[0] == want[0]
