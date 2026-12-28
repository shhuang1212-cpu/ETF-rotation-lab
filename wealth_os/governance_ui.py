"""Streamlit view for the fictional governance/operations simulator."""
import streamlit as st
from datetime import date,timedelta
from decimal import Decimal
import json
from . import governance as g
from . import governance_pdf as pdf
from .ledger import demo_model,base_model,digest
from .insurance import load_sample

def cash(v):return "待核對" if v is None else f"NT$ {v:,.0f}"
def pct(v):return "待核對" if v is None else f"{v:.1%}"
def mult(v):return "待核對" if v is None else f"{v:.2f}x"
def table(rows):
    if rows:st.dataframe(rows,hide_index=True,use_container_width=True)
    else:st.caption("尚無資料")
def amount(label,value,key,hi=1000000):return st.number_input(label,min_value=0,max_value=hi,value=value,step=1,key=key)
def show():
    return st.session_state["gov_state"]
def change(fn,message):
    try:
        n=fn();g.validate(n);st.session_state["gov_state"]=n
        st.session_state["gov_rev"]=st.session_state.get("gov_rev",0)+1
        st.session_state.pop("gov_pdf",None)
        st.session_state["gov_flash"]=message;st.rerun()
    except (ValueError,TypeError,ArithmeticError,KeyError) as e:st.error(str(e))
