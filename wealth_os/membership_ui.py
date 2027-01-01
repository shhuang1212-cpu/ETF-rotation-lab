"""Guided fictional multi-member sandbox; does not gate other legacy app pages."""
from hashlib import sha256
from . import membership as mem, governance as policy, committee as c
from .family_advisor import money
from .sandbox_session import ensure_members, SandboxInitializationError
from .navigation_ui import navigate

HOME = "家庭空間"
PROFILE = "我的目標與顧問偏好"
LINE = "LINE 私聊預覽"
MEMBERS = "家庭成員管理"


def _clear_session(st):
    for key in list(st.session_state):
        if str(key).startswith("member7_work_"):
            del st.session_state[key]
    st.session_state.pop("member7_token", None)


def _refresh(st, message):
    st.session_state["member7_flash"] = message
    st.rerun()


def render(today, metrics, *, st=None, now=None):
    if st is None:
        import streamlit as st
    now = c.utc(now)
    st.title("多會員與個人化管理")
    st.caption("Phase 7｜V0.30.0 · 選擇示範身分 → 設定自己的目標 → 試用 LINE")
    st.info("此頁為獨立虛構會員沙盒；不是正式登入或全站權限保護。請勿輸入真實客戶資料。其他既有功能仍為原試用環境。")
    try:
        service, reset = ensure_members(st.session_state, today)
    except SandboxInitializationError:
        st.warning("示範會員服務暫時無法載入。請確認修復包完整更新並重啟 App。")
        return
    if reset:
        st.warning("版本更新：已重置不相容的會員及顧問試用資料。請重新選擇身分及授權；其他帳本資料不受影響。")
    if "member7_flash" in st.session_state:
        st.success(st.session_state.pop("member7_flash"))
    token = st.session_state.get("member7_token")
    user = None
    if token:
        try:
            user = service.whoami(token, now)
        except ValueError:
            _clear_session(st)
            st.warning("試用身分已失效，請重新選擇。")
    if user is None:
        st.subheader("1. 選擇想試用的身分")
        st.caption("家庭 A：家庭方案（三種角色）；家庭 B：個人方案（僅戶長）。兩戶資料獨立，B 示範資料未齊。")
        actor = st.selectbox("虛構家庭與角色", mem.DEMO_USERS,
                             format_func=lambda v: mem.NAMES[policy.USERS[v][0]]+"｜"+policy.USERS[v][1],
                             key="member7_select")
        confirmed = st.checkbox("確認僅使用虛構會員", key="member7_confirm")
        if st.button("進入示範空間", disabled=not confirmed, key="member7_enter", use_container_width=True):
            try:
                st.session_state["member7_token"] = service.sign_in(actor, now, confirmed=confirmed)
                _refresh(st, "已進入獨立示範空間。")
            except ValueError as ex:
                st.warning(str(ex))
        return
    prefix = "member7_work_"+sha256(token.encode()).hexdigest()[:16]+"_"
    st.subheader(user["family"]+"｜"+user["role"])
    st.caption("試用方案 "+user["plan"]+"；30 分鐘工作階段，切換身分先離開。")
    if st.button("離開／切換示範身分", key=prefix+"logout"):
        service.sign_out(token, now)
        _clear_session(st)
        _refresh(st, "已離開上一個示範空間。")
        return
    if user["role"] == "子女":
        st.subheader("我的理財學習空間")
        st.write("先了解記帳、儲蓄目標與風險概念；子女示範角色不查看家庭金額、成員私密財務目標或 LINE 私聊。")
        st.markdown("**練習：** 先列出想達成的目標，再思考每月能保留多少零用錢。")
        return
    if user["role"] == "戶長":
        navigate(st,"SaaS 顧問服務整合中心","前往家庭虛構授權","nav9a_member_to_advisor")
    options = [HOME, PROFILE, LINE]
    if user["role"] == "戶長" and user["plan"] == "Family":
        options.append(MEMBERS)
    selected = st.radio("這次想做什麼？", options, horizontal=True, key=prefix+"view")
    try:
        if selected == HOME:
            _home(st, service, token, now, metrics)
        elif selected == PROFILE:
            _profile(st, service, token, now, prefix, metrics)
        elif selected == LINE:
            _line(st, service, token, now, prefix)
        else:
            _members(st, service, token, now, prefix)
        with st.expander("我的試用活動紀錄"):
            audit = service.own_audit(token, now)
            if audit:
                st.dataframe([{"時間": c.utc(x["time"]).astimezone(c.TZ).strftime("%m/%d %H:%M"),
                               "活動": x["event"]} for x in reversed(audit[-20:])],
                             hide_index=True, use_container_width=True)
            else:
                st.caption("尚無活動。")
    except (ValueError, KeyError, TypeError, ArithmeticError) as ex:
        # Only deliberate domain ValueErrors become UI messages. No raw model or traceback.
        st.warning(str(ex) if type(ex) is ValueError else "資料待核對，未產生結果。")
    st.caption("只保留本次瀏覽器工作階段；不寫入帳本、不跨裝置同步、不串接 LINE、不提供正式投資建議。")


