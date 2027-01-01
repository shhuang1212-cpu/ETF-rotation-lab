"""Phase 6: three simple paths. All reviews and dialogue previews remain local."""
from datetime import date, timedelta
import json
from . import family_governance as g, family_advisor as a, committee as c, line_hub as l
from .line_investment_ui import phone_html, CSS

MEETING="本月家庭會議"
GOALS="目標與資金情境"
LINE="LINE 對話預覽"

def render(m,today,epoch,metrics,*,st=None,now=None):
    if st is None:
        import streamlit as st
    now=c.utc(now)
    st.title("家庭財富治理中心")
    st.caption("Phase 6｜V0.27.0 · 看家庭重點 → 討論與複核 → 連結未來 LINE")
    st.info("僅使用虛構資料。複核不代表實際家庭同意、財務執行或專業投資、保險及稅務建議。")
    if "gov6_flash" in st.session_state:st.success(st.session_state.pop("gov6_flash"))
    with st.expander("家庭資料來源（進階）"):
        source=st.radio("家庭快照來源",(g.DEMO,g.LINKED),key="gov6_source")
        link=False
        if source==g.LINKED:
            link=st.checkbox("確認目前試用帳本僅含虛構資料（唯讀）",key="gov6_link_"+str(epoch))
    if source==g.LINKED and not link:
        st.info("確認後才讀取目前試用帳本。");return
    try:
        ctx=g.build(m,today,source,epoch,link,st.session_state.get("committee_research_evidence") if source==g.LINKED else None)
    except (ValueError,KeyError,TypeError,ArithmeticError):
        st.warning("家庭快照未能完整核對，請先到原功能檢查資料。");return
    sn=ctx["snapshot"];state=st.session_state.setdefault("gov6_state",g.empty())
    prefix="gov6_"+sn["scope"][:12]+"_"+sn["fingerprint"][:12]
    metrics(sn["headline"])
    st.caption("同一家庭快照｜"+sn["today"]+"｜"+sn["source"]+"｜IPS v"+str(sn["ips"] or "未啟用")+"｜"+sn["fingerprint"][:12])
    view=st.radio("這次想做什麼？",(MEETING,GOALS,LINE),horizontal=True,key="gov6_view")
    if view==MEETING:
        _meeting(st,state,sn,prefix,now,metrics)
    elif view==GOALS:
        _goals(st,ctx,prefix,metrics)
    else:
        _line(st,ctx,prefix,now)
    st.caption("本頁複核紀錄僅保留於本次工作階段；快照變更須重新複核，不寫入原帳本、不跨裝置同步。")

