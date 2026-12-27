"""Actual MCP server (stdio). Use only through the local trusted agent process.
The demo registry and server-side transaction checks guard state mutations."""
from __future__ import annotations
try:
 from mcp.server.fastmcp import FastMCP
except ModuleNotFoundError:
 from mcp.server.mcpserver import MCPServer as FastMCP
from . import core as C
from . import db as D
from . import tracking as T
from datetime import timedelta
import json,os,base64,io,math
from pathlib import Path
from PIL import Image,ImageOps
mcp=FastMCP('CivicPulse Skill Tools',instructions='Demo-only local tools. Never notify real government or charge money.',log_level='ERROR')
D.init()

@mcp.tool()
def context_start(citizen_id:str,input_snapshot:dict)->dict:
 """Create a durable shared, immutable intake record. Only trusted local agents call this."""
 context_id=C.uid('CTX');state={'input':input_snapshot,'status':'processing','latest':{}}
 with D.open_db() as d:
  d.execute('INSERT INTO case_contexts VALUES(?,?,?,?)',(context_id,citizen_id,0,C.dumps(state)))
  d.execute('INSERT INTO context_versions VALUES(?,?,?,?,?)',(context_id,0,'intake_input',C.dumps(input_snapshot),C.now()))
 return {'context_id':context_id,'revision':0,'state':state}
@mcp.tool()
def context_read(context_id:str,citizen_id:str)->dict:
 with D.open_db() as d:
  row=d.execute('SELECT revision,state FROM case_contexts WHERE id=? AND citizen_id=?',(context_id,citizen_id)).fetchone()
  if not row:return {'status':'denied'}
  return {'context_id':context_id,'revision':row['revision'],'state':json.loads(row['state'])}
@mcp.tool()
def context_append(context_id:str,citizen_id:str,expected_revision:int,stage:str,value:dict)->dict:
 """Optimistic concurrency protects shared context; append-only history records every revision."""
 allowed={'image','vision','keywords','intake','location','report','dispatch','authority','candidates','duplicates','previous','accountability','risk','plan','policy_check','blind_reading','final_audit','evaluation','retry','quote_preview','quote','verification','outcome'}
 if stage not in allowed:return {'status':'blocked','reason':'Unknown context stage'}
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  row=d.execute('SELECT revision,state FROM case_contexts WHERE id=? AND citizen_id=?',(context_id,citizen_id)).fetchone()
  if not row:return {'status':'denied'}
  if row['revision']!=expected_revision:return {'status':'conflict','revision':row['revision']}
  state=json.loads(row['state'])
  if state['status']!='processing':return {'status':'blocked','reason':'Context already finalized'}
  if stage=='blind_reading':
   if 'blind_reading' in state['latest'] or value.get('input_fingerprint')!=state['input'].get('fingerprint'):return {'status':'blocked','reason':'Blind reading is immutable or fingerprint mismatches'}
   latest=state['latest']
   if not ((latest.get('plan') and latest.get('policy_check',{}).get('decision')=='PASS') or latest.get('quote_preview',{}).get('status')=='quoted'):return {'status':'blocked','reason':'Blind evaluation must follow a policy-ready proposal'}
  state['latest'][stage]=value
  if stage=='outcome':state['status']=value.get('status','review')
  rev=row['revision']+1
  d.execute('UPDATE case_contexts SET revision=?,state=? WHERE id=?',(rev,C.dumps(state),context_id))
  d.execute('INSERT INTO context_versions VALUES(?,?,?,?,?)',(context_id,rev,stage,C.dumps(value),C.now()))
  return {'context_id':context_id,'revision':rev,'state':state}
@mcp.tool()
def context_status(context_id:str,citizen_id:str)->dict:
 """Public-safe stage timeline for the owning citizen; no other citizen descriptions."""
 with D.open_db() as d:
  row=d.execute('SELECT revision,state FROM case_contexts WHERE id=? AND citizen_id=?',(context_id,citizen_id)).fetchone()
  if not row:return {'status':'denied'}
  state=json.loads(row['state']);latest=state['latest'];result=latest.get('outcome',{})
  return {'context_id':context_id,'revision':row['revision'],'status':state['status'],'incident_id':result.get('incident_id'),'verification_id':result.get('verification_id'),'stages':[{'revision':r['revision'],'stage':r['stage'],'timestamp':r['created_at']} for r in d.execute('SELECT revision,stage,created_at FROM context_versions WHERE context_id=? ORDER BY revision',(context_id,))]}
@mcp.tool()
def lookup_submission(report_id:str,citizen_id:str,text:str,fingerprint:str|None=None)->dict:
 with D.open_db() as d:
  row=d.execute('SELECT citizen_id,result,data FROM reports WHERE id=?',(report_id,)).fetchone()
  if not row:
   vr=d.execute('SELECT citizen_id,data FROM verification_cases WHERE request_id=?',(report_id,)).fetchone()
   if not vr:return {'found':False}
   rec=json.loads(vr['data'])
   if vr['citizen_id']!=citizen_id or rec['fingerprint']!=fingerprint:return {'found':True,'status':'blocked','reason':'Idempotency collision'}
   return {'found':True,'status':'urgent_verification','verification_id':rec['verification_id'],'verification_status':rec['status'],'potential_priority':'P0','confidence':'unverified','idempotent':True,'context_id':rec['context_id']}
  if row['citizen_id']!=citizen_id or (json.loads(row['data']).get('fingerprint')!=fingerprint if fingerprint and json.loads(row['data']).get('fingerprint') else json.loads(row['data']).get('raw_text',json.loads(row['data']).get('text'))!=text):
   return {'found':True,'status':'blocked','reason':'Idempotency collision'}
  return {'found':True,**json.loads(row['result']),'idempotent':True}
@mcp.tool()
def citizen_status(incident_id:str,citizen_id:str)->dict:
 with D.open_db() as d:
  r=D.get_incident(d,incident_id)
  if not r or citizen_id not in r['reporter_ids']:return {'status':'denied'}
  return {k:r[k] for k in ('incident_id','domain','status','priority','severity','authority','created_at','deadline_at','unique_reporter_count','report_count')}
@mcp.tool()
def officer_queue(department:str,ward:str|None=None)->dict:
 with D.open_db() as d:
  items=[]
  for r in D.all_incidents(d):
   if r['authority']['department']==department and (ward is None or r['authority']['ward']==ward):
    r['reports']=[{'report_id':x['id'],'reporter':x['citizen_id'],'text':json.loads(x['data']).get('text'),'has_image':bool(json.loads(x['data']).get('private_evidence_file'))} for x in d.execute('SELECT id,citizen_id,data FROM reports WHERE incident_id=?',(r['incident_id'],))]
    r['evidence_file_count']=sum(1 for x in r['reports'] if x['has_image']);r.pop('reporter_ids',None);r.pop('image',None)
    items.append(r)
  return {'incidents':sorted(items,key=lambda r:C.PRIORITY[r['priority']]),'services':[json.loads(x[0]) for x in d.execute('SELECT data FROM services') if json.loads(x[0])['authority']['department']==department and (ward is None or json.loads(x[0])['authority']['ward']==ward)]}
@mcp.tool()
def record_trace(entity_id:str,trace:list[dict])->dict:
 with D.open_db() as d:
  D.event(d,'agent_execution_trace',entity_id,{'trace':trace})
 return {'status':'recorded'}
