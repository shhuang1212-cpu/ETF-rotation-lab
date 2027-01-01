"""Streamlit-native, grouped navigation and a progressive-disclosure homepage."""
from . import navigation as nav


def navigate(st, route, label, key, *, primary=False):
    # Streamlit executes on_click before the next render. Do not mutate a widget
    # value after widget creation. Only the canonical route is changed.
    st.button(label, key=key, on_click=nav.go_to, args=(st.session_state, route),
              use_container_width=True, type="primary" if primary else "secondary")


def sidebar(st):
    route = nav.current_route(st.session_state)
    navigate(st, nav.HOME, "我的家庭首頁", "nav9a_open_home", primary=route == nav.HOME)
    active_group = nav.ROUTES[route][1]
    for _, title, entries in nav.GROUPS:
        with st.expander(title, expanded=active_group == title):
            for ident, dest, label in entries:
                navigate(st, dest, label, "nav9a_open_" + ident, primary=route == dest)
    return route


def period_controls(st, m, today):
    """Same period preference on home, detailed overview and checkup.

    Use separate widget keys and durable, non-widget preference; leaving these
    pages may clear Streamlit widget keys but does not clear the preference.
    """
    p = nav.normalize_period(m, today, st.session_state.get(nav.PERIOD_KEY))
    with st.expander("收支期間與資料口徑", expanded=False):
        a, b = st.columns(2)
        with a:
            basis_key = "nav9a_basis_widget"
            if type(st.session_state.get(basis_key)) is not str or st.session_state.get(basis_key) not in nav.BASIS_LABELS:
                st.session_state.pop(basis_key, None)
            basis = st.radio("收支基準", list(nav.BASIS_LABELS),
                             index=list(nav.BASIS_LABELS).index(p["basis"]),
                             format_func=nav.BASIS_LABELS.__getitem__, horizontal=True,
                             key=basis_key)
        options = nav.month_options(m, today, basis)
        k = "nav9a_month_widget_" + basis
        if st.session_state.get(k) not in options or basis != p["basis"]:
            st.session_state.pop(k, None)
        default = p["month"] if basis == p["basis"] and p["month"] in options else nav.expected_month(today, basis)
        with b:
            month = st.selectbox("收支月份", options, index=options.index(default), key=k)
        st.caption("期間只影響收支口徑；資產估值仍使用目前帳本已登記快照，不是該月歷史淨值。實際月結預設上個完整月。")
    period = nav.normalize_period(m, today, {"month": month, "basis": basis})
    st.session_state[nav.PERIOD_KEY] = period
    return period


def source_caption(st, today, period, oldest, newest, reviewed):
    st.caption("目前試用帳本（虛構）｜計算日 " + today + "｜" + period["month"] + " " +
               nav.BASIS_LABELS[period["basis"]] + "｜估值時點 " + (oldest or "未登記") +
               " ～ " + (newest or "未登記") + "｜" +
               ("已記錄有效人工盤點" if reviewed else "尚無有效整戶盤點"))


def _status(st, level, message):
    if level == "danger":
        st.error(message)
    elif level == "warning":
        st.warning(message)
    elif level in ("unknown", "na"):
        st.info(message)
    else:
        st.success(message)


def home(st, m, today, metrics):
    st.title("我的家庭財富")
    st.caption("先掌握家庭現況，再逐步整理、健檢與規劃。")
    p = period_controls(st, m, today)
    try:
        summary = nav.overview(m, today, p, st.session_state.get(nav.CAP_KEY, 40))
    except (ValueError, TypeError, KeyError, ArithmeticError):
        st.warning("目前無法完成快照核對。請回資料頁確認帳本格式及日期，再重新查看。")
        navigate(st, nav.EDIT, "前往核對財務資料", "nav9a_home_invalid", primary=True)
        return
    report = summary["report"]
    source_caption(st, today, p, report["oldest"], report["newest"], report["reviewed"])
    _status(st, report["overall"], "家庭健檢：" + report["overall_label"] +
            "（已達資料盤點條件 " + str(report["assessed"]) + " / 5 構面）")
    metrics(summary["headline"])
    st.caption(f"健檢集中度參考 {nav.concentration(st.session_state.get(nav.CAP_KEY,40)):g}%（在健檢報告進階設定調整）。")
    st.caption("僅顯示登記值及情境；缺漏不等於零，未核對不代表安全。月餘裕不是可直接投入金額。")

    st.subheader("這次先處理什麼？")
    tasks = summary["tasks"]
    if not tasks:
        st.info("本次未列出優先待核對構面；仍可查看完整健檢，不代表家庭已無風險。")
        navigate(st, nav.CHECKUP, "查看完整健檢", "nav9a_home_no_tasks", primary=True)
    else:
        task = tasks[0]
        with st.container(border=True):
            _status(st, task["status"], task["label"] + "｜" + task["name"])
            st.write(task["action"])
            navigate(st, task["route"], "前往" + nav.ROUTES[task["route"]][2],
                     "nav9a_priority_first", primary=True)
        with st.expander("查看其他健檢構面與待辦", expanded=False):
            for task in summary["sections"]:
                if task["key"] == tasks[0]["key"]:
                    continue
                st.markdown("**" + task["name"] + "｜" + task["label"] + "**")
                if task["status"] in ("danger", "unknown", "warning"):
                    st.write(task["action"])
                    navigate(st, task["route"], "查看" + nav.ROUTES[task["route"]][2],
                             "nav9a_priority_" + task["key"])
            navigate(st, nav.CHECKUP, "查看完整健檢與下載報告", "nav9a_home_full_report")
    st.subheader("開始家庭財務規劃")
    cols = st.columns(3)
    for col, (i, (route, title, desc, label)) in zip(cols, enumerate(nav.GUIDE, 1)):
        with col:
            with st.container(border=True):
                st.markdown("**" + str(i) + " · " + title + "**")
                st.write(desc)
                navigate(st, route, label, "nav9a_guide_" + str(i))
    st.caption("顧問、會員及 LINE 仍為獨立虛構演練；不會自動載入此帳本、送出訊息或執行投資。")
