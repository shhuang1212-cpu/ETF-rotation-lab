import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# ==========================================
# 1. 頁面設定
# ==========================================
st.set_page_config(
    page_title="ETF 動態存股與輪動回測儀表板 (十年版)",
    page_icon="📈",
    layout="wide"
)

st.title("📈 動態存股與正二／短債輪動策略儀表板（十年回測版）")
st.caption("綜合積分 S = 0.65 × Z(20週) + 0.35 × Z(20月)｜每週四檢視｜內建 ETF 分割斷層自動修復與台美 40% 跨池再平衡")

TICKERS = {
    "tw_1x":   "0050.TW",
    "tw_2x":   "00685L.TW",
    "us_1x":   "00662.TW",
    "us_2x":   "00670L.TW",
    "bond":    "00865B.TW",
    "qqq":     "QQQ",
    # 上市前無縫回補用代理標的
    "p_tw_2x": "00631L.TW",
    "p_us_2x": "QLD",
    "p_bond":  "SHV"
}

# ==========================================
# 2. 側邊欄參數設定
# ==========================================
with st.sidebar:
    st.header("⚙️ 回測基本設定")
    start_date = st.date_input("回測起始日 (預設十年)", pd.to_datetime("2016-12-01"))
    end_date = st.date_input("回測結束日", pd.to_datetime("2026-12-05"))
    initial_capital = st.number_input("初始本金 (TWD)", min_value=100_000, value=1_000_000, step=100_000)
    fee_rate = st.number_input("手續費率 (%)", min_value=0.0, max_value=0.5, value=0.05, step=0.01) / 100
    tax_rate = st.number_input("賣出證交稅率 (%)", min_value=0.0, max_value=0.5, value=0.10, step=0.01) / 100

    st.divider()
    st.header("🎛️ 新版優化策略參數")

    enable_pool_cap = st.checkbox(
        "啟用台美 40% 上限跨池再平衡", value=True,
        help="當台股或美股核心池（原型+正二）佔總資產超過 45% 時，自動將 5% 獲利轉往另一池原型，維持台40%/美40%均衡。"
    )

    st.subheader("1. 雙週四：原型 ↔ 正二緩衝帶")
    opt_delev = st.slider("高檔降槓桿 (>20W MA) S ≥", 1.0, 2.5, 1.80, 0.05)
    opt_relev = st.slider("中低檔加槓桿 (<20W MA) S ≤", -0.5, 1.0, 0.20, 0.05)

    st.subheader("2. 每週四：短債 ↔ 正二門檻")
    opt_harvest_tw = st.slider("台股高檔收割入短債 S ≥", 1.5, 3.0, 2.20, 0.05)
    opt_harvest_us = st.slider("美股高檔收割入短債 S ≥", 1.5, 3.0, 2.00, 0.05)
    opt_rescue1 = st.slider("一階賣債抄底 (留10%債) S ≤", -2.0, -0.5, -1.20, 0.05)
    opt_rescue2 = st.slider("二階賣債抄底 (留5%債) S ≤", -3.0, -1.0, -1.80, 0.05)

    st.subheader("3. 每月最後一週：新資金存股門檻")
    dca_bond_th = st.slider("轉存短債 S >", 0.8, 2.5, 1.20, 0.05)
    dca_1x_th = st.slider("存原型下緣 S >", 0.0, 1.2, 0.50, 0.05)
    dca_2x_low = st.slider("存2萬正二下緣 S >", -1.5, 0.0, -0.80, 0.05)
    dca_2x_disc = st.slider("存2萬正二需低於20W MA (%)", 0, 15, 5, 1) / 100.0
    dca_boost_th = st.slider("加碼3萬正二 S ≤", -2.0, -0.5, -0.90, 0.05)
    dca_boost_disc = st.slider("加碼3萬正二需低於20W MA (%)", 0, 20, 10, 1) / 100.0

# ==========================================
# 3. 資料下載、分割斷層修復、十年無縫回補與指標計算
# ==========================================
def fix_split_anomaly(series, drop_threshold=-0.45):
    """偵測並自動修復 Yahoo Finance 未還原的 ETF 分割斷層 (如 00662 1拆5、0050 1拆4)"""
    s = series.dropna().copy()
    if len(s) < 2:
        return s
    rets = s.pct_change()
    anomaly_dates = rets[rets < drop_threshold].index
    for dt in anomaly_dates:
        loc = s.index.get_loc(dt)
        if loc > 0:
            prev_p = s.iloc[loc - 1]
            curr_p = s.iloc[loc]
            if curr_p > 0:
                # 估算最接近的整數分割倍數 (例如 4 或 5)
                ratio = round(prev_p / curr_p)
                if ratio >= 2:
                    s.iloc[:loc] = s.iloc[:loc] / ratio
    return s

def backfill_series(target_s, proxy_s):
    """以 proxy_s 的日報酬率，從 target_s 第一個有效日往前無縫倒推歷史價格"""
    target_clean = target_s.dropna()
    proxy_clean = proxy_s.dropna()
    if target_clean.empty or proxy_clean.empty:
        return target_s

    first_valid = target_clean.first_valid_index()
    pre_dates = proxy_clean.index[proxy_clean.index < first_valid]
    if len(pre_dates) == 0:
        return target_clean

    combined_idx = pre_dates.append(pd.Index([first_valid]))
    proxy_ret = proxy_clean.pct_change().reindex(combined_idx).fillna(0)

    prices = pd.Series(index=combined_idx, dtype=float)
    prices.iloc[-1] = target_clean.loc[first_valid]
    for k in range(len(combined_idx) - 2, -1, -1):
        r_next = proxy_ret.iloc[k + 1]
        prices.iloc[k] = prices.iloc[k + 1] / (1 + r_next) if (1 + r_next) != 0 else prices.iloc[k + 1]

    return pd.concat([prices.iloc[:-1], target_clean])

