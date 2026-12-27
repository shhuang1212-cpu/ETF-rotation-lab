"""Fictional retirement planning cockpit; no financial execution."""
from copy import deepcopy
import streamlit as st
import plotly.graph_objects as go
from .cashflow_ui import money,pct,table,chart
from .decision import decision_snapshot
from .insurance import snapshot as insurance_snapshot
from .retirement import (demo,save,remove,validate,projection,linked_capital,returns,run,buckets,
                         labor_insurance,PATHS,FIELDS,LABELS,spending_at,income_at)

def _mc_pct(x):return "未滿30年" if x is None else f"{x*100:.2f}%"

def _money_input(label,p,k,scope):
    lo,hi=FIELDS[k]
    return st.number_input(label,min_value=float(lo),max_value=float(hi),value=float(p[k]),step=1000.,format="%.0f",key="ret_input_"+scope+k)
def _rate(label,p,k,scope):
    lo,hi=FIELDS[k]
    return st.number_input(label,min_value=float(lo),max_value=float(hi),value=float(p[k]),step=.1,format="%.2f",key="ret_input_"+scope+k)
def _age(label,p,k,scope,lo=18,hi=110):
    return st.number_input(label,min_value=lo,max_value=hi,value=int(p[k]),step=1,key="ret_input_"+scope+k)
