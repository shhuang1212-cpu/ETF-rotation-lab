"""Read-only Phase 3.3 dashboard, shared by rotation and research routes."""
import pandas as pd
import streamlit as st
from plotly.subplots import make_subplots
import plotly.graph_objects as go
from .etf_v43 import bridge as b
from .etf_v43 import nrs_research as n
from .market_ingest_ui import KEY as MARKET_KEY

LABELS={'neutral':'中性','low_unconfirmed':'低位未確認','low_confirmed':'低位已確認',
        'high_trend':'高位趨勢','risk_reduce':'風險降低'}
QUALITY={'PASS':'通過原品質檢核','WARMUP_INSUFFICIENT_HISTORY':'暖機／反應樣本不足',
         'LOW_EVENT_COVERAGE':'當日事件不足'}
COLS={'decision_date':'原決策日','market':'市場','ticker':'NRS 代理標的','market_date':'行情觀察日',
      'nrs_date':'NRS 同日紀錄','observed_close':'行情觀察收盤 UTC','decision_open':'原決策開盤 UTC',
      'price_s':'價格S','volume_s':'量能S','delta_ratio':'量差比','volume_speed':'量能速度',
      'nrs_pos':'正面反應 NRS','nrs_neg':'負面反應 NRS','pz':'正面強度 PZ','nz':'負面強度 NZ',
      'original_state':'原價量狀態','ma_gate':'原20週線閘門','pos_count':'正面事件數','neg_count':'負面事件數',
      'data_quality':'原資料品質','regime_state':'原 NRS 狀態','price_confirm':'原價格確認',
      'formal_signal_allowed':'原正式旗標','snapshot_before_decision':'封存時間早於原決策',
      'eligibility':'研究限制','eligible':'本版正式允許'}
def display(q,columns):
    z=q[columns].copy()
    if 'original_state' in z:z['original_state']=z.original_state.map(LABELS)
    if 'data_quality' in z:z['data_quality']=z.data_quality.map(QUALITY)
    if 'ma_gate' in z:z['ma_gate']=z.ma_gate.map({True:'通過',False:'未通過'}).fillna('不適用／缺值')
    for k in ['price_s','volume_s','delta_ratio','volume_speed','nrs_pos','nrs_neg','pz','nz']:
        if k in z:z[k]=z[k].round(4)
    st.dataframe(z.rename(columns=COLS),hide_index=True,use_container_width=True)

def number(x,fmt='.2f'):
    return '待資料' if pd.isna(x) else format(float(x),fmt)

def chart(q):
    fig=make_subplots(rows=4,cols=1,shared_xaxes=True,vertical_spacing=.055,
                     subplot_titles=('價格 S（20週65%＋20月35%）','量能 S','NRS 正／負反應（僅同日品質 PASS 採點）','原始量差比與量能速度'))
    x=q.decision_date
    def trace(col,name,color,row,mode='lines',mask=None):
        y=q[col] if mask is None else q[col].where(mask)
        fig.add_trace(go.Scatter(x=x,y=y,mode=mode,name=name,line=dict(color=color,width=2),
                                 marker=dict(color=color,size=7),connectgaps=False),row=row,col=1)
    trace('price_s','價格 S','#6ea8e5',1)
    fig.add_hline(y=-1.2,line_dash='dot',line_color='#acb9cb',row=1,col=1)
    fig.add_hline(y=1.8,line_dash='dot',line_color='#acb9cb',row=1,col=1)
    trace('volume_s','量能 S','#b1a0e5',2)
    good=q.match&q.data_quality.eq('PASS')
    trace('nrs_pos','正面 NRS','#65c9c9',3,'markers',good)
    trace('nrs_neg','負面 NRS','#f1bf77',3,'markers',good)
    trace('delta_ratio','量差比','#6ea8e5',4)
    trace('volume_speed','量能速度','#e6b875',4)
    fig.update_yaxes(range=[-3.7,3.7],row=3,col=1)
    fig.update_layout(height=690,hovermode='x unified',legend=dict(orientation='h',y=-.07),
                      margin=dict(l=25,r=10,t=42,b=65),template='plotly_dark')
    return fig