@mcp.tool()
def inspect_image(image_b64:str|None=None)->dict:
 return C.image_info(image_b64) or {'available':False}
@mcp.tool()
def resolve_location(location_id:str|None=None,lat:float|None=None,lon:float|None=None,accuracy_m:float|None=None,image:dict|None=None,location_source:str|None=None,location_label:str|None=None)->dict:
 return C.geo_resolve(location_id,lat,lon,accuracy_m,image,location_source,location_label)
@mcp.tool()
def authority_lookup(domain:str,location:dict)->dict:
 return C.authority(domain,location)
@mcp.tool()
def search_incidents(report:dict)->dict:
 with D.open_db() as db:
  candidates=[r for r in D.all_incidents(db) if r['domain']==report['domain'] and C.haversine(r['lat'],r['lon'],report['lat'],report['lon'])<=C.REG['duplicate']['radius_m']]
 return {'candidates':candidates}
@mcp.tool()
def compare_evidence(report:dict,candidate:dict)->dict:
 return C.compare(report,candidate)
@mcp.tool()
def get_incident(incident_id:str)->dict:
 with D.open_db() as d:return D.get_incident(d,incident_id) or {'error':'not_found'}
@mcp.tool()
def accountability_check(incident_id:str|None=None)->dict:
 with D.open_db() as d:return D.history(D.get_incident(d,incident_id) if incident_id else None)
@mcp.tool()
def assess_risk(domain:str,text:str,location:dict,previous:dict|None=None,overdue:bool=False,semantic_facts:list[str]|None=None)->dict:
 return C.risk(domain,text,location,previous,overdue,semantic_facts)
@mcp.tool()
def independently_evaluate(text:str,plan:dict,location:dict,duplicate_options:list[dict],previous:dict|None=None,overdue:bool=False,semantic_facts:list[str]|None=None)->dict:
 return C.critique(text,plan,location,duplicate_options,previous,overdue,semantic_facts)
def evidence_store(image_b64,expected):
 if not image_b64:return None
 info=C.image_info(image_b64)
 if not expected or info['sha256']!=expected['sha256']:raise ValueError('Image hash mismatch')
 folder=Path(os.getenv('CIVICPULSE_DB',str(C.ROOT/'runtime/civicpulse.db'))).parent/'uploads';folder.mkdir(exist_ok=True)
 path=folder/(info['sha256']+'.png')
 if not path.exists():
  with Image.open(io.BytesIO(base64.b64decode(image_b64))) as im:
   # Preserve image pixels in sanitized PNG, stripping GPS/EXIF. Only server-local path.
   ImageOps.exif_transpose(im).convert('RGB').save(path,format='PNG')
 return str(path.name)

@mcp.tool()
def analyze_keywords(text:str)->dict:
 """Extract affirmative domain, impact, duration, complaint-history and hazard phrases."""
 return C.S.keyword_evidence(text)

@mcp.tool()
def queue_verification(context_id:str,citizen_id:str,reason:str,image_b64:str|None=None)->dict:
 """Persist possible immediate hazards requiring a human check. Never creates an incident."""
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  row=d.execute('SELECT state FROM case_contexts WHERE id=? AND citizen_id=?',(context_id,citizen_id)).fetchone()
  if not row:return {'status':'denied'}
  state=json.loads(row['state']);raw=state['input'];latest=state['latest']
  if state['status']!='processing':return {'status':'blocked'}
  tags=set(C.S.keyword_evidence(raw['text'])['possible_hazard_tags'])
  readings=[latest.get('intake',{}).get('reading') or {},latest.get('blind_reading',{}).get('reading') or {}]
  model_hazard=False
  for r in readings:
   tags.update(x['tag'] for x in r.get('facts',[]) if x['tag'] in C.S.HAZARDS)
   model_hazard|=r.get('intent')=='emergency'
  if not tags and not model_hazard:return {'status':'blocked','reason':'No possible hazard signal in shared evidence'}
  old=d.execute('SELECT citizen_id,data FROM verification_cases WHERE request_id=?',(raw['report_id'],)).fetchone()
  if old:
   rec=json.loads(old['data'])
   if old['citizen_id']!=citizen_id or rec['fingerprint']!=raw['fingerprint']:return {'status':'blocked','reason':'Idempotency collision'}
   return {'status':'urgent_verification','verification_id':rec['verification_id'],'potential_priority':'P0','confidence':'unverified','idempotent':True}
  if d.execute('SELECT 1 FROM reports WHERE id=?',(raw['report_id'],)).fetchone() or d.execute('SELECT 1 FROM services WHERE id=?',(raw['report_id'],)).fetchone():return {'status':'blocked','reason':'Request already committed'}
  image=latest.get('image');loc=C.geo_resolve(raw.get('location_id'),raw.get('lat'),raw.get('lon'),raw.get('accuracy_m'),image,raw.get('location_source'),raw.get('location_label'))
  domains=C.S.domains(raw['text']);domain=domains[0] if len(domains)==1 else next((r['domain'] for r in readings if r.get('domain') in C.REG['domain_agents']),None)
  auth=C.authority(domain,loc) if domain in C.REG['domain_agents'] and loc.get('ok') else {'department':'civic_review','authority_id':'DEMO-VERIFICATION-REVIEW'}
  file=None
  if image_b64 and image and image.get('sha256'):
   try:
    if C.hashlib.sha256(image_b64.encode()).hexdigest()==raw.get('image_digest'):file=evidence_store(image_b64,image)
   except (ValueError,TypeError,OSError):pass
  vid=C.uid('VER');rec={'verification_id':vid,'context_id':context_id,'request_id':raw['report_id'],'fingerprint':raw['fingerprint'],'status':'awaiting_verification','potential_priority':'P0','potential_severity':'critical','confidence':'unverified','hazard_tags':sorted(tags),'domain_advisory':domain,'authority':auth,'location':loc if loc.get('ok') else None,'reason':reason,'citizen_text':raw['text'],'image_file':file,'created_at':C.now(),'demo':True}
  d.execute('INSERT INTO verification_cases VALUES(?,?,?,?,?)',(vid,context_id,raw['report_id'],citizen_id,C.dumps(rec)))
  D.event(d,'hazard_verification_queued',vid,{'potential_priority':'P0','confidence':'unverified'})
  D.notify(d,auth['authority_id'],{'verification_id':vid,'type':'urgent_verification','potential_priority':'P0','note':'Demo-only, requires human verification'})
  return {'status':'urgent_verification','verification_id':vid,'potential_priority':'P0','potential_severity':'critical','confidence':'unverified','authority':auth,'verification_status':rec['status'],'guidance':'Possible immediate hazard: stay away and contact appropriate emergency services directly. Demo does not dispatch assistance.'}

@mcp.tool()
def verification_status(verification_id:str,citizen_id:str)->dict:
 with D.open_db() as d:
  row=d.execute('SELECT data FROM verification_cases WHERE id=? AND citizen_id=?',(verification_id,citizen_id)).fetchone()
  if not row:return {'status':'denied'}
  r=json.loads(row['data'])
  return {k:r.get(k) for k in ('verification_id','status','potential_priority','potential_severity','confidence','created_at','authority','review_note')}

@mcp.tool()
def verification_queue(department:str,ward:str|None=None)->dict:
 with D.open_db() as d:
  items=[json.loads(x[0]) for x in d.execute('SELECT data FROM verification_cases')]
  return {'verification_cases':[{k:v for k,v in r.items() if k not in ('fingerprint','request_id')} for r in items if (department=='civic_review' or r['authority']['department']==department) and (ward is None or r['authority'].get('ward')==ward)]}

