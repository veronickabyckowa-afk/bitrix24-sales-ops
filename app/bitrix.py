"""REST 1.x adapter for incoming Bitrix24 webhooks. No automatic write retries."""
import json
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

class BitrixError(Exception):
    pass

class BitrixClient:
    def __init__(self, webhook, transport=None):
        parsed = urlsplit(webhook)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.path.startswith('/rest/'):
            raise ValueError('Expected HTTPS incoming webhook URL')
        self.base = webhook.rstrip('/') + '/'
        self.transport = transport or self._request

    def _request(self, method, payload):
        req = Request(self.base + method + '.json', json.dumps(payload).encode(), {'Content-Type':'application/json'}, method='POST')
        try:
            with urlopen(req, timeout=15) as response:
                return json.load(response)
        except HTTPError as exc:
            raise BitrixError(f'HTTP {exc.code}') from None
        except (URLError, TimeoutError, ValueError):
            raise BitrixError('Network or response error') from None

    def call(self, method, payload=None, read=False):
        for attempt in range(3 if read else 1):
            try:
                data = self.transport(method, payload or {})
                if 'error' in data:
                    raise BitrixError(str(data['error']))
                if 'result' not in data:
                    raise BitrixError('Missing result')
                return data
            except BitrixError as exc:
                if not read or attempt == 2 or str(exc) not in ('HTTP 429','HTTP 503','QUERY_LIMIT_EXCEEDED','Network or response error'):
                    raise
                time.sleep(0.5 * 2**attempt)

    def deals(self):
        start = 0
        seen = set()
        while True:
            if start in seen:
                raise BitrixError('Repeated pagination cursor')
            seen.add(start)
            data = self.call('crm.deal.list', {'order':{'ID':'ASC'},'select':['ID','TITLE','STAGE_ID','OPPORTUNITY','CURRENCY_ID','ASSIGNED_BY_ID','DATE_MODIFY','CATEGORY_ID','STAGE_SEMANTIC_ID'],'start':start}, read=True)
            yield from data['result']
            if 'next' not in data: break
            start = data['next']

    def get_deal(self, deal_id):
        return self.call('crm.deal.get', {'id':int(deal_id)}, read=True)['result']

    def create_task(self, deal_id, responsible, title):
        return self.call('tasks.task.add', {'fields':{'TITLE':title,'RESPONSIBLE_ID':int(responsible),'UF_CRM_TASK':[f'D_{int(deal_id)}']}})['result']
