"""Phase 3.6 guided research UI; reads validated public evidence and optional risk status."""
from datetime import date, timedelta
import numpy as np
import pandas as pd
from .etf_v43 import smart_rotation as s, bridge as b, joint_vintage as j
from .etf_v43.v43_execution import planner as p

LATEST='最新聯合週封存（前瞻）'
HIST='歷史行情封存（獨立研究）'
def render(model,today,metrics,*,st=None,now=None):
    if st is None:import streamlit as st
    now=pd.Timestamp.now(tz='UTC') if now is None else s.time(now)
    st.title('ETF 智慧輪動決策引擎')
    st.caption('Phase 3.6 ｜ V0.24.0 · 三步驟研究：先確認行情，再設定虛構資金，最後比較輪動與風險。')
    st.warning('唯讀研究，不是個人化投資建議。既有 PVD（價格、量能、量差）規則不變；NRS 僅觀察，不參與配置。無實盤訊號、成交股數、交易單、帳本寫入或 LINE 推播。')
    st.subheader('1. 檢查行情與市場位階')
    source=st.radio('行情來源',[LATEST,HIST],horizontal=True,key='smart36_source')
    try:
        if source==LATEST:
            packets,_,fp=j.load();e=s.sealed(packets,fp,now)
        else:
            data,_,fp,_=b.load()
            dates=[str(x.date()) for x in data[2].index[::-1] if x.date()<=now.tz_convert('Asia/Taipei').date()]
            if not dates:st.info('無可選擇的歷史決策日。');return
            chosen=st.selectbox('歷史決策日（不是今日訊號）',dates,key='smart36_date')
            e=s.historical(data,fp,chosen,now)
            st.caption('原始行情封存至 '+str(data[1].index[-1].date())+'；已知資料僅作歷史情境，不代表未來績效。原始 SOX 歷史成交量差異與 00662 分割的來源獨立稽核仍保留；不把歷史結果認為新的前瞻證據。')
    except Exception:
        st.warning('行情封存、交易日曆或原版參考未能核對。暫停情境；請至 Phase 3.5 查看收集狀態。')
        return
    metrics([('資料狀態','暫停' if e.blocks else '研究可用'),('決策日',e.decision or '待封存'),('NRS 使用','僅觀察'),('研究模式','PVD')])
    if e.fingerprint:st.caption('來源：'+e.source+' ｜ 證據指紋 '+e.fingerprint[:16]+(' ｜ 封存 UTC '+e.observed if e.observed else ''))
    # A blocked packet never shows target states or computed allocations.
    if e.rows:
        states={}
        if not e.blocks:
            try:_,_,states=s.target(e)
            except Exception:st.warning('因子計算未能核對；不輸出配置。');return
        st.dataframe(pd.DataFrame([{
            '市場':s.LABELS[r['market']], '價格 S':r['price'], '量能 S':r['volume'],
            '量差比':r['delta'],'量能速度':r['speed'],
            '市場判讀':b.STATE.get(states.get(r['market']),'不判讀'),
            '原型 ETF 20週MA':('低於' if r['gap']<0 else '不低於') if s.finite(r.get('gap')) else '不適用／待核對',
            '資料品質':r.get('quality','歷史封存')
        } for r in e.rows]).round(3),hide_index=True,use_container_width=True)
        with st.expander('查看週／月因子與決策前證據'):
            st.dataframe(pd.DataFrame([{'市場':r['market'],'20週價格Z':r['week_z'],'20月價格Z':r['month_z'],'20週量Z':r['week_volume'],'20月量Z':r['month_volume'],'週報酬':r['ret'],'S變動':r['score_change'],'觀察收盤':r['observed'],'決策開盤':r['open']} for r in e.rows]).round(4),hide_index=True,use_container_width=True)
        st.caption('價格 S、量能 S 各採 20週 65%＋20月 35%；SOX 只調整配置條件，不另設正二 ETF。不把合成 S 當成單一統計標準差。')
    if e.blocks:
        for message in e.blocks:st.info(message)
        st.caption('若要熟悉操作，請自行切換歷史封存；系統不會自動回填或以 probe 充當週封存。')
        return
    st.subheader('2. 設定虛構輪動池')
    st.caption('以下與家庭實際資產分開。初始示範：100萬、原型70%及短債30%；每月6萬。可自訂六檔市值與可輪轉金額。')
    budget=float(st.number_input('本月新增資金（元）',0,1000000000,60000,step=1000,key='smart36_budget'))
    with st.expander('進階：六檔虛構市值及可動用額度'):
        st.caption('可輪轉額度等於虛構未設質、可自由出售的既有持倉；本月新增買入不會立刻拿去輪轉。')
        mark=[];free=[]
        initial=[233333,0,233333,0,233334,300000]
        for i,t in enumerate(p.A):
            c1,c2=st.columns(2)
            with c1:value=int(st.number_input(t+' '+s.TICKERS[t]+' 市值（元）',0,1000000000,initial[i],step=1000,key='smart36_mark_'+t))
            with c2:available=int(st.number_input(t+' 可輪轉額度（元）',0,1000000000,initial[i],step=1000,key='smart36_free_'+t))
            mark.append(value);free.append(available)
        st.caption('調整市值後也請同步調整可輪轉額；可輪轉額不可超過市值。')
    with st.expander('進階：原策略研究參數及輪動紀錄'):
        c1,c2=st.columns(2)
        with c1:
            cap=st.selectbox('正二目標上限（非實際持倉硬上限）',list(b.CAPS),index=2,format_func=lambda x:f'{x:.0%}',key='smart36_cap')
            annual=int(st.number_input('本年已輪轉天數',0,15,0,step=1,key='smart36_annual'))
        with c2:
            step=st.selectbox('單次輪轉上限',list(b.STEPS),index=2,format_func=lambda x:f'{x:.1%}',key='smart36_step')
            has_last=st.checkbox('虛構情境有上次輪轉日',key='smart36_last_yes')
            decision=date.fromisoformat(e.decision)
            last=st.date_input('上次輪轉日',decision-timedelta(days=28),min_value=date(1900,1,1),max_value=decision,key='smart36_last') if has_last else None
        st.caption('沿用既有 2.5 個百分點偏離門檻、28 天冷卻、全年最多15個輪轉日、買0.15%／賣0.25%估算費用、10%債券賣出保留額。改參數只影響此研究，不會更新 Phase 3.5 協議。')
    linked=st.checkbox('唯讀連動目前帳本的風險雷達（選用）',key='smart36_link')
    risk='independent'
    if linked:
        try:
            from .risk import snapshot
            rr=snapshot(model,today);risk=rr['status']
            if not rr.get('configured'):risk='unknown'
            st.write('家庭風控：'+{'ready':'資料檢查通過','warning':'警戒','danger':'危險','unknown':'待核對'}.get(risk,'待核對'))
            if risk!='ready':
                for reason in (rr.get('danger',[])+rr.get('warnings',[])+rr.get('unknown',[])):st.warning(str(reason))
                st.warning('風控未准入，暫停此連動情境。')
            st.caption('僅讀既有狀態，不引用實際持倉、維持率或貸款來替虛構池計算。通過也不表示真實操作安全。')
        except Exception:
            risk='unknown';st.warning('家庭風控資料未能核對，暫停連動情境。')
    confirmed=st.checkbox('確認這是虛構金額，只作研究比較',key='smart36_confirm')
    st.subheader('3. 比較配置、成本與壓力情境')
    try:q=s.compare(e,mark,free,budget,confirmed=confirmed,cap=cap,step=step,last=last,annual=annual,risk=risk)
    except (ValueError,ArithmeticError,AssertionError) as err:
        st.warning('情境未通過核對：'+str(err));return
    if q['blocks']:
        for reason in q['blocks']:st.info(reason)
        return
    st.caption('市場目標沿用 PVD；低位且價量確認時原型才可能從較高 S 市場移向較低 S 市場。正二新增須原型低於20週MA，輪轉新增正二僅由可動用短債出資；不會因 MA 轉正而強制賣出。')
    st.info('輪轉頻率：'+q['rotation_reason']+'。' if q['rotation_allowed'] else '只呈現新增資金情境：'+q['rotation_reason']+'。')
    cols={'目前比重%': np.asarray(mark)/sum(mark)*100 if sum(mark)>0 else [None]*6,
          'PVD 規則目標%（MA前）':q['raw']*100}
    for name,res in q['results'].items():
        cols[name+'｜本月新增分配（元）']=res['monthly']
        cols[name+'｜期末比重%']=res['after']/res['after'].sum()*100
    frame=pd.DataFrame({'ETF':[t+' '+s.TICKERS[t] for t in p.A],**cols})
    st.dataframe(frame.round(2),hide_index=True,use_container_width=True)
    st.caption('金額是虛構新增資金扣估算買入費後的分配，非交易清單；兩情境均由同一組合出發。目標不等於實際配置。')
    chart=pd.DataFrame({name:res['after']/res['after'].sum()*100 for name,res in q['results'].items()},index=p.A)
    st.bar_chart(chart,use_container_width=True)
    st.caption('各 ETF 期末虛構配置（%），不是實際買賣訊號。')
    st.dataframe(pd.DataFrame([{'情境':name,'估算費用（元）':res['fee'],'輪轉金額（元）':res['rotation'],'期末正二比重%':res['lever_weight']*100,
                         '股票等效曝險%':res['exposure']*100,'短債比重%':res['bond_weight']*100,'短債市值（元）':res['after'][p.B]} for name,res in q['results'].items()]).round(2),hide_index=True,use_container_width=True)
    for name,res in q['results'].items():
        if res['lever_weight']>cap+1e-8:st.warning(name+'：實際正二比重超過研究目標上限；既有持倉及市場漂移可能使目標無法立即達成。')
        if res['after'][p.B]<q['floor']-1e-6:st.warning(name+'：低於研究債券保留額；規則不強制補足，不代表安全。')
    if q['rotation_allowed']:
        st.caption('輪轉結果：'+q['results']['新增資金＋輪轉']['reason']+'。')
    st.write('**同時下跌壓力比較**')
    bond=st.slider('短債同步跌幅（假設 %）',0,20,2,key='smart36_bond_shock')/100
    scenarios={'目前虛構池':s.stress(mark,bond)}
    scenarios.update({name:s.stress(res['after'],bond) for name,res in q['results'].items()})
    st.dataframe(pd.DataFrame([{'股票跌幅':f'-{a["shock"]:.0%}',**{name: None if rs[i]['loss_pct'] is None else round(-rs[i]['loss_pct']*100,2) for name,rs in scenarios.items()}} for i,a in enumerate(next(iter(scenarios.values())))]),hide_index=True,use_container_width=True)
    st.caption('表為各情境一次性損益率（%），非預測：原型同跌、正二近似2倍單次跌幅、短債同步承受指定跌幅。未模擬每日重設、匯率、追繳及流動性，不是維持率或實盤回撤。')
