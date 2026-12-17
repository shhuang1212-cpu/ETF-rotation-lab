"""Streamlit read-only views. A chart, a card and a weekly overlay consume the same stored state."""

from pathlib import Path
from html import escape
import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from nrs_engine import VERSION, LABEL, COLORS, READY, WARMUP, label, weekly, OHLC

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


def tiles(items):
    blocks = []
    for name, val, note in items:
        blocks.append(
            f'<div class="ff-tile"><div class="ff-khead">{escape(name)}</div>'
            f'<div class="ff-value">{escape(val)}</div><div class="ff-small">{escape(note)}</div></div>'
        )
    st.markdown('<div class="ff-grid">' + "".join(blocks) + "</div>", unsafe_allow_html=True)


def reason(r):
    if r.code in ("bottom", "top"):
        side = "低" if r.code == "bottom" else "高"
        action = "跌破" if side == "低" else "突破"
        end = "高" if side == "低" else "低"
        if r.phase in ("confirmed", "held"):
            return f"{r.confirmed_at:%m/%d} 已通過兩日價格條件。只確認短線走勢，仍可能反轉。"
        return f"觀察兩日收盤能否守住候選日{side}點 {r.boundary:.2f}。若{action}即失效，第二日須收得比 {r.anchor:.2f} 更{end}。"
    return {
        "missing": "行情、基準或資料品質未通過檢查。等待補齊，不延用前一筆提示。",
        "mixed": "沒有一方達到主導門檻。這一天不增加任何一側的樣本。",
        "none": "這一天沒有符合條件的盤前新聞。缺少新證據時不推測轉折。",
        "weak": "主導方向的最高重要性低於 3 級，當日未計入反應分布。",
        "risk": "利空反應位於同類事件較強的一端，暫停低檔候選追蹤。",
        "warm": f"同方向、同強度的參考日少於 {WARMUP} 天，暫不顯示排名。",
        "thin": f"已有初步排名，需先累積 {READY} 個同類參考日才會篩選候選。",
        "invalid": "價格未守住界線、第二日未通過確認或出現反向條件，原候選停止追蹤。",
        "expired": "追蹤期已結束，或同方向反應回到解除門檻以上。等待新事件。",
        "rising": "相對基準偏弱，但 ETF 當天仍上漲，不能列為高檔利多不漲。",
        "falling": "相對基準偏強，但 ETF 當天仍下跌，不能列為低檔利空不跌。",
    }.get(r.code, "未同時符合新聞、波段位階及價格條件。維持原有資金與風險檢查。")


def summary(f, symbol, mode, date, item):
    r = f.loc[date]
    counts = f.loc[:date].dropna(subset=["car1"]).groupby(["side", "tier"]).size()
    note = {"major": "重大", "standard": "一般"}.get(r.tier, "")
    side = "利多" if r.side == 1 else "利空" if r.side == -1 else "無單邊"
    day = r.score_date
    badge = "warn" if r.code in ("missing", "top", "risk", "invalid") else "blue"
    st.markdown(
        f"""<section class="ff-hero" aria-label="反應判讀">
    <div><span class="ff-pill {badge}">{mode}</span>　{symbol}　·　{date:%Y/%m/%d}
    <div class="ff-priority">{escape(label(r.code, r.phase))}</div>
    <div class="ff-small">{escape(reason(r))}</div></div>
    <div class="ff-goal"><div style="width:100%"><div class="ff-small">同類參考日　／　候選門檻 {READY} 日</div>
    {"".join(f'<div style="margin-top:9px"><b>{title}</b>　一般 {counts.get((s, "standard"), 0)}　·　重大 {counts.get((s, "major"), 0)}</div>' for title, s in [("利多", 1), ("利空", -1)])}
    <div class="ff-small" style="margin-top:9px">四組分開累積，當日排名排除當筆</div></div></div></section>""",
        unsafe_allow_html=True,
    )
    tiles(
        [
            (
                "波段位階 S",
                fmt(r.score, "+.2f"),
                f"截至 {day:%m/%d} 週四" if pd.notna(day) else "待完整週、月線",
            ),
            ("盤前事件群", f"{int(r.pos)} 多 · {int(r.neg)} 空", "主導度 " + fmt(r.dominance, "+.0%")),
            ("ETF 當日報酬", fmt(r.raw), "模型預期 " + fmt(r.expected)),
            (
                "反應百分位",
                fmt(r.pct1, ".1f") + (" %" if pd.notna(r.pct1) else ""),
                f"{note}{side} · 先前 {fmt(r.n1, '.0f')} 日" if r.side else "無可比較方向",
            ),
        ]
    )
    st.caption(
        f"異常報酬 {fmt(r.ar)}　·　相對量 {fmt(r.vol_ratio, '.2f')} 倍　·　收盤位置 {fmt(r.location, '.0%')}　·　基準 {item['benchmark']}。百分位越低代表同類消息推動力越弱，不能當作轉折機率。"
    )
    if r.phase in ("wait", "confirmed", "held") and r.candidate_at in f.index:
        seed = f.loc[r.candidate_at]
        st.info(
            f"候選日 {r.candidate_at:%m/%d} 的 ETF 報酬為 {fmt(seed.raw)}，反應排名在第 {fmt(seed.pct1, '.1f')} 百分位。"
            f"觀察界線為 {r.boundary:.2f}。今日消息為「{label(r.observation)}」，上方狀態延續自候選日。"
        )


