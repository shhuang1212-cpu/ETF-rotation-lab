"""Streamlit read-only views. A chart, a card and a weekly overlay consume the same stored state."""

import json
from html import escape
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import nrs_bottom
from nrs_engine import ENTRY, LABEL, OHLC, READY, VERSION, WARMUP, label, weekly

ROOT = Path("data/nrs_v2")
SYMBOLS = ("0050.TW", "QQQ", "SOXX")
WIDTH = (
    {"width": "stretch"}
    if tuple(map(int, st.__version__.split(".")[:2])) >= (1, 51)
    else {"use_container_width": True}
)


def read(symbol, root=ROOT):
    if symbol not in SYMBOLS:
        raise ValueError("symbol")
    meta = json.loads((root / "status.json").read_text(encoding="utf-8"))
    item = meta["targets"][symbol]
    if meta["version"] != VERSION or not item["ok"]:
        raise ValueError("version or target")

    def table(name):
        p = root / f"{symbol.replace('.', '_')}_{name}.csv"
        if name == "forward" and not p.exists():
            return pd.DataFrame()
        f = pd.read_csv(p)
        if name in ("forward", "replay"):
            for col in ("session", "score_date", "candidate_at", "confirmed_at"):
                f[col] = pd.to_datetime(f[col], errors="coerce")
            f = f.set_index("session").sort_index()
            required = {
                "code",
                "phase",
                "score",
                "raw",
                "expected",
                "ar",
                "n1",
                "pct1",
                "pos",
                "neg",
                "side",
                "tier",
                "quality",
                "vol_ratio",
                "location",
                "boundary",
                "anchor",
                "observation",
                "car1",
                "car3",
                "car5",
                "event1",
                "event3",
                "event5",
                "dominance",
                "valid",
                "gate",
                "formal_signal_allowed",
                *OHLC,
            }
            if (
                f.empty
                or f.index.hasnans
                or not f.index.is_unique
                or required - set(f)
                or not f.code.isin(LABEL).all()
                or not f.formal_signal_allowed.eq(False).all()
            ):
                raise ValueError("schema")
            if name == "replay" and str(f.index.max().date()) != item["last_session"]:
                raise ValueError("session")
            if name == "forward":
                if not {"available_at", "rule_version", "snapshot_id"}.issubset(f):
                    raise ValueError("ledger")
                f = f[f.rule_version.eq(VERSION)]
        return f

    stamp = pd.Timestamp(meta["updated_at"]).tz_convert("Asia/Taipei")
    return item, stamp, table("replay"), table("forward"), table("study"), table("events")


def fmt(x, spec="+.2%"):
    return format(x, spec) if pd.notna(x) and np.isfinite(x) else "—"


# Use color and shape together. K-line colors remain independent.
CANDIDATE = "#FFC85C"
CONFIRMED = "#C6A5FF"
INACTIVE = "#C1CBD9"
BLUE = "#82BAFF"
INK = "#111A2A"
BOTTOM = "#75A7F2"
TOP = "#D9A445"
RISK = "#BA91F4"
EVENT_MARKERS = {
    "candidate": ("NRS 候選", "circle", CANDIDATE, 19),
    "confirmed": ("NRS 兩日確認", "diamond", CONFIRMED, 24),
    "invalid": ("NRS 失效", "x", INACTIVE, 19),
}

NRS_STYLE = """
<style>
.nrs-focus{background:linear-gradient(115deg,#18273d 4%,#212540 100%);border:1px solid #374560;
 border-left:4px solid var(--nrs-accent);padding:clamp(16px,2.4vw,30px);border-radius:16px;color:#f2f6ff}
.nrs-focus .nrs-kicker{color:#b4c7df;font-size:.86rem;letter-spacing:.025em}
.nrs-focus h2{color:#f5f7ff;font-size:clamp(1.45rem,2.35vw,2.08rem);padding:0;margin:.4em 0 .3em;line-height:1.28}
.nrs-focus .nrs-eyebrow{color:var(--nrs-accent);font-weight:750;font-size:.91rem}
.nrs-focus p,.nrs-evidence p{margin:.33em 0 0;line-height:1.6}
.nrs-focus .nrs-copy{color:#d9e4f4}
.nrs-focus .nrs-next{margin-top:16px;border-radius:9px;padding:11px 14px;background:#101a2c99;color:#e8effb;line-height:1.65}
.nrs-focus .nrs-next strong{color:var(--nrs-accent);margin-right:.65em}
.nrs-steps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin-top:14px}
.nrs-step{border:1px solid #4a5870;border-radius:9px;padding:8px 11px;color:#d1dbec;font-size:.9rem;min-width:0}
.nrs-step.nrs-current{color:var(--nrs-accent);border-color:var(--nrs-accent);font-weight:750;background:#172134}
.nrs-step span{display:block;font-size:.76rem;font-weight:500;color:#bdcce0}
.nrs-evidence{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:12px;color:#f2f6ff}
.nrs-evidence article{min-width:0;background:#192438;border:1px solid #35435b;border-radius:12px;padding:12px 14px}
.nrs-evidence .nrs-kicker{font-size:.79rem;color:#b4c7df}
.nrs-evidence b{font-size:1.05rem;display:block;margin-top:4px}
.nrs-evidence p{font-size:.83rem;color:#bfcde0;line-height:1.45}
.nrs-rank{position:relative;height:5px;margin:10px 3px 4px;border-radius:8px;background:linear-gradient(to right,#a7762d 15%,#3e4f69 15%)}
.nrs-rank i{position:absolute;top:-3px;width:4px;height:11px;border-radius:3px;background:#fff;transform:translateX(-50%)}
.nrs-study{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:12px 0}
.nrs-study article{min-width:0;background:#192438;color:#edf3ff;border:1px solid #35435b;border-radius:12px;padding:14px}
.nrs-study b{display:block;font-size:1.4rem;margin:3px 0;color:#d5c2ff}
.nrs-study span{color:#c4d1e4;font-size:.87rem}
@media(max-width:640px){
 .nrs-evidence,.nrs-study{grid-template-columns:1fr}
 .nrs-evidence article{padding:9px 12px}
 .nrs-step{padding:8px 6px}
}
</style>
"""


