"""Deterministic TWD cash and investment ledger. No UI, network or provider state."""
from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re
import uuid

D = Decimal
ZERO = D("0")
VERSION = 2
KINDS = {"BUY", "SELL", "DEPOSIT", "WITHDRAW", "DIVIDEND", "FEE", "TRANSFER", "SPLIT", "WATCH"}
EMOTIONS = ["🙂 普通", "😄 樂觀", "😐 冷靜", "😟 擔心", "😨 恐慌", "🔥 FOMO", "😤 懊惱"]
def num(value, name="數值", minimum=ZERO, positive=False):
    if isinstance(value, bool) or value is None: raise ValueError(f"{name} 未填或格式錯誤")
    try: n = D(str(value))
    except (InvalidOperation, ValueError): raise ValueError(f"{name} 需為數字") from None
    if not n.is_finite() or n < minimum or (positive and n <= ZERO) or abs(n)>D("1e15"):
        raise ValueError(f"{name} 超出允許範圍")
    return n
def day(v):
    if not isinstance(v,str): raise ValueError("日期需為 YYYY-MM-DD")
    try: result=date.fromisoformat(v)
    except ValueError: raise ValueError("日期需為 YYYY-MM-DD") from None
    if result.isoformat()!=v: raise ValueError("日期需為 YYYY-MM-DD")
    return v
def clean_text(v, label, required=True, limit=200):
    if not isinstance(v,str) or len(v)>limit or (required and not v.strip()):
        raise ValueError(f"{label} 未填或格式錯誤")
    return v.strip()
def symbol(v):
    s=clean_text(v,"標的代號",limit=25).upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,24}",s): raise ValueError("標的代號格式錯誤，請保留前導零")
    return s
def uid(): return uuid.uuid4().hex
def stringify(n): return format(n,"f")
def base_model(open_date):
    return {"schema_version":VERSION,"mode":"demo","opening_date":day(open_date),"accounts":[],
        "opening_positions":[],"events":[],"quotes":[],"budgets":[],"loans":[],"documents":[],"audit":[],
        "assets":[],"actuals":[],"cash_adjustments":[]}
def audit(model, action, detail):
    model["audit"].append({"at":datetime.now(timezone.utc).isoformat(),"action":action,"detail":detail})
def check_row(row, keys):
    if not isinstance(row,dict) or not set(keys)<=row.keys(): raise ValueError("資料欄位不完整")
