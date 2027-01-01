"""Phase 3.6A guided read-only UX. All calculations use unchanged Phase 3.6 engine."""
from datetime import date, timedelta
from html import escape
import numpy as np
import pandas as pd
from .etf_v43 import smart_rotation as s, bridge as b, joint_vintage as j
from .etf_v43 import smart_rotation_explain as x
from .etf_v43.v43_execution import planner as p

LATEST='最新聯合週封存（前瞻）'
HIST='歷史行情封存（獨立研究）'
CSS="""<style>
.sr-card{border:1px solid #354659;background:#1b2938;color:#eef4fc;padding:15px;border-radius:12px;min-width:0;overflow-wrap:anywhere}
.sr-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:10px;margin:.5rem 0 1rem}
.sr-small{color:#bfcedf;font-size:.86rem;line-height:1.5}
.sr-title{font-size:1rem;font-weight:650;margin-bottom:5px}
.sr-value{font-size:1.35rem;font-weight:700;line-height:1.3;margin:4px 0 7px}
.sr-cash{display:grid;grid-template-columns:minmax(150px,1fr) minmax(240px,2fr);align-items:center;gap:18px;margin:10px 0}
.sr-donut{width:min(100%,174px);aspect-ratio:1;border-radius:50%;margin:auto;display:grid;place-items:center}
.sr-donut-inner{width:70%;height:70%;border-radius:50%;background:#1b2938;color:#fff;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center;font-size:.85rem}
.sr-legend{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:5px 10px;align-items:center;font-variant-numeric:tabular-nums;font-size:.9rem}
.sr-legend>div{min-width:0;overflow-wrap:anywhere}
.sr-dot{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:middle}
.sr-track{height:27px;display:flex;border-radius:6px;overflow:hidden;background:#101b27;margin:5px 0}
.sr-seg{height:100%;min-width:0}
.sr-mixline{margin:14px 0}
.sr-mixlabels{display:flex;flex-wrap:wrap;gap:5px 13px;color:#d5e1ed;font-size:.87rem}
@media(max-width:600px){.sr-cash{grid-template-columns:1fr}.sr-legend{font-size:.86rem}.sr-card{padding:12px}.sr-cards{grid-template-columns:1fr}}
</style>"""

def money(v):return f'NT$ {v:,.0f}'
def pct(v):return f'{v:.1%}'
def pp(v):return ('增加 '+f'{v:.2f}' if v>1e-8 else '降低 '+f'{-v:.2f}' if v<-1e-8 else '不變（0.00）')+' 個百分點'

def market_html(rows):
    cards=[]
    for r in rows:
        cards.append(f'<div class="sr-card"><div class="sr-title">{escape(r["market"])}</div>'
            f'<div class="sr-value">{escape(r["state"])}</div><div class="sr-small">價格 S：{r["price"]:+.3f} ｜ {escape(r["ma"])}</div>'
            f'<div>{escape(r["lever"])}</div><div class="sr-small">{escape(r["why"])}</div></div>')
    return '<div class="sr-cards">'+''.join(cards)+'</div>'

def cash_html(a):
    active=[r for r in a['entries'] if r['amount']>1e-8]
    if not active:return '<div class="sr-card">本次新增金額為 0，無資金分配圖。</div>'
    stops=[];start=0.
    for i,r in enumerate(active):
        end=100. if i==len(active)-1 else start+100*r['share']
        stops.append(f'{r["color"]} {start:.10f}% {end:.10f}%');start=end
    css='conic-gradient('+','.join(stops)+')'
    desc='、'.join(r['ticker']+' '+pct(r['share']) for r in active)
    legend=''.join(f'<div><span class="sr-dot" style="background:{r["color"]}"></span>{escape(r["ticker"]+" "+r["label"])}</div>'
                   f'<div>{money(r["amount"])}</div><div>{pct(r["share"])}</div>' for r in active)
    return (f'<div class="sr-card"><div class="sr-title">新增資金分配（扣除估算買入費後）</div>'
            f'<div class="sr-cash"><div class="sr-donut" role="img" aria-label="{escape(desc,quote=True)}" style="background:{css}">'
            f'<div class="sr-donut-inner"><div>虛構投入試算</div><strong>{money(a["invested"])}</strong></div></div>'
            f'<div class="sr-legend">{legend}</div></div>'
            f'<div class="sr-small">新增預算 {money(a["budget"])} ｜ 估算買入費 {money(a["cash_fee"])}。百分比以扣費後投入金額為分母；零分配標的列在明細。</div></div>')

