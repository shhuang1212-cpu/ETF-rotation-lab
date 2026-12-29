"""Phase 3.2 read-only candidate ingestion. No ledger, order, or archive mutation.
The caller injects calendar and source functions for deterministic offline tests.
All results represent completed sessions, not streaming quotes.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from io import BytesIO
import hashlib,json,zipfile
from urllib.request import urlopen,Request
from urllib.parse import urlencode
import pandas as pd
import numpy as np
from . import bridge as b
from .v43_execution import planner as p
from .v42_lab.engine import SNAPSHOT

OHLC=['Open','High','Low','Close']
BASE=['Open','Close']
GRACE=pd.Timedelta(hours=1)
PRICE_TOL=.005
VOL_TOL=.005
SCALE_TOL=.02
MAX_DAYS=180
ETF=tuple(p.A); INDEX=tuple(p.M); SYMBOLS=INDEX+ETF
TW_CLOSURES=pd.to_datetime(['2022-02-04','2023-01-18','2024-10-31','2026-07-10','2026-10-23'])
SOURCES={'TWII':'Yahoo ^TWII OHLC + TWSE FMTQIK 成交股數',
         'IXIC':'Yahoo ^IXIC OHLC / 指數成交量',
         'SOX':'Yahoo ^SOX OHLC + SOXX ETF 成交股數代理',
         **{t:f'Yahoo {t}.TW 含權息調整開收價及公司行動' for t in ETF}}

@dataclass
class Candidate:
    asof:str
    archive_fp:str
    audit:list
    observations:list
    frames:dict
    weekly:dict
    monthly:dict
    errors:list
    synthetic:bool=False
    @property
    def passed(self):return not self.errors and set(self.frames)==set(SYMBOLS) and len(self.observations)==3
    def packet(self):
        if not self.passed or self.synthetic:raise ValueError('候選未通過，或為測試情境')
        payload={}
        for symbol,frame in self.frames.items():
            payload[f'candidate_append/{symbol}.csv']=frame.to_csv(index_label='Date').encode()
        for name,group in [('weekly',self.weekly),('monthly',self.monthly)]:
            for symbol,frame in group.items():
                payload[f'{name}/{symbol}.csv']=frame.to_csv(index_label='Date').encode()
        manifest={'schema':'wealth-os-market-candidate-v1','status':'candidate_only_not_released','as_of_utc':self.asof,
                  'archive_fingerprint':self.archive_fp,'audit':self.audit,'observations':self.observations,
                  'sha256':{k:hashlib.sha256(v).hexdigest() for k,v in payload.items()}}
        payload['manifest.json']=json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False).encode()
        out=BytesIO()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            for key,value in sorted(payload.items()):z.writestr(key,value)
        return out.getvalue()

def utc(ts):
    stamp=pd.Timestamp(ts)
    if pd.isna(stamp) or stamp.tzinfo is None:raise ValueError('時間必須含時區')
    return stamp.tz_convert('UTC')

def days(idx):
    idx=pd.DatetimeIndex(idx)
    # Yahoo dates are exchange-local. Remove timezone without moving dates.
    if idx.tz is not None:idx=idx.tz_localize(None)
    if idx.hasnans or not idx.is_unique or not idx.equals(idx.normalize()):raise ValueError('日期重複或非日線')
    return idx

def market(symbol):
    return 'XNYS' if symbol in ('IXIC','SOX') else 'XTAI'

def calendar(exchange,start,end):
    import exchange_calendars as xc
    cal=xc.get_calendar(exchange,start=start.date().isoformat(),end=end.date().isoformat())
    sch=cal.schedule.loc[str(start.date()):str(end.date()),['open','close']].copy()
    sch.index=days(sch.index)
    if exchange=='XTAI':sch=sch.drop(TW_CLOSURES,errors='ignore')
    return sch

def validate_schedule(sch,start,end):
    if not {'open','close'}.issubset(sch.columns) or sch.empty:raise ValueError('缺交易日曆')
    sch=sch.copy();sch.index=days(sch.index)
    if not sch.index.is_monotonic_increasing or sch.index.min()<start or sch.index.max()>end:raise ValueError('交易日曆日期錯誤')
    for k in ('open','close'):
        if any(pd.isna(x) or pd.Timestamp(x).tzinfo is None for x in sch[k]):raise ValueError('交易日曆時間缺時區')
        sch[k]=pd.to_datetime(sch[k],utc=True,errors='raise')
    if sch.isna().any().any() or not sch.close.gt(sch.open).all() or not sch.close.is_monotonic_increasing:raise ValueError('交易日曆時間錯誤')
    if ((sch.close-sch.open).dt.total_seconds()>86400).any():raise ValueError('交易時長不合理')
    return sch

def validate_bars(frame,cols):
    if not isinstance(frame,pd.DataFrame) or frame.empty or not set(cols).issubset(frame.columns):raise ValueError('缺必要行情欄位')
    x=frame.copy();x.index=days(x.index)
    x=x.sort_index()
    x[cols]=x[cols].apply(pd.to_numeric,errors='coerce')
    if not np.isfinite(x[cols]).all().all() or not x[cols].gt(0).all().all():raise ValueError('缺值、非正值或無效行情')
    if 'High' in cols and ((x.High<x[['Open','Low','Close']].max(axis=1)).any() or (x.Low>x[['Open','High','Close']].min(axis=1)).any()):raise ValueError('OHLC 不一致')
    return x

def archived():
    data,_,fp,_=b.load()
    op,cl,s,ma,freeze=data
    result={t:pd.DataFrame({'Open':op[t],'Close':cl[t]}) for t in ETF}
    for m in INDEX:
        q=pd.read_csv(SNAPSHOT/'data/index_volume'/f'{m}.csv',index_col='Date',parse_dates=True)
        result[m]=q
    return result,fp

def extract_provider(symbol,frame):
    """Convert a fixed source's raw result; never silently infer actions/volume."""
    if symbol in INDEX:return frame.copy()
    required=['Open','Close','Adj Close','Dividends','Stock Splits']
    if not set(required).issubset(frame.columns):raise ValueError('缺還原價／股利／分割欄')
    q=frame.copy()
    for k in required:q[k]=pd.to_numeric(q[k],errors='coerce')
    q['action']=q['Dividends'].abs()+q['Stock Splits'].abs()
    if 'Capital Gains' in q:q['action']+=pd.to_numeric(q['Capital Gains'],errors='coerce').abs()
    factor=q['Adj Close']/q['Close']
    factor=factor.where(np.isfinite(factor)&factor.gt(0))
    q['Open']=q.Open*factor;q['Close']=q['Adj Close'].where(factor.notna())
    return q[['Open','Close','action']]