@mcp.tool()
def review_verification(verification_id:str,department:str,decision:str,note:str,ward:str|None=None)->dict:
 """Record a scoped human review, not automatic emergency dispatch or complaint registration."""
 if decision not in ('confirmed_needs_formal_report','not_confirmed','needs_more_evidence') or not note.strip() or len(note)>1000:return {'status':'blocked','reason':'Valid review decision and note required'}
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  row=d.execute('SELECT data FROM verification_cases WHERE id=?',(verification_id,)).fetchone()
  if not row:return {'status':'denied'}
  r=json.loads(row['data'])
  if department not in ('civic_review',r['authority']['department']) or (ward and r['authority'].get('ward')!=ward):return {'status':'denied'}
  if r['status'] in ('confirmed_needs_formal_report','not_confirmed'):return {'status':'blocked','reason':'Review already finalized'}
  r.update(status=decision,review_note=note,reviewed_at=C.now(),reviewed_by_department=department)
  d.execute('UPDATE verification_cases SET data=? WHERE id=?',(C.dumps(r),verification_id));D.event(d,'hazard_verification_reviewed',verification_id,{'decision':decision,'department':department})
  return {'status':decision,'verification_id':verification_id,'complaint_created':False,'demo':True}

@mcp.tool()
def commit_complaint(report:dict,plan:dict,location:dict,evaluation:dict,image_b64:str|None=None)->dict:
 """Persist a validated new complaint or atomic merge. Recheck evidence against current DB."""
 if evaluation.get('decision')!='PASS':return {'status':'blocked','reason':'No evaluation PASS'}
 if plan.get('domain') not in C.REG['domain_agents'] or plan.get('fee_inr')!=0 or plan.get('domain')!=report.get('domain'):return {'status':'blocked','reason':'Invalid domain or public fee'}
 # The MCP tool is trusted local infrastructure, but do not accept arbitrary semantic risk tags.
 try:
  if bool(image_b64)!=bool(report.get('image')) or (image_b64 and C.image_info(image_b64)!=report['image']):return {'status':'blocked','reason':'Image evidence changed before commit'}
  if image_b64 and not report['image']['quality']['usable']:return {'status':'blocked','reason':'Unusable image at registration'}
  initial=report.get('semantic_reading')
  original=report.get('raw_text',report['text'])
  if initial:
   from .llm import validate_final
   v=validate_final(initial,report['final_audit'],original,bool(image_b64),C.interpret(original,scope_confirmation=report.get('scope_confirmation')),report.get('scope_confirmation'),report.get('visual_confirmation'),report.get('confirmed_image_facts'),report.get('vision_result'))
   if v.get('status')!='ok' or v['interpretation']['domain']!=report['domain'] or v['interpretation']['intent'] not in ('public_grievance','emergency') or v['interpretation']['semantic_facts']!=report.get('semantic_facts',[]):return {'status':'blocked','reason':'Final semantic evaluation failed deterministic replay'}
  elif report.get('semantic_facts'):return {'status':'blocked','reason':'Unsubstantiated semantic tags'}
  else:
   v=C.interpret(original,scope_confirmation=report.get('scope_confirmation'))
   if v['domain']!=report['domain'] or v['intent'] not in ('public_grievance','emergency'):return {'status':'blocked','reason':'Could not verify the issue category before saving. Please describe the issue clearly (for example, garbage, pothole, water leak, sewage, or electrical defect) and submit again.'}
 except (ValueError,TypeError,KeyError):return {'status':'blocked','reason':'Invalid semantic or image evidence'}
 report_id=report['report_id']
 with D.open_db() as db:
  db.execute('BEGIN IMMEDIATE')
  ctxid=report.get('context_id')
  if not ctxid:return {'status':'blocked','reason':'Missing shared case context'}
  row=db.execute('SELECT revision,state FROM case_contexts WHERE id=? AND citizen_id=?',(ctxid,report['citizen_id'])).fetchone()
  if not row:return {'status':'blocked','reason':'Shared context missing or wrong owner'}
  state=json.loads(row['state']);latest=state['latest']
  if state['status']!='processing' or latest.get('plan')!=plan or latest.get('evaluation')!=evaluation or state['input'].get('text')!=original or latest.get('report')!=report:return {'status':'blocked','reason':'Plan/report/evaluation differ from persisted context'}
  raw=state['input']
  verified=C.geo_resolve(raw.get('location_id'),raw.get('lat'),raw.get('lon'),raw.get('accuracy_m'),report.get('image'),raw.get('location_source'),raw.get('location_label'))
  if not verified.get('ok') or verified!=location or latest.get('location')!=location or report.get('location')!=location or (report.get('lat'),report.get('lon'),report.get('capture_location_source'))!=(verified['lat'],verified['lon'],verified['source']):return {'status':'blocked','reason':'Location policy gate failed'}
  if bool(image_b64)!=bool(raw.get('image_digest')) or (image_b64 and C.hashlib.sha256(image_b64.encode()).hexdigest()!=raw.get('image_digest')):return {'status':'blocked','reason':'Original evidence digest differs'}
  if initial and ((latest.get('blind_reading',{}).get('reading')!=report['final_audit']['reading'] or latest.get('blind_reading',{}).get('input_fingerprint')!=state['input'].get('fingerprint')) or latest.get('final_audit')!=report['final_audit'] or latest.get('intake',{}).get('reading')!=initial):return {'status':'blocked','reason':'Sealed evaluator reading or intake differs from persisted context'}
  if db.execute('SELECT 1 FROM verification_cases WHERE request_id=?',(report_id,)).fetchone():return {'status':'blocked','reason':'Request already reserved for verification; submit confirmed evidence under a new request'}
  existing=db.execute('SELECT citizen_id,result,data FROM reports WHERE id=?',(report_id,)).fetchone()
  if existing:
   if existing['citizen_id']!=report['citizen_id'] or (json.loads(existing['data']).get('fingerprint')!=report.get('fingerprint') if json.loads(existing['data']).get('fingerprint') else json.loads(existing['data']).get('text')!=report['text']):return {'status':'blocked','reason':'Idempotency collision'}
   return {'status':'idempotent',**json.loads(existing['result']),'idempotent':True}
  # Recompute candidate set within transaction.
  candidates=[r for r in D.all_incidents(db) if r['domain']==report['domain'] and C.haversine(r['lat'],r['lon'],report['lat'],report['lon'])<=C.REG['duplicate']['radius_m']]
  opts=[C.compare(report,r) for r in candidates]
  existing_candidate=D.get_incident(db,plan.get('incident_id')) if plan.get('action')=='merge' else None
  validation=C.critique(report['text'],plan,verified,opts,existing_candidate,D.overdue(existing_candidate) if existing_candidate else False,report.get('semantic_facts',[]))
  if validation['decision']!='PASS':return {'status':'blocked','reason':validation['summary']}
  matches=[o for o in opts if o['decision']=='merge']
  reviews=[o for o in opts if o['decision']=='review']
  if plan['action']=='merge' and (len(matches)!=1 or matches[0]['candidate_id']!=plan['incident_id']):return {'status':'review','reason':'Duplicate evidence changed or ambiguous; re-evaluate.'}
  if plan['action']!='merge' and (matches or reviews):return {'status':'review','reason':'Candidate needs reassessment before creating a new incident.'}
  rec=D.get_incident(db,plan.get('incident_id')) if plan['action']=='merge' else None
  recomputed=C.risk(report['domain'],report['text'],verified,rec,D.overdue(rec) if rec else False,report.get('semantic_facts',[]))
  if recomputed!=plan['risk']:return {'status':'review','reason':'Priority changed; re-evaluate'}
  stamp=C.now();auth=C.routed_authority(report['domain'],verified,rec);imgpath=evidence_store(image_b64,report.get('image')) if image_b64 else None
  if rec:
   incident_id=rec['incident_id'];old_priority=rec['priority'];old_count=rec['unique_reporter_count'];old_deadline=rec['deadline_at'];account=D.history(rec)
   rec['priority']=recomputed['priority'];rec['risk']=recomputed;rec['severity']=recomputed['severity'];rec['updated_at']=stamp
   rec['reported_deterioration']=rec.get('reported_deterioration',False) or recomputed['reported_deterioration']
   # Do not restart an existing SLA when new reports arrive.
   new_deadline=(C.utc(rec['created_at'])+timedelta(hours=recomputed['demo_sla_hours'])).isoformat()
   rec['deadline_at']=min(old_deadline,new_deadline)
   rec.setdefault('history',[]).append({'timestamp':stamp,'report_id':report_id,'old_priority':old_priority,'new_priority':rec['priority'],'risk_reasons':recomputed['reasons']})
   rec['last_reported_context']=report['text'];rec['last_semantic_facts']=report.get('semantic_facts',[])
   escalation=account['overdue'] or (C.PRIORITY[rec['priority']]<C.PRIORITY[old_priority])
   if escalation:
    rec['accountability']=D.history(rec);rec['accountability']['review_status']='supervisor_review_requested';rec['accountability']['legal_negligence']=None
    D.notify(db,auth['supervisor'],{'type':'priority_or_overdue_escalation','incident_id':incident_id,'priority':rec['priority']})
   if not rec.get('image') and report.get('image'):rec['image']=report['image'];rec['evidence_file']=imgpath
   rec['latest_duplicate_match']={**matches[0],'report_id':report_id,'timestamp':stamp};result_status='merged'
  else:
   incident_id=C.uid('CP');old_count=0
   recurrence=[x for x in opts if x['decision']=='linked_recurrence']
   rec={'incident_id':incident_id,'domain':report['domain'],'description':report['text'],'last_semantic_facts':report.get('semantic_facts',[]),'lat':report['lat'],'lon':report['lon'],'location':location,'authority':auth,'priority':recomputed['priority'],'severity':recomputed['severity'],'risk':recomputed,'status':'registered','created_at':stamp,'updated_at':stamp,'deadline_at':(C.utc(stamp)+timedelta(hours=recomputed['demo_sla_hours'])).isoformat(),'asset_marker':report.get('asset_marker'),'image':report.get('image'),'evidence_file':imgpath,'history':[],'actions':[],'accountability':{'review_status':'not_applicable','legal_negligence':None},'related_incident_id':recurrence[0]['candidate_id'] if len(recurrence)==1 else None,'demo':True}
   result_status='registered'
  rec.setdefault('evidence_history',[]).append({'context_id':ctxid,'report_id':report_id,'timestamp':stamp,'context':report['text'],'domain':report['domain'],'visual_type':report.get('semantic_reading',{}).get('visual_type') if report.get('semantic_reading') else None,'image_hash':report.get('image',{}).get('sha256') if report.get('image') else None,'semantic_facts':report.get('semantic_facts',[]),'priority':rec['priority'],'severity':rec['severity'],'duplicate_match':matches[0] if result_status=='merged' else None,'location_source':verified['source'],'location_coordinates':[verified['lat'],verified['lon']],'context_signals':recomputed['context_signals'],'risk_reasons':recomputed['reasons']})
  rec['latest_context_id']=ctxid
  if recomputed['reported_chronic_or_repeat']:
   rec['reported_chronic_history']=True
   if not rec.get('chronic_review_notified'):
    rec['chronic_review_notified']=True
    rec['accountability']={**rec.get('accountability',{}),'reported_chronic_review':True,'reported_claims_verified':False,'legal_negligence':None}
    if rec['accountability'].get('review_status')=='not_applicable':rec['accountability']['review_status']='reported_chronic_issue_review'
    D.notify(db,auth['supervisor'],{'type':'reported_chronic_review','incident_id':incident_id,'priority':rec['priority'],'claims_verified':False})
    D.event(db,'reported_chronic_review',incident_id,{'context_id':ctxid,'context_signals':recomputed['context_signals'],'legal_negligence':None})
  D.save_incident(db,rec)
  result={'context_id':ctxid,'status':result_status,'incident_id':incident_id,'priority':rec['priority'],'authority':auth,'proposed_urgency':recomputed['urgency'],'fee_inr':0,'demo':True}
  db.execute('INSERT INTO reports VALUES(?,?,?,?,?)',(report_id,incident_id,report['citizen_id'],C.dumps({**report,'private_evidence_file':imgpath}),C.dumps(result)))
  current=D.get_incident(db,incident_id);result['unique_reporter_count']=current['unique_reporter_count'];result['report_count']=current['report_count'];result['new_unique_reporter']=current['unique_reporter_count']>old_count
  db.execute('UPDATE reports SET result=? WHERE id=?',(C.dumps(result),report_id))
  D.event(db,'complaint_'+result_status,incident_id,{'report_id':report_id,'priority':rec['priority'],'evaluator':evaluation['mode'] if 'mode'in evaluation else 'provided'})
  D.notify(db,auth['authority_id'],{'type':'new_incident' if result_status=='registered' else 'new_evidence','incident_id':incident_id,'priority':rec['priority'],'unique_reporter_count':current['unique_reporter_count']})
  return result
