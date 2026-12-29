"""Phase 3.3: frozen NRS observation alignment; deliberately not a trading engine.

NRS was recomputed in the original repository (including backfill); the CSV has
no per-row publication vintage. A same-market-date match is descriptive only.
The original strategy and its replay are never modified.
"""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from . import bridge as b
from .v43_execution import planner as p

MARKETS={'TWII':'0050.TW','IXIC':'QQQ','SOX':'SOXX'}
TZ={'TWII':'Asia/Taipei','IXIC':'America/New_York','SOX':'America/New_York'}
CSV='NRS_main_20261226.csv'
STATUS='NRS_status_20261226.json'
HASHES={CSV:'88b951d6880a8d436a6db9954517b2f73aeb1a02a847bea78818c544475dd772',
        STATUS:'772160cc21d8a95fd652a34b6ac85b008fb78925df81ed25ec65a784870df118'}
START=pd.Timestamp('2025-01-02')
QUALITY=('PASS','WARMUP_INSUFFICIENT_HISTORY','LOW_EVENT_COVERAGE')
CONFIRMS=('NONE','BOTTOM_CONFIRMED','TOP_CONFIRMED')
REGIMES=('WARMUP_ACCUMULATING','LOW_CONFIDENCE','MIXED_NEWS','POTENTIAL_BOTTOM_DIVERGENCE',
         'POTENTIAL_TOP_DIVERGENCE','BOTH_SENSITIVE','BULL_NEWS_SENSITIVE','BEAR_NEWS_SENSITIVE',
         'NORMAL_REACTION','NO_SIGNAL')
FACTORS=('nrs_pos','nrs_neg','pz','nz','bottom_score','top_score','dominance_d')
RAW=('pos_count','neg_count','pos_weight_sum','neg_weight_sum',*FACTORS,
     'dominant_side','regime_state','data_quality','price_confirm','formal_signal_allowed')
RETURNS=('r_pos_5d','r_pos_20d','r_pos_60d','r_neg_5d','r_neg_20d','r_neg_60d')
NUMERIC=(*RAW[:4],*FACTORS,*RETURNS,'formal_signal_allowed')

def timestamp(v):
    t=pd.Timestamp(v)
    if pd.isna(t) or t.tzinfo is None:raise ValueError('缺少明確時間與時區')
    return t.tz_convert('UTC')

