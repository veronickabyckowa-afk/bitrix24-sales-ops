import unittest,tempfile
from pathlib import Path
from app.store import db,upsert,rules,record_event,snapshot,normalize
from app.bitrix import BitrixClient,BitrixError

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.path=Path(self.temp.name)/'test.db'
        self.deal={'ID':1,'TITLE':'Test','STAGE_ID':'NEW','OPPORTUNITY':'200000.01','CURRENCY_ID':'RUB','ASSIGNED_BY_ID':2,'DATE_MODIFY':'2020-01-01T00:00:00+00:00'}
    def tearDown(self): self.temp.cleanup()
    def test_money(self): self.assertEqual(normalize(self.deal)[3],20000001)
    def test_rules_idempotent(self):
        with db(self.path) as c:
            upsert(c,self.deal); self.assertEqual(rules(c),2); self.assertEqual(rules(c),0)
    def test_closed_deal_excluded(self):
        with db(self.path) as c:
            upsert(c,{**self.deal,'STAGE_ID':'WON'}); self.assertEqual(rules(c),0)
    def test_currency_not_mixed(self):
        with db(self.path) as c:
            upsert(c,{**self.deal,'CURRENCY_ID':'USD'}); self.assertEqual(rules(c),1)
    def test_event_dedup(self):
        with db(self.path) as c:
            self.assertTrue(record_event(c,'key','ONCRMDEALUPDATE',1,self.deal)); self.assertFalse(record_event(c,'key','ONCRMDEALUPDATE',1,self.deal)); self.assertEqual(len(snapshot(c)['deals']),1)
    def test_old_update_does_not_overwrite(self):
        with db(self.path) as c:
            upsert(c,{**self.deal,'DATE_MODIFY':'2021-01-01T00:00:00+00:00','TITLE':'New'}); upsert(c,self.deal); self.assertEqual(snapshot(c)['deals'][0]['title'],'New')
    def test_pagination(self):
        def transport(m,p): return {'result':[{'ID':1}],'next':50} if p['start']==0 else {'result':[{'ID':2}]}
        client=BitrixClient('https://example.bitrix24.com/rest/1/token/',transport); self.assertEqual([x['ID'] for x in client.deals()],[1,2])
    def test_write_no_retry(self):
        calls=[]
        def fail(m,p): calls.append(m); return {'error':'QUERY_LIMIT_EXCEEDED'}
        with self.assertRaises(BitrixError): BitrixClient('https://example.bitrix24.com/rest/1/token/',fail).create_task(1,2,'Title')
        self.assertEqual(len(calls),1)
    def test_https_required(self):
        with self.assertRaises(ValueError): BitrixClient('http://example.com/rest/1/key/')
if __name__=='__main__': unittest.main()
