"""Integration tests: actual MCP subprocess, SQLite persistence and FastAPI."""
import sys,asyncio,tempfile,os,base64,io,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from civicpulse.agents import connect,CivicAgent
from civicpulse import core as C
from PIL import Image,ImageDraw
os.environ['CIVICPULSE_LLM_MODE']='offline'
RESULTS=[]
def check(name,condition,detail=None):
 if not condition:raise AssertionError(f'{name}: {detail}')
 RESULTS.append({'test':name,'result':'PASS','detail':detail})
 print('PASS',name,flush=True)
def picture(after=False):
 im=Image.new('RGB',(256,180),'#8aa1ad' if after else '#6e695f')
 d=ImageDraw.Draw(im)
 d.rectangle((0,90,256,180),fill='#637177' if after else '#574634')
 if not after:
  for x,y in ((30,117),(60,135),(90,97),(118,130),(170,110)):d.ellipse((x,y,x+32,y+24),fill='#e7d4a8')
 else:d.line((0,130,255,130),fill='white',width=4)
 b=io.BytesIO();im.save(b,format='PNG');return base64.b64encode(b.getvalue()).decode()
async def suite(db):
 async with connect(db) as tools:
  a=CivicAgent(tools)
  image=picture();clear=picture(True)
  text='Garbage has piled up on the public road near our apartments.'
  async def submit(citizen,req,t=text,location='DEMO-STREET',asset='A',photo=image,**kw):
   return await a.report(citizen_id=citizen,request_id=req,text=t,location_id=location,asset_marker=asset,image_b64=photo,**kw)
  r=await submit('c1','r1')
  check('public complaint registered free',r.get('status')=='registered' and r.get('fee_inr')==0 and r.get('priority')=='P2', {k:r.get(k) for k in ['status','priority','fee_inr','evaluation']})
  main=r['incident_id']
  r=await submit('c2','r2')
  check('geolocation + image + context merge',r.get('status')=='merged' and r.get('incident_id')==main and r.get('unique_reporter_count')==2,r.get('duplicate_assessment'))
  r=await submit('c2','r3')
  check('same citizen not double counted',r.get('unique_reporter_count')==2 and r.get('report_count')==3)
  r=await submit('c2','r3')
  check('network retry idempotent',r.get('idempotent') and r.get('report_count')==3)
  r=await submit('c3','r4',asset='B')
  check('different asset not incorrectly merged',r.get('status')=='registered' and r.get('incident_id')!=main,r.get('status'))
  r=await submit('c3','r5',t=text+' It is now blocking the walkway.')
  check('duplicate reassessed, deterioration escalates',r.get('status')=='merged' and r.get('priority')=='P1' and r.get('unique_reporter_count')==3,r.get('risk'))
  local=await submit('c1','road1',t='A pothole on public road.',asset='road-1',photo=None)
  high=await submit('c1','road2',t='A pothole on public road.',asset='road-2',location='DEMO-HIGHWAY',photo=None)
  check('location-specific highway urgency',local.get('priority')=='P3' and high.get('priority')=='P1',{'residential':local.get('priority'),'highway':high.get('priority')})
  r=await submit('c1','water1',t='Water pipe leak on public road.',asset='water-1',location='DEMO-HOSPITAL',photo=None,mutate_test=lambda p:{**p,'authority':{'authority_id':'BOGUS'}})
  check('independent evaluator retries incorrect authority',r.get('status')=='registered' and any(x.get('result_status')=='RETRY' for x in r['trace']) and r['evaluation']['decision']=='PASS')
  r=await submit('c1','amb1',t='Please remove these garbage bags.',photo=None)
  check('ambiguous public versus private asks clarification',r.get('status')=='clarify',r.get('status'))
  r=await submit('c1','imgonly',t='')
  check('offline image-only does not fabricate defect',r.get('status')=='clarify')
  r=await a.report(citizen_id='c1',request_id='outside',text='A pothole on public road.',lat=3,lon=3)
  check('unknown jurisdiction not fabricated',r.get('status')=='clarify')
  q=await submit('c1','svc1',t='Our wedding hall needs a scheduled waste collection after tomorrow’s event.',location='DEMO-HALL',photo=None,quantity_kg=150,distance_km=8)
  check('private service tariff and vehicle',q.get('status')=='quoted' and q.get('amount_inr')==1800 and q['vehicle']['capacity_kg']>=150,{'status':q.get('status'),'amount':q.get('amount_inr')})
  async def pay(sid,tx,approved=True,outcome='success'):
   return await a.payment(service_id=sid,citizen_id='c1',approved=approved,outcome=outcome,transaction_id=tx)
  r=await pay('svc1','tx0',False)
  check('payment requires approval',r.get('status')=='approval_required')
  r=await pay('svc1','tx1',True,'failed')
  check('failed payment does not schedule',r.get('status')=='payment_failed' and not r.get('payment_verified'))
  r=await pay('svc1','tx2')
  check('approved mock payment schedules with receipt',r.get('status')=='scheduled' and r['receipt']['simulation'] and not r['charged_real_money'])
  r2=await pay('svc1','tx2')
  check('payment transaction idempotent',r==r2)
  async def officer(i,action,department='sanitation',**kw):
   return await a.officer(incident_id=i,officer_department=department,action=action,**kw)
  r=await officer(main,'assign','roads')
  check('wrong department rejected',r.get('status')=='denied')
  for action,status in [('acknowledge','acknowledged'),('assign','assigned'),('start','in_progress')]:
   r=await officer(main,action);check('officer '+action,r.get('status')==status)
  r=await officer(main,'complete')
  check('completion without evidence rejected',r.get('status')=='review')
  r=await officer(main,'complete',note='Cleared',completion_image_b64=image,acknowledged_review=True)
  check('reusing before-photo rejected',r.get('status')=='review')
  r=await officer(main,'complete',note='Cleared, officer checked',completion_image_b64=clear,acknowledged_review=True)
  check('human-reviewed completion registered',r.get('status')=='resolved')
  r=await a.dispute(incident_id=main,citizen_id='c2',note='Still not resolved.')
  check('citizen dispute reopens',r.get('status')=='reopened')
  r=await tools.call('citizen_status',incident_id=main,citizen_id='c2')
  denied=await tools.call('citizen_status',incident_id=main,citizen_id='unknown')
  check('citizen status access control',r.get('status')=='reopened' and denied.get('status')=='denied')
  r=await submit('c1','danger',t='Exposed electrical wire sparking on public walkway.',location='DEMO-SCHOOL',asset='power1')
  check('immediate reported hazard P0',r.get('priority')=='P0' and r.get('guidance'))
  danger=r['incident_id']
  q=await submit('c1','svc2',t='Our wedding hall needs a scheduled waste collection after the event.',location='DEMO-HALL',photo=None,quantity_kg=40,distance_km=3)
  check('second service quote',q.get('status')=='quoted')
  r=await pay('svc2','tx3')
  check('public emergency precedes paid collection',r.get('status')=='paid_awaiting_replan')
  for action in ['assign','start']:
   await officer(danger,action,'electrical')
  r=await officer(danger,'complete','electrical',note='Human reviewed repair',completion_image_b64=clear,acknowledged_review=True)
  check('emergency resolved by authorized officer',r.get('status')=='resolved')
  r=await a.monitor()
  check('monitor schedules postponed paid request', 'svc2' in r['replanned'],r)
  advice=await tools.call('officer_recommendation',incident_id=main,officer_department='sanitation')
  check('officer agent proposes authorized next action',advice.get('next_action')=='assign' and advice.get('requires_human_authorization'))
  srv=await tools.call('officer_service_action',service_id='svc2',officer_department='sanitation',action='start')
  check('allocated service can start',srv.get('status')=='in_progress')
  srv=await tools.call('officer_service_action',service_id='svc2',officer_department='sanitation',action='complete',note='Collection done',completion_image_b64=clear,acknowledged_review=True)
  check('service completed with reviewed evidence',srv.get('status')=='completed')
  srv=await tools.call('service_status',service_id='svc2',citizen_id='c1')
  check('service customer can track completion',srv.get('status')=='completed')
  # Deliberately age one fixture for overdue integration test. No production API can modify deadlines.
  import sqlite3
  with sqlite3.connect(db) as conn:
   data=json.loads(conn.execute('SELECT data FROM incidents WHERE id=?',(main,)).fetchone()[0])
   data['deadline_at']='2000-01-01T00:00:00+00:00'
   conn.execute('UPDATE incidents SET data=? WHERE id=?',(json.dumps(data),main))
  m=await a.monitor();m2=await a.monitor()
  rec=await tools.call('get_incident',incident_id=main)
  check('overdue alert once; no legal negligence claim',main in m['escalated'] and main not in m2['escalated'] and rec['accountability']['legal_negligence'] is None)
  records=await tools.call('list_records')
  check('persisted audit and notification outbox',len(records['events'])>20 and len(records['notifications'])>5,{'events':len(records['events']),'notifications':len(records['notifications'])})
  queue=await tools.call('officer_queue',department='roads')
  check('department-specific officer queue',len(queue['incidents'])==2 and all(x['domain']=='road' for x in queue['incidents']))
  # Save only test-generated demonstration trace, no real personal data.
  (C.ROOT/'outputs/example_agent_trace.json').write_text(json.dumps({'example':'synthetic test evidence; demo only','incident':rec,'events':records['events']},indent=2))
async def main():
 with tempfile.TemporaryDirectory() as tmp:
  await suite(Path(tmp)/'test.db')
  os.environ['CIVICPULSE_DB']=str(Path(tmp)/'api.db')
  from fastapi.testclient import TestClient
  from civicpulse.api import app
  with TestClient(app) as client:
   r=client.get('/')
   check('FastAPI health route',r.status_code==200 and r.json()['demo_only'])
   payload={'text':'A pothole on public road.','location_id':'DEMO-HIGHWAY','request_id':'http1'}
   r=client.post('/citizen/report',json=payload,headers={'x-demo-token':'officer-roads'})
   check('FastAPI role authorization',r.status_code==403)
   r=client.post('/citizen/report',json=payload,headers={'x-demo-token':'citizen-a'})
   check('FastAPI HTTP-to-MCP registration',r.status_code==200 and r.json()['status']=='registered' and r.json()['priority']=='P1',r.status_code)
 (C.ROOT/'outputs/e2e_results.json').write_text(json.dumps({'passed':len(RESULTS),'failed':0,'tests':RESULTS},indent=2))
 print('ALL PASSED:',len(RESULTS))
if __name__=='__main__':asyncio.run(main())
