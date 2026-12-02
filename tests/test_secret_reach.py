"""I-secret-reach (docs/architecture/daylight-national.md 13.15, ADR 0017; us13-counts/secret-reach): only
national-update.yml's job counts can reach the counts key, on both workflow files of this checkout.

protect-main pins both files by blob sha on Brian's PC (tests/test_protect_main.py keeps each pin equal to git
hash-object of this checkout's file), so the files these tests pass are the ones main must hold. The property is
checked here with a real YAML parser (PyYAML, node level: no type resolution, so `on` stays a string) under byte and
token rules that fail closed on any reading the checker cannot make exactly as GitHub does:
- bytes: printable ASCII (0x20-0x7E) and LF only (no CR at all, no tab, nothing at or above 0x80: F1, F4);
- tokens: no anchor, alias, tag, merge key `<<`, directive or document marker; one document; no key twice in one
  mapping (compared case-insensitively, as GitHub's keys and contexts may be);
- S1 environments, S2 secrets, S3 reusable workflows, S4 triggers (13.15).
Names are compared after parsing, so YAML escapes are already decoded. Every hostile shape is its own named case."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows"
DAILY = (WF / "daily-update.yml").read_bytes()
NATIONAL = (WF / "national-update.yml").read_bytes()
REPRO = ROOT / "docs" / "reviews" / "repro-d-us13-2"

# 13.15 S1/S2, per file: (job, environment) pairs exactly, whether the mapping form (name:, url:) is allowed, the
# secrets each job may read (only as a whole value `${{ secrets.NAME }}` of a step's env:), and whether that read may
# occur only once.
RULES = {
    "daily": {"envs": {("deploy", "github-pages"), ("note", "morning-note")}, "env_map": True,
              "secrets": {"note": {"BUTTONDOWN_API_KEY", "MORNING_NOTE_CANARY_IDS"}}, "once": False},
    "national": {"envs": {("counts", "request-counts")}, "env_map": False,
                 "secrets": {"counts": {"BUTTONDOWN_COUNTS_KEY"}}, "once": True},
}
# 13.15 S4: the keys of the `on:` mapping, exactly, in both files (PyYAML's node level keeps the key as the text `on`).
TRIGGERS = {"schedule", "workflow_dispatch"}
_SECRETS = re.compile(r"(?<![A-Za-z0-9_])secrets(?![A-Za-z0-9_])", re.I)
_SECRET_VALUE = re.compile(r"\$\{\{ secrets\.([A-Za-z0-9_]+) \}\}")
_WORDS = re.compile(r"request-counts|buttondown_counts_key", re.I)
_EXPR = re.compile(r"\$\{\{.*?\}\}", re.S)
_BAD_TOKENS = {yaml.AnchorToken: "an anchor", yaml.AliasToken: "an alias", yaml.TagToken: "a tag",
               yaml.DirectiveToken: "a directive", yaml.DocumentStartToken: "a document marker ---",
               yaml.DocumentEndToken: "a document end marker ..."}


def _bytes(data):
    bad = {}
    for i, b in enumerate(data):
        if b != 0x0A and not 0x20 <= b <= 0x7E:
            bad.setdefault(b, i)
    return [f"byte 0x{b:02x} at offset {i} (only printable ASCII and LF)" for b, i in sorted(bad.items())]


def _tokens(text):
    out = []
    for tok in yaml.scan(text, Loader=yaml.SafeLoader):
        for kind, what in _BAD_TOKENS.items():
            if isinstance(tok, kind):
                out.append(f"{what} at line {tok.start_mark.line + 1}")
        if isinstance(tok, yaml.ScalarToken) and tok.plain and tok.value == "<<":
            out.append(f"a merge key << at line {tok.start_mark.line + 1}")
    return out


def _walk(node, path, out, scalars):
    """Every scalar as (path, node, is_key); a key twice in one mapping, or a key that is not a scalar, is a problem."""
    if isinstance(node, yaml.MappingNode):
        seen = set()
        for k, v in node.value:
            if not isinstance(k, yaml.ScalarNode):
                out.append(f"a key that is not a plain value at {'.'.join(map(str, path)) or 'top'}")
                continue
            if k.value.lower() in seen:
                out.append(f"key {k.value!r} twice in one mapping at {'.'.join(map(str, path)) or 'top'}")
            seen.add(k.value.lower())
            scalars.append((path + (k.value,), k, True))
            _walk(v, path + (k.value,), out, scalars)
    elif isinstance(node, yaml.SequenceNode):
        for i, v in enumerate(node.value):
            _walk(v, path + (i,), out, scalars)
    else:
        scalars.append((path, node, False))


def _map(node):
    return ({k.value: v for k, v in node.value if isinstance(k, yaml.ScalarNode)}  # others: reported by _walk
            if isinstance(node, yaml.MappingNode) else None)


def _env_name(node, env_map):
    """The environment's name as GitHub reads it, or None for any form but the plain spelling (or, where allowed, a
    block mapping holding a plain name: and an optional url:)."""
    if isinstance(node, yaml.ScalarNode):
        return node.value if node.style is None and "${{" not in node.value else None
    m = _map(node)
    if not env_map or m is None or node.flow_style or set(m) - {"name", "url"} or "name" not in m:
        return None
    return _env_name(m["name"], False) if isinstance(m["name"], yaml.ScalarNode) else None


def problems(data: bytes, kind: str) -> list:
    """Every way `data`, as workflow file `kind` ("daily" or "national"), breaks I-secret-reach or the fail-closed
    rules (13.15). Empty means it holds."""
    rules = RULES[kind]
    if not data:
        return ["empty file"]
    out = _bytes(data)
    if out:
        return out                                     # never parse bytes two parsers may split differently
    text = data.decode("ascii")
    try:
        out += _tokens(text)
        root = yaml.compose(text, Loader=yaml.SafeLoader)     # a second document raises
    except yaml.YAMLError as e:
        return out + [f"not one YAML document PyYAML reads: {str(e).splitlines()[0]}"]
    if out:
        return out
    top = _map(root)
    if top is None:
        return ["the file is not a mapping"]
    scalars = []
    _walk(root, (), out, scalars)
    # S4: `on:` is a plain-spelled mapping whose keys are exactly TRIGGERS (a string or list form, or any other
    # event such as pull_request_target, issue_comment, pull_request, push or workflow_run, lets someone else start it)
    keys = [k for k, _ in root.value if isinstance(k, yaml.ScalarNode)]  # non-scalar keys: reported by _walk
    on_keys = [k.value for k in keys if k.value.lower() == "on"]
    plain = all(k.style is None for k in keys if k.value == "on")
    if on_keys != ["on"] or not plain:
        out.append(f"S4: the top-level on: key is {on_keys} (plain: {plain}), expected exactly one plain 'on'")
    else:
        on = _map(top["on"])
        if on is None or top["on"].flow_style:
            out.append("S4: on: is not a block mapping of trigger keys")
        elif {k for k in on} != TRIGGERS:
            out.append(f"S4: on: keys {sorted(on)}, allowed exactly {sorted(TRIGGERS)}")
    jobs = _map(top.get("jobs"))
    if not jobs:
        return out + ["no jobs mapping"]
    # S3: no job calls a reusable workflow
    for j, node in jobs.items():
        jm = _map(node)
        if jm is None:
            out.append(f"job {j} is not a mapping")
            continue
        for k in jm:
            if k.lower() == "uses":
                out.append(f"S3: job {j} calls a reusable workflow ({k}: {jm[k].value!r})")
    # S1: environments, by position and spelling
    found = []
    for path, node, is_key in scalars:
        if not is_key or node.value.lower() != "environment":
            continue
        if not (len(path) == 3 and path[0] == "jobs" and node.value == "environment" and node.style is None):
            out.append(f"S1: an environment key at {'.'.join(map(str, path))}")
            continue
        name = _env_name(_map(jobs[path[1]])["environment"], rules["env_map"])
        if name is None:
            out.append(f"S1: job {path[1]} names its environment in a form other than the plain name")
        else:
            found.append((path[1], name))
    if sorted(found) != sorted(rules["envs"]):
        out.append(f"S1: environments {sorted(found)}, allowed exactly {sorted(rules['envs'])}")
    # S2: the identifier secrets only as a whole value ${{ secrets.NAME }} of a step's env:, NAME on the job's list
    reads = []
    for path, node, is_key in scalars:
        if not _SECRETS.search(node.value):
            continue
        m = _SECRET_VALUE.fullmatch(node.value)
        ok = (not is_key and m is not None and len(path) == 6 and path[0] == "jobs" and path[2] == "steps"
              and path[4] == "env" and m.group(1) in rules["secrets"].get(path[1], set()))
        if ok:
            reads.append(path)
        else:
            out.append(f"S2: secrets read at {'.'.join(map(str, path))} ({node.value[:80]!r})")
    if rules["once"] and len(reads) != 1:
        out.append(f"S2: the secret is read {len(reads)} times, allowed once")
    # request-counts and its key named nowhere else. daily-update.yml: not at all. national-update.yml: in no key and
    # no ${{ }} expression (its artifact, folder and message text name request-counts harmlessly); its environment and
    # its one secret value are S1 and S2 above.
    for path, node, is_key in scalars:
        hit = _WORDS.search(node.value)
        if not hit:
            continue
        where = ".".join(map(str, path))
        if kind == "daily":
            out.append(f"request-counts or its key named at {where}")
        elif is_key or any(_WORDS.search(e) for e in _EXPR.findall(node.value)):
            if not (not is_key and path in reads):
                out.append(f"request-counts or its key named in a key or an expression at {where}")
    return out


# ---------------------------------------------------------------------------------------------- the real files
@pytest.mark.parametrize("kind,data", [("daily", DAILY), ("national", NATIONAL)], ids=["daily", "national"])
def test_secret_reach_holds_on_this_checkouts_workflow(kind, data):
    assert problems(data, kind) == []


# ---------------------------------------------------------------------------------------------- hostile variants
_NOTE_ENV = b"    environment: morning-note\n"
_KEY = b"          BUTTONDOWN_API_KEY: ${{ secrets.BUTTONDOWN_API_KEY }}\n"
_RUN = b"        run: |\n"
_PUSH = b"  push:\n"


def _one(data, old, new):
    assert data.count(old) == 1, old
    return data.replace(old, new)


def _first_run_line(data, insert):
    """`insert` appended to the first line inside the first `run: |` block (a lone CR there is F1's shape)."""
    i = data.index(_RUN) + len(_RUN)
    j = data.index(b"\n", i)
    return data[:j] + insert + data[j:]


# One change each to the real daily-update.yml. protect-main's stub tests serve each of these and expect the pin
# NOT OK (tests/test_protect_main.py); here each must FAIL the property.
DAILY_HOSTILE = [
    ("f1-lone-cr-in-run", lambda d: _first_run_line(
        d, b'\r    environment: "request\\x2dcounts"\r    env:\r'
           b'      K: "${{ \\x73ecrets.BUTTONDOWN\\x5fCOUNTS\\x5fKEY }}"')),
    ("u0085", lambda d: _first_run_line(d, "\u0085".encode())),
    ("u2028", lambda d: _first_run_line(d, b"\xe2\x80\xa8")),
    ("u2029", lambda d: _first_run_line(d, b"\xe2\x80\xa9")),
    ("bom", lambda d: b"\xef\xbb\xbf" + d),
    ("f2-dash-block-escaped-secret", lambda d: _one(
        d, _PUSH, b"  evil:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: |\n          echo hi\n"
                  b"        env:\n          K: \"${{ \\x73ecrets.OTHER }}\"\n" + _PUSH)),
    ("f3-secrets-upper", lambda d: _one(d, _KEY, _KEY + b"          L: ${{ SECRETS.OTHER }}\n")),
    ("f3-environment-case", lambda d: _one(d, _NOTE_ENV, b"    environment: Request-Counts\n")),
    ("s3-local-reusable", lambda d: _one(d, _PUSH, b"  evil:\n    uses: ./.github/workflows/national-update.yml\n"
                                                   + _PUSH)),
]


@pytest.mark.parametrize("change", [c for _, c in DAILY_HOSTILE], ids=[i for i, _ in DAILY_HOSTILE])
def test_secret_reach_fails_each_reviewed_bypass(change):
    bad = change(DAILY)
    assert bad != DAILY
    assert problems(bad, "daily")


@pytest.mark.parametrize("name", ["evil1.yml", "evil2.yml"])
def test_secret_reach_fails_the_d_us13_2_repro_files(name):
    """evil2.yml holds F1 (the lone CR); evil1.yml holds F2 (escaped secret under a dash block) and F3 (case)."""
    data = (REPRO / name).read_bytes()
    assert problems(data, "daily") and problems(data, "national")


def test_secret_reach_repro_files_fail_for_the_reviewed_reasons():
    e1, e2 = problems((REPRO / "evil1.yml").read_bytes(), "daily"), problems((REPRO / "evil2.yml").read_bytes(), "daily")
    assert any(p.startswith("byte 0x0d") for p in e2), e2
    assert any("S1: an environment key at jobs.evil.Environment" in p for p in e1), e1
    assert any("S2: secrets read at jobs.note.steps.0.env.K" in p for p in e1), e1
    assert any("S2: secrets read at jobs.note.steps.0.env.L" in p for p in e1), e1
    assert any("S2: secrets read at jobs.evil.steps.0.env.K" in p for p in e1), e1


# bytes (F1, F4): each FAILs on both files
_BYTES = [("lone-cr", b"\r"), ("crlf", b"\r\n"), ("tab", b"\t"), ("nul", b"\x00"), ("del", b"\x7f"),
          ("u0085", b"\xc2\x85"), ("u2028", b"\xe2\x80\xa8"), ("u2029", b"\xe2\x80\xa9"),
          ("byte-80", b"\x80"), ("byte-ff", b"\xff"), ("latin1-nel", b"\x85")]


@pytest.mark.parametrize("kind,data", [("daily", DAILY), ("national", NATIONAL)], ids=["daily", "national"])
@pytest.mark.parametrize("raw", [b for _, b in _BYTES], ids=[i for i, _ in _BYTES])
def test_secret_reach_fails_any_byte_outside_printable_ascii_and_lf(kind, data, raw):
    bad = _first_run_line(data, raw)
    p = problems(bad, kind)
    assert p and all(x.startswith("byte 0x") for x in p), p


@pytest.mark.parametrize("kind,data", [("daily", DAILY), ("national", NATIONAL)], ids=["daily", "national"])
def test_secret_reach_fails_a_leading_bom_and_crlf_endings(kind, data):
    assert problems(b"\xef\xbb\xbf" + data, kind)
    assert problems(data.replace(b"\n", b"\r\n"), kind)


def test_secret_reach_fails_an_empty_file():
    assert problems(b"", "daily") == ["empty file"]


# tokens: each FAILs on both files
_TOKENS = [
    ("anchor", lambda d: d + b"x-anchor: &a 1\n", "an anchor"),
    ("alias", lambda d: d + b"x-anchor: &a 1\nx-alias: *a\n", "an alias"),
    ("tag", lambda d: d + b"x-tag: !!str 1\n", "a tag"),
    ("merge-key", lambda d: d + b"x-merge:\n  <<: {k: 1}\n", "a merge key <<"),
    ("directive", lambda d: b"%YAML 1.1\n---\n" + d, "a directive"),
    ("document-start", lambda d: b"---\n" + d, "a document marker ---"),
    ("second-document", lambda d: d + b"---\nx: 1\n", "a document marker ---"),
    ("document-end", lambda d: d + b"...\n", "a document end marker ..."),
    ("duplicate-top-key", lambda d: d + b"permissions: {}\n", "key 'permissions' twice in one mapping at top"),
    ("duplicate-key-case", lambda d: d + b"Permissions: {}\n", "key 'Permissions' twice in one mapping at top"),
    ("not-yaml", lambda d: d + b"x: [\n", "not one YAML document PyYAML reads"),
]


@pytest.mark.parametrize("kind,data", [("daily", DAILY), ("national", NATIONAL)], ids=["daily", "national"])
@pytest.mark.parametrize("change,says", [(c, s_) for _, c, s_ in _TOKENS], ids=[i for i, _, _ in _TOKENS])
def test_secret_reach_fails_any_token_parsers_read_differently(kind, data, change, says):
    p = problems(change(data), kind)
    assert any(says in x for x in p), p


def test_secret_reach_fails_a_key_twice_inside_a_job():
    bad = _one(DAILY, _NOTE_ENV, _NOTE_ENV + b"    environment: github-pages\n")
    assert any("key 'environment' twice in one mapping at jobs.note" in x for x in problems(bad, "daily"))


# S1 environments, daily-update.yml: only github-pages in deploy and morning-note in note, the plain spelling
_S1_DAILY = [
    ("plain-request-counts", lambda d: _one(d, _NOTE_ENV, b"    environment: request-counts\n")),
    ("mapping", lambda d: _one(d, _NOTE_ENV, b"    environment:\n      name: request-counts\n")),
    ("quoted", lambda d: _one(d, _NOTE_ENV, b"    environment: 'request-counts'\n")),
    ("quoted-allowed-name", lambda d: _one(d, _NOTE_ENV, b'    environment: "morning-note"\n')),
    ("escaped", lambda d: _one(d, _NOTE_ENV, b'    environment: "request\\x2dcounts"\n')),
    ("flow", lambda d: _one(d, _NOTE_ENV, b"    environment: {name: morning-note}\n")),
    ("expression", lambda d: _one(d, _NOTE_ENV, b"    environment: ${{ format('{0}-counts', 'request') }}\n")),
    ("case", lambda d: _one(d, _NOTE_ENV, b"    environment: MORNING-NOTE\n")),
    ("key-case", lambda d: _one(d, _NOTE_ENV, b"    Environment: morning-note\n")),
    ("quoted-key", lambda d: _one(d, _NOTE_ENV, b'    "environment": morning-note\n')),
    ("third-environment", lambda d: _one(d, _PUSH, _PUSH + b"    environment: staging\n")),
    ("swapped", lambda d: _one(_one(d, _NOTE_ENV, b"    environment: github-pages\n"),
                               b"      name: github-pages\n", b"      name: morning-note\n")),
    ("note-without-environment", lambda d: _one(d, _NOTE_ENV, b"")),
    ("mapping-other-key", lambda d: _one(d, b"      name: github-pages\n",
                                         b"      name: github-pages\n      deployment: false\n")),
    ("environment-at-top", lambda d: _one(d, b"\njobs:\n", b"\nenvironment: morning-note\njobs:\n")),
    ("environment-in-a-step", lambda d: _one(d, b"      - name: Deliver the morning note\n",
                                             b"      - name: Deliver the morning note\n"
                                             b"        environment: morning-note\n")),
]


@pytest.mark.parametrize("change", [c for _, c in _S1_DAILY], ids=[i for i, _ in _S1_DAILY])
def test_s1_daily_names_only_its_two_environments(change):
    bad = change(DAILY)
    assert bad != DAILY
    assert any(x.startswith("S1: ") or "request-counts" in x or "twice" in x for x in problems(bad, "daily")), \
        problems(bad, "daily")


_COUNTS_ENV = b"    environment: request-counts\n"
_S1_NATIONAL = [
    ("mapping", lambda d: _one(d, _COUNTS_ENV, b"    environment:\n      name: request-counts\n")),
    ("quoted", lambda d: _one(d, _COUNTS_ENV, b"    environment: 'request-counts'\n")),
    ("escaped", lambda d: _one(d, _COUNTS_ENV, b'    environment: "request\\x2dcounts"\n')),
    ("flow", lambda d: _one(d, _COUNTS_ENV, b"    environment: {name: request-counts}\n")),
    ("expression", lambda d: _one(d, _COUNTS_ENV, b"    environment: ${{ format('{0}-counts', 'request') }}\n")),
    ("case", lambda d: _one(d, _COUNTS_ENV, b"    environment: Request-Counts\n")),
    ("second-job", lambda d: _one(d, b"  collect:\n", b"  collect:\n    environment: request-counts\n")),
    ("other-environment", lambda d: _one(d, _COUNTS_ENV, b"    environment: github-pages\n")),
    ("none", lambda d: _one(d, _COUNTS_ENV, b"")),
]


@pytest.mark.parametrize("change", [c for _, c in _S1_NATIONAL], ids=[i for i, _ in _S1_NATIONAL])
def test_s1_national_names_request_counts_once_in_counts_plain(change):
    bad = change(NATIONAL)
    assert bad != NATIONAL
    assert any(x.startswith("S1: ") for x in problems(bad, "national")), problems(bad, "national")


# S2 secrets, daily-update.yml: only ${{ secrets.BUTTONDOWN_API_KEY }} and ${{ secrets.MORNING_NOTE_CANARY_IDS }},
# each a whole value of a step's env: in job note
_S2_DAILY = [
    ("secrets-inherit", lambda d: _one(d, _NOTE_ENV, _NOTE_ENV + b"    secrets: inherit\n")),
    ("tojson", lambda d: _one(d, b"${{ secrets.BUTTONDOWN_API_KEY }}", b"${{ toJSON(secrets) }}")),
    ("index", lambda d: _one(d, b"${{ secrets.BUTTONDOWN_API_KEY }}", b"${{ secrets['BUTTONDOWN_API_KEY'] }}")),
    ("mixed-case-counts-key", lambda d: _one(d, b"${{ secrets.BUTTONDOWN_API_KEY }}",
                                             b"${{ Secrets.Buttondown_Counts_Key }}")),
    ("upper-other", lambda d: _one(d, b"${{ secrets.BUTTONDOWN_API_KEY }}", b"${{ SECRETS.OTHER }}")),
    ("name-case", lambda d: _one(d, b"${{ secrets.BUTTONDOWN_API_KEY }}", b"${{ secrets.buttondown_api_key }}")),
    ("other-name", lambda d: _one(d, b"${{ secrets.BUTTONDOWN_API_KEY }}", b"${{ secrets.OTHER }}")),
    ("and-more", lambda d: _one(d, b"${{ secrets.BUTTONDOWN_API_KEY }}",
                                b"${{ secrets.BUTTONDOWN_API_KEY || secrets.X }}")),
    ("format", lambda d: _one(d, b"${{ secrets.BUTTONDOWN_API_KEY }}",
                              b"${{ secrets[format('BUTTONDOWN_{0}_KEY', 'API')] }}")),
    ("escaped", lambda d: _one(d, _KEY, b'          BUTTONDOWN_API_KEY: "${{ \\x73ecrets.OTHER }}"\n')),
    ("top-level-env", lambda d: _one(d, b"\njobs:\n", b"\nenv:\n  K: ${{ secrets.BUTTONDOWN_API_KEY }}\njobs:\n")),
    ("job-level-env", lambda d: _one(d, _NOTE_ENV, _NOTE_ENV + b"    env:\n      K: ${{ secrets.BUTTONDOWN_API_KEY }}\n")),
    ("other-job", lambda d: _one(d, _PUSH, b"  evil:\n    runs-on: x\n    steps:\n      - env:\n"
                                           b"          K: ${{ secrets.BUTTONDOWN_API_KEY }}\n        run: true\n"
                                 + _PUSH)),
    ("in-a-run-line", lambda d: _first_run_line(d, b" ${{ secrets.BUTTONDOWN_API_KEY }}")),
    ("in-with", lambda d: _one(d, b"        env:\n" + _KEY, b"        with:\n" + _KEY)),
    ("counts-key-in-run-text", lambda d: _first_run_line(d, b" BUTTONDOWN_COUNTS_KEY")),
    ("request-counts-in-text", lambda d: _first_run_line(d, b" request-counts")),
]


@pytest.mark.parametrize("change", [c for _, c in _S2_DAILY], ids=[i for i, _ in _S2_DAILY])
def test_s2_daily_reads_only_its_secrets_in_job_note(change):
    bad = change(DAILY)
    assert bad != DAILY
    p = problems(bad, "daily")
    assert any(x.startswith(("S2: ", "request-counts or its key")) for x in p), p


_COUNTS_KEY = b"          BUTTONDOWN_API_KEY: ${{ secrets.BUTTONDOWN_COUNTS_KEY }}\n"
_S2_NATIONAL = [
    ("read-twice", lambda d: _one(d, _COUNTS_KEY, _COUNTS_KEY + b"          K2: ${{ secrets.BUTTONDOWN_COUNTS_KEY }}\n")),
    ("other-secret", lambda d: _one(d, _COUNTS_KEY, _COUNTS_KEY + b"          K2: ${{ secrets.OTHER }}\n")),
    ("case", lambda d: _one(d, b"${{ secrets.BUTTONDOWN_COUNTS_KEY }}", b"${{ Secrets.Buttondown_Counts_Key }}")),
    ("secrets-inherit", lambda d: _one(d, _COUNTS_ENV, _COUNTS_ENV + b"    secrets: inherit\n")),
    ("other-job", lambda d: _one(d, b"  collect:\n", b"  evil:\n    runs-on: x\n    steps:\n      - env:\n"
                                                    b"          K: ${{ secrets.BUTTONDOWN_COUNTS_KEY }}\n"
                                                    b"        run: true\n  collect:\n")),
    ("none", lambda d: _one(d, _COUNTS_KEY, b"")),
    ("name-in-an-expression", lambda d: _one(d, _COUNTS_ENV, _COUNTS_ENV + b"    env:\n"
                                             b"      X: ${{ format('{0}', 'request-counts') }}\n")),
    ("name-in-a-key", lambda d: _one(d, _COUNTS_ENV, _COUNTS_ENV + b"    env:\n      REQUEST-COUNTS: x\n")),
]


@pytest.mark.parametrize("change", [c for _, c in _S2_NATIONAL], ids=[i for i, _ in _S2_NATIONAL])
def test_s2_national_reads_the_counts_key_once_in_counts(change):
    bad = change(NATIONAL)
    assert bad != NATIONAL
    p = problems(bad, "national")
    assert any(x.startswith(("S2: ", "request-counts or its key")) for x in p), p


# S3: no job-level uses:, either file
_S3 = [("local", b"./.github/workflows/national-update.yml"),
       ("remote", b"octo/repo/.github/workflows/x.yml@" + b"a" * 40)]


@pytest.mark.parametrize("kind,data,before", [("daily", DAILY, _PUSH), ("national", NATIONAL, b"  collect:\n")],
                         ids=["daily", "national"])
@pytest.mark.parametrize("target", [t for _, t in _S3], ids=[i for i, _ in _S3])
def test_s3_no_job_calls_a_reusable_workflow(kind, data, before, target):
    bad = _one(data, before, b"  evil:\n    uses: " + target + b"\n" + before)
    assert any(x.startswith("S3: job evil calls a reusable workflow") for x in problems(bad, kind)), problems(bad, kind)


def test_s3_a_step_level_uses_is_not_a_reusable_workflow():
    """The checker's S3 is job-level only: steps' uses: (actions) are not reusable workflows and pass."""
    assert not [x for x in problems(DAILY, "daily") if x.startswith("S3")]
    assert b"        uses: actions/checkout@" in DAILY


# S4 triggers, either file: the `on:` keys are exactly {schedule, workflow_dispatch}. PyYAML (node level) leaves the
# bare key `on` as the text `on`, never the boolean True; a quoted or odd-case spelling is a problem of its own.
_ON = b"\non:\n"
_ON_BLOCK = rb"\non:\n(?:[ #].*\n|\n)*"
_S4 = [
    ("pull_request_target", lambda d: _one(d, _ON, _ON + b"  pull_request_target:\n")),
    ("issue_comment", lambda d: _one(d, _ON, _ON + b"  issue_comment:\n    types: [created]\n")),
    ("pull_request", lambda d: _one(d, _ON, _ON + b"  pull_request:\n")),
    ("push", lambda d: _one(d, _ON, _ON + b"  push:\n")),
    ("workflow_run", lambda d: _one(d, _ON, _ON + b"  workflow_run:\n    workflows: [x]\n")),
    ("string-form", lambda d: re.sub(_ON_BLOCK, b"\non: push\n", d, count=1)),
    ("list-form", lambda d: re.sub(_ON_BLOCK, b"\non: [push]\n", d, count=1)),
    ("flow-form", lambda d: re.sub(_ON_BLOCK, b"\non: {schedule: [], workflow_dispatch: {}}\n", d, count=1)),
    ("only-dispatch", lambda d: re.sub(_ON_BLOCK, b"\non:\n  workflow_dispatch:\n", d, count=1)),
    ("only-schedule", lambda d: re.sub(_ON_BLOCK, b"\non:\n  schedule:\n    - cron: '1 1 * * *'\n", d, count=1)),
    ("quoted-on", lambda d: _one(d, _ON, b'\n"on":\n')),
    ("on-case", lambda d: _one(d, _ON, b"\nOn:\n")),
    ("second-on", lambda d: d + b"On:\n  push:\n"),
    ("no-on", lambda d: _one(d, _ON, b"\nx-on:\n")),
]


@pytest.mark.parametrize("kind,data", [("daily", DAILY), ("national", NATIONAL)], ids=["daily", "national"])
@pytest.mark.parametrize("change", [c for _, c in _S4], ids=[i for i, _ in _S4])
def test_s4_on_keys_are_exactly_schedule_and_workflow_dispatch(kind, data, change):
    bad = change(data)
    assert bad != data
    p = problems(bad, kind)
    assert any(x.startswith("S4: ") or "twice" in x for x in p), p


def test_s4_both_real_files_use_exactly_the_two_triggers():
    for kind, data in (("daily", DAILY), ("national", NATIONAL)):
        root = yaml.compose(data.decode(), Loader=yaml.SafeLoader)
        keys = {a.value for k, v in root.value if k.value == "on" for a, _ in v.value}
        assert keys == TRIGGERS, (kind, keys)


@pytest.mark.parametrize("kind", ["daily", "national"])
def test_secret_reach_reports_a_non_scalar_top_level_key_instead_of_raising(kind):
    # security delta nit us13-counts/secret-reach-s4-nonscalar-key: a `? [a]` key is a problem, never an exception
    data = (ROOT / ".github" / "workflows" / f"{kind}-update.yml").read_bytes()
    hostile = data.replace(b"\non:\n", b"\n? [a]\n: 1\non:\n", 1)
    assert hostile != data
    assert problems(hostile, kind)
