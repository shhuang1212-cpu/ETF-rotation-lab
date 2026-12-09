


「PY」圖示
app
import os
import json
import datetime
import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

try:
    from google import genai
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

# ==========================================
# 1. 頁面設定與頂部「電腦版 / 手機版」切換
# ==========================================
st.set_page_config(
    page_title="財富自由決策中樞｜ETF 動態輪動 × AI 顧問",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="auto"
)

if "nav_page_state" not in st.session_state:
    st.session_state["nav_page_state"] = "🏠 今日決策總覽"

top_c1, top_c2 = st.columns([2.2, 1.0])
with top_c2:
    is_mobile = st.toggle(
        "📱 手機版模式",
        value=False,
        key="ui_mobile_toggle",
        help="開啟後自動改為單欄/雙欄大字排版，並將導覽移至頂部，免開側邊欄"
    )

mobile_css = """
    .block-container {
        padding-top: 4.2rem !important;
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
        padding-bottom: 2.5rem !important;
        max-width: 100% !important;
    }
    h1 { font-size: 1.5rem !important; }
    h2 { font-size: 1.22rem !important; }
    h3 { font-size: 1.08rem !important; }
    div[data-testid="stMetric"] { padding: 10px 12px !important; }
    div[data-testid="stMetricLabel"] > div { font-size: 0.78rem !important; }
    div[data-testid="stMetricValue"] > div { font-size: 1.25rem !important; }
    .stTabs [data-baseweb="tab"] { padding: 8px 12px !important; font-size: 0.85rem !important; }
""" if is_mobile else """
    .block-container { padding-top: 2.8rem; padding-bottom: 2.5rem; max-width: 1400px; }
"""

st.markdown(f"""
<style>
    {mobile_css}
    div[data-testid="stMetric"] {{
        background: linear-gradient(145deg, #111827, #1e293b);
        border: 1px solid rgba(148, 163, 184, 0.18);
        border-radius: 12px;
        padding: 14px 16px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2);
    }}
    div[data-testid="stMetricLabel"] > div {{ font-size: 0.85rem !important; color: #94a3b8 !important; }}
    div[data-testid="stMetricValue"] > div {{ font-size: 1.55rem !important; font-weight: 700 !important; color: #f8fafc !important; }}
    .stTabs [data-baseweb="tab-list"] {{ gap: 6px; overflow-x: auto; flex-wrap: nowrap; }}
    .stTabs [data-baseweb="tab"] {{
        background-color: #111827;
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 8px;
        padding: 8px 14px;
        color: #cbd5e1;
        white-space: nowrap;
    }}
    .stTabs [aria-selected="true"] {{ background-color: #0f766e !important; border-color: #14b8a6 !important; color: #ffffff !important; }}
    section[data-testid="stSidebar"] {{ background-color: #0b1120; border-right: 1px solid rgba(148, 163, 184, 0.12); }}
    @media (max-width: 768px) {{
        .block-container {{ padding-top: 4.2rem !important; padding-left: 0.75rem !important; padding-right: 0.75rem !important; }}
        div[data-testid="stMetricValue"] > div {{ font-size: 1.25rem !important; }}
    }}
</style>
""", unsafe_allow_html=True)

def render_metrics(items):
    if is_mobile:
        for i in range(0, len(items), 2):
            cols = st.columns(2)
            for j, item in enumerate(items[i:i+2]):
                lbl, val, delta = item[0], item[1], item[2] if len(item) > 2 else None
                d_col = item[3] if len(item) > 3 else "normal"
                cols[j].metric(lbl, val, delta, delta_color=d_col)
    else:
        cols = st.columns(len(items))
        for j, item in enumerate(items):
            lbl, val, delta = item[0], item[1], item[2] if len(item) > 2 else None
            d_col = item[3] if len(item) > 3 else "normal"
            cols[j].metric(lbl, val, delta, delta_color=d_col)

def show_chart(fig, mobile_height=None):
    if is_mobile:
        upd = dict(
            margin=dict(l=12, r=12, t=55, b=28),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5, font=dict(size=10))
        )
        if mobile_height:
            upd["height"] = mobile_height
        fig.update_layout(**upd)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    else:
        st.plotly_chart(fig, use_container_width=True)

# ==========================================
# 2. 固定策略常數與設定檔管理
# ==========================================
start_date = datetime.date(2016, 12, 1)
end_date = datetime.date.today() + datetime.timedelta(days=1)
initial_capital = 1_000_000
fee_rate = 0.05 / 100
tax_rate = 0.10 / 100
enable_pool_cap = True

opt_delev = 1.80
opt_relev = 0.20
opt_harvest_tw = 2.20
opt_harvest_us = 2.00
opt_rescue1 = -1.20
opt_rescue2 = -1.80
dca_bond_th = 1.20
dca_1x_th = 0.50
dca_2x_low = -0.80
dca_2x_disc = 0.05
dca_boost_th = -0.90
dca_boost_disc = 0.10

CONFIG_FILE = "finance_config.json"
VIXTWN_CSV_FILE = "vixtwn.csv"

KNOWN_ETF_ATTRS = {
    "0050":   {"lev": "1x", "foreign": False},
    "006208": {"lev": "1x", "foreign": False},
    "00662":  {"lev": "1x", "foreign": True},
    "00685L": {"lev": "2x", "foreign": False},
    "00631L": {"lev": "2x", "foreign": False},
    "00670L": {"lev": "2x", "foreign": True},
    "00865B": {"lev": "1x", "foreign": True},
    "00830":  {"lev": "1x", "foreign": True},
    "00757":  {"lev": "1x", "foreign": True},
    "0056":   {"lev": "1x", "foreign": False},
    "00878":  {"lev": "1x", "foreign": False},
    "00919":  {"lev": "1x", "foreign": False},
    "00929":  {"lev": "1x", "foreign": False},
    "00935":  {"lev": "1x", "foreign": False},
    "00713":  {"lev": "1x", "foreign": False},
}

DEFAULT_FIN_CONFIG = {
    "salary_monthly": 12.0,
    "rent_monthly": 3.5,
    "div_0050_pct": 1.9,
    "div_bond_pct": 0.0,
    "living_expense": 5.5,
    "fire_multiple": 25,
    "rate_hike_pct": 1.0,
    "fx_drop_pct": 5.0,
    "safe_ltv": 40,
    "include_2x_base": False,
    "use_real_holdings": True,
    "pledge_used": 100.0,
    "pledge_rate": 2.65,
    "cash_reserve": 60.0,
    "mortgages": [
        {"名稱": "自住房貸", "房屋估值(萬)": 1800.0, "原始貸款(萬)": 900.0, "起貸日期": "2023-01-01", "年期(年)": 30, "寬限期(年)": 3, "年利率(%)": 2.25}
    ],
    "personal_loans": [
        {"名稱": "信貸A", "原始貸款(萬)": 120.0, "起貸日期": "2025-01-01", "總期數(月)": 84, "寬限期(月)": 0, "年利率(%)": 3.80}
    ],
    "policy_loans": [
        {"保單名稱": "儲蓄險保單A", "可貸總額度(萬)": 150.0, "目前已借(萬)": 0.0, "起貸日期": "2026-01-01", "年利率(%)": 3.50}
    ],
    "holdings": [
        {"代號": "0050",   "持有張數": 10.0, "質押張數": 10.0, "槓桿倍數": "1x", "配息頻率": "半年配", "配息月份": "1,7", "年化配息率(%)": 1.9, "海外免健保": False},
        {"代號": "00662",  "持有張數": 15.0, "質押張數": 15.0, "槓桿倍數": "1x", "配息頻率": "不配息", "配息月份": "",    "年化配息率(%)": 0.0, "海外免健保": True},
        {"代號": "00685L", "持有張數": 10.0, "質押張數": 0.0,  "槓桿倍數": "2x", "配息頻率": "不配息", "配息月份": "",    "年化配息率(%)": 0.0, "海外免健保": False},
        {"代號": "00670L", "持有張數": 10.0, "質押張數": 0.0,  "槓桿倍數": "2x", "配息頻率": "不配息", "配息月份": "",    "年化配息率(%)": 0.0, "海外免健保": True},
        {"代號": "00865B", "持有張數": 20.0, "質押張數": 20.0, "槓桿倍數": "1x", "配息頻率": "不配息", "配息月份": "",    "年化配息率(%)": 0.0, "海外免健保": True},
    ]
}

SCALAR_INT_FIELDS = {"fire_multiple", "safe_ltv"}
SCALAR_BOOL_FIELDS = {"include_2x_base", "use_real_holdings"}
SCALAR_FLOAT_FIELDS = {
    "salary_monthly", "rent_monthly", "div_0050_pct", "div_bond_pct",
    "living_expense", "rate_hike_pct", "fx_drop_pct", "pledge_used",
    "pledge_rate", "cash_reserve"
}

def _to_date_str(val, fallback="2025-01-01"):
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return fallback
    if isinstance(val, (datetime.date, datetime.datetime, pd.Timestamp)):
        return val.strftime("%Y-%m-%d")
    try:
        return pd.to_datetime(str(val)).strftime("%Y-%m-%d")
    except Exception:
        return fallback

def sanitize_config(raw_cfg):
    clean = {}
    for k in SCALAR_FLOAT_FIELDS:
        try:
            clean[k] = float(raw_cfg.get(k, DEFAULT_FIN_CONFIG[k]))
        except Exception:
            clean[k] = DEFAULT_FIN_CONFIG[k]
    for k in SCALAR_INT_FIELDS:
        try:
            clean[k] = int(round(float(raw_cfg.get(k, DEFAULT_FIN_CONFIG[k]))))
        except Exception:
            clean[k] = DEFAULT_FIN_CONFIG[k]
    for k in SCALAR_BOOL_FIELDS:
        clean[k] = bool(raw_cfg.get(k, DEFAULT_FIN_CONFIG[k]))

    if "mortgages" in raw_cfg and isinstance(raw_cfg["mortgages"], list):
        clean["mortgages"] = [
            {
                "名稱": str(item.get("名稱") or "房貸"),
                "房屋估值(萬)": float(item.get("房屋估值(萬)", 0.0) or 0.0),
                "原始貸款(萬)": float(item.get("原始貸款(萬)", 0.0) or 0.0),
                "起貸日期": _to_date_str(item.get("起貸日期"), "2023-01-01"),
                "年期(年)": int(round(float(item.get("年期(年)", 30) or 30))),
                "寬限期(年)": int(round(float(item.get("寬限期(年)", 0) or 0))),
                "年利率(%)": float(item.get("年利率(%)", 2.25) or 2.25),
            }
            for item in raw_cfg["mortgages"] if isinstance(item, dict)
        ]
    elif "mortgage_bal" in raw_cfg:
        clean["mortgages"] = [{
            "名稱": "主要房貸",
            "房屋估值(萬)": float(raw_cfg.get("house_value", 1800.0)),
            "原始貸款(萬)": float(raw_cfg.get("mortgage_bal", 900.0)),
            "起貸日期": datetime.date.today().strftime("%Y-%m-%d"),
            "年期(年)": int(round(float(raw_cfg.get("mortgage_years", 25)))),
            "寬限期(年)": 3 if raw_cfg.get("mortgage_grace", False) else 0,
            "年利率(%)": float(raw_cfg.get("mortgage_rate", 2.25)),
        }]
    else:
        clean["mortgages"] = DEFAULT_FIN_CONFIG["mortgages"]

    if "personal_loans" in raw_cfg and isinstance(raw_cfg["personal_loans"], list):
        clean["personal_loans"] = [
            {
                "名稱": str(item.get("名稱") or "信貸"),
                "原始貸款(萬)": float(item.get("原始貸款(萬)", 0.0) or 0.0),
                "起貸日期": _to_date_str(item.get("起貸日期"), "2025-01-01"),
                "總期數(月)": int(round(float(item.get("總期數(月)", 84) or 84))),
                "寬限期(月)": int(round(float(item.get("寬限期(月)", 0) or 0))),
                "年利率(%)": float(item.get("年利率(%)", 3.80) or 3.80),
            }
            for item in raw_cfg["personal_loans"] if isinstance(item, dict)
        ]
    elif "personal_loan_bal" in raw_cfg and float(raw_cfg.get("personal_loan_bal", 0)) > 0:
        clean["personal_loans"] = [{
            "名稱": "主要信貸",
            "原始貸款(萬)": float(raw_cfg.get("personal_loan_bal", 120.0)),
            "起貸日期": datetime.date.today().strftime("%Y-%m-%d"),
            "總期數(月)": int(round(float(raw_cfg.get("personal_loan_months", 60)))),
            "寬限期(月)": 0,
            "年利率(%)": float(raw_cfg.get("personal_loan_rate", 3.80)),
        }]
    else:
        clean["personal_loans"] = DEFAULT_FIN_CONFIG["personal_loans"]

    if "policy_loans" in raw_cfg and isinstance(raw_cfg["policy_loans"], list):
        clean["policy_loans"] = [
            {
                "保單名稱": str(item.get("保單名稱") or "保單"),
                "可貸總額度(萬)": float(item.get("可貸總額度(萬)", 0.0) or 0.0),
                "目前已借(萬)": float(item.get("目前已借(萬)", 0.0) or 0.0),
                "起貸日期": _to_date_str(item.get("起貸日期"), "2026-01-01"),
                "年利率(%)": float(item.get("年利率(%)", 3.50) or 3.50),
            }
            for item in raw_cfg["policy_loans"] if isinstance(item, dict)
        ]
    elif "policy_limit" in raw_cfg:
        clean["policy_loans"] = [{
            "保單名稱": "主要保單",
            "可貸總額度(萬)": float(raw_cfg.get("policy_limit", 150.0)),
            "目前已借(萬)": float(raw_cfg.get("policy_used", 0.0)),
            "起貸日期": datetime.date.today().strftime("%Y-%m-%d"),
            "年利率(%)": float(raw_cfg.get("policy_rate", 3.50)),
        }]
    else:
        clean["policy_loans"] = DEFAULT_FIN_CONFIG["policy_loans"]

    if "holdings" in raw_cfg and isinstance(raw_cfg["holdings"], list):
        h_list = []
        for item in raw_cfg["holdings"]:
            if not isinstance(item, dict):
                continue
            sym = str(item.get("代號") or "").strip().upper()
            if not sym:
                continue
            lots = max(0.0, float(item.get("持有張數", 0.0) or 0.0))
            if "質押張數" in item and item.get("質押張數") is not None and not (isinstance(item.get("質押張數"), float) and np.isnan(item.get("質押張數"))):
                pledged_lots = min(lots, max(0.0, float(item.get("質押張數", 0.0) or 0.0)))
            else:
                pledged_lots = lots if bool(item.get("質押擔保品", False)) else 0.0
            h_list.append({
                "代號": sym,
                "持有張數": lots,
                "質押張數": pledged_lots,
                "槓桿倍數": str(item.get("槓桿倍數") or ("2x" if sym.endswith("L") else "1x")),
                "配息頻率": str(item.get("配息頻率") or "不配息"),
                "配息月份": str(item.get("配息月份") or "").strip(),
                "年化配息率(%)": float(item.get("年化配息率(%)", 0.0) or 0.0),
                "海外免健保": bool(item.get("海外免健保", sym.endswith("B"))),
            })
        clean["holdings"] = h_list
    else:
        clean["holdings"] = DEFAULT_FIN_CONFIG["holdings"]

    return clean

def load_finance_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return sanitize_config(json.load(f))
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

if "cfg" not in st.session_state:
    st.session_state["cfg"] = load_finance_config()
    st.session_state["last_uploaded_file_id"] = None
    st.session_state["ai_last_result"] = None

def calc_pmt_wan(principal_wan, annual_rate_pct, total_months, grace_period=False):
    if principal_wan <= 0:
        return 0.0
    r = (annual_rate_pct / 100.0) / 12.0
    if grace_period or total_months <= 0:
        return principal_wan * r
    if r == 0:
        return principal_wan / total_months
    return principal_wan * (r * (1 + r) ** total_months) / ((1 + r) ** total_months - 1)

def calc_loan_status(principal_wan, annual_rate_pct, total_months, grace_months, start_date_str, rate_hike_pct=0.0):
    today = pd.Timestamp.today().normalize()
    try:
        st_dt = pd.to_datetime(start_date_str)
    except Exception:
        st_dt = today

    grace_m = min(max(0, int(grace_months)), max(0, total_months - 1))
    grace_end_dt = st_dt + pd.DateOffset(months=grace_m)
    maturity_dt = st_dt + pd.DateOffset(months=int(total_months))

    if principal_wan <= 0 or total_months <= 0:
        return {"rem_bal": 0.0, "cur_pmt": 0.0, "post_grace_pmt": 0.0, "stressed_pmt": 0.0, "rem_months": 0, "in_grace": False, "grace_end_ym": "無", "maturity_ym": maturity_dt.strftime("%Y-%m")}

    elapsed = max(0, (today.year - st_dt.year) * 12 + (today.month - st_dt.month))
    if elapsed >= total_months:
        return {"rem_bal": 0.0, "cur_pmt": 0.0, "post_grace_pmt": 0.0, "stressed_pmt": 0.0, "rem_months": 0, "in_grace": False, "grace_end_ym": "已清償", "maturity_ym": maturity_dt.strftime("%Y-%m")}

    amort_months = total_months - grace_m
    r = max(0.0, annual_rate_pct / 100.0) / 12.0
    post_grace_pmt = calc_pmt_wan(principal_wan, annual_rate_pct, amort_months, grace_period=False)
    rem_months = total_months - elapsed

    if elapsed < grace_m:
        in_grace = True
        rem_bal = principal_wan
        cur_pmt = principal_wan * r
        stressed_pmt = rem_bal * (max(0.0, (annual_rate_pct + rate_hike_pct) / 100.0) / 12.0)
    else:
        in_grace = False
        k = elapsed - grace_m
        if r == 0:
            rem_bal = principal_wan * (1.0 - k / amort_months)
        else:
            rem_bal = principal_wan * (((1 + r) ** amort_months - (1 + r) ** k) / ((1 + r) ** amort_months - 1))
        rem_bal = max(0.0, rem_bal)
        cur_pmt = post_grace_pmt
        stressed_pmt = calc_pmt_wan(rem_bal, annual_rate_pct + rate_hike_pct, rem_months, grace_period=False)

    return {
        "rem_bal": rem_bal, "cur_pmt": cur_pmt, "post_grace_pmt": post_grace_pmt,
        "stressed_pmt": stressed_pmt, "rem_months": rem_months, "in_grace": in_grace,
        "grace_end_ym": grace_end_dt.strftime("%Y-%m") if grace_m > 0 else "無寬限期",
        "maturity_ym": maturity_dt.strftime("%Y-%m")
    }

