"""As-of research observations of adverse news near a closing low. No portfolio inputs."""

import numpy as np
import pandas as pd

RECENT, BASE = 5, 60
MIN_RECENT, MIN_BASE = 5, 20
SUPPORT_LOOKBACK = 20
MIN_HOLD, FIRST_TEST_END = 2, 5
NEAR_FLOOR = 0.05
DEEP_DRAWDOWN = 0.10
BOUNCE_WINDOW, FOLLOW = 5, 20


def news_windows(history):
    """The same deduplicated up/down counts and nonoverlapping windows as the heat strip."""
    counts = history[["pos", "neg"]].apply(pd.to_numeric, errors="coerce")
    valid = (np.isfinite(counts) & counts.ge(0)).all(axis=1)
    if "available_at" in history and not {"capture_ok", "session_close"}.issubset(history):
        valid[:] = False
    if "capture_ok" in history:
        valid &= history.capture_ok.eq(True)
    if "available_at" in history and "session_close" in history:
        available = pd.to_datetime(history.available_at, format="mixed", utc=True, errors="coerce")
        close = pd.to_datetime(history.session_close, format="mixed", utc=True, errors="coerce")
        age = available - close
        valid &= age.ge(pd.Timedelta(0)) & age.lt(pd.Timedelta(days=1))
    counts = counts.where(valid, np.nan, axis=0)
    recent = counts.rolling(RECENT).sum()
    base = counts.shift(RECENT).rolling(BASE).sum()
    total = recent.pos + recent.neg
    base_total = base.pos + base.neg
    share_delta = 100 * (
        recent.pos / total.where(total.gt(0)) - base.pos / base_total.where(base_total.gt(0))
    )
    result = pd.DataFrame(
        {
            "pos5": recent.pos,
            "neg5": recent.neg,
            "base_pos5": base.pos * RECENT / BASE,
            "base_neg5": base.neg * RECENT / BASE,
            "neg_days": counts.neg.gt(0).where(valid).astype(float).rolling(RECENT).sum(),
            "share_delta": share_delta.round(8),
            "news_ready": total.ge(MIN_RECENT) & base_total.ge(MIN_BASE),
            "day_recorded": valid,
        },
        index=history.index,
    )
    result["pressure"] = (
        result.news_ready
        & result.pos5.lt(result.base_pos5)
        & result.neg5.gt(result.base_neg5)
        & result.neg_days.ge(2)
        & result.share_delta.le(-5)
    )
    return result


def bottom_inputs(history):
    """All rolling inputs stop at this session. Index contains each scheduled session."""
    frame = news_windows(history)
    prices = history[["Low", "Close", "High"]].apply(pd.to_numeric, errors="coerce")
    frame["price_ok"] = (
        (np.isfinite(prices) & prices.gt(0)).all(axis=1)
        & prices.Low.le(prices.Close)
        & prices.Close.le(prices.High)
        & history.valid.eq(True)
    )
    c = frame["close"] = prices.Close.where(frame.price_ok)
    frame["high"] = prices.High.where(frame.price_ok)
    previous_low = c.shift(1).rolling(SUPPORT_LOOKBACK).min()
    new_low = c.lt(previous_low)
    drawdown = c / c.rolling(BASE).max() - 1
    correction = history.score.le(-1) & c.lt(c.shift(SUPPORT_LOOKBACK))
    anchors = new_low & (drawdown.round(8).le(-DEEP_DRAWDOWN) | correction)
    # Replacing or breaking a low or missing a session clears the previous reference.
    reset = (new_low | ~frame.price_ok).cumsum()
    seq = pd.Series(np.arange(len(frame)), index=frame.index)
    anchor_index = seq.where(anchors).groupby(reset).ffill(limit=FOLLOW)
    frame["floor_age"] = seq - anchor_index
    frame["floor"] = c.where(anchors).groupby(reset).ffill(limit=FOLLOW)
    frame["floor_date"] = frame.index.to_series().where(anchors).groupby(reset).ffill(limit=FOLLOW)
    bad_day = history.neg.gt(0) & frame.day_recorded & ~new_low
    frame["bad_since_floor"] = bad_day.groupby(reset).cumsum().where(anchor_index.notna())
    in_zone = c.ge(frame.floor) & c.le(frame.floor * (1 + NEAR_FLOOR))
    outside = c.gt(frame.floor * (1 + NEAR_FLOOR))
    first_hold = frame.floor_age.between(MIN_HOLD, FIRST_TEST_END) & in_zone
    retest = (
        frame.floor_age.between(FIRST_TEST_END + 1, FOLLOW) & outside.groupby(reset).cummax() & in_zone
    )
    # On a later retest, news before the return to the support zone cannot qualify the test.
    visit = (new_low | ~frame.price_ok | outside).cumsum()
    bad_on_visit = (in_zone & bad_day).groupby(visit).cumsum()
    frame["bad_during_test"] = frame.bad_since_floor.where(~retest, bad_on_visit)
    frame["pattern"] = np.select([first_hold, retest], ["初次守底", "回測前低"], default="")
    frame["price_hold"] = first_hold | retest
    return frame


