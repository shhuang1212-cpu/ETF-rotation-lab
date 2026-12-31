"""GitHub scheduled collector for public weekly evidence only."""
import argparse,os,sys,subprocess
from pathlib import Path
from importlib.metadata import version
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from wealth_os.etf_v43 import joint_vintage as j, market_ingest as m
import pandas as pd
import numpy as np

def overlap_diagnostics(symbol,old,raw,start,end,at,schedule=m.calendar):
    """Show actual public source differences using the same audit window.
    Diagnostic only: no alteration, tolerance change, or alternate data source."""
    sch=m.validate_schedule(schedule(m.market(symbol),start,end),start,end)
    ix=sch.index[(sch.close+m.GRACE<=j.utc(at))&(sch.index<=old.index[-1])][-10:]
    q=raw.copy()
    q.index=m.days(q.index)
    print(f"--- OVERLAP {symbol} | {m.SOURCES[symbol]} | volume tolerance={m.VOL_TOL:.2%} ---",flush=True)
    print("Date | archive_volume | fetched_volume | archive/fetched | gap_pct | OHLC_max_gap_pct | status",flush=True)
    count=0
    for i in ix:
        day=i.date().isoformat()
        if i not in old.index or i not in q.index:
            print(f"{day} | MISSING | BLOCK",flush=True)
            continue
        a=old.loc[i,m.OHLC+['Volume']].astype(float).to_numpy()
        b=q.loc[i,m.OHLC+['Volume']].astype(float).to_numpy()
        if not np.isfinite(a).all() or not np.isfinite(b).all() or np.any(a<=0) or np.any(b<=0):
            print(f"{day} | INVALID | BLOCK",flush=True)
            continue
        ratios=a/b
        vg=float(ratios[-1]-1)
        pg=float(np.max(np.abs(ratios[:-1]-1)))
        good=abs(vg)<=m.VOL_TOL and pg<=m.PRICE_TOL
        count+=int(good)
        print(f"{day} | {a[-1]:.0f} | {b[-1]:.0f} | {ratios[-1]:.8f} | {vg*100:+.5f}% | {pg*100:.5f}% | {'PASS' if good else 'BLOCK'}",flush=True)
    print(f"OVERLAP SUMMARY {symbol}: {count}/{len(ix)} dates within same thresholds; diagnostic only.",flush=True)

def _safe_error(exc):
    # Do not emit arbitrary upstream bodies, URLs, or credentials.
    allowed=m.SAFE_REASONS | {
        'ETF 缺還原價／公司行動','ETF 缺已完成交易日','ETF 日曆外行情',
        'ETF 價量或公司行動數值無效','ETF 還原因子不一致','ETF 還原價異常跳價',
        j.SPLIT_ERROR,'ETF 20 週 MA 不足','缺決策前完整週','新完整期間無足夠歷史或資料異常'
    }
    return str(exc) if isinstance(exc,ValueError) and str(exc) in allowed else type(exc).__name__

def _source_field(symbol,field):
    if symbol=='TWII' and field=='Volume':return 'TWSE FMTQIK 成交股數'
    if symbol=='SOX' and field=='Volume':return 'Yahoo SOXX ETF volume proxy'
    return 'Yahoo '+('^'+symbol if symbol in m.INDEX else symbol+'.TW')

def _display_number(value):
    try:return f"{float(value):.10g}" if np.isfinite(float(value)) else 'NaN/Inf'
    except (ValueError,TypeError):return 'NaN/invalid'

def session_diagnostics(symbol,raw,expected,sch,*,show_valid=False):
    """Show exact expected settled dates/fields; never repair source values."""
    is_index=symbol in m.INDEX
    positive=(m.OHLC+['Volume']) if is_index else ['Open','Close','Adj Close']
    nonnegative=[] if is_index else ['Dividends','Stock Splits']+(['Capital Gains'] if 'Capital Gains' in raw.columns else [])
    cols=positive+nonnegative
    missing=[k for k in cols if k not in raw.columns]
    if missing:print(f"FIELD MISSING {symbol}: {', '.join(missing)}",flush=True)
    q=raw.copy();q.index=m.days(q.index);q=q.sort_index()
    print(f"--- SETTLED SESSIONS {symbol} | expected={len(expected)} | source rows={len(q)} ---",flush=True)
    if len(expected):
        print(f"EXPECTED {symbol}: {expected[0].date()} through {expected[-1].date()}",flush=True)
        extra=q.index[(q.index>=expected[0])&(q.index<=expected[-1])].difference(sch.index)
        for date in extra:
            known=(not is_index and date==pd.Timestamp(j.ETF_CLOSURE_NOTICE['date'])) or (symbol=='00662' and date in j.SPLIT_HALT)
            print(f"OFF-CALENDAR {symbol} {date.date()} | {'CHECK KNOWN CLOSURE/HALT' if known else 'BLOCK'}",flush=True)
    bad=0
    for date in expected:
        if date not in q.index:
            bad+=1;print(f"MISSING SESSION {symbol} {date.date()} | BLOCK",flush=True);continue
        values=pd.to_numeric(q.loc[date].reindex(cols),errors='coerce')
        invalid=[]
        for col in cols:
            val=values[col]
            if not np.isfinite(val) or (val<=0 if col in positive else val<0):
                invalid.append(col)
                print(f"BAD FIELD {symbol} {date.date()} | {col}={_display_number(val)} | {_source_field(symbol,col)} | BLOCK",flush=True)
        if is_index and not invalid:
            if values.High<max(values.Open,values.Low,values.Close) or values.Low>min(values.Open,values.High,values.Close):
                invalid.append('OHLC')
                print(f"BAD OHLC {symbol} {date.date()} | BLOCK",flush=True)
        if invalid:bad+=1
        if show_valid or invalid:
            print(f"ROW {symbol} {date.date()} | "+" | ".join(f"{k}={_display_number(values[k])}" for k in cols)+(" | BLOCK" if invalid else " | PASS"),flush=True)
    print(f"SESSION SUMMARY {symbol}: {len(expected)-bad}/{len(expected)} rows have valid required field values; original gates still required.",flush=True)

