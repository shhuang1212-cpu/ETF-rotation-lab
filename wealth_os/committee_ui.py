"""Fictional committee governance page; no real execution or model calls."""
import json
from copy import deepcopy
import streamlit as st
import pandas as pd
from . import committee as c

TITLE="AI 投資委員會｜CFA Agent"
DEMO="虛構委員會沙盒"
LINKED="連動帳本（封測）"
FIELDS=[
 ("runway_floor","護城河底線（月）",12.,119.),("runway_target","護城河目標（月）",24.,120.),
 ("pledge_floor","質押維持率底線 (%)",250.,9999.),("pledge_target","質押維持率目標 (%)",300.,10000.),
 ("stock_min","股票／ETF 配置下限 (%)",0.,100.),("stock_max","股票／ETF 配置上限 (%)",0.,100.),
 ("bond_min","防禦資產配置下限 (%)",0.,100.),("bond_max","防禦資產配置上限 (%)",0.,100.),
 ("property_min","房產配置下限 (%)",0.,100.),("property_max","房產配置上限 (%)",0.,100.),
 ("leverage_max","股票曝險倍數上限",.01,10.),("concentration_max","最大單一證券占比 (%)",.01,100.),
 ("drift_max","最大權重偏離（百分點）",.01,100.),("premium_max","保費／收入上限 (%)",.01,100.),
 ("dti_max","負債收支比上限 (%)",.01,100.),("savings_min","預留後儲蓄率下限 (%)",.01,100.),
 ("retirement_min","退休30年模型足額比例下限 (%)",50.,100.),("dwz_min","季度體驗執行率下限 (%)",.01,100.),
 ("high_interest","高息債務年利率門檻 (%)",.01,100.)]
def money(x):return "待核對" if x is None else f"NT$ {float(x):,.0f}"
def fmt(x,suffix=""):return "待核對" if x is None else f"{float(x):,.2f}"+suffix
def ratio(x):return fmt(None if x is None else float(x)*100,"%")
def ts(x):return "—" if x is None else c.utc(x).astimezone(c.TZ).strftime("%Y-%m-%d %H:%M (台北)")
def table(rows):
    if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    else:st.caption("尚無紀錄。")
def export(x):return json.dumps(c.plain(x),ensure_ascii=False,indent=2,allow_nan=False).encode()
def result_view(r,metrics):
    st.subheader("五位專責 Agent 審議席次")
    cols=st.columns(5)
    for col,v in zip(cols,r["votes"]):
        with col,st.container(border=True):
            st.markdown("**"+c.ROLE_NAMES[v["role"]]+"**")
            stance="贊成" if v["score"]>0 else "反對" if v["score"]<0 else "保留"
            st.write(f"{stance} ｜ {v['score']:+.1f}")
            st.caption(v["source"])
            st.write(v["reason"])
    st.subheader("CFA 主席｜最終裁決")
    label=r["status"]+" ｜ 共識 "+f"{r['consensus']:+.2f}"
    if r["veto"]:st.error(label)
    elif r["status"] in ("冷靜期","待資料核對"):st.warning(label)
    else:st.info(label)
    x=r["impact"]
    metrics([("提案後第一層現金",money(x["cash_after"])),("提案後護城河",fmt(x["runway_after"]," 月")),
             ("提案後最低契約維持率",fmt(x["pledge_after"],"%")),("退休30年足額敏感度",ratio(x["retirement_mc_after"]))])
    st.caption("基準：現金 "+money(x["cash_before"])+"／護城河 "+fmt(x["runway_before"]," 月")+"／最低維持率 "+fmt(x["pledge_before"],"%")+"／退休 "+ratio(x["retirement_mc_before"]))
    for key,label in (("veto","CRO 一票否決"),("unknown","必須補齊的資料"),("conditions","跨模組調解／紅隊檢核")):
        with st.expander(label+f"（{len(r[key])}）",expanded=bool(r[key])):
            for v in r[key]:st.write("• "+v)
            if not r[key]:st.caption("此類未發現已登記情境警示。")
    st.caption("提案僅從扣除專款後的現金與防禦池扣除新增用途。新增質押只增加指定契約本金、不假設收到借款。退休以相同2,000路徑測試修繕／體驗／其他支出從本金扣除，不重設退休年齡、貸款條件或報酬分布。裁決不變更資產配置、保單、銀行餘額或策略。")
