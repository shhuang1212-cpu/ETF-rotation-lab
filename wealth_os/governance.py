"""Phase 2.11. Deterministic, local, fictitious household and SaaS policy simulator.
Not an authentication boundary, RLS implementation, payment integration or legal review.
No customer identifiers, network calls, or changes to the financial ledger.
"""
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D
from .ledger import day,num
from .household import household_summary
from .insurance import snapshot as insurance_snapshot
from .risk import snapshot as risk_snapshot
from .decision import decision_snapshot

TENANTS=("SIM-A","SIM-B")
ROLES=("戶長","配偶","子女")
PLANS=("Free","Pro","Family")
PRICES={"Free":(0,0),"Pro":(390,3900),"Family":(690,6900)}
QUOTAS={"Free":3,"Pro":50,"Family":200}
MODULES=("總覽","消費試算","基礎退休","ETF 輪動","槓桿雷達","策略回測","現金流","保險","退休規劃","DWZ","不動產","稅務","投資委員會","LINE 個人","LINE 家庭","OCR 草稿","家庭健檢","緊急交接","家庭權限")
BASE=("總覽","消費試算","基礎退休")
FEATURES={"Free":set(BASE),"Pro":set(BASE+("ETF 輪動","槓桿雷達","策略回測","現金流","LINE 個人")),"Family":set(MODULES)}
# Platform operator is deliberately NOT a member of any household.
USERS={f"{t}-{r}":(t,r) for t in TENANTS for r in ROLES}
TASKS={"快查與白話摘要":("總覽","輕量（模擬）",1),"量化診斷":("ETF 輪動","標準（模擬）",1),"影像辨識草稿":("OCR 草稿","視覺（模擬）",1),"投資委員會":("投資委員會","推理（模擬）",1),"保單文件分析":("保險","長文（模擬）",1)}
ACTIONS=("教育唯讀","白話總覽","財務明細","消費試算","決策草稿","設定成員","交接申請","加密交接匯出")
ROLE_ACTION={"戶長":set(ACTIONS),"配偶":{"教育唯讀","白話總覽","消費試算","交接申請"},"子女":{"教育唯讀"}}
ACTION_FEATURE={"教育唯讀":None,"白話總覽":"總覽","財務明細":"總覽","消費試算":"消費試算","決策草稿":"ETF 輪動","設定成員":"家庭權限","交接申請":"緊急交接","加密交接匯出":"緊急交接"}
PERMITTED_TASKS={"戶長":set(TASKS),"配偶":{"快查與白話摘要"},"子女":set()}
def integer(v,lo=0,hi=1000000):
    if type(v) is not int or not lo<=v<=hi:raise ValueError("整數超出範圍")
    return v
def boolean(v):
    if type(v) is not bool:raise ValueError("布林值格式錯誤")
    return v
def exact(obj,keys):
    if type(obj) is not dict or set(obj)!=set(keys):raise ValueError("欄位不符")
def dd(v):return date.fromisoformat(day(v))
def default_flags():return {p:sorted(FEATURES[p]) for p in PLANS}
def default_state(today):
    day(today)
    def member(t,p):
        return dict(plan=p,active=["戶長","配偶","子女"] if p=="Family" else ["戶長"],last_seen=(dd(today)-timedelta(days=21)).isoformat(),handover_days=60,requested=False,accepted=[],usage={})
    return dict(tenants={t:member(t,p) for t,p in zip(TENANTS,("Family","Pro"))},flags=default_flags(),quota=dict(QUOTAS),byok=False,logs=[])
