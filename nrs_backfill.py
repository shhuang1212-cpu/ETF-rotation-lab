import os
import re
import json
import time
import hashlib
import logging
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any

import numpy as np
import pandas as pd

import nrs_daily_job as base_job

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("NRS_Backfill")


def _http_get_json(url: str, timeout: int = 20) -> Dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; NRS-Backfill-Bot/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def _http_get_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; NRS-Backfill-Bot/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def fetch_gdelt_window(query: str, start_dt: datetime, end_dt: datetime, max_records: int = 40) -> List[Dict[str, Any]]:
    """透過 GDELT 2.0 Doc API 抓取指定歷史日期區間的英文 AI/半導體新聞"""
    s_param = start_dt.strftime("%Y%m%d%H%M%S")
    e_param = end_dt.strftime("%Y%m%d%H%M%S")
    params = urllib.parse.urlencode({
        "query": query,
        "mode": "artlist",
        "format": "json",
        "maxrecords": str(max_records),
        "startdatetime": s_param,
        "enddatetime": e_param,
        "sort": "datedesc",
    })
    url = f"https://api.gdeltproject.org/api/v2/doc/doc?{params}"
    items = []
    try:
        data = _http_get_json(url)
        for art in data.get("articles", []) or []:
            title = base_job.clean_html(art.get("title", ""))
            link = (art.get("url") or "").strip()
            if not title or not link:
                continue
            seendate = (art.get("seendate") or "").strip()
            pub_dt = None
            for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%d%H%M%S"):
                try:
                    pub_dt = datetime.strptime(seendate[:15], fmt).replace(tzinfo=timezone.utc)
                    break
                except Exception:
                    continue
            if pub_dt is None:
                pub_dt = start_dt + timedelta(days=2)
            items.append({
                "feed_name": f"GDELT_{art.get('domain', 'Web')[:24]}",
                "title": title,
                "summary": f"Source domain: {art.get('domain', '')} | Country: {art.get('sourcecountry', '')}",
                "url": link,
                "published_utc": pub_dt.isoformat(),
            })
    except Exception as e:
        logger.warning(f"GDELT 區間抓取失敗 [{start_dt.date()}~{end_dt.date()}]: {e}")
    return items


def fetch_gnews_range_window(query_plain: str, start_dt: datetime, end_dt: datetime, hl="zh-TW", gl="TW", ceid="TW:zh-Hant") -> List[Dict[str, Any]]:
    """透過 Google News RSS after:/before: 語法抓取指定日期區間的中文 AI 供應鏈新聞"""
    q_expr = f"{query_plain} after:{start_dt.strftime('%Y-%m-%d')} before:{end_dt.strftime('%Y-%m-%d')}"
    params = urllib.parse.urlencode({"q": q_expr, "hl": hl, "gl": gl, "ceid": ceid})
    url = f"https://news.google.com/rss/search?{params}"
    items = []
    try:
        xml_txt = _http_get_text(url)
        root = ET.fromstring(xml_txt)
        for ch in root.findall("./channel"):
            for it in ch.findall("./item"):
                title = base_job.clean_html(it.findtext("title") or "")
                link = (it.findtext("link") or "").strip()
                desc = base_job.clean_html(it.findtext("description") or "")[:300]
                pub_raw = (it.findtext("pubDate") or "").strip()
                if not title or not link:
                    continue
                try:
                    pub_dt = parsedate_to_datetime(pub_raw)
                    if pub_dt.tzinfo is None:
                        pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                    else:
                        pub_dt = pub_dt.astimezone(timezone.utc)
                except Exception:
                    pub_dt = start_dt + timedelta(days=2)
                items.append({
                    "feed_name": "GoogleNews_TW_Backfill",
                    "title": title,
                    "summary": desc,
                    "url": link,
                    "published_utc": pub_dt.isoformat(),
                })
    except Exception as e:
        logger.warning(f"Google News 區間抓取失敗 [{start_dt.date()}~{end_dt.date()}]: {e}")
    return items


