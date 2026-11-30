"""scripts/national-data-setup.{sh,ps1}: branch national-data at the pinned seed and its ruleset R-N (ADR 0013
decision 6; docs/tasks/daylight-national.md D1 and D-ISO nit e; docs/ops/u3-positive-control.md "national-data";
runbook docs/ops/digest-switch-on.md).

The .sh runs here against a stub gh (no GitHub call is ever made: the stub is first on PATH and the GitHub tokens are
removed from the environment) and a local bare repository as origin (git is real: the seed is built, fetched and
pushed). With PWSH set, every test that runs a script also runs its .ps1 twin against the same stub
(tests/pwsh_twin.py); the .ps1 is also pinned to the same pins, lines and filters by text."""
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import pwsh_twin

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
SH, PS1 = SCRIPTS / "national-data-setup.sh", SCRIPTS / "national-data-setup.ps1"
RS_FILE = SCRIPTS / "national-data-ruleset.json"
RS = json.loads(RS_FILE.read_text(encoding="utf-8"))
REPO = "gn0sh/clarksville-records"
WF = ROOT / ".github" / "workflows" / "national-update.yml"
REAL_NAT = WF.read_text(encoding="utf-8")
PIN = re.search(r'(?m)^\s*NATIONAL_DATA_SEED_DIGEST:\s*"([0-9a-f]{64})"', REAL_NAT).group(1)
CLOUD = ("CLAUDE_CODE_REMOTE", "GITHUB_ACTIONS", "CI")
SEED_FILES = {"data/national/health.json": "{}\n", "data/national/proposals.json": "[]\n"}
PS_FLAGS = {"--check": "-Check", "--seed": "-Seed"}


def _pins(text, ps):
    """SEED_DIGEST, SEED_TREE, SEED_COMMIT, SEED_WHO, SEED_EMAIL, SEED_DATE, SEED_MSG as one twin writes them."""
    out = {}
    for k in ("SEED_DIGEST", "SEED_TREE", "SEED_COMMIT", "SEED_WHO", "SEED_EMAIL", "SEED_DATE", "SEED_MSG"):
        pat = (r"(?m)^\$%s = '([^']*)'" if ps else r"(?m)^%s=(?:'([^']*)'|(\S+))") % k
        m = re.search(pat, text)
        assert m, (k, ps)
        out[k] = m.group(1) if m.group(1) is not None else m.group(2)
    return out


SH_PINS = _pins(SH.read_text(encoding="utf-8"), False)
PS_PINS = _pins(PS1.read_text(encoding="utf-8"), True)
SEED_COMMIT = SH_PINS["SEED_COMMIT"]

pytestmark = pytest.mark.skipif(shutil.which("jq") is None, reason="jq is needed by the script and the stub")
TWIN = {"now": "sh"}
_NOT_A_SCRIPT_RUN = {"test_the_seed_rebuilt_by_plain_git_is_the_pinned_one"}


def pytest_generate_tests(metafunc):
    """Each test that runs a script (it takes tmp_path) runs once per twin: "sh", and "ps1" when PWSH is set."""
    if "tmp_path" in metafunc.fixturenames and metafunc.function.__name__ not in _NOT_A_SCRIPT_RUN:
        metafunc.parametrize("twin", pwsh_twin.TWINS, indirect=True)


@pytest.fixture(autouse=True)
def twin(request):
    TWIN["now"] = getattr(request, "param", "sh")
    yield TWIN["now"]
    TWIN["now"] = "sh"


# ---------------------------------------------------------------------------------------------- the stub gh
_GH = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
a = sys.argv[1:]
statef = os.environ["GH_STATE"]
st = json.load(open(statef))
def save():
    json.dump(st, open(statef, "w"))
def log(entry):
    with open(os.environ["GH_CALLS"], "a") as f:
        f.write(json.dumps(entry) + "\n")
def out(data):
    save()
    if "--jq" in a:
        r = subprocess.run(["jq", "-r", a[a.index("--jq") + 1]], input=json.dumps(data), capture_output=True, text=True)
        sys.stdout.write(r.stdout); sys.stderr.write(r.stderr); sys.exit(r.returncode)
    print(json.dumps(data)); sys.exit(0)
R = "repos/gn0sh/clarksville-records"
if a[:2] == ["auth", "status"]:
    sys.exit(0)
SIGNER = "https://github.com/gn0sh/clarksville-records/.github/workflows/national-update.yml@refs/heads/main"
if a[:2] == ["attestation", "verify"]:
    # the gate's flags, exactly (national-update.yml): anything else is a different check
    want = ["--repo", "gn0sh/clarksville-records", "--cert-identity", SIGNER, "--source-ref", "refs/heads/main",
            "--predicate-type", "https://slsa.dev/provenance/v1", "--deny-self-hosted-runners", "--limit", "1000",
            "--format", "json", "--jq"]
    rest = a[3:]
    assert rest[:-1] == want, rest
    import hashlib
    digest = hashlib.sha256(open(a[2], "rb").read()).hexdigest()
    log({"method": "VERIFY", "path": "attestation", "argv": a, "digest": digest})
    found = st.get("attest", {}).get(digest)
    if not found:
        save(); sys.stderr.write("stub: no attestations found\n"); sys.exit(1)
    certs = [{"verificationResult": {"signature": {"certificate": {
        "buildSignerURI": e.get("signer", SIGNER) if isinstance(e, dict) else SIGNER,
        "sourceRepositoryRef": e.get("ref", "refs/heads/main") if isinstance(e, dict) else "refs/heads/main",
        "sourceRepositoryDigest": e["sha"] if isinstance(e, dict) else e}}}} for e in found]
    out(certs)
assert a[0] == "api", a
args = [x for x in a[1:] if x not in ("--paginate", "--silent")]
method = "GET"
if args[0] == "-X":
    method, args = args[1], args[2:]
path = args[0]
key = method + " " + path
n = st.setdefault("seen", {}).get(key, 0) + 1
st["seen"][key] = n
log({"method": method, "path": path, "argv": a})
f = st.get("fail", {}).get(key)
if f == "all" or (isinstance(f, list) and n in f):
    save(); sys.stderr.write("gh: Resource not accessible by integration (HTTP 403)\n"); sys.exit(1)
if path == "user":
    out({"login": st.get("login", "gn0sh"), "id": 1})
def view(rs):
    v = {**rs, "source_type": "Repository", "source": "gn0sh/clarksville-records", "node_id": "RRS_x",
         "_links": {"self": {"href": "https://api.github.com/x"}}, "current_user_can_bypass": "never"}
    if st.get("hide_bypass"):               # GitHub's answer to a caller without admin rights: no bypass list
        v.pop("bypass_actors", None)
    return v
