"""Phase 3.4: immutable prospective collector observations, never trading signals.

One snapshot per distinct input content, containing ONLY the latest per-proxy
row. Source time is not availability: observed_at_utc is the collector's UTC
clock after reading the pinned Git blobs. It does not assert web publication.
No historical rows can be promoted by this module.
"""
from pathlib import Path
from io import BytesIO
from datetime import datetime, timezone
import hashlib
import json
import re
import subprocess
import pandas as pd
from . import nrs_research as n
from . import market_ingest as m

ROOT=Path(__file__).resolve().parent/'nrs_vintages'
SCHEMA='wealth-os-nrs-vintage-v1'
REPOSITORY='shhuang1212-cpu/ETF-rotation-lab'
TICKERS=tuple(n.MARKETS.values())
SOURCE_FILES=('data/nrs_daily_metrics.csv','data/nrs_status.json','data/nrs_events.csv','nrs_config.json','nrs_daily_job.py')
FIELDS=('as_of_date','ticker',*n.RAW,*n.RETURNS)
STATES=('CURRENT_COMPLETE','STALE','UNCONFIRMED_SESSION','NON_SESSION')
TRIGGERS=('workflow_run','schedule','workflow_dispatch')
MODES=('daily-tagged','backfill-tagged','unknown')
HEX64=re.compile(r'[0-9a-f]{64}')
HEX40=re.compile(r'[0-9a-f]{40}')
DIGITS=re.compile(r'[0-9]{1,20}')
DAY=re.compile(r'\d{4}-\d{2}-\d{2}')
MAX_SOURCE=100*1024*1024
MAX_RECORD=64*1024

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
def sha(value):
    return hashlib.sha256(value).hexdigest()
def digest(value):
    return sha(canonical(value))
def iso(value):
    return n.timestamp(value).isoformat()
def date_text(value):
    if not isinstance(value,str) or not DAY.fullmatch(value):raise ValueError('日期格式不符')
    return pd.Timestamp(value).date().isoformat()
def timestamp_text(value):
    if not isinstance(value,str) or iso(value)!=value:raise ValueError('須為標準 UTC 時戳')
    return n.timestamp(value)
def is_hash(value,pattern=HEX64):
    return isinstance(value,str) and pattern.fullmatch(value) is not None

def mode_from_subject(subject):
    r=re.fullmatch(r'chore\(nrs\): update NRS v[0-9.]+ data \((daily|backfill)\) \[skip ci\]',subject.strip())
    return r.group(1)+'-tagged' if r else 'unknown'

def _git(root,*args):
    # Git arguments are fixed or validated SHA; never use shell interpolation.
    return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL,timeout=30)
def read_git_source(root):
    """Read all inputs from one Git commit, not mutable worktree files."""
    root=Path(root)
    commit=_git(root,'rev-parse','HEAD').decode().strip()
    status_commit=_git(root,'log','-1','--format=%H',commit,'--','data/nrs_status.json').decode().strip()
    if not is_hash(commit,HEX40) or not is_hash(status_commit,HEX40):
        raise ValueError('來源 Git 版本不符')
    subject=_git(root,'show','-s','--format=%s',status_commit).decode().strip()
    blobs={}
    for path in SOURCE_FILES:
        obj=commit+':'+path
        size=int(_git(root,'cat-file','-s',obj))
        if not 0<size<=MAX_SOURCE:raise ValueError('來源檔案大小不符')
        raw=_git(root,'show',obj)
        if len(raw)!=size:raise ValueError('來源 Git blob 長度不符')
        blobs[path]=raw
    return blobs,commit,status_commit,mode_from_subject(subject)

