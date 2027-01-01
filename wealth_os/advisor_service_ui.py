"""Phase 8 guided UI: owner consent, advisor queue, separate operations simulation."""
from datetime import date,timedelta
from hashlib import sha256
from . import advisor_service as svc, membership as mem, governance as policy, committee as c
from .family_advisor import money
from .navigation_ui import navigate
from .sandbox_session import ensure_advisor, SandboxInitializationError

OWNER = "家庭授權"
WORK = "顧問／營運工作台"


def _refresh(st, message):
    st.session_state["advisor8_flash"]=message
    st.rerun()


def _clear(st):
    for key in list(st.session_state):
        if str(key).startswith("advisor8_work_"):
            st.session_state.pop(key,None)
    st.session_state.pop("advisor8_token",None)


def render(today, metrics, *, st=None, now=None):
    if st is None:
        import streamlit as st
    now=c.utc(now)
    st.title("SaaS 顧問服務整合中心")
    st.caption("Phase 8｜V0.30.0 · 家庭授權 → 顧問追蹤 → 營運試算")
    st.info("僅供虛構服務演練。不是正式登入、個資授權、專業財務顧問、LINE 串接或訂閱收費。請勿輸入任何真實客戶資料。")
    try:
        members, service, member_reset, advisor_reset = ensure_advisor(st.session_state, today)
    except SandboxInitializationError:
        st.warning("示範顧問服務暫時無法載入。請確認修復包完整更新並重啟 App。")
        return
    if member_reset:
        st.warning("版本更新：已重置不相容的會員及顧問試用資料。請至「多會員與個人化管理」重新進入示範身分，再回此頁授權。其他帳本資料不受影響。")
    elif advisor_reset:
        st.warning("已重置不相容的顧問試用資料。請重新授權／進入工作台；會員與其他帳本資料不受影響。")
    if "advisor8_flash" in st.session_state:
        st.success(st.session_state.pop("advisor8_flash"))
    mode=st.radio("這次想做什麼？",(OWNER,WORK),horizontal=True,key="advisor8_mode")
    token=st.session_state.get("advisor8_token")
    if mode==OWNER:
        if token:
            try:service.sign_out(token,now)
            except ValueError:pass
            _clear(st)
        _owner(st,service,members,st.session_state.get("member7_token"),now)
        return
    user=None
    if token:
        try:user=service.whoami(token,now)
        except ValueError:
            _clear(st)
            st.warning("試用身分已到期，請重新選擇。")
    if not user:
        st.subheader("選擇示範工作身分")
        actor=st.selectbox("虛構角色",list(svc.ACTORS),format_func=lambda a:svc.ACTORS[a],key="advisor8_actor")
        agree=st.checkbox("確認僅用虛構情境",key="advisor8_enter_agree")
        if st.button("進入工作台",disabled=not agree,key="advisor8_enter",use_container_width=True):
            try:
                st.session_state["advisor8_token"]=service.sign_in(actor,now,confirmed=agree)
                _refresh(st,"已進入虛構工作台。")
            except ValueError as ex:st.warning(str(ex))
        return
    prefix="advisor8_work_"+sha256(token.encode()).hexdigest()[:16]+"_"
    st.subheader(user["name"])
    st.caption("30 分鐘工作階段；不同角色先離開再切換。")
    if st.button("離開／切換工作身分",key=prefix+"exit"):
        service.sign_out(token,now)
        _clear(st);_refresh(st,"已離開上一個工作身分。")
        return
    try:
        if user["role"]=="營運":
            _operations(st,service,token,now,prefix,metrics)
        else:
            _advisor(st,service,token,now,prefix,metrics)
    except (ValueError, TypeError, KeyError, ArithmeticError) as ex:
        st.warning(str(ex) if type(ex) is ValueError else "資料待核對，未產生結果。")
    st.caption("不寫入正式帳本、不跨裝置同步、不發送訊息。試用資料可能於工作階段重置。")


