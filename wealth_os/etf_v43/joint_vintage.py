"""Phase 3.5B: append-only actual weekly pre-open market evidence.
No trade orders, account data, historical promotion, or synthetic publication.
Original index seed is extended with audited overlap; ETF prices are independently
as-received adjusted rolling windows, never spliced into the historical seed.
"""
from pathlib import Path
from datetime import datetime, timezone
import re
import hashlib
import json
import math
import numpy as np
import pandas as pd
from . import market_ingest as m, nrs_vintage as v, nrs_research as n, factor_doe as d
from . import bridge as b
from .v43_execution import planner as p

ROOT=Path(__file__).resolve().parent/'joint_vintages'
SCHEMA='wealth-os-joint-week-v1'
RULE='w-thu-preopen-index-chain-etf-rolling-v1'
START=pd.Timestamp(d.START_UTC)
ETFCOLS=('Open','Close','Adj Open','Adj Close','Dividends','Stock Splits','Capital Gains')
INDEXCOLS=tuple(m.OHLC)+('Volume',)
MAX_RECORD=2_000_000
# A long outage must not silently generate several historical decision vintages.
MAX_GAP=90
MIN_WINDOW=26
CUTOFF_GRACE=pd.Timedelta(minutes=1)
SAFE=re.compile(r'[A-Za-z0-9.\-_]{1,64}')
OBS_KEYS={'市場','週末日','月末日','20週價格Z','20月價格Z','20週量Z','20月量Z','價格S','量能S','量差比','量能速度','S變動','週報酬','守低（週）'}
TOP={'schema','protocol','rule','archive_fp','previous','week_end','decision_date','decision_open_utc',
     'started_at_utc','observed_at_utc','calendar_version','provider_version','code_sha256',
     'git_commit','run_id','attempt','markets','etfs','formal'}

def utc(x):return n.timestamp(x)
def iso(x):return utc(x).isoformat()
def day(x):return v.date_text(x)
def local_day(x,tz='Asia/Taipei'):return utc(x).tz_convert(tz).tz_localize(None).normalize()
def week(x):return pd.Timestamp(x).to_period('W-THU')
def stamp():return datetime.now(timezone.utc)
def code_hash():
    # All algorithms that influence this packet, including fixed NRS/DOE contract.
    paths=[Path(__file__),Path(m.__file__),Path(d.__file__),Path(v.__file__),Path(n.__file__),Path(b.__file__),Path(p.__file__)]
    return v.digest({x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in paths})
def trading_calendar(ex,start,end,schedule):
    q=m.validate_schedule(schedule(ex,start,end),start,end)
    tz='Asia/Taipei' if ex=='XTAI' else 'America/New_York'
    if q.index[0]>start+pd.Timedelta(days=10) or q.index[-1]<end-pd.Timedelta(days=8):
        raise ValueError('交易日曆範圍不足')
    for k in ('open','close'):
        if not (q[k].dt.tz_convert(tz).dt.tz_localize(None).dt.normalize().to_numpy()==q.index.to_numpy()).all():
            raise ValueError('交易日曆日期／時區不符')
    return q
def decision_window(now,schedule=m.calendar):
    """Current day's first actual Taiwan session in a W-THU bucket, before open."""
    t=utc(now);today=local_day(t)
    sch=trading_calendar('XTAI',today-pd.Timedelta(days=14),today+pd.Timedelta(days=14),schedule)
    group=sch.loc[sch.index.to_period('W-THU')==week(today)]
    if group.empty or group.index[0]!=today or t>=group.open.iloc[0]-CUTOFF_GRACE:return None
    if t<START:return None
    return {'week_end':week(today).end_time.date().isoformat(),'decision_date':str(today.date()),'decision_open_utc':iso(group.open.iloc[0])}

def expected_decisions(now,schedule=m.calendar):
    """Calendar denominator by actual scheduled first TW session; no row count bias."""
    t=utc(now);today=local_day(t)
    if t<START:return []
    start=local_day(START)-pd.Timedelta(days=10)
    sch=trading_calendar('XTAI',start,today+pd.Timedelta(days=14),schedule)
    return [{'week_end':str(per.end_time.date()),'decision_date':str(g.index[0].date()),'decision_open_utc':iso(g.open.iloc[0])}
            for per,g in sch.groupby(sch.index.to_period('W-THU')) if START<=g.open.iloc[0]<=t]

def _frame(q,cols):
    return [[str(i.date()),*[float(x) for x in row]] for i,row in q[list(cols)].iterrows()]
def _decode(rows,cols):
    if not isinstance(rows,list) or not 1<=len(rows)<=4000 or any(not isinstance(x,list) or len(x)!=len(cols)+1 for x in rows):
        raise ValueError('行情列格式錯誤')
    for row in rows:
        day(row[0])
        if any(type(x) not in (float,int) or not math.isfinite(x) for x in row[1:]):
            raise ValueError('行情列數值錯誤')
    q=pd.DataFrame([x[1:] for x in rows],columns=cols,index=pd.DatetimeIndex([x[0] for x in rows],name='Date'))
    if not q.index.is_unique or not q.index.is_monotonic_increasing:raise ValueError('行情日序列不符')
    return q

def _sched_rows(sch):
    return [[str(i.date()),iso(r.open),iso(r.close)] for i,r in sch.iterrows()]
