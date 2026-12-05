import os
import json
import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# ==========================================
# 1. 頁面設定與設定檔讀寫
# ==========================================
st.set_page_config(
    page_title="ETF 動態存股與個人金流中樞 (十年版)",
    page_icon="📈",
    layout="wide"
)

CONFIG_FILE = "finance_config.json"
DEFAULT_FIN_CONFIG = {
    "salary_monthly": 12.0,        # 每月薪資(含獎金月攤, 萬元)
    "rent_monthly": 3.5,           # 每月房屋租金淨收入(萬元)
    "div_0050_pct": 3.2,           # 0050 預估年化配息率(%) (半年配，單筆>=2萬扣2.11%健保)
    "div_bond_pct": 4.5,           # 00865B 預估年化配息率(%) (海外所得免扣健保)
    "living_expense": 5.5,         # 每月固定生活費(萬元)
    "fire_multiple": 25,           # 財富自由目標倍率 (25倍 = 4%提領法則)
    "rate_hike_pct": 1.0,          # 壓力測試：房貸與質押升息幅度(%)
    "fx_drop_pct": 5.0,            # 壓力測試：股災時台幣升值造成美短債匯損(%)
    "house_value": 1800.0,         # 房屋目前估值(萬元)
    "mortgage_bal": 900.0,         # 房貸剩餘本金(萬元)
    "mortgage_rate": 2.25,         # 房貸年利率(%)
    "mortgage_years": 25,          # 房貸剩餘年限(年)
    "mortgage_grace": False,       # 是否在寬限期內
    "personal_loan_bal": 120.0,    # 信貸剩餘本金(萬元)
    "personal_loan_rate": 3.80,    # 信貸年利率(%)
    "personal_loan_months": 60,    # 信貸剩餘期數(月)
    "pledge_used": 100.0,          # 目前已質押借款(萬元)
    "pledge_rate": 2.65,           # 股票質押年利率(%)
    "policy_limit": 150.0,         # 保單總可貸額度(萬元)
    "policy_used": 0.0,            # 保單目前已借(萬元)
    "policy_rate": 3.50,           # 保單貸款年利率(%)
    "cash_reserve": 60.0           # 手頭現金緊急預備金(萬元)
}

INT_FIELDS = {"mortgage_years", "personal_loan_months", "fire_multiple"}
BOOL_FIELDS = {"mortgage_grace"}

def load_finance_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                merged = DEFAULT_FIN_CONFIG.copy()
                merged.update(saved)
                return merged
        except Exception:
            pass
    return DEFAULT_FIN_CONFIG.copy()

def save_finance_config(cfg):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False

def apply_config_to_state(cfg):
    """將設定字典安全轉型並寫入 session_state（完全相容舊版設定檔）"""
    for k, default_val in DEFAULT_FIN_CONFIG.items():
        raw_val = cfg.get(k, default_val)
        try:
            if k in BOOL_FIELDS:
                val = bool(raw_val)
            elif k in INT_FIELDS:
                val = int(round(float(raw_val)))
            else:
                val = float(raw_val)
        except Exception:
            val = default_val
        st.session_state[f"fin_{k}"] = val

if "fin_initialized" not in st.session_state:
    apply_config_to_state(load_finance_config())
    st.session_state["fin_initialized"] = True
    st.session_state["last_uploaded_file_id"] = None

def calc_pmt_wan(principal_wan, annual_rate_pct, total_months, grace_period=False):
    """計算本息平均攤還月付金（單位：萬元）"""
    if principal_wan <= 0:
        return 0.0
    r = (annual_rate_pct / 100.0) / 12.0
    if grace_period or total_months <= 0:
        return principal_wan * r
    if r == 0:
        return principal_wan / total_months
    return principal_wan * (r * (1 + r) ** total_months) / ((1 + r) ** total_months - 1)

st.title("📈 動態存股與個人金流活用儀表板（十年回測版）")
st.caption("綜合積分 S = 0.65 × Z(20週) + 0.35 × Z(20月)｜每週四檢視｜整合 ETF 動態輪動、真實配息校正、升息匯損壓力測試與 FIRE 路線圖")

TICKERS = {
    "tw_1x":   "0050.TW",
    "tw_2x":   "00685L.TW",
    "us_1x":   "00662.TW",
    "us_2x":   "00670L.TW",
    "bond":    "00865B.TW",
    "qqq":     "QQQ",
    "p_tw_2x": "00631L.TW",
    "p_us_2x": "QLD",
    "p_bond":  "SHV"
}

