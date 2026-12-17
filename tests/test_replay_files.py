"""Checks for an exported NRS research bundle. No network and no access to clients' positions."""
from pathlib import Path
import json
import unittest

import pandas as pd

from nrs_engine import VERSION, READY, ENTRY, weekly

ROOT = Path(__file__).resolve().parents[1] / "data" / "nrs_v2"


@unittest.skipUnless((ROOT / "status.json").exists(), "Generate research data first")
class TestResearchFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.status = json.loads((ROOT / "status.json").read_text(encoding="utf-8"))
        cls.frames = {}
        for tk in cls.status["targets"]:
            key = tk.replace(".", "_")
            cls.frames[key] = pd.read_csv(ROOT / f"{key}_replay.csv", index_col="session",
                                          parse_dates=["session"])

    def test_consistent_research_only(self):
        self.assertEqual(self.status["version"], VERSION)
        self.assertIs(self.status["formal_signal_allowed"], False)
        for key, df in self.frames.items():
            with self.subTest(ticker=key):
                self.assertFalse(df.formal_signal_allowed.any())
                self.assertTrue(df.index.is_unique and df.index.is_monotonic_increasing)
                self.assertTrue((pd.to_datetime(df.score_date.dropna()) <= df.score_date.dropna().index).all())
                self.assertTrue((pd.to_datetime(df.beta_asof.dropna()) < df.beta_asof.dropna().index).all())
                w = weekly(df)
                self.assertTrue((w.index.dayofweek == 3).all())
                self.assertTrue(w.index.max() <= df.index.max())
                # A Thursday record must be identical on both views, including a missing percentile.
                matched = w.index.intersection(df.index)
                cols = ["code", "phase", "observation", "score", "pct1", "n1"]
                pd.testing.assert_frame_equal(w.loc[matched,cols], df.loc[matched,cols], check_freq=False)

    def test_horizons_and_side(self):
        for key, df in self.frames.items():
            for h in (1, 3, 5):
                with self.subTest(ticker=key, horizon=h):
                    maturity = df[f"event{h}"].dropna()
                    pos = df.index.get_indexer(maturity.index)
                    origin = df.index.get_indexer(pd.to_datetime(maturity))
                    self.assertTrue((origin >= 0).all() and (pos-origin == h-1).all())
                    self.assertTrue((df.iloc[origin].quality == "ok").all())
                    self.assertTrue(df[f"pct{h}"].dropna().between(0,100).all())
                    self.assertFalse((df[f"pct{h}"].notna() & (df[f"n{h}"] < 15)).any())

    def test_confirmations_and_closing_boundaries(self):
        for key, df in self.frames.items():
            seeds = df[df.phase.eq("candidate")]
            self.assertTrue((seeds.n1 >= READY).all() and (seeds.pct1 <= ENTRY).all())
            self.assertTrue((seeds.raw * seeds.side <= 0).all())
            for dt, r in df[df.phase.eq("confirmed")].iterrows():
                with self.subTest(ticker=key, session=dt):
                    j = df.index.get_loc(dt)
                    candidate = df.iloc[j-2]
                    self.assertEqual(candidate.phase, "candidate")
                    self.assertEqual(df.iloc[j-1].phase, "wait")
                    self.assertEqual(pd.Timestamp(r.confirmed_at),dt)
                    self.assertEqual(pd.Timestamp(r.candidate_at),df.index[j-2])
                    self.assertTrue(pd.isna(candidate.confirmed_at))
                    sign = 1 if r.code == "bottom" else -1
                    self.assertTrue(((df.Close.iloc[j-1:j+1]-candidate.boundary)*sign>=0).all())
                    self.assertGreater((r.Close-candidate.Close)*sign,0)

    def test_study_separation_and_next_open(self):
        for key, df in self.frames.items():
            study = pd.read_csv(ROOT / f"{key}_study.csv")
            for (group,kind), block in study.groupby(["group","kind"]):
                positions=df.index.get_indexer(pd.to_datetime(block.signal))
                self.assertTrue((positions>=0).all())
                self.assertTrue((pd.Series(positions).diff().dropna()>=20).all())
                if group=="D":
                    self.assertTrue(df.iloc[positions].phase.eq("confirmed").all())
                for j,row in zip(positions,block.itertuples()):
                    if pd.notna(row.entry):
                        self.assertEqual(pd.Timestamp(row.entry),df.index[j+1])
                    if j+60>=len(df):
                        self.assertTrue(pd.isna(row.return60))
                    if j+20>=len(df):
                        self.assertTrue(pd.isna(row.breach20))