def reason(r):
    return {
        "missing": (
            "先等報價補齊",
            "行情或對照報酬缺漏，這一日的漲跌無法可靠比較。",
            "等行情補齊後再核對。先依原有風險條件檢視部位。",
        ),
        "none": (
            "今天維持原計畫",
            "當天沒有符合條件的盤前新聞，股價漲跌缺少可比較的新聞反應。",
            "沿用原有輪動與月存規則。等下一筆合格事件，再看股價對消息的反應。",
        ),
        "mixed": (
            "先看價格，等消息方向明朗",
            "利多與利空並存，當天無法歸入單一方向比較。",
            "維持原有規則，等方向較一致的盤前事件。",
        ),
        "weak": (
            "消息力道不足，先觀察",
            "主導消息的影響分級未達門檻。",
            "先看原策略位階。等重大性足夠的事件再檢查反應。",
        ),
        "warm": (
            "樣本還在累積",
            f"同類歷史事件不足 {WARMUP} 個交易日，今天先保留價格與新聞紀錄。",
            "等同類樣本增加，再比較這一次反應的強弱。",
        ),
        "thin": (
            "已有排名，先累積案例",
            f"可比較的同類事件日尚未達 {READY} 日，暫時只看反應強弱。",
            "每次只和同方向、同重要性的事件比較。",
        ),
        "risk": (
            "利空衝擊較強，先檢查曝險",
            "市場對利空的反應落在相對強的一端。",
            "優先檢查既有部位風險與資金緩衝，等待新的止跌證據。",
        ),
        "invalid": (
            "追蹤結束，等待新候選",
            "這組候選未通過價格條件，或遇到方向相反的條件。",
            "若要研究這次失效，對照候選日界線與後續收盤。",
        ),
        "expired": (
            "觀察期限已結束",
            "這組候選已到期，或同方向的新反應超過解除門檻。",
            "從下一個符合條件的新事件重新追蹤。",
        ),
        "falling": (
            "價格仍在下跌，先觀察",
            "利空反應相對偏弱，但 ETF 當天仍收跌。",
            "留意未來是否收平或回升，以及新事件的反應。",
        ),
        "rising": (
            "價格仍在上漲，先觀察",
            "利多反應相對偏弱，但 ETF 當天仍收漲。",
            "留意是否出現高檔滯漲，以及新事件的反應。",
        ),
    }.get(
        r.code,
        (
            "維持原計畫",
            "新聞反應、波段位置與價格尚未同時符合候選條件。",
            "依原有風險條件檢視部位，等下一次價格與新聞出現背離。",
        ),
    )


def confirmation_path(phase):
    if phase in ("candidate", "wait", "confirmed", "held"):
        current = {"candidate": 0, "wait": 1, "confirmed": 2, "held": 2}[phase]
        steps = ["候選已出現", "第一日守住", "兩日價格確認"]
    elif phase in ("invalid", "expired"):
        current, steps = 2, ["候選已出現", "價格追蹤", "失效" if phase == "invalid" else "到期"]
    else:
        return ""
    return (
        '<div class="nrs-steps" aria-label="確認進度">'
        + "".join(
            f'<div class="nrs-step{" nrs-current" if i == current else ""}">'
            f"<span>{('已通過' if phase in ('candidate', 'wait', 'confirmed', 'held') else '已走過') if i < current else '目前' if i == current else '待觀察'}</span>"
            f"{step}</div>"
            for i, step in enumerate(steps)
        )
        + "</div>"
    )


def summary(f, symbol, mode, date):
    r = f.loc[date]
    seed = f.loc[r.candidate_at] if pd.notna(r.candidate_at) and r.candidate_at in f.index else r
    phase = r.phase
    active = r.code in ("top", "bottom") and phase in ("candidate", "wait", "confirmed", "held")
    tone = INACTIVE
    headline, why, step = reason(r)
    state = label(r.code, phase)
    if active:
        high = r.code == "top"
        boundary_name = "候選高點" if high else "候選低點"
        breach = "收過" if high else "收破"
        direction = "低於" if high else "高於"
        bound, anchor = fmt(r.boundary, ",.2f"), fmt(r.anchor, ",.2f")
        if phase in ("candidate", "wait"):
            tone = CANDIDATE
            headline = "高檔先觀察轉弱" if high else "低檔先觀察止跌"
            why = (
                f"收盤仍守住 {bound}，還要等下一個交易日收盤。"
                if phase == "wait"
                else "這次利多沒推升價格，且位置偏高。"
                if high
                else "這次利空沒壓低價格，且位置偏低。"
            )
            step = f"觀察收盤有沒有{breach}{boundary_name} {bound}。第二日收盤還須{direction}候選日收盤 {anchor}。"
        else:
            tone = CONFIRMED
            headline = "短線轉弱已確認" if high else "短線止跌已確認"
            why = f"兩日收盤都守住{boundary_name} {bound}，第二日收盤{direction}候選日收盤。"
            step = (
                "檢查持股比重是否超過原計畫，再對照既有輪動條件。"
                if high
                else "核對預留資金、部位上限與原存股規則，再評估是否分批建倉。"
            ) + f"後續留意收盤是否{breach} {bound}。"
    elif r.code == "risk":
        tone = RISK

    position = "波段偏高" if r.score >= 1 else "波段偏低" if r.score <= -1 else "波段中段"
    if pd.isna(r.score):
        position = "等待週月線"
    position_note = (
        f"S {fmt(r.score, '+.2f')} · {r.score_date:%m/%d} 週四"
        if pd.notna(r.score) and pd.notna(r.score_date)
        else "等待足夠的週線與月線資料"
    )
    rank = seed if active else r
    rank_value = fmt(rank.pct1, ".1f")
    rank_side = "利多" if rank.side > 0 else "利空"
    rank_day = f"候選日 {rank.name:%m/%d} · " if active and rank.name != date else ""
    if pd.notna(rank.pct1):
        news_title = f"{rank_side}反應排名 {rank_value}%"
        news_note = rank_day + f"同類 {fmt(rank.n1, '.0f')} 日 · 15% 以下才檢查背離"
        meter = f'<div class="nrs-rank" aria-hidden="true"><i style="left:{max(0, min(100, rank.pct1)):.2f}%"></i></div>'
    else:
        news_title = "沒有單邊盤前證據" if r.side == 0 else "等待可比較的排名"
        news_note = f"{int(r.pos)} 群利多 · {int(r.neg)} 群利空"
        meter = ""
    price_title = "收盤 " + fmt(r.Close, ",.2f") if pd.notna(r.Close) else "等待完整行情"
    price_note = f"當日 {fmt(r.raw)} · 模型預期 {fmt(r.expected)}"
    evidence = [
        ("市場位置", position, position_note, ""),
        ("新聞反應", news_title, news_note, meter),
        ("日線收盤", price_title, price_note, ""),
    ]
    blocks = "".join(
        f'<article><div class="nrs-kicker">{escape(title)}</div><b>{escape(value)}</b>'
        f"{graphic}<p>{escape(note)}</p></article>"
        for title, value, note, graphic in evidence
    )
    st.markdown(
        NRS_STYLE
        + f"""<section class="nrs-focus" style="--nrs-accent:{tone}" aria-label="觀察結論">
<div class="nrs-kicker">{escape(symbol)}　·　{date:%Y/%m/%d}　·　{escape(mode)}</div>
<h2>{escape(headline)}</h2><div class="nrs-eyebrow">{escape(state)}</div>
<p class="nrs-copy">{escape(why)}</p><div class="nrs-next"><strong>接下來看</strong>{escape(step)}</div>
{confirmation_path(phase)}</section><div class="nrs-evidence">{blocks}</div>""",
        unsafe_allow_html=True,
    )


def observation_details(f, date, item):
    r = f.loc[date]
    with st.expander("查看當日數據與樣本數"):
        counts = f.loc[:date].dropna(subset=["car1"]).groupby(["side", "tier"]).size()
        st.write(
            f"同類有效事件日截至 {date:%Y/%m/%d}。"
            f"一般利多 {counts.get((1, 'standard'), 0)}、重大利多 {counts.get((1, 'major'), 0)}、"
            f"一般利空 {counts.get((-1, 'standard'), 0)}、重大利空 {counts.get((-1, 'major'), 0)}。"
            f"各組獨立達到 {READY} 日才篩選候選。"
        )
        st.write(
            f"異常報酬 {fmt(r.ar)}　·　相對量 {fmt(r.vol_ratio, '.2f')} 倍　·　"
            f"收盤位置 {fmt(r.location, '.0%')}　·　對照基準 {item['benchmark']}。"
        )
        st.caption("反應百分位用來比較同方向、同重要性事件的價格反應強弱。轉折機率需另以後續結果驗證。")


