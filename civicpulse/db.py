from __future__ import annotations
import sqlite3,os,json
from pathlib import Path
from .core import *
def open_db():
 p=Path(os.getenv('CIVICPULSE_DB',str(ROOT/'runtime/civicpulse.db')));p.parent.mkdir(parents=True,exist_ok=True)
 db=sqlite3.connect(p,timeout=20);db.row_factory=sqlite3.Row;db.execute('PRAGMA foreign_keys=ON')
 return db
def init():
 with open_db() as d:d.executescript("""
 CREATE TABLE IF NOT EXISTS incidents(id TEXT PRIMARY KEY, data TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, incident_id TEXT NOT NULL REFERENCES incidents(id), citizen_id TEXT NOT NULL, data TEXT NOT NULL, result TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS report_incidence ON reports(incident_id,citizen_id);
 CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY, audience TEXT, data TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, event_type TEXT, entity_id TEXT, data TEXT);
 CREATE TABLE IF NOT EXISTS services(id TEXT PRIMARY KEY, citizen_id TEXT, data TEXT);
 CREATE TABLE IF NOT EXISTS case_contexts(id TEXT PRIMARY KEY,citizen_id TEXT NOT NULL,revision INTEGER NOT NULL,state TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS context_versions(context_id TEXT NOT NULL REFERENCES case_contexts(id),revision INTEGER NOT NULL,stage TEXT NOT NULL,delta TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(context_id,revision));
 CREATE TABLE IF NOT EXISTS verification_cases(id TEXT PRIMARY KEY, context_id TEXT UNIQUE NOT NULL REFERENCES case_contexts(id), request_id TEXT UNIQUE NOT NULL, citizen_id TEXT NOT NULL, data TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS feedback(kind TEXT NOT NULL, entity_id TEXT NOT NULL, citizen_id TEXT NOT NULL, department TEXT NOT NULL, ward TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(kind,entity_id,citizen_id));
 CREATE TABLE IF NOT EXISTS job_tracking(kind TEXT NOT NULL, entity_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(kind,entity_id));
 CREATE TABLE IF NOT EXISTS payments(id TEXT PRIMARY KEY, service_id TEXT REFERENCES services(id), result TEXT);
 """)
def get_incident(d,id):
 r=d.execute('SELECT data FROM incidents WHERE id=?',(id,)).fetchone()
 if not r:return None
 out=json.loads(r['data'])
 out['reporter_ids']=[r[0] for r in d.execute('SELECT DISTINCT citizen_id FROM reports WHERE incident_id=?',(id,))]
 out['unique_reporter_count']=len(out['reporter_ids']);out['report_count']=d.execute('SELECT count(*) FROM reports WHERE incident_id=?',(id,)).fetchone()[0]
 return out
def save_incident(d,rec):
 rec={k:v for k,v in rec.items() if k not in ('reporter_ids','unique_reporter_count','report_count')}
 d.execute('INSERT INTO incidents VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data',(rec['incident_id'],dumps(rec)))
def all_incidents(d):
 return [get_incident(d,r[0]) for r in d.execute('SELECT id FROM incidents')]
def event(d,typ,id,data):
 id2=uid('EVT');d.execute('INSERT INTO events VALUES(?,?,?,?)',(id2,typ,id,dumps({'timestamp':now(),**data})));return id2
def notify(d,aud,data):
 id=uid('NTF');d.execute('INSERT INTO notifications VALUES(?,?,?)',(id,aud,dumps({'notification_id':id,'timestamp':now(),'demo':True,**data})));return id
def overdue(rec,at=None):
 at=at or now();return rec['status'] not in ('resolved','closed') and utc(at)>utc(rec['deadline_at'])
def history(rec):
 if not rec:return {'applicable':False,'legal_negligence':None}
 late=overdue(rec);unack=not rec.get('acknowledged_at')
 return {'applicable':True,'overdue':late,'unacknowledged':unack,'actions':rec.get('actions',[]),'reported_deterioration':rec.get('reported_deterioration',False),'reported_chronic_history':rec.get('reported_chronic_history',False),'reported_claims_verified':False,'review_status':'possible_service_delay_review' if late else 'no_breach_observed','legal_negligence':None}