def validated(frame,status):
    """Validate raw shape and status; never promote a backfilled historical row."""
    if set(frame.columns)!=set(('as_of_date','ticker',*RAW,*RETURNS)):
        raise ValueError('NRS 欄位不符')
    d=frame.copy()
    raw_dates=d.as_of_date.astype(str)
    if not raw_dates.str.fullmatch(r'\d{4}-\d{2}-\d{2}').all():
        raise ValueError('NRS 日期格式不符')
    d['as_of_date']=pd.to_datetime(raw_dates,format='%Y-%m-%d',errors='raise')
    if d.duplicated(['as_of_date','ticker']).any() or set(d.ticker)!=set(MARKETS.values()):
        raise ValueError('NRS 日期／標的重複或不符')
    stamp=timestamp(status['updated_at_utc'])
    if d.as_of_date.min()<START or d.as_of_date.max()>stamp.tz_localize(None).normalize():
        raise ValueError('NRS 資料日超出封存範圍')
    for col in NUMERIC:
        raw=d[col]
        val=pd.to_numeric(raw,errors='raise')
        if np.isinf(val).any():raise ValueError('NRS 數值異常')
        # Nullable factors stay missing; never interpret empty as zero.
        d[col]=val
    for col in RAW[:4]:
        if d[col].isna().any() or (d[col]<0).any():raise ValueError('NRS 事件數量／權重異常')
    for col in ('pos_count','neg_count'):
        if (d[col]%1!=0).any():raise ValueError('NRS 件數須為整數')
    if not d.formal_signal_allowed.isin([0,1]).all() or type(status['formal_signal_allowed']) is not bool:
        raise ValueError('NRS 正式旗標異常')
    # Current immutable archive has global off; do not permit inconsistent rows.
    if not status['formal_signal_allowed'] and d.formal_signal_allowed.ne(0).any():
        raise ValueError('NRS 全域旗標與紀錄不符')
    for col,lo,hi,required in [('nrs_pos',-3.5,3.5,False),('nrs_neg',-3.5,3.5,False),
        ('pz',-3.5,3.5,False),('nz',-3.5,3.5,False),('dominance_d',-1,1,False),
        ('bottom_score',0,100,True),('top_score',0,100,True)]:
        x=d[col]
        if (required and x.isna().any()) or (~x.dropna().between(lo,hi)).any():
            raise ValueError('NRS 分數範圍不符')
    for col,allowed in [('data_quality',QUALITY),('price_confirm',CONFIRMS),('regime_state',REGIMES),
                        ('dominant_side',('NONE','MIXED','POS','NEG'))]:
        if not d[col].isin(allowed).all():raise ValueError('NRS 狀態不符')
    good=d.data_quality.eq('PASS')
    if d.loc[good,['nrs_pos','nrs_neg']].isna().any().any() or (d.loc[good,'pos_count']+d.loc[good,'neg_count']<3).any():
        raise ValueError('NRS PASS 與原品質條件不符')
    d=d.sort_values(['ticker','as_of_date']).reset_index(drop=True)
    # Match original status latest rows, including explicit nulls.
    latest=status['latest_ticker_metrics']
    if len(latest)!=3 or {x['ticker'] for x in latest}!=set(MARKETS.values()):
        raise ValueError('NRS 狀態摘要標的不符')
    for row in latest:
        x=d[d.ticker.eq(row['ticker'])].iloc[-1]
        for key,value in row.items():
            a=x[key]
            if key=='as_of_date':a=str(a.date())
            if value is None:
                if not pd.isna(a):raise ValueError('NRS 狀態空值不符')
            elif pd.isna(a) or a!=value:raise ValueError('NRS 狀態摘要與日表不符')
    return d,stamp

def load_archive(root=b.OBS):
    root=Path(root)
    for name,sha in HASHES.items():
        if hashlib.sha256((root/name).read_bytes()).hexdigest()!=sha:
            raise ValueError('NRS 封存指紋不符')
    status=json.loads((root/STATUS).read_text(encoding='utf-8'))
    frame,stamp=validated(pd.read_csv(root/CSV,dtype={'ticker':str,'as_of_date':str}),status)
    return frame,status,stamp

def match_fields(by_date,market,observation,cutoff):
    """Exact exchange-local date only; no future row, forward fill, or fallback.
    Even if the vintage precedes a decision, no timestamped row-level proof exists.
    """
    empty={k:None for k in RAW}
    if pd.isna(observation):
        return dict(empty,nrs_date=None,match=False,eligibility='無市場觀察時間',eligible=False)
    when=timestamp(observation)
    if when>=timestamp(cutoff):raise ValueError('觀察收盤未早於原決策')
    d=when.tz_convert(TZ[market]).tz_localize(None).normalize()
    key=(MARKETS[market],d)
    if key not in by_date.index:
        return dict(empty,nrs_date=None,match=False,eligibility='同交易日無 NRS 紀錄',eligible=False)
    x=by_date.loc[key]
    if isinstance(x,pd.DataFrame):raise ValueError('重複 NRS 紀錄')
    out={k:(None if pd.isna(x[k]) else x[k]) for k in RAW}
    return dict(out,nrs_date=d.date().isoformat(),match=True,
                eligibility='歷史回補無逐日發布版本；不得正式使用',eligible=False)

