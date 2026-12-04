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
    page_title="ETF 動態存股與輪動回測儀表板",
    page_icon="📈",
    layout="wide"
)

st.title("📈 動態存股與正二／短債輪動策略儀表板")
st.caption("綜合積分 S = 0.65 × Z(20週) + 0.35 × Z(20月)｜標的：0050 / 00685L / 00662 / 00670L / 00865B")

TICKERS = {
    "tw_1x": "0050.TW",
    "tw_2x": "00685L.TW",
    "us_1x": "00662.TW",
    "us_2x": "00670L.TW",
    "bond":  "00865B.TW",
    "qqq":   "QQQ"
}

# ==========================================
# 2. 側邊欄參數設定
# ==========================================
with st.sidebar:
    st.header("⚙️ 回測基本設定")
    start_date = st.date_input("回測起始日", pd.to_datetime("2020-01-01"))
    end_date = st.date_input("回測結束日", pd.to_datetime("2026-12-04"))
    initial_capital = st.number_input("初始本金 (TWD)", min_value=100_000, value=1_000_000, step=100_000)
    fee_rate = st.number_input("手續費率 (%)", min_value=0.0, max_value=0.5, value=0.05, step=0.01) / 100
    tax_rate = st.number_input("賣出證交稅率 (%)", min_value=0.0, max_value=0.5, value=0.10, step=0.01) / 100

    st.divider()
    st.header("🎛️ 優化策略參數微調")
    st.subheader("1. 雙週：原型 ↔ 正二緩衝帶")
    opt_delev = st.slider("高檔降槓桿 (正二轉原型) S ≥", 1.0, 2.5, 1.80, 0.05)
    opt_relev = st.slider("中低檔加槓桿 (原型轉正二) S ≤", -0.5, 1.0, 0.20, 0.05)

    st.subheader("2. 每週：短債 ↔ 正二門檻")
    opt_harvest = st.slider("高檔收割入短債 S ≥", 1.5, 3.0, 2.20, 0.05)
    opt_rescue1 = st.slider("一階賣債抄底 (留10%債) S ≤", -2.0, -0.5, -1.20, 0.05)
    opt_rescue2 = st.slider("二階賣債抄底 (留5%債) S ≤", -3.0, -1.0, -1.80, 0.05)

    st.subheader("3. 每月：新資金存股門檻")
    dca_bond_th = st.slider("轉存短債 S >", 1.0, 2.5, 1.50, 0.1)
    dca_1x_th = st.slider("存原型下緣 S >", 0.0, 1.2, 0.50, 0.1)
    dca_boost_th = st.slider("加碼 3 萬正二 S ≤", -1.5, 0.0, -0.80, 0.1)