def _sched_decode(rows,ex):
    if not isinstance(rows,list) or not 1<=len(rows)<=4000 or any(not isinstance(r,list) or len(r)!=3 for r in rows):
        raise ValueError('交易日曆列不符')
    ix=pd.DatetimeIndex([day(r[0]) for r in rows])
    q=pd.DataFrame({'open':[v.timestamp_text(r[1]) for r in rows],'close':[v.timestamp_text(r[2]) for r in rows]},index=ix)
    q=m.validate_schedule(q,ix[0],ix[-1])
    tz='Asia/Taipei' if ex=='XTAI' else 'America/New_York'
    for c in ('open','close'):
        if not (q[c].dt.tz_convert(tz).dt.tz_localize(None).dt.normalize().to_numpy()==q.index.to_numpy()).all():
            raise ValueError('交易日曆列時區不符')
    return q

def _check_span(sch,start,end):
    if sch.index[0]<start or sch.index[-1]>end or sch.index[0]>start+pd.Timedelta(days=10) or sch.index[-1]<end-pd.Timedelta(days=8):
        raise ValueError('交易日曆範圍不足')

def _seed():
    fp=b.verify()
    return {symbol:pd.read_csv(m.SNAPSHOT/'data/index_volume'/f'{symbol}.csv',index_col='Date',parse_dates=True).sort_index()[list(INDEXCOLS)]
            for symbol in m.INDEX},fp

# Exact legacy overlap discrepancy observed in GitHub Actions probe #5.
# This is NOT a verified vendor correction. Retain the frozen seed and raw
# fetched evidence, and quarantine the affected SOX observation from DOE.
SOX_OVERLAP_NOTICE = {
    'date':'2026-12-17', 'archive_volume':39783000, 'fetched_volume':41630600,
    'source':'Yahoo ^SOX OHLC + SOXX ETF 成交股數代理',
    'archive_fp':'a02ee8dabbb70a8d7291f4f5567e409ae4c5c086fcbabe5d7fca0ef996ba4d4f',
    'probe_commit_prefix':'f399fcb',
    'status':'OBSERVED_UNVERIFIED_LEGACY_DISCREPANCY',
}

def _joint_audit(symbol,old,provided,sch,asof,fp):
    """Keep the ordinary gate strict; isolate only the exact observed legacy row.

    In the one matching case, recheck every other gate with a temporary copy.
    The actual fetched overlap is still serialized, the old history is never
    changed, and the affected market observation is excluded from DOE coverage.
    The Phase 3.2 audit and all other overlap discrepancies remain strict.
    """
    try:
        return m.audit_series(symbol,old,provided,sch,asof)
    except ValueError as exc:
        if str(exc)!='重疊成交量來源或尺度不一致':raise
        notice=SOX_OVERLAP_NOTICE
        if symbol!='SOX' or fp!=notice['archive_fp'] or m.SOURCES[symbol]!=notice['source']:raise
        q=provided.copy();q.index=m.days(q.index);q=q.sort_index()
        settled=sch.index[sch.close+m.GRACE<=asof]
        overlap=settled[settled<=old.index[-1]][-10:]
        date=pd.Timestamp(notice['date'])
        if len(overlap)!=10 or date not in overlap or date not in q.index:raise
        if old.loc[date,'Volume']!=notice['archive_volume'] or q.loc[date,'Volume']!=notice['fetched_volume']:raise
        # Validate untouched bars first and require the other nine overlap days
        # to pass the same volume tolerance. No wild-card or scale adjustment.
        a=m.validate_bars(old.loc[overlap],list(INDEXCOLS))
        z=m.validate_bars(q.loc[overlap],list(INDEXCOLS))
        bad=np.abs((a.Volume/z.Volume).to_numpy()-1)>m.VOL_TOL
        if list(overlap[bad])!=[date]:raise
        # Only the disposable audit copy is adjusted. The caller serializes
        # `provided` and uses the original frozen history, not this copy.
        q.loc[date,'Volume']=notice['archive_volume']
        extra,audit=m.audit_series(symbol,old,q,sch,asof)
        audit['校驗']='QUARANTINED_LEGACY_OVERLAP'
        audit['原因']='單筆已知歷史成交量差異；原封存及本次原始值均保留；本市場本週不計入 DOE 有效樣本'
        audit['歷史成交量差異']=dict(notice,relative_gap=float(notice['archive_volume']/notice['fetched_volume']-1))
        return extra,audit

def _index_observation(symbol,history,sch,at,reference_week):
    # Independent calculation, original period seed + appended raw daily bars.
    # Only completed periods, and select exactly the preceding W-THU bucket.
    seed=pd.read_csv(m.SNAPSHOT/'data/index_volume'/f'{symbol}.csv',index_col='Date',parse_dates=True).sort_index()
    extra=history.loc[history.index>seed.index[-1]]
    w=m.append_periods(symbol,seed,extra,sch,at,'W-THU')
    mo=m.append_periods(symbol,seed,extra,sch,at,'M')
    w=w.loc[w.index.to_period('W-THU')<=reference_week]
    if w.empty or w.index[-1].to_period('W-THU')!=reference_week:
        raise ValueError('缺決策前完整週')
    # Require exact scheduled final day of prior bucket; a full closure week
    # is not silently carried forward into a decision.
    prior=sch.loc[sch.index.to_period('W-THU')==reference_week]
    if prior.empty or prior.close.iloc[-1]+m.GRACE>at or prior.index[-1]!=w.index[-1]:
        raise ValueError('缺決策前完整週')
    obs=m.observe(symbol,w,mo)
    return obs,iso(prior.close.iloc[-1])

# TWSE's October 2026 realized trading history skips Oct 23 (typhoon
# closure) as well as Oct 26 (scheduled holiday). Frozen Yahoo ETF snapshots
# contain flat carry-forward rows on Oct 23. Never treat them as executions.
# One date only: other off-calendar rows still fail closed.
ETF_CLOSURE_NOTICE={
    'date':'2026-10-23',
    'previous_session':'2026-10-22',
    'reason':'TWSE_TYPHOON_CLOSURE_QUARANTINED_CARRY_FORWARD',
    'evidence_url':'https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?date=20261027&response=html',
    'announcement_url':'https://wwwc.twse.com.tw/zh/announcement/announcement/detail.html?233B3393D1E411F19A80005056BE3760=',
}
ETF_CLOSURE_FIELDS=('Open','High','Low','Close','Adj Close','Volume','Dividends','Stock Splits')