def _settings(p,sandbox,linked,k):
    z=deepcopy(p)
    with st.form("ret_plan_form_"+k):
        st.subheader("退休年齡與生活費")
        cols=st.columns(3)
        for col,key,label in zip(cols,("current_age","retire_age","end_age"),("目前年齡（情境）","計畫退休年齡","模擬至年齡（含當年）")):
            with col:z[key]=_age(label,p,key,k,18,100 if key=="current_age" else 109 if key=="retire_age" else 110)
        c,d=st.columns(2)
        with c:
            if sandbox:z["start_assets"]=_money_input("目前可投資資產（已扣債務及另存專款）",p,"start_assets",k)
            else:st.metric("帳本假設可投入本金",money(linked))
            z["annual_contribution"]=_money_input("退休前年投入（現值、所有專款及支出後）",p,"annual_contribution",k)
            z["monthly_spend"]=_money_input("退休初期月生活費（含保費及日常稅費）",p,"monthly_spend",k)
        with d:
            z["essential_monthly"]=_money_input("其中必要月生活費（不可縮減）",p,"essential_monthly",k)
            z["care_monthly"]=_money_input("晚期新增月醫療／照護費",p,"care_monthly",k)
            z["terminal_floor"]=_money_input("期末醫療長照／傳承保留底線",p,"terminal_floor",k)
        st.caption("所有金額為規劃日購買力。期末底線不是已隔離專款；若需真正專款，帳本先登記並扣除。本模型不推估未來法定稅費，請納入生活費或收入的淨額。")
        c,d=st.columns(2)
        with c:
            z["slow_age"]=_age("Slow-Go 開始年齡",p,"slow_age",k)
            z["slow_pct"]=_rate("Slow-Go 保留原可調整支出 (%)",p,"slow_pct",k)
        with d:
            z["late_age"]=_age("No-Go 開始年齡",p,"late_age",k)
            z["late_pct"]=_rate("No-Go 保留原可調整支出 (%)",p,"late_pct",k)
        st.caption("Go-Go / Slow-Go / No-Go 僅調整可變動生活費；必要支出不下降，No-Go 起另外加醫療長照。")
        st.subheader("分齡退休收入與勞退")
        st.caption("年齡均以同一情境參考人，尚不支援家庭成員異齡的年金資格。只在退休開始後及指定年齡區間內計入；退休前其他收入由「年投入」反映。淨月收入基準為規劃日購買力；0%通膨連動代表未來名目給付固定，100%代表跟隨物價。")
        for q in z["sources"]:
            st.markdown("**"+LABELS[q["kind"]]+"**")
            cols=st.columns(4)
            with cols[0]:q["monthly"]=st.number_input("基準淨月收入",0.,1e9,float(q["monthly"]),step=1000.,format="%.0f",key="ret_source_amount_"+k+q["kind"])
            with cols[1]:q["start"]=st.number_input("起領年齡",18,110,int(q["start"]),key="ret_source_begin_"+k+q["kind"])
            with cols[2]:q["end"]=st.number_input("最後領取年齡",18,110,int(q["end"]),key="ret_source_end_"+k+q["kind"])
            with cols[3]:q["cpi_pct"]=st.number_input("通膨連動比例 (%)",0.,100.,float(q["cpi_pct"]),step=10.,key="ret_source_cpi_"+k+q["kind"])
        c,d=st.columns(2)
        with c:z["lump_amount"]=_money_input("勞退一次退休金（與月退休金二擇一）",p,"lump_amount",k)
        with d:z["lump_age"]=_age("一次退休金入帳年齡",p,"lump_age",k)
        st.caption("出租收入需為假設已清償負債後之稅後營運淨流；非物業價值，未自動沿用租金。勞退若以一次金輸入，該專戶不能再計入月退休金或初始資產。勞保與勞退為不同制度。")
        st.subheader("投資假設與安全條件")
        cols=st.columns(3)
        for col,key,label in zip(cols,("inflation","real_growth","withdraw_rate"),("年通膨率 (%)","確定性試算實質複合報酬 (%)","提領參考率 (%)")):
            with col:z[key]=_rate(label,p,key,k)
        cols=st.columns(3)
        for col,key,label in zip(cols,("cash_pct","bond_pct","survival_goal"),("現金權重 (%)","短債權重 (%)","模型足額率目標 (%)")):
            with col:z[key]=_rate(label,p,key,k)
        cols=st.columns(2)
        with cols[0]:
            z["cash_years"]=_rate("現金桶目標年數",p,"cash_years",k)
            z["equity_mean"]=_rate("核心成長資產預期名目總報酬 (%)",p,"equity_mean",k)
            z["bond_mean"]=_rate("短債預期名目總報酬 (%)",p,"bond_mean",k)
            z["cash_mean"]=_rate("現金年名目報酬 (%)",p,"cash_mean",k)
        with cols[1]:
            z["bond_years"]=_rate("短債桶目標年數",p,"bond_years",k)
            z["equity_vol"]=_rate("成長資產年波動率 (%)",p,"equity_vol",k)
            z["bond_vol"]=_rate("短債年波動率 (%)",p,"bond_vol",k)
            z["correlation"]=_rate("股債常態對數衝擊相關係數",p,"correlation",k)
        st.caption("名目報酬應扣入假設年度費用與投資稅負拖累，已含股息／債息再投資；不另加配息。不是預測市場或保證報酬。獨立的確定性實質複合報酬假設只供自由門檻／Coast 試算。")
        z["confirmed"]=st.checkbox("已人工核對虛構退休假設、資金可變現性、負債清償後收支及年金不重複計入",value=p["confirmed"],key="ret_confirm_"+k)
        submitted=st.form_submit_button("重新試算（不寫帳本）" if sandbox else "儲存退休規劃與重算",type="primary")
    return z,submitted

