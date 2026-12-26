"""Phase 1.2: registered household assets, cash links and monthly actuals.
External cash snapshots are opening balances as of date, before same-day events.
Brokerage cash and holdings are derived exclusively from the investment ledger.
"""
from copy import deepcopy
from decimal import Decimal
from .ledger import num,day,clean_text,check_row,uid,commit,replay,budget_summary,ZERO

ASSET_KINDS=("銀行活存","定存","自住房產","出租不動產","土地","保單解約價值","其他非券商資產")
CASH_KINDS={"銀行活存","定存"}
FLOW_FIELDS=("salary","rent","other_income","living","other_expense","debt_service","annual_reserve")

def _asset_map(m):
    return {a["id"]:a for a in m["assets"]}

def cash_balances(m):
    """Validate and replay bank cash movements; return balances and last movement dates.
    Cash links attach to actual broker deposit/withdraw only, never BUY/SELL or budget.
    """
    assets=_asset_map(m)
    balances={k:num(a["value"],"期初餘額") for k,a in assets.items() if a["kind"] in CASH_KINDS}
    dates={k:assets[k]["date"] for k in balances}
    moves=[]; transfer_keys={}
    for e in m["events"]:
        if "cash_asset_id" not in e: continue
        aid=e["cash_asset_id"]
        if aid not in balances or assets[aid]["kind"]!="銀行活存" or e["kind"] not in ("DEPOSIT","WITHDRAW"):
            raise ValueError("銀行連動僅允許活存與券商入出金")
        amount=num(e.get("amount"),"連動金額",positive=True)
        k=(aid,e["account"],e["kind"],e["date"],amount)
        ref=clean_text(e.get("ref",""),"連動序號",False)
        prior=transfer_keys.setdefault(k,[])
        if prior and (not ref or "" in prior or ref in prior): raise ValueError("疑似重複銀行連動；相同金額的獨立異動須有不同對帳序號")
        prior.append(ref)
        moves.append((day(e["date"]),aid,-amount if e["kind"]=="DEPOSIT" else amount))
    for a in m["cash_adjustments"]:
        moves.append((day(a["date"]),a["asset_id"],num(a["amount"],"異動金額",positive=True)*(1 if a["direction"]=="IN" else -1)))
    # Same-day broker events retain ledger ordering; bank adjustments are treated
    # as end-of-day reconciliation. Validate end-of-day liquidity, no intraday inference.
    by_day={}
    for d,aid,delta in moves:
        if aid not in balances: raise ValueError("現金異動帳戶不存在")
        if d<assets[aid]["date"]: raise ValueError("現金異動不可早於銀行期初日期")
        by_day[(d,aid)]=by_day.get((d,aid),ZERO)+delta
    for (d,aid),delta in sorted(by_day.items()):
        balances[aid]+=delta; dates[aid]=d
        if balances[aid]<0: raise ValueError(f"{d} 銀行現金不足；請核對期初或實際收支")
    return balances,dates

