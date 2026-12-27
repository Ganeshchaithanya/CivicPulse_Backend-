"""Train local models using only the prepared synthetic group-train split.
Validation selects hyperparameters; the held-out synthetic test is evaluated once.
"""
from pathlib import Path
import json, numpy as np, joblib, sklearn
from sklearn.pipeline import Pipeline,FeatureUnion
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier
from sklearn.feature_extraction import DictVectorizer
from sklearn.metrics import accuracy_score,f1_score,classification_report,confusion_matrix
ROOT=Path(__file__).parent
def load(task):
 return [json.loads(l) for l in (ROOT/'dataset/datasets'/f'{task}.jsonl').read_text().splitlines()]
def textpipe(c):
 return Pipeline([('features',FeatureUnion([('word',TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True)),('char',TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),sublinear_tf=True))])),('clf',LogisticRegression(C=c,max_iter=600,class_weight='balanced',random_state=17))])
def treepipe(depth):
 return Pipeline([('dict',DictVectorizer()),('clf',DecisionTreeClassifier(max_depth=depth,min_samples_leaf=2,class_weight='balanced',random_state=17))])
def textfeat(r): return r['input']['text']
def dupfeat(r):
 i=r['input']; f=i['features']; return {'distance_m':f['distance_m_fixture'],'visual':-1 if f['visual_similarity_fixture'] is None else f['visual_similarity_fixture'],'semantic':f['context_similarity_fixture'],'status':i['existing']['status'],'same_reporter':i['incoming']['reporter_id'] in i['existing']['reporter_ids']}
def riskfeat(r):
 i=r['input'];return {k:i[k] for k in ['domain','public_exposure','physical_severity','observed_change','immediate_hazard']}|{'road_speed_class':i.get('road_speed_class') or 'unknown'}
def fit_task(name, data, feat, target, options, factory):
 subsets={s:[r for r in data if r['split']==s] for s in ('train','validation','test')}
 xy={s:([feat(r) for r in rs],[r['expected'][target] for r in rs]) for s,rs in subsets.items()}
 best=None; trials=[]
 for opt in options:
  m=factory(opt);m.fit(*xy['train']); pred=m.predict(xy['validation'][0]);score=f1_score(xy['validation'][1],pred,average='macro',zero_division=0);trials.append({'parameter':opt,'validation_macro_f1':round(score,4)})
  if best is None or score>best[0]:best=(score,opt,m)
 _,opt,m=best; y=xy['test'][1];p=m.predict(xy['test'][0]); labels=sorted(set(y)|set(p))
 metrics={'train_n':len(xy['train'][1]),'validation_n':len(xy['validation'][1]),'test_n':len(y),'selected_parameter':opt,'validation_trials':trials,'test_accuracy':round(accuracy_score(y,p),4),'test_macro_f1':round(f1_score(y,p,average='macro',zero_division=0),4),'classification_report':classification_report(y,p,output_dict=True,zero_division=0),'labels':labels,'confusion_matrix':confusion_matrix(y,p,labels=labels).tolist()}
 print(name, 'test accuracy',metrics['test_accuracy'],'macro F1',metrics['test_macro_f1'])
 return m,metrics
def main():
 models={}; metrics={}
 for name,data,feat,target,opts,factory in [
   ('intent',load('intent')+load('scope'),textfeat,'intent',[.5,2,8,20],textpipe),
   ('domain',load('intent'),textfeat,'domain',[.5,2,8,20],textpipe),
   ('scope',load('scope'),textfeat,'intent',[.5,2,8,20],textpipe),
   ('duplicate_advisory',load('duplicates'),dupfeat,'action',[2,4,6,10],treepipe),
   ('priority_advisory',load('criticality'),riskfeat,'priority',[2,4,6,10],treepipe)]:
  models[name],metrics[name]=fit_task(name,data,feat,target,opts,factory)
 text_train=[r['input']['text'] for r in load('intent')+load('scope') if r['split']=='train']
 text_train += [s['description'] for r in load('duplicates') if r['split']=='train' for s in (r['input']['incoming'],r['input']['existing'])]
 models['similarity']=TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),sublinear_tf=True).fit(text_train)
 models['metadata']={'sklearn_version':sklearn.__version__,'training_source':'CivicPulse Dataset Pack v1 synthetic train groups only','image_model_trained':False}
 (ROOT/'models').mkdir(exist_ok=True);(ROOT/'outputs').mkdir(exist_ok=True)
 joblib.dump(models,ROOT/'models/civicpulse_models.joblib',compress=3)
 (ROOT/'outputs/model_metrics.json').write_text(json.dumps({'provenance':'synthetic grouped test; not field accuracy; duplicate/priority models advisory only','metrics':metrics},indent=2))
if __name__=='__main__':main()
