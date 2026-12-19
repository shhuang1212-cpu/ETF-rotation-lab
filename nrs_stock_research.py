"""Five-year retrospective stock-investing study, with a locked chronological test."""
from dataclasses import dataclass, asdict
from itertools import product
from pathlib import Path
import json

import exchange_calendars as xc
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from nrs_market import MARKETS, ROOT, baseline, sync_crosshair

DATA = ROOT / "data" / "index_volume"
STUDY = ROOT / "data" / "index_research"
FIVE_YEARS_START = pd.Timestamp("2021-12-19")
TRAIN_END = pd.Timestamp("2024-12-31")
SNAPSHOT_END = pd.Timestamp("2026-12-18")
ASSETS = ("0050", "00685L", "00662", "00670L", "00830", "00865B")
MARKET_CODES = ("TWII", "IXIC", "SOX")
# Fixed targets are the shares of the entire portfolio: original / leveraged / bonds.
FIXED_ALLOCATIONS = {
    "fixed": (1., 0., 0.),
    "fixed_bal": (.7, 0., .3),
    "fixed_conservative": (.7, .1, .2),
    "fixed_balanced": (.5, .3, .2),
    "fixed_growth": (.4, .4, .2),
    "fixed_aggressive": (.2, .6, .2),
    "fixed_2x": (0., 1., 0.),
}
DYNAMIC_LABELS = {
    "price":"價格 S",
    "volume":"價格＋量能＋量差",
    "full":"四指標綜合",
}
MODE_LABELS = {
    "fixed":"100% 原型",
    "fixed_bal":"70% 原型＋30% 短債",
    "fixed_conservative":"保守 70／10／20",
    "fixed_balanced":"平衡 50／30／20",
    "fixed_growth":"成長 40／40／20",
    "fixed_aggressive":"積極 20／60／20",
    "fixed_2x":"100% 正二",
    **DYNAMIC_LABELS,
    **{f"{mode}_wide": f"{label}（擴大正二）" for mode,label in DYNAMIC_LABELS.items()},
}
MODE_COLORS = {
    "fixed":"#8b97a8", "fixed_bal":"#80c5b2",
    "fixed_conservative":"#79af9d","fixed_balanced":"#68bfce",
    "fixed_growth":"#75a8f1","fixed_aggressive":"#f3bd67","fixed_2x":"#ec8f7f",
    "price":"#70c4ee","volume":"#d6c192","full":"#b49af7",
    "price_wide":"#429bc9","volume_wide":"#dab04f","full_wide":"#a07ae9",
}
INITIAL = 1_000_000
MONTHLY = 60_000
BUY_COST, SELL_COST = .0015, .0025
# Official TWSE / issuer corporate actions, for the archived 2021–2026 snapshot.
# Close marks are forward-filled on these suspensions, never executable.
FROZEN_DATES=pd.DatetimeIndex([
    "2025-06-11","2025-06-12","2025-06-13","2025-06-16","2025-06-17", # 0050
    "2026-07-01","2026-07-02","2026-07-03","2026-07-06", # 00685L 24:1
    "2026-11-11","2026-11-12","2026-11-13","2026-11-16", # 00662 5:1
])


def normalize_snapshot(ticker, frame):
    """Repair a known mixed split-adjusted price scale without changing the raw archive.
    Fubon confirms 00662 5:1; TWSE last pre-split close 117.80, reference 23.56.
    The archive switches to post-split-equivalent values on 2026-11-09.
    """
    d=frame.copy()
    if ticker=="00662" and all(pd.Timestamp(x) in d.index for x in ("2026-11-06","2026-11-09","2026-11-10")):
        old=float(d.loc["2026-11-06","Close"])
        new=float(d.loc["2026-11-09","Close"])
        ratio=new/old
        if .14<ratio<.28:
            if not np.isclose(d.loc["2026-11-10","Close"],23.56,atol=.02):
                raise ValueError("00662 分割價格需重新核對")
            d.loc[:"2026-11-06",["Open","Close"]]/=5.
        elif not .7<ratio<1.3:
            raise ValueError("00662 分割前後價格異常，停止回測")
    if d.Close.pct_change(fill_method=None).abs().gt(.45).any():
        raise ValueError(f"{ticker} 發現超過 45% 單日變動，請先查核分割或行情")
    return d



