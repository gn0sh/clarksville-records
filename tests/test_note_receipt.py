"""Note reliability (docs/postmortems/morning-note-misses.md, fixes 1 and 2), daily-update.yml:
- the tests job: the full suite runs beside update, off the morning note's path (push, deploy and note never wait on
  it), and opens one fixed-title issue when it fails; every content check that guards the site or the email stays
  blocking in update and note, the real-data privacy tests included (update's "Privacy tests on this run's data");
- the note job's outcome step: deliver's status word, its emails count and the plan's reason as job outputs, each
  checked against a fixed pattern;
- the receipt job: on every morning-note run, exactly one SENT / NOTHING NEW / FAILED line (plus an "Also" line when
  only the tests failed) on one fixed-title issue, ending with @gn0sh. Its classifier is inline in the step (the job
  has no checkout), so these tests take the step's text from the YAML and run it with stub results, a stub gh (the
  run's jobs list from a file) and the real jq. No test sends a request anywhere."""
import json
import os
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
RECEIPT_IF = ("always() && github.event_name == 'workflow_dispatch' && inputs.send_note == true && "
              "inputs.collect == true && github.actor == 'gn0sh' && github.ref == 'refs/heads/main'")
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
                                       for k in ("status", "emails", "date", "reason")}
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
     {"status": "sent", "emails": "2", "date": DAY, "reason": "ok"}),
    (SUMMARY.format(d=DAY, s="no-send", why=" (the plan says send false)", n=0, m=0), {"reason": "quiet"},
     {"status": "no-send", "emails": "0", "date": DAY, "reason": "quiet"}),
    (SUMMARY.format(d=DAY, s="failed", why=" (the provider call failed at: subscriber listing)", n=1, m=3) + "\n",
     {"reason": "ok"}, {"status": "failed", "emails": "1", "date": DAY, "reason": "ok"}),
    (f"morning note {DAY}: dry run, no connection opened, nothing sent\nplan: send false (quiet); 0 edition(s)\n",
     {"reason": "quiet"}, {"status": "dry-run", "emails": "0", "date": DAY, "reason": "quiet"}),
    (None, None, {"status": "none", "emails": "0", "date": "", "reason": ""}),           # Deliver never ran
    # nothing but deliver's own summary line counts, and a value that does not match its pattern is never written
    ("status=sent\nemails=9\nmorning note 2026-11-29: sent\nmorning note x: sent; emails created 3; recipients in total 3",
     {"reason": "ok\nstatus=sent"}, {"status": "none", "emails": "0", "date": "", "reason": ""}),
    ("", "{not json", {"status": "none", "emails": "0", "date": "", "reason": ""}),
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

def test_the_receipt_needs_every_job_and_runs_on_the_morning_route_only():
    job = JOBS["receipt"]
    assert job["needs"] == ["gate", "update", "tests", "push", "deploy", "note"]
    # arm (ADR 0015) is upstream of note, so the receipt waits on it too; note-missed runs at the start, on its own
    assert set(job["needs"]) == set(JOBS) - {"receipt", "note-failed", "gate-failed", "note-missed", "arm"}
    assert "arm" in _upstream("receipt")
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
    assert all(str(v).startswith("${{") or k in ("RECEIPT_TITLE", "SITE_TZ") for k, v in step["env"].items())
    assert step["env"]["RECEIPT_TITLE"] == "Morning note receipt"
    site = yaml.safe_load((ROOT / "config" / "site.yml").read_text(encoding="utf-8"))
    assert step["env"]["SITE_TZ"] == site["site_timezone"]
    assert "--app github-actions" in run and run.count('--body-file "$body"') == 3


def _route(**over):
    return {"GATE_RESULT": "success", "UPDATE_RESULT": "success", "PUSH_RESULT": "success",
            "DEPLOY_RESULT": "success", "NOTE_RESULT": "success", "TESTS_RESULT": "success", "HELD": "no",
            "DEPLOY_LOCK": "true", "SEND": "true", "NOTE_STATUS": "", "NOTE_EMAILS": "", "NOTE_DATE": "",
            "NOTE_REASON": "", **over}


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

