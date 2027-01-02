"""Separate Streamlit entry: streamlit run wealth_os_v2.py.
Pilot only: fictional data. Optional isolated Supabase test storage.
"""
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from copy import deepcopy
import json
import csv
import io
import html
import time
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from wealth_os.ledger import (base_model,demo_model,replay,commit,add_account,add_event,upsert,
    remove_event,export_model,import_model,migrate_model,budget_summary,digest,uid,num,symbol,EMOTIONS)
from wealth_os.ocr import SCHEMAS, request_draft, apply_draft, parse_draft
from wealth_os.legacy import preview_legacy,migration_checklist
from wealth_os.household import (ASSET_KINDS,CASH_KINDS,household_summary,cash_balances,
    save_asset,remove_asset,add_cash_adjustment,actual_summary)
from wealth_os.cloud_store import CloudStore,StoreError,SessionExpired
from wealth_os.family_cloud import FamilyStore,config_mode
from wealth_os.family_cloud_ui import render as family_cloud_page
from wealth_os.secure_backup import available,encrypt_backup,decrypt_backup
from wealth_os import navigation as nav, navigation_ui as navui
from wealth_os.decision import (planner,decision_snapshot,save_policy,save_goal,remove_goal,mark_review,mark_handover,
    sample_goals,spend_scenario,committee_snapshot,GOAL_TYPES,GOAL_STATUS)
from wealth_os.insurance import snapshot as insurance_snapshot, committee_facts as insurance_facts
from wealth_os.insurance_ui import insurance_page
from wealth_os.checkup_ui import checkup_page
from wealth_os.risk_ui import risk_page
from wealth_os.cashflow_ui import cashflow_page
from wealth_os.property_ui import property_page
from wealth_os.tax_ui import tax_page
from wealth_os.retirement_ui import retirement_page
from wealth_os.dwz_ui import dwz_page
from wealth_os.backtest_ui import backtest_page
from wealth_os.committee_ui import committee_page
from wealth_os.line_ui import page as line_page
from wealth_os.governance_ui import page as governance_page
from wealth_os.property import facts as property_facts
from wealth_os.cashflow import decision_facts as cashflow_facts
from wealth_os.risk import facts as risk_facts
from wealth_os.journal import (DEMO_CSV,STRATEGIES,FUNDING,image_mime,parse_trade_csv,
    request_trade_draft,stage_rows,preview_batch,apply_batch,journal_summary)

st.set_page_config(page_title="AI 家庭財富管理中樞 V2",page_icon="◆",layout="wide")
TODAY=datetime.now(timezone(timedelta(hours=8))).date()
st.markdown("""
<style>
.stApp{background:#101923;color:#e7eef6;font-variant-numeric:tabular-nums}
[data-testid="stSidebar"]{background:#182431;border-right:1px solid #314250}
[data-testid="stSidebar"] *{color:#d8e3ef}
.stApp .block-container{max-width:1450px;padding:2.6rem 2.4rem 4rem}
.stApp h1,.stApp h2,.stApp h3,.stApp h4{color:#eef4fa;letter-spacing:-.025em}
.stApp h1{font-size:2.05rem;padding-bottom:.1rem}
[data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] p{color:#a0b3c3!important}
[data-testid="stMetric"]{background:#1b2938;border:1px solid #344557;border-radius:14px;padding:15px 18px;min-height:105px}
[data-testid="stMetricLabel"]{color:#aebdcb}
[data-testid="stMetricValue"]{color:#f1f7fa;font-size:1.8rem}
[data-testid="stVerticalBlockBorderWrapper"],[data-testid="stForm"]{border-color:#344557;background:#182534;border-radius:14px}
.stButton button[kind="primary"],.stFormSubmitButton button[kind="primary"]{background:#26816f;border-color:#26816f;color:white;border-radius:8px}
.stApp [data-testid="stWidgetLabel"] p,.stApp label,.stApp [data-testid="stRadio"] p,.stApp [data-testid="stCheckbox"] p{color:#d8e3ef}
.stApp [data-baseweb="input"],.stApp [data-baseweb="textarea"],.stApp [data-baseweb="select"]>div{background:#233244;border-color:#43556a;color:#e7eef6}
.stApp input,.stApp textarea{color:#eef4fa!important;background:#233244!important}
.stApp [data-baseweb="tab"]{color:#c9d9e8}
.stTabs [data-baseweb="tab-list"]{gap:12px}.stTabs [aria-selected="true"]{color:#80dfc5}
[data-testid="stMarkdownContainer"] a{color:#80dfc5}
.wo-brand{font-size:1.1rem;font-weight:800;color:#f0f6fb;line-height:1.45}
.wo-brand small{font-size:.68rem;color:#8ca2b7;letter-spacing:.12em}
.wo-status{border-left:3px solid #52b69a;background:#1b302f;padding:9px 13px;color:#a9e8d5;font-size:.85rem;border-radius:0 8px 8px 0}
.stApp [data-testid="stMarkdownContainer"] p,.stApp [data-testid="stMarkdownContainer"] li{color:#dbe6ef}
.stApp button:not([kind="primary"]){color:#dceaf4;background:#243447;border-color:#456073}
.stApp button:not([kind="primary"]):hover{color:#fff;border-color:#72cdbb;background:#30465b}
.stApp button:disabled{opacity:.55}
.stApp [data-testid="stNumberInput"] button{color:#e6f2fa;background:#233244}
.stApp [role="tab"] p{color:#dceaf4}
.wo-kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:12px;margin:.5rem 0 1rem}
.wo-kpi{min-width:0;background:#1b2938;border:1px solid #344557;border-radius:12px;padding:15px 18px}
.wo-kpi-label{color:#b9c9d9;font-size:.84rem;font-weight:600}
.wo-kpi-value{color:#f4f8fc;font-size:clamp(1.1rem,2vw,1.65rem);font-weight:700;line-height:1.3;margin-top:7px;overflow-wrap:anywhere}
@media(max-width:700px){.wo-kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.wo-kpi{padding:12px}.wo-kpi-value{font-size:1.15rem}}
[data-testid="stSidebar"] [data-testid="stButton"] button{justify-content:flex-start;text-align:left;width:100%;min-height:2.5rem}
[data-testid="stSidebar"] [data-testid="stButton"] button p{text-align:left;width:100%;white-space:normal}
[data-testid="stSidebar"] details summary{font-weight:650}
.stApp button:focus-visible{outline:2px solid #80dfc5;outline-offset:2px}
@media(max-width:700px){.stApp .block-container{padding:2rem 1rem 3rem}.stApp h1{font-size:1.65rem}.wo-kpi-grid{grid-template-columns:minmax(0,1fr)}}
</style>""",unsafe_allow_html=True)
# Phase 9B: separate authenticated pilot entry. No legacy pages or demo ledger reachable
# when enabled; no anonymous fallback on configuration, Auth or database errors.
try:
    family_cfg=st.secrets.get("wealth_os_family_cloud",{})
    old_cfg=st.secrets.get("wealth_os_cloud",{})
except (FileNotFoundError,KeyError):
    family_cfg={};old_cfg={}
try:
    workspace_mode=config_mode(family_cfg,old_cfg)
except (StoreError,TypeError,ValueError):
    st.session_state.clear()
    st.error("雲端封測設定有誤，已暫停。請管理員核對 Secrets。")
    st.stop()
if workspace_mode=="family":
    family_cloud_page(st,FamilyStore(family_cfg["url"],family_cfg["publishable_key"]),TODAY)
    st.stop()
if any(k.startswith("wo9b_") for k in st.session_state):
    st.session_state.clear()
# Unique namespace independent from legacy app.py. Never read/write local finance_config.json.
# Cloud mode is enabled only by operator-configured secrets; public demo defaults to memory.
cloud=None
try:
    cfg=st.secrets.get("wealth_os_cloud",{})
except (FileNotFoundError,KeyError):
    cfg={}
if cfg.get("enabled",False) is True:
    try:
        cloud=CloudStore(cfg.get("url",""),cfg.get("publishable_key",""))
    except (StoreError,TypeError,ValueError):
        st.error("雲端測試設定不完整；已停止進入帳本。請核對 Streamlit Secrets。")
        st.stop()
    st.session_state.pop("wo_public_demo",None)
    login=st.session_state.get("wo_login")
    if login and time.time()>=login.expires_at:
        st.session_state.clear();st.warning("測試登入已逾時，請重新登入。");st.stop()
    if not login:
        # Never carry an anonymous demonstration ledger into authenticated mode.
        st.session_state.pop("wo_model",None)
        st.title("家庭財富中樞｜雲端封測登入")
        st.caption("僅限虛構資料。測試帳號由管理員建立，非公開註冊。")
        with st.form("cloud_login",clear_on_submit=True):
            email=st.text_input("測試帳號 Email")
            pw=st.text_input("測試帳號密碼",type="password")
            submitted=st.form_submit_button("登入測試帳本",type="primary")
        if submitted:
            try:
                signed=cloud.signin(email,pw); result=cloud.load(signed)
                st.session_state.clear()
                st.session_state.wo_login=signed
                st.session_state.wo_model=result[0] if result else demo_model()
                st.session_state.wo_revision=result[1] if result else None
                st.rerun()
            except StoreError as ex: st.error(str(ex))
        st.stop()
else:
    if "wo_login" in st.session_state: st.session_state.clear()
    st.session_state.wo_public_demo=True
if "wo_model" not in st.session_state:
    if cloud:
        st.error("測試帳本狀態缺失，請重新登入。")
        st.session_state.clear();st.stop()
    st.session_state.wo_model=demo_model()
elif st.session_state.wo_model.get("schema_version")==1:
    st.session_state.wo_model=migrate_model(st.session_state.wo_model)
m=st.session_state.wo_model
epoch=str(st.session_state.get("wo_epoch",0))
A={a["id"]:a["name"] for a in m["accounts"]}
def money(v):
    return "—" if v is None else f"NT$ {float(v):,.0f}"
def pct(x):
    return "—" if x is None else f"{float(x)*100:+.2f}%"
def fmt(x):
    if isinstance(x,Decimal): return float(x)
    if isinstance(x,(dict,list)): return json.dumps(x,ensure_ascii=False,default=str)
    return x
def csv_safe(rows):
    # Protect free-form fields when a user opens the CSV in Excel.
    def field(v):
        return "'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
    return frame([{k:field(v) for k,v in r.items()} for r in rows]).to_csv(index=False).encode("utf-8-sig")
def frame(rows):
    return pd.DataFrame([{k:fmt(v) for k,v in r.items()} for r in rows])
def save(n,msg):
    # Validate then persist; errors must not update the displayed ledger.
    export_model(n)
    if cloud is not None:
        try:
            rev=cloud.save(st.session_state.wo_login,n,st.session_state.wo_revision)
        except SessionExpired:
            st.session_state.clear();st.error("登入失效；請重新整理並登入。");st.stop()
        st.session_state.wo_revision=rev
    st.session_state.wo_model=n;st.session_state.wo_flash=msg
    st.session_state.wo_epoch=st.session_state.get("wo_epoch",0)+1
    st.session_state.pop("wo_draft",None);st.session_state.pop("wo_trade_batch",None)
    st.session_state.pop("wo_encrypted",None)
    st.rerun()
def attempt(fn,msg):
    try: save(fn(),msg)
    except (ValueError,TypeError,KeyError,ArithmeticError) as ex: st.error(str(ex))
def account_picker(label,key):
    return st.selectbox(label,list(A),format_func=lambda k:A[k],key=key) if A else None
def title(name,sub):
    st.title(name);st.caption(sub)
def metrics(items):
    cards="".join(f'<div class="wo-kpi"><div class="wo-kpi-label">{html.escape(str(label))}</div><div class="wo-kpi-value">{html.escape(str(value))}</div></div>' for label,value in items)
    st.markdown('<div class="wo-kpi-grid">'+cards+'</div>',unsafe_allow_html=True)
def dstr(d): return d.isoformat()
def number(label,value=0,key=None,step=1000.0):
    return st.number_input(label,min_value=0.0,value=float(value),step=float(step),key=key,format="%.2f")
def data(rows):
    if rows: st.dataframe(frame(rows),hide_index=True,use_container_width=True)
    else: st.caption("目前沒有紀錄。")