def _load_inputs(blobs):
    if set(blobs)!=set(SOURCE_FILES) or any(not isinstance(v,bytes) or not 0<len(v)<=MAX_SOURCE for v in blobs.values()):
        raise ValueError('來源檔案不完整')
    status=json.loads(blobs['data/nrs_status.json'].decode('utf-8-sig'))
    cfg=json.loads(blobs['nrs_config.json'].decode('utf-8-sig'))
    if status.get('version')!='1.3.0-causal':raise ValueError('來源 NRS 版本變更，須人工核對')
    if not isinstance(cfg.get('system',{}).get('version'),str) or not re.fullmatch(r'[A-Za-z0-9.\-_]{1,64}',cfg['system']['version']):
        raise ValueError('NRS 設定版本不符')
    if set(cfg.get('targets',{}))!=set(TICKERS):raise ValueError('代理標的設定不符')
    if type(cfg['system'].get('formal_signal_allowed')) is not bool or cfg['system']['formal_signal_allowed']!=status.get('formal_signal_allowed'):
        raise ValueError('來源正式旗標不一致')
    for key in ('total_unique_events','completed_5d_car_records'):
        if type(status.get(key)) is not int or status[key]<0:raise ValueError('來源事件摘要不符')
    raw=pd.read_csv(BytesIO(blobs['data/nrs_daily_metrics.csv']),dtype={'ticker':str,'as_of_date':str})
    if any(set(x)!=set(FIELDS) for x in status.get('latest_ticker_metrics',[])):
        raise ValueError('最新 NRS 欄位不完整')
    frame,stamp=n.validated(raw,status)
    # JSON-normalized latest observations only. Nulls remain null.
    rows=[]
    for item in frame.groupby('ticker').tail(1).to_dict('records'):
        row={k:(str(v.date()) if k=='as_of_date' else None if pd.isna(v) else
                 int(v) if k in ('pos_count','neg_count','formal_signal_allowed') else
                 float(v) if k in n.NUMERIC else str(v)) for k,v in item.items()}
        rows.append(row)
    return rows,status,stamp,cfg['system']['version']

def _expected(exchange,timezone_name,at,schedule):
    local=at.tz_convert(timezone_name).tz_localize(None).normalize()
    start=local-pd.Timedelta(days=24);end=local+pd.Timedelta(days=14)
    sch=m.validate_schedule(schedule(exchange,start,end),start,end)
    if sch.index[0]>start+pd.Timedelta(days=8) or sch.index[-1]<local+pd.Timedelta(days=6):
        raise ValueError('NRS 交易日曆範圍不足')
    close_dates=sch.close.dt.tz_convert(timezone_name).dt.tz_localize(None).dt.normalize()
    if not (close_dates.to_numpy()==sch.index.to_numpy()).all():
        raise ValueError('NRS 交易日曆日期／時區不符')
    completed=sch[sch.close+m.GRACE<=at]
    if completed.empty:raise ValueError('交易日曆無已完成交易日')
    return completed.index[-1].date().isoformat(),sch,start

def _session(row,stamp,observed,schedule):
    ticker=row['ticker'];tz='Asia/Taipei' if ticker=='0050.TW' else 'America/New_York'
    ex='XTAI' if ticker=='0050.TW' else 'XNYS'
    expected_s,sch,start=_expected(ex,tz,stamp,schedule)
    expected_o,_,_=_expected(ex,tz,observed,schedule)
    d=pd.Timestamp(row['as_of_date'])
    close=iso(sch.loc[d,'close']) if d in sch.index else None
    if d>=start and d not in sch.index:state='NON_SESSION'
    elif row['as_of_date']>expected_s:state='UNCONFIRMED_SESSION'
    elif row['as_of_date']!=expected_s or row['as_of_date']!=expected_o:state='STALE'
    else:state='CURRENT_COMPLETE'
    return {'expected_at_source':expected_s,'expected_at_capture':expected_o,
            'market_close_utc':close,'session_status':state}

def make(blobs,commit,status_commit,mode,trigger,run_id,attempt,observed_at,calendar_version,schedule=m.calendar):
    rows,status,stamp,cfg_version=_load_inputs(blobs)
    observed=n.timestamp(observed_at)
    if observed<stamp:raise ValueError('來源匯出時間晚於收集時間')
    hashes={path:sha(blobs[path]) for path in SOURCE_FILES}
    out=dict(schema=SCHEMA,repository=REPOSITORY,source_branch='main',source_commit=commit,
             source_status_commit=status_commit,source_mode=mode,trigger=trigger,run_id=str(run_id),
             run_attempt=str(attempt),source_updated_at_utc=iso(stamp),observed_at_utc=iso(observed),
             source_version=status['version'],config_version=cfg_version,calendar_version=calendar_version,
             source_hashes=hashes,input_fingerprint=digest(hashes),
             source_formal_signal_allowed=status['formal_signal_allowed'],
             total_unique_events=status['total_unique_events'],completed_5d_car_records=status['completed_5d_car_records'],
             rows=[dict(metrics=row,row_sha256=digest(row),**_session(row,stamp,observed,schedule)) for row in rows],
             formal_signal_allowed=False)
    validate(out)
    return out

