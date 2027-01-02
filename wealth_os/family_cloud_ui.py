"""Isolated authenticated pilot shell; never renders or mutates legacy demo pages."""
from datetime import date
from .family_cloud import FamilyStore,ROLES,FIELDS,parse_amounts,summary,StoreError,SessionExpired,Conflict
from .cloud_store import Login
import time
from uuid import uuid4

PREFIX="wo9b_"
LOGIN=PREFIX+"login"
BINDING=PREFIX+"binding"
SELECTED=PREFIX+"family"
NOTICE=PREFIX+"notice"
DRAFT=PREFIX+"draft_base"
STALE=PREFIX+"draft_stale"
VERSION="0.31.1"

def _reset(st,keep_login=False):
    keep={}
    if keep_login:
        for k in (LOGIN,BINDING):
            if k in st.session_state: keep[k]=st.session_state[k]
    st.session_state.clear()
    for k,v in keep.items(): st.session_state[k]=v

def _change(st,selected=None,notice=None):
    _reset(st,True)
    if selected: st.session_state[SELECTED]=selected
    if notice: st.session_state[NOTICE]=notice
    st.rerun()

def _money(v):
    return "待填寫" if v is None else f"NT$ {v:,}"

def _logout(st,store,login):
    try: store.logout(login)
    except StoreError: pass # Local logout always clears the UI. No refresh token retained.
    _reset(st)
    st.rerun()

def _login(st,store):
    st.title("登入我的家庭")
    st.info("獨立雲端封測｜僅限虛構資料。帳號由管理員建立，暫不開放註冊。")
    with st.form("wo9b_login_form",clear_on_submit=True):
        email=st.text_input("封測帳號 Email")
        pw=st.text_input("密碼",type="password")
        submitted=st.form_submit_button("登入",type="primary",use_container_width=True)
    if submitted:
        try:
            login=store.signin(email,pw)
            # Confirm database migration/authorization before displaying signed-in UI.
            store.list(login)
            _reset(st)
            st.session_state[LOGIN]=login
            st.session_state[BINDING]=store.binding
            st.rerun()
        except StoreError:
            st.error("登入或雲端工作空間驗證未成功。請核對帳號、密碼與封測設定。")

def _select(st,store,login,listing):
    st.title("我的家庭")
    st.caption("選擇要進入的家庭，或建立獨立虛構家庭。")
    for row in listing["families"]:
        with st.container(border=True):
            st.text(row["label"])
            st.caption(ROLES[row["role"]])
            if st.button("進入家庭",key=PREFIX+"enter_"+row["id"],use_container_width=True):
                _change(st,row["id"])
    if not listing["families"]: st.info("目前沒有可進入的家庭。")
    if listing["invitations"]:
        st.subheader("待接受邀請")
        for row in listing["invitations"]:
            with st.container(border=True):
                st.text(row["label"]);st.caption(ROLES[row["role"]]+"｜邀請有效 7 天")
                c,d=st.columns(2)
                with c:
                    if st.button("接受邀請",key=PREFIX+"accept_"+row["id"],type="primary"):
                        store.respond(login,row["id"],True);_change(st,notice="已接受邀請")
                with d:
                    if st.button("拒絕邀請",key=PREFIX+"reject_"+row["id"]):
                        store.respond(login,row["id"],False);_change(st,notice="已拒絕邀請")
    with st.expander("建立新家庭",expanded=not listing["families"] and not listing["invitations"]):
        with st.form("wo9b_create_form",clear_on_submit=True):
            name=st.text_input("虛構家庭名稱",max_chars=40,placeholder="例如：示範家庭 A")
            confirm=st.checkbox("確認僅建立虛構家庭")
            go=st.form_submit_button("建立家庭",type="primary")
        if go:
            if not confirm: st.warning("請先確認虛構資料。")
            else: _change(st,store.create(login,name),notice="家庭已建立")

def _clear_draft(st):
    """Never rebase submitted widget values onto a different snapshot."""
    for key in list(st.session_state):
        if key in (DRAFT, PREFIX+"draft_stamp") or key.startswith(
            (PREFIX+"amount_", PREFIX+"date_", PREFIX+"confirm_")
        ):
            del st.session_state[key]