def branch_exists():
    r = subprocess.run(["git", "--git-dir", os.environ["ND_ORIGIN"], "rev-parse", "--verify", "-q",
                        "refs/heads/national-data"], capture_output=True)
    return r.returncode == 0
if path == R + "/rulesets?per_page=100":
    shown = st["rulesets"]
    if st.get("lag_list", 0) > 0 and st.get("posted"):      # a lagging list: the new ruleset not shown yet
        st["lag_list"] -= 1
        shown = [x for x in shown if x["id"] not in st["posted"]]
    out([{"id": x["id"], "name": x["name"], "target": x["target"], "enforcement": x["enforcement"]} for x in shown])
if path == R + "/rulesets":
    assert method == "POST", a
    body = json.load(open(args[args.index("--input") + 1]))
    log({"post_body": body, "branch_existed": branch_exists()})
    st["next_id"] = st.get("next_id", 100) + 1
    st["rulesets"].append({"id": st["next_id"], **body})
    st.setdefault("posted", []).append(st["next_id"])
    out(view(st["rulesets"][-1]))
if path.startswith(R + "/rulesets/"):
    rid = int(path.rsplit("/", 1)[1])
    rs = [x for x in st["rulesets"] if x["id"] == rid]
    assert len(rs) == 1, (rid, st["rulesets"])
    if method == "PUT":
        body = json.load(open(args[args.index("--input") + 1]))
        log({"put_body": body, "id": rid})
        rs[0].clear(); rs[0].update({"id": rid, **body})
        save(); sys.exit(0)
    out(view(rs[0]))
if path == R + "/rules/branches/national-data":
    rules = [dict(r, ruleset_id=x["id"], ruleset_source="gn0sh/clarksville-records", ruleset_source_type="Repository")
             for x in st["rulesets"] if x["target"] == "branch" and x["enforcement"] == "active"
             and ({"refs/heads/national-data", "~ALL"} & set(x["conditions"]["ref_name"]["include"])) for r in x["rules"]]
    out(rules + st.get("extra_rules", []))
