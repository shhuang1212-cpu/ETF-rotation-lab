"""NRS 2.0, independent research series. No portfolio/order interfaces."""

from __future__ import annotations

from collections import defaultdict
import hashlib
import re
import unicodedata
import numpy as np
import pandas as pd

VERSION = "2.0.0-research"
OHLC = ["Open", "High", "Low", "Close"]
WARMUP, READY, WINDOW = 15, 60, 120
ENTRY, RELEASE, LIFE = 15, 30, 5
LABEL = {
    "missing": "行情不完整，暫停判讀",
    "none": "沒有合格的盤前新事件",
    "mixed": "多空混雜",
    "weak": "消息強度不足",
    "warm": "同類事件累積中",
    "thin": "僅供觀察，樣本不足",
    "normal": "反應在一般範圍",
    "risk": "利空反應強烈",
    "strong": "利多反應強烈",
    "resilient": "利空反應弱，尚未符合低檔條件",
    "falling": "利空反應弱，價格仍跌",
    "muted": "利多反應弱，尚未符合高檔條件",
    "rising": "利多反應弱，價格仍漲",
    "bottom": "低檔利空不跌",
    "top": "高檔利多不漲",
    "conflict": "雙向反應衝突",
    "invalid": "候選失效",
    "expired": "觀察結束",
}
STAGE = {
    "candidate": "候選",
    "wait": "第 1 日守住",
    "confirmed": "第 2 日價格確認",
    "held": "確認後追蹤",
    "invalid": "已失效",
    "expired": "已到期",
    "watch": "觀察",
}
COLORS = {"bottom": "#419DEC", "top": "#E8A13C", "risk": "#DF6076", "strong": "#34B693"}


def label(code, phase="watch"):
    text = LABEL.get(code, "待核對")
    return text + (" · " + STAGE[phase] if code in ("bottom", "top") and phase in STAGE else "")


def schedule(market, start, asof, closed=()):
    """Use exchange sessions, including US half days and DST. Never infer sessions from present quotes."""
    import exchange_calendars as xc

    cal = xc.get_calendar({"TW": "XTAI", "US": "XNYS"}[market])
    end = asof.tz_convert("UTC").tz_localize(None).normalize()
    if end > cal.last_session:
        raise ValueError("calendar exhausted")
    s = cal.schedule.loc[start:end, ["open", "close"]].copy()
    s = s.drop(pd.to_datetime(list(closed)), errors="ignore")
    return s[s["close"] <= asof]


def clean_bars(frame, idx):
    f = frame.copy()
    f.index = pd.to_datetime(f.index).tz_localize(None).normalize()
    f = f.loc[~f.index.duplicated(keep=False)].reindex(
        index=idx, columns=OHLC + ["Volume", "Stock Splits"]
    )
    f = f.apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    ok = (f[OHLC] > 0).all(axis=1) & (f.High >= f[["Open", "Close"]].max(axis=1))
    ok &= (f.Low <= f[["Open", "Close"]].min(axis=1)) & (f.Volume != 0)
    f.loc[~ok, OHLC] = np.nan
    return f