def _owner(st,service,members,token,now):
    st.subheader("1. 由家庭決定分享哪些資料")
    if not token:
        st.info("請先以任一示範家庭的戶長進入，再回此頁設定虛構授權。")
        navigate(st,"多會員與個人化管理","前往多會員示範空間","nav9a_advisor_to_member",primary=True)
        return
    try:user=members.whoami(token,now)
    except ValueError:
        st.info("Phase 7 試用身分已失效，請重新進入。")
        navigate(st,"多會員與個人化管理","重新選擇示範身分","nav9a_advisor_expired",primary=True)
        return
    if user["role"]!="戶長":
        st.info("目前是 "+user["role"]+"。僅示範戶長能設定本戶授權。")
        navigate(st,"多會員與個人化管理","前往切換示範身分","nav9a_advisor_role",primary=True)
        return
    prefix="advisor8_owner_"+sha256(token.encode()).hexdigest()[:16]+"_"
    st.markdown("**"+user["family"]+"｜戶長**")
    st.caption("僅分享五大健檢構面狀態、檢核摘要與前三項待辦的授權當日快照；不分享家庭金額、帳本、個人目標、帳號及 LINE 身分。")
    try:
        cases=service.owner_cases(token,now)
        if cases:
            st.subheader("目前有效的授權")
            for case in cases:
                with st.container(border=True):
                    st.markdown("**"+svc.ADVISORS[case["advisor"]]+"｜"+case["scope"]+"**")
                    st.caption("快照 "+case["summary"]["as_of"]+"｜到期 "+c.utc(case["expires"]).astimezone(c.TZ).strftime("%m/%d %H:%M"))
                    for task in case.get("tasks",[]):
                        st.write(task["label"]+"｜"+task["state"]+("｜"+task["due"] if task["due"] else ""))
                    scheduled=[t for t in case.get("tasks",[]) if t["state"]==svc.STATES[1] and t["due"]>=c.local_day(now)]
                    if scheduled:
                        # Fixed scheduled-task options only; always recheck consent and binding at preview.
                        task_id=st.selectbox("預覽哪項私人提醒？",[x["id"] for x in scheduled],
                                             format_func=lambda k:next(t["label"] for t in scheduled if t["id"]==k),
                                             key=prefix+case["id"]+"_reminder")
                        ok=st.checkbox("確認僅做本人的虛構私聊預覽",key=prefix+case["id"]+"_private")
                        if st.button("預覽本人 LINE 提醒",disabled=not ok,key=prefix+case["id"]+"_preview"):
                            try:_render_reminder(st,service.owner_reminder(token,case["advisor"],case["id"],task_id,now,channel="private",confirmed=ok))
                            except ValueError as ex:st.warning(str(ex))
                    agree=st.checkbox("確認撤銷此示範授權",key=prefix+case["id"]+"_revoke_agree")
                    if st.button("撤銷授權",disabled=not agree,key=prefix+case["id"]+"_revoke"):
                        service.revoke(token,case["advisor"],case["id"],now,confirmed=agree)
                        _refresh(st,"已撤銷，舊摘要及追蹤紀錄不再提供。")
                        return
        else:
            st.info("尚未授權任何顧問；工作台不會顯示本戶資料。")
        st.subheader("新增／更新一筆虛構授權")
        advisor=st.selectbox("指定顧問",list(svc.ADVISORS),format_func=lambda a:svc.ADVISORS[a],key=prefix+"advisor")
        scope=st.radio("允許查看的範圍",svc.SCOPES,horizontal=True,key=prefix+"scope")
        period=st.radio("授權有效天數",svc.PERIODS,horizontal=True,key=prefix+"period")
        if any(x["advisor"]==advisor for x in cases):
            st.warning("重新授權會更新快照、移除該顧問舊的追蹤任務，舊授權連結立即失效。")
        agree=st.checkbox("確認本次只分享固定虛構摘要，並同意所選範圍與期限",key=prefix+"grant_agree")
        if st.button("建立示範授權",disabled=not agree,key=prefix+"grant",use_container_width=True):
            service.grant(token,advisor,scope,period,now,confirmed=agree)
            _refresh(st,"已建立限期授權；請切到顧問工作台檢查。")
            return
        with st.expander("本戶服務活動紀錄"):
            _audit(st,service.owner_audit(token,now))
    except ValueError as ex:
        st.warning(str(ex))
    st.caption("此處同意只適用於目前試用情境，不構成正式法律或家庭成員授權。")


def _audit(st,rows):
    if rows:
        st.dataframe([{"時間":c.utc(x["at"]).astimezone(c.TZ).strftime("%m/%d %H:%M"),"身分":x["actor"],"事件":x["event"]}
                      for x in reversed(rows[-20:])],hide_index=True,use_container_width=True)
    else:st.caption("暫無紀錄。")


