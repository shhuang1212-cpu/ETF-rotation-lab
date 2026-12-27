"""Phase 2.1: deterministic research signals and unexecuted trade drafts.
Market history is a separate, explicitly supplied adjusted-price series. Never use ledger
marks for statistical history, or adjusted prices for order quantities.
"""
import csv,io,math,json,hashlib,statistics
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D, ROUND_FLOOR
from collections import defaultdict
from .ledger import num,day,symbol,clean_text,ZERO,commit,uid,stringify,replay

ROLES=("CORE","SAT","LEVERAGED","BUFFER")
METHODS=("PRICE","BIAS")
MAX_ROWS=50000
DEMO_TICKERS=("MOCK1","MOCK2","MOCKL","MOCKB")
def policy_defaults():
    return dict(pool=[],method="PRICE",week_weight="65",month_weight="35",
        bias_years=5,hot="1",cold="-1",deep="-2",dca_trigger="-0.5",
        base_budget="20000",extra_budget="10000",step_pct="10",buffer_floor="10",
        lever_cap="15",min_trade="1000",fee_pct="0.15",sell_tax_pct="0.1",
        stale_days=7,anchor="2026-12-24",dca_day=5,max_rotation_sessions=15)
def demo_policy():
    return dict(policy_defaults(),pool=[
        dict(symbol="MOCK1",role="CORE",target="40",floor="20",reference=""),
        dict(symbol="MOCK2",role="SAT",target="25",floor="0",reference=""),
        dict(symbol="MOCKL",role="LEVERAGED",target="5",floor="0",reference="MOCK1"),
        dict(symbol="MOCKB",role="BUFFER",target="30",floor="10",reference="")])
def rotation_state(m):
    x=m.get("rotation_plan",{})
    return dict(policy=dict(policy_defaults(),**deepcopy(x.get("policy",{}))),drafts=deepcopy(x.get("drafts",[])))

def _signed(x,name):
    # Bounded finite signed threshold.
    try:
        if isinstance(x,bool):raise ValueError()
        z=D(str(x))
        if not z.is_finite() or abs(z)>10:raise ValueError()
        return z
    except Exception:raise ValueError(name+"須為 -10 至 10 內數字") from None

def validate_policy(p):
    if not isinstance(p,dict) or set(p)!=set(policy_defaults()):raise ValueError("策略欄位錯誤")
    pool=p["pool"]
    if not isinstance(pool,list) or len(pool)>30:raise ValueError("策略池最多30個標的")
    symbols=set();buffers=0;target=ZERO;lever=ZERO
    for r in pool:
        if not isinstance(r,dict) or set(r)!={"symbol","role","target","floor","reference"}:raise ValueError("標的欄位錯誤")
        s=symbol(r["symbol"])
        if s in symbols:raise ValueError("標的重複")
        if s!=r["symbol"]:raise ValueError("標的請保留前導零並大寫")
        symbols.add(s)
        if r["role"] not in ROLES:raise ValueError("標的角色錯誤")
        t=num(r["target"]);f=num(r["floor"])
        if not 0<=f<=t<=100:raise ValueError("底倉不可高於目標比例")
        target+=t
        if r["role"]=="BUFFER":buffers+=1
        if r["role"]=="LEVERAGED":
            lever+=t
            if not r["reference"] or symbol(r["reference"])==s:raise ValueError("正二必須指定不同原型參考標的")
        elif r["reference"]!="":raise ValueError("只有正二可設定原型參考")
    for r in pool:
        if r["role"]=="LEVERAGED" and not any(x["symbol"]==r["reference"] and x["role"] in ("CORE","SAT") for x in pool):
            raise ValueError("正二參考須為池內原型／主題標的")
    if pool and (target!=100 or buffers!=1):raise ValueError("目標權重合計須100%，且須恰有一個戰術緩衝標的")
    for k in ("week_weight","month_weight","step_pct","buffer_floor","lever_cap","fee_pct","sell_tax_pct"):
        if num(p[k],k)>100:raise ValueError("百分比超出範圍")
    if num(p["week_weight"])+num(p["month_weight"])!=100 or min(num(p["week_weight"]),num(p["month_weight"]))<=0:raise ValueError("週月權重須各大於0且合計100%")
    if not 0<num(p["step_pct"])<=20:raise ValueError("單期單檔交易毛額上限須大於0且不超過20%")
    if num(p["lever_cap"])>20 or lever>num(p["lever_cap"]):raise ValueError("正二目標總權重不得超過設定上限（最高20%）")
    if pool and any(r["role"]=="BUFFER" and num(r["target"])<num(p["buffer_floor"]) for r in pool):raise ValueError("緩衝目標不得低於保留底線")
    if p["method"] not in METHODS:raise ValueError("S-Score模式錯誤")
    if not _signed(p["deep"],"深跌")<_signed(p["cold"],"低位")<0<_signed(p["hot"],"高位"):raise ValueError("門檻須深跌<低位<0<高位")
    if not -10<=_signed(p["dca_trigger"],"月存加碼")<0:raise ValueError("加碼門檻應為負")
    for k in ("base_budget","extra_budget","min_trade"):num(p[k],k)
    for k,lo,hi in [("bias_years",2,10),("stale_days",1,14),("dca_day",1,28),("max_rotation_sessions",1,26)]:
        if type(p[k])is not int or not lo<=p[k]<=hi:raise ValueError(k+"超出允許範圍")
    if date.fromisoformat(day(p["anchor"])).weekday()!=3:raise ValueError("雙週執行錨點須為星期四")
    if num(p["fee_pct"])>5 or num(p["sell_tax_pct"])>5:raise ValueError("費稅試算不得高於5%")
    return p

