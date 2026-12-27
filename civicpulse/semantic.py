"""Conservative local evidence extraction. No model-written actions."""
import re,unicodedata
def normalize(text):
 return unicodedata.normalize('NFKC',text).casefold().replace('’',"'")
def active_matches(text,patterns):
 """Return literal positive spans, not negated/historical mentions."""
 t=normalize(text)
 spans=[]
 for pat in patterns:
  for m in re.finditer(pat,t,re.I):
   before=t[max(0,m.start()-65):m.start()]
   after=t[m.end():m.end()+65]
   # Negation ends at a clause boundary or explicit contrast.
   prefix=re.split(r'[.;!?]|\b(?:but|however|yet|although)\b',before)[-1]
   if re.search(r"\b(?:no|not|never|without|neither|nor|isn't|aren't|wasn't|weren't|doesn't|don't|didn't)\b(?:\s+[\w'-]+){0,5}\s*$",prefix) and not re.search(r'\b(?:no water|no electricity|no running water)\b',m.group()):continue
   if re.search(r'\b(?:not|no longer|never)\s+(?:\w+\s+){0,2}(?:overflow|blocking|burning|deep|sparking|worse)',m.group()):continue
   if re.match(r'\s*(?:is|are|was|were|has been|have been)\s+(?:not |no longer )?(?:extinguished|resolved|repaired|cleared|fixed)',after):continue
   spans.append(m.group())
 return list(dict.fromkeys(spans))
