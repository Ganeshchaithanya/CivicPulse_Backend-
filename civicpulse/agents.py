"""Hierarchical orchestration over actual MCP stdio client calls."""
from __future__ import annotations
import os,sys,json,time,asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from . import core as C
# Optional .env values, never overwrite already-provided environment variables.
for line in (C.ROOT/'.env').read_text().splitlines() if (C.ROOT/'.env').exists() else []:
 line=line.strip()
 if line and not line.startswith('#') and '=' in line:
  k,v=line.split('=',1);os.environ.setdefault(k.strip(),v.strip().strip('"').strip("'"))
class MCPFailure(RuntimeError):
 def __init__(self,name,uncertain_write=False):
  super().__init__(f'MCP capability failed: {name}');self.name=name;self.uncertain_write=uncertain_write
class ToolClient:
 # Retry only safe read-only calls on transport exceptions. Never blindly retry a mutation.
 READ_ONLY={'context_read','context_status','lookup_submission','analyze_keywords','inspect_image','resolve_location','authority_lookup','search_incidents','compare_evidence','accountability_check','assess_risk','independently_evaluate','get_incident','citizen_status','officer_queue','verification_queue','verification_status','list_records','citizen_history','officer_feedback','evidence_access','job_tracking_status','neighbourhood_incidents'}
 def __init__(self,session,available):self.session=session;self.available=available;self.trace=[]
 async def call(self,name,**arguments):
  if name not in self.available:
   self.trace.append({'kind':'mcp_tool','name':name,'result_status':'unavailable'})
   raise MCPFailure(name)
  for attempt in range(2 if name in self.READ_ONLY else 1):
   t=time.perf_counter()
   try:
    r=await self.session.call_tool(name,arguments)
    is_err=getattr(r,'isError',None)
    if is_err is None:is_err=getattr(r,'is_error',False)
    if is_err:raise MCPFailure(name,name not in self.READ_ONLY)
    v=getattr(r,'structuredContent',None)
    if v is None:v=getattr(r,'structured_content',None)
    if v is None:v=json.loads(r.content[0].text)
    if isinstance(v,dict) and set(v)=={'result'}:v=v['result']
    self.trace.append({'kind':'mcp_tool','name':name,'elapsed_ms':round((time.perf_counter()-t)*1000,2),'result_status':v.get('status',v.get('decision','ok')) if isinstance(v,dict) else 'ok','transport_attempt':attempt+1})
    return v
   except MCPFailure:
    self.trace.append({'kind':'mcp_tool','name':name,'result_status':'error','transport_attempt':attempt+1});raise
   except Exception as exc:
    self.trace.append({'kind':'mcp_tool','name':name,'elapsed_ms':round((time.perf_counter()-t)*1000,2),'result_status':'transport_error','transport_attempt':attempt+1})
    if name in self.READ_ONLY and attempt==0:
     self.trace.append({'kind':'mcp_retry','name':name,'reason':'Read-only transport failure'});continue
    raise MCPFailure(name,name not in self.READ_ONLY) from exc
@asynccontextmanager
async def connect(db_path=None):
 env={**{k:v for k,v in os.environ.items() if not(k.startswith(('GEMINI_','GROQ_')) and 'KEY' in k)},'PYTHONPATH':str(C.ROOT)+os.pathsep+os.environ.get('PYTHONPATH','')}
 if db_path:env['CIVICPULSE_DB']=str(Path(db_path).resolve())
 params=StdioServerParameters(command=sys.executable,args=['-m','civicpulse.mcp_server'],env=env,cwd=str(C.ROOT))
 async with stdio_client(params) as (r,w):
  async with ClientSession(r,w) as s:
   await s.initialize()
   advertised=await s.list_tools()
   yield ToolClient(s,{t.name for t in advertised.tools})