def _ips(m,f,k,now,save):
    x=c.state(m);p=c.policy(m)
    st.subheader("統一投資政策書 IPS")
    st.caption("IPS 門檻是使用者自訂的治理假設，不是法定要求。較嚴格的現有家庭安全政策仍優先。")
    if not c.version(m):
        st.warning("尚未生效：目前顯示初始示範政策。")
        ok=st.checkbox("確認接受初始示範 IPS（僅虛構封測）",key=k+"activate_ok")
        if st.button("啟用 IPS v1",disabled=not ok,key=k+"activate"):
            save(lambda:c.activate(m,ok,now),"初始 IPS 已啟用")
    else:st.info(f"目前生效 IPS v{c.version(m)}｜{ts(x['versions'][-1]['effective'])}")
    table([{"治理條款":label,"目前值":p[name]} for name,label,_,_ in FIELDS])
    st.caption("有效紅線：護城河 "+fmt(f["effective"]["runway_floor"]," 月")+"；最低契約維持率 "+fmt(f["effective"]["pledge_floor"],"%"))
    q=x["pending"]
    if q:
        st.subheader("IPS 變更冷靜期")
        st.write("變更理由："+q["reason"]);st.write("最早可生效："+ts(q["eligible"]))
        table([{"條款":label,"生效中":p[name],"待審":q["policy"][name]} for name,label,_,_ in FIELDS if p[name]!=q["policy"][name]]+
              [{"條款":label,"生效中":str(p[name]),"待審":str(q["policy"][name])} for name,label in (("weights","維度權重"),("vote_weights","投票權重")) if p[name]!=q["policy"][name]])
        ok=st.checkbox("冷靜期後再次確認採用新 IPS",key=k+"enact_ok")
        if st.button("確認新版本生效",disabled=not ok or c.utc(now)<c.utc(q["eligible"]),key=k+"enact"):
            save(lambda:c.enact(m,ok,now),"新 IPS 已生效")
        why=st.text_input("撤銷理由",value="",key=k+"cancel_reason")
        if st.button("撤銷本次 IPS 變更",disabled=not why.strip(),key=k+"cancel"):
            save(lambda:c.cancel_change(m,why),"已撤銷待審 IPS")
    elif c.version(m):
        with st.expander("提出 IPS 條款變更（72 小時冷靜期）"):
            new=deepcopy(p)
            cols=st.columns(3)
            for i,(name,label,lo,hi) in enumerate(FIELDS):
                with cols[i%3]:new[name]=str(st.number_input(label,lo,hi,float(p[name]),step=.01 if name=="leverage_max" else .5,key=k+"p_"+name))
            for name,labels in (("weights",c.DIMENSIONS),("vote_weights",tuple(c.ROLE_NAMES[v] for v in c.ROLES))):
                st.write("合規權重 (%)" if name=="weights" else "委員投票權重 (%)")
                cols=st.columns(5);new[name]=[]
                for i,(col,label) in enumerate(zip(cols,labels)):
                    with col:new[name].append(st.number_input(label,1,100,int(p[name][i]),step=1,key=k+name+str(i)))
                st.caption("合計："+str(sum(new[name]))+"%｜須為100%")
            why=st.text_area("必填：變更理由（勿輸入真實個資）",value="",key=k+"reason")
            ok=st.checkbox("確認保留舊版生效滿72小時，新版本須再次人工確認",key=k+"change_ok")
            if st.button("送出 IPS 變更",disabled=not ok or not why.strip(),key=k+"change"):
                save(lambda:c.request_change(m,new,why,ok,now),"IPS 變更已進入冷靜期")
    st.subheader("IPS 版本稽核")
    table([{"版本":v["number"],"提出":ts(v["requested"]),"生效":ts(v["effective"]),"理由":v["reason"],"指紋":v["hash"][:12]} for v in reversed(x["versions"])])
    st.download_button("下載 IPS 版本與待審變更 JSON",export({"versions":x["versions"],"pending":x["pending"]}),"wealth_os_ips_demo.json","application/json",key=k+"ips_download")
