"""Phase 3.1: frozen V4.3.1 history, read-only research and hypothetical preview."""
from datetime import timedelta
import json
import pandas as pd
import streamlit as st
from .etf_v43 import bridge as b
from .etf_v43.v43_execution import history as h, rotation_charts as c, planner as p

LABELS={'0050':'台灣50原型','00685L':'台股正二','00662':'NASDAQ原型','00670L':'NASDAQ正二','00830':'費半原型','00865B':'短天期美債'}
MARKETS={'TWII':'台灣加權','IXIC':'NASDAQ','SOX':'費城半導體'}
def pct(v):return '待核對' if v is None or pd.isna(v) else f'{v:.2%}'
def cash(v):return '待核對' if v is None or pd.isna(v) else f'NT$ {v:,.0f}'
def num(v):return '待核對' if v is None or pd.isna(v) else f'{v:+.2f}'
def table(rows):st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
def plot(spec,key):
    import plotly.graph_objects as go
    st.plotly_chart(go.Figure(spec),use_container_width=True,key=key)
def load():
    try:return b.load()
    except (ValueError,ArithmeticError,OSError,KeyError,TypeError) as exc:
        st.error(f'歷史資料核對失敗，已停止原版研究：{exc}')
        return None
def banner(today,data):
    end=data[1].index[-1].date()
    age=(pd.Timestamp(today).date()-end).days
    st.warning(f'原版歷史研究｜行情封存至 {end}（距檢視日 {age} 天）。不是即時訊號；禁止輸入真實個資、持倉或金鑰。不會寫入家庭帳本、交易、推播或送交委員會。')
def rules():
    st.subheader('原始 V4.3.1 策略基準')
    table([
        {'規則':'核心資產','V4.3.1':'原型合計 70%（0050、00662、00830 初始各占原型 1/3），初始短債 30%'},
        {'規則':'正二','V4.3.1':'合計目標上限 15%（不是市值硬上限）；單一市場 11.25% 目標'},
        {'規則':'位階與確認','V4.3.1': '價格 S = 65%×20週 Z + 35%×20月 Z；量能 S 同權重。低位 −1.2、高位 +1.8，依週變動與量能確認'},
        {'規則':'進出','V4.3.1':'新正二配置須低於前20週均線；低位確認消失即降正二目標，依偏離與輪轉節奏退出，不因站回均線立即全賣'},
        {'規則':'原型戰術輪轉','V4.3.1':'低位確認且相對高低位階差 ≥1.25 時，原型目標移轉 5 個百分點；原型合計不變'},
        {'規則':'資金與頻率','V4.3.1':'新增月存先補缺口；輪轉新增正二使用債券供資；偏離 ≥2.5 個百分點、單次賣出 ≤10%、冷卻 28 日、每年 ≤15 個輪轉日'},
        {'規則':'歷史投入','V4.3.1':'初始 NT$1,000,000；每月 NT$60,000；買入成本0.15%、賣出0.25%（假設）'},
    ])
    st.caption('低位確認：守低且週報酬非負，並通過縮量（量差與速度均負、量能S≤0.5）或放量反彈（量差與速度均正、量能S≥0.5、週報酬≥1.5%）；費半風險降低時兩檔正二目標再乘0.75。')
    st.caption('採原始研究程式的設定，而非所有早期曾討論的參數。使用完成週/月資料及決策前已知觀測值；以台灣實際交易日開盤價模擬。')
def source_panel(fp,err):
    manifest=json.loads((b.ROOT/'source_hashes.json').read_text())
    st.subheader('歷史資料溯源與重播核對')
    st.write('原研究分支：'+manifest['research_commit'])
    st.write('原 main 分支（NRS 封存）：'+manifest['main_commit'])
    st.caption('封存 CSV 指紋：'+fp)
    st.caption(f'原參考逐日曲線已核對；最大淨值絕對差 {err:.8f} 元（浮點誤差）。資料來自既有程式備份，未向行情供應商獨立驗證。')

