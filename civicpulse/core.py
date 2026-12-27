from __future__ import annotations
import json, math, re, os, hashlib, base64, io
from pathlib import Path
from datetime import datetime,timezone,timedelta
from functools import lru_cache
import joblib
from PIL import Image,ImageOps
ROOT=Path(__file__).resolve().parents[1]
REG=json.loads((ROOT/'config/registry.json').read_text())
PRIORITY={'P0':0,'P1':1,'P2':2,'P3':3,'P4':4}
def now():return datetime.now(timezone.utc).isoformat()
def utc(s):return datetime.fromisoformat(s.replace('Z','+00:00'))
def dumps(obj):return json.dumps(obj,ensure_ascii=False,default=str)
def uid(prefix):return prefix+'-'+__import__('uuid').uuid4().hex[:12].upper()
@lru_cache(maxsize=1)
def models():return joblib.load(ROOT/'models/civicpulse_models.joblib')
def predict(name,text):
 m=models()[name]; p=m.predict_proba([text])[0];n=int(p.argmax());return str(m.classes_[n]),round(float(p[n]),4)
def matches(t,words):return any(re.search(w,t,re.I) for w in words)
from . import semantic as S
def rule_domain(t):
 ds=S.domains(t)
 return ds[0] if len(ds)==1 else None
def is_hazard(t):return bool(set(S.facts(t)) & set(S.HAZARDS))
def interpret(t,scope_confirmation=None):
 t=t.strip();mi,ic=predict('intent',t);md,dc=predict('domain',t);ms,sc=predict('scope',t)
 n=S.normalize(t);ds=S.domains(t);facts=S.facts(t);hazard=bool(set(facts)&set(S.HAZARDS))
 # Ownership of the reported issue matters, not mere mention of "our hall".
 public=bool(S.active_matches(t,[r'public (?:road|street|footpath|area|drain|toilet|park|lane|restroom|residential|hospital|neighbourhood|\w+)',r'municipal',r'community bin',r'our (?:lane|street)',r'\bstreetlights?\b|street lamps|highway|pavement|\broad\b|gali|sadak|ರಸ್ತೆ',r'outside (?:my|our) (?:house|home|hall|venue)',r'entrance to a hospital|hospital entrance']))
 private=bool(S.active_matches(t,[r'\b(?:inside|within) (?:my|our|the) (?:own )?(?:property|premises|hall|venue|house|home|office|apartment)',r'\b(?:book|reserve|schedule|prebook|scheduled|dedicated|separate|special|quote|arrange|need|want).{0,65}(?:pickup|collection|disposal|collect)',r'\b(?:our|my) (?:garden|office|household|wedding hall|reception|function|event|family gathering|old sofa|own excess).{0,90}(?:waste|rubbish|pickup|collection|collect|dispose)',r'\b(?:function hua|extra.*(?:kachra|waste|garbage)|moving house|renovation produced|ಮದುವೆ ಹಾಲ್)\b']))
 if re.search(r'\b(?:not a request for a private|not requesting a private|not a private pickup)\b',n):private=False
 status=matches(t,[r'(?:status|latest update|track|acknowledged|what happened|progress|has .*completed).*(?:complaint|booking|report)|(?:complaint|booking|report).*(?:status|update|completed|acknowledged)|meri complaint ka status'])
 d=ds[0] if len(ds)==1 else 'unknown'
 explicit_public_waste=public and ('garbage' in ds or 'sewage' in ds) and matches(t,[r'pile|heap|spilled|accumulat|litter|clogged|garbage|rubbish|waste|kachra|ಕಸ'])
 explicit_private_location=matches(t,[r'inside (?:my|our) (?:own )?(?:property|premises|hall|venue|house|home|office)',r'not on the public road'])
 if status:intent='status_query';d='unknown'
 elif hazard and d!='unknown':intent='emergency'
 elif not t or len(ds)>1:intent='clarification';d='unknown'
 elif private and (not explicit_public_waste or explicit_private_location):intent='personal_service';d='personal_service'
 elif public and (d!='unknown' or (ms=='public_grievance' and sc>=.65)):
  intent='public_grievance';d=d if d!='unknown' else ('garbage' if ms=='public_grievance' else md)
 elif d in ('road','water','sewage','electrical','compliance','environment'):intent='public_grievance'
 elif scope_confirmation=='public' and d=='garbage':intent='public_grievance'
 elif scope_confirmation=='private' and not public and not explicit_public_waste and d in ('unknown','garbage'):intent='personal_service';d='personal_service'
 elif mi=='personal_service' and ic>=.80 and ms=='personal_service' and sc>=.75 and not public:intent='personal_service';d='personal_service'
 else:intent='clarification';d='unknown'
 if intent!='clarification':q=None
 elif len(ds)>1:q='Multiple issue types were detected. Please report each separate unrelated defect individually.'
 elif scope_confirmation=='public':q='Please describe the public issue more clearly (for example, garbage, road damage, water leak, sewage, electrical defect, or environmental hazard).'
 elif scope_confirmation=='private':q='Please describe the items or waste you need collected for this private pickup.'
 else:q='Please confirm whether this is a public issue or a dedicated private pickup, and describe the problem. Report separate unrelated defects individually.'
 return {'intent':intent,'domain':d,'hazard':hazard,'question':q,'model_predictions':{'intent':[mi,ic],'domain':[md,dc],'scope':[ms,sc]},'classification_source':'local evidence rules + trained classifiers','evidence_type':'citizen-reported','local_facts':facts,'scope':'public' if intent in ('public_grievance','emergency') else 'private' if intent=='personal_service' else 'unknown','domain_candidates':ds,'keyword_evidence':S.keyword_evidence(t),'context_signals':S.context_signals(t,d)}