def add_period_bands(fig, frame, week):
    delta = pd.Timedelta(hours=84 if week else 12)
    for code, color in (("bottom", BOTTOM), ("top", TOP), ("risk", RISK)):
        mask = frame.code.eq(code)
        for _, seg in frame.loc[mask].groupby((~mask).cumsum()[mask]):
            fig.add_vrect(
                x0=seg.index.min() - delta,
                x1=seg.index.max() + delta,
                line_width=0,
                fillcolor=color,
                opacity=0.16,
                layer="below",
                row=1,
                col=1,
                exclude_empty_subplots=False,
            )


def add_event_markers(fig, frame):
    span = frame.High.max() - frame.Low.min()
    if not np.isfinite(span):
        return
    price_scale = frame.Close.abs().max()
    offsets = {"candidate": 0.055, "confirmed": 0.105, "invalid": 0.15}
    for phase, (title, shape, color, size) in EVENT_MARKERS.items():
        points = frame.loc[frame.phase.eq(phase)].dropna(subset=["High", "Low", "Close"])
        if points.empty:
            continue
        below = points.code.eq("bottom") | (points.code.eq("invalid") & (points.boundary < points.anchor))
        price = points.High.where(~below, points.Low)
        # Stagger signal types so consecutive sessions stay distinguishable on narrow screens.
        gap = max(span * offsets[phase], price_scale * 0.003)
        marker_price = price + gap * np.where(below, -1, 1)
        dates, levels = [], []
        for dt, base, y in zip(points.index, price, marker_price):
            dates.extend((dt, dt, None))
            levels.extend((base, y, None))
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=levels,
                mode="lines",
                line={"color": color, "width": 1},
                opacity=0.62,
                showlegend=False,
                hoverinfo="skip",
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=points.index,
                y=marker_price,
                mode="markers",
                name=title,
                marker={
                    "size": size,
                    "color": INK if phase == "candidate" else color,
                    "symbol": shape,
                    "line": {"color": color if phase == "candidate" else INK, "width": 3},
                },
                customdata=[
                    [label(c, p), fmt(v, ",.2f"), fmt(b, ",.2f")]
                    for c, p, v, b in zip(points.code, points.phase, points.Close, points.boundary)
                ],
                hovertemplate="<b>%{customdata[0]}</b><br>收盤 %{customdata[1]}<br>候選界線 %{customdata[2]}<extra></extra>",
            ),
            row=1,
            col=1,
        )


def event_direction(r):
    if r.code in ("top", "bottom"):
        return r.code
    if (
        r.phase in ("invalid", "expired")
        and pd.notna(r.boundary)
        and pd.notna(r.anchor)
        and r.boundary != r.anchor
    ):
        return "top" if r.boundary > r.anchor else "bottom"
    return None


def event_callout(direction, phase, terminal=None):
    """Use the observed stage of the episode to choose chart text."""
    side = "利多不漲" if direction == "top" else "利空不跌"
    if phase == "invalid":
        return f"{side}・警訊失效", INACTIVE
    if phase == "confirmed":
        if direction == "top":
            return f"{side}・留意頭部", CONFIRMED
        if terminal:
            return f"{side}・曾確認止跌", CONFIRMED
        return "利空不跌・評估分批建倉", CONFIRMED
    return f"{side}・{'留意頭部' if direction == 'top' else '觀察止跌'}", CANDIDATE


def chart_callouts(data, candles, week):
    """Pick the most recent episode of each direction, up to two visible labels."""
    events = data.loc[
        data.phase.isin(["candidate", "confirmed", "invalid", "expired"]) & data.candidate_at.notna()
    ]
    if events.empty:
        return []
    episodes = []
    for _, episode in events.groupby("candidate_at", sort=False):
        final = episode.iloc[-1]
        mark = episode.iloc[-2] if final.phase == "expired" and len(episode) >= 2 else final
        terminal = None
        if final.phase == "expired":
            terminal = "已到期"
        elif final.phase != "invalid" and data.iloc[-1].candidate_at != final.candidate_at:
            terminal = "已停止追蹤"
        if mark.phase not in EVENT_MARKERS:
            continue
        direction = next(
            (row.code for row in episode.itertuples() if row.code in ("top", "bottom")),
            event_direction(final),
        )
        if direction is None:
            continue
        when = mark.name
        candle = when.to_period("W-THU").end_time.normalize() if week else when
        if candle not in candles.index:
            continue
        price = candles.at[candle, "High" if direction == "top" else "Low"]
        if not np.isfinite(price):
            continue
        title, color = event_callout(direction, mark.phase, terminal)
        stage = {"candidate": "候選", "confirmed": "兩日確認", "invalid": "失效"}[mark.phase]
        detail = f"{when:%m/%d} · {stage}"
        if terminal:
            detail += f" · {terminal}"
        episodes.append((when, candle, price, direction, title, color, detail))
    episodes.sort(key=lambda event: event[0], reverse=True)
    if len(episodes) < 2:
        return episodes
    lead = episodes[0]
    second = next((event for event in episodes[1:] if event[3] != lead[3]), episodes[1])
    return [lead, second]


def add_callouts(fig, candles, week, daily=None):
    if candles.empty:
        return
    data = daily if daily is not None else candles
    if week:
        start = candles.index[0] - pd.Timedelta(days=6)
        data = data.loc[start : candles.index[-1]]
    callouts = chart_callouts(data, candles, week)
    if not callouts:
        return

    lo, hi = candles.Low.min(), candles.High.max()
    span = max(hi - lo, abs(hi) * 0.04)
    first, last = candles.index[[0, -1]]
    extent = last - first
    x_left, x_right = first + extent * 0.30, first + extent * 0.70
    positions = {"top": [], "bottom": []}
    for _, candle, price, direction, title, color, detail in callouts:
        tx = min(max(candle, x_left), x_right)
        side = 1 if direction == "top" else -1
        lane = int(any(abs(tx - seen) < extent * 0.63 for seen in positions[direction]))
        positions[direction].append(tx)
        extreme = hi if side > 0 else lo
        ty = extreme + side * span * (0.16 + 0.22 * lane)
        # Reserve space for annotations with an invisible y-range anchor.
        fig.add_trace(
            go.Scatter(
                x=[tx],
                y=[ty + side * span * 0.12],
                mode="markers",
                marker={"size": 1, "opacity": 0},
                showlegend=False,
                hoverinfo="skip",
            ),
            row=1,
            col=1,
        )
        fig.add_annotation(
            x=candle,
            y=price,
            ax=tx,
            ay=ty,
            axref="x",
            ayref="y",
            text=f"<b>{title}</b><br><span style='font-size:11px'>{detail}</span>",
            align="center",
            xanchor="center",
            showarrow=True,
            arrowhead=2,
            arrowsize=0.85,
            arrowwidth=1.35,
            arrowcolor=color,
            bgcolor="#192438",
            bordercolor=color,
            borderwidth=1,
            borderpad=5,
            font={"color": color, "size": 13},
            row=1,
            col=1,
        )


