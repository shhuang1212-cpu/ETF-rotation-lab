"""Phase 5: private, offline LINE savings review. No account, archive or network writes.

All statuses describe fictional review activities, never advice, executed trades or LINE delivery.
"""
from copy import deepcopy
from datetime import date, timedelta, timezone, datetime
import json
import math
import re
from . import committee as c, family_advisor as a, line_hub as l
from .etf_v43 import smart_rotation as s, smart_rotation_explain as x
from .etf_v43 import bridge as b, joint_vintage as j

VERSION = "line-savings-v1"
LATEST = "最新聯合週封存（前瞻檢核）"
HISTORY = "歷史行情封存（獨立練習）"
DEMO = "獨立虛構示範家庭"
LINKED = "目前試用帳本（唯讀）"
LABELS = {"sent":"待閱讀", "read":"已閱讀", "defer":"待複核", "reviewed":"已完成複核", "skip":"本次略過"}
COMMANDS = {"/已閱讀":"read", "/待複核":"defer", "/完成複核":"reviewed", "/本次略過":"skip"}
TRANSITIONS = {"sent":{"read","defer","skip"}, "read":{"defer","reviewed","skip"}, "defer":{"read","reviewed","skip"}, "reviewed":set(), "skip":set()}
SAFETY = {"review","runway","pledge","insurance","allocation","cashflow","annual","tax","debt"}
MAX_NOTICES, MAX_EVENTS = 160, 640
_DEMO_SECRET = b"fictional-test-key-not-a-real-line-secret"

def empty():
    return dict(version=VERSION, notices=[], events=[], practice={})

def _week(d):
    d=date.fromisoformat(d)
    return (d-timedelta(days=d.weekday())).isoformat()

def _amount(v):
    if isinstance(v,bool):raise ValueError("金額無效")
    try:f=float(v)
    except (TypeError,ValueError,OverflowError):raise ValueError("金額無效") from None
    if not math.isfinite(f) or not 0<=f<=1e9 or f!=int(f):
        raise ValueError("請輸入 0 至 10 億的整數虛構金額")
    return int(f)

def historical_dates(now):
    data,_,fp,_=b.load()
    return [str(d.date()) for d in data[2].index[::-1] if str(d.date())<=c.local_day(now)]

def market(mode,now,chosen=None):
    """Explicit source selection; never substitute old archive for missing frontward packet."""
    if mode not in (LATEST,HISTORY):raise ValueError("未知行情來源")
    try:
        if mode==LATEST:
            if chosen is not None:raise ValueError("前瞻模式不可選歷史決策日")
            rec,_,fp=j.load()
            e=s.sealed(rec,fp,now)
        else:
            if not chosen:raise ValueError("請選歷史決策日")
            data,_,fp,_=b.load()
            e=s.historical(data,fp,chosen,now)
        if e.blocks or e.formal:
            return dict(decision=e.decision, fingerprint=e.fingerprint, rows=[],
                        blocks=list(e.blocks) or ["未核對的正式狀態"])
        raw,gate,states=s.target(e)
        rows=x.market_view(e,raw,gate,states)
        return dict(decision=e.decision,fingerprint=e.fingerprint,
                    rows=[dict(market=r["market"],state=r["state"],why=r["why"]) for r in rows],blocks=[])
    except Exception:
        return dict(decision=chosen if mode==HISTORY else None,fingerprint="",rows=[],
                    blocks=["行情證據未能完整核對；不替代、不補值"])

