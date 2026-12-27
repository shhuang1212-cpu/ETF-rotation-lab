"""Streamlit view for the read-only household checkup."""
from datetime import date,timedelta
import streamlit as st
import pandas as pd
from .checkup import build_checkup,render_html,RISK_QUESTIONS

def checkup_page(m,today,metrics):
    st.title("家庭財務健檢報告")
    st.caption("Phase 1.6A｜家庭財務資料聚合、風險檢核與年度改善清單")
    st.warning("只使用虛構資料；報告不改寫帳本，不構成正式保障、投資適合度或退休安全認定。")
    a,b,c=st.columns([1,1,1])
    basis=a.radio("收支基準",["budget","actual"],format_func=lambda x:"月度預算" if x=="budget" else "實際月結",horizontal=True,key="checkup_basis")
    expected=today[:7] if basis=="budget" else (date.fromisoformat(today).replace(day=1)-timedelta(days=1)).strftime("%Y-%m")
    months=sorted({expected,*[q["month"] for q in m["budgets" if basis=="budget" else "actuals"]]},reverse=True)
    month=b.selectbox("收支月份",months,index=months.index(expected),key="checkup_month_"+basis)
    cap=c.number_input("單一代號集中度參考（%）",min_value=1.,max_value=100.,value=40.,step=5.,key="checkup_concentration")
    with st.expander("風險意願自述（選填，不作適合度判定）"):
        answers={}
        cols=st.columns(2)
        for i,(k,(label,opts)) in enumerate(RISK_QUESTIONS.items()):
            answers[k]=cols[i%2].selectbox(label,opts,key="checkup_risk_"+k)
        st.caption("只作本次報告的自述欄位，不寫入家庭帳本。不輸入姓名、聯絡方式或個人證照資料。")
    report=build_checkup(m,today,month,basis,answers,str(cap))
    state=report["overall"]
    msg=f"整體檢核｜{report['overall_label']} · 符合本版資料盤點條件 {report['assessed']} / 5 構面"
    if state=="danger":st.error(msg)
    elif state=="warning":st.warning(msg)
    elif state=="unknown":st.info(msg)
    else:st.success(msg)
    st.caption(f"報告日 {today}｜估值快照 {report['oldest'] or '未登記'} ～ {report['newest'] or '未登記'}｜{'已記錄有效人工盤點' if report['reviewed'] else '尚無有效整戶人工盤點'}。資料盤點比率不是風險或健康分數。")
    metrics([(x["項目"],x["數值"]) for x in report["headline"]])
    st.subheader("五大構面")
    cols=st.columns(5)
    for col,q in zip(cols,report["sections"]):
        col.markdown("**"+q["name"]+"**")
        status=q["status"]
        if status=="danger":col.error(q["status_label"])
        elif status=="warning":col.warning(q["status_label"])
        elif status in ("unknown","na"):col.info(q["status_label"])
        else:col.success(q["status_label"])
        col.caption("已達盤點條件" if q["complete"] else "資料仍待核對")
    tabs=st.tabs([q["name"] for q in report["sections"]])
    for tab,q in zip(tabs,report["sections"]):
        with tab:
            st.caption(q["status_label"]+"｜以目前登記資料計算")
            st.dataframe(pd.DataFrame(q["rows"]),hide_index=True,use_container_width=True)
            if q["detail"]:st.dataframe(pd.DataFrame(q["detail"]),hide_index=True,use_container_width=True)
    st.subheader("風險意願與客觀承擔能力")
    st.dataframe(pd.DataFrame(report["risk"]),hide_index=True,use_container_width=True)
    st.caption(report["risk_note"])
    st.subheader("年度改善與核對清單")
    if report["actions"]:
        st.dataframe(pd.DataFrame([{"構面":a["area"],"狀態":a["status"],"待辦事項":a["task"]} for a in report["actions"]]),hide_index=True,use_container_width=True)
    else:st.info("未產生待辦；仍需持續核對資料。")
    content=render_html(report)
    st.download_button("下載家庭財務健檢報告（HTML，可列印為 PDF）",content,file_name=f"家庭財務健檢報告_{today}.html",mime="text/html",type="primary",key="checkup_download")
    st.caption("下載後用瀏覽器開啟，按 Ctrl+P／列印可另存 PDF。匯出不加密，只限虛構資料。完整退休模擬、契約級風控、正式適合度與稅務評估尚未完成。")