def price_features(bars, benchmark, sessions):
    idx = sessions.index
    f = clean_bars(bars, idx)
    b = pd.to_numeric(benchmark.copy(), errors="coerce")
    b.index = pd.to_datetime(b.index).tz_localize(None).normalize()
    b = b.loc[~b.index.duplicated(keep=False)].reindex(idx).where(lambda x: x > 0)
    c = f.Close
    ret = c.pct_change(fill_method=None)
    market = b.pct_change(fill_method=None)
    # A very large discontinuity requires independent split/quote verification.
    paired = (ret.abs() < 0.4) & (market.abs() < 0.4)
    f["raw"] = ret.where(ret.abs() < 0.4)
    f["valid"] = paired
    f["pullback"] = (c < c.rolling(20).mean()) | (c.pct_change(20, fill_method=None) < 0)
    f["stall"] = (c.pct_change(5, fill_method=None) <= 0.01) & (c < 0.995 * c.rolling(20).max())
    f["vol_ratio"] = (f.Volume / f.Volume.shift().rolling(20).median().replace(0, np.nan)).where(
        (f["Stock Splits"].fillna(0).rolling(21).max() == 0)
        & ((sessions["close"] - sessions["open"]) >= pd.Timedelta(hours=4))
        & (f.Volume > 0)
    )
    f["location"] = (c - f.Low) / (f.High - f.Low).replace(0, np.nan)

    def z(x):
        return (x - x.rolling(20).mean()) / x.rolling(20).std().replace(0, np.nan)

    # Last observed price in the *last scheduled session* of each completed period.
    weekly = c.resample("W-THU").agg(lambda x: x.iloc[-1] if len(x) else np.nan)
    weekly = weekly[c.resample("W-THU").size().gt(0)]  # no fictitious zero-session holiday weeks
    monthly = c.groupby(c.index.to_period("M")).agg(lambda x: x.iloc[-1])
    monthly.index = monthly.index.to_timestamp(how="end").normalize()
    zw = z(weekly)
    zm = z(monthly).reindex(zw.index, method="ffill")
    # A Thursday label must be no later than the local decision session.
    f["score"] = (0.65 * zw + 0.35 * zm).clip(-3.5, 3.5).reindex(idx, method="ffill")
    f["score_date"] = pd.Series(zw.index, index=zw.index).reindex(idx, method="ffill")
    f["gate"] = paired & f.score.notna() & (c.rolling(21).count() == 21)
    # Fit with exactly 120 prior paired returns. Exclude gaps from residual windows.
    x, y = market.to_numpy(), ret.to_numpy()
    good = np.flatnonzero(paired)
    stats = np.full((len(f), 6), np.nan)
    for j, i in enumerate(good):
        if j < WINDOW or i - good[j - WINDOW] > 150:
            continue
        ix = good[j - WINDOW : j]
        xx, yy = x[ix], y[ix]
        delta = xx - xx.mean()
        if delta @ delta < 1e-12:
            continue
        beta = (delta @ (yy - yy.mean())) / (delta @ delta)
        alpha = yy.mean() - beta * xx.mean()
        eps = yy - alpha - beta * xx
        stats[i, :3] = alpha, beta, ix[-1]
        for k, h in enumerate((1, 3, 5)):
            sums = np.convolve(eps, np.ones(h), mode="valid")
            sums = sums[ix[h - 1 :] - ix[: len(sums)] == h - 1]
            if len(sums) >= 90 and sums.std(ddof=1) > 1e-8:
                stats[i, k + 3] = sums.std(ddof=1)
    f[["alpha", "beta", "sigma1", "sigma3", "sigma5"]] = stats[:, [0, 1, 3, 4, 5]]
    f["beta_asof"] = [idx[int(j)] if np.isfinite(j) else pd.NaT for j in stats[:, 2]]
    f["expected"] = f.alpha + f.beta * market
    f["ar"] = f.raw - f.expected
    f["market"] = market
    return f


def cluster_key(e):
    """Use a versioned fact key if supplied. Historical fallback is normalized title only."""
    title = unicodedata.normalize("NFKC", str(e.title)).casefold()
    title = re.split(r"\s+[-–|]\s+", title)[0]
    norm = re.sub(r"[^\w]+", "", title)
    key = getattr(e, "fact_key", None)
    key = str(key).strip() if pd.notna(key) else ""
    if key.casefold() in {"na", "n/a", "unknown", "null", "none"}:
        key = ""
    return hashlib.sha256((key or norm or str(e.event_id)).encode()).hexdigest()[:20]


def align(events, sessions, asof):
    """A missing or tardy timestamp cannot qualify for the forward series."""
    x = events.copy()
    for col in ("published_utc", "created_at_utc", "first_seen_utc", "classified_utc"):
        x[col] = pd.to_datetime(x.get(col), format="mixed", utc=True, errors="coerce")
    x = x.loc[x.published_utc.notna() & (x.published_utc <= asof) & (x.created_at_utc <= asof)].copy()
    x = x.sort_values(["published_utc", "event_id"]).drop_duplicates("event_id")
    x["session"] = pd.NaT
    x["bucket"] = "pending"
    x["timely"] = False
    x["cluster"] = [cluster_key(e) for e in x.itertuples()]
    x["duplicate"] = False
    for ix, e in zip(x.index, x.itertuples()):
        j = sessions["close"].searchsorted(e.published_utc, side="right")
        if j == len(sessions) or e.published_utc < sessions.index[0].tz_localize("UTC") - pd.Timedelta(
            days=7
        ):
            continue
        opening = sessions["open"].iloc[j]
        x.at[ix, "session"] = sessions.index[j]
        x.at[ix, "bucket"] = "pre" if e.published_utc < opening else "intraday"
        x.at[ix, "timely"] = bool(
            pd.notna(e.first_seen_utc)
            and pd.notna(e.classified_utc)
            and e.published_utc <= e.first_seen_utc <= e.classified_utc <= e.created_at_utc < opening
        )
    return x