def retirement_page(m,today,epoch,attempt,metrics):
    st.title("退休現金流與財富自由")
    st.caption("Phase 2.6｜Coast FI・退休年齡・蒙地卡羅・動態提領與三桶金")
    st.warning("虛構資料封測。不得輸入真實個資、保單、年金或帳戶資料。所有數值均為假設情境，不是退休核准、保證報酬或交易指示。")
    mode=st.radio("檢視資料",["虛構退休沙盒","連動帳本（封測）"],horizontal=True,key="ret_mode")
    sandbox=mode=="虛構退休沙盒"
    k="sandbox_"+epoch if sandbox else "linked_"+epoch
    s=decision_snapshot(m,today) if not sandbox else None
    stored=m.get("retirement_plan") if not sandbox else None
    p=st.session_state.get("retirement_sandbox",demo(today)) if sandbox else (stored or demo(today))
    capital=p["start_assets"] if sandbox else s["retirement"]["capital"]
    if sandbox:st.caption("獨立示範本金與假設；試算不會改動家庭帳本。")
    else:
        st.caption(s["retirement"]["note"]+"｜不含自住房、出租物業市價、保單解約價；不把擔保品或配息重複加總。")
        if stored is None:st.info("尚未建立退休規劃。以下參數是範例，必須手動核對後儲存；未儲存不顯示連動預測。")
        elif not s["retirement"]["verified"]:st.info("退休規劃／整戶資料尚待核對，或已過期。僅顯示情境。")
        else:st.info("已標記人工核對（仍僅為虛構有限模型）")
        with st.expander("帳本參考值（不自動帶入未來收入或費用）"):
            flow=s["flow"];ins=insurance_snapshot(m,today);tax=s["tax"]["selected"]
            metrics([("未扣全部登記負債的金融毛額",money(s["household"]["financial_gross"])),("登記負債本金",money(s["household"]["registered_debt"])),
                     ("本月保守預留後餘裕",money(None if flow is None else flow["remaining"]-s["funding_gap"])),("已知年度保費",money(ins["annual_known_premium"] if ins["eligible"] else None))])
            metrics([("現行預算淨租金",money(s["rent"])),("年度稅務估計補退（非未來稅額）",money(None if tax is None else tax["balance"])),("目前防禦池生活護城河（月）","待確認" if s["runway"] is None else f"{s['runway']:.1f}")])
            st.caption("退休可投入本金 = 經核對現金資格之現金減既有保留＋已估值券商證券減非現金專款－所有登記負債。若清償不足、估值過期或專款不符則不試算。尚未計入出售稅費或違約金；並不代表實際可以清償。")
            if flow is not None and float(flow["remaining"]-s["funding_gap"])*12<float(p["annual_contribution"]):
                st.warning("規劃年投入高於目前月份預留後餘裕的年化值；須核對未來收入和專款。")
    with st.expander("設定退休參數、年金及三桶金",expanded=not sandbox and stored is None):
        z,submitted=_settings(p,sandbox,capital,k)
        if submitted:
            try:
                z["as_of"]=today;validate(z)
                if sandbox:st.session_state["retirement_sandbox"]=z;st.rerun()
                else:attempt(lambda:save(m,z,today),"已儲存虛構退休規劃，未改動任何資產、負債或專款；整戶盤點需重新核對")
            except (ValueError,TypeError,ArithmeticError) as ex:st.error(str(ex))
    if not sandbox and stored:
        with st.expander("移除退休情境"):
            if st.checkbox("確認僅移除退休規劃，不刪除任何帳本紀錄",key="ret_remove_check"):
                if st.button("移除退休規劃",key="ret_remove"):attempt(lambda:remove(m),"已移除退休情境")
    if capital is None or (not sandbox and stored is None):
        metrics([(x,"待確認") for x in ("預估自由年份","Coast FI 缺口","首年每月提領需求","30年支出足額率")])
        st.info("請先建立情境，或到總覽／帳本確認估值、專款及可動用資產。可切回沙盒查看完整模擬。")
        pension_panel(k)
        return
    q=projection(p,capital);age=p["retire_age"];horizon=p["end_age"]-age+1
    shock_choices=["退休第1年"]+(["退休第2年","連續前2年"] if horizon>=2 else [])
    choice=st.selectbox("報酬順序風險｜指定股災年（核心成長資產名目 -35%）",shock_choices,key="ret_shock_"+k)
    shock=(1,) if choice==shock_choices[0] else (2,) if choice=="退休第2年" else (1,2)
    # Same draw matrix for each of the three alternatives; no process-wide cache.
    draws=returns(p,PATHS);dyn=run(p,capital,draws,dynamic=True);fixed=run(p,capital,draws,dynamic=False);stress=run(p,capital,draws,dynamic=True,shock_years=shock)
    goal=float(p["survival_goal"])/100
    status="🟢 模型內全期足額與期末底線達標" if dyn["floor_success"]>=goal else "🟡 模型內仍有長期資金風險" if dyn["survival"]>=goal else "🔴 全期支出足額率低於自訂目標"
    st.info(("⚪ 帳本待核對｜" if not sandbox and not s["retirement"]["verified"] else "")+q["status"]+"｜"+status+"｜依情境假設，不是實際退休安全認證")
    metrics([("條件式預估自由年份","期限內未達" if q["freedom_year"] is None else f'{q["freedom_year"]}年／{q["freedom_age"]}歲'),
             ("Coast FI 尚需本金",money(q["coast_gap"])),
             ("退休首年每月組合提領需求",money(q["first_gap"]/12)),
             ("動態護欄30年支出足額率",_mc_pct(dyn["survival30"]))])
    st.caption(f"目前購買力基準 {p['as_of']}｜計畫 {age} 歲退休，模擬至 {p['end_age']} 歲當年末（退休 {horizon} 年）。預估自由年按持續累積至各年齡的確定性假設，不是達標承諾。")
    tabs=st.tabs(["自由進度與分齡現金流","蒙地卡羅與股災壓測","動態護欄與三桶金","勞保／勞退與核對"])
    with tabs[0]:
        l,rr=st.columns([1.15,1])
        with l:
            st.subheader("自由座標｜資產與門檻")
            metrics([("計畫退休時預估本金",money(q["projected"])),("退休規劃門檻",money(q["target"])),("退休年資金缺口",money(q["gap"])),("首年收入＋參考提領覆蓋",pct(q["initial_coverage"]))])
            f=go.Figure()
            rows=q["timeline"];f.add_scatter(x=[x["age"] for x in rows],y=[x["capital"] for x in rows],name="若持續累積至該歲",line=dict(color="#7dc3d5"))
            f.add_scatter(x=[x["age"] for x in rows],y=[x["target"] for x in rows],name="該歲退休門檻",line=dict(color="#d0af72",dash="dash"))
            f.add_vline(x=age,line_dash="dot",line_color="#aaa")
            f.update_xaxes(title="年齡");f.update_yaxes(title="現值 TWD");chart(f)
            st.caption("曲線為逐年假設延後退休繼續投入的反事實比較，不是退休後資產曲線。")
            metrics([("首年參考率門檻（含期末保留）",money(q["rate_target"])),("逐年支出收入現值需求（含期末底線）",money(q["pv"])),("目前 Coast FI 門檻",money(q["coast_target"])),("不再投入之退休預估本金",money(q["coast_projected"]))])
            st.caption("門檻取兩者較大值；首年參考率只扣已起領且至期末的固定收入，不扣暫時工作收入；逐年現值另計年金延後、支出階段與一次金。Coast 不再投入，假設僅既有資產複利及明確一次金。")
        with rr:
            st.subheader("退休現金流｜年度基準")
            ages=list(range(age,p["end_age"]+1));sources=[income_at(p,x) for x in ages]
            f=go.Figure()
            colors=["#6fa3bb","#9caf92","#9b93c5","#d4ac73","#7e899a"]
            for j,(kind,label) in enumerate(LABELS.items()):f.add_bar(x=ages,y=[s[kind] for s in sources],name=label,marker_color=colors[j])
            spend=[sum(spending_at(p,x)) for x in ages]
            f.add_bar(x=ages,y=[max(0,v-sum(s.values())) for v,s in zip(spend,sources)],name="基準組合提領需求",marker_color="#c2cbd5")
            f.add_scatter(x=ages,y=spend,name="基準總支出",line=dict(color="#f2d29d",width=2))
            f.update_layout(barmode="stack");f.update_yaxes(title="每年實質 TWD");f.update_xaxes(title="年齡");chart(f,390)
            st.caption("收入按已指定起訖年齡；若收入高於支出，堆疊會高於支出線，餘額假設可留存。一次金獨立計入資產，非每年收入。")
            table([{"年齡":a,"生活階段":"No-Go" if a>=p["late_age"] else "Slow-Go" if a>=p["slow_age"] else "Go-Go","基準年支出":money(v),"固定及工作淨收入":money(sum(s.values())),"組合需提領":money(max(0,v-sum(s.values())))} for a,v,s in zip(ages,spend,sources)])
    with tabs[1]:
        st.subheader("10,000 路徑｜實質資產百分位")
        f=go.Figure()
        rows=dyn["rows"];x=[t["age"] for t in rows]
        f.add_scatter(x=x,y=[t["p10"] for t in rows],line=dict(width=0),showlegend=False,name="P10")
        f.add_scatter(x=x,y=[t["p90"] for t in rows],line=dict(width=0),fill="tonexty",fillcolor="rgba(118,168,195,.22)",name="P10–P90")
        for z,label,col,dash in ((dyn,"動態提領 P50","#80c9ca","solid"),(fixed,"固定基準 P50","#dab574","dot"),(stress,"股災＋動態 P50","#cf9aac","dash")):
            f.add_scatter(x=x,y=[t["p50"] for t in z["rows"]],name=label,line=dict(color=col,dash=dash))
        f.add_hline(y=float(p["terminal_floor"]),line_dash="dot",line_color="#adb3c0")
        f.add_vline(x=age,line_dash="dot",line_color="#aaa")
        f.update_xaxes(title="年齡（年末）");f.update_yaxes(title="實質 TWD");chart(f,420)
        st.caption("陰影為隨機路徑橫斷面第10至90百分位，不是信賴區間；包含已不足的路徑。水平線為期末保留參考，不代表中途已鎖定。")
        table([{"模式":label,"30年足額":_mc_pct(z["survival30"]),"全期足額":_mc_pct(z["survival"]),"必要支出足額":_mc_pct(z["essential"]),"全期足額且期末保留":_mc_pct(z["floor_success"]),"期末P10":money(z["terminal"][0]),"期末P50":money(z["terminal"][1]),"期末P90":money(z["terminal"][2]),"曾調低基準支出":_mc_pct(z["cut_ever"]),"累計實付支出P50":money(z["median_spending"])} for label,z in (("固定基準支出",fixed),("動態護欄",dyn),("股災＋動態",stress))])
        st.caption("足額＝每年支付該模式當年的目標支出；曾缺款即記為失敗，後續收入不抹除。護欄可以減少非必要支出，因此不能只比較足額率；也要比較累計花費與曾縮減比例。30年不足時不外推。")
        st.caption("報酬為獨立年度對數常態情境，固定通膨，現金固定利率；股債以對數衝擊相關設定。三組共享相同亂數種子，股災將指定退休年度成長資產名目報酬替換為 -35%，非整戶跌35%。未納入肥尾、長期制度變化、信用違約、槓桿路徑、匯率、逐筆交易稅或長照不確定性。")
    with tabs[2]:
        l,rr=st.columns(2)
        with l:
            st.subheader("提領護欄｜家庭優先保住必要支出")
            rate=float(p["withdraw_rate"])/100
            metrics([("參考提領率",pct(rate)),("繁榮護欄（低20%）",pct(rate*.8)),("保全護欄（高20%）",pct(rate*1.2)),("曾低於基準支出之路徑",pct(dyn["cut_ever"]))])
            st.write("高於上界：削減組合提領需求10%；低於下界且有提領需求：增加10%，可調整支出上限為當期基準的150%。上年組合實質報酬為負且提領率過高時，先凍結可調整支出的名目加幅。必要生活與晚期照護不能被護欄削減。")
            ages=[x["age"] for x in rows if x["retired"]]
            f=go.Figure()
            f.add_scatter(x=ages,y=[x["cut"]*100 for x in rows if x["retired"]],name="低於階段基準支出",line=dict(color="#cfaa75"))
            f.add_scatter(x=ages,y=[x["boost"]*100 for x in rows if x["retired"]],name="高於階段基準支出",line=dict(color="#85c4c9"))
            f.update_yaxes(title="路徑比例 (%)",range=[0,100]);chart(f)
            st.caption("改良版 Guyton–Klinger：使用自訂參考率、收入沖抵後缺口與必要支出底線，保全檢查持續至期末；不等同原研究完整規則或其驗證結果。")
        with rr:
            st.subheader("三桶金｜退休起點配置與壓力")
            b=buckets(p,q["projected"]);years=b["buffer_years"]
            metrics([("第一桶 現金",money(b["cash"])),("第二桶 短債",money(b["bond"])),("第三桶 成長資產",money(b["equity"])),("前兩桶／首年需求","無首年提領需求" if years is None else f"{years:.1f} 年")])
            table([{"桶金":"現金","假設餘額":money(b["cash"]),"目標":money(b["cash_target"]),"差額":money(b["cash_gap"])},{"桶金":"短債","假設餘額":money(b["bond"]),"目標":money(b["bond_target"]),"差額":money(b["bond_gap"])}])
            metrics([("成長資產跌35%後組合",money(b["after"])),("壓力後基準年提領率",pct(b["after_rate"]))])
            if b["cash_gap"]>0 or b["bond_gap"]>0:st.warning("前兩桶至少一桶未達自訂水位；可比較不同配置、支出及退休年齡，不做自動調倉。")
            else:st.info("退休起點的兩個水位達到示範目標；不代表未來可連續支撐相同年數。")
            st.caption("每年先用現金、其次短債、最後成長資產；成長資產實質正報酬年末才從其補至次年現金／短債目標。不預設某檔 ETF 為無風險。期末資產不和三桶重複加總。")
            f=go.Figure()
            for col,label,color in (("cash","現金","#9ebbd2"),("bond","短債","#c5ad83"),("equity","成長","#9997c8")):
                f.add_scatter(x=[x["age"] for x in rows if x["retired"]],y=[x[col] for x in rows if x["retired"]],name=label,line=dict(color=color))
            f.update_yaxes(title="各桶年末餘額中位數 TWD");chart(f)
            st.caption("各桶為各自路徑中位數，不可相加視為同一路徑組合中位數。")
    with tabs[3]:
        pension_panel(k)
        st.subheader("退休安全核對")
        st.write("• 年金起領前的收入銜接與晚期照護支出。")
        st.write("• 退職、勞保、勞退、租金淨收入及實際稅負是否已人工核對。")
        st.write("• 假設資產可變現且先清償負債；是否已保留教育、修繕、保費與稅費專款。")
        st.write("• 比較全期足額、必要支出、期末底線及最差序列，不能只以30年成功率認定可退休。")
        st.caption("此版不執行提領、借貸、年金申請、資金轉移、LINE推播或AI決策。")

