"""Operational review UI. Uses existing V4.2 validated snapshot, never a brokerage API."""
from pathlib import Path
import datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import streamlit as st
from v42_lab.engine import load_snapshot, SNAPSHOT, ASSET_LABELS
from .planner import *

@st.cache_data(show_spinner=False,ttl=300)
def read_signals(fingerprint):
    op,cl,s,ma,freeze=load_snapshot()
    w,g,states=signal_targets(s,ma)
    return cl,s,ma,freeze,w,g,states

def inputs():
    # Cache invalidates on any changes to the snapshot used by V4.2 refresh.
    fp=tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in sorted(SNAPSHOT.rglob('*.csv')))
    return read_signals(fp)

def metrics_panel(mark,target,post=None):
    total=mark.sum()
    a,b,c,d=st.columns(4)
    a.metric('輪動池市值',f'{total:,.0f} 元')
    b.metric('原型／債券',f'{mark[O].sum()/max(total,1):.1%}／{mark[B]/max(total,1):.1%}')
    c.metric('正二實際權重',f'{mark[L].sum()/max(total,1):.2%}')
    d.metric('名目股市曝險',f'{exposure(mark)/max(total,1):.2%}',None if post is None else f'操作後 {exposure(post)/max(post.sum(),1):.2%}',delta_color='off')
    if post is not None:
        st.progress(min(1.,float(exposure(post)/max(post.sum(),1))),text='操作後名目曝險（圖示100%為滿格，非硬上限）')

def show_state(s,ma,states,g,date):
    names={'TWII':'台股','IXIC':'NASDAQ','SOX':'費半'}
    labels={'low_confirmed':'低位確認','low_unconfirmed':'低位未確認','risk_reduce':'風險減碼','high_trend':'高位趨勢','neutral':'正常位階'}
    rows=[]
    for m in M:
        p=f'etf_{m}_gap';v=ma.loc[date,p] if p in ma else np.nan
        rows.append({'市場':names[m],'價格 S':s.loc[date,m+'_price_s'],'量能 S':s.loc[date,m+'_volume_s'],'差量':s.loc[date,m+'_delta_ratio'],'距20週MA':None if pd.isna(v) else f'{v:+.2%}','新增正二':('未通過' if not g.loc[date,m] else 'MA通過') if m in M[:2] else '無對應正二','市場狀態':labels.get(states.loc[date,m],states.loc[date,m])})
    st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
    st.caption('MA通過只是必要條件；還須低位與量價確認。NRS 尚未納入交易觸發。')

def show_result(res,period,mode):
    post=res['after'];mark=res['before'];q=res['target']
    metrics_panel(mark,q,post)
    st.subheader('持有 → 目標 → 預估操作後')
    df=pd.DataFrame({'ETF':[ASSET_LABELS[x] for x in A],'目前市值':mark,'目前權重':mark/max(mark.sum(),1),'有效目標':q,'操作後市值':post,'操作後權重':post/max(post.sum(),1)})
    st.dataframe(df,hide_index=True,width='stretch',column_config={'目前權重':st.column_config.NumberColumn(format='percent'),'有效目標':st.column_config.NumberColumn(format='percent'),'操作後權重':st.column_config.NumberColumn(format='percent'),'目前市值':st.column_config.NumberColumn(format='%.0f'),'操作後市值':st.column_config.NumberColumn(format='%.0f')})
    st.subheader('本次操作清單')
    st.caption(f"最大偏離 {res['deviation']:.2%} · {res['reason']} · 輪轉賣出總額 {res['rotation']:,.0f} 元 · 預估總費用 {res['fee']:,.0f} 元")
    if not res['orders']:
        st.info('維持觀察：本次沒有可產生的買賣預案。')
        return
    table=pd.DataFrame(res['orders'])
    st.dataframe(table,hide_index=True,width='stretch',column_config={'預估成交金額':st.column_config.NumberColumn(format='%.0f'),'預估費用':st.column_config.NumberColumn(format='%.0f')})
    st.caption('先處理月存，再執行同一批次輪轉賣出與買入；勿先買後賣、勿重複執行。估計金額不是券商成交數量；實際需核對報價、整股／零股、費用及交割。')
    table.insert(0,'狀態','歷史模擬' if mode=='demo' else '待人工核對（非成交）')
    table.insert(1,'訊號日期',str(period.date()))
    table.insert(2,'策略',PROFILE)
    st.download_button('下載本次操作預案 CSV',table.to_csv(index=False,encoding='utf-8-sig').encode('utf-8-sig'),file_name='V43_操作預案_非成交.csv',mime='text/csv',key='v43_csv_'+mode)
    if mode=='personal':
        st.info('成交後請回原站「個人投資日誌」記錄實際價格及張數：月存選自有現金流，輪轉的買與賣都選輪動換倉。下一次複核會讀取日誌，未成交勿先登錄。')