def committee_page(m,today,epoch,attempt,metrics):
    now=c.utc()
    # One Taipei source of time. Date parameter is main app's same day; tests can patch utc.
    st.title(TITLE);st.caption("Phase 2.9｜家庭 IPS・多席次規則審議・CRO 硬限制・決策稽核")
    st.warning("僅限虛構封測。現階段為五席規則式代理人及不投票的主席，不是真實 CFA 專業人士或 LLM；不執行交易、借貸、保單異動、轉帳或 LINE 推播。")
    mode=st.radio("檢視資料",[DEMO,LINKED],horizontal=True,key="ct_data")
    sandbox=mode==DEMO
    demo_key="ct_demo_"+today
    if sandbox:
        if demo_key not in st.session_state:st.session_state[demo_key]=c.demo(today,now)
        m=st.session_state[demo_key]
    ev=None if sandbox else st.session_state.get("committee_research_evidence")
    k="ct_"+("demo_"+today+"_"+str(len(c.state(m)["meetings"])) if sandbox else "linked_"+str(epoch))+"_v"+str(c.version(m))+"_"
    def save(fn,msg):
        if sandbox:
            try:st.session_state[demo_key]=fn()
            except (ValueError,TypeError,KeyError,ArithmeticError) as ex:st.error(str(ex));return
            st.rerun()
        else:attempt(fn,msg)
    st.caption("獨立虛構家庭；不修改家庭帳本。" if sandbox else "沿用目前同一帳本各模組快照；資料不足不推斷安全。")
    f=c.facts(m,today,ev);score=c.compliance(f);bds=c.discipline(m,today);week=c.weekly(m,today,now)
    score_label=fmt(score["score"]," /100") if score["score"] is not None else f"{score['lower']:.1f}–{score['upper']:.1f} /100"
    failed=sum(ch["status"]=="未符合" for d in score["rows"] for ch in d["checks"])
    metrics([("IPS 合規評分",score_label),("本季決策紀律率",fmt(bds["score"],"%")),("跨模組未符合檢核",f"{failed} 項"),("本週審議提案",f"{week['total']} 筆")])
    st.caption(f"IPS v{c.version(m)}｜"+("生效中" if c.version(m) else "示範未生效")+f"｜核對 {score['known']}/{score['total']} 項｜紀律已核對 {bds['observed']}/{bds['total']}｜冷靜中 {week['locked']} 筆｜快照 {today}")
    st.caption("合規百分比為自訂條款達成率，非信用／投資適合度分數。灰色缺值以可能分數區間呈現，不視為符合。")
    with st.expander("IPS 五大面向穿透檢視"):
        for d in score["rows"]:
            st.write(f"{d['name']}｜權重 {d['weight']}%｜{d['lower']:.1f}–{d['upper']:.1f}")
            table([{"規則":x["label"],"數值":fmt(x["value"]),"判定":x["status"],"來源":x["source"]} for x in d["checks"]])
    view=st.radio("治理視角",["委員會決策中樞","統一投資政策書 IPS"],horizontal=True,key="ct_view")
    if view=="統一投資政策書 IPS":_ips(m,f,k,now,save);return
    tabs=st.tabs(["召開委員會","裁決與稽核","資金分配瀑布","紀律與覆盤"])
    with tabs[0]:
        st.subheader("提出跨模組決策")
        kind=st.selectbox("提案類型",c.KINDS,key=k+"kind")
        title=st.text_input("提案名稱",value="示範：ETF、老屋修繕與家庭旅行" if sandbox else "虛構待審提案",max_chars=100,key=k+"title")
        note=st.text_area("提案說明（僅虛構）",value="",max_chars=500,key=k+"note")
        opts={};cols=st.columns(3)
        for i,name in enumerate(c.AMOUNTS):
            with cols[i%3]:opts[name]=str(st.number_input(c.LABELS[name]+" (TWD)",0.,1e12,float({"etf":50000,"property":100000,"experience":50000}.get(name,0) if sandbox else 0),step=10000.,key=k+name))
        ids=[""]+[x["id"] for x in f["contracts"]]
        contract=st.selectbox("新增質押所屬既有契約",ids,format_func=lambda x:x or "未指定",key=k+"contract",disabled=float(opts["pledge_add"])==0)
        hot=st.checkbox("疑似追價或情緒性決策",key=k+"hot")
        unverified=st.checkbox("存在尚未驗證的成本／收益假設",key=k+"unverified")
        try:
            pr=c.proposal(kind,title,note,**opts,contract=contract if float(opts["pledge_add"]) else "",hot=hot,unverified=unverified)
            r,h=c.evaluate(m,f,pr,active=bool(c.version(m)));lock=c.locked(m,pr,now)
        except (ValueError,TypeError,ArithmeticError,KeyError) as ex:
            st.info(str(ex));pr=None
        if pr:
            st.caption("下列為即時預覽，尚未寫入審議紀錄。")
            result_view(r,metrics)
            if lock:st.warning("相同用途／金額／契約提案鎖定至 "+ts(lock))
            elif h:st.info(f"若記錄此提案，將鎖定 {h} 小時；到期須重新審議。")
            ok=st.checkbox("確認金額是尚未編列的新增用途，僅記錄虛構情境裁決",key=k+"confirm")
            if st.button("召開 AI 投資委員會（記錄情境裁決）",type="primary",disabled=not ok or lock is not None,key=k+"convene"):
                save(lambda:c.convene(m,pr,ok,now,ev),"委員會裁決已記錄")
    with tabs[1]:
        st.subheader("近期審議與決策稽核")
        records=list(reversed(c.state(m)["meetings"]))
        table([{"時間":ts(x["at"]),"提案":x["proposal"]["title"],"共識":x["result"]["consensus"],"票數（贊／反／保留）":"/".join(str(sum((v["score"]>0 if a==1 else v["score"]<0 if a==-1 else v["score"]==0) for v in x["result"]["votes"])) for a in (1,-1,0)),
                "狀態":x["result"]["status"],"冷靜至":ts(x["cool_until"]),"IPS":x["ips"]} for x in records])
        if records:
            by={x["id"]:x for x in records}
            selected=st.selectbox("檢視歷史裁決",list(by),format_func=lambda id:by[id]["proposal"]["title"]+"｜"+ts(by[id]["at"]),key=k+"record")
            rec=by[selected];rr=rec["result"];st.caption("固定歷史快照指紋 "+rec["source_hash"][:16]+"｜紀錄指紋 "+rec["hash"][:16])
            result_view(rr,metrics)
            st.write("歷史 IPS 合規："+fmt(rr["facts"]["compliance"]["lower"])+"–"+fmt(rr["facts"]["compliance"]["upper"])+"；目前："+score_label)
            st.caption("原始裁決保留，不以最新資料覆寫。尚無三月／一年實際績效歸因；差異不是裁決績效。")
            if rec["cool_until"]:
                ok=st.checkbox("確認以最新快照重新審議原提案",key=k+"reconfirm")
                if st.button("冷靜期滿後覆審",disabled=not ok or c.utc(now)<c.utc(rec["cool_until"]) or c.locked(m,rec["proposal"],now) is not None,key=k+"reconvene"):
                    save(lambda:c.convene(m,rec["proposal"],ok,now,ev,parent=rec["id"]),"覆審已記錄")
        st.download_button("匯出決策稽核與快照 JSON",export(c.state(m)),"wealth_os_committee_demo.json","application/json",key=k+"audit")
    with tabs[2]:
        st.subheader("跨模組資金分配瀑布")
        st.caption("僅模擬新增且未指定用途的假設入帳，不重複計算既有帳本現金或已編列預算。前序不足或未知，後序停止。")
        amount=st.number_input("假設新增未分配資金（TWD）",0.,1e12,300000.,step=10000.,key=k+"inflow")
        w=c.waterfall(f,str(amount));table([{"順位":x["tier"],"用途":x["label"],"需求":money(x["need"]),"分配":money(x["allocated"]),"狀態":x["status"]} for x in w["rows"]])
        metrics([("假設入帳",money(w["inflow"])),("保留未分配",money(w["unassigned"]))])
    with tabs[3]:
        st.subheader("本季行為紀律與人工覆盤")
        st.caption("僅統計已記錄的 ETF 草稿訊號；不能以沒有交易或沒有紀錄假定紀律良好。")
        table([{"日期":x["date"],"草稿":x["id"][:12],"類型":x["mode"],"狀態":x["status"],"紀律":x["outcome"] or "待核對"} for x in bds["rows"]])
        cancelled=[x["id"] for x in bds["rows"] if x["status"]=="已取消" and x["outcome"] is None]
        if cancelled:
            id=st.selectbox("待人工分類已取消草稿",cancelled,key=k+"draft")
            outcome=st.selectbox("覆寫分類",["有理由覆寫","無合理理由覆寫"],key=k+"outcome")
            reason=st.text_area("人工核對理由",value="",key=k+"override_reason")
            ok=st.checkbox("確認已查看原始草稿及取消紀錄",key=k+"override_ok")
            if st.button("儲存人工紀律分類",disabled=not ok or not reason.strip(),key=k+"override"):
                save(lambda:c.record_override(m,id,outcome,reason,ok,now),"紀律分類已記錄")
        st.caption("已核對樣本暫估 "+fmt(bds["provisional"],"%")+"；完整紀律率須全部訊號核對後才計算。LINE 週報／自動覆盤尚未接通。")
