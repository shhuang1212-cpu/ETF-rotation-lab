"""Phase 3.5: frozen factor-ablation research, never a live strategy.
Price is the anchor. Volume level and volume change/speed are two toggles.
NRS is registered but not backtested without prospective joint snapshots.
"""
from functools import lru_cache
from itertools import product
import numpy as np
import pandas as pd
from . import bridge as b, nrs_vintage as v, nrs_research as n
from .v43_execution import planner as p, history as h

PROTOCOL='wealth-os-factor-doe-1'
START_UTC='2027-01-01T00:00:00+00:00'
MIN_WEEKS=26
MIN_COVERAGE=.80
MIN_LOW=8
# All thresholds and the original execution protocol are fixed, not fit to results.
ARMS=tuple((('P'+('V' if vol else '')+('D' if delta else '')+('N' if news else '')),
            vol,delta,news) for news,vol,delta in product((False,True),repeat=3))
HIST_ARMS=tuple(x for x in ARMS if not x[3])

def factors(signals, ma, volume, delta, *, news=None):
    """Ablation of original V4.3.1 conditions; with both factors on, exact original.
    news (only for future joint snapshots) is a bool frame of *eligible*, previously
    price-confirmed NRS bottom signals. It can veto a low confirmation, never
    override price, MA, risk reduction or add leverage on its own.
    """
    def x(k):return np.column_stack([signals[m+'_'+k] for m in p.M]).astype(float)
    price,level,change,speed,ret,slope=(x(k) for k in ('price_s','volume_s','delta_ratio','speed','ret','score_change'))
    held=np.column_stack([signals[m+'_held_low'].eq(True) for m in p.M])
    valid=np.isfinite(price)&np.isfinite(ret)&np.isfinite(slope)
    low=valid&(price<=-1.2);high=valid&(price>=1.8)
    steady=held&(ret>=0);stall=(ret<=.005)&(slope<=0)
    if volume or delta:
        vok=np.ones(price.shape,dtype=bool)
        shrink=np.ones_like(vok);expand=np.ones_like(vok)
        if volume:
            vok &= np.isfinite(level)
            shrink &= level<=.5;expand &= level>=.5
        if delta:
            vok &= np.isfinite(change)&np.isfinite(speed)
            shrink &= (change<0)&(speed<0);expand &= (change>0)&(speed>0)
        shrink &= vok;expand &= vok
        selling=expand&(ret<-.015);bounce=expand&(ret>=.015)
        up=low&steady&(shrink|bounce)
        down=(high&stall&(selling|shrink))|((price<0)&selling)
    else:
        up=low&steady
        down=(high&stall)|((price<0)&(ret<-.025))
    if news is not None:
        if not news.index.equals(signals.index) or list(news.columns)!=p.M or not all(dtype==bool for dtype in news.dtypes):
            raise ValueError('NRS 必須是已核對的逐週布林閘門')
        up &= news.to_numpy()
    states=np.full(price.shape,'neutral',dtype=object)
    states[low]='low_unconfirmed';states[high]='high_trend'
    states[up]='low_confirmed';states[down]='risk_reduce'
    w=np.zeros((len(signals),6));w[:,p.O]=p.CORE/3
    for i in range(len(signals)):
        candidates=np.flatnonzero(up[i]);donors=np.flatnonzero(valid[i])
        if len(candidates) and len(donors):
            j=candidates[np.argmin(price[i,candidates])];k=donors[np.argmax(price[i,donors])]
            if j!=k and price[i,k]-price[i,j]>=1.25:
                w[i,p.O[k]]-=.05;w[i,p.O[j]]+=.05
    q=(states[:,:2]=='low_confirmed').astype(float)*p.CAP*.75
    q*=np.where(states[:,2]=='risk_reduce',.75,1.)[:,None]
    q*=np.minimum(1,np.divide(p.CAP,q.sum(1),out=np.ones(len(q)),where=q.sum(1)>0))[:,None]
    w[:,p.L]=q;w[:,p.B]=1-p.CORE-q.sum(1)
    if not np.allclose(w.sum(1),1) or (w<0).any():raise ArithmeticError('DOE 配置對帳失敗')
    gate=pd.DataFrame({m:ma['etf_'+m+'_gap'].lt(0) for m in p.M[:2]},index=signals.index)
    return pd.DataFrame(w,index=signals.index,columns=p.A),gate,pd.DataFrame(states,index=signals.index,columns=p.M)

def replay(data,w,g):
    """Independent research NAV-only replay using the original planner.
    Full PVD and P parity against original daily history is regression-tested.
    """
    op,cl,s,_,freeze=data
    if not w.index.equals(s.index) or not g.index.equals(s.index):
        raise ValueError('DOE 決策週缺漏')
    oa=op.to_numpy();ca=cl.to_numpy();dates=op.index
    bins=np.searchsorted(s.index.values,dates.values,side='right')-1
    if (bins<0).any():raise ValueError('DOE 初始決策缺漏')
    ws=w.to_numpy()[bins];gs=g.to_numpy()[bins]
    decisions=dates.isin(s.index);frozen=dates.isin(freeze)
    units=np.zeros(6);cash=h.INITIAL;principal=h.INITIAL;unit=1.;prev=h.INITIAL
    last=None;count=0;year=None;rows=[]
    for i,d in enumerate(dates):
        if d.year!=year:year=d.year;count=0
        mark=units*oa[i];pre=mark.sum()+cash
        dep=h.MONTHLY if i and d.month!=dates[i-1].month else 0.
        principal+=dep;cash+=dep;total=pre+dep
        fee=rot=sr=0.
        if not frozen[i]:
            rotate=bool(i and decisions[i] and p.permitted(last,count,d.date())[0])
            r=p.plan(mark,mark,cash,ws[i],gs[i],rotate=rotate)
            monthly_fee=sum(x['預估費用'] for x in r['orders'] if x['類型']=='月存')
            units=r['after']/oa[i];cash=0.
            fee=r['fee'];rot=float(r['rotation']>1e-6);denom=total-monthly_fee
            sr=r['rotation']/denom if denom else 0.
            if rot:last=d.date();count+=1
        nav=(units*ca[i]).sum()+cash
        unit*=pre/prev*nav/total;prev=nav
        rows.append([nav,unit,principal,rot,fee,sr,*(units*ca[i]/nav),cash/nav,dep])
    cur=pd.DataFrame(rows,index=dates,columns=['nav','unit','principal','rotation','cost','sell_ratio',*p.A,'cash','deposit'])
    cur.index.name='Date';cur['drawdown']=cur.unit/cur.unit.cummax().clip(lower=1)-1
    if not np.isfinite(cur).all().all() or not np.allclose(cur[p.A].sum(1)+cur.cash,1):
        raise ArithmeticError('DOE 每日淨值／配置對帳失敗')
    return cur

