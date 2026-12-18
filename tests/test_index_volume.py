import unittest
import pandas as pd
import numpy as np
from nrs_market import ROOT, MARKETS, baseline, visualize, ret_color

class IndexVolumeTest(unittest.TestCase):
    def test_three_markets_week_and_month(self):
        for name, (ticker, _, proxy, _) in MARKETS.items():
            bars = pd.read_csv(ROOT / "data/index_volume" / (ticker[1:] + ".csv"), index_col="Date", parse_dates=True)
            events = pd.read_csv(ROOT / "data/nrs_v2" / (proxy.replace(".", "_") + "_replay.csv"), index_col="session", parse_dates=True)
            weekly, monthly, daily = baseline(bars, name, events, pd.Timestamp("2026-12-18 10:00Z"))
            for freq, table, end in [("W-THU", weekly, "2026-12-17"), ("M", monthly, "2026-11-30")]:
                with self.subTest(name=name, freq=freq):
                    self.assertEqual(table.index[-1], pd.Timestamp(end))
                    self.assertTrue(table.iloc[-1][["price_s","volume_s"]].notna().all())
                    history = weekly.loc[weekly.index < table.index[-1], "volume_s"].dropna()
                    self.assertEqual(pd.notna(table.iloc[-1]["rank"]), len(history) >= 156)
                    chart = visualize(table.tail(26), daily, freq)
                    bars = [trace for trace in chart.data if trace.type == "bar"]
                    self.assertEqual(len(bars), 1)
                    np.testing.assert_allclose(bars[0].y, table.volume.diff().tail(26) / 1e8)
                    returns = table.Close.pct_change(fill_method=None).tail(26)
                    self.assertEqual(list(bars[0].marker.color), [ret_color(r) for r in returns])
                    self.assertNotEqual(ret_color(.01), ret_color(-.01))
