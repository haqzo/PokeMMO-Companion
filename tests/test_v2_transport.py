from pathlib import Path
import sys
import unittest
from urllib.parse import urlparse,parse_qs
from companion.services.market_v2_transport import history_url,fetch_history_v2,fetch_snapshot_v2,MAX_VISIBLE_BATCH
from companion.services.market_v2_contract import ContractError

NOW=1797264000
AT='2026-12-14T12:00:00Z'
class TransportTests(unittest.TestCase):
    def test_batch_dedup(self):
        url,ids=history_url([5004,5003,5004],'7d',{5004,5003})
        self.assertEqual(ids,[5004,5003]);self.assertEqual(parse_qs(urlparse(url).query),{'itemIds':['5004,5003'],'range':['7d']})
    def test_shared_response_and_partial(self):
        calls=[]
        def fetch(url):
            calls.append(url);return [{'itemId':5004,'points':[{'at':AT,'minPrice':100,'quantity':0}]}]
        got=fetch_history_v2(fetch,[5004,5003],'7d',{5004,5003},NOW)
        self.assertEqual(len(calls),1);self.assertEqual(set(got),{5004});self.assertEqual(got[5004]['quantity'][0][1],0)
        self.assertEqual(got[5004]['price'][0][1],100)
    def test_reject_unknown_and_invalid_ids(self):
        for ids in ([9],[True],[1.0],[1,True],[1,[]],[]):
            with self.subTest(ids=ids),self.assertRaises(ContractError):history_url(ids,'all',{1})
    def test_reject_oversized_and_unverified_range(self):
        with self.assertRaises(ContractError):history_url(list(range(1,MAX_VISIBLE_BATCH+2)),'7d',set(range(100)))
        with self.assertRaises(ContractError):history_url([1],'6m',{1})
    def test_snapshot_one_call(self):
        calls=[]
        def fetch(url):calls.append(url);return [{'itemId':1,'tradable':True,'latest':{'at':AT,'minPrice':42}}]
        self.assertEqual(fetch_snapshot_v2(fetch,NOW)[0]['price'],42);self.assertEqual(len(calls),1)
    def test_transport_failure_not_retried(self):
        calls=[]
        def fail(url):calls.append(url);raise TimeoutError()
        with self.assertRaises(TimeoutError):fetch_history_v2(fail,[1],'all',{1},NOW)
        self.assertEqual(len(calls),1)
if __name__=='__main__':unittest.main()
