"""Import legally obtained local data into normalized JSONL. Network-free; never invent labels.
Examples: python tools/import_public.py rdd /path/India --output imported/rdd.jsonl
          python tools/import_public.py taco /path/annotations.json --images /path/data --license-reviewed --output imported/taco.jsonl
          python tools/import_public.py nyc /path/311.csv --output imported/nyc.jsonl
          python tools/import_public.py massive /path/en-US.jsonl --output imported/massive.jsonl
          python tools/import_public.py osm /path/region.geojson --output imported/osm.jsonl
          python tools/import_public.py edk /path/sewer.json --output imported/edk.jsonl
"""
import argparse,csv,json,re,hashlib,xml.etree.ElementTree as ET
from pathlib import Path
def records(p):
    ext=p.suffix.lower()
    if ext=='.csv':
        with p.open(encoding='utf-8-sig',newline='') as f: yield from csv.DictReader(f)
    elif ext=='.jsonl':
        with p.open(encoding='utf8') as f:
            for l in f:
                if l.strip(): yield json.loads(l)
    elif ext=='.parquet':
        try: import pandas as pd
        except ImportError: raise SystemExit('For parquet, install pandas and pyarrow or export CSV/JSONL.')
        yield from pd.read_parquet(p).to_dict(orient='records')
    else:
        x=json.loads(p.read_text(encoding='utf8'))
        if isinstance(x,list): yield from x
        elif 'features' in x: yield from x['features']
        elif 'rows' in x: yield from (i.get('row',i) for i in x['rows'])
        else: yield x
def text(row,*keys):
    for k in keys:
        v=row.get(k)
        if v is not None and str(v).strip() not in ('','nan','NaT'): return str(v).strip()
    return None
def group(s): return hashlib.sha256(s.encode()).hexdigest()[:16]
def base(source,source_record_id):
    return {'source':source,'source_record_id':source_record_id,'provenance':'imported_public_source_user_supplied','label_status':'source_label_mapped','split':'unassigned_group_split_required','severity':None,'urgency':None,'physical_incident_id':None}
def rdd(p,a):
    if not p.is_dir(): raise ValueError('Supply extracted RDD country directory.')
    classes={'D00':'longitudinal_crack','D10':'transverse_crack','D20':'alligator_crack','D40':'pothole_or_related_damage'}
    image_index={img.name:img for img in p.rglob('*') if img.suffix.lower() in {'.jpg','.jpeg','.png'}}
    for f in sorted(p.rglob('*.xml')):
        r=ET.parse(f).getroot(); name=r.findtext('filename') or f.stem+'.jpg'
        if name not in image_index: continue
        objs=[]
        for obj in r.findall('object'):
            code=obj.findtext('name'); box=obj.find('bndbox')
            if code not in classes or box is None: continue
            try: coords=[float(box.findtext(k)) for k in ('xmin','ymin','xmax','ymax')]
            except (TypeError,ValueError): continue
            if coords[2]<=coords[0] or coords[3]<=coords[1]: continue
            objs.append({'source_class':code,'label':classes[code],'bbox_xyxy':coords})
        # Do not call an unannotated image negative.
        if objs: yield {**base('RDD2022',str(f.relative_to(p))),'domain':'road','image_path':str(image_index[name].relative_to(p)),'annotations':objs,'group_id':None,'grouping_note':'assign drive/route/scene group before splitting','source_country_dir':p.name}
def taco(p,a):
    if not a.license_reviewed: raise ValueError('Review per-image licenses before import, then pass --license-reviewed.')
    if not a.images: raise ValueError('Provide downloaded image directory with --images.')
    x=json.loads(p.read_text()); cats={c['id']:c for c in x['categories']}; by={}
    for ob in x['annotations']: by.setdefault(ob['image_id'],[]).append(ob)
    lic={l['id']:l for l in x.get('licenses',[])}
    for im in x['images']:
        image=a.images/im['file_name']; imgs=by.get(im['id'],[])
        if not image.is_file() or not imgs: continue
        annotations=[]
        for ob in imgs:
            c=cats.get(ob['category_id'],{})
            annotations.append({'source_category':c.get('name'),'source_supercategory':c.get('supercategory'),'bbox_xywh':ob.get('bbox'),'segmentation':ob.get('segmentation')})
        yield {**base('TACO',im['id']),'domain':'garbage','image_path':im['file_name'],'annotations':annotations,'source_license':lic.get(im.get('license'),im.get('license')),'source_url':im.get('flickr_url') or im.get('coco_url'),'group_id':None,'grouping_note':'Assign original scene or capture group manually; review each image license.'}
