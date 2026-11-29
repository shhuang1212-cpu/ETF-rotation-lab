import textwrap
import warnings
warnings.filterwarnings("ignore")

import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

st.set_page_config(page_title="ETF 持股輪動 LAB · Z7=70% · 收割max(2.0,P92)", page_icon="📊", layout="wide")

def render_html(html_str: str):
    st.markdown(textwrap.dedent(html_str).strip(), unsafe_allow_html=True)

render_html("""
<style>
    .block-container { padding-top: 1.2rem; padding-bottom: 3rem; max-width: 1120px; }
    .lab-header {
        display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
        margin-bottom: 0.5rem;
    }
    .lab-title { font-size: 1.55rem; font-weight: 800; letter-spacing: -0.5px; color: #F8FAFC; }
    .lab-sub { font-size: 0.95rem; color: #CBD5E1; border-left: 2px solid #64748B; padding-left: 10px; }
    .lab-badge {
        font-size: 0.78rem; font-weight: 700; padding: 2px 8px;
        border-radius: 6px; border: 1px solid #38BDF8; color: #BAE6FD; background: #0C4A6E;
    }
    .split-alert {
        background: rgba(56, 189, 248, 0.14); border: 1px solid #38BDF8;
        color: #BAE6FD; padding: 10px 14px; border-radius: 10px;
        font-size: 0.88rem; font-weight: 700; margin-bottom: 12px;
    }
    .pool-card {
        background-color: #111827;
        color: #F8FAFC;
        border: 1px solid #334155;
        border-radius: 14px;
        padding: 15px 14px 13px 14px;
        margin-bottom: 12px;
    }
    .pool-name {
        text-align: center; font-size: 1.12rem; font-weight: 700;
        color: #F8FAFC; margin-bottom: 3px;
    }
    .pool-sub {
        text-align: center; font-size: 0.77rem; color: #CBD5E1; margin-bottom: 6px;
        min-height: 2.1em;
    }
    .stat-line {
        display: flex; justify-content: space-between; align-items: center;
        font-size: 0.90rem; margin: 5px 0; color: #E2E8F0;
    }
    .stat-val { font-weight: 700; color: #FFFFFF; }
    .pp-pos { color: #4ADE80; font-weight: 700; }
    .pp-neg { color: #F87171; font-weight: 700; }
    .pp-zero { color: #CBD5E1; font-weight: 700; }
    .mix-box {
        margin-top: 9px; padding: 9px 10px;
        background: #0F172A; border: 1px solid #1E293B; border-radius: 10px;
    }
    .mix-title {
        font-size: 0.78rem; font-weight: 700; color: #E2E8F0; margin-bottom: 6px;
        display: flex; justify-content: space-between;
    }
    .mix-row-label {
        font-size: 0.73rem; color: #CBD5E1; margin-bottom: 3px;
        display: flex; justify-content: space-between;
    }
    .mix-bar {
        display: flex; height: 11px; width: 100%; border-radius: 6px;
        overflow: hidden; background: #1E293B; margin-bottom: 6px;
    }
    .bar-1x { background: #38BDF8; height: 100%; }
    .bar-2x { background: #F59E0B; height: 100%; }
    .bar-bond { background: #34D399; height: 100%; }
    .bar-none { background: #334155; height: 100%; }
    .mix-legend {
        font-size: 0.72rem; color: #CBD5E1; line-height: 1.4; margin-top: 4px;
    }
    .dot-1x { display:inline-block; width:8px; height:8px; border-radius:50%; background:#38BDF8; margin-right:4px; }
    .dot-2x { display:inline-block; width:8px; height:8px; border-radius:50%; background:#F59E0B; margin-right:4px; }
    .dot-bond { display:inline-block; width:8px; height:8px; border-radius:50%; background:#34D399; margin-right:4px; }
    .z-block { margin-top: 9px; padding-top: 8px; border-top: 1px solid #1E293B; }
    .z-row {
        display: flex; align-items: center; justify-content: space-between;
        gap: 6px; font-size: 0.83rem; margin: 5px 0; color: #E2E8F0;
    }
    .z-track {
        position: relative; flex: 1; height: 6px; background: #334155;
        border-radius: 999px; margin: 0 4px;
    }
    .z-center {
        position: absolute; left: 50%; top: -3px; width: 2px; height: 12px;
        background: #94A3B8; transform: translateX(-50%);
    }
    .z-dot {
        position: absolute; top: 50%; width: 11px; height: 11px;
        border-radius: 50%; transform: translate(-50%, -50%);
        border: 1.5px solid #0F172A;
    }
    .summary-bar {
        display: flex; flex-direction: column; align-items: stretch;
        background-color: #111827; color: #F8FAFC;
        border: 1px solid #334155; border-radius: 14px;
        padding: 15px 18px; margin-top: 8px; gap: 10px;
    }
    .sum-top {
        display: flex; flex-wrap: wrap; justify-content: space-around;
        align-items: center; gap: 12px;
    }
    .sum-item { font-size: 1.02rem; font-weight: 700; color: #E2E8F0; }
    .sum-trim { color: #F87171; font-size: 1.22rem; font-weight: 800; }
    .sum-add  { color: #4ADE80; font-size: 1.22rem; font-weight: 800; }
    .sum-cash { color: #34D399; font-size: 1.22rem; font-weight: 800; }
    .trigger-banner-on {
        background: rgba(239, 68, 68, 0.14); border: 1px solid #EF4444;
        color: #FECACA; padding: 9px 12px; border-radius: 10px;
        font-size: 0.90rem; font-weight: 700;
    }
    .trigger-banner-off {
        background: rgba(34, 197, 94, 0.12); border: 1px solid #22C55E;
        color: #BBF7D0; padding: 9px 12px; border-radius: 10px;
        font-size: 0.90rem; font-weight: 700;
    }
    .guide-box {
        font-size: 0.84rem; color: #CBD5E1; border-top: 1px solid #1E293B;
        padding-top: 9px; line-height: 1.6;
    }
</style>
""")

POOL_TARGET = {"TW": 0.40, "US": 0.40, "BOND": 0.20}
STEP_CAP_2X = 0.20
DEADBAND_2X = 0.15
DWELL_WEEKS = 2
BOND_STEP = 0.05
BOND_CAP = 0.20
BOND_FLOOR = 0.05
VOL_WIN_1Y_DAYS = 252
PCT_WIN_3Y_WEEKS = 156

INIT_TW_TWD   = 1_000_000.0
INIT_US_TWD   = 1_000_000.0
INIT_BOND_TWD =   500_000.0

def build_3y_percentile_7zone_series(s_series, p05_s, p15_s, p35_s, p65_s, p85_s, p95_s, consec_below_series):
    """近 3 年（156 週）實際分位數（5% / 15% / 35% / 65% / 85% / 95%）切七區（Z7 改為 70% 正二）"""
    raw_list = []
    zone_codes = []
    zone_labels = []

    for sc, q05, q15, q35, q65, q85, q95, cb_w in zip(
        s_series, p05_s, p15_s, p35_s, p65_s, p85_s, p95_s, consec_below_series
    ):
        if pd.isna(sc) or pd.isna(q05) or pd.isna(q95):
            raw_list.append(0.50)
            zone_codes.append("Z4")
            zone_labels.append("Z4 暖機中軸帶 (理想 50% 2x)")
            continue

        sc_f = float(sc)
        cb_i = int(cb_w)

        if sc_f <= float(q05):
            raw_list.append(1.00)
            zone_codes.append("Z1")
            zone_labels.append("Z1 極端超跌反攻區 (≤P5 · 理想 100% 2x)")
        elif sc_f <= float(q15) or cb_i >= 2:
            raw_list.append(0.00)
            zone_codes.append("Z2")
            zone_labels.append("Z2 空頭主跌防禦區 (≤P15/破20週線2週 · 理想 0% 2x)")
        elif sc_f <= float(q35):
            raw_list.append(0.20)
            zone_codes.append("Z3")
            zone_labels.append("Z3 偏空謹慎試單區 (P15~P35 · 理想 20% 2x)")
        elif sc_f < float(q65):
            raw_list.append(0.50)
            zone_codes.append("Z4")
            zone_labels.append("Z4 中軸緩衝過渡區 (P35~P65 · 理想 50% 2x)")
        elif sc_f < float(q85):
            raw_list.append(0.80)
            zone_codes.append("Z5")
            zone_labels.append("Z5 溫和多頭推進區 (P65~P85 · 理想 80% 2x)")
        elif sc_f < float(q95):
            raw_list.append(1.00)
            zone_codes.append("Z6")
            zone_labels.append("Z6 強勢多頭主升段 (P85~P95 · 理想 100% 2x)")
        else:
            raw_list.append(0.70)
            zone_codes.append("Z7")
            zone_labels.append("Z7 極端過熱降溫區 (≥P95 · 理想 70% 2x)")

    stepped = []
    biweekly_flags = []
    cur = 0.50
    streak = 0
    last_cand = 0.50

    for idx_i, r_t in enumerate(raw_list):
        if abs(r_t - last_cand) < 1e-6:
            streak += 1
        else:
            last_cand = r_t
            streak = 1

        is_exec_week = (idx_i % 2 == 0)
        biweekly_flags.append(is_exec_week)

        if is_exec_week and streak >= DWELL_WEEKS and abs(r_t - cur) >= DEADBAND_2X - 1e-9:
            diff = r_t - cur
            cur = r_t if abs(diff) <= STEP_CAP_2X + 1e-9 else round(cur + np.sign(diff) * STEP_CAP_2X, 2)
            streak = 0
        stepped.append(cur)

    return raw_list, stepped, zone_codes, zone_labels, biweekly_flags

