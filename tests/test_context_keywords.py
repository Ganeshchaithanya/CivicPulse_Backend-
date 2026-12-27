"""Regression tests for contextual duration, magnitude and unrelated word mentions."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from civicpulse import core as C
from civicpulse import semantic as S
cases=[
 ('There is a lot of garbage on the public road. We have been having trouble for three years and complaining for six months.','garbage','P1',1095,180,True,False),
 ('There is a lump sum amount of garbage on the public street.','garbage','P1',0,0,True,False),
 ('The pothole on the public road has been here for 2 years.','road','P2',730,0,False,False),
 ('Garbage on public street. We have been complainting from many months.','garbage','P1',0,60,False,False),
 ('The pothole is on public road. We complained repeatedly.','road','P2',0,0,False,True),
 ('We have complained many times about garbage on the public road.','garbage','P1',0,0,False,True),
 ('There is a pothole on the public road. The road was built 10 years ago.','road','P3',0,0,False,False),
 ('The public streetlight stopped working yesterday. No previous complaints.','electrical','P3',0,0,False,False),
 ('There is so much rubbish on the public walkway.','garbage','P1',0,0,True,False),
 ('We have a pothole on public road. A lot of people are complaining.','road','P3',0,0,False,False),
 ('Garbage on the public road. The problem was cleared two months ago.','garbage','P2',0,0,False,False),
 ('The public road pothole has been here for 5 days.','road','P3',5,0,False,False),
 ('Our wedding hall needs a scheduled waste collection after the event.','personal_service',None,0,0,False,False),
 ('There is a lot of this. We have been having trouble from these many years.','unknown',None,730,0,False,False),
 ('There is a pothole on the public road, but we never complained for six months.','road','P3',0,0,False,False),
]
out=[]
for t,domain,priority,problem,complaint,quantity,repeat in cases:
 i=C.interpret(t);signal=S.context_signals(t,i['domain']);risk=C.risk(domain,t,C.geo_resolve('DEMO-STREET')) if domain in C.REG['domain_agents'] else None
 actual=[i['domain'],risk['priority'] if risk else None,signal['reported_problem_days'],signal['reported_complaint_days'],bool(signal['quantity_evidence']),signal['reported_repeat_complaint']]
 expected=[domain,priority,problem,complaint,quantity,repeat]
 good=actual==expected
 out.append({'text':t,'expected':expected,'actual':actual,'passed':good,'signals':signal,'risk':risk})
 print('PASS' if good else 'FAIL',t,actual)
d={'passed':sum(x['passed'] for x in out),'failed':sum(not x['passed'] for x in out),'cases':out}
(C.ROOT/'outputs/context_keyword_results.json').write_text(json.dumps(d,indent=2))
print('SUMMARY',d['passed'],d['failed'])
if d['failed']:sys.exit(1)