def load_news(ticker):
    path = STUDY / "weekly_news.csv"
    df = pd.read_csv(path,parse_dates=["date"])
    df = df.loc[df.symbol.eq(ticker.lstrip("^"))].set_index("date").sort_index()
    # Failed retrieval never becomes a neutral or empty observation.
    good = df["ok"].eq(True)
    pos, neg = df.pos.where(good), df.neg.where(good)
    current_pos, current_neg = pos.rolling(4,min_periods=3).sum(), neg.rolling(4,min_periods=3).sum()
    old_pos, old_neg = pos.shift(4).rolling(12,min_periods=10).sum(), neg.shift(4).rolling(12,min_periods=10).sum()
    n = current_pos + current_neg
    old_n = old_pos + old_neg
    prior_share=old_pos/old_n.where(old_n.ge(18))
    raw_share=current_pos/n.where(n.ge(6))
    # Shrink small samples toward their own earlier baseline to reduce flicker.
    df["news"] = 100*(raw_share-prior_share)*n/(n+5)
    df["news_samples"] = n
    df["news_baseline_samples"] = old_n
    return df


def add_archive_news(weekly, monthly, ticker):
    news = load_news(ticker)
    columns = ["news", "news_samples", "news_baseline_samples", "returned", "sample_count", "pos", "neg", "capped", "ok"]
    w = weekly.drop(columns=["news"],errors="ignore").join(news[columns])
    m = monthly.drop(columns=["news"],errors="ignore").join(
        news[columns].reindex(monthly.index,method="ffill",tolerance=pd.Timedelta(days=10)))
    return w,m


def inputs():
    """Use TAIEX sessions to schedule one Taiwan-open decision per signal week."""
    empty = pd.DataFrame(columns=["pos","neg"],index=pd.DatetimeIndex([]))
    indicators = {}
    for name, (symbol, exchange, _, _) in MARKETS.items():
        bars = pd.read_csv(DATA/(symbol[1:]+".csv"),index_col="Date",parse_dates=True)
        w,m,_ = baseline(bars,name,empty,pd.Timestamp("2026-12-19T00:00Z"))
        w,m = add_archive_news(w,m,symbol)
        w["delta_ratio"] = w.delta / w.volume.shift()
        w["score_change"] = w.price_s.diff()
        # Timestamp each completed week at the actual exchange close, then use
        # only records available strictly before the Taiwan execution open.
        schedule = xc.get_calendar(exchange).schedule
        w["available"] = schedule.close.reindex(w.index)
        indicators[symbol[1:]] = (w,m)
    frames = [normalize_snapshot(ticker,pd.read_csv(DATA/(ticker+".TW.csv"),index_col="Date",parse_dates=True))
              for ticker in ASSETS]
    opens = pd.concat([f.Open.rename(t) for f,t in zip(frames,ASSETS)],axis=1)
    closes = pd.concat([f.Close.rename(t) for f,t in zip(frames,ASSETS)],axis=1)
    opens = opens.loc[FIVE_YEARS_START:SNAPSHOT_END]
    closes = closes.reindex(opens.index)
    if not (np.isfinite(opens).all().all() and np.isfinite(closes).all().all()
            and opens.gt(0).all().all() and closes.gt(0).all().all()):
        raise ValueError("ETF 價格缺漏，暫停研究回測")
    signal_dates = pd.Series(opens.index, index=opens.index).groupby(opens.index.to_period("W-THU")).first()
    signal_dates = pd.DatetimeIndex(signal_dates)
    sessions = xc.get_calendar("XTAI").schedule.open.reindex(signal_dates)
    if sessions.isna().any():
        raise ValueError("執行日期不在交易日曆")
    targets = pd.DataFrame(index=signal_dates)
    for code,(w,_) in indicators.items():
        usable = w.loc[w.available.notna(),["available","price_s","volume_s","delta_ratio","speed","ret","news","score_change"]]
        aligned = pd.merge_asof(pd.DataFrame({"open":sessions.array},index=signal_dates),
                                usable.sort_values("available"),left_on="open",right_on="available",
                                direction="backward",allow_exact_matches=False,tolerance=pd.Timedelta(days=12))
        for col in ["price_s","volume_s","delta_ratio","speed","ret","news","score_change"]:
            targets[f"{code}_{col}"] = aligned[col].to_numpy()
    return indicators, opens, closes, targets


@dataclass(frozen=True)
class Params:
    core: float
    low: float
    high: float
    defensive: float
    lever: float