def rotation_page(today,metrics):
    st.title('每月存股與 ETF 輪動')
    st.caption('Phase 3.1｜原始六檔策略、三市場價量位階、月存與資產轉換')
    found=load()
    if found is None:return
    data,result,fp,err=found
    banner(today,data)
    options=[x.date().isoformat() for x in reversed(data[2].index)]
    dt=st.selectbox('封存週決策日（歷史）',options,key='v431_day')
    rows,raw,gate=b.signal_rows(data,dt)
    metrics([('台灣加權價格 S',num(rows[0]['price'])),('NASDAQ 價格 S',num(rows[1]['price'])),('費半價格 S',num(rows[2]['price'])),('模型正二原始目標',pct(raw[p.L].sum()))])
    tabs=st.tabs(['三市場價量決策','每月存股與輪轉預演','NRS 與來源核對'])
    with tabs[0]:
        st.subheader('三市場｜價格、量能、位階與均線')
        table([{'市場':MARKETS[r['market']],'日價格Z（觀察）':num(r['day_z']),'週價格Z':num(r['week_z']),'月價格Z':num(r['month_z']),'價格S':num(r['price']),'日原始量Z（觀察）':num(r['day_volume_z']),'週量Z':num(r['week_volume']),'月量Z':num(r['month_volume']),'量能S':num(r['volume']),'量差信號':pct(r['delta']),'S變動':num(r['score_change']),'週報酬':pct(r['ret']),'前20週均線差':pct(r['gap']),'正二新增門檻':'通過' if r['gate'] is True else '未通過' if r['gate'] is False else '不適用','模型狀態':r['state']} for r in rows])
        st.caption('20日價格／原始成交量 log Z 為輔助觀察，不參與原版交易；週/月量能為原版正規化量能。分解與合成未能核對時顯示待核對，不補造。費半無獨立正二標的。')
        table([{'代號':t,'結構':LABELS[t],'原始歷史目標':pct(raw[i])} for i,t in enumerate(p.A)])
        table([{'市場':MARKETS[r['market']],'已知收盤時間 UTC':r['observed'],'決策開盤時間 UTC':r['open'],'價量成分核對':'一致' if r['component_ok'] else '部分待核對'} for r in rows])
        with st.expander('原版策略規則'):
            rules()
    with tabs[1]:
        st.subheader('六檔虛構資產配置')
        mode=st.radio('歷史預演模式',['DCA','ROTATE'],format_func=lambda x:'只投入新增存股資金' if x=='DCA' else '新增存股資金＋週輪轉',horizontal=True,key='v431_mode')
        st.caption('以下市值為獨立歷史情境，非由家庭帳本讀取；先確認為虛構數值再產生試算。')
        mark=[];available=[]
        cols=st.columns(3)
        for i,t in enumerate(p.A):
            with cols[i%3]:
                value=st.number_input(f'{t}｜虛構市值 (元)',0.,1e10,float(300000 if t=='00865B' else 700000/3 if i in p.O else 0),step=1000.,key=f'v431_mark_{t}')
                portion=st.number_input(f'{t}｜未設質可用比例 (%)',0.,100.,100.,step=5.,key=f'v431_free_{t}')
                mark.append(value);available.append(value*portion/100)
        a,e=st.columns(2)
        with a:
            budget=st.number_input('本期新增資金 (元)',0.,1e10,60000.,step=1000.,key='v431_budget')
            annual=st.number_input('該年已輪轉日數',0,15,0,step=1,key='v431_annual')
        with e:
            has_last=st.checkbox('有上次輪轉紀錄',key='v431_haslast')
            since=st.number_input('距上次輪轉天數',0,36500,28,step=1,key='v431_since',disabled=not has_last)
            veto=st.checkbox('家庭風控暫停（情境）',key='v431_veto')
        confirmed=st.checkbox('確認僅使用虛構歷史情境',key='v431_confirm')
        last=pd.Timestamp(dt).date()-timedelta(days=since) if has_last else None
        preview=b.preview(data,dt,mark,available,budget,mode,confirmed,veto,last,annual)
        st.caption('預演另套用原版操作層的未設質可用額與 10% 短債保留底線；這不是歷史回測本身的額外條件。')
        if preview['blocks']:
            for msg in preview['blocks']:st.info(msg)
        else:
            r=preview['result'];before=r['before'];after=r['after'];total=after.sum()
            metrics([('假設新增資金',cash(budget)),('估計費用',cash(r['fee'])),('輪轉賣出毛額',cash(r['rotation'])),('試算後股票等效曝險',pct(r['after_exposure']/total) if total else '無資產')])
            plot(c.allocation_figure(before,r['target'],after),'v431_alloc')
            table([{'ETF':t,'現況市值':cash(before[i]),'原始目標':pct(raw[i]),'均線限制後目標':pct(r['target'][i]),'試算後市值':cash(after[i]),'試算後權重':pct(after[i]/total) if total else '無資產'} for i,t in enumerate(p.A)])
            st.info(r['reason'] if mode=='ROTATE' else '僅預演月存；沒有輪轉')
            if r['orders']:
                legs=[dict(x,狀態='歷史模擬／未成交') for x in r['orders']]
                table(legs)
                st.download_button('下載虛構歷史試算清單',pd.DataFrame(legs).to_csv(index=False).encode('utf-8-sig'),'v431_hypothetical_not_executed.csv','text/csv',key='v431_preview_download')
            else:st.caption('本情境無模擬交易。')
    with tabs[2]:
        st.subheader('NRS 真實歷史檔｜獨立觀察，不作買賣觸發')
        table(b.archived_nrs())
        st.caption('此表為原 main 分支每檔最後一筆封存 NRS，日期可能晚於上述歷史週決策日；不作該日判斷，也不進入原版回測。原研究新聞差值代理不等同 NRS。')
        table([{'市場':MARKETS[r['market']],'封存新聞差值代理':num(r['news']),'價量速度':num(r['speed'])} for r in rows])
        source_panel(fp,err)