def aggregate(events, idx, forward=False):
    """One equally weighted vote per cluster; no simultaneous positive and negative samples."""
    x = events.loc[events.bucket.eq("pre") & (events.timely if forward else True)].copy()
    x = x[x.direction.isin([-2, -1, 1, 2]) & x.importance.between(1, 5)]
    # Keep the first occurrence within a rolling three-day news cycle.
    # Within-day conflicting classifications for one fact are not votes.
    conflicting = np.sign(x.direction).groupby([x.session, x.cluster]).transform("nunique") > 1
    x["duplicate"] = (x.groupby("cluster").published_utc.diff() <= pd.Timedelta("72h")) | conflicting
    events["dup_forward" if forward else "duplicate"] = events.index.isin(x.index[x.duplicate])
    x = x[~x.duplicate]
    out = pd.DataFrame(index=idx)
    for side, name in [(1, "pos"), (-1, "neg")]:
        g = x.loc[x.direction * side > 0].groupby("session")
        out[name] = g.size().reindex(idx, fill_value=0)
        out[name + "_impact"] = g.importance.max().reindex(idx, fill_value=0)
    total = out.pos + out.neg
    out["dominance"] = (out.pos - out.neg) / total.replace(0, np.nan)
    out["side"] = np.select([out.dominance >= 0.4, out.dominance <= -0.4], [1, -1], default=0)
    out["impact"] = np.where(out.side > 0, out.pos_impact, out.neg_impact)
    out["quality"] = np.select(
        [total == 0, out.side == 0, out.impact < 3], ["none", "mixed", "weak"], default="ok"
    )
    out["tier"] = np.where(out.impact >= 4, "major", "standard")
    return out


def rank_reactions(f):
    """Mature on the last session of the horizon. Never backdate a 3/5-day result to t0."""
    for h in (1, 3, 5):
        k = h - 1
        car = f.raw.rolling(h).sum() - h * f.alpha.shift(k) - f.beta.shift(k) * f.market.rolling(h).sum()
        ok = f.quality.shift(k).eq("ok") & (f.valid.rolling(h).sum() == h)
        f[f"car{h}"] = car.where(ok)
        ratio = f.side.shift(k) * f[f"car{h}"] / f[f"sigma{h}"].shift(k)
        f[f"event{h}"] = pd.Series(f.index, index=f.index).shift(k).where(ratio.notna())
        pools = defaultdict(list)
        count, pct = [], []
        for side, tier, v in zip(f.side.shift(k), f.tier.shift(k), ratio):
            pool = pools[(side, tier)]
            count.append(len(pool) if side in (-1, 1) else np.nan)
            p = np.nan
            if np.isfinite(v):
                if len(pool) >= WARMUP:
                    a = np.array(pool)
                    p = 100 * ((a < v).sum() + 0.5 * (a == v).sum()) / len(a)
                pool.append(v)
            pct.append(p)
        f[f"n{h}"], f[f"pct{h}"] = count, pct
    return f


def old_code(p, n, pullback, stall):
    """Single legacy interpretation for research comparator C."""
    if n >= 1:
        return "risk"
    if p <= -1 and n <= -1:
        return "conflict"
    if n <= -1:
        return "bottom" if pullback else "resilient"
    if p <= -1:
        return "top" if stall else "muted"
    return "strong" if p >= 1 else "normal"


