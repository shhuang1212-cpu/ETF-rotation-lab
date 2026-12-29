import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from copy import deepcopy
import pandas as pd
import numpy as np
from wealth_os.etf_v43 import bridge as b
from wealth_os.etf_v43 import nrs_research as n

class Phase33(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive,cls.status,cls.stamp=n.load_archive()
        cls.data,cls.result,cls.fp,_=b.load()
        cls.join=n.aligned(cls.data,cls.archive,cls.stamp)
        cls.cov=n.coverage(cls.archive,cls.join)

    def raw(self):
        return pd.read_csv(b.OBS/n.CSV,dtype={'ticker':str,'as_of_date':str})

    def test_frozen_counts_and_quality(self):
        self.assertEqual(len(self.archive),1474)
        self.assertEqual(int(self.cov.daily_pass.sum()),78)
        self.assertEqual(int(self.cov.daily_warmup.sum()),1150)
        self.assertEqual(int(self.cov.daily_low_events.sum()),246)
        self.assertEqual(int(self.cov.formal_rows.sum()),0)
        self.assertEqual(self.cov.daily_pass.tolist(),[12,35,31])
        self.assertEqual(int(self.cov.weekly_pass.sum()),14)
        self.assertEqual(int(self.cov.weekly_decisions.sum()),303)
        self.assertEqual(int(self.cov.same_day.sum()),303)
        self.assertEqual(int(self.cov.low_with_nrs_pass.sum()),1)
        self.assertEqual(int(self.cov.low_with_bottom_confirm.sum()),0)

    def test_alignment_exact_exchange_dates_and_no_permission(self):
        self.assertEqual(len(self.join),774)
        self.assertFalse(self.join.eligible.any())
        self.assertFalse(self.join.snapshot_before_decision.any())
        for row in self.join[self.join.match].itertuples():
            self.assertEqual(row.market_date,row.nrs_date)
            self.assertEqual(n.MARKETS[row.market],row.ticker)
            self.assertLess(pd.Timestamp(row.observed_close),pd.Timestamp(row.decision_open))
        self.assertTrue(self.join.loc[~self.join.match,'nrs_pos'].isna().all())

    def test_no_forward_or_previous_fill(self):
        q=self.archive.set_index(['ticker','as_of_date'])
        # Saturday local date: no trading-day record even though Friday/Monday exist.
        x=n.match_fields(q,'TWII','2026-12-19 05:30:00+00:00','2026-12-21 01:00:00+00:00')
        self.assertFalse(x['match']);self.assertIsNone(x['nrs_pos'])
        x=n.match_fields(q,'IXIC',None,'2026-12-21 01:00:00+00:00')
        self.assertFalse(x['match']);self.assertIsNone(x['nrs_date'])

    def test_us_local_date_not_taiwan(self):
        q=self.archive.set_index(['ticker','as_of_date'])
        x=n.match_fields(q,'IXIC','2026-12-17 21:00:00+00:00','2026-12-18 01:00:00+00:00')
        self.assertTrue(x['match'])
        self.assertEqual(x['nrs_date'],'2026-12-17')
        self.assertFalse(x['eligible'])

    def test_future_observation_rejected(self):
        q=self.archive.set_index(['ticker','as_of_date'])
        for observed in ('2026-12-18 01:00:00+00:00','2026-12-18 21:00:00+00:00','2026-12-17'):
            with self.assertRaises(ValueError):
                n.match_fields(q,'IXIC',observed,'2026-12-18 01:00:00+00:00')

    def test_duplicate_rows_rejected(self):
        x=self.raw()
        with self.assertRaises(ValueError):n.validated(pd.concat([x,x.head(1)]),self.status)

    def test_bad_flag_and_numeric_rejected(self):
        for col,value in [('formal_signal_allowed',1),('pos_count',-1),('nrs_pos',float('inf')),
                          ('nrs_neg',4),('bottom_score',101),('dominant_side','BOGUS')]:
            x=self.raw();x.loc[0,col]=value
            with self.assertRaises(ValueError,msg=col):n.validated(x,self.status)

    def test_no_fake_pass(self):
        x=self.raw()
        i=x.index[x.data_quality.eq('PASS')][0]
        x.loc[i,'nrs_neg']=np.nan
        with self.assertRaises(ValueError):n.validated(x,self.status)

    def test_mismatched_status_rejected(self):
        z=deepcopy(self.status)
        z['latest_ticker_metrics'][0]['pos_count']+=1
        with self.assertRaises(ValueError):n.validated(self.raw(),z)

    def test_hash_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for name in n.HASHES:(root/name).write_bytes((b.OBS/name).read_bytes())
            self.assertEqual(len(n.load_archive(root)[0]),1474)
            (root/n.CSV).write_bytes((root/n.CSV).read_bytes()+b'\n')
            with self.assertRaises(ValueError):n.load_archive(root)

    def test_original_strategy_unchanged(self):
        prev=self.data[2].copy(deep=True)
        n.aligned(self.data,self.archive,self.stamp)
        pd.testing.assert_frame_equal(prev,self.data[2])
        m=b.h.metrics(self.result['curves']['v43'])
        self.assertAlmostEqual(m['cagr'],.1981,places=4)
        self.assertAlmostEqual(m['mdd'],-.1988,places=4)
        self.assertEqual(m['rotations'],18)

    def test_candidate_only_if_real_passed_and_current_fingerprint(self):
        args=(self.fp,self.archive,self.stamp)
        self.assertEqual(n.candidate_comparison(None,*args),[])
        c=SimpleNamespace(passed=True,synthetic=False,archive_fp=self.fp,observations=[
            {'市場':'TWII','週末日':'2026-12-23','量差比':.3,'價格S':1.1}])
        out=n.candidate_comparison(c,*args)
        self.assertEqual(out[0]['NRS 末日'],'2026-12-24')
        self.assertFalse(out[0]['同日（僅日期）'])
        self.assertIn('未開放',out[0]['聯合訊號'])
        self.assertNotIn('NRS 末日',c.observations[0])
        for prop,val in [('passed',False),('synthetic',True),('archive_fp','bad')]:
            x=deepcopy(c);setattr(x,prop,val)
            self.assertEqual(n.candidate_comparison(x,*args),[])

    def test_diagnostic_csv_keeps_missing_data_separate(self):
        from io import BytesIO
        q=pd.read_csv(BytesIO(n.diagnostic_csv(self.join)))
        self.assertEqual(len(q),774)
        self.assertTrue(q.loc[~q.match,'nrs_pos'].isna().all())
        self.assertFalse(q.eligible.any())
        self.assertIn('old_news_proxy',q)
        self.assertIn('snapshot_before_decision',q)