def _closure_evidence(raw,previous):
    # Accept only a proven non-trading placeholder: flat prior closing price
    # and adjusted close, zero volume, zero corporate actions. Never accept an
    # arbitrary date, a genuine-looking transaction, or missing source fields.
    keys=set(raw)
    if keys not in (set(ETF_CLOSURE_FIELDS),set(ETF_CLOSURE_FIELDS)|{'Capital Gains'}):
        raise ValueError('ETF 日曆外行情')
    if any(type(x) not in (int,float) or not math.isfinite(x) for x in raw.values()):
        raise ValueError('ETF 日曆外行情')
    if any(raw[k]!=0 for k in ('Volume','Dividends','Stock Splits')) or raw.get('Capital Gains',0)!=0:
        raise ValueError('ETF 日曆外行情')
    if any(raw[k]<=0 or not math.isclose(raw[k],float(previous['Close']),rel_tol=1e-7,abs_tol=1e-8)
           for k in ('Open','High','Low','Close')):
        raise ValueError('ETF 日曆外行情')
    if raw['Adj Close']<=0 or not math.isclose(raw['Adj Close'],float(previous['Adj Close']),rel_tol=1e-7,abs_tol=1e-8):
        raise ValueError('ETF 日曆外行情')
    return dict(ETF_CLOSURE_NOTICE,raw=raw)

# Official, symbol-specific event. Do not change the exchange-wide calendar,
# the immutable V4.3.1 archive, or the generic 45% jump check.
SPLIT_00662={
    'symbol':'00662','ratio':5,'last_old_trade':'2026-11-10',
    'first_new_trade':'2026-11-17',
    'halted_sessions':['2026-11-11','2026-11-12','2026-11-13','2026-11-16'],
    'archive_scale_break':'2026-11-09',
    'source':'https://wwwc.twse.com.tw/zh/announcement/announcement/detail.html?FFE1079BB1A311F19A80005056BE3760=',
    'listing_notice':'https://www.twse.com.tw/zh/announcement/announcement/detail.html?B2B51CB6E19F11F19A80005056BE3760=',
    'crosscheck':'https://www.pocket.tw/etf/tw/00662/discountpremium?page=&parent=&source=',
}
SPLIT_HALT=pd.to_datetime(SPLIT_00662['halted_sessions'])
SPLIT_LAST=pd.Timestamp(SPLIT_00662['last_old_trade'])
SPLIT_FIRST=pd.Timestamp(SPLIT_00662['first_new_trade'])
SPLIT_BREAK=pd.Timestamp(SPLIT_00662['archive_scale_break'])
SPLIT_ERROR='00662 分割原始證據未通過'

def etf_calendar(symbol,sch):
    return sch.drop(SPLIT_HALT,errors='ignore') if symbol=='00662' else sch

def _split_window(symbol,completed):
    return symbol=='00662' and len(completed)>0 and completed[0]<=SPLIT_LAST and completed[-1]>=SPLIT_FIRST

def _split_multiplier(raw,expected,allowed=(1,5)):
    # Compare original source observations with the frozen independently
    # checked scale anchors. Divide only actual observed prices; never fill.
    matches=[k for k in allowed if np.all(np.abs(np.asarray(raw,dtype=float)/k/np.asarray(expected,dtype=float)-1)<=m.PRICE_TOL)]
    if len(matches)!=1:raise ValueError(SPLIT_ERROR)
    return matches[0]

