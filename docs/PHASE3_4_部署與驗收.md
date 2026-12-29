# Family Wealth OS V0.20.0｜Phase 3.4 NRS 每日資料版本與自動更新

## 部署 A：網站本體（原 V0.19.0 → V0.20.0）
1. 解壓縮增量更新包，保持根目錄結構，於 shhuang1212-cpu/ETF-rotation-lab 的 wealth-os-v2 分支 Add file → Upload files。
2. Commit message: `feat: wealth os phase 3.4 NRS vintage collector`，Commit directly to wealth-os-v2。
3. 等待 https://family-wealth-os-v2.streamlit.app 自動更新。不要合併至 main、不要覆蓋原 app.py 或原 nrs_daily_job.py。
4. 「每月存股與 ETF 輪動」及「策略研究與量化回測實驗室」版本列表新增 Phase 3.4 NRS 每日資料版本。
5. 初始 0 個來源版本、0 個首次市場日、0 個研究候選、0 正式訊號。這是正常的：不把 Phase 3.3 回補歷史當作前瞻樣本。UI 本身不連線、不做交易、不寫帳本。

## 部署 B：啟用真正的 GitHub 自動收集（獨立、須另行安裝）
先完成部署 A。GitHub Actions 的 schedule、workflow_run、workflow_dispatch 須將工作流程設於預設分支。依原專案分支 main，這一次只在 main 增加一個獨立設定檔，不修改原程式，不將 V2 合併至 main：
- 到 main 分支，Add file → Create new file。
- 檔名完整輸入：`.github/workflows/wealth_os_nrs_snapshot.yml`。
- 把另外提供的 wealth_os_nrs_snapshot.yml 檔案全文貼入；增量包 docs/wealth_os_nrs_snapshot.yml 亦有完全相同的備份，docs 內的副本不會啟動工作。
- Commit message: `chore: enable wealth os NRS vintage capture`，Commit directly to main。
- 不要覆蓋原 `.github/workflows/nrs_daily.yml`。不用輸入 Gemini Key 或新增結算／金流憑據；工作僅使用 GitHub Actions 的短期 GITHUB_TOKEN（contents: write）提交新 JSON 至 wealth-os-v2。
- 點 GitHub Actions → Wealth OS NRS Vintage Capture → Run workflow → Branch: main → Run workflow。
- 成功日誌：已新增唯讀研究封存：v_...json；下一次手動重跑若來源未變，應顯示沒有新版本／no commit。
- 原 NRS Daily AI Agent Pipeline 仍按既有排程執行（原封存 YAML 顯示 UTC 22:00 Mon–Fri／台灣 06:00 Tue–Sat）。新 workflow_run 只從同一 repo 的 main 成功結束觸發；另外 UTC 23:17 Mon–Fri／台灣 07:17 Tue–Sat 補抓。Actions 可能延遲、未執行或受權限限制，日曆缺失亦會阻擋；請查實際日誌，不宣稱排程準時成功。
- 若沒有要在 main 增加工作流程，可以先使用 A，網站版本頁正常，但**沒有自動收集**。如 branch protection 或 Actions policy 禁止寫入，保留規則，不強制推送；先截圖查原因，不要降低保護設定。
- 新 workflow 只 checkout main 作來源，讀 pinned Git blobs（不執行 main 的原 NRS 程式）；另 checkout wealth-os-v2 執行 collector。僅允許 staging 一個新增 `wealth_os/etf_v43/nrs_vintages/v_<sha256>.json`、無覆寫刪除、非 force push。來源已存在於 main，不另呼叫模型、不重新抓新聞或行情。Runner 依賴僅 pandas、numpy、exchange-calendars。觸發後讀取當時 main HEAD，紀錄實際 source_commit 與 status_commit，非假定工作結束事件的 head_sha 一定包含資料更新。
- GitHub 官方說明：https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule 及 #workflow_run、#workflow_dispatch。