CASES = {
    # the brief's six
    "update-fails-in-collect": (_route(UPDATE_RESULT="failure", PUSH_RESULT="skipped", DEPLOY_RESULT="skipped",
                                       NOTE_RESULT="skipped"), COLLECT_FAILS,
                                [f"FAILED for {DAY} at update / Collect (polite fetch, parse, verify)"]),
    "nov-29-quiet": (_route(NOTE_STATUS="no-send", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="quiet"), None,
                     [f"NOTHING NEW for {DAY}: no new records on your lists"]),
    "unselectable": (_route(NOTE_STATUS="no-send", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="unselectable"), None,
                     [f"NOTHING NEW for {DAY}: no new records on your lists"]),
    "sent-day": (_route(NOTE_STATUS="sent", NOTE_EMAILS="3", NOTE_DATE="2026-11-26", NOTE_REASON="ok"), None,
                 ["SENT: 3 email(s) for 2026-11-26"]),
    "claimed-zero": (_route(NOTE_STATUS="claimed", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="ok"), None,
                     [f"FAILED for {DAY} at note / Deliver the morning note (status claimed, 0 emails created)"]),
    "tests-only-failure": (_route(TESTS_RESULT="failure", NOTE_STATUS="sent", NOTE_EMAILS="1", NOTE_DATE=DAY,
                                  NOTE_REASON="ok"), None,
                           [f"SENT: 1 email(s) for {DAY}", "Also: the test suite failed (the note was not affected)"]),
    "note-skipped-deploy-failed": (_route(DEPLOY_RESULT="failure", NOTE_RESULT="skipped"), DEPLOY_FAILS,
                                   [f"FAILED for {DAY} at deploy / Deploy to GitHub Pages"]),
    # and the edges around them
    "quiet-and-tests-failed": (_route(TESTS_RESULT="failure", NOTE_STATUS="no-send", NOTE_EMAILS="0", NOTE_DATE=DAY,
                                      NOTE_REASON="backfill"), None,
                               [f"NOTHING NEW for {DAY}: no new records on your lists",
                                "Also: the test suite failed (the note was not affected)"]),
    "sent-zero-emails": (_route(NOTE_STATUS="sent", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="ok"), None,
                         [f"FAILED for {DAY} at note / Deliver the morning note (status sent, 0 emails created)"]),
    # receipt/sent-zero-false-failed: records were new, and no recipient's lists or seats selected an edition
    "none-due": (_route(NOTE_STATUS="none-due", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="ok"), None,
                 [f"NOTHING NEW for {DAY}: no new records on your lists"]),
    "none-due-and-tests-failed": (_route(TESTS_RESULT="failure", NOTE_STATUS="none-due", NOTE_EMAILS="0",
                                         NOTE_DATE=DAY, NOTE_REASON="ok"), None,
                                  [f"NOTHING NEW for {DAY}: no new records on your lists",
                                   "Also: the test suite failed (the note was not affected)"]),
    "none-due-but-note-failed": (_route(NOTE_RESULT="failure", NOTE_STATUS="none-due", NOTE_EMAILS="0", NOTE_DATE=DAY,
                                        NOTE_REASON="ok"),
                                 [_job("note", SETUP + [("Deliver the morning note", "failure"),
                                                        (OUTCOME_STEP, "success")])],
                                 [f"FAILED for {DAY} at note / Deliver the morning note"]),
    # receipt/none-due-masks-tag-loss: seat tags only, no list tag; deliver exits 2, so the note job fails
    "no-list-tags": (_route(NOTE_RESULT="failure", NOTE_STATUS="no-list-tags", NOTE_EMAILS="0", NOTE_DATE=DAY,
                            NOTE_REASON="ok"),
                     [_job("note", SETUP + [("Deliver the morning note", "failure"), (OUTCOME_STEP, "success")])],
                     [f"FAILED for {DAY} at note / Deliver the morning note"]),
    "no-list-tags-even-with-a-green-note": (_route(NOTE_STATUS="no-list-tags", NOTE_EMAILS="0", NOTE_DATE=DAY,
                                                   NOTE_REASON="ok"), None,
                                            [f"FAILED for {DAY} at note / Deliver the morning note "
                                             "(status no-list-tags, 0 emails created)"]),
    "quiet-but-sender-disabled": (_route(NOTE_STATUS="disabled", NOTE_EMAILS="0", NOTE_DATE=DAY, NOTE_REASON="quiet"),
                                  None, [f"FAILED for {DAY} at note / Deliver the morning note "
                                         "(status disabled, 0 emails created)"]),
    "missed-note-failed": (_route(NOTE_RESULT="failure", NOTE_STATUS="missed", NOTE_EMAILS="0", NOTE_DATE=DAY,
                                  NOTE_REASON="ok"),
                           [_job("note", SETUP + [("Deliver the morning note", "failure"), (OUTCOME_STEP, "success")])],
                           [f"FAILED for {DAY} at note / Deliver the morning note"]),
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
                    [f"FAILED for {DAY} at update / held: the published-facts check (I-pub tripwire) held the deploy, "
                     "so no note"]),
    "update-held-output-missing": (_route(HELD="", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), None,
                                   [f"FAILED for {DAY} at update / held: the published-facts check (I-pub tripwire) "
                                    "held the deploy, so no note"]),
    # a deploy lock that is not exactly 'true' passes deploy's case-insensitive `if` and fails its bash check
    "deploy-lock-wrong-case": (_route(DEPLOY_LOCK="True", DEPLOY_RESULT="failure", NOTE_RESULT="skipped"),
                               [_job("deploy", [("Set up job", "success"),
                                                ("Check the deploy lock is exactly 'true'", "failure"),
                                                ("Deploy to GitHub Pages", "skipped")])],
                               [f"FAILED for {DAY} at deploy / Check the deploy lock is exactly 'true'"]),
    "deploy-skipped-otherwise": (_route(DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), None,
                                 [f"FAILED for {DAY} at deploy / not run"]),
    # note-switch/case-insensitive: MORNING_NOTE_SEND 'True' runs the note job, which now fails at its first check
    "send-switch-wrong-case": (_route(SEND="True", NOTE_RESULT="failure", NOTE_STATUS="none", NOTE_EMAILS="0"),
                               [_job("note", [("Set up job", "success"), ("Mask the canary ids", "success"),
                                              ("Check the send switch is exactly 'true'", "failure"),
                                              ("Deliver the morning note", "skipped"), (OUTCOME_STEP, "success")])],
                               [f"FAILED for {DAY} at note / Check the send switch is exactly 'true'"]),
    "deploy-locked": (_route(DEPLOY_LOCK="", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), None,
                      [f"FAILED for {DAY} at deploy / not run: the deploy switch is off"]),
    "send-switch-off": (_route(SEND="false", NOTE_RESULT="skipped"), None,
                        [f"FAILED for {DAY} at note / not run: the send switch is off"]),
    "jobs-list-unreadable": (_route(PUSH_RESULT="failure", DEPLOY_RESULT="skipped", NOTE_RESULT="skipped"), "FAIL",
                             [f"FAILED for {DAY} at push / a step the run's jobs list did not name"]),
    # a value that is not a plain word or number is never trusted (and never printed)
    "hostile-outputs": (_route(NOTE_STATUS="sent\n@everyone", NOTE_EMAILS="3; rm -rf /", NOTE_DATE="x\ny",
                               NOTE_REASON="ok"), None,
                        [f"FAILED for {DAY} at note / Deliver the morning note (status none, 0 emails created)"]),
}