def _split_frame(raw,completed,*,audit=None):
    cols=list(ETF_CLOSURE_FIELDS)+(['Capital Gains'] if 'Capital Gains' in raw else [])
    if not set(cols).issubset(raw):raise ValueError(SPLIT_ERROR)
    r=raw.loc[(raw.index>=completed[0])&(raw.index<=completed[-1]),cols].apply(pd.to_numeric,errors='coerce')
    for date in r.index.intersection(pd.to_datetime(['2026-11-06','2026-11-09','2026-11-10','2026-11-11','2026-11-12','2026-11-13','2026-11-16','2026-11-17'])):
        print(f'00662 SPLIT RAW {date.date()}: '+', '.join(f'{k}={float(r.loc[date,k]):.10g}' for k in cols),flush=True)
    if not np.isfinite(r.to_numpy()).all():raise ValueError(SPLIT_ERROR)
    if not r[['Open','High','Low','Close','Adj Close']].gt(0).all().all():raise ValueError(SPLIT_ERROR)
    if r[['Volume','Dividends','Stock Splits']+(['Capital Gains'] if 'Capital Gains' in r else [])].lt(0).any().any():raise ValueError(SPLIT_ERROR)
    q=r.loc[completed].copy()
    m.validate_bars(q,m.OHLC+['Volume'])
    # The raw snapshot has an observed scale boundary on Nov 9, earlier than
    # official relisting. Confirm every affected real session against its
    # fixed archive benchmark in post-split units, not just the jump itself.
    reference=pd.read_csv(m.SNAPSHOT/'data/index_volume/00662.TW.csv',index_col='Date',parse_dates=True)
    # The three publicly cross-checked pre-split closes establish both sides
    # of the archive's scale break. The official ratio is exactly 5:1.
    anchors={'2026-11-06':113.35,'2026-11-09':114.40,'2026-11-10':117.80}
    for ds,nominal in anchors.items():
        k=1 if pd.Timestamp(ds)<SPLIT_BREAK else 5
        if not math.isclose(reference.loc[ds,'Close']*k,nominal,rel_tol=1e-6):raise ValueError(SPLIT_ERROR)
    ref=reference.copy()
    ref.loc[ref.index<SPLIT_BREAK,['Open','Close']]/=5
    legacy=q.index[q.index<=reference.index[-1]]
    if not legacy.isin(ref.index).all():raise ValueError(SPLIT_ERROR)
    scale_rows=[]
    for date in legacy:
        prev=q.loc[date]
        expected=ref.loc[date]
        # Before split can be either nominal or already split-adjusted.
        # After actual relisting only the new-unit basis is accepted.
        allowed=(1,5) if date<=SPLIT_LAST else (1,)
        try:
            k=_split_multiplier(prev[['Open','Close']],expected[['Open','Close']],allowed)
            ka=_split_multiplier([prev['Adj Close']],[expected.Close],allowed)
        except ValueError:
            print(f'00662 SPLIT BLOCK {date.date()}: source open={prev.Open}, close={prev.Close}, adj={prev["Adj Close"]}; normalized archive open={expected.Open}, close={expected.Close}',flush=True)
            raise
        if k!=1 or ka!=1:scale_rows.append([str(date.date()),k,ka])
        q.loc[date,m.OHLC]=prev[m.OHLC]/k
        q.loc[date,'Adj Close']=prev['Adj Close']/ka
    # Non-trading suspension rows (if vendor supplies them) must be flat
    # zero-volume placeholders, on either equivalent price scale.
    halted=r.index.intersection(SPLIT_HALT)
    if len(halted):
        if SPLIT_LAST not in q.index:raise ValueError(SPLIT_ERROR)
        previous=q.loc[SPLIT_LAST]
        for date in halted:
            row=r.loc[date]
            _split_multiplier(row[m.OHLC],[previous.Close]*4)
            _split_multiplier([row['Adj Close']],[previous['Adj Close']])
            if row.Volume!=0 or row.Dividends!=0 or row.get('Capital Gains',0)!=0:
                raise ValueError(SPLIT_ERROR)
    # Some Yahoo data vintages attach the action to Nov 9, others to the
    # relisting date; absence is documented against the official event.
    # Reject other action dates/ratios or multiple announcements.
    event=r.loc[(r.index>=SPLIT_BREAK)&(r.index<=SPLIT_FIRST)]
    old=r.loc[r.index<SPLIT_BREAK]
    if old['Stock Splits'].ne(0).any() or old.Dividends.ne(0).any() or event.Dividends.ne(0).any():
        raise ValueError(SPLIT_ERROR)
    if 'Capital Gains' in r and r.loc[r.index<=SPLIT_FIRST,'Capital Gains'].ne(0).any():raise ValueError(SPLIT_ERROR)
    events=event.loc[event['Stock Splits'].ne(0),'Stock Splits']
    if len(events)>1 or (len(events) and events.iloc[0]!=5):raise ValueError(SPLIT_ERROR)
    if SPLIT_FIRST not in q.index:raise ValueError(SPLIT_ERROR)
    q.loc[(q.index>=SPLIT_BREAK)&(q.index<=SPLIT_FIRST),'Stock Splits']=0.
    q.loc[SPLIT_FIRST,'Stock Splits']=5.
    data=dict(notice=SPLIT_00662,source_columns=cols,source_rows=_frame(r,cols),
              rescaled_rows=scale_rows,excluded_halt_dates=[str(x.date()) for x in halted],
              observed_split_markers=[[str(i.date()),float(x)] for i,x in events.items()])
    if audit is not None:audit.update(data)
    jumps=r.loc[completed,'Adj Close'].pct_change(fill_method=None)
    for x in jumps[jumps.abs()>.45].index:print(f'00662 SOURCE ADJ JUMP {x.date()}: {jumps.loc[x]:+.4%}',flush=True)
    print(f'00662 SPLIT VERIFIED: 5:1; normalized {len(scale_rows)} rows, excluded {len(halted)} documented halt placeholders; raw evidence retained.',flush=True)
    return q


def _etf_frame(raw,sch,at,*,exclusions=None,symbol=None,split_audit=None):
    # Require complete vendor action fields. ETF MA and later outcome use one
    # capture's internally consistent adjusted prices, not cross-vintage levels.
    required=['Open','Close','Adj Close','Dividends','Stock Splits']
    if not set(required).issubset(raw):raise ValueError('ETF 缺還原價／公司行動')
    q=raw.copy();q.index=m.days(q.index);q=q.sort_index()
    completed=sch.index[sch.close+m.GRACE<=at]
    if not len(completed) or not completed.isin(q.index).all():raise ValueError('ETF 缺已完成交易日')
    supplied=q.index[(q.index>=completed[0])&(q.index<=completed[-1])]
    split=_split_window(symbol,completed)
    off=supplied.difference(sch.index)
    if split:off=off.difference(SPLIT_HALT)
    if len(off):
        date=pd.Timestamp(ETF_CLOSURE_NOTICE['date'])
        previous=pd.Timestamp(ETF_CLOSURE_NOTICE['previous_session'])
        if list(off)!=[date] or previous not in completed:
            raise ValueError('ETF 日曆外行情')
        fields=list(ETF_CLOSURE_FIELDS)+(['Capital Gains'] if 'Capital Gains' in q else [])
        if not set(fields).issubset(q):raise ValueError('ETF 日曆外行情')
        raw_row={k:float(pd.to_numeric(q.loc[date,k],errors='coerce')) for k in fields}
        print(f'ETF CLOSURE CHECK {date.date()}: {raw_row}; prior close={q.loc[previous,"Close"]}, prior adjusted close={q.loc[previous,"Adj Close"]}',flush=True)
        evidence=_closure_evidence(raw_row,q.loc[previous])
        if exclusions is not None:exclusions.append(evidence)
        print('ETF OFF-CALENDAR 2026-10-23: verified typhoon closure; zero-volume flat carry-forward excluded; raw evidence retained in packet if captured.',flush=True)
    if split:q=_split_frame(q,completed,audit=split_audit)
    q=q.loc[completed,required+(['Capital Gains'] if 'Capital Gains' in q else [])].apply(pd.to_numeric,errors='coerce')
    if 'Capital Gains' not in q:q['Capital Gains']=0.
    q['Adj Open']=q.Open*q['Adj Close']/q.Close
    _check_etf(q[list(ETFCOLS)])
    return q[list(ETFCOLS)]