# ==========================================
# 2. 側邊欄參數設定 (含上傳 / 下載設定檔)
# ==========================================
with st.sidebar:
    st.header("⚙️ 設定與輸入")

    with st.expander("🏦 個人金流與負債設定 (分頁5)", expanded=True):
        uploaded_cfg = st.file_uploader(
            "⬆️ 上傳設定檔還原 (.json)",
            type=["json"],
            help="上傳先前下載的 finance_config.json，立即還原所有金流與負債參數。"
        )
        if uploaded_cfg is not None:
            file_sig = f"{uploaded_cfg.name}_{uploaded_cfg.size}_{getattr(uploaded_cfg, 'file_id', '')}"
            if st.session_state.get("last_uploaded_file_id") != file_sig:
                try:
                    loaded_data = json.load(uploaded_cfg)
                    if isinstance(loaded_data, dict):
                        apply_config_to_state(loaded_data)
                        st.session_state["last_uploaded_file_id"] = file_sig
                        st.toast("✅ 已成功還原設定檔！", icon="🎉")
                        st.rerun()
                    else:
                        st.error("設定檔格式不正確，請確認為 JSON 物件。")
                except Exception as e:
                    st.error(f"讀取設定檔失敗：{e}")

        st.divider()
        st.markdown("**薪資、租金與真實配息**")
        salary_m = st.number_input("月薪資含獎金月攤 (萬)", 0.0, 200.0, step=0.5, key="fin_salary_monthly")
        rent_m = st.number_input("每月房屋租金淨收入 (萬)", 0.0, 100.0, step=0.5, key="fin_rent_monthly")
        div_0050_pct = st.slider("0050 年化配息率 (%)（單筆≥2萬扣健保）", 0.0, 8.0, step=0.1, key="fin_div_0050_pct")
        div_bond_pct = st.slider("00865B 年化配息率 (%)（海外免健保）", 0.0, 8.0, step=0.1, key="fin_div_bond_pct")
        living_m = st.number_input("每月固定生活費 (萬)", 0.0, 100.0, step=0.5, key="fin_living_expense")
        cash_res = st.number_input("手頭現金預備金 (萬)", 0.0, 1000.0, step=10.0, key="fin_cash_reserve")

        st.markdown("**FIRE 目標與壓力測試設定**")
        fire_multiple = st.slider("財富自由目標倍率（年支出倍數）", 15, 35, step=1, key="fin_fire_multiple",
                                  help="25 倍對應經典 4% 提領法則；30 倍對應更保守的 3.3% 提領法則。")
        rate_hike_pct = st.slider("壓力測試：房貸與質押升息 (+%)", 0.0, 3.0, step=0.25, key="fin_rate_hike_pct")
        fx_drop_pct = st.slider("壓力測試：股災短債匯損 (-%)", 0.0, 15.0, step=1.0, key="fin_fx_drop_pct")

        st.markdown("**房貸與信貸參數**")
        house_val = st.number_input("房屋目前估值 (萬)", 0.0, 20000.0, step=50.0, key="fin_house_value")
        mort_bal = st.number_input("房貸剩餘本金 (萬)", 0.0, 15000.0, step=10.0, key="fin_mortgage_bal")
        mort_rate = st.number_input("房貸年利率 (%)", 0.5, 10.0, step=0.05, key="fin_mortgage_rate")
        mort_yrs = st.number_input("房貸剩餘年限 (年)", 1, 40, step=1, key="fin_mortgage_years")
        mort_grace = st.checkbox("房貸寬限期中 (僅繳息)", key="fin_mortgage_grace")

        pl_bal = st.number_input("個人信貸餘額 (萬)", 0.0, 1000.0, step=10.0, key="fin_personal_loan_bal")
        pl_rate = st.number_input("信貸年利率 (%)", 1.0, 15.0, step=0.1, key="fin_personal_loan_rate")
        pl_months = st.number_input("信貸剩餘期數 (月)", 1, 120, step=6, key="fin_personal_loan_months")

        st.markdown("**股票質押與保單貸款**")
        pledge_used = st.number_input("目前已質押借款 (萬)", 0.0, 5000.0, step=10.0, key="fin_pledge_used")
        pledge_rate = st.number_input("股票質押年利率 (%)", 1.0, 10.0, step=0.05, key="fin_pledge_rate")
        policy_lim = st.number_input("保單可貸總額度 (萬)", 0.0, 2000.0, step=10.0, key="fin_policy_limit")
        policy_used = st.number_input("保單目前已借 (萬)", 0.0, 2000.0, step=10.0, key="fin_policy_used")
        policy_rate = st.number_input("保單貸款年利率 (%)", 1.0, 10.0, step=0.1, key="fin_policy_rate")

        current_cfg = {
            "salary_monthly": salary_m, "rent_monthly": rent_m,
            "div_0050_pct": div_0050_pct, "div_bond_pct": div_bond_pct,
            "living_expense": living_m, "cash_reserve": cash_res,
            "fire_multiple": fire_multiple, "rate_hike_pct": rate_hike_pct, "fx_drop_pct": fx_drop_pct,
            "house_value": house_val, "mortgage_bal": mort_bal, "mortgage_rate": mort_rate,
            "mortgage_years": mort_yrs, "mortgage_grace": mort_grace,
            "personal_loan_bal": pl_bal, "personal_loan_rate": pl_rate, "personal_loan_months": pl_months,
            "pledge_used": pledge_used, "pledge_rate": pledge_rate,
            "policy_limit": policy_lim, "policy_used": policy_used, "policy_rate": policy_rate
        }
        cfg_json_str = json.dumps(current_cfg, ensure_ascii=False, indent=2)

        st.divider()
        st.download_button(
            label="⬇️ 下載設定檔 (.json)",
            data=cfg_json_str,
            file_name="finance_config.json",
            mime="application/json",
            type="primary",
            use_container_width=True
        )
        if st.button("💾 暫存至伺服器本機", use_container_width=True):
            if save_finance_config(current_cfg):
                st.success("已暫存至本機！雲端部署建議點擊上方「下載設定檔」備份。")
            else:
                st.warning("目前環境無法寫入本機檔案，請改用「下載設定檔」備份。")

    with st.expander("🎛️ 回測與 ETF 策略參數", expanded=False):
        start_date = st.date_input("回測起始日 (預設十年)", pd.to_datetime("2016-12-01"))
        end_date = st.date_input("回測結束日", pd.to_datetime("2026-12-05"))
        initial_capital = st.number_input("初始本金 (TWD)", min_value=100_000, value=1_000_000, step=100_000)
        fee_rate = st.number_input("手續費率 (%)", min_value=0.0, max_value=0.5, value=0.05, step=0.01) / 100
        tax_rate = st.number_input("賣出證交稅率 (%)", min_value=0.0, max_value=0.5, value=0.10, step=0.01) / 100

        enable_pool_cap = st.checkbox("啟用台美 40% 上限跨池再平衡", value=True)
        opt_delev = st.slider("高檔降槓桿 (>20W MA) S ≥", 1.0, 2.5, 1.80, 0.05)
        opt_relev = st.slider("中低檔加槓桿 (<20W MA) S ≤", -0.5, 1.0, 0.20, 0.05)
        opt_harvest_tw = st.slider("台股高檔收割入短債 S ≥", 1.5, 3.0, 2.20, 0.05)
        opt_harvest_us = st.slider("美股高檔收割入短債 S ≥", 1.5, 3.0, 2.00, 0.05)
        opt_rescue1 = st.slider("一階賣債抄底 (留10%債) S ≤", -2.0, -0.5, -1.20, 0.05)
        opt_rescue2 = st.slider("二階賣債抄底 (留5%債) S ≤", -3.0, -1.0, -1.80, 0.05)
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
                ratio = round(prev_p / curr_p)
                if ratio >= 2:
                    s.iloc[:loc] = s.iloc[:loc] / ratio
    return s

