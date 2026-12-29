"""Run ONLY in the separately installed GitHub workflow; no NRS API/LLM calls."""
import os
import sys
from pathlib import Path
from datetime import datetime, timezone
from importlib.metadata import version
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from wealth_os.etf_v43 import nrs_vintage as v

def main():
    if len(sys.argv)!=2 or os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('GITHUB_REPOSITORY')!=v.REPOSITORY:
        raise SystemExit('僅限原 GitHub Actions 的收集工作執行')
    try:
        blobs,commit,status_commit,mode=v.read_git_source(Path(sys.argv[1]).resolve())
        packet=v.make(blobs,commit,status_commit,mode,os.environ['GITHUB_EVENT_NAME'],
            os.environ['GITHUB_RUN_ID'],os.environ['GITHUB_RUN_ATTEMPT'],
            datetime.now(timezone.utc),version('exchange-calendars'))
        path=v.append(packet)
    except (ValueError,KeyError,TypeError,OSError,RuntimeError) as exc:
        raise SystemExit(f'NRS 收集阻擋：{type(exc).__name__}，未發布新版本') from None
    if path is None:print('來源內容未變，保留原首次收集時間（沒有新版本）')
    else:print('已新增唯讀研究封存：'+path.name)
if __name__=='__main__':main()