def _meeting(st,state,sn,prefix,now,metrics):
    st.subheader("先處理家庭最重要的事")
    n=sn["counts"];pr=g.progress(state,sn)
    metrics([("已知優先風險",str(n["danger"])+" 項"),("資料待核對",str(n["unknown"])+" 項"),
             ("本次快照已複核",f"{pr['reviewed']} / {pr['total']}")])
    if n["danger"]:st.warning("有已登記的缺口或底線異常，請先回原功能複核；標記完成不會解除警示。")
    elif n["unknown"]:st.info("部分資料仍待核對，不視為安全。")
    elif n["warning"]:st.info("安排本次檢視；不代表整體風險已解除。")
    else:st.info("本次列入項目暫無待辦；不代表家庭整體安全。")
    if pr["stale"]:st.warning(f"{pr['stale']} 項有舊快照紀錄，需重新核對；不納入本次完成數。")
    def task_card(t):
        r=g.current(state,sn,t["code"])
        with st.container(border=True):
            st.markdown("**"+t["status"]+"｜"+t["label"]+"**")
            st.write(t["action"])
            if r:
                st.caption("複核紀錄："+("舊快照，重新核對" if r["stale"] else r["status"]+"｜"+r["role"]+"｜"+r["due"]))
            st.caption("原功能："+t["page"])
    for t in sn["tasks"][:3]:task_card(t)
    if len(sn["tasks"])>3:
        with st.expander("查看其他 "+str(len(sn["tasks"])-3)+" 項待辦"):
            for t in sn["tasks"][3:]:task_card(t)
    if sn["tasks"]:
        with st.expander("查看全部檢核依據"):
            for t in sn["tasks"]:
                st.markdown("**"+t["label"]+"**")
                st.write(t["evidence"])
        st.subheader("安排本次家庭複核")
        options=[t["code"] for t in sn["tasks"]]
        code=st.selectbox("選擇待辦事項",options,format_func=lambda k:g.task(sn,k)["label"],key=prefix+"_task")
        # Existing selections are used as suggestions only if the same snapshot.
        prior=g.current(state,sn,code)
        prior=prior if prior and not prior["stale"] else None
        role=st.selectbox("由誰複核？",g.ROLES,index=g.ROLES.index(prior["role"]) if prior else 0,key=prefix+"_role_"+code)
        day=date.fromisoformat(sn["today"])
        due=st.date_input("預計複核日期",value=date.fromisoformat(prior["due"]) if prior else day,
                          min_value=day,max_value=day+timedelta(days=365),key=prefix+"_date_"+code)
        status=st.radio("本次討論結果",g.STATES,index=g.STATES.index(prior["status"]) if prior else 0,
                        horizontal=True,key=prefix+"_status_"+code)
        agree=st.checkbox("確認僅記錄虛構家庭討論，不解除原風險",key=prefix+"_agree_"+code)
        if st.button("儲存本次複核紀錄",disabled=not agree,key=prefix+"_save",use_container_width=True):
            try:
                result,created=g.record(state,sn,code,role,due.isoformat(),status,now,expected=sn["fingerprint"],confirmed=agree)
                st.session_state["gov6_state"]=result
                st.session_state["gov6_flash"]="已記錄本次虛構複核，原風險不變。" if created else "相同複核已記錄，未重複建立。"
                st.rerun()
            except ValueError as ex:st.error(str(ex))
    with st.expander("本月家庭會議紀錄與匯出"):
        logs=[dict(時間=c.utc(e["at"]).astimezone(c.TZ).strftime("%Y-%m-%d %H:%M"),事項=e["label"],
                   複核=e["status"],角色=e["role"],預計日期=e["due"],快照="本次" if e["snapshot"]==sn["fingerprint"] else "舊快照")
              for e in reversed(state["events"]) if e["scope"]==sn["scope"] and e["month"]==sn["month"]]
        if logs:st.dataframe(logs,hide_index=True,use_container_width=True)
        else:st.caption("尚無本機複核紀錄。")
        st.download_button("下載虛構會議清單 JSON",g.meeting_report(state,sn),"family_governance_demo.json","application/json",key=prefix+"_download")
        st.caption("未加密；只匯出固定待辦、日期與角色。不含帳戶、金額或實際成員身分。")

def _goals(st,ctx,prefix,metrics):
    sn=ctx["snapshot"];active=[v for v in sn["goals"] if v["active"]]
    st.subheader("家庭目標的資金準備")
    metrics([("計畫中目標",str(len(active))+" 項"),("未來一年含逾期名目缺口",a.money(sn["near_gap"])),
             ("專款資料狀態",sn["goal_quality"])])
    st.caption("只讀取家庭財富總覽已登記目標；專款是原資產內保留，不新增資產。帳本未核對或專款超額時，不宣稱資金已足額。")
    if not active:st.info("尚無計畫中目標。可到家庭財富總覽管理人生里程碑。")
    for v in active[:4]:
        with st.container(border=True):
            st.markdown("**"+v["name"]+"**")
            st.caption(v["kind"]+"｜目標日期 "+v["date"]+"｜"+v["quality"])
            st.write(f"目標 {a.money(v['target'])}｜已登記現金 {a.money(v['cash'])}｜非現金專款 {a.money(v['risk'])}")
            st.write(v["status"]+"｜"+a.money(v["gap"]))
            if v["progress"] is not None and sn["goal_quality"]!="待核對":
                st.progress(min(1.,max(0.,float(v["progress"]))))
                st.caption(f"名目專款準備比例 {float(v['progress']):.1%}；不代表目標已完成。")
            if v["deadline_risk"]:st.warning("期限內仍有非現金專款，需回原功能核對期限錯配。")
    with st.expander("所有目標（含已完成與取消）"):
        if sn["goals"]:st.dataframe([{"目標":v["name"],"類別":v["kind"],"日期":v["date"],"狀態":v["status"]} for v in sn["goals"]],hide_index=True,use_container_width=True)
        else:st.caption("尚無里程碑紀錄")
    st.subheader("同一筆家庭資金有哪幾種用途？")
    st.caption("三個獨立研究情境。假設已在第一層現金內、未安排於其他專款；不累加、不出售資產或新增借貸。")
    amount=st.number_input("虛構金額（NT$）",0.,1e12,100000.,step=10000.,key=prefix+"_amt")
    ok=st.checkbox("確認這是尚未編列的既有虛構現金",key=prefix+"_cashok")
    if ok and amount>0:
        try:
            q=g.scenario(ctx,amount,True,expected=sn["fingerprint"])
            rows=[]
            for v in q["scenarios"]:
                z=v["impact"]
                rows.append({"情境":v["label"],"狀態":v["status"],"第一層現金":a.money(z["cash_after"]),
                             "安全護城河":a.fmt(z["runway_after"]," 月")})
            st.dataframe(rows,hide_index=True,use_container_width=True)
            st.caption("沿用 Phase 4／CFA 計算。ETF 情境不推估成交後報酬、實際配置或風險；保留現金只是基準。")
            with st.expander("查看各情境的阻擋與條件"):
                for v in q["scenarios"][1:]:
                    st.markdown("**"+v["label"]+"｜"+v["status"]+"**")
                    for field,label in (("veto","阻擋"),("unknown","待核對"),("conditions","其他條件")):
                        for msg in v[field]:st.write(label+"："+msg)
        except (ValueError,KeyError,TypeError,ArithmeticError):st.warning("情境無法完成核對；不補填任何數值。")
    elif ok:st.info("請輸入大於零的虛構金額。")

