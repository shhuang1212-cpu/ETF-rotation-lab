import os
import re
import json
import time
import sqlite3
import hashlib
import logging
from datetime import datetime, timezone, timedelta
from difflib import SequenceMatcher
from typing import List, Dict, Any

import numpy as np
import pandas as pd
import yfinance as yf

try:
    import feedparser
    HAS_FEEDPARSER = True
except ImportError:
    HAS_FEEDPARSER = False

try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("NRS_Agent")

CONFIG_PATH = "nrs_config.json"
DB_PATH = os.path.join("data", "nrs_history.db")
EVENTS_CSV_PATH = os.path.join("data", "nrs_events.csv")
METRICS_CSV_PATH = os.path.join("data", "nrs_daily_metrics.csv")
STATUS_JSON_PATH = os.path.join("data", "nrs_status.json")


def init_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS events (
            event_id TEXT PRIMARY KEY,
            published_utc TEXT NOT NULL,
            trade_date_tw TEXT NOT NULL,
            trade_date_us TEXT NOT NULL,
            source TEXT,
            title TEXT NOT NULL,
            url TEXT,
            layer TEXT NOT NULL,
            companies TEXT,
            direction INTEGER NOT NULL,
            importance INTEGER NOT NULL,
            credibility REAL NOT NULL,
            novelty REAL NOT NULL,
            scope REAL NOT NULL,
            weight REAL NOT NULL,
            rationale TEXT,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS event_reactions (
            event_id TEXT NOT NULL,
            ticker TEXT NOT NULL,
            t0_date TEXT,
            raw_ret_1d REAL,
            car_1d REAL,
            raw_ret_3d REAL,
            car_3d REAL,
            raw_ret_5d REAL,
            car_5d REAL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            updated_at_utc TEXT,
            PRIMARY KEY (event_id, ticker),
            FOREIGN KEY (event_id) REFERENCES events(event_id)
        );

        CREATE TABLE IF NOT EXISTS daily_metrics (
            as_of_date TEXT NOT NULL,
            ticker TEXT NOT NULL,
            pos_count INTEGER,
            neg_count INTEGER,
            pos_weight_sum REAL,
            neg_weight_sum REAL,
            r_pos_5d REAL,
            r_pos_20d REAL,
            r_pos_60d REAL,
            r_neg_5d REAL,
            r_neg_20d REAL,
            r_neg_60d REAL,
            nrs_pos REAL,
            nrs_neg REAL,
            pz REAL,
            nz REAL,
            bottom_score REAL,
            top_score REAL,
            regime_state TEXT,
            data_quality TEXT,
            formal_signal_allowed INTEGER,
            PRIMARY KEY (as_of_date, ticker)
        );
        """
    )
    conn.commit()
    return conn


def clean_html(raw_html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw_html or "")
    return re.sub(r"\s+", " ", text).strip()


def normalize_title(title: str) -> str:
    t = re.sub(r"\s*-\s*[^-]+$", "", title or "")
    t = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", " ", t.lower()).strip()
    return t


def is_duplicate_title(norm_title: str, existing_norm_titles: List[str], threshold: float = 0.78) -> bool:
    if not norm_title:
        return True
    for old in existing_norm_titles:
        if SequenceMatcher(None, norm_title, old).ratio() >= threshold:
            return True
    return False


def collect_rss_news(cfg: Dict[str, Any], conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    if not HAS_FEEDPARSER:
        logger.error("尚未安裝 feedparser，無法抓取 RSS。")
        return []

    cutoff_utc = datetime.now(timezone.utc) - timedelta(hours=30)
    cur = conn.execute(
        "SELECT title, url FROM events WHERE created_at_utc >= ?",
        ((datetime.now(timezone.utc) - timedelta(days=7)).isoformat(),),
    )
    rows = cur.fetchall()
    existing_urls = {r[1] for r in rows if r[1]}
    existing_norm_titles = [normalize_title(r[0]) for r in rows if r[0]]

    candidates = []
    max_items = int(cfg["system"].get("max_articles_per_run", 80))
    sim_th = float(cfg["system"].get("dedup_similarity_threshold", 0.78))

    for feed_cfg in cfg.get("rss_feeds", []):
        feed_name = feed_cfg["name"]
        url = feed_cfg["url"]
        try:
            parsed = feedparser.parse(url)
            for entry in parsed.entries:
                link = getattr(entry, "link", "").strip()
                title = clean_html(getattr(entry, "title", ""))
                summary = clean_html(getattr(entry, "summary", ""))[:350]
                if not title or link in existing_urls:
                    continue

                pub_struct = getattr(entry, "published_parsed", None)
                if pub_struct:
                    pub_dt = datetime(*pub_struct[:6], tzinfo=timezone.utc)
                else:
                    pub_dt = datetime.now(timezone.utc)

                if pub_dt < cutoff_utc:
                    continue

                norm_t = normalize_title(title)
                if is_duplicate_title(norm_t, existing_norm_titles, sim_th):
                    continue

                existing_urls.add(link)
                existing_norm_titles.append(norm_t)
                candidates.append({
                    "feed_name": feed_name,
                    "title": title,
                    "summary": summary,
                    "url": link,
                    "published_utc": pub_dt.isoformat(),
                })
                if len(candidates) >= max_items:
                    break
        except Exception as e:
            logger.warning(f"RSS 抓取失敗 [{feed_name}]: {e}")
        if len(candidates) >= max_items:
            break

    logger.info(f"RSS 初步去重後取得 {len(candidates)} 篇候選新聞")
    return candidates


def score_news_with_gemini(candidates: List[Dict[str, Any]], cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not candidates:
        return []
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not HAS_GENAI or not api_key:
        logger.error("缺少 google-genai 套件或 GEMINI_API_KEY 環境變數，跳過 AI 評分。")
        return []

    client = genai.Client(api_key=api_key)
    model_name = cfg["system"].get("gemini_model", "gemini-2.5-flash")
    valid_tickers = list(cfg["targets"].keys())
    scored_events = []

    batch_size = 25
    for start in range(0, len(candidates), batch_size):
        batch = candidates[start:start + batch_size]
        numbered_input = [
            {
                "idx": idx,
                "source": item["feed_name"],
                "published_utc": item["published_utc"],
                "title": item["title"],
                "summary": item["summary"],
            }
            for idx, item in enumerate(batch)
        ]

        prompt = f"""你是專業的半導體與 AI 產業量化研究員。請針對以下候選新聞進行嚴格篩選、事件合併與客觀情緒評分。

【AI 五層產業定義】
- L1_Infra_Power_Cooling: 電力、能源、變壓器、液冷散熱、資料中心機房基建
- L2_Semi_Foundry_HBM: 晶圓代工(TSMC)、GPU/ASIC(NVIDIA/Broadcom)、HBM、記憶體、先進封裝(CoWoS)
- L3_Cloud_Server_CapEx: 雲端服務商(CSP)、AI Server ODM(鴻海/廣達/美超微)、AI 資本支出
- L4_Models_Training_Inference: AI 基礎模型、訓練算力、推論成本、模型競爭
- L5_Apps_Agents_Software: 企業 AI 軟體、AI Agent、自動化與商業變現

【強制評分紀律】
1. 若與上述 AI 五層無直接關聯（例如一般消費電子、純總經八卦、無關個股），設 `is_ai_related = false`。
2. 若同一批內有多篇報導講「同一件事」，只保留最具代表性的一篇，其餘設 `is_duplicate_in_batch = true`。
3. 只能依據新聞公開當下的資訊評估方向與重要度，嚴禁猜測或編造未提及的數據。
4. `direction`: -2(重大利空), -1(一般利空), 0(中性), 1(一般利多), 2(重大利多)。
5. `importance`: 1~5 整數（5 為產業級重大事件如財報/CapEx大幅調整/出口禁令）。
6. `credibility`, `novelty`, `scope`: 0.1~1.0 浮點數（主流財經與官方公告 cred>=0.85；舊聞重炒 novelty<=0.3）。
7. `affected_tickers`: 從 {valid_tickers} 中選出直接受影響的 ETF 代號（可多選，至少 1 個）。

【輸出 JSON 格式】
回傳一個 JSON Array，每個物件包含：
idx, is_ai_related, is_duplicate_in_batch, layer, companies, direction, importance, credibility, novelty, scope, affected_tickers, rationale

【待評估新聞】
{json.dumps(numbered_input, ensure_ascii=False)}
"""
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                ),
            )
            parsed_list = json.loads(resp.text)
            if not isinstance(parsed_list, list):
                continue

            for res in parsed_list:
                idx = res.get("idx")
                if idx is None or not (0 <= idx < len(batch)):
                    continue
                if not res.get("is_ai_related", False) or res.get("is_duplicate_in_batch", False):
                    continue

                direction = int(max(-2, min(2, res.get("direction", 0))))
                if direction == 0:
                    continue

                importance = int(max(1, min(5, res.get("importance", 1))))
                credibility = float(max(0.1, min(1.0, res.get("credibility", 0.7))))
                novelty = float(max(0.1, min(1.0, res.get("novelty", 0.7))))
                scope = float(max(0.1, min(1.0, res.get("scope", 0.5))))
                weight = round(abs(direction) * importance * credibility * novelty * scope, 4)

                raw_tks = [t for t in res.get("affected_tickers", []) if t in valid_tickers]
                if not raw_tks:
                    raw_tks = valid_tickers

                orig = batch[idx]
                event_id = hashlib.sha256(f"{orig['url']}|{orig['title']}".encode("utf-8")).hexdigest()[:16]
                scored_events.append({
                    "event_id": event_id,
                    "published_utc": orig["published_utc"],
                    "source": orig["feed_name"],
                    "title": orig["title"],
                    "url": orig["url"],
                    "layer": str(res.get("layer", "L2_Semi_Foundry_HBM")),
                    "companies": ",".join(res.get("companies", [])[:6]),
                    "direction": direction,
                    "importance": importance,
                    "credibility": credibility,
                    "novelty": novelty,
                    "scope": scope,
                    "weight": weight,
                    "affected_tickers": raw_tks,
                    "rationale": str(res.get("rationale", ""))[:200],
                })
        except Exception as e:
            logger.error(f"Gemini 批次評分失敗: {e}")
        time.sleep(1.0)

    logger.info(f"Gemini 篩選並評分完成，共 {len(scored_events)} 則有效 AI 情緒事件")
    return scored_events


def map_event_to_trade_dates(pub_utc_str: str) -> Dict[str, str]:
    dt_utc = pd.to_datetime(pub_utc_str, utc=True)

    dt_tw = dt_utc.tz_convert("Asia/Taipei")
    tw_date = dt_tw.date()
    if dt_tw.hour > 13 or (dt_tw.hour == 13 and dt_tw.minute >= 30):
        tw_date = tw_date + timedelta(days=1)

    us_date = dt_utc.date()
    if dt_utc.hour >= 21:
        us_date = us_date + timedelta(days=1)

    return {"TW": tw_date.strftime("%Y-%m-%d"), "US": us_date.strftime("%Y-%m-%d")}


def persist_new_events(conn: sqlite3.Connection, events: List[Dict[str, Any]], cfg: Dict[str, Any]) -> int:
    now_utc = datetime.now(timezone.utc).isoformat()
    inserted = 0
    for ev in events:
        td_map = map_event_to_trade_dates(ev["published_utc"])
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO events (
                event_id, published_utc, trade_date_tw, trade_date_us, source, title, url,
                layer, companies, direction, importance, credibility, novelty, scope, weight, rationale, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ev["event_id"], ev["published_utc"], td_map["TW"], td_map["US"],
                ev["source"], ev["title"], ev["url"], ev["layer"], ev["companies"],
                ev["direction"], ev["importance"], ev["credibility"], ev["novelty"],
                ev["scope"], ev["weight"], ev["rationale"], now_utc,
            ),
        )
        if cur.rowcount > 0:
            inserted += 1
            for tk in ev["affected_tickers"]:
                mkt = cfg["targets"][tk]["market"]
                conn.execute(
                    """
                    INSERT OR IGNORE INTO event_reactions (event_id, ticker, t0_date, status, updated_at_utc)
                    VALUES (?, ?, ?, 'PENDING', ?)
                    """,
                    (ev["event_id"], tk, td_map[mkt], now_utc),
                )
    conn.commit()
    logger.info(f"寫入資料庫 {inserted} 筆新事件")
    return inserted


def download_price_history(cfg: Dict[str, Any], lookback_days: int = 420) -> Dict[str, pd.Series]:
    symbols = set(cfg["targets"].keys())
    for info in cfg["targets"].values():
        symbols.add(info["benchmark"])

    start_str = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    prices = {}
    for sym in sorted(symbols):
        try:
            df = yf.download(sym, start=start_str, auto_adjust=True, progress=False)
            if df.empty:
                continue
            if isinstance(df.columns, pd.MultiIndex):
                df = df.droplevel(1, axis=1)
            s = df["Close"].dropna()
            if s.index.tz is not None:
                s.index = s.index.tz_localize(None)
            s.index = pd.to_datetime(s.index).normalize()
            prices[sym] = s.sort_index()
        except Exception as e:
            logger.warning(f"下載股價失敗 [{sym}]: {e}")
    return prices


def update_pending_cars(conn: sqlite3.Connection, cfg: Dict[str, Any], prices: Dict[str, pd.Series]) -> int:
    cur = conn.execute("SELECT event_id, ticker, t0_date FROM event_reactions WHERE status != 'COMPLETED'")
    pending_rows = cur.fetchall()
    updated_cnt = 0
    now_utc = datetime.now(timezone.utc).isoformat()

    for event_id, ticker, t0_str in pending_rows:
        if ticker not in cfg["targets"]:
            continue
        bench = cfg["targets"][ticker]["benchmark"]
        if ticker not in prices or bench not in prices:
            continue

        s_tk = prices[ticker]
        s_bm = prices[bench]
        common_dates = s_tk.index.intersection(s_bm.index).sort_values()
        if len(common_dates) < 10:
            continue

        t0_dt = pd.to_datetime(t0_str)
        pos = int(common_dates.searchsorted(t0_dt))
        if pos <= 0 or pos >= len(common_dates):
            continue

        actual_t0 = common_dates[pos].strftime("%Y-%m-%d")
        p_tk_base = float(s_tk.iloc[s_tk.index.get_loc(common_dates[pos - 1])])
        p_bm_base = float(s_bm.iloc[s_bm.index.get_loc(common_dates[pos - 1])])
        if p_tk_base <= 0 or p_bm_base <= 0:
            continue

        def calc_horizon_car(offset: int):
            target_idx = pos + offset - 1
            if target_idx >= len(common_dates):
                return None, None
            dt_k = common_dates[target_idx]
            r_tk = (float(s_tk.loc[dt_k]) / p_tk_base) - 1.0
            r_bm = (float(s_bm.loc[dt_k]) / p_bm_base) - 1.0
            return round(r_tk, 6), round(r_tk - r_bm, 6)

        raw_1d, car_1d = calc_horizon_car(1)
        raw_3d, car_3d = calc_horizon_car(3)
        raw_5d, car_5d = calc_horizon_car(5)

        if raw_1d is None:
            continue

        status = "COMPLETED" if raw_5d is not None else "PARTIAL"
        conn.execute(
            """
            UPDATE event_reactions
            SET t0_date = ?, raw_ret_1d = ?, car_1d = ?, raw_ret_3d = ?, car_3d = ?,
                raw_ret_5d = ?, car_5d = ?, status = ?, updated_at_utc = ?
            WHERE event_id = ? AND ticker = ?
            """,
            (actual_t0, raw_1d, car_1d, raw_3d, car_3d, raw_5d, car_5d, status, now_utc, event_id, ticker),
        )
        updated_cnt += 1

    conn.commit()
    logger.info(f"完成 {updated_cnt} 筆事件 CAR 計算與狀態更新")
    return updated_cnt


def rolling_zscore_exclude_current(series: pd.Series, lookback: int = 252, min_periods: int = 15) -> pd.Series:
    shifted = series.shift(1)
    mu = shifted.rolling(window=lookback, min_periods=min_periods).mean()
    sd = shifted.rolling(window=lookback, min_periods=min_periods).std(ddof=1)
    z = (series - mu) / sd.replace(0.0, np.nan)
    return z.replace([np.inf, -np.inf], np.nan)


def compute_nrs_and_turning_points(
    conn: sqlite3.Connection, cfg: Dict[str, Any], prices: Dict[str, pd.Series]
) -> List[Dict[str, Any]]:
    w_s = cfg["nrs_params"]["windows"]["short"]
    w_m = cfg["nrs_params"]["windows"]["medium"]
    w_l = cfg["nrs_params"]["windows"]["long"]
    wt_s = cfg["nrs_params"]["weights"]["short"]
    wt_m = cfg["nrs_params"]["weights"]["medium"]
    wt_l = cfg["nrs_params"]["weights"]["long"]
    lookback = int(cfg["nrs_params"].get("zscore_lookback_days", 252))
    min_z_days = int(cfg["nrs_params"].get("min_valid_days_for_z", 15))
    min_ev_q = int(cfg["nrs_params"].get("min_events_per_day_quality", 3))
    formal_allowed = bool(cfg["system"].get("formal_signal_allowed", False))

    latest_summaries = []

    for ticker in cfg["targets"].keys():
        if ticker not in prices or prices[ticker].empty:
            continue
        s_px = prices[ticker]
        td_index = s_px.index

        q = """
        SELECT r.t0_date, e.direction, e.weight, r.car_1d
        FROM event_reactions r
        JOIN events e ON r.event_id = e.event_id
        WHERE r.ticker = ? AND r.car_1d IS NOT NULL
        """
        ev_df = pd.read_sql_query(q, conn, params=(ticker,))
        if ev_df.empty:
            as_of_str = td_index[-1].strftime("%Y-%m-%d")
            summary = {
                "as_of_date": as_of_str, "ticker": ticker,
                "pos_count": 0, "neg_count": 0, "pos_weight_sum": 0.0, "neg_weight_sum": 0.0,
                "r_pos_5d": None, "r_pos_20d": None, "r_pos_60d": None,
                "r_neg_5d": None, "r_neg_20d": None, "r_neg_60d": None,
                "nrs_pos": None, "nrs_neg": None, "pz": None, "nz": None,
                "bottom_score": None, "top_score": None,
                "regime_state": "WARMUP_NO_EVENTS",
                "data_quality": "INSUFFICIENT_DATA",
                "formal_signal_allowed": int(formal_allowed),
            }
            latest_summaries.append(summary)
            continue

        ev_df["t0_date"] = pd.to_datetime(ev_df["t0_date"]).dt.normalize()
        pos_df = ev_df[ev_df["direction"] > 0].copy()
        neg_df = ev_df[ev_df["direction"] < 0].copy()

        pos_df["w_car"] = pos_df["weight"] * pos_df["car_1d"]
        neg_df["w_ncar"] = neg_df["weight"] * (-neg_df["car_1d"])

        daily_pos_w = pos_df.groupby("t0_date")["weight"].sum().reindex(td_index, fill_value=0.0)
        daily_pos_wc = pos_df.groupby("t0_date")["w_car"].sum().reindex(td_index, fill_value=0.0)
        daily_pos_cnt = pos_df.groupby("t0_date")["weight"].count().reindex(td_index, fill_value=0)

        daily_neg_w = neg_df.groupby("t0_date")["weight"].sum().reindex(td_index, fill_value=0.0)
        daily_neg_wc = neg_df.groupby("t0_date")["w_ncar"].sum().reindex(td_index, fill_value=0.0)
        daily_neg_cnt = neg_df.groupby("t0_date")["weight"].count().reindex(td_index, fill_value=0)

        df_calc = pd.DataFrame(index=td_index)
        df_calc["pos_count"] = daily_pos_cnt
        df_calc["neg_count"] = daily_neg_cnt
        df_calc["pos_w"] = daily_pos_w
        df_calc["neg_w"] = daily_neg_w

        for w in (w_s, w_m, w_l):
            sum_pw = daily_pos_w.rolling(w).sum()
            sum_pwc = daily_pos_wc.rolling(w).sum()
            df_calc[f"r_pos_{w}d"] = np.where(sum_pw > 0, sum_pwc / sum_pw, np.nan)

            sum_nw = daily_neg_w.rolling(w).sum()
            sum_nwc = daily_neg_wc.rolling(w).sum()
            df_calc[f"r_neg_{w}d"] = np.where(sum_nw > 0, sum_nwc / sum_nw, np.nan)

            df_calc[f"zr_pos_{w}d"] = rolling_zscore_exclude_current(df_calc[f"r_pos_{w}d"], lookback, min_z_days)
            df_calc[f"zr_neg_{w}d"] = rolling_zscore_exclude_current(df_calc[f"r_neg_{w}d"], lookback, min_z_days)

        df_calc["nrs_pos"] = (
            wt_s * df_calc[f"zr_pos_{w_s}d"] + wt_m * df_calc[f"zr_pos_{w_m}d"] + wt_l * df_calc[f"zr_pos_{w_l}d"]
        )
        df_calc["nrs_neg"] = (
            wt_s * df_calc[f"zr_neg_{w_s}d"] + wt_m * df_calc[f"zr_neg_{w_m}d"] + wt_l * df_calc[f"zr_neg_{w_l}d"]
        )

        df_calc["pz"] = rolling_zscore_exclude_current(daily_pos_w.rolling(w_m).sum(), lookback, min_z_days)
        df_calc["nz"] = rolling_zscore_exclude_current(daily_neg_w.rolling(w_m).sum(), lookback, min_z_days)

        ret_5d = s_px.pct_change(5)
        ret_20d = s_px.pct_change(20)
        ma20 = s_px.rolling(20).mean()
        decel_down = (ret_5d - (ret_20d / 4.0)).clip(-0.05, 0.05) / 0.05
        decel_up = ((ret_20d / 4.0) - ret_5d).clip(-0.05, 0.05) / 0.05

        def clip_0_100(arr):
            return np.clip(arr, 0.0, 100.0)

        s_nz = clip_0_100((df_calc["nz"] / 2.5) * 100.0)
        s_nrs_neg_dull = clip_0_100((-df_calc["nrs_neg"] / 2.5) * 100.0)
        s_down_slow = clip_0_100((decel_down + 1.0) * 50.0)
        s_struct_up = np.where(s_px > ma20, 100.0, np.where(ret_5d > 0, 60.0, 10.0))
        df_calc["bottom_score"] = (0.20 * s_nz + 0.40 * s_nrs_neg_dull + 0.20 * s_down_slow + 0.20 * s_struct_up)

        s_pz = clip_0_100((df_calc["pz"] / 2.5) * 100.0)
        s_nrs_pos_dull = clip_0_100((-df_calc["nrs_pos"] / 2.5) * 100.0)
        s_up_slow = clip_0_100((decel_up + 1.0) * 50.0)
        s_struct_dn = np.where(s_px < ma20, 100.0, np.where(ret_5d < 0, 60.0, 10.0))
        df_calc["top_score"] = (0.20 * s_pz + 0.40 * s_nrs_pos_dull + 0.20 * s_up_slow + 0.20 * s_struct_dn)

        last_dt = td_index[-1]
        row = df_calc.loc[last_dt]
        total_ev_today = int(row["pos_count"] + row["neg_count"])
        has_valid_nrs = pd.notna(row["nrs_pos"]) and pd.notna(row["nrs_neg"])

        if not has_valid_nrs:
            quality = "WARMUP_INSUFFICIENT_HISTORY"
            regime = "WARMUP_ACCUMULATING"
        elif total_ev_today < min_ev_q:
            quality = "LOW_EVENT_COVERAGE"
            regime = "LOW_CONFIDENCE"
        else:
            quality = "PASS"
            if row["nz"] >= 1.0 and row["nrs_neg"] <= -1.0 and row["bottom_score"] >= 60:
                regime = "POTENTIAL_BOTTOM_DIVERGENCE"
            elif row["pz"] >= 1.0 and row["nrs_pos"] <= -1.0 and row["top_score"] >= 60:
                regime = "POTENTIAL_TOP_DIVERGENCE"
            elif row["nrs_pos"] >= 1.0:
                regime = "BULL_NEWS_SENSITIVE"
            elif row["nrs_neg"] >= 1.0:
                regime = "BEAR_NEWS_SENSITIVE"
            else:
                regime = "NORMAL_REACTION"

        def _f(v):
            return None if pd.isna(v) else round(float(v), 4)

        summary = {
            "as_of_date": last_dt.strftime("%Y-%m-%d"),
            "ticker": ticker,
            "pos_count": int(row["pos_count"]),
            "neg_count": int(row["neg_count"]),
            "pos_weight_sum": round(float(row["pos_w"]), 4),
            "neg_weight_sum": round(float(row["neg_w"]), 4),
            "r_pos_5d": _f(row["r_pos_5d"]),
            "r_pos_20d": _f(row["r_pos_20d"]),
            "r_pos_60d": _f(row["r_pos_60d"]),
            "r_neg_5d": _f(row["r_neg_5d"]),
            "r_neg_20d": _f(row["r_neg_20d"]),
            "r_neg_60d": _f(row["r_neg_60d"]),
            "nrs_pos": _f(row["nrs_pos"]),
            "nrs_neg": _f(row["nrs_neg"]),
            "pz": _f(row["pz"]),
            "nz": _f(row["nz"]),
            "bottom_score": _f(row["bottom_score"]),
            "top_score": _f(row["top_score"]),
            "regime_state": regime,
            "data_quality": quality,
            "formal_signal_allowed": int(formal_allowed),
        }
        latest_summaries.append(summary)

        conn.execute(
            """
            INSERT OR REPLACE INTO daily_metrics VALUES (
                :as_of_date, :ticker, :pos_count, :neg_count, :pos_weight_sum, :neg_weight_sum,
                :r_pos_5d, :r_pos_20d, :r_pos_60d, :r_neg_5d, :r_neg_20d, :r_neg_60d,
                :nrs_pos, :nrs_neg, :pz, :nz, :bottom_score, :top_score,
                :regime_state, :data_quality, :formal_signal_allowed
            )
            """,
            summary,
        )

    conn.commit()
    return latest_summaries


def export_artifacts(conn: sqlite3.Connection, latest_summaries: List[Dict[str, Any]], cfg: Dict[str, Any]) -> None:
    events_df = pd.read_sql_query(
        """
        SELECT e.event_id, e.published_utc, e.layer, e.companies, e.direction, e.importance,
               e.weight, r.ticker, r.t0_date, r.car_1d, r.car_3d, r.car_5d, r.status, e.title, e.source
        FROM events e
        LEFT JOIN event_reactions r ON e.event_id = r.event_id
        ORDER BY e.published_utc DESC
        """,
        conn,
    )
    events_df.to_csv(EVENTS_CSV_PATH, index=False, encoding="utf-8-sig")

    metrics_df = pd.read_sql_query(
        "SELECT * FROM daily_metrics ORDER BY as_of_date DESC, ticker ASC",
        conn,
    )
    metrics_df.to_csv(METRICS_CSV_PATH, index=False, encoding="utf-8-sig")

    total_events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    completed_cars = conn.execute("SELECT COUNT(*) FROM event_reactions WHERE status = 'COMPLETED'").fetchone()[0]

    status_payload = {
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "version": cfg["system"]["version"],
        "formal_signal_allowed": bool(cfg["system"]["formal_signal_allowed"]),
        "total_unique_events": total_events,
        "completed_5d_car_records": completed_cars,
        "latest_ticker_metrics": latest_summaries,
    }
    with open(STATUS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(status_payload, f, ensure_ascii=False, indent=2)

    logger.info(f"匯出完成：累計不重複事件 {total_events} 筆，已完成 5D CAR {completed_cars} 筆")


def main():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    conn = init_db(DB_PATH)
    candidates = collect_rss_news(cfg, conn)
    scored_events = score_news_with_gemini(candidates, cfg)
    persist_new_events(conn, scored_events, cfg)

    prices = download_price_history(cfg)
    update_pending_cars(conn, cfg, prices)
    latest_summaries = compute_nrs_and_turning_points(conn, cfg, prices)
    export_artifacts(conn, latest_summaries, cfg)
    conn.close()


if __name__ == "__main__":
    main()
