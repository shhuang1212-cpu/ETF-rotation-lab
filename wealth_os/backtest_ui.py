"""Read-only strategy lab Streamlit page; results never change the household ledger."""
from datetime import date,timedelta
import csv,io,json,hashlib
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from . import backtest as bt,rotation as rot
from .cashflow_ui import chart,table
from .committee import policy_evidence_hash

TITLE="策略研究與量化回測實驗室"

def pct(v):return "待確認" if v is None else f"{float(v)*100:.2f}%"
def score(v):return "待確認" if v is None else f"{float(v):.3f}"
def money(v):return "待確認" if v is None else f"NT$ {float(v):,.0f}"

def _comparison_rows(series):
    return [{"方案":name,"CAGR":pct(z["metrics"]["cagr"]),"MDD":pct(z["metrics"]["mdd"]),
             "Sharpe":score(z["metrics"]["sharpe"]),"Calmar":score(z["metrics"]["calmar"]),
             "年化輪動換手":pct(z["metrics"]["turnover"]),"累計摩擦成本":money(z["costs"]),
             "期末總資產":money(z["records"][-1]["nav"]),"交易明細":len(z["trades"])} for name,z in series]

def _csv(rows):
    if not rows:return b""
    out=io.StringIO();w=csv.DictWriter(out,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    return out.getvalue().encode("utf-8-sig")

def backtest_page(m,today,metrics):
    st.title(TITLE)
    st.caption("Phase 2.8｜策略對決・完整週月 S-Score・次交易日執行・樣本外驗證・參數敏感度")
    st.warning("獨立研究沙盒。所有示範行情均為虛構，非歷史真實績效；只允許公開行情CSV，不上傳個人帳戶或交易資料。不交易、不修改實盤。")
    mode=st.radio("行情與策略來源",["虛構多空週期＋四檔示範","公開行情CSV＋既有研究策略快照"],horizontal=True,key="bt_source")
    fictional=mode.startswith("虛構")
    p=rot.demo_policy() if fictional else rot.rotation_state(m)["policy"]
    if not p["pool"]:
        st.info("請先在「每月存股與 ETF 輪動」建立帳本研究策略池；此頁不會替你設定或覆蓋正式策略。");return
    with st.expander("行情來源、權息與共同交易日",expanded=not fictional):
        st.caption("格式 date,symbol,close,adj_close,volume,source；同市場、同幣別TWD、共同期間每個標的交易日須一致，不能以零或前值補缺。adj_close 為同一來源還原權息及分割的總報酬價格。")
        data=bt.demo_csv(today) if fictional else None
        f=None
        if not fictional:
            f=st.file_uploader("匯入公開日線行情CSV",type=["csv"],key="bt_csv")
            if f:data=f.getvalue()
        else:st.download_button("下載虛構資料CSV",data,"backtest_demo_market.csv","text/csv",key="bt_template")
        if not data:st.info("尚未提供公開行情CSV；可先切換虛構沙盒。");return
        if len(data)>8_000_000:st.error("CSV 超過8MB限制");return
        verified=False if fictional else st.checkbox("已核對來源、共同交易日、全區間權息分割、TWD幣別，且資料不含個資",key="bt_confirm_"+hashlib.sha256(data).hexdigest()[:12])
        try:
            rows=rot.parse_market_csv(data)
            if max(x["date"] for x in rows)>=today:raise ValueError("僅允許今日之前的已完成日線")
            sy=sorted({x["symbol"] for x in rows})
            benchmark="MOCK1" if fictional else st.selectbox("買入持有基準",sy,index=sy.index("0050") if "0050" in sy else 0,key="bt_bench")
            market=bt.prepare(rows,p,benchmark)
        except (ValueError,TypeError,ArithmeticError,KeyError,UnicodeError,csv.Error) as ex:st.error("行情驗證失敗："+str(ex));return
        # Mock labels or explicit fictional source cannot become a real research pass.
        fictional=fictional or any(x["symbol"].startswith("MOCK") or "虛構" in x["source"] for x in rows)
        st.caption(f"共同歷史 {market['first']} ～ {market['last']}｜{len(market['dates']):,} 交易日｜資料指紋 {market['data_hash'][:12]}｜"+("虛構" if fictional else "人工核對，未獨立驗證"))
    with st.expander("基礎策略池（唯讀複本）"):
        table([{"標的":x["symbol"],"角色":x["role"],"目標%":x["target"],"底倉%":x["floor"],"正二原型":x["reference"]} for x in p["pool"]])
        st.caption(f"沿用 Phase 2.1 {p['method']}：週{p['week_weight']}%／月{p['month_weight']}%；雙週四錨點 {p['anchor']}，每年輪動上限 {p['max_rotation_sessions']} 組。原策略及家庭帳本保持不變。")
    h=st.columns(3)
    first=date.fromisoformat(market["first"]);last=date.fromisoformat(market["last"])
    # 20 complete monthly periods; BIAS uses 20-period MA plus a multi-year bias window.
    warm_months=21 if p["method"]=="PRICE" else 20+12*int(p["bias_years"])+1
    wi=first.year*12+first.month-1+warm_months
    warm=date(wi//12,wi%12+1,1)
    if warm>=last:st.warning("共同歷史不夠預熱週月指標，請補充更長資料。");return
    with h[0]:
        horizon=st.selectbox("資料區間",["近5年","近10年","全部可回測期間","自訂"],key="bt_horizon")
    try:
        default_start=last.replace(year=last.year-(10 if horizon=="近10年" else 5))
    except ValueError:default_start=last.replace(year=last.year-(10 if horizon=="近10年" else 5),day=28)
    default_start=warm if horizon=="全部可回測期間" else max(warm,default_start)
    if horizon=="自訂":
        with h[1]:start=st.date_input("回測起日",default_start,min_value=warm,max_value=last,key="bt_start_"+market["data_hash"][:8]).isoformat()
        with h[2]:end=st.date_input("回測迄日",last,min_value=warm,max_value=last,key="bt_end_"+market["data_hash"][:8]).isoformat()
    else:
        start=default_start.isoformat();end=last.isoformat()
        with h[1]:st.caption("實際起日 "+start)
        with h[2]:st.caption("實際迄日 "+end)
    with st.expander("研究資金與交易摩擦",expanded=False):
        cols=st.columns(3)
        with cols[0]:capital=st.number_input("初始研究本金",1000.,1e10,1000000.,step=100000.,key="bt_capital")
        with cols[1]:monthly=st.number_input("每月同額新增資金",0.,1e8,20000.,step=5000.,key="bt_monthly")
        with cols[2]:rf=st.number_input("無風險年化參考 (%)",0.,20.,1.5,step=.1,key="bt_rf")
        cols=st.columns(3)
        with cols[0]:fee=st.number_input("單邊手續費假設 (%)",0.,5.,float(p["fee_pct"]),step=.01,format="%.3f",key="bt_fee")
        with cols[1]:tax=st.number_input("賣出稅費假設 (%)",0.,5.,float(p["sell_tax_pct"]),step=.01,format="%.3f",key="bt_tax")
        with cols[2]:slip=st.number_input("單邊滑價假設 (%)",0.,5.,.05,step=.01,format="%.3f",key="bt_slip")
        st.caption("摩擦費率為使用者統一假設，不代表所有ETF法定稅率。基準與候選同本金、同每月外部流量、同費稅滑價；現金假設零息。")
    base=dict(p,fee_pct=str(fee),sell_tax_pct=str(tax))
    st.subheader("候選研究參數")
    cols=st.columns(3)
    with cols[0]:threshold=st.slider("對稱進出門檻 (σ)",.2,4.,min(4.,max(.2,float(p["hot"]))),step=.1,key="bt_threshold")
    with cols[1]:step=st.slider("單期單檔步長上限 (%)",.1,20.,max(.1,float(p["step_pct"])),step=.1,key="bt_step")
    core=[x for x in p["pool"] if x["role"]=="CORE"]
    max_floor=min([float(x["target"]) for x in core] or [0.])
    with cols[2]:
        floor=st.number_input("核心底倉下限 (%)",0.,max_floor if max_floor>0 else 1.,min([float(x["floor"]) for x in core] or [0.]),step=1.,disabled=not core or max_floor==0,key="bt_floor_"+rot.policy_hash(p)[:8])
    st.caption("候選採 ±門檻，深跌為 −門檻−1σ；核心底倉同值，其他設定維持基礎策略。滑桿變更後須重新跑訓練；不自動偷看樣本外。")
    try:
        candidate=bt.params(base,threshold,step,floor if core else None)
        a,b,k=bt.window(market,candidate,start,end)
    except (ValueError,TypeError,ArithmeticError) as ex:st.warning("參數／歷史待核對："+str(ex));return
    signature=bt.hash_obj(dict(version=bt.VERSION,data=market["data_hash"],base=base,candidate=candidate,a=a,b=b,k=k,capital=capital,monthly=monthly,slip=slip,rf=rf,verified=verified,fictional=fictional))
    st.caption(f"樣本內 {market['dates'][a]} ～ {market['dates'][k]}（{k-a+1}日）；封存樣本外 {market['dates'][k+1]} ～ {market['dates'][b]}（{b-k}日）。固定時間順序70/30，非隨機切分。")
    st.button("套用至實盤策略（封測鎖定）",disabled=True,key="bt_prod_lock")
    st.caption("正式發布尚未啟用：須未受污染的真實 OOS、完整風控、成交交割及版本稽核。即使研究綠燈也不會寫入實盤。")
    run_button=st.button("執行樣本內回測與參數熱圖",type="primary",key="bt_train")
    state=st.session_state.get("bt_lab")
    if run_button or (state is None and fictional):
        try:
            grid=bt.train_grid(market,candidate,a,k,capital,monthly,slip,rf)
            series=[("原策略",bt.run(market,base,a,k,bt.signals(market,base,a,k),capital,monthly,slip,rf)),
                    ("候選策略",bt.run(market,candidate,a,k,bt.signals(market,candidate,a,k),capital,monthly,slip,rf)),
                    ("買入持有 "+benchmark,bt.run(market,base,a,k,{},capital,monthly,slip,rf,True))]
            state=dict(signature=signature,grid=grid,series=series,result=None)
            st.session_state["bt_lab"]=state
        except (ValueError,TypeError,ArithmeticError,KeyError) as ex:st.error("樣本內回測失敗："+str(ex));return
    if not state or state["signature"]!=signature:
        st.info("參數／資料尚未試算或已變更。請執行樣本內回測。舊結果不混用。");return
    grid=state["grid"];series=state["series"]
    if state["result"] is None:
        if st.button("凍結候選設定並揭露 OOS（研究用）",key="bt_oos",type="primary"):
            history=st.session_state.get("bt_oos_history",[])
            lo,hi=market["dates"][k+1],market["dates"][b]
            # Any overlapping previous OOS reveal is conservatively considered reused;
            # same-session registry only, no claim of independent OOS across sessions.
            reused=any(x["begin"]<=hi and x["end"]>=lo and x["signature"]!=signature for x in history)
            try:
                result=bt.compare(market,base,candidate,a,b,k,capital,monthly,slip,rf,grid,verified,fictional,reused)
                if not any(x["signature"]==signature for x in history):history.append(dict(begin=lo,end=hi,signature=signature))
                st.session_state["bt_oos_history"]=history[-200:]
                state["result"]=result
                st.session_state["bt_lab"]=state
                if mode=="公開行情CSV＋既有研究策略快照":
                    st.session_state["committee_research_evidence"]=dict(policy_hash=policy_evidence_hash(candidate),
                        ledger_hash=rot.ledger_hash(m),authoritative_source=True,as_of=today,signature=signature,dataset_hash=market["data_hash"],
                        research_pass=result["gate"]["status"].startswith("綠燈"),verified=verified,fictional=fictional)
            except (ValueError,TypeError,ArithmeticError,KeyError) as ex:st.error("樣本外試算失敗："+str(ex))
    result=state["result"]
    if result:
        series=[("原策略",result["original"]),("候選策略",result["variant"]),("買入持有 "+benchmark,result["benchmark"])]
        label="完整區間（含已揭露 OOS）"
        st.info(result["gate"]["status"]+"｜本版僅研究，實盤發布鎖定")
    else:label="僅樣本內（OOS 尚封存）"
    z=series[1][1]["metrics"];bm=series[2][1]["metrics"]
    metrics([("候選 CAGR",pct(z["cagr"])),("最大回檔 MDD",pct(z["mdd"])),("Sharpe／Calmar",score(z["sharpe"])+"／"+score(z["calmar"])),("OOS 驗證",result["gate"]["status"] if result else "尚未揭露")])
    st.caption(label+"｜相對基準 CAGR "+pct(z["cagr"]-bm["cagr"])+"；MDD 改善 "+pct(bm["mdd"]-z["mdd"])+"（百分點差）")
    tabs=st.tabs(["策略對決與回檔","參數敏感度與滾動檢驗","OOS 與研究審查","交易明細與匯出"])
    with tabs[0]:
        log=st.radio("淨值座標",["線性","對數"],horizontal=True,key="bt_scale")=="對數"
        colors=["#aebccd","#77c7db","#d2ad72"]
        fig=go.Figure()
        for (name,zr),color in zip(series,colors):
            fig.add_scatter(x=[x["date"] for x in zr["records"]],y=[x["index"] for x in zr["records"]],name=name,line=dict(color=color))
        fig.update_yaxes(type="log" if log else "linear",title="TWR 淨值（初始1）")
        fig.update_xaxes(rangeslider=dict(visible=True))
        if result:fig.add_vline(x=market["dates"][k],line_dash="dash",line_color="#aaa")
        chart(fig,420)
        fig=go.Figure()
        for (name,zr),color in zip(series,colors):
            fig.add_scatter(x=[x["date"] for x in zr["records"]],y=zr["metrics"]["drawdown"],name=name,line=dict(color=color),fill="tozeroy" if name=="候選策略" else None)
        fig.update_yaxes(tickformat=".0%",title="回檔水下幅度")
        if result:fig.add_vline(x=market["dates"][k],line_dash="dash",line_color="#aaa")
        chart(fig,260)
        st.caption("圖表可框選放大；以時間加權淨值排除存入本金造成的假績效，第一天納入建倉成本。")
        table(_comparison_rows(series))
        fig=go.Figure()
        for (name,zr),color in zip(series,colors):
            yr=bt.annual(zr);fig.add_bar(x=list(yr),y=list(yr.values()),name=name,marker_color=color)
        fig.update_layout(barmode="group");fig.update_yaxes(tickformat=".0%")
        chart(fig,300)
        st.caption("逐年時間加權報酬；首末年份可能為不完整年度。")
    with tabs[1]:
        st.subheader("樣本內 Sharpe 參數熱圖（OOS 不參與）")
        grid_dict={(x["threshold"],x["step"]):x["sharpe"] for x in grid["rows"]}
        mat=[[grid_dict[(x,y)] for x in grid["x"]] for y in grid["y"]]
        fig=go.Figure(go.Heatmap(x=grid["x"],y=grid["y"],z=mat,colorscale="Cividis",colorbar=dict(title="Sharpe"),hovertemplate="門檻 %{x}σ<br>步長 %{y}%<br>Sharpe %{z:.3f}<extra></extra>"))
        fig.add_scatter(x=[threshold],y=[step],mode="markers",marker=dict(symbol="x",size=16,color="white"),name="鎖定候選")
        fig.update_xaxes(title="對稱 Z 門檻 (σ)");fig.update_yaxes(title="單期步長 (%)")
        chart(fig,420)
        metrics([("附近格點 Sharpe 標準差",score(grid["nearby_std"])),("候選至鄰域最差降幅",score(grid["max_drop"])),("參數高原","符合門檻" if grid["plateau"] else "待驗證")])
        st.caption("局部9格，標準差≤0.15、最差降幅≤0.25且不在邊緣才標記高原；固定參數網格並非統計顯著性證明。")
        table([{"門檻σ":x["threshold"],"步長%":x["step"],"Sharpe":score(x["sharpe"]),"CAGR":pct(x["cagr"]),"MDD":pct(x["mdd"])} for x in grid["rows"]])
        fig=go.Figure()
        for (name,zr),color in zip(series,colors):
            fig.add_scatter(x=[x["date"] for x in zr["records"]],y=bt.rolling_sharpe(zr["records"],rf),name=name,line=dict(color=color))
        fig.update_yaxes(title="252交易日滾動 Sharpe");chart(fig,300)
    with tabs[2]:
        st.subheader("研究審查｜規則式 Red Team")
        if not result:st.info("樣本外結果尚未揭露。請先凍結候選；不要依 OOS 反覆調整。")
        else:
            z=result["gate"]
            table([{"範圍":n,"Sharpe":score(q["sharpe"]),"CAGR":pct(q["cagr"]),"MDD":pct(q["mdd"]),"年化輪動換手率":pct(q["turnover"])} for n,q in (("候選 IS",result["is_m"]),("候選 OOS",result["oos"]),("基準 OOS",result["bench_oos"]))])
            metrics([("OOS Sharpe 衰減率",pct(z["decay"])),("OOS 研究判定",z["status"])])
            for reason in z["reasons"]:st.warning(reason)
            st.caption("已揭露樣本區間若在本工作階段與其他候選重疊，將標記重複使用；重載、不同工作階段或資料來源的獨立性仍需人工稽核。")
        st.subheader("最深回檔區間覆盤")
        episodes=bt.stress_episodes(series[1][1],series[2][1])
        table([{"高點":x["start"],"谷底":x["trough"],"回檔結束／期末":x["end"],"候選回檔":pct(x["mdd"]),"基準同段高點至谷底報酬":pct(x["benchmark_return"]),"是否復原":"是" if x["recovered"] else "尚未","水下交易日":x["sessions"]} for x in episodes])
        st.caption("虛構資料不命名真實股災；比較不是緩衝池的因果歸因。NRS、MPS、交易所休市驗證、滑價模型、實盤漂移及真正 AI Red Team 待後續；目前不自動產生投資建議。")
    with tabs[3]:
        z=series[1][1]
        table([{"訊號日":x["signal_date"] or "初始建倉","次交易日":x["date"],"標的":x["symbol"],"方向":x["side"],"模式":x["mode"],"成交毛額":money(x["gross"]),"摩擦成本":money(x["cost"])} for x in z["trades"][-100:]])
        st.download_button("下載候選完整交易試算CSV",_csv(z["trades"]),"backtest_trades_demo.csv","text/csv",key="bt_export_trades")
        report=dict(version=bt.VERSION,signature=signature,source="fictional" if fictional else "user_public_csv_unverified_externally",dataset_hash=market["data_hash"],start=market["dates"][a],end=series[1][1]["records"][-1]["date"],split=market["dates"][k],base=base,candidate=candidate,capital=capital,monthly=monthly,slippage_pct=slip,risk_free_pct=rf,
                    metrics={n:{k:v for k,v in z["metrics"].items() if k!="drawdown"} for n,z in series},grid=grid,gate=result["gate"] if result else None,release=False)
        st.download_button("匯出研究參數與稽核摘要（JSON）",json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),"backtest_research_only.json","application/json",key="bt_export_report")
        st.caption("匯出僅研究報告，不是帳本備份或可執行委託。")
    st.caption("模型：使用還原權息價的總報酬等值單位；以原價尺寸規則估算整股草稿，再用下一共同交易日收盤價模擬額度、摩擦及風控。未模擬實際整股／零股交割、股息現金再投資時差、借貸、稅務個人差異、成交量沖擊。")
