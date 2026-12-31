"""Synthetic, in-memory fixtures only. No actual archives are created."""
import unittest
from unittest.mock import patch
from copy import deepcopy
import pandas as pd
import numpy as np
from wealth_os.etf_v43 import prospective_doe as f, joint_vintage as j, factor_doe as d, nrs_vintage as v
from wealth_os.etf_v43.v43_execution import planner as p
from test_phase35b import fixture, JointTests
from test_dwz_render import Recorder
from wealth_os import prospective_doe_ui as ui

def series(n=36):
    # A minimal isolated chain to exercise the post-load evaluator.
    # Inputs mimic already validated packets; not acceptable to j.load().
    weeks=pd.date_range('2027-01-08',periods=n,freq='7D')
    expected=[];packets=[];joined=[]
    group=('a'*64,'fixture-cal','fixture-provider','fixture-model','b'*64,'c'*64,'fixture-cal')
    prev=None
    for i,date in enumerate(weeks):
        end=(date+pd.Timedelta(days=6)).date().isoformat()
        day=date.date().isoformat()
        op=(date+pd.Timedelta(hours=1)).tz_localize('UTC').isoformat()
        at=date.tz_localize('UTC').isoformat()
        expected.append(dict(week_end=end,decision_date=day,decision_open_utc=op))
        markets={}
        for k,t in enumerate(p.M):
            obs={'價格S':-2.+.1*k,'量能S':-.2,'量差比':-.2,'量能速度':-.2,
                 '週報酬':.01,'S變動':.2,'守低（週）':True}
            markets[t]={'observation':obs}
            joined.append(dict(week_end=end,market=t,market_date=day,decision_closed=True,
                decision_date=day,decision_open_utc=op,group=group,nrs_gate=bool(k%2),
                reason='fixture PASS',nrs_sha256='e'*64,low_opportunity=True))
        etfs={}
        for k,t in enumerate(p.A):
            data=[]
            for h,x in enumerate(weeks[max(0,i-7):i],max(0,i-7)):
                z=100*(1+.002*(k+1))**h
                data.append([x.date().isoformat(),z,z,z,z,0,0,0])
            etfs[t]={'ma20':{'gap':-.1},'bars':data}
        packet=dict(week_end=end,decision_date=day,decision_open_utc=op,observed_at_utc=at,
            code_sha256=group[0],calendar_version=group[1],provider_version=group[2],
            previous=prev,markets=markets,etfs=etfs)
        packets.append(packet);prev=v.digest(packet)
    now=pd.Timestamp(expected[-1]['decision_open_utc'])+pd.Timedelta(minutes=10) if expected else pd.Timestamp('2026-12-31T00:00Z')
    return packets,joined,expected,now

def eval_series(packets,joined,expected,now):
    with patch.object(j,'expected_decisions',return_value=expected),patch.object(j,'joined',return_value=joined):
        return f.evaluate(packets,[],now)

def relink(packets):
    prev=None
    for x in packets:x['previous']=prev;prev=v.digest(x)