LEVER_RATIOS = (0., .2, .4, .6, .8, 1.)
WIDE_GRID = [Params(*values) for values in product(
    (.7,.85,1.0), (-1.,-1.5), (1.,1.5), (.25,.40), LEVER_RATIOS)]
GRID = [params for params in WIDE_GRID if params.lever <= .2]


def weights(signals, mode, params):
    index = signals.index
    allocations = np.zeros((len(index),len(ASSETS)))
    if mode in FIXED_ALLOCATIONS:
        original,lever,bond=FIXED_ALLOCATIONS[mode]
        allocations[:,[0,2,4]]=original/3
        allocations[:,[1,3]]=lever/2
        allocations[:,-1]=bond
        return pd.DataFrame(allocations,index=index,columns=ASSETS)
    mode=mode.removesuffix("_wide")
    for market,orig,lev in [("TWII",0,1),("IXIC",2,3),("SOX",4,None)]:
        f=signals[[f"{market}_{col}" for col in ["price_s","ret","volume_s","delta_ratio","speed","news","score_change"]]].copy()
        f.columns=["p","r","v","d","speed","news","change"]
        # A weak low is kept under watch; add risk only after weekly stabilization.
        low=f.p.le(params.low)
        high=f.p.ge(params.high)
        stable=f.r.ge(0)
        low_turn=low & stable
        high_stall=high & f.r.le(0)
        falling=low & f.r.lt(-.025)
        if mode != "price":
            # Require both total volume change and daily-average change to
            # distinguish real expansion from extra holiday trading days.
            contraction=f.d.lt(0) & f.speed.lt(0)
            expansion=f.d.gt(0) & f.speed.gt(0)
            support=contraction | (expansion & f.v.ge(.5) & f.r.gt(.015))
            volume_ok=f[["v","d","speed"]].notna().all(axis=1)
            selling=expansion & f.v.ge(.5) & f.r.lt(-.015)
            low_turn &= support | ~volume_ok
            falling |= (f.p.lt(0) & selling)
            high_stall |= f.p.ge(params.high-.25) & selling
            if mode == "full":
                cold=f.news.le(-5)
                hot=f.news.ge(5)
                # News is confirmation of price/volume behavior, with an
                # explicit fallback when the archived sample is unavailable.
                cold_resilience=low & stable & cold & ~selling
                low_turn |= cold_resilience & volume_ok
                high_stall |= high & hot & f.r.le(.01)
        risk=np.full(len(f),params.core)
        risk[falling.to_numpy() | high_stall.to_numpy()] = max(.35,params.core-params.defensive)
        risk[low_turn.to_numpy()]=1.
        risk[f.p.isna().to_numpy()]=params.core
        lev_ratio=np.where(low_turn,params.lever,0.) if lev is not None else np.zeros(len(f))
        allocations[:,orig]=risk*(1-lev_ratio)/3
        if lev is not None:allocations[:,lev]=risk*lev_ratio/3
        allocations[:,-1]+=(1-risk)/3
    return pd.DataFrame(allocations,index=index,columns=ASSETS)


def simulate(opens, closes, desired, initial=INITIAL, monthly=MONTHLY):
    """Daily marks; cash deposits at open; costed trades at subsequent local open."""
    oa,ca=opens.to_numpy(),closes.to_numpy()
    calendar=opens.index
    targets=desired.reindex(calendar,method="ffill").fillna(0).to_numpy()
    decision=calendar.isin(desired.index)
    first_of_month=np.r_[False,calendar[1:].month != calendar[:-1].month]
    holdings=np.zeros(len(ASSETS))
    cash=initial
    previous_nav=initial
    principal=initial
    unit=1.
    last_rotation=None
    # Pause all portfolio trades on known fund split suspensions (conservative, common to every model).
    frozen=FROZEN_DATES
    results=[]
    for i,date in enumerate(calendar):
        marked=holdings*oa[i]
        deposit=monthly if first_of_month[i] else 0.
        predeposit=marked.sum()+cash
        total=predeposit+deposit
        principal+=deposit
        cash+=deposit
        target=targets[i]
        if target.sum()<=0:raise ValueError("初始權重不可缺漏")
        gap=np.max(np.abs(marked/total-target))
        rotation=(i>0 and decision[i] and gap>=.05 and
                  (last_rotation is None or (date-last_rotation).days>=28))
        cost=0.
        tradable=date not in frozen
        rotation=rotation and tradable
        if tradable and (i==0 or rotation):
            # Fixed-point cost deduction keeps the order feasible on both sides.
            for _ in range(8):
                trade=target*(total-cost)-marked
                cost=np.maximum(trade,0).sum()*BUY_COST + np.maximum(-trade,0).sum()*SELL_COST
            marked=target*(total-cost)
            cash=0.
            if rotation:last_rotation=date
        elif cash>0 and tradable:
            deficit=np.maximum(target*total-marked,0)
            fractions=deficit/deficit.sum() if deficit.sum()>0 else target
            invest=cash/(1+BUY_COST)
            marked+=invest*fractions
            cost=invest*BUY_COST
            cash=0.
        holdings=marked/oa[i]
        nav=(holdings*ca[i]).sum()+cash
        # Remove deposits at their actual start-of-day economic time.
        unit*=predeposit/previous_nav * nav/total
        results.append([nav,unit,principal,float(rotation),cost,*((holdings*ca[i])/nav)])
        previous_nav=nav
    frame=pd.DataFrame(results,index=calendar,columns=["nav","unit","principal","rotation","cost",*ASSETS])
    frame["drawdown"]=frame.unit / frame.unit.cummax().clip(lower=1)-1
    return frame