def build_10y_payment_timeline(mortgages, personal_loans, other_int_m, horizon_months=120):
    base_month = pd.Timestamp.today().replace(day=1).normalize()
    months = [base_month + pd.DateOffset(months=i) for i in range(horizon_months)]

    def loan_pmt_at(principal, rate, total_m, grace_m, start_str, target_dt):
        if principal <= 0 or total_m <= 0:
            return 0.0
        try:
            st_dt = pd.to_datetime(start_str).replace(day=1)
        except Exception:
            st_dt = base_month
        elapsed = (target_dt.year - st_dt.year) * 12 + (target_dt.month - st_dt.month)
        if elapsed < 0 or elapsed >= total_m:
            return 0.0
        g_m = min(max(0, int(grace_m)), total_m - 1)
        if elapsed < g_m:
            return principal * (max(0.0, rate / 100.0) / 12.0)
        return calc_pmt_wan(principal, rate, total_m - g_m, grace_period=False)

    rows = []
    for dt in months:
        m_sum = sum(loan_pmt_at(m["原始貸款(萬)"], m["年利率(%)"], m["年期(年)"] * 12, m["寬限期(年)"] * 12, m["起貸日期"], dt) for m in mortgages)
        p_sum = sum(loan_pmt_at(p["原始貸款(萬)"], p["年利率(%)"], p["總期數(月)"], p["寬限期(月)"], p["起貸日期"], dt) for p in personal_loans)
        rows.append({"Date": dt, "房貸月付": round(m_sum, 3), "信貸月付": round(p_sum, 3), "質押與保單息": round(other_int_m, 3), "總月付金": round(m_sum + p_sum + other_int_m, 3)})
    tl_df = pd.DataFrame(rows).set_index("Date")

    end_limit = months[-1]
    milestones = []
    for m in mortgages:
        st_dt = pd.to_datetime(m["起貸日期"]).replace(day=1)
        if m["寬限期(年)"] > 0:
            g_dt = st_dt + pd.DateOffset(months=int(m["寬限期(年)"] * 12))
            if base_month <= g_dt <= end_limit:
                milestones.append((g_dt.strftime("%Y-%m"), f"⚠️ {m['名稱']} 寬限期結束"))
        mat_dt = st_dt + pd.DateOffset(months=int(m["年期(年)"] * 12))
        if base_month <= mat_dt <= end_limit:
            milestones.append((mat_dt.strftime("%Y-%m"), f"🎉 {m['名稱']} 全數清償"))

    for p in personal_loans:
        st_dt = pd.to_datetime(p["起貸日期"]).replace(day=1)
        if p["寬限期(月)"] > 0:
            g_dt = st_dt + pd.DateOffset(months=int(p["寬限期(月)"]))
            if base_month <= g_dt <= end_limit:
                milestones.append((g_dt.strftime("%Y-%m"), f"⚠️ {p['名稱']} 寬限期結束"))
        mat_dt = st_dt + pd.DateOffset(months=int(p["總期數(月)"]))
        if base_month <= mat_dt <= end_limit:
            milestones.append((mat_dt.strftime("%Y-%m"), f"🎉 {p['名稱']} 清償完畢"))

    milestones.sort(key=lambda x: x[0])
    return tl_df, milestones

@st.cache_data(ttl=1800)
def fetch_holding_market_info(symbols_tuple):
    info = {}
    cutoff = pd.Timestamp.today() - pd.Timedelta(days=370)
    for sym in symbols_tuple:
        if not sym:
            continue
        candidates = [sym] if ("." in sym or not sym[0].isdigit()) else [f"{sym}.TW", f"{sym}.TWO"]
        price, yield_pct, freq, months_str = 0.0, 0.0, "不配息", ""
        for tk in candidates:
            try:
                t = yf.Ticker(tk)
                hist = t.history(period="5d", auto_adjust=False)
                if hist.empty:
                    continue
                close_s = hist["Close"].dropna()
                if close_s.empty:
                    continue
                price = float(close_s.iloc[-1])

                divs = t.dividends
                if divs is not None and not divs.empty:
                    idx_naive = divs.index.tz_localize(None) if divs.index.tz is not None else divs.index
                    recent_divs = divs[idx_naive >= cutoff]
                    if not recent_divs.empty and price > 0:
                        total_div_1y = float(recent_divs.sum())
                        yield_pct = round((total_div_1y / price) * 100.0, 2)
                        recent_months = sorted({int(d.month) for d in recent_divs.index})
                        n_m = len(recent_months)
                        if n_m >= 10:
                            freq, months_str = "月配", "1,2,3,4,5,6,7,8,9,10,11,12"
                        elif n_m >= 3:
                            freq, months_str = "季配", ",".join(str(m) for m in recent_months)
                        elif n_m == 2:
                            freq, months_str = "半年配", ",".join(str(m) for m in recent_months)
                        elif n_m == 1:
                            freq, months_str = "年配", str(recent_months[0])
                break
            except Exception:
                continue
        info[sym] = {"price": price, "yield_pct": yield_pct, "freq": freq, "months_str": months_str}
    return info

def parse_payout_months(freq_str, months_str):
    if freq_str == "不配息":
        return []
    parsed = []
    if months_str:
        for tok in str(months_str).replace("、", ",").replace(" ", ",").split(","):
            tok = tok.strip()
            if tok.isdigit():
                m = int(tok)
                if 1 <= m <= 12 and m not in parsed:
                    parsed.append(m)
    if parsed:
        return sorted(parsed)
    return {"年配": [1], "半年配": [1, 7], "季配": [1, 4, 7, 10], "月配": list(range(1, 13))}.get(freq_str, [])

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
# 3. 導覽系統
# ==========================================
PAGES = ["🏠 今日決策總覽", "🤖 AI 財務顧問中樞", "🏦 金流、負債與置換", "📊 策略回測與圖表"]

if is_mobile:
    with top_c1:
        nav_page = st.selectbox("切換工作區", PAGES, key="nav_page_state", label_visibility="collapsed")

with st.sidebar:
    st.markdown("## 📈 財富自由決策中樞")
    st.caption("動態輪動 × 右肩鈍化 2.0 × AI 雙代理顧問")
    if not is_mobile:
        nav_page = st.radio("選擇工作區", PAGES, key="nav_page_state", label_visibility="collapsed")
    else:
        st.info("📱 目前為手機版模式，請直接於主畫面頂部切換分頁。")
    st.divider()

    with st.expander("💾 個人設定檔備份 / 還原", expanded=False):
        uploaded_cfg = st.file_uploader("⬆️ 上傳 .json 還原", type=["json"])
        if uploaded_cfg is not None:
            file_sig = f"{uploaded_cfg.name}_{uploaded_cfg.size}_{getattr(uploaded_cfg, 'file_id', '')}"
            if st.session_state.get("last_uploaded_file_id") != file_sig:
                try:
                    loaded = json.load(uploaded_cfg)
                    if isinstance(loaded, dict):
                        st.session_state["cfg"] = sanitize_config(loaded)
                        st.session_state["last_uploaded_file_id"] = file_sig
                        st.toast("✅ 已還原個人財務設定！", icon="🎉")
                        st.rerun()
                except Exception as e:
                    st.error(f"讀取失敗：{e}")
        cfg_json_str = json.dumps(st.session_state["cfg"], ensure_ascii=False, indent=2)
        st.download_button("⬇️ 下載設定檔 (.json)", data=cfg_json_str, file_name="finance_config.json", mime="application/json", use_container_width=True)

    try:
        secret_api_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        secret_api_key = ""

    with st.expander("🔑 Gemini AI 金鑰設定", expanded=False):
        user_api_key = st.text_input("臨時輸入 API Key（若已設 Secrets 可留空）", type="password", placeholder="AIza...")
        ai_model_name = st.selectbox("AI 模型選擇", ["gemini-2.5-flash", "gemini-2.5-pro"], index=0)

    active_api_key = user_api_key.strip() if user_api_key.strip() else secret_api_key
    if active_api_key and HAS_GENAI:
        st.caption("🟢 AI 雙代理引擎就緒")
    elif not HAS_GENAI:
        st.caption("🟡 尚未安裝 `google-genai` 套件")
    else:
        st.caption("⚪ 尚未設定 Gemini API Key")

# ==========================================
# 4. 資料引擎與回測核心 (十年無縫回補 + 右肩鈍化 2.0 + VIX 情緒燈號)
# ==========================================
def fix_split_anomaly(series, drop_threshold=-0.45):
    s = series.dropna().copy()
    if len(s) < 2:
        return s
    rets = s.pct_change()
    for dt in rets[rets < drop_threshold].index:
        loc = s.index.get_loc(dt)
        if loc > 0 and s.iloc[loc] > 0:
            ratio = round(s.iloc[loc - 1] / s.iloc[loc])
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

def calc_vix_daily_score(daily_s: pd.Series, window: int = 20) -> pd.Series:
    s = daily_s.dropna().sort_index()
    s = s[s > 0]
    if len(s) < 30:
        return pd.Series(dtype=float)
    x = np.log(s)
    z_20d = (x - x.rolling(window).mean()) / x.rolling(window).std()
    w_close = x.resample("W-FRI").last().dropna()
    mu_w = w_close.rolling(window).mean().shift(1).reindex(x.index, method="ffill")
    sd_w = w_close.rolling(window).std().shift(1).reindex(x.index, method="ffill")
    z_20w = (x - mu_w) / sd_w
    m_close = x.resample("ME").last().dropna()
    mu_m = m_close.rolling(window).mean().shift(1).reindex(x.index, method="ffill")
    sd_m = m_close.rolling(window).std().shift(1).reindex(x.index, method="ffill")
    z_20m = (x - mu_m) / sd_m
    return (0.50 * z_20d + 0.35 * z_20w + 0.15 * z_20m).replace([np.inf, -np.inf], np.nan).clip(-3.5, 3.5)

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

    for tgt_k, prx_k in [("tw_2x", "p_tw_2x"), ("us_1x", "qqq"), ("us_2x", "p_us_2x"), ("bond", "p_bond")]:
        if tgt_k in raw and prx_k in raw:
            raw[tgt_k] = backfill_series(raw[tgt_k], raw[prx_k])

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

        s_val = (0.65 * z20w + 0.35 * z20m_w).clip(-3.5, 3.5)
        ma5w = series_weekly.rolling(5).mean()
        s_peak4w = s_val.rolling(4).max()
        s_low4w = s_val.rolling(4).min()

        weekly[f"{prefix}_ma20w"] = ma20w
        weekly[f"{prefix}_sd20w"] = sd20w
        weekly[f"{prefix}_S"] = s_val
        # 策略 2.0 右肩鈍化／止跌確認指標
        weekly[f"{prefix}_ma5w"] = ma5w
        weekly[f"{prefix}_s_peak4w"] = s_peak4w
        weekly[f"{prefix}_s_low4w"] = s_low4w
        weekly[f"{prefix}_top_exhaust"] = ((s_val <= s_peak4w - 0.30) & (series_weekly < ma5w)).fillna(False)
        weekly[f"{prefix}_bot_exhaust"] = ((s_val >= s_low4w + 0.25) | (series_weekly > ma5w)).fillna(False)

    calc_indicators(daily_df["tw_1x"], weekly["tw_1x"], "tw")
    calc_indicators(daily_df["qqq"], weekly["qqq"], "us")

    def _dl_vix(ticker_sym):
        try:
            vdf = yf.download(ticker_sym, start=fetch_start, end=end_str, auto_adjust=False, progress=False)
            if vdf.empty:
                return pd.Series(dtype=float)
            if isinstance(vdf.columns, pd.MultiIndex):
                vdf = vdf.droplevel(1, axis=1)
            s = vdf["Close"].dropna()
            if s.index.tz is not None:
                s.index = s.index.tz_localize(None)
            return s[s > 0].sort_index()
        except Exception:
            return pd.Series(dtype=float)

    us_vix_daily = _dl_vix("^VXN")
    us_vix_score_daily = calc_vix_daily_score(us_vix_daily) if not us_vix_daily.empty else pd.Series(dtype=float)

    used_vixtwn = False
    tw_vix_daily = pd.Series(dtype=float)
    if os.path.exists(VIXTWN_CSV_FILE):
        try:
            twn_df = pd.read_csv(VIXTWN_CSV_FILE, parse_dates=["Date"]).set_index("Date")
            tw_vix_daily = pd.to_numeric(twn_df["Close"], errors="coerce").dropna().sort_index()
            if tw_vix_daily.index.tz is not None:
                tw_vix_daily.index = tw_vix_daily.index.tz_localize(None)
            tw_vix_daily = tw_vix_daily[tw_vix_daily > 0]
            used_vixtwn = not tw_vix_daily.empty
        except Exception:
            tw_vix_daily = pd.Series(dtype=float)

    if tw_vix_daily.empty:
        tw_vix_daily = _dl_vix("^VIX")
    tw_vix_score_daily = calc_vix_daily_score(tw_vix_daily) if not tw_vix_daily.empty else pd.Series(dtype=float)

    weekly["us_vix_raw"] = us_vix_daily.reindex(weekly.index, method="ffill") if not us_vix_daily.empty else np.nan
    weekly["us_vix_S"] = us_vix_score_daily.reindex(weekly.index, method="ffill") if not us_vix_score_daily.empty else np.nan
    weekly["tw_vix_raw"] = tw_vix_daily.reindex(weekly.index, method="ffill") if not tw_vix_daily.empty else np.nan
    weekly["tw_vix_S"] = tw_vix_score_daily.reindex(weekly.index, method="ffill") if not tw_vix_score_daily.empty else np.nan
    weekly["tw_vix_is_twn"] = used_vixtwn
    weekly["is_month_end"] = (weekly.index + pd.Timedelta(days=7)).month != weekly.index.month

    return weekly.loc[start_str:].dropna(subset=["tw_1x", "tw_2x", "us_1x", "us_2x", "bond", "qqq", "tw_S", "us_S"])