def validate(s):
    exact(s,("tenants","flags","quota","byok","logs"))
    exact(s["tenants"],TENANTS);exact(s["flags"],PLANS);exact(s["quota"],PLANS);boolean(s["byok"])
    for p in PLANS:
        flags=s["flags"][p]
        if type(flags) is not list or any(type(x) is not str for x in flags) or len(set(flags))!=len(flags) or not set(flags)<=FEATURES[p]:raise ValueError("功能不可超出方案上限")
        integer(s["quota"][p],0,5000)
    for t,row in s["tenants"].items():
        exact(row,("plan","active","last_seen","handover_days","requested","accepted","usage"))
        if row["plan"] not in PLANS:raise ValueError("方案未知")
        if type(row["active"]) is not list or "戶長" not in row["active"] or len(set(row["active"]))!=len(row["active"]) or not set(row["active"])<=set(ROLES):raise ValueError("成員格式錯誤")
        if row["plan"]!="Family" and row["active"]!=["戶長"]:raise ValueError("個人方案不能開通家人成員")
        day(row["last_seen"]);integer(row["handover_days"],30,180);boolean(row["requested"])
        if type(row["accepted"]) is not list or len(set(row["accepted"]))!=len(row["accepted"]) or not set(row["accepted"])<=set(row["active"]):raise ValueError("確認紀錄有誤")
        if type(row["usage"]) is not dict or len(row["usage"])>120:raise ValueError("配額紀錄有誤")
        for month,n in row["usage"].items():day(month+"-01");integer(n,0,1000000)
    if type(s["logs"]) is not list or len(s["logs"])>500:raise ValueError("模擬日誌已達上限")
    for log in s["logs"]:
        exact(log,("tenant","actor","action","date"))
        if log["tenant"] not in TENANTS or log["actor"] not in {*USERS,"SIM-OPERATOR"} or log["action"] not in {"成員調整","方案設定","提醒設定","交接申請","聲明確認","配額試跑","方案功能設定","交接匯出"}:raise ValueError("未知稽核事件")
        if log["actor"]!="SIM-OPERATOR" and USERS[log["actor"]][0]!=log["tenant"]:raise ValueError("稽核租戶不符")
        day(log["date"])
def role(s,actor,target):
    validate(s)
    if type(actor) is not str or type(target) is not str or target not in TENANTS or actor not in USERS: return None
    tenant,r=USERS[actor]
    if target!=tenant or r not in s["tenants"][target]["active"]:return None
    return r
def allows(s,actor,target,action):
    r=role(s,actor,target)
    if r is None or action not in ROLE_ACTION[r]:return False
    plan=s["tenants"][target]["plan"]
    f=ACTION_FEATURE[action]
    if r!="戶長" and plan!="Family":return False
    return f is None or f in s["flags"][plan]
def _audit(n,t,actor,action,today):
    day(today);n["logs"].append(dict(tenant=t,actor=actor,action=action,date=today));validate(n);return n
def _require(s,actor,t,action,confirmed):
    if confirmed is not True or not allows(s,actor,t,action):raise ValueError("封測權限不足或尚未人工確認")
def change_member(s,actor,t,r,enabled,today,confirmed=False):
    _require(s,actor,t,"設定成員",confirmed);boolean(enabled)
    if r not in ROLES[1:]:raise ValueError("不能變更戶長")
    n=deepcopy(s);row=n["tenants"][t]
    row["active"]=[x for x in ROLES if (x in row["active"] and x!=r) or (x==r and enabled)]
    if not enabled:
        row["accepted"]=[x for x in row["accepted"] if x!=r]
        if r=="配偶":row["requested"]=False
    return _audit(n,t,actor,"成員調整",today)
def configure_plan(s,t,p,today,confirmed=False):
    validate(s)
    if confirmed is not True or t not in TENANTS or p not in PLANS:raise ValueError("需確認虛構營運情境")
    n=deepcopy(s);row=n["tenants"][t];row["plan"]=p
    if p!="Family":row["active"]=["戶長"];row["accepted"]=[r for r in row["accepted"] if r=="戶長"];row["requested"]=False
    return _audit(n,t,"SIM-OPERATOR","方案設定",today)
def configure_flags(s,p,flags,quota,byok,today,confirmed=False):
    validate(s)
    if confirmed is not True or p not in PLANS:raise ValueError("需確認虛構方案設定")
    n=deepcopy(s);n["flags"][p]=list(flags);n["quota"][p]=integer(quota,0,5000);n["byok"]=boolean(byok)
    return _audit(n,TENANTS[0],"SIM-OPERATOR","方案功能設定",today)
def set_handover(s,actor,t,last_seen,days,today,confirmed=False):
    _require(s,actor,t,"設定成員",confirmed)
    if dd(last_seen)>dd(today):raise ValueError("最後登入不可在未來")
    n=deepcopy(s);n["tenants"][t].update(last_seen=last_seen,handover_days=integer(days,30,180))
    return _audit(n,t,actor,"提醒設定",today)
def reminder(s,actor,t,today):
    if not allows(s,actor,t,"白話總覽"):raise ValueError("封測權限不足")
    row=s["tenants"][t];elapsed=(dd(today)-dd(row["last_seen"])).days
    if elapsed<0:raise ValueError("最後登入不可在未來")
    return dict(elapsed=elapsed,due=elapsed>=row["handover_days"],spouse="配偶" in row["active"],request=row["requested"])
