"""The national workflow (D1, `.github/workflows/national-update.yml`) and the daily deploy's national-data lookup (D2,
`daily-update.yml`): docs/architecture/daylight-national.md 4.4.4 and 4.6, ADR 0013 decision 6, security finding 6
(`national/writer-token-scope`). The collect job is read-only and holds no token; only the push job writes, and only
data/national/** to national-data; every attestation check pins --cert-identity to one workflow file at
refs/heads/main, so an attestation by another workflow or from another branch is refused (run here against a `gh`
stub that matches every constraint the step passes). No test sends a request anywhere."""
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from collector.national import __main__ as cli

ROOT = Path(__file__).resolve().parent.parent
NAT_PATH = ROOT / ".github" / "workflows" / "national-update.yml"
DAILY_PATH = ROOT / ".github" / "workflows" / "daily-update.yml"
NAT_TEXT = NAT_PATH.read_text(encoding="utf-8")
NAT = yaml.safe_load(NAT_TEXT)
DAILY = yaml.safe_load(DAILY_PATH.read_text(encoding="utf-8"))

REPO = "gn0sh/clarksville-records"
NAT_ID = f"https://github.com/{REPO}/.github/workflows/national-update.yml@refs/heads/main"
DAILY_ID = f"https://github.com/{REPO}/.github/workflows/daily-update.yml@refs/heads/main"
SLSA = "https://slsa.dev/provenance/v1"
HELPER_START = "# ---- national-data tree helper:"
HELPER_END = "# ---- end of the national-data tree helper ----"
GATE_STEP = "Check the national-data head"
COLLECT_STEP = "Collect (national, polite fetch)"
FETCH_STEP = "Install packages and check out the gate's national-data head (N)"
VALIDATE_STEP = "Validate the national data"
COMMIT_STEP = "Commit the national data on national-data"
PUSH_STEP = "Push the data commit to national-data"
LOOKUP_STEP = "Find the newest attested national-data"
PUT_STEP = "Put N's data/national beside the build"
SEED_FILES = {"data/national/health.json": "{}\n", "data/national/proposals.json": "[]\n"}


def _steps(wf, job) -> dict:
    return {s.get("name"): s for s in wf["jobs"][job]["steps"]}


def _on(wf):
    return wf.get("on") or wf[True]


def _git(cwd, *args) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                               "GIT_COMMITTER_EMAIL": "t@t"}).stdout.strip()


# ------------------------------------------------------------------------------------------------ shape and pins

def test_triggers_concurrency_and_least_privilege():
    on = _on(NAT)
    assert set(on) == {"schedule", "workflow_dispatch"} and len(on["schedule"]) == 2      # twice daily
    assert NAT["concurrency"] == {"group": "national-collect", "cancel-in-progress": False}
    assert NAT["permissions"] == {}
    jobs = NAT["jobs"]
    assert list(jobs) == ["gate", "collect", "counts", "push", "report"]
    assert jobs["gate"]["permissions"] == {"contents": "read", "attestations": "read"}
    assert jobs["collect"]["permissions"] == {"contents": "read"}
    assert jobs["counts"]["permissions"] == {"contents": "read"}
    assert jobs["push"]["permissions"] == {"contents": "write", "id-token": "write", "attestations": "write"}
    assert jobs["report"]["permissions"] == {"issues": "write"}
    assert jobs["collect"]["needs"] == "gate" and jobs["counts"]["needs"] == "gate"
    assert jobs["push"]["needs"] == ["gate", "collect", "counts"]
    assert jobs["report"]["needs"] == ["gate", "collect", "counts", "push"]
    # main only, never before U3-0, only after a successful collect; !cancelled() so a skipped, failed or held counts
    # never stops the national push (architecture 13.7; the truth table is test_the_push_if_runs_whatever_counts_did)
    assert " ".join(jobs["push"]["if"].split()) == "!cancelled() && " + PUSH_IF
    assert "always()" not in jobs["push"]["if"] and "success()" not in jobs["push"]["if"]
    # 12.3 #11 (S2b finding 4, S2c finding 1; 12.6): the collect job runs on a scheduled run's first attempt, or when
    # gn0sh both started and triggered it; the truth table is test_the_collect_if_caps_every_route_of_12_6
    assert " ".join(jobs["collect"]["if"].split()) == COLLECT_IF
    assert " ".join(jobs["counts"]["if"].split()) == COUNTS_IF
    assert "github.ref == 'refs/heads/main'" in jobs["report"]["if"]


PUSH_IF = ("needs.gate.outputs.ready == 'yes' && github.ref == 'refs/heads/main' && "
           "needs.collect.result == 'success'")
COUNTS_IF = ("needs.gate.outputs.ready == 'yes' && github.ref == 'refs/heads/main' && github.run_attempt == '1' && "
             "((github.event_name == 'schedule' && github.event.schedule == '23 16 * * *' && "
             "needs.gate.outputs.countday == 'yes') || (github.event_name == 'workflow_dispatch' && "
             "(inputs.request_counts || inputs.counts_accept_drop) && github.actor == 'gn0sh' && "
             "github.triggering_actor == 'gn0sh'))")
COLLECT_IF = ("needs.gate.outputs.ready == 'yes' && github.ref == 'refs/heads/main' && "
              "((github.event_name == 'schedule' && github.run_attempt == '1') || "
              "(github.actor == 'gn0sh' && github.triggering_actor == 'gn0sh'))")


def _expr(text: str, ctx: dict):
    """A GitHub Actions expression over `==`, `!=`, `&&`, `||`, `!`, parentheses, '...' literals and context names
    (dotted, read from `ctx`; a missing one is null), with GitHub's comparison rules: strings compare ignoring case,
    a string against a number is compared as a number. Anything else in the text is an error, so a new operator or
    function in the `if:` fails the test instead of being guessed at."""
    toks = re.findall(r"\s*(==|!=|&&|\|\||!|\(|\)|'(?:[^']|'')*'|[A-Za-z_][A-Za-z0-9_.-]*|\S)", text)
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take(want=None):
        nonlocal pos
        tok = peek()
        assert tok is not None and (want is None or tok == want), (want, tok, text)
        pos += 1
        return tok

    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return float("nan")

    def eq(a, b):
        if isinstance(a, str) and isinstance(b, str):
            return a.lower() == b.lower()
        if isinstance(a, (int, float)) or isinstance(b, (int, float)):
            return num(a) == num(b)
        return a == b

    def atom():
        tok = take()
        if tok == "(":
            v = disj()
            take(")")
            return v
        if tok == "!":
            return not atom()
        if tok.startswith("'"):
            return tok[1:-1].replace("''", "'")
        assert re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", tok) and tok not in ("true", "false", "null"), tok
        assert peek() != "(", f"function call {tok}() is not evaluated here"
        return ctx.get(tok)

    def comp():
        v = atom()
        while peek() in ("==", "!="):
            op = take()
            r = eq(v, atom())
            v = r if op == "==" else not r
        return v

    def conj():
        v = comp()
        while peek() == "&&":
            take()
            r = comp()
            v = v and r
        return v

    def disj():
        v = conj()
        while peek() == "||":
            take()
            r = conj()
            v = v or r
        return v

    v = disj()
    assert pos == len(toks), (toks[pos:], text)
    return bool(v)


def _route(event, attempt="1", actor="gn0sh", triggering="gn0sh", ref="refs/heads/main", ready="yes") -> dict:
    return {"github.event_name": event, "github.run_attempt": attempt, "github.actor": actor,
            "github.triggering_actor": triggering, "github.ref": ref, "needs.gate.outputs.ready": ready}


# 12.6 routes 1-7 and 9 (12.3 #11 v2). On a scheduled run `actor` is the account the schedule is tied to (whoever
# last changed the cron), which may be any account with write access; `triggering_actor` is whoever started the attempt.
COLLECT_ROUTES = {
    "1-schedule-first-attempt": (_route("schedule", actor="bot", triggering="bot"), True),
    "1-schedule-first-attempt-tied-to-gn0sh": (_route("schedule"), True),
    "2-schedule-rerun-by-another": (_route("schedule", "2", actor="bot", triggering="mallory"), False),
    "2-schedule-rerun-by-another-tied-to-gn0sh": (_route("schedule", "2", triggering="mallory"), False),
    "2-schedule-rerun-by-the-tied-account": (_route("schedule", "2", actor="mallory", triggering="mallory"), False),
    "2-schedule-attempt-10-by-another": (_route("schedule", "10", actor="bot", triggering="mallory"), False),
    "3-schedule-rerun-by-gn0sh-tied-to-gn0sh": (_route("schedule", "2"), True),
    "3-schedule-rerun-by-gn0sh-tied-to-another": (_route("schedule", "2", actor="bot"), False),
    "4-dispatch-by-gn0sh": (_route("workflow_dispatch"), True),
    "4-dispatch-by-gn0sh-any-case": (_route("workflow_dispatch", actor="Gn0sh", triggering="GN0SH"), True),
    "5-dispatch-by-another": (_route("workflow_dispatch", actor="mallory", triggering="mallory"), False),
    "5-dispatch-named-like-gn0sh": (_route("workflow_dispatch", actor="gn0sh-bot", triggering="gn0sh-bot"), False),
    "6-gn0sh-dispatch-rerun-by-another": (_route("workflow_dispatch", "2", triggering="mallory"), False),
    "7-dispatch-rerun-by-gn0sh": (_route("workflow_dispatch", "2"), True),
    "9-schedule-other-ref": (_route("schedule", ref="refs/heads/x"), False),
    "9-dispatch-by-gn0sh-other-ref": (_route("workflow_dispatch", ref="refs/heads/x"), False),
    "9-dispatch-by-gn0sh-tag": (_route("workflow_dispatch", ref="refs/tags/main"), False),
    "gate-not-ready-schedule": (_route("schedule", ready="no"), False),
    "gate-not-ready-dispatch": (_route("workflow_dispatch", ready="no"), False),
    "gate-no-output-dispatch": (_route("workflow_dispatch", ready=None), False),
    # 12.6 route 10: the `if:` alone would pass any event gn0sh starts, so only `on:` keeps them out (next test)
    "10-other-event-by-gn0sh-if-alone": (_route("push"), True),
    "10-other-event-by-another-if-alone": (_route("push", actor="mallory", triggering="mallory"), False),
}


@pytest.mark.parametrize("route", sorted(COLLECT_ROUTES))
def test_the_collect_if_caps_every_route_of_12_6(route):
    """Architecture 12.6 (`national-budget`), 12.3 #11 v2: only a scheduled run's first attempt and runs gn0sh both
    started and triggered reach the collect job; every re-run of a scheduled run by another account is skipped."""
    ctx, runs = COLLECT_ROUTES[route]
    assert _expr(NAT["jobs"]["collect"]["if"], ctx) is runs


def test_the_expression_evaluator_reads_the_if_as_github_does():
    """The evaluator itself, so the truth table cannot pass through a parser that drops a clause."""
    assert _expr("a == '1'", {"a": "1"}) and not _expr("a == '1'", {"a": "2"}) and _expr("a == '1'", {"a": 1})
    assert not _expr("a == '1'", {}) and _expr("a != 'x'", {"a": "y"}) and _expr("!(a == 'x')", {"a": "y"})
    assert _expr("a == 'X' && b == 'y' || c == 'z'", {"c": "z"})
    assert not _expr("a == 'x' && (b == 'y' || c == 'z')", {"c": "z"})
    for bad in ("contains(a, 'x')", "a == 'x' || always()", "a == 'x' ||", "a = 'x'"):
        with pytest.raises(AssertionError):
            _expr(bad, {"a": "x"})


def test_on_holds_only_schedule_and_dispatch_and_the_budget_is_capped():
    """12.6 routes 10 and 14: no other event can start this file, and the run budget is the input, the variable or
    300, checked 1-360 in the step (test_a_bad_budget_collects_nothing runs the regex on 0 and 361)."""
    on = _on(NAT)
    assert set(on) == {"schedule", "workflow_dispatch"} and len(on["schedule"]) == 2
    assert set(on["workflow_dispatch"]) == {"inputs"}
    assert set(on["workflow_dispatch"]["inputs"]) == {"budget", "request_counts", "counts_accept_drop"}
    for name in ("request_counts", "counts_accept_drop"):                 # ADR 0016: booleans, off unless ticked
        assert {k: v for k, v in on["workflow_dispatch"]["inputs"][name].items() if k != "description"} == {
            "type": "boolean", "default": False}
    step = _steps(NAT, "collect")[COLLECT_STEP]
    assert step["env"]["BUDGET"] == "${{ inputs.budget || vars.NATIONAL_REQUEST_BUDGET || '300' }}"


def test_the_collect_job_holds_no_token():
    """Finding 6: contents: read, no persisted token, no token or secret in any step, no git push, no gh."""
    job = NAT["jobs"]["collect"]
    text = yaml.safe_dump(job)
    for word in ("github.token", "GH_TOKEN", "GITHUB_TOKEN", "secrets.", "git push", "gh "):
        assert word not in text, word
    checkouts = [s for s in job["steps"] if "actions/checkout@" in s.get("uses", "")]
    assert checkouts and all(s["with"]["persist-credentials"] is False for s in checkouts)
    assert all("env" not in s or not any("token" in str(v) for v in s["env"].values()) for s in job["steps"])


def test_only_the_push_job_writes_and_it_parses_nothing():
    jobs = NAT["jobs"]
    writers = [n for n, j in jobs.items() if "write" in (j["permissions"] or {}).values()
               and set(k for k, v in j["permissions"].items() if v == "write") - {"issues"}]
    assert writers == ["push"]
    run = "\n".join(s.get("run", "") for s in jobs["push"]["steps"])
    assert "python" not in run and "jq" not in run
    assert run.count("git push") == 1 and 'git push origin "HEAD:refs/heads/national-data"' in run
    assert "--force" not in run and "+HEAD" not in run and "refs/heads/main" not in run


def test_every_action_is_pinned_by_sha_and_matches_the_daily_pins():
    pins = {}
    for text in (NAT_TEXT, DAILY_PATH.read_text(encoding="utf-8")):
        for line in text.splitlines():
            if line.strip().startswith(("- uses:", "uses:")):
                action, ref = line.split("uses:")[1].split("#")[0].strip().split("@")
                assert len(ref) == 40 and set(ref) <= set("0123456789abcdef"), line
                assert pins.setdefault(action, ref) == ref, f"{action} pinned twice differently"
    assert {"actions/checkout", "actions/setup-python", "actions/upload-artifact", "actions/download-artifact",
            "actions/attest-build-provenance"} <= set(pins)


def test_the_job_timeout_and_step_timeouts_keep_the_cli_s_margin():
    """4.4.4: the collect job's timeout is the CLI's JOB_MINUTES; steps before the CLI at most 3 minutes, steps after
    at most 3, and the CLI's step has room for its deadline, one request in flight (6 min) and the writes (1 min)."""
    job = NAT["jobs"]["collect"]
    assert job["timeout-minutes"] == cli.JOB_MINUTES == 75
    names = [s["name"] for s in job["steps"]]
    i = names.index(COLLECT_STEP)
    mins = [s["timeout-minutes"] for s in job["steps"]]
    assert all(isinstance(m, int) and m >= 1 for m in mins)      # whole minutes only
    before, during, after = sum(mins[:i]), mins[i], sum(mins[i + 1:])
    assert before <= 3 and after <= 3, (before, after)
    assert during >= cli.RUN_SECONDS // 60 + 6 + 1
    assert before + during + after <= cli.JOB_MINUTES
    assert cli.MARGIN_MINUTES >= before + 6 + 1 + after
    for name in ("gate", "push", "report"):
        assert NAT["jobs"][name]["timeout-minutes"] <= 15
    counts = NAT["jobs"]["counts"]                                  # architecture 13.3/13.4: 20 minutes, 1,000 cap
    assert counts["timeout-minutes"] == 20 and all(isinstance(s["timeout-minutes"], int) for s in counts["steps"])
    assert sum(s["timeout-minutes"] for s in counts["steps"]) <= 20 - 1
    assert _steps(NAT, "counts")[COUNT_STEP]["timeout-minutes"] >= 10       # 8 to 9 minutes at 1,000 subscribers
    assert all("timeout-minutes" in s for s in NAT["jobs"]["push"]["steps"])
    assert "cache" not in _steps(NAT, "collect")["Set up Python"].get("with", {})   # no post step to wait for