def _render_reminder(st,r):
    with st.container(border=True):
        st.markdown("**"+r["title"]+"**")
        for line in r["lines"]:st.write(line)
        st.caption(r["delivery"])


def _advisor(st,service,token,now,prefix,metrics):
    st.subheader("2. 今日顧問服務工作台")
    cases=service.advisor_cases(token,now)
    pending=[t for x in cases for t in x.get("tasks",[]) if t["state"]!=svc.STATES[3]]
    due=[t for t in pending if t["due"] and t["due"]<=c.local_day(now)]
    metrics([("有效授權家庭",str(len(cases))),("追蹤待辦",str(len(pending))),("到期／逾期複核",str(len(due)))])
    if not cases:
        st.info("尚無家庭授權。請切換「家庭授權」，由 Phase 7 示範戶長提供限期授權。")
        return
    selected=st.selectbox("選擇已授權家庭",[x["id"] for x in cases],
                           format_func=lambda g:next(x["summary"]["family"]+"｜"+x["scope"] for x in cases if x["id"]==g),
                           key=prefix+"case")
    info=next(x for x in cases if x["id"]==selected)
    item=service.case(token,info["tenant"],selected,now)
    p=prefix+item["id"]+"_"
    s=item["summary"]
    st.markdown("**"+s["family"]+"｜"+item["scope"]+"**")
    st.caption("授權當日快照 "+s["as_of"]+"｜"+s["quality"]+"｜資料指紋 "+s["snapshot"][:12])
    st.caption("到期 "+c.utc(item["expires"]).astimezone(c.TZ).strftime("%m/%d %H:%M")+"；不是即時財務資料。")
    n=s["counts"]
    metrics([("已知優先風險",str(n["danger"])),("資料待核對",str(n["unknown"])),("待檢視",str(n["warning"]))])
    st.markdown("**五大健檢構面**")
    st.caption(s["checkup"]["overall"]+"｜符合本版資料盤點條件 "+str(s["checkup"]["assessed"])+"/5；不是安全或適合度評分。")
    st.dataframe([{"構面":x["name"],"狀態":x["status"]} for x in s["checkup"]["aspects"]],
                 hide_index=True,use_container_width=True)
    st.markdown("**優先複核事項**")
    for t in s["topics"]:
        with st.container(border=True):
            st.markdown("**"+t["label"]+"**")
            st.write(t["status"])
    tasks=item.get("tasks",[])
    if not tasks:
        st.info("本次只授權讀取檢核摘要，無服務追蹤權限或可安排待辦。")
    else:
        st.subheader("安排下一次服務")
        st.dataframe([{"待辦":t["label"],"服務狀態":t["state"],"預計日":t["due"] or "—"} for t in tasks],
                     hide_index=True,use_container_width=True)
        taskid=st.selectbox("選擇待辦",[t["id"] for t in tasks],
                            format_func=lambda k:next(t["label"] for t in tasks if t["id"]==k),key=p+"task")
        task=next(t for t in tasks if t["id"]==taskid)
        rev=p+taskid+"_"+str(task["revision"])+"_"
        status=st.radio("更新服務狀態",svc.TRANSITIONS[task["state"]],horizontal=True,key=rev+"status")
        due=None
        if status in (svc.STATES[1],svc.STATES[2]):
            today=date.fromisoformat(c.local_day(now))
            last=date.fromisoformat(c.local_day(c.utc(item["expires"])))-timedelta(days=1)
            if last<today:
                st.info("授權今日到期，需由戶長重新授權才可安排日期。")
                return
            due=st.date_input("預計複核日期",value=today,min_value=today,max_value=last,key=rev+"due").isoformat()
        agree=st.checkbox("確認僅記錄虛構服務進度，不解除原風險",key=rev+"agree")
        if st.button("儲存服務進度",disabled=not agree,key=rev+"save",use_container_width=True):
            service.update_task(token,item["tenant"],item["id"],taskid,task["revision"],status,due,now,confirmed=agree)
            _refresh(st,"服務進度已更新，原財務檢核狀態不變。")
            return
        if task["state"]==svc.STATES[1] and task["due"]>=c.local_day(now):
            with st.expander("LINE 提醒草稿（未送出）"):
                ok=st.checkbox("確認只生成虛構本人私聊草稿",key=rev+"draft_agree")
                if st.button("建立提醒草稿",disabled=not ok,key=rev+"draft"):
                    _render_reminder(st,service.advisor_reminder(token,item["tenant"],item["id"],taskid,now,channel="private",confirmed=ok))
    with st.expander("本工作身分活動"):
        _audit(st,service.advisor_audit(token,now))