def _home(st, service, token, now, metrics):
    s = service.summary(token, now)
    st.subheader("2. 先看家庭重點")
    st.caption(s["family"]+"｜"+s["as_of"]+"｜"+s["quality"]+"｜"+s["snapshot"][:12])
    if "headline" in s:
        metrics(s["headline"])
    else:
        st.info("配偶示範角色只顯示檢核狀態，不顯示家庭財務金額或原始帳本。")
    n = s["counts"]
    metrics([("已知優先風險", str(n["danger"])), ("資料待核對", str(n["unknown"])), ("待檢視", str(n["warning"]))])
    for item in s["topics"]:
        with st.container(border=True):
            st.markdown("**"+item["label"]+"**")
            st.write(item["status"])
    st.caption("沿用家庭財富治理中心的唯讀檢核引擎；與實際帳本完全分開。")


def _profile(st, service, token, now, prefix, metrics):
    p = service.profile(token, now)
    g = service.goal(token, now)
    st.subheader("2. 設定自己的小目標")
    metrics([("目標金額", money(g["target"])), ("尚差金額", money(g["gap"])),
             ("平均每月名目準備額", money(g["monthly"]))])
    st.progress(g["percent"]/100)
    st.caption(f"已登記 {g['percent']:.1f}%｜不含報酬、通膨或實際現金流驗證。非資金分配或投資指令。")
    kind = st.selectbox("我想達成的目標", mem.GOALS, index=mem.GOALS.index(p["goal"]), key=prefix+"goal")
    target = st.number_input("目標金額（虛構 NT$）", 1, 100_000_000, p["target"], step=1000, key=prefix+"target")
    saved = st.number_input("已經準備的金額（虛構 NT$）", 0, 100_000_000, p["saved"], step=1000, key=prefix+"saved")
    months = st.number_input("還有幾個月", 1, 360, p["months"], key=prefix+"months")
    st.subheader("希望未來 AI 怎麼協助我？")
    focus = st.selectbox("最想了解的主題", mem.FOCUS, index=mem.FOCUS.index(p["focus"]), key=prefix+"focus")
    style = st.radio("回覆方式", mem.STYLE, index=mem.STYLE.index(p["style"]), horizontal=True, key=prefix+"style")
    with st.expander("其他偏好（非風險適合度評估）"):
        risk = st.selectbox("我想多了解的風險方向", mem.RISK, index=mem.RISK.index(p["risk"]), key=prefix+"risk")
    agree = st.checkbox("確認只儲存自己的虛構設定", key=prefix+"save_agree")
    if st.button("儲存我的目標與偏好", disabled=not agree, key=prefix+"save", use_container_width=True):
        service.save_profile(token, dict(focus=focus, style=style, risk=risk, goal=kind,
                             target=target, saved=saved, months=months), now, confirmed=agree)
        _refresh(st, "已儲存個人設定，不會更改家庭帳本。")


