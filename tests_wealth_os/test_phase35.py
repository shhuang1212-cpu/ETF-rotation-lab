"""Phase 3.5 historical parity and prospective no-lookahead tests."""
import unittest
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch
import sys
import numpy as np
import pandas as pd
from wealth_os.etf_v43 import factor_doe as d, bridge as b, nrs_vintage as v
from wealth_os.etf_v43.v43_execution import history as h,planner as p
from test_phase34 import source,fake_calendar,AT
from test_dwz_render import Recorder,load

def vintage():
    return v.make(source(),'a'*40,'b'*40,'daily-tagged','workflow_run','100','1',AT,'fixture',fake_calendar)

def prospective():
    # Test-only dated packet: not written anywhere, never used in app.
    x=deepcopy(vintage())
    x['source_updated_at_utc']='2027-01-05T01:00:00+00:00'
    x['observed_at_utc']='2027-01-05T01:20:00+00:00'
    for r in x['rows']:
        r['metrics']['as_of_date']='2027-01-04'
        r['expected_at_source']=r['expected_at_capture']='2027-01-04'
        r['market_close_utc']='2027-01-04T05:30:00+00:00' if r['metrics']['ticker']=='0050.TW' else '2027-01-04T21:00:00+00:00'
        r['row_sha256']=v.digest(r['metrics'])
    v.validate(x)
    return x

class DoeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data,cls.ref,_,_=b.load()
        cls.curves,cls.details,cls.rank,cls.fp=d.historic()
    def test_eight_registered_four_real_historical(self):
        self.assertEqual(len({x[0] for x in d.ARMS}),8)
        self.assertEqual(set(self.curves),{'P','PV','PD','PVD'})
        self.assertEqual(set(self.details),set(self.curves))
    def test_exact_original_factor_parity(self):
        for confirmation,vol,delta in [('volume',True,True),('price',False,False)]:
            a=p.signal_targets(self.data[2],self.data[3],confirmation=confirmation)
            z=d.factors(self.data[2],self.data[3],vol,delta)
            for x,y in zip(a,z):pd.testing.assert_frame_equal(x,y,check_exact=False,atol=1e-13)
    def test_full_nav_parity(self):
        old=self.ref['curves']['v43'];new=self.curves['PVD']
        pd.testing.assert_frame_equal(new,old[new.columns],check_exact=False,rtol=1e-9,atol=1e-6)
        self.assertAlmostEqual(h.metrics(new)['cagr'],.1981,places=4)
        self.assertEqual(int(new.rotation.sum()),18)
    def test_price_only_nav_parity(self):
        old,_=h.replay(self.data,confirmation='price');new=self.curves['P']
        pd.testing.assert_frame_equal(new,old[new.columns],check_exact=False,rtol=1e-9,atol=1e-6)
    def test_common_principal_execution_frozen_and_limits(self):
        for cur in self.curves.values():
            self.assertTrue(cur.principal.equals(self.curves['P'].principal))
            self.assertTrue(cur.loc[cur.index.isin(self.data[-1]),'cost'].eq(0).all())
            self.assertLessEqual(cur.groupby(cur.index.year).rotation.sum().max(),15)
            self.assertLessEqual(cur.sell_ratio.max(),.10+1e-8)
            dates=cur.index[cur.rotation.gt(0)]
            self.assertTrue((dates.to_series().diff().dropna().dt.days>=28).all())
    def test_training_only_ranking(self):
        self.assertEqual(self.rank,sorted(self.details,key=lambda k:(-self.details[k][0]['calmar'],-self.details[k][0]['cagr'],k)))
    def test_contrasts(self):
        q={k:({'cagr':i,'mdd':i,'calmar':i,'days':i,'fees':i,'turnover':i,'peak':i},)*2
           for k,i in [('P',0),('PV',2),('PD',3),('PVD',9)]}
        for r in d.effects(q,0):
            self.assertEqual((r['volume'],r['delta'],r['interaction']),(4,5,4))
    def test_nrs_false_never_new_leverage_and_preserves_risk_reduce(self):
        s,ma=self.data[2:4]
        _,_,base=d.factors(s,ma,True,True)
        news=pd.DataFrame(False,index=s.index,columns=p.M)
        w,g,states=d.factors(s,ma,True,True,news=news)
        self.assertTrue(w.iloc[:,p.L].eq(0).all().all())
        pd.testing.assert_frame_equal(states.eq('risk_reduce'),base.eq('risk_reduce'))
        self.assertFalse(states.eq('low_confirmed').any().any())
        with self.assertRaises(ValueError):d.factors(s,ma,True,True,news=news.iloc[1:])
    def test_nrs_all_true_is_original(self):
        s,ma=self.data[2:4]
        a=d.factors(s,ma,True,True)
        z=d.factors(s,ma,True,True,news=pd.DataFrame(True,index=s.index,columns=p.M))
        for x,y in zip(a,z):pd.testing.assert_frame_equal(x,y)
    def test_empty_and_preprotocol_coverage(self):
        r=d.readiness([],AT)
        self.assertFalse(r['can_evaluate']);self.assertEqual(len(r['eligible']),0)
        x=vintage();r=d.readiness([x],AT)
        self.assertEqual(len(r['first']),3)
        self.assertEqual(len(r['eligible']),2)
        self.assertEqual(len(r['prospective']),0)
        self.assertEqual(r['completed_outcomes'],0)
        self.assertFalse(r['formal'])
    def test_future_clock_rejected(self):
        with self.assertRaises(ValueError):d.readiness([vintage()],'2026-12-25T00:00:00Z')
    def test_same_market_and_cutoff_exact(self):
        x=prospective();now='2027-01-05T02:00:00Z';r=d.readiness([x],now)
        self.assertEqual(len(r['eligible']),2);self.assertEqual(len(r['prospective']),2)
        self.assertEqual(len(r['groups']),1);self.assertFalse(r['can_evaluate'])
        close='2027-01-04T21:00:00Z'
        self.assertIsNone(d.nrs_asof_gate([x],'QQQ','2027-01-04',close,x['observed_at_utc'])[0])
        self.assertFalse(d.nrs_asof_gate([x],'QQQ','2027-01-04',close,now)[0])
        self.assertIsNone(d.nrs_asof_gate([x],'QQQ','2027-01-04','2027-01-04T20:00:00Z',now)[0])
        with self.assertRaises(ValueError):d.nrs_asof_gate([x],'QQQ','2027-01-05',close,now)
        self.assertIsNone(d.nrs_asof_gate([x],'0050.TW','2027-01-04','2027-01-04T05:30:00Z',now)[0])
    def test_pre_registry_rejected_even_if_pass(self):
        x=vintage()
        close=next(r['market_close_utc'] for r in x['rows'] if r['metrics']['ticker']=='QQQ')
        self.assertIsNone(d.nrs_asof_gate([x],'QQQ','2026-12-24',close,'2026-12-26T04:00:00Z')[0])
    def test_no_sample_count_unlocks_without_joint_snapshots(self):
        r=d.readiness([prospective()],'2027-01-05T02:00:00Z')
        self.assertEqual(r['aligned_weeks'],0);self.assertFalse(r['can_evaluate'])
    def test_original_source_not_mutated(self):
        prev=self.data[2].copy(deep=True)
        d.factors(self.data[2],self.data[3],True,False)
        pd.testing.assert_frame_equal(prev,self.data[2])
        self.assertEqual(b.verify(),self.fp)

class DoeUITests(unittest.TestCase):
    def render(self,records):
        class UI(Recorder):
            def columns(self,k):return [self]*k
            def metric(self,label,value,**kwargs):self.metrics.append((label,value))
            def line_chart(self,fig,**kwargs):self.figures.append(fig)
        ui=UI('前段（截至2024）',session={'untouched':42})
        with patch.dict(sys.modules,{'streamlit':ui}),patch.object(v,'load',return_value=records):
            page=load('factor_doe_ui');page.render('2027-01-05T02:00:00Z')
        self.assertEqual(ui.session_state,{'untouched':42})
        return ui
    def test_empty_and_real_readonly_ui(self):
        for records,count in [([],0),([vintage()],2),([prospective()],2)]:
            ui=self.render(records)
            metrics=dict(ui.metrics)
            self.assertEqual(metrics['NRS 前瞻候選市場日'],str(count))
            self.assertEqual(metrics['已驗證 NRS 組績效'],'0 / 4 組')
            self.assertEqual(len(ui.figures),2)
            self.assertEqual(len(ui.downloads),1)
            q=pd.read_csv(BytesIO(ui.downloads[0][1]))
            self.assertEqual(set(q.arm),{'P','PV','PD','PVD'})
            self.assertEqual(len(q),8)