with st.sidebar:
    st.markdown('<div class="wo-brand">◆ AI 家庭財富管理中樞<br><small>FAMILY WEALTH OS · V0.31.1</small></div>',unsafe_allow_html=True)
    st.markdown("---")
    page=navui.sidebar(st)
    st.markdown("---")
    st.markdown('<div class="wo-status">◈ 試用環境｜僅使用虛構資料</div>',unsafe_allow_html=True)
    if cloud:
        rev=st.session_state.wo_revision
        st.caption(f"雲端封測｜{'尚未首次儲存' if rev is None else '版本 '+str(rev)}")
        if st.button("重新讀取雲端帳本",use_container_width=True):
            try:
                result=cloud.load(st.session_state.wo_login)
                st.session_state.wo_model=result[0] if result else demo_model()
                st.session_state.wo_revision=result[1] if result else None
                st.session_state.wo_epoch=st.session_state.get("wo_epoch",0)+1
                st.session_state.pop("wo_draft",None);st.session_state.pop("wo_trade_batch",None);st.session_state.pop("wo_encrypted",None)
                st.rerun()
            except SessionExpired:st.session_state.clear();st.rerun()
            except StoreError as ex:st.error(str(ex))
        if st.button("登出測試帳本",use_container_width=True):
            st.session_state.clear();st.rerun()
    else:
        st.caption("工作階段資料暫存；未連接雲端總帳，離開前請下載備份。")
        st.caption("家庭雲端封測：未啟用")
    st.download_button("下載 V2 JSON 備份",export_model(m),file_name="wealth_os_v2_demo.json",mime="application/json",use_container_width=True)
    st.caption("備份未加密，請勿上傳真實資料。")
    with st.expander("重置試用帳本（進階）"):
        if st.checkbox("確認以示範資料取代目前帳本",key="reset_accept_"+epoch):
            if st.button("重新載入示範資料",use_container_width=True):
                attempt(demo_model,"已重新載入虛構示範資料")
if "wo_flash" in st.session_state:st.success(st.session_state.pop("wo_flash"))

def ocr_panel(kind,key):
    with st.expander("✦ AI 截圖智慧填入（選配）"):
        st.caption("只解析已明確顯示的欄位；空白需人工補填。圖片內容不會直接寫入帳本。")
        account=account_picker("確認目標券商帳戶",key+"_account") if kind in ("交易","期初持股") else None
        if kind in ("交易","期初持股") and account is None:
            st.info("請先建立券商帳戶。"); return
        if kind=="期初持股":st.warning(f"僅適用期初日 {m['opening_date']} 的庫存，不可當成今天的成交或直接覆蓋已存在庫存。")
        f=st.file_uploader("上傳虛構／脫敏截圖",type=["png","jpg","jpeg","webp"],key=key+"_file")
        consent=st.checkbox("我確認截圖已脫敏，並同意傳送給 Gemini API 解析",key=key+"_consent")
        # typed key remains session-only; not in JSON or logs
        api_key=st.text_input("Gemini API Key（僅專用測試金鑰，本次工作階段）",type="password",key=key+"_api")
        if st.button("開始辨識",key=key+"_run",disabled=not(f and consent and api_key)):
            raw=f.getvalue();sha=digest(raw)
            if any(d["sha256"]==sha for d in m["documents"]):st.warning("相同截圖已確認入帳。")
            else:
                try:
                    with st.spinner("辨識文件…"):
                        rows=request_draft(raw,f.type,kind,api_key)
                    st.session_state.wo_draft={"kind":kind,"sha":sha,"rows":rows,"account":account}
                    st.session_state.pop(key+"_draft_text",None);st.session_state.pop(key+"_confirm",None)
                    st.session_state.wo_draft["editor_id"]=uid()
                except Exception as ex:
                    st.error("辨識失敗，請檢查 API 設定、圖片格式及供應商服務；未寫入任何資料。")
        draft=st.session_state.get("wo_draft")
        if draft and draft["kind"]==kind and draft["account"]==account and f and digest(f.getvalue())==draft["sha"] and consent:
            st.info("待確認草稿：來源圖片雜湊 "+draft["sha"][:12]+"…。模型辨識結果不是已驗證資料。")
            missing=sum(value is None or value=="" for row in draft["rows"] for k,value in row.items() if k!="ref")
            st.caption(f"辨識 {len(draft['rows'])} 筆；原始結果 {missing} 個缺漏欄位（非機率信心分數）。")
            labels={"date":"日期","kind":"類型／買賣","symbol":"標的代號（保留0）","quantity":"股數／單位","price":"每股價格",
                "cost":"每股成本","fee":"手續費","tax":"交易稅","ref":"成交序號","month":"月份","salary":"主動收入","rent":"淨租金",
                "other_income":"其他收入","living":"生活支出","other_expense":"其他支出","debt_service":"債務本息",
                "annual_reserve":"預留（非支出）","name":"名稱","balance":"貸款餘額","rate":"年利率%","monthly":"月繳",
                "collateral":"擔保品參考值","value":"資產毛額"}
            cols=list(draft["rows"][0])
            table=pd.DataFrame([{k:"" if row.get(k) is None else str(row[k]) for k in cols} for row in draft["rows"]],dtype="string")
            st.caption("可直接點選表格修改；空欄需補齊。金額以 TWD 元、股數以股／基金單位。")
            edited=st.data_editor(table,hide_index=True,num_rows="fixed",use_container_width=True,
                column_config={k:st.column_config.TextColumn(labels.get(k,k)) for k in cols},
                key=key+"_editor_"+draft.get("editor_id",draft["sha"]))
            check=st.checkbox("已核對日期、帳戶、股數／單位、金額與成交狀態",key=key+"_confirm")
            if st.button("確認入帳",type="primary",key=key+"_apply",disabled=not check):
                try:
                    corrected=[{k:(None if pd.isna(v) or not str(v).strip() else str(v).strip()) for k,v in row.items()} for row in edited.to_dict("records")]
                    rows=parse_draft(json.dumps(corrected,ensure_ascii=False),kind)
                    new=apply_draft(m,kind,rows,draft["sha"],account)
                    save(new,"截圖資料已確認寫入帳本")
                except (ValueError,TypeError,KeyError,ArithmeticError) as ex: st.error(str(ex))

def trade_batch_panel():
    with st.expander("✦ 批次成交匯入｜AI 截圖／CSV",expanded=True):
        st.caption("成交證據 → 欄位核對 → 帳本預演 → 人工確認。只限虛構資料；不送出委託、不自動改庫存。")
        if not A:st.info("請先建立券商帳戶。");return
        method=st.radio("匯入方式",["CSV 範本（免 AI 金鑰）","AI 成交截圖"],horizontal=True,key="batch_method")
        is_ai=method=="AI 成交截圖"
        acct=account_picker("本批預設券商帳戶（可逐列修改）","batch_account")
        st.download_button("下載雙筆虛構成交 CSV",DEMO_CSV.encode("utf-8-sig"),"demo_trades_phase13.csv","text/csv",key="trade_template")
        files=st.file_uploader("選擇最多 5 個檔案／合計 100 筆",type=["png","jpg","jpeg","webp"] if is_ai else ["csv"],accept_multiple_files=True,key="trade_files_"+str(is_ai))
        consent=True;api_key=""
        if is_ai:
            consent=st.checkbox("截圖只含虛構／脫敏資料，同意傳給 Gemini API",key="trade_consent")
            api_key=st.text_input("Gemini 專用測試 API Key（僅本工作階段）",type="password",key="trade_api")
            st.caption("同一張圖可含多筆已成交買賣；未成交、委託或不明數量必須排除或核對。")
        file_hashes=tuple(digest(f.getvalue()) for f in files)
        signature=(method,acct,file_hashes,epoch)
        if st.button("建立待核對草稿",type="primary",disabled=not(files and consent and (not is_ai or api_key)),key="batch_build"):
            st.session_state.pop("wo_trade_batch",None)
            try:
                if len(files)>5 or len(set(file_hashes))!=len(files):raise ValueError("每批最多 5 個不重複檔案")
                rows=[];skipped=[]
                known={d["sha256"] for d in m["documents"]}
                # Validate every input before OCR calls; no partial import on provider error.
                for f in files:
                    raw=f.getvalue()
                    if is_ai:image_mime(raw)
                    elif len(raw)>2_000_000:raise ValueError("CSV 超過 2 MB")
                with st.spinner("辨識／驗證檔案，尚未入帳…"):
                    for i,f in enumerate(files,1):
                        raw=f.getvalue()
                        if digest(raw) in known:
                            skipped.append(f"檔案 {i} 已確認過，未再次辨識");continue
                        extracted=request_trade_draft(raw,api_key) if is_ai else parse_trade_csv(raw)
                        if not extracted:
                            skipped.append(f"檔案 {i} 沒有可辨識成交");continue
                        rows.extend(stage_rows(extracted,raw,"OCR" if is_ai else "CSV",acct))
                        if len(rows)>100:raise ValueError("每批合計不可超過 100 筆")
                if rows:
                    for i,row in enumerate(rows,1):row["order"]=i
                    st.session_state.wo_trade_batch={"sig":signature,"rows":rows,"id":uid(),"notices":skipped}
                else:st.warning("；".join(skipped) or "無可核對紀錄")
            except (ValueError,TypeError,ArithmeticError,UnicodeError,csv.Error) as ex:
                st.error("未建立草稿：請核對檔案格式、筆數或辨識結果。未入帳。")
            except Exception:
                st.error("辨識服務未完成。請檢查金鑰、額度或供應商；本批未入帳。")
        draft=st.session_state.get("wo_trade_batch")
        if not draft or draft["sig"]!=signature or not consent:return
        for note in draft["notices"]:st.warning(note)
        st.info("以下是草稿，不是成交證明。空白費稅須核對後填 0 或實際金額，標的代號須保留前導零。")
        st.caption("一張台股=1,000 股；UNIT 選 LOT 由程式換算。金額為每股／單位 TWD。請按同日實際成交先後調整順序；同日既有紀錄先處理。若與既有成交的順序有衝突，請先更正帳本。")
        cols=["include","order","account","date","kind","symbol","quantity","unit","price","fee","tax","currency","status","ref","gross_reported","net_reported","distinct","emotion","strategy","funding","reason","review"]
        labels={"date":"日期","symbol":"代號","quantity":"數量","price":"單價","fee":"手續費","tax":"證交稅","ref":"成交序號","gross_reported":"畫面成交額","net_reported":"畫面實收付","reason":"買賣理由","review":"事後檢討"}
        account_labels={k:f"{v} · {k[:8]}" for k,v in A.items()}
        table=pd.DataFrame([{k:(account_labels[r[k]] if k=="account" else r[k]) for k in cols} for r in draft["rows"]])
        cc={k:st.column_config.TextColumn(v) for k,v in labels.items()}
        cc.update(include=st.column_config.CheckboxColumn("納入"),order=st.column_config.NumberColumn("同日順序",min_value=1,max_value=10000,step=1,format="%d"),
            account=st.column_config.SelectboxColumn("券商",options=list(account_labels.values())),
            kind=st.column_config.SelectboxColumn("動作",options=["","BUY","SELL"]),
            unit=st.column_config.SelectboxColumn("單位",options=["","SHARE","LOT","FUND_UNIT"]),
            currency=st.column_config.SelectboxColumn("幣別",options=["","TWD"]),
            status=st.column_config.SelectboxColumn("成交狀態",options=["","FILLED","UNFILLED"]),
            distinct=st.column_config.CheckboxColumn("核對不同成交序號"),
            emotion=st.column_config.SelectboxColumn("心情",options=[""]+EMOTIONS),
            strategy=st.column_config.SelectboxColumn("交易類型",options=list(STRATEGIES)),
            funding=st.column_config.SelectboxColumn("資金來源",options=list(FUNDING)))
        # Normalize unknown OCR categorical outputs to blank in the editor.
        for k,opts in {"kind":["","BUY","SELL"],"unit":["","SHARE","LOT","FUND_UNIT"],"currency":["","TWD"],"status":["","FILLED","UNFILLED"],"emotion":[""]+EMOTIONS,"strategy":STRATEGIES,"funding":FUNDING}.items():
            table[k]=table[k].map(lambda x:x if x in opts else "")
        edited=st.data_editor(table,hide_index=True,num_rows="fixed",column_config=cc,use_container_width=True,key="batch_editor_"+draft["id"])
        accounts_by_name={v:k for k,v in account_labels.items()}
        rows=[]
        for original,edit in zip(draft["rows"],edited.to_dict("records")):
            row=dict(original)
            for k,v in edit.items():
                if k=="account":row[k]=accounts_by_name.get(v,"")
                elif k in ("include","distinct"):row[k]=False if pd.isna(v) else bool(v)
                elif k=="order":row[k]=0 if pd.isna(v) else int(v)
                else:row[k]="" if pd.isna(v) else str(v).strip()
            rows.append(row)
        p=preview_batch(m,rows,dstr(TODAY))
        data(p["statuses"])
        if p["errors"]:
            for err in p["errors"]:st.error(err)
        else:
            before=replay(m);after=p["after"]
            st.success("帳本預演通過，尚未寫入。")
            metrics([("本批成交筆數",str(len(p["events"]))),("預演券商現金",money(after["cash"])),
                ("預演投資淨值",money(after["nav"])),("新增已實現損益",money(after["realized"]-before["realized"]))])
            if not after["linked"]:st.warning("部分歷史收盤價缺漏，請補行情；不會以成交價代替收盤價。")
        if any(not row["include"] for row in rows):
            st.warning("排除的列不會寫入。已採用的檔案會登記雜湊並禁止重複匯入，後續漏單請人工核對後手動新增。")
        # Confirmation is bound to the exact reviewed payload, rather than stale checkbox.
        fingerprint=digest(json.dumps(rows,sort_keys=True,ensure_ascii=False).encode())[:20]
        confirmed=st.checkbox("已逐筆確認成交狀態、券商、日期、數量／單位、費稅及排除列",key="batch_confirm_"+draft["id"]+fingerprint)
        if st.button("確認整批入帳並更新總覽",type="primary",disabled=bool(p["errors"]) or not confirmed,key="batch_apply"):
            attempt(lambda:apply_batch(m,rows,dstr(TODAY)),"批次交易已入帳，持股、現金、淨值、損益與總覽已同步重算")

