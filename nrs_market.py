"""Index price, activity and retrospective NRS news, aligned by completed sessions."""
from pathlib import Path
import json

import exchange_calendars as xc
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import yfinance as yf
from plotly.subplots import make_subplots

from nrs_bottom import bottom_inputs, news_windows

ROOT = Path(__file__).resolve().parent
MARKETS = {
    "台灣加權": ("^TWII", "XTAI", "0050.TW", "TWSE 上市市場成交股數"),
    "NASDAQ 綜合": ("^IXIC", "XNYS", "QQQ", "Yahoo Finance 綜合指數報價所列成交量"),
    "費城半導體": ("^SOX", "XNYS", "SOXX", "SOXX ETF 成交股數代理"),
}
OHLC = ["Open", "High", "Low", "Close"]
HEAT = ["#485364", "#526ad1", "#91bfff", "#c9cddb", "#efca76", "#ed9848"]
LABELS = ["資料不足", "冷", "偏冷", "持平", "偏熱", "熱"]


def yahoo(symbol, start):
    f = yf.Ticker(symbol).history(start=start, auto_adjust=False, actions=False, timeout=12)
    if f.empty:
        raise ValueError("未取得行情")
    f.index = f.index.tz_localize(None).normalize()
    return f


def tw_volume(month):
    response = requests.get("https://www.twse.com.tw/exchangeReport/FMTQIK",
                            params={"date":month.strftime("%Y%m01"), "response":"json"},timeout=12)
    response.raise_for_status()
    payload = response.json()
    field = payload["fields"].index("成交股數")
    values = {}
    for entry in payload["data"]:
        year, month_no, day = map(int,entry[0].split("/"))
        values[pd.Timestamp(year+1911,month_no,day)] = int(entry[field].replace(",",""))
    return pd.Series(values,dtype=float)


@st.cache_data(ttl=3600, show_spinner=False)
def market_data(name):
    ticker, _, _, _ = MARKETS[name]
    snap = pd.read_csv(ROOT / "data" / "index_volume" / (ticker[1:]+".csv"),index_col="Date",parse_dates=True)
    start = (snap.index[-1]-pd.Timedelta(days=8)).strftime("%Y-%m-%d")
    warnings = []
    try:
        quotes = yahoo(ticker,start)
    except Exception:
        return snap, ["即時來源暫時無回應，顯示隨版本附上的歷史行情。"]
    fresh = quotes[OHLC].copy()
    try:
        if ticker == "^TWII":
            volumes = []
            for mon in pd.period_range(start, quotes.index.max(),freq="M"):
                try:
                    volumes.append(tw_volume(mon.start_time))
                except (requests.RequestException, KeyError, ValueError):
                    warnings.append(f"{mon} 台股成交股數未補齊。")
            if volumes:
                fresh["Volume"] = pd.concat(volumes)
        elif ticker == "^SOX":
            fresh["Volume"] = yahoo("SOXX",start).Volume
        else:
            fresh["Volume"] = quotes.Volume
    except Exception:
        warnings.append("量能來源未回應，缺量期間暫停評分。")
    fresh = fresh.where(fresh > 0)
    return fresh.combine_first(snap).sort_index(), warnings


def prior_z(x):
    prior = x.shift().rolling(20)
    return (x-prior.mean())/prior.std(ddof=1).replace(0,np.nan)


def periods(daily, freq, cutoff):
    buckets = daily.groupby(daily.index.to_period(freq))
    result = buckets.agg(Open=("Open","first"),High=("High","max"),Low=("Low","min"),Close=("Close","last"),
                         volume=("Volume","sum"), activity=("normal_volume","mean"), news=("news",lambda a:a.iloc[-1]))
    complete_price = buckets[OHLC].count().eq(buckets.size(),axis=0).all(axis=1)
    complete_volume = buckets.Volume.count().eq(buckets.size())
    result.loc[~complete_price, OHLC] = np.nan
    result.loc[~complete_volume, ["volume","activity"]] = np.nan
    result.index = buckets.apply(lambda a:a.index[-1]).to_numpy()
    result = result.loc[:cutoff].copy()
    result["price_z"] = prior_z(result.Close)
    result["volume_z"] = prior_z(np.log(result.activity.where(result.activity.gt(0))))
    result["delta"] = result.volume.diff()
    result["ret"] = result.Close.pct_change(fill_method=None)
    result["speed"] = result.activity.pct_change(fill_method=None)
    return result


