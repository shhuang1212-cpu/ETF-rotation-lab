import os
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
        headers={"User-Agent": "Mozilla/5.0 (compatible; NRS-Backfill-Bot/1.3)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def _http_get_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; NRS-Backfill-Bot/1.3)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def fetch_gdelt_window(query: str, start_dt: datetime, end_dt: datetime, max_records: int = 20) -> List[Dict[str, Any]]:
    """透過 GDELT 2.0 Doc API 補充指定歷史日期區間的英文 AI/半導體新聞"""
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
        data = _http_get_json(url, timeout=15)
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
        logger.warning(f"GDELT 區間抓取略過 [{start_dt.date()}~{end_dt.date()}]: {e}")
    return items


def fetch_gnews_range_window(
    query_plain: str,
    start_dt: datetime,
    end_dt: datetime,
    feed_label: str,
    hl: str = "zh-TW",
    gl: str = "TW",
    ceid: str = "TW:zh-Hant",
    max_items: int = 12,
) -> List[Dict[str, Any]]:
    """透過 Google News RSS after:/before: 語法抓取指定日期區間的歷史新聞（支援美股英文與台股中文）"""
    q_expr = f"{query_plain} after:{start_dt.strftime('%Y-%m-%d')} before:{end_dt.strftime('%Y-%m-%d')}"
    params = urllib.parse.urlencode({"q": q_expr, "hl": hl, "gl": gl, "ceid": ceid})
    url = f"https://news.google.com/rss/search?{params}"
    items = []
    try:
        xml_txt = _http_get_text(url, timeout=20)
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
                # 僅保留落在該時間窗內的新聞，確保時間軸均勻分布
                if pub_dt < (start_dt - timedelta(days=1)) or pub_dt > (end_dt + timedelta(days=1)):
                    continue
                items.append({
                    "feed_name": feed_label,
                    "title": title,
                    "summary": desc,
                    "url": link,
                    "published_utc": pub_dt.isoformat(),
                })
                if len(items) >= max_items:
                    break
    except Exception as e:
        logger.warning(f"Google News [{feed_label}] 區間抓取失敗 [{start_dt.date()}~{end_dt.date()}]: {e}")
    return items


def collect_historical_news(cfg: Dict[str, Any], conn, start_date_str: str) -> List[Dict[str, Any]]:
    """
    分週均勻回補歷史新聞（v1.3.1）：
    - 每個 7 天視窗同步抓取：美股半導體 (Google News US)、美股雲端AI (Google News US)、台股供應鏈 (Google News TW)、GDELT 備援
    - 每週固定配額抽樣（最多 24 篇／週，總上限 360 篇），確保 9 月～12 月每週都有均勻樣本，避免只集中在最近幾天
    """
    cur = conn.execute("SELECT title, url, published_utc FROM events")
    rows = cur.fetchall()
    existing_urls = {r[1] for r in rows if r[1]}
    existing_norm_titles = [base_job.normalize_title(r[0]) for r in rows if r[0]]
    existing_pub_dts = []
    for r in rows:
        if r[2]:
            try:
                dt_p = pd.to_datetime(r[2], utc=True)
                existing_pub_dts.append(dt_p)
            except Exception:
                pass
    sim_th = float(cfg["system"].get("dedup_similarity_threshold", 0.78))

    start_dt = datetime.strptime(start_date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    now_dt = datetime.now(timezone.utc)

    windows = []
    cur_s = start_dt
    while cur_s < now_dt:
        cur_e = min(cur_s + timedelta(days=7), now_dt)
        windows.append((cur_s, cur_e))
        cur_s = cur_e

    # 精簡查詢關鍵字，避免 Google News RSS / GDELT 查詢過長導致空結果
    us_semi_q = "(NVIDIA OR TSMC OR Broadcom OR Micron OR semiconductor OR HBM)"
    us_cloud_q = '(OpenAI OR Microsoft OR Alphabet OR Amazon OR Meta) ("AI" OR "data center")'
    tw_semi_q = "(台積電 OR 鴻海 OR 廣達 OR 聯發科 OR AI伺服器 OR CoWoS)"
    gdelt_q = "(NVIDIA OR TSMC OR semiconductor OR OpenAI) sourcelang:english"

    per_window_cap = 22
    skip_if_existing_ge = 10   # 已有 >= 10 筆有效事件的週次自動略過，把額度集中補齊空白歷史區間
    max_backfill_items = 420   # 單次執行上限（約 17 批 Gemini 評分，確保 3~4 分鐘內安全跑完）
    all_selected: List[Dict[str, Any]] = []

    # 由新往舊倒序掃描，確保每次執行都從既有資料無縫往更早期延伸，不留中間空洞
    windows_rev = list(reversed(windows))
    remaining_gap_weeks = 0
    quota_reached = False

    for w_start, w_end in windows_rev:
        w_s_ts = pd.Timestamp(w_start)
        w_e_ts = pd.Timestamp(w_end)
        existing_in_win = sum(1 for d in existing_pub_dts if w_s_ts <= d < w_e_ts)
        if existing_in_win >= skip_if_existing_ge:
            continue

        if quota_reached:
            remaining_gap_weeks += 1
            continue

        w_pool = []
        w_pool.extend(
            fetch_gnews_range_window(
                us_semi_q, w_start, w_end, "GNews_US_Semi",
                hl="en-US", gl="US", ceid="US:en", max_items=9,
            )
        )
        w_pool.extend(
            fetch_gnews_range_window(
                us_cloud_q, w_start, w_end, "GNews_US_Cloud",
                hl="en-US", gl="US", ceid="US:en", max_items=7,
            )
        )
        w_pool.extend(
            fetch_gnews_range_window(
                tw_semi_q, w_start, w_end, "GNews_TW_AI",
                hl="zh-TW", gl="TW", ceid="TW:zh-Hant", max_items=9,
            )
        )
        # 若 Google News 早期週次偏少，以 GDELT 補充
        if len(w_pool) < 12:
            w_pool.extend(fetch_gdelt_window(gdelt_q, w_start, w_end, max_records=12))

        w_deduped = []
        for item in w_pool:
            link = item["url"]
            norm_t = base_job.normalize_title(item["title"])
            if not norm_t or link in existing_urls:
                continue
            if base_job.is_duplicate_title(norm_t, existing_norm_titles, sim_th):
                continue
            existing_urls.add(link)
            existing_norm_titles.append(norm_t)
            w_deduped.append(item)
            if len(w_deduped) >= per_window_cap:
                break

        logger.info(f"視窗 [{w_start.date()} ~ {w_end.date()}] 取得 {len(w_deduped)} 篇不重複候選新聞（既有 {existing_in_win} 筆）")
        all_selected.extend(w_deduped)
        time.sleep(0.45)

        if len(all_selected) >= max_backfill_items:
            all_selected = all_selected[:max_backfill_items]
            quota_reached = True

    if remaining_gap_weeks > 0:
        logger.info(
            f"本次已達單次安全額度（{len(all_selected)} 篇），尚餘約 {remaining_gap_weeks} 個早期週次待補；"
            f"下次再執行一次 backfill 即可自動接續往前補齊至 {start_date_str}！"
        )
    else:
        logger.info(f"🎉 [{start_date_str} 至今] 所有歷史週次均已掃描完成，本次共取得 {len(all_selected)} 篇候選新聞")
    return all_selected


def score_historical_news_strict(candidates: List[Dict[str, Any]], cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """嚴格防偷看＋因果過濾評分：僅依新聞發布當下語意評分，排除純事後行情報導"""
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

【嚴格防後見之明與因果過濾規則】
- 只能根據每則新聞各自的 `published_utc` 與 `title` / `summary` 在當下公開時的語意進行評分，嚴禁引用之後發生的行情。
- 若新聞只是在事後描述「股價大漲／大跌／重挫／收黑」的盤後行情報導（而非基本面、訂單、財報、政策、技術或資本支出事件），請將 `is_ai_related` 設為 `false`。

【AI 五層產業定義】
- L1_Infra_Power_Cooling: 電力、能源、變壓器、液冷散熱、資料中心機房基建
- L2_Semi_Foundry_HBM: 晶圓代工(TSMC)、GPU/ASIC(NVIDIA/Broadcom)、HBM、記憶體、先進封裝(CoWoS)
- L3_Cloud_Server_CapEx: 雲端服務商(CSP)、AI Server ODM(鴻海/廣達/美超微)、AI 資本支出
- L4_Models_Training_Inference: AI 基礎模型、訓練算力、推論成本、模型競爭
- L5_Apps_Agents_Software: 企業 AI 軟體、AI Agent、自動化與商業變現

【評分標準】
- `is_ai_related`: 與 AI 五層相關且具實質產業/基本面意涵設為 true，否則 false。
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
        time.sleep(0.8)

    logger.info(f"歷史新聞 AI 評分完成，共 {len(scored_events)} 則有效事件")
    return scored_events


def compute_historical_daily_metrics(conn, cfg: Dict[str, Any], prices: Dict[str, pd.Series], start_date_str: str) -> List[Dict[str, Any]]:
    """委派給 nrs_daily_job.compute_daily_metrics_range，確保日常與回補使用完全一致的 v1.3.0-causal 邏輯"""
    return base_job.compute_daily_metrics_range(conn, cfg, prices, start_date_str)


def main():
    with open(base_job.CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    start_date_str = cfg["system"].get("backfill_start_date", "2025-01-01")
    conn = base_job.init_db(base_job.DB_PATH)

    hist_candidates = collect_historical_news(cfg, conn, start_date_str)
    scored_events = score_historical_news_strict(hist_candidates, cfg)
    base_job.persist_new_events(conn, scored_events, cfg)

    research_bars = {}
    prices = base_job.download_price_history(cfg, lookback_days=950, research_bars=research_bars)
    base_job.update_pending_cars(conn, cfg, prices, force_realign=True)
    latest_summaries = compute_historical_daily_metrics(conn, cfg, prices, start_date_str)
    base_job.export_artifacts(conn, latest_summaries, cfg)
    from nrs_research import run_shadow
    run_shadow(conn, cfg, research_bars, record=False)

    # 輸出各月與各標的回補覆蓋率摘要，方便於 GitHub Actions 日誌直接確認
    m_check = pd.read_sql_query(
        """
        SELECT ticker,
               COUNT(*) AS total_days,
               SUM(CASE WHEN (pos_count + neg_count) > 0 THEN 1 ELSE 0 END) AS active_event_days,
               SUM(CASE WHEN nrs_pos IS NOT NULL OR nrs_neg IS NOT NULL THEN 1 ELSE 0 END) AS valid_nrs_days
        FROM daily_metrics
        GROUP BY ticker
        """,
        conn,
    )
    logger.info("回補後各標的覆蓋率摘要：\n" + m_check.to_string(index=False))
    mo_check = pd.read_sql_query(
        """
        SELECT substr(published_utc, 1, 7) AS ym, COUNT(*) AS event_count
        FROM events
        GROUP BY ym
        ORDER BY ym ASC
        """,
        conn,
    )
    logger.info("回補後各月份事件數分布：\n" + mo_check.to_string(index=False))
    conn.close()


if __name__ == "__main__":
    main()
