"""Offline regression tests. Run python -m unittest discover -s tests -v from the repo root."""

from types import SimpleNamespace as Row
from pathlib import Path
from tempfile import TemporaryDirectory
from itertools import product
import unittest

import numpy as np
import pandas as pd

import nrs_engine as n
import nrs_research as research
import nrs_daily_job as job


def example(**overrides):
    attrs = dict(
        side=-1,
        score=-1.4,
        gate=True,
        pullback=True,
        stall=True,
        quality="ok",
        sigma1=0.02,
        ar=0.01,
        pct1=15,
        n1=60,
        raw=0,
        Close=100,
        Low=98,
        High=102,
    )
    attrs.update(overrides)
    return Row(**attrs)


def prices():
    idx = pd.bdate_range("2023-01-02", periods=650)
    sessions = pd.DataFrame(
        {
            "open": idx.tz_localize("UTC") + pd.Timedelta(hours=14),
            "close": idx.tz_localize("UTC") + pd.Timedelta(hours=21),
        },
        index=idx,
    )
    rng = np.random.default_rng(123)
    m = rng.normal(0.0004, 0.01, len(idx))
    c = 80 * np.cumprod(1 + m * 1.3 + rng.normal(0, 0.008, len(idx)))
    bars = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 300}, index=idx)
    b = pd.Series(100 * np.cumprod(1 + m), index=idx)
    return sessions, bars, b