def _receipt(tmp_path, env_over, jobs, open_issue="", locked="true", lock_rc=0, refuse_comments=0,
             created="https://github.com/o/r/issues/31"):
    """Runs the receipt step with a stub gh: `locked` is what the issue read says, `lock_rc` the lock call's exit,
    `refuse_comments` how many comments in a row GitHub refuses, `created` what `gh issue create` prints."""
    _need_jq()
    bindir, calls = tmp_path / "bin", tmp_path / "gh-calls"
    bindir.mkdir()
    jobs_file = tmp_path / "jobs.json"
    if isinstance(jobs, list):
        jobs_file.write_text(json.dumps({"total_count": len(jobs), "jobs": jobs}))
    api = ('echo "HTTP 502" >&2; exit 1' if jobs == "FAIL" else
           f'cat "{jobs_file}"' if isinstance(jobs, list) else 'echo "unexpected jobs call" >&2; exit 9')
    refused = tmp_path / "refused"
    (bindir / "gh").write_text("#!/bin/bash\n"
                               f'printf "%s\\n" "$*" >> "{calls}"\n'
                               'case "$*" in\n'
                               f'  "api -X GET "*/actions/runs/*) {api} ;;\n'
                               f'  "api -X PUT "*/lock" --silent") exit {lock_rc} ;;\n'
                               '  "api -X DELETE "*/lock" --silent") exit 0 ;;\n'
                               f'  "api repos/"*" --jq .locked") echo "{locked}" ;;\n'
                               '  api*) echo "unexpected api call" >&2; exit 9 ;;\n'
                               f'  "issue list"*) echo "{open_issue}" ;;\n'
                               f'  "issue create"*) echo "{created}" ;;\n'
                               f'  "issue comment"*) n=$(cat "{refused}" 2> /dev/null || echo 0)\n'
                               f'    if [ "$n" -lt {refuse_comments} ]; then echo $((n + 1)) > "{refused}"; '
                               'echo "GraphQL: Unable to create comment because issue is locked." >&2; exit 1; fi ;;\n'
                               'esac\n'
                               'exit 0\n')
    real_date = shutil.which("date")
    (bindir / "date").write_text(f'#!/bin/bash\nif [ "$1" = +%F ]; then echo {DAY}; exit 0; fi\nexec "{real_date}" "$@"\n')
    for f in ("gh", "date"):
        (bindir / f).chmod(0o755)
    runner = tmp_path / "runner"
    runner.mkdir()
    summary = tmp_path / "summary.md"
    step = JOBS["receipt"]["steps"][0]
    env = {k: v for k, v in step["env"].items() if "${{" not in str(v)}
    env.update({"PATH": f"{bindir}:/usr/bin:/bin", "GH_TOKEN": "x", "RUNNER_TEMP": str(runner),
                "GITHUB_STEP_SUMMARY": str(summary), "GITHUB_SERVER_URL": "https://github.com",
                "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "77", **env_over})
    assert set(env_over) == {k for k, v in step["env"].items() if "${{" in str(v)} - {"GH_TOKEN"}
    r = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, timeout=30)
    return r, (calls.read_text().splitlines() if calls.exists() else []), runner / "receipt.md", summary


@pytest.mark.parametrize("case", list(CASES))
def test_the_receipt_classifies_each_run_into_one_line(tmp_path, case):
    env_over, jobs, want = CASES[case]
    r, calls, body, summary = _receipt(tmp_path, env_over, jobs)
    assert r.returncode == 0, r.stdout + r.stderr
    text = body.read_text()
    assert text == "\n".join(want) + "\n\nRun: https://github.com/o/r/actions/runs/77\n\n@gn0sh\n"
    assert summary.read_text() == text
    assert sum(text.startswith(w) for w in ("SENT: ", "NOTHING NEW for ", "FAILED for ")) == 1
    api = [c for c in calls if c.startswith("api -X GET ")]
    # the jobs list is read only to name a failed step
    assert len(api) == (1 if jobs is not None else 0), calls
    if api:
        assert api[0] == "api -X GET repos/o/r/actions/runs/77/jobs -f per_page=100"


@pytest.mark.parametrize("open_issue,want", [
    ("", ["issue create --repo o/r --title Morning note receipt --body-file {body}",
          "api -X PUT repos/o/r/issues/31/lock --silent"]),
    ("12", ["api repos/o/r/issues/12 --jq .locked", "issue comment 12 --repo o/r --body-file {body}"])])
def test_the_receipt_goes_to_one_fixed_title_issue(tmp_path, open_issue, want):
    env_over, jobs, _ = CASES["nov-29-quiet"]
    r, calls, body, _ = _receipt(tmp_path, env_over, jobs, open_issue=open_issue)
    assert r.returncode == 0, r.stderr
    assert calls[0].startswith("issue list --repo o/r --state open --app github-actions --search ")
    assert calls[1:] == [w.format(body=body) for w in want]
    assert body.read_text().rstrip().endswith("@gn0sh")
    assert "::warning::" not in r.stdout


# ------------------------------------------- receipt/spoofable-public-thread (security review PR #107 L2): the lock
def test_an_unlocked_receipt_issue_is_locked_before_the_comment(tmp_path):
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, body, _ = _receipt(tmp_path, env_over, jobs, open_issue="12", locked="false")
    assert r.returncode == 0, r.stderr
    assert calls[1:] == ["api repos/o/r/issues/12 --jq .locked", "api -X PUT repos/o/r/issues/12/lock --silent",
                         f"issue comment 12 --repo o/r --body-file {body}"]


def test_a_refused_comment_on_the_locked_issue_unlocks_comments_once_and_relocks(tmp_path):
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, body, _ = _receipt(tmp_path, env_over, jobs, open_issue="12", refuse_comments=1)
    assert r.returncode == 0, r.stderr
    comment = f"issue comment 12 --repo o/r --body-file {body}"
    assert calls[1:] == ["api repos/o/r/issues/12 --jq .locked", comment, "api -X DELETE repos/o/r/issues/12/lock --silent",
                         comment, "api -X PUT repos/o/r/issues/12/lock --silent"]
    assert "::warning::The comment on the locked receipt issue #12 was refused" in r.stdout


def test_a_comment_refused_twice_fails_the_step_loudly(tmp_path):
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, body, _ = _receipt(tmp_path, env_over, jobs, open_issue="12", refuse_comments=2)
    assert r.returncode != 0
    assert [c.split(" ")[0:2] for c in calls].count(["issue", "comment"]) == 2
    # receipt/unlock-left-open (security delta N1): the issue unlocked for the retry is locked again before the exit
    comment = f"issue comment 12 --repo o/r --body-file {body}"
    assert calls[1:] == ["api repos/o/r/issues/12 --jq .locked", comment, "api -X DELETE repos/o/r/issues/12/lock --silent",
                         comment, "api -X PUT repos/o/r/issues/12/lock --silent"]
    assert "::error::The receipt comment on issue #12 was refused twice; it is locked again." in r.stdout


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


def test_an_open_issue_number_that_is_not_a_number_fails_before_any_call(tmp_path):
    env_over, jobs, _ = CASES["sent-day"]
    r, calls, _, _ = _receipt(tmp_path, env_over, jobs, open_issue="12 --repo evil/x")
    assert r.returncode != 0 and len(calls) == 1 and calls[0].startswith("issue list ")


def test_the_runbook_says_only_bot_comments_count():
    text = " ".join((ROOT / "docs" / "ops" / "morning-note.md").read_text(encoding="utf-8").split())
    assert "Only comments by `github-actions[bot]` count" in text and "locked" in text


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


def test_the_receipt_falls_back_to_today_in_site_time_when_the_note_never_ran(tmp_path):
    env_over, jobs, want = CASES["update-fails-in-collect"]
    assert env_over["NOTE_DATE"] == ""
    r, _, body, _ = _receipt(tmp_path, env_over, jobs)
    assert r.returncode == 0 and body.read_text().splitlines()[0] == want[0]