def pension_panel(k):
    st.subheader("勞保老年年金｜一般情境估算")
    c,d=st.columns(2)
    with c:
        sal=st.number_input("假設最高60個月平均月投保薪資",1.,1000000.,45000.,step=1000.,key="ret_labor_sal_"+k)
        years=st.number_input("假設請領時已確認投保年資",15.,80.,30.,step=.5,key="ret_labor_years_"+k)
    with d:
        normal=st.number_input("依出生年次已核對法定請領年齡",60,65,65,key="ret_labor_normal_"+k)
        claim=st.number_input("假設請領年齡",55,110,65,key="ret_labor_claim_"+k)
    try:
        q=labor_insurance(sal,years,normal,claim);st.metric("每月名目年金估計（稅費前）",money(q["monthly"]))
        st.caption("兩式擇優：平均月投保薪資 × 年資 × 0.775% + 3,000，或 × 1.55%。每提前／延後整年 -4%／+4%，最高±20%。僅一般年資滿15年且符合請領條件之估算，未滿整年、特殊年資、年金調整及實際資格不在本模型。須自行轉換為規劃日購買力淨額後填入退休收入；不自動回寫。")
    except ValueError as e:st.error(str(e))
    st.markdown("[勞保局老年給付標準](https://www.bli.gov.tw/0004857.htm) · [勞保年金資格與請領年齡](https://www.bli.gov.tw/0019821.html)")
    st.subheader("勞退新制｜專戶月退或一次退")
    st.write("一般滿60歲且提繳年資滿15年，可選月退休金或一次領取；未滿15年一般為一次領取。月退休金涉及專戶餘額、年金生命表及利率，請以官方試算結果、預計發放期間及稅費設定情境，不把勞退月退休金一概視為終身年金。")
    st.markdown("[勞保局勞工退休金月退休金試算](https://www.bli.gov.tw/0104047.htm) · [個人專戶與退休金試算](https://www.bli.gov.tw/0012942.html)")