def lab_page(today,metrics):
    st.title('策略研究與量化回測實驗室')
    st.caption('Phase 3.1｜原版歷史重播、七聯圖、完整交易軌跡與 DOE')
    found=load()
    if found is None:return
    data,result,fp,err=found
    banner(today,data)
    curve=result['curves']['v43'];v=h.metrics(curve)
    metrics([('原版年化 TWR',pct(v['cagr'])),('最大回撤',pct(v['mdd'])),('累積 TWR',pct(v['cumulative'])),('模擬輪轉日數',str(v['rotations']))])
    st.caption(f'封存重播 {curve.index[0].date()} ～ {curve.index[-1].date()}｜累計本金 {cash(v["principal"])}、期末模擬淨值 {cash(v["nav"])}、模擬費用 {cash(v["fees"])}。三策略現金流相同；TWR 不把新增本金算成報酬。')
    tabs=st.tabs(['原版歷史績效與K線','DOE 參數敏感度','歷史分段與研究守門','交易紀錄與來源'])
    with tabs[0]:
        st.subheader('同等本金｜原版 vs 固定70/30 vs 純0050')
        table([{'模型':h.NAMES[k],'累積TWR':pct(x['cumulative']),'年化TWR':pct(x['cagr']),'MDD':pct(x['mdd']),'期末淨值':cash(x['nav']),'輪轉日':x['rotations'],'年均輪轉日':f"{x['annual_rot']:.2f}",'費用':cash(x['fees'])} for k,cc in result['curves'].items() for x in [h.metrics(cc)]])
        left,right=st.columns(2)
        with left:ticker=st.selectbox('對照價格／指數',list(h.TICKERS),format_func=lambda t:h.TICKERS[t],key='v431_chart_ticker')
        with right:period=st.selectbox('圖表區間',['全部','近3年','近1年'],key='v431_chart_period')
        monthly=st.checkbox('顯示月存買入軌跡',key='v431_chart_monthly')
        st.caption('ETF 原始行情只含開收價，以週開收實體表示，不虛構最高最低價；指數可顯示完整週 K。輪轉標記對照參考價，不是實際成交價。')
        plot(c.figure(result,ticker,period,monthly),'v431_history_chart')
    with tabs[1]:
        st.subheader('DOE｜正二目標上限 × 單次輪轉步長')
        choice=st.selectbox('確認模型',list(b.CONFIRM),index=1,format_func=lambda k:b.CONFIRM[k],key='v431_doe_confirm')
        st.caption('固定其他原版設定：正二 5/10/15/20% × 輪轉步長 5/7.5/10%。原 15%／10%／價量確認為基準。')
        k=f'v431_grid_{fp}_{choice}'
        if st.button('執行 12 組歷史敏感度',key='v431_grid_run'):
            st.session_state[k]=b.grid(data,choice)
        g=st.session_state.get(k)
        if g:
            table([{'訓練區排名':i,'正二目標':pct(x['cap']),'輪轉步長':pct(x['step']),'2024以前年化':pct(x['train']['cagr']),'2024以前MDD':pct(x['train']['mdd']),'訓練Calmar':f"{x['train']['calmar']:.2f}",'2025–26回顧年化':pct(x['retrospective']['cagr']),'2025–26回顧MDD':pct(x['retrospective']['mdd']),'全期年化':pct(x['full']['cagr']),'全期MDD':pct(x['full']['mdd']),'全期輪轉日':x['full']['rotations'],'每年最多輪轉':x['annual_max'],'實際正二峰值':pct(x['peak'])} for i,x in enumerate(g,1)])
            st.caption('依 ≤2024 的 Calmar 排序，2025–26 同一封存資料僅為回顧分段，已被既有研究使用，並非新的盲測樣本外。正二目標上限不是持倉市值硬上限。不同確認模型須分別執行。')
        else:st.info('執行後才產生 12 組結果；不更改任何家庭設定。')
    with tabs[2]:
        st.subheader('原版策略｜分段回顧')
        table([{'區間':label,'年化':pct(z['cagr']),'最大回撤':pct(z['mdd']),'Calmar':f"{z['calmar']:.2f}",'輪轉日':z['days']} for label,z in [('截至 2024-12-31',b.segment(curve)),('2025–2026 回顧',b.segment(curve,True))]])
        st.warning('研究守門：未完成新行情校驗、獨立未見樣本、NRS 真實訊號消融、逐筆家庭維持率驗證、帳本對帳。不得將結果升級為即時策略或自動交易。')
        rules()
    with tabs[3]:
        st.subheader('歷史成交軌跡（模擬）')
        trades=result['trades'].copy();trades['Date']=trades['Date'].dt.strftime('%Y-%m-%d')
        display=trades.rename(columns={'Date':'日期','kind':'類型','side':'動作','ETF':'標的','amount':'模擬毛額','fee':'模擬費用','asset_pct':'佔資產比例','adj_open':'還原開盤價','units':'還原價格單位（非券商股數）','basis_released':'賣出成本','realized_pnl':'實現損益','realized_roi':'實現報酬率','purpose':'資金來源／用途'})
        table(display)
        st.download_button('匯出原版歷史模擬成交 CSV',display.to_csv(index=False).encode('utf-8-sig'),'v431_historical_trades_CSV.csv','text/csv',key='v431_trades_csv')
        st.download_button('匯出原版歷史逐日曲線 CSV',curve.to_csv().encode('utf-8-sig'),'v431_historical_curve_CSV.csv','text/csv',key='v431_curve_csv')
        source_panel(fp,err)