def audit_series(symbol,old,provided,sch,asof):
    """Require all scheduled settled sessions; allow a small stable ETF scale offset.
    The returned frame contains only post-archive rows, never altered old rows."""
    cols=BASE if symbol in ETF else OHLC+['Volume']
    q=provided.copy();q.index=days(q.index);q=q.sort_index()
    # Start overlap at last ten scheduled sessions of archive. Missing recent overlap is a hard failure.
    settled=sch.index[sch.close+GRACE<=asof]
    if not len(settled):raise ValueError('無已完成的交易日')
    last=old.index[-1]
    if settled[-1]<last:raise ValueError('檢視時間早於原封存截止')
    overlap=settled[settled<=last][-10:]
    if len(overlap)<5 or not overlap.isin(old.index).all():raise ValueError('封存／交易日曆重疊不足')
    new=settled[settled>last]
    # Reject unexpected past market dates within the checked window. Current unfinished sessions are ignored.
    supplied=q.index[(q.index>=overlap[0])&(q.index<=settled[-1])]
    if not supplied.isin(sch.index).all():raise ValueError('行情出現日曆外日期')
    expected=overlap.append(new)
    if not expected.isin(q.index).all():raise ValueError('重疊或新增交易日缺漏，禁止前填')
    q=validate_bars(q.loc[expected],cols)
    old_overlap=validate_bars(old.loc[overlap],cols)
    scale=1.
    pricecols=BASE if symbol in ETF else OHLC
    ratio=(old_overlap[pricecols]/q.loc[overlap,pricecols]).to_numpy()
    if symbol in ETF:
        if 'action' not in q or not np.isfinite(pd.to_numeric(q.action,errors='coerce')).all():raise ValueError('公司行動資料未完整提供')
        if len(new) and q.loc[new,'action'].ne(0).any():raise ValueError('新增區間有除權息或分割，須核對後另建資料版本')
        scale=float(np.median(ratio))
        if abs(scale-1)>SCALE_TOL:raise ValueError('還原價格絕對尺度偏移超過2%，須人工核對')
    if np.max(np.abs(ratio/scale-1))>PRICE_TOL:raise ValueError('重疊價格偏移超過0.5%')
    if symbol in INDEX:
        vr=(old_overlap.Volume/q.loc[overlap,'Volume']).to_numpy()
        if np.max(np.abs(vr-1))>VOL_TOL:raise ValueError('重疊成交量來源或尺度不一致')
    extra=q.loc[new,cols].copy()
    extra[pricecols]*=scale
    combined=pd.concat([old[cols].tail(1),extra])
    if combined.Close.pct_change(fill_method=None).abs().gt(.45).any():raise ValueError('單日跳價超過45%，須核對權息／異常')
    if not len(extra): raise ValueError('尚無較封存更新的已完成行情')
    audit={'標的':symbol,'來源':SOURCES[symbol],'封存末日':last.date().isoformat(),
           '預期末日':settled[-1].date().isoformat(),'候選末日':extra.index[-1].date().isoformat(),
           '新增日數':len(extra),'重疊日數':len(overlap),'價格尺度係數':round(scale,9),
           '最大重疊價格誤差':float(np.max(np.abs(ratio/scale-1))),
           '校驗':'PASS','原因':'完整且重疊一致；候選未發布'}
    return extra,audit