def backfill_series(target_s, proxy_s):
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
# 4. 回測引擎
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

        if mode == "optimized":
            val = {k: shares[k] * row[k] for k in shares}
            total_eq = sum(val.values())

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
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.09,
        row_heights=[0.66, 0.34], subplot_titles=(top_title, bot_title)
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

    fig.add_trace(go.Scatter(x=dates, y=df_price[price_col], name="Weekly Close (週四收盤)", line=dict(color="#f8fafc", width=1.8)), row=1, col=1)
    fig.add_trace(go.Scatter(x=dates, y=df_price[ma_col], name="20W MA (20週均線)", line=dict(color="#94a3b8", width=1.2, dash="dash")), row=1, col=1)

    if view_mode == "周_ETF轉換策略":
        up_mask = df_events[f"{prefix}_up"]
        down_mask = df_events[f"{prefix}_down"]
        harv_mask = df_events[f"{prefix}_harvest"]
        resc_mask = df_events[f"{prefix}_rescue"]

        fig.add_trace(go.Scatter(x=dates[up_mask], y=df_price.loc[up_mask, price_col], mode="markers", name="提升正二 (+5%)", marker=dict(symbol="triangle-up", size=10, color="#4ade80", line=dict(color="#ffffff", width=0.8))), row=1, col=1)
        fig.add_trace(go.Scatter(x=dates[down_mask], y=df_price.loc[down_mask, price_col], mode="markers", name="調降正二 (-5%)", marker=dict(symbol="triangle-down", size=10, color="#f87171", line=dict(color="#ffffff", width=0.8))), row=1, col=1)
        fig.add_trace(go.Scatter(x=dates[harv_mask], y=df_price.loc[harv_mask, price_col], mode="markers", name="00865B 收割 (+5%入債)", marker=dict(symbol="diamond", size=9, color="#60a5fa", line=dict(color="#ffffff", width=0.8))), row=1, col=1)
        fig.add_trace(go.Scatter(x=dates[resc_mask], y=df_price.loc[resc_mask, price_col], mode="markers", name="00865B 賣債買正二 (-5%轉正二)", marker=dict(symbol="diamond", size=9, color="#facc15", line=dict(color="#0f172a", width=0.8))), row=1, col=1)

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

        fig.add_trace(go.Scatter(x=dates[dca_1x_mask], y=df_price.loc[dca_1x_mask, price_col], mode="markers", name="月存 2萬原型", marker=dict(symbol="circle-open", size=8, color="#cbd5e1", line=dict(width=1.8))), row=1, col=1)
        fig.add_trace(go.Scatter(x=dates[dca_2x_mask], y=df_price.loc[dca_2x_mask, price_col], mode="markers", name="月存 2萬正二", marker=dict(symbol="circle", size=7, color="#2dd4bf")), row=1, col=1)
        fig.add_trace(go.Scatter(x=dates[dca_bond_mask], y=df_price.loc[dca_bond_mask, price_col], mode="markers", name="月存 2萬短債", marker=dict(symbol="square", size=7, color="#93c5fd")), row=1, col=1)
        fig.add_trace(go.Scatter(x=dates[dca_boost_mask], y=df_price.loc[dca_boost_mask, price_col], mode="markers", name="★ 加碼存 3萬正二", marker=dict(symbol="star", size=14, color="#f97316", line=dict(color="#ffffff", width=0.8))), row=1, col=1)

        fig.add_hline(y=params["dca_bond"],  line_dash="dash", line_color="#93c5fd", line_width=1.2, row=2, col=1)
        fig.add_hline(y=params["dca_1x"],    line_dash="dot",  line_color="#cbd5e1", line_width=1.1, row=2, col=1)
        fig.add_hline(y=params["dca_boost"], line_dash="dash", line_color="#f97316", line_width=1.3, row=2, col=1)

    fig.add_trace(go.Scatter(x=dates, y=df_price[s_col], name="每週綜合積分 S", line=dict(color="#60a5fa", width=1.6)), row=2, col=1)

    fig.update_layout(
        height=690, template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.05, xanchor="center", x=0.5, bgcolor="rgba(15, 23, 42, 0.85)", bordercolor="rgba(148, 163, 184, 0.2)", borderwidth=1, font=dict(size=11)),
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

# --- 五大圖表分頁 ---
tab_tw, tab_us, tab_perf, tab_val, tab_hub = st.tabs([
    "🇹🇼 0050.TW 週股價與執行訊號",
    "🇺🇸 QQQ 週股價與執行訊號",
    "📈 淨值、回撤與動態配置整合圖",
    "💰 優化策略淨值配置",
    "🏦 個人金流與資金活用中樞"
])

with tab_tw:
    tw_view = st.radio("選擇圖表顯示模式：", ["周_ETF轉換策略", "月_存股策略"], horizontal=True, key="tw_view_radio")
    st.plotly_chart(plot_signal_chart(data, res_opt, "tw", "0050.TW", "tw_1x", "Price (TWD)", opt_params, view_mode=tw_view), use_container_width=True)

with tab_us:
    us_view = st.radio("選擇圖表顯示模式：", ["周_ETF轉換策略", "月_存股策略"], horizontal=True, key="us_view_radio")
    st.plotly_chart(plot_signal_chart(data, res_opt, "us", "QQQ", "qqq", "Price (USD)", opt_params, view_mode=us_view), use_container_width=True)