def stats(frame, start=None):
    before=frame.loc[frame.index<start] if start is not None else frame.iloc[:0]
    d=frame.loc[start:] if start is not None else frame
    initial_unit=before.unit.iloc[-1] if len(before) else 1.
    base_date=before.index[-1] if len(before) else d.index[0]
    normalized=d.unit/initial_unit
    span=max((d.index[-1]-base_date).days/365.25,1/365.25)
    cagr=normalized.iloc[-1]**(1/span)-1
    mdd=(normalized/normalized.cummax().clip(lower=1)-1).min()
    leveraged=d["00685L"]+d["00670L"]
    return {"cagr":cagr,"mdd":mdd,"calmar":cagr/max(-mdd,.01),"rotations":int(d.rotation.sum()),
            "rotation_per_year":float(d.rotation.sum())/span,"cost":float(d.cost.sum()),
            "nav":float(d.nav.iloc[-1]),"principal":float(d.principal.iloc[-1]),
            "lever_mean":float(leveraged.mean()),"lever_peak":float(leveraged.max())}


def optimize():
    indicators,opens,closes,signals=inputs()
    results={}
    trials=[]
    sensitivity=[]
    train_open=opens.loc[:TRAIN_END]
    train_close=closes.loc[:TRAIN_END]
    STUDY.mkdir(exist_ok=True)

    def evaluate(mode, params):
        desired=weights(signals,mode,params)
        curve=simulate(opens,closes,desired)
        train=stats(curve.loc[:TRAIN_END])
        test=stats(curve,pd.Timestamp("2025-01-01"))
        return {
            "params":asdict(params),"full":stats(curve),"train":train,"test":test,
            "lever_target_max":float(desired[["00685L","00670L"]].sum(axis=1).max()),
        },curve,desired

    def save(mode, evaluation):
        result,curve,desired=evaluation
        if mode in FIXED_ALLOCATIONS:
            result["fixed_allocation"]=dict(zip(("original","lever","bond"),FIXED_ALLOCATIONS[mode]))
        results[mode]=result
        curve.index.name="Date"
        curve.to_csv(STUDY/f"curve_{mode}.csv",float_format="%.10g")
        desired.to_csv(STUDY/f"target_{mode}.csv",float_format="%.10g")

    for mode,(original,lever,bond) in FIXED_ALLOCATIONS.items():
        params=Params(original+lever,-1,1,.25,lever)
        evaluation=evaluate(mode,params)
        trials.append({"mode":mode,**asdict(params),**evaluation[0]["train"]})
        save(mode,evaluation)

    for mode in DYNAMIC_LABELS:
        ranking=[]
        for params in WIDE_GRID:
            w=weights(signals.loc[:TRAIN_END],mode,params)
            stt=stats(simulate(train_open,train_close,w))
            trials.append({"mode":f"{mode}_wide",**asdict(params),**stt})
            ranking.append((stt["calmar"],stt["cagr"],stt["mdd"],params))
        # All selections observe training only. The earlier restricted search
        # can be recovered exactly from the wider grid without changing it.
        old=max((r for r in ranking if r[-1].lever<=.2),key=lambda r:r[:3])[-1]
        wide=max(ranking,key=lambda r:r[:3])[-1]
        save(mode,evaluate(mode,old))
        save(f"{mode}_wide",evaluate(mode,wide))
        for lever in LEVER_RATIOS:
            params=max((r for r in ranking if r[-1].lever==lever),key=lambda r:r[:3])[-1]
            result,_,_=evaluate(mode,params)
            sensitivity.append({
                "mode":mode,**asdict(params),"lever_target_max":result["lever_target_max"],
                **{f"{span}_{metric}":value
                   for span in ("train","test","full")
                   for metric,value in result[span].items()},
            })

    pd.DataFrame(trials).to_csv(STUDY/"training_trials.csv",index=False,float_format="%.10g")
    pd.DataFrame(sensitivity).to_csv(STUDY/"leverage_sensitivity.csv",index=False,float_format="%.10g")
    for code,(w,m) in indicators.items():
        for freq,table in (("weekly",w),("monthly",m)):
            table.loc[FIVE_YEARS_START:].to_csv(STUDY/f"{code}_{freq}.csv",float_format="%.10g")
    signals.to_csv(STUDY/"execution_signals.csv",float_format="%.10g")
    results={mode:results[mode] for mode in MODE_LABELS}
    (STUDY/"results.json").write_text(json.dumps(results,indent=2,ensure_ascii=False),encoding="utf-8")
    return results