def nyc(p,a):
    seen=set()
    for r in records(p):
        key=text(r,'unique_key','Unique Key','id')
        if not key or key in seen: continue
        seen.add(key)
        problem=text(r,'complaint_type','Complaint Type','problem') or ''
        desc=text(r,'descriptor','Descriptor') or ''
        t=(problem+' '+desc).lower()
        domain=subtype=None
        for terms,d,s in [(('pothole',),'road','pothole'),(('street condition','road condition'),'road','road_damage_review'),(('dirty condition','garbage','missed collection','litter','sanitation'),'garbage','waste_review'),(('sewer','manhole','drain'),'sewage','sewage_review'),(('water leak','water system'),'water','water_review'),(('street light','streetlight','electrical'),'electrical','electrical_review'),(('noise','obstruction'),'compliance','reported_irregularity')]:
            if any(n in t for n in terms): domain,subtype=d,s;break
        if not domain: continue
        borough=text(r,'borough','Borough','city','City')
        created=text(r,'created_date','Created Date')
        yield {**base('NYC311',key),'domain':domain,'subtype_candidate':subtype,'source_category':problem,'source_descriptor':desc,'source_agency':text(r,'agency','Agency'),'created_at_source_local':created,'closed_at_source_local':text(r,'closed_date','Closed Date'),'status':text(r,'status','Status'),'coarse_region':borough,'group_id':None,'usage':'historical_category_and_lifecycle_only','authority_mapping_allowed':False,'accountability_label':None}
def massive(p,a):
    for i,r in enumerate(records(p)):
        utt=text(r,'utt','utterance','text')
        if not utt: continue
        id_=text(r,'id') or f'{p.stem}-{i}'
        yield {**base('MASSIVE',id_),'text':utt,'language':text(r,'locale','language'),'source_intent':text(r,'intent'),'source_scenario':text(r,'scenario'),'source_slots':text(r,'annot_utt'),'source_split':text(r,'partition','split'),'civicpulse_intent':None,'label_status':'human_review_for_civic_intent','group_id':f'MASSIVE-{id_}','usage':'general_nlu_not_civic_ground_truth'}
def osm(p,a):
    for i,r in enumerate(records(p)):
        if not isinstance(r,dict): continue
        props=r.get('properties',{}) or {}
        if not (props.get('highway') or props.get('amenity') or props.get('waterway')): continue
        yield {**base('OSM',str(r.get('id',props.get('@id',i)))),'road_class':props.get('highway'),'amenity':props.get('amenity'),'waterway':props.get('waterway'),'maxspeed_raw':props.get('maxspeed'),'geometry':r.get('geometry'),'usage':'location_context_reference','attribution':'© OpenStreetMap contributors; ODbL','not_verified_ownership':True}
def edk(p,a):
    for i,r in enumerate(records(p)):
        props=r.get('properties',r)
        if isinstance(props,str):
            try: props=json.loads(props)
            except ValueError: continue
        if not isinstance(props,dict): continue
        yield {**base('EDK_Earth_sewer_issues',text(props,'unique_key','id','service_request_id') or i),'domain':'sewage','source_category':text(props,'complaint_type','category','type'),'created_at':text(props,'created_date','created_at','date'),'closed_at':text(props,'closed_date','closed_at'),'status':text(props,'status'),'coarse_region':text(props,'borough','city'),'group_id':None,'usage':'historical_category_and_lifecycle_only','authority_mapping_allowed':False,'accountability_label':None}
def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('kind',choices=['rdd','taco','nyc','massive','osm','edk']);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--images',type=Path);p.add_argument('--license-reviewed',action='store_true');p.add_argument('--limit',type=int,default=0)
    a=p.parse_args()
    if not a.input.exists(): raise SystemExit('Missing source files. Obtain and review actual data before running.')
    a.output.parent.mkdir(parents=True,exist_ok=True)
    n=0;tmp=a.output.with_suffix(a.output.suffix+'.tmp')
    try:
        with tmp.open('w',encoding='utf8') as f:
            for row in globals()[a.kind](a.input,a):
                f.write(json.dumps(row,ensure_ascii=False,default=str,allow_nan=False)+'\n');n+=1
                if a.limit and n>=a.limit: break
        if not n: raise ValueError('Zero matching source records. Check source format; no dummy records produced.')
        tmp.replace(a.output)
    finally:
        if tmp.exists(): tmp.unlink()
    print(f'Imported {n} records to {a.output}; provenance preserved; review labels/licenses and assign grouped splits.')
if __name__=='__main__': main()
