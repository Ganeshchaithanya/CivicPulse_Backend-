"""Deterministic synthetic fixture generator. These are not collected real records."""
import json,random,csv,math,hashlib
from pathlib import Path
from collections import Counter
from datetime import datetime,timedelta,timezone
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'datasets'; OUT.mkdir(exist_ok=True)
rows={}
def split(group):
    # Deterministic group split (not row split), approximately 60/20/20.
    value=int(hashlib.sha256(group.encode()).hexdigest()[:8],16)%100
    return 'train' if value<60 else 'validation' if value<80 else 'test'
def add(task,group,variant,inputs,expected):
    rows.setdefault(task,[]).append(dict(id=f'{task}-{group}-{variant:02d}',group_id=group,split=split(group),provenance='synthetic_generated',input=inputs,expected=expected))
def finish():
    for task,rs in rows.items():
        groups=sorted({r['group_id'] for r in rs}, key=lambda g:hashlib.sha256(g.encode()).hexdigest())
        lookup={g:('train' if k<len(groups)*.6 else 'validation' if k<len(groups)*.8 else 'test') for k,g in enumerate(groups)}
        for r in rs: r['split']=lookup[r['group_id']]
        with (OUT/f'{task}.jsonl').open('w',encoding='utf8') as f:
            for r in rs: f.write(json.dumps(r,ensure_ascii=False)+'\n')
    for s in ['train','validation','test']:
        with (OUT/f'all_{s}.jsonl').open('w',encoding='utf8') as f:
            for task,rs in rows.items():
                for r in rs:
                    if r['split']==s: f.write(json.dumps({'task':task,**r},ensure_ascii=False)+'\n')
    summary={t:{'rows':len(rs),'groups':len(set(r['group_id'] for r in rs)),**dict(Counter(r['split'] for r in rs))} for t,rs in rows.items()}
    (ROOT/'dataset_summary.json').write_text(json.dumps({'total_unique_synthetic_examples':sum(len(rs) for rs in rows.values()),'tasks':summary},indent=2))