@st.cache_data(ttl=3600)
def fetch_and_prepare_data(start_str, end_str):
    fetch_start = (pd.to_datetime(start_str) - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
    raw = {}
    for k, ticker in TICKERS.items():
        df = yf.download(ticker, start=fetch_start, end=end_str, auto_adjust=True, progress=False)
        if df.empty:
            continue
        if isinstance(df.columns, pd.MultiIndex):
            df = df.droplevel(1, axis=1)
        # 先自動修復任何未還原的分割斷層
        raw[k] = fix_split_anomaly(df["Close"].dropna())

    if "tw_2x" in raw and "p_tw_2x" in raw:
        raw["tw_2x"] = backfill_series(raw["tw_2x"], raw["p_tw_2x"])
    if "us_1x" in raw and "qqq" in raw:
        raw["us_1x"] = backfill_series(raw["us_1x"], raw["qqq"])
    if "us_2x" in raw and "p_us_2x" in raw:
        raw["us_2x"] = backfill_series(raw["us_2x"], raw["p_us_2x"])
    if "bond" in raw and "p_bond" in raw:
        raw["bond"] = backfill_series(raw["bond"], raw["p_bond"])

    core_keys = ["tw_1x", "tw_2x", "us_1x", "us_2x", "bond", "qqq"]
    daily_df = pd.DataFrame({k: raw[k] for k in core_keys if k in raw}).ffill().dropna()

    tw_daily_ret = daily_df["tw_1x"].pct_change().abs()
    tw_anomaly_lock = (tw_daily_ret > 0.15).rolling(60).max().fillna(0).astype(bool)

    # 每週四 (W-THU) 檢視與執行
    weekly = daily_df.resample("W-THU").last().dropna()
    weekly["tw_lock"] = tw_anomaly_lock.resample("W-THU").last().reindex(weekly.index).fillna(False)

    def calc_indicators(series_daily, series_weekly, prefix):
        ma20w = series_weekly.rolling(20).mean()
        sd20w = series_weekly.rolling(20).std()
        z20w = (series_weekly - ma20w) / sd20w

        monthly = series_daily.resample("ME").last()
        ma20m = monthly.rolling(20).mean()
        sd20m = monthly.rolling(20).std()
        z20m = ((monthly - ma20m) / sd20m).shift(1)
        z20m_w = z20m.reindex(series_weekly.index, method="ffill")

        s_score = (0.65 * z20w + 0.35 * z20m_w).clip(-3.5, 3.5)

        weekly[f"{prefix}_ma20w"] = ma20w
        weekly[f"{prefix}_sd20w"] = sd20w
        weekly[f"{prefix}_S"] = s_score

    calc_indicators(daily_df["tw_1x"], weekly["tw_1x"], "tw")
    calc_indicators(daily_df["qqq"], weekly["qqq"], "us")

    weekly["is_month_end"] = (weekly.index + pd.Timedelta(days=7)).month != weekly.index.month
    return weekly.loc[start_str:].dropna()

# ==========================================
# 4. 回測引擎 (含台美 40% 上限跨池再平衡)
# ==========================================
def run_backtest(df, mode="optimized", params=None):
    p0 = df.iloc[0]
    if mode == "baseline_1x":
        weights = {"tw_1x": 0.50, "tw_2x": 0.0, "us_1x": 0.50, "us_2x": 0.0, "bond": 0.0}
    elif mode == "baseline_2x":
        weights = {"tw_1x": 0.0, "tw_2x": 0.50, "us_1x": 0.0, "us_2x": 0.50, "bond": 0.0}
    else:
        weights = {"tw_1x": 0.20, "tw_2x": 0.20, "us_1x": 0.20, "us_2x": 0.20, "bond": 0.20}

    shares = {k: (initial_capital * w) / p0[k] for k, w in weights.items()}
    total_invested = initial_capital
    trade_count = 0
    history = []

    def buy_asset(asset, amount, price):
        nonlocal trade_count
        if amount <= 0:
            return
        shares[asset] += (amount * (1 - fee_rate)) / price
        trade_count += 1

    def swap_asset(src, dst, dollar_amount, p_src, p_dst):
        nonlocal trade_count
        max_avail = shares[src] * p_src
        actual_sell = min(dollar_amount, max_avail)
        if actual_sell < 1000:
            return False
        shares[src] -= actual_sell / p_src
        proceeds = actual_sell * (1 - fee_rate - tax_rate)
        shares[dst] += (proceeds * (1 - fee_rate)) / p_dst
        trade_count += 2
        return True

    for i, (date, row) in enumerate(df.iterrows()):
        ev = {
            "tw_up": False, "tw_down": False, "tw_harvest": False, "tw_rescue": False,
            "us_up": False, "us_down": False, "us_harvest": False, "us_rescue": False,
            "tw_dca_bond": False, "tw_dca_1x": False, "tw_dca_2x": False, "tw_dca_boost": False,
            "us_dca_bond": False, "us_dca_1x": False, "us_dca_2x": False, "us_dca_boost": False,
        }

        # --- 模組 A：每月最後一週存股 ---
        if row["is_month_end"]:
            if mode == "baseline_1x":
                buy_asset("tw_1x", 20_000, row["tw_1x"])
                buy_asset("us_1x", 20_000, row["us_1x"])
                total_invested += 40_000

            elif mode == "baseline_2x":
                buy_asset("tw_2x", 20_000, row["tw_2x"])
                buy_asset("us_2x", 20_000, row["us_2x"])
                total_invested += 40_000

            elif mode == "optimized":
                for prefix, a1, a2, p_ref in [("tw", "tw_1x", "tw_2x", row["tw_1x"]),
                                              ("us", "us_1x", "us_2x", row["qqq"])]:
                    s = row[f"{prefix}_S"]
                    mu = row[f"{prefix}_ma20w"]

                    if s > params["dca_bond"]:
                        buy_asset("bond", 20_000, row["bond"]); total_invested += 20_000
                        ev[f"{prefix}_dca_bond"] = True
                    elif params["dca_1x"] < s <= params["dca_bond"]:
                        buy_asset(a1, 20_000, row[a1]); total_invested += 20_000
                        ev[f"{prefix}_dca_1x"] = True
                    elif s <= params["dca_boost"] and p_ref < mu * (1 - params["dca_boost_disc"]):
                        buy_asset(a2, 30_000, row[a2]); total_invested += 30_000
                        ev[f"{prefix}_dca_boost"] = True
                    elif s <= params["dca_1x"] and p_ref < mu * (1 - params["dca_2x_disc"]):
                        buy_asset(a2, 20_000, row[a2]); total_invested += 20_000
                        ev[f"{prefix}_dca_2x"] = True
                    else:
                        buy_asset(a1, 20_000, row[a1]); total_invested += 20_000
                        ev[f"{prefix}_dca_1x"] = True

        # --- 模組 B & C：優化策略動態換倉、跨池上限再平衡與短債避震 ---
        if mode == "optimized":
            val = {k: shares[k] * row[k] for k in shares}
            total_eq = sum(val.values())

            # 隔週星期四：原型 <-> 正二轉換 + 台美 40% 上限跨池再平衡
            if i % 2 == 0:
                for prefix, a1, a2, p_ref in [("tw", "tw_1x", "tw_2x", row["tw_1x"]),
                                              ("us", "us_1x", "us_2x", row["qqq"])]:
                    if prefix == "tw" and row["tw_lock"]:
                        continue
                    s = row[f"{prefix}_S"]
                    mu = row[f"{prefix}_ma20w"]
                    step = total_eq * 0.05
                    if s >= params["delev"] and p_ref > mu:
                        avail = max(0, val[a2] - total_eq * 0.10)
                        if swap_asset(a2, a1, min(step, avail), row[a2], row[a1]):
                            ev[f"{prefix}_down"] = True
                    elif s <= params["relev"] and p_ref < mu:
                        avail = max(0, val[a1] - total_eq * 0.10)
                        if swap_asset(a1, a2, min(step, avail), row[a1], row[a2]):
                            ev[f"{prefix}_up"] = True

                # 跨池 40% 上限控管 (容忍帶 +5%，超過 45% 時將 5% 原型轉往另一池原型)
                if params.get("enable_pool_cap", True):
                    val = {k: shares[k] * row[k] for k in shares}
                    total_eq = sum(val.values())
                    tw_pool_w = (val["tw_1x"] + val["tw_2x"]) / total_eq
                    us_pool_w = (val["us_1x"] + val["us_2x"]) / total_eq

                    if tw_pool_w > 0.45 and not row["tw_lock"]:
                        excess = min(total_eq * 0.05, max(0, val["tw_1x"] - total_eq * 0.10))
                        swap_asset("tw_1x", "us_1x", excess, row["tw_1x"], row["us_1x"])
                    elif us_pool_w > 0.45:
                        excess = min(total_eq * 0.05, max(0, val["us_1x"] - total_eq * 0.10))
                        swap_asset("us_1x", "tw_1x", excess, row["us_1x"], row["tw_1x"])

            # 每週星期四：短債 <-> 正二轉換
            val = {k: shares[k] * row[k] for k in shares}
            total_eq = sum(val.values())
            bond_w = val["bond"] / total_eq

            for prefix, a2, harv_th in [("tw", "tw_2x", params["harvest_tw"]),
                                        ("us", "us_2x", params["harvest_us"])]:
                if prefix == "tw" and row["tw_lock"]:
                    continue
                if row[f"{prefix}_S"] >= harv_th and bond_w < 0.20:
                    harvest = min(total_eq * 0.05, val[a2] * 0.25, (0.20 - bond_w) * total_eq)
                    if swap_asset(a2, "bond", harvest, row[a2], row["bond"]):
                        ev[f"{prefix}_harvest"] = True
                    val = {k: shares[k] * row[k] for k in shares}
                    bond_w = val["bond"] / sum(val.values())

            triggers_t1 = [(p, a2) for p, a2 in [("tw", "tw_2x"), ("us", "us_2x")] if row[f"{p}_S"] <= params["rescue1"]]
            triggers_t2 = [(p, a2) for p, a2 in [("tw", "tw_2x"), ("us", "us_2x")] if row[f"{p}_S"] <= params["rescue2"]]

            if triggers_t2 and bond_w > 0.05:
                deploy = min(total_eq * 0.05, (bond_w - 0.05) * total_eq)
                for p, a2 in triggers_t2:
                    if swap_asset("bond", a2, deploy / len(triggers_t2), row["bond"], row[a2]):
                        ev[f"{p}_rescue"] = True
            elif triggers_t1 and bond_w > 0.10:
                deploy = min(total_eq * 0.05, (bond_w - 0.10) * total_eq)
                for p, a2 in triggers_t1:
                    if swap_asset("bond", a2, deploy / len(triggers_t1), row["bond"], row[a2]):
                        ev[f"{p}_rescue"] = True

        final_val = {k: shares[k] * row[k] for k in shares}
        final_eq = sum(final_val.values())
        rec = {
            "Date": date,
            "Equity": final_eq,
            "Invested": total_invested,
            "w_tw_1x": final_val["tw_1x"] / final_eq,
            "w_tw_2x": final_val["tw_2x"] / final_eq,
            "w_us_1x": final_val["us_1x"] / final_eq,
            "w_us_2x": final_val["us_2x"] / final_eq,
            "w_bond":  final_val["bond"]  / final_eq,
            "v_tw_1x": final_val["tw_1x"],
            "v_tw_2x": final_val["tw_2x"],
            "v_us_1x": final_val["us_1x"],
            "v_us_2x": final_val["us_2x"],
            "v_bond":  final_val["bond"],
        }
        rec.update(ev)
        history.append(rec)

    res_df = pd.DataFrame(history).set_index("Date")
    res_df["Drawdown"] = (res_df["Equity"] - res_df["Equity"].cummax()) / res_df["Equity"].cummax()
    return res_df, trade_count

def calc_metrics(res_df, trade_count, name):
    ret_series = res_df["Equity"].pct_change().dropna()
    mdd = res_df["Drawdown"].min()
    total_roi = (res_df["Equity"].iloc[-1] / res_df["Invested"].iloc[-1]) - 1
    ann_vol = ret_series.std() * np.sqrt(52)
    sharpe = (ret_series.mean() * 52) / ann_vol if ann_vol > 0 else 0

    return {
        "策略名稱": name,
        "總投入本金 (萬)": round(res_df["Invested"].iloc[-1] / 10000, 1),
        "期末總資產 (萬)": round(res_df["Equity"].iloc[-1] / 10000, 1),
        "累積報酬率 (%)": round(total_roi * 100, 2),
        "最大回撤 MDD (%)": round(mdd * 100, 2),
        "年化波動率 (%)": round(ann_vol * 100, 2),
        "夏普值 (Sharpe)": round(sharpe, 2),
        "總交易次數": trade_count
    }

# ==========================================
# 5. 專屬雙子圖繪製函式
# ==========================================
def plot_signal_chart(df_price, df_events, prefix, title_symbol, price_col, y_title, params, view_mode="周_ETF轉換策略"):
    s_col = f"{prefix}_S"
    ma_col = f"{prefix}_ma20w"
    harv_th = params["harvest_tw"] if prefix == "tw" else params["harvest_us"]

    if view_mode == "周_ETF轉換策略":
        top_title = f"{title_symbol} — 10-Year Weekly Price & 周_ETF轉換策略（隔週四 ±5% & 00865B 避震）"
        bot_title = f"{title_symbol} — 過去十年每週四 S 值走勢（收割 +{harv_th:.2f} / 降槓桿 +{params['delev']:.2f} / 加槓桿 +{params['relev']:.2f} / 抄底 {params['rescue1']:.2f} & {params['rescue2']:.2f}）"
    else:
        top_title = f"{title_symbol} — 10-Year Weekly Price & 月_存股策略（每月最後一週新資金買入點）"
        bot_title = f"{title_symbol} — 過去十年每週四 S 值走勢（轉存短債 > +{params['dca_bond']:.2f} / 存原型 > +{params['dca_1x']:.2f} / 加碼3萬正二 ≤ {params['dca_boost']:.2f}）"

    fig = make_subplots(
        rows=2, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.09,
        row_heights=[0.66, 0.34],
        subplot_titles=(top_title, bot_title)
    )

    regimes = np.where(
        df_price[s_col] >= params["relev"], "bull",
        np.where(df_price[s_col] <= params["rescue1"], "deep_bear", "neutral")
    )
    color_map = {
        "bull": "rgba(16, 185, 129, 0.07)",
        "neutral": "rgba(100, 116, 139, 0.08)",
        "deep_bear": "rgba(59, 130, 246, 0.16)"
    }
    dates = df_price.index
    start_idx = 0
    for idx in range(1, len(dates)):
        if regimes[idx] != regimes[start_idx] or idx == len(dates) - 1:
            fig.add_vrect(
                x0=dates[start_idx], x1=dates[idx],
                fillcolor=color_map[regimes[start_idx]],
                layer="below", line_width=0, row=1, col=1
            )
            start_idx = idx

    fig.add_trace(go.Scatter(
        x=dates, y=df_price[price_col],
        name="Weekly Close (週四收盤)",
        line=dict(color="#f8fafc", width=1.8)
    ), row=1, col=1)

    fig.add_trace(go.Scatter(
        x=dates, y=df_price[ma_col],
        name="20W MA (20週均線)",
        line=dict(color="#94a3b8", width=1.2, dash="dash")
    ), row=1, col=1)

    if view_mode == "周_ETF轉換策略":
        up_mask = df_events[f"{prefix}_up"]
        down_mask = df_events[f"{prefix}_down"]
        harv_mask = df_events[f"{prefix}_harvest"]
        resc_mask = df_events[f"{prefix}_rescue"]

        fig.add_trace(go.Scatter(
            x=dates[up_mask], y=df_price.loc[up_mask, price_col],
            mode="markers", name="提升正二 (+5%)",
            marker=dict(symbol="triangle-up", size=10, color="#4ade80", line=dict(color="#ffffff", width=0.8))
        ), row=1, col=1)

        fig.add_trace(go.Scatter(
            x=dates[down_mask], y=df_price.loc[down_mask, price_col],
            mode="markers", name="調降正二 (-5%)",
            marker=dict(symbol="triangle-down", size=10, color="#f87171", line=dict(color="#ffffff", width=0.8))
        ), row=1, col=1)

        fig.add_trace(go.Scatter(
            x=dates[harv_mask], y=df_price.loc[harv_mask, price_col],
            mode="markers", name="00865B 收割 (+5%入債)",
            marker=dict(symbol="diamond", size=9, color="#60a5fa", line=dict(color="#ffffff", width=0.8))
        ), row=1, col=1)

        fig.add_trace(go.Scatter(
            x=dates[resc_mask], y=df_price.loc[resc_mask, price_col],
            mode="markers", name="00865B 賣債買正二 (-5%轉正二)",
            marker=dict(symbol="diamond", size=9, color="#facc15", line=dict(color="#0f172a", width=0.8))
        ), row=1, col=1)

        fig.add_hline(y=harv_th,           line_dash="dash", line_color="#f43f5e", line_width=1.2, row=2, col=1)
        fig.add_hline(y=params["delev"],   line_dash="dot",  line_color="#fb923c", line_width=1.0, row=2, col=1)
        fig.add_hline(y=params["relev"],   line_dash="dot",  line_color="#34d399", line_width=1.0, row=2, col=1)
        fig.add_hline(y=params["rescue1"], line_dash="dash", line_color="#eab308", line_width=1.1, row=2, col=1)
        fig.add_hline(y=params["rescue2"], line_dash="dash", line_color="#3b82f6", line_width=1.2, row=2, col=1)

    else:
        dca_1x_mask = df_events[f"{prefix}_dca_1x"]
        dca_2x_mask = df_events[f"{prefix}_dca_2x"]
        dca_bond_mask = df_events[f"{prefix}_dca_bond"]
        dca_boost_mask = df_events[f"{prefix}_dca_boost"]

        fig.add_trace(go.Scatter(
            x=dates[dca_1x_mask], y=df_price.loc[dca_1x_mask, price_col],
            mode="markers", name="月存 2萬原型",
            marker=dict(symbol="circle-open", size=8, color="#cbd5e1", line=dict(width=1.8))
        ), row=1, col=1)

        fig.add_trace(go.Scatter(
            x=dates[dca_2x_mask], y=df_price.loc[dca_2x_mask, price_col],
            mode="markers", name="月存 2萬正二",
            marker=dict(symbol="circle", size=7, color="#2dd4bf")
        ), row=1, col=1)

        fig.add_trace(go.Scatter(
            x=dates[dca_bond_mask], y=df_price.loc[dca_bond_mask, price_col],
            mode="markers", name="月存 2萬短債",
            marker=dict(symbol="square", size=7, color="#93c5fd")
        ), row=1, col=1)

        fig.add_trace(go.Scatter(
            x=dates[dca_boost_mask], y=df_price.loc[dca_boost_mask, price_col],
            mode="markers", name="★ 加碼存 3萬正二",
            marker=dict(symbol="star", size=14, color="#f97316", line=dict(color="#ffffff", width=0.8))
        ), row=1, col=1)

        fig.add_hline(y=params["dca_bond"],  line_dash="dash", line_color="#93c5fd", line_width=1.2, row=2, col=1)
        fig.add_hline(y=params["dca_1x"],    line_dash="dot",  line_color="#cbd5e1", line_width=1.1, row=2, col=1)
        fig.add_hline(y=params["dca_boost"], line_dash="dash", line_color="#f97316", line_width=1.3, row=2, col=1)

    fig.add_trace(go.Scatter(
        x=dates, y=df_price[s_col],
        name="每週綜合積分 S",
        line=dict(color="#60a5fa", width=1.6)
    ), row=2, col=1)

    fig.update_layout(
        height=690,
        template="plotly_dark",
        paper_bgcolor="#0f172a",
        plot_bgcolor="#111827",
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="bottom", y=1.05,
            xanchor="center", x=0.5,
            bgcolor="rgba(15, 23, 42, 0.85)",
            bordercolor="rgba(148, 163, 184, 0.2)",
            borderwidth=1,
            font=dict(size=11)
        ),
        margin=dict(l=50, r=30, t=95, b=40)
    )
    fig.update_yaxes(title_text=y_title, gridcolor="rgba(148, 163, 184, 0.12)", row=1, col=1)
    fig.update_yaxes(title_text="S 值", gridcolor="rgba(148, 163, 184, 0.12)", row=2, col=1)
    fig.update_xaxes(gridcolor="rgba(148, 163, 184, 0.08)")
    return fig