def aligned(data,archive,stamp):
    """Exact archived weekly decision dates and market observation timestamps."""
    _,_,signals,ma,freeze=data
    _,g,states=p.signal_targets(signals,ma)
    lookup=archive.set_index(['ticker','as_of_date'])
    output=[]
    for d,r in signals.iterrows():
        for m in MARKETS:
            obs=r[m+'_observed_close'];cutoff=r[m+'_decision_open']
            joined=match_fields(lookup,m,obs,cutoff)
            old_state=str(states.loc[d,m])
            ma_ok=bool(g.loc[d,m]) if m in p.M[:2] and pd.notna(ma.loc[d,'etf_'+m+'_gap']) else None
            output.append(dict(decision_date=d,market=m,ticker=MARKETS[m],
                observed_close=str(obs) if pd.notna(obs) else None,decision_open=str(cutoff),
                market_date=timestamp(obs).tz_convert(TZ[m]).date().isoformat() if pd.notna(obs) else None,
                snapshot_before_decision=bool(stamp<=timestamp(cutoff)),frozen=bool(d in freeze),
                price_s=b.fl(r[m+'_price_s']),volume_s=b.fl(r[m+'_volume_s']),
                delta_ratio=b.fl(r[m+'_delta_ratio']),volume_speed=b.fl(r[m+'_speed']),
                weekly_return=b.fl(r[m+'_ret']),price_s_change=b.fl(r[m+'_score_change']),
                old_news_proxy=b.fl(r[m+'_news']),original_state=old_state,ma_gate=ma_ok,
                **joined))
    return pd.DataFrame(output)

def coverage(archive,joined):
    rows=[]
    for m,t in MARKETS.items():
        a=archive[archive.ticker.eq(t)]
        # Denominator only decisions in NRS historical study era; do not exclude missing.
        j=joined[joined.market.eq(m)&joined.decision_date.ge(START)]
        good=j.data_quality.eq('PASS')&j.match
        both=j.nrs_pos.notna()&j.nrs_neg.notna()
        lows=j.original_state.eq('low_confirmed')&~j.frozen
        if m!='SOX':lows &= j.ma_gate.eq(True)
        rows.append(dict(market=m,ticker=t,daily_rows=len(a),daily_pass=int(a.data_quality.eq('PASS').sum()),
            daily_warmup=int(a.data_quality.eq(QUALITY[1]).sum()),daily_low_events=int(a.data_quality.eq(QUALITY[2]).sum()),
            formal_rows=int(a.formal_signal_allowed.eq(1).sum()),weekly_decisions=len(j),same_day=int(j.match.sum()),
            weekly_pass=int((good&both).sum()),original_low=int(lows.sum()),low_with_nrs_pass=int((lows&good&both).sum()),
            low_with_bottom_confirm=int((lows&good&both&j.price_confirm.eq('BOTTOM_CONFIRMED')).sum()),
            eligible=int(j.eligible.sum())))
    return pd.DataFrame(rows)

def candidate_comparison(candidate,fp,archive,stamp):
    """Show dated Phase 3.2 passed rows alongside latest archived context, not joined signals."""
    if candidate is None or not getattr(candidate,'passed',False) or getattr(candidate,'synthetic',True) or candidate.archive_fp!=fp:
        return []
    latest=archive.groupby('ticker').tail(1).set_index('ticker')
    rows=[]
    for r in candidate.observations:
        m=r['市場'];x=latest.loc[MARKETS[m]]
        rows.append(dict(r,**{'NRS 末日':str(x.as_of_date.date()),
             'NRS 封存時間 UTC':str(stamp),'NRS 品質':x.data_quality,
             '同日（僅日期）':str(x.as_of_date.date())==r['週末日'],
             '聯合訊號':'未開放；行情與 NRS 分開顯示'}))
    return rows

def diagnostic_csv(joined):
    # All fields are fixed-source numeric, timestamps or controlled enums. No user text.
    return joined.to_csv(index=False,na_rep='').encode('utf-8-sig')
