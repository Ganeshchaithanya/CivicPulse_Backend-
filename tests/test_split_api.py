"""Independent API-only hosting contract, without the frontend directory."""
import os,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ['CIVICPULSE_LLM_MODE']='offline'
os.environ['CIVICPULSE_ALLOWED_ORIGINS']='http://127.0.0.1:5173,http://localhost:5173'
from fastapi.testclient import TestClient
from civicpulse.api import app
ROOT=Path(__file__).resolve().parents[1]
results=[]
def check(name,condition):
 results.append({'name':name,'passed':bool(condition)})
 print('PASS' if condition else 'FAIL',name,flush=True)
with TestClient(app) as c:
 health=c.get('/health')
 check('Backend independently serves health endpoint',health.status_code==200 and health.json()['status']=='ok')
 check('API root is JSON even with HTML accept header',c.get('/',headers={'Accept':'text/html'}).headers['content-type'].startswith('application/json'))
 check('Backend does not serve frontend files',c.get('/app').status_code==404 and c.get('/assets/app.js').status_code==404 and not (ROOT/'web').exists())
 headers={'Origin':'http://127.0.0.1:5173','Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type,x-demo-token'}
 pre=c.options('/citizen/report',headers=headers)
 check('Allowed frontend preflight accepts token header',pre.status_code==200 and pre.headers.get('access-control-allow-origin')==headers['Origin'] and 'X-Demo-Token' in pre.headers.get('access-control-allow-headers',''))
 config=c.get('/app/config',headers={'Origin':'http://localhost:5173'})
 check('Allowed frontend receives config without keys',config.status_code==200 and config.headers.get('access-control-allow-origin')=='http://localhost:5173' and not any('key' in k or 'secret' in k for k in config.json()))
 blocked=c.options('/app/login',headers={**headers,'Origin':'https://untrusted.invalid'})
 check('Unapproved origin is rejected',blocked.status_code==400 and 'access-control-allow-origin' not in blocked.headers)
 unauthorized=c.get('/app/config',headers={'Origin':'null'})
 check('File origin cannot obtain CORS permission','access-control-allow-origin' not in unauthorized.headers)
 login=c.post('/app/login',json={'role':'citizen','account':'citizen-a','pin':'1234'},headers={'Origin':'http://127.0.0.1:5173'})
 check('Citizen login via separate frontend origin',login.status_code==200 and login.json()['role']=='citizen' and login.headers.get('access-control-allow-origin')=='http://127.0.0.1:5173')
 check('Unauthorized authority requests still denied',c.get('/officer/queue',headers={'X-Demo-Token':'citizen-a'}).status_code==403)
summary={'passed':sum(x['passed'] for x in results),'failed':sum(not x['passed'] for x in results),'results':results}
(ROOT/'outputs/split_api_results.json').write_text(json.dumps(summary,indent=2))
print('SUMMARY',summary['passed'],summary['failed'])
if summary['failed']:sys.exit(1)