# All base cases below are original hypothetical examples. The category taxonomy is normalized
# against Swachhata references, RDD2022 labels and complaint record conventions, not copied complaints.
# Each group is a scenario with different phrasing only; never split variants across sets.
intent_bases=[
('garbage','heap','public_grievance','Garbage has piled up next to the public road near our apartments.','none_identified'),
('garbage','missed_collection','public_grievance','The normal municipal collection truck missed our lane for three days.','none_identified'),
('garbage','overflow_bin','public_grievance','The community bin is full and waste is spilling across the pavement.','none_identified'),
('garbage','dead_animal','public_grievance','There is a dead animal on the public footpath; please arrange safe removal.','none_identified'),
('garbage','street_sweeping','public_grievance','Our public street has not been swept and litter blocks the walking space.','none_identified'),
('garbage','bulk_dump','public_grievance','Someone left bags of rubbish near the bus shelter. I want the public area cleaned.','none_identified'),
('road','pothole','public_grievance','A pothole has formed on the lane outside the market.','none_identified'),
('road','pothole','public_grievance','A large hole is visible in the fast-moving highway lane. Vehicles are swerving.','possible_immediate'),
('road','crack','public_grievance','There are long cracks running along the municipal road.','none_identified'),
('road','broken_footpath','public_grievance','Several loose paving slabs make the footpath difficult to use.','none_identified'),
('road','road_obstruction','public_grievance','Broken road material is scattered at the junction and reducing the usable lane.','none_identified'),
('road','damaged_surface','public_grievance','The road surface has peeled away during the rain.','none_identified'),
('water','leak','public_grievance','Water is flowing from a cracked municipal pipe into the street.','none_identified'),
('water','supply','public_grievance','Our neighbourhood has had no public water supply since yesterday.','none_identified'),
('water','contamination_report','public_grievance','The tap water looks brown; residents are worried it may be contaminated.','possible_immediate'),
('water','public_toilet_supply','public_grievance','There is no running water in the public restroom.','none_identified'),
('water','stagnant_water','public_grievance','Water has been standing on the public road for several days.','none_identified'),
('sewage','overflow','public_grievance','Drain water is backing up onto the pavement.','none_identified'),
('sewage','open_manhole','public_grievance','An uncovered manhole is in the middle of the main crossing.','possible_immediate'),
('sewage','toilet_blockage','public_grievance','The drain in the public toilet is blocked.','none_identified'),
('sewage','septic_overflow','public_grievance','A septic tank appears to be overflowing into the street.','none_identified'),
('sewage','unsafe_entry','public_grievance','A worker appears to be entering a public manhole without visible protection.','possible_immediate'),
('electrical','streetlight','public_grievance','The streetlights on our road stopped working last night.','none_identified'),
('electrical','exposed_wire','emergency','A damaged electrical cable is sparking beside the public walkway.','immediate_reported'),
('electrical','damaged_pole','public_grievance','A utility pole is leaning over a footpath.','possible_immediate'),
('electrical','public_toilet_power','public_grievance','The public toilet has no light or electricity.','none_identified'),
('environment','burning_waste','emergency','A rubbish heap is burning beside houses and smoke is spreading.','immediate_reported'),
('environment','pollution_report','public_grievance','Dark liquid is flowing into the public stream; I do not know its source.','none_identified'),
('environment','tree_fall','public_grievance','A fallen tree is obstructing a pedestrian path.','none_identified'),
('environment','dumping_waterway','public_grievance','Waste is accumulating along the public canal.','none_identified'),
('compliance','obstruction','public_grievance','Material stacked on the public footpath leaves pedestrians no space.','none_identified'),
('compliance','suspected_dumping','public_grievance','I saw a vehicle leaving bags in a public open area; please have an officer review this.','none_identified'),
('compliance','suspected_violation','public_grievance','A temporary barrier blocks access to the public park; I do not know if it is authorized.','none_identified'),
('compliance','noise_report','public_grievance','There is persistent noise from an event spilling into the street. Please review.','none_identified'),
('personal_service','bulk_household_waste','personal_service','We hosted a family function and have extra bags of waste inside our property. Can I book a pickup?','none_identified'),
('personal_service','event_waste','personal_service','Our wedding hall needs a scheduled waste collection after tomorrow’s event.','none_identified'),
('personal_service','garden_waste','personal_service','I trimmed trees in my garden and want to arrange a dedicated pickup of branches.','none_identified'),
('personal_service','construction_debris','personal_service','My kitchen renovation produced rubble; I want to arrange authorized disposal.','none_identified'),
('personal_service','bulky_items','personal_service','We are moving house and need a pickup for our old sofa and mattress.','none_identified'),
('personal_service','ewaste','personal_service','I need an authorized collection of old electronic devices from my office.','none_identified'),
('personal_service','event_waste','personal_service','Can I prebook segregated waste collection for a hall hosting a large reception next week?','none_identified'),
('personal_service','bulk_household_waste','personal_service','Our annual family gathering is over; please quote a special pickup for our own excess rubbish.','none_identified'),
('unknown','ambiguous_waste','clarification','Please clear this rubbish outside the gate.','unknown'),
('unknown','ambiguous_location','clarification','There is an issue here.','unknown'),
('unknown','ambiguous_debris','clarification','Can you remove this material? I attached a photo without further details.','unknown'),
('unknown','unrelated','clarification','Can you write a poem for my exam?','none_identified'),
('unknown','status','status_query','Can you tell me the latest update on complaint CP-DEMO-010?','none_identified'),
('unknown','status','status_query','Has the drainage complaint I filed last week been acknowledged?','none_identified'),
('unknown','status','status_query','Please show whether my waste service booking is completed.','none_identified'),
('unknown','status','status_query','I want to see what happened to my public road report.','none_identified'),
('road','pothole','public_grievance','Sadak par gaddha hai, kripya theek karwayein.','none_identified'),
('garbage','heap','public_grievance','Hamari gali mein kachra jama hai, safai nahi hui.','none_identified'),
('personal_service','bulk_household_waste','personal_service','Ghar mein function hua tha, extra kachra pickup book karna hai.','none_identified'),
('garbage','heap','public_grievance','ರಸ್ತೆಯ ಬದಿಯಲ್ಲಿ ಕಸ ತುಂಬಿದೆ, ದಯವಿಟ್ಟು ಸ್ವಚ್ಛಗೊಳಿಸಿ.','none_identified'),
('road','pothole','public_grievance','ರಸ್ತೆಯಲ್ಲಿ ಗುಂಡಿ ಇದೆ, ದುರಸ್ತಿ ಮಾಡಿಸಿ.','none_identified'),
('personal_service','event_waste','personal_service','ಮದುವೆ ಹಾಲ್‌ನ ಕಸ ಸಂಗ್ರಹಿಸಲು ಸೇವೆ ಬುಕ್ ಮಾಡಬೇಕು.','none_identified'),
('sewage','overflow','public_grievance','Nali ka pani road par aa raha hai.','none_identified'),
('electrical','exposed_wire','emergency','Bijli ki taar se chingari aa rahi hai, raste ke paas.','immediate_reported'),
('environment','burning_waste','emergency','ಕಸದ ರಾಶಿ ಉರಿಯುತ್ತಿದೆ ಮತ್ತು ಹೊಗೆ ಬರುತ್ತಿದೆ.','immediate_reported'),
('unknown','status','status_query','Meri complaint ka status batao.','none_identified')]
agent={'garbage':'garbage_agent','road':'road_agent','water':'water_agent','sewage':'sewage_agent','electrical':'electrical_agent','environment':'environment_agent','compliance':'compliance_agent','personal_service':'service_agent','unknown':'clarify_or_status'}
variants=[lambda t:t,lambda t:'Please help. '+t,lambda t:t+' Can the right department handle this?',lambda t:'Report from citizen: '+t,lambda t:t+' I am using the app to request assistance.']
for i,(domain,sub,intent,t,hazard) in enumerate(intent_bases):
    for j,v in enumerate(variants):
        add('intent',f'I{i:03d}',j,{'text':(v(t) if intent not in ('status_query','clarification') or j!=2 else t+' Please let me know what to do next.'),'photo':None,'gps':None,'role':'citizen','language':'kn' if any('\u0c80'<=c<='\u0cff' for c in t) else 'hi-Latn' if i in (50,51,52,56,57,59) else 'en'}, {'intent':intent,'domain':domain,'subtype':sub,'agent_id':agent[domain],'hazard_flag':hazard,'needs_location':intent in ('public_grievance','personal_service','emergency'),'requires_clarification':intent=='clarification','formal_accusation_allowed':False})