def haversine(lat,lon,la,lo):
 p1,p2=math.radians(lat),math.radians(la);dp=math.radians(la-lat);dl=math.radians(lo-lon);a=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
 return 6371000*2*math.asin(min(1,math.sqrt(a)))
def image_info(image_b64):
 if not image_b64:return None
 if len(image_b64)>7_000_000:raise ValueError('Image exceeds 5 MB encoded input limit.')
 raw=base64.b64decode(image_b64,validate=True)
 if len(raw)>5_000_000:raise ValueError('Image exceeds 5 MB.')
 with Image.open(io.BytesIO(raw)) as im:
  if im.width*im.height>20_000_000:raise ValueError('Image too large.')
  from .vision import quality
  image_quality=quality(im)
  img=ImageOps.exif_transpose(im).convert('L').resize((9,8));pixels=list(img.getdata());bits=[pixels[y*9+x]>pixels[y*9+x+1] for y in range(8) for x in range(8)]
  dh=sum(int(b)<<j for j,b in enumerate(bits));exif=None
  try:
   gps=im.getexif().get_ifd(34853)
   def coord(x,ref,positive,negative,limit):
    if isinstance(ref,bytes):ref=ref.decode('ascii').strip('\x00')
    if ref not in (positive,negative) or len(x)!=3:raise ValueError('Invalid GPS reference')
    d,m,sec=map(float,x)
    if not all(math.isfinite(v) for v in (d,m,sec)) or not (0<=d<=limit and 0<=m<60 and 0<=sec<60):raise ValueError('Invalid GPS coordinates')
    v=d+m/60+sec/3600
    if v>limit:raise ValueError('GPS out of range')
    return -v if ref==negative else v
   if all(k in gps for k in (1,2,3,4)):exif=[coord(gps[2],gps[1],'N','S',90),coord(gps[4],gps[3],'E','W',180)]
  except Exception:pass
 return {'sha256':hashlib.sha256(raw).hexdigest(),'dhash':f'{dh:016x}','gps_exif':exif,'quality':image_quality,'method':'perceptual dHash + SHA256 + pixel-quality gate'}
def valid_coordinates(lat,lon):
 try:return math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180
 except TypeError:return False