def run_backtest(df, mode="optimized", params=None, init_alloc=None, dca_tw=20_000.0, dca_us=20_000.0):
    p0 = df.iloc[0]
    asset_keys = ["tw_1x", "tw_2x", "us_1x", "us_2x", "bond"]

    if init_alloc is not None:
        total_init = sum(init_alloc.values())
        if mode == "baseline_1x":
            init_dollars = {"tw_1x": total_init * 0.50, "tw_2x": 0.0, "us_1x": total_init * 0.50, "us_2x": 0.0, "bond": 0.0}
        elif mode == "baseline_2x":
            init_dollars = {"tw_1x": 0.0, "tw_2x": total_init * 0.50, "us_1x": 0.0, "us_2x": total_init * 0.50, "bond": 0.0}
        else:
            init_dollars = {k: float(init_alloc.get(k, 0.0)) for k in asset_keys}
    else:
        total_init = initial_capital
        if mode == "baseline_1x":
            weights = {"tw_1x": 0.50, "tw_2x": 0.0, "us_1x": 0.50, "us_2x": 0.0, "bond": 0.0}
        elif mode == "baseline_2x":
            weights = {"tw_1x": 0.0, "tw_2x": 0.50, "us_1x": 0.0, "us_2x": 0.50, "bond": 0.0}
        else:
            weights = {"tw_1x": 0.20, "tw_2x": 0.20, "us_1x": 0.20, "us_2x": 0.20, "bond": 0.20}
        init_dollars = {k: total_init * w for k, w in weights.items()}

    shares = {k: init_dollars[k] / p0[k] for k in asset_keys}
    total_invested = total_init
    trade_count = 0
    history = []

    # 策略 2.0 專用冷卻計數器（單位：週）
    last_rebal_idx = {"tw": -10, "us": -10}
    last_harv_idx = {"tw": -10, "us": -10}

    def buy_asset(asset, amount, price):
        nonlocal trade_count
        if amount <= 0:
            return
        shares[asset] += (amount * (1 - fee_rate)) / price
        trade_count += 1

    def swap_asset(src, dst, dollar_amount, p_src, p_dst):
        nonlocal trade_count
        actual_sell = min(dollar_amount, shares[src] * p_src)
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

        # --- 月底定期定額 ---
        if row["is_month_end"] and (dca_tw > 0 or dca_us > 0):
            if mode == "baseline_1x":
                if dca_tw > 0:
                    buy_asset("tw_1x", dca_tw, row["tw_1x"]); total_invested += dca_tw
                if dca_us > 0:
                    buy_asset("us_1x", dca_us, row["us_1x"]); total_invested += dca_us
            elif mode == "baseline_2x":
                if dca_tw > 0:
                    buy_asset("tw_2x", dca_tw, row["tw_2x"]); total_invested += dca_tw
                if dca_us > 0:
                    buy_asset("us_2x", dca_us, row["us_2x"]); total_invested += dca_us
            elif mode == "optimized":
                for prefix, a1, a2, p_ref, dca_amt in [("tw", "tw_1x", "tw_2x", row["tw_1x"], dca_tw), ("us", "us_1x", "us_2x", row["qqq"], dca_us)]:
                    if dca_amt <= 0:
                        continue
                    dca_boost_amt = dca_amt * 1.5
                    s, mu = row[f"{prefix}_S"], row[f"{prefix}_ma20w"]
                    if s > params["dca_bond"]:
                        buy_asset("bond", dca_amt, row["bond"]); total_invested += dca_amt; ev[f"{prefix}_dca_bond"] = True
                    elif params["dca_1x"] < s <= params["dca_bond"]:
                        buy_asset(a1, dca_amt, row[a1]); total_invested += dca_amt; ev[f"{prefix}_dca_1x"] = True
                    elif s <= params["dca_boost"] and p_ref < mu * (1 - params["dca_boost_disc"]):
                        buy_asset(a2, dca_boost_amt, row[a2]); total_invested += dca_boost_amt; ev[f"{prefix}_dca_boost"] = True
                    elif s <= params["dca_1x"] and p_ref < mu * (1 - params["dca_2x_disc"]):
                        buy_asset(a2, dca_amt, row[a2]); total_invested += dca_amt; ev[f"{prefix}_dca_2x"] = True
                    else:
                        buy_asset(a1, dca_amt, row[a1]); total_invested += dca_amt; ev[f"{prefix}_dca_1x"] = True
            elif mode == "optimized_v2":
                # 策略 2.0 月存：高檔確認右肩鈍化且短債 < 20% 才買短債；中低檔 (<=0.80) 直接買正二；其餘買原型
                val_pre = {k: shares[k] * row[k] for k in shares}
                teq_pre = sum(val_pre.values())
                bond_w_pre = val_pre["bond"] / teq_pre if teq_pre > 0 else 0.0
                for prefix, a1, a2, p_ref, dca_amt in [("tw", "tw_1x", "tw_2x", row["tw_1x"], dca_tw), ("us", "us_1x", "us_2x", row["qqq"], dca_us)]:
                    if dca_amt <= 0:
                        continue
                    dca_boost_amt = dca_amt * 1.5
                    s, mu = row[f"{prefix}_S"], row[f"{prefix}_ma20w"]
                    s_peak = row.get(f"{prefix}_s_peak4w", s)
                    top_ex = bool(row.get(f"{prefix}_top_exhaust", False))
                    if s_peak >= params["delev"] and s > params["dca_bond"] and top_ex and bond_w_pre < 0.20:
                        buy_asset("bond", dca_amt, row["bond"]); total_invested += dca_amt; ev[f"{prefix}_dca_bond"] = True
                    elif s <= params["dca_boost"] and p_ref < mu * (1 - params["dca_boost_disc"]):
                        buy_asset(a2, dca_boost_amt, row[a2]); total_invested += dca_boost_amt; ev[f"{prefix}_dca_boost"] = True
                    elif s <= 0.80:
                        buy_asset(a2, dca_amt, row[a2]); total_invested += dca_amt; ev[f"{prefix}_dca_2x"] = True
                    else:
                        buy_asset(a1, dca_amt, row[a1]); total_invested += dca_amt; ev[f"{prefix}_dca_1x"] = True

        # --- 原版優化策略 (v1) 週輪動 ---
        if mode == "optimized":
            val = {k: shares[k] * row[k] for k in shares}
            total_eq = sum(val.values())

            if total_eq > 0 and i % 2 == 0:
                for prefix, a1, a2, p_ref in [("tw", "tw_1x", "tw_2x", row["tw_1x"]), ("us", "us_1x", "us_2x", row["qqq"])]:
                    if prefix == "tw" and row["tw_lock"]:
                        continue
                    val = {k: shares[k] * row[k] for k in shares}
                    total_eq = sum(val.values())
                    if total_eq <= 0:
                        continue
                    s, mu, step = row[f"{prefix}_S"], row[f"{prefix}_ma20w"], total_eq * 0.05
                    if s >= params["delev"] and p_ref > mu:
                        if swap_asset(a2, a1, min(step, max(0, val[a2] - total_eq * 0.10)), row[a2], row[a1]):
                            ev[f"{prefix}_down"] = True
                    elif s <= params["relev"] and p_ref < mu:
                        bond_w_now = val["bond"] / total_eq
                        if bond_w_now > 0.20:
                            if swap_asset("bond", a2, min(step, max(0, val["bond"] - total_eq * 0.05)), row["bond"], row[a2]):
                                ev[f"{prefix}_up"] = True
                        else:
                            if swap_asset(a1, a2, min(step, max(0, val[a1] - total_eq * 0.10)), row[a1], row[a2]):
                                ev[f"{prefix}_up"] = True

                if params.get("enable_pool_cap", True):
                    val = {k: shares[k] * row[k] for k in shares}
                    total_eq = sum(val.values())
                    if total_eq > 0:
                        if (val["tw_1x"] + val["tw_2x"]) / total_eq > 0.45 and not row["tw_lock"]:
                            swap_asset("tw_1x", "us_1x", min(total_eq * 0.05, max(0, val["tw_1x"] - total_eq * 0.10)), row["tw_1x"], row["us_1x"])
                        elif (val["us_1x"] + val["us_2x"]) / total_eq > 0.45:
                            swap_asset("us_1x", "tw_1x", min(total_eq * 0.05, max(0, val["us_1x"] - total_eq * 0.10)), row["us_1x"], row["tw_1x"])

            val = {k: shares[k] * row[k] for k in shares}
            total_eq = sum(val.values())
            if total_eq > 0:
                bond_w = val["bond"] / total_eq

                for prefix, a2, harv_th in [("tw", "tw_2x", params["harvest_tw"]), ("us", "us_2x", params["harvest_us"])]:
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

        # --- 策略 2.0 (右肩鈍化 × 動態曝險) 週輪動 ---
        elif mode == "optimized_v2":
            val = {k: shares[k] * row[k] for k in shares}
            total_eq = sum(val.values())

            if total_eq > 0:
                for prefix, a1, a2, p_ref in [("tw", "tw_1x", "tw_2x", row["tw_1x"]), ("us", "us_1x", "us_2x", row["qqq"])]:
                    if prefix == "tw" and row["tw_lock"]:
                        continue
                    if (i - last_rebal_idx[prefix]) < 3:
                        continue  # 3 週冷卻期，大幅降低碎步過度交易
                    val = {k: shares[k] * row[k] for k in shares}
                    total_eq = sum(val.values())
                    if total_eq <= 0:
                        continue
                    s = row[f"{prefix}_S"]
                    mu = row[f"{prefix}_ma20w"]
                    s_peak = row.get(f"{prefix}_s_peak4w", s)
                    top_ex = bool(row.get(f"{prefix}_top_exhaust", False))
                    bot_ex = bool(row.get(f"{prefix}_bot_exhaust", False))

                    # 1. 右肩降槓桿：近期曾處高位階 (s_peak >= delev) 且跌破 5W MA、S 回落 >= 0.30；多頭趨勢保留至少 15% 正二底倉
                    if s_peak >= params["delev"] and s >= 0.80 and top_ex:
                        floor_2x = 0.15 if p_ref > mu else 0.10
                        step = total_eq * 0.075
                        if swap_asset(a2, a1, min(step, max(0, val[a2] - total_eq * floor_2x)), row[a2], row[a1]):
                            ev[f"{prefix}_down"] = True
                            last_rebal_idx[prefix] = i
                    # 2. 中低檔／健康回檔加槓桿：低檔 (<20W MA) 或多頭健康回檔 (S <= 0.45 且止跌確認) 快速補回正二
                    elif (s <= params["relev"] and p_ref < mu) or (s <= 0.45 and bot_ex):
                        step = total_eq * (0.10 if (s <= params["relev"] and bot_ex) else 0.075)
                        bond_w_now = val["bond"] / total_eq
                        if bond_w_now > 0.15:
                            if swap_asset("bond", a2, min(step, max(0, val["bond"] - total_eq * 0.05)), row["bond"], row[a2]):
                                ev[f"{prefix}_up"] = True
                                last_rebal_idx[prefix] = i
                        else:
                            if swap_asset(a1, a2, min(step, max(0, val[a1] - total_eq * 0.10)), row[a1], row[a2]):
                                ev[f"{prefix}_up"] = True
                                last_rebal_idx[prefix] = i

                # 區域池上限再平衡（放寬至 50% 且每 4 週檢視，保護底倉 >= 10%）
                if params.get("enable_pool_cap", True) and i % 4 == 0:
                    val = {k: shares[k] * row[k] for k in shares}
                    total_eq = sum(val.values())
                    if total_eq > 0:
                        if (val["tw_1x"] + val["tw_2x"]) / total_eq > 0.50 and not row["tw_lock"]:
                            swap_asset("tw_1x", "us_1x", min(total_eq * 0.075, max(0, val["tw_1x"] - total_eq * 0.10)), row["tw_1x"], row["us_1x"])
                        elif (val["us_1x"] + val["us_2x"]) / total_eq > 0.50:
                            swap_asset("us_1x", "tw_1x", min(total_eq * 0.075, max(0, val["us_1x"] - total_eq * 0.10)), row["us_1x"], row["tw_1x"])

            # 3. 右肩收割入短債 & 止跌加速抄底
            val = {k: shares[k] * row[k] for k in shares}
            total_eq = sum(val.values())
            if total_eq > 0:
                bond_w = val["bond"] / total_eq

                for prefix, a2, harv_th in [("tw", "tw_2x", params["harvest_tw"]), ("us", "us_2x", params["harvest_us"])]:
                    if prefix == "tw" and row["tw_lock"]:
                        continue
                    if (i - last_harv_idx[prefix]) < 3:
                        continue
                    s = row[f"{prefix}_S"]
                    s_peak = row.get(f"{prefix}_s_peak4w", s)
                    top_ex = bool(row.get(f"{prefix}_top_exhaust", False))
                    if s_peak >= harv_th and s >= 1.00 and top_ex and bond_w < 0.20:
                        harvest = min(total_eq * 0.075, val[a2] * 0.25, (0.20 - bond_w) * total_eq)
                        if swap_asset(a2, "bond", harvest, row[a2], row["bond"]):
                            ev[f"{prefix}_harvest"] = True
                            last_harv_idx[prefix] = i
                        val = {k: shares[k] * row[k] for k in shares}
                        bond_w = val["bond"] / sum(val.values())

                triggers_t1 = [(p, a2) for p, a2 in [("tw", "tw_2x"), ("us", "us_2x")] if row[f"{p}_S"] <= params["rescue1"]]
                triggers_t2 = [(p, a2) for p, a2 in [("tw", "tw_2x"), ("us", "us_2x")] if row[f"{p}_S"] <= params["rescue2"]]

                if triggers_t2 and bond_w > 0.05:
                    has_bot_ex = any(bool(row.get(f"{p}_bot_exhaust", False)) for p, _ in triggers_t2)
                    deploy = min(total_eq * (0.10 if has_bot_ex else 0.05), (bond_w - 0.05) * total_eq)
                    for p, a2 in triggers_t2:
                        if swap_asset("bond", a2, deploy / len(triggers_t2), row["bond"], row[a2]):
                            ev[f"{p}_rescue"] = True
                elif triggers_t1 and bond_w > 0.10:
                    has_bot_ex = any(bool(row.get(f"{p}_bot_exhaust", False)) for p, _ in triggers_t1)
                    deploy = min(total_eq * (0.10 if has_bot_ex else 0.05), (bond_w - 0.10) * total_eq)
                    for p, a2 in triggers_t1:
                        if swap_asset("bond", a2, deploy / len(triggers_t1), row["bond"], row[a2]):
                            ev[f"{p}_rescue"] = True

        final_val = {k: shares[k] * row[k] for k in shares}
        final_eq = sum(final_val.values())
        rec = {
            "Date": date, "Equity": final_eq, "Invested": total_invested,
            "w_tw_1x": final_val["tw_1x"] / final_eq if final_eq > 0 else 0.0,
            "w_tw_2x": final_val["tw_2x"] / final_eq if final_eq > 0 else 0.0,
            "w_us_1x": final_val["us_1x"] / final_eq if final_eq > 0 else 0.0,
            "w_us_2x": final_val["us_2x"] / final_eq if final_eq > 0 else 0.0,
            "w_bond":  final_val["bond"]  / final_eq if final_eq > 0 else 0.0,
            "v_tw_1x": final_val["tw_1x"], "v_tw_2x": final_val["tw_2x"],
            "v_us_1x": final_val["us_1x"], "v_us_2x": final_val["us_2x"],
            "v_bond":  final_val["bond"],
        }
        rec.update(ev)
        history.append(rec)

    res_df = pd.DataFrame(history).set_index("Date")
    cummax_eq = res_df["Equity"].cummax()
    res_df["Drawdown"] = np.where(cummax_eq > 0, (res_df["Equity"] - cummax_eq) / cummax_eq, 0.0)
    return res_df, trade_count

def calc_metrics(res_df, trade_count, name):
    valid_eq = res_df["Equity"].replace(0, np.nan).dropna()
    ret_series = valid_eq.pct_change().dropna()
    mdd = res_df["Drawdown"].min()
    inv_last = res_df["Invested"].iloc[-1]
    eq_last = res_df["Equity"].iloc[-1]
    total_roi = (eq_last / inv_last) - 1 if inv_last > 0 else 0.0
    ann_vol = ret_series.std() * np.sqrt(52) if len(ret_series) > 1 else 0.0
    sharpe = (ret_series.mean() * 52) / ann_vol if ann_vol > 0 else 0.0
    return {
        "策略名稱": name, "總投入本金 (萬)": round(inv_last / 10000, 1),
        "期末總資產 (萬)": round(eq_last / 10000, 1), "累積報酬率 (%)": round(total_roi * 100, 2),
        "最大回撤 MDD (%)": round(mdd * 100, 2), "年化波動率 (%)": round(ann_vol * 100, 2),
        "夏普值 (Sharpe)": round(sharpe, 2), "總交易次數": trade_count
    }

