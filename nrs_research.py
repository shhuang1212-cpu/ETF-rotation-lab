"""Read v1 events, build a clearly separated retrospective series and a first-publication ledger."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import os
import numpy as np
import pandas as pd

from nrs_engine import VERSION, align, schedule, price_features, series, advance

log = logging.getLogger("nrs_research")


def read_events(conn):
    extra = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='nrs_capture'"
    ).fetchone()
    cols = (
        "c.first_seen_utc,c.classified_utc,c.fact_key,c.event_type,c.model"
        if extra
        else ("NULL first_seen_utc,NULL classified_utc,NULL fact_key,NULL event_type,NULL model")
    )
    join = "LEFT JOIN nrs_capture c ON c.event_id=e.event_id" if extra else ""
    return pd.read_sql_query(
        f"""
        SELECT e.event_id,r.ticker,e.title,e.direction,e.importance,e.published_utc,
               e.created_at_utc,{cols}
          FROM events e JOIN event_reactions r USING (event_id) {join}""",
        conn,
    )


def evaluate(f):
    """Descriptive A/B/C/D comparison. Entry at next open. No use by the state machine."""
    rows = []
    for name in "ABCD":
        for sign, kind in [(1, "bottom"), (-1, "top")]:
            last = -100
            for i, r in enumerate(f.itertuples()):
                if not r.gate or not (
                    r.score <= -1 and r.pullback if sign > 0 else r.score >= 1 and r.stall
                ):
                    continue
                j = i + (0 if name == "A" else 2)
                if j >= len(f) or j - last < 20:
                    continue
                boundary = r.Low if sign > 0 else r.High
                if name != "A":
                    check = f.iloc[i + 1 : j + 1]
                    if (
                        not check.gate.all()
                        or ((check.Close - boundary) * sign < 0).any()
                        or sign * (check.Close.iloc[-1] - r.Close) <= 0
                    ):
                        continue
                if name == "C" and r.old != kind:
                    continue
                if name == "D" and (
                    r.phase != "candidate" or r.code != kind or f.iloc[j].phase != "confirmed"
                ):
                    continue
                last = j
                row = dict(
                    group=name,
                    kind=kind,
                    signal=f.index[j],
                    candidate=f.index[i],
                    entry=pd.NaT,
                    breach20=np.nan,
                    mae20=np.nan,
                    drawdown20=np.nan,
                    return60=np.nan,
                )
                if j + 1 < len(f) and pd.notna(f.iloc[j + 1].Open):
                    row["entry"] = f.index[j + 1]
                    entry = f.iloc[j + 1].Open
                    after = f.iloc[j + 1 : j + 61]
                    a = after.iloc[:20]
                    if len(a) == 20 and a.valid.all():
                        row["breach20"] = int(((a.Close - boundary) * sign < 0).any())
                        row["mae20"] = min(0, a.Low.min() / entry - 1)
                        row["drawdown20"] = (a.Close / a.Close.cummax().clip(lower=entry) - 1).min()
                    if len(after) == 60 and after.valid.all():
                        row["return60"] = after.Close.iloc[-1] / entry - 1
                rows.append(row)
    return pd.DataFrame(
        rows,
        columns=[
            "group",
            "kind",
            "signal",
            "candidate",
            "entry",
            "breach20",
            "mae20",
            "drawdown20",
            "return60",
        ],
    )


def frozen_row(f, session, now, prior, can_publish=True):
    """Only record today's last completed session. Never invent snapshots for missed runs."""
    dt = f.index[-1]
    r = f.iloc[-1].copy()
    prev = {}
    if not prior.empty:
        if prior.index.max() >= dt:
            return None
        if len(f) > 1 and prior.index.max() == f.index[-2] and prior.iloc[-1].rule_version == VERSION:
            prev = prior.iloc[-1].dropna().to_dict()
    # A missed or failed run breaks the chain. Confirmation must follow an actual published candidate.
    obs = (
        r.observation
        if can_publish and now - session["close"].iloc[-1] < pd.Timedelta(hours=24)
        else "missing"
    )
    p = advance(prev, dt, r, obs)
    for key in ["code", "phase", "age", "anchor", "boundary", "candidate_at", "confirmed_at"]:
        r[key] = p.get(key, None)
    r["observation"] = obs
    r["available_at"] = now.isoformat()
    r["capture_ok"] = bool(can_publish)
    r["session_close"] = session["close"].iloc[-1].isoformat()
    r["rule_version"] = VERSION
    r["snapshot_id"] = f"{VERSION}/{dt.date()}/{now.isoformat()}"
    return r


