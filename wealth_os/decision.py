"""V0.4.0 household decision aggregates. No LLM/network/trading side effects.
Policy thresholds are configurable illustrative household rules, not market advice.
Optional schema-2 planner data is validated without changing accounting tables.
"""
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D
import hashlib,json
from .ledger import ZERO,num,day,clean_text,commit,uid,stringify,budget_summary

LEVELS=("建立財務基礎","累積本金","投資與複利","配置及風險管理","財富治理","傳承與人生價值")
# Illustrative local currency bands, not an assertion of the book's exact TWD levels.
DEFAULT_THRESHOLDS=["300000","3000000","30000000","300000000","3000000000"]
GOAL_TYPES=("家庭體驗","子女教育","房屋修繕","退休","醫療長照","贈與傳承","其他")
GOAL_STATUS=("計畫中","已完成","取消")
POLICY_KEYS=("thresholds","runway_red","runway_green","pledge_red","pledge_green",
             "fresh_days","pledge_fresh_days","withdraw_rate","extra_passive","portfolio_income",
             "bank_term_eligible","broker_cash_eligible","safe_positions","safe_haircut",
             "reviewed_date","reviewed_hash","handover_date")
def defaults():
    return dict(thresholds=list(DEFAULT_THRESHOLDS),runway_red="12",runway_green="24",
        pledge_red="250",pledge_green="300",fresh_days=30,pledge_fresh_days=3,
        withdraw_rate="3.5",extra_passive="0",portfolio_income=None,
        bank_term_eligible=False,broker_cash_eligible=False,safe_positions=[],safe_haircut="5",
        reviewed_date=None,reviewed_hash=None,handover_date=None)
def planner(m):
    p=m.get("decision_plan",{})
    return {"policy":dict(defaults(),**deepcopy(p.get("policy",{}))),"goals":deepcopy(p.get("goals",[]))}
def validate_plan(m):
    if "decision_plan" not in m:return
    p=m["decision_plan"]
    if not isinstance(p,dict) or set(p)!={"policy","goals"}:raise ValueError("決策規劃資料格式不符")
    raw=p["policy"]
    if not isinstance(raw,dict) or not set(raw)<=set(POLICY_KEYS):raise ValueError("決策參數格式不符")
    v=dict(defaults(),**raw)
    try:
        th=v["thresholds"]
        if not isinstance(th,list) or len(th)!=5:raise ValueError("須填五個財富階梯門檻")
        thresholds=[num(x,"財富階梯",positive=True) for x in th]
        if thresholds!=sorted(set(thresholds)):raise ValueError("財富階梯門檻必須嚴格遞增")
        lo,hi=num(v["runway_red"],positive=True),num(v["runway_green"],positive=True)
        if not lo<hi<=120:raise ValueError("護城河門檻須遞增且不超過 120 月")
        lo,hi=num(v["pledge_red"],positive=True),num(v["pledge_green"],positive=True)
        if not lo<hi<=10000:raise ValueError("質押門檻須遞增且不超過 10000%")
        for k in ("fresh_days","pledge_fresh_days"):
            if type(v[k]) is not int or not 1<=v[k]<=365:raise ValueError("資料時效須為 1–365 日")
        if num(v["withdraw_rate"],positive=True)>10:raise ValueError("情境提領率須在 0–10% 之間")
        if num(v["safe_haircut"])>100:raise ValueError("防禦資產折價須為 0–100%")
        num(v["extra_passive"],"其他非投資被動收入")
        if v["portfolio_income"] is not None:num(v["portfolio_income"],"投資息收")
        for k in ("bank_term_eligible","broker_cash_eligible"):
            if type(v[k]) is not bool:raise ValueError("現金資格需確認")
        seen=set()
        if not isinstance(v["safe_positions"],list) or len(v["safe_positions"])>200:raise ValueError("防禦標的清單錯誤")
        from .ledger import symbol
        for q in v["safe_positions"]:
            if not isinstance(q,dict) or set(q)!={"account","symbol"}:raise ValueError("防禦標的格式錯誤")
            key=(clean_text(q["account"],"帳戶"),symbol(q["symbol"]))
            if key in seen:raise ValueError("防禦標的重複")
            seen.add(key)
        for k in ("reviewed_date","handover_date"):
            if v[k] is not None:day(v[k])
        h=v["reviewed_hash"]
        if h is not None and (not isinstance(h,str) or len(h)!=64 or any(c not in "0123456789abcdef" for c in h)):
            raise ValueError("盤點驗證碼錯誤")
        if (v["reviewed_date"] is None)!=(h is None):raise ValueError("盤點日期與版本必須同時存在")
        goals=p["goals"]
        if not isinstance(goals,list) or len(goals)>200:raise ValueError("里程碑最多 200 筆")
        ids=set()
        for g in goals:
            if not isinstance(g,dict) or set(g)!={"id","name","kind","date","target","cash","risk","status","note"}:
                raise ValueError("里程碑欄位不符")
            key=clean_text(g["id"],"里程碑 ID")
            if key in ids:raise ValueError("重複里程碑 ID")
            ids.add(key);clean_text(g["name"],"里程碑名稱");clean_text(g["note"],"備註",False,500)
            day(g["date"])
            if not "1900-01-01"<=g["date"]<="2200-12-31":raise ValueError("里程碑日期超出支援範圍")
            if g["kind"] not in GOAL_TYPES or g["status"] not in GOAL_STATUS:raise ValueError("里程碑分類／狀態錯誤")
            target=num(g["target"],"目標金額",positive=True)
            cash=num(g["cash"],"已保留現金");risk=num(g["risk"],"已保留非現金投資")
            if cash+risk>target:raise ValueError("專款不可超過目標金額")
            if g["status"]!="計畫中" and cash+risk>0:raise ValueError("完成／取消時須先解除資金保留（不會自動記帳）")
    except (KeyError,TypeError,ArithmeticError) as ex:
        raise ValueError("決策規劃資料錯誤") from ex