@mcp.tool()
def quote_service(citizen_id:str,service_type:str,quantity_kg:float,distance_km:float,location:dict,request_id:str,context_id:str|None=None,image_b64:str|None=None)->dict:
 preview=C.service_quote_preview(service_type,quantity_kg,distance_km)
 if preview['status']!='quoted':return preview
 crew,vehicle,price=preview['crew'],preview['vehicle'],preview['amount_inr']
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  if not context_id:return {'status':'blocked','reason':'Private quote requires shared context'}
  ctx=d.execute('SELECT state FROM case_contexts WHERE id=? AND citizen_id=?',(context_id,citizen_id)).fetchone()
  if not ctx:return {'status':'blocked','reason':'Quote context missing or wrong owner'}
  shared=json.loads(ctx['state']);latest=shared['latest']
  if shared['status']!='processing' or latest.get('quote_preview')!=preview or latest.get('location')!=location or shared['input'].get('report_id')!=request_id:return {'status':'blocked','reason':'Quote differs from verified context'}
  intake=latest.get('intake',{});raw=shared['input']
  image=latest.get('image')
  if bool(image_b64)!=bool(raw.get('image_digest')) or (image_b64 and (C.hashlib.sha256(image_b64.encode()).hexdigest()!=raw['image_digest'] or C.image_info(image_b64)!=image)):return {'status':'blocked','reason':'Service evidence changed'}
  verified=C.geo_resolve(raw.get('location_id'),raw.get('lat'),raw.get('lon'),raw.get('accuracy_m'),image,raw.get('location_source'),raw.get('location_label'))
  if not verified.get('ok') or verified!=location:return {'status':'blocked','reason':'Service location policy gate failed'}
  if intake.get('reading'):
   try:
    from .llm import validate_final
    if latest.get('blind_reading',{}).get('reading')!=latest['final_audit']['reading']:return {'status':'blocked','reason':'Sealed independent reading mismatch'}
    v=validate_final(intake['reading'],latest['final_audit'],raw['text'],bool(raw.get('image_digest')),C.interpret(raw['text'],scope_confirmation=raw.get('scope_confirmation')),raw.get('scope_confirmation'),raw.get('visual_confirmation'),raw.get('confirmed_image_facts'),latest.get('vision',{}))
    if v.get('status')!='ok' or v['interpretation']['intent']!='personal_service' or latest.get('evaluation',{}).get('status')!='ok':return {'status':'blocked','reason':'Final service audit replay failed'}
   except (ValueError,TypeError,KeyError):return {'status':'blocked','reason':'Invalid final service audit'}
  elif C.interpret(raw['text'],scope_confirmation=raw.get('scope_confirmation'))['intent']!='personal_service':return {'status':'blocked','reason':'Could not confirm this as a private pickup request. Please describe the items you need collected and submit again.'}

  if d.execute('SELECT 1 FROM verification_cases WHERE request_id=?',(request_id,)).fetchone():return {'status':'blocked','reason':'Request already reserved for hazard verification'}
  row=d.execute('SELECT data FROM services WHERE id=?',(request_id,)).fetchone()
  if row:
   r=json.loads(row['data'])
   if r['citizen_id']!=citizen_id or r['service_type']!=service_type or r['quantity_kg']!=quantity_kg or r['distance_km']!=distance_km or r['location']['id']!=location['id']:return {'status':'blocked','reason':'Service request id collision'}
   return r
  rec={'service_id':request_id,'citizen_id':citizen_id,'status':'quoted','service_type':service_type,'quantity_kg':quantity_kg,'distance_km':distance_km,'crew':crew,'vehicle':vehicle,'amount_inr':price,'currency':'INR','payment_mode':'simulation','authority':C.authority('personal_service',location),'demo_tariff':True,'location':location,'created_at':C.now()}
  rec.update(description=raw['text'],context_id=context_id,payment_verified=False,payment_timing='before',actions=[])
  if image_b64:
   if C.hashlib.sha256(image_b64.encode()).hexdigest()!=raw.get('image_digest'):return {'status':'blocked','reason':'Service evidence digest mismatch'}
   rec['evidence_file']=evidence_store(image_b64,latest.get('image'))
  d.execute('INSERT INTO services VALUES(?,?,?)',(request_id,citizen_id,C.dumps(rec)));D.event(d,'service_quoted',request_id,{'amount_inr':price});return rec