DOMAIN_PATTERNS={
 'electrical':[r'\b(?:sparks?|sparking|exposed (?:electrical )?(?:wires?|cables?)|electric(?:al)? shock|no electricity|electricity|street\s*(?:lights?|lamps?)|utility pole|electrical cable|bijli|power line|electric(?:al)?\s+(?:block|box|panel|pole|board|meter|blast|fire|fault|hazard)|transformer|short\s*circuit)\b',r'\b(?:electric(?:al)?|transformer|power|pole|panel|box|block).{0,25}\b(?:blast(?:ed|ing)?|explod(?:e|ed|ing)|explosion|burst|short\s*circuit|burnt?|caught fire)\b'],
 'sewage':[r'\b(?:sewage|sewers?|septic|manholes?|storm drain|drain\s*(?:water|overflow|blocked)|drain.*(?:blocked|clogged|overflowing|overflow)|nali|culvert)\b'],
 'road':[r'\b(?:potholes?|pot\s+holes?|sink\s*holes?|road damage|damaged road|broken road|broken asphalt|road cracks?|long cracks.*road|gaddha|paving slabs?|footpath.*(?:broken|loose)|crater.*asphalt|tarmac.*(?:crumbled|damaged)|road (?:surface|material|cave-in|depression)|broken tiles.*footpath)\b',r'ಗುಂಡಿ'],
 'environment':[r'\b(?:burning (?:garbage|waste|rubbish)|(?:garbage|waste|rubbish|heap).{0,25}(?:burning|ablaze)|smoke.*spread|fallen (?:tree|branch)|tree has fallen|pollution|canal|stream)\b',r'ಕಸದ ರಾಶಿ ಉರಿಯುತ್ತಿದೆ'],
 'garbage':[r'\b(?:garbage|rubbish|kachra|trash|refuse|waste|litter|dustbin|overflowing bins|uncollected waste|collection truck|sweeping|swept|dead animal|food scraps|discarded (?:plates|material)|mixed bags|plastic (?:cups|wrappers|decorations)|cardboard boxes|meal leftovers|garden cuttings|dry leaves|vegetable trimmings|packaging|old mattresses?|small debris)\b',r'ಕಸ'],
 'water':[r'\b(?:water.*(?:leak(?:s|ing|age|ed)?|supply|standing|flowing|gushing)|pipe.*(?:leak(?:s|ing|age|ed)?|burst)|pipeline burst|cracked.*pipe|tap water|stagnant water|standing water|no running water)\b'],
 'compliance':[r'\b(?:illegal dumping|suspect(?:ed)? .*violation|vehicle leaving bags|obstruction|noise|unauthori[sz]ed|barrier|public footpath.*block|encroachment)\b']
}
HAZARDS={
 'active_fire':[r'\b(?:burning|ablaze|on fire|fire spreading|smoke is spreading|smoke.*spread)\b',r'ಕಸದ ರಾಶಿ ಉರಿಯುತ್ತಿದೆ'],
 'live_electrical':[r'\b(?:spark(?:ing|s)|electrocution|electric(?:al)? shock|exposed (?:electrical )?(?:wires?|cables?)|live wire|short\s*circuit|electric(?:al)?\s+blast)\b',r'\b(?:electric(?:al)?|transformer|power|utility pole|electric(?:al)?\s+(?:block|box|panel|board|pole)).{0,25}\b(?:blast(?:ed|ing)?|explod(?:e|ed|ing)|explosion|short\s*circuit|caught fire)\b',r'chingari'],
 'open_manhole_traffic':[r'\b(?:open|uncovered) manhole.{0,60}(?:intersection|crossing|road|traffic)\b'],
 'immediate_traffic':[r'\b(?:traffic|cars|vehicles).{0,30}(?:swerving dangerously|crashing|swerving to avoid|crash)',r'\bhighway.{0,45}(?:swerv|crash|accident)']
}
FACTS={
 'blocked_access':[r'\b(?:completely blocking|blocking|blocks|blocked|obstructing)\b(?: the| public| only| main| all| a){0,4} (?:walkway|footpath|entrance|road|lane|crossing|access|pavement)\b',r'\b(?:tree|branch) (?:has )?fallen across\b'],
 'large_extent':[r'\b(?:deep|huge|massive|large|big|giant|enormous|heavy|severe|gaping)\s+(?:pothole|hole|crater|garbage|waste|rubbish|trash|heap|pile|hump|mound|dump|stack|mess|leak|road defect|crack)\b',r'\b(?:pile|heap|hump|mound|dump|stack|pothole|crater|leak|hole)\s+(?:is |has become )?(?:huge|large|big|giant|enormous|deep|massive)\b',r'\b(?:a lot of|lots of|large amounts? of|large quantities of|an enormous amount of|lump sum amount of|a huge amount of|heaps? of|piles? of|humps? of|mounds? of|dumps? of|stacks? of|tons? of|too much|so much)\s+(?:garbage|waste|rubbish|trash|litter|potholes?|sewage|water|debris)\b'],
 'overflow':[r'\b(?:drain|sewage|sewer|septic|water|garbage|waste|bin).{0,40}\b(?:overflowing|overflow|backing up|gushing)\b',r'\b(?:overflowing|overflow)\s+(?:drain|sewage|sewer|septic|water|garbage|waste|bin)\b'],
 'service_outage':[r'\b(?:no (?:running )?water|water supply.{0,45}(?:stopped|cut off|no water)|without water)\b'],
 'trip_hazard':[r'\b(?:trip hazard|tripping hazard|people tripping)\b'],
 'worsening':[r'\b(?:now.{0,28}(?:larger|blocking|overflow|worse|spread|more|increas)|worsen(?:ed|ing)?|increased|growing|getting bigger|getting worse)\b'],
 'contamination':[r'\b(?:sewage|filthy water|contaminated water|hazardous material|medical waste)\b']
}
ALL_FACTS=set(HAZARDS)|set(FACTS)
VISUAL_DOMAINS={'waste_heap':'garbage','road_defect':'road','water_leak':'water','sewage_overflow':'sewage','electrical_defect':'electrical','environmental_hazard':'environment','public_obstruction':'compliance'}
def evidence(t):
 n=normalize(t)
 hits={k:active_matches(t,v) for k,v in {**FACTS,**HAZARDS}.items()}
 # Historical or extinguished fire must not be treated as active; do not remove a later independent current electrical hazard.
 if re.search(r'\b(?:fire is now out|fire (?:is|was) extinguished|fire has been extinguished|no longer burning|smoke has cleared)\b',n):hits['active_fire']=[]
 return {k:v for k,v in hits.items() if v}
