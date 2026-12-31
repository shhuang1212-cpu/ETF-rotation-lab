"""Phase 3.5C: read-only prospective cohort and four-week target response.

Only validated on-disk Phase 3.5B / 3.4 vintages enter the UI. The eight
arms are fixed by factor_doe.ARMS; no new signal, continuous portfolio
backtest, optimizer, account read/write, fetch, or archive write.
"""
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from . import joint_vintage as j, nrs_vintage as v, factor_doe as d, market_ingest as m
from .v43_execution import planner as p

METHOD='wealth-os-phase35c-four-week-target-response-v1'
HORIZON=4
VERSION_FIELDS=('code_sha256','calendar_version','provider_version')
SIGNAL_FIELDS={'price_s':'價格S','volume_s':'量能S','delta_ratio':'量差比',
               'speed':'量能速度','ret':'週報酬','score_change':'S變動','held_low':'守低（週）'}

def method_hash():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

def _identity(row):
    return tuple(row[k] for k in VERSION_FIELDS)

def _shift(week_end,k):
    return str((j.week(week_end)+k).end_time.date())

def _matches(packet,decision):
    return (packet['decision_date']==decision['decision_date'] and
            packet['decision_open_utc']==decision['decision_open_utc'])

def _window(packet,by_week,expected,now):
    """A fixed entry + four calendar-week endpoint, with the immediately
    following weekly vintage as the outcome witness. Missing packets,
    missed dates or version switches are not bridged by later backfills.
    """
    begin=packet['week_end']; end=_shift(begin,HORIZON); witness=_shift(begin,HORIZON+1)
    if witness not in expected:return '等待四週結束及下一週封存',None
    keys=[_shift(begin,i) for i in range(HORIZON+2)]
    if any(k not in expected or k not in by_week for k in keys):
        return '完整六週封存鏈缺漏（不回補）',None
    chain=[by_week[k] for k in keys]
    if any(not _matches(x,expected[k]) for k,x in zip(keys,chain)):
        return '交易日曆決策不一致',None
    if any(_identity(x)!=_identity(packet) for x in chain):
        return '觀察窗口跨行情版本',None
    if any(b['previous']!=v.digest(a) for a,b in zip(chain,chain[1:])):
        return '觀察窗口封存鏈不連續',None
    later=chain[-1]
    if not j.utc(expected[end]['decision_open_utc'])<j.utc(later['observed_at_utc'])<=now:
        return '結果版本時間不符',None
    first=packet['decision_date'];last=expected[end]['decision_date']
    ratios=[]
    for t in p.A:
        bars=j._decode(later['etfs'][t]['bars'],j.ETFCOLS)
        if first not in bars.index or last not in bars.index:
            return '六檔 ETF 同版入／出開盤價不完整',None
        vals=bars.loc[[first,last],'Adj Open'].to_numpy(dtype=float)
        if not np.isfinite(vals).all() or (vals<=0).any():
            return 'ETF 還原開盤價無效',None
        ratios.append(float(vals[1]/vals[0]))
    if not np.isfinite(ratios).all() or min(ratios)<=0:return 'ETF 報酬比值無效',None
    return '四週價格結果完整',dict(exit_date=last,outcome_week=witness,
                outcome_sha256=v.digest(later),outcome_observed_at=later['observed_at_utc'],
                ratios=tuple(ratios))

def _target_responses(packet,rows,outcome):
    """Same fully paired decision, same six-ETF adjusted-open price vector.
    Apply the existing factor functions and existing MA gate to a fresh
    unit of capital; static four-week targets, not path-dependent execution.
    """
    idx=pd.Index([packet['week_end']])
    sig=pd.DataFrame({f'{symbol}_{field}':[packet['markets'][symbol]['observation'][source]]
                         for symbol in p.M for field,source in SIGNAL_FIELDS.items()},index=idx)
    ma=pd.DataFrame({f'etf_{symbol}_gap':[packet['etfs'][ticker]['ma20']['gap']]
                        for symbol,ticker in zip(p.M[:2],('0050','00662'))},index=idx)
    by_market={r['market']:r for r in rows}
    if set(by_market)!=set(p.M) or any(type(by_market[t]['nrs_gate']) is not bool for t in p.M):
        raise ValueError('共同比較週缺 NRS 布林證據')
    news=pd.DataFrame({t:[by_market[t]['nrs_gate']] for t in p.M},index=idx,dtype=bool)
    ratio=np.asarray(outcome['ratios'],float)
    result={}
    for arm,vol,delta,use_nrs in d.ARMS:
        w,g,_=d.factors(sig,ma,vol,delta,news=news if use_nrs else None)
        # Original MA gate, no existing leverage in each independent event;
        # excluded new leverage stays in bonds. Not the original planner.
        target=p.adjusted(w.iloc[0].to_numpy(),g.iloc[0].to_numpy(),np.zeros(6),1.)
        if not np.isfinite(target).all() or (target<0).any() or not np.isclose(target.sum(),1.):
            raise ValueError('前瞻研究目標不守恆')
        gross=float(target@ratio)
        net=gross*(1-p.SELL)/(1+p.BUY)-1
        if not np.isfinite(net):raise ValueError('前瞻研究結果無效')
        result[arm]=net
    return result

