"""V8 real local API/MCP/SQLite job tracking, area privacy and authority routing tests."""
import asyncio,os,sys,tempfile,json
from pathlib import Path
from datetime import datetime,timedelta,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ['CIVICPULSE_LLM_MODE']='offline'
from civicpulse import core as C,db as D
from civicpulse.agents import connect,CivicAgent
from civicpulse.api import app
from fastapi.testclient import TestClient
from test_end_to_end import picture
RESULTS=[]
def check(name,ok,detail=None):
 print('PASS' if ok else 'FAIL',name,detail if not ok else '',flush=True)
 RESULTS.append({'name':name,'passed':bool(ok),'detail':detail if not ok else None})
async def suite(db):
 async with connect(db) as t:
  a=CivicAgent(t)
  r=await a.report(citizen_id='citizen-a',request_id='TR-A',text='The public street has a large heap of garbage.',image_b64=picture(),location_source='manual_pin',lat=12.970321,lon=77.590432,asset_marker='test-bin')
  check('Actual coordinates first go to central demo review',r.get('status')=='registered' and r.get('authority',{}).get('department')=='civic_review',r.get('reason'));i=r['incident_id']
  bad=await t.call('route_unmapped_job',kind='civic',entity_id=i,department='roads',officer_department='civic_review',note='Incorrect department')
  check('Reject wrong department transfer',bad['status']=='blocked')
  bad=await t.call('route_unmapped_job',kind='civic',entity_id=i,department='sanitation',officer_department='roads',note='Unauthorized')
  check('Reject unauthorized transfer',bad['status']=='denied')
  good=await t.call('route_unmapped_job',kind='civic',entity_id=i,department='sanitation',officer_department='civic_review',note='Reviewed waste domain.')
  check('Central review transfers to sanitation unmapped queue',good['status']=='routed' and good['authority']['ward']=='UNMAPPED' and not good['authority']['verified_demo_registry'])
  q=await t.call('officer_queue',department='sanitation',ward='UNMAPPED');check('New office receives transferred incident',any(x['incident_id']==i for x in q['incidents']))
  q=await t.call('officer_queue',department='civic_review');check('Central queue no longer owns it',not q['incidents'])
  q=await t.call('officer_queue',department='roads');check('Different department cannot read it',not q['incidents'])
  q=await t.call('officer_queue',department='sanitation',ward='DEMO-01');check('Different ward cannot read it',not q['incidents'])
  r2=await a.report(citizen_id='citizen-b',request_id='TR-B',text='The public street has a large heap of garbage.',image_b64=picture(),location_source='manual_pin',lat=12.970321,lon=77.590432,asset_marker='test-bin')
  check('Duplicate still merges after authority transfer',r2.get('status')=='merged' and r2.get('incident_id')==i and r2.get('authority',{}).get('department')=='sanitation',r2.get('reason'))
  q=await t.call('officer_queue',department='sanitation',ward='UNMAPPED');rec=q['incidents'][0]
  check('Actual unique reporters and evidence files',rec['unique_reporter_count']==2 and rec['evidence_file_count']==2)
  check('Real geo/visual/context duplicate scores persisted',rec['latest_duplicate_match']['geo_similarity']==1 and rec['latest_duplicate_match']['visual_similarity']==1 and rec['latest_duplicate_match']['context_similarity']>.95)
  bad=await t.call('job_tracking_command',kind='civic',entity_id=i,principal='sanitation',owner='officer-sanitation-unmapped',ward='UNMAPPED',action='start',source='simulation')
  check('Cannot track unassigned job',bad['status']=='blocked')
  ass=await t.call('officer_action',incident_id=i,officer_department='sanitation',ward='UNMAPPED',action='assign',note='Work order allocated')
  check('Authority can assign work',ass['status']=='assigned')
  async def job(action,**kw):return await t.call('job_tracking_command',kind='civic',entity_id=i,principal='sanitation',owner='officer-sanitation-unmapped',ward='UNMAPPED',action=action,**kw)
  async def view(c='citizen-a'):return await t.call('job_tracking_status',kind='civic',entity_id=i,role='citizen',principal=c)
  x=await job('start',source='simulation');session=x.get('session_id')
  check('Simulation begins explicitly labelled',x.get('status')=='sharing' and x['tracking']['state']=='simulated')
  v=await view();check('Citizen sees simulation and actual destination',v['tracking']['state']=='simulated' and v['location']['lat']==12.970321 and v['tracking']['straight_line_distance_m']>0)
  check('Second reporter can track merged job',(await view('citizen-b'))['tracking']['state']=='simulated')
  check('Unrelated resident denied exact job GPS',(await view('citizen-c'))['status']=='denied')
  check('Different authority cannot read job GPS',(await t.call('job_tracking_status',kind='civic',entity_id=i,role='officer',principal='roads'))['status']=='denied')
  block=await job('update',session_id=session,lat=12.9,lon=77.5,accuracy_m=8);check('Simulation cannot masquerade as live GPS',block['status']=='blocked')
  y=await job('advance',session_id=session);check('Simulation movement decreases direct distance',y['tracking']['straight_line_distance_m']<v['tracking']['straight_line_distance_m'])
  mismatch=await job('advance',session_id='wrong');check('Invalid tracking session rejected',mismatch['status']=='blocked')
  y=await job('stop',session_id=session);check('Explicit stop removes position',y['status']=='stopped' and (await view())['tracking']['state']=='inactive')
  x=await job('start',source='device_gps');session=x['session_id'];check('Device tracking waits for sensor fix',x['tracking']['state']=='awaiting_fix')
  check('Poor GPS rejected',(await job('update',session_id=session,lat=12.9698,lon=77.5888,accuracy_m=400))['status']=='blocked')
  x=await job('update',session_id=session,lat=12.9698,lon=77.5888,accuracy_m=12);check('Valid GPS update propagated',x['tracking']['state']=='live_device' and (await view())['tracking']['accuracy_m']==12)
  area=await t.call('neighbourhood_incidents',lat=12.97,lon=77.59,radius_km=3);p=area['items'][0];check('Public map shows approximate incident pin',p['lat']==12.97 and p['lon']==77.59 and p['location_precision']=='approximate_1km')
  check('Public map hides exact coordinates, worker GPS, identity and text',not {'description','reporter_ids','tracking','location','citizen_id','image','actions'}&p.keys())
  # Test worker-cleanup of stale telemetry (no GPS history retained).
  with D.open_db() as d:
   rr=d.execute('SELECT data FROM job_tracking WHERE kind=? AND entity_id=?',('civic',i)).fetchone();raw=json.loads(rr[0]);raw['updated_at']=(datetime.now(timezone.utc)-timedelta(minutes=3)).isoformat();d.execute('UPDATE job_tracking SET data=? WHERE kind=? AND entity_id=?',(C.dumps(raw),'civic',i))
  check('Expired telemetry hidden',(await view())['tracking']['state']=='inactive')
  await t.call('monitor_deadlines')
  with D.open_db() as d:check('Stale telemetry deleted',d.execute('SELECT count(*) FROM job_tracking').fetchone()[0]==0)
  x=await job('start',source='simulation');session=x['session_id']
  await t.call('officer_action',incident_id=i,officer_department='sanitation',ward='UNMAPPED',action='start')
  done=await t.call('officer_action',incident_id=i,officer_department='sanitation',ward='UNMAPPED',action='complete',note='Reviewed completion',completion_image_b64=picture(True),acknowledged_review=True)
  check('Completion stops location and updates citizen status',done['status']=='resolved' and (await view())['status']=='resolved' and (await view())['tracking']['state']=='inactive')
  check('Authorized citizen receives actual timestamped workflow updates',any(x['action']=='complete' and x.get('timestamp') for x in (await view())['actions']))
  check('Completed case cannot restart tracking',(await job('start',source='simulation'))['status']=='blocked')
  # Separate domain office and private request.
  road=await a.report(citizen_id='citizen-c',request_id='TR-ROAD',text='A pothole on the public road.',location_id='DEMO-HIGHWAY')
  check('Roads department independently receives complaint',road['status']=='registered' and road['authority']['department']=='roads')
  water=await a.report(citizen_id='citizen-c',request_id='TR-WATER',text='Municipal water pipe burst.',location_id='DEMO-HOSPITAL')
  check('Water department independently receives complaint',water['status']=='registered' and water['authority']['department']=='water')
  s=await a.report(citizen_id='citizen-a',request_id='TR-SERVICE',text='Please book a dedicated waste pickup for our wedding hall.',scope_confirmation='private',location_source='manual_pin',lat=12.971,lon=77.59,quantity_kg=100,distance_km=4,service_type='event_waste')
  check('Private request enters central triage',s['status']=='quoted' and s['authority']['department']=='civic_review')
  x=await t.call('route_unmapped_job',kind='service',entity_id=s['service_id'],department='sanitation',officer_department='civic_review',note='Reviewed private waste collection')
  check('Private service routed to sanitation',x['status']=='routed')
  ap=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat();x=await t.call('officer_service_action',service_id=s['service_id'],officer_department='sanitation',ward='UNMAPPED',action='contact',appointment=ap,note='Collection booking')
  x=await t.call('service_accept_schedule',citizen_id='citizen-a',service_id=s['service_id'],payment_timing='after')
  check('Citizen accepts proposed visit',x['status']=='scheduled')
  x=await t.call('job_tracking_command',kind='service',entity_id=s['service_id'],principal='sanitation',ward='UNMAPPED',owner='officer-sanitation-unmapped',action='start',source='simulation')
  check('Scheduled personal service tracking works',x['status']=='sharing')
  check('Other citizen cannot track private service',(await t.call('job_tracking_status',kind='service',entity_id=s['service_id'],role='citizen',principal='citizen-b'))['status']=='denied')
  area=await t.call('neighbourhood_incidents',lat=12.97,lon=77.59,radius_km=3)
  check('Private service never appears on neighbourhood map',all('service_id' not in x and x['incident_id']!=s['service_id'] for x in area['items']))
  return i
