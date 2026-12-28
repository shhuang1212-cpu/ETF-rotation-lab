"""Streamlit LINE hub: independent fictional simulation, no network actions."""
from datetime import date,datetime,timedelta,time
from copy import deepcopy
import json
import streamlit as st
import pandas as pd
from . import line_hub as l, committee as c

TITLE="AI 財務顧問與 LINE 整合"
DEMO="虛構通訊沙盒";LINKED="連動帳本（封測）"
def table(rows):
    if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    else:st.info("尚無模擬紀錄。")
def payload(x):return json.dumps(c.plain(x),ensure_ascii=False,indent=2,allow_nan=False).encode()
def ts(t):return l.local(t).strftime("%Y-%m-%d %H:%M") if t else "—"
def percent(x):return "待核對" if x is None else f"{x:.1f}%"
def recipient(a):return {l.OWNER:"操盤手私聊",l.GROUP:"家庭群組"}.get(a,"未授權")
def phone(card,k):
    # Independent message preview design, not LINE's actual proprietary interface.
    with st.container(border=True):
        st.caption("手機訊息預覽｜模擬本地卡片")
        st.subheader(card["title"])
        st.caption(card["subtitle"]+"｜數字來自指定日期的帳本快照／情境")
        for topic in card["topics"]:st.write("• "+topic)
        for label,value in card["rows"]:
            cols=st.columns([1,1])
            with cols[0]:st.caption(label)
            with cols[1]:st.write(value)
        st.info(card["action"])
        st.download_button("下載 Flex JSON 預覽",payload(l.flex(card)),"wealth_os_line_flex_demo.json","application/json",key=k)