def validate_rotation(m):
    if "rotation_plan" not in m:return
    x=m["rotation_plan"]
    if not isinstance(x,dict) or set(x)!={"policy","drafts"}:raise ValueError("策略規劃格式錯誤")
    validate_policy(x["policy"])
    ds=x["drafts"]
    if not isinstance(ds,list) or len(ds)>300:raise ValueError("決策草稿最多300筆")
    ids=set();keys=set();trade_ids=set();events={e.get("id"):e for e in m["events"]}
    for a in ds:
        needed={"id","date","period","mode","account","policy_hash","market_hash","ledger_hash","status","note","legs","review_hash","matches"}
        if not isinstance(a,dict) or set(a)!=needed:raise ValueError("草稿資料錯誤")
        ident=clean_text(a["id"],"草稿ID")
        if ident in ids:raise ValueError("草稿ID重複")
        ids.add(ident);day(a["date"]);clean_text(a["period"],"週期");clean_text(a["account"],"券商帳戶");clean_text(a["note"],"備註",False,500)
        if a["mode"] not in ("DCA","ROTATE") or a["status"] not in ("待執行","稍後處理","已取消","已核對成交"):raise ValueError("草稿狀態錯誤")
        if a["status"]!="已取消":
            k=(a["account"],a["mode"],a["period"])
            if k in keys:raise ValueError("同帳戶同週期草稿重複")
            keys.add(k)
        for key in ("policy_hash","market_hash","ledger_hash","review_hash"):
            h=a[key]
            if not isinstance(h,str) or len(h)!=64 or any(c not in "0123456789abcdef" for c in h):raise ValueError("草稿版本驗證錯誤")
        if not isinstance(a["legs"],list) or not 1<=len(a["legs"])<=30:raise ValueError("草稿明細錯誤")
        for leg in a["legs"]:
            if not isinstance(leg,dict) or set(leg)!={"symbol","side","qty","price","gross","cost","reason"}:raise ValueError("草稿明細欄位錯誤")
            symbol(leg["symbol"])
            if leg["side"] not in ("BUY","SELL"):raise ValueError("買賣方向錯誤")
            q=num(leg["qty"],positive=True);price=num(leg["price"],positive=True)
            if q!=q.to_integral_value() or q*price!=num(leg["gross"],positive=True):raise ValueError("股數金額錯誤")
            num(leg["cost"]);clean_text(leg["reason"],"原因",False,500)
        if a["review_hash"]!=_hash(a["legs"]):raise ValueError("草稿明細雜湊不符")
        if not isinstance(a["matches"],list) or any(not isinstance(i,str) for i in a["matches"]) or len(set(a["matches"]))!=len(a["matches"]):raise ValueError("成交核對欄位錯誤")
        if a["status"]=="已核對成交" and not a["matches"]:raise ValueError("無成交不得標記完成")
        if a["status"]!="已核對成交" and a["matches"]:raise ValueError("未完成草稿不得綁定成交")
        if trade_ids.intersection(a["matches"]):raise ValueError("成交不可重複核銷")
        trade_ids.update(a["matches"])
        if a["matches"]:
            expected=defaultdict(lambda:ZERO);actual=defaultdict(lambda:ZERO)
            for leg in a["legs"]:expected[(leg["symbol"],leg["side"])]+=num(leg["qty"])
            for eid in a["matches"]:
                e=events.get(eid)
                if not e or e.get("account")!=a["account"] or e.get("date","")<a["date"] or e.get("kind") not in ("BUY","SELL"):
                    raise ValueError("已核銷草稿引用成交不存在或不符")
                actual[(e["symbol"],e["kind"])]+=num(e["quantity"])
            if actual!=expected:raise ValueError("已核銷草稿之成交股數／方向不可直接修改")

