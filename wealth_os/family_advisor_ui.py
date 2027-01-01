"""Phase 4 guided UI. Read-only, no account writes or background messages."""
from . import committee as c, family_advisor as a

TITLE="AI 家庭顧問團"
DEMO="獨立虛構示範家庭"
LINKED="目前試用帳本（唯讀）"
OVERVIEW="本次重點與複核清單"
COMPARE="比較同一筆資金用途"

def render(m,today,epoch,metrics,*,st=None):
    if st is None:
        import streamlit as st
    st.title(TITLE)
    st.caption("Phase 4｜V0.25.0 · 先看重點 → 查看顧問依據 → 比較資金情境")
    st.info("四種理財思想的規則式檢核，不是本人或生成式 AI 顧問。僅供虛構家庭研究，不提供正式投資、保險或稅務建議，不執行交易或寫入帳本。")
    mode=st.radio("資料來源",[DEMO,LINKED],horizontal=True,key="advisor4_mode")
    if mode==LINKED:
        if not st.checkbox("確認目前試用帳本僅含虛構資料，允許唯讀整合",key="advisor4_link_"+str(epoch)):
            st.info("勾選確認後，才會讀取目前帳本的跨模組資料。")
            return
        model=m
        evidence=st.session_state.get("committee_research_evidence")
    else:
        demo_key="advisor4_demo"
        cached=st.session_state.get(demo_key)
        if not cached or cached["date"]!=today:
            cached={"date":today,"model":c.demo(today,today+"T04:00:00+00:00")}
            st.session_state[demo_key]=cached
        model=cached["model"]
        evidence=None
    try:
        r,f=a.build(model,today,evidence)
    except (ValueError,TypeError,KeyError,ArithmeticError) as ex:
        st.warning("跨模組資料尚未能完成核對。請回原功能檢查格式、日期與設定。")
        return
    key="advisor4_"+mode+"_"+today+"_"+str(epoch)+"_"+c.digest(r)[:20]
    metrics(r["headline"])
    st.caption("同一家庭快照｜"+today+"｜"+mode+"｜IPS v"+str(r["ips_version"])+"｜資料指紋 "+r["source_hash"][:12])
    view=st.radio("這次想做什麼？",[OVERVIEW,COMPARE],horizontal=True,key="advisor4_view")
    if view==COMPARE:
        st.subheader("如果這筆錢有三種用途？")
        st.caption("假設一筆尚未編列、已在第一層現金內的資金。三個情境各自從同一快照出發，不加總，不假設借貸或出售其他資產。")
        amount=st.number_input("單筆虛構金額（NT$）",0.,1e12,100000.,step=10000.,key=key+"_amount")
        if not st.checkbox("確認這只是虛構金額，並未安排於其他專款",key=key+"_scenario"):
            st.info("確認後才顯示比較。")
            return
        if amount<=0:
            st.info("請輸入大於零的單筆金額。")
            return
        try:q=a.compare(model,f,amount,confirmed=True)
        except (ValueError,TypeError,KeyError,ArithmeticError):
            st.warning("情境無法完成，請核對現金、退休及策略設定。")
            return
        import pandas as pd
        rows=[]
        for v in q["scenarios"]:
            z=v["impact"]
            rows.append({"情境":v["label"],"複核狀態":v["status"],"第一層現金":a.money(z["cash_after"]),
                         "護城河":a.fmt(z["runway_after"]," 月"),
                         "退休30年足額情境":a.fmt(None if z["retirement_mc_after"] is None else float(z["retirement_mc_after"])*100,"%")})
        st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
        st.caption("ETF 模擬僅扣現金防禦池，不推算成交後報酬、配置與風險；人生體驗視為無回收支出，沿用同路徑退休敏感度。保留現金是比較基準，不代表已通過所有檢核。")
        for q in q["scenarios"][1:]:
            with st.expander(q["label"]+"｜"+q["status"],expanded=True):
                for field,label in (("veto","已知阻擋"),("unknown","待核對"),("conditions","其他複核條件")):
                    if q[field]:
                        st.markdown("**"+label+"**")
                        for msg in q[field]: st.write("• "+msg)
                if q.get("cooling_hours"):st.caption(f"既有委員會規則的冷靜期參考：{q['cooling_hours']} 小時；本頁不建立冷靜期紀錄。")
                if not any(q[k] for k in ("veto","unknown","conditions")):st.caption("未發現本情境的列入條件異常；不是核准或交易指令。")
        st.caption("完整提案與正式的虛構審議紀錄請到「AI 投資委員會｜CFA Agent」；本頁不選出最佳用途。")
        return
    st.subheader("先處理最重要的事")
    n=r["counts"]
    if n["danger"]: st.warning(f"{n['danger']} 項已知缺口或底線異常，先複核風險。")
    elif n["unknown"]: st.info(f"{n['unknown']} 項資料待核對；先補證據，再討論資金用途。")
    elif n["warning"]: st.info(f"{n['warning']} 項值得安排檢視。")
    else: st.info("目前列入的檢核未產生待辦；不代表整體家庭財務安全。")
    reviewed=[]
    def task_card(task):
        with st.container(border=True):
            st.markdown("**"+task["status"]+"｜"+task["label"]+"**")
            st.write(task["action"])
            st.caption(task["evidence"])
            st.caption("左側選單 → "+task["page"])
            if st.checkbox("已閱讀／待至原功能複核",key=key+"_read_"+task["code"]):
                reviewed.append(task["code"])
    for item in r["tasks"][:3]:task_card(item)
    if len(r["tasks"])>3:
        with st.expander(f"查看其他 {len(r['tasks'])-3} 項待辦"):
            for item in r["tasks"][3:]:task_card(item)
    st.caption(f"本次閱讀 {len(reviewed)}/{len(r['tasks'])} 項；勾選只記住本次畫面，不解除風險、不改原帳本。")
    st.download_button("下載本次複核清單（未加密，限虛構）",a.report_text(r,mode,reviewed),
                       "家庭顧問團_虛構複核清單.md","text/markdown",key=key+"_download")
    st.subheader("四種顧問視角")
    for lens,title,description in a.LENSES:
        checks=[v for v in r["checks"] if v["lens"]==lens]
        open_n=sum(v["level"]!="ready" for v in checks)
        with st.expander(title+f"｜{open_n} 項待複核"):
            st.caption(description)
            for task in checks:
                st.markdown("**"+task["label"]+"｜"+task["status"]+"**")
                st.write(task["evidence"])
                if task["level"]!="ready":st.caption("原功能 → "+task["page"])
    st.caption("查看同一筆金額的情境時，選擇上方「比較同一筆資金用途」。")