def _snapshot_view(st,store,login,workspace,today):
    fid=workspace["id"]; snap=workspace["snapshot"]
    values={k:snap[k] if snap else None for k in FIELDS}
    result=summary(values)
    cols=st.columns(3)
    with cols[0]: st.metric("已填資產減負債",_money(result["net"]))
    with cols[1]: st.metric("每月預估餘裕",_money(result["surplus"]))
    with cols[2]: st.metric("現金可覆蓋支出", "待填寫" if result["months"] is None else f"{result['months']:.1f} 月")
    st.caption(f"已填寫 {result['filled']} / {len(FIELDS)} 項｜"+(f"資料日期 {snap['as_of']}｜雲端版本 {snap['revision']}" if snap else "尚未建立雲端快照"))
    st.caption("僅依此快照的金額計算；不等於既有健檢的安全護城河，不代表可投資金額。未知留白，0 代表確認沒有。")
    with st.expander("查看金額明細",expanded=False):
        for k,label in FIELDS.items(): st.write(label+"："+_money(values[k]))
    if workspace["role"]=="viewer":
        _clear_draft(st)
        st.session_state.pop(STALE,None)
        st.info("你可以查看家庭快照，無權編輯或邀請其他成員。")
        return
    rev=snap["revision"] if snap else 0
    st.subheader("更新家庭財務")
    # Require an explicit user action to open a draft. A form submission triggers
    # a fresh server read, but MUST NOT adopt that read's revision.
    identity=(fid,workspace["role"],rev)
    draft=st.session_state.get(DRAFT)
    if (draft is not None and (type(draft) is not tuple or len(draft)!=4 or draft[:3]!=identity)
        or PREFIX+"draft_stamp" in st.session_state):
        _clear_draft(st)
        st.session_state[STALE]=True
        draft=None
    if draft is None:
        if st.session_state.get(STALE):
            st.warning("雲端版本已更新或權限已變更，舊表單未儲存；請核對目前資料後重新開始編輯。")
        else:
            st.caption("核對目前快照後開始編輯。編輯期間將鎖定此版本。")
        if st.button("開始編輯目前版本",key=PREFIX+"start_edit",type="primary"):
            _clear_draft(st)
            st.session_state[DRAFT]=(*identity,uuid4().hex)
            st.session_state.pop(STALE,None)
            st.rerun()
        # No form or submit handler exists on this pass; old events cannot save.
        return
    base_revision=draft[2]
    stamp=f"{fid}_{base_revision}_{draft[3]}"
    st.caption(f"本次編輯基準版本：{base_revision}｜若他人先儲存，必須重新確認。")
    if st.button("取消編輯",key=PREFIX+"cancel_edit_"+stamp):
        _clear_draft(st)
        st.session_state.pop(STALE,None)
        st.rerun()
        return
    with st.form(PREFIX+"snapshot_form_"+stamp):
        as_of=st.date_input("資料日期",value=date.fromisoformat(snap["as_of"]) if snap else today,min_value=date(2000,1,1),max_value=today,key=PREFIX+"date_"+stamp)
        st.markdown("**資產與負債**")
        amounts={}
        for idx,(k,label) in enumerate(FIELDS.items()):
            if idx==4: st.markdown("**每月收支**")
            amounts[k]=st.text_input(label+"（NT$）",value="" if values[k] is None else str(values[k]),placeholder="未知留白",max_chars=13,key=PREFIX+"amount_"+stamp+"_"+k)
        confirmed=st.checkbox("確認為虛構金額，並儲存此版本",key=PREFIX+"confirm_"+stamp)
        submitted=st.form_submit_button("儲存家庭快照",type="primary",use_container_width=True)
    if submitted:
        if not confirmed: st.warning("請先確認虛構金額。")
        else:
            try:
                store.save(login,fid,base_revision,as_of.isoformat(),parse_amounts(amounts),today)
                _change(st,fid,"雲端已確認儲存；已重新讀取")
            except Conflict:
                _change(st,fid,"其他成員已更新，未覆蓋；請重新核對後再儲存。")