def _check_etf(q):
    if not np.isfinite(q.to_numpy()).all() or not q.iloc[:,:4].gt(0).all().all() or q.iloc[:,4:].lt(0).any().any():
        raise ValueError('ETF 價量或公司行動數值無效')
    if not np.allclose(q['Adj Open']/q.Open,q['Adj Close']/q.Close,rtol=1e-10,atol=1e-12):
        raise ValueError('ETF 還原因子不一致')
    jumps=q['Adj Close'].pct_change(fill_method=None)
    if jumps.abs().gt(.45).any():
        for x in jumps[jumps.abs().gt(.45)].index:print(f'ETF ADJ JUMP BLOCK {x.date()}: {jumps.loc[x]:+.4%}',flush=True)
        raise ValueError('ETF 還原價異常跳價')

def _ma(q,sch,reference_week):
    # Compare ETF adjusted close and last 20 completed W-THU closes in this
    # single vintage, matching original close-inclusive ETF MA gate.
    settled=q.loc[q.index.to_period('W-THU')<=reference_week]
    periods=settled['Adj Close'].groupby(settled.index.to_period('W-THU')).last()
    prior=sch.loc[sch.index.to_period('W-THU')==reference_week]
    if prior.empty or len(periods)<20 or periods.index[-1]!=reference_week or settled.index[-1]!=prior.index[-1]:raise ValueError('ETF 20 週 MA 不足')
    close=float(periods.iloc[-1]);avg=float(periods.tail(20).mean())
    return {'market_date':str(prior.index[-1].date()),'close':close,'ma20':avg,'gap':close/avg-1}

def _check_obs(obs):
    if set(obs)!=OBS_KEYS or obs['市場'] not in m.INDEX or type(obs['守低（週）']) is not bool:
        raise ValueError('週因子欄位不符')
    day(obs['週末日']);day(obs['月末日'])
    for key in OBS_KEYS-{'市場','週末日','月末日','守低（週）'}:
        if type(obs[key]) not in (float,int) or not math.isfinite(obs[key]):raise ValueError('週因子數值無效')
    if abs(obs['價格S']-(.65*obs['20週價格Z']+.35*obs['20月價格Z']))>1e-10 or abs(obs['量能S']-(.65*obs['20週量Z']+.35*obs['20月量Z']))>1e-10:
        raise ValueError('週因子加權不一致')
    if obs['月末日']>obs['週末日']:raise ValueError('月因子晚於週期')

