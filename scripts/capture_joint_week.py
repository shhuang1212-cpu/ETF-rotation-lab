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

def diagnostic_fetch(history,at,fetch=m.live_fetch,schedule=m.calendar):
    """Return exactly the source data received; extra printing is probe-only."""
    def get(symbol,start,end):
        raw=fetch(symbol,start,end)
        if symbol in m.INDEX:
            try:
                overlap_diagnostics(symbol,history[symbol],raw,start,end,at,schedule)
            except Exception:
                # Logging must never weaken or replace the original source audit.
                print(f"OVERLAP {symbol}: diagnostics unavailable; original validation still required.",flush=True)
        else:
            print(f"FETCH {symbol}: {len(raw)} source rows; original validation still required.",flush=True)
        return raw
    return get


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
            print('READ-ONLY OVERLAP DIAGNOSTIC v1: no archive or account writes.',flush=True)
            print('Dependency versions:',version('exchange-calendars'),version('yfinance'),version('pandas'),version('numpy'),flush=True)
            print('Reference commit:',subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),flush=True)
            prepared=j.prepare(at,records,history,fp,fetch=diagnostic_fetch(history,at),capture=False)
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
