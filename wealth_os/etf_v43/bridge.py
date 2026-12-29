"""Read-only Phase 3.1 adapter. Original user-supplied V4.3.1 frozen market snapshot.
No live data, no orders, no household ledger, no external service.
"""
from datetime import date
from functools import lru_cache
from pathlib import Path
import hashlib,json,itertools
import numpy as np
import pandas as pd
from .v42_lab.engine import load_snapshot,SNAPSHOT
from .v43_execution import history as h,planner as p
ROOT=Path(__file__).resolve().parent
OBS=ROOT/'observations'
CAPS=(.05,.10,.15,.20)
STEPS=(.05,.075,.10)
CONFIRM={"price":"僅價格／週變動確認（研究）","volume":"價量確認（原 V4.3）","full":"價量＋封存新聞差值代理（研究）"}
TRAIN_END=pd.Timestamp("2024-12-31")
STATE={"neutral":"中性","low_unconfirmed":"低位未確認","low_confirmed":"低位已確認","high_trend":"高位趨勢","risk_reduce":"風險降低"}

def verify(root=ROOT):
    root=Path(root);manifest=json.loads((root/'source_hashes.json').read_text())
    files=manifest['original_sha256']
    expected={k:v for k,v in files.items() if k.endswith('.csv')}
    mandatory={f'v42_lab/snapshot/data/index_volume/{t}.TW.csv' for t in p.A}
    mandatory|={f'v42_lab/snapshot/data/index_volume/{t}.csv' for t in p.M}
    mandatory|={'v42_lab/snapshot/dynamic_research/signals.csv','v43_execution/reference_curve.csv','v43_execution/reference.csv','observations/NRS_main_20261226.csv'}
    mandatory|={f'observations/{t}_{freq}.csv' for t in p.M for freq in ('weekly','monthly')}
    if set(expected)!=mandatory:raise ValueError("封存資料清單不完整")
    for rel,sha in expected.items():
        path=root/rel
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
            raise ValueError("封存行情或原研究參考檔未通過雜湊核對："+rel)
    return hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest()
@lru_cache(maxsize=1)
def _loaded(fingerprint):
    data=load_snapshot()
    result=h.run()
    ref=pd.read_csv(ROOT/'v43_execution/reference_curve.csv',index_col='Date',parse_dates=True)
    actual=result["curves"]["v43"]
    cols=['nav','unit','principal','rotation','cost','sell_ratio',*p.A,'cash','buy_00685L','buy_00670L','sell_00685L','sell_00670L','deposit','drawdown']
    try:pd.testing.assert_frame_equal(actual[cols],ref[cols],check_exact=False,rtol=1e-9,atol=1e-6)
    except AssertionError:raise ValueError("封存基準逐日帳務與原版參考不一致，暫停試算") from None
    if h.metrics(actual)['rotations']!=18:raise ValueError("封存基準輪轉日不一致")
    return data,result,float((actual.nav-ref.nav).abs().max())

def load():
    fp=verify();data,result,err=_loaded(fp)
    return data,result,fp,err

def fl(x):return float(x) if pd.notna(x) and np.isfinite(x) else None
def obs_table(m,freq):return pd.read_csv(OBS/f'{m}_{freq}.csv',index_col=0,parse_dates=True).sort_index()
def daily_z(m,d):
    """Exploratory raw-volume 20-day z; not the original duration-adjusted weekly input."""
    raw=pd.read_csv(SNAPSHOT/'data/index_volume'/f'{m}.csv',index_col='Date',parse_dates=True).sort_index().loc[:d]
    if raw.empty or raw.index[-1]!=d:return None,None
    def z(x):
        v=x.tail(21)
        if len(v)!=21 or not np.isfinite(v).all():return None
        prior=v.iloc[:-1];std=prior.std(ddof=1)
        return fl((v.iloc[-1]-prior.mean())/std) if std>0 else None
    return z(raw.Close.where(raw.Close>0)),z(np.log(raw.Volume.where(raw.Volume>0)))

def signal_rows(data,signal_date):
    op,cl,s,ma,freeze=data;d=pd.Timestamp(signal_date)
    if d not in s.index:raise ValueError("只能選封存週決策日")
    w,g,states=p.signal_targets(s,ma);row=s.loc[d];out=[]
    for m in p.M:
        when=pd.Timestamp(row[m+"_observed_close"])
        day_=when.tz_convert('Asia/Taipei' if m=='TWII' else 'America/New_York').tz_localize(None).normalize() if pd.notna(when) else None
        wobs=obs_table(m,'weekly');mobs=obs_table(m,'monthly')
        week=wobs.loc[day_] if day_ is not None and day_ in wobs.index else None
        months=mobs.loc[:day_] if day_ is not None else mobs.iloc[:0]
        mo=months.iloc[-1] if len(months) else None
        wz=fl(week["price_z"]) if week is not None else None;mz=fl(mo["price_z"]) if mo is not None else None
        wv=fl(week["volume_z"]) if week is not None else None;mv=fl(mo["volume_z"]) if mo is not None else None
        # Archived component files are separate; only show a breakdown if it reconciles.
        price=fl(row[m+"_price_s"]);vol=fl(row[m+"_volume_s"])
        okp=all(v is not None for v in (wz,mz,price)) and abs(.65*wz+.35*mz-price)<1e-7
        okv=all(v is not None for v in (wv,mv,vol)) and abs(.65*wv+.35*mv-vol)<1e-7
        dz,dv=daily_z(m,day_) if day_ is not None else (None,None)
        # Observed close timestamp is from original signal file; no NRS data joined into decisions.
        out.append(dict(market=m,observed=str(when) if pd.notna(when) else None,open=str(row[m+"_decision_open"]),price=price,volume=vol,day_z=dz,day_volume_z=dv,week_z=wz if okp else None,month_z=mz if okp else None,week_volume=wv if okv else None,month_volume=mv if okv else None,delta=fl(row[m+"_delta_ratio"]),speed=fl(row[m+"_speed"]),ret=fl(row[m+"_ret"]),score_change=fl(row[m+"_score_change"]),news=fl(row[m+"_news"]),state=STATE.get(states.loc[d,m],'未知'),gap=fl(ma.loc[d,f'etf_{m}_gap']) if m in p.M[:2] else None,gate=bool(g.loc[d,m]) if m in p.M[:2] else None,component_ok=bool(okp and okv)))
    return out,w.loc[d].to_numpy(float),g.loc[d].to_numpy(bool)

