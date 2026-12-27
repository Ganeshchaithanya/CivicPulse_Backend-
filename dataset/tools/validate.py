import json,collections,math
from pathlib import Path
root=Path(__file__).resolve().parents[1]
expected_counts={'intent':300,'scope':150,'duplicates':200,'criticality':150,'accountability':100,'evaluation':100,'service_payment':100,'officer_resolution':50}
ids={}; groups={}; all_rows={}; totals=collections.Counter()
for task,n in expected_counts.items():
    data=[json.loads(l) for l in (root/'datasets'/f'{task}.jsonl').read_text().splitlines()]
    assert len(data)==n,(task,len(data))
    for r in data:
        assert r['id'] not in ids
        ids[r['id']]=r['split'];all_rows[r['id']]={'task':task,**r}
        assert r['provenance']=='synthetic_generated'
        assert r['split'] in ('train','validation','test')
        assert r['group_id'] not in groups or groups[r['group_id']]==r['split']
        groups[r['group_id']]=r['split'];totals[r['split']]+=1
        if task=='duplicates':
            assert r['input']['features']['simulated_not_measured']
            if r['expected']['action']!='merge': assert r['expected']['unique_reporter_increment_on_merge']==0
            if r['input']['incoming']['reporter_id'] in r['input']['existing']['reporter_ids']: assert r['expected']['unique_reporter_increment_on_merge']==0
        if task=='service_payment':
            i=r['input'];e=r['expected']; assert e['quotation_inr']==200+6*i['quantity_kg_confirmed_fixture']+50*i['distance_km_fixture']+150*i['crew_count']
            assert not e['charge_real_money']
            if e['booking_confirmed']: assert e['payment_verified'] and i['citizen_approved'] and i['vehicle_capacity_kg']>=i['quantity_kg_confirmed_fixture'] and not i['public_emergency_conflict']
        if task=='evaluation': assert r['expected']['commit_allowed_by_evaluator']==(r['expected']['decision']=='PASS')
        if task=='accountability': assert r['expected']['legal_negligence_determination'] is None
        if task=='criticality' and r['input']['immediate_hazard']: assert r['expected']['priority']=='P0'
    print(f'{task}: {n} rows')
seen=set()
for split,n in totals.items():
    rs=[json.loads(l) for l in (root/'datasets'/f'all_{split}.jsonl').read_text().splitlines()]
    assert len(rs)==n
    for r in rs:
        assert r['split']==split and r['id'] not in seen and r==all_rows[r['id']]
        seen.add(r['id'])
assert len(seen)==len(ids)==1150
assert dict(totals)=={'train':690,'validation':230,'test':230},totals
print('PASS:',len(ids),'unique examples,',len(groups),'isolated groups,',dict(totals))