def add_price(fig, v, week, daily=None):
    custom = [label(a, b) for a, b in zip(v.code, v.phase)]
    fig.add_trace(
        go.Candlestick(
            x=v.index,
            open=v.Open,
            high=v.High,
            low=v.Low,
            close=v.Close,
            increasing_line_color="#ef6565",
            decreasing_line_color="#17ac89",
            name="週 K" if week else "日 K",
            text=custom,
        ),
        row=1,
        col=1,
    )
    add_period_bands(fig, v, week)
    add_event_markers(fig, v)
    add_callouts(fig, v, week, daily)


def reaction_map(frame):
    """Highlight the selected session's position and only qualified weak reactions."""
    r = frame.iloc[-1]
    band = None if pd.isna(r.score) else "高檔" if r.score >= 1 else "低檔" if r.score <= -1 else "中段"
    usable = (r.code != "missing" and r.quality == "ok" and pd.notna(r.n1)
              and r.n1 >= READY and pd.notna(r.pct1) and r.side in (-1, 1))
    weak = usable and r.pct1 <= ENTRY
    rows = [
        ("高檔", "看高檔能否守穩", "看漲勢是否停滯"),
        ("中段", "觀察承接力道", "觀察上漲動能"),
        ("低檔", "看低點能否守住", "觀察反彈力道"),
    ]
    body = []
    for zone, bad, good in rows:
        here = zone == band
        cells = []
        for side, wording in [(-1, bad), (1, good)]:
            match = here and weak and r.side == side
            cells.append(f'<td class="{"hit" if match else ""}">{wording}'
                         + ('<small>◆ 當日反應落點</small>' if match else '') + '</td>')
        body.append(f'<tr><th scope="row" class="{"pos" if here else ""}">{zone}'
                    + ('<small>◀ 當日位階</small>' if here else '') + '</th>' + ''.join(cells) + '</tr>')
    if usable:
        side_text = "利多" if r.side > 0 else "利空"
        detail = (f'{side_text}反應排名第 {r.pct1:.0f} 百分位（同類 {int(r.n1)} 日）。'
                  + ('落入反應偏弱區，再看收盤是否符合候選條件。' if weak else '高於弱反應門檻，當日沒有新的弱反應落點。'))
    else:
        detail = {
            "missing": "行情或對照報酬缺漏，等資料補齊。",
            "none": "當日沒有合格盤前新聞。",
            "mixed": "多空新聞並存，無法比較單一方向。",
            "weak": "新聞重要性未達比較門檻。",
        }.get(r.code if r.code == "missing" else r.quality, "同類有效樣本或反應資料不足。")
    title = label(r.code, r.phase)
    if r.code in ("top", "bottom"):
        headline, _ = event_callout(r.code, "confirmed" if r.phase == "held" else r.phase)
        title = headline + " · " + label(r.code, r.phase).split(" · ")[-1]
    return f"""<section class="nrs-map"><div class="map-title"><b>波段與新聞對照圖</b><span>{r.name:%Y/%m/%d} 收盤判讀</span></div>
<p>先找當日位階，再看哪一種消息推不動價格。</p>
<table><thead><tr><th>波段位置</th><th>利空反應偏弱</th><th>利多反應偏弱</th></tr></thead>
<tbody>{''.join(body)}</tbody></table><div class="map-result"><b>{escape(title)}</b>
<span>{escape(detail)}{' 位階資料不足。' if band is None else ''}</span></div></section>"""


MAP_STYLE = """<style>
.nrs-map{background:#172132;color:#ecf2ff;padding:clamp(12px,2vw,24px);border:1px solid #43526c;border-radius:14px;margin:12px 0}
.nrs-map .map-title{position:static;background:none;height:auto;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px}
.nrs-map .map-title b{font-size:1.35rem}.nrs-map .map-title span,.nrs-map p{color:#becce0}
.nrs-map p{margin:6px 0 14px}.nrs-map table{width:100%;table-layout:fixed;border-collapse:separate;border-spacing:4px}
.nrs-map td,.nrs-map th{border:0;text-align:center;padding:9px 3px;overflow-wrap:anywhere}
.nrs-map thead th{font-size:.9rem;color:#c8d8f3}.nrs-map tbody th,.nrs-map td{background:#222e42;border-radius:6px}
.nrs-map th.pos{background:#294b73;color:white;box-shadow:inset 0 0 0 2px #8bc6ff}
.nrs-map td.hit{background:#48365c;color:white;box-shadow:inset 0 0 0 2px #c7a6ff;font-weight:bold}
.nrs-map small,.map-result span{display:block}.nrs-map small{font-size:.78rem}
.map-result{border-left:4px solid #b2c8e8;padding:8px 12px;margin-top:12px}.map-result span{font-size:.92rem;color:#cad5e7}
</style>"""


# The thresholds describe news composition and have no trading interpretation.
HEAT_LEVELS = [
    ("資料不足", "#566174"), ("冷", "#496BCD"), ("偏冷", "#8CBFFF"),
    ("持平", "#C9CBD5"), ("偏熱", "#F4CA75"), ("熱", "#F39843"),
]


def news_temperature(history, windows=None):
    stats = nrs_bottom.news_windows(history) if windows is None else windows
    shift = stats.share_delta
    enough = stats.news_ready
    level = np.select(
        [~enough, shift.le(-15), shift.le(-5), shift.ge(15), shift.ge(5)],
        [0, 1, 2, 5, 4], default=3,
    )
    result = pd.DataFrame({"level": level}, index=history.index)
    result["detail"] = [
        f"近 5 日：利多 {p:.0f} 組、利空 {n:.0f} 組<br>利多占比 {100*p/(p+n):.0f}% · 較基準 {d:+.1f} 個百分點"
        if ok else "近 5 日或前 60 日的有效紀錄或事件數不足"
        for p, n, d, ok in zip(stats.pos5, stats.neg5, shift, enough)
    ]
    return result


def add_temperature(fig, history, dates, week, windows=None):
    temp = news_temperature(history, windows)
    if week:
        temp = temp.groupby(pd.Grouper(freq="W-THU")).tail(1).copy()
        temp.index = temp.index.to_period("W-THU").end_time.normalize()
    temp = temp.loc[dates]
    labels = [HEAT_LEVELS[i][0] for i in temp.level]
    colors = [color for _, color in HEAT_LEVELS]
    scale = [(edge / len(colors), color) for i, color in enumerate(colors) for edge in (i, i+1)]
    fig.add_trace(go.Heatmap(
        x=dates, y=["新聞溫度"], z=[temp.level.tolist()], zmin=-0.5, zmax=5.5,
        colorscale=scale, showscale=False, text=[[f"{name}<br>{detail}" for name, detail in zip(labels, temp.detail)]],
        hovertemplate="%{x|%Y/%m/%d}　%{text}<extra></extra>", name="新聞溫度",
    ), row=2, col=1)
    fig.update_yaxes(showgrid=False, fixedrange=True, automargin=True, row=2, col=1)
    return labels[-1]


