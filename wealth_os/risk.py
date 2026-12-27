"""Phase 2.2: deterministic, fictional contract risk scenarios. No live trading.
All ratios are percent (not fractions); exposure and shock multiplier are independent.
"""
from copy import deepcopy
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D
import hashlib,json
from .ledger import ZERO, num, day, clean_text, symbol, commit, replay

def state(m):
    return deepcopy(m.get("risk_plan",{"contracts":[],"exposures":[],"leverage_limit":"1.5"}))

def key(x):
    return (clean_text(x["account"],"帳戶"),symbol(x["symbol"]))

def validate_risk(m):
    if "risk_plan" not in m:return
    p=m["risk_plan"]
    if not isinstance(p,dict) or set(p)!={"contracts","exposures","leverage_limit"}:
        raise ValueError("風控規劃欄位錯誤")
    if num(p["leverage_limit"],positive=True)>10:raise ValueError("槓桿門檻須在 0–10x")
    for k in ("contracts","exposures"):
        if not isinstance(p[k],list) or len(p[k])>200:raise ValueError("風控清單最多 200 筆")
    seen=set()
    for x in p["exposures"]:
        if not isinstance(x,dict) or set(x)!={"account","symbol","exposure","beta","kind","eligible","recognition"}:
            raise ValueError("曝險欄位錯誤")
        k=key(x)
        if k in seen:raise ValueError("同帳戶標的曝險重複")
        seen.add(k)
        if num(x["exposure"])>5 or num(x["beta"])>5 or num(x["recognition"])>100:raise ValueError("係數或認列率超出範圍")
        if x["kind"] not in ("股票／ETF","短債／防禦","其他") or type(x["eligible"]) is not bool:raise ValueError("曝險分類／資格錯誤")
        if x["kind"]=="股票／ETF" and num(x["exposure"])==0:raise ValueError("股票曝險係數不得為零")
    seen=set()
    for c in p["contracts"]:
        if not isinstance(c,dict) or set(c)!={"loan_id","interest","call","date","allocations","review_hash"}:raise ValueError("契約欄位錯誤")
        lid=clean_text(c["loan_id"],"貸款 ID")
        if lid in seen:raise ValueError("契約重複")
        seen.add(lid)
        day(c["date"]);num(c["interest"])
        if num(c["call"],positive=True)>10000:raise ValueError("契約警戒線超出範圍")
        hash_=c["review_hash"]
        if not isinstance(hash_,str) or len(hash_)!=64 or any(ch not in "0123456789abcdef" for ch in hash_):raise ValueError("核對指紋錯誤")
        if not isinstance(c["allocations"],list) or not 1<=len(c["allocations"])<=200:raise ValueError("須登記至少一筆擔保品")
        used=set()
        for a in c["allocations"]:
            if not isinstance(a,dict) or set(a)!={"account","symbol","quantity","recognition"}:raise ValueError("擔保品欄位錯誤")
            k=key(a)
            if k in used:raise ValueError("同契約擔保品重複")
            used.add(k);num(a["quantity"],positive=True)
            if not ZERO<num(a["recognition"],positive=True)<=100:raise ValueError("認列率須在 0–100%")

