# Wealth OS V0.29.1｜Phase 8 會員工作階段相容修復

## 必要原因

V0.29.0 的線上截圖顯示 `advisor_service_ui.py` 初始化顧問服務時，`advisor_service.Sandbox(members)` 拒絕不符合目前 Phase 7 類別的物件。離線以 V0.28.0 的實際會員類別重現相同 ValueError；瀏覽器既有 session 保留舊類別物件是符合現象的可能原因，但尚未直接檢查線上 Streamlit 程序，亦不可排除部署更新不完整。

本修復保持精確類別、授權與家庭隔離檢查，不以移除例外、放寬授權或接受舊身分來消除錯誤。Phase 7/8 共用一次初始化入口，檢查目前程式類別、實例狀態版本與必要狀態欄位。無法兼容的會員資料只重置 `member7_`、`advisor8_` 工作階段；舊顧問物件只重置 `advisor8_`。不同會員實例不可沿用舊顧問授權。已有且相容的工作階段不重置。未將舊 token、授權、虛構綁定或待辦移植至新物件。不動 `wo_model` 或其他功能的 session、帳本、行情封存、策略規則、LINE、Secrets 或 GitHub Actions。

## 部署

以目前 V0.29.0 為基底，這是增量包；**不是完整專案**。先於試用頁下載現有 JSON 備份（僅虛構資料；請不要公開上傳私人資料），以防應用重啟造成未保存的工作階段內容消失。

解壓至原專案的正確相對路徑，在原 GitHub `wealth-os-v2` 分支更新以下 9 個檔案。建議一次完整提交。

| 路徑 | 處理 |
|---|---|
| wealth_os_v2.py | 覆蓋：顯示 V0.29.1 |
| wealth_os/__init__.py | 覆蓋：版本 |
| wealth_os/membership.py | 覆蓋：會員沙盒實例版本標記 |
| wealth_os/advisor_service.py | 覆蓋：顧問沙盒實例版本、保留嚴格會員檢查 |
| wealth_os/membership_ui.py | 覆蓋：Phase 7 初始化與復原提示 |
| wealth_os/advisor_service_ui.py | 覆蓋：Phase 8 初始化與復原提示 |
| wealth_os/sandbox_session.py | 新增：共用相容處理 |
| tests_wealth_os/test_phase81.py | 新增：12 項回歸測試 |
| docs/PHASE8_V0.29.1_修復與驗收.md | 新增：此說明 |

前 7 個程式檔為線上修復必要檔案；後 2 檔建議一併上傳。確認 `sandbox_session.py` 置於 wealth_os 子目錄，而非根目錄。勿改 main 分支、入口檔名稱、排程或憑證。待原 Streamlit App 載入新版；左上角應為 V0.29.1，不需要建立新 App。若左上未更新或仍提示初始化失敗，先核對檔案及 commit，再從原應用管理頁重啟。重啟可能清除所有未保存工作階段資料，請先備份。

## 使用者驗收（虛構資料）

1. 直接點左側「SaaS 顧問服務整合中心」。應可正常看見「家庭授權／顧問／營運工作台」，不再因舊物件直接出現原 ValueError。已重置的會員沙盒會提示重新進入；全新 session 不應顯示重置提示。
2. 回到「多會員與個人化管理」，選「示範家庭 A｜戶長」，勾選確認並進入示範空間。回「SaaS 顧問服務整合中心」，確認出現本戶授權介面。建立顧問甲的虛構「摘要與服務追蹤」7 天授權。
3. 改選「顧問／營運工作台」，選顧問甲並進入，應看到剛才授權家庭；顧問乙未獲授權時應為空白。選一項複核待辦試填。營運管理身分仍僅可查看營運情境。完整功能流程見原 Phase 8 部署文件。
4. 切回 Phase 7、回 Phase 8，未到期且相容的 session 不應無故重建授權。若版本升級清除舊的虛構個人目標、LINE 試綁、身分、授權或待辦，請重新設定。
5. 回家庭財富總覽確認顯示正常。此修復沒有寫入原帳本；App 的試用資料仍非持久保存。

## 本機驗證

執行 `PYTHONPATH=.:tests_wealth_os python -m unittest test_phase81 test_phase7 test_phase8`，83 項全過（含新增 12 項）。新增測試涵蓋不同類別但相同版本標記、舊實例缺標記、遺失會員、狀態欄位異常、相容狀態與授權保留、顧問單獨重建、兩個真實頁面 renderer 與安全錯誤訊息、帳本區域不變。測試使用獨立虛構資料與無瀏覽器的 UI recorder，未代為修改 GitHub 或線上 App。未安裝 Streamlit/Plotly、exchange-calendars，實際瀏覽器與行情日曆測試須依部署後驗收。

本項僅穩定 Phase 7/8 虛構演練，不新增正式登入、正式跨戶隔離、真實 LINE、生成式 AI 或收費。

全站回歸 917 項：899 通過、18 跳過、零失敗。另以實際 V0.28.0 會員類別注入新畫面，驗證舊身分被丟棄、頁面可渲染且 wo_model 不變。