def validate_household(m):
    for key in ("assets","actuals","cash_adjustments"):
        if not isinstance(m.get(key),list) or any(not isinstance(a,dict) for a in m[key]):
            raise ValueError(f"{key} 資料格式錯誤")
    seen=set(); names=set()
    for a in m["assets"]:
        check_row(a,["id","name","kind","value","date","source"])
        aid=clean_text(a["id"],"資產 ID"); name=clean_text(a["name"],"資產名稱")
        if aid in seen or name in names: raise ValueError("重複資產 ID 或名稱，請先核對")
        seen.add(aid); names.add(name)
        if a["kind"] not in ASSET_KINDS: raise ValueError("不支援的資產類別")
        num(a["value"],"家庭持有份額的毛額"); day(a["date"]);clean_text(a["source"],"資產來源")
    months=set()
    for b in m["actuals"]:
        check_row(b,["month",*FLOW_FIELDS])
        mo=clean_text(b["month"],"月份");day(mo+"-01")
        if mo in months: raise ValueError("同月實際收支重複")
        months.add(mo)
        for k in FLOW_FIELDS: num(b[k],k)
    ids=set(); fingerprints=set(); amap=_asset_map(m)
    for a in m["cash_adjustments"]:
        check_row(a,["id","asset_id","date","amount","direction","source"])
        ident=clean_text(a["id"],"銀行異動 ID")
        if ident in ids: raise ValueError("重複銀行異動 ID")
        ids.add(ident)
        if a["asset_id"] not in amap or amap[a["asset_id"]]["kind"] not in CASH_KINDS:
            raise ValueError("銀行異動須指向銀行現金／定存")
        if a["direction"] not in ("IN","OUT"): raise ValueError("銀行異動方向錯誤")
        source=clean_text(a["source"],"異動依據");amount=num(a["amount"],positive=True);d=day(a["date"])
        f=(a["asset_id"],d,a["direction"],amount,source)
        if f in fingerprints:raise ValueError("疑似重複銀行異動；不同交易請填不同對帳依據")
        fingerprints.add(f)
    cash_balances(m)

def save_asset(m,row):
    a=deepcopy(row); a.setdefault("id",uid())
    old=next((x for x in m["assets"] if x["id"]==a["id"]),None)
    linked=any(e.get("cash_asset_id")==a["id"] for e in m["events"]) or any(x["asset_id"]==a["id"] for x in m["cash_adjustments"])
    if old and linked and (old["date"]!=a["date"] or num(old["value"])!=num(a["value"]) or old["kind"]!=a["kind"]):
        raise ValueError("已有銀行異動，不能覆蓋期初欄位；請登記實際收支／對帳差額")
    def apply(n):
        n["assets"]=[x for x in n["assets"] if x["id"]!=a["id"]]+[a]
    return commit(m,"更新家庭資產",apply,{"id":a["id"],"before":old})

def remove_asset(m,aid):
    record=next((x for x in m["assets"] if x["id"]==aid),None)
    if record is None: raise ValueError("資產不存在")
    return commit(m,"刪除家庭資產",lambda n:n.update(assets=[a for a in n["assets"] if a["id"]!=aid]),record)

def add_cash_adjustment(m,row):
    a=deepcopy(row);a.setdefault("id",uid())
    return commit(m,"銀行非券商收支",lambda n:n["cash_adjustments"].append(a),a["id"])

def actual_summary(row):
    s=budget_summary(row)
    return dict(s,actual_cash_flow=s["remaining"]+num(row["annual_reserve"]))

def household_summary(m):
    r=replay(m)
    balances,dates=cash_balances(m)
    assets=[]
    for a in m["assets"]:
        assets.append(dict(a,marked_value=balances.get(a["id"],num(a["value"])),
                           marked_date=dates.get(a["id"],a["date"])))
    external=sum((a["marked_value"] for a in assets),ZERO)
    liabilities=sum((num(l["balance"]) for l in m["loans"]),ZERO)
    bank=sum(balances.values(),ZERO)
    amap=_asset_map(m)
    liquid_cash=sum((balances[k] for k in balances if amap[k]["kind"]=="銀行活存"),ZERO)
    # Never add loan collateral snapshot: it is reference information, not another asset.
    gross=None if r["nav"] is None else r["nav"]+external
    dates_all=[a["marked_date"] for a in assets]+[l["date"] for l in m["loans"]]+([r["as_of"]] if m["accounts"] else [])
    return dict(investment=r,assets=assets,external_assets=external,bank_cash=bank,liquid_cash=liquid_cash,
        registered_gross=gross,registered_debt=liabilities,
        registered_net=None if gross is None else gross-liabilities,
        financial_gross=None if r["nav"] is None else r["nav"]+bank,
        monthly_debt=sum((num(l["monthly"]) for l in m["loans"]),ZERO),
        oldest=min(dates_all) if dates_all else None,newest=max(dates_all) if dates_all else None)