@mcp.tool()
def simulate_payment(service_id:str,citizen_id:str,approved:bool,outcome:str,transaction_id:str)->dict:
 if outcome not in ('success','failed'):return {'status':'blocked','reason':'Invalid simulated outcome'}
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  row=d.execute('SELECT data FROM services WHERE id=? AND citizen_id=?',(service_id,citizen_id)).fetchone()
  if not row:return {'status':'blocked','reason':'Unknown service or citizen'}
  s=json.loads(row['data']);prev=d.execute('SELECT service_id,result FROM payments WHERE id=?',(transaction_id,)).fetchone()
  if prev:return json.loads(prev['result']) if prev['service_id']==service_id else {'status':'blocked','reason':'Transaction id collision'}
  if not approved:return {'status':'approval_required','charged_real_money':False}
  t=C.REG['tariff'];exp=round(t['base']+t['per_kg']*s['quantity_kg']+t['per_km']*s['distance_km']+t['per_worker']*s['crew'],2)
  if s['amount_inr']!=exp or s['vehicle']['capacity_kg']<s['quantity_kg']:return {'status':'review','reason':'Invalid quotation or capacity'}
  if s.get('payment_verified') or (s['status'] in ('scheduled','paid_awaiting_replan','in_progress','completed') and s.get('payment_timing','before')=='before'):return {'status':'already_paid','service_id':service_id,'charged_real_money':False}
  if s['status']=='contacted':return {'status':'blocked','reason':'Accept the proposed appointment first'}
  if s.get('payment_timing')=='after' and s['status']!='completed_awaiting_payment':return {'status':'blocked','reason':'Payment is due after completion'}
  if s['status'] not in ('quoted','payment_failed','awaiting_payment','completed_awaiting_payment'):return {'status':'blocked','reason':'Payment unavailable in current state'}
  postpaid=s['status']=='completed_awaiting_payment'
  # Block paid service from overriding any open immediate public safety task.
  urgent=any(r['priority']=='P0' and r['status'] not in ('resolved','closed') for r in D.all_incidents(d))
  # Avoid allocating a booked vehicle to another scheduled service.
  taken={json.loads(r['data']).get('vehicle',{}).get('id') for r in d.execute('SELECT data FROM services') if json.loads(r['data']).get('status') in ('scheduled','in_progress')}
  if outcome=='success':
   avail=next((x for x in [{'id':'DEMO-V1','capacity_kg':100},{'id':'DEMO-V2','capacity_kg':350},{'id':'DEMO-V3','capacity_kg':1000}] if x['capacity_kg']>=s['quantity_kg'] and x['id'] not in taken),None)
   s['status']='completed' if postpaid else 'paid_awaiting_replan' if urgent or not avail else 'scheduled'
   if avail:s['vehicle']=avail
   receipt={'receipt_id':C.uid('DEMO-REC'),'amount_inr':s['amount_inr'],'currency':'INR','simulation':True}
  else:s['status']='completed_awaiting_payment' if postpaid else 'payment_failed';receipt=None
  s['payment_verified']=outcome=='success';s['payment_receipt']=receipt;s['updated_at']=C.now()
  s.setdefault('actions',[]).append({'timestamp':s['updated_at'],'action':'payment_verified' if outcome=='success' else 'payment_failed','note':'Simulated payment'})
  result={'status':s['status'],'service_id':service_id,'transaction_id':transaction_id,'payment_verified':outcome=='success','receipt':receipt,'charged_real_money':False,'demo':True,'replan_reason':'public emergency' if urgent and outcome=='success' else 'capacity availability' if s['status']=='paid_awaiting_replan' else None}
  d.execute('UPDATE services SET data=? WHERE id=?',(C.dumps(s),service_id));d.execute('INSERT INTO payments VALUES(?,?,?)',(transaction_id,service_id,C.dumps(result)))
  if outcome=='success':D.event(d,'payment_verified',service_id,result);D.notify(d,s['authority']['authority_id'],{'type':'service_request','service_id':service_id,'status':s['status']})
  return result
@mcp.tool()
def service_status(service_id:str,citizen_id:str)->dict:
 with D.open_db() as d:
  row=d.execute('SELECT data FROM services WHERE id=? AND citizen_id=?',(service_id,citizen_id)).fetchone()
  return json.loads(row[0]) if row else {'status':'denied'}