def render():
    st.title('NRS 消息反應與價量轉折')
    st.caption('Phase 3.3｜四因子觀察・歷史封存對齊・資料品質與研究准入')
    st.warning('本頁使用原始 NRS 歷史封存（含事後回補），不是即時資訊，也不構成買賣訊號。原 V4.3.1 回測及家庭帳本不受影響。')
    try:
        archive,status,stamp=n.load_archive()
        data,result,fp,_=b.load()
        j=n.aligned(data,archive,stamp)
        cov=n.coverage(archive,j)
    except (ValueError,KeyError,TypeError,ArithmeticError,OSError) as exc:
        st.error('封存 NRS／價量基準未通過檢核，暫停顯示。');return
    a,c,d,e=st.columns(4)
    a.metric('原 NRS 市場日紀錄',f'{len(archive):,} 筆')
    c.metric('原品質 PASS',f'{int(cov.daily_pass.sum())} 筆',f'{cov.daily_pass.sum()/len(archive):.1%} 佔比',delta_color='off')
    d.metric('週決策同日品質 PASS',f'{int(cov.weekly_pass.sum())} / {int(cov.weekly_decisions.sum())}')
    e.metric('正式訊號可用',f'{int(cov.eligible.sum())} 筆')
    st.caption('NRS 版本 '+status['version']+'｜原封存時間（台北）'+stamp.tz_convert('Asia/Taipei').strftime('%Y-%m-%d %H:%M:%S')+
               '｜日資料 '+str(archive.as_of_date.min().date())+' 至 '+str(archive.as_of_date.max().date())+'。市場日筆數不等於新聞數或獨立交易樣本。')
    t1,t2,t3=st.tabs(['四因子趨勢與決策日','原 NRS 狀態與品質','策略准入與行情候選'])
    with t1:
        m=st.selectbox('市場與 NRS 代理',list(n.MARKETS),format_func=lambda x:f'{x} ／ {n.MARKETS[x]}',key='nrs33_market')
        rows=j[j.market.eq(m)&j.decision_date.ge(n.START)].copy()
        dates=list(rows.decision_date.dt.date)
        day=st.selectbox('原歷史決策日',dates,index=len(dates)-1,key='nrs33_date')
        st.plotly_chart(chart(rows),use_container_width=True)
        st.caption('橫軸是原決策日期；精確比對各市場本地觀察收盤日，不以台灣日期兜美股。NRS 正／負敏感度不是一般多空分數；點狀只顯示 PASS，缺值與低品質不會補零。量差沿用原封存，不與 NRS 相加。')
        day_rows=j[j.decision_date.eq(pd.Timestamp(day))]
        st.subheader('三市場｜同一歷史決策日')
        display(day_rows,['market','ticker','market_date','nrs_date','price_s','volume_s','delta_ratio','volume_speed','nrs_pos','nrs_neg','data_quality','original_state','ma_gate'])
        with st.expander('資料時間、原始狀態與品質明細'):
            display(day_rows,['market','observed_close','decision_open','snapshot_before_decision','pz','nz','pos_count','neg_count','regime_state','price_confirm','formal_signal_allowed','eligibility'])
            st.caption('原封存新聞差值代理（old_news_proxy）與真實 NRS 為兩個不同欄位；不替換原回測資料。')
    with t2:
        st.subheader('各市場日樣本品質')
        daily=cov[['market','ticker','daily_rows','daily_pass','daily_warmup','daily_low_events','formal_rows']].rename(columns={
            'market':'市場','ticker':'代理','daily_rows':'總筆數','daily_pass':'PASS','daily_warmup':'暖機不足','daily_low_events':'事件覆蓋不足','formal_rows':'正式旗標開啟'})
        st.dataframe(daily,hide_index=True,use_container_width=True)
        z=archive.groupby('ticker').tail(1).copy()
        z['market']=z.ticker.map({t:m for m,t in n.MARKETS.items()})
        z['nrs_date']=z.as_of_date.dt.date.astype(str)
        st.subheader('最近一筆原 NRS 觀察')
        display(z,['market','ticker','nrs_date','nrs_pos','nrs_neg','pz','nz','pos_count','neg_count','data_quality','regime_state','price_confirm','formal_signal_allowed'])
        divergent=archive[archive.regime_state.isin(['POTENTIAL_BOTTOM_DIVERGENCE','POTENTIAL_TOP_DIVERGENCE'])|
                          archive.price_confirm.ne('NONE')].copy()
        divergent['nrs_date']=divergent.as_of_date.dt.date.astype(str)
        st.subheader('原模型的候選背離與獨立確認')
        if divergent.empty:st.info('封存無候選或確認，不能據此宣稱轉折有效。')
        else:display(divergent,['ticker','nrs_date','nrs_pos','nrs_neg','pz','nz','regime_state','data_quality','price_confirm'])
        st.caption('原 NRS 算法：正／負方向分別計算 5／20／60 交易日反應 Z，權重 20%／50%／30%；PZ/NZ 為新聞密度。兩日價格確認僅在確認日標記，底／頂評分為原模型獨立價格結構。')
    with t3:
        st.subheader('價量基準 × NRS 候選｜樣本覆蓋比較')
        z=cov[['market','weekly_decisions','same_day','weekly_pass','original_low','low_with_nrs_pass','low_with_bottom_confirm','eligible']].rename(columns={
            'market':'市場','weekly_decisions':'研究期原決策日','same_day':'同日 NRS','weekly_pass':'同日 PASS',
            'original_low':'原低位狀態*','low_with_nrs_pass':'低位且 NRS PASS','low_with_bottom_confirm':'低位且底部確認','eligible':'正式可用'})
        st.dataframe(z,hide_index=True,use_container_width=True)
        st.caption('* TWII、IXIC 計原低位已確認且原20週均線閘門通過，排除凍結日；SOX 僅市場低位狀態，不代表有正二標的。不是實際成交次數。')
        historical=b.h.metrics(result['curves']['v43'])
        x,y,z=st.columns(3)
        x.metric('原 V4.3.1 歷史年化',f"{historical['cagr']:.2%}")
        y.metric('原歷史最大回撤',f"{historical['mdd']:.2%}")
        z.metric('NRS 新策略績效','尚不計算')
        st.info('待驗證：原始全域正式旗標關閉；原日表沒有逐日首次發布版本，回補後紀錄不能視為當時可得。NRS 歷史增益回測暫不發布，既有策略不被 NRS 阻擋或修改。')
        st.subheader('Phase 3.2 行情候選交叉檢視')
        cand=n.candidate_comparison(st.session_state.get(MARKET_KEY),fp,archive,stamp)
        if cand:
            st.dataframe(pd.DataFrame(cand),hide_index=True,use_container_width=True)
            st.caption('上表行情為通過 Phase 3.2 校驗的候選；NRS 為另行標示的歷史末日，兩者不是同時刻聯合訊號。')
        else:
            st.info('本工作階段尚無通過的真實候選行情。請在 Phase 3.2 先執行擷取與校驗。')
        st.download_button('下載歷史四因子診斷 CSV（非交易訊號）',n.diagnostic_csv(j),
                           'wealth_os_nrs_historical_diagnostic.csv','text/csv',key='nrs33_export')
        st.caption('下一步：每日鎖定首次可得時間、資料版本與確認日，累積有效樣本後才做獨立樣本外對照研究。本頁未接新 NRS API、LINE 或正式交易。')