def baseline(data, name, events, now):
    _, exchange, _, _ = MARKETS[name]
    cal = xc.get_calendar(exchange)
    end = min(data.index.max(),now.tz_convert(cal.tz).tz_localize(None).normalize())
    # Include whole boundary periods, including scheduled sessions still in the future.
    stop = end + pd.offsets.MonthEnd(0) + pd.Timedelta(days=7)
    schedule = cal.schedule.loc[data.index.min().to_period("M").start_time-pd.Timedelta(days=7):stop]
    if exchange=="XTAI":
        config=json.loads((ROOT/"nrs_config.json").read_text(encoding="utf-8"))
        # 2022-02-04 is a TWSE-verified Lunar New Year closure absent from older calendars.
        closures = config["targets"]["0050.TW"].get("closed_sessions", []) + ["2022-02-04"]
        schedule=schedule.drop(pd.to_datetime(closures),errors="ignore")
    closed = schedule.loc[(schedule["close"]<=now)&(schedule.index<=end)]
    cutoff = closed.index[-1]
    d=data.reindex(schedule.index).copy()
    d[OHLC]=d[OHLC].where(d[OHLC].gt(0).all(axis=1),np.nan,axis=0)
    d["Volume"]=d.Volume.where(d.Volume.gt(0))
    minutes=(schedule["close"]-schedule["open"]).dt.total_seconds()/60
    d["normal_volume"]=d.Volume*(270 if exchange=="XTAI" else 390)/minutes
    counts=events.reindex(d.index)[["pos","neg"]]
    windows=news_windows(events.reindex(d.index))
    d["news"]=windows.share_delta.where(windows.news_ready)
    weekly=periods(d,"W-THU",cutoff)
    monthly=periods(d,"M",cutoff)
    for table in (weekly,monthly):
        for src,dst in (("price_z","price_s"),("volume_z","volume_s")):
            table[dst]=.65*weekly[src].reindex(table.index,method="ffill")+.35*monthly[src].reindex(table.index,method="ffill")
    # Rank even a monthly close against weekly scores strictly before its date.
    for table in (weekly,monthly):
        ranks=[]
        for date,value in table.volume_s.items():
            hist=weekly.loc[weekly.index<date,"volume_s"].dropna().tail(156)
            ranks.append(100*((hist<value).sum()+.5*(hist==value).sum())/156
                         if pd.notna(value) and hist.count()==156 else np.nan)
        table["rank"]=ranks
    d=d.loc[:cutoff].copy()
    d["score"]=weekly.price_s.reindex(d.index,method="ffill")
    d["pos"],d["neg"]=counts.pos,counts.neg
    d["valid"]=d[OHLC].notna().all(axis=1)
    return weekly,monthly,d


def tone(v):
    if pd.isna(v): return 0
    if v<=-15:return 1
    if v<=-5:return 2
    if v>=15:return 5
    if v>=5:return 4
    return 3


def ret_color(r):
    if pd.isna(r) or abs(r)<1e-9:return "#aaaebd"
    k=min(abs(r)/.08,1)
    low=np.array([249,192,191] if r>0 else [169,218,193])
    high=np.array([211,48,60] if r>0 else [23,137,88])
    return "rgb(%d,%d,%d)"%tuple((low+(high-low)*k).astype(int))


from nrs_charts import sync_crosshair


