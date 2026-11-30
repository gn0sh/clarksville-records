"""Throwaway: every real document as "the one new document of a day": does the plan stage build, and does the
deliver stage's own check accept the plan? (A PlanError or bad-plan here is a morning that would send nothing.)"""
import json, pickle, sys, tempfile, time, collections
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT = Path('/tmp/claude-0/review-fable')
sys.path[:0] = [str(ROOT)]
from sitegen import config, morning
from sender import plan as plan_mod, deliver, settings as settings_mod
P = pickle.load(open('/tmp/claude-0/rf-out/docs.pkl', 'rb'))
docs, first, meetings = P['docs'], P['first'], P['meetings']
cfg = config.SITE
D = date(2026, 11, 26)
zone = ZoneInfo('America/Chicago')
at = datetime(2026, 11, 25, 12, 0, tzinfo=zone)          # inside Nov 26's window
s = settings_mod.load(ROOT / 'config' / 'site.yml')
step = int(sys.argv[1]) if len(sys.argv) > 1 else 1
todo = [d for d in docs if any(e['lists'] for e in d['entries'])][::step]
bad = collections.Counter(); examples = {}
t0 = time.time()
with tempfile.TemporaryDirectory() as tmp:
    site = Path(tmp); (site / 'morning').mkdir()
    for n, d in enumerate(todo):
        note = morning.day(D, [d], {d['url']: at}, cfg, data_as_of='2026-11-25', meetings=meetings)
        (site / 'morning' / f'{D.isoformat()}.json').write_text(json.dumps(note, ensure_ascii=False), encoding='utf-8')
        try:
            built = plan_mod.build(site, D, cfg, rehearse=True)
        except plan_mod.PlanError as exc:
            k = 'PlanError: ' + str(exc)[:60]; bad[k] += 1; examples.setdefault(k, d['url']); continue
        except Exception as exc:
            k = 'CRASH ' + type(exc).__name__ + ': ' + str(exc)[:80]; bad[k] += 1; examples.setdefault(k, d['url']); continue
        plan = json.loads(plan_mod.dumps(built['plan']))
        if note['entries'] and not plan['editions']:
            bad['no edition for a non-empty note'] += 1; examples.setdefault('no edition', d['url'])
        res = deliver.run(plan, s, live=False, out=lambda _l: None)
        if res.status != 'dry-run':
            bad['deliver refuses: ' + res.status] += 1; examples.setdefault('deliver ' + res.status, d['url'])
print('documents tried', len(todo), 'seconds', round(time.time() - t0), 'problems', dict(bad))
for k, v in examples.items(): print(' ', k, '->', v)