def save_rotation_policy(m,p):
    validate_policy(p);x=rotation_state(m);x["policy"]=deepcopy(p)
    return commit(m,"儲存ETF研究策略參數",lambda n:n.update(rotation_plan=x),policy_hash(p))
def _hash(obj):return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def policy_hash(p):return _hash(p)
def ledger_hash(m):
    x={k:m.get(k) for k in ("accounts","opening_positions","events","quotes","assets","loans","budgets","actuals","cash_adjustments","decision_plan","insurance_plan","risk_plan")}
    if "cashflow_plan" in m:x["cashflow_plan"]=m["cashflow_plan"]
    if "property_plan" in m:x["property_plan"]=m["property_plan"]
    if "tax_plan" in m:x["tax_plan"]=m["tax_plan"]
    if "retirement_plan" in m:x["retirement_plan"]=m["retirement_plan"]
    if "dwz_plan" in m:x["dwz_plan"]=m["dwz_plan"]
    return _hash(x)

def parse_market_csv(raw):
    """Strict UTF-8 CSV; date,symbol,close,adj_close,volume,source. Volume optional."""
    if not isinstance(raw,bytes) or not raw or len(raw)>8_000_000:raise ValueError("行情CSV須在8MB內")
    rd=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),strict=True)
    required={"date","symbol","close","adj_close","volume","source"}
    if not rd.fieldnames or set(rd.fieldnames)!=required or len(rd.fieldnames)!=6:raise ValueError("行情欄位須 date,symbol,close,adj_close,volume,source")
    rows=[];seen=set()
    for r in rd:
        if len(rows)>=MAX_ROWS:raise ValueError("行情最多50,000列")
        if None in r or any(v is None for v in r.values()):raise ValueError("行情欄位數不一致")
        dt=day(r["date"].strip());sy=symbol(r["symbol"])
        if date.fromisoformat(dt).weekday()>=5:raise ValueError("日線日期須為平日；交易所假日日曆未整合")
        key=(dt,sy)
        if key in seen:raise ValueError("同日標的行情重複")
        seen.add(key)
        price=num(r["close"],positive=True);adj=num(r["adj_close"],positive=True)
        vol=None if not r["volume"].strip() else num(r["volume"])
        rows.append(dict(date=dt,symbol=sy,close=stringify(price),adj_close=stringify(adj),
            volume=None if vol is None else stringify(vol),source=clean_text(r["source"],"行情來源")))
    if not rows:raise ValueError("行情CSV無資料")
    return sorted(rows,key=lambda r:(r["symbol"],r["date"]))

def demo_market(as_of):
    """Clearly fictional daily series; deterministic, no real tickers/prices."""
    end=date.fromisoformat(day(as_of))-timedelta(days=1);start=end-timedelta(days=365*8+50)
    out=io.StringIO();w=csv.writer(out);w.writerow(["date","symbol","close","adj_close","volume","source"])
    i=0
    while start<=end:
        if start.weekday()<5:
            for j,sy in enumerate(DEMO_TICKERS):
                trend=100+(.022 if j==3 else .05+j*.018)*i
                swing=(3 if j==3 else 14+j*4)*math.sin(i/(65+j*14)+j)
                price=max(5,trend+swing+(1 if j==3 else 4)*math.cos(i/18+j))
                volume=int(50000+j*10000+15000*(1+math.sin(i/19+j)))
                w.writerow([start.isoformat(),sy,f"{price:.2f}",f"{price:.2f}",volume,"虛構資料"])
            i+=1
        start+=timedelta(days=1)
    return out.getvalue().encode("utf-8-sig")