def plot_signal_chart(df_price, df_events, prefix, title_symbol, price_col, y_title, params,
                      view_mode="周_ETF轉換策略", dca_wan=2.0, show_ma5w=False, strat_tag=""):
    s_col, ma_col, ma5_col = f"{prefix}_S", f"{prefix}_ma20w", f"{prefix}_ma5w"
    harv_th = params["harvest_tw"] if prefix == "tw" else params["harvest_us"]
    tag_suffix = f"｜{strat_tag}" if strat_tag else ""
    top_title = f"{title_symbol} — Weekly Price & {view_mode}{tag_suffix}"
    bot_title = f"{title_symbol} — 每週四 S 值走勢"

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.09, row_heights=[0.66, 0.34], subplot_titles=(top_title, bot_title))
    regimes = np.where(df_price[s_col] >= params["relev"], "bull", np.where(df_price[s_col] <= params["rescue1"], "deep_bear", "neutral"))
    color_map = {"bull": "rgba(16, 185, 129, 0.07)", "neutral": "rgba(100, 116, 139, 0.08)", "deep_bear": "rgba(59, 130, 246, 0.16)"}
    dates, start_idx = df_price.index, 0
    for idx in range(1, len(dates)):
        if regimes[idx] != regimes[start_idx] or idx == len(dates) - 1:
            fig.add_vrect(x0=dates[start_idx], x1=dates[idx], fillcolor=color_map[regimes[start_idx]], layer="below", line_width=0, row=1, col=1)
            start_idx = idx

    fig.add_trace(go.Scatter(x=dates, y=df_price[price_col], name="週四收盤", line=dict(color="#f8fafc", width=1.8)), row=1, col=1)
    fig.add_trace(go.Scatter(x=dates, y=df_price[ma_col], name="20W MA", line=dict(color="#94a3b8", width=1.2, dash="dash")), row=1, col=1)
    if show_ma5w and ma5_col in df_price.columns:
        fig.add_trace(go.Scatter(x=dates, y=df_price[ma5_col], name="5W MA (右肩線)", line=dict(color="#22d3ee", width=1.1, dash="dot")), row=1, col=1)

    if view_mode == "周_ETF轉換策略":
        for mask_k, label, sym, col_hex in [
            ("up", "提升正二", "triangle-up", "#4ade80"),
            ("down", "調降正二", "triangle-down", "#f87171"),
            ("harvest", "00865B 收割入債", "diamond", "#60a5fa"),
            ("rescue", "00865B 賣債買正二", "diamond", "#facc15"),
        ]:
            m = df_events[f"{prefix}_{mask_k}"]
            fig.add_trace(go.Scatter(x=dates[m], y=df_price.loc[m, price_col], mode="markers", name=label, marker=dict(symbol=sym, size=9, color=col_hex, line=dict(color="#ffffff", width=0.6))), row=1, col=1)
        for yv, dash_t, col_hex in [(harv_th, "dash", "#f43f5e"), (params["delev"], "dot", "#fb923c"), (params["relev"], "dot", "#34d399"), (params["rescue1"], "dash", "#eab308"), (params["rescue2"], "dash", "#3b82f6")]:
            fig.add_hline(y=yv, line_dash=dash_t, line_color=col_hex, line_width=1.1, row=2, col=1)
    else:
        dca_lbl = f"{dca_wan:g}萬"
        boost_lbl = f"{dca_wan * 1.5:g}萬"
        for mask_k, label, sym, sz, col_hex in [
            ("dca_1x", f"月存 {dca_lbl}原型", "circle-open", 8, "#cbd5e1"),
            ("dca_2x", f"月存 {dca_lbl}正二", "circle", 7, "#2dd4bf"),
            ("dca_bond", f"月存 {dca_lbl}短債", "square", 7, "#93c5fd"),
            ("dca_boost", f"★ 加碼存 {boost_lbl}正二", "star", 13, "#f97316"),
        ]:
            m = df_events[f"{prefix}_{mask_k}"]
            fig.add_trace(go.Scatter(x=dates[m], y=df_price.loc[m, price_col], mode="markers", name=label, marker=dict(symbol=sym, size=sz, color=col_hex)), row=1, col=1)
        for yv, dash_t, col_hex in [(params["dca_bond"], "dash", "#93c5fd"), (params["dca_1x"], "dot", "#cbd5e1"), (params["dca_boost"], "dash", "#f97316")]:
            fig.add_hline(y=yv, line_dash=dash_t, line_color=col_hex, line_width=1.2, row=2, col=1)

    fig.add_trace(go.Scatter(x=dates, y=df_price[s_col], name="綜合積分 S", line=dict(color="#60a5fa", width=1.6)), row=2, col=1)
    fig.update_layout(height=620, template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", hovermode="x unified", legend=dict(orientation="h", yanchor="bottom", y=1.045, xanchor="center", x=0.5, font=dict(size=11)), margin=dict(l=50, r=25, t=95, b=35))
    fig.update_yaxes(title_text=y_title, gridcolor="rgba(148, 163, 184, 0.12)", row=1, col=1)
    fig.update_yaxes(title_text="S 值", gridcolor="rgba(148, 163, 184, 0.12)", row=2, col=1)
    return fig

def get_vix_leverage_light(vix_s):
    if pd.isna(vix_s):
        return "info", "⚪ 資料同步中", "暫無最新波動率數據，請依既有維持率紀律控管。"
    if vix_s >= 2.0:
        return "error", f"🔴 極度恐慌 ({vix_s:+.2f}σ)", "嚴禁恐慌砍倉；若維持率安全，可評估動用預留安全質押額度或場外資金分批進場。"
    elif vix_s >= 1.0:
        return "warning", f"🟠 恐慌升溫 ({vix_s:+.2f}σ)", "波動加劇，暫緩新增質押或拉高槓桿，優先緊盯維持率與現金流緩衝。"
    elif vix_s <= -1.0:
        return "warning", f"🟢 過度樂觀／安逸 ({vix_s:+.2f}σ)", "市場缺乏避險意識，切勿此時追高借錢或擴張質押；適合檢視並優先清償高息負債。"
    else:
        return "success", f"⚪ 情緒中性 ({vix_s:+.2f}σ)", "波動處於常態區間，維持既有質押成數與紀律輪動即可。"

def get_v2_signal_text(row, prefix, harv_th, bond_w_cur):
    s = row[f"{prefix}_S"]
    p_ref = row["tw_1x"] if prefix == "tw" else row["qqq"]
    mu = row[f"{prefix}_ma20w"]
    s_peak = row.get(f"{prefix}_s_peak4w", s)
    top_ex = bool(row.get(f"{prefix}_top_exhaust", False))
    bot_ex = bool(row.get(f"{prefix}_bot_exhaust", False))

    if s_peak >= harv_th and s >= 1.00 and top_ex:
        return f"🔴 右肩鈍化收割 (近4週峰 {s_peak:+.2f} ≥ {harv_th:.2f} 且轉弱)：收割 7.5% 正二入短債"
    elif s >= harv_th and not top_ex:
        return f"🚀 強勢主升段續抱 (S={s:+.2f} 站穩 5W MA 未鈍化)：暫緩減碼、續吃正二波段"
    elif s_peak >= opt_delev and s >= 0.80 and top_ex:
        return f"🟠 右肩降槓桿 (近4週峰 {s_peak:+.2f} 且轉弱)：轉 7.5% 正二回原型"
    elif s >= opt_delev and not top_ex:
        return f"🚀 高檔多頭慣性 (S={s:+.2f} 未鈍化)：續抱正二觀察，等待轉弱再減碼"
    elif s <= opt_rescue2:
        step_txt = "10% (止跌確認加速)" if bot_ex else "5% (基礎抄底)"
        return f"🔵 極低檔二階 (S ≤ {opt_rescue2:.2f})：賣短債(留5%)抄底正二 {step_txt}"
    elif s <= opt_rescue1:
        step_txt = "10% (止跌確認加速)" if bot_ex else "5% (基礎抄底)"
        return f"🔵 低檔一階 (S ≤ {opt_rescue1:.2f})：賣短債(留10%)抄底正二 {step_txt}"
    elif (s <= opt_relev and p_ref < mu) or (s <= 0.45 and bot_ex):
        step_txt = "10% (止跌加速)" if (s <= opt_relev and bot_ex) else "7.5%"
        src_txt = f"由短債（現 {bond_w_cur*100:.1f}% > 15%）轉 {step_txt} 進正二" if bond_w_cur > 0.15 else f"由原型轉 {step_txt} 進正二"
        cond_txt = f"S ≤ +{opt_relev:.2f} 且 < 20W MA" if (s <= opt_relev and p_ref < mu) else "健康回檔 S ≤ +0.45 且止跌確認"
        return f"🟢 加槓桿 ({cond_txt})：{src_txt}"
    else:
        return "⚪ 緩衝觀望區：維持現有部位（不換倉）"

# ==========================================
# 5. 核心計算管線
# ==========================================
with st.spinner("正在同步市場資料、真實持股報價與個人財務快照..."):
    data = fetch_and_prepare_data(start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"))

if data.empty:
    st.error("無法取得指定區間的資料，請確認日期範圍或網路連線。")
    st.stop()

opt_params = {
    "enable_pool_cap": enable_pool_cap, "delev": opt_delev, "relev": opt_relev,
    "harvest_tw": opt_harvest_tw, "harvest_us": opt_harvest_us,
    "rescue1": opt_rescue1, "rescue2": opt_rescue2,
    "dca_bond": dca_bond_th, "dca_1x": dca_1x_th,
    "dca_2x_low": dca_2x_low, "dca_2x_disc": dca_2x_disc,
    "dca_boost": dca_boost_th, "dca_boost_disc": dca_boost_disc
}

res_1x,  tc_1x  = run_backtest(data, "baseline_1x")
res_2x,  tc_2x  = run_backtest(data, "baseline_2x")
res_opt, tc_opt = run_backtest(data, "optimized", opt_params)
res_v2,  tc_v2  = run_backtest(data, "optimized_v2", opt_params)

cfg = st.session_state["cfg"]
latest = data.iloc[-1]
latest_date = data.index[-1].strftime("%Y-%m-%d")
last_opt = res_opt.iloc[-1]
last_v2 = res_v2.iloc[-1]
latest_bond_w = float(last_opt["w_bond"])
latest_bond_w_v2 = float(last_v2["w_bond"])
fx_drop_pct, rate_hike_pct = cfg["fx_drop_pct"], cfg["rate_hike_pct"]
safe_ltv = cfg["safe_ltv"]
include_2x_base = cfg["include_2x_base"]

holding_syms = tuple(sorted({h["代號"] for h in cfg["holdings"] if h.get("代號")}))
market_info = fetch_holding_market_info(holding_syms) if holding_syms else {}

holding_details = []
real_port_val_wan = real_exposure_wan = real_pledge_base_wan = real_crash40_col = real_bond_val_wan = real_net_div_yr = real_nhi_fee_yr = 0.0
div_calendar_by_sym = {}

for h in cfg["holdings"]:
    sym = h["代號"]
    lots = h["持有張數"]
    pledged_lots = min(lots, max(0.0, h.get("質押張數", 0.0)))
    px = market_info.get(sym, {}).get("price", 0.0)
    val_wan = (lots * 1000.0 * px) / 1e4
    pledged_val_wan = (pledged_lots * 1000.0 * px) / 1e4
    lev_mult = 2.0 if h["槓桿倍數"] == "2x" else 1.0
    is_bond_like = sym.endswith("B")

    real_port_val_wan += val_wan
    real_exposure_wan += val_wan * lev_mult
    if is_bond_like:
        real_bond_val_wan += val_wan
    if pledged_lots > 0:
        real_pledge_base_wan += pledged_val_wan
        if is_bond_like:
            real_crash40_col += pledged_val_wan * (1.0 - fx_drop_pct / 100.0)
        elif lev_mult >= 2.0:
            real_crash40_col += pledged_val_wan * 0.20
        else:
            real_crash40_col += pledged_val_wan * 0.60

    payout_months = parse_payout_months(h["配息頻率"], h["配息月份"])
    gross_yr = val_wan * (h["年化配息率(%)"] / 100.0) if payout_months else 0.0
    nhi_yr = net_yr = 0.0
    if payout_months and gross_yr > 0:
        per_gross = gross_yr / len(payout_months)
        per_nhi = per_gross * 0.0211 if (not h["海外免健保"] and per_gross >= 2.0) else 0.0
        per_net = per_gross - per_nhi
        nhi_yr = per_nhi * len(payout_months)
        net_yr = per_net * len(payout_months)
        if sym not in div_calendar_by_sym:
            div_calendar_by_sym[sym] = [0.0] * 12
        for m_idx in payout_months:
            div_calendar_by_sym[sym][m_idx - 1] += per_net

    real_net_div_yr += net_yr
    real_nhi_fee_yr += nhi_yr
    holding_details.append({
        "代號": sym, "持有張數": lots, "質押張數": pledged_lots, "最新市價": round(px, 2),
        "即時市值(萬)": round(val_wan, 1), "質押市值(萬)": round(pledged_val_wan, 1),
        "槓桿倍數": h["槓桿倍數"], "配息頻率": h["配息頻率"],
        "配息月份": ",".join(str(x) for x in payout_months) if payout_months else "無",
        "年化配息率(%)": h["年化配息率(%)"], "年實領股息(萬)": round(net_yr, 2), "二代健保(萬)": round(nhi_yr, 2),
    })

bt_port_val_wan = last_opt["Equity"] / 1e4
bt_val_0050_wan = last_opt["v_tw_1x"] / 1e4
bt_val_bond_wan = last_opt["v_bond"] / 1e4
bt_base_tw_1x = min(last_opt["v_tw_1x"], last_opt["Equity"] * 0.10) / 1e4
bt_base_us_1x = min(last_opt["v_us_1x"], last_opt["Equity"] * 0.10) / 1e4
bt_base_bond  = min(last_opt["v_bond"],  last_opt["Equity"] * 0.05) / 1e4
bt_base_tw_2x = min(last_opt["v_tw_2x"], last_opt["Equity"] * 0.10) / 1e4
bt_base_us_2x = min(last_opt["v_us_2x"], last_opt["Equity"] * 0.10) / 1e4
bt_pledge_base_wan = bt_base_tw_1x + bt_base_us_1x + bt_base_bond + (bt_base_tw_2x + bt_base_us_2x if include_2x_base else 0.0)
bt_crash40_col = (bt_base_tw_1x + bt_base_us_1x) * 0.60 + bt_base_bond * (1 - fx_drop_pct / 100.0) + ((bt_base_tw_2x + bt_base_us_2x) * 0.20 if include_2x_base else 0.0)
bt_exposure_wan = ((last_opt["v_tw_1x"] + last_opt["v_us_1x"] + last_opt["v_bond"]) + (last_opt["v_tw_2x"] + last_opt["v_us_2x"]) * 2.0) / 1e4
bt_gross_0050 = bt_val_0050_wan * (cfg["div_0050_pct"] / 100.0)
bt_nhi_yr = bt_gross_0050 * 0.0211 if (bt_gross_0050 / 2.0) >= 2.0 else 0.0
bt_net_div_yr = (bt_gross_0050 - bt_nhi_yr) + bt_val_bond_wan * (cfg["div_bond_pct"] / 100.0)

use_real = cfg["use_real_holdings"]
if use_real:
    port_val_wan, invest_exposure_wan, pledge_base_wan, crash40_col, val_bond_wan, div_m, nhi_fee_yr, asset_source_label = (
        real_port_val_wan, real_exposure_wan, real_pledge_base_wan, real_crash40_col, real_bond_val_wan, real_net_div_yr / 12.0, real_nhi_fee_yr, "真實持股明細"
    )
else:
    port_val_wan, invest_exposure_wan, pledge_base_wan, crash40_col, val_bond_wan, div_m, nhi_fee_yr, asset_source_label = (
        bt_port_val_wan, bt_exposure_wan, bt_pledge_base_wan, bt_crash40_col, bt_val_bond_wan, bt_net_div_yr / 12.0, bt_nhi_yr, "十年回測期末資產"
    )

monthly_div_totals = [round(sum(v[m] for v in div_calendar_by_sym.values()), 2) for m in range(12)]

mort_details = []
house_val_total = mort_bal_total = mort_pmt_total = mort_post_grace_total = stressed_mort_pmt_total = 0.0
for m in cfg["mortgages"]:
    st_m = calc_loan_status(m["原始貸款(萬)"], m["年利率(%)"], m["年期(年)"] * 12, m["寬限期(年)"] * 12, m["起貸日期"], rate_hike_pct=rate_hike_pct)
    house_val_total += m["房屋估值(萬)"]
    mort_bal_total += st_m["rem_bal"]
    mort_pmt_total += st_m["cur_pmt"]
    mort_post_grace_total += st_m["post_grace_pmt"]
    stressed_mort_pmt_total += st_m["stressed_pmt"]
    mort_details.append({**m, **st_m})

avg_mort_rate = sum(x["rem_bal"] * x["年利率(%)"] for x in mort_details) / mort_bal_total if mort_bal_total > 0 else 2.25

pl_details = []
pl_bal_total = pl_pmt_total = 0.0
for p in cfg["personal_loans"]:
    st_p = calc_loan_status(p["原始貸款(萬)"], p["年利率(%)"], p["總期數(月)"], p["寬限期(月)"], p["起貸日期"], rate_hike_pct=0.0)
    pl_bal_total += st_p["rem_bal"]
    pl_pmt_total += st_p["cur_pmt"]
    pl_details.append({**p, **st_p})

avg_pl_rate = sum(x["rem_bal"] * x["年利率(%)"] for x in pl_details) / pl_bal_total if pl_bal_total > 0 else 3.80

policy_lim_total = sum(x["可貸總額度(萬)"] for x in cfg["policy_loans"])
policy_used_total = sum(x["目前已借(萬)"] for x in cfg["policy_loans"])
policy_int_m = sum(x["目前已借(萬)"] * (x["年利率(%)"] / 100.0) / 12.0 for x in cfg["policy_loans"])
avg_policy_rate = (
    sum(x["目前已借(萬)"] * x["年利率(%)"] for x in cfg["policy_loans"]) / policy_used_total
    if policy_used_total > 0 else (np.mean([x["年利率(%)"] for x in cfg["policy_loans"]]) if cfg["policy_loans"] else 3.50)
)

pledge_int_m = cfg["pledge_used"] * (cfg["pledge_rate"] / 100.0) / 12.0
other_int_m = pledge_int_m + policy_int_m

total_income_m = cfg["salary_monthly"] + cfg["rent_monthly"] + div_m
total_debt_pmt_m = mort_pmt_total + pl_pmt_total + other_int_m
free_cf_m = total_income_m - cfg["living_expense"] - total_debt_pmt_m
dti_pct = (total_debt_pmt_m / total_income_m * 100.0) if total_income_m > 0 else 0.0
passive_cov_pct = ((cfg["rent_monthly"] + div_m) / total_debt_pmt_m * 100.0) if total_debt_pmt_m > 0 else 100.0

timeline_10y_df, debt_milestones = build_10y_payment_timeline(cfg["mortgages"], cfg["personal_loans"], other_int_m, horizon_months=120)
peak_pmt_val = float(timeline_10y_df["總月付金"].max())
peak_pmt_ym = timeline_10y_df["總月付金"].idxmax().strftime("%Y-%m")
peak_dti_pct = (peak_pmt_val / total_income_m * 100.0) if total_income_m > 0 else 0.0

total_assets_wan = port_val_wan + house_val_total + cfg["cash_reserve"]
total_debt_wan = mort_bal_total + pl_bal_total + cfg["pledge_used"] + policy_used_total
net_worth_wan = total_assets_wan - total_debt_wan
real_leverage = (invest_exposure_wan + house_val_total) / net_worth_wan if net_worth_wan > 0 else 9.99

avail_mort_refi = max(0.0, house_val_total * 0.70 - mort_bal_total)
avail_pledge_safe = max(0.0, pledge_base_wan * (safe_ltv / 100.0) - cfg["pledge_used"])
avail_policy = max(0.0, policy_lim_total - policy_used_total)
avail_pl = max(0.0, cfg["salary_monthly"] * 22.0 - pl_bal_total)

fire_target_wan = cfg["living_expense"] * 12.0 * cfg["fire_multiple"]
fire_pct = (net_worth_wan / fire_target_wan * 100.0) if fire_target_wan > 0 else 0.0
if fire_pct < 50.0:
    fire_stage, target_lev_range = "第一階段：高速累積期", (1.5, 2.0)
    stage_guide = "善用低利房貸與安全底倉質押（≤40%），優先清償高息信貸，紀律執行 S 值輪動。"
elif fire_pct < 100.0:
    fire_stage, target_lev_range = "第二階段：穩健過渡期", (1.2, 1.5)
    stage_guide = "停止新增融資；逢高收割逐步把質押降至 20% 以下，短債緩衝拉高至 25%~30%。"
else:
    fire_stage, target_lev_range = "第三階段：財富自由期 🎉", (1.0, 1.1)
    stage_guide = "已達標！建議逐步解除正二與質押部位，轉為原型 ETF + 短債並啟動 4% 提領。"

crash40_mr = (crash40_col / cfg["pledge_used"] * 100.0) if cfg["pledge_used"] > 0 else 999.0
stressed_pledge_int = cfg["pledge_used"] * ((cfg["pledge_rate"] + rate_hike_pct) / 100.0) / 12.0
stressed_debt_pmt = stressed_mort_pmt_total + pl_pmt_total + stressed_pledge_int + policy_int_m
stressed_dti = (stressed_debt_pmt / total_income_m * 100.0) if total_income_m > 0 else 0.0
extra_pmt_hike = stressed_debt_pmt - total_debt_pmt_m

stressed_monthly_need = max(0.0, (cfg["living_expense"] + stressed_debt_pmt) - (cfg["salary_monthly"] + cfg["rent_monthly"] * 0.7 + div_m * 0.5))
liquid_buffer_wan = cfg["cash_reserve"] + val_bond_wan * (1 - fx_drop_pct / 100.0)
months_survived = (liquid_buffer_wan / stressed_monthly_need) if stressed_monthly_need > 0 else 99.0

def get_signal_text(s, p_ref, mu, harv_th, bond_w_cur):
    if s >= harv_th:
        return f"🔴 極高檔 (S ≥ +{harv_th:.2f})：收割正二入短債 / 月存改買短債"
    elif s >= opt_delev and p_ref > mu:
        return f"🟠 高檔降槓桿 (S ≥ +{opt_delev:.2f} 且 > 20W MA)：隔週四轉 5% 正二回原型"
    elif s <= opt_rescue2:
        return f"🔵 極低檔二階 (S ≤ {opt_rescue2:.2f})：賣短債(留5%)抄底正二"
    elif s <= opt_rescue1:
        return f"🔵 低檔一階 (S ≤ {opt_rescue1:.2f})：賣短債(留10%)抄底正二"
    elif s <= opt_relev and p_ref < mu:
        src_txt = f"由 00865B 短債（現 {bond_w_cur*100:.1f}% > 20%）轉 5% 進正二" if bond_w_cur > 0.20 else "由原型轉 5% 進正二"
        return f"🟢 中低檔加槓桿 (S ≤ +{opt_relev:.2f} 且 < 20W MA)：隔週四{src_txt}"
    else:
        return "⚪ 緩衝觀望區：維持現有部位（不換倉）"

tw_sig_txt = get_signal_text(latest["tw_S"], latest["tw_1x"], latest["tw_ma20w"], opt_harvest_tw, latest_bond_w)
us_sig_txt = get_signal_text(latest["us_S"], latest["qqq"], latest["us_ma20w"], opt_harvest_us, latest_bond_w)
tw_sig_v2_txt = get_v2_signal_text(latest, "tw", opt_harvest_tw, latest_bond_w_v2)
us_sig_v2_txt = get_v2_signal_text(latest, "us", opt_harvest_us, latest_bond_w_v2)
diff_tw = (latest["tw_1x"] / latest["tw_ma20w"] - 1) * 100
diff_us = (latest["qqq"] / latest["us_ma20w"] - 1) * 100

financial_snapshot = {
    "資料日期": latest_date,
    "資產計算口徑": asset_source_label,
    "是否月底存股週": bool(latest["is_month_end"]),
    "市場位階與訊號": {
        "台股0050_S值": round(float(latest["tw_S"]), 2),
        "台股距20W均線(%)": round(float(diff_tw), 1),
        "台股系統指令_v1": tw_sig_txt,
        "台股系統指令_v2右肩鈍化": tw_sig_v2_txt,
        "台股VIX恐慌積分_風控參考": None if pd.isna(latest["tw_vix_S"]) else round(float(latest["tw_vix_S"]), 2),
        "美股QQQ_S值": round(float(latest["us_S"]), 2),
        "美股距20W均線(%)": round(float(diff_us), 1),
        "美股系統指令_v1": us_sig_txt,
        "美股系統指令_v2右肩鈍化": us_sig_v2_txt,
        "美股VXN恐慌積分_風控參考": None if pd.isna(latest["us_vix_S"]) else round(float(latest["us_vix_S"]), 2),
    },
    "資產總覽_萬元": {
        "股票ETF總市值": round(port_val_wan, 1), "可質押擔保品市值": round(pledge_base_wan, 1),
        "房屋總估值": round(house_val_total, 1), "手頭現金預備金": cfg["cash_reserve"],
        "總負債": round(total_debt_wan, 1), "整體淨資產": round(net_worth_wan, 1),
    },
    "現有真實持股明細": holding_details,
    "1至12月預估實領股息_萬元": {f"{i+1}月": monthly_div_totals[i] for i in range(12)},
    "每月現金流_萬元": {
        "薪資收入": cfg["salary_monthly"], "房屋租金淨收入": cfg["rent_monthly"],
        "真實ETF月均股息_已扣健保": round(div_m, 2), "每月總收入": round(total_income_m, 2),
        "固定生活費": cfg["living_expense"], "房貸總月繳": round(mort_pmt_total, 2),
        "房貸寬限期後總月繳": round(mort_post_grace_total, 2), "信貸總月繳": round(pl_pmt_total, 2),
        "質押與保單月息": round(other_int_m, 2), "總月繳負債": round(total_debt_pmt_m, 2),
        "每月自由現金流_存股餘裕": round(free_cf_m, 2), "負債收支比DTI(%)": round(dti_pct, 1),
        "被動收入覆蓋率(%)": round(passive_cov_pct, 1),
    },
    "未來10年月付金高峰預警": {
        "高峰發生月份": peak_pmt_ym, "高峰總月付金(萬)": round(peak_pmt_val, 2),
        "高峰預估DTI(%)": round(peak_dti_pct, 1), "未來10年關鍵節點": [f"{ym}: {desc}" for ym, desc in debt_milestones]
    },
    "逐筆房貸明細": [
        {"名稱": m["名稱"], "房屋估值(萬)": m["房屋估值(萬)"], "起貸日期": m["起貸日期"], "年期(年)": m["年期(年)"], "年利率(%)": m["年利率(%)"], "目前剩餘本金(萬)": round(m["rem_bal"], 1), "剩餘期數(月)": m["rem_months"], "目前寬限期中": m["in_grace"], "寬限期到期月份": m["grace_end_ym"], "清償月份": m["maturity_ym"], "目前月付(萬)": round(m["cur_pmt"], 2), "寬限期後月付(萬)": round(m["post_grace_pmt"], 2)}
        for m in mort_details
    ],
    "逐筆信貸明細": [
        {"名稱": p["名稱"], "起貸日期": p["起貸日期"], "年利率(%)": p["年利率(%)"], "目前剩餘本金(萬)": round(p["rem_bal"], 1), "剩餘期數(月)": p["rem_months"], "目前寬限期中": p["in_grace"], "寬限期到期月份": p["grace_end_ym"], "清償月份": p["maturity_ym"], "目前月付(萬)": round(p["cur_pmt"], 2)}
        for p in pl_details
    ],
    "逐筆保單貸款與質押明細": {
        "股票質押": f"已借 {cfg['pledge_used']}萬 / 利率 {cfg['pledge_rate']}% / 安全成數{safe_ltv}%下剩餘可用 {avail_pledge_safe:,.0f}萬",
        "保單明細": cfg["policy_loans"], "房貸總增貸空間(7成)": round(avail_mort_refi, 1),
    },
    "槓桿與三重壓力測試": {
        "整體真實槓桿倍數": round(real_leverage, 2), "FIRE階段與達成率": f"{fire_stage} ({fire_pct:.1f}% / 目標 {fire_target_wan:,.0f}萬)",
        "本階段建議槓桿上限": target_lev_range[1], "升息幅度(%)": rate_hike_pct, "升息後DTI(%)": round(stressed_dti, 1),
        "股災40%+匯損後質押維持率(%)": "無質押" if cfg["pledge_used"] == 0 else round(crash40_mr, 1),
        "三重壓力下預備金可撐月數": round(months_survived, 1),
    }
}

# ==========================================
# 6. 工作區 1：🏠 今日決策總覽
# ==========================================
if nav_page == "🏠 今日決策總覽":
    is_me_badge = "📅 本週為月底存股週" if latest["is_month_end"] else "⏳ 非月底存股週"
    st.title("🏠 今日決策總覽")
    st.caption(f"資料基準日：{latest_date} ｜ {asset_source_label} ｜ {is_me_badge}")

    with st.container(border=True):
        if is_mobile:
            st.markdown(f"**🎯 {fire_stage}**（**{fire_pct:.1f}%**）")
            st.progress(min(1.0, max(0.0, fire_pct / 100.0)))
            st.caption(f"淨資產 `{net_worth_wan:,.0f} 萬` / 目標 `{fire_target_wan:,.0f} 萬`")
            if real_leverage > target_lev_range[1]:
                st.warning(f"⚠️ 真實槓桿 **{real_leverage:.2f}x** 高於上限（{target_lev_range[1]:.1f}x）")
            else:
                st.success(f"✅ 真實槓桿 **{real_leverage:.2f}x** 安全（≤{target_lev_range[1]:.1f}x）")
        else:
            f1, f2 = st.columns([2.3, 1.0])
            with f1:
                st.markdown(f"**🎯 {fire_stage}**（達成率 **{fire_pct:.1f}%**｜淨資產 `{net_worth_wan:,.0f} 萬` / 目標 `{fire_target_wan:,.0f} 萬`）")
                st.progress(min(1.0, max(0.0, fire_pct / 100.0)))
                st.caption(f"📌 {stage_guide}")
            with f2:
                if real_leverage > target_lev_range[1]:
                    st.warning(f"⚠️ 真實槓桿 **{real_leverage:.2f}x** 高於本階段上限（{target_lev_range[1]:.1f}x）")
                else:
                    st.success(f"✅ 真實槓桿 **{real_leverage:.2f}x** 符合安全區間（≤{target_lev_range[1]:.1f}x）")

    st.subheader("📡 本週四操作訊號")
    if is_mobile:
        with st.container(border=True):
            st.metric("🇹🇼 台股 0050 綜合積分 S", f"{latest['tw_S']:+.2f}", f"距 20W MA {diff_tw:+.1f}%")
            st.info(f"**原策略 (v1)：** {tw_sig_txt}")
            st.caption(f"⚡ **策略 2.0 (右肩鈍化)：** {tw_sig_v2_txt}")
        with st.container(border=True):
            st.metric("🇺🇸 美股 QQQ 綜合積分 S", f"{latest['us_S']:+.2f}", f"距 20W MA {diff_us:+.1f}%")
            st.info(f"**原策略 (v1)：** {us_sig_txt}")
            st.caption(f"⚡ **策略 2.0 (右肩鈍化)：** {us_sig_v2_txt}")
    else:
        s1, s2 = st.columns(2)
        with s1:
            with st.container(border=True):
                st.metric("🇹🇼 台股核心池 (0050) 綜合積分 S", f"{latest['tw_S']:+.2f}", f"距 20W MA {diff_tw:+.1f}%")
                st.info(f"**原策略 (v1)：** {tw_sig_txt}")
                st.caption(f"⚡ **策略 2.0 (右肩鈍化)：** {tw_sig_v2_txt}")
        with s2:
            with st.container(border=True):
                st.metric("🇺🇸 美股核心池 (QQQ/00662) 綜合積分 S", f"{latest['us_S']:+.2f}", f"距 20W MA {diff_us:+.1f}%")
                st.info(f"**原策略 (v1)：** {us_sig_txt}")
                st.caption(f"⚡ **策略 2.0 (右肩鈍化)：** {us_sig_v2_txt}")

    st.subheader("🌡️ 市場情緒與質押／融資風控燈號")
    st.caption("不干擾上方輪動紀律，僅供評估質押成數、融資安全度與場外大額資金進場節奏。")
    tw_vix_name = "VIXTWN" if bool(latest["tw_vix_is_twn"]) else "^VIX"
    tw_lvl, tw_badge, tw_tip = get_vix_leverage_light(latest["tw_vix_S"])
    us_lvl, us_badge, us_tip = get_vix_leverage_light(latest["us_vix_S"])

    def _render_vix_box(container, title_txt, raw_val, lvl, badge_txt, tip_txt):
        raw_str = f"原值 {raw_val:.1f}" if pd.notna(raw_val) else "原值 N/A"
        getattr(container, lvl)(f"**{title_txt}｜{badge_txt}**（{raw_str}）\n\n{tip_txt}")

    if is_mobile:
        _render_vix_box(st, f"🇹🇼 台股情緒 ({tw_vix_name})", latest["tw_vix_raw"], tw_lvl, tw_badge, tw_tip)
        _render_vix_box(st, "🇺🇸 美股科技情緒 (^VXN)", latest["us_vix_raw"], us_lvl, us_badge, us_tip)
    else:
        v1, v2 = st.columns(2)
        _render_vix_box(v1, f"🇹🇼 台股情緒 ({tw_vix_name})", latest["tw_vix_raw"], tw_lvl, tw_badge, tw_tip)
        _render_vix_box(v2, "🇺🇸 美股科技情緒 (^VXN)", latest["us_vix_raw"], us_lvl, us_badge, us_tip)

    st.subheader("🩺 財務與槓桿健康燈號")
    mr_disp = "無質押" if cfg["pledge_used"] == 0 else f"{crash40_mr:.0f}%"
    render_metrics([
        ("每月自由現金流", f"{free_cf_m:,.2f} 萬", "足夠 4~6 萬存股" if free_cf_m >= 6.0 else ("足夠 4 萬存股" if free_cf_m >= 4.0 else "低於 4 萬基準")),
        ("負債收支比 DTI", f"{dti_pct:.1f}%", f"10年高峰 {peak_dti_pct:.1f}% ({peak_pmt_ym})", "off"),
        ("整體真實槓桿", f"{real_leverage:.2f}x", f"股票ETF {port_val_wan:,.0f} 萬", "off"),
        ("股災-40%維持率", mr_disp, "🟢 安全 (≥130%)" if crash40_mr >= 130 else "🔴 觸及追繳", "off"),
    ])

    st.subheader("⚡ 系統即時重點提示")
    if mort_post_grace_total > mort_pmt_total + 0.05:
        st.warning(f"⏳ **房貸寬限期提醒**：目前月付 {mort_pmt_total:,.2f} 萬；寬限期結束後將升至 **{mort_post_grace_total:,.2f} 萬**（月增 +{mort_post_grace_total - mort_pmt_total:,.2f} 萬）。")
    if pl_bal_total > 0 and (avg_pl_rate - min(avg_mort_rate, cfg["pledge_rate"]) >= 0.5):
        best_r = min(avg_mort_rate, cfg["pledge_rate"])
        best_n = "房貸轉增貸" if avg_mort_rate <= cfg["pledge_rate"] else "底倉股票質押"
        st.success(f"💡 **高息債務優化機會**：信貸加權利率 ({avg_pl_rate:.2f}%) 高於 {best_n} ({best_r:.2f}%)，可至「🏦 金流、負債與置換」試算置換效益。")

# ==========================================
# 7. 工作區 2：🤖 AI 財務顧問中樞
# ==========================================
elif nav_page == "🤖 AI 財務顧問中樞":
    st.title("🤖 AI 財務顧問中樞")
    st.caption("規劃師 × 風控審查員 Critic 雙代理協作，已串聯真實持股、領息日曆與逐筆負債。")

    ai_modes = ["🩺 全方位財務與現金流健檢", "⚖️ 逐筆債務還款順序與置換規劃", "📈 本週投資位階與持股配置建議", "🎯 FIRE 財富自由退場路線模擬"]
    if is_mobile:
        ai_mode = st.selectbox("選擇 AI 顧問診斷主題", ai_modes)
        custom_q = st.text_input("補充你的個人問題（選填）", placeholder="例如：寬限期快結束了，該先還哪一筆？")
    else:
        mode_col, q_col = st.columns([1.2, 1.8])
        with mode_col:
            ai_mode = st.selectbox("選擇 AI 顧問診斷主題", ai_modes)
        with q_col:
            custom_q = st.text_input("補充你的個人問題（選填）", placeholder="例如：寬限期快結束了，我該優先還掉哪一筆信貸或用質押置換？")

    with st.expander("🔍 查看將送給 AI 的即時量化快照 (JSON)", expanded=False):
        st.json(financial_snapshot)

    if st.button("🚀 啟動雙代理 AI 深度診斷", type="primary", use_container_width=True):
        if not HAS_GENAI:
            st.error("尚未安裝 `google-genai` 套件！請在 `requirements.txt` 加入 `google-genai` 並重新部署。")
        elif not active_api_key:
            st.warning("請先於左側邊欄「🔑 Gemini AI 金鑰設定」輸入 API Key，或在 Streamlit Cloud Secrets 設定 `GEMINI_API_KEY`。")
        else:
            try:
                client = genai.Client(api_key=active_api_key)
                snapshot_str = json.dumps(financial_snapshot, ensure_ascii=False, indent=2)
                user_extra = f"\n使用者額外提問：{custom_q}" if custom_q.strip() else ""

                with st.status("雙代理 AI 顧問正在協作分析...", expanded=True) as status:
                    st.write("1️⃣ 財務規劃師 Agent 正在讀取真實持股與逐筆負債快照...")
                    planner_prompt = f"""你是一位頂尖的台灣私人財務規劃師，擅長運用低利槓桿（房貸、股票質押、正二 ETF）與多筆債務最佳化來加速財富自由。
請嚴格根據以下由 Python 系統計算出的真實財務快照（單位：萬元 TWD），針對主題「{ai_mode}」給出具體、可執行的規劃建議。{user_extra}

【不可篡改的財務快照】
{snapshot_str}

【輸出要求】
- 使用繁體中文，語氣專業、俐落、不說空話。
- 必須直接引用快照中的真實持股代號、貸款名稱、剩餘本金、利率與寬限期到期月份，不可自行編造數字。
- 明確列出 3 點具體行動方案（包含逐筆債務優先處理順序、金額或標的調整）。"""
                    planner_text = client.models.generate_content(model=ai_model_name, contents=planner_prompt).text

                    st.write("2️⃣ 風控審查員 Critic Agent 正在以「三重壓力測試 ＋ 10 年月付金高峰」審查草案...")
                    critic_prompt = f"""你是一位極度嚴格的金融風控審查員（Critic Agent），專責挑出過度樂觀的槓桿盲點，守住客戶不破產、不斷頭的底線。
請拿著以下「真實財務快照」去嚴格審核「財務規劃師的草案」。

【真實財務快照】
{snapshot_str}

【財務規劃師草案】
{planner_text}

【強制風控紅線】
1. 股災 -40% 併發匯損後，質押維持率必須 >= 135%（若無質押則通過）。
2. 升息後 DTI 與「未來 10 年寬限期結束後之高峰 DTI」必須 <= 45%。
3. 三重壓力下，現金與短債預備金必須能支撐 >= 6 個月。
4. 整體真實槓桿不可超過目前 FIRE 階段建議上限（若已超過，必須要求降槓桿）。

【輸出格式】
1. **風控審查判決**：明確標示「🟢 通過」、「🟡 有條件通過」或「🔴 駁回並修正」。
2. **盲點與風險提示**：指出草案中忽略的寬限期懸崖、現金流、匯率、升息或報酬順序風險（最多 3 點）。
3. **最終核定行動清單**：綜合規劃師與風控意見，給出使用者「這週就可以直接照做」的最終 3 步行動清單（須明確指出各筆貸款處理順序）。"""
                    critic_text = client.models.generate_content(model=ai_model_name, contents=critic_prompt).text

                    st.session_state["ai_last_result"] = {"mode": ai_mode, "planner": planner_text, "critic": critic_text}
                    status.update(label="✅ 雙代理 AI 深度診斷完成！", state="complete", expanded=False)
            except Exception as e:
                st.error(f"呼叫 Gemini API 時發生錯誤：{e}")

    if st.session_state.get("ai_last_result"):
        res_ai = st.session_state["ai_last_result"]
        st.divider()
        st.subheader(f"📋 最終核定報告（{res_ai['mode']}）")
        with st.container(border=True):
            st.markdown("#### 🛡️ 風控審查員（Critic）終審意見與行動清單")
            st.markdown(res_ai["critic"])
        with st.expander("📝 查看初稿：財務規劃師 Agent 原始進攻草案", expanded=False):
            st.markdown(res_ai["planner"])

# ==========================================
# 8. 工作區 3：🏦 金流、負債與債務置換
# ==========================================
elif nav_page == "🏦 金流、負債與置換":
    st.title("🏦 個人金流、負債與資金活用")
    sub_flow, sub_swap, sub_edit = st.tabs(["💸 金流與10年月付金", "🔄 債務置換試算", "⚙️ 編輯持股與負債 (v3.5.2)"])

    with sub_flow:
        mode_choice = st.radio("📊 資產與配息計算來源：", ["真實持股明細（即時股價）", "十年回測期末資產"], index=0 if cfg["use_real_holdings"] else 1, horizontal=True, key="flow_asset_source_radio")
        want_real = mode_choice.startswith("真實持股")
        if want_real != cfg["use_real_holdings"]:
            st.session_state["cfg"]["use_real_holdings"] = want_real
            save_finance_config(st.session_state["cfg"])
            st.rerun()

        nhi_note = f"已扣健保 {nhi_fee_yr:.2f}萬/年" if nhi_fee_yr > 0 else "免扣健保"
        render_metrics([
            ("每月自由現金流", f"{free_cf_m:,.2f} 萬", "足夠 4~6 萬存股" if free_cf_m >= 6.0 else ("足夠 4 萬存股" if free_cf_m >= 4.0 else "低於 4 萬基準")),
            ("負債收支比 DTI", f"{dti_pct:.1f}%", "🟢 安全" if dti_pct < 40 else ("🟡 警戒" if dti_pct <= 50 else "🔴 過高"), "off"),
            ("整體真實槓桿", f"{real_leverage:.2f}x", f"淨資產 {net_worth_wan:,.0f} 萬", "off"),
            ("被動收入覆蓋率", f"{passive_cov_pct:.1f}%", f"實領 {cfg['rent_monthly'] + div_m:,.2f} 萬/月｜{nhi_note}"),
        ])
        st.caption(f"🔎 目前口徑：**{asset_source_label}**（股票ETF市值 {port_val_wan:,.1f} 萬、質押擔保品 {pledge_base_wan:,.1f} 萬、月均實領股息 {div_m:,.2f} 萬）")

        labels = ["薪資收入", "房屋租金", "實領 ETF 股息", "每月總收入", "固定生活費", "房貸總月繳", "信貸總月繳", "質押與保單息", "存股餘裕"]
        n_colors = ["#06b6d4", "#10b981", "#22c55e", "#3b82f6", "#a855f7", "#ef4444", "#8b5cf6", "#f59e0b", "#eab308"]
        src, tgt, vals, l_cols = [], [], [], []
        def add_l(s, t, v, c):
            if v > 0.01:
                src.append(s); tgt.append(t); vals.append(round(v, 2)); l_cols.append(c)
        add_l(0, 3, cfg["salary_monthly"], "rgba(6,182,212,0.45)")
        add_l(1, 3, cfg["rent_monthly"], "rgba(16,185,129,0.45)")
        add_l(2, 3, div_m, "rgba(34,197,94,0.45)")
        add_l(3, 4, cfg["living_expense"], "rgba(168,85,247,0.45)")
        add_l(3, 5, mort_pmt_total, "rgba(239,68,68,0.45)")
        add_l(3, 6, pl_pmt_total, "rgba(139,92,246,0.45)")
        add_l(3, 7, other_int_m, "rgba(245,158,11,0.45)")
        add_l(3, 8, max(0.0, free_cf_m), "rgba(234,179,8,0.55)")

        fig_sankey = go.Figure(data=[go.Sankey(node=dict(pad=18, thickness=18, label=labels, color=n_colors), link=dict(source=src, target=tgt, value=vals, color=l_cols))])
        fig_sankey.update_layout(title="每月現金流向圖（萬元 TWD）", height=380, template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", font=dict(size=12, color="#f8fafc"), margin=dict(l=15, r=15, t=45, b=15))

        ladder_df = pd.DataFrame([
            {"工具": "房貸增貸空間 (7成)", "可用額度(萬)": avail_mort_refi, "利率(%)": avg_mort_rate, "顏色": "#06b6d4"},
            {"工具": f"底倉股票質押 ({safe_ltv}%安全)", "可用額度(萬)": avail_pledge_safe, "利率(%)": cfg["pledge_rate"], "顏色": "#10b981"},
            {"工具": "保單貸款總空間", "可用額度(萬)": avail_policy, "利率(%)": avg_policy_rate, "顏色": "#8b5cf6"},
            {"工具": "個人信貸剩餘額度", "可用額度(萬)": avail_pl, "利率(%)": avg_pl_rate, "顏色": "#ec4899"},
        ]).sort_values("利率(%)", ascending=False)
        fig_lad = go.Figure(go.Bar(y=ladder_df["工具"], x=ladder_df["可用額度(萬)"], orientation="h", marker_color=ladder_df["顏色"], text=[f"{v:,.0f}萬 ({r:.2f}%)" for v, r in zip(ladder_df["可用額度(萬)"], ladder_df["利率(%)"])], textposition="auto"))
        fig_lad.update_layout(title="資金成本階梯與剩餘可動用額度", xaxis_title="萬元 TWD", height=380, template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", margin=dict(l=15, r=20, t=45, b=35))

        if is_mobile:
            show_chart(fig_sankey, mobile_height=310)
            show_chart(fig_lad, mobile_height=290)
        else:
            col_l, col_r = st.columns([1.15, 1.0])
            with col_l:
                show_chart(fig_sankey)
            with col_r:
                show_chart(fig_lad)

        st.divider()
        st.subheader("🗓️ 1～12 月預估實領股息日曆")
        months_x = [f"{i}月" for i in range(1, 13)]
        if div_calendar_by_sym and sum(monthly_div_totals) > 0:
            palette = ["#38bdf8", "#10b981", "#a78bfa", "#f59e0b", "#ec4899", "#2dd4bf", "#f97316"]
            fig_div = go.Figure()
            for idx, (sym, m_vals) in enumerate(div_calendar_by_sym.items()):
                fig_div.add_trace(go.Bar(x=months_x, y=m_vals, name=sym, marker_color=palette[idx % len(palette)]))
            fig_div.add_trace(go.Scatter(x=months_x, y=monthly_div_totals, mode="text", text=[f"{v:.2f}萬" if v > 0 else "" for v in monthly_div_totals], textposition="top center", showlegend=False, textfont=dict(color="#f8fafc", size=10 if is_mobile else 11)))
            avg_div_m_real = real_net_div_yr / 12.0
            fig_div.add_hline(y=avg_div_m_real, line_dash="dash", line_color="#facc15", line_width=1.4, annotation_text=f"月均 {avg_div_m_real:.2f}萬", annotation_position="top right")
            fig_div.update_layout(title=f"全年預估實領：{real_net_div_yr:,.2f} 萬（已扣健保 {real_nhi_fee_yr:,.2f} 萬）", barmode="stack", yaxis_title="萬元 TWD", height=360, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5), margin=dict(l=50, r=25, t=60, b=35))
            fig_div.update_yaxes(gridcolor="rgba(148, 163, 184, 0.12)")
            show_chart(fig_div, mobile_height=310)
        else:
            st.info("目前真實持股皆為不配息累積型 ETF；若持有配息型 ETF，可於「⚙️ 編輯持股與負債」填入並一鍵帶入配息。")

        st.divider()
        st.subheader("📅 未來 10 年每月總月付金時間軸")
        fig_tl = go.Figure()
        fig_tl.add_trace(go.Scatter(x=timeline_10y_df.index, y=timeline_10y_df["房貸月付"], name="房貸月付", stackgroup="one", mode="lines", line=dict(shape="hv", width=1, color="#ef4444"), fillcolor="rgba(239, 68, 68, 0.55)"))
        fig_tl.add_trace(go.Scatter(x=timeline_10y_df.index, y=timeline_10y_df["信貸月付"], name="信貸月付", stackgroup="one", mode="lines", line=dict(shape="hv", width=1, color="#8b5cf6"), fillcolor="rgba(139, 92, 246, 0.55)"))
        fig_tl.add_trace(go.Scatter(x=timeline_10y_df.index, y=timeline_10y_df["質押與保單息"], name="質押與保單息", stackgroup="one", mode="lines", line=dict(shape="hv", width=1, color="#f59e0b"), fillcolor="rgba(245, 158, 11, 0.55)"))
        fig_tl.add_trace(go.Scatter(x=timeline_10y_df.index, y=timeline_10y_df["總月付金"], name="總月付金", mode="lines", line=dict(shape="hv", width=2.4, color="#f8fafc")))

        dti40_line = total_income_m * 0.40
        max_debt_cap = max(0.0, total_income_m - cfg["living_expense"])
        fig_tl.add_hline(y=dti40_line, line_dash="dash", line_color="#10b981", line_width=1.4, annotation_text=f"DTI 40% ({dti40_line:.1f}萬)", annotation_position="top right")
        fig_tl.add_hline(y=max_debt_cap, line_dash="dot", line_color="#f43f5e", line_width=1.4, annotation_text=f"可還債上限 ({max_debt_cap:.1f}萬)", annotation_position="bottom right")
        fig_tl.update_layout(title=f"10年月付金走勢（高峰：{peak_pmt_ym} 達 {peak_pmt_val:,.2f}萬｜DTI {peak_dti_pct:.1f}%）", yaxis_title="月付金 (萬)", height=400, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5), margin=dict(l=50, r=25, t=65, b=35))
        fig_tl.update_yaxes(gridcolor="rgba(148, 163, 184, 0.12)")
        show_chart(fig_tl, mobile_height=330)

        if debt_milestones:
            st.caption(f"🔔 未來 10 年關鍵節點：{' ｜ '.join([f'**{ym}** {desc}' for ym, desc in debt_milestones])}")

        st.divider()
        st.subheader(f"🛡️ 三重壓力測試（股災 -40% ＋ 升息 +{rate_hike_pct:.2f}% ＋ 匯損 -{fx_drop_pct:.0f}%）")
        stress_boxes = [
            (stressed_dti < 45, "warning", f"**升息後 DTI**\n\n{stressed_dti:.1f}%（月增 +{extra_pmt_hike:.2f}萬）"),
            (crash40_mr >= 130, "error", f"**股災+匯損維持率**\n\n{'無質押' if cfg['pledge_used']==0 else f'{crash40_mr:.0f}%'}"),
            (real_leverage <= target_lev_range[1], "warning", f"**階段槓桿檢核**\n\n{real_leverage:.2f}x（上限 {target_lev_range[1]:.1f}x）"),
            (months_survived >= 6, "error", f"**6個月預備金防禦**\n\n{'現金流自給' if stressed_monthly_need==0 else f'可撐 {months_survived:.1f} 個月'}")
        ]
        if is_mobile:
            for i in range(0, 4, 2):
                cols = st.columns(2)
                for j, (ok, fail_lvl, msg) in enumerate(stress_boxes[i:i+2]):
                    (cols[j].success if ok else (cols[j].error if fail_lvl == "error" else cols[j].warning))(msg)
        else:
            cols = st.columns(4)
            for j, (ok, fail_lvl, msg) in enumerate(stress_boxes):
                (cols[j].success if ok else (cols[j].error if fail_lvl == "error" else cols[j].warning))(msg)

    with sub_swap:
        st.subheader("🔄 債務置換試算（前 vs 後）")
        active_pls = [x for x in pl_details if x["rem_bal"] > 0.1]
        if not active_pls:
            st.info("目前無剩餘個人信貸餘額，無需進行高息信貸置換。")
        else:
            pl_options = [f"{x['名稱']}（餘額 {x['rem_bal']:,.1f}萬｜利率 {x['年利率(%)']:.2f}%｜剩 {x['rem_months']}期）" for x in active_pls]
            sel_pl_idx = st.selectbox("🎯 選擇要置換的高息信貸：", range(len(active_pls)), format_func=lambda idx: pl_options[idx])
            target_pl = active_pls[sel_pl_idx]
            pl_bal, pl_rate, pl_months, target_pl_pmt = target_pl["rem_bal"], target_pl["年利率(%)"], max(1, target_pl["rem_months"]), target_pl["cur_pmt"]

            swap_tool = st.radio("置換資金來源：", ["底倉股票質押 (僅繳息)", "房貸轉增貸 (30年期估算)"], horizontal=True)
            is_pledge_swap = swap_tool.startswith("底倉股票質押")
            tool_avail = avail_pledge_safe if is_pledge_swap else avail_mort_refi
            tool_rate = cfg["pledge_rate"] if is_pledge_swap else avg_mort_rate
            max_swap_amt = min(pl_bal, tool_avail)

            if max_swap_amt < 1.0:
                st.warning(f"「{swap_tool}」目前剩餘安全可用額度為 {tool_avail:,.1f} 萬，不足以進行試算。")
            else:
                if is_mobile:
                    swap_amt = st.slider(f"置換金額 (萬｜上限 {max_swap_amt:,.0f} 萬)", 1.0, float(round(max_swap_amt, 1)), float(round(max_swap_amt, 1)), 1.0)
                    exp_ann_ret = st.slider("釋放資金預期年化報酬 (%)", 3.0, 18.0, 8.0, 0.5)
                    sim_years = st.slider("複利試算年限 (年)", 1, 15, max(1, min(15, round(pl_months / 12))), 1)
                else:
                    sw1, sw2, sw3 = st.columns([1.2, 1.2, 1.0])
                    with sw1:
                        swap_amt = st.slider(f"置換金額 (萬｜上限 {max_swap_amt:,.0f} 萬)", 1.0, float(round(max_swap_amt, 1)), float(round(max_swap_amt, 1)), 1.0)
                    with sw2:
                        exp_ann_ret = st.slider("釋放資金預期年化報酬 (%)", 3.0, 18.0, 8.0, 0.5)
                    with sw3:
                        sim_years = st.slider("複利試算年限 (年)", 1, 15, max(1, min(15, round(pl_months / 12))), 1)

                rem_pl_bal = max(0.0, pl_bal - swap_amt)
                rem_pl_pmt = calc_pmt_wan(rem_pl_bal, pl_rate, pl_months, grace_period=False)
                if is_pledge_swap:
                    added_pmt = swap_amt * (cfg["pledge_rate"] / 100.0) / 12.0
                    new_pledge_used = cfg["pledge_used"] + swap_amt
                    new_crash40_mr = (crash40_col / new_pledge_used * 100.0) if new_pledge_used > 0 else 999.0
                else:
                    added_pmt = calc_pmt_wan(swap_amt, avg_mort_rate, 30 * 12, grace_period=False)
                    new_pledge_used = cfg["pledge_used"]
                    new_crash40_mr = crash40_mr

                after_debt_pmt = total_debt_pmt_m - (target_pl_pmt - rem_pl_pmt) + added_pmt
                after_free_cf = total_income_m - cfg["living_expense"] - after_debt_pmt
                after_dti = (after_debt_pmt / total_income_m * 100.0) if total_income_m > 0 else 0.0
                cf_rel = after_free_cf - free_cf_m
                int_saved = swap_amt * ((pl_rate - tool_rate) / 100.0)
                spread_pct = exp_ann_ret - tool_rate
                r_m, n_m = (exp_ann_ret / 100.0) / 12.0, sim_years * 12
                fv = cf_rel * (((1 + r_m) ** n_m - 1) / r_m) if (cf_rel > 0 and r_m > 0) else max(0.0, cf_rel * n_m)
                profit = fv - max(0.0, cf_rel * n_m)

                render_metrics([
                    ("每月多釋放現金流", f"{cf_rel:+,.2f} 萬/月", f"每年 +{cf_rel*12:,.1f} 萬"),
                    ("每年直接省下利息", f"{int_saved:+,.2f} 萬/年", f"套利利差 {spread_pct:+.2f}%"),
                    (f"{sim_years}年複利終值", f"{fv:,.1f} 萬", f"純獲利 +{profit:,.1f} 萬"),
                ])

                comp_df = pd.DataFrame([
                    {"評估項目": f"{target_pl['名稱']} 餘額 (萬)", "置換前": f"{pl_bal:,.1f}", "置換後": f"{rem_pl_bal:,.1f}", "差異": f"{-swap_amt:+,.1f} 萬"},
                    {"評估項目": "總月繳負債 (萬/月)", "置換前": f"{total_debt_pmt_m:,.2f}", "置換後": f"{after_debt_pmt:,.2f}", "差異": f"{after_debt_pmt - total_debt_pmt_m:+,.2f} 萬"},
                    {"評估項目": "每月存股餘裕 (萬/月)", "置換前": f"{free_cf_m:,.2f}", "置換後": f"{after_free_cf:,.2f}", "差異": f"{cf_rel:+,.2f} 萬"},
                    {"評估項目": "負債收支比 DTI (%)", "置換前": f"{dti_pct:.1f}%", "置換後": f"{after_dti:.1f}%", "差異": f"{after_dti - dti_pct:+.1f}%"},
                    {"評估項目": "股災-40%+匯損維持率", "置換前": "無質押" if cfg["pledge_used"]==0 else f"{crash40_mr:.0f}%", "置換後": "無質押" if new_pledge_used==0 else f"{new_crash40_mr:.0f}%", "差異": "不變" if not is_pledge_swap else f"變動至 {new_crash40_mr:.0f}%"},
                ])
                st.dataframe(comp_df, use_container_width=True, hide_index=True)

    with sub_edit:
        st.subheader("⚙️ 持股、多筆負債與個人財務參數（v3.5.2）")
        st.caption("新增股票/ETF代號與張數後，點底部「🔄 依代號自動帶入最新配息率與月份」即可自動抓取真實配息！")

        with st.form("finance_editor_form"):
            with st.container(border=True):
                st.markdown("##### 💵 1. 基本收支、質押與壓力測試參數")
                if is_mobile:
                    c1, c2 = st.columns(2)
                    with c1:
                        f_salary = st.number_input("月薪資含獎金 (萬)", 0.0, 200.0, float(cfg["salary_monthly"]), 0.5)
                        f_living = st.number_input("每月生活費 (萬)", 0.0, 100.0, float(cfg["living_expense"]), 0.5)
                        f_plg_u = st.number_input("質押已借 (萬)", 0.0, 5000.0, float(cfg["pledge_used"]), 10.0)
                        f_fire = st.number_input("FIRE 目標倍率", 15, 35, int(cfg["fire_multiple"]), 1)
                        f_hike = st.number_input("升息壓測 (+%)", 0.0, 3.0, float(cfg["rate_hike_pct"]), 0.25)
                    with c2:
                        f_rent = st.number_input("每月租金收入 (萬)", 0.0, 100.0, float(cfg["rent_monthly"]), 0.5)
                        f_cash = st.number_input("現金預備金 (萬)", 0.0, 1000.0, float(cfg["cash_reserve"]), 10.0)
                        f_plg_r = st.number_input("質押年利率 (%)", 1.0, 10.0, float(cfg["pledge_rate"]), 0.05)
                        f_fx = st.number_input("短債匯損壓測 (-%)", 0.0, 15.0, float(cfg["fx_drop_pct"]), 1.0)
                    f_ltv = st.slider("安全質押成數 (%)", 20, 60, int(cfg["safe_ltv"]), 5)
                    f_use_real = st.checkbox("使用下方真實持股計算個人金流", value=bool(cfg["use_real_holdings"]))
                    f_inc2x = st.checkbox("回測模式底倉納入正二", value=bool(cfg["include_2x_base"]))
                else:
                    r1c1, r1c2, r1c3, r1c4 = st.columns(4)
                    with r1c1:
                        f_salary = st.number_input("月薪資含獎金月攤 (萬)", 0.0, 200.0, float(cfg["salary_monthly"]), 0.5)
                        f_plg_u = st.number_input("股票質押已借金額 (萬)", 0.0, 5000.0, float(cfg["pledge_used"]), 10.0)
                    with r1c2:
                        f_rent = st.number_input("每月房屋租金淨收入 (萬)", 0.0, 100.0, float(cfg["rent_monthly"]), 0.5)
                        f_plg_r = st.number_input("股票質押年利率 (%)", 1.0, 10.0, float(cfg["pledge_rate"]), 0.05)
                    with r1c3:
                        f_living = st.number_input("每月固定生活費 (萬)", 0.0, 100.0, float(cfg["living_expense"]), 0.5)
                        f_fire = st.number_input("FIRE 目標倍率 (年支出倍數)", 15, 35, int(cfg["fire_multiple"]), 1)
                    with r1c4:
                        f_cash = st.number_input("手頭現金預備金 (萬)", 0.0, 1000.0, float(cfg["cash_reserve"]), 10.0)
                        f_hike = st.number_input("壓力測試：升息幅度 (+%)", 0.0, 3.0, float(cfg["rate_hike_pct"]), 0.25)

                    r2c1, r2c2, r2c3 = st.columns([1.2, 1.0, 1.0])
                    with r2c1:
                        f_ltv = st.slider("安全質押成數 (%)", 20, 60, int(cfg["safe_ltv"]), 5)
                    with r2c2:
                        f_fx = st.number_input("壓力測試：短債匯損 (-%)", 0.0, 15.0, float(cfg["fx_drop_pct"]), 1.0)
                    with r2c3:
                        f_use_real = st.checkbox("使用下方真實持股計算個人金流", value=bool(cfg["use_real_holdings"]))
                        f_inc2x = st.checkbox("回測模式底倉納入正二", value=bool(cfg["include_2x_base"]))

            with st.container(border=True):
                st.markdown("##### 📈 2. 現有股票／ETF 持股明細表（含質押張數）")
                h_df_in = pd.DataFrame(cfg["holdings"]) if cfg["holdings"] else pd.DataFrame(columns=["代號", "持有張數", "質押張數", "槓桿倍數", "配息頻率", "配息月份", "年化配息率(%)", "海外免健保"])
                edited_h_df = st.data_editor(
                    h_df_in, num_rows="dynamic", use_container_width=True,
                    column_config={
                        "代號": st.column_config.TextColumn("股票/ETF代號", default="", required=True),
                        "持有張數": st.column_config.NumberColumn("持有張數", min_value=0.0, max_value=10000.0, step=0.5, format="%.2f", default=1.0),
                        "質押張數": st.column_config.NumberColumn("質押張數", min_value=0.0, max_value=10000.0, step=0.5, format="%.2f", default=0.0),
                        "槓桿倍數": st.column_config.SelectboxColumn("槓桿倍數", options=["1x", "2x"], default="1x"),
                        "配息頻率": st.column_config.SelectboxColumn("配息頻率", options=["不配息", "年配", "半年配", "季配", "月配"], default="不配息"),
                        "配息月份": st.column_config.TextColumn("配息月份", default=""),
                        "年化配息率(%)": st.column_config.NumberColumn("年化配息率(%)", min_value=0.0, max_value=30.0, step=0.1, format="%.2f", default=0.0),
                        "海外免健保": st.column_config.CheckboxColumn("海外免健保", default=False),
                    },
                    key="editor_holdings"
                )
                st.caption(f"📊 總市值 **{real_port_val_wan:,.1f} 萬**｜已質押擔保品 **{real_pledge_base_wan:,.1f} 萬**｜年實領股息 **{real_net_div_yr:,.2f} 萬**")

            with st.container(border=True):
                st.markdown("##### 🏠 3. 房貸明細表（支援多筆）")
                m_df_in = pd.DataFrame(cfg["mortgages"]) if cfg["mortgages"] else pd.DataFrame(columns=["名稱", "房屋估值(萬)", "原始貸款(萬)", "起貸日期", "年期(年)", "寬限期(年)", "年利率(%)"])
                if not m_df_in.empty:
                    m_df_in["起貸日期"] = pd.to_datetime(m_df_in["起貸日期"]).dt.date
                edited_m_df = st.data_editor(
                    m_df_in, num_rows="dynamic", use_container_width=True,
                    column_config={
                        "名稱": st.column_config.TextColumn("房貸名稱", default="房貸B", required=True),
                        "房屋估值(萬)": st.column_config.NumberColumn("房屋估值(萬)", min_value=0.0, max_value=20000.0, step=50.0, format="%.0f", default=1500.0),
                        "原始貸款(萬)": st.column_config.NumberColumn("原始貸款(萬)", min_value=0.0, max_value=15000.0, step=10.0, format="%.1f", default=800.0),
                        "起貸日期": st.column_config.DateColumn("起貸日期", format="YYYY-MM-DD", default=datetime.date(2024, 1, 1)),
                        "年期(年)": st.column_config.SelectboxColumn("年期(年)", options=[15, 20, 25, 30, 35, 40], default=30),
                        "寬限期(年)": st.column_config.NumberColumn("寬限期(年)", min_value=0, max_value=10, step=1, default=3),
                        "年利率(%)": st.column_config.NumberColumn("年利率(%)", min_value=0.5, max_value=10.0, step=0.05, format="%.2f", default=2.25),
                    },
                    key="editor_mortgages"
                )
                st.caption(f"📊 剩餘本金 **{mort_bal_total:,.1f} 萬**｜目前月付 **{mort_pmt_total:,.2f} 萬**（寬限期後 **{mort_post_grace_total:,.2f} 萬**）")

            with st.container(border=True):
                st.markdown("##### 💳 4. 個人信貸明細表（支援多筆）")
                p_df_in = pd.DataFrame(cfg["personal_loans"]) if cfg["personal_loans"] else pd.DataFrame(columns=["名稱", "原始貸款(萬)", "起貸日期", "總期數(月)", "寬限期(月)", "年利率(%)"])
                if not p_df_in.empty:
                    p_df_in["起貸日期"] = pd.to_datetime(p_df_in["起貸日期"]).dt.date
                edited_p_df = st.data_editor(
                    p_df_in, num_rows="dynamic", use_container_width=True,
                    column_config={
                        "名稱": st.column_config.TextColumn("信貸名稱", default="信貸B", required=True),
                        "原始貸款(萬)": st.column_config.NumberColumn("原始貸款(萬)", min_value=0.0, max_value=1000.0, step=5.0, format="%.1f", default=100.0),
                        "起貸日期": st.column_config.DateColumn("起貸日期", format="YYYY-MM-DD", default=datetime.date(2025, 1, 1)),
                        "總期數(月)": st.column_config.SelectboxColumn("總期數(月)", options=[24, 36, 48, 60, 72, 84, 96, 120], default=84),
                        "寬限期(月)": st.column_config.NumberColumn("寬限期(月)", min_value=0, max_value=24, step=1, default=0),
                        "年利率(%)": st.column_config.NumberColumn("年利率(%)", min_value=1.0, max_value=16.0, step=0.1, format="%.2f", default=3.80),
                    },
                    key="editor_personal_loans"
                )
                st.caption(f"📊 總剩餘本金 **{pl_bal_total:,.1f} 萬**｜總月付 **{pl_pmt_total:,.2f} 萬**｜加權利率 **{avg_pl_rate:.2f}%**")

            with st.container(border=True):
                st.markdown("##### 📄 5. 保單貸款明細表（支援多張保單）")
                pol_df_in = pd.DataFrame(cfg["policy_loans"]) if cfg["policy_loans"] else pd.DataFrame(columns=["保單名稱", "可貸總額度(萬)", "目前已借(萬)", "起貸日期", "年利率(%)"])
                if not pol_df_in.empty:
                    pol_df_in["起貸日期"] = pd.to_datetime(pol_df_in["起貸日期"]).dt.date
                edited_pol_df = st.data_editor(
                    pol_df_in, num_rows="dynamic", use_container_width=True,
                    column_config={
                        "保單名稱": st.column_config.TextColumn("保單名稱", default="保單B", required=True),
                        "可貸總額度(萬)": st.column_config.NumberColumn("可貸總額度(萬)", min_value=0.0, max_value=2000.0, step=10.0, format="%.1f", default=100.0),
                        "目前已借(萬)": st.column_config.NumberColumn("目前已借(萬)", min_value=0.0, max_value=2000.0, step=10.0, format="%.1f", default=0.0),
                        "起貸日期": st.column_config.DateColumn("起貸日期", format="YYYY-MM-DD", default=datetime.date(2026, 1, 1)),
                        "年利率(%)": st.column_config.NumberColumn("年利率(%)", min_value=1.0, max_value=10.0, step=0.1, format="%.2f", default=3.50),
                    },
                    key="editor_policy_loans"
                )
                st.caption(f"📊 總可貸 **{policy_lim_total:,.1f} 萬**｜已借 **{policy_used_total:,.1f} 萬**｜剩餘可用 **{avail_policy:,.1f} 萬**")

            if is_mobile:
                auto_fill_btn = st.form_submit_button("🔄 依代號自動帶入最新配息率與月份", use_container_width=True)
                submitted = st.form_submit_button("💾 套用設定並更新全部圖表", type="primary", use_container_width=True)
            else:
                btn_c1, btn_c2 = st.columns([1.2, 1.8])
                with btn_c1:
                    auto_fill_btn = st.form_submit_button("🔄 依代號自動帶入最新配息率與月份", use_container_width=True)
                with btn_c2:
                    submitted = st.form_submit_button("💾 套用設定並更新全部圖表", type="primary", use_container_width=True)

            if auto_fill_btn or submitted:
                h_records = edited_h_df.dropna(how="all").to_dict("records")
                m_records = edited_m_df.dropna(how="all").to_dict("records")
                p_records = edited_p_df.dropna(how="all").to_dict("records")
                pol_records = edited_pol_df.dropna(how="all").to_dict("records")

                if auto_fill_btn and h_records:
                    syms_to_fetch = tuple(sorted({str(r.get("代號") or "").strip().upper() for r in h_records if str(r.get("代號") or "").strip()}))
                    fetched = fetch_holding_market_info(syms_to_fetch)
                    for r in h_records:
                        sym = str(r.get("代號") or "").strip().upper()
                        if sym in fetched and fetched[sym]["price"] > 0:
                            r["配息頻率"] = fetched[sym]["freq"]
                            r["配息月份"] = fetched[sym]["months_str"]
                            r["年化配息率(%)"] = fetched[sym]["yield_pct"]
                        if sym in KNOWN_ETF_ATTRS:
                            r["槓桿倍數"] = KNOWN_ETF_ATTRS[sym]["lev"]
                            r["海外免健保"] = KNOWN_ETF_ATTRS[sym]["foreign"]

                new_cfg = {
                    "salary_monthly": f_salary, "rent_monthly": f_rent, "living_expense": f_living, "cash_reserve": f_cash,
                    "div_0050_pct": cfg["div_0050_pct"], "div_bond_pct": cfg["div_bond_pct"], "fire_multiple": f_fire,
                    "pledge_used": f_plg_u, "pledge_rate": f_plg_r, "safe_ltv": f_ltv,
                    "include_2x_base": f_inc2x, "use_real_holdings": f_use_real,
                    "rate_hike_pct": f_hike, "fx_drop_pct": f_fx,
                    "holdings": h_records, "mortgages": m_records, "personal_loans": p_records, "policy_loans": pol_records
                }
                st.session_state["cfg"] = sanitize_config(new_cfg)
                save_finance_config(st.session_state["cfg"])
                st.toast("✅ 已依最新配息紀錄自動更新表格！" if auto_fill_btn else "✅ 持股、多筆負債與財務參數已更新！", icon="🎉")
                st.rerun()

        if holding_details:
            with st.expander("🔎 展開：現有持股即時市價、質押市值與配息明細表", expanded=False):
                st.dataframe(pd.DataFrame(holding_details), use_container_width=True, hide_index=True)

# ==========================================
# 9. 工作區 4：📊 策略回測與訊號圖表
# ==========================================
elif nav_page == "📊 策略回測與圖表":
    st.title("📊 十年策略回測與訊號圖表")
    t_perf, t_tw, t_us, t_val = st.tabs(["📈 績效總表與淨值圖", "🇹🇼 0050.TW 訊號圖", "🇺🇸 QQQ 訊號圖", "💰 實際金額與質押"])

    def resample_by_freq(df_in, freq_label):
        if freq_label == "月底":
            return df_in.resample("ME").last().dropna()
        elif freq_label == "季底":
            return df_in.resample("QE").last().dropna()
        return df_in.copy()

    linked_data = data
    linked_res_opt = res_opt
    linked_res_v2 = res_v2
    linked_range_str = f"{data.index[0].strftime('%Y-%m-%d')} ~ {data.index[-1].strftime('%Y-%m-%d')}"

    with t_perf:
        with st.container(border=True):
            all_strats = ["0050+00662", "00685L + 00670L", "優化策略", "優化策略 2.0 (右肩鈍化)"]
            if is_mobile:
                time_preset = st.selectbox("📅 選擇回測時間區間", ["全部 (十年)", "近 5 年", "近 3 年", "近 1 年", "自訂區間"], index=0, key="perf_time_preset")
                selected_strats = st.multiselect("💼 選擇顯示的投資組合", options=all_strats, default=all_strats, key="perf_selected_strats")
                mc1, mc2 = st.columns(2)
                with mc1:
                    perf_dca_tw_wan = st.number_input("🇹🇼 台股月存 (萬)", 0.0, 100.0, 2.0, 0.5, key="perf_dca_tw_wan")
                with mc2:
                    perf_dca_us_wan = st.number_input("🇺🇸 美股月存 (萬)", 0.0, 100.0, 2.0, 0.5, key="perf_dca_us_wan")
                with st.expander("💰 展開：自訂各標的初始資金 (萬元)", expanded=False):
                    ic1, ic2 = st.columns(2)
                    with ic1:
                        init_0050 = st.number_input("0050 (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_0050")
                        init_00685L = st.number_input("00685L (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_00685L")
                        init_00865B = st.number_input("00865B (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_00865B")
                    with ic2:
                        init_00662 = st.number_input("00662 (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_00662")
                        init_00670L = st.number_input("00670L (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_00670L")
            else:
                fc1, fc2, fc3, fc4 = st.columns([0.95, 1.65, 0.70, 0.70])
                with fc1:
                    time_preset = st.selectbox("📅 選擇回測時間區間", ["全部 (十年)", "近 5 年", "近 3 年", "近 1 年", "自訂區間"], index=0, key="perf_time_preset")
                with fc2:
                    selected_strats = st.multiselect("💼 選擇顯示的投資組合", options=all_strats, default=all_strats, key="perf_selected_strats")
                with fc3:
                    perf_dca_tw_wan = st.number_input("🇹🇼 台股月存 (萬)", 0.0, 100.0, 2.0, 0.5, key="perf_dca_tw_wan", help="每月投入台股池金額；大跌加碼時自動以 1.5 倍投入。")
                with fc4:
                    perf_dca_us_wan = st.number_input("🇺🇸 美股月存 (萬)", 0.0, 100.0, 2.0, 0.5, key="perf_dca_us_wan", help="每月投入美股池金額；大跌加碼時自動以 1.5 倍投入。")

                st.markdown("**💰 各標的初始資金配置（萬元 TWD｜v3.6 右肩鈍化對照版）**")
                ic1, ic2, ic3, ic4, ic5 = st.columns(5)
                with ic1:
                    init_0050 = st.number_input("0050 (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_0050")
                with ic2:
                    init_00662 = st.number_input("00662 (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_00662")
                with ic3:
                    init_00685L = st.number_input("00685L (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_00685L")
                with ic4:
                    init_00670L = st.number_input("00670L (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_00670L")
                with ic5:
                    init_00865B = st.number_input("00865B (萬)", 0.0, 5000.0, 20.0, 5.0, key="init_00865B")

            total_init_wan = init_0050 + init_00662 + init_00685L + init_00670L + init_00865B
            total_dca_wan = perf_dca_tw_wan + perf_dca_us_wan
            st.caption(f"📌 初始總本金：**{total_init_wan:,.1f} 萬**｜常態月存：**{total_dca_wan:,.1f} 萬**（台 {perf_dca_tw_wan:g}萬 / 美 {perf_dca_us_wan:g}萬）")

            min_dt, max_dt = data.index[0].date(), data.index[-1].date()
            if time_preset == "全部 (十年)":
                sel_start, sel_end = min_dt, max_dt
            elif time_preset == "近 5 年":
                sel_start, sel_end = max(min_dt, (pd.to_datetime(max_dt) - pd.DateOffset(years=5)).date()), max_dt
            elif time_preset == "近 3 年":
                sel_start, sel_end = max(min_dt, (pd.to_datetime(max_dt) - pd.DateOffset(years=3)).date()), max_dt
            elif time_preset == "近 1 年":
                sel_start, sel_end = max(min_dt, (pd.to_datetime(max_dt) - pd.DateOffset(years=1)).date()), max_dt
            else:
                dc1, dc2 = st.columns(2)
                with dc1:
                    sel_start = st.date_input("起始日", value=min_dt, min_value=min_dt, max_value=max_dt, key="perf_custom_start")
                with dc2:
                    sel_end = st.date_input("結束日", value=max_dt, min_value=min_dt, max_value=max_dt, key="perf_custom_end")

        if sel_start >= sel_end:
            st.error("起始日必須早於結束日，請重新調整時間區間。")
        elif total_init_wan <= 0 and total_dca_wan <= 0:
            st.warning("初始資金與每月定期定額不可同時為 0，請至少填寫一項投入金額。")
        else:
            custom_init_alloc = {"tw_1x": init_0050 * 1e4, "us_1x": init_00662 * 1e4, "tw_2x": init_00685L * 1e4, "us_2x": init_00670L * 1e4, "bond": init_00865B * 1e4}
            custom_dca_tw, custom_dca_us = perf_dca_tw_wan * 1e4, perf_dca_us_wan * 1e4

            sub_data = data.loc[sel_start.strftime("%Y-%m-%d"):sel_end.strftime("%Y-%m-%d")]
            if len(sub_data) < 2:
                st.warning("所選區間資料筆數不足，請拉長日期範圍。")
                st.stop()

            p_res_1x,  p_tc_1x  = run_backtest(sub_data, "baseline_1x", init_alloc=custom_init_alloc, dca_tw=custom_dca_tw, dca_us=custom_dca_us)
            p_res_2x,  p_tc_2x  = run_backtest(sub_data, "baseline_2x", init_alloc=custom_init_alloc, dca_tw=custom_dca_tw, dca_us=custom_dca_us)
            p_res_opt, p_tc_opt = run_backtest(sub_data, "optimized", opt_params, init_alloc=custom_init_alloc, dca_tw=custom_dca_tw, dca_us=custom_dca_us)
            p_res_v2,  p_tc_v2  = run_backtest(sub_data, "optimized_v2", opt_params, init_alloc=custom_init_alloc, dca_tw=custom_dca_tw, dca_us=custom_dca_us)

            linked_data, linked_res_opt, linked_res_v2 = sub_data, p_res_opt, p_res_v2
            linked_range_str = f"{sel_start.strftime('%Y-%m-%d')} ~ {sel_end.strftime('%Y-%m-%d')}（共 {len(p_res_opt)} 週）"

            if not selected_strats:
                st.warning("請至少選擇一個投資組合以顯示績效總表與趨勢圖。")
            else:
                strat_map = {
                    "0050+00662":             (p_res_1x,  p_tc_1x,  "#94a3b8", "dash"),
                    "00685L + 00670L":        (p_res_2x,  p_tc_2x,  "#f59e0b", "solid"),
                    "優化策略":                 (p_res_opt, p_tc_opt, "#10b981", "solid"),
                    "優化策略 2.0 (右肩鈍化)":  (p_res_v2,  p_tc_v2,  "#22d3ee", "solid"),
                }

                st.caption(f"🔎 顯示區間：{linked_range_str}")
                st.dataframe(pd.DataFrame([calc_metrics(strat_map[nm][0], strat_map[nm][1], nm) for nm in selected_strats]), use_container_width=True, hide_index=True)

                has_v1 = "優化策略" in selected_strats
                has_v2 = "優化策略 2.0 (右肩鈍化)" in selected_strats
                show_alloc = has_v1 or has_v2

                if has_v1 and has_v2:
                    alloc_choice = st.radio("下圖動態配置佔比來源：", ["優化策略 2.0 (右肩鈍化)", "優化策略 (v1)"], horizontal=True, key="perf_alloc_src")
                    alloc_df = p_res_v2 if alloc_choice.startswith("優化策略 2.0") else p_res_opt
                    alloc_title = f"{alloc_choice} 動態配置佔比 (%)"
                elif has_v2:
                    alloc_df = p_res_v2
                    alloc_title = "優化策略 2.0 (右肩鈍化) 動態配置佔比 (%)"
                else:
                    alloc_df = p_res_opt
                    alloc_title = "優化策略動態配置佔比 (%)"

                if show_alloc:
                    fig_comb = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.46, 0.22, 0.32], subplot_titles=("總資產淨值曲線 (萬元 TWD)", "歷史回撤幅度 MDD (%)", alloc_title))
                else:
                    fig_comb = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08, row_heights=[0.65, 0.35], subplot_titles=("總資產淨值曲線 (萬元 TWD)", "歷史回撤幅度 MDD (%)"))

                for nm in selected_strats:
                    rdf, _, col_hex, dash_t = strat_map[nm]
                    lw = 2.6 if nm == "優化策略 2.0 (右肩鈍化)" else (2.2 if nm == "優化策略" else 1.6)
                    fig_comb.add_trace(go.Scatter(x=rdf.index, y=rdf["Equity"] / 1e4, name=nm, legendgroup="p", line=dict(color=col_hex, dash=dash_t, width=lw)), row=1, col=1)
                    fig_comb.add_trace(go.Scatter(x=rdf.index, y=rdf["Drawdown"] * 100, name=f"{nm} MDD", legendgroup="p", showlegend=False, line=dict(color=col_hex, dash=dash_t, width=lw if nm.startswith("優化策略") else 1.4)), row=2, col=1)

                if show_alloc:
                    for col, label, color in [("w_tw_1x", "0050", "#38bdf8"), ("w_tw_2x", "00685L", "#0284c7"), ("w_us_1x", "00662", "#a78bfa"), ("w_us_2x", "00670L", "#7c3aed"), ("w_bond", "00865B", "#34d399")]:
                        fig_comb.add_trace(go.Scatter(x=alloc_df.index, y=alloc_df[col] * 100, name=label, legendgroup="a", stackgroup="one", mode="none", fillcolor=color), row=3, col=1)

                fig_comb.update_layout(height=820 if show_alloc else 580, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", margin=dict(l=55, r=25, t=45, b=35))
                fig_comb.update_yaxes(title_text="萬元", row=1, col=1)
                fig_comb.update_yaxes(title_text="MDD (%)", row=2, col=1)
                if show_alloc:
                    fig_comb.update_yaxes(title_text="佔比 (%)", range=[0, 100], row=3, col=1)
                show_chart(fig_comb, mobile_height=640 if show_alloc else 460)

                st.divider()
                perf_freq = st.radio("報酬率趨勢圖週期：", ["月底", "季底", "每週"], horizontal=True, key="perf_roi_freq")
                start_ts = p_res_opt.index[0]

                def add_return_cols(df_in):
                    d = df_in.copy()
                    ratio = np.where(d["Invested"] > 0, d["Equity"] / d["Invested"], 1.0)
                    d["cum_roi"] = (ratio - 1.0) * 100.0
                    years_elapsed = (d.index - start_ts).days / 365.25
                    safe_years = np.where(years_elapsed >= 1.0, years_elapsed, 1.0)
                    d["ann_roi"] = np.where((years_elapsed >= 1.0) & (d["Invested"] > 0), (np.power(np.maximum(ratio, 1e-6), 1.0 / safe_years) - 1.0) * 100.0, np.nan)
                    return d

                fig_cum = go.Figure()
                for nm in selected_strats:
                    rdf, _, col_hex, dash_t = strat_map[nm]
                    df_r = add_return_cols(resample_by_freq(rdf, perf_freq))
                    fig_cum.add_trace(go.Scatter(x=df_r.index, y=df_r["cum_roi"], name=nm, line=dict(color=col_hex, width=2.5 if nm.startswith("優化策略") else 1.6, dash=dash_t), fill="tozeroy" if nm == "優化策略 2.0 (右肩鈍化)" else None, fillcolor="rgba(34, 211, 238, 0.08)" if nm == "優化策略 2.0 (右肩鈍化)" else None))
                fig_cum.add_hline(y=0, line_dash="dot", line_color="rgba(148, 163, 184, 0.4)", line_width=1)
                fig_cum.update_layout(title=f"累積報酬率趨勢圖（%｜{perf_freq}）", yaxis_title="累積報酬率 (%)", height=380, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", margin=dict(l=50, r=25, t=50, b=35))
                fig_cum.update_yaxes(gridcolor="rgba(148, 163, 184, 0.12)")
                show_chart(fig_cum, mobile_height=310)

                fig_ann = go.Figure()
                for nm in selected_strats:
                    rdf, _, col_hex, dash_t = strat_map[nm]
                    df_r = add_return_cols(resample_by_freq(rdf, perf_freq))
                    fig_ann.add_trace(go.Scatter(x=df_r.index, y=df_r["ann_roi"], name=nm, line=dict(color=col_hex, width=2.5 if nm.startswith("優化策略") else 1.6, dash=dash_t), fill="tozeroy" if nm == "優化策略 2.0 (右肩鈍化)" else None, fillcolor="rgba(34, 211, 238, 0.08)" if nm == "優化策略 2.0 (右肩鈍化)" else None))
                fig_ann.add_hline(y=0, line_dash="dot", line_color="rgba(148, 163, 184, 0.4)", line_width=1)
                fig_ann.update_layout(title=f"年化報酬率趨勢圖（%｜{perf_freq}｜滿 1 年起繪製）", yaxis_title="年化報酬率 (%)", height=380, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", margin=dict(l=50, r=25, t=50, b=35))
                fig_ann.update_yaxes(gridcolor="rgba(148, 163, 184, 0.12)")
                show_chart(fig_ann, mobile_height=310)
                st.caption("ℹ️ 報酬率皆以所選區間之「總投入本金」為分母計算，屬保守口徑。")

    with t_tw:
        st.caption(f"🔎 連動顯示區間：{linked_range_str}")
        c_tw1, c_tw2 = st.columns([1.1, 1.3])
        with c_tw1:
            tw_view = st.radio("顯示模式：", ["周_ETF轉換策略", "月_存股策略"], horizontal=True, key="tw_v")
        with c_tw2:
            tw_src = st.radio("訊號來源：", ["優化策略 2.0 (右肩鈍化)", "優化策略 (v1)"], horizontal=True, key="tw_src")
        tw_dca_disp = st.session_state.get("perf_dca_tw_wan", 2.0)
        is_v2_tw = tw_src.startswith("優化策略 2.0")
        show_chart(plot_signal_chart(linked_data, linked_res_v2 if is_v2_tw else linked_res_opt, "tw", "0050.TW", "tw_1x", "Price (TWD)", opt_params, view_mode=tw_view, dca_wan=tw_dca_disp, show_ma5w=is_v2_tw, strat_tag="策略2.0" if is_v2_tw else "v1"), mobile_height=520)

    with t_us:
        st.caption(f"🔎 連動顯示區間：{linked_range_str}")
        c_us1, c_us2 = st.columns([1.1, 1.3])
        with c_us1:
            us_view = st.radio("顯示模式：", ["周_ETF轉換策略", "月_存股策略"], horizontal=True, key="us_v")
        with c_us2:
            us_src = st.radio("訊號來源：", ["優化策略 2.0 (右肩鈍化)", "優化策略 (v1)"], horizontal=True, key="us_src")
        us_dca_disp = st.session_state.get("perf_dca_us_wan", 2.0)
        is_v2_us = us_src.startswith("優化策略 2.0")
        show_chart(plot_signal_chart(linked_data, linked_res_v2 if is_v2_us else linked_res_opt, "us", "QQQ", "qqq", "Price (USD)", opt_params, view_mode=us_view, dca_wan=us_dca_disp, show_ma5w=is_v2_us, strat_tag="策略2.0" if is_v2_us else "v1"), mobile_height=520)

    with t_val:
        st.caption(f"🔎 連動顯示區間：{linked_range_str} ｜ 💡 實務建議：開立「質押不動倉帳戶（只進不出）」與「動態輪動帳戶」，避免換倉誤賣已質押庫存。")
        vc1, vc2 = st.columns([1.0, 1.3])
        with vc1:
            bar_freq = st.radio("柱狀圖週期：", ["月底", "季底", "每週"], horizontal=True, key="val_bar_freq")
        with vc2:
            val_src = st.radio("檢視策略：", ["優化策略 2.0 (右肩鈍化)", "優化策略 (v1)"], horizontal=True, key="val_strat_src")
        src_df = linked_res_v2 if val_src.startswith("優化策略 2.0") else linked_res_opt
        df_bar = resample_by_freq(src_df, bar_freq)
        if df_bar.empty:
            df_bar = src_df.copy()

        df_bar["base_tw_1x"] = np.minimum(df_bar["v_tw_1x"], df_bar["Equity"] * 0.10)
        df_bar["base_us_1x"] = np.minimum(df_bar["v_us_1x"], df_bar["Equity"] * 0.10)
        df_bar["base_bond"]  = np.minimum(df_bar["v_bond"],  df_bar["Equity"] * 0.05)
        df_bar["base_tw_2x"] = np.minimum(df_bar["v_tw_2x"], df_bar["Equity"] * 0.10)
        df_bar["base_us_2x"] = np.minimum(df_bar["v_us_2x"], df_bar["Equity"] * 0.10)
        df_bar["pledge_base_total"] = df_bar["base_tw_1x"] + df_bar["base_us_1x"] + df_bar["base_bond"] + (df_bar["base_tw_2x"] + df_bar["base_us_2x"] if include_2x_base else 0.0)
        df_bar["max_loan_60"] = df_bar["pledge_base_total"] * 0.60
        df_bar["safe_loan"] = df_bar["pledge_base_total"] * (safe_ltv / 100.0)
        maint_ratio = (100.0 / safe_ltv) * 100.0
        last_bar = df_bar.iloc[-1]

        render_metrics([
            ("最新總資產淨值", f"{last_bar['Equity']/1e4:,.1f} 萬"),
            ("不動底倉市值", f"{last_bar['pledge_base_total']/1e4:,.1f} 萬"),
            ("最高可貸 (6成)", f"{last_bar['max_loan_60']/1e4:,.1f} 萬"),
            (f"安全額度 ({safe_ltv}%成)", f"{last_bar['safe_loan']/1e4:,.1f} 萬", f"維持率 {maint_ratio:.0f}%"),
        ])

        fig_vb = go.Figure()
        for col, label, color in [("v_tw_1x", "0050", "#38bdf8"), ("v_tw_2x", "00685L", "#0284c7"), ("v_us_1x", "00662", "#a78bfa"), ("v_us_2x", "00670L", "#7c3aed"), ("v_bond", "00865B", "#34d399")]:
            fig_vb.add_trace(go.Bar(x=df_bar.index, y=df_bar[col]/1e4, name=label, marker_color=color))
        fig_vb.add_trace(go.Scatter(x=df_bar.index, y=df_bar["Equity"]/1e4, name="總資產線", line=dict(color="#f8fafc", width=2)))
        fig_vb.update_layout(title=f"各標的實際金額配置柱狀圖（{val_src}｜萬元 TWD｜{bar_freq}）", barmode="stack", height=420, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", margin=dict(l=50, r=25, t=50, b=35))
        show_chart(fig_vb, mobile_height=330)

        fig_pl = go.Figure()
        b_items = [("base_tw_1x", "0050 底倉", "#38bdf8"), ("base_us_1x", "00662 底倉", "#a78bfa"), ("base_bond", "00865B 底倉", "#34d399")]
        if include_2x_base:
            b_items.extend([("base_tw_2x", "00685L 底倉", "#0284c7"), ("base_us_2x", "00670L 底倉", "#7c3aed")])
        for col, label, color in b_items:
            fig_pl.add_trace(go.Bar(x=df_bar.index, y=df_bar[col]/1e4, name=label, marker_color=color, opacity=0.85))
        fig_pl.add_trace(go.Scatter(x=df_bar.index, y=df_bar["max_loan_60"]/1e4, name="最高額度 (60%)", line=dict(color="#facc15", width=2, dash="dash")))
        fig_pl.add_trace(go.Scatter(x=df_bar.index, y=df_bar["safe_loan"]/1e4, name=f"安全額度 ({safe_ltv}%)", line=dict(color="#f43f5e", width=2.5)))
        fig_pl.update_layout(title=f"不動底倉資金狀況與可股票質押金額趨勢（{val_src}｜萬元 TWD）", barmode="stack", height=420, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", margin=dict(l=50, r=25, t=50, b=35))
        show_chart(fig_pl, mobile_height=330)

        with st.expander("🛡️ 展開：底倉質押維持率壓力測試表（含美元匯損）", expanded=not is_mobile):
            scenarios = [("目前 (0%)", 0.00, 0.00), ("中度修正 (-20%)", 0.20, fx_drop_pct / 200.0), ("熊市大跌 (-30%)", 0.30, fx_drop_pct / 100.0), ("極端股災 (-40%)", 0.40, fx_drop_pct / 100.0), ("金融海嘯 (-50%)", 0.50, fx_drop_pct / 100.0)]
            l_safe, l_max = last_bar["safe_loan"], last_bar["max_loan_60"]
            def badge(r):
                return "🔴 追繳 (<130%)" if r < 130 else ("🟡 警戒 (130%~160%)" if r < 160 else "🟢 安全 (≥160%)")
            s_rows = []
            for lbl, drp, fxd in scenarios:
                col_v = (last_bar["base_tw_1x"] + last_bar["base_us_1x"]) * (1 - drp) + last_bar["base_bond"] * (1 - fxd) + ((last_bar["base_tw_2x"] + last_bar["base_us_2x"]) * max(0.0, 1 - 2 * drp) if include_2x_base else 0.0)
                mrs, mrm = (col_v / l_safe * 100) if l_safe > 0 else 0, (col_v / l_max * 100) if l_max > 0 else 0
                s_rows.append({"壓力情境": lbl, "短債匯損": f"-{fxd*100:.1f}%", "剩餘擔保品(萬)": round(col_v/1e4, 1), f"安全{safe_ltv}%維持率": round(mrs, 1), "安全狀態": badge(mrs), "借滿60%維持率": round(mrm, 1), "補繳缺口(萬)": round(max(0.0, l_safe * 1.30 - col_v)/1e4, 1)})
            st.dataframe(pd.DataFrame(s_rows), use_container_width=True, hide_index=True)
Analyzing financial simulation performance metrics across multi-year testing regimes