def z20(v):
    if len(v)<21:return np.nan
    a=np.asarray(v[-21:],float)
    if not np.isfinite(a).all():return np.nan
    sd=a[:-1].std(ddof=1)
    return (a[-1]-a[:-1].mean())/sd if sd>0 else np.nan

def baseline_check(symbol,freq):
    f=b.obs_table(symbol,freq)
    # Frozen original values: independent recomputation of last completed price and normalized volume Z.
    price=z20(f.Close.to_numpy())
    volume=z20(np.log(f.activity.where(f.activity.gt(0))).to_numpy())
    tail=f.iloc[-1]
    if not np.isfinite([price,volume,tail.price_z,tail.volume_z]).all() or max(abs(price-tail.price_z),abs(volume-tail.volume_z))>1e-6:
        raise ValueError(f'{symbol} {freq} 封存 Z 分數獨立核對不一致')
    return f

def append_periods(symbol,old,extra,sch,asof,freq):
    """Extend only completed periods on top of exact archived weekly/monthly observations."""
    tag='weekly' if freq=='W-THU' else 'monthly'
    base=baseline_check(symbol,tag)
    p0=base.index[-1].to_period(freq)
    history=base[['Open','High','Low','Close','volume','activity','price_z','volume_z','delta','ret','speed']].copy()
    allbar=pd.concat([old[OHLC+['Volume']],extra])
    groups=sch.groupby(sch.index.to_period(freq))
    for period,g in groups:
        if period<=p0:continue
        # calendar extends beyond current month's end; exclude in-progress periods.
        if g.close.iloc[-1]+GRACE>asof:continue
        expected=g.index
        q=validate_bars(allbar.reindex(expected),OHLC+['Volume'])
        minutes=(g.close-g.open).dt.total_seconds()/60
        norm=(q.Volume*(270 if market(symbol)=='XTAI' else 390)/minutes).mean()
        row={'Open':q.Open.iloc[0],'High':q.High.max(),'Low':q.Low.min(),'Close':q.Close.iloc[-1],
             'volume':q.Volume.sum(),'activity':norm}
        prev=history.iloc[-1]
        row.update(price_z=z20(np.r_[history.Close.to_numpy(),row['Close']]),volume_z=z20(np.log(np.r_[history.activity.to_numpy(),norm])),
                   delta=row['volume']-prev.volume,ret=row['Close']/prev.Close-1,speed=norm/prev.activity-1)
        if not np.isfinite(list(row.values())).all():raise ValueError('新完整期間無足夠歷史或資料異常')
        history.loc[expected[-1],list(row)]=list(row.values())
    return history