def _z(values):
    if len(values)<2:return None
    sd=statistics.stdev(values)
    if sd<=1e-12:return None
    return (values[-1]-statistics.mean(values))/sd
def _period_end(d,kind):
    if kind=="W":return d+timedelta(days=(4-d.weekday())%7)
    n=(d.replace(day=28)+timedelta(days=4)).replace(day=1)
    return n-timedelta(days=1)
def _series(rows,kind,cutoff):
    groups=defaultdict(list)
    for r in rows:
        d=date.fromisoformat(r["date"])
        if d.weekday()>=5:continue
        e=_period_end(d,kind) if kind!="D" else d
        if e<cutoff:groups[e].append(r)
    vals=[]
    for e,ls in sorted(groups.items()):
        last=ls[-1]
        # Calendar proxy; long holiday weeks/month ends require separately verified data.
        if (e-date.fromisoformat(last["date"])).days>(0 if kind=="D" else 4 if kind=="W" else 6):continue
        v=[float(x["volume"]) for x in ls if x["volume"] is not None]
        vals.append((e,last,float(last["adj_close"]),statistics.mean(v) if len(v)==len(ls) else None))
    return vals
def _contiguous(series,kind,n):
    if len(series)<n:return False
    x=series[-n:]
    if kind=="W":return all((b[0]-a[0]).days==7 for a,b in zip(x,x[1:]))
    if kind=="M":return all((b[0].year*12+b[0].month)-(a[0].year*12+a[0].month)==1 for a,b in zip(x,x[1:]))
    return True
def _level(series,kind,method,years):
    win=20
    hist=years*(52 if kind=="W" else 12)
    n=win if method=="PRICE" else win+hist-1
    if not _contiguous(series,kind,n):return None,None,None
    prices=[r[2] for r in series[-n:]]
    ma=statistics.mean(prices[-win:]);bias=prices[-1]/ma-1
    z=_z(prices[-win:]) if method=="PRICE" else _z([prices[i]/statistics.mean(prices[i-win+1:i+1])-1 for i in range(win-1,len(prices))])
    return z,ma,bias
def market_scores(rows,p,as_of):
    validate_policy(p);cutoff=date.fromisoformat(day(as_of))
    grouped=defaultdict(list)
    for r in rows:
        if r["date"]<as_of:grouped[r["symbol"]].append(r)
    result={}
    for cfg in p["pool"]:
        sy=cfg["symbol"];rs=sorted(grouped.get(sy,[]),key=lambda x:x["date"])
        if not rs:
            result[sy]=dict(symbol=sy,valid=False,reason="無可用行情",s=None,price=None);continue
        daily=_series(rs,"D",cutoff);weekly=_series(rs,"W",cutoff);monthly=_series(rs,"M",cutoff)
        w,wma,wb=_level(weekly,"W",p["method"],p["bias_years"])
        mo,mma,mb=_level(monthly,"M",p["method"],p["bias_years"])
        last=rs[-1];age=(cutoff-date.fromisoformat(last["date"])).days
        valid=w is not None and mo is not None and age<=p["stale_days"] and bool(weekly) and bool(monthly)
        # No partial current week/month. Prior completed bars never forward-filled across missing recent periods.
        expected_w=_period_end(cutoff-timedelta(days=1),"W")
        if expected_w>=cutoff:expected_w-=timedelta(days=7)
        expected_m=_period_end(cutoff-timedelta(days=1),"M")
        if expected_m>=cutoff:expected_m=cutoff.replace(day=1)-timedelta(days=1)
        valid=valid and weekly[-1][0]==expected_w and monthly[-1][0]==expected_m
        def volz(ss,kind):
            return _z([x[3] for x in ss[-20:]]) if _contiguous(ss,kind,20) and all(x[3] is not None for x in ss[-20:]) else None
        s=(w*float(num(p["week_weight"]))+mo*float(num(p["month_weight"])))/100 if valid else None
        result[sy]=dict(symbol=sy,valid=valid,reason="" if valid else "週月資料不足、零變異、期末缺漏或過期",
            s=s,z_w=w,z_m=mo,ma_w=wma,ma_m=mma,bias_w=wb,bias_m=mb,
            price=num(last["close"]),adj_price=num(last["adj_close"]),date=last["date"],
            week_date=weekly[-1][0].isoformat() if weekly else None,month_date=monthly[-1][0].isoformat() if monthly else None,
            volume_d=volz(daily,"D"),volume_w=volz(weekly,"W"),volume_m=volz(monthly,"M"),
            below_ma=bool(wma is not None and float(num(last["adj_close"]))<wma))
    return result

