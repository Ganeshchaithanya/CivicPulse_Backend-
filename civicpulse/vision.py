"""Local pixel quality checks and optional independently installed CLIP vision model.
Scores are relative to candidate labels, NOT calibrated probabilities or proof.
No download or external network is attempted by this module.
"""
from __future__ import annotations
import base64,io,os
from functools import lru_cache
from pathlib import Path
import numpy as np
from PIL import Image,ImageOps
LABELS={
 'waste_heap':'visible pile of discarded garbage or rubbish in a street',
 'road_defect':'visible pothole, broken or damaged road surface',
 'water_leak':'visible water leaking or flowing from a damaged pipe',
 'sewage_overflow':'visible overflowing sewer or blocked drain',
 'electrical_defect':'visible damaged electrical wire or equipment',
 'environmental_hazard':'visible fallen tree, smoke, or environmental obstruction',
 'public_obstruction':'visible object obstructing a public path',
 'unknown':'ordinary scene without a clear civic infrastructure defect'
}
IMPACTS={
 'blocked_access':'a visible obstacle completely blocking a route or entrance',
 'overflow':'visible material or liquid overflowing from a container, drain or pipe',
 'large_extent':'a visibly substantial damaged area or waste pile relative to nearby scene objects',
 'trip_hazard':'a visible defect or protruding obstruction on a walking surface',
 'none':'no clear evidence of substantial obstruction or overflow'
}
def quality(im):
 g=np.asarray(ImageOps.exif_transpose(im).convert('L').resize((192,192)),dtype=np.float32)
 p5,p95=np.percentile(g,[5,95]);contrast=float(p95-p5);std=float(g.std())
 edges=float((np.abs(np.diff(g,axis=0)).mean()+np.abs(np.diff(g,axis=1)).mean())/2)
 flags=[]
 if min(im.size)<96:flags.append('low_resolution')
 if std<3 or contrast<7:flags.append('near_uniform_or_blank')
 if float((g<8).mean())>.92 or float((g>247).mean())>.92:flags.append('very_dark_or_overexposed')
 if edges<.35:flags.append('very_low_detail')
 return {'usable':not flags,'flags':flags,'width':im.width,'height':im.height,'contrast_p95_p5':round(contrast,2),'luminance_std':round(std,2),'mean_edge_strength':round(edges,2),'method':'pixel-quality screening only, not semantic classification'}
@lru_cache(maxsize=1)
def _model(path):
 from transformers import CLIPModel,CLIPProcessor
 import torch
 model=CLIPModel.from_pretrained(path,local_files_only=True).eval()
 processor=CLIPProcessor.from_pretrained(path,local_files_only=True)
 return model,processor,torch
def local_recognize(image_b64):
 """Use a locally provided CLIP-compatible model, if configured. Abstain otherwise."""
 path=os.getenv('CIVICPULSE_VISION_MODEL_PATH','').strip()
 if not path:return {'status':'not_configured','type':'unknown','impact':'none','supported':False,'note':'Semantic vision requires a local model directory; no weights bundled'}
 if not Path(path).is_dir():return {'status':'unavailable','type':'unknown','impact':'none','supported':False,'note':'Local model directory missing'}
 try:
  model,processor,torch=_model(path)
  with Image.open(io.BytesIO(base64.b64decode(image_b64,validate=True))) as img:
   im=ImageOps.exif_transpose(img).convert('RGB')
   def rank(labels):
    inp=processor(text=['a photograph of '+v for v in labels.values()],images=im,return_tensors='pt',padding=True)
    with torch.inference_mode():scores=model(**inp).logits_per_image[0].softmax(dim=-1).cpu().tolist()
    sorted_scores=sorted(zip(labels,scores),key=lambda item:item[1],reverse=True)
    return {'top_label':sorted_scores[0][0],'relative_score':round(sorted_scores[0][1],4),'margin':round(sorted_scores[0][1]-sorted_scores[1][1],4)}
   a,b=rank(LABELS),rank(IMPACTS)
  return {'status':'ok','type':a['top_label'],'impact':b['top_label'],'type_scores':a,'impact_scores':b,'supported':a['top_label']!='unknown' and a['relative_score']>=.70 and a['margin']>=.20,'impact_supported':b['top_label']!='none' and b['relative_score']>=.70 and b['margin']>=.20,'note':'Uncalibrated zero-shot advisory; never sole proof'}
 except Exception as e:return {'status':'unavailable','type':'unknown','impact':'none','supported':False,'note':type(e).__name__}