@mcp.tool()
def officer_service_action(service_id:str,officer_department:str,action:str,note:str='',completion_image_b64:str|None=None,acknowledged_review:bool=False,ward:str|None=None,appointment:str|None=None)->dict:
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  row=d.execute('SELECT data FROM services WHERE id=?',(service_id,)).fetchone()
  if not row:return {'status':'denied'}
  s=json.loads(row[0])
  if officer_department!=s['authority']['department'] or (ward and s['authority']['ward']!=ward):return {'status':'denied'}
  if action=='contact' and s['status'] in ('quoted','contacted','payment_failed'):
   if s.get('payment_verified') or not appointment or not note.strip() or len(note)>400 or len(appointment)>80:return {'status':'blocked','reason':'Appointment and contact note required'}
   try:
    from datetime import datetime,timezone
    ap=datetime.fromisoformat(appointment)
    if ap.tzinfo is None or ap<=datetime.now(timezone.utc):return {'status':'blocked','reason':'Choose a future appointment with time zone'}
   except ValueError:return {'status':'blocked','reason':'Invalid appointment time'}
   s['status']='contacted';s['appointment']=appointment;s['contact_note']=note
  elif action=='start' and s['status']=='scheduled':
   if any(r['priority']=='P0' and r['status'] not in ('resolved','closed') for r in D.all_incidents(d)):
    s['status']='paid_awaiting_replan' if s.get('payment_verified') else 'awaiting_capacity'
   else:s['status']='in_progress'
  elif action=='complete' and s['status']=='in_progress':
   if not completion_image_b64 or not note.strip() or not acknowledged_review:return {'status':'review','reason':'Completion evidence and authorized review required'}
   evidence=C.image_info(completion_image_b64)
   if not evidence['quality']['usable'] or (s.get('evidence_file') and s['evidence_file']==evidence['sha256']+'.png'):return {'status':'review','reason':'Use a clear, different completion photo'}
   s['completion']={'file':evidence_store(completion_image_b64,evidence),'note':note,'human_reviewed':True,'physical_completion_not_independently_verified':True}
   s['status']='completed' if s.get('payment_verified') or s.get('payment_timing','before')=='before' else 'completed_awaiting_payment'
   s['completed_at']=C.now()
  else:return {'status':'blocked','reason':'Invalid service transition'}
  if s['status'] not in T.ACTIVE['service']:T.stop(d,'service',service_id)
  s['updated_at']=C.now();s.setdefault('actions',[]).append({'action':action,'department':officer_department,'timestamp':s['updated_at'],'note':note});d.execute('UPDATE services SET data=? WHERE id=?',(C.dumps(s),service_id))
  D.event(d,'service_'+s['status'],service_id,{'department':officer_department});D.notify(d,s['citizen_id'],{'type':'service_update','service_id':service_id,'status':s['status']})
  return {'service_id':service_id,'status':s['status'],'demo':True}
@mcp.tool()
def officer_recommendation(incident_id:str,officer_department:str,ward:str|None=None)->dict:
 with D.open_db() as d:
  r=D.get_incident(d,incident_id)
  if not r or r['authority']['department']!=officer_department or (ward and r['authority']['ward']!=ward):return {'status':'denied'}
  suggestions={'garbage':'Inspect reported heap, isolate any unsafe material, plan authorized collection and disposal.','road':'Inspect defect and traffic exposure; arrange authorized traffic control and repair.','water':'Verify reported leak with utility staff; plan safe service restoration.','sewage':'Inspect reported blockage with trained sanitation staff; follow confined-space safety rules.','electrical':'Keep people away and refer to qualified utility personnel; avoid contact with exposed wires.','compliance':'Verify observations and jurisdiction; do not infer guilt or take punitive action from an AI report.','environment':'Inspect reported environmental hazard and coordinate authorized remediation.'}
  return {'status':'recommended','incident_id':incident_id,'priority':r['priority'],'work_guidance':suggestions[r['domain']],'next_action':{'registered':'acknowledge','acknowledged':'assign','assigned':'start','in_progress':'complete','reopened':'assign','resolved':'none'}.get(r['status'],'review'),'requires_human_authorization':True,'accountability':D.history(r)}
@mcp.tool()
def officer_action(incident_id:str,officer_department:str,action:str,note:str='',completion_image_b64:str|None=None,acknowledged_review:bool=False,ward:str|None=None)->dict:
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  r=D.get_incident(d,incident_id)
  if not r or officer_department!=r['authority']['department'] or (ward and r['authority']['ward']!=ward):return {'status':'denied','reason':'Department authorization required'}
  valid={'acknowledge':['registered'],'assign':['registered','acknowledged','reopened'],'start':['assigned'],'complete':['in_progress'],'reopen':['resolved']}
  if action not in valid or r['status'] not in valid[action]:return {'status':'blocked','reason':'Invalid state transition'}
  stamp=C.now()
  if action=='acknowledge':r['status']='acknowledged';r['acknowledged_at']=stamp
  elif action=='assign':r['status']='assigned';r.setdefault('acknowledged_at',stamp);r['work_order_id']=C.uid('WO')
  elif action=='start':r['status']='in_progress'
  elif action=='reopen':r['status']='reopened';r['reopened_reason']=note
  else:
   if not completion_image_b64 or not note.strip() or not acknowledged_review:return {'status':'review','reason':'Require completion evidence, notes and authorized human review.'}
   evidence=C.image_info(completion_image_b64)
   if (r.get('image') and r['image']['sha256']==evidence['sha256']) or any(x.get('image_hash')==evidence['sha256'] for x in r.get('evidence_history',[])):return {'status':'review','reason':'Completion image is identical to submitted evidence'}
   if not evidence['quality']['usable']:return {'status':'review','reason':'Completion image quality insufficient'}
   r['status']='resolved';r['resolved_at']=stamp;r['resolution_evidence']={'image':evidence,'file':evidence_store(completion_image_b64,evidence),'manual_officer_review':True,'note':note,'physical_completion_not_independently_verified':True}
  if r['status'] not in T.ACTIVE['civic']:T.stop(d,'civic',incident_id)
  r['actions'].append({'action':action,'department':officer_department,'timestamp':stamp,'note':note});r['updated_at']=stamp;D.save_incident(d,r);D.event(d,action,incident_id,{'status':r['status']})
  for citizen in r['reporter_ids']:D.notify(d,citizen,{'type':'incident_update','incident_id':incident_id,'status':r['status']})
  return {'status':r['status'],'incident_id':incident_id,'demo':True}
@mcp.tool()
def citizen_dispute(incident_id:str,citizen_id:str,note:str)->dict:
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE');r=D.get_incident(d,incident_id)
  if not r or citizen_id not in r['reporter_ids'] or r['status']!='resolved':return {'status':'denied'}
  T.stop(d,'civic',incident_id);r['status']='reopened';r['dispute']=note;r['updated_at']=C.now();D.save_incident(d,r);D.event(d,'citizen_disputed',incident_id,{'note':note});D.notify(d,r['authority']['authority_id'],{'type':'dispute','incident_id':incident_id})
  return {'status':'reopened','incident_id':incident_id}