def geo_resolve(location_id=None,lat=None,lon=None,accuracy_m=None,image=None,location_source=None,location_label=None):
 """Capture evidence first. Actual GPS is not proof of jurisdiction or authenticity."""
 exif=(image or {}).get('gps_exif')
 has_exif=isinstance(exif,(list,tuple)) and len(exif)==2 and valid_coordinates(*exif)
 fail=lambda reason:{'ok':False,'reason':reason}
 if location_source not in (None,'photo_exif','device_gps','manual_pin','demo_selected'):return fail('Unknown location source.')
 if (lat is None)!=(lon is None):return fail('Both latitude and longitude required.')
 if lat is not None and not valid_coordinates(lat,lon):return fail('Invalid coordinates.')
 loc=next((x for x in REG['locations'] if x['id']==location_id),None)
 if location_id and not loc:return fail('Unknown demo zone.')
 if has_exif:
  if lat is not None and haversine(lat,lon,*exif)>100:return fail('Submitted coordinates conflict with original photo GPS. Reattach the correct evidence.')
  lat,lon=exif;source='photo_exif';accuracy_m=None
 elif location_source=='photo_exif':return fail('Original photo has no usable GPS metadata.')
 elif location_source=='device_gps':
  if lat is None or accuracy_m is None or not math.isfinite(accuracy_m) or not 0<=accuracy_m<=REG['duplicate']['gps_accuracy_limit_m']:return fail('Device GPS is unavailable or insufficiently accurate; choose a location manually.')
  source='device_gps'
 elif location_source=='manual_pin':
  if lat is None:return fail('Select a map point or enter coordinates.')
  source='manual_pin';accuracy_m=None
 elif location_source=='demo_selected':
  if not loc or lat is not None:return fail('Select a demo service area without overriding its coordinates.')
  source='demo_selected';accuracy_m=None
 else:
  source='citizen_GPS' if lat is not None else 'demo_selected'
  if accuracy_m is not None and (not math.isfinite(accuracy_m) or not 0<=accuracy_m<=REG['duplicate']['gps_accuracy_limit_m']):return fail('GPS accuracy insufficient; choose a location manually.')
 if lat is None:
  if not loc:return fail('No usable photo GPS. Use current location or select a location manually.')
  lat,lon=loc['lat'],loc['lon']
 nearest=min(REG['locations'],key=lambda x:haversine(lat,lon,x['lat'],x['lon']))
 match=haversine(lat,lon,nearest['lat'],nearest['lon'])<=nearest['radius_m']
 if loc and (not match or loc['id']!=nearest['id']):return fail('Selected location conflicts with reported GPS; use the original photo location.')
 common={'ok':True,'lat':lat,'lon':lon,'source':source,'demo':True,'accuracy_m':accuracy_m,'capture_verified':False}
 if match:return {**nearest,**common,'is_demo_zone':True,'jurisdiction_status':'demo_match'}
 if source not in ('photo_exif','device_gps','manual_pin'):return fail('No verified jurisdiction in seeded demo registry. Human routing required.')
 return {**common,'id':'GPS-UNMAPPED','ward':'UNMAPPED','context':'unverified_location','road_class':'unknown','exposure':'unknown','is_demo_zone':False,'jurisdiction_status':'pending_verification','location_label':str(location_label or '').strip()[:120] if source=='manual_pin' else ''}
def authority(domain,loc):
 if domain=='personal_service':dept='sanitation'
 else:dept=REG['domain_agents'][domain]['department']
 if loc.get('jurisdiction_status')=='pending_verification':
  return {'authority_id':'DEMO-CIVIC-REVIEW-UNMAPPED','department':'civic_review','office':'Civic review · jurisdiction pending','supervisor':'DEMO-SUPERVISOR-CIVIC_REVIEW','ward':'UNMAPPED','verified_demo_registry':False,'jurisdiction_status':'pending_verification','recommended_department':dept}
 return {'authority_id':f'DEMO-{dept.upper()}-{loc["ward"]}','department':dept,'office':f'Demo {dept.replace("_"," ").title()} Office','supervisor':f'DEMO-SUPERVISOR-{dept.upper()}','ward':loc['ward'],'verified_demo_registry':True}