def test_the_data_path_is_a_fresh_folder_never_an_existing_data_tree():
    """4.6 "D1 data path": code and national-data each go into a new folder of the fresh workspace; the CLI's data root
    is national/data/national, and only that folder is uploaded."""
    steps = _steps(NAT, "collect")
    co = steps["Check out the gate's commit"]
    assert co["with"] == {"ref": "${{ needs.gate.outputs.code }}", "path": "code", "persist-credentials": False}
    fetch = steps[FETCH_STEP]["run"]
    assert 'root="$GITHUB_WORKSPACE/national"' in fetch and 'if [ -e "$root" ] || [ -L "$root" ]' in fetch
    assert 'git init -q "$root"' in fetch and '"$N"' in fetch and "rev-parse HEAD)\" != \"$N\"" in fetch
    assert steps[FETCH_STEP]["env"] == {"N": "${{ needs.gate.outputs.sha }}"}
    assert '"$GITHUB_WORKSPACE/national/data/national" --budget "$BUDGET"' in steps[COLLECT_STEP]["run"]
    up = steps["Upload the national data"]
    assert up["with"]["path"] == "national/data/national" and up["with"]["name"] == "national-data"
    assert "include-hidden-files" not in up["with"]


# ------------------------------------------------------------------------------------------------ logs

def test_no_log_leakage_in_any_step():
    """4.6 "D1 logs": no `set -x`, no `cat` or `tee` of anything, no step summary, no fetcher log, and the CLI's
    output is never redirected into a file or captured into a variable."""
    for job in NAT["jobs"].values():
        for s in job["steps"]:
            run = s.get("run", "")
            assert not re.search(r"\bset -[a-z]*x", run) and "set -o xtrace" not in run
            assert not re.search(r"(^|[\s|;(])(cat|tee)\s", run), s["name"]
            assert "GITHUB_STEP_SUMMARY" not in run.replace("-u GITHUB_STEP_SUMMARY", "")
            assert "fetcher.log" not in run and "--log" not in run
    collect = _steps(NAT, "collect")[COLLECT_STEP]["run"]
    cmd = [ln for ln in collect.splitlines() if "python -m collector.national" in ln]
    assert len(cmd) == 1 and not re.search(r"[>|]|\$\(", cmd[0]), cmd
    assert "env -u GITHUB_OUTPUT -u GITHUB_ENV -u GITHUB_PATH -u GITHUB_STATE -u GITHUB_STEP_SUMMARY \\" in collect
    assert "2>" not in collect and "&>" not in collect


def _run_collect(tmp_path, rc, budget="300", prints=""):
    """The collect step with `python` replaced by a stub that prints `prints`, tries to set an output and a summary
    and to write every other file command (env, path, state: S2b nit a), and exits `rc`."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    stub = bindir / "python"
    stub.write_text("#!/bin/sh\n"
                    f"printf '%s\\n' '{prints}'\n"
                    'echo "$@" > "$ARGS_FILE"\n'
                    '[ -n "${GITHUB_OUTPUT:-}" ] && echo "flagged=no" >> "$GITHUB_OUTPUT"\n'
                    '[ -n "${GITHUB_STEP_SUMMARY:-}" ] && echo leak >> "$GITHUB_STEP_SUMMARY"\n'
                    'for f in "${GITHUB_ENV:-}" "${GITHUB_PATH:-}" "${GITHUB_STATE:-}"; do\n'
                    '  [ -n "$f" ] && echo leak=1 >> "$f"\ndone\n'
                    f"exit {rc}\n")
    stub.chmod(0o755)
    out, summary, args = tmp_path / "out", tmp_path / "summary", tmp_path / "args"
    out.write_text("")
    summary.write_text("")
    files = {k: tmp_path / k.lower() for k in ("GITHUB_ENV", "GITHUB_PATH", "GITHUB_STATE")}
    for f in files.values():
        f.write_text("")
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(out),
           "GITHUB_STEP_SUMMARY": str(summary), "GITHUB_WORKSPACE": "/ws",
           "BUDGET": budget, "ARGS_FILE": str(args), **{k: str(f) for k, f in files.items()}}
    r = subprocess.run(["bash", "-c", _steps(NAT, "collect")[COLLECT_STEP]["run"]], env=env, capture_output=True,
                       text=True)
    assert all(f.read_text() == "" for f in files.values())     # the CLI can write no env, path or state
    return r, out.read_text(), summary.read_text(), args.read_text() if args.exists() else ""


@pytest.mark.parametrize("rc,ok,flagged", [(0, True, "no"), (3, True, "yes"), (1, False, None), (2, False, None),
                                           (130, False, None)])
def test_the_collect_step_maps_the_cli_exit_codes(tmp_path, rc, ok, flagged):
    r, out, summary, args = _run_collect(tmp_path, rc, prints="::add-mask::x")
    assert (r.returncode == 0) == ok, (r.stdout, r.stderr)
    assert out == (f"flagged={flagged}\n" if ok else "")       # only the step writes its output, never the CLI
    assert summary == ""
    assert args.split() == ["-m", "collector.national", "/ws/national/data/national", "--budget", "300"]
    lines = r.stdout.splitlines()
    stop = next(i for i, ln in enumerate(lines) if ln.startswith("::stop-commands::"))
    token = lines[stop].split("::")[2]
    assert re.fullmatch(r"[0-9a-f]{32}", token)
    resume = lines.index(f"::{token}::")
    assert stop < lines.index("::add-mask::x") < resume       # the CLI's lines are inert
    if rc == 3:
        assert any(ln.startswith("::warning::") for ln in lines[resume:])


@pytest.mark.parametrize("budget", ["", "0", "abc", "1000", "3 --directory x", "-1", "361", "400", "999", "0360",
                                    "36 0", "360\n"])
def test_a_bad_budget_collects_nothing(tmp_path, budget):
    r, out, _s, args = _run_collect(tmp_path, 0, budget=budget)
    assert r.returncode != 0 and args == "" and out == ""


@pytest.mark.parametrize("budget", ["1", "9", "10", "99", "100", "299", "300", "359", "360"])
def test_a_budget_from_1_to_360_collects(tmp_path, budget):
    """12.3 #11: the step's range is the CLI's (argparse caps at 360), so a value the CLI would refuse never starts it."""
    r, out, _s, args = _run_collect(tmp_path, 0, budget=budget)
    assert r.returncode == 0 and args.split()[-1] == budget and out == "flagged=no\n"


def test_the_budget_comes_from_the_input_then_the_variable_then_300():
    env = _steps(NAT, "collect")[COLLECT_STEP]["env"]
    assert env == {"BUDGET": "${{ inputs.budget || vars.NATIONAL_REQUEST_BUDGET || '300' }}"}
    assert cli.DEFAULT_BUDGET == 300


# ------------------------------------------------------------------------------------------------ the tree helper

def _helper(run):
    assert run.count(HELPER_START) == 1 and run.count(HELPER_END) == 1
    return run[run.index(HELPER_START):run.index(HELPER_END)]


def test_one_national_data_tree_helper_in_all_three_places():
    gate = _helper(_steps(NAT, "gate")[GATE_STEP]["run"])
    push = _helper(_steps(NAT, "push")[COMMIT_STEP]["run"])
    daily = _helper(_steps(DAILY, "gate")[LOOKUP_STEP]["run"])
    assert gate == push == daily
    assert 'national_listing() { git ls-tree -r -z "$1" -- data; }' in gate


def _seed_repo(tmp_path, files=SEED_FILES) -> tuple[Path, str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    repo = tmp_path / "seedrepo"
    _git(tmp_path, "init", "-q", str(repo))
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    return repo, _git(repo, "rev-parse", "HEAD")


def _listing_digest(repo, sha) -> str:
    out = subprocess.run(["git", "ls-tree", "-r", "-z", sha, "--", "data"], cwd=repo, capture_output=True,
                         check=True).stdout
    return hashlib.sha256(out).hexdigest()


def test_the_pinned_seed_is_what_the_cli_writes_for_a_directory_with_nothing_to_read(tmp_path, monkeypatch):
    """The shipped directory has no covered Legistar entry, so a run sends no request at all and writes exactly the
    seed (health {} and proposals []): a clean no-op whose push finds no change. When a covered entry lands (R2),
    this test is updated on purpose."""
    import urllib.request

    def no_network(*a, **k):
        raise AssertionError("a request was attempted")
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    root = tmp_path / "seedrepo" / "data" / "national"
    root.mkdir(parents=True)
    assert cli.main([str(root), "--budget", "10"]) == 0
    files = {p.relative_to(root.parent.parent).as_posix(): p.read_text() for p in root.rglob("*") if p.is_file()}
    assert files == SEED_FILES
    repo, sha = _seed_repo(tmp_path / "x")
    pinned = _steps(NAT, "gate")[GATE_STEP]["env"]["NATIONAL_DATA_SEED_DIGEST"]
    assert _listing_digest(repo, sha) == pinned


NAT_CHECK_CASES = {
    "seed": (SEED_FILES, True),
    "bodies-and-cache": ({**SEED_FILES, "data/national/bodies/place-4164900.json": "{}\n",
                          "data/national/cache/place-4164900/1234.json": "{}\n"}, True),
    "outside-national": ({**SEED_FILES, "data/facts.json": "{}\n"}, False),
    "outside-data": ({**SEED_FILES, "README.md": "x\n"}, False),
    "bad-body-name": ({**SEED_FILES, "data/national/bodies/place-41.json": "{}\n"}, False),
    "dotdot-name": ({**SEED_FILES, "data/national/bodies/.place-4164900.json.tmp": "{}\n"}, False),
    "yml": ({**SEED_FILES, "data/national/directory.yml": "x\n"}, False),
    "nested-cache": ({**SEED_FILES, "data/national/cache/place-4164900/x/1.json": "{}\n"}, False),
    "newline-name": ({**SEED_FILES, "data/national/bodies/place-4164900.json\nx": "{}\n"}, False),
    # ADR 0016: the counts job's file, at that one path only
    "requests": ({**SEED_FILES, "data/national/requests.json": "{}\n"}, True),
    "requests-in-bodies": ({**SEED_FILES, "data/national/bodies/requests.json": "{}\n"}, False),
    "requests-other-name": ({**SEED_FILES, "data/national/requests.jsonl": "{}\n"}, False),
    "requests-folder": ({**SEED_FILES, "data/national/requests.json/x.json": "{}\n"}, False),
}


@pytest.mark.parametrize("case", sorted(NAT_CHECK_CASES))
def test_the_tree_helper_accepts_only_the_collector_s_files(tmp_path, case):
    files, ok = NAT_CHECK_CASES[case]
    repo, sha = _seed_repo(tmp_path, files)
    script = _helper(_steps(NAT, "gate")[GATE_STEP]["run"]) + (
        f'if national_check {sha} "$PWD/../listing"; then echo PASS; else echo "FAIL $why"; fi\n')
    r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + script], cwd=repo, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("PASS" if ok else "FAIL"), r.stdout


def test_an_executable_or_a_symlink_fails_the_helper(tmp_path):
    for kind in ("exec", "link"):
        repo, _ = _seed_repo(tmp_path / kind)
        p = repo / "data" / "national" / "bodies" / "place-4164900.json"
        p.parent.mkdir()
        if kind == "exec":
            p.write_text("{}\n")
            p.chmod(0o755)
        else:
            os.symlink("../health.json", p)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", kind)
        script = _helper(_steps(NAT, "gate")[GATE_STEP]["run"]) + (
            'if national_check HEAD "$PWD/../listing"; then echo PASS; else echo FAIL; fi\n')
        r = subprocess.run(["bash", "-c", script], cwd=repo, capture_output=True, text=True)
        assert r.stdout.strip() == "FAIL", (kind, r.stdout, r.stderr)


# ------------------------------------------------------------------------------------------------ attestation gates

# `gh attestation verify FILE --flag value ...` as gh does it, against a store of attestations (ATTEST, a JSON list):
# it passes only when one attestation matches the file's digest and every constraint the step passes. With
# `--format json --jq SOURCE_JQ` it builds gh's JSON (a list of {verificationResult: {signature: {certificate:
# {buildSignerURI, sourceRepositoryRef, sourceRepositoryDigest}}}}) for each matching attestation, plus every "leak"
# entry of the store whatever it matches (a gh that printed an attestation it did not verify: S2c nit a), and runs
# the real jq on it with the step's filter. sourceRepositoryDigest is the entry's "source", or the commit checked out
# here when that is None (S2b finding 5); buildSignerURI is its "signer", else its identity.
SOURCE_JQ = (f'.[] | .verificationResult.signature.certificate | select(.buildSignerURI == "{NAT_ID}" and '
             '.sourceRepositoryRef == "refs/heads/main") | .sourceRepositoryDigest')
_GH = '''#!/usr/bin/env python3
import hashlib, json, os, subprocess, sys
a = sys.argv[1:]
with open(os.environ["GH_CALLS"], "a") as f:
    f.write(" ".join(a) + "\\n")
if os.environ.get("GH_FAIL"):
    sys.exit(1)
assert a[:2] == ["attestation", "verify"] and os.environ.get("GH_TOKEN") == "t", a
digest = hashlib.sha256(open(a[2], "rb").read()).hexdigest()
opts, rest = {}, a[3:]
while rest:
    if rest[0] == "--deny-self-hosted-runners":
        opts["deny"], rest = True, rest[1:]
    else:
        opts[rest[0]], rest = rest[1], rest[2:]
store = json.load(open(os.environ["ATTEST"]))
hits = [s for s in store if not s.get("leak") and s["digest"] == digest and s["repo"] == opts.get("--repo")
        and s["identity"] == opts.get("--cert-identity") and s["source_ref"] == opts.get("--source-ref")
        and s["predicate"] == opts.get("--predicate-type") and (s["hosted"] or not opts.get("deny"))]
if not hits:
    print("no attestation matched", file=sys.stderr)
    sys.exit(1)
if "--format" in opts:
    assert opts["--format"] == "json" and opts["--jq"] == %r, opts
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    shown = hits + [s for s in store if s.get("leak") and s["digest"] == digest]
    out = [{"verificationResult": {"signature": {"certificate": {
        "buildSignerURI": s.get("signer", s["identity"]), "sourceRepositoryRef": s["source_ref"],
        "sourceRepositoryDigest": head if s["source"] is None else s["source"]}}}} for s in shown]
    r = subprocess.run(["jq", "-r", opts["--jq"]], input=json.dumps(out), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    sys.stdout.write(r.stdout)
else:
    print("Verification succeeded")
sys.exit(0)
''' % SOURCE_JQ


def _attestation(digest, **over):
    return {"digest": digest, "repo": REPO, "identity": NAT_ID, "source_ref": "refs/heads/main", "predicate": SLSA,
            "hosted": True, "source": None, **over}