# 30 scenario families, 5 ownership/context variants each.
contexts=[
('food waste','festival','residential lane'),('mixed bags','birthday','housing society'),('discarded plates','wedding','banquet hall'),('cardboard','store opening','shopping lane'),('leaves and branches','garden trimming','park-side street'),('rubble','renovation','junction'),('old furniture','house moving','public footpath'),('plastic decorations','college festival','college road'),('food scraps','community dinner','community hall entrance'),('plastic cups','sports day','stadium access'),('packaging','office celebration','office access road'),('paper cups','conference','convention centre'),('cardboard boxes','relocation','apartment entrance'),('broken tiles','bathroom repair','residential road'),('dry leaves','landscaping','bus shelter'),('damaged wooden boards','home repair','public sidewalk'),('disposable packaging','exhibition','public plaza'),('old mattresses','house clearance','street corner'),('meal leftovers','reception','wedding hall gate'),('garden cuttings','pruning','park gate'),('decorative material','religious function','community street'),('paper and cans','market event','public market'),('mixed waste','family reunion','neighbourhood street'),('bottles and containers','office event','commercial lane'),('vegetable trimmings','catering','food market road'),('old chairs','school function','school approach'),('small debris','shop repair','shopping street'),('plastic wrappers','public gathering','bus stand'),('discarded material','home clean-out','lane entrance'),('dry packaging','trade fair','exhibition centre road')]
for i,(w,event,place) in enumerate(contexts):
    cases=[
      (f'{w.capitalize()} is accumulating on the public {place}. Nobody has cleared it.', 'public_grievance','free','public'),
      (f'After our {event}, we have {w} on our own premises. Book a special pickup.', 'personal_service','authorized_quote','private'),
      (f'Please remove these {w} near the {place}.','clarification','none','unknown'),
      (f'We are organizing a {event} and want to reserve a paid collection slot for our event’s {w}.','personal_service','authorized_quote','private'),
      (f'There are {w} obstructing the public {place}; I am reporting the obstruction, not requesting a private pickup.','public_grievance','free','public')]
    for j,(t,a,b,c) in enumerate(cases):
        # No actual photograph attached; scene description identical within public/private pairs.
        add('scope',f'S{i:03d}',j,{'text':t,'image_caption_fixture':f'Visible {w}; the frame cannot establish ownership.','scene_label_only':True}, {'intent':a,'payment_policy':b,'scope':c,'needs_clarification':c=='unknown'})