def _compute_weekly_df_from_series(px_series, w_week, w_month):
    s = px_series.dropna().copy()
    s.index = s.index.tz_localize(None)
    w_s = s.resample("W-FRI").last().dropna()
    m_s = s.resample("ME").last().dropna()

    w_df = pd.DataFrame({"px": w_s})
    w_df["ma20w"] = w_df["px"].rolling(20).mean()
    w_df["z20w"] = (w_df["px"] - w_df["ma20w"]) / w_df["px"].rolling(20).std(ddof=1)
    m_z20 = (m_s - m_s.rolling(20, min_periods=6).mean()) / m_s.rolling(20, min_periods=6).std(ddof=1)
    w_df["z20m"] = m_z20.reindex(w_df.index, method="ffill")
    w_df["score"] = (w_week * w_df["z20w"] + w_month * w_df["z20m"]).clip(-3.5, 3.5)

    below_ma = (w_df["px"] < w_df["ma20w"]).fillna(False).astype(int)
    consec_list = []
    cnt = 0
    for b_v in below_ma:
        cnt = cnt + 1 if b_v == 1 else 0
        consec_list.append(cnt)
    w_df["consec_below_20w"] = consec_list

    def _roll_q(q_val):
        r_q = w_df["score"].rolling(PCT_WIN_3Y_WEEKS, min_periods=20).quantile(q_val)
        e_q = w_df["score"].expanding(min_periods=1).quantile(q_val)
        return r_q.fillna(e_q).fillna(0.0)

    w_df["p05"] = _roll_q(0.05)
    w_df["p10"] = _roll_q(0.10)
    w_df["p15"] = _roll_q(0.15)
    w_df["p35"] = _roll_q(0.35)
    w_df["p50"] = _roll_q(0.50)
    w_df["p65"] = _roll_q(0.65)
    w_df["p85"] = _roll_q(0.85)
    w_df["p92"] = _roll_q(0.92)
    w_df["p95"] = _roll_q(0.95)

    # 短債高檔收割改為 max(2.0, P92)，避免過早把複利資金抽離股票池
    w_df["harv_th"] = np.maximum(2.0, w_df["p92"])
    w_df["dip_th"]  = np.minimum(-0.8, w_df["p10"])

    raw_list, stepped_list, z_codes, z_lbls, bw_flags = build_3y_percentile_7zone_series(
        w_df["score"], w_df["p05"], w_df["p15"], w_df["p35"], w_df["p65"], w_df["p85"], w_df["p95"],
        w_df["consec_below_20w"]
    )
    w_df["raw_t2x"] = raw_list
    w_df["t2x"] = stepped_list
    w_df["zone_code"] = z_codes
    w_df["zone_lbl"] = z_lbls
    w_df["is_biweekly_exec"] = bw_flags

    cur_bw = 0.20
    bw_list = []
    act_list = []
    for sc, h_th, d_th, exec_ok in zip(w_df["score"], w_df["harv_th"], w_df["dip_th"], w_df["is_biweekly_exec"]):
        if exec_ok and pd.notna(sc) and sc >= h_th and cur_bw < BOND_CAP - 1e-6:
            cur_bw = min(BOND_CAP, round(cur_bw + BOND_STEP, 4))
            act_list.append("HARVEST_5")
        elif exec_ok and pd.notna(sc) and sc <= d_th and cur_bw > BOND_FLOOR + 1e-6:
            cur_bw = max(BOND_FLOOR, round(cur_bw - BOND_STEP, 4))
            act_list.append("BUY_2X_5")
        else:
            act_list.append("NONE")
        bw_list.append(cur_bw)
    w_df["bond_w"] = bw_list
    w_df["bond_act"] = act_list
    w_df["prev_t2x"] = w_df["t2x"].shift(1).fillna(w_df["t2x"])
    return w_df

def build_10y_weekly_turns_from_wdf(w_df):
    cutoff = w_df.index[-1] - pd.Timedelta(days=365 * 10)
    w_10y = w_df[w_df.index >= cutoff].copy()
    w_10y["prev_t2x"] = w_10y["t2x"].shift(1)
    turns = w_10y[(w_10y["prev_t2x"].notna()) & ((w_10y["t2x"] - w_10y["prev_t2x"]).abs() > 1e-6)].copy()

    start_dt = w_10y.index[0]
    start_px = float(w_10y["px"].iloc[0])

    ten_yr_rets, curr_yr_ann_rets = [], []
    for dt, r in turns.iterrows():
        p_node = float(r["px"])
        days_from_start = max(1, (dt - start_dt).days)

        if start_px > 0 and p_node > 0:
            cum_ret = (p_node / start_px - 1.0) * 100.0
            val_250w = 250.0 * (p_node / start_px)
            ten_yr_rets.append(f"{cum_ret:+.1f}% (250萬→{val_250w:.1f}萬)")

            if days_from_start >= 21:
                ann_ret = ((p_node / start_px) ** (365.25 / days_from_start) - 1.0) * 100.0
                ann_ret = max(-99.0, min(500.0, ann_ret))
                curr_yr_ann_rets.append(f"{ann_ret:+.1f}% ({days_from_start}天年化)")
            else:
                curr_yr_ann_rets.append(f"{cum_ret:+.1f}% ({days_from_start}天累計)")
        else:
            ten_yr_rets.append("N/A")
            curr_yr_ann_rets.append("N/A")

    turns["ten_yr_ret"] = ten_yr_rets
    turns["curr_yr_ann"] = curr_yr_ann_rets
    return w_10y, turns

