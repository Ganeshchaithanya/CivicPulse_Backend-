"""V4 simulated LLM transport, real domain skills, shared context and SQLite.
The mock provider returns authored readings, not real inference.
"""
import os,sys,json,io,base64,asyncio,tempfile,sqlite3
from pathlib import Path
from unittest.mock import patch
import httpx
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from civicpulse import llm,core as C
from civicpulse.agents import connect,CivicAgent
RESULTS=[]
PROVIDER=os.getenv("CIVICPULSE_TEST_PROVIDER","groq")
def check(name,condition,detail=None):
 RESULTS.append({'test':name,'status':'PASS' if condition else 'FAIL','detail':detail})
 print('PASS' if condition else 'FAIL',name,flush=True)
 if not condition:print('FAIL_DETAIL',json.dumps(detail,ensure_ascii=False,default=str),flush=True)
def reading(domain='road',quote='pothole',intent='public_grievance',scope='public',visual='unknown',facts=None,confidence='high'):
 return {'intent':intent,'domain':domain,'scope':scope,'confidence':confidence,'domain_quote':quote,'visual_type':visual,'facts':facts or [],'clarification_question':''}
def audit(r,decision='PASS',skills=None):
 return {'decision':decision,'failed_skills':skills or [],'summary':'Reviewed original evidence and final context.'}
def pic(blank=False,after=False):
 im=Image.new('RGB',(220,160),'#9fa4a4')
 if not blank:
  d=ImageDraw.Draw(im);d.rectangle((0,0,220,60),fill='#b6ccc4');d.rectangle((0,60,220,160),fill='#605a52')
  if not after:
   for x,y in ((10,90),(34,120),(66,92),(100,109),(142,78)):d.ellipse((x,y,x+30,y+25),fill='#e8ce91')
  else:d.line((0,115,220,115),fill='white',width=4)
 b=io.BytesIO();im.save(b,format='PNG');return base64.b64encode(b.getvalue()).decode()