def domains(t):
 hits={k:active_matches(t,v) for k,v in DOMAIN_PATTERNS.items()}
 hits={k:v for k,v in hits.items() if v}
 e=evidence(t)
 # Resolve causal domain overlap; plastic/rubbish in a blocked drain belongs to drainage.
 if 'active_fire' in e and ('environment' in hits or any(w in normalize(t) for w in ('rubbish','garbage','waste','heap','ablaze'))):return ['environment']
 if 'live_electrical' in e:return ['electrical']
 if 'open_manhole_traffic' in e:return ['sewage']
 if 'immediate_traffic' in e and 'road' in hits:return ['road']
 if 'environment' in hits and not e.get('active_fire') and re.search(r'fire is now out|extinguished|no longer burning',normalize(t)):hits.pop('environment')
 if 'sewage' in hits:
  if 'water' in hits:hits.pop('water')
  if 'garbage' in hits and re.search(r'\b(?:drain|sewer|manhole)\b',normalize(t)):hits.pop('garbage')
 if 'environment' in hits and 'garbage' in hits and re.search(r'canal|stream|burning|ablaze',normalize(t)):hits.pop('garbage')
 if 'compliance' in hits and 'garbage' in hits and re.search(r'illegal dumping|vehicle leaving bags',normalize(t)):hits.pop('garbage')
 if 'compliance' in hits and 'garbage' in hits and 'blocked_access' in e:hits.pop('compliance')
 return list(hits)
def facts(t):
 return sorted(evidence(t))