def render(context=None):
    st.header('ETF V4.3 存股與輪轉執行')
    st.caption('已回測候選參數 · 70/30核心、正二15%目標、單次最多10%、每週確認退出、債券供資')
    st.info('影子運行：系統產生待核對操作預案，不會下單、借款、修改你的持倉或自動寫日誌。')
    try:cl,s,ma,freeze,w,g,states=inputs()
    except Exception as e:
        st.error(f'行情快照驗證失敗，停止產生預案：{e}');return
    today=dt.datetime.now(ZoneInfo('Asia/Taipei')).date()
    if context is None:
        mode='demo';st.caption('獨立預演；真實持股請從原站「每月存股與輪動」進入。')
    else:
        mode='personal' if st.radio('操作模式',['個人持股影子運行','歷史情境練習'],horizontal=True,key='v43_mode')=='個人持股影子運行' else 'demo'
    st.caption(f'快照結構與時間檢核末日 {cl.index[-1].date()} · 最新週訊號 {s.index[-1].date()}')
    if mode=='demo':
        st.warning('歷史情境練習：以下全部為假設金額和歷史訊號，不是今天的買賣指令。')
        eligible=s.index[(w.iloc[:,L].to_numpy()>0).any(1)&g.to_numpy().any(1)]
        default=eligible[-1] if len(eligible) else s.index[-1]
        dates=list(s.index[::-1]);when=st.selectbox('歷史週訊號',dates,index=dates.index(default),format_func=lambda x:str(x.date()),key='v43_date')
        total=st.number_input('假設目前投資資產（元）',min_value=0.,value=1000000.,step=10000.,key='v43_demo_total')
        lev=st.slider('假設目前正二權重（%）',0,30,0,1,key='v43_demo_lev')/100
        bond=st.slider('假設目前債券權重（%）',0,70,30,1,key='v43_demo_bond')/100
        if lev+bond>1:st.error('比例超過100%');return
        mark=np.zeros(6);mark[O]=total*(1-lev-bond)/3;mark[L]=total*lev/2;mark[B]=total*bond
        budget=st.number_input('本次新存資金（元）',min_value=0.,value=60000.,step=1000.,key='v43_demo_dep')
        allow=st.checkbox('假設本週已達28日輪轉間隔且當年未滿15次',value=True,key='v43_demo_rotate')
        show_state(s,ma,states,g,when)
        res=plan(mark,mark,budget,w.loc[when],g.loc[when],rotate=allow and when not in freeze)
        show_result(res,when,'demo')
    else:
        when=s.index[-1];show_state(s,ma,states,g,when)
        mark=np.array([context['held'].get(t,0.)*10000 for t in A])
        free=np.array([context['free'].get(t,0.)*10000 for t in A]);free[B]=min(free[B],max(0.,context['bond_free']*10000))
        extras=[t for t,v in context['held'].items() if t not in A and v>1e-7]
        scope_ok=not extras
        if extras:
            st.warning('輪動池外持股：'+ '、'.join(extras)+'。目前 V4.3 僅驗證六檔池，不會替其他ETF產生買賣指令；總帳戶淨槓桿仍沿用原站風控。')
            scope_ok=st.checkbox('確認把這六檔視為獨立存股輪動池，其餘持股不參與本次輪轉',key='v43_scope')
        req=[f'{m}_{x}' for m in M for x in ('price_s','volume_s','delta_ratio','speed','ret','score_change')]
        complete=bool(np.isfinite(s.loc[when,req].to_numpy(float)).all() and not ma.loc[when,[f'etf_{m}_gap' for m in M[:2]]].isna().any())
        frozen=pd.Timestamp(today) in freeze or when in freeze
        last,n,reason=rotation_history(context['journal'],today)
        allow,why=permitted(last,n,today)
        # Real-world plan is reviewed after a completed signal; not an assertion
        # that a later fill will reproduce the historical opening-price result.
        st.write(f"本月可用預算 **{max(0,context['budget']):,.0f} 元** · 已記錄輪轉日 {n if n is not None else '未知'} · {why}")
        checked=st.checkbox('已核對券商實際持股、未設質部位、現金與完整交易日誌（含尚未成交委託）',key='v43_confirm')
        blocks=personal_blocks(context,cl.index[-1].date(),when.date(),today,complete=complete,frozen=frozen,scope_ok=scope_ok,checked=checked)
        if reason:blocks.append(reason)
        budget=st.number_input('本次擬用新增資金（元）',min_value=0.,max_value=float(max(0,context['budget'])),value=float(max(0,context['budget'])),step=1000.,key='v43_real_budget') if context['budget']>0 else 0.
        if context['budget']<=0: st.caption('本月無可用新增資金；如家庭風控通過，仍可檢查輪轉。')
        if blocks:
            st.error('個人操作預案暫停')
            for b in dict.fromkeys(blocks):st.write('• '+b)
            metrics_panel(mark,w.loc[when].to_numpy())
            st.caption('未產生買賣金額。可切換歷史情境練習檢視策略。')
            return
        # Extra household overlay: reserve and actual free holdings, conservative
        # live protection. Symbol caps apply within this six-ETF investment pool.
        res=plan(mark,free,budget,w.loc[when],g.loc[when],rotate=allow,operational=True,bond_floor=max(0.,.10*(mark.sum()+budget)))
        limit=context['stage_cap']*(context['net_equity']*10000+budget-res['fee'])
        combined=context['global_exposure']*10000+res['after_exposure']-res['before_exposure']
        if combined>limit+1e-6:
            st.error('預估操作後帳戶淨槓桿可能超過原站生命週期上限；不產生預案。');metrics_panel(mark,w.loc[when].to_numpy());return
        st.warning('待人工複核，並非即時訊號：若非回測的W-THU首個交易日開盤、執行價格或資料有變，績效與研究不等同。')
        show_result(res,when,'personal')
    with st.expander('參數來源與歷史參考'):
        p=pd.read_csv(Path(__file__).parent/'reference.csv').iloc[0]
        st.write(f"2021/12/20–2026/12/18：CAGR {p.full_cagr:.2%}、MDD {p.full_mdd:.2%}、正二實際平均 {p.full_lever_mean:.2%}、平均每年輪轉 {p.full_rotations_per_year:.1f} 次。")
        st.caption('DOE歷史近鄰候選；個人家庭閘門與凍結限制是新增安全覆蓋層，尚未獨立回測；不保證績效或回撤。')