def contract_hash(m,c):
    """Bind terms and inventory movements, not market prices. Price updates don't invalidate terms."""
    loan=next((l for l in m["loans"] if l["id"]==c["loan_id"]),None)
    keys={key(a) for a in c["allocations"]}
    holdings=[x for x in m["opening_positions"] if key(x) in keys]
    moves=[e for e in m["events"] if e["kind"] in ("BUY","SELL","SPLIT") and (e["account"],e.get("symbol")) in keys]
    raw=[loan,holdings,moves,{k:v for k,v in c.items() if k!="review_hash"}]
    return hashlib.sha256(json.dumps(raw,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def save_contract(m,c,confirmed=False):
    if confirmed is not True:raise ValueError("必須人工核對契約與擔保品")
    p=state(m);c=deepcopy(c)
    if not any(l["id"]==c["loan_id"] and l["kind"]=="股票質押" and num(l["balance"])>0 for l in m["loans"]):raise ValueError("須連結有效已登記股票質押本金")
    c["review_hash"]=contract_hash(m,c)
    p["contracts"]=[x for x in p["contracts"] if x["loan_id"]!=c["loan_id"]]+[c]
    # Validate allocation against all current inventory, no double booking accepted on save.
    held={key(x):x["quantity"] for x in replay(m)["positions"]}
    used=defaultdict(lambda:ZERO)
    active={l["id"] for l in m["loans"] if l["kind"]=="股票質押" and num(l["balance"])>0}
    for row in p["contracts"]:
        if row["loan_id"] in active:
            for a in row["allocations"]:used[key(a)]+=num(a["quantity"])
    if any(q>held.get(k,ZERO) for k,q in used.items()):raise ValueError("擔保品股數超過帳本庫存或跨契約重複配置")
    return commit(m,"人工核對質押契約",lambda n:n.update(risk_plan=p),c["loan_id"])

def save_exposures(m,rows,limit,confirmed=False):
    if confirmed is not True:raise ValueError("須人工核對曝險及未質押可匯撥資格")
    p=state(m);p.update(exposures=deepcopy(rows),leverage_limit=str(limit))
    return commit(m,"更新風控情境係數",lambda n:n.update(risk_plan=p),len(rows))

def remove_contract(m,lid):
    p=state(m);p["contracts"]=[x for x in p["contracts"] if x["loan_id"]!=lid]
    return commit(m,"移除風控契約映射（不刪借款）",lambda n:n.update(risk_plan=p),lid)

def fresh(today,d,days):
    return d is not None and 0<=(date.fromisoformat(today)-date.fromisoformat(d)).days<=days

def shock(value,beta,drop):
    return value*max(ZERO,1-num(beta)*drop)

def stressed(c,drop):
    return sum((shock(a["recognized"],a["beta"],drop) for a in c["parts"]),ZERO)

def tolerance(c):
    """Hypothetical loss to the entered call line, capped at 100%; not liquidation forecast."""
    target=c["debt"]*c["call"]/100
    if c["value"]<=target:return ZERO
    if stressed(c,D(1))>target:return None
    lo,hi=ZERO,D(1)
    for _ in range(55):
        mid=(lo+hi)/2
        if stressed(c,mid)>target:lo=mid
        else:hi=mid
    return hi*100

def snapshot(m,today,s=None):
    day(today)
    if s is None:
        from .decision import decision_snapshot
        return decision_snapshot(m,today)["risk"]
    p=state(m);policy=s["policy"];r=s["household"]["investment"]
    fdays=policy["pledge_fresh_days"];threshold=policy["fresh_days"]
    green=num(policy["pledge_green"]);floor=num(policy["pledge_red"])
    limit=num(p["leverage_limit"])
    active={l["id"]:l for l in m["loans"] if l["kind"]=="股票質押" and num(l["balance"])>0}
    entries={c["loan_id"]:c for c in p["contracts"]}
    positions={key(x):x for x in r["positions"]}
    exposures={key(x):x for x in p["exposures"]}
    used=defaultdict(lambda:ZERO)
    for lid,c in entries.items():
        if lid in active:
            for a in c["allocations"]:used[key(a)]+=num(a["quantity"])
    bad={k for k,q in used.items() if q>positions.get(k,{}).get("quantity",ZERO)}
    rows=[];warnings=[];unknown=[];danger=[]
    mark_ok=fresh(today,r["as_of"],fdays)
    for lid,l in active.items():
        c=entries.get(lid);issues=[];parts=[]
        if c is None:issues.append("未建立契約映射")
        else:
            if c["review_hash"]!=contract_hash(m,c):issues.append("貸款／庫存或契約已變動，須重新核對")
            if not fresh(today,c["date"],fdays) or not fresh(today,l["date"],fdays):issues.append("貸款或契約快照逾期／未來日期")
            if not mark_ok:issues.append("帳本估值日期逾期／未來日期")
            for a in c["allocations"]:
                k=key(a);pos=positions.get(k);ex=exposures.get(k)
                if k in bad:issues.append("跨契約擔保股數超過庫存")
                if pos is None or pos["price"] is None or ex is None:issues.append("擔保品缺庫存、價格或壓力係數")
                if pos is not None and pos["price"] is not None and ex is not None:
                    parts.append(dict(account=k[0],symbol=k[1],recognized=num(a["quantity"])*pos["price"]*num(a["recognition"])/100,beta=ex["beta"]))
        maturity=l.get("maturity") or None
        days_left=None if maturity is None else (date.fromisoformat(maturity)-date.fromisoformat(today)).days
        row=dict(id=lid,name=l["name"],broker=l.get("institution") or "未登記",principal=num(l["balance"]),rate=num(l["rate"]),maturity=maturity,days_left=days_left,annual_interest=num(l["balance"])*num(l["rate"])/100,issues=sorted(set(issues)),parts=parts,debt=None,value=None,ratio=None,call=None,target=None,tolerance=None)
        if not issues:
            row.update(debt=num(l["balance"])+num(c["interest"]),value=sum((a["recognized"] for a in parts),ZERO),call=num(c["call"]),target=max(green,num(c["call"])))
            row["ratio"]=row["value"]/row["debt"]*100;row["tolerance"]=tolerance(row)
            if row["ratio"]<=row["call"] or row["ratio"]<D(180):danger.append(l["name"]+"：低於契約線或 180% 處置線")
            elif row["ratio"]<floor:danger.append(l["name"]+"：低於家庭質押底線")
            elif row["ratio"]<green:warnings.append(l["name"]+"：未達家庭維持率目標")
        else:unknown.append(l["name"]+"："+ "；".join(row["issues"]))
        if days_left is not None and days_left<=30:warnings.append(l["name"]+"：到期／展期須核對（"+str(days_left)+" 天）")
        if days_left is None:unknown.append(l["name"]+"：未登記到期日")
        rows.append(row)
    valid=[c for c in rows if c["ratio"] is not None]
    mapped=len(valid)==len(rows)
    all_mark= r["nav"] is not None and fresh(today,r["as_of"],threshold)
    all_exposed=all(k in exposures for k in positions)
    total_debt=sum((c["debt"] for c in valid),ZERO)
    accrued=sum((c["debt"]-c["principal"] for c in valid),ZERO)
    ratio=sum((c["value"] for c in valid),ZERO)/total_debt*100 if mapped and total_debt else None
    denominator=None if s["investable_net"] is None or not mapped else s["investable_net"]-accrued
    leverage=None
    if all_mark and all_exposed and denominator is not None and denominator>0:
        leverage=sum((pos["market_value"]*num(exposures[k]["exposure"]) for k,pos in positions.items()),ZERO)/denominator
        if leverage>limit:warnings.append("實質股票曝險倍數高於自訂上限")
    elif positions or active:
        unknown.append("金融淨值、價格或曝險係數未完整核對")
        if denominator is not None and denominator<=0:danger.append("扣質押及已登記未付利息後金融淨值非正")
    # Existing decision policy selects whole defensive holdings. Never count allocated collateral as a reserve.
    safe={key(x) for x in policy["safe_positions"]}
    safe_overlap=bool(safe & set(used))
    no_double=(mapped and not safe_overlap and s["goal_risk"]==0)
    layer1=s["free_cash"] if not s["stale_cash"] and not s["goal_overallocated"] else None
    layer2=ZERO;short_parts=[];third=[]
    if safe_overlap:warnings.append("防禦資產與質押擔保品重疊；已排除第二、三層可動用額")
    if safe and (not no_double or not all_mark or s["safe_missing"]):layer2=None
    elif safe:
        for k in safe:
            ex=exposures.get(k);pos=positions.get(k)
            if ex is None or pos is None or ex["kind"]!="短債／防禦":
                layer2=None;break
            val=pos["market_value"]*(1-num(policy["safe_haircut"])/100)
            layer2+=val;short_parts.append(dict(value=val,beta=ex["beta"]))
    if layer2 is None:unknown.append("第二層資格、價格或資金用途未核對")
    if no_double and all_mark:
        for k,pos in positions.items():
            ex=exposures.get(k)
            if k in safe or ex is None or not ex["eligible"] or k in bad:continue
            free=pos["quantity"]-used[k]
            if free>0:third.append(dict(account=k[0],symbol=k[1],value=free*pos["price"]*num(ex["recognition"])/100,beta=ex["beta"]))
    layer3=sum((x["value"] for x in third),ZERO) if no_double and all_mark and all_exposed else None
    pool=None if layer1 is None or layer2 is None else layer1+layer2
    # Require current household review before interpreting cash capacity as spendable.
    reserve=None if s["expense"] is None or s["expense"]<=0 or not s["current_basis"] else s["expense"]*num(policy["runway_green"])+s["near_gap"]
    # Annual obligations and recurring monthly provision overlap. Cover at least the outstanding
    # annual gap, but don't additionally add an amount already captured in the monthly reserve.
    if reserve is not None and s.get("annual"):
        monthly=max(ZERO,min(s["expense"],(s["monthly_metrics"]["reserve"] if s["monthly_metrics"] else ZERO)+s["annual_gap"]))
        reserve+=max(ZERO,s["annual"]["gap"]+s.get("tax",{}).get("extra_gap",ZERO)-monthly*num(policy["runway_green"]))
    if reserve is not None and s.get("property",{}).get("configured"):
        reserve+=s["property"]["project_extra_gap"]
    if reserve is not None and s.get("tax",{}).get("configured"):
        if any(f["level"]=="unknown" for f in s["tax"]["flags"]):
            reserve=None;unknown.append("年度稅務規劃待核對")
    if s.get("annual") and s["annual"]["monthly"]+s.get("tax",{}).get("extra_monthly",ZERO)>0 and s.get("current_annual_gap") is None:
        reserve=None;unknown.append("年度專款待核對當月預算")
    cash_repay=None if layer1 is None or reserve is None or not s["reviewed"] or not s["all_fresh"] else max(ZERO,layer1-reserve)
    if not s["reviewed"] or not s["all_fresh"]:unknown.append("全戶盤點或估值時效未通過")
    if pool is not None and reserve is not None and pool<reserve:warnings.append("第一／二層低於家庭目標生活預備金與一年內目標缺口")
    if pool is not None and s["expense"] is not None and s["expense"]>0 and pool<s["expense"]*num(policy["runway_red"]):danger.append("第一／二層低於家庭護城河底線")
    interest=sum((c["annual_interest"] for c in rows),ZERO)
    cover=None if not interest or s["portfolio_income"] is None else s["portfolio_income"]*12/interest
    if cover is not None and cover<1:warnings.append("登記投資息收低於估計質押年利息")
    losses=[c["tolerance"] for c in valid if c["tolerance"] is not None]
    status="danger" if danger else "unknown" if unknown else "warning" if warnings else "ready"
    return dict(contracts=rows,active=len(rows),mapped=mapped,ratio=ratio,weakest=min((c["ratio"] for c in valid),default=None),leverage=leverage,limit=limit,layer1=layer1,layer2=layer2,layer3=layer3,pool=pool,reserve=reserve,cash_repay=cash_repay,short_parts=short_parts,third=third,tolerance=min(losses) if mapped and losses else None,annual_interest=interest,interest_cover=cover,green=green,floor=floor,status=status,danger=danger,warnings=warnings,unknown=unknown,configured="risk_plan" in m,safe_overlap=safe_overlap)

def scenario(r,drop_pct,rate_increase="0",extra_cost="0"):
    """Each contract alternatives separate; pooled remedies are NOT independently reusable."""
    drop=num(drop_pct)/100
    if drop>1:raise ValueError("跌幅須介於 0–100%")
    rate=num(rate_increase)
    if rate>100:raise ValueError("利率增加超出範圍")
    # Optional extra accrued cost allocated pro-rata by outstanding principal; no hidden new borrowing.
    extra=num(extra_cost);total=sum((c["principal"] for c in r["contracts"]),ZERO)
    out=[]
    for c in r["contracts"]:
        if c["ratio"] is None:
            out.append(dict(id=c["id"],name=c["name"],ratio=None));continue
        debt=c["debt"]+(extra*c["principal"]/total if total else ZERO)
        v=stressed(c,drop);t=c["target"]/100
        repayment=max(ZERO,debt-v/t);addition=max(ZERO,debt*t-v)
        call_cash=max(ZERO,debt-v/(c["call"]/100))
        out.append(dict(id=c["id"],name=c["name"],ratio=v/debt*100,value=v,debt=debt,target=c["target"],repay=repayment,add=addition,call_cash=call_cash,
                        after_repay=None if debt==repayment else v/(debt-repayment)*100,after_add=(v+addition)/debt*100,call=c["call"]))
    known=all(c["ratio"] is not None for c in out);den=sum((c["debt"] for c in out if c["ratio"] is not None),ZERO)
    aggregate=sum((c["value"] for c in out if c["ratio"] is not None),ZERO)/den*100 if known and den else None
    cash_total=sum((c["repay"] for c in out if c["ratio"] is not None),ZERO) if known else None
    add_total=sum((c["add"] for c in out if c["ratio"] is not None),ZERO) if known else None
    short=sum((shock(x["value"],x["beta"],drop) for x in r["short_parts"]),ZERO) if r["layer2"] is not None else None
    third=sum((shock(x["value"],x["beta"],drop) for x in r["third"]),ZERO) if r["layer3"] is not None else None
    # Cash + stressed short bond reserve surplus; no third-layer cross-contract eligibility promise.
    capacity=None if r["cash_repay"] is None or short is None or r["reserve"] is None else max(ZERO,r["layer1"]+short-r["reserve"])
    return dict(drop=num(drop_pct),contracts=out,aggregate=aggregate,weakest=min((c["ratio"] for c in out if c["ratio"] is not None),default=None),repay=cash_total,add=add_total,short=short,third=third,cash_capacity=capacity,annual_interest=r["annual_interest"]+total*rate/100)

def facts(r):
    fields=("status","active","mapped","ratio","weakest","leverage","limit","pool","layer1","layer2","layer3","reserve","cash_repay","tolerance","annual_interest","interest_cover","danger","warnings","unknown")
    return json.loads(json.dumps({k:r[k] for k in fields},default=str,ensure_ascii=False))

def demo_case(today):
    """Independent sandbox; never writes to household model."""
    from .ledger import base_model
    from .decision import mark_review,save_policy
    d=(date.fromisoformat(day(today))-timedelta(days=1)).isoformat()
    m=base_model(d)
    m["accounts"]=[dict(id="SIM",name="虛構券商",cash="0")]
    for sy,qty,price in (("MOCK1",6000,100),("MOCKL",3000,100),("MOCKB",3000,100),("MOCK3",2000,100)):
        m["opening_positions"].append(dict(account="SIM",symbol=sy,quantity=str(qty),cost=str(price),price=str(price)))
    m["assets"]=[dict(id="SIMBANK",name="虛構生活與防禦現金",kind="銀行活存",value="1500000",date=d,source="虛構")]
    m["budgets"]=[dict(month=today[:7],salary="120000",rent="0",other_income="0",living="45000",other_expense="0",debt_service="5000",annual_reserve="0")]
    m["loans"]=[dict(id=lid,name=name,kind="股票質押",balance=balance,rate=rate,monthly="2500",date=d,collateral=collateral,institution="示範券商",maturity=(date.fromisoformat(today)+timedelta(days=n)).isoformat())
                for lid,name,balance,rate,collateral,n in (("P1","虛構原型 ETF 質押","200000","2.5","600000",90),("P2","虛構正二 ETF 質押","100000","3","300000",25))]
    m=save_policy(m,dict(safe_positions=[dict(account="SIM",symbol="MOCKB")],portfolio_income="1500"))
    rows=[dict(account="SIM",symbol=sy,exposure=str(k),beta=str(beta),kind=kind,eligible=eligible,recognition="90") for sy,k,beta,kind,eligible in
          (("MOCK1",1,1,"股票／ETF",True),("MOCKL",2,2,"股票／ETF",False),("MOCKB",0,"0.1","短債／防禦",False),("MOCK3",1,1,"股票／ETF",True))]
    m=save_exposures(m,rows,"1.5",True)
    for lid,sy,qty in (("P1","MOCK1","6000"),("P2","MOCKL","3000")):
        m=save_contract(m,dict(loan_id=lid,interest="0",call="140",date=d,allocations=[dict(account="SIM",symbol=sy,quantity=qty,recognition="100")]),True)
    return mark_review(m,today,True)

def remedy(contract,repay,add):
    """Two independent one-contract alternatives, not a financing commitment."""
    if contract.get("ratio") is None:raise ValueError("契約尚未核對")
    pay=num(repay);extra=num(add)
    if pay>contract["debt"]:raise ValueError("還款不得超過試算債務")
    after=contract["debt"]-pay
    return dict(after_repay=None if after==0 else contract["value"]/after*100,
                after_add=(contract["value"]+extra)/contract["debt"]*100,cleared=after==0)
