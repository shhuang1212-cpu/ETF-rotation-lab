"""Streamlit UX for the fictional risk sandbox and registered-snapshot mode."""
from datetime import date
from decimal import Decimal as D
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from .risk import state,snapshot,scenario,demo_case,save_contract,save_exposures,remove_contract,facts,remedy
from .ledger import replay,num

def _pct(v):return "待確認" if v is None else f"{v:.1f}%"
def _money(v):return "待確認" if v is None else f"NT$ {v:,.0f}"
def _table(rows):
    if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    else:st.info("尚無資料")

def risk_page(m,today,epoch,attempt,metrics):
    st.title("槓桿風險雷達與防禦緩衝池")
    st.caption("Phase 2.2｜契約級維持率・股票曝險・三層預備金・壓力試算")
    st.warning("虛構資料封測。僅供情境試算：非券商即時維持率、非追繳／斷頭預測，不執行還款、匯撥或交易。")
    mode=st.radio("檢視資料",["虛構壓力沙盒","連動帳本（封測）"],horizontal=True,key="risk_mode")
    sandbox=mode=="虛構壓力沙盒"
    model=demo_case(today) if sandbox else m
    r=snapshot(model,today);p=state(model)
    if sandbox:st.caption("獨立示範，不新增或變更家庭帳本。兩筆契約各 300%，正二的壓力係數為 2。")
    label={"danger":"🔴 已知風險超線","unknown":"⚪ 資料或資格待確認","warning":"🟡 有待補強／檢核","ready":"🟢 登記及情境條件符合自訂門檻"}[r["status"]]
    getattr(st,{"danger":"error","unknown":"info","warning":"warning","ready":"success"}[r["status"]])(label)
    metrics([("整戶契約維持率",_pct(r["ratio"]) if r["active"] else "未登記質押"),("有效股票曝險倍數","待確認" if r["leverage"] is None else f'{r["leverage"]:.2f}x'),("第一、二層防禦池",_money(r["pool"])),("最先觸契約線跌幅","未達／不適用" if r["mapped"] and r["tolerance"] is None else _pct(r["tolerance"]))])
    st.caption("整戶比率不代表每份契約安全；曝險倍數＝加權股票市值／扣質押及已登記未付利息的金融淨值（不含房產）。零曝險係數不等於零價格風險。")
    tabs=st.tabs(["壓力測試與補救","契約與展期","曝險與防禦設定"])
    with tabs[0]:
        lft,rgt=st.columns([1.25,1])
        drop=st.slider("模擬市場跌幅（%）",0,100,30,5,key="risk_drop")
        rate=st.number_input("假設年利率增加（百分點）",0.,10.,0.5,0.25,key="risk_rate")
        extra=st.number_input("另加未付利息／費用（合計元，依本金比例分攤）",0.,100000000.,0.,1000.,key="risk_extra")
        sim=scenario(r,str(drop),str(rate),str(extra))
        with lft:
            st.subheader("壓力維持率｜最弱契約不可被平均掩蓋")
            cases=[scenario(r,str(x),str(rate),str(extra)) for x in (0,10,20,30,40,50)]
            if r["active"]:
                fig=go.Figure()
                for c in r["contracts"]:
                    vals=[next(t for t in q["contracts"] if t["id"]==c["id"]).get("ratio") for q in cases]
                    fig.add_bar(name=c["name"],x=["0%","-10%","-20%","-30%","-40%","-50%"],y=[None if x is None else float(x) for x in vals],hovertemplate="%{x}｜%{y:.1f}%<extra>%{fullData.name}</extra>")
                for y,col,name in ((r["green"],"#70bdc5","家庭目標"),(r["floor"],"#d6ac69","家庭底線")):
                    fig.add_hline(y=float(y),line_dash="dash",line_color=col,annotation_text=f"{name} {y:g}%")
                for x in sorted({c["call"] for c in r["contracts"] if c["call"] is not None}):
                    fig.add_hline(y=float(x),line_dash="dot",line_color="#d28b90",annotation_text=f"契約線 {x:g}%")
                fig.update_layout(template="plotly_dark",barmode="group",height=360,margin=dict(t=30,b=25,l=10,r=10),yaxis_title="維持率（%）",paper_bgcolor="#182534",plot_bgcolor="#182534")
                st.plotly_chart(fig,use_container_width=True)
            else:st.info("未登記股票質押本金；壓力維持率不適用。")
            metrics([("情境整戶維持率",_pct(sim["aggregate"])),("情境最低單筆",_pct(sim["weakest"]))])
            if sim["contracts"]:
                _table([{"契約":c["name"],"情境維持率":_pct(c["ratio"]),"回目標需還款":_money(c.get("repay")),"回目標需補認列值":_money(c.get("add")),"回契約線需還款":_money(c.get("call_cash"))} for c in sim["contracts"]])
            st.caption("各項為同一瞬間線性衝擊（跌幅 × 個別係數、價格不小於零），並非歷史機率或正二逐日路徑。利率上升僅影響年度息支出；額外未付費用才增加試算分母。")
        with rgt:
            st.subheader("三層防禦水位")
            metrics([("第一層｜扣專款現金",_money(r["layer1"])),("第二層｜折價後指定短債",_money(r["layer2"])),("第三層｜候選未質押擔保品",_money(r["layer3"])),("生活預備金＋一年內目標缺口",_money(r["reserve"]))])
            if r["reserve"] and r["pool"] is not None:
                st.progress(float(min(D(1),r["pool"]/r["reserve"])),text="預備金目標與一年內缺口覆蓋")
            st.write("補救方案 A｜現金還款")
            metrics([("回目標合計需還款",_money(sim["repay"]) if r["active"] else "不適用"),("保留生活費後現金",_money(r["cash_repay"])),("含壓力短債的理論餘裕",_money(sim["cash_capacity"]))])
            if r["active"] and sim["repay"] is not None and sim["cash_capacity"] is not None:
                st.write("理論資金缺口：",_money(max(D(0),sim["repay"]-sim["cash_capacity"])))
            st.write("補救方案 B｜增提擔保品")
            metrics([("回目標需認列值合計",_money(sim["add"]) if r["active"] else "不適用"),("壓力後候選認列值",_money(sim["third"]))])
            if r["active"] and sim["add"] is not None and sim["third"] is not None:
                st.write("理論認列值缺口：",_money(max(D(0),sim["add"]-sim["third"])))
            st.caption("兩方案互斥比較，金額不重複挪用；候選擔保品須依各券商資格及實際可匯撥時間核對。全戶確認前不顯示可用現金還款額。")
            selected={c["id"]:c for c in sim["contracts"] if c.get("ratio") is not None}
            if selected:
                sid=st.selectbox("單筆補救試算契約",list(selected),format_func=lambda x:selected[x]["name"],key="remedy_loan_"+epoch)
                c=selected[sid]
                cash_ceiling=min(c["debt"],r["cash_repay"] or D(0))
                add_ceiling=sim["third"] or D(0)
                pay=st.number_input("假設使用第一層餘裕還款（元）",min_value=0.,max_value=float(cash_ceiling),value=float(min(cash_ceiling,c["repay"])),step=1000.,key=f"remedy_cash_{epoch}_{sid}_{drop}_{extra}") if cash_ceiling>0 else 0.0
                add=st.number_input("假設增提候選認列額（元）",min_value=0.,max_value=float(add_ceiling),value=float(min(add_ceiling,c["add"])),step=1000.,key=f"remedy_add_{epoch}_{sid}_{drop}_{extra}") if add_ceiling>0 else 0.0
                calc=remedy(c,min(D(str(pay)),c["debt"]),str(add))
                metrics([("方案 A 後維持率","債務歸零（試算）" if calc["cleared"] else _pct(calc["after_repay"])),("方案 B 後維持率",_pct(calc["after_add"]))])
                st.caption("此處只比較選定一筆契約；額度不可在不同契約間重複使用。第二層變現金額未作為立即可用現金。")

        st.subheader("規則風控診斷")
        for msg in r["danger"]:st.error(msg)
        for msg in r["unknown"]:st.info(msg)
        for msg in r["warnings"]:st.warning(msg)
        if not any((r["danger"],r["unknown"],r["warnings"])):st.caption("本次登記值未觸發規則；不等於未來安全。")
        with st.expander("CFA Agent／LINE 未來串接資料（尚未發送）"):
            st.json(facts(r))
    with tabs[1]:
        st.subheader("已登記質押契約")
        _table([{"契約":c["name"],"券商":c["broker"],"本金":_money(c["principal"]),"估計年息":_money(c["annual_interest"]),"年利率":_pct(c["rate"]),"維持率":_pct(c["ratio"]),"到期日":c["maturity"] or "待確認","展期倒數":c["days_left"],"待核對":"；".join(c["issues"])} for c in sorted(r["contracts"],key=lambda x:-x["rate"])])
        metrics([("估計全年質押利息",_money(r["annual_interest"])),("情境升息後年利息",_money(sim["annual_interest"])),("已登記投資息收／質押息","待確認／不適用" if r["interest_cover"] is None else _pct(r["interest_cover"]*100))])
        st.caption("利率排序僅供核對，不等於還款指令；到期提示以已登記日期計算，尚未推播。")
        if not sandbox:
            loans=[x for x in model["loans"] if x["kind"]=="股票質押" and num(x["balance"])>0]
            if not loans:st.info("請先至「編輯財務資料 → 貸款與質押」新增虛構股票質押借款、展期日與券商，再回此頁建立映射。")
            else:
                lm={x["id"]:x for x in loans}
                lid=st.selectbox("選擇帳本既有借款",list(lm),format_func=lambda x:lm[x]["name"],key="risk_loan_"+epoch)
                old=next((c for c in p["contracts"] if c["loan_id"]==lid),{})
                pos=replay(model)["positions"]
                labelmap={f'{x["account"]}｜{x["symbol"]}':x for x in pos}
                prior={f'{a["account"]}｜{a["symbol"]}':a for a in old.get("allocations",[])}
                akey="risk_"+epoch+"_"+lid
                with st.form("risk_contract_"+akey):
                    interest=st.number_input("累計未付利息（元，核對後填 0）",min_value=0.,value=float(old.get("interest",0)),step=100.)
                    call=st.number_input("契約實際追繳／警戒維持率（%）",min_value=1.,max_value=10000.,value=float(old.get("call",140)),step=5.)
                    dt=st.date_input("契約核對日期",date.fromisoformat(old.get("date",today)))
                    alloc=[]
                    st.caption("以下填實際登記質押股數（0＝未配置）；認列率依契約核對，示範預設 100%。")
                    for i,(label,x) in enumerate(labelmap.items()):
                        a,b=st.columns(2);prev=prior.get(label,{})
                        with a:q=st.number_input(label+" 質押股數",min_value=0.,value=float(prev.get("quantity",0)),step=1.,key=akey+"q"+str(i))
                        with b:rec=st.number_input(label+" 認列率（%）",min_value=0.01,max_value=100.,value=float(prev.get("recognition",100)),key=akey+"r"+str(i))
                        if q>0:alloc.append(dict(account=x["account"],symbol=x["symbol"],quantity=str(q),recognition=str(rec)))
                    confirm=st.checkbox("已核對借款本金、利息、追繳線、股數、認列率及日期（虛構）")
                    if st.form_submit_button("儲存契約核對",type="primary"):attempt(lambda:save_contract(m,dict(loan_id=lid,interest=str(interest),call=str(call),date=dt.isoformat(),allocations=alloc),confirm),"已儲存風控映射；貸款及庫存未變動")
                if old and st.button("移除映射（不刪除借款）",key="risk_remove_"+akey):attempt(lambda:remove_contract(m,lid),"已移除映射")
    with tabs[2]:
        st.subheader("持股曝險與補擔保資格")
        st.caption("逐一核對，不依標的代號自動猜測。原型/正二的 1/2 僅為示例；Beta 與槓桿不是同一概念。短債可有價格風險。")
        if sandbox:
            _table([{"代號":x["symbol"],"股票曝險係數":x["exposure"],"壓力係數":x["beta"],"類別":x["kind"],"候選補擔保":x["eligible"]} for x in p["exposures"]])
        else:
            old={(x["account"],x["symbol"]):x for x in p["exposures"]}
            pos=replay(model)["positions"]
            kinds=["股票／ETF","短債／防禦","其他"]
            with st.form("risk_exposure_"+epoch):
                lim=st.number_input("家庭有效股票曝險上限（x）",0.1,10.,float(p["leverage_limit"]),0.1)
                edited=[]
                for i,x in enumerate(pos):
                    k=(x["account"],x["symbol"]);prev=old.get(k,{})
                    st.write(x["account"]+"｜"+x["symbol"]+"｜"+str(x["quantity"])+" 股")
                    a,b,c=st.columns(3)
                    with a:kind=st.selectbox("分類",kinds,index=kinds.index(prev.get("kind",kinds[0])),key=f"risk_kind_{epoch}_{i}")
                    with b:ex=st.number_input("股票曝險倍數",0.,5.,float(prev.get("exposure",1.)),0.1,key=f"risk_ex_{epoch}_{i}")
                    with c:beta=st.number_input("壓力係數",0.,5.,float(prev.get("beta",1.)),0.1,key=f"risk_beta_{epoch}_{i}")
                    a,b=st.columns(2)
                    with a:ok=st.checkbox("剩餘未質押股數具候選補擔保資格",value=prev.get("eligible",False),key=f"risk_eligible_{epoch}_{i}")
                    with b:rec=st.number_input("候選認列率（%）",0.,100.,float(prev.get("recognition",0)),5.,key=f"risk_rec_{epoch}_{i}")
                    edited.append(dict(account=k[0],symbol=k[1],kind=kind,exposure=str(ex),beta=str(beta),eligible=ok,recognition=str(rec)))
                confirm=st.checkbox("已逐筆核對各項假設與候選匯撥資格（虛構）")
                if st.form_submit_button("儲存曝險設定",type="primary"):attempt(lambda:save_exposures(m,edited,lim,confirm),"已保存風控參數；未變動實際財務")
            st.caption("生活預備金門檻、短債防禦標的與折價率沿用「家庭財富總覽 → 設定家庭決策參數」；修改後須重新完成全戶盤點。")
    st.caption("連動帳本：風控鎖定會同步總覽、家庭健檢及 ETF 草稿；目前有股票質押仍禁止帳本連動草稿，直到完成逐筆交易後風控驗證。OCR 契約自動解析、歷史多因子股災、LINE 推播留待後續。")