def schedule(p,as_of):
    t=date.fromisoformat(day(as_of));anchor=date.fromisoformat(p["anchor"])
    offset=(t-anchor).days%14;next_rotation=t+timedelta(days=(14-offset)%14)
    due=t.replace(day=p["dca_day"])
    return dict(rotation_due=offset==0,next_rotation=next_rotation.isoformat(),
        rotation_period=(t-timedelta(days=offset)).isoformat(),dca_due=t>=due,dca_date=due.isoformat(),dca_period=t.strftime("%Y-%m"))
def _leg(sy,side,budget,price,p,reason):
    fee=num(p["fee_pct"])/100;tax=num(p["sell_tax_pct"])/100 if side=="SELL" else ZERO
    factor=1+fee if side=="BUY" else D(1)
    q=(budget/(price*factor)).to_integral_value(rounding=ROUND_FLOOR)
    gross=q*price
    if q<=0 or gross<num(p["min_trade"]):return None
    return dict(symbol=sy,side=side,qty=stringify(q),price=stringify(price),gross=stringify(gross),
        cost=stringify(gross*(fee+tax)),reason=reason)
def _cost(leg):
    return num(leg["gross"])+num(leg["cost"]) if leg["side"]=="BUY" else num(leg["gross"])-num(leg["cost"])