BASE_STAGES = {
    "watch": "利空增加，收盤守底",
    "waiting": "築底觀察中",
    "rebound": "收盤突破，短線轉強",
    "holding": "短線已反彈，續看前低",
    "broken": "收盤破前低，觀察失效",
    "timeout": "五日未見轉強，觀察到期",
    "finished": "已走滿 20 日，結束追蹤",
    "gap": "紀錄中斷，停止追蹤",
    "price": "價格守底，等待新聞證據",
    "seen": "同一前低已列入過觀察",
}


def bottom_marks(inputs, states):
    stages = states.stage.copy()
    first_hold = inputs.loc[inputs.price_hold].drop_duplicates(["floor_date", "pattern"]).index
    price_only = first_hold[stages.loc[first_hold].eq("idle")]
    stages.loc[price_only] = "price"
    return stages


def idle_bottom_note(r):
    if not r.price_ok:
        return "行情不足，暫停觀察", "等待完整的收盤與對照行情。"
    if not r.day_recorded:
        return "盤前新聞紀錄中斷", "等可比較的紀錄累積後再觀察。"
    if pd.notna(r.floor_age) and r.floor_age < 2:
        return (
            "出現下跌段前低，等待守穩",
            f"從 {r.floor_date:%m/%d} 收盤 {r.floor:,.2f} 起算，至少再觀察兩個收盤。",
        )
    if not r.news_ready:
        title = "價格守底，新聞樣本不足" if r.price_hold else "新聞樣本不足"
        return title, "近 5 日和此前 60 日都需要足夠的盤前事件，才能比較增減。"
    if r.price_hold:
        if r.pressure and r.bad_during_test < 1:
            return "價格守底，等新的利空考驗", "這次測試前低的期間，尚待至少一日再出現利空。"
        if r.neg5 > r.base_neg5 and r.pos5 >= r.base_pos5:
            return "價格守底，多空消息都增加", "利多尚未退潮。可繼續觀察下一個收盤。"
        return (
            "價格守底，新聞條件尚未齊備",
            "檢查利多是否減少、利空是否分布在不同交易日，以及利空占比是否升高。",
        )
    if pd.notna(r.floor_age) and r.close > 1.05 * r.floor:
        return "價格已彈離前低", f"收盤距 {r.floor:,.2f} 已超過 5%，已離開這次守底的觀察區。"
    if r.pressure:
        return "新聞轉弱，等待價格守底", "等下跌段出現收盤前低，再看初次守穩或反彈後回測的價格反應。"
    if r.neg5 > r.base_neg5 and r.pos5 >= r.base_pos5:
        return "利空增加，利多也在增加", "消息量一起放大。這一天未出現利多退潮、利空增加的組合。"
    return "尚未出現築底觀察", "等下跌段的收盤前低守住，再看盤前新聞是否持續轉弱。"


def bottom_card(inputs, states, symbol, mode):
    day = inputs.index[-1]
    now = inputs.iloc[-1]
    state = states.iloc[-1]
    seed = state.watch_date
    evidence = now if pd.isna(seed) else inputs.loc[seed]
    support = now.floor if pd.isna(seed) else state.support
    if state.stage == "idle":
        title, note = idle_bottom_note(now)
    else:
        title = BASE_STAGES[state.stage]
        if state.stage in ("watch", "waiting"):
            note = f"觀察日後第 2 至 5 個交易日，若收盤高於 {state.hurdle:,.2f}，再標記短線轉強。"
        elif state.stage in ("rebound", "holding"):
            note = f"已收過觀察日高點 {state.hurdle:,.2f}。繼續追蹤是否收破前低 {support:,.2f}，最多 20 個交易日。"
        elif state.stage == "broken":
            note = f"當日收盤 {now.close:,.2f} 低於原定前低 {support:,.2f}。等待下一個獨立的守底過程。"
        elif state.stage == "timeout":
            note = f"追蹤期內未能按條件收過 {state.hurdle:,.2f}。"
        elif state.stage == "seen":
            note = "這個參考前低已啟動過一次追蹤。每個前低只列一次築底觀察。"
        elif state.stage == "gap":
            note = "缺行情或逐日紀錄，無法連續核對這次守底過程。"
        else:
            note = f"本次追蹤期間收盤守住 {support:,.2f}。"
    origin = evidence.name
    pattern = f" · {evidence.pattern}" if evidence.pattern else ""
    reference_day = now.floor_date if pd.isna(seed) else state.ref_date
    ref_note = f"{reference_day:%m/%d} 的收盤前低" if pd.notna(reference_day) else "等待下跌段的前低"
    blocks = []
    for name, val, old in [
        ("利多", evidence.pos5, evidence.base_pos5),
        ("利空", evidence.neg5, evidence.base_neg5),
    ]:
        blocks.append(
            f'<article><div class="nrs-kicker">{origin:%m/%d} 止 · 近 5 日{name}</div>'
            f"<b>{fmt(val, '.0f')} 組</b><p>此前 60 日平均每 5 日 {fmt(old, '.2f')} 組</p></article>"
        )
    blocks.append(
        f'<article><div class="nrs-kicker">{ref_note}</div><b>{fmt(support, ",.2f")}</b>'
        f"<p>{day:%m/%d} 收盤 {fmt(now.close, ',.2f')}</p></article>"
    )
    news_note = ""
    if pd.notna(seed):
        increase = evidence.neg5 - evidence.base_neg5
        news_note = (
            f'<p class="nrs-copy">觀察日的利空占比較基準增加 {-evidence.share_delta:.1f} 個百分點，'
            f"利空分布在 {int(evidence.neg_days)} 個交易日，比平常每 5 日多 {increase:.2f} 組。</p>"
        )
    st.markdown(
        NRS_STYLE + f'<section class="nrs-focus" style="--nrs-accent:{BLUE}" aria-label="多日築底觀察">'
        f'<div class="nrs-kicker">{escape(symbol)}　·　{day:%Y/%m/%d}　·　多日築底觀察{pattern}　·　{escape(mode)}</div>'
        f'<h2>{title}</h2><p class="nrs-copy">{note}</p>{news_note}</section>'
        '<div class="nrs-evidence">' + "".join(blocks) + "</div>",
        unsafe_allow_html=True,
    )


