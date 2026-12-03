import ast
from collections import Counter
import json
from pathlib import Path
import pickle
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
sys.path.insert(0, str(HERE))
from scipy.stats import wilcoxon
from reporting import exact_wilcoxon, stats

for source in HERE.glob('*.py'):
    ast.parse(source.read_text(encoding='utf-8'), filename=source.name)
for values in ([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], [1, -2, 3, -4, 5, -6, 7, -8, 9, -10]):
    assert exact_wilcoxon(values)[0] == wilcoxon(values, method='exact').pvalue
assert exact_wilcoxon([0, 0])[0] == 1
assert exact_wilcoxon([0, 2, 2, -2])[0] == 1
path = HERE / 'result.json'
if not path.exists():
    with (HERE / 'w4_freeze.pkl').open('rb') as stream:
        state = pickle.load(stream)
    audit = state['dev_audit']
    for profile in ('single', 'coupled'):
        c = Counter()
        for r in audit:
            if r['regime'] == profile and r['arm'] == 'Oracle_Joint':
                c.update(r['traffic']['oracle'])
        print(profile, dict(c))
    for r in state['training']['SharedField_RL03']['history']:
        assert r['gradient_norm'] > 0 and r['epochs'] == 3600
    print(state['training']['SharedField_Supervised'])
    assert len(stats(audit, short=True)) == 120
else:
    d = json.loads(path.read_text(encoding='utf-8'))
    for name in ('daily_dev', 'daily_ood', 'oracle_dev', 'oracle_ood', 'isolated_latency', 'dense_100_ood'):
        rows = d[name]
        assert len(rows) == len({(r['workshop'], r['n'], r['seed'], r.get('regime'), r['capacity_variant'], r['arm']) for r in rows})
        assert all(not any(r['safety'].values()) for r in rows)
    assert all(r['split'] == 'DEV' and r['capacity_variant'] == 0 for r in d['daily_dev'] + d['oracle_dev'])
    assert len({(r['n'], r['workshop']) for r in d['daily_ood']}) == 4
    for r in d['paired_daily']:
        assert all(r.get(key) is None or r[key] >= r['exact_p'] for key in ('holm_p', 'holm_endpoint_p'))
    assert (HERE / 'report.md').stat().st_size > 10000
    assert (HERE / 'exit_code.txt').read_text().strip() == '0'
    print('Verified final artifact counts, unique episode keys, safety, seed partition, Holm p-values and exit status.')
print('Artifact and Wilcoxon checks passed.')