def simulate(p,scores,qty,cash,budget,mode,locked=False,sell_block=(),leverage_block=False):
    """Pure hypothetical trade calculation. qty shares per pool symbol; cash is declared available.
    Never sells outside designated strategy pool or spends a household safety reserve."""
    validate_policy(p)
    if mode not in ("DCA","ROTATE"):raise ValueError("模式錯誤")
    cash=num(cash);budget=num(budget)
    rows={x["symbol"]:x for x in p["pool"]};notes=[];legs=[]
    if not rows:return dict(legs=[],notes=["策略池尚未儲存"],values={},weights={},after_weights={},allocated=ZERO,budget=ZERO,average=None)
    # Price for every asset required; no selective fallback.
    if any(not scores.get(s,{}).get("valid") for s in rows):
        return dict(legs=[],notes=["策略池行情不完整；停止產生交易草稿"],values={},weights={},after_weights={},allocated=ZERO,budget=ZERO,average=None)
    values={s:num(qty.get(s,0))*scores[s]["price"] for s in rows}
    total=sum(values.values(),ZERO)
    weights={s:(v/total*100 if total>0 else ZERO) for s,v in values.items()}
    risky={s for s in rows if rows[s]["role"]!="BUFFER"}
    rt=sum((values[s] for s in risky),ZERO)
    avg=(sum(float(values[s])*scores[s]["s"] for s in risky)/float(rt) if rt>0 else None)
    buf=next(s for s,r in rows.items() if r["role"]=="BUFFER")
    # DCA boosts cash budget only if the user supplies that extra budget; no borrowing.
    extreme=(avg is not None and avg<float(_signed(p["dca_trigger"],"加碼"))) or any(rows[s]["role"]=="CORE" and scores[s]["s"]<=float(_signed(p["cold"],"低位")) for s in risky)
    cap=max(ZERO,num(p["base_budget"])+(num(p["extra_budget"]) if extreme else ZERO))
    budget=min(budget,cash,cap) if mode=="DCA" else ZERO
    after=dict(values);invested=ZERO
    lever={s for s in rows if rows[s]["role"]=="LEVERAGED"}
    def lever_allowed(s):
        if s not in lever:return True
        ref=scores[rows[s]["reference"]]
        return not leverage_block and ref.get("below_ma",False) and scores[s]["s"]<=float(_signed(p["cold"],"低位"))
    def buy_room(s,denom):
        limit=max(ZERO,denom*num(rows[s]["target"])/100-after[s])
        if s in lever:
            limit=min(limit,max(ZERO,denom*num(p["lever_cap"])/100-sum((after[x] for x in lever),ZERO)))
        return limit
    if locked:
        notes.append("家庭風控未放行：不產生買賣草稿；資金保留，不自動買債券。");budget=ZERO
    elif mode=="DCA":
        # Use first the underweight low-score non-defensive assets; hot assets excluded.
        denom=total+budget*(1-num(p["fee_pct"])/100);left=budget;step=denom*num(p["step_pct"])/100 if total>0 else denom
        ranked=sorted(rows,key=lambda s:(s==buf,scores[s]["s"],s))
        for s in ranked:
            if s!=buf and (scores[s]["s"]>=float(_signed(p["hot"],"高位")) or not lever_allowed(s)):continue
            room=min(left,step,buy_room(s,denom))
            # Buy gross <= room; fees count against budget.
            leg=_leg(s,"BUY",room,scores[s]["price"],p,"新增資金優先補低位且低於目標權重")
            if leg:
                legs.append(leg);left-=_cost(leg);after[s]+=num(leg["gross"]);invested+=_cost(leg)
        notes.append("超跌額度啟用（仍受現金／預算上限）" if extreme else "基準額度")
        if left>0:notes.append("剩餘預算留在現金；不強制投入")
    elif total>0:
        step=total*num(p["step_pct"])/100
        hot=sorted((s for s in risky if scores[s]["s"]>=float(_signed(p["hot"],"高位")) and s not in sell_block),
            key=lambda s:(-scores[s]["s"],s))
        cold=sorted((s for s in risky if scores[s]["s"]<=float(_signed(p["cold"],"低位")) and lever_allowed(s)),key=lambda s:(scores[s]["s"],s))
        # One rotation pair per review. Prefer harvest; never round-trip buffer in same plan.
        pairs=[(s,buf,"過熱收割") for s in hot]+[(buf,s,"低位輪動") for s in cold]
        for src,dst,reason in pairs:
            if src in sell_block:continue
            floor=max(num(rows[src]["floor"]),num(p["buffer_floor"]) if src==buf else ZERO)
            excess=max(ZERO,after[src]-total*floor/100)
            if src!=buf:excess=min(excess,max(ZERO,after[src]-total*num(rows[src]["target"])/100))
            # Deep zone permits full step, first cold band half step.
            limit=step/2 if src==buf and scores[dst]["s"]>float(_signed(p["deep"],"深跌")) else step
            amount=min(limit,excess,buy_room(dst,total))
            # Conservative post-cost denominator: floor/cap rechecked after legs.
            sell=_leg(src,"SELL",amount,scores[src]["price"],p,reason)
            if not sell:continue
            buy=_leg(dst,"BUY",_cost(sell),scores[dst]["price"],p,reason+"（收款後）")
            if not buy:continue
            trial=dict(after);trial[src]-=num(sell["gross"]);trial[dst]+=num(buy["gross"])
            net=sum(trial.values(),ZERO)
            if net<=0 or trial[src]/net*100<floor or (sum(trial[x] for x in lever)/net*100>num(p["lever_cap"]) and sum(trial[x] for x in lever)/net>=sum(values[x] for x in lever)/total):continue
            if trial[dst]/net*100>num(rows[dst]["target"]):continue
            legs=[sell,buy];after=trial;notes.append("僅一組輪動；買進須確認賣出實際交割款，未假設成交。");break
    # Ensure actual post-deployment denominator respects buy target and step, not unspent cash.
    # Cash-funded drafts can be conservative: reject rather than silently overshoot.
    if mode=="DCA" and legs:
        deployed=sum(after.values(),ZERO)+budget-invested
        if deployed>0 and any(after[l["symbol"]]/deployed*100>num(rows[l["symbol"]]["target"]) or (total>0 and num(l["gross"])/deployed*100>num(p["step_pct"])) for l in legs):
            notes.append("實際部署後權重或單期步長超標；整批暫緩");legs=[];after=dict(values);invested=ZERO
    # Ensure DCA no lever cap violation after partial deployment (denominator is securities, not unspent budget).
    net=sum(after.values(),ZERO)
    if mode=="DCA" and any(l["symbol"] in lever for l in legs) and net>0 and sum(after[x] for x in lever)/net*100>num(p["lever_cap"]):
        notes.append("未投入現金不計入曝險分母，正二上限檢核未通過；整批暫緩");legs=[];after=values;invested=ZERO;net=total
    if not legs and not locked:notes.append("本期無可通過門檻及成本限制的草稿")
    weight_base=net+budget-invested if mode=="DCA" else net
    return dict(legs=legs,notes=notes,values=values,weights=weights,
        after_weights={s:(v/weight_base*100 if weight_base>0 else ZERO) for s,v in after.items()},allocated=invested,budget=budget,average=avg)