def add_bottom_marks(fig, candles, inputs, states, week):
    marks = bottom_marks(inputs, states)
    period = marks.index.to_period("W-THU").end_time.normalize() if week else marks.index
    events = pd.DataFrame({"stage": marks, "candle": period}, index=marks.index)
    events = events.loc[events.candle.isin(candles.index)]
    lo, hi = candles.Low.min(), candles.High.max()
    if not np.isfinite(lo) or not np.isfinite(hi):
        return
    span = max(hi - lo, abs(hi) * 0.04)
    # Keep each event's trading date when several stages share a weekly candle.
    for stage, symbol, color, gap, size in [
        ("price", "triangle-up-open", INACTIVE, 0.04, 14),
        ("watch", "triangle-up", BLUE, 0.09, 20),
        ("rebound", "star", "#C7ACFF", 0.15, 19),
        ("broken", "triangle-down", "#B4BDCC", 0.19, 18),
    ]:
        selected = events.loc[events.stage.eq(stage)].copy()
        wick = selected.candle.map(candles.Low)
        selected = selected.loc[wick.notna()]
        if selected.empty:
            continue
        date = selected.index
        support = inputs.loc[date, "floor"] if stage == "price" else states.loc[date, "support"]
        text = [
            f"{d:%Y/%m/%d} · {BASE_STAGES[stage]}<br>參考前低 {v:,.2f}" for d, v in zip(date, support)
        ]
        fig.add_trace(
            go.Scatter(
                x=selected.candle,
                y=wick.loc[date] - gap * span,
                mode="markers",
                showlegend=False,
                marker=dict(symbol=symbol, size=size, color=color, line=dict(width=1, color=color)),
                name=BASE_STAGES[stage],
                text=text,
                hovertemplate="%{text}<extra></extra>",
            ),
            row=1,
            col=1,
        )
    # Draw the fixed support only from the actual observation date onward.
    path = states.loc[states.watch_date.notna()].copy()
    path["candle"] = path.index.to_period("W-THU").end_time.normalize() if week else path.index
    path = path.loc[path.candle.isin(candles.index)]
    x, y = [], []
    for _, episode in path.groupby("watch_date", sort=False):
        x.extend([episode.candle.iloc[0], episode.candle.iloc[-1], None])
        y.extend([episode.support.iloc[0], episode.support.iloc[0], None])
    if x:
        fig.add_trace(
            go.Scatter(
                x=x,
                y=y,
                mode="lines",
                line=dict(color=BLUE, dash="dot", width=1.8),
                showlegend=False,
                hoverinfo="skip",
                name="觀察時固定的前低",
            ),
            row=1,
            col=1,
        )
    watches = events.loc[events.stage.eq("watch") & events.candle.map(candles.Low).notna()]
    if not watches.empty:
        dt, candle = watches.index[-1], watches.candle.iloc[-1]
        first, last = candles.index[[0, -1]]
        tx = min(max(candle, first + (last - first) * 0.34), first + (last - first) * 0.66)
        ty = lo - 0.29 * span
        fig.add_trace(
            go.Scatter(
                x=[tx],
                y=[ty - 0.10 * span],
                mode="markers",
                marker=dict(opacity=0, size=1),
                showlegend=False,
                hoverinfo="skip",
            ),
            row=1,
            col=1,
        )
        fig.add_annotation(
            x=candle,
            y=candles.at[candle, "Low"] - 0.09 * span,
            ax=tx,
            ay=ty,
            axref="x",
            ayref="y",
            text=f"<b>利空增加・收盤守底</b><br>{dt:%m/%d} 築底觀察",
            showarrow=True,
            arrowhead=2,
            arrowcolor=BLUE,
            arrowwidth=1.4,
            bordercolor=BLUE,
            borderwidth=1,
            bgcolor="#182A40",
            borderpad=4,
            font=dict(color="#B7DCFF", size=13),
            row=1,
            col=1,
        )


def bottom_review(inputs, states, symbol, mode, availability=None):
    with st.expander("築底觀察怎麼判定？查看破底紀錄與價格對照"):
        st.write(
            "前低採收盤價。收盤跌破此前 20 日最低收盤，且自近 60 日高收盤回落至少 10%，或同時符合 S ≤ −1 與 20 日報酬為負，才建立參考低點。守底區從該前低到其上方 5%。第 2 至 5 日在區內算初次守底。若曾收在區外上方，第 6 至 20 日回到區內算回測。兩者都以收盤守住原前低為準。"
        )
        st.write(
            "盤前事件去重後保留混雜日的多、空票。近 5 日利多少於此前 60 日的每 5 日平均，利空則增加，利空占比至少增加 5 個百分點。利空分布在至少 2 日，初次守底至少 1 日利空發生在前低之後。回測則至少 1 日在最近一次回到守底區後（含當日）。兩段至少各有 5 與 20 組多空事件。"
        )
        st.write(
            "觀察後第 2 至 5 日收過觀察日高點，記為短線轉強。收盤跌破固定前低即失效。五日內未轉強或紀錄中斷即結束觀察。已轉強的案例追蹤至第 20 日。"
        )
        cases = nrs_bottom.audit(inputs, states)
        comparisons = []
        for name, records in [
            ("只看價格", nrs_bottom.audit(inputs, nrs_bottom.track(inputs, with_news=False))),
            ("價格＋新聞", cases),
        ]:
            independent = records.loc[records.retained.eq(True)]
            mature = independent.breach20.dropna()
            comparisons.append(
                {
                    "條件": name,
                    "觀察次數": len(records),
                    "20 日去重後": len(independent),
                    "滿 20 日且行情齊全": len(mature),
                    "其中再收破前低": int(mature.sum()) if len(mature) else None,
                }
            )
        st.dataframe(comparisons, hide_index=True, **WIDTH)
        st.caption(
            "兩組均限新聞涵蓋足夠的日期，各自取第一次符合條件的觀察日。逐檔排除相距不足 20 個交易日的後續提醒。兩組日期可能不同。上表只計到所選日，樣本數用來核對篩選效果。"
        )
        if mode == "歷史重算":
            st.caption("歷史新聞可能在觀察日後才入庫。評估用於存股前，請另外核對逐日留存的盤前事件。")
        if len(cases):
            detail = cases.copy()
            for col in ("watch", "floor_date", "below", "rebound"):
                detail[col] = pd.to_datetime(detail[col]).dt.strftime("%Y/%m/%d").fillna("—")
            detail["worst20"] = detail.worst20.map(lambda x: fmt(x))
            detail["result"] = np.where(
                cases.mature, np.where(cases.breach20.eq(1), "再破前低", "守住前低"), "觀察期未滿或缺價"
            )
            st.dataframe(
                detail.rename(
                    columns={
                        "watch": "觀察日",
                        "pattern": "型態",
                        "floor_date": "前低日",
                        "support": "前低",
                        "rebound": "短線轉強日",
                        "below": "20 日內首見收破",
                        "worst20": "20 日最深收盤跌幅",
                        "result": "截至所選日",
                    }
                )[
                    [
                        "觀察日",
                        "型態",
                        "前低日",
                        "前低",
                        "短線轉強日",
                        "20 日內首見收破",
                        "20 日最深收盤跌幅",
                        "截至所選日",
                    ]
                ],
                hide_index=True,
                **WIDTH,
            )
        else:
            st.caption("截至所選日，這檔 ETF 尚無價格與多日新聞同時符合的觀察。")
        export = pd.concat([inputs, states], axis=1)
        export["rule_version"] = "bottom-watch-1.0-research"
        export["source"] = mode
        if availability is not None:
            export["available_at"] = availability.reindex(export.index)
        export["formal_signal_allowed"] = False
        st.download_button(
            "下載逐日築底觀察",
            export.rename_axis("session").to_csv().encode("utf-8-sig"),
            f"{symbol}_bottom_watch.csv",
            mime="text/csv",
        )


