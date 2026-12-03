"""SQLite persistence; transactions isolate sync, event deduplication and task approval."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json

SCHEMA = '''
CREATE TABLE IF NOT EXISTS deals(id INTEGER PRIMARY KEY,title TEXT NOT NULL,stage TEXT NOT NULL,amount_minor INTEGER NOT NULL,currency TEXT NOT NULL,owner INTEGER NOT NULL,modified TEXT NOT NULL,category INTEGER NOT NULL,semantic TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(key TEXT PRIMARY KEY,kind TEXT NOT NULL,deal_id INTEGER NOT NULL,received TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,deal_id INTEGER NOT NULL,rule TEXT NOT NULL,title TEXT NOT NULL,owner INTEGER NOT NULL,status TEXT NOT NULL DEFAULT 'pending',remote_id TEXT, UNIQUE(deal_id,rule));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,action TEXT NOT NULL,detail TEXT NOT NULL,at TEXT NOT NULL);
'''
def now(): return datetime.now(timezone.utc).isoformat()

@contextmanager
def db(path):
    con=sqlite3.connect(path,timeout=10)
    con.row_factory=sqlite3.Row
    try:
        con.executescript(SCHEMA)
        with con: yield con
    finally: con.close()

def normalize(raw):
    try: amount=int((Decimal(str(raw.get('OPPORTUNITY') or 0))*100).quantize(Decimal('1')))
    except (InvalidOperation,ValueError,OverflowError): raise ValueError('Invalid opportunity') from None
    stage=str(raw.get('STAGE_ID') or 'NEW')
    semantic=str(raw.get('STAGE_SEMANTIC_ID') or ('S' if stage=='WON' else 'F' if stage=='LOSE' else 'P'))
    modified=datetime.fromisoformat(str(raw.get('DATE_MODIFY') or now()).replace('Z','+00:00'))
    if modified.tzinfo is None: modified=modified.replace(tzinfo=timezone.utc)
    return (int(raw['ID']),str(raw.get('TITLE') or 'Без названия'),stage,amount,str(raw.get('CURRENCY_ID') or 'RUB'),int(raw.get('ASSIGNED_BY_ID') or 0),modified.astimezone(timezone.utc).isoformat(),int(raw.get('CATEGORY_ID') or 0),semantic)

def upsert(con, raw):
    con.execute('INSERT INTO deals VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,stage=excluded.stage,amount_minor=excluded.amount_minor,currency=excluded.currency,owner=excluded.owner,modified=excluded.modified,category=excluded.category,semantic=excluded.semantic WHERE excluded.modified>=deals.modified',normalize(raw))

def log(con,action,detail): con.execute('INSERT INTO audit(action,detail,at) VALUES(?,?,?)',(action,detail,now()))

def sync(con, rows):
    count=0
    for row in rows: upsert(con,row); count+=1
    log(con,'sync',str(count)); return count

def event_key(kind, deal_id, ts, handler):
    return hashlib.sha256(json.dumps([kind,deal_id,ts,handler],separators=(',',':')).encode()).hexdigest()

def record_event(con,key,kind,deal_id,raw):
    cur=con.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?)',(key,kind,deal_id,now()))
    if not cur.rowcount: return False
    upsert(con,raw); log(con,'event',f'{kind}: {deal_id}'); return True

def rules(con,days=5,threshold=200000):
    cutoff=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
    rows=con.execute("SELECT * FROM deals WHERE semantic='P' AND owner>0").fetchall()
    n=0
    for row in rows:
        options=[]
        if row['modified']<cutoff: options.append(('stale','Связаться с клиентом по просроченной сделке'))
        if row['currency']=='RUB' and row['amount_minor']>=threshold*100: options.append(('high_value','Проверить условия крупной сделки'))
        for rule,title in options:
            n+=con.execute('INSERT OR IGNORE INTO tasks(deal_id,rule,title,owner) VALUES(?,?,?,?)',(row['id'],rule,title,row['owner'])).rowcount
    log(con,'rules',str(n)); return n

def snapshot(con):
    deals=[dict(x) for x in con.execute('SELECT * FROM deals ORDER BY id DESC')]
    tasks=[dict(x) for x in con.execute('SELECT * FROM tasks ORDER BY id DESC')]
    audit=[dict(x) for x in con.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 50')]
    return {'deals':deals,'tasks':tasks,'audit':audit}
