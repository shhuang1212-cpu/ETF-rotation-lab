"""Historical research regression: no live data or financial recommendations."""
import unittest
from copy import deepcopy
from datetime import date,timedelta
from wealth_os import backtest as b,rotation as r

TODAY="2026-12-27"
class Backtest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p=r.demo_policy();cls.rows=r.parse_market_csv(b.demo_csv(TODAY))
        cls.m=b.prepare(cls.rows,cls.p,"MOCK1")
        cls.a,cls.z,cls.k=b.window(cls.m,cls.p,"2021-12-27","2026-12-25")
        cls.grid=b.train_grid(cls.m,cls.p,cls.a,cls.k,1e6,20000,.05,1.5)
        cls.result=b.compare(cls.m,cls.p,cls.p,cls.a,cls.z,cls.k,1e6,20000,.05,1.5,cls.grid)
    def test_same_capital_dates_contributions(self):
        zz=[self.result[x] for x in ("original","variant","benchmark")]
        self.assertEqual(zz[0],zz[1])
        for z in zz:
            self.assertEqual(z["capital"],1e6)
            self.assertEqual(z["contributions"],1200000.)
            self.assertEqual(len(z["records"]),self.z-self.a+1)
            self.assertTrue(all(x["cash"]>=0 for x in z["records"]))
            self.assertEqual([x["flow"] for x in z["records"]],[x["flow"] for x in zz[0]["records"]])
    def test_next_day_no_year_overshoot(self):
        z=self.result["variant"]
        self.assertTrue(z["trades"])
        self.assertTrue(all(x["signal_date"] is None or self.m["dates"][self.m["dates"].index(x["signal_date"])+1]==x["date"] for x in z["trades"]))
        self.assertTrue(all(n<=self.p["max_rotation_sessions"] for n in z["turns"].values()))
        self.assertFalse(any(x["mode"]=="INIT" and x["symbol"]=="MOCKL" for x in z["trades"]))
    def test_dca_cost_cap(self):
        groups={}
        for x in self.result["variant"]["trades"]:
            if x["mode"]=="DCA":groups[x["date"]]=groups.get(x["date"],0)+x["gross"]+x["cost"]
        self.assertTrue(groups)
        self.assertTrue(all(v<=30000.01 for v in groups.values()))
    def test_grid_and_is_boundary(self):
        self.assertEqual(len(self.grid["rows"]),25)
        self.assertEqual(self.grid["center"]["threshold"],1)
        self.assertEqual(self.grid["center"]["step"],10)
        for metric in ("sharpe","cagr","mdd","turnover"):
            self.assertAlmostEqual(self.grid["center"][metric],self.result["is_m"][metric])
    def test_no_future_signal(self):
        cut=self.m["dates"][self.k]
        changed=[dict(x,close=str(float(x["close"])*1.4),adj_close=str(float(x["adj_close"])*1.4)) if x["date"]>cut else x for x in self.rows]
        other=b.prepare(changed,self.p,"MOCK1")
        self.assertNotEqual(other["data_hash"],self.m["data_hash"])
        self.assertEqual(b.signals(other,self.p,self.a,self.k),b.signals(self.m,self.p,self.a,self.k))
        z=b.run(other,self.p,self.a,self.k,b.signals(other,self.p,self.a,self.k),1e6,20000,.05,1.5)
        self.assertEqual(z["metrics"],b.run(self.m,self.p,self.a,self.k,b.signals(self.m,self.p,self.a,self.k),1e6,20000,.05,1.5)["metrics"])
    def test_data_validation(self):
        x=self.rows[100]
        with self.assertRaises(ValueError):b.prepare(self.rows+[x],self.p,"MOCK1")
        with self.assertRaises(ValueError):b.prepare([r for r in self.rows if r!=x],self.p,"MOCK1")
        with self.assertRaises(ValueError):b.prepare(self.rows,self.p,"MISSING")
    def test_short_window(self):
        with self.assertRaises(ValueError):b.window(self.m,self.p,self.m["first"],self.m["last"])
        with self.assertRaises(ValueError):b.window(self.m,self.p,"2026-01-01","2026-12-25")
    def test_gate_never_release(self):
        i=dict(sharpe=1.,mdd=.15,turnover=.1);o=dict(sharpe=.9,mdd=.12,turnover=.2);bench=dict(sharpe=.6,mdd=.2,turnover=0)
        plateau=dict(plateau=True,max_drop=.1)
        self.assertIn("綠燈",b.gate(i,o,bench,plateau,False,True,False)["status"])
        for reuse,verify,fict in [(True,True,False),(False,False,False),(False,True,True)]:
            g=b.gate(i,o,bench,plateau,reuse,verify,fict);self.assertFalse(g["release"]);self.assertNotIn("綠燈",g["status"])
        self.assertIn("紅燈",b.gate(i,dict(o,sharpe=.5),bench,plateau)["status"])
        self.assertIsNone(b.gate(dict(i,sharpe=0),o,bench,plateau)["decay"])
    def test_flat_benchmark_flow_does_not_create_return(self):
        m=deepcopy(self.m);m["adj"]["MOCK1"]=[100.]*len(m["dates"])
        p=dict(self.p,fee_pct="0",sell_tax_pct="0")
        z=b.run(m,p,self.a,self.z,{},1000,1e8,0,0,True)
        self.assertAlmostEqual(z["metrics"]["total"],0,places=9)
        self.assertAlmostEqual(z["records"][-1]["nav"],z["capital"]+z["contributions"],places=4)
    def test_fees_lower_flat_benchmark_return(self):
        m=deepcopy(self.m);m["adj"]["MOCK1"]=[100.]*len(m["dates"])
        z=b.run(m,self.p,self.a,self.z,{},1000,1e8,.05,0,True)
        self.assertLess(z["metrics"]["total"],0)
        self.assertGreater(z["metrics"]["total"],-1)
        self.assertGreater(z["costs"],0)
    def test_research_pure(self):
        p=deepcopy(self.p);q=b.params(p,1.2,12.5,15)
        self.assertEqual(p,self.p);self.assertNotEqual(q,p);self.assertEqual(q["deep"],"-2.2")
        self.assertEqual(len(b.rolling_sharpe(self.result["variant"]["records"])),self.z-self.a+1)
        self.assertTrue(b.stress_episodes(self.result["variant"],self.result["benchmark"]))
    def test_performance_known_returns(self):
        returns=[.10,-.20,.25]
        rows=[dict(ret=x,nav=100,date=f"2026-12-{i+1:02d}",rotation_gross=0) for i,x in enumerate(returns)]
        z=b.performance(rows)
        self.assertAlmostEqual(z["total"],.1)
        self.assertAlmostEqual(z["mdd"],.2)
        self.assertEqual(z["recovery_sessions"],1)
