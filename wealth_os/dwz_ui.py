"""Fictional life planning cockpit, isolated from booking and transfers."""
from copy import deepcopy
from datetime import date,timedelta
import streamlit as st
import plotly.graph_objects as go
from . import dwz as d, retirement as r
from .cashflow_ui import money,pct,table,chart
from .decision import decision_snapshot
from .cashflow import state as cashflow_state
from .ledger import uid

def cash(label,v,key):
    return str(st.number_input(label,0.,1e12,float(v),step=1000.,format="%.0f",key=key))

def choose(label,options,value,key):
    return st.selectbox(label,options,index=options.index(value),key=key)

def replace(p,key,row,keys):
    z=deepcopy(p);z[key]=[x for x in z[key] if any(x[k]!=row[k] for k in keys)]+[row];z["confirmed"]=False
    return z

def dwz_page(m,today,epoch,attempt,metrics):
    t=date.fromisoformat(today)
    st.title("Die With Zero 人生管理")
    st.caption("Phase 2.7｜人生時間桶・財富滑行・體驗專款・暖手傳承・記憶股息")
    st.warning("虛構資料封測。不得輸入真實個資、醫療、贈與文件或家庭照片。所有金額與年齡是規劃情境，不執行付款、移轉、投資或保單變更。")
    mode=st.radio("檢視資料",["虛構人生沙盒","連動帳本（封測）"],horizontal=True,key="dwz_mode")
    sandbox=mode=="虛構人生沙盒"
    key="dwz_"+("s" if sandbox else "l")+epoch
    s=None if sandbox else decision_snapshot(m,today)
    rp=st.session_state.get("retirement_sandbox",r.demo(today)) if sandbox else m.get("retirement_plan")
    stored=m.get("dwz_plan")
    try:
        p=st.session_state.get("dwz_sandbox",d.demo(today)) if sandbox else (stored or d.blank(today,rp))
    except ValueError as ex:
        st.warning(str(ex)+"；請先更新退休規劃。");return
    capital=rp["start_assets"] if sandbox else s["retirement"]["capital"]
    if sandbox:st.caption("獨立人生沙盒，沿用退休沙盒的試算假設；不寫入家庭帳本。")
    elif not stored:st.info("尚未建立人生規劃。以下為空白規劃，可儲存虛構情境。")
    else:st.caption("連動帳本｜"+("已人工核對" if s["dwz"]["verified"] else "資料待核對")+"。不修改帳戶或交易。")

    def put(z,msg,confirm=False):
        z=deepcopy(z);z["as_of"]=today
        if not confirm:z["confirmed"]=False
        try:
            d.validate(z)
            if sandbox:
                st.session_state["dwz_sandbox"]=z
                st.session_state["dwz_revision"]=st.session_state.get("dwz_revision",0)+1
                st.rerun()
            else:attempt(lambda:d.save(m,z,today),msg)
        except (ValueError,TypeError,ArithmeticError) as ex:st.error(str(ex))
    key+=str(st.session_state.get("dwz_revision",0)) if sandbox else ""
    with st.expander("設定年齡、停止新增投資與醫療照護底線",expanded=not sandbox and not stored):
        z=deepcopy(p)
        with st.form(key+"settings"):
            cols=st.columns(3)
            with cols[0]:z["anchor_year"]=st.number_input("參考年度",1900,2200,p["anchor_year"],key=key+"anchor")
            with cols[1]:z["reference_age"]=st.number_input("參考年度年齡",18,109,p["reference_age"],key=key+"age")
            with cols[2]:z["horizon_age"]=st.number_input("模擬末歲（須同退休）",18,110,p["horizon_age"],key=key+"horizon")
            cols=st.columns(2)
            with cols[0]:z["peak_age"]=st.number_input("候選停止新增投資年齡（不等於退休或實際峰值）",18,110,p["peak_age"],key=key+"peak")
            with cols[1]:z["floor"]=cash("期末醫療長照／傳承底線（目前購買力）",p["floor"],key+"floor")
            cols=st.columns(2)
            with cols[0]:z["fade"]=str(st.number_input("記憶年淡化率 (%)",0.,100.,float(p["fade"]),step=1.,key=key+"fade"))
            with cols[1]:z["discount"]=str(st.number_input("記憶效用年折現率 (%)",0.,100.,float(p["discount"]),step=1.,key=key+"discount"))
            cols=st.columns(2)
            with cols[0]:z["health_now"]=st.slider("目前體驗能力主觀分數",0,100,p["health_now"],key=key+"hn")
            with cols[1]:z["health_end"]=st.slider("期末體驗能力假設分數",0,100,p["health_end"],key=key+"he")
            st.caption("主觀分數不是健康預測。停止新增投資不代表出售資產；仍依 Phase 2.6 原計畫退休及生活費。期末底線不得低於退休頁既有設定。")
            z["confirmed"]=st.checkbox("已核對虛構情境、支出未與退休生活費及其他專款重複、贈與基礎已確認",p["confirmed"],key=key+"confirm")
            if st.form_submit_button("儲存並重算人生情境",type="primary"):put(z,"已儲存人生情境",True)
    if not sandbox and stored:
        with st.expander("移除人生規劃"):
            if st.checkbox("確認只移除人生規劃、保留現金流專款及原始帳本",key=key+"removeallcheck"):
                if st.button("移除人生規劃",key=key+"removeall"):attempt(lambda:d.remove(m),"已移除人生規劃")
    summary=d.summary(p,today);q=summary["quarter"]
    age=summary["age"]
    phase="體驗與累積期" if age<50 else "人生價值轉換期" if age<65 else "時間與照護平衡期"
    st.info(f"{phase}｜情境年齡 {age} 歲｜待安排急迫體驗 {summary['urgent']} 項｜人生窗口為使用者自訂")
    metrics([("當季體驗預算",money(q["target"])),("當季已登記花費",money(q["actual"])),("候選停止新增投資年齡",f"{summary['peak_age']} 歲／{summary['peak_year']}年"),("累計記憶股息（點）",f"{summary['memory']:.1f}")])
    tabs=st.tabs(["人生時間桶","財富峰值與退休安全底線","季度體驗專款與記憶股息","生前暖手贈與"])
    with tabs[0]:
        st.subheader("人生時間桶與黃金窗口")
        rows=summary["rows"]
        if rows:
            groups={}
            for x in rows:groups.setdefault(x["age"]//10*10,[]).append(x)
            cols=st.columns(min(len(groups),4))
            for i,(a,items) in enumerate(sorted(groups.items())):
                with cols[i%len(cols)]:
                    with st.container(border=True):
                        st.markdown(f"**{a}–{a+9} 歲**")
                        for x in items:
                            st.write(("⚠️ " if x["urgent"] else "")+x["name"])
                            st.caption(x["status"]+"｜"+money(d.amount(x["actual"] if x["status"]=="已完成" else x["cost"])))
            table([{"體驗":x["name"],"類型":x["kind"],"最佳窗口":x["open"]+" ～ "+x["close"],"排程":x["scheduled"] or "未排程","截至窗口(日)":x["days"],"急迫度":round(x["urgency"],2),"記憶效用估計(點)":round(x["memory"],1),"狀態":("窗口已過／" if x["expired"] else "排程偏離窗口／" if x["late"] else "排程已過／" if x["missed"] else "待優先安排／" if x["urgent"] else "")+x["status"],"預估花費":money(d.amount(x["cost"]))} for x in rows])
        else:st.info("尚無體驗，請新增時間桶。")
        st.caption("急迫度 = 體能依賴 × 同行時間依賴 ÷ max(1, 距截止日年數)。高急迫未妥善排程才提醒，不把尚未排程的願望算成既定支出。")
        with st.expander("新增／編輯體驗",expanded=not rows):
            items={x["id"]:x for x in p["experiences"]}
            ident=st.selectbox("體驗項目",["new"]+list(items),format_func=lambda x:"新增體驗" if x=="new" else items[x]["name"],key=key+"eselect")
            x=deepcopy(items.get(ident,dict(id="",name="",kind=d.KINDS[0],open=today,close=(t+timedelta(days=365)).isoformat(),scheduled="",status="願望",cost="0",completed="",actual="0",physical=3,companion=3,utility=3,note="")))
            k=key+"experience_"+ident
            status=choose("體驗狀態",d.STATES,x["status"],k+"status")
            with st.form(k+"form"):
                x["name"]=st.text_input("虛構體驗名稱",x["name"],max_chars=160,key=k+"name")
                x["kind"]=choose("體驗分類",d.KINDS,x["kind"],k+"kind")
                a,b=st.columns(2)
                with a:x["open"]=st.date_input("最佳窗口起日",date.fromisoformat(x["open"]),min_value=date(1900,1,1),max_value=date(2200,12,31),key=k+"open").isoformat()
                with b:x["close"]=st.date_input("最佳窗口截止日",date.fromisoformat(x["close"]),min_value=date(1900,1,1),max_value=date(2200,12,31),key=k+"close").isoformat()
                x["status"]=status
                x["scheduled"]=st.date_input("預計執行日",date.fromisoformat(x["scheduled"] or today),min_value=date(1900,1,1),max_value=date(2200,12,31),key=k+"sch").isoformat() if status=="已排程" else (x["scheduled"] if status in ("已完成","取消") else "")
                x["cost"]=cash("預估當年名目花費",x["cost"],k+"cost")
                x["completed"]=st.date_input("實際完成日",date.fromisoformat(x["completed"] or today),min_value=date(1900,1,1),max_value=t,key=k+"done").isoformat() if status=="已完成" else ""
                x["actual"]=cash("實際已登記花費",x["actual"],k+"actual") if status=="已完成" else "0"
                cols=st.columns(3)
                for col,field,label in zip(cols,("physical","companion","utility"),("體能依賴","同行時間依賴","主觀體驗效用")):
                    with col:x[field]=st.slider(label,1,5,x[field],key=k+field)
                x["note"]=st.text_area("虛構回憶／備註（不填真實個資）",x["note"],max_chars=500,key=k+"note")
                if st.form_submit_button("儲存體驗",type="primary"):
                    x["id"]=uid() if ident=="new" else ident
                    put(replace(p,"experiences",x,["id"]),"已儲存體驗（未扣款）")
            if ident!="new" and st.checkbox("確認刪除體驗規劃／回憶，不改現金流帳本",key=k+"deletecheck"):
                if st.button("移除體驗",key=k+"delete"):
                    zz=deepcopy(p);zz["experiences"]=[a for a in zz["experiences"] if a["id"]!=ident];put(zz,"已移除體驗")
    with tabs[1]:
        st.subheader("相同市場路徑，比較三種人生資金情境")
        if rp is None or capital is None or (not sandbox and not stored):
            st.info("請先在退休頁建立退休規劃、核對可投資資產，再儲存人生規劃。沒有資料時不以沙盒金額代替。")
        else:
            try:
                sim=d.simulate(p,rp,capital,today,None if sandbox else m,s)
                base,plan,glide=(sim[i] for i in ("baseline","planned","glide"))
                candidate=sim["candidate"]
                metrics([("最早候選停止新增投資歲數（確定性）","期限內未達" if candidate is None else str(candidate)+" 歲"),("滑行情境全期足額＋期末底線",f"{glide['plan_floor_success']*100:.2f}%"),("期末資產 P50（現值）",money(glide["terminal"][1])),("期末醫療長照等底線",money(sim["floor"]))])
                if glide["plan_floor_success"]<sim["goal"]:st.warning("情境未達自訂全期足額與期末底線目標，不應據此放鬆儲蓄或提高體驗撥款。")
                elif any(sim["schedule"]["warnings"]) or (not sandbox and not s["dwz"]["verified"]):st.info("有限模型達自訂門檻，仍有資料／稅務待確認，未核准任何支出。")
                else:st.info("在指定模型內達自訂門檻；不代表未來保證，仍需定期重估。")
                fig=go.Figure();ages=[x["age"] for x in glide["rows"]]
                fig.add_scatter(x=ages,y=[x["p10"] for x in glide["rows"]],line=dict(width=0),showlegend=False)
                fig.add_scatter(x=ages,y=[x["p90"] for x in glide["rows"]],fill="tonexty",fillcolor="rgba(115,160,185,.15)",line=dict(width=0),name="滑行 P10–P90")
                for z,label,color in ((base,"原退休計畫 P50","#b2b9c8"),(plan,"加體驗與贈與 P50","#d2b078"),(glide,"停止新增投資 P50","#7dc5d3")):
                    fig.add_scatter(x=ages,y=[x["p50"] for x in z["rows"]],name=label,line=dict(color=color))
                fig.add_hline(y=sim["floor"],line_dash="dot",line_color="#d0a86d",annotation_text="期末底線")
                fig.add_vline(x=p["peak_age"],line_dash="dot",line_color="#aaa")
                fig.update_xaxes(title="年齡");fig.update_yaxes(title="目前購買力 TWD");chart(fig,410)
                table([{"模型":name,"全期支出與排程足額":f"{z['plan_success']*100:.2f}%","再含期末底線":f"{z['plan_floor_success']*100:.2f}%","退休基本支出足額":f"{z['survival']*100:.2f}%","期末P10":money(z["terminal"][0]),"期末P50":money(z["terminal"][1]),"期末P90":money(z["terminal"][2]),"額外支出中位數":money(z["median_extra_paid"])} for name,z in (("原退休計畫",base),("加已排程體驗與贈與",plan),("候選停止新增投資＋排程",glide))])
                st.caption(f"固定實質報酬情境資產最高點：{sim['det']['peak_age']} 歲（不強迫資產歸零）；實際停止新增投資早於／等於退休年齡才影響模型。候選年齡只通過確定性門檻，非蒙地卡羅核准。")
                st.caption(f"{glide['paths']:,} 條相同隨機路徑，比較原退休計畫、加入一次性額外支出、再停止新增投資。年度先支出後報酬；退休生活費優先，已完成與未排程願望不重扣。支出名目金額依通膨折成現值。")
                table([{"年度":y,"新增排程支出（名目，已扣確認專款）":money(v)} for y,v in sorted(sim["schedule"]["costs"].items())])
                for w in sim["schedule"]["warnings"]:st.warning(w)
                if summary["high_unscheduled"]:st.info("尚有急迫但未妥善排程的體驗；未全數納入模型。可先排程再檢查安全底線。")
                if base["terminal"][1]>sim["floor"]*2:st.caption("原計畫期末中位數較高，但不能只看中位數加支出；必須同時核對 P10、全期足額率、資料時效、未定稅費及生活需求。")
                f=go.Figure();f.add_scatter(x=[age,p["horizon_age"]],y=[p["health_now"],p["health_end"]],name="主觀體驗能力假設",line=dict(color="#bca8d3"))
                f.update_xaxes(title="年齡");f.update_yaxes(range=[0,100],title="主觀分數");chart(f,220)
                st.caption("此線僅用於提醒時間價值，不能預測個人健康、壽命或實際體能。")
            except (ValueError,TypeError,ArithmeticError) as ex:st.warning("情境待核對："+str(ex))
    with tabs[2]:
        st.subheader("季度應花盡花專款｜先保安全底線")
        yy=st.number_input("檢視季度年度",1900,2200,t.year,key=key+"qy")
        qq=st.selectbox("檢視季度",[1,2,3,4],index=(t.month-1)//3,key=key+"qq")
        qname=f"{yy}-Q{qq}";z=d.quarter_summary(p,qname)
        metrics([("季度預算",money(z["target"])),("已登記花費",money(z["actual"])),("尚餘預算",money(z["remaining"])),("已排程未完成",money(z["booked"]))])
        st.caption("預算是規劃上限，不是核准或實際保留。已購買體驗須另外核對月結；此處不自動扣款。")
        if z["usage"] is not None:st.progress(min(1.,float(z["usage"])),text="預算使用率 "+pct(z["usage"]))
        if z["overbook"]:st.warning("已花費＋排程大於預算："+money(z["overbook"]))
        if summary["low_usage"]:st.info("過去兩個已結束季度使用率皆低於 50%；請檢視是否因資金不足、窗口改變或過度儲蓄。")
        with st.form(key+"qform"+qname):
            target=cash("本季規劃預算",z["target"] or 0,key+"target"+qname)
            if st.form_submit_button("儲存季度預算"):
                put(replace(p,"quarters",dict(quarter=qname,target=target,reserve_id=z["reserve_id"]),["quarter"]),"已儲存季度預算")
        if not sandbox and stored:
            with st.container(border=True):
                st.markdown("**現金流專款連動**")
                ch,note=d.reserve_credit(p,m,s,qname)
                match=next((x for x in cashflow_state(m)["items"] if x["id"]==z["reserve_id"]),None)
                metrics([("現金流水庫登記保留",money(float(match["reserved"]) if match else None)),("已排程可沖抵金額",money(ch)),("本月額外試算空間",money(s["dwz"]["additional_room"]))])
                st.caption(note+"｜本月額外試算空間不乘三，不等於季度核准額。建立水庫後仍須在現金流頁核對並手動安排預留；完成體驗後，同步人工核對剩餘水庫。")
                choices={x["id"]:x["name"] for x in cashflow_state(m)["items"] if x["kind"]=="家庭活動" and d.quarter(x["due"])==qname and x["status"]=="待支付"}
                if not z["reserve_id"]:
                    chosen=st.selectbox("連結同季度既有家庭活動專款",[""]+list(choices),format_func=lambda x:choices.get(x,"建立新的零撥款目標"),key=key+"link"+qname)
                    ok=st.checkbox("確認未重複列入現金流、既有里程碑及其他專款",key=key+"linkok"+qname)
                    if st.button("連結／建立專款目標（不付款）",disabled=not ok or z["remaining"] is None or z["remaining"]<=0,key=key+"linkgo"+qname):
                        attempt(lambda:d.sync_reserve(m,qname,today,ok,chosen),"已連結體驗專款，未轉帳")
                elif st.button("解除連結（保留現金流水庫）",key=key+"unlink"+qname):
                    attempt(lambda:d.unlink_reserve(m,qname,today),"已解除連結，原專款保留")
        st.subheader("記憶股息庫")
        st.caption("效用點數 = 主觀效用 × 每年記憶保留係數與折現係數的累計，非金錢或投資報酬。")
        year=st.number_input("記憶回顧年度",1900,2200,t.year,key=key+"memoryyear")
        done=[x for x in summary["rows"] if x["status"]=="已完成" and int(x["completed"][:4])==year]
        metrics([("當年完成體驗",str(len(done))+" 項"),("當年體驗花費",money(sum(d.amount(x["actual"]) for x in done))),("累積主觀效用點數",f"{sum(x['memory'] for x in done):.1f}")])
        report=[f"# {year} 年虛構記憶股息回顧","只包含人工登記體驗；非銀行對帳、非金錢報酬。"]
        for x in done:
            with st.container(border=True):
                st.markdown("**"+x["name"]+"**");st.caption(x["completed"]+"｜"+money(d.amount(x["actual"])));st.write(x["note"] or "尚未填寫回憶")
            report.append(f"## {x['name']}\n{x['completed']}｜{money(d.amount(x['actual']))}｜主觀效用 {x['memory']:.1f} 點\n{x['note']}")
        st.download_button("下載年度記憶回顧（Markdown）","\n\n".join(report),f"dwz_memory_{year}_demo.md","text/markdown",key=key+"memorydownload")
    with tabs[3]:
        st.subheader("暖手傳承｜以贈與人與年度分開核對")
        gr=d.gift_rows(p,None if sandbox else m,today)
        table([{"年度":x["year"],"贈與人":x["donor"],"已確認其他贈與":money(x["other"]),"已登記完成":money(x["completed"]),"計畫中":money(x["planned"]),"適用年度免稅額":money(x["limit"]),"剩餘額度":money(x["remaining"]),"執行後剩餘":money(x["after_remaining"]),"增量估計贈與稅":money(x["incremental_tax"]),"模型稅費預留":money(x["tax_budget"]),"稅務狀態":"與稅務頁資料衝突" if x["conflict"] else "待核對" if x["incremental_tax"] is None else "有限情境"} for x in gr])
        st.caption("年度免稅額按贈與人計算，不是受贈人。稅務模組僅涵蓋已核對年度：2025–2026 每人244萬，2027 每人273萬；遠期未公告不推估。稅額有限試算，不包含財產評價及特殊稅務。")
        with st.expander("新增／編輯生前贈與",expanded=not p["gifts"]):
            items={x["id"]:x for x in p["gifts"]}
            ident=st.selectbox("贈與規劃",["new"]+list(items),format_func=lambda x:"新增贈與" if x=="new" else items[x]["recipient"]+"｜"+items[x]["date"],key=key+"gselect")
            x=deepcopy(items.get(ident,dict(id="",donor=d.DONORS[0],recipient="",date=today,status="計畫中",amount="100000",recipient_age=28,tax_buffer="0",note="")))
            k=key+"gift"+ident
            with st.form(k+"form"):
                x["donor"]=choose("贈與人代號",d.DONORS,x["donor"],k+"donor")
                x["recipient"]=st.text_input("虛構受贈人代號",x["recipient"],max_chars=160,key=k+"recipient")
                x["recipient_age"]=st.number_input("受贈當年情境年齡",0,120,x["recipient_age"],key=k+"age")
                x["date"]=st.date_input("計畫／實際贈與日",date.fromisoformat(x["date"]),min_value=date(1900,1,1),max_value=date(2200,12,31),key=k+"date").isoformat()
                x["status"]=choose("贈與狀態",d.GIFT_STATES,x["status"],k+"status")
                x["amount"]=cash("名目贈與金額",x["amount"],k+"amount")
                x["tax_buffer"]=cash("自行預留稅費（未知年份尤其須核對）",x["tax_buffer"],k+"buffer")
                x["note"]=st.text_area("虛構用途及備註",x["note"],max_chars=500,key=k+"note")
                if st.form_submit_button("儲存贈與情境",type="primary"):
                    x["id"]=uid() if ident=="new" else ident
                    put(replace(p,"gifts",x,["id"]),"已儲存贈與情境（未移轉）")
            if ident!="new" and st.checkbox("確認移除規劃，不改稅務帳本或實際交易",key=k+"delcheck"):
                if st.button("移除贈與情境",key=k+"del"):
                    zz=deepcopy(p);zz["gifts"]=[a for a in zz["gifts"] if a["id"]!=ident];put(zz,"已移除贈與情境")
        with st.expander("核對同年度其他贈與（防止低估稅費）"):
            a,b=st.columns(2)
            with a:yy=st.number_input("贈與年度",1900,2200,t.year,key=key+"gy")
            with b:donor=st.selectbox("核對贈與人",d.DONORS,key=key+"gd")
            prev=next((x for x in p["other_gifts"] if x["year"]==yy and x["donor"]==donor),dict(amount="0",confirmed=False))
            row=next((x for x in gr if x["year"]==yy and x["donor"]==donor),None)
            if row and row["reference"] is not None:st.info("稅務頁登記已完成贈與："+money(row["reference"])+"；其他已完成加本頁已完成需一致。")
            with st.form(key+"other"+str(yy)+donor):
                v=cash("本年度其他贈與（不含本頁已完成及計畫）",prev["amount"],key+"otheramount"+str(yy)+donor)
                checked=st.checkbox("已核對同一贈與人全年其他贈與資料，沒有重複計入",prev["confirmed"],key=key+"othercheck"+str(yy)+donor)
                if st.form_submit_button("儲存核對基礎"):put(replace(p,"other_gifts",dict(year=yy,donor=donor,amount=v,confirmed=checked),["year","donor"]),"已儲存年度贈與核對基礎")
        st.caption("贈與不是一般體驗預算；不自動改寫稅務頁、資產、贈與紀錄或申報資料。受贈年齡只用來檢視時點，沒有固定最佳年齡；實際傳承與稅務需專業核對。")
    st.caption("本版提供規則式人生診斷與試算，不是已串接 AI 投資委員會或 LINE；後續統一介接。")
