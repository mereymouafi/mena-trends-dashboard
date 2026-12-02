import unittest
from datetime import date
import pandas as pd
from config import BATCHES, INDUSTRIES
from trends import parse_timeseries, align_batches, to_monthly, rank_months, TrendsError

class Tests(unittest.TestCase):
    def test_parse(self):
        names = BATCHES[0]
        payload = {'interest_over_time':{'timeline_data':[{'timestamp':'1640995200','values':[{'query':INDUSTRIES[n],'query_index':i,'value':'<1' if i==0 else '50','extracted_value':0 if i==0 else 50} for i,n in enumerate(names)]}]}}
        result = parse_timeseries(payload,names)
        self.assertEqual(result.iloc[0,0], .5)
        self.assertEqual(result.iloc[0,1], 50)
    def test_align(self):
        idx = pd.date_range('2022-01-01',periods=6,freq='MS')
        first = pd.DataFrame({n: [40]*6 for n in BATCHES[0]},index=idx)
        second = pd.DataFrame({n: [20]*6 for n in BATCHES[1]},index=idx)
        second[BATCHES[1][-1]] = 50
        result, quality = align_batches(first,second)
        self.assertEqual(quality['scale_factor'],2)
        self.assertEqual(result.shape,(6,8))
        self.assertEqual(result.iloc[0,-1],100)
        self.assertAlmostEqual(result.iloc[0,0],40)
        ranks = rank_months(to_monthly(result,date(2022,1,1),date(2022,6,10)),'SA',date(2022,1,1),date(2022,6,10))
        self.assertEqual(ranks.iloc[0].top_1,BATCHES[1][-1])
        self.assertEqual(ranks.iloc[-1].status,'partial')
        self.assertTrue(ranks.iloc[0].tied_scores)
    def test_weekly_weighting(self):
        df = pd.DataFrame({'x':[10,20,30]},index=pd.date_range('2022-01-23',periods=3,freq='7D'))
        out = to_monthly(df,date(2022,1,23),date(2022,2,12))
        self.assertAlmostEqual(out.iloc[0,0],(7*10+2*20)/9)
        self.assertAlmostEqual(out.iloc[1,0],(5*20+7*30)/12)
    def test_gap(self):
        df = pd.DataFrame({'x':[10,20,30]},index=pd.to_datetime(['2022-01-01','2022-02-01','2022-04-01']))
        # Unknown cadence should fail rather than fabricate March.
        with self.assertRaises(TrendsError):
            to_monthly(df,date(2022,1,1),date(2022,4,30))

if __name__ == '__main__': unittest.main()
