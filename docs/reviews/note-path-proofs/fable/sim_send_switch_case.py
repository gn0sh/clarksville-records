"""note-lock/switch-case-silent-dry-run: GitHub's `==` in an `if:` ignores case (the workflow says so itself at the
deploy lock), so MORNING_NOTE_SEND = 'True' or 'TRUE' passes the note job's `if:` and clock-missed's `if:`. The
Deliver step's bash then compares exactly, leaves `--live` out and exits 0 (a dry run), and clock-missed says
"nothing checked" and exits 0. Every job is green and nobody is mailed. The deploy lock's twin step fails instead.

Runs the two real `run:` blocks from .github/workflows/daily-update.yml with a stub `python`, `find`, `gh`.
"""
import os, subprocess, sys, tempfile, textwrap
from pathlib import Path
import yaml
wf = yaml.safe_load(Path('/tmp/claude-0/review-fable/.github/workflows/daily-update.yml').read_text())
jobs = wf['jobs']
print("note if:        ", jobs['note']['if'])
print("clock-missed if:", jobs['clock-missed']['if'])
deliver = next(s for s in jobs['note']['steps'] if s['name'] == 'Deliver the morning note')['run']
clock = jobs['clock-missed']['steps'][0]['run']
lock = next(s for s in jobs['deploy']['steps'] if s['name'].startswith('Check the deploy lock'))
with tempfile.TemporaryDirectory() as t:
    t = Path(t); bin_ = t / 'bin'; bin_.mkdir(); lib = t / 'lib'; lib.mkdir()
    (bin_ / 'python').write_text('#!/bin/sh\necho "STUB python called with: $*"\nexit 0\n'); (bin_ / 'python').chmod(0o755)
    (bin_ / 'gh').write_text('#!/bin/sh\necho "STUB gh called: $*" >&2\nexit 0\n'); (bin_ / 'gh').chmod(0o755)
    # the staged-lib digest the step re-checks: compute it the way the workflow does
    sum_ = subprocess.run(['bash', '-c', "cd \"$1\" && { find . -printf '%y %m %p\\n' | LC_ALL=C sort && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum; } | sha256sum", '_', str(lib)],
                          capture_output=True, text=True).stdout.split()[0]
    base = {'PATH': f"{bin_}:{os.environ['PATH']}", 'NOTE_LIB': str(lib), 'NOTE_LIB_SUM': sum_, 'PLAN': '/x/plan.json',
            'GITHUB_EVENT_NAME': 'workflow_dispatch', 'SEND_NOTE': 'true', 'COLLECT': 'true',
            'DISPATCH_ACTOR': 'gn0sh', 'TRIGGERING_ACTOR': 'gn0sh', 'BUTTONDOWN_API_KEY': '', 'MORNING_NOTE_CANARY_IDS': ''}
    for value in ('true', 'True', 'TRUE'):
        r = subprocess.run(['bash', '-e', '-c', deliver], env={**base, 'MORNING_NOTE_SEND': value}, capture_output=True, text=True)
        print(f"\nDeliver step, MORNING_NOTE_SEND={value!r}: exit {r.returncode}\n  " + r.stdout.strip().replace('\n', '\n  '))
        r = subprocess.run(['bash', '-e', '-c', clock], env={**base, 'SEND': value, 'GH_TOKEN': 'x', 'GITHUB_REPOSITORY': 'o/r',
                           'SITE_TZ': 'America/Chicago', 'CLOCK_TITLE': 't', 'CLOCK_RUN': 'Daily update (morning note)',
                           'GITHUB_SERVER_URL': 'https://github.com', 'GITHUB_RUN_ID': '1'}, capture_output=True, text=True)
        print(f"clock-missed step, SEND={value!r}: exit {r.returncode}: {r.stdout.strip()[:120]} {r.stderr.strip()[:160]}")
        r = subprocess.run(['bash', '-e', '-c', lock['run']], env={**base, 'E': value}, capture_output=True, text=True)
        print(f"deploy lock step, RECORDS_DEPLOY_ENABLED={value!r}: exit {r.returncode}")
