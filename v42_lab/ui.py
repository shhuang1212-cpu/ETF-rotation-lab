"""Reusable Streamlit page; safe historical research only."""
from dataclasses import replace
from pathlib import Path
import pandas as pd
import streamlit as st
from .engine import SNAPSHOT,ROOT,Settings,A,M,ASSET_LABELS,load_snapshot,simulate
from .charts import figure
@st.cache_data(show_spinner=False,max_entries=4)
def load(path,version):
    return load_snapshot(Path(path))
@st.cache_data(show_spinner=False,max_entries=16)
def run(path,version,cfg):
    return simulate(load(path,version),cfg)
def version(path):
    return tuple((str(p.relative_to(path)),p.stat().st_size,p.stat().st_mtime_ns) for p in sorted(path.rglob('*.csv')))
def csv(df,index=False):return df.to_csv(index=index).encode('utf-8-sig')
def render(show=None):
    st.subheader('V4.2｜ETF 月存股＋低頻輪轉')
    st.caption('歷史研究：只使用已完成週訊號及決策前可得資訊；不連結券商、不下單，NRS僅為回溯代理。')
    path=SNAPSHOT;ver=version(path)
    with st.spinner('載入研究行情及時間戳驗證…'):
        try:data=load(str(path),ver)
        except Exception as exc:
            st.error(f'資料品質驗證失敗，停止顯示回測：{exc}');return
    begin,end=data[0].index[[0,-1]]
    st.info(f'研究資料截至 {end:%Y/%m/%d}（非即時行情）｜回測起點 {begin:%Y/%m/%d}｜交易成本買0.15%、賣0.25%；不使用質押或信貸。')
    mode=st.radio('策略模式',['V4.2 已驗證優選','自訂研究情境'],horizontal=True,key='v42_mode')
    cfg=Settings()
    if mode=='自訂研究情境':
        st.caption('自訂參數僅供壓力與敏感度測試，不代表再次最佳化；25%歷史回撤預算不構成實際損失上限。')
        with st.form('v42_sim_form'):
            a,b,c=st.columns(3)
            initial=a.number_input('初始資金（萬元）',min_value=1.,max_value=100000.,value=100.,step=10.)
            monthly=b.number_input('每月投入（萬元）',min_value=0.,max_value=10000.,value=6.,step=1.)
            core=c.selectbox('原型基準比例',[.6,.7,.8],index=2,format_func=lambda x:f'{x:.0%}')
            a,b,c=st.columns(3)
            ex=a.selectbox('退出方式',['weekly','s_exit','fixed'],format_func={'weekly':'每週價量確認','s_exit':'價格S≥0／風險退出','fixed':'固定配置'}.get)
            # Same form inputs do not trigger dependent reruns. Validate combined settings after submit.
            fund=b.selectbox('正二資金來源',['bond','mixed','original'],format_func={'bond':'短債','mixed':'短債＋原型','original':'原型'}.get)
            cap=c.selectbox('正二合計目標上限',[.0,.05,.10,.15,.20],index=2,format_func=lambda x:f'{x:.0%}')
            a,b=st.columns(2)
            conf=a.selectbox('確認方式',['volume','full'],format_func={'volume':'價格＋量能＋差量','full':'加入NRS新聞代理'}.get)
            fee=b.selectbox('交易成本倍率',[1.,2.],format_func=lambda x:f'{x:g}倍')
            submitted=st.form_submit_button('執行情境回測',type='primary')
            if submitted:
                candidate=Settings(initial=initial*1e4,monthly=monthly*1e4,core=core,cap=0. if ex=='fixed' else cap,exit_mode=ex,funding='bond' if ex=='fixed' else fund,confirmation=conf,buy_fee=.0015*fee,sell_fee=.0025*fee)
                try:candidate.validate()
                except ValueError as exc:st.error(str(exc)+'；未覆蓋前次有效情境。')
                else:st.session_state['v42_custom']=candidate
        cfg=st.session_state.get('v42_custom',Settings())
    with st.spinner('計算每日淨值及逐筆交易…'):
        result=run(str(path),ver,cfg)
        label='V4.2 優選' if cfg==Settings() else '情境試算'
        q=result['curve'];r=result['metrics'];t=result['trades'];p=result['transfers'];sig=result['signals']
        if end==pd.Timestamp('2026-12-18') and cfg==Settings():
            st.caption('基準重現：歷史年化20.65%、最大回撤−22.74%、15個輪轉日；2025–26為已見過的檢查樣本。')
        st.caption(f'目前執行：初始 {cfg.initial/1e4:,.1f} 萬／月存 {cfg.monthly/1e4:,.1f} 萬／原型 {cfg.core:.0%}／正二上限 {cfg.cap:.0%}（目標非硬限）')
        controls={'固定80/20':replace(cfg,core=.8,exit_mode='fixed',cap=0.),'純0050':replace(cfg,exit_mode='0050',cap=0.),'純00685L':replace(cfg,exit_mode='00685L',cap=0.)}
        selected=st.multiselect('比較曲線',list(controls),default=list(controls),key='v42_bench')
        curves={label:q}
        bench_rows=[{'策略':label,'年化 (%)':r['cagr']*100,'最大回撤 (%)':r['mdd']*100,'期末資產（萬）':r['nav']/1e4,'年均輪轉':r['rotations_per_year']}]
        for name in selected:
            z=run(str(path),ver,controls[name]);curves[name]=z['curve'];m=z['metrics'];bench_rows.append({'策略':name,'年化 (%)':m['cagr']*100,'最大回撤 (%)':m['mdd']*100,'期末資產（萬）':m['nav']/1e4,'年均輪轉':m['rotations_per_year']})
    a,b,c=st.columns(3);a.metric('年化 TWR',f"{r['cagr']:.2%}");b.metric('累積 TWR',f'{q.unit.iloc[-1]-1:.2%}');c.metric('最大回撤',f"{r['mdd']:.2%}")
    a,b,c=st.columns(3);a.metric('期末總資產',f"{r['nav']/1e4:,.2f} 萬");b.metric('累計投入',f"{r['principal']/1e4:,.2f} 萬");c.metric('年均輪轉',f"{r['rotations_per_year']:.2f} 次")
    st.dataframe(pd.DataFrame(bench_rows).round(2),hide_index=True,width='stretch')
    st.markdown('#### 週 K 線、資產輪轉、累積／年化報酬與回撤')
    ticker=st.radio('K線來源',['0050','TWII','IXIC','SOX'],horizontal=True,format_func={'0050':'0050 開收盤K棒','TWII':'台灣加權 真K','IXIC':'NASDAQ 真K','SOX':'費半 真K'}.get,key='v42_k')
    st.caption('0050原始資料無高低價，僅繪開收盤實體；指數有OHLC。標記對應組合實際交易日（不是K線標的成交價）。各面板時間軸共用，可縮放及滑鼠比對。')
    f=figure(path,ticker,result,curves)
    if show is None:st.plotly_chart(f,width='stretch',theme=None,config={'displaylogo':False,'scrollZoom':False},key='v42_chart')
    else:show(f,mobile_height=1240)
    st.markdown('#### 期末部位與近期訊號')
    a,b=st.columns(2)
    allocation=pd.DataFrame({'ETF':A,'實際權重 (%)':[q[t].iloc[-1]*100 for t in A],'策略目標 (%)':[sig[t].iloc[-1]*100 for t in A]})
    a.dataframe(allocation.round(2),hide_index=True,width='stretch')
    recent=pd.DataFrame([{'市場':m,'價格S':sig[m+'_price_s'].iloc[-1],'量能S':sig[m+'_volume_s'].iloc[-1],'差量比 (%)':sig[m+'_delta_ratio'].iloc[-1]*100,'NRS代理(pp)':sig[m+'_news'].iloc[-1],'狀態':sig['state_'+m].iloc[-1]} for m in M])
    b.dataframe(recent.round(2),hide_index=True,width='stretch')
    st.caption('訊號最後觀測與決策日期請見訊號下載檔；畫面持倉與目標不等於未來下單指示。')
    st.markdown('#### 資金轉換及逐筆買賣')
    st.caption('同日賣出與買入多對多採比例分攤；實現ROI依加權平均成本及交易費。分數股與調整價僅供回測。')
    if not p.empty:
        gr=[]
        for dt,g in p.groupby('Date'):
            sold=t[(t.Date==dt)&(t.kind=='轉換')&(t.side=='賣')];profit=sold.realized_pnl.sum();cost=(sold.amount-sold.fee-sold.realized_pnl).sum()
            gr.append({'日期':dt.date().isoformat(),'轉換': '；'.join(f'{a}→{b}: {v:,.0f}' for a,b,v in zip(g.source,g.destination,g.net_buy)),'淨買入元':g.net_buy.sum(),'賣出ROI (%)':100*profit/cost if cost else None,'已實現損益元':profit})
        st.dataframe(pd.DataFrame(gr).round(2),hide_index=True,width='stretch')
    else:st.info('此情境未發生輪轉。')
    a,b,c=st.columns(3)
    kinds=a.multiselect('交易類型',['初始投入','月存','轉換'],default=['初始投入','月存','轉換'],key='v42_types')
    assets=b.multiselect('ETF篩選',A,default=A,key='v42_tickers')
    date_range=c.date_input('交易日期',value=(begin.date(),end.date()),min_value=begin.date(),max_value=end.date(),key='v42_dates')
    table=t[t.kind.isin(kinds)&t.ETF.isin(assets)]
    if isinstance(date_range,(list,tuple)) and len(date_range)==2:table=table[table.Date.between(pd.Timestamp(date_range[0]),pd.Timestamp(date_range[1]))]
    display=table.rename(columns={'Date':'日期','kind':'類型','side':'買賣','ETF':'ETF','amount':'成交額元','fee':'費用元','asset_pct':'占資產','adj_open':'調整開盤價','adj_units':'調整單位','realized_pnl':'已實現損益元','realized_roi':'已實現ROI'}).copy()
    for col in ['占資產','已實現ROI']:display[col]=display[col]*100
    display=display.rename(columns={'占資產':'占資產 %','已實現ROI':'已實現ROI %'})
    st.dataframe(display.round(4),hide_index=True,width='stretch')
    st.caption(f'共 {len(table)} 筆符合篩選／全部 {len(t)} 筆')
    a,b,c,d=st.columns(4)
    a.download_button('逐筆交易CSV',csv(t),'ETF_V42_trades.csv','text/csv',key='v42_dl_t')
    b.download_button('資金輪轉CSV',csv(p),'ETF_V42_transfers.csv','text/csv',key='v42_dl_p')
    c.download_button('每日績效CSV',csv(q,True),'ETF_V42_daily.csv','text/csv',key='v42_dl_q')
    d.download_button('完整訊號CSV',csv(sig,True),'ETF_V42_signals.csv','text/csv',key='v42_dl_s')
    with st.expander('完整49組歷史比較及策略規則'):
        st.caption('比較表固定為2026-12-18版本，不能將自訂情境視為重新篩選結果。原版訓練期選擇回撤預算25%、輪動≤15次/年，2025–26不是獨立盲測。')
        comp=pd.read_csv(ROOT/'comparison.csv')
        st.dataframe(comp[['model','train_cagr','full_cagr','full_mdd','full_nav','full_rotations']].round(4),hide_index=True,width='stretch')
        st.download_button('完整49組比較CSV',(ROOT/'comparison.csv').read_bytes(),'ETF_V42_comparison.csv','text/csv',key='v42_dl_grid')
        st.markdown('**優選規則**：80%原型（0050／00662／00830等分）＋20%短債00865B。價格S≤−1.2，守底，週報酬≥0，縮量或放量反彈；對應ETF週收盤低於20MA才允許新買正二。每月資金先補配置缺口；正二單市場目標7.5%，合計10%；每次賣出最多5%，間隔28天，最大權重偏差≥2.5pp，每年≤15輪轉。站回MA只停止新買；週確認失效後目標歸零，依輪動規則退出。NRS為輔助代理，不單獨觸發。')
    st.caption('歷史績效不保證未來。此版本不處理股票質押、信貸、滑價、分數股取整、實際稅費。原行情快照未重新核對全部官方逐日資料。')
