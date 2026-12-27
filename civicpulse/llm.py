"""Strict Gemini/Groq adapters: extraction, blind re-extraction and audit, never writes."""
from __future__ import annotations
import os,re,json,base64,io,asyncio
from typing import Literal
from pathlib import Path
from pydantic import BaseModel,ConfigDict,Field
import httpx
from PIL import Image,ImageOps
from . import semantic as S
ROOT=Path(__file__).resolve().parents[1]
Intent=Literal['public_grievance','personal_service','status_query','clarification','emergency']
Domain=Literal['garbage','road','water','sewage','electrical','environment','compliance','personal_service','unknown']
FactName=Literal['active_fire','live_electrical','open_manhole_traffic','immediate_traffic','blocked_access','large_extent','overflow','service_outage','trip_hazard','worsening','contamination']
Visual=Literal['waste_heap','road_defect','water_leak','sewage_overflow','electrical_defect','environmental_hazard','public_obstruction','unknown']
class Strict(BaseModel):
 model_config=ConfigDict(extra='forbid',strict=True)
class Fact(Strict):
 tag:FactName
 source:Literal['text','image']
 quote:str=Field(min_length=1,max_length=240)
class Reading(Strict):
 intent:Intent
 domain:Domain
 scope:Literal['public','private','unknown']
 confidence:Literal['high','medium','low']
 domain_quote:str=Field(max_length=240)
 visual_type:Visual
 facts:list[Fact]=Field(max_length=12)
 clarification_question:str=Field(max_length=300)
 reported_problem_duration_quote:str=Field(default="",max_length=240)
 reported_complaint_duration_quote:str=Field(default="",max_length=240)
 reported_quantity_quote:str=Field(default="",max_length=240)
class Audit(Strict):
 decision:Literal['PASS','RETRY','CLARIFY','HUMAN_REVIEW']
 failed_skills:list[Literal['intent','resolve_location','authority_lookup','search_incidents','compare_evidence','assess_risk','accountability_check','policy']]=Field(max_length=8)
 summary:str=Field(min_length=1,max_length=2000)
class FinalAudit(Audit):
 # Independent re-reading belongs here, AFTER skills and proposed action.
 reading:Reading