with tab_perf:
    fig_comb = make_subplots(
        rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.46, 0.22, 0.32],
        subplot_titles=("總資產淨值曲線 (萬元 TWD)", "歷史回撤幅度 MDD (%)", "優化策略動態資產配置佔比 (%)")
    )
    fig_comb.add_trace(go.Scatter(x=res_1x.index, y=res_1x["Equity"]/1e4, name="0050+00662", legendgroup="perf", legendgrouptitle_text="績效對比", line=dict(dash="dash", color="#94a3b8")), row=1, col=1)
    fig_comb.add_trace(go.Scatter(x=res_2x.index, y=res_2x["Equity"]/1e4, name="00685L + 00670L", legendgroup="perf", line=dict(color="#f59e0b")), row=1, col=1)
    fig_comb.add_trace(go.Scatter(x=res_opt.index, y=res_opt["Equity"]/1e4, name="優化策略", legendgroup="perf", line=dict(color="#10b981", width=2.5)), row=1, col=1)

    fig_comb.add_trace(go.Scatter(x=res_1x.index, y=res_1x["Drawdown"]*100, name="0050+00662 MDD", legendgroup="perf", showlegend=False, line=dict(dash="dash", color="#94a3b8")), row=2, col=1)
    fig_comb.add_trace(go.Scatter(x=res_2x.index, y=res_2x["Drawdown"]*100, name="00685L + 00670L MDD", legendgroup="perf", showlegend=False, line=dict(color="#f59e0b")), row=2, col=1)
    fig_comb.add_trace(go.Scatter(x=res_opt.index, y=res_opt["Drawdown"]*100, name="優化策略 MDD", legendgroup="perf", showlegend=False, line=dict(color="#10b981", width=2)), row=2, col=1)

    alloc_items = [
        ("w_tw_1x", "0050 (台原型)", "#38bdf8"),
        ("w_tw_2x", "00685L (台正二)", "#0284c7"),
        ("w_us_1x", "00662 (美原型)", "#a78bfa"),
        ("w_us_2x", "00670L (美正二)", "#7c3aed"),
        ("w_bond",  "00865B (美短債)", "#34d399"),
    ]
    for idx, (col, label, color) in enumerate(alloc_items):
        fig_comb.add_trace(go.Scatter(x=res_opt.index, y=res_opt[col]*100, name=label, legendgroup="alloc", legendgrouptitle_text="優化策略配置" if idx == 0 else None, stackgroup="one", mode="none", fillcolor=color), row=3, col=1)

    fig_comb.update_layout(height=880, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", legend=dict(tracegroupgap=25), margin=dict(l=55, r=30, t=50, b=40))
    fig_comb.update_yaxes(title_text="萬元", gridcolor="rgba(148, 163, 184, 0.12)", row=1, col=1)
    fig_comb.update_yaxes(title_text="MDD (%)", gridcolor="rgba(148, 163, 184, 0.12)", row=2, col=1)
    fig_comb.update_yaxes(title_text="佔比 (%)", range=[0, 100], gridcolor="rgba(148, 163, 184, 0.12)", row=3, col=1)
    fig_comb.update_xaxes(gridcolor="rgba(148, 163, 184, 0.08)")
    st.plotly_chart(fig_comb, use_container_width=True)

with tab_val:
    st.subheader("💰 優化策略實際金額配置與底倉質押評估")
    st.caption("💡 實務隔離建議：開立「質押不動倉帳戶（只進不出，鎖定固定張數）」與「動態輪動帳戶（執行雙週換倉）」，避免換倉誤賣已質押庫存。")

    ctrl1, ctrl2, ctrl3 = st.columns([1.2, 1.5, 1.5])
    with ctrl1:
        bar_freq = st.radio("柱狀圖顯示週期：", ["月底", "季底", "每週"], horizontal=True, key="bar_freq_radio")
    with ctrl2:
        safe_ltv = st.slider("安全質押成數 (%)（預設 40% ≈ 維持率 250%）", 20, 60, 40, 5)
    with ctrl3:
        include_2x_base = st.checkbox("質押底倉納入正二底倉 (00685L/00670L)", value=False)

    df_bar = res_opt.resample("ME").last().dropna() if bar_freq == "月底" else (res_opt.resample("QE").last().dropna() if bar_freq == "季底" else res_opt.copy())

    df_bar["base_tw_1x"] = np.minimum(df_bar["v_tw_1x"], df_bar["Equity"] * 0.10)
    df_bar["base_us_1x"] = np.minimum(df_bar["v_us_1x"], df_bar["Equity"] * 0.10)
    df_bar["base_bond"]  = np.minimum(df_bar["v_bond"],  df_bar["Equity"] * 0.05)
    df_bar["base_tw_2x"] = np.minimum(df_bar["v_tw_2x"], df_bar["Equity"] * 0.10)
    df_bar["base_us_2x"] = np.minimum(df_bar["v_us_2x"], df_bar["Equity"] * 0.10)

    if include_2x_base:
        df_bar["pledge_base_total"] = df_bar["base_tw_1x"] + df_bar["base_us_1x"] + df_bar["base_bond"] + df_bar["base_tw_2x"] + df_bar["base_us_2x"]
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

    fig_val_bar = go.Figure()
    for col, label, color in [("v_tw_1x", "0050 (台原型)", "#38bdf8"), ("v_tw_2x", "00685L (台正二)", "#0284c7"), ("v_us_1x", "00662 (美原型)", "#a78bfa"), ("v_us_2x", "00670L (美正二)", "#7c3aed"), ("v_bond", "00865B (美短債)", "#34d399")]:
        fig_val_bar.add_trace(go.Bar(x=df_bar.index, y=df_bar[col]/1e4, name=label, marker_color=color))
    fig_val_bar.add_trace(go.Scatter(x=df_bar.index, y=df_bar["Equity"]/1e4, name="總資產淨值線", line=dict(color="#f8fafc", width=2)))
    fig_val_bar.update_layout(title=f"優化策略各標的實際金額配置柱狀圖（萬元 TWD｜{bar_freq}）", barmode="stack", height=460, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", yaxis_title="實際金額 (萬元 TWD)", margin=dict(l=55, r=30, t=55, b=40))
    st.plotly_chart(fig_val_bar, use_container_width=True)

    fig_pledge = go.Figure()
    base_items = [("base_tw_1x", "0050 底倉 (10%)", "#38bdf8"), ("base_us_1x", "00662 底倉 (10%)", "#a78bfa"), ("base_bond", "00865B 底倉 (5%)", "#34d399")]
    if include_2x_base:
        base_items.extend([("base_tw_2x", "00685L 底倉 (10%)", "#0284c7"), ("base_us_2x", "00670L 底倉 (10%)", "#7c3aed")])
    for col, label, color in base_items:
        fig_pledge.add_trace(go.Bar(x=df_bar.index, y=df_bar[col]/1e4, name=label, marker_color=color, opacity=0.85))
    fig_pledge.add_trace(go.Scatter(x=df_bar.index, y=df_bar["max_loan_60"]/1e4, name="最高可質押額度 (60% 成數)", line=dict(color="#facc15", width=2, dash="dash")))
    fig_pledge.add_trace(go.Scatter(x=df_bar.index, y=df_bar["safe_loan"]/1e4, name=f"安全質押額度 ({safe_ltv}% 成數 / 維持率 {maint_ratio:.0f}%)", line=dict(color="#f43f5e", width=2.5)))
    fig_pledge.update_layout(title="不動底倉資金狀況與可股票質押金額趨勢（萬元 TWD）", barmode="stack", height=460, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", yaxis_title="金額 (萬元 TWD)", margin=dict(l=55, r=30, t=55, b=40))
    st.plotly_chart(fig_pledge, use_container_width=True)

    st.divider()
    st.subheader("🛡️ 底倉質押維持率壓力測試表（含美元匯損風險）")
    st.caption(f"假設：原型 ETF 依股市跌幅下跌、美短債 (00865B) 於大跌 ≥30% 時納入 -{fx_drop_pct:.0f}% 匯率波動（-20% 修正時計半）、正二以 2 倍跌幅計算。追繳線為 130%。")
    stress_scenarios = [
        ("目前水位 (0%)", 0.00, 0.00),
        ("中度修正 (-20%)", 0.20, fx_drop_pct / 200.0),
        ("熊市大跌 (-30%)", 0.30, fx_drop_pct / 100.0),
        ("極端股災 (-40%)", 0.40, fx_drop_pct / 100.0),
        ("金融海嘯 (-50%)", 0.50, fx_drop_pct / 100.0),
    ]
    loan_safe, loan_max = last_bar["safe_loan"], last_bar["max_loan_60"]
    def get_risk_badge(ratio):
        return "🔴 觸及追繳 (<130%)" if ratio < 130 else ("🟡 警戒區 (130%~160%)" if ratio < 160 else "🟢 安全 (≥160%)")

    stress_rows = []
    for label, drop, fx_d in stress_scenarios:
        eq_1x_val = (last_bar["base_tw_1x"] + last_bar["base_us_1x"]) * (1 - drop)
        bond_val = last_bar["base_bond"] * (1 - fx_d)
        eq_2x_val = (last_bar["base_tw_2x"] + last_bar["base_us_2x"]) * max(0.0, 1 - 2 * drop) if include_2x_base else 0.0
        stressed_col = eq_1x_val + bond_val + eq_2x_val
        mr_safe = (stressed_col / loan_safe) * 100 if loan_safe > 0 else 0
        mr_max = (stressed_col / loan_max) * 100 if loan_max > 0 else 0
        stress_rows.append({
            "壓力情境": label,
            "短債匯損假設": f"-{fx_d*100:.1f}%",
            "擔保品剩餘市值 (萬)": round(stressed_col/1e4, 1),
            f"安全借款 {safe_ltv}% 維持率 (%)": round(mr_safe, 1),
            f"安全借款 {safe_ltv}% 狀態": get_risk_badge(mr_safe),
            "借滿 60% 維持率 (%)": round(mr_max, 1),
            "借滿 60% 狀態": get_risk_badge(mr_max),
            "安全借款補繳缺口 (萬)": round(max(0.0, loan_safe * 1.30 - stressed_col)/1e4, 1),
        })
    st.dataframe(pd.DataFrame(stress_rows), use_container_width=True, hide_index=True)

# ==========================================
# 7. 第五分頁：個人金流與資金活用中樞
# ==========================================
with tab_hub:
    last_opt = res_opt.iloc[-1]
    port_val_wan = last_opt["Equity"] / 1e4

    # --- 1. 校正真實現金股息（僅計 0050 與 00865B，扣除二代健保 2.11%）---
    val_0050_wan = last_opt["v_tw_1x"] / 1e4
    val_bond_wan = last_opt["v_bond"] / 1e4

    gross_0050_yr = val_0050_wan * (div_0050_pct / 100.0)
    per_payout_0050 = gross_0050_yr / 2.0  # 0050 為半年配
    nhi_fee_yr = gross_0050_yr * 0.0211 if per_payout_0050 >= 2.0 else 0.0
    net_0050_yr = gross_0050_yr - nhi_fee_yr

    net_bond_yr = val_bond_wan * (div_bond_pct / 100.0)  # 海外所得免扣二代健保
    div_m = (net_0050_yr + net_bond_yr) / 12.0

    # --- 2. 計算月繳負債與收支指標 ---
    mort_pmt = calc_pmt_wan(mort_bal, mort_rate, mort_yrs * 12, grace_period=mort_grace)
    pl_pmt = calc_pmt_wan(pl_bal, pl_rate, pl_months, grace_period=False)
    pledge_int_m = pledge_used * (pledge_rate / 100.0) / 12.0
    policy_int_m = policy_used * (policy_rate / 100.0) / 12.0
    other_int_m = pledge_int_m + policy_int_m

    total_income_m = salary_m + rent_m + div_m
    total_debt_pmt_m = mort_pmt + pl_pmt + other_int_m
    free_cf_m = total_income_m - living_m - total_debt_pmt_m

    dti_pct = (total_debt_pmt_m / total_income_m * 100.0) if total_income_m > 0 else 0.0
    passive_cov_pct = ((rent_m + div_m) / total_debt_pmt_m * 100.0) if total_debt_pmt_m > 0 else 100.0

    # --- 3. 計算真實總槓桿倍數與淨值 ---
    invest_exposure_wan = (
        (last_opt["v_tw_1x"] + last_opt["v_us_1x"] + last_opt["v_bond"]) * 1.0
        + (last_opt["v_tw_2x"] + last_opt["v_us_2x"]) * 2.0
    ) / 1e4
    total_assets_wan = port_val_wan + house_val + cash_res
    total_debt_wan = mort_bal + pl_bal + pledge_used + policy_used
    net_worth_wan = total_assets_wan - total_debt_wan
    real_leverage = (invest_exposure_wan + house_val) / net_worth_wan if net_worth_wan > 0 else 9.99

    # --- 4. 計算各融資工具「剩餘可動用安全額度」 ---
    avail_mort_refi = max(0.0, house_val * 0.70 - mort_bal)
    pledge_base_wan = last_bar["pledge_base_total"] / 1e4
    avail_pledge_safe = max(0.0, pledge_base_wan * (safe_ltv / 100.0) - pledge_used)
    avail_policy = max(0.0, policy_lim - policy_used)
    avail_pl = max(0.0, salary_m * 22.0 - pl_bal)

    # --- 5. 財富自由（FIRE）進度與三階段判定 ---
    fire_target_wan = living_m * 12.0 * fire_multiple
    fire_pct = (net_worth_wan / fire_target_wan * 100.0) if fire_target_wan > 0 else 0.0

    if fire_pct < 50.0:
        fire_stage = "第一階段：高速累積期"
        target_lev_range = (1.5, 2.0)
        stage_guide = "維持現行 40% 台 / 40% 美 / 20% 短債輪動，善用低利房貸與安全底倉質押（≤40%），優先清償高息信貸。"
    elif fire_pct < 100.0:
        fire_stage = "第二階段：穩健過渡期"
        target_lev_range = (1.2, 1.5)
        stage_guide = "停止新增質押與信貸；趁高檔收割逐步將質押成數降至 20% 以下，並將短債緩衝池拉高至 25%~30%。"
    else:
        fire_stage = "第三階段：財富自由期 🎉"
        target_lev_range = (1.0, 1.1)
        stage_guide = "已達標！建議將質押與信貸歸零、退出正二輪動，轉為原型 ETF + 短債以 4% 動態提領，消除報酬順序風險。"

    # --- 頂部：財富自由進度條 ---
    st.subheader("🎯 財富自由（FIRE）進度與槓桿階段判定")
    f_col1, f_col2 = st.columns([2.2, 1.0])
    with f_col1:
        st.progress(min(1.0, max(0.0, fire_pct / 100.0)),
                    text=f"{fire_stage}｜達成率 {fire_pct:.1f}%（目前淨資產 {net_worth_wan:,.0f} 萬 / 目標 {fire_target_wan:,.0f} 萬）")
        st.caption(f"📌 階段策略建議：{stage_guide}")
    with f_col2:
        if real_leverage > target_lev_range[1]:
            st.warning(f"⚠️ 目前真實槓桿 **{real_leverage:.2f}x** 高於本階段建議上限（{target_lev_range[1]:.1f}x），建議逢高收割降槓桿。")
        else:
            st.success(f"✅ 目前真實槓桿 **{real_leverage:.2f}x** 符合本階段建議區間（{target_lev_range[0]:.1f}x ~ {target_lev_range[1]:.1f}x）。")

    st.divider()

    # --- 4 張核心健康 KPI 卡片 ---
    st.subheader("🏦 個人金流與資金活用中樞")
    h1, h2, h3, h4 = st.columns(4)

    with h1:
        dca_status = "足夠支應 4~6 萬存股" if free_cf_m >= 6.0 else ("足夠常態 4 萬存股" if free_cf_m >= 4.0 else "低於 4 萬存股基準")
        st.metric("每月自由現金流 (存股餘裕)", f"{free_cf_m:,.2f} 萬", dca_status)
    with h2:
        dti_badge = "🟢 安全綠燈" if dti_pct < 40 else ("🟡 警戒黃燈" if dti_pct <= 50 else "🔴 紅燈過高")
        st.metric("負債收支比 DTI", f"{dti_pct:.1f}%", dti_badge, delta_color="off")
    with h3:
        lev_badge = "🟢 穩健" if real_leverage < 1.8 else ("🟡 積極" if real_leverage <= 2.4 else "🔴 高槓桿警戒")
        st.metric("整體真實槓桿倍數", f"{real_leverage:.2f}x", f"{lev_badge}｜淨值 {net_worth_wan:,.0f} 萬", delta_color="off")
    with h4:
        nhi_note = f"已扣健保 {nhi_fee_yr:.2f}萬/年" if nhi_fee_yr > 0 else "免扣二代健保"
        st.metric("被動收入覆蓋率 (真實配息)", f"{passive_cov_pct:.1f}%", f"租金+實領息 {rent_m + div_m:,.2f} 萬/月｜{nhi_note}")

    st.caption(f"🔎 真實配息明細：僅計 0050（實領 {net_0050_yr/12:.2f} 萬/月）與 00865B（實領 {net_bond_yr/12:.2f} 萬/月）；00662、00670L、00685L 為不配息累積型 ETF（0 元）。")
    st.divider()

    # --- 中段雙圖表：每月現金流向桑基圖 + 資金成本階梯 ---
    col_left, col_right = st.columns([1.15, 1.0])

    with col_left:
        labels = [
            "薪資收入", "房屋租金", "實領 ETF 股息",
            "每月總收入",
            "固定生活費", "房貸月繳", "信貸月繳",
            "質押與保單息", "存股餘裕"
        ]
        node_colors = [
            "#06b6d4", "#10b981", "#22c55e",
            "#3b82f6",
            "#a855f7", "#ef4444", "#8b5cf6",
            "#f59e0b", "#eab308"
        ]
        src, tgt, vals, l_colors = [], [], [], []

        def add_link(s, t, v, c):
            if v > 0.01:
                src.append(s); tgt.append(t); vals.append(round(v, 2)); l_colors.append(c)

        add_link(0, 3, salary_m, "rgba(6, 182, 212, 0.45)")
        add_link(1, 3, rent_m,   "rgba(16, 185, 129, 0.45)")
        add_link(2, 3, div_m,    "rgba(34, 197, 94, 0.45)")

        add_link(3, 4, living_m,            "rgba(168, 85, 247, 0.45)")
        add_link(3, 5, mort_pmt,            "rgba(239, 68, 68, 0.45)")
        add_link(3, 6, pl_pmt,              "rgba(139, 92, 246, 0.45)")
        add_link(3, 7, other_int_m,         "rgba(245, 158, 11, 0.45)")
        add_link(3, 8, max(0.0, free_cf_m), "rgba(234, 179, 8, 0.55)")

        fig_sankey = go.Figure(data=[go.Sankey(
            node=dict(pad=18, thickness=18, line=dict(color="#1e293b", width=0.5), label=labels, color=node_colors),
            link=dict(source=src, target=tgt, value=vals, color=l_colors)
        )])
        fig_sankey.update_layout(
            title="每月現金流向圖（單位：萬元 TWD）",
            height=400, template="plotly_dark",
            paper_bgcolor="#0f172a", plot_bgcolor="#111827",
            font=dict(size=12, color="#f8fafc"), margin=dict(l=15, r=15, t=50, b=20)
        )
        st.plotly_chart(fig_sankey, use_container_width=True)

    with col_right:
        ladder_df = pd.DataFrame([
            {"工具": "房貸增貸空間 (7成)", "可用額度(萬)": avail_mort_refi, "利率(%)": mort_rate, "顏色": "#06b6d4"},
            {"工具": f"底倉股票質押 ({safe_ltv}%安全)", "可用額度(萬)": avail_pledge_safe, "利率(%)": pledge_rate, "顏色": "#10b981"},
            {"工具": "保單貸款空間", "可用額度(萬)": avail_policy, "利率(%)": policy_rate, "顏色": "#8b5cf6"},
            {"工具": "個人信貸剩餘額度", "可用額度(萬)": avail_pl, "利率(%)": pl_rate, "顏色": "#ec4899"},
        ]).sort_values("利率(%)", ascending=False)

        fig_ladder = go.Figure()
        fig_ladder.add_trace(go.Bar(
            y=ladder_df["工具"], x=ladder_df["可用額度(萬)"], orientation="h",
            marker_color=ladder_df["顏色"],
            text=[f"{v:,.0f} 萬 (利率 {r:.2f}%)" for v, r in zip(ladder_df["可用額度(萬)"], ladder_df["利率(%)"])],
            textposition="auto"
        ))
        fig_ladder.update_layout(
            title="資金成本階梯與可動用備用額度（由低息至高息排序）",
            xaxis_title="剩餘可動用額度 (萬元 TWD)",
            height=400, template="plotly_dark",
            paper_bgcolor="#0f172a", plot_bgcolor="#111827", margin=dict(l=15, r=25, t=50, b=40)
        )
        fig_ladder.update_xaxes(gridcolor="rgba(148, 163, 184, 0.12)")
        st.plotly_chart(fig_ladder, use_container_width=True)

    # --- 底部：資金活用診斷與「股災 -40% + 升息 + 短債匯損」三重壓力測試 ---
    st.divider()
    st.subheader(f"🧭 資金活用診斷與三重壓力測試（股災 -40% ＋ 升息 +{rate_hike_pct:.2f}% ＋ 短債匯損 -{fx_drop_pct:.0f}%）")

    diag_l, diag_r = st.columns([1.05, 1.3])

    eq1x_base = (last_bar["base_tw_1x"] + last_bar["base_us_1x"]) / 1e4
    bond_base = last_bar["base_bond"] / 1e4
    eq2x_base = (last_bar["base_tw_2x"] + last_bar["base_us_2x"]) / 1e4 if include_2x_base else 0.0
    crash40_col = eq1x_base * 0.60 + bond_base * (1 - fx_drop_pct / 100.0) + eq2x_base * 0.20
    crash40_mr = (crash40_col / pledge_used * 100.0) if pledge_used > 0 else 999.0

    # 計算升息 +rate_hike_pct 後的月付金與 DTI
    stressed_mort_pmt = calc_pmt_wan(mort_bal, mort_rate + rate_hike_pct, mort_yrs * 12, grace_period=mort_grace)
    stressed_pledge_int = pledge_used * ((pledge_rate + rate_hike_pct) / 100.0) / 12.0
    stressed_debt_pmt = stressed_mort_pmt + pl_pmt + stressed_pledge_int + policy_int_m
    stressed_dti = (stressed_debt_pmt / total_income_m * 100.0) if total_income_m > 0 else 0.0
    extra_pmt_hike = stressed_debt_pmt - total_debt_pmt_m

    # 三重壓力下的 6 個月現金流防禦（假設租金短少 30%、股息減半、升息生效、短債匯損）
    stressed_monthly_need = max(0.0, (living_m + stressed_debt_pmt) - (salary_m + rent_m * 0.7 + div_m * 0.5))
    liquid_buffer_wan = cash_res + (last_opt["v_bond"] / 1e4) * (1 - fx_drop_pct / 100.0)
    months_survived = (liquid_buffer_wan / stressed_monthly_need) if stressed_monthly_need > 0 else 99.0

    with diag_l:
        st.markdown("#### 🩺 三重壓力健檢燈號")
        b1, b2 = st.columns(2)
        if stressed_dti < 45:
            b1.success(f"🟢 升息後 DTI 安全\n\n{stressed_dti:.1f}%（月增 +{extra_pmt_hike:.2f}萬）")
        else:
            b1.warning(f"🟡 升息後 DTI 偏高\n\n{stressed_dti:.1f}%（月增 +{extra_pmt_hike:.2f}萬）")

        if crash40_mr >= 130:
            mr_txt = "無質押負債" if pledge_used == 0 else f"維持率 {crash40_mr:.0f}%"
            b2.success(f"🟢 股災+匯損過關\n\n{mr_txt}")
        else:
            b2.error(f"🔴 股災+匯損追繳\n\n維持率 {crash40_mr:.0f}%")

        b3, b4 = st.columns(2)
        if real_leverage <= target_lev_range[1]:
            b3.success(f"🟢 真實槓桿合規\n\n{real_leverage:.2f}x（目標≤{target_lev_range[1]:.1f}x）")
        else:
            b3.warning(f"🟡 槓桿高於階段目標\n\n{real_leverage:.2f}x（目標≤{target_lev_range[1]:.1f}x）")

        if months_survived >= 6:
            surv_txt = "現金流自給自足" if stressed_monthly_need == 0 else f"可撐 {months_survived:.1f} 個月"
            b4.success(f"🟢 6個月防禦達標\n\n{surv_txt}")
        else:
            b4.error(f"🔴 預備金不足\n\n僅可撐 {months_survived:.1f} 個月")

    with diag_r:
        st.markdown("#### 💡 動態資金活用與債務優化建議")
        suggestions = []

        if pl_bal > 0:
            best_alt_rate = min(mort_rate, pledge_rate)
            best_alt_name = "房貸轉增貸" if mort_rate <= pledge_rate else "底倉股票質押"
            best_alt_avail = avail_mort_refi if mort_rate <= pledge_rate else avail_pledge_safe
            if pl_rate - best_alt_rate >= 0.5 and best_alt_avail >= 10:
                swap_amt_diag = min(pl_bal, best_alt_avail)
                yearly_int_save = swap_amt_diag * ((pl_rate - best_alt_rate) / 100.0)
                new_int_only_m = swap_amt_diag * (best_alt_rate / 100.0) / 12.0
                old_part_pmt = pl_pmt * (swap_amt_diag / pl_bal)
                cf_release_m = old_part_pmt - new_int_only_m
                suggestions.append(
                    f"**【高息換低息】** 信貸利率（{pl_rate:.2f}%）高於 {best_alt_name}（{best_alt_rate:.2f}%）。"
                    f"若以 {best_alt_name} 置換 **{swap_amt_diag:,.0f} 萬** 信貸，每年可省息約 **{yearly_int_save:,.1f} 萬**，"
                    f"並釋放每月約 **{cf_release_m:,.2f} 萬** 現金流投入存股。"
                )

        max_s = max(latest["tw_S"], latest["us_S"])
        min_s = min(latest["tw_S"], latest["us_S"])

        if fire_pct >= 100.0:
            suggestions.append(
                f"**【FIRE 退場啟動】** 淨資產已達成 {fire_pct:.1f}% 目標！建議趁市場反彈陸續解除正二與質押部位，"
                f"鎖定終身自由現金流，避免退休前夕遭遇報酬順序風險。"
            )
        elif max_s >= opt_delev:
            suggestions.append(
                f"**【高檔養額度】** 目前市場位於相對高檔（台 S={latest['tw_S']:+.2f} / 美 S={latest['us_S']:+.2f}），"
                f"建議**不新增借款**，優先將多餘現金流或正二收割資金用於降低高息債務或累積 `00865B` 短債。"
            )
        elif min_s <= opt_rescue1:
            if stressed_dti < 45 and crash40_mr >= 140 and avail_pledge_safe >= 20:
                suggestions.append(
                    f"**【低檔啟動備用子彈】** 市場觸及低檔救援區（台 S={latest['tw_S']:+.2f} / 美 S={latest['us_S']:+.2f}），"
                    f"且三重壓力測試皆過關；若短債池已打完，可評估分批動用底倉安全質押額度（剩餘可用 **{avail_pledge_safe:,.0f} 萬**）。"
                )
            else:
                suggestions.append(
                    "**【低檔風控優先】** 雖已進入低檔區，但升息後負債比或質押維持率緩衝偏緊，建議僅動用 `00865B` 短債與月薪餘裕抄底，暫勿擴大融資。"
                )
        else:
            suggestions.append(
                f"**【常態複利運轉】** 目前處於常態緩衝區（台 S={latest['tw_S']:+.2f} / 美 S={latest['us_S']:+.2f}），"
                f"維持每月自由現金流（**{free_cf_m:,.2f} 萬**）紀律存股，保留總計 **{avail_mort_refi + avail_pledge_safe + avail_policy:,.0f} 萬** 備用融資額度待股災運用。"
            )

        if pledge_used > 0 and crash40_mr < 140:
            need_backup = max(0.0, pledge_used * 1.40 - crash40_col)
            suggestions.append(
                f"**【維持率防線提醒】** 若遇 -40% 股災併發 -{fx_drop_pct:.0f}% 匯損，現有質押維持率將降至 {crash40_mr:.0f}%；"
                f"建議預留至少 **{need_backup:,.0f} 萬** 保單貸款額度（目前可用 {avail_policy:,.0f} 萬）或現金作為緊急補保證金備胎。"
            )

        for s_item in suggestions:
            st.info(s_item)

    # --- 底部延伸：置換前 vs 置換後 詳細月付金與年化報酬試算對比表 ---
    st.divider()
    st.subheader("🔄 債務置換試算：「置換前 vs 置換後」月付金與年化報酬對比")

    if pl_bal <= 0:
        st.info("目前個人信貸餘額為 0 萬，無需進行高息信貸置換。")
    else:
        sw1, sw2, sw3, sw4 = st.columns([1.3, 1.2, 1.2, 1.0])
        with sw1:
            swap_tool = st.radio(
                "選擇置換資金來源：",
                ["底倉股票質押 (僅繳息)", "房貸轉增貸 (依房貸設定)"],
                horizontal=True,
                key="swap_tool_radio"
            )
        is_pledge_swap = swap_tool.startswith("底倉股票質押")
        tool_avail = avail_pledge_safe if is_pledge_swap else avail_mort_refi
        tool_rate = pledge_rate if is_pledge_swap else mort_rate
        max_swap_amt = min(pl_bal, tool_avail)

        if max_swap_amt < 1.0:
            st.warning(f"「{swap_tool}」目前剩餘安全可用額度為 {tool_avail:,.1f} 萬，不足以進行試算，請切換另一融資工具或調整額度。")
        else:
            with sw2:
                swap_amt = st.slider(
                    f"置換金額 (萬｜上限 {max_swap_amt:,.0f} 萬)",
                    min_value=1.0,
                    max_value=float(round(max_swap_amt, 1)),
                    value=float(round(max_swap_amt, 1)),
                    step=1.0,
                    key="swap_amt_slider"
                )
            with sw3:
                exp_ann_ret = st.slider(
                    "釋放資金再投資預期年化報酬 (%)",
                    min_value=3.0, max_value=18.0, value=8.0, step=0.5,
                    key="swap_ret_slider"
                )
            with sw4:
                sim_years = st.slider(
                    "複利試算年限 (年)",
                    min_value=1, max_value=15, value=max(1, min(15, round(pl_months / 12))), step=1,
                    key="swap_yrs_slider"
                )

            rem_pl_bal = max(0.0, pl_bal - swap_amt)
            rem_pl_pmt = calc_pmt_wan(rem_pl_bal, pl_rate, pl_months, grace_period=False)

            if is_pledge_swap:
                added_pmt = swap_amt * (pledge_rate / 100.0) / 12.0
                new_pledge_used = pledge_used + swap_amt
                new_crash40_mr = (crash40_col / new_pledge_used * 100.0) if new_pledge_used > 0 else 999.0
            else:
                added_pmt = calc_pmt_wan(swap_amt, mort_rate, mort_yrs * 12, grace_period=mort_grace)
                new_pledge_used = pledge_used
                new_crash40_mr = crash40_mr

            after_total_debt_pmt = total_debt_pmt_m - (pl_pmt - rem_pl_pmt) + added_pmt
            after_free_cf = total_income_m - living_m - after_total_debt_pmt
            after_dti = (after_total_debt_pmt / total_income_m * 100.0) if total_income_m > 0 else 0.0

            monthly_cf_released = after_free_cf - free_cf_m
            annual_int_saved = swap_amt * ((pl_rate - tool_rate) / 100.0)
            net_spread_pct = exp_ann_ret - tool_rate

            r_m = (exp_ann_ret / 100.0) / 12.0
            n_m = sim_years * 12
            if monthly_cf_released > 0:
                fv_reinvest = monthly_cf_released * (((1 + r_m) ** n_m - 1) / r_m) if r_m > 0 else monthly_cf_released * n_m
                total_contrib = monthly_cf_released * n_m
                reinvest_profit = fv_reinvest - total_contrib
            else:
                fv_reinvest, total_contrib, reinvest_profit = 0.0, 0.0, 0.0

            m1, m2, m3 = st.columns(3)
            m1.metric("每月多釋放現金流", f"{monthly_cf_released:+,.2f} 萬 / 月", f"每年增加 {monthly_cf_released*12:+,.1f} 萬")
            m2.metric("每年直接省下利息", f"{annual_int_saved:+,.2f} 萬 / 年", f"利率差 {pl_rate - tool_rate:+.2f}%｜套利利差 {net_spread_pct:+.2f}%")
            m3.metric(f"{sim_years} 年釋放資金複利總值", f"{fv_reinvest:,.1f} 萬", f"投入 {total_contrib:,.1f} 萬｜純複利獲利 +{reinvest_profit:,.1f} 萬")

            mr_before_str = "無質押" if pledge_used == 0 else f"{crash40_mr:.0f}%"
            mr_after_str = "無質押" if new_pledge_used == 0 else f"{new_crash40_mr:.0f}%"
            mr_diff_str = "不變" if not is_pledge_swap else (
                f"{new_crash40_mr - crash40_mr:+.0f}%" if pledge_used > 0 else f"降至 {new_crash40_mr:.0f}%"
            )

            compare_df = pd.DataFrame([
                {"評估項目": "信貸餘額 (萬)", "置換前 (現況)": f"{pl_bal:,.1f}", "置換後 (模擬)": f"{rem_pl_bal:,.1f}", "差異 / 優化效益": f"{-swap_amt:+,.1f} 萬"},
                {"評估項目": "信貸月付金 (萬/月)", "置換前 (現況)": f"{pl_pmt:,.2f}", "置換後 (模擬)": f"{rem_pl_pmt:,.2f}", "差異 / 優化效益": f"{rem_pl_pmt - pl_pmt:+,.2f} 萬"},
                {"評估項目": f"新增 {swap_tool[:6]} 月付金 (萬/月)", "置換前 (現況)": "0.00", "置換後 (模擬)": f"{added_pmt:,.2f}", "差異 / 優化效益": f"+{added_pmt:,.2f} 萬 (利率 {tool_rate:.2f}%)"},
                {"評估項目": "總月繳負債合計 (萬/月)", "置換前 (現況)": f"{total_debt_pmt_m:,.2f}", "置換後 (模擬)": f"{after_total_debt_pmt:,.2f}", "差異 / 優化效益": f"{after_total_debt_pmt - total_debt_pmt_m:+,.2f} 萬"},
                {"評估項目": "每月自由現金流 / 存股餘裕 (萬/月)", "置換前 (現況)": f"{free_cf_m:,.2f}", "置換後 (模擬)": f"{after_free_cf:,.2f}", "差異 / 優化效益": f"{monthly_cf_released:+,.2f} 萬"},
                {"評估項目": "負債收支比 DTI (%)", "置換前 (現況)": f"{dti_pct:.1f}%", "置換後 (模擬)": f"{after_dti:.1f}%", "差異 / 優化效益": f"{after_dti - dti_pct:+.1f}%"},
                {"評估項目": "該筆債務首年利息支出 (萬/年)", "置換前 (現況)": f"{swap_amt * pl_rate / 100:,.2f}", "置換後 (模擬)": f"{swap_amt * tool_rate / 100:,.2f}", "差異 / 優化效益": f"省息 {annual_int_saved:,.2f} 萬/年"},
                {"評估項目": f"股災 -40% + 匯損 -{fx_drop_pct:.0f}% 質押維持率", "置換前 (現況)": mr_before_str, "置換後 (模擬)": mr_after_str, "差異 / 優化效益": mr_diff_str},
                {"評估項目": f"釋放現金流定期定額 {sim_years} 年終值 (年化 {exp_ann_ret:.1f}%)", "置換前 (現況)": "0.0 萬", "置換後 (模擬)": f"{fv_reinvest:,.1f} 萬", "差異 / 優化效益": f"淨利差 {net_spread_pct:+.2f}%｜純獲利 +{reinvest_profit:,.1f} 萬"},
            ])
            st.dataframe(compare_df, use_container_width=True, hide_index=True)

            if is_pledge_swap:
                st.caption("💡 提醒：股票質押為「僅繳息不還本」，每月釋放出的現金流包含原信貸的還本金；務必將該筆釋放資金確實投入複利資產，且確認股災+匯損後的維持率仍高於 130%。")
