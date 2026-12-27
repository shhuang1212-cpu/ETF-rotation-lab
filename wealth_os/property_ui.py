"""Streamlit property planning and operations, fictional inputs only."""
from datetime import date,timedelta
from decimal import Decimal as D
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from .ledger import num
from .cashflow import state as cf_state
from .property import (ASSET_KINDS,USES,STAGES,FIELDS,MONTH_FIELDS,state,snapshot,save,remove,
                         demo_case,compare_hold,project_scenario)
from .cashflow_ui import money,pct,table,chart
from .decision import decision_snapshot

LABELS=dict(tax="稅費",insurance="產險",management="管理費",maintenance="例行維修",other="其他營運支出",rent_received="實收租金",capex_paid="實付資本支出",debt_paid="實付房貸本息",principal_paid="其中償還本金")
def number(label,value=0,minimum=0.,**kwargs):
    return st.number_input(label,min_value=float(minimum),value=float(value),step=1000.,**kwargs)
def _select(label,arr,names,old="",**kwargs):
    return st.selectbox(label,arr,index=arr.index(old) if old in arr else 0,format_func=lambda k:names.get(k,k),**kwargs)
def status(s):
    levels={x["level"] for x in s["flags"]}
    if "danger" in levels:st.error("🔴 已知營運／工程缺口")
    elif "unknown" in levels or not s["mapped"] or not s["configured"]:st.info("⚪ 資料完整性待確認")
    elif "warning" in levels:st.warning("🟡 有待檢視的營運事項")
    else:st.success("🟢 已登記項目未觸發示範警戒；不代表實際投資安全。")