def _pct(x):
    return "待資料" if x is None else f"{float(x)*100:.1f}%"


def _operations(st,service,token,now,prefix,metrics):
    st.subheader("3. SaaS 營運情境試算")
    st.caption("沿用 Phase 2.11 的虛構同月會員模型。所有收入、成本及漏斗都是假設，不讀取授權家庭或帳本。未開通訂閱、支付。")
    x=policy.sample_economics()
    st.markdown("**本月新增付費與服務成本**")
    a,b=st.columns(2)
    with a:
        x["new_pro"]=st.number_input("新增 Pro（戶）",0,10000,x["new_pro"],key=prefix+"new_pro")
        x["cloud"]=st.number_input("雲端成本（NT$）",0,100000000,x["cloud"],step=500,key=prefix+"cloud")
        x["payment"]=st.number_input("金流成本（NT$）",0,100000000,x["payment"],step=100,key=prefix+"payment")
    with b:
        x["new_family"]=st.number_input("新增 Family（戶）",0,10000,x["new_family"],key=prefix+"new_family")
        x["llm"]=st.number_input("AI 成本（NT$）",0,100000000,x["llm"],step=500,key=prefix+"llm")
        x["acquisition"]=st.number_input("獲客成本（NT$）",0,100000000,x["acquisition"],step=500,key=prefix+"acquisition")
    st.caption("示範月價：Free "+str(policy.PRICES["Free"][0])+" 元；Pro "+str(policy.PRICES["Pro"][0])+" 元；Family "+str(policy.PRICES["Family"][0])+" 元。未定正式售價。")
    with st.expander("調整既有會員、服務漏斗（進階）"):
        for key,label in (("pro_stay","續用 Pro"),("pro_upgrade","Pro 升級 Family"),("pro_churn","Pro 流失"),
                          ("family_stay","續用 Family"),("family_down","Family 降級 Pro"),("family_churn","Family 流失"),
                          ("free","免費會員"),("leads","觸及"),("trials","試用"),("appointments","顧問預約"),("consult","服務完成")):
            x[key]=st.number_input(label+"（戶／件）",0,10000,x[key],key=prefix+key)
        x["consult_value"]=st.number_input("單次顧問服務假設收入（NT$）",0,100000000,x["consult_value"],step=500,key=prefix+"consult_value")
        x["isolation_incident"]=st.checkbox("模擬發生資料隔離事件",key=prefix+"isolation")
        x["compliance_incident"]=st.checkbox("模擬發生專業審查事件",key=prefix+"compliance")
    try:r=service.economics(token,x,now)
    except ValueError:
        st.warning("請核對服務漏斗：觸及 ≥ 試用 ≥ 新增付費 ≥ 預約 ≥ 完成；不以假數值補齊。")
        return
    metrics([("情境期末付費家庭",str(r["paid"])+" 戶"),("情境月經常性收入",money(r["mrr"])),("直接營運毛利率",_pct(r["gm"]))])
    metrics([("直接服務成本",money(r["direct_cost"])),("扣獲客成本後差額",money(r["contribution"])),("顧問情境收入（另列）",money(r["consult_revenue"]))])
    st.caption("差額 = MRR − 雲端 − AI − 金流 − 獲客；不含薪資、稅、其他費用或顧問收入，非淨利。")
    st.markdown("**本月虛構服務漏斗**")
    names=("觸及","試用","新增付費","預約","完成")
    denom=max(1,r["funnel"][0])
    for label,n in zip(names,r["funnel"]):
        st.write(label+"｜"+str(n))
        st.progress(n/denom)
    with st.expander("更多營運指標"):
        metrics([("淨收入留存 NRR",_pct(r["nrr"])),("會員流失率",_pct(r["churn"])),
                 ("年化經常收入推算 ARR",money(r["arr"]))])
        st.caption("所有指標皆為單月情境推算，不代表實際經營或未來結果。")
    st.warning("未開放真實收費或客戶上線｜"+r["health"])
    for blocker in r["blockers"]:
        st.write("待驗收："+blocker)