ATTEST_OVERRIDES = {
    "national-main": ({}, True),
    "daily-update": ({"identity": DAILY_ID}, False),
    "other-branch": ({"identity": NAT_ID.replace("refs/heads/main", "refs/heads/x"), "source_ref": "refs/heads/x"},
                     False),
    "other-branch-same-id": ({"source_ref": "refs/heads/x"}, False),
    "other-repo": ({"repo": "someone/fork"}, False),
    "self-hosted": ({"hosted": False}, False),
    "other-predicate": ({"predicate": "https://example.com/other"}, False),
}


def _world(tmp_path, commits):
    """origin (bare) with main and, when `commits` is not None, branch national-data built from `commits` (oldest
    first: {path: text or None}; the first is a parentless commit). Returns (work clone at main, {i: sha})."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    origin, src, work = tmp_path / "origin.git", tmp_path / "src", tmp_path / "work"
    _git(tmp_path, "init", "-q", "--bare", str(origin))
    _git(origin, "config", "uploadpack.allowFilter", "true")
    _git(tmp_path, "init", "-q", "-b", "main", str(src))
    (src / "README").write_text("code\n")
    _git(src, "add", "-A")
    _git(src, "commit", "-q", "-m", "code")
    _git(src, "push", "-q", f"file://{origin}", "main:refs/heads/main")
    shas = {}
    if commits is not None:
        nsrc = tmp_path / "nsrc"
        _git(tmp_path, "init", "-q", str(nsrc))
        _git(nsrc, "checkout", "-q", "--orphan", "national-data")
        for i, files in enumerate(commits):
            for rel, text in files.items():
                p = nsrc / rel
                if text is None:
                    _git(nsrc, "rm", "-q", rel)
                else:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(text)
            _git(nsrc, "add", "-A")
            _git(nsrc, "commit", "-q", "--allow-empty", "-m", f"n{i}")
            shas[i] = _git(nsrc, "rev-parse", "HEAD")
        _git(nsrc, "push", "-q", f"file://{origin}", "HEAD:refs/heads/national-data")
        shas["repo"] = nsrc
    _git(tmp_path, "clone", "-q", "--depth=1", "--branch", "main", f"file://{origin}", str(work))
    return work, shas


def _run(tmp_path, work, run, step_env, store=(), gh_fail=False):
    if not shutil.which("jq"):
        pytest.skip("jq not installed (the gh stub runs the steps' --jq filter through it)")
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    (bindir / "gh").write_text(_GH)
    (bindir / "gh").chmod(0o755)
    attest, calls, out = tmp_path / "attest.json", tmp_path / "gh-calls", tmp_path / "github-output"
    attest.write_text(json.dumps(list(store)))
    out.write_text("")
    runner = tmp_path / "runner"
    runner.mkdir(exist_ok=True)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "GH_TOKEN": "t", "GH_CALLS": str(calls),
           "ATTEST": str(attest), "GITHUB_OUTPUT": str(out), "RUNNER_TEMP": str(runner), **step_env,
           **({"GH_FAIL": "1"} if gh_fail else {})}
    r = subprocess.run(["bash", "-c", run], cwd=work, env=env, capture_output=True, text=True)
    outputs = dict(ln.split("=", 1) for ln in out.read_text().splitlines() if "=" in ln)
    # the gate's count day (ADR 0016) is written with every verdict; its own tests read it
    # (test_the_gate_prints_the_count_day_in_site_time)
    assert outputs.pop("countday", "yes") in ("yes", "no")
    return r, outputs, calls.read_text().splitlines() if calls.exists() else []


def _gate(tmp_path, commits, attest=(), seed=None, gh_fail=False):
    work, shas = _world(tmp_path, commits)
    step = _steps(NAT, "gate")[GATE_STEP]
    store = [_attestation(_listing_digest(shas["repo"], shas[i]), **over) for i, over in attest]
    env = {"SHA": _git(work, "rev-parse", "HEAD"),
           "NATIONAL_DATA_SEED_DIGEST": step["env"]["NATIONAL_DATA_SEED_DIGEST"] if seed is None else seed}
    r, outputs, calls = _run(tmp_path, work, step["run"], env, store, gh_fail)
    return r, outputs, calls, shas, env["SHA"]


def test_the_gate_step_reads_only_its_env_and_pins_the_national_identity():
    step = _steps(NAT, "gate")[GATE_STEP]
    assert set(step["env"]) == {"GH_TOKEN", "SHA", "NATIONAL_DATA_SEED_DIGEST"} and "${{" not in step["run"]
    run = " ".join(step["run"].replace("\\\n", " ").split())
    assert (f"--repo {REPO} --cert-identity {NAT_ID} --source-ref refs/heads/main --predicate-type {SLSA} "
            "--deny-self-hosted-runners") in run
    lookup = " ".join(_steps(DAILY, "gate")[LOOKUP_STEP]["run"].replace("\\\n", " ").split())
    assert (f"--repo {REPO} --cert-identity {NAT_ID} --source-ref refs/heads/main --predicate-type {SLSA} "
            "--deny-self-hosted-runners") in lookup
    # and the records-data gate never accepts the national identity
    assert NAT_ID not in _steps(DAILY, "gate")["Check main's history and the records-data head"]["run"]


def test_no_national_data_yet_is_a_clean_no_op(tmp_path):
    r, outputs, calls, _s, sha = _gate(tmp_path, None)
    assert r.returncode == 0, r.stderr
    assert outputs == {"code": sha, "sha": "", "ready": "no"} and calls == []


def test_the_seed_is_accepted_without_an_attestation(tmp_path):
    r, outputs, calls, shas, sha = _gate(tmp_path, [SEED_FILES])
    assert r.returncode == 0, r.stderr
    assert outputs == {"code": sha, "sha": shas[0], "ready": "yes"} and calls == []


def test_a_seed_shaped_commit_with_a_parent_needs_an_attestation(tmp_path):
    r, outputs, _c, _s, _sha = _gate(tmp_path, [SEED_FILES, {"data/national/health.json": "{}\n"}])
    assert r.returncode == 2 and outputs == {}, r.stdout


@pytest.mark.parametrize("case", sorted(ATTEST_OVERRIDES))
def test_the_gate_accepts_only_an_attestation_by_this_workflow_on_main(tmp_path, case):
    over, ok = ATTEST_OVERRIDES[case]
    commits = [SEED_FILES, {"data/national/bodies/place-4164900.json": "{}\n"}]
    r, outputs, calls, shas, sha = _gate(tmp_path, commits, attest=[(1, over)])
    if ok:
        assert r.returncode == 0 and outputs == {"code": sha, "sha": shas[1], "ready": "yes"}, r.stderr
    else:
        assert r.returncode == 2 and outputs == {} and "::error::" in r.stdout, (r.stdout, r.stderr)
    assert len(calls) == 1


def test_the_gate_refuses_an_attested_tree_with_files_outside_national(tmp_path):
    commits = [SEED_FILES, {"data/facts.json": "{}\n"}]
    r, outputs, calls, _s, _sha = _gate(tmp_path, commits, attest=[(1, {})])
    assert r.returncode == 2 and outputs == {} and calls == []


def test_the_gate_fails_closed_when_github_cannot_be_read(tmp_path):
    r, outputs, _c, _s, _sha = _gate(tmp_path, [SEED_FILES, {"data/national/proposals.json": "[1]\n"}],
                                     attest=[(1, {})], gh_fail=True)
    assert r.returncode == 2 and outputs == {}


def test_the_gate_refuses_a_checkout_that_is_not_the_run_s_commit(tmp_path):
    work, _ = _world(tmp_path, [SEED_FILES])
    step = _steps(NAT, "gate")[GATE_STEP]
    r, outputs, _c = _run(tmp_path, work, step["run"], {"SHA": "0" * 40, "NATIONAL_DATA_SEED_DIGEST": ""})
    assert r.returncode == 2 and outputs == {}


def _later_main_commit(tmp_path) -> str:
    """A commit pushed to origin's main after the run's checkout (`_world`'s work clone): the ruleset-bypass race of
    S2b finding 5, an attesting run of a main commit that is not on the run's first-parent line."""
    src = tmp_path / "src"
    (src / "README").write_text("later\n")
    _git(src, "commit", "-qam", "later")
    _git(src, "push", "-q", f"file://{tmp_path / 'origin.git'}", "main:refs/heads/main")
    return _git(src, "rev-parse", "HEAD")


def _gate_world(tmp_path, commits, sources):
    """The national gate on N = commits[-1], attested once per entry of `sources` (a source commit, or "later" for
    a main commit pushed after the checkout)."""
    work, shas = _world(tmp_path, commits)
    later = _later_main_commit(tmp_path)
    digest = _listing_digest(shas["repo"], shas[len(commits) - 1])
    store = [_attestation(digest, source=later if src == "later" else src) for src in sources]
    step = _steps(NAT, "gate")[GATE_STEP]
    sha = _git(work, "rev-parse", "HEAD")
    r, outputs, calls = _run(tmp_path, work, step["run"],
                             {"SHA": sha, "NATIONAL_DATA_SEED_DIGEST": step["env"]["NATIONAL_DATA_SEED_DIGEST"]}, store)
    return r, outputs, calls, shas, sha


def test_both_lookups_pin_the_jq_filter_to_this_workflow_on_main():
    """S2c nit a (D-ISO-12): the exact filter, in single quotes, in the national gate and the daily lookup."""
    for run in (_steps(NAT, "gate")[GATE_STEP]["run"], _steps(DAILY, "gate")[LOOKUP_STEP]["run"]):
        assert run.count("--jq '") == 1 and f"--format json --jq '{SOURCE_JQ}')" in run


# Entries gh printed without verifying them (S2c nit a): a source on this run's line, but another signer or ref.
LEAKS = {
    "daily-signer": {"signer": DAILY_ID},
    "branch-signer": {"signer": NAT_ID.replace("refs/heads/main", "refs/heads/x")},
    "fork-signer": {"signer": NAT_ID.replace(REPO, "someone/fork")},
    "branch-ref": {"source_ref": "refs/heads/x"},
    "no-signer": {"signer": None},
}


@pytest.mark.parametrize("leak", sorted(LEAKS))
def test_the_gate_ignores_a_printed_attestation_by_another_signer_or_ref(tmp_path, leak):
    """D-ISO-12: gh verified one attestation, from a commit off this run's line, and also printed one it did not
    verify whose source is on the line: the filter drops the second, so the gate still refuses (fails closed)."""
    work, shas = _world(tmp_path, [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}])
    later = _later_main_commit(tmp_path)
    digest = _listing_digest(shas["repo"], shas[1])
    store = [_attestation(digest, source=later), _attestation(digest, leak=True, **LEAKS[leak])]
    step = _steps(NAT, "gate")[GATE_STEP]
    sha = _git(work, "rev-parse", "HEAD")
    r, outputs, _c = _run(tmp_path, work, step["run"],
                          {"SHA": sha, "NATIONAL_DATA_SEED_DIGEST": step["env"]["NATIONAL_DATA_SEED_DIGEST"]}, store)
    assert r.returncode == 2 and outputs == {} and "first-parent line" in r.stdout, (r.stdout, r.stderr)
    # the same leak beside a verified attestation from this run's line: accepted through the verified one
    store = [_attestation(digest), _attestation(digest, leak=True, **LEAKS[leak])]
    (tmp_path / "b").mkdir()
    r, outputs, _c = _run(tmp_path / "b", work, step["run"],
                          {"SHA": sha, "NATIONAL_DATA_SEED_DIGEST": step["env"]["NATIONAL_DATA_SEED_DIGEST"]}, store)
    assert r.returncode == 0 and outputs == {"code": sha, "sha": shas[1], "ready": "yes"}, (r.stdout, r.stderr)


@pytest.mark.parametrize("leak", sorted(LEAKS))
def test_the_lookup_ignores_a_printed_attestation_by_another_signer_or_ref(tmp_path, leak):
    """D-ISO-12 in the daily lookup: the head's only on-line source is a leaked entry, so the head is not read and
    the older commit attested from this run's line is."""
    commits = [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}, {"data/national/health.json": '{"a": 2}\n'}]
    work, shas = _world(tmp_path, commits)
    later = _later_main_commit(tmp_path)
    head = _listing_digest(shas["repo"], shas[2])
    store = [_attestation(head, source=later), _attestation(head, leak=True, **LEAKS[leak]),
             _attestation(_listing_digest(shas["repo"], shas[1]))]
    step = _steps(DAILY, "gate")[LOOKUP_STEP]
    r, outputs, _c = _run(tmp_path, work, step["run"], {"NATIONAL_LOOKBACK": step["env"]["NATIONAL_LOOKBACK"]}, store)
    assert r.returncode == 0 and outputs == {"sha": shas[1]}, (r.stdout, r.stderr)
    assert f"national-data {shas[2]} is attested, but by no run of a commit on this commit's first-parent line" \
        in r.stdout


@pytest.mark.parametrize("sources", [["later"], ["f" * 40], [""], ["not-a-sha"]],
                         ids=["later-main-commit", "unknown-commit", "empty", "garbage"])
def test_the_gate_refuses_an_attestation_from_a_commit_off_this_run_s_line(tmp_path, sources):
    """12.2 D-ISO-4 (S2b finding 5): the attesting run's source commit must be on this commit's first-parent line."""
    r, outputs, calls, _s, _sha = _gate_world(tmp_path, [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}],
                                              sources)
    assert r.returncode == 2 and outputs == {} and "first-parent line" in r.stdout, (r.stdout, r.stderr)
    assert len(calls) == 1 and f"--format json --jq {SOURCE_JQ}" in calls[0]


def test_the_gate_accepts_when_one_attestation_s_source_is_on_this_run_s_line(tmp_path):
    r, outputs, _c, shas, sha = _gate_world(tmp_path, [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}],
                                            ["later", None])
    assert r.returncode == 0 and outputs == {"code": sha, "sha": shas[1], "ready": "yes"}, (r.stdout, r.stderr)


# ------------------------------------------------------------------------------------------------ D2 lookup

def _lookup(tmp_path, commits, attest=(), gh_fail=False):
    work, shas = _world(tmp_path, commits)
    step = _steps(DAILY, "gate")[LOOKUP_STEP]
    store = [_attestation(_listing_digest(shas["repo"], shas[i]), **over) for i, over in attest]
    r, outputs, calls = _run(tmp_path, work, step["run"], {"NATIONAL_LOOKBACK": step["env"]["NATIONAL_LOOKBACK"]},
                             store, gh_fail)
    assert r.returncode == 0, (r.stdout, r.stderr)       # soft: never fails the daily gate
    return outputs, calls, shas, r.stdout


def test_the_lookup_step_is_soft_and_cannot_hold_a_clarksville_run():
    gate = DAILY["jobs"]["gate"]
    step = _steps(DAILY, "gate")[LOOKUP_STEP]
    assert step["continue-on-error"] is True and step["timeout-minutes"] <= 3 and step["if"] == "success()"
    assert set(step["env"]) == {"GH_TOKEN", "NATIONAL_LOOKBACK"} and "${{" not in step["run"]
    assert gate["outputs"]["national_sha"] == "${{ steps.national.outputs.sha }}"
    assert gate["permissions"] == {"contents": "read", "pull-requests": "read", "attestations": "read"}
    assert DAILY["jobs"]["update"]["needs"] == "gate"            # no new job in the deploy's chain


def test_every_gate_step_has_a_timeout_and_the_gate_s_budget_holds_them_all():
    """Architecture 12.3 #10, 12.1 row 1 (`national-isolation/gate-timeout-budget`, S2b finding 3): a job timeout fails
    the job whatever continue-on-error says, so the gate's budget is at least the sum of its step timeouts plus one
    minute for setup and post steps. A slow D2 lookup then ends at its own timeout and the gate still succeeds."""
    gate = DAILY["jobs"]["gate"]
    mins = [s.get("timeout-minutes") for s in gate["steps"]]
    assert all(isinstance(m, int) and m >= 1 for m in mins), mins
    assert gate["timeout-minutes"] >= sum(mins) + 1, (gate["timeout-minutes"], mins)
    assert gate["timeout-minutes"] <= 15                       # still a short, read-only job