def collect_historical_news(cfg: Dict[str, Any], conn, start_date_str: str) -> List[Dict[str, Any]]:
    cur = conn.execute("SELECT title, url FROM events")
    rows = cur.fetchall()
    existing_urls = {r[1] for r in rows if r[1]}
    existing_norm_titles = [base_job.normalize_title(r[0]) for r in rows if r[0]]
    sim_th = float(cfg["system"].get("dedup_similarity_threshold", 0.78))

    start_dt = datetime.strptime(start_date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    now_dt = datetime.now(timezone.utc)

    # 以 7 天為一個時間窗，從 start_date 推進到今天
    windows = []
    cur_s = start_dt
    while cur_s < now_dt:
        cur_e = min(cur_s + timedelta(days=7), now_dt)
        windows.append((cur_s, cur_e))
        cur_s = cur_e

    raw_candidates = []
    gdelt_q = '(NVIDIA OR TSMC OR HBM OR ASIC OR "AI server" OR CoWoS OR "data center" OR hyperscaler OR OpenAI OR "AI agent")'
    tw_q = "台積電 OR 鴻海 OR 廣達 OR 聯發科 OR 緯穎 OR 奇鋐 OR 台達電 OR AI伺服器 OR CoWoS OR 散熱 OR 記憶體"

    for w_start, w_end in windows:
        g_items = fetch_gdelt_window(gdelt_q, w_start, w_end, max_records=30)
        tw_items = fetch_gnews_range_window(tw_q, w_start, w_end)
        raw_candidates.extend(g_items)
        raw_candidates.extend(tw_items)
        time.sleep(0.6)

    deduped = []
    for item in raw_candidates:
        link = item["url"]
        norm_t = base_job.normalize_title(item["title"])
        if not norm_t or link in existing_urls:
            continue
        if base_job.is_duplicate_title(norm_t, existing_norm_titles, sim_th):
            continue
        existing_urls.add(link)
        existing_norm_titles.append(norm_t)
        deduped.append(item)

    # 控制單次執行上限在 180 篇以內，避免超出 GitHub Actions 單次 API 額度或逾時
    max_backfill_items = 180
    if len(deduped) > max_backfill_items:
        # 均勻抽樣涵蓋整個 9 月至今的時間軸
        indices = np.linspace(0, len(deduped) - 1, max_backfill_items, dtype=int)
        deduped = [deduped[i] for i in indices]

    logger.info(f"歷史回補 [{start_date_str} 至今] 去重後共 {len(deduped)} 篇候選新聞")
    return deduped


def score_historical_news_strict(candidates: List[Dict[str, Any]], cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """嚴格防偷看評分：僅依新聞標題與發布日期評估，禁止引用後續市場走勢"""
    if not candidates:
        return []
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not base_job.HAS_GENAI or not api_key:
        logger.error("缺少 google-genai 套件或 GEMINI_API_KEY 環境變數。")
        return []

    client = base_job.genai.Client(api_key=api_key)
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

        prompt = f"""你是客觀的半導體與 AI 產業事件標註員。請針對以下歷史新聞進行 AI 五層產業分類與情緒強度評分。

【嚴格防後見之明規則】
- 只能根據每則新聞各自的 `published_utc` 與 `title` / `summary` 在當下公開時的語意進行評分。
- 嚴禁使用該新聞發布日期之後才發生的行情或事件來調整分數。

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

【歷史新聞清單】
{json.dumps(numbered_input, ensure_ascii=False)}
"""
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=base_job.types.GenerateContentConfig(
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
            logger.error(f"回補 Gemini 批次評分失敗: {e}")
        time.sleep(1.0)

    logger.info(f"歷史新聞 AI 評分完成，共 {len(scored_events)} 則有效事件")
    return scored_events


def compute_historical_daily_metrics(conn, cfg: Dict[str, Any], prices: Dict[str, pd.Series], start_date_str: str) -> List[Dict[str, Any]]:
    """逐日計算 start_date_str 至今的每日 NRS+ / NRS- / PZ / NZ / 轉折分數並寫入 daily_metrics"""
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

    start_ts = pd.to_datetime(start_date_str).normalize()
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

            df_calc[f"zr_pos_{w}d"] = base_job.rolling_zscore_exclude_current(df_calc[f"r_pos_{w}d"], lookback, min_z_days)
            df_calc[f"zr_neg_{w}d"] = base_job.rolling_zscore_exclude_current(df_calc[f"r_neg_{w}d"], lookback, min_z_days)

        df_calc["nrs_pos"] = (
            wt_s * df_calc[f"zr_pos_{w_s}d"] + wt_m * df_calc[f"zr_pos_{w_m}d"] + wt_l * df_calc[f"zr_pos_{w_l}d"]
        )
        df_calc["nrs_neg"] = (
            wt_s * df_calc[f"zr_neg_{w_s}d"] + wt_m * df_calc[f"zr_neg_{w_m}d"] + wt_l * df_calc[f"zr_neg_{w_l}d"]
        )

        df_calc["pz"] = base_job.rolling_zscore_exclude_current(daily_pos_w.rolling(w_m).sum(), lookback, min_z_days)
        df_calc["nz"] = base_job.rolling_zscore_exclude_current(daily_neg_w.rolling(w_m).sum(), lookback, min_z_days)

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

            rec = {
                "as_of_date": dt_i.strftime("%Y-%m-%d"),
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


def main():
    with open(base_job.CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    start_date_str = cfg["system"].get("backfill_start_date", "2026-09-01")
    conn = base_job.init_db(base_job.DB_PATH)

    hist_candidates = collect_historical_news(cfg, conn, start_date_str)
    scored_events = score_historical_news_strict(hist_candidates, cfg)
    base_job.persist_new_events(conn, scored_events, cfg)

    prices = base_job.download_price_history(cfg, lookback_days=450)
    base_job.update_pending_cars(conn, cfg, prices)
    latest_summaries = compute_historical_daily_metrics(conn, cfg, prices, start_date_str)
    base_job.export_artifacts(conn, latest_summaries, cfg)
    conn.close()


if __name__ == "__main__":
    main()