TOP={'schema','repository','source_branch','source_commit','source_status_commit','source_mode','trigger',
     'run_id','run_attempt','source_updated_at_utc','observed_at_utc','source_version','config_version','calendar_version',
     'source_hashes','input_fingerprint','source_formal_signal_allowed','total_unique_events','completed_5d_car_records','rows','formal_signal_allowed'}
ROW={'metrics','row_sha256','expected_at_source','expected_at_capture','market_close_utc','session_status'}

def validate(v):
    if not isinstance(v,dict) or set(v)!=TOP or v['schema']!=SCHEMA or v['repository']!=REPOSITORY or v['source_branch']!='main':
        raise ValueError('NRS 封存格式不符')
    if not all(is_hash(v[k],HEX40) for k in ('source_commit','source_status_commit')):
        raise ValueError('NRS Git 版本不符')
    if v['source_mode'] not in MODES or v['trigger'] not in TRIGGERS or not all(isinstance(v[k],str) and DIGITS.fullmatch(v[k]) for k in ('run_id','run_attempt')):
        raise ValueError('NRS 收集來源不符')
    if v['source_version']!='1.3.0-causal' or any(not isinstance(v[k],str) or not re.fullmatch(r'[A-Za-z0-9.\-_]{1,64}',v[k]) for k in ('config_version','calendar_version')):
        raise ValueError('模型／日曆版本不符')
    if type(v['source_formal_signal_allowed']) is not bool or v['formal_signal_allowed'] is not False:
        raise ValueError('正式旗標不得開放')
    for k in ('total_unique_events','completed_5d_car_records'):
        if type(v[k]) is not int or v[k]<0:raise ValueError('事件摘要不符')
    hashes=v['source_hashes']
    if not isinstance(hashes,dict) or set(hashes)!=set(SOURCE_FILES) or not all(is_hash(x) for x in hashes.values()) or digest(hashes)!=v['input_fingerprint']:
        raise ValueError('輸入指紋不符')
    source=timestamp_text(v['source_updated_at_utc']);observed=timestamp_text(v['observed_at_utc'])
    if observed<source:raise ValueError('收集時間早於來源匯出')
    if not isinstance(v['rows'],list) or len(v['rows'])!=3:raise ValueError('必須保存三代理最新一筆')
    metrics=[]
    for row in v['rows']:
        if not isinstance(row,dict) or set(row)!=ROW or not isinstance(row['metrics'],dict) or set(row['metrics'])!=set(FIELDS):
            raise ValueError('NRS 封存列不符')
        x=row['metrics'];metrics.append(x)
        if digest(x)!=row['row_sha256']:raise ValueError('NRS 列指紋不符')
        d=date_text(x['as_of_date']);es=date_text(row['expected_at_source']);eo=date_text(row['expected_at_capture'])
        if eo<es or row['session_status'] not in STATES:raise ValueError('NRS 交易日期檢查不符')
        tz='Asia/Taipei' if x['ticker']=='0050.TW' else 'America/New_York'
        if es>source.tz_convert(tz).date().isoformat() or eo>observed.tz_convert(tz).date().isoformat():
            raise ValueError('預期交易日期晚於資料時間')
        close=timestamp_text(row['market_close_utc']) if row['market_close_utc'] is not None else None
        if close is not None and close.tz_convert(tz).date().isoformat()!=d:raise ValueError('觀察收盤日不符')
        state=row['session_status']
        if state=='CURRENT_COMPLETE' and not (d==es==eo and close is not None and close+m.GRACE<=source):
            raise ValueError('完整交易日條件不符')
        if state=='STALE' and not (d<=es<=eo and d!=eo):raise ValueError('過期狀態不符')
        if state=='UNCONFIRMED_SESSION' and not d>es:raise ValueError('未完成狀態不符')
        if state=='NON_SESSION' and close is not None:raise ValueError('非交易日狀態不符')
        if state!='CURRENT_COMPLETE' and d==es==eo:raise ValueError('交易日狀態矛盾')
    status={'updated_at_utc':v['source_updated_at_utc'],'formal_signal_allowed':v['source_formal_signal_allowed'],
            'latest_ticker_metrics':metrics}
    n.validated(pd.DataFrame(metrics),status)
    return v

