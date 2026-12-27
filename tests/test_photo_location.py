"""EXIF/device/manual provenance checks, real MCP + local SQLite; synthetic images only."""
import sys,os,io,base64,asyncio,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from civicpulse import core as C
from civicpulse.agents import connect,CivicAgent
from PIL import Image,TiffImagePlugin
from test_end_to_end import picture
from fastapi.testclient import TestClient
from civicpulse.api import app
os.environ['CIVICPULSE_LLM_MODE']='offline'
checks=[]
def check(name,ok):
 checks.append({'name':name,'passed':bool(ok)})
 print('PASS' if ok else 'FAIL',name,flush=True)
def tagged(lat,lon,ref=None):
 im=Image.open(io.BytesIO(base64.b64decode(picture())))
 def dms(val):
  val=abs(val);d=int(val);m=int((val-d)*60);sec=(val-d-m/60)*3600
  return (TiffImagePlugin.IFDRational(d),TiffImagePlugin.IFDRational(m),TiffImagePlugin.IFDRational(round(sec*10000),10000))
 exif=Image.Exif();exif[34853]={1:ref or ('N' if lat>=0 else 'S'),2:dms(lat),3:'E' if lon>=0 else 'W',4:dms(lon)}
 file=io.BytesIO();im.save(file,format='JPEG',exif=exif);return base64.b64encode(file.getvalue()).decode()
real=tagged(12.97,77.59);seed=C.REG['locations'][0];seeded=tagged(seed['lat'],seed['lon'])
info=C.image_info(real)
check('Read genuine JPEG GPS EXIF',info['gps_exif'] is not None and abs(info['gps_exif'][0]-12.97)<1e-6 and abs(info['gps_exif'][1]-77.59)<1e-6)
check('Southern and western signs',all(x<0 for x in C.image_info(tagged(-12.3,-77.4))['gps_exif']))
check('Invalid hemisphere rejected',C.image_info(tagged(12.97,77.59,'X'))['gps_exif'] is None)
check('Untagged file has no EXIF',C.image_info(picture())['gps_exif'] is None)
loc=C.geo_resolve(image=info)
check('Photo automatically resolves actual coordinates',loc['ok'] and loc['source']=='photo_exif' and loc['jurisdiction_status']=='pending_verification' and not loc['capture_verified'])
check('Selected GPS cannot overwrite photo',not C.geo_resolve(lat=13,lon=77.6,image=info,location_source='manual_pin')['ok'])
check('Fake EXIF source rejected',not C.geo_resolve(lat=12.97,lon=77.59,location_source='photo_exif')['ok'])
check('Seeded EXIF auto resolves without manual input',C.geo_resolve(image=C.image_info(seeded))['id']==seed['id'])
check('Accurate device GPS fallback',C.geo_resolve(lat=12.97,lon=77.59,accuracy_m=20,location_source='device_gps')['source']=='device_gps')
check('Device GPS requires accuracy',not C.geo_resolve(lat=12.97,lon=77.59,location_source='device_gps')['ok'])
check('Poor GPS falls back to manual',not C.geo_resolve(lat=12.97,lon=77.59,accuracy_m=10000,location_source='device_gps')['ok'])
check('Manual pin supported',C.geo_resolve(lat=12.97,lon=77.59,location_source='manual_pin',location_label='Test landmark')['location_label']=='Test landmark')
check('Bad coordinates blocked',not C.geo_resolve(lat=91,lon=77.59,location_source='manual_pin')['ok'])
check('No photo GPS/no location requests fallback',not C.geo_resolve(image=C.image_info(picture()))['ok'])
check('Legacy unverified GPS not assigned',not C.geo_resolve(lat=12.97,lon=77.59)['ok'])
check('No fictitious real jurisdiction',C.authority('garbage',loc)['department']=='civic_review' and not C.authority('garbage',loc)['verified_demo_registry'])
check('Actual road class unknown',loc['road_class']=='unknown')
async def suite(db):
 async with connect(db) as t:
  a=CivicAgent(t)
  kw={'text':'A large heap of garbage on the public street.','image_b64':real,'scope_confirmation':'public','location_source':'photo_exif'}
  r=await a.report(citizen_id='citizen-a',request_id='LOC-1',**kw)
  check('EXIF-only public report commits',r.get('status')=='registered' and r.get('authority',{}).get('department')=='civic_review')
  r2=await a.report(citizen_id='citizen-b',request_id='LOC-2',**kw)
  check('EXIF duplicate merges across citizens',r2.get('status')=='merged' and r2.get('unique_reporter_count')==2)
  queue=await t.call('officer_queue',department='civic_review')
  check('Unmapped report routed to central review',any(i['location']['jurisdiction_status']=='pending_verification' for i in queue['incidents']))
  check('Unmapped report not routed to sanitation',not (await t.call('officer_queue',department='sanitation'))['incidents'])
  d=await a.report(citizen_id='citizen-a',request_id='LOC-3',text='A pothole on public road.',lat=12.971,lon=77.59,accuracy_m=18,location_source='device_gps')
  check('Device GPS report commits',d.get('status')=='registered')
  m=await a.report(citizen_id='citizen-a',request_id='LOC-4',text='Water leaking on public road.',lat=12.972,lon=77.59,location_source='manual_pin')
  check('Manual map report commits',m.get('status')=='registered')
  p=await a.report(citizen_id='citizen-a',request_id='LOC-5',text='Please book a dedicated waste pickup for our wedding hall.',image_b64=real,location_source='photo_exif',scope_confirmation='private',quantity_kg=150,distance_km=8,service_type='event_waste')
  check('EXIF private service produces demo quote',p.get('status')=='quoted' and p.get('authority',{}).get('department')=='civic_review')
  s=await a.report(citizen_id='citizen-a',request_id='LOC-6',text='A pothole on public road.',image_b64=seeded,location_source='photo_exif')
  check('Seeded photo assigns demo authority',s.get('status')=='registered' and s.get('authority',{}).get('verified_demo_registry'))
  b=await a.report(citizen_id='citizen-a',request_id='LOC-7',**{**kw,'lat':13.2,'lon':77.59})
  check('Commit path blocks conflicting coordinates',b.get('status')=='clarify')
