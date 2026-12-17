"""Recompute retrospective tables only. Never score news or write to v1."""

import json
import sqlite3
from pathlib import Path
from contextlib import closing

from nrs_daily_job import download_price_history
from nrs_research import build


def main():
    cfg = json.loads(Path("nrs_config.json").read_text(encoding="utf-8"))
    bars = {}
    download_price_history(cfg, research_bars=bars)
    required = set(cfg["targets"]) | {spec["benchmark"] for spec in cfg["targets"].values()}
    if required - set(bars):
        raise SystemExit("缺行情，保留上次結果，缺少 " + ", ".join(sorted(required - set(bars))))
    with closing(sqlite3.connect("file:data/nrs.db?mode=ro", uri=True)) as conn:
        status = build(conn, cfg, bars, record=False)
    print(json.dumps(status, indent=2, ensure_ascii=False))
    if not all(t["ok"] for t in status["targets"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