def write_csv(path, frame):
    tmp = path.with_suffix(".tmp")
    frame.to_csv(tmp, index=False, float_format="%.10g")
    os.replace(tmp, path)


def build(conn, cfg, bars, root="data", now=None, record=False, can_publish=True):
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now).tz_convert("UTC")
    start = cfg["system"]["backfill_start_date"]
    out = Path(root) / "nrs_v2"
    out.mkdir(parents=True, exist_ok=True)
    events = read_events(conn)
    meta = {
        "version": VERSION,
        "updated_at": now.isoformat(),
        "formal_signal_allowed": False,
        "record": record,
        "capture_ok": bool(can_publish and record),
        "targets": {},
    }
    for symbol, spec in cfg["targets"].items():
        key = symbol.replace(".", "_")
        info = meta["targets"][symbol] = {"ok": False, "benchmark": spec["benchmark"]}
        try:
            target = bars[symbol]
            earliest = (pd.Timestamp(start) - pd.Timedelta(days=762)).strftime("%Y-%m-%d")
            sessions = schedule(spec["market"], earliest, now, spec.get("closed_sessions", []))
            suspended = pd.to_datetime(spec.get("suspended_sessions", []))
            sessions = sessions.drop(suspended, errors="ignore")
            feat = price_features(target, bars[spec["benchmark"]]["Close"], sessions)
            for dt in suspended:
                j = feat.index.searchsorted(dt)
                if j < len(feat):
                    # Suppress the reopening gap and split-distorted volume comparator.
                    feat.loc[feat.index[j], ["valid", "gate"]] = False
                    feat.loc[feat.index[j : j + 21], "vol_ratio"] = np.nan
            ev = align(events[events.ticker == symbol], sessions, now)
            legacy = pd.read_sql_query(
                """SELECT as_of_date,nrs_pos,nrs_neg,data_quality,dominant_side
                      FROM daily_metrics WHERE ticker=?""",
                conn,
                params=(symbol,),
                index_col="as_of_date",
                parse_dates=["as_of_date"],
            )
            legacy.loc[~legacy.dominant_side.isin(["POS", "NEG"]), "data_quality"] = "SKIP"
            replay = series(feat, ev, start, legacy)
            strict = series(feat, ev, start, forward=True)
            study = evaluate(replay)
            # No title, credentials, user portfolio or URLs in generated files.
            cols = [
                "event_id",
                "session",
                "cluster",
                "bucket",
                "timely",
                "duplicate",
                "dup_forward",
                "first_seen_utc",
                "classified_utc",
                "created_at_utc",
                "event_type",
                "model",
            ]
            write_csv(out / f"{key}_events.csv", ev[cols])
            write_csv(out / f"{key}_study.csv", study)
            write_csv(out / f"{key}_replay.csv", replay.reset_index())
            ledger = out / f"{key}_forward.csv"
            prior = (
                pd.read_csv(ledger, index_col="session", parse_dates=["session"])
                if ledger.exists()
                else pd.DataFrame()
            )
            if record:
                row = frozen_row(strict, sessions, now, prior, can_publish)
                if row is not None:
                    row["snapshot_id"] = symbol + "/" + row.snapshot_id
                    # Append only. Replaying corrected vendor data may not rewrite a previous release.
                    pd.DataFrame([row]).rename_axis("session").reset_index().to_csv(
                        ledger, index=False, header=not ledger.exists(), mode="a", float_format="%.10g"
                    )
            info.update(
                ok=True,
                last_session=str(replay.index[-1].date()),
                last_price=str(replay.Close.last_valid_index().date())
                if replay.Close.notna().any()
                else None,
                pre=int((ev.bucket == "pre").sum()),
                intraday=int((ev.bucket == "intraday").sum()),
                timely=int(ev.timely.sum()),
                pending=int((ev.bucket == "pending").sum()),
            )
        except Exception as exc:
            log.exception("NRS 2.0 skipped %s", symbol)
            info["error"] = type(exc).__name__
    tmp = out / "status.tmp"
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out / "status.json")
    return meta


def run_shadow(conn, cfg, bars, record=False, can_publish=True):
    try:
        status = build(conn, cfg, bars, record=record, can_publish=can_publish)
        if not all(t["ok"] for t in status["targets"].values()):
            log.warning("::warning::Some NRS research targets are unavailable.")
    except Exception:
        log.exception("::warning::NRS 2.0 unavailable. Original v1 export retained.")