def research_figure(curves,selected):
    colors=MODE_COLORS
    labels=MODE_LABELS
    fig=make_subplots(rows=3,cols=1,shared_xaxes=True,vertical_spacing=.065,row_heights=[.42,.25,.33],
                      subplot_titles=("總資產（含每月投入）","每日時間加權回撤","所選策略實際資產占比"))
    for mode,frame in curves.items():
        for row,col,scale in [(1,"nav",1e-4),(2,"drawdown",100)]:
            fig.add_trace(go.Scatter(x=frame.index,y=frame[col]*scale,name=labels[mode],
                                     legendgroup=mode,showlegend=row==1,
                                     line=dict(color=colors[mode],width=2.4 if mode==selected else 1.4,
                                               dash="dot" if mode in DYNAMIC_LABELS else "solid")),row,1)
    for asset,color in zip(ASSETS,["#77c6e8","#367caf","#a8b0f4","#7652dc","#edb458","#83b9a3"]):
        fig.add_trace(go.Scatter(x=curves[selected].index,y=100*curves[selected][asset],
                                 name=asset,stackgroup="assets",mode="lines",
                                 line=dict(width=.5,color=color),fillcolor=color),3,1)
    rotated=curves[selected].loc[curves[selected].rotation.gt(0)]
    fig.add_trace(go.Scatter(x=rotated.index,y=rotated.nav/1e4,name="所選策略輪動日",
                             mode="markers",marker=dict(size=6,color="#eee2a5",symbol="diamond"),
                             hovertemplate="輪動日 %{x|%Y/%m/%d}<extra></extra>"),1,1)
    fig.add_shape(type="line",xref="x3",yref="paper",x0="2025-01-01",x1="2025-01-01",y0=0,y1=1,
                  line=dict(color="#e0e2ef",dash="dot"))
    fig.add_annotation(x="2025-01-01",y=1.015,xref="x3",yref="paper",text="既有檢查期開始",showarrow=False)
    fig.update_yaxes(title="萬元 TWD",row=1,col=1)
    fig.update_yaxes(title="回撤 %",row=2,col=1)
    fig.update_yaxes(title="配置 %",range=[0,100],row=3,col=1)
    fig.update_layout(height=800,template="plotly_dark",paper_bgcolor="#111820",plot_bgcolor="#111820",
                      legend=dict(orientation="h",y=-.07),margin=dict(l=40,r=15,t=48,b=70))
    return sync_crosshair(fig)