def _validate_record(x,previous,seed,fp):
    """Verify content and chain, recover accepted index history and recompute factors."""
    if set(x)!=TOP or x['schema']!=SCHEMA or x['protocol']!=d.PROTOCOL or x['rule']!=RULE or x['formal'] is not False or x['archive_fp']!=fp:
        raise ValueError('聯合封存格式／基準不符')
    if x['previous']!=(v.digest(previous) if previous else None):raise ValueError('聯合封存鏈缺漏')
    if not v.is_hash(x['git_commit'],v.HEX40) or not v.is_hash(x['code_sha256']) or not all(isinstance(x[k],str) and SAFE.fullmatch(x[k]) for k in ('calendar_version','provider_version')) or not all(isinstance(x[k],str) and v.DIGITS.fullmatch(x[k]) for k in ('run_id','attempt')):
        raise ValueError('聯合封存來源不符')
    start=v.timestamp_text(x['started_at_utc']);at=v.timestamp_text(x['observed_at_utc']);op=v.timestamp_text(x['decision_open_utc'])
    date=day(x['decision_date']);wend=day(x['week_end']);per=week(date)
    if not START<=start<=at<op-CUTOFF_GRACE or date!=str(local_day(op).date()) or date!=str(local_day(start).date()) or wend!=str(per.end_time.date()):
        raise ValueError('決策前時間閘門不符')
    if previous and (x['week_end']<=previous['week_end'] or at<=utc(previous['observed_at_utc'])):
        raise ValueError('聯合封存不可重複、倒填或覆寫')
    if set(x['markets'])!=set(m.INDEX) or set(x['etfs'])!=set(m.ETF):raise ValueError('九序列不完整')
    # Packet carries actual calendar used from seed boundary, updated each capture.
    original,_=_seed()
    cal_start=min(q.index[-1] for q in original.values())-pd.Timedelta(days=35)
    cal_end=pd.Timestamp(date)+pd.offsets.MonthEnd(0)+pd.Timedelta(days=14)
    for symbol in m.INDEX:
        r=x['markets'][symbol]
        if set(r)!={'calendar','overlap','append','observation','close_utc','audit'}:raise ValueError('指數證據欄位不符')
        sch=_sched_decode(r['calendar'],m.market(symbol))
        _check_span(sch,cal_start,cal_end)
        if symbol=='TWII':
            g=sch.loc[sch.index.to_period('W-THU')==per]
            if g.empty or str(g.index[0].date())!=date or g.open.iloc[0]!=op:raise ValueError('不是台股該週首個交易日')
        q=m.validate_bars(_decode(r['append'],INDEXCOLS),list(INDEXCOLS))
        old=seed[symbol]
        settled=sch.index[(sch.close+m.GRACE<=start)&(sch.index>old.index[-1])]
        if not q.index.equals(settled) or not len(q) or q.index[0]<=old.index[-1]:raise ValueError('新增指數交易日缺漏')
        if (q.index[0]-old.index[-1]).days>MAX_GAP or (q.index[-1]-old.index[-1]).days>MAX_GAP:raise ValueError('指數延續間隔過大')
        combined=pd.concat([old,q])
        if combined.Close.tail(len(q)+1).pct_change(fill_method=None).abs().gt(.45).any():raise ValueError('指數異常跳價')
        seed[symbol]=combined
        overlap=_decode(r['overlap'],INDEXCOLS)
        wanted=sch.index[(sch.close+m.GRACE<=start)&(sch.index<=old.index[-1])][-10:]
        if not overlap.index.equals(wanted) or len(wanted)!=10:raise ValueError('指數重疊證據不符')
        extra,audit=_joint_audit(symbol,old,pd.concat([overlap,q]),sch,start,fp)
        if audit!=r['audit'] or not np.allclose(extra.to_numpy(),q.to_numpy(),rtol=1e-12,atol=1e-12):raise ValueError('指數重疊稽核不符')
        _check_obs(r['observation'])
        obs,close=_index_observation(symbol,combined,sch,start,per-1)
        if close!=r['close_utc'] or obs['市場']!=symbol:raise ValueError('指數決策日不符')
        for k,val in obs.items():
            actual=r['observation'][k]
            if isinstance(val,(float,int)) and not isinstance(val,bool):
                if not math.isclose(val,actual,rel_tol=1e-10,abs_tol=1e-10):raise ValueError('重算因子不符')
            elif val!=actual:raise ValueError('重算因子不符')
    for symbol in m.ETF:
        r=x['etfs'][symbol]
        base_fields={'calendar','bars','ma20','action_days'}
        optional={'excluded_off_calendar','split_audit'} if symbol=='00662' else {'excluded_off_calendar'}
        if not base_fields.issubset(r) or not set(r).issubset(base_fields|optional):raise ValueError('ETF 證據欄位不符')
        sch=_sched_decode(r['calendar'],'XTAI')
        _check_span(sch,(per-MIN_WINDOW).start_time.normalize(),cal_end)
        q=_decode(r['bars'],ETFCOLS);_check_etf(q)
        expected=sch.index[sch.close+m.GRACE<=start]
        if not q.index.equals(expected) or q.index[0]>pd.Timestamp(date)-pd.Timedelta(weeks=MIN_WINDOW-1):raise ValueError('ETF 完整窗口不符')
        if _split_window(symbol,expected):
            if 'split_audit' not in r or len(sch.index.intersection(SPLIT_HALT)):
                raise ValueError(SPLIT_ERROR)
            a=r['split_audit']
            if not isinstance(a,dict) or not isinstance(a.get('source_columns'),list) or a['source_columns'] not in (list(ETF_CLOSURE_FIELDS),list(ETF_CLOSURE_FIELDS)+['Capital Gains']):
                raise ValueError(SPLIT_ERROR)
            raw=_decode(a['source_rows'],a['source_columns'])
            rebuilt={};excluded=[]
            check=_etf_frame(raw,sch,start,symbol=symbol,exclusions=excluded,split_audit=rebuilt)
            if rebuilt!=a or excluded!=r.get('excluded_off_calendar',[]) or not check.index.equals(q.index) or not np.allclose(check.to_numpy(),q.to_numpy(),rtol=1e-12,atol=1e-12):
                raise ValueError(SPLIT_ERROR)
        elif 'split_audit' in r:raise ValueError(SPLIT_ERROR)
        elif 'excluded_off_calendar' in r:
            excluded=r['excluded_off_calendar']
            closure_date=pd.Timestamp(ETF_CLOSURE_NOTICE['date'])
            prior=pd.Timestamp(ETF_CLOSURE_NOTICE['previous_session'])
            if not isinstance(excluded,list) or len(excluded)!=1 or not isinstance(excluded[0],dict) or set(excluded[0])!=set(ETF_CLOSURE_NOTICE)|{'raw'}:
                raise ValueError('ETF 日曆外行情')
            if not q.index[0]<closure_date<q.index[-1] or closure_date in sch.index or prior not in q.index or not isinstance(excluded[0]['raw'],dict):
                raise ValueError('ETF 日曆外行情')
            if _closure_evidence(excluded[0]['raw'],q.loc[prior])!=excluded[0]:
                raise ValueError('ETF 日曆外行情')
        a=_ma(q,sch,per-1)
        if set(a)!=set(r['ma20']) or a['market_date']!=r['ma20']['market_date'] or any(not math.isclose(a[k],r['ma20'][k],rel_tol=1e-10,abs_tol=1e-10) for k in ('close','ma20','gap')):
            raise ValueError('ETF MA 重算不符')
        if r['action_days']!=int(q.iloc[:,4:].ne(0).any(axis=1).sum()):raise ValueError('ETF 公司行動摘要不符')
    return x

def filename(x):return 'w_'+v.digest(x)+'.json'
def load(root=ROOT):
    seed,fp=_seed();root=Path(root)
    if not root.exists():return [],seed,fp
    if not root.is_dir() or root.is_symlink():raise ValueError('聯合封存目錄不符')
    rows=[]
    for f in root.glob('*.json'):
        if not f.is_file() or f.is_symlink() or f.stat().st_size>MAX_RECORD:raise ValueError('聯合封存檔案大小不符')
        x=json.loads(f.read_text(encoding='utf-8'))
        if f.name!=filename(x):raise ValueError('聯合封存指紋不符')
        rows.append(x)
    rows.sort(key=lambda r:r['week_end'])
    prev=None
    for x in rows:_validate_record(x,prev,seed,fp);prev=x
    return rows,seed,fp

