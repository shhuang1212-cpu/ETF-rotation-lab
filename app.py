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
    div[data-testid="stMetric"] {
        padding: 10px 12px !important;
    }
    div[data-testid="stMetricLabel"] > div {
        font-size: 0.78rem !important;
    }
    div[data-testid="stMetricValue"] > div {
        font-size: 1.25rem !important;
    }
    .stTabs [data-baseweb="tab"] {
        padding: 8px 12px !important;
        font-size: 0.85rem !important;
    }
""" if is_mobile else """
    .block-container {
        padding-top: 2.8rem;
        padding-bottom: 2.5rem;
        max-width: 1400px;
    }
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
    div[data-testid="stMetricLabel"] > div {{
        font-size: 0.85rem !important;
        color: #94a3b8 !important;
    }}
    div[data-testid="stMetricValue"] > div {{
        font-size: 1.55rem !important;
        font-weight: 700 !important;
        color: #f8fafc !important;
    }}
    .stTabs [data-baseweb="tab-list"] {{
        gap: 6px;
        overflow-x: auto;
        flex-wrap: nowrap;
    }}
    .stTabs [data-baseweb="tab"] {{
        background-color: #111827;
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 8px;
        padding: 8px 14px;
        color: #cbd5e1;
        white-space: nowrap;
    }}
    .stTabs [aria-selected="true"] {{
        background-color: #0f766e !important;
        border-color: #14b8a6 !important;
        color: #ffffff !important;
    }}
    section[data-testid="stSidebar"] {{
        background-color: #0b1120;
        border-right: 1px solid rgba(148, 163, 184, 0.12);
    }}
    @media (max-width: 768px) {{
        .block-container {{
            padding-top: 4.2rem !important;
            padding-left: 0.75rem !important;
            padding-right: 0.75rem !important;
        }}
        div[data-testid="stMetricValue"] > div {{
            font-size: 1.25rem !important;
        }}
    }}