sys.stderr.write("stub: unexpected call %r\n" % a); sys.exit(9)
'''
# git, but `git remote get-url`: the clone's origin is a local bare repository, so it answers ND_ORIGIN_URL (with
# --push: ND_ORIGIN_PUSH_URL if set), one URL per line ("-": no remote origin, exit 2), as git with insteadOf expanded
_GIT = """#!/bin/sh
if [ "$1" = remote ] && [ "$2" = get-url ]; then
  u=$ND_ORIGIN_URL
  case " $* " in *" --push "*) u=${ND_ORIGIN_PUSH_URL:-$ND_ORIGIN_URL} ;; esac
  [ "$u" != - ] || { echo "error: No such remote 'origin'" >&2; exit 2; }
  printf '%%s\\n' "$u"
  exit 0
fi
exec %s "$@"
""" % shutil.which("git")
GH_URL = "https://github.com/gn0sh/clarksville-records.git"
_SLEEP = """#!/bin/sh
[ -z "${GH_CALLS:-}" ] || printf '{"method": "SLEEP", "path": "sleep", "argv": ["%s"]}\\n' "$1" >> "$GH_CALLS"
exit 0
"""


def _git(cwd, *args, env=None, check=True):
    base = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    base.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
    base.update(env or {})
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=base)
    if check:
        assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


ID = ["-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "commit.gpgSign=false"]


class Fx:
    """origin (bare) whose main holds <wf> as .github/workflows/national-update.yml, a clone of it to run in, the stub
    gh and sleep first on PATH, and the stub's state."""

    def __init__(self, tmp_path, wf=REAL_NAT, main_rs=RS_FILE.read_bytes(), local_rs=None, **state):
        """main_rs: main's scripts/national-data-ruleset.json (None: main has none); local_rs: the file beside the
        scripts this run uses (None: the real scripts/ and its file; else copies of the scripts beside these bytes)."""
        self.tmp = tmp_path
        self.origin = tmp_path / "origin.git"
        _git(tmp_path, "init", "-q", "--bare", str(self.origin))
        src = self.src = tmp_path / "src"
        _git(tmp_path, "init", "-q", "-b", "main", str(src))
        (src / ".github" / "workflows").mkdir(parents=True)
        (src / ".github" / "workflows" / "national-update.yml").write_text(wf, encoding="utf-8")
        if main_rs is not None:
            (src / "scripts").mkdir()
            (src / "scripts" / RS_FILE.name).write_bytes(main_rs)
        _git(src, "add", "-A")
        _git(src, *ID, "commit", "-q", "-m", "main")
        _git(src, "push", "-q", str(self.origin), "main:refs/heads/main")
        self.main = _git(src, "rev-parse", "HEAD")
        self.sh, self.ps1 = SH, PS1
        if local_rs is not None:
            copy = tmp_path / "scripts-copy"
            copy.mkdir()
            for f in (SH, PS1):
                shutil.copy(f, copy / f.name)
            (copy / RS_FILE.name).write_bytes(local_rs)
            self.sh, self.ps1 = copy / SH.name, copy / PS1.name
        self.work = tmp_path / "work"
        _git(tmp_path, "clone", "-q", str(self.origin), str(self.work))
        self.bindir = tmp_path / "bin"
        self.bindir.mkdir()
        for name, text in (("gh", _GH), ("sleep", _SLEEP), ("git", _GIT)):
            (self.bindir / name).write_text(text)
            (self.bindir / name).chmod(0o755)
        self.state = tmp_path / "state.json"
        self.calls_file = tmp_path / "calls"
        self.set_state(**{"rulesets": [], **state})
        self.calls_file.write_text("")
        self.home = tmp_path / "home"
        self.home.mkdir()

    def set_state(self, **st):
        self.state.write_text(json.dumps(st))

    def st(self):
        return json.loads(self.state.read_text())

    def env(self, **over):
        env = {k: v for k, v in os.environ.items()
               if k not in CLOUD + ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN") and not k.startswith("GIT_")}
        env.update({"PATH": f"{self.bindir}:{os.environ['PATH']}", "GH_CALLS": str(self.calls_file),
                    "GH_STATE": str(self.state), "HOME": str(self.home), "ND_ORIGIN": str(self.origin),
                    "ND_ORIGIN_URL": GH_URL})
        env.update(over)
        if TWIN["now"] == "ps1":
            pwsh_twin.install(self.home, self.bindir)
            env = pwsh_twin.env(env)
        return env

    def run(self, *args, **env_over):
        if TWIN["now"] == "sh":
            cmd = ["bash", str(self.sh), *args]
        else:
            cmd = pwsh_twin.argv(self.ps1, pwsh_twin.flags(list(args), PS_FLAGS))
        r = subprocess.run(cmd, cwd=self.work, capture_output=True, text=True, env=self.env(**env_over), timeout=300)
        if TWIN["now"] == "ps1":
            out = r.stdout.replace("scripts\\", "scripts/")
            for sh_flag, ps_flag in PS_FLAGS.items():
                out = re.sub(r"(?<![\w-])%s\b" % re.escape(ps_flag), sh_flag, out)
            r.stdout = out if out.strip() else r.stderr
        return r

    def calls(self):
        return [json.loads(x) for x in self.calls_file.read_text().splitlines() if x.strip()]

    def writes(self):
        return [c for c in self.calls() if "post_body" in c or "put_body" in c]

    def head(self):
        r = _git(self.origin, "rev-parse", "--verify", "-q", "refs/heads/national-data", check=False)
        return r or None

    def side_commit(self):
        """A commit pushed to origin's main as a side branch merged in: on main's history, not its first-parent line."""
        _git(self.src, "checkout", "-q", "-b", "side", "HEAD")
        (self.src / "side.txt").write_text("side\n")
        _git(self.src, "add", "-A")
        _git(self.src, *ID, "commit", "-q", "-m", "side")
        side = _git(self.src, "rev-parse", "HEAD")
        _git(self.src, "checkout", "-q", "main")
        _git(self.src, *ID, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        _git(self.src, "push", "-q", str(self.origin), "main:refs/heads/main")
        self.main = _git(self.src, "rev-parse", "HEAD")
        return side

    def listing_digest(self, rev):
        listing = subprocess.run(["git", "ls-tree", "-r", "-z", rev, "--", "data"], cwd=self.origin,
                                 capture_output=True, check=True).stdout
        return hashlib.sha256(listing).hexdigest()

    def push_orphan(self, files, parent=None):
        """A commit holding <files> (on <parent> if given) pushed to origin's national-data, forced (the test only)."""
        repo = self.tmp / ("orph" + str(len(list(self.tmp.glob("orph*")))))
        _git(self.tmp, "init", "-q", str(repo))
        if parent:
            _git(repo, "fetch", "-q", str(self.origin), "refs/heads/national-data")
            _git(repo, "checkout", "-q", "FETCH_HEAD")
        for rel, text in files.items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(text)
        _git(repo, "add", "-A")
        _git(repo, *ID, "commit", "-q", "-m", "x")
        _git(repo, "push", "-q", "-f", str(self.origin), "HEAD:refs/heads/national-data")
        return _git(repo, "rev-parse", "HEAD")


def _rs(id_=7, **over):
    return {"id": id_, **json.loads(json.dumps(RS)), **over}


def _last(r):
    return r.stdout.strip().splitlines()[-1]


# ---------------------------------------------------------------------------------------------- the seed
def test_the_seed_rebuilt_by_plain_git_is_the_pinned_one(tmp_path):
    """The seed is the commit plain `git add` + `git commit` makes of the two files with the pinned author, committer,
    date and message (nothing in the scripts' plumbing shapes it), and its listing digest is the gate's pin."""
    repo = tmp_path / "plain"
    _git(tmp_path, "init", "-q", str(repo))
    for rel, text in SEED_FILES.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(text.encode())
    _git(repo, "add", "-A")
    who = {"GIT_AUTHOR_NAME": SH_PINS["SEED_WHO"], "GIT_AUTHOR_EMAIL": SH_PINS["SEED_EMAIL"],
           "GIT_AUTHOR_DATE": SH_PINS["SEED_DATE"], "GIT_COMMITTER_NAME": SH_PINS["SEED_WHO"],
           "GIT_COMMITTER_EMAIL": SH_PINS["SEED_EMAIL"], "GIT_COMMITTER_DATE": SH_PINS["SEED_DATE"]}
    _git(repo, "-c", "commit.gpgSign=false", "commit", "-q", "-m", SH_PINS["SEED_MSG"], env=who)
    assert _git(repo, "rev-parse", "HEAD") == SEED_COMMIT
    assert _git(repo, "rev-parse", "HEAD^{tree}") == SH_PINS["SEED_TREE"]
    assert _git(repo, "rev-list", "--count", "HEAD") == "1"
    listing = subprocess.run(["git", "ls-tree", "-r", "-z", "HEAD", "--", "data"], cwd=repo, capture_output=True,
                             check=True).stdout
    assert hashlib.sha256(listing).hexdigest() == PIN == SH_PINS["SEED_DIGEST"]
    # the .ps1 rebuilds the same bytes from ls-tree's lines, each followed by a NUL
    lines = _git(repo, "ls-tree", "-r", "HEAD", "--", "data").splitlines()
    assert b"".join(x.encode("ascii") + b"\0" for x in lines) == listing
    # both twins hold the same pins, and the digest is the workflow's
    assert SH_PINS == PS_PINS
    assert PS_PINS["SEED_DIGEST"] == PIN


def test_seed_mode_builds_the_pinned_seed_and_reads_mains_pin(tmp_path):
    fx = Fx(tmp_path)
    r = fx.run("--seed")
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"Seed: commit {SEED_COMMIT}, tree {SH_PINS['SEED_TREE']}, listing sha256 {PIN}" in r.stdout
    assert f"pins NATIONAL_DATA_SEED_DIGEST {PIN}." in r.stdout
    assert _last(r).startswith(f"OK: the seed is commit {SEED_COMMIT}")
    assert fx.calls() == [] and fx.head() is None


def test_seed_mode_runs_in_a_cloud_session_and_the_others_refuse(tmp_path):
    fx = Fx(tmp_path)
    for v in CLOUD:
        r = fx.run("--seed", **{v: "true"})
        assert r.returncode == 0 and _last(r).startswith("OK: the seed"), r.stdout
        for args in ((), ("--check",)):
            r = fx.run(*args, **{v: "true"})
            assert r.returncode == 1 and r.stdout.startswith(f"REFUSED: {v} is set"), r.stdout
    assert fx.calls() == [] and fx.head() is None


def test_a_signing_git_config_does_not_change_the_seed(tmp_path):
    """Brian's git may sign every commit or use another encoding: the seed is built unsigned in UTF-8 anyway (a
    signature would change the commit, and the signing key is not there in this test, so a signing run fails)."""
    fx = Fx(tmp_path)
    (fx.home / ".gitconfig").write_text("[commit]\n\tgpgSign = true\n[gpg]\n\tformat = ssh\n[user]\n"
                                        "\tsigningkey = /nonexistent/key\n\tname = Someone\n\temail = s@x.invalid\n"
                                        "[i18n]\n\tcommitEncoding = ISO-8859-1\n")
    r = fx.run("--seed")
    assert r.returncode == 0 and _last(r).startswith("OK: the seed"), r.stdout + r.stderr


@pytest.mark.parametrize("wf, why", [
    (REAL_NAT.replace(PIN, "b" * 64), f"main's national-update.yml pins {'b' * 64}, not this seed's {PIN}"),
    (REAL_NAT.replace(f'NATIONAL_DATA_SEED_DIGEST: "{PIN}"', 'NATIONAL_DATA_SEED_DIGEST: ""'),
     "pins no single 64-hex NATIONAL_DATA_SEED_DIGEST"),
    (REAL_NAT.replace(f'          NATIONAL_DATA_SEED_DIGEST: "{PIN}"\n',
                      f'          NATIONAL_DATA_SEED_DIGEST: "{PIN}"\n          NATIONAL_DATA_SEED_DIGEST: "{PIN}"\n'),
     "pins no single 64-hex NATIONAL_DATA_SEED_DIGEST"),
], ids=["other-digest", "empty", "two-lines"])
def test_mains_pin_must_be_this_seeds_digest(tmp_path, wf, why):
    assert wf != REAL_NAT
    fx = Fx(tmp_path, wf=wf)
    for args in (("--seed",), ("--check",), ()):
        r = fx.run(*args)
        assert r.returncode == 1 and why in r.stdout and "REFUSED" in _last(r), r.stdout
        assert _last(r).endswith("Nothing was changed on GitHub.")
    assert fx.calls() == [] and fx.head() is None


def test_the_real_workflow_has_one_anchored_pin_line():
    """The bash lines that read "${NATIONAL_DATA_SEED_DIGEST:-}" and the refusal text never count as pins."""
    assert len(re.findall(r"(?m)^\s*NATIONAL_DATA_SEED_DIGEST:", REAL_NAT)) == 1
    assert REAL_NAT.count("NATIONAL_DATA_SEED_DIGEST") > 1


# ---------------------------------------------------------------------------------------------- setup
def test_setup_creates_the_ruleset_first_then_pushes_the_seed(tmp_path):
    fx = Fx(tmp_path)
    r = fx.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert fx.head() == SEED_COMMIT
    posts = [c for c in fx.calls() if "post_body" in c]
    assert len(posts) == 1 and posts[0]["post_body"] == RS
    assert posts[0]["branch_existed"] is False       # the ruleset exists before the branch (no unprotected window)
    assert not [c for c in fx.calls() if "put_body" in c]
    st = fx.st()
    assert [x["id"] for x in st["rulesets"]] == [101]
    out = r.stdout
    assert "national-data before: none" in out and f"Rulesets named '{RS['name']}' before: none" in out
    assert "R-N: no ruleset yet, creating it from scripts/national-data-ruleset.json." in out
    assert f"national-data: none yet, pushing the seed {SEED_COMMIT} as a new branch (never forced)." in out
    assert "R-N: ruleset 101 matches scripts/national-data-ruleset.json (no deletion, no force push, no bypass)." in out
    assert "Rules on national-data: deletion,non_fast_forward" in out
    assert _last(r) == (f"OK: national-data is ready for the national update: {SEED_COMMIT}, the pinned seed (no "
                        f"parents; listing sha256 {PIN}); ruleset 101 blocks its deletion and force pushes with no "
                        "bypass, and its rules are exactly deletion,non_fast_forward.")
    # the pushed head is what the gate accepts: no parents, listing digest the pin, only data/ at the top
    assert _git(fx.origin, "cat-file", "-p", SEED_COMMIT).count("\nparent ") == 0
    listing = subprocess.run(["git", "ls-tree", "-r", "-z", SEED_COMMIT, "--", "data"], cwd=fx.origin,
                             capture_output=True, check=True).stdout
    assert hashlib.sha256(listing).hexdigest() == PIN
    assert _git(fx.origin, "ls-tree", "--name-only", SEED_COMMIT) == "data"


def test_a_rerun_and_check_change_nothing(tmp_path):
    fx = Fx(tmp_path)
    assert fx.run().returncode == 0
    n_writes = len(fx.writes())
    for args in ((), ("--check",)):
        r = fx.run(*args)
        assert r.returncode == 0 and _last(r).startswith(f"OK: national-data is ready for the national update: "
                                                         f"{SEED_COMMIT}, the pinned seed"), r.stdout
        assert len(fx.writes()) == n_writes and fx.head() == SEED_COMMIT
    r = fx.run()
    assert "R-N: ruleset 101 matches scripts/national-data-ruleset.json; not written." in r.stdout
    assert "not pushed." in r.stdout
    assert "CHECK ONLY" in fx.run("--check").stdout


def test_check_before_setup_is_not_ok_and_writes_nothing(tmp_path):
    fx = Fx(tmp_path)
    r = fx.run("--check")
    assert r.returncode == 1, r.stdout
    assert "CHECK ONLY: nothing is written" in r.stdout
    assert f"NOT OK: R-N: no ruleset named '{RS['name']}' (run this without --check to create it)" in r.stdout
    assert "NOT OK: national-data's rules must be exactly deletion,non_fast_forward" in r.stdout
    assert "NOT OK: national-data does not exist (run this without --check to create it)" in r.stdout
    assert _last(r) == "NOT OK: 3 problem(s) above. Nothing was changed on GitHub. Send this output to the team."
    assert fx.writes() == [] and fx.head() is None


def _next(fx):
    """The national update's first push, as the test makes it: a commit on the seed with one more body file."""
    assert fx.run().returncode == 0
    return fx.push_orphan({"data/national/bodies/place-4164900.json": "{}\n"}, parent=True)


def test_commits_on_the_seed_are_ok_only_when_the_gate_would_accept_them_and_never_pushed_over(tmp_path):
    """After the national update's first push, national-data is commits on the seed. OK only with the gate's own
    check (national-setup/ok-on-unattested-head): its listing attested by national-update.yml on main, from a commit
    on main's first-parent line. A re-run of the setup pushes nothing either way."""
    fx = Fx(tmp_path)
    nxt = _next(fx)
    digest = fx.listing_digest(nxt)
    for args in ((), ("--check",)):                  # not attested: NOT OK, nothing changed (exit 1)
        r = fx.run(*args)
        assert r.returncode == 1, r.stdout
        assert (f"NOT OK: national-data at {nxt} is 1 commit(s) on the pinned seed {SEED_COMMIT}, and head is not the "
                "seed: the gate decides, and this run could not show it would accept this head: its listing (sha256 "
                f"{digest}) is not attested by national-update.yml on main (or gh could not verify it)") in r.stdout
        assert "OK: national-data is ready" not in r.stdout and fx.head() == nxt
    verify = [c for c in fx.calls() if c.get("method") == "VERIFY"]
    assert verify and all(c["digest"] == digest for c in verify)       # the bytes the gate verifies
    fx.set_state(**{**fx.st(), "attest": {digest: [fx.main]}})
    for args in ((), ("--check",)):
        r = fx.run(*args)
        assert r.returncode == 0, r.stdout
        assert (f"national-data: {nxt}, 1 commit(s) on the pinned seed {SEED_COMMIT}, its listing (sha256 {digest}) "
                "attested by national-update.yml on main from a commit on main's first-parent line.") in r.stdout
        assert _last(r).startswith(f"OK: national-data is ready for the national update: {nxt}, 1 commit(s)")
        assert fx.head() == nxt
    assert len(fx.writes()) == 1


@pytest.mark.parametrize("how", ["side-commit", "other-signer", "other-ref", "not-a-sha"])
def test_an_attestation_the_gate_would_not_count_is_not_ok(tmp_path, how):
    fx = Fx(tmp_path)
    nxt = _next(fx)
    digest = fx.listing_digest(nxt)
    entry = {"side-commit": lambda: fx.side_commit(),
             "other-signer": lambda: {"sha": fx.main, "signer": "https://github.com/gn0sh/clarksville-records/"
                                      ".github/workflows/daily-update.yml@refs/heads/main"},
             "other-ref": lambda: {"sha": fx.main, "ref": "refs/heads/other"},
             "not-a-sha": lambda: "main"}[how]()
    fx.set_state(**{**fx.st(), "attest": {digest: [entry]}})
    r = fx.run("--check")
    assert r.returncode == 1, r.stdout
    assert "head is not the seed: the gate decides" in r.stdout and "OK: national-data is ready" not in r.stdout
    assert ("is attested by national-update.yml on main, but by no run of a commit on main's first-parent line"
            in r.stdout)


def test_a_head_holding_other_files_is_not_ok(tmp_path):
    """The gate's tree check: data/ only the national collector's files (its NPATHS), and only data/ at the top."""
    fx = Fx(tmp_path)
    assert fx.run().returncode == 0
    bad = fx.push_orphan({"data/national/notes.txt": "x\n"}, parent=True)
    fx.set_state(**{**fx.st(), "attest": {fx.listing_digest(bad): [fx.main]}})
    r = fx.run("--check")
    assert r.returncode == 1 and "data/ holds files that are not the national collector's: 2 of 3 entries fit" in r.stdout
    top = fx.push_orphan({"README.md": "x\n"}, parent=True)
    fx.set_state(**{**fx.st(), "attest": {fx.listing_digest(top): [fx.main]}})
    r = fx.run("--check")
    assert r.returncode == 1 and "data/ is not the only entry of its tree" in r.stdout, r.stdout


def test_a_national_data_not_from_the_seed_is_refused(tmp_path):
    fx = Fx(tmp_path)
    other = fx.push_orphan(SEED_FILES)           # the same files, but another commit: not the pinned seed
    assert other != SEED_COMMIT
    r = fx.run()
    assert r.returncode == 1, r.stdout
    assert _last(r).startswith(f"REFUSED: national-data exists at {other}, 1 commit(s) whose root commit(s) {other} "
                               f"are not the pinned seed {SEED_COMMIT}: nothing is protected or pushed")
    assert "hard stop 2" in _last(r) and _last(r).endswith("Nothing was changed on GitHub.")
    assert fx.writes() == [] and fx.head() == other
    r = fx.run("--check")
    assert r.returncode == 1 and f"NOT OK: national-data at {other} is 1 commit(s) whose root" in r.stdout


def test_a_differing_ruleset_is_restored_and_check_reports_it(tmp_path):
    """Brian lifts R-N for a reset (here: disabled, with a bypass actor); a setup run restores it from the file."""
    lifted = _rs(enforcement="disabled", bypass_actors=[{"actor_id": 5, "actor_type": "RepositoryRole",
                                                         "bypass_mode": "always"}])
    fx = Fx(tmp_path, rulesets=[lifted])
    r = fx.run("--check")
    assert r.returncode == 1 and "NOT OK: R-N: ruleset 7 does not match scripts/national-data-ruleset.json" in r.stdout
    assert "Rules on national-data: none" in r.stdout and fx.writes() == []
    r = fx.run()
    assert r.returncode == 0, r.stdout
    assert "R-N: ruleset 7 differs from scripts/national-data-ruleset.json, updating it." in r.stdout
    puts = [c for c in fx.calls() if "put_body" in c]
    assert len(puts) == 1 and puts[0]["put_body"] == RS and puts[0]["id"] == 7
    assert not [c for c in fx.calls() if "post_body" in c]
    assert fx.head() == SEED_COMMIT and "ruleset 7 blocks its deletion" in _last(r)


@pytest.mark.parametrize("over, shown", [
    ({"target": "tag"}, "target tag, include [\"refs/heads/national-data\"]"),
    ({"conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}},
     "target branch, include [\"~DEFAULT_BRANCH\"]"),
    ({"conditions": {"ref_name": {"include": ["refs/heads/national-data", "refs/heads/main"], "exclude": []}}},
     "target branch, include [\"refs/heads/national-data\",\"refs/heads/main\"]"),
    ({"conditions": {}}, "target branch, include null"),
])
def test_a_ruleset_of_the_name_for_anything_else_is_never_written_over(tmp_path, over, shown):
    """Same name, but not for branch national-data alone: not R-N, so no PUT and no push (national-setup/
    put-over-same-name); -Check reports it as differing."""
    fx = Fx(tmp_path, rulesets=[_rs(**over)])
    r = fx.run()
    assert r.returncode == 1 and _last(r) == (
        "REFUSED: ruleset 7 is named 'national-data: no deletion or force push' but is not for branch national-data "
        "alone (%s): it is not R-N, so it is not written over; rename or delete it in Settings > Rules > Rulesets, "
        "then run this again. Nothing was changed on GitHub." % shown), r.stdout
    assert fx.writes() == [] and fx.head() is None
    r = fx.run("--check")
    assert r.returncode == 1 and "NOT OK: R-N: ruleset 7 does not match" in r.stdout and fx.writes() == []


def test_two_rulesets_of_the_name_are_refused(tmp_path):
    fx = Fx(tmp_path, rulesets=[_rs(7), _rs(8)])
    r = fx.run()
    assert r.returncode == 1 and _last(r).startswith(f"REFUSED: 2 rulesets are named '{RS['name']}' (7,8)"), r.stdout
    assert fx.writes() == [] and fx.head() is None
    r = fx.run("--check")
    assert r.returncode == 1 and f"NOT OK: R-N: 2 rulesets named '{RS['name']}', expected exactly 1" in r.stdout


@pytest.mark.parametrize("key", [f"GET repos/{REPO}/rulesets?per_page=100", f"GET repos/{REPO}/rulesets/7"])
def test_a_failed_read_before_the_writes_refuses(tmp_path, key):
    fx = Fx(tmp_path, rulesets=[_rs(7, enforcement="disabled")], fail={key: "all"})
    r = fx.run()
    assert r.returncode == 1 and "REFUSED: could not" in _last(r), r.stdout
    assert fx.writes() == [] and fx.head() is None


def test_a_failed_read_after_the_writes_is_not_ok_with_exit_2(tmp_path):
    fx = Fx(tmp_path, fail={f"GET repos/{REPO}/rules/branches/national-data": "all"})
    r = fx.run()
    assert r.returncode == 2, r.stdout
    assert "Rules on national-data: could not read the state, not 'deletion,non_fast_forward', after 10 reads." in r.stdout
    assert "NOT OK: could not read the rules on national-data (a refused or failed read counts as NOT OK)" in r.stdout
    assert (f"This run changed: created ruleset 101 (R-N); created branch national-data at the seed {SEED_COMMIT}."
            in r.stdout)
    assert _last(r).startswith("NOT OK: 1 problem(s) above. Run this again with --check in a minute")
    assert sum(1 for c in fx.calls() if c.get("method") == "SLEEP") == 9


def test_another_rule_on_national_data_is_not_ok(tmp_path):
    """A rule from another ruleset (here a pull_request rule) would stop the national update's fast-forward push."""
    fx = Fx(tmp_path, extra_rules=[{"type": "pull_request", "parameters": {}}])
    r = fx.run("--check")
    assert "Rules on national-data: pull_request" in r.stdout
    r = fx.run()
    assert r.returncode == 2 and "Rules on national-data: deletion,non_fast_forward,pull_request" in r.stdout
    assert "NOT OK: national-data's rules must be exactly deletion,non_fast_forward" in r.stdout


def test_a_lagging_list_after_the_create_is_read_until_it_shows(tmp_path):
    fx = Fx(tmp_path, lag_list=2)
    r = fx.run()
    assert r.returncode == 0, r.stdout
    assert sum(1 for c in fx.calls() if c.get("method") == "SLEEP") == 2
    assert len([c for c in fx.calls() if "post_body" in c]) == 1     # the write is never sent again


def test_a_refused_push_stops_with_exit_2_and_says_what_changed(tmp_path):
    fx = Fx(tmp_path)
    hook = fx.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho refused by the test >&2\nexit 1\n")
    hook.chmod(0o755)
    r = fx.run()
    assert r.returncode == 2, r.stdout
    assert "STOPPED (" in r.stdout and "could not push the seed to national-data (see git's message above)" in r.stdout
    assert "This run changed: created ruleset 101 (R-N)." in r.stdout
    assert _last(r).startswith("NOT OK: run this again (it writes only what is missing or different)")
    assert fx.head() is None
    hook.unlink()
    r = fx.run()                                   # the re-run keeps the ruleset and only pushes
    assert r.returncode == 0 and fx.head() == SEED_COMMIT, r.stdout
    assert len([c for c in fx.calls() if "post_body" in c]) == 1


def _rs_bytes(**over):
    return (json.dumps({**json.loads(json.dumps(RS)), **over}, indent=2) + "\n").encode()


def test_a_ruleset_file_that_is_not_mains_copy_is_refused(tmp_path):
    """national-setup/local-ruleset-trusted: R-N is written only from main's reviewed copy of the file."""
    fx = Fx(tmp_path, local_rs=_rs_bytes(bypass_actors=[{"actor_id": 5, "actor_type": "RepositoryRole",
                                                          "bypass_mode": "always"}]))
    for args in ((), ("--check",)):
        r = fx.run(*args)
        assert r.returncode == 1, r.stdout
        assert _last(r) == (f"REFUSED: scripts/national-data-ruleset.json differs from main's copy ({fx.main}): check "
                            "out main, then run this again. Nothing was changed on GitHub.")
    assert fx.run("--seed").returncode == 0                      # the seed check reads no ruleset file
    assert fx.calls() == [] and fx.head() is None
    (tmp_path / "none").mkdir()
    fx2 = Fx(tmp_path / "none", main_rs=None)
    r = fx2.run()
    assert r.returncode == 1 and "has no scripts/national-data-ruleset.json (merge the reviewed setup first)" in _last(r)
    assert fx2.calls() == [] and fx2.head() is None


@pytest.mark.parametrize("over", [
    {"bypass_actors": [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}]},
    {"rules": [{"type": "deletion"}]},
    {"rules": [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": "required_signatures"}]},
    {"conditions": {"ref_name": {"include": ["refs/heads/national-data", "refs/heads/main"], "exclude": []}}},
    {"conditions": {"ref_name": {"include": ["~ALL"], "exclude": []}}},
    {"enforcement": "evaluate"},
], ids=["bypass", "one-rule", "extra-rule", "two-refs", "all-refs", "evaluate"])
def test_a_ruleset_file_that_is_not_exactly_r_n_is_refused_even_on_main(tmp_path, over):
    body = _rs_bytes(**over)
    fx = Fx(tmp_path, main_rs=body, local_rs=body)
    r = fx.run()
    assert r.returncode == 1, r.stdout
    assert _last(r) == ("REFUSED: scripts/national-data-ruleset.json is not exactly: active, branch national-data only, "
                        "rules deletion and non_fast_forward, no bypass actors. Nothing was changed on GitHub.")
    assert fx.calls() == [] and fx.head() is None


def test_another_gh_account_is_refused(tmp_path):
    fx = Fx(tmp_path, login="someone-else")
    for args in ((), ("--check",)):
        r = fx.run(*args)
        assert r.returncode == 1 and _last(r) == ("REFUSED: gh is signed in as 'someone-else', not gn0sh: run gh auth "
                                                  "login (as gn0sh), then run this again. Nothing was changed on GitHub.")
    assert fx.writes() == [] and fx.head() is None
    assert [c["path"] for c in fx.calls()] == ["user", "user"]


@pytest.mark.parametrize("url, push, why", [
    ("https://github.com/someone/clarksville-records.git", None,
     "origin's fetch URL is 'https://github.com/someone/clarksville-records.git', not github.com/gn0sh/"
     "clarksville-records"),
    (GH_URL, "git@github.com:someone/clarksville-records.git",
     "origin's push URL is 'git@github.com:someone/clarksville-records.git', not github.com/gn0sh/clarksville-records"),
    (GH_URL + "\nhttps://example.com/gn0sh/clarksville-records.git", None,
     "origin's fetch URL is 'https://example.com/gn0sh/clarksville-records.git', not"),
    ("https://github.com/gn0sh/clarksville-records-x", None, "origin's fetch URL is 'https://github.com/gn0sh/"
     "clarksville-records-x', not"),
    ("-", None, "this checkout has no remote origin: run this in a clone of github.com/gn0sh/clarksville-records"),
])
def test_an_origin_that_is_not_this_repository_is_refused(tmp_path, url, push, why):
    """git fetches main's pin and pushes the seed to origin while gh writes gn0sh/clarksville-records, so every
    origin URL (fetch and push) must be that repository, in every mode (national-setup/origin-not-pinned)."""
    fx = Fx(tmp_path)
    over = {"ND_ORIGIN_URL": url, **({"ND_ORIGIN_PUSH_URL": push} if push else {})}
    for args in ((), ("--check",), ("--seed",)):
        r = fx.run(*args, **over)
        assert r.returncode == 1 and _last(r).startswith("REFUSED: " + why), r.stdout
        assert _last(r).endswith(". Nothing was changed on GitHub.") and "Seed: commit" not in r.stdout
    assert fx.calls() == [] and fx.head() is None


@pytest.mark.parametrize("url", ["https://github.com/gn0sh/clarksville-records",
                                 "https://github.com/gn0sh/clarksville-records.git",
                                 "git@github.com:gn0sh/clarksville-records.git",
                                 "ssh://git@github.com/gn0sh/clarksville-records.git"])
def test_origin_may_be_https_or_ssh(tmp_path, url):
    fx = Fx(tmp_path)
    r = fx.run("--seed", ND_ORIGIN_URL=url)
    assert r.returncode == 0 and _last(r).startswith("OK: the seed is commit"), r.stdout


def test_a_ruleset_read_without_its_bypass_list_is_unread(tmp_path):
    """GitHub leaves bypass_actors out for a caller without admin rights: the bypass list is unknown, so NOT OK."""
    fx = Fx(tmp_path)
    assert fx.run().returncode == 0
    fx.set_state(**{**fx.st(), "hide_bypass": True})
    r = fx.run("--check")
    assert r.returncode == 1, r.stdout
    assert "NOT OK: could not read ruleset 101 (R-N) (a refused or failed read counts as NOT OK)" in r.stdout
    r = fx.run()
    assert r.returncode == 1 and _last(r).startswith("REFUSED: could not read ruleset 101"), r.stdout
    assert len(fx.writes()) == 1


@pytest.mark.parametrize("where, inject, args, code, last", [
    # the bug itself (national-setup/ps1-fails-under-pwsh): $script:seed was $Seed, a [switch], so a string did not fit
    ("        $script:seedSha = [string]$script:gitOut[0]\n", "        $script:Seed = 'x'\n", ("--seed",), 1,
     "NOT OK: nothing was changed on GitHub. Send this output to the team."),
    ('Write-Host "Main ($mainSha) pins', "$null = [int]'x'\n", (), 1,
     "NOT OK: nothing was changed on GitHub. Send this output to the team."),
    ('        $wantIds = $newId\n', "        $null = [int]'x'\n", (), 2,
     "NOT OK: run this again with --check; send this output to the team."),
])
def test_an_unexpected_powershell_error_is_never_exit_0(tmp_path, where, inject, args, code, last):
    """A runtime error the .ps1 does not catch (one injected into a copy) ends the run NOT OK: exit 1, or 2 once this
    run has written; it once ended a -File run with git's last exit code, 0. The .sh has no such error class."""
    if TWIN["now"] == "sh":
        pytest.skip("PowerShell's own errors: the .ps1 only")
    fx = Fx(tmp_path, local_rs=RS_FILE.read_bytes())
    text = fx.ps1.read_text(encoding="utf-8")
    assert text.count(where) == 1, where
    fx.ps1.write_text(text.replace(where, inject + where if where.startswith("Write") else where + inject),
                      encoding="utf-8")
    r = fx.run(*args)
    assert r.returncode == code and _last(r) == last, r.stdout
    assert "STOPPED (" in r.stdout and "a PowerShell error this script does not expect" in r.stdout
    assert "OK: " not in r.stdout.replace("NOT OK: ", "") and fx.head() is None
    if code == 2:
        assert "This run changed: created ruleset 101 (R-N)." in r.stdout and len(fx.writes()) == 1
    else:
        assert fx.writes() == []


def test_no_ps1_assigns_a_variable_that_is_one_of_its_parameters():
    """PowerShell's names ignore case, so $script:seed is the [switch] $Seed (national-setup/ps1-fails-under-pwsh):
    no script assigns to a name of its own parameters (in any case) as $script: or $global:, or at the script's top
    level (a line that starts with it; a function's own $name is a new local variable, so it is not counted)."""
    for f in sorted(SCRIPTS.glob("*.ps1")):
        text = f.read_text(encoding="utf-8")
        m = re.search(r"(?m)^\s*param\(", text)   # the script's (or cutover's dot-sourced binding block's) param(
        if not m:
            continue
        depth, i = 0, text.index("(", m.start())
        while True:
            depth += {"(": 1, ")": -1}.get(text[i], 0)
            i += 1
            if depth == 0:
                break
        names = set(re.findall(r"\$(\w+)", text[m.start():i]))
        body = text[:m.start()] + text[i:]
        for n in names:
            hit = re.search(r"(?im)\$(?:script|global):%s\b(?![.\[])\s*[-+*/]?=(?!=)|^\$%s\b(?![.\[])\s*[-+*/]?=(?!=)|"
                            r"^foreach\s*\(\s*\$%s\s+in\b" % (re.escape(n), re.escape(n), re.escape(n)), body)
            assert not hit, (f.name, n, hit and hit.group(0))


@pytest.mark.parametrize("args", [["--nope"], ["--check", "--seed"], ["--seed", "--check"], ["check"]])
def test_unknown_arguments_stop_before_anything(tmp_path, args):
    fx = Fx(tmp_path)
    r = fx.run(*args)
    assert r.returncode != 0 and fx.calls() == [] and fx.head() is None


# ---------------------------------------------------------------------------------------------- text pins
def test_the_ruleset_file_blocks_deletion_and_force_push_with_no_bypass():
    assert RS == {"name": "national-data: no deletion or force push", "target": "branch", "enforcement": "active",
                  "conditions": {"ref_name": {"include": ["refs/heads/national-data"], "exclude": []}},
                  "bypass_actors": [], "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}]}
    assert RS_FILE.read_bytes().isascii()


def test_both_twins_share_the_lines_filters_and_helpers():
    sh, ps1 = SH.read_text(encoding="utf-8"), PS1.read_text(encoding="utf-8")
    raw = PS1.read_bytes()
    assert raw.isascii() and not raw.startswith(b"\xef\xbb\xbf") and SH.read_bytes().isascii()
    # Windows PowerShell 5.1: no double quote inside a gh --jq argument; named parameters only
    assert not re.search(r"--jq '[^']*\"", ps1)
    assert "[CmdletBinding(PositionalBinding = $false)]" in ps1 and "param([switch]$Check, [switch]$Seed)" in ps1
    assert "ExecutionPolicy Bypass" not in ps1
    def jq(t):
        return sorted(re.findall(r"--jq '([^']*)'", t))
    assert jq(sh) == jq(ps1)
    for ln in ["REFUSED: ", ". Nothing was changed on GitHub.", "could not build the seed commit with git",
               "the gate would refuse this seed", "pins no single 64-hex NATIONAL_DATA_SEED_DIGEST",
               "could not fetch main from origin", "national-data before: ", "rulesets are named",
               "delete the extra ones in Settings > Rules > Rulesets first, then run this again",
               "nothing is protected or pushed by this script; send this output to the team (a reset of national-data "
               "is Brian's decision, hard stop 2)", "R-N: no ruleset yet, creating it from scripts",
               "as a new branch (never forced).", "commit(s) on the pinned seed", "are not the pinned seed",
               "national-data's rules must be exactly deletion,non_fast_forward (from every ruleset: no force push, "
               "no deletion, and nothing that could stop the national update's fast-forward push)",
               "OK: national-data is ready for the national update: ",
               "blocks its deletion and force pushes with no bypass, and its rules are exactly "
               "deletion,non_fast_forward.", "CHECK ONLY: nothing is written; the checks below read the live state.",
               "could not push the seed to national-data (see git's message above)",
               "(a refused or failed read counts as NOT OK)", "problem(s) above. Nothing was changed on GitHub.",
               "refs/national-setup/main", "this checkout has no remote origin: run this in a clone of github.com/",
               "(git@github\\.com:|https://github\\.com/|ssh://git@github\\.com/)gn0sh/clarksville-records(\\.git)?/?$",
               "fetch URL", "push URL", "but is not for branch national-data alone (target ",
               "it is not R-N, so it is not written over; rename or delete it in Settings > Rules > Rulesets",
               "not github.com/", "get-url", "--push", "--all",
               "commit.gpgSign=false", "i18n.commitEncoding=UTF-8", "--no-gpg-sign", "--no-filters",
               "--cacheinfo", "ls-remote", "--exit-code", "--max-parents=0"]:
        assert ln in sh, ln
        assert ln in ps1, ln
    # the gate's own check (national-setup/ok-on-unattested-head): its NPATHS line and its attestation flags
    gate_np = re.search(r"(?m)^\s*(NPATHS=\$'[^\n]*')$", REAL_NAT).group(1)
    assert gate_np in sh.splitlines()
    ps_np = re.search(r"(?m)^\$NPATHS = '([^']*)'$", ps1).group(1)
    assert ps_np == gate_np[len("NPATHS=$'"):-1].replace("\\\\", "\\")
    for ln in ["attestation verify", "--source-ref", "--predicate-type https://slsa.dev/provenance/v1",
               "--deny-self-hosted-runners --limit 1000 --format json",
               "https://github.com/gn0sh/clarksville-records/.github/workflows/national-update.yml@refs/heads/main",
               "--first-parent", "--is-shallow-repository",
               "head is not the seed: the gate decides", "api user --jq '.login'",
               "differs from main's copy", "refs/national-setup/main:scripts/national-data-ruleset.json"]:
        assert ln in sh, ln
        assert ln in ps1, ln
    assert "--jq '.[] | .verificationResult.signature.certificate | select(.buildSignerURI == $ENV.ND_SIGNER and " \
        ".sourceRepositoryRef == $ENV.ND_SOURCE_REF) | .sourceRepositoryDigest'" in sh
    # the .ps1 removes its temporary folder on every exit: the whole run after it is in one try/finally
    assert ps1.rstrip().endswith("} finally {\n    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction "
                                 "SilentlyContinue\n}")
    i = ps1.index("New-Item -ItemType Directory -Path $work")
    assert ps1.count("\ntry {\n") == 1 and ps1.index("\ntry {\n") > i
    # read_until / ReadUntil and the whitelist: the same text as protect-main's
    def block(text, start, end="\n}\n"):
        i = text.index(start)
        return text[i:text.index(end, i) + len(end)]
    pm_sh = (SCRIPTS / "protect-main.sh").read_text(encoding="utf-8")
    pm_ps1 = (SCRIPTS / "protect-main.ps1").read_text(encoding="utf-8")
    ru = "# read-after-write (docs/architecture/read-after-write-invariant.md)"
    assert block(sh, ru) == block(pm_sh, ru) and block(ps1, ru) == block(pm_ps1, ru)
    for start in ("function Wl($o) {", "function Canon($v) {", "function Extras($o) {"):
        assert block(ps1, start) == block(pm_ps1, start), start
    assert block(sh, "wl='def wl:", "; wl'") == block(pm_sh, "wl='def wl:", "; wl'")
    assert block(sh, "extras='", "join(\",\")'") == block(pm_sh, "extras='", "join(\",\")'")
    # the push is never forced, and nothing is pushed to any branch but national-data
    for t in (sh, ps1):
        code = "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("#"))
        pushes = re.findall(r"git push[^\n]*|'push'[^\n]*", code)
        assert pushes and all("--force" not in p and " -f" not in p and "+" not in p for p in pushes), pushes
        assert all("refs/heads/$branch" in p for p in pushes), pushes
