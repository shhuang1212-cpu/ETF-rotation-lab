"""Phase 6: coherent fictional household review + allowlisted future LINE tool boundary.

Read existing engines only. The local agenda is never an account mutation, consent,
policy activation, real identity check, investment authorization or network service.
"""
from copy import deepcopy
from datetime import date, timedelta
import json
from . import committee as c, decision as d, family_advisor as a, line_investment as li, line_hub as l
from .ledger import num, ZERO

VERSION="family-governance-v1"
DEMO=li.DEMO
LINKED=li.LINKED
ROLES=("本人","家庭共同複核","待專業人士複核")
STATES=("已安排複核","已討論／完成本次複核","本次暫緩")
MAX_EVENTS=360
RISK_CODES={"review","runway","pledge","insurance","allocation","cashflow","annual","tax","debt","property","goals"}
QUESTIONS={
    "本月家庭財務有什麼重點？":"summary",
    "哪些家庭財務風險還要核對？":"risk",
    "家庭目標的資金準備進度如何？":"goals",
    "ETF 策略目前有哪些研究依據？":"strategy",
    "同一筆資金有哪幾種使用方式？":"compare",
}
TOOLS={
    "summary":dict(label="家庭摘要",args=[]),
    "risk":dict(label="風險待辦",args=[]),
    "goals":dict(label="家庭目標",args=[]),
    "strategy":dict(label="ETF 研究進度",args=[]),
    "compare":dict(label="同額用途情境",args=["amount","unassigned"]),
}

def demo(today):
    """Same Phase 4 family and two explicit, fixed-id fictional milestones.
    Add only to a freshly-created independent example; never modify supplied model.
    """
    t=date.fromisoformat(today)
    m=c.demo(today,today+"T04:00:00+00:00")
    if not d.planner(m)["goals"]:
        for gid,name,kind,days,target,cash in (
            ("SIM-GOV-TRAVEL","家庭旅行（虛構）","家庭體驗",270,"80000","50000"),
            ("SIM-GOV-EDU","子女教育（虛構）","子女教育",1460,"300000","30000"),
        ):
            m=d.save_goal(m,dict(id=gid,name=name,kind=kind,date=(t+timedelta(days=days)).isoformat(),
                    target=target,cash=cash,risk="0",status="計畫中",note="示範專款，非新增資產"))
        m=d.mark_review(m,today,True)
    return m

def _goals(s,verified):
    trusted=bool(verified and not s["goal_overallocated"] and not s["goal_unknown"])
    rows=[]
    for g in s["goal_rows"]:
        if g["status"]=="計畫中":
            if g["gap"]>ZERO and g["days_left"]<0:status="已逾期，尚有名目缺口"
            elif g["gap"]>ZERO and g["days_left"]==0:status="今天到期，尚有名目缺口"
            elif g["gap"]>ZERO:status="名目專款尚有缺口"
            else:status="名目專款足額，待確認完成"
        else:status=g["status"]+"（登記狀態）"
        rows.append(dict(name=g["name"],kind=g["kind"],date=g["date"],status=status,active=g["status"]=="計畫中",
                         target=c.plain(num(g["target"])),cash=c.plain(num(g["cash"])),risk=c.plain(num(g["risk"])),
                         gap=c.plain(g["gap"]) if g["status"]=="計畫中" else None,
                         progress=c.plain(g["progress"]),quality="已登記快照" if trusted else "專款／資料尚待核對",
                         deadline_risk=g["deadline_risk"]))
    return rows

def build(model,today,source=DEMO,epoch="",confirmed=False,evidence=None):
    """A single explicit household source, plus read-only agenda context.
    `model` and `facts` are internal only. Public tool responses never include them.
    """
    if source not in (DEMO,LINKED):raise ValueError("未知資料來源")
    if date.fromisoformat(today).isoformat()!=today:raise ValueError("日期無效")
    if source==LINKED and confirmed is not True:raise ValueError("請先確認試用帳本僅含虛構資料")
    m=demo(today) if source==DEMO else deepcopy(model)
    d.validate_plan(m)
    report,f=a.build(m,today,evidence if source==LINKED else None)
    s=d.decision_snapshot(m,today)
    goals=_goals(s,f["verified"])
    scope=c.digest([VERSION,source,str(epoch) if source==LINKED else "isolated"])
    snapshot=dict(version=VERSION,scope=scope,source=source,today=today,month=today[:7],
                  headline=report["headline"],counts=report["counts"],status=report["status"],
                  tasks=deepcopy(report["tasks"]),goals=goals,ips=report["ips_version"],
                  quality="已登記資料核對" if f["verified"] else "資料尚待核對",
                  goal_quality="待核對" if s["goal_overallocated"] or s["goal_unknown"] or not f["verified"] else "已登記快照",
                  near_gap=c.plain(s["near_gap"]) if f["verified"] and not s["goal_overallocated"] and not s["goal_unknown"] and any(g["active"] for g in goals) else None,
                  research=deepcopy(f["research"]),handover_age=s["handover_age"])
    snapshot["fingerprint"]=c.digest([snapshot,report["source_hash"],f["policy"],f["effective"]])
    return dict(snapshot=snapshot,model=m,facts=f)

