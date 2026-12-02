import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import gtab_engine as ge
from config import QUERY_GROUPS
from gtab_adapter import RequestBudget, AdapterError


class ResumeTests(unittest.TestCase):
    def test_scope_and_refresh(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ge, 'ROOT', Path(tmp)):
            start, end = date(2024,1,1), date(2024,1,31)
            a, fresh = ge.scope_snapshot('SA',start,end,False)
            self.assertFalse(fresh)
            self.assertEqual(ge.scope_snapshot('SA',start,end,False)[0],a)
            self.assertNotEqual(ge.scope_snapshot('AE',start,end,False)[0],a)
            b, fresh = ge.scope_snapshot('SA',start,end,True)
            self.assertTrue(fresh)
            self.assertNotEqual(a,b)
            self.assertEqual(ge.scope_snapshot('SA',start,end,False),(b,True))
            self.assertTrue(a.exists())

    def test_response_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            def fetch(params,ttl,refresh,before_http):
                before_http()
                return {'answer':1}, '2024-02-01'
            with patch('gtab_adapter.request_data',fetch):
                first = RequestBudget(1,True,path)
                first.fetch({'q':'x'})
                with self.assertRaises(AdapterError): first.fetch({'q':'y'})
            with patch('gtab_adapter.request_data',side_effect=AssertionError('unexpected HTTP')):
                second = RequestBudget(1,True,path)
                self.assertEqual(second.fetch({'q':'x'}),{'answer':1})
                self.assertEqual(second.used,0)

    def test_checkpoint_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'check.json'
            f=pd.DataFrame({'estimate':[1e-12], 'lower':[0.], 'upper':[2e-12]},index=pd.date_range('2024-01-01',periods=1))
            ge.save_checkpoint(p,f,'stamp','abc')
            g, stamp = ge.load_checkpoint(p,'abc')
            pd.testing.assert_frame_equal(f,g,check_freq=False)
            self.assertEqual(stamp,'stamp')
            self.assertEqual(ge.load_checkpoint(p,'def'),(None,None))

    def test_integration_resume_without_network(self):
        calls={'build':0,'query':0,'interrupt':True}
        dates=pd.date_range('2024-01-01','2024-01-31')
        class FakeGTAB:
            def __init__(self,dir_path,from_cli):
                self.dir_path=dir_path
                for p in ['data','output/google_anchorbanks']:
                    (Path(dir_path)/p).mkdir(parents=True)
                self.CONFIG={'GTAB':{}}
                self.pytrends=types.SimpleNamespace(last_censored=None)
            def set_hitraffic(self,x): pass
            def set_options(self,**kw): pass
            def _make_file_suffix(self): return 'test'
            def create_anchorbank(self,verbose):
                calls['build']+=1
                (Path(self.dir_path)/'output/google_anchorbanks/google_anchorbank_test.tsv').write_text('test bank')
            def set_active_gtab(self,name):
                self.anchor_bank_full=pd.DataFrame({'max_ratio':[1.,.1],'max_ratio_lo':[1.,.09],'max_ratio_hi':[1.,.11]},index=['a','b'])
            def new_query(self,query,**kw):
                calls['query']+=1
                if calls['interrupt'] and calls['query']==4:
                    raise AdapterError('budget reached')
                v=float(list(QUERY_GROUPS.values()).index(query)+1)
                return dict(ts_timestamp=dates,ts_max_ratio=[v]*31,ts_max_ratio_lo=[v-.1]*31,ts_max_ratio_hi=[v+.1]*31)
        pkg=types.ModuleType('gtab'); core=types.ModuleType('gtab.core'); core.TrendReq=object
        pkg.GTAB=FakeGTAB; pkg.core=core
        start,end=date(2024,1,1),date(2024,1,31)
        with tempfile.TemporaryDirectory() as tmp, patch.object(ge,'ROOT',Path(tmp)), patch.dict(sys.modules,{'gtab':pkg,'gtab.core':core}), patch.object(ge,'candidate_names',return_value=list(QUERY_GROUPS)[:24]) as candidates:
            with self.assertRaises(ge.TrendsError): ge.historical_gtab('SA',start,end)
            calls['interrupt']=False
            first=ge.historical_gtab('SA',start,end)
            self.assertEqual(first[2]['reused_queries'],3)
            self.assertTrue(first[2]['bank_reused'])
            self.assertEqual(calls['build'],1)
            second=ge.historical_gtab('SA',start,end)
            self.assertEqual(second[2]['reused_queries'],40)
            self.assertEqual(second[2]['http_attempts'],0)
            self.assertEqual(calls['query'],41)
            self.assertEqual(candidates.call_count,1)
            pd.testing.assert_frame_equal(first[0],second[0])
