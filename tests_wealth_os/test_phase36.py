"""Phase 3.6 unit, archival parity and headless UI tests. Fixtures never published."""
import unittest
from unittest.mock import patch
from datetime import date
from copy import deepcopy
import pandas as pd
import numpy as np
from wealth_os.etf_v43 import smart_rotation as s, bridge as b, joint_vintage as j, factor_doe as d
from wealth_os.etf_v43.v43_execution import planner as p
from wealth_os import smart_rotation_ui as ui
from wealth_os.ledger import demo_model
from test_dwz_render import Recorder
from test_phase35b import fixture,NOW

END=pd.Timestamp('2026-12-31T12:00Z')
MARK=np.array([100000.,0.,300000.,0.,300000.,300000.])
def evidence(price=(-2.,.5,2.),gap=(-.2,.2)):
    sig={};rows=[];ma={};dt=pd.Timestamp('2026-12-18')
    for i,m in enumerate(p.M):
        for k,v in dict(price_s=price[i],volume_s=-.3,delta_ratio=-.2,speed=-.2,ret=.02,score_change=.1,held_low=True).items():sig[m+'_'+k]=v
        rows.append(dict(market=m,price=price[i],volume=-.3,week_z=price[i],month_z=price[i],week_volume=-.3,month_volume=-.3,delta=-.2,speed=-.2,ret=.02,score_change=.1,observed='2026-12-17T05:30Z',open='2026-12-18T01:00Z',gap=gap[i] if i<2 else None))
        if i<2:ma['etf_'+m+'_gap']=gap[i]
    return s.inspect(s.Evidence('測試情境',str(dt.date()),'fixture',rows,pd.DataFrame([sig],index=[dt]),pd.DataFrame([ma],index=[dt]),[]))

class SmartTests(unittest.TestCase):
    def compare(self,e=None,**kw):
        return s.compare(e or evidence(),MARK,MARK,60000,confirmed=True,**kw)
    def test_pvd_parity_and_tilt(self):
        e=evidence();raw,g,states=s.target(e)
        w,ma,_=d.factors(e.signals,e.ma,True,True)
        np.testing.assert_allclose(raw,w.iloc[0]);np.testing.assert_equal(g,ma.iloc[0])
        self.assertEqual(states['TWII'],'low_confirmed')
        self.assertAlmostEqual(raw[0]-s.BASE[0],.05)
        self.assertAlmostEqual(raw[4]-s.BASE[4],-.05)
        for cap in b.CAPS:
            raw,_,_=s.target(e,cap);self.assertAlmostEqual(raw.sum(),1);self.assertLessEqual(raw[p.L].sum(),cap+1e-8)
    def test_nrs_never_used(self):
        e=evidence();base=s.target(e)[0]
        for m in p.M:e.signals[m+'_news']=100000.
        np.testing.assert_array_equal(s.target(e)[0],base)
    def test_comparison_consistent_cost(self):
        q=self.compare();self.assertFalse(q['formal'])
        self.assertEqual(len(q['results']),2)
        for r in q['results'].values():
            self.assertAlmostEqual(r['after'].sum()+r['fee'],MARK.sum()+60000,places=5)
            self.assertAlmostEqual(r['monthly'].sum()*(1+p.BUY),60000,places=5)
            self.assertNotIn('orders',r)
            self.assertGreaterEqual(r['after'][p.B]+1e-6,q['floor'])
        a,b_=q['results'].values()
        self.assertEqual(a['rotation'],0)
        self.assertGreater(b_['rotation'],0)
        self.assertLessEqual(b_['rotation'],.10*(MARK.sum()+60000))
        np.testing.assert_allclose(a['monthly'],b_['monthly'])
    def test_risk_and_confirmation_veto(self):
        for r in ('warning','danger','unknown','anything'):
            self.assertFalse(self.compare(risk=r)['results'])
        self.assertFalse(s.compare(evidence(),MARK,MARK,60000)['results'])
        self.assertTrue(self.compare(risk='ready')['results'])
    def test_frequency(self):
        for last,n in [(date(2026,12,1),1),(date(2026,10,1),15)]:
            q=self.compare(last=last,annual=n)
            self.assertEqual(list(q['results']),['僅新增資金'])
            self.assertFalse(q['rotation_allowed'])
        self.assertTrue(self.compare(last=date(2026,11,20),annual=1)['rotation_allowed'])
        with self.assertRaises(ValueError):self.compare(last=date(2027,1,1),annual=1)
        with self.assertRaises(ValueError):self.compare(annual=1)
    def test_ma_veto_and_free(self):
        q=self.compare(evidence(gap=(.01,.02)))
        for r in q['results'].values():self.assertEqual(r['after'][p.L].sum(),0.)
        q=s.compare(evidence(),MARK,np.zeros(6),0,confirmed=True)
        self.assertEqual(q['results']['新增資金＋輪轉']['rotation'],0.)
    def test_blocked_missing_or_future(self):
        for k,value in [('price',None),('week_z',2.),('observed','2026-12-18T02:00Z'),('gap',None)]:
            e=evidence();e.rows[0][k]=value;s.inspect(e)
            self.assertTrue(e.blocks);self.assertFalse(self.compare(e)['results'])
        with self.assertRaises(ValueError):s.compare(evidence(),MARK,MARK*2,60000,confirmed=True)
    def test_shock(self):
        x=s.stress([70,10,0,0,0,20],.02)[1]
        self.assertAlmostEqual(x['loss'],18.4)
        self.assertAlmostEqual(x['loss_pct'],.184)
        self.assertEqual(s.stress([0]*6)[0]['loss_pct'],None)
    def test_render_no_write(self):
        m=demo_model();before=deepcopy(m)
        fake=Recorder(ui.HIST,overrides={'確認這是虛構金額，只作研究比較':True})
        fake.slider=lambda *args,**kw:2
        fake.bar_chart=lambda frame,**kw:np.testing.assert_allclose(frame.sum().to_numpy(),100)
        with patch.object(b,'load',return_value=(('x',pd.DataFrame(index=[pd.Timestamp('2026-12-18')]),pd.DataFrame(index=[pd.Timestamp('2026-12-18')]),'x','x'),None,'fixture',0)),patch.object(s,'historical',return_value=evidence()):
            ui.render(m,'2026-12-31',lambda items:fake.metrics.extend(items),st=fake,now=END)
        self.assertEqual(m,before);self.assertEqual(len(fake.tables),5)
        self.assertFalse(fake.downloads)
        self.assertIn('3. 看懂這次資金配置與輪動差異',fake.sections)
    def test_before_protocol_empty_ui(self):
        fake=Recorder(ui.LATEST)
        with patch.object(j,'load',return_value=([],{},'fixture')):
            ui.render({},'2026-12-31',lambda items:fake.metrics.extend(items),st=fake,now=END)
        self.assertEqual(len(fake.tables),0)
        self.assertNotIn('2. 這個月想試算多少資金？',fake.sections)
    def test_readonly_risk_blocks(self):
        fake=Recorder(ui.HIST,overrides={'確認這是虛構金額，只作研究比較':True,'唯讀連動目前帳本的風險雷達（選用）':True})
        m=demo_model();before=deepcopy(m)
        with patch.object(b,'load',return_value=(('x',pd.DataFrame(index=[pd.Timestamp('2026-12-18')]),pd.DataFrame(index=[pd.Timestamp('2026-12-18')]),'x','x'),None,'fixture',0)),patch.object(s,'historical',return_value=evidence()),patch('wealth_os.risk.snapshot',return_value={'status':'danger','configured':True,'danger':['fixture']}):
            ui.render(m,'2026-12-31',lambda items:fake.metrics.extend(items),st=fake,now=END)
        self.assertEqual(m,before);self.assertEqual(len(fake.tables),2)

