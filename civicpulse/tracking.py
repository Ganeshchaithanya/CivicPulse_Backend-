"""Local demo-only job telemetry and scoped neighbourhood visibility.
No background location collection or external notification/payment service.
"""
from . import core as C, db as D
import json, math
from datetime import timedelta

ACTIVE={'civic':{'assigned','in_progress'},'service':{'scheduled','in_progress'}}
STALE_SECONDS=90
def record(db,kind,entity_id):
 if kind=='civic':return D.get_incident(db,entity_id)
 if kind=='service':
  row=db.execute('SELECT data FROM services WHERE id=?',(entity_id,)).fetchone()
  return json.loads(row['data']) if row else None
 return None

def authorized(r,kind,role,principal,ward):
 if not r:return False
 if role=='officer':return r['authority']['department']==principal and (ward is None or r['authority']['ward']==ward)
 if role=='citizen':return principal in r.get('reporter_ids',[]) if kind=='civic' else principal==r.get('citizen_id')
 return False

def current(db,kind,entity_id):
 row=db.execute('SELECT data FROM job_tracking WHERE kind=? AND entity_id=?',(kind,entity_id)).fetchone()
 return json.loads(row['data']) if row else None

def save(db,kind,entity_id,x):
 db.execute('INSERT INTO job_tracking VALUES(?,?,?) ON CONFLICT(kind,entity_id) DO UPDATE SET data=excluded.data',(kind,entity_id,C.dumps(x)))

def expired(x):
 return (C.utc(C.now())-C.utc(x['updated_at'])).total_seconds()>STALE_SECONDS

def stop(db,kind,entity_id):
 db.execute('DELETE FROM job_tracking WHERE kind=? AND entity_id=?',(kind,entity_id))

def prune(db):
 for row in db.execute('SELECT kind,entity_id,data FROM job_tracking').fetchall():
  r=record(db,row['kind'],row['entity_id']);x=json.loads(row['data'])
  if not r or r['status'] not in ACTIVE.get(row['kind'],set()) or expired(x):stop(db,row['kind'],row['entity_id'])

def public_job(r,kind,x):
 loc=r.get('location') or {}
 result={'status':r['status'],'kind':kind,'entity_id':r.get('incident_id') or r.get('service_id'),'authority':r['authority'],'location':{k:loc.get(k) for k in ('lat','lon','source','location_label','jurisdiction_status','id','ward')},'work_order_id':r.get('work_order_id') or r.get('vehicle',{}).get('id'),'updated_at':r.get('updated_at',r.get('created_at')),'tracking':{'state':'inactive'},'actions':r.get('actions',[]),'created_at':r.get('created_at'),'resolved_at':r.get('resolved_at'),'appointment':r.get('appointment'),'contact_note':r.get('contact_note'),'demo':True}
 if x and r['status'] in ACTIVE.get(kind,set()) and not expired(x):
  t={k:x.get(k) for k in ('source','lat','lon','accuracy_m','updated_at','step')}
  t['state']='awaiting_fix' if x.get('lat') is None else ('simulated' if x['source']=='simulation' else 'live_device')
  if x.get('lat') is not None and C.valid_coordinates(loc.get('lat'),loc.get('lon')):
   t['straight_line_distance_m']=round(C.haversine(x['lat'],x['lon'],loc['lat'],loc['lon']))
  result['tracking']=t
 return result

def get_tracking(kind,entity_id,role,principal,ward=None):
 with D.open_db() as db:
  r=record(db,kind,entity_id)
  if not authorized(r,kind,role,principal,ward):return {'status':'denied'}
  return public_job(r,kind,current(db,kind,entity_id))

