"""Functional local MCP workflow checks for the two dashboard portals."""
import asyncio,os,sys,tempfile,json
from pathlib import Path
from datetime import datetime,timedelta,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from civicpulse.agents import connect,CivicAgent
from civicpulse import core as C
from test_llm_and_safety import pic
RESULTS=[]
def check(name,condition):
 RESULTS.append({'name':name,'passed':bool(condition)});print('PASS' if condition else 'FAIL',name,flush=True)
async def suite(db):
 os.environ['CIVICPULSE_LLM_MODE']='offline'
 async with connect(db) as t:
  a=CivicAgent(t);original=pic();completed=pic(after=True)
  r=await a.report(citizen_id='citizen-a',text='A large heap of garbage on the public street.',location_id='DEMO-STREET',request_id='WEB-G1',image_b64=original,scope_confirmation='public',asset_marker='demo-bin')
  i=r['incident_id'];check('Civic case via existing agent',r['status']=='registered')
  r2=await a.report(citizen_id='citizen-b',text='A large heap of garbage on the public street.',location_id='DEMO-STREET',request_id='WEB-G2',image_b64=original,scope_confirmation='public',asset_marker='demo-bin')
  check('Duplicate merged and reporters counted',r2['status']=='merged' and r2['unique_reporter_count']==2)
  q=await t.call('officer_queue',department='sanitation',ward='DEMO-01');check('Correct ward queue includes report proofs',len(q['incidents'])==1 and len(q['incidents'][0]['reports'])==2)
  q2=await t.call('officer_queue',department='sanitation',ward='DEMO-02');check('Other ward has no case',not q2['incidents'])
  x=await t.call('officer_action',incident_id=i,officer_department='sanitation',ward='DEMO-02',action='assign');check('Other ward cannot mutate',x['status']=='denied')
  x=await t.call('evidence_access',kind='civic',entity_id=i,slot='WEB-G1',principal='citizen-b',role='citizen');check('Citizen cannot read other reporter photo',x['status']=='denied')
  x=await t.call('evidence_access',kind='civic',entity_id=i,slot='WEB-G1',principal='sanitation',role='officer',ward='DEMO-01');check('Authorized officer can view original photo',x['status']=='ok' and x['file'].endswith('.png'))
  x=await t.call('submit_feedback',kind='civic',entity_id=i,citizen_id='citizen-a',stars=5,review='Too early',acknowledged=True);check('Premature rating blocked',x['status']=='denied')
  for action,expect in [('acknowledge','acknowledged'),('assign','assigned'),('start','in_progress'),('complete','resolved')]:
   x=await t.call('officer_action',incident_id=i,officer_department='sanitation',ward='DEMO-01',action=action,note='Demo work reviewed',completion_image_b64=completed if action=='complete' else None,acknowledged_review=action=='complete');check('Civic '+action,x['status']==expect)
  h=await t.call('citizen_history',citizen_id='citizen-a');check('Citizen sees resolved own case and proof',h['items'][0]['status']=='resolved' and h['items'][0]['has_completion'])
  for citizen,stars in [('citizen-a',5),('citizen-b',4),('citizen-a',3)]:
   x=await t.call('submit_feedback',kind='civic',entity_id=i,citizen_id=citizen,stars=stars,review='Demo feedback',acknowledged=True);check('Feedback '+citizen+' '+str(stars),x['status']=='saved')
  f=await t.call('officer_feedback',department='sanitation',ward='DEMO-01');check('Ratings aggregate without duplicate inflation',f['count']==2 and f['total_stars']==7 and f['average']==3.5)
  f=await t.call('officer_feedback',department='sanitation',ward='DEMO-02');check('Ratings ward-scoped',f['count']==0)
  for timing,request in [('after','WEB-S-AFTER'),('before','WEB-S-BEFORE')]:
   s=await a.report(citizen_id='citizen-a',text='Please book a dedicated waste pickup for our wedding hall.',location_id='DEMO-HALL',request_id=request,scope_confirmation='private',quantity_kg=150,distance_km=8,image_b64=original)
   check(timing+' private request quoted',s['status']=='quoted')
   appointment=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
   x=await t.call('officer_service_action',service_id=request,officer_department='sanitation',ward='DEMO-05',action='contact',appointment=appointment,note='Demo collection appointment',acknowledged_review=False);check(timing+' officer contact',x['status']=='contacted')
   x=await t.call('service_accept_schedule',service_id=request,citizen_id='citizen-b',payment_timing=timing);check(timing+' other citizen denied',x['status']=='denied')
   x=await t.call('service_accept_schedule',service_id=request,citizen_id='citizen-a',payment_timing=timing);check(timing+' appointment accepted',x['status']==('awaiting_payment' if timing=='before' else 'scheduled'))
   if timing=='before':
    x=await a.payment(service_id=request,citizen_id='citizen-a',approved=True,outcome='success',transaction_id='TX-'+request);check('Prepayment verified',x['status']=='scheduled' and not x['charged_real_money'])
   else:
    x=await a.payment(service_id=request,citizen_id='citizen-a',approved=True,outcome='success',transaction_id='TX-EARLY');check('Postpay cannot charge early',x['status']=='blocked')
   x=await t.call('officer_service_action',service_id=request,officer_department='sanitation',ward='DEMO-05',action='start');check(timing+' collection started',x['status']=='in_progress')
   x=await t.call('officer_service_action',service_id=request,officer_department='sanitation',ward='DEMO-05',action='complete',note='Demo completion',completion_image_b64=original,acknowledged_review=True);check(timing+' identical original refused',x['status']=='review')
   x=await t.call('officer_service_action',service_id=request,officer_department='sanitation',ward='DEMO-05',action='complete',note='Demo completion',completion_image_b64=completed,acknowledged_review=True);check(timing+' completion',x['status']==('completed' if timing=='before' else 'completed_awaiting_payment'))
   if timing=='after':
    x=await a.payment(service_id=request,citizen_id='citizen-a',approved=True,outcome='success',transaction_id='TX-'+request);check('Post-work payment verified without rescheduling',x['status']=='completed' and not x['charged_real_money'])
   x=await t.call('submit_feedback',kind='service',entity_id=request,citizen_id='citizen-a',stars=5,review='Collection completed',acknowledged=True);check(timing+' service feedback',x['status']=='saved')
  h=await t.call('citizen_history',citizen_id='citizen-a');check('History retains civic and both services',len(h['items'])==3 and all(x['status'] in ('completed','resolved') for x in h['items']))
async def main():
 with tempfile.TemporaryDirectory() as d:await suite(Path(d)/'test.db')
 out={'passed':sum(x['passed'] for x in RESULTS),'failed':sum(not x['passed'] for x in RESULTS),'checks':RESULTS}
 (C.ROOT/'outputs/dashboard_workflows.json').write_text(json.dumps(out,indent=2));print(out['passed'],out['failed']);sys.exit(bool(out['failed']))
if __name__=='__main__':asyncio.run(main())
