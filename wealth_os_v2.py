"""Separate Streamlit entry: streamlit run wealth_os_v2.py.
Pilot only: fictional data, session isolation, no persistent server storage.
"""
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from copy import deepcopy
import json
import csv
import io
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from wealth_os.ledger import (base_model,demo_model,replay,commit,add_account,add_event,upsert,
    remove_event,export_model,import_model,budget_summary,digest,uid,num,symbol,EMOTIONS)
from wealth_os.ocr import SCHEMAS, request_draft, apply_draft, parse_draft
from wealth_os.legacy import preview_legacy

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
@media(max-width:700px){.stApp .block-container{padding:2rem 1rem 3rem}.stApp h1{font-size:1.65rem}}
</style>""",unsafe_allow_html=True)
# Unique namespace independent from legacy app.py. Never read/write local finance_config.json.
if "wo_model" not in st.session_state: st.session_state.wo_model=demo_model()
m=st.session_state.wo_model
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
    st.session_state.wo_model=n;st.session_state.wo_flash=msg;st.rerun()
def attempt(fn,msg):
    try: save(fn(),msg)
    except (ValueError,TypeError,KeyError,ArithmeticError) as ex: st.error(str(ex))
def account_picker(label,key):
    return st.selectbox(label,list(A),format_func=lambda k:A[k],key=key) if A else None
def title(name,sub):
    st.title(name);st.caption(sub)
def metrics(items):
    cols=st.columns(len(items))
    for c,(label,value) in zip(cols,items): c.metric(label,value)
def dstr(d): return d.isoformat()
def number(label,value=0,key=None,step=1000.0):
    return st.number_input(label,min_value=0.0,value=float(value),step=float(step),key=key,format="%.2f")
def data(rows):
    if rows: st.dataframe(frame(rows),hide_index=True,use_container_width=True)
    else: st.caption("目前沒有紀錄。")

with st.sidebar:
    st.markdown('<div class="wo-brand">◆ AI 家庭財富管理中樞<br><small>FAMILY WEALTH OS · V0.1.0</small></div>',unsafe_allow_html=True)
    st.markdown("---")
    st.caption("財務管理")
    page=st.radio("選擇頁面",["家庭財富總覽","編輯財務資料","投資日誌","匯入與備份"],label_visibility="collapsed")
    st.markdown("---")
    st.markdown('<div class="wo-status">◈ 試用環境｜僅使用虛構資料</div>',unsafe_allow_html=True)
    st.caption("新入口獨立於原網站。此工作階段未連接雲端總帳，離開前請下載備份。")
    st.download_button("下載 V2 JSON 備份",export_model(m),file_name="wealth_os_v2_demo.json",mime="application/json",use_container_width=True)
    st.caption("備份未加密，請勿上傳真實資料。")
    if st.checkbox("確認清除本次工作階段",key="reset_accept"):
        if st.button("重新載入示範資料",use_container_width=True): 
            st.session_state.pop("wo_draft",None);save(demo_model(),"已重新載入虛構示範資料")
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
        api_key=st.text_input("Gemini API Key（本次工作階段）",type="password",key=key+"_api")
        if st.button("開始辨識",key=key+"_run",disabled=not(f and consent and api_key)):
            raw=f.getvalue();sha=digest(raw)
            if any(d["sha256"]==sha for d in m["documents"]):st.warning("相同截圖已確認入帳。")
            else:
                try:
                    with st.spinner("辨識文件…"):
                        rows=request_draft(raw,f.type,kind,api_key)
                    st.session_state.wo_draft={"kind":kind,"sha":sha,"rows":rows,"account":account}
                    st.session_state.pop(key+"_draft_text",None);st.session_state.pop(key+"_confirm",None)
                except Exception as ex:
                    st.error("辨識失敗，請檢查 API 設定、圖片格式及供應商服務；未寫入任何資料。")
        draft=st.session_state.get("wo_draft")
        if draft and draft["kind"]==kind and draft["account"]==account:
            st.info("待確認草稿：來源圖片雜湊 "+draft["sha"][:12]+"…。模型辨識結果不是已驗證資料。")
            corrected=st.text_area("逐欄核對並修正 JSON（null 必須補上）",json.dumps(draft["rows"],ensure_ascii=False,indent=2),height=200,key=key+"_draft_text")
            check=st.checkbox("已核對日期、帳戶、股數／單位、金額與成交狀態",key=key+"_confirm")
            if st.button("確認入帳",type="primary",key=key+"_apply",disabled=not check):
                try:
                    rows=parse_draft(corrected,kind)
                    new=apply_draft(m,kind,rows,draft["sha"],account)
                    st.session_state.pop("wo_draft",None)
                    # widgets must be reset on a following rerun, not mutated after instantiation
                    save(new,"截圖資料已確認寫入本次帳本")
                except (ValueError,TypeError,KeyError,ArithmeticError) as ex: st.error(str(ex))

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

if page=="家庭財富總覽":
    title("家庭財富總覽","Phase 1.1｜投資帳戶與月度資金基礎")
    r=replay(m)
    metrics([("投資帳戶總淨值",money(r["nav"])),("帳戶現金",money(r["cash"])),("累計已實現損益",money(r["realized"])),("時間加權報酬（估計）",pct(r["twr"]))])
    st.caption(f"投資歷史估值點：{r['as_of']}｜非即時行情、不是完整家庭淨資產")
    if r["missing"]:st.warning("估值不完整，缺少："+", ".join(r["missing"]))
    left,right=st.columns([1.3,1])
    with left:
        with st.container(border=True):
            st.subheader("券商帳戶")
            rows=[]
            for aid,name in A.items():
                a=replay(m,aid);rows.append({"帳戶":name,"現金(TWD)":a["cash"],"帳戶淨值(TWD)":a["nav"],"已實現損益(TWD)":a["realized"]})
            data(rows)
    with right:
        with st.container(border=True):
            st.subheader("家庭收支")
            if m["budgets"]:
                b=max(m["budgets"],key=lambda x:x["month"]);s=budget_summary(b)
                st.caption(b["month"]+" 月預算（非實際銀行對帳）")
                metrics([("規劃總收入",money(s["income"])),("預留後餘裕",money(s["remaining"]))])
                st.write("儲蓄率（預算）",pct(s["savings_rate"]))
            else:st.info("尚未輸入每月收支。")
    st.subheader("券商資產淨值、回撤與交易")
    chart(r)

elif page=="編輯財務資料":
    title("編輯財務資料","所有金額以 TWD（元）、股數以股／基金單位計；目前不支援外幣。")
    tabs=st.tabs(["01 每月收支","02 帳戶與持股","03 貸款與質押","04 套用與備份"])
    with tabs[0]:
        ocr_panel("每月收支","ocr_budget")
        st.subheader("每月收支預算")
        mo=st.date_input("選擇月份",TODAY,key="budget_date").strftime("%Y-%m")
        old=next((b for b in m["budgets"] if b["month"]==mo),{})
        with st.form("budget_"+mo):
            c1,c2=st.columns(2)
            with c1:
                salary=number("月薪／主動收入",old.get("salary",0));rent=number("淨租金收入",old.get("rent",0));otherincome=number("其他收入",old.get("other_income",0))
            with c2:
                living=number("生活固定與變動支出",old.get("living",0));other=number("其他實際支出",old.get("other_expense",0));debt=number("每月債務本息",old.get("debt_service",0));reserve=number("年度大額支出預留",old.get("annual_reserve",0))
            if st.form_submit_button("儲存本月預算",type="primary"):
                row=dict(month=mo,salary=str(salary),rent=str(rent),other_income=str(otherincome),living=str(living),other_expense=str(other),debt_service=str(debt),annual_reserve=str(reserve))
                attempt(lambda:upsert(m,"budgets",row,["month"]),"月度規劃已儲存")
        data([dict(月份=b["month"],**{k:v for k,v in budget_summary(b).items()}) for b in m["budgets"]])
        st.caption("年度預留不是實際支出；債務本息先手動填入，不會重複自動扣除。")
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
        ocr_panel("貸款／質押","ocr_loan")
        st.subheader("貸款及質押餘額快照")
        choice=st.selectbox("新增／更新",["new"]+[l["id"] for l in m["loans"]],format_func=lambda x:"新增合約" if x=="new" else next(l["name"] for l in m["loans"] if l["id"]==x))
        old=next((l for l in m["loans"] if l["id"]==choice),{})
        kinds=["房貸","信貸","股票質押","保單質押","其他"]
        with st.form("loan_"+choice):
            a,b=st.columns(2)
            with a: name=st.text_input("貸款名稱",old.get("name",""));kind=st.selectbox("類型",kinds,index=kinds.index(old.get("kind","房貸")));balance=number("最新本金餘額",old.get("balance",0));coll=number("擔保品帳面市值（無則 0）",old.get("collateral",0))
            with b: rate=number("年利率 (%)",old.get("rate",0),step=.01);monthly=number("每月實繳本息",old.get("monthly",0));dt=st.date_input("餘額資料日期",date.fromisoformat(old["date"]) if old.get("date") else TODAY)
            if st.form_submit_button("儲存合約快照",type="primary"):
                row=dict(id=uid() if choice=="new" else choice,name=name,kind=kind,balance=str(balance),rate=str(rate),monthly=str(monthly),date=dstr(dt),collateral=str(coll))
                attempt(lambda:upsert(m,"loans",row,["id"]),"貸款快照已儲存")
        metrics([("已登記貸款餘額",money(sum(num(l["balance"]) for l in m["loans"]))),("登記月繳本息",money(sum(num(l["monthly"]) for l in m["loans"])))])
        data(m["loans"]);st.caption("此頁不推定契約追繳線，也不判斷質押安全。完整合約風險模型將在 Phase 2 加入。")
    with tabs[3]:
        st.subheader("驗證與備份")
        st.success("目前帳本通過庫存、金額、現金與重複 ID 檢查。每次確認操作已直接套用本工作階段。")
        st.download_button("下載完整 JSON 備份",export_model(m),"wealth_os_v2_demo.json","application/json",key="finance_backup")
        data(m["audit"][-20:][::-1])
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
                    row["reason"]=st.text_input("備註")
                if st.form_submit_button("確認新增紀錄",type="primary"):
                    if kind=="SPLIT" and not row["reason"].strip():st.error("需填寫分割官方資料來源")
                    else:attempt(lambda:add_event(m,row),"交易／資金異動成功，總帳已重新計算")
    ocr_panel("交易","ocr_trade")
    chart(r)
    st.subheader("投資日誌表")
    entries=[{"日期":t["date"],"帳戶":A[t["account"]],"動作":{"BUY":"買","SELL":"賣","WATCH":"觀望"}[t["kind"]],"標的":t["symbol"],
        "股數":t["quantity"],"價格":t["price"],"金額":t["gross"],"手續費":t["fee"],"稅":t["tax"],"已實現損益":t["pnl"],"已實現ROI%":t["roi"],
        "買後價格變化%":t["price_change"],"心情":t["emotion"],"交易類型":t["strategy"],"資金來源":t["funding"],"理由":t["reason"],"事後檢討":t["review"],"成交序號":t["ref"]} for t in reversed(r["trades"])]
    data(entries)
    if entries:st.download_button("匯出投資日誌 CSV",csv_safe(entries),"journal_v2.csv","text/csv")
    with st.expander("資金／交易帳本及事後檢討"):
        data(r["ledger"])
        available=[e for e in m["events"] if scope=="all" or e["account"]==scope]
        if available:
            selection=st.selectbox("選擇紀錄",available,format_func=lambda e:f"{e['date']} · {A[e['account']]} · {e['kind']} · {e.get('symbol','')} · {e['id'][:8]}")
            with st.form("journal_note_"+selection["id"]):
                reason=st.text_area("買賣理由",selection.get("reason",""),max_chars=1000)
                review=st.text_area("事後檢討",selection.get("review",""),max_chars=1000)
                emotion=st.selectbox("心情",EMOTIONS,index=EMOTIONS.index(selection["emotion"]) if selection.get("emotion") in EMOTIONS else 0)
                if st.form_submit_button("儲存事後檢討"):
                    def edit():
                        return commit(m,"更新決策日誌",lambda n:next(e for e in n["events"] if e["id"]==selection["id"]).update(reason=reason,review=review,emotion=emotion),{"before":selection,"id":selection["id"]})
                    attempt(edit,"已更新筆記")
            st.caption("如金額輸入錯誤，先刪除錯誤紀錄再重新登記；若破壞後續現金或庫存不允許刪除。")
            confirm=st.checkbox("確認刪除所選紀錄",key="del_"+selection["id"])
            if st.button("刪除並重新驗證帳本",disabled=not confirm,key="del_btn"):
                attempt(lambda:remove_event(m,selection["id"]),"紀錄已刪除，保留稽核軌跡")
else:
    title("匯入與備份","兩種版本分離，舊版 JSON 不直接覆蓋新帳本。")
    st.subheader("V2 帳本備份與還原")
    f=st.file_uploader("上傳 V2 虛構資料備份",type=["json"],key="restore_v2")
    if f:
        try:
            restored=import_model(f.getvalue())
            st.info(f"已驗證：{len(restored['accounts'])} 個帳戶、{len(restored['events'])} 筆事件。尚未套用。")
            if st.checkbox("確認還原會替換本次工作階段資料",key="restore_ok"):
                if st.button("還原 V2 帳本",type="primary"):save(restored,"已還原 V2 帳本")
        except (ValueError,KeyError,TypeError,ArithmeticError) as ex:st.error(str(ex))
    st.download_button("下載當前 V2 備份",export_model(m),"wealth_os_v2_demo.json","application/json",key="backup_dl")
    st.divider();st.subheader("原網站備份相容性預覽")
    st.caption("僅上傳脫敏或示範 JSON。舊版持股沒有完整帳戶、期初現金及精確入出金，不能自動轉成正式帳本。")
    old=st.file_uploader("原版 JSON（唯讀）",type=["json"],key="legacy_view")
    if old:
        try:
            p=preview_legacy(old.getvalue());st.success("已辨識原版格式，未寫入新帳本")
            st.write("舊版金額欄位已轉為 TWD（元）供核對：");st.json(p["monthly"])
            st.write("持股明細");data(p["holdings"]);st.write("投資日誌");data(p["journal"]);st.write("貸款原始明細");st.json(p["loans"])
            st.warning("下一版會建立可驗證遷移流程；此版請先用示範資料測試，勿直接匯入或重建真實財務。")
        except (ValueError,KeyError,TypeError,ArithmeticError) as ex:st.error(str(ex))
    st.divider()
    st.subheader("建立全新模擬帳本")
    dt=st.date_input("期初日期",TODAY,key="new_open_date")
    if st.checkbox("我確認清除目前模擬帳本，建立空白帳本",key="blank_ok"):
        if st.button("建立空白模擬帳本"):save(base_model(dstr(dt)),"已建立空白模擬帳本")