def validate_structure(m):
    if not isinstance(m,dict) or type(m.get("schema_version")) is not int or m.get("schema_version")!=VERSION: raise ValueError("不支援的備份版本")
    if m.get("mode")!="demo": raise ValueError("此試用版僅允許模擬模式")
    day(m.get("opening_date"))
    for k in ("accounts","opening_positions","events","quotes","budgets","loans","documents","audit"):
        if not isinstance(m.get(k),list) or any(not isinstance(x,dict) for x in m[k]): raise ValueError(f"{k} 格式錯誤")
    ids=set()
    for a in m["accounts"]:
        check_row(a,["id","name","cash"])
        aid=clean_text(a["id"],"帳戶 ID")
        if aid in ids: raise ValueError("重複帳戶 ID")
        ids.add(aid); clean_text(a["name"],"帳戶名稱"); num(a["cash"],"期初現金")
    keys=set()
    for h in m["opening_positions"]:
        check_row(h,["account","symbol","quantity","cost","price"])
        key=(h["account"],symbol(h["symbol"]))
        if h["account"] not in ids or key in keys: raise ValueError("期初庫存帳戶錯誤或同帳戶標的重複")
        keys.add(key); num(h["quantity"],"期初股數",positive=True); num(h["cost"],"每股成本",positive=True); num(h["price"],"期初市價",positive=True)
    seen=set()
    for q in m["quotes"]:
        check_row(q,["date","symbol","price","source"])
        k=(day(q["date"]),symbol(q["symbol"]))
        if k[0]<m["opening_date"] or k in seen: raise ValueError("價格日期早於期初或同日標的重複")
        seen.add(k); num(q["price"],"收盤價",positive=True); clean_text(q["source"],"價格來源")
    months=set()
    for b in m["budgets"]:
        check_row(b,["month","salary","rent","other_income","living","other_expense","debt_service","annual_reserve"])
        mo=clean_text(b["month"],"月份")
        day(mo+"-01")
        if mo in months: raise ValueError("同月預算不得重複")
        months.add(mo)
        for k in ("salary","rent","other_income","living","other_expense","debt_service","annual_reserve"): num(b[k],k)
    li=set()
    for l in m["loans"]:
        check_row(l,["id","name","kind","balance","rate","monthly","date","collateral"])
        lid=clean_text(l["id"],"貸款 ID")
        if lid in li: raise ValueError("貸款 ID 重複")
        li.add(lid)
        clean_text(l["name"],"貸款名稱"); day(l["date"])
        if l["kind"] not in ("房貸","信貸","股票質押","保單質押","其他"): raise ValueError("貸款類型無效")
        num(l["balance"],"本金餘額"); num(l["monthly"],"月繳金額"); num(l["collateral"],"擔保品帳面值")
        if num(l["rate"],"年利率")>100: raise ValueError("年利率不得大於 100%")
        for k in ("institution","source"):
            if k in l: clean_text(l[k],k,False)
        if l.get("maturity"):day(l["maturity"])
    hashes=set()
    for doc in m["documents"]:
        check_row(doc,["sha256","kind","confirmed_at"])
        if not re.fullmatch(r"[a-f0-9]{64}",str(doc["sha256"])) or doc["sha256"] in hashes: raise ValueError("文件雜湊異常或重複")
        hashes.add(doc["sha256"])
    from .household import validate_household
    validate_household(m)
    from .decision import validate_plan
    validate_plan(m)
    from .insurance import validate_insurance
    validate_insurance(m)
    from .rotation import validate_rotation
    validate_rotation(m)
    from .risk import validate_risk
    validate_risk(m)
    from .cashflow import validate_cashflow
    validate_cashflow(m)
    from .property import validate_property
    validate_property(m)
    from .tax import validate_tax
    validate_tax(m)
    from .retirement import validate_retirement
    validate_retirement(m)
    from .dwz import validate_dwz
    validate_dwz(m)
    from .committee import validate_committee
    validate_committee(m)
    from .line_hub import validate_line
    validate_line(m)
    return ids