def test_every_national_gate_step_has_a_timeout_and_the_gate_s_budget_holds_them_all():
    """12.3 #10 extended (S2c nit d, D-ISO-14): national-update.yml's gate as the daily gate above. Its check step
    unshallows history that grows (national-data, about 730 commits a year): it ends at its own timeout, and the job's
    budget still holds every step plus one minute for setup and post steps."""
    gate = NAT["jobs"]["gate"]
    mins = [s.get("timeout-minutes") for s in gate["steps"]]
    assert all(isinstance(m, int) and m >= 1 for m in mins), mins
    assert gate["timeout-minutes"] >= sum(mins) + 1, (gate["timeout-minutes"], mins)
    assert gate["timeout-minutes"] <= 15
    assert _steps(NAT, "gate")[GATE_STEP]["timeout-minutes"] >= 5      # room for the history fetch


def test_the_lookup_reads_the_attested_head(tmp_path):
    outputs, _c, shas, _o = _lookup(tmp_path, [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}],
                                    attest=[(1, {})])
    assert outputs == {"sha": shas[1]}


def test_the_lookup_falls_back_to_the_newest_attested_commit_and_warns(tmp_path):
    commits = [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}, {"data/national/health.json": '{"a": 2}\n'}]
    outputs, _c, shas, out = _lookup(tmp_path, commits, attest=[(1, {})])
    assert outputs == {"sha": shas[1]} and "::warning::national-data's head" in out


@pytest.mark.parametrize("case", sorted(c for c, (_o, ok) in ATTEST_OVERRIDES.items() if not ok))
def test_the_lookup_refuses_an_attestation_by_another_workflow_or_branch(tmp_path, case):
    over, _ok = ATTEST_OVERRIDES[case]
    outputs, calls, _s, _o = _lookup(tmp_path, [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}],
                                     attest=[(1, over)])
    assert outputs == {"sha": ""} and len(calls) == 2           # both commits tried, neither accepted


def test_the_lookup_never_reads_the_seed(tmp_path):
    outputs, _c, _s, _o = _lookup(tmp_path, [SEED_FILES])
    assert outputs == {"sha": ""}


def test_the_lookup_skips_an_attested_tree_with_files_outside_national(tmp_path):
    commits = [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}, {"data/facts.json": "{}\n"}]
    outputs, calls, shas, out = _lookup(tmp_path, commits, attest=[(1, {}), (2, {})])
    assert outputs == {"sha": shas[1]} and len(calls) == 1 and "is not read" in out


def test_the_lookup_with_no_branch_or_no_github_is_no_national_data(tmp_path):
    outputs, calls, _s, _o = _lookup(tmp_path, None)
    assert outputs == {"sha": ""} and calls == []
    outputs, _c, _s, out = _lookup(tmp_path / "b", [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}],
                                   attest=[(1, {})], gh_fail=True)
    assert outputs == {"sha": ""}


def test_the_lookup_skips_an_attestation_from_a_commit_off_this_run_s_line(tmp_path):
    """12.2 D-ISO-4 (S2b finding 5): the head's attestation comes from a main commit pushed after S, so it is not
    read; the older commit attested from S's own line is, with a warning."""
    commits = [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}, {"data/national/health.json": '{"a": 2}\n'}]
    work, shas = _world(tmp_path, commits)
    later = _later_main_commit(tmp_path)
    store = [_attestation(_listing_digest(shas["repo"], shas[2]), source=later),
             _attestation(_listing_digest(shas["repo"], shas[1]))]
    step = _steps(DAILY, "gate")[LOOKUP_STEP]
    r, outputs, calls = _run(tmp_path, work, step["run"], {"NATIONAL_LOOKBACK": step["env"]["NATIONAL_LOOKBACK"]},
                             store)
    assert r.returncode == 0 and outputs == {"sha": shas[1]}, (r.stdout, r.stderr)
    assert len(calls) == 2 and all(f"--format json --jq {SOURCE_JQ}" in c for c in calls)
    assert f"national-data {shas[2]} is attested, but by no run of a commit on this commit's first-parent line" \
        in r.stdout
    store = [_attestation(_listing_digest(shas["repo"], shas[2]), source=later)]
    (tmp_path / "b").mkdir()
    r, outputs, _c = _run(tmp_path / "b", work, step["run"], {"NATIONAL_LOOKBACK": "10"}, store)
    assert r.returncode == 0 and outputs == {"sha": ""}


def test_the_lookup_looks_back_at_most_the_configured_commits(tmp_path):
    commits = [SEED_FILES] + [{"data/national/health.json": f'{{"a": {i}}}\n'} for i in range(1, 13)]
    outputs, calls, _s, _o = _lookup(tmp_path, commits, attest=[(1, {})])      # 12 newer unattested commits
    assert outputs == {"sha": ""} and len(calls) == 10


# ------------------------------------------------------------------------------------------------ D2 in the update job

def test_the_update_job_reads_n_outside_data_and_passes_it_to_the_build_only():
    steps = _steps(DAILY, "update")
    names = list(steps)
    co = steps["Check out the gate's national-data commit (N)"]
    assert co["continue-on-error"] is True and co["if"] == "success() && needs.gate.outputs.national_sha != ''"
    assert names.index("Put D's data/ into data/") < names.index(co["name"]) < names.index(PUT_STEP) \
        < names.index("Collect (polite fetch, parse, verify)")
    put = steps[PUT_STEP]
    assert put["continue-on-error"] is True and put["id"] == "national"
    for name in ("Collect (polite fetch, parse, verify)", "Rebuild site from committed data"):
        assert steps[name]["env"]["RECORDS_NATIONAL_DATA"] == "${{ steps.national.outputs.root }}"
    users = [n for n, s in steps.items() if "RECORDS_NATIONAL_DATA" in (s.get("env") or {})]
    assert users == ["Collect (polite fetch, parse, verify)", "Rebuild site from committed data"]
    up = steps["Upload refreshed data"]["with"]["path"]
    assert ".national-data" not in up and "national" not in up.replace("records-data", "")


def test_every_continue_on_error_step_has_its_own_timeout():
    """Architecture 12.3 #10, 12.1 row 4 (`national-isolation/put-step-no-timeout`, N1): continue-on-error does not
    survive a job timeout, so a step that may fail softly must also end softly, well inside its job's budget. "Put
    N's data/national" ends within 2 minutes."""
    for wf in (DAILY, NAT):
        for jname, job in wf["jobs"].items():
            soft = [s for s in job["steps"] if s.get("continue-on-error")]
            for s in soft:
                m = s.get("timeout-minutes")
                assert isinstance(m, int) and 1 <= m < job["timeout-minutes"], (jname, s.get("name"), m)
    assert _steps(DAILY, "update")[PUT_STEP]["timeout-minutes"] == 2


def test_the_two_workflows_are_not_coupled():
    """Architecture 12.3 #10, 12.1 rows 21-23: nothing national-update.yml does or fails to do reaches a daily job.
    No daily job needs a job outside its own chain or a national-only step's outcome; neither workflow triggers the
    other; they share no concurrency group; national-update.yml saves or restores no cache and pushes only
    national-data."""
    daily_jobs = DAILY["jobs"]
    for name, job in daily_jobs.items():
        needs = job.get("needs") or []
        needs = [needs] if isinstance(needs, str) else needs
        assert set(needs) <= set(daily_jobs) and "national" not in " ".join(needs), (name, needs)
        cond = str(job.get("if", ""))
        assert "steps.national" not in cond and "national_sha" not in cond, name     # no job is gated on D2
    # the only daily steps that read D2's outcome are the soft ones that bring N beside the build
    readers = sorted(s["name"] for j in daily_jobs.values() for s in j["steps"]
                     if "national_sha" in str(s.get("if", "")) or "steps.national" in str(s.get("if", ""))
                     or "national_checkout" in str(s.get("env", "")))
    assert readers == sorted(["Check out the gate's national-data commit (N)", PUT_STEP])
    assert all(_steps(DAILY, "update")[n]["continue-on-error"] is True for n in readers)
    assert set(_on(NAT)) == {"schedule", "workflow_dispatch"} and "workflow_run" not in _on(DAILY)
    assert "workflow_call" not in _on(NAT) and "workflow_call" not in _on(DAILY)
    assert NAT["concurrency"]["group"] != DAILY["concurrency"]["group"]
    assert "concurrency" not in yaml.safe_dump(NAT["jobs"])
    for job in NAT["jobs"].values():
        for s in job["steps"]:
            assert "actions/cache" not in s.get("uses", ""), s.get("name")
            assert "cache" not in (s.get("with") or {}), s.get("name")
            # ADR 0016 hold wording: the report issue prints the dispatch command for Brian (an echo, never run)
            ran = [ln for ln in s.get("run", "").splitlines() if not ln.strip().startswith('echo "')]
            assert not [ln for ln in ran if "gh workflow run" in ln or "dispatches" in ln], s.get("name")
    pushes = [ln.strip() for j in NAT["jobs"].values() for s in j["steps"] for ln in s.get("run", "").splitlines()
              if "git push" in ln]
    assert pushes == ['git push origin "HEAD:refs/heads/national-data"']


