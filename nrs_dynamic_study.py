"""Research only: predeclared six-state portfolio allocation and three controls.
Run from the project root: python nrs_dynamic_study.py
Uses the exact prior five-year input snapshot and simulator, no orders.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import exchange_calendars as xc
from nrs_stock_research import (
    inputs, simulate, stats, weights, Params, ASSETS, MARKET_CODES, STUDY, MARKETS, TRAIN_END,
    INITIAL, MONTHLY
)
ROOT=Path(__file__).resolve().parent
OUT=ROOT/"dynamic_research"

# Group targets: original / leveraged / short bond.
# Six states were proposed BEFORE running the research.
STATE_TARGETS={
    "high_stall":(.4,.1,.5),
    "high":(.4,.3,.3),
    "middle":(.4,.4,.2),
    "low_unconfirmed":(.4,.2,.4),
    "low_shrink":(.4,.5,.1),
    "low_cold":(.3,.6,.1),
}
STATE_NAMES={
    "high_stall":"高檔・新聞偏熱卻漲不動",
    "high":"高檔・未確認滯漲",
    "middle":"正常位階（含價格缺值的基準退回）",
    "low_unconfirmed":"低檔・尚未確認止跌",
    "low_shrink":"低檔・縮量守底",
    "low_cold":"低檔・新聞偏冷且守底",
}
MODES={
    "six_state":"六狀態原案",
    "no_news":"六狀態・移除新聞",
    "retain_trend":"高檔趨勢留倉",
    "half_tilt":"訊號調整減半",
}
CONTROLS=["fixed","fixed_bal","fixed_conservative","fixed_balanced","fixed_growth",
          "fixed_aggressive","fixed_2x","price_wide","volume_wide","full_wide"]

def with_price_confirmation(indicators, signals):
    """Use completed weekly low/close; align by exchange close BEFORE TW open."""
    s=signals.copy()
    local_open=xc.get_calendar("XTAI").schedule.open.reindex(s.index)
    if local_open.isna().any(): raise ValueError("No decision calendar")
    for code in MARKET_CODES:
        w=indicators[code][0]
        f=w[["available","Low","Close"]].copy()
        f["prior_low"]=w.Low.shift()
        f["prior_close"]=w.Close.shift()
        f["held_low"]=((f.Low>=f.prior_low)&(f.Close>=f.prior_close)).where(
            f[["Low","Close","prior_low","prior_close"]].notna().all(axis=1))
        f=f.loc[f.available.notna()].sort_values("available")
        aligned=pd.merge_asof(pd.DataFrame({"decision_open":local_open.array}),
                              f,left_on="decision_open",right_on="available",direction="backward",
                              allow_exact_matches=False,tolerance=pd.Timedelta(days=12))
        assert (aligned.available.dropna()<aligned.loc[aligned.available.notna(),"decision_open"]).all()
        s[code+"_held_low"]=aligned.held_low.to_numpy()
        s[code+"_observed_close"]=aligned.available.to_numpy()
        s[code+"_decision_open"]=local_open.array
    return s

def classify(s, market, use_news=True):
    f=s[[f"{market}_{col}" for col in ("price_s","volume_s","delta_ratio","speed","ret","news","score_change","held_low")]].copy()
    f.columns=["p","v","delta","speed","ret","news","change","held"]
    high=f.p.ge(1.)
    low=f.p.le(-1.)
    volume_ok=f[["v","delta","speed"]].notna().all(axis=1)
    # A shorter holiday week cannot alone establish shrinking/expanding volume.
    shrinking=volume_ok & f.delta.lt(0) & f.speed.lt(0) & f.v.le(.5)
    selling=volume_ok & f.delta.gt(0) & f.speed.gt(0) & f.v.ge(.5) & f.ret.lt(0)
    held=f.held.eq(True)&f.ret.ge(0)
    cold=f.news.le(-5) & f.news.notna()
    hot=f.news.ge(5) & f.news.notna()
    stall=f.ret.le(.005)&f.change.le(0)
    state=pd.Series("middle",index=s.index,dtype=object)
    state.loc[high]="high"
    state.loc[low]="low_unconfirmed"
    state.loc[low & shrinking & held]="low_shrink"
    if use_news:
        state.loc[high & hot & stall]="high_stall"
        state.loc[low & cold & volume_ok & held & ~selling]="low_cold"
    return state

def decision(s,mode):
    assert mode in MODES
    states=pd.DataFrame({code:classify(s,code,mode!="no_news") for code in MARKET_CODES},index=s.index)
    daily=[]
    mapping=STATE_TARGETS.copy()
    # PREDECLARED controls: no search on the existing test period.
    if mode=="retain_trend":
        mapping["high"]=STATE_TARGETS["middle"]
    if mode=="half_tilt":
        mapping={state:tuple((np.array(w)+np.array(STATE_TARGETS["middle"]))/2)
                 for state,w in mapping.items()}
    for code in MARKET_CODES:
        daily.append(np.array([mapping[state] for state in states[code]]))
    groups=np.mean(daily,axis=0)
    a=np.zeros((len(s),len(ASSETS)))
    a[:,[0,2,4]]=groups[:,0,None]/3
    a[:,[1,3]]=groups[:,1,None]/2
    a[:,-1]=groups[:,2]
    desired=pd.DataFrame(a,index=s.index,columns=ASSETS)
    assert np.allclose(desired.sum(axis=1),1) and desired.ge(0).all().all()
    states[["original","lever","bond"]]=groups
    return desired,states

def daily_risk(d):
    unit=d.unit
    running=unit.cummax().clip(lower=1)
    draw=unit/running-1
    trough=draw.idxmin()
    peak=unit.loc[:trough].idxmax()
    after=unit.loc[trough:]
    recovered=after[after>=running.loc[trough]]
    rets=unit.pct_change().dropna()
    return {"mdd_peak":str(peak.date()),"mdd_trough":str(trough.date()),
            "mdd_recovery":str(recovered.index[0].date()) if len(recovered) else None,
            "annual_vol":float(rets.std()*np.sqrt(252)),
            "worst_day":float(rets.min()),
            "lever_min":float((d["00685L"]+d["00670L"]).min()),
            "stock_mean":float(1-d["00865B"].mean()),
            "total_turnover_cost":float(d.cost.sum())}

def year_returns(d):
    result={}
    prev=1.
    for year,g in d.groupby(d.index.year):
        result[str(year)]=float(g.unit.iloc[-1]/prev-1)
        prev=g.unit.iloc[-1]
    return result

def run():
    OUT.mkdir(exist_ok=True)
    ind,op,cl,s=inputs()
    s=with_price_confirmation(ind,s)
    s.to_csv(OUT/"signals.csv",index_label="Date")
    results={}
    prior=json.loads((STUDY/"results.json").read_text(encoding="utf-8"))
    benchmark_labels={
        "fixed":"100% 原型","fixed_bal":"70% 原型＋30% 短債",
        "fixed_conservative":"70／10／20","fixed_balanced":"50／30／20",
        "fixed_growth":"40／40／20","fixed_aggressive":"20／60／20",
        "fixed_2x":"100% 正二","price_wide":"既有價格 S",
        "volume_wide":"既有價格＋量能＋量差","full_wide":"既有四指標擴大正二"
    }
    for mode in CONTROLS+list(MODES):
        if mode in CONTROLS:
            d=pd.read_csv(STUDY/f"curve_{mode}.csv",index_col="Date",parse_dates=True)
            assert d.index.equals(op.index)
            # Verify baseline metrics against previous saved results.
            q=stats(d)
            assert abs(q["nav"]-prior[mode]["full"]["nav"])<.02
            assert abs(q["mdd"]-prior[mode]["full"]["mdd"])<1e-8
            label=benchmark_labels[mode]
        else:
            w,state=decision(s,mode)
            d=simulate(op,cl,w)
            w.to_csv(OUT/f"target_{mode}.csv",index_label="Date")
            state.to_csv(OUT/f"states_{mode}.csv",index_label="Date")
            d.to_csv(OUT/f"curve_{mode}.csv",index_label="Date")
            label=MODES[mode]
        results[mode]={"name":label,"full":stats(d),
                       "early":stats(d.loc[:TRAIN_END]),
                       "check":stats(d,pd.Timestamp("2025-01-01")),
                       "risk":daily_risk(d),"annual":year_returns(d)}
    (OUT/"results.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
    flat=[]
    for mode,r in results.items():
        flat.append({"model":mode,"name":r["name"],**r["full"],**r["risk"],
                     **{f"2021_24_{k}":v for k,v in r["early"].items()},
                     **{f"2025_26_{k}":v for k,v in r["check"].items()},
                     **{f"year_{k}":v for k,v in r["annual"].items()}})
    pd.DataFrame(flat).to_csv(OUT/"comparison.csv",index=False,encoding="utf-8-sig")
    return results

def load_curve(mode):
    path=(OUT if mode in MODES else STUDY)/f"curve_{mode}.csv"
    return pd.read_csv(path,index_col="Date",parse_dates=True)


def dynamic_figure(results,selected="six_state"):
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    from nrs_charts import sync_crosshair
    colors={"fixed":"#98adc8","fixed_bal":"#82c5af","fixed_growth":"#e3bc7d","fixed_2x":"#b07b78",
            "full_wide":"#8192ab",selected:"#bca5ff"}
    modes=["fixed","fixed_bal","fixed_growth","fixed_2x","full_wide",selected]
    f=make_subplots(rows=3,cols=1,shared_xaxes=True,vertical_spacing=.065,
                    row_heights=[.42,.28,.30],subplot_titles=("資產成長（含月存）","時間加權最大回撤曲線","所選動態策略實際配置"))
    for m in modes:
        d=load_curve(m)
        for row,y in [(1,d.nav/1e4),(2,d.drawdown*100)]:
            f.add_scatter(x=d.index,y=y,name=results[m]["name"],legendgroup=m,showlegend=row==1,
                          line=dict(color=colors[m],width=2.7 if m==selected else 1.4),
                          hovertemplate="%{y:.1f}"+(" 萬" if row==1 else "%")+"<extra>%{fullData.name}</extra>",row=row,col=1)
    d=load_curve(selected)
    group={"原型":d[["0050","00662","00830"]].sum(axis=1),
           "正二":d[["00685L","00670L"]].sum(axis=1),"短債":d["00865B"]}
    for (name,v),color in zip(group.items(),["#78acd7","#bba5f0","#85c3b3"]):
        f.add_scatter(x=d.index,y=v*100,name=name,stackgroup="group",mode="lines",line=dict(width=.5,color=color),
                      fillcolor=color,hovertemplate="%{y:.1f}%<extra>%{fullData.name}</extra>",row=3,col=1)
    f.update_yaxes(title="萬元",row=1,col=1)
    f.update_yaxes(title="回撤 %",row=2,col=1)
    f.update_yaxes(title="占比 %",range=[0,100],row=3,col=1)
    f.update_layout(height=850,template="plotly_dark",plot_bgcolor="#111820",paper_bgcolor="#111820",
                    margin=dict(l=55,r=20,t=55,b=95),legend=dict(orientation="h",y=-.07))
    return sync_crosshair(f)


def display_table(results):
    order=["fixed","fixed_bal","fixed_conservative","fixed_balanced","fixed_growth","fixed_aggressive",
           "fixed_2x","price_wide","volume_wide","full_wide",*MODES]
    return pd.DataFrame([{"模型":results[m]["name"],"期末資產 (萬)":round(results[m]["full"]["nav"]/1e4,1),
                          "五年年化":f"{results[m]['full']['cagr']:.2%}",
                          "最大回撤":f"{results[m]['full']['mdd']:.2%}",
                          "Calmar":round(results[m]["full"]["calmar"],3),
                          "實際日均正二":f"{results[m]['full']['lever_mean']:.2%}",
                          "輪動/年":round(results[m]["full"]["rotation_per_year"],1),
                          "2025–26 年化":f"{results[m]['check']['cagr']:.2%}"} for m in order])


def render_dynamic(show):
    import streamlit as st
    if not (OUT/"results.json").is_file():
        return
    import plotly.graph_objects as go
    st.divider()
    st.subheader("動態正二配置｜六狀態研究")
    st.caption("修正 00662 1 拆 5 的混合價格尺度；0050、00685L、00662 分割停牌期間全面禁交易。以下使用同一五年資料，不影響正式策略。")
    results=json.loads((OUT/"results.json").read_text(encoding="utf-8"))
    table=display_table(results)
    st.dataframe(table,hide_index=True,use_container_width=True)
    st.info("六狀態原案與三種對照均未超越固定 40／40／20 的五年年化與期末資產。減半調整在新模型中表現較佳，仍屬回顧性研究。")
    selected=st.selectbox("查看動態配置曲線",list(MODES),format_func=MODES.get,key="nrs_six_state_model")
    r=results[selected]["full"]
    cols=st.columns(4)
    cols[0].metric("期末資產",f"{r['nav']/1e4:,.1f} 萬")
    cols[1].metric("年化報酬",f"{r['cagr']:.2%}")
    cols[2].metric("最大回撤",f"{r['mdd']:.2%}")
    cols[3].metric("日均正二",f"{r['lever_mean']:.2%}")
    show(dynamic_figure(results,selected),mobile_height=760)
    modes=["fixed","fixed_bal","fixed_growth","fixed_2x",*MODES]
    year=pd.DataFrame({"策略":[results[m]["name"] for m in modes],
          **{str(y):[f"{results[m]['annual'][str(y)]:.2%}" for m in modes] for y in range(2022,2027)}})
    st.markdown("#### 分年報酬（時間加權）")
    st.dataframe(year,hide_index=True,use_container_width=True)
    st.caption("2026 截至 12/18。2025–2026 已被過去研究檢視，不能視為獨立樣本外。歷史新聞為回溯抽樣，不能證明即時選時能力。")
    with st.expander("六狀態配置與實際訊號"):
        state=pd.read_csv(OUT/f"states_{selected}.csv",index_col="Date",parse_dates=True)
        counts=state[list(MARKET_CODES)].stack().value_counts()
        st.dataframe(pd.DataFrame([{"狀態":STATE_NAMES[k],"三市場週觀察數":int(counts.get(k,0)),
                                     "比例":f"{counts.get(k,0)/counts.sum():.1%}",
                                     "原案目標 原型／正二／短債":"／".join(f"{x:.0%}" for x in w)}
                                    for k,w in STATE_TARGETS.items()]),hide_index=True,use_container_width=True)
        latest=state.iloc[-1]
        st.write(f"最近可用決策日：{state.index[-1]:%Y/%m/%d}")
        for code in MARKET_CODES:
            st.write(f"{code}｜{STATE_NAMES[latest[code]]}")
        st.write("三市場平均目標："+"／".join(f"{latest[c]:.1%}" for c in ["original","lever","bond"]))
        st.caption("三市場先獨立分狀態，再等權平均類別配置，原型分配至 0050、00662、00830，正二至 00685L、00670L。缺新聞不發出新聞背離；低位未確認止跌留在防禦狀態。")
    st.download_button("下載動態正二研究比較（CSV）",(OUT/"comparison.csv").read_bytes(),
                       file_name="nrs_dynamic_leverage_comparison.csv",mime="text/csv",key="nrs_dyn_download")


if __name__=="__main__":
    results=run()
    for mode,r in results.items():
        print(f"{mode:<25} CAGR {r['full']['cagr']:7.2%} MDD {r['full']['mdd']:7.2%} "
              f"NAV {r['full']['nav']/1e4:8.1f} 萬 Calmar {r['full']['calmar']:.3f} "
              f"2025–26 CAGR {r['check']['cagr']:7.2%} avg L {r['full']['lever_mean']:6.2%}")