def observe(symbol,weekly,monthly):
    w=weekly.iloc[-1];m=monthly.loc[:weekly.index[-1]].iloc[-1]
    ps=.65*w.price_z+.35*m.price_z;vs=.65*w.volume_z+.35*m.volume_z
    prev=weekly.iloc[-2]
    # Match original score-change convention: align every weekly close to latest completed month.
    prev_m=monthly.loc[:weekly.index[-2]].iloc[-1]
    prev_s=.65*prev.price_z+.35*prev_m.price_z
    return {'市場':symbol,'週末日':weekly.index[-1].date().isoformat(),'月末日':m.name.date().isoformat(),
            '20週價格Z':float(w.price_z),'20月價格Z':float(m.price_z),'20週量Z':float(w.volume_z),'20月量Z':float(m.volume_z),
            '價格S':float(ps),'量能S':float(vs),'量差比':float(w.delta/prev.volume),'量能速度':float(w.speed),
            'S變動':float(ps-prev_s),'週報酬':float(w.ret),'守低（週）':bool(w.Low>=prev.Low and w.Close>=prev.Close)}

def build_candidate(asof,fetch,schedule=calendar,*,synthetic=False,parallel=False):
    now=utc(asof)
    old,fp=archived()
    result=Candidate(str(now),fp,[],[],{},{},{},[],synthetic)
    start=min(v.index[-1] for v in old.values())-pd.Timedelta(days=35)
    now_day=now.tz_convert('Asia/Taipei').tz_localize(None).normalize()
    if now_day<start or now_day-max(v.index[-1] for v in old.values())>pd.Timedelta(days=MAX_DAYS):
        result.errors.append('超過本次封存延展區間；須先建立新封存基準');return result
    # Calendar contains complete boundary month and subsequent week, for complete-period enforcement.
    end=now_day+pd.offsets.MonthEnd(0)+pd.Timedelta(days=9)
    calendars={}
    try:
        for ex in ('XTAI','XNYS'):
            sch=validate_schedule(schedule(ex,start,end),start,end)
            # A truncated calendar can incorrectly label the last partial period complete.
            next_month=now_day.to_period('M').end_time.normalize()+pd.Timedelta(days=1)
            if sch.index[0]>start+pd.Timedelta(days=10) or sch.index[-1]<next_month or sch.close.iloc[-1]<=now:
                raise ValueError('交易日曆未覆蓋週月邊界')
            local='Asia/Taipei' if ex=='XTAI' else 'America/New_York'
            if not (sch.close.dt.tz_convert(local).dt.tz_localize(None).dt.normalize().to_numpy()==sch.index.to_numpy()).all():
                raise ValueError('交易日曆時區與日期不符')
            calendars[ex]=sch
    except Exception as exc:
        result.errors.append(f'交易日曆載入失敗（{type(exc).__name__}）');return result
    def one(symbol):
        try:
            raw=fetch(symbol,start,now_day+pd.Timedelta(days=1))
            return audit_series(symbol,old[symbol],extract_provider(symbol,raw),calendars[market(symbol)],now),None
        except Exception as exc:
            # Do not include external response bodies, URLs, or credential-bearing exceptions.
            message=str(exc) if isinstance(exc,ValueError) and str(exc) in SAFE_REASONS else f'行情來源／校驗失敗（{type(exc).__name__}）'
            return None,message
    if parallel:
        with ThreadPoolExecutor(max_workers=3) as ex:rows=list(ex.map(one,SYMBOLS))
    else:rows=[one(s) for s in SYMBOLS]
    for symbol,(value,error) in zip(SYMBOLS,rows):
        if error:
            result.audit.append({'標的':symbol,'來源':SOURCES[symbol],'封存末日':old[symbol].index[-1].date().isoformat(),'校驗':'BLOCK','原因':error})
            result.errors.append(f'{symbol}：{error}')
        else:
            extra,audit=value;result.frames[symbol]=extra;result.audit.append(audit)
    if result.errors:
        result.frames.clear();return result
    try:
        for symbol in INDEX:
            w=append_periods(symbol,old[symbol],result.frames[symbol],calendars[market(symbol)],now,'W-THU')
            m=append_periods(symbol,old[symbol],result.frames[symbol],calendars[market(symbol)],now,'M')
            result.weekly[symbol]=w;result.monthly[symbol]=m
            obs=observe(symbol,w,m)
            obs['週狀態']='新增完整週' if w.index[-1]>b.obs_table(symbol,'weekly').index[-1] else '尚無新增完整週'
            result.observations.append(obs)
    except Exception as exc:
        result.errors.append(f'週月重算未通過（{type(exc).__name__}）')
        result.frames.clear();result.weekly.clear();result.monthly.clear();result.observations.clear()
    return result