def ledger_preview(m,p,rows,as_of,account,mode,declared_cash,confirmed):
    """Read-only actual-ledger linked plan in fictional test environment."""
    from .decision import decision_snapshot
    h=decision_snapshot(m,as_of)
    r=replay(m,account);all_r=h["household"]["investment"];sched=schedule(p,as_of)
    pool={x["symbol"] for x in p["pool"]};qty={x["symbol"]:x["quantity"] for x in r["positions"] if x["symbol"] in pool}
    sell_block={x["symbol"] for x in h["policy"]["safe_positions"] if x["account"]==account}
    reasons=[]
    if h["status"]!="ready":reasons.append("家庭風控未達已核對且符合門檻")
    if any(f["code"] in ("ANNUAL_GAP","ANNUAL_DUE","ANNUAL_OVERDUE","CASHFLOW_POLICY") for f in h["flags"]):reasons.append("現金流或年度專款未通過，本期連動草稿鎖定")
    if not confirmed:reasons.append("未確認使用的現金未另有用途／限制")
    if h["pledge"]>0:reasons.append("有股票質押；本版僅契約風控及壓力試算，尚未驗證逐筆成交後維持率，禁止建立連動草稿")
    if h["risk"]["configured"] and h["risk"]["status"]!="ready":reasons.append("槓桿風險雷達未通過風控；防禦鎖定")
    if h["goal_risk"]>0 and mode=="ROTATE":reasons.append("既有非現金人生專款未逐筆映射，禁止賣出")
    if r["nav"] is None:reasons.append("券商估值缺漏")
    # No cross-account transfers. Protect cash included in household reserve.
    flow=h["flow"];room=ZERO if flow is None else max(ZERO,flow["remaining"]-h["funding_gap"])
    cash=min(num(declared_cash),max(ZERO,r["cash"]),room)
    if h["policy"]["broker_cash_eligible"]:
        cash=min(cash,max(ZERO,h["free_cash"]-h["expense"]*num(h["policy"]["runway_green"])) if h["expense"] else ZERO)
    if mode=="ROTATE" and any(x["symbol"] not in pool for x in r["positions"]):reasons.append("券商仍有池外持倉；輪動須完整盤點")
    scores=market_scores(rows,p,as_of)
    # Market sizing raw quote should agree with ledger mark at same date; require date/price match for held pool symbols.
    for pos in r["positions"]:
        if pos["symbol"] in pool:
            q=scores.get(pos["symbol"],{})
            if q.get("date")!=r["as_of"] or pos.get("price")!=q.get("price"):reasons.append("行情與帳本最新估值日期／價格不一致："+pos["symbol"])
    state=rotation_state(m);period=sched["dca_period"] if mode=="DCA" else sched["rotation_period"]
    if any((mode=="DCA" or x["account"]==account) and x["mode"]==mode and x["period"]==period and x["status"]!="已取消" for x in state["drafts"]):reasons.append("本月家庭存股／同帳戶輪動週期已有草稿")
    if any(x["account"]==account and x["status"] in ("待執行","稍後處理") for x in state["drafts"]):reasons.append("該帳戶尚有未結案草稿")
    if mode=="ROTATE" and sum(x["mode"]=="ROTATE" and x["date"][:4]==as_of[:4] and x["status"]!="已取消" for x in state["drafts"])>=p["max_rotation_sessions"]:reasons.append("年度輪動週期上限")
    # Tactical leverage entries remain research-only until dedicated exposure engine exists.
    plan=simulate(p,scores,qty,cash,cash,mode,locked=bool(reasons),sell_block=sell_block,leverage_block=True)
    plan.update(scores=scores,guard=reasons,schedule=sched,period=period,mode=mode,account=account,date=as_of,
        permitted=(not reasons and bool(plan["legs"]) and (sched["dca_due"] if mode=="DCA" else sched["rotation_due"])),
        policy_hash=policy_hash(p),market_hash=_hash(rows),ledger_hash=ledger_hash(m))
    return plan
