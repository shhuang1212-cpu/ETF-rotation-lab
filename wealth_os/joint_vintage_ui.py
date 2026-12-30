"""Joint evidence guide within the existing Phase 3.5 progress tab."""
import pandas as pd
from .etf_v43 import joint_vintage as j

def render(st,nrs,now):
    st.subheader('聯合週行情封存｜Phase 3.5B')
    st.caption('先收集，再核對，再驗證。沿用原始策略與九個行情來源；不發送交易指令，不修改帳本。')
    st.write('**1. 首次試跑**：在 GitHub Actions 的 Wealth OS Joint Weekly Capture 選 main → probe。只核對來源，不新增檔案。')
    st.write('**2. 自動封存**：台股 W-THU 週首個交易日開盤前，保存三市場完整週價量、六檔 ETF 還原價及來源版本。缺漏或逾時就不封存。')
    st.write('**3. 累積前瞻證據**：只配對相同市場日、同收盤、決策前已收集的首次 NRS；後續四週開盤價必須來自同一個後續行情版本。')
    try:
        packets,_,_=j.load()
    except Exception:
        st.warning('聯合行情封存完整性未通過，暫停進度計算。')
        return
    if not packets:
        st.info('尚無聯合週行情封存。安裝工作流程後先試跑；不以歷史或虛構資料填補。')
    try:
        result=j.coverage(packets,nrs,now)
    except Exception:
        st.metric('已封存週行情',str(len(packets)))
        st.warning('交易日曆或證據未能核對；覆蓋率與准入保留待核對。')
        return
    rows=result['rows'];outcomes=result['outcomes']
    a,b,c=st.columns(3)
    a.metric('已封存週行情',str(len(packets)))
    b.metric('前瞻 NRS 配對市場週',str(sum(x['weeks'] for x in result['groups'])))
    c.metric('完整四週窗口',str(len(outcomes)))
    st.caption(f"協議起始後已到開盤的應有週：{len(result['expected'])}；有效配對市場週：{sum(x['weeks'] for x in result['groups'])}；可觀察四週窗口：{len(outcomes)}。正式績效及訊號均關閉。")
    if rows:
        st.dataframe(pd.DataFrame([{'週末':x['week_end'],'決策日':x['decision_date'],'市場':x['market'],'前週市場日':x['market_date'],'價格 S':x['price_s'],'量能 S':x['volume_s'],'NRS 核對':x['reason'],'四週窗口':x['week_end'] in outcomes} for x in rows]),hide_index=True,use_container_width=True)
    if result['groups']:
        st.dataframe(pd.DataFrame([{'同配置群組':x['group'],'市場':x['market'],'配對週':x['weeks'],'應有週':x['expected'],'覆蓋率':f"{x['coverage']:.1%}",'完整四週窗口':x['outcome_windows'],'成熟低位機會':x['low_opportunities_matured'],'最低研究門檻':x['engineering_threshold']} for x in result['groups']]),hide_index=True,use_container_width=True)
    st.caption('最低門檻逐市場、同版本：26 配對週、80% 覆蓋、26 完整四週觀察及 8 次成熟低位機會。跨版本不合併；不自動開放回測或交易。')