def empty():return dict(version=VERSION,events=[])

def task(snapshot,code):
    return next((t for t in snapshot["tasks"] if t["code"]==code),None)

def current(state,snapshot,code):
    """Previous event can be stale; do not treat it as current completion."""
    event=next((e for e in reversed(state["events"]) if e["scope"]==snapshot["scope"] and e["month"]==snapshot["month"] and e["code"]==code),None)
    if event is None:return None
    return dict(deepcopy(event),stale=event["snapshot"]!=snapshot["fingerprint"])

def progress(state,snapshot):
    rows=[current(state,snapshot,t["code"]) for t in snapshot["tasks"]]
    return dict(total=len(rows),fresh=sum(v is not None and not v["stale"] for v in rows),
                reviewed=sum(v is not None and not v["stale"] and v["status"]==STATES[1] for v in rows),
                stale=sum(v is not None and v["stale"] for v in rows))

def record(state,snapshot,code,role,due,status,now,*,expected,confirmed=False):
    """Append a fictional manual review record. Safe to retry same latest decision.
    A review never modifies the source task severity or financial policy.
    """
    if confirmed is not True:raise ValueError("請確認只記錄虛構家庭複核")
    if expected!=snapshot["fingerprint"] or c.local_day(now)!=snapshot["today"]:raise ValueError("快照已變更，請重新讀取")
    item=task(snapshot,code)
    if not item:raise ValueError("非本次快照待辦")
    if role not in ROLES or status not in STATES:raise ValueError("未知複核角色或狀態")
    try:deadline=date.fromisoformat(due);today=date.fromisoformat(snapshot["today"])
    except (TypeError,ValueError):raise ValueError("日期格式錯誤") from None
    if deadline.isoformat()!=due or not today<=deadline<=today+timedelta(days=365):raise ValueError("複核日期須在本日至一年內")
    old=current(state,snapshot,code)
    if old and not old["stale"] and (old["role"],old["due"],old["status"])==(role,due,status):return deepcopy(state),False
    t=c.utc(now)
    if state["events"] and t<c.utc(state["events"][-1]["at"]):raise ValueError("時間不能倒退")
    if len(state["events"])>=MAX_EVENTS:raise ValueError("本工作階段紀錄已滿")
    event=dict(scope=snapshot["scope"],snapshot=snapshot["fingerprint"],month=snapshot["month"],code=code,
               label=item["label"],level=item["level"],role=role,due=due,status=status,at=c.stamp(t))
    event["id"]=c.digest([VERSION,event,len(state["events"])])
    out=deepcopy(state);out["events"].append(event)
    return out,True

def meeting_report(state,snapshot):
    """Sanitized agenda download: fixed task labels only; no names, amounts or IDs."""
    pr=progress(state,snapshot)
    agenda=[]
    for t in snapshot["tasks"]:
        r=current(state,snapshot,t["code"])
        agenda.append(dict(label=t["label"],level=a.LEVEL[t["level"]],page=t["page"],review="待安排" if not r else "舊快照，重新複核" if r["stale"] else r["status"],
                           role=None if not r or r["stale"] else r["role"],due=None if not r or r["stale"] else r["due"]))
    return json.dumps(dict(version=VERSION,month=snapshot["month"],date=snapshot["today"],
         source=snapshot["source"],agenda=agenda,progress=pr,note="僅虛構複核紀錄；不等於風險解除、家庭授權或交易核准。"),ensure_ascii=False,indent=2)