def comparison_table(results):
    rows=[]
    for mode,v in results.items():
        f,t=v["full"],v["test"]
        if mode in FIXED_ALLOCATIONS:
            split=" / ".join(f"{x:.0%}" for x in FIXED_ALLOCATIONS[mode])
        else:
            split=f"單市場條件正二 {v['params']['lever']:.0%}"
        rows.append({
            "策略":MODE_LABELS[mode],"配置（原型／正二／短債）":split,
            "期末資產（萬）":round(f["nav"]/1e4,1),"五年年化":f"{f['cagr']:.2%}",
            "五年 MDD":f"{f['mdd']:.2%}","五年 Calmar":round(f["calmar"],3),
            "檢查期年化":f"{t['cagr']:.2%}","檢查期 MDD":f"{t['mdd']:.2%}",
            "正二日均占比":f"{f.get('lever_mean',0):.2%}",
            "平均輪動／年":round(f["rotation_per_year"],1),
        })
    return pd.DataFrame(rows).sort_values("期末資產（萬）",ascending=False)


def asset_comparison_figure(results):
    ordered=sorted(results,key=lambda k:results[k]["full"]["nav"])
    values=[results[k]["full"]["nav"]/1e4 for k in ordered]
    fig=go.Figure(go.Bar(x=values,y=[MODE_LABELS[k] for k in ordered],
                         orientation="h",marker_color=[MODE_COLORS[k] for k in ordered],
                         text=[f"{v:,.1f} 萬" for v in values],textposition="outside",
                         customdata=[[100*results[k]["full"]["cagr"],100*results[k]["full"]["mdd"]] for k in ordered],
                         hovertemplate="%{y}<br>期末資產 %{x:,.1f} 萬<br>年化 %{customdata[0]:.2f}%<br>MDD %{customdata[1]:.2f}%<extra></extra>"))
    fig.add_vline(x=INITIAL/1e4+60*MONTHLY/1e4,line=dict(color="#a7b5c5",dash="dot"),
                  annotation_text="投入本金 460 萬",annotation_position="top")
    fig.update_layout(template="plotly_dark",paper_bgcolor="#111820",plot_bgcolor="#111820",
                      height=90+37*len(ordered),margin=dict(l=10,r=25,t=38,b=45),
                      xaxis=dict(title="期末總資產（萬元）",range=[0,max(values)*1.18],showgrid=True),
                      yaxis=dict(automargin=True),showlegend=False,hovermode="closest")
    return fig


def tradeoff_figure(results):
    fig=go.Figure()
    groups=[("固定配置",[m for m in results if m in FIXED_ALLOCATIONS],"circle"),
            ("原研究",[m for m in results if m in DYNAMIC_LABELS],"circle-open"),
            ("擴大正二",[m for m in results if m.endswith("_wide")],"diamond")]
    for label,modes,symbol in groups:
        if not modes:continue
        fig.add_scatter(x=[-100*results[m]["full"]["mdd"] for m in modes],
                        y=[100*results[m]["full"]["cagr"] for m in modes],
                        text=[MODE_LABELS[m] for m in modes],
                        customdata=[results[m]["full"]["nav"]/1e4 for m in modes],
                        mode="markers",name=label,
                        marker=dict(size=15,symbol=symbol,color=[MODE_COLORS[m] for m in modes]),
                        hovertemplate="%{text}<br>MDD -%{x:.2f}%<br>年化 %{y:.2f}%<br>期末資產 %{customdata:,.1f} 萬<extra></extra>")
    fixed={m:v for m,v in results.items() if m in FIXED_ALLOCATIONS}
    if fixed:
        winner=max(fixed,key=lambda m:fixed[m]["full"]["calmar"])
        s=fixed[winner]["full"]
        fig.add_annotation(x=-100*s["mdd"],y=100*s["cagr"],
                           text=f"固定配置最高 Calmar<br>{MODE_LABELS[winner]}",showarrow=True,
                           arrowhead=2,ax=70,ay=-36,font=dict(color="#ead4a3"))
    fig.update_layout(template="plotly_dark",paper_bgcolor="#111820",plot_bgcolor="#111820",
                      height=400,margin=dict(l=55,r=40,t=35,b=60),hovermode="closest",
                      xaxis_title="最大回撤幅度 %（越左越小）",yaxis_title="年化報酬 %（越高越好）",
                      legend=dict(orientation="h",y=1.13))
    return fig