def _effects(returns):
    """Paired full 2^3 factorial contrasts on the very same matured weeks.
    Effect = average difference (on minus off); interactions use full
    difference-of-differences (third order uses difference of interactions)."""
    from itertools import combinations,product
    values={tuple((int(vol),int(delta),int(news))):returns[arm] for arm,vol,delta,news in d.ARMS}
    names=('V','D','N');out=[]
    for size in (1,2,3):
        for selected in combinations(range(3),size):
            other=[i for i in range(3) if i not in selected];contrasts=[]
            for fixed in product((0,1),repeat=len(other)):
                contrast=0.
                for varied in product((0,1),repeat=size):
                    bits=[0]*3
                    for i,z in zip(other,fixed):bits[i]=z
                    for i,z in zip(selected,varied):bits[i]=z
                    contrast+=(-1)**(size-sum(varied))*values[tuple(bits)]
                contrasts.append(contrast)
            out.append({'factor':' × '.join(names[i] for i in selected),'effect':float(np.mean(contrasts))})
    return out

def evaluate(records,nrs_records,now,schedule=m.calendar):
    """The caller loads hash-validated immutable chains with j.load/v.load.
    Full version tuples are group keys, never truncated IDs or cross-version
    merged. No outcome values are returned until every common gate passes.
    """
    now=j.utc(now)
    expected={r['week_end']:r for r in j.expected_decisions(now,schedule)}
    if len({x['week_end'] for x in records})!=len(records):raise ValueError('封存週重複')
    all_joined=j.joined(records,nrs_records,now)
    by_week={x['week_end']:x for x in records}
    per_week={}
    for r in all_joined:per_week.setdefault(r['week_end'],[]).append(r)
    groups={};ledger=[];windows={};common={}
    for key,decision in sorted(expected.items()):
        pkt=by_week.get(key)
        detail={'week_end':key,'decision_date':decision['decision_date'],'capture':'尚無封存',
                'pairing':'缺行情封存','maturity':'未配對','group':None,'market_sha256':None,
                'nrs_twii_sha256':None,'nrs_ixic_sha256':None,'nrs_sox_sha256':None,
                'TWII':'未核對','IXIC':'未核對','SOX':'未核對',
                'exit_date':None,'outcome_sha256':None,'outcome_observed_at':None}
        ledger.append(detail)
        if pkt is None:continue
        detail['market_sha256']=v.digest(pkt)
        if not _matches(pkt,decision):
            detail.update(capture='決策日曆不一致',pairing='排除');continue
        detail['capture']='已封存'
        rr=per_week[key]
        if len(rr)!=len(p.M) or {r['market'] for r in rr}!=set(p.M):raise ValueError('市場配對重複或缺漏')
        for r in rr:
            detail[r['market']]=r['reason'];detail['nrs_'+r['market'].lower()+'_sha256']=r['nrs_sha256']
        status,window=_window(pkt,by_week,expected,now)
        windows[key]=window
        detail['maturity']=status
        if window:detail.update({k:window[k] for k in ('exit_date','outcome_sha256','outcome_observed_at')})
        # Per-market progress remains visible even when full eight-arm
        # cohort cannot be opened (e.g. SOX quarantine or TW NRS warmup).
        for r in rr:
            g=r['group']
            if g is not None:
                groups.setdefault(g,{market:[] for market in p.M})[r['market']].append((key,r))
        if any(r['group'] is None for r in rr):
            detail['pairing']='三市場未齊備';continue
        keys={r['group'] for r in rr}
        if len(keys)!=1:
            detail['pairing']='NRS 版本不一致';continue
        g=next(iter(keys));detail.update(pairing='同版三市場配對',group=v.digest(list(g)))
        common.setdefault(g,[]).append((key,rr))
    # Empty denominator means no coverage estimate, rather than 0% failure.
    denominator=len(expected);cohorts=[];market_progress=[];performance=[]
    for g in sorted(groups):
        gid=v.digest(list(g));complete=common.get(g,[])
        matured=[(key,rows) for key,rows in complete if windows.get(key)]
        low={t:sum(next(r['low_opportunity'] for r in rows if r['market']==t)
                   for _,rows in matured) for t in p.M}
        paired=len(complete);coverage=paired/denominator if denominator else None
        ready=(paired>=d.MIN_WEEKS and coverage is not None and coverage>=d.MIN_COVERAGE
               and len(matured)>=d.MIN_WEEKS and all(n>=d.MIN_LOW for n in low.values()))
        # Separate, greedy non-overlapping event count; no inference/p-values.
        nonoverlap=0;last=None
        for key,_ in matured:
            start=by_week[key]['decision_date'];end=windows[key]['exit_date']
            if last is None or start>=last:nonoverlap+=1;last=end
        cohorts.append(dict(group=gid,version=list(g),paired=paired,expected=denominator,coverage=coverage,
            matured=len(matured),low=low,nonoverlap=nonoverlap,ready=bool(ready)))
        for t,items in groups[g].items():
            valid=[(key,r) for key,r in items if windows.get(key)]
            market_progress.append(dict(group=gid,market=t,paired=len(items),expected=denominator,
                 matured=len(valid),low=sum(r['low_opportunity'] for _,r in valid)))
        if not ready:continue
        # No best-arm selection. All arms and effects on identical dates.
        events=[]
        for key,rows in matured:
            value=_target_responses(by_week[key],rows,windows[key])
            events.append(dict(week_end=key,decision_date=by_week[key]['decision_date'],
                               exit_date=windows[key]['exit_date'],**value))
        avgs={a:float(np.mean([x[a] for x in events])) for a,_,_,_ in d.ARMS}
        performance.append(dict(group=gid,events=events,averages=avgs,effects=_effects(avgs)))
    return {'method':METHOD,'method_sha256':method_hash(),'expected':denominator,
            'sealed':sum(x['capture']=='已封存' for x in ledger),
            'common_count':sum(x['paired'] for x in cohorts),'matured_count':sum(x['matured'] for x in cohorts),
            'ledger':ledger,'cohorts':cohorts,'market_progress':market_progress,
            'performance':performance,'formal':False,'continuous_strategy_evaluated':False}
