"""Phase 1.5 fictional-data insurance needs engine; no policy sales, AI or network."""
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal as D
from .ledger import ZERO, num, day, clean_text, uid, commit, stringify

RISKS=("身故","重大傷病","醫療","失能","長照")
STATUSES=("有效（待情境核對）","待核對","已終止")
POLICY_FIELDS={"id","member","label","status","start","end","checked","annual_premium","benefits"}
SCENARIO_FIELDS={"id","member","risk","monthly_gap","months","oneoff","available","other","confirmed"}
MAX_ROWS=200

def plan(m):
    return deepcopy(m.get("insurance_plan",{"policies":[],"scenarios":[],"review_date":None}))

def _optional_amount(v,label):
    if v is not None:num(v,label)

def _alias(v,label):
    t=clean_text(v,label,limit=40)
    if t!=v:raise ValueError(label+" 不可有前後空白")
    return t

def validate_insurance(m):
    if "insurance_plan" not in m:return
    p=m["insurance_plan"]
    if not isinstance(p,dict) or set(p)!={"policies","scenarios","review_date"}:
        raise ValueError("保險規劃格式不符")
    if p["review_date"] is not None:day(p["review_date"])
    for k in ("policies","scenarios"):
        if not isinstance(p[k],list) or len(p[k])>MAX_ROWS:
            raise ValueError("保險規劃各清單最多 200 筆")
    ids=set();names=set()
    for row in p["policies"]:
        if not isinstance(row,dict) or set(row)!=POLICY_FIELDS:raise ValueError("保單欄位不符")
        key=_alias(row["id"],"保單紀錄 ID")
        if key in ids:raise ValueError("保單紀錄 ID 重複")
        ids.add(key)
        name=(_alias(row["member"],"成員代號").casefold(),_alias(row["label"],"保單代號").casefold())
        if name in names:raise ValueError("同一成員及保單代號已存在")
        names.add(name)
        if row["status"] not in STATUSES:raise ValueError("保單狀態錯誤")
        for k in ("start","end","checked"):
            if row[k] is not None:day(row[k])
        if row["start"] and row["end"] and row["start"]>row["end"]:raise ValueError("保障截止日不得早於起始日")
        if row["status"]==STATUSES[0] and (row["start"] is None or row["checked"] is None):
            raise ValueError("登記有效須確認起始日與人工檢核日")
        _optional_amount(row["annual_premium"],"年保費")
        b=row["benefits"]
        if not isinstance(b,dict) or set(b)!=set(RISKS):raise ValueError("保障類別不符")
        for risk,value in b.items():_optional_amount(value,risk+"定額給付")
    ids=set();pairs=set()
    for row in p["scenarios"]:
        if not isinstance(row,dict) or set(row)!=SCENARIO_FIELDS:raise ValueError("情境欄位不符")
        key=_alias(row["id"],"情境 ID")
        if key in ids:raise ValueError("情境 ID 重複")
        ids.add(key)
        member=_alias(row["member"],"成員代號")
        if row["risk"] not in RISKS:raise ValueError("風險種類無效")
        pair=(member.casefold(),row["risk"])
        if pair in pairs:raise ValueError("同一成員與風險已存在情境")
        pairs.add(pair)
        for k in ("monthly_gap","oneoff","available","other"):num(row[k],k)
        if type(row["months"]) is not int or not 0<=row["months"]<=600:
            raise ValueError("情境期間須為 0–600 月的整數")
        if type(row["confirmed"]) is not bool:raise ValueError("情境確認狀態無效")

def _save(m,kind,row,fields):
    p=plan(m);r=deepcopy(row);r.setdefault("id",uid())
    if set(r)!=fields:raise ValueError("欄位不完整或不允許")
    p[kind]=[x for x in p[kind] if x["id"]!=r["id"]]+[r]
    p["review_date"]=None
    return commit(m,"更新保險規劃 "+kind,lambda n:n.update(insurance_plan=p),r["id"])

def save_policy(m,row):return _save(m,"policies",row,POLICY_FIELDS)
def save_scenario(m,row):return _save(m,"scenarios",row,SCENARIO_FIELDS)

def remove(m,kind,key):
    if kind not in ("policies","scenarios"):raise ValueError("無效保險清單")
    p=plan(m)
    if not any(r["id"]==key for r in p[kind]):raise ValueError("查無紀錄")
    p[kind]=[r for r in p[kind] if r["id"]!=key];p["review_date"]=None
    return commit(m,"移除保險規劃 "+kind,lambda n:n.update(insurance_plan=p),key)

def mark_review(m,today,confirmed=False):
    day(today)
    if confirmed is not True:raise ValueError("請先人工確認")
    p=plan(m)
    if not p["policies"] and not p["scenarios"]:raise ValueError("尚無可檢視保險規劃")
    p["review_date"]=today
    return commit(m,"人工保險規劃檢視（非保單有效性認證）",lambda n:n.update(insurance_plan=p),today)