class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data,_,cls.fp,_=b.load()
        old,fp,cal,fetch=fixture();cls.cal=staticmethod(cal)
        prep=j.prepare(NOW,[],old,fp,fetch,cal,capture=True)
        cls.record=j.seal(prep,[],old,NOW+pd.Timedelta(minutes=2),'fixture','fixture','a'*40,'1','1')
        cls.now=pd.Timestamp(cls.record['decision_open_utc'])+pd.Timedelta(minutes=1)
    def sealed(self,records,when=None):
        now=self.now if when is None else when
        with patch.object(j,'expected_decisions',side_effect=lambda now:j_expected(now,self.cal)):
            return s.sealed(records,self.fp,now)
    def test_actual_historic_parity(self):
        e=s.historical(self.data,self.fp,self.data[2].index[-1],END)
        self.assertFalse(e.blocks)
        raw,gate,_=s.target(e);w,g,_=p.signal_targets(self.data[2],self.data[3])
        np.testing.assert_allclose(raw,w.iloc[-1]);np.testing.assert_equal(gate,g.iloc[-1])
    def test_latest_complete(self):
        e=self.sealed([self.record]);self.assertEqual(e.blocks,[])
        self.assertEqual(e.decision,self.record['decision_date']);self.assertEqual(len(e.rows),3)
        self.assertTrue(s.compare(e,MARK,MARK,60000,confirmed=True)['results'])
    def test_quarantine_no_silent_fallback(self):
        r=deepcopy(self.record);r['markets']['SOX']['audit']['校驗']='QUARANTINED_LEGACY_OVERLAP'
        e=self.sealed([r]);self.assertTrue('SOX' in e.blocks[0])
        self.assertFalse(s.compare(e,MARK,MARK,60000,confirmed=True)['results'])
    def test_missing_and_stale_and_future(self):
        self.assertTrue(self.sealed([]).blocks)
        self.assertTrue(self.sealed([self.record],self.now+pd.Timedelta(days=7)).blocks)
        self.assertTrue(self.sealed([self.record],self.now-pd.Timedelta(minutes=15)).blocks)
    def test_before_and_after_protocol(self):
        e=s.sealed([],self.fp,END)
        self.assertTrue(e.blocks);self.assertIsNone(e.decision)
    def test_latest_ui_without_switching_source(self):
        fake=Recorder(ui.LATEST)
        with patch.object(j,'load',return_value=([self.record],{},self.fp)),patch.object(j,'expected_decisions',side_effect=lambda now:j_expected(now,self.cal)):
            ui.render({},'2027-01-08',lambda items:fake.metrics.extend(items),st=fake,now=self.now)
        self.assertEqual(len(fake.tables),2)
        self.assertIn('2. 這個月想試算多少資金？',fake.sections)

j_expected=j.expected_decisions