# ==========================================
# 3. 資料下載與指標計算 (快取)
# ==========================================
@st.cache_data(ttl=3600)
def fetch_and_prepare_data(start_str, end_str):
    # 提前 3 年抓資料以計算 20 個月均線與標準差
    fetch_start = (pd.to_datetime(start_str) - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
    raw = {}
    for k, ticker in TICKERS.items():
        df = yf.download(ticker, start=fetch_start, end=end_str, auto_adjust=True, progress=False)
        if df.empty:
            continue
        if isinstance(df.columns, pd.MultiIndex):
            df = df.droplevel(1, axis=1)
        raw[k] = df["Close"].dropna()

    daily_df = pd.DataFrame(raw).ffill().dropna()

    # 60 日單日跳空 > 15% 防呆鎖定 (台股 0050)
    tw_daily_ret = daily_df["tw_1x"].pct_change().abs()
    tw_anomaly_lock = (tw_daily_ret > 0.15).rolling(60).max().fillna(0).astype(bool)

    weekly = daily_df.resample("W-FRI").last().dropna()
    weekly["tw_lock"] = tw_anomaly_lock.resample("W-FRI").last().reindex(weekly.index).fillna(False)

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

    weekly["is_month_end"] = weekly.index.to_period("M") != weekly.index.to_series().shift(-1).dt.to_period("M")
    return weekly.loc[start_str:].dropna()

# ==========================================
# 4. 回測引擎
# ==========================================
def run_backtest(df, mode="optimized", params=None):
    p0 = df.iloc[0]
    if mode == "baseline":
        weights = {"tw_1x": 0.50, "tw_2x": 0.0, "us_1x": 0.50, "us_2x": 0.0, "bond": 0.0}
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
            return
        shares[src] -= actual_sell / p_src
        proceeds = actual_sell * (1 - fee_rate - tax_rate)
        shares[dst] += (proceeds * (1 - fee_rate)) / p_dst
        trade_count += 2

    for i, (date, row) in enumerate(df.iterrows()):
        # --- 模組 A：每月最後一週存股 ---
        if row["is_month_end"]:
            if mode == "baseline":
                buy_asset("tw_1x", 20_000, row["tw_1x"])
                buy_asset("us_1x", 20_000, row["us_1x"])
                total_invested += 40_000

            elif mode == "original":
                bought_stock = False
                for prefix, a1, a2, p_ref in [("tw", "tw_1x", "tw_2x", row["tw_1x"]),
                                              ("us", "us_1x", "us_2x", row["qqq"])]:
                    mu, sd = row[f"{prefix}_ma20w"], row[f"{prefix}_sd20w"]
                    if mu <= p_ref <= mu + sd:
                        buy_asset(a1, 20_000, row[a1]); total_invested += 20_000; bought_stock = True
                    elif mu - sd <= p_ref < mu:
                        buy_asset(a2, 20_000, row[a2]); total_invested += 20_000; bought_stock = True
                    elif p_ref < mu - sd:
                        buy_asset(a2, 30_000, row[a2]); total_invested += 30_000; bought_stock = True
                if not bought_stock:
                    buy_asset("bond", 20_000, row["bond"]); total_invested += 20_000

            elif mode == "optimized":
                for prefix, a1, a2, p_ref in [("tw", "tw_1x", "tw_2x", row["tw_1x"]),
                                              ("us", "us_1x", "us_2x", row["qqq"])]:
                    s = row[f"{prefix}_S"]
                    mu = row[f"{prefix}_ma20w"]
                    if s > params["dca_bond"]:
                        buy_asset("bond", 20_000, row["bond"]); total_invested += 20_000
                    elif params["dca_1x"] < s <= params["dca_bond"]:
                        buy_asset(a1, 20_000, row[a1]); total_invested += 20_000
                    elif params["dca_boost"] < s <= params["dca_1x"]:
                        buy_asset(a2, 20_000, row[a2]); total_invested += 20_000
                    elif s <= params["dca_boost"] and p_ref < mu:
                        buy_asset(a2, 30_000, row[a2]); total_invested += 30_000
                    else:
                        buy_asset(a2, 20_000, row[a2]); total_invested += 20_000

        val = {k: shares[k] * row[k] for k in shares}
        total_eq = sum(val.values())

        # --- 模組 B：原型 <-> 正二轉換 ---
        if mode == "original":
            for prefix, a1, a2, p_ref in [("tw", "tw_1x", "tw_2x", row["tw_1x"]),
                                          ("us", "us_1x", "us_2x", row["qqq"])]:
                if prefix == "tw" and row["tw_lock"]:
                    continue
                mu, sd = row[f"{prefix}_ma20w"], row[f"{prefix}_sd20w"]
                step = total_eq * 0.05
                if p_ref > mu and p_ref > mu + 1.3 * sd:
                    avail = max(0, val[a2] - total_eq * 0.10)
                    swap_asset(a2, a1, min(step, avail), row[a2], row[a1])
                elif p_ref < mu + 1.1 * sd:
                    avail = max(0, val[a1] - total_eq * 0.10)
                    swap_asset(a1, a2, min(step, avail), row[a1], row[a2])

        elif mode == "optimized" and (i % 2 == 0):
            for prefix, a1, a2, p_ref in [("tw", "tw_1x", "tw_2x", row["tw_1x"]),
                                          ("us", "us_1x", "us_2x", row["qqq"])]:
                if prefix == "tw" and row["tw_lock"]:
                    continue
                s = row[f"{prefix}_S"]
                mu = row[f"{prefix}_ma20w"]
                step = total_eq * 0.05
                if s >= params["delev"] and p_ref > mu:
                    avail = max(0, val[a2] - total_eq * 0.10)
                    swap_asset(a2, a1, min(step, avail), row[a2], row[a1])
                elif s <= params["relev"]:
                    avail = max(0, val[a1] - total_eq * 0.10)
                    swap_asset(a1, a2, min(step, avail), row[a1], row[a2])

        # --- 模組 C：短債 <-> 正二轉換 ---
        val = {k: shares[k] * row[k] for k in shares}
        total_eq = sum(val.values())
        bond_w = val["bond"] / total_eq

        if mode in ["original", "optimized"]:
            harvest_th = 2.20 if mode == "original" else params["harvest"]
            for prefix, a2 in [("tw", "tw_2x"), ("us", "us_2x")]:
                if prefix == "tw" and row["tw_lock"]:
                    continue
                if row[f"{prefix}_S"] >= harvest_th and bond_w < 0.20:
                    harvest = min(total_eq * 0.05, val[a2] * 0.25, (0.20 - bond_w) * total_eq)
                    swap_asset(a2, "bond", harvest, row[a2], row["bond"])
                    val = {k: shares[k] * row[k] for k in shares}
                    bond_w = val["bond"] / sum(val.values())

            if mode == "original":
                if (row["tw_S"] <= -1.20 or row["us_S"] <= -1.20) and bond_w > 0.05:
                    deploy = min(total_eq * 0.05, (bond_w - 0.05) * total_eq)
                    swap_asset("bond", "tw_2x", deploy * 0.5, row["bond"], row["tw_2x"])
                    swap_asset("bond", "us_2x", deploy * 0.5, row["bond"], row["us_2x"])

            elif mode == "optimized":
                triggers_t1 = [a2 for p, a2 in [("tw", "tw_2x"), ("us", "us_2x")] if row[f"{p}_S"] <= params["rescue1"]]
                triggers_t2 = [a2 for p, a2 in [("tw", "tw_2x"), ("us", "us_2x")] if row[f"{p}_S"] <= params["rescue2"]]

                if triggers_t2 and bond_w > 0.05:
                    deploy = min(total_eq * 0.05, (bond_w - 0.05) * total_eq)
                    for a2 in triggers_t2:
                        swap_asset("bond", a2, deploy / len(triggers_t2), row["bond"], row[a2])
                elif triggers_t1 and bond_w > 0.10:
                    deploy = min(total_eq * 0.05, (bond_w - 0.10) * total_eq)
                    for a2 in triggers_t1:
                        swap_asset("bond", a2, deploy / len(triggers_t1), row["bond"], row[a2])

        final_val = {k: shares[k] * row[k] for k in shares}
        final_eq = sum(final_val.values())
        history.append({
            "Date": date,
            "Equity": final_eq,
            "Invested": total_invested,
            "w_tw_1x": final_val["tw_1x"] / final_eq,
            "w_tw_2x": final_val["tw_2x"] / final_eq,
            "w_us_1x": final_val["us_1x"] / final_eq,
            "w_us_2x": final_val["us_2x"] / final_eq,
            "w_bond":  final_val["bond"]  / final_eq,
        })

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
# 5. 主程式執行與視覺化呈現
# ==========================================
with st.spinner("正在下載最新市場資料並執行回測..."):
    data = fetch_and_prepare_data(start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"))

if data.empty:
    st.error("無法取得指定區間的資料，請確認日期範圍或網路連線。")
    st.stop()

opt_params = {
    "delev": opt_delev, "relev": opt_relev,
    "harvest": opt_harvest, "rescue1": opt_rescue1, "rescue2": opt_rescue2,
    "dca_bond": dca_bond_th, "dca_1x": dca_1x_th, "dca_boost": dca_boost_th
}

res_base, tc_base = run_backtest(data, "baseline")
res_orig, tc_orig = run_backtest(data, "original")
res_opt,  tc_opt  = run_backtest(data, "optimized", opt_params)

# --- 最新訊號看板 ---
latest = data.iloc[-1]
latest_date = data.index[-1].strftime("%Y-%m-%d")

def get_signal_text(s, p_ref, mu):
    if s >= opt_harvest:
        return "🔴 極高檔：收割正二入短債 / 存股改買短債"
    elif s >= opt_delev and p_ref > mu:
        return "🟠 高檔降槓桿：雙週轉 5% 正二回原型"
    elif s <= opt_rescue2:
        return "🔵 極低檔二階：賣短債(留5%)抄底正二 + 存3萬正二"
    elif s <= opt_rescue1:
        return "🔵 低檔一階：賣短債(留10%)抄底正二 + 存3萬正二"
    elif s <= opt_relev:
        return "🟢 中低檔加槓桿：雙週轉 5% 原型進正二"
    else:
        return "⚪ 緩衝觀望區：維持現有部位，按月存股"

st.subheader(f"📡 最新週線位階訊號（資料日期：{latest_date}）")
c1, c2 = st.columns(2)
with c1:
    st.metric("台股核心池 (0050) 綜合積分 S", f"{latest['tw_S']:+.2f}")
    st.info(get_signal_text(latest["tw_S"], latest["tw_1x"], latest["tw_ma20w"]))
with c2:
    st.metric("美股核心池 (QQQ/00662) 綜合積分 S", f"{latest['us_S']:+.2f}")
    st.info(get_signal_text(latest["us_S"], latest["qqq"], latest["us_ma20w"]))

# --- 績效總表 ---
st.subheader("📊 三組策略回測績效比較")
summary_df = pd.DataFrame([
    calc_metrics(res_base, tc_base, "對照組 (純 0050+00662)"),
    calc_metrics(res_orig, tc_orig, "原本策略 (週換倉)"),
    calc_metrics(res_opt,  tc_opt,  "優化策略 (雙週+專屬救援)")
])
st.dataframe(summary_df, use_container_width=True, hide_index=True)

# --- 圖表分頁 ---
tab1, tab2, tab3 = st.tabs(["📈 淨值與回撤對比", "🥧 優化策略動態資產配置", "📉 台美綜合積分 S 走勢"])

with tab1:
    fig1 = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
        row_heights=[0.68, 0.32], subplot_titles=("總資產淨值曲線 (萬元 TWD)", "歷史回撤幅度 MDD (%)")
    )
    fig1.add_trace(go.Scatter(x=res_base.index, y=res_base["Equity"]/1e4, name="對照組 (純原型)", line=dict(dash="dash", color="#94a3b8")), row=1, col=1)
    fig1.add_trace(go.Scatter(x=res_orig.index, y=res_orig["Equity"]/1e4, name="原本策略", line=dict(color="#f59e0b")), row=1, col=1)
    fig1.add_trace(go.Scatter(x=res_opt.index,  y=res_opt["Equity"]/1e4,  name="優化策略", line=dict(color="#10b981", width=2.5)), row=1, col=1)

    fig1.add_trace(go.Scatter(x=res_base.index, y=res_base["Drawdown"]*100, name="對照組 MDD", line=dict(dash="dash", color="#94a3b8"), showlegend=False), row=2, col=1)
    fig1.add_trace(go.Scatter(x=res_orig.index, y=res_orig["Drawdown"]*100, name="原本策略 MDD", line=dict(color="#f59e0b"), showlegend=False), row=2, col=1)
    fig1.add_trace(go.Scatter(x=res_opt.index,  y=res_opt["Drawdown"]*100,  name="優化策略 MDD", line=dict(color="#10b981", width=2), showlegend=False), row=2, col=1)

    fig1.update_layout(height=620, hovermode="x unified", template="plotly_dark")
    st.plotly_chart(fig1, use_container_width=True)

with tab2:
    fig2 = go.Figure()
    alloc_items = [
        ("w_tw_1x", "0050 (台原型)", "#38bdf8"),
        ("w_tw_2x", "00685L (台正二)", "#0284c7"),
        ("w_us_1x", "00662 (美原型)", "#a78bfa"),
        ("w_us_2x", "00670L (美正二)", "#7c3aed"),
        ("w_bond",  "00865B (美短債)", "#34d399"),
    ]
    for col, label, color in alloc_items:
        fig2.add_trace(go.Scatter(
            x=res_opt.index, y=res_opt[col]*100, name=label,
            stackgroup="one", mode="none", fillcolor=color
        ))
    fig2.update_layout(
        title="優化策略各部位權重變化 (%)", yaxis_title="佔比 (%)",
        yaxis=dict(range=[0, 100]), height=480, hovermode="x unified", template="plotly_dark"
    )
    st.plotly_chart(fig2, use_container_width=True)

with tab3:
    fig3 = go.Figure()
    fig3.add_trace(go.Scatter(x=data.index, y=data["tw_S"], name="台股 S 值 (0050)", line=dict(color="#34d399")))
    fig3.add_trace(go.Scatter(x=data.index, y=data["us_S"], name="美股 S 值 (QQQ)", line=dict(color="#38bdf8")))
    fig3.add_hline(y=opt_harvest, line_dash="dot", line_color="#ef4444", annotation_text=f"短債收割 (+{opt_harvest})")
    fig3.add_hline(y=opt_delev,   line_dash="dash", line_color="#f59e0b", annotation_text=f"降槓桿 (+{opt_delev})")
    fig3.add_hline(y=opt_relev,   line_dash="dash", line_color="#22c55e", annotation_text=f"加槓桿 (+{opt_relev})")
    fig3.add_hline(y=opt_rescue1, line_dash="dot", line_color="#60a5fa", annotation_text=f"一階抄底 ({opt_rescue1})")
    fig3.add_hline(y=opt_rescue2, line_dash="dot", line_color="#3b82f6", annotation_text=f"二階抄底 ({opt_rescue2})")
    fig3.update_layout(
        title="台股與美股綜合積分 S 歷史走勢", yaxis_title="綜合積分 S",
        height=480, hovermode="x unified", template="plotly_dark"
    )
    st.plotly_chart(fig3, use_container_width=True)