def mix_html(cases):
    lines=[]
    for c in cases:
        name=escape(c['name']);mix=c['mix']
        if mix is None:
            lines.append(f'<div class="sr-mixline"><strong>{name}</strong><div class="sr-small">尚無持倉，無配置比重。</div></div>');continue
        desc='、'.join(label+' '+pct(value) for label,value,_ in mix)
        bars=''.join(f'<div class="sr-seg" style="width:{value*100:.10f}%;background:{color}"></div>' for _,value,color in mix)
        labels=''.join(f'<span><span class="sr-dot" style="background:{color}"></span>{escape(label)} {pct(value)}</span>' for label,value,color in mix)
        lines.append(f'<div class="sr-mixline"><strong>{name}</strong><div class="sr-track" role="img" aria-label="{escape(desc,quote=True)}">{bars}</div><div class="sr-mixlabels">{labels}</div></div>')
    return '<div class="sr-card"><div class="sr-title">配置前後比較</div>'+''.join(lines)+'<div class="sr-small">每一列各自以該情境資產總額為分母（100%），不疊加兩種方案。百分比經四捨五入。</div></div>'

def render(model,today,metrics,*,st=None,now=None):
    if st is None:import streamlit as st
    now=pd.Timestamp.now(tz='UTC') if now is None else s.time(now)
    st.markdown(CSS,unsafe_allow_html=True)
    st.title('ETF 智慧輪動決策引擎')
    st.caption('Phase 3.6A｜V0.24.1 · 選行情 → 設定資金 → 看比較')
    st.info('這是唯讀研究沙盒。解讀來自固定規則，不使用生成式 AI 預測，不是個人化投資建議。所有資金、配置與風險皆為虛構研究；NRS 僅觀察。')
    st.subheader('1. 市場現在處於什麼位置？')
    source=st.radio('選擇行情來源',[LATEST,HIST],horizontal=True,key='smart36_source')
    try:
        if source==LATEST:
            packets,_,fp=j.load();e=s.sealed(packets,fp,now)
        else:
            data,_,fp,_=b.load()
            dates=[str(y.date()) for y in data[2].index[::-1] if y.date()<=now.tz_convert('Asia/Taipei').date()]
            if not dates:st.info('無可選擇的歷史決策日。');return
            chosen=st.selectbox('歷史決策日（不是今日訊號）',dates,key='smart36_date')
            e=s.historical(data,fp,chosen,now)
            st.warning('歷史情境｜'+chosen+'，不是今日操作訊號。')
    except Exception:
        st.warning('行情證據未能核對，暫停研究。請到 Phase 3.5 檢查資料進度；或明確選擇歷史情境練習。')
        return
    if e.blocks:
        metrics([('資料狀態','等待／暫停'),('決策日',e.decision or '待封存')])
        for message in e.blocks:st.info(message)
        st.caption('想先熟悉操作？上方切換「歷史行情封存（獨立研究）」即可；不會自動回填舊資料，也不用強制重跑排程。')
        if e.fingerprint:
            with st.expander('資料來源與證據'):st.caption(e.source+' ｜ '+e.fingerprint[:16])
        return
    try:raw,gate,states=s.target(e)
    except Exception:st.warning('因子計算未能核對；不輸出配置。');return
    st.caption(('歷史研究可用' if source==HIST else '前瞻週封存研究可用')+' ｜ 決策日 '+str(e.decision)+' ｜ NRS 僅觀察')
    rows=x.market_view(e,raw,gate,states)
    st.markdown(market_html(rows),unsafe_allow_html=True)
    st.caption('價格 S 越低，代表相對自身歷史的價格位階越低，不等於估值便宜；20週MA是20週均線。')
    eligible=[r['market'] for i,r in enumerate(rows[:2]) if raw[p.L[i]]>1e-10 and gate[i]]
    st.write('**正二新增條件：** '+('、'.join(eligible)+'的研究條件成立，仍須核對資金限制。' if eligible else '本次沒有市場同時滿足正二目標與20週均線條件。'))
    with st.expander('查看價量數據與資料來源'):
        st.dataframe(pd.DataFrame([{
            '市場':s.LABELS[r['market']],'價格 S':r['price'],'量能 S':r['volume'],'量差比':r['delta'],'量能速度':r['speed'],
            '市場判讀':b.STATE.get(states.get(r['market']),'不判讀'),'原型 ETF 20週MA':('低於' if r['gap']<0 else '不低於') if s.finite(r.get('gap')) else '不適用／待核對',
            '資料品質':r.get('quality','歷史封存')} for r in e.rows]).round(3),hide_index=True,use_container_width=True)
        st.dataframe(pd.DataFrame([{'市場':r['market'],'20週價格Z':r['week_z'],'20月價格Z':r['month_z'],'20週量Z':r['week_volume'],'20月量Z':r['month_volume'],'週報酬':r['ret'],'S變動':r['score_change'],'觀察收盤':r['observed'],'決策開盤':r['open']} for r in e.rows]).round(4),hide_index=True,use_container_width=True)
        st.caption('價格與量能各採20週65%＋20月35%。合成 S 不是單一標準差。原版 SOX 成交量差異及00662分割來源稽核維持；NRS 不參與 PVD 判讀。')
        st.caption('來源：'+e.source+' ｜ 證據指紋 '+e.fingerprint[:16]+(' ｜ 封存 UTC '+e.observed if e.observed else ''))
    st.subheader('2. 這個月想試算多少資金？')
    budget=float(st.number_input('本月新增資金（元）',0,1000000000,60000,step=1000,key='smart36_budget'))
    with st.expander('調整虛構持倉與可動用額（選用）'):
        st.caption('預設示範100萬、原型70%及短債30%。可輪轉額度是未設質且可出售的既有虛構持倉。本月新增買入不會立即拿去輪轉。')
        mark=[];free=[]
        initial=[233333,0,233333,0,233334,300000]
        for i,t in enumerate(p.A):
            c1,c2=st.columns(2)
            with c1:v=int(st.number_input(t+' '+s.TICKERS[t]+' 市值（元）',0,1000000000,initial[i],step=1000,key='smart36_mark_'+t))
            with c2:f=int(st.number_input(t+' 可輪轉額度（元）',0,1000000000,initial[i],step=1000,key='smart36_free_'+t))
            mark.append(v);free.append(f)
        st.caption('修改市值時，請同步核對可動用額；可動用額不可高於市值。')
    metrics([('虛構持倉總額',money(sum(mark))),('本月新增金額',money(budget))])
    with st.expander('進階：規則、輪轉紀錄與風控（選用）'):
        c1,c2=st.columns(2)
        with c1:
            cap=st.selectbox('正二目標上限（非實際持倉硬上限）',list(b.CAPS),index=2,format_func=lambda v:f'{v:.0%}',key='smart36_cap')
            annual=int(st.number_input('本年已輪轉天數',0,15,0,step=1,key='smart36_annual'))
        with c2:
            step=st.selectbox('單次輪轉上限',list(b.STEPS),index=2,format_func=lambda v:f'{v:.1%}',key='smart36_step')
            has_last=st.checkbox('虛構情境有上次輪轉日',key='smart36_last_yes')
            decision=date.fromisoformat(e.decision)
            last=st.date_input('上次輪轉日',decision-timedelta(days=28),min_value=date(1900,1,1),max_value=decision,key='smart36_last') if has_last else None
        st.caption('偏離門檻2.5個百分點、冷卻28天、每年最多15個輪轉日；買0.15%／賣0.25%估算費；債券賣出保留額10%。不修改 Phase 3.5 研究協議。')
        linked=st.checkbox('唯讀連動目前帳本的風險雷達（選用）',key='smart36_link')
        st.caption('選用連動只讀風控狀態，不以真實持倉、貸款、維持率計算虛構池；通過也不保證真實交易安全。')
    risk='independent'
    if linked:
        try:
            from .risk import snapshot
            rr=snapshot(model,today);risk=rr['status'] if rr.get('configured') else 'unknown'
            if risk!='ready':
                st.warning('家庭風控未准入，暫停連動情境。')
                for reason in (rr.get('danger',[])+rr.get('warnings',[])+rr.get('unknown',[])):st.warning(str(reason))
            else:st.caption('唯讀家庭風控：資料檢查通過，不代表交易安全。')
        except Exception:risk='unknown';st.warning('家庭風控資料未能核對，暫停連動情境。')
    confirmed=st.checkbox('確認這是虛構金額，只作研究比較',key='smart36_confirm')
    if not confirmed:
        st.info('勾選上方確認，即可查看資金分配、配置差異和壓力測試。')
        return
    invalid=[t for i,t in enumerate(p.A) if free[i]>mark[i]]
    if invalid:
        st.warning('可動用額超過虛構市值：'+'、'.join(invalid)+'。請展開「調整虛構持倉與可動用額」修正。');return
    try:q=s.compare(e,mark,free,budget,confirmed=confirmed,cap=cap,step=step,last=last,annual=annual,risk=risk)
    except (ValueError,ArithmeticError,AssertionError) as err:
        st.warning('情境未通過核對：'+str(err));return
    if q['blocks']:
        for reason in q['blocks']:st.info(reason)
        return
    st.subheader('3. 看懂這次資金配置與輪動差異')
    # Stress assumption still selectable; default unchanged. Kept collapsed so the
    # common path needs only source, amount and explicit confirmation.
    with st.expander('調整壓力測試假設（選用）'):
        bond=st.slider('短債同步跌幅（假設 %）',0,20,2,key='smart36_bond_shock')/100
    a=x.summary(mark,budget,q,bond)
    metrics([('新增資金主要流向',a['dest']),('輪動情境',a['rotation']),('本次投入（扣費後）',money(a['invested']))])
    st.write('**分配原因：** '+a['reason'])
    st.write('**輪動原因：** '+a['rotation_why'])
    if a['diff'] is not None:
        diff=a['diff']
        st.write('**與僅新增資金相比：** 正二比重 '+pp(diff['lever_pp'])+'，股票等效曝險 '+pp(diff['exposure_pp'])+'，短債比重 '+pp(diff['bond_pp'])+'。')
        st.caption('既有部位輪轉金額 '+money(diff['rotation'])+' ｜ 額外估算費用 '+money(diff['fee'])+'。不因此判定哪個方案較好。')
        st.caption('股票等效曝險將正二市值按2倍計入，僅衡量虛構池對股票的敏感度，不是家庭貸款槓桿。')
        if diff['rotation']<=1e-7:st.caption('頻率檢查通過，不代表一定會輪動。本次沒有既有部位輪轉。')
    else:st.caption('輪轉頻率限制未通過，只提供新增資金情境；不虛構第二組結果。')
    st.markdown(cash_html(a),unsafe_allow_html=True)
    st.markdown(mix_html(a['cases']),unsafe_allow_html=True)
    # Important warnings stay outside detail expanders.
    for name,res in q['results'].items():
        if res['lever_weight']>cap+1e-8:st.warning(name+'：期末正二比重仍超過研究目標上限；不能把目標當硬上限。')
        if res['after'][p.B]<q['floor']-1e-6:st.warning(name+'：短債低於研究賣出保留額；不足不會強制補足。')
    st.write('**如果股市一起下跌，兩種方案差多少？**')
    frame=pd.DataFrame([{'股票假設跌幅':f'-{r["shock"]:.0%}',**{c['name']: '無持倉' if c['stress'][i]['loss_pct'] is None else f'-{c["stress"][i]["loss_pct"]:.2%}' for c in a['cases']}} for i,r in enumerate(a['cases'][0]['stress'])])
    st.dataframe(frame,hide_index=True,use_container_width=True)
    if a['diff'] is not None and a['diff']['shock_pp'] is not None:
        v=a['diff']['shock_pp']
        st.caption('股市下跌20%情境：輪動方案相較僅新增資金的損失率'+('增加 '+f'{v:.2f} 個百分點' if v>1e-8 else '降低 '+f'{-v:.2f} 個百分點' if v<-1e-8 else '相同（四捨五入）')+'；不是預測績效。')
    st.caption(f'同步單次跌幅假設：原型1倍、正二近似2倍、短債同跌{bond:.0%}。不含每日重設、匯率、追繳及流動性；不是維持率或真實回撤。')
    st.write('**下一個完整封存週要觀察什麼？**')
    for r in rows:st.write('・'+r['market']+'：'+r['next'])
    st.caption('只觀察已核對的週行情；NRS 尚未通過前瞻准入，不參與配置。研究比較沒有選優、實盤訊號、交易單或帳本寫入。')
    with st.expander('查看六檔 ETF 與成本明細'):
        cols={'目前比重%':np.asarray(mark)/sum(mark)*100 if sum(mark)>0 else [None]*6,'PVD 規則目標%（MA前）':q['raw']*100}
        # Naturally aligned, no second copy of the identical monthly allocation.
        cols['本月新增分配（元）']=q['results'][x.A]['monthly']
        for name,res in q['results'].items():
            cols[name+'｜期末比重%']=res['after']/res['after'].sum()*100
        st.dataframe(pd.DataFrame({'ETF':[t+' '+s.TICKERS[t] for t in p.A],**cols}).round(2),hide_index=True,use_container_width=True)
        st.dataframe(pd.DataFrame([{'情境':name,'估算費用（元）':res['fee'],'輪轉金額（元）':res['rotation'],'期末正二比重%':res['lever_weight']*100,'股票等效曝險%':res['exposure']*100,'短債比重%':res['bond_weight']*100,'短債市值（元）':res['after'][p.B]} for name,res in q['results'].items()]).round(2),hide_index=True,use_container_width=True)
        st.caption('兩方案都從同一組合開始。金額為扣估算費後的虛構研究分配，非成交清單。等效曝險=（原型市值＋2×正二市值）／情境總市值；不代表家庭負債槓桿。')
        st.caption('既有原型70%規則及低位確認時的市場傾斜、正二MA閘門與債券資金來源維持不變。')