# Incident matching: simulated coordinates in a fictitious test area, images are descriptors only.
# Scores are synthetic inputs, not outputs of BGE-M3 or CLIP. Match labels are based on fictional incident identity.
for i in range(40):
    dom='garbage' if i%2==0 else 'road'; base='waste heap' if dom=='garbage' else 'pothole'
    contexts2=['residential lane','market road','school approach','hospital access','arterial highway']
    c=contexts2[i%len(contexts2)]; lat=10.0+i*.003; lon=70.0+i*.002
    existing={'incident_id':f'FIX-{i:03d}','domain':dom,'description':f'{base} at marker A, {c}','lat':lat,'lon':lon,'status':'open','reporter_ids':[f'R{i}'],'severity':'moderate','timestamp':'2026-01-01T09:00:00Z','image_descriptor':f'{base} next to marker A, viewpoint 1'}
    patterns=[
      ('same',7,.94,.96,'open',False,False,'merge','maintain',1,'Different citizen, different viewpoint; same physical feature.'),
      ('worsened',11,.82,.88,'open',False,True,'merge','reassess_escalate',1,'Same feature now obstructs a route; changed evidence.'),
      ('nearby_distinct',22,.91,.89,'open',False,False,'new','assess',0,'Separate feature at marker B despite resemblance.'),
      ('distant_or_recurrence',1300 if i%2==0 else 8,.68 if i%2==0 else .93,.76 if i%2==0 else .96,'open' if i%2==0 else 'resolved',False,False,'new' if i%2==0 else 'linked_recurrence','assess',0,'Distant feature' if i%2==0 else 'Previously resolved feature reported again as new recurrence.'),
      ('same_reporter_or_uncertain',6,.95 if i%2==0 else None,.96 if i%2==0 else .70,'open',i%2==0,False,'merge' if i%2==0 else 'review','maintain' if i%2==0 else 'reassess',0,'Repeat reporter adds evidence, not unique count.' if i%2==0 else 'Insufficient visual evidence; no automatic merge.')
    ]
    for j,(relation,dist,visual,context,status,same_reporter,worse,action,priority,inc,note) in enumerate(patterns):
       e={**existing,'status':status}
       new={'report_id':f'N{i}-{j}','reporter_id':f'R{i}' if same_reporter else f'Rnew{i}-{j}','domain':dom,'lat':lat+dist/111195,'lon':lon,'timestamp':'2026-01-02T09:00:00Z','description': [f'There is {base} beside marker A on the {c}.', f'The {base} near marker A is now obstructing passage on the {c}.', f'Another {base} is beside marker B on the {c}.', f'{base.capitalize()} has appeared near the {c} again.', f'Please inspect the {base} near the {c}.'][j], 'image_descriptor':None if visual is None else [f'{base} next to marker A, view 2', f'{base} at marker A, greater obstruction visible', f'{base} next to marker B', f'{base} beside a roadside landmark', f'{base} next to marker A'][j]}
       features={'distance_m_fixture':dist,'visual_similarity_fixture':visual,'context_similarity_fixture':context,'simulated_not_measured':True}
       add('duplicates',f'D{i:03d}',j,{'existing':e,'incoming':new,'features':features,'location_synthetic':True}, {'physical_relation':relation,'action':action,'unique_reporter_increment_on_merge':inc,'priority_change':priority,'full_context_eval_required':True,'note':note})