def chart(r):
    curve=r["curve"]; tr=r["trades"]
    fig=make_subplots(rows=3,cols=1,shared_xaxes=True,vertical_spacing=.085,row_heights=[.43,.25,.32],
        subplot_titles=("投資帳戶資產淨值（TWD）","時間加權回撤（%）","買進／賣出金額（TWD）"))
    xs=[x["date"] for x in curve]
    fig.add_trace(go.Scatter(x=xs,y=[fmt(x["nav"]) for x in curve],mode="lines+markers",name="資產淨值",line=dict(color="#7fb9ee",width=3),connectgaps=False),row=1,col=1)
    fig.add_trace(go.Scatter(x=xs,y=[fmt(x["net_contribution"]) for x in curve],mode="lines",name="期初資產＋淨入金",line=dict(color="#a1aebe",dash="dot"),connectgaps=False),row=1,col=1)
    fig.add_trace(go.Scatter(x=xs,y=[None if x["drawdown"] is None else float(x["drawdown"])*100 for x in curve],
       name="回撤",mode="lines",fill="tozeroy",line=dict(color="#e6b96b"),connectgaps=False),row=2,col=1)
    signs=[]
    for t in tr:
        if t["kind"]=="WATCH": continue
        val=t["roi"] if t["kind"]=="SELL" else t["price_change"]
        color="#9da9b6" if val is None or val==0 else ("#e66e79" if val>0 else "#43bda1")
        text=("賣出已實現報酬" if t["kind"]=="SELL" else "買入後價格變化")+"："+("未確認" if val is None else f"{float(val):+.2f}%")
        signs.append((t["date"],float(t["signed"]),color,t["symbol"]+" · "+text))
    if signs:
        fig.add_trace(go.Bar(x=[x[0] for x in signs],y=[x[1] for x in signs],marker_color=[x[2] for x in signs],
            text=[x[3] for x in signs],hovertemplate="%{x}<br>%{text}<br>金額 %{y:,.0f}<extra></extra>",name="買賣"),row=3,col=1)
    fig.update_layout(height=740,template="plotly_dark",paper_bgcolor="#182534",plot_bgcolor="#182534",font=dict(color="#c9d9e8"),
        barmode="relative",margin=dict(l=75,r=25,t=55,b=38),legend=dict(orientation="h",y=1.06,x=0),hovermode="x unified")
    fig.update_xaxes(type="date",showgrid=True,gridcolor="#314250")
    fig.update_yaxes(gridcolor="#314250",zerolinecolor="#7890a2")
    st.plotly_chart(fig,use_container_width=True)
    st.caption("買進向上、賣出向下。紅色＝正、綠色＝負，灰色＝未知／零；買進為後續價格變化（非持倉已實現報酬），賣出為扣費稅後實現報酬。缺價則中斷淨值與回撤，不以未來價格補值。")

def display_ratio(x):
    return "未確認" if x is None else f"{float(x)*100:.1f}%"
def display_months(x):
    return "未確認" if x is None else f"{float(x):.1f} 個月"
def decision_settings(s):
    v=s["policy"];p=planner(m);pending=p["goals"]
    with st.expander("進階：家庭決策參數"):
        st.caption("此處設定為本家庭的試算政策，不代表法定追繳線或投資標準。金額為 TWD。")
        eligible_positions={(x["account"],x["symbol"]):x for x in s["household"]["investment"]["positions"]}
        selected={(x["account"],x["symbol"]) for x in v["safe_positions"]}
        choices=list(dict.fromkeys([*eligible_positions,*selected]))
        def pos_label(k):
            q=eligible_positions.get(k)
            return f"{A.get(k[0],k[0])}｜{k[1]}｜{money(q['market_value']) if q else '已無庫存／待核對'}"
        with st.form("decision_policy_"+epoch):
            st.markdown("**財富階梯門檻（自訂新台幣示範區間）**")
            st.caption("Level 1–6 由五個遞增門檻切分；這是本地化可調模型，並非書籍的精確匯率換算或官方級距。")
            cols=st.columns(5)
            thresholds=[]
            for i,c in enumerate(cols):
                with c:thresholds.append(str(number(f"Level {i+2} 起點",v["thresholds"][i],step=100000.0)))
            a,b=st.columns(2)
            with a:
                red=number("護城河底線（月）",v["runway_red"],step=1)
                green=number("護城河目標（月）",v["runway_green"],step=1)
                mrred=number("股票質押自訂底線 (%)",v["pledge_red"],step=10)
                mrgreen=number("股票質押自訂目標 (%)",v["pledge_green"],step=10)
                fresh=st.number_input("一般資產負債時效（天）",1,365,int(v["fresh_days"]),step=1)
                pledgefresh=st.number_input("質押快照時效（天）",1,365,int(v["pledge_fresh_days"]),step=1)
            with b:
                wr=number("總報酬提領率假設（%／年）",v["withdraw_rate"],step=.1)
                extra=number("其他非投資被動收入（月／稅後）",v["extra_passive"])
                confirmed_income=st.checkbox("已有核對過的投資息收估計",value=v["portfolio_income"] is not None)
                div=number("股息、債息等投資息收（月／稅後）",v["portfolio_income"] or 0)
                st.caption("非投資被動收入不含已填的淨租金、薪資、股息或債息；投資息收只用於收入覆蓋率，不加進總報酬提領試算。")
                term=st.checkbox("確認所有登記定存可及時動用、未受限制",value=v["bank_term_eligible"])
                broker=st.checkbox("確認全部券商現金可提領、未受限制、未另作擔保",value=v["broker_cash_eligible"])
                safekeys=st.multiselect("確認整筆持倉為未質押、可變現的防禦資產",choices,
                    default=[k for k in choices if k in selected],format_func=pos_label)
                haircut=st.number_input("防禦資產折價（%）",0.0,100.0,float(v["safe_haircut"]),step=1.0)
                st.caption("不依代號猜測低風險資產；若僅部分未質押，暫勿選取整筆持倉。資產資格有變動須重新設定。")
            if st.form_submit_button("儲存家庭決策參數",type="primary"):
                changes=dict(thresholds=thresholds,runway_red=str(red),runway_green=str(green),
                    pledge_red=str(mrred),pledge_green=str(mrgreen),fresh_days=fresh,pledge_fresh_days=pledgefresh,
                    withdraw_rate=str(wr),extra_passive=str(extra),portfolio_income=str(div) if confirmed_income else None,
                    bank_term_eligible=term,broker_cash_eligible=broker,
                    safe_positions=[{"account":k[0],"symbol":k[1]} for k in safekeys],safe_haircut=str(haircut))
                attempt(lambda:save_policy(m,changes),"家庭決策參數已儲存")
    with st.expander("確認整戶盤點（填寫資料後）"):
        st.caption("上次人工整戶核對："+str(v["reviewed_date"] or "尚未核對")+"。帳本、設定或里程碑改動後，盤點確認會失效。")
        confirm=st.checkbox("已核對家庭資產、負債、專款、月收支及防禦資格；登記資料不重複、不遺漏",key="decision_review_"+epoch)
        if st.button("記錄本日盤點",disabled=not confirm,key="decision_review_save"):
            attempt(lambda:mark_review(m,dstr(TODAY),confirmed=confirm),"已記錄人工盤點")
        st.caption("人工盤點不代表系統已驗證券商行情、契約或所有風險；過期及缺漏仍會標示。")

def goal_editor():
    with st.expander("管理人生里程碑／專款"):
        p=planner(m);gs=p["goals"];items={g["id"]:g for g in gs}
        st.caption("只保留已有資產中的金額，不會新增資產、扣款或執行轉帳。已完成／取消需先把專款歸零，實際支出另對帳。")
        if not gs and st.button("載入兩筆虛構里程碑",key="goal_sample"):
            attempt(lambda:sample_goals(m,dstr(TODAY)),"已建立虛構里程碑")
        selection=st.selectbox("新增或編輯",["new"]+list(items),format_func=lambda k:"＋ 新增里程碑" if k=="new" else items[k]["name"],key="goal_select_"+epoch)
        old=items.get(selection,{})
        with st.form("goal_form_"+selection+"_"+epoch):
            col1,col2=st.columns(2)
            with col1:
                name=st.text_input("目標名稱",old.get("name",""),max_chars=200)
                kind=st.selectbox("目標分類",GOAL_TYPES,index=GOAL_TYPES.index(old.get("kind",GOAL_TYPES[0])))
                due=st.date_input("預計實現日期",date.fromisoformat(old.get("date",dstr(TODAY+timedelta(days=365)))),min_value=date(1900,1,1),max_value=date(2200,12,31))
                status=st.selectbox("目標狀態",GOAL_STATUS,index=GOAL_STATUS.index(old.get("status",GOAL_STATUS[0])))
            with col2:
                target=number("目標金額",old.get("target",0))
                cash=number("已保留可動用現金（非新增資產）",old.get("cash",0))
                risk=number("已保留非現金投資（不含防禦池）",old.get("risk",0))
                note=st.text_area("家庭備註",old.get("note",""),max_chars=500)
            if st.form_submit_button("儲存里程碑",type="primary"):
                row=dict(name=name,kind=kind,date=dstr(due),target=str(target),cash=str(cash),risk=str(risk),status=status,note=note)
                if old:row["id"]=selection
                attempt(lambda:save_goal(m,row),"里程碑已儲存，家庭專款同步重算")
        if old:
            sure=st.checkbox("確認移除此規劃（非帳務交易）",key="goal_remove_"+selection+epoch)
            if st.button("移除里程碑",disabled=not sure,key="goal_remove_go_"+selection):
                attempt(lambda:remove_goal(m,selection),"已移除規劃")