SAFE_REASONS={
'缺必要行情欄位','缺值、非正值或無效行情','OHLC 不一致','日期重複或非日線','缺還原價／股利／分割欄','還原因子不明',
'無已完成的交易日','檢視時間早於原封存截止','封存／交易日曆重疊不足','行情出現日曆外日期','重疊或新增交易日缺漏，禁止前填',
'公司行動資料未完整提供','新增區間有除權息或分割，須核對後另建資料版本','還原價格絕對尺度偏移超過2%，須人工核對',
'重疊價格偏移超過0.5%','重疊成交量來源或尺度不一致','單日跳價超過45%，須核對權息／異常','尚無較封存更新的已完成行情'}

def yahoo(symbol,start,end):
    import yfinance as yf
    q=yf.Ticker(symbol).history(start=start.date().isoformat(),end=end.date().isoformat(),auto_adjust=False,actions=True,timeout=12)
    if q.empty:raise ValueError('缺必要行情欄位')
    q.index=days(q.index)
    return q

def tw_volume(start,end):
    parts=[]
    for m in pd.period_range(start,end-pd.Timedelta(days=1),freq='M'):
        url='https://www.twse.com.tw/exchangeReport/FMTQIK?'+urlencode({'date':m.start_time.strftime('%Y%m01'),'response':'json'})
        with urlopen(Request(url,headers={'User-Agent':'FamilyWealthResearch/0.18'}),timeout=12) as response:
            payload=json.loads(response.read(2_000_000))
        if not payload.get('data'):
            parts.append(pd.Series(dtype=float));continue
        col=payload['fields'].index('成交股數')
        values={}
        for item in payload['data']:
            y,mm,dd=map(int,item[0].split('/'))
            date=pd.Timestamp(y+1911,mm,dd)
            if date in values:raise ValueError('日期重複或非日線')
            values[date]=int(item[col].replace(',',''))
        parts.append(pd.Series(values,dtype=float))
    return pd.concat(parts).sort_index()

def live_fetch(symbol,start,end):
    if symbol in ETF:return yahoo(symbol+'.TW',start,end)
    q=yahoo('^'+symbol,start,end)
    if symbol=='TWII':q['Volume']=tw_volume(start,end).reindex(q.index)
    elif symbol=='SOX':q['Volume']=yahoo('SOXX',start,end).Volume.reindex(q.index)
    return q[OHLC+['Volume']]