def replay(m, account=None):
    """Validate all events globally, then return account-scoped valuation.
    Daily return assumes external flows at start of day. Exact daily marks only;
    missing marks break the linked series; never infer splits or future prices.
    """
    ids=validate_structure(m)
    if account is not None and account not in ids: raise ValueError("找不到帳戶")
    cash={a["id"]:num(a["cash"]) for a in m["accounts"]}
    positions={}
    opening_marks={}
    for p in m["opening_positions"]:
        q=num(p["quantity"]); s=symbol(p["symbol"]); k=(p["account"],s)
        positions[k]=[q,q*num(p["cost"])]
        if s in opening_marks and opening_marks[s]!=num(p["price"]): raise ValueError("同一標的期初市價不一致")
        opening_marks[s]=num(p["price"])
    def scope(a): return account is None or a==account
    start=sum((v for a,v in cash.items() if scope(a)),ZERO)+sum((v[0]*opening_marks[s] for (a,s),v in positions.items() if scope(a)),ZERO)
    quotes={(q["date"],symbol(q["symbol"])):num(q["price"]) for q in m["quotes"]}
    event_ids=set(); refs=set(); by_date={}
    for e in m["events"]:
        check_row(e,["id","date","account","kind"])
        eid=clean_text(e["id"],"紀錄 ID"); d=day(e["date"])
        if eid in event_ids: raise ValueError("重複紀錄 ID")
        event_ids.add(eid)
        if d<m["opening_date"] or e["account"] not in ids or e["kind"] not in KINDS: raise ValueError("紀錄日期、帳戶或類型無效")
        ref=clean_text(e.get("ref",""),"成交序號",False)
        if ref:
            k=(e["account"],ref)
            if k in refs: raise ValueError("成交序號重複")
            refs.add(k)
        for key in ("reason","review","emotion","source","strategy","funding"):
            clean_text(e.get(key,""),key,False,1000)
        by_date.setdefault(d,[]).append(e)
    dates=sorted({m["opening_date"],*by_date,*[q[0] for q in quotes]})
    prior=start; unit=D("1"); peak=D("1"); linked=True; ever_funded=start>0; curve=[]; trades=[]; ledger_rows=[]
    realized=ZERO; dividends=ZERO; external=ZERO; fees=ZERO; latest_positions=[]
    for d in dates:
        flow=ZERO
        for e in by_date.get(d,[]):
            a=e["account"]; kind=e["kind"]; val=ZERO; pnl=None; roi=None; qty=None; price=None; s=""; cost_basis=None
            if kind in {"BUY","SELL","WATCH","SPLIT"}: s=symbol(e.get("symbol"))
            if kind in {"BUY","SELL"}:
                qty=num(e.get("quantity"),"成交股數",positive=True); price=num(e.get("price"),"成交價",positive=True)
                fee=num(e.get("fee",0),"手續費"); tax=num(e.get("tax",0),"交易稅"); gross=qty*price
                key=(a,s); old_q,old_cost=positions.get(key,[ZERO,ZERO])
                if kind=="BUY":
                    val=-(gross+fee+tax)
                    if cash[a]+val<0: raise ValueError(f"{d} {s} 買進現金不足；請先記錄入金或確認期初現金")
                    positions[key]=[old_q+qty,old_cost-val]
                else:
                    if qty>old_q: raise ValueError(f"{d} {s} 賣出股數超過該帳戶庫存")
                    cost_basis=old_cost if qty==old_q else old_cost*qty/old_q
                    val=gross-fee-tax
                    if val<0: raise ValueError("賣出稅費大於成交額")
                    positions[key]=[old_q-qty,old_cost-cost_basis]
                    pnl=val-cost_basis; roi=pnl/cost_basis*100 if cost_basis>0 else None
                    if scope(a): realized+=pnl
                if scope(a):
                    fees+=fee+tax
                    trades.append({"id":e["id"],"date":d,"account":a,"symbol":s,"kind":kind,
                       "quantity":qty,"price":price,"gross":gross,"signed":gross if kind=="BUY" else -gross,
                       "pnl":pnl,"roi":roi,"fee":fee,"tax":tax,"reason":e.get("reason",""),
                       "emotion":e.get("emotion",""),"review":e.get("review",""),"strategy":e.get("strategy",""),
                       "funding":e.get("funding",""),"ref":e.get("ref",""),"source":e.get("source","")})
            elif kind=="SPLIT":
                ratio=num(e.get("ratio"),"分割比例",positive=True)
                key=(a,s)
                if key not in positions or positions[key][0]<=0: raise ValueError("沒有需調整的庫存")
                positions[key][0]*=ratio
            elif kind=="WATCH":
                if scope(a): trades.append({"id":e["id"],"date":d,"account":a,"symbol":s,"kind":kind,
                    "quantity":ZERO,"price":None,"gross":ZERO,"signed":ZERO,"pnl":None,"roi":None,
                    "fee":ZERO,"tax":ZERO,"reason":e.get("reason",""),"emotion":e.get("emotion",""),
                    "review":e.get("review",""),"strategy":e.get("strategy",""),"funding":"","ref":e.get("ref",""),"source":e.get("source","")})
            else:
                amt=num(e.get("amount"),"金額",positive=True)
                if kind=="TRANSFER":
                    to=e.get("to")
                    if to not in ids or to==a: raise ValueError("轉帳帳戶無效")
                    val=-amt; cash[to]+=amt
                    if scope(a): flow-=amt
                    if scope(to): flow+=amt
                else:
                    val=amt if kind in {"DEPOSIT","DIVIDEND"} else -amt
                    if scope(a):
                        if kind in {"DEPOSIT","WITHDRAW"}: flow+=val
                        if kind=="DIVIDEND": dividends+=amt
                        if kind=="FEE": fees+=amt
            cash[a]+=val
            if cash[a]<0: raise ValueError(f"{d} 帳戶現金不足")
            if scope(a) or (kind=="TRANSFER" and scope(e.get("to"))):
                ledger_rows.append(dict(e,cash_effect=val))
        external+=flow
        equity=ZERO; missing=[]; latest_positions=[]
        for (a,s),(qty,cost) in positions.items():
            if qty<=0 or not scope(a): continue
            mark=quotes.get((d,s))
            if mark is None and d==m["opening_date"] and s in opening_marks and not any(e["kind"]=="SPLIT" and e.get("symbol")==s for e in by_date.get(d,[])):
                mark=opening_marks[s]
            value=qty*mark if mark is not None else None
            if value is None: missing.append(s)
            else: equity+=value
            latest_positions.append({"account":a,"symbol":s,"quantity":qty,"cost":cost,"avg_cost":cost/qty,
               "price":mark,"market_value":value,"unrealized":None if value is None else value-cost})
        free=sum((v for a,v in cash.items() if scope(a)),ZERO)
        nav=None if missing else equity+free
        denom=None if prior is None else prior+flow
        ret=None; dd=None
        if nav is None: linked=False
        elif denom is not None and denom>0 and linked:
            ever_funded=True; ret=nav/denom-1
            unit*=1+ret
            if unit<0: linked=False
            else: peak=max(peak,unit); dd=unit/peak-1
        elif denom==0 and nav==0 and linked: pass
        else: linked=False
        curve.append({"date":d,"cash":free,"equity":None if missing else equity,"nav":nav,
                      "external_flow":flow,"net_contribution":start+external,"twr":unit-1 if linked and ever_funded else None,
                      "drawdown":dd,"missing":sorted(set(missing))})
        prior=nav
    final=curve[-1]; nav=final["nav"]
    # BUY colors represent remaining current marked-to-cost price return (not realized).
    # Per-trade reference prices are not lot accounting; display as price-change only.
    lastdate=final["date"]
    for t in trades:
        if t["kind"]=="BUY":
            # Explicitly skip pre-split price comparisons rather than mix bases.
            split_after=any(e["kind"]=="SPLIT" and e["account"]==t["account"] and e.get("symbol")==t["symbol"] and e["date"]>=t["date"] for e in m["events"])
            mark=quotes.get((lastdate,t["symbol"]))
            t["price_change"]=None if split_after or mark is None else (mark/t["price"]-1)*100
        else: t["price_change"]=None
    mdds=[r["drawdown"] for r in curve if r["drawdown"] is not None]
    return {"curve":curve,"trades":trades,"ledger":ledger_rows,"positions":latest_positions,
            "cash_by_account":{a:v for a,v in cash.items() if scope(a)},"cash":final["cash"],"nav":nav,
            "net_contribution":start+external,"pnl":None if nav is None else nav-start-external,
            "realized":realized,"dividends":dividends,"fees":fees,
            "twr":final["twr"],"mdd":min(mdds) if linked and mdds else None,
            "as_of":lastdate,"missing":final["missing"],"linked":linked}