def visualize(view,daily,freq):
    fig=make_subplots(rows=5,cols=1,shared_xaxes=True,vertical_spacing=.038,
                      row_heights=[.40,.16,.16,.07,.21])
    dates=view.index
    fig.add_trace(go.Candlestick(x=dates,open=view.Open,high=view.High,low=view.Low,close=view.Close,
                                 increasing_line_color="#ef777a",decreasing_line_color="#49af89",name="指數 K"),1,1)
    for row,col,title,color in [(2,"price_s","價格 S","#8bcfff"),(3,"volume_s","量能 S","#f7c85f")]:
        fig.add_trace(go.Scatter(x=dates,y=view[col],name=title,line=dict(color=color,shape="hv",width=2.5),
                                 connectgaps=False),row,1)
        for y in (-1,0,1):
            fig.add_hline(y=y,line_color="#526174",line_dash="dot",line_width=1,row=row,col=1)
        fig.update_yaxes(title=title,row=row,col=1)
    levels=[tone(x) for x in view.news]
    scale=[(edge/6,c) for i,c in enumerate(HEAT) for edge in (i,i+1)]
    fig.add_trace(go.Heatmap(x=dates,y=["新聞溫度"],z=[levels],zmin=-.5,zmax=5.5,colorscale=scale,
                             showscale=False,text=[[LABELS[i] for i in levels]],
                             hoverinfo="skip"),4,1)
    fig.add_trace(go.Scatter(x=dates,y=["新聞溫度"]*len(dates),mode="markers",name="新聞溫度",
                             marker=dict(size=10,opacity=.001),
                             text=[LABELS[tone(value)] + (f" {value:+.1f} pp" if pd.notna(value) else "") for value in view.news],
                             hovertemplate="%{text}<extra>新聞溫度</extra>"),4,1)
    fig.add_trace(go.Bar(x=dates,y=view.delta/1e8,marker_color=[ret_color(r) for r in view.ret],
                         name="量差",customdata=view.ret,hovertemplate="量差 %{y:+.3f} 億股<br>報酬 %{customdata:+.2%}<extra></extra>"),5,1)
    fig.update_yaxes(title="量差／億股",zeroline=True,zerolinewidth=2,zerolinecolor="#d8dfed",row=5,col=1)
    daily=daily.loc[:dates[-1]]
    setup=bottom_inputs(daily)
    avg=daily.Volume.rolling(3).mean()
    retests=setup.loc[setup.pattern.eq("回測前低")]
    for b,r in retests.iloc[::-1].iterrows():
        a=r.floor_date
        pa,pb=a.to_period(freq),b.to_period(freq)
        period_map=dict(zip(dates.to_period(freq),dates))
        if pa==pb or pa not in period_map or pb not in period_map or not (avg[b]<avg[a]):continue
        for date,period,name,color in [(a,pa,"A 首次下殺","#ffd06b"),(b,pb,"B 縮量回測","#8bcfff")]:
            fig.add_trace(go.Scatter(x=[period_map[period]],y=[daily.at[date,"Close"]],mode="markers+text",
                                     text=[name],textposition="top center",name=name,
                                     marker=dict(size=12,color=color),customdata=[date.strftime("%Y/%m/%d")],
                                     hovertemplate="%{customdata} · %{text}<br>收盤 %{y:.2f}<extra></extra>"),1,1)
        fig.add_shape(type="line",x0=period_map[pa],x1=period_map[pb],y0=r.floor,y1=r.floor,
                      line=dict(color="#8bcfff",dash="dot"),row=1,col=1)
        break
    fig.update_layout(template="plotly_dark",paper_bgcolor="#111820",plot_bgcolor="#111820",height=715,showlegend=False,xaxis_rangeslider_visible=False,
                      hovermode="x unified",hoversubplots="axis",margin=dict(l=28,r=14,t=25,b=25))
    fig.update_yaxes(automargin=True)
    sync_crosshair(fig)
    return fig