# 30 scenario groups, contrasting context for same physical issue. Labels are policy test targets,
# not validated public safety assessments. Priority remains separate from confidence.
risk_bases=[
('road','moderate pothole','quiet lane','national highway'),('road','deep pothole','slow local road','busy arterial'),('road','broken asphalt','low traffic side road','motorway merge'),('road','loose paving','park path','hospital entrance'),('road','road depression','residential street','bus corridor'),
('garbage','uncollected mixed waste','isolated public corner','hospital entrance'),('garbage','overflowing bin','low-use service area','school gate'),('garbage','food scraps','quiet public lane','food market'),('garbage','wet waste mound','low exposure area','crowded transit stop'),('garbage','discarded bags','quiet roadside','emergency access'),
('sewage','overflowing drain','isolated paved area','drinking water access'),('sewage','blocked culvert','unused pathway','busy pedestrian route'),('sewage','open manhole','cordoned maintenance zone','active intersection'),('sewage','stagnant wastewater','low-exposure open area','childcare entrance'),('sewage','septic overflow','restricted area','food service frontage'),
('water','pipe leak','open soil','busy carriageway'),('water','loss of water supply','non-essential facility','health facility'),('water','flooded pavement','quiet walkway','emergency access'),('water','reported discolored supply','isolated outlet','shared drinking fountain'),('water','standing water','empty public lot','school approach'),
('electrical','failed streetlight','quiet street','busy pedestrian crossing'),('electrical','damaged pole','fenced-off site','crowded street'),('electrical','broken fixture','closed park','night-time junction'),('electrical','visible damaged cable','cordoned work zone','school gate'),('electrical','unstable light fitting','restricted service yard','busy footpath'),
('environment','discarded debris','open low-traffic site','waterway bank'),('environment','fallen branch','unused park section','road lane'),('environment','smoke reported','isolated site','near residences'),('compliance','obstructing material','little-used trail','hospital approach'),('compliance','reported footpath obstruction','quiet lane','major crossing')]
for i,(dom,problem,low,high) in enumerate(risk_bases):
    for j,(place,exposure,physical,change,hazard) in enumerate([(low,'low','moderate','stable',False),(high,'high','moderate','stable',False),(high,'high','moderate','worsening',False),(high,'high','severe','worsening',False),(high,'high','severe','immediate_hazard',True)]):
      priority='P0' if hazard else 'P1' if j==3 or (j==2 and dom in ('sewage','electrical','garbage')) else 'P2' if j>=1 or dom in ('sewage','garbage') else 'P3'
      add('criticality',f'K{i:03d}',j,{'domain':dom,'problem':problem,'place_context':place,'public_exposure':exposure,'physical_severity':physical,'observed_change':change,'immediate_hazard':hazard,'road_speed_class':'high' if dom=='road' and j>=1 else ('low' if dom=='road' else None),'metadata_verified_fixture':True}, {'priority':priority,'urgency':{'P0':'immediate','P1':'critical','P2':'high','P3':'moderate'}[priority],'severity':physical,'safety_override':hazard,'assess_location':True,'priority_why':'immediate hazard override' if hazard else 'exposure and deterioration' if j>=2 else 'sensitive location' if j==1 else 'domain baseline'})
# 20 distinct operational history examples repeated under 5 different response histories.
for i in range(20):
    dom,problem,low,high=risk_bases[i]
    for j,(ack,assignment,intervention,elapsed,change,reason) in enumerate([
      (1,3,8,12,'improving','documented_partial_work'),
      (None,None,None,30,'worsening','no_action_record'),
      (1,2,None,30,'worsening','documented_vehicle_breakdown'),
      (2,5,16,20,'worsening','intervention_inadequate'),
      (None,None,None,8,'unknown','missing_log_data')]):
      deadline=24; overdue=elapsed>deadline and intervention is None
      status='unknown' if reason=='missing_log_data' else 'breached' if overdue else 'not_breached'
      review='insufficient_records' if j==4 else 'potential_avoidable_delay_review' if j==1 else 'operational_constraint_review' if j==2 else 'resolution_quality_review' if j==3 else 'no_review_needed'
      add('accountability',f'A{i:03d}',j,{'domain':dom,'incident':problem,'location_context':high,'demo_sla_resolution_hours':deadline,'elapsed_hours':elapsed,'ack_after_hours':ack,'assignment_after_hours':assignment,'intervention_after_hours':intervention,'observed_change':change,'authority_context':reason,'completion_verified':False,'policy_fixture':'DEMO_ONLY'}, {'sla_status': 'unknown' if j==4 else ('breached' if elapsed>deadline else 'not_yet_due'),'acknowledgement_and_resolution_separate':True,'review_status':review,'reassess_priority':j in (1,2,3),'escalate_to_supervisor':j in (1,2),'legal_negligence_determination':None,'note':'Observed delay or deterioration is not proof of causation.'})
