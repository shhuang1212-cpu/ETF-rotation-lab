"""Read-only monitoring of append-only GitHub NRS collector. No live API calls."""
from datetime import datetime,timezone
import pandas as pd
import streamlit as st
from .etf_v43 import nrs_vintage as v
from .etf_v43 import nrs_research as n

SESSION={'CURRENT_COMPLETE':'當時完整且最新','STALE':'來源落後','UNCONFIRMED_SESSION':'收盤尚未確認','NON_SESSION':'非日曆交易日'}
MODE={'daily-tagged':'原提交標示 daily','backfill-tagged':'原提交標示 backfill','unknown':'原提交分類未明'}

def table(rows):
    return pd.DataFrame(rows)

def render(now=None):
    st.title('NRS 每日資料版本與自動更新')
    st.caption('Phase 3.4｜首次觀測鎖定・交易日曆檢核・追加式版本保存')
    st.warning('本頁只顯示已收集的公開 NRS 研究觀察，未接入交易、帳本或 LINE；原 V4.3.1 策略及 Phase 3.3 歷史封存不變。')
    now=n.timestamp(now or datetime.now(timezone.utc))
    try:
        records=v.load()
        if any(n.timestamp(r['observed_at_utc'])>now for r in records):
            raise ValueError('封存時間晚於目前伺服器時間')
        rows=v.observations(records)
    except (ValueError,KeyError,TypeError,ArithmeticError,OSError) as exc:
        st.error('版本完整性檢查未通過，暫停顯示與匯出。');return
    first=[r for r in rows if r['first_observation']]
    qualified=[r for r in first if r['research_sample']]
    a,b,c,d=st.columns(4)
    a.metric('已封存來源版本',f'{len(records):,}')
    b.metric('首次觀測市場日',f'{len(first):,}')
    c.metric('前瞻研究候選',f'{len(qualified):,}')
    d.metric('正式訊號可用','0')
    recent=records[-1] if records else None
    if recent is None:
        st.info('尚無 GitHub 收集版本；這是正常的初始狀態。需另外在預設分支 main 安裝 Wealth OS NRS Vintage Capture 工作流程並成功執行。舊 NRS 歷史檔不會補成新觀測。')
    else:
        at=n.timestamp(recent['observed_at_utc'])
        age=(now-at).total_seconds()/3600
        st.caption('最近收集（台北）'+at.tz_convert('Asia/Taipei').strftime('%Y-%m-%d %H:%M:%S')+
                   f'・距今 {age:.1f} 小時・來源匯出（台北）'+n.timestamp(recent['source_updated_at_utc']).tz_convert('Asia/Taipei').strftime('%Y-%m-%d %H:%M:%S'))
        if age>48:st.warning('距上次新來源封存已超過 48 小時。可能為假日、來源未變或工作失敗；請查 Actions，這不是資料即時更新證明。')
    t1,t2,t3=st.tabs(['最新版本與三市場品質','首次觀測與版本紀錄','自動更新與研究閘門'])
    with t1:
        if recent:
            st.subheader('最近一次實際收集的三代理')
            latest=[r for r in rows if r['snapshot_sha256']==v.digest(recent)]
            st.dataframe(table([{'代理標的':r['ticker'],'資料日':r['as_of_date'],'收集時應有日':r['expected_at_capture'],
                '交易日檢核':SESSION[r['session_status']],'正面 NRS':r['nrs_pos'],'負面 NRS':r['nrs_neg'],'原品質':r['data_quality'],
                '原價格確認':r['price_confirm'],'首次觀測':r['first_observation'],'前瞻候選':r['research_sample']} for r in latest]),
                hide_index=True,use_container_width=True)
            st.caption('完整與最新僅表示在該次收集時符合日曆與收盤後一小時；不代表目前仍新鮮，也不證明每則新聞反應無誤。')
            st.write('來源模式：'+MODE[recent['source_mode']]+'｜模型 '+recent['source_version']+'｜日曆 '+recent['calendar_version'])
            st.write('來源 commit：'+recent['source_commit'])
            st.write('封存指紋：'+v.digest(recent))
        else:
            st.write('等待第一份來源版本，沒有用虛構數字或原歷史資料填滿空表。')
    with t2:
        st.subheader('去重、首次見到與後續修訂')
        if rows:
            per=[]
            for ticker in v.TICKERS:
                q=[r for r in first if r['ticker']==ticker]
                per.append({'代理':ticker,'首次觀測市場日':len(q),'當時完整最新':sum(r['session_status']=='CURRENT_COMPLETE' for r in q),
                            '原品質 PASS':sum(r['data_quality']=='PASS' for r in q),'前瞻研究候選':sum(r['research_sample'] for r in q),
                            '後續不同值修訂':sum(r['changed_revision'] for r in rows if r['ticker']==ticker)})
            st.dataframe(table(per),hide_index=True,use_container_width=True)
            sel=st.selectbox('代理標的',list(v.TICKERS),key='nrs34_ticker')
            q=[r for r in rows if r['ticker']==sel]
            st.dataframe(table([{'市場日':r['as_of_date'],'收集 UTC':r['observed_at_utc'],'首次':r['first_observation'],
                '值變更':r['changed_revision'],'來源分類':MODE[r['source_mode']],'當時日期':SESSION[r['session_status']],
                '正面 NRS':r['nrs_pos'],'負面 NRS':r['nrs_neg'],'原品質':r['data_quality'],'候選':r['research_sample'],
                '來源 commit':r['source_commit'][:12]} for r in reversed(q)]),hide_index=True,use_container_width=True)
            st.download_button('匯出全部版本研究紀錄 CSV',v.csv_bytes(records),'wealth_os_nrs_vintages.csv','text/csv',key='nrs34_export')
        else:st.info('沒有版本可匯出。首次觀測與後續修訂將分開保存。')
        st.caption('首次觀測一經保存即不由之後回補取代；首次未通過的市場日不會因後續修訂而轉成首次有效樣本。')
    with t3:
        st.subheader('自動收集工作')
        st.write('原 NRS Daily AI Agent Pipeline 完成後接續收集；台北週二至週六 07:17 另有補抓排程。這裡不再執行原 NRS Agent，也不呼叫 Gemini。')
        st.write('工作流程安裝與執行狀態請於 GitHub Actions 查核；本頁不假裝能查閱 Actions 即時狀態。')
        st.markdown('[開啟 GitHub Actions](https://github.com/shhuang1212-cpu/ETF-rotation-lab/actions)')
        st.subheader('前瞻研究候選條件（不等於正式訊號）')
        st.dataframe(table([
            {'項目':'來源與版本','條件':'一次 Git commit 的來源檔雜湊與三代理末筆摘要一致'},
            {'項目':'首次觀測時點','條件':'收集者見到 UTC；不能把來源日期／Git 作者時間視為首次可得'},
            {'項目':'市場日','條件':'來源匯出與收集兩時點，均為已收盤一小時的最新交易日'},
            {'項目':'來源標記','條件':'原狀態檔提交標示 daily；backfill 或 unknown 不列前瞻候選'},
            {'項目':'原品質','條件':'PASS，且首次見到該代理市場日'},
            {'項目':'正式使用','條件':'本版全部關閉；後續需事件時點審查、樣本外評估及家戶風控'}
        ]),hide_index=True,use_container_width=True)
        st.caption('收集時間是觀測者實際讀取當時的時間，不是網站發布時間或逐則新聞發布證明。原演算法仍可能有資料修訂、代理口徑及品質問題；不輸出策略勝率或正式交易訊號。')