def provisional(raw,text,has_image,local,scope_confirmation,visual_confirmation=None,confirmed_image_facts=None,vision_result=None):
 """Initial LLM extraction, not final approval; no second model used at intake."""
 r=validated_reading(raw,text,has_image);vision_result=vision_result or {}
 if r.confidence=='low' or r.intent=='clarification':return {'status':'clarify','reason':r.clarification_question or 'Context insufficient','possible_hazard':r.intent=='emergency' or any(f.tag in S.HAZARDS for f in r.facts)}
 if scope_confirmation and r.scope!='unknown' and scope_confirmation!=r.scope:return {'status':'clarify','reason':'Explicit scope conflicts with intake'}
 if local['hazard'] and r.intent!='emergency':return {'status':'review','reason':'Intake cannot downgrade explicit immediate hazard','possible_hazard':True}
 if r.intent in ('public_grievance','emergency'):
  if r.domain not in ('garbage','road','water','sewage','electrical','environment','compliance') or local['intent']=='personal_service':return {'status':'review','reason':'Public/private or domain conflict'}
  if local['domain'] not in ('unknown',r.domain) and local['intent'] in ('public_grievance','emergency'):return {'status':'review','reason':'Text rules and intake disagree'}
  if local['scope']=='unknown' and scope_confirmation!='public':return {'status':'clarify','reason':'Confirm public scope'}
  if not r.domain_quote and not(has_image and S.VISUAL_DOMAINS.get(r.visual_type)==r.domain):return {'status':'review','reason':'No grounded domain evidence'}
 elif r.intent=='personal_service':
  if local['intent'] in ('public_grievance','emergency') or scope_confirmation=='public':return {'status':'review','reason':'Public/private conflict'}
  if local['scope']!='private' and scope_confirmation!='private':return {'status':'clarify','reason':'Confirm dedicated private collection'}
 if visual_confirmation and visual_confirmation!=r.visual_type:return {'status':'review','reason':'Citizen confirmed visual type differs from intake'}
 if has_image and vision_result.get('supported') and vision_result.get('type')!=r.visual_type and r.visual_type!='unknown':return {'status':'review','reason':'Local vision and intake disagree'}
 # Visual-only defect needs independent pixel-semantic corroboration or explicit citizen confirmation.
 image_only_domain= r.intent in ('public_grievance','emergency') and (not text.strip() or (not r.domain_quote and local.get('domain')=='unknown'))
 if image_only_domain and not (visual_confirmation==r.visual_type or (vision_result.get('supported') and vision_result.get('type')==r.visual_type)):
  possible=any(f.tag in S.HAZARDS for f in r.facts if f.source=='image')
  return {'status':'clarify','reason':'Confirm detected visual type before registration; local semantic vision unavailable or insufficient','proposed_visual_type':r.visual_type,'possible_hazard':possible,'proposed_visual_facts':[f.tag for f in r.facts if f.source=='image']}
 tags=set();claims=[]
 compatibility={'active_fire':{'environment','garbage'},'live_electrical':{'electrical'},'open_manhole_traffic':{'sewage'},'immediate_traffic':{'road'}}
 if any(f.tag in compatibility and r.domain not in compatibility[f.tag] for f in r.facts):return {'status':'review','reason':'Hazard and domain conflict','possible_hazard':True}

 confirmed=set(confirmed_image_facts or [])
 if not confirmed<=S.ALL_FACTS:raise ValueError('Unknown image fact confirmation')
 for f in r.facts:
  if f.source=='text':
   if f.tag not in S.facts(text):
    if f.tag in S.HAZARDS:return {'status':'review','reason':'Intake text fact lacks affirmative policy evidence','unsupported_fact_tags':[f.tag]}
    # Non-hazard synonym whose verbatim, non-negated quote passed validated_reading: skip tag instead of rejecting the complaint.
    continue
  elif f.tag not in S.facts(text) and f.tag not in confirmed and not (vision_result.get('impact_supported') and vision_result.get('impact')==f.tag):
   if f.tag in S.HAZARDS:
    return {'status':'clarify','reason':'Confirm the proposed visible impact before it can affect priority','proposed_visual_type':r.visual_type,'proposed_visual_facts':[x.tag for x in r.facts if x.source=='image'],'possible_hazard':True}
   # Do not let an unconfirmed non-hazard image tag silently escalate priority OR block registration.
   continue
  tags.add(f.tag);claims.append({'tag':f.tag,'source':f.source,'quote':f.quote,'basis':'text_policy' if f.source=='text' else 'citizen_or_local_vision_corroboration'})
 hazard=local['hazard'] or bool(tags & set(S.HAZARDS))
 if r.intent=='emergency' and not hazard:return {'status':'review','reason':'Emergency lacks grounded hazard','possible_hazard':True}
 return {'status':'ok','interpretation':{**local,'intent':'emergency' if hazard else r.intent,'domain':r.domain,'scope':r.scope,'hazard':hazard,'question':r.clarification_question or None,'classification_source':'first LLM extraction + local evidence and vision policy (provisional)','semantic_facts':sorted(tags),'visual_type':r.visual_type,'evidence_summary':claims,'evidence_support':'provisional','context_signals':S.context_signals(text,r.domain),'llm_context_quotes':{'problem_duration':r.reported_problem_duration_quote,'complaint_duration':r.reported_complaint_duration_quote,'quantity':r.reported_quantity_quote}},'reading':r.model_dump()}