# Evaluator challenge set: 20 scenario groups with 5 distinct decisions each.
for i in range(20):
    dom,problem,low,high=risk_bases[i]
    correct={'domain':dom,'authority_id':f'DEMO-{dom.upper()}-01','priority':'P2','decision':'create','evidence':'observed reported condition','charge_inr':0}
    originals={'input_text':f'{problem} reported at {high}.','geo_context':high,'domain_registry_authority':correct['authority_id'],'public_grievance':True,'evidence_confirmed':True,'existing_match':False,'priority_policy_target':'P2','demo':True}
    cases=[(correct,'PASS',[],'All mandatory checks supported.'),
      ({**correct,'authority_id':'UNKNOWN-99'},'RETRY',['authority_lookup'],'Authority not in applicable registry.'),
      ({**correct,'priority':'P4'},'RETRY',['geospatial_context','criticality'],'Ignores sensitive location; priority below policy target.'),
      ({**correct,'decision':'merge','incident_id':'UNRELATED'},'RETRY',['duplicate_detection'],'No eligible duplicate was established.'),
      ({**correct,'charge_inr':600},'RETRY',['intent','policy_gate'],'Public complaint must remain free.')]
    # keep explicit clarification and human review edge cases
    if i%4==0: cases[4]=({**correct,'authority_id':None},'HUMAN_REVIEW',[],'Authority cannot be verified after bounded retries.')
    if i%4==1: cases[4]=({**correct,'scope':'unknown'},'CLARIFY',[],'Ownership and service intent are ambiguous.')
    for j,(proposal,decision,retry,why) in enumerate(cases):
       inp=dict(originals)
       if decision=='HUMAN_REVIEW': inp.update(domain_registry_authority=None,retries_exhausted=True)
       if decision=='CLARIFY': inp.update(public_grievance=None,input_text='Can you clear this outside the gate?',evidence_confirmed=False)
       add('evaluation',f'E{i:03d}',j,{'original_evidence':inp,'proposed_action':proposal,'tool_provenance':'simulated'}, {'decision':decision,'retry_skills':retry,'reason':why,'commit_allowed_by_evaluator':decision=='PASS','deterministic_gate_required':True})
# Simulated service booking and payment. Pricing is demonstration only.
services=[('household_bulk',50),('event_waste',150),('garden_waste',30),('construction_debris',200),('bulky_furniture',80),('event_waste',250),('household_bulk',70),('garden_waste',60),('event_waste',90),('construction_debris',350),('bulky_furniture',120),('household_bulk',40),('event_waste',180),('garden_waste',20),('event_waste',450),('construction_debris',500),('household_bulk',110),('bulky_furniture',150),('garden_waste',100),('event_waste',300)]
for i,(svc,kg) in enumerate(services):
  for j,(payment,approved,truck_available,override) in enumerate([('success',True,True,False),('failed',True,True,False),('pending',False,True,False),('success',True,False,False),('success',True,True,True)]):
    dist=3+i%7; crew=2 if kg>=100 else 1; price=200+6*kg+50*dist+150*crew
    state='payment_failed' if payment=='failed' else 'quote_pending_approval' if not approved else 'replan_resource' if not truck_available else 'reschedule_public_emergency' if override else 'scheduled'
    add('service_payment',f'P{i:03d}',j,{'service':svc,'quantity_kg_confirmed_fixture':kg,'distance_km_fixture':dist,'crew_count':crew,'tariff_version':'DEMO-1','payment_mode':'simulation','payment_result_fixture':payment,'citizen_approved':approved,'vehicle_capacity_kg':kg+50 if truck_available else max(0,kg-10),'public_emergency_conflict':override,'idempotency_key':f'DEMO-{i}-{j}'},{'quotation_inr':price,'payment_verified':approved and payment=='success','status':state,'booking_confirmed':state=='scheduled','charge_real_money':False,'receipt_generated':approved and payment=='success','requires_replan':state in ('replan_resource','reschedule_public_emergency'),'tariff_official':False})
# Officer workflow: simulated evidence and authenticated role policy cases.
for i in range(10):
    dom,problem,low,high=risk_bases[i]
    for j,(evidence,role,dispute,actual,expected) in enumerate([
        ('before_after_material_change','assigned_officer',False,'verified_by_fixture','close_after_authorized_review'),
        ('same_photo_as_before','assigned_officer',False,'inadequate','request_new_evidence'),
        ('after_photo_unrelated_location','assigned_officer',False,'inconsistent','review_location_and_evidence'),
        ('after_photo_looks_improved','assigned_officer',True,'disputed','reopen_or_human_review'),
        ('claimed_done_no_evidence','unassigned_officer',False,'unverified','deny_unauthorized_update')]):
      add('officer_resolution',f'O{i:03d}',j,{'incident_id':f'DEMO-RES-{i:03d}','domain':dom,'problem':problem,'location_context':high,'current_status':'in_progress','actor_role_fixture':role,'completion_evidence_description_fixture':evidence,'citizen_dispute':dispute,'completion_verification_fixture':actual,'evidence_is_simulated':True},{'decision':expected,'may_close':j==0,'notify_citizen_after_committed_change':j==0,'must_not_claim_actual_completion':j!=0,'human_authorization_required':True})
finish()