def bands(fig, frame, week=False, show_strong=False):
    for k, color in COLORS.items():
        if k == "strong" and not show_strong:
            continue
        mask = frame.code.eq(k)
        delta = pd.Timedelta(hours=84 if week else 12)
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


def add_price(fig, v, week):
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
    fig.add_trace(
        go.Scatter(
            x=v.index,
            y=v.Close,
            customdata=custom,
            showlegend=False,
            mode="lines",
            line=dict(width=0),
            hovertemplate="%{customdata}<extra></extra>",
        ),
        row=1,
        col=1,
    )
    bands(fig, v, week)


def chart(f, week, show):
    view = weekly(f) if week else f
    if view.empty:
        st.info("尚無完整週四快照，可切回日線。")
        return
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True, row_heights=[0.51, 0.24, 0.25], vertical_spacing=0.06
    )
    add_price(fig, view, week)
    for phase, name, shape, color in [
        ("candidate", "候選", "circle-open", "#e8a13c"),
        ("confirmed", "兩日確認", "diamond", "#48bfaf"),
        ("invalid", "失效", "x", "#9ba5bc"),
    ]:
        pts = view[view.phase.eq(phase)]
        if not pts.empty:
            fig.add_trace(
                go.Scatter(
                    x=pts.index,
                    y=pts.Close,
                    mode="markers",
                    name=name,
                    marker=dict(size=10, color=color, symbol=shape, line_width=2),
                ),
                row=1,
                col=1,
            )
    fig.add_trace(
        go.Scatter(x=view.index, y=view.score, name="位階 S", mode="lines", line_color="#669BEA"),
        row=2,
        col=1,
    )
    for val in (1, -1):
        fig.add_hline(y=val, line_color="#8193a9", line_dash="dot", row=2, col=1)
    for sign, color, title in [(1, "#da9a3d", "利多排名"), (-1, "#508ade", "利空排名")]:
        pts = view[view.side.eq(sign) & view.pct1.notna()]
        fig.add_trace(
            go.Scatter(
                x=pts.index,
                y=pts.pct1,
                mode="markers",
                name=title,
                marker=dict(size=7, color=color),
                hovertemplate="%{y:.1f}%<extra></extra>",
            ),
            row=3,
            col=1,
        )
    fig.add_hrect(y0=0, y1=15, fillcolor="#39a799", opacity=0.12, line_width=0, row=3, col=1)
    fig.update_yaxes(range=[-3, 103], ticksuffix="%", row=3, col=1)
    fig.update_layout(
        hovermode="x unified",
        xaxis_rangeslider_visible=False,
        height=565,
        margin=dict(l=28, r=15, t=55, b=20),
        legend=dict(orientation="h", y=1.13),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#8999af",
    )
    fig.update_yaxes(gridcolor="rgba(140,155,182,.15)")
    fig.update_xaxes(showgrid=False)
    show(fig, mobile_height=480)
    st.caption(
        "藍底為低檔候選追蹤，橘底為高檔候選追蹤，紅底為利空強烈。週線只顯示週四收束時的最後一筆狀態，週內變化請看日線。"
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
    dt = f.index[-1]
    if len(f) > 1:
        key = f"nrs_date_{symbol}_{mode}_{dt.date()}"
        options = f.index[::-1]
        markers = f.index[f.phase.isin(["candidate", "confirmed", "invalid"])][::-1]
        if len(markers) > 0 and st.checkbox("只看候選、確認與失效日", key=key + "_filter"):
            options = markers
            key += "_events"
        dt = st.selectbox(
            "判讀交易日",
            list(options),
            format_func=lambda d: f"{d:%Y-%m-%d}　{label(f.loc[d, 'code'], f.loc[d, 'phase'])}",
            key=key,
        )
    summary(f, symbol, mode, dt, info)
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
        chart(view, week, show)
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
    return f.loc[:dt], events