def page(m,today,epoch,attempt,metrics):
    st.title(TITLE)
    st.caption("Phase 2.10｜P0–P3 事件匯流排・分眾排程・虛構 Webhook 指令・人工確認")
    st.warning("獨立封測：沒有真實 LINE Webhook 伺服器、Token、API 發送、AI 聯網、實際 OCR 或實際入帳。請勿輸入真實帳號、手機、病歷、帳密、圖片或 API 金鑰。")
    mode=st.radio("檢視資料",[DEMO,LINKED],horizontal=True,key="lh_mode");sandbox=mode==DEMO
    key="lh_sandbox_"+today
    if sandbox:
        if key not in st.session_state:st.session_state[key]=c.demo(today,c.utc())
        m=st.session_state[key]
    s=l.state(m);p=s["config"];now=c.utc()
    current=max(now,c.utc(s["clock"])) if s["clock"] else now;dt=l.local(current);td=date.fromisoformat(today)
    prefix="lh_"+("demo"+str(st.session_state.get("lh_reset_generation",0)) if sandbox else "linked"+str(epoch))+"_"+l._hash(s)[:10]+"_"
    reply_key="lh_reply_"+mode+"_"+l.snapshot(m,today)["source_hash"][:18]
    def save(fn,msg):
        # Avoid stale command previews when settings/ledger changes.
        st.session_state.pop(reply_key,None)
        if sandbox:
            try:st.session_state[key]=fn()
            except (ValueError,TypeError,ArithmeticError,KeyError) as ex:st.error(str(ex));return
            st.rerun()
        else:attempt(fn,msg)
    st.caption("Webhook：未連線（封測）｜Messaging API 額度：未取得｜最後真實心跳：尚無")
    with st.expander("封測時間與資料快照",expanded=True):
        cols=st.columns(3)
        with cols[0]:d=st.date_input("模擬台北日期",value=dt.date(),min_value=min(td-timedelta(days=7),dt.date()),max_value=max(td+timedelta(days=60),dt.date()),key=prefix+"date")
        with cols[1]:h=st.number_input("時（24 小時制）",0,23,dt.hour,step=1,key=prefix+"hour")
        with cols[2]:minute=st.number_input("分",0,59,dt.minute,step=1,key=prefix+"min")
        t=datetime.combine(d,time(h,minute),tzinfo=c.TZ)
        # Stored timestamps include seconds from previous same-minute actions; preserve monotonic clock.
        if s["clock"] and l.local(s["clock"]).replace(second=0,microsecond=0)==t:t=l.local(s["clock"])
        if s["clock"] and c.utc(t)<c.utc(s["clock"]):st.warning("所選時間早於模擬紀錄。可預覽，不能倒退寫入。")
        st.caption("目前試算 "+ts(t)+"（台北）｜最近記錄 "+ts(s["clock"])+"｜未執行任何背景排程")
    z=l.snapshot(m,d.isoformat());stt=l.stats(m,t)
    metrics([("虛構綁定頻道",str(stt["channels"])+" / 2"),("本週模擬互動",str(stt["interactions"])+" 次"),
             ("本週降噪事件比例",percent(stt["filtered"])),("OCR 示範高信心比例",percent(stt["high_conf"]))])
    st.caption(f"本週模擬送達 {stt['sent']} 封｜非P0 {stt['non_p0']}/{p['cap']} 封｜已觀測事件 {stt['total']} 筆。OCR 指標是輸入信心度，不是模型實測準確率；無真實 API 延遲。")
    tabs=st.tabs(["推播排程與分眾規則","AI 對話與指令中心","影像草稿與權限","模擬通訊日誌"])
    blocked=s["clock"] is not None and c.utc(t)<c.utc(s["clock"])
    with tabs[0]:
        left,right=st.columns([1.45,1])
        with left:
            st.subheader("P0–P3 通知閘門")
            table([{"優先級":"P0｜緊急","規則":"≥85 或硬事件","路由":"操盤手私聊","排程":"即時／突破靜音及週額度"},
                   {"優先級":"P1｜執行","規則":"60–84.99 或既定執行事件","路由":"操盤手私聊","排程":"08:30 後合併待辦"},
                   {"優先級":"P2｜家庭","規則":"固定週日／每月1日","路由":"家庭群組","排程":"20:00"},
                   {"優先級":"P3｜戰略","規則":"季初／年初／年底檢核","路由":"家庭／操盤手","排程":"20:00"}])
            st.caption("優先級 = 45%嚴重度 + 35%急迫度 + 20%影響。固定排程事件依種類分級；低於60的非排程事件降噪。同類同階冷卻，跨階可重審；每週非P0仍最多3封。")
            with st.expander("設定通知閘門與分眾",expanded=False):
                new=deepcopy(p)
                cols=st.columns(2)
                with cols[0]:
                    new["cooldown"]=st.number_input("同類冷卻小時",24,72,p["cooldown"],step=1,key=prefix+"cooldown")
                    new["quiet_start"]=st.number_input("每日靜音開始（時）",0,23,p["quiet_start"],key=prefix+"quiet1")
                with cols[1]:
                    new["cap"]=st.number_input("每週非P0上限（封）",0,3,p["cap"],key=prefix+"cap")
                    new["quiet_end"]=st.number_input("每日靜音結束（時）",0,23,p["quiet_end"],key=prefix+"quiet2")
                new["masked"]=st.checkbox("家庭群組金額脫敏",value=p["masked"],key=prefix+"masked")
                new["strategic_owner"]=st.checkbox("P3 戰略提醒僅給操盤手",value=p["strategic_owner"],key=prefix+"strategic")
                for code,(label,src,sched,_) in l.CATALOG.items():
                    new["enabled"][code]=st.checkbox(label+"｜"+src,value=p["enabled"][code],disabled=sched=="urgent",key=prefix+"enable_"+code)
                st.caption("P0 一律不受各通知開關或靜音限制；若操盤手未綁定則留在待處理。靜音起訖相同表示取消靜音。")
                ok=st.checkbox("確認變更虛構通知設定",key=prefix+"cfg_ok")
                if st.button("儲存通知規則",disabled=not ok,key=prefix+"cfg_save"):
                    save(lambda:l.save_config(m,new,ok),"通知規則已儲存")
            st.subheader("跨模組事件掃描")
            events=l.sources(m,t)
            table([{"來源":l.CATALOG[e["code"]][1],"事件":l.CATALOG[e["code"]][0],"優先級":"降噪" if e["priority"]==-1 else "P"+str(e["priority"]),"分數":l.score(e["severity"],e["urgency"],e["impact"]),"最早可送":ts(e["due"])} for e in events])
            st.caption("只讀取目前已登記快照、排程與委員會紀錄；未登入市場行情、保費扣款或銀行 API。")
            ok=st.checkbox("確認僅模擬掃描與送達",key=prefix+"scanok")
            if st.button("掃描事件並模擬排程",type="primary",disabled=not ok or blocked,key=prefix+"scan"):
                save(lambda:l.process(m,events,t,z,ok),"事件掃描已完成（無實際發送）")
            if st.button("處理待排程／暫緩事件",disabled=not ok or blocked,key=prefix+"queue"):
                save(lambda:l.process(m,[],t,z,ok),"待處理事件已模擬")
            with st.expander("手動壓力事件測試（不變更財務資料）"):
                code=st.selectbox("情境事件",["MARKET","PLEDGE","RUNWAY","POLICY","NOISE","CRO_VETO","WEEKLY","MONTHLY","DWZ","DCA"],format_func=lambda x:l.CATALOG[x][0],key=prefix+"sample")
                a=st.slider("嚴重度",0,100,100,key=prefix+"a")
                b=st.slider("時間急迫度",0,100,100,key=prefix+"b")
                i=st.slider("家庭衝擊",0,100,90,key=prefix+"i")
                tier=st.slider("示範風險階梯",0,5,3,key=prefix+"tier")
                ev=l.event(code,t,a,b,i,tier,"manual")
                st.write(f"分數 {l.score(a,b,i):.1f}｜"+("已降噪" if ev["priority"]==-1 else "P"+str(ev["priority"])+" → "+recipient(l.audience(p,ev["priority"]))))
                if st.button("模擬送出壓力事件",disabled=not ok or blocked,key=prefix+"manual"):
                    save(lambda:l.process(m,[ev],t,z,ok),"壓力事件已模擬；不是實際帳本風險")
        with right:
            st.subheader("分眾卡片預覽")
            a=st.radio("預覽接收者",[l.GROUP,l.OWNER],format_func=recipient,horizontal=True,key=prefix+"preview_aud")
            preview=l.card(z,a,2 if a==l.GROUP else 1,["WEEKLY"] if a==l.GROUP else ["ROTATE"],p["masked"])
            phone(preview,prefix+"flex_v")
            st.caption("可匯出 payload 供日後官方 API 驗證；不向任何 LINE 頻道發送。")
    with tabs[1]:
        st.subheader("指令試跑｜本地簽章與白名單")
        cols=st.columns([1,1])
        with cols[0]:
            sender=st.selectbox("虛構發話者",[l.OWNER,l.PARTNER,"SIM-UNKNOWN"],key=prefix+"sender",format_func=lambda x:{l.OWNER:"戶長／操盤手",l.PARTNER:"配偶","SIM-UNKNOWN":"陌生人測試"}[x])
            channel=st.radio("虛構通訊頻道",[l.OWNER,l.GROUP],format_func=recipient,horizontal=True,key=prefix+"channel")
            text=st.text_input("測試文字（只用虛構資料）",value="/模擬 120000 換家電",max_chars=200,key=prefix+"input")
            sig_ok=st.checkbox("模擬有效 Webhook 簽章",value=True,key=prefix+"sig")
            ok=st.checkbox("確認只執行本地指令預覽",key=prefix+"cmdok")
            if st.button("執行虛構 Webhook 指令",type="primary",disabled=not ok or blocked,key=prefix+"cmd"):
                eid="SIM-"+l.uid()
                raw,sign,secret=l.signed_preview(text,sender,channel,t,eid)
                try:
                    n,r,msg=l.receive(m,raw,sign if sig_ok else "bad",secret,t,ok)
                    # Store card only after the local simulated ledger successfully validates.
                    if sandbox:
                        st.session_state[key]=n;st.session_state[reply_key]={"card":r,"message":msg,"channel":channel,"masked":p["masked"],"eid":l._hash(eid),"sender":sender,"cmd":l.parse_command(text)[0]};st.rerun()
                    else:
                        # No session reply before persistence. Results can still be previewed below without mutation.
                        st.session_state[reply_key]={"card":r,"message":msg,"channel":channel,"masked":p["masked"],"eid":l._hash(eid),"sender":sender,"cmd":l.parse_command(text)[0]}
                        attempt(lambda:n,"虛構指令已處理")
                except (ValueError,TypeError,ArithmeticError,KeyError) as ex:st.error(str(ex))
            cmd,amount=l.parse_command(text)
            if l.authorized(p,sender,channel,cmd) and sig_ok:
                if channel==l.OWNER and sender!=l.OWNER:st.caption("私聊必須由戶長本人發話。")
                else:st.caption("白名單與指令匹配；按上方按鈕才記錄模擬事件。")
            else:st.caption("未授權、指令未識別或錯誤簽章：不會讀取家庭摘要。")
            st.caption("快捷指令：/總覽、/維持率、/額度、/模擬 120000、/理賠、/記憶、/問委員會 1500000。少量固定白話別名，尚非自然語言 LLM。")
        with cols[1]:
            r=st.session_state.get(reply_key)
            if r and r["channel"]==channel and r["masked"]==p["masked"] and r["sender"]==sender and r["cmd"]==l.parse_command(text)[0] and any(i["id"]==r["eid"] for i in s["interactions"]) and sig_ok:
                st.caption(r["message"])
                if r["card"]:phone(r["card"],prefix+"flex_cmd")
                else:st.info("不提供家庭資料。")
            else:st.info("執行虛構指令後，回覆卡片顯示於此。")
        st.subheader("Rich Menu 六宮格設計")
        cols=st.columns(3)
        for x,label in enumerate(("家庭總覽","維持率","消費額度","大額試算","保險核對","問委員會")):
            with cols[x%3],st.container(border=True):st.write(label)
        st.caption("僅快捷選單配置預覽，未建立 LINE Rich Menu。保險與記憶入口私聊限定。")
    with tabs[2]:
        st.subheader("虛構識別碼與權限白名單")
        table([{"代號":l.OWNER,"角色":"戶長／操盤手","頻道":"私聊與已綁群組","權限":"唯讀、虛構OCR草稿","綁定":p["owner"]},
               {"代號":l.PARTNER,"角色":"配偶","頻道":"已綁家庭群組","權限":"白話查詢／情境預覽","綁定":p["partner"]},
               {"代號":l.GROUP,"角色":"家庭群組","頻道":"群組","權限":"P2／P3白話摘要","綁定":p["group"]}])
        new=deepcopy(p)
        new["owner"]=st.checkbox("啟用操盤手私聊",value=p["owner"],key=prefix+"owner")
        new["partner"]=st.checkbox("允許配偶群組查詢",value=p["partner"],key=prefix+"partner")
        new["group"]=st.checkbox("啟用家庭群組",value=p["group"],key=prefix+"group")
        ok=st.checkbox("確認調整虛構白名單",key=prefix+"auth_ok")
        if st.button("儲存虛構權限",disabled=not ok,key=prefix+"auth_save"):
            save(lambda:l.save_config(m,new,ok),"虛構白名單已儲存")
        st.subheader("多模態意圖與 OCR 人機協作")
        st.caption("使用手動指定的虛構圖片類別及各欄位信心度測試分流；不接受圖片或醫療個資。所有欄位 ≥90% 才進待確認；否則先修正。")
        kind=st.selectbox("虛構影像意圖",list(l.INTENTS),format_func=lambda x:l.INTENTS[x],key=prefix+"intent")
        conf={};cols=st.columns(3)
        for j,label in enumerate(("類別","日期","金額")):
            with cols[j]:conf[label]=st.number_input(label+"信心度（%）",0,100,95,step=1,key=prefix+"conf"+str(j))
        ok=st.checkbox("確認這是虛構 OCR 門檻試算",key=prefix+"ocr_ok")
        if st.button("建立虛構 OCR 待確認草稿",disabled=not ok or blocked or not p["owner"],key=prefix+"ocr"):
            save(lambda:l.ocr_draft(m,kind,conf,t,confirmed=ok),"虛構 OCR 草稿已建立")
        table([{"ID":x["id"][:10],"影像路由":l.INTENTS[x["kind"]],"最低信心":str(min(x["fields"].values()))+"%","狀態":x["status"]} for x in s["drafts"]])
        pending=[x for x in s["drafts"] if x["status"] in ("待人工確認","待修正")]
        if pending:
            by={x["id"]:x for x in pending}
            did=st.selectbox("選擇待核對草稿",list(by),format_func=lambda x:l.INTENTS[by[x]["kind"]]+"｜"+x[:8],key=prefix+"draft")
            action=st.radio("人工核對動作",["修正","取消"] if by[did]["status"]=="待修正" else ["確認","取消"],key=prefix+"review")
            ok=st.checkbox("確認已人工核對虛構欄位；不寫入任何財務模組",key=prefix+"reviewok")
            if st.button("記錄草稿核對",disabled=not ok or blocked or not p["owner"],key=prefix+"reviewbt"):
                save(lambda:l.review_draft(m,did,action,t,confirmed=ok),"已記錄人工核對（未入帳）")
    with tabs[3]:
        st.subheader("通知事件與送達稽核")
        table([{"觀測":ts(x["at"]),"事件":l.CATALOG[x["code"]][0],"優先級":"降噪" if x["priority"]==-1 else "P"+str(x["priority"]),"分數":l.score(x["severity"],x["urgency"],x["impact"]),"狀態":x["status"],"最早送達":ts(x["due"])} for x in reversed(s["events"])])
        table([{"模擬送達":ts(x["at"]),"優先級":"P"+str(x["priority"]),"接收":recipient(x["audience"]),"事件數":len(x["events"]),"脫敏":x["masked"]} for x in reversed(s["messages"])])
        if s["messages"]:
            by={x["id"]:x for x in reversed(s["messages"])}
            mid=st.selectbox("檢視已模擬訊息",list(by),format_func=lambda x:ts(by[x]["at"])+"｜"+by[x]["card"]["title"],key=prefix+"history")
            ca=deepcopy(by[mid]["card"])
            if by[mid]["audience"]==l.GROUP and p["masked"]:ca["rows"]=[r for r in ca["rows"] if "NT$" not in r[1] and "現金（示範）" not in r[0]]
            phone(ca,prefix+"flex_hist")
        st.subheader("指令稽核（不儲存原始文字）")
        table([{"時間":ts(x["at"]),"指令":x["command"],"頻道":recipient(x["channel"]),"授權":x["allowed"],"結果":x["status"]} for x in reversed(s["interactions"])])
        st.download_button("匯出虛構通訊稽核 JSON",payload(s),"wealth_os_line_hub_demo.json","application/json",key=prefix+"export")
    if sandbox:
        reset=st.checkbox("確認重置獨立通訊沙盒",key=prefix+"reset")
        if st.button("重置虛構通訊紀錄",disabled=not reset,key=prefix+"reset_btn"):
            st.session_state.pop(key,None);st.session_state.pop(reply_key,None);st.session_state["lh_reset_generation"]=st.session_state.get("lh_reset_generation",0)+1;st.rerun()