class Rules(unittest.TestCase):
    def test_price_side_and_rank(self):
        for change, expected in [
            ({}, "bottom"),
            ({"raw": -0.001}, "falling"),
            ({"score": 0.5}, "resilient"),
            ({"side": 1, "score": 1.5}, "top"),
            ({"side": 1, "score": 1.5, "raw": 0.001}, "rising"),
            ({"pct1": 85}, "risk"),
            ({"quality": "mixed"}, "mixed"),
            ({"quality": "weak"}, "weak"),
            ({"gate": False}, "missing"),
            ({"n1": 59}, "thin"),
            ({"n1": 14}, "warm"),
            ({"pct1": 15.001}, "normal"),
            ({"pullback": False}, "resilient"),
        ]:
            with self.subTest(change=change):
                self.assertEqual(n.observation(example(**change)), expected)

    def test_confirm_both_sides_then_expire(self):
        for side, delta in [("bottom", 1), ("top", -1)]:
            p = n.advance({}, 0, example(), side)
            self.assertEqual(p["phase"], "candidate")
            for i, phase in enumerate(("wait", "confirmed", "held", "held", "held", "expired"), 1):
                p = n.advance(p, i, example(Close=100 + delta), "none")
                self.assertEqual(p["phase"], phase)
                self.assertEqual(p.get("confirmed_at"), 2 if i >= 2 else None)
                self.assertEqual(p["candidate_at"], 0)

    def test_invalid_missing_reverse_and_panic(self):
        p = n.advance({}, 0, example(), "bottom")
        for price, obs, code in [
            (97, "none", "invalid"),
            (100, "top", "invalid"),
            (100, "risk", "risk"),
            (100, "missing", "missing"),
        ]:
            self.assertEqual(n.advance(p, 1, example(Close=price), obs)["code"], code)
        q = n.advance(p, 1, example(), "none")
        self.assertEqual(n.advance(q, 2, example(), "none")["phase"], "invalid")
        q = n.advance(q, 2, example(Close=101), "none")
        self.assertEqual(n.advance(q, 3, example(pct1=30), "normal")["phase"], "held")
        self.assertEqual(n.advance(q, 3, example(pct1=31), "normal")["phase"], "expired")

    def test_legacy_36_cases(self):
        for p, m, pb, stall in product([-1.2, 0, 1.2], [-1.2, 0, 1.2], [True, False], [True, False]):
            code = n.old_code(p, m, pb, stall)
            self.assertIn(code, n.LABEL)
            if m > 1:
                self.assertEqual(code, "risk")
            if p <= -1 and m <= -1:
                self.assertEqual(code, "conflict")
            if not pb:
                self.assertNotEqual(code, "bottom")
            if not stall:
                self.assertNotEqual(code, "top")

    def test_weekly_atomic(self):
        rows = pd.DataFrame(
            {
                "code": ["bottom", "none", "top"],
                "pct1": [10, np.nan, 4],
                **{k: [101, 102, 103] for k in n.OHLC},
            },
            index=pd.date_range("2026-12-09", periods=3),
        )
        w = n.weekly(rows)
        self.assertEqual(w.index.tolist(), [pd.Timestamp("2026-12-10")])
        self.assertTrue(pd.isna(w.iloc[0].pct1))
        self.assertEqual(w.iloc[0].code, "none")

    def test_exchange_dst_half_day_and_unclosed(self):
        us = n.schedule("US", "2026-03-01", pd.Timestamp("2026-11-30T17:00Z"))
        self.assertEqual(us.loc["2026-03-06", "open"].hour, 14)
        self.assertEqual(us.loc["2026-03-09", "open"].hour, 13)
        self.assertEqual(us.loc["2026-11-27", "close"].hour, 18)
        self.assertNotIn(pd.Timestamp("2026-11-30"), us.index)
        tw = n.schedule("TW", "2026-10-22", pd.Timestamp("2026-10-27T04:00Z"), ["2026-10-23"])
        self.assertNotIn(pd.Timestamp("2026-10-23"), tw.index)

    def test_timing_dedup_late_and_intraday(self):
        s = prices()[0][:4]
        times = pd.to_datetime(
            [
                "2023-01-02 09:00",
                "2023-01-02 10:00",
                "2023-01-02 11:00",
                "2023-01-02 14:00",
                "2023-01-02 21:00",
            ],
            utc=True,
        )
        e = pd.DataFrame(
            dict(
                event_id=list("abcde"),
                direction=[1, 1, -1, -1, 1],
                importance=4,
                title=["Nvidia GPU - wire", "Nvidia GPU - news", "Late", "Intraday", "Post"],
                published_utc=times,
                first_seen_utc=times,
                classified_utc=times,
                created_at_utc=times,
            )
        )
        e.loc[2, "created_at_utc"] = s.iloc[1].close
        x = n.align(e, s, s.iloc[-1].close)
        self.assertEqual(x.bucket.tolist(), ["pre", "pre", "pre", "intraday", "pre"])
        self.assertEqual(x.iloc[-1].session, s.index[1])
        self.assertEqual(x.timely.tolist(), [True, True, False, False, True])
        old = n.aggregate(x, s.index)
        self.assertEqual(old.iloc[0].pos, 1)
        self.assertEqual(old.iloc[0].quality, "mixed")
        fresh = n.aggregate(x, s.index, True)
        self.assertEqual(fresh.iloc[0].side, 1)
        self.assertEqual(fresh.iloc[-1].quality, "none")

    def test_zero_variance_missing_price(self):
        s, x, b = prices()
        x.iloc[-1, x.columns.get_loc("Close")] = np.nan
        f = n.price_features(x, b * 0 + 100, s)
        self.assertTrue(f.beta.isna().all())
        self.assertFalse(f.iloc[-1].gate)
        self.assertTrue(pd.isna(f.iloc[-1].raw))

    def test_prior_only_and_maturity(self):
        s, x, b = prices()
        f = n.price_features(x, b, s)
        f["tier"] = "standard"
        f["quality"] = "ok"
        f["side"] = 1
        t = n.rank_reactions(f)
        for h in (1, 3, 5):
            j = 146 + h - 1
            self.assertEqual(t.iloc[j][f"event{h}"], t.index[146])
            self.assertEqual(t.iloc[j][f"n{h}"], 25)
            self.assertTrue(pd.isna(t.iloc[121 + h - 2][f"car{h}"]))
            expect = (
                t.raw.iloc[146 : j + 1]
                - t.alpha.iloc[146]
                - t.beta.iloc[146] * t.market.iloc[146 : j + 1]
            ).sum()
            self.assertAlmostEqual(t.iloc[j][f"car{h}"], expect)
        self.assertTrue((t.beta_asof.dropna() < t.beta_asof.dropna().index).all())

    def test_no_retroactive_changes(self):
        s, x, b = prices()
        t = s.open - pd.Timedelta(minutes=3)
        events = pd.DataFrame(
            dict(
                event_id=range(len(t)),
                title=[f"fact{i}" for i in range(len(t))],
                direction=np.where(np.arange(len(t)) % 2, 1, -1),
                importance=4,
                published_utc=t,
                created_at_utc=t,
                first_seen_utc=t,
                classified_utc=t,
            )
        )

        def replay(schedule):
            aligned = n.align(events, schedule, schedule.close.iloc[-1])
            return n.series(n.price_features(x, b, schedule), aligned, s.index[100], forward=True)

        early = replay(s[:-57])
        full = replay(s)
        pd.testing.assert_frame_equal(early, full.loc[: early.index[-1]], check_dtype=False)
        self.assertFalse(full.formal_signal_allowed.any())

    def test_first_record_and_replay(self):
        s, x, b = prices()
        f = n.price_features(x, b, s).tail(3)
        f["observation"] = ["none", "none", "bottom"]
        for field in ("n1", "pct1", "side", "quality"):
            f[field] = getattr(example(), field)
        snap = research.frozen_row(f, s, s.close.iloc[-1], pd.DataFrame())
        self.assertEqual(snap.phase, "candidate")
        self.assertIsNone(research.frozen_row(f, s, s.close.iloc[-1], pd.DataFrame([snap])))
        frozen = research.frozen_row(f, s, s.close.iloc[-1], pd.DataFrame(), False)
        self.assertEqual(frozen.code, "missing")

    def test_upgrade_and_repeat(self):
        with TemporaryDirectory() as tmp:
            db = job.init_db(str(Path(tmp) / "nrs.db"))
            e = dict(
                event_id="1",
                published_utc="2026-01-01T12:00Z",
                source="feed",
                title="event",
                url="",
                layer="L1",
                companies="company",
                direction=1,
                importance=3,
                credibility=1,
                novelty=1,
                scope=1,
                weight=3,
                rationale="",
                affected_tickers=["QQQ"],
                first_seen_utc="2026-01-01T12:01Z",
                classified_utc="2026-01-01T12:02Z",
                fact_key="sample",
            )
            job.persist_new_events(db, [e], {})
            job.persist_new_events(db, [dict(e, first_seen_utc="2026-01-01T14:00Z")], {})
            frame = research.read_events(db)
            self.assertEqual(len(frame), 1)
            self.assertEqual(frame.iloc[0].first_seen_utc, e["first_seen_utc"])
            db.close()


if __name__ == "__main__":
    unittest.main()