def build_weekly_asset_paths(tw_w10y, us_w10y, init_tw_wan=100.0, init_us_wan=100.0, init_bond_wan=50.0):
    common_idx = tw_w10y.index.intersection(us_w10y.index)
    if len(common_idx) < 5:
        common_idx = tw_w10y.index

    d_idx = pd.date_range(common_idx[0], common_idx[-1], freq="B")
    tw_px_d = tw_w10y["px"].reindex(d_idx).ffill().bfill()
    us_px_d = us_w10y["px"].reindex(d_idx).ffill().bfill()

    tw_fri_map = {
        dt: (float(r["t2x"]), float(r["score"]), float(r["harv_th"]), float(r["dip_th"]), bool(r["is_biweekly_exec"]))
        for dt, r in tw_w10y.iterrows()
    }
    us_fri_map = {
        dt: (float(r["t2x"]), float(r["score"]), float(r["harv_th"]), float(r["dip_th"]), bool(r["is_biweekly_exec"]))
        for dt, r in us_w10y.iterrows()
    }

    r_tw_1x = tw_px_d.pct_change().fillna(0.0)
    r_us_1x = us_px_d.pct_change().fillna(0.0)
    r_tw_2x = (2.0 * r_tw_1x - (0.024 / 252.0) - (r_tw_1x ** 2)).clip(-0.35, 0.35)
    r_us_2x = (2.0 * r_us_1x - (0.024 / 252.0) - (r_us_1x ** 2)).clip(-0.35, 0.35)
    r_bond  = (0.036 / 252.0)

    tw_1 = init_tw_wan * 0.50
    tw_2 = init_tw_wan * 0.50
    us_1 = init_us_wan * 0.50
    us_2 = init_us_wan * 0.50
    bond_v = init_bond_wan

    d_recs = []
    for idx_i, dt in enumerate(d_idx):
        if idx_i > 0:
            tw_1 *= (1.0 + float(r_tw_1x.iloc[idx_i]))
            tw_2 *= (1.0 + float(r_tw_2x.iloc[idx_i]))
            us_1 *= (1.0 + float(r_us_1x.iloc[idx_i]))
            us_2 *= (1.0 + float(r_us_2x.iloc[idx_i]))
            bond_v *= (1.0 + float(r_bond))

        if dt.weekday() == 4:
            exec_tw = exec_us = False
            if dt in tw_fri_map:
                t2x_tw, sc_tw, h_tw, l_tw, exec_tw = tw_fri_map[dt]
                if exec_tw:
                    pt_tw = tw_1 + tw_2
                    if pt_tw > 0:
                        tw_2 = pt_tw * t2x_tw
                        tw_1 = pt_tw * (1.0 - t2x_tw)
            else:
                sc_tw, h_tw, l_tw = 0.0, 2.0, -1.0

            if dt in us_fri_map:
                t2x_us, sc_us, h_us, l_us, exec_us = us_fri_map[dt]
                if exec_us:
                    pt_us = us_1 + us_2
                    if pt_us > 0:
                        us_2 = pt_us * t2x_us
                        us_1 = pt_us * (1.0 - t2x_us)
            else:
                sc_us, h_us, l_us = 0.0, 2.0, -1.0

            if exec_tw or exec_us:
                harv_hit = (sc_tw >= h_tw) or (sc_us >= h_us)
                dip_hit  = (sc_tw <= l_tw) or (sc_us <= l_us)

                tot = tw_1 + tw_2 + us_1 + us_2 + bond_v
                cur_b = (bond_v / tot) if tot > 0 else 0.0

                if harv_hit and cur_b < BOND_CAP - 1e-6:
                    step = min(BOND_STEP, BOND_CAP - cur_b)
                    amt = min((tw_2 + us_2) * 0.4, step * tot)
                    if amt > 0 and (tw_2 + us_2) > 0:
                        share_tw = tw_2 / (tw_2 + us_2)
                        tw_2 -= amt * share_tw
                        us_2 -= amt * (1.0 - share_tw)
                        bond_v += amt
                elif dip_hit and cur_b > BOND_FLOOR + 1e-6:
                    step = min(BOND_STEP, cur_b - BOND_FLOOR)
                    amt = min(bond_v, step * tot)
                    if amt > 0:
                        bond_v -= amt
                        tw_2 += amt * 0.5
                        us_2 += amt * 0.5

        d_recs.append({
            "date": dt,
            "total": tw_1 + tw_2 + us_1 + us_2 + bond_v,
            "tw": tw_1 + tw_2,
            "us": us_1 + us_2,
            "bond": bond_v,
        })

    df_d = pd.DataFrame(d_recs).set_index("date")
    df_d["d_ret"] = df_d["total"].pct_change().fillna(0.0)
    df_d["sigma_1y"] = df_d["d_ret"].rolling(VOL_WIN_1Y_DAYS, min_periods=40).std(ddof=1)
    fallback_sig = float(df_d["d_ret"].std(ddof=1)) if float(df_d["d_ret"].std(ddof=1)) > 0 else 0.015
    df_d["sigma_1y"] = df_d["sigma_1y"].fillna(fallback_sig)

    df_d["th_5sig"] = -5.0 * df_d["sigma_1y"]
    df_d["th_6sig"] = -6.0 * df_d["sigma_1y"]
    df_d["hit_5sig"] = df_d["d_ret"] <= df_d["th_5sig"]
    df_d["hit_6sig"] = df_d["d_ret"] <= df_d["th_6sig"]

    df_w = pd.DataFrame({
        "total": df_d["total"].resample("W-FRI").last(),
        "tw": df_d["tw"].resample("W-FRI").last(),
        "us": df_d["us"].resample("W-FRI").last(),
        "bond": df_d["bond"].resample("W-FRI").last(),
        "min_d_ret": df_d["d_ret"].resample("W-FRI").min(),
        "sig5_pct": (df_d["th_5sig"] * 100.0).resample("W-FRI").last(),
        "sig6_pct": (df_d["th_6sig"] * 100.0).resample("W-FRI").last(),
        "hit_5sig": df_d["hit_5sig"].resample("W-FRI").max().fillna(False),
        "hit_6sig": df_d["hit_6sig"].resample("W-FRI").max().fillna(False),
    }).dropna().reset_index()

    df_w["week_label"] = [f"第{i + 1}週 ({dt.strftime('%Y-%m-%d')})" for i, dt in enumerate(df_w["date"])]
    for c_name in ["total", "tw", "us", "bond"]:
        df_w[c_name] = df_w[c_name].round(2)

    latest_sig5_pct = float(df_w["sig5_pct"].iloc[-1]) if len(df_w) > 0 else -7.5
    latest_sig6_pct = float(df_w["sig6_pct"].iloc[-1]) if len(df_w) > 0 else -9.0
    return df_w, latest_sig5_pct, latest_sig6_pct

@st.cache_data(ttl=600)
def fetch_market_data():
    def _latest(ticker, default_px=0.0):
        try:
            s = yf.Ticker(ticker).history(period="5d", auto_adjust=True)["Close"].dropna()
            if len(s) > 0:
                return float(s.iloc[-1])
        except Exception:
            pass
        return default_px

    tw_full_s = yf.Ticker("0050.TW").history(period="12y", auto_adjust=True)["Close"].dropna()
    tw_w_full = _compute_weekly_df_from_series(tw_full_s, 0.65, 0.35)
    tw_10y, tw_turns = build_10y_weekly_turns_from_wdf(tw_w_full)

    tw_last = tw_w_full.iloc[-1]
    tw_max_chg = float(tw_full_s.pct_change().abs().tail(60).max())
    tw_info = {
        "price": float(tw_last["px"]),
        "date": tw_w_full.index[-1].strftime("%Y-%m-%d"),
        "z_20w": float(tw_last["z20w"]),
        "z_20m": float(tw_last["z20m"]),
        "score": float(tw_last["score"]),
        "p05": float(tw_last["p05"]),
        "p15": float(tw_last["p15"]),
        "p35": float(tw_last["p35"]),
        "p50": float(tw_last["p50"]),
        "p65": float(tw_last["p65"]),
        "p85": float(tw_last["p85"]),
        "p92": float(tw_last["p92"]),
        "p95": float(tw_last["p95"]),
        "zone_code": str(tw_last["zone_code"]),
        "zone_lbl": str(tw_last["zone_lbl"]),
        "harv_th": float(tw_last["harv_th"]),
        "dip_th": float(tw_last["dip_th"]),
        "consec_below_20w": int(tw_last["consec_below_20w"]),
        "is_biweekly_exec": bool(tw_last["is_biweekly_exec"]),
        "prev_t2x": float(tw_last["prev_t2x"]),
        "t2x": float(tw_last["t2x"]),
        "raw_t2x": float(tw_last["raw_t2x"]),
        "is_locked": tw_max_chg > 0.15,
        "max_1d_chg": tw_max_chg,
    }

    qqq_full_s = yf.Ticker("QQQ").history(period="12y", auto_adjust=True)["Close"].dropna()
    qqq_w_full = _compute_weekly_df_from_series(qqq_full_s, 0.50, 0.50)
    qqq_10y, qqq_turns = build_10y_weekly_turns_from_wdf(qqq_w_full)

    us_p = qqq_full_s.copy()
    fx = yf.Ticker("TWD=X").history(period="12y")["Close"].dropna()
    us_p.index = us_p.index.tz_localize(None).normalize()
    fx.index = fx.index.tz_localize(None).normalize()
    synth_twd = (us_p * fx.reindex(us_p.index).ffill()).dropna()
    us_w_full = _compute_weekly_df_from_series(synth_twd, 0.50, 0.50)

    local_662_s = yf.Ticker("00662.TW").history(period="1y", auto_adjust=True)["Close"].dropna()
    p_662_cur = float(local_662_s.iloc[-1]) if len(local_662_s) > 0 else float(qqq_full_s.iloc[-1])
    us_max_chg = float(local_662_s.pct_change().abs().tail(60).max()) if len(local_662_s) > 1 else 0.0

    us_last = us_w_full.iloc[-1]
    us_info = {
        "price": p_662_cur,
        "date": us_w_full.index[-1].strftime("%Y-%m-%d"),
        "z_20w": float(us_last["z20w"]),
        "z_20m": float(us_last["z20m"]),
        "score": float(us_last["score"]),
        "p05": float(us_last["p05"]),
        "p15": float(us_last["p15"]),
        "p35": float(us_last["p35"]),
        "p50": float(us_last["p50"]),
        "p65": float(us_last["p65"]),
        "p85": float(us_last["p85"]),
        "p92": float(us_last["p92"]),
        "p95": float(us_last["p95"]),
        "zone_code": str(us_last["zone_code"]),
        "zone_lbl": str(us_last["zone_lbl"]),
        "harv_th": float(us_last["harv_th"]),
        "dip_th": float(us_last["dip_th"]),
        "consec_below_20w": int(us_last["consec_below_20w"]),
        "is_biweekly_exec": bool(us_last["is_biweekly_exec"]),
        "prev_t2x": float(us_last["prev_t2x"]),
        "t2x": float(us_last["t2x"]),
        "raw_t2x": float(us_last["raw_t2x"]),
        "is_locked": False,
        "split_detected": us_max_chg > 0.15,
        "max_1d_chg": us_max_chg,
    }

    return {
        "TW": tw_info,
        "US": us_info,
        "p_685l": _latest("00685L.TW"),
        "p_670l": _latest("00670L.TW"),
        "p_865b": _latest("00865B.TW"),
        "tw_10y": tw_10y,
        "qqq_10y": qqq_10y,
        "turns_map": {
            "美股 QQQ (對應 00662/00670L)": ("QQQ", qqq_10y, qqq_turns, "USD", us_info),
            "台股 0050 (對應 0050/00685L)": ("0050.TW", tw_10y, tw_turns, "TWD", tw_info),
        }
    }

def gauge_svg(pct_0_to_100, color="#34D399"):
    pct = max(0.0, min(100.0, pct_0_to_100))
    arc_len = 157.08
    dash = (pct / 100.0) * arc_len
    return (
        f'<svg viewBox="0 0 140 76" style="width:100%;max-height:86px;display:block;margin:0 auto;">'
        f'<path d="M 20 66 A 50 50 0 0 1 120 66" fill="none" stroke="#334155" stroke-width="11" stroke-linecap="round"/>'
        f'<path d="M 20 66 A 50 50 0 0 1 120 66" fill="none" stroke="{color}" stroke-width="11" stroke-linecap="round" stroke-dasharray="{dash:.1f} {arc_len:.1f}"/>'
        f'<text x="70" y="52" text-anchor="middle" fill="#FFFFFF" font-size="22" font-weight="800">{pct:.1f}%</text>'
        f'<text x="20" y="74" text-anchor="middle" fill="#94A3B8" font-size="9">0%</text>'
        f'<text x="120" y="74" text-anchor="middle" fill="#94A3B8" font-size="9">100%</text>'
        f'</svg>'
    )