def review(model,now,mode=LATEST,chosen=None,source=DEMO,epoch="",budget=60000,confirmed=False):
    if mode not in (LATEST,HISTORY) or source not in (DEMO,LINKED):raise ValueError("未知資料來源")
    if mode==HISTORY and (source!=DEMO or not chosen):raise ValueError("歷史練習須獨立虛構家庭及決策日")
    if source==LINKED and confirmed is not True:raise ValueError("先確認目前試用帳本僅含虛構資料")
    budget=_amount(budget)
    today=c.local_day(now)
    mk=market(mode,now,chosen)
    # History never joins today's account; the demo is recreated for the selected historical day.
    day=chosen if mode==HISTORY else today
    if mode==HISTORY:
        if date.fromisoformat(day).isoformat()!=day or day>today:raise ValueError("歷史決策日無效")
    scope=c.digest([VERSION,mode,source,str(epoch) if source==LINKED else "isolated"])
    try:
        demo=model if source==LINKED else c.demo(day,day+"T04:00:00+00:00")
        r,f=a.build(demo,day)
        checks=[dict(label=t["label"],level=t["level"],page=t["page"]) for t in r["checks"] if t["code"] in SAFETY and t["level"]!="ready"]
        remain=f["monthly_remaining"]
        # A planned figure is never a budget authorization.
        if remain is None or not f["verified"]:
            checks.append(dict(label="新增預算與餘裕需核對",level="unknown",page=a.CASH))
        elif remain<budget:
            checks.append(dict(label="虛構存股目標超過已登記月餘裕",level="danger",page=a.CASH))
        fs=c.digest([r["source_hash"],r["ips_version"],f["policy"],f["effective"],
                     [t["evidence"] for t in r["checks"] if t["code"] in SAFETY]])
    except Exception:
        checks=[dict(label="家庭快照未能核對",level="unknown",page=a.HOME)]
        fs=""
    checks.sort(key=lambda t:a.ORDER[t["level"]])
    level="優先處理" if any(t["level"]=="danger" for t in checks) else "待核對" if any(t["level"]=="unknown" for t in checks) else "有待檢視" if checks else "已登記條件符合"
    stopped=bool(mk["blocks"] or checks)
    status="暫停／先複核" if stopped else "可閱讀研究摘要"
    period=_week(day)
    snapshot=dict(mode=mode,source=source,scope=scope,week=period,month=day[:7],
                  market=mk,risk=level,checks=checks,budget=budget,status=status,blocked=stopped)
    # Date of the underlying facts may legitimately change; never silently reuse a stale card.
    snapshot["fingerprint"]=c.digest([VERSION,scope,period,day[:7],fs,mk,checks,budget])
    return snapshot

def card(r):
    topics=[r["status"],"行情："+("待封存／校驗" if r["market"]["blocks"] else "、".join(t["market"]+" "+t["state"] for t in r["market"]["rows"])),
            "家庭檢核："+r["risk"]]
    topics+=["待辦："+t["label"] for t in r["checks"][:2]]
    if r["market"]["blocks"]:topics.append(r["market"]["blocks"][0])
    source="歷史練習，非今日訊號" if r["mode"]==HISTORY else "前瞻資料檢核，非實盤訊號"
    return dict(title="LINE 智慧存股管家",subtitle="虛構預覽｜"+source,topics=topics,
        rows=[["研究決策日",r["market"]["decision"] or "待封存"],["紀律檢核週",r["week"]],["NRS","僅觀察"]],
        action="回覆閱讀／待複核；到原功能核對。無交易、無正式放行。")

def current(state,r):
    return next((n for n in reversed(state["notices"]) if n["scope"]==r["scope"] and n["week"]==r["week"]),None)

def active(state,r):
    n=current(state,r)
    return n if n and n["fingerprint"]==r["fingerprint"] else None

def _check_clock(state,now):
    t=c.utc(now)
    if state["events"] and t<c.utc(state["events"][-1]["at"]):raise ValueError("模擬時間不可倒退")
    if len(state["events"])>=MAX_EVENTS:raise ValueError("本工作階段紀錄已滿")
    return t

def _check_period(r,now):
    if r["mode"]==LATEST and (r["week"]!=_week(c.local_day(now)) or r["month"]!=c.local_day(now)[:7]):
        raise ValueError("本期已變更；請重新讀取快照")

def send_preview(state,r,now,confirmed=False):
    """One logical weekly card per scope, idempotent for its current revision.
    Explicit refresh only after source changes. Old revision is never actionable.
    """
    if confirmed is not True:raise ValueError("請確認只做本機模擬")
    t=_check_clock(state,now)
    _check_period(r,t)
    prev=current(state,r)
    if prev and prev["fingerprint"]==r["fingerprint"]:return deepcopy(state),False
    if len(state["notices"])>=MAX_NOTICES:raise ValueError("本工作階段提醒已滿")
    revision=prev["revision"]+1 if prev else 1
    nid=c.digest([VERSION,r["scope"],r["week"],revision,r["fingerprint"]])[:24]
    n=dict(id=nid,scope=r["scope"],week=r["week"],month=r["month"],revision=revision,
           fingerprint=r["fingerprint"],decision=r["market"]["decision"],blocked=r["blocked"],
           status="sent",at=c.stamp(t),card=card(r))
    out=deepcopy(state);out["notices"].append(n)
    out["events"].append(dict(notice=nid,scope=r["scope"],at=c.stamp(t),kind="本機模擬送達",event=None))
    return out,True