def home_decision():
    title("家庭財富與人生總覽","Phase 2.1｜財富階梯・家庭安全底線・人生目標・保險風險")
    mode=st.radio("檢視方式",["家庭白話視角","專業量化視角"],horizontal=True,key="home_view")
    simple=mode=="家庭白話視角"
    st.caption("同一份帳本的兩種呈現方式；白話視角不是權限隔離，請勿用於公開個資。")
    period=navui.period_controls(st,m,dstr(TODAY))
    s=decision_snapshot(m,dstr(TODAY),period["month"],period["basis"]);h=s["household"];r=h["investment"];l=s["ladder"];v=s["policy"]
    names={"danger":"🔴 需檢視已知缺口","warning":"🟡 有待補強","unknown":"⚪ 資料待確認","ready":"🟢 已登記項目符合自訂門檻"}
    status=s["status"];notice=names[status]
    if status=="danger":st.error(notice)
    elif status=="warning":st.warning(notice)
    elif status=="unknown":st.info(notice)
    else:st.success(notice)
    navui.source_caption(st,dstr(TODAY),period,h["oldest"],h["newest"],s["reviewed"])
    st.caption("以上為家庭決策規則狀態；五大構面健檢另含保障及投資檢核。非即時風控、非投資安全保證。")
    level="待估值" if l["level"] is None else f"Level {l['level']} · {l['focus']}"
    metrics([("已登記家庭淨資產",money(h["registered_net"])),("財富階梯" if not simple else "財富成長階段",level),
             ("安全護城河｜未扣除未來缺口",display_months(s["runway"])),("0.01% 單筆參考" if not simple else "日常小額支出參考",money(s["spend_ref"]))])
    goal_editor()
    decision_settings(s)
    a,b=st.columns(2)
    with a:
        st.write("下一階進度")
        if l["progress"] is not None:
            st.progress(float(l["progress"]),text=f"本階跨越進度 {float(l['progress'])*100:.1f}%｜距下一階 {money(l['gap'])}")
        elif l["level"]==6:st.caption("已達本地化最高階門檻；不代表無風險。")
        else:st.caption("估值不完整，暫不定位。")
    with b:
        st.write("消費額度檢核")
        st.caption("淨資產 × 0.01% 是參考上限，不代表每日可以重複花費。")
        if s["spend_cap"] is None:st.caption("目前未確認可花額度（資料或風險條件未通過）。")
        else:st.write("單筆情境上限（另受實際預算拘束）：",money(s["spend_cap"]))
    metrics([("可用於長期規劃的金融淨值" if simple else "可投資淨資產（扣股票質押）",money(s["investable_net"])),("已登記金融資產",money(h["financial_gross"])),
             ("資產毛額",money(h["registered_gross"])),("已登記負債",money(h["registered_debt"]))])
    st.caption("這筆金融淨值不含房產與保單，已扣與股票相關的借款；其他債務仍計入全戶負債與月支出。" if simple else "可投資淨資產＝金融資產毛額－股票質押本金；不含不動產及保單解約價值，其他債務未從此口徑扣除，仍計入全戶負債與月支出。")
    left,right=st.columns([1.05,1])
    with left:
        with st.container(border=True):
            st.subheader("資產結構與防禦力")
            include_home=st.checkbox("結構圖納入自住房產",value=True,key="decision_home_include")
            kinds={"券商證券":None if r["nav"] is None else r["nav"]-r["cash"],"券商現金":r["cash"]}
            for asset in h["assets"]:
                if not include_home and asset["kind"]=="自住房產":continue
                k=asset["kind"];kinds[k]=kinds.get(k,Decimal(0))+asset["marked_value"]
            if r["nav"] is not None:
                positive={k:v for k,v in kinds.items() if v>0}
                if positive:
                    f=go.Figure(go.Pie(labels=list(positive),values=[float(x) for x in positive.values()],hole=.67,sort=False,
                       marker=dict(colors=["#64b5bf","#6d90bd","#92c8a1","#d8ae71","#947fbb","#b5c2cf","#7699b2","#c49a9c"]),textinfo="percent",
                       hovertemplate="%{label}<br>NT$ %{value:,.0f}<extra></extra>"))
                    f.update_layout(height=285,margin=dict(t=8,b=10,l=4,r=4),template="plotly_dark",
                        paper_bgcolor="#182534",plot_bgcolor="#182534",legend=dict(orientation="h",y=-.05),
                        annotations=[dict(text="資產毛額",x=.5,y=.5,font_size=13,showarrow=False)])
                    st.plotly_chart(f,use_container_width=True,key="decision_assets")
                else:st.info("尚無正值資產可繪圖。")
            else:st.warning("持股缺價，不繪製不完整的資產占比。")
            data([{"類別":k,"金額(TWD)":x} for k,x in kinds.items()])
            st.caption("切換自住房只影響結構圖分母，所有全戶淨資產、財富階梯及負債口徑不變；不推定抵押債務歸屬。")
            st.write("防禦資金")
            metrics([("合格現金（登記值）",money(s["cash"])),("已保留現金專款",money(s["goal_cash"]+s["annual"]["reserved"])),
                     ("剩餘現金",money(s["free_cash"])),("防禦持倉折價後",money(s["safe_discounted"]))])
            st.caption("防禦池＝剩餘現金＋人工指定防禦資產折價後市值。自住房、保單及未確認可用的券商現金不計入。")
            if s["risk"]["active"] or s["risk"]["configured"]:
                metrics([("契約級最低維持率", "待確認" if s["risk"]["weakest"] is None else f'{s["risk"]["weakest"]:.1f}%'),("實質股票曝險", "待確認" if s["risk"]["leverage"] is None else f'{s["risk"]["leverage"]:.2f}x')])
                st.caption("契約級試算與風控否決詳見「槓桿風險雷達與防禦緩衝池」。")
            st.write("每月必要支出（含預留）",money(s["expense"]))
            if s["runway"] is not None:
                ratio=min(1.0,float(s["runway"]/num(v["runway_green"])))
                st.progress(ratio,text=f"護城河 {float(s['runway']):.1f}／目標 {float(num(v['runway_green'])):g} 月")
            if not simple:
                if s["pledge"]>0:
                    metrics([("質押合計參考維持率","未確認" if s["pledge_ratio"] is None else f"{float(s['pledge_ratio']):.1f}%"),
                             ("最低單筆快照","未確認" if s["weakest"] is None else f"{float(s['weakest']):.1f}%")])
                    data([{"借款":q["name"],"日期":q["date"],"維持率%":q["ratio"]} for q in s["pledges"]])
                    st.caption("本金與擔保品快照比值，未納入契約折扣及應計利息；不得視為券商實際維持率。")
                else:st.caption("未登記股票質押本金；維持率不適用（不等於已證實無質押）。")
    with right:
        with st.container(border=True):
            st.subheader("人生目標與財務自由")
            metrics([("收入覆蓋率（息收）",display_ratio(s["income_cover"])),("財務自由情境覆蓋率",display_ratio(s["fi_cover"]))])
            if s["fi_cover"] is not None:st.progress(float(min(Decimal(1),s["fi_cover"])),text="總報酬提領情境進度 "+display_ratio(s["fi_cover"]))
            st.caption(f"不含薪資。總報酬情境：已填淨租金＋額外非投資被動收入＋扣目標專款後金融資產 × 年提領率 {float(s['withdraw_rate'])*100:g}%；不另加投資股息。僅情境，未模擬稅費、通膨與長壽。")
            if not simple:
                metrics([("情境所需金融資產",money(s["fi_need"])),("情境尚缺資產",money(s["fi_gap"]))])
                st.caption("所需資產＝(必要支出－非投資被動收入)／提領率（年化），不小於零。未估算退休年份。")
            st.divider()
            st.write("家庭人生里程碑")
            if not s["goal_rows"]:st.info("尚未建立人生目標；可以新增家庭旅遊、教育、退休與贈與等項目。")
            else:
                for g in s["goal_rows"]:
                    label=f"{g['date']}｜{g['name']}（{g['kind']}）"
                    st.write(label)
                    if g["status"]!="計畫中":st.caption(g["status"]);continue
                    st.progress(float(g["progress"]),text=f"已保留 {money(g['funded'])} / {money(num(g['target']))}（{float(g['progress'])*100:.0f}%）")
                    if g["deadline_risk"]:st.warning("兩年內到期且含非現金投資專款，需確認變現及期限風險。")
                    if g["days_left"]<0 and g["gap"]>0:st.warning("目標期限已過且有缺口")
                st.caption("進度以人工登記專款計算，不代表專戶已實際轉帳。")
    st.subheader("家庭現金流與診斷")
    if s["flow"] is not None:
        z=s["flow"]
        metrics([("本期總收入",money(z["income"])),("保守情境預留後餘裕",money(z["remaining"]-s["funding_gap"])),
                 ("保守情境儲蓄率",display_ratio((z["remaining"]-s["funding_gap"])/z["income"] if z["income"]>0 else None)),("一年內目標缺口",money(s["near_gap"]))])
        st.caption("預算非已入帳現金；貸款快照差額及當月年度提撥不足已納入保守情境。")
        if s["annual"]["configured"]:
            metrics([("年度專款已保留",money(s["annual"]["reserved"])),("本月提撥缺口",money(s["current_annual_gap"]))])
    else:st.info("此月份尚未登記所選收支來源。")
    left,right=st.columns([1.1,1])
    with left:
        with st.container(border=True):
            st.write("本期診斷｜規則引擎（非 AI 委員會裁決）")
            if not s["flags"]:st.success("已登記且核對的項目符合目前門檻。")
            for fl in s["flags"]:
                plain={"PLEDGE":"投資相關借款的安全空間低於家庭設定，需核對。","PLEDGE_DATA":"投資相關借款資料未更新，無法確認安全空間。","QUOTE":"有些投資價格尚未更新，無法估算完整財富。","BUFFER":"部分備用資金的可動用狀態未確認。","OVERBOOK":"計畫留給家人的專款超過現有可核對的資金。"}
                msg=plain.get(fl["code"],fl["message"]) if simple else fl["message"]
                if fl["level"]=="danger":st.error(msg)
                elif fl["level"]=="warning":st.warning(msg)
                else:st.info(msg)
            if not simple:
                with st.expander("CFA Agent 未來串接資料"):
                    st.json(dict(committee_snapshot(s),insurance=insurance_facts(insurance_snapshot(m,dstr(TODAY))),risk=risk_facts(s["risk"]),cashflow=cashflow_facts(s),property=property_facts(s["property"])))
            st.caption("目前僅根據可重算規則列出缺口；不下單、不借款、不自動調整資產。")
    with right:
        with st.container(border=True):
            st.write("大額消費情境｜現金支付")
            amount=number("輸入假設支出金額",0,key="what_if_amount")
            sim=spend_scenario(s,str(amount))
            if not sim["possible"]:st.warning("登記可用現金不足或有資料問題；無法確認此現金方案。")
            else:
                metrics([("支出後剩餘合格現金",money(sim["free_cash_after"])),("支出後護城河",display_months(sim["runway_after"]))])
                if not sim["verified"]:st.caption("僅以登記值試算；資料尚未完整確認。")
                if sim["runway_after"] is not None and sim["runway_after"]<num(v["runway_red"]):st.warning("此情境低於家庭設定的護城河底線。")
            st.caption("不動用已保留專款、不借款、不賣股，不記錄實際交易；未納入消費後的資產轉換或未來支出變化。")
            st.write("家庭緊急接手清冊")
            age=s["handover_age"]
            if age is None:st.info("尚未記錄清冊檢核")
            elif age<0 or age>90:st.warning("清冊檢核日期有疑義或已超過 90 天")
            else:st.caption(f"上次人工檢核距今 {age} 天")
            st.caption("僅記錄人工檢核日期，不儲存帳密、不自動授權。加密交接 PDF 留待治理模組。")
            if st.button("標記今日已檢核交接清冊",key="handover_mark"):
                attempt(lambda:mark_handover(m,dstr(TODAY)),"已記錄清冊人工檢核日期")
    with st.container(border=True):
        st.subheader("家庭保險風險摘要")
        ins=insurance_snapshot(m,dstr(TODAY))
        if not ins["policies"] and not ins["scenarios"]:
            st.info("尚未建立保險規劃；請至「保險與家庭風險」建立虛構保單及保障情境。")
        else:
            metrics([("已登記保單",str(ins["policies"])+" 筆"),("已知年保費小計",money(ins["annual_known_premium"]) if ins["eligible"] else "待確認"),
                     ("有試算缺口的情境",str(ins["positive_gaps"])+" 筆"),("待補資料情境",str(ins["pending_scenarios"])+" 筆")])
            if ins["review_due"]:st.warning("保險規劃待人工檢視。")
            st.caption("情境缺口不相加；未填資料不表示沒有風險。此摘要不改變淨資產或既有財務安全狀態。")
    if s["property"]["configured"]:
        with st.container(border=True):
            st.subheader("不動產營運摘要")
            q=s["property"]
            metrics([("登記物業毛額",money(q["gross"])),("已核對權益",money(q["equity"])),("出租預留後年淨流",money(q["annual_net"])),("一年內工程專款缺口",money(q["project_gap"]))])
            st.caption("房產、房貸、租金與專款不重複加總；請到不動產頁核對營運及工程。")
    if s["tax"]["configured"] and s["tax"]["selected"]:
        with st.container(border=True):
            st.subheader("年度稅務及報稅水庫")
            q=s["tax"]["selected"]
            metrics([("所得年度",str(q["year"])),("估計補退稅（負為退）",money(q["balance"])),("既有專款",money(q["reserved"])),("估計未備金額",money(q["gap"]))])
            st.caption(("已人工核對（有限模型）" if q["verified"] else "待核對")+"｜非正式申報、非已支付；稅務估算不另扣淨資產。")
    if s["retirement"]["configured"]:
        with st.container(border=True):
            st.subheader("退休資產與財務自由情境")
            ret=s["retirement"];z=ret["projection"]
            metrics([("計畫退休年齡",str(ret["retire_age"])+" 歲"),("退休情境本金門檻",money(z["target"] if z else None)),("Coast FI 尚需本金",money(z["coast_gap"] if z else None)),("預估自由年份",str(z["freedom_year"])+" 年" if z and z["freedom_year"] is not None else "待確認／期限內未達")])
            st.caption(("已標記人工核對" if ret["verified"] else "待核對")+"｜確定性情境，不是退休核准；蒙地卡羅及三桶金請至退休頁。未將模擬資產加進帳本。")
    if s["dwz"]["configured"]:
        with st.container(border=True):
            st.subheader("Die With Zero｜人生時間桶")
            z=s["dwz"];q=z["quarter"]
            metrics([("當季體驗預算",money(q["target"])),("當季已登記花費",money(q["actual"])),("待安排急迫體驗",str(z["urgent"])+" 項"),("完成體驗",str(z["completed"])+" 項")])
            st.caption(("已人工盤點" if z["verified"] else "資料待核對")+"｜人生里程碑僅唯讀同步，不重複登記專款或扣除淨資產。")
            data([{"近期里程碑":x["name"],"日期":x["date"],"規劃金額":money(x["amount"]),"類型":x["kind"]} for x in z["milestones"]])
    with st.expander("資產負債原始構成與券商績效"):
        rows=[{"類別":"券商投資帳戶（含現金）","金額(TWD)":r["nav"]}]
        rows.extend({"類別":a["kind"]+"｜"+a["name"],"金額(TWD)":a["marked_value"]} for a in h["assets"])
        rows.extend({"類別":"負債｜"+l["name"],"金額(TWD)":-num(l["balance"])} for l in m["loans"])
        data(rows)
        st.caption("房屋填家庭份額毛額；保單填未扣借款之解約價值。擔保品快照不另外加總。")
        st.subheader("券商資產與投資績效")
        metrics([("含現金投資淨值",money(r["nav"])),("券商現金",money(r["cash"])),("累計已實現損益",money(r["realized"])),("估計時間加權報酬",pct(r["twr"]))])
        data([{"帳戶":name,"券商現金(TWD)":replay(m,aid)["cash"],"帳戶淨值(TWD)":replay(m,aid)["nav"]} for aid,name in A.items()])
        chart(r)