class ProspectiveTests(unittest.TestCase):
    def test_empty_no_fake_metrics(self):
        r=eval_series(*series(0));self.assertEqual(r['expected'],0)
        self.assertFalse(r['performance']);self.assertFalse(r['formal']);self.assertFalse(r['continuous_strategy_evaluated'])
    def test_short_windows_no_return_output(self):
        r=eval_series(*series(8))
        self.assertEqual(r['common_count'],8);self.assertEqual(r['matured_count'],3)
        self.assertEqual(r['cohorts'][0]['nonoverlap'],1)
        self.assertFalse(r['performance'])
        self.assertNotIn('ratios',r['ledger'][0])
    def test_full_common_gate_all_eight_same_dates(self):
        args=series()
        r=eval_series(*args)
        c=r['cohorts'][0];self.assertEqual(c['paired'],36);self.assertEqual(c['matured'],31)
        self.assertTrue(c['ready']);self.assertEqual(c['nonoverlap'],8)
        q=r['performance'][0];self.assertEqual(len(q['events']),31)
        self.assertEqual(set(q['averages']),{a for a,_,_,_ in d.ARMS})
        self.assertEqual(len(q['effects']),7)
        self.assertFalse(r['formal'])
        self.assertFalse(r['continuous_strategy_evaluated'])
        self.assertEqual(q['averages']['P'],q['averages']['PVD'])
        self.assertNotEqual(q['averages']['P'],q['averages']['PN'])
    def test_missing_nrs_is_not_false(self):
        args=series()
        for r in args[1]:
            if r['market']=='SOX':r.update(group=None,nrs_gate=None,reason='quarantined')
        q=eval_series(*args)
        self.assertEqual(q['common_count'],0)
        self.assertFalse(q['performance'])
        self.assertEqual(q['ledger'][0]['SOX'],'quarantined')
        self.assertEqual(next(x for x in q['market_progress'] if x['market']=='SOX')['paired'],0)
    def test_versions_not_mixed(self):
        args=series()
        for r in args[1]:
            if r['market']=='SOX':r['group']=r['group'][:-1]+('other',)
        q=eval_series(*args)
        self.assertEqual(q['common_count'],0)
        self.assertFalse(q['performance'])
        self.assertEqual(q['ledger'][0]['pairing'],'NRS 版本不一致')
    def test_low_opportunity_gate(self):
        args=series()
        for r in args[1]:
            if r['market']=='TWII':r['low_opportunity']=False
        q=eval_series(*args)
        self.assertEqual(q['matured_count'],31);self.assertFalse(q['performance'])
    def test_missing_week_not_bridged(self):
        packets,joined,expected,now=series(9)
        missing=packets.pop(2)
        joined=[r for r in joined if r['week_end']!=missing['week_end']]
        relink(packets)
        q=eval_series(packets,joined,expected,now)
        self.assertEqual(q['expected'],9);self.assertEqual(q['sealed'],8)
        self.assertEqual(q['matured_count'],1)
        self.assertIn('缺漏',q['ledger'][0]['maturity'])
    def test_fixed_witness_not_later_revision(self):
        args=series(8);witness=args[0][5];witness['etfs']['0050']['bars'].pop(0)
        relink(args[0]);q=eval_series(*args)
        self.assertEqual(q['matured_count'],2)
        self.assertIn('不完整',q['ledger'][0]['maturity'])
    def test_wrong_version_or_calendar_blocks_window(self):
        for field,value in [('provider_version','different'),('decision_date','2027-01-09')]:
            args=series(6);args[0][2][field]=value;relink(args[0])
            q=eval_series(*args);self.assertEqual(q['matured_count'],0)
    def test_coverage_counts_missing_expected_weeks(self):
        packets,joined,expected,now=series(45)
        packets=packets[:34];joined=joined[:34*3]
        q=eval_series(packets,joined,expected,now)
        self.assertGreaterEqual(q['matured_count'],26)
        self.assertLess(q['cohorts'][0]['coverage'],.8)
        self.assertFalse(q['performance'])
    def test_factorial_contrast_known(self):
        r={name: 2*v+3*dd+7*n+5*v*dd+11*v*n+13*dd*n+17*v*dd*n
            for name,v,dd,n in d.ARMS}
        effects={x['factor']:x['effect'] for x in f._effects(r)}
        self.assertAlmostEqual(effects['V × D × N'],17)
        self.assertAlmostEqual(effects['V × D'],5+17/2)
        self.assertAlmostEqual(effects['N'],7+11/2+13/2+17/4)
    def test_same_later_price_ratio_and_cost(self):
        packets,rr,_,_=series(6)
        q=f._target_responses(packets[0],rr[:3],{'ratios':(1.,)*6})
        for x in q.values():self.assertAlmostEqual(x,(1-p.SELL)/(1+p.BUY)-1)
        r=f._target_responses(packets[0],rr[:3],{'ratios':(1.,2.,1.,2.,1.,1.)})
        changed=deepcopy(packets[0])
        for z in changed['etfs'].values():z['ma20']['gap']=.1
        blocked=f._target_responses(changed,rr[:3],{'ratios':(1.,2.,1.,2.,1.,1.)})
        self.assertGreater(r['P'],blocked['P'])
        self.assertAlmostEqual(blocked['P'],q['P'])
    def test_actual_validated_fixture_packet_no_nrs(self):
        old,fp,cal,fetch=fixture();now=pd.Timestamp('2027-01-08T00:05Z')
        prep=j.prepare(now,[],old,fp,fetch,cal,capture=True)
        pkt=j.seal(prep,[],old,now+pd.Timedelta(minutes=2),'fixture','fixture','a'*40,'1','1')
        r=f.evaluate([pkt],[],'2027-01-08T02:00Z',cal)
        self.assertEqual(r['sealed'],1);self.assertEqual(r['common_count'],0)
        self.assertFalse(r['performance'])
    def test_ui_empty_and_pending_and_ready(self):
        class UI(Recorder):
            def columns(self,k):return [self]*k
            def metric(self,label,value,**kwargs):self.metrics.append((label,value))
            def line_chart(self,fig,**kwargs):self.figures.append(fig)
        for weeks in (0,8,36):
            fake=UI('',session={'untouched':1})
            result=eval_series(*series(weeks))
            with patch.object(j,'load',return_value=([],{},'fixture')),patch.object(f,'evaluate',return_value=result):
                ui.render(fake,[],pd.Timestamp('2027-09-01T00:00Z'))
            self.assertEqual(fake.session_state,{'untouched':1})
            self.assertTrue(any('四因子前瞻樣本' in s for s in fake.sections))
            self.assertEqual(len(fake.figures),int(weeks==36))
            self.assertEqual(len(fake.downloads),int(weeks>0)+int(weeks==36))

# Do not import the other TestCase into discovery as a second copy.
del JointTests
