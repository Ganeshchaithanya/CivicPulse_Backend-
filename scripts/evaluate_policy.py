"""Evaluate fixed hybrid interpretation on held-out synthetic groups; not field validation."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from civicpulse import core as C
from sklearn.metrics import accuracy_score,f1_score,classification_report
res={}
for task in ('intent','scope'):
 rows=[json.loads(l) for l in (C.ROOT/'dataset/datasets'/f'{task}.jsonl').read_text().splitlines()]
 rows=[r for r in rows if r['split']=='test']
 predictions=[C.interpret(r['input']['text']) for r in rows]
 for target in ('intent','domain'):
  if not all(target in r['expected'] for r in rows):continue
  y=[r['expected'][target] for r in rows];p=[r[target] for r in predictions]
  res[f'{task}.{target}']={'n':len(y),'accuracy':round(accuracy_score(y,p),4),'macro_f1':round(f1_score(y,p,average='macro',zero_division=0),4),'classification_report':classification_report(y,p,output_dict=True,zero_division=0)}
(C.ROOT/'outputs/hybrid_policy_metrics.json').write_text(json.dumps({'provenance':'held-out synthetic grouped text, hybrid rules + classifiers; no field accuracy','results':res},indent=2))
print({k:(v['accuracy'],v['macro_f1']) for k,v in res.items()})