def property_page(m,today,epoch,attempt,metrics):
    st.title("不動產資產與經營管理")
    st.caption("Phase 2.4｜物業收益・租金對帳・修繕水庫・資本支出情境")
    st.warning("僅限虛構資料封測。禁止輸入真實地址、租客姓名、帳號、租約或單據。估值與報酬均為登記或假設，不執行交易、付款或租客聯繫。")
    mode=st.radio("檢視資料",["虛構物業沙盒","連動帳本（封測）"],horizontal=True,key="re_mode")
    sandbox=mode=="虛構物業沙盒";model=demo_case(today) if sandbox else m
    if sandbox:st.caption("獨立三種物業與工程示範；不改寫家庭帳本。")
    s=decision_snapshot(model,today);z=s["property"];p=state(model)
    names={r["id"]:r["name"] for r in z["rows"]};t=date.fromisoformat(today)
    status(z)
    metrics([("已核對不動產淨值",money(z["equity"])),("出租預留後年淨流",money(z["annual_net"])),("現金投入報酬 CoC",pct(z["coc"])),("工程預算使用率",pct(z["project_spent"]/z["project_budget"] if z["project_budget"] else None))])
    st.caption("登記不動產毛額："+money(z["gross"])+"｜工程預算使用率限進行中專案。")
    st.caption("房產與房貸均來自既有總帳；租賃預估淨流扣營運成本、修繕提撥及房貸本息，自住房不計入出租報酬。")
    tabs=st.tabs(["物業營運總覽","租約與收租","翻修與開發專案","持有 vs. 出售情境"])
    with tabs[0]:
        left,right=st.columns([1.08,1])
        with left:
            st.subheader("各物業收益與權益")
            table([{"物業":r["name"],"用途":r.get("use") or "未設定","家庭份額":money(r["value"]),"房貸":money(r["debt"]),"權益":money(r["equity"]),
              "Cap Rate":pct(r.get("cap")),"CoC":pct(r.get("coc")),"情境 ROE":pct(r.get("roe")),"年現金流":money(r.get("net") if r.get("rental") else None),
              "資料":"已核對" if r["verified"] else "待核對"} for r in z["rows"]])
            st.caption("NOI 不扣融資與資本支出；預留修繕後 NOI 另列。ROE 加計估計本金攤還及假設增值，不是實現報酬；不含出售成本。")
            metrics([("出租率（單位數）",pct(z["occupancy"])),("月營運淨租金（預估）",money(z["expected_rent"])),("月修繕提撥（預估）",money(z["monthly_reserve"]))])
        with right:
            st.subheader("近 12 個完整月｜出租營運實際")
            h=z["history"];f=go.Figure()
            for k,label,sign,color in [("rent","實收租金",1,"#78bfc5"),("opex","營運費",-1,"#c7a16b"),("debt","房貸本息",-1,"#a38dc9"),("capex","資本支出",-1,"#d28e83")]:
                f.add_bar(x=[a["month"] for a in h],y=[float(a[k])*sign if a[k] is not None else None for a in h],name=label,marker_color=color)
            f.add_scatter(x=[a["month"] for a in h],y=[float(a["net"]) if a["net"] is not None else None for a in h],name="實際淨流",mode="lines+markers",connectgaps=False,line=dict(color="#e2e8f0"))
            f.update_layout(barmode="relative");chart(f)
            st.caption(f"已登記完整出租月結 {sum(a['complete'] for a in h)}／12；未登記不補零。")
        st.subheader("修繕水庫與產險檢核")
        for r in z["rows"]:
            if not r.get("rental"):continue
            with st.container(border=True):
                st.write(r["name"])
                metrics([("既有年度專款已預留",money(r.get("repair_reserved"))),("六個月營運＋房貸目標",money(r.get("repair_target"))),("年修繕預留",money(r.get("reserve")))])
                if r.get("repair_reserved") is not None and r["repair_target"]>0:
                    st.progress(float(min(D(1),r["repair_reserved"]/r["repair_target"])))
        st.caption("修繕水庫只引用現金流模組的既有專款，不增設第二筆現金扣款。保險管理請另核對火險、地震險、出租／停車場責任保障與續保日；未自動判定保單有效性。")
        st.subheader("家庭現金流口徑核對")
        metrics([("物業預估月營運淨租金",money(z["expected_rent"])),("家庭本月登記淨租金",money(z["household_rent"])),("物業月預留（不含房貸）",money(z["monthly_reserve"]))])
        st.caption("家庭租金應採營運費後、房貸及另列專款前；負數營運收益列費用而非負租金。房貸本息已由總帳負債欄管理。物業試算不覆寫月結，稅費、修繕專款需人工核對原本月預算，不重複扣款。")
        if not sandbox:
            if not names:st.info("先在「編輯財務資料」新增虛構房產及房貸快照，再回此頁設定。")
            else:
                with st.expander("設定物業／連結總帳房貸",expanded=not bool(p["properties"])):
                    aid=_select("既有不動產",list(names),names,key="re_asset"+epoch)
                    old=next((x for x in p["properties"] if x["asset_id"]==aid),{})
                    asset=next(a for a in m["assets"] if a["id"]==aid)
                    all_loan={l["id"]:l["name"] for l in m["loans"] if l["kind"]=="房貸"}
                    used={i for x in p["properties"] if x["asset_id"]!=aid for i in x["loan_ids"]}
                    options=[k for k in all_loan if k not in used]
                    funds={"":"未連結"}|{x["id"]:x["name"] for x in cf_state(m)["items"] if x["kind"]=="房屋維修"}
                    with st.form("re_prop"+aid+epoch):
                        l,r=st.columns(2)
                        with l:
                            choices=["自住"] if asset["kind"]=="自住房產" else list(USES[1:])
                            use=st.selectbox("物業用途",choices,index=choices.index(old["use"]) if old.get("use") in choices else 0)
                            ll=st.multiselect("總帳既有房貸（可複選）",options,default=[k for k in old.get("loan_ids",[]) if k in options],format_func=lambda k:all_loan[k])
                            initial=number("實際歷史投入自有資金",old.get("initial_equity",0))
                            vacancy=st.number_input("預估空置率 %",0.,100.,float(old.get("vacancy_pct",10)),step=1.)
                            reserve=st.number_input("租金修繕預留率 %",0.,100.,float(old.get("reserve_pct",8)),step=1.)
                            growth=st.number_input("假設年增值 %",-99.,100.,float(old.get("appreciation_pct",2)),step=.5)
                        with r:
                            op={k:str(number("年度"+LABELS[k],old.get(k,0))) for k in FIELDS}
                            repair=_select("既有修繕水庫",list(funds),funds,old.get("repair_fund_id",""))
                            asof=st.date_input("營運假設核對日",date.fromisoformat(old.get("as_of",today)))
                            note=st.text_input("虛構備註",old.get("note",""),max_chars=200)
                        verified=st.checkbox("已核對總帳估值、房貸歸屬、全部出租單位及營運成本",value=old.get("verified",False))
                        confirm=st.checkbox("正確連結既有資產及債務，不新增重複財務記錄")
                        if st.form_submit_button("儲存物業設定",type="primary"):
                            row=dict(asset_id=aid,use=use,loan_ids=ll,verified=verified,as_of=asof.isoformat(),initial_equity=str(initial),**op,vacancy_pct=str(vacancy),reserve_pct=str(reserve),appreciation_pct=str(growth),repair_fund_id=repair,note=note)
                            attempt(lambda:save(m,"properties",row,confirm),"物業設定已更新")
                    if old:
                        sure=st.checkbox("確認移除物業設定（須先清理租務／工程連結）",key="re_removeprop"+aid)
                        if st.button("移除物業設定",disabled=not sure,key="re_delprop"+aid):attempt(lambda:remove(m,"properties",(aid,),sure),"已移除設定，總帳未刪除")
                if p["properties"]:
                    with st.expander("登記物業實際月結"):
                        opts=[x["asset_id"] for x in p["properties"]]
                        aid=_select("月結物業",opts,names,key="re_close_prop"+epoch)
                        month=st.date_input("登記已核對月份",t.replace(day=1),max_value=t,key="re_close_month"+epoch).strftime("%Y-%m")
                        old=next((x for x in p["months"] if x["asset_id"]==aid and x["month"]==month),{})
                        with st.form("re_close"+aid+month+epoch):
                            l,r=st.columns(2)
                            vals={}
                            for i,k in enumerate(MONTH_FIELDS):
                                with (l if i<5 else r):vals[k]=str(number(LABELS[k],old.get(k,0)))
                            confirm=st.checkbox("已核對實收／實付金額（不是預估或銀行轉帳），工程款不重複列例行維修")
                            if st.form_submit_button("儲存物業月結"):attempt(lambda:save(m,"months",dict(asset_id=aid,month=month,**vals),confirm),"物業月結已記錄；家庭總帳未改寫")
                        a=snapshot(m,today,month,basis="actual")
                        metrics([("物業月營運淨租金",money(a["reference"])),("家庭同月淨租金",money(a["household_rent"]))])
                        if old:
                            c=st.checkbox("確認刪除物業月結",key="re_removeclose"+aid+month)
                            if st.button("移除物業月結",disabled=not c,key="re_delclose"+aid+month):attempt(lambda:remove(m,"months",(aid,month),c),"已移除物業月結")
    with tabs[1]:
        st.subheader("租約到期與本月租金對帳")
        mo=st.date_input("對帳月份",t.replace(day=1),max_value=t,key="re_receipt_month"+epoch).strftime("%Y-%m")
        ss=snapshot(model,today,mo)
        table([{"物業":u["property"],"虛構單位":u["name"],"租期結束":u["end"] or "空置／未設定","到期倒數":u["days"],"應收（完整月）":money(u["expected"]),"已登記實收":money(u["received"]),"對帳":u["payment_status"]} for u in ss["leases"]])
        st.caption("租約生效當月或終止月須人工核對按日租金；未登記收款不等於逾期。房間與車位以虛構代號維護，不儲存租客個資。")
        if not sandbox:
            props=[x for x in p["properties"] if x["use"] not in ("自住","閒置")]
            if props:
                with st.expander("新增／更新出租單位與租約"):
                    options=[""]+[u["id"] for u in p["units"]];labels={"":"新增單位"}|{u["id"]:names[u["asset_id"]]+"／"+u["name"] for u in p["units"]}
                    pick=_select("單位",options,labels,key="re_unit"+epoch)
                    old=next((u for u in p["units"] if u["id"]==pick),{})
                    with st.form("re_unitform"+pick+epoch):
                        aid=_select("所屬出租物業",[x["asset_id"] for x in props],names,old.get("asset_id",""))
                        name=st.text_input("虛構單位代號",old.get("name",""),max_chars=200)
                        potential=number("滿租月租金假設",old.get("potential_rent",0))
                        leased=st.checkbox("已有登記租約",value=bool(old.get("start")))
                        start=st.date_input("起租日",date.fromisoformat(old.get("start") or today));end=st.date_input("租約到期",date.fromisoformat(old.get("end") or (t+timedelta(days=365)).isoformat()))
                        rent=number("合約月租金",old.get("contract_rent",0));due=st.number_input("每月繳租日",1,28,int(old.get("due_day",5)),step=1)
                        c=st.checkbox("已人工核對假設租約，更新為最新狀態")
                        if st.form_submit_button("儲存租約"):
                            row=dict(asset_id=aid,name=name,potential_rent=str(potential),start=start.isoformat() if leased else "",end=end.isoformat() if leased else "",contract_rent=str(rent if leased else 0),due_day=int(due))
                            if pick:row["id"]=pick
                            attempt(lambda:save(m,"units",row,c),"出租單位已更新")
                    if old:
                        c=st.checkbox("確認移除單位（須先清理收款記錄）",key="re_delunit_c"+pick)
                        if st.button("移除單位",disabled=not c,key="re_delunit"+pick):attempt(lambda:remove(m,"units",(pick,),c),"已移除單位")
            if p["units"]:
                with st.expander("登記當月租金收款"):
                    u=_select("對帳單位",[x["id"] for x in p["units"]],{x["id"]:names[x["asset_id"]]+"／"+x["name"] for x in p["units"]},key="re_rcpt_unit"+epoch)
                    old=next((x for x in p["receipts"] if x["unit_id"]==u and x["month"]==mo),{})
                    with st.form("re_rcpt"+u+mo+epoch):
                        val=number("當月已實收金額（可登記核對後的零）",old.get("amount",0))
                        c=st.checkbox("已人工核對實收款；同月為覆蓋累計額，非新增交易")
                        if st.form_submit_button("儲存收租對帳"):attempt(lambda:save(m,"receipts",dict(unit_id=u,month=mo,amount=str(val)),c),"收租對帳已更新；未改寫帳戶現金")
                    if old:
                        c=st.checkbox("確認移除收租對帳",key="re_rmrcpt"+u+mo)
                        if st.button("移除收租對帳",disabled=not c,key="re_delrcpt"+u+mo):attempt(lambda:remove(m,"receipts",(u,mo),c),"收租對帳已移除")
    with tabs[2]:
        st.subheader("工程及土地活化預算")
        metrics([("進行中總編列",money(z["project_budget"])),("已登記投入",money(z["project_spent"])),("一年內專款缺口",money(z["project_gap"]))])
        for x in z["projects"]:
            with st.container(border=True):
                st.write(x["name"]+"｜"+x["stage"])
                metrics([("原預算",money(x["budget"])),("預估總成本",money(x["forecast"])),("已登記花費",money(x["spent"])),("缺口（未來承諾）",money(x["gap"]))])
                st.progress(float(min(D(1),x["progress"])),text=f"預算使用 {pct(x['progress'])}｜預計完工 {x['due']}")
                st.caption("預估超支 "+pct(x["overspend"])+"｜已連結年度專款 "+money(x["reserved"])+"；已付款不再列為未來承諾。")
        if not sandbox and p["properties"]:
            with st.expander("新增／更新工程專案與報價明細"):
                opts=[""]+[x["id"] for x in p["projects"]]
                pick=_select("工程專案",opts,{"":"新增工程"}|{x["id"]:x["name"] for x in p["projects"]},key="re_project"+epoch)
                old=next((x for x in p["projects"] if x["id"]==pick),{})
                funds={"":"尚未連結"}|{x["id"]:x["name"] for x in cf_state(m)["items"] if x["kind"]=="房屋維修"}
                with st.form("re_projectform"+pick+epoch):
                    aid=_select("工程所屬物業",[x["asset_id"] for x in p["properties"]],names,old.get("asset_id",""))
                    name=st.text_input("虛構工程名稱",old.get("name",""),max_chars=200)
                    budget=number("原編列預算",old.get("budget",0));due=st.date_input("預計完工／資金需求日",date.fromisoformat(old.get("due") or (t+timedelta(days=120)).isoformat()))
                    stage=st.selectbox("工程節點",STAGES,index=STAGES.index(old.get("stage","規劃")))
                    fund=_select("連結獨立既有工程專款",list(funds),funds,old.get("fund_id",""))
                    income=number("完成後假設每年新增淨營運收益",old.get("incremental_noi",0),minimum=-1e12)
                    lines=st.data_editor(pd.DataFrame([dict(name=x["name"],estimate=float(x["estimate"]),spent=float(x["spent"])) for x in old.get("lines",[])],columns=["name","estimate","spent"]).astype({"name":"str","estimate":"float64","spent":"float64"}),
                        num_rows="dynamic",hide_index=True,use_container_width=True,column_config={"name":st.column_config.TextColumn("工項",required=True),"estimate":st.column_config.NumberColumn("最新預估總成本",min_value=0,required=True),"spent":st.column_config.NumberColumn("已支付",min_value=0,required=True)})
                    note=st.text_input("虛構備註",old.get("note",""),max_chars=200)
                    c=st.checkbox("已核對預算、實付與最新估價；未新增資產或扣除銀行現金")
                    if st.form_submit_button("儲存工程專案",type="primary"):
                        row=dict(asset_id=aid,name=name,budget=str(budget),due=due.isoformat(),stage=stage,fund_id=fund,incremental_noi=str(income),note=note,
                            lines=[dict(name=str(x["name"]) if pd.notna(x["name"]) else "",estimate=str(x["estimate"]),spent=str(x["spent"])) for x in lines.to_dict("records")])
                        if pick:row["id"]=pick
                        attempt(lambda:save(m,"projects",row,c),"工程已更新；現金流水庫未重複扣款")
                if old:
                    c=st.checkbox("確認移除工程規劃（不刪年度專款與付款）",key="re_rmproj"+pick)
                    if st.button("移除工程專案",disabled=not c,key="re_delproj"+pick):attempt(lambda:remove(m,"projects",(pick,),c),"工程規劃已移除")
        st.subheader("工程逆風壓力測試")
        a,b=st.columns(2);default=z["projects"][0] if z["projects"] else {}
        with a:
            cost=number("假設一次性投入",default.get("forecast") or 600000,minimum=1.)
            inc=number("假設年增量淨收益",default.get("incremental_noi",120000),minimum=-1e12)
            years=st.slider("專案評估年數",1,30,10)
        with b:
            over=st.slider("工程超支 %",0,100,20);delay=st.slider("首年延宕月數",0,12,3);util=st.slider("增量收益達成率 %",0,100,70)
        base=project_scenario(cost,inc,years);stress=project_scenario(cost,inc,years,over,delay,util)
        table([{"情境":k,"投入":money(v["cost"]),"年增量收益":money(v["income"]),"簡單回收年數":None if v["payback"] is None else round(float(v["payback"]),2),"IRR":pct(v["irr"]),"期末累計未折現淨流":money(v["net"])} for k,v in [("基準",base),("逆風",stress)]])
        st.caption("增量收益達成率作用於淨收益假設（非逐項成本重新估算）；首年按延遲月數減收益。IRR 假設期初全額投入、年底收取現金流、期末無殘值。")
    with tabs[3]:
        st.subheader("持有物業 vs. 出售後等額投資")
        options=[r for r in z["rows"] if r.get("rental") and r["value"]>0]
        if options:
            pick=st.selectbox("選擇登記出租物業",[r["id"] for r in options],format_func=lambda k:names[k],key="re_compare"+epoch)
            q=next(r for r in options if r["id"]==pick)
            a,b=st.columns(2)
            with a:
                value=number("目前估值（家庭份額）",q["value"],minimum=1.,key="re_val"+pick+epoch)
                debt=number("現有房貸本金",q["debt"],key="re_debt"+pick+epoch)
                noi=number("預留後年營運淨額（房貸前）",q["adjusted_noi"],minimum=-1e12,key="re_noi"+pick+epoch)
                interest=number("首年度估計利息",q["interest"],key="re_int"+pick+epoch)
                principal=number("假設每年攤還本金",q["principal"],key="re_prin"+pick+epoch)
            with b:
                fees=number("現在出售總成本（稅費、仲介等自行估計）",0,key="re_fees"+pick+epoch)
                future=st.number_input("期末出售總成本占估值 %",0.,100.,0.,step=.5,key="re_fut"+pick+epoch)
                growth=st.number_input("房產假設年增值 %",-99.,100.,2.,step=.5,key="re_growth"+pick+epoch)
                ret=st.number_input("替代投資假設稅費後年報酬 %",-99.,100.,5.,step=.5,key="re_ret"+pick+epoch)
                years=st.slider("比較年數",1,30,10,key="re_years"+pick+epoch)
            try:
                comp=compare_hold(value,debt,noi,interest,principal,fees,future,growth,ret,years)
                metrics([("出售可投入淨現金",money(comp["initial"])),("期末持有情境淨值",money(comp["hold"])),("期末出售轉投情境",money(comp["sell"])),("持有－轉投差額",money(comp["difference"]))])
                f=go.Figure()
                for k,label,color in (("hold","持有並於期末變現","#78bfc5"),("sell","現在出售並投入","#d6ad70")):
                    f.add_scatter(x=[r["year"] for r in comp["rows"]],y=[float(r[k]) for r in comp["rows"]],mode="lines+markers",name=label,line=dict(color=color))
                chart(f)
            except ValueError as ex:st.warning(str(ex))
        else:st.info("設定出租物業與估值後即可比較。")
        st.caption("比較採同一初始資產：現售扣估計出售成本及房貸，持有以年底營運淨流按相同假設再投入（負現金流視為外部資金機會成本），利息按剩餘本金同比降低；不預測市價、不計算法定稅額，不構成買賣指令。")
    st.subheader("營運與資金檢核")
    for f in z["flags"]:getattr(st,{"danger":"error","warning":"warning","unknown":"info"}[f["level"]])(f["message"])
    st.caption("大額專案、資金缺口及異常將進入全戶規則檢核與未來 CFA 資料；無自動付款、LINE 推播、真實租約 OCR 或外部租金行情服務。")
