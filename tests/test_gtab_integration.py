import unittest
from unittest.mock import patch
from datetime import date
import pandas as pd
from config import QUERY_GROUPS
from gtab_adapter import integer_frame, RequestBudget, AdapterError
from gtab_engine import choose_candidates, summarize, unpack_result

class IntegrationTests(unittest.TestCase):
    def test_censoring(self):
        p={'interest_over_time':{'timeline_data':[{'timestamp':'1704067200','values':[{'query':'a','value':'100','extracted_value':100},{'query':'b','value':'<1','extracted_value':0}]}]}}
        frame,flags=integer_frame(p,['a','b'])
        self.assertEqual(frame.b.iloc[0],0)
        self.assertTrue(flags.b.iloc[0])
        output={'ts_timestamp':['2024-01-01'],'ts_max_ratio':[0],'ts_max_ratio_lo':[0],'ts_max_ratio_hi':[.005]}
        transport=type('Transport',(),{'last_censored':flags})()
        self.assertAlmostEqual(unpack_result(output,transport,'b').upper.iloc[0],.01)
    def test_budget(self):
        b=RequestBudget(1)
        def fetch(params,ttl,refresh,before_http):
            before_http()
            return {}, 'stamp'
        with patch('gtab_adapter.request_data',fetch):
            b.fetch({'q':'a'})
            b.fetch({'q':'a'})
            self.assertEqual(b.used,1)
            with self.assertRaises(AdapterError): b.fetch({'q':'b'})
    def test_candidates(self):
        p=pd.Series(range(1,41),index=list(QUERY_GROUPS))
        names=choose_candidates(p)
        self.assertEqual(len(names),24)
        self.assertEqual(names[0],p.idxmax())
        self.assertEqual(names[-1],p.idxmin())
    def test_summary(self):
        idx=pd.date_range('2024-01-01','2024-01-31')
        series={n:pd.DataFrame({'estimate':i+1.,'lower':i+.9,'upper':i+1.1},index=idx) for i,n in enumerate(QUERY_GROUPS)}
        monthly,ranks,q=summarize(series,'SA',date(2024,1,1),date(2024,1,31))
        self.assertEqual(monthly.shape,(1,10))
        self.assertEqual(ranks.status.iloc[0],'complete')
        self.assertEqual(q['group_monthly'].shape,(1,40))
        self.assertTrue(ranks.leader_separated_by_rounding_bounds.iloc[0])
        series.pop(next(iter(series)))
        monthly,ranks,q=summarize(series,'SA',date(2024,1,1),date(2024,1,31))
        self.assertEqual(ranks.status.iloc[0],'insufficient data')
        self.assertTrue(pd.isna(ranks.top_1.iloc[0]))