def routed_authority(domain,loc,previous=None):
 """A reviewed UNMAPPED assignment is a demo work allocation, never verified jurisdiction."""
 current=authority(domain,loc)
 prior=(previous or {}).get('authority',{})
 if current.get('jurisdiction_status')=='pending_verification' and prior.get('demo_review_routed') and prior.get('department')==current.get('recommended_department') and prior.get('ward')=='UNMAPPED':
  return prior
 return current
def risk(domain,t,loc,previous=None,overdue=False,semantic_facts=None):
 local=set(S.facts(t));advisory=set(semantic_facts or [])
 if not advisory<=S.ALL_FACTS:raise ValueError('Unknown semantic fact')
 policy=REG['priority_policy'];context=S.context_signals(t,domain);facts=local|advisory;
 if context['quantity_evidence']:facts.add('large_extent')
 hazard_tags=set(policy['immediate_hazard_tags']);severe_tags=set(policy['severe_impact_tags']);hazard=bool(facts & hazard_tags);worse='worsening' in facts
 severe=bool(facts & severe_tags)
 severity='severe' if severe else 'moderate'
 baseline=REG['domain_agents'][domain]['baseline'];level=PRIORITY[baseline];reasons=[f'domain baseline {baseline}']
 if loc.get('jurisdiction_status')=='pending_verification':
  reasons.append('Municipal jurisdiction and local road class not verified; central demo review required')
  if domain=='road' and S.active_matches(t,[r'\bhighway\b',r'\bexpressway\b']):
   level=min(level,PRIORITY[policy['highway_road_at_least']]);reasons.append('citizen-reported highway exposure; verify road category')
 if loc['road_class']=='highway' and domain=='road':level=min(level,PRIORITY[policy['highway_road_at_least']]);reasons.append('verified demo highway traffic exposure')
 elif loc['exposure']=='high':level=min(level,PRIORITY[policy['high_exposure_at_least']]);reasons.append('sensitive/high exposure location')
 if domain in policy['sensitive_domains'] and loc['context'] in policy['sensitive_contexts']:level=min(level,PRIORITY[policy['sensitive_sanitation_at_least']]);reasons.append('sensitive sanitation/water location')
 if severe:level=max(PRIORITY[policy['severe_max_urgency']],level-policy['severe_steps']);reasons.append('specific reported impact: '+', '.join(sorted(facts & severe_tags)))
 if 'blocked_access' in facts and domain=='environment':level=min(level,PRIORITY[policy['environment_blockage_at_least']]);reasons.append('environmental obstruction')
 if worse and previous:level=max(PRIORITY[policy['severe_max_urgency']],level-policy['deterioration_steps']);reasons.append('reported deterioration, needs verification')
 # Chronic reported problems and repeating complaint claims are separate from verified SLA evidence.
 chronic=max(context['reported_problem_days'],context['reported_complaint_days'])>=policy['chronic_duration_days'] or context['reported_repeat_complaint']
 if chronic:
  level=max(PRIORITY[policy['severe_max_urgency']],level-policy['chronic_reported_steps']);reasons.append('reported chronic issue or repeated complaint; duration/claims not independently verified')
 if previous and previous.get('unique_reporter_count',0)>=policy['verified_repeat_reporters_threshold'] and (worse or overdue):
  level=max(PRIORITY[policy['severe_max_urgency']],level-policy['repeat_reporters_steps']);reasons.append('multiple recorded reporters combined with worsening or overdue response')
 if overdue and previous:level=max(PRIORITY[policy['severe_max_urgency']],level-policy['overdue_steps']);reasons.append('overdue response; review')
 if hazard:level=PRIORITY[policy['hazard_priority']];reasons.append('reported immediate hazard: '+', '.join(sorted(facts & hazard_tags)))
 if previous:
  level=min(level,PRIORITY[previous['priority']])
  if previous.get('severity')=='critical':severity='critical'
  elif previous.get('severity')=='severe' and severity=='moderate':severity='severe'
 value=f'P{level}'
 feats={'domain':domain,'public_exposure':loc['exposure'],'physical_severity':severity,'observed_change':'immediate_hazard' if hazard else 'worsening' if worse else 'stable','immediate_hazard':hazard, 'road_speed_class':'high' if loc['road_class']=='highway' else 'low' if domain=='road' and loc['road_class']!='unknown' else 'unknown'}
 suggestion=str(models()['priority_advisory'].predict([feats])[0])
 return {'priority':value,'severity':'critical' if hazard else severity,'urgency':{'P0':'immediate','P1':'critical','P2':'high','P3':'moderate','P4':'routine'}[value],'reasons':reasons,'reported_deterioration':worse,'immediate_hazard':hazard,'facts':sorted(facts),'local_text_facts':sorted(local),'context_signals':context,'reported_chronic_or_repeat':chronic,'consensus_semantic_facts':sorted(advisory),'trained_advisory_priority':suggestion,'priority_authority':'deterministic_policy','demo_sla_hours':REG['sla_hours'][value]}