def stats(cur,after):
    part=cur.loc[cur.index>b.TRAIN_END] if after else cur.loc[cur.index<=b.TRAIN_END]
    core=b.segment(cur,after)
    return dict(**core,fees=float(part.cost.sum()),nav=float(part.nav.iloc[-1]),
                turnover=float(part.sell_ratio.sum()),peak=float(part[['00685L','00670L']].sum(1).max()))

@lru_cache(maxsize=1)
def _historic(fp):
    data,ref,_,_=b.load()
    curves={};details={}
    for name,vol,delta,_ in HIST_ARMS:
        w,g,st=factors(data[2],data[3],vol,delta)
        cur=replay(data,w,g)
        curves[name]=cur
        details[name]=(stats(cur,False),stats(cur,True))
    # Mandatory original replay parity; do not publish if the new research
    # engine diverges from the audited reference (including every NAV and fee).
    old=ref['curves']['v43']
    pd.testing.assert_frame_equal(curves['PVD'],old[curves['PVD'].columns],
                                  check_exact=False,rtol=1e-9,atol=1e-6)
    # Rank only on training segment; later segment was already seen in prior
    # research and must never be called new independent OOS.
    rank=sorted(details,key=lambda k:(-details[k][0]['calmar'],-details[k][0]['cagr'],k))
    return curves,details,rank

def historic():
    fp=b.verify()
    curves,details,rank=_historic(fp)
    return curves,details,rank,fp

def effects(details,segment):
    """Factorial contrast on fixed comparable portfolio replay, no p-values.
    CAGR effects are percentage points; drawdown is signed, higher is better.
    Each contrast is a descriptive non-causal difference, not independent trials.
    """
    out=[]
    for metric in ('cagr','mdd','calmar','days','fees','turnover','peak'):
        r={k:details[k][segment][metric] for k in ('P','PV','PD','PVD')}
        out.append(dict(metric=metric,volume=((r['PV']-r['P'])+(r['PVD']-r['PD']))/2,
                        delta=((r['PD']-r['P'])+(r['PVD']-r['PV']))/2,
                        interaction=r['PVD']-r['PV']-r['PD']+r['P']))
    return out

def readiness(records,now):
    """Actual collector coverage, never a substitute for aligned weekly data.
    A common config/code vintage is required; no historical backfill or revision.
    The registry starts after this design is frozen. It does not claim completed
    outcomes: no prospective price/volume joint snapshots are persisted here.
    """
    now=n.timestamp(now)
    if any(n.timestamp(x['observed_at_utc'])>now for x in records):raise ValueError('封存時間晚於檢視時點')
    first=[r for r in v.observations(records) if r['first_observation']]
    eligible=[r for r in first if r['research_sample']]
    prospective=[r for r in eligible if n.timestamp(r['observed_at_utc'])>=n.timestamp(START_UTC)
                 and r['as_of_date']>=START_UTC[:10]]
    groups={}
    for r in prospective:
        key=(r['source_version'],r['config_sha256'],r['model_code_sha256'],r['calendar_version'])
        groups.setdefault(key,[]).append(r)
    return dict(first=first,eligible=eligible,prospective=prospective,groups=groups,
        aligned_weeks=0,completed_outcomes=0,can_evaluate=False,formal=False)

def nrs_asof_gate(records,ticker,market_date,observed_close,decision_open):
    """Future join contract: exact local market date, first strict-prior
    collector observation, same close, complete original quality. Missing is
    ineligible (not neutral or failed event). This does not certify factor data.
    """
    if ticker not in v.TICKERS:raise ValueError('代理標的不符')
    close=n.timestamp(observed_close);cutoff=n.timestamp(decision_open)
    tz='Asia/Taipei' if ticker=='0050.TW' else 'America/New_York'
    if close>=cutoff or close.tz_convert(tz).date().isoformat()!=market_date:
        raise ValueError('原行情市場日或決策時點不符')
    row=v.first_asof(records,ticker,market_date,cutoff)
    if row is None:return None,'缺決策前首次版本'
    if not row['research_sample']:return None,'首次版本品質未通過'
    if n.timestamp(row['market_close_utc'])!=close:return None,'收盤時點不一致'
    if market_date<START_UTC[:10] or n.timestamp(row['observed_at_utc'])<n.timestamp(START_UTC):
        return None,'協議凍結前資料'
    return bool(row['price_confirm']=='BOTTOM_CONFIRMED'),'同市場日時點候選（尚需獨立行情及樣本驗證）'
