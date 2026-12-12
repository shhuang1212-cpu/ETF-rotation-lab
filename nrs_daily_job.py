import os
import re
import json
import time
import sqlite3
import hashlib
import logging
import difflib
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional

import numpy as np
import pandas as pd
import yfinance as yf

try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False
    genai = None
    types = None

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("NRS_Daily_Job")

CONFIG_PATH = "nrs_config.json"
DATA_DIR = "data"
DB_PATH = os.path.join(DATA_DIR, "nrs.db")
STATUS_JSON_PATH = os.path.join(DATA_DIR, "nrs_status.json")
METRICS_CSV_PATH = os.path.join(DATA_DIR, "nrs_daily_metrics.csv")
EVENTS_CSV_PATH = os.path.join(DATA_DIR, "nrs_events.csv")


def clean_html(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(text))
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_title(title: str) -> str:
    t = clean_html(title).lower()
    t = re.sub(r"[^\w\u4e00-\u9fff]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def is_duplicate_title(norm_title: str, existing_titles: List[str], threshold: float = 0.78) -> bool:
    if not norm_title:
        return True
    for ex in existing_titles:
        if not ex:
            continue
        if norm_title == ex:
            return True
        if difflib.SequenceMatcher(None, norm_title, ex).ratio() >= threshold:
            return True
    return False


def init_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            event_id TEXT PRIMARY KEY,
            published_utc TEXT,
            source TEXT,
            title TEXT,
            url TEXT,
            layer TEXT,
            companies TEXT,
            direction INTEGER,
            importance INTEGER,
            credibility REAL,
            novelty REAL,
            scope REAL,
            weight REAL,
            rationale TEXT,
            created_at_utc TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS event_reactions (
            event_id TEXT,
            ticker TEXT,
            t0_date TEXT,
            car_1d REAL,
            car_3d REAL,
            car_5d REAL,
            status TEXT,
            updated_at_utc TEXT,
            PRIMARY KEY (event_id, ticker)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_metrics (
            as_of_date TEXT,
            ticker TEXT,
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
        )
        """
    )
    conn.commit()
    return conn


def fetch_rss_candidates(cfg: Dict[str, Any], conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    cur = conn.execute("SELECT title, url FROM events")
    rows = cur.fetchall()
    existing_urls = {r[1] for r in rows if r[1]}
    existing_norm_titles = [normalize_title(r[0]) for r in rows if r[0]]
    sim_th = float(cfg["system"].get("dedup_similarity_threshold", 0.78))
    max_articles = int(cfg["system"].get("max_articles_per_run", 80))

    candidates = []
    for feed in cfg.get("rss_feeds", []):
        feed_name = feed.get("name", "RSS")
        url = feed.get("url", "")
        if not url:
            continue
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; NRS-Daily-Bot/1.2)"},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                xml_txt = resp.read().decode("utf-8", errors="ignore")
            root = ET.fromstring(xml_txt)
            for item in root.findall(".//item"):
                title = clean_html(item.findtext("title") or "")
                link = (item.findtext("link") or "").strip()
                desc = clean_html(item.findtext("description") or "")[:300]
                pub_raw = (item.findtext("pubDate") or "").strip()
                if not title or not link:
                    continue
                if link in existing_urls:
                    continue
                norm_t = normalize_title(title)
                if is_duplicate_title(norm_t, existing_norm_titles, sim_th):
                    continue
                try:
                    pub_dt = parsedate_to_datetime(pub_raw)
                    if pub_dt.tzinfo is None:
                        pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                    else:
                        pub_dt = pub_dt.astimezone(timezone.utc)
                except Exception:
                    pub_dt = datetime.now(timezone.utc)

                existing_urls.add(link)
                existing_norm_titles.append(norm_t)
                candidates.append({
                    "feed_name": feed_name,
                    "title": title,
                    "summary": desc,
                    "url": link,
                    "published_utc": pub_dt.isoformat(),
                })
        except Exception as e:
            logger.warning(f"RSS 抓取失敗 [{feed_name}]: {e}")

    candidates.sort(key=lambda x: x["published_utc"], reverse=True)
    candidates = candidates[:max_articles]
    logger.info(f"每日 RSS 去重後共 {len(candidates)} 篇候選新聞")
    return candidates


def score_news_with_gemini(candidates: List[Dict[str, Any]], cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not candidates:
        return []
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not HAS_GENAI or not api_key:
        logger.error("缺少 google-genai 套件或 GEMINI_API_KEY 環境變數。")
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

        prompt = f"""你是客觀的半導體與 AI 產業事件標註員。請針對以下新聞進行 AI 五層產業分類與情緒強度評分。

【AI 五層產業定義】
- L1_Infra_Power_Cooling: 電力、能源、變壓器、液冷散熱、資料中心機房基建
- L2_Semi_Foundry_HBM: 晶圓代工(TSMC)、GPU/ASIC(NVIDIA/Broadcom)、HBM、記憶體、先進封裝(CoWoS)
- L3_Cloud_Server_CapEx: 雲端服務商(CSP)、AI Server ODM(鴻海/廣達/美超微)、AI 資本支出
- L4_Models_Training_Inference: AI 基礎模型、訓練算力、推論成本、模型競爭
- L5_Apps_Agents_Software: 企業 AI 軟體、AI Agent、自動化與商業變現

【評分標準】
- `is_ai_related`: 與 AI 五層相關且具產業/市場意涵設為 true，否則 false。
- `is_duplicate_in_batch`: 同批內重複報導同一事件者設為 true（只留最具代表性的一則）。
- `direction`: -2(重大利空), -1(一般利空), 1(一般利多), 2(重大利多)（中性或無方向設 0）。
- `importance`: 1~5 整數。
- `credibility`, `novelty`, `scope`: 0.1~1.0 浮點數。
- `affected_tickers`: 從 {valid_tickers} 中選出受影響標的（至少 1 個）。

回傳 JSON Array，元素欄位：
idx, is_ai_related, is_duplicate_in_batch, layer, companies, direction, importance, credibility, novelty, scope, affected_tickers, rationale

【新聞清單】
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
        time.sleep(0.8)

    logger.info(f"AI 評分完成，共 {len(scored_events)} 則有效事件")
    return scored_events


def persist_new_events(conn: sqlite3.Connection, scored_events: List[Dict[str, Any]], cfg: Dict[str, Any]) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    for ev in scored_events:
        conn.execute(
            """
            INSERT OR IGNORE INTO events (
                event_id, published_utc, source, title, url, layer, companies,
                direction, importance, credibility, novelty, scope, weight, rationale, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ev["event_id"], ev["published_utc"], ev["source"], ev["title"], ev["url"],
                ev["layer"], ev["companies"], ev["direction"], ev["importance"],
                ev["credibility"], ev["novelty"], ev["scope"], ev["weight"],
                ev["rationale"], now_iso,
            ),
        )
        for tk in ev.get("affected_tickers", []):
            conn.execute(
                """
                INSERT OR IGNORE INTO event_reactions (
                    event_id, ticker, t0_date, car_1d, car_3d, car_5d, status, updated_at_utc
                ) VALUES (?, ?, NULL, NULL, NULL, NULL, 'PENDING', ?)
                """,
                (ev["event_id"], tk, now_iso),
            )
    conn.commit()


def download_price_history(cfg: Dict[str, Any], lookback_days: int = 450) -> Dict[str, pd.Series]:
    all_syms = set()
    for tk, meta in cfg.get("targets", {}).items():
        all_syms.add(tk)
        if meta.get("benchmark"):
            all_syms.add(meta["benchmark"])

    start_str = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    # 往後加 2 天，確保台北時間已收盤的台股 0050.TW 不會因 UTC 時差被截斷
    end_str = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d")

    prices: Dict[str, pd.Series] = {}
    for sym in sorted(all_syms):
        try:
            df = yf.download(sym, start=start_str, end=end_str, auto_adjust=True, progress=False)
            if df.empty:
                continue
            if isinstance(df.columns, pd.MultiIndex):
                df = df.droplevel(1, axis=1)
            s = df["Close"].dropna()
            if s.empty:
                continue
            if s.index.tz is not None:
                s.index = s.index.tz_localize(None)
            s.index = pd.to_datetime(s.index).normalize()
            s = s[~s.index.duplicated(keep="last")].sort_index()
            prices[sym] = s
        except Exception as e:
            logger.warning(f"下載股價失敗 [{sym}]: {e}")
    return prices


def update_pending_cars(conn: sqlite3.Connection, cfg: Dict[str, Any], prices: Dict[str, pd.Series]) -> None:
    cur = conn.execute(
        """
        SELECT r.event_id, r.ticker, e.published_utc
        FROM event_reactions r
        JOIN events e ON r.event_id = e.event_id
        WHERE r.status != 'COMPLETED' OR r.car_5d IS NULL OR r.t0_date IS NULL
        """
    )
    rows = cur.fetchall()
    if not rows:
        return

    now_iso = datetime.now(timezone.utc).isoformat()
    for ev_id, tk, pub_utc in rows:
        meta = cfg["targets"].get(tk, {})
        bm = meta.get("benchmark")
        if tk not in prices or prices[tk].empty:
            continue
        s_tk = prices[tk]
        s_bm = prices.get(bm) if bm else None

        try:
            pub_dt = pd.to_datetime(pub_utc)
            if pub_dt.tzinfo is not None:
                pub_dt = pub_dt.tz_convert("Asia/Taipei" if meta.get("market") == "TW" else "America/New_York")
            pub_day = pub_dt.tz_localize(None).normalize()
        except Exception:
            continue

        td_idx = s_tk.index
        pos = int(td_idx.searchsorted(pub_day, side="left"))
        if pos >= len(td_idx):
            continue

        t0_dt = td_idx[pos]
        t0_str = t0_dt.strftime("%Y-%m-%d")

        def _calc_car(horizon: int) -> Optional[float]:
            if pos == 0 or (pos + horizon - 1) >= len(td_idx):
                return None
            p_prev = float(s_tk.iloc[pos - 1])
            p_end = float(s_tk.iloc[pos + horizon - 1])
            if p_prev <= 0:
                return None
            r_tk = (p_end / p_prev) - 1.0
            if s_bm is not None and not s_bm.empty:
                bm_prev = s_bm.asof(td_idx[pos - 1])
                bm_end = s_bm.asof(td_idx[pos + horizon - 1])
                if pd.notna(bm_prev) and pd.notna(bm_end) and float(bm_prev) > 0:
                    r_bm = (float(bm_end) / float(bm_prev)) - 1.0
                    return round(r_tk - r_bm, 6)
            return round(r_tk, 6)

        c1 = _calc_car(1)
        c3 = _calc_car(3)
        c5 = _calc_car(5)
        if c5 is not None:
            status = "COMPLETED"
        elif c1 is not None:
            status = "PARTIAL"
        else:
            status = "PENDING"

        conn.execute(
            """
            UPDATE event_reactions
            SET t0_date = ?, car_1d = ?, car_3d = ?, car_5d = ?, status = ?, updated_at_utc = ?
            WHERE event_id = ? AND ticker = ?
            """,
            (t0_str, c1, c3, c5, status, now_iso, ev_id, tk),
        )
    conn.commit()


def rolling_zscore_exclude_current(
    series: pd.Series,
    window: int = 252,
    min_periods: int = 15,
    min_std: float = 1e-4,
    clip_limit: float = 3.5,
) -> pd.Series:
    """
    嚴格防偷看滾動 Z-score（排除當日）：
    - 使用 shift(1) 避免將當日極端值納入基準
    - 加上 min_std 下限與 [-clip_limit, +clip_limit] 截斷，避免初期稀疏期出現 +46σ 暴衝
    """
    s = pd.to_numeric(series, errors="coerce")
    shifted = s.shift(1)
    mu = shifted.rolling(window=window, min_periods=min_periods).mean()
    sd = shifted.rolling(window=window, min_periods=min_periods).std()
    safe_sd = sd.where(sd >= min_std, min_std)
    z = (s - mu) / safe_sd
    z = z.where(mu.notna() & sd.notna() & s.notna(), np.nan)
    return z.clip(-clip_limit, clip_limit)


def compute_calibrated_intensity_zscore(
    daily_weight: pd.Series,
    roll_window: int = 20,
    lookback: int = 252,
    min_periods: int = 15,
) -> pd.Series:
    """
    校正版新聞強度 Z-score (PZ / NZ)：
    1. 先做 log1p 壓縮長尾，緩解媒體新聞量暴增與利空偏誤放大效應
    2. 僅在有新聞累積的有效視窗 (roll_sum > 0) 上計算滾動統計，避免早期 0 事件日把標準差壓成極小值
    3. 設定 min_std=0.08 與 clip(-3.5, 3.5)，確保 PZ / NZ 恆在合理常態區間內
    """
    roll_sum = daily_weight.rolling(roll_window, min_periods=1).sum()
    active_log = np.where(roll_sum > 0, np.log1p(roll_sum), np.nan)
    s_active = pd.Series(active_log, index=daily_weight.index, dtype=float)
    return rolling_zscore_exclude_current(
        s_active,
        window=lookback,
        min_periods=min_periods,
        min_std=0.08,
        clip_limit=3.5,
    )


def compute_daily_metrics_range(
    conn: sqlite3.Connection,
    cfg: Dict[str, Any],
    prices: Dict[str, pd.Series],
    start_date_str: str,
) -> List[Dict[str, Any]]:
    """逐日計算 start_date_str 至今之校正版 NRS+ / NRS- / PZ / NZ / 轉折分數並寫入 daily_metrics"""
    w_s = int(cfg["nrs_params"]["windows"]["short"])
    w_m = int(cfg["nrs_params"]["windows"]["medium"])
    w_l = int(cfg["nrs_params"]["windows"]["long"])
    wt_s = float(cfg["nrs_params"]["weights"]["short"])
    wt_m = float(cfg["nrs_params"]["weights"]["medium"])
    wt_l = float(cfg["nrs_params"]["weights"]["long"])
    lookback = int(cfg["nrs_params"].get("zscore_lookback_days", 252))
    min_z_days = int(cfg["nrs_params"].get("min_valid_days_for_z", 15))
    min_ev_q = int(cfg["nrs_params"].get("min_events_per_day_quality", 3))
    formal_allowed = bool(cfg["system"].get("formal_signal_allowed", False))

    start_ts = pd.to_datetime(start_date_str).normalize()
    latest_summaries: List[Dict[str, Any]] = []

    for ticker in cfg["targets"].keys():
        if ticker not in prices or prices[ticker].empty:
            continue
        s_px = prices[ticker]
        td_index = s_px.index

        q = """
        SELECT r.t0_date, e.direction, e.weight, r.car_1d
        FROM event_reactions r
        JOIN events e ON r.event_id = e.event_id
        WHERE r.ticker = ? AND r.t0_date IS NOT NULL
        """
        ev_df = pd.read_sql_query(q, conn, params=(ticker,))

        df_calc = pd.DataFrame(index=td_index)
        if ev_df.empty:
            df_calc["pos_count"] = 0
            df_calc["neg_count"] = 0
            df_calc["pos_w"] = 0.0
            df_calc["neg_w"] = 0.0
            for col in (
                f"r_pos_{w_s}d", f"r_pos_{w_m}d", f"r_pos_{w_l}d",
                f"r_neg_{w_s}d", f"r_neg_{w_m}d", f"r_neg_{w_l}d",
                "nrs_pos", "nrs_neg", "pz", "nz", "bottom_score", "top_score"
            ):
                df_calc[col] = np.nan
        else:
            ev_df["t0_key"] = pd.to_datetime(ev_df["t0_date"]).dt.strftime("%Y-%m-%d")
            td_keys = td_index.strftime("%Y-%m-%d")

            pos_all = ev_df[ev_df["direction"] > 0].copy()
            neg_all = ev_df[ev_df["direction"] < 0].copy()

            daily_pos_w = pd.Series(
                pos_all.groupby("t0_key")["weight"].sum().reindex(td_keys, fill_value=0.0).values,
                index=td_index,
            )
            daily_pos_cnt = pd.Series(
                pos_all.groupby("t0_key")["weight"].count().reindex(td_keys, fill_value=0).values,
                index=td_index,
            )
            daily_neg_w = pd.Series(
                neg_all.groupby("t0_key")["weight"].sum().reindex(td_keys, fill_value=0.0).values,
                index=td_index,
            )
            daily_neg_cnt = pd.Series(
                neg_all.groupby("t0_key")["weight"].count().reindex(td_keys, fill_value=0).values,
                index=td_index,
            )

            pos_car = pos_all[pos_all["car_1d"].notna()].copy()
            neg_car = neg_all[neg_all["car_1d"].notna()].copy()
            pos_car["w_car"] = pos_car["weight"] * pos_car["car_1d"]
            neg_car["w_ncar"] = neg_car["weight"] * (-neg_car["car_1d"])

            daily_pos_w_car = pd.Series(
                pos_car.groupby("t0_key")["weight"].sum().reindex(td_keys, fill_value=0.0).values,
                index=td_index,
            )
            daily_pos_wc = pd.Series(
                pos_car.groupby("t0_key")["w_car"].sum().reindex(td_keys, fill_value=0.0).values,
                index=td_index,
            )
            daily_neg_w_car = pd.Series(
                neg_car.groupby("t0_key")["weight"].sum().reindex(td_keys, fill_value=0.0).values,
                index=td_index,
            )
            daily_neg_wc = pd.Series(
                neg_car.groupby("t0_key")["w_ncar"].sum().reindex(td_keys, fill_value=0.0).values,
                index=td_index,
            )

            df_calc["pos_count"] = daily_pos_cnt
            df_calc["neg_count"] = daily_neg_cnt
            df_calc["pos_w"] = daily_pos_w
            df_calc["neg_w"] = daily_neg_w

            for w in (w_s, w_m, w_l):
                sum_pw = daily_pos_w_car.rolling(w, min_periods=1).sum()
                sum_pwc = daily_pos_wc.rolling(w, min_periods=1).sum()
                df_calc[f"r_pos_{w}d"] = np.where(sum_pw > 0, sum_pwc / sum_pw, np.nan)

                sum_nw = daily_neg_w_car.rolling(w, min_periods=1).sum()
                sum_nwc = daily_neg_wc.rolling(w, min_periods=1).sum()
                df_calc[f"r_neg_{w}d"] = np.where(sum_nw > 0, sum_nwc / sum_nw, np.nan)

                df_calc[f"zr_pos_{w}d"] = rolling_zscore_exclude_current(
                    df_calc[f"r_pos_{w}d"], lookback, min_z_days, min_std=1e-4, clip_limit=3.5
                )
                df_calc[f"zr_neg_{w}d"] = rolling_zscore_exclude_current(
                    df_calc[f"r_neg_{w}d"], lookback, min_z_days, min_std=1e-4, clip_limit=3.5
                )

            df_calc["nrs_pos"] = (
                wt_s * df_calc[f"zr_pos_{w_s}d"]
                + wt_m * df_calc[f"zr_pos_{w_m}d"]
                + wt_l * df_calc[f"zr_pos_{w_l}d"]
            ).clip(-3.5, 3.5)
            df_calc["nrs_neg"] = (
                wt_s * df_calc[f"zr_neg_{w_s}d"]
                + wt_m * df_calc[f"zr_neg_{w_m}d"]
                + wt_l * df_calc[f"zr_neg_{w_l}d"]
            ).clip(-3.5, 3.5)

            # 使用校正版 log1p + 有效日 PZ / NZ，徹底避免 +46σ 暴衝
            df_calc["pz"] = compute_calibrated_intensity_zscore(daily_pos_w, w_m, lookback, min_z_days)
            df_calc["nz"] = compute_calibrated_intensity_zscore(daily_neg_w, w_m, lookback, min_z_days)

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
            df_calc["bottom_score"] = 0.20 * s_nz + 0.40 * s_nrs_neg_dull + 0.20 * s_down_slow + 0.20 * s_struct_up

            s_pz = clip_0_100((df_calc["pz"] / 2.5) * 100.0)
            s_nrs_pos_dull = clip_0_100((-df_calc["nrs_pos"] / 2.5) * 100.0)
            s_up_slow = clip_0_100((decel_up + 1.0) * 50.0)
            s_struct_dn = np.where(s_px < ma20, 100.0, np.where(ret_5d < 0, 60.0, 10.0))
            df_calc["top_score"] = 0.20 * s_pz + 0.40 * s_nrs_pos_dull + 0.20 * s_up_slow + 0.20 * s_struct_dn

        def _f(v):
            return None if pd.isna(v) else round(float(v), 4)

        sub_idx = df_calc.index[df_calc.index >= start_ts]
        for dt_i in sub_idx:
            row = df_calc.loc[dt_i]
            total_ev_d = int(row["pos_count"] + row["neg_count"])
            has_valid_nrs = pd.notna(row["nrs_pos"]) and pd.notna(row["nrs_neg"])

            if not has_valid_nrs:
                quality = "WARMUP_INSUFFICIENT_HISTORY"
                regime = "WARMUP_ACCUMULATING"
            elif total_ev_d < min_ev_q:
                quality = "LOW_EVENT_COVERAGE"
                regime = "LOW_CONFIDENCE"
            else:
                quality = "PASS"
                if pd.notna(row["nz"]) and row["nz"] >= 1.0 and row["nrs_neg"] <= -1.0 and row["bottom_score"] >= 60:
                    regime = "POTENTIAL_BOTTOM_DIVERGENCE"
                elif pd.notna(row["pz"]) and row["pz"] >= 1.0 and row["nrs_pos"] <= -1.0 and row["top_score"] >= 60:
                    regime = "POTENTIAL_TOP_DIVERGENCE"
                elif row["nrs_pos"] >= 1.0:
                    regime = "BULL_NEWS_SENSITIVE"
                elif row["nrs_neg"] >= 1.0:
                    regime = "BEAR_NEWS_SENSITIVE"
                else:
                    regime = "NORMAL_REACTION"

            rec = {
                "as_of_date": dt_i.strftime("%Y-%m-%d"),
                "ticker": ticker,
                "pos_count": int(row["pos_count"]),
                "neg_count": int(row["neg_count"]),
                "pos_weight_sum": round(float(row["pos_w"]), 4),
                "neg_weight_sum": round(float(row["neg_w"]), 4),
                "r_pos_5d": _f(row[f"r_pos_{w_s}d"]),
                "r_pos_20d": _f(row[f"r_pos_{w_m}d"]),
                "r_pos_60d": _f(row[f"r_pos_{w_l}d"]),
                "r_neg_5d": _f(row[f"r_neg_{w_s}d"]),
                "r_neg_20d": _f(row[f"r_neg_{w_m}d"]),
                "r_neg_60d": _f(row[f"r_neg_{w_l}d"]),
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
            conn.execute(
                """
                INSERT OR REPLACE INTO daily_metrics VALUES (
                    :as_of_date, :ticker, :pos_count, :neg_count, :pos_weight_sum, :neg_weight_sum,
                    :r_pos_5d, :r_pos_20d, :r_pos_60d, :r_neg_5d, :r_neg_20d, :r_neg_60d,
                    :nrs_pos, :nrs_neg, :pz, :nz, :bottom_score, :top_score,
                    :regime_state, :data_quality, :formal_signal_allowed
                )
                """,
                rec,
            )
            if dt_i == sub_idx[-1]:
                latest_summaries.append(rec)

    conn.commit()
    return latest_summaries


def export_artifacts(conn: sqlite3.Connection, latest_summaries: List[Dict[str, Any]], cfg: Dict[str, Any]) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)

    metrics_df = pd.read_sql_query(
        "SELECT * FROM daily_metrics ORDER BY as_of_date DESC, ticker ASC",
        conn,
    )
    metrics_df.to_csv(METRICS_CSV_PATH, index=False, encoding="utf-8-sig")

    events_df = pd.read_sql_query(
        """
        SELECT e.event_id, e.published_utc, e.layer, e.companies, e.direction,
               e.importance, e.weight, r.ticker, r.t0_date,
               r.car_1d, r.car_3d, r.car_5d, r.status, e.title
        FROM events e
        LEFT JOIN event_reactions r ON e.event_id = r.event_id
        ORDER BY e.published_utc DESC
        """,
        conn,
    )
    events_df.to_csv(EVENTS_CSV_PATH, index=False, encoding="utf-8-sig")

    total_events = int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
    completed_5d = int(
        conn.execute("SELECT COUNT(*) FROM event_reactions WHERE status = 'COMPLETED'").fetchone()[0]
    )

    status_obj = {
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "version": "1.2.0-calibrated",
        "formal_signal_allowed": bool(cfg["system"].get("formal_signal_allowed", False)),
        "total_unique_events": total_events,
        "completed_5d_car_records": completed_5d,
        "latest_ticker_metrics": latest_summaries,
    }
    with open(STATUS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(status_obj, f, ensure_ascii=False, indent=2)
    logger.info(f"已匯出最新 NRS 資料：{total_events} 筆事件、{completed_5d} 筆完成 5D CAR")


def main():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    conn = init_db(DB_PATH)
    candidates = fetch_rss_candidates(cfg, conn)
    scored_events = score_news_with_gemini(candidates, cfg)
    persist_new_events(conn, scored_events, cfg)

    prices = download_price_history(cfg, lookback_days=450)
    update_pending_cars(conn, cfg, prices)

    # 每次每日排程自動以校正版公式重算自回補起點至今的 daily_metrics，立即修正歷史異常值
    start_date_str = cfg["system"].get("backfill_start_date", "2026-09-01")
    latest_summaries = compute_daily_metrics_range(conn, cfg, prices, start_date_str)
    export_artifacts(conn, latest_summaries, cfg)
    conn.close()


if __name__ == "__main__":
    main()