def compare(report, candidate):
 distance=haversine(report['lat'],report['lon'],candidate['lat'],candidate['lon'])
 dp=REG['duplicate'];g=max(0,1-distance/dp['radius_m'])
 v=None;exact=False
 if report.get('image') and candidate.get('image'):
  a,b=report['image'],candidate['image'];exact=a['sha256']==b['sha256'];v=1-(int(a['dhash'],16)^int(b['dhash'],16)).bit_count()/64
 contexts=[candidate['description'],candidate.get('last_reported_context',candidate['description'])]+[v.get('context','') for v in candidate.get('evidence_history',[])[-8:] if v.get('context')]
 vect=models()['similarity'].transform([report['text'],*contexts]);c=max(float(vect[0].multiply(vect[j]).sum()) for j in range(1,len(contexts)+1))
 score=dp['weights']['geo']*g+dp['weights']['visual']*(v or 0)+dp['weights']['semantic']*c
 age=(utc(now())-utc(candidate['created_at'])).total_seconds()/3600
 active=candidate['status'] not in ('resolved','closed')
 same_asset=bool(report.get('asset_marker') and candidate.get('asset_marker')==report['asset_marker'])
 conflicting_asset=bool(report.get('asset_marker') and candidate.get('asset_marker') and not same_asset)
 eligible=distance<=dp['radius_m'] and report['domain']==candidate['domain'] and age<=dp['max_age_hours']
 # Seeded synthetic decision-tree adviser: not calibrated on real images, never authoritative.
 fixture={'distance_m':distance,'visual':-1 if v is None else v,'semantic':c,'status':candidate['status'],'same_reporter':report['citizen_id'] in candidate.get('reporter_ids',[])}
 adv=str(models()['duplicate_advisory'].predict([fixture])[0])
 strong=eligible and not conflicting_asset and active and distance<=25 and ((same_asset and c>=.25 and (v is None or v>=.70)) or (exact and c>=.45))
 # Same asset is a citizen-supplied marker, not verified CCTV; explicit confirmation required for uncertain match.
 routing_conflict=bool(report.get('location') and candidate.get('authority') and routed_authority(report['domain'],report['location'],candidate)['authority_id']!=candidate['authority']['authority_id'])
 if strong and routing_conflict:decision='review'
 elif strong: decision='merge'
 elif eligible and not active and same_asset:decision='linked_recurrence'
 elif active and not conflicting_asset and (eligible and (score>=dp['review_threshold'] or (distance<=20 and c>=.25)) or (distance<=25 and (same_asset or exact))):decision='review'
 else:decision='new'
 return {'candidate_id':candidate['incident_id'],'distance_m':round(distance,2),'geo_similarity':round(g,3),'visual_similarity':None if v is None else round(v,3),'context_similarity':round(c,3),'combined_score':round(score,3),'image_exact':exact,'same_asset_marker':same_asset,'conflicting_asset_marker':conflicting_asset,'candidate_active':active,'trained_advisory_action':adv,'decision':decision,'score_is_not_probability':True}
