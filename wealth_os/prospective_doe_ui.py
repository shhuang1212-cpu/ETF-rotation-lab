"""Read-only guided progress and fixed-horizon response dashboard."""
import pandas as pd
from .etf_v43 import joint_vintage as j, prospective_doe as f, factor_doe as d

def render(st,nrs_records,now):
    st.subheader('四因子前瞻樣本與績效追蹤｜Phase 3.5C')
    st.caption('依實際封存自動更新，無須另外匯入資料。先鎖定決策、再配對、最後觀察四週；不重跑當時訊號。')
    try:
        packets,_,_=j.load()
        result=f.evaluate(packets,nrs_records,now)
    except Exception:
        st.warning('聯合週封存、日曆或前瞻證據未能核對；不顯示績效、不修改來源。請先檢查 Phase 3.5B。')
        return
    a,b,c,e=st.columns(4)
    a.metric('已封存／應有週',f"{result['sealed']} / {result['expected']}")
    b.metric('三市場共同配對週',str(result['common_count']))
    c.metric('共同成熟四週窗口',str(result['matured_count']))
    e.metric('達最低門檻的同版群組',str(sum(x['ready'] for x in result['cohorts'])))
    if not result['expected']:
        st.info('協議尚未開始或首個台灣週決策日尚未開盤。等待既有排程，不需重新手動執行。')
    elif not result['sealed']:
        st.info('尚無正式週行情封存。零筆不是測試失敗；請查看既有 GitHub Actions 收集紀錄。')
    elif not result['common_count']:
        st.info('已有封存，等待三市場同日、同收盤且決策前首筆 NRS 同版本齊備。缺值與隔離均不補零。')
    elif not result['performance']:
        st.info('已開始累積共同樣本；尚未達固定門檻，績效留白。')
    st.write('**1. 資料成熟度與研究門檻**')
    st.caption('逐同版群組，至少 26 個三市場共同配對週、80% 應有週覆蓋、26 個共同成熟四週窗口、每個市場 8 個成熟低位機會。所有條件必須同時達成；這是最低工程門檻，不等於統計顯著或實盤准入。')
    if result['cohorts']:
        st.dataframe(pd.DataFrame([{'版本群組':x['group'][:12],'共同配對週':x['paired'],'應有週':x['expected'],
           '覆蓋率':f"{x['coverage']:.1%}" if x['coverage'] is not None else '尚無分母',
           '成熟窗口':x['matured'],'TWII 低位':x['low']['TWII'],
           'IXIC 低位':x['low']['IXIC'],'SOX 低位':x['low']['SOX'],
           '不重疊四週窗口':x['nonoverlap'],'研究門檻':'達標' if x['ready'] else '未達標'}
           for x in result['cohorts']]),hide_index=True,use_container_width=True)
    if result['market_progress']:
        with st.expander('逐市場配對進度（非獨立樣本）'):
            st.dataframe(pd.DataFrame([{'版本群組':x['group'][:12],'市場':x['market'],'配對週':x['paired'],
                '應有週':x['expected'],'成熟窗口':x['matured'],'成熟低位機會':x['low']} for x in result['market_progress']]),
                hide_index=True,use_container_width=True)
    st.write('**2. 每週證據追蹤**')
    st.caption('以實際應有週為分母。第 0 週決策開盤入場觀察、第 4 週首個交易日開盤結束，第 5 週封存才核對兩端。六份連續同版本週封存、六檔同一後續版本的還原開盤價格皆須存在；缺週不橋接。')
    if result['ledger']:
        rows=result['ledger']
        st.dataframe(pd.DataFrame([{'週末':x['week_end'],'決策日':x['decision_date'],'行情':x['capture'],
            'NRS 配對':x['pairing'],'TWII':x['TWII'],'IXIC':x['IXIC'],'SOX':x['SOX'],
            '四週結果':x['maturity'],'觀察結束日':x['exit_date'] or '待核對',
            '版本群組':(x['group'] or '')[:12]} for x in reversed(rows)]),
            hide_index=True,use_container_width=True)
        data=pd.DataFrame(rows).assign(method=result['method'],method_sha256=result['method_sha256'])
        st.download_button('匯出前瞻證據索引 CSV（不含交易）',data.to_csv(index=False).encode('utf-8-sig'),
                           'wealth_os_prospective_evidence.csv','text/csv',key='doe35c_evidence')
    else:st.caption('尚無應有週，不建立虛構紀錄。')
    st.write('**3. 八組四因子目標反應**')
    st.caption('此處只衡量每個完整四週的靜態目標配置反應：同一週、同六檔、同原始因子與 20週 MA 閘門；每個事件由空部位開始，費用按買 0.15%、賣 0.25% 作統一比較。不模擬每月現金流、冷卻期、持倉路徑、輪動步長或實際成交，因此不是原策略回測、年化報酬、MDD 或實盤績效。')
    if not result['performance']:
        st.dataframe(pd.DataFrame([{'方案':arm,'價格 P':True,'量能 V':vol,'量差 D':delta,'NRS N':news,
            '四週目標反應':'尚未達標，不估計'} for arm,vol,delta,news in d.ARMS]),hide_index=True,use_container_width=True)
    for perf in result['performance']:
        st.caption('同版群組 '+perf['group'][:12]+'｜共同成熟週 '+str(len(perf['events'])))
        st.dataframe(pd.DataFrame([{'方案':a,'四週平均淨目標反應':f"{perf['averages'][a]:+.2%}"}
                                   for a,_,_,_ in d.ARMS]),hide_index=True,use_container_width=True)
        st.dataframe(pd.DataFrame([{'因子／交互作用':x['factor'],'描述性差異（百分點）':round(x['effect']*100,4)}
                                    for x in perf['effects']]),hide_index=True,use_container_width=True)
        frame=pd.DataFrame(perf['events'])
        st.line_chart(frame.set_index('week_end')[[name for name,_,_,_ in d.ARMS]]*100,use_container_width=True)
        st.caption('圖為各週個別四週淨目標反應（%），不是累積淨值；四週窗口重疊、同週市場相關，不能視為獨立試驗。')
        st.download_button('匯出同版八組逐週目標反應 CSV',
            frame.assign(group=perf['group'],method=result['method'],method_sha256=result['method_sha256']).to_csv(index=False).encode('utf-8-sig'),
            'wealth_os_target_response_'+perf['group'][:12]+'.csv','text/csv',key='doe35c_returns_'+perf['group'])
    st.caption('觀察方法：'+result['method']+'｜不排名、不自動選參數、不發正式訊號。完整策略績效仍待獨立的逐日實際執行資料及驗證。')