def render(show):
    st.subheader("五年存股策略研究｜正二配置比較")
    st.caption("2021/12/20－2026/12/18｜起始 100 萬、月存 6 萬、本金 460 萬｜台幣含息調整 ETF 行情。2021 年底–2024 訓練、2025–2026 沿用既有檢查期；參數未使用檢查期選擇，但此段已曾檢視，並非新獨立樣本外。")
    try:
        results=json.loads((STUDY/"results.json").read_text(encoding="utf-8"))
        curves={mode:pd.read_csv(STUDY/f"curve_{mode}.csv",index_col="Date",parse_dates=True) for mode in results}
    except (FileNotFoundError,ValueError):
        st.info("五年研究檔尚未上傳完成。");return
    expanded="full_wide" in results
    st.caption("固定配置：原型等分 0050／00662／00830，正二等分 00685L／00670L，短債 00865B。每週檢查偏離目標、限制再平衡頻率；實際持股會漂移。100% 正二沒有費半原型部位，因此市場曝險亦有差異。")
    best_fixed=max((m for m in results if m in FIXED_ALLOCATIONS),key=lambda m:results[m]["full"]["calmar"])
    best_nav=max(results,key=lambda m:results[m]["full"]["nav"])
    card=st.columns(3)
    card[0].metric("最高五年期末資產",f"{results[best_nav]['full']['nav']/1e4:,.1f} 萬")
    card[0].caption(MODE_LABELS[best_nav])
    card[1].metric("固定配置最高 Calmar",f"{results[best_fixed]['full']['calmar']:.3f}")
    card[1].caption(MODE_LABELS[best_fixed])
    card[2].metric("比較架構",f"{len(results)} 種")
    card[2].caption("432 組動態參數・7 個固定基準" if expanded else "歷史版本")
    st.markdown("#### 五年期末資產比較")
    show(asset_comparison_figure(results),mobile_height=90+39*len(results))
    st.markdown("#### 報酬與回撤取捨")
    st.dataframe(comparison_table(results),hide_index=True,use_container_width=True)
    with st.expander("查看報酬／回撤分布圖",expanded=True):
        show(tradeoff_figure(results),mobile_height=390)
    control=results["fixed_bal"]["test"]
    combined_mode="full_wide" if expanded else "full"
    combined=results[combined_mode]["test"]
    relative_return=100*(combined["cagr"]-control["cagr"])
    relative_drawdown=100*(combined["mdd"]-control["mdd"])
    if expanded:
        st.info(f"四指標擴大正二：五年資產 {results['full_wide']['full']['nav']/1e4:,.1f} 萬；"
                f"實際正二每日平均僅 {results['full_wide']['full']['lever_mean']:.2%}、"
                f"2025–2026 檢查期平均 {combined['lever_mean']:.2%}。"
                "只放寬低位訊號觸發時的正二比例，未增加觸發頻率或常態持有比例。")
    st.caption(f"四指標相較固定 70% 原型／30% 短債的檢查期年化差 {relative_return:+.2f} 個百分點，"
               f"最大回撤差 {relative_drawdown:+.2f} 個百分點（正值代表回撤較小）。"
               "四指標仍屬研究用途，尚未驗證可穩定改善存股選時。")
    st.markdown("#### 淨值、回撤與持倉")
    selected=st.selectbox("查看策略持倉",list(results),format_func=MODE_LABELS.get,
                          index=list(results).index(combined_mode),key="stock_research_selected")
    r=results[selected]
    metrics=st.columns(4)
    metrics[0].metric("五年年化",f"{r['full']['cagr']:.2%}")
    metrics[1].metric("五年最大回撤",f"{r['full']['mdd']:.2%}")
    metrics[2].metric("五年期末資產",f"{r['full']['nav']/1e4:,.1f} 萬")
    metrics[3].metric("正二最高實際占比",f"{r['full'].get('lever_peak',0):.2%}")
    default=[m for m in ("fixed","fixed_bal","fixed_growth","fixed_aggressive","fixed_2x",combined_mode) if m in results]
    visible=st.multiselect("比較曲線（可增減策略）",list(results),default=default,format_func=MODE_LABELS.get,key="stock_research_compare")
    visible=list(dict.fromkeys([*visible,selected]))
    st.caption("移動游標比對同日資產、回撤與配置；點擊固定延伸線，再點同一位置或雙擊解除。")
    show(research_figure({m:curves[m] for m in visible},selected),mobile_height=740)
    if selected in FIXED_ALLOCATIONS:
        original,lever,bond=FIXED_ALLOCATIONS[selected]
        st.write(f"固定目標：原型 {original:.0%}、正二 {lever:.0%}、短債 {bond:.0%}。")
    else:
        p=r["params"]
        st.write(f"訓練選出參數：核心股票 {p['core']:.0%}、低位 S ≤ {p['low']}、高位 S ≥ {p['high']}、防禦調整 {p['defensive']:.0%}、低位轉穩時正二占單市場股票 {p['lever']:.0%}。")
        st.caption("正二只在台股與 NASDAQ 的低位轉穩條件出現時配置；未提供費半正二，理論全組合上限為單市場比例 × 2/3。實際部位受交易條件及價格漂移影響。")
    if (STUDY/"leverage_sensitivity.csv").exists():
        with st.expander("正二配置敏感度｜0%～100%"):
            d=pd.read_csv(STUDY/"leverage_sensitivity.csv")
            family=st.selectbox("訊號架構",list(DYNAMIC_LABELS),format_func=DYNAMIC_LABELS.get,index=2,
                                key="stock_research_sensitivity")
            d=d.loc[d["mode"].eq(family)].sort_values("lever")
            t=pd.DataFrame({
                "條件式正二／單市場":d.lever.map("{:.0%}".format),
                "全組合實際日均正二":d.full_lever_mean.map("{:.2%}".format),
                "全組合實際最高正二":d.full_lever_peak.map("{:.2%}".format),
                "五年期末資產（萬）":(d.full_nav/1e4).round(1),"五年年化":d.full_cagr.map("{:.2%}".format),
                "五年 MDD":d.full_mdd.map("{:.2%}".format),"訓練 Calmar":d.train_calmar.round(3),
                "檢查期年化":d.test_cagr.map("{:.2%}".format),"檢查期正二日均":d.test_lever_mean.map("{:.2%}".format),
            })
            st.dataframe(t,hide_index=True,use_container_width=True)
            st.caption("每個正二比例分別用訓練期選擇其餘參數，不以檢查期績效重新最佳化；並非只改單一參數的因果對照。")
            st.download_button("下載全部正二敏感度資料",(STUDY/"leverage_sensitivity.csv").read_bytes(),file_name="leverage_sensitivity.csv",mime="text/csv")
    with st.expander("訓練期間報酬／回撤取捨"):
        trials=pd.read_csv(STUDY/"training_trials.csv")
        f=go.Figure()
        for mode,label in MODE_LABELS.items():
            group=trials.loc[trials["mode"].eq(mode)]
            if group.empty:continue
            f.add_scatter(x=-100*group.mdd,y=100*group.cagr,mode="markers",name=label,
                          marker=dict(size=7,opacity=.62,color=MODE_COLORS[mode]))
        for mode,v in results.items():
            f.add_scatter(x=[-100*v["train"]["mdd"]],y=[100*v["train"]["cagr"]],
                          name=f"{MODE_LABELS[mode]} 選定",mode="markers",
                          marker=dict(symbol="diamond",size=13,color=MODE_COLORS[mode]))
        f.update_layout(template="plotly_dark",height=420,
                        xaxis_title="最大回撤絕對值 %（越小越好）",yaxis_title="年化報酬 %（越高越好）")
        show(f,mobile_height=420)
        st.caption("菱形標出各架構於訓練期選出的 Calmar 最佳參數及固定基準；其餘為探索過的參數。")
    st.caption("每週收盤資訊只在後續台股交易日開盤執行；輪動至少間隔 28 天、配置偏移 5 個百分點才調整。買入成本 0.15%，賣出 0.25%（統一假設含交易稅）。0050、00685L、00662 分割停牌期間暫停交易；00662 分割尺度已修復。無借貸，月存獨立於輪動次數。最大回撤及年化以扣除入金的時間加權淨值計算。")
    st.caption("歷史新聞為 Google News 回溯抽樣，並非當時已完整保存的即時新聞；比較屬回顧性研究。正二追求單日倍數報酬，長期路徑依賴，可能大幅回撤。歷史績效並不代表未來。")
    st.download_button("下載全部模型比較",comparison_table(results).to_csv(index=False).encode("utf-8-sig"),
                       file_name="research_comparison.csv",mime="text/csv")
    st.download_button("下載所選策略每日績效",curves[selected].to_csv().encode("utf-8-sig"),
                       file_name=f"research_{selected}.csv",mime="text/csv")

    # Independent research section; old deployments without the new files still work.
    if (ROOT/"dynamic_research"/"results.json").exists():
        from nrs_dynamic_study import render_dynamic
        render_dynamic(show)



if __name__ == "__main__":
    print(json.dumps(optimize(),ensure_ascii=False,indent=2))