def command(kind,entity_id,principal,ward,owner,action,source=None,session_id=None,lat=None,lon=None,accuracy_m=None):
 with D.open_db() as db:
  db.execute('BEGIN IMMEDIATE')
  r=record(db,kind,entity_id)
  if not authorized(r,kind,'officer',principal,ward):return {'status':'denied'}
  x=current(db,kind,entity_id)
  if action=='stop':
   if x and (x['owner']!=owner or x['session_id']!=session_id):return {'status':'denied','reason':'Only the sharing session may stop telemetry.'}
   stop(db,kind,entity_id);return {'status':'stopped','tracking':{'state':'inactive'}}
  if r['status'] not in ACTIVE.get(kind,set()):return {'status':'blocked','reason':'Assign the complaint or schedule the service before sharing; completed work cannot be tracked.'}
  loc=r.get('location') or {}
  if not C.valid_coordinates(loc.get('lat'),loc.get('lon')):return {'status':'blocked','reason':'No confirmed job destination.'}
  if action=='start':
   if source not in ('device_gps','simulation'):return {'status':'blocked','reason':'Choose a tracking source.'}
   if x and not expired(x):return {'status':'blocked','reason':'Another sharing session is active; stop it or wait for it to expire.'}
   x={'owner':owner,'source':source,'session_id':C.uid('TRACK'),'lat':None,'lon':None,'accuracy_m':None,'step':0,'updated_at':C.now()}
  elif not x or expired(x) or x['owner']!=owner or x['session_id']!=session_id:return {'status':'blocked','reason':'Sharing session expired or is not owned by this account.'}
  if action=='update':
   if x['source']!='device_gps' or not C.valid_coordinates(lat,lon) or accuracy_m is None or not math.isfinite(accuracy_m) or not 0<=accuracy_m<=200:return {'status':'blocked','reason':'Valid device GPS and accuracy within 200 m required.'}
   x.update(lat=lat,lon=lon,accuracy_m=accuracy_m)
  elif action=='advance':
   if x['source']!='simulation':return {'status':'blocked','reason':'Simulation cannot overwrite real GPS.'}
   x['step']=min(10,x['step']+1)
  elif action!='start':return {'status':'blocked','reason':'Unknown tracking action.'}
  if x['source']=='simulation':
   # A labelled geometric demonstration, not a road route, device reading or ETA.
   f=1-x['step']/10
   x['lat']=max(-90,min(90,loc['lat']+0.0050*f));x['lon']=((loc['lon']+0.0040*f+180)%360)-180
  x['updated_at']=C.now();save(db,kind,entity_id,x)
  return {'status':'sharing','session_id':x['session_id'],**{k:v for k,v in public_job(r,kind,x).items() if k!='status'}}

def neighbourhood(lat=None,lon=None,radius_km=5):
 """Only approximate PUBLIC civic incident coordinates and status, never citizen/location history or personal services."""
 if (lat is None)!=(lon is None) or (lat is not None and not C.valid_coordinates(lat,lon)) or not math.isfinite(radius_km) or not 1<=radius_km<=25:return {'status':'blocked','reason':'Select valid area and radius (1–25 km).'}
 with D.open_db() as db:
  items=[]
  for r in D.all_incidents(db):
   if r['status'] in ('closed',):continue
   if not C.valid_coordinates(r.get('lat'),r.get('lon')):continue
   # Grid to ~1km and filter using the same coarse grid; do not reveal exact location even via repeated queries.
   la,lo=round(r['lat'],2),round(r['lon'],2)
   if lat is not None and C.haversine(lat,lon,la,lo)>radius_km*1000:continue
   items.append({'incident_id':r['incident_id'],'domain':r['domain'],'status':r['status'],'priority':r['priority'],'unique_reporter_count':r['unique_reporter_count'],'authority':r['authority']['office'],'lat':la,'lon':lo,'location_precision':'approximate_1km','updated_at':r.get('updated_at',r['created_at']),'is_demo_zone':r.get('location',{}).get('is_demo_zone',True)})
  items.sort(key=lambda x:(C.PRIORITY.get(x['priority'],99),x['status']=='resolved',x['incident_id']))
  return {'status':'ok','items':items[:100],'total':len(items),'demo':True,'approximate':True}