def _members(st, service, token, now, prefix):
    st.subheader("2. 管理家庭示範成員")
    st.caption("戶長管理啟用狀態；不能讀取配偶的私人目標。停用會取消其試用工作階段與 LINE 綁定。重新啟用不會恢復綁定。")
    rows = service.members(token, now)
    for row in rows:
        with st.container(border=True):
            st.markdown("**"+row["role"]+"｜"+("已啟用" if row["active"] else "已停用")+"**")
            st.caption({"戶長":"家庭摘要、個人目標、成員設定", "配偶":"簡要家庭檢核、自己的目標", "子女":"教育唯讀"}[row["role"]])
    role = st.selectbox("要調整哪位成員？", mem.ROLES[1:], key=prefix+"role")
    active = next(x["active"] for x in rows if x["role"] == role)
    agree = st.checkbox("確認變更此虛構成員狀態", key=prefix+"member_agree_"+role)
    if st.button(("停用" if active else "啟用")+"成員", disabled=not agree, key=prefix+"member_change_"+role):
        service.set_member(token, role, not active, now, confirmed=agree)
        _refresh(st, "示範成員狀態已更新。")


def _line(st, service, token, now, prefix):
    st.subheader("3. 試用私人 LINE 綁定")
    st.caption("這裡是本機一次性綁定碼與白名單問句測試。沒有 LINE 登入、真實帳號、生成式 AI 或訊息發送。")
    identity = service.binding(token, now)
    if identity is None:
        st.info("尚未綁定。先選擇虛構 LINE 身分並產生 5 分鐘有效的綁定碼。")
        ident = st.selectbox("虛構 LINE 身分", mem.IDENTITIES, key=prefix+"identity")
        agree = st.checkbox("確認模擬本人私聊", key=prefix+"bind_agree")
        if st.button("產生一次性綁定碼", disabled=not agree, key=prefix+"issue"):
            code = service.issue_binding(token, ident, now, confirmed=agree)
            st.success("試用碼："+code+"（本次顯示；請記下，5 分鐘內使用）")
        code = st.text_input("輸入剛才的試用碼", value="", max_chars=8, key=prefix+"code")
        if st.button("模擬私聊驗證", disabled=not agree or len(code)!=8, key=prefix+"redeem"):
            service.redeem_binding(token, ident, code, now, channel="private", confirmed=agree)
            _refresh(st, "已完成虛構私人綁定，並未連接 LINE。")
        return
    st.success("虛構私人綁定已完成："+identity)
    question = st.selectbox("想問未來的 AI 家庭顧問什麼？", list(mem.QUESTIONS), key=prefix+"question")
    agree = st.checkbox("同意本次僅顯示本人虛構資料", key=prefix+"query_agree")
    if st.button("預覽回答", disabled=not agree, key=prefix+"ask", use_container_width=True):
        result = service.line_preview(token, identity, question, now, channel="private", confirmed=agree)
        data = result["data"]
        with st.container(border=True):
            st.markdown("**家庭財富管家｜"+result["family"]+"**")
            st.caption("虛構私聊 · "+result["as_of"])
            if mem.QUESTIONS[question]=="goal":
                st.write(data["goal"]+"｜已準備 "+money(data["saved"])+" / "+money(data["target"]))
                st.write("名目缺口 "+money(data["gap"])+"；平均每月 "+money(data["monthly"]))
            elif mem.QUESTIONS[question]=="preferences":
                st.write("主題："+data["focus"]+"；回覆："+data["style"]+"；風險關注："+data["risk"])
            else:
                st.write("資料狀態："+data["quality"])
                for item in data["topics"]:
                    st.write(item["label"]+"｜"+item["status"])
            st.caption("僅呈現固定規則結果；未經正式身分驗證，未送出至 LINE。")
    with st.expander("解除虛構綁定"):
        ok = st.checkbox("確認解除本人的虛構綁定", key=prefix+"unlink_agree")
        if st.button("解除綁定", disabled=not ok, key=prefix+"unlink"):
            service.unlink(token, now, confirmed=ok)
            _refresh(st, "綁定已解除，舊身分不能再查詢。")
