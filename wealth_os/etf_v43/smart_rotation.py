"""Phase 3.6 read-only scenario adapter. No NRS input, trading or account mutation."""
from dataclasses import dataclass
from datetime import date
import numpy as np
import pandas as pd
from . import bridge as b, joint_vintage as j, factor_doe as d
from .v43_execution import planner as p

LABELS={'TWII':'台灣加權','IXIC':'NASDAQ','SOX':'費城半導體'}
TICKERS={'0050':'台灣50','00685L':'台股正二','00662':'NASDAQ原型','00670L':'NASDAQ正二','00830':'費半原型','00865B':'短天期美債'}
FIELDS={'price_s':'價格S','volume_s':'量能S','delta_ratio':'量差比','speed':'量能速度','ret':'週報酬','score_change':'S變動','held_low':'守低（週）'}
BASE=np.zeros(6);BASE[p.O]=p.CORE/3;BASE[p.B]=1-p.CORE
@dataclass
class Evidence:
    source: str
    decision: str | None
    fingerprint: str
    rows: list
    signals: object
    ma: object
    blocks: list
    observed: str = ''
    formal: bool = False

def blank(source,reason,decision=None,fp=''):
    return Evidence(source,decision,fp,[],None,None,[reason])

def finite(x):
    return isinstance(x,(int,float,np.number)) and not isinstance(x,(bool,np.bool_)) and bool(np.isfinite(x))

def time(x):
    t=pd.Timestamp(x)
    if pd.isna(t) or t.tz is None:raise ValueError('缺少有效時區')
    return t.tz_convert('UTC')

def inspect(e):
    """Require all three markets; never calculate a partial target."""
    if e.blocks:return e
    if e.signals is None or e.ma is None or len(e.rows)!=3 or [r['market'] for r in e.rows]!=p.M:
        e.blocks.append('三市場證據缺漏');return e
    for r in e.rows:
        m=r['market']
        if not all(finite(r.get(k)) for k in ('price','volume','week_z','month_z','week_volume','month_volume','delta','speed','ret','score_change')):
            e.blocks.append(m+' 價量因子或分解缺漏')
        elif not (abs(.65*r['week_z']+.35*r['month_z']-r['price'])<1e-7 and abs(.65*r['week_volume']+.35*r['month_volume']-r['volume'])<1e-7):
            e.blocks.append(m+' 加權因子不一致')
        if not isinstance(e.signals.iloc[0][m+'_held_low'],(bool,np.bool_)):
            e.blocks.append(m+' 守低欄位無效')
        try:
            if not time(r['observed'])<time(r['open']):raise ValueError()
        except Exception:e.blocks.append(m+' 非決策前資料')
        if m in p.M[:2] and not finite(r.get('gap')):e.blocks.append(m+' 20週均線缺漏')
    return e

def historical(data,fp,decision,now):
    """Explicitly selected historical archive, never a live-data fallback."""
    dt=pd.Timestamp(decision)
    if dt not in data[2].index or dt.date()>time(now).tz_convert('Asia/Taipei').date():
        return blank('歷史封存','決策日未在已驗證歷史封存內')
    rows,_,_=b.signal_rows(data,dt)
    # Frozen dates in original execution remain blocked.
    blocks=['原始封存凍結日'] if dt in data[-1] else []
    for r in rows:
        try:
            if time(r['open'])>time(now):blocks.append('決策開盤尚未到達')
        except Exception:blocks.append('歷史開盤時點無效')
    return inspect(Evidence('歷史封存',str(dt.date()),fp,rows,data[2].loc[[dt]],data[3].loc[[dt]],blocks))

def sealed(records,fp,now):
    """Only called after j.load() verifies the entire packet chain.
    No skip to an older packet if the latest is missing or quarantined."""
    source='最新聯合週封存'
    now=time(now)
    expected=j.expected_decisions(now)
    if not expected:return blank(source,'協議尚未開始或首個決策日尚未開盤',fp=fp)
    target=expected[-1]
    if not records:return blank(source,'尚無正式聯合週封存；不以 probe 或歷史行情代替',target['decision_date'],fp)
    rows=[r for r in records if time(r['decision_open_utc'])<=now]
    if not rows:return blank(source,'最新封存尚未到決策開盤',target['decision_date'],fp)
    r=rows[-1]
    if any(r[k]!=target[k] for k in ('week_end','decision_date','decision_open_utc')):
        return blank(source,'最新應有週尚未封存；不沿用過期週訊號',target['decision_date'],fp)
    if time(r['observed_at_utc'])>=time(r['decision_open_utc']) or time(r['observed_at_utc'])>now:
        return blank(source,'決策前時間核對失敗',r['decision_date'],fp)
    dt=pd.Timestamp(r['decision_date']);display=[];sig={};ma={};blocks=[]
    for m in p.M:
        z=r['markets'][m];o=z['observation'];a=z['audit']['校驗']
        if a!='PASS':blocks.append(m+' 資料未准入（'+a+'）')
        if not time(z['close_utc'])<=time(r['observed_at_utc']):blocks.append(m+' 收盤時間晚於封存')
        for k,cn in FIELDS.items():sig[m+'_'+k]=o[cn]
        gap=r['etfs'][{'TWII':'0050','IXIC':'00662'}[m]]['ma20']['gap'] if m in p.M[:2] else None
        if m in p.M[:2]:ma['etf_'+m+'_gap']=gap
        display.append(dict(market=m,observed=z['close_utc'],open=r['decision_open_utc'],price=o['價格S'],volume=o['量能S'],week_z=o['20週價格Z'],month_z=o['20月價格Z'],week_volume=o['20週量Z'],month_volume=o['20月量Z'],delta=o['量差比'],speed=o['量能速度'],ret=o['週報酬'],score_change=o['S變動'],gap=gap,quality=a))
    # Reuse unchanged Phase 3.5B validated packet content, rather than rerun historical signals.
    return inspect(Evidence(source,r['decision_date'],j.v.digest(r),display,pd.DataFrame([sig],index=[dt]),pd.DataFrame([ma],index=[dt]),blocks,r['observed_at_utc']))