def _line(st,ctx,prefix,now):
    sn=ctx["snapshot"]
    st.subheader("試問未來 LINE 家庭顧問")
    st.caption("本機規則式對話原型：示範五種受控問題及同一家庭快照調用。還沒有生成式 AI、正式 LINE 身分驗證或訊息發送。")
    if sn["source"]!=g.DEMO:
        st.info("LINE 原型僅限獨立示範家庭，請在資料來源切回獨立示範；目前帳本不傳給對話工具。");return
    question=st.selectbox("想討論哪個問題？",list(g.QUESTIONS),key=prefix+"_question")
    with st.expander("試用其他文字（未支援的問題將提示）"):
        custom=st.text_input("改用自己的問句（僅本地，不填個資）",value="",max_chars=200,key=prefix+"_custom")
    query=custom.strip() or question
    req_tool=g.route_question(query)
    if req_tool is None:
        st.info("目前只支援上列五個示範問題；其他問題不產生臆測答案。");return
    req={"tool":req_tool}
    required=True
    if req_tool=="compare":
        amount=st.number_input("同一筆虛構現金（NT$）",0.,1e12,100000.,step=10000.,key=prefix+"_line_amt")
        unassigned=st.checkbox("確認金額是既有且未編列的虛構現金",key=prefix+"_line_cash")
        req.update(amount=amount,unassigned=unassigned)
        required=unassigned and amount>0
    confirm=st.checkbox("確認只做虛構本人私聊預覽",key=prefix+"_line_confirm")
    pkey=c.digest([sn["fingerprint"],req])
    if st.button("模擬向 AI 顧問提問",disabled=not confirm or not required,key=prefix+"_line_btn",use_container_width=True):
        try:
            ans=g.tool_preview(ctx,req,now,expected=sn["fingerprint"],actor=l.OWNER,channel=l.OWNER,confirmed=confirm)
            st.session_state["gov6_reply"]=dict(key=pkey,result=ans)
        except (ValueError,TypeError,KeyError,ArithmeticError):
            st.session_state.pop("gov6_reply",None)
            st.warning("問題或資料未通過核對，沒有產生回答。")
    cached=st.session_state.get("gov6_reply")
    if confirm and required and cached and cached["key"]==pkey:
        ans=cached["result"]
        st.markdown(CSS,unsafe_allow_html=True)
        st.markdown(phone_html(ans["card"]),unsafe_allow_html=True)
        st.caption("規則式回答，快照 "+ans["snapshot"][:12]+"；不是實際 LINE 已送達。")
        with st.expander("未來 LINE 工具契約（進階）"):
            st.download_button("下載虛構卡片 JSON",json.dumps(l.flex(ans["card"]),ensure_ascii=False,indent=2),
                               "family_governance_line_preview.json","application/json",key=prefix+"_line_dl")
            st.caption("只允許固定工具與參數；未經正式 LINE API 驗證。")
    else:st.info("確認並提問後會顯示手機對話卡片。")