def track(frame, with_news=True):
    """One watch per floor. Freeze both the support and the rebound threshold at inception."""
    eligible = frame.price_hold & frame.news_ready
    if with_news:
        eligible &= frame.pressure & frame.bad_during_test.ge(1)
    start = None
    previous_floor = None
    rebounded = False
    floor_date, floor, hurdle = pd.NaT, np.nan, np.nan
    records = []
    for i, row in enumerate(frame.itertuples()):
        stage = "idle"
        if start is not None:
            elapsed = i - start
            if not row.price_ok or not row.day_recorded:
                stage = "gap"
            elif row.close < floor:
                stage = "broken"
            elif not rebounded and MIN_HOLD <= elapsed <= BOUNCE_WINDOW and row.close > hurdle:
                stage = "rebound"
                rebounded = True
            elif not rebounded and elapsed >= BOUNCE_WINDOW:
                stage = "timeout"
            elif elapsed >= FOLLOW:
                stage = "finished"
            else:
                stage = "holding" if rebounded else "waiting"
        elif eligible.iat[i] and row.floor_date != previous_floor:
            stage = "watch"
            start = i
            previous_floor = floor_date = row.floor_date
            floor, hurdle = row.floor, row.high
            rebounded = False
        elif row.price_hold and row.floor_date == previous_floor:
            stage = "seen"
        if start is None:
            records.append((stage, pd.NaT, pd.NaT, np.nan, np.nan))
        else:
            records.append((stage, frame.index[start], floor_date, floor, hurdle))
        if stage in ("broken", "gap", "timeout", "finished"):
            start = None
    return pd.DataFrame(
        records, index=frame.index, columns=["stage", "watch_date", "ref_date", "support", "hurdle"]
    )


def audit(frame, states):
    """Count 20-session outcomes separately from the as-of state machine, one window at a time."""
    rows = []
    last = -FOLLOW
    for i in np.flatnonzero(states.stage.eq("watch").to_numpy()):
        start = frame.index[i]
        state = states.iloc[i]
        future = frame.iloc[i + 1 : i + 1 + FOLLOW]
        mature = len(future) == FOLLOW and future.price_ok.all()
        retained = i - last >= FOLLOW
        if retained:
            last = i
        later = states.loc[states.watch_date.eq(start)]
        rebound = later.index[later.stage.eq("rebound")]
        # Keep the observed first breach even after a 5-day watch expires. No outcome feeds back.
        lower = future.index[future.close.lt(state.support)]
        rows.append(
            {
                "watch": start,
                "pattern": frame.at[start, "pattern"],
                "floor_date": state.ref_date,
                "support": state.support,
                "close": frame.close.iat[i],
                "hurdle": state.hurdle,
                "rebound": rebound[0] if len(rebound) else pd.NaT,
                "below": lower[0] if len(lower) else pd.NaT,
                "retained": retained,
                "mature": mature,
                "breach20": int(len(lower) > 0) if mature else np.nan,
                "worst20": min(0.0, future.close.min() / frame.close.iat[i] - 1) if mature else np.nan,
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "watch",
            "pattern",
            "floor_date",
            "support",
            "close",
            "hurdle",
            "rebound",
            "below",
            "retained",
            "mature",
            "breach20",
            "worst20",
        ],
    )