from . import llm,vision,planner
from .context import CaseContext
def mode():return llm.mode()
class DomainAgent:
 """All skill inputs are reconstructed from the same durable context revision."""
 def __init__(self,domain,tools,ctx):self.domain=domain;self.profile=C.REG['domain_agents'][domain];self.tools=tools;self.ctx=ctx
 async def skill(self,name,candidate_id=None,image_b64=None):
  if name not in self.profile['skills']:raise PermissionError(f'Skill {name} unavailable to {self.profile["id"]}')
  shared=await self.ctx.latest()
  r=shared['report'];loc=shared['location'];previous=shared.get('previous',{}).get('record');hist=shared.get('accountability',{})
  if name=='authority_lookup':args={'domain':r['domain'],'location':loc};key='authority'
  elif name=='search_incidents':args={'report':r};key='candidates'
  elif name=='compare_evidence':
   candidate=next(x for x in shared['candidates']['candidates'] if x['incident_id']==candidate_id)
   args={'report':r,'candidate':candidate};key=None
  elif name=='accountability_check':args={'incident_id':previous['incident_id'] if previous else None};key='accountability'
  elif name=='assess_risk':args={'domain':r['domain'],'text':r['text'],'location':loc,'previous':previous,'overdue':hist.get('overdue',False),'semantic_facts':r['semantic_facts']};key='risk'
  elif name=='independently_evaluate':args={'text':r['text'],'plan':shared['plan'],'location':loc,'duplicate_options':shared['duplicates']['options'],'previous':previous,'overdue':hist.get('overdue',False),'semantic_facts':r['semantic_facts']};key='policy_check'
  elif name=='commit_complaint':args={'report':r,'plan':shared['plan'],'location':loc,'evaluation':shared['evaluation'],'image_b64':image_b64};key=None
  else:raise ValueError('Unknown skill')
  out=await self.tools.call(name,**args)
  if key:await self.ctx.set(key,out)
  self.tools.trace.append({'kind':'context_handoff','name':name,'context_id':self.ctx.id,'revision':self.ctx.revision})
  return out
def cloud_context(shared):
 # No other citizen text, raw GPS, reporter IDs, raw images or officer notes transmitted.
 last=shared.get('previous',{}).get('record')
 prior=None if not last else {k:last.get(k) for k in ('incident_id','domain','status','priority','severity','created_at','deadline_at','unique_reporter_count','report_count','reported_deterioration','reported_chronic_history')}
 if prior:
  prior['risk_summary']={k:last.get('risk',{}).get(k) for k in ('priority','severity','facts','reported_chronic_or_repeat','reported_deterioration')}
  prior['evidence_timeline']=[{**{k:e.get(k) for k in ('timestamp','priority','severity','semantic_facts','visual_type')},'context_signals':{k:(e.get('context_signals') or {}).get(k) for k in ('reported_problem_days','reported_complaint_days','reported_repeat_complaint','claims_verified')}} for e in last.get('evidence_history',[])[-8:]]
 return {'intake':shared.get('intake'),'keyword_evidence':shared.get('keywords'),'image_quality':shared.get('image',{}).get('quality'),'local_vision':shared.get('vision'),'location':{k:shared.get('location',{}).get(k) for k in ('context','exposure','road_class','ward','demo')},'selected_agent':shared.get('dispatch'),'duplicate_matches':shared.get('duplicates',{}).get('options',[]),'previous_incident':prior,'accountability':{k:v for k,v in shared.get('accountability',{}).items() if k!='actions'},'proposed_plan':{**shared.get('plan',{}),'accountability':{k:v for k,v in shared.get('accountability',{}).items() if k!='actions'}},'quote_preview':shared.get('quote_preview'),'previous_retry':shared.get('retry')}