def page(m,today,epoch,attempt,metrics):
    dt=date.fromisoformat(today)
    if st.session_state.get("gov_date")!=today:
        st.session_state["gov_date"]=today;st.session_state["gov_state"]=g.default_state(today)
        st.session_state["gov_rev"]=0;st.session_state.pop("gov_pdf",None);st.session_state.pop("gov_economics",None)
    s=show();g.validate(s);rev=st.session_state["gov_rev"];k=f"gov_{today}_{rev}_"
    st.title("家庭治理與 SaaS 商業化")
    st.caption("Phase 2.11｜家庭角色演練・多戶隔離測試・訂閱與 FinOps・交接快照")
    st.warning("獨立虛構封測：下方角色切換、租戶、方案、會員收入與事件均為情境模擬，不是登入、正式 RLS、金流或法律審查。現有全站導覽尚未套用角色閘門；禁止輸入真實個資、帳密或 API Key。")
    st.caption("架構：工作階段沙盒／現行帳本仍獨立 ｜ 多租戶 RLS：尚待後端驗證 ｜ 法遵：示範聲明，未對外營運")
    if "gov_flash" in st.session_state:st.info(st.session_state.pop("gov_flash"))
    mode=st.radio("治理視角",["家庭治理與權限（內控）","SaaS 營運與定價（對外）"],key="gov_mode",horizontal=True)
    x=st.session_state.get("gov_economics",g.sample_economics())
    try:e=g.economics(x)
    except ValueError:e=g.economics(g.sample_economics())
    metrics([("情境活躍付費家庭",f"{e['paid']} 戶"),("情境月經常性收入 MRR",cash(e["mrr"])),("情境淨留存率 NRR",pct(e["nrr"])),("情境顧問完成數",f"{e['consult']} 件")])
    st.caption(f"全為虛構同一月營運模型｜淨增 {e['net_add']:+} 戶｜續訂 {pct(e['renewal'])}｜ARR {cash(e['arr'])}｜顧問收入不計入 MRR")
    if mode=="家庭治理與權限（內控）":
        a,b=st.columns(2)
        with a:
            actor=st.selectbox("虛構角色",list(g.USERS)+["SIM-UNKNOWN","SIM-OPERATOR"],key="gov_actor")
        with b:
            target=st.selectbox("嘗試存取的虛構家庭",list(g.TENANTS),key="gov_target")
        r=g.role(s,actor,target)
        ctx=f"{actor}_{target}_{epoch}_{rev}"
        k += actor+"_"+target+"_"
        if st.session_state.get("gov_pdf_ctx")!=ctx:
            st.session_state.pop("gov_pdf",None);st.session_state["gov_pdf_ctx"]=ctx
        tabs=st.tabs(["家庭角色與沙盒隔離","緊急交接快照","身分聲明與 AI 配額"])
        with tabs[0]:
            st.subheader("角色矩陣｜RBAC 與方案閘門")
            st.caption("此處檢查對指定沙盒的存取；正式部署仍需要可信身分驗證、資料庫 RLS、服務端授權和撤銷機制。")
            plan=s["tenants"][target]["plan"] if r else None
            if r:
                st.info(f"已通過虛構路由驗證：{target}／{r}／{plan}（沒有真實登入）")
            else:st.warning("拒絕存取：不同家庭、未知身分、已撤銷成員或營運者不是家庭成員。")
            table([{"操作":act,**{role:("允許" if g.allows(s,f"{target}-{role}",target,act) else "拒絕") for role in g.ROLES}} for act in g.ACTIONS] if r else [])
            if r:
                st.caption("子女僅能看教育範例；配偶預覽不含實際或完整明細。")
                if r=="子女":st.write("教育唯讀：淨資產＝資產減負債；先瞭解風險與預算，再規劃目標。")
                elif r=="配偶":st.write("白話視角：請與戶長共同核對生活預備金、重要繳款與家庭目標；不顯示金額。")
                else:st.write("戶長視角：可演練方案允許的決策草稿、權限與交接；不執行交易。")
            if g.allows(s,actor,target,"設定成員"):
                st.subheader("虛構成員啟用與撤銷")
                st.caption("只操作固定示範席位，不寄邀請、不寄送電子郵件、不影響真實家人。")
                which=st.selectbox("變更席位",list(g.ROLES[1:]),key=k+"member")
                enabled=st.checkbox("啟用選定席位",value=which in s["tenants"][target]["active"],key=k+"enabled_"+which)
                ok=st.checkbox("確認僅變更虛構角色",key=k+"member_ok")
                if st.button("套用虛構成員權限",disabled=not ok,key=k+"member_btn"):
                    change(lambda:g.change_member(s,actor,target,which,enabled,today,True),"已更新虛構席位")
            st.subheader("隔離檢查")
            rows=[]
            for src,dst,act in [("SIM-A-戶長","SIM-A","白話總覽"),("SIM-A-戶長","SIM-B","財務明細"),("SIM-B-戶長","SIM-A","財務明細"),("SIM-OPERATOR","SIM-A","白話總覽"),("SIM-UNKNOWN","SIM-A","白話總覽"),("SIM-A-子女","SIM-A","財務明細")]:
                rows.append({"測試身分":src,"目標":dst,"操作":act,"結果":"允許" if g.allows(s,src,dst,act) else "拒絕"})
            table(rows)
        with tabs[1]:
            st.subheader("緊急接手｜提醒不等於授權")
            if g.allows(s,actor,target,"白話總覽"):
                rem=g.reminder(s,actor,target,today)
                st.write(f"模擬未登入 {rem['elapsed']} 天；{'達到提醒門檻' if rem['due'] else '未到提醒門檻'}。")
                st.caption("達門檻只產生畫面提醒，不會發送 LINE、不自動啟用配偶或交付帳戶密語。")
                if rem["request"]:st.info("已有虛構配偶交接申請，待戶長與專業人士確認。")
            if g.allows(s,actor,target,"設定成員"):
                row=s["tenants"][target]
                with st.expander("設定模擬未登入天數與提醒門檻"):
                    elapsed=amount("假設未登入天數",(dt-date.fromisoformat(row["last_seen"])).days,k+"elapsed",3650)
                    days=st.slider("提醒門檻（天）",30,180,row["handover_days"],key=k+"delay")
                    ok=st.checkbox("確認只設定模擬提醒",key=k+"rem_ok")
                    if st.button("儲存虛構提醒條件",disabled=not ok,key=k+"rem_btn"):
                        change(lambda:g.set_handover(s,actor,target,(dt-timedelta(days=elapsed)).isoformat(),days,today,True),"已更新提醒情境")
            if r=="配偶" and g.allows(s,actor,target,"交接申請"):
                ok=st.checkbox("確認提出示範申請，非正式授權",key=k+"request_ok")
                if st.button("提出虛構交接申請",disabled=not ok or s["tenants"][target]["requested"],key=k+"request_btn"):
                    change(lambda:g.request(s,actor,target,today,True),"已記錄示範交接申請")
            if g.allows(s,actor,target,"加密交接匯出"):
                st.subheader("加密緊急交接 PDF")
                sources=["獨立虛構案例"]+ (["連動當前試用帳本（去識別）"] if target=="SIM-A" else [])
                source=st.radio("交接資料來源",sources,key=k+"source")
                if target=="SIM-A" and source==sources[-1] and len(sources)>1:
                    model=m
                elif target=="SIM-A":
                    model=load_sample(demo_model(),today)
                else:model=base_model(today)
                snap=g.handover_snapshot(model,today)
                st.caption("僅彙整登記數值、匿名帳戶序號、負債類型、保單筆數與質押核對 SOP；不包含原始帳戶名、帳密、保單號碼或聯絡資料。")
                table([{"登記項目":"券商帳戶","筆數":snap["account_count"]},{"登記項目":"負債","筆數":snap["loan_count"]},{"登記項目":"質押負債","筆數":snap["pledge_count"]},{"登記項目":"保單","筆數":snap["policy_count"]}])
                tag=digest(json.dumps(snap,ensure_ascii=False,sort_keys=True).encode())
                if st.session_state.get("gov_pdf_tag")!=tag:st.session_state.pop("gov_pdf",None)
                st.session_state["gov_pdf_tag"]=tag
                accepted=r in s["tenants"][target]["accepted"]
                if not accepted:st.info("先到「身分聲明與 AI 配額」確認試用聲明，再匯出。")
                if not pdf.available():st.warning("PDF 加密元件未安裝，不提供明文替代。")
                with st.form(k+"pdf_form",clear_on_submit=True):
                    pw=st.text_input("獨立示範密語（12–64 ASCII 字元）",value="",type="password",max_chars=64)
                    pw2=st.text_input("再次輸入示範密語",value="",type="password",max_chars=64)
                    ok=st.checkbox("確認僅有虛構資料，並自行保管密語")
                    if st.form_submit_button("產生 AES-256 加密 PDF",disabled=not accepted or not pdf.available()):
                        st.session_state.pop("gov_pdf",None)
                        try:
                            if not ok or pw!=pw2:raise ValueError("請確認封測資料與密語一致")
                            n=g.log_export(s,actor,target,today,True)
                            out=pdf.encrypted_pdf(snap,pw)
                            # Keep revision unchanged to present download; append only audit.
                            st.session_state["gov_state"]=n;st.session_state["gov_pdf"]=out
                        except Exception as ex:
                            st.error(str(ex) if isinstance(ex,ValueError) else "PDF 加密產生失敗；沒有明文匯出")
                if "gov_pdf" in st.session_state:
                    st.download_button("下載加密交接快照 PDF",st.session_state["gov_pdf"],"Wealth_OS_demo_handover.pdf","application/pdf",key=k+"pdf_dl")
                    st.caption("密語遺失不可復原；勿把密語和檔案放在同一個通訊訊息。")
            else:st.caption("無加密快照匯出權限；提醒或申請不會改變此權限。")
        with tabs[2]:
            st.subheader("試用聲明與 AI 用量")
            st.write(g.NOTICE)
            st.caption("版本 "+g.NOTICE_VERSION+"｜確認紀錄僅存於本次虛構工作階段，不是有效電子簽署。")
            if r:
                row=s["tenants"][target];p=row["plan"];accepted=r in row["accepted"]
                if accepted:st.info("目前角色已確認本示範聲明。")
                else:
                    ok=st.checkbox("已閱讀並確認此虛構封測聲明",key=k+"notice_ok")
                    if st.button("記錄示範聲明確認",disabled=not ok,key=k+"notice_btn"):
                        change(lambda:g.accept_notice(s,actor,target,today,True),"已記錄示範聲明")
                used=row["usage"].get(today[:7],0);limit=s["quota"][p]
                st.write(f"{p}｜本月模擬 AI 用量 {used} / {limit} 次；不涉及真實 Token 或費用。")
                if limit:st.progress(min(1,used/limit))
                if g.PERMITTED_TASKS[r]:
                    task=st.selectbox("模型路由任務",list(g.TASKS),key=k+"task")
                    feature,route,_=g.TASKS[task]
                    st.caption(f"{route}｜須解鎖 {feature}，且符合角色權限。")
                    ok=st.checkbox("確認只消耗一次模擬配額",key=k+"quota_ok")
                    if st.button("執行配額與模型路由試跑",disabled=not ok or not accepted,key=k+"quota_btn"):
                        change(lambda:g.quota_trial(s,actor,target,task,today,True)[0],"已完成本地配額試跑（未呼叫模型）")
            st.subheader("本戶虛構稽核")
            table([v for v in show()["logs"] if r and v["tenant"]==target and v["actor"] in g.USERS and (r=="戶長" or v["actor"]==actor)])
    else:
        st.session_state.pop("gov_pdf",None)
        tabs=st.tabs(["訂閱定價與單位經濟","四階段演進與轉化","品牌、合規與營運設定"])
        with tabs[0]:
            st.subheader("Free / Pro / Family")
            cols=st.columns(3)
            for p,col in zip(g.PLANS,cols):
                with col:
                    with st.container(border=True):
                        st.markdown("### "+p);st.write(f"NT$ {g.PRICES[p][0]:,}／月")
                        st.caption(f"年費 NT$ {g.PRICES[p][1]:,}｜每月模擬 AI {s['quota'][p]} 次")
                        st.write("、".join(s["flags"][p]) or "未啟用功能")
            st.caption("顯示建議定價，不收款。下方 MRR 只以月繳牌價計算，不包含年繳優惠、稅、退款或一次性收入。")
            st.subheader("付費家庭月度 cohort 與成本試算")
            with st.expander("調整虛構續訂／升降級／流失與成本"):
                vals=dict(x)
                labels={"pro_stay":"Pro → Pro","pro_upgrade":"Pro → Family","pro_churn":"Pro 流失","family_stay":"Family → Family","family_down":"Family → Pro","family_churn":"Family 流失","new_pro":"新 Pro","new_family":"新 Family","free":"免費家庭","cloud":"雲端成本（月）","llm":"AI API 成本（月）","payment":"金流成本（月）","acquisition":"獲客成本（月）","consult":"已完成顧問案件","leads":"內容觸及（本期）","trials":"免費試用（本期）","appointments":"深度預約（本期）","consult_value":"顧問平均單價"}
                cols=st.columns(3)
                for j,(field,label) in enumerate(labels.items()):
                    with cols[j%3]:
                        vals[field]=amount(label,x[field],k+"e_"+field,1000000000 if field in ("cloud","llm","payment","acquisition","consult_value") else 1000000)
                vals["isolation_incident"]=st.checkbox("假設發現資料隔離異常",value=x["isolation_incident"],key=k+"isolation")
                vals["compliance_incident"]=st.checkbox("假設發現合規事件",value=x["compliance_incident"],key=k+"compliance")
                if st.button("更新 SaaS 虛構試算",key=k+"e_btn"):
                    try:g.economics(vals);st.session_state["gov_economics"]=vals;st.rerun()
                    except ValueError as err:st.error(str(err))
            st.info(e["health"])
            metrics([("模擬毛利率",pct(e["gm"])),("單戶月收入 ARPU",cash(e["arpu"])),("月流失率",pct(e["churn"])),("LTV / CAC",mult(e["ltv_cac"]))])
            table([{"項目":"LTV（簡化模型）","數值":cash(e["ltv"])},{"項目":"新付費獲客成本 CAC","數值":cash(e["cac"])},{"項目":"每月每付費戶 AI 成本","數值":cash(e["llm_per_paid"])},{"項目":"AI 成本 / MRR（目標≤15%）","數值":pct(e["llm_share"])},{"項目":"NRR（排除新戶）","數值":pct(e["nrr"])},{"項目":"當月顧問情境收入（非 MRR）","數值":cash(e["consult_revenue"])}])
            st.caption("零分母、零流失或未投入獲客成本時，相關指標顯示待核對；不把 LTV/CAC 推為無限。綠燈必須同時通過所有門檻。")
        with tabs[1]:
            st.subheader("納瓦爾軟體槓桿｜四階段閘門")
            st.caption("實際專案階段仍需人工核對；下方是假設門檻演練，勾選不代表已完成 RLS 或法遵。")
            a,b=st.columns(2)
            with a:
                weeks=amount("連續家庭使用週數",0,k+"weeks",104);spouse=st.checkbox("配偶每週閱讀週報（情境）",key=k+"spouse")
                seed=amount("種子家庭數",0,k+"seed",10000);ret=st.slider("30 天留存率（情境 %）",0,100,0,key=k+"ret")
                feedback=amount("真實回饋數（情境）",0,k+"feedback",10000)
            with b:
                incident=st.checkbox("有跨戶事故（情境）",key=k+"incident",value=False)
                rls=st.checkbox("假設正式 RLS 已完成獨立驗證",key=k+"rls")
                review=st.checkbox("假設產品公開前安全及合規審查已完成",key=k+"review")
                paid=st.checkbox("假設已取得付費需求證據",key=k+"paid")
                stage,gates=g.stage_gate(weeks,spouse,seed,ret,feedback,incident,rls,review,paid)
                st.write(f"目前情境 Stage {stage}；真實進度未判定。")
            table([{"階段":name,"過關條件":condition,"模擬檢查":("通過" if gates[j] else "待補") if j<3 else "持續監測"} for j,(name,condition) in enumerate([("0 家庭自用","連續 12 週、配偶每週閱讀"),("1 親友封測","10–30 戶、留存≥70%、5 份回饋、零事故、RLS"),("2 公開 Freemium","安全與法遵審查、付費需求證據（暫定）"),("3 訂閱飛輪","獨立專業資格及可持續營運")])])
            st.subheader("內容 → 試用 → 訂閱 → 顧問")
            for label,value in zip(("觸及","免費試用","新增付費","深度預約","完成顧問"),e["funnel"]):
                st.write(f"{label}：{value:,}");st.progress(value/e["funnel"][0] if e["funnel"][0] else 0.0)
            st.caption("本期同一假設漏斗；增長率不等於實際轉化，顧問須使用者主動選擇。")
            table([{"轉化階段":n,"比例":pct(v)} for n,v in zip(("觸及→試用","試用→付費","付費→預約","預約→完成"),e["conversion"])])
        with tabs[2]:
            st.subheader("方案功能與模型配額（虛構營運者）")
            st.caption("獨立營運模擬器不具家庭資料讀取權限；不會改變主站頁面、真實會員或扣款。")
            p=st.selectbox("設定方案",list(g.PLANS),key=k+"plan")
            flags=st.multiselect("可啟用功能（方案上限內）",sorted(g.FEATURES[p]),default=s["flags"][p],key=k+"flags_"+p)
            quota=amount("每月模擬 AI 配額",s["quota"][p],k+"plan_quota_"+p,5000)
            byok=st.checkbox("BYOK 功能旗標（尚未接金鑰）",value=s["byok"],key=k+"byok")
            ok=st.checkbox("確認僅修改虛構方案旗標",key=k+"flag_ok")
            if st.button("套用虛構功能與配額",disabled=not ok,key=k+"flags_btn"):
                change(lambda:g.configure_flags(s,p,flags,quota,byok,today,True),"已更新虛構方案旗標")
            t=st.selectbox("模擬訂閱家庭",list(g.TENANTS),key=k+"tenant")
            targetplan=st.selectbox("切換虛構方案",list(g.PLANS),index=g.PLANS.index(s["tenants"][t]["plan"]),key=k+"tenant_plan_"+t)
            ok=st.checkbox("確認變更示範會員方案；非實際付款",key=k+"plan_ok")
            if st.button("套用虛構訂閱方案",disabled=not ok,key=k+"plan_btn"):
                change(lambda:g.configure_plan(s,t,targetplan,today,True),"已更新虛構方案")
            st.subheader("合規輸出守門員｜預設案例")
            st.caption("規則示範不等於法規審查，不處理自由文字、不聲稱偵測全部違規；對外開放前須專業審查。")
            case=st.selectbox("輸出風險案例",list(g.COMPLIANCE_CASES),key=k+"guard")
            verdict,copy=g.COMPLIANCE_CASES[case];st.info(verdict);st.write(copy)
            st.subheader("品牌內容與留存提醒")
            st.write("示範品牌：Family Wealth OS｜家庭財務紀律與人生目標。")
            st.write("內容草稿主題：如何在動用資產前核對生活水庫、支出和長期目標。只使用虛構範例。")
            st.caption("21 天未互動可產生溫和提醒情境；尚無真實 LINE OA、電子報、公開自動發文、支付或訂閱 Webhook。")
            table([{"任務":task,"模型路由":v[1],"配額單位":v[2]} for task,v in g.TASKS.items()])
            st.subheader("營運者稽核")
            table([v for v in s["logs"] if v["actor"]=="SIM-OPERATOR"])
    st.caption("本頁所有變更只存在獨立工作階段沙盒（跨日會重置），不寫入家庭財務帳本或雲端。")
    if st.button("重置治理與營運虛構情境",key="gov_reset"):
        st.session_state["gov_state"]=g.default_state(today);st.session_state["gov_rev"]=rev+1
        st.session_state.pop("gov_economics",None);st.session_state.pop("gov_pdf",None);st.rerun()
