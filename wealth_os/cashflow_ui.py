"""Cashflow page: desktop and mobile Streamlit; fictional data only."""
from datetime import date,timedelta
from decimal import Decimal as D
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from .cashflow import (state,monthly_metrics,row_for,month_shift,trend,debt_summary,compare_debt,
                       save_month,save_item,remove_item,KINDS,STATUSES,lifestyle,demo_case,decision_facts)
from .decision import decision_snapshot
from .insurance import snapshot as insurance_snapshot

def money(v):return "待確認" if v is None else f"NT$ {v:,.0f}"
def pct(v):return "待確認" if v is None else f"{v*100:.1f}%"
def table(rows):
    if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    else:st.info("尚未登記資料")
def number(label,value=0,**kwargs):
    return st.number_input(label,min_value=0.,value=float(value),step=1000.,**kwargs)
def chart(f,height=340):
    f.update_layout(template="plotly_dark",paper_bgcolor="#182534",plot_bgcolor="#182534",height=height,
                    margin=dict(t=20,b=25,l=10,r=10),legend=dict(orientation="h",y=1.08))
    st.plotly_chart(f,use_container_width=True)

def cashflow_page(m,today,epoch,attempt,metrics):
    st.title("家庭現金流與負債管理")
    st.caption("Phase 2.3｜月結與預算・年度專款水庫・負債成本與資金情境")
    st.warning("虛構資料封測。月度登記、預留和試算不等於銀行實際轉帳或還款。")
    mode=st.radio("檢視資料",["虛構現金流沙盒","連動帳本（封測）"],horizontal=True,key="cf_mode")
    sandbox=mode=="虛構現金流沙盒";model=demo_case(today) if sandbox else m
    if sandbox:st.caption("獨立虛構沙盒，含 12 個完整月的月結與兩項年度專款，不會覆寫帳本。")
    a,b=st.columns(2)
    with a:basis=st.radio("收支基準",["budget","actual"],format_func=lambda v:"本月預算" if v=="budget" else "實際月結",horizontal=True,key="cf_basis")
    with b:
        mo=st.date_input("檢視月份",date.fromisoformat((today[:7] if basis=="budget" else month_shift(today[:7],-1))+"-01"),key="cf_month_"+epoch+str(sandbox)+basis).strftime("%Y-%m")
    raw=row_for(model,mo,basis);f=monthly_metrics(raw)
    s=decision_snapshot(model,today,mo,basis);ann=s["annual"]
    debts=debt_summary(model,today,s["policy"]["fresh_days"])
    tr=trend(model,today);life=lifestyle(model,today)
    ins=insurance_snapshot(model,today)
    flags=[x for x in s["flags"] if x["code"] in ("CASHFLOW","CASHFLOW_POLICY","DEBT","ANNUAL_GAP","ANNUAL_DUE","ANNUAL_OVERDUE","OVERBOOK","FLOW","REVIEW","STALE","TAX")]
    if f:
        if any(x["level"]=="danger" for x in flags):st.error("🔴 已知現金流／專款缺口")
        elif any(x["level"]=="unknown" for x in flags):st.info("⚪ 盤點、時效或月份待確認")
        elif flags:st.warning("🟡 需檢視預留或負債負擔")
        elif f["dti"] is not None and f["sr"] is not None and f["remaining"]>0 and f["dti"]<=D(".3") and f["sr"]>=D(".3"):st.success("🟢 已登記現金流符合示範門檻")
        else:st.info("⚪ 未達綠燈完整條件")
    else:st.info("⚪ 所選月份無收支資料；不補零。")
    metrics([("預留後月餘裕",money(f["remaining"] if f else None)),("被動收入覆蓋率",pct(f["pcr"] if f else None)),("負債收支比 DTI",pct(f["dti"] if f else None)),("預留後儲蓄率",pct(f["sr"] if f else None))])
    st.caption("本頁燈號僅反映現金流及專款，整戶風控另見總覽。KPI 皆為所選月原始登記值；股息／債息拆分已包含於其他收入，不再次加總。預留後餘裕不等同實際銀行入帳。")
    tabs=st.tabs(["月度現金流","負債與利差試算","年度專款水庫"])
    with tabs[0]:
        lft,rgt=st.columns([1.12,1])
        with lft:
            st.subheader("收支瀑布與預留")
            if f:
                fig=go.Figure(go.Waterfall(x=["主動收入","淨租金","其他收入","生活","其他支出","債務本息","年度預留","預留後餘裕"],
                    measure=["relative"]*7+["total"],y=[float(f["salary"]),float(f["rent"]),float(f["other_income"]),-float(f["living"]),-float(f["other_expense"]),-float(f["debt"]),-float(f["reserve"]),0],
                    increasing=dict(marker=dict(color="#719ec9")),decreasing=dict(marker=dict(color="#d4a771")),totals=dict(marker=dict(color="#59b8b3"))))
                fig.update_yaxes(title="金額（TWD）")
                chart(fig)
                metrics([("未扣專款的收支淨額",money(f["cash_net"])),("已登記年度月預留",money(f["reserve"])),("缺列債務／年度追加試算",money(s["funding_gap"])),("保守情境月餘裕",money(f["remaining"]-s["funding_gap"]))])
                st.caption("保守情境以當前貸款快照補差額，年度提撥缺口僅調整當月預算、不回填實際月結。")
            else:st.info("選擇已登記月份，或新增月結／預算。")
        with rgt:
            st.subheader("近 12 個完整月")
            rows=tr["rows"]
            fig=go.Figure()
            for k,label,color in (("actual","實際餘裕","#78bfc5"),("budget","預算餘裕","#d6ad70")):
                fig.add_scatter(x=[x["month"] for x in rows],y=[None if x[k] is None else float(x[k]["remaining"]) for x in rows],
                                mode="lines+markers",name=label,line=dict(color=color),connectgaps=False)
            chart(fig)
            metrics([("完整實際月份",f'{tr["n"]}／12'),("12 月平均淨餘裕",money(tr["mean_remaining"])),("12 月加權儲蓄率",pct(tr["sr"])),("12 月被動覆蓋率",pct(tr["pcr"]))])
            st.caption("缺月不填零；須完整 12 個月才顯示全期均值與總額比率。")
            if life["available"] and life["trigger"]:st.warning("最近三個完整月的變動支出均較前六個月均值高至少 15%，請檢視結構。")
            elif life["available"]:st.caption("近三個月未連續超過前六個月變動支出基準 15%。")
            else:st.caption("生活開銷趨勢需 9 個完整月且逐月核對固定／變動分類，現在資料不足。")
        st.subheader("月度收支明細與分類")
        if f:
            metrics([("被動收入合計",money(f["passive"])),("固定支出（不含債務及預留）",money(f["fixed"])),("變動支出",money(f["variable"])),("固定＋債務＋預留",money(f["essential"]))])
        if not sandbox:
            old=raw or {};detail=old.get("cashflow_detail",{})
            with st.expander("新增／更新本月預算或實際月結",expanded=raw is None):
                with st.form("cf_month_form_"+basis+mo+epoch):
                    l,r=st.columns(2)
                    with l:
                        salary=number("主動收入",old.get("salary",0));rent=number("租金淨收入（不扣另列貸款本息）",old.get("rent",0));other=number("其他收入（含股息、債息等）",old.get("other_income",0))
                        dividend=number("其中股息",detail.get("dividend",0));bond=number("其中債息",detail.get("bond",0));passive=number("其中其他被動收入",detail.get("other_passive",0))
                    with r:
                        living=number("生活支出（固定＋變動）",old.get("living",0));fixed=number("其中固定生活支出",detail.get("fixed_living",0))
                        spend=number("其他支出",old.get("other_expense",0));fixed_other=number("其中固定其他支出",detail.get("fixed_other",0))
                        debt=number("債務本息支付",old.get("debt_service",0));reserve=number("年度大額支出預留",old.get("annual_reserve",0))
                    split=st.checkbox("已完成固定／變動及收入分類（否則不計被動覆蓋率）",value=bool(detail))
                    confirm=st.checkbox("已核對粗顆粒月度金額、分項不重複，預留不是實際付款")
                    if st.form_submit_button("儲存本月收支",type="primary"):
                        row=dict(month=mo,salary=str(salary),rent=str(rent),other_income=str(other),living=str(living),other_expense=str(spend),debt_service=str(debt),annual_reserve=str(reserve),source="粗顆粒手動核對")
                        if split:row["cashflow_detail"]=dict(fixed_living=str(fixed),fixed_other=str(fixed_other),dividend=str(dividend),bond=str(bond),other_passive=str(passive))
                        attempt(lambda:save_month(m,basis,row,confirm),"月度收支已儲存；未改寫銀行餘額")
            st.caption("如果年度帳單已實際支付，列入本期支出；同一帳單當期不應再新增重複預留。原「編輯財務資料」與此頁共用同一份收支；修改分類母項金額或重新匯入時須重新核對分類。")
        if s["property"]["configured"]:
            st.subheader("不動產租金與修繕口徑核對")
            pr=s["property"]
            metrics([("物業所選期參考淨租金",money(pr["reference"])),("家庭登記淨租金",money(pr["household_rent"])),("物業預估月修繕提撥",money(pr["monthly_reserve"]))])
            st.caption("物業淨租金在房貸與另列年度專款前；只對照，不覆寫家庭收支。工程年度專款請維護既有水庫。")
        if s["tax"]["configured"] and s["tax"]["selected"]:
            tx=s["tax"]["selected"]
            st.subheader("年度報稅水庫核對")
            metrics([("預估補繳",money(tx["due"])),("既有已預留",money(tx["reserved"])),("既有專款外追加月提撥參考",money(s["tax"]["extra_monthly"]))])
            st.caption("有核對且時效內的估計，僅將既有年度專款未涵蓋金額加入當月預留需求；未變更實際月結或銀行。未連結同年度稅費水庫時先核對。")
        st.subheader("本期規則診斷")
        for fl in flags:getattr(st,{"danger":"error","warning":"warning","unknown":"info"}[fl["level"]])(fl["message"])
        if not flags:st.caption("已登記的現金流未觸發目前規則；不是財務安全保證。")
        st.caption("本版未執行自動資金調度或 OCR；既有編輯財務資料的帳單 OCR 入口可用於待核對匯入。")
    with tabs[1]:
        st.subheader("借款成本與到期日")
        metrics([("已登記借款本金",money(debts["principal"])),("加權平均資金成本",pct(debts["wacd"])),("估計年利息",money(debts["annual_interest"])),("登記月繳",money(debts["monthly"]))])
        _debtrows=[{"貸款":x["name"],"類型":x["kind"],"剩餘本金":money(x["balance"]),"年利率":f'{x["rate"]:.2f}%',"月繳":money(x["monthly"]),"利率帶":x["band"],"到期":x["maturity"] or "未確認","倒數日":x["days_left"],"快照":"有效" if x["fresh"] else "待核對"} for x in debts["rows"]]
        table(_debtrows)
        if not debts["fresh"]:st.warning("有逾期或未來日期的貸款快照；不得視為現時授信條件。")
        st.caption("年息＝當前本金 × 年利率（不代表攤還後實際利息）；2.5%、3.5% 僅為展示用利率帶，不是好壞債務定論。")
        for x in debts["rows"]:
            if x["days_left"] is not None and x["days_left"]<=30:st.warning(x["name"]+"：到期與展期日待核對")
        st.subheader("提前還款 vs. 投資：同一筆金額、同一現金預算")
        if debts["rows"]:
            index={x["id"]:x for x in debts["rows"]}
            selected=st.selectbox("選擇試算貸款",list(index),format_func=lambda x:index[x]["name"],key="cf_debt_"+epoch+str(sandbox))
            l=index[selected];k="cf_sim_"+str(sandbox)+epoch+selected
            a,b,c=st.columns(3)
            with a:
                style=st.selectbox("貸款模型",["本息平均攤還","到期還本／按月付息"],index=1 if l["kind"]=="股票質押" else 0,key=k+"style")
                term=int(st.number_input("假設剩餘月數",1,600,120,key=k+"term"))
            with b:
                pre=st.number_input("假設提前還本金額",0.,float(l["balance"]),float(min(l["balance"],D(100000))),1000.,key=k+"pre")
                fee=number("一次性還款費用",0,key=k+"fee")
            with c:
                years=int(st.number_input("比較期間（年）",1,50,5,key=k+"years"))
                ret=st.number_input("假設投資年化淨報酬率 (%)",-99.,100.,5.,.5,key=k+"return")
            sim=compare_debt(str(l["balance"]),str(l["rate"]),term,style,str(pre),str(fee),years*12,str(ret))
            metrics([("比較期利息省額",money(sim["interest_saved"])),("首月月繳差額",money(sim["first_month_relief"])),("提前還款路徑期末淨額",money(sim["investment_a"]-sim["balance_a"])),("投資路徑期末淨額",money(sim["investment_b"]-sim["balance_b"]))])
            st.write("提前還款路徑 − 投資路徑的期末淨額差：",money(sim["difference"]))
            fig=go.Figure()
            fig.add_scatter(x=[x["month"] for x in sim["rows"]],y=[float(x["difference"]) for x in sim["rows"]],name="提前還款 − 投資",line=dict(color="#82c6c9"))
            fig.add_hline(y=0,line_dash="dash")
            fig.update_xaxes(title="月");fig.update_yaxes(title="相對淨額差（TWD）")
            chart(fig,290)
            st.caption("假設固定利率、原到期日不變，等額本息模式重新計算月繳；未還款路徑把同筆本金＋費用投入，提前還款路徑投入每月省下的月繳。假設淨報酬不保證；不含其他資產、流動性限制、提前清償條款及未明費用。此比較不推薦任一路徑。")
        else:st.info("未登記未結清貸款；連動帳本請於「編輯財務資料」新增貸款快照。")
    with tabs[2]:
        st.subheader("未來十二個月與逾期帳單")
        metrics([("待支付年度金額",money(ann["amount"])),("已保留現金（全清單）",money(ann["reserved"])),("到期前每月需提撥",money(ann["monthly"])),("60 日內未足額",money(ann["due60"]))])
        st.caption("每月需提撥＝各筆未足額 ÷ 剩餘可提撥月數（含當月，逾期至少一月），按元向上取整。12 月平均總需求為 "+money(ann["annual_average"])+"；兩種口徑不可相加。")
        table([{"項目":x["name"],"分類":x["kind"],"到期日":x["due"],"剩餘天數":x["days"],"應付":money(D(x["amount"])),"已保留":money(D(x["reserved"])),"缺口":money(x["gap"]),"到期前月提撥試算":money(x["monthly_need"]),"狀態":x["status"]} for x in ann["items"]])
        if ann["bank_issues"]:st.error("專款合計超過對應活存餘額，或活存已移除；家庭風控已鎖定。")
        if ann["overdue"]:st.error("已逾期且未足額："+money(ann["overdue"]))
        elif ann["due60"]:st.warning("60 天內帳單尚有待補足金額："+money(ann["due60"]))
        st.caption("已保留現金只從合格可動用現金扣除，不新增銀行資產；已支付項目不會自動扣款。不得同一用途同時登記人生里程碑與年度水庫。")
        if ins["policies"]:
            metrics([("保險模組已知年度保費",money(ins["annual_known_premium"]) if ins["eligible"] else "待確認"),("保費待確認筆數",str(ins["premium_unknown"]))])
            st.caption("保費為核對參考；不自動加進年度水庫，避免舊月度預算／保單重複計入。")
        cur=row_for(model,today[:7],"budget")
        if cur is not None:
            delta=max(D(0),ann["monthly"]-D(cur["annual_reserve"]))
            st.write("當月預算已保留 "+money(D(cur["annual_reserve"]))+"｜依到期日追加提撥缺口 "+money(delta))
        else:st.info("缺少當月預算；無法核對年度提撥額。")
        if not sandbox:
            with st.expander("新增／更新年度專款",expanded=not ann["items"]):
                idx={x["id"]:x for x in state(model)["items"]}
                choice=st.selectbox("選擇年度項目",["new"]+list(idx),format_func=lambda x:"＋ 新增" if x=="new" else idx[x]["name"],key="cf_item_"+epoch)
                old=idx.get(choice,{})
                bank={a["id"]:a["name"] for a in s["household"]["assets"] if a["kind"]=="銀行活存"}
                k="cf_itemform_"+choice+epoch
                with st.form(k):
                    a,b=st.columns(2)
                    with a:
                        name=st.text_input("項目名稱",old.get("name",""))
                        kind=st.selectbox("分類",KINDS,index=KINDS.index(old.get("kind",KINDS[0])))
                        due=st.date_input("預計支付日",date.fromisoformat(old.get("due",today)))
                        status=st.selectbox("狀態",STATUSES,index=STATUSES.index(old.get("status",STATUSES[0])))
                    with b:
                        amount=number("預計支付金額",old.get("amount",0))
                        reserved=number("已保留現金（不是本次付款）",old.get("reserved",0))
                        choices=[""]+list(bank);default=old.get("bank_id","")
                        bid=st.selectbox("專款所在活存",choices,index=choices.index(default) if default in choices else 0,format_func=lambda x:bank.get(x,"尚未保留／未指定"))
                        note=st.text_input("備註",old.get("note",""),max_chars=500)
                    confirm=st.checkbox("已核對此項目和銀行餘額、未與其他專款重複；非實際轉帳")
                    if st.form_submit_button("儲存年度專款",type="primary"):
                        item=dict(name=name,kind=kind,due=due.isoformat(),amount=str(amount),reserved=str(reserved),bank_id=bid,status=status,note=note)
                        if old:item["id"]=choice
                        attempt(lambda:save_item(m,item,confirm),"年度專款已儲存；家庭可動用現金已重算")
                if old:
                    confirm_remove=st.checkbox("確認移除專款規劃（不影響已登記交易）",key="cf_remove_"+k)
                    if st.button("移除年度項目",disabled=not confirm_remove,key="cf_remove_btn_"+k):attempt(lambda:remove_item(m,choice),"年度專款規劃已移除")
        with st.expander("未來 CFA Agent／LINE 事件資料"):
            st.json(decision_facts(s))
    st.caption("資料連動：家庭總覽、健檢、質押防禦資金及輪動草稿會使用新增專款／現金流檢核。保險保費只做對照；LINE、AI 提醒及不動產／稅務來源自動分類尚未串接。")
