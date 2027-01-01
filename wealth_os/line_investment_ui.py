"""Guided Phase 5 local simulation UI; no external LINE integration."""
from html import escape
from uuid import uuid4
from . import line_investment as p, line_hub as l, committee as c
import json

CSS="""<style>
.wo5-phone{max-width:420px;border:1px solid #3b5061;border-radius:18px;background:#172431;color:#eaf5f1;padding:12px 14px 16px;margin:12px 0}
.wo5-header{display:flex;align-items:center;gap:8px;padding:5px 0 12px;font-size:.85rem;color:#bacbd8}
.wo5-dot{width:10px;height:10px;background:#65bd93;border-radius:50%;display:inline-block}
.wo5-bubble{background:#26394a;border:1px solid #3f5868;padding:16px;border-radius:4px 15px 15px 15px;overflow-wrap:anywhere}
.wo5-title{font-size:1.12rem;font-weight:700;margin:2px 0 5px}
.wo5-note{font-size:.82rem;color:#bccdd9;line-height:1.5}
.wo5-topic{line-height:1.55;margin:7px 0}
.wo5-topic:first-of-type{font-weight:700}
.wo5-row{display:flex;justify-content:space-between;gap:8px;border-top:1px solid #40566a;padding:7px 0;font-size:.87rem;flex-wrap:wrap}
.wo5-action{color:#b7e8d0;border-top:1px solid #40566a;padding-top:10px;font-size:.86rem;line-height:1.5}
</style>"""

def phone_html(card):
    safe=lambda value:escape(str(value))
    return ('<div class="wo5-phone"><div class="wo5-header"><span class="wo5-dot"></span>本人私聊 · 本機預覽</div>'
        '<div class="wo5-bubble"><div class="wo5-title">'+safe(card["title"])+'</div>'
        '<div class="wo5-note">'+safe(card["subtitle"])+'</div>'
        +''.join('<div class="wo5-topic">'+safe(t)+'</div>' for t in card["topics"])
        +''.join('<div class="wo5-row"><span>'+safe(k)+'</span><strong>'+safe(v)+'</strong></div>' for k,v in card["rows"])
        +'<div class="wo5-action">'+safe(card["action"])+'</div></div></div>')