def _age(today,value):
    return None if value is None else (date.fromisoformat(today)-date.fromisoformat(value)).days

def policy_state(row,today):
    """Validity is a planning assumption, not an insurer's coverage determination."""
    day(today)
    if row["status"]=="已終止" or (row["end"] and row["end"]<today):return "excluded"
    if row["start"] and row["start"]>today:return "future"
    age=_age(today,row["checked"])
    if row["status"]!=STATUSES[0] or row["start"] is None or age is None or not 0<=age<=365:
        return "pending"
    return "eligible"

def scenario_result(row,policies,today):
    day(today)
    matching=[p for p in policies if p["member"].casefold()==row["member"].casefold()]
    used=[];pending=[];excluded=[]
    known=ZERO
    for p in matching:
        state=policy_state(p,today);amt=p["benefits"][row["risk"]]
        if state in ("excluded","future"):excluded.append(p["id"])
        elif state=="pending" or amt is None:pending.append(p["id"])
        else:
            known+=num(amt);used.append(p["id"])
    need=num(row["monthly_gap"])*row["months"]+num(row["oneoff"])
    resources=num(row["available"])+num(row["other"])+known
    gap=max(ZERO,need-resources)
    # An empty matching list or unknown policies is not proof of zero coverage.
    quality="待補資料" if not matching or pending or not row["confirmed"] else "已登記情境"
    return {"id":row["id"],"member":row["member"],"risk":row["risk"],"need":need,
            "known_benefit":known,"available":num(row["available"]),"other":num(row["other"]),
            "resources":resources,"gap":gap,"quality":quality,"pending":len(pending),
            "matching":len(matching),"counted":len(used),"excluded":len(excluded)}

def snapshot(m,today):
    validate_insurance(m);day(today);p=plan(m)
    states={r["id"]:policy_state(r,today) for r in p["policies"]}
    eligible=[r for r in p["policies"] if states[r["id"]]=="eligible"]
    # Use only current, checked policies for the known premium subtotal.
    premium=sum((num(r["annual_premium"]) for r in eligible if r["annual_premium"] is not None),ZERO)
    pending_premium=sum(states[r["id"]]=="pending" or (states[r["id"]]=="eligible" and r["annual_premium"] is None)
                        for r in p["policies"])
    rows=[scenario_result(r,p["policies"],today) for r in p["scenarios"]]
    age=_age(today,p["review_date"])
    expiries=[r for r in p["policies"] if states[r["id"]] in ("eligible","pending") and
              r["end"] and 0<=-_age(today,r["end"])<=90]
    return {"policies":len(p["policies"]),"eligible":len(eligible),"pending_policies":sum(v=="pending" for v in states.values()),
            "annual_known_premium":premium,"premium_unknown":pending_premium,
            "scenarios":rows,"positive_gaps":sum(r["gap"]>0 for r in rows),
            "pending_scenarios":sum(r["quality"]=="待補資料" for r in rows),
            "states":states,"expiries":expiries,"review_date":p["review_date"],
            "review_due":age is None or not 0<=age<=365}

def committee_facts(s):
    # No real customer identity, policy IDs, personal identifiers or policy recommendations.
    return {"version":"insurance-v1","mode":"fictional-scenario-only",
            "registered_policies":s["policies"],"pending_policies":s["pending_policies"],
            "annual_known_premium":stringify(s["annual_known_premium"]),
            "premium_unknown":s["premium_unknown"],"scenarios":len(s["scenarios"]),
            "positive_scenarios":s["positive_gaps"],"pending_scenarios":s["pending_scenarios"],
            "annual_review_due":s["review_due"],
            "note":"情境不相加、零缺口不等於保障充分；金額非建議投保額。"}

def load_sample(m,today):
    p=plan(m)
    if p["policies"] or p["scenarios"]:raise ValueError("已有保險規劃，不能覆蓋")
    day(today)
    member="示範成員 A"
    p["policies"]=[dict(id=uid(),member=member,label="示範定額保障 A",status=STATUSES[0],
         start=today,end=(date.fromisoformat(today)+timedelta(days=365*5)).isoformat(),checked=today,
         annual_premium="24000",benefits=dict(zip(RISKS,["1500000","300000",None,"0","0"]))) ]
    p["scenarios"]=[
        dict(id=uid(),member=member,risk="身故",monthly_gap="50000",months=60,oneoff="1500000",
             available="500000",other="0",confirmed=True),
        dict(id=uid(),member=member,risk="重大傷病",monthly_gap="30000",months=12,oneoff="200000",
             available="100000",other="0",confirmed=True),
        dict(id=uid(),member=member,risk="醫療",monthly_gap="0",months=0,oneoff="200000",
             available="100000",other="0",confirmed=False)]
    return commit(m,"載入虛構保險情境",lambda n:n.update(insurance_plan=p),today)