def target(e,cap=p.CAP):
    if e.blocks or e.formal:raise ValueError('資料未准入')
    if cap not in b.CAPS:raise ValueError('非預登記正二上限情境')
    w,g,states=d.factors(e.signals,e.ma,True,True)
    raw=w.iloc[0].to_numpy(float).copy()
    raw[p.L]*=cap/p.CAP
    raw[p.B]=1-p.CORE-raw[p.L].sum()
    return raw,g.iloc[0].to_numpy(bool),states.iloc[0].to_dict()

def pool(mark,free,budget):
    mark=np.asarray(mark,float);free=np.asarray(free,float)
    if mark.shape!=(6,) or free.shape!=(6,) or not np.isfinite(np.r_[mark,free,budget]).all() or min(mark.min(),free.min(),budget)<0 or max(mark.max(),budget)>1e9 or (free>mark+1e-6).any() or mark.sum()+budget<=0:
        raise ValueError('虛構市值、可用額或預算無效')
    return mark,free

def compare(e,mark,free,budget,*,confirmed=False,cap=p.CAP,step=p.STEP,last=None,annual=0,risk='independent'):
    """Same hypothetical money values and rules in both branches; no orders returned."""
    if type(confirmed) is not bool or type(annual) is not int or not 0<=annual<=15 or cap not in b.CAPS or step not in b.STEPS:
        raise ValueError('研究設定無效')
    mark,free=pool(mark,free,budget)
    blocks=list(e.blocks)
    if e.formal:blocks.append('僅允許研究來源')
    if not confirmed:blocks.append('尚未確認虛構研究')
    if risk not in ('independent','ready'):blocks.append('唯讀家庭風控未准入；不輸出配置')
    if blocks:return dict(blocks=blocks,results={},formal=False)
    decision=date.fromisoformat(e.decision)
    if last is not None and (type(last) is not date or last>decision):raise ValueError('上次輪轉日不可晚於決策日')
    if annual>0 and (last is None or last.year!=decision.year):raise ValueError('輪轉次數與上次日期不一致')
    if annual==0 and last is not None and last.year==decision.year:raise ValueError('輪轉次數與上次日期不一致')
    raw,gate,states=target(e,cap)
    floor=.10*(mark.sum()+budget)
    allowed,reason=p.permitted(last,annual,decision)
    def run(rotate):
        # If proposed post-DCA bond holding is short of reserve, do not sell bonds.
        out=p.plan(mark,free,budget,raw,gate,rotate=rotate,operational=True,bond_floor=floor,step_cap=step)
        after=out['after'];monthly=np.zeros(6)
        for row in out['orders']:
            if row['類型']=='月存':monthly[p.A.index(row['ETF'])]+=row['預估成交金額']
        return dict(after=after,monthly=monthly,fee=out['fee'],rotation=out['rotation'],reason=out['reason'],
                    exposure=out['after_exposure']/after.sum() if after.sum() else 0.,
                    lever_weight=after[p.L].sum()/after.sum() if after.sum() else 0.,
                    bond_weight=after[p.B]/after.sum() if after.sum() else 0.)
    results={'僅新增資金':run(False)}
    if allowed:results['新增資金＋輪轉']=run(True)
    return dict(blocks=[],results=results,formal=False,raw=raw,gate=gate,states=states,rotation_allowed=allowed,rotation_reason=reason,floor=floor)

def stress(mark,bond_shock=.02):
    """One-time simultaneous equity shock, 2x approximation, no daily path."""
    mark=np.asarray(mark,float)
    if mark.shape!=(6,) or not np.isfinite(mark).all() or (mark<0).any() or not 0<=bond_shock<=.20:raise ValueError('壓測參數無效')
    out=[]
    for drop in (.10,.20,.30):
        shocked=mark.copy();shocked[p.O]*=1-drop;shocked[p.L]*=max(0,1-2*drop);shocked[p.B]*=1-bond_shock
        out.append(dict(shock=drop,loss=float(mark.sum()-shocked.sum()),loss_pct=float(1-shocked.sum()/mark.sum()) if mark.sum()>0 else None,bond=float(shocked[p.B])))
    return out