with tempfile.TemporaryDirectory() as d:
 db=str(Path(d)/'location.db');os.environ['CIVICPULSE_DB']=db
 asyncio.run(suite(db))
 with TestClient(app) as client:
  headers={'X-Demo-Token':'citizen-c'}
  r=client.post('/citizen/photo-location',json={'image_b64':real},headers=headers)
  check('Authenticated photo metadata preview API',r.status_code==200 and r.json().get('status')=='located')
  r=client.post('/citizen/photo-location',json={'image_b64':picture()},headers=headers)
  check('Untagged photo preview fallback',r.status_code==200 and r.json().get('status')=='no_photo_gps')
  r=client.post('/citizen/photo-location',json={'image_b64':real},headers={'X-Demo-Token':'officer-roads'})
  check('Officer cannot access citizen intake endpoint',r.status_code==403)
  r=client.post('/citizen/location/resolve',json={'lat':12.97,'lon':77.59,'location_source':'manual_pin'},headers=headers)
  check('Map pin preview API',r.status_code==200 and r.json().get('status')=='located')
  r=client.get('/citizen/history',headers=headers)
  check('Preview does not create citizen application',r.status_code==200 and not r.json()['items'])
result={'passed':sum(c['passed'] for c in checks),'failed':sum(not c['passed'] for c in checks),'tests':checks}
(C.ROOT/'outputs/photo_location_results.json').write_text(json.dumps(result,indent=2))
print('SUMMARY',result['passed'],result['failed'])
if result['failed']:sys.exit(1)