# Contextual persistence and magnitude: keep literal evidence and source labels.
_NUMBERS={'a':1,'an':1,'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10,'eleven':11,'twelve':12,'many':2,'several':2,'few':2,'multiple':2,'these many':2}
_INTERVAL=re.compile(r"\b(?:(?:for|since|from|over|during|in|the past|past|last|at least|more than|about|nearly|almost|approximately)\s+)?(?:(?P<qty>\d{1,3}|these many|many|several|few|multiple|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+)?(?P<unit>days?|weeks?|months?|years?|decades?)\b",re.I)
def context_signals(text,domain=None):
 """Quantifier/duration evidence; never legal negligence or verified SLA."""
 t=normalize(text);durations=[];repeat=[]
 clauses=re.split(r'[.;!?]|\b(?:but|however)\b',t)
 current_problem=r'\b(?:has been|have been|having|had|been|still|persist|ongoing|facing|suffer|trouble|problem|issue|not (?:cleared|fixed|collected|repaired)|unresolved|unattended|accumulat|complain|complaint|reported|reporting|wait|continues|continued|since|for the past|for|from|past|last)\b'
 repeat_rx=r'\b(?:complain(?:t)?(?:ing|ed|s)?|complaints?|reported|reporting|raised|notified|called|contacted)\b'
 for clause in clauses:
  # Negated prior complaint, future prediction, or historical completed condition are not proof of delay.
  if not (re.search(current_problem,clause) or re.search(repeat_rx,clause)):continue
  if re.search(r'\b(?:no longer|used to|was repaired|was fixed|was cleared|has been resolved|now resolved|will complain|will last|might last|could take)\b',clause):continue
  for m in _INTERVAL.finditer(clause):
   span=m.group();before=clause[max(0,m.start()-90):m.start()];after=clause[m.end():m.end()+35]
   if re.match(r'\s+ago\b',after) or re.search(r'\b(?:not|never|no)\s+(?:\w+\s+){0,3}$',before) or re.search(r'\b(?:built|constructed|opened|installed|scheduled|wedding|event)\s*(?:\w+\s+){0,3}$',before):continue
   # Do not infer duration from isolated mentions such as "years of experience".
   if not re.search(r'\b(?:for|from|since|past|last|over|many|several|few|multiple|been|still|wait|persist|trouble|complain)\b',before+' '+span):continue
   q=m.group('qty');unit=m.group('unit').rstrip('s') if m.group('unit')!='decades' else 'decade'
   unit_days={'day':1,'week':7,'month':30,'year':365,'decade':3650}.get(unit)
   if unit_days is None:continue
   amount=int(q) if q and q.isdigit() else _NUMBERS.get(q,2 if m.group('unit').endswith('s') else 1)
   if amount<1:continue
   approx=q is None or q in ('many','several','few','multiple','these many') or bool(re.search(r'\b(?:about|nearly|almost|approximately)\b',span))
   # Approximate language is a conservative threshold signal, not an exact calendar date.
   if re.search(r'\b(?:nearly|almost)\b',span):amount=max(1,amount-1)
   kind='reported_complaint_duration' if re.search(repeat_rx,before) else 'reported_problem_duration'
   durations.append({'kind':kind,'phrase':span,'estimated_days':amount*unit_days,'precision':'vague_or_approximate' if approx else 'reported_numeric','source':'citizen_claim_unverified'})
  if re.search(repeat_rx,clause) and re.search(r'\b(?:many times|several times|multiple times|repeatedly|again and again|every week|every month|many complaints|numerous complaints|\d+ times|twice|thrice|over and over)\b',clause) and not re.search(r'\b(?:never|haven.t|hasn.t|not|no)\s+(?:\w+\s+){0,2}(?:complain|report|contact)',clause):
   repeat.append(clause.strip()[:220])
 quantity=active_matches(t,[r'\b(?:a lot of|lots of|large amounts? of|large quantities of|an enormous amount of|lump sum amount of|a huge amount of|heaps? of|piles? of|tons? of|too much|so much)\s+(?:garbage|waste|rubbish|trash|litter|potholes?|sewage|water|debris)\b'])
 if domain and domain!='unknown':
  # "A lot of this" is only meaningful after another evidence channel has selected a domain.
  quantity+=active_matches(t,[r"\b(?:there (?:is|are|has been)|there's|we (?:have|are seeing))\s+(?:a lot of|lots of|too much|so much)\s+this\b"])
 return {'duration_evidence':durations,'reported_problem_days':max([d['estimated_days'] for d in durations if d['kind']=='reported_problem_duration'] or [0]),'reported_complaint_days':max([d['estimated_days'] for d in durations if d['kind']=='reported_complaint_duration'] or [0]),'reported_repeat_complaint':bool(repeat),'repeat_evidence':repeat,'quantity_evidence':list(dict.fromkeys(quantity)),'claims_verified':False}

def uncertain_hazard(text):
    """Explicit uncertainty about an affirmative hazard goes to triage, not P0 commit."""
    for clause in re.split(r'[.!?;]|\b(?:but|however)\b',normalize(text)):
        if set(facts(clause))&set(HAZARDS) and re.search(r"\b(?:maybe|possibly|possible|might|may be|could be|not sure|uncertain|looks like|suspect|i think|appears to be)\b",clause):
            return True
    return False

def keyword_evidence(text):
    """Structured local evidence (not instructions or ground truth) for agent routing."""
    return {'domain_candidates':domains(text),
            'domain_spans':{k:v for k,p in DOMAIN_PATTERNS.items() if (v:=active_matches(text,p))},
            'impact_spans':evidence(text),
            'duration_and_quantity':context_signals(text),
            'possible_hazard_tags':sorted(set(facts(text))&set(HAZARDS)),
            'uncertain_hazard':uncertain_hazard(text),
            'source':'affirmative citizen text; unverified',
            'negation_sensitive':True}
