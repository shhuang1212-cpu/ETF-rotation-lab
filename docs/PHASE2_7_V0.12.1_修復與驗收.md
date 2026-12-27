# V0.12.1｜Die With Zero 畫面格式修復

V0.12.0 的 DWZ 頁面於「人生時間桶」卡片顯示預估／實際花費時，將 JSON 儲存的金額字串直接傳給 cashflow_ui.money（格式 `:,.0f`），產生 `ValueError: Unknown format code 'f' for object of type 'str'`，中斷全部頁籤。離線復現原錯誤。相同缺陷出現在時間桶明細、記憶股息卡片和 Markdown 回顧輸出。

## 修復
- 以上四處先以既有 dwz.amount 驗證／轉換為 Decimal 再交給顯示函式，保留既有 JSON 格式及精度，不改共用格式函式、不遷移帳本、不改試算模型。
- 版本提升 V0.12.1。
- 新增 7 項不依賴 Streamlit/Plotly 的頁面函式執行測試，實際使用 DWZ 頁面程式、共用 money 函式、Pandas 表格與原退休模型；以記錄式 UI 替身檢查各分頁資料、圖表呼叫、記憶下載、連動版及空白規劃。不等同真實瀏覽器測試。
- 保留既有 Streamlit AppTest 測試；離線環境缺 Streamlit、Plotly，9 項 UI smoke 仍待部署後驗收。

## 部署
以已部署 V0.12.0 為基準。先備份虛構帳本，解壓後將 docs/、tests_wealth_os/、wealth_os/、wealth_os_v2.py 上傳原 GitHub wealth-os-v2 分支相同路徑。只覆蓋這 5 個增量檔，不刪其他檔案，不改 main、app.py 或行情資料。
Commit: `fix: wealth os phase 2.7 money display v0.12.1`。等 Streamlit 自動重部署；確認 V0.12.1，不必按重新載入示範資料。

## 驗收
1. DWZ 頁四個頁籤均可完整渲染，沒有截圖中的 ValueError。
2. 2026-12-27 示範：當季預算10萬、花費6萬、餘額4萬。家庭單車行 85,000 元、已完成家庭體驗 60,000 元，時間桶表格可顯示。
3. 財富峰值頁能顯示三種模擬情境及曲線，兩個圖表；滑行情境全期足額及底線 87.15%，依相同假設不變。
4. 季度頁可顯示記憶股息，下載 Markdown 包含 60,000 元。暖手傳承頁正常載入，未知年度仍顯示待確認。
5. 連動帳本空白及既有人生規劃正常顯示；切換退休、保險、稅務等舊頁確認未受影響。本修復不更動任何財務紀錄。