def critique(t,plan,loc,duplicate_options,previous=None,overdue=False,semantic_facts=None):
 findings=[];retry=[]
 if plan.get('domain') not in REG['domain_agents'] or plan.get('action') not in ('create','merge'):return {'decision':'RETRY','failed_skills':['policy'],'summary':'Invalid action or domain','mode':'independent deterministic evaluator'}
 if plan.get('action')=='create' and plan.get('incident_id') is not None:return {'decision':'RETRY','failed_skills':['policy'],'summary':'Create must not supply incident ID','mode':'independent deterministic evaluator'}
 expected=risk(plan['domain'],t,loc,previous,overdue,semantic_facts)
 if plan.get('risk')!=expected:findings.append('Risk differs from policy recomputation');retry.append('assess_risk')
 if plan['action']=='create' and any(o['decision'] in ('merge','review') for o in duplicate_options):findings.append('Create conflicts with existing candidate');retry.append('compare_evidence')
 blind_domain=rule_domain(t)
 if blind_domain and plan['domain']!=blind_domain and plan['domain']!='personal_service':
  findings.append('Independent rule-based domain check disagrees');retry.append('intent')
 if plan['authority']!=routed_authority(plan['domain'],loc,previous):findings.append('Incorrect jurisdiction/authority');retry.append('authority_lookup')
 if is_hazard(t) and plan['risk']['priority']!=REG['priority_policy']['hazard_priority']:findings.append('Hazard override missing');retry.append('assess_risk')
 if plan['domain']=='road' and loc['road_class']=='highway' and PRIORITY[plan['risk']['priority']]>PRIORITY[REG['priority_policy']['highway_road_at_least']]:findings.append('Highway risk omitted');retry.append('assess_risk')
 if plan['action']=='merge' and not any(x['candidate_id']==plan.get('incident_id') and x['decision']=='merge' for x in duplicate_options):findings.append('Merge lacks evidence');retry.append('compare_evidence')
 if plan['fee_inr']!=0:findings.append('Public report cannot be charged');retry.append('policy')
 return {'decision':'RETRY' if retry else 'PASS','failed_skills':list(dict.fromkeys(retry)),'summary':'; '.join(findings) if findings else 'Independent evidence and policy checks passed for proposed action (demo).','mode':'independent deterministic evaluator'}

def service_quote_preview(service_type,quantity_kg,distance_km):
 if service_type not in ('bulk_household_waste','event_waste','garden_waste','construction_debris','bulky_items','ewaste'):return {'status':'review','reason':'Unrecognized service'}
 if not all(math.isfinite(x) for x in (quantity_kg,distance_km)) or not(0<quantity_kg<=5000 and 0<=distance_km<=100):return {'status':'clarify','reason':'Confirm supported quantity and distance'}
 tariff=REG['tariff'];crew=2 if quantity_kg>=100 else 1
 price=round(tariff['base']+tariff['per_kg']*quantity_kg+tariff['per_km']*distance_km+tariff['per_worker']*crew,2)
 vehicle=next((v for v in [{'id':'DEMO-V1','capacity_kg':100},{'id':'DEMO-V2','capacity_kg':350},{'id':'DEMO-V3','capacity_kg':1000}] if v['capacity_kg']>=quantity_kg),None)
 if not vehicle:return {'status':'review','reason':'Requires larger vehicle / multiple approved trips'}
 return {'status':'quoted','service_type':service_type,'quantity_kg':quantity_kg,'distance_km':distance_km,'crew':crew,'vehicle':vehicle,'amount_inr':price,'demo_tariff':True}
