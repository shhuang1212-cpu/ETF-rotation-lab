"""Fictional-only annual tax scenarios and cross-module reserve reference."""
from datetime import date
from decimal import Decimal as D
import streamlit as st
import plotly.graph_objects as go
from .cashflow_ui import money,pct,table,chart
from .cashflow import state as cf_state,KINDS
from .decision import decision_snapshot
from .tax import (RULES,RULE_VERSION,EXEMPT_TYPES,PERSON_FIELDS,LADDER_CHECKS,GIFT_EXEMPT,
                  AMT_THRESHOLD,state,blank,person,calculate,validate_record,save,remove,demo,
                  snapshot,nhi,gift,rent_scenario,housing_sale,income_scenario,distribution_scenario,gift_timing)
LABELS=dict(salary="應稅薪資（已排除合法勞退自提）",dividend="境內適用雙軌股利／盈餘",interest="符合儲蓄投資扣除的利息",rent="已核對應稅租賃淨所得",other="其他已分類綜合應稅所得",overseas="境外全年所得淨額（非市值）")
def amount(label,v=0,**kwargs):
    return str(st.number_input(label,min_value=0.,max_value=1e15,value=float(v),step=10000.,format="%.0f",**kwargs))
def tax_page(m,today,epoch,attempt,metrics):
    st.title("個人稅務｜報稅與節稅")
    st.caption("Phase 2.5｜家庭申報情境、海外基本所得額、稅費水庫與財富階梯")
    st.warning("虛構資料封測。禁止上傳真實報稅檔、扣繳憑單、姓名、身分證明及帳號；本頁為有限範圍試算，不是正式申報或個人化節稅指示。")
    mode=st.radio("檢視資料",["虛構稅務沙盒","連動帳本（封測）"],horizontal=True,key="tax_mode")
    sandbox=mode=="虛構稅務沙盒";t=date.fromisoformat(today)
    year=st.selectbox("所得年度（報稅為次年五月）",list(RULES),index=1,format_func=lambda y:f"民國 {y} 年（{y+1911} 所得／{y+1912} 申報）",key="tax_year")
    k=f"tax_{mode}_{year}_{epoch}"
    stored=next((x for x in state(m)["records"] if x["year"]==year),None)
    old=st.session_state.get("tax_sandbox_"+str(year),demo(year,today)) if sandbox else stored
    r=old or blank(year);z=calculate(r) if old else None
    if sandbox:st.caption("獨立虛構收入；可重算但不寫入家庭帳本。")
    elif old is None:st.info("本年度尚未建立試算，未填資料不視為零。")
    else:st.caption("登記日期："+r["as_of"]+"｜人工核對："+("已標記" if r["reviewed"] else "待核對"))
    if z:
        b=z["best"]
        metrics([("模型內最低年度所得稅（含基本稅差額）",money(b["tax"])),
                 ("相對基準估計節稅",money(z["saved"])),("最高適用綜所稅級距",pct(b["marginal"])),
                 ("基本所得額／750萬",pct(b["base"]/AMT_THRESHOLD))])
        st.info(f"模型內最低組合：{b['route']}＋{b['deduction']}扣除＋{b['div_method']}｜"+("估計補繳 "+money(z["due"]) if b["balance"]>=0 else "估計退稅 "+money(z["refund"])))
    else:metrics([(x,"待確認") for x in ("年度所得稅","估計節稅","適用級距","基本所得額")])
    st.caption("基準為全戶合併＋標準扣除＋股利合併抵減，非實際去年稅額。稅率由所得決定，不由財富階梯決定。")
    tabs=st.tabs(["綜所稅與股利精算","海外所得與傳承","節稅行動與不動產","年度資料與稅費水庫"])
    with tabs[0]:
        if z:
            l,rr=st.columns(2)
            with l:
                st.subheader("股利雙軌計稅")
                for v in (z["a"],z["b"]):
                    with st.container(border=True):
                        st.write(v["div_method"]);metrics([("年度模型稅額",money(v["tax"])),("股利抵減",money(v["credit"])),("基本稅差額",money(v["topup"]))])
                        st.caption(v["route"]+"｜"+v["deduction"]+"扣除")
                st.caption("比較已包含相同年度之基本稅額、海外稅額可扣抵情境；不是只比較股利單獨稅率。股利抵減可能退稅。")
            with rr:
                st.subheader("全年所得來源（已分類）")
                f=go.Figure(go.Bar(x=[float(z["income"][x]) for x in PERSON_FIELDS],y=["薪資","境內股利","合格利息","租賃淨所得","其他綜合所得","海外所得"],orientation="h",marker_color=["#90c5c5","#8299d5","#c5a879","#93a9a3","#b4a0cb","#688fb0"]))
                f.update_layout(yaxis=dict(autorange="reversed"));chart(f)
                metrics([("全年預扣／可沖抵",money(D(r["withheld"]))),("預估補退稅（負為退）",money(b["balance"])),("基本生活費差額",money(b["living"]))])
            st.subheader("申報路徑比較")
            table([{"夫妻計稅":x["route"],"扣除":x["deduction"],"股利":x["div_method"],"綜合所得淨額":money(x["net"]),"一般稅額(抵減前)":money(x["general"]),"抵減":money(x["credit"]),"最低稅負加計":money(x["topup"]),"估計年稅額":money(x["tax"]),"估計補退":money(x["balance"])} for x in sorted(z["options"],key=lambda x:x["tax"])])
            st.caption("全戶合併申報；已婚可比較5種計稅方式×2扣除×2股利。級距為各計稅區塊最高一級；分開28%股利另計。各區塊應稅所得不互相轉移未用扣除。")
        else:st.info("請至「年度資料與稅費水庫」登記並試算。")
        if z:
            st.subheader("ETF 新增配息｜稅後現金殖利率")
            st.caption("相對於上方基準申報戶「尚未列入」的新增年度配息；勿重複輸入已含於年度所得的金額。")
            l,rr=st.columns(2)
            with l:
                mv=amount("假設投資市值",1000000,key=k+"etf_mv")
                domestic=amount("已分類境內股利",30000,key=k+"etf_d")
                overseas=amount("已分類海外所得",10000,key=k+"etf_o")
                non_taxable=amount("已確認不計入本模型所得的現金分配",10000,key=k+"etf_n")
                bases=st.text_input("實際／假設各次境內股利計費基礎（逗號分隔，合計等於境內股利）","30000",key=k+"etf_bases")
            with rr:
                try:
                    v=distribution_scenario(r,0,mv,domestic,overseas,non_taxable,[x.strip() for x in bases.split(",") if x.strip()])
                    metrics([("稅前現金殖利率",pct(v["yield_gross"])),("估計稅後現金殖利率",pct(v["yield_net"])),("新增所得稅差額",money(v["tax_change"])),("補充保費情境",money(v["nhi"]))])
                except (ValueError,ArithmeticError) as e:st.error(str(e))
                st.caption("不是總報酬率；不含本金漲跌、海外預扣及匯率。如果配息涉及其他成本或海外稅額須另核對；不得將未分類配息直接視為免稅。")
            st.subheader("年底所得情境")
            l,rr=st.columns(2)
            with l:
                typ=st.selectbox("新增已分類所得",["salary","overseas"],format_func=lambda x:"本人應稅薪資／獎金" if x=="salary" else "本人海外已實現所得",key=k+"add_kind")
                extra=amount("假設本年新增金額",100000,key=k+"add_amount")
            with rr:
                q=income_scenario(r,0,{typ:extra})
                metrics([("估計年度所得稅增加",money(q["delta"])),("新基本所得額",money(q["after_base"]))])
            st.caption("年度內單次比較，不推估尚未完整公告之116所得稅參數，亦不表示交易實現年份可以任意選擇。")
        st.subheader("單次給付｜二代健保試算")
        ca,cb,cc=st.columns(3)
        with ca:eligible=amount("已核對單次計費所得／收入",20000,key=k+"nhi")
        with cb:st.metric("預估補充保費",money(nhi(eligible)))
        with cc:
            cost=amount("假設替代情境完整交易成本",0,key=k+"cost")
            st.metric("即使全數省去保費的最大淨差",money(nhi(eligible)-D(cost)))
        st.caption("僅適用一般非雇主／自營業主股利及一般符合扣費條件之利息、租金，無特殊免扣資格；以實際一次給付之計費基礎計算，不以全部ETF配息代替。未達2萬為0，達門檻全額計，單次上限1,000萬。成本比較是上限試算，未含行情變動與其他稅負，不提供拆單規避或交易指令。")
    with tabs[1]:
        if z:
            st.subheader("最低稅負制 AMT")
            metrics([("列入基本所得額的海外所得",money(z["overseas_in"])),("基本所得額",money(z["best"]["base"])),("距750萬基本所得額門檻",money(z["amt_space"])),("估計基本稅差額（扣抵後）",money(z["best"]["topup"]))])
            st.progress(float(min(D(1),z["best"]["base"]/AMT_THRESHOLD)))
            st.caption("戶內海外全年所得達100萬即全額計入；基本所得額另含綜合所得淨額、分開計稅股利及其他核對項目。750萬不是單獨海外免稅額，也不是交易額。僅實現且符合分類的所得。")
            st.write("海外已納稅額估計扣抵："+money(z["best"]["foreign_credit"]))
        st.subheader("跨年度現金贈與情境")
        gy=st.selectbox("贈與發生年度",list(GIFT_EXEMPT),index=1,key=k+"gift_y")
        la,lb=st.columns(2)
        for i,col in enumerate((la,lb)):
            with col:
                given=amount(f"贈與人 {'A' if i==0 else 'B'} 全年已計入贈與總額",r["gift_a" if i==0 else "gift_b"] if gy==year else 0,key=k+f"gift{i}{gy}")
                g=gift(gy,given)
                metrics([("個別年度免稅額",money(g["limit"])),("尚餘額度",money(g["remaining"])),("一般現金贈與估計稅額",money(g["tax"]))])
        st.caption("114／115：每位贈與人244萬；116：273萬。贈與人各自歸戶，不是每位受贈人。限一般已核對應計入的現金贈與、沒有其他扣除及抵稅；不動產、配偶間贈與、農地、信託及死亡前贈與併入遺產等特殊規則須另查。")
        with st.expander("同一贈與人：115／116跨年度試算"):
            l,rr=st.columns(2)
            with l:
                planned=amount("預計新增贈與總額",4000000,key=k+"gift_plan")
                y1=amount("115年度原已計入贈與",0,key=k+"gift_used")
                y2=amount("116年度原已計入贈與",0,key=k+"gift_used_next")
                next_amount=amount("其中預計116年度實際贈與",2000000,key=k+"gift_next")
            with rr:
                try:
                    q=gift_timing(115,planned,y1,y2,next_amount)
                    metrics([("集中115年新增稅額",money(q["concentrated"])),("分年新增稅額",money(q["split"])),("情境差額",money(q["difference"]))])
                except ValueError as e:st.error(str(e))
            st.caption("只比較真實贈與日期不同之情境；未發生贈與不事後更改日期，未計特殊規則。")
    with tabs[2]:
        st.subheader("財富階梯節稅盤點")
        if sandbox:
            level=st.selectbox("示範財富階梯",list(LADDER_CHECKS),index=2,format_func=lambda x:f"Level {x}",key=k+"ladder")
        else:
            s=decision_snapshot(m,today);level=s["ladder"]["level"]
            st.write(f"依已登記淨資產：Level {level}" if level is not None else "財富階梯待估值")
        if level:
            for task in LADDER_CHECKS[level]:st.write("• "+task)
        if z:
            if z["best"]["marginal"]>=D(".2"):st.write("• 檢視適用薪資、勞退自提及資金鎖定需求；不是自動扣除。")
            if z["income"]["dividend"]:st.write("• 以配息通知之所得分類核對境內股利，不將資本利得或收益平準金一概視為54C。")
            if z["best"]["base"]>=7000000:st.warning("基本所得額接近或超過示範警戒線700萬，核對海外所得、匯率、已實現成本與憑證。")
            if z["due"]>0:st.write("• 查核次年五月稅費水庫；不得以預估退稅作可動用資產。")
        if z:
            with st.expander("勞退自提6%情境（額外提繳）"):
                cap=amount("已核對可額外提繳的全年法定金額",0,key=k+"labor_cap")
                extra=amount("假設額外提繳",0,key=k+"labor_extra")
                if D(extra)>min(D(cap),D(r["people"][0]["salary"])):st.warning("提繳金額不得超過已核對的剩餘法定額度及應稅薪資。")
                else:
                    q=income_scenario(r,0,{"salary":-D(extra)})
                    metrics([("估計減少所得稅",money(-q["delta"])),("減少可動用現金（扣估計節稅）",money(D(extra)+q["delta"]))])
                st.caption("自提資格、月提繳工資級距與剩餘比例須人工核對（一般勞工依法自願提繳不逾6%）；薪資已排除當年已自提額，本試算僅比較額外自提，不自動核准。")
        st.caption("階梯決定盤點優先順序，並非依資產給予稅率或保證省稅。低階梯亦可能有高所得。")
        st.subheader("不動產租賃所得比較")
        l,rr=st.columns(2)
        with l:
            residential=st.checkbox("一般房屋出租，適用43%必要費用標準情境",True,key=k+"house")
            gross=amount("已核對全年計稅租金收入（含應計的押金利息）",600000,key=k+"gross")
            exp=amount("已核對可列必要費用（純土地僅輸入可扣地價稅）",200000,key=k+"expenses")
        with rr:
            v=rent_scenario(gross,exp,residential)
            metrics([("43%費用標準：淨所得",money(v["standard"])),("核實費用：淨所得",money(v["actual"]))])
            st.caption(" 43%為114年度官方標準；115年度先作參考，正式標準公告後須複核。不含公益出租等特殊減免；不將房貸本金、單純預留或全部工程支出當成必然可扣費用。不是營運現金流；需人工核對後輸入年度所得。")
        st.subheader("房地合一稅持有情境")
        l,rr=st.columns(2)
        with l:
            acquired=st.date_input("一般取得日",date(2020,1,1),min_value=date(2016,1,1),key=k+"acquired")
            sold=st.date_input("假設出售日",t,key=k+"sold")
            gain=amount("已核對房地課稅所得額（非成交價、非淨值）",3000000,key=k+"gain")
            self_home=st.checkbox("已確認符合自住優惠全部資格（含連續6年居住、無出租營業、6年一次限制）",key=k+"home")
        with rr:
            try:
                v=housing_sale(acquired.isoformat(),sold.isoformat(),gain,self_home)
                metrics([("情境稅率",pct(v["rate"])),("估計房地合一稅",money(v["tax"]))])
                for d,n in v["next_dates"]:st.caption(f"{n}年持有周年：{d}；普通級距在超過年限後才變更。")
            except ValueError as e:st.error(str(e))
            st.caption("限境內居住者、2016年後一般取得之適用新制物件；不含特殊取得、非自願、重購退稅與土增稅。房地合一稅不自動計入綜所稅。")
    with tabs[3]:
        st.subheader("年度所得資料｜手動核對")
        married=st.checkbox("夫妻合併申報情境",r["married"],key=k+"married")
        adults=2 if married else 1
        dep=st.number_input("符合扶養資格人數",0,10,int(len(r["people"])-(2 if r["married"] else 1)),key=k+"deps")
        old_adults=2 if r["married"] else 1
        olds=r["people"][:old_adults]+([person()] if married and not r["married"] else [])
        olds=olds[:adults]+r["people"][old_adults:]
        funds={"":"未連結／不自動扣款"}
        if not sandbox:
            used={x["reserve_id"] for x in state(m)["records"] if x["year"]!=year}
            funds.update({x["id"]:x["name"]+"｜"+x["due"] for x in cf_state(m)["items"] if x["kind"]==KINDS[0] and x["id"] not in used and date.fromisoformat(x["due"]).year==year+1912})
        with st.form(k+f"form{adults}{dep}"):
            ppl=[]
            for i in range(adults+dep):
                p=olds[i] if i<len(olds) else person()
                with st.expander("本人" if i==0 else "配偶" if i==1 and married else f"扶養成員 {i-adults+1}",expanded=i==0):
                    choices=EXEMPT_TYPES[:2] if i<adults else EXEMPT_TYPES
                    kind=st.selectbox("已核對免稅額資格",choices,index=choices.index(p["kind"]) if p["kind"] in choices else 0,key=k+f"person{i}kind")
                    disabled=st.checkbox("已核對身心障礙特別扣除資格",p["disabled"],key=k+f"person{i}disabled")
                    c=st.columns(2);v={}
                    for j,x in enumerate(PERSON_FIELDS):
                        with c[j%2]:v[x]=amount(LABELS[x],p[x],key=k+f"person{i}{x}")
                    ppl.append(person(kind,disabled=disabled,**v))
            l,rr=st.columns(2)
            with l:
                itemized=amount("已核對列舉扣除合計（含各項法定上限）",r["itemized"])
                education=amount("已核對教育／幼兒學前特別扣除合計",r["education_preschool"])
                other_amt=amount("其他已核對應計基本所得額（不含海外及分開股利）",r["other_amt"])
                foreign=amount("同年海外已納稅且有憑證之所得稅",r["foreign_tax"])
            with rr:
                withheld=amount("可沖抵本年度申報稅額的已預扣款",r["withheld"])
                ga=amount("本人全年應計贈與總額",r["gift_a"])
                gb=amount("配偶全年應計贈與總額",r["gift_b"]) if married else "0"
                fund=st.selectbox("既有次年綜所稅專款",list(funds),index=list(funds).index(r["reserve_id"]) if r["reserve_id"] in funds else 0,format_func=lambda x:funds[x])
            st.caption("列舉需已人工核對資格與上限；115年度合格社會保險費可核實列舉，不受2.4萬元一般保險費上限。薪資使用已扣勞退自提後應稅薪資，再按法定薪資特別扣除額；本版不支援薪資必要費用替代法。")
            st.caption("長照／房租特別扣除及排富、財產交易損失、投資抵減、CFC特殊情況、不動產特殊稅制與其他未建模項目須另外複核，不輸入未驗證數值。")
            review=st.checkbox("已核對全部虛構所得及申報戶成員（含海外與未填項確為零）、無未建模扣除／特殊情況",False)
            confirm=st.checkbox("僅虛構資料，連結的年度專款專供此年度綜所稅、不包含房屋地價稅")
            if st.form_submit_button("重算沙盒" if sandbox else "儲存年度規劃（不記帳）",type="primary"):
                row=dict(year=year,married=married,people=ppl,itemized=itemized,education_preschool=education,other_amt=other_amt,foreign_tax=foreign,withheld=withheld,gift_a=ga,gift_b=gb,as_of=today,reviewed=review,reserve_id=fund,rule_version=RULE_VERSION)
                if not confirm:st.error("請確認虛構資料與專款口徑")
                elif sandbox:
                    try:
                        validate_record(row);st.session_state["tax_sandbox_"+str(year)]=row;st.rerun()
                    except ValueError as e:st.error(str(e))
                else:attempt(lambda:save(m,row,confirm),"已儲存年度稅務規劃，未變更現金餘額")
        if not sandbox and stored:
            v=next(x for x in snapshot(m,today)["rows"] if x["year"]==year)
            st.subheader("既有報稅水庫核對")
            metrics([("預估補繳",money(v["due"])),("現金流已保留",money(v["reserved"])),("估計未備金額",money(v["gap"]))])
            st.caption("專款狀態："+v["status"]+"｜僅引用現金流中的既有年度大額支出，未連結估算不改寫銀行、資產負債或歷史預算。若已支付需另核對申報及實付。")
            sure=st.checkbox("確認移除此年度稅務規劃（保留原年度專款）",key=k+"remove")
            if st.button("移除年度規劃",disabled=not sure,key=k+"delete"):attempt(lambda:remove(m,year,sure),"已移除年度規劃")
        st.subheader("年度法規參數")
        q=RULES[year]
        table([{"項目":"一般免稅額","金額":money(q["exemption"])},{"項目":"70歲以上合格者免稅額","金額":money(q["senior"])},{"項目":"受扶養未成年子女免稅額","金額":money(q["minor"])},{"項目":"單身標準扣除額","金額":money(q["standard"])},{"項目":"薪資特別扣除額上限","金額":money(q["salary"])},{"項目":"每人基本生活費","金額":money(q["living"])}])
        st.caption("法規版本 "+RULE_VERSION+"；綜所稅僅114/115，116贈與已公告；未將未公布年度參數視為已生效。")
        st.markdown("[財政部115年度基本生活費與稅制](https://www.mof.gov.tw/singlehtml/384fb3077bb349ea973e7fc6f13b6974?cntId=eaa048b49f3e42b6a31f9851fc907866) · [財政部稅務入口網](https://www.etax.nat.gov.tw/) · [健保署補充保費](https://www.nhi.gov.tw/ch/cp-3283-34642-2589-1.html)")
