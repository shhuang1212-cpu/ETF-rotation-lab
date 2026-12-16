"""財富自由決策中樞 | streamlit run app.py

預設只在各自的 Streamlit 工作階段保留財務資料，離開前請匯出 JSON。
僅限私人單人部署可設環境變數 FINANCE_SINGLE_USER=1，沿用 finance_config.json。
"""
from copy import deepcopy
from html import escape
from inspect import signature
from pathlib import Path
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor

import os
import json
import time
import datetime
import urllib.request
import urllib.error
import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

try:
    from google import genai
    from google.genai import types as genai_types
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False
    genai_types = None

# 1. 全站版面。導覽狀態與控制項分開，切換螢幕時保留目前頁面。
# Streamlit 1.50 以後使用 width，既有部署則沿用原參數。
STRETCH = ({"width":"stretch"} if tuple(map(int, st.__version__.split(".")[:2])) >= (1, 51)
           else {"use_container_width":True})
st.set_page_config(page_title="財富自由決策中樞 | ETF Rotation Lab",
                   page_icon="📈", layout="wide", initial_sidebar_state="auto")
TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
TODAY = datetime.datetime.now(TAIPEI).date()
state = st.session_state
try:
    mobile_device = bool(re.search("Android|iPhone|iPod|Mobile", st.context.headers.get("User-Agent", ""), re.I))
except (AttributeError, RuntimeError):
    mobile_device = False

def html(content):
    # 自訂卡片只接受固定標籤。含使用者文字的欄位必須先 escape。
    st.markdown(content, unsafe_allow_html=True)


def icon(name):
    paths = {
        "logo": '<path d="M4 19V13M10 19V9M16 19V5" stroke-width="3"/><circle cx="21" cy="4" r="1" fill="currentColor"/>',
        "cash": '<rect x="2" y="5" width="20" height="14" rx="3"/><path d="M2 10h20m-15 5h4"/>',
        "shield": '<path d="M12 2 3.5 5.4V11c0 5.6 4.6 9.1 8.5 11 4-1.9 8.5-5.4 8.5-11V5.4Z"/><path d="m8 11.5 2.8 2.8 5.4-5.5"/>',
        "lever": '<path d="M3 18a10 10 0 1 1 18 0M12 14l5-6"/><circle cx="12" cy="14" r="1.6"/>',
        "vault": '<rect x="3" y="3" width="18" height="18" rx="4"/><circle cx="12" cy="12" r="4"/><path d="M2 8h2m-2 8h2m8-4 3 3"/>',
        "check": '<path d="m5 12 4 4L19 6"/>',
    }
    return ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            + paths[name] + '</svg>')


html("""
<style>
[data-testid=stAppViewContainer],.stApp {
 --ink:#132f40; --muted:#50677a; --line:#dfe7ed; --accent:#00765e; --sheet:#fff;
 --wash:#f4f7fa; --soft:#e3f5f0; --blue:#355fc1; --tint:#edf2ff;
 --caution:#965100; --sand:#fff1d7; --urgent:#b22737; --rose:#ffe9ec;
 background:var(--wash);font-variant-numeric:tabular-nums;
}
@supports (color:light-dark(white,black)){
 .stApp,[data-testid=stAppViewContainer]{
 --ink:light-dark(#132f40,#e8f1f7);--muted:light-dark(#50677a,#aec1d2);
 --line:light-dark(#dfe7ed,#354453);--sheet:light-dark(#fff,#182331);
 --wash:light-dark(#f4f7fa,#0f1721);--soft:light-dark(#e3f5f0,#153d38);
 --accent:light-dark(#00765e,#64dfc6);--blue:light-dark(#355fc1,#a7c4ff);
 --tint:light-dark(#edf2ff,#233853);--caution:light-dark(#965100,#ffca76);
 --sand:light-dark(#fff1d7,#49331c);--urgent:light-dark(#b22737,#ffabba);--rose:light-dark(#ffe9ec,#4d2532)}
}
[data-testid=stHeader]{background:transparent;height:3rem}
.stApp .block-container{max-width:1360px;padding:3.9rem clamp(1.4rem,3.35vw,3.65rem) 3.6rem}
.stApp :is(h1,h2,h3,h4,h5){color:var(--ink);font-weight:700;letter-spacing:-.02em;line-height:1.4}
.stApp h1{font-size:1.85rem;padding:0 0 .22rem}.stApp h2{font-size:1.36rem}
.stApp h3{font-size:1.16rem;padding:.25rem 0}.stApp h5{font-size:1.02rem}
.stApp [data-testid=stCaptionContainer] p{color:var(--muted);line-height:1.65}
.stApp [data-testid=stSidebar]{background:var(--sheet);border-right:1px solid var(--line)}
.stApp [data-testid=stSidebarUserContent]{padding:0 1.25rem 1.4rem}
.brand,.ff-row,.ff-head,.ff-meta,.ff-value,.ff-title,.ff-khead,.ff-brand{display:flex;align-items:center;gap:10px}
.brand{color:var(--ink);padding:0 2px 12px;font-size:1.06rem;line-height:1.5;font-weight:750}
.brand small{display:block;font-size:.69rem;letter-spacing:.14em;color:var(--muted);font-weight:600}
.ff-logo{background:#007b66;display:grid;place-items:center;color:white;border-radius:12px;width:41px;height:41px}
.ff-logo svg{width:25px;height:25px}
.stApp .st-key-side_menu [data-testid=stVerticalBlock],.stApp [data-testid=stVerticalBlock].st-key-side_menu{gap:4px}
.side-label{color:var(--muted);font-size:.77rem;font-weight:600;letter-spacing:.08em;margin:14px 0 5px 12px}
.stApp [data-testid=stSidebar] .st-key-side_menu button{
 justify-content:flex-start!important;min-height:43px;padding:8px 13px;
 gap:12px;color:var(--muted);border:1px solid transparent;border-radius:10px;background:transparent;box-shadow:none}
.stApp [data-testid=stSidebar] .st-key-side_menu button p{font-size:.94rem;font-weight:550;line-height:1.4}
.stApp [data-testid=stSidebar] .st-key-side_menu button:hover{background:var(--wash);color:var(--ink)}
.stApp [data-testid=stSidebar] .st-key-side_menu button[kind=primary]{
 background:var(--soft);color:var(--accent);border-color:transparent}
.stApp [data-testid=stSidebar] .st-key-side_menu button[kind=primary] p{font-weight:700}
.stApp :is(.stButton,.stDownloadButton,.stFormSubmitButton) button{border-radius:10px;min-height:42px;font-weight:600}
.stApp :is(.stButton,.stFormSubmitButton) button[kind^=primary] {background:#007960;border:1px solid #007960;color:white}
.stApp :is(.stButton,.stFormSubmitButton) button[kind^=primary]:hover{background:#00634f}
.stApp :is(.stButton,.stDownloadButton,.stFormSubmitButton) button[kind^=secondary]{background:var(--sheet);border:1px solid var(--line);color:var(--ink)}
.stApp :is(.stButton,.stDownloadButton,.stFormSubmitButton) button[kind^=secondary]:hover{border-color:var(--accent);color:var(--accent)}
.stApp button:focus-visible{outline:3px solid #4295f2!important;outline-offset:2px}
.stApp :is([data-testid=stMetric],[data-testid=stForm],[data-testid=stExpander] details,[data-testid=stVerticalBlockBorderWrapper]):not([style*="border: none"]){
 border-color:var(--line);border-radius:14px}
.stApp :is([data-testid=stExpander] details,[data-testid=stForm]){background:var(--sheet)}
.stApp [data-testid=stMetric]{background:var(--sheet);border:1px solid var(--line);padding:14px 16px;min-height:112px}
.stApp [data-testid=stMetricLabel] p{color:var(--muted);font-size:.84rem;white-space:normal;line-height:1.4}
.stApp [data-testid=stMetricValue]>div{font-size:clamp(1.18rem,1.65vw,1.55rem);font-weight:700;color:var(--ink);white-space:normal;overflow-wrap:anywhere}
.stApp [data-testid=stMetricDelta] *{white-space:normal;line-height:1.4}
.stApp .stTabs [data-baseweb=tab-list]{gap:7px;overflow-x:auto}
.stApp .stTabs [data-baseweb=tab]{color:var(--muted);padding:8px 13px;height:auto;min-height:42px;white-space:nowrap}
.stApp .stTabs [aria-selected=true]{color:var(--accent);background:var(--soft);border-radius:10px}
.stApp [data-baseweb=tab-highlight]{background:var(--accent)}
.stApp [data-testid=stPlotlyChart]{border-radius:14px;overflow:hidden}
.stApp .st-key-mobile_nav{display:none}.stApp .st-key-topbar [data-testid=stHorizontalBlock]{align-items:center}
.ff-title{color:var(--ink);font-size:clamp(1.5rem,2.1vw,1.91rem);font-weight:750;line-height:1.4;flex-wrap:wrap;gap:10px;letter-spacing:-.025em}
.ff-meta,.ff-small{color:var(--muted);line-height:1.6;font-size:.84rem}.ff-meta{flex-wrap:wrap;margin-top:4px;gap:5px 13px}
.ff-pill{font-size:.76rem;font-weight:650;display:inline-flex;align-items:center;gap:5px;padding:4px 10px;line-height:1.45;border-radius:30px;background:var(--soft);color:var(--accent);letter-spacing:0;white-space:nowrap}
.ff-pill.warn,.ff-kicon.warn{background:var(--sand);color:var(--caution)}
.ff-pill.bad,.ff-kicon.bad{background:var(--rose);color:var(--urgent)}
.ff-pill.blue,.ff-kicon.blue{background:var(--tint);color:var(--blue)}
.ff-hero{position:relative;isolation:isolate;overflow:hidden;display:grid;grid-template-columns:1.4fr 1fr;align-items:center;
 gap:24px;padding:27px 32px;color:#fff;background:linear-gradient(110deg,#092a3a 5%,#0c3f4b 60%,#076654);border-radius:20px}
.ff-art{position:absolute;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none}
.ff-hero .ff-small{color:#c6e2e5;max-width:42em;font-size:.91rem}
.ff-hero .ff-pill{background:#155b57;color:#adffe6}.ff-hero .ff-pill.warn{background:#67481f;color:#ffe1a3}
.ff-hero .ff-pill.bad{background:#7f2c42;color:#ffe1e7}.ff-hero .ff-pill.blue{background:#214d65;color:#d1edff}
.ff-priority{font-size:clamp(1.38rem,2vw,1.85rem);font-weight:700;line-height:1.42;letter-spacing:-.01em;margin:12px 0 6px}
.ff-goal{display:flex;align-items:center;gap:18px;border-left:1px solid #fff3;padding-left:clamp(15px,2vw,32px)}
.ff-ring{width:104px;flex-shrink:0;position:relative;aspect-ratio:1;display:grid;place-items:center}
.ff-ring svg{position:absolute;inset:0;width:100%;height:100%}
.ff-ring b{font-size:1.2rem;letter-spacing:-.03em}
.ff-goal strong{font-size:1.18rem;display:block;margin:6px 0 4px;line-height:1.45}
.ff-grid,.ff-pair{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}
.ff-pair{grid-template-columns:repeat(2,minmax(0,1fr))}
.ff-tile{min-width:0;background:var(--sheet);padding:18px 20px;border:1px solid var(--line);border-radius:16px;box-shadow:0 2px 4px #15364503;color:var(--ink)}
.ff-khead{color:var(--muted);font-weight:550;font-size:.91rem;gap:9px}
.ff-kicon{flex:none;width:32px;height:32px;display:grid;place-items:center;border-radius:10px;background:var(--soft);color:var(--accent)}
.ff-value{font-size:clamp(1.45rem,1.96vw,1.88rem);font-weight:720;line-height:1.25;letter-spacing:-.02em;margin:12px 0 6px;align-items:baseline;gap:5px;flex-wrap:wrap}
.ff-value span{font-size:.85rem;font-weight:500;color:var(--muted)}
.ff-head{color:var(--ink);font-size:1.15rem;font-weight:700;justify-content:space-between;flex-wrap:wrap;margin:9px 0 0}
.ff-head .ff-small{font-weight:400}.ff-head.first{margin-top:0;font-size:1.02rem}
.ff-chart{width:100%;height:82px;display:block;overflow:visible;margin:10px 0 5px}
.ff-between{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
.ff-line{height:7px;border-radius:99px;overflow:hidden;background:var(--line);margin:10px 0}
.ff-line i{display:block;height:100%;background:var(--accent);border-radius:99px}
.ff-line i.warn{background:#d5952e}
.ff-funding{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}
.ff-steps{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:12px 0}
.ff-steps span{font-size:.88rem;color:var(--muted);font-weight:550}.ff-steps b{color:var(--accent);margin-right:6px}
.ff-steps i{width:26px;border-top:1px solid var(--line);margin:0 4px}
.ff-note{padding:14px;border-radius:12px;background:var(--wash);color:var(--muted);font-size:.82rem;line-height:1.65}
@media(max-width:1170px){
 .ff-hero{padding:24px;gap:16px;grid-template-columns:1.15fr 1fr}.ff-goal{gap:12px;padding-left:16px}
 .ff-ring{width:92px}.ff-tile{padding:15px}.ff-grid,.ff-pair{gap:10px}
 .ff-khead{font-size:.86rem;gap:6px}.ff-kicon{width:27px;height:27px}
}
@media(max-width:1040px){
 .ff-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
 .ff-hero{grid-template-columns:1fr}.ff-goal{padding:14px 0 0;border:0;border-top:1px solid #fff3;gap:22px}
 .ff-ring{width:84px}.ff-goal strong{margin:1px 0}.ff-ring b{font-size:1rem}
 .ff-funding{grid-template-columns:1fr}.ff-khead{font-size:.9rem}
}
@media(max-width:800px){
 .stApp .st-key-mobile_nav{display:block}
 .stApp .block-container{padding:3.6rem 15px 2.5rem}
 .ff-pair{grid-template-columns:1fr}.ff-hero{padding:19px;border-radius:16px}
 .ff-grid{gap:9px}.ff-tile{padding:14px;border-radius:13px}
 .ff-value{font-size:1.42rem;margin:8px 0 3px}.ff-small,.ff-meta{font-size:.79rem}
 .ff-head{font-size:1.08rem;gap:4px}.ff-khead{font-size:.84rem}
 .ff-kicon{width:25px;height:25px;border-radius:8px}.ff-kicon svg{width:17px;height:17px}
 .ff-hero .ff-small{font-size:.85rem}.ff-goal{gap:14px}.ff-steps i{display:none}
 .stApp .st-key-topbar [data-testid=stHorizontalBlock]{gap:9px;display:grid;grid-template-columns:1fr 1fr}
 .stApp .st-key-topbar [data-testid=stColumn]{width:100%!important;min-width:0!important}
 .stApp .st-key-topbar [data-testid=stColumn]:first-child{grid-column:1 / -1}
 .stApp h1{font-size:1.48rem}.stApp h3{font-size:1.07rem}
 .stApp [data-testid=stMetric]{min-height:0}
 .stApp input{font-size:16px}
}
@media(max-width:365px){.ff-kicon{display:none}.ff-tile{padding:12px}.ff-grid{gap:7px}.ff-hero{padding:15px}}
.stApp [data-testid=stMarkdownContainer]:has(> :is(.ff-pair,.ff-grid,.ff-hero,.ff-head,.ff-title,.ff-note,.side-label,.ff-steps,.brand)){margin-bottom:0!important}
.stApp [data-testid=stSidebar] .st-key-side_menu .stButton button[kind=secondary]{border-color:transparent;background:transparent;color:var(--muted)}
.stApp [data-testid=stSidebar] .st-key-side_menu .stButton button[kind=secondary]:hover{color:var(--accent);background:var(--wash)}
.stApp [data-testid=stSidebar] .st-key-side_menu .stButton button > div{justify-content:flex-start;width:100%;gap:12px}
.stApp [data-testid=stSidebar] .st-key-side_menu .stButton button p{text-align:left}
.stApp [data-testid=stSidebarUserContent]{padding:0 1rem 1.2rem}
.stApp .st-key-side_menu .side-label{margin:10px 0 3px 12px}
.stApp .brand{padding-bottom:0}
.stApp [data-testid=stForm] hr{margin:.4rem 0}
.stApp [data-testid=stCaptionContainer] p,.stApp [data-testid=stCaptionContainer]{color:var(--muted)!important;opacity:1}
.stApp .ff-hero{box-shadow:0 5px 12px #1536450b}
.stApp [data-testid=stHeader]{background:var(--wash)}
.stApp [data-testid=stForm] [data-testid=stExpander] details{border-color:var(--line)}
.stApp [data-testid=stHeader] [data-testid=stAppDeployButton]{display:none}
@media(min-width:801px){.stApp .block-container{padding-top:2.45rem}}
@media(max-width:800px){.stApp .block-container{padding-top:3.25rem}.ff-hero{gap:13px}.ff-priority{margin-top:8px}}
</style>
""")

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
    # 全站時間軸圖表統一啟用「貫穿所有上下子圖的同一時間軸虛線 (Spike Line)」
    has_x_axis = any(k.startswith("xaxis") for k in fig.layout.to_plotly_json().keys())
    if has_x_axis:
        fig.update_xaxes(
            showspikes=True,
            spikemode="across+toaxis",
            spikesnap="cursor",
            spikedash="dash",
            spikecolor="rgba(125, 211, 252, 0.85)",
            spikethickness=1.2,
        )
        if getattr(fig.layout, "hovermode", None) in (None, "closest"):
            fig.update_layout(hovermode="x unified")
    if is_mobile:
        # 手機保留垂直捲動，點按仍可讀取各點數值。
        fig.update_layout(dragmode=False)
        upd = dict(
            margin=dict(l=12, r=12, t=55, b=28),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5, font=dict(size=10))
        )
        if mobile_height:
            upd["height"] = mobile_height
        fig.update_layout(**upd)
        st.plotly_chart(fig, **STRETCH, theme=None, config={"displayModeBar": False,"scrollZoom":False})
    else:
        st.plotly_chart(fig, **STRETCH, theme=None, config={"displaylogo":False,"scrollZoom":False})

# ==========================================
# 2. 固定策略常數與設定檔管理
# ==========================================
start_date = datetime.date(2016, 12, 1)
end_date = TODAY + datetime.timedelta(days=1)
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
NRS_STATUS_FILE = os.path.join("data", "nrs_status.json")
NRS_METRICS_FILE = os.path.join("data", "nrs_daily_metrics.csv")
NRS_EVENTS_FILE = os.path.join("data", "nrs_events.csv")
GITHUB_OWNER = "shhuang1212-cpu"
GITHUB_REPO = "ETF-rotation-lab"
NRS_WORKFLOW_FILE = "nrs_daily.yml"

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
    "target_mr_pct": 500,
    "safe_ltv": 20,
    "include_2x_base": False,
    "include_mortgage_in_etf_lev": False,
    "use_real_holdings": True,
    "pledge_used": 60.0,
    "pledge_rate": 2.65,
    "cash_reserve": 120.0,
    "emergency_bank_note": "第0層生活預備金存放於高利活存主帳戶（完全隔離、絕不質押）",
    "emergency_contact": "配偶／家人緊急聯絡與券商營業員專線（請填寫備忘）",
    "enable_bull_harvest_withdraw": True,
    "harvest_withdraw_ratio": 50,
    "withdraw_target_purpose": "家庭周轉金或長期支出",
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
        {"代號": "0050",   "持有張數": 15.0, "平均成本": 0.0, "質押張數": 15.0, "槓桿倍數": "1x", "配息頻率": "半年配", "配息月份": "1,7", "年化配息率(%)": 1.9, "海外免健保": False},
        {"代號": "00662",  "持有張數": 20.0, "平均成本": 0.0, "質押張數": 20.0, "槓桿倍數": "1x", "配息頻率": "不配息", "配息月份": "",    "年化配息率(%)": 0.0, "海外免健保": True},
        {"代號": "00685L", "持有張數": 10.0, "平均成本": 0.0, "質押張數": 0.0,  "槓桿倍數": "2x", "配息頻率": "不配息", "配息月份": "",    "年化配息率(%)": 0.0, "海外免健保": False},
        {"代號": "00670L", "持有張數": 10.0, "平均成本": 0.0, "質押張數": 0.0,  "槓桿倍數": "2x", "配息頻率": "不配息", "配息月份": "",    "年化配息率(%)": 0.0, "海外免健保": True},
        {"代號": "00865B", "持有張數": 45.0, "平均成本": 0.0, "質押張數": 0.0,  "槓桿倍數": "1x", "配息頻率": "不配息", "配息月份": "",    "年化配息率(%)": 0.0, "海外免健保": True},
    ],
    "investment_accounts": ["元大", "永豐金", "中國信託", "富邦金"],
    "investment_journal": [
        {"日期": "2026-07-10", "帳戶": "永豐金", "買/賣": "買", "股票代號": "00935", "張數": 3.0,  "價格": 40.0, "損益": None, "報酬率": None, "交易類型": "定期定額", "資金來源": "自有現金流", "心情指數": "😄 笑臉", "滿分十分": 6, "進出場理由": "AI 權值拉回分批建立部位，長抱看年線", "事後檢討": ""},
        {"日期": "2026-11-10", "帳戶": "元大",   "買/賣": "買", "股票代號": "0050",  "張數": 10.0, "價格": 70.0, "損益": None, "報酬率": None, "交易類型": "情緒衝動", "資金來源": "股票質押",   "心情指數": "😭 哭臉", "滿分十分": 9, "進出場理由": "原定等回檔再買，見急漲提前進場",       "事後檢討": ""},
    ]
}

SCALAR_INT_FIELDS = {"fire_multiple", "safe_ltv", "target_mr_pct", "harvest_withdraw_ratio"}
SCALAR_BOOL_FIELDS = {"include_2x_base", "use_real_holdings", "include_mortgage_in_etf_lev", "enable_bull_harvest_withdraw"}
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

def read_plan(raw):
    """舊版備份沒有計畫時僅預覽。收支與持股仍以原設定為準。"""
    if not isinstance(raw, dict) or not isinstance(raw.get("drawdown", False), bool):
        raise ValueError("請檢查存股與提領設定格式。")
    result = {"drawdown": raw.get("drawdown", False)}
    for key, label, default, maximum in (
        ("limit", "月存上限", 0, 300), ("tw_share", "台股占比", 50, 100),
        ("expense", "退休生活費", 0, 100), ("pension", "年金", 0, 200),
        ("rent_pct", "租金保留比例", 100, 100), ("div_pct", "配息採計比例", 0, 100),
    ):
        val = raw.get(key, default)
        if isinstance(val, bool) or not isinstance(val, (float, int)) or not 0 <= val <= maximum:
            raise ValueError(f"「{label}」需介於 0 和 {maximum} 之間。")
        result[key] = int(val) if maximum == 100 and key != "expense" else round(float(val), 4)
    return result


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
    clean["target_mr_pct"] = int(min(600, max(167, clean.get("target_mr_pct", 500))))
    clean["safe_ltv"] = int(round(10000.0 / clean["target_mr_pct"]))
    clean["emergency_bank_note"] = str(raw_cfg.get("emergency_bank_note", "") or "").strip()
    clean["emergency_contact"] = str(raw_cfg.get("emergency_contact", "") or "").strip()
    clean["harvest_withdraw_ratio"] = int(min(100, max(0, clean.get("harvest_withdraw_ratio", 50))))
    clean["withdraw_target_purpose"] = str(raw_cfg.get("withdraw_target_purpose", "") or "").strip()

    if "mortgages" in raw_cfg and isinstance(raw_cfg["mortgages"], list):
        clean["mortgages"] = [
            {
                "名稱": str(item.get("名稱") or "房貸"),
                "房屋估值(萬)": float(item.get("房屋估值(萬)", 0.0) or 0.0),
                "原始貸款(萬)": float(item.get("原始貸款(萬)", 0.0) or 0.0),
                "起貸日期": _to_date_str(item.get("起貸日期"), "2023-01-01"),
                "年期(年)": int(round(float(item.get("年期(年)", 30) or 30))),
                "寬限期(年)": int(round(float(item.get("寬限期(年)", 0) or 0))),
                "年利率(%)": float(2.25 if item.get("年利率(%)") is None else item["年利率(%)"]),
            }
            for item in raw_cfg["mortgages"] if isinstance(item, dict)
        ]
    elif "mortgage_bal" in raw_cfg:
        clean["mortgages"] = [{
            "名稱": "主要房貸",
            "房屋估值(萬)": float(raw_cfg.get("house_value", 1800.0)),
            "原始貸款(萬)": float(raw_cfg.get("mortgage_bal", 900.0)),
            "起貸日期": TODAY.strftime("%Y-%m-%d"),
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
                "年利率(%)": float(3.80 if item.get("年利率(%)") is None else item["年利率(%)"]),
            }
            for item in raw_cfg["personal_loans"] if isinstance(item, dict)
        ]
    elif "personal_loan_bal" in raw_cfg and float(raw_cfg.get("personal_loan_bal", 0)) > 0:
        clean["personal_loans"] = [{
            "名稱": "主要信貸",
            "原始貸款(萬)": float(raw_cfg.get("personal_loan_bal", 120.0)),
            "起貸日期": TODAY.strftime("%Y-%m-%d"),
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
                "年利率(%)": float(3.50 if item.get("年利率(%)") is None else item["年利率(%)"]),
            }
            for item in raw_cfg["policy_loans"] if isinstance(item, dict)
        ]
    elif "policy_limit" in raw_cfg:
        clean["policy_loans"] = [{
            "保單名稱": "主要保單",
            "可貸總額度(萬)": float(raw_cfg.get("policy_limit", 150.0)),
            "目前已借(萬)": float(raw_cfg.get("policy_used", 0.0)),
            "起貸日期": TODAY.strftime("%Y-%m-%d"),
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
            raw_avg = item.get("平均成本", 0.0)
            if raw_avg is None or (isinstance(raw_avg, float) and np.isnan(raw_avg)) or raw_avg == "":
                avg_c = 0.0
            else:
                try:
                    avg_c = max(0.0, round(float(str(raw_avg).replace(",", "").strip()), 2))
                except Exception:
                    avg_c = 0.0
            if "質押張數" in item and item.get("質押張數") is not None and not (isinstance(item.get("質押張數"), float) and np.isnan(item.get("質押張數"))):
                pledged_lots = min(lots, max(0.0, float(item.get("質押張數", 0.0) or 0.0)))
            else:
                pledged_lots = lots if bool(item.get("質押擔保品", False)) else 0.0
            h_list.append({
                "代號": sym,
                "持有張數": lots,
                "平均成本": avg_c,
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

    raw_accts = raw_cfg.get("investment_accounts")
    accts_clean = []
    if isinstance(raw_accts, list):
        for a in raw_accts:
            a_s = str(a or "").strip()
            if a_s and a_s not in accts_clean:
                accts_clean.append(a_s)
    if not accts_clean:
        accts_clean = list(DEFAULT_FIN_CONFIG["investment_accounts"])
    default_acct = accts_clean[0]

    if "investment_journal" in raw_cfg and isinstance(raw_cfg["investment_journal"], list):
        j_list = []
        for item in raw_cfg["investment_journal"]:
            if not isinstance(item, dict):
                continue
            sym = str(item.get("股票代號") or "").strip().upper()
            if not sym:
                continue
            acct = str(item.get("帳戶") or default_acct).strip()
            if not acct:
                acct = default_acct
            if acct not in accts_clean:
                accts_clean.append(acct)
            side = str(item.get("買/賣") or "買").strip()
            if side not in ("買", "賣", "觀望"):
                side = "買"
            lots = max(0.0, float(item.get("張數", 0.0) or 0.0))
            px = max(0.0, float(item.get("價格", 0.0) or 0.0))
            mood = str(item.get("心情指數") or "😐 普通").strip()
            try:
                score10 = int(min(10, max(1, round(float(item.get("滿分十分", 5) or 5)))))
            except Exception:
                score10 = 5
            trade_type = str(item.get("交易類型") or "系統訊號").strip()
            if trade_type not in ("系統訊號", "定期定額", "主觀加碼", "情緒衝動"):
                trade_type = "系統訊號"
            fund_src = str(item.get("資金來源") or "自有現金流").strip()
            if fund_src not in ("自有現金流", "輪動換倉", "股票質押", "信貸或保單"):
                fund_src = "自有現金流"
            def _opt_float(v):
                if v is None or v == "":
                    return None
                try:
                    fv = float(str(v).replace(",", "").replace("%", "").strip())
                    return None if np.isnan(fv) else round(fv, 2)
                except Exception:
                    return None

            pnl_val = _opt_float(item.get("損益"))
            roi_val = _opt_float(item.get("報酬率"))

            j_list.append({
                "日期": _to_date_str(item.get("日期"), TODAY.strftime("%Y-%m-%d")),
                "帳戶": acct,
                "買/賣": side,
                "股票代號": sym,
                "張數": lots,
                "價格": px,
                "損益": pnl_val,
                "報酬率": roi_val,
                "交易類型": trade_type,
                "資金來源": fund_src,
                "心情指數": mood,
                "滿分十分": score10,
                "進出場理由": str(item.get("進出場理由") or item.get("預期劇本") or "").strip(),
                "事後檢討": str(item.get("事後檢討") or "").strip(),
            })
        clean["investment_journal"] = j_list
    else:
        clean["investment_journal"] = DEFAULT_FIN_CONFIG["investment_journal"]
    clean["investment_accounts"] = accts_clean

    if "plan" in raw_cfg:
        clean["plan"] = read_plan(raw_cfg["plan"])
    return clean


SINGLE_USER = os.getenv("FINANCE_SINGLE_USER", "").strip() == "1"
TABLES = ("holdings", "mortgages", "personal_loans", "policy_loans", "investment_journal")


def blank_config():
    value = deepcopy(DEFAULT_FIN_CONFIG)
    for k in TABLES:
        value[k] = []
    for k in ("salary_monthly", "rent_monthly", "living_expense", "cash_reserve", "pledge_used"):
        value[k] = 0.0
    value.update(investment_accounts=["主要帳戶"], emergency_bank_note="", emergency_contact="",
                 withdraw_target_purpose="", enable_bull_harvest_withdraw=False)
    return value


def validate_profile(value):
    """驗證新版與舊版備份，避免缺欄時誤植示範借款或持股。"""
    if not isinstance(value, dict) or not ({"salary_monthly", "living_expense", "holdings",
            "mortgage_bal", "investment_journal", "mortgages"} & set(value)):
        raise ValueError("這份檔案沒有財務設定欄位，請使用本站匯出的 JSON。")
    for name in TABLES:
        if name in value and (not isinstance(value[name], list)
                              or any(not isinstance(row, dict) for row in value[name])):
            raise ValueError(f"{name} 應為明細表，請檢查備份格式。")
    raw = {**blank_config(), **value}
    for old, new in [("mortgage_bal", "mortgages"), ("personal_loan_bal", "personal_loans"),
                     ("policy_limit", "policy_loans")]:
        if old in value and new not in value and float(value[old]) > 0:
            raw.pop(new)
    for field in SCALAR_BOOL_FIELDS:
        if not isinstance(raw[field], bool):
            raise ValueError(f"{field} 必須是布林值。")
    limits = {"salary_monthly": (0,200), "rent_monthly": (0,100), "living_expense": (0,100),
              "cash_reserve": (0,1000), "pledge_used": (0,5000), "pledge_rate": (0,10),
              "rate_hike_pct": (0,3), "fx_drop_pct": (0,15), "fire_multiple": (15,35),
              "target_mr_pct": (167,600), "harvest_withdraw_ratio": (0,100)}
    for field, (lo,hi) in limits.items():
        if not lo <= float(raw[field]) <= hi:
            raise ValueError(f"{field} 需在 {lo} 到 {hi} 之間。")
    for row in raw["holdings"]:
        sym = str(row.get("代號") or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,19}", sym):
            raise ValueError("請填寫有效的股票代號，並保留開頭的 0。")
        if not 0 <= float(row.get("質押張數") or 0) <= float(row.get("持有張數") or 0):
            raise ValueError(f"{sym} 的質押張數需介於 0 和持有張數之間。")
    for name in ("mortgages", "personal_loans", "policy_loans"):
        for row in raw.get(name, []):
            if "起貸日期" in row:
                if not isinstance(row["起貸日期"], (str, datetime.date)):
                    raise ValueError("起貸日期需使用 YYYY-MM-DD 格式。")
                dt = pd.to_datetime(row["起貸日期"], errors="coerce")
                if pd.isna(dt) or not 1900 <= dt.year <= 2170:
                    raise ValueError("請檢查起貸日期，格式為 YYYY-MM-DD。")
            for col in ("原始貸款(萬)", "房屋估值(萬)", "可貸總額度(萬)", "目前已借(萬)", "年利率(%)"):
                if not 0 <= float(row.get(col) or 0) <= (100 if col == "年利率(%)" else 1e9):
                    raise ValueError(f"請檢查「{col}」數值。")
            if name == "policy_loans":
                if float(row.get("目前已借(萬)") or 0) > float(row.get("可貸總額度(萬)") or 0):
                    raise ValueError("保單借款金額超過總額度，請確認。")
                continue
            term, grace, cap = (("年期(年)", "寬限期(年)", 80) if name == "mortgages"
                                else ("總期數(月)", "寬限期(月)", 960))
            if not 0 <= int(row.get(grace) or 0) < int(row.get(term, 30)) <= cap:
                raise ValueError("請確認貸款期數。寬限期必須短於總期數。")
    for row in raw["investment_journal"]:
        if not row.get("股票代號") or not isinstance(row.get("日期"), str) or pd.isna(pd.to_datetime(row["日期"], errors="coerce")):
            raise ValueError("請檢查每筆投資日誌的股票代號與日期。")
    clean = sanitize_config(raw)
    json.dumps(clean, allow_nan=False)
    return clean


def export_bytes(cfg):
    payload = dict(cfg, _profile_kind=state.get("profile_kind", "個人資料"))
    return json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")


def save_finance_config(cfg):
    """預設不讀寫跨連線的財務檔。單人模式以原子替換避免檔案只寫一半。"""
    state.cfg = cfg
    state.dirty = True
    state.ai_last_result = state.journal_ai_review = None
    if not SINGLE_USER or state.profile_kind == "範例資料":
        return
    tmp = None
    try:
        target = Path(CONFIG_FILE)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as fp:
            tmp = Path(fp.name)
            fp.write(export_bytes(cfg))
        tmp.replace(target)
        state.dirty = False
    except (ValueError, OSError):
        state.storage_error = "無法寫入本機設定。資料仍在本次連線，請先下載備份。"
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def change_profile(cfg, demo=False):
    state.cfg = deepcopy(cfg)
    state.profile_kind = "範例資料" if demo else "個人資料"
    state.dirty = False
    state.edit_rev = state.get("edit_rev", 0) + 1
    for key in ("ai_last_result", "journal_ai_review", "ocr_extracted_trades", "ocr_extracted_holdings",
                "swap_target_mr_input", "val_target_mr_input", "flow_asset_source_radio",
                "journal_acct_selector", "journal_cache", "holdings_ocr_uploader", "profile_saved"):
        state.pop(key, None)


def is_demo_profile(cfg):
    """舊版範例的提領備忘不同。若已有明確的資料類別，優先沿用。"""
    kind = cfg.get("_profile_kind")
    if kind in ("範例資料", "個人資料"):
        return kind == "範例資料"
    sample = dict(DEFAULT_FIN_CONFIG, withdraw_target_purpose=cfg.get("withdraw_target_purpose", ""))
    return cfg == sample or cfg == sanitize_config(sample)


def ensure_profile_state():
    """每次執行都檢查工作階段，更新程式時保留原有資料與未備份狀態。"""
    if "cfg" not in state:
        change_profile(DEFAULT_FIN_CONFIG, demo=True)
        if SINGLE_USER and Path(CONFIG_FILE).is_file():
            try:
                local = json.loads(Path(CONFIG_FILE).read_text(encoding="utf-8-sig"))
                change_profile(validate_profile(local), demo=is_demo_profile(local))
            except (ValueError, TypeError, OSError, OverflowError):
                state.storage_error = "本機設定讀取失敗，目前顯示範例。請檢查原始 JSON。"
        return

    # 舊連線可能只有 cfg。不要呼叫 change_profile，否則會清除原來的表單及日誌狀態。
    current = state["cfg"]
    if not isinstance(current, dict):
        st.error("這次連線的財務設定格式異常。請另開分頁，從 JSON 備份還原。")
        st.stop()
    if not DEFAULT_FIN_CONFIG.keys() <= current.keys():
        # 舊設定缺漏的清單使用空表，不將範例持股或貸款混入個人資料。
        fields = blank_config()
        if any(k in current for k in ("mortgage_bal", "personal_loan_bal", "policy_limit")):
            try:
                fields.update(validate_profile(current))
            except (ValueError, TypeError, OverflowError):
                st.error("無法轉換舊版貸款資料，已保留原設定。請核對備份中的貸款欄位。")
                st.stop()
        current = state["cfg"] = {**fields, **current}

    if state.get("profile_kind") not in ("範例資料", "個人資料"):
        state["profile_kind"] = "範例資料" if is_demo_profile(current) else "個人資料"
    if not isinstance(state.get("dirty"), bool):
        state["dirty"] = state["profile_kind"] == "個人資料" or not is_demo_profile(current)
    if type(state.get("edit_rev")) is not int or state["edit_rev"] < 1:
        state["edit_rev"] = 1


ensure_profile_state()


def load_nrs_read_only_data():
    """唯讀載入 data/nrs_status.json、data/nrs_daily_metrics.csv 與 data/nrs_events.csv"""
    status_data = None
    status_err = None
    if os.path.exists(NRS_STATUS_FILE):
        try:
            with open(NRS_STATUS_FILE, "r", encoding="utf-8") as f:
                status_data = json.load(f)
        except Exception as e:
            status_err = str(e)

    metrics_df = pd.DataFrame()
    metrics_err = None
    if os.path.exists(NRS_METRICS_FILE):
        try:
            metrics_df = pd.read_csv(NRS_METRICS_FILE)
            missing_cols = {"as_of_date", "ticker", "nrs_pos", "nrs_neg"} - set(metrics_df)
            if missing_cols:
                metrics_df = pd.DataFrame()
                metrics_err = "缺少欄位 " + "、".join(sorted(missing_cols))
            else:
                metrics_df["as_of_date"] = pd.to_datetime(metrics_df["as_of_date"], errors="coerce")
                metrics_df = metrics_df.dropna(subset=["as_of_date","ticker"])
                metrics_df["as_of_date"] = metrics_df["as_of_date"].dt.strftime("%Y-%m-%d")
        except Exception as e:
            metrics_err = str(e)
            metrics_df = pd.DataFrame()

    events_df = pd.DataFrame()
    events_err = None
    if os.path.exists(NRS_EVENTS_FILE):
        try:
            events_df = pd.read_csv(NRS_EVENTS_FILE)
        except Exception as e:
            events_err = str(e)

    return status_data, status_err, metrics_df, metrics_err, events_df, events_err

@st.cache_data(ttl=1800)
def fetch_nrs_target_price_series(ticker_sym: str, start_str: str, end_str: str) -> pd.Series:
    """抓取 NRS 追蹤標的（0050.TW / QQQ / SOXX）每日收盤價，供價量與情緒背離雙層連動圖使用"""
    try:
        dl_end = (pd.to_datetime(end_str) + pd.Timedelta(days=3)).strftime("%Y-%m-%d")
        df_p = yf.download(ticker_sym, start=start_str, end=dl_end, auto_adjust=True, progress=False)
        if df_p.empty:
            return pd.Series(dtype=float)
        if isinstance(df_p.columns, pd.MultiIndex):
            df_p = df_p.droplevel(1, axis=1)
        s = df_p["Close"].dropna()
        if s.index.tz is not None:
            s.index = s.index.tz_localize(None)
        s.index = pd.to_datetime(s.index).normalize()
        return s[~s.index.duplicated(keep="last")].sort_index()
    except Exception:
        return pd.Series(dtype=float)


@st.cache_data(ttl=1800)
def fetch_nrs_target_ohlc(ticker_sym: str, start_str: str, end_str: str) -> pd.DataFrame:
    """抓取 NRS 追蹤標的每日 OHLC（含分割異常同步修復），供 K 線圖與位階濾網使用"""
    try:
        dl_end = (pd.to_datetime(end_str) + pd.Timedelta(days=3)).strftime("%Y-%m-%d")
        df_p = yf.download(ticker_sym, start=start_str, end=dl_end, auto_adjust=True, progress=False)
        if df_p.empty:
            return pd.DataFrame(columns=["Open", "High", "Low", "Close"])
        if isinstance(df_p.columns, pd.MultiIndex):
            df_p = df_p.droplevel(1, axis=1)
        need_cols = ["Open", "High", "Low", "Close"]
        if not all(c in df_p.columns for c in need_cols):
            return pd.DataFrame(columns=need_cols)
        ohlc = df_p[need_cols].dropna().copy()
        if ohlc.empty:
            return ohlc
        if ohlc.index.tz is not None:
            ohlc.index = ohlc.index.tz_localize(None)
        ohlc.index = pd.to_datetime(ohlc.index).normalize()
        ohlc = ohlc[~ohlc.index.duplicated(keep="last")].sort_index()
        # 同步修復四價分割異常（避免除權/分割造成巨幅假長黑 K）
        if len(ohlc) >= 2:
            rets = ohlc["Close"].pct_change()
            for dt in rets[rets < -0.45].index:
                loc = ohlc.index.get_loc(dt)
                if loc > 0 and ohlc["Close"].iloc[loc] > 0:
                    ratio = round(ohlc["Close"].iloc[loc - 1] / ohlc["Close"].iloc[loc])
                    if ratio >= 2:
                        ohlc.iloc[:loc] = ohlc.iloc[:loc] / ratio
        return ohlc
    except Exception:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close"])


def trigger_github_nrs_workflow(gh_token: str, ref: str = "main", run_mode: str = "daily"):
    """透過 GitHub REST API 觸發 NRS Daily AI Agent Pipeline (workflow_dispatch)"""
    token = (gh_token or "").strip()
    if not token:
        return False, "尚未設定 GITHUB_TOKEN（請於左側邊欄「顯示與連線設定」輸入，或設定於 Streamlit Cloud Secrets）。"
    url = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/actions/workflows/{NRS_WORKFLOW_FILE}/dispatches"
    payload = json.dumps({"ref": ref, "inputs": {"run_mode": run_mode}}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status in (200, 201, 204):
                return True, "✅ 已成功送出執行指令！GitHub Actions 約需 60～90 秒抓取新聞並自動存回 data/，請稍候點擊「🔃 重新讀取資料」。"
            return False, f"GitHub API 回應狀態碼：{resp.status}"
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="ignore")[:200]
        except Exception:
            pass
        if e.code in (401, 403):
            return False, f"權限不足 ({e.code})：請確認 GITHUB_TOKEN 有效且已勾選 `workflow`（或 Actions Read & write）權限。{err_body}"
        if e.code == 404:
            return False, f"找不到工作流程 ({e.code})：請確認倉庫 `{GITHUB_OWNER}/{GITHUB_REPO}` 存在 `.github/workflows/{NRS_WORKFLOW_FILE}` 且 Token 有權存取該倉庫。"
        return False, f"HTTP 錯誤 ({e.code})：{err_body}"
    except Exception as e:
        return False, f"連線失敗：{e}"


@st.cache_data(ttl=1800)
def fetch_journal_close_prices(sym_date_pairs):
    """依 (股票代號, YYYY-MM-DD) 批次抓取該日（或最近前一交易日）收盤價"""
    result = {}
    if not sym_date_pairs:
        return result

    by_sym = {}
    for sym, dt_str in sym_date_pairs:
        s_clean = str(sym or "").strip().upper()
        if not s_clean or not dt_str:
            continue
        by_sym.setdefault(s_clean, set()).add(str(dt_str))

    for sym, dt_strs in by_sym.items():
        dts = [pd.to_datetime(d).normalize() for d in dt_strs]
        min_dt = min(dts) - pd.Timedelta(days=10)
        max_dt = max(dts) + pd.Timedelta(days=3)
        candidates = [sym] if ("." in sym or not sym[0].isdigit()) else [f"{sym}.TW", f"{sym}.TWO"]
        close_s = pd.Series(dtype=float)
        for tk in candidates:
            try:
                hist = yf.Ticker(tk).history(
                    start=min_dt.strftime("%Y-%m-%d"),
                    end=max_dt.strftime("%Y-%m-%d"),
                    auto_adjust=False,
                )
                if hist.empty:
                    continue
                c = hist["Close"].dropna()
                if c.empty:
                    continue
                if c.index.tz is not None:
                    c.index = c.index.tz_localize(None)
                c.index = pd.to_datetime(c.index).normalize()
                close_s = c[~c.index.duplicated(keep="last")].sort_index()
                break
            except Exception:
                continue

        if close_s.empty:
            continue

        for dt_str in dt_strs:
            target_dt = pd.to_datetime(dt_str).normalize()
            sub = close_s.loc[close_s.index <= target_dt]
            if not sub.empty:
                result[(sym, dt_str)] = round(float(sub.iloc[-1]), 2)

    return result


def build_journal_portfolio_series(journal_tuple):
    # 交易明細與歸因只在使用者自己的工作階段快取。
    cache = state.setdefault("journal_cache", {})
    token = (journal_tuple, int(time.time() // 1800))
    if token not in cache:
        if len(cache) >= 24:
            cache.clear()
        cache[token] = _build_journal_portfolio_series(journal_tuple)
    return deepcopy(cache[token])


def _build_journal_portfolio_series(journal_tuple):
    """
    依個人投資日誌建立每日總資產淨值（含息再投入/累計配息計入淨值）、MDD% 與買賣柱狀資料。
    回傳: (daily_df, trade_bars_df, stats_dict)
    """
    if not journal_tuple:
        return pd.DataFrame(), pd.DataFrame(), {}

    records = [dict(r) for r in journal_tuple]
    j_df = pd.DataFrame(records)
    j_df["日期"] = pd.to_datetime(j_df["日期"]).dt.normalize()
    j_df = j_df.sort_values(["日期", "買/賣"]).reset_index(drop=True)

    symbols = sorted({str(s).strip().upper() for s in j_df["股票代號"] if str(s).strip()})
    if not symbols:
        return pd.DataFrame(), pd.DataFrame(), {}

    min_dt = j_df["日期"].min() - pd.Timedelta(days=5)
    end_dt = pd.Timestamp(TODAY) + pd.Timedelta(days=1)

    close_map = {}
    div_map = {}
    for sym in symbols:
        candidates = [sym] if ("." in sym or not sym[0].isdigit()) else [f"{sym}.TW", f"{sym}.TWO"]
        for tk in candidates:
            try:
                t_obj = yf.Ticker(tk)
                hist = t_obj.history(start=min_dt.strftime("%Y-%m-%d"), end=end_dt.strftime("%Y-%m-%d"), auto_adjust=False)
                if hist.empty:
                    continue
                c_s = hist["Close"].dropna()
                if c_s.empty:
                    continue
                if c_s.index.tz is not None:
                    c_s.index = c_s.index.tz_localize(None)
                c_s.index = pd.to_datetime(c_s.index).normalize()
                c_s = fix_split_anomaly(c_s)
                close_map[sym] = c_s[~c_s.index.duplicated(keep="last")].sort_index()

                d_s = t_obj.dividends
                if d_s is not None and not d_s.empty:
                    if d_s.index.tz is not None:
                        d_s.index = d_s.index.tz_localize(None)
                    d_s.index = pd.to_datetime(d_s.index).normalize()
                    d_s = d_s[d_s.index >= min_dt]
                    div_map[sym] = d_s.groupby(level=0).sum().sort_index()
                else:
                    div_map[sym] = pd.Series(dtype=float)
                break
            except Exception:
                continue

    if set(symbols) - set(close_map):
        return pd.DataFrame(), pd.DataFrame(), {}

    all_dates = sorted(set().union(*[s.index for s in close_map.values()], set(j_df["日期"])))
    all_dates = [d for d in all_dates if d >= j_df["日期"].min()]
    if not all_dates:
        return pd.DataFrame(), pd.DataFrame(), {}

    px_df = pd.DataFrame(index=all_dates)
    for sym in symbols:
        if sym in close_map:
            px_df[sym] = close_map[sym].reindex(all_dates).ffill().bfill()
        else:
            sub_px = j_df[j_df["股票代號"] == sym].set_index("日期")["價格"]
            px_df[sym] = sub_px[~sub_px.index.duplicated(keep="last")].reindex(all_dates).ffill().bfill()

    # 逐日追蹤：持股張數、累計投入本金、累計已實現損益、累計已領股息（含息總淨值）與時間加權淨值 (TWR)
    lots_held = {sym: 0.0 for sym in symbols}
    avg_cost = {sym: 0.0 for sym in symbols}
    div_by_sym = {sym: 0.0 for sym in symbols}
    cum_net_invested = 0.0      # 淨投入成本（買進增加、賣出本金回收）
    cum_dividends_twd = 0.0     # 累計股息（加入總資產淨值）
    cum_realized_pnl = 0.0      # 已實現資本利得
    prev_nav_twd = 0.0
    twr_index = 1.0             # 時間加權單位淨值（排除新資金進出干擾，用來計算真實 MDD%）

    trades_by_date = {}
    for _, r in j_df.iterrows():
        trades_by_date.setdefault(r["日期"], []).append(r)

    daily_rows = []
    trade_bar_rows = []

    for dt in all_dates:
        day_cash_flow = 0.0

        # 1) 除息日入帳（依除息日前持有張數發放現金股息，直接計入總資產淨值）
        for sym in symbols:
            if sym in div_map and dt in div_map[sym].index and lots_held[sym] > 0:
                div_per_share = float(div_map[sym].loc[dt])
                if div_per_share > 0:
                    div_amt = lots_held[sym] * 1000.0 * div_per_share
                    cum_dividends_twd += div_amt
                    div_by_sym[sym] += div_amt

        # 2) 當日買進／賣出交易處理
        day_trades = trades_by_date.get(dt, [])
        for tr in day_trades:
            sym = tr["股票代號"]
            side = tr["買/賣"]
            lots = float(tr["張數"])
            px = float(tr["價格"])
            amt_twd = lots * 1000.0 * px
            cur_px = float(px_df.loc[dt, sym]) if sym in px_df.columns and pd.notna(px_df.loc[dt, sym]) else px

            if side == "買":
                old_lots = lots_held[sym]
                new_lots = old_lots + lots
                if new_lots > 0:
                    avg_cost[sym] = ((old_lots * avg_cost[sym]) + (lots * px)) / new_lots
                lots_held[sym] = new_lots
                cum_net_invested += amt_twd
                day_cash_flow += amt_twd

                latest_sym_px = float(px_df[sym].iloc[-1]) if sym in px_df.columns else cur_px
                roi_pct = ((latest_sym_px - px) / px * 100.0) if px > 0 else 0.0
                signed_wan = amt_twd / 1e4  # 往上代表買的金額（萬元）
            elif side == "賣":
                sell_lots = min(lots, lots_held[sym]) if lots_held[sym] > 0 else lots
                cost_basis = avg_cost[sym] if avg_cost[sym] > 0 else px

                raw_pnl = tr.get("損益")
                raw_roi = tr.get("報酬率")
                has_manual_pnl = (raw_pnl is not None) and not (isinstance(raw_pnl, float) and np.isnan(raw_pnl))
                has_manual_roi = (raw_roi is not None) and not (isinstance(raw_roi, float) and np.isnan(raw_roi))

                if has_manual_pnl:
                    realized_gain = float(raw_pnl)
                else:
                    realized_gain = (px - cost_basis) * sell_lots * 1000.0

                if has_manual_roi:
                    roi_pct = float(raw_roi)
                elif has_manual_pnl and (amt_twd - realized_gain) > 0:
                    roi_pct = (realized_gain / (amt_twd - realized_gain)) * 100.0
                else:
                    roi_pct = ((px - cost_basis) / cost_basis * 100.0) if cost_basis > 0 else 0.0

                cum_realized_pnl += realized_gain
                cost_removed = cost_basis * sell_lots * 1000.0 if lots_held[sym] > 0 else max(0.0, amt_twd - realized_gain)
                cum_net_invested = max(0.0, cum_net_invested - cost_removed)
                day_cash_flow -= cost_removed
                lots_held[sym] = max(0.0, lots_held[sym] - sell_lots)
                if lots_held[sym] == 0:
                    avg_cost[sym] = 0.0
                signed_wan = -(amt_twd / 1e4)  # 往下代表賣的金額（萬元）
            else:
                # 觀望（忍住未下單）：不影響持倉與淨值，但保留當日價格與後續變化追蹤
                # 報酬率(%) 以「忍住沒買所避開的跌幅」計：若後續下跌，代表忍住是賺到（正值）
                latest_sym_px = float(px_df[sym].iloc[-1]) if sym in px_df.columns else cur_px
                roi_pct = ((px - latest_sym_px) / px * 100.0) if px > 0 else 0.0
                amt_twd = 0.0
                signed_wan = 0.0

            def _post_trade_change(days_ahead):
                if sym not in px_df.columns or px <= 0:
                    return np.nan
                target_dt = dt + pd.Timedelta(days=days_ahead)
                if target_dt > px_df.index[-1]:
                    return np.nan
                fut_s = px_df.loc[px_df.index >= target_dt, sym].dropna()
                if fut_s.empty:
                    return np.nan
                return round(((float(fut_s.iloc[0]) - px) / px) * 100.0, 2)

            chg_30d = _post_trade_change(30)
            chg_90d = _post_trade_change(90)

            trade_bar_rows.append({
                "日期": dt,
                "帳戶": str(tr.get("帳戶") or "預設帳戶"),
                "股票代號": sym,
                "買/賣": side,
                "張數": lots,
                "價格": px,
                "金額(萬)": round(amt_twd / 1e4, 2),
                "有號金額(萬)": round(signed_wan, 2),
                "損益": None if (tr.get("損益") is None or (isinstance(tr.get("損益"), float) and np.isnan(tr.get("損益")))) else round(float(tr.get("損益")), 2),
                "報酬率(%)": round(roi_pct, 2),
                "後30D變化(%)": chg_30d,
                "後90D變化(%)": chg_90d,
                "交易類型": tr.get("交易類型", "系統訊號"),
                "資金來源": tr.get("資金來源", "自有現金流"),
                "心情指數": tr["心情指數"],
                "滿分十分": tr["滿分十分"],
                "進出場理由": tr.get("進出場理由") or tr.get("預期劇本", ""),
                "事後檢討": tr["事後檢討"],
            })

        # 3) 當日收盤計算含息總資產淨值 = 持股即時市值 + 累計股息 + 累計已實現損益
        mkt_val_twd = sum(lots_held[sym] * 1000.0 * float(px_df.loc[dt, sym]) for sym in symbols if sym in px_df.columns)
        total_nav_twd = mkt_val_twd + cum_dividends_twd + cum_realized_pnl

        # 計算時間加權日報酬（排除當日加碼/出金造成的淨值跳躍）
        base_capital = prev_nav_twd + day_cash_flow
        if base_capital > 0:
            daily_ret = (total_nav_twd - base_capital) / base_capital
            twr_index *= max(0.01, 1.0 + daily_ret)
        prev_nav_twd = total_nav_twd

        daily_rows.append({
            "Date": dt,
            "持股市值(萬)": mkt_val_twd / 1e4,
            "累計配息(萬)": cum_dividends_twd / 1e4,
            "含息總淨值(萬)": total_nav_twd / 1e4,
            "淨投入成本(萬)": cum_net_invested / 1e4,
            "TWR_Index": twr_index,
        })

    daily_df = pd.DataFrame(daily_rows).set_index("Date")
    cummax_twr = daily_df["TWR_Index"].cummax()
    daily_df["MDD(%)"] = np.where(cummax_twr > 0, ((daily_df["TWR_Index"] - cummax_twr) / cummax_twr) * 100.0, 0.0)

    # 各標的目前持倉與平均成本明細
    holdings_rows = []
    for sym in symbols:
        if lots_held[sym] > 1e-6 or div_by_sym[sym] > 0:
            last_px = float(px_df[sym].iloc[-1]) if sym in px_df.columns else avg_cost[sym]
            cost_wan = (lots_held[sym] * 1000.0 * avg_cost[sym]) / 1e4
            mv_wan = (lots_held[sym] * 1000.0 * last_px) / 1e4
            div_wan = div_by_sym[sym] / 1e4
            unreal_wan = mv_wan - cost_wan
            tot_roi_sym = ((unreal_wan + div_wan) / cost_wan * 100.0) if cost_wan > 0 else 0.0
            holdings_rows.append({
                "股票代號": sym,
                "持有張數": round(lots_held[sym], 2),
                "平均成本": round(avg_cost[sym], 2),
                "最新市價": round(last_px, 2),
                "投入成本(萬)": round(cost_wan, 2),
                "目前市值(萬)": round(mv_wan, 2),
                "累計配息(萬)": round(div_wan, 2),
                "含息損益(萬)": round(unreal_wan + div_wan, 2),
                "含息報酬率(%)": round(tot_roi_sym, 2),
            })

    bars_df = pd.DataFrame(trade_bar_rows)
    last_row = daily_df.iloc[-1]
    total_cost_wan = float(last_row["淨投入成本(萬)"])
    final_nav_wan = float(last_row["含息總淨值(萬)"])
    total_ret_pct = ((final_nav_wan - total_cost_wan) / total_cost_wan * 100.0) if total_cost_wan > 0 else 0.0
    stats = {
        "final_nav_wan": round(final_nav_wan, 2),
        "mkt_val_wan": round(float(last_row["持股市值(萬)"]), 2),
        "cum_div_wan": round(float(last_row["累計配息(萬)"]), 2),
        "net_cost_wan": round(total_cost_wan, 2),
        "total_ret_pct": round(total_ret_pct, 2),
        "mdd_pct": round(float(daily_df["MDD(%)"].min()), 2),
        "trade_count": len(bars_df),
        "holdings_rows": holdings_rows,
    }
    return daily_df, bars_df, stats


GEMINI_FALLBACK_CHAINS = {
    "gemini-2.5-pro":        ["gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.5-flash-lite"],
    "gemini-2.5-flash":      ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"],
    "gemini-2.5-flash-lite": ["gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"],
}

def call_gemini_with_retry(client, primary_model: str, contents, status_cb=None):
    """
    呼叫 Gemini API（內建 503/429 暫時性壅塞自動重試 ＋ 備援模型降級切換）。
    回傳 (response, used_model_name)。
    """
    chain = GEMINI_FALLBACK_CHAINS.get(
        primary_model,
        [primary_model, "gemini-2.5-flash", "gemini-2.5-flash-lite"],
    )
    last_err = None
    for idx_m, m_name in enumerate(chain):
        attempts = 3 if idx_m == 0 else 2
        for attempt in range(1, attempts + 1):
            try:
                resp = client.models.generate_content(model=m_name, contents=contents)
                return resp, m_name
            except Exception as e:
                last_err = e
                err_low = str(e).lower()
                is_transient = any(
                    k in err_low
                    for k in ("503", "unavailable", "high demand", "overloaded", "429", "resource_exhausted", "temporarily", "timeout", "deadline")
                )
                is_not_found = ("404" in err_low) or ("not_found" in err_low) or ("not found" in err_low)
                if is_not_found:
                    break
                if not is_transient:
                    raise
                if attempt < attempts:
                    wait_sec = 2 * attempt
                    if status_cb:
                        status_cb(f"⏳ `{m_name}` 暫時壅塞 (503/429)，{wait_sec} 秒後自動重試（第 {attempt}/{attempts - 1} 次）...")
                    time.sleep(wait_sec)
                elif idx_m < len(chain) - 1:
                    next_m = chain[idx_m + 1]
                    if status_cb:
                        status_cb(f"🔄 `{m_name}` 持續高負載，自動切換備援模型 `{next_m}` 繼續分析...")
                    time.sleep(1.0)
    raise last_err


def extract_trades_from_screenshots(api_key: str, model_name: str, uploaded_files, default_account: str, known_accounts: list):
    """使用 Gemini Multimodal 辨識券商成交回報／對帳單截圖，自動抓取 日期、動作、股票代號、張數、價格、帳戶"""
    if not HAS_GENAI or genai_types is None:
        return [], "尚未安裝 `google-genai` 套件！"
    if not api_key:
        return [], "尚未設定 Gemini API Key（請於左側邊欄「顯示與連線設定」輸入或設定 Secrets）。"
    if not uploaded_files:
        return [], "請先上傳至少一張交易截圖。"

    client = genai.Client(api_key=api_key)
    today_yr = TODAY.year
    today_str = TODAY.strftime("%Y-%m-%d")
    accts_hint = "、".join(known_accounts) if known_accounts else default_account

    prompt = f"""你是精準的台灣與美股券商對帳單／成交回報 OCR 辨識專家。
請仔細閱讀這張交易截圖，抓出畫面中「所有已成交或委託的買賣交易紀錄」，並嚴格回傳合法 JSON Array（不要包含任何說明文字）。

【欄位轉換規則】
1. `日期`: 統一轉為 `YYYY-MM-DD`（西元年）。若截圖為民國年（例如 115/12/11 或 115.12.11），請加 1911 轉為西元年（2026-12-11）；若只有月/日（例如 12/11），年份預設為 {today_yr}；若截圖完全沒顯示日期，填入 "{today_str}"。
2. `動作`: 統一為 `"買"` 或 `"賣"`（買進／現股買進／定期定額／零股買進／融資買進 → `"買"`；賣出／現股賣出／零股賣出 → `"賣"`）。
3. `股票代號`: 純代號字串（如 `"0050"`、`"00935"`、`"2330"`、`"QQQ"`），去掉 `.TW` 與中文名稱；若圖中只有中文名稱（如「元大台灣50」），請自動對應正確代號（`"0050"`）。
4. `張數`: 統一換算成「張」（1 張 = 1,000 股，浮點數）。例如顯示 `1,000股` 填 `1.0`、`500股` 填 `0.5`、`200股` 填 `0.2`、`5張` 填 `5.0`。
5. `價格`: 成交價或均價（浮點數）；若畫面未顯示價格請填 `0.0`。
6. `帳戶`: 若截圖中可明確辨識券商（例如 {accts_hint}），填入對應名稱；若無法辨識，填入 `"{default_account}"`。
7. `損益`: **僅當動作為 `"賣"` 時填寫**，辨識截圖中該筆已實現損益金額（單位：元，含正負號，去掉逗號，例如 `-12500` 或 `18400`）；若動作為 `"買"` 或截圖無顯示損益則填 `null`。
8. `報酬率`: **僅當動作為 `"賣"` 時填寫**，辨識截圖中該筆已實現報酬率百分比數字（去掉 `%`，保留正負號，例如 `-12.5` 或 `15.8`）；若動作為 `"買"` 或截圖無顯示報酬率則填 `null`。

【回傳格式範例】
[
  {{"日期": "2026-12-11", "帳戶": "{default_account}", "買/賣": "買", "股票代號": "0050", "張數": 1.0, "價格": 86.15, "損益": null, "報酬率": null}},
  {{"日期": "2026-10-19", "帳戶": "{default_account}", "買/賣": "賣", "股票代號": "00662", "張數": 2.0, "價格": 123.4, "損益": 18500, "報酬率": 8.12}}
]
若截圖中沒有任何股票交易紀錄，請回傳空陣列 `[]`。"""

    all_extracted = []
    errors = []
    for uf in uploaded_files:
        try:
            img_bytes = uf.getvalue()
            mime_type = uf.type or "image/png"
            part = genai_types.Part.from_bytes(data=img_bytes, mime_type=mime_type)
            resp, _ = call_gemini_with_retry(client, model_name, [prompt, part])
            raw_txt = (resp.text or "").strip()
            cleaned = raw_txt
            if "```" in cleaned:
                for seg in cleaned.split("```"):
                    s = seg.strip()
                    if s.startswith("json"):
                        s = s[4:].strip()
                    if s.startswith("[") and s.endswith("]"):
                        cleaned = s
                        break
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                parsed = [parsed]
            if isinstance(parsed, list):
                for row in parsed:
                    if not isinstance(row, dict):
                        continue
                    sym = str(row.get("股票代號") or "").strip().upper().replace(".TW", "").replace(".TWO", "")
                    if not sym:
                        continue
                    side = str(row.get("買/賣") or row.get("動作") or "買").strip()
                    if "賣" in side:
                        side = "賣"
                    elif "觀" in side:
                        side = "觀望"
                    else:
                        side = "買"
                    acct = str(row.get("帳戶") or default_account).strip() or default_account
                    def _parse_opt_num(val):
                        if val is None or val == "":
                            return None
                        try:
                            fv = float(str(val).replace(",", "").replace("%", "").strip())
                            return None if np.isnan(fv) else round(fv, 2)
                        except Exception:
                            return None

                    pnl_ocr = _parse_opt_num(row.get("損益")) if side == "賣" else None
                    roi_ocr = _parse_opt_num(row.get("報酬率")) if side == "賣" else None

                    all_extracted.append({
                        "日期": _to_date_str(row.get("日期"), today_str),
                        "帳戶": acct,
                        "買/賣": side,
                        "股票代號": sym,
                        "張數": max(0.0, float(row.get("張數", 0.0) or 0.0)),
                        "價格": max(0.0, float(row.get("價格", 0.0) or 0.0)),
                        "損益": pnl_ocr,
                        "報酬率": roi_ocr,
                        "來源截圖": uf.name,
                    })
        except Exception as e:
            errors.append(f"{uf.name}: {e}")

    err_msg = "；".join(errors) if errors else None
    return all_extracted, err_msg

def extract_holdings_from_screenshots(api_key: str, model_name: str, uploaded_files):
    """使用 Gemini Multimodal 辨識券商庫存／持股明細截圖，自動抓取 股票代號、持有張數、平均成本、質押張數"""
    if not HAS_GENAI or genai_types is None:
        return [], "尚未安裝 `google-genai` 套件！"
    if not api_key:
        return [], "尚未設定 Gemini API Key（請於左側邊欄「顯示與連線設定」輸入或設定 Secrets）。"
    if not uploaded_files:
        return [], "請先上傳至少一張庫存／持股截圖。"

    client = genai.Client(api_key=api_key)
    prompt = """你是精準的台灣與美股券商「庫存／持股明細／集保資產」OCR 辨識專家。
請仔細閱讀這張持股截圖，抓出畫面中「所有股票或 ETF 庫存部位」，並嚴格回傳合法 JSON Array（不要包含任何說明文字）。

【欄位轉換規則】
1. `代號`: 純股票／ETF 代號字串（如 `"0050"`、`"00662"`、`"00685L"`、`"00865B"`、`"2330"`、`"QQQ"`），去掉 `.TW`/`.TWO` 與中文名稱；若圖中只有中文名稱（如「元大台灣50」、「富邦NASDAQ」、「國泰費城半導體」），請自動對應正確代號（`"0050"`、`"00662"`、`"00830"`）。
2. `持有張數`: 統一換算成「張」（1 張 = 1,000 股，浮點數）。例如顯示 `10,000股` 填 `10.0`、`1,500股` 填 `1.5`、`320股` 填 `0.32`、`5張` 填 `5.0`。若為美股直接以股數表示且非台股，請保留實際股數並註明；台股務必換算成張。
3. `平均成本`: 該檔持股的「成本均價／成交均價／均價／平均成本」（浮點數，去掉逗號與貨幣符號）；若截圖只顯示總成本且有張數，請以 `總成本 / (張數 * 1000)` 推算；若完全沒顯示成本則填 `0.0`。
4. `質押張數`: 若截圖明確標示該檔為「設質／質押／借貸擔保品」並有張數或股數，請換算成「張」填入；若截圖為一般庫存未標示質押，請填 `0.0`。

【注意事項】
- 忽略畫面中的「合計／總市值／總損益／現金餘額」等彙總列，只輸出個別股票／ETF 持股列。
- 若截圖中沒有任何股票／ETF 持股明細，請回傳空陣列 `[]`。

【回傳格式範例】
[
  {"代號": "0050", "持有張數": 10.0, "平均成本": 62.5, "質押張數": 0.0},
  {"代號": "00662", "持有張數": 15.5, "平均成本": 88.2, "質押張數": 15.0}
]"""

    all_extracted = []
    errors = []
    for uf in uploaded_files:
        try:
            img_bytes = uf.getvalue()
            mime_type = uf.type or "image/png"
            part = genai_types.Part.from_bytes(data=img_bytes, mime_type=mime_type)
            resp, _ = call_gemini_with_retry(client, model_name, [prompt, part])
            raw_txt = (resp.text or "").strip()
            cleaned = raw_txt
            if "```" in cleaned:
                for seg in cleaned.split("```"):
                    s = seg.strip()
                    if s.startswith("json"):
                        s = s[4:].strip()
                    if s.startswith("[") and s.endswith("]"):
                        cleaned = s
                        break
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                parsed = [parsed]
            if isinstance(parsed, list):
                for row in parsed:
                    if not isinstance(row, dict):
                        continue
                    sym = str(row.get("代號") or row.get("股票代號") or "").strip().upper().replace(".TW", "").replace(".TWO", "")
                    if not sym:
                        continue
                    def _to_pos_float(v):
                        if v is None or v == "":
                            return 0.0
                        try:
                            fv = float(str(v).replace(",", "").replace("$", "").replace("NT", "").strip())
                            return 0.0 if (np.isnan(fv) or fv < 0) else fv
                        except Exception:
                            return 0.0
                    lots = round(_to_pos_float(row.get("持有張數") if "持有張數" in row else row.get("張數")), 3)
                    avg_cost = round(_to_pos_float(row.get("平均成本")), 2)
                    pledged = round(min(lots, _to_pos_float(row.get("質押張數"))), 3)
                    if lots <= 0:
                        continue
                    all_extracted.append({
                        "代號": sym,
                        "持有張數": lots,
                        "平均成本": avg_cost,
                        "質押張數": pledged,
                        "來源截圖": uf.name,
                    })
        except Exception as e:
            errors.append(f"{uf.name}: {e}")

    err_msg = "；".join(errors) if errors else None
    return all_extracted, err_msg

def enrich_journal_with_market_snapshot(bars_df, market_weekly_df):
    """依每筆交易日期自動對齊當時台美股 S 值與 VIX 恐慌積分（免手填）"""
    if bars_df.empty or market_weekly_df is None or market_weekly_df.empty:
        return bars_df
    out = bars_df.copy()
    mkt_idx = market_weekly_df.index.sort_values()
    tw_s_list, us_s_list, tw_vix_list, us_vix_list = [], [], [], []
    for dt in pd.to_datetime(out["日期"]):
        pos = int(mkt_idx.searchsorted(dt, side="right")) - 1
        if pos < 0:
            for values in (tw_s_list,us_s_list,tw_vix_list,us_vix_list):
                values.append(None)
            continue
        m_row = market_weekly_df.iloc[pos]
        tw_s_list.append(None if pd.isna(m_row.get("tw_S")) else round(float(m_row["tw_S"]), 2))
        us_s_list.append(None if pd.isna(m_row.get("us_S")) else round(float(m_row["us_S"]), 2))
        tw_vix_list.append(None if pd.isna(m_row.get("tw_vix_S")) else round(float(m_row["tw_vix_S"]), 2))
        us_vix_list.append(None if pd.isna(m_row.get("us_vix_S")) else round(float(m_row["us_vix_S"]), 2))
    out["台股S值"] = tw_s_list
    out["美股S值"] = us_s_list
    out["台股VIX積分"] = tw_vix_list
    out["美股VXN積分"] = us_vix_list
    return out

def build_journal_attribution_table(bars_df, group_col):
    """計算指定維度（交易類型 / 心情指數 / 資金來源）之勝率與平均報酬率歸因"""
    if bars_df.empty or group_col not in bars_df.columns:
        return pd.DataFrame()
    rows = []
    for key, grp in bars_df.groupby(group_col, dropna=False):
        cnt = len(grp)
        buy_cnt = int((grp["買/賣"] == "買").sum())
        sell_cnt = int((grp["買/賣"] == "賣").sum())
        hold_cnt = int((grp["買/賣"] == "觀望").sum())
        win_rate = float((grp["報酬率(%)"] > 0).mean() * 100.0) if cnt > 0 else 0.0
        avg_roi = float(grp["報酬率(%)"].mean()) if cnt > 0 else 0.0
        tot_amt = float(grp["金額(萬)"].sum())
        avg_score = float(grp["滿分十分"].mean()) if "滿分十分" in grp.columns and cnt > 0 else 0.0
        rows.append({
            group_col: str(key),
            "總筆數": cnt,
            "買/賣/觀望": f"{buy_cnt} / {sell_cnt} / {hold_cnt}",
            "總金額(萬)": round(tot_amt, 1),
            "勝率(%)": round(win_rate, 1),
            "平均報酬/避險(%)": round(avg_roi, 2),
            "決策清晰度(10分)": round(avg_score, 1),
        })
    return pd.DataFrame(rows).sort_values("平均報酬/避險(%)", ascending=False)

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
    today = pd.Timestamp(TODAY)
    try:
        st_dt = pd.to_datetime(start_date_str)
    except Exception:
        st_dt = today

    grace_m = min(max(0, int(grace_months)), max(0, total_months - 1))
    grace_end_dt = st_dt + pd.DateOffset(months=grace_m)
    maturity_dt = st_dt + pd.DateOffset(months=int(total_months))

    if principal_wan <= 0 or total_months <= 0:
        return {"rem_bal": 0.0, "cur_pmt": 0.0, "post_grace_pmt": 0.0, "stressed_pmt": 0.0, "rem_months": 0, "in_grace": False, "grace_end_ym": "無", "maturity_ym": maturity_dt.strftime("%Y-%m")}

    elapsed = (today.year - st_dt.year) * 12 + (today.month - st_dt.month)
    if elapsed < 0:
        return {"rem_bal": 0.0, "cur_pmt": 0.0, "post_grace_pmt": calc_pmt_wan(principal_wan, annual_rate_pct, total_months-grace_m),
                "stressed_pmt": 0.0, "rem_months": total_months, "in_grace": False,
                "grace_end_ym": grace_end_dt.strftime("%Y-%m") if grace_m else "無寬限期",
                "maturity_ym": maturity_dt.strftime("%Y-%m")}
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
    base_month = pd.Timestamp(TODAY).replace(day=1)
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


def holding_quote(sym):
    """一次取得持股行情與股息紀錄。無報價時保留缺值，禁止用 0 推算維持率。"""
    empty = dict(price=None, date=None, yield_pct=0.0, freq="不配息", months_str="", div_ok=False)
    if not sym:
        return empty
    candidates = [sym] if ("." in sym or not sym[0].isdigit()) else [f"{sym}.TW", f"{sym}.TWO"]
    for tk in candidates:
        try:
            hist = yf.Ticker(tk).history(period="2y", auto_adjust=False, actions=True, timeout=7)
            prices = hist["Close"].dropna()
            if prices.empty or not np.isfinite(prices.iloc[-1]) or prices.iloc[-1] <= 0:
                continue
            px = float(prices.iloc[-1])
            result = dict(empty, price=px, date=pd.Timestamp(prices.index[-1]).date())
            if "Dividends" not in hist:
                return result
            divs = hist["Dividends"].dropna()
            recent = divs[(divs > 0) & (divs.index.tz_localize(None) >= pd.Timestamp(TODAY) - pd.Timedelta(days=370))]
            months = sorted(set(recent.index.month))
            n = len(months)
            if n:
                result["yield_pct"] = round(float(recent.sum()) / px * 100, 2)
                result["freq"] = "月配" if n >= 10 else ("季配" if n >= 3 else ("半年配" if n == 2 else "年配"))
                result["months_str"] = ",".join(map(str, range(1,13) if n >= 10 else months))
            result["div_ok"] = True
            return result
        except Exception:
            continue
    return empty


@st.cache_data(ttl=1800, show_spinner=False, max_entries=100)
def fetch_holding_market_info(symbols_tuple):
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(zip(symbols_tuple, pool.map(holding_quote, symbols_tuple)))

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
    "tw_tech": "00935.TW",
    "us_1x":   "00662.TW",
    "us_2x":   "00670L.TW",
    "us_semi": "00830.TW",
    "bond":    "00865B.TW",
    "vt":      "VT",
    "usdt":    "USDTWD=X",
    "qqq":     "QQQ",
    "soxx":    "SOXX",
    "p_tw_2x": "00631L.TW",
    "p_us_2x": "QLD",
    "p_bond":  "SHV"
}

# ==========================================
# 3. 導覽系統
# ==========================================
PAGES = ["🏠 今日決策總覽", "🏦 個人金流與負債", "📓 個人投資日誌", "🤖 AI 財務顧問中樞", "📊 策略與回測", "📰 NRS 情緒觀測", "🌡️ 市場氛圍與訊號"]

EDIT, BACKUP = "建立與編輯資料", "備份與還原"
HOME, FLOW, JOURNAL, ADVISOR, TEST, NEWS, MARKET = PAGES
PAGE_NAMES = dict(zip(PAGES, ["今日決策總覽","個人金流與負債","投資日誌","AI 財務顧問",
                              "策略與回測","NRS 情緒觀測","市場氛圍與訊號"]))
PLAN, RETIRE = "每月存股與輪動", "退休現金流"
PAGE_NAMES = {HOME: PAGE_NAMES[HOME], PLAN: PLAN, RETIRE: RETIRE, **PAGE_NAMES}
PAGE_NAMES.update({EDIT: "編輯財務資料", BACKUP: BACKUP})
NAV_GROUPS = [
    ("我的財務", [(HOME,"space_dashboard"), (PLAN,"event_repeat"), (RETIRE,"savings"), (FLOW,"account_balance_wallet"), (JOURNAL,"edit_note")]),
    ("投資研究", [(MARKET,"candlestick_chart"), (NEWS,"newspaper"), (TEST,"query_stats"), (ADVISOR,"auto_awesome")]),
    ("資料管理", [(EDIT,"tune"), (BACKUP,"folder_open")]),
]


def go_to(page):
    state.nav_page_state = page
    state.mobile_picker = page


def pick_mobile():
    state.nav_page_state = state.mobile_picker


def download_profile(key, label="下載 JSON 備份"):
    st.download_button(label, data=export_bytes(state.cfg), file_name="finance_config.json",
                       mime="application/json", **STRETCH, key=key, on_click="ignore", icon=":material/download:")


def start_personal():
    if state.profile_kind == "範例資料" and not state.dirty:
        change_profile(blank_config())
    go_to(EDIT)


def profile_link(key):
    fresh = is_demo and not state.dirty
    st.button("建立我的資料" if fresh else "編輯財務資料", icon=":material/add:" if fresh else ":material/edit:",
              key=key, on_click=start_personal, **STRETCH, type="primary",
              help="從空白表單開始，範例持股與借款不會帶入。" if fresh else "修改收支、持股、貸款與目標。")


def header(title, description, badge="", tone=""):
    mark = f'<span class="ff-pill {tone}">{escape(badge)}</span>' if badge else ""
    html(f'<div class="ff-title" role="heading" aria-level="1">{escape(title)}{mark}</div>'
         f'<div class="ff-meta">{escape(description)}</div>')


def secret(key):
    try:
        return st.secrets.get(key, "")
    except (FileNotFoundError, KeyError, RuntimeError):
        return ""


nav_page = state.setdefault("nav_page_state", HOME)
# 切換頁面時回到標題，輸入與試算時保留捲動位置。僅使用固定腳本，不插入使用者資料。
if state.get("_previous_view", nav_page) != nav_page and "unsafe_allow_javascript" in signature(st.html).parameters:
    st.html("""<script>/* view-%d */requestAnimationFrame(() => {
        document.querySelector('[data-testid="stMain"]')?.scrollTo({top:0,behavior:'instant'});
    });</script>""" % list(PAGE_NAMES).index(nav_page), unsafe_allow_javascript=True)
state["_previous_view"] = nav_page
cfg = state.cfg
plan = read_plan(cfg.get("plan", {}))
is_demo = state.profile_kind == "範例資料"
source_tag = ("範例資料" if is_demo else "個人資料") + (" · 回測資產" if not cfg["use_real_holdings"] else "")
tag_tone = "warn" if is_demo or not cfg["use_real_holdings"] else ""
with st.sidebar:
    html(f'<div class="brand"><div class="ff-logo">{icon("logo")}</div>'
         '<div>財富自由決策中樞<small>ETF ROTATION LAB</small></div></div>')
    with st.container(key="side_menu"):
        for group, group_items in NAV_GROUPS:
            html(f'<div class="side-label">{group}</div>')
            for page, glyph in group_items:
                st.button(PAGE_NAMES[page], icon=f":material/{glyph}:", key="nav_" + glyph,
                          type="primary" if nav_page == page else "secondary",
                          **STRETCH, on_click=go_to, args=(page,))
    if is_demo:
        storage_tip = "正在使用範例資料。可建立空白表單，或還原之前的備份。"
    elif SINGLE_USER and not state.dirty:
        storage_tip = "單人模式 · 套用後寫入本機設定檔。"
    else:
        storage_tip = "資料只保留在本次連線。重整或離開前，請下載備份。"
    html(f'<div class="ff-note">{storage_tip}</div>')
    download_profile("side_json")
    with st.expander("顯示與連線設定"):
        is_mobile = st.toggle("精簡圖表與表單", value=mobile_device, key="ui_mobile_toggle",
                             help="手機會自動啟用，也可以手動切換。")
        user_api_key = st.text_input("Gemini API Key", type="password", placeholder="選填")
        ai_model_name = st.selectbox("AI 模型", ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.5-flash-lite"])
        user_gh_token = st.text_input("GitHub Token", type="password", placeholder="僅供手動更新 NRS")
        active_api_key = user_api_key.strip() or secret("GEMINI_API_KEY")
        active_gh_token = user_gh_token.strip() or secret("GITHUB_TOKEN")
        st.caption(("Gemini 可用" if HAS_GENAI and active_api_key else "Gemini 未連線") +
                   (" · 可觸發 NRS 排程" if active_gh_token else " · NRS 唯讀"))
        st.caption("金鑰不會存進備份。更新行情不會啟動 GitHub 排程。")

if state.pop("reset_picker", False):
    state.mobile_picker = nav_page
with st.container(key="mobile_nav"):
    state.setdefault("mobile_picker", nav_page)
    st.selectbox("切換工作區", list(PAGE_NAMES), format_func=PAGE_NAMES.get, key="mobile_picker",
                 label_visibility="collapsed", on_change=pick_mobile)

if state.get("storage_error"):
    st.warning(state.pop("storage_error"))
if state.get("saved_note"):
    st.success(state.pop("saved_note"))


def backup_page():
    header(BACKUP, "下載資料，或從電腦和手機帶回之前的紀錄。", source_tag, tag_tone)
    with st.container(border=True):
        st.subheader("目前的資料")
        st.write(f"持股 {len(cfg['holdings'])} 筆　·　貸款 {sum(len(cfg[k]) for k in TABLES[1:4])} 筆　·　投資日誌 {len(cfg['investment_journal'])} 筆")
        st.caption("備份含財務明細、交易日誌及聯絡備忘，請妥善保存。檔案不含金鑰、截圖和 AI 報告。")
        download_profile("export_json")
    with st.container(border=True):
        st.subheader("還原備份")
        incoming = st.file_uploader("選取先前匯出的 JSON 檔", type=["json"], key="incoming_file")
        if incoming:
            try:
                raw = json.loads(incoming.getvalue().decode("utf-8-sig"))
                imported = validate_profile(raw)
            except (ValueError, TypeError, OverflowError, RecursionError) as exc:
                st.error(f"無法還原，原資料保留。請確認檔案與數值格式。{str(exc)[:140]}")
            else:
                demo_import = is_demo_profile(raw)
                st.write(f"預覽 · {'範例資料' if demo_import else '個人資料'}　/　持股 {len(imported['holdings'])} 筆　/　日誌 {len(imported['investment_journal'])} 筆")
                st.caption("確認後會取代現有資料，未匯出的修改將遺失。")
                if st.button("確認還原並返回總覽", type="primary", key="confirm_import"):
                    change_profile(imported, demo_import)
                    if SINGLE_USER and not demo_import:
                        save_finance_config(state.cfg)
                    state.saved_note = "已還原備份。更新行情會保留這份設定。"
                    state.nav_page_state = HOME
                    state.reset_picker = True
                    st.rerun()
    if not is_demo or state.dirty:
        with st.expander("切換資料"):
            st.caption("這會清除本次連線的修改，請先下載備份。")
            col1, col2 = st.columns(2)
            for col, demo, text in [(col1,True,"載入範例"),(col2,False,"從空白開始")]:
                if col.button(text, **STRETCH):
                    change_profile(DEFAULT_FIN_CONFIG if demo else blank_config(), demo)
                    state.nav_page_state = HOME if demo else EDIT
                    state.reset_picker = True
                    st.rerun()


if nav_page == BACKUP:
    backup_page()
    st.stop()

# 資料輸入與行情解耦。使用不同的表格版本，避免重新套用舊的列編輯紀錄。
def profile_editor():
    rev = state.edit_rev
    header("編輯財務資料", "收支與貸款以新台幣萬元計，持股填張數，成本填每股價格。", source_tag, tag_tone)
    if is_demo:
        if state.dirty:
            st.warning("你正在修改範例。若要另建個人資料，請先下載備份，再到「備份與還原」從空白開始。")
        else:
            st.info("目前為範例。建立個人資料時會清空範例收支、借款、持股與日誌。")
            profile_link("blank_editor")
    if state.pop("profile_saved", False):
        st.success("已套用設定。離開網站前請下載備份。")
        a,b = st.columns(2)
        with a:
            download_profile("saved_export")
        b.button("返回決策總覽", on_click=go_to, args=(HOME,), key=f"editor_home_{rev}", **STRETCH)
    html('<div class="ff-steps"><span><b>01</b>每月收支</span><i></i><span><b>02</b>現有持股</span>'
         '<i></i><span><b>03</b>貸款與質押</span><i></i><span><b>04</b>套用與備份</span></div>')
    with st.expander("從券商截圖匯入持股（選用）", expanded=bool(state.get("ocr_extracted_holdings"))):
        st.caption("請先匯入截圖，再填下方表單。按辨識後會把圖片送至 Gemini，請先遮住姓名、帳號及其他個資。")
        h_ocr_files = st.file_uploader(
            "拖曳或選擇券商庫存／集保持股截圖（支援多張 PNG / JPG / WEBP，零股自動換算為張數）",
            type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            key="holdings_ocr_uploader",
        )
        if h_ocr_files:
            if st.button("🤖 AI 自動辨識持股截圖並預覽", type="primary", **STRETCH, key="btn_run_holdings_ocr"):
                with st.spinner(f"正在使用 {ai_model_name} 辨識 {len(h_ocr_files)} 張持股截圖..."):
                    ext_h_rows, ext_h_err = extract_holdings_from_screenshots(active_api_key, ai_model_name, h_ocr_files)
                if ext_h_err:
                    st.error(f"辨識過程中發生錯誤：{ext_h_err}")
                if ext_h_rows:
                    st.session_state["ocr_extracted_holdings"] = ext_h_rows
                    st.toast(f"✅ 成功辨識 {len(ext_h_rows)} 筆持股，請確認下方預覽後一鍵填入！", icon="📸")
                elif not ext_h_err:
                    st.warning("截圖中未辨識到股票／ETF 持股明細，請確認圖片清晰且包含庫存數量。")

        if st.session_state.get("ocr_extracted_holdings"):
            st.markdown("**🔎 AI 持股辨識預覽（可直接微調或刪列，確認後選擇匯入方式）：**")
            h_ocr_prev_df = pd.DataFrame(st.session_state["ocr_extracted_holdings"])
            edited_h_ocr_df = st.data_editor(
                h_ocr_prev_df,
                num_rows="dynamic",
                **STRETCH,
                column_config={
                    "代號": st.column_config.TextColumn("股票/ETF代號", required=True),
                    "持有張數": st.column_config.NumberColumn("持有張數", min_value=0.0, max_value=10000.0, step=0.001, format="%.3f"),
                    "平均成本": st.column_config.NumberColumn("平均成本", min_value=0.0, max_value=100000.0, step=0.05, format="%.2f"),
                    "質押張數": st.column_config.NumberColumn("質押張數", min_value=0.0, max_value=10000.0, step=0.001, format="%.3f"),
                    "來源截圖": st.column_config.TextColumn("來源截圖", disabled=True),
                },
                key=f"editor_holdings_ocr_preview_{rev}",
            )
            h_import_mode = st.radio(
                "匯入方式：",
                ["➕ 合併加總至現有持股（同代號自動累加張數並加權重算均價）", "🔄 覆蓋取代整份持股明細表"],
                horizontal=not is_mobile,
                key="holdings_ocr_import_mode",
            )
            hb1, hb2 = st.columns([2.2, 0.8]) if not is_mobile else (st.container(), st.container())
            with hb1:
                if st.button("✅ 確認填入持股明細表（並自動帶入配息與槓桿）", type="primary", **STRETCH, key="btn_confirm_holdings_ocr"):
                    ocr_recs = edited_h_ocr_df.dropna(how="all").replace({np.nan: None}).to_dict("records")
                    is_replace = h_import_mode.startswith("🔄")

                    merged_map = {}
                    if not is_replace:
                        for ex in cfg.get("holdings", []):
                            s_k = str(ex.get("代號") or "").strip().upper()
                            if s_k:
                                merged_map[s_k] = dict(ex)

                    new_syms_to_fetch = set()
                    for r in ocr_recs:
                        s_k = str(r.get("代號") or "").strip().upper()
                        if not s_k:
                            continue
                        add_lots = max(0.0, float(r.get("持有張數") or 0.0))
                        add_avg = max(0.0, float(r.get("平均成本") or 0.0))
                        add_plg = min(add_lots, max(0.0, float(r.get("質押張數") or 0.0)))
                        if add_lots <= 0:
                            continue

                        if s_k in merged_map:
                            ex_item = merged_map[s_k]
                            old_lots = max(0.0, float(ex_item.get("持有張數") or 0.0))
                            old_avg = max(0.0, float(ex_item.get("平均成本") or 0.0))
                            old_plg = max(0.0, float(ex_item.get("質押張數") or 0.0))
                            tot_lots = old_lots + add_lots
                            if old_avg > 0 and add_avg > 0 and tot_lots > 0:
                                w_avg = (old_lots * old_avg + add_lots * add_avg) / tot_lots
                            elif add_avg > 0:
                                w_avg = add_avg
                            else:
                                w_avg = old_avg
                            ex_item["持有張數"] = round(tot_lots, 3)
                            ex_item["平均成本"] = round(w_avg, 2)
                            ex_item["質押張數"] = round(min(tot_lots, old_plg + add_plg), 3)
                        else:
                            new_syms_to_fetch.add(s_k)
                            def_lev = KNOWN_ETF_ATTRS[s_k]["lev"] if s_k in KNOWN_ETF_ATTRS else ("2x" if s_k.endswith("L") else "1x")
                            def_for = KNOWN_ETF_ATTRS[s_k]["foreign"] if s_k in KNOWN_ETF_ATTRS else s_k.endswith("B")
                            merged_map[s_k] = {
                                "代號": s_k,
                                "持有張數": round(add_lots, 3),
                                "平均成本": round(add_avg, 2),
                                "質押張數": round(add_plg, 3),
                                "槓桿倍數": def_lev,
                                "配息頻率": "不配息",
                                "配息月份": "",
                                "年化配息率(%)": 0.0,
                                "海外免健保": def_for,
                            }

                    if new_syms_to_fetch:
                        fetched_new = fetch_holding_market_info(tuple(sorted(new_syms_to_fetch)))
                        for s_k in new_syms_to_fetch:
                            if s_k in fetched_new and fetched_new[s_k]["div_ok"]:
                                merged_map[s_k]["配息頻率"] = fetched_new[s_k]["freq"]
                                merged_map[s_k]["配息月份"] = fetched_new[s_k]["months_str"]
                                merged_map[s_k]["年化配息率(%)"] = fetched_new[s_k]["yield_pct"]

                    if merged_map:
                        updated_cfg = dict(st.session_state["cfg"])
                        updated_cfg["holdings"] = list(merged_map.values())
                        state.edit_rev += 1
                        st.session_state["cfg"] = sanitize_config(updated_cfg)
                        save_finance_config(st.session_state["cfg"])
                        st.session_state["ocr_extracted_holdings"] = None
                        st.toast(f"🎉 已匯入並更新 {len(merged_map)} 檔持股明細與最新配息！", icon="✅")
                        st.rerun()
            with hb2:
                if st.button("🗑️ 清除預覽", **STRETCH, key="btn_clear_holdings_ocr"):
                    st.session_state["ocr_extracted_holdings"] = None
                    st.rerun()
    st.caption("沒有持股或貸款時可保留空表。填妥後按「套用設定」，再切換頁面。")
    with st.form(f"finance_editor_form_{rev}"):
        st.subheader("01　每月收支")
        a,b = st.columns(2)
        f_salary = a.number_input("每月薪資（含平均獎金）", 0.0, 200.0, float(cfg["salary_monthly"]), 0.5)
        f_rent = b.number_input("每月租金淨收入", 0.0, 100.0, float(cfg["rent_monthly"]), 0.5)
        c,d = st.columns(2)
        f_living = c.number_input("每月生活費（不含貸款）", 0.0, 100.0, float(cfg["living_expense"]), 0.5)
        f_cash = d.number_input("活存與緊急預備金", 0.0, 1000.0, float(cfg["cash_reserve"]), 1.0)
        f_fire = st.number_input("財富自由目標（年生活費倍數）", 15, 35, int(cfg["fire_multiple"]), 1,
                                 help="目標金額 = 每月生活費 × 12 × 倍數。總覽另列含房產的淨資產與現金流。")
        st.divider()
        st.subheader("02　現有持股")
        st.caption("有股票質押借款時，請依券商紀錄填「質押張數」。庫存截圖未載明設質數量時，系統無法推算。")
        st.caption("點表格末列新增。台灣掛牌商品 1 張 = 1,000 股，150 股請填 0.150。成本以每股新台幣計。")
        h_cols_order = ["代號", "持有張數", "平均成本", "質押張數", "槓桿倍數", "配息頻率", "配息月份", "年化配息率(%)", "海外免健保"]
        h_df_in = pd.DataFrame(cfg["holdings"]) if cfg["holdings"] else pd.DataFrame(columns=h_cols_order)
        if "平均成本" not in h_df_in.columns:
            h_df_in["平均成本"] = 0.0
        h_df_in = h_df_in[[c for c in h_cols_order if c in h_df_in.columns]]
        edited_h_df = st.data_editor(
            h_df_in, num_rows="dynamic", **STRETCH,
            column_config={
                "代號": st.column_config.TextColumn("股票/ETF代號", default="", required=True),
                "持有張數": st.column_config.NumberColumn("持有張數", min_value=0.0, max_value=10000.0, step=0.001, format="%.3f", default=1.0),
                "平均成本": st.column_config.NumberColumn("平均成本", min_value=0.0, max_value=100000.0, step=0.05, format="%.2f", default=0.0),
                "質押張數": st.column_config.NumberColumn("質押張數", min_value=0.0, max_value=10000.0, step=0.001, format="%.3f", default=0.0),
                "槓桿倍數": st.column_config.SelectboxColumn("槓桿倍數", options=["1x", "2x"], default="1x"),
                "配息頻率": st.column_config.SelectboxColumn("配息頻率", options=["不配息", "年配", "半年配", "季配", "月配"], default="不配息"),
                "配息月份": st.column_config.TextColumn("配息月份", default=""),
                "年化配息率(%)": st.column_config.NumberColumn("年化配息率(%)", min_value=0.0, max_value=30.0, step=0.1, format="%.2f", default=0.0),
                "海外免健保": st.column_config.CheckboxColumn("海外免健保", default=False),
            },
            key=f"editor_holdings_{rev}"
        )
        st.divider()
        st.subheader("03　貸款與質押")
        a,b,c = st.columns(3)
        f_plg_u = a.number_input("股票質押已借金額", 0.0, 5000.0, float(cfg["pledge_used"]), 1.0)
        f_plg_r = b.number_input("質押年利率（%）", 0.0, 10.0, float(cfg["pledge_rate"]), 0.05)
        f_target_mr = c.number_input("目標維持率（%）", 167, 600, int(cfg["target_mr_pct"]), 10,
                                     help="用於反推試算額度。預警線另由原策略設定。")
        with st.expander(f"房貸 · {len(cfg['mortgages'])} 筆", expanded=bool(cfg["mortgages"])):
            m_df_in = pd.DataFrame(cfg["mortgages"]) if cfg["mortgages"] else pd.DataFrame(columns=["名稱", "房屋估值(萬)", "原始貸款(萬)", "起貸日期", "年期(年)", "寬限期(年)", "年利率(%)"])
            if not m_df_in.empty:
                m_df_in["起貸日期"] = pd.to_datetime(m_df_in["起貸日期"]).dt.date
            edited_m_df = st.data_editor(
                m_df_in, num_rows="dynamic", **STRETCH,
                column_config={
                    "名稱": st.column_config.TextColumn("房貸名稱", default="房貸B", required=True),
                    "房屋估值(萬)": st.column_config.NumberColumn("房屋估值(萬)", min_value=0.0, max_value=20000.0, step=50.0, format="%.0f", default=1500.0),
                    "原始貸款(萬)": st.column_config.NumberColumn("原始貸款(萬)", min_value=0.0, max_value=15000.0, step=10.0, format="%.1f", default=800.0),
                    "起貸日期": st.column_config.DateColumn("起貸日期", format="YYYY-MM-DD", default=TODAY),
                    "年期(年)": st.column_config.SelectboxColumn("年期(年)", options=[15, 20, 25, 30, 35, 40], default=30),
                    "寬限期(年)": st.column_config.NumberColumn("寬限期(年)", min_value=0, max_value=10, step=1, default=3),
                    "年利率(%)": st.column_config.NumberColumn("年利率(%)", min_value=0.5, max_value=10.0, step=0.05, format="%.2f", default=2.25),
                },
                key=f"editor_mortgages_{rev}"
            )
        with st.expander(f"個人信貸 · {len(cfg['personal_loans'])} 筆", expanded=bool(cfg["personal_loans"])):
            p_df_in = pd.DataFrame(cfg["personal_loans"]) if cfg["personal_loans"] else pd.DataFrame(columns=["名稱", "原始貸款(萬)", "起貸日期", "總期數(月)", "寬限期(月)", "年利率(%)"])
            if not p_df_in.empty:
                p_df_in["起貸日期"] = pd.to_datetime(p_df_in["起貸日期"]).dt.date
            edited_p_df = st.data_editor(
                p_df_in, num_rows="dynamic", **STRETCH,
                column_config={
                    "名稱": st.column_config.TextColumn("信貸名稱", default="信貸B", required=True),
                    "原始貸款(萬)": st.column_config.NumberColumn("原始貸款(萬)", min_value=0.0, max_value=1000.0, step=5.0, format="%.1f", default=100.0),
                    "起貸日期": st.column_config.DateColumn("起貸日期", format="YYYY-MM-DD", default=TODAY),
                    "總期數(月)": st.column_config.SelectboxColumn("總期數(月)", options=[24, 36, 48, 60, 72, 84, 96, 120], default=84),
                    "寬限期(月)": st.column_config.NumberColumn("寬限期(月)", min_value=0, max_value=24, step=1, default=0),
                    "年利率(%)": st.column_config.NumberColumn("年利率(%)", min_value=1.0, max_value=16.0, step=0.1, format="%.2f", default=3.80),
                },
                key=f"editor_personal_loans_{rev}"
            )
        with st.expander(f"保單借款 · {len(cfg['policy_loans'])} 筆", expanded=bool(cfg["policy_loans"])):
            pol_df_in = pd.DataFrame(cfg["policy_loans"]) if cfg["policy_loans"] else pd.DataFrame(columns=["保單名稱", "可貸總額度(萬)", "目前已借(萬)", "起貸日期", "年利率(%)"])
            if not pol_df_in.empty:
                pol_df_in["起貸日期"] = pd.to_datetime(pol_df_in["起貸日期"]).dt.date
            edited_pol_df = st.data_editor(
                pol_df_in, num_rows="dynamic", **STRETCH,
                column_config={
                    "保單名稱": st.column_config.TextColumn("保單名稱", default="保單B", required=True),
                    "可貸總額度(萬)": st.column_config.NumberColumn("可貸總額度(萬)", min_value=0.0, max_value=2000.0, step=10.0, format="%.1f", default=100.0),
                    "目前已借(萬)": st.column_config.NumberColumn("目前已借(萬)", min_value=0.0, max_value=2000.0, step=10.0, format="%.1f", default=0.0),
                    "起貸日期": st.column_config.DateColumn("起貸日期", format="YYYY-MM-DD", default=TODAY),
                    "年利率(%)": st.column_config.NumberColumn("年利率(%)", min_value=1.0, max_value=10.0, step=0.1, format="%.2f", default=3.50),
                },
                key=f"editor_policy_loans_{rev}"
            )
        with st.expander("進階設定 · 壓力測試、提領與家庭備忘"):
            a,b = st.columns(2)
            f_hike = a.number_input("升息幅度（百分點）", 0.0, 3.0, float(cfg["rate_hike_pct"]), 0.25)
            f_fx = b.number_input("短債匯損幅度（%）", 0.0, 15.0, float(cfg["fx_drop_pct"]), 1.0)
            f_use_real = st.checkbox("以持股明細計算資產與配息（取消則使用回測期末資產）", value=cfg["use_real_holdings"])
            f_inc2x = st.checkbox("回測模式底倉納入正二", value=cfg["include_2x_base"])
            f_mort_lev = st.checkbox("計算 ETF 淨槓桿時扣除房貸", value=cfg["include_mortgage_in_etf_lev"])
            f_en_wd = st.checkbox("試算高檔提領現金流", value=cfg["enable_bull_harvest_withdraw"])
            f_wd_ratio = st.slider("高檔超額提領比例（%）", 0, 100, int(cfg["harvest_withdraw_ratio"]), 5)
            f_wd_purpose = st.text_input("提領用途備忘", value=cfg["withdraw_target_purpose"])
            f_em_bank = st.text_input("生活預備金存放位置", value=cfg["emergency_bank_note"])
            f_em_contact = st.text_input("緊急聯絡與券商備忘", value=cfg["emergency_contact"])
            st.caption("備忘會列入備份，請勿填入密碼或完整帳號。")
        st.divider()
        st.subheader("04　套用與備份")
        st.caption("兩個按鈕都會套用整份表單。自動查詢另會更新可取得的配息資訊。")
        col_l, col_r = st.columns(2)
        submitted = col_l.form_submit_button("套用設定", type="primary", **STRETCH)
        auto_fill_btn = col_r.form_submit_button("套用並查詢配息", **STRETCH)
        if auto_fill_btn or submitted:
            h_records = edited_h_df.dropna(how="all").replace({np.nan: None}).to_dict("records")
            m_records = edited_m_df.dropna(how="all").replace({np.nan: None}).to_dict("records")
            p_records = edited_p_df.dropna(how="all").replace({np.nan: None}).to_dict("records")
            pol_records = edited_pol_df.dropna(how="all").replace({np.nan: None}).to_dict("records")

            if auto_fill_btn and h_records:
                syms_to_fetch = tuple(sorted({str(r.get("代號") or "").strip().upper() for r in h_records if str(r.get("代號") or "").strip()}))
                fetched = fetch_holding_market_info(syms_to_fetch)
                for r in h_records:
                    sym = str(r.get("代號") or "").strip().upper()
                    if sym in fetched and fetched[sym]["div_ok"]:
                        r["配息頻率"] = fetched[sym]["freq"]
                        r["配息月份"] = fetched[sym]["months_str"]
                        r["年化配息率(%)"] = fetched[sym]["yield_pct"]
                    if sym in KNOWN_ETF_ATTRS:
                        r["槓桿倍數"] = KNOWN_ETF_ATTRS[sym]["lev"]
                        r["海外免健保"] = KNOWN_ETF_ATTRS[sym]["foreign"]

            new_cfg = {
                **({"plan": cfg["plan"]} if "plan" in cfg else {}),
                "salary_monthly": f_salary, "rent_monthly": f_rent, "living_expense": f_living, "cash_reserve": f_cash,
                "div_0050_pct": cfg["div_0050_pct"], "div_bond_pct": cfg["div_bond_pct"], "fire_multiple": f_fire,
                "pledge_used": f_plg_u, "pledge_rate": f_plg_r, "target_mr_pct": int(f_target_mr), "safe_ltv": int(round(10000.0 / f_target_mr)),
                "include_2x_base": f_inc2x, "use_real_holdings": f_use_real, "include_mortgage_in_etf_lev": f_mort_lev,
                "emergency_bank_note": f_em_bank, "emergency_contact": f_em_contact,
                "enable_bull_harvest_withdraw": f_en_wd, "harvest_withdraw_ratio": int(f_wd_ratio), "withdraw_target_purpose": f_wd_purpose,
                "rate_hike_pct": f_hike, "fx_drop_pct": f_fx,
                "holdings": h_records, "mortgages": m_records, "personal_loans": p_records, "policy_loans": pol_records,
                "investment_accounts": cfg.get("investment_accounts", DEFAULT_FIN_CONFIG["investment_accounts"]),
                "investment_journal": cfg.get("investment_journal", DEFAULT_FIN_CONFIG["investment_journal"]),
            }
            try:
                clean_cfg = validate_profile(new_cfg)
            except (ValueError, TypeError, OverflowError) as exc:
                st.error(f"尚未套用。請檢查輸入。{exc}")
                return
            save_finance_config(clean_cfg)
            state.edit_rev += 1
            state.profile_saved = True
            if auto_fill_btn and h_records:
                missed = [s for s in syms_to_fetch if not fetched.get(s, {}).get("div_ok")]
                if missed:
                    state.storage_error = "配息查詢不完整，以下代號保留原值：" + "、".join(missed)
            st.rerun()


if nav_page == EDIT:
    profile_editor()
    st.stop()

# ==========================================
# 4. 資料引擎與回測核心 (十年無縫回補 + 分割修復 + VIX 情緒燈號)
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

def fix_split_anomaly_ohlc(df_ohlc, drop_threshold=-0.45):
    need_cols = ["Open", "High", "Low", "Close"]
    if df_ohlc.empty or not all(c in df_ohlc.columns for c in need_cols):
        return pd.DataFrame(columns=need_cols)
    ohlc = df_ohlc[need_cols].dropna().copy()
    if len(ohlc) < 2:
        return ohlc
    rets = ohlc["Close"].pct_change()
    for dt in rets[rets < drop_threshold].index:
        loc = ohlc.index.get_loc(dt)
        if loc > 0 and ohlc["Close"].iloc[loc] > 0:
            ratio = round(ohlc["Close"].iloc[loc - 1] / ohlc["Close"].iloc[loc])
            if ratio >= 2:
                ohlc.iloc[:loc] = ohlc.iloc[:loc] / ratio
    return ohlc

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
def fetch_and_prepare_data(start_str, end_str, complete_through):
    fetch_start = (pd.to_datetime(start_str) - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
    raw = {}
    raw_ohlc = {}

    # 批次讀取，單一非必要商品缺資料不影響其他商品。
    try:
        batch = yf.download(list(TICKERS.values()), start=fetch_start, end=end_str, group_by="ticker",
                            auto_adjust=True, progress=False, threads=5, timeout=8)
    except Exception:
        batch = pd.DataFrame()
    if batch.empty:
        raise ValueError("行情來源暫無回應")
    def accept_history(k, df):
        df = df.dropna(subset=["Close"]).sort_index()
        if df.empty:
            return
        if df.index.tz is not None:
            df.index = df.index.tz_localize(None)
        prices = fix_split_anomaly(df["Close"])
        if k in ("tw_1x", "qqq"):
            raw_ohlc[k] = fix_split_anomaly_ohlc(df)
        raw[k] = prices

    for k, ticker in TICKERS.items():
        try:
            df = batch[ticker] if ticker in batch.columns.get_level_values(0) else batch.xs(ticker, axis=1, level=1)
            accept_history(k, df)
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    required = ("tw_1x", "tw_2x", "us_1x", "us_2x", "bond", "qqq")
    missing_keys = [k for k in required if k not in raw or raw[k].empty]
    if 0 < len(missing_keys) <= 2:
        for k in missing_keys:
            try:
                single = yf.download(TICKERS[k], start=fetch_start, end=end_str, auto_adjust=True,
                                     progress=False, threads=False, timeout=8)
                if isinstance(single.columns, pd.MultiIndex):
                    single = single.xs(TICKERS[k], axis=1, level=1)
                accept_history(k, single)
            except Exception:
                continue
    missing = [TICKERS[k] for k in required if k not in raw or raw[k].empty]
    if missing:
        raise ValueError("缺少必要行情 " + "、".join(missing))
    # 只採用兩地都已走完的週四，避免 resample 把週中行情標成未來日期。
    last_common = min(raw[k].index.max() for k in required)
    completed = min(last_common, pd.Timestamp(complete_through))


    for tgt_k, prx_k in [("tw_2x", "p_tw_2x"), ("tw_tech", "tw_1x"), ("us_1x", "qqq"), ("us_2x", "p_us_2x"), ("us_semi", "soxx"), ("bond", "p_bond")]:
        if tgt_k in raw and prx_k in raw:
            raw[tgt_k] = backfill_series(raw[tgt_k], raw[prx_k])

    if "vt" in raw:
        vt_usd = raw["vt"].copy()
        if "usdt" in raw and not raw["usdt"].empty:
            fx_s = raw["usdt"].reindex(vt_usd.index).ffill().bfill()
            raw["vt"] = (vt_usd * fx_s).dropna()
        else:
            raw["vt"] = (vt_usd * 31.0).dropna()

    core_keys = ["tw_1x", "tw_2x", "tw_tech", "us_1x", "us_2x", "us_semi", "bond", "vt", "qqq"]
    if "usdt" in raw and not raw["usdt"].empty:
        core_keys.append("usdt")
    daily_df = pd.DataFrame({k: raw[k] for k in core_keys if k in raw}).ffill().dropna()

    tw_daily_ret = daily_df["tw_1x"].pct_change().abs()
    tw_anomaly_lock = (tw_daily_ret > 0.15).rolling(60).max().fillna(0).astype(bool)

    weekly = daily_df.resample("W-THU").last().dropna()
    weekly["tw_lock"] = tw_anomaly_lock.resample("W-THU").last().reindex(weekly.index).fillna(False)

    for pfx_o, src_k in [("tw", "tw_1x"), ("us", "qqq")]:
        o_df = raw_ohlc.get(src_k)
        if o_df is not None and not o_df.empty:
            w_o = (
                o_df.resample("W-THU")
                .agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"})
                .reindex(weekly.index)
            )
            weekly[f"{pfx_o}_open"] = w_o["Open"].fillna(weekly[src_k])
            weekly[f"{pfx_o}_high"] = w_o["High"].fillna(weekly[src_k])
            weekly[f"{pfx_o}_low"] = w_o["Low"].fillna(weekly[src_k])
            weekly[f"{pfx_o}_close"] = w_o["Close"].fillna(weekly[src_k])
        else:
            weekly[f"{pfx_o}_open"] = weekly[src_k]
            weekly[f"{pfx_o}_high"] = weekly[src_k]
            weekly[f"{pfx_o}_low"] = weekly[src_k]
            weekly[f"{pfx_o}_close"] = weekly[src_k]

    def calc_indicators(series_daily, series_weekly, prefix):
        ma20w = series_weekly.rolling(20).mean()
        sd20w = series_weekly.rolling(20).std()
        z20w = (series_weekly - ma20w) / sd20w
        monthly = series_daily.resample("ME").last()
        ma20m = monthly.rolling(20).mean()
        sd20m = monthly.rolling(20).std()
        z20m = ((monthly - ma20m) / sd20m).shift(1)
        z20m_w = z20m.reindex(series_weekly.index, method="ffill")
        weekly[f"{prefix}_ma20w"] = ma20w
        weekly[f"{prefix}_sd20w"] = sd20w
        weekly[f"{prefix}_S"] = (0.65 * z20w + 0.35 * z20m_w).clip(-3.5, 3.5)

    calc_indicators(daily_df["tw_1x"], weekly["tw_1x"], "tw")
    calc_indicators(daily_df["qqq"], weekly["qqq"], "us")

    def _dl_vix(ticker_sym):
        try:
            vdf = yf.download(ticker_sym, start=fetch_start, end=end_str, auto_adjust=False, progress=False, timeout=8)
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

    return weekly.loc[start_str:completed].dropna(subset=["tw_1x", "tw_2x", "us_1x", "us_2x", "bond", "qqq", "tw_S", "us_S"])

@st.cache_data(ttl=1800)
def fetch_custom_buffer_weekly(symbol_raw: str, start_str: str, end_str: str):
    """
    動態抓取使用者自訂緩衝標的（支援台股如 00878/0056/00713 與美股如 VT/VOO/TLT），
    統一換算為台幣含息還原週線價格 (W-THU)，並回傳 (weekly_series, meta_dict)。
    """
    sym = str(symbol_raw or "").strip().upper()
    if not sym:
        return pd.Series(dtype=float), {"error": "未輸入代號"}

    # 判斷是否為台股純數字/ETF代號（例如 00878、0056、00679B、2330）
    is_tw_code = ("." not in sym) and sym[0].isdigit()
    if is_tw_code:
        candidates = [f"{sym}.TW", f"{sym}.TWO"]
        is_us = False
    else:
        candidates = [sym]
        is_us = not (sym.endswith(".TW") or sym.endswith(".TWO"))

    fetch_start = (pd.to_datetime(start_str) - pd.DateOffset(years=1)).strftime("%Y-%m-%d")
    daily_s = pd.Series(dtype=float)
    used_ticker = None

    for tk in candidates:
        try:
            df_d = yf.download(tk, start=fetch_start, end=end_str, auto_adjust=True, progress=False, timeout=8)
            if df_d.empty:
                continue
            if isinstance(df_d.columns, pd.MultiIndex):
                df_d = df_d.droplevel(1, axis=1)
            c_s = fix_split_anomaly(df_d["Close"].dropna())
            if c_s.empty:
                continue
            if c_s.index.tz is not None:
                c_s.index = c_s.index.tz_localize(None)
            c_s.index = pd.to_datetime(c_s.index).normalize()
            daily_s = c_s[~c_s.index.duplicated(keep="last")].sort_index()
            used_ticker = tk
            break
        except Exception:
            continue

    if daily_s.empty:
        return pd.Series(dtype=float), {"error": f"查無「{sym}」歷史報價，請確認代號是否正確（台股如 00878、美股如 VT）。"}

    # 美股自動乘上美元兌台幣匯率，維持台幣總報酬口徑
    if is_us:
        try:
            fx_df = yf.download("USDTWD=X", start=fetch_start, end=end_str, auto_adjust=True, progress=False, timeout=8)
            if not fx_df.empty:
                if isinstance(fx_df.columns, pd.MultiIndex):
                    fx_df = fx_df.droplevel(1, axis=1)
                fx_s = fx_df["Close"].dropna()
                if fx_s.index.tz is not None:
                    fx_s.index = fx_s.index.tz_localize(None)
                fx_s.index = pd.to_datetime(fx_s.index).normalize()
                fx_s = fx_s[~fx_s.index.duplicated(keep="last")].sort_index()
                fx_aligned = fx_s.reindex(daily_s.index).ffill().bfill()
                daily_s = (daily_s * fx_aligned).dropna()
            else:
                daily_s = (daily_s * 31.0).dropna()
        except Exception:
            daily_s = (daily_s * 31.0).dropna()

    first_real_dt = daily_s.index[0]
    weekly_s = daily_s.resample("W-THU").last().dropna()
    return weekly_s, {
        "symbol": sym.replace(".TW", "").replace(".TWO", ""),
        "ticker": used_ticker,
        "is_us": is_us,
        "first_real_date": first_real_dt.strftime("%Y-%m-%d"),
        "error": None,
    }


def prepare_custom_buffer_column(base_df: pd.DataFrame, symbol_raw: str, start_str: str, end_str: str):
    """
    將自訂緩衝標的對齊至 base_df.index（若上市日晚於回測起點，自動以對應代理標的無縫回補），
    回傳 (df_with_custom_buf, display_sym, notice_text, err_text)。
    """
    sym_clean = str(symbol_raw or "").strip().upper().replace(".TW", "").replace(".TWO", "")
    out_df = base_df.copy()

    # 快捷路徑：若選的是 00865B 或 VT 且已在 data 中，直接復用免重複下載
    if sym_clean == "00865B" and "bond" in out_df.columns:
        out_df["custom_buf"] = out_df["bond"]
        return out_df, "00865B", None, None
    if sym_clean == "VT" and "vt" in out_df.columns:
        out_df["custom_buf"] = out_df["vt"]
        return out_df, "VT", "（美股 VT 已自動依美元匯率換算台幣含息報酬）", None

    w_s, meta = fetch_custom_buffer_weekly(symbol_raw, start_str, end_str)
    if meta.get("error") or w_s.empty:
        out_df["custom_buf"] = out_df["bond"]
        return out_df, sym_clean or "00865B", None, meta.get("error") or "資料讀取失敗"

    first_real_ts = pd.to_datetime(meta["first_real_date"])
    need_backfill = first_real_ts > (out_df.index[0] + pd.Timedelta(days=10))

    notice_parts = []
    if meta.get("is_us"):
        notice_parts.append(f"美股 {meta['symbol']} 已依美元匯率換算台幣含息報酬")

    if need_backfill:
        # 依標的屬性選擇最貼近的代理報酬率回補上市前區間
        if sym_clean.endswith("B") or sym_clean in ("TLT", "IEF", "SHY", "SGOV", "BND", "AGG"):
            proxy_s = out_df["bond"]
            proxy_lbl = "00865B 短債"
        elif meta.get("is_us"):
            proxy_s = out_df["vt"] if "vt" in out_df.columns else out_df["us_1x"]
            proxy_lbl = "VT" if "vt" in out_df.columns else "00662"
        else:
            # 台股高股息或原型 ETF 優先以 0056.TW 回補，失敗再退回 0050
            p0056_s, p0056_m = fetch_custom_buffer_weekly("0056", start_str, end_str)
            if not p0056_s.empty and not p0056_m.get("error"):
                proxy_s = p0056_s.reindex(out_df.index).ffill().bfill()
                proxy_lbl = "0056"
            else:
                proxy_s = out_df["tw_1x"]
                proxy_lbl = "0050"

        merged_s = backfill_series(w_s, proxy_s)
        aligned_s = merged_s.reindex(out_df.index).ffill().bfill()
        notice_parts.append(
            f"{meta['symbol']} 上市日為 {meta['first_real_date']}，上市前區間已以 {proxy_lbl} 報酬率無縫回補（若要看純真實歷史，可將時間區間切至上市日後）"
        )
    else:
        aligned_s = w_s.reindex(out_df.index).ffill().bfill()

    out_df["custom_buf"] = aligned_s
    notice_txt = "；".join(notice_parts) if notice_parts else None
    return out_df, meta["symbol"], notice_txt, None


@st.cache_data(ttl=1800,show_spinner=False,max_entries=36)
def run_backtest(df, mode="optimized", params=None, init_alloc=None, dca_tw=20_000.0, dca_us=20_000.0, buffer_col="bond", risk_overlay=None, harvest_withdraw_ratio=0.0):
    p0 = df.iloc[0]
    is_7etf = (mode == "optimized_7etf")
    is_opt_any = mode in ("optimized", "optimized_7etf")
    asset_keys = ["tw_1x", "tw_2x", "tw_tech", "us_1x", "us_2x", "us_semi", "bond"]
    buf_price_col = buffer_col if buffer_col in df.columns else "bond"
    price_col_map = {
        "tw_1x": "tw_1x",
        "tw_2x": "tw_2x",
        "tw_tech": "tw_tech" if "tw_tech" in df.columns else "tw_1x",
        "us_1x": "us_1x",
        "us_2x": "us_2x",
        "us_semi": "us_semi" if "us_semi" in df.columns else "us_1x",
        "bond": buf_price_col,
    }

    if init_alloc is not None:
        if mode == "baseline_1x":
            total_init = sum(float(init_alloc.get(k, 0.0)) for k in ["tw_1x", "tw_2x", "us_1x", "us_2x", "bond"])
            init_dollars = {"tw_1x": total_init * 0.50, "tw_2x": 0.0, "tw_tech": 0.0, "us_1x": total_init * 0.50, "us_2x": 0.0, "us_semi": 0.0, "bond": 0.0}
        elif mode == "baseline_2x":
            total_init = sum(float(init_alloc.get(k, 0.0)) for k in ["tw_1x", "tw_2x", "us_1x", "us_2x", "bond"])
            init_dollars = {"tw_1x": 0.0, "tw_2x": total_init * 0.50, "tw_tech": 0.0, "us_1x": 0.0, "us_2x": total_init * 0.50, "us_semi": 0.0, "bond": 0.0}
        elif is_7etf:
            init_dollars = {k: float(init_alloc.get(k, 0.0)) for k in asset_keys}
            total_init = sum(init_dollars.values())
        else:
            init_dollars = {
                "tw_1x": float(init_alloc.get("tw_1x", 0.0)),
                "tw_2x": float(init_alloc.get("tw_2x", 0.0)),
                "tw_tech": 0.0,
                "us_1x": float(init_alloc.get("us_1x", 0.0)),
                "us_2x": float(init_alloc.get("us_2x", 0.0)),
                "us_semi": 0.0,
                "bond": float(init_alloc.get("bond", 0.0)),
            }
            total_init = sum(init_dollars.values())
    else:
        total_init = initial_capital
        if mode == "baseline_1x":
            weights = {"tw_1x": 0.50, "tw_2x": 0.0, "tw_tech": 0.0, "us_1x": 0.50, "us_2x": 0.0, "us_semi": 0.0, "bond": 0.0}
        elif mode == "baseline_2x":
            weights = {"tw_1x": 0.0, "tw_2x": 0.50, "tw_tech": 0.0, "us_1x": 0.0, "us_2x": 0.50, "us_semi": 0.0, "bond": 0.0}
        elif is_7etf:
            weights = {"tw_1x": 0.15, "tw_2x": 0.10, "tw_tech": 0.15, "us_1x": 0.15, "us_2x": 0.10, "us_semi": 0.15, "bond": 0.20}
        else:
            weights = {"tw_1x": 0.20, "tw_2x": 0.20, "tw_tech": 0.0, "us_1x": 0.20, "us_2x": 0.20, "us_semi": 0.0, "bond": 0.20}
        init_dollars = {k: total_init * w for k, w in weights.items()}

    p_last = df.iloc[-1]
    shares = {k: init_dollars[k] / p0[price_col_map[k]] for k in asset_keys}
    avg_cost = {k: float(p0[price_col_map[k]]) for k in asset_keys}
    bond_sh_tw = 0.5 * shares["bond"]
    bond_sh_us = 0.5 * shares["bond"]
    inv_tw = float(init_dollars["tw_1x"] + init_dollars["tw_2x"] + init_dollars["tw_tech"] + 0.5 * init_dollars["bond"])
    inv_us = float(init_dollars["us_1x"] + init_dollars["us_2x"] + init_dollars["us_semi"] + 0.5 * init_dollars["bond"])
    prev_eq_tw = inv_tw
    prev_eq_us = inv_us
    twr_tw = 1.0
    twr_us = 1.0
    total_invested = total_init
    cum_withdrawn = 0.0
    last_withdraw_idx = -99
    trade_count = 0
    history = []
    sim_trades = []
    cur_date = df.index[0]
    cur_total_eq = float(total_init)

    def _record_leg(pool_tag, asset_k, side_zh, amt_twd, price_exec, op_cat, reason_zh, sell_roi=None):
        qty_sh = amt_twd / price_exec if price_exec > 0 else 0.0
        eq_ref = cur_total_eq if cur_total_eq > 0 else max(amt_twd, 1.0)
        pct_eq = (amt_twd / eq_ref) * 100.0
        if side_zh == "買":
            end_px = float(p_last[price_col_map[asset_k]])
            roi_val = ((end_px - price_exec) / price_exec * 100.0) if price_exec > 0 else 0.0
            signed_w = amt_twd / 1e4
            signed_pct = pct_eq
        else:
            roi_val = float(sell_roi) if sell_roi is not None else 0.0
            signed_w = -(amt_twd / 1e4)
            signed_pct = -pct_eq
        sim_trades.append({
            "日期": cur_date,
            "所屬池": pool_tag,
            "資產鍵": asset_k,
            "買/賣": side_zh,
            "張數": round(qty_sh / 1000.0, 3),
            "價格": round(float(price_exec), 2),
            "金額(萬)": round(amt_twd / 1e4, 2),
            "有號金額(萬)": round(signed_w, 2),
            "佔總資產(%)": round(pct_eq, 2),
            "有號佔比(%)": round(signed_pct, 2),
            "報酬率(%)": round(roi_val, 2),
            "操作類型": op_cat,
            "動作說明": reason_zh,
        })

    def buy_asset(asset, amount, price, pool_tag="tw", op_cat="月存股", reason_zh="月底存股"):
        nonlocal trade_count, bond_sh_tw, bond_sh_us
        if amount <= 0 or price <= 0:
            return
        added_sh = (amount * (1 - fee_rate)) / price
        old_sh = shares[asset]
        new_sh = old_sh + added_sh
        if new_sh > 0:
            avg_cost[asset] = ((old_sh * avg_cost[asset]) + (added_sh * price)) / new_sh
        shares[asset] = new_sh
        if asset == "bond":
            if pool_tag == "tw":
                bond_sh_tw += added_sh
            else:
                bond_sh_us += added_sh
        trade_count += 1
        _record_leg(pool_tag, asset, "買", amount, price, op_cat, reason_zh)

    def swap_asset(src, dst, dollar_amount, p_src, p_dst, pool_tag="tw", op_cat="週轉換", reason_zh="動態換倉"):
        nonlocal trade_count, bond_sh_tw, bond_sh_us, inv_tw, inv_us
        actual_sell = min(dollar_amount, shares[src] * p_src)
        if actual_sell < 1000:
            return False
        sell_cost = avg_cost[src] if avg_cost[src] > 0 else p_src
        sell_roi_pct = ((p_src - sell_cost) / sell_cost * 100.0) if sell_cost > 0 else 0.0
        sold_sh = actual_sell / p_src
        shares[src] = max(0.0, shares[src] - sold_sh)
        proceeds = actual_sell * (1 - fee_rate - tax_rate)
        added_dst = (proceeds * (1 - fee_rate)) / p_dst
        old_dst = shares[dst]
        new_dst = old_dst + added_dst
        if new_dst > 0:
            avg_cost[dst] = ((old_dst * avg_cost[dst]) + (added_dst * p_dst)) / new_dst
        shares[dst] = new_dst

        if src == "bond":
            if pool_tag == "tw":
                if bond_sh_tw >= sold_sh:
                    bond_sh_tw -= sold_sh
                else:
                    shortfall = sold_sh - bond_sh_tw
                    bond_sh_tw = 0.0
                    from_us = min(shortfall, bond_sh_us)
                    eq_us_before = shares["us_1x"] * row["us_1x"] + shares["us_2x"] * row["us_2x"] + shares["us_semi"] * row[price_col_map["us_semi"]] + bond_sh_us * p_src
                    bond_sh_us -= from_us
                    xfer_v = from_us * p_src
                    cost_xfer = inv_us * min(1.0, xfer_v / eq_us_before) if eq_us_before > 0 else 0.0
                    inv_us = max(0.0, inv_us - cost_xfer)
                    inv_tw += xfer_v
            else:
                if bond_sh_us >= sold_sh:
                    bond_sh_us -= sold_sh
                else:
                    shortfall = sold_sh - bond_sh_us
                    bond_sh_us = 0.0
                    from_tw = min(shortfall, bond_sh_tw)
                    eq_tw_before = shares["tw_1x"] * row["tw_1x"] + shares["tw_2x"] * row["tw_2x"] + shares["tw_tech"] * row[price_col_map["tw_tech"]] + bond_sh_tw * p_src
                    bond_sh_tw -= from_tw
                    xfer_v = from_tw * p_src
                    cost_xfer = inv_tw * min(1.0, xfer_v / eq_tw_before) if eq_tw_before > 0 else 0.0
                    inv_tw = max(0.0, inv_tw - cost_xfer)
                    inv_us += xfer_v
        if dst == "bond":
            if pool_tag == "tw":
                bond_sh_tw += added_dst
            else:
                bond_sh_us += added_dst
        if src.startswith("tw_") and dst.startswith("us_"):
            eq_tw_before = (shares["tw_1x"] * row["tw_1x"] + shares["tw_2x"] * row["tw_2x"] + shares["tw_tech"] * row[price_col_map["tw_tech"]] + bond_sh_tw * row[buf_price_col]) + actual_sell
            cost_xfer = inv_tw * min(1.0, actual_sell / eq_tw_before) if eq_tw_before > 0 else 0.0
            inv_tw = max(0.0, inv_tw - cost_xfer)
            inv_us += proceeds
        elif src.startswith("us_") and dst.startswith("tw_"):
            eq_us_before = (shares["us_1x"] * row["us_1x"] + shares["us_2x"] * row["us_2x"] + shares["us_semi"] * row[price_col_map["us_semi"]] + bond_sh_us * row[buf_price_col]) + actual_sell
            cost_xfer = inv_us * min(1.0, actual_sell / eq_us_before) if eq_us_before > 0 else 0.0
            inv_us = max(0.0, inv_us - cost_xfer)
            inv_tw += proceeds

        trade_count += 2
        _record_leg(pool_tag, src, "賣", actual_sell, p_src, op_cat, reason_zh, sell_roi=sell_roi_pct)
        _record_leg(pool_tag, dst, "買", proceeds, p_dst, op_cat, reason_zh)
        return True

    for i, (date, row) in enumerate(df.iterrows()):
        cur_date = date
        cur_total_eq = float(sum(shares[k] * row[price_col_map[k]] for k in shares))
        pre_eq_tw = float(shares["tw_1x"] * row["tw_1x"] + shares["tw_2x"] * row["tw_2x"] + shares["tw_tech"] * row[price_col_map["tw_tech"]] + bond_sh_tw * row[buf_price_col])
        pre_eq_us = float(shares["us_1x"] * row["us_1x"] + shares["us_2x"] * row["us_2x"] + shares["us_semi"] * row[price_col_map["us_semi"]] + bond_sh_us * row[buf_price_col])
        if prev_eq_tw > 0:
            twr_tw *= max(0.01, pre_eq_tw / prev_eq_tw)
        if prev_eq_us > 0:
            twr_us *= max(0.01, pre_eq_us / prev_eq_us)
        ev = {
            "tw_up": False, "tw_down": False, "tw_harvest": False, "tw_rescue": False,
            "us_up": False, "us_down": False, "us_harvest": False, "us_rescue": False,
            "tw_dca_bond": False, "tw_dca_1x": False, "tw_dca_2x": False, "tw_dca_boost": False,
            "us_dca_bond": False, "us_dca_1x": False, "us_dca_2x": False, "us_dca_boost": False,
        }

        if row["is_month_end"] and (dca_tw > 0 or dca_us > 0):
            if mode == "baseline_1x":
                if dca_tw > 0:
                    buy_asset("tw_1x", dca_tw, row["tw_1x"], pool_tag="tw", op_cat="月存股", reason_zh="基準月存"); total_invested += dca_tw; inv_tw += dca_tw
                if dca_us > 0:
                    buy_asset("us_1x", dca_us, row["us_1x"], pool_tag="us", op_cat="月存股", reason_zh="基準月存"); total_invested += dca_us; inv_us += dca_us
            elif mode == "baseline_2x":
                if dca_tw > 0:
                    buy_asset("tw_2x", dca_tw, row["tw_2x"], pool_tag="tw", op_cat="月存股", reason_zh="基準月存"); total_invested += dca_tw; inv_tw += dca_tw
                if dca_us > 0:
                    buy_asset("us_2x", dca_us, row["us_2x"], pool_tag="us", op_cat="月存股", reason_zh="基準月存"); total_invested += dca_us; inv_us += dca_us
            elif is_opt_any:
                for prefix, a1, a_sat, a2, p_ref, dca_amt in [("tw", "tw_1x", "tw_tech", "tw_2x", row["tw_1x"], dca_tw), ("us", "us_1x", "us_semi", "us_2x", row["qqq"], dca_us)]:
                    if dca_amt <= 0:
                        continue
                    dca_boost_amt = dca_amt * 1.5
                    s, mu = row[f"{prefix}_S"], row[f"{prefix}_ma20w"]
                    if s > params["dca_bond"]:
                        buy_asset("bond", dca_amt, row[buf_price_col], pool_tag=prefix, op_cat="月存股", reason_zh="高檔月存緩衝池"); spent_now = dca_amt; ev[f"{prefix}_dca_bond"] = True
                    elif params["dca_1x"] < s <= params["dca_bond"]:
                        if is_7etf:
                            buy_asset(a1, dca_amt * 0.5, row[a1], pool_tag=prefix, op_cat="月存股", reason_zh="月存原型(50%)")
                            buy_asset(a_sat, dca_amt * 0.5, row[price_col_map[a_sat]], pool_tag=prefix, op_cat="月存股", reason_zh="月存主題原型(50%)")
                        else:
                            buy_asset(a1, dca_amt, row[a1], pool_tag=prefix, op_cat="月存股", reason_zh="月存原型")
                        spent_now = dca_amt; ev[f"{prefix}_dca_1x"] = True
                    elif s <= params["dca_boost"] and p_ref < mu * (1 - params["dca_boost_disc"]):
                        buy_asset(a2, dca_boost_amt, row[a2], pool_tag=prefix, op_cat="月存股", reason_zh="★加碼1.5x月存正二"); spent_now = dca_boost_amt; ev[f"{prefix}_dca_boost"] = True
                    elif s <= params["dca_1x"] and p_ref < mu * (1 - params["dca_2x_disc"]):
                        buy_asset(a2, dca_amt, row[a2], pool_tag=prefix, op_cat="月存股", reason_zh="低檔月存正二"); spent_now = dca_amt; ev[f"{prefix}_dca_2x"] = True
                    else:
                        if is_7etf:
                            buy_asset(a1, dca_amt * 0.5, row[a1], pool_tag=prefix, op_cat="月存股", reason_zh="月存原型(50%)")
                            buy_asset(a_sat, dca_amt * 0.5, row[price_col_map[a_sat]], pool_tag=prefix, op_cat="月存股", reason_zh="月存主題原型(50%)")
                        else:
                            buy_asset(a1, dca_amt, row[a1], pool_tag=prefix, op_cat="月存股", reason_zh="月存原型")
                        spent_now = dca_amt; ev[f"{prefix}_dca_1x"] = True
                    total_invested += spent_now
                    if prefix == "tw":
                        inv_tw += spent_now
                    else:
                        inv_us += spent_now

        if is_opt_any:
            val = {k: shares[k] * row[price_col_map[k]] for k in shares}
            total_eq = sum(val.values())
            min_a2_w = 0.05 if is_7etf else 0.10
            min_a1_w = 0.075 if is_7etf else 0.10

            if total_eq > 0 and i % 2 == 0:
                for prefix, a1, a_sat, a2, p_ref in [("tw", "tw_1x", "tw_tech", "tw_2x", row["tw_1x"]), ("us", "us_1x", "us_semi", "us_2x", row["qqq"])]:
                    if prefix == "tw" and row["tw_lock"]:
                        continue
                    val = {k: shares[k] * row[price_col_map[k]] for k in shares}
                    total_eq = sum(val.values())
                    if total_eq <= 0:
                        continue
                    s, mu, step = row[f"{prefix}_S"], row[f"{prefix}_ma20w"], total_eq * 0.05
                    if s >= params["delev"] and p_ref > mu:
                        delev_amt = min(step, max(0, val[a2] - total_eq * min_a2_w))
                        if is_7etf:
                            ok1 = swap_asset(a2, a1, delev_amt * 0.5, row[a2], row[a1], pool_tag=prefix, op_cat="週轉換", reason_zh="調降正二(-2.5%轉原型)")
                            ok2 = swap_asset(a2, a_sat, delev_amt * 0.5, row[a2], row[price_col_map[a_sat]], pool_tag=prefix, op_cat="週轉換", reason_zh="調降正二(-2.5%轉主題)")
                            if ok1 or ok2:
                                ev[f"{prefix}_down"] = True
                        else:
                            if swap_asset(a2, a1, delev_amt, row[a2], row[a1], pool_tag=prefix, op_cat="週轉換", reason_zh="調降正二(-5%)"):
                                ev[f"{prefix}_down"] = True
                    elif s <= params["relev"] and p_ref < mu:
                        ov_locked = False
                        if risk_overlay:
                            ext_d = float(risk_overlay.get("ext_debt_twd", 0.0))
                            lev_cap = float(risk_overlay.get("lev_cap", 1.8))
                            plg_d = float(risk_overlay.get("pledge_twd", 0.0))
                            wl_base_now = val["tw_1x"] + val["us_1x"] + val["tw_tech"] + val["us_semi"]
                            mr_now = (wl_base_now / plg_d * 100.0) if plg_d > 0 else 999.0
                            exp_now = val["tw_1x"] + val["us_1x"] + val["tw_tech"] + val["us_semi"] + val["bond"] + 2.0 * (val["tw_2x"] + val["us_2x"])
                            net_now = total_eq - ext_d
                            lev_now = (exp_now / net_now) if net_now > 0 else 9.99
                            ov_locked = (lev_now >= lev_cap) or (mr_now <= 350.0)
                        bond_w_now = val["bond"] / total_eq
                        if ov_locked:
                            if bond_w_now > 0.20:
                                if swap_asset("bond", a1, min(step, max(0, val["bond"] - total_eq * 0.05)), row[buf_price_col], row[a1], pool_tag=prefix, op_cat="週轉換", reason_zh="黃燈保護(改買1x原型補擔保品)"):
                                    ev[f"{prefix}_up"] = True
                        elif bond_w_now > 0.20:
                            if swap_asset("bond", a2, min(step, max(0, val["bond"] - total_eq * 0.05)), row[buf_price_col], row[a2], pool_tag=prefix, op_cat="週轉換", reason_zh="提升正二(+5%由緩衝轉入)"):
                                ev[f"{prefix}_up"] = True
                        else:
                            if is_7etf:
                                ok1 = swap_asset(a1, a2, min(step * 0.5, max(0, val[a1] - total_eq * min_a1_w)), row[a1], row[a2], pool_tag=prefix, op_cat="週轉換", reason_zh="提升正二(+2.5%由原型轉入)")
                                ok2 = swap_asset(a_sat, a2, min(step * 0.5, max(0, val[a_sat] - total_eq * min_a1_w)), row[price_col_map[a_sat]], row[a2], pool_tag=prefix, op_cat="週轉換", reason_zh="提升正二(+2.5%由主題轉入)")
                                if ok1 or ok2:
                                    ev[f"{prefix}_up"] = True
                            else:
                                if swap_asset(a1, a2, min(step, max(0, val[a1] - total_eq * 0.10)), row[a1], row[a2], pool_tag=prefix, op_cat="週轉換", reason_zh="提升正二(+5%)"):
                                    ev[f"{prefix}_up"] = True

                if params.get("enable_pool_cap", True):
                    val = {k: shares[k] * row[price_col_map[k]] for k in shares}
                    total_eq = sum(val.values())
                    if total_eq > 0:
                        if (val["tw_1x"] + val["tw_2x"] + val["tw_tech"]) / total_eq > 0.45 and not row["tw_lock"]:
                            swap_asset("tw_1x", "us_1x", min(total_eq * 0.05, max(0, val["tw_1x"] - total_eq * min_a1_w)), row["tw_1x"], row["us_1x"], pool_tag="tw", op_cat="週轉換", reason_zh="區域上限45%再平衡")
                        elif (val["us_1x"] + val["us_2x"] + val["us_semi"]) / total_eq > 0.45:
                            swap_asset("us_1x", "tw_1x", min(total_eq * 0.05, max(0, val["us_1x"] - total_eq * min_a1_w)), row["us_1x"], row["tw_1x"], pool_tag="us", op_cat="週轉換", reason_zh="區域上限45%再平衡")

            val = {k: shares[k] * row[price_col_map[k]] for k in shares}
            total_eq = sum(val.values())
            if total_eq > 0:
                bond_w = val["bond"] / total_eq

                for prefix, a2, harv_th in [("tw", "tw_2x", params["harvest_tw"]), ("us", "us_2x", params["harvest_us"])]:
                    if prefix == "tw" and row["tw_lock"]:
                        continue
                    if row[f"{prefix}_S"] >= harv_th:
                        if bond_w < 0.20:
                            harvest = min(total_eq * 0.05, val[a2] * 0.25, (0.20 - bond_w) * total_eq)
                            if swap_asset(a2, "bond", harvest, row[a2], row[buf_price_col], pool_tag=prefix, op_cat="週轉換", reason_zh="高檔收割入緩衝池"):
                                ev[f"{prefix}_harvest"] = True
                            val = {k: shares[k] * row[price_col_map[k]] for k in shares}
                            bond_w = val["bond"] / sum(val.values())
                        elif harvest_withdraw_ratio > 0 and (i - last_withdraw_idx) >= 4:
                            # 緩衝池已滿 20% 且通過 4 週冷卻期：將超額正二收割部分轉為免賣原型底倉的自製股息提領
                            raw_surplus_harv = min(total_eq * 0.05, val[a2] * 0.20)
                            withdraw_amt = raw_surplus_harv * float(harvest_withdraw_ratio)
                            if withdraw_amt >= 1000 and shares[a2] * row[a2] >= withdraw_amt:
                                sell_cost_a2 = avg_cost[a2] if avg_cost[a2] > 0 else row[a2]
                                sell_roi_a2 = ((row[a2] - sell_cost_a2) / sell_cost_a2 * 100.0) if sell_cost_a2 > 0 else 0.0
                                shares[a2] = max(0.0, shares[a2] - (withdraw_amt / row[a2]))
                                net_cash_out = withdraw_amt * (1 - fee_rate - tax_rate)
                                cum_withdrawn += net_cash_out
                                last_withdraw_idx = i
                                trade_count += 1
                                ev[f"{prefix}_harvest"] = True
                                _record_leg(prefix, a2, "賣", withdraw_amt, row[a2], "週轉換", f"★牛市超額收割提領({harvest_withdraw_ratio*100:.0f}%)", sell_roi=sell_roi_a2)
                                val = {k: shares[k] * row[price_col_map[k]] for k in shares}
                                bond_w = val["bond"] / sum(val.values()) if sum(val.values()) > 0 else 0.0

                triggers_t1 = [(p, a2) for p, a2 in [("tw", "tw_2x"), ("us", "us_2x")] if row[f"{p}_S"] <= params["rescue1"]]
                triggers_t2 = [(p, a2) for p, a2 in [("tw", "tw_2x"), ("us", "us_2x")] if row[f"{p}_S"] <= params["rescue2"]]

                def _pick_rescue_target(p_tag, a2_sym):
                    a1_sym = "tw_1x" if p_tag == "tw" else "us_1x"
                    if not risk_overlay:
                        return a2_sym, False
                    ext_d = float(risk_overlay.get("ext_debt_twd", 0.0))
                    lev_cap = float(risk_overlay.get("lev_cap", 1.8))
                    plg_d = float(risk_overlay.get("pledge_twd", 0.0))
                    wl_base_now = val["tw_1x"] + val["us_1x"]
                    mr_now = (wl_base_now / plg_d * 100.0) if plg_d > 0 else 999.0
                    exp_now = val["tw_1x"] + val["us_1x"] + val["bond"] + 2.0 * (val["tw_2x"] + val["us_2x"])
                    net_now = total_eq - ext_d
                    lev_now = (exp_now / net_now) if net_now > 0 else 9.99
                    if lev_now >= lev_cap or mr_now <= 350.0:
                        return a1_sym, True
                    return a2_sym, False

                if triggers_t2 and bond_w > 0.05:
                    deploy = min(total_eq * 0.05, (bond_w - 0.05) * total_eq)
                    for p, a2 in triggers_t2:
                        tgt_k, is_1x_prot = _pick_rescue_target(p, a2)
                        r_lbl = "黃燈保護(二階改買1x原型補擔保品)" if is_1x_prot else "極低檔二階抄底正二"
                        if swap_asset("bond", tgt_k, deploy / len(triggers_t2), row[buf_price_col], row[tgt_k], pool_tag=p, op_cat="週轉換", reason_zh=r_lbl):
                            ev[f"{p}_rescue"] = True
                elif triggers_t1 and bond_w > 0.10:
                    deploy = min(total_eq * 0.05, (bond_w - 0.10) * total_eq)
                    for p, a2 in triggers_t1:
                        tgt_k, is_1x_prot = _pick_rescue_target(p, a2)
                        r_lbl = "黃燈保護(一階改買1x原型補擔保品)" if is_1x_prot else "低檔一階抄底正二"
                        if swap_asset("bond", tgt_k, deploy / len(triggers_t1), row[buf_price_col], row[tgt_k], pool_tag=p, op_cat="週轉換", reason_zh=r_lbl):
                            ev[f"{p}_rescue"] = True

        final_val = {k: shares[k] * row[price_col_map[k]] for k in shares}
        final_eq = sum(final_val.values())
        eq_tw_now = final_val["tw_1x"] + final_val["tw_2x"] + final_val["tw_tech"] + bond_sh_tw * row[buf_price_col]
        eq_us_now = final_val["us_1x"] + final_val["us_2x"] + final_val["us_semi"] + bond_sh_us * row[buf_price_col]
        prev_eq_tw = eq_tw_now
        prev_eq_us = eq_us_now
        rec = {
            "Date": date, "Equity": final_eq, "Withdrawn": cum_withdrawn, "Total_Wealth": final_eq + cum_withdrawn, "Invested": total_invested,
            "Equity_tw": eq_tw_now, "Invested_tw": inv_tw, "TWR_tw": twr_tw,
            "Equity_us": eq_us_now, "Invested_us": inv_us, "TWR_us": twr_us,
            "w_tw_1x":   final_val["tw_1x"]   / final_eq if final_eq > 0 else 0.0,
            "w_tw_2x":   final_val["tw_2x"]   / final_eq if final_eq > 0 else 0.0,
            "w_tw_tech": final_val["tw_tech"] / final_eq if final_eq > 0 else 0.0,
            "w_us_1x":   final_val["us_1x"]   / final_eq if final_eq > 0 else 0.0,
            "w_us_2x":   final_val["us_2x"]   / final_eq if final_eq > 0 else 0.0,
            "w_us_semi": final_val["us_semi"] / final_eq if final_eq > 0 else 0.0,
            "w_bond":    final_val["bond"]    / final_eq if final_eq > 0 else 0.0,
            "v_tw_1x":   final_val["tw_1x"],   "v_tw_2x":   final_val["tw_2x"],   "v_tw_tech": final_val["tw_tech"],
            "v_us_1x":   final_val["us_1x"],   "v_us_2x":   final_val["us_2x"],   "v_us_semi": final_val["us_semi"],
            "v_bond":    final_val["bond"],
        }
        rec.update(ev)
        history.append(rec)

    res_df = pd.DataFrame(history).set_index("Date")
    cummax_eq = res_df["Equity"].cummax()
    res_df["Drawdown"] = np.where(cummax_eq > 0, (res_df["Equity"] - cummax_eq) / cummax_eq, 0.0)
    res_df.attrs["sim_trades"] = sim_trades
    return res_df, trade_count

def calc_metrics(res_df, trade_count, name):
    valid_eq = res_df["Equity"].replace(0, np.nan).dropna()
    ret_series = valid_eq.pct_change().dropna()
    mdd = res_df["Drawdown"].min()
    inv_last = res_df["Invested"].iloc[-1]
    eq_last = res_df["Equity"].iloc[-1]
    wd_last = float(res_df["Withdrawn"].iloc[-1]) if "Withdrawn" in res_df.columns else 0.0
    tot_wealth = eq_last + wd_last
    total_roi = (tot_wealth / inv_last) - 1 if inv_last > 0 else 0.0
    yrs_span = max(0.5, (res_df.index[-1] - res_df.index[0]).days / 365.25)
    avg_eq = float(valid_eq.mean()) if not valid_eq.empty else eq_last
    ann_synth_yield = ((wd_last / yrs_span) / avg_eq * 100.0) if (wd_last > 0 and avg_eq > 0) else 0.0
    ann_vol = ret_series.std() * np.sqrt(52) if len(ret_series) > 1 else 0.0
    sharpe = (ret_series.mean() * 52) / ann_vol if ann_vol > 0 else 0.0
    return {
        "策略名稱": name,
        "總投入本金 (萬)": round(inv_last / 10000, 1),
        "期末帳面資產 (萬)": round(eq_last / 10000, 1),
        "累計提領現金 (萬)": round(wd_last / 10000, 1),
        "含提領總財富 (萬)": round(tot_wealth / 10000, 1),
        "含提領總報酬 (%)": round(total_roi * 100, 2),
        "年均自製股息率 (%)": round(ann_synth_yield, 2),
        "最大回撤 MDD (%)": round(mdd * 100, 2),
        "夏普值 (Sharpe)": round(sharpe, 2),
        "總交易次數": trade_count,
    }

def plot_signal_chart(df_price, df_events, prefix, title_symbol, price_col, y_title, params,
                      view_mode="周_ETF轉換策略", dca_wan=2.0, buffer_label="00865B",
                      journal_bars_df=None,
                      journal_bar_title="買進／賣出柱狀圖（往上買、往下賣｜色階＝報酬率 %）",
                      bar_unit_mode="pct",
                      pool_return_series=None):
    s_col, ma_col = f"{prefix}_S", f"{prefix}_ma20w"
    harv_th = params["harvest_tw"] if prefix == "tw" else params["harvest_us"]
    top_title = f"{title_symbol} — Weekly Price & {view_mode}"
    bot_title = f"{title_symbol} — 每週四 S 值走勢"
    show_bar_row = journal_bars_df is not None
    show_ret_rows = bool(pool_return_series)
    pool_desc = f"0050／00685L／{buffer_label}" if prefix == "tw" else f"00662／00670L／{buffer_label}"
    cum_title = f"累積報酬率趨勢圖（{pool_desc} 池｜%）"
    ann_title = f"年化報酬率趨勢圖（{pool_desc} 池｜%｜滿 1 年起繪製）"

    if show_bar_row and show_ret_rows:
        fig = make_subplots(
            rows=5, cols=1, shared_xaxes=True, vertical_spacing=0.042,
            row_heights=[0.30, 0.14, 0.18, 0.19, 0.19],
            subplot_titles=(top_title, bot_title, journal_bar_title, cum_title, ann_title)
        )
    elif show_bar_row:
        fig = make_subplots(
            rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.075,
            row_heights=[0.48, 0.24, 0.28],
            subplot_titles=(top_title, bot_title, journal_bar_title)
        )
    else:
        fig = make_subplots(
            rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.09,
            row_heights=[0.66, 0.34],
            subplot_titles=(top_title, bot_title)
        )

    regimes = np.where(df_price[s_col] >= params["relev"], "bull", np.where(df_price[s_col] <= params["rescue1"], "deep_bear", "neutral"))
    color_map = {"bull": "rgba(16, 185, 129, 0.07)", "neutral": "rgba(100, 116, 139, 0.08)", "deep_bear": "rgba(59, 130, 246, 0.16)"}
    dates, start_idx = df_price.index, 0
    for idx in range(1, len(dates)):
        if regimes[idx] != regimes[start_idx] or idx == len(dates) - 1:
            fig.add_vrect(x0=dates[start_idx], x1=dates[idx], fillcolor=color_map[regimes[start_idx]], layer="below", line_width=0, row=1, col=1)
            start_idx = idx

    ohlc_cols = [f"{prefix}_open", f"{prefix}_high", f"{prefix}_low", f"{prefix}_close"]
    has_ohlc = all(c in df_price.columns for c in ohlc_cols) and df_price[ohlc_cols].notna().all().all()
    if has_ohlc:
        o_arr = df_price[f"{prefix}_open"].to_numpy(dtype=float)
        h_arr = df_price[f"{prefix}_high"].to_numpy(dtype=float)
        l_arr = df_price[f"{prefix}_low"].to_numpy(dtype=float)
        c_arr = df_price[f"{prefix}_close"].to_numpy(dtype=float)
        chg_arr = np.where(o_arr > 0, (c_arr - o_arr) / o_arr * 100.0, 0.0)
        k_hover_txt = [
            f"開 {o_arr[i]:.2f} / 高 {h_arr[i]:.2f} / 低 {l_arr[i]:.2f} / 收 {c_arr[i]:.2f} ({chg_arr[i]:+.2f}%)"
            for i in range(len(dates))
        ]
        fig.add_trace(
            go.Candlestick(
                x=dates,
                open=o_arr,
                high=h_arr,
                low=l_arr,
                close=c_arr,
                name="週 K 線（紅漲綠跌）",
                increasing=dict(line=dict(color="#ef4444", width=1.0), fillcolor="#ef4444"),
                decreasing=dict(line=dict(color="#10b981", width=1.0), fillcolor="#10b981"),
                hoverinfo="skip",
            ),
            row=1, col=1
        )
        # 透明時間軸對齊錨點：讓同一時間軸游標 (x unified) 同步顯示週K開高低收與漲跌幅
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=c_arr,
                name="週K線",
                mode="lines",
                line=dict(color="rgba(0,0,0,0)", width=0),
                showlegend=False,
                customdata=k_hover_txt,
                hovertemplate="週K: %{customdata}<extra></extra>",
            ),
            row=1, col=1
        )
    else:
        fig.add_trace(go.Scatter(x=dates, y=df_price[price_col], name="週四收盤", line=dict(color="#f8fafc", width=1.8)), row=1, col=1)
    fig.add_trace(
        go.Scatter(
            x=dates, y=df_price[ma_col], name="20W MA",
            line=dict(color="#94a3b8", width=1.2, dash="dash"),
            hovertemplate="20W MA: %{y:.2f}<extra></extra>",
        ),
        row=1, col=1
    )

    if view_mode == "周_ETF轉換策略":
        for mask_k, label, sym, col_hex in [
            ("up", "提升正二 (+5%)", "triangle-up", "#4ade80"),
            ("down", "調降正二 (-5%)", "triangle-down", "#f87171"),
            ("harvest", f"{buffer_label} 收割 (+5%入倉)", "diamond", "#60a5fa"),
            ("rescue", f"賣 {buffer_label} 抄底正二", "diamond", "#facc15"),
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
            ("dca_bond", f"月存 {dca_lbl}{buffer_label}", "square", 7, "#93c5fd"),
            ("dca_boost", f"★ 加碼存 {boost_lbl}正二", "star", 13, "#f97316"),
        ]:
            m = df_events[f"{prefix}_{mask_k}"]
            fig.add_trace(go.Scatter(x=dates[m], y=df_price.loc[m, price_col], mode="markers", name=label, marker=dict(symbol=sym, size=sz, color=col_hex)), row=1, col=1)
        for yv, dash_t, col_hex in [(params["dca_bond"], "dash", "#93c5fd"), (params["dca_1x"], "dot", "#cbd5e1"), (params["dca_boost"], "dash", "#f97316")]:
            fig.add_hline(y=yv, line_dash=dash_t, line_color=col_hex, line_width=1.2, row=2, col=1)

    fig.add_trace(go.Scatter(x=dates, y=df_price[s_col], name="綜合積分 S", line=dict(color="#60a5fa", width=1.6)), row=2, col=1)

    if show_bar_row:
        min_x = dates.min() - pd.Timedelta(days=3)
        max_x = dates.max() + pd.Timedelta(days=3)
        tb = pd.DataFrame()
        if not journal_bars_df.empty and "買/賣" in journal_bars_df.columns and "日期" in journal_bars_df.columns:
            j_dt_s = pd.to_datetime(journal_bars_df["日期"])
            tb = journal_bars_df[
                journal_bars_df["買/賣"].isin(["買", "賣"])
                & (j_dt_s >= min_x)
                & (j_dt_s <= max_x)
            ].copy()

        if not tb.empty:
            tb["日期"] = pd.to_datetime(tb["日期"])
            merged_rows = []
            has_pct_cols = ("佔總資產(%)" in tb.columns) and ("有號佔比(%)" in tb.columns)
            for (g_dt, g_sym, g_side), grp in tb.groupby(["日期", "股票代號", "買/賣"], sort=True):
                tot_lots = float(grp["張數"].sum())
                tot_amt_wan = float(grp["金額(萬)"].sum())
                tot_signed_wan = float(grp["有號金額(萬)"].sum())
                tot_pct = float(grp["佔總資產(%)"].sum()) if has_pct_cols else tot_amt_wan
                tot_signed_pct = float(grp["有號佔比(%)"].sum()) if has_pct_cols else tot_signed_wan
                avg_px = float((grp["張數"] * grp["價格"]).sum() / tot_lots) if tot_lots > 0 else float(grp["價格"].mean())
                avg_roi = float((grp["金額(萬)"] * grp["報酬率(%)"]).sum() / tot_amt_wan) if tot_amt_wan > 0 else float(grp["報酬率(%)"].mean())
                note_col = "動作說明" if "動作說明" in grp.columns else ("心情指數" if "心情指數" in grp.columns else None)
                note_lbl = "動作" if note_col == "動作說明" else "心情"
                notes_uniq = []
                if note_col:
                    for m_v in grp[note_col].dropna().astype(str):
                        if m_v and m_v not in notes_uniq:
                            notes_uniq.append(m_v)
                note_txt = " / ".join(notes_uniq) if notes_uniq else "—"
                merged_rows.append({
                    "日期": g_dt, "股票代號": g_sym, "買/賣": g_side,
                    "張數": round(tot_lots, 3), "價格": round(avg_px, 2),
                    "金額(萬)": round(tot_amt_wan, 2), "有號金額(萬)": round(tot_signed_wan, 2),
                    "佔總資產(%)": round(tot_pct, 2), "有號佔比(%)": round(tot_signed_pct, 2),
                    "報酬率(%)": round(avg_roi, 2), "備註標籤": note_lbl, "備註": note_txt,
                })
            m_df = pd.DataFrame(merged_rows)
            max_abs_roi = max(15.0, min(150.0, float(m_df["報酬率(%)"].abs().max())))
            span_days = max(7, int((dates.max() - dates.min()).days))
            bar_width_ms = int(min(10.0, max(2.2, span_days * 0.011)) * 24 * 3600 * 1000)
            use_pct_y = (bar_unit_mode == "pct") and has_pct_cols

            custom_colorscale = [
                [0.0, "#059669"],
                [0.35, "#6ee7b7"],
                [0.5, "#cbd5e1"],
                [0.65, "#fca5a5"],
                [1.0, "#dc2626"],
            ]
            for idx_b, (_, b_row) in enumerate(m_df.iterrows()):
                show_cb = (idx_b == 0)
                y_plot_val = b_row["有號佔比(%)"] if use_pct_y else b_row["有號金額(萬)"]
                pct_line = f"佔總資產：{b_row['佔總資產(%)']:.2f}%｜" if has_pct_cols else ""
                hover_txt = (
                    f"<b>{b_row['日期'].strftime('%Y-%m-%d')}｜{b_row['股票代號']} ({b_row['買/賣']})</b><br>"
                    f"{pct_line}金額：{b_row['金額(萬)']:,.2f} 萬｜價格：{b_row['價格']:g}<br>"
                    f"報酬率：{b_row['報酬率(%)']:+.2f}%<br>"
                    f"{b_row['備註標籤']}：{b_row['備註']}"
                )
                fig.add_trace(
                    go.Bar(
                        x=[b_row["日期"]],
                        y=[y_plot_val],
                        width=bar_width_ms,
                        name=f"{b_row['股票代號']} ({b_row['買/賣']})",
                        showlegend=False,
                        marker=dict(
                            color=[b_row["報酬率(%)"]],
                            colorscale=custom_colorscale,
                            cmin=-max_abs_roi,
                            cmax=max_abs_roi,
                            line=dict(color="#0f172a", width=0.4),
                            showscale=show_cb,
                            colorbar=dict(
                                title="報酬率(%)",
                                len=0.25,
                                y=0.125,
                                thickness=13,
                                ticksuffix="%"
                            ) if show_cb else None,
                        ),
                        hovertemplate=hover_txt + "<extra></extra>",
                    ),
                    row=3, col=1
                )
            # 補齊無交易週次的透明時間軸錨點，確保同一時間軸游標在任意日期都能與上下圖表完全對齊
            trade_dt_set = set(pd.to_datetime(m_df["日期"]).unique())
            non_trade_dates = [d for d in dates if d not in trade_dt_set]
            if non_trade_dates:
                fig.add_trace(
                    go.Scatter(
                        x=non_trade_dates,
                        y=[0.0] * len(non_trade_dates),
                        mode="lines",
                        line=dict(color="rgba(0,0,0,0)", width=0),
                        showlegend=False,
                        hovertemplate="當週操作: 無模擬買賣<extra></extra>",
                    ),
                    row=3, col=1
                )
        else:
            fig.add_trace(
                go.Scatter(x=[dates[0], dates[-1]], y=[0.0, 0.0], mode="lines", line=dict(color="rgba(0,0,0,0)", width=0), showlegend=False, hoverinfo="skip"),
                row=3, col=1
            )
            fig.add_annotation(
                x=dates[len(dates) // 2], y=0,
                text="此顯示區間無對應模擬買賣紀錄",
                showarrow=False, font=dict(size=11, color="#94a3b8"),
                row=3, col=1
            )
        fig.add_hline(y=0, line_color="#e2e8f0", line_width=1.2, row=3, col=1)
        y3_title = "買(+)/賣(-) 佔總資產 %" if bar_unit_mode == "pct" else "買(+)/賣(-) 萬"
        fig.update_yaxes(title_text=y3_title, gridcolor="rgba(148, 163, 184, 0.12)", row=3, col=1)

    if show_ret_rows:
        twr_col = f"TWR_{prefix}"
        eq_col = f"Equity_{prefix}"
        inv_col = f"Invested_{prefix}"
        start_ts_p = dates[0]
        for s_lbl, s_df, col_hex, dash_t, is_primary in pool_return_series:
            if s_df is None or s_df.empty:
                continue
            if twr_col in s_df.columns:
                sub_s = s_df.reindex(dates).ffill().dropna(subset=[twr_col])
                if sub_s.empty:
                    continue
                base_twr = float(sub_s[twr_col].iloc[0])
                ratio = sub_s[twr_col].to_numpy() / base_twr if base_twr > 0 else np.ones(len(sub_s))
            elif eq_col in s_df.columns and inv_col in s_df.columns:
                sub_s = s_df.reindex(dates).ffill().dropna(subset=[eq_col, inv_col])
                if sub_s.empty:
                    continue
                ratio = np.where(sub_s[inv_col] > 0, sub_s[eq_col] / sub_s[inv_col], 1.0)
            else:
                continue
            cum_roi = (ratio - 1.0) * 100.0
            yrs = (sub_s.index - start_ts_p).days / 365.25
            safe_yrs = np.where(yrs >= 1.0, yrs, 1.0)
            ann_roi = np.where(yrs >= 1.0, (np.power(np.maximum(ratio, 1e-6), 1.0 / safe_yrs) - 1.0) * 100.0, np.nan)
            w_ln = 2.3 if is_primary else 1.5
            fig.add_trace(
                go.Scatter(
                    x=sub_s.index, y=cum_roi, name=s_lbl, legendgroup=f"pool_ret_{s_lbl}",
                    line=dict(color=col_hex, width=w_ln, dash=dash_t),
                    fill="tozeroy" if is_primary else None,
                    fillcolor="rgba(16, 185, 129, 0.08)" if is_primary else None,
                    hovertemplate=f"{s_lbl} 累積: %{{y:+.2f}}%<extra></extra>",
                ),
                row=4, col=1
            )
            fig.add_trace(
                go.Scatter(
                    x=sub_s.index, y=ann_roi, name=f"{s_lbl} 年化", legendgroup=f"pool_ret_{s_lbl}",
                    showlegend=False,
                    line=dict(color=col_hex, width=w_ln, dash=dash_t),
                    fill="tozeroy" if is_primary else None,
                    fillcolor="rgba(56, 189, 248, 0.08)" if is_primary else None,
                    hovertemplate=f"{s_lbl} 年化: %{{y:+.2f}}%<extra></extra>",
                ),
                row=5, col=1
            )
        fig.add_hline(y=0, line_dash="dot", line_color="rgba(148, 163, 184, 0.45)", line_width=1, row=4, col=1)
        fig.add_hline(y=0, line_dash="dot", line_color="rgba(148, 163, 184, 0.45)", line_width=1, row=5, col=1)
        fig.update_yaxes(title_text="累積 (%)", gridcolor="rgba(148, 163, 184, 0.12)", row=4, col=1)
        fig.update_yaxes(title_text="年化 (%)", gridcolor="rgba(148, 163, 184, 0.12)", row=5, col=1)

    fig_h = 1180 if (show_bar_row and show_ret_rows) else (840 if show_bar_row else 620)
    fig.update_layout(
        height=fig_h,
        barmode="relative",
        template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827",
        hovermode="x unified",
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.022 if show_ret_rows else (1.035 if show_bar_row else 1.045), xanchor="center", x=0.5, font=dict(size=10.5)),
        margin=dict(l=55, r=65 if show_bar_row else 25, t=105 if show_ret_rows else 95, b=30)
    )
    fig.update_xaxes(
        rangeslider_visible=False,
        showspikes=True,
        spikemode="across+toaxis",
        spikesnap="cursor",
        spikedash="dash",
        spikecolor="rgba(125, 211, 252, 0.85)",
        spikethickness=1.2,
    )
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

# ==========================================
# 5. 核心計算管線

if nav_page == NEWS:
    header("NRS 情緒觀測", "觀察市場對利多和利空的反應。此處的資訊不會修改回測參數。")
    b1, b2 = st.columns(2)
    btn_reload_nrs = b1.button("重讀 NRS 資料", icon=":material/refresh:", **STRETCH)
    btn_trigger_nrs = bool(active_gh_token) and b2.button("啟動 GitHub 每日更新", **STRETCH)
    if btn_trigger_nrs:
        with st.spinner("正在啟動 GitHub Actions…"):
            ok, msg = trigger_github_nrs_workflow(active_gh_token, ref="main", run_mode="daily")
        (st.success if ok else st.error)(msg)
    if btn_reload_nrs:
        fetch_nrs_target_price_series.clear()
        fetch_nrs_target_ohlc.clear()
    nrs_status, nrs_status_err, nrs_metrics_df, nrs_metrics_err, nrs_events_df, nrs_events_err = load_nrs_read_only_data()

    if nrs_status_err:
        st.error(f"讀取 `data/nrs_status.json` 失敗：{nrs_status_err}")
    if nrs_metrics_err:
        st.error(f"讀取 `data/nrs_daily_metrics.csv` 失敗：{nrs_metrics_err}")
    if nrs_events_err:
        st.error(f"讀取 `data/nrs_events.csv` 失敗：{nrs_events_err}")

    if not isinstance(nrs_status, dict):
        st.info("尚未收到 NRS 更新。請確認專案保留 data 目錄，並在 GitHub Actions 查看每日排程。")
    else:
        REGIME_ZH = {
            "WARMUP_ACCUMULATING": "⏳ 暖機累積中",
            "LOW_CONFIDENCE": "⚪ 樣本偏少",
            "MIXED_NEWS": "⚖️ 多空混雜（不計入反應）",
            "POTENTIAL_BOTTOM_DIVERGENCE": "🔵 潛在底部背離（利空鈍化）",
            "POTENTIAL_TOP_DIVERGENCE": "🔴 潛在頭部背離（利多鈍化）",
            "BOTH_SENSITIVE": "⚡ 雙向高度敏感",
            "BULL_NEWS_SENSITIVE": "📈 利多高度敏感",
            "BEAR_NEWS_SENSITIVE": "📉 利空高度敏感",
            "NORMAL_REACTION": "🟢 常態反應",
            "NO_SIGNAL": "⚪ 未形成訊號",
        }
        DOM_SIDE_ZH = {
            "POS": "利多主導",
            "NEG": "利空主導",
            "MIXED": "多空混雜",
            "NONE": "無事件",
        }
        PRICE_CONFIRM_ZH = {
            "BOTTOM_CONFIRMED": "✅ 止跌確認（候選後2日不破低且收高）",
            "TOP_CONFIRMED": "⚠️ 轉弱確認（候選後2日不過高且收低）",
            "NONE": "—",
        }
        QUALITY_ZH = {
            "WARMUP_INSUFFICIENT_HISTORY": "暖機累積期",
            "LOW_EVENT_COVERAGE": "單日事件偏少",
            "PASS": "品質通過",
        }
        TARGET_ZH = {
            "0050.TW": "🇹🇼 台股 AI 供應鏈 (0050.TW)",
            "QQQ": "🇺🇸 美國科技雲端 (QQQ)",
            "SOXX": "🌐 全球半導體核心 (SOXX)",
        }

        formal_ok = bool(nrs_status.get("formal_signal_allowed", False))
        gate_badge = "🟢 已解鎖正式觀測" if formal_ok else "🔒 暖機觀察期（正式訊號未啟用）"
        upd_str = str(nrs_status.get("updated_at_utc", "N/A"))[:19].replace("T", " ") + " UTC"
        st.caption(f"最後更新：{upd_str} ｜ 版本：`{nrs_status.get('version', 'N/A')}` ｜ 品質閘門：{gate_badge}")

        # 計算整體最高已累積有效事件天數（至少有新聞事件或 20D 反應的交易日）
        max_active_days = 0
        active_days_by_tk = {}
        if not nrs_metrics_df.empty and "ticker" in nrs_metrics_df.columns:
            for tk_k, grp_k in nrs_metrics_df.groupby("ticker"):
                ev_mask = (pd.to_numeric(grp_k.get("pos_count", pd.Series(0,index=grp_k.index)), errors="coerce").fillna(0) +
                           pd.to_numeric(grp_k.get("neg_count", pd.Series(0,index=grp_k.index)), errors="coerce").fillna(0)) > 0
                cnt_d = int(ev_mask.sum())
                active_days_by_tk[str(tk_k)] = cnt_d
                max_active_days = max(max_active_days, cnt_d)

        render_metrics([
            ("累計不重複 AI 事件", f"{int(nrs_status.get('total_unique_events', 0)):,} 筆", "每日去重累積"),
            ("已完成 5D CAR 紀錄", f"{int(nrs_status.get('completed_5d_car_records', 0)):,} 筆", "滿 5 個交易日回填"),
            ("有效樣本天數（最高標的）", f"{max_active_days} 日", "已達 60 日正式檢驗門檻" if max_active_days >= 60 else f"距 60 日正式檢驗還差 {60 - max_active_days} 日", "off"),
            ("正式訊號閘門", "已啟用" if formal_ok else "鎖定中 (False)", "不干擾 v1 主策略", "off"),
        ])

        latest_list = [item for item in (nrs_status.get("latest_ticker_metrics") or []) if isinstance(item,dict)]
        extreme_alerts = [
            f"{it.get('ticker')}（{REGIME_ZH.get(it.get('regime_state'), it.get('regime_state'))}）"
            for it in latest_list
            if it.get("regime_state") in ("POTENTIAL_BOTTOM_DIVERGENCE", "POTENTIAL_TOP_DIVERGENCE")
        ]
        if not latest_list:
            st.info("尚未收到逐檔情緒數據。請確認最近一次 NRS 更新。")
        elif extreme_alerts:
            st.warning(f"🚨 **極端情緒背離過濾器觸發**：{'、'.join(extreme_alerts)}（僅供輔助判讀，不直接改動 v1 紀律）。")
        else:
            st.success("🧘 **極端情緒過濾器：無異常訊號** — 每日新聞多屬短線噪音，無需因新聞標題改變長期配置。")

        # --- 1. 三張「投資人白話體感卡」（一秒看懂目前情緒與操作心法） ---
        def _interpret_nrs_plain(nrs_p, nrs_n, reg_raw, is_pullback=True, is_stalling=True):
            """將 NRS+ / NRS- 數值結合價格位階濾網，翻譯成一般投資人 3 秒看懂的白話標籤與操作提醒"""
            p_val = None if (nrs_p is None or (isinstance(nrs_p, float) and np.isnan(nrs_p))) else float(nrs_p)
            n_val = None if (nrs_n is None or (isinstance(nrs_n, float) and np.isnan(nrs_n))) else float(nrs_n)

            if reg_raw == "POTENTIAL_BOTTOM_DIVERGENCE" and is_pullback:
                return "info", "🔵 利空不跌（潛在底部）", "股價處於修正段且壞消息砸不下去，留意止跌築底與分批機會。"
            if reg_raw == "POTENTIAL_TOP_DIVERGENCE" and is_stalling:
                return "error", "🔴 利多不漲（潛在高檔鈍化）", "好消息推不動股價且動能轉弱，提防高檔震盪或拉回風險。"
            if n_val is not None and n_val >= 1.0:
                return "warning", "😰 恐慌脆弱（利空殺傷力強）", "市場對壞消息極度敏感、容易急殺，短線別急著猜底接刀。"
            if p_val is not None and p_val <= -1.0 and is_stalling:
                return "warning", "⚠️ 利多不漲（反彈動能偏弱）", "好消息無法有效推升股價且短線滯漲，提防反彈遇壓回測。"
            if n_val is not None and n_val <= -1.0:
                if is_pullback:
                    return "info", "🧊 利空漸鈍化（跌勢趨緩）", "修正段中壞消息殺傷力減弱，可持續觀察是否不再破低。"
                else:
                    return "success", "🔥 多頭強勢（無視利空）", "股價站穩 20 日均線之上強勢消化壞消息，屬多頭格局非底部背離。"
            if p_val is not None and p_val >= 1.0:
                return "success", "🚀 買盤強勢（利多帶動上攻）", "市場對好消息反應積極，順勢抱牢原有部位即可。"
            if p_val is None and n_val is None:
                return "info", "⏳ 暖機累積中", "有效事件樣本累積中，暫不作為判讀依據。"
            return "success", "🟢 情緒常態（無極端背離）", "市場對消息反應正常，照原有紀律持有即可、不必過度盯盤。"

        def _fmt_plain_tag(val, is_pos_side: bool) -> str:
            if val is None or pd.isna(val):
                return "資料累積中"
            v = float(val)
            if is_pos_side:
                if v >= 1.0:
                    return f"{v:+.2f}σ（🚀 買盤積極）"
                if v <= -1.0:
                    return f"{v:+.2f}σ（⚠️ 利多不漲）"
                return f"{v:+.2f}σ（正常）"
            else:
                if v >= 1.0:
                    return f"{v:+.2f}σ（😰 恐慌易跌）"
                if v <= -1.0:
                    return f"{v:+.2f}σ（🧊 利空不跌）"
                return f"{v:+.2f}σ（正常）"

        if latest_list:
            st.subheader("📡 核心標的即時情緒體感卡")
            has_uncalibrated_pz_nz = False

            # 先取得各標的「最近一個非空 NRS+ / NRS-」供白話判讀，避免單日斷線就顯示空白
            last_valid_nrs_by_tk = {}
            if not nrs_metrics_df.empty and "ticker" in nrs_metrics_df.columns:
                tmp_m = nrs_metrics_df.copy()
                tmp_m["as_of_date"] = pd.to_datetime(tmp_m["as_of_date"])
                tmp_m = tmp_m.sort_values("as_of_date")
                for tk_k, grp_k in tmp_m.groupby("ticker"):
                    vp = pd.to_numeric(grp_k.get("nrs_pos"), errors="coerce").dropna()
                    vn = pd.to_numeric(grp_k.get("nrs_neg"), errors="coerce").dropna()
                    last_valid_nrs_by_tk[str(tk_k)] = (
                        float(vp.iloc[-1]) if not vp.empty else None,
                        float(vn.iloc[-1]) if not vn.empty else None,
                    )

            def _render_nrs_card(container, item) -> bool:
                tk = str(item.get("ticker", ""))
                dt_s = str(item.get("as_of_date", ""))
                pos_c = int(item.get("pos_count", 0) or 0)
                neg_c = int(item.get("neg_count", 0) or 0)
                reg_raw = str(item.get("regime_state", ""))
                nrs_p = item.get("nrs_pos")
                nrs_n = item.get("nrs_neg")
                pz_v = item.get("pz")
                nz_v = item.get("nz")
                px_conf = str(item.get("price_confirm") or "NONE")

                # 若當日單側暫無值，引用最近有效值作為體感參考
                ref_p, ref_n = last_valid_nrs_by_tk.get(tk, (None, None))
                disp_p = nrs_p if nrs_p is not None else ref_p
                disp_n = nrs_n if nrs_n is not None else ref_n

                lvl, plain_badge, plain_tip = _interpret_nrs_plain(disp_p, disp_n, reg_raw)

                is_uncal = bool(
                    (pz_v is not None and abs(float(pz_v)) > 3.6)
                    or (nz_v is not None and abs(float(nz_v)) > 3.6)
                )

                act_d = active_days_by_tk.get(tk, 0)
                prog_ratio = min(1.0, max(0.0, act_d / 15.0))

                with container.container(border=True):
                    st.markdown(f"**{TARGET_ZH.get(tk, tk)}**")
                    getattr(st, lvl)(f"**{plain_badge}**\n\n{plain_tip}")
                    st.markdown(f"• 好消息推升力：`{_fmt_plain_tag(disp_p, True)}`")
                    st.markdown(f"• 壞消息殺傷力：`{_fmt_plain_tag(disp_n, False)}`")
                    if act_d < 15:
                        st.progress(prog_ratio, text=f"暖機進度：{act_d} / 15 日")
                    else:
                        conf_txt = f" ｜ 2日確認：`{PRICE_CONFIRM_ZH.get(px_conf, px_conf)}`" if px_conf != "NONE" else ""
                        st.caption(f"基準日：{dt_s} ｜ 當日新聞：`+{pos_c} / -{neg_c}`{conf_txt}")
                return is_uncal

            if is_mobile:
                for it in latest_list:
                    if _render_nrs_card(st, it):
                        has_uncalibrated_pz_nz = True
            else:
                card_cols = st.columns(len(latest_list))
                for col_i, it in zip(card_cols, latest_list):
                    if _render_nrs_card(col_i, it):
                        has_uncalibrated_pz_nz = True

            if has_uncalibrated_pz_nz:
                st.info("ℹ️ 偵測到部分舊版歷史資料的 `PZ / NZ` 超過 `±3.5σ`（初期稀疏樣本所致）。更新新版 `nrs_daily_job.py` 並跑過一次每日排程後，系統將自動以 `log1p` 校正並覆寫歷史數值。")

        # --- 2. 投資人直覺版：股價 vs 市場消息反應圖（含上圖事件標記 + 白話區間帶） ---
        if not nrs_metrics_df.empty and "as_of_date" in nrs_metrics_df.columns and "ticker" in nrs_metrics_df.columns:
            st.divider()
            st.subheader("📈 股價走勢 vs 市場對新聞的真實反應")
            avail_tks = sorted(nrs_metrics_df["ticker"].dropna().unique().tolist())

            nrs_range_choices = ["全部 (2025起)", "近 1 年", "近半年", "近 3 個月"]
            nrs_freq_choices = ["日線", "週線"]
            if is_mobile:
                sel_div_tk = st.radio("選擇檢視標的：", avail_tks, horizontal=True, key="nrs_div_chart_ticker")
                mc_r, mc_f = st.columns([1.4, 1.0])
                with mc_r:
                    nrs_range_opt = st.selectbox("📅 顯示時間區間", nrs_range_choices, index=0, key="nrs_div_range")
                with mc_f:
                    nrs_freq_opt = st.radio("⏱️ K線週期：", nrs_freq_choices, horizontal=True, key="nrs_div_freq")
                show_price_tags = st.checkbox("✨ 在股價圖上標示情緒點（恐慌／利多不漲／利空不跌）", value=True, key="nrs_show_price_tags")
                use_price_gate = st.checkbox("🛡️ 啟用價格位階濾網（過濾高檔假底部／主升段雜訊）", value=True, key="nrs_use_price_gate")
            else:
                ct1, ct2, ct3, ct4 = st.columns([0.90, 1.35, 0.70, 1.45])
                with ct1:
                    sel_div_tk = st.radio("選擇檢視標的：", avail_tks, horizontal=True, key="nrs_div_chart_ticker")
                with ct2:
                    nrs_range_opt = st.radio("顯示區間：", nrs_range_choices, horizontal=True, key="nrs_div_range")
                with ct3:
                    nrs_freq_opt = st.radio("圖表週期：", nrs_freq_choices, horizontal=True, key="nrs_div_freq")
                with ct4:
                    show_price_tags = st.checkbox("✨ 股價圖標記關鍵情緒點", value=True, key="nrs_show_price_tags")
                    use_price_gate = st.checkbox("🛡️ 價格位階濾網（清高檔假底／主升段雜訊）", value=True, key="nrs_use_price_gate")

            tk_df = nrs_metrics_df[nrs_metrics_df["ticker"] == sel_div_tk].copy()
            tk_df["as_of_date"] = pd.to_datetime(tk_df["as_of_date"])
            tk_df = tk_df.sort_values("as_of_date").reset_index(drop=True)

            if not tk_df.empty:
                max_nrs_dt = tk_df["as_of_date"].max()
                if nrs_range_opt == "近 1 年":
                    tk_df = tk_df[tk_df["as_of_date"] >= (max_nrs_dt - pd.DateOffset(months=12))].reset_index(drop=True)
                elif nrs_range_opt == "近半年":
                    tk_df = tk_df[tk_df["as_of_date"] >= (max_nrs_dt - pd.DateOffset(months=6))].reset_index(drop=True)
                elif nrs_range_opt == "近 3 個月":
                    tk_df = tk_df[tk_df["as_of_date"] >= (max_nrs_dt - pd.DateOffset(months=3))].reset_index(drop=True)

            min_vis_dt = tk_df["as_of_date"].min()
            # 往前多抓 45 天股價以計算無缺口之 20D 均線、20D 報酬、5D 報酬與 20D 新高
            fetch_start_str = (min_vis_dt - pd.Timedelta(days=45)).strftime("%Y-%m-%d")
            end_d_str = tk_df["as_of_date"].max().strftime("%Y-%m-%d")
            px_full = fetch_nrs_target_price_series(sel_div_tk, fetch_start_str, end_d_str)
            px_series_daily = px_full.loc[px_full.index >= min_vis_dt] if not px_full.empty else px_full

            # 若選擇「週線」，將股價與 NRS 指標同步重取樣為週五收盤（W-FRI）
            is_weekly_nrs = (nrs_freq_opt == "週線")
            if is_weekly_nrs and not tk_df.empty:
                px_series = px_series_daily.resample("W-FRI").last().dropna() if not px_series_daily.empty else px_series_daily

                def _last_valid(ser):
                    s_clean = pd.to_numeric(ser, errors="coerce").dropna()
                    return float(s_clean.iloc[-1]) if not s_clean.empty else np.nan

                def _last_str(ser):
                    s_clean = ser.dropna()
                    return str(s_clean.iloc[-1]) if not s_clean.empty else ""

                tk_idx_df = tk_df.set_index("as_of_date")
                agg_dict = {
                    "nrs_pos": _last_valid,
                    "nrs_neg": _last_valid,
                }
                if "pos_weight_sum" in tk_idx_df.columns:
                    agg_dict["pos_weight_sum"] = "sum"
                if "neg_weight_sum" in tk_idx_df.columns:
                    agg_dict["neg_weight_sum"] = "sum"
                if "regime_state" in tk_idx_df.columns:
                    agg_dict["regime_state"] = _last_str

                tk_df = tk_idx_df.resample("W-FRI").agg(agg_dict).reset_index()
                if not px_series.empty:
                    # 僅保留有對應週線收盤價的週次，避免尾部空週
                    tk_df = tk_df[tk_df["as_of_date"] <= px_series.index.max()].reset_index(drop=True)
            else:
                px_series = px_series_daily

            # 計算兩道純價格位階濾網（低位修正 / 動能滯漲）並對齊 tk_df.index
            if not px_full.empty:
                ma20_full = px_full.rolling(20, min_periods=10).mean()
                ret20_full = px_full.pct_change(20)
                ret5_full = px_full.pct_change(5)
                high20_full = px_full.rolling(20, min_periods=10).max()

                # 週線模式下標記點直接貼齊週線收盤價，避免與白線產生垂直偏移
                px_ref_for_plot = px_series if (is_weekly_nrs and not px_series.empty) else px_full
                px_aligned = pd.Series(px_ref_for_plot.reindex(tk_df["as_of_date"], method="ffill").to_numpy(), index=tk_df.index)
                ma20_aligned = pd.Series(ma20_full.reindex(tk_df["as_of_date"], method="ffill").to_numpy(), index=tk_df.index)
                ret20_aligned = pd.Series(ret20_full.reindex(tk_df["as_of_date"], method="ffill").to_numpy(), index=tk_df.index)
                ret5_aligned = pd.Series(ret5_full.reindex(tk_df["as_of_date"], method="ffill").to_numpy(), index=tk_df.index)
                high20_aligned = pd.Series(high20_full.reindex(tk_df["as_of_date"], method="ffill").to_numpy(), index=tk_df.index)

                # 濾網 1（潛在底部）：股價處於修正段（低於 20日均線 或 近20日報酬 < 0）
                is_pullback_s = ((px_aligned < ma20_aligned) | (ret20_aligned < 0.0)).fillna(False)
                # 濾網 2（利多不漲）：動能確實轉弱（近5日報酬 <= +1% 且 未處於20日新高附近）
                is_stalling_s = ((ret5_aligned <= 0.01) & (px_aligned < high20_aligned * 0.995)).fillna(False)
            else:
                px_aligned = pd.Series(np.nan, index=tk_df.index)
                is_pullback_s = pd.Series(True, index=tk_df.index)
                is_stalling_s = pd.Series(True, index=tk_df.index)

            s_pos_nrs = pd.to_numeric(tk_df["nrs_pos"], errors="coerce")
            s_neg_nrs = pd.to_numeric(tk_df["nrs_neg"], errors="coerce")
            valid_nrs_pts = int(s_pos_nrs.notna().sum() + s_neg_nrs.notna().sum())

            # 圖表正上方的「一句話白話即時判讀」（同步套用最新一日的價格位階濾網）
            vp_all = s_pos_nrs.dropna()
            vn_all = s_neg_nrs.dropna()
            latest_p_val = float(vp_all.iloc[-1]) if not vp_all.empty else None
            latest_n_val = float(vn_all.iloc[-1]) if not vn_all.empty else None
            latest_reg_tk = str(tk_df["regime_state"].iloc[-1]) if "regime_state" in tk_df.columns and not tk_df.empty else ""
            latest_pullback = bool(is_pullback_s.iloc[-1]) if (use_price_gate and not is_pullback_s.empty) else True
            latest_stalling = bool(is_stalling_s.iloc[-1]) if (use_price_gate and not is_stalling_s.empty) else True
            b_lvl, b_badge, b_tip = _interpret_nrs_plain(
                latest_p_val, latest_n_val, latest_reg_tk,
                is_pullback=latest_pullback, is_stalling=latest_stalling,
            )
            getattr(st, b_lvl)(f"**💡 {sel_div_tk} 一句話白話解讀：{b_badge}** — {b_tip}")

            pos_w_s = pd.to_numeric(tk_df["pos_weight_sum"], errors="coerce").fillna(0.0) if "pos_weight_sum" in tk_df.columns else pd.Series(0.0, index=tk_df.index)
            neg_w_s = pd.to_numeric(tk_df["neg_weight_sum"], errors="coerce").fillna(0.0) if "neg_weight_sum" in tk_df.columns else pd.Series(0.0, index=tk_df.index)
            bar_x = tk_df["as_of_date"]
            used_events_fallback = False

            if (pos_w_s.abs().sum() + neg_w_s.abs().sum()) == 0 and not nrs_events_df.empty and "ticker" in nrs_events_df.columns:
                ev_sub = nrs_events_df[nrs_events_df["ticker"] == sel_div_tk].copy()
                if not ev_sub.empty:
                    dt_col = "t0_date" if ("t0_date" in ev_sub.columns and ev_sub["t0_date"].notna().any()) else "published_utc"
                    ev_sub["_dt"] = pd.to_datetime(ev_sub[dt_col], errors="coerce", utc=True).dt.tz_localize(None).dt.normalize()
                    ev_sub["_dir"] = pd.to_numeric(ev_sub.get("direction", 0), errors="coerce").fillna(0)
                    ev_sub["_w"] = pd.to_numeric(ev_sub.get("weight", 0), errors="coerce").fillna(0.0)
                    ev_sub = ev_sub.dropna(subset=["_dt"])
                    if not ev_sub.empty:
                        all_ev_dates = sorted(set(ev_sub["_dt"]).union(set(tk_df["as_of_date"])))
                        bar_x = pd.Series(all_ev_dates)
                        pos_w_s = ev_sub[ev_sub["_dir"] > 0].groupby("_dt")["_w"].sum().reindex(all_ev_dates, fill_value=0.0).reset_index(drop=True)
                        neg_w_s = ev_sub[ev_sub["_dir"] < 0].groupby("_dt")["_w"].sum().reindex(all_ev_dates, fill_value=0.0).reset_index(drop=True)
                        used_events_fallback = True

            nonzero_bar_days = int(((pos_w_s > 0) | (neg_w_s > 0)).sum())
            freq_zh = "每週" if is_weekly_nrs else "每日"

            if valid_nrs_pts >= 1:
                bot_title = f"市場對新聞的反應強度（{nrs_freq_opt}｜紅線＝好消息推升力｜綠線＝壞消息殺傷力）"
            else:
                bot_title = f"{sel_div_tk} — 暖機期{freq_zh}利多／利空事件權重流（滿 15 有效日後自動切換）"

            fig_div_nrs = make_subplots(
                rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.11,
                row_heights=[0.54, 0.46],
                subplot_titles=(f"{TARGET_ZH.get(sel_div_tk, sel_div_tk)} — {freq_zh}收盤價", bot_title)
            )

            filtered_pos_noise = 0
            filtered_neg_noise = 0
            if not px_series.empty:
                fig_div_nrs.add_trace(
                    go.Scatter(
                        x=px_series.index, y=px_series.values,
                        name=f"{sel_div_tk} 收盤價", mode="lines",
                        line=dict(color="#f8fafc", width=2.2),
                        hovertemplate="收盤價: %{y:.2f}<extra></extra>"
                    ),
                    row=1, col=1
                )

                filtered_pos_noise = 0
                filtered_neg_noise = 0
                # 直接在股價圖上疊加「投資人一看就懂」的情緒關鍵點位（含價格位階濾網）
                if valid_nrs_pts >= 1 and show_price_tags:
                    valid_px = px_aligned.notna()
                    # 1. 恐慌殺盤（綠線 >= +1.0σ：壞消息殺傷力強）
                    m_panic = (s_neg_nrs >= 1.0).fillna(False) & valid_px
                    if m_panic.any():
                        fig_div_nrs.add_trace(
                            go.Scatter(
                                x=tk_df.loc[m_panic, "as_of_date"],
                                y=px_aligned.loc[m_panic],
                                mode="markers",
                                name="😰 恐慌脆弱（利空易重挫）",
                                marker=dict(symbol="x", size=8, color="#facc15", line=dict(width=1.2)),
                                hovertemplate="😰 恐慌脆弱區（壞消息殺傷力強）<br>收盤價: %{y:.2f}<extra></extra>",
                            ),
                            row=1, col=1
                        )
                    # 2. 利多不漲（紅線 <= -1.0σ，啟用濾網時須同時符合動能滯漲）
                    raw_pos_dull = (s_pos_nrs <= -1.0).fillna(False) & valid_px
                    m_pos_dull = (raw_pos_dull & is_stalling_s) if use_price_gate else raw_pos_dull
                    filtered_pos_noise = int(raw_pos_dull.sum() - m_pos_dull.sum())
                    if m_pos_dull.any():
                        fig_div_nrs.add_trace(
                            go.Scatter(
                                x=tk_df.loc[m_pos_dull, "as_of_date"],
                                y=px_aligned.loc[m_pos_dull],
                                mode="markers",
                                name="⚠️ 利多不漲（滯漲警訊）",
                                marker=dict(symbol="triangle-down", size=9, color="#fb7185", line=dict(color="#ffffff", width=0.5)),
                                hovertemplate="⚠️ 利多不漲（好消息推不動且短線滯漲）<br>收盤價: %{y:.2f}<extra></extra>",
                            ),
                            row=1, col=1
                        )
                    # 3. 利空不跌（綠線 <= -1.0σ，啟用濾網時須同時處於低位修正段）
                    raw_neg_dull = (s_neg_nrs <= -1.0).fillna(False) & valid_px
                    m_neg_dull = (raw_neg_dull & is_pullback_s) if use_price_gate else raw_neg_dull
                    filtered_neg_noise = int(raw_neg_dull.sum() - m_neg_dull.sum())
                    if m_neg_dull.any():
                        fig_div_nrs.add_trace(
                            go.Scatter(
                                x=tk_df.loc[m_neg_dull, "as_of_date"],
                                y=px_aligned.loc[m_neg_dull],
                                mode="markers",
                                name="🔵 利空不跌（低檔潛在底部）",
                                marker=dict(symbol="triangle-up", size=10, color="#38bdf8", line=dict(color="#ffffff", width=0.6)),
                                hovertemplate="🔵 利空不跌（修正段壞消息鈍化）<br>收盤價: %{y:.2f}<extra></extra>",
                            ),
                            row=1, col=1
                        )

            if valid_nrs_pts >= 1:
                # 清楚的白話背景區間帶：上方高敏感區（橘紅淡底）、下方鈍化麻木區（藍淡底）
                fig_div_nrs.add_hrect(
                    y0=1.0, y1=3.5, fillcolor="rgba(251, 146, 60, 0.10)", line_width=0,
                    annotation_text="🔥 高敏感區（紅=追價強 / 綠=恐慌殺）",
                    annotation_position="top right",
                    annotation_font=dict(size=10, color="#fdba74"),
                    row=2, col=1
                )
                fig_div_nrs.add_hrect(
                    y0=-3.5, y1=-1.0, fillcolor="rgba(56, 189, 248, 0.12)", line_width=0,
                    annotation_text="🧊 鈍化麻木區（紅=利多不漲 / 綠=利空不跌）",
                    annotation_position="bottom right",
                    annotation_font=dict(size=10, color="#7dd3fc"),
                    row=2, col=1
                )
                fig_div_nrs.add_hline(y=1.0, line_dash="dot", line_color="#fb923c", line_width=1.1, row=2, col=1)
                fig_div_nrs.add_hline(y=-1.0, line_dash="dash", line_color="#38bdf8", line_width=1.2, row=2, col=1)
                fig_div_nrs.add_hline(y=0.0, line_color="rgba(148,163,184,0.45)", line_width=1.0, row=2, col=1)

                pos_hover_lbls = [_fmt_plain_tag(v, True) for v in s_pos_nrs]
                neg_hover_lbls = [_fmt_plain_tag(v, False) for v in s_neg_nrs]

                fig_div_nrs.add_trace(
                    go.Scatter(
                        x=tk_df["as_of_date"], y=s_pos_nrs,
                        mode="lines+markers", marker=dict(size=6),
                        name="📈 好消息推升力 (NRS+)",
                        line=dict(color="#f87171", width=2.2),
                        customdata=pos_hover_lbls,
                        hovertemplate="好消息推升力: %{customdata}<extra></extra>",
                    ),
                    row=2, col=1
                )
                fig_div_nrs.add_trace(
                    go.Scatter(
                        x=tk_df["as_of_date"], y=s_neg_nrs,
                        mode="lines+markers", marker=dict(size=6),
                        name="📉 壞消息殺傷力 (NRS-)",
                        line=dict(color="#34d399", width=2.2, dash="dash"),
                        customdata=neg_hover_lbls,
                        hovertemplate="壞消息殺傷力: %{customdata}<extra></extra>",
                    ),
                    row=2, col=1
                )
                fig_div_nrs.update_yaxes(
                    title_text="反應強度",
                    range=[-3.6, 3.6],
                    tickvals=[-2, -1, 0, 1, 2],
                    ticktext=["-2 (極鈍化)", "-1 (鈍化)", "0 (正常)", "+1 (敏感)", "+2 (極敏感)"],
                    gridcolor="rgba(148, 163, 184, 0.12)",
                    row=2, col=1
                )
            else:
                fig_div_nrs.add_trace(
                    go.Bar(x=bar_x, y=pos_w_s, name="利多事件權重 (+)", marker_color="#f87171"),
                    row=2, col=1
                )
                fig_div_nrs.add_trace(
                    go.Bar(x=bar_x, y=-neg_w_s, name="利空事件權重 (-)", marker_color="#34d399"),
                    row=2, col=1
                )
                fig_div_nrs.add_hline(y=0.0, line_color="#e2e8f0", line_width=1.0, row=2, col=1)
                fig_div_nrs.update_yaxes(title_text="事件權重 (+多 / -空)", gridcolor="rgba(148, 163, 184, 0.12)", row=2, col=1)

            fig_div_nrs.update_layout(
                height=580, barmode="relative", hovermode="x unified",
                template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827",
                legend=dict(orientation="h", yanchor="bottom", y=1.07, xanchor="center", x=0.5, font=dict(size=11)),
                margin=dict(l=85, r=25, t=95, b=35)
            )
            fig_div_nrs.update_yaxes(title_text="收盤價", gridcolor="rgba(148, 163, 184, 0.12)", row=1, col=1)
            show_chart(fig_div_nrs, mobile_height=480)

            # 3 格精簡圖例口訣，讓一般投資人 10 秒學會判讀
            if is_mobile:
                st.caption("📖 **3 秒看懂口訣**：⚠️ 紅線進藍區＝利多不漲（提防拉回）｜😰 綠線破橘線＝恐慌殺盤（別急接刀）｜🔵 綠線進藍區＝利空不跌（留意底部）")
            else:
                g1, g2, g3 = st.columns(3)
                g1.warning("**⚠️ 紅線掉進藍區（利多不漲）**\n\n好消息推不動股價，反彈偏弱或高檔鈍化。")
                g2.error("**😰 綠線衝破橘線（恐慌脆弱）**\n\n市場對壞消息極度敏感，容易急殺、勿急接刀。")
                g3.info("**🔵 綠線掉進藍區（利空不跌）**\n\n壞消息滿天飛卻砸不下去，留意潛在底部背離。")

            fb_note = "（已自動由 `nrs_events.csv` 補齊顯示）" if used_events_fallback else ""
            gate_note = (
                f" ｜ 🛡️ 位階濾網已清掉 **{filtered_neg_noise} 個**高檔假底部、**{filtered_pos_noise} 個**主升段雜訊點"
                if (use_price_gate and show_price_tags and valid_nrs_pts >= 1)
                else ""
            )
            unit_zh = "週" if is_weekly_nrs else "天"
            st.caption(f"🔎 {sel_div_tk} 資料統計（{nrs_freq_opt}）：有效事件 **{nonzero_bar_days} {unit_zh}**｜已產出反應點數 **{valid_nrs_pts} 點**{fb_note}{gate_note}。")

            # --- 3. 將 16 欄原始歷史表中文化並收進摺疊面板 ---
            st.divider()
            with st.expander(f"📋 展開每日 NRS 指標歷史表（中文化明細｜預設收合｜共 {len(nrs_metrics_df)} 筆）", expanded=False):
                sel_tbl_tk = st.selectbox("篩選標的：", ["全部"] + avail_tks, key="nrs_obs_ticker_sel")
                m_show = nrs_metrics_df.copy() if sel_tbl_tk == "全部" else nrs_metrics_df[nrs_metrics_df["ticker"] == sel_tbl_tk].copy()
                if "regime_state" in m_show.columns:
                    m_show["regime_state"] = m_show["regime_state"].map(lambda x: REGIME_ZH.get(str(x), str(x)))
                if "data_quality" in m_show.columns:
                    m_show["data_quality"] = m_show["data_quality"].map(lambda x: QUALITY_ZH.get(str(x), str(x)))
                if "dominant_side" in m_show.columns:
                    m_show["dominant_side"] = m_show["dominant_side"].map(lambda x: DOM_SIDE_ZH.get(str(x), str(x)))
                if "price_confirm" in m_show.columns:
                    m_show["price_confirm"] = m_show["price_confirm"].map(lambda x: PRICE_CONFIRM_ZH.get(str(x), str(x)))
                zh_col_map = {
                    "as_of_date": "基準日",
                    "ticker": "標的",
                    "pos_count": "利多數",
                    "neg_count": "利空數",
                    "pos_weight_sum": "利多權重",
                    "neg_weight_sum": "利空權重",
                    "dominance_d": "方向主導D",
                    "dominant_side": "主導方向",
                    "nrs_pos": "NRS+ (利多敏感)",
                    "nrs_neg": "NRS- (利空敏感)",
                    "pz": "PZ 利多強度",
                    "nz": "NZ 利空強度",
                    "bottom_score": "純價位結構(底)",
                    "top_score": "純價位結構(頂)",
                    "price_confirm": "2日價格確認",
                    "regime_state": "市場狀態",
                    "data_quality": "資料品質",
                }
                keep_cols = [c for c in zh_col_map.keys() if c in m_show.columns]
                st.dataframe(m_show[keep_cols].rename(columns=zh_col_map).head(360), **STRETCH, hide_index=True)

        if not nrs_events_df.empty:
            with st.expander(f"🗞️ 展開原始新聞事件明細（噪音區，預設收合｜共 {len(nrs_events_df)} 筆）", expanded=False):
                st.caption("🧘 納瓦爾提醒：每日新聞多半只會製造焦慮；除非系統觸發極端情緒背離，否則不建議頻繁閱讀短線新聞。")
                st.dataframe(nrs_events_df.head(100), **STRETCH, hide_index=True)
    st.stop()

def refresh_prices():
    # 清除報價資料快取，不重新載入本機財務檔，也不觸發遠端工作流程。
    for fn in (fetch_and_prepare_data, fetch_holding_market_info, fetch_nrs_target_price_series,
               fetch_nrs_target_ohlc, fetch_custom_buffer_weekly, fetch_journal_close_prices):
        fn.clear()
    state.pop("journal_cache", None)
    state.pop("ai_last_result", None)
    state.pop("journal_ai_review", None)


def retirement_schedule(settings, living, cash, rent, timeline, dividends):
    """由本月起逐月結算，保留盈餘，計算不動用六個月預備金時的最高缺口。"""
    expense = settings["expense"] or living
    frame = timeline.head(12).copy()
    frame["生活費"] = expense
    frame["年金與租金"] = settings["pension"] + rent * settings["rent_pct"] / 100
    frame["估計配息"] = [dividends[dt.month - 1] * settings["div_pct"] / 100 for dt in frame.index]
    frame["月結餘"] = frame["年金與租金"] + frame["估計配息"] - expense - frame["總月付金"]
    floor = float(frame["總月付金"].iloc[:6].sum()) + expense * 6
    frame["可用現金餘額"] = cash - floor + frame["月結餘"].cumsum()
    frame["尚需備妥"] = (-frame["可用現金餘額"]).clip(lower=0)
    frame.index = frame.index.strftime("%Y-%m")
    frame.index.name = "月份"
    return frame, floor


def save_plan_changes(**changes):
    updated = {**cfg, "plan": read_plan({**plan, **changes})}
    save_finance_config(updated)
    state.edit_rev += 1
    state.saved_note = "已套用計畫。離開前可下載 JSON，一併保留計畫、持股與日誌。"
    st.rerun()


def plan_tiles(entries):
    cards = []
    for label, value, detail, tone in entries:
        cards.append(f'<div class="ff-tile"><div class="ff-khead">{escape(label)}</div>'
                     f'<div class="ff-value" style="color:var(--{tone})">{escape(value)}</div>'
                     f'<div class="ff-small">{escape(detail)}</div></div>')
    html('<div class="ff-grid">' + "".join(cards) + '</div>')


def retirement_summary(settings, schedule, cash, dividends):
    frame, reserve = retirement_schedule(settings, cfg["living_expense"], cash, cfg["rent_monthly"], schedule, dividends)
    need = max(0.0, reserve - cash, float(frame["尚需備妥"].max()))
    return frame, reserve, need


def render_retirement(settings, schedule, cash, dividends, offline=False):
    plan, tier0_cash_wan = settings, cash
    retire_df, retire_floor, retire_need = retirement_summary(plan, schedule, cash, dividends)
    topbar(f"停薪情境 · {retire_df.index[0]} 至 {retire_df.index[-1]} · 新台幣萬元")
    if not cfg["use_real_holdings"]:
        st.info("請先切換到個人持股模式。退休試算不使用回測期末資產。")
        return
    if offline:
        st.warning("行情或持股報價未齊。暫不計入配息，不顯示資產估值。仍可調整退休設定與下載逐月收支。")
    if plan["drawdown"]:
        st.info("提領模式已開啟。暫停新月存與增加正二部位。總覽的實際收支仍依原財務資料計算。")
    with st.expander("調整退休收支與提領模式", expanded=not bool(plan["expense"] or cfg["living_expense"])):
        with st.form(f"retire_form_{state.edit_rev}"):
            a, b = st.columns(2)
            living = a.number_input("退休月生活費（萬）", 0., 100., plan["expense"], .1,
                                    help="填 0 表示跟隨目前生活費。請勿重複加入貸款。",
                                    key=f"ret_expense_{state.edit_rev}")
            pension = b.number_input("每月年金等固定收入（萬）", 0., 200., plan["pension"], .1,
                                     help="不含薪資、租金及 ETF 配息。", key=f"ret_income_{state.edit_rev}")
            a, b = st.columns(2)
            rent_pct = a.slider("採計淨租金（%）", 0, 100, plan["rent_pct"], key=f"ret_rent_{state.edit_rev}")
            div_pct = b.slider("採計預估配息（%）", 0, 100, plan["div_pct"], key=f"ret_div_{state.edit_rev}")
            drawdown = st.checkbox("進入提領模式，暫停月存與增加正二部位", plan["drawdown"], key=f"ret_mode_{state.edit_rev}")
            st.caption("試算時不計薪資。若已退休，請另將財務資料裡的薪資改為實際金額。")
            if st.form_submit_button("套用退休設定", type="primary"):
                save_plan_changes(expense=living, pension=pension, rent_pct=rent_pct, div_pct=div_pct, drawdown=drawdown)
    if not (plan["expense"] or cfg["living_expense"]):
        st.info("請先設定退休生活費或目前生活費。")
        return
    if not offline and mr_missing:
        st.warning(mr_note + " 下方僅列正常還款現金流，未含可能的追繳或提前還本。")
    expense = plan["expense"] or cfg["living_expense"]
    net = float(retire_df["月結餘"].sum())
    months = retire_df.index[retire_df["尚需備妥"] > .00001]
    short = tier0_cash_wan + .00001 < retire_floor
    first_gap = "目前" if short else months[0] if len(months) else "未出現"
    cash_above = tier0_cash_wan - retire_floor
    html(f'<div class="ff-head">如果這個月起沒有薪資<span class="ff-small">生活費 {expense:,.2f} 萬／月 · 租金採計 {plan["rent_pct"]}% · 配息採計 {0 if offline else plan["div_pct"]}%</span></div>')
    plan_tiles([
        ("全年收支結餘", f"{net:+,.2f}", "含逐月還款，不計入薪資", "urgent" if net < 0 else "accent"),
        ("預留後活存", f"{cash_above:+,.2f}", f"優先保留 {retire_floor:,.2f} 萬", "caution" if short else "ink"),
        ("首次低於預留額", first_gap, "假設不出售資產", "caution" if first_gap != "未出現" else "ink"),
        ("一年內需補", f"{retire_need:,.2f}", "維持預留額所需的最高差額", "urgent" if retire_need > .00001 else "accent"),
    ])
    if retire_need > .00001:
        st.warning(f"若每月結餘留在帳上，從{first_gap}起會低於六個月預留額。未來一年最多需另備 {retire_need:,.2f} 萬。請核對到期貸款、支出與可用現金。")
    else:
        st.success("按目前假設，未來 12 個月都能保留六個月預備金。這項檢查僅涵蓋一年。")
    html('<div class="ff-head">逐月現金餘額<span class="ff-small">低於零表示動用預備金</span></div>')
    fig = go.Figure()
    dates = retire_df.index.tolist()
    fig.add_bar(x=dates, y=retire_df["月結餘"], name="當月收支", marker_color=[
        "#db9860" if v < 0 else "#38ac95" for v in retire_df["月結餘"]],
        hovertemplate="%{y:+,.2f} 萬<extra>當月收支</extra>")
    fig.add_scatter(x=dates, y=retire_df["可用現金餘額"], name="預留後累計餘額",
                    mode="lines+markers", line=dict(color="#6393ea", width=3),
                    hovertemplate="%{y:+,.2f} 萬<extra>預留後餘額</extra>")
    fig.update_layout(hovermode="x unified", height=285, dragmode=False,
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", margin=dict(l=10, r=10, b=10, t=50),
                      legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom"))
    fig.update_yaxes(zeroline=True, zerolinewidth=1.5, zerolinecolor="#8995a9", ticksuffix=" 萬")
    fig.update_xaxes(type="category", tickmode="array", tickvals=dates[::2] if is_mobile else dates,
                     ticktext=[d[5:]+"月" for d in (dates[::2] if is_mobile else dates)], tickangle=0)
    st.plotly_chart(fig, **STRETCH, config={"displayModeBar": False, "scrollZoom": False})
    st.caption("期初活存減去未來六個月的生活及還款支出，再逐月加上收支結餘。需補金額取整段期間的最大缺口，不會把同一筆缺口重複相加。")
    with st.expander("逐月對帳與下載"):
        details = retire_df.rename(columns={"可用現金餘額": "預留後餘額", "尚需備妥": "當月末缺口"}).reset_index()
        st.dataframe(details.round(3), hide_index=True, **STRETCH)
        st.download_button("下載 12 個月試算表（CSV）", details.round(4).to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"retirement_{TODAY:%Y%m}_wan.csv", mime="text/csv", on_click="ignore")
    if offline:
        st.caption("房貸與信貸依還款期數計算，質押與保單僅計息。未計入追繳、提前清償、通膨或投資報酬。")
        return
    html('<div class="ff-head">哪些資產能支應生活？</div>')
    unlocked = sum(free_wan.values())
    html('<div class="ff-pair">' +
         f'<div class="ff-tile"><div class="ff-khead">含房產淨值</div><div class="ff-value">{net_worth_wan:,.1f}<span>萬</span></div>'
         f'<div class="ff-small">含房屋估值 {house_val_total:,.1f} 萬。未出售前不列為現金來源。</div></div>' +
         f'<div class="ff-tile"><div class="ff-khead">未設質持股市值</div><div class="ff-value">{unlocked:,.1f}<span>萬</span></div>'
         '<div class="ff-small">尚未扣除還款預留與交易費用。試算不假設賣出，也不計入借款額度。</div></div></div>')
    st.caption("房貸、信貸依各期及寬限期計算，質押和保單僅計利息。按設定配息月份估算，未模擬本金到期、稅費變化、追繳、通膨或投資報酬。請另核對實際入帳日。")
    a, b = st.columns(2)
    a.button("核對貸款與還款高峰", on_click=go_to, args=(FLOW,), key="ret_loans", **STRETCH)
    b.button("回到每月存股與輪動", on_click=go_to, args=(PLAN,), key="ret_plan", **STRETCH)


def cash_summary():
    """行情暫停時仍可核對收支與貸款，不提供依賴股價的指標。"""
    base = cfg["salary_monthly"] + cfg["rent_monthly"]
    payment = cfg["pledge_used"] * cfg["pledge_rate"] / 1200
    payment += sum(x["目前已借(萬)"] * x["年利率(%)"] / 1200 for x in cfg["policy_loans"])
    if nav_page == RETIRE:
        timeline, _ = build_10y_payment_timeline(cfg["mortgages"], cfg["personal_loans"], payment, horizon_months=12)
        render_retirement(read_plan(cfg.get("plan", {})), timeline, cfg["cash_reserve"], [0.0] * 12, offline=True)
        return
    for x in cfg["mortgages"] + cfg["personal_loans"]:
        payment += calc_loan_status(x["原始貸款(萬)"], x["年利率(%)"],
                     x.get("總期數(月)", x.get("年期(年)", 0)*12),
                     x.get("寬限期(月)", x.get("寬限期(年)", 0)*12), x["起貸日期"])["cur_pmt"]
    spend = cfg["living_expense"] + payment
    st.subheader("每月收支試算")
    st.caption("新台幣萬元，暫不含股息。等待行情期間，仍可編輯財務資料、記帳與備份。")
    render_metrics([("薪資與租金", f"{base:,.2f} 萬"), ("生活費與貸款", f"{spend:,.2f} 萬"),
                    ("每月餘額", f"{base-spend:+,.2f} 萬"), ("現金預備金", f"{cfg['cash_reserve']:,.2f} 萬")])
    col1,col2 = st.columns(2)
    col1.button("前往投資日誌", key="off_journal", **STRETCH, on_click=go_to, args=(JOURNAL,))
    col2.button("備份與還原", key="off_backup", **STRETCH, on_click=go_to, args=(BACKUP,))


def topbar(description):
    # 保留標題的位置，即使行情仍在讀取，也能先使用建檔和導覽。
    global title_slot
    if title_slot is not None:
        with title_slot.container():
            header(PAGE_NAMES[nav_page], description, source_tag, tag_tone)
        return
    with st.container(key="topbar"):
        title, edit, refresh = st.columns([3.1, 1.22, 1])
        with title:
            title_slot = st.empty()
            with title_slot.container():
                header(PAGE_NAMES[nav_page], description, source_tag, tag_tone)
        with edit:
            profile_link("profile_link")
        refresh.button("更新行情", icon=":material/refresh:", on_click=refresh_prices,
                       key="reload_market", **STRETCH, help="重新查詢行情，保留已套用的設定。")


def market_frame():
    try:
        # 台北時間清晨前仍可能取得紐約盤中價格，多留一小時緩衝。
        cutoff = (datetime.datetime.now(TAIPEI) - datetime.timedelta(hours=6)).date() - datetime.timedelta(days=1)
        df = fetch_and_prepare_data(start_date.isoformat(), end_date.isoformat(), cutoff.isoformat())
        if len(df) < 2:
            return pd.DataFrame(), "歷史行情不足，無法計算完整週線"
        return df, ""
    except ValueError as exc:
        msg = str(exc)
        return pd.DataFrame(), msg if msg.startswith(("缺少必要行情","行情來源")) else "行情格式異常"
    except (KeyError, TypeError, OSError, IndexError, RuntimeError, AttributeError):
        return pd.DataFrame(), "行情讀取失敗"


title_slot = None
if nav_page == HOME:
    topbar("正在核對週線日期與持股報價…")
with st.spinner("讀取台美股行情與已完成的週線…"):
    data, market_problem = market_frame()

if nav_page == JOURNAL:
    header("投資日誌", "依帳戶核對交易、股息與回撤，也可記下觀望理由。", source_tag, tag_tone)
    if market_problem:
        st.info("暫無週線資料，仍可記錄交易。請手動輸入成交價。")
    acct_list = list(cfg.get("investment_accounts", DEFAULT_FIN_CONFIG["investment_accounts"]))
    journal_list = cfg.get("investment_journal", [])

    # 確保所有既有日誌裡的帳戶都出現在清單中
    for r in journal_list:
        a_n = str(r.get("帳戶") or acct_list[0]).strip()
        if a_n and a_n not in acct_list:
            acct_list.append(a_n)

    # ==========================================================
    # 頂部區塊 0：🏦 多帳戶切換與新增／管理介面（聯動全頁 KPI 與 Trend Chart）
    # ==========================================================
    ALL_ACCT_LABEL = "🌐 全部帳戶（總合）"
    acct_view_options = [ALL_ACCT_LABEL] + acct_list

    with st.container(border=True):
        if is_mobile:
            sel_acct_view = st.selectbox("🏦 選擇檢視帳戶（聯動下方總覽與趨勢圖）", acct_view_options, index=0, key="journal_acct_selector")
        else:
            ac_sel_col, ac_add_col = st.columns([2.2, 1.4])
            with ac_sel_col:
                sel_acct_view = st.radio(
                    "🏦 選擇檢視帳戶（聯動總覽與 Trend Chart）：",
                    acct_view_options,
                    horizontal=True,
                    key="journal_acct_selector",
                )
            with ac_add_col:
                with st.expander("➕ 新增／管理券商帳戶", expanded=False):
                    new_acct_name = st.text_input("輸入新帳戶名稱（如：國泰、玉山、複委託）", placeholder="例如：國泰證券", key="input_new_acct_name")
                    if st.button("➕ 新增帳戶", **STRETCH, key="btn_add_new_acct"):
                        clean_a = new_acct_name.strip()
                        if not clean_a:
                            st.warning("請輸入帳戶名稱。")
                        elif clean_a in acct_list:
                            st.info(f"帳戶「{clean_a}」已存在。")
                        else:
                            updated_cfg = dict(st.session_state["cfg"])
                            updated_cfg["investment_accounts"] = acct_list + [clean_a]
                            st.session_state["cfg"] = sanitize_config(updated_cfg)
                            save_finance_config(st.session_state["cfg"])
                            st.toast(f"✅ 已新增投資帳戶「{clean_a}」！", icon="🏦")
                            st.rerun()
                    used_accts = {str(r.get("帳戶") or "") for r in journal_list}
                    removable_accts = [a for a in acct_list if a not in used_accts and len(acct_list) > 1]
                    if removable_accts:
                        del_a = st.selectbox("移除未使用的帳戶", ["(不移除)"] + removable_accts, key="sel_del_acct")
                        if del_a != "(不移除)" and st.button("🗑️ 移除選取帳戶", **STRETCH, key="btn_del_acct"):
                            updated_cfg = dict(st.session_state["cfg"])
                            updated_cfg["investment_accounts"] = [a for a in acct_list if a != del_a]
                            st.session_state["cfg"] = sanitize_config(updated_cfg)
                            save_finance_config(st.session_state["cfg"])
                            st.toast(f"🗑️ 已移除帳戶「{del_a}」", icon="🏦")
                            st.rerun()

        if is_mobile:
            with st.expander("➕ 新增／管理券商帳戶", expanded=False):
                new_acct_name = st.text_input("輸入新帳戶名稱（如：國泰、玉山、複委託）", placeholder="例如：國泰證券", key="input_new_acct_name_m")
                if st.button("➕ 新增帳戶", **STRETCH, key="btn_add_new_acct_m"):
                    clean_a = new_acct_name.strip()
                    if clean_a and clean_a not in acct_list:
                        updated_cfg = dict(st.session_state["cfg"])
                        updated_cfg["investment_accounts"] = acct_list + [clean_a]
                        st.session_state["cfg"] = sanitize_config(updated_cfg)
                        save_finance_config(st.session_state["cfg"])
                        st.toast(f"✅ 已新增投資帳戶「{clean_a}」！", icon="🏦")
                        st.rerun()

    is_all_view = (sel_acct_view == ALL_ACCT_LABEL)
    if state.pop("journal_added", False):
        for input_key in list(state.keys()):
            if input_key.startswith("qa_"):
                state.pop(input_key, None)
    with st.expander("新增一筆買入、賣出或觀望紀錄", expanded=False):
        if not data.empty:
            st.caption(f"週線 {data.index[-1]:%Y-%m-%d} · 0050 積分 {data.iloc[-1]['tw_S']:+.2f} · QQQ 積分 {data.iloc[-1]['us_S']:+.2f}")
        with st.form("quick_add_journal_form", clear_on_submit=False):
            def_qa_acct_idx = 0 if is_all_view else acct_list.index(sel_acct_view)
            if is_mobile:
                q_date = st.date_input("交易日期", value=TODAY, key="qa_date")
                q_acct = st.selectbox("券商帳戶", acct_list, index=def_qa_acct_idx, key="qa_acct")
                q_side = st.selectbox("動作（買 / 賣 / 觀望）", ["買", "賣", "觀望"], key="qa_side", help="選「觀望」可紀錄忍住未下單的決定，系統仍會自動追蹤後 30D／90D 驗證是否避開回檔")
                q_sym = st.text_input("股票代號", value="0050", key="qa_sym")
                q_lots = st.number_input("張數（觀望可填 0）", min_value=0.0, max_value=10000.0, value=1.0, step=0.001, format="%.3f", key="qa_lots")
                q_px = st.number_input("成交價（留 0 自動抓該日收盤價）", min_value=0.0, max_value=100000.0, value=0.0, step=0.1, key="qa_px")
                q_type = st.selectbox("交易類型", ["系統訊號", "定期定額", "主觀加碼", "情緒衝動"], key="qa_type")
                q_fund = st.selectbox("資金來源", ["自有現金流", "輪動換倉", "股票質押", "信貸或保單"], key="qa_fund")
                q_mood = st.selectbox("心情指數", ["😄 笑臉", "😊 安心", "😐 普通", "😰 焦慮", "😭 哭臉"], key="qa_mood")
                q_score = st.slider("決策清晰度（1~10：下單時內心是否平靜且符合原則？）", 1, 10, 7, key="qa_score")
            else:
                qr1c1, qr1c2, qr1c3, qr1c4, qr1c5, qr1c6 = st.columns([1.05, 0.9, 0.7, 0.85, 0.8, 1.15])
                q_date = qr1c1.date_input("交易日期", value=TODAY, key="qa_date")
                q_acct = qr1c2.selectbox("券商帳戶", acct_list, index=def_qa_acct_idx, key="qa_acct")
                q_side = qr1c3.selectbox("動作", ["買", "賣", "觀望"], key="qa_side", help="選「觀望」可紀錄忍住未下單的決定，不影響持倉但仍追蹤後 30D／90D")
                q_sym = qr1c4.text_input("股票代號", value="0050", key="qa_sym")
                q_lots = qr1c5.number_input("張數(觀望填0)", min_value=0.0, max_value=10000.0, value=1.0, step=0.001, format="%.3f", key="qa_lots")
                q_px = qr1c6.number_input("價格（0＝自動抓收盤）", min_value=0.0, max_value=100000.0, value=0.0, step=0.1, key="qa_px")

                qr2c1, qr2c2, qr2c3, qr2c4 = st.columns([1.0, 1.0, 1.0, 1.2])
                q_type = qr2c1.selectbox("交易類型", ["系統訊號", "定期定額", "主觀加碼", "情緒衝動"], key="qa_type")
                q_fund = qr2c2.selectbox("資金來源", ["自有現金流", "輪動換倉", "股票質押", "信貸或保單"], key="qa_fund")
                q_mood = qr2c3.selectbox("心情指數", ["😄 笑臉", "😊 安心", "😐 普通", "😰 焦慮", "😭 哭臉"], key="qa_mood")
                q_score = qr2c4.slider("決策清晰度(1~10)", 1, 10, 7, key="qa_score", help="不以事後漲跌論成敗，評估當下內心是否平靜且符合原則")

            if is_mobile:
                q_pnl = st.number_input("賣出損益(元｜買進留 0)", value=0.0, step=100.0, key="qa_pnl")
                q_roi = st.number_input("賣出報酬率(%｜買進留 0)", value=0.0, step=0.1, key="qa_roi")
            else:
                qp1, qp2 = st.columns(2)
                q_pnl = qp1.number_input("賣出損益(元｜僅賣出需填，買進留 0)", value=0.0, step=100.0, key="qa_pnl")
                q_roi = qp2.number_input("賣出報酬率(%｜僅賣出需填，買進留 0)", value=0.0, step=0.1, key="qa_roi")
            q_plan = st.text_input("進出場理由", placeholder="例如：跌破 20W MA 照系統訊號分批轉正二", key="qa_plan")
            q_submit = st.form_submit_button("✅ 新增這筆交易（自動帶入收盤價並更新圖表）", type="primary", **STRETCH)

            if q_submit:
                sym_clean = str(q_sym or "").strip().upper()
                if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,19}", sym_clean):
                    st.error("請輸入有效的股票代號。")
                elif q_side != "觀望" and q_lots <= 0:
                    st.error("買賣紀錄需要填寫大於 0 的張數。")
                elif q_date > TODAY:
                    st.error("交易日不可晚於今天。")
                else:
                    dt_s = q_date.strftime("%Y-%m-%d")
                    final_px = float(q_px or 0.0)
                    if final_px <= 0.0:
                        fetched_one = fetch_journal_close_prices(((sym_clean, dt_s),))
                        final_px = fetched_one.get((sym_clean, dt_s), 0.0)
                    if q_side != "觀望" and final_px <= 0:
                        st.error("未取得收盤價，尚未新增紀錄。請手動輸入成交價。")
                        st.stop()
                    new_rec = {
                        "日期": dt_s, "帳戶": q_acct, "買/賣": q_side, "股票代號": sym_clean, "張數": float(q_lots),
                        "價格": final_px,
                        "損益": (float(q_pnl) if (q_side == "賣" and q_pnl != 0.0) else None),
                        "報酬率": (float(q_roi) if (q_side == "賣" and q_roi != 0.0) else None),
                        "交易類型": q_type, "資金來源": q_fund,
                        "心情指數": q_mood, "滿分十分": int(q_score),
                        "進出場理由": q_plan.strip(), "事後檢討": ""
                    }
                    updated_cfg = dict(st.session_state["cfg"])
                    updated_cfg["investment_journal"] = list(updated_cfg.get("investment_journal", [])) + [new_rec]
                    st.session_state["cfg"] = sanitize_config(updated_cfg)
                    save_finance_config(st.session_state["cfg"])
                    state.pop("journal_cache", None)
                    state.journal_added = True
                    st.toast(f"✅ 已新增 [{q_acct}] {dt_s} {q_side} {sym_clean}（價格 {final_px:.2f}）！", icon="🎉")
                    st.rerun()


    # 計算「全部帳戶（總合）」與「各個帳戶」的淨值、MDD 與統計
    j_tuple_all = tuple(tuple(sorted(item.items())) for item in journal_list)
    all_daily_df, all_bars_raw, all_stats = build_journal_portfolio_series(j_tuple_all)

    per_acct_results = {}
    acct_summary_rows = []
    if all_stats:
        all_hold_cnt = int((all_bars_raw["買/賣"] == "觀望").sum()) if not all_bars_raw.empty else 0
        acct_summary_rows.append({
            "帳戶": ALL_ACCT_LABEL,
            "含息總淨值(萬)": all_stats["final_nav_wan"],
            "淨投入成本(萬)": all_stats["net_cost_wan"],
            "累計配息(萬)": all_stats["cum_div_wan"],
            "累計含息報酬率(%)": all_stats["total_ret_pct"],
            "最大回撤 MDD(%)": all_stats["mdd_pct"],
            "交易 / 觀望": f"{all_stats['trade_count'] - all_hold_cnt} 筆 / {all_hold_cnt} 次",
        })

    for a_name in acct_list:
        sub_j = [r for r in journal_list if str(r.get("帳戶") or acct_list[0]).strip() == a_name]
        if not sub_j:
            continue
        sub_tuple = tuple(tuple(sorted(item.items())) for item in sub_j)
        a_daily, a_bars, a_stats = build_journal_portfolio_series(sub_tuple)
        per_acct_results[a_name] = (a_daily, a_bars, a_stats)
        if a_stats:
            a_hold_cnt = int((a_bars["買/賣"] == "觀望").sum()) if not a_bars.empty else 0
            acct_summary_rows.append({
                "帳戶": f"🏦 {a_name}",
                "含息總淨值(萬)": a_stats["final_nav_wan"],
                "淨投入成本(萬)": a_stats["net_cost_wan"],
                "累計配息(萬)": a_stats["cum_div_wan"],
                "累計含息報酬率(%)": a_stats["total_ret_pct"],
                "最大回撤 MDD(%)": a_stats["mdd_pct"],
                "交易 / 觀望": f"{a_stats['trade_count'] - a_hold_cnt} 筆 / {a_hold_cnt} 次",
            })

    # 決定目前主畫面顯示的資料集（總合 or 單一帳戶）
    if is_all_view:
        j_daily_df, j_bars_raw, j_stats = all_daily_df, all_bars_raw, all_stats
        view_badge = "全部帳戶總合"
    else:
        j_daily_df, j_bars_raw, j_stats = per_acct_results.get(sel_acct_view, (pd.DataFrame(), pd.DataFrame(), {}))
        view_badge = f"帳戶：{sel_acct_view}"

    j_bars_df = enrich_journal_with_market_snapshot(j_bars_raw, data) if not j_bars_raw.empty else pd.DataFrame()

    # 頂部 KPI（目前檢視帳戶）＋ 總合與各帳戶即時總覽表
    if not j_stats and journal_list and any(is_all_view or j.get("帳戶")==sel_acct_view for j in journal_list):
        st.warning("部分交易尚無行情，暫不顯示本組績效。日誌仍可編輯與下載。")
    if j_stats:
        hold_watch_cnt = int((j_bars_df["買/賣"] == "觀望").sum()) if not j_bars_df.empty else 0
        trade_exec_cnt = j_stats["trade_count"] - hold_watch_cnt
        render_metrics([
            (f"含息總資產淨值（{view_badge}）", f"{j_stats['final_nav_wan']:,.2f} 萬", f"含累計配息 +{j_stats['cum_div_wan']:,.2f} 萬"),
            ("累計含息報酬率", f"{j_stats['total_ret_pct']:+.2f}%", f"淨投入成本 {j_stats['net_cost_wan']:,.2f} 萬"),
            ("最大回撤 MDD (%)", f"{j_stats['mdd_pct']:.2f}%", "時間加權淨值（排除加碼失真）", "off"),
            ("交易 / 忍住觀望", f"{trade_exec_cnt} 筆 / {hold_watch_cnt} 次", f"目前持股市值 {j_stats['mkt_val_wan']:,.2f} 萬", "off"),
        ])

    if len(acct_summary_rows) > 1:
        with st.expander("🏦 總合與各帳戶即時績效對照表（點擊收合／展開）", expanded=True):
            st.dataframe(pd.DataFrame(acct_summary_rows), **STRETCH, hide_index=True)

    # ==========================================================
    # 區塊 1：📊 含息總資產淨值、回撤幅度 (MDD%) 與買賣點位圖（聯動總合與各帳戶）
    # ==========================================================
    if not j_daily_df.empty and not j_bars_df.empty:
        st.subheader(f"📊 含息總資產淨值、回撤幅度 (MDD%) 與買賣點位圖 — 【{view_badge}】")

        all_j_syms = sorted(j_bars_df["股票代號"].dropna().unique().tolist())
        if is_mobile:
            j_range_opt = st.selectbox("顯示區間", ["全部", "近 6 個月", "近 3 個月", "近 1 個月"], index=0, key="j_chart_range")
            j_sym_filter = st.multiselect("篩選買賣柱狀標的（空白＝全部）", options=all_j_syms, default=[], key="j_chart_syms")
            show_acct_overlay = st.checkbox("疊加顯示各帳戶淨值曲線", value=(len(per_acct_results) > 1), key="j_chart_acct_overlay") if is_all_view and len(per_acct_results) > 1 else False
        else:
            jf1, jf2, jf3 = st.columns([1.15, 1.55, 0.9])
            with jf1:
                j_range_opt = st.radio("顯示區間：", ["全部", "近 6 個月", "近 3 個月", "近 1 個月"], horizontal=True, key="j_chart_range")
            with jf2:
                j_sym_filter = st.multiselect("篩選買賣柱狀標的（留空顯示全部）：", options=all_j_syms, default=[], key="j_chart_syms")
            with jf3:
                show_acct_overlay = st.checkbox("疊加各帳戶淨值線", value=(len(per_acct_results) > 1), key="j_chart_acct_overlay") if is_all_view and len(per_acct_results) > 1 else False

        max_j_dt = j_daily_df.index.max()
        if j_range_opt == "近 6 個月":
            cutoff_j = max_j_dt - pd.DateOffset(months=6)
        elif j_range_opt == "近 3 個月":
            cutoff_j = max_j_dt - pd.DateOffset(months=3)
        elif j_range_opt == "近 1 個月":
            cutoff_j = max_j_dt - pd.DateOffset(months=1)
        else:
            cutoff_j = j_daily_df.index.min()

        plot_daily = j_daily_df.loc[j_daily_df.index >= cutoff_j]
        plot_bars = j_bars_df[j_bars_df["日期"] >= cutoff_j].copy()
        if j_sym_filter:
            plot_bars = plot_bars[plot_bars["股票代號"].isin(j_sym_filter)]

        st.caption("柱狀圖說明：**往上代表買進金額（萬）、往下代表賣出金額（萬）**，同日多檔自動堆疊；**色階代表報酬率（%），越紅色賺越多、越綠色賠越多**。切換上方帳戶即會即時聯動整張趨勢圖。")

        fig_j = make_subplots(
            rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07,
            row_heights=[0.42, 0.24, 0.34],
            subplot_titles=(
                f"總資產淨值曲線（萬元 TWD｜{view_badge}｜含累計配息）",
                f"真實回撤幅度 MDD (%｜{view_badge}｜時間加權排除加碼干擾)",
                f"買進／賣出金額柱狀圖（{view_badge}｜往上買、往下賣｜色階＝報酬率 %）"
            )
        )

        # Row 1: 含息總資產淨值曲線 + 淨投入成本線 + (總合模式下可選疊加各帳戶獨立淨值曲線)
        fig_j.add_trace(
            go.Scatter(
                x=plot_daily.index, y=plot_daily["含息總淨值(萬)"],
                name=f"{view_badge} 淨值 (萬)", mode="lines",
                line=dict(color="#38bdf8", width=2.6),
                fill="tozeroy", fillcolor="rgba(56, 189, 248, 0.10)",
                hovertemplate=f"{view_badge} 含息淨值: %{{y:,.2f}} 萬<extra></extra>"
            ),
            row=1, col=1
        )
        fig_j.add_trace(
            go.Scatter(
                x=plot_daily.index, y=plot_daily["淨投入成本(萬)"],
                name="淨投入成本 (萬)", mode="lines",
                line=dict(color="#94a3b8", width=1.4, dash="dash"),
                hovertemplate="淨投入成本: %{y:,.2f} 萬<extra></extra>"
            ),
            row=1, col=1
        )

        if is_all_view and show_acct_overlay:
            acct_palette = ["#34d399", "#f472b6", "#fbbf24", "#a78bfa", "#fb7185", "#2dd4bf"]
            for idx_a, (a_name, (a_ddf, _, _)) in enumerate(per_acct_results.items()):
                if a_ddf.empty:
                    continue
                sub_a = a_ddf.loc[a_ddf.index >= cutoff_j]
                if sub_a.empty:
                    continue
                fig_j.add_trace(
                    go.Scatter(
                        x=sub_a.index, y=sub_a["含息總淨值(萬)"],
                        name=f"🏦 {a_name} 淨值", mode="lines",
                        line=dict(color=acct_palette[idx_a % len(acct_palette)], width=1.6, dash="dot"),
                        hovertemplate=f"🏦 {a_name}: %{{y:,.2f}} 萬<extra></extra>"
                    ),
                    row=1, col=1
                )

        # Row 2: 真實回撤幅度 MDD (%)
        fig_j.add_trace(
            go.Scatter(
                x=plot_daily.index, y=plot_daily["MDD(%)"],
                name="回撤幅度 MDD (%)", mode="lines",
                line=dict(color="#f59e0b", width=1.8),
                fill="tozeroy", fillcolor="rgba(245, 158, 11, 0.14)",
                hovertemplate="真實 MDD: %{y:.2f}%<extra></extra>"
            ),
            row=2, col=1
        )

        # Row 3: 買進／賣出金額柱狀圖（同日同標的同方向自動合併為一格，簡化標籤與游標）
        trade_only_bars = plot_bars[plot_bars["買/賣"].isin(["買", "賣"])].copy()
        if not trade_only_bars.empty:
            merged_bar_rows = []
            for (g_dt, g_sym, g_side), grp in trade_only_bars.groupby(["日期", "股票代號", "買/賣"], sort=True):
                tot_lots = float(grp["張數"].sum())
                tot_amt_wan = float(grp["金額(萬)"].sum())
                tot_signed_wan = float(grp["有號金額(萬)"].sum())
                if tot_lots > 0:
                    avg_px = float((grp["張數"] * grp["價格"]).sum() / tot_lots)
                else:
                    avg_px = float(grp["價格"].mean())
                if tot_amt_wan > 0:
                    avg_roi = float((grp["金額(萬)"] * grp["報酬率(%)"]).sum() / tot_amt_wan)
                else:
                    avg_roi = float(grp["報酬率(%)"].mean())
                moods_uniq = []
                for m_v in grp["心情指數"].dropna().astype(str):
                    if m_v and m_v not in moods_uniq:
                        moods_uniq.append(m_v)
                mood_txt = " / ".join(moods_uniq) if moods_uniq else "😐 普通"
                merged_bar_rows.append({
                    "日期": g_dt,
                    "股票代號": g_sym,
                    "買/賣": g_side,
                    "張數": round(tot_lots, 3),
                    "價格": round(avg_px, 2),
                    "金額(萬)": round(tot_amt_wan, 2),
                    "有號金額(萬)": round(tot_signed_wan, 2),
                    "報酬率(%)": round(avg_roi, 2),
                    "心情指數": mood_txt,
                })
            merged_bars_df = pd.DataFrame(merged_bar_rows)

            max_abs_roi = max(15.0, float(merged_bars_df["報酬率(%)"].abs().max()))
            span_days = max(7, int((plot_daily.index.max() - plot_daily.index.min()).days))
            bar_width_ms = int(min(4.5, max(1.2, span_days * 0.045)) * 24 * 3600 * 1000)

            custom_colorscale = [
                [0.0, "#059669"],
                [0.35, "#6ee7b7"],
                [0.5, "#cbd5e1"],
                [0.65, "#fca5a5"],
                [1.0, "#dc2626"],
            ]

            for idx_b, (_, b_row) in enumerate(merged_bars_df.iterrows()):
                show_cb = (idx_b == 0)
                hover_txt = (
                    f"<b>{b_row['日期'].strftime('%Y-%m-%d')}｜{b_row['股票代號']} ({b_row['買/賣']})</b><br>"
                    f"張數：{b_row['張數']:g} 張<br>"
                    f"價格：{b_row['價格']:g}<br>"
                    f"金額：{b_row['金額(萬)']:,.2f} 萬<br>"
                    f"報酬率：{b_row['報酬率(%)']:+.2f}%<br>"
                    f"心情：{b_row['心情指數']}"
                )
                fig_j.add_trace(
                    go.Bar(
                        x=[b_row["日期"]],
                        y=[b_row["有號金額(萬)"]],
                        width=bar_width_ms,
                        name=f"{b_row['股票代號']} ({b_row['買/賣']})",
                        showlegend=False,
                        marker=dict(
                            color=[b_row["報酬率(%)"]],
                            colorscale=custom_colorscale,
                            cmin=-max_abs_roi,
                            cmax=max_abs_roi,
                            line=dict(color="#0f172a", width=1.2),
                            showscale=show_cb,
                            colorbar=dict(
                                title="報酬率(%)",
                                len=0.30,
                                y=0.15,
                                thickness=14,
                                ticksuffix="%"
                            ) if show_cb else None,
                        ),
                        hovertemplate=hover_txt + "<extra></extra>",
                    ),
                    row=3, col=1
                )

        fig_j.add_trace(
            go.Scatter(
                x=plot_daily.index,
                y=[0.0] * len(plot_daily),
                mode="lines",
                line=dict(color="rgba(0,0,0,0)", width=0),
                showlegend=False,
                hoverinfo="skip",
            ),
            row=3, col=1
        )
        fig_j.add_hline(y=0, line_color="#e2e8f0", line_width=1.3, row=3, col=1)
        fig_j.update_layout(
            height=820,
            barmode="relative",
            template="plotly_dark",
            paper_bgcolor="#0f172a",
            plot_bgcolor="#111827",
            hovermode="x unified",
            legend=dict(orientation="h", yanchor="bottom", y=1.03, xanchor="center", x=0.5),
            margin=dict(l=55, r=65, t=65, b=35),
        )
        fig_j.update_yaxes(title_text="淨值 (萬)", gridcolor="rgba(148, 163, 184, 0.12)", row=1, col=1)
        fig_j.update_yaxes(title_text="MDD (%)", gridcolor="rgba(148, 163, 184, 0.12)", row=2, col=1)
        fig_j.update_yaxes(title_text="買(+)/賣(-) 萬", gridcolor="rgba(148, 163, 184, 0.12)", row=3, col=1)
        show_chart(fig_j, mobile_height=680)
    else:
        st.info(f"「{view_badge}」目前尚無交易紀錄。請於下方日誌表新增，或直接使用「📸 懶人截圖辨識」匯入。")

    st.divider()

    # ==========================================================
    # 區塊 2：📝 股票投資日誌表（快速記一筆 + 完整編輯表 + 懶人截圖 AI 辨識）
    # ==========================================================
    unreviewed_cnt = sum(1 for r in journal_list if not str(r.get("事後檢討") or "").strip())
    jh1, jh2 = st.columns([2.2, 1.0]) if not is_mobile else (st.container(), st.container())
    with jh1:
        st.subheader("📝 投資日誌表")
    with jh2:
        if unreviewed_cnt > 0:
            st.warning(f"🔔 尚有 **{unreviewed_cnt} 筆** 未填「事後檢討」")

    # 懶人專用：📸 上傳券商截圖，AI 自動辨識 日期 / 動作 / 股票代號 / 張數 / 價格
    with st.expander("從券商成交回報截圖匯入", expanded=bool(state.get("ocr_extracted_trades"))):
        st.caption("辨識時會將截圖送至 Gemini，請先遮住姓名、帳號及其他個資。")
        if is_mobile:
            ocr_def_acct = st.selectbox("預設歸屬帳戶（若截圖看得出券商會自動辨識）", acct_list, index=0 if is_all_view else acct_list.index(sel_acct_view), key="ocr_def_acct")
            ocr_def_type = st.selectbox("預設交易類型", ["系統訊號", "定期定額", "主觀加碼", "情緒衝動"], key="ocr_def_type")
            ocr_def_fund = st.selectbox("預設資金來源", ["自有現金流", "輪動換倉", "股票質押", "信貸或保單"], key="ocr_def_fund")
        else:
            oc1, oc2, oc3 = st.columns(3)
            ocr_def_acct = oc1.selectbox("預設歸屬帳戶（AI 會優先辨識截圖券商）", acct_list, index=0 if is_all_view else acct_list.index(sel_acct_view), key="ocr_def_acct")
            ocr_def_type = oc2.selectbox("預設交易類型", ["系統訊號", "定期定額", "主觀加碼", "情緒衝動"], key="ocr_def_type")
            ocr_def_fund = oc3.selectbox("預設資金來源", ["自有現金流", "輪動換倉", "股票質押", "信貸或保單"], key="ocr_def_fund")

        ocr_files = st.file_uploader(
            "拖曳或選擇券商成交回報／對帳單截圖（支援同時上傳多張 PNG / JPG / WEBP，零股會自動換算為張數）",
            type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            key="journal_ocr_uploader",
        )

        if ocr_files:
            if st.button("🤖 AI 自動辨識截圖並預覽結果", type="primary", **STRETCH, key="btn_run_journal_ocr"):
                with st.spinner(f"正在使用 {ai_model_name} 辨識 {len(ocr_files)} 張交易截圖..."):
                    extracted_rows, ocr_err = extract_trades_from_screenshots(
                        active_api_key, ai_model_name, ocr_files, ocr_def_acct, acct_list
                    )
                if ocr_err:
                    st.error(f"辨識過程中發生錯誤：{ocr_err}")
                if extracted_rows:
                    st.session_state["ocr_extracted_trades"] = extracted_rows
                    st.toast(f"✅ 成功從截圖抓出 {len(extracted_rows)} 筆交易，請確認下方預覽後一鍵匯入！", icon="📸")
                elif not ocr_err:
                    st.warning("截圖中未辨識到股票交易紀錄，請確認圖片清晰且包含成交明細。")

        if st.session_state.get("ocr_extracted_trades"):
            st.markdown("**🔎 AI 辨識預覽（可直接微調數字或刪除非交易列，確認無誤後按下方按鈕匯入）：**")
            ocr_prev_df = pd.DataFrame(st.session_state["ocr_extracted_trades"])
            if not ocr_prev_df.empty:
                ocr_prev_df["日期"] = pd.to_datetime(ocr_prev_df["日期"]).dt.date
            # 確保辨識出的新帳戶也在選項內
            ocr_acct_opts = list(acct_list)
            for a_val in ocr_prev_df.get("帳戶", []):
                if a_val and a_val not in ocr_acct_opts:
                    ocr_acct_opts.append(a_val)

            edited_ocr_df = st.data_editor(
                ocr_prev_df,
                num_rows="dynamic",
                **STRETCH,
                column_config={
                    "日期": st.column_config.DateColumn("日期", format="YYYY-MM-DD", required=True),
                    "帳戶": st.column_config.SelectboxColumn("帳戶", options=ocr_acct_opts, default=ocr_def_acct, required=True),
                    "買/賣": st.column_config.SelectboxColumn("動作", options=["買", "賣", "觀望"], default="買", required=True),
                    "股票代號": st.column_config.TextColumn("股票代號", required=True),
                    "張數": st.column_config.NumberColumn("張數", min_value=0.0, max_value=10000.0, step=0.01, format="%.3f"),
                    "價格": st.column_config.NumberColumn("價格（0自動抓收盤）", min_value=0.0, max_value=100000.0, step=0.05, format="%.2f"),
                    "損益": st.column_config.NumberColumn("損益(元｜賣出填)", step=100.0, format="%.0f"),
                    "報酬率": st.column_config.NumberColumn("報酬率(%｜賣出填)", step=0.1, format="%.2f"),
                    "來源截圖": st.column_config.TextColumn("來源截圖", disabled=True),
                },
                key="editor_ocr_preview",
            )
            ob1, ob2 = st.columns([2.2, 0.8]) if not is_mobile else (st.container(), st.container())
            with ob1:
                if st.button("✅ 確認匯入至個人投資日誌", type="primary", **STRETCH, key="btn_confirm_ocr_import"):
                    recs_to_add = edited_ocr_df.dropna(how="all").to_dict("records")
                    pairs_zero = []
                    for r in recs_to_add:
                        sym = str(r.get("股票代號") or "").strip().upper()
                        dt_s = _to_date_str(r.get("日期"), TODAY.strftime("%Y-%m-%d"))
                        px_v = float(r.get("價格") or 0.0)
                        if sym and px_v <= 0.0:
                            pairs_zero.append((sym, dt_s))
                    closes_map = fetch_journal_close_prices(tuple(sorted(set(pairs_zero)))) if pairs_zero else {}

                    new_items = []
                    for r in recs_to_add:
                        sym = str(r.get("股票代號") or "").strip().upper()
                        if not sym:
                            continue
                        dt_s = _to_date_str(r.get("日期"), TODAY.strftime("%Y-%m-%d"))
                        px_v = float(r.get("價格") or 0.0)
                        if px_v <= 0.0:
                            px_v = closes_map.get((sym, dt_s), 0.0)
                        side_v = str(r.get("買/賣") or "買").strip()
                        raw_p = r.get("損益")
                        raw_r = r.get("報酬率")
                        pnl_imp = None if (side_v != "賣" or raw_p is None or (isinstance(raw_p, float) and np.isnan(raw_p))) else float(raw_p)
                        roi_imp = None if (side_v != "賣" or raw_r is None or (isinstance(raw_r, float) and np.isnan(raw_r))) else float(raw_r)
                        new_items.append({
                            "日期": dt_s,
                            "帳戶": str(r.get("帳戶") or ocr_def_acct).strip(),
                            "買/賣": side_v,
                            "股票代號": sym,
                            "張數": float(r.get("張數") or 0.0),
                            "價格": px_v,
                            "損益": pnl_imp,
                            "報酬率": roi_imp,
                            "交易類型": ocr_def_type,
                            "資金來源": ocr_def_fund,
                            "心情指數": "😐 普通",
                            "滿分十分": 7,
                            "進出場理由": "",
                            "事後檢討": "",
                        })
                    if new_items:
                        updated_cfg = dict(st.session_state["cfg"])
                        updated_cfg["investment_journal"] = list(updated_cfg.get("investment_journal", [])) + new_items
                        st.session_state["cfg"] = sanitize_config(updated_cfg)
                        save_finance_config(st.session_state["cfg"])
                        st.session_state["ocr_extracted_trades"] = None
                        state.pop("journal_cache", None)
                        st.toast(f"🎉 已成功匯入 {len(new_items)} 筆交易並更新全頁圖表！", icon="✅")
                        st.rerun()
            with ob2:
                if st.button("🗑️ 清除預覽", **STRETCH, key="btn_clear_ocr_preview"):
                    st.session_state["ocr_extracted_trades"] = None
                    st.rerun()

    # 快速新增表單（免左右滑動）
    st.caption("可直接在下表編輯帳戶、補寫事後檢討或刪除紀錄。價格留 0 時，儲存會嘗試查詢收盤價。")
    with st.form("investment_journal_form"):
        j_cols = ["日期", "帳戶", "買/賣", "股票代號", "張數", "價格", "損益", "報酬率", "交易類型", "資金來源", "心情指數", "滿分十分", "進出場理由", "事後檢討"]
        j_in_df = pd.DataFrame(journal_list) if journal_list else pd.DataFrame(columns=j_cols)
        for col_c in j_cols:
            if col_c not in j_in_df.columns:
                if col_c == "帳戶":
                    j_in_df[col_c] = acct_list[0]
                elif col_c in ("損益", "報酬率"):
                    j_in_df[col_c] = np.nan
                else:
                    j_in_df[col_c] = ""
        j_in_df = j_in_df[j_cols]
        if not j_in_df.empty:
            j_in_df["日期"] = pd.to_datetime(j_in_df["日期"]).dt.date

        edited_j_df = st.data_editor(
            j_in_df,
            num_rows="dynamic",
            **STRETCH,
            column_config={
                "日期": st.column_config.DateColumn("日期", format="YYYY-MM-DD", default=TODAY, required=True),
                "帳戶": st.column_config.SelectboxColumn("帳戶", options=acct_list, default=acct_list[0] if is_all_view else sel_acct_view, required=True),
                "買/賣": st.column_config.SelectboxColumn("動作", options=["買", "賣", "觀望"], default="買", required=True, help="選「觀望」代表忍住沒下單，不影響淨值但仍追蹤 30D／90D 走勢"),
                "股票代號": st.column_config.TextColumn("股票代號", default="0050", required=True),
                "張數": st.column_config.NumberColumn("張數", min_value=0.0, max_value=10000.0, step=1.0, format="%.2f", default=1.0),
                "價格": st.column_config.NumberColumn("價格（留0自動帶入收盤價）", min_value=0.0, max_value=100000.0, step=0.05, format="%.2f", default=0.0, help="填 0 或留空，儲存時會自動抓該日期收盤價；亦可手動輸入實際成交價"),
                "損益": st.column_config.NumberColumn("損益(元)", step=100.0, format="%.0f", help="賣出時自動從截圖辨識或手動輸入已實現損益（元）；買進留空即可"),
                "報酬率": st.column_config.NumberColumn("報酬率(%)", step=0.1, format="%.2f", help="賣出時自動從截圖辨識或手動輸入已實現報酬率（%），將直接同步更新到直方圖色階與標籤"),
                "交易類型": st.column_config.SelectboxColumn("交易類型", options=["系統訊號", "定期定額", "主觀加碼", "情緒衝動"], default="系統訊號"),
                "資金來源": st.column_config.SelectboxColumn("資金來源", options=["自有現金流", "輪動換倉", "股票質押", "信貸或保單"], default="自有現金流"),
                "心情指數": st.column_config.SelectboxColumn(
                    "心情指數",
                    options=["😄 笑臉", "😊 安心", "😐 普通", "😰 焦慮", "😭 哭臉"],
                    default="😄 笑臉"
                ),
                "滿分十分": st.column_config.NumberColumn("決策清晰度(10)", min_value=1, max_value=10, step=1, format="%d", default=7, help="評估當下內心是否平靜、決策是否清晰且符合原則"),
                "進出場理由": st.column_config.TextColumn("進出場理由", default=""),
                "事後檢討": st.column_config.TextColumn("事後檢討（覆盤修正）", default=""),
            },
            key="editor_investment_journal"
        )

        if is_mobile:
            fill_close_btn = st.form_submit_button("🔄 依日期自動帶入當天收盤價（全部列）", **STRETCH)
            save_j_btn = st.form_submit_button("💾 儲存投資日誌並更新圖表", type="primary", **STRETCH)
        else:
            jb1, jb2 = st.columns([1.15, 1.85])
            with jb1:
                fill_close_btn = st.form_submit_button("🔄 依日期自動帶入當天收盤價（全部列）", **STRETCH, help="依每列日期與股票代號重抓當日收盤價填入，之後可再手動微調")
            with jb2:
                save_j_btn = st.form_submit_button("💾 儲存投資日誌並更新圖表", type="primary", **STRETCH, help="自動補齊價格為 0 或空白列的當日收盤價，並保留你手動修改的價格")

        if fill_close_btn or save_j_btn:
            j_records = edited_j_df.dropna(how="all").to_dict("records")
            pairs_needed = []
            for r in j_records:
                sym = str(r.get("股票代號") or "").strip().upper()
                dt_s = _to_date_str(r.get("日期"), TODAY.strftime("%Y-%m-%d"))
                raw_px = r.get("價格")
                is_empty_px = (raw_px is None) or (isinstance(raw_px, float) and np.isnan(raw_px)) or (float(raw_px or 0.0) <= 0.0)
                if sym and (fill_close_btn or is_empty_px):
                    pairs_needed.append((sym, dt_s))

            filled_cnt = 0
            if pairs_needed:
                fetched_closes = fetch_journal_close_prices(tuple(sorted(set(pairs_needed))))
                for r in j_records:
                    sym = str(r.get("股票代號") or "").strip().upper()
                    dt_s = _to_date_str(r.get("日期"), TODAY.strftime("%Y-%m-%d"))
                    raw_px = r.get("價格")
                    is_empty_px = (raw_px is None) or (isinstance(raw_px, float) and np.isnan(raw_px)) or (float(raw_px or 0.0) <= 0.0)
                    if sym and (fill_close_btn or is_empty_px) and (sym, dt_s) in fetched_closes:
                        r["價格"] = fetched_closes[(sym, dt_s)]
                        filled_cnt += 1

            updated_cfg = dict(st.session_state["cfg"])
            updated_cfg["investment_journal"] = j_records
            st.session_state["cfg"] = sanitize_config(updated_cfg)
            save_finance_config(st.session_state["cfg"])
            state.pop("journal_cache", None)
            if fill_close_btn:
                st.toast(f"✅ 已自動帶入 {filled_cnt} 筆當日收盤價（若有誤差可直接修改後再按儲存）！", icon="🔄")
            elif filled_cnt > 0:
                st.toast(f"✅ 已儲存日誌，並自動帶入 {filled_cnt} 筆空白/0元交易之當日收盤價！", icon="📓")
            else:
                st.toast("✅ 個人投資日誌已儲存並重新計算含息淨值與歸因報表！", icon="📓")
            st.rerun()

    if journal_list:
        csv_bytes = pd.DataFrame(journal_list).to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "⬇️ 匯出個人投資日誌 (.csv)",
            data=csv_bytes,
            file_name=f"investment_journal_{TODAY.strftime('%Y%m%d')}.csv",
            mime="text/csv",
            **(STRETCH if is_mobile else {}),
        )

    # ==========================================================
    # 區塊 3：🔍 紀律、帳戶、情緒與資金來源歸因統計
    # ==========================================================
    if not j_bars_df.empty:
        st.divider()
        st.subheader(f"🔍 紀律、帳戶、情緒與資金來源歸因統計 — 【{view_badge}】")
        st.caption("把「不同券商帳戶」、「照紀律下單」與「情緒主觀操作」、以及「自有現金」與「質押借貸」的績效分開檢視。")
        at1, at2, at3, at4, at5, at6 = st.tabs([
            "🏦 帳戶別歸因", "🎯 交易類型歸因", "😄 心情指數歸因", "💳 資金來源歸因",
            "📦 日誌推算持倉與均價", "📡 當下 S 值與後 30D／90D 追蹤"
        ])

        with at1:
            st.dataframe(build_journal_attribution_table(j_bars_df, "帳戶"), **STRETCH, hide_index=True)
        with at2:
            st.dataframe(build_journal_attribution_table(j_bars_df, "交易類型"), **STRETCH, hide_index=True)
        with at3:
            st.dataframe(build_journal_attribution_table(j_bars_df, "心情指數"), **STRETCH, hide_index=True)
        with at4:
            st.dataframe(build_journal_attribution_table(j_bars_df, "資金來源"), **STRETCH, hide_index=True)
        with at5:
            h_rows = j_stats.get("holdings_rows", [])
            if h_rows:
                st.dataframe(pd.DataFrame(h_rows), **STRETCH, hide_index=True)
                st.caption(f"ℹ️ 依【{view_badge}】逐筆買賣推算之各標的剩餘張數、移動平均成本、累計配息與含息損益。")
            else:
                st.info("目前日誌無剩餘持倉。")
        with at6:
            track_cols = ["日期", "帳戶", "買/賣", "股票代號", "交易類型", "資金來源", "價格", "報酬率(%)", "後30D變化(%)", "後90D變化(%)", "台股S值", "美股S值", "台股VIX積分", "美股VXN積分"]
            track_disp = j_bars_df[[c for c in track_cols if c in j_bars_df.columns]].copy()
            track_disp["日期"] = pd.to_datetime(track_disp["日期"]).dt.strftime("%Y-%m-%d")
            st.dataframe(track_disp.sort_values("日期", ascending=False), **STRETCH, hide_index=True)
            st.caption("ℹ️ 系統已自動對齊每筆下單日當時的台美股 S 值與 VIX 恐慌積分；「後30D/90D變化(%)」代表下單後 30 天與 90 天該標的股價漲跌幅。")

        # ==========================================================
        # 區塊 4：🤖 AI 交易行為與紀律覆盤（重點卡片 + 可收合／展開詳細分析）
        # ==========================================================
        st.divider()
        st.subheader(f"🤖 AI 交易行為與紀律覆盤 — 【{view_badge}】")
        st.caption("啟動覆盤後會將交易紀錄和帳戶統計送至 Gemini。")

        ac1, ac2 = st.columns([2.2, 1.0]) if not is_mobile else (st.container(), st.container())
        with ac1:
            run_ai_rev = st.button("🧠 啟動 AI 交易行為與紀律覆盤", type="primary", **STRETCH, key="btn_journal_ai_review")
        with ac2:
            hide_ai_report = st.toggle("📦 收合 AI 報告", value=False, key="toggle_collapse_journal_ai", help="開啟後將整個 AI 覆盤區塊縮小隱藏")

        if run_ai_rev:
            if not HAS_GENAI:
                st.error("尚未安裝 `google-genai` 套件！請確認 `requirements.txt` 包含 `google-genai`。")
            elif not active_api_key:
                st.warning("請先於左側邊欄「顯示與連線設定」輸入 Gemini API Key，或設定 Streamlit Cloud Secrets。")
            else:
                try:
                    client = genai.Client(api_key=active_api_key)
                    j_export = j_bars_df.copy()
                    j_export["日期"] = pd.to_datetime(j_export["日期"]).dt.strftime("%Y-%m-%d")
                    review_payload = {
                        "檢視範圍": view_badge,
                        "組合統計": {k: v for k, v in j_stats.items() if k != "holdings_rows"},
                        "帳戶別歸因": build_journal_attribution_table(j_bars_df, "帳戶").to_dict("records"),
                        "交易類型歸因": build_journal_attribution_table(j_bars_df, "交易類型").to_dict("records"),
                        "心情指數歸因": build_journal_attribution_table(j_bars_df, "心情指數").to_dict("records"),
                        "資金來源歸因": build_journal_attribution_table(j_bars_df, "資金來源").to_dict("records"),
                        "逐筆交易與系統快照": json.loads(j_export.to_json(orient="records", force_ascii=False)),
                    }
                    review_prompt = f"""你是精煉犀利的量化交易覆盤教練。請嚴格根據以下投資日誌與市場位階數據，**禁止任何寒暄或開場白**，直接回傳合法 JSON 物件（不要加 Markdown 標記以外的廢話）。

【投資日誌與歸因數據】
{json.dumps(review_payload, ensure_ascii=False)}

【JSON 輸出格式（繁體中文，務必精簡有力）】
{{
  "discipline_score": 75,
  "one_line_verdict": "一句話點出目前最核心的問題或優勢（35字以內）",
  "top_3_highlights": [
    "重點1（引用具體數字，25字以內）",
    "重點2（引用具體數字，25字以內）",
    "重點3（引用具體數字，25字以內）"
  ],
  "iron_rules_3": [
    "鐵律1（可量化執行條件，25字以內）",
    "鐵律2（可量化執行條件，25字以內）",
    "鐵律3（可量化執行條件，25字以內）"
  ],
  "detail_discipline": "紀律 vs 情緒詳細分析（最多 3 句）",
  "detail_timing": "市場位階 (S值/VIX) 與後 30D/90D 進出場檢討（最多 3 句）",
  "detail_leverage": "資金來源、多帳戶配置與槓桿品質檢核（最多 3 句）"
}}"""
                    with st.spinner("Gemini 正在提煉交易覆盤重點..."):
                        resp_ai, _ = call_gemini_with_retry(client, ai_model_name, review_prompt)
                        raw_txt = (resp_ai.text or "").strip()
                        cleaned_json = raw_txt
                        if "```" in cleaned_json:
                            parts = cleaned_json.split("```")
                            for p in parts:
                                p_strip = p.strip()
                                if p_strip.startswith("json"):
                                    p_strip = p_strip[4:].strip()
                                if p_strip.startswith("{") and p_strip.endswith("}"):
                                    cleaned_json = p_strip
                                    break
                        try:
                            parsed_rev = json.loads(cleaned_json)
                            if isinstance(parsed_rev, dict) and "one_line_verdict" in parsed_rev:
                                st.session_state["journal_ai_review"] = parsed_rev
                            else:
                                st.session_state["journal_ai_review"] = {"raw_text": raw_txt}
                        except Exception:
                            st.session_state["journal_ai_review"] = {"raw_text": raw_txt}
                except Exception as e:
                    st.error(f"呼叫 Gemini API 失敗：{e}")

        rev_obj = st.session_state.get("journal_ai_review")
        if rev_obj and not hide_ai_report:
            if isinstance(rev_obj, dict) and "one_line_verdict" in rev_obj:
                with st.container(border=True):
                    sc_val = rev_obj.get("discipline_score", "—")
                    st.markdown(f"#### ⚡ 覆盤總評（紀律評分：**{sc_val} / 100**）")
                    st.info(f"**{rev_obj.get('one_line_verdict', '')}**")

                    if is_mobile:
                        st.markdown("**🎯 3 大核心診斷**")
                        for it in rev_obj.get("top_3_highlights", []):
                            st.markdown(f"- {it}")
                        st.markdown("**🛡️ 下一階段 3 條交易鐵律**")
                        for idx_r, it in enumerate(rev_obj.get("iron_rules_3", []), 1):
                            st.markdown(f"{idx_r}. {it}")
                    else:
                        rc1, rc2 = st.columns(2)
                        with rc1:
                            st.markdown("**🎯 3 大核心診斷**")
                            for it in rev_obj.get("top_3_highlights", []):
                                st.markdown(f"- {it}")
                        with rc2:
                            st.markdown("**🛡️ 下一階段 3 條交易鐵律**")
                            for idx_r, it in enumerate(rev_obj.get("iron_rules_3", []), 1):
                                st.markdown(f"{idx_r}. {it}")

                with st.expander("📖 展開完整分項深度分析（紀律／位階／資金細節）", expanded=False):
                    st.markdown("**1. 紀律 vs 情緒診斷**\n\n" + str(rev_obj.get("detail_discipline", "無")))
                    st.markdown("**2. 市場位階與進出場檢討**\n\n" + str(rev_obj.get("detail_timing", "無")))
                    st.markdown("**3. 資金來源與槓桿品質檢核**\n\n" + str(rev_obj.get("detail_leverage", "無")))
            else:
                raw_fallback = rev_obj.get("raw_text", str(rev_obj)) if isinstance(rev_obj, dict) else str(rev_obj)
                with st.expander("📋 AI 交易行為覆盤報告（點擊收合／展開）", expanded=True):
                    st.markdown(raw_fallback)
        elif rev_obj and hide_ai_report:
            st.caption("📦 AI 覆盤報告已收合，關閉右上角「📦 收合 AI 報告」即可重新展開。")

    st.stop()

opt_params = {
    "enable_pool_cap": enable_pool_cap, "delev": opt_delev, "relev": opt_relev,
    "harvest_tw": opt_harvest_tw, "harvest_us": opt_harvest_us,
    "rescue1": opt_rescue1, "rescue2": opt_rescue2,
    "dca_bond": dca_bond_th, "dca_1x": dca_1x_th,
    "dca_2x_low": dca_2x_low, "dca_2x_disc": dca_2x_disc,
    "dca_boost": dca_boost_th, "dca_boost_disc": dca_boost_disc
}

if data.empty:
    topbar("暫停計算市場訊號與資產估值")
    st.warning(f"{market_problem}。請稍後按「更新行情」重試。")
    cash_summary()
    st.stop()

latest = data.iloc[-1]
latest_date = data.index[-1].strftime("%Y-%m-%d")
outdated = (TODAY - data.index[-1].date()).days > 8
holding_syms = tuple(sorted({h["代號"] for h in cfg["holdings"] if h.get("代號") and h["持有張數"] > 0}))
with st.spinner("核對持股報價…"):
    market_info = fetch_holding_market_info(holding_syms) if holding_syms else {}

no_quotes = [s for s in holding_syms if market_info.get(s, {}).get("price") is None]
old_quotes = [s for s in holding_syms if s not in no_quotes and
              not 0 <= (TODAY - market_info[s]["date"]).days <= 8]
foreign_quotes = [s for s in holding_syms if not re.fullmatch(r"\d[A-Z0-9]*(?:\.TW|\.TWO)?", s)]
issues = []
if no_quotes:
    issues.append("無報價 " + "、".join(no_quotes))
if old_quotes:
    issues.append("報價日期需確認 " + "、".join(old_quotes))
if foreign_quotes:
    issues.append("請核對幣別與單位 " + "、".join(foreign_quotes) + "（目前以台幣、每張 1,000 股計）")
if issues and cfg["use_real_holdings"] and nav_page in (HOME, FLOW, ADVISOR, PLAN, RETIRE):
    topbar(f"週線截至 {latest_date} · 持股估值暫停")
    st.warning("。".join(issues) + "。請修正資料或重新查詢。暫不顯示淨資產、維持率與交易提示。")
    cash_summary()
    st.stop()

if issues and nav_page != HOME:
    st.warning("。".join(issues) + "。持股估值不完整，請勿依此評估個人風險。")
if outdated and nav_page != HOME:
    st.warning(f"最後完整週線為 {latest_date}，已超過 8 天。以下僅供歷史查閱。")
if (outdated or issues) and nav_page == ADVISOR:
    st.button("更新行情", on_click=refresh_prices)
    st.stop()

if nav_page == TEST:
    if not {"tw_tech", "us_semi"}.issubset(data.columns):
        st.warning("00935 或 00830 行情不足。七檔模型將沿用原程式對應的大盤代理序列，請勿當作完整實績。")
    res_1x, tc_1x = run_backtest(data, "baseline_1x")
    res_2x, tc_2x = run_backtest(data, "baseline_2x")
res_opt, tc_opt = run_backtest(data, "optimized", opt_params)

last_opt = res_opt.iloc[-1]
fx_drop_pct, rate_hike_pct = cfg["fx_drop_pct"], cfg["rate_hike_pct"]
target_mr_pct = float(cfg.get("target_mr_pct", 500))
implied_ltv_pct = (100.0 / target_mr_pct) * 100.0
safe_ltv = cfg["safe_ltv"]
include_2x_base = cfg["include_2x_base"]
include_mort_in_etf_lev = bool(cfg.get("include_mortgage_in_etf_lev", False))

# 擔保品白名單（僅 0050、00662 等 1x 原型核心可計入質押擔保品上限，嚴格排除 00685L、00670L 正二）
PLEDGE_WHITELIST_SYMS = {"0050", "00662", "006208", "VOO", "QQQ", "VT"}


holding_details = []
real_port_val_wan = real_exposure_wan = real_bond_val_wan = real_net_div_yr = real_nhi_fee_yr = 0.0
real_1x_equity_wan = real_2x_equity_wan = 0.0
real_wl_pledge_base_wan = real_non_wl_pledged_wan = real_2x_pledged_wan = 0.0
div_calendar_by_sym = {}

for h in cfg["holdings"]:
    sym = h["代號"]
    lots = h["持有張數"]
    avg_c_h = max(0.0, float(h.get("平均成本", 0.0) or 0.0))
    pledged_lots = min(lots, max(0.0, h.get("質押張數", 0.0)))
    px = market_info.get(sym, {}).get("price") or 0.0
    val_wan = (lots * 1000.0 * px) / 1e4
    cost_wan_h = (lots * 1000.0 * avg_c_h) / 1e4 if avg_c_h > 0 else 0.0
    unreal_pnl_wan = round(val_wan - cost_wan_h, 2) if (avg_c_h > 0 and px > 0) else None
    unreal_roi_pct = round(((px - avg_c_h) / avg_c_h) * 100.0, 2) if (avg_c_h > 0 and px > 0) else None
    pledged_val_wan = (pledged_lots * 1000.0 * px) / 1e4
    local_code = sym.split(".")[0]
    is_2x_item = (h["槓桿倍數"] == "2x") or local_code.endswith("L")
    lev_mult = 2.0 if is_2x_item else 1.0
    is_bond_like = local_code.endswith("B")

    real_port_val_wan += val_wan
    real_exposure_wan += val_wan * lev_mult
    if is_bond_like:
        real_bond_val_wan += val_wan
    elif is_2x_item:
        real_2x_equity_wan += val_wan
    else:
        real_1x_equity_wan += val_wan

    if pledged_lots > 0:
        if is_2x_item:
            real_2x_pledged_wan += pledged_val_wan
            real_non_wl_pledged_wan += pledged_val_wan
        elif local_code in PLEDGE_WHITELIST_SYMS:
            real_wl_pledge_base_wan += pledged_val_wan
        else:
            real_non_wl_pledged_wan += pledged_val_wan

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
    col_status_tag = (
        "🚫 禁止設質(正二)" if (is_2x_item and pledged_lots > 0)
        else ("⚠️ 建議解除設質(留作第1層緩衝)" if (is_bond_like and pledged_lots > 0)
              else ("✅ 白名單原型擔保" if local_code in PLEDGE_WHITELIST_SYMS else ("2x輪動倉(不設質)" if is_2x_item else "1x輔助部位")))
    )
    holding_details.append({
        "代號": sym, "持有張數": lots, "平均成本": round(avg_c_h, 2), "質押張數": pledged_lots,
        "報價日期": str(market_info.get(sym, {}).get("date") or "—"), "最新市價": round(px, 2), "即時市值(萬)": round(val_wan, 1),
        "未實現損益(萬)": unreal_pnl_wan, "未實現報酬率(%)": unreal_roi_pct,
        "質押市值(萬)": round(pledged_val_wan, 1),
        "擔保品屬性": col_status_tag,
        "槓桿倍數": h["槓桿倍數"], "配息頻率": h["配息頻率"],
        "配息月份": ",".join(str(x) for x in payout_months) if payout_months else "無",
        "年化配息率(%)": h["年化配息率(%)"], "年實領股息(萬)": round(net_yr, 2), "二代健保(萬)": round(nhi_yr, 2),
    })

bt_port_val_wan = last_opt["Equity"] / 1e4
bt_val_0050_wan = last_opt["v_tw_1x"] / 1e4
bt_val_bond_wan = last_opt["v_bond"] / 1e4
bt_1x_equity_wan = (last_opt["v_tw_1x"] + last_opt["v_us_1x"]) / 1e4
bt_2x_equity_wan = (last_opt["v_tw_2x"] + last_opt["v_us_2x"]) / 1e4
# 白名單合格擔保品：僅計入 0050 與 00662 原型不動底倉（嚴格排除正二）
bt_wl_pledge_base_wan = (min(last_opt["v_tw_1x"], last_opt["Equity"] * 0.10) + min(last_opt["v_us_1x"], last_opt["Equity"] * 0.10)) / 1e4
bt_exposure_wan = ((last_opt["v_tw_1x"] + last_opt["v_us_1x"] + last_opt["v_bond"]) + (last_opt["v_tw_2x"] + last_opt["v_us_2x"]) * 2.0) / 1e4
bt_gross_0050 = bt_val_0050_wan * (cfg["div_0050_pct"] / 100.0)
bt_nhi_yr = bt_gross_0050 * 0.0211 if (bt_gross_0050 / 2.0) >= 2.0 else 0.0
bt_net_div_yr = (bt_gross_0050 - bt_nhi_yr) + bt_val_bond_wan * (cfg["div_bond_pct"] / 100.0)

use_real = cfg["use_real_holdings"]
if use_real:
    port_val_wan, invest_exposure_wan, pledge_base_wan, val_bond_wan, div_m, nhi_fee_yr, asset_source_label = (
        real_port_val_wan, real_exposure_wan, real_wl_pledge_base_wan, real_bond_val_wan, real_net_div_yr / 12.0, real_nhi_fee_yr, "持股明細與最近報價"
    )
    eq_1x_wan, eq_2x_wan = real_1x_equity_wan, real_2x_equity_wan
    non_wl_pledged_wan, pledged_2x_val_wan = real_non_wl_pledged_wan, real_2x_pledged_wan
else:
    port_val_wan, invest_exposure_wan, pledge_base_wan, val_bond_wan, div_m, nhi_fee_yr, asset_source_label = (
        bt_port_val_wan, bt_exposure_wan, bt_wl_pledge_base_wan, bt_val_bond_wan, bt_net_div_yr / 12.0, bt_nhi_yr, "十年回測期末資產"
    )
    eq_1x_wan, eq_2x_wan = bt_1x_equity_wan, bt_2x_equity_wan
    non_wl_pledged_wan, pledged_2x_val_wan = 0.0, 0.0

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
time_freedom_pct = ((cfg["rent_monthly"] + div_m) / cfg["living_expense"] * 100.0) if cfg["living_expense"] > 0 else 100.0

timeline_10y_df, debt_milestones = build_10y_payment_timeline(cfg["mortgages"], cfg["personal_loans"], other_int_m, horizon_months=120)
peak_pmt_val = float(timeline_10y_df["總月付金"].max())
peak_pmt_ym = timeline_10y_df["總月付金"].idxmax().strftime("%Y-%m")
peak_dti_pct = (peak_pmt_val / total_income_m * 100.0) if total_income_m > 0 else 0.0

# ==========================================================
# 【藍圖核心一】三層資金防火牆（第 0 層緊急預備金 / 第 1 層債務對沖切帳 / 第 2 層自由輪動核心）
# ==========================================================
# 第 0 層：完全隔離的「生活緊急預備金」（不計入 40/40/20 投資池、絕不質押）
monthly_survival_burn_wan = cfg["living_expense"] + total_debt_pmt_m
tier0_req_6m_wan = monthly_survival_burn_wan * 6.0
tier0_req_12m_wan = monthly_survival_burn_wan * 12.0
tier0_cash_wan = cfg["cash_reserve"]
tier0_months_covered = (tier0_cash_wan / monthly_survival_burn_wan) if monthly_survival_burn_wan > 0 else 99.0
tier0_ok_6m = tier0_months_covered >= 6.0
tier0_ok_12m = tier0_months_covered >= 12.0

def positions_by_code(rows, quotes):
    held, free = {}, {}
    for item in rows:
        symbol = item["代號"]
        code = symbol.split(".")[0]
        price_wan = (quotes.get(symbol, {}).get("price") or 0) / 10
        lots = item["持有張數"]
        held[code] = held.get(code, 0) + lots * price_wan
        free[code] = free.get(code, 0) + max(0, lots - item.get("質押張數", 0)) * price_wan
    return held, free


# 第 1 層：債務對沖與還款緩衝池（從 00865B 獨立切帳：12個月信貸本息 + 質押等額現金牆，且質押借款 <= 總投資資產 20%）
held_wan, free_wan = positions_by_code(cfg["holdings"], market_info)
liquid_bond_wan = free_wan.get("00865B", 0.0) if use_real else val_bond_wan
tier1_pl_12m_wan = float(timeline_10y_df["信貸月付"].iloc[:12].sum())
tier1_pledge_match_wan = cfg["pledge_used"]
tier1_reserved_total_wan = tier1_pl_12m_wan + tier1_pledge_match_wan
pledge_to_port_pct = (cfg["pledge_used"] / port_val_wan * 100.0) if port_val_wan > 0 else 0.0
pledge_under_20pct_ok = pledge_to_port_pct <= 20.0
bond_fx_factor = 1.0 - fx_drop_pct / 100.0
bond_after_fx_wan = liquid_bond_wan * bond_fx_factor
bond_reserve_wan = tier1_reserved_total_wan / bond_fx_factor
tier1_bond_cover_ok = bond_after_fx_wan >= tier1_reserved_total_wan
tier1_ok = tier1_bond_cover_ok and pledge_under_20pct_ok

# 第 2 層：雙週量化輪動核心（扣除第 1 層切帳後的超額自由策略子彈）
tier2_free_bond_wan = max(0.0, liquid_bond_wan - bond_reserve_wan)
tier2_core_invest_wan = max(0.0, port_val_wan - bond_reserve_wan)
tier2_target_bond_wan = tier2_core_invest_wan * 0.20
tier2_surplus_bond_wan = max(0.0, tier2_free_bond_wan - tier2_target_bond_wan)

# ==========================================================
# 【藍圖核心二】總槓桿一票否決權（Global Leverage Risk Override）與生命週期閘門
# 公式：真實槓桿倍率 = (原型 ETF 市值 × 1 + 正二 ETF 市值 × 2) / (總投資資產 - 外部總負債)
# ==========================================================
non_house_debt_wan = pl_bal_total + cfg["pledge_used"] + policy_used_total
total_debt_wan = mort_bal_total + non_house_debt_wan
external_invest_debt_wan = total_debt_wan if include_mort_in_etf_lev else non_house_debt_wan
invest_net_equity_wan = port_val_wan - external_invest_debt_wan
global_etf_leverage = (invest_exposure_wan / invest_net_equity_wan) if invest_net_equity_wan > 0 else 9.99

total_assets_wan = port_val_wan + house_val_total + tier0_cash_wan
net_worth_wan = total_assets_wan - total_debt_wan
real_leverage = (invest_exposure_wan + house_val_total) / net_worth_wan if net_worth_wan > 0 else 9.99

fire_target_wan = cfg["living_expense"] * 12.0 * cfg["fire_multiple"]
fire_pct = (net_worth_wan / fire_target_wan * 100.0) if fire_target_wan > 0 else 0.0
if fire_pct < 50.0:
    fire_stage, stage_lev_cap = "第一階段：高速累積期", 1.80
    stage_guide = "生命週期總槓桿上限 1.8x；優先建立第0層與第1層防火牆，低利好債僅買 1x 原型底倉。"
elif fire_pct < 100.0:
    fire_stage, stage_lev_cap = "第二階段：穩健過渡期", 1.50
    stage_guide = "生命週期總槓桿上限 1.5x；逢高收割逐步降低質押比重，拉高 00865B 債務對沖緩衝。"
else:
    fire_stage, stage_lev_cap = "第三階段：淨值達標", 1.20
    stage_guide = "模型槓桿上限 1.2 倍。含房產淨值已達設定目標，請到退休現金流核對未來支出和可用現金。"
target_lev_range = (1.0, stage_lev_cap)

# 總槓桿一票否決權判定：只要真實槓桿倍率 >= 階段上限，鎖死所有加正二指令
leverage_override_locked = (global_etf_leverage >= stage_lev_cap)

# ==========================================================
# 【藍圖核心三】質押健康度監控（500% 理想 / 300% 黃燈 / 250% 紅燈）＋ 雙重股災壓力測試
# ==========================================================
avail_mort_refi = max(0.0, house_val_total * 0.70 - mort_bal_total)
pledge_ceiling_mr_wan = pledge_base_wan / (target_mr_pct / 100.0) if target_mr_pct > 0 else 0.0
avail_pledge_safe = max(0.0, pledge_ceiling_mr_wan - cfg["pledge_used"])
avail_policy = max(0.0, policy_lim_total - policy_used_total)
avail_pl = max(0.0, cfg["salary_monthly"] * 22.0 - pl_bal_total)

# 1) 合格白名單純原型維持率（只計入 0050 / 00662 等原型擔保品）
current_mr = (pledge_base_wan / cfg["pledge_used"] * 100.0) if cfg["pledge_used"] > 0 else 999.0
# 2) 若含非白名單設質（例如誤押正二或債券）的實際帳面維持率
actual_all_pledged_wan = pledge_base_wan + non_wl_pledged_wan
actual_book_mr = (actual_all_pledged_wan / cfg["pledge_used"] * 100.0) if cfg["pledge_used"] > 0 else 999.0

# 維持率三色燈號（500% 理想安全 / 300% 黃燈預警 / 250% 紅燈強制降槓）
mr_missing = bool(use_real and cfg["pledge_used"] > 0 and pledge_base_wan <= 0)
mr_note = ""
if mr_missing:
    current_mr = float("nan")
    mr_note = ("已有質押借款，但持股未填質押張數。請對照券商明細補上張數，或更正借款餘額。"
               if not any(r.get("質押張數", 0) > 0 for r in cfg["holdings"])
               else "已填的擔保品未納入模型。請核對代號與券商實際維持率，勿將未設質部位填入。")
    mr_zone_lvl, mr_zone_badge = "warning", "質押資料待核對"
elif cfg["pledge_used"] <= 0:
    mr_zone_lvl, mr_zone_badge = "success", "無質押負債"
elif current_mr >= 500.0:
    mr_zone_lvl, mr_zone_badge = "success", f"🟢 理想安全水位 ({current_mr:.0f}% ≥ 500%)"
elif current_mr > 350.0:
    mr_zone_lvl, mr_zone_badge = "success", f"🟢 穩健安全區 ({current_mr:.0f}% > 350%)"
elif current_mr >= 300.0:
    mr_zone_lvl, mr_zone_badge = "warning", f"🟡 黃燈預警線 ({current_mr:.0f}%｜低檔改買1x原型)"
elif current_mr >= 250.0:
    mr_zone_lvl, mr_zone_badge = "warning", f"🟠 警戒緩衝區 ({current_mr:.0f}% < 300%黃燈線)"
else:
    mr_zone_lvl, mr_zone_badge = "error", f"🔴 紅燈強制降槓線 ({current_mr:.0f}% < 250%)"

# 雙重股災壓力測試：明日台美股再跌 -20%（正二約跌 -38%）與 -40%（正二約跌 -68%）
crash20_col = pledge_base_wan * 0.80
crash40_col = pledge_base_wan * 0.60
crash20_mr = (crash20_col / cfg["pledge_used"] * 100.0) if cfg["pledge_used"] > 0 else 999.0
crash40_mr = (crash40_col / cfg["pledge_used"] * 100.0) if cfg["pledge_used"] > 0 else 999.0

if mr_missing:
    crash20_mr = crash40_mr = float("nan")
non_2x_other_pledged = max(0.0, non_wl_pledged_wan - pledged_2x_val_wan)
book_crash20_col = crash20_col + pledged_2x_val_wan * 0.62 + non_2x_other_pledged * (1.0 - fx_drop_pct / 200.0)
book_crash40_col = crash40_col + pledged_2x_val_wan * 0.32 + non_2x_other_pledged * (1.0 - fx_drop_pct / 100.0)
book_crash20_mr = (book_crash20_col / cfg["pledge_used"] * 100.0) if cfg["pledge_used"] > 0 else 999.0
book_crash40_mr = (book_crash40_col / cfg["pledge_used"] * 100.0) if cfg["pledge_used"] > 0 else 999.0

margin_call_line_wan = cfg["pledge_used"] * 1.30
crash20_cash_cushion_wan = crash20_col - margin_call_line_wan
crash40_cash_cushion_wan = crash40_col - margin_call_line_wan

stressed_pledge_int = cfg["pledge_used"] * ((cfg["pledge_rate"] + rate_hike_pct) / 100.0) / 12.0
stressed_debt_pmt = stressed_mort_pmt_total + pl_pmt_total + stressed_pledge_int + policy_int_m
stressed_dti = (stressed_debt_pmt / total_income_m * 100.0) if total_income_m > 0 else 0.0
extra_pmt_hike = stressed_debt_pmt - total_debt_pmt_m

stressed_monthly_need = max(0.0, (cfg["living_expense"] + stressed_debt_pmt) - (cfg["salary_monthly"] + cfg["rent_monthly"] * 0.7 + div_m * 0.5))
liquid_buffer_wan = tier0_cash_wan + tier2_free_bond_wan * bond_fx_factor
months_survived = (liquid_buffer_wan / stressed_monthly_need) if stressed_monthly_need > 0 else 99.0

# ==========================================================
# 個人計畫與歷史回測分開。預算最後以元向下取整，交易日誌僅供對帳。
def month_purchases(journal, today):
    spent, incomplete = 0.0, False
    for row in journal:
        if row.get("買/賣") != "買" or row.get("資金來源") == "輪動換倉":
            continue
        date = pd.to_datetime(row.get("日期"), errors="coerce")
        if pd.isna(date):
            incomplete = True
            continue
        if not today.replace(day=1) <= date.date() <= today:
            continue
        sym = str(row.get("股票代號", "")).strip().upper()
        qty, price = float(row.get("張數") or 0), float(row.get("價格") or 0)
        if (not re.fullmatch(r"\d[A-Z0-9]*(?:\.TW|\.TWO)?", sym)
                or not np.isfinite(qty * price * 1000) or qty <= 0 or price <= 0):
            incomplete = True
        else:
            spent += qty * price * 1000
    return int(np.ceil(round(spent, 6))), incomplete


def monthly_rule(score, price, mean, regular, leveraged):
    """沿用五檔回測的月存分類。1.5 倍條件只做標記，不突破個人上限。"""
    if score > dca_bond_th:
        return "00865B", "高檔留短債"
    if score <= dca_boost_th and price < mean * (1 - dca_boost_disc):
        return leveraged, "正二加碼訊號 · 不放大預算"
    if score <= dca_1x_th and price < mean * (1 - dca_2x_disc):
        return leveraged, "低檔正二訊號"
    return regular, "原型 ETF"


def monthly_budget(cap, normal, stressed, spent, paused):
    headroom = max(0, int(np.floor(round(min(normal, stressed) * 10000, 6))))
    envelope = min(int(round(cap * 10000)), headroom)
    return headroom, envelope, 0 if paused else max(0, envelope - spent)


def review_rotation(prefix, row, biweekly, holdings, unlocked, portfolio, bond_available,
                    pause, protect, exposure_room):
    """只列出一個優先複核方向。各市場獨立檢查，沒有合併下單或預借資金。"""
    if pause:
        return "暫停輪動", pause
    tw = prefix == "tw"
    if tw and row["tw_lock"]:
        return "暫緩台股", "本週台股資料觸發原策略的暫停條件。"
    base, double = ("0050", "00685L") if tw else ("00662", "00670L")
    score, ref, ma = row[prefix+"_S"], row["tw_1x" if tw else "qqq"], row[prefix+"_ma20w"]
    high = opt_harvest_tw if tw else opt_harvest_us
    bond = holdings.get("00865B", 0.0)
    from_double = [double, "00631L"] if tw else [double]
    from_base = [base, "006208"] if tw else [base]
    step = portfolio * .05
    if score >= high and bond < portfolio * .20:
        sources, dest, reason = from_double, "00865B", "高檔，短債未達 20%"
        room = min(portfolio * .20 - bond, sum(holdings.get(s, 0) for s in sources) * .25)
    elif biweekly and score >= opt_delev and ref > ma:
        sources, dest, reason = from_double, base, "高檔且站上 20 週均線"
        room = sum(holdings.get(s, 0) for s in sources) - portfolio * .10
    elif score <= opt_rescue1:
        floor = .05 if score <= opt_rescue2 else .10
        sources, dest, reason = ["00865B"], double, f"低檔，保留至少 {floor:.0%} 短債"
        room = min(bond_available, bond - portfolio * floor)
    elif score <= opt_relev and ref < ma:
        if not biweekly:
            return "等待雙週檢查", "位階已符合，這一週先觀察。"
        if bond > portfolio * .20:
            sources, dest, reason = ["00865B"], double, "低於均線且短債超過 20%"
            room = min(bond_available, bond - portfolio * .05)
        else:
            sources, dest, reason = from_base, double, "位階偏低且低於 20 週均線"
            room = sum(holdings.get(s, 0) for s in sources) - portfolio * .10
    elif score >= opt_delev and ref > ma and not biweekly:
        return "等待雙週檢查", "本週未達每週補短債條件。"
    else:
        return "維持觀察", "本週未達可執行的輪動條件。"
    if dest == double and (protect or exposure_room <= step):
        return "暫緩增加正二", protect or "增加 5% 曝險可能觸及階段槓桿上限。"
    available = [s for s in sources if unlocked.get(s, 0) > 0]
    if not available or min(room, step, sum(unlocked.get(s, 0) for s in sources)) < .1:
        return "保留部位", f"{reason}。扣除設質及預留後，{'、'.join(sources)} 可轉出額不足 1,000 元。"
    return f"{' / '.join(available)} → {dest}", reason + "。核對可用部位與交易成本後再決定。"


bond_free_wan = tier2_free_bond_wan if use_real else 0.0
cash_before_div = cfg["salary_monthly"] + cfg["rent_monthly"] - monthly_survival_burn_wan
stress_cash = cash_before_div - extra_pmt_hike
spent_twd, journal_missing = month_purchases(cfg.get("investment_journal", []), TODAY)
month_start = TODAY.replace(day=1)
month_last = (month_start + datetime.timedelta(days=32)).replace(day=1) - datetime.timedelta(days=1)
month_thu = month_last - datetime.timedelta(days=(month_last.weekday() - 3) % 7)
week_date = data.index[-1].date()
month_ready = week_date == month_thu and bool(latest["is_month_end"]) and not outdated
biweekly_now = (len(data) - 1) % 2 == 0
next_check = week_date + datetime.timedelta(days=14 if biweekly_now else 7)
_, _, retire_need = retirement_summary(plan, timeline_10y_df, tier0_cash_wan, monthly_div_totals)
safety_reasons = []
if not use_real:
    safety_reasons.append("請在財務資料切換為實際持股，回測資產僅供研究。")
if outdated or issues or week_date > TODAY:
    safety_reasons.append("請更新行情並核對持股幣別。")
if cfg["living_expense"] <= 0:
    safety_reasons.append("請先填寫每月生活費。")
if not holding_syms:
    safety_reasons.append("尚無持股，請先核對資產資料。")
if mr_missing:
    safety_reasons.append(mr_note)
elif cfg["pledge_used"] and current_mr < 250:
    safety_reasons.append(f"模型維持率 {current_mr:.1f}% 低於 250%，請先比對券商資料。")
if non_wl_pledged_wan > 0 and not mr_missing:
    safety_reasons.append("部分設質部位未計入模型，請核對擔保品。")
if invest_net_equity_wan <= 0 and holding_syms:
    safety_reasons.append("投資淨值未大於零，請先核對負債。")
if not tier0_ok_6m:
    safety_reasons.append(f"六個月生活與還款預備金還差 {tier0_req_6m_wan-tier0_cash_wan:,.2f} 萬。")
if not tier1_bond_cover_ok:
    safety_reasons.append(f"未設質 00865B 扣除匯損後，還款緩衝差 {tier1_reserved_total_wan-bond_after_fx_wan:,.2f} 萬。")
if not pledge_under_20pct_ok:
    safety_reasons.append(f"質押餘額占投資資產 {pledge_to_port_pct:.1f}%，高於模型上限 20%。")
if cash_before_div < 0:
    safety_reasons.append(f"不含預估配息，每月收支缺口 {-cash_before_div:,.2f} 萬。")
elif stress_cash < 0:
    safety_reasons.append(f"升息情境下每月收支缺口 {-stress_cash:,.2f} 萬。")
if plan["drawdown"] and retire_need > .00001:
    safety_reasons.append(f"提領期未來 12 個月尚需備妥 {retire_need:,.2f} 萬。")
signal_pause = safety_reasons[0] if safety_reasons else ""
protect_reason = ""
if plan["drawdown"]:
    protect_reason = "提領模式暫停月存與新增正二。"
elif leverage_override_locked:
    protect_reason = (f"投資淨槓桿 {global_etf_leverage:.2f} 倍已達階段上限 {stage_lev_cap:.1f} 倍。"
                      if invest_net_equity_wan > 0 else "投資淨值未大於零，暫停新增投入。")
elif cfg["pledge_used"] > 0 and current_mr <= 350:
    protect_reason = "模型維持率未高於 350%，先確認質押緩衝。"
budget_reasons = safety_reasons.copy()
if protect_reason and invest_net_equity_wan > 0:
    budget_reasons.append(protect_reason)
if journal_missing:
    budget_reasons.append("本月買入紀錄缺少有效台幣價格或張數，請先核對日誌。")
if not plan["limit"] and not plan["drawdown"]:
    budget_reasons.append("尚未設定每月投入上限。")
headroom_twd, envelope_twd, left_twd = monthly_budget(plan["limit"], cash_before_div, stress_cash,
                                                     spent_twd, bool(budget_reasons or plan["drawdown"]))
reviews = {p: review_rotation(p, latest, biweekly_now, held_wan, free_wan, port_val_wan,
                              bond_free_wan, signal_pause, protect_reason,
                              stage_lev_cap * invest_net_equity_wan - invest_exposure_wan)
           for p in ("tw", "us")}
tw_sig_txt, us_sig_txt = (" · ".join(reviews[p]) for p in ("tw", "us"))


# 【藍圖核心五】牛市超額收割自動提領現金流（Synthetic Dividend 三道安全閘門 ＋ 提領閥）
# ==========================================================
enable_bull_withdraw = bool(cfg.get("enable_bull_harvest_withdraw", True))
withdraw_alpha_pct = float(cfg.get("harvest_withdraw_ratio", 50))
withdraw_alpha = withdraw_alpha_pct / 100.0
withdraw_purpose_note = str(cfg.get("withdraw_target_purpose") or "未指定").strip()

# 估算過去 10 年以目前部位規模按比例換算的「年均牛市自製股息（萬/月）」

est_synth_div_m_wan = 0.0
if enable_bull_withdraw and nav_page in (FLOW, ADVISOR):
    res_opt_synth_ref, _ = run_backtest(data, "optimized", opt_params, harvest_withdraw_ratio=withdraw_alpha)
    bt_synth_yrs = max(1.0, (res_opt_synth_ref.index[-1] - res_opt_synth_ref.index[0]).days / 365.25)
    bt_synth_end_tot = float(res_opt_synth_ref["Equity"].iloc[-1] + res_opt_synth_ref["Withdrawn"].iloc[-1])
    bt_synth_wd_rate_yr = (float(res_opt_synth_ref["Withdrawn"].iloc[-1]) / bt_synth_yrs / bt_synth_end_tot) if bt_synth_end_tot > 0 else 0.0
    est_synth_div_m_wan = round((port_val_wan * bt_synth_wd_rate_yr) / 12.0, 2) if enable_bull_withdraw else 0.0


# 三道安全閘門即時檢核
gate1_bull_signal = (latest["tw_S"] >= opt_harvest_tw) or (latest["us_S"] >= opt_harvest_us)
gate2_firewall_full = tier1_ok
gate3_buffer_surplus = (tier2_surplus_bond_wan > 0.5) and (not leverage_override_locked) and (cfg["pledge_used"] == 0 or current_mr >= 350.0)
bull_withdraw_ready = not signal_pause and enable_bull_withdraw and gate1_bull_signal and gate2_firewall_full and gate3_buffer_surplus
bull_withdraw_now_wan = round(tier2_surplus_bond_wan * withdraw_alpha, 1) if bull_withdraw_ready else 0.0
diff_tw = (latest["tw_1x"] / latest["tw_ma20w"] - 1) * 100
diff_us = (latest["qqq"] / latest["us_ma20w"] - 1) * 100

weighted_debt_rate = (
    (
        mort_bal_total * avg_mort_rate
        + pl_bal_total * avg_pl_rate
        + cfg["pledge_used"] * cfg["pledge_rate"]
        + policy_used_total * avg_policy_rate
    ) / total_debt_wan
    if total_debt_wan > 0
    else 0.0
)
has_bad_debt_to_swap = bool(pl_bal_total > 0 and (avg_pl_rate - min(avg_mort_rate, cfg["pledge_rate"]) >= 0.5))

ll_line1_ok = not leverage_override_locked
ll_line2_ok = (cfg["pledge_used"] == 0) or (current_mr >= 300.0 and crash40_mr >= 150.0)
ll_line2_ideal = (cfg["pledge_used"] == 0) or (current_mr >= 500.0)
ll_line3_ok = not mr_missing and non_wl_pledged_wan == 0
ll_line4_ok = tier0_ok_6m and tier1_ok
ll_line5_ok = (not has_bad_debt_to_swap) and (weighted_debt_rate <= 3.5 or total_debt_wan == 0)

leveraged_life_checks = [
    {
        "防線": "① 總槓桿一票否決閘門",
        "核心心法": f"真實槓桿=(1x+2x曝險)÷(投資資產-外部負債)，{fire_stage}上限 {stage_lev_cap:.1f}x",
        "目前現況": f"{global_etf_leverage:.2f}x（上限 {stage_lev_cap:.1f}x）",
        "狀態": "🟢 通過（允許正常輪動）" if ll_line1_ok else "⛔ 超標（一票否決加正二）",
        "pass": ll_line1_ok,
    },
    {
        "防線": "② 質押維持率 500%/300%/250% 防線",
        "核心心法": "500% 理想安全｜300% 黃燈預警｜250% 紅燈強制降槓（不等130%追繳）",
        "目前現況": mr_note or ("無質押負債" if cfg["pledge_used"] == 0 else f"平時 {current_mr:.0f}% ／ 股災-20%→{crash20_mr:.0f}% ／ -40%→{crash40_mr:.0f}%"),
        "狀態": "待核對" if mr_missing else "🟢 理想安全 (≥500%)" if ll_line2_ideal else ("🟢 安全緩衝 (≥300%)" if ll_line2_ok else ("🟡 低於300%黃燈" if current_mr >= 250.0 else "🔴 破250%強制降槓")),
        "pass": ll_line2_ok,
    },
    {
        "防線": "③ 擔保品白名單防呆（依模型清單）",
        "核心心法": "嚴格排除 00685L/00670L 正二與第1層對沖短債，避免雙重槓桿斷頭",
        "目前現況": f"白名單原型擔保 {pledge_base_wan:,.1f} 萬（非白名單設質 {non_wl_pledged_wan:,.1f} 萬）",
        "狀態": "待核對" if mr_missing else "🟢 白名單純淨" if ll_line3_ok else "🚫 偵測到非白名單設質",
        "pass": ll_line3_ok,
    },
    {
        "防線": "④ 三層資金防火牆（第0+1層隔離）",
        "核心心法": "第0層活存6~12月＋第1層短債切帳（質押等額＋12月信貸本息，質押≤20%總資產）",
        "目前現況": f"第0層 {tier0_months_covered:.1f} 個月｜第1層切帳需 {tier1_reserved_total_wan:,.1f} 萬（短債折價後 {bond_after_fx_wan:,.1f} 萬）",
        "狀態": "🟢 防火牆完整" if ll_line4_ok else "🟡 防火牆緩衝不足",
        "pass": ll_line4_ok,
    },
    {
        "防線": "⑤ 好債置換壞債（正利差紀律）",
        "核心心法": "優先清償高息信貸，以低利房貸／質押鎖住長期正利差",
        "目前現況": f"全體負債加權利率 {weighted_debt_rate:.2f}%" + ("（尚有高息信貸可置換）" if has_bad_debt_to_swap else "（無高息壞債）"),
        "狀態": "🟢 結構健康" if ll_line5_ok else "🟡 有高息壞債可優化",
        "pass": ll_line5_ok,
    },
]
leveraged_life_pass_cnt = sum(1 for x in leveraged_life_checks if x["pass"])

family_spof_report = f"""============================================================
👨‍👩‍👧‍👦 家庭資產負債總表與緊急清償 SOP（防單點失效備忘卡）
週線基準日：{latest_date} ｜ {source_tag} ｜ {asset_source_label}（試算值，依券商合約確認）
============================================================

【一、三層資金防火牆總覽（單位：萬元 TWD）】
1. 第 0 層｜生活緊急預備金（完全隔離，絕不質押、不進股市）：
   - 存放說明：{cfg.get('emergency_bank_note', '高利活存主帳戶')}
   - 目前金額：{tier0_cash_wan:,.1f} 萬元（每月基本生活費 {cfg['living_expense']:,.1f} 萬 + 貸款月付 {total_debt_pmt_m:,.2f} 萬 = {monthly_survival_burn_wan:,.2f} 萬/月）
   - 可支撐月數：{tier0_months_covered:.1f} 個月（6個月門檻 {tier0_req_6m_wan:,.1f} 萬 ／ 12個月理想 {tier0_req_12m_wan:,.1f} 萬）

2. 第 1 層｜債務對沖與還款緩衝池（由 00865B 短債獨立切帳）：
   - 未來 12 個月信貸本息預留：{tier1_pl_12m_wan:,.1f} 萬元
   - 質押借款等額現金牆：{tier1_pledge_match_wan:,.1f} 萬元（佔投資資產 {pledge_to_port_pct:.1f}%，上限 20%）
   - 第 1 層合計應切帳保留：{tier1_reserved_total_wan:,.1f} 萬元（未設質 00865B {liquid_bond_wan:,.1f} 萬，計入匯損後 {bond_after_fx_wan:,.1f} 萬）

3. 第 2 層｜雙週量化輪動核心（台股40% / 美股40% / 策略短債20%）：
   - 投資資產總市值：{port_val_wan:,.1f} 萬元（1x原型 {eq_1x_wan:,.1f} 萬 ／ 2x正二 {eq_2x_wan:,.1f} 萬 ／ 短債 {val_bond_wan:,.1f} 萬）
   - 扣除第 1 層切帳後之超額自由短債子彈：{tier2_free_bond_wan:,.1f} 萬元
   - 系統真實槓桿倍率：{global_etf_leverage:.2f}x（{fire_stage}上限 {stage_lev_cap:.1f}x）

【二、各券商帳戶與現有持股明細】
- 往來券商帳戶：{', '.join(cfg.get('investment_accounts', []))}
""" + "\n".join(
    [f"  * {x['代號']}：持有 {x['持有張數']:g} 張（市值 {x['即時市值(萬)']:,.1f} 萬）｜質押 {x['質押張數']:g} 張｜{x['擔保品屬性']}" for x in holding_details]
) + f"""

【三、質押健康度與雙重股災壓力測試】
- 合格白名單原型擔保品（依模型清單）：{pledge_base_wan:,.1f} 萬元
- 目前股票質押借款：{cfg['pledge_used']:,.1f} 萬元（年利率 {cfg['pledge_rate']:.2f}%）
- 模型維持率　{mr_note or ('無質押借款' if not cfg['pledge_used'] else f'{current_mr:.1f}%')}
- 白名單擔保品下跌情境　{('暫不適用' if mr_missing or not cfg['pledge_used'] else f'下跌 20% 後為 {crash20_mr:.1f}% ／ 下跌 40% 後為 {crash40_mr:.1f}%')}
- 模型門檻僅供比較，請依券商明細與借貸合約確認整戶維持率。

【四、逐筆負債與月付金明細】
- 房貸合計：剩餘本金 {mort_bal_total:,.1f} 萬｜目前月付 {mort_pmt_total:,.2f} 萬（寬限期後 {mort_post_grace_total:,.2f} 萬）
""" + "\n".join(
    [f"  * {m['名稱']}：剩餘 {m['rem_bal']:,.1f} 萬｜利率 {m['年利率(%)']:.2f}%｜月付 {m['cur_pmt']:,.2f} 萬｜寬限期至 {m['grace_end_ym']}" for m in mort_details]
) + f"""
- 信貸合計：剩餘本金 {pl_bal_total:,.1f} 萬｜目前月付 {pl_pmt_total:,.2f} 萬
""" + "\n".join(
    [f"  * {p['名稱']}：剩餘 {p['rem_bal']:,.1f} 萬｜利率 {p['年利率(%)']:.2f}%｜月付 {p['cur_pmt']:,.2f} 萬｜清償日 {p['maturity_ym']}" for p in pl_details]
) + f"""
- 保單貸款合計：已借 {policy_used_total:,.1f} 萬 / 總額度 {policy_lim_total:,.1f} 萬

【五、家人緊急處置標準作業程序（SOP）】
- 緊急聯絡備忘：{cfg.get('emergency_contact', '')}
- 步驟 1（日常生活費）：優先動用「第 0 層高利活存預備金」，切勿在股市大跌時急售 0050 或 00662。
- 步驟 2（質押警示）：低於模型 250% 時先向券商確認實際維持率、應付金額、期限與交割時間。
- 步驟 3（嚴禁事項）：絕對不可將 00685L、00670L 等兩倍槓桿 ETF 拿去辦理股票質押。
============================================================
"""

financial_snapshot = {
    "資料日期": latest_date,
    "檔案類別": source_tag,
    "個人提示狀態": signal_pause or protect_reason or "資料可供試算",
    "本月規劃": {"可再編列元": left_twd, "限制": budget_reasons, "月末週線已完成": bool(month_ready),
                 "提領優先": plan["drawdown"], "退休情境12個月需補萬元": round(retire_need, 2)},
    "資產計算口徑": asset_source_label,
    "是否月底存股週": bool(latest["is_month_end"]),
    "三層資金防火牆_萬元": {
        "第0層_生活緊急預備金_完全隔離": round(tier0_cash_wan, 1),
        "第0層_每月生活與負債支出": round(monthly_survival_burn_wan, 2),
        "第0層_可支撐月數": round(tier0_months_covered, 1),
        "第1層_12個月信貸本息預留": round(tier1_pl_12m_wan, 1),
        "第1層_質押等額現金牆": round(tier1_pledge_match_wan, 1),
        "第1層_應切帳短債總額": round(tier1_reserved_total_wan, 1),
        "第1層_質押佔投資資產比例(%)": round(pledge_to_port_pct, 1),
        "第2層_超額自由00865B子彈": round(tier2_free_bond_wan, 1),
        "第2層_突破20%溢出短債": round(tier2_surplus_bond_wan, 1),
        "第2層_核心輪動池淨值": round(tier2_core_invest_wan, 1),
        "牛市超額收割提領閥狀態": "🟢 三道閘門全開（可提領）" if bull_withdraw_ready else "🔒 關閉中（未同時滿足高檔S值與20%短債溢出）",
        "本期建議自製股息提領(萬)": bull_withdraw_now_wan,
        "歷史回測推算月均自製股息(萬)": est_synth_div_m_wan,
        "提領資金預設用途": withdraw_purpose_note,
    },
    "市場位階與訊號": {
        "台股0050_S值": round(float(latest["tw_S"]), 2),
        "台股距20W均線(%)": round(float(diff_tw), 1),
        "台股系統指令": tw_sig_txt,
        "台股VIX恐慌積分_風控參考": None if pd.isna(latest["tw_vix_S"]) else round(float(latest["tw_vix_S"]), 2),
        "美股QQQ_S值": round(float(latest["us_S"]), 2),
        "美股距20W均線(%)": round(float(diff_us), 1),
        "美股系統指令": us_sig_txt,
        "美股VXN恐慌積分_風控參考": None if pd.isna(latest["us_vix_S"]) else round(float(latest["us_vix_S"]), 2),
    },
    "資產總覽_萬元": {
        "股票ETF總市值": round(port_val_wan, 1),
        "合格白名單原型擔保品市值_僅0050與00662": round(pledge_base_wan, 1),
        "非白名單設質市值_警示": round(non_wl_pledged_wan, 1),
        "房屋總估值": round(house_val_total, 1), "手頭現金預備金_第0層": tier0_cash_wan,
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
        "被動收入覆蓋負債率(%)": round(passive_cov_pct, 1), "時間自由度_被動收入佔生活費(%)": round(time_freedom_pct, 1),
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
        "股票質押": f"已借 {cfg['pledge_used']}萬 / 利率 {cfg['pledge_rate']}% / 目標維持率{target_mr_pct:g}%(等效{implied_ltv_pct:.1f}%)反推可借上限 {pledge_ceiling_mr_wan:,.1f}萬，剩餘可用 {avail_pledge_safe:,.1f}萬",
        "保單明細": cfg["policy_loans"], "房貸總增貸空間(7成)": round(avail_mort_refi, 1),
    },
    "槓桿與雙重股災壓力測試": {
        "系統真實槓桿倍率_ETF淨值口徑": round(global_etf_leverage, 2),
        "總槓桿一票否決是否觸發": bool(leverage_override_locked),
        "含房產整體真實槓桿倍數": round(real_leverage, 2),
        "FIRE階段與達成率": f"{fire_stage} ({fire_pct:.1f}% / 目標 {fire_target_wan:,.0f}萬)",
        "本階段生命週期槓桿上限": stage_lev_cap,
        "升息幅度(%)": rate_hike_pct, "升息後DTI(%)": round(stressed_dti, 1),
        "目標安全維持率(%)": round(target_mr_pct, 1),
        "反推質押可借上限(萬)": round(pledge_ceiling_mr_wan, 1),
        "平時質押維持率(%)": "無質押" if cfg["pledge_used"] == 0 else "待核對" if mr_missing else round(current_mr, 1),
        "白名單擔保品跌20%_模型維持率(%)": "無質押" if cfg["pledge_used"] == 0 else "待核對" if mr_missing else round(crash20_mr, 1),
        "白名單擔保品跌40%_模型維持率(%)": "無質押" if cfg["pledge_used"] == 0 else "待核對" if mr_missing else round(crash40_mr, 1),
        "三重壓力下預備金可撐月數": round(months_survived, 1),
    },
    "槓桿人生五道生存防線_Will黃士豪核心原則": [
        {"防線": x["防線"], "目前現況": x["目前現況"], "狀態": x["狀態"]} for x in leveraged_life_checks
    ]
}

# 6. 總覽只呈現一個優先項目。風險檢查與行情訊號分開，便於核對。
def market_label(prefix):
    score = latest[prefix + "_S"]
    price = latest["tw_1x" if prefix == "tw" else "qqq"]
    mean = latest[prefix + "_ma20w"]
    if score >= (opt_harvest_tw if prefix == "tw" else opt_harvest_us):
        return "極高檔", "warn"
    if score >= opt_delev and price > mean:
        return "高檔", "warn"
    if score <= opt_rescue2:
        return "極低檔", "blue"
    if score <= opt_rescue1:
        return "低檔", "blue"
    if score <= opt_relev and price < mean:
        return "中低檔", "blue"
    return "觀望區", ""


def priority():
    if mr_missing:
        return "warn", "資料待核對", "先核對質押明細", mr_note
    if cfg["pledge_used"] > 0 and current_mr < 250:
        return "bad", "質押警示", "先核對質押與還款安排", (
            f"白名單維持率 {current_mr:.1f}% 低於模型紅線 250%。請先核對券商擔保品與實際維持率，再檢查還款資金。")
    if non_wl_pledged_wan > 0:
        return "bad", "擔保品警示", "確認白名單外的質押", (
            f"有 {non_wl_pledged_wan:,.1f} 萬元設質資產未列入模型擔保品。請比對持股明細與券商紀錄。")
    if not cfg["living_expense"]:
        return "blue", "設定待補", "先填寫每月生活費", "填寫收支、持股與貸款後，就能試算目標金額、現金流與預備金。"
    if free_cf_m < 0:
        return "warn", "現金流不足", "先檢查每月收支缺口", f"每月支出比收入多 {-free_cf_m:,.2f} 萬元。到「個人金流與負債」核對月付金與還款高峰。"
    if cfg["pledge_used"] and current_mr <= 350:
        return "warn", "質押預警", "檢查下跌後的維持率", f"目前 {current_mr:.1f}%，已進入模型的槓桿限制區。下方可試算市場跌幅對擔保品的影響。"
    if not tier0_ok_6m:
        return "warn", "預備金不足", "先核對生活預備金", f"以目前生活費與還款支出估算，距離 6 個月預備金還差 {tier0_req_6m_wan-tier0_cash_wan:,.1f} 萬元。"
    if not tier1_ok:
        reason = (f"未設質 00865B 扣除匯損後，距還款預留額還差 {tier1_reserved_total_wan-bond_after_fx_wan:,.1f} 萬元。"
                  if not tier1_bond_cover_ok else f"質押借款占投資資產 {pledge_to_port_pct:.1f}%，高於模型上限 20%。")
        return "warn", "緩衝不足", "先確認還款預留額", reason + "請核對質押餘額與信貸月付金。"
    if outstanding_input:
        return "blue", "尚無持股", "加入第一筆持股", "可手動填寫代號與張數，或從券商截圖匯入。尚無持股時，市場訊號僅供查閱。"
    if invest_net_equity_wan <= 0:
        return "bad", "淨值警示", "先核對投資資產與負債", "投資淨值小於或等於零，無法計算槓桿倍數。模型暫停增加槓桿。"
    if outdated:
        return "warn", "資料待更新", "先更新市場行情", f"完整週線停在 {latest_date}。以下顯示歷史位階，暫停本週輪動提示。"
    if leverage_override_locked:
        return "warn", "槓桿限制", "檢查投資槓桿", f"目前 {global_etf_leverage:.2f} 倍，已達本階段 {stage_lev_cap:.1f} 倍上限。暫停月存編列與新增正二部位。"
    if plan["drawdown"]:
        return "blue", "提領模式", "檢查未來 12 個月現金需求", f"保留六個月預備金後，試算還需備妥 {retire_need:,.2f} 萬元。月存與新增正二已暫停。"
    if signal_pause:
        return "warn", "計畫暫停", "先確認本月資金條件", signal_pause
    if bull_withdraw_ready and bull_withdraw_now_wan >= .5:
        return "", "提領試算", "檢視高檔提領條件", f"依 {withdraw_alpha_pct:g}% 分流設定，試算金額 {bull_withdraw_now_wan:,.1f} 萬元。請到金流頁確認三項條件。"
    active = [nm for nm,p in (("台股","tw"),("美股","us")) if "→" in reviews[p][0]]
    if active:
        return "blue", "輪動檢查", "檢視本週輪動條件", "、".join(active) + "有可複核的輪動方向。請確認可用部位和交易成本。"
    if month_ready:
        return "blue", "月底存股週", "核對本月投入預算", "本月最後一根完整週線已更新，請比對已買金額和可用餘額。"
    return "", "本週觀察", "本週暫無輪動方向", "請到每月存股與輪動查看未達條件的原因，並核對本月預算。"


def hero():
    tone, badge, action, description = priority()
    pct = min(100.0,max(0.0,fire_pct)) if fire_target_wan else 0
    pct_label = f"{fire_pct:,.1f}%" if fire_target_wan and -1000 < fire_pct < 1000 else ("—" if not fire_target_wan else f"{fire_pct:,.0f}%")
    gap = fire_target_wan - net_worth_wan
    target_text = (f"距目標 {gap:,.0f} 萬" if gap > 0 else "已達設定金額") if fire_target_wan else "尚未設定生活費"
    # 裝飾等高線與實際進度環分開，環形只編碼設定目標的達成率。
    lines = "".join(f'<path d="M 180 {239+i*4} C 540 {120+i*6}, 620 {290-i*4}, 1040 {16+i*7}"/>' for i in range(23))
    html(f"""<section class="ff-hero" aria-label="本週重點">
<svg class="ff-art" viewBox="0 0 1000 200" preserveAspectRatio="none" aria-hidden="true">
<g fill="none" stroke="#87ebd9" stroke-width="0.75" opacity=".12">{lines}</g></svg>
<div><div class="ff-row"><span class="ff-pill {tone}">{badge}</span>
<span style="font-size:.82rem;color:#c6e2e5">{'範例試算' if is_demo else '本週重點'}</span></div>
<div class="ff-priority">{escape(action)}</div><div class="ff-small">{escape(description)}</div></div>
<div class="ff-goal"><div class="ff-ring"><svg viewBox="0 0 112 112" aria-hidden="true">
<circle cx="56" cy="56" r="49" fill="none" stroke="#ffffff29" stroke-width="8"/>
<circle cx="56" cy="56" r="49" pathLength="100" transform="rotate(-90 56 56)" fill="none" stroke="#79efd1" stroke-width="8" stroke-linecap="{'round' if pct else 'butt'}" stroke-dasharray="{pct:.3f} 100"/></svg>
<b style="font-size:{'0.80rem' if len(pct_label)>6 else '1.08rem'}">{pct_label}</b></div>
<div><div class="ff-small">財富自由進度 · 含房產</div><strong>淨資產 {net_worth_wan:,.0f} 萬</strong>
<div class="ff-small">{target_text}</div></div></div></section>""")


def dashboard_metrics():
    has_pledge = cfg["pledge_used"] > 0
    mr_tone = "warn" if mr_missing else "bad" if current_mr < 250 else ("warn" if current_mr <= 350 else "")
    values = [
        ("cash","每月自由現金流",f"{free_cf_m:+,.2f}","萬",f"收入 {total_income_m:,.2f}（含月均股息）· 支出 {monthly_survival_burn_wan:,.2f} 萬","bad" if free_cf_m<0 else ""),
        ("vault","生活預備金",f"{tier0_months_covered:.1f}" if monthly_survival_burn_wan else "—","個月",
         f"活存 {tier0_cash_wan:,.1f} 萬 · 目標 6 個月","blue" if tier0_ok_6m else "warn"),
        ("shield","模型維持率","待核對" if mr_missing else f"{current_mr:,.1f}" if has_pledge else "無質押","%" if has_pledge and not mr_missing else "",
         "請比對券商質押明細" if mr_missing else f"下跌 40% 後為 {crash40_mr:,.1f}%" if has_pledge else "目前沒有質押借款",mr_tone),
        ("lever","投資淨槓桿",f"{global_etf_leverage:.2f}" if invest_net_equity_wan > 0 else "—","倍",
         f"階段上限 {stage_lev_cap:.1f} 倍" if invest_net_equity_wan>0 else "投資淨值未大於零",
         "warn" if leverage_override_locked and not outstanding_input else "blue"),
    ]
    cards = "".join(f'<div class="ff-tile"><div class="ff-khead"><div class="ff-kicon {tone}">{icon(glyph)}</div>{label}</div>'
                    f'<div class="ff-value">{v}<span>{unit}</span></div><div class="ff-small">{detail}</div></div>'
                    for glyph,label,v,unit,detail,tone in values)
    html(f'<div class="ff-grid">{cards}</div>')


def sparkline(series, prefix, color):
    s = series.tail(26).dropna()
    if len(s)<2:
        return ""
    # 兩張迷你圖用相同的 -3.5～+3.5 刻度，虛線為 0。時間軸以真實週距計。
    x = (s.index-s.index[0]).days / max(1, (s.index[-1]-s.index[0]).days) * 492 + 4
    y = 42 - s.to_numpy(dtype=float).clip(-3.5,3.5) * 11
    pts = " ".join(f"{a:.1f},{b:.1f}" for a,b in zip(x,y))
    return (f'<svg class="ff-chart" viewBox="0 0 500 84" preserveAspectRatio="none" role="img" aria-label="最近 {len(s)} 週綜合積分，虛線為零">'
            f'<defs><linearGradient x1="0" y1="0" x2="0" y2="1" id="area-{prefix}"><stop stop-color="{color}" stop-opacity=".19"/>'
            f'<stop offset="1" stop-color="{color}" stop-opacity=".01"/></linearGradient></defs>'
            f'<path d="M0 42H500" stroke="#92a6b8" stroke-dasharray="4 5" stroke-opacity=".65"/>'
            f'<polygon points="4,84 {pts} 496,84" fill="url(#area-{prefix})"/>'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.4" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>'
            f'<circle cx="496" cy="{y[-1]:.1f}" r="3.7" fill="{color}"/></svg>')


def market_card(name, prefix, diff, color):
    label, tone = market_label(prefix)
    scores = data[prefix+"_S"]
    recent = scores.tail(26)
    delta = float(scores.iloc[-1]-scores.iloc[-2])
    return (f'<div class="ff-tile"><div class="ff-head first">{name}<span class="ff-pill {tone}">{label}</span></div>'
            f'<div class="ff-between" style="align-items:baseline"><div class="ff-value">{scores.iloc[-1]:+.2f}<span>綜合積分 S</span></div>'
            f'<span class="ff-small">距 20 週均線 {diff:+.1f}%</span></div>'
            + sparkline(scores,prefix,color) +
            f'<div class="ff-between ff-small"><span>{recent.index[0]:%m/%d} – {recent.index[-1]:%m/%d}</span>'
            f'<span>較上週 {delta:+.2f}</span></div></div>')


def funding(label, actual, target, note):
    progress = min(100, max(0, actual/target*100)) if target>0 else 0
    goal = f" / {target:,.1f} 萬" if target > 0 else " 萬"
    tone = "warn" if actual<target else ""
    return (f'<div><div class="ff-khead">{label}</div><div class="ff-value">{actual:,.1f}<span>{goal}</span></div>'
            f'<div class="ff-line"><i class="{tone}" style="width:{progress:.2f}%"></i></div><div class="ff-small">{note}</div></div>')


def stress_test():
    if mr_missing:
        st.info(mr_note)
        return
    if not cfg["pledge_used"]:
        st.info("目前沒有質押借款，不需計算維持率。")
        return
    st.caption("調整白名單擔保品的跌幅，試算對維持率的影響。借款餘額固定，試算不會改動持股或借款。")
    drop = st.slider("白名單擔保品下跌幅度（%）", 0, 80, 30, 5, key="home_drop")
    after = pledge_base_wan * (1-drop/100)
    stress_ratio = after / cfg["pledge_used"] * 100
    render_metrics([("壓力後維持率", f"{stress_ratio:,.1f}%"),
                    ("壓力後擔保市值", f"{after:,.1f} 萬"),
                    ("距模型 130% 的差額", f"{after-margin_call_line_wan:+,.1f} 萬")])
    stress_rows = [{"擔保品情境":label, "維持率":f"{ratio:,.1f}%", "距 130% 差額":f"{amt:+,.1f} 萬"}
                   for label,ratio,amt in (("目前",current_mr,pledge_base_wan-margin_call_line_wan),
                                           ("下跌 20%",crash20_mr,crash20_cash_cushion_wan),
                                           ("下跌 40%",crash40_mr,crash40_cash_cushion_wan))]
    st.dataframe(pd.DataFrame(stress_rows),hide_index=True,**STRETCH)
    st.caption(f"模型目標 {target_mr_pct:g}%，低於 250% 為紅燈。130% 只作模型比較，請以券商合約為準。白名單包含 " + "、".join(sorted(PLEDGE_WHITELIST_SYMS)) + "。")
    if non_wl_pledged_wan > 0:
        st.warning(f"另有非白名單擔保品 {non_wl_pledged_wan:,.1f} 萬元。若併入模型的重跌情境，帳面維持率為 {book_crash40_mr:.1f}%。")


def pledge_check():
    with st.expander("核對質押張數與借款餘額", expanded=False):
        st.caption("依券商設質明細填寫，1 張為 1,000 股。模型只計入清單內的原型 ETF，券商維持率請以對帳單為準。")
        with st.form(f"pledge_fix_{state.edit_rev}"):
            debt = st.number_input("質押借款餘額（萬）", 0., 5000., float(cfg["pledge_used"]), .1,
                                   key=f"fix_debt_{state.edit_rev}")
            rows = deepcopy(cfg["holdings"])
            choices = [i for i, h in enumerate(rows) if h["持有張數"] > 0]
            cols = st.columns(1 if is_mobile else 2)
            for n, i in enumerate(choices):
                row = rows[i]
                sym, total = row["代號"], float(row["持有張數"])
                eligible = sym.split(".")[0] in PLEDGE_WHITELIST_SYMS and row["槓桿倍數"] != "2x"
                note = "計入模型" if eligible else "模型外"
                row["質押張數"] = cols[n % len(cols)].number_input(
                    f"{sym} · 持有 {total:g} 張 · {note}", 0., total,
                    float(row.get("質押張數", 0)), .001, format="%.3f", key=f"fix_lots_{state.edit_rev}_{i}")
            if st.form_submit_button("更新質押資料", type="primary"):
                try:
                    updated = validate_profile({**cfg, "holdings": rows, "pledge_used": debt})
                except (TypeError, ValueError, OverflowError) as exc:
                    st.error(f"資料尚未更新。{exc}")
                else:
                    save_finance_config(updated)
                    state.edit_rev += 1
                    state.saved_note = "已更新質押明細。請核對總覽的模型維持率和券商資料。"
                    st.rerun()
        st.button("前往編輯完整持股", key="pledge_edit", on_click=go_to, args=(EDIT,))


def home_plan():
    if not use_real:
        return
    if plan["drawdown"]:
        msg = "提領模式 · 月存暫停"
    elif not plan["limit"] and not safety_reasons and not protect_reason:
        msg = "設定本月存股預算"
    elif budget_reasons:
        msg = "本月存股暫停 · 查看原因"
    else:
        msg = f"本月可再編列 {left_twd:,} 元" if left_twd > 0 else "本月預算已用完或無餘裕"
    retirement = "試算退休後的現金流"
    if plan["expense"] or cfg["living_expense"]:
        retirement = f"退休試算 · 一年需補 {retire_need:,.2f} 萬" if retire_need > .00001 else "退休試算 · 12 個月現金足夠"
    a, b = st.columns(2)
    a.button(msg, icon=":material/event_repeat:", on_click=go_to, args=(PLAN,), key="home_plan", **STRETCH)
    b.button(retirement, icon=":material/savings:", on_click=go_to, args=(RETIRE,), key="home_retire", **STRETCH)


def monthly_screen(left, row, tw_share):
    # 同時檢查兩組部位，避免分別通過但合計突破上限。
    tw = left * tw_share // 100
    amounts = [tw, left - tw]
    groups = [("台股", "tw", "0050", "00685L", row["tw_1x"]),
              ("美股", "us", "00662", "00670L", row["qqq"])]
    options = [monthly_rule(row[p+"_S"], ref, row[p+"_ma20w"], one, two)
               for _, p, one, two, ref in groups]
    add_exp = sum(a * (2 if code.endswith("L") else 1) for a, (code, _) in zip(amounts, options))
    reaches_cap = invest_exposure_wan + add_exp/10000 >= stage_lev_cap * (invest_net_equity_wan + left/10000)
    cards = []
    for (label, prefix, one, two, ref), (code, condition), amount in zip(groups, options, amounts):
        blocked = bool(prefix == "tw" and row["tw_lock"]) or (reaches_cap and code == two)
        score = row[prefix+"_S"]
        diff = ref / row[prefix+"_ma20w"] - 1
        status, tone = ("月底複核", "") if month_ready else ("週線預覽", "blue")
        if budget_reasons or not amount:
            status, tone, main = "未編列", "warn", "0 元"
            detail = "請先處理上方限制" if budget_reasons else "本區沒有剩餘預算"
        elif blocked:
            status, tone, main = "先保留", "warn", f"保留 {amount:,} 元"
            detail = "台股資料需確認" if prefix == "tw" and row["tw_lock"] else "加計兩區投入後可能觸及槓桿上限"
        else:
            main = f"{code} · {amount:,} 元"
            detail = condition
        cards.append(f'<div class="ff-tile"><div class="ff-head first">{label}<span class="ff-pill {tone}">{status}</span></div>'
                     f'<div class="ff-value">{main}</div><div class="ff-small">{detail}</div>'
                     f'<div class="ff-small">S {score:+.2f}　·　距 20 週均線 {diff:+.1%}</div></div>')
    html('<div class="ff-pair">' + "".join(cards) + '</div>')


def render_monthly():
    topbar(f"{TODAY:%Y 年 %m 月} · 週線截至 {latest_date} · 預算以新台幣元計")
    if not use_real:
        st.info("請從「編輯財務資料」切換為實際持股，才能檢查個人預算及輪動部位。")
        return
    plan_tiles([
        ("月收支餘額", f"{cash_before_div*10000:+,.0f}", "薪資與淨租金扣除生活及還款", "urgent" if cash_before_div < 0 else "ink"),
        ("升息後餘額", f"{stress_cash*10000:+,.0f}", f"房貸與質押增加 {rate_hike_pct:g} 個百分點", "urgent" if stress_cash < 0 else "ink"),
        ("本月已買", "待核對" if journal_missing else f"{spent_twd:,}", "跨帳戶加總，排除換倉", "ink"),
        ("可再編列", f"{left_twd:,}", "暫停投入" if budget_reasons else f"本月核算上限 {envelope_twd:,} 元", "caution" if budget_reasons else "accent"),
    ])
    if budget_reasons:
        st.warning("**本月暫不編列新投入**\n\n" + "\n".join("- " + x for x in budget_reasons))
    elif spent_twd > envelope_twd:
        st.warning(f"本月已超過核算上限 {spent_twd-envelope_twd:,} 元，剩餘預算為零。")
    if mr_missing:
        pledge_check()
    if plan["drawdown"]:
        st.button("管理提領模式", key="plan_manage_ret", on_click=go_to, args=(RETIRE,))
    with st.expander("設定每月存股上限與台美比例", expanded=not plan["limit"] and not plan["drawdown"]):
        with st.form(f"monthly_form_{state.edit_rev}"):
            first, second = st.columns(2)
            limit = first.number_input("每月存股上限（元）", 0, 3000000, int(round(plan["limit"] * 10000)),
                                       1000, key=f"monthly_limit_{state.edit_rev}")
            share = second.slider("台股占比（%），其餘分配美股", 0, 100, plan["tw_share"], 1, key=f"tw_part_{state.edit_rev}")
            st.caption(f"目前收支可支應上限 {headroom_twd:,} 元。請另留稅費和非每月固定支出。設定為 0 會暫停編列。")
            if st.form_submit_button("套用月存設定", type="primary"):
                save_plan_changes(limit=limit/10000, tw_share=share)
    html(f'<div class="ff-head">本月存股<span class="ff-small">台股 {plan["tw_share"]}% · 美股 {100-plan["tw_share"]}%</span></div>')
    if not outdated and not issues:
        if not month_ready:
            st.caption(f"先用最近完整週線預覽。本月最後一個週四是 {month_thu:%m/%d}，待台美收盤資料完整後再核對。")
        else:
            st.caption(f"本月最後一根週線（{month_thu:%m/%d}）已完成。請先確認券商的定期定額是否已扣款。")
        monthly_screen(left_twd, latest, plan["tw_share"])
    with st.expander("預算怎麼算？哪些買入會扣抵？"):
        st.write(f"薪資 {cfg['salary_monthly']:,.2f} 萬 ＋ 淨租金 {cfg['rent_monthly']:,.2f} 萬 − 生活費 {cfg['living_expense']:,.2f} 萬 − 還款 {total_debt_pmt_m:,.2f} 萬。")
        st.write("從一般餘額、升息後餘額及自訂上限取最低值，扣掉本月截至今天的買入本金。預估股息、未動用授信與賣出款不增加預算。")
        st.caption("以本月日誌的台幣單價 × 張數 × 1,000 計算，包含借款買進，排除資金來源標為輪動換倉的紀錄。未計手續費。剩餘總額依設定比例重新分配，未逐區回補。")
        st.caption("沿用五檔月存模型。S 高於 1.2 留短債，S 不高於 0.5 且低於 20 週均線逾 5% 才出現正二訊號，其餘為原型。加碼訊號也沿用自訂預算。")
    if not plan["drawdown"] and fire_target_wan > 0:
        with st.expander("離淨資產目標還差多少？試算每月需存金額"):
            gap_twd = max(0, int(round((fire_target_wan - net_worth_wan) * 10000)))
            if gap_twd:
                years = st.slider("希望幾年內補足差額？", 1, 40, 10, key=f"goal_years_{state.edit_rev}")
                goal_monthly = int(np.ceil(gap_twd / (years * 12)))
                difference = headroom_twd - goal_monthly
                st.write(f"含房產淨資產距目標還差 {gap_twd/10000:,.1f} 萬。若只用每月新增儲蓄補足，{years} 年內平均每月需存 **{goal_monthly:,} 元**。")
                st.write(f"以目前升息情境下可留存的 {headroom_twd:,} 元估算，每月"
                         + (f"仍差 {abs(difference):,} 元。" if difference < 0 else f"可多留 {difference:,} 元。"))
                st.caption("這是固定差額的儲蓄試算。假設資產價格、負債餘額、收支與目標金額不變，不計投資收益、還本增值或通膨。月存 ETF 只是總儲蓄的一部分。")
            else:
                st.write("含房產淨值已達設定金額。請再核對停薪後的現金流與到期借款。")
    html(f'<div class="ff-head">本週輪動檢查<span class="ff-small">{"雙週檢查週" if biweekly_now else "一般觀察週"} · 下次雙週期末 {next_check:%m/%d}</span></div>')
    cards = []
    for p, name in (("tw", "台股"), ("us", "美股")):
        title, why = reviews[p]
        cards.append(f'<div class="ff-tile"><div class="ff-khead">{name}</div>'
                     f'<div class="ff-value" style="font-size:1.18rem">{escape(title)}</div>'
                     f'<div class="ff-small">{escape(why)}</div></div>')
    html('<div class="ff-pair">' + "".join(cards) + '</div>')
    with st.expander("查看可輪動部位與判斷條件"):
        st.caption("依五檔策略逐區檢視一個方向。台股原型及正二來源另合併 006208、00631L。各區分開試算，共用的短債與槓桿餘裕不可重複使用。")
        st.caption("隔週檢查均線轉換，保留 10% 原部位底倉。每週另看高檔補短債與低檔分段條件。先排除已設質張數，再從 00865B 留出經匯損調整的還款預留額。")
        if held_wan:
            table = [{"ETF": k, "持有市值（萬）": round(v, 2), "未設質市值（萬）": round(free_wan[k], 2)}
                     for k, v in sorted(held_wan.items()) if v > 0]
            if table:
                st.dataframe(pd.DataFrame(table), hide_index=True, **STRETCH)
        st.caption(f"00865B 扣除預留後 {bond_free_wan:,.2f} 萬。提示只供複核，未模擬多筆連續交易或區域上限再平衡。")
    with st.expander("房貸、信貸、質押與保單借款", expanded=bool(safety_reasons or protect_reason)):
        st.dataframe(pd.DataFrame([
            {"負債": label, "餘額（萬）": round(bal, 2), "本月支出（元）": round(amt*10000),
             "升息後（元）": round(after*10000)}
            for label, bal, amt, after in (
                ("房貸本息", mort_bal_total, mort_pmt_total, stressed_mort_pmt_total),
                ("信貸本息", pl_bal_total, pl_pmt_total, pl_pmt_total),
                ("股票質押利息", cfg["pledge_used"], pledge_int_m, stressed_pledge_int),
                ("保單利息", policy_used_total, policy_int_m, policy_int_m),
            )]), hide_index=True, **STRETCH)
        st.caption(f"房貸與質押利率增加 {rate_hike_pct:g} 個百分點，信貸與保單利率固定。未來十年月付高峰 {peak_pmt_ym}，約 {peak_pmt_val:,.2f} 萬。")
        if not mr_missing:
            stress_test()
    st.caption("正二 ETF 追蹤單日倍數，長期報酬會受每日複利影響。網站不會自動借款、下單或修改持股。")
    a, b = st.columns(2)
    a.button("核對投資日誌", on_click=go_to, args=(JOURNAL,), key="plan_journal", **STRETCH)
    b.button("調整退休與提領設定", on_click=go_to, args=(RETIRE,), key="plan_retire", **STRETCH)


if nav_page == HOME:
    outstanding_input = use_real and not holding_syms
    dates = [item["date"] for item in market_info.values() if item.get("date")]
    prices_note = ""
    if dates and use_real:
        prices_note = "  ·  持股報價 " + min(dates).strftime("%m/%d")
        if min(dates)!=max(dates):
            prices_note += "–" + max(dates).strftime("%m/%d")
    topbar(f"完整週線 {latest_date}{prices_note}  ·  新台幣萬元")
    hero()
    dashboard_metrics()
    if mr_missing:
        pledge_check()
    home_plan()
    if outdated:
        st.warning("週線資料已超過 8 天，以下僅呈現歷史走勢。請按「更新行情」。")
    if issues:
        st.warning("。".join(issues) + "。目前以回測資產試算。")
    html('<div class="ff-head">台美市場位階<span class="ff-small">近 26 週 · 虛線為零分</span></div>'
         '<div class="ff-pair" style="margin-top:12px">' +
         market_card("台股　0050","tw",diff_tw,"#059879") +
         market_card("美股　QQQ","us",diff_us,"#517ce0") + '</div>')
    with st.expander("查看輪動條件與波動指標"):
        st.caption("S = 20 週價格標準分數 × 65% ＋ 20 月價格標準分數 × 35%。兩張圖使用相同刻度。美股以 QQQ 觀察，對應 00662 與 00670L。")
        if not outdated and not issues:
            st.caption("原策略訊號只作試算。優先檢查上方風險，網站不會下單或提領。")
            if not signal_pause:
                st.write("台股 · " + tw_sig_txt)
                st.write("美股 · " + us_sig_txt)
            else:
                st.info("資金或擔保條件還需確認，暫不顯示個人輪動提示。")
        for p, name in [("tw","台股 VIXTWN" if latest["tw_vix_is_twn"] else "美股 VIX（台股替代參考）"), ("us","美股 VXN")]:
            raw = latest[p+"_vix_raw"]
            _, badge, _ = get_vix_leverage_light(latest[p+"_vix_S"])
            st.write(f"{name}　{raw:.1f}　{badge}" if pd.notna(raw) else f"{name}　暫無資料")
        st.button("開啟市場氛圍與訊號", on_click=go_to, args=(MARKET,), key="home_market")
    html('<div class="ff-head">三層資金檢查<span class="ff-small">目前金額 / 試算目標</span></div>'
         '<div class="ff-tile ff-funding" style="margin-top:12px">' +
         funding("生活預備金",tier0_cash_wan,tier0_req_6m_wan,"生活費與還款支出 × 6 個月") +
         funding("還款緩衝",bond_after_fx_wan,tier1_reserved_total_wan,"未設質 00865B 扣除匯損後，對照質押與 12 個月信貸") +
         funding("輪動可用債券",tier2_free_bond_wan,tier2_target_bond_wan,"扣除還款預留額後，對照輪動資產的 20%") + '</div>')
    with st.expander("財富自由目標與每月現金流"):
        st.write(f"每月生活費 {cfg['living_expense']:,.2f} 萬 × 12 個月 × {cfg['fire_multiple']} 倍 = 目標 {fire_target_wan:,.1f} 萬")
        st.write(f"投資資產 {port_val_wan:,.1f} 萬 ＋ 房產 {house_val_total:,.1f} 萬 ＋ 活存 {tier0_cash_wan:,.1f} 萬 − 負債 {total_debt_wan:,.1f} 萬 = 淨資產 {net_worth_wan:,.1f} 萬")
        st.caption("達成率含房產估值，不代表可提領現金。每月自由現金流包含月均股息估算，實際入帳時間可能不同。")
        if cfg["living_expense"]:
            st.write(f"租金與月均股息可支應生活費的 {time_freedom_pct:,.1f}%。")
        st.write(f"目前每月還款 {total_debt_pmt_m:,.2f} 萬，未來十年試算高峰為 {peak_pmt_ym}，每月 {peak_pmt_val:,.2f} 萬。")
        st.button("檢視金流與貸款", key="home_flow", on_click=go_to, args=(FLOW,))
    with st.expander("質押壓力測試 · 自訂跌幅"):
        stress_test()
    with st.expander(f"風險檢查 · 通過 {leveraged_life_pass_cnt} / 5 項"):
        st.dataframe(pd.DataFrame(leveraged_life_checks)[["防線","目前現況","狀態"]],**STRETCH,hide_index=True)
    if holding_details and not issues:
        with st.expander("持股市值、成本與配息明細"):
            st.dataframe(pd.DataFrame(holding_details),**STRETCH,hide_index=True)
    with st.expander("家庭資產負債與緊急備忘卡"):
        if not use_real or issues or mr_missing:
            st.info("請先核對質押資訊、切換至持股明細，並確認報價完整再匯出家庭備忘卡。")
        else:
            st.caption("請先核對金額、聯絡資訊與券商條款，下載後妥善保存。")
            st.code(family_spof_report, language="text")
            st.download_button("下載家庭備忘卡", data=family_spof_report.encode("utf-8-sig"),
                               file_name=f"family_leverage_sop_{latest_date}.txt", mime="text/plain")
    st.caption("週線以週四為期末，兩地行情完整後才更新。持股依各自報價估算。所有結果僅為試算，不會自動下單。")

# ==========================================
# 6C. 工作區 1C：🌡️ 市場氛圍 vs 訊號（NRS 底色 × 策略訊號專屬視圖）
# ==========================================
elif nav_page == PLAN:
    render_monthly()
elif nav_page == RETIRE:
    render_retirement(plan, timeline_10y_df, tier0_cash_wan, monthly_div_totals)
elif nav_page == "🌡️ 市場氛圍與訊號":

    header("市場氛圍與訊號", "交叉檢視價格、週線位階與新聞反應。陰影標示出現背離的區間。", source_tag, tag_tone)

    nrs_status_av, _, nrs_metrics_av, nrs_metrics_av_err, _, _ = load_nrs_read_only_data()
    if nrs_metrics_av_err:
        st.error(f"讀取 `data/nrs_daily_metrics.csv` 失敗：{nrs_metrics_av_err}")

    if nrs_metrics_av.empty or not {"as_of_date","ticker"}.issubset(nrs_metrics_av.columns):
        st.info("尚無新聞反應紀錄。請到「NRS 情緒觀測」查看資料狀態。")
        st.button("查看 NRS 資料狀態", key="nrs_jump", on_click=go_to, args=(NEWS,))
    else:
        av_tk_map = {
            "0050.TW": {"prefix": "tw", "price_col": "tw_1x", "y_title": "Price (TWD)", "title_zh": "🇹🇼 台股核心池 (0050.TW)", "sig_txt": tw_sig_txt},
            "QQQ":     {"prefix": "us", "price_col": "qqq",   "y_title": "Price (USD)", "title_zh": "🇺🇸 美股核心池 (QQQ)",   "sig_txt": us_sig_txt},
        }
        av_range_choices = ["全部 (2025起)", "近 1 年", "近半年", "近 3 個月"]
        av_view_choices = ["周_ETF轉換策略", "月_存股策略"]
        av_freq_choices = ["週K線", "日K線"]

        with st.container(border=True):
            if is_mobile:
                av_tk = st.radio("選擇標的：", list(av_tk_map.keys()), horizontal=True, key="av_sel_tk")
                av_c1, av_c2 = st.columns(2)
                with av_c1:
                    av_view = st.selectbox("策略模式", av_view_choices, key="av_sel_view")
                with av_c2:
                    av_range = st.selectbox("顯示區間", av_range_choices, key="av_sel_range")
                av_freq = st.radio("🕯️ K線週期：", av_freq_choices, horizontal=True, key="av_sel_freq")
                av_use_gate = st.checkbox("🛡️ 價格位階濾網（清高檔假底／主升段雜訊）", value=True, key="av_use_gate")
                av_show_bull = st.checkbox("🎨 顯示多頭順風淡綠底（預設關閉保持乾淨）", value=False, key="av_show_bull")
            else:
                ac1, ac2, ac3 = st.columns([0.95, 1.25, 1.55])
                with ac1:
                    av_tk = st.radio("選擇標的：", list(av_tk_map.keys()), horizontal=True, key="av_sel_tk")
                with ac2:
                    av_view = st.radio("策略模式：", av_view_choices, horizontal=True, key="av_sel_view")
                with ac3:
                    av_range = st.radio("顯示區間：", av_range_choices, horizontal=True, key="av_sel_range")
                ac4, ac5, ac6 = st.columns([0.95, 1.40, 1.40])
                with ac4:
                    av_freq = st.radio("🕯️ K線週期：", av_freq_choices, horizontal=True, key="av_sel_freq")
                with ac5:
                    av_use_gate = st.checkbox("🛡️ 價格位階濾網（清高檔假底／主升段雜訊）", value=True, key="av_use_gate")
                with ac6:
                    av_show_bull = st.checkbox("🎨 顯示多頭順風淡綠底（預設關閉）", value=False, key="av_show_bull")

        meta_av = av_tk_map[av_tk]
        prefix_av = meta_av["prefix"]
        price_col_av = meta_av["price_col"]
        y_title_av = meta_av["y_title"]

        # 決定顯示起迄日（預設對齊 2025-01-01 或 NRS 最早日期）
        tk_nrs_raw = nrs_metrics_av[nrs_metrics_av["ticker"] == av_tk].copy()
        tk_nrs_raw["as_of_date"] = pd.to_datetime(tk_nrs_raw["as_of_date"])
        tk_nrs_raw = tk_nrs_raw.sort_values("as_of_date")

        max_data_dt = data.index.max()
        nrs_min_dt = tk_nrs_raw["as_of_date"].min() if not tk_nrs_raw.empty else pd.Timestamp("2025-01-01")
        if av_range == "近 1 年":
            vis_start_dt = max(nrs_min_dt, max_data_dt - pd.DateOffset(months=12))
        elif av_range == "近半年":
            vis_start_dt = max(nrs_min_dt, max_data_dt - pd.DateOffset(months=6))
        elif av_range == "近 3 個月":
            vis_start_dt = max(nrs_min_dt, max_data_dt - pd.DateOffset(months=3))
        else:
            vis_start_dt = max(pd.Timestamp("2025-01-01"), nrs_min_dt)

        sub_px_w = data.loc[data.index >= vis_start_dt].copy()
        sub_ev_w = res_opt.loc[res_opt.index >= vis_start_dt].copy()

        if sub_px_w.empty or sub_ev_w.empty:
            st.warning("所選區間無週線資料。")
        else:
            # 1) 將每日 NRS 指標無偷看重取樣至每週四（W-THU），僅取週四以前最後有效值
            def _av_last_valid(ser):
                sc = pd.to_numeric(ser, errors="coerce").dropna()
                return float(sc.iloc[-1]) if not sc.empty else np.nan

            if not tk_nrs_raw.empty:
                nrs_w = tk_nrs_raw.set_index("as_of_date").resample("W-THU").agg({
                    "nrs_pos": _av_last_valid,
                    "nrs_neg": _av_last_valid,
                })
                nrs_pos_w = pd.Series(nrs_w["nrs_pos"].reindex(sub_px_w.index).to_numpy(), index=sub_px_w.index)
                nrs_neg_w = pd.Series(nrs_w["nrs_neg"].reindex(sub_px_w.index).to_numpy(), index=sub_px_w.index)
            else:
                nrs_pos_w = pd.Series(np.nan, index=sub_px_w.index)
                nrs_neg_w = pd.Series(np.nan, index=sub_px_w.index)

            # 2) 抓取日線 OHLC（供週 K 線圖與完整 20D 價格位階濾網共用）
            dl_start_av = (sub_px_w.index.min() - pd.Timedelta(days=45)).strftime("%Y-%m-%d")
            dl_end_av = sub_px_w.index.max().strftime("%Y-%m-%d")
            ohlc_daily_av = fetch_nrs_target_ohlc(av_tk, dl_start_av, dl_end_av)
            px_daily_av = ohlc_daily_av["Close"] if not ohlc_daily_av.empty else fetch_nrs_target_price_series(av_tk, dl_start_av, dl_end_av)
            if not ohlc_daily_av.empty:
                ohlc_w_av = (
                    ohlc_daily_av.resample("W-THU")
                    .agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"})
                    .dropna()
                    .reindex(sub_px_w.index)
                )
            else:
                ohlc_w_av = pd.DataFrame(index=sub_px_w.index, columns=["Open", "High", "Low", "Close"])
            if not px_daily_av.empty:
                ma20_d = px_daily_av.rolling(20, min_periods=10).mean()
                ret20_d = px_daily_av.pct_change(20)
                ret5_d = px_daily_av.pct_change(5)
                high20_d = px_daily_av.rolling(20, min_periods=10).max()

                px_a_w = pd.Series(px_daily_av.reindex(sub_px_w.index, method="ffill").to_numpy(), index=sub_px_w.index)
                ma20_a_w = pd.Series(ma20_d.reindex(sub_px_w.index, method="ffill").to_numpy(), index=sub_px_w.index)
                ret20_a_w = pd.Series(ret20_d.reindex(sub_px_w.index, method="ffill").to_numpy(), index=sub_px_w.index)
                ret5_a_w = pd.Series(ret5_d.reindex(sub_px_w.index, method="ffill").to_numpy(), index=sub_px_w.index)
                high20_a_w = pd.Series(high20_d.reindex(sub_px_w.index, method="ffill").to_numpy(), index=sub_px_w.index)

                is_pb_w = ((px_a_w < ma20_a_w) | (ret20_a_w < 0.0)).fillna(False)
                is_st_w = ((ret5_a_w <= 0.01) & (px_a_w < high20_a_w * 0.995)).fillna(False)
            else:
                is_pb_w = pd.Series(True, index=sub_px_w.index)
                is_st_w = pd.Series(True, index=sub_px_w.index)

            # 3) 互斥優先序判定每週 NRS 氛圍底色：恐慌脆弱 > 利空不跌 > 利多不漲 > (可選)多頭順風 > 常態透明
            atmo_codes = []
            atmo_labels = []
            ATMO_META = {
                "panic":       ("🔴 恐慌脆弱", "rgba(239, 68, 68, 0.22)"),
                "bottom_dull": ("🔵 利空不跌", "rgba(56, 189, 248, 0.22)"),
                "top_dull":    ("🟡 利多不漲", "rgba(245, 158, 11, 0.20)"),
                "bull_wind":   ("🟢 多頭順風", "rgba(16, 185, 129, 0.14)"),
                "neutral":     ("⚪ 情緒常態", None),
            }
            for dt_w in sub_px_w.index:
                np_v = nrs_pos_w.loc[dt_w]
                nn_v = nrs_neg_w.loc[dt_w]
                pb_ok = bool(is_pb_w.loc[dt_w]) if av_use_gate else True
                st_ok = bool(is_st_w.loc[dt_w]) if av_use_gate else True

                if pd.notna(nn_v) and nn_v >= 1.0:
                    code_a = "panic"
                elif pd.notna(nn_v) and nn_v <= -1.0 and pb_ok:
                    code_a = "bottom_dull"
                elif pd.notna(np_v) and np_v <= -1.0 and st_ok:
                    code_a = "top_dull"
                elif pd.notna(np_v) and np_v >= 1.0 and av_show_bull:
                    code_a = "bull_wind"
                else:
                    code_a = "neutral"
                atmo_codes.append(code_a)
                atmo_labels.append(ATMO_META[code_a][0])

            atmo_code_s = pd.Series(atmo_codes, index=sub_px_w.index)
            atmo_label_s = pd.Series(atmo_labels, index=sub_px_w.index)

            # 4) 頂部「本週共振診斷卡」
            latest_atmo_code = atmo_codes[-1]
            latest_atmo_lbl = atmo_labels[-1]
            sig_short = meta_av["sig_txt"].split(" · ")[0]
            is_buy_sig = "→" in sig_short and sig_short.endswith(("00685L","00670L"))
            is_sell_sig = "→" in sig_short and not is_buy_sig

            if signal_pause:
                diag_lvl, diag_msg = "info", f"{av_tk} · {latest_atmo_lbl}。{signal_pause}，下圖僅顯示歷史模擬。"
            elif is_buy_sig and latest_atmo_code == "bottom_dull":
                diag_lvl, diag_msg = "success", f"**⚡ 本週共振診斷（{av_tk}）：`{sig_short}` × `{latest_atmo_lbl}`（底部雙重共振）** — 位階便宜且壞消息砸不下去，請核對可用部位與槓桿上限。"
            elif is_buy_sig and latest_atmo_code == "panic":
                diag_lvl, diag_msg = "warning", f"**⚡ 本週共振診斷（{av_tk}）：`{sig_short}` × `{latest_atmo_lbl}`（便宜但仍在恐慌殺盤）** — 嚴守隔週 5% 分批節奏，切勿額外借錢或加速接刀。"
            elif is_sell_sig and latest_atmo_code == "top_dull":
                diag_lvl, diag_msg = "error", f"**⚡ 本週共振診斷（{av_tk}）：`{sig_short}` × `{latest_atmo_lbl}`（高檔動能鈍化共振）** — 好消息已推不動股價，請複核本週的降低曝險條件。"
            elif latest_atmo_code == "panic":
                diag_lvl, diag_msg = "warning", f"**⚡ 本週共振診斷（{av_tk}）：`{sig_short}` × `{latest_atmo_lbl}`** — 市場對壞消息極度敏感、短線易急殺，暫不新增槓桿或額外質押。"
            elif latest_atmo_code == "top_dull":
                diag_lvl, diag_msg = "warning", f"**⚡ 本週共振診斷（{av_tk}）：`{sig_short}` × `{latest_atmo_lbl}`** — 短線利多推升力偏弱，維持既有部位即可、不追高。"
            elif latest_atmo_code == "bottom_dull":
                diag_lvl, diag_msg = "info", f"**⚡ 本週共振診斷（{av_tk}）：`{sig_short}` × `{latest_atmo_lbl}`** — 修正段出現利空鈍化，留意後續是否觸發 S 值加碼點。"
            else:
                diag_lvl, diag_msg = "success", f"**⚡ 本週共振診斷（{av_tk}）：`{sig_short}` × `{latest_atmo_lbl}`** — 請依每月計畫複核可用資金。"
            getattr(st, diag_lvl)(diag_msg)

            # 5) 繪製雙層合體主圖（上：日/週 K 線 + 策略訊號 + NRS底色；下：每週四 S 值）
            s_col_av = f"{prefix_av}_S"
            ma_col_av = f"{prefix_av}_ma20w"
            harv_th_av = opt_params["harvest_tw"] if prefix_av == "tw" else opt_params["harvest_us"]
            dates_av = sub_px_w.index
            is_daily_k_av = (av_freq == "日K線")

            fig_av = make_subplots(
                rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.09,
                row_heights=[0.66, 0.34],
                subplot_titles=(
                    f"{meta_av['title_zh']} — {av_freq} × {av_view} × NRS 市場氛圍底色",
                    f"{av_tk} — 每週四 S 值走勢（游標同步顯示 NRS 氛圍）"
                )
            )

            ohlc_d_vis = (
                ohlc_daily_av.loc[ohlc_daily_av.index >= vis_start_dt].dropna(subset=["Open", "High", "Low", "Close"])
                if not ohlc_daily_av.empty
                else pd.DataFrame(columns=["Open", "High", "Low", "Close"])
            )

            if is_daily_k_av and not ohlc_d_vis.empty:
                # 日 K 線模式：直接以每日 NRS 情緒與日線位階濾網繪製精細日級背景色帶
                d_idx = ohlc_d_vis.index
                if not tk_nrs_raw.empty:
                    nrs_d_dedup = tk_nrs_raw.drop_duplicates(subset=["as_of_date"], keep="last").set_index("as_of_date")
                    nrs_pos_d = pd.to_numeric(nrs_d_dedup["nrs_pos"].reindex(d_idx), errors="coerce")
                    nrs_neg_d = pd.to_numeric(nrs_d_dedup["nrs_neg"].reindex(d_idx), errors="coerce")
                else:
                    nrs_pos_d = pd.Series(np.nan, index=d_idx)
                    nrs_neg_d = pd.Series(np.nan, index=d_idx)

                if not px_daily_av.empty:
                    is_pb_d = ((px_daily_av < ma20_d) | (ret20_d < 0.0)).reindex(d_idx).fillna(False)
                    is_st_d = ((ret5_d <= 0.01) & (px_daily_av < high20_d * 0.995)).reindex(d_idx).fillna(False)
                else:
                    is_pb_d = pd.Series(True, index=d_idx)
                    is_st_d = pd.Series(True, index=d_idx)

                band_dates = d_idx
                band_codes = []
                band_labels = []
                band_custom = []
                for dt_d in d_idx:
                    np_v = nrs_pos_d.loc[dt_d]
                    nn_v = nrs_neg_d.loc[dt_d]
                    pb_ok = bool(is_pb_d.loc[dt_d]) if av_use_gate else True
                    st_ok = bool(is_st_d.loc[dt_d]) if av_use_gate else True
                    if pd.notna(nn_v) and nn_v >= 1.0:
                        c_d = "panic"
                    elif pd.notna(nn_v) and nn_v <= -1.0 and pb_ok:
                        c_d = "bottom_dull"
                    elif pd.notna(np_v) and np_v <= -1.0 and st_ok:
                        c_d = "top_dull"
                    elif pd.notna(np_v) and np_v >= 1.0 and av_show_bull:
                        c_d = "bull_wind"
                    else:
                        c_d = "neutral"
                    band_codes.append(c_d)
                    lbl_d = ATMO_META[c_d][0]
                    band_labels.append(lbl_d)
                    band_custom.append(
                        f"{lbl_d} (NRS+: {'N/A' if pd.isna(np_v) else f'{np_v:+.2f}σ'} / NRS-: {'N/A' if pd.isna(nn_v) else f'{nn_v:+.2f}σ'})"
                    )
                band_half_pad = pd.Timedelta(hours=12)
                ohlc_plot_df = ohlc_d_vis
                hover_x = d_idx
                hover_y = ohlc_d_vis["Close"]
                k_trace_name = "日 K 線（紅漲綠跌）"
            else:
                band_dates = dates_av
                band_codes = atmo_codes
                band_labels = atmo_labels
                band_custom = [
                    f"{atmo_labels[i]} (NRS+: {'N/A' if pd.isna(nrs_pos_w.iloc[i]) else f'{nrs_pos_w.iloc[i]:+.2f}σ'} / NRS-: {'N/A' if pd.isna(nrs_neg_w.iloc[i]) else f'{nrs_neg_w.iloc[i]:+.2f}σ'})"
                    for i in range(len(dates_av))
                ]
                band_half_pad = pd.Timedelta(days=3, hours=12)
                ohlc_plot_df = ohlc_w_av.dropna(subset=["Open", "High", "Low", "Close"])
                hover_x = dates_av
                hover_y = sub_px_w[price_col_av]
                k_trace_name = "週 K 線（紅漲綠跌）"

            # 合併相鄰相同氛圍區間繪製垂直底色塊（常態留全透明）
            n_band = len(band_dates)
            seg_start = 0
            for idx_k in range(1, n_band + 1):
                if idx_k == n_band or band_codes[idx_k] != band_codes[seg_start]:
                    seg_code = band_codes[seg_start]
                    fill_rgba = ATMO_META[seg_code][1]
                    if fill_rgba is not None:
                        x0_b = band_dates[seg_start] - band_half_pad
                        x1_b = band_dates[idx_k - 1] + band_half_pad
                        fig_av.add_vrect(
                            x0=x0_b, x1=x1_b, fillcolor=fill_rgba,
                            layer="below", line_width=0, row=1, col=1
                        )
                    seg_start = idx_k

            if not ohlc_plot_df.empty:
                fig_av.add_trace(
                    go.Candlestick(
                        x=ohlc_plot_df.index,
                        open=ohlc_plot_df["Open"],
                        high=ohlc_plot_df["High"],
                        low=ohlc_plot_df["Low"],
                        close=ohlc_plot_df["Close"],
                        name=k_trace_name,
                        increasing=dict(line=dict(color="#ef4444", width=1.0), fillcolor="#ef4444"),
                        decreasing=dict(line=dict(color="#10b981", width=1.0), fillcolor="#10b981"),
                    ),
                    row=1, col=1
                )
                # 透明輔助線：讓統一游標 (x unified) 同步顯示當日／當週 NRS 市場氛圍
                fig_av.add_trace(
                    go.Scatter(
                        x=hover_x, y=hover_y,
                        name="市場氛圍", mode="lines",
                        line=dict(color="rgba(0,0,0,0)", width=0),
                        showlegend=False,
                        customdata=band_custom,
                        hovertemplate="市場氛圍: %{customdata}<extra></extra>",
                    ),
                    row=1, col=1
                )
            else:
                fig_av.add_trace(
                    go.Scatter(
                        x=dates_av, y=sub_px_w[price_col_av],
                        name="週四收盤", line=dict(color="#f8fafc", width=2.0),
                        customdata=band_custom,
                        hovertemplate="週四收盤: %{y:.2f}<br>市場氛圍: %{customdata}<extra></extra>",
                    ),
                    row=1, col=1
                )
            fig_av.add_trace(
                go.Scatter(
                    x=dates_av, y=sub_px_w[ma_col_av],
                    name="20W MA", line=dict(color="#94a3b8", width=1.2, dash="dash"),
                    hovertemplate="20W MA: %{y:.2f}<extra></extra>",
                ),
                row=1, col=1
            )

            # 疊加策略買賣點（只留策略點，不疊 NRS 點避免圖示過載）
            if av_view == "周_ETF轉換策略":
                av_sig_defs = [
                    ("up",      "提升正二 (+5%)",      "triangle-up",   9, "#4ade80"),
                    ("down",    "調降正二 (-5%)",      "triangle-down", 9, "#f87171"),
                    ("harvest", "00865B 收割 (+5%入債)", "diamond",       9, "#60a5fa"),
                    ("rescue",  "00865B 賣債買正二",    "diamond",       9, "#facc15"),
                ]
                for yv, dash_t, col_hex in [
                    (harv_th_av, "dash", "#f43f5e"),
                    (opt_params["delev"], "dot", "#fb923c"),
                    (opt_params["relev"], "dot", "#34d399"),
                    (opt_params["rescue1"], "dash", "#eab308"),
                    (opt_params["rescue2"], "dash", "#3b82f6"),
                ]:
                    fig_av.add_hline(y=yv, line_dash=dash_t, line_color=col_hex, line_width=1.1, row=2, col=1)
            else:
                dca_w_av = st.session_state.get("perf_dca_tw_wan" if prefix_av == "tw" else "perf_dca_us_wan", 2.0)
                dca_lbl_av = f"{dca_w_av:g}萬"
                boost_lbl_av = f"{dca_w_av * 1.5:g}萬"
                av_sig_defs = [
                    ("dca_1x",    f"月存 {dca_lbl_av}原型",    "circle-open", 8,  "#cbd5e1"),
                    ("dca_2x",    f"月存 {dca_lbl_av}正二",    "circle",      7,  "#2dd4bf"),
                    ("dca_bond",  f"月存 {dca_lbl_av}短債",    "square",      7,  "#93c5fd"),
                    ("dca_boost", f"★ 加碼存 {boost_lbl_av}正二", "star",      13, "#f97316"),
                ]
                for yv, dash_t, col_hex in [
                    (opt_params["dca_bond"], "dash", "#93c5fd"),
                    (opt_params["dca_1x"], "dot", "#cbd5e1"),
                    (opt_params["dca_boost"], "dash", "#f97316"),
                ]:
                    fig_av.add_hline(y=yv, line_dash=dash_t, line_color=col_hex, line_width=1.2, row=2, col=1)

            for mk, lbl, sym_t, sz_t, col_hex in av_sig_defs:
                m_mask = sub_ev_w[f"{prefix_av}_{mk}"].fillna(False)
                if m_mask.any():
                    fig_av.add_trace(
                        go.Scatter(
                            x=dates_av[m_mask],
                            y=sub_px_w.loc[m_mask, price_col_av],
                            mode="markers",
                            name=lbl,
                            marker=dict(symbol=sym_t, size=sz_t, color=col_hex, line=dict(color="#ffffff", width=0.6)),
                            customdata=atmo_label_s.loc[m_mask],
                            hovertemplate=f"<b>{lbl}</b><br>價格: %{{y:.2f}}<br>當時氛圍: %{{customdata}}<extra></extra>",
                        ),
                        row=1, col=1
                    )

            fig_av.add_trace(
                go.Scatter(
                    x=dates_av, y=sub_px_w[s_col_av],
                    name="綜合積分 S", line=dict(color="#60a5fa", width=1.6),
                    hovertemplate="S 值: %{y:+.2f}<extra></extra>",
                ),
                row=2, col=1
            )

            fig_av.update_layout(
                height=640, template="plotly_dark",
                paper_bgcolor="#0f172a", plot_bgcolor="#111827",
                hovermode="x unified",
                xaxis_rangeslider_visible=False,
                legend=dict(orientation="h", yanchor="bottom", y=1.045, xanchor="center", x=0.5, font=dict(size=11)),
                margin=dict(l=55, r=25, t=95, b=35),
            )
            fig_av.update_xaxes(rangeslider_visible=False, row=1, col=1)
            fig_av.update_yaxes(title_text=y_title_av, gridcolor="rgba(148, 163, 184, 0.12)", row=1, col=1)
            fig_av.update_yaxes(title_text="S 值", gridcolor="rgba(148, 163, 184, 0.12)", row=2, col=1)
            show_chart(fig_av, mobile_height=520)

            # 氛圍底色圖例說明條
            if is_mobile:
                st.caption("🎨 **底色圖例**：🔴 淡紅＝恐慌脆弱（勿急接刀）｜🔵 淡藍＝利空不跌（底部共振）｜🟡 淡黃＝利多不漲（高檔鈍化）｜⬛ 透明＝情緒常態")
            else:
                lg1, lg2, lg3, lg4 = st.columns(4)
                lg1.error("**🔴 淡紅底：恐慌脆弱**\n\n`NRS- ≥ +1σ`，壞消息殺傷力強，加碼守分批。")
                lg2.info("**🔵 淡藍底：利空不跌**\n\n低位修正且 `NRS- ≤ -1σ`，底部共振信心高。")
                lg3.warning("**🟡 淡黃底：利多不漲**\n\n滯漲且 `NRS+ ≤ -1σ`，高檔減碼／收割共振。")
                lg4.success("**⬛ 原深色底：情緒常態**\n\n無極端情緒背離，純粹依 S 值紀律操作。")

            # 6) 底部收合驗證表：「歷史訊號 × 氛圍」後 4 週／12 週表現
            st.divider()
            full_px_w_s = data[price_col_av]
            verif_rows = []
            for mk, lbl, _, _, _ in av_sig_defs:
                m_mask = sub_ev_w[f"{prefix_av}_{mk}"].fillna(False)
                for dt_hit in dates_av[m_mask]:
                    px_now = float(sub_px_w.loc[dt_hit, price_col_av])
                    loc_full = full_px_w_s.index.get_loc(dt_hit)
                    r4 = round(((float(full_px_w_s.iloc[loc_full + 4]) / px_now) - 1.0) * 100.0, 2) if (loc_full + 4) < len(full_px_w_s) else np.nan
                    r12 = round(((float(full_px_w_s.iloc[loc_full + 12]) / px_now) - 1.0) * 100.0, 2) if (loc_full + 12) < len(full_px_w_s) else np.nan
                    verif_rows.append({
                        "觸發週四": dt_hit.strftime("%Y-%m-%d"),
                        "策略訊號": lbl,
                        "當時 NRS 氛圍": atmo_label_s.loc[dt_hit],
                        "觸發價": round(px_now, 2),
                        "當時 S 值": round(float(sub_px_w.loc[dt_hit, s_col_av]), 2),
                        "後 4 週報酬(%)": r4,
                        "後 12 週報酬(%)": r12,
                    })

            with st.expander(f"📋 展開：歷史「訊號 × 氛圍」後 4W／12W 驗證表（預設收合｜共 {len(verif_rows)} 次觸發）", expanded=False):
                if verif_rows:
                    v_df = pd.DataFrame(verif_rows).sort_values("觸發週四", ascending=False)
                    sum_df = (
                        v_df.groupby(["策略訊號", "當時 NRS 氛圍"], as_index=False)
                        .agg(
                            觸發次數=("觸發價", "count"),
                            平均後4W報酬=("後 4 週報酬(%)", lambda s: round(s.dropna().mean(), 2) if s.notna().any() else np.nan),
                            平均後12W報酬=("後 12 週報酬(%)", lambda s: round(s.dropna().mean(), 2) if s.notna().any() else np.nan),
                        )
                        .rename(columns={"平均後4W報酬": "平均後4W(%)", "平均後12W報酬": "平均後12W(%)"})
                    )
                    st.markdown("**📊 訊號 × 氛圍分組統計**")
                    st.dataframe(sum_df, **STRETCH, hide_index=True)
                    st.markdown("**🔎 逐筆觸發明細**")
                    st.dataframe(v_df, **STRETCH, hide_index=True)
                else:
                    st.info("此顯示區間內無策略訊號觸發紀錄。")

# ==========================================
# 7. 工作區 2：🤖 AI 財務顧問中樞
# ==========================================
elif nav_page == "🤖 AI 財務顧問中樞":

    header("AI 財務顧問", "先選擇問題，再核對本次分析會使用的資料。", source_tag, tag_tone)
    if mr_missing:
        st.warning(mr_note + " 核對前暫停個人診斷。")
        st.button("核對質押明細", on_click=go_to, args=(HOME,))
        st.stop()
    st.caption("啟動診斷後會將下方快照與問題傳給 Gemini。請先檢查內容，移除可辨識身分的資訊。")

    ai_modes = ["⚖️ 槓桿人生｜適度槓桿與複利健檢", "🩺 全方位財務與現金流健檢", "💳 逐筆債務還款順序與置換規劃", "📈 本週投資位階與持股配置建議", "🎯 FIRE 財富自由退場路線模擬", "🧘 納瓦爾長期主義與減法檢核"]
    if is_mobile:
        ai_mode = st.selectbox("選擇 AI 顧問診斷主題", ai_modes)
        custom_q = st.text_input("補充你的個人問題（選填）", placeholder="例如：寬限期快結束了，該先還哪一筆？")
    else:
        mode_col, q_col = st.columns([1.2, 1.8])
        with mode_col:
            ai_mode = st.selectbox("選擇 AI 顧問診斷主題", ai_modes)
        with q_col:
            custom_q = st.text_input("補充你的個人問題（選填）", placeholder="例如：寬限期快結束了，我該優先還掉哪一筆信貸或用質押置換？")

    st.info("🧘 **納瓦爾五年不看盤拷問**：如果接下來 5 年你不能打開這個網站、也不能做任何短線調整，這份配置（含寬限期到期後的月付高峰與維持率）還能讓你每晚安穩入睡嗎？")
    with st.expander("🔍 查看將送給 AI 的即時量化快照 (JSON)", expanded=False):
        st.json(financial_snapshot)

    if st.button("🚀 啟動雙代理 AI 深度診斷", type="primary", **STRETCH):
        if not HAS_GENAI:
            st.error("尚未安裝 `google-genai` 套件！請在 `requirements.txt` 加入 `google-genai` 並重新部署。")
        elif not active_api_key:
            st.warning("請先於左側邊欄「顯示與連線設定」輸入 API Key，或在 Streamlit Cloud Secrets 設定 `GEMINI_API_KEY`。")
        else:
            try:
                client = genai.Client(api_key=active_api_key)
                snapshot_str = json.dumps(financial_snapshot, ensure_ascii=False, indent=2)
                snapshot_str += ("\n回覆限制：金額按各欄單位，遵循個人提示狀態與本月規劃。暫停時只說明原因及核對步驟。"
                                 "不得將額度當收入、將回測視為個人部位或建議借貸加碼。提領模式不得建議新增正二或月存。"
                                 "模型門檻僅供試算，不能當作券商規定。含房產淨值達標不代表可持續提領。")
                user_extra = f"\n使用者額外提問：{custom_q}" if custom_q.strip() else ""

                with st.status("雙代理 AI 顧問正在協作分析...", expanded=True) as status:
                    if ai_mode == "⚖️ 槓桿人生｜適度槓桿與複利健檢":
                        st.write("1️⃣ 《槓桿人生》策略架構師 Agent 正在依 Will 黃士豪「適度槓桿與複利人生」核心原則剖析資產負債表...")
                        planner_prompt = f"""你深諳台灣財經節目《槓桿人生》主持人 Will 黃士豪（NotebookLM 筆記本《適度槓桿與複利人生》）的核心投資哲學：
1. **「先求活下去，再求賺更多」**：槓桿是加速複利的工具，絕非賭博；任何配置都必須先確保在系統性股災與升息循環中「不斷頭、不被迫低檔砍倉」。
2. **「生命週期槓桿遞減（財富階梯）」**：累積期善用低利「好債」（房貸增貸、安全底倉質押）放大暴露；隨著淨資產接近財富自由目標，逐步降低槓桿倍數（1.8x → 1.5x → 1.2x），鎖住自由果實。
3. **「好債 vs 壞債（資金成本階梯與正利差）」**：優先清償高息消費性信貸（壞債），評估債務置換時須先比較總利息、期限、擔保品與提前清償風險，不能假設投資一定賺取正利差。
4. **「借錢買原型、不動倉 vs 輪動倉分戶」**：借貸資金僅配置於 1x 原型市值型 ETF 作為質押底倉，不拿借來的錢重押 2x 正二；且「質押不動倉（只進不出）」與「動態輪動倉」嚴格分戶，避免換倉誤賣已設質擔保品。
5. **「蓋牌安心長抱與資產保全傳承」**：透過一頁式紅綠燈確認安全邊際後，把注意力還給人生與本業複利，並兼顧長期的資產保全與傳承架構。

請嚴格根據以下由 Python 系統計算出的真實財務快照（單位：萬元 TWD），為使用者進行深度健檢。{user_extra}

【不可篡改的財務快照】
{snapshot_str}

【輸出結構（繁體中文、引用真實標的代號與貸款數字、條理分明）】
1. **生命週期槓桿定位與「一票否決權」判定**：評估目前真實槓桿倍數是否契合所處 FIRE 階段，現階段該「穩健擴張、維持現狀、還是逐步去槓桿」。
2. **好債／壞債資金成本階梯與置換路線**：點名具體貸款名稱、剩餘本金、利率與寬限期到期月份，指出哪一筆壞債最該優先處理、用哪一種低利工具置換最划算。
3. **借錢買原型與分戶紀律檢核**：檢視現有真實持股與設質張數結構，給出具體的部位與賬戶隔離優化建議。"""
                        resp_p, used_p_model = call_gemini_with_retry(client, ai_model_name, planner_prompt, status_cb=st.write)
                        planner_text = resp_p.text

                        st.write("2️⃣ 風控審查員 Critic Agent 正在以「模型維持率與 6～12 個月預備金」嚴格終審...")
                        critic_prompt = f"""你是一位結合《槓桿人生》生存底線與極度嚴格風控標準的審查員（Critic Agent）。
請拿著「真實財務快照」審核上方《槓桿人生》策略初稿，確保所有建議都守住不斷頭底線，並能讓使用者「看一眼就安心蓋牌」。

【真實財務快照】
{snapshot_str}

【《槓桿人生》策略初稿】
{planner_text}

【強制風控紅線】
1. **總槓桿一票否決**：投資淨槓桿若達到目前生命週期階段上限，必須一票否決任何新增借貸，優先要求降槓桿。
2. **質押維持率檢查**：遵循模型 250% 紅燈、300% 黃燈與 350% 增加曝險限制，擔保品下跌 40% 時檢查 150% 緩衝。無質押時略過。
3. **6～12 個月生存預備金**：升息與股災減息雙重壓力下，場外現金與短債預備金必須能支撐 ≥ 6 個月（理想 ≥ 12 個月）家庭支出與月付金。
4. **寬限期懸崖防禦**：升息後 DTI 與未來 10 年寬限期結束後之高峰 DTI 必須 ≤ 45%。

【輸出格式】
1. **蓋牌安心度總判決**：明確標示「🟢 五道防線穩固，可安心蓋牌長抱」、「🟡 有條件通過，需先完成微調」或「🔴 觸發槓桿紅線，立即降壓」。
2. **最關鍵的 2 個生存盲點提示**：直指具體數字（維持率缺口、寬限期到期懸崖、壞債利差或預備金月數）。
3. **蓋牌前必做的 3 步行動清單**：給出這週就能執行的 3 個具體步驟（含金額、標的或貸款處理順序），做完即可安心關掉螢幕。"""
                    elif ai_mode == "🧘 納瓦爾長期主義與減法檢核":
                        st.write("1️⃣ 納瓦爾視角顧問 Agent 正在檢視你的時間自由度、睡眠品質與槓桿結構...")
                        planner_prompt = f"""你深諳矽谷投資家納瓦爾（Naval Ravikant）的財富哲學：追求時間自由與內心平靜、善用程式碼與長期複利、極度重視「避免毀滅（Avoid Ruin）」、做減法而非盲目忙碌。
請嚴格根據以下由 Python 系統計算出的真實財務快照（單位：萬元 TWD），直接回答三個納瓦爾式核心拷問。{user_extra}

【不可篡改的財務快照】
{snapshot_str}

【必須直接回答的三個核心問題（繁體中文、冷靜俐落、引用真實數字）】
1. **睡眠品質與壓力源檢核**：在目前的真實持股、質押與逐筆貸款中，哪一塊正在消耗使用者的睡眠品質或隱藏毀滅風險？
2. **減法與「不作為」的勇氣**：哪些部位、負債或頻繁操作其實可以用「減法」簡化，把時間與注意力還給生活與長期複利？
3. **五年不看盤壓力測試**：如果接下來 5 年不能打開這個網站、也不能做任何短線調整，這份配置（含寬限期到期後的月付高峰與時間自由度）還能安心抱著嗎？需要做哪 1～3 個結構性簡化？"""
                        resp_p, used_p_model = call_gemini_with_retry(client, ai_model_name, planner_prompt, status_cb=st.write)
                        planner_text = resp_p.text

                        st.write("2️⃣ 風控審查員 Critic Agent 正在以「零焦慮反脆弱 ＋ 避免毀滅底線」終審...")
                        critic_prompt = f"""你是一位結合納瓦爾「避免毀滅」原則的極度嚴格風控審查員（Critic Agent）。
請拿著「真實財務快照」審核上方納瓦爾視角初稿，確保所有建議都守住現金流與不斷頭底線，且不給出多餘的複雜操作。

【真實財務快照】
{snapshot_str}

【納瓦爾視角初稿】
{planner_text}

【強制風控紅線】
1. 按快照檢查模型 250% 紅燈及擔保品下跌 40% 後 150% 緩衝，無質押時略過。
2. 升息後 DTI 與「未來 10 年寬限期結束後之高峰 DTI」必須 <= 45%。
3. 三重壓力下，現金與短債預備金必須能支撐 >= 6 個月。
4. 優先保護「時間自由度」與「安穩睡眠」，絕不為了不需要的額外報酬去冒失去已擁有自由的風險。

【輸出格式】
1. **反脆弱與平靜度判決**：標示「🟢 安心長抱」、「🟡 需做減法微調」或「🔴 過度緊繃，立即降壓」。
2. **最該砍掉的 2 個焦慮來源**：直指具體貸款名稱、過高槓桿或無效操作。
3. **納瓦爾極簡 3 步行動（做完就關掉螢幕）**：列出最精簡、具體可執行的 3 步結構調整。"""
                    else:
                        st.write("1️⃣ 財務規劃師 Agent 正在讀取真實持股與逐筆負債快照...")
                        planner_prompt = f"""你是一位頂尖的台灣私人財務規劃師，擅長運用低利槓桿（房貸、股票質押、正二 ETF）與多筆債務最佳化來加速財富自由。
請嚴格根據以下由 Python 系統計算出的真實財務快照（單位：萬元 TWD），針對主題「{ai_mode}」給出具體、可執行的規劃建議。{user_extra}

【不可篡改的財務快照】
{snapshot_str}

【輸出要求】
- 使用繁體中文，語氣專業、俐落、不說空話。
- 必須直接引用快照中的真實持股代號、貸款名稱、剩餘本金、利率與寬限期到期月份，不可自行編造數字。
- 明確列出 3 點具體行動方案（包含逐筆債務優先處理順序、金額或標的調整）。"""
                        resp_p, used_p_model = call_gemini_with_retry(client, ai_model_name, planner_prompt, status_cb=st.write)
                        planner_text = resp_p.text

                        st.write("2️⃣ 風控審查員 Critic Agent 正在以「三重壓力測試 ＋ 10 年月付金高峰」審查草案...")
                        critic_prompt = f"""你是一位極度嚴格的金融風控審查員（Critic Agent），專責挑出過度樂觀的槓桿盲點，守住客戶不破產、不斷頭的底線。
請拿著以下「真實財務快照」去嚴格審核「財務規劃師的草案」。

【真實財務快照】
{snapshot_str}

【財務規劃師草案】
{planner_text}

【強制風控紅線】
1. 按快照檢查模型 250% 紅燈及擔保品下跌 40% 後 150% 緩衝，無質押時略過。
2. 升息後 DTI 與「未來 10 年寬限期結束後之高峰 DTI」必須 <= 45%。
3. 三重壓力下，現金與短債預備金必須能支撐 >= 6 個月。
4. 整體真實槓桿不可超過目前 FIRE 階段建議上限（若已超過，必須要求降槓桿）。

【輸出格式】
1. **風控審查判決**：明確標示「🟢 通過」、「🟡 有條件通過」或「🔴 駁回並修正」。
2. **盲點與風險提示**：指出草案中忽略的寬限期懸崖、現金流、匯率、升息或報酬順序風險（最多 3 點）。
3. **最終核定行動清單**：綜合規劃師與風控意見，給出使用者「這週就可以直接照做」的最終 3 步行動清單（須明確指出各筆貸款處理順序）。"""
                    resp_c, used_c_model = call_gemini_with_retry(client, ai_model_name, critic_prompt, status_cb=st.write)
                    critic_text = resp_c.text

                    used_note = used_c_model if used_p_model == used_c_model else f"{used_p_model} / {used_c_model}"
                    st.session_state["ai_last_result"] = {"mode": ai_mode, "planner": planner_text, "critic": critic_text, "model": used_note}
                    status.update(label=f"✅ 雙代理 AI 深度診斷完成！（使用模型：{used_note}）", state="complete", expanded=False)
            except Exception as e:
                err_s = str(e)
                if "503" in err_s or "UNAVAILABLE" in err_s:
                    st.error("🚦 Gemini 雲端伺服器目前處於高負載尖峰（503 UNAVAILABLE），系統已自動重試並嘗試備援模型仍暫時無法回應。請稍候 30～60 秒再按一次，或至左側「顯示與連線設定」切換成 `gemini-2.5-flash-lite`。")
                else:
                    st.error(f"呼叫 Gemini API 時發生錯誤：{e}")

    if st.session_state.get("ai_last_result"):
        res_ai = st.session_state["ai_last_result"]
        st.divider()
        st.subheader(f"📋 AI 試算意見（{res_ai['mode']}）")
        with st.container(border=True):
            st.markdown("#### 🛡️ 風控審查員（Critic）終審意見與行動清單")
            st.markdown(res_ai["critic"])
        with st.expander("📝 查看初稿：財務規劃師 Agent 原始進攻草案", expanded=False):
            st.markdown(res_ai["planner"])

# ==========================================
# 8. 工作區 3：🏦 金流、負債與債務置換
# ==========================================
elif nav_page == "🏦 個人金流與負債":

    topbar("檢視每月收支、貸款高峰與負債置換情境。")
    sub_flow, sub_swap = st.tabs(["每月金流與還款", "債務置換試算"])

    with sub_flow:
        mode_choice = st.radio("📊 資產與配息計算來源：", ["持股明細（最近報價）", "十年回測期末資產"], index=0 if cfg["use_real_holdings"] else 1, horizontal=True, key="flow_asset_source_radio")
        want_real = mode_choice.startswith("持股明細")
        if want_real != cfg["use_real_holdings"]:
            st.session_state["cfg"]["use_real_holdings"] = want_real
            save_finance_config(st.session_state["cfg"])
            st.rerun()

        inc_synth_cf = st.checkbox(
            f"💰 計入牛市超額收割自製股息（依 {withdraw_alpha_pct:g}% 提領閥估算：+{est_synth_div_m_wan:,.2f} 萬/月｜{withdraw_purpose_note}）",
            value=False,
            key="flow_include_synth_div",
            help="開啟後將十年回測推算之月均牛市超額收割提領金額併入被動現金流與桑基圖（僅在高檔收割且防火牆滿額時單向開啟）。"
        )
        active_synth_m = est_synth_div_m_wan if inc_synth_cf else 0.0
        disp_total_inc_m = total_income_m + active_synth_m
        disp_free_cf_m = free_cf_m + active_synth_m
        disp_dti_pct = (total_debt_pmt_m / disp_total_inc_m * 100.0) if disp_total_inc_m > 0 else 0.0
        disp_passive_m = cfg["rent_monthly"] + div_m + active_synth_m
        disp_passive_cov = (disp_passive_m / total_debt_pmt_m * 100.0) if total_debt_pmt_m > 0 else 100.0

        nhi_note = f"已扣健保 {nhi_fee_yr:.2f}萬/年" if nhi_fee_yr > 0 else "免扣健保"
        render_metrics([
            ("每月自由現金流", f"{disp_free_cf_m:,.2f} 萬", "足夠 4~6 萬存股" if disp_free_cf_m >= 6.0 else ("足夠 4 萬存股" if disp_free_cf_m >= 4.0 else "低於 4 萬基準")),
            ("負債收支比 DTI", f"{disp_dti_pct:.1f}%" if disp_total_inc_m > 0 else "—", "尚無收入" if disp_total_inc_m <= 0 else "🟢 低於 40%" if disp_dti_pct < 40 else ("🟡 警戒" if disp_dti_pct <= 50 else "🔴 過高"), "off"),
            ("整體真實槓桿", f"{real_leverage:.2f}x" if net_worth_wan > 0 else "無法計算", f"淨資產 {net_worth_wan:,.0f} 萬", "off"),
            ("被動收入覆蓋率", f"{disp_passive_cov:.1f}%", f"實領 {disp_passive_m:,.2f} 萬/月｜{nhi_note}"),
        ])
        st.caption(f"🔎 目前口徑：**{asset_source_label}**（股票ETF市值 {port_val_wan:,.1f} 萬、質押擔保品 {pledge_base_wan:,.1f} 萬、月均實領股息 {div_m:,.2f} 萬" + (f" ＋ 牛市自製股息 {active_synth_m:,.2f} 萬" if active_synth_m > 0 else "") + "）")

        with st.expander("💰 展開：牛市超額收割提領閥即時檢核（三道安全閘門）", expanded=bull_withdraw_ready):
            g1_txt = f"🟢 已達極高檔（台股 S={latest['tw_S']:+.2f} / 美股 S={latest['us_S']:+.2f}）" if gate1_bull_signal else f"⚪ 未達極高檔（台股 S={latest['tw_S']:+.2f} / 美股 S={latest['us_S']:+.2f}，門檻 +2.20/+2.00）"
            g2_txt = f"🟢 已 100% 滿額（短債折價後 {bond_after_fx_wan:,.1f} 萬 ≥ 應切帳 {tier1_reserved_total_wan:,.1f} 萬）" if gate2_firewall_full else f"🟡 尚有缺口（短債折價後 {bond_after_fx_wan:,.1f} 萬 < 應切帳 {tier1_reserved_total_wan:,.1f} 萬）"
            g3_txt = f"🟢 自由短債溢出 {tier2_surplus_bond_wan:,.1f} 萬（維持率與槓桿安全）" if gate3_buffer_surplus else f"⚪ 尚無 20% 溢出短債（自由短債 {tier2_free_bond_wan:,.1f} 萬 / 20% 基準 {tier2_target_bond_wan:,.1f} 萬）"
            st.markdown("\n".join([
                f"- **閘門 ① 高檔收割訊號**：{g1_txt}",
                f"- **閘門 ② 第 1 層防火牆滿額**：{g2_txt}",
                f"- **閘門 ③ 第 2 層 20% 溢出與風控**：{g3_txt}",
                f"- **本期可提領自製股息**：**`{bull_withdraw_now_wan:,.1f} 萬元`**（分流比例 `{withdraw_alpha_pct:g}%`｜用途：{withdraw_purpose_note}）",
            ]))

        labels = ["薪資收入", "房屋租金", "實領 ETF 股息", "每月總收入", "固定生活費", "房貸總月繳", "信貸總月繳", "質押與保單息", "存股／資產周轉餘裕", "牛市自製股息"]
        n_colors = ["#06b6d4", "#10b981", "#22c55e", "#3b82f6", "#a855f7", "#ef4444", "#8b5cf6", "#f59e0b", "#eab308", "#f472b6"]
        src, tgt, vals, l_cols = [], [], [], []
        def add_l(s, t, v, c):
            if v > 0.01:
                src.append(s); tgt.append(t); vals.append(round(v, 2)); l_cols.append(c)
        add_l(0, 3, cfg["salary_monthly"], "rgba(6,182,212,0.45)")
        add_l(1, 3, cfg["rent_monthly"], "rgba(16,185,129,0.45)")
        add_l(2, 3, div_m, "rgba(34,197,94,0.45)")
        add_l(9, 3, active_synth_m, "rgba(244,114,182,0.50)")
        add_l(3, 4, cfg["living_expense"], "rgba(168,85,247,0.45)")
        add_l(3, 5, mort_pmt_total, "rgba(239,68,68,0.45)")
        add_l(3, 6, pl_pmt_total, "rgba(139,92,246,0.45)")
        add_l(3, 7, other_int_m, "rgba(245,158,11,0.45)")
        add_l(3, 8, max(0.0, disp_free_cf_m), "rgba(234,179,8,0.55)")

        fig_sankey = go.Figure(data=[go.Sankey(node=dict(pad=18, thickness=18, label=labels, color=n_colors), link=dict(source=src, target=tgt, value=vals, color=l_cols))])
        fig_sankey.update_layout(title="每月現金流向圖（萬元 TWD）", height=380, template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", font=dict(size=12, color="#f8fafc"), margin=dict(l=15, r=15, t=45, b=15))

        ladder_df = pd.DataFrame([
            {"工具": "房貸增貸空間 (7成)", "可用額度(萬)": avail_mort_refi, "利率(%)": avg_mort_rate, "顏色": "#06b6d4"},
            {"工具": f"底倉質押 ({target_mr_pct:g}%維持率)", "可用額度(萬)": avail_pledge_safe, "利率(%)": cfg["pledge_rate"], "顏色": "#10b981"},
            {"工具": "保單貸款總空間", "可用額度(萬)": avail_policy, "利率(%)": avg_policy_rate, "顏色": "#8b5cf6"},
            {"工具": "個人信貸剩餘額度", "可用額度(萬)": avail_pl, "利率(%)": avg_pl_rate, "顏色": "#ec4899"},
        ]).sort_values("利率(%)", ascending=False)
        if mr_missing:
            ladder_df = ladder_df[~ladder_df["工具"].str.startswith("底倉質押")]
        fig_lad = go.Figure(go.Bar(y=ladder_df["工具"], x=ladder_df["可用額度(萬)"], orientation="h", marker_color=ladder_df["顏色"], text=[f"{v:,.0f}萬 ({r:.2f}%)" for v, r in zip(ladder_df["可用額度(萬)"], ladder_df["利率(%)"])], textposition="auto"))
        fig_lad.update_layout(title="借款成本與剩餘額度試算", xaxis_title="萬元 TWD", height=380, template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", margin=dict(l=15, r=20, t=45, b=35))

        if is_mobile:
            show_chart(fig_sankey, mobile_height=310)
            show_chart(fig_lad, mobile_height=290)
        else:
            col_l, col_r = st.columns([1.15, 1.0])
            with col_l:
                show_chart(fig_sankey)
            with col_r:
                show_chart(fig_lad)
        if mr_missing:
            st.warning(mr_note + " 目前暫不估算質押額度。")
        else:
            st.caption(
                f"🛡️ **目標維持率反推質押上限**：底倉擔保品 `{pledge_base_wan:,.1f} 萬` ÷ 目標維持率 `{target_mr_pct:g}%`"
                f" ＝ 反推可借總上限 **`{pledge_ceiling_mr_wan:,.1f} 萬`**（等效 `{implied_ltv_pct:.1f}%` 成數；已借 `{cfg['pledge_used']:,.1f} 萬`，剩餘可動用 **`{avail_pledge_safe:,.1f} 萬`**）"
            )
        st.caption("各類額度均為模型估算，實際核貸條件請依金融機構審核結果。")

        st.divider()
        st.subheader("🧱 三層資金防火牆分布堆疊圖（第 0 層 × 第 1 層 × 第 2 層）")
        st.caption("還款緩衝僅採計未設質的 00865B。已設質及其他債券另列，匯損預留單獨顯示，避免同一筆錢同時用於還款和輪動。")

        # 計算第 0 / 1 / 2 層實際金額切分（總和嚴格等於 tier0_cash_wan + port_val_wan，零重複計算）
        act_t1_pl_wan = min(liquid_bond_wan, tier1_pl_12m_wan)
        act_t1_plg_wan = min(max(0.0, liquid_bond_wan - act_t1_pl_wan), tier1_pledge_match_wan)
        act_t1_covered_wan = act_t1_pl_wan + act_t1_plg_wan
        act_t2_bond_wan = tier2_free_bond_wan
        fx_reserved_wan = max(0.0, liquid_bond_wan - act_t1_covered_wan - act_t2_bond_wan)
        act_t2_total_wan = act_t2_bond_wan + eq_1x_wan + eq_2x_wan
        total_pool_all_wan = tier0_cash_wan + port_val_wan

        # 藍圖基準配置（12個月生活預備金 ＋ 第1層全額切帳 ＋ 第2層 40%原型 / 40%正二 / 20%策略短債扣除第1層後餘額）
        bench_t2_bond_wan = max(0.0, port_val_wan * 0.20 - tier1_reserved_total_wan)
        bench_t2_1x_wan = port_val_wan * 0.40
        bench_t2_2x_wan = port_val_wan * 0.40

        x_cats = ["實際現有分布", "藍圖建議基準"]
        fw_traces = [
            ("第0層｜生活緊急預備金 (活存隔離)", [tier0_cash_wan, tier0_req_12m_wan], "#06b6d4"),
            ("第1層｜12個月信貸本息預留",      [act_t1_pl_wan, tier1_pl_12m_wan], "#f59e0b"),
            ("第1層｜質押等額現金牆",          [act_t1_plg_wan, tier1_pledge_match_wan], "#f97316"),
            ("匯損預留", [fx_reserved_wan, 0.0], "#64748b"),
            ("已設質及其他債券", [max(0.0, val_bond_wan-liquid_bond_wan), 0.0], "#577897"),
            ("第2層｜超額自由策略短債",        [act_t2_bond_wan, bench_t2_bond_wan], "#10b981"),
            ("第2層｜1x 原型核心 (0050/00662)", [eq_1x_wan, bench_t2_1x_wan], "#38bdf8"),
            ("第2層｜2x 正二輪動 (00685L/00670L)", [eq_2x_wan, bench_t2_2x_wan], "#8b5cf6"),
        ]

        fig_fw_stack = go.Figure()
        for tr_name, tr_vals, tr_col in fw_traces:
            fig_fw_stack.add_trace(
                go.Bar(
                    x=x_cats,
                    y=[round(v, 1) for v in tr_vals],
                    name=tr_name,
                    marker_color=tr_col,
                    text=[f"{v:,.1f}萬" if v >= max(5.0, total_pool_all_wan * 0.035) else "" for v in tr_vals],
                    textposition="inside",
                    insidetextanchor="middle",
                    hovertemplate=f"<b>{tr_name}</b><br>%{{x}}：%{{y:,.1f}} 萬<extra></extra>",
                )
            )
        fig_fw_stack.update_layout(
            title="細部資金職責堆疊對照（萬元 TWD）",
            barmode="stack",
            yaxis_title="萬元 TWD",
            height=410,
            hovermode="x unified",
            template="plotly_dark",
            paper_bgcolor="#0f172a",
            plot_bgcolor="#111827",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5, font=dict(size=10.5)),
            margin=dict(l=50, r=20, t=85, b=35),
        )
        fig_fw_stack.update_yaxes(gridcolor="rgba(148, 163, 184, 0.12)")

        # 右側：三層總量「實際水位 vs 安全門檻」並排堆疊對照圖
        layer_names = ["第 0 層<br>生活緊急預備金", "第 1 層<br>債務對沖緩衝池", "第 2 層<br>雙週量化輪動池"]
        fig_fw_layer_cmp = go.Figure()
        fig_fw_layer_cmp.add_trace(
            go.Bar(
                x=layer_names,
                y=[round(tier0_cash_wan, 1), round(act_t1_covered_wan, 1), round(act_t2_total_wan, 1)],
                name="實際現有金額 (萬)",
                marker_color=["#06b6d4", "#f59e0b", "#10b981"],
                text=[f"{tier0_cash_wan:,.1f}萬", f"{act_t1_covered_wan:,.1f}萬", f"{act_t2_total_wan:,.1f}萬"],
                textposition="outside",
                hovertemplate="<b>%{x}</b><br>實際現有：%{y:,.1f} 萬<extra></extra>",
            )
        )
        fig_fw_layer_cmp.add_trace(
            go.Bar(
                x=layer_names,
                y=[round(tier0_req_12m_wan, 1), round(tier1_reserved_total_wan, 1), round(bench_t2_1x_wan + bench_t2_2x_wan + bench_t2_bond_wan, 1)],
                name="藍圖安全／理想門檻 (萬)",
                marker_color="rgba(148, 163, 184, 0.35)",
                marker_line=dict(color="#cbd5e1", width=1.2),
                text=[f"12月 {tier0_req_12m_wan:,.1f}萬", f"應切 {tier1_reserved_total_wan:,.1f}萬", f"基準 {bench_t2_1x_wan + bench_t2_2x_wan + bench_t2_bond_wan:,.1f}萬"],
                textposition="outside",
                hovertemplate="<b>%{x}</b><br>藍圖門檻：%{y:,.1f} 萬<extra></extra>",
            )
        )
        max_layer_y = max(
            tier0_cash_wan, tier0_req_12m_wan,
            act_t1_covered_wan, tier1_reserved_total_wan,
            act_t2_total_wan, bench_t2_1x_wan + bench_t2_2x_wan + bench_t2_bond_wan,
            10.0
        ) * 1.18
        fig_fw_layer_cmp.update_layout(
            title="各層級總金額 vs 安全門檻（萬元 TWD）",
            barmode="group",
            yaxis_title="萬元 TWD",
            yaxis=dict(range=[0, max_layer_y], gridcolor="rgba(148, 163, 184, 0.12)"),
            height=410,
            hovermode="x unified",
            template="plotly_dark",
            paper_bgcolor="#0f172a",
            plot_bgcolor="#111827",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5, font=dict(size=10.5)),
            margin=dict(l=50, r=20, t=85, b=35),
        )

        if is_mobile:
            show_chart(fig_fw_stack, mobile_height=360)
            show_chart(fig_fw_layer_cmp, mobile_height=330)
        else:
            fw_c1, fw_c2 = st.columns([1.15, 1.0])
            with fw_c1:
                show_chart(fig_fw_stack)
            with fw_c2:
                show_chart(fig_fw_layer_cmp)

        t0_share = (tier0_cash_wan / total_pool_all_wan * 100.0) if total_pool_all_wan > 0 else 0.0
        t1_share = (act_t1_covered_wan / total_pool_all_wan * 100.0) if total_pool_all_wan > 0 else 0.0
        t2_share = (act_t2_total_wan / total_pool_all_wan * 100.0) if total_pool_all_wan > 0 else 0.0
        st.caption(
            f"📊 **三層資金結構占比（總資金池 {total_pool_all_wan:,.1f} 萬）**："
            f"第 0 層生活預備金 **`{tier0_cash_wan:,.1f} 萬` ({t0_share:.1f}%)** ｜ "
            f"第 1 層債務對沖緩衝 **`{act_t1_covered_wan:,.1f} 萬` ({t1_share:.1f}%)** ｜ "
            f"第 2 層量化輪動核心 **`{act_t2_total_wan:,.1f} 萬` ({t2_share:.1f}%)**"
        )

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
            st.info("目前沒有可估算的配息。到「編輯財務資料」輸入持股，再按「套用並查詢配息」。")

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
            (False, "warning", "**模型維持率**\n\n質押資料待核對") if mr_missing else (crash40_mr >= 130, "error", f"**擔保品下跌 40%**\n\n{'無質押' if cfg['pledge_used']==0 else f'{crash40_mr:.0f}%'}"),
            (real_leverage <= target_lev_range[1], "warning", f"**階段槓桿檢核**\n\n{real_leverage:.2f}x（上限 {target_lev_range[1]:.1f}x）" if net_worth_wan > 0 else "整體淨值未大於零，槓桿倍率不適用"),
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
        if mr_missing:
            st.warning(mr_note + " 暫停債務置換試算。")
            st.stop()
        active_pls = [x for x in pl_details if x["rem_bal"] > 0.1]
        if not active_pls:
            st.info("目前無剩餘個人信貸餘額，無需進行高息信貸置換。")
        else:
            pl_options = [f"{x['名稱']}（餘額 {x['rem_bal']:,.1f}萬｜利率 {x['年利率(%)']:.2f}%｜剩 {x['rem_months']}期）" for x in active_pls]
            sel_pl_idx = st.selectbox("🎯 選擇要置換的高息信貸：", range(len(active_pls)), format_func=lambda idx: pl_options[idx])
            target_pl = active_pls[sel_pl_idx]
            pl_bal, pl_rate, pl_months, target_pl_pmt = target_pl["rem_bal"], target_pl["年利率(%)"], max(1, target_pl["rem_months"]), target_pl["cur_pmt"]

            if is_mobile:
                swap_tool = st.radio("置換資金來源：", ["底倉股票質押 (僅繳息)", "房貸轉增貸 (30年期估算)"], horizontal=True)
                swap_mr_in = st.number_input("目標維持率（%）", min_value=167, max_value=600, value=int(round(target_mr_pct)), step=10, key="swap_target_mr_input")
            else:
                st_c1, st_c2 = st.columns([1.6, 1.0])
                with st_c1:
                    swap_tool = st.radio("置換資金來源：", ["底倉股票質押 (僅繳息)", "房貸轉增貸 (30年期估算)"], horizontal=True)
                with st_c2:
                    swap_mr_in = st.number_input("目標維持率（%）", min_value=167, max_value=600, value=int(round(target_mr_pct)), step=10, key="swap_target_mr_input", help="輸入後會同步更新個人財務設定。")

            if int(swap_mr_in) != int(round(target_mr_pct)):
                new_mr_v = int(swap_mr_in)
                st.session_state["cfg"]["target_mr_pct"] = new_mr_v
                st.session_state["cfg"]["safe_ltv"] = int(round(10000.0 / new_mr_v))
                st.session_state["val_target_mr_input"] = new_mr_v
                save_finance_config(st.session_state["cfg"])
                st.rerun()

            is_pledge_swap = swap_tool.startswith("底倉股票質押")
            tool_avail = avail_pledge_safe if is_pledge_swap else avail_mort_refi
            tool_rate = cfg["pledge_rate"] if is_pledge_swap else avg_mort_rate
            max_swap_amt = min(pl_bal, tool_avail)
            if is_pledge_swap:
                st.caption(f"📌 依目標維持率 **{target_mr_pct:g}%**（等效 {implied_ltv_pct:.1f}% 成數）反推可借總上限 **{pledge_ceiling_mr_wan:,.1f} 萬**，扣除已借 {cfg['pledge_used']:,.1f} 萬後剩餘可用 **{avail_pledge_safe:,.1f} 萬**")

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
                st.dataframe(comp_df, **STRETCH, hide_index=True)


# ==========================================
# 9. 工作區 4：📊 策略回測與訊號圖表
# ==========================================
elif nav_page == "📊 策略與回測":

    header("策略與回測", f"完整週線 {data.index[0]:%Y-%m-%d} 至 {latest_date}。歷史模擬含代理標的回補，績效不代表未來結果。", source_tag, tag_tone)

    t_perf, t_tw, t_us, t_val = st.tabs(["績效比較", "台股 0050", "美股 QQQ", "金額與質押"])

    def resample_by_freq(df_in, freq_label):
        if freq_label == "月底":
            return df_in.resample("ME").last().dropna()
        elif freq_label == "季底":
            return df_in.resample("QE").last().dropna()
        return df_in.copy()

    linked_data = data
    linked_res_1x = res_1x
    linked_res_2x = res_2x
    linked_res_opt = res_opt
    linked_res_opt_custom = res_opt
    linked_res_opt_7etf = res_opt
    linked_res_opt_7etf_custom = res_opt
    linked_custom_sym = "00878"
    linked_strat_mode = "兩者都選"
    linked_active_versions = []
    linked_range_str = f"{data.index[0].strftime('%Y-%m-%d')} ~ {data.index[-1].strftime('%Y-%m-%d')}"

    def render_return_trend_charts(strat_map_in, selected_strats_in, start_ts_in, freq_key: str):
        if not selected_strats_in:
            st.info("請於「績效比較」至少勾選一個投資組合以顯示報酬率趨勢圖。")
            return
        roi_freq = st.radio("報酬率趨勢圖週期：", ["月底", "季底", "每週"], horizontal=True, key=freq_key)

        def _add_ret_cols(df_in):
            d = df_in.copy()
            ratio = np.where(d["Invested"] > 0, d["Equity"] / d["Invested"], 1.0)
            d["cum_roi"] = (ratio - 1.0) * 100.0
            years_elapsed = (d.index - start_ts_in).days / 365.25
            safe_years = np.where(years_elapsed >= 1.0, years_elapsed, 1.0)
            d["ann_roi"] = np.where(
                (years_elapsed >= 1.0) & (d["Invested"] > 0),
                (np.power(np.maximum(ratio, 1e-6), 1.0 / safe_years) - 1.0) * 100.0,
                np.nan,
            )
            return d

        fig_ret_pair = make_subplots(
            rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.09,
            row_heights=[0.50, 0.50],
            subplot_titles=(
                f"累積報酬率趨勢圖（%｜{roi_freq}）",
                f"年化報酬率趨勢圖（%｜{roi_freq}｜滿 1 年起繪製）",
            )
        )
        for nm in selected_strats_in:
            if nm not in strat_map_in:
                continue
            rdf, _, col_hex, dash_t, disp_lbl = strat_map_in[nm]
            df_r = _add_ret_cols(resample_by_freq(rdf, roi_freq))
            is_opt_line = nm.startswith("五檔優化") or nm.startswith("七檔優化")
            ann_color = "#38bdf8" if nm == "五檔優化策略 (00865B)" else col_hex
            fig_ret_pair.add_trace(
                go.Scatter(
                    x=df_r.index,
                    y=df_r["cum_roi"],
                    name=disp_lbl,
                    legendgroup=f"ret_grp_{nm}",
                    line=dict(color=col_hex, width=2.4 if is_opt_line else 1.6, dash=dash_t),
                    fill="tozeroy" if nm in ("五檔優化策略 (00865B)", "七檔優化策略 (00865B)") else None,
                    fillcolor="rgba(16, 185, 129, 0.08)" if nm in ("五檔優化策略 (00865B)", "七檔優化策略 (00865B)") else None,
                ),
                row=1, col=1
            )
            fig_ret_pair.add_trace(
                go.Scatter(
                    x=df_r.index,
                    y=df_r["ann_roi"],
                    name=f"{disp_lbl} 年化",
                    legendgroup=f"ret_grp_{nm}",
                    showlegend=False,
                    line=dict(color=ann_color, width=2.4 if is_opt_line else 1.6, dash=dash_t),
                    fill="tozeroy" if nm in ("五檔優化策略 (00865B)", "七檔優化策略 (00865B)") else None,
                    fillcolor="rgba(56, 189, 248, 0.08)" if nm in ("五檔優化策略 (00865B)", "七檔優化策略 (00865B)") else None,
                ),
                row=2, col=1
            )
        fig_ret_pair.add_hline(y=0, line_dash="dot", line_color="rgba(148, 163, 184, 0.4)", line_width=1, row=1, col=1)
        fig_ret_pair.add_hline(y=0, line_dash="dot", line_color="rgba(148, 163, 184, 0.4)", line_width=1, row=2, col=1)
        fig_ret_pair.update_layout(
            height=660,
            hovermode="x unified",
            template="plotly_dark",
            paper_bgcolor="#0f172a",
            plot_bgcolor="#111827",
            legend=dict(orientation="h", yanchor="bottom", y=1.03, xanchor="center", x=0.5, font=dict(size=10.5)),
            margin=dict(l=50, r=25, t=65, b=35),
        )
        fig_ret_pair.update_yaxes(title_text="累積 (%)", gridcolor="rgba(148, 163, 184, 0.12)", row=1, col=1)
        fig_ret_pair.update_yaxes(title_text="年化 (%)", gridcolor="rgba(148, 163, 184, 0.12)", row=2, col=1)
        show_chart(fig_ret_pair, mobile_height=520)
        st.caption("ℹ️ 報酬率皆以所選區間之「總投入本金」為分母計算，屬保守口徑。")

    CUSTOM_BUF_PRESETS = {
        "00878（國泰永續高股息）": "00878",
        "0056（元大高股息）": "0056",
        "VT（全球股市 ETF）": "VT",
        "00713（元大高息低波）": "00713",
        "00919（群益台灣精選高息）": "00919",
        "006208（富邦台50）": "006208",
        "TLT（美國20年公債）": "TLT",
        "✏️ 自行輸入代號...": "__CUSTOM__",
    }
    STRAT_MODE_OPTS = [
        "五檔策略 (20:20 / 20:20 / 20)",
        "七檔策略 (15:10:15 / 15:10:15 / 20)",
        "兩者都選 (五檔 × 七檔同步對照)",
    ]

    with t_perf:
        with st.container(border=True):
            # Step 1 & Step 2
            if is_mobile:
                time_preset = st.selectbox("01　回測區間", ["全部期間", "近 5 年", "近 3 年", "近 1 年", "自訂區間"], index=0, key="perf_time_preset")
                strat_mode_choice = st.radio("02　比較策略", STRAT_MODE_OPTS, index=2, key="perf_strat_mode")
            else:
                s12_c1, s12_c2 = st.columns([1.05, 2.35])
                with s12_c1:
                    time_preset = st.selectbox("01　回測區間", ["全部期間", "近 5 年", "近 3 年", "近 1 年", "自訂區間"], index=0, key="perf_time_preset")
                with s12_c2:
                    strat_mode_choice = st.radio("02　比較策略", STRAT_MODE_OPTS, index=2, horizontal=True, key="perf_strat_mode")

            use_5etf_mode = strat_mode_choice.startswith("五檔") or strat_mode_choice.startswith("兩者都選")
            use_7etf_mode = strat_mode_choice.startswith("七檔") or strat_mode_choice.startswith("兩者都選")

            # 第 3 步: 選擇緩衝池 ETF 標的
            if is_mobile:
                buf_preset_lbl = st.selectbox("03　自訂緩衝池 ETF", list(CUSTOM_BUF_PRESETS.keys()), index=0, key="perf_custom_buf_preset")
                if CUSTOM_BUF_PRESETS[buf_preset_lbl] == "__CUSTOM__":
                    custom_buf_input = st.text_input("輸入台／美股代號（如 00929、00830、VOO、SCHD）", value="00878", key="perf_custom_buf_text")
                else:
                    custom_buf_input = CUSTOM_BUF_PRESETS[buf_preset_lbl]
            else:
                bc1, bc2 = st.columns([1.35, 1.65])
                with bc1:
                    buf_preset_lbl = st.selectbox(
                        "03　自訂緩衝池 ETF",
                        list(CUSTOM_BUF_PRESETS.keys()),
                        index=0,
                        key="perf_custom_buf_preset",
                    )
                with bc2:
                    if CUSTOM_BUF_PRESETS[buf_preset_lbl] == "__CUSTOM__":
                        custom_buf_input = st.text_input("✏️ 請輸入任意台股／美股代號（如 00929、00830、VOO、SCHD）", value="00878", key="perf_custom_buf_text")
                    else:
                        custom_buf_input = CUSTOM_BUF_PRESETS[buf_preset_lbl]
                        st.markdown("<div style='height: 30px;'></div>", unsafe_allow_html=True)
                        st.caption(f"目前自訂緩衝池：**{custom_buf_input}**（保留原 00865B 短債版，同步對照）")

            custom_sym_preview = str(custom_buf_input or "").strip().upper().replace(".TW", "").replace(".TWO", "") or "00878"
            FIVE_BASE_KEY = "五檔優化策略 (00865B)"
            FIVE_CUST_KEY = f"五檔優化策略 ({custom_sym_preview}版)"
            SEVEN_BASE_KEY = "七檔優化策略 (00865B)"
            SEVEN_CUST_KEY = f"七檔優化策略 ({custom_sym_preview}版)"

            all_strats = ["0050+00662", "00685L + 00670L"]
            if use_5etf_mode:
                all_strats.append(FIVE_BASE_KEY)
                if custom_sym_preview != "00865B":
                    all_strats.append(FIVE_CUST_KEY)
            if use_7etf_mode:
                all_strats.append(SEVEN_BASE_KEY)
                if custom_sym_preview != "00865B":
                    all_strats.append(SEVEN_CUST_KEY)

            # Step 4 & Step 5
            if is_mobile:
                selected_strats = st.multiselect("04　顯示的投資組合", options=all_strats, default=all_strats, key="perf_selected_strats")
                mc1, mc2 = st.columns(2)
                with mc1:
                    perf_dca_tw_wan = st.number_input("台股月存 (萬)", 0.0, 100.0, 2.0, 0.5, key="perf_dca_tw_wan")
                with mc2:
                    perf_dca_us_wan = st.number_input("美股月存 (萬)", 0.0, 100.0, 2.0, 0.5, key="perf_dca_us_wan")
            else:
                s45_c1, s45_c2, s45_c3 = st.columns([2.10, 0.72, 0.72])
                with s45_c1:
                    selected_strats = st.multiselect("04　顯示的投資組合", options=all_strats, default=all_strats, key="perf_selected_strats")
                with s45_c2:
                    perf_dca_tw_wan = st.number_input("台股月存(萬)", 0.0, 100.0, 2.0, 0.5, key="perf_dca_tw_wan", help="每月投入台股池金額；大跌加碼時自動以 1.5 倍投入。")
                with s45_c3:
                    perf_dca_us_wan = st.number_input("美股月存(萬)", 0.0, 100.0, 2.0, 0.5, key="perf_dca_us_wan", help="每月投入美股池金額；大跌加碼時自動以 1.5 倍投入。")

            # 依 Step 2 所選策略動態顯示初始資金輸入列
            init_0050 = float(st.session_state.get("init_0050", 20.0))
            init_00662 = float(st.session_state.get("init_00662", 20.0))
            init_00685L = float(st.session_state.get("init_00685L", 20.0))
            init_00670L = float(st.session_state.get("init_00670L", 20.0))
            init_00865B = float(st.session_state.get("init_00865B", 20.0))

            init7_0050 = float(st.session_state.get("init7_0050", 15.0))
            init7_00685L = float(st.session_state.get("init7_00685L", 10.0))
            init7_00935 = float(st.session_state.get("init7_00935", 15.0))
            init7_00662 = float(st.session_state.get("init7_00662", 15.0))
            init7_00670L = float(st.session_state.get("init7_00670L", 10.0))
            init7_00830 = float(st.session_state.get("init7_00830", 15.0))
            init7_00865B = float(st.session_state.get("init7_00865B", 20.0))

            if use_5etf_mode:
                if is_mobile:
                    with st.expander("💰 展開：五檔優化策略初始資金 (20:20 / 20:20 / 20 萬元)", expanded=False):
                        ic1, ic2 = st.columns(2)
                        with ic1:
                            init_0050 = st.number_input("0050 (萬)", 0.0, 5000.0, init_0050, 5.0, key="init_0050")
                            init_00685L = st.number_input("00685L (萬)", 0.0, 5000.0, init_00685L, 5.0, key="init_00685L")
                            init_00865B = st.number_input(f"00865B / {custom_sym_preview} (萬)", 0.0, 5000.0, init_00865B, 5.0, key="init_00865B")
                        with ic2:
                            init_00662 = st.number_input("00662 (萬)", 0.0, 5000.0, init_00662, 5.0, key="init_00662")
                            init_00670L = st.number_input("00670L (萬)", 0.0, 5000.0, init_00670L, 5.0, key="init_00670L")
                else:
                    st.markdown("**💰 五檔優化策略初始資金（萬元）**")
                    ic1, ic2, ic3, ic4, ic5 = st.columns(5)
                    with ic1:
                        init_0050 = st.number_input("0050 (萬)", 0.0, 5000.0, init_0050, 5.0, key="init_0050")
                    with ic2:
                        init_00662 = st.number_input("00662 (萬)", 0.0, 5000.0, init_00662, 5.0, key="init_00662")
                    with ic3:
                        init_00685L = st.number_input("00685L (萬)", 0.0, 5000.0, init_00685L, 5.0, key="init_00685L")
                    with ic4:
                        init_00670L = st.number_input("00670L (萬)", 0.0, 5000.0, init_00670L, 5.0, key="init_00670L")
                    with ic5:
                        init_00865B = st.number_input(f"00865B / {custom_sym_preview} (萬)", 0.0, 5000.0, init_00865B, 5.0, key="init_00865B", help="在「00865B 版」配置為短債；在「自訂緩衝版」配置為 第 3 步 選擇的緩衝標的。")

            if use_7etf_mode:
                if is_mobile:
                    with st.expander("🧩 展開：七檔優化策略初始資金 (15:10:15 / 15:10:15 / 20 萬元)", expanded=False):
                        sc1, sc2 = st.columns(2)
                        with sc1:
                            init7_0050   = st.number_input("🇹🇼 0050 (15%｜萬)",   0.0, 5000.0, init7_0050, 5.0, key="init7_0050")
                            init7_00685L = st.number_input("🇹🇼 00685L (10%｜萬)", 0.0, 5000.0, init7_00685L, 5.0, key="init7_00685L")
                            init7_00935  = st.number_input("🇹🇼 00935 (15%｜萬)",  0.0, 5000.0, init7_00935, 5.0, key="init7_00935")
                            init7_00865B = st.number_input(f"🛡️ 00865B / {custom_sym_preview} (20%｜萬)", 0.0, 5000.0, init7_00865B, 5.0, key="init7_00865B")
                        with sc2:
                            init7_00662  = st.number_input("🇺🇸 00662 (15%｜萬)",  0.0, 5000.0, init7_00662, 5.0, key="init7_00662")
                            init7_00670L = st.number_input("🇺🇸 00670L (10%｜萬)", 0.0, 5000.0, init7_00670L, 5.0, key="init7_00670L")
                            init7_00830  = st.number_input("🇺🇸 00830 (15%｜萬)",  0.0, 5000.0, init7_00830, 5.0, key="init7_00830")
                else:
                    st.markdown("**🧩 七檔優化策略初始資金（萬元）**")
                    sc1, sc2, sc3, sc4, sc5, sc6, sc7 = st.columns(7)
                    with sc1:
                        init7_0050   = st.number_input("🇹🇼 0050 (15%)",   0.0, 5000.0, init7_0050, 5.0, key="init7_0050")
                    with sc2:
                        init7_00685L = st.number_input("🇹🇼 00685L (10%)", 0.0, 5000.0, init7_00685L, 5.0, key="init7_00685L")
                    with sc3:
                        init7_00935  = st.number_input("🇹🇼 00935 (15%)",  0.0, 5000.0, init7_00935, 5.0, key="init7_00935")
                    with sc4:
                        init7_00662  = st.number_input("🇺🇸 00662 (15%)",  0.0, 5000.0, init7_00662, 5.0, key="init7_00662")
                    with sc5:
                        init7_00670L = st.number_input("🇺🇸 00670L (10%)", 0.0, 5000.0, init7_00670L, 5.0, key="init7_00670L")
                    with sc6:
                        init7_00830  = st.number_input("🇺🇸 00830 (15%)",  0.0, 5000.0, init7_00830, 5.0, key="init7_00830")
                    with sc7:
                        init7_00865B = st.number_input(f"🛡️ 00865B/{custom_sym_preview}", 0.0, 5000.0, init7_00865B, 5.0, key="init7_00865B")

            total_init_wan = init_0050 + init_00662 + init_00685L + init_00670L + init_00865B
            total_init7_wan = init7_0050 + init7_00685L + init7_00935 + init7_00662 + init7_00670L + init7_00830 + init7_00865B
            total_dca_wan = perf_dca_tw_wan + perf_dca_us_wan
            cap_parts = []
            if use_5etf_mode:
                cap_parts.append(f"五檔初始本金：**{total_init_wan:,.1f} 萬**")
            if use_7etf_mode:
                cap_parts.append(f"七檔初始本金：**{total_init7_wan:,.1f} 萬**（00935／00830 上市前區間已自動無縫回補）")
            cap_parts.append(f"常態月存：**{total_dca_wan:,.1f} 萬**（台 {perf_dca_tw_wan:g}萬 / 美 {perf_dca_us_wan:g}萬）")
            st.caption("📌 " + " ｜ ".join(cap_parts))

            min_dt, max_dt = data.index[0].date(), data.index[-1].date()
            if time_preset == "全部期間":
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
            st.stop()
        elif total_dca_wan <= 0 and ((use_5etf_mode and total_init_wan <= 0) or (use_7etf_mode and total_init7_wan <= 0)):
            st.warning("每個選取的策略都需要初始本金或每月投入金額。")
            st.stop()
        else:
            custom_init_alloc = {"tw_1x": init_0050 * 1e4, "us_1x": init_00662 * 1e4, "tw_2x": init_00685L * 1e4, "us_2x": init_00670L * 1e4, "bond": init_00865B * 1e4}
            custom_init_alloc_7etf = {
                "tw_1x": init7_0050 * 1e4,
                "tw_2x": init7_00685L * 1e4,
                "tw_tech": init7_00935 * 1e4,
                "us_1x": init7_00662 * 1e4,
                "us_2x": init7_00670L * 1e4,
                "us_semi": init7_00830 * 1e4,
                "bond": init7_00865B * 1e4,
            }
            base_alloc_for_bench = custom_init_alloc if use_5etf_mode else {
                "tw_1x": (init7_0050 + init7_00935) * 1e4,
                "tw_2x": init7_00685L * 1e4,
                "us_1x": (init7_00662 + init7_00830) * 1e4,
                "us_2x": init7_00670L * 1e4,
                "bond": init7_00865B * 1e4,
            }
            custom_dca_tw, custom_dca_us = perf_dca_tw_wan * 1e4, perf_dca_us_wan * 1e4

            sub_data = data.loc[sel_start.strftime("%Y-%m-%d"):sel_end.strftime("%Y-%m-%d")]
            if len(sub_data) < 2:
                st.warning("所選區間資料筆數不足，請拉長日期範圍。")
                st.stop()

            sub_data_custom, custom_sym_disp, custom_buf_notice, custom_buf_err = prepare_custom_buffer_column(
                sub_data, custom_buf_input, sel_start.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")
            )
            if custom_buf_err:
                st.warning(f"⚠️ 自訂緩衝標的讀取失敗：{custom_buf_err}（暫時以 00865B 代替）")
            elif custom_buf_notice:
                st.info(f"ℹ️ {custom_buf_notice}")

            p_res_1x,         p_tc_1x         = run_backtest(sub_data, "baseline_1x", init_alloc=base_alloc_for_bench, dca_tw=custom_dca_tw, dca_us=custom_dca_us)
            p_res_2x,         p_tc_2x         = run_backtest(sub_data, "baseline_2x", init_alloc=base_alloc_for_bench, dca_tw=custom_dca_tw, dca_us=custom_dca_us)
            if is_mobile:
                use_ll_bt_overlay = st.checkbox(
                    f"🛡️ 套用《槓桿人生》風控分流（真實槓桿≥{stage_lev_cap:.1f}x 鎖正二 ＋ 維持率≤350% 低檔改買 1x 原型補擔保品）",
                    value=False,
                    key="perf_use_ll_overlay",
                )
                bt_wd_pct = st.slider("💰 牛市超額收割提領比例 (%｜短債滿20%後啟動)", 0, 100, int(cfg.get("harvest_withdraw_ratio", 50)) if cfg.get("enable_bull_harvest_withdraw", True) else 0, 5, key="perf_bt_wd_pct")
            else:
                ov_c1, ov_c2 = st.columns([1.45, 1.0])
                with ov_c1:
                    use_ll_bt_overlay = st.checkbox(
                        f"🛡️ 套用《槓桿人生》風控分流（真實槓桿≥{stage_lev_cap:.1f}x 鎖正二 ＋ 維持率≤350% 低檔改買 1x 原型補擔保品）",
                        value=False,
                        key="perf_use_ll_overlay",
                        help="開啟後，回測引擎在總槓桿超標或維持率偏低時，自動將低檔抄底由正二切換為 1x 原型補擔保品。"
                    )
                with ov_c2:
                    bt_wd_pct = st.slider(
                        "💰 牛市超額收割提領比例 (%｜短債滿20%後啟動)",
                        0, 100,
                        int(cfg.get("harvest_withdraw_ratio", 50)) if cfg.get("enable_bull_harvest_withdraw", True) else 0,
                        5,
                        key="perf_bt_wd_pct",
                        help="設為 0% 代表全部留倉複利；設為 50% 代表高檔收割且短債達 20% 上限後，將一半超額獲利轉出為免賣原型底倉的自製股息。"
                    )
            if use_ll_bt_overlay and issues:
                st.warning("持股資料待確認，暫不套用個人風控，請先補齊行情。")
                st.stop()
            bt_risk_ov = (
                {"ext_debt_twd": external_invest_debt_wan * 1e4, "lev_cap": stage_lev_cap, "pledge_twd": cfg["pledge_used"] * 1e4}
                if use_ll_bt_overlay
                else None
            )
            p_res_opt,             p_tc_opt             = run_backtest(sub_data, "optimized", opt_params, init_alloc=custom_init_alloc, dca_tw=custom_dca_tw, dca_us=custom_dca_us, buffer_col="bond", risk_overlay=bt_risk_ov, harvest_withdraw_ratio=bt_wd_pct / 100.0)
            p_res_opt_custom,      p_tc_opt_custom      = run_backtest(sub_data_custom, "optimized", opt_params, init_alloc=custom_init_alloc, dca_tw=custom_dca_tw, dca_us=custom_dca_us, buffer_col="custom_buf", risk_overlay=bt_risk_ov, harvest_withdraw_ratio=bt_wd_pct / 100.0)
            p_res_opt_7etf,        p_tc_opt_7etf        = run_backtest(sub_data, "optimized_7etf", opt_params, init_alloc=custom_init_alloc_7etf, dca_tw=custom_dca_tw, dca_us=custom_dca_us, buffer_col="bond", risk_overlay=bt_risk_ov, harvest_withdraw_ratio=bt_wd_pct / 100.0)
            p_res_opt_7etf_custom, p_tc_opt_7etf_custom = run_backtest(sub_data_custom, "optimized_7etf", opt_params, init_alloc=custom_init_alloc_7etf, dca_tw=custom_dca_tw, dca_us=custom_dca_us, buffer_col="custom_buf", risk_overlay=bt_risk_ov, harvest_withdraw_ratio=bt_wd_pct / 100.0)

            linked_data = sub_data
            linked_res_1x = p_res_1x
            linked_res_2x = p_res_2x
            linked_res_opt = p_res_opt
            linked_res_opt_custom = p_res_opt_custom
            linked_res_opt_7etf = p_res_opt_7etf
            linked_res_opt_7etf_custom = p_res_opt_7etf_custom
            linked_custom_sym = custom_sym_disp
            linked_strat_mode = strat_mode_choice
            linked_range_str = f"{sel_start.strftime('%Y-%m-%d')} ~ {sel_end.strftime('%Y-%m-%d')}（共 {len(p_res_opt)} 週）"

            # 建立供後續分頁（0050訊號圖、QQQ訊號圖、實際金額與質押）連動的策略版本清單
            linked_active_versions = []
            if use_7etf_mode:
                if custom_sym_disp != "00865B":
                    linked_active_versions.append((f"七檔優化 ({custom_sym_disp}版)", p_res_opt_7etf_custom, custom_sym_disp, True, "#38bdf8"))
                linked_active_versions.append(("七檔優化 (00865B)", p_res_opt_7etf, "00865B", True, "#0ea5e9"))
            if use_5etf_mode:
                if custom_sym_disp != "00865B":
                    linked_active_versions.append((f"五檔優化 ({custom_sym_disp}版)", p_res_opt_custom, custom_sym_disp, False, "#ec4899"))
                linked_active_versions.append(("五檔優化 (00865B)", p_res_opt, "00865B", False, "#10b981"))

            if not selected_strats:
                st.warning("請至少選擇一個投資組合以顯示績效總表與趨勢圖。")
            else:
                strat_map = {
                    "0050+00662":       (p_res_1x,              p_tc_1x,              "#94a3b8", "dash",  "0050+00662"),
                    "00685L + 00670L":  (p_res_2x,              p_tc_2x,              "#f59e0b", "solid", "00685L + 00670L"),
                    FIVE_BASE_KEY:      (p_res_opt,             p_tc_opt,             "#10b981", "solid", FIVE_BASE_KEY),
                    FIVE_CUST_KEY:      (p_res_opt_custom,      p_tc_opt_custom,      "#ec4899", "solid", FIVE_CUST_KEY),
                    SEVEN_BASE_KEY:     (p_res_opt_7etf,        p_tc_opt_7etf,        "#0ea5e9", "solid", SEVEN_BASE_KEY),
                    SEVEN_CUST_KEY:     (p_res_opt_7etf_custom, p_tc_opt_7etf_custom, "#38bdf8", "dash",  SEVEN_CUST_KEY),
                }

                st.caption(f"🔎 顯示區間：{linked_range_str} ｜ 策略架構：**{strat_mode_choice}**")
                st.dataframe(pd.DataFrame([calc_metrics(strat_map[nm][0], strat_map[nm][1], strat_map[nm][4]) for nm in selected_strats if nm in strat_map]), **STRETCH, hide_index=True)

                opt_selected_list = [nm for nm in selected_strats if nm in (FIVE_BASE_KEY, FIVE_CUST_KEY, SEVEN_BASE_KEY, SEVEN_CUST_KEY)]
                show_alloc = len(opt_selected_list) > 0

                if len(opt_selected_list) > 1:
                    alloc_choice = st.radio("動態配置佔比圖顯示：", opt_selected_list, horizontal=True, key="perf_alloc_choice")
                elif len(opt_selected_list) == 1:
                    alloc_choice = opt_selected_list[0]
                else:
                    alloc_choice = SEVEN_BASE_KEY if use_7etf_mode else FIVE_BASE_KEY

                if alloc_choice == SEVEN_CUST_KEY:
                    alloc_df, alloc_buf_lbl, alloc_buf_col, alloc_is_7 = p_res_opt_7etf_custom, custom_sym_disp, "#f472b6", True
                elif alloc_choice == SEVEN_BASE_KEY:
                    alloc_df, alloc_buf_lbl, alloc_buf_col, alloc_is_7 = p_res_opt_7etf, "00865B", "#34d399", True
                elif alloc_choice == FIVE_CUST_KEY:
                    alloc_df, alloc_buf_lbl, alloc_buf_col, alloc_is_7 = p_res_opt_custom, custom_sym_disp, "#f472b6", False
                else:
                    alloc_df, alloc_buf_lbl, alloc_buf_col, alloc_is_7 = p_res_opt, "00865B", "#34d399", False
                alloc_title = f"{alloc_choice} 動態配置佔比 (%)"

                if show_alloc:
                    fig_comb = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.46, 0.22, 0.32], subplot_titles=("總資產淨值曲線 (萬元 TWD)", "歷史回撤幅度 MDD (%)", alloc_title))
                else:
                    fig_comb = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08, row_heights=[0.65, 0.35], subplot_titles=("總資產淨值曲線 (萬元 TWD)", "歷史回撤幅度 MDD (%)"))

                for nm in selected_strats:
                    if nm not in strat_map:
                        continue
                    rdf, _, col_hex, dash_t, disp_lbl = strat_map[nm]
                    is_opt_m = nm in (FIVE_BASE_KEY, FIVE_CUST_KEY, SEVEN_BASE_KEY, SEVEN_CUST_KEY)
                    w_line = 2.4 if is_opt_m else 1.6
                    fig_comb.add_trace(go.Scatter(x=rdf.index, y=rdf["Equity"] / 1e4, name=disp_lbl, legendgroup="p", line=dict(color=col_hex, dash=dash_t, width=w_line)), row=1, col=1)
                    if bt_wd_pct > 0 and is_opt_m and "Withdrawn" in rdf.columns and float(rdf["Withdrawn"].iloc[-1]) > 0:
                        fig_comb.add_trace(
                            go.Scatter(
                                x=rdf.index, y=rdf["Withdrawn"] / 1e4,
                                name=f"{disp_lbl} 累計已提領現金", legendgroup="p",
                                line=dict(color="#facc15", dash="dot", width=1.8),
                            ),
                            row=1, col=1,
                        )
                    fig_comb.add_trace(go.Scatter(x=rdf.index, y=rdf["Drawdown"] * 100, name=f"{disp_lbl} MDD", legendgroup="p", showlegend=False, line=dict(color=col_hex, dash=dash_t, width=w_line if is_opt_m else 1.5)), row=2, col=1)

                if show_alloc:
                    alloc_layers = [
                        ("w_tw_1x", "0050", "#38bdf8"),
                        ("w_tw_2x", "00685L", "#0284c7"),
                    ]
                    if alloc_is_7 and "w_tw_tech" in alloc_df.columns:
                        alloc_layers.append(("w_tw_tech", "00935", "#2dd4bf"))
                    alloc_layers.extend([
                        ("w_us_1x", "00662", "#a78bfa"),
                        ("w_us_2x", "00670L", "#7c3aed"),
                    ])
                    if alloc_is_7 and "w_us_semi" in alloc_df.columns:
                        alloc_layers.append(("w_us_semi", "00830", "#f59e0b"))
                    alloc_layers.append(("w_bond", alloc_buf_lbl, alloc_buf_col))
                    for col, label, color in alloc_layers:
                        fig_comb.add_trace(go.Scatter(x=alloc_df.index, y=alloc_df[col] * 100, name=label, legendgroup="a", stackgroup="one", mode="none", fillcolor=color), row=3, col=1)

                fig_comb.update_layout(height=820 if show_alloc else 580, hovermode="x unified", template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#111827", margin=dict(l=55, r=25, t=45, b=35))
                fig_comb.update_yaxes(title_text="萬元", row=1, col=1)
                fig_comb.update_yaxes(title_text="MDD (%)", row=2, col=1)
                if show_alloc:
                    fig_comb.update_yaxes(title_text="佔比 (%)", range=[0, 100], row=3, col=1)
                show_chart(fig_comb, mobile_height=640 if show_alloc else 460)

                st.divider()
                render_return_trend_charts(strat_map, selected_strats, p_res_opt.index[0], freq_key="perf_roi_freq")

    def _build_sim_bars_df(res_bt_df, pool_key: str, buf_lbl: str, view_mode_str: str, bar_scope_str: str) -> pd.DataFrame:
        raw_trades = res_bt_df.attrs.get("sim_trades", []) if res_bt_df is not None else []
        if not raw_trades:
            return pd.DataFrame()
        tdf = pd.DataFrame(raw_trades)
        sym_map = {"tw_1x": "0050", "tw_2x": "00685L", "tw_tech": "00935", "us_1x": "00662", "us_2x": "00670L", "us_semi": "00830", "bond": buf_lbl}
        tdf["股票代號"] = tdf["資產鍵"].map(lambda k: sym_map.get(k, k))
        tdf = tdf[tdf["所屬池"] == pool_key].copy()
        if bar_scope_str == "連動上方模式":
            want_cat = "週轉換" if view_mode_str == "周_ETF轉換策略" else "月存股"
            tdf = tdf[tdf["操作類型"] == want_cat].copy()
        return tdf

    if not linked_active_versions:
        linked_active_versions = [("五檔優化 (00865B)", linked_res_opt, "00865B", False, "#10b981")]
    ver_lookup = {v[0]: v for v in linked_active_versions}
    ver_labels = [v[0] for v in linked_active_versions]

    with t_tw:
        st.caption(f"🔎 已連動 Step 1~5：{linked_range_str} ｜ 策略架構：**{linked_strat_mode}** ｜ 底部柱狀圖預設以 **佔總資產 %** 繪製")
        if is_mobile:
            tw_view = st.radio("顯示模式：", ["周_ETF轉換策略", "月_存股策略"], horizontal=True, key="tw_v")
            tw_strat_ver = st.selectbox("檢視策略與緩衝池版本：", ver_labels, index=0, key="tw_strat_ver")
            tw_bar_scope = st.radio("模擬柱狀顯示：", ["連動上方模式", "全部模擬操作(轉換+存股)"], horizontal=True, key="tw_bar_scope")
            tw_bar_unit = st.radio("柱狀單位：", ["佔總資產 (%)", "金額 (萬)"], index=0, horizontal=True, key="tw_bar_unit")
        else:
            tw_r1c1, tw_r1c2 = st.columns([1.05, 1.35])
            with tw_r1c1:
                tw_view = st.radio("顯示模式：", ["周_ETF轉換策略", "月_存股策略"], horizontal=True, key="tw_v")
            with tw_r1c2:
                tw_strat_ver = st.radio("檢視策略與緩衝池版本：", ver_labels, horizontal=True, key="tw_strat_ver")
            tw_r2c1, tw_r2c2 = st.columns([1.2, 1.2])
            with tw_r2c1:
                tw_bar_scope = st.radio("模擬柱狀顯示：", ["連動上方模式", "全部模擬操作(轉換+存股)"], horizontal=True, key="tw_bar_scope")
            with tw_r2c2:
                tw_bar_unit = st.radio("柱狀 Y 軸單位：", ["佔總資產 (%)", "金額 (萬)"], index=0, horizontal=True, key="tw_bar_unit")

        _, tw_ev_df, tw_buf_lbl, tw_is_7, _ = ver_lookup[tw_strat_ver]
        tw_dca_disp = st.session_state.get("perf_dca_tw_wan", 2.0)
        tw_bars_in = _build_sim_bars_df(tw_ev_df, "tw", tw_buf_lbl, tw_view, tw_bar_scope)
        tw_scope_lbl = tw_view if tw_bar_scope == "連動上方模式" else "週轉換＋月存股"
        tw_unit_mode = "pct" if tw_bar_unit == "佔總資產 (%)" else "wan"
        tw_unit_lbl = "佔總資產 %" if tw_unit_mode == "pct" else "金額 (萬)"
        tw_syms_desc = f"0050／00685L／00935／{tw_buf_lbl}" if tw_is_7 else f"0050／00685L／{tw_buf_lbl}"
        tw_bar_title = f"台股池模擬買賣柱狀圖（{tw_syms_desc}｜{tw_scope_lbl}｜{tw_unit_lbl}｜色階＝報酬率 %）"
        tw_pool_series = [
            ("純 0050 (1x)", linked_res_1x, "#94a3b8", "dash", False),
            ("純 00685L (2x)", linked_res_2x, "#f59e0b", "solid", False),
        ]
        for v_lbl, v_df, _, _, v_col in linked_active_versions:
            tw_pool_series.append((f"台股池｜{v_lbl}", v_df, v_col, "solid", v_lbl == tw_strat_ver))

        show_chart(
            plot_signal_chart(
                linked_data, tw_ev_df, "tw", "0050.TW", "tw_1x", "Price (TWD)", opt_params,
                view_mode=tw_view, dca_wan=tw_dca_disp, buffer_label=tw_buf_lbl,
                journal_bars_df=tw_bars_in, journal_bar_title=tw_bar_title,
                bar_unit_mode=tw_unit_mode, pool_return_series=tw_pool_series
            ),
            mobile_height=920
        )

    with t_us:
        st.caption(f"🔎 已連動 Step 1~5：{linked_range_str} ｜ 策略架構：**{linked_strat_mode}** ｜ 底部柱狀圖預設以 **佔總資產 %** 繪製")
        if is_mobile:
            us_view = st.radio("顯示模式：", ["周_ETF轉換策略", "月_存股策略"], horizontal=True, key="us_v")
            us_strat_ver = st.selectbox("檢視策略與緩衝池版本：", ver_labels, index=0, key="us_strat_ver")
            us_bar_scope = st.radio("模擬柱狀顯示：", ["連動上方模式", "全部模擬操作(轉換+存股)"], horizontal=True, key="us_bar_scope")
            us_bar_unit = st.radio("柱狀單位：", ["佔總資產 (%)", "金額 (萬)"], index=0, horizontal=True, key="us_bar_unit")
        else:
            us_r1c1, us_r1c2 = st.columns([1.05, 1.35])
            with us_r1c1:
                us_view = st.radio("顯示模式：", ["周_ETF轉換策略", "月_存股策略"], horizontal=True, key="us_v")
            with us_r1c2:
                us_strat_ver = st.radio("檢視策略與緩衝池版本：", ver_labels, horizontal=True, key="us_strat_ver")
            us_r2c1, us_r2c2 = st.columns([1.2, 1.2])
            with us_r2c1:
                us_bar_scope = st.radio("模擬柱狀顯示：", ["連動上方模式", "全部模擬操作(轉換+存股)"], horizontal=True, key="us_bar_scope")
            with us_r2c2:
                us_bar_unit = st.radio("柱狀 Y 軸單位：", ["佔總資產 (%)", "金額 (萬)"], index=0, horizontal=True, key="us_bar_unit")

        _, us_ev_df, us_buf_lbl, us_is_7, _ = ver_lookup[us_strat_ver]
        us_dca_disp = st.session_state.get("perf_dca_us_wan", 2.0)
        us_bars_in = _build_sim_bars_df(us_ev_df, "us", us_buf_lbl, us_view, us_bar_scope)
        us_scope_lbl = us_view if us_bar_scope == "連動上方模式" else "週轉換＋月存股"
        us_unit_mode = "pct" if us_bar_unit == "佔總資產 (%)" else "wan"
        us_unit_lbl = "佔總資產 %" if us_unit_mode == "pct" else "金額 (萬)"
        us_syms_desc = f"00662／00670L／00830／{us_buf_lbl}" if us_is_7 else f"00662／00670L／{us_buf_lbl}"
        us_bar_title = f"美股池模擬買賣柱狀圖（{us_syms_desc}｜{us_scope_lbl}｜{us_unit_lbl}｜色階＝報酬率 %）"
        us_pool_series = [
            ("純 00662 (1x)", linked_res_1x, "#94a3b8", "dash", False),
            ("純 00670L (2x)", linked_res_2x, "#f59e0b", "solid", False),
        ]
        for v_lbl, v_df, _, _, v_col in linked_active_versions:
            us_pool_series.append((f"美股池｜{v_lbl}", v_df, v_col, "solid", v_lbl == us_strat_ver))

        show_chart(
            plot_signal_chart(
                linked_data, us_ev_df, "us", "QQQ", "qqq", "Price (USD)", opt_params,
                view_mode=us_view, dca_wan=us_dca_disp, buffer_label=us_buf_lbl,
                journal_bars_df=us_bars_in, journal_bar_title=us_bar_title,
                bar_unit_mode=us_unit_mode, pool_return_series=us_pool_series
            ),
            mobile_height=920
        )

    with t_val:
        st.caption(f"🔎 已連動 Step 1~5：{linked_range_str} ｜ 策略架構：**{linked_strat_mode}** ｜ 實務建議：開立「質押不動倉帳戶（只進不出）」與「動態輪動帳戶」，避免換倉誤賣已質押庫存。")
        if is_mobile:
            val_strat_ver = st.selectbox("檢視策略與緩衝池版本：", ver_labels, index=0, key="val_strat_ver")
            mc_v1, mc_v2 = st.columns([1.15, 1.05])
            with mc_v1:
                bar_freq = st.radio("柱狀圖週期：", ["月底", "季底", "每週"], horizontal=True, key="val_bar_freq")
            with mc_v2:
                val_mr_input = st.number_input("目標維持率（%）", min_value=167, max_value=600, value=int(round(target_mr_pct)), step=10, key="val_target_mr_input")
        else:
            vc1, vc2, vc3 = st.columns([1.35, 0.95, 0.95])
            with vc1:
                val_strat_ver = st.radio("檢視策略與緩衝池版本：", ver_labels, horizontal=True, key="val_strat_ver")
            with vc2:
                bar_freq = st.radio("柱狀圖週期：", ["月底", "季底", "每週"], horizontal=True, key="val_bar_freq")
            with vc3:
                val_mr_input = st.number_input(
                    "目標維持率（%）",
                    min_value=167, max_value=600,
                    value=int(round(target_mr_pct)), step=10,
                    key="val_target_mr_input",
                    help="修改後會同步更新個人財務設定，請按實際需求填寫。"
                )

        if int(val_mr_input) != int(round(target_mr_pct)):
            new_mr_v = int(val_mr_input)
            st.session_state["cfg"]["target_mr_pct"] = new_mr_v
            st.session_state["cfg"]["safe_ltv"] = int(round(10000.0 / new_mr_v))
            st.session_state["swap_target_mr_input"] = new_mr_v
            save_finance_config(st.session_state["cfg"])
            st.rerun()

        _, val_ev_df, val_buf_lbl, val_is_7, _ = ver_lookup[val_strat_ver]
        val_buf_color = "#f472b6" if val_buf_lbl != "00865B" else "#34d399"

        df_bar = resample_by_freq(val_ev_df, bar_freq)
        if df_bar.empty:
            df_bar = val_ev_df.copy()

        base_1x_cap = 0.075 if val_is_7 else 0.10
        df_bar["base_tw_1x"]   = np.minimum(df_bar["v_tw_1x"], df_bar["Equity"] * base_1x_cap)
        df_bar["base_us_1x"]   = np.minimum(df_bar["v_us_1x"], df_bar["Equity"] * base_1x_cap)
        df_bar["base_tw_tech"] = np.minimum(df_bar["v_tw_tech"], df_bar["Equity"] * base_1x_cap) if (val_is_7 and "v_tw_tech" in df_bar.columns) else 0.0
        df_bar["base_us_semi"] = np.minimum(df_bar["v_us_semi"], df_bar["Equity"] * base_1x_cap) if (val_is_7 and "v_us_semi" in df_bar.columns) else 0.0
        df_bar["base_bond"]    = np.minimum(df_bar["v_bond"],  df_bar["Equity"] * 0.05)
        df_bar["base_tw_2x"]   = np.minimum(df_bar["v_tw_2x"], df_bar["Equity"] * (0.05 if val_is_7 else 0.10))
        df_bar["base_us_2x"]   = np.minimum(df_bar["v_us_2x"], df_bar["Equity"] * (0.05 if val_is_7 else 0.10))
        df_bar["pledge_base_total"] = (
            df_bar["base_tw_1x"] + df_bar["base_us_1x"] + df_bar["base_tw_tech"] + df_bar["base_us_semi"] + df_bar["base_bond"]
            + (df_bar["base_tw_2x"] + df_bar["base_us_2x"] if include_2x_base else 0.0)
        )
        val_target_mr = float(val_mr_input)
        val_implied_ltv = (100.0 / val_target_mr) * 100.0
        df_bar["max_loan_60"] = df_bar["pledge_base_total"] * 0.60
        df_bar["safe_loan"] = df_bar["pledge_base_total"] / (val_target_mr / 100.0)
        last_bar = df_bar.iloc[-1]

        render_metrics([
            ("最新總資產淨值", f"{last_bar['Equity']/1e4:,.1f} 萬"),
            ("不動底倉市值", f"{last_bar['pledge_base_total']/1e4:,.1f} 萬"),
            ("六成借款試算", f"{last_bar['max_loan_60']/1e4:,.1f} 萬", "模型維持率約 167%", "off"),
            (f"目標 {val_target_mr:g}% 反推可借上限", f"{last_bar['safe_loan']/1e4:,.1f} 萬", f"等效 {val_implied_ltv:.1f}% 成數"),
        ])

        fig_val_pair = make_subplots(
            rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.10,
            row_heights=[0.50, 0.50],
            subplot_titles=(
                f"各標的實際金額配置柱狀圖（萬元 TWD｜{val_strat_ver}｜{bar_freq}）",
                f"不動底倉資金狀況與 {val_target_mr:g}% 維持率反推可借上限趨勢（{val_strat_ver}）",
            )
        )
        vb_bars = [("v_tw_1x", "0050", "#38bdf8"), ("v_tw_2x", "00685L", "#0284c7")]
        if val_is_7 and "v_tw_tech" in df_bar.columns:
            vb_bars.append(("v_tw_tech", "00935", "#2dd4bf"))
        vb_bars.extend([("v_us_1x", "00662", "#a78bfa"), ("v_us_2x", "00670L", "#7c3aed")])
        if val_is_7 and "v_us_semi" in df_bar.columns:
            vb_bars.append(("v_us_semi", "00830", "#f59e0b"))
        vb_bars.append(("v_bond", val_buf_lbl, val_buf_color))
        for col, label, color in vb_bars:
            fig_val_pair.add_trace(go.Bar(x=df_bar.index, y=df_bar[col]/1e4, name=label, legendgroup="vb", marker_color=color), row=1, col=1)
        fig_val_pair.add_trace(go.Scatter(x=df_bar.index, y=df_bar["Equity"]/1e4, name="總資產線", legendgroup="vb", line=dict(color="#f8fafc", width=2)), row=1, col=1)

        b_items = [("base_tw_1x", "0050 底倉", "#38bdf8")]
        if val_is_7:
            b_items.append(("base_tw_tech", "00935 底倉", "#2dd4bf"))
        b_items.append(("base_us_1x", "00662 底倉", "#a78bfa"))
        if val_is_7:
            b_items.append(("base_us_semi", "00830 底倉", "#f59e0b"))
        b_items.append(("base_bond", f"{val_buf_lbl} 底倉", val_buf_color))
        if include_2x_base:
            b_items.extend([("base_tw_2x", "00685L 底倉", "#0284c7"), ("base_us_2x", "00670L 底倉", "#7c3aed")])
        for col, label, color in b_items:
            fig_val_pair.add_trace(go.Bar(x=df_bar.index, y=df_bar[col]/1e4, name=label, legendgroup="pl", marker_color=color, opacity=0.85), row=2, col=1)
        fig_val_pair.add_trace(go.Scatter(x=df_bar.index, y=df_bar["safe_loan"]/1e4, name=f"自訂 {val_target_mr:g}% 維持率可借上限 ({val_implied_ltv:.1f}%成)", legendgroup="pl", line=dict(color="#f43f5e", width=2.5)), row=2, col=1)
        fig_val_pair.add_trace(go.Scatter(x=df_bar.index, y=df_bar["max_loan_60"]/1e4, name="券商法定上限對照 (固定60%成 / 167%維持率)", legendgroup="pl", line=dict(color="#facc15", width=1.8, dash="dash")), row=2, col=1)

        fig_val_pair.update_layout(
            barmode="stack",
            height=780,
            hovermode="x unified",
            template="plotly_dark",
            paper_bgcolor="#0f172a",
            plot_bgcolor="#111827",
            legend=dict(orientation="h", yanchor="bottom", y=1.03, xanchor="center", x=0.5, font=dict(size=10.5)),
            margin=dict(l=50, r=25, t=75, b=35),
        )
        fig_val_pair.update_yaxes(title_text="萬元 TWD", gridcolor="rgba(148, 163, 184, 0.12)", row=1, col=1)
        fig_val_pair.update_yaxes(title_text="萬元 TWD", gridcolor="rgba(148, 163, 184, 0.12)", row=2, col=1)
        show_chart(fig_val_pair, mobile_height=620)

        is_bond_buf = val_buf_lbl.endswith("B") or val_buf_lbl in ("TLT", "IEF", "SHY", "SGOV", "BND", "AGG", "VGSH", "BIL")
        stress_title = (
            f"🛡️ 展開：借滿「目標 {val_target_mr:g}% 維持率上限 ({last_bar['safe_loan']/1e4:,.1f}萬)」之股災維持率壓力測試（{val_strat_ver}｜含美元匯損）"
            if is_bond_buf
            else f"🛡️ 展開：借滿「目標 {val_target_mr:g}% 維持率上限 ({last_bar['safe_loan']/1e4:,.1f}萬)」之股災維持率壓力測試（{val_strat_ver}｜緩衝池隨股市同步回檔）"
        )
        with st.expander(stress_title, expanded=not is_mobile):
            st.caption(f"📌 **連動說明**：「自訂{val_target_mr:g}%（借滿{val_implied_ltv:.1f}%成）維持率」與「補繳缺口」會隨上方目標維持率即時連動；最右側「券商法定60%滿額維持率」為固定法定天花板對照值。")
            scenarios = [("目前 (0%)", 0.00, 0.00), ("中度修正 (-20%)", 0.20, fx_drop_pct / 200.0), ("熊市大跌 (-30%)", 0.30, fx_drop_pct / 100.0), ("極端股災 (-40%)", 0.40, fx_drop_pct / 100.0), ("金融海嘯 (-50%)", 0.50, fx_drop_pct / 100.0)]
            l_safe, l_max = last_bar["safe_loan"], last_bar["max_loan_60"]
            def badge(r):
                return "🔴 追繳 (<130%)" if r < 130 else ("🟡 警戒 (130%~160%)" if r < 160 else "🟢 安全 (≥160%)")
            s_rows = []
            buf_col_header = f"{val_buf_lbl}匯損" if is_bond_buf else f"{val_buf_lbl}股市回檔"
            for lbl, drp, fxd in scenarios:
                buf_haircut = fxd if is_bond_buf else drp
                col_v = (
                    (last_bar["base_tw_1x"] + last_bar["base_us_1x"] + last_bar["base_tw_tech"] + last_bar["base_us_semi"]) * (1 - drp)
                    + last_bar["base_bond"] * (1 - buf_haircut)
                    + ((last_bar["base_tw_2x"] + last_bar["base_us_2x"]) * max(0.0, 1 - 2 * drp) if include_2x_base else 0.0)
                )
                mrs, mrm = (col_v / l_safe * 100) if l_safe > 0 else 0, (col_v / l_max * 100) if l_max > 0 else 0
                s_rows.append({
                    "壓力情境": lbl,
                    buf_col_header: f"-{buf_haircut*100:.1f}%",
                    "剩餘擔保品(萬)": round(col_v/1e4, 1),
                    f"自訂{val_target_mr:g}%(借滿{val_implied_ltv:.1f}%成)維持率": round(mrs, 1),
                    "安全狀態": badge(mrs),
                    "補繳缺口(萬)": round(max(0.0, l_safe * 1.30 - col_v)/1e4, 1),
                    "券商法定60%滿額維持率(對照)": round(mrm, 1),
                })
            st.dataframe(pd.DataFrame(s_rows), **STRETCH, hide_index=True)