def filename(v):
    return 'v_'+digest(v)+'.json'

def load(root=ROOT):
    root=Path(root)
    if not root.exists():return []
    if not root.is_dir() or root.is_symlink():raise ValueError('封存目錄不符')
    records=[]
    for p in sorted(root.glob('*.json')):
        if not p.is_file() or p.is_symlink() or p.stat().st_size>MAX_RECORD:raise ValueError('封存檔案不符')
        v=json.loads(p.read_text(encoding='utf-8'))
        validate(v)
        if p.name!=filename(v):raise ValueError('封存檔名指紋不符')
        records.append(v)
    records.sort(key=lambda v:timestamp_text(v['observed_at_utc']))
    if len({v['input_fingerprint'] for v in records})!=len(records) or len({v['observed_at_utc'] for v in records})!=len(records):
        raise ValueError('封存重複版本／時間')
    return records

def append(v,root=ROOT):
    """Create-only; existing source content is a no-op, never a refreshed timestamp."""
    validate(v);root=Path(root);existing=load(root)
    if any(x['input_fingerprint']==v['input_fingerprint'] for x in existing):return None
    if existing and timestamp_text(v['observed_at_utc'])<=timestamp_text(existing[-1]['observed_at_utc']):
        raise ValueError('收集時間不可倒填')
    root.mkdir(parents=True,exist_ok=True)
    path=root/filename(v)
    with path.open('xb') as f:f.write(canonical(v)+b'\n')
    return path

def observations(records):
    """First observed market-day only; changed values retained as later versions."""
    seen={};output=[]
    for v in sorted(records,key=lambda r:timestamp_text(r['observed_at_utc'])):
        for row in v['rows']:
            x=row['metrics'];key=(x['ticker'],x['as_of_date'])
            first=key not in seen
            if first:seen[key]=set()
            revision=not first and row['row_sha256'] not in seen[key]
            seen[key].add(row['row_sha256'])
            # A daily-tagged source is only a provenance label, not independent proof of event causality.
            research=bool(first and row['session_status']=='CURRENT_COMPLETE' and v['source_mode']=='daily-tagged' and x['data_quality']=='PASS')
            output.append(dict(x,observed_at_utc=v['observed_at_utc'],source_updated_at_utc=v['source_updated_at_utc'],
                source_commit=v['source_commit'],snapshot_sha256=digest(v),source_mode=v['source_mode'],
                source_version=v['source_version'],config_version=v['config_version'],calendar_version=v['calendar_version'],
                input_fingerprint=v['input_fingerprint'],config_sha256=v['source_hashes']['nrs_config.json'],
                model_code_sha256=v['source_hashes']['nrs_daily_job.py'],source_metrics_sha256=v['source_hashes']['data/nrs_daily_metrics.csv'],
                source_status_sha256=v['source_hashes']['data/nrs_status.json'],source_formal_signal_allowed=v['source_formal_signal_allowed'],
                session_status=row['session_status'],expected_at_source=row['expected_at_source'],
                expected_at_capture=row['expected_at_capture'],market_close_utc=row['market_close_utc'],
                first_observation=first,changed_revision=revision,research_sample=research,formal_eligible=False))
    return output

def first_asof(records,ticker,market_date,decision_open):
    """Return first strict-prior collector observation only, for audit; not an executable signal."""
    if ticker not in TICKERS:raise ValueError('未知 NRS 代理')
    day=date_text(market_date);cutoff=n.timestamp(decision_open)
    for row in observations(records):
        if row['ticker']==ticker and row['as_of_date']==day and row['first_observation']:
            if n.timestamp(row['observed_at_utc'])<cutoff:return dict(row)
            return None
    return None

def csv_bytes(records):
    return pd.DataFrame(observations(records)).to_csv(index=False,na_rep='').encode('utf-8-sig')
