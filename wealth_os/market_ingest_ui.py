"""Read-only market ingestion page; explicit fetch, not automatically refreshed."""
from datetime import datetime,timezone
import pandas as pd
import streamlit as st
from .etf_v43 import market_ingest as m
from .etf_v43 import bridge as b

KEY='phase32_market_candidate'
def render(now=None):
    st.title('行情更新與資料品質')
    st.caption('Phase 3.2｜公開行情擷取・獨立候選版本・資料品質閘門')
    st.warning('此區是研究候選資料，不是即時買賣訊號。任何來源未通過皆不生成候選分數或匯出；不修改原 V4.3.1 歷史、不寫入家庭帳本、不交易或推播。')
    try:
        old,fp=m.archived()
        for t in m.INDEX:
            for period in ('weekly','monthly'):m.baseline_check(t,period)
    except (ValueError,OSError,ArithmeticError,KeyError,TypeError) as exc:
        st.error('原封存基準未通過驗證，停止更新。');return
    st.subheader('原封存基準｜九個行情序列')
    st.dataframe(pd.DataFrame([{'標的':t,'行情來源口徑':m.SOURCES[t],'原封存末日':str(old[t].index[-1].date()),'用途':'市場價量訊號' if t in m.INDEX else 'ETF 還原價校驗'} for t in m.SYMBOLS]),hide_index=True,use_container_width=True)
    st.caption('已獨立核對三市場週、月的封存價格與量能 Z。候選指紋基於原封存：'+fp[:16]+'…')
    st.subheader('公開行情候選擷取')
    st.caption('點擊才連線；僅抓固定九個行情序列，不接收帳戶、持倉或 API Key。交易日曆、收盤後一小時、來源重疊、權息及零缺日檢查為硬閘門。來源可能限制或延遲。')
    if st.button('擷取並校驗最新完整行情',key='phase32_refresh',type='primary'):
        # Clear previous result even if refresh fails. No stale success carried forward.
        st.session_state[KEY]=None
        try:
            st.session_state[KEY]=m.build_candidate(now or datetime.now(timezone.utc),m.live_fetch,parallel=True)
        except Exception as exc:
            st.session_state[KEY]={'error':f'候選擷取中止（{type(exc).__name__}）'}
    candidate=st.session_state.get(KEY)
    if candidate is None:
        st.info('尚未擷取。原 V4.3.1 封存策略可獨立使用。')
    elif isinstance(candidate,dict):
        st.warning(candidate['error'])
    else:
        stamp=pd.Timestamp(candidate.asof).tz_convert('Asia/Taipei')
        st.caption('本次擷取截止（台北）：'+stamp.strftime('%Y/%m/%d %H:%M:%S')+'；結果僅留在本工作階段，不會背景更新。')
        if candidate.audit:
            st.dataframe(pd.DataFrame(candidate.audit),hide_index=True,use_container_width=True)
        if candidate.archive_fp!=fp:
            st.warning('基準已有變更，舊候選失效，請重新擷取。');return
        if candidate.errors:
            st.warning('候選阻擋：'+'；'.join(candidate.errors))
            st.caption('未發布新行情；無回填、無舊資料冒充新資料。請重試或於後續版本人工處理權息及交易日曆差異。')
        elif candidate.passed:
            # Time-stale candidate may still be downloaded as dated research evidence, never as fresh.
            st.info('九序列通過本次結構與重疊校驗；仍是待審候選，未晉升為回測資料。')
            st.subheader('最近完整週／月｜三市場研究分數')
            st.dataframe(pd.DataFrame(candidate.observations),hide_index=True,use_container_width=True)
            st.caption('週/月前20期排除當期、樣本標準差 ddof=1；65% 週＋35% 月；量能依交易時長正規化。未完成週月不納入。每市場日期不同，以表內週末／月末日為準，不是同時刻交易訊號。')
            if not candidate.synthetic:
                st.download_button('下載候選資料與校驗清單 ZIP',candidate.packet(),'wealth_os_market_candidate.zip','application/zip',key='phase32_export')
        else:
            st.warning('候選不完整：未發布')
    st.subheader('研究發布條件')
    st.dataframe(pd.DataFrame([
        {'項目':'封存回測','狀態':'保持原快照、不覆寫'},
        {'項目':'新行情擷取與候選','狀態':'本版可手動啟動'},
        {'項目':'權息及分割','狀態':'新增公司行動一律阻擋；待獨立校對'},
        {'項目':'新週月訊號','狀態':'候選價量觀察，不接交易規則'},
        {'項目':'NRS','狀態':'Phase 3.3 提供歷史交叉檢視，未連入交易'},
        {'項目':'每日排程與發布','狀態':'未啟用；須先驗收來源與資料一致性'},
        {'項目':'獨立樣本外檢驗','狀態':'尚未完成；候選資料可能有事後修訂'}
    ]),hide_index=True,use_container_width=True)