def request(s,actor,t,today,confirmed=False):
    _require(s,actor,t,"交接申請",confirmed)
    if role(s,actor,t)!="配偶":raise ValueError("申請限定配偶；戶長可另行匯出")
    n=deepcopy(s)
    if n["tenants"][t]["requested"]:raise ValueError("已有待處理申請")
    n["tenants"][t]["requested"]=True
    return _audit(n,t,actor,"交接申請",today)
def accept_notice(s,actor,t,today,confirmed=False):
    r=role(s,actor,t)
    if r is None or confirmed is not True:raise ValueError("有效成員須人工確認")
    n=deepcopy(s)
    if r in n["tenants"][t]["accepted"]:raise ValueError("已確認本示範版本")
    n["tenants"][t]["accepted"].append(r)
    return _audit(n,t,actor,"聲明確認",today)
def quota_trial(s,actor,t,task,today,confirmed=False):
    r=role(s,actor,t)
    if r is None or confirmed is not True or task not in PERMITTED_TASKS[r]:raise ValueError("此角色不能使用該模型任務")
    row=s["tenants"][t];p=row["plan"];feature,route,cost=TASKS[task]
    if r not in row["accepted"]:raise ValueError("須先確認封測聲明")
    if feature not in s["flags"][p]:raise ValueError("方案功能未解鎖")
    month=day(today)[:7];used=row["usage"].get(month,0)
    if used+cost>s["quota"][p]:raise ValueError("月度模擬配額用罄")
    n=deepcopy(s);n["tenants"][t]["usage"][month]=used+cost
    return _audit(n,t,actor,"配額試跑",today),route
def log_export(s,actor,t,today,confirmed=False):
    _require(s,actor,t,"加密交接匯出",confirmed)
    if "戶長" not in s["tenants"][t]["accepted"]:raise ValueError("須先確認封測聲明")
    return _audit(deepcopy(s),t,actor,"交接匯出",today)

def sample_economics():
    # Paid cohort uses monthly-equivalent list pricing, excludes annual discount.
    return dict(pro_stay=32,pro_upgrade=5,pro_churn=3,family_stay=55,family_down=4,family_churn=1,new_pro=8,new_family=10,free=90,cloud=3800,llm=5500,payment=1600,acquisition=4500,consult=3,leads=200,trials=40,appointments=5,consult_value=6000,isolation_incident=False,compliance_incident=False)
def economics(x):
    exact(x,sample_economics())
    for k in x:
        if k.endswith("_incident"):boolean(x[k])
        elif k in ("cloud","llm","payment","acquisition","consult_value"):integer(x[k],0,1000000000)
        else:integer(x[k])
    a=x;oldp=a["pro_stay"]+a["pro_upgrade"]+a["pro_churn"];oldf=a["family_stay"]+a["family_down"]+a["family_churn"]
    old=oldp+oldf;churned=a["pro_churn"]+a["family_churn"];new=a["new_pro"]+a["new_family"]
    retainedp=a["pro_stay"]+a["family_down"];retainedf=a["family_stay"]+a["pro_upgrade"];p=retainedp+a["new_pro"];f=retainedf+a["new_family"];paid=p+f
    old_mrr=D(oldp*390+oldf*690);existing_mrr=D(retainedp*390+retainedf*690);mrr=D(p*390+f*690)
    def ratio(n,d):return D(n)/D(d) if d else None
    cost=D(a["cloud"]+a["llm"]+a["payment"]);gm=ratio(mrr-cost,mrr);churn=ratio(churned,old);nrr=ratio(existing_mrr,old_mrr)
    arpu=ratio(mrr,paid);cac=ratio(a["acquisition"],new);llm_share=ratio(a["llm"],mrr)
    ltv=(arpu*gm/churn) if arpu is not None and gm is not None and gm>0 and churn is not None and churn>0 else None
    ltv_cac=ratio(ltv,cac) if ltv is not None and cac is not None and cac>0 else None
    if a["isolation_incident"] or a["compliance_incident"] or gm is not None and gm<D(".65"):health="🔴 停止擴張／人工排查"
    elif all(z is not None for z in (gm,churn,nrr,ltv_cac,llm_share)) and gm>=D(".80") and churn<=D(".03") and nrr>=1 and ltv_cac>=3 and llm_share<=D(".15"):health="🟢 符合示範擴張條件"
    elif mrr==0 or old==0:health="⚪ 資料不足／尚無付費基礎"
    else:health="🟡 優先檢視成本與留存"
    if a["consult"]>a["appointments"] or a["appointments"]>new or new>a["trials"] or a["trials"]>a["leads"]:raise ValueError("同一示範漏斗應符合：觸及 ≥ 試用 ≥ 新付費 ≥ 預約 ≥ 完成")
    return dict(old=old,new=new,paid=paid,free=a["free"],pro=p,family=f,net_add=paid-old,mrr=mrr,arr=mrr*12,nrr=nrr,churn=churn,renewal=None if churn is None else 1-churn,gm=gm,arpu=arpu,cac=cac,ltv=ltv,ltv_cac=ltv_cac,llm_share=llm_share,llm_per_paid=ratio(a["llm"],paid),health=health,consult=a["consult"],consult_revenue=D(a["consult"]*a["consult_value"]),funnel=[a["leads"],a["trials"],new,a["appointments"],a["consult"]],conversion=[ratio(a["trials"],a["leads"]),ratio(new,a["trials"]),ratio(a["appointments"],new),ratio(a["consult"],a["appointments"])])