def commit(m, action, mutate, detail=""):
    nxt=deepcopy(m); mutate(nxt); replay(nxt); audit(nxt,action,detail); return nxt
def add_event(m,e):
    row=deepcopy(e); row.setdefault("id",uid())
    return commit(m,"新增紀錄",lambda n:n["events"].append(row),row["id"])
def add_account(m,name,cash):
    a={"id":uid(),"name":clean_text(name,"帳戶名稱"),"cash":stringify(num(cash,"期初現金"))}
    if any(q["name"]==a["name"] for q in m["accounts"]): raise ValueError("帳戶名稱重複")
    return commit(m,"新增帳戶",lambda n:n["accounts"].append(a),a["name"])
def upsert(m, table, row, key):
    before=next((deepcopy(x) for x in m[table] if tuple(x[k] for k in key)==tuple(row[k] for k in key)),None)
    def apply(n):
        n[table]=[x for x in n[table] if tuple(x[k] for k in key)!=tuple(row[k] for k in key)]
        n[table].append(deepcopy(row))
    return commit(m,"更新 "+table,apply,{"key":[row[k] for k in key],"before":before})
def remove_event(m,eid):
    if not any(e["id"]==eid for e in m["events"]): raise ValueError("查無紀錄")
    old=next(e for e in m["events"] if e["id"]==eid)
    if "cash_asset_id" in old: raise ValueError("銀行連動紀錄不可直接刪除；請新增反向異動並註明更正原因")
    return commit(m,"刪除紀錄",lambda n:n.update(events=[e for e in n["events"] if e["id"]!=eid]),deepcopy(old))