@mcp.tool()
def monitor_deadlines()->dict:
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  T.prune(d)
  escalated=[]
  for r in D.all_incidents(d):
   if D.overdue(r) and not r.get('sla_alerted'):
    r['sla_alerted']=True
    old=r['priority']
    risk=C.risk(r['domain'],r.get('last_reported_context',r['description']),r['location'],r,True,r.get('last_semantic_facts',[]))
    r['priority']=risk['priority'];r['risk']=risk
    r.setdefault('history',[]).append({'timestamp':C.now(),'event':'SLA breach','old_priority':old,'new_priority':r['priority']})
    r['accountability']={'review_status':'overdue_supervisor_review','legal_negligence':None,'history':D.history(r)};D.save_incident(d,r)
    D.event(d,'sla_breach_review',r['incident_id'],{'priority':r['priority']});D.notify(d,r['authority']['supervisor'],{'type':'overdue','incident_id':r['incident_id']});escalated.append(r['incident_id'])
  urg=any(r['priority']=='P0' and r['status'] not in ('resolved','closed') for r in D.all_incidents(d))
  replanned=[]
  if not urg:
   ss=[json.loads(x[0]) for x in d.execute('SELECT data FROM services')]
   taken={r['vehicle']['id'] for r in ss if r['status'] in ('scheduled','in_progress')}
   for s in ss:
    if s['status'] not in ('paid_awaiting_replan','awaiting_capacity'):continue
    v=next((v for v in [{'id':'DEMO-V1','capacity_kg':100},{'id':'DEMO-V2','capacity_kg':350},{'id':'DEMO-V3','capacity_kg':1000}] if v['capacity_kg']>=s['quantity_kg'] and v['id'] not in taken),None)
    if v:
     s['vehicle']=v;s['status']='scheduled';taken.add(v['id']);d.execute('UPDATE services SET data=? WHERE id=?',(C.dumps(s),s['service_id']));D.event(d,'service_replanned',s['service_id'],{'vehicle':v['id']});D.notify(d,s['authority']['authority_id'],{'type':'service_replanned','service_id':s['service_id']});replanned.append(s['service_id'])
  return {'escalated':escalated,'replanned':replanned,'demo':True}
@mcp.tool()
def list_records()->dict:
 with D.open_db() as d:
  inc=D.all_incidents(d)
  for r in inc:r.pop('reporter_ids',None)
  return {'incidents':sorted(inc,key=lambda r:C.PRIORITY[r['priority']]),'services':[json.loads(r[0]) for r in d.execute('SELECT data FROM services')],'notifications':[json.loads(r[0]) for r in d.execute('SELECT data FROM notifications')],'events':[{'type':r['event_type'],'entity_id':r['entity_id'],**json.loads(r['data'])} for r in d.execute('SELECT * FROM events')]}
@mcp.tool()
def service_accept_schedule(service_id:str,citizen_id:str,payment_timing:str)->dict:
 """Citizen confirms the authority's appointment and payment timing."""
 if payment_timing not in ('before','after'):return {'status':'blocked','reason':'Choose before or after'}
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  row=d.execute('SELECT data FROM services WHERE id=? AND citizen_id=?',(service_id,citizen_id)).fetchone()
  if not row:return {'status':'denied'}
  s=json.loads(row['data'])
  if s['status']!='contacted':return {'status':'blocked','reason':'No unaccepted appointment'}
  s['payment_timing']=payment_timing
  if payment_timing=='before':s['status']='awaiting_payment'
  else:
   busy={x['vehicle']['id'] for x in [json.loads(r[0]) for r in d.execute('SELECT data FROM services')] if x['status'] in ('scheduled','in_progress')}
   urgent=any(r['priority']=='P0' and r['status'] not in ('resolved','closed') for r in D.all_incidents(d))
   vehicle=next((v for v in [{'id':'DEMO-V1','capacity_kg':100},{'id':'DEMO-V2','capacity_kg':350},{'id':'DEMO-V3','capacity_kg':1000}] if v['capacity_kg']>=s['quantity_kg'] and v['id'] not in busy),None)
   s['status']='scheduled' if vehicle and not urgent else 'awaiting_capacity'
   if vehicle:s['vehicle']=vehicle
  s['updated_at']=C.now();s.setdefault('actions',[]).append({'action':'appointment_accepted','timestamp':s['updated_at'],'note':'Citizen chose pay '+payment_timing})
  d.execute('UPDATE services SET data=? WHERE id=?',(C.dumps(s),service_id));D.event(d,'appointment_accepted',service_id,{'payment_timing':payment_timing});D.notify(d,s['authority']['authority_id'],{'type':'appointment_accepted','service_id':service_id})
  return {'status':s['status'],'service_id':service_id,'payment_timing':payment_timing,'demo':True}

@mcp.tool()
def citizen_history(citizen_id:str)->dict:
 """Every citizen sees only their own submissions, statuses and feedback."""
 with D.open_db() as d:
  items=[]
  for row in d.execute('SELECT id,incident_id,data FROM reports WHERE citizen_id=?',(citizen_id,)):
   report=json.loads(row['data']);r=D.get_incident(d,row['incident_id'])
   if not r:continue
   item={k:r.get(k) for k in ('incident_id','domain','status','priority','severity','authority','location','created_at','updated_at','deadline_at','resolved_at','unique_reporter_count','report_count','actions','risk')}
   item.update(kind='civic',id=row['id'],description=report.get('text'),context_id=report.get('context_id'),has_image=bool(report.get('private_evidence_file')),has_completion=bool(r.get('resolution_evidence')))
   stamp=next((x['timestamp'] for x in r.get('evidence_history',[]) if x.get('report_id')==row['id']),r.get('created_at'));item['created_at']=stamp
   fb=d.execute('SELECT data FROM feedback WHERE kind=? AND entity_id=? AND citizen_id=?',('civic',r['incident_id'],citizen_id)).fetchone()
   item['feedback']=json.loads(fb[0]) if fb else None;items.append(item)
  for row in d.execute('SELECT data FROM services WHERE citizen_id=?',(citizen_id,)):
   s=json.loads(row[0]);fb=d.execute('SELECT data FROM feedback WHERE kind=? AND entity_id=? AND citizen_id=?',('service',s['service_id'],citizen_id)).fetchone()
   items.append({**s,'kind':'service','id':s['service_id'],'has_image':bool(s.get('evidence_file')),'has_completion':bool(s.get('completion')),'feedback':json.loads(fb[0]) if fb else None})
  for row in d.execute('SELECT data FROM verification_cases WHERE citizen_id=?',(citizen_id,)):
   v=json.loads(row[0]);items.append({'kind':'verification','id':v['verification_id'],'verification_id':v['verification_id'],'description':v.get('citizen_text'),'status':v['status'],'priority':'potential P0','created_at':v['created_at'],'authority':v['authority'],'location':v['location'],'context_id':v['context_id'],'has_image':bool(v.get('image_file')),'reason':v['reason'],'review_note':v.get('review_note')})
  committed={x.get('context_id') for x in items}
  for row in d.execute('SELECT id,state FROM case_contexts WHERE citizen_id=?',(citizen_id,)):
   if row['id'] in committed:continue
   state=json.loads(row['state']);out=state['latest'].get('outcome',{})
   # Only unresolved/unsuccessful attempts; successful historical records have their own rows.
   if state['status'] in ('registered','merged','quoted','urgent_verification'):continue
   ts=d.execute('SELECT created_at FROM context_versions WHERE context_id=? AND revision=0',(row['id'],)).fetchone()
   items.append({'kind':'attempt','id':row['id'],'context_id':row['id'],'description':state['input']['text'],'status':state['status'],'created_at':ts[0] if ts else '', 'reason':out.get('reason') or out.get('question')})
  return {'items':sorted(items,key=lambda x:x.get('created_at') or '',reverse=True)}

