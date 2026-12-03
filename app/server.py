"""Local HTTP application; live REST credentials remain server-side."""
import os, json, hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from .bitrix import BitrixClient, BitrixError
from .store import db, sync, rules, record_event, event_key, snapshot, log

ROOT=Path(__file__).resolve().parents[1]
DB=os.environ.get('DB_PATH',str(ROOT/'sales.sqlite3'))
WEBHOOK=os.environ.get('BITRIX_WEBHOOK','')
TOKEN=os.environ.get('BITRIX_EVENT_TOKEN','')
CLIENT=BitrixClient(WEBHOOK) if WEBHOOK else None
DEMO=not CLIENT

def seed(con):
    if con.execute('SELECT COUNT(*) FROM deals').fetchone()[0]==0:
        sync(con,json.loads((ROOT/'docs/sample-deals.json').read_text()))
        rules(con)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):
        print(self.command, urlsplit(self.path).path)
    def send(self,status,body,ctype='application/json'):
        if ctype=='application/json': body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(body))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/health': return self.send(200,{'status':'ok','mode':'demo' if DEMO else 'live'})
        if path=='/': return self.send(200,(ROOT/'index.html').read_bytes(),'text/html; charset=utf-8')
        if path in ('/app.js','/style.css','/docs/sample-deals.json'):
            mime={'/app.js':'text/javascript','/style.css':'text/css','/docs/sample-deals.json':'application/json'}[path]
            return self.send(200,(ROOT/path[1:]).read_bytes(),mime+'; charset=utf-8')
        if path=='/api/state':
            with db(DB) as con:
                if DEMO: seed(con)
                state=snapshot(con); state['mode']='demo' if DEMO else 'live'
            return self.send(200,state)
        return self.send(404,{'error':'Not found'})
    def do_POST(self):
        path=urlsplit(self.path).path
        try:
            length=int(self.headers.get('Content-Length',0))
            if not 0<=length<=65536: return self.send(413,{'error':'Payload too large'})
            raw=self.rfile.read(length)
            if self.headers.get('Content-Type','').startswith('application/x-www-form-urlencoded'):
                form=parse_qs(raw.decode(),keep_blank_values=True); get=lambda key:form.get(key,[''])[0]
                body={'event':get('event'),'ts':get('ts'),'event_handler_id':get('event_handler_id'),'data':{'FIELDS':{'ID':get('data[FIELDS][ID]')}},'auth':{'application_token':get('auth[application_token]')}}
            else: body=json.loads(raw or b'{}')
            if path=='/webhook':
                if DEMO or not TOKEN or not hmac.compare_digest(str(body.get('auth',{}).get('application_token','')),TOKEN): return self.send(403,{'error':'Invalid event token'})
                kind=body['event']; deal_id=int(body['data']['FIELDS']['ID'])
                if kind not in ('ONCRMDEALADD','ONCRMDEALUPDATE'): return self.send(400,{'error':'Unsupported event'})
                key=event_key(kind,deal_id,body['ts'],body.get('event_handler_id',''))
                deal=CLIENT.get_deal(deal_id)
                with db(DB) as con: accepted=record_event(con,key,kind,deal_id,deal); rules(con)
                return self.send(200,{'accepted':accepted})
            if self.headers.get('Origin') not in (None,'http://'+self.headers.get('Host','')) or not self.headers.get('Content-Type','').startswith('application/json'):
                return self.send(403,{'error':'Invalid origin or content type'})
            if path=='/api/sync':
                with db(DB) as con:
                    if DEMO: seed(con); count=con.execute('SELECT COUNT(*) FROM deals').fetchone()[0]
                    else: count=sync(con,CLIENT.deals())
                return self.send(200,{'count':count})
            if path=='/api/rules':
                with db(DB) as con: count=rules(con)
                return self.send(200,{'created':count})
            if path=='/api/approve':
                task_id=int(body['id'])
                with db(DB) as con:
                    task=con.execute("SELECT * FROM tasks WHERE id=? AND status='pending'",(task_id,)).fetchone()
                    if not task: return self.send(409,{'error':'Task already processed or missing'})
                    if not con.execute("UPDATE tasks SET status='sending' WHERE id=? AND status='pending'",(task_id,)).rowcount: return self.send(409,{'error':'Concurrent approval'})
                try:
                    remote='demo' if DEMO else str(CLIENT.create_task(task['deal_id'],task['owner'],task['title'])['task']['id'])
                except Exception:
                    with db(DB) as con: con.execute("UPDATE tasks SET status='review' WHERE id=?",(task_id,)); log(con,'review',str(task_id))
                    return self.send(502,{'error':'Outcome unknown; reconcile manually before retry'})
                with db(DB) as con: con.execute("UPDATE tasks SET status='sent',remote_id=? WHERE id=?",(remote,task_id)); log(con,'approve',str(task_id))
                return self.send(200,{'status':'sent'})
            return self.send(404,{'error':'Not found'})
        except (ValueError,KeyError,TypeError,AttributeError): return self.send(400,{'error':'Invalid payload'})
        except BitrixError: return self.send(502,{'error':'Bitrix24 REST request failed'})

if __name__=='__main__':
    host=os.environ.get('HOST','127.0.0.1'); port=int(os.environ.get('PORT','8000'))
    print(f'Sales operations: http://{host}:{port} ({"demo" if DEMO else "live"})')
    ThreadingHTTPServer((host,port),Handler).serve_forever()