class CivicAgent:
 def __init__(self,client):self.tools=client
 async def report(self,**kwargs):
  start=len(self.tools.trace)
  try:return await self._report(**kwargs)
  except MCPFailure as exc:
   return {'status':'submission_unknown' if exc.uncertain_write else 'review','reason':f'MCP capability {exc.name} unavailable. '+('A mutation response may have been lost; check using the same request ID before retrying.' if exc.uncertain_write else 'No further registration action attempted.'),'request_id':kwargs.get('request_id'),'trace':self.tools.trace[start:]}
 async def _report(self,*,citizen_id,text='',location_id=None,lat=None,lon=None,accuracy_m=None,location_source=None,location_label=None,image_b64=None,asset_marker=None,request_id=None,allow_cloud=False,quantity_kg=None,distance_km=None,service_type=None,scope_confirmation=None,visual_confirmation=None,confirmed_image_facts=None,mutate_test=None):
  start=len(self.tools.trace)
  def output(result):return {**result,'trace':self.tools.trace[start:]}
  if not citizen_id.strip() or len(text)>4000:return output({'status':'clarify','reason':'Valid citizen identity and text under 4000 characters required'})
  report_id=request_id or C.uid('RPT')
  confirmations=sorted(set(confirmed_image_facts or []))
  raw={'text':text.strip(),'location_id':location_id,'lat':lat,'lon':lon,'accuracy_m':accuracy_m,'location_source':location_source,'location_label':location_label,'asset_marker':asset_marker,'image_digest':C.hashlib.sha256(image_b64.encode()).hexdigest() if image_b64 else None,'scope_confirmation':scope_confirmation,'visual_confirmation':visual_confirmation,'confirmed_image_facts':confirmations,'quantity_kg':quantity_kg,'distance_km':distance_km,'service_type':service_type}
  fingerprint=C.hashlib.sha256(C.dumps(raw).encode()).hexdigest()
  if request_id:
   old=await self.tools.call('lookup_submission',report_id=report_id,citizen_id=citizen_id,text=text.strip(),fingerprint=fingerprint)
   if old.get('found'):return output(old)
  ctx=await CaseContext.start(self.tools,citizen_id,{**raw,'report_id':report_id,'fingerprint':fingerprint})
  async def finish(result):
   if result.get('status') in ('review','clarify','blocked'):
    shared=await ctx.latest()
    readings=[shared.get('intake',{}).get('reading') or {},shared.get('blind_reading',{}).get('reading') or {}]
    possible=C.is_hazard(text) or result.get('possible_hazard') or any(r.get('intent')=='emergency' or any(f['tag'] in C.S.HAZARDS for f in r.get('facts',[])) for r in readings)
    if possible:
     queued=await self.tools.call('queue_verification',context_id=ctx.id,citizen_id=citizen_id,reason=result.get('reason','Potential hazard requires evidence review'),image_b64=image_b64)
     if queued.get('status')=='urgent_verification':
      await ctx.set('verification',queued);result={**result,**queued}
   return output(await ctx.finish(result))
  async def retry(failures,reason,attempt):
   dirty,record=planner.retry_record(failures,reason,attempt+1)
   await ctx.set('retry',record)
   self.tools.trace.append({'kind':'retry_plan','name':'dependency_invalidation',**record})
   return dirty
  async def reuse(stage,key):
   value=(await ctx.latest())[key]
   self.tools.trace.append({'kind':'skill_reused','name':stage,'context_revision':ctx.revision})
   return value
  async def evaluate(stage,first):
   # Blind reading is generated only after the first complete, policy-valid proposal.
   # It sees only original evidence and explicit citizen confirmations.
   saved=(await ctx.latest()).get('blind_reading')
   if saved:
    blind=saved['reading'];self.tools.trace.append({'kind':'skill_reused','name':'blind_evaluator','context_revision':ctx.revision})
   else:
    blind=await llm.generate('blind',{'text':text,'scope_confirmation':scope_confirmation,'visual_confirmation':visual_confirmation,'confirmed_image_facts':confirmations},image_b64)
    await ctx.set('blind_reading',{'reading':blind,'input_fingerprint':fingerprint})
    self.tools.trace.append({'kind':'model','name':'blind_evaluator','result_status':'sealed','context_revision':ctx.revision})
   payload={'original_text':text,'shared_context':cloud_context(await ctx.latest()),'sealed_reading':blind,'scope_confirmation':scope_confirmation,'visual_confirmation':visual_confirmation,'confirmed_image_facts':confirmations,'context_revision':ctx.revision}
   if stage=='service_audit':payload['tariff']=C.REG['tariff']
   verdict=await llm.generate(stage,payload,None)
   return {**verdict,'reading':blind}
  keywords=await self.tools.call('analyze_keywords',text=text)
  await ctx.set('keywords',keywords)
  emergency_guidance='Possible immediate hazard: stay away and contact appropriate emergency services directly. Demo does not dispatch assistance.'
  guidance=emergency_guidance if C.is_hazard(text) else None
  image=None;visual={'status':'not_requested','supported':False}
  if image_b64:
   try:image=await self.tools.call('inspect_image',image_b64=image_b64)
   except Exception:return await finish({'status':'clarify','reason':'Invalid or unsupported image. Provide valid JPEG/PNG under 5 MB.'})
   await ctx.set('image',image)
   if not image['quality']['usable']:return await finish({'status':'clarify','reason':'Image quality insufficient; provide clear photo','quality':image['quality'],'guidance':guidance})
   visual=vision.local_recognize(image_b64);await ctx.set('vision',visual)
  local=C.interpret(text,scope_confirmation=scope_confirmation)
  if mode() not in ('offline','gemini','groq'):return await finish({'status':'review','reason':'Unsupported LLM mode'})
  if keywords.get('uncertain_hazard'):return await finish({'status':'review','reason':'Citizen expresses uncertainty about a possible immediate hazard; verify before registration','possible_hazard':True,'guidance':emergency_guidance})
  if mode() in ('gemini','groq') and not allow_cloud:return await finish({'status':'review','reason':'Cloud mode needs consent; no model or registration called','guidance':guidance})
  dirty=set(planner.ALL)
  for attempt in range(C.REG['max_retries']+1):
   # Only rerun the intake model when its evidence interpretation is invalidated.
   if 'intent' in dirty:
    first=None
    try:
     if mode() in ('gemini','groq'):
      retry_feedback=(await ctx.latest()).get('retry') if attempt else None
      first=await llm.generate('intent',{'retry_feedback':retry_feedback,'text':text,'scope_confirmation':scope_confirmation,'visual_confirmation':visual_confirmation,'confirmed_image_facts':confirmations,'image_quality':image.get('quality') if image else None,'local_vision_advisory':visual,'keyword_evidence':keywords},image_b64)
      reading=llm.provisional(first,text,bool(image_b64),local,scope_confirmation,visual_confirmation,confirmations,visual)
     else:first=None;reading={'status':'ok','interpretation':local}
    except Exception as exc:
     print(f'[CivicPulse] intake error: {type(exc).__name__}: {str(exc)[:300]}',file=sys.stderr,flush=True)
     if first:await ctx.set('intake',{'attempt':attempt+1,'reading':first,'status':'review','reason':'Invalid grounding'})
     return await finish({'status':'review','reason':f'Intake model unavailable or invalid ({type(exc).__name__})','guidance':guidance})
    await ctx.set('intake',{'attempt':attempt+1,'reading':first,'interpretation':reading.get('interpretation'),'status':reading['status'],'reason':reading.get('reason')})
   else:
    saved=await reuse('intent','intake');first=saved['reading'];reading={'status':saved['status'],'interpretation':saved['interpretation'],'reason':saved.get('reason')}
   if reading['status']!='ok':return await finish({**reading,'guidance':emergency_guidance if reading.get('possible_hazard') or guidance else None})
   initial=reading['interpretation'];guidance=emergency_guidance if initial['hazard'] else None
   if 'intent' in dirty:self.tools.trace.append({'kind':'model' if first else 'rules','name':'intent_domain_scope','result_status':initial['intent'],'attempt':attempt+1,'context_revision':ctx.revision})
   if scope_confirmation and initial.get('scope') not in ('unknown',scope_confirmation):return await finish({'status':'clarify','reason':'Explicit scope confirmation conflicts with interpretation','guidance':guidance})
   if initial['intent'] in ('clarification','status_query'):return await finish({'status':'clarify','question':initial.get('question') or 'Provide issue details or incident ID through status endpoint.','guidance':guidance})
   if 'resolve_location' in dirty:
    loc=await self.tools.call('resolve_location',location_id=location_id,lat=lat,lon=lon,accuracy_m=accuracy_m,image=image,location_source=location_source,location_label=location_label)
    await ctx.set('location',loc)
   else:loc=await reuse('resolve_location','location')
   if not loc['ok']:return await finish({'status':'clarify','reason':loc['reason'],'guidance':guidance})
   domain=initial['domain']
   if domain=='personal_service':
    if quantity_kg is None or distance_km is None:return await finish({'status':'clarify','question':'Confirm quantity in kg and demo travel distance in km.'})
    stype=service_type or ('event_waste' if C.matches(text,[r'wedding|event|reception|hall']) else 'construction_debris' if C.matches(text,[r'construction|renovat|rubble|debris']) else 'garden_waste' if C.matches(text,[r'garden|branches|pruning']) else 'bulky_items' if C.matches(text,[r'furniture|mattress|sofa']) else 'ewaste' if C.matches(text,[r'e-waste|electronic|computers?|laptops?']) else 'bulk_household_waste')
    preview=C.service_quote_preview(stype,quantity_kg,distance_km);await ctx.set('dispatch',{'agent':'service_agent','attempt':attempt+1});await ctx.set('quote_preview',preview)
    if preview['status']!='quoted':return await finish(preview)
    if first:
     try:
      final=await evaluate('service_audit',first)
      verification=llm.validate_final(first,final,text,bool(image_b64),local,scope_confirmation,visual_confirmation,confirmations,visual)
     except Exception as exc:
      print(f'[CivicPulse] service_audit error: {type(exc).__name__}: {str(exc)[:300]}',file=sys.stderr,flush=True)
      return await finish({'status':'review','reason':f'Final service evaluation unavailable or invalid ({type(exc).__name__})'})
     await ctx.set('final_audit',final);await ctx.set('evaluation',verification)
     self.tools.trace.append({'kind':'evaluation','name':'private_service_final_audit','result_status':final['decision'],'context_revision':ctx.revision})
     if verification['status']!='ok':
      if verification['status']=='retry' and attempt<C.REG['max_retries']:dirty=await retry(verification.get('failed_skills'),verification['reason'],attempt);continue
      return await finish({'status':'clarify' if verification['status']=='clarify' else 'review','reason':verification['reason']})
    q=await self.tools.call('quote_service',citizen_id=citizen_id,service_type=stype,quantity_kg=quantity_kg,distance_km=distance_km,location=loc,request_id=report_id,context_id=ctx.id,image_b64=image_b64)
    await ctx.set('quote',q)
    if q.get('status')=='quoted' and (q['amount_inr']!=preview['amount_inr'] or q['vehicle']['capacity_kg']<quantity_kg):return await finish({'status':'review','reason':'Quote differs from deterministic policy; do not pay'})
    return await finish({'agent':'service_agent','interpretation':initial,**q})
   if domain not in C.REG['domain_agents']:return await finish({'status':'review','reason':'Unknown domain','guidance':guidance})
   specialist=DomainAgent(domain,self.tools,ctx);agent=specialist.profile['id'];await ctx.set('dispatch',{'agent':agent,'domain':domain,'attempt':attempt+1,'enabled_skills':specialist.profile['skills']})
   report={'context_id':ctx.id,'report_id':report_id,'citizen_id':citizen_id,'text':text.strip() or 'Image-derived observation: '+initial.get('visual_type','unknown'),'raw_text':text.strip(),'fingerprint':fingerprint,'semantic_facts':initial.get('semantic_facts',[]),'semantic_evidence':initial.get('evidence_summary',[]),'semantic_reading':first,'scope_confirmation':scope_confirmation,'visual_confirmation':visual_confirmation,'confirmed_image_facts':confirmations,'vision_result':visual,'domain':domain,'lat':loc['lat'],'lon':loc['lon'],'location':loc,'asset_marker':asset_marker,'image':image,'capture_location_source':loc['source']}
   await ctx.set('report',report)
   auth=await specialist.skill('authority_lookup') if 'authority_lookup' in dirty else await reuse('authority_lookup','authority')
   candidates=(await specialist.skill('search_incidents') if 'search_incidents' in dirty else await reuse('search_incidents','candidates'))['candidates']
   if 'compare_evidence' in dirty:
    if not candidates:self.tools.trace.append({'kind':'skill_skipped','name':'compare_evidence','reason':'No nearby same-domain candidates'})
    opts=[await specialist.skill('compare_evidence',candidate_id=x['incident_id']) for x in candidates];await ctx.set('duplicates',{'options':opts})
   else:opts=(await reuse('compare_evidence','duplicates'))['options']
   merges=[o for o in opts if o['decision']=='merge'];uncertain=[o for o in opts if o['decision']=='review']
   if len(merges)>1 or (not merges and uncertain):return await finish({'status':'review','reason':'Possible duplicate requiring confirmation','candidates':opts,'guidance':guidance,'agent':agent})
   chosen=merges[0]['candidate_id'] if merges else None;previous=next((r for r in candidates if r['incident_id']==chosen),None)
   await ctx.set('previous',{'record':previous})
   if 'accountability_check' in dirty:
    if previous:hist=await specialist.skill('accountability_check')
    else:
     hist={'applicable':False,'legal_negligence':None};await ctx.set('accountability',hist)
     self.tools.trace.append({'kind':'skill_skipped','name':'accountability_check','reason':'No existing incident; reported chronicity still evaluated'})
   else:hist=await reuse('accountability_check','accountability')
   risk=await specialist.skill('assess_risk') if 'assess_risk' in dirty else await reuse('assess_risk','risk')
   plan={'action':'merge' if chosen else 'create','incident_id':chosen,'domain':domain,'authority':C.routed_authority(domain,loc,previous) if previous else auth,'risk':risk,'fee_inr':0,'accountability':hist}
   if mutate_test and attempt==0:plan=mutate_test(plan)
   await ctx.set('plan',plan)
   ev=await specialist.skill('independently_evaluate')
   if ev['decision']!='PASS':
    self.tools.trace.append({'kind':'evaluation','name':'deterministic_policy','result_status':ev['decision'],'attempt':attempt+1})
    if attempt<C.REG['max_retries']:dirty=await retry(ev['failed_skills'],ev['summary'],attempt);continue
    return await finish({'status':'review','reason':'Policy correction budget exhausted','evaluation':ev,'guidance':guidance,'interpretation_confidence':first['confidence'] if first else 'rule_supported_not_calibrated'})
   if first:
    # LLM2: independent original-evidence reading and evaluation AFTER all domain skills.
    try:
     shared=await ctx.latest()
     final=await evaluate('audit',first)
     verification=llm.validate_final(first,final,text,bool(image_b64),local,scope_confirmation,visual_confirmation,confirmations,visual)
    except Exception as exc:
     print(f'[CivicPulse] final_audit error: {type(exc).__name__}: {str(exc)[:300]}',file=sys.stderr,flush=True)
     return await finish({'status':'review','reason':f'Final LLM evaluation unavailable or invalid ({type(exc).__name__})','guidance':guidance})
    await ctx.set('final_audit',final)
    self.tools.trace.append({'kind':'evaluation','name':'final_llm_audit','result_status':final['decision'],'verification':verification['status'],'attempt':attempt+1,'context_revision':ctx.revision})
    if verification['status']!='ok':
     await ctx.set('evaluation',verification)
     if verification['status']=='retry' and attempt<C.REG['max_retries']:dirty=await retry(verification.get('failed_skills'),verification['reason'],attempt);continue
     return await finish({'status':'clarify' if verification['status']=='clarify' else 'review','reason':verification['reason'],'guidance':guidance})
    report['final_audit']=final;await ctx.set('report',report)
    ev={'decision':'PASS','summary':final['summary'],'failed_skills':[],'mode':'final independent LLM plus deterministic replay'}
   await ctx.set('evaluation',ev)
   outcome=await specialist.skill('commit_complaint',image_b64=image_b64)
   # A stale transaction is known not to have written. Refresh candidate/history/risk only.
   if outcome.get('status') in ('review','blocked') and outcome.get('reason') in ('Duplicate evidence changed or ambiguous; re-evaluate.','Candidate needs reassessment before creating a new incident.','Priority changed; re-evaluate') and attempt<C.REG['max_retries']:
    dirty=await retry(['search_incidents'],outcome['reason'],attempt);continue
   await self.tools.call('record_trace',entity_id=outcome.get('incident_id',report_id),trace=self.tools.trace[start:])
   return await finish({**outcome,'agent':agent,'interpretation':initial,'duplicate_assessment':opts,'risk':risk,'accountability':hist,'evaluation':ev,'guidance':guidance,'interpretation_confidence':first['confidence'] if first else 'rule_supported_not_calibrated'})
  return await finish({'status':'review','reason':'Bounded correction attempts exhausted','guidance':guidance})
 async def payment(self,**kwargs):return await self.tools.call('simulate_payment',**kwargs)
 async def officer(self,**kwargs):return await self.tools.call('officer_action',**kwargs)
 async def dispute(self,**kwargs):return await self.tools.call('citizen_dispute',**kwargs)
 async def monitor(self):return await self.tools.call('monitor_deadlines')
