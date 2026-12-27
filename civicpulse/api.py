"""Local backend API. Explicitly demo-only; no external payment or government adapters."""
from fastapi import FastAPI,Header,HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pathlib import Path
import re
from pydantic import BaseModel,Field
from contextlib import asynccontextmanager
import asyncio,os
from typing import Literal
from urllib.parse import urlsplit
from dotenv import load_dotenv
# Read secrets only on the server; shell environment takes precedence.
load_dotenv(Path(__file__).resolve().parents[1]/'.env',override=False)
from .agents import connect,CivicAgent
from . import core as C
TOKENS={
 'citizen-a':('citizen','citizen-a'),'citizen-b':('citizen','citizen-b'),'citizen-c':('citizen','citizen-c'),
 'officer-sanitation':('officer','sanitation'),'officer-roads':('officer','roads'),'officer-water':('officer','water'),
 'officer-electrical':('officer','electrical'),'officer-environment':('officer','environment'),'officer-review':('officer','civic_review')
}
# Ward-scoped demo officer identities used by the web UI. Legacy test tokens retain department scope.
OFFICER_WARDS={}
for key,(kind,dept) in list(TOKENS.items()):
 if kind=='officer':
  for ward in [loc['ward'] for loc in C.REG['locations']]+['UNMAPPED']:
   token=key+'-'+ward.lower()
   TOKENS[token]=(kind,dept);OFFICER_WARDS[token]=ward
def ward_for(token):return OFFICER_WARDS.get(token)
def role(token,expected):
 principal=TOKENS.get(token)
 if not principal or principal[0]!=expected:raise HTTPException(403,'Demo role token required')
 return principal[1]
@asynccontextmanager
async def lifespan(app):
 # Real periodic event handling. MCP sessions are local child processes.
 async def worker():
  while True:
   await asyncio.sleep(30)
   try:
    async with connect() as c:await CivicAgent(c).monitor()
   except asyncio.CancelledError:raise
   except Exception:pass
 t=asyncio.create_task(worker())
 yield
 t.cancel()
 try:await t
 except asyncio.CancelledError:pass
app=FastAPI(title='CivicPulse Agentic Backend',description='LOCAL DEMO ONLY. Use Swagger UI; API role tokens are fictitious and not production authentication. No real government or payment gateway.',lifespan=lifespan)
def frontend_origins():
 raw=os.getenv('CIVICPULSE_ALLOWED_ORIGINS','http://localhost:5173,http://127.0.0.1:5173')
 origins=[]
 for origin in raw.split(','):
  origin=origin.strip().rstrip('/')
  if not origin:continue
  parts=urlsplit(origin)
  if parts.scheme not in ('http','https') or not parts.hostname or parts.username or parts.password or parts.path or parts.query or parts.fragment or '*' in origin:
   raise ValueError('CIVICPULSE_ALLOWED_ORIGINS must contain exact HTTP(S) origins, not wildcards or paths.')
  origins.append(origin)
 return origins
app.add_middleware(CORSMiddleware,allow_origins=frontend_origins(),allow_credentials=False,allow_methods=['GET','POST','OPTIONS'],allow_headers=['Content-Type','X-Demo-Token'])
@app.get('/health')
async def health():
 return {'status':'ok','service':'civicpulse-backend','demo_only':True}
class Report(BaseModel):
 text:str=Field(default='',max_length=4000);location_id:str|None=None;lat:float|None=None;lon:float|None=None;accuracy_m:float|None=None
 location_source:Literal['photo_exif','device_gps','manual_pin','demo_selected']|None=None;location_label:str|None=Field(default=None,max_length=120)
 image_b64:str|None=Field(default=None,max_length=7_000_000);asset_marker:str|None=Field(default=None,max_length=100);request_id:str|None=Field(default=None,max_length=150)
 scope_confirmation:Literal['public','private']|None=None;visual_confirmation:Literal['waste_heap','road_defect','water_leak','sewage_overflow','electrical_defect','environmental_hazard','public_obstruction']|None=None;confirmed_image_facts:list[str]=Field(default_factory=list,max_length=12);allow_cloud:bool=False;quantity_kg:float|None=None;distance_km:float|None=None;service_type:str|None=None
class Pay(BaseModel):
 service_id:str;approved:bool;outcome:str;transaction_id:str
class Officer(BaseModel):
 incident_id:str;action:str;note:str='';completion_image_b64:str|None=None;acknowledged_review:bool=False
class Dispute(BaseModel):
 incident_id:str;note:str
@app.get('/')
async def root():
 return {'prototype':'CivicPulse','demo_only':True,'docs':'/docs','roles':list(TOKENS),'demo_locations':['DEMO-STREET','DEMO-HIGHWAY','DEMO-HOSPITAL','DEMO-SCHOOL','DEMO-HALL']}
class PhotoLocation(BaseModel):
 image_b64:str=Field(min_length=1,max_length=7_000_000)
class LocationPreview(BaseModel):
 location_id:str|None=None;lat:float|None=None;lon:float|None=None;accuracy_m:float|None=None
 location_source:Literal['device_gps','manual_pin','demo_selected'];location_label:str|None=Field(default=None,max_length=120)