def fingerprint(m):
    # Any change to the financial ledger, or policy/goals except review metadata, invalidates review.
    p=planner(m)
    for k in ("reviewed_date","reviewed_hash","handover_date"):p["policy"].pop(k,None)
    raw={k:m.get(k) for k in ("accounts","opening_positions","events","quotes","budgets","actuals","loans","assets","cash_adjustments")}
    raw["decision_plan"]=p
    if "risk_plan" in m:raw["risk_plan"]=m["risk_plan"]
    if "cashflow_plan" in m:raw["cashflow_plan"]=m["cashflow_plan"]
    if "property_plan" in m:raw["property_plan"]=m["property_plan"]
    if "tax_plan" in m:raw["tax_plan"]=m["tax_plan"]
    if "retirement_plan" in m:raw["retirement_plan"]=m["retirement_plan"]
    if "dwz_plan" in m:raw["dwz_plan"]=m["dwz_plan"]
    return hashlib.sha256(json.dumps(raw,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def save_policy(m,changes):
    if not set(changes)<=set(POLICY_KEYS)-{"reviewed_date","reviewed_hash","handover_date"}:raise ValueError("無效的參數")
    p=planner(m);p["policy"].update(deepcopy(changes))
    return commit(m,"更新決策參數",lambda n:n.update(decision_plan=p),sorted(changes))
def save_goal(m,row):
    p=planner(m);g=deepcopy(row);g.setdefault("id",uid())
    p["goals"]=[x for x in p["goals"] if x["id"]!=g["id"]]+[g]
    return commit(m,"更新人生里程碑",lambda n:n.update(decision_plan=p),g["id"])
def remove_goal(m,gid):
    p=planner(m)
    if not any(g["id"]==gid for g in p["goals"]):raise ValueError("里程碑不存在")
    p["goals"]=[g for g in p["goals"] if g["id"]!=gid]
    return commit(m,"移除人生里程碑（僅規劃）",lambda n:n.update(decision_plan=p),gid)
def mark_review(m,today,confirmed=False):
    if confirmed is not True:raise ValueError("必須人工確認帳本完整及金額")
    day(today);p=planner(m);p["policy"].update(reviewed_date=today,reviewed_hash=fingerprint(m))
    return commit(m,"手動確認家庭資料盤點",lambda n:n.update(decision_plan=p),today)
def mark_handover(m,today):
    day(today);p=planner(m);p["policy"]["handover_date"]=today
    return commit(m,"標記交接清冊已檢核（不含帳密）",lambda n:n.update(decision_plan=p),today)
def sample_goals(m,today):
    """Explicit demo only, never merges or overwrites existing milestones."""
    p=planner(m)
    if p["goals"]:raise ValueError("已有里程碑，不能覆蓋")
    t=date.fromisoformat(day(today))
    from datetime import timedelta
    p["goals"]=[
        dict(id=uid(),name="家庭旅行（虛構）",kind="家庭體驗",date=(t+timedelta(days=180)).isoformat(),
            target="80000",cash="50000",risk="0",status="計畫中",note="示範專款，非另新增資產"),
        dict(id=uid(),name="子女教育（虛構）",kind="子女教育",date=(t+timedelta(days=365*4)).isoformat(),
            target="300000",cash="30000",risk="0",status="計畫中",note="示範長期目標")]
    return commit(m,"載入虛構人生里程碑",lambda n:n.update(decision_plan=p),today)

def ladder(net,thresholds):
    if net is None:return {"level":None,"next":None,"gap":None,"progress":None}
    th=[num(x) for x in thresholds]
    level=1+sum(net>=x for x in th)
    lower=ZERO if level==1 else th[level-2]
    nxt=None if level==6 else th[level-1]
    return {"level":level,"focus":LEVELS[level-1],"lower":lower,"next":nxt,
            "gap":None if nxt is None else max(ZERO,nxt-net),
            "progress":None if nxt is None else max(ZERO,min(D(1),(net-lower)/(nxt-lower)))}
def _days(today,d):
    return (date.fromisoformat(today)-date.fromisoformat(d)).days
def _fresh(today,d,max_days):
    return d is not None and 0<=_days(today,d)<=max_days

def decision_snapshot(m,today,month=None,basis="budget"):
    """Deterministic indicators from registered data. Unknown is never zero-filled."""
    from .household import household_summary
    day(today)
    if basis not in ("budget","actual"):raise ValueError("收支基準無效")
    h=household_summary(m);r=h["investment"];p=planner(m);v=p["policy"]
    month=month or today[:7];day(month+"-01")
    b=next((x for x in m["budgets" if basis=="budget" else "actuals"] if x["month"]==month),None)
    bs=budget_summary(b) if b else None
    spending=bs["expense"] if bs else None
    # conservative cash need: do not let an omitted loan payment inflate runway.
    debt_gap=max(ZERO,h["monthly_debt"]-num(b["debt_service"])) if b else None
    from .cashflow import reserve_summary,monthly_metrics,gate
    annual=reserve_summary(m,today,h)
    from .tax import snapshot as tax_snapshot
    tax=tax_snapshot(m,today)
    # Only adjust the current budget projection; do not retrospectively change actual records.
    current_budget=next((x for x in m["budgets"] if x["month"]==today[:7]),None)
    current_annual_gap=max(ZERO,annual["monthly"]+tax["extra_monthly"]-num(current_budget["annual_reserve"])) if current_budget else None
    annual_gap=current_annual_gap if b and basis=="budget" and month==today[:7] else ZERO
    funding_gap=None if b is None else debt_gap+annual_gap
    required=None if spending is None else spending+funding_gap
    pledge=sum((num(x["balance"]) for x in m["loans"] if x["kind"]=="股票質押"),ZERO)
    net=h["registered_net"];financial=h["financial_gross"]
    investable=None if financial is None else financial-pledge
    threshold=v["fresh_days"]
    all_fresh=h["oldest"] is not None and _fresh(today,h["oldest"],threshold) and _fresh(today,h["newest"],threshold)
    # Available cash: demand deposit only unless the household explicitly verifies access.
    eligible=[];stale_cash=[]
    for a in h["assets"]:
        if a["kind"]=="銀行活存" or (a["kind"]=="定存" and v["bank_term_eligible"]):
            eligible.append(a["marked_value"])
            if not _fresh(today,a["marked_date"],threshold):stale_cash.append(a["name"])
    if v["broker_cash_eligible"] and m["accounts"]:
        eligible.append(r["cash"])
        if not _fresh(today,r["as_of"],threshold):stale_cash.append("券商現金")
    cash=sum(eligible,ZERO)
    # User selects whole, unpledged holdings; no ticker-based inference and no automatic eligibility.
    selected={(q["account"],q["symbol"].upper()) for q in v["safe_positions"]}
    safe_value=ZERO;safe_missing=set(selected);safe_invalid=[]
    for pos in r["positions"]:
        key=(pos["account"],pos["symbol"])
        if key in selected:
            safe_missing.discard(key)
            if pos["market_value"] is None or not _fresh(today,r["as_of"],threshold):
                safe_invalid.append(key)
            else:safe_value+=pos["market_value"]
    safe_missing.update(safe_invalid)
    safe_discounted=safe_value*(1-num(v["safe_haircut"])/100)
    goal_rows=[];goal_cash=ZERO;goal_risk=ZERO;near_gap=ZERO;urgent_gap=ZERO;deadline_risk=0
    for g in sorted(p["goals"],key=lambda q:q["date"]):
        target=num(g["target"]);gc=num(g["cash"]);gr=num(g["risk"]);funded=gc+gr
        days_left=-_days(today,g["date"])
        active=g["status"]=="計畫中"
        short=active and days_left<=730 and gr>0
        gap=target-funded if active else ZERO
        goal_rows.append(dict(g,days_left=days_left,funded=funded,gap=gap,progress=funded/target if active else None,
                         deadline_risk=short))
        if active:
            goal_cash+=gc;goal_risk+=gr
            if days_left<=365:near_gap+=gap
            if days_left<=183:urgent_gap+=gap
            if short:deadline_risk+=1
    securities=None if r["nav"] is None else r["nav"]-r["cash"]
    risk_capacity=None if securities is None else max(ZERO,securities-safe_value)
    goal_overallocated=goal_cash+annual["reserved"]>cash or bool(annual["bank_issues"]) or (risk_capacity is not None and goal_risk>risk_capacity)
    goal_unknown=goal_risk>0 and risk_capacity is None
    free_cash=max(ZERO,cash-goal_cash-annual["reserved"])
    # No goal cash double count: cash reservations deducted before runway.
    pool=free_cash+safe_discounted
    runway=pool/required if required is not None and required>0 and not stale_cash and not safe_missing and not goal_overallocated else None
    # Pledge snapshot aggregate plus weakest contract; no claimed broker-specific safety.
    pledge_rows=[];missing_pledges=[]
    for l in m["loans"]:
        if l["kind"]!="股票質押" or num(l["balance"])==0:continue
        valid=_fresh(today,l["date"],v["pledge_fresh_days"]) and num(l["collateral"])>0
        mr=num(l["collateral"])/num(l["balance"])*100 if valid else None
        pledge_rows.append(dict(name=l["name"],ratio=mr,date=l["date"],balance=num(l["balance"]),collateral=num(l["collateral"])))
        if not valid:missing_pledges.append(l["name"])
    known_ratios=[x["ratio"] for x in pledge_rows if x["ratio"] is not None]
    weakest=min(known_ratios) if known_ratios else None
    pledge_ratio=(sum((q["collateral"] for q in pledge_rows),ZERO)/pledge*100 if pledge>0 and not missing_pledges else None)
    # Two distinct ratios: direct cash income and total-return withdrawal. Do not stack portfolio distributions.
    rent=None if b is None else num(b["rent"])
    extra=num(v["extra_passive"])
    div=None if v["portfolio_income"] is None else num(v["portfolio_income"])
    rate=num(v["withdraw_rate"])/100
    fi_base=None if investable is None or goal_overallocated or goal_unknown else max(ZERO,investable-goal_cash-goal_risk-annual["reserved"])
    income_cover=None if required is None or required<=0 or rent is None or div is None else (rent+extra+div)/required
    fi_cover=None if required is None or required<=0 or rent is None or fi_base is None else (rent+extra+fi_base*rate/12)/required
    fi_need=None if required is None or rent is None else max(ZERO,required-rent-extra)*12/rate
    fi_gap=None if fi_need is None or fi_base is None else max(ZERO,fi_need-fi_base)
    # Explicit assumptions: no salary used, no automatic tax or inflation projections.
    reviewed=(_fresh(today,v["reviewed_date"],threshold) and v["reviewed_hash"]==fingerprint(m))
    prior_month=(date.fromisoformat(today).replace(day=1)-timedelta(days=1)).strftime("%Y-%m")
    current_basis=(basis=="budget" and month==today[:7]) or (basis=="actual" and month==prior_month)
    flags=[]
    def flag(code,level,message):flags.append(dict(code=code,level=level,message=message))
    if not reviewed:flag("REVIEW","unknown","全戶完整性尚未核對，或資料／規劃已變更")
    if not all_fresh:flag("STALE","unknown","資產或負債快照缺漏、過期或日期在未來")
    if r["nav"] is None:flag("QUOTE","unknown","持股估值缺價，資產與自由進度不完整")
    if not current_basis or required is None or required<=0:flag("FLOW","unknown","缺少當月預算／上個完整月月結，或必要支出未有效設定")
    if debt_gap is not None and debt_gap>0:flag("DEBT","warning","收支債務月繳低於貸款快照，護城河試算已保守補入差額")
    if stale_cash or safe_missing:flag("BUFFER","unknown","部分防禦資產資格或估值待核對")
    if goal_overallocated:flag("OVERBOOK","danger","里程碑／年度專款保留超過可核對資產，須重新對帳")
    if annual["overdue"]>0:flag("ANNUAL_OVERDUE","danger","年度大額帳單已逾期且專款不足")
    if annual["monthly"]+tax["extra_monthly"]>0 and current_annual_gap is None:flag("ANNUAL_GAP","unknown","有年度提撥需求，但當月預算缺漏")
    elif current_annual_gap is not None and current_annual_gap>0:flag("ANNUAL_GAP","warning","當月年度預留不足以滿足到期日提撥試算")
    if annual["due60"]>0:flag("ANNUAL_DUE","warning","60 天內年度帳單專款尚有缺口")
    for f in gate(m,today,basis,month,monthly_metrics(b),debt_gap,annual_gap):flag("CASHFLOW_POLICY",f["level"],f["message"])
    if goal_unknown:flag("GOAL_MARK","unknown","非現金專款因缺價無法核對")
    if runway is not None:
        if runway<num(v["runway_red"]):flag("RUNWAY","danger","安全護城河低於家庭設定的底線")
        elif runway<num(v["runway_green"]):flag("RUNWAY","warning","安全護城河未達家庭設定目標")
    if missing_pledges:flag("PLEDGE_DATA","unknown","質押擔保品快照缺漏或逾期；實際契約尚未驗證")
    if weakest is not None:
        if weakest<num(v["pledge_red"]):flag("PLEDGE","danger","至少一筆質押快照維持率低於自訂底線")
        elif weakest<num(v["pledge_green"]):flag("PLEDGE","warning","至少一筆質押快照維持率未達自訂目標")
    if urgent_gap>0:flag("GOAL_URGENT","danger","約 6 個月內（含逾期）里程碑有資金缺口")
    elif near_gap>0:flag("GOAL_NEAR","warning","一年內里程碑有資金缺口")
    if deadline_risk:flag("GOAL_RISK","warning","兩年內里程碑仍有非現金投資專款，需檢視期限錯配")
    if bs is not None and bs["remaining"]-funding_gap<0:flag("CASHFLOW","danger","估算預留後現金流為負")
    from .property import snapshot as property_snapshot
    prop=property_snapshot(m,today,month,v["fresh_days"],basis)
    if prop["configured"]:
        if h["registered_gross"] is not None and h["registered_gross"]>0 and prop["gross"]/h["registered_gross"]>D(".65") and (runway is None or runway<num(v["runway_green"])):
            prop["flags"].append(dict(level="warning",message="不動產毛額超過已登記總資產 65%，且生活備援不足或待確認"))
        for f in prop["flags"]:flag("PROPERTY",f["level"],f["message"])
    for f in tax['flags']:flag('TAX',f['level'],f['message'])
    # Missing inputs never become a green claim. Red known exceptions still visible.
    levels={x["level"] for x in flags}
    status="danger" if "danger" in levels else "unknown" if "unknown" in levels else "warning" if "warning" in levels else "ready"
    # Handover separate from finance health, no automatic identity access.
    handover_age=None if v["handover_date"] is None else _days(today,v["handover_date"])
    spend_ref=None if net is None else max(ZERO,net)*D("0.0001")
    # Only show registered snapshot; discretionary cap requires verified current data and green status.
    monthly_room=None if bs is None else max(ZERO,bs["remaining"]-funding_gap)
    spend_cap=(min(spend_ref,monthly_room,max(ZERO,free_cash-required*num(v["runway_green"])))
               if status=="ready" and spend_ref is not None and monthly_room is not None else None)
    result=dict(household=h,policy=v,month=month,basis=basis,flow=bs,expense=required,debt_gap=debt_gap,annual_gap=annual_gap,current_annual_gap=current_annual_gap,funding_gap=funding_gap,annual=annual,monthly_metrics=monthly_metrics(b),property=prop,tax=tax,
        investable_net=investable,ladder=ladder(net,v["thresholds"]),spend_ref=spend_ref,spend_cap=spend_cap,
        cash=cash,goal_cash=goal_cash,goal_risk=goal_risk,free_cash=free_cash,safe_value=safe_value,safe_discounted=safe_discounted,
        pool=pool,runway=runway,goal_rows=goal_rows,goal_overallocated=goal_overallocated,goal_unknown=goal_unknown,
        near_gap=near_gap,urgent_gap=urgent_gap,deadline_risk=deadline_risk,pledge=pledge,pledges=pledge_rows,
        pledge_ratio=pledge_ratio,weakest=weakest,fi_base=fi_base,fi_cover=fi_cover,income_cover=income_cover,
        fi_need=fi_need,fi_gap=fi_gap,rent=rent,extra_passive=extra,portfolio_income=div,withdraw_rate=rate,
        flags=flags,status=status,reviewed=reviewed,all_fresh=all_fresh,current_basis=current_basis,
        handover_age=handover_age,stale_cash=stale_cash,safe_missing=sorted(safe_missing))
    from .risk import snapshot as risk_snapshot
    risk=risk_snapshot(m,today,result)
    result["risk"]=risk
    # Preserve legacy no-pledge behavior until contract/exposure coverage is activated.
    if pledge>0 or risk["configured"]:
        for level,items in (("danger",risk["danger"]),("warning",risk["warnings"]),("unknown",risk["unknown"])):
            for message in items:flag("RISK_CONTRACT",level,message)
        if risk["safe_overlap"] or risk["layer2"] is None:
            result.update(runway=None,pool=free_cash,safe_discounted=ZERO)
        levels={x["level"] for x in flags}
        result["status"]="danger" if "danger" in levels else "unknown" if "unknown" in levels else "warning" if "warning" in levels else "ready"
        if result["status"]!="ready":result["spend_cap"]=None
    from .retirement import snapshot as retirement_snapshot
    result["retirement"]=retirement_snapshot(m,today,result)
    from .dwz import snapshot as dwz_snapshot
    result["dwz"]=dwz_snapshot(m,today,result)
    return result
def spend_scenario(s,amount):
    amount=num(amount,"大額支出")
    # Cash-only scenario; no sale, borrowing, pledged asset or earmark is assumed.
    possible=(amount<=s["free_cash"] and not s["stale_cash"] and not s["goal_overallocated"] and not s["goal_unknown"])
    new_pool=s["pool"]-amount if possible else None
    after=new_pool/s["expense"] if new_pool is not None and s["runway"] is not None else None
    net=s["household"]["registered_net"]
    return dict(possible=possible,net_after=None if net is None or not possible else net-amount,
        free_cash_after=s["free_cash"]-amount if possible else None,
        runway_after=after,shortfall=max(ZERO,amount-s["free_cash"]),
        verified=possible and s["reviewed"] and s["all_fresh"] and s["current_basis"])
def committee_snapshot(s):
    """Versioned deterministic facts; no AI execution or approval."""
    from .tax import facts as tax_facts
    from .retirement import facts as retirement_facts
    from .dwz import facts as dwz_facts
    return dict(version="decision-v1",status=s["status"],month=s["month"],basis=s["basis"],
        verified=s["reviewed"] and s["all_fresh"] and s["current_basis"],
        facts={k:None if s[k] is None else stringify(s[k]) for k in
          ("investable_net","expense","runway","spend_ref","fi_cover","pledge_ratio","goal_cash","goal_risk","urgent_gap","annual_gap")},
        flags=deepcopy(s["flags"]),tax=tax_facts(s['tax']),retirement=retirement_facts(s["retirement"]),dwz=dwz_facts(s["dwz"]))