def budget_summary(b):
    income=sum((num(b[k]) for k in ("salary","rent","other_income")),ZERO)
    expense=sum((num(b[k]) for k in ("living","other_expense","debt_service","annual_reserve")),ZERO)
    return {"income":income,"expense":expense,"remaining":income-expense,"savings_rate":(income-expense)/income if income else None}
def export_model(m):
    replay(m)
    raw=json.dumps(m,ensure_ascii=False,indent=2,allow_nan=False).encode("utf-8")
    if len(raw)>5_000_000:raise ValueError("帳本超過 5 MB，停止儲存以避免無法還原")
    return raw
def migrate_model(m):
    if isinstance(m,dict) and type(m.get("schema_version")) is int and m.get("schema_version")==1:
        # No inference: preserve all prior ledger records, new categories remain empty.
        m=deepcopy(m)
        if any(k in m for k in ("assets","actuals","cash_adjustments")):
            raise ValueError("舊版備份包含未知新欄位")
        m.update(schema_version=VERSION,assets=[],actuals=[],cash_adjustments=[])
    replay(m)
    return m

def import_model(raw):
    if len(raw)>5_000_000: raise ValueError("備份超過 5 MB")
    m=json.loads(raw.decode("utf-8-sig"))
    return migrate_model(m)
def digest(b): return hashlib.sha256(b).hexdigest()

def demo_model():
    m=base_model("2026-12-21")
    m["accounts"]=[{"id":"A","name":"示範券商 A","cash":"100000"},{"id":"B","name":"示範券商 B","cash":"50000"}]
    for d,p in [("2026-12-21",100),("2026-12-22",95),("2026-12-23",105),("2026-12-24",120),("2026-12-25",118)]:
        m["quotes"].append({"date":d,"symbol":"DEMO","price":str(p),"source":"虛構測試價格"})
    m["events"]=[{"id":"demo-buy","date":"2026-12-21","account":"A","kind":"BUY","symbol":"DEMO","quantity":"1000","price":"100","fee":"0","tax":"0","emotion":"😐 冷靜","reason":"示範定期投入","strategy":"定期定額","source":"模擬"},
      {"id":"demo-buy2","date":"2026-12-22","account":"B","kind":"BUY","symbol":"DEMO","quantity":"200","price":"95","fee":"0","tax":"0","emotion":"🙂 普通","reason":"示範分批","strategy":"系統訊號","source":"模擬"},
      {"id":"demo-sell","date":"2026-12-24","account":"A","kind":"SELL","symbol":"DEMO","quantity":"1000","price":"120","fee":"0","tax":"0","emotion":"😄 樂觀","reason":"示範全部賣出，現金保留券商","strategy":"再平衡","source":"模擬"}]
    m["budgets"]=[{"month":"2026-12","salary":"120000","rent":"15000","other_income":"0","living":"48000","other_expense":"8000","debt_service":"25000","annual_reserve":"6000"}]
    m["assets"]=[{"id":"bank-demo","name":"示範活存","kind":"銀行活存","value":"500000","date":"2026-12-25","source":"虛構銀行快照"},
        {"id":"home-demo","name":"示範自住房","kind":"自住房產","value":"5000000","date":"2026-12-25","source":"虛構估值"}]
    m["loans"]=[{"id":"loan-demo","name":"示範房貸","kind":"房貸","balance":"3000000","rate":"2.2","monthly":"25000","date":"2026-12-25","collateral":"5000000"}]
    replay(m); return m