</style>
""", unsafe_allow_html=True)

def render_metrics(items):
    """電腦版 1x4 排列；手機版自動轉為 2x2 網格避免數字截斷"""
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
    """依電腦版 / 手機版自動優化圖表邊距、高度與工具列"""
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
# 2. 固定策略常數與設定檔管理 (相容舊版 JSON)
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
VIXTWN_CSV_FILE = "vixtwn.csv"  # 若有期交所 VIXTWN 日線檔 (欄位: Date, Close)，放同目錄即可自動載入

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
        {
            "名稱": "自住房貸",
            "房屋估值(萬)": 1800.0,
            "原始貸款(萬)": 900.0,
            "起貸日期": "2023-01-01",
            "年期(年)": 30,
            "寬限期(年)": 3,
            "年利率(%)": 2.25
        }
    ],
    "personal_loans": [
        {
            "名稱": "信貸A",
            "原始貸款(萬)": 120.0,
            "起貸日期": "2025-01-01",
            "總期數(月)": 84,
            "寬限期(月)": 0,
            "年利率(%)": 3.80
        }
    ],
    "policy_loans": [
        {
            "保單名稱": "儲蓄險保單A",
            "可貸總額度(萬)": 150.0,
            "目前已借(萬)": 0.0,
            "起貸日期": "2026-01-01",
            "年利率(%)": 3.50
        }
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
        m_list = []
        for item in raw_cfg["mortgages"]:
            if not isinstance(item, dict):
                continue
            m_list.append({
                "名稱": str(item.get("名稱") or "房貸"),
                "房屋估值(萬)": float(item.get("房屋估值(萬)", 0.0) or 0.0),
                "原始貸款(萬)": float(item.get("原始貸款(萬)", 0.0) or 0.0),
                "起貸日期": _to_date_str(item.get("起貸日期"), "2023-01-01"),
                "年期(年)": int(round(float(item.get("年期(年)", 30) or 30))),
                "寬限期(年)": int(round(float(item.get("寬限期(年)", 0) or 0))),
                "年利率(%)": float(item.get("年利率(%)", 2.25) or 2.25),
            })
        clean["mortgages"] = m_list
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
        p_list = []
        for item in raw_cfg["personal_loans"]:
            if not isinstance(item, dict):
                continue
            p_list.append({
                "名稱": str(item.get("名稱") or "信貸"),
                "原始貸款(萬)": float(item.get("原始貸款(萬)", 0.0) or 0.0),
                "起貸日期": _to_date_str(item.get("起貸日期"), "2025-01-01"),
                "總期數(月)": int(round(float(item.get("總期數(月)", 84) or 84))),
                "寬限期(月)": int(round(float(item.get("寬限期(月)", 0) or 0))),
                "年利率(%)": float(item.get("年利率(%)", 3.80) or 3.80),
            })
        clean["personal_loans"] = p_list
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
        pol_list = []
        for item in raw_cfg["policy_loans"]:
            if not isinstance(item, dict):
                continue
            pol_list.append({
                "保單名稱": str(item.get("保單名稱") or "保單"),
                "可貸總額度(萬)": float(item.get("可貸總額度(萬)", 0.0) or 0.0),
                "目前已借(萬)": float(item.get("目前已借(萬)", 0.0) or 0.0),
                "起貸日期": _to_date_str(item.get("起貸日期"), "2026-01-01"),
                "年利率(%)": float(item.get("年利率(%)", 3.50) or 3.50),
            })
        clean["policy_loans"] = pol_list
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
        return {
            "rem_bal": 0.0, "cur_pmt": 0.0, "post_grace_pmt": 0.0, "stressed_pmt": 0.0,
            "rem_months": 0, "in_grace": False,
            "grace_end_ym": "無", "maturity_ym": maturity_dt.strftime("%Y-%m")
        }

    elapsed = max(0, (today.year - st_dt.year) * 12 + (today.month - st_dt.month))
    if elapsed >= total_months:
        return {
            "rem_bal": 0.0, "cur_pmt": 0.0, "post_grace_pmt": 0.0, "stressed_pmt": 0.0,
            "rem_months": 0, "in_grace": False,
            "grace_end_ym": "已清償", "maturity_ym": maturity_dt.strftime("%Y-%m")
        }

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
        "rem_bal": rem_bal,
        "cur_pmt": cur_pmt,
        "post_grace_pmt": post_grace_pmt,
        "stressed_pmt": stressed_pmt,
        "rem_months": rem_months,
        "in_grace": in_grace,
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
        m_sum = sum(
            loan_pmt_at(m["原始貸款(萬)"], m["年利率(%)"], m["年期(年)"] * 12, m["寬限期(年)"] * 12, m["起貸日期"], dt)
            for m in mortgages
        )
        p_sum = sum(
            loan_pmt_at(p["原始貸款(萬)"], p["年利率(%)"], p["總期數(月)"], p["寬限期(月)"], p["起貸日期"], dt)
            for p in personal_loans
        )
        rows.append({
            "Date": dt,
            "房貸月付": round(m_sum, 3),
            "信貸月付": round(p_sum, 3),
            "質押與保單息": round(other_int_m, 3),
            "總月付金": round(m_sum + p_sum + other_int_m, 3)
        })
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
        price = 0.0
        yield_pct = 0.0
        freq = "不配息"
        months_str = ""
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
                            freq = "月配"
                            months_str = "1,2,3,4,5,6,7,8,9,10,11,12"
                        elif n_m >= 3:
                            freq = "季配"
                            months_str = ",".join(str(m) for m in recent_months)
                        elif n_m == 2:
                            freq = "半年配"
                            months_str = ",".join(str(m) for m in recent_months)
                        elif n_m == 1:
                            freq = "年配"
                            months_str = str(recent_months[0])
                break
            except Exception:
                continue
        info[sym] = {
            "price": price,
            "yield_pct": yield_pct,
            "freq": freq,
            "months_str": months_str
        }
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
    defaults = {
        "年配": [1],
        "半年配": [1, 7],
        "季配": [1, 4, 7, 10],
        "月配": list(range(1, 13)),
    }
    return defaults.get(freq_str, [])

TICKERS = {
    "tw_1x":   "00