def observation(r):
    if not r.gate or not np.isfinite(r.ar) or not np.isfinite(r.sigma1):
        return "missing"
    if r.quality != "ok":
        return r.quality
    if not np.isfinite(r.n1) or r.n1 < WARMUP or not np.isfinite(r.pct1):
        return "warm"
    if r.n1 < READY:
        return "thin"
    if r.pct1 >= 85:
        return "risk" if r.side < 0 else "strong"
    if r.pct1 > ENTRY:
        return "normal"
    if r.side < 0:
        if r.raw < 0:
            return "falling"
        return "bottom" if r.score <= -1 and r.pullback else "resilient"
    if r.raw > 0:
        return "rising"
    return "top" if r.score >= 1 and r.stall else "muted"


def advance(prev, date, row, obs):
    """Advance one trading session. Only price can confirm and only on the second close."""
    if obs in ("missing", "risk", "conflict"):
        return {"code": obs, "phase": "watch"}
    active = prev.get("phase") in ("candidate", "wait", "confirmed", "held")
    if active:
        p = {
            k: prev[k]
            for k in ("code", "phase", "anchor", "boundary", "candidate_at", "age", "confirmed_at")
            if k in prev
        }
        p["age"] += 1
        bottom = p["code"] == "bottom"
        sign = 1 if bottom else -1
        broken = sign * (row.Close - p["boundary"]) < 0
        opposite = obs in ("bottom", "top") and obs != p["code"]
        if broken or opposite:
            p.update(code="invalid", phase="invalid")
        elif p["age"] == 1:
            p["phase"] = "wait"
        elif p["age"] == 2:
            if sign * (row.Close - p["anchor"]) > 0:
                p.update(phase="confirmed", confirmed_at=date)
            else:
                p.update(code="invalid", phase="invalid")
        elif p["age"] > LIFE or (
            row.side == -sign and row.quality == "ok" and row.n1 >= READY and row.pct1 > RELEASE
        ):
            p.update(code="expired", phase="expired")
        else:
            p["phase"] = "held"
        return p
    if obs in ("bottom", "top"):
        return dict(
            code=obs,
            phase="candidate",
            candidate_at=date,
            anchor=row.Close,
            boundary=row.Low if obs == "bottom" else row.High,
            age=0,
        )
    return {"code": obs, "phase": "watch"}


def series(features, events, start, legacy=None, forward=False):
    f = features.loc[start:].copy()
    f = f.join(aggregate(events, f.index, forward))
    f = rank_reactions(f)
    f["observation"] = [observation(r) for r in f.itertuples()]
    if legacy is not None:
        m = legacy.reindex(f.index)
        f["old"] = [
            old_code(p, n, b, s) if q == "PASS" and g else "none"
            for p, n, b, s, q, g in zip(
                m.nrs_pos, m.nrs_neg, f.pullback, f.stall, m.data_quality, f.gate
            )
        ]
        f.loc[
            (f.old.eq("bottom") & m.dominant_side.ne("NEG"))
            | (f.old.eq("top") & m.dominant_side.ne("POS")),
            "old",
        ] = "none"
    p = {}
    states = []
    for row in f.itertuples():
        p = advance(p, row.Index, row, row.observation)
        states.append(p)
    st = pd.DataFrame(states, index=f.index).reindex(
        columns=["code", "phase", "candidate_at", "anchor", "boundary", "age", "confirmed_at"]
    )
    for key in ("candidate_at", "confirmed_at"):
        st[key] = pd.to_datetime(st[key]).astype("datetime64[ns]")
    f = f.join(st)
    f["formal_signal_allowed"] = False
    f.index.name = "session"
    return f


def weekly(frame):
    """Whole last row, not column-wise last non-null. Exclude incomplete Thursday periods."""
    if frame.empty:
        return frame
    g = frame.groupby(pd.Grouper(freq="W-THU"))
    rows = g.tail(1).copy()
    rows.index = rows.index.to_period("W-THU").end_time.normalize()
    rows = rows.loc[: frame.index.max()].copy()
    for name, op in (("Open", "first"), ("High", "max"), ("Low", "min")):
        rows[name] = getattr(g[name], op)().reindex(rows.index)
    rows.loc[g.Close.count().reindex(rows.index) != g.size().reindex(rows.index), OHLC] = np.nan
    return rows