def probe_all(records,history,fp,at,fetch=m.live_fetch,schedule=m.calendar):
    """Fetch every source once, diagnose all nine, then run the original strict
    preparation against the exact in-memory responses. No packet/file write."""
    at=j.utc(at);date=j.local_day(at);current=j.week(date);ref=current-1
    original,_=j._seed()
    cal_start=min(q.index[-1] for q in original.values())-pd.Timedelta(days=35)
    cal_end=date+pd.offsets.MonthEnd(0)+pd.Timedelta(days=14)
    end=date+pd.Timedelta(days=1)
    schedules={ex:j.trading_calendar(ex,cal_start,cal_end,schedule) for ex in ('XTAI','XNYS')}
    etf_start=(current-j.MIN_WINDOW).start_time.normalize()
    tw=j.trading_calendar('XTAI',etf_start,cal_end,schedule)
    cache={};errors={};status={}
    for symbol in m.SYMBOLS:
        is_index=symbol in m.INDEX
        old=history[symbol] if is_index else None
        sch=schedules[m.market(symbol)] if is_index else j.etf_calendar(symbol,tw)
        since=old.index[-1]-pd.Timedelta(days=35) if is_index else etf_start
        key=(symbol,since,end)
        try:
            raw=fetch(symbol,since,end)
            cache[key]=raw.copy(deep=True)
        except Exception as exc:
            errors[key]=exc
            status[symbol]='BLOCK FETCH '+_safe_error(exc)
            continue
        settled=sch.index[sch.close+m.GRACE<=at]
        if is_index:
            try:overlap_diagnostics(symbol,old,raw,cal_start,cal_end,at,schedule)
            except Exception as exc:print(f"OVERLAP {symbol}: {_safe_error(exc)}; original gates still required.",flush=True)
        try:
            expected=settled[settled>old.index[-1]] if is_index else settled
            session_diagnostics(symbol,raw,expected,sch,show_valid=is_index)
        except Exception as exc:
            print(f"DIAGNOSTIC {symbol}: {_safe_error(exc)}; original gates still required.",flush=True)
        try:
            if is_index:
                extra,audit=j._joint_audit(symbol,old,raw,sch,at,fp)
                j._index_observation(symbol,pd.concat([old,extra]),sch,at,ref)
                status[symbol]=audit['校驗']
            else:
                q=j._etf_frame(raw,sch,at,symbol=symbol)
                j._ma(q,sch,ref)
                status[symbol]='PASS'
        except Exception as exc:
            status[symbol]='BLOCK '+_safe_error(exc)
    print('=== NINE-SOURCE DIAGNOSTIC SUMMARY ===',flush=True)
    for symbol in m.SYMBOLS:print(f"SUMMARY {symbol}: {status[symbol]}",flush=True)
    def cached(symbol,start,stop):
        key=(symbol,start,stop)
        if key in errors:raise errors[key]
        if key not in cache:raise ValueError('診斷範圍與原始驗證不一致')
        return cache[key].copy(deep=True)
    # Authoritative gate, including original calendar, complete periods, all
    # source checks, and existing exact quarantine rule. No diagnostic bypass.
    prepared=j.prepare(at,records,history,fp,fetch=cached,schedule=schedule,capture=False)
    if any(s.startswith('BLOCK') for s in status.values()):
        raise ValueError('診斷與原始驗證不一致')
    return prepared


def main():
    a=argparse.ArgumentParser()
    a.add_argument('mode',choices=['probe','capture'])
    args=a.parse_args()
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('GITHUB_REPOSITORY')!='shhuang1212-cpu/ETF-rotation-lab' or os.environ.get('GITHUB_EVENT_NAME') not in ('schedule','workflow_dispatch') or os.environ.get('GITHUB_REF')!='refs/heads/main':
        print('Refused: expected repository workflow on main.');return 1
    try:
        records,history,fp=j.load()
        at=j.stamp()
        if args.mode=='probe':
            print('READ-ONLY NINE-SOURCE DIAGNOSTIC v3: no archive or account writes.',flush=True)
            print('Dependency versions:',version('exchange-calendars'),version('yfinance'),version('pandas'),version('numpy'),flush=True)
            print('Reference commit:',subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),flush=True)
            prepared=probe_all(records,history,fp,at)
        else:
            # Keep the original capture behavior and publication gate unchanged.
            prepared=j.prepare(at,records,history,fp,capture=True)
        if prepared is None:
            print('Not first pre-open session, protocol not started, or week already sealed. No write.');return 0
        if args.mode=='probe':
            print('PASS: nine series, calendars, complete prior week, ETF adjusted MA; probe only. No write.');return 0
        sha=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
        packet=j.seal(prepared,records,history,j.stamp(),version('exchange-calendars'),('yf-'+version('yfinance')+'_pd-'+version('pandas')+'_np-'+version('numpy')),sha,os.environ['GITHUB_RUN_ID'],os.environ['GITHUB_RUN_ATTEMPT'])
        path=j.append(packet)
        print('PASS: recorded weekly evidence.' if path else 'Already recorded; no write.')
        return 0
    except j.SourceError as exc:
        print('Source quality gate:',str(exc))
    except Exception:
        print('Calendar, source, archive integrity or pre-open gate failed; no packet published.')
    return 1
if __name__=='__main__':sys.exit(main())