def rotation_draft_panel():
    from wealth_os.rotation import rotation_state,ledger_hash,draft_status,reconcile_draft,reopen_draft
    with st.expander("決策紀錄與買股打卡",expanded=False):
        drafts=rotation_state(m)["drafts"];data([{"日期":x["date"],"帳戶":A.get(x["account"],x["account"]),"模式":x["mode"],"週期":x["period"],"狀態":x["status"],"明細":len(x["legs"]),"備註":x["note"]} for x in reversed(drafts)])
        if drafts:
            pick=st.selectbox("選擇決策草稿",list(reversed([x["id"] for x in drafts])),format_func=lambda i:next(f"{x['date']}｜{x['mode']}｜{x['status']}｜{x['id'][:8]}" for x in drafts if x["id"]==i),key="rot_draft_id")
            d=next(x for x in drafts if x["id"]==pick)
            data(d["legs"])
            if d["ledger_hash"]!=ledger_hash(m) and d["status"] in ("待執行","稍後處理"):
                st.warning("帳本或家庭政策已變更，原草稿條件可能失效；此處只能核對已發生的成交，不能視為最新清單。")
            if d["status"] in ("待執行","稍後處理"):
                st.caption("先到投資日誌用成交截圖或CSV完成確認入帳，再於此選擇對應成交。不會產生第二份成交。")
                ev={e["id"]:e for e in m["events"] if e["kind"] in ("BUY","SELL") and e["account"]==d["account"] and e["date"]>=d["date"]}
                matches=st.multiselect("核對已入帳成交",list(ev),format_func=lambda k:f"{ev[k]['date']} {ev[k]['symbol']} {ev[k]['kind']} {ev[k]['quantity']}股 · {k[:8]}",key="rot_match_"+pick+epoch)
                if st.button("完成買賣打卡（核對實際股數）",key="rot_check_"+pick,disabled=not matches):
                    attempt(lambda:reconcile_draft(m,pick,matches),"已核對成交，未重複入帳")
                note=st.text_input("延後或取消原因",key="rot_note_"+pick,max_chars=500)
                a,b=st.columns(2)
                with a:
                    if st.button("稍後處理",key="rot_later_"+pick):attempt(lambda:draft_status(m,pick,"稍後處理",note),"已標記稍後")
                with b:
                    if st.button("取消草稿",key="rot_cancel_"+pick):attempt(lambda:draft_status(m,pick,"已取消",note),"已取消草稿")
            elif d["status"]=="已核對成交":
                st.caption("若需修正原成交，先撤銷核對；不刪除成交本身。")
                note=st.text_input("撤銷核對原因",key="rot_reopen_note_"+pick)
                if st.button("撤銷核對",key="rot_reopen_"+pick,disabled=not note.strip()):
                    attempt(lambda:reopen_draft(m,pick,note),"已解除草稿與成交關聯")


def rotation_page():
    from wealth_os.rotation import (rotation_state,policy_defaults,demo_policy,demo_market,parse_market_csv,market_scores,
        simulate,schedule,ledger_preview,save_rotation_policy,save_draft,draft_status,reconcile_draft,reopen_draft,ROLES,policy_hash,ledger_hash)
    title("每月存股與 ETF 輪動","Phase 2.1｜量化位階・預算控管・成交打卡")
    st.caption("試用環境：只限虛構資料；所有清單均為研究／待執行草稿，非已成交、非即時行情。")
    mode_ui=st.radio("操作模式",["虛構策略沙盒","連動帳本（封測）"],horizontal=True,key="rot_env")
    sandbox=mode_ui=="虛構策略沙盒"
    if not sandbox:rotation_draft_panel()
    state=rotation_state(m);stored=state["policy"]
    p=deepcopy(st.session_state.get("wo_sandbox_policy",demo_policy())) if sandbox else stored
    # Use stable demo current-day cutoff; all prices remain explicitly synthetic.
    cut=st.date_input("訊號截止日（僅使用前一日以前資料）",TODAY,max_value=TODAY,key="rot_cut") if sandbox else TODAY
    asof=dstr(cut)
    sched=schedule(p,asof)
    mode=st.radio("決策節奏",["DCA","ROTATE"],horizontal=True,format_func=lambda x:"每月存股" if x=="DCA" else "雙週輪動",key="rot_mode")
    st.caption(f"本月存股檢查日 {sched['dca_date']}｜下次雙週四 {sched['next_rotation']}（未整合交易所休市日，須本人確認）")
    with st.expander("策略池與參數（先研究、後儲存）",expanded=not p["pool"]):
        st.caption("預設權重沿用舊版 20週65%＋20月35%；價格 Z-score 與乖離率 Z-score 為不同模型。參數僅設定研究草稿，不會寫入原網站 app.py。")
        with st.form("rot_policy_"+str(sandbox)+epoch+policy_hash(p)[:8]):
            a,b,c=st.columns(3)
            with a:
                method=st.selectbox("S-Score 模型",["PRICE","BIAS"],index=["PRICE","BIAS"].index(p["method"]),format_func=lambda x:"價格20期Z（舊版口徑）" if x=="PRICE" else "均線乖離率滾動Z",key="rot_method_"+str(sandbox))
                ww=st.number_input("20週權重 (%)",min_value=0.1,max_value=99.9,value=float(p["week_weight"]),step=5.0)
                years=st.number_input("乖離率標準化年數",2,10,int(p["bias_years"]),step=1)
                hot=st.number_input("過熱門檻",value=float(p["hot"]),step=.1)
                cold=st.number_input("低位門檻",value=float(p["cold"]),step=.1)
                deep=st.number_input("深跌門檻",value=float(p["deep"]),step=.1)
            with b:
                base=number("月存基準預算",p["base_budget"])
                extra=number("超跌額外預算",p["extra_budget"])
                trig=st.number_input("組合加碼觸發門檻",value=float(p["dca_trigger"]),step=.1)
                step=st.number_input("單期單檔交易毛額上限（%）",.1,20.,float(p["step_pct"]),step=.5)
                floor=st.number_input("戰術緩衝池底線 (%)",0.,100.,float(p["buffer_floor"]),step=1.)
                cap=st.number_input("正二配置總上限 (%)",0.,20.,float(p["lever_cap"]),step=5.)
            with c:
                mintrade=number("最小成交金額",p["min_trade"],step=100)
                fee=st.number_input("估計單邊手續費 (%)",0.,5.,float(p["fee_pct"]),step=.01,format="%.3f")
                tax=st.number_input("估計賣出稅費 (%)",0.,5.,float(p["sell_tax_pct"]),step=.01,format="%.3f")
                stale=st.number_input("行情時效（天）",1,14,int(p["stale_days"]))
                anchor=st.date_input("雙週四錨點",date.fromisoformat(p["anchor"]))
                dday=st.number_input("每月存股檢查日",1,28,int(p["dca_day"]))
                maxsessions=st.number_input("每年輪動草稿週期上限",1,26,int(p["max_rotation_sessions"]))
            st.caption("權重合計100%，恰有一檔 BUFFER；CORE 為原型核心、SAT 為衛星、LEVERAGED 為正二、BUFFER 為戰術緩衝。正二參考原型須列於同一池。自訂角色不等於市場風險已驗證。")
            initial=p["pool"] or [dict(symbol="",role="CORE",target="0",floor="0",reference="")]
            df=pd.DataFrame([dict(r,target=float(r["target"]),floor=float(r["floor"])) for r in initial])
            ed=st.data_editor(df,num_rows="dynamic",hide_index=True,use_container_width=True,
                column_config={"symbol":st.column_config.TextColumn("代號"),"role":st.column_config.SelectboxColumn("角色",options=list(ROLES),required=True),"target":st.column_config.NumberColumn("目標權重%",min_value=0,max_value=100),"floor":st.column_config.NumberColumn("個別底倉%",min_value=0,max_value=100),"reference":st.column_config.TextColumn("正二原型參考")},key="rot_pool_"+str(sandbox)+epoch)
            if st.form_submit_button("儲存沙盒參數" if sandbox else "確認儲存帳本研究參數",type="primary"):
                try:
                    pool=[]
                    for x in ed.to_dict("records"):
                        sy="" if pd.isna(x["symbol"]) else str(x["symbol"]).strip().upper()
                        if not sy:continue
                        pool.append(dict(symbol=sy,role=str(x["role"]),target=str(x["target"]),floor=str(x["floor"]),reference="" if pd.isna(x["reference"]) else str(x["reference"]).strip().upper()))
                    new=dict(p,pool=pool,method=method,week_weight=str(ww),month_weight=str(Decimal(100)-Decimal(str(ww))),bias_years=int(years),hot=str(hot),cold=str(cold),deep=str(deep),dca_trigger=str(trig),base_budget=str(base),extra_budget=str(extra),step_pct=str(step),buffer_floor=str(floor),lever_cap=str(cap),min_trade=str(mintrade),fee_pct=str(fee),sell_tax_pct=str(tax),stale_days=int(stale),anchor=dstr(anchor),dca_day=int(dday),max_rotation_sessions=int(maxsessions))
                    if sandbox:
                        from wealth_os.rotation import validate_policy
                        validate_policy(new);st.session_state.wo_sandbox_policy=new;st.rerun()
                    else:attempt(lambda:save_rotation_policy(m,new),"已儲存研究參數")
                except (ValueError,TypeError,KeyError,ArithmeticError) as ex:st.error(str(ex))
        if sandbox and st.button("回復沙盒四檔示範設定",key="rot_demo_reset"):
            st.session_state.wo_sandbox_policy=demo_policy();st.rerun()
    if not p["pool"]:
        st.info("請先在策略參數設定標的與目標；不會擅自替你選擇 ETF。")
        return
    with st.expander("行情資料來源與校驗",expanded=True):
        st.caption("statistical adj_close 必須為同一資料源已還原權息、分割的收盤價；close 為未還原每股收盤價，僅作試算股數。volume 請提供分割等值股數，無資料留空。")
        st.download_button("下載完整虛構行情 CSV 範例",demo_market(asof),"rotation_demo_market.csv","text/csv",key="rot_sample")
        f=st.file_uploader("上傳虛構日線 CSV（可選沙盒自動資料）",type=["csv"],key="rot_csv_"+str(sandbox))
        verified=st.checkbox("確認來源、代號、還原權息／分割與資料日期；僅虛構測試",key="rot_market_confirm_"+str(sandbox)+("_"+digest(f.getvalue())[:12] if f else "_demo"),value=sandbox and f is None)
        if not sandbox and not f:
            st.info("帳本連動模式必須自行匯入已核對的虛構行情；不使用自動生成示範價。")
            return
        if not verified:
            st.info("行情尚未確認，暫不產生訊號。");return
        try:rows=parse_market_csv(f.getvalue() if f else demo_market(asof))
        except (ValueError,TypeError,UnicodeError,csv.Error) as ex:st.error("行情驗證失敗："+str(ex));return
        st.caption(f"已讀取 {len(rows):,} 列；不回寫券商估值，不在JSON備份內保存整段行情。歷史期間用週五／月末曆日代理，缺期拒算，不保證交易所假日完整。")
    scores=market_scores(rows,p,asof)
    if sandbox:
        with st.expander("沙盒假設部位（與家庭帳本分離）"):
            qty={}
            for x in p["pool"]:
                qty[x["symbol"]]=number(x["symbol"]+" 虛構股數",0 if x["role"]=="LEVERAGED" else 1000,key="rot_demo_qty_"+x["symbol"],step=100)
            cash=number("沙盒現金／本期可投入預算",30000,key="rot_demo_cash")
            lock=st.checkbox("模擬家庭風控否決",key="rot_demo_lock")
        preview=simulate(p,scores,qty,str(cash),str(cash),mode,locked=lock)
        st.caption("沙盒不連動家庭帳本，不可儲存成正式草稿。")
    else:
        if not A:st.info("請先建立券商帳戶");return
        acct=account_picker("本次使用券商帳戶","rot_acct")
        cash=number("本人確認本月尚未使用的新增資金（已在該券商）",0,key="rot_cash")
        ins=insurance_snapshot(m,asof)
        if ins["policies"] or ins["scenarios"]:
            st.caption("保險已登記年保費小計："+(money(ins["annual_known_premium"]) if ins["eligible"] else "待確認")+"｜有缺口的試算情境 "+str(ins["positive_gaps"])+" 筆")
            if ins["premium_unknown"] or ins["pending_scenarios"]:st.warning("保費或保障情境仍有待核對資料；不能視為完整。")
            st.caption("保費可能已在家庭月度預算內，不重複扣款；請先核對其已保留，並留意保障情境缺口。")
        confirm=st.checkbox("確認未另有專款／限制、保費及其他必要支出已保留，已核對交割與本月預算，不需借款或轉帳",key="rot_funding_"+ledger_hash(m)[:12]+str(acct)+str(cash)+mode)
        preview=ledger_preview(m,p,rows,asof,acct,mode,str(cash),confirm)
        h=decision_snapshot(m,asof)
        st.caption("家庭風控狀態："+{"ready":"已登記條件達標","warning":"警戒","danger":"需檢視缺口","unknown":"資料待確認"}[h["status"]])
        for reason in preview["guard"]:st.warning(reason)
    avg=preview["average"]
    metrics([("本期試算可用額度",money(preview["budget"])),("預估存股投入（含費）",money(preview["allocated"])),
        ("風險標的加權 S","未確認" if avg is None else f"{avg:+.2f}"),("本期草稿明細",f"{len(preview['legs'])} 筆")])
    left,right=st.columns([1.2,1])
    with left:
        st.subheader("價格位階與量能確認")
        valid=[q for q in scores.values() if q.get("valid")]
        if valid:
            fig=go.Figure()
            fig.add_vrect(x0=-3.5,x1=float(p["cold"]),fillcolor="#376a9c",opacity=.18,line_width=0)
            fig.add_vrect(x0=float(p["hot"]),x1=3.5,fillcolor="#ca8f45",opacity=.17,line_width=0)
            for x in [float(p["cold"]),0,float(p["hot"])]:fig.add_vline(x=x,line_dash="dot",line_color="#8797a8")
            fig.add_trace(go.Scatter(x=[q["s"] for q in valid],y=[q["symbol"] for q in valid],mode="markers+text",
                marker=dict(size=14,color=["#7cb9ed" if q["s"]<=float(p["cold"]) else "#e8b76b" if q["s"]>=float(p["hot"]) else "#98aaba" for q in valid]),
                text=[f"{q['s']:+.2f}" for q in valid],textposition="top center",name="S",customdata=[[q["bias_w"]*100,q["bias_m"]*100,q["z_w"],q["z_m"]] for q in valid],hovertemplate="%{y}<br>S %{x:.2f}<br>20週乖離 %{customdata[0]:.2f}%<br>20月乖離 %{customdata[1]:.2f}%<br>週Z %{customdata[2]:.2f}<br>月Z %{customdata[3]:.2f}<extra></extra>"))
            mx=max(3.5,max(abs(q["s"]) for q in valid)+.4)
            fig.update_layout(height=max(250,60*len(valid)+100),xaxis=dict(range=[-mx,mx],title="S-Score（未截尾）"),template="plotly_dark",paper_bgcolor="#182534",plot_bgcolor="#182534",margin=dict(t=20,b=35,l=60,r=20),showlegend=False)
            st.plotly_chart(fig,use_container_width=True,key="rot_score")
        data([{"代號":q["symbol"],"資料狀態":"可算" if q["valid"] else q["reason"],"最新日期":q.get("date"),"週Z":q.get("z_w"),"月Z":q.get("z_m"),"S":q.get("s"),"20週均線下方":q.get("below_ma"),"日量Z":q.get("volume_d"),"週量Z":q.get("volume_w"),"月量Z":q.get("volume_m")} for q in scores.values()])
        st.caption("週、月使用完整期間；量能為診斷，未通過量價／NRS／MPS 回測前不改變買賣。合成 S 非統計上精確單一標準差。")
    with right:
        st.subheader("本期調整草稿")
        if mode=="DCA":st.caption("現況為池內證券權重；試算後含本期未投入現金，未建倉時允許初始配置。")
        if preview["weights"]:
            data([{"標的":x["symbol"],"角色":x["role"],"現況%":round(float(preview["weights"][x["symbol"]]),2),
                "目標%":x["target"],"試算後%":round(float(preview["after_weights"][x["symbol"]]),2)} for x in p["pool"]])
        for note in preview["notes"]:st.info(note)
        legs=preview["legs"]
        data([{"代號":l["symbol"],"動作":"買進" if l["side"]=="BUY" else "賣出","試算股數":l["qty"],"每股參考價":l["price"],"成交毛額":l["gross"],"估計費稅":l["cost"],"原因":l["reason"]} for l in legs])
        if legs:
            st.download_button("匯出未成交試算清單",csv_safe([dict(l,status="未成交／僅研究") for l in legs]),"etf_draft_not_executed.csv","text/csv",key="rot_export")
        if not sandbox:
            st.caption("現階段有質押本金即否決；Phase 2.2 已有契約壓測，尚未驗證逐筆成交後維持率；正二新增只可在沙盒研究。輪動日及資金不足時不會建立待執行草稿。")
            if st.button("建立待執行草稿（不改庫存）",key="rot_save",type="primary",disabled=not preview["permitted"]):
                attempt(lambda:save_draft(m,p,rows,asof,acct,mode,str(cash),confirm),"已建立未成交草稿；帳本及庫存沒有改變")
    st.caption("質押契約級壓力測試已於 Phase 2.2 獨立頁面提供。NRS、MPS、VIX、關聯曝險、支撐壓力、即時行情與LINE尚未串接；目前不宣稱策略已通過樣本外回測。")



