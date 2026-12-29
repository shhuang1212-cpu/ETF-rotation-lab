import unittest
from pathlib import Path
from datetime import date
import numpy as np
import pandas as pd
from wealth_os.etf_v43.v42_lab.engine import load_snapshot
from wealth_os.etf_v43.v43_execution.planner import *

class PlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.op,cls.cl,cls.s,cls.ma,cls.freeze=load_snapshot()
        cls.w,cls.g,cls.states=signal_targets(cls.s,cls.ma)
        cls.ref=pd.read_csv(Path(__file__).resolve().parents[1]/'wealth_os'/'etf_v43'/'v43_execution'/'reference_curve.csv',index_col='Date',parse_dates=True)
    def test_historical_replay(self):
        # Recreate every execution from earlier DOE curve's previous holdings at
        # actual historical adjusted open, compare to audited daily NAV and weights.
        last=None;n=0;yr=None
        for i,dt in enumerate(self.ref.index):
            row=self.ref.loc[dt];d=dt.date()
            if d.year!=yr:yr=d.year;n=0
            if i==0:mark=np.zeros(6);cash=1e6
            else:
                prev=self.ref.iloc[i-1]
                mark=prev[A].to_numpy(float)*prev.nav/self.cl.iloc[i-1].to_numpy()*self.op.iloc[i].to_numpy()
                cash=prev.cash*prev.nav+row.deposit
            if dt in self.freeze:
                self.assertAlmostEqual((mark/self.op.iloc[i].to_numpy()*self.cl.iloc[i].to_numpy()).sum()+cash,row.nav,places=5);continue
            week=self.w.index[self.w.index.searchsorted(dt,side='right')-1]
            rotate=(dt in self.w.index) and permitted(last,n,d)[0]
            res=plan(mark,mark,cash,self.w.loc[week],self.g.loc[week],rotate=rotate)
            if res['rotation']>1e-6:last=d;n+=1
            close=res['after']/self.op.iloc[i].to_numpy()*self.cl.iloc[i].to_numpy()
            np.testing.assert_allclose(close,row[A].to_numpy(float)*row.nav,rtol=1e-8,atol=1e-5,err_msg=str(dt))
            self.assertAlmostEqual(res['fee'],row.cost,places=5)
        self.assertEqual(n,int(self.ref.loc['2026'].rotation.sum()))
    def test_gate_and_strict_source(self):
        m=np.array([233333.333,0,233333.333,0,233333.334,300000.])
        raw=np.array([.7/3,.1125,.7/3,0,.7/3,.1875])
        r=plan(m,m,0,raw,[True,False])
        self.assertAlmostEqual(r['rotation'],100000.,places=3)
        self.assertAlmostEqual(r['after'][B],200000,places=3)
        self.assertTrue(all(x['ETF']=='00865B' for x in r['orders'] if x['動作']=='賣'))
        r=plan(m,m,60000,raw,[False,False])
        self.assertAlmostEqual(r['after'][1],0)
        self.assertAlmostEqual(r['after'][3],0)
    def test_reserve_and_pledge(self):
        m=np.array([233333.333,0,233333.333,0,233333.334,300000.]);f=m.copy();f[B]=20000
        raw=np.array([.7/3,.1125,.7/3,0,.7/3,.1875])
        r=plan(m,f,0,raw,[True,False],operational=True,bond_floor=290000)
        self.assertLessEqual(r['rotation'],10000+.01)
        self.assertGreaterEqual(r['after'][B],290000-1e-6)
    def test_live_gate(self):
        today=date(2026,12,19);snap=date(2026,12,18)
        context={'blocks':[],'personal':True,'held':{'0050':10.,'00935':20.},'quote_dates':[snap]}
        flags=dict(complete=True,frozen=False,scope_ok=True,checked=True)
        self.assertFalse(personal_blocks(context,snap,snap,today,**flags))
        self.assertTrue(personal_blocks(context,date(2026,12,1),snap,today,**flags))
        self.assertTrue(personal_blocks(context,snap,snap,today,**dict(flags,scope_ok=False)))
        self.assertTrue(personal_blocks(context,snap,snap,today,**dict(flags,checked=False)))
        self.assertTrue(personal_blocks(context,snap,snap,today,**dict(flags,complete=False)))
        self.assertTrue(personal_blocks(context,snap,snap,today,**dict(flags,frozen=True)))
        self.assertTrue(personal_blocks(dict(context,blocks=['家庭風控暫停']),snap,snap,today,**flags))
    def test_frequency(self):
        self.assertFalse(permitted(date(2026,12,1),1,date(2026,12,19))[0])
        self.assertFalse(permitted(None,15,date(2026,12,19))[0])
        self.assertTrue(permitted(None,0,date(2026,12,19))[0])
        last,n,err=rotation_history([{'資金來源':'輪動換倉','日期':'2026-11-01'}]*2,date(2026,12,19))
        self.assertEqual(n,1)
        self.assertEqual(last,date(2026,11,1))
        self.assertFalse(err)
if __name__=='__main__':unittest.main()
