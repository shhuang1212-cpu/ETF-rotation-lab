"""Research dashboard. No ledger inputs/writes; no API or order execution."""
from datetime import datetime,timezone
import pandas as pd
import streamlit as st
from .etf_v43 import factor_doe as d, nrs_vintage as v, nrs_research as n
from .etf_v43.v43_execution import history as h

LABELS={'P':'價格','PV':'價格＋量能','PD':'價格＋量差','PVD':'原 V4.3.1 價量＋量差'}
METRICS={'cagr':'年化報酬（百分點）','mdd':'最大回撤（百分點；正值改善）',
         'calmar':'Calmar','days':'輪轉日數','fees':'費稅（元）',
         'turnover':'區間累計賣出比例（百分點）','peak':'最高正二實際市值占比（百分點）'}
def pct(x):return f'{100*x:.2f}%'

def render(now=None):
    st.title('四因子策略 DOE 與樣本外驗證')
    st.caption('Phase 3.5｜價格錨點・量能／量差消融・NRS 前瞻協議與樣本追蹤')
    st.warning('唯讀研究。歷史行情重播不是全新樣本外績效；前瞻樣本不足不估計四週目標反應；不輸出 NRS 完整策略績效、勝率、正式訊號或交易清單。')
    now=now or datetime.now(timezone.utc)
    try:
        curves,details,rank,fp=d.historic()
        records=v.load()
        ready=d.readiness(records,now)
    except (ValueError,KeyError,TypeError,ArithmeticError,AssertionError,OSError):
        st.error('研究資料或原版逐日對帳未通過，暫停 DOE 顯示及匯出。')
        return
    a,b,c,e=st.columns(4)
    a.metric('歷史消融已跑','4 / 8 組')
    b.metric('NRS 前瞻候選市場日',str(len(ready['eligible'])))
    c.metric('協議起始後候選市場日',str(len(ready['prospective'])))
    e.metric('已驗證 NRS 組績效','0 / 4 組')
    st.caption('同市場日首筆計數，三個市場不能視作三個獨立交易樣本。正式使用全部關閉。')
    t1,t2,t3,t4,t5=st.tabs(['歷史消融與策略曲線','DOE 主效應與交互作用','NRS 前瞻資料進度','固定協議與准入','前瞻績效追蹤 3.5C'])
    with t1:
        st.subheader('同資金、同六檔、同執行規則')
        st.caption('2021-12-20～2026-12-18｜初始 100 萬、每月 6 萬；訓練切點 2024-12-31，後段 2025–2026 已被先前策略研究使用，僅為歷史分段對照。')
        rows=[]
        for idx,k in enumerate(rank):
            train,later=details[k]
            full=h.metrics(curves[k])
            rows.append({'方案':k,'因子':LABELS[k],'訓練 Calmar 排序':idx+1,'前段年化':pct(train['cagr']),
              '後段年化':pct(later['cagr']),'全期年化':pct(full['cagr']),'全期 MDD':pct(full['mdd']),
              '全期輪轉日':full['rotations'],'全期費稅':f"NT$ {full['fees']:,.0f}",'期末模擬資產':f"NT$ {full['nav']:,.0f}",
              '後段正二最高實際占比':pct(later['peak'])})
        st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
        st.caption('PVD 與原 V4.3.1 每日淨值、費用、部位及輪轉紀錄皆核對一致；若前段排名優勢在後段消失，不代表優化成功。')
        st.subheader('時間加權累積報酬（排除新增本金影響）')
        series=pd.DataFrame({k:100*(curves[k].unit-1) for k in ('P','PV','PD','PVD')})
        st.line_chart(series,use_container_width=True)
        st.subheader('回撤路徑（%）')
        st.line_chart(pd.DataFrame({k:100*curves[k].drawdown for k in ('P','PV','PD','PVD')}),use_container_width=True)
        st.caption('P、PV、PD 曲線可能完全重疊；相同實際成交結果不是三份獨立證據。')
        export=pd.DataFrame([{**{'arm':k,'segment':name},**details[k][i]} for k in rank for i,name in enumerate(('prior_2024','later_retrospective_2025_2026'))])
        st.download_button('匯出歷史 DOE 指標 CSV',export.to_csv(index=False).encode('utf-8-sig'),'wealth_os_doe_historical.csv','text/csv',key='doe35_hist')
    with t2:
        st.subheader('量能、量差與交互作用')
        part=st.radio('歷史對照區間',['前段（截至2024）','後段（2025–2026，歷史）'],horizontal=True,key='doe35_seg')
        rows=d.effects(details,int(part=='後段（2025–2026，歷史）'))
        display=[]
        for r in rows:
            key=r['metric'];scale=100 if key in ('cagr','mdd','turnover','peak') else 1
            display.append({'指標':METRICS[key],'量能 V 主效應':round(r['volume']*scale,4),
              '量差 D 主效應':round(r['delta']*scale,4),'V × D 交互作用':round(r['interaction']*scale,4)})
        st.dataframe(pd.DataFrame(display),hide_index=True,use_container_width=True)
        st.caption('V 主效應 = [(PV−P)+(PVD−PD)]/2；D 主效應 = [(PD−P)+(PVD−PV)]/2。交互作用 = PVD−PV−PD+P。MDD 以負值表示，改善為正。這是固定歷史差值，不是因果推論或有統計顯著性的結論。')
        st.info('NRS 的主效應與 NRS 交互作用：尚不可估。不得用 Phase 3.3 的回補 NRS 或 V4.3.1 舊新聞代理替代。')
    with t3:
        st.subheader('每日先收集、週資料另行核對')
        summary=[]
        for ticker in v.TICKERS:
            first=[r for r in ready['first'] if r['ticker']==ticker]
            eligible=[r for r in ready['eligible'] if r['ticker']==ticker]
            prospective=[r for r in ready['prospective'] if r['ticker']==ticker]
            latest=first[-1] if first else {}
            summary.append({'代理':ticker,'首次市場日':len(first),'候選市場日':len(eligible),
                 '協議起始後候選':len(prospective),'最後首筆市場日':latest.get('as_of_date','尚無'),
                 '該首筆品質':latest.get('data_quality','尚無'),'該首筆日曆':latest.get('session_status','尚無')})
        st.dataframe(pd.DataFrame(summary),hide_index=True,use_container_width=True)
        st.caption('協議起始 2027-01-01 UTC，設計之前收集的候選僅供管線試跑；不是新驗證樣本。聯合行情收集維持原規則；新「前瞻績效追蹤 3.5C」分頁檢查成熟窗口與固定研究門檻。')
        if ready['groups']:
            groups=[]
            for key,items in sorted(ready['groups'].items()):
                version,config,code,calendar=key
                groups.append({'模型':version,'設定 SHA256':config,'程式 SHA256':code,'日曆版本':calendar,'候選市場日':len(items)})
            st.dataframe(pd.DataFrame(groups),hide_index=True,use_container_width=True)
        if len(ready['eligible'])==0:st.info('尚無前瞻候選；保留空值，不以歷史資料填補。')
        from .joint_vintage_ui import render as joint_render
        joint_render(st,records,now)
    with t4:
        st.subheader('預先登記 2³ 因子組合（價格 P 固定）')
        st.dataframe(pd.DataFrame([{'方案':name,'價格 P':True,'量能 V':vol,'量差 D':delta,'NRS N':news,
             '狀態':'預登記／不執行' if news else '原始行情歷史重播'} for name,vol,delta,news in d.ARMS]),
             hide_index=True,use_container_width=True)
        st.dataframe(pd.DataFrame([
            {'項目':'價格 P','規則':'原始 20週65%＋20月35%；低 ≤ −1.2、高 ≥ 1.8；保留週價穩定與高位停滯原規則。'},
            {'項目':'量能 V','規則':'量能 S ≤ 0.5 為縮量候選；≥ 0.5 為擴量候選；週價方向條件不變。'},
            {'項目':'量差 D','規則':'量差比及速度均負／均正；若 V 亦開啟則須同時符合 V、D。'},
            {'項目':'NRS N','規則':'只允許同市場日首筆、收盤一致、決策開盤前已見、原品質 PASS 且 BOTTOM_CONFIRMED 的低位閘門；不覆蓋風險退出。'},
            {'項目':'共用資金規則','規則':'原型70%、正二目標上限15%（非市值硬上限），正二買入需前20週均線閘門；新增資金優先、債券供輪轉、單次10%、冷卻28天、年≤15輪轉日。'},
            {'項目':'共同交易摩擦','規則':'買0.15%、賣0.25%，實際六檔封存開收價，既有休市／分割凍結日不交易。'},
            {'項目':'真正前瞻','規則':'從2027起同一模型／設定／程式及日曆版本；完整相同決策週為分母；缺值不可補零或用後續回補，NRS 不足時不評分；配對四週前瞻報酬觀察完整才納入。'},
            {'項目':'研究限制','規則':'本版新增前瞻價量封存收集，但未驗證交易後結果及實盤風控。不調參、不自動升級、不觸發 LINE 或交易。'}
        ]),hide_index=True,use_container_width=True)
        st.caption('協議 '+d.PROTOCOL+'｜封存行情 SHA256 '+fp)

    with t5:
        from .prospective_doe_ui import render as prospective_render
        prospective_render(st,records,now)
