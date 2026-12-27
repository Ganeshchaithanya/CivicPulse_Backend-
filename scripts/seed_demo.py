"""Optional fictional demonstration seed using actual agents and synthetic test evidence.
No image represents a real complaint; no real government notifications or fleet.
"""
import asyncio,sys,os,io,base64
from pathlib import Path
from PIL import Image,ImageDraw
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/'.env',override=False)
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from civicpulse.agents import connect,CivicAgent
def sample_photo():
 im=Image.new('RGB',(320,224),'#91a7ad');d=ImageDraw.Draw(im)
 d.rectangle((0,100,320,224),fill='#615c52');d.rectangle((0,0,150,93),fill='#b2b6a8')
 for x,y,c in [(30,145,'#dedac7'),(77,166,'#b79a73'),(124,130,'#c5c1b7'),(170,154,'#92a080'),(205,119,'#d3b58c')]:
  d.ellipse((x,y,x+62,y+38),fill=c,outline='#554d42',width=3)
 b=io.BytesIO();im.save(b,format='PNG');return base64.b64encode(b.getvalue()).decode()
async def seed(c):
 agent=CivicAgent(c);photo=sample_photo()
 cases=[
  ('citizen-a','A large heap of garbage is accumulating on the public street near market bin A. We have been complaining for six months.','DEMO-STREET','SEED8-G1','public',{'asset_marker':'market-bin-A','image_b64':photo}),
  ('citizen-b','A large heap of garbage is accumulating on the public street near market bin A. We have been complaining for six months.','DEMO-STREET','SEED8-G2','public',{'asset_marker':'market-bin-A','image_b64':photo}),
  ('citizen-a','A pothole is on the public highway.','DEMO-HIGHWAY','SEED8-R1','public',{'asset_marker':'highway-segment-A'}),
  ('citizen-c','Municipal water pipe burst.','DEMO-HOSPITAL','SEED8-W1','public',{}),
  ('citizen-b','Streetlights are not working on the public street.','DEMO-SCHOOL','SEED8-E1','public',{}),
  ('citizen-c','A fallen tree is blocking the public road.','DEMO-STREET','SEED8-ENV1','public',{}),
  ('citizen-a','Please book a dedicated waste pickup for our wedding hall after the event.','DEMO-HALL','SEED8-S1','private',{'quantity_kg':150,'distance_km':8,'service_type':'event_waste'}),
  ('citizen-a','Garbage has accumulated on the public street.','', 'SEED8-U1','public',{'location_source':'manual_pin','lat':12.975,'lon':77.592,'location_label':'Fictional sample location','asset_marker':'fictional-fixture-1'}),
 ]
 results={}
 for citizen,text,loc,rid,scope,extra in cases:
  r=await agent.report(citizen_id=citizen,text=text,location_id=loc or None,request_id=rid,scope_confirmation=scope,**extra);results[rid]=r;print(rid,r.get('status'),r.get('incident_id') or r.get('service_id') or r.get('reason'),flush=True)
  if rid=='SEED8-G1' and r.get('status')=='registered':
   await c.call('officer_action',incident_id=r['incident_id'],officer_department='sanitation',ward='DEMO-01',action='assign',note='Demo waste collection crew allocated')
 return results,photo
async def main():
 os.environ['CIVICPULSE_LLM_MODE']='offline'
 async with connect() as c:await seed(c)
if __name__=='__main__':asyncio.run(main())