def reply_preview(notice,command,now,event_id,identity="owner"):
    if command not in COMMANDS:raise ValueError("未知回覆")
    if identity not in ("owner","partner","group"):raise ValueError("未知模擬身分")
    return l.signed_preview(command+" "+notice["id"],l.PARTNER if identity=="partner" else l.OWNER,
                            l.GROUP if identity=="group" else l.OWNER,now,event_id)

def receive(state,r,raw,signature,now,confirmed=False):
    """Verify signed local raw body, private owner only, fresh precise card and valid transition."""
    if confirmed is not True:raise ValueError("請確認只做本機模擬")
    if not l.verify_signature(raw,signature,_DEMO_SECRET):raise ValueError("簽章不符，未處理")
    t=_check_clock(state,now)
    _check_period(r,t)
    try:
        q=json.loads(raw.decode("utf-8"))
        if set(q)!={"destination","events"} or q["destination"]!=l.BOT or len(q["events"])!=1:raise ValueError()
        event=q["events"][0]
        if set(event)!={"type","timestamp","webhookEventId","source","message"} or event["type"]!="message":raise ValueError()
        source=event["source"]
        if source!={"type":"user","userId":l.OWNER}:raise PermissionError()
        msg=event["message"]
        if set(msg)!={"type","text"} or msg["type"]!="text":raise ValueError()
        match=re.fullmatch(r"(/已閱讀|/待複核|/完成複核|/本次略過) ([0-9a-f]{24})",msg["text"])
        if not match or not isinstance(event["webhookEventId"],str) or not re.fullmatch(r"SIM-[a-f0-9]{32}",event["webhookEventId"]):raise ValueError()
        if type(event["timestamp"]) is not int:raise ValueError()
        et=datetime.fromtimestamp(event["timestamp"]/1000,timezone.utc)
        if et>t or t-et>timedelta(minutes=5):raise ValueError()
    except PermissionError:raise ValueError("僅限虛構本人私聊；家庭群組及其他身分拒絕") from None
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,OSError,IndexError):raise ValueError("回覆格式或時間無效") from None
    key=c.digest(event["webhookEventId"])
    if any(e["event"]==key for e in state["events"]):return deepcopy(state),False
    n=active(state,r)
    if not n or match[2]!=n["id"]:raise ValueError("提醒已失效或不是本次快照；重新產生預覽")
    if et<c.utc(n["at"]):raise ValueError("回覆早於提醒")
    last=next(e for e in reversed(state["events"]) if e["notice"]==n["id"])
    if et<c.utc(last["at"]):raise ValueError("回覆早於上一筆回覆")
    nxt=COMMANDS[match[1]]
    if nxt not in TRANSITIONS[n["status"]]:raise ValueError("請依目前進度回覆；已完成或略過不可重複")
    out=deepcopy(state)
    target=next(z for z in out["notices"] if z["id"]==n["id"])
    target["status"]=nxt
    out["events"].append(dict(notice=n["id"],scope=r["scope"],at=c.stamp(t),kind=LABELS[nxt],event=key))
    return out,True

def monthly(state,r):
    # Latest revision of each week wins; stale revisions aren't counted twice.
    by_week={n["week"]:n for n in state["notices"] if n["scope"]==r["scope"]}
    weeks=[n for n in by_week.values() if n["month"]==r["month"]]
    # The selected week's stale snapshot is not counted as completed.
    weeks=[n for n in weeks if n["week"]!=r["week"] or n["fingerprint"]==r["fingerprint"]]
    pk=r["scope"]+":"+r["month"]
    trial=state["practice"].get(pk)
    return dict(month=r["month"],weeks=len(weeks),reviewed=sum(n["status"]=="reviewed" for n in weeks),
                planned=r["budget"],practice=deepcopy(trial))

def record_practice(state,r,amount,confirmed=False):
    """Manual fictional historical diary figure, never current real investment or a trade."""
    if confirmed is not True or r["mode"]!=HISTORY or r["source"]!=DEMO:
        raise ValueError("僅獨立歷史練習可確認紀錄虛構投入")
    n=active(state,r)
    if not n or n["status"]!="reviewed" or r["market"]["blocks"]:raise ValueError("先核對有效歷史行情並完成複核")
    amount=_amount(amount)
    if amount>r["budget"]:raise ValueError("練習金額不可超出虛構月目標")
    key=r["scope"]+":"+r["month"]
    out=deepcopy(state)
    prior=out["practice"].get(key)
    if prior:
        if prior["amount"]==amount and prior["budget"]==r["budget"]:return out,False
        raise ValueError("同一練習月已有紀錄；不重複、不覆寫")
    out["practice"][key]=dict(amount=amount,budget=r["budget"],notice=n["id"])
    return out,True