def _put(tmp_path, checkout="success", n=None, data=True, dest_exists=False):
    work = tmp_path / "ws"
    work.mkdir()
    nd = work / ".national-data"
    _git(tmp_path, "init", "-q", str(nd))
    if data:
        (nd / "data" / "national").mkdir(parents=True)
        (nd / "data" / "national" / "health.json").write_text("{}\n")
    _git(nd, "commit", "-q", "--allow-empty", "-m", "n")
    sha = _git(nd, "rev-parse", "HEAD")
    runner = tmp_path / "runner"
    runner.mkdir()
    if dest_exists:
        (runner / "national").mkdir()
    out = tmp_path / "out"
    out.write_text("")
    env = {**os.environ, "N": n or sha, "CHECKOUT": checkout, "RUNNER_TEMP": str(runner), "GITHUB_OUTPUT": str(out)}
    r = subprocess.run(["bash", "-c", _steps(DAILY, "update")[PUT_STEP]["run"]], cwd=work, env=env,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert not nd.exists()                                  # the checkout is always removed
    return out.read_text(), runner


def test_the_put_step_moves_n_s_national_folder_outside_the_checkout(tmp_path):
    out, runner = _put(tmp_path)
    assert out == f"root={runner / 'national'}\n" and (runner / "national" / "health.json").read_text() == "{}\n"


@pytest.mark.parametrize("kw", [{"checkout": "failure"}, {"n": "f" * 40}, {"data": False}, {"dest_exists": True}],
                         ids=["checkout-failed", "not-n", "no-data", "dest-exists"])
def test_the_put_step_gives_no_root_on_anything_unexpected(tmp_path, kw):
    out, _r = _put(tmp_path, **kw)
    assert out == ""


# ------------------------------------------------------------------------------------------------ D-ISO-9 issue

DEGRADED_STEP = "Open or update the national pages degraded issue"


def _degraded(tmp_path, run_log, open_issue=""):
    """The D-ISO-9 step with a `gh` stub that records its calls and the body file; returns (calls, body)."""
    work, bindir = tmp_path / "work", tmp_path / "bin"
    (work / "build").mkdir(parents=True)
    bindir.mkdir()
    if run_log is not None:
        (work / "build" / "run-log.json").write_text(run_log if isinstance(run_log, str) else json.dumps(run_log))
    calls, body = tmp_path / "calls", tmp_path / "body"
    (bindir / "gh").write_text("#!/bin/bash\n"
                               f'echo "$@" >> "{calls}"\n'
                               f'if [ "$2" = list ]; then echo "{open_issue}"; fi\n'
                               'for ((i=1; i<=$#; i++)); do j=$((i+1)); '
                               f'if [ "${{!i}}" = --body-file ]; then cp "${{!j}}" "{body}"; fi; done\n')
    (bindir / "gh").chmod(0o755)
    step = _steps(DAILY, "update")[DEGRADED_STEP]
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path),
           "GITHUB_SERVER_URL": "https://x", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "1", "GH_TOKEN": "t",
           "NAT_TITLE": step["env"]["NAT_TITLE"]}
    r = subprocess.run(["bash", "-c", step["run"]], cwd=work, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return (calls.read_text().splitlines() if calls.exists() else []), (body.read_text() if body.exists() else "")


def test_the_degraded_issue_step_is_soft_main_only_and_fixed_text():
    step = _steps(DAILY, "update")[DEGRADED_STEP]
    assert step["if"] == "always() && github.ref == 'refs/heads/main'"
    assert step["continue-on-error"] is True and step["timeout-minutes"] <= 5 and "${{" not in step["run"]
    assert step["env"] == {"GH_TOKEN": "${{ github.token }}", "NAT_TITLE": "Daily update: national pages degraded"}
    assert "--app github-actions" in step["run"] and "--body-file" in step["run"]
    names = list(_steps(DAILY, "update"))
    assert names.index("Site checks") < names.index(DEGRADED_STEP) < names.index("Upload refreshed data")


def test_a_rebuild_only_run_writes_no_run_log_so_opens_no_degraded_issue():
    """D-ISO-13 (S2c nit c), as built: the rebuild-only step never runs `collector run` (the one writer of
    build/run-log.json), and the D-ISO-9 step stops when that file is absent; the comment says so."""
    steps = _steps(DAILY, "update")
    rebuild = steps["Rebuild site from committed data"]
    assert rebuild["if"] == "github.event_name == 'workflow_dispatch' && !inputs.collect"
    assert "collector run" not in rebuild["run"] and "run-log" not in rebuild["run"]
    assert '[ -f "$log" ] || exit 0' in steps[DEGRADED_STEP]["run"]
    text = DAILY_PATH.read_text(encoding="utf-8")
    assert "D-ISO-13 (S2c nit c, recorded as built)" in text


@pytest.mark.skipif(not __import__("shutil").which("jq"), reason="jq not installed")
@pytest.mark.parametrize("run_log", [None, "{not json", {}, {"national": "off"}, {"national": "built"},
                                     {"national": "built", "national_states": {}}, {"rpc": {"exit": 0}}],
                         ids=["no-log", "not-json", "empty", "off", "built", "built-no-states", "no-key"])
def test_no_degrade_opens_nothing(tmp_path, run_log):
    calls, _b = _degraded(tmp_path, run_log)
    assert calls == []


@pytest.mark.skipif(not __import__("shutil").which("jq"), reason="jq not installed")
@pytest.mark.parametrize("open_issue", ["", "9"])
def test_a_degraded_build_opens_or_comments_on_one_issue(tmp_path, open_issue):
    calls, body = _degraded(tmp_path, {"national": "degraded"}, open_issue=open_issue)
    assert calls[-1].startswith("issue comment 9" if open_issue else
                                "issue create --repo o/r --title Daily update: national pages degraded")
    assert len(calls) == 2 and "national: degraded; governments degraded: 0" in body and "https://x/o/r/actions/runs/1" \
        in body


@pytest.mark.skipif(not __import__("shutil").which("jq"), reason="jq not installed")
def test_a_degraded_government_is_named_by_id_and_state_word_only(tmp_path):
    """The body holds only ids and state words that pass the step's checks: any other text is "unknown"."""
    sentinel = "SENTINEL-ITEM-TEXT"
    states = {"place-4715160": "withheld-items", "county-47125": "adapter-error",
              f"place-1 {sentinel}": "bad-date", "place-0000001": f"bad-date {sentinel}",
              "sde-1234567": {"x": sentinel}, "cousub-123456\n- injected: line": "render-error",
              "place-47125": "bad-file"}
    calls, body = _degraded(tmp_path, {"national": "built", "national_states": states})
    assert calls[-1].startswith("issue create")
    assert sentinel not in body and "injected" not in body
    assert "- place-4715160: withheld-items\n" in body and "- county-47125: adapter-error\n" in body
    assert "- unknown: unknown\n" in body and "- place-0000001: unknown\n" in body and "- sde-1234567: unknown\n" in body
    assert "- unknown: bad-file\n" in body                     # a place id with a county's length: not an id
    rows = [ln for ln in body.splitlines() if ln.startswith("- ")]
    assert all(re.fullmatch(r"- [a-z0-9-]+: [a-z-]+", ln) for ln in rows), rows
    assert "national: built; governments degraded: " in body
    many = {f"place-{1000000 + i}": "bad-instant" for i in range(60)}
    _c, body = _degraded(tmp_path / "many", {"national": "degraded", "national_states": many})
    assert "governments degraded: 60" in body and body.count(": bad-instant\n") == 50


@pytest.mark.skipif(not __import__("shutil").which("jq"), reason="jq not installed")
def test_more_than_twenty_percent_stale_opens_the_issue(tmp_path):
    """S2b ruling 5 (architecture 6 "Observability"; code review nit 4, national-observability/no-root-silent): the
    run log's `national_stale.alarm` (sitegen.national_pages.stale_report) opens the D-ISO-9 issue with no degraded
    state; the body holds the counts and only ids that pass the id check. No alarm: nothing."""
    sentinel = "SENTINEL-ITEM-TEXT"
    stale = {"covered": 4, "stale": 3, "alarm": True, "ids": ["place-4799990", f"x {sentinel}\n- injected", "place-1"]}
    calls, body = _degraded(tmp_path, {"national": "built", "national_states": {}, "national_stale": stale})
    assert calls[-1].startswith("issue create --repo o/r --title Daily update: national pages degraded")
    assert "stale: 3 of 4 collected governments" in body and "- place-4799990\n" in body
    assert body.count("- unknown\n") == 2 and sentinel not in body and "injected" not in body
    for quiet in ({"covered": 5, "stale": 1, "alarm": False, "ids": ["place-4799990"]}, {"alarm": "true"}, "junk"):
        calls, _b = _degraded(tmp_path / str(len(str(quiet))), {"national": "built", "national_stale": quiet})
        assert calls == [], quiet
    _c, body = _degraded(tmp_path / "odd", {"national": "built", "national_stale": {"covered": "9; x", "alarm": True}})
    assert "stale: 0 of unknown collected governments" in body


@pytest.mark.skipif(not __import__("shutil").which("jq"), reason="jq not installed")
@pytest.mark.parametrize("run_log,first", [
    ({"national": "built", "national_stale": {"covered": 4, "alarm": True, "ids": []}},
     "More than 20% of the covered national governments were stale in this run (none was built degraded): "),
    ({"national": "degraded"}, "The national pages were built degraded in this run: "),
    ({"national": "built", "national_states": {"place-4715160": "bad-date"}},
     "The national pages were built degraded in this run: "),
    ({"national": "degraded", "national_stale": {"covered": 4, "alarm": True, "ids": []}},
     "The national pages were built degraded, and more than 20% of the covered governments were stale, in this run: ")],
    ids=["stale-only", "degraded", "degraded-government", "both"])
def test_the_issue_s_opening_line_names_its_cause(tmp_path, run_log, first):
    """Security review bbc603a F6 / code review #7 (national-observability/alarm-says-degraded): an issue the stale
    alarm alone opened never says "built degraded"."""
    _c, body = _degraded(tmp_path, run_log)
    assert body.splitlines()[0] == first + "https://x/o/r/actions/runs/1"
    if "none was built degraded" in first:
        assert "pages were built degraded" not in body


# D-ISO-10 (code review findings 2 and 3): the D-ISO-9 step's shell rules against the Python they copy.
CASE_RE = re.compile(r'case "\$state" in ([a-z|-]+)\) ;; \*\) state=unknown ;; esac')
ID_TEST_RE = re.compile(r'\[\[ "\$id" =~ (\S+) \]\] \|\| id=unknown')


def _shell_rules():
    run = _steps(DAILY, "update")[DEGRADED_STEP]["run"]
    cases, ids = CASE_RE.findall(run), ID_TEST_RE.findall(run)
    # one id rule: the degraded list and (S2b ruling 5) the stale list each check ids with the same regex
    assert len(cases) == 1 and 1 <= len(ids) <= 2 and len(set(ids)) == 1, (cases, ids)
    return cases[0].split("|"), ids[0]


def test_the_degraded_step_s_state_words_are_degraded_states():
    """The `case` list equals sitegen.national_pages.DEGRADED_STATES, so a new degraded state (B-ISO-9's bad-file)
    can never show as "unknown" in the issue unseen. Fails until B-ISO-9 adds bad-file to DEGRADED_STATES."""
    from sitegen import national_pages as npg
    words, _r = _shell_rules()
    assert len(words) == len(set(words)) and set(words) == set(npg.DEGRADED_STATES), (words, npg.DEGRADED_STATES)


def test_the_degraded_step_s_id_rule_is_id_layer():
    """The shell id regex accepts exactly what sitegen.national_guards.id_layer accepts: every layer at every length
    from 1 to 12 digits, the 12.3 #13 and checked_id bad ids, and non-ASCII digits."""
    from sitegen.national_guards import GEOID_DIGITS, id_layer
    _w, regex = _shell_rules()
    cands = [f"{layer}-{d * n}" for layer in (*GEOID_DIGITS, "tract", "Place") for n in range(1, 13) for d in "09"]
    cands += ["county-4712", "county-47125/../x", "../county-47125", "place-47125", "County-47125", "county-47125\n",
              "", "unknown", "place-4715160 x", "xplace-4715160", "place-471516a", "place--4715160", "place4715160",
              "place-\uff14\uff17\uff11\uff15\uff11\uff16\uff10", "place-\u0664\u0667\u0661\u0665\u0661\u0666\u0660",
              "place-4715160\u200b", "SENTINEL-ITEM-TEXT", "place-4715160\r"]
    script = f'while IFS= read -r -d "" id; do if [[ "$id" =~ {regex} ]]; then echo y; else echo n; fi; done'
    for locale in ("C.UTF-8", "C"):
        r = subprocess.run(["bash", "-c", script], input="".join(c + "\0" for c in cands).encode(), capture_output=True,
                           env={**os.environ, "LC_ALL": locale})
        assert r.returncode == 0, r.stderr
        got = r.stdout.decode().split()
        assert len(got) == len(cands)
        diff = [(c, g) for c, g in zip(cands, got) if (g == "y") != (id_layer(c) is not None)]
        assert diff == [], (locale, diff)
    assert sum(id_layer(c) is not None for c in cands) == 2 * len(GEOID_DIGITS)     # each layer's length, 0s and 9s


EXACT_ID = r"(place-[0-9]{7}|county-[0-9]{5}|cousub-[0-9]{10}|(sdu|sds|sde)-[0-9]{7})"


def test_every_body_id_rule_is_the_one_exact_rule():
    """D-ISO-16: every copy of the body-id rule, read from its file, equals the string built from GEOID_DIGITS and
    accepts each id_layer shape, refusing place-12345 and county-1234567 (no loose {5,10} range survives)."""
    from sitegen.national_guards import GEOID_DIGITS, id_layer
    sds = [k for k, v in GEOID_DIGITS.items() if k.startswith("sd")]
    parts = [f"{k}-[0-9]{{{v}}}" for k, v in GEOID_DIGITS.items() if k not in sds]
    parts.append(f"({'|'.join(sds)})-[0-9]{{{GEOID_DIGITS[sds[0]]}}}")
    assert len({GEOID_DIGITS[k] for k in sds}) == 1
    built = "(" + "|".join(parts) + ")"
    assert built == EXACT_ID
    daily, nat = DAILY_PATH.read_text(encoding="utf-8"), NAT_TEXT
    schema = json.loads((ROOT / "schema" / "daylight-upcoming.schema.json").read_text(encoding="utf-8"))
    schema_text = json.dumps(schema)
    runpy = (ROOT / "collector" / "national" / "run.py").read_text(encoding="utf-8")
    copies = {
        "daily NPATHS": (daily.count(f"bodies/{built}\\\\.json|cache/{built}/"), 1),
        "nat NPATHS": (nat.count(f"bodies/{built}\\\\.json|cache/{built}/"), 2),
        "nat validate id": (nat.count(f"id='{built}'"), 1),
        "schema body.id": (schema_text.count(f'"^{built}$"'.replace("\\", "\\\\")), 1),
        "run.py BODY_FILE_RE": (runpy.count(f'BODY_FILE_RE = re.compile(r"{built}\\.json")'), 1),
    }
    bad = {k: v for k, v in copies.items() if v[0] != v[1]}
    assert bad == {}, bad
    for text in (daily, nat, schema_text, runpy):
        assert "{5,10}" not in text
    rx = re.compile(built)
    for layer, n in GEOID_DIGITS.items():
        assert rx.fullmatch(f"{layer}-{'7' * n}") and id_layer(f"{layer}-{'7' * n}") is not None
    for bad_id in ("place-12345", "county-1234567", "cousub-12345", "sdu-12345"):
        assert not rx.fullmatch(bad_id) and id_layer(bad_id) is None
    from collector.national.run import BODY_FILE_RE
    assert not BODY_FILE_RE.fullmatch("place-12345.json") and BODY_FILE_RE.fullmatch("county-47125.json")


NO_ATTEST = "no attestation by national-update.yml on main for this commit: not read."
OFF_LINE = "is attested, but by no run of a commit on this commit's first-parent line: not read."


def test_the_lookup_warning_says_no_attestation_when_the_filter_keeps_none(tmp_path):
    """D-ISO-17: an empty jq result prints the no-attestation text; a digest off the first-parent line keeps the
    old text. Both strings are pinned."""
    run = _steps(DAILY, "gate")[LOOKUP_STEP]["run"]
    assert run.count(NO_ATTEST) == 1 and run.count(OFF_LINE) == 1
    commits = [SEED_FILES, {"data/national/health.json": '{"a": 1}\n'}]
    work, shas = _world(tmp_path, commits)
    step = _steps(DAILY, "gate")[LOOKUP_STEP]
    digest = _listing_digest(shas["repo"], shas[1])
    store = [_attestation(digest, **LEAKS["no-signer"])]
    r, outputs, _c = _run(tmp_path, work, step["run"], {"NATIONAL_LOOKBACK": step["env"]["NATIONAL_LOOKBACK"]}, store)
    assert f"national-data {shas[1]}: {NO_ATTEST}" in r.stdout and OFF_LINE not in r.stdout, (r.stdout, r.stderr)
    assert outputs == {"sha": ""}


# ------------------------------------------------------------------------------------------------ push job

def _push_world(tmp_path, artifact: dict):
    """origin with national-data at the seed N, a checkout of N (as actions/checkout leaves it), and the artifact
    folder in RUNNER_TEMP. Returns (work, origin, runner, N)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", str(origin))
    repo, n = _seed_repo(tmp_path)
    _git(repo, "push", "-q", f"file://{origin}", "HEAD:refs/heads/national-data")
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", "--branch", "national-data", f"file://{origin}", str(work))
    _git(work, "checkout", "-q", "--detach", n)
    runner = tmp_path / "runner"
    art = runner / "national-data"
    art.mkdir(parents=True)
    for rel, text in artifact.items():
        (art / rel).parent.mkdir(parents=True, exist_ok=True)
        (art / rel).write_text(text)
    return work, origin, runner, n


def _push_run(tmp_path, work, runner, name, env):
    out = tmp_path / "out"
    out.write_text("")
    full = {**os.environ, "RUNNER_TEMP": str(runner), "GITHUB_OUTPUT": str(out), **env,
            "GIT_AUTHOR_DATE": "2026-11-20T00:00:00Z", "GIT_COMMITTER_DATE": "2026-11-20T00:00:00Z"}
    r = subprocess.run(["bash", "-c", _steps(NAT, "push")[name]["run"]], cwd=work, env=full, capture_output=True,
                       text=True)
    return r, dict(ln.split("=", 1) for ln in out.read_text().splitlines() if "=" in ln)


GOOD_ARTIFACT = {"health.json": '{"place-4164900": {}}\n', "proposals.json": "[]\n",
                 "bodies/place-4164900.json": "{}\n", "cache/place-4164900/77.json": "{}\n"}


def test_the_push_job_commits_only_data_national_on_n_and_pushes_national_data(tmp_path):
    work, origin, runner, n = _push_world(tmp_path, GOOD_ARTIFACT)
    r, _o = _push_run(tmp_path, work, runner, VALIDATE_STEP, {})
    assert r.returncode == 0, r.stdout
    r, outputs = _push_run(tmp_path, work, runner, COMMIT_STEP, {"N": n})
    assert r.returncode == 0 and outputs["committed"] == "yes", (r.stdout, r.stderr)
    sha = outputs["sha"]
    assert _git(work, "rev-parse", f"{sha}^") == n
    changed = _git(work, "diff-tree", "-r", "--no-commit-id", "--name-only", n, sha).splitlines()
    assert changed and all(p.startswith("data/national/") for p in changed)
    assert _git(work, "ls-tree", "--name-only", sha) == "data"
    listing = runner / "national-data-listing"
    assert hashlib.sha256(listing.read_bytes()).hexdigest() == _listing_digest(work, sha)
    r, _o = _push_run(tmp_path, work, runner, PUSH_STEP, {"SHA": sha})
    assert r.returncode == 0, r.stderr
    assert _git(origin, "rev-parse", "refs/heads/national-data") == sha
    assert _git(origin, "for-each-ref", "--format=%(refname)") == "refs/heads/national-data"


def test_no_change_commits_attests_and_pushes_nothing(tmp_path):
    work, origin, runner, n = _push_world(tmp_path, {"health.json": "{}\n", "proposals.json": "[]\n"})
    r, outputs = _push_run(tmp_path, work, runner, COMMIT_STEP, {"N": n})
    assert r.returncode == 0 and "committed" not in outputs and "No national data changes." in r.stdout
    steps = _steps(NAT, "push")
    for name in ("Attest the national-data listing", PUSH_STEP):
        assert steps[name]["if"] == "steps.commit.outputs.committed == 'yes'"
    assert list(steps).index("Attest the national-data listing") < list(steps).index(PUSH_STEP)


@pytest.mark.parametrize("extra", [{"directory.yml": "x"}, {"bodies/bad.json": "{}"}, {"notes.txt": "x"},
                                   {"cache/place-4164900/a/1.json": "{}"}, {"bodies/.place-4164900.json.tmp": "{}"},
                                   {"bodies/place-4164900 .json": "{}"}],
                         ids=["yml", "bad-id", "txt", "nested", "temp-file", "space"])
def test_the_validation_refuses_anything_but_the_collector_s_files(tmp_path, extra):
    work, _o, runner, _n = _push_world(tmp_path, {**GOOD_ARTIFACT, **extra})
    r, _x = _push_run(tmp_path, work, runner, VALIDATE_STEP, {})
    assert r.returncode != 0 and "::error::" in r.stdout


def test_the_validation_refuses_a_symlink_or_missing_health(tmp_path):
    work, _o, runner, _n = _push_world(tmp_path, GOOD_ARTIFACT)
    os.symlink("/etc/passwd", runner / "national-data" / "bodies" / "place-4100001.json")
    r, _x = _push_run(tmp_path, work, runner, VALIDATE_STEP, {})
    assert r.returncode != 0
    work, _o, runner, _n = _push_world(tmp_path / "b", {"proposals.json": "[]\n"})
    r, _x = _push_run(tmp_path / "b", work, runner, VALIDATE_STEP, {})
    assert r.returncode != 0 and "no health.json" in r.stdout


def test_the_commit_step_refuses_a_checkout_that_is_not_n(tmp_path):
    work, _o, runner, _n = _push_world(tmp_path, GOOD_ARTIFACT)
    r, outputs = _push_run(tmp_path, work, runner, COMMIT_STEP, {"N": "0" * 40})
    assert r.returncode != 0 and outputs == {}


def test_a_concurrent_push_to_national_data_fails_loudly(tmp_path):
    work, origin, runner, n = _push_world(tmp_path, GOOD_ARTIFACT)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", "--branch", "national-data", f"file://{origin}", str(other))
    (other / "data" / "national" / "proposals.json").write_text("[1]\n")
    _git(other, "commit", "-qam", "moved")
    _git(other, "push", "-q", "origin", "HEAD:refs/heads/national-data")
    r, outputs = _push_run(tmp_path, work, runner, COMMIT_STEP, {"N": n})
    r, _x = _push_run(tmp_path, work, runner, PUSH_STEP, {"SHA": outputs["sha"]})
    assert r.returncode != 0


def test_the_attestation_subject_is_the_commit_s_listing():
    attest = _steps(NAT, "push")["Attest the national-data listing"]
    assert attest["uses"].startswith("actions/attest-build-provenance@96278af6caaf10aea03fd8d33a09a777ca52d62f")
    assert attest["with"] == {"subject-path": "${{ runner.temp }}/national-data-listing"}
    assert 'listing="$RUNNER_TEMP/national-data-listing"' in _steps(NAT, "push")[COMMIT_STEP]["run"]


# ------------------------------------------------------------------------------------------------ report job

def test_the_report_issue_is_fixed_text_and_job_results_only():
    job = NAT["jobs"]["report"]
    cond = " ".join(job["if"].split())
    for want in ("always()", "needs.collect.result == 'failure'", "needs.collect.result == 'cancelled'",
                 "needs.push.result == 'failure'", "needs.gate.result == 'failure'",
                 "needs.collect.outputs.flagged == 'yes'", "needs.counts.result == 'failure'",
                 "needs.counts.result == 'cancelled'"):
        assert want in cond, want
    step = job["steps"][0]
    assert len(job["steps"]) == 1 and "uses" not in step and "${{" not in step["run"]
    assert "--app github-actions" in step["run"] and "--body-file" in step["run"]
    assert step["env"]["NATIONAL_TITLE"] == "National update: run failed or flagged"
    body = [ln.strip() for ln in step["run"].splitlines() if ln.strip().startswith("echo ")]
    assert body[:4] == ['echo "The national update needs a look: $GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/'
                        '$GITHUB_RUN_ID"', 'echo ""',
                        'echo "gate: $(word "$GATE"); collect: $(word "$COLLECT"); push: $(word "$PUSH"); flagged '
                        '(exit 3): $flagged."', 'echo ""']


RESTORED = ['echo "A failed collect or push changes nothing on national-data; a flagged run still pushed its outputs. '
            'The"',
            'echo "Clarksville site is not affected: the daily deploy shows national governments as stale until a good '
            'run."']


def test_the_report_issue_restores_the_not_affected_line():
    """12.3 #12 (S2b nit d, architecture 12.1 row 24): the "not affected" sentence was dropped until 12.3 #1-9 passed
    on main; they do (tests/test_national_isolation.py, #69), so the body ends with it again, as first written
    (f683c2a2), and the comment above the step no longer says it is untrue."""
    step = NAT["jobs"]["report"]["steps"][0]
    body = [ln.strip() for ln in step["run"].splitlines() if ln.strip().startswith("echo ")]
    assert body[4:6] == RESTORED
    assert "it is untrue until" not in NAT_PATH.read_text(encoding="utf-8")


def test_only_the_counts_job_names_an_environment_and_reads_a_secret():
    """main-protect I-wf (main-protect-invariant.md note 2026-11-20; ADR 0016, architecture 13.7): national-update.yml
    reaches neither github-pages nor morning-note; exactly one job, counts, names request-counts, and exactly one line
    reads a secret, the count step's key; protect-main pins the file and checks this shape too."""
    assert {n: j["environment"] for n, j in NAT["jobs"].items() if "environment" in j} == {"counts": "request-counts"}
    assert all(isinstance(j, dict) and "uses" not in j for j in NAT["jobs"].values())
    assert re.findall(r"(?<![A-Za-z0-9_])secrets(?![A-Za-z0-9_])", NAT_TEXT) == ["secrets"]
    assert NAT_TEXT.count("${{ secrets.BUTTONDOWN_COUNTS_KEY }}") == 1
    assert _steps(NAT, "counts")[COUNT_STEP]["env"]["BUTTONDOWN_API_KEY"] == "${{ secrets.BUTTONDOWN_COUNTS_KEY }}"
    assert "env" not in NAT["jobs"]["counts"] and "env" not in NAT


# ------------------------------------------------------------------------------------------------ counts job (ADR 0016)
# D-US13: architecture 13.3 (job), 13.4 (interface as built), 13.7 (push, report, protect-main), 13.8 (never zeroed);
# security review us13-counts/* (docs/reviews/security-us13-request-counts-design.md).
COUNT_STEP = "Count the requests (read-only key)"
PREV_STEP = "Read the previous request counts from the gate's national-data head (N)"
PUT_COUNTS_STEP = "Put the request counts in the national data"
DOWNLOAD_COUNTS_STEP = "Download the request counts"
# D-US13-2 (I-counts, architecture 13.14 row 8): --requested is this run's own checkout's requested.yml, never N,
# national-data or an artifact.
REQUESTED_ARG = '--requested "$ROOT/config/national/requested.yml"'
LAUNCH = ("""python -I -S -X pycache_prefix="$pc" -c 'import sys; sys.path.insert(0, sys.argv[1]); from """
          """tools.national.request_counts import main; sys.exit(main(sys.argv[2:]))' "$ROOT" --out "$OUT" """
          + REQUESTED_ARG)
# B-US13-5 adds --requested to the module in parallel; until it lands in this checkout, the test that runs the real
# module under the step expects the module's exit-1 'bad arguments' (marked; the mark lifts itself once it lands).
REAL_MODULE_HAS_REQUESTED = "--requested" in (ROOT / "tools" / "national" / "request_counts.py").read_text(
    encoding="utf-8")
REQUESTS = '{"counts":{"place-4752006":7},"floor":5,"schema":"daylight-requests/1","taken":"2026-11-25"}\n'


def _counts_ctx(event, attempt="1", actor="gn0sh", triggering="gn0sh", ref="refs/heads/main", ready="yes",
                schedule=None, countday="yes", request=None, accept=None) -> dict:
    return {**_route(event, attempt, actor, triggering, ref, ready), "github.event.schedule": schedule,
            "needs.gate.outputs.countday": countday, "inputs.request_counts": request,
            "inputs.counts_accept_drop": accept}


# us13-counts/membership-oracle (weekly refresh): the 16:23 UTC line on the count day, or gn0sh's dispatch.
COUNTS_ROUTES = {
    "schedule-1623-count-day": (_counts_ctx("schedule", actor="bot", triggering="bot", schedule="23 16 * * *"), True),
    "schedule-1623-other-day": (_counts_ctx("schedule", schedule="23 16 * * *", countday="no"), False),
    "schedule-1623-no-countday-output": (_counts_ctx("schedule", schedule="23 16 * * *", countday=None), False),
    "schedule-0423-count-day": (_counts_ctx("schedule", schedule="23 4 * * *"), False),
    "schedule-rerun-by-gn0sh": (_counts_ctx("schedule", "2", schedule="23 16 * * *"), False),
    "schedule-rerun-by-another": (_counts_ctx("schedule", "2", triggering="mallory", schedule="23 16 * * *"), False),
    "schedule-other-ref": (_counts_ctx("schedule", ref="refs/heads/x", schedule="23 16 * * *"), False),
    "schedule-gate-not-ready": (_counts_ctx("schedule", ready="no", schedule="23 16 * * *"), False),
    "dispatch-gn0sh-request-counts": (_counts_ctx("workflow_dispatch", countday="no", request=True, accept=False), True),
    "dispatch-gn0sh-accept-drop-only": (_counts_ctx("workflow_dispatch", countday="no", request=False, accept=True),
                                        True),
    "dispatch-gn0sh-neither": (_counts_ctx("workflow_dispatch", request=False, accept=False), False),
    "dispatch-gn0sh-budget-only": (_counts_ctx("workflow_dispatch"), False),
    "dispatch-by-another": (_counts_ctx("workflow_dispatch", actor="mallory", triggering="mallory", request=True),
                            False),
    "dispatch-gn0sh-rerun-by-another": (_counts_ctx("workflow_dispatch", "2", triggering="mallory", request=True),
                                        False),
    "dispatch-gn0sh-rerun-by-gn0sh": (_counts_ctx("workflow_dispatch", "2", request=True), False),
    "dispatch-other-ref": (_counts_ctx("workflow_dispatch", ref="refs/heads/x", request=True), False),
    "dispatch-gate-not-ready": (_counts_ctx("workflow_dispatch", ready="no", request=True), False),
}


@pytest.mark.parametrize("route", sorted(COUNTS_ROUTES))
def test_the_counts_if_runs_weekly_or_on_gn0sh_s_dispatch_only(route):
    ctx, runs = COUNTS_ROUTES[route]
    assert _expr(NAT["jobs"]["counts"]["if"], ctx) is runs


def test_the_counts_schedule_line_is_one_of_on_s_lines():
    assert "23 16 * * *" in [c["cron"] for c in _on(NAT)["schedule"]]


def _fake_date(bindir, epoch):
    real = shutil.which("date")
    (bindir / "date").write_text(f'#!/bin/sh\nexec {real} -d "@{epoch}" "$@"\n')
    (bindir / "date").chmod(0o755)


@pytest.mark.parametrize("utc,countday", [
    ("2026-12-02T21:43:00Z", "yes"),    # Wednesday's 16:23 line, earliest arrival seen
    ("2026-12-03T02:57:00Z", "yes"),    # the same run arriving after midnight UTC: still Wednesday in Chicago
    ("2026-12-02T02:57:00Z", "no"),     # Tuesday's run arriving after midnight UTC (Wednesday UTC)
    ("2026-12-03T21:43:00Z", "no"),     # Thursday
    ("2026-07-01T21:43:00Z", "yes"),    # daylight saving time
    ("2026-07-02T02:57:00Z", "yes"),
    ("2026-07-02T21:43:00Z", "no"),
], ids=["wed-2143", "wed-run-thu-0257-utc", "tue-run-wed-0257-utc", "thu", "dst-wed", "dst-wed-late", "dst-thu"])
def test_the_gate_prints_the_count_day_in_site_time(tmp_path, utc, countday):
    """architecture 13.3: the 16:23 UTC line has arrived 21:43 to 02:57 UTC, so a UTC weekday would count twice or
    not at all some weeks; site time keeps exactly one count day a week."""
    from datetime import datetime
    epoch = int(datetime.fromisoformat(utc.replace("Z", "+00:00")).timestamp())
    work, _shas = _world(tmp_path, [SEED_FILES])
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    _fake_date(bindir, epoch)
    step = _steps(NAT, "gate")[GATE_STEP]
    env = {"SHA": _git(work, "rev-parse", "HEAD"), "NATIONAL_DATA_SEED_DIGEST": step["env"]["NATIONAL_DATA_SEED_DIGEST"]}
    r, outputs, _c = _run(tmp_path, work, step["run"], env)
    assert r.returncode == 0 and outputs["ready"] == "yes", (r.stdout, r.stderr)
    raw = dict(ln.split("=", 1) for ln in (tmp_path / "github-output").read_text().splitlines())
    assert raw["countday"] == countday
    assert f"Count day (Wednesday, site time): {countday}." in r.stdout


def test_the_count_day_zone_is_the_site_zone():
    site = yaml.safe_load((ROOT / "config" / "site.yml").read_text(encoding="utf-8"))
    run = _steps(NAT, "gate")[GATE_STEP]["run"]
    assert f'"$(TZ={site["site_timezone"]} date +%u)" = 3' in run
    assert NAT["jobs"]["gate"]["outputs"]["countday"] == "${{ steps.check.outputs.countday }}"


def test_the_counts_job_shape():
    """us13 Q3 (the shape protect-main checks too): needs gate, request-counts, contents: read only, no persisted
    token, no pip install, no cache, no downloaded artifact; uploads only requests.json, one day, only on exit 0."""
    job = NAT["jobs"]["counts"]
    assert job["needs"] == "gate" and job["environment"] == "request-counts"
    assert job["permissions"] == {"contents": "read"} and job["runs-on"] == "ubuntu-24.04"
    assert job["outputs"] == {"outcome": "${{ steps.count.outputs.outcome }}"}
    uses = [s["uses"].split("@")[0] for s in job["steps"] if "uses" in s]
    assert uses == ["actions/setup-python", "actions/checkout", "actions/upload-artifact"]
    text = yaml.safe_dump(job)
    for word in ("download-artifact", "actions/cache", "cache:", "pip install", "github.token", "GH_TOKEN",
                 "GITHUB_TOKEN", "git push", "gh "):
        assert word not in text, word
    steps = _steps(NAT, "counts")
    assert steps["Check out this run's commit"]["with"] == {"ref": "${{ github.sha }}", "path": "code",
                                                            "persist-credentials": False}
    for s in job["steps"]:
        assert "${{" not in s.get("run", ""), s["name"]               # every value comes in through env
        assert "timeout-minutes" in s
    assert steps[COUNT_STEP]["env"] == {"BUTTONDOWN_API_KEY": "${{ secrets.BUTTONDOWN_COUNTS_KEY }}",
                                        "COUNTS_ACCEPT_DROP": "${{ inputs.counts_accept_drop }}",
                                        "PREV": "${{ steps.previous.outputs.file }}"}
    assert steps[PREV_STEP]["env"] == {"N": "${{ needs.gate.outputs.sha }}", "SHA": "${{ github.sha }}"}
    up = steps["Upload the request counts"]
    assert up["if"] == "steps.count.outputs.outcome == 'written'"
    assert up["with"] == {"name": "request-counts", "path": "${{ runner.temp }}/request-counts/requests.json",
                          "retention-days": 1, "if-no-files-found": "error"}


def test_the_count_step_launches_the_module_as_the_interface_says():
    """us13-counts/invocation-path and log-injection (architecture 13.4 interface as built): -I -S, a fresh
    pycache_prefix on its own line, the checkout root alone on sys.path, --out and one of --previous or --no-previous
    only, workflow commands stopped around the output, no file command reachable, the output never captured."""
    run = _steps(NAT, "counts")[COUNT_STEP]["run"]
    lines = [ln.strip() for ln in run.splitlines()]
    assert lines.count(LAUNCH + ' --no-previous') == 1 and lines.count(LAUNCH + ' --previous "$PREV"') == 1
    assert sum("python" in ln for ln in lines) == 2
    assert lines.count("pc=$(mktemp -d) || fail \"could not make the pycache folder.\"") == 1
    assert lines.count("env -u GITHUB_OUTPUT -u GITHUB_ENV -u GITHUB_PATH -u GITHUB_STATE -u GITHUB_STEP_SUMMARY \\") == 2
    assert 'echo "::stop-commands::$token"' in lines and 'echo "::$token::"' in lines
    assert lines.index('echo "::stop-commands::$token"') < lines.index("rc=$?") < lines.index('echo "::$token::"')
    for ln in lines:
        if "python" in ln:
            assert not re.search(r"[>|]|\$\(|2>|&>", ln.replace('"$(', "")), ln
    assert 'ROOT="$GITHUB_WORKSPACE/code"' in lines and 'OUT="$RUNNER_TEMP/request-counts"' in lines
    prev = _steps(NAT, "counts")[PREV_STEP]["run"]
    assert 'prev=$(mktemp -d "$RUNNER_TEMP/counts-previous.XXXXXXXXXX")' in prev    # outside the checkout


def _counts_world(tmp_path, python=None):
    """GITHUB_WORKSPACE with code/ (a fake checkout root holding tools/national/request_counts.py that reports what
    it sees), RUNNER_TEMP, a previous file in a counts-previous folder planted with modules that must never load, and
    a current folder planted the same way."""
    ws, runner, cwd = tmp_path / "ws", tmp_path / "runner", tmp_path / "cwd"
    pkg = ws / "code" / "tools" / "national"
    pkg.mkdir(parents=True)
    runner.mkdir()
    cwd.mkdir()
    (ws / "code" / "tools" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text("")
    (pkg / "request_counts.py").write_text(
        "import json, os, sys\n"
        "def main(argv):\n"
        "    print('REPORT ' + json.dumps({'argv': argv, 'path': sys.path, 'flags': [sys.flags.isolated,\n"
        "          sys.flags.no_site], 'accept': os.environ.get('COUNTS_ACCEPT_DROP'),\n"
        "          'key': os.environ.get('BUTTONDOWN_API_KEY'), 'out': 'GITHUB_OUTPUT' in os.environ,\n"
        "          'summary': 'GITHUB_STEP_SUMMARY' in os.environ, 'pyc': sys.pycache_prefix}))\n"
        "    print('::warning::injected')\n"
        "    out = argv[argv.index('--out') + 1]\n"
        "    open(os.path.join(out, 'requests.json'), 'w').write('{}\\n')\n"
        "    return 0\n")
    prev = runner / "counts-previous.abcdefghij"
    for d in (prev, cwd):
        d.mkdir(exist_ok=True)
        (d / "json.py").write_text("raise SystemExit(97)\n")
        (d / "tools" / "national").mkdir(parents=True)
        (d / "tools" / "__init__.py").write_text("raise SystemExit(98)\n")
    (prev / "requests.json").write_text(REQUESTS)
    return ws, runner, cwd, prev / "requests.json"


def _count_run(tmp_path, ws, runner, cwd, prev, accept="", key="k" * 20, bindir=None):
    out = tmp_path / "github-output"
    out.write_text("")
    path = f"{bindir}:{os.environ['PATH']}" if bindir else os.environ["PATH"]
    env = {**os.environ, "PATH": path, "GITHUB_WORKSPACE": str(ws), "RUNNER_TEMP": str(runner),
           "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
           "BUTTONDOWN_API_KEY": key, "COUNTS_ACCEPT_DROP": accept, "PREV": prev}
    env.pop("PYTHONPATH", None)
    r = subprocess.run(["bash", "-c", _steps(NAT, "counts")[COUNT_STEP]["run"]], cwd=cwd, env=env,
                       capture_output=True, text=True, timeout=120)
    return r, dict(ln.split("=", 1) for ln in out.read_text().splitlines() if "=" in ln)


@pytest.mark.parametrize("with_prev", [True, False], ids=["previous", "first-count"])
def test_the_count_step_runs_python_isolated_with_only_the_root_on_sys_path(tmp_path, with_prev):
    """us13-counts/invocation-path: a json.py or tools/ package beside the previous file or in the current folder
    never loads; the root is the only folder added to sys.path; the previous file's folder is not on it."""
    ws, runner, cwd, prev = _counts_world(tmp_path)
    r, outputs = _count_run(tmp_path, ws, runner, cwd, str(prev) if with_prev else "", accept="true")
    assert r.returncode == 0 and outputs == {"outcome": "written"}, (r.stdout, r.stderr)
    rep = json.loads([ln for ln in r.stdout.splitlines() if ln.startswith("REPORT ")][0][len("REPORT "):])
    root = str(ws / "code")
    assert rep["path"][0] == root and root not in rep["path"][1:]
    assert not [p for p in rep["path"] if p.startswith(str(tmp_path)) and p != root], rep["path"]
    assert str(prev.parent) not in rep["path"] and "" not in rep["path"] and str(cwd) not in rep["path"]
    assert rep["flags"] == [1, 1] and rep["pyc"] and not rep["pyc"].startswith(root)
    want = (["--out", str(runner / "request-counts"), "--requested", str(ws / "code" / "config" / "national" /
                                                                          "requested.yml")]
            + (["--previous", str(prev)] if with_prev else ["--no-previous"]))
    assert rep["argv"] == want
    assert rep["accept"] == "true" and rep["key"] == "k" * 20
    assert rep["out"] is False and rep["summary"] is False                     # no file command reachable
    lines = r.stdout.splitlines()
    start = [i for i, ln in enumerate(lines) if ln.startswith("::stop-commands::")]
    assert len(start) == 1
    token = lines[start[0]][len("::stop-commands::"):]
    end = lines.index(f"::{token}::")
    assert start[0] < lines.index("::warning::injected") < end                 # printed while commands are stopped
    assert (runner / "request-counts" / "requests.json").is_file()
    assert not list((ws / "code").rglob("__pycache__"))                          # pycache_prefix, never beside


def test_the_count_step_always_passes_exactly_one_of_previous_or_no_previous():
    """us13-counts/zero-out-guard: every launch line ends in exactly one of the two, --previous only under the test
    that PREV is set and --no-previous only in its else branch, so no path runs the module with neither or both."""
    lines = [ln.strip() for ln in _steps(NAT, "counts")[COUNT_STEP]["run"].splitlines()]
    launches = [i for i, ln in enumerate(lines) if ln.startswith(LAUNCH)]
    assert len(launches) == 2
    tails = [lines[i][len(LAUNCH):] for i in launches]
    assert tails == [' --previous "$PREV"', " --no-previous"]
    for t in tails:
        assert (t.count("--previous") + t.count("--no-previous")) == 1
    a, b = launches
    assert lines[a - 2] == 'if [ -n "$PREV" ]; then' and lines[b - 2] == "else" and lines[b + 1] == "fi"


def test_the_count_step_passes_the_checkouts_requested_list_on_every_launch():
    """D-US13-2 (I-counts, architecture 13.14 row 8): every launch passes --requested once, as the checkout's
    "$ROOT/config/national/requested.yml" ($ROOT is this run's own checkout, checked to be github.sha), never a file
    from N, national-data or an artifact; the job downloads no artifact and the previous step reads only requests.json."""
    run = _steps(NAT, "counts")[COUNT_STEP]["run"]
    lines = [ln.strip() for ln in run.splitlines()]
    launches = [ln for ln in lines if "tools.national.request_counts import main" in ln]
    assert len(launches) == 2
    for ln in launches:
        assert ln.startswith(LAUNCH) and ln.count("--requested") == 1 and ln.count(REQUESTED_ARG) == 1, ln
    assert 'ROOT="$GITHUB_WORKSPACE/code"' in lines
    assert _steps(NAT, "counts")["Check out this run's commit"]["with"]["path"] == "code"
    prev = _steps(NAT, "counts")[PREV_STEP]["run"]
    assert "requested.yml" not in prev
    assert not [s_ for s_ in NAT["jobs"]["counts"]["steps"] if "download-artifact" in str(s_.get("uses", ""))]


@pytest.mark.xfail(not REAL_MODULE_HAS_REQUESTED, strict=True,
                   reason="waits on B-US13-5: tools/national/request_counts.py has no --requested yet")
@pytest.mark.parametrize("with_prev", [True, False], ids=["previous", "first-count"])
def test_the_count_step_gives_the_real_module_one_of_the_flags(tmp_path, with_prev):
    """The real request_counts.py under the step: the argument check passes for both branches (it then stops at the
    key, exit 2, or at the note window, exit 4, before any request), so neither branch is the exit-1 'neither' case."""
    ws, runner, cwd, prev = _counts_world(tmp_path)
    shutil.rmtree(ws / "code")
    (ws / "code" / "collector").mkdir(parents=True)
    for d in ("tools", "sender"):
        shutil.copytree(ROOT / d, ws / "code" / d, ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("__init__.py", "safe_json.py"):
        shutil.copy(ROOT / "collector" / f, ws / "code" / "collector" / f)
    (ws / "code" / "config" / "national").mkdir(parents=True)
    shutil.copy(ROOT / "config" / "national" / "requested.yml", ws / "code" / "config" / "national" / "requested.yml")
    r, outputs = _count_run(tmp_path, ws, runner, cwd, str(prev) if with_prev else "", key="")
    assert outputs in ({"outcome": "key"}, {"outcome": "window"}), (r.stdout, r.stderr)
    assert "bad arguments" not in r.stdout + r.stderr


def _stub_python(bindir, rc, write=True, extra=""):
    bindir.mkdir(exist_ok=True)
    find = 'out=""; while [ "$#" -gt 0 ]; do [ "$1" = --out ] && out=$2; shift; done'
    w = 'printf "{}\\n" > "$out/requests.json"'
    (bindir / "python").write_text(f"#!/bin/bash\necho 'new place-4752006 7'\n{find}\n{extra}\n{w if write else ''}\n"
                                   f"exit {rc}\n")
    (bindir / "python").chmod(0o755)


@pytest.mark.parametrize("rc,outcome,ok", [(0, "written", True), (4, "window", True), (3, "held", False),
                                           (2, "key", False), (5, "buttondown", False), (1, "error", False),
                                           (130, "error", False)])
def test_the_count_step_maps_the_exit_codes(tmp_path, rc, outcome, ok):
    """architecture 13.4 exit codes: 0 written (uploaded); 4 a notice, not a failure; 3, 2, 5 and anything else fail
    the job (report opens its issue) and nothing is uploaded; push then carries N's file forward."""
    ws, runner, cwd, prev = _counts_world(tmp_path)
    _stub_python(tmp_path / "bin", rc, write=(rc == 0))
    r, outputs = _count_run(tmp_path, ws, runner, cwd, str(prev), bindir=tmp_path / "bin")
    assert outputs == {"outcome": outcome} and (r.returncode == 0) is ok, (r.stdout, r.stderr)
    if rc == 4:
        assert "::notice::" in r.stdout and "::error::" not in r.stdout
    if rc == 3:
        assert "people unsubscribing themselves" in r.stdout and "list purge" in r.stdout


def test_exit_0_without_exactly_requests_json_is_an_error(tmp_path):
    ws, runner, cwd, prev = _counts_world(tmp_path)
    _stub_python(tmp_path / "bin", 0, write=False)
    r, outputs = _count_run(tmp_path, ws, runner, cwd, str(prev), bindir=tmp_path / "bin")
    assert r.returncode != 0 and outputs == {"outcome": "error"}
    ws, runner, cwd, prev = _counts_world(tmp_path / "b")
    _stub_python(tmp_path / "b" / "bin", 0, extra='touch "$out/other.json"')
    r, outputs = _count_run(tmp_path / "b", ws, runner, cwd, str(prev), bindir=tmp_path / "b" / "bin")
    assert r.returncode != 0 and outputs == {"outcome": "error"}, r.stdout


@pytest.mark.parametrize("prev", ["/etc/passwd", "{ws}/code/requests.json", "{runner}/other/requests.json",
                                  "{runner}/counts-previous.x/requests.json.py",
                                  "{runner}/counts-previous.abcdefghi/requests.json",
                                  "{runner}/counts-previous.abcdefghij/x/requests.json",
                                  "{runner}/counts-previous.abcdefghij/../requests.json",
                                  "{runner}/counts-previous.abcde-ghij/requests.json",
                                  "x{runner}/counts-previous.abcdefghij/requests.json"])
def test_the_count_step_refuses_a_previous_file_anywhere_else(tmp_path, prev):
    ws, runner, cwd, _p = _counts_world(tmp_path)
    _stub_python(tmp_path / "bin", 0)
    r, outputs = _count_run(tmp_path, ws, runner, cwd, prev.format(ws=ws, runner=runner), bindir=tmp_path / "bin")
    assert r.returncode != 0 and outputs == {"outcome": "error"} and "new place" not in r.stdout


def test_the_count_step_refuses_an_existing_counts_folder(tmp_path):
    ws, runner, cwd, prev = _counts_world(tmp_path)
    (runner / "request-counts").mkdir()
    _stub_python(tmp_path / "bin", 0)
    r, outputs = _count_run(tmp_path, ws, runner, cwd, str(prev), bindir=tmp_path / "bin")
    assert r.returncode != 0 and outputs == {"outcome": "error"} and "new place" not in r.stdout


# ---- the previous file: N's requests.json, read from git objects into a folder outside the checkout
def _prev_world(tmp_path, n_files):
    tmp_path.mkdir(parents=True, exist_ok=True)
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", str(origin))
    repo, n = _seed_repo(tmp_path, n_files)
    _git(repo, "push", "-q", f"file://{origin}", "HEAD:refs/heads/national-data")
    ws = tmp_path / "ws"
    code = ws / "code"
    _git(tmp_path, "init", "-q", str(code))
    (code / "README").write_text("code\n")
    _git(code, "add", "-A")
    _git(code, "commit", "-q", "-m", "code")
    runner = tmp_path / "runner"
    runner.mkdir()
    return ws, runner, n, _git(code, "rev-parse", "HEAD"), repo


def _prev_run(tmp_path, ws, runner, n, sha):
    out = tmp_path / "github-output"
    out.write_text("")
    env = {**os.environ, "GITHUB_WORKSPACE": str(ws), "RUNNER_TEMP": str(runner), "GITHUB_OUTPUT": str(out),
           "GITHUB_SERVER_URL": f"file://{tmp_path}", "GITHUB_REPOSITORY": "origin.git", "N": n, "SHA": sha}
    r = subprocess.run(["bash", "-c", _steps(NAT, "counts")[PREV_STEP]["run"]], cwd=ws, env=env, capture_output=True,
                       text=True, timeout=60)
    return r, dict(ln.split("=", 1) for ln in out.read_text().splitlines() if "=" in ln)


def test_the_previous_file_is_n_s_and_sits_outside_the_checkout(tmp_path):
    ws, runner, n, sha, _repo = _prev_world(tmp_path, {**SEED_FILES, "data/national/requests.json": REQUESTS})
    r, outputs = _prev_run(tmp_path, ws, runner, n, sha)
    assert r.returncode == 0, (r.stdout, r.stderr)
    f = Path(outputs["file"])
    assert f.read_text() == REQUESTS and f.parent.parent == runner and f.parent.name.startswith("counts-previous.")
    assert sorted(p.name for p in f.parent.iterdir()) == ["requests.json"]
    assert not str(f).startswith(str(ws))


def test_no_previous_file_on_n_is_the_first_count(tmp_path):
    ws, runner, n, sha, _repo = _prev_world(tmp_path, SEED_FILES)
    r, outputs = _prev_run(tmp_path, ws, runner, n, sha)
    assert r.returncode == 0 and outputs == {"file": ""} and "first count" in r.stdout, (r.stdout, r.stderr)


@pytest.mark.parametrize("bad", ["sha", "n", "n-not-on-origin"])
def test_the_previous_step_refuses_a_wrong_commit(tmp_path, bad):
    ws, runner, n, sha, _repo = _prev_world(tmp_path, SEED_FILES)
    if bad == "sha":
        sha = "0" * 40
    elif bad == "n":
        n = "not-a-sha"
    else:
        n = "1" * 40
    r, outputs = _prev_run(tmp_path, ws, runner, n, sha)
    assert r.returncode != 0 and outputs == {}


def test_the_previous_step_refuses_a_requests_json_that_is_not_a_regular_file(tmp_path):
    ws, runner, n, sha, repo = _prev_world(tmp_path, SEED_FILES)
    os.symlink("health.json", repo / "data" / "national" / "requests.json")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "link")
    _git(repo, "push", "-q", f"file://{tmp_path / 'origin.git'}", "HEAD:refs/heads/national-data")
    r, outputs = _prev_run(tmp_path, ws, runner, _git(repo, "rev-parse", "HEAD"), sha)
    assert r.returncode != 0 and outputs == {} and "not a regular file" in r.stdout


# ---- push: the stray file, the counts file or N's carried forward (architecture 13.7, 13.8)
def _push_counts_world(tmp_path, artifact, seed, counts=None):
    """_push_world with N built from `seed`, and this run's counts artifact in RUNNER_TEMP/request-counts."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", str(origin))
    repo, n = _seed_repo(tmp_path, seed)
    _git(repo, "push", "-q", f"file://{origin}", "HEAD:refs/heads/national-data")
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", "--branch", "national-data", f"file://{origin}", str(work))
    _git(work, "checkout", "-q", "--detach", n)
    runner = tmp_path / "runner"
    for base, files in (("national-data", artifact), ("request-counts", counts)):
        if files is None:
            continue
        (runner / base).mkdir(parents=True)
        for rel, text in files.items():
            (runner / base / rel).parent.mkdir(parents=True, exist_ok=True)
            (runner / base / rel).write_text(text)
    return work, origin, runner, n


def _push_through(tmp_path, work, runner, n, counts, outcome):
    """Validate, put the counts, commit: the push job's steps in order (the downloads are the folders above)."""
    r, _o = _push_run(tmp_path, work, runner, VALIDATE_STEP, {})
    assert r.returncode == 0, (r.stdout, r.stderr)
    r, _o = _push_run(tmp_path, work, runner, PUT_COUNTS_STEP, {"N": n, "COUNTS": counts, "OUTCOME": outcome})
    if r.returncode != 0:
        return r, None
    r2, outputs = _push_run(tmp_path, work, runner, COMMIT_STEP, {"N": n})
    assert r2.returncode == 0, (r2.stdout, r2.stderr)
    return r, outputs


FORGED = '{"counts":{"place-4752006":999999},"floor":5,"schema":"daylight-requests/1","taken":"2026-12-01"}\n'
NEW = '{"counts":{"place-4752006":9},"floor":5,"schema":"daylight-requests/1","taken":"2026-12-02"}\n'


@pytest.mark.parametrize("counts,outcome", [("skipped", ""), ("failure", "held"), ("failure", "key"),
                                            ("failure", "buttondown"), ("failure", "error"), ("success", "window"),
                                            ("cancelled", ""), ("", "")],
                         ids=["skipped", "held", "key", "buttondown", "error", "window", "cancelled", "no-result"])
def test_push_carries_n_s_requests_json_forward_and_drops_a_forged_one(tmp_path, counts, outcome):
    """us13-counts/push-stray-file and 13.8: the collect artifact's requests.json (forged) is deleted first; with no
    counts written this run, N's file is carried forward unchanged, so counts are never zeroed or replaced."""
    seed = {**SEED_FILES, "data/national/requests.json": REQUESTS}
    work, _o, runner, n = _push_counts_world(tmp_path, {**GOOD_ARTIFACT, "requests.json": FORGED}, seed)
    r, outputs = _push_through(tmp_path, work, runner, n, counts, outcome)
    assert r.returncode == 0 and "carried forward" in r.stdout, (r.stdout, r.stderr)
    sha = outputs["sha"]
    assert _git(work, "show", f"{sha}:data/national/requests.json") + "\n" == REQUESTS
    assert "requests.json" not in _git(work, "diff-tree", "-r", "--no-commit-id", "--name-only", n, sha)


def _run_collect_checkout(tmp_path, origin, n):
    """The collect job's N-checkout step against a file:// origin (pip stubbed): returns the run and national/."""
    ws = tmp_path / "ws"
    (ws / "code").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "python").write_text("#!/bin/sh\nexit 0\n")
    (bindir / "python").chmod(0o755)
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "GITHUB_WORKSPACE": str(ws),
           "GITHUB_SERVER_URL": f"file://{origin.parent}", "GITHUB_REPOSITORY": origin.name, "N": n}
    r = subprocess.run(["bash", "-c", _steps(NAT, "collect")[FETCH_STEP]["run"]], cwd=ws / "code", env=env,
                       capture_output=True, text=True)
    return r, ws / "national"


def test_collect_drops_n_s_requests_json_so_push_sees_no_stray_file(tmp_path):
    """us13-counts/push-stray-file: once N holds requests.json, collect's checkout of N deletes it after the N check,
    so the collect artifact (national/data/national) never carries it and push's backstop stays silent: no error or
    warning on a routine run, and N's file is carried forward."""
    seed = {**SEED_FILES, "data/national/requests.json": REQUESTS}
    work, origin, runner, n = _push_counts_world(tmp_path, {}, seed)
    _git(origin, "config", "uploadpack.allowAnySHA1InWant", "true")
    r, national = _run_collect_checkout(tmp_path, origin, n)
    assert r.returncode == 0 and f"national/ is national-data {n}." in r.stdout, (r.stdout, r.stderr)
    data = national / "data" / "national"
    assert _git(national, "rev-parse", "HEAD") == n
    assert not os.path.lexists(data / "requests.json") and (data / "health.json").is_file()
    shutil.rmtree(runner / "national-data")
    shutil.copytree(data, runner / "national-data", symlinks=True)            # what the upload step sends
    (runner / "national-data" / "health.json").write_text(GOOD_ARTIFACT["health.json"])   # the collector's write
    r, _o = _push_run(tmp_path, work, runner, VALIDATE_STEP, {})
    assert r.returncode == 0 and "::warning::" not in r.stdout and "::error::" not in r.stdout, r.stdout
    assert "requests.json" not in r.stdout
    r, outputs = _push_through(tmp_path, work, runner, n, "skipped", "")
    assert "carried forward" in r.stdout and "::warning::" not in r.stdout, (r.stdout, r.stderr)
    assert _git(work, "show", f"{outputs['sha']}:data/national/requests.json") + "\n" == REQUESTS


def test_the_push_backstop_calls_a_stray_requests_json_unexpected(tmp_path):
    work, _o, runner, n = _push_counts_world(tmp_path, {**GOOD_ARTIFACT, "requests.json": FORGED}, SEED_FILES)
    r, _x = _push_run(tmp_path, work, runner, VALIDATE_STEP, {})
    assert r.returncode == 0 and "::error::unexpected: the collect artifact held a requests.json" in r.stdout
    assert not os.path.lexists(runner / "national-data" / "requests.json")


def test_push_writes_this_run_s_counts_and_never_the_forged_file(tmp_path):
    seed = {**SEED_FILES, "data/national/requests.json": REQUESTS}
    work, _o, runner, n = _push_counts_world(tmp_path, {**GOOD_ARTIFACT, "requests.json": FORGED}, seed,
                                             counts={"requests.json": NEW})
    r, outputs = _push_through(tmp_path, work, runner, n, "success", "written")
    assert r.returncode == 0 and "this run's counts" in r.stdout, (r.stdout, r.stderr)
    assert _git(work, "show", f"{outputs['sha']}:data/national/requests.json") + "\n" == NEW


def test_a_forged_requests_json_folder_or_link_in_the_collect_artifact_is_deleted(tmp_path):
    work, _o, runner, n = _push_counts_world(tmp_path, GOOD_ARTIFACT, SEED_FILES)
    (runner / "national-data" / "requests.json").mkdir()
    (runner / "national-data" / "requests.json" / "x.json").write_text("{}")
    r, outputs = _push_through(tmp_path, work, runner, n, "skipped", "")
    assert r.returncode == 0 and "none written" in r.stdout, (r.stdout, r.stderr)
    assert "requests.json" not in _git(work, "ls-tree", "-r", "--name-only", outputs["sha"])
    work, _o, runner, n = _push_counts_world(tmp_path / "b", GOOD_ARTIFACT, SEED_FILES)
    os.symlink("/etc/passwd", runner / "national-data" / "requests.json")
    r, _x = _push_run(tmp_path / "b", work, runner, VALIDATE_STEP, {})
    assert r.returncode == 0 and not os.path.lexists(runner / "national-data" / "requests.json"), r.stdout


def test_no_requests_json_on_n_and_none_counted_writes_none(tmp_path):
    work, _o, runner, n = _push_counts_world(tmp_path, {**GOOD_ARTIFACT, "requests.json": FORGED}, SEED_FILES)
    r, outputs = _push_through(tmp_path, work, runner, n, "failure", "held")
    assert r.returncode == 0 and "none written" in r.stdout
    assert "requests.json" not in _git(work, "ls-tree", "-r", "--name-only", outputs["sha"])


@pytest.mark.parametrize("counts", [{"requests.json": NEW, "other.json": "{}"}, {"other.json": NEW},
                                    {"requests.json": "x" * (256 * 1024 + 1)}],
                         ids=["two-files", "wrong-name", "over-256-kb"])
def test_push_refuses_a_counts_artifact_that_is_not_one_small_requests_json(tmp_path, counts):
    work, _o, runner, n = _push_counts_world(tmp_path, GOOD_ARTIFACT, SEED_FILES, counts=counts)
    r, outputs = _push_through(tmp_path, work, runner, n, "success", "written")
    assert r.returncode != 0 and outputs is None and "::error::" in r.stdout


def test_push_accepts_exactly_256_kb(tmp_path):
    work, _o, runner, n = _push_counts_world(tmp_path, GOOD_ARTIFACT, SEED_FILES,
                                             counts={"requests.json": "x" * (256 * 1024)})
    r, _outputs = _push_through(tmp_path, work, runner, n, "success", "written")
    assert r.returncode == 0, r.stdout


def test_push_refuses_a_counts_link(tmp_path):
    work, _o, runner, n = _push_counts_world(tmp_path, GOOD_ARTIFACT, SEED_FILES, counts={})
    os.symlink("/etc/passwd", runner / "request-counts" / "requests.json")
    r, outputs = _push_through(tmp_path, work, runner, n, "success", "written")
    assert r.returncode != 0 and outputs is None


def test_the_push_steps_order_and_the_counts_download():
    steps = _steps(NAT, "push")
    names = list(steps)
    assert names.index("Download the national data") < names.index(VALIDATE_STEP) < names.index(
        DOWNLOAD_COUNTS_STEP) < names.index(PUT_COUNTS_STEP) < names.index(COMMIT_STEP)
    val = steps[VALIDATE_STEP]["run"]
    assert val.index('rm -rf -- "$dir/requests.json"') < val.index("bad=0")       # deleted before anything else
    dl = steps[DOWNLOAD_COUNTS_STEP]
    assert dl["if"] == "needs.counts.result == 'success' && needs.counts.outputs.outcome == 'written'"
    assert dl["with"] == {"name": "request-counts", "path": "${{ runner.temp }}/request-counts"}
    assert steps[PUT_COUNTS_STEP]["env"] == {"N": "${{ needs.gate.outputs.sha }}", "COUNTS": "${{ needs.counts.result }}",
                                             "OUTCOME": "${{ needs.counts.outputs.outcome }}"}


PUSH_ROUTES = {
    "counts-success": ({"needs.collect.result": "success"}, True),
    "counts-skipped": ({"needs.collect.result": "success"}, True),
    "counts-failed": ({"needs.collect.result": "success"}, True),
    "collect-skipped": ({"needs.collect.result": "skipped"}, False),
    "collect-failed": ({"needs.collect.result": "failure"}, False),
    "gate-not-ready": ({"needs.collect.result": "success", "needs.gate.outputs.ready": "no"}, False),
    "other-ref": ({"needs.collect.result": "success", "github.ref": "refs/heads/x"}, False),
}


@pytest.mark.parametrize("route", sorted(PUSH_ROUTES))
def test_the_push_if_runs_whatever_counts_did(route):
    """architecture 13.7: push needs a ready gate, main and a successful collect; counts' result never enters it (the
    `!cancelled()` prefix is GitHub's: a cancelled run pushes nothing)."""
    cond = " ".join(NAT["jobs"]["push"]["if"].split())
    assert cond.startswith("!cancelled() && ") and "counts" not in cond
    over, runs = PUSH_ROUTES[route]
    ctx = {"needs.gate.outputs.ready": "yes", "github.ref": "refs/heads/main", **over}
    assert _expr(cond[len("!cancelled() && "):], ctx) is runs


# ---- report: the hold wording (us13-counts/hold-wording) and the counts outcomes
_ISSUE_GH = '''#!/bin/bash
if [ "$1 $2" = "issue list" ]; then exit 0; fi
if [ "$1 $2" = "issue create" ]; then
  while [ "$#" -gt 0 ]; do [ "$1" = --body-file ] && cp "$2" "$ISSUE_BODY"; shift; done; exit 0
fi
exit 9
'''


def _report(tmp_path, counts, outcome):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    (bindir / "gh").write_text(_ISSUE_GH)
    (bindir / "gh").chmod(0o755)
    runner = tmp_path / "runner"
    runner.mkdir(exist_ok=True)
    step = NAT["jobs"]["report"]["steps"][0]
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "RUNNER_TEMP": str(runner),
           "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": REPO, "GITHUB_RUN_ID": "1",
           "ISSUE_BODY": str(tmp_path / "body"), "NATIONAL_TITLE": step["env"]["NATIONAL_TITLE"],
           "GATE": "success", "COLLECT": "success", "PUSH": "success", "FLAGGED": "no", "COUNTS": counts,
           "OUTCOME": outcome}
    r = subprocess.run(["bash", "-c", step["run"]], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, (r.stdout, r.stderr)
    return (tmp_path / "body").read_text()


def test_the_report_step_reads_the_counts_result_and_outcome_through_env():
    step = NAT["jobs"]["report"]["steps"][0]
    assert step["env"]["COUNTS"] == "${{ needs.counts.result }}"
    assert step["env"]["OUTCOME"] == "${{ needs.counts.outputs.outcome }}"


def test_a_held_count_says_purges_and_self_unsubscribes_and_gives_the_dispatch(tmp_path):
    body = _report(tmp_path, "failure", "held")
    flat = " ".join(body.split())
    assert "counts: failure; request counts: held." in flat
    assert "Request counts held (exit 3)" in flat
    assert "a list purge or people unsubscribing themselves can cause a drop" in flat
    assert ("open https://github.com/gn0sh/clarksville-records/actions/workflows/national-update.yml, click Run "
            "workflow, tick counts_accept_drop, click Run workflow") in flat
    assert ("gh workflow run national-update.yml --repo gn0sh/clarksville-records --ref main -f "
            "counts_accept_drop=true") in flat
    assert "never zeroed" in flat


@pytest.mark.parametrize("outcome,says", [("key", "Request counts failed (exit 2)"),
                                          ("buttondown", "Request counts failed (exit 5)"),
                                          ("error", "Request counts failed: see the run's log."),
                                          ("::error::x", "request counts: unknown."), ("", "request counts: unknown.")])
def test_the_report_names_each_counts_outcome_in_fixed_words(tmp_path, outcome, says):
    body = _report(tmp_path, "failure", outcome)
    assert says in " ".join(body.split()) and "::error::x" not in body


def test_the_report_says_nothing_of_counts_when_counts_did_not_fail(tmp_path):
    for i, (counts, outcome) in enumerate((("success", "written"), ("success", "window"), ("skipped", ""))):
        sub = tmp_path / str(i)
        sub.mkdir()
        assert "request counts" not in _report(sub, counts, outcome).lower()