def archived_nrs():
    d=pd.read_csv(OBS/'NRS_main_20261226.csv',dtype={'ticker':str},parse_dates=['as_of_date'])
    if d.duplicated(['as_of_date','ticker']).any():raise ValueError("NRS 封存資料鍵值重複")
    d=d[d.ticker.isin(['0050.TW','QQQ','SOXX'])].sort_values('as_of_date').groupby('ticker').tail(1)
    return [{"標的":x.ticker,"資料日":x.as_of_date.date().isoformat(),"正面反應 NRS":fl(x.nrs_pos),"負面反應 NRS":fl(x.nrs_neg),"底部評分":fl(x.bottom_score),"頂部評分":fl(x.top_score),"資料品質":str(x.data_quality),"狀態":str(x.regime_state),"原始正式訊號允許":bool(x.formal_signal_allowed==1)} for x in d.itertuples()]
def preview(data,signal_date,mark,free,budget,mode,confirmed=False,veto=False,last=None,annual=0):
    if type(confirmed) is not bool or type(veto) is not bool or type(annual) is not int or not 0<=annual<=15 or mode not in ('DCA','ROTATE'):raise ValueError("情境參數無效")
    d=pd.Timestamp(signal_date);rows,raw,gate=signal_rows(data,d)
    m=np.asarray(mark,float);f=np.asarray(free,float)
    if m.shape!=(6,) or f.shape!=(6,) or not np.isfinite(np.r_[m,f,budget]).all() or min(m.min(),f.min(),budget)<0 or max(m.max(),f.max(),budget)>1e11 or (f>m+1e-6).any():raise ValueError("虛構市值或可用額度無效")
    reasons=[]
    if not confirmed:reasons.append("尚未確認為虛構歷史情境")
    if veto:reasons.append("家庭風控否決（模擬）")
    if d in data[-1]:reasons.append("原快照凍結交易日")
    if any(any(r[v] is None for v in ("price","volume","delta","speed","ret","score_change")) for r in rows):reasons.append("歷史價量資料不完整；本頁試算拒絕")
    if last is not None and (not isinstance(last,date) or last>d.date()):raise ValueError("上次輪轉日期不可晚於情境日期")
    allow,why=p.permitted(last,annual,d.date())
    if mode=="ROTATE" and not allow:reasons.append(why)
    if reasons:return {"blocks":reasons,"raw":raw,"gate":gate,"result":None}
    # Keep the personal operational overlay, but for hypothetical money values only.
    res=p.plan(m,f,budget,raw,gate,rotate=mode=="ROTATE",operational=True,bond_floor=.10*(m.sum()+budget))
    return {"blocks":[],"raw":raw,"gate":gate,"result":res}

def segment(curve,after=False):
    idx=curve.index
    subset=curve.loc[idx>TRAIN_END] if after else curve.loc[idx<=TRAIN_END]
    if len(subset)<2:raise ValueError("區間不足")
    prior=curve.loc[curve.index<subset.index[0]]
    start=prior.index[-1] if len(prior) else subset.index[0]
    unit=prior.unit.iloc[-1] if len(prior) else 1.;rel=subset.unit/unit
    span=(subset.index[-1]-start).days/365.25
    mdd=float((rel/rel.cummax().clip(lower=1)-1).min())
    cagr=float(rel.iloc[-1]**(1/span)-1)
    return dict(cagr=cagr,mdd=mdd,calmar=cagr/max(-mdd,.005),cumulative=float(rel.iloc[-1]-1),days=int(subset.rotation.sum()))

def grid(data,confirmation="volume"):
    """12 prespecified scenarios; historical selection and evaluation, not fresh OOS."""
    if confirmation not in CONFIRM:raise ValueError("未知確認方案")
    output=[]
    for cap,step in itertools.product(CAPS,STEPS):
        curve,_=h.replay(data,cap=cap,step_cap=step,confirmation=confirmation)
        full=h.metrics(curve);a=segment(curve);b=segment(curve,True)
        annual=int(curve.groupby(curve.index.year).rotation.sum().max())
        peak=float(curve[['00685L','00670L']].sum(axis=1).max())
        output.append(dict(cap=cap,step=step,confirmation=confirmation,train=a,retrospective=b,full=full,peak=peak,annual_max=annual))
    # No promote/execute action. Training-only rank with deterministic ties.
    return sorted(output,key=lambda x:(-x["train"]["calmar"],-x["train"]["cagr"],x["cap"],x["step"]))