def render(show):
    name=st.radio("觀察市場",list(MARKETS),horizontal=True,key="index_market")
    ticker,_,proxy,source=MARKETS[name]
    freq=st.radio("價量圖週期",["週線","月線"],horizontal=True,key="index_freq")
    with st.spinner("讀取指數行情與量能…"):
        bars,warnings=market_data(name)
        path=ROOT/"data"/"nrs_v2"/(proxy.replace(".","_")+"_replay.csv")
        try:
            events=pd.read_csv(path,index_col="session",parse_dates=["session"])
        except (FileNotFoundError,ValueError,pd.errors.ParserError):
            events=pd.DataFrame(columns=["pos","neg"],index=pd.DatetimeIndex([]))
        w,m,d=baseline(bars,name,events,pd.Timestamp.now(tz="UTC"))
    for msg in dict.fromkeys(warnings):st.caption(msg)
    from nrs_stock_research import add_archive_news, FIVE_YEARS_START
    news_kind = st.radio("新聞來源", ["五年歷史抽樣", "原 NRS 每日事件"],
                         horizontal=True, key="index_news_kind")
    if news_kind == "五年歷史抽樣":
        w, m = add_archive_news(w, m, ticker)
        st.caption("新聞溫度：近 4 個完成週的利多占比，減此前 12 週利多占比，並對小樣本收縮。Google News 歷史搜尋抽樣、標題規則分類、延遲 24 小時；近四週至少 6 則、此前 12 週至少 18 則方向明確標題，資料不足為灰色。月線採期末前最新完成週。")
    period = st.radio("顯示區間", ["近 1 年", "近 3 年", "近 5 年"], index=2,
                      horizontal=True,key="index_span")
    table=w if freq=="週線" else m
    valid=table.index[table.Close.notna()]
    if not len(valid):
        st.info("尚無完整價格週期。");return
    date=st.selectbox("判讀期末",valid[::-1],format_func=lambda x:x.strftime("%Y/%m/%d"),
                      key=f"index_end_{ticker}_{freq}")
    r=table.loc[date]
    def num(v,fmt):return format(v,fmt) if pd.notna(v) else "資料不足"
    c1,c2,c3=st.columns(3)
    c1.metric("價格 S",num(r.price_s,"+.2f"))
    c2.metric("量能 S",num(r.volume_s,"+.2f"))
    c3.metric("市場氣氛 · 利多占比變化",num(r.news,"+.1f")+(" pp" if pd.notna(r.news) else ""))
    position="資料不足" if pd.isna(r.price_s) else "偏低檔" if r.price_s<=-1 else "偏高檔" if r.price_s>=1 else "中段"
    level="待排名" if pd.isna(r["rank"]) else "高量" if r["rank"]>=85 else "低量" if r["rank"]<=15 else "常態量"
    st.write(f"價格{position}　｜　{level} · 歷史排名 {num(r['rank'],'.0f')}　｜　日均量較前期 {num(r.speed,'+.1%')}　｜　新聞{LABELS[tone(r.news)]}")
    st.caption(f"{name} {ticker} · {source} · 已取得日行情至 {d.Close.last_valid_index():%Y/%m/%d}。")
    years = {"近 1 年":1,"近 3 年":3,"近 5 年":5}[period]
    view=table.loc[date-pd.DateOffset(years=years):date]
    show(visualize(view,d,"W-THU" if freq=="週線" else "M"),mobile_height=650)
    download=table.loc[FIVE_YEARS_START:].copy()
    st.download_button("下載五年指標 CSV", download.to_csv().encode("utf-8-sig"),
                       file_name=f"{ticker[1:]}_{freq}_5years.csv",mime="text/csv",
                       key="index_history_csv")
    if news_kind == "五年歷史抽樣" and "news_samples" in table:
        coverage=download.news.notna().sum()
        st.caption(f"五年區間有效溫度 {coverage}/{len(download)} 個週期；選定週期最近四週方向明確的標題樣本：{num(r.news_samples,'.0f')} 則。")
    st.markdown("　".join(f'<span style="color:{c}">■</span> {label}' for c,label in zip(HEAT,LABELS)),unsafe_allow_html=True)
    st.caption("游標移到任一圖層即可貫穿五圖；點擊固定日期，再點同日或雙擊解除。")
    st.caption("零軸上方為量增，下方為量縮。紅色表示指數上漲，綠色表示下跌，灰色表示持平或缺報酬。漲跌幅越大顏色越深，8% 達最深色。")
    with st.expander("讀懂分數與 A／B 標記"):
        st.write("價格與量能各自取 65% 的 20 週 Z 加 35% 的 20 月 Z，使用此前 20 個完整週期作基準。價格取收盤，量能取每期日均成交股數的對數，美股半日市日量按交易時長換算。週線以週四收束，月線取最後交易日。")
        st.write("量能排名與此前最近 156 個有效週分數比較。底部每期只有一根柱，顯示實際成交總股數減上期總股數，短週可能自然量縮。原 NRS 每日事件新聞溫度比較近 5 日與此前 60 日利多占比；歷史抽樣使用上方說明的週窗，深灰代表資料不足。")
        st.write("A 為下跌段參考收盤前低，B 為反彈後回測守住且三日平均成交股數低於 A 的日期。圖上顯示截至選定期末最新一組可分辨的 A／B。兩點同屬一根 K 棒時可切換較短週期查看。")
