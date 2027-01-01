# Phase 9B｜V0.31.0 家庭會員與雲端資料庫（獨立封測）

## 一、這版可以做什麼

- 原 V0.30.0 全站仍在，預設試用環境不變，不需要先開啟 Supabase。
- 新的獨立家庭封測模式使用 Supabase Auth 真實驗證管理員建立的測試帳號。
- 建立家庭，儲存、重新登入讀回家庭財務快照；支援一人多戶、戶長、可編輯、唯讀。
- 戶長以已存在且已確認的測試 Email 建立站內邀請；成員接受後才有權限，七天到期，可取消、撤銷或自行退出；不會真的發信。
- 只分享該家庭的一份八欄位虛構財務快照，未知保持空白。多人更新使用版本比對，避免過時表單覆寫。
- 試用階段的完整帳本、投資研究、保險、AI 顧問、LINE、SaaS 及備份維持原模式，**尚未遷移或接上這個家庭資料庫**。家庭模式啟用後站內不顯示原試用頁，避免將未全面授權的功能直接暴露給真實會員。這是刻意的封測界線，不是舊資料消失。
- 所有金額必須虛構。未通過後端實測及安全審查，禁止正式客戶、敏感財務資料、正式營運；不提供投資建議或交易。

## 二、先更新網站（無須先準備資料庫）

1. 解壓縮增量包，在 GitHub `ETF-rotation-lab` 的 `wealth-os-v2` 分支，將檔案依原路徑更新。
2. 檢查 Streamlit 正在運行 `wealth_os_v2.py`。更新後側欄版本應為 V0.31.0。
3. 先驗收原首頁與投資研究、會員模擬功能仍可使用。預設沒有開啟家庭雲端模式，因此不會看見新登入畫面。
4. 若要保留原應用試用介面，推薦另開一個**獨立 Streamlit 封測 app**，同一分支與入口，但不同 Secrets 和 URL；不要直接替換目前示範站的工作階段。既有試用帳本記得先自行下載虛構備份。

## 三、建立專用 Supabase 封測專案

1. 到 https://supabase.com/dashboard 建立新的、可丟棄測試專案。不要使用現有正式資料庫。
2. 左側 SQL Editor → New query，貼上整份 `docs/phase9b_family_workspace.sql` 並 Run。必須無錯誤。安裝後另開 query 執行 `docs/phase9b_permissions_check.sql`，應完成而無錯誤（僅權限目錄靜態檢查）。SQL 是初次安裝遷移，**不可在已安裝的專案反覆執行**，也不應自行刪除表來解除錯誤。
3. Authentication 中關閉公開註冊；啟用 Email 密碼驗證，僅由專案管理員預建、確認三個不同的專用測試帳號（A 戶長、B 戶長、C 成員）。可使用測試信箱；密碼使用長而不同的隨機密碼。不得使用客戶帳密。
4. 在專案設定/API Keys 找到 Project URL 與 publishable key（或舊 anon key）。不能使用 secret、service_role 或資料庫密碼。
5. 開啟封測 Streamlit app → Manage app → Settings → Secrets，將 `docs/phase9b_secrets_example.toml` 的內容合併到現有設定；只在該 App 的 Secrets 填入專案 URL 和 publishable key，並將家庭模式 `enabled = true`。原 `wealth_os_cloud.enabled` 必須維持 false。不要把金鑰、帳密、Secrets 或 JWT 放到 GitHub、聊天截圖或 zip。
6. 重啟封測 app（或等待重新載入）。應顯示「登入我的家庭」。錯誤時停在受保護畫面、不可退回公開示範頁。
7. A、B、C 使用不同瀏覽器設定檔/無痕視窗登入。若保留原站，另開 app 不互通任何 session。

## 四、操作式驗收（全使用虛構資料）