# Shared entry for mobile users whose sidebar may be collapsed.
if page!=nav.HOME:
    a,b=st.columns([4,1])
    with a:st.caption(nav.ROUTES[page][1]+" / "+page)
    with b:navui.navigate(st,nav.HOME,"回首頁","nav9a_return_home")

if page==nav.HOME:
    navui.home(st,m,dstr(TODAY),metrics)
elif page=="每月存股與 ETF 輪動":
    research_view=st.radio("輪動研究版本",["原始 V4.3.1 策略還原（歷史）","Phase 2.1 自訂策略與帳本（封測）","Phase 3.2 行情更新與資料品質","Phase 3.3 NRS 與價量轉折","Phase 3.4 NRS 每日資料版本","Phase 3.5 四因子 DOE","Phase 3.6 ETF 智慧輪動"],horizontal=True,key="rot31_version")
    if research_view.startswith("原始"):
        from wealth_os.etf_v43_ui import rotation_page as original_rotation_page
        original_rotation_page(dstr(TODAY),metrics)
    elif research_view.startswith("Phase 3.2"):
        from wealth_os.market_ingest_ui import render as market_ingest_page
        market_ingest_page()
    elif research_view.startswith("Phase 3.3"):
        from wealth_os.nrs_research_ui import render as nrs_page
        nrs_page()
    elif research_view.startswith("Phase 3.4"):
        from wealth_os.nrs_vintage_ui import render as nrs_vintage_page
        nrs_vintage_page()
    elif research_view.startswith("Phase 3.5"):
        from wealth_os.factor_doe_ui import render as factor_doe_page
        factor_doe_page()
    elif research_view.startswith("Phase 3.6"):
        from wealth_os.smart_rotation_ui import render as smart_rotation_page
        smart_rotation_page(m,dstr(TODAY),metrics)
    else:
        rotation_page()
elif page=="槓桿風險雷達與防禦緩衝池":
    risk_page(m,dstr(TODAY),epoch,attempt,metrics)
elif page=="家庭現金流與負債管理":
    cashflow_page(m,dstr(TODAY),epoch,attempt,metrics)
elif page=="不動產資產與經營管理":
    property_page(m,dstr(TODAY),epoch,attempt,metrics)
elif page=="個人稅務與節稅":
    tax_page(m,dstr(TODAY),epoch,attempt,metrics)
elif page=="退休現金流與財富自由":
    retirement_page(m,dstr(TODAY),epoch,attempt,metrics)
elif page=="Die With Zero 人生管理":
    dwz_page(m,dstr(TODAY),epoch,attempt,metrics)
elif page=="策略研究與量化回測實驗室":
    research_view=st.radio("回測研究版本",["原始 V4.3.1 歷史回測","Phase 2.8 自訂研究沙盒","Phase 3.3 NRS 與價量轉折","Phase 3.4 NRS 每日資料版本","Phase 3.5 四因子 DOE"],horizontal=True,key="bt31_version")
    if research_view.startswith("原始"):
        from wealth_os.etf_v43_ui import lab_page
        lab_page(dstr(TODAY),metrics)
    elif research_view.startswith("Phase 3.3"):
        from wealth_os.nrs_research_ui import render as nrs_page
        nrs_page()
    elif research_view.startswith("Phase 3.4"):
        from wealth_os.nrs_vintage_ui import render as nrs_vintage_page
        nrs_vintage_page()
    elif research_view.startswith("Phase 3.5"):
        from wealth_os.factor_doe_ui import render as factor_doe_page
        factor_doe_page()
    else:
        backtest_page(m,dstr(TODAY),metrics)
elif page=="AI 投資委員會｜CFA Agent":
    committee_page(m,dstr(TODAY),epoch,attempt,metrics)
elif page=="LINE 智慧存股管家":
    from wealth_os.line_investment_ui import render as savings_page
    savings_page(m,dstr(TODAY),epoch,metrics)
elif page=="AI 財務顧問與 LINE 整合":
    line_page(m,dstr(TODAY),epoch,attempt,metrics)
elif page=="家庭治理與 SaaS 商業化":
    governance_page(m,dstr(TODAY),epoch,attempt,metrics)
elif page=="家庭財富總覽":
    home_decision()
elif page=="SaaS 顧問服務整合中心":
    from wealth_os.advisor_service_ui import render as advisor_service_page
    advisor_service_page(dstr(TODAY),metrics)
elif page=="多會員與個人化管理":
    from wealth_os.membership_ui import render as membership_page
    membership_page(dstr(TODAY),metrics)
elif page=="家庭財富治理中心":
    from wealth_os.family_governance_ui import render as family_governance_page
    family_governance_page(m,dstr(TODAY),epoch,metrics)
elif page=="AI 家庭顧問團":
    from wealth_os.family_advisor_ui import render as advisor_page
    advisor_page(m,dstr(TODAY),epoch,metrics)
elif page=="家庭財務健檢報告":
    checkup_page(m,dstr(TODAY),metrics)

elif page=="保險與家庭風險":
    insurance_page(m,dstr(TODAY),epoch,attempt,metrics,money)

