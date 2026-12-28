"""Phase 2.8: isolated historical research. No ledger writes or broker operations."""
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D
from bisect import bisect_right,bisect_left
from collections import defaultdict
import csv,io,hashlib,json,math
import numpy as np
from . import rotation as rot
from .ledger import day,symbol,num

VERSION="backtest-v1"
GRID_SIZE=5
MIN_IS=504
MIN_OOS=252
DEMO_SEED=2801227
EPS=1e-7

def hash_obj(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def demo_csv(today):
    """Fictional correlated regimes, NOT historical market prices."""
    t=date.fromisoformat(day(today));end=t-timedelta(days=1);start=end-timedelta(days=365*13+365)
    dates=[];v=start
    while v<=end:
        if v.weekday()<5:dates.append(v.isoformat())
        v+=timedelta(days=1)
    rng=np.random.default_rng(DEMO_SEED);n=len(dates);noise=rng.standard_normal((n,4))
    # Artificial repeating expansion, contraction, recovery regimes; no actual crisis labels.
    i=np.arange(n);cycle=i%780
    drift=np.where(cycle<450,.0008,np.where(cycle<570,-.0024,.0015))
    vol=np.where((cycle>=450)&(cycle<570),.022,.009)
    market=np.clip(drift+vol*noise[:,0],-.18,.18)
    sat=np.clip(.00015+1.12*market+.007*noise[:,1],-.25,.25)
    lev=np.clip(2*market-.00012+.001*noise[:,2],-.6,.6)
    bond=np.clip(.000085-.035*market+.0011*noise[:,3],-.03,.03)
    px=100*np.cumprod(1+np.array([market,sat,lev,bond]).T,axis=0)
    out=io.StringIO();w=csv.writer(out);w.writerow(["date","symbol","close","adj_close","volume","source"])
    for dt,ps in zip(dates,px):
        for sy,v in zip(rot.DEMO_TICKERS,ps):w.writerow([dt,sy,f"{v:.8f}",f"{v:.8f}","","虛構多空資料"])
    return out.getvalue().encode("utf-8-sig")

def params(p,threshold,step,core_floor=None):
    q=deepcopy(p)
    t=D(str(threshold));s=D(str(step))
    if not t.is_finite() or not D(".2")<=t<=D("4"):raise ValueError("研究門檻須在0.2–4σ")
    q.update(hot=str(t),cold=str(-t),deep=str(-t-1),step_pct=str(s))
    if core_floor is not None:
        for x in q["pool"]:
            if x["role"]=="CORE":x["floor"]=str(core_floor)
    rot.validate_policy(q);return q

def _bounded(v,lo,hi,label):
    try:v=float(v)
    except (TypeError,ValueError,OverflowError):raise ValueError(label+"格式錯誤") from None
    if not math.isfinite(v) or not lo<=v<=hi:raise ValueError(label+"超出範圍")
    return v

def prepare(rows,p,benchmark):
    rot.validate_policy(p)
    if not p["pool"] or len(p["pool"])>10:raise ValueError("回測池需1–10檔，且含一個緩衝標的")
    benchmark=symbol(benchmark);syms=[x["symbol"] for x in p["pool"]]
    symbols=list(dict.fromkeys(syms+[benchmark]));by={s:{} for s in symbols}
    for row in rows:
        sy=row["symbol"]
        if sy not in by:continue
        dt=day(row["date"])
        if date.fromisoformat(dt).weekday()>=5 or dt in by[sy]:raise ValueError("日期/標的重複或非平日")
        adj=_bounded(row["adj_close"],1e-12,1e12,"還原價");raw=_bounded(row["close"],1e-12,1e12,"原始價")
        by[sy][dt]=dict(row,adj_close=str(adj),close=str(raw))
    if any(not by[s] for s in symbols):raise ValueError("缺少標的或基準完整行情")
    start=max(min(by[s]) for s in symbols);end=min(max(by[s]) for s in symbols)
    if start>end:raise ValueError("標的無共同歷史期間")
    dates=sorted(x for x in by[symbols[0]] if start<=x<=end)
    if len(dates)<2:raise ValueError("共同交易日不足")
    ds=[date.fromisoformat(x) for x in dates]
    if any((b-a).days>14 for a,b in zip(ds,ds[1:])):raise ValueError("交易日資料出現超過14天缺口")
    for sy in symbols:
        if set(dates)!={x for x in by[sy] if start<=x<=end}:raise ValueError(f"{sy} 共同區間的交易日不一致；不前填、不刪除缺日，請補齊同市場資料")
    # Earlier history common to all; no selectivity by ticker inception.
    raw={s:[D(by[s][x]["close"]) for x in dates] for s in symbols}
    adj={s:[float(by[s][x]["adj_close"]) for x in dates] for s in symbols}
    full={s:[by[s][x] for x in dates] for s in syms}
    periods={}
    for s in syms:
        periods[s]={k:rot._series(full[s],k,ds[-1]+timedelta(days=1)) for k in ("W","M")}
    canonical=[by[s][x] for s in symbols for x in dates]
    return dict(dates=dates,ds=ds,raw=raw,adj=adj,pool=syms,benchmark=benchmark,periods=periods,
                data_hash=hash_obj(canonical),first=start,last=end)

def _score_at(m,p,i,cache):
    """Signal as of close i, strictly prior to next common trading day's execution.
    Same _level and complete period gates as Phase2.1. Volume diagnostic not used by rule.
    """
    dt=m["ds"][i];cutoff=dt+timedelta(days=1);out={}
    expected_w=rot._period_end(dt,"W")
    if expected_w>=cutoff:expected_w-=timedelta(days=7)
    expected_m=rot._period_end(dt,"M")
    if expected_m>=cutoff:expected_m=cutoff.replace(day=1)-timedelta(days=1)
    for sy in m["pool"]:
        vals=[]
        for k in ("W","M"):
            ser=m["periods"][sy][k]
            n=bisect_left([x[0] for x in ser],cutoff)
            key=(sy,k,n,p["method"],p["bias_years"])
            if key not in cache:cache[key]=rot._level(ser[:n],k,p["method"],p["bias_years"])
            z,ma,bias=cache[key];vals.append((z,ma,bias,ser[n-1][0] if n else None))
        (w,wma,wb,wd),(mo,mma,mb,md)=vals
        valid=w is not None and mo is not None and wd==expected_w and md==expected_m
        out[sy]=dict(valid=valid,s=(w*float(p["week_weight"])+mo*float(p["month_weight"]))/100 if valid else None,
                     price=m["raw"][sy][i],below_ma=wma is not None and m["adj"][sy][i]<wma,z_w=w,z_m=mo,
                     week_date=wd.isoformat() if wd else None,month_date=md.isoformat() if md else None,date=m["dates"][i])
    return out

def window(m,p,start,end,ratio=.7):
    """Exact requested date range, use earlier common history only for warmup."""
    day(start);day(end)
    ratio=_bounded(ratio,.01,.99,"樣本內比例")
    if start<m["first"] or end>m["last"] or start>end:raise ValueError("回測須位於共同歷史範圍")
    a=bisect_left(m["dates"],start);b=bisect_right(m["dates"],end)-1
    if a>=b:raise ValueError("回測期太短")
    # First day requires fully formed scores as of its close for fair availability.
    if not all(x["valid"] for x in _score_at(m,p,a,{}).values()):
        raise ValueError("起始日缺完整週/月資料或變異，請保留20個月以上預熱；乖離率模式需更長")
    count=b-a+1;k=a+int(count*ratio)-1
    if k-a+1<MIN_IS or b-k<MIN_OOS:raise ValueError("樣本內至少504、樣本外至少252個共同交易日")
    return a,b,k

def events(m,p,a,b):
    """Signal at checked close; execute strictly on following common trading session.
    Holiday dates advance to first available market session; never infer missing quotes.
    """
    ds=m["ds"];due={}
    begin=ds[a];finish=ds[b]
    anchor=date.fromisoformat(p["anchor"]);q=begin+timedelta(days=(-(begin-anchor).days)%14)
    while q<=finish:
        i=bisect_left(ds,q,a,b+1)
        if i<b:due.setdefault(i,set()).add("ROTATE")
        q+=timedelta(days=14)
    q=begin.replace(day=1)
    while q<=finish:
        d=q.replace(day=p["dca_day"])
        if d>=begin:
            i=bisect_left(ds,d,a,b+1)
            if i<b and ds[i].month==d.month:due.setdefault(i,set()).add("DCA")
        q=(q.replace(day=28)+timedelta(days=4)).replace(day=1)
    return due

def signals(m,p,a,b):
    cache={};return {i:(k,_score_at(m,p,i,cache)) for i,k in events(m,p,a,b).items()}

def _values(q,m,i):
    return {s:q[s]*m["adj"][s][i] for s in q}
def _guard_rotation(p,before,after,src,dst):
    total=sum(before.values());net=sum(after.values())
    if net<=0 or total<=0:return False
    configs={x["symbol"]:x for x in p["pool"]};cfg=configs[src]
    floor=max(float(cfg["floor"]),float(p["buffer_floor"]) if cfg["role"]=="BUFFER" else float(cfg["target"]))
    if after[src]/net*100+1e-9<floor or after[dst]/net*100>float(configs[dst]["target"])+1e-9:return False
    lever=[s for s,x in configs.items() if x["role"]=="LEVERAGED"]
    new=sum(after[s] for s in lever)/net*100;old=sum(before[s] for s in lever)/total*100
    return new<=float(p["lever_cap"])+1e-9 or new<old-1e-9

def run(m,p,a,b,signal_map,capital=1000000,monthly=0,slippage=.05,rf=0,benchmark=False):
    """Total-return fractional units; Phase2.1 sizing at raw signal close,
    converted to adjusted units. Fill next close on fixed signal quantity, cap
    spending and reject limit-violating pairs. Assumed immediate sale proceeds;
    no margin, no broker orders, no pure raw-share replay.
    """
    rot.validate_policy(p)
    capital=_bounded(capital,1000,1e10,"初始本金");monthly=_bounded(monthly,0,1e8,"每月新增資金")
    slippage=_bounded(slippage,0,5,"滑價")/100;rf=_bounded(rf,0,20,"無風險利率")
    fee=float(p["fee_pct"])/100;tax=float(p["sell_tax_pct"])/100;buy_rate=fee+slippage;sell_rate=fee+tax+slippage
    syms=[m["benchmark"]] if benchmark else m["pool"]
    qty={s:0. for s in syms};cash=capital;nav=capital;index=1.;records=[];trades=[];turns=defaultdict(int);pending=[];costs=0.
    configs={x["symbol"]:x for x in p["pool"]}
    buf=next(x["symbol"] for x in p["pool"] if x["role"]=="BUFFER")
    weights={s:float(configs[s]["target"])/100 for s in syms} if not benchmark else {syms[0]:1.}
    if not benchmark:
        for s in syms:
            if configs[s]["role"]=="LEVERAGED":weights[buf]+=weights[s];weights[s]=0. # no unconditional lever entry
    monthly_signals={i for i,ks in events(m,p,a,b).items() if "DCA" in ks}

    def apply(i,items,mode,signal,budget=0.):
        nonlocal qty,cash,costs
        trial=qty.copy();c=cash;ls=[];before=_values(qty,m,i);left=min(cash,budget) if mode=="DCA" else 0.
        for sy,side,wanted in items:
            price=m["adj"][sy][i]
            if side=="SELL":
                gross=min(wanted*price,trial[sy]*price);friction=gross*sell_rate
                if gross+EPS<float(p["min_trade"]):return False
                trial[sy]=max(0.,trial[sy]-gross/price);c+=gross-friction
            else:
                # Rotation must use its own net proceeds rather than the idle DCA balance.
                available=max(0.,c-(cash if mode=="ROTATE" else 0.))
                if mode=="DCA":available=min(available,left)
                gross=min(wanted*price,available/(1+buy_rate));friction=gross*buy_rate
                if gross+EPS<float(p["min_trade"]) and mode!="INIT":return False
                if gross<=EPS:continue
                trial[sy]+=gross/price;c-=gross+friction
                if mode=="DCA":left=max(0.,left-gross-friction)
            ls.append(dict(date=m["dates"][i],signal_date=m["dates"][signal] if signal is not None else None,symbol=sy,side=side,mode=mode,gross=gross,cost=friction,price_adj=price))
        after=_values(trial,m,i)
        if c<-.0001 or any(not math.isfinite(v) for v in trial.values()):raise ValueError("成交試算現金不足或數值溢出")
        if mode=="ROTATE":
            if len(ls)!=2 or not _guard_rotation(p,before,after,ls[0]["symbol"],ls[1]["symbol"]):return False
            limit=float(p["step_pct"])/100
            if ls[0]["symbol"]==buf and signal_map[signal][1][ls[1]["symbol"]]["s"]>float(p["deep"]):limit/=2
            if any(x["gross"]>sum(before.values())*limit+EPS for x in ls):return False
        if mode=="DCA" and not benchmark:
            securities=sum(after.values());denom=securities+left
            if any(after[x["symbol"]]/max(denom,EPS)*100>float(configs[x["symbol"]]["target"])+1e-9 for x in ls):return False
            if any(x["gross"]>denom*float(p["step_pct"])/100+EPS for x in ls) and sum(before.values())>0:return False
            if any(configs[x["symbol"]]["role"]=="LEVERAGED" for x in ls) and sum(after[s] for s in syms if configs[s]["role"]=="LEVERAGED")/max(securities,EPS)*100>float(p["lever_cap"])+1e-9:return False
        if not ls:return False
        qty=trial;cash=max(0.,c);costs+=sum(x["cost"] for x in ls);trades.extend(ls)
        return True

    for i in range(a,b+1):
        flow=0.;rotation_gross=0.;pre_nav=sum(_values(qty,m,i).values())+cash
        if i==a:
            init=[(s,"BUY",capital*w/(1+buy_rate)/m["adj"][s][i]) for s,w in weights.items() if w>0]
            apply(i,init,"INIT",None)
        for mode,legs,signal,budget in pending:
            if mode=="DCA":
                flow+=monthly;cash+=monthly
                if benchmark:
                    budget=cash;s=syms[0];legs=[(s,"BUY",cash/(1+buy_rate)/m["adj"][s][i])] if cash>0 else []
            if mode=="ROTATE" and turns[m["dates"][signal][:4]]>=p["max_rotation_sessions"]:continue
            before=len(trades)
            if legs and apply(i,legs,mode,signal,budget) and mode=="ROTATE":
                turns[m["dates"][signal][:4]]+=1
                rotation_gross+=sum(x["gross"] for x in trades[before:])/2
        pending=[]
        val=sum(_values(qty,m,i).values())+cash
        daily=(pre_nav/nav)*(val/(pre_nav+flow))-1 # close flow; trade costs incurred after flow
        if val<=0 or not math.isfinite(val) or daily<=-1:raise ValueError("回測資產或報酬超出可計算範圍")
        index*=1+daily;nav=val
        records.append(dict(date=m["dates"][i],nav=nav,index=index,ret=daily,flow=flow,rotation_gross=rotation_gross,cash=cash,cost=costs))
        if i>=b:continue
        if benchmark:
            if i in monthly_signals:pending.append(("DCA",[],i,0.))
            continue
        if i not in signal_map:continue
        modes,sc=signal_map[i]
        actual={s:str(qty[s]*m["adj"][s][i]/float(m["raw"][s][i])) for s in syms}
        # Signal uses already-observed closing raw quotes only; synthetic unit conversion
        # preserves economic value across split / dividend adjustments.
        for mode in ("DCA","ROTATE"):
            if mode not in modes:continue
            if mode=="DCA" and monthly==0 and cash<float(p["min_trade"]):continue
            out=rot.simulate(p,sc,actual,str(cash+monthly if mode=="DCA" else cash),str(cash+monthly if mode=="DCA" else 0),mode)
            legs=[(x["symbol"],x["side"],float(x["gross"])/m["adj"][x["symbol"]][i]) for x in out["legs"]]
            # On a shared date DCA executes first; same-date rotation rechecks at fill.
            pending.append((mode,legs,i,float(out["budget"])))
    return dict(records=records,trades=trades,metrics=performance(records,rf),costs=costs,turns=dict(turns),
                contributions=sum(x["flow"] for x in records),capital=capital)

def performance(rows,rf=0):
    if len(rows)<2:raise ValueError("績效區間不足")
    a=np.array([x["ret"] for x in rows]);index=np.concatenate(([1.],np.cumprod(1+a)))
    years=len(a)/252;peak=np.maximum.accumulate(index);dd=index/peak-1
    total=float(index[-1]-1);cagr=float(index[-1]**(1/years)-1)
    sd=float(a.std(ddof=1));excess=(1+rf/100)**(1/252)-1
    sharpe=float((a.mean()-excess)/sd*math.sqrt(252)) if sd>1e-12 else None
    mdd=float(-dd.min());valley=int(dd.argmin());top=int(np.argmax(index[:valley+1]))
    rec=next((j for j in range(valley+1,len(index)) if index[j]>=index[top]-1e-12),None) if valley else 0
    return dict(total=total,cagr=cagr,mdd=mdd,sharpe=sharpe,calmar=cagr/mdd if mdd>1e-12 else None,
                volatility=sd*math.sqrt(252),turnover=float(sum(x["rotation_gross"] for x in rows)/max(np.mean([x["nav"] for x in rows]),EPS)/years),
                drawdown=[float(x) for x in dd[1:]],peak_date=rows[max(0,top-1)]["date"],trough_date=rows[max(0,valley-1)]["date"],
                recovery_sessions=None if rec is None else rec-valley,underwater_sessions=(len(index)-1-top if rec is None else rec-top),
                n=len(a))

def split_metrics(result,train_end,rf=0):
    rows=result["records"];left=[x for x in rows if x["date"]<=train_end];right=[x for x in rows if x["date"]>train_end]
    return performance(left,rf),performance(right,rf)

def annual(result):
    groups=defaultdict(list)
    for x in result["records"]:groups[x["date"][:4]].append(x["ret"])
    return {k:float(np.prod(1+np.array(v))-1) for k,v in groups.items()}

def _axes(center,delta,lo,hi):
    # Always keep exact center; remove clipped duplicate points.
    return sorted({round(max(lo,min(hi,center+i*delta)),8) for i in range(-2,3)})

def train_grid(m,p,a,k,capital,monthly,slippage,rf):
    """IS only; each candidate used the same historical period and schedule.
    Threshold symmetric, deep=-(threshold+1); other parameters fixed.
    """
    center=float(p["hot"]);step=float(p["step_pct"])
    xs=_axes(center,.2,.2,4);ys=_axes(step,2.5,.1,20)
    sm=signals(m,p,a,k)
    grid=[]
    for y in ys:
        for x in xs:
            q=params(p,x,y);z=run(m,q,a,k,sm,capital,monthly,slippage,rf)
            grid.append(dict(threshold=x,step=y,**{k:z["metrics"][k] for k in ("sharpe","cagr","mdd","turnover")}))
    ix=xs.index(round(center,8));iy=ys.index(round(step,8))
    nearby=[x for x in grid if abs(xs.index(x["threshold"])-ix)<=1 and abs(ys.index(x["step"])-iy)<=1]
    center_row=next(x for x in grid if x["threshold"]==xs[ix] and x["step"]==ys[iy]);v=[x["sharpe"] for x in nearby]
    edge=ix in (0,len(xs)-1) or iy in (0,len(ys)-1);std=drop=None
    if all(x is not None for x in v):std=float(np.std(v,ddof=0));drop=float(max(0,center_row["sharpe"]-min(v)))
    return dict(x=xs,y=ys,rows=grid,center=center_row,nearby_std=std,max_drop=drop,edge=edge,
                plateau=not edge and len(v)==9 and std is not None and std<=.15 and drop<=.25)

def gate(is_m,oos,bench,plateau,reused=False,verified=False,fictional=True):
    # Research screen only; never authorizes production.
    s=is_m["sharpe"];o=oos["sharpe"];b=bench["sharpe"]
    decay=(s-o)/s if s is not None and s>0 and o is not None else None
    red=decay is not None and decay>.4 or plateau["max_drop"] is not None and plateau["max_drop"]>.5
    green=decay is not None and decay<=.25 and o is not None and b is not None and o>b and plateau["plateau"] and oos["turnover"]<=.4 and oos["mdd"]<=bench["mdd"] and verified and not fictional and not reused
    reason=[]
    if fictional:reason.append("虛構／未確認真實市場歷史：禁止通過實盤")
    if not verified:reason.append("行情權息與日曆尚未人工核對")
    if reused:reason.append("相同／重疊歷史樣本外已揭露，不能作獨立驗證")
    if decay is None:reason.append("樣本內 Sharpe 非正或缺值，衰減率不適用")
    elif decay>.25:reason.append("樣本外 Sharpe 衰減超過25%")
    if o is None or b is None or o<=b:reason.append("樣本外 Sharpe 未優於基準")
    if not plateau["plateau"]:reason.append("參數鄰域未達高原條件")
    if oos["turnover"]>.4:reason.append("年化輪動換手率超過40%")
    if oos["mdd"]>bench["mdd"]:reason.append("樣本外最大回檔高於基準")
    return dict(status="紅燈／研究警告" if red else "綠燈／僅研究條件符合" if green else "黃燈／待驗證",decay=decay,reasons=reason,release=False)

def compare(m,base,candidate,a,b,k,capital,monthly,slippage,rf,grid,verified=False,fictional=True,reused=False):
    bm=run(m,base,a,b,{},capital,monthly,slippage,rf,True)
    original=run(m,base,a,b,signals(m,base,a,b),capital,monthly,slippage,rf)
    variant=run(m,candidate,a,b,signals(m,candidate,a,b),capital,monthly,slippage,rf)
    train_end=m["dates"][k];si,so=split_metrics(variant,train_end,rf);bi,bo=split_metrics(bm,train_end,rf)
    return dict(original=original,variant=variant,benchmark=bm,is_m=si,oos=so,bench_oos=bo,
                gate=gate(si,so,bo,grid,reused,verified,fictional),split=train_end)

def stress_episodes(result,benchmark,max_count=3):
    """Non-overlapping underwater episodes; compare same-window returns.
    Does not attribute causal benefit to any particular holding.
    """
    rows=result["records"];br=benchmark["records"]
    if [x["date"] for x in rows]!=[x["date"] for x in br]:raise ValueError("基準日期不一致")
    idx=[1.]+[x["index"] for x in rows];peak=0;trough=0;episodes=[]
    def record(end,recovered):
        if trough==peak:return
        # index position p maps to rows[p-1], peak virtual zero uses first date.
        begin=rows[max(0,peak-1)]["date"];bottom=rows[trough-1]["date"]
        segment=br[peak:trough]
        benchmark_ret=float(np.prod([1+x["ret"] for x in segment])-1)
        episodes.append(dict(start=begin,trough=bottom,end=rows[max(0,end-1)]["date"],mdd=1-idx[trough]/idx[peak],
                             benchmark_return=benchmark_ret,recovered=recovered,sessions=end-peak))
    for i in range(1,len(idx)):
        if idx[i]>=idx[peak]-1e-12:
            record(i,True);peak=trough=i
        elif idx[i]<idx[trough]:trough=i
    if trough!=peak:record(len(idx)-1,False)
    return sorted(episodes,key=lambda x:-x["mdd"])[:max_count]

def rolling_sharpe(rows,rf=0,period=252):
    a=np.array([x["ret"] for x in rows]);excess=(1+rf/100)**(1/252)-1
    out=[]
    for i in range(len(a)):
        if i+1<period:out.append(None);continue
        v=a[i+1-period:i+1];sd=v.std(ddof=1)
        out.append(float((v.mean()-excess)/sd*math.sqrt(252)) if sd>1e-12 else None)
    return out