## 資料版本／前瞻研究邏輯
- 每次擷取從同一 main Git commit 讀取 data/nrs_daily_metrics.csv、data/nrs_status.json、data/nrs_events.csv、nrs_config.json、nrs_daily_job.py，以 SHA256 保留完整輸入來源指紋。
- 只取最新 3 代理市場日資料；事件 CSV（含新聞標題）、原完整歷史與程式不複製到 V2 封存檔，只保存來源雜湊。嚴格核對原 status 摘要、欄位、身分、數值、旗標、版本、缺值及原品質條件。來源 schema 變更須檢查。
- UTC observed_at_utc 是收集者當次取到 pinned Git blobs 的時間，不是網站發布／新聞最初可用時間，也不等於 git 作者時間；UTC source_updated_at_utc 源自原 status。只記當前取到版本，禁止把歷史日期當作可得時間，禁止倒填。使用 GitHub runner 時鐘；不是獨立可信的時間戳簽章。
- 以原日曆邏輯 XTAI／XNYS、各市場時區、收盤後 1 小時 grace 與交易日曆版本檢查 source_updated_at 和 observed_at 最新已完成交易日，包含提早收盤；資料日同時符合兩者才標註 CURRENT_COMPLETE，否則分為 STALE／UNCONFIRMED_SESSION／NON_SESSION；日曆不足直接阻擋。日曆仍需維護臨時休市，未驗證所有未來日期。
- 狀態檔最近 Git 提交標題符合原 daily 提交命名才標 daily-tagged；backfill-tagged 或 unknown 不作前瞻研究候選。這只是可稽核分類，不是逐則新聞、模型判斷或 CAR 的完整因果證明。
- 同樣的完整輸入雜湊：無新版本，不重新蓋時間。不同來源：以 canonical JSON 內容雜湊命名，create-only 保存；讀取時每筆重新核對結構、雜湊與時間順序。Git 歷史提供追溯，**不是防管理者刪除／重寫 Git 歷史的絕對不可變儲存**。不要刪除、編輯、改名或重新提交舊版本。
- (ticker, as_of_date) 第一次觀測鎖定，後續保持不同版本／值修訂標記；前瞻研究各市場日只算首筆，避免較佳的後續回補取代首筆。首次來源完整、daily-tagged、原品質 PASS 為研究候選，不是正式訊號。原正式 flag 即使改開，本版本仍硬關閉正式交易。原版 1.3.0-causal 的逐則事件、CAR 與資料修訂仍須未來審查。
- first_asof 研究輔助嚴格只在 collector observed_at < 決策開盤時回傳首筆。同時間不納入；不前填、不選未來；它不宣稱 UI 已發布，也不進入策略引擎。
- CSV 匯出全部觀測版本、首次／修訂標記、來源模式、品質、實際觀測 UTC、模式與設定雜湊，方便後續凍結同口徑 DOE。只有公開數值/控制欄位，不含帳戶、家庭資料、新聞標題、API Key。
- 本版不改動 V4.3.1 原始策略、NRS 雙向分數、Phase 3.2 行情候選、Phase 3.3 歷史資料。尚未部署 Phase 3.5。 
- 自動化寫入目錄與本次增量 ZIP 不包含任何偽造或歷史的 V2 封存 JSON。此後升級必須保留 nrs_vintages 目錄已有 JSON（僅增量覆蓋程式檔，不能清空）。

## 驗收順序
1. 網頁左上 V0.20.0、原頁面都保留；選 Phase 3.4，三分頁：最新版本與三市場品質／首次觀測與版本紀錄／自動更新與研究閘門。
2. A 部署後四個 KPI 都為 0 屬正常；不能因此認定自動化已成功。
3. 安裝 B、手動 Run workflow，確認 GitHub Actions 成功及 wealth-os-v2 分支新增一個 v_...json，main 除新增 YAML 無 V2 程式改動。
4. Streamlit 自動重部署後，Phase 3.4 第一排至少 1 版／3 首次市場日；原品質與交易日狀態由實際 source 結果決定，不能預言研究候選數。正式可用永遠 0。
5. 手動重跑同一來源：版本數不增加。若來源已真實更新可新增版本；舊版本 bytes 不變。
6. 若資料過期／來源分類未知，要如實保留但研究候選不增加。Actions 紅燈或缺日曆時截圖完整錯誤；不上傳任何手造封存以填補 KPI。
7. 切回 Phase 3.3 保留 1474／78／14 of 303／0；原 V4.3.1 年化 19.81%、最大回撤 -19.88%、18 輪轉日。全站帳本不變。
8. 點 Phase 3.2「擷取並校驗最新完整行情」仍須在實際環境獨立驗收，不因 Phase 3.3/3.4 已顯示而當作成功。
9. 後續 Phase 3.5 須先確認新的工作流程至少一筆真實追加成功、資料品質與逐日時間證據；即使第一筆成功，仍須累積足量有效前瞻資料，不立即宣稱模型績效。

## 本機測試
全站 668 項：650 通過、0 失敗、18 跳過（本機缺 Streamlit／Plotly 等執行依賴）。Phase 3.4 新增 20 項離線單元、固定來源 Git 讀取及 headless UI 測試均通過；YAML 解析與 shell 語法檢查通過。本次沒有執行真實 GitHub 工作流程、沒有正式收集資料；真實日曆、外部 GitHub 權限及 Streamlit UI 仍須部署實際驗收。
