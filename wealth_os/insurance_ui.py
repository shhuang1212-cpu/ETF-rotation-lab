"""Streamlit insurance workspace. Fictional records only; never upload policies."""
import streamlit as st
import pandas as pd
from .insurance import (RISKS,STATUSES,plan,snapshot,committee_facts,save_policy,save_scenario,
                        remove,mark_review,load_sample)
from .ledger import num,stringify
from .decision import decision_snapshot

STATE={"eligible":"已登記有效情境","pending":"待核對","excluded":"終止／逾期","future":"尚未生效"}

def opt_amount(value,label):
    return None if not value.strip() else stringify(num(value.strip(),label))
def field_value(x):return "" if x is None else str(x)

def insurance_page(m,today,epoch,attempt,metrics,money):
    st.title("Insurance OS｜保險與家庭風險")
    st.caption("保障需求、家庭財務情境與年度檢核｜專業學習／虛構資料封測")
    st.warning("只可輸入虛構成員代號與模擬金額；禁止真實保單、姓名、身分證字號、病歷、聯絡方式。本頁不招攬、不比較特定商品、不判定理賠資格。")
    p=plan(m);s=snapshot(m,today)
    metrics([("保單清冊",str(s["policies"])+" 筆"),("待核對保單",str(s["pending_policies"])+" 筆"),
             ("已知年保費小計",money(s["annual_known_premium"]) if s["eligible"] else "尚無已核對資料"),
             ("正缺口試算情境",str(s["positive_gaps"])+" 筆")])
    st.caption("保費僅統計已登記有效且近期人工檢核的項目；不等於完整保費。不同成員及事件的缺口不可相加。")
    if not p["policies"] and not p["scenarios"]:
        if st.button("載入虛構示範案例",key="ins_sample",type="primary"):
            attempt(lambda:load_sample(m,today),"已載入虛構保險示範")
    overview,policies,scenarios,review=st.tabs(["保障總覽","保單清冊","家庭風險試算","年度健檢與學習"])
    with overview:
        st.subheader("五類保障情境")
        if not s["scenarios"]:st.info("請先建立一個成員的風險情境，系統不會將未填資料判定為零保障。")
        else:
            for row in s["scenarios"]:
                with st.container(border=True):
                    st.markdown(f"**{row['member']}｜{row['risk']}**")
                    mc=st.columns(3)
                    mc[0].metric("假設資金需求",money(row["need"]))
                    mc[1].metric("已登記定額保障",money(row["known_benefit"]) if row["counted"] else "待確認")
                    mc[2].metric("依已知資源試算缺口",money(row["gap"]))
                    if row["need"]>0:st.progress(float(min(1,row["resources"]/row["need"])))
                    st.caption(f"情境資產 {money(row['available'])}｜其他資源 {money(row['other'])}｜待核對保障 {row['pending']} 筆")
                    if row["quality"]=="待補資料":st.warning("資料待補；試算缺口可能高估或低估，不能視為應購保額。")
                    else:st.info("僅為已登記條件的假設試算，仍須人工確認約款及資金可用性。")
        st.subheader("家庭保費與現金流")
        months=sorted({today[:7],*[x["month"] for x in m["budgets"]]},reverse=True)
        mo=st.selectbox("參考月度預算",months,key="ins_month")
        d=decision_snapshot(m,today,mo)
        cols=st.columns(3)
        cols[0].metric("已登記必要支出/月",money(d["expense"]))
        cols[1].metric("可核對剩餘現金參考",money(d["free_cash"]) if not d["stale_cash"] and not d["goal_overallocated"] else "待確認")
        cols[2].metric("已知保費/月（年費 ÷ 12）",money(s["annual_known_premium"]/12) if s["eligible"] else "待確認")
        if s["premium_unknown"]:st.warning(f"{s['premium_unknown']} 筆保費／保單狀態待確認。")
        not_in_budget=st.checkbox("情境假設：上述已知保費尚未包含在本月預算支出",key="ins_budget_confirm")
        if not_in_budget and d["flow"] is not None:
            room=d["flow"]["remaining"]-(d["debt_gap"] or 0)-s["annual_known_premium"]/12
            st.metric("含已知保費的預算月餘裕情境",money(room))
            if room<0:st.warning("在此情境下，月度預算出現負餘裕。")
        st.caption("保費可能已列入現有生活／其他支出，因此必須人工確認才重算。此處不寫入收支，不自動扣款。")
    with policies:
        st.subheader("保單清冊｜定額給付登錄")
        st.caption("每份虛構契約一列，涵蓋多個風險；只記已確認的單次定額給付。實支實付、日額、分期／月給付或條件不明留空，不自動合計。")
        rows=[{"成員代號":r["member"],"保單代號":r["label"],"狀態":STATE[s["states"][r["id"]]],
               "年保費":money(None if r["annual_premium"] is None else num(r["annual_premium"])),
               "人工檢核":r["checked"] or "—","保障截止日":r["end"] or "未填／不定期",**{k:money(None if r["benefits"][k] is None else num(r["benefits"][k])) for k in RISKS}} for r in p["policies"]]
        if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
        byid={r["id"]:r for r in p["policies"]}
        key=st.selectbox("編輯或新增保單",[None,*byid],format_func=lambda v:"＋ 新增虛構保單" if v is None else byid[v]["member"]+"｜"+byid[v]["label"],key="ins_choose_policy")
        q=byid.get(key,{})
        wkey="ins_pol_"+epoch+"_"+str(key)
        with st.form(wkey):
            c1,c2=st.columns(2)
            member=c1.text_input("虛構成員代號",q.get("member","示範成員 A"),max_chars=40)
            label=c2.text_input("虛構保單代號",q.get("label",""),max_chars=40)
            status=st.selectbox("狀態",STATUSES,index=STATUSES.index(q.get("status",STATUSES[1])))
            cols=st.columns(3)
            start=cols[0].text_input("起始日 YYYY-MM-DD",field_value(q.get("start")))
            end=cols[1].text_input("截止日（可空；不確定選待核對）",field_value(q.get("end")))
            checked=cols[2].text_input("人工檢核日 YYYY-MM-DD",field_value(q.get("checked")))
            premium=st.text_input("年保費（元；未知留空）",field_value(q.get("annual_premium")))
            st.caption("以下每個欄位填可獨立用於該風險的單次定額給付；0 表示人工確認無該項保障，空白表示未知／不可量化。")
            benefits={}
            for k in RISKS:benefits[k]=st.text_input(k+"｜假設定額給付（元）",field_value(q.get("benefits",{}).get(k)),key=wkey+k)
            confirmed=st.checkbox("確認僅虛構資料；已核對金額、期間和狀態（非實際理賠認定）")
            submit=st.form_submit_button("儲存保單清冊",type="primary")
        if submit:
            if not confirmed:st.error("請先確認資料僅為虛構及欄位正確。")
            else:
                def action():
                    row=dict(member=member.strip(),label=label.strip(),status=status,start=start.strip() or None,end=end.strip() or None,
                             checked=checked.strip() or None,annual_premium=opt_amount(premium,"年保費"),
                             benefits={k:opt_amount(v,k) for k,v in benefits.items()})
                    if key:row["id"]=key
                    return save_policy(m,row)
                attempt(action,"已更新虛構保單規劃")
        if key and st.checkbox("確認移除此虛構保單",key="ins_delete_policy_"+str(key)):
            if st.button("刪除保單紀錄",key="ins_del_policy"):attempt(lambda:remove(m,"policies",key),"已移除保單紀錄")
    with scenarios:
        st.subheader("家庭風險壓力試算")
        st.caption("每個成員／事件獨立試算。需求＝每月淨缺口 × 月數＋額外一次性支出；扣除可動用資源與該事件可估計的定額給付。請勿重複計入房貸、教育費、保單給付或目標專款。")
        byid={r["id"]:r for r in p["scenarios"]}
        key=st.selectbox("選擇情境",[None,*byid],format_func=lambda v:"＋ 新增風險情境" if v is None else byid[v]["member"]+"｜"+byid[v]["risk"],key="ins_choose_scenario")
        q=byid.get(key,{})
        wkey="ins_scenario_"+epoch+"_"+str(key)
        with st.form(wkey):
            member=st.text_input("虛構成員代號（須與保單相同）",q.get("member","示範成員 A"),max_chars=40)
            risk=st.selectbox("事件種類",RISKS,index=RISKS.index(q.get("risk",RISKS[0])))
            c1,c2=st.columns(2)
            gap=c1.number_input("每月淨資金缺口（元）",min_value=0.,value=float(q.get("monthly_gap",0)),step=1000.)
            periods=c2.number_input("持續月數",min_value=0,max_value=600,value=int(q.get("months",12)),step=1)
            oneoff=st.number_input("未列入月缺口的額外一次性支出（元）",min_value=0.,value=float(q.get("oneoff",0)),step=10000.)
            available=st.number_input("此情境可動用資產（元；扣專款及不可動用部分）",min_value=0.,value=float(q.get("available",0)),step=10000.)
            other=st.number_input("其他獨立可支應資源（元；不含上列及清冊定額給付）",min_value=0.,value=float(q.get("other",0)),step=10000.)
            verified=st.checkbox("我已檢查期間、收入損失、來源可用性與重複計算（仍是虛構情境）",value=q.get("confirmed",False))
            submit=st.form_submit_button("儲存情境並計算",type="primary")
        if submit:
            row=dict(member=member.strip(),risk=risk,monthly_gap=str(gap),months=int(periods),oneoff=str(oneoff),
                     available=str(available),other=str(other),confirmed=verified)
            if key:row["id"]=key
            attempt(lambda:save_scenario(m,row),"已儲存家庭風險情境")
        if key and st.checkbox("確認刪除此情境",key="ins_delete_scenario_"+str(key)):
            if st.button("刪除情境",key="ins_del_scenario"):attempt(lambda:remove(m,"scenarios",key),"已移除試算情境")
        with st.expander("情境設計指南"):
            st.markdown("""- **身故**：剩餘家庭生活差額、未重複計算的債務與教育需求。\n- **重大傷病**：停工後收入缺口、自付與照護支出。\n- **醫療**：特定事件自付額及所得中斷；實支實付依條款另行核對。\n- **失能**：照護與收入缺口期間，避免將月給付當作一次定額。\n- **長照**：照護費及家庭負擔，期間與服務需求由情境自行設定。""")
    with review:
        st.subheader("年度家庭保障檢視")
        st.write("最近人工檢視："+(s["review_date"] or "尚未記錄"))
        if s["review_due"]:st.warning("待安排年度檢視，或保險規劃已修改。")
        if s["expiries"]:
            st.warning("90 日內保障截止日：請人工查核續保／到期條件。")
            st.dataframe(pd.DataFrame([{"成員":r["member"],"保單代號":r["label"],"截止日":r["end"]} for r in s["expiries"]]),hide_index=True)
        check=st.checkbox("已核對虛構家庭需求、保障條款假設、保費與日期；沒有真實客戶資料",key="ins_review_confirm_"+epoch)
        if st.button("標記今日完成情境檢視",disabled=not check,key="ins_mark_review"):
            attempt(lambda:mark_review(m,today,check),"已記錄人工檢視日期")
        st.caption("本頁只有人工檢視與到期提示，未傳送通知、未建立真實客戶 CRM 或使用醫療資料。")
        st.subheader("2027 專業學習與產品路線")
        st.table(pd.DataFrame([
            ["Q1","人身保險業務員","保障需求、契約與條款、需求分析"],
            ["Q2","財產保險業務員","家庭財產風險與檢視流程"],
            ["Q3","理財規劃人員／投資型保險資格","家庭財務規劃、適合度與風險辨識"],
            ["Q4","外幣保險資格／信託相關知識","匯率、傳承需求與法遵"]],columns=["建議階段","學習方向","網站下一步"]))
        st.caption("為學習計畫，並非考試時程。請依公會／主管機關當期公告核對資格、測驗與登錄。")
        st.markdown("[保險業務員管理規則](https://law.fsc.gov.tw/LawContent.aspx?id=FL006761) · [保險業招攬及核保理賠辦法](https://law.fsc.gov.tw/LawContent.aspx?id=FL006828) · [個人資料保護法](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=I0050021)")
        with st.expander("Insurance Agent 決策快照（未連接 LLM）"):
            st.json(committee_facts(s))