def chart(f, week, show, history=None, bottom=None):
    if f.empty:
        st.info("所選區間尚無可顯示的交易資料。")
        return
    history = f if history is None else history.loc[:f.index[-1]]
    view = (weekly(history) if week else history).loc[f.index[0]:]
    if view.empty:
        st.info("尚無完整週四快照，可切回日線。")
        return
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.92, 0.08], vertical_spacing=0.035)
    start = view.index[0] - pd.Timedelta(days=6) if week else view.index[0]
    add_price(fig, view, week, daily=history.loc[start:view.index[-1]])
    if bottom is None:
        inputs = nrs_bottom.bottom_inputs(history)
        states = nrs_bottom.track(inputs)
    else:
        inputs, states = bottom
    add_bottom_marks(fig, view, inputs, states, week)
    latest_temp = add_temperature(fig, history, view.index, week, inputs)
    if len(view) > 1:
        fig.add_vline(x=view.index[-1], line_width=1, line_dash="dot", line_color="#8F9FB8")
    fig.update_layout(
        hovermode="x unified",
        xaxis_rangeslider_visible=False,
        height=545,
        margin={"l": 36, "r": 14, "t": 42, "b": 23},
        legend={"orientation": "h", "y": 1.03, "yanchor": "bottom", "itemsizing": "trace"},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#B4C2D8",
    )
    fig.update_yaxes(gridcolor="rgba(140,155,182,.15)")
    fig.update_xaxes(showgrid=False)
    st.subheader("在哪一根 K 棒出現訊號？")
    st.caption("文字框標出近期案例與當時狀態。金色圓環為候選，紫色菱形為兩日確認，銀灰叉號為失效。")
    st.caption("多日觀察以 △ 表示價格守底、藍色 ▲ 表示利空增加仍守住、★ 表示短線轉強、▼ 表示收盤破底。藍色虛線是觀察當時固定的前低。")
    show(fig, mobile_height=485)
    legend = "　".join(f'<span style="white-space:nowrap"><b style="color:{color}">■</b> {name}</span>'
                       for name, color in HEAT_LEVELS[1:] + HEAT_LEVELS[:1])
    st.markdown(f"**{view.index[-1]:%m/%d} 新聞溫度 · {latest_temp}**　 {legend}", unsafe_allow_html=True)
    st.caption("下方色帶讀的是這檔 ETF 的新聞風向。橘色代表利多占比較平常高，藍色代表較低。移到色帶可看件數。")
    with st.expander("新聞溫度怎麼算？"):
        st.write("同一天的利多與利空都計入，使用已去重的盤前事件群。比較最近 5 個交易日與此前 60 個交易日的利多占比。增加 5／15 個百分點為偏熱／熱，減少相同幅度為偏冷／冷，其餘持平。兩段至少要有 5／20 組事件且紀錄完整，否則顯示灰色。週線取週四收束時的溫度。這是研究用分級，升降溫也可能來自另一側新聞變少。")
    if week:
        st.caption("週四收束的文字框保留事件日期，箭頭對應該週 K 棒。切回日線可查看確認過程。")
    st.markdown(MAP_STYLE + reaction_map(f), unsafe_allow_html=True)
    st.caption("藍框標出所選交易日的位階。紫框表示當日同類樣本達門檻、新聞反應落在最低 15%。頭部或止跌候選仍須通過價格條件。")
    with st.expander("研究明細 · 查看原始分數與百分位走勢"):
        score = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.12)
        score.add_trace(
            go.Scatter(x=view.index, y=view.score, name="位階 S", mode="lines", line_color=BLUE),
            row=1,
            col=1,
        )
        for val in (1, -1):
            score.add_hline(y=val, line_color="#8A9CB6", line_dash="dot", row=1, col=1)
        for sign, color, title, symbol in [
            (1, CANDIDATE, "利多排名", "circle"),
            (-1, BLUE, "利空排名", "square"),
        ]:
            pts = view[view.side.eq(sign) & view.pct1.notna()]
            if not pts.empty:
                score.add_trace(
                    go.Scatter(
                        x=pts.index,
                        y=pts.pct1,
                        mode="markers",
                        name=title,
                        marker={"size": 9, "color": color, "symbol": symbol},
                        hovertemplate="第 %{y:.1f} 百分位<extra></extra>",
                    ),
                    row=2,
                    col=1,
                )
        score.add_hrect(y0=0, y1=15, fillcolor=CONFIRMED, opacity=0.16, line_width=0, row=2, col=1)
        score.update_yaxes(range=[-3, 103], ticksuffix="%", row=2, col=1)
        score.update_layout(
            height=360,
            margin={"l": 34, "r": 14, "t": 35, "b": 20},
            legend={"orientation": "h", "y": 1.02},
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#B4C2D8",
        )
        score.update_yaxes(gridcolor="rgba(140,155,182,.15)")
        score.update_xaxes(showgrid=False)
        show(score, mobile_height=370)


def study_takeaway(study):
    st.subheader("加入新聞後，少了多少次高檔提醒？")
    cards = []
    for group, name in (("B", "只看價格"), ("D", "價格加上新聞")):
        top = study.loc[study.group.eq(group) & study.kind.eq("top")]
        mature = top.breach20.dropna()
        outcome = (
            f"20 日內再收過候選高點 {int(mature.sum())} / {len(mature)} 次"
            if len(mature)
            else "尚無滿 20 日且可比較的案例"
        )
        cards.append(f"<article>{name}<b>{len(top)} 次兩日確認</b><span>{outcome}</span></article>")
    st.markdown('<div class="nrs-study">' + "".join(cards) + "</div>", unsafe_allow_html=True)
    st.caption(
        "全段歷史重算，同方向 20 個交易日內的提醒合併。這組數字用來衡量篩選效果與重新突破的情形。判斷是否值得輪動，還需驗證交易成本、替代 ETF 的表現及樣本外結果。"
    )


def studies(study, replay):
    def median(x):
        return fmt(x.dropna().median()) if x.notna().any() else "—"

    with st.expander("比較價格與新聞條件　·　A / B / C / D"):
        st.caption(
            "全段歷史研究，含所選日期之後的結果。A 看位階與價格，B 再等兩日確認，C 在 B 加舊版單邊 Z，D 在 B 加新版排名與實際漲跌。"
        )
        summary_rows = []
        for variant in "ABCD":
            for side, zh in [("top", "高檔"), ("bottom", "低檔")]:
                z = study[(study.group == variant) & (study.kind == side)]
                a = z.breach20.dropna()
                summary_rows.append(
                    {
                        "組別": variant,
                        "方向": zh,
                        "合併後次數": len(z),
                        "20 日突破原界線 / 已到期": f"{int(a.sum())} / {len(a)}" if len(a) else "—",
                        "20 日回撤中位數": median(z.drawdown20),
                        "60 日報酬中位數": median(z.return60),
                        "60 日完成數": int(z.return60.count()),
                    }
                )
        st.dataframe(pd.DataFrame(summary_rows), hide_index=True, **WIDTH)
        st.caption(
            "同方向相距少於 20 個交易日只保留首筆。從下一交易日開盤起算，觀察收盤是否再突破候選高點或跌破候選低點。未成熟或缺價不計。樣本可能重疊，未計成本，尚未做樣本外驗證。"
        )
        st.download_button(
            "下載逐筆研究結果", study.to_csv(index=False).encode("utf-8-sig"), "nrs_study.csv"
        )
    with st.expander("檢查 1、3、5 日反應　·　按結果可用日排列"):
        cols = [f"{field}{h}" for h in (1, 3, 5) for field in ("event", "car", "pct")]
        z = replay[cols].dropna(how="all").sort_index(ascending=False).copy()
        for h in (1, 3, 5):
            z[f"car{h}"] = (z[f"car{h}"] * 100).round(3)
            z[f"pct{h}"] = z[f"pct{h}"].round(1)
        z.columns = [f"{h}日{title}" for h in (1, 3, 5) for title in ("事件日", "異常報酬 %", "排名 %")]
        st.dataframe(z.rename_axis("成熟日").reset_index(), hide_index=True, **WIDTH)
        st.download_button("下載完整歷史重算", replay.to_csv().encode("utf-8-sig"), "nrs_replay.csv")