def stage_gate(weeks,spouse,seed,retention,feedback,incident,rls,launch_review,paid_evidence):
    integer(weeks,0,104);boolean(spouse);integer(seed,0,10000);integer(feedback,0,10000)
    ret=num(retention); 
    if ret>100:raise ValueError("留存率超出範圍")
    for x in (incident,rls,launch_review,paid_evidence):boolean(x)
    gates=[weeks>=12 and spouse,10<=seed<=30 and ret>=70 and feedback>=5 and not incident and rls,launch_review and paid_evidence and not incident and rls]
    stage=0
    for passed in gates:
        if not passed:break
        stage+=1
    if incident:stage=min(stage,1)
    return stage,gates

NOTICE_VERSION="SIM-2026-01"
NOTICE="本系統封測僅提供虛構財務紀錄、參數試算與一般財務教育。不得將結果視為個人化投資建議、保證報酬、稅務申報或保險招攬。個人資料及金鑰不得輸入；正式對外服務須另行安全及專業審查。"
COMPLIANCE_CASES={"歷史統計描述":("可供人工審閱","以使用者自訂參數與歷史資料估算；結果會受到假設、費用與市場波動影響。"),"指定標的買賣指令":("阻擋並轉人工審閱","僅呈現使用者自訂參數下的歷史試算結果，不提供個別標的交易指令。"),"保證報酬文案":("阻擋並轉人工審閱","試算為假設情境，不代表承諾報酬。"),"個人資料外洩":("阻擋，不生成原文","移除識別資料後再人工確認；不得自動發布。"),"個人化保單招攬":("阻擋並轉人工審閱","僅呈現保單保障類別與使用者輸入的情境，不推薦商品。")}

def handover_snapshot(m,today):
    """No real identities/institution names, account numbers, policy contents or free text."""
    day(today);h=household_summary(m);i=insurance_snapshot(m,today);r=risk_snapshot(m,today)
    return {"date":today,"net":None if h["registered_net"] is None else str(h["registered_net"]),
        "gross":None if h["registered_gross"] is None else str(h["registered_gross"]),"debt":str(h["registered_debt"]),
        "oldest":h["oldest"],"newest":h["newest"],"accounts":[f"券商登記帳戶 {k+1}" for k in range(min(len(m["accounts"]),25))],
        "account_count":len(m["accounts"]),"loans":[{"alias":f"負債 {k+1}","type":x["kind"],"balance":str(num(x["balance"])),"monthly":str(num(x["monthly"])),"date":x["date"]} for k,x in enumerate(m["loans"][:25])],
        "loan_count":len(m["loans"]),"policy_count":len(m.get("insurance_plan",{}).get("policies",[])),
        "policy_aliases":[f"保單登記 {k+1}" for k in range(min(len(m.get("insurance_plan",{}).get("policies",[])),25))],
        "pledge_count":sum(x["kind"]=="股票質押" for x in m["loans"]),
        "weakest":None if r["weakest"] is None else str(r["weakest"]),
        "pending_insurance":i["pending_policies"]}