def save_draft(m,p,rows,as_of,account,mode,cash,confirmed):
    if p!=rotation_state(m)["policy"]:raise ValueError("請先儲存正式研究參數")
    preview=ledger_preview(m,p,rows,as_of,account,mode,cash,confirmed)
    if not preview["permitted"]:raise ValueError("草稿未通過風控、時程或重複檢核")
    x=rotation_state(m)
    ident=uid();record=dict(id=ident,date=as_of,period=preview["period"],mode=mode,account=account,
        policy_hash=preview["policy_hash"],market_hash=preview["market_hash"],ledger_hash=preview["ledger_hash"],
        review_hash=_hash(preview["legs"]),status="待執行",note="",legs=preview["legs"],matches=[])
    x["drafts"].append(record)
    return commit(m,"建立未成交ETF行動草稿",lambda n:n.update(rotation_plan=x),ident)
def draft_status(m,did,status,note=""):
    if status not in ("稍後處理","已取消"):raise ValueError("狀態無效")
    x=rotation_state(m);d=next((a for a in x["drafts"] if a["id"]==did),None)
    if d is None or d["status"] not in ("待執行","稍後處理"):raise ValueError("草稿不可變更")
    d["status"]=status;d["note"]=clean_text(note,"備註",False,500)
    return commit(m,"更新ETF草稿狀態",lambda n:n.update(rotation_plan=x),did)
def reconcile_draft(m,did,event_ids):
    """Match confirmed journal trades by explicit ids and exact aggregate quantities; never insert trades."""
    x=rotation_state(m);d=next((a for a in x["drafts"] if a["id"]==did),None)
    if d is None or d["status"] not in ("待執行","稍後處理"):raise ValueError("草稿不可核銷")
    if not event_ids or len(event_ids)!=len(set(event_ids)):raise ValueError("請選擇不重複成交")
    used={i for a in x["drafts"] for i in a["matches"]}
    if used.intersection(event_ids):raise ValueError("成交已核銷")
    events={e["id"]:e for e in m["events"]};expected=defaultdict(lambda:ZERO);actual=defaultdict(lambda:ZERO)
    for l in d["legs"]:expected[(l["symbol"],l["side"])]+=num(l["qty"])
    for i in event_ids:
        e=events.get(i)
        if not e or e["account"]!=d["account"] or e["date"]<d["date"] or e["kind"] not in ("BUY","SELL"):raise ValueError("成交帳戶、日期或類型不符")
        actual[(e["symbol"],e["kind"])]+=num(e["quantity"])
    if actual!=expected:raise ValueError("成交標的、方向或總股數與草稿不符；保留待處理")
    d["status"]="已核對成交";d["matches"]=list(event_ids)
    return commit(m,"已核對ETF草稿與實際成交",lambda n:n.update(rotation_plan=x),did)

def reopen_draft(m,did,note):
    x=rotation_state(m);d=next((a for a in x["drafts"] if a["id"]==did),None)
    if d is None or d["status"]!="已核對成交":raise ValueError("草稿不可撤銷核對")
    note=clean_text(note,"撤銷核對原因",True,500)
    previous=list(d["matches"])
    d.update(status="稍後處理",note=note,matches=[])
    return commit(m,"撤銷ETF核銷（原成交不變）",lambda n:n.update(rotation_plan=x),{"id":did,"prior_matches":previous,"reason":note})