def validate_final(first,final,text,has_image,local,scope_confirmation,visual_confirmation,confirmed_image_facts,vision_result):
 audit=FinalAudit.model_validate(final)
 if audit.decision!='PASS':return {'status':'retry' if audit.decision=='RETRY' else 'clarify' if audit.decision=='CLARIFY' else 'review','reason':audit.summary,'failed_skills':audit.failed_skills,'possible_hazard':audit.reading.intent=='emergency' or any(f.tag in S.HAZARDS for f in audit.reading.facts)}
 initial=provisional(first,text,has_image,local,scope_confirmation,visual_confirmation,confirmed_image_facts,vision_result)
 independent=provisional(audit.reading.model_dump(),text,has_image,local,scope_confirmation,visual_confirmation,confirmed_image_facts,vision_result)
 if initial['status']!='ok' or independent['status']!='ok':return {'status':'review','reason':'Final independent reading did not pass grounded evidence policy','possible_hazard':bool(initial.get('possible_hazard') or independent.get('possible_hazard'))}
 a,b=initial['interpretation'],independent['interpretation']
 if any(a[k]!=b[k] for k in ('intent','domain','scope','semantic_facts')) or (has_image and a['visual_type']!=b['visual_type']):
  return {'status':'retry','reason':'Final evaluation disagrees on interpretation or risk facts; rerun intake and affected skills','failed_skills':['intent'],'possible_hazard':bool(a['hazard'] or b['hazard'])}
 a_haz={(x['tag'],x['source']) for x in a['evidence_summary'] if x['tag'] in S.HAZARDS}
 b_haz={(x['tag'],x['source']) for x in b['evidence_summary'] if x['tag'] in S.HAZARDS}
 if a_haz!=b_haz:
  return {'status':'retry','reason':'Final evaluation disagrees on hazard evidence provenance','failed_skills':['intent'],'possible_hazard':True}
 return {'status':'ok','interpretation':a}
def mode():return os.getenv('CIVICPULSE_LLM_MODE','offline').lower()
def _groq_http_client():return httpx.AsyncClient(timeout=35)
def model_id(stage):
 provider='GROQ' if mode()=='groq' else 'GEMINI'
 return os.getenv(provider+'_'+('INTENT' if stage=='intent' else 'EVALUATOR')+'_MODEL') or os.getenv(provider+'_MODEL') or ('qwen/qwen3.8-27b' if provider=='GROQ' else None)
def validated_reading(raw,text,has_image):
 r=Reading.model_validate(raw)
 for q in (r.reported_problem_duration_quote,r.reported_complaint_duration_quote,r.reported_quantity_quote):
  if q and S.normalize(q) not in S.normalize(text):raise ValueError('Context duration or magnitude quote is not literal citizen evidence')
 if r.visual_type!='unknown' and not has_image:raise ValueError('Unsupported visual observation')
 if r.domain_quote and S.normalize(r.domain_quote) not in S.normalize(text):raise ValueError('Domain evidence not present verbatim')
 if r.intent in ('public_grievance','emergency') and r.scope!='public':raise ValueError('Public/emergency reading must have public scope')
 if r.intent=='personal_service' and (r.scope!='private' or r.domain!='personal_service'):raise ValueError('Inconsistent service reading')
 for f in r.facts:
  if f.source=='image' and (not has_image or f.tag in ('worsening','service_outage')):raise ValueError('Unsupported image fact; a single photo cannot prove deterioration or service outage')
  if f.source=='text':
   if S.normalize(f.quote) not in S.normalize(text):raise ValueError('Fact quote not present verbatim')
   # Require an affirmative span including context. The local parser's negative evidence protects recognized facts.
   if re.search(r"\b(?:no longer|not|never|without|isn't|aren't|wasn't|weren't)\b",S.normalize(f.quote)) or (re.match(r'\bno\b',S.normalize(f.quote)) and f.tag!='service_outage'):raise ValueError('Negated quote cannot establish affirmative fact')
   if f.tag in S.HAZARDS and f.tag not in S.facts(text):raise ValueError('Text hazard does not pass deterministic safety evidence')
 return r