elif page=="編輯財務資料":
    title("編輯財務資料","所有金額以 TWD（元）、股數以股／基金單位計；目前不支援外幣。")
    st.caption("依序核對收支、持股、家庭資產與貸款；每個區塊儲存後，再前往健檢。")
    tabs=st.tabs(["01 每月收支","02 帳戶與持股","03 家庭資產","04 貸款與質押","05 套用與備份"])
    with tabs[0]:
        mode=st.radio("收支紀錄",["每月預算","實際月結"],horizontal=True,key="budget_mode")
        is_actual=mode=="實際月結"
        table="actuals" if is_actual else "budgets"
        ocr_panel("實際收支" if is_actual else "每月收支","ocr_actual" if is_actual else "ocr_budget")
        st.subheader("每月收支｜"+mode)
        mo=st.date_input("選擇月份",TODAY,key="budget_date").strftime("%Y-%m")
        old=next((b for b in m[table] if b["month"]==mo),{})
        debt_auto=st.checkbox("將目前貸款月繳快照帶入本次 "+mode,key="debt_import_"+table)
        debt_default=sum(num(l["monthly"]) for l in m["loans"]) if debt_auto else old.get("debt_service",0)
        st.caption("帶入後仍需確認，日後更新貸款不會更改過往月份；實際月結請核對真實扣款。")
        with st.form("budget_"+table+mo+str(debt_auto)+epoch):
            c1,c2=st.columns(2)
            with c1:
                salary=number("月薪／主動收入",old.get("salary",0));rent=number("淨租金收入",old.get("rent",0));otherincome=number("其他收入",old.get("other_income",0))
            with c2:
                living=number("生活固定與變動支出",old.get("living",0));other=number("其他實際支出",old.get("other_expense",0));debt=number("每月債務本息",debt_default);reserve=number("年度大額支出預留",old.get("annual_reserve",0))
            if st.form_submit_button("儲存本月實際收支" if is_actual else "儲存本月預算",type="primary"):
                row=dict(month=mo,salary=str(salary),rent=str(rent),other_income=str(otherincome),living=str(living),other_expense=str(other),debt_service=str(debt),annual_reserve=str(reserve))
                if old.get("cashflow_detail") and all(num(row[k])==num(old[k]) for k in ("living","other_expense","other_income")):
                    row["cashflow_detail"]=old["cashflow_detail"]
                attempt(lambda:upsert(m,table,dict(row,source="手動核對"),["month"]),mode+"已儲存")
        srows=[]
        for b in sorted(m[table],key=lambda x:x["month"],reverse=True):
            z=actual_summary(b)
            srows.append({"月份":b["month"],"總收入":z["income"],"實際支出" if is_actual else "預算支出":z["expense"]-num(b["annual_reserve"]),
                          "另保留":num(b["annual_reserve"]),"預留後餘裕":z["remaining"],"儲蓄率（預留後）":pct(z["savings_rate"])})
        data(srows)
        st.caption("年度攤提／預留是資金保留，不是已付款。實際月結不會自動改寫銀行餘額，請另對帳。")
    with tabs[1]:
        st.subheader("券商帳戶與期初庫存")
        st.caption(f"帳本起算日 {m['opening_date']}。期初現金、庫存只輸入起算日開盤前的餘額；實際買賣改由投資日誌記錄。")
        with st.form("account"):
            c1,c2=st.columns(2)
            with c1: an=st.text_input("帳戶顯示名稱")
            with c2: ac=number("期初券商現金")
            if st.form_submit_button("新增帳戶"):attempt(lambda:add_account(m,an,ac),"新帳戶已建立")
        data([{"帳戶":a["name"],"期初現金(TWD)":a["cash"],"目前帳戶現金(TWD)":replay(m,a["id"])["cash"]} for a in m["accounts"]])
        ocr_panel("期初持股","ocr_opening")
        if A:
            with st.form("opening_position"):
                aa=account_picker("帳戶","op_account");a,b,c,d=st.columns(4)
                with a: sy=st.text_input("標的代號")
                with b: qty=number("期初股數／單位",step=1)
                with c: cost=number("每股含買進成本",step=0.01)
                with d: price=number("期初每股市價",step=0.01)
                if st.form_submit_button("新增期初持股"):
                    def do():
                        s=symbol(sy)
                        if any(p["account"]==aa and p["symbol"]==s for p in m["opening_positions"]):raise ValueError("期初持股已存在，不可重複")
                        return commit(m,"新增期初持股",lambda n:n["opening_positions"].append(dict(account=aa,symbol=s,quantity=str(qty),cost=str(cost),price=str(price))),s)
                    attempt(do,"期初持股已確認")
        r=replay(m)
        st.subheader("由日誌即時計算的持股")
        data([{"帳戶":A[p["account"]],"標的":p["symbol"],"股數／單位":p["quantity"],"平均成本":p["avg_cost"],"市價":p["price"],"市值":p["market_value"],"未實現損益":p["unrealized"]} for p in r["positions"]])
        st.divider()
        st.subheader("行情對帳（手動／CSV）")
        st.caption("填入實際未還原收盤價。分割由投資日誌獨立登記比例，不以跌幅猜測分割。未填日期不顯示虛構估值。")
        with st.form("quote"):
            a,b,c,d=st.columns(4)
            with a: qd=st.date_input("價格日期",TODAY)
            with b: qs=st.text_input("標的代號")
            with c: qp=number("價格(TWD)",step=0.01)
            with d: src=st.text_input("價格來源",value="手動測試")
            if st.form_submit_button("儲存行情"):
                attempt(lambda:upsert(m,"quotes",dict(date=dstr(qd),symbol=symbol(qs),price=str(qp),source=src),["date","symbol"]),"行情已儲存")
        f=st.file_uploader("批次行情 CSV（date,symbol,price,source）",type=["csv"],key="quote_csv")
        st.download_button("下載行情範本","date,symbol,price,source\n2026-12-26,DEMO,119,虛構測試\n",file_name="quote_template.csv")
        if f and st.button("驗證並匯入行情 CSV"):
            def import_quotes():
                if len(f.getvalue())>2_000_000:raise ValueError("CSV 過大")
                rows=list(csv.DictReader(io.StringIO(f.getvalue().decode("utf-8-sig"))))
                if not rows or any(not set(["date","symbol","price","source"])<=r.keys() for r in rows):raise ValueError("CSV 欄位不全")
                existing={(r["date"],r["symbol"]) for r in m["quotes"]};new=[]
                for r in rows:
                    v=dict(date=r["date"],symbol=symbol(r["symbol"]),price=r["price"],source=r["source"]);k=(v["date"],v["symbol"])
                    if k in existing:raise ValueError("日期及標的重複，請使用單筆行情更新")
                    existing.add(k);new.append(v)
                return commit(m,"批次行情匯入",lambda n:n["quotes"].extend(new),len(new))
            attempt(import_quotes,"CSV 行情已匯入")
        data(m["quotes"])
    with tabs[2]:
        ocr_panel("家庭資產","ocr_assets")
        h=household_summary(m)
        st.subheader("銀行、不動產、保單及其他資產")
        st.caption("以家庭實際持有份額的毛額登記。銀行快照是指定日入出金之前的期初餘額；房貸與質押請另在負債頁登記，保單應填未扣保單借款的解約價值（不是身故保額）。券商證券及券商現金不在此重複登記。")
        ids=["new"]+[a["id"] for a in m["assets"]]
        choice=st.selectbox("新增／更新外部資產",ids,format_func=lambda x:"新增資產" if x=="new" else next(a["name"] for a in m["assets"] if a["id"]==x),key="asset_choice")
        old=next((a for a in m["assets"] if a["id"]==choice),{})
        with st.form("asset_"+choice+epoch):
            a,b=st.columns(2)
            with a:
                name=st.text_input("資產名稱",old.get("name",""))
                kind=st.selectbox("資產類型",ASSET_KINDS,index=ASSET_KINDS.index(old.get("kind",ASSET_KINDS[0])))
                val=number("毛額／銀行期初餘額(TWD)",old.get("value",0))
            with b:
                dt=st.date_input("快照基準日期",date.fromisoformat(old["date"]) if old else TODAY)
                src=st.text_input("估值或對帳來源",old.get("source","手動對帳"))
            if st.form_submit_button("儲存資產",type="primary"):
                rec=dict(id=uid() if choice=="new" else choice,name=name,kind=kind,value=str(val),date=dstr(dt),source=src)
                attempt(lambda:save_asset(m,rec),"家庭資產已儲存")
        if old and st.checkbox("確認移除該資產",key="remove_asset_"+choice):
            if st.button("移除資產",key="remove_asset_btn"):attempt(lambda:remove_asset(m,choice),"資產已移除")
        data([{"類型":a["kind"],"名稱":a["name"],"登記毛額／期初餘額":num(a["value"]),"目前計算餘額／毛額":a["marked_value"],"資料日期":a["marked_date"],"來源":a["source"]} for a in h["assets"]])
        st.subheader("銀行非券商資金異動")
        banks={a["id"]:a["name"] for a in m["assets"] if a["kind"] in CASH_KINDS}
        st.caption("銀行日常新增／支出用此表；銀行和券商之間真實轉帳請至投資日誌選擇入金／出金並連動銀行。月結不會再扣一次。")
        if banks:
            with st.form("cash_adjust"):
                a,b=st.columns(2)
                with a:
                    bank=st.selectbox("銀行帳戶",list(banks),format_func=lambda k:banks[k])
                    direction=st.radio("方向",["IN","OUT"],format_func=lambda d:"流入" if d=="IN" else "流出",horizontal=True)
                with b:
                    dt=st.date_input("實際異動日期",TODAY)
                    amount=number("實際異動金額(TWD)")
                source=st.text_input("對帳依據／更正理由（必填）")
                if st.form_submit_button("確認銀行異動"):
                    attempt(lambda:add_cash_adjustment(m,dict(asset_id=bank,date=dstr(dt),direction=direction,amount=str(amount),source=source)),"銀行餘額已更新")
            data([{"日期":a["date"],"銀行":banks.get(a["asset_id"],"—"),"方向":a["direction"],"金額":a["amount"],"依據":a["source"]} for a in m["cash_adjustments"]])
        else:st.info("先建立銀行活存或定存資產。")
    with tabs[3]:

        ocr_panel("貸款／質押","ocr_loan")
        st.subheader("貸款及質押餘額快照")
        choice=st.selectbox("新增／更新",["new"]+[l["id"] for l in m["loans"]],format_func=lambda x:"新增合約" if x=="new" else next(l["name"] for l in m["loans"] if l["id"]==x))
        old=next((l for l in m["loans"] if l["id"]==choice),{})
        kinds=["房貸","信貸","股票質押","保單質押","其他"]
        with st.form("loan_"+choice+epoch):
            a,b=st.columns(2)
            with a: name=st.text_input("貸款名稱",old.get("name",""));kind=st.selectbox("類型",kinds,index=kinds.index(old.get("kind","房貸")));balance=number("最新本金餘額",old.get("balance",0));coll=number("擔保品帳面市值（無則 0）",old.get("collateral",0))
            with b: rate=number("年利率 (%)",old.get("rate",0),step=.01);monthly=number("每月實繳本息",old.get("monthly",0));dt=st.date_input("餘額資料日期",date.fromisoformat(old["date"]) if old.get("date") else TODAY)
            a,b,c=st.columns(3)
            with a: institution=st.text_input("金融機構（選填）",old.get("institution",""))
            with b: maturity=st.text_input("合約到期日 YYYY-MM-DD（未知留空）",old.get("maturity",""))
            with c: source=st.text_input("快照來源",old.get("source","手動核對"))
            if st.form_submit_button("儲存合約快照",type="primary"):
                row=dict(id=uid() if choice=="new" else choice,name=name,kind=kind,balance=str(balance),rate=str(rate),monthly=str(monthly),date=dstr(dt),collateral=str(coll),institution=institution,maturity=maturity,source=source)
                def update_loan():
                    if any(l["id"]!=row["id"] and l["name"].strip()==name.strip() and l["kind"]==kind for l in m["loans"]):
                        raise ValueError("已有同名同類貸款，請更新原合約或以不同名稱區分")
                    return upsert(m,"loans",row,["id"])
                attempt(update_loan,"貸款快照已儲存")
        if old and st.checkbox("確認移除錯誤／已結清的貸款紀錄",key="remove_loan_"+choice):
            if st.button("移除貸款",key="remove_loan_btn"):
                attempt(lambda:commit(m,"移除貸款快照",lambda n:n.update(loans=[l for l in n["loans"] if l["id"]!=choice]),old),"已移除貸款快照")

        metrics([("已登記貸款餘額",money(sum(num(l["balance"]) for l in m["loans"]))),("登記月繳本息",money(sum(num(l["monthly"]) for l in m["loans"])))])
        data([{"貸款":l["name"],"類型":l["kind"],"剩餘本金":l["balance"],"年利率 (%)":l["rate"],"實際月繳":l["monthly"],"資料日期":l["date"],"擔保品參考值":l["collateral"],"金融機構":l.get("institution",""),"到期日":l.get("maturity","")} for l in m["loans"]]);st.caption("此頁不推定契約追繳線，也不判斷質押安全。完整契約追繳規則與壓力測試將於槓桿風控階段開發。")
    with tabs[4]:
        st.subheader("驗證與備份")
        st.success("目前帳本通過庫存、金額、銀行現金與重複 ID 檢查。每次確認操作才正式套用。")
        st.download_button("下載完整 JSON 備份",export_model(m),"wealth_os_v2_demo.json","application/json",key="finance_backup")
        data(m["audit"][-20:][::-1])
    navui.navigate(st,nav.CHECKUP,"下一步：查看家庭財務健檢","nav9a_edit_next",primary=True)