def _members(st,store,login,workspace):
    fid=workspace["id"]
    data=store.members(login,fid)
    st.subheader("家庭成員")
    st.caption("戶長管理授權；成員接受邀請後才可進入。編輯者能更新全部快照，檢視者只能查看。")
    st.write("你｜戶長（管理）")
    for row in data["members"]:
        with st.container(border=True):
            st.text(row["email"]);st.caption(ROLES[row["role"]])
            k=PREFIX+"revoke_"+row["id"]
            if st.checkbox("確認移除此成員",key=k+"_confirm"):
                if st.button("移除成員",key=k):
                    store.revoke(login,fid,row["id"],"member");_change(st,fid,"已撤銷成員授權")
    if data["invitations"]:
        st.subheader("尚未接受的邀請")
        for row in data["invitations"]:
            st.text(row["email"]);st.caption(ROLES[row["role"]]+"｜未接受")
            if st.button("取消邀請",key=PREFIX+"cancel_"+row["id"]):
                store.revoke(login,fid,row["id"],"invite");_change(st,fid,"已取消邀請")
    with st.form("wo9b_invite_form",clear_on_submit=True):
        st.markdown("**邀請家庭成員**")
        email=st.text_input("成員已建立的封測 Email")
        role=st.radio("可使用的功能",["viewer","editor"],format_func=lambda x:ROLES[x])
        confirm=st.checkbox("確認允許此帳號於接受邀請後查看家庭快照")
        submit=st.form_submit_button("建立邀請",type="primary")
    if submit:
        if not confirm: st.warning("請先確認分享範圍。")
        else:
            store.invite(login,fid,email,role);_change(st,fid,"已建立站內邀請；尚未發送 Email 或 LINE")

def render(st,store,today):
    # Previous demo widgets/legacy account and different cloud project may never mix.
    if st.session_state.get(BINDING)!=store.binding:
        _reset(st);st.session_state[BINDING]=store.binding
    login=st.session_state.get(LOGIN)
    if type(login) is not Login or time.time()>=login.expires_at:
        if login is not None: _reset(st);st.session_state[BINDING]=store.binding
        _login(st,store);return
    with st.sidebar:
        st.markdown("**◆ AI 家庭財富管理中樞**")
        st.caption(f"V{VERSION}｜獨立雲端封測")
        if st.button("我的家庭",key=PREFIX+"home",use_container_width=True):
            _change(st)
        if st.button("登出",key=PREFIX+"logout",use_container_width=True):
            _logout(st,store,login)
        st.info("只使用虛構資料")
    # Outage at the list API must not cause an automatic rerun loop.
    try:
        listing=store.list(login)
    except SessionExpired:
        _reset(st);st.rerun();return
    except StoreError:
        _reset(st,True)
        st.error("暫時無法驗證家庭工作空間；未顯示任何家庭資料。")
        if st.button("重新連線",key=PREFIX+"retry"): st.rerun()
        return
    try:
        fid=st.session_state.get(SELECTED)
        allowed={f["id"] for f in listing["families"]}
        if fid and fid not in allowed:
            _change(st,notice="目前家庭授權已變更，已返回家庭清單")
            return
        notice=st.session_state.pop(NOTICE,None)
        if notice: st.info(notice)
        if not fid:
            _select(st,store,login,listing);return
        workspace=store.get(login,fid)
        st.title("家庭財務工作空間")
        st.text(workspace["label"])
        st.caption(ROLES[workspace["role"]]+"｜家庭財務封測快照")
        if st.button("返回家庭清單",key=PREFIX+"back"):
            _change(st)
        pages=["家庭財務","家庭成員"] if workspace["role"]=="owner" else ["家庭財務"]
        choice=st.radio("這次想做什麼？",pages,horizontal=True,key=PREFIX+"page")
        if choice=="家庭成員" and workspace["role"]=="owner":
            _clear_draft(st)
            st.session_state.pop(STALE,None)
            _members(st,store,login,workspace)
        else:
            _snapshot_view(st,store,login,workspace,today)
            if workspace["role"]!="owner":
                with st.expander("離開家庭"):
                    if st.checkbox("確認退出此家庭",key=PREFIX+"leave_confirm"):
                        if st.button("退出家庭",key=PREFIX+"leave"):
                            store.leave(login,fid);_change(st,notice="已退出家庭")
    except SessionExpired:
        _reset(st);st.warning("登入已失效，請重新登入。");st.rerun()
    except StoreError:
        # No stale financial UI or forms rendered on the next run after a rejected request.
        # Keep session only, discard household widget state; prompt re-enter, don't loop.
        _change(st,notice="本次操作未確認或權限已變更，已清除工作畫面；請重新進入家庭核對。")