async def generate(stage,context,image_b64=None):
 """Use JSON Schema response format + local strict validation. API key stays local."""
 prompt_name={'intent':'intent.txt','blind':'blind_evaluate.txt','audit':'evaluate.txt','service_audit':'service_audit.txt'}[stage]
 schema_cls=Audit if stage in ('audit','service_audit') else Reading
 if mode()=='groq':
  from groq import AsyncGroq
  key=os.getenv('GROQ_INTENT_API_KEY' if stage=='intent' else 'GROQ_EVALUATOR_API_KEY') or os.getenv('GROQ_API_KEY')
  model=model_id(stage)
  if not key:raise ValueError('Set GROQ_INTENT_API_KEY and GROQ_EVALUATOR_API_KEY or GROQ_API_KEY in .env')
  if not model or not re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?',model):raise ValueError('Invalid Groq model identifier')
  system=(ROOT/'prompts'/prompt_name).read_text()+'\nReturn ONLY a JSON object satisfying this schema (validated locally): '+json.dumps(schema_cls.model_json_schema(),ensure_ascii=False)
  payload=json.dumps(context,ensure_ascii=False,default=str)
  content=payload
  if image_b64:
   with Image.open(io.BytesIO(base64.b64decode(image_b64,validate=True))) as im:
    im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1600,1600));out=io.BytesIO();im.save(out,format='JPEG',quality=85)
   content=[{'type':'text','text':payload},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(out.getvalue()).decode()}}]
  # Stream text and image requests through Groq's async SDK without blocking the API loop.
  for attempt in range(3):
   try:
    async with AsyncGroq(api_key=key,timeout=45,max_retries=0,http_client=_groq_http_client()) as client:
     completion=await client.chat.completions.create(model=model,messages=[{'role':'system','content':system},{'role':'user','content':content}],response_format={'type':'json_object'},temperature=0.6,max_completion_tokens=2048,top_p=0.95,reasoning_effort='default',stream=True,stop=None)
     answer=[];finish_reason=None
     async for chunk in completion:
      if not chunk.choices:continue
      choice=chunk.choices[0]
      if choice.delta.content:
       answer.append(choice.delta.content)
      if choice.finish_reason is not None:
       finish_reason=choice.finish_reason
     if finish_reason!='stop' or not answer:raise ValueError('Incomplete, refused or non-JSON model response')
     return schema_cls.model_validate_json(''.join(answer)).model_dump()
   except Exception as exc:
    resp=getattr(exc,'response',None)
    status=getattr(exc,'status_code',None) or (resp.status_code if resp is not None else None)
    msg=str(exc)
    is_real_rl=status==429 and resp is not None and ('rate_limit_exceeded' in msg or 'retry-after' in {k.lower() for k in resp.headers})
    if not is_real_rl or attempt==2:raise
    wait=None
    ra=resp.headers.get('retry-after')
    if ra:
     try:wait=float(ra)
     except ValueError:wait=None
    if wait is None:
     m=re.search(r'try again in\s+([0-9.]+)\s*s',msg,re.I)
     wait=float(m.group(1)) if m else 5.0
    await asyncio.sleep(max(1.0,min(wait+0.5,25.0)))
 key=(os.getenv('GEMINI_EVALUATOR_API_KEY') if stage!='intent' else os.getenv('GEMINI_INTENT_API_KEY')) or os.getenv('GEMINI_API_KEY');model=model_id(stage)
 if not key or not model:raise ValueError('Set GEMINI_API_KEY and GEMINI_MODEL or stage-specific model IDs in .env')
 if not re.fullmatch(r'[A-Za-z0-9_.-]+',model):raise ValueError('Invalid model identifier')
 parts=[{'text':json.dumps(context,ensure_ascii=False,default=str)}]
 if image_b64:
  with Image.open(io.BytesIO(base64.b64decode(image_b64,validate=True))) as im:
   im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1600,1600));out=io.BytesIO();im.save(out,format='JPEG',quality=85)
  parts.append({'inlineData':{'mimeType':'image/jpeg','data':base64.b64encode(out.getvalue()).decode()}})
 body={'systemInstruction':{'parts':[{'text':(ROOT/'prompts'/prompt_name).read_text()}]},'contents':[{'role':'user','parts':parts}],'generationConfig':{'responseMimeType':'application/json','responseJsonSchema':schema_cls.model_json_schema(),'temperature':0,'maxOutputTokens':2048}}
 async with httpx.AsyncClient(timeout=35) as client:
  response=await client.post(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',headers={'x-goog-api-key':key},json=body)
  response.raise_for_status()
  candidate=response.json()['candidates'][0]
  if candidate.get('finishReason') not in (None,'STOP'):raise ValueError('Incomplete model response')
  answer=''.join(p.get('text','') for p in candidate['content']['parts'] if not p.get('thought'))
 return schema_cls.model_validate_json(answer).model_dump()