with tempfile.TemporaryDirectory() as d:
 db=str(Path(d)/'tracking.db');os.environ['CIVICPULSE_DB']=db
 incident=asyncio.run(suite(db))
 with TestClient(app) as cl:
  for account,dept in [('officer-sanitation','sanitation'),('officer-roads','roads'),('officer-water','water'),('officer-electrical','electrical'),('officer-environment','environment'),('officer-review','civic_review')]:
   login=cl.post('/app/login',json={'role':'officer','account':account,'ward':'all','pin':'1234'})
   check(dept+' all-wards account login',login.status_code==200 and login.json()['principal']==dept)
  login=cl.post('/app/login',json={'role':'officer','account':'officer-sanitation','ward':'UNMAPPED','pin':'1234'})
  check('Unmapped office can sign in',login.status_code==200 and login.json()['ward']=='UNMAPPED')
  g=cl.get('/tracking/civic/'+incident,headers={'X-Demo-Token':'citizen-a'})
  check('Tracking HTTP API works for reporter',g.status_code==200 and g.json()['status']=='resolved')
  g=cl.get('/tracking/civic/'+incident,headers={'X-Demo-Token':'citizen-c'});check('Tracking HTTP denies other citizen',g.json()['status']=='denied')
  g=cl.post('/officer/tracking',headers={'X-Demo-Token':'citizen-a'},json={'kind':'civic','entity_id':incident,'action':'start','source':'simulation'})
  check('Citizens cannot publish vehicle positions',g.status_code==403)
  g=cl.get('/citizen/neighbourhood',headers={'X-Demo-Token':'citizen-c'});check('Citizen local map HTTP API',g.status_code==200 and g.json()['status']=='ok')
  g=cl.get('/health');check('API-only backend health',g.status_code==200 and g.json()['status']=='ok' and cl.get('/app').status_code==404)
p=C.ROOT/'outputs/tracking_authority_results.json';p.write_text(json.dumps({'passed':sum(x['passed'] for x in RESULTS),'failed':sum(not x['passed'] for x in RESULTS),'results':RESULTS},indent=2))
print('SUMMARY',sum(x['passed'] for x in RESULTS),sum(not x['passed'] for x in RESULTS))
if any(not x['passed'] for x in RESULTS):sys.exit(1)