@mcp.tool()
def submit_feedback(kind:str,entity_id:str,citizen_id:str,stars:int,review:str,acknowledged:bool)->dict:
 if kind not in ('civic','service') or not 1<=stars<=5 or len(review)>1000:return {'status':'blocked','reason':'Valid rating and review required'}
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  if kind=='civic':
   r=D.get_incident(d,entity_id)
   if not r or citizen_id not in r['reporter_ids'] or r['status']!='resolved':return {'status':'denied','reason':'Only reporting citizens can review resolved incidents'}
  else:
   row=d.execute('SELECT data FROM services WHERE id=? AND citizen_id=?',(entity_id,citizen_id)).fetchone()
   if not row:return {'status':'denied'}
   r=json.loads(row[0])
   if r['status'] not in ('completed','completed_awaiting_payment'):return {'status':'blocked','reason':'Complete the service first'}
  a=r['authority'];value={'stars':stars,'review':review.strip(),'acknowledged':acknowledged,'timestamp':C.now()}
  d.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?) ON CONFLICT(kind,entity_id,citizen_id) DO UPDATE SET data=excluded.data',(kind,entity_id,citizen_id,a['department'],a['ward'],C.dumps(value)))
  D.event(d,'citizen_feedback',entity_id,{'kind':kind,'stars':stars,'acknowledged':acknowledged})
  return {'status':'saved',**value}

@mcp.tool()
def officer_feedback(department:str,ward:str|None=None)->dict:
 with D.open_db() as d:
  rows=d.execute('SELECT kind,entity_id,data FROM feedback WHERE department=? AND (? IS NULL OR ward=?)',(department,ward,ward))
  reviews=[{'kind':r['kind'],'entity_id':r['entity_id'],**json.loads(r['data'])} for r in rows]
  total=sum(r['stars'] for r in reviews)
  return {'reviews':reviews,'total_stars':total,'count':len(reviews),'average':round(total/len(reviews),2) if reviews else None,'acknowledgements':sum(r['acknowledged'] for r in reviews)}

@mcp.tool()
def evidence_access(kind:str,entity_id:str,slot:str,principal:str,role:str,ward:str|None=None)->dict:
 """Resolve only an authorized evidence reference; never accept arbitrary file paths."""
 with D.open_db() as d:
  if kind=='civic':
   r=D.get_incident(d,entity_id)
   if not r:return {'status':'denied'}
   if role=='citizen':
    if principal not in r['reporter_ids']:return {'status':'denied'}
   elif role=='officer':
    if r['authority']['department']!=principal or (ward and r['authority']['ward']!=ward):return {'status':'denied'}
   else:return {'status':'denied'}
   if slot=='completion':file=r.get('resolution_evidence',{}).get('file')
   else:
    row=d.execute('SELECT citizen_id,data FROM reports WHERE id=? AND incident_id=?',(slot,entity_id)).fetchone()
    if not row or (role=='citizen' and row['citizen_id']!=principal):return {'status':'denied'}
    file=json.loads(row['data']).get('private_evidence_file')
  elif kind=='service':
   row=d.execute('SELECT data,citizen_id FROM services WHERE id=?',(entity_id,)).fetchone()
   if not row:return {'status':'denied'}
   r=json.loads(row['data'])
   if role=='citizen' and row['citizen_id']!=principal or role=='officer' and (r['authority']['department']!=principal or (ward and r['authority']['ward']!=ward)) or role not in ('citizen','officer'):return {'status':'denied'}
   file=r.get('completion',{}).get('file') if slot=='completion' else r.get('evidence_file') if slot=='original' else None
  elif kind=='verification':
   row=d.execute('SELECT data,citizen_id FROM verification_cases WHERE id=?',(entity_id,)).fetchone()
   if not row:return {'status':'denied'}
   r=json.loads(row['data'])
   if role=='citizen' and row['citizen_id']!=principal or role=='officer' and (principal not in ('civic_review',r['authority']['department']) or (ward and r['authority'].get('ward')!=ward)) or role not in ('citizen','officer'):return {'status':'denied'}
   file=r.get('image_file') if slot=='original' else None
  else:return {'status':'denied'}
  return {'status':'ok','file':file} if file else {'status':'not_found'}


@mcp.tool()
def job_tracking_status(kind:str,entity_id:str,role:str,principal:str,ward:str|None=None)->dict:
 return T.get_tracking(kind,entity_id,role,principal,ward)

@mcp.tool()
def job_tracking_command(kind:str,entity_id:str,principal:str,owner:str,action:str,ward:str|None=None,source:str|None=None,session_id:str|None=None,lat:float|None=None,lon:float|None=None,accuracy_m:float|None=None)->dict:
 return T.command(kind,entity_id,principal,ward,owner,action,source,session_id,lat,lon,accuracy_m)

@mcp.tool()
def neighbourhood_incidents(lat:float|None=None,lon:float|None=None,radius_km:float=5)->dict:
 return T.neighbourhood(lat,lon,radius_km)

@mcp.tool()
def route_unmapped_job(kind:str,entity_id:str,department:str,officer_department:str,ward:str|None=None,note:str='')->dict:
 """Central demo reviewer can allocate an unmapped request to the policy-selected department."""
 if officer_department!='civic_review' or ward is not None:return {'status':'denied'}
 if kind not in ('civic','service') or not note.strip() or len(note)>1000:return {'status':'blocked','reason':'A review note is required.'}
 with D.open_db() as d:
  d.execute('BEGIN IMMEDIATE')
  r=T.record(d,kind,entity_id)
  if not r or r['authority']['department']!='civic_review' or r['authority']['ward']!='UNMAPPED' or r.get('location',{}).get('jurisdiction_status')!='pending_verification':return {'status':'denied'}
  if r['status'] not in ({'registered','acknowledged'} if kind=='civic' else {'quoted','contacted'}):return {'status':'blocked','reason':'Route before assignment or service scheduling.'}
  recommended=C.authority(r['domain'] if kind=='civic' else 'personal_service',r['location']).get('recommended_department')
  if department!=recommended or department=='civic_review':return {'status':'blocked','reason':'Selected office conflicts with the deterministic domain policy.'}
  auth={'authority_id':'DEMO-'+department.upper()+'-UNMAPPED','department':department,'office':'Demo '+department.replace('_',' ').title()+' Office · unmapped area','supervisor':'DEMO-SUPERVISOR-'+department.upper(),'ward':'UNMAPPED','verified_demo_registry':False,'jurisdiction_status':'pending_verification','recommended_department':department,'demo_review_routed':True}
  r['authority']=auth;r['updated_at']=C.now()
  r.setdefault('actions',[]).append({'action':'routed_to_department','department':department,'timestamp':r['updated_at'],'note':note.strip()})
  if kind=='civic':
   D.save_incident(d,r)
   for citizen in r['reporter_ids']:D.notify(d,citizen,{'type':'authority_routed','incident_id':entity_id,'authority':auth['office']})
   # Preserve previous submission results while updating current office in idempotent responses.
   for row in d.execute('SELECT id,result FROM reports WHERE incident_id=?',(entity_id,)).fetchall():
    result=json.loads(row['result']);result['authority']=auth;d.execute('UPDATE reports SET result=? WHERE id=?',(C.dumps(result),row['id']))
  else:
   d.execute('UPDATE services SET data=? WHERE id=?',(C.dumps(r),entity_id));D.notify(d,r['citizen_id'],{'type':'authority_routed','service_id':entity_id,'authority':auth['office']})
  D.notify(d,auth['authority_id'],{'type':'demo_central_route','entity_id':entity_id,'kind':kind});D.event(d,'authority_routed',entity_id,{'authority':auth,'note':note.strip()})
  return {'status':'routed','authority':auth,'demo':True}

if __name__=='__main__':mcp.run(transport='stdio')