def mix_visual_html(header_text, cur_1x_pct, cur_2x_pct, tgt_1x_pct, tgt_2x_pct, note_text, cur_bond_pct=0.0, tgt_bond_pct=0.0, show_bond=False):
    c1 = max(0.0, min(100.0, cur_1x_pct))
    c2 = max(0.0, min(100.0 - c1, cur_2x_pct))
    cb = max(0.0, min(100.0 - c1 - c2, cur_bond_pct))
    cn = max(0.0, 100.0 - c1 - c2 - cb)

    t1 = max(0.0, min(100.0, tgt_1x_pct))
    t2 = max(0.0, min(100.0 - t1, tgt_2x_pct))
    tb = max(0.0, min(100.0 - t1 - t2, tgt_bond_pct))
    tn = max(0.0, 100.0 - t1 - t2 - tb)

    if show_bond:
        cur_lbl = f"原型 {c1:.0f}% / 正二 {c2:.0f}% / 短債 {cb:.0f}%"
        tgt_lbl = f"原型 {t1:.0f}% / 正二 {t2:.0f}% / 短債 {tb:.0f}%"
        legend_extra = ' &nbsp;&nbsp;<span class="dot-bond"></span>00865B 短債'
    else:
        cur_lbl = f"原型 {c1:.0f}% / 正二 {c2:.0f}%"
        tgt_lbl = f"原型 {t1:.0f}% / 正二 {t2:.0f}%"
        legend_extra = ""

    return (
        f'<div class="mix-box">'
        f'<div class="mix-title"><span>{header_text}</span></div>'
        f'<div class="mix-row-label"><span>前週基準</span><span>{cur_lbl}</span></div>'
        f'<div class="mix-bar">'
        f'<div class="bar-1x" style="width:{c1:.1f}%;"></div>'
        f'<div class="bar-2x" style="width:{c2:.1f}%;"></div>'
        f'<div class="bar-bond" style="width:{cb:.1f}%;"></div>'
        f'<div class="bar-none" style="width:{cn:.1f}%;"></div>'
        f'</div>'
        f'<div class="mix-row-label"><span>本週目標</span><span>{tgt_lbl}</span></div>'
        f'<div class="mix-bar">'
        f'<div class="bar-1x" style="width:{t1:.1f}%;"></div>'
        f'<div class="bar-2x" style="width:{t2:.1f}%;"></div>'
        f'<div class="bar-bond" style="width:{tb:.1f}%;"></div>'
        f'<div class="bar-none" style="width:{tn:.1f}%;"></div>'
        f'</div>'
        f'<div class="mix-legend">'
        f'<span class="dot-1x"></span>原型 ETF &nbsp;&nbsp;'
        f'<span class="dot-2x"></span>槓桿 (2x){legend_extra}<br>'
        f'{note_text}'
        f'</div>'
        f'</div>'
    )

def z_slider_html(label, z_val, unit_suffix="σ"):
    pos = max(0.0, min(100.0, (z_val + 3.0) / 6.0 * 100.0))
    if z_val >= 2.0:
        c, z_cls = "#F87171", "pp-neg"
    elif z_val >= 0.4:
        c, z_cls = "#34D399", "pp-pos"
    elif z_val <= -1.0:
        c, z_cls = "#60A5FA", "pp-pos"
    else:
        c, z_cls = "#FBBF24", "pp-zero"
    val_str = f"{z_val:+.2f}{unit_suffix}" if unit_suffix == "σ" else f"{z_val:+.2f}"
    return (
        f'<div class="z-row">'
        f'<span style="min-width:42px;">{label}</span>'
        f'<span style="font-size:0.74rem;color:#94A3B8;">-3σ</span>'
        f'<div class="z-track"><div class="z-center"></div><div class="z-dot" style="left:{pos:.1f}%;background:{c};"></div></div>'
        f'<span style="font-size:0.74rem;color:#94A3B8;">+3σ</span>'
        f'<span class="{z_cls}" style="min-width:56px;text-align:right;">{val_str}</span>'
        f'</div>'
    )

def fmt_pp(diff_pp):
    if abs(diff_pp) < 0.05:
        return '<span class="pp-zero">0.0 pp</span>'
    if diff_pp > 0:
        return f'<span class="pp-pos">+{diff_pp:.1f} pp</span>'
    return f'<span class="pp-neg">{diff_pp:.1f} pp</span>'

col_t, col_b = st.columns([4, 1])
with col_t:
    render_html("""
    <div class="lab-header">
        <span class="lab-title">ETF 持股輪動 LAB</span>
        <span class="lab-sub">Z7=70% · 收割 max(2.0, P92)</span>
        <span class="lab-badge">方案 A：近3年分位數七區 · 雙週±20% · 00865B護利聯動</span>
    </div>
    """)
with col_b:
    if st.button("🔄 更新報價", use_container_width=True):
        st.cache_data.clear()

with st.spinner("正在抓取五檔最新還原權息報價與分位數七區訊號..."):
    data = fetch_market_data()

split_notes = []
if data["TW"].get("is_locked"):
    split_notes.append(
        f"台股 0050.TW 近60日出現單日 {data['TW']['max_1d_chg']*100:.1f}% 異常跳空，已鎖定防誤判，請核對分割後最新股數。"
    )
if data["US"].get("split_detected"):
    split_notes.append(
        f"00662.TW 近期 1 拆 5 分割（最新市價 NT${data['US']['price']:.2f}），美股池 Z 值、近 3 年分位數七區與步進已統一改由 QQQ 還原周線序列計算。"
    )
if split_notes:
    render_html(
        '<div class="split-alert">🛡️ <b>股票分割防護與分位數七區已啟用</b>：' + " ｜ ".join(split_notes) + "</div>"
    )

tw_p1, tw_p2 = data["TW"]["price"], data["p_685l"]
us_p1, us_p2 = data["US"]["price"], data["p_670l"]
bond_p       = data["p_865b"]

def_0050 = int(round((INIT_TW_TWD * 0.50) / tw_p1)) if tw_p1 > 0 else 5000
def_685l = int(round((INIT_TW_TWD * 0.50) / tw_p2)) if tw_p2 > 0 else 5000
def_662  = int(round((INIT_US_TWD * 0.50) / us_p1)) if us_p1 > 0 else 21000
def_670l = int(round((INIT_US_TWD * 0.50) / us_p2)) if us_p2 > 0 else 3000
def_865b = int(round(INIT_BOND_TWD / bond_p)) if bond_p > 0 else 11000

with st.expander("📝 輸入／修改目前五檔持股與資金（00662 已 1 拆 5，請填分割後最新股數）", expanded=False):
    c1, c2, c3, c4 = st.columns(4)
    s_0050 = c1.number_input("0050 股數", min_value=0, value=def_0050, step=100)
    s_685l = c2.number_input("00685L 股數 (台股正2)", min_value=0, value=def_685l, step=100)
    s_662  = c3.number_input("00662 股數 (1拆5後)", min_value=0, value=def_662, step=500)
    s_670l = c4.number_input("00670L 股數 (美股正2)", min_value=0, value=def_670l, step=100)
    c5, c6, c7, c8 = st.columns(4)
    s_865b   = c5.number_input("00865B 股數 (短債緩衝池)", min_value=0, value=def_865b, step=100)
    cash_bal = c6.number_input("額外可用現金 (元)", min_value=0, value=0, step=1000)
    ext_debt = c7.number_input("外部借款 (元)", min_value=0, value=0, step=10000)
    _        = c8.empty()

tw_v1, tw_v2 = s_0050 * tw_p1, s_685l * tw_p2
us_v1, us_v2 = s_662 * us_p1, s_670l * us_p2
bond_v       = s_865b * bond_p

invest_tot = tw_v1 + tw_v2 + us_v1 + us_v2 + bond_v
grand_tot  = invest_tot + cash_bal
cash_pct   = (cash_bal / grand_tot * 100.0) if grand_tot > 0 else 0.0

tw_cur_pct   = ((tw_v1 + tw_v2) / grand_tot * 100.0) if grand_tot > 0 else 0.0
us_cur_pct   = ((us_v1 + us_v2) / grand_tot * 100.0) if grand_tot > 0 else 0.0
bond_cur_pct = (bond_v / grand_tot * 100.0) if grand_tot > 0 else 0.0

tw_sug_pct   = POOL_TARGET["TW"] * 100.0
us_sug_pct   = POOL_TARGET["US"] * 100.0
bond_sug_pct = POOL_TARGET["BOND"] * 100.0

tw_prev_2x = data["TW"]["prev_t2x"]
tw_step_2x = data["TW"]["prev_t2x"] if data["TW"].get("is_locked") else data["TW"]["t2x"]
tw_ideal_2x = data["TW"]["raw_t2x"]

tw_c2_in = tw_prev_2x * 100.0
tw_c1_in = 100.0 - tw_c2_in
tw_t2_in = tw_step_2x * 100.0
tw_t1_in = 100.0 - tw_t2_in