class SourceError(ValueError):
    pass

def prepare(start,records,history,fp,fetch=m.live_fetch,schedule=m.calendar,*,capture=False):
    """Retrieve all nine public sources; no output write. Probe can execute at
    any time, but is never a publishable packet. Return prepared evidence only."""
    start=utc(start)
    window=decision_window(start,schedule) if capture else None
    if capture and window is None:return None
    if capture and records and records[-1]['week_end']>=window['week_end']:return None
    date=local_day(start);current=week(date);ref=current-1
    # In probe mode use latest completed earlier W-THU period, even on a Thu.
    earliest=min(q.index[-1] for q in history.values())
    if date-earliest>pd.Timedelta(days=MAX_GAP):raise ValueError('指數延續間隔過大，需人工核對')
    original,_=_seed()
    cal_start=min(q.index[-1] for q in original.values())-pd.Timedelta(days=35)
    cal_end=date+pd.offsets.MonthEnd(0)+pd.Timedelta(days=14)
    schedules={ex:trading_calendar(ex,cal_start,cal_end,schedule) for ex in ('XTAI','XNYS')}
    markets={};etfs={}
    for symbol in m.INDEX:
        sch=schedules[m.market(symbol)];old=history[symbol]
        since=old.index[-1]-pd.Timedelta(days=35)
        try:
            raw=fetch(symbol,since,date+pd.Timedelta(days=1))
            extra,audit=_joint_audit(symbol,old,raw,sch,start,fp)
            if audit['校驗']=='QUARANTINED_LEGACY_OVERLAP':
                print('SOX QUARANTINED: 2026-12-17 legacy discrepancy 39783000 vs 41630600; raw values retained; excluded from DOE.',flush=True)
            overlap=sch.index[(sch.close+m.GRACE<=start)&(sch.index<=old.index[-1])][-10:]
            raw=raw.copy();raw.index=m.days(raw.index)
            evidence=m.validate_bars(raw.loc[overlap],list(INDEXCOLS))
        except Exception as exc:
            raise SourceError(symbol,str(exc) if str(exc) in m.SAFE_REASONS else '來源或交易日驗證失敗') from None
        obs,close=_index_observation(symbol,pd.concat([old,extra]),sch,start,ref)
        markets[symbol]={'calendar':_sched_rows(sch),'overlap':_frame(evidence,INDEXCOLS),'append':_frame(extra,INDEXCOLS),'observation':obs,'close_utc':close,'audit':audit}
    # Independently adjusted rolling windows: no fixed-archive overlap/scale
    # requirement on ETFs, no permanent failure from ordinary dividend events.
    etf_start=(current-MIN_WINDOW).start_time.normalize()
    tw=trading_calendar('XTAI',etf_start,cal_end,schedule)
    for symbol in m.ETF:
        try:
            raw=fetch(symbol,etf_start,date+pd.Timedelta(days=1))
            exclusions=[];split_audit={}
            etf_sched=etf_calendar(symbol,tw)
            q=_etf_frame(raw,etf_sched,start,exclusions=exclusions,symbol=symbol,split_audit=split_audit)
        except Exception as exc:
            raise SourceError(symbol,str(exc) if str(exc) in m.SAFE_REASONS or str(exc) in {'ETF 缺還原價／公司行動','ETF 缺已完成交易日','ETF 日曆外行情','ETF 價量或公司行動數值無效','ETF 還原因子不一致','ETF 還原價異常跳價',SPLIT_ERROR} else '來源或交易日驗證失敗') from None
        etfs[symbol]={'calendar':_sched_rows(etf_sched),'bars':_frame(q,ETFCOLS),'ma20':_ma(q,etf_sched,ref),
                      'action_days':int(q.iloc[:,4:].ne(0).any(axis=1).sum())}
        if exclusions:etfs[symbol]['excluded_off_calendar']=exclusions
        if split_audit:etfs[symbol]['split_audit']=split_audit
    return {'window':window,'markets':markets,'etfs':etfs,'started_at_utc':iso(start),'archive_fp':fp,'previous':v.digest(records[-1]) if records else None}

def seal(prepared,records,history,at,calendar_version,provider_version,git_commit,run_id,attempt):
    if not prepared or prepared['window'] is None:raise ValueError('試跑不可封存')
    x=dict(schema=SCHEMA,protocol=d.PROTOCOL,rule=RULE,archive_fp=prepared['archive_fp'],
           previous=prepared['previous'],**prepared['window'],started_at_utc=prepared['started_at_utc'],
           observed_at_utc=iso(at),calendar_version=calendar_version,provider_version=provider_version,
           code_sha256=code_hash(),git_commit=git_commit,run_id=str(run_id),attempt=str(attempt),
           markets=prepared['markets'],etfs=prepared['etfs'],formal=False)
    # at is measured only after fetching all evidence. Never use a scheduled or
    # provider timestamp as capture time. Deadline includes one-minute guard.
    _validate_record(x,records[-1] if records else None,dict(history),prepared['archive_fp'])
    return x

def append(x,root=ROOT):
    records,history,fp=load(root)
    if records and records[-1]['week_end']==x['week_end']:return None
    _validate_record(x,records[-1] if records else None,history,fp)
    root=Path(root);root.mkdir(parents=True,exist_ok=True);path=root/filename(x)
    payload=v.canonical(x)+b'\n'
    if len(payload)>MAX_RECORD:raise ValueError('封存檔案過大')
    with path.open('xb') as f:f.write(payload)
    return path