def route_question(question):
    """Fixed sample utterances; no LLM. Unknown prompts explicitly unsupported."""
    if not isinstance(question,str) or len(question)>200:raise ValueError("問題格式錯誤")
    return QUESTIONS.get(question.strip().replace("?", "？"))

def _request(req):
    if not isinstance(req,dict) or not isinstance(req.get("tool"),str) or req["tool"] not in TOOLS:raise ValueError("未知工具；請從支援問題中選擇")
    name=req["tool"]
    if set(req)!={"tool",*TOOLS[name]["args"]}:raise ValueError("工具參數不符")
    if name=="compare":
        if req["unassigned"] is not True:raise ValueError("需確認是未編列的既有虛構現金")
        value=req["amount"]
        if isinstance(value,bool) or not isinstance(value,(int,str,float)):raise ValueError("金額格式錯誤")
        amount=num(value,"虛構金額",positive=True)
        if amount>num("1e12"):raise ValueError("虛構金額不超過1兆")
        return name,amount
    return name,None

def scenario(ctx,amount,confirmed=False,*,expected):
    if expected!=ctx["snapshot"]["fingerprint"]:raise ValueError("快照已變更")
    return a.compare(ctx["model"],ctx["facts"],amount,confirmed)

def tool_preview(ctx,req,now,*,expected,actor,channel,confirmed=False):
    """Future adapter contract: fixed allowlist and typed args, demo private only.
    This mock actor gate is NOT authentication. The caller never receives raw facts.
    No arbitrary SQL, network, mutation, or execution permission.
    """
    if confirmed is not True or actor!=l.OWNER or channel!=l.OWNER:
        raise ValueError("僅限已確認的虛構本人私聊")
    sn=ctx["snapshot"]
    if sn["source"]!=DEMO:raise ValueError("LINE 對話原型僅限獨立示範家庭")
    if expected!=sn["fingerprint"] or c.local_day(now)!=sn["today"]:raise ValueError("快照已失效")
    name,amount=_request(req)
    topics=[];rows=[]
    if name=="summary":
        topics=["本次家庭檢核："+a.LEVEL[sn["status"]],"本次快照有 "+str(len(sn["tasks"]))+" 項待核對。"]
        rows=[list(v) for v in sn["headline"]]
    elif name=="risk":
        tasks=[t for t in sn["tasks"] if t["code"] in RISK_CODES]
        topics=[a.LEVEL[t["level"]]+"｜"+t["label"] for t in tasks[:4]]
        if not topics:topics=["列入之風險項目暫無待辦；不等於安全。"]
        elif len(tasks)>4:topics.append("其餘 "+str(len(tasks)-4)+" 項請回網站查閱。")
    elif name=="goals":
        active=[g for g in sn["goals"] if g["active"]]
        topics=["專款品質："+sn["goal_quality"],"計畫中目標 "+str(len(active))+" 項。"]
        if active:
            for g in active[:3]:rows.append([g["kind"]+"｜"+g["date"],g["status"]])
            if len(active)>3:topics.append("其餘目標請回網站核對。")
        else:topics.append("尚無計畫中目標，不表示已完成。")
        if sn["near_gap"] is not None:rows.append(["一年內登記名目缺口",a.money(sn["near_gap"])])
    elif name=="strategy":
        mk=li.market(li.LATEST,now)
        topics=["PVD 為研究規則；NRS 僅觀察。",str(sn["research"]["label"])]
        if mk["blocks"]:topics+=["前瞻行情暫停："+mk["blocks"][0]]
        else:
            rows=[["決策日",mk["decision"]]]+[[r["market"],r["state"]] for r in mk["rows"]]
        topics.append("尚無自然語言策略修改、回測或交易授權。")
    else:
        q=scenario(ctx,amount,True,expected=expected)
        topics=["同一筆已在第一層現金內、未編列的虛構金額："+a.money(amount),
                "各情境獨立，不加總；不選最佳用途。"]
        for z in q["scenarios"]:
            rows.append([z["label"],z["status"]+"｜護城河 "+a.fmt(z["impact"]["runway_after"]," 月")])
        topics.append("ETF 不推估報酬，回網站查看條件與完整比較。")
    return dict(version=VERSION,tool=name,as_of=sn["today"],snapshot=expected,release=False,
                card=dict(title=TOOLS[name]["label"],subtitle="虛構本人私聊｜規則示意｜"+sn["today"],topics=topics,
                          rows=rows,action="回網站核對，不執行交易、不變更帳本。"))