def panel(symbol, show, months, week, news=True):
    try:
        info, stamp, replay, forward, study, events = read(symbol)
    except (ValueError, TypeError, KeyError, AttributeError, OSError, IndexError, pd.errors.ParserError):
        st.warning("尚無完整的 NRS 2.0 研究資料。可先查看原始新聞，等每日更新完成後再重讀。")
        return pd.DataFrame(), pd.DataFrame()
    stale = not pd.Timedelta(0) <= pd.Timestamp.now(tz="Asia/Taipei") - stamp < pd.Timedelta(hours=36)
    if not forward.empty:
        age = pd.Timestamp.now(tz="UTC") - pd.to_datetime(
            forward.iloc[-1].available_at, utc=True, errors="coerce"
        )
        stale = (
            stale
            or not pd.Timedelta(0) <= age < pd.Timedelta(hours=36)
            or forward.index[-1] != replay.index[-1]
        )
    if stale:
        st.warning("資料已超過更新期限或日期未對齊，以下僅供歷史查閱。")
    live = not (stale or forward.empty)
    mode = "歷史重算"
    if live:
        mode = st.radio(
            "資料版本",
            ["逐日紀錄", "歷史重算"],
            index=1 if len(forward) < 6 else 0,
            horizontal=True,
            key="nrs_view_scope",
        )
    f = forward if mode == "逐日紀錄" else replay
    if mode == "逐日紀錄" and not bool(forward.iloc[-1].get("capture_ok", False)):
        st.warning("此筆紀錄的新聞抓取或分類未完成，暫停判讀。")
    if mode == "歷史重算":
        st.caption(
            f"研究資料截至台北時間 {stamp:%m/%d %H:%M}。含事後回補的新聞，無法代表當時可看到的訊號。"
        )
    else:
        available = pd.Timestamp(forward.iloc[-1].available_at).tz_convert("Asia/Taipei")
        st.caption(
            f"最新紀錄產生於台北時間 {available:%m/%d %H:%M}。只採開盤前已取得且分類完成的事件。查看早期資料可切換至歷史重算。"
        )
    # Use only session dates from the exchange-aligned replay to expose skipped ledger runs.
    sessions = replay.loc[f.index[0]:f.index[-1]].index.union(f.index)
    history = f.reindex(sessions)
    inputs = nrs_bottom.bottom_inputs(history)
    states = nrs_bottom.track(inputs)
    stages = bottom_marks(inputs, states).reindex(f.index)
    latest = f.index[-1]
    dt = latest
    if len(f) > 1:
        key = f"nrs_date_{symbol}_{mode}_{dt.date()}"
        options = f.index[::-1]
        marked = f.phase.isin(["candidate", "confirmed", "invalid"]) | stages.isin(["price", "watch", "rebound", "broken"])
        markers = f.index[marked][::-1]
        if len(markers) > 0 and st.checkbox("只看訊號與守底觀察日", key=key + "_filter"):
            options = markers
            key += "_events"
        dt = st.selectbox(
            "判讀交易日",
            list(options),
            format_func=lambda d: f"{d:%Y-%m-%d}　{BASE_STAGES.get(stages.at[d], label(f.at[d, 'code'], f.at[d, 'phase']))}",
            key=key,
        )
        if news:
            watches = f.index[stages.eq("watch")]
            if len(watches) and dt != watches[-1]:
                case = watches[-1]
                st.button(f"看最近的築底觀察 · {case:%Y/%m/%d}", key=key + "_bottom_jump",
                          on_click=st.session_state.update, kwargs={key: case})
            confirmations = f.index[f.phase.eq("confirmed")]
            if len(confirmations) and confirmations[-1] != dt:
                case = confirmations[-1]
                st.button(f"看最近的兩日確認案例 · {case:%Y/%m/%d}", key=key + "_jump",
                          on_click=st.session_state.update, kwargs={key: case})
            if dt != latest and latest in options:
                st.button("回到最新交易日", key=key + "_latest", on_click=st.session_state.update, kwargs={key: latest})
    inputs, states = inputs.loc[:dt], states.loc[:dt]
    if news and (stages.at[dt] != "idle" or pd.notna(inputs.at[dt, "floor_age"])):
        bottom_card(inputs, states, symbol, mode)
        with st.expander("對照當天的單日 NRS 事件"):
            summary(f, symbol, mode, dt)
    else:
        summary(f, symbol, mode, dt)
        if news:
            bottom_card(inputs, states, symbol, mode)
    view = f.loc[:dt]
    if months:
        view = view.loc[dt - pd.DateOffset(months=months) :]
    if news:
        if not forward.empty:
            with st.expander("逐日留存的紀錄　·　回填不覆寫"):
                st.dataframe(
                    forward[
                        ["available_at", "code", "phase", "candidate_at", "confirmed_at", "snapshot_id"]
                    ].iloc[::-1],
                    **WIDTH,
                )
        chart(view, week, show, history=history.loc[:dt], bottom=(inputs, states))
        bottom_review(inputs, states, symbol, mode, history.get("available_at"))
        if mode == "歷史重算":
            study_takeaway(study)
        observation_details(f, dt, info)
        studies(study, replay)
        with st.expander("查看資料品質與判讀方法"):
            st.write(
                f"依發稿時間分組，盤前 {info['pre']} 筆、盤中 {info['intraday']} 筆、待收盤 {info['pending']} 筆。具備盤前完整接收與分類時間的有 {info['timely']} 筆。"
            )
            st.write(
                "目前採敘事新聞。盤前同群只計一票，主導度為多空票差除以總票數，絕對值至少 40%。主導方重要性 3 級列一般、4 至 5 級列重大。資料缺口不當作零報酬。"
            )
            st.write(
                "以事前 120 個有效交易日估計市場模型，用同期間殘差波動調整。排名低於或等於第 15 百分位才檢查背離，利空反應達第 85 百分位優先揭示。3、5 日只作研究。"
            )
            st.write(
                "低檔須 S ≤ −1、股價在修正中且事件日收平或上漲。高檔須 S ≥ 1、股價滯漲且收平或下跌。兩次後續收盤都要守住候選日界線，第二次朝反轉方向收過候選收盤。確認後追蹤至第 5 日，破位或新同側排名超過 30 即解除。"
            )
            st.write(
                "研究 S 取當地已完成的週四與月底，20 週占 65%，20 月占 35%。原輪動策略沿用既有月線延遲，兩者可能不同。成交量與收盤位置僅供參考。"
            )
    return f.loc[:dt].assign(bottom_watch_at=states.watch_date), events