@app.post('/citizen/photo-location')
async def photo_location(req:PhotoLocation,x_demo_token:str=Header(...)):
 role(x_demo_token,'citizen')
 try:
  async with connect() as c:
   image=await c.call('inspect_image',image_b64=req.image_b64)
   if not image.get('gps_exif'):return {'status':'no_photo_gps','quality':image.get('quality')}
   loc=await c.call('resolve_location',image=image,location_source='photo_exif')
   return {'status':'located' if loc.get('ok') else 'no_photo_gps','location':loc,'quality':image.get('quality')}
 except (ValueError,TypeError,RuntimeError,OSError) as e:raise HTTPException(422,'Unable to read the original photo.')
@app.post('/citizen/location/resolve')
async def location_preview(req:LocationPreview,x_demo_token:str=Header(...)):
 role(x_demo_token,'citizen')
 async with connect() as c:
  loc=await c.call('resolve_location',**req.model_dump())
  return {'status':'located' if loc.get('ok') else 'clarify','location':loc,'reason':loc.get('reason')}
@app.post('/citizen/report')
async def submit(req:Report,x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 try:
  async with connect() as c:return await CivicAgent(c).report(citizen_id=citizen,**req.model_dump())
 except (ValueError,TypeError) as e:raise HTTPException(422,str(e))
@app.get('/citizen/status/{incident_id}')
async def status(incident_id:str,x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 async with connect() as c:return await c.call('citizen_status',incident_id=incident_id,citizen_id=citizen)
@app.post('/citizen/pay')
async def pay(req:Pay,x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 async with connect() as c:return await CivicAgent(c).payment(citizen_id=citizen,**req.model_dump())
@app.post('/citizen/dispute')
async def dispute(req:Dispute,x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 async with connect() as c:return await CivicAgent(c).dispute(citizen_id=citizen,**req.model_dump())
@app.get('/officer/queue')
async def queue(x_demo_token:str=Header(...)):
 department=role(x_demo_token,'officer')
 async with connect() as c:return await c.call('officer_queue',department=department,ward=ward_for(x_demo_token))
@app.post('/officer/action')
async def officer(req:Officer,x_demo_token:str=Header(...)):
 dept=role(x_demo_token,'officer')
 async with connect() as c:return await CivicAgent(c).officer(officer_department=dept,ward=ward_for(x_demo_token),**req.model_dump())

class ServiceOfficer(BaseModel):
 service_id:str;action:str;note:str='';appointment:str|None=None;completion_image_b64:str|None=None;acknowledged_review:bool=False
@app.get('/citizen/service/{service_id}')
async def service_status(service_id:str,x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 async with connect() as c:return await c.call('service_status',service_id=service_id,citizen_id=citizen)
@app.post('/officer/service/action')
async def service_action(req:ServiceOfficer,x_demo_token:str=Header(...)):
 dept=role(x_demo_token,'officer')
 async with connect() as c:return await c.call('officer_service_action',officer_department=dept,ward=ward_for(x_demo_token),**req.model_dump())
@app.get('/officer/recommend/{incident_id}')
async def recommendation(incident_id:str,x_demo_token:str=Header(...)):
 dept=role(x_demo_token,'officer')
 async with connect() as c:return await c.call('officer_recommendation',incident_id=incident_id,officer_department=dept,ward=ward_for(x_demo_token))

@app.get('/citizen/context/{context_id}')
async def context_status(context_id:str,x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 async with connect() as c:return await c.call('context_status',context_id=context_id,citizen_id=citizen)

class VerifyReview(BaseModel):
 verification_id:str
 decision:Literal['confirmed_needs_formal_report','not_confirmed','needs_more_evidence']
 note:str=Field(min_length=1,max_length=1000)
@app.get('/citizen/verification/{verification_id}')
async def verification_status(verification_id:str,x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 async with connect() as c:return await c.call('verification_status',verification_id=verification_id,citizen_id=citizen)
@app.get('/officer/verification/queue')
async def verification_queue(x_demo_token:str=Header(...)):
 dept=role(x_demo_token,'officer')
 async with connect() as c:return await c.call('verification_queue',department=dept,ward=ward_for(x_demo_token))
@app.post('/officer/verification/review')
async def verification_review(req:VerifyReview,x_demo_token:str=Header(...)):
 dept=role(x_demo_token,'officer')
 async with connect() as c:return await c.call('review_verification',department=dept,ward=ward_for(x_demo_token),**req.model_dump())

class TrackingCommand(BaseModel):
 kind:Literal['civic','service']
 entity_id:str=Field(min_length=1,max_length=150)
 action:Literal['start','update','advance','stop']
 source:Literal['device_gps','simulation']|None=None
 session_id:str|None=None
 lat:float|None=None
 lon:float|None=None
 accuracy_m:float|None=None
@app.get('/tracking/{kind}/{entity_id}')
async def tracking_status(kind:Literal['civic','service'],entity_id:str,x_demo_token:str=Header(...)):
 principal=TOKENS.get(x_demo_token)
 if not principal:raise HTTPException(403,'Demo role token required')
 async with connect() as c:return await c.call('job_tracking_status',kind=kind,entity_id=entity_id,role=principal[0],principal=principal[1],ward=ward_for(x_demo_token))
@app.post('/officer/tracking')
async def tracking_command(req:TrackingCommand,x_demo_token:str=Header(...)):
 dept=role(x_demo_token,'officer')
 async with connect() as c:return await c.call('job_tracking_command',principal=dept,owner=x_demo_token,ward=ward_for(x_demo_token),**req.model_dump())
@app.get('/citizen/neighbourhood')
async def neighbourhood(lat:float|None=None,lon:float|None=None,radius_km:float=5,x_demo_token:str=Header(...)):
 role(x_demo_token,'citizen')
 async with connect() as c:return await c.call('neighbourhood_incidents',lat=lat,lon=lon,radius_km=radius_km)
class RouteJob(BaseModel):
 kind:Literal['civic','service']
 entity_id:str=Field(min_length=1,max_length=150)
 department:Literal['sanitation','roads','water','electrical','environment','civic_review']
 note:str=Field(min_length=1,max_length=1000)
@app.post('/officer/route')
async def route_job(req:RouteJob,x_demo_token:str=Header(...)):
 dept=role(x_demo_token,'officer')
 async with connect() as c:return await c.call('route_unmapped_job',officer_department=dept,ward=ward_for(x_demo_token),**req.model_dump())

@app.get('/app/config')
async def web_config():
 return {'demo':True,'llm_mode':os.getenv('CIVICPULSE_LLM_MODE','offline'),'locations':C.REG['locations'],'gps_accuracy_limit_m':C.REG['duplicate']['gps_accuracy_limit_m'],'departments':['sanitation','roads','water','electrical','environment','civic_review']}
class Login(BaseModel):
 role:Literal['citizen','officer']
 account:str
 ward:str|None=None
 pin:str
@app.post('/app/login')
async def web_login(req:Login):
 # Intentionally fictional accounts and common PIN for local demo, not production auth.
 if req.pin!='1234':raise HTTPException(403,'Invalid demo PIN')
 if req.role=='citizen':
  token=req.account
 elif req.ward=='all':
  token=req.account
 else:
  token=req.account+'-'+(req.ward or '').lower()
 if token not in TOKENS or TOKENS[token][0]!=req.role:raise HTTPException(403,'Invalid demo account')
 return {'token':token,'role':req.role,'principal':TOKENS[token][1],'ward':ward_for(token),'demo':True}
@app.get('/app/me')
async def web_me(x_demo_token:str=Header(...)):
 if x_demo_token not in TOKENS:raise HTTPException(403,'Invalid demo session')
 kind,principal=TOKENS[x_demo_token];ward=ward_for(x_demo_token)
 return {'role':kind,'principal':principal,'ward':ward,'demo':True}
@app.get('/citizen/history')
async def history(x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 async with connect() as c:return await c.call('citizen_history',citizen_id=citizen)
class ScheduleAccept(BaseModel):
 service_id:str
 payment_timing:Literal['before','after']
@app.post('/citizen/service/accept')
async def accept_schedule(req:ScheduleAccept,x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 async with connect() as c:return await c.call('service_accept_schedule',citizen_id=citizen,**req.model_dump())
class Feedback(BaseModel):
 kind:Literal['civic','service']
 entity_id:str
 stars:int=Field(ge=1,le=5)
 review:str=Field(default='',max_length=1000)
 acknowledged:bool=False
@app.post('/citizen/feedback')
async def feedback(req:Feedback,x_demo_token:str=Header(...)):
 citizen=role(x_demo_token,'citizen')
 async with connect() as c:return await c.call('submit_feedback',citizen_id=citizen,**req.model_dump())
@app.get('/officer/feedback')
async def authority_feedback(x_demo_token:str=Header(...)):
 dept=role(x_demo_token,'officer')
 async with connect() as c:return await c.call('officer_feedback',department=dept,ward=ward_for(x_demo_token))
@app.get('/evidence/{kind}/{entity_id}/{slot}')
async def evidence(kind:str,entity_id:str,slot:str,x_demo_token:str=Header(...)):
 if x_demo_token not in TOKENS:raise HTTPException(403,'Invalid demo session')
 who,principal=TOKENS[x_demo_token]
 async with connect() as c:r=await c.call('evidence_access',kind=kind,entity_id=entity_id,slot=slot,principal=principal,role=who,ward=ward_for(x_demo_token))
 if r.get('status')!='ok':raise HTTPException(404,'Evidence unavailable or unauthorized')
 name=r['file']
 if not re.fullmatch(r'[a-f0-9]{64}\.png',name):raise HTTPException(404,'Invalid evidence reference')
 file=Path(os.getenv('CIVICPULSE_DB',str(C.ROOT/'runtime/civicpulse.db'))).parent/'uploads'/name
 if not file.is_file():raise HTTPException(404,'Evidence unavailable')
 return FileResponse(file,media_type='image/png',headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