us_prev_2x = data["US"]["prev_t2x"]
us_step_2x = data["US"]["t2x"]
us_ideal_2x = data["US"]["raw_t2x"]

us_c2_in = us_prev_2x * 100.0
us_c1_in = 100.0 - us_c2_in
us_t2_in = us_step_2x * 100.0
us_t1_in = 100.0 - us_t2_in

tw_score = data["TW"]["score"]
us_score = data["US"]["score"]
cur_bond_ratio = (bond_v / grand_tot) if grand_tot > 0 else 0.0

exec_cadence_ok = data["TW"]["is_biweekly_exec"] or data["US"]["is_biweekly_exec"]
tw_harv_hit = exec_cadence_ok and (not data["TW"].get("is_locked")) and (tw_score >= data["TW"]["harv_th"])
us_harv_hit = exec_cadence_ok and (us_score >= data["US"]["harv_th"])
tw_dip_hit  = exec_cadence_ok and (not data["TW"].get("is_locked")) and (tw_score <= data["TW"]["dip_th"])
us_dip_hit  = exec_cadence_ok and (us_score <= data["US"]["dip_th"])

plan_a_mode = "HOLD"
plan_a_step_ratio = 0.0
if (tw_harv_hit or us_harv_hit) and cur_bond_ratio < BOND_CAP - 1e-4:
    plan_a_mode = "HARVEST_TO_865B"
    plan_a_step_ratio = min(BOND_STEP, BOND_CAP - cur_bond_ratio)
elif (tw_dip_hit or us_dip_hit) and cur_bond_ratio > BOND_FLOOR + 1e-4:
    plan_a_mode = "DIP_BUY_2X"
    plan_a_step_ratio = min(BOND_STEP, cur_bond_ratio - BOND_FLOOR)

tgt_bond_ratio = (
    cur_bond_ratio + plan_a_step_ratio if plan_a_mode == "HARVEST_TO_865B"
    else (cur_bond_ratio - plan_a_step_ratio if plan_a_mode == "DIP_BUY_2X" else cur_bond_ratio)
)

tot_1x_val = tw_v1 + us_v1
tot_2x_val = tw_v2 + us_v2
all_c1_pct = (tot_1x_val / grand_tot * 100.0) if grand_tot > 0 else 0.0
all_c2_pct = (tot_2x_val / grand_tot * 100.0) if grand_tot > 0 else 0.0
all_cb_pct = bond_cur_pct

all_tb_pct = tgt_bond_ratio * 100.0
all_t2_pct = (POOL_TARGET["TW"] * tw_step_2x + POOL_TARGET["US"] * us_step_2x) * 100.0
all_t1_pct = max(0.0, 100.0 - cash_pct - all_tb_pct - all_t2_pct)

total_exp = (tw_v1 + us_v1) + 2.0 * (tw_v2 + us_v2)
net_asset = max(1.0, grand_tot - ext_debt)
real_lev  = total_exp / net_asset

cards = [
    {
        "title": "台股核心池 (40%)",
        "sub": f"市值 {(tw_v1+tw_v2)/10000:.1f}萬 · S={tw_score:+.2f} ({data['TW']['zone_code']}·P50={data['TW']['p50']:+.2f})",
        "cur": tw_cur_pct, "sug": tw_sug_pct,
        "z1_lbl": "週/台", "z1_val": data["TW"]["z_20w"], "z1_unit": "σ",
        "z2_lbl": "月/台", "z2_val": data["TW"]["z_20m"], "z2_unit": "σ",
        "color": "#FACC15" if data["TW"].get("is_locked") else ("#34D399" if abs(tw_cur_pct - tw_sug_pct) <= 10 else "#FBBF24"),
        "mix": mix_visual_html(
            f"池內 原型 vs. 正二 ({data['TW']['zone_code']})",
            tw_c1_in, tw_c2_in, tw_t1_in, tw_t2_in,
            f"步進：{tw_c2_in:.0f}% → <b>{tw_t2_in:.0f}%</b>（{data['TW']['zone_code']}目標 {tw_ideal_2x*100:.0f}%）"
        )
    },
    {
        "title": "美股核心池 (40%)",
        "sub": f"市值 {(us_v1+us_v2)/10000:.1f}萬 · S={us_score:+.2f} ({data['US']['zone_code']}·P50={data['US']['p50']:+.2f})",
        "cur": us_cur_pct, "sug": us_sug_pct,
        "z1_lbl": "週/美", "z1_val": data["US"]["z_20w"], "z1_unit": "σ",
        "z2_lbl": "月/美", "z2_val": data["US"]["z_20m"], "z2_unit": "σ",
        "color": "#38BDF8" if data["US"].get("split_detected") else "#34D399",
        "mix": mix_visual_html(
            f"池內 原型 vs. 正二 ({data['US']['zone_code']})",
            us_c1_in, us_c2_in, us_t1_in, us_t2_in,
            f"步進：{us_c2_in:.0f}% → <b>{us_t2_in:.0f}%</b>（{data['US']['zone_code']}目標 {us_ideal_2x*100:.0f}%）"
        )
    },
    {
        "title": "短債緩衝池 (上限20%)",
        "sub": f"市值 {bond_v/10000:.1f}萬 · 已用 {bond_cur_pct:.1f}% / 20%",
        "cur": min(100.0, (bond_cur_pct / 20.0) * 100.0), "sug": bond_sug_pct,
        "z1_lbl": "台/S", "z1_val": tw_score, "z1_unit": "",
        "z2_lbl": "美/S", "z2_val": us_score, "z2_unit": "",
        "color": "#34D399" if bond_cur_pct <= 20.5 else "#F87171",
        "mix": mix_visual_html(
            "00865B 水位（雙週同步檢視）",
            0.0, 0.0, 0.0, 0.0,
            f"本週短債目標：{bond_cur_pct:.1f}% → <b>{all_tb_pct:.1f}%</b>（上限 20%／底倉 5%）",
            cur_bond_pct=bond_cur_pct, tgt_bond_pct=all_tb_pct, show_bond=True
        )
    },
    {
        "title": "全組合 總曝險與配置",
        "sub": f"總資產 {grand_tot/10000:.1f}萬 · 真實槓桿 {real_lev:.2f}x",
        "cur": min(100.0, (real_lev / 2.5) * 100.0), "sug": 64.0,
        "z1_lbl": "週/台", "z1_val": data["TW"]["z_20w"], "z1_unit": "σ",
        "z2_lbl": "週/美", "z2_val": data["US"]["z_20w"], "z2_unit": "σ",
        "color": "#34D399" if real_lev <= 2.0 else "#F87171",
        "mix": mix_visual_html(
            "全組合 原型 / 正二 / 短債",
            all_c1_pct, all_c2_pct, all_t1_pct, all_t2_pct,
            f"正二全組合：{all_c2_pct:.1f}% → <b>{all_t2_pct:.1f}%</b>",
            cur_bond_pct=all_cb_pct, tgt_bond_pct=all_tb_pct, show_bond=True
        )
    }
]

cols = st.columns(4)
for idx, c in enumerate(cards):
    diff_pp = c["sug"] - c["cur"]
    cur_display = f"{bond_cur_pct:.1f}%" if idx == 2 else f"{c['cur']:.1f}%"
    diff_display = fmt_pp(bond_sug_pct - bond_cur_pct) if idx == 2 else fmt_pp(diff_pp)
    card_html = (
        f'<div class="pool-card">'
        f'<div class="pool-name">{c["title"]}</div>'
        f'<div class="pool-sub">{c["sub"]}</div>'
        f'{gauge_svg(c["cur"], c["color"])}'
        f'<div class="stat-line"><span>目前持有</span><span class="stat-val">{cur_display}</span></div>'
        f'<div class="stat-line"><span>目標上限</span><span><strong class="stat-val">{c["sug"]:.1f}%</strong> &nbsp;{diff_display}</span></div>'
        f'{c["mix"]}'
        f'<div class="z-block">'
        f'{z_slider_html(c["z1_lbl"], c["z1_val"], c["z1_unit"])}'
        f'{z_slider_html(c["z2_lbl"], c["z2_val"], c["z2_unit"])}'
        f'</div>'
        f'</div>'
    )
    with cols[idx]:
        render_html(card_html)

diffs = [tw_sug_pct - tw_cur_pct, us_sug_pct - us_cur_pct, bond_sug_pct - bond_cur_pct]
add_pp  = sum(max(0.0, d) for d in diffs)
trim_pp = sum(max(0.0, -d) for d in diffs)

pool_map = [
    ("台股核心池 (40%)", tw_cur_pct, tw_sug_pct),
    ("美股核心池 (40%)", us_cur_pct, us_sug_pct),
    ("00865B 短債池 (20%)", bond_cur_pct, bond_sug_pct),
]
over_pools  = [f"{n}（超標 {c - s:.1f}%）" for n, c, s in pool_map if c - s > 0.5]
under_pools = [f"{n}（距離上限 {s - c:.1f}%）" for n, c, s in pool_map if s - c > 0.5]
over_text   = "、".join(over_pools) if over_pools else "目前無超標部位"
under_text  = "、".join(under_pools) if under_pools else "目前已達目標水位"