| # | 操作 | 期待結果 |
|---|---|---|
| 1 | 未登入、錯誤密碼 | 不見家庭清單或財務 |
| 2 | A 與 B 各建一戶、存入不同的金額 | 登出、重登後各只看得到自己的資料 |
| 3 | A 邀 C 為唯讀，C 未接受 | C 尚無家庭存取權 |
| 4 | C 接受 | 可查看 A 快照，不可編輯、邀請成員或看 B 戶 |
| 5 | A 撤銷 C | C 同一登入工作階段下一次請求即被拒絕（已看過的內容不能追回） |
| 6 | A 重新邀 C 為編輯 | 接受後可編輯 A，仍不能管理成員 |
| 7 | A 與 C 同時打開表單，C 儲存後 A 用舊版儲存 | A 被要求重新核對，C 的資料不得遭覆寫 |
| 8 | C 自行退出；A 取消尚未接受的邀請 | C 不再出現 A，該邀請無法接受 |
| 9 | 登出、逾時、切換家庭或斷線 | 清除家庭工作畫面，不能以快取繼續展示；需要重新讀取 |
| 10 | 空白欄位／已確認為零 | 兩者被區分；缺資料時相關 KPI 為待填寫 |

進階 API 實測：於本機 clone 的 repo 根目錄執行 `PYTHONPATH=. python scripts/verify_phase9b_cloud.py`（Windows PowerShell 可先 `$env:PYTHONPATH="."`，再執行 `python scripts/verify_phase9b_cloud.py`）。
只使用*全新*三個封測帳號與可丟棄專案；程式會建立兩戶、寫入虛構快照、授權與撤權。不顯示密碼/token；失敗請只回報 PASS/FAIL 與去識別錯誤。該腳本會留下測試家庭和快照，完畢後可由管理員刪除整個新測試專案。若重跑請建立新的測試帳號或新專案。這不是安全稽核，還必須做 SQL 權限、實際 Streamlit UI、兩裝置重新登入及故障場景的獨立驗收。

## 五、技術邊界與待完成項目

- DB 專用非公開 schema `wealth9b`，四張表皆 RLS 開啟且沒有 direct access policy；撤銷 public/anon/authenticated 直接表權限。所有公開 RPC 以 Auth JWT 身分查驗 confirmed 帳號與家庭角色；每個讀寫 RPC 重新判斷家戶權限。Security definer 函式固定空 search_path、明確授權、專用唯讀/寫入範圍；沒有從 UI 傳入 actor 或利用 service_role 的捷徑。
- Session 不儲存 refresh token；登入有 Supabase access token 有效期（不自動延長），登出呼叫 local scope 並清除本機狀態；網路失敗時仍清 UI。已簽發 token 可能持續有效至到期；成員撤權由資料庫即時重檢。無跨 session 共用快取。
- 雲端僅八欄位快照，並非完整財務帳本或真實家庭健檢。現金覆蓋月數為已填現金 /（生活支出+還款+預留），只依輸入計算，不是財務安全結論。
- 封測邀請綁定既有驗證帳號 UUID，站內可見，無郵件或 LINE 傳送。帳號管理、刪除、復原、MFA、稽核留存、可攜資料、完整帳本遷移、全站角色授權、金流與法律/個資審查仍待完成。
- 開發環境沒有可用 Supabase 專案、PostgreSQL 服務及 Streamlit；已驗證 Python 單元與模擬 UI，不代表 SQL 已在實際 PostgreSQL 執行或 RLS 已通過滲透測試。正式上線前必須完成上述實測、權限安全審查、備份還原、資料生命週期、法遵審查。禁止將此測試環境用於真實財務資料。
- 參考官方： https://supabase.com/docs/guides/database/functions 、 https://supabase.com/docs/guides/security/production-checklist 、 https://supabase.com/docs/guides/auth/users 。

## 六、如果要回到原試用版本

在封測 App Secrets 將 `wealth_os_family_cloud.enabled = false`，保留原個人雲端模式設定（若之前開啟，僅在確認其隔離測試環境後還原）。重新整理。此操作不刪除新家庭資料庫。舊試用站與家庭封測 App 建議一直分開。
