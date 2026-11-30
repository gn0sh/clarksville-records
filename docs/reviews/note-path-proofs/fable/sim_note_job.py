"""Throwaway: run the note job's real bash steps (stage, validate, dry-run check, deliver WITHOUT the send switch,
so it stays a dry run) on the real Nov 26 plan. No key, no --live."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
import yaml
ROOT = Path('/tmp/claude-0/review-fable')
steps = {s['name']: s for s in yaml.safe_load((ROOT / '.github/workflows/daily-update.yml').read_text())['jobs']['note']['steps']}
plan_src = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as t:
    t = Path(t); rt = t / 'runner-temp'; rt.mkdir(); genv = t / 'github-env'; genv.write_text('')
    bin_ = t / 'bin'; bin_.mkdir(); os.symlink(shutil.which('python3'), bin_ / 'python')
    shutil.copytree(plan_src, rt / 'morning-send')
    env = {'PATH': f"{bin_}:{os.environ['PATH']}", 'RUNNER_TEMP': str(rt), 'GITHUB_ENV': str(genv), 'HOME': str(t),
           'GITHUB_EVENT_NAME': 'workflow_dispatch', 'MORNING_NOTE_SEND': '', 'SEND_NOTE': 'true', 'COLLECT': 'true',
           'DISPATCH_ACTOR': 'gn0sh', 'TRIGGERING_ACTOR': 'gn0sh', 'MORNING_NOTE_CANARY_IDS': ''}
    for name in ('Stage the sender outside the checkout', 'Validate the plan files', 'Check the plan (dry run, no secret)',
                 'Deliver the morning note'):
        for line in genv.read_text().splitlines():
            k, _, v = line.partition('='); env[k] = v
        r = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', steps[name]['run']], cwd=ROOT, env=env, capture_output=True, text=True)
        print(f"== {name}: exit {r.returncode}\n{(r.stdout + r.stderr).strip()[:900]}")
        if r.returncode: break