triggered_reasons = []
if plan_a_mode == "HARVEST_TO_865B":
    triggered_reasons.append(f"雙週高檔收割：正二轉 +{plan_a_step_ratio*100:.1f}% 至 00865B（上限 20%）")
elif plan_a_mode == "DIP_BUY_2X":
    triggered_reasons.append(f"雙週低檔訊號：賣 {plan_a_step_ratio*100:.1f}% 00865B 買 00685L/00670L 正二")

if not data["TW"].get("is_locked") and abs(tw_prev_2x - tw_step_2x) > 1e-6:
    triggered_reasons.append(f"台股池步進 {tw_prev_2x*100:.0f}%→{tw_step_2x*100:.0f}%")
if abs(us_prev_2x - us_step_2x) > 1e-6:
    triggered_reasons.append(f"美股池步進 {us_prev_2x*100:.0f}%→{us_step_2x*100:.0f}%")

cadence_tag = "本週為雙週同步執行週" if exec_cadence_ok else "本週為雙週休兵週（免交易）"

if triggered_reasons:
    status_banner = (
        f'<div class="trigger-banner-on">'
        f'🔔 【Z7=70% · 收割 max(2.0,P92)（{cadence_tag}）今日狀態：已觸發同步調整】{" ｜ ".join(triggered_reasons)}'
        f'</div>'
    )
else:
    status_banner = (
        f'<div class="trigger-banner-off">'
        f'🟢 【Z7=70% · 收割 max(2.0,P92)（{cadence_tag}）今日狀態：維持現狀】股票池與 00865B 短債皆無需動作 → 安心蓋牌過生活！'
        f'</div>'
    )

render_html(f"""
<div class="summary-bar">
    <div class="sum-top">
        <div class="sum-item">偏離超標合計 <span class="sum-trim">{trim_pp:.1f}%</span></div>
        <div class="sum-item">|</div>
        <div class="sum-item">距離上限空間 <span class="sum-add">{add_pp:.1f}%</span></div>
        <div class="sum-item">|</div>
        <div class="sum-item">00865B + 現金緩衝 <span class="sum-cash">{bond_cur_pct + cash_pct:.1f}%</span></div>
    </div>
    {status_banner}
    <div class="guide-box">
        <div>📉 <b>高於目標（偏重）</b>：{over_text}</div>
        <div>📈 <b>低於目標（餘裕）</b>：{under_text}</div>
        <div style="margin-top:6px; color:#E2E8F0;"><b>📌 近 3 年（156 週）分位數七區（Z7=70% · 收割 max(2.0, P92)）</b></div>
        <div>1️⃣ <b>七區動態分位數（P5 / P15 / P35 / P65 / P85 / P95）</b>：Z1(≤P5) <b>100%</b> ｜ Z2(≤P15或破20週線2週) <b>0%</b> ｜ Z3(P15~P35) <b>20%</b> ｜ Z4(P35~P65) <b>50%</b> ｜ Z5(P65~P85) <b>80%</b> ｜ Z6(P85~P95) <b>100%</b> ｜ Z7(≥P95) <b>70%</b>。</div>
        <div>2️⃣ <b>低耗損步進與死區</b>：採<b>每兩週同步檢視一次</b>，需連續確認 2 週且目標差達 <b>≥ 15%</b> 才執行 <b>±20%</b> 步進。</div>
        <div>3️⃣ <b>00865B 短債聯動</b>：雙週執行日達高檔收割門檻 <b>max(2.0, P92)</b> 且未滿 20% 時正二轉 <b>5%</b> 入短債；達低檔門檻（min(-0.8, P10)）且高於 5% 底倉時賣 <b>5%</b> 短債買正二。</div>
        <div style="color:#94A3B8; margin-top:4px;">
            💡 <b>紀律提醒</b>：生活緊急預備金與投資／槓桿資金獨立切分；照條件執行、不猜高低點，調完就安心蓋牌過生活。
        </div>
    </div>
</div>
""")