def render(model,today,epoch,metrics,*,st=None,now=None):
    if st is None:
        import streamlit as st
    now=c.utc(now)
    st.title("LINE 智慧存股管家")
    st.caption("Phase 5｜V0.26.0 · 看狀態 → 模擬提醒 → 回覆複核")
    st.info("僅限虛構資料與本機模擬。沒有連接 LINE、背景排程或真實交易；完成複核不代表投資放行。")
    st.markdown(CSS,unsafe_allow_html=True)
    if "wo5_flash" in st.session_state:st.success(st.session_state.pop("wo5_flash"))
    st.subheader("1. 這週需要注意什麼？")
    mode=st.radio("行情模式",(p.LATEST,p.HISTORY),horizontal=True,key="wo5_mode")
    chosen=None;source=p.DEMO;linked=False
    if mode==p.HISTORY:
        try:dates=p.historical_dates(now)
        except Exception:
            st.warning("歷史封存驗證失敗，請先到 ETF 研究頁檢查。");return
        if not dates:
            st.info("尚無歷史決策日。");return
        chosen=st.selectbox("歷史決策日（獨立練習，不是今日訊號）",dates,key="wo5_day")
        st.warning("歷史練習｜只使用獨立虛構家庭，不會和目前帳本混合。")
    else:
        with st.expander("資料來源（進階）"):
            source=st.radio("家庭檢核資料",(p.DEMO,p.LINKED),key="wo5_source")
            if source==p.LINKED:
                linked=st.checkbox("確認目前試用帳本只含虛構資料（唯讀）",key="wo5_link_"+str(epoch))
        if source==p.LINKED and not linked:
            st.info("先確認試用帳本；未確認不讀取帳本。");return
    budget=st.number_input("每月虛構存股目標（NT$）",min_value=0,max_value=1000000000,value=60000,step=1000,key="wo5_budget")
    try:r=p.review(model,now,mode,chosen,source,epoch,budget,linked)
    except ValueError as ex:
        st.error(str(ex));return
    state=st.session_state.setdefault("wo5_state",p.empty())
    month=p.monthly(state,r)
    metrics([("行情狀態","待封存／核對" if r["market"]["blocks"] else "歷史練習可讀" if mode==p.HISTORY else "前瞻研究可讀"),
             ("家庭檢核",r["risk"]),("本月複核／提醒週",f"{month['reviewed']} / {month['weeks']}")])
    if r["blocked"]:
        st.warning("目前僅做提醒與複核；未通過全部已登記檢核，不產生投資訊號。")
    else:
        st.info("已登記檢核條件符合；仍只是研究摘要，沒有正式放行。")
    for reason in r["market"]["blocks"]:st.write("行情："+reason)
    for task in r["checks"][:2]:st.write("待複核："+task["label"]+" → "+task["page"])
    with st.expander("查看行情、所有待辦與證據"):
        st.caption("來源："+r["source"]+"｜決策日："+str(r["market"]["decision"] or "待封存")+"｜快照 "+r["fingerprint"][:12])
        if r["market"]["rows"]:st.dataframe(r["market"]["rows"],hide_index=True,use_container_width=True)
        if r["checks"]:st.dataframe([{"待辦":t["label"],"狀態":t["level"],"核對頁面":t["page"]} for t in r["checks"]],hide_index=True,use_container_width=True)
        else:st.caption("本頁選取的已登記條件無待辦；不等於整體安全。")
    st.subheader("2. LINE 提醒會長什麼樣子？")
    st.markdown(phone_html(p.card(r)),unsafe_allow_html=True)
    st.caption("僅個人私聊預覽。卡片不包含家庭金額、帳號、真實 LINE ID 或交易指令。")
    allow=st.checkbox("確認只做虛構本機模擬",key="wo5_confirm_"+r["scope"][:16])
    n=p.active(state,r)
    prev=p.current(state,r)
    if prev and not n:st.warning("本週來源或目標已變動，舊提醒失效；更新本機預覽後才可回覆。")
    label="更新本週模擬提醒" if prev and not n else "模擬送出本週提醒"
    if st.button(label,key="wo5_send",disabled=not allow or n is not None,use_container_width=True):
        try:
            state,created=p.send_preview(state,r,now,allow)
            st.session_state["wo5_state"]=state
            st.session_state["wo5_flash"]="已在本機建立提醒；未送出至 LINE。" if created else "已存在相同提醒，未重複建立。"
            st.rerun()
        except ValueError as ex:st.error(str(ex))
    n=p.active(state,r)
    st.subheader("3. 回覆與存股紀律")
    if n is None:st.info("先模擬送出本週提醒，再練習回覆。")
    else:
        st.caption("提醒狀態："+p.LABELS[n["status"]]+("｜資料仍暫停" if n["blocked"] else "｜僅研究複核"))
        options=[k for k,v in p.COMMANDS.items() if v in p.TRANSITIONS[n["status"]]]
        if options:
            cmd=st.radio("模擬本人回覆",options,horizontal=True,key="wo5_reply_"+n["id"]+"_"+n["status"])
            if st.button("確認模擬回覆",disabled=not allow,key="wo5_reply_button",use_container_width=True):
                try:
                    raw,sig,_=p.reply_preview(n,cmd,now,"SIM-"+uuid4().hex)
                    state,accepted=p.receive(state,r,raw,sig,now,allow)
                    st.session_state["wo5_state"]=state
                    st.session_state["wo5_flash"]="已記錄本機回覆，並非真實 LINE 訊息。"
                    st.rerun()
                except ValueError as ex:st.error(str(ex))
        else:st.info("本輪複核已結束。複核紀錄不會變成交易、放行或帳本入帳。")
        if n["status"]=="reviewed" and mode==p.HISTORY and not r["market"]["blocks"]:
            st.caption("選配：記錄歷史練習中自行假設的既有投入，非本期實際成交。")
            trial=st.number_input("虛構已投入（NT$）",min_value=0,max_value=int(budget),value=0,step=1000,key="wo5_trial_"+n["id"]) if budget else 0
            ok=st.checkbox("確認這是獨立歷史練習的虛構紀錄",key="wo5_trial_ok_"+n["id"])
            if st.button("記錄本月虛構投入",disabled=not(ok and allow),key="wo5_trial_save"):
                try:
                    state,created=p.record_practice(state,r,trial,ok and allow)
                    st.session_state["wo5_state"]=state
                    st.success("已記錄虛構練習，未寫入財務帳本。" if created else "本月已有相同紀錄，未重複累加。")
                except ValueError as ex:st.error(str(ex))
    month=p.monthly(state,r)
    st.markdown("**"+("歷史練習月" if mode==p.HISTORY else "本月紀律")+"｜"+month["month"]+"**")
    st.write(f"本機提醒週數 {month['weeks']}，完成複核 {month['reviewed']} 週。")
    if mode==p.HISTORY:
        if month["practice"] is not None:
            recorded=month["practice"]
            st.write(f"已自述虛構投入 NT$ {recorded['amount']:,} / 紀錄當時目標 NT$ {recorded['budget']:,}。")
        else:st.caption("未建立虛構投入紀錄；沒有假造成交。")
    else:st.caption("此區追蹤複核紀律，不讀取真實扣款或成交，也不推估投入金額。")
    with st.expander("本機紀錄與模擬卡片 JSON（進階）"):
        logs=[{"時間（UTC）":t["at"],"動作":t["kind"]} for t in reversed(state["events"]) if t["scope"]==r["scope"]]
        if logs:st.dataframe(logs,hide_index=True,use_container_width=True)
        else:st.caption("目前無本機紀錄")
        st.download_button("下載虛構 LINE 卡片 JSON",json.dumps(l.flex(p.card(r)),ensure_ascii=False,indent=2),
                           file_name="line_savings_preview.json",mime="application/json",key="wo5_download")
        st.caption("JSON 是未經 LINE API 驗證的本機預覽。不含金鑰。")
    st.caption("紀錄僅保留在工作階段；連動帳本變更後會切換至新的檢核範圍，重啟可能清除紀錄。不提供跨裝置持久提醒。")