async def suite(db):
 os.environ.update(CIVICPULSE_LLM_MODE=PROVIDER,GEMINI_API_KEY='not-a-real-key',GEMINI_MODEL='mock-intake',GEMINI_EVALUATOR_MODEL='mock-final',GEMINI_INTENT_API_KEY='',GEMINI_EVALUATOR_API_KEY='',CIVICPULSE_VISION_MODEL_PATH='')
 os.environ.update(GROQ_INTENT_API_KEY='mock-intent-key',GROQ_EVALUATOR_API_KEY='mock-eval-key',GROQ_MODEL='mock/shared',GROQ_INTENT_MODEL='mock/intake',GROQ_EVALUATOR_MODEL='mock/eval',GROQ_API_KEY='')
 queue=[];calls=[];scenario_results=[]
 real=httpx.AsyncClient
 def handler(req):
  body=json.loads(req.content);assert queue,'Unexpected model request'
  stage,response=queue.pop(0)
  if PROVIDER=='groq':
   assert str(req.url)=='https://api.groq.com/openai/v1/chat/completions'
   assert req.headers['authorization']==('Bearer mock-intent-key' if stage=='intent' else 'Bearer mock-eval-key')
   assert body['model']==('mock/intake' if stage=='intent' else 'mock/eval')
   assert body['response_format']=={'type':'json_object'} and body['messages'][0]['role']=='system' and body['stream'] is True
   assert body['temperature']==0.6 and body['top_p']==0.95 and body['reasoning_effort']=='default'
   prompt=body['messages'][0]['content']
   from civicpulse.llm import Reading,Audit
   schema=(Audit if stage in ('audit','service_audit') else Reading).model_json_schema()
   assert json.dumps(schema,ensure_ascii=False) in prompt
   content=body['messages'][1]['content']
   if isinstance(content,list):
    assert content[1]['type']=='image_url' and content[1]['image_url']['url'].startswith('data:image/jpeg;base64,')
    # Verify JPEG actually arrives, sanitized of EXIF.
    with Image.open(io.BytesIO(base64.b64decode(content[1]['image_url']['url'].split(',',1)[1]))) as im:
     assert im.format=='JPEG' and not im.getexif()
    content=content[0]['text']
   context=json.loads(content)
  else:
   assert req.headers['x-goog-api-key']=='not-a-real-key'
   assert body['generationConfig']['responseMimeType']=='application/json' and 'responseJsonSchema' in body['generationConfig']
   prompt=body['systemInstruction']['parts'][0]['text']
   assert ('mock-intake' if stage=='intent' else 'mock-final') in str(req.url)
   context=json.loads(body['contents'][0]['parts'][0]['text'])
  assert {'intent':'intake evidence interpreter','blind':'independent blind evidence reader','audit':'independent evaluation LLM','service_audit':'Final independent private municipal collection evaluation LLM'}[stage] in prompt
  if stage=='blind':assert set(context)=={'text','scope_confirmation','visual_confirmation','confirmed_image_facts'}
  if stage in ('audit','service_audit'):assert 'sealed_reading' in context
  if stage=='audit':assert context['shared_context']['proposed_plan']['risk']['priority'] and context['shared_context']['selected_agent']['agent'] and context['context_revision']>5
  if stage=='service_audit':assert context['shared_context']['quote_preview']['status']=='quoted'
  calls.append({'stage':stage,'context':context,'response':response})
  if isinstance(response,int):return httpx.Response(response,json={'error':'simulated outage'})
  if PROVIDER=='groq':
   model=body['model'];encoded=json.dumps(response)
   midpoint=len(encoded)//2
   chunks=[{'id':'mock','object':'chat.completion.chunk','created':0,'model':model,'choices':[{'index':0,'delta':{'content':encoded[:midpoint]},'finish_reason':None}]},{'id':'mock','object':'chat.completion.chunk','created':0,'model':model,'choices':[{'index':0,'delta':{'content':encoded[midpoint:]},'finish_reason':None}]},{'id':'mock','object':'chat.completion.chunk','created':0,'model':model,'choices':[{'index':0,'delta':{},'finish_reason':'stop'}]}]
   stream=''.join('data: '+json.dumps(chunk)+'\n\n' for chunk in chunks)+'data: [DONE]\n\n'
   return httpx.Response(200,headers={'content-type':'text/event-stream'},content=stream)
  return httpx.Response(200,json={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(response)}]}}]})
 def mock_client(*a,**kw):return real(*a,**kw,transport=httpx.MockTransport(handler))
 async with connect(db) as tools:
  agent=CivicAgent(tools)
  async def go(name,req,text,loc,fixtures,expected,*,citizen='test-a',marker=None,photo=None,extra=lambda r:True,**kw):
   queue.clear();queue.extend(fixtures);start=len(calls)
   result=await agent.report(citizen_id=citizen,request_id=req,text=text,location_id=loc,asset_marker=marker or req,image_b64=photo,allow_cloud=True,**kw)
   passed=all(result.get(k)==v for k,v in expected.items()) and not queue and extra(result)
   check(name,passed,{'expected':expected,'actual':{k:result.get(k) for k in expected},'context_id':result.get('context_id'),'calls':[x['stage'] for x in calls[start:]],'remaining_mock_calls':len(queue),'reason':result.get('reason')})
   scenario_results.append({'name':name,'expected':expected,'passed':passed,'actual':result,'mock_calls':calls[start:]})
   queue.clear();return result
  def stages(x,y=None):return [('intent',x),('blind',y or x),('audit',audit(y or x))]
  road=reading();garbage=reading(domain='garbage',quote='Garbage',visual='waste_heap')
  roadtext='A pothole on the public road.'
  mock_http=patch.object(llm,'_groq_http_client',mock_client) if PROVIDER=='groq' else patch.object(llm.httpx,'AsyncClient',mock_client)
  with mock_http:
   r=await go('only intake then final evaluator AFTER tools','road1',roadtext,'DEMO-HIGHWAY',stages(road),{'status':'registered','priority':'P1'},extra=lambda x:len([t for t in x['trace'] if t.get('name')=='final_llm_audit'])==1 and any(t.get('kind')=='skill_skipped' and t.get('name')=='compare_evidence' for t in x['trace']) and any(t.get('name')=='analyze_keywords' for t in x['trace']))
   first=r.get('context_id')
   st=await tools.call('context_status',context_id=first,citizen_id='test-a')
   ss=[x['stage'] for x in st.get('stages',[])]
   check('shared persisted stages ordered and complete',all(k in ss for k in ['intake','authority','candidates','duplicates','accountability','risk','plan','policy_check','blind_reading','final_audit','evaluation','outcome']) and ss.index('intake')<ss.index('risk')<ss.index('policy_check')<ss.index('blind_reading')<ss.index('final_audit')<ss.index('outcome'),ss)
   check('context owner authorization',(await tools.call('context_status',context_id=first,citizen_id='other'))['status']=='denied')
   denied=await tools.call('context_append',context_id=first,citizen_id='test-a',expected_revision=0,stage='risk',value={'priority':'P0'})
   check('stale version cannot overwrite shared context',denied.get('status')=='conflict')
   gtext='Garbage has accumulated on the public road near the market.'
   image=pic()
   r=await go('new public garbage with clear photo','g1',gtext,'DEMO-STREET',stages(garbage),{'status':'registered','priority':'P2','unique_reporter_count':1},marker='market-heap',photo=image)
   gid=r.get('incident_id')
   second=await go('duplicate retains original incident and citizen count','g2',gtext,'DEMO-STREET',stages(garbage),{'status':'merged','incident_id':gid,'unique_reporter_count':2},citizen='test-b',marker='market-heap',photo=image)
   last=calls[-1]['context']['shared_context']
   check('final evaluator receives prior incident history and matching scores',last['previous_incident']['incident_id']==gid and last['previous_incident']['unique_reporter_count']==1 and len(last['previous_incident']['evidence_timeline'])==1 and last['duplicate_matches'][0]['decision']=='merge')
   severe=reading(domain='garbage',quote='Garbage',visual='waste_heap',facts=[{'tag':'blocked_access','source':'image','quote':'Heap visibly obstructs walking route'}])
   r=await go('confirmed image-based obstruction changes severity on duplicate','g3',gtext,'DEMO-STREET',stages(severe),{'status':'merged','incident_id':gid,'priority':'P1','unique_reporter_count':3},citizen='test-c',marker='market-heap',photo=image,confirmed_image_facts=['blocked_access'],extra=lambda x:x.get('risk',{}).get('severity')=='severe')
   rec=await tools.call('get_incident',incident_id=gid)
   check('incident retains ongoing evidence snapshots across reports',len(rec.get('evidence_history',[]))==3 and rec['evidence_history'][0]['priority']=='P2' and rec['evidence_history'][-1]['priority']=='P1' and rec['evidence_history'][-1]['semantic_facts']==['blocked_access'],rec.get('evidence_history'))
   await go('unconfirmed non-hazard image severity registers without escalating priority','image-risk',gtext,'DEMO-SCHOOL',stages(severe),{'status':'registered','priority':'P1'},photo=image,extra=lambda x:'blocked_access' not in x.get('risk',{}).get('facts',[]))
   await go('blank image negative control blocked BEFORE either LLM','blank','','DEMO-HALL',[],{'status':'clarify'},photo=pic(blank=True),scope_confirmation='public',visual_confirmation='road_defect')
   vis=reading(domain='garbage',quote='',visual='waste_heap')
   await go('image-only with unverified category asks specific confirmation','visual-ask','','DEMO-HOSPITAL',[('intent',vis)],{'status':'clarify'},photo=image,scope_confirmation='public')
   await go('image-only confirmed type and scope registers hospital waste','visual-ok','','DEMO-HOSPITAL',stages(vis),{'status':'registered','priority':'P1'},photo=image,scope_confirmation='public',visual_confirmation='waste_heap')
   h=reading(domain='electrical',quote='',intent='emergency',visual='electrical_defect',facts=[{'tag':'live_electrical','source':'image','quote':'Visible exposed cable with sparks'}])
   await go('confirmed visual hazard gives P0 and urgent guidance','visual-hazard','','DEMO-SCHOOL',stages(h),{'status':'registered','priority':'P0'},photo=image,scope_confirmation='public',visual_confirmation='electrical_defect',confirmed_image_facts=['live_electrical'],extra=lambda x:bool(x.get('guidance')))
   low={**h,'confidence':'low'}
   v=await go('uncertain hazard creates verification, not complaint','uncertain-hazard','','DEMO-SCHOOL',[('intent',low)],{'status':'urgent_verification','potential_priority':'P0','confidence':'unverified'},photo=image,scope_confirmation='public')
   vid=v.get('verification_id')
   check('verification owner can track',bool(vid) and (await tools.call('verification_status',verification_id=vid,citizen_id='test-a'))['status']=='awaiting_verification')
   check('verification inaccessible to another citizen',(await tools.call('verification_status',verification_id=vid,citizen_id='other'))['status']=='denied')
   check('electrical officer sees queue',any(x['verification_id']==vid for x in (await tools.call('verification_queue',department='electrical'))['verification_cases']))
   check('roads officer cannot review electrical hazard',(await tools.call('review_verification',verification_id=vid,department='roads',decision='not_confirmed',note='Reviewed'))['status']=='denied')
   check('authorized officer records review without complaint',(await tools.call('review_verification',verification_id=vid,department='electrical',decision='confirmed_needs_formal_report',note='Verify on site'))['complaint_created'] is False)
   await go('verification resubmission is idempotent','uncertain-hazard','','DEMO-SCHOOL',[],{'status':'urgent_verification','verification_id':vid,'idempotent':True},photo=image,scope_confirmation='public')
   check('uncertain verification did not become report',not any(i['incident_id']==vid for i in (await tools.call('list_records'))['incidents']))
   await go('low confidence normal pothole asks clarification','unclear-road',roadtext,'DEMO-STREET',[('intent',{**road,'confidence':'low'})],{'status':'clarify'})
   await go('blank image with explicit hazard still queued for review','blank-hazard','Exposed electrical wire sparking on public road.',None,[],{'status':'urgent_verification','potential_priority':'P0'},photo=pic(blank=True))
   await go('hedged hazard keyword enters verification before model and no location','hedged','There might be a live wire on the public road.',None,[],{'status':'urgent_verification','potential_priority':'P0','confidence':'unverified'})
   # Inject one read-only MCP transport failure; only this read should retry.
   original_call=tools.session.call_tool
   failed_once=False
   async def flaky(name,*args,**kwargs):
    nonlocal failed_once
    if name=='assess_risk' and not failed_once:failed_once=True;raise TimeoutError('simulated temporary transport interruption')
    return await original_call(name,*args,**kwargs)
   with patch.object(tools.session,'call_tool',side_effect=flaky):
    await go('read-only MCP failure retries only affected tool','mcp-read',roadtext,'DEMO-STREET',stages(road),{'status':'registered'},extra=lambda x:any(t.get('kind')=='mcp_retry' and t.get('name')=='assess_risk' for t in x['trace']))
   tools.available.remove('authority_lookup')
   try:await go('missing MCP capability fails safely before registration','mcp-missing',roadtext,'DEMO-STREET',[('intent',road)],{'status':'review'},extra=lambda x:not any(t.get('name')=='commit_complaint' for t in x['trace']))
   finally:tools.available.add('authority_lookup')
   # An evaluator verdict cannot smuggle a replacement blind reading.
   await go('comparator cannot overwrite sealed blind reading','spoof-seal',roadtext,'DEMO-STREET',[('intent',road),('blind',road),('audit',{**audit(road),'reading':road})],{'status':'review'})
   bad=reading(domain='water',quote='public road')
   await go('wrong LLM intake domain with explicit text rejected','wrong-intake',roadtext,'DEMO-HIGHWAY',[('intent',bad)],{'status':'review'})
   final_bad=audit(bad)
   await go('final independent disagreement cannot register','disagreement',roadtext,'DEMO-HIGHWAY',[('intent',road),('blind',bad),('audit',final_bad)],{'status':'review'})
   # bounded retry: final reading is valid but auditor requests retry, then full rescan of context.
   await go('final evaluator retries risk only; reuses intake and unaffected tools','retry',roadtext,'DEMO-STREET',[('intent',road),('blind',road),('audit',audit(road,'RETRY',['assess_risk'])),('audit',audit(road))],{'status':'registered','priority':'P3'},extra=lambda x:sum(t.get('name')=='assess_risk' and t.get('kind')=='mcp_tool' for t in x['trace'])==2 and sum(t.get('name')=='authority_lookup' and t.get('kind')=='mcp_tool' for t in x['trace'])==1 and sum(t.get('name')=='search_incidents' and t.get('kind')=='mcp_tool' for t in x['trace'])==1)
   await go('wrong calculated authority caught before final evaluation','wrong-auth',roadtext,'DEMO-HIGHWAY',stages(road),{'status':'registered','priority':'P1'},mutate_test=lambda p:{**p,'authority':{'authority_id':'wrong'}},extra=lambda x:any(t.get('result_status')=='RETRY' for t in x['trace']))
   await go('final auditor veto stops write','veto',roadtext,'DEMO-HALL',[('intent',road),('blind',road),('audit',audit(road,'HUMAN_REVIEW'))],{'status':'review'})
   await go('mock API outage stops write','outage',roadtext,'DEMO-STREET',[('intent',429)],{'status':'review'})
   inject={**road,'priority':'P0'}
   await go('strict schema blocks model-supplied priority','fake-priority',roadtext,'DEMO-HIGHWAY',[('intent',inject)],{'status':'review'})
   service=reading(domain='personal_service',quote='our wedding hall',scope='private',intent='personal_service')
   st='Please book a dedicated waste pickup for our wedding hall.'
   await go('final private service auditor veto','service-veto',st,'DEMO-HALL',[('intent',service),('blind',service),('service_audit',audit(service,'HUMAN_REVIEW'))],{'status':'review'},quantity_kg=150,distance_km=8)
   await go('final private service auditor approves fixed tariff','service-ok',st,'DEMO-HALL',[('intent',service),('blind',service),('service_audit',audit(service))],{'status':'quoted','amount_inr':1800},quantity_kg=150,distance_km=8)
   p=await agent.payment(service_id='service-ok',citizen_id='test-a',approved=True,outcome='success',transaction_id='payment-sim')
   check('P0 public emergency has precedence over paid request',p.get('status')=='paid_awaiting_replan' and not p.get('charged_real_money'))
   # Local semantic model is not installed; simulate corroborating advisory to test gate integration only.
   advisory={'status':'ok','type':'waste_heap','impact':'blocked_access','supported':True,'impact_supported':True,'note':'MOCKED local model output'}
   with patch('civicpulse.vision.local_recognize',return_value=advisory):
    vv=reading(domain='garbage',quote='',visual='waste_heap',facts=[{'tag':'blocked_access','source':'image','quote':'Passage visibly obstructed'}])
    await go('optional local vision corroboration can support image-only severity','vision-mock','','DEMO-HALL',stages(vv),{'status':'registered','priority':'P1'},photo=image,scope_confirmation='public')
   # Final evaluator can read the server context but cannot access other citizen data.
   chronic_text='There is a lot of garbage on the public road. We have been having trouble for three years and complaining for six months.'
   chronic=reading(domain='garbage',quote='garbage',facts=[{'tag':'large_extent','source':'text','quote':'a lot of garbage'}])
   chronic.update(reported_problem_duration_quote='for three years',reported_complaint_duration_quote='for six months',reported_quantity_quote='a lot of garbage')
   cr=await go('context wording distinguishes magnitude and unverified months/years','chronic',chronic_text,'DEMO-SCHOOL',stages(chronic),{'status':'registered','priority':'P1'},extra=lambda x:x['risk']['context_signals']['reported_problem_days']==1095 and x['risk']['context_signals']['reported_complaint_days']==180 and x['risk']['context_signals']['claims_verified'] is False)
   record=await tools.call('get_incident',incident_id=cr.get('incident_id'))
   check('chronic reported complaint flags supervisor review without legal negligence',record.get('reported_chronic_history') and record['accountability']['legal_negligence'] is None and record['accountability']['reported_claims_verified'] is False)
   check('final LLM receives chronicity and actual evidence basis',calls[-1]['context']['shared_context']['proposed_plan']['risk']['context_signals']['reported_complaint_days']==180)
   ref='There is a lot of this. We have been having trouble from these many years.'
   ref_read=reading(domain='garbage',quote='',visual='waste_heap')
   await go('deictic this resolved by confirmed image, duration remains unverified','ref-image',ref,'DEMO-STREET',stages(ref_read),{'status':'registered','priority':'P1'},photo=image,scope_confirmation='public',visual_confirmation='waste_heap',extra=lambda x:x['risk']['context_signals']['reported_problem_days']==730 and bool(x['risk']['context_signals']['quantity_evidence']))
   check('actual local vision not configured is explicit',C.image_info(pic())['quality']['usable'] and __import__('civicpulse.vision',fromlist=['local_recognize']).local_recognize(pic())['status']=='not_configured')
   records=await tools.call('list_records')
   check('only confirmed paid quote persisted',len(records['services'])==1 and records['services'][0]['service_id']=='service-ok')
   with sqlite3.connect(db) as conn:
    cases=conn.execute('SELECT count(*) FROM case_contexts').fetchone()[0];versions=conn.execute('SELECT count(*) FROM context_versions').fetchone()[0]
   check('versioned context durably stored',cases>=18 and versions>cases*3,{'contexts':cases,'versions':versions})
 return {'simulated_model_calls':len(calls),'scenario_traces':scenario_results,'context_count':cases,'context_versions':versions}
async def main():
 with tempfile.TemporaryDirectory() as d:extra=await suite(Path(d)/'test.db')
 summary={'mode':f'mocked {PROVIDER} HTTP + actual MCP and SQLite; optional local vision output mocked in one test; no live inference','passed':sum(x['status']=='PASS' for x in RESULTS),'failed':sum(x['status']=='FAIL' for x in RESULTS),'tests':RESULTS,**extra}
 (C.ROOT/f'outputs/{PROVIDER}_llm_safety_results.json').write_text(json.dumps(summary,indent=2))
 print('SUMMARY',summary['passed'],summary['failed'])
 if summary['failed']:sys.exit(1)
if __name__=='__main__':asyncio.run(main())