with st.expander("📋 查看本週精確買賣股數建議（Z7=70% · 收割 max(2.0, P92)）", expanded=True):
    if plan_a_mode == "HARVEST_TO_865B" and grand_tot > 0 and bond_p > 0:
        move_amt = plan_a_step_ratio * grand_tot
        buy_865b_sh = int(move_amt // bond_p)
        st.warning(
            f"💰 **【雙週高檔收割 5% → 00865B】**（00865B 目前 {bond_cur_pct:.1f}% < 20%）：\n"
            f"- 建議將約 **NT$ {move_amt:,.0f}**（總資產 {plan_a_step_ratio*100:.1f}%）正二獲利轉入短債 → **買進 00865B 約 {buy_865b_sh:,} 股**。"
        )
    elif plan_a_mode == "DIP_BUY_2X" and grand_tot > 0 and bond_p > 0:
        move_amt = plan_a_step_ratio * grand_tot
        sell_865b_sh = int(move_amt // bond_p)
        buy_685l_sh = int((move_amt * 0.5) // tw_p2) if tw_p2 > 0 else 0
        buy_670l_sh = int((move_amt * 0.5) // us_p2) if us_p2 > 0 else 0
        st.info(
            f"⚡ **【雙週賣短債買正二 5% ← 00865B】**（保留 5% 短債底倉）：\n"
            f"- **賣出 00865B 約 {sell_865b_sh:,} 股**（約 NT$ {move_amt:,.0f}），平均轉入：**買進 00685L 約 {buy_685l_sh:,} 股 ＋ 買進 00670L 約 {buy_670l_sh:,} 股**。"
        )
    else:
        st.success(f"✅ **【00865B 短債緩衝池】**：目前占總資產 **{bond_cur_pct:.1f}%**（上限 20%／底倉 5%），本週未觸發雙週收割或賣債買正二條件。")

    def _pool_action(name, s1, p1, v1, s2, p2, v2, prev_2x, step_2x, ideal_2x, zone_lbl, locked=False):
        if locked:
            st.warning(f"⚠️ **{name}（資料異常鎖定中）**：偵測到單日跳空大於 15%，為避免分割／除權息還原未同步誤判，暫停自動換股建議。")
            return
        ptot = v1 + v2
        if abs(prev_2x - step_2x) > 1e-6 and ptot > 0:
            ds1 = int((ptot * (1 - step_2x) - v1) // p1)
            ds2 = int((ptot * step_2x - v2) // p2)
            a1 = f"買進 {ds1:,} 股" if ds1 >= 0 else f"賣出 {abs(ds1):,} 股"
            a2 = f"買進 {ds2:,} 股" if ds2 >= 0 else f"賣出 {abs(ds2):,} 股"
            st.warning(
                f"🔔 **{name}**（雙週步進 **{prev_2x*100:.0f}% → {step_2x*100:.0f}%**，目前位於 **{zone_lbl}**）：\n"
                f"- 往目標庫存調整：原型 {a1} ｜ 正二 {a2}"
            )
        else:
            st.success(f"✅ **{name}（正二維持 {step_2x*100:.0f}%，目前位於 {zone_lbl}）**：未達偏離死區或非執行週，不需換股")

    _pool_action("台股核心池 (0050/00685L)", s_0050, tw_p1, tw_v1, s_685l, tw_p2, tw_v2, tw_prev_2x, tw_step_2x, tw_ideal_2x, data["TW"]["zone_lbl"], locked=data["TW"].get("is_locked", False))
    _pool_action("美股核心池 (00662/00670L)", s_662, us_p1, us_v1, s_670l, us_p2, us_v2, us_prev_2x, us_step_2x, us_ideal_2x, data["US"]["zone_lbl"], locked=False)

with st.expander("📊 過去十年每週資產變化四張圖（含過去一年日波動 5σ／6σ 質押提醒）", expanded=True):
    col_in1, col_in2, col_in3 = st.columns(3)
    sim_tw_wan   = col_in1.number_input("台股初始資金 (萬元)", min_value=0.0, value=100.0, step=10.0, key="sim_tw_10y")
    sim_us_wan   = col_in2.number_input("美股初始資金 (萬元)", min_value=0.0, value=100.0, step=10.0, key="sim_us_10y")
    sim_bond_wan = col_in3.number_input("短債初始資金 (萬元)", min_value=0.0, value=50.0, step=10.0, key="sim_bond_10y")

    sim_tot_init = sim_tw_wan + sim_us_wan + sim_bond_wan
    df_paths, latest_sig5_pct, latest_sig6_pct = build_weekly_asset_paths(
        data["tw_10y"], data["qqq_10y"],
        init_tw_wan=sim_tw_wan, init_us_wan=sim_us_wan, init_bond_wan=sim_bond_wan
    )

    if len(df_paths) > 1 and sim_tot_init > 0:
        end_tot = float(df_paths["total"].iloc[-1])
        tot_ret_pct = (end_tot / sim_tot_init - 1.0) * 100.0
        mdd_pct = ((df_paths["total"] / df_paths["total"].cummax()) - 1.0).min() * 100.0
        p5_cnt = int(df_paths["hit_5sig"].sum())
        p6_cnt = int(df_paths["hit_6sig"].sum())
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("初始總資金", f"{sim_tot_init:.1f} 萬")
        m2.metric("10 年期末總資產", f"{end_tot:.2f} 萬", f"{tot_ret_pct:+.1f}%")
        m3.metric("最新 5σ / 6σ 質押門檻", f"{latest_sig5_pct:.2f}% / {latest_sig6_pct:.2f}%", f"5σ:{p5_cnt}週 · 6σ:{p6_cnt}週")
        m4.metric("10 年最大回撤 (MDD)", f"{mdd_pct:.2f}%")

    fig4 = make_subplots(
        rows=2, cols=2,
        subplot_titles=(
            "1. 總資產（★ 5σ 質押提醒 ／ ◆ 6σ 極端質押）",
            "2. 台股資產（0050 + 00685L）",
            "3. 美股資產（00662 + 00670L）",
            "4. 短債資產（00865B · 收割 max(2.0,P92)）"
        ),
        horizontal_spacing=0.08,
        vertical_spacing=0.14
    )

    chart_specs = [
        ("total", "總資產", "#38BDF8", 1, 1),
        ("tw",    "台股",   "#4ADE80", 1, 2),
        ("us",    "美股",   "#F59E0B", 2, 1),
        ("bond",  "短債",   "#C084FC", 2, 2),
    ]

    for col_k, s_lbl, line_c, r_idx, c_idx in chart_specs:
        fig4.add_trace(
            go.Scatter(
                x=df_paths["week_label"],
                y=df_paths[col_k],
                mode="lines",
                name=s_lbl,
                line=dict(color=line_c, width=2.0),
                hovertemplate="<b>%{x}</b><br>" + s_lbl + ": NT$ %{y:.2f} 萬<extra></extra>"
            ),
            row=r_idx, col=c_idx
        )
        fig4.update_yaxes(title_text="資產 (萬元)", gridcolor="rgba(51,65,85,0.5)", row=r_idx, col=c_idx)
        fig4.update_xaxes(title_text="週別", gridcolor="rgba(51,65,85,0.4)", showticklabels=False, row=r_idx, col=c_idx)

    w_5sig_only = df_paths[df_paths["hit_5sig"] & (~df_paths["hit_6sig"])]
    if len(w_5sig_only) > 0:
        fig4.add_trace(
            go.Scatter(
                x=w_5sig_only["week_label"],
                y=w_5sig_only["total"],
                mode="markers",
                name="5σ 可質押提醒",
                marker=dict(color="#FACC15", symbol="star", size=11, line=dict(color="#0F172A", width=0.9)),
                customdata=np.stack([
                    w_5sig_only["min_d_ret"].map(lambda v: f"{v*100:.2f}%"),
                    w_5sig_only["sig5_pct"].map(lambda v: f"{v:.2f}%")
                ], axis=-1),
                hovertemplate=(
                    "<b>★【5σ 可質押提醒】%{x}</b><br>"
                    "當週最深日跌幅: <b>%{customdata[0]}</b>（5σ門檻 %{customdata[1]}）<br>"
                    "提醒：可評估動用股票質押低檔子彈"
                    "<extra></extra>"
                )
            ),
            row=1, col=1
        )

    w_6sig_pts = df_paths[df_paths["hit_6sig"]]
    if len(w_6sig_pts) > 0:
        fig4.add_trace(
            go.Scatter(
                x=w_6sig_pts["week_label"],
                y=w_6sig_pts["total"],
                mode="markers",
                name="6σ 極端質押點位",
                marker=dict(color="#EF4444", symbol="diamond", size=10, line=dict(color="#FFFFFF", width=1.0)),
                customdata=np.stack([
                    w_6sig_pts["min_d_ret"].map(lambda v: f"{v*100:.2f}%"),
                    w_6sig_pts["sig6_pct"].map(lambda v: f"{v:.2f}%")
                ], axis=-1),
                hovertemplate=(
                    "<b>◆【6σ 極端質押點位】%{x}</b><br>"
                    "當週最深日跌幅: <b>%{customdata[0]}</b>（6σ門檻 %{customdata[1]}）<br>"
                    "提醒：極端尾端急殺，可評估加碼質押並嚴控維持率"
                    "<extra></extra>"
                )
            ),
            row=1, col=1
        )

    fig4.update_layout(
        paper_bgcolor="#111827",
        plot_bgcolor="#0F172A",
        font=dict(color="#CBD5E1"),
        height=660,
        margin=dict(l=50, r=20, t=72, b=35),
        showlegend=True,
        legend=dict(
            orientation="h", yanchor="bottom", y=1.04, xanchor="center", x=0.5,
            bgcolor="rgba(30,41,59,0.85)", font=dict(size=11)
        ),
        hovermode="x unified"
    )

    st.plotly_chart(fig4, use_container_width=True, config={"scrollZoom": True, "displayModeBar": True})
    st.caption(
        f"註：以總資產日變化率近 {VOL_WIN_1Y_DAYS} 個交易日（過去一年）標準差計算；黃星（★）為單日跌幅跌破 -5σ 的「可質押提醒」，紅菱（◆）為單日跌幅跌破 -6σ 的「極端質押點位」。"
    )

with st.expander("📈 過去十年周線輪轉 Trend Chart 與下方每週 S 值走勢（Z7=70% · 收割 max(2.0,P92)）", expanded=True):
    col_sel1, col_sel2 = st.columns([3, 2])
    with col_sel1:
        selected_target = st.radio(
            "選擇要查看的標的近十年周線轉折與 S 值：",
            list(data["turns_map"].keys()),
            horizontal=True
        )
    with col_sel2:
        zoom_range = st.selectbox(
            "快速縮放檢視區間（也可直接在圖表上框選／滾輪縮放／拖曳下方時間軸）：",
            ["近 10 年完整走勢", "近 5 年走勢", "近 3 年走勢", "近 1 年走勢"],
            index=0
        )

    sym_code, q10y, turns, ccy, target_info = data["turns_map"][selected_target]
    px_prefix = "$" if ccy == "USD" else "NT$"
    cur_s_val = float(target_info["score"])
    cur_p50   = float(target_info["p50"])
    cur_p05   = float(target_info["p05"])
    cur_p95   = float(target_info["p95"])

    km1, km2, km3, km4 = st.columns(4)
    km1.metric(f"{sym_code} 最新 S 值（{target_info['zone_code']}）", f"{cur_s_val:+.2f}")
    km2.metric("近 3 年中位數 (P50)", f"{cur_p50:+.2f}")
    km3.metric("近 3 年 P5 / P15", f"{cur_p05:+.2f} / {float(target_info['p15']):+.2f}")
    km4.metric("近 3 年 P85 / P95", f"{float(target_info['p85']):+.2f} / {cur_p95:+.2f}")

    fig = make_subplots(
        rows=2, cols=1,
        shared_xaxes=True,
        row_heights=[0.56, 0.44],
        vertical_spacing=0.07,
        subplot_titles=(
            f"{sym_code} — 10-Year Weekly Price, Bi-weekly ±20% Step & 00865B (±5%)",
            f"{sym_code} — 過去十年每週 S 值走勢（近 3 年 156 週分位數七區 · Z7=70%）"
        )
    )

    shapes = []
    if len(q10y) > 1:
        seg_start = q10y.index[0]
        seg_val = q10y["t2x"].iloc[0]
        for i in range(1, len(q10y)):
            cur_val = q10y["t2x"].iloc[i]
            if abs(cur_val - seg_val) > 1e-6 or i == len(q10y) - 1:
                seg_end = q10y.index[i]
                if seg_val >= 0.70:
                    fill_c = "rgba(16, 185, 129, 0.14)"
                elif seg_val <= 0.30:
                    fill_c = "rgba(59, 130, 246, 0.18)"
                else:
                    fill_c = "rgba(245, 158, 11, 0.11)"
                shapes.append(dict(
                    type="rect", xref="x", yref="y domain",
                    x0=seg_start, x1=seg_end, y0=0, y1=1,
                    fillcolor=fill_c, line=dict(width=0), layer="below"
                ))
                seg_start = seg_end
                seg_val = cur_val

    hover_custom = np.stack([
        q10y["z20w"].map(lambda v: f"{v:+.2f}" if pd.notna(v) else "N/A"),
        q10y["z20m"].map(lambda v: f"{v:+.2f}" if pd.notna(v) else "N/A"),
        q10y["score"].map(lambda v: f"{v:+.2f}" if pd.notna(v) else "N/A"),
        q10y["zone_code"],
        q10y["t2x"].map(lambda v: f"原型 {(1-v)*100:.0f}% / 正二 {v*100:.0f}%"),
        q10y["bond_w"].map(lambda v: f"{v*100:.0f}%")
    ], axis=-1)

    fig.add_trace(
        go.Scatter(
            x=q10y.index, y=q10y["px"],
            mode="lines", name="Weekly Close (週收盤)",
            line=dict(color="#F8FAFC", width=2.1),
            customdata=hover_custom,
            hovertemplate=(
                "<b>%{x|%Y-%m-%d}</b><br>"
                "週收盤價: " + px_prefix + "%{y:.2f}<br>"
                "20週 Z值: %{customdata[0]} ｜ 20月 Z值: %{customdata[1]}<br>"
                "綜合積分 S: <b>%{customdata[2]}</b> (<b>%{customdata[3]}</b>)<br>"
                "正二水位: <b>%{customdata[4]}</b> ｜ 00865B 水位: <b>%{customdata[5]}</b>"
                "<extra></extra>"
            )
        ),
        row=1, col=1
    )
    fig.add_trace(
        go.Scatter(
            x=q10y.index, y=q10y["ma20w"],
            mode="lines", name="20W MA (20週均線)",
            line=dict(color="#94A3B8", width=1.2, dash="dash"),
            hovertemplate="20週均線: " + px_prefix + "%{y:.2f}<extra></extra>"
        ),
        row=1, col=1
    )

    up_turns = turns[turns["t2x"] > turns["prev_t2x"]]
    dn_turns = turns[turns["t2x"] < turns["prev_t2x"]]

    for label_grp, sub_t, m_col, m_sym in [
        ("調升正二 (+20%)", up_turns, "#22C55E", "triangle-up"),
        ("調降正二 (-20%)", dn_turns, "#EF4444", "triangle-down"),
    ]:
        if len(sub_t) > 0:
            t_custom = np.stack([
                sub_t["score"].map(lambda v: f"{v:+.2f}"),
                sub_t["zone_code"],
                sub_t["prev_t2x"].map(lambda v: f"{v*100:.0f}%"),
                sub_t["t2x"].map(lambda v: f"{v*100:.0f}%"),
                sub_t["ten_yr_ret"],
                sub_t["curr_yr_ann"],
            ], axis=-1)
            fig.add_trace(
                go.Scatter(
                    x=sub_t.index, y=sub_t["px"],
                    mode="markers", name=label_grp,
                    marker=dict(color=m_col, symbol=m_sym, size=9.5, line=dict(color="#FFFFFF", width=0.9)),
                    customdata=t_custom,
                    hovertemplate=(
                        "<b>【雙週正二轉折】%{x|%Y-%m-%d}</b><br>"
                        "轉折價: " + px_prefix + "%{y:.2f} ｜ S: %{customdata[0]} (%{customdata[1]})<br>"
                        "目標變化: <b>%{customdata[2]} → %{customdata[3]}</b><br>"
                        "十年累積(250萬起): %{customdata[4]} ｜ 年化: %{customdata[5]}"
                        "<extra></extra>"
                    )
                ),
                row=1, col=1
            )

    b_harvest = q10y[q10y["bond_act"] == "HARVEST_5"]
    b_buy2x = q10y[q10y["bond_act"] == "BUY_2X_5"]

    if len(b_harvest) > 0:
        fig.add_trace(
            go.Scatter(
                x=b_harvest.index, y=b_harvest["px"],
                mode="markers", name="00865B 收割 (+5%入債)",
                marker=dict(color="#3B82F6", symbol="diamond", size=8.5, line=dict(color="#FFFFFF", width=0.9)),
                customdata=b_harvest["bond_w"].map(lambda v: f"{v*100:.0f}%"),
                hovertemplate=(
                    "<b>【雙週 00865B 收割 +5%】%{x|%Y-%m-%d}</b><br>"
                    "當週股價: " + px_prefix + "%{y:.2f} ｜ 短債水位升至 <b>%{customdata}</b>"
                    "<extra></extra>"
                )
            ),
            row=1, col=1
        )

    if len(b_buy2x) > 0:
        fig.add_trace(
            go.Scatter(
                x=b_buy2x.index, y=b_buy2x["px"],
                mode="markers", name="00865B 賣債買正二 (-5%轉正二)",
                marker=dict(color="#FACC15", symbol="diamond", size=8.5, line=dict(color="#0F172A", width=0.9)),
                customdata=b_buy2x["bond_w"].map(lambda v: f"{v*100:.0f}%"),
                hovertemplate=(
                    "<b>【雙週 00865B 賣債買正二 -5%】%{x|%Y-%m-%d}</b><br>"
                    "當週股價: " + px_prefix + "%{y:.2f} ｜ 短債水位降至 <b>%{customdata}</b>"
                    "<extra></extra>"
                )
            ),
            row=1, col=1
        )

    fig.add_trace(
        go.Scatter(
            x=q10y.index, y=q10y["score"],
            mode="lines", name="每週綜合積分 S",
            line=dict(color="#38BDF8", width=2.1),
            hovertemplate="<b>%{x|%Y-%m-%d}</b><br>每週 S 值: <b>%{y:+.2f}</b><extra></extra>"
        ),
        row=2, col=1
    )
    fig.add_trace(
        go.Scatter(
            x=q10y.index, y=q10y["p50"],
            mode="lines", name="近3年中位數 (P50)",
            line=dict(color="#FBBF24", width=1.5, dash="solid"),
            hovertemplate="P50 中位數: %{y:+.2f}<extra></extra>"
        ),
        row=2, col=1
    )

    pct_lines = [
        ("p95", "P95 (Z6/Z7界)", "#FB7185", "dash", 1.3),
        ("p85", "P85 (Z5/Z6界)", "#F97316", "dot",  1.1),
        ("p65", "P65 (Z4/Z5界)", "#A3E635", "dot",  1.0),
        ("p35", "P35 (Z3/Z4界)", "#2DD4BF", "dot",  1.0),
        ("p15", "P15 (Z2/Z3界)", "#60A5FA", "dot",  1.1),
        ("p05", "P05 (Z1/Z2界)", "#34D399", "dash", 1.3),
    ]
    for col_p, p_lbl, p_col, p_dash, p_w in pct_lines:
        fig.add_trace(
            go.Scatter(
                x=q10y.index, y=q10y[col_p],
                mode="lines", name=p_lbl,
                line=dict(color=p_col, width=p_w, dash=p_dash),
                hovertemplate=f"{p_lbl}: %{{y:+.2f}}<extra></extra>"
            ),
            row=2, col=1
        )

    end_dt = q10y.index[-1]
    if zoom_range == "近 5 年走勢":
        start_dt = end_dt - pd.Timedelta(days=365 * 5)
    elif zoom_range == "近 3 年走勢":
        start_dt = end_dt - pd.Timedelta(days=365 * 3)
    elif zoom_range == "近 1 年走勢":
        start_dt = end_dt - pd.Timedelta(days=365)
    else:
        start_dt = q10y.index[0]

    fig.update_layout(
        paper_bgcolor="#111827",
        plot_bgcolor="#0F172A",
        font=dict(color="#CBD5E1"),
        height=740,
        margin=dict(l=50, r=20, t=88, b=35),
        shapes=shapes,
        hovermode="x unified",
        legend=dict(
            orientation="h", yanchor="bottom", y=1.03, xanchor="center", x=0.5,
            bgcolor="rgba(30,41,59,0.85)", font=dict(size=10)
        ),
        xaxis2=dict(
            range=[start_dt, end_dt],
            gridcolor="rgba(51,65,85,0.5)",
            rangeslider=dict(visible=True, thickness=0.06, bgcolor="#1E293B"),
            type="date"
        ),
        yaxis=dict(
            title=f"Price ({ccy})",
            gridcolor="rgba(51,65,85,0.5)",
            fixedrange=False
        ),
        yaxis2=dict(
            title="S 值 / 3年分位數七區",
            gridcolor="rgba(51,65,85,0.5)",
            zeroline=True,
            zerolinecolor="rgba(148,163,184,0.45)",
            fixedrange=False
        )
    )

    st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": True, "displayModeBar": True})

    if len(turns) > 0:
        turns_sorted = turns.sort_index(ascending=False)
        rows_disp = []
        for dt, r in turns_sorted.iterrows():
            delta_pct = (r["t2x"] - r["prev_t2x"]) * 100.0
            prev_lbl = f"{r['prev_t2x']*100:.0f}% 2x"
            curr_lbl = f"{r['t2x']*100:.0f}% 2x"
            if delta_pct < 0:
                action_hint = f"減碼正二 {abs(delta_pct):.0f}% → 轉入原型（{r['zone_code']}目標 {r['raw_t2x']*100:.0f}% 2x）"
            else:
                action_hint = f"加碼正二 {delta_pct:.0f}% ← 原型轉入（{r['zone_code']}目標 {r['raw_t2x']*100:.0f}% 2x）"

            rows_disp.append({
                "轉折日期": dt.strftime("%Y-%m-%d"),
                "週收盤價": f"{px_prefix}{r['px']:.2f}",
                "綜合積分 S": f"{r['score']:+.2f}",
                "所屬七區": r["zone_code"],
                "P5 ~ P95 通道": f"{r['p05']:+.2f} ~ {r['p95']:+.2f}",
                "雙週目標變化 (±20%)": f"{prev_lbl} → {curr_lbl}",
                "十年累積報酬": r["ten_yr_ret"],
                "對應操作方向": action_hint,
            })
        st.dataframe(pd.DataFrame(rows_disp), use_container_width=True, hide_index=True)
        st.caption(f"註：以十年圖第一天（{q10y.index[0].strftime('%Y-%m-%d')}，收盤價 {px_prefix}{q10y['px'].iloc[0]:.2f}）投入 250 萬為起點計算至各轉折點；下方子圖呈現近 3 年（156 週）分位數七區邊界（Z7=70%）。")
    else:
        st.info("近十年內未發生目標切換。")

st.caption("🛡️ 紀律提醒：生活緊急預備金與投資／槓桿資金獨立切分；照條件執行、不猜高低點，調完就安心蓋牌過生活。")
