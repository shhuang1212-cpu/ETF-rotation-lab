"""GitHub scheduled collector for public weekly evidence only."""
import argparse,os,sys,subprocess
from pathlib import Path
from importlib.metadata import version
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from wealth_os.etf_v43 import joint_vintage as j

def main():
    a=argparse.ArgumentParser()
    a.add_argument('mode',choices=['probe','capture'])
    args=a.parse_args()
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('GITHUB_REPOSITORY')!='shhuang1212-cpu/ETF-rotation-lab' or os.environ.get('GITHUB_EVENT_NAME') not in ('schedule','workflow_dispatch') or os.environ.get('GITHUB_REF')!='refs/heads/main':
        print('Refused: expected repository workflow on main.');return 1
    try:
        records,history,fp=j.load()
        at=j.stamp()
        prepared=j.prepare(at,records,history,fp,capture=args.mode=='capture')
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
