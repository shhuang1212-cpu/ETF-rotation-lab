import unittest
import numpy as np
import pandas as pd
from nrs_stock_research import (
    DATA, STUDY, ASSETS, FIVE_YEARS_START, MARKET_CODES, GRID, WIDE_GRID, Params, FIXED_ALLOCATIONS, inputs, load_news,
    simulate, stats, weights, research_figure, normalize_snapshot, FROZEN_DATES,
)
from nrs_market import visualize, baseline, MARKETS, ROOT
from nrs_charts import root_axis, chart_html
from nrs_news_archive import classify


class StockResearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.indicators, cls.opens, cls.closes, cls.signals=inputs()

    def test_all_completed_price_volume_periods(self):
        for code in MARKET_CODES:
            for table in self.indicators[code]:
                d=table.loc[FIVE_YEARS_START:]
                self.assertTrue(d[["price_s","volume_s","delta"]].notna().all().all(),code)

    def test_weights_and_rotation_rules(self):
        for mode in ("fixed","price","volume","full"):
            w=weights(self.signals,mode,GRID[-1])
            np.testing.assert_allclose(w.sum(axis=1),1)
            self.assertTrue(w.ge(0).all().all())
            frame=simulate(self.opens,self.closes,w)
            self.assertEqual(frame.principal.iloc[-1],4_600_000)
            dates=frame.index[frame.rotation.gt(0)]
            self.assertTrue((dates.to_series().diff().dropna()>=pd.Timedelta(days=28)).all())
            self.assertFalse(frame.loc[frame.index.intersection(FROZEN_DATES),"rotation"].any())
            self.assertTrue(np.isfinite(frame.unit).all())

    def test_split_adjustment_and_stale_marks(self):
        raw=pd.read_csv(DATA/"00662.TW.csv",index_col="Date",parse_dates=True)
        fixed=normalize_snapshot("00662",raw)
        self.assertAlmostEqual(fixed.loc["2026-11-06","Close"],raw.loc["2026-11-06","Close"]/5)
        self.assertAlmostEqual(fixed.loc["2026-11-09","Close"],22.88,places=2)
        self.assertAlmostEqual(fixed.loc["2026-11-10","Close"],23.56,places=2)
        self.assertAlmostEqual(fixed.Close.pct_change().loc["2026-11-09"],.0093,places=3)
        pd.testing.assert_frame_equal(fixed,normalize_snapshot("00662",fixed))
        for ticker,period in [("0050",("2025-06-11","2025-06-17")),("00685L",("2026-07-01","2026-07-06")),("00662",("2026-11-11","2026-11-16"))]:
            marks=self.closes.loc[period[0]:period[1],ticker]
            self.assertEqual(marks.nunique(),1)
            self.assertTrue(marks.index.isin(FROZEN_DATES).all())

    def test_expanded_leverage_allocations(self):
        self.assertEqual(len(GRID), 48)
        self.assertEqual(len(WIDE_GRID), 144)
        self.assertEqual(len(set(WIDE_GRID)), 144)
        for mode,(original,lever,bond) in FIXED_ALLOCATIONS.items():
            w=weights(self.signals,mode,GRID[0])
            self.assertTrue(w.ge(0).all().all())
            np.testing.assert_allclose(w.sum(axis=1),1)
            np.testing.assert_allclose(w[["0050","00662","00830"]],original/3)
            np.testing.assert_allclose(w[["00685L","00670L"]],lever/2)
            np.testing.assert_allclose(w["00865B"],bond)
        scenario=self.signals.copy()
        for code in MARKET_CODES:
            scenario.loc[:,f"{code}_price_s"]=-2
            scenario.loc[:,f"{code}_ret"]=.03
            scenario.loc[:,f"{code}_volume_s"]=-.5
            scenario.loc[:,f"{code}_delta_ratio"]=-.2
            scenario.loc[:,f"{code}_speed"]=-.2
            scenario.loc[:,f"{code}_news"]=-10
        for mode in ("price_wide","volume_wide","full_wide"):
            w=weights(scenario,mode,Params(.7,-1,1,.25,1))
            np.testing.assert_allclose(w.sum(axis=1),1)
            np.testing.assert_allclose(w[["00685L","00670L"]],1/3)
            np.testing.assert_allclose(w["00830"],1/3)
            self.assertTrue(w.ge(0).all().all())

    def test_saved_expanded_comparison(self):
        import json
        d=json.loads((STUDY/"results.json").read_text())
        self.assertEqual(len(d),13)
        self.assertEqual(len(pd.read_csv(STUDY/"training_trials.csv")),439)
        self.assertEqual(len(pd.read_csv(STUDY/"leverage_sensitivity.csv")),18)
        for mode,r in d.items():
            curve=pd.read_csv(STUDY/f"curve_{mode}.csv",index_col="Date",parse_dates=True)
            self.assertAlmostEqual(r["full"]["nav"],curve.nav.iloc[-1],places=2)
            self.assertAlmostEqual(r["full"]["lever_peak"],(curve["00685L"]+curve["00670L"]).max(),places=8)
            self.assertEqual(r["full"]["principal"],4600000)

    def test_flat_returns_cost_and_deposit(self):
        dates=pd.DatetimeIndex(["2024-01-31","2024-02-01","2024-02-02"])
        prices=pd.DataFrame(100.,index=dates,columns=ASSETS)
        target=pd.DataFrame([[1,0,0,0,0,0]],index=dates[:1],columns=ASSETS)
        frame=simulate(prices,prices,target,initial=1000,monthly=500)
        self.assertAlmostEqual(frame.nav.iloc[0],1000/1.0015,places=3)
        self.assertAlmostEqual(frame.nav.iloc[-1],1500/1.0015,places=3)
        self.assertAlmostEqual(frame.principal.iloc[-1],1500)
        self.assertTrue(frame.unit.le(1).all())

    def test_classify_factual_and_price_only(self):
        self.assertEqual(classify("台積電營收年增20%", "TWII")[0],1)
        self.assertEqual(classify("台積電需求疲弱", "TWII")[0],-1)
        self.assertEqual(classify("台積電股價上漲5%", "TWII")[0],0)
        self.assertEqual(classify("Nvidia revenue rises", "SOX")[0],1)
        self.assertEqual(classify("Nvidia demand slows", "SOX")[0],-1)
        self.assertEqual(classify("Nvidia stock jumps 5%", "SOX")[0],0)

    def test_shared_axis_html(self):
        curves={m:simulate(self.opens,self.closes,weights(self.signals,m,GRID[0]))
                for m in ("fixed","price","volume","full")}
        f=research_figure(curves,"full")
        self.assertEqual(root_axis(f),"x3")
        self.assertEqual({t.xaxis for t in f.data},{"x3"})
        h=chart_html(f)
        self.assertIn("linked-crosshair",h)
        self.assertIn("plotly_click",h)