def _first_map(nrs_records):
    return {(r['ticker'],r['as_of_date']):r for r in v.observations(nrs_records) if r['first_observation']}
def joined(records,nrs_records,now):
    """Strict prior, exact market date/close. Changes after decision cannot rewrite
    the result. NRS capture may occur after price capture but before opening."""
    now=utc(now)
    if any(utc(x['observed_at_utc'])>now for x in [*records,*nrs_records]):raise ValueError('封存晚於檢視時點')
    lookup=_first_map(nrs_records);out=[]
    for x in records:
        op=utc(x['decision_open_utc'])
        for symbol,r in x['markets'].items():
            obs=r['observation'];ticker=n.MARKETS[symbol];date=obs['週末日'];q=lookup.get((ticker,date))
            key=None;reason='缺決策前首次 NRS';gate=None;nrsv=None;at=None
            if q is not None and utc(q['observed_at_utc'])<op:
                at=q['observed_at_utc'];nrsv=q['snapshot_sha256']
                if not q['research_sample']:reason='首次版本品質未通過'
                elif q['market_close_utc']!=r['close_utc']:reason='收盤時點不一致'
                elif date<d.START_UTC[:10] or utc(at)<START:reason='協議凍結前資料'
                else:
                    gate=q['price_confirm']=='BOTTOM_CONFIRMED';reason='同日同收盤且決策前首筆 PASS'
                    key=(x['code_sha256'],x['calendar_version'],x['provider_version'],q['source_version'],q['config_sha256'],q['model_code_sha256'],q['calendar_version'])
            if r['audit'].get('校驗')=='QUARANTINED_LEGACY_OVERLAP':
                key=None;gate=None;reason='歷史成交量差異待核實；封存觀察，不列入 DOE 有效樣本'
            low=obs['價格S']<=-1.2 and obs['守低（週）'] and obs['週報酬']>=0
            ma_gate=None if symbol=='SOX' else x['etfs']['0050' if symbol=='TWII' else '00662']['ma20']['gap']<0
            if ma_gate is not None:low=low and ma_gate
            out.append({'week_end':x['week_end'],'decision_date':x['decision_date'],'market':symbol,'market_date':date,
                'market_close_utc':r['close_utc'],'decision_open_utc':x['decision_open_utc'],'market_observed_at':x['observed_at_utc'],
                'market_sha256':v.digest(x),'nrs_sha256':nrsv,'nrs_observed_at':at,'nrs_gate':gate,'reason':reason,
                'group':key,'price_s':obs['價格S'],'volume_s':obs['量能S'],'delta':obs['量差比'],'speed':obs['量能速度'],
                'ma_gate':ma_gate,'low_opportunity':bool(low),'decision_closed':op<=now,'formal':False})
    return out

def outcome_windows(records,expected):
    """Availability only: later separate vintage contains original and exact
    week+4 first-session adjusted opens for all six ETFs. Never compute returns
    or declare a portfolio performance. A missing week is not bridged."""
    expected_by={x['week_end']:x for x in expected};out={}
    for idx,x in enumerate(records):
        end=str((week(x['decision_date'])+4).end_time.date())
        if x['week_end'] not in expected_by or end not in expected_by:continue
        first=x['decision_date'];last=expected_by[end]['decision_date']
        if first!=expected_by[x['week_end']]['decision_date']:continue
        for later in records[idx+1:]:
            if any(later[k]!=x[k] for k in ('calendar_version','provider_version','code_sha256')):continue
            if utc(later['observed_at_utc'])<=utc(expected_by[end]['decision_open_utc']):continue
            # Entire price pair is from the same later vintage, no cross-vintage scale splice.
            if all({first,last}.issubset({row[0] for row in later['etfs'][t]['bars']}) for t in m.ETF):
                out[x['week_end']]={'four_week_end':last,'outcome_vintage':v.digest(later)};break
    return out

def coverage(records,nrs_records,now,schedule=m.calendar):
    expected=expected_decisions(now,schedule);expected_set={x['week_end'] for x in expected}
    expected_by={x['week_end']:x for x in expected}
    rows=joined(records,nrs_records,now)
    outcomes=outcome_windows(records,expected)
    groups={}
    for r in rows:
        if not r['decision_closed'] or r['week_end'] not in expected_set:continue
        decision=expected_by[r['week_end']]
        if r['decision_date']!=decision['decision_date'] or r['decision_open_utc']!=decision['decision_open_utc']:continue
        if r['group'] is None:continue
        k=r['group'];groups.setdefault(k,{m:[] for m in mkt()})[r['market']].append(r)
    summary=[]
    for key,per in sorted(groups.items()):
        # Denominator is all elapsed protocol weeks (conservative; not reset
        # opportunistically after model changes).
        for market,rr in per.items():
            count=len(rr);matured=sum(r['week_end'] in outcomes for r in rr)
            low=sum(r['low_opportunity'] and r['week_end'] in outcomes for r in rr)
            summary.append({'group':v.digest(list(key))[:12],'market':market,'weeks':count,'expected':len(expected),
                            'coverage':count/len(expected) if expected else None,'outcome_windows':matured,
                            'low_opportunities_matured':low,
                            'engineering_threshold':bool(count>=d.MIN_WEEKS and len(expected) and count/len(expected)>=d.MIN_COVERAGE and matured>=d.MIN_WEEKS and low>=d.MIN_LOW)})
    return {'expected':expected,'rows':rows,'outcomes':outcomes,'groups':summary,'formal':False,'evaluated':False}
def mkt():return tuple(m.INDEX)