# ==========================================
# 6. 主程式執行與視覺化呈現
# ==========================================
with st.spinner("正在下載過去十年市場資料並執行回測..."):
    data = fetch_and_prepare_data(start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"))

if data.empty:
    st.error("無法取得指定區間的資料，請確認日期範圍或網路連線。")
    st.stop()

opt_params = {
    "enable_pool_cap": enable_pool_cap,
    "delev": opt_delev, "relev": opt_relev,
    "harvest_tw": opt_harvest_tw, "harvest_us": opt_harvest_us,
    "rescue1": opt_rescue1, "rescue2": opt_rescue2,
    "dca_bond": dca_bond_th, "dca_1x": dca_1x_th,
    "dca_2x_low": dca_2x_low, "dca_2x_disc": dca_2x_disc,
    "dca_boost": dca_boost_th, "dca_boost_disc": dca_boost_disc
}

res_1x,  tc_1x  = run_backtest(data, "baseline_1x")
res_2x,  tc_2x  = run_backtest(data, "baseline_2x")
res_opt, tc_opt = run_backtest(data, "optimized", opt_params)

# --- 最新訊號看板 ---
latest = data.iloc[-1]
latest_date = data.index[-1].strftime("%Y-%m-%d")
is_me_text = "📅 本週為月底存股週" if latest["is_month_end"] else "⏳ 非月底存股週（僅檢視週四換倉）"

def get_signal_text(s, p_ref, mu, harv_th):
    if s >= harv_th:
        return f"🔴 極高檔 (S ≥ +{harv_th:.2f})：收割正二入短債 / 月存改買短債"
    elif s >= opt_delev and p_ref > mu:
        return f"🟠 高檔降槓桿 (S ≥ +{opt_delev:.2f} 且 > 20W MA)：隔週四轉 5% 正二回原型"
    elif s <= opt_rescue2:
        return f"🔵 極低檔二階 (S ≤ {opt_rescue2:.2f})：賣短債(留5%)抄底正二"
    elif s <= opt_rescue1:
        return f"🔵 低檔一階 (S ≤ {opt_rescue1:.2f})：賣短債(留10%)抄底正二"
    elif s <= opt_relev and p_ref < mu:
        return f"🟢 中低檔加槓桿 (S ≤ +{opt_relev:.2f} 且 < 20W MA)：隔週四轉 5% 原型進正二"
    else:
        return "⚪ 緩衝觀望區：維持現有部位（不換倉）"

st.subheader(f"📡 最新週四位階訊號（資料日期：{latest_date}｜{is_me_text}）")
c1, c2 = st.columns(2)
with c1:
    diff_tw = (latest["tw_1x"] / latest["tw_ma20w"] - 1) * 100
    st.metric("台股核心池 (0050) 綜合積分 S", f"{latest['tw_S']:+.2f}", f"距 20W MA {diff_tw:+.1f}%")
    st.info(get_signal_text(latest["tw_S"], latest["tw_1x"], latest["tw_ma20w"], opt_harvest_tw))
with c2:
    diff_us = (latest["qqq"] / latest["us_ma20w"] - 1) * 100
    st.metric("美股核心池 (QQQ/00662) 綜合積分 S", f"{latest['us_S']:+.2f}", f"距 20W MA {diff_us:+.1f}%")
    st.info(get_signal_text(latest["us_S"], latest["qqq"], latest["us_ma20w"], opt_harvest_us))

# --- 績效總表 ---
st.subheader(f"📊 三組策略回測績效比較（{data.index[0].strftime('%Y-%m-%d')} ~ {latest_date}）")
summary_df = pd.DataFrame([
    calc_metrics(res_1x,  tc_1x,  "0050+00662"),
    calc_metrics(res_2x,  tc_2x,  "00685L + 00670L"),
    calc_metrics(res_opt, tc_opt, "優化策略")
])
st.dataframe(summary_df, use_container_width=True, hide_index=True)

# --- 圖表分頁 ---
tab_tw, tab_us, tab_perf, tab_val = st.tabs([
    "🇹🇼 0050.TW 週股價與執行訊號",
    "🇺🇸 QQQ 週股價與執行訊號",
    "📈 淨值、回撤與動態配置整合圖",
    "💰 優化策略淨值配置"
])

with tab_tw:
    tw_view = st.radio(
        "選擇圖表顯示模式：",
        ["周_ETF轉換策略", "月_存股策略"],
        horizontal=True,
        key="tw_view_radio"
    )
    fig_tw = plot_signal_chart(data, res_opt, "tw", "0050.TW", "tw_1x", "Price (TWD)", opt_params, view_mode=tw_view)
    st.plotly_chart(fig_tw, use_container_width=True)

with tab_us:
    us_view = st.radio(
        "選擇圖表顯示模式：",
        ["周_ETF轉換策略", "月_存股策略"],
        horizontal=True,
        key="us_view_radio"
    )
    fig_us = plot_signal_chart(data, res_opt, "us", "QQQ", "qqq", "Price (USD)", opt_params, view_mode=us_view)
    st.plotly_chart(fig_us, use_container_width=True)

with tab_perf:
    fig_comb = make_subplots(
        rows=3, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.06,
        row_heights=[0.46, 0.22, 0.32],
        subplot_titles=(
            "總資產淨值曲線 (萬元 TWD)",
            "歷史回撤幅度 MDD (%)",
            "優化策略動態資產配置佔比 (%)"
        )
    )

    fig_comb.add_trace(go.Scatter(
        x=res_1x.index, y=res_1x["Equity"]/1e4,
        name="0050+00662", legendgroup="perf", legendgrouptitle_text="績效對比",
        line=dict(dash="dash", color="#94a3b8")
    ), row=1, col=1)

    fig_comb.add_trace(go.Scatter(
        x=res_2x.index, y=res_2x["Equity"]/1e4,
        name="00685L + 00670L", legendgroup="perf",
        line=dict(color="#f59e0b")
    ), row=1, col=1)

    fig_comb.add_trace(go.Scatter(
        x=res_opt.index, y=res_opt["Equity"]/1e4,
        name="優化策略", legendgroup="perf",
        line=dict(color="#10b981", width=2.5)
    ), row=1, col=1)

    fig_comb.add_trace(go.Scatter(
        x=res_1x.index, y=res_1x["Drawdown"]*100,
        name="0050+00662 MDD", legendgroup="perf", showlegend=False,
        line=dict(dash="dash", color="#94a3b8")
    ), row=2, col=1)

    fig_comb.add_trace(go.Scatter(
        x=res_2x.index, y=res_2x["Drawdown"]*100,
        name="00685L + 00670L MDD", legendgroup="perf", showlegend=False,
        line=dict(color="#f59e0b")
    ), row=2, col=1)

    fig_comb.add_trace(go.Scatter(
        x=res_opt.index, y=res_opt["Drawdown"]*100,
        name="優化策略 MDD", legendgroup="perf", showlegend=False,
        line=dict(color="#10b981", width=2)
    ), row=2, col=1)

    alloc_items = [
        ("w_tw_1x", "0050 (台原型)", "#38bdf8"),
        ("w_tw_2x", "00685L (台正二)", "#0284c7"),
        ("w_us_1x", "00662 (美原型)", "#a78bfa"),
        ("w_us_2x", "00670L (美正二)", "#7c3aed"),
        ("w_bond",  "00865B (美短債)", "#34d399"),
    ]
    for idx, (col, label, color) in enumerate(alloc_items):
        fig_comb.add_trace(go.Scatter(
            x=res_opt.index, y=res_opt[col]*100,
            name=label,
            legendgroup="alloc",
            legendgrouptitle_text="優化策略配置" if idx == 0 else None,
            stackgroup="one", mode="none", fillcolor=color
        ), row=3, col=1)

    fig_comb.update_layout(
        height=880,
        hovermode="x unified",
        template="plotly_dark",
        paper_bgcolor="#0f172a",
        plot_bgcolor="#111827",
        legend=dict(tracegroupgap=25),
        margin=dict(l=55, r=30, t=50, b=40)
    )

    fig_comb.update_yaxes(title_text="萬元", gridcolor="rgba(148, 163, 184, 0.12)", row=1, col=1)
    fig_comb.update_yaxes(title_text="MDD (%)", gridcolor="rgba(148, 163, 184, 0.12)", row=2, col=1)
    fig_comb.update_yaxes(title_text="佔比 (%)", range=[0, 100], gridcolor="rgba(148, 163, 184, 0.12)", row=3, col=1)
    fig_comb.update_xaxes(gridcolor="rgba(148, 163, 184, 0.08)")

    st.plotly_chart(fig_comb, use_container_width=True)

with tab_val:
    st.subheader("💰 優化策略實際金額配置與底倉質押評估")

    ctrl1, ctrl2, ctrl3 = st.columns([1.2, 1.5, 1.5])
    with ctrl1:
        bar_freq = st.radio("柱狀圖顯示週期：", ["月底", "季底", "每週"], horizontal=True, key="bar_freq_radio")
    with ctrl2:
        safe_ltv = st.slider("安全質押成數 (%)（預設 40% ≈ 維持率 250%）", 20, 60, 40, 5)
    with ctrl3:
        include_2x_base = st.checkbox("質押底倉納入正二底倉 (00685L/00670L)", value=False,
                                      help="多數券商以原型 ETF (0050/00662/00865B) 為主要質押標的；若券商開放正二質押可勾選此項。")

    if bar_freq == "月底":
        df_bar = res_opt.resample("ME").last().dropna()
    elif bar_freq == "季底":
        df_bar = res_opt.resample("QE").last().dropna()
    else:
        df_bar = res_opt.copy()

    # 計算各檔不動底倉實際金額 (TWD)
    df_bar["base_tw_1x"] = np.minimum(df_bar["v_tw_1x"], df_bar["Equity"] * 0.10)
    df_bar["base_us_1x"] = np.minimum(df_bar["v_us_1x"], df_bar["Equity"] * 0.10)
    df_bar["base_bond"]  = np.minimum(df_bar["v_bond"],  df_bar["Equity"] * 0.05)
    df_bar["base_tw_2x"] = np.minimum(df_bar["v_tw_2x"], df_bar["Equity"] * 0.10)
    df_bar["base_us_2x"] = np.minimum(df_bar["v_us_2x"], df_bar["Equity"] * 0.10)

    if include_2x_base:
        df_bar["pledge_base_total"] = (
            df_bar["base_tw_1x"] + df_bar["base_us_1x"] + df_bar["base_bond"]
            + df_bar["base_tw_2x"] + df_bar["base_us_2x"]
        )
    else:
        df_bar["pledge_base_total"] = df_bar["base_tw_1x"] + df_bar["base_us_1x"] + df_bar["base_bond"]

    df_bar["max_loan_60"] = df_bar["pledge_base_total"] * 0.60
    df_bar["safe_loan"]   = df_bar["pledge_base_total"] * (safe_ltv / 100.0)
    maint_ratio = (100.0 / safe_ltv) * 100.0

    last_bar = df_bar.iloc[-1]
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("最新總資產淨值", f"{last_bar['Equity']/1e4:,.1f} 萬")
    k2.metric("可質押不動底倉市值", f"{last_bar['pledge_base_total']/1e4:,.1f} 萬")
    k3.metric("最高可貸額度 (6成)", f"{last_bar['max_loan_60']/1e4:,.1f} 萬")
    k4.metric(f"安全建議額度 ({safe_ltv}%成)", f"{last_bar['safe_loan']/1e4:,.1f} 萬", f"維持率 {maint_ratio:.0f}%")

    # 圖表 1：優化策略實際金額堆疊柱狀圖
    fig_val_bar = go.Figure()
    val_items = [
        ("v_tw_1x", "0050 (台原型)", "#38bdf8"),
        ("v_tw_2x", "00685L (台正二)", "#0284c7"),
        ("v_us_1x", "00662 (美原型)", "#a78bfa"),
        ("v_us_2x", "00670L (美正二)", "#7c3aed"),
        ("v_bond",  "00865B (美短債)", "#34d399"),
    ]
    for col, label, color in val_items:
        fig_val_bar.add_trace(go.Bar(
            x=df_bar.index, y=df_bar[col] / 1e4,
            name=label, marker_color=color
        ))

    fig_val_bar.add_trace(go.Scatter(
        x=df_bar.index, y=df_bar["Equity"] / 1e4,
        name="總資產淨值線",
        line=dict(color="#f8fafc", width=2)
    ))

    fig_val_bar.update_layout(
        title=f"優化策略各標的實際金額配置柱狀圖（單位：萬元 TWD｜{bar_freq}）",
        barmode="stack",
        height=460,
        hovermode="x unified",
        template="plotly_dark",
        paper_bgcolor="#0f172a",
        plot_bgcolor="#111827",
        yaxis_title="實際金額 (萬元 TWD)",
        margin=dict(l=55, r=30, t=55, b=40)
    )
    fig_val_bar.update_yaxes(gridcolor="rgba(148, 163, 184, 0.12)")
    st.plotly_chart(fig_val_bar, use_container_width=True)

    # 圖表 2：底倉資金狀況與可股票質押金額圖
    fig_pledge = go.Figure()
    base_items = [
        ("base_tw_1x", "0050 底倉 (10%)", "#38bdf8"),
        ("base_us_1x", "00662 底倉 (10%)", "#a78bfa"),
        ("base_bond",  "00865B 底倉 (5%)", "#34d399"),
    ]
    if include_2x_base:
        base_items.extend([
            ("base_tw_2x", "00685L 底倉 (10%)", "#0284c7"),
            ("base_us_2x", "00670L 底倉 (10%)", "#7c3aed"),
        ])

    for col, label, color in base_items:
        fig_pledge.add_trace(go.Bar(
            x=df_bar.index, y=df_bar[col] / 1e4,
            name=label, marker_color=color, opacity=0.85
        ))

    fig_pledge.add_trace(go.Scatter(
        x=df_bar.index, y=df_bar["max_loan_60"] / 1e4,
        name="最高可質押額度 (60% 成數)",
        line=dict(color="#facc15", width=2, dash="dash")
    ))

    fig_pledge.add_trace(go.Scatter(
        x=df_bar.index, y=df_bar["safe_loan"] / 1e4,
        name=f"安全質押額度 ({safe_ltv}% 成數 / 維持率 {maint_ratio:.0f}%)",
        line=dict(color="#f43f5e", width=2.5)
    ))

    fig_pledge.update_layout(
        title="不動底倉資金狀況與可股票質押金額趨勢（單位：萬元 TWD）",
        barmode="stack",
        height=460,
        hovermode="x unified",
        template="plotly_dark",
        paper_bgcolor="#0f172a",
        plot_bgcolor="#111827",
        yaxis_title="金額 (萬元 TWD)",
        margin=dict(l=55, r=30, t=55, b=40)
    )
    fig_pledge.update_yaxes(gridcolor="rgba(148, 163, 184, 0.12)")
    st.plotly_chart(fig_pledge, use_container_width=True)

    # 圖表 3：股市大跌壓力測試表 (維持率試算)
    st.divider()
    st.subheader("🛡️ 底倉質押維持率壓力測試表（依最新一期底倉試算）")
    st.caption("假設：原型 ETF (0050/00662) 依股市跌幅下跌、美短債 (00865B) 跌幅 0%、正二 ETF (若納入) 以 2 倍跌幅計算。台股質押追繳線為 130%。")

    stress_scenarios = [
        ("目前水位 (0%)", 0.00),
        ("中度修正 (-20%)", 0.20),
        ("熊市大跌 (-30%)", 0.30),
        ("極端股災 (-40%)", 0.40),
        ("金融海嘯 (-50%)", 0.50),
    ]

    loan_safe = last_bar["safe_loan"]
    loan_max = last_bar["max_loan_60"]

    def get_risk_badge(ratio):
        if ratio < 130:
            return "🔴 觸及追繳 (<130%)"
        elif ratio < 160:
            return "🟡 警戒區 (130%~160%)"
        else:
            return "🟢 安全 (≥160%)"

    stress_rows = []
    for label, drop in stress_scenarios:
        eq_1x_val = (last_bar["base_tw_1x"] + last_bar["base_us_1x"]) * (1 - drop)
        bond_val = last_bar["base_bond"]
        eq_2x_val = (
            (last_bar["base_tw_2x"] + last_bar["base_us_2x"]) * max(0.0, 1 - 2 * drop)
            if include_2x_base else 0.0
        )
        stressed_collateral = eq_1x_val + bond_val + eq_2x_val

        mr_safe = (stressed_collateral / loan_safe) * 100 if loan_safe > 0 else 0
        mr_max = (stressed_collateral / loan_max) * 100 if loan_max > 0 else 0
        shortfall_safe = max(0.0, loan_safe * 1.30 - stressed_collateral)

        stress_rows.append({
            "壓力情境": label,
            "擔保品剩餘市值 (萬)": round(stressed_collateral / 1e4, 1),
            f"安全借款 {safe_ltv}% 維持率 (%)": round(mr_safe, 1),
            f"安全借款 {safe_ltv}% 狀態": get_risk_badge(mr_safe),
            "借滿 60% 維持率 (%)": round(mr_max, 1),
            "借滿 60% 狀態": get_risk_badge(mr_max),
            "安全借款補繳缺口 (萬)": round(shortfall_safe / 1e4, 1),
        })

    stress_df = pd.DataFrame(stress_rows)
    st.dataframe(stress_df, use_container_width=True, hide_index=True)