elif page=="投資日誌":
    title("投資日誌","買賣、心情、決策理由與資產變化，共用同一個帳本。")
    scope=st.selectbox("檢視帳戶",["all"]+list(A),format_func=lambda a:"全部券商綜合" if a=="all" else A[a])
    r=replay(m,None if scope=="all" else scope)
    metrics([("含現金投資淨值",money(r["nav"])),("累計實現損益",money(r["realized"])),("估計時間加權報酬",pct(r["twr"])),("最大回撤 MDD",pct(r["mdd"]))])
    st.caption(f"估值點：{r['as_of']}｜累計股息 {money(r['dividends'])}｜累計費稅 {money(r['fees'])}｜整體損益 {money(r['pnl'])}。實際入金／出金另記。")
    if not r["linked"]:st.warning("歷史估值或資本流量不足，TWR/MDD 無法確認完整結果。")
    with st.expander("＋ 新增投資紀錄或資金異動",expanded=False):
        if not A:st.info("請先在編輯財務資料建立帳戶。")
        else:
            labels={"BUY":"買進","SELL":"賣出","WATCH":"觀望","DEPOSIT":"入金","WITHDRAW":"出金","DIVIDEND":"股息入帳","FEE":"其他費用","TRANSFER":"券商間轉帳","SPLIT":"股票分割"}
            kind=st.selectbox("動作",list(labels),format_func=lambda x:labels[x])
            with st.form("journal_"+kind):
                a,b=st.columns(2)
                with a: acct=account_picker("券商帳戶","j_acct_"+kind)
                with b: dt=st.date_input("日期",TODAY)
                row=dict(account=acct,date=dstr(dt),kind=kind,source="手動")
                if kind in ("BUY","SELL","WATCH","SPLIT"):
                    row["symbol"]=st.text_input("標的代號")
                if kind in ("BUY","SELL"):
                    a,b,c,d=st.columns(4)
                    with a: row["quantity"]=str(number("成交股數／單位",step=1))
                    with b: row["price"]=str(number("成交價格(TWD)",step=.01))
                    with c: row["fee"]=str(number("手續費",step=1))
                    with d: row["tax"]=str(number("證交稅",step=1))
                    row["ref"]=st.text_input("成交序號（建議填）")
                    row["funding"]=st.selectbox("資金來源",["自有現金流","既有券商現金","其它"])
                if kind in ("BUY","SELL","WATCH"):
                    a,b=st.columns(2)
                    with a:row["emotion"]=st.selectbox("當下心情",EMOTIONS)
                    with b:row["strategy"]=st.selectbox("交易類型",["定期定額","系統訊號","再平衡","情緒衝動","觀望","其他"])
                    row["reason"]=st.text_area("進出場理由",max_chars=1000)
                    row["review"]=st.text_area("事後檢討",max_chars=1000)
                if kind=="SPLIT":
                    row["ratio"]=str(number("分割後股數／分割前股數",1,step=.1));row["reason"]=st.text_input("公司行動資料來源（必填）")
                if kind in ("DEPOSIT","WITHDRAW","DIVIDEND","FEE","TRANSFER"):
                    row["amount"]=str(number("入出金／股息／費用金額"))
                    if kind=="TRANSFER":row["to"]=account_picker("轉入帳戶","to_account")
                    if kind in ("DEPOSIT","WITHDRAW"):
                        banks={a["id"]:a["name"] for a in m["assets"] if a["kind"]=="銀行活存"}
                        selected_bank=st.selectbox("家庭銀行連動（選填）",["unlinked"]+list(banks),format_func=lambda x:"不連動／外部轉入轉出" if x=="unlinked" else banks[x],key="cash_link_"+kind)
                        row["ref"]=st.text_input("轉帳對帳序號（選填；重複同額時需不同序號）")
                        if selected_bank!="unlinked":
                            row["cash_asset_id"]=selected_bank
                        st.caption("選銀行表示家庭內部轉帳，同一筆金額反向更新銀行餘額；不要另外登記銀行異動。")
                    row["reason"]=st.text_input("備註")
                if st.form_submit_button("確認新增紀錄",type="primary"):
                    if kind=="SPLIT" and not row["reason"].strip():st.error("需填寫分割官方資料來源")
                    else:attempt(lambda:add_event(m,row),"交易／資金異動成功，總帳已重新計算")
    trade_batch_panel()
    st.subheader("歷史淨值、回撤與買賣點")
    chart(r)
    with st.expander("行情完整度｜缺價檢查"):
        missing=[{"日期":v["date"],"缺少收盤價":", ".join(v["missing"])} for v in r["curve"] if v["missing"]]
        st.caption(f"已有 {len(r['curve'])} 個帳本估值日，{len(missing)} 日存在持股缺價。非所有交易日，非即時行情。")
        data(missing)
        st.caption("請到「編輯財務資料 → 持股／行情」補入未還原收盤價 CSV；不得拿成交價或未來價格填補。")
    st.subheader("投資日誌表與行為複盤")
    st.caption("圖表顯示上方所選帳戶全部歷史；下列篩選僅影響明細、統計及匯出。")
    trades=r["trades"]
    a,b,c=st.columns(3)
    with a:
        period=st.selectbox("日期區間",["全部","近 30 日","近 90 日","近 180 日","自訂"])
    with b:
        syms=st.multiselect("標的（空白＝全部）",sorted({t["symbol"] for t in trades}))
    with c:
        actions=st.multiselect("動作（空白＝全部）",["BUY","SELL","WATCH"],format_func=lambda x:{"BUY":"買進","SELL":"賣出","WATCH":"觀望"}[x])
    a,b=st.columns(2)
    with a:
        moods=st.multiselect("心情（空白＝全部）",EMOTIONS+["未填"])
    with b:
        note_filter=st.selectbox("筆記狀態",["全部","未填理由","未填事後檢討","未填心情"])
    if period=="自訂":
        a,b=st.columns(2)
        with a: start=st.date_input("開始",date.fromisoformat(m["opening_date"]),key="journal_start")
        with b: end=st.date_input("結束",TODAY,key="journal_end")
    else:
        end=TODAY
        start=date.fromisoformat(m["opening_date"]) if period=="全部" else TODAY-timedelta(days={"近 30 日":29,"近 90 日":89,"近 180 日":179}[period])
    if start>end:st.warning("開始日期不可晚於結束日期")
    filtered=[t for t in trades if dstr(start)<=t["date"]<=dstr(end) and (not syms or t["symbol"] in syms)
        and (not actions or t["kind"] in actions) and (not moods or (t.get("emotion") or "未填") in moods)
        and (note_filter=="全部" or not t.get({"未填理由":"reason","未填事後檢討":"review","未填心情":"emotion"}[note_filter],"").strip())]
    js=journal_summary(filtered)
    rate="—" if not js["sells"] else f"{js['wins']}/{js['sells']}（{js['wins']/js['sells']:.0%}）"
    metrics([("成交／觀望",f"{js['trades']} / {js['watch']}"),("區間已實現損益",money(js["realized"])),
        ("區間交易費稅",money(js["fees"])),("賣出盈利筆數／總筆數",rate)])
    a,b=st.columns(2)
    with a:
        st.write("心情分布")
        data([{"心情":k,"筆數":v} for k,v in js["emotions"].items()])
    with b:
        st.write("待補決策記錄")
        st.write(f"未填理由 {js['missing_reason']} 筆 · 未填事後檢討 {js['missing_review']} 筆 · 未填心情 {js['missing_emotion']} 筆")
        st.caption("心情由本人紀錄；不是心理診斷、績效預測或真實策略紀律評分。")
    
    entries=[{"日期":t["date"],"帳戶":A[t["account"]],"動作":{"BUY":"買","SELL":"賣","WATCH":"觀望"}[t["kind"]],"標的":t["symbol"],
        "股數":t["quantity"],"價格":t["price"],"金額":t["gross"],"手續費":t["fee"],"稅":t["tax"],"已實現損益":t["pnl"],"已實現ROI%":t["roi"],
        "買後價格變化%":t["price_change"],"心情":t["emotion"],"交易類型":t["strategy"],"資金來源":t["funding"],"理由":t["reason"],"事後檢討":t["review"],"成交序號":t["ref"],"來源":t["source"]} for t in reversed(filtered)]
    data(entries)
    if entries:st.download_button("匯出篩選後投資日誌 CSV",csv_safe(entries),"journal_v2.csv","text/csv")
    with st.expander("資金／交易帳本及事後檢討"):
        data(r["ledger"])
        available=[e for e in m["events"] if scope=="all" or e["account"]==scope]
        if available:
            st.caption("在下方選擇紀錄補填心情、理由與事後檢討。")
            selection=st.selectbox("選擇紀錄",available,format_func=lambda e:f"{e['date']} · {A[e['account']]} · {e['kind']} · {e.get('symbol','')} · {e['id'][:8]}")
            with st.form("journal_note_"+selection["id"]+epoch):
                reason=st.text_area("買賣理由",selection.get("reason",""),max_chars=1000)
                review=st.text_area("事後檢討",selection.get("review",""),max_chars=1000)
                emotion=st.selectbox("心情",EMOTIONS,index=EMOTIONS.index(selection["emotion"]) if selection.get("emotion") in EMOTIONS else 0)
                if st.form_submit_button("儲存事後檢討"):
                    def edit():
                        return commit(m,"更新決策日誌",lambda n:next(e for e in n["events"] if e["id"]==selection["id"]).update(reason=reason,review=review,emotion=emotion),{"before":selection,"id":selection["id"]})
                    attempt(edit,"已更新筆記")
            st.caption("一般錯誤紀錄可刪除並重登；銀行連動紀錄不可直接刪除，請用反向入出金且備註更正理由。")
            confirm=st.checkbox("確認刪除所選紀錄",key="del_"+selection["id"])
            if st.button("刪除並重新驗證帳本",disabled=not confirm,key="del_btn"):
                attempt(lambda:remove_event(m,selection["id"]),"紀錄已刪除，保留稽核軌跡")
elif page=="匯入與備份":
    title("匯入與備份","兩種版本分離，舊版 JSON 不直接覆蓋新帳本。")
    st.subheader("V2 帳本備份與還原")
    f=st.file_uploader("上傳 V2 虛構資料備份",type=["json"],key="restore_v2")
    if f:
        try:
            restored=import_model(f.getvalue())
            st.info(f"已驗證：{len(restored['accounts'])} 個帳戶、{len(restored['events'])} 筆事件。尚未套用。")
            if st.checkbox("確認還原會替換本次工作階段資料",key="restore_ok_"+digest(f.getvalue())[:16]):
                if st.button("還原 V2 帳本",type="primary"):attempt(lambda:restored,"已還原 V2 帳本")
        except (ValueError,KeyError,TypeError,ArithmeticError) as ex:st.error(str(ex))
    st.download_button("下載當前 V2 備份",export_model(m),"wealth_os_v2_demo.json","application/json",key="backup_dl")
    st.divider();st.subheader("加密備份（選配）")
    if available():
        st.caption("使用 AES-GCM 與獨立密語，密語不會寫入帳本；遺忘則無法復原。僅限虛構資料。")
        with st.form("encrypted_create",clear_on_submit=True):
            secret=st.text_input("備份密語（至少 12 字元）",type="password")
            secret2=st.text_input("再次輸入密語",type="password")
            if st.form_submit_button("產生加密備份"):
                try:
                    if secret!=secret2:raise ValueError("兩次密語不一致")
                    st.session_state.wo_encrypted=encrypt_backup(m,secret)
                except ValueError as ex:st.error(str(ex))
        if "wo_encrypted" in st.session_state:st.download_button("下載加密備份",st.session_state.wo_encrypted,"wealth_os_demo.wos","application/octet-stream")
        ef=st.file_uploader("上傳加密備份",type=["wos"],key="backup_enc")
        with st.form("encrypted_restore",clear_on_submit=True):
            pw=st.text_input("解密密語",type="password")
            ok=st.checkbox("確認以加密備份取代完整帳本")
            if st.form_submit_button("解密、驗證並還原",disabled=not ef):
                if ok:attempt(lambda:decrypt_backup(ef.getvalue(),pw),"已驗證並還原加密備份")
                else:st.error("尚未確認還原")
    else:st.info("目前部署未安裝選配 cryptography 元件；明文 JSON 僅限虛構資料。")
    st.divider();st.subheader("原網站備份相容性預覽")
    st.caption("僅上傳脫敏或示範 JSON。舊版持股沒有完整帳戶、期初現金及精確入出金，不能自動轉成正式帳本。")
    old=st.file_uploader("原版 JSON（唯讀）",type=["json"],key="legacy_view")
    if old:
        try:
            p=preview_legacy(old.getvalue());st.success("已辨識原版格式，未寫入新帳本")
            st.write("舊版金額欄位已轉為 TWD（元）供核對：");st.json(p["monthly"])
            st.write("持股明細");data(p["holdings"]);st.write("投資日誌");data(p["journal"]);st.write("貸款原始明細");st.json(p["loans"])
            plan=migration_checklist(old.getvalue())
            st.subheader("遷移試跑清單（0 筆已寫入）")
            data(plan["holding_candidates"]);data(plan["loan_candidates"])
            st.write("原始日誌筆數："+str(plan["journal_count"]))
            for w in plan["warnings"]:st.warning(w)
            st.download_button("匯出遷移核對清單",json.dumps(plan,ensure_ascii=False,indent=2).encode(),"legacy_migration_checklist.json","application/json")
            st.caption("確認帳戶、日期、期初餘額、股數與來源後再另行建帳，不自動猜測或改寫舊版。")
        except (ValueError,KeyError,TypeError,ArithmeticError) as ex:st.error(str(ex))
    st.divider()
    st.subheader("建立全新模擬帳本")
    dt=st.date_input("期初日期",TODAY,key="new_open_date")
    if st.checkbox("我確認清除目前模擬帳本，建立空白帳本",key="blank_ok_"+epoch):
        if st.button("建立空白模擬帳本"):attempt(lambda:base_model(dstr(dt)),"已建立空白模擬帳本")
