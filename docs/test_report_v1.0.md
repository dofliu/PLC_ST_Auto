# v1.0 完整功能測試報告

受測對象:**v1.0.0**(2027-01-01 發布)。回歸測試與打包安裝以 1.0.0 重跑;第 4 節的功能驗收紀錄與截圖是 2026-12 候選版 `1.0.0rc1` 的。本報告涵蓋 Web UI 每個頁籤、指令列、Web API 與打包安裝;數字與表格由測試結果自動產生
(`python tools/build_test_report.py --write`),不是手寫。

## 1. 摘要

<!-- auto:summary -->
| 測試類別 | 內容 | 結果 |
|---|---|---|
| 功能驗收 | 88 個案例、264 項檢查、56 張標註截圖 | **88 / 88 通過** |
| 單元測試 | 112 個檔案(另有 4002 個子測試) | **2001 通過、0 失敗、0 略過** |
| UI E2E 回歸 | 58 套 Playwright 腳本、1160 項檢查 | **58 / 58 套、1160 / 1160 項通過** |
| 實務工控題庫參考解 | `python -m plc_st bench` | **30 題;通過 30,失敗 0** |
| 範例 check + PLCopen XSD + 情境 | `python tools/ci_examples.py` | **29 支範例、19 個情境、4 個多 POU 工作區、6 個機架組態;失敗 0** |
| 標準函式庫覆蓋率 | `python tools/stdlib_probe.py --summary` | **總計 112 項: OK 112** |
| 實機驗證包 | `python tools/hw_pack.py -o <work>/cli/hw_pack` | **144 個檔案** |
| 套件內範例與 examples/ 一致 | `python tools/build_samples.py --check` | **一致** |
| 手冊目錄同步 | `python tools/manual_toc.py` | **中、英兩份都是最新** |
| 中英文手冊同步 | `python tools/manual_sync.py` | **69 / 69 節同步,0 個問題** |
| 打包與安裝 | wheel / sdist → 乾淨環境安裝 → 安裝版檢查 | **全部通過** |
| 探索性測試 | 9 個功能區(見第 3 節) | 確認缺陷 116 項(嚴重 3、主要 60、次要 45、易用性 7、文件 1),**已修正 116 項** |
<!-- /auto -->

**結論**:目前沒有未修正的已知缺陷,使用者已於 2027-01-01 確認發布。上機前請知道:

- **沒有在任何實體 PLC 或廠牌軟體上驗證過匯入結果**。實機要確認的 59 項列在 [`docs/hardware_validation_checklist.md`](hardware_validation_checklist.md);
  這次新發現的「斷電再上電,馬達自己重新啟動」(RE-01)已經修正,但只在模型上驗證,請優先做 HV-R13。
- 驗收案例的真實 LLM 只呼叫 OpenAI 與 Gemini;Claude 在 2026-12-27 另外評測([報告](eval_report_20261227_claude.md))。模型每次輸出不同,驗收的是「工具的判定正確」,不是「模型一定寫對」:同一題兩家各跑一次,修正 3 輪內通過與否照實記在 AT-4.5、AT-4.6。
- 瀏覽器只測 Chromium。

**這次最重要的發現**(都已修正,完整清單見 [3.2](#32-發現並修正的缺陷)):

| 影響 | 內容 |
|---|---|
| 現場會出事 | Rockwell 匯出:斷電再上電,馬達自己啟動(RE-01);自動配置位址把已佔用的通道再分出去(RE-02) |
| 錯的程式通過測試 | 計時器一個週期呼叫兩次就快兩倍(LT-01);情境欄位拼錯時檢查消失卻顯示 PASS(LT-05);看不懂的互鎖被略過仍 PASS(SP-04);`start AND level` 少寫比較沒有報錯(LT-26);產生的程式漏掉或改名點位表的點位沒有提示(GN-17) |
| 對的程式被改錯 | 極性檢查誤報警示燈與故障狀態,LLM 會被要求改成相反(SP-03) |
| 資料或金鑰外流 | 規格可讀出伺服器任意檔案(SP-01);切換 Provider 時把 OpenAI 金鑰送到 Google(GN-01);環境變數金鑰送到任意網址(NF-02);別人給的檔案可以夾帶腳本(NF-03) |
| 辛苦做的東西不見 | 手動改過的程式被產生結果取代(GN-02);重新整理後需求與點位表消失(GN-03);簽核到舊內容(SP-08) |

## 2. 測試方法與環境

| 階段 | 怎麼做 | 用來找什麼 |
|---|---|---|
| 探索性測試 | 分區操作每一項功能,試各種寫法、錯誤輸入與操作順序;語言與換算另外和獨立的實作逐點比對 | 還沒有人想到的問題 |
| 缺陷處理 | 每一項先在原本的程式重現 → 修正 → 加上回歸測試 → 用原始案例重測 | 確認真的修好 |
| 功能驗收 | 依使用手冊逐節操作,每個案例寫明步驟與預期,由腳本操作真的瀏覽器與指令列並截圖 | 使用者看得到的功能是否如手冊所說 |
| 回歸 | 全部單元測試、UI 腳本、題庫、範例、打包安裝 | 修正有沒有弄壞別的 |

離線示範(mock)與本機固定回覆端點只用來測介面與流程,不當成 LLM 的測試結果;真實 LLM 的案例(AT-4.5、AT-4.6)呼叫真正的服務。

<!-- auto:env -->
| 項目 | 內容 |
|---|---|
| 受測程式 | `plc_st/` 內容雜湊 `0596e3779c7f` —— `git rev-parse HEAD:plc_st` 可核對 |
| 回歸執行時間 | 2027-01-01 14:10 |
| 作業系統 | Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39 |
| Python / Node | 3.13.18 / v22.24.0 |
| 瀏覽器 | Playwright 1.63.0 / Chromium 159.0.8154.112 |
| 交叉驗證 | matiec 已建置(交叉驗證沒有略過) |
<!-- /auto -->

## 3. 探索性測試與缺陷

### 3.1 測試範圍

<!-- auto:qa -->
| 功能區 | 做了什麼 | 測過且正常的重點 | 缺陷 |
|---|---|---|---:|
| 產生、設定、多 POU 工作區、文件 | 瀏覽器操作 55 個案例(LLM 用本機固定回覆端點),另有 3 支後端探查腳本 | • 修正輪、差異、套用、停止、重複按、切換頁籤時的行為<br>• 12 萬字需求、1,500 行程式、特殊字元<br>• LLM 只回文字、沒有程式碼、HTTP 500、回應被截斷<br>• 工作區 12 個 POU、逐一產生中途失敗後續做 | 17 |
| 模擬與波形 | 11 支瀏覽器探查腳本 + API 探查:事件值 53 種寫法、掃描週期 15 種、執行期錯誤 9 類 × 2 種執行方式 | • ×1 速度誤差 4 % 以內(掃描週期 1–200 ms)<br>• 576 萬次迴圈的程式執行中,暫停、重設與其他頁面仍可用<br>• 19 種型別的輸入欄位、強制與取消 | 8 |
| ST 語言、檢查器、情境測試 | 與獨立編譯器 matiec 逐一比對:運算子 27,000 次、隨機程式 210 支(260,400 個值)、字串函式 5,200 次;隨機情境 274 份(103 萬週期)快轉與逐週期比對;88,386 支故意改壞的程式 | • 計時器、計數器、邊緣偵測、SR / RS、型別轉換邊界值<br>• 檢查器對 88,386 支改壞的程式沒有丟出例外<br>• 列舉、AT 重疊、RETAIN 暖 / 冷啟動、VAR_IN_OUT | 27 |
| 匯出、點位表、機架與類比 | 類比換算與獨立計算比對 795,360 點、瀏覽器與 Python 換算比對 3,276,800 點;PLCopen 匯出再匯入 75 支程式(140,693 個值);約 35 種錯誤機架;5,000 點標籤表 | • 類比換算 0 差異(含斷線、上下衝範圍)<br>• PLCopen 再匯入後逐週期結果相同,情境 43/43<br>• 指令列與網頁輸出逐位元組相同<br>• 8 模組機架畫面約 58 fps | 26 |
| 控制規格(檢查、訪談、簽核、用規格產生) | 回答寫法 162 種、規格 JSON 型別錯誤 10,897 次指令、停止邏輯寫法 26 種(正確 / 寫反各一版)、互鎖運算式 40 種、瀏覽器操作 21 項檢查;另以 120 份真實 LLM 產出的程式稽核極性檢查 | • 沒有來源的內容一律改回 TBD(固定回覆夾帶的 19 項都改回)<br>• 簽核雜湊:重新排版、鍵的順序不影響,內容改變即失效<br>• 10 MB 規格(100 單元、4 萬點位)1 秒內完成檢查 | 13 |
| 安全、穩定性、效能、安裝 | 異常 API 請求 1,484 種;HTML / 屬性注入 265 項(程式碼、情境、點位表、機架、文件、工作區、LLM 回覆、規格);金鑰儲存與外送、伺服器檔案讀取、來源檢查;打包與安裝 | • 異常請求沒有斷線或卡住,最慢 0.06 秒<br>• 金鑰不進瀏覽器儲存空間與錯誤訊息<br>• 路徑跳脫、任意檔案讀取的嘗試全部被拒絕 | 6 |
| 實際案例(真實 LLM) | 5 個全新案例(隧道通風、食品殺菌釜、冷凍庫、射出機取出手臂、食品廠廢水)× 4 個真實模型;每案另有沒給 LLM 看過的保留情境;參考解與 matiec 以隨機輸入比對 51,000 個週期(`docs/test_report_cases.md`) | • 參考解與 matiec 0 差異<br>• 沒通過的程式都有標示,沒有一支被當成完成<br>• 24 小時情境抓到 6 小時變 12 小時的累計錯誤 | 5 |
| 畫面版面 | 5 種寬度(390–1440 px)× 24 個畫面狀態自動掃描:文字重疊、被擠扁的輸入欄、整頁水平捲動(`tests/ui_f2d.js`);另逐張檢查手冊、報告與影片的畫面 | • 規格、產生、模擬、匯出、文件、設定頁在 5 種寬度都沒有重疊<br>• 整頁沒有水平捲動;較寬的表格只在自己的框內捲動 | 2 |
| 發布前審查意見(PR #121、#123、#124) | 逐條核對自動審查的 11 項意見:先在原本的程式重現,修正後重跑;另外重跑 20 支已存檔的真實 LLM 程式,並比對 70 組規格 × 程式的極性檢查 | • 已存檔的真實 LLM 程式,快轉與逐週期的結果相同,過去的評測結論不變<br>• 極性檢查放寬的部分收回後,正確的備援換泵寫法(含縮寫的內部請求)仍不誤報 | 12 |
| **合計** | | | **116** |
<!-- /auto -->

### 3.2 發現並修正的缺陷

嚴重度:**嚴重** = 現場安全或資料外流;**主要** = 結果錯誤、檢查失效或資料遺失;**次要** = 有替代做法或只在少見情況出現;**易用性** = 訊息或操作不清楚。

<!-- auto:defects -->
| 編號 | 嚴重度 | 功能區 | 問題 | 處理 | 說明 |
|---|---|---|---|---|---|
| RE-01 | 嚴重 | 匯出 | L5X:運轉中斷電再上電,馬達會自己重新啟動(Logix 標籤斷電保留,匯出檔沒有歸零) | 已修正 | MainRoutine 開頭加 `IF S:FS THEN` 初始化區塊、AOI 加 Prescan 常式;30 題題庫逐步斷電比對;實機待確認列為 HV-R13 |
| RE-02 | 嚴重 | 機架與類比 | 自動配置位址與 TIA 標籤表會把 WORD / BYTE 點位已佔用的通道再分給別的點位 | 已修正 | 配置時先扣除字組點位佔用的每個通道 |
| SP-01 | 嚴重 | 控制規格 | 規格以 JSON 文字送到伺服器時,`tags` 欄位可以讀出伺服器上任意檔案的內容 | 已修正 | 只接受內容,不讀伺服器檔案(PR #119) |
| CA-01 | 主要 | 控制規格 | 極性檢查把正確的備援換泵(1 號不行 → 停 1 號、開 2 號)報成錯誤,產生時 LLM 會被要求改成相反 | 已修正 | 編號不同的設備、同一分支啟動另一台設備時不算停止條件;寫反的仍會報錯 |
| CA-02 | 主要 | 產生與設定 | 點位表沒有位址時,LLM 把兩個點位放在同一個位址(溫度與壓力都在 %ID0)沒有任何提示,寫一個就蓋掉另一個 | 已修正 | 列為錯誤,指出是哪兩個點位並回饋 LLM |
| GN-01 | 主要 | 產生與設定 | 切換 Provider 時沿用上一家的 API Key:OpenAI 的金鑰會送到 Google | 已修正 | 金鑰、模型、Base URL 各家分開;Embedder 也一樣 |
| GN-02 | 主要 | 產生與設定 | 產生或合併會直接換掉編輯器裡手動修改過的程式,無法復原 | 已修正 | 時間軸與合併結果提供「還原原本的程式」 |
| GN-03 | 主要 | 產生與設定 | 重新整理後需求文字與點位表消失;工作區重新產生主程式時少了點位表,也沒有提示 | 已修正 | 和程式碼草稿一起保留 |
| GN-04 | 主要 | 產生與設定 | 「測試」頁情境 JSON 打錯字時,錯誤送給 LLM 修正,白白呼叫 4 次 | 已修正 | 送出前先檢查並說明 |
| GN-05 | 主要 | 產生與設定 | LLM 用 ```iec 這類標籤並附第二個區塊時,說明文字被當成程式放進編輯器 | 已修正 | 依內容挑出 ST 程式 |
| GN-13 | 主要 | 多 POU 工作區 | 主程式由 LLM 產生後改了點位表,仍顯示「已驗證」,再按一次也不更新位址 | 已修正 | 回到未驗證並說明 |
| GN-17 | 主要 | 產生與設定 | 產生的程式漏掉點位表的點位,或改了名稱、型別、位址時,沒有任何提示,直接顯示通過 | 已修正 | 每一輪核對,回饋 LLM 正確的名稱;自己編的位址列為警告 |
| LT-01 | 主要 | ST 語言與檢查器 | 計時器以「呼叫次數」計時:同一週期呼叫兩次就走兩倍快,錯誤的程式可能通過測試 | 已修正 | 改用 PLC 時鐘差;快轉結果同步驗證 |
| LT-02 | 主要 | ST 語言與檢查器 | 功能塊實例的初值被忽略,沒有任何提示 | 已修正 | 支援;不能套用的寫法報錯 |
| LT-03 | 主要 | ST 語言與檢查器 | WORD_TO_INT、DINT_TO_INT、REAL_TO_INT、REAL_TO_DINT 的結果會超出目標型別 | 已修正 | 環繞到目標型別,與先指派再使用的結果相同 |
| LT-04 | 主要 | ST 語言與檢查器 | 標準函式的具名引數依「位置」而不是名稱對應 | 已修正 | 依名稱對應;名稱錯誤報錯 |
| LT-05 | 主要 | 情境測試 | 情境 JSON 欄位拼錯時檢查整個消失,卻顯示 PASS;型別錯誤顯示 Python 訊息 | 已修正 | 不認得的欄位報錯並提示正確名稱 |
| LT-06 | 主要 | 情境測試 | 情境表格有格式錯誤的格子時,那一步的設定或預期被清空 | 已修正 | 標紅框,保留原內容,不能執行 |
| LT-07 | 主要 | 情境測試 | 含分號、負索引的情境不能用表格模式執行,還會從 JSON 被刪掉 | 已修正 | 來回轉換內容不變 |
| LT-08 | 主要 | 情境測試 | 載入有語法錯誤的情境檔時,畫面仍顯示並執行舊的情境 | 已修正 | 切到 JSON 模式顯示那份檔案 |
| LT-09 | 主要 | 情境測試 | 情境沒有 scan_ms 或指定 profile 時,網頁與指令列的判定相反 | 已修正 | 兩邊用同樣的預設與 profile |
| LT-10 | 主要 | ST 語言與檢查器 | 宣告的初值與陣列上下界從不檢查 | 已修正 | 檢查型別、範圍與上下界,指出行號 |
| LT-11 | 主要 | ST 語言與檢查器 | 運算元型別錯誤到執行時才出現,而且是 Python 內部訊息 | 已修正 | 靜態檢查先報;執行期訊息可讀並附行號 |
| LT-12 | 主要 | ST 語言與檢查器 | FB / FUNCTION 的引數型別沒有檢查 | 已修正 | 檢查 |
| LT-13 | 主要 | ST 語言與檢查器 | 對合法的 IEC 程式報錯(TIME * REAL、BOOL := 1) | 已修正 | 接受 |
| LT-14 | 主要 | 情境測試 | 數值溢位成無限大時,情境結果的 JSON 無法解析,瀏覽器什麼都不顯示 | 已修正 | 以文字傳送,正常顯示 |
| LT-15 | 主要 | ST 語言與檢查器 | FB 以位置引數呼叫時當掉;STRUCT 參數被錯誤拒絕 | 已修正 | 支援;陣列型 STRUCT 整體傳遞仍不支援(v1.1) |
| LT-16 | 主要 | 情境測試 | CASE 覆蓋率在 `--pou` 與空的 ELSE 時計算錯誤 | 已修正 | 只算受測的 POU;空的 ELSE 也算一個分支 |
| LT-17 | 主要 | ST 語言與檢查器 | RIGHT(s, n) 在 n 大於字串長度時結果錯誤 | 已修正 | 修正 |
| LT-18 | 主要 | ST 語言與檢查器 | LINT / ULINT 的除法與 MOD 經過浮點,大數值不準 | 已修正 | 整數運算 |
| LT-19 | 主要 | ST 語言與檢查器 | `a ** b ** c` 由右往左計算 | 已修正 | 依 IEC 由左往右 |
| LT-26 | 主要 | ST 語言與檢查器 | `start AND level` 這種 BOOL 與數值混用(少寫比較)通過檢查,執行時只看數值的第 0 位元 | 已修正 | 報錯(matiec 同樣拒絕) |
| NF-01 | 主要 | 安全與穩定性 | 其他網站的網頁可以對本機伺服器送出請求(沒有檢查來源) | 已修正 | 只服務自己的頁面,其餘回 HTTP 403;可用 `--allow-host` 放行 |
| NF-02 | 主要 | 安全與穩定性 | 伺服器環境變數的 API 金鑰會送到使用者填的任意網址;錯誤訊息可能帶出金鑰 | 已修正 | 環境變數金鑰只送官方網址;訊息遮蔽金鑰 |
| NF-03 | 主要 | 安全與穩定性 | 別人給的規格或情境檔可以夾帶腳本在頁面執行(規格 5 個欄位、情境的預期 / 實際值) | 已修正 | 一律跳脫;265 項注入測試通過 |
| RE-03 | 主要 | 匯出 | L5X 把 LREAL、UINT、UDINT、WORD… 換成較小的型別,完全沒有提示 | 已修正 | 每一種縮小的型別都列出警告與範圍 |
| RE-04 | 主要 | 匯出 | GX Works3 匯出把 64 位元整數截成 32 位元,並用了不存在的型別名稱 | 已修正 | 拒絕匯出並說明 |
| RE-05 | 主要 | 匯出 | SCL:多參數標準函式沒有寫參數名稱,TIA 無法編譯 | 已修正 | 改寫為具名參數;EXPT、ADD… 改成運算子 |
| RE-06 | 主要 | 匯出 | WSTRING 文字在匯出檔中變成空字串 | 已修正 | 文字內容原樣保留 |
| RE-07 | 主要 | 匯出 | L5X:STRUCT 成員與 AOI 的 STRING[n] 變成無效型別 | 已修正 | 改用 Logix 的 STRING 並提醒長度 |
| RE-08 | 主要 | 匯出 | L5X:BOOL 陣列長度不是 32 的倍數,Logix 不接受 | 已修正 | 補到 32 的倍數,整個陣列的複製改為逐元素 |
| RE-09 | 主要 | 匯出 | `ARRAY OF STRING[n]` 無法匯出到四種格式 | 已修正 | 可以匯出 |
| RE-10 | 主要 | ST 語言與檢查器 | WORD_TO_INT 等四個轉換直接用在運算式時沒有環繞到目標型別 | 已修正 | 同 LT-03,一併修正 |
| RE-11 | 主要 | 機架與類比 | 機架交叉檢查對共用通道的輸出 WORD / BYTE 點位顯示「沒有重複」 | 已修正 | 字組點位也逐通道比對 |
| RE-12 | 主要 | 點位表與標籤表 | Excel 存出的 Big5 點位表中文變亂碼;有 BOM 的 .st 與情境檔讀不進來 | 已修正 | UTF-8 / UTF-16 / Big5 自動辨識,看不懂時說明 |
| RV-01 | 主要 | 模擬 | 快轉(預設)時,只在分支內呼叫的計時器停用後再啟用會跑太快:只過 200 ms,1 秒的 TON 就到時,情境的 PASS / FAIL 可能判錯 | 已修正 | 重新呼叫的那一週期不拿來外推;150 支隨機程式快轉與逐週期完全相同。重跑已存檔的真實 LLM 程式,過去的評測結論不變 |
| RV-02 | 主要 | 匯出 | SCL 匯出把 `SUB(IN2 := 2, IN1 := 10)` 寫成 `2 - 10`(虛擬 PLC 算 10 - 2);`DIV`、`MOD`、`EXPT`、比較、三個以上引數的 `CONCAT` 也一樣 | 已修正 | 先依 IEC 參數順序排好再改成運算子;具名與位置引數混用時拒絕匯出 |
| RV-03 | 主要 | 匯出 | L5X 匯出:整個宣告為 `VAR RETAIN` 的 FB 實例,上電時保持值被 AOI 的 Prescan 常式清成初值 | 已修正 | 實例全部保持時不產生 Prescan;同一個 FB 有的保持、有的沒有 → 拒絕並說明改法 |
| RV-04 | 主要 | 控制規格 | 極性檢查:停止鈕與輸出只是編號不同(`stop1_ok` / `pump2_run`)時,寫反了也不報 | 已修正 | 停止鈕 / 急停不適用「另一台」的例外,而且兩者必須是同一種設備 |
| RV-05 | 主要 | 控制規格 | 極性檢查:同一分支順手設定一個內部旗標,停止條件寫反也不報 | 已修正 | 同時設定的必須真的是替代設備;70 組規格 × 程式沒有新的誤報 |
| RV-10 | 主要 | 產生與設定 | 規格單元改名後,「產生」頁選用的單元默默跳回第一個單元,會用錯的規格產生程式 | 已修正 | 選用的單元跟著改名,復原時一起還原(修正 RV-09 時發現) |
| SM-01 | 主要 | 模擬 | 連按兩次「執行」或執行中斷電重啟,出現假的執行期錯誤 | 已修正 | 同一個模擬的請求依序執行 |
| SM-02 | 主要 | 模擬 | 掃描週期空白、0 或負值時計時器停住,仍顯示執行成功 | 已修正 | 說明要填 1 以上的整數 |
| SM-03 | 主要 | 模擬 | 輸入值被默默改掉:`TRUE;` → FALSE、70000 → 4464、字串 → None、ULINT 最大值 → 384 | 已修正 | 依變數型別解析,放不下就說明範圍 |
| SM-04 | 主要 | 模擬 | REAL 溢位時整份批次結果無法顯示 | 已修正 | 照常顯示 +∞ 並說明 |
| SP-02 | 主要 | 控制規格 | 162 種回答寫法有 55 種寫回錯誤的值(「1,500 rpm」→ 1、「不是 NC,是 NO」→ NC、「是錯的」→ 已確認) | 已修正 | 只有一種解讀才寫回,其餘列為未採用並說明;重測 0 種寫錯 |
| SP-03 | 主要 | 控制規格 | 極性檢查把 6 種正確寫法報成錯誤(警示燈、失電煞車、故障狀態等急停恢復),產生時 LLM 會被要求改成錯的 | 已修正 | 判斷輸出是不是「跳脫時才亮」、狀態是不是「因跳脫而進入」 |
| SP-04 | 主要 | 控制規格 | 看不懂的互鎖被略過後,`test --spec` 仍顯示 PASS;結果不是 TRUE / FALSE 的互鎖要到執行才出錯 | 已修正 | 規格檢查先報;驗證時停止 |
| SP-05 | 主要 | 控制規格 | 規格有錯誤(例逾時 -5 秒)時,指令列照樣送給 LLM | 已修正 | 列出錯誤,exit 1,不呼叫 LLM |
| SP-06 | 主要 | 控制規格 | 手改或 LLM 產生的規格欄位型別不對,88 種組合讓指令列當掉 | 已修正 | 指出單元與欄位 |
| SP-07 | 主要 | 控制規格 | 題目沒有題號、或兩個單元都有 Q1 時,回答寫到別題或無法回答 | 已修正 | 自動編成不同題號 |
| SP-08 | 主要 | 控制規格 | 「JSON 編輯」改了還沒套用就簽核:簽到舊內容,修改也消失 | 已修正 | 先擋下並保留修改 |
| SP-09 | 主要 | 控制規格 | AI 擬稿 / 整理期間輸入的回答、表格修改或匯入的規格,被晚到的結果蓋掉 | 已修正 | 期間鎖定;規格被換掉時不套用結果 |
| CA-03 | 次要 | 產生與設定 | LLM 呼叫固定 120 秒逾時,較強的推理模型常常中斷,訊息只有「The read operation timed out」 | 已修正 | 預設 300 秒,可用環境變數 `PLC_ST_LLM_TIMEOUT` 調整;訊息說明怎麼處理 |
| CA-04 | 次要 | 指令列 | `plc-st spec --help` 與 `plc-st spec check --help` 當掉(說明文字的 % 沒有跳脫) | 已修正 | 已修正;測試會對每個子指令執行 --help |
| GN-06 | 次要 | 產生與設定 | 修正輪數沒有上限(填 25 就呼叫 26 次) | 已修正 | 超過上限時拒絕 |
| GN-07 | 次要 | 產生與設定 | 按「停止」之後還會多送一次修正呼叫 | 已修正 | 進行中的呼叫結束就停 |
| GN-08 | 次要 | 產生與設定 | Base URL 結尾斜線、前後空白或漏寫 http:// 時失敗,訊息看不懂 | 已修正 | 自動整理;缺少通訊協定時說明 |
| GN-09 | 次要 | 點位表與標籤表 | 從 Excel 複製貼上的點位表(TAB 分隔)或少了表頭時,每一列都報「缺少 name」 | 已修正 | 自動辨識分隔符號;少了表頭時直接說明 |
| GN-10 | 次要 | 產生與設定 | mock 離線示範不使用有位址的點位表 | 已修正 | 使用 |
| GN-11 | 次要 | 產生與設定 | 多份文件其中一份損壞時全部中止;Big5 文件變成亂碼卻顯示成功 | 已修正 | 其他文件照常加入,並說明哪一份失敗 |
| GN-14 | 次要 | 多 POU 工作區 | POU 可以取名 IF、TON、BOOL,LLM 白白呼叫 4 次 | 已修正 | 產生前擋下 |
| GN-15 | 次要 | 多 POU 工作區 | 主程式分頁改名後,合併出來的程式仍是舊名稱,沒有提示 | 已修正 | 列為警告 |
| GN-18 | 次要 | 產生與設定 | LLM 在註解裡夾帶程式碼區塊時,註解的後半段被當成程式開頭 | 已修正 | 去掉落單的註解 |
| LT-20 | 次要 | ST 語言與檢查器 | IF、迴圈與宣告的錯誤沒有行號 | 已修正 | 附行號 |
| LT-21 | 次要 | ST 語言與檢查器 | 檢查器漏掉 matiec 會報的錯誤:負索引、縮小指派、寫入 FB 輸出、改寫迴圈變數 | 已修正 | 補上(可能遺失資料的列為警告) |
| LT-22 | 次要 | ST 語言與檢查器 | 合法寫法被拒絕:`&`、小寫型別前綴、CONTINUE、檔頭 BOM | 已修正 | 接受 |
| LT-23 | 次要 | ST 語言與檢查器 | STRING(n) 的長度上限在 STRUCT 欄位、參數與強制值沒有作用 | 已修正 | 一律套用 |
| LT-24 | 次要 | 情境測試 | 情境執行沒有時間上限;程式改過之後仍顯示舊結果的 PASS | 已修正 | 逾時停止並說明;標示「結果已過期」 |
| NF-04 | 次要 | 安全與穩定性 | 1,484 種異常請求有 191 種回 HTTP 502 與 Python 內部訊息 | 已修正 | 回 400 並指出欄位;重測 0 種 |
| NF-05 | 次要 | 安全與穩定性 | 格式錯誤的 HTTP 請求(Content-Length、非 JSON、巢狀太深)沒有明確回應 | 已修正 | 回 400 |
| NF-06 | 次要 | 安全與穩定性 | 全選 360 行縮排約 9 秒 | 已修正 | 2 秒以內 |
| RE-13 | 次要 | 機架與類比 | 類比點位宣告成 WORD / UINT 時,斷線與負值顯示成上溢 | 已修正 | 依 16 位元原始值判讀 |
| RE-14 | 次要 | 機架與類比 | `test --rack` 接受有錯誤的機架並顯示 PASS | 已修正 | 先列出組態錯誤,exit 1 |
| RE-15 | 次要 | 機架與類比 | 強制值超出變數範圍時,繞回變成相反方向的故障 | 已修正 | 拒絕並說明可輸入範圍 |
| RE-16 | 次要 | 匯出 | 有語法錯誤的程式仍可匯出 | 已修正 | 六種格式都先檢查語法 |
| RE-17 | 次要 | 匯出 | SCL 匯出改寫了字串與註解裡的 `STRING(n)` | 已修正 | 只改宣告 |
| RE-18 | 次要 | 點位表與標籤表 | 點位註解有換行(Excel Alt+Enter)時,CODESYS / GX Works3 / Sysmac 標籤表壞掉 | 已修正 | 換行換成空白 |
| RE-19 | 次要 | 匯出 | 註解含控制字元時產生損壞的檔案 | 已修正 | 去掉 XML 不允許的字元 |
| RE-20 | 次要 | 機架與類比 | 錯誤的情境、回授、機架或槽號輸入顯示 Python 內部訊息 | 已修正 | 指出是哪個欄位、該怎麼寫 |
| RE-21 | 次要 | 點位表與標籤表 | 點位表有空白列或多行註解時,錯誤訊息的行號不對 | 已修正 | 用檔案的實際行號 |
| RE-22 | 次要 | 機架與類比 | 自己設定的機架被示範或範例取代、清除時沒有確認 | 已修正 | 先確認,按取消時不變 |
| RE-26 | 次要 | 匯出 | 匯出預覽只顯示前 400 行,較長的 SCL 看不到檔尾的背景 DB 與主程式 OB | 已修正 | 上限提高到 5,000 行 |
| RV-06 | 次要 | ST 語言與檢查器 | 常數分段宣告而且互相引用時,檢查通過、執行時報 unknown variable | 已修正 | 依相依順序建立常數 |
| RV-07 | 次要 | ST 語言與檢查器 | FB 層層引用時檢查時間倍增(22 層約 10 秒) | 已修正 | 每個型別只走一次;40 層不到 0.1 秒 |
| RV-08 | 次要 | 控制規格 | 單元名稱叫 `uut` 時,互鎖引用 FB 內部點位的單元測試報 unknown member | 已修正 | 執行時換成測試外殼實際的實例名稱 |
| RV-09 | 次要 | 多 POU 工作區 | 規格單元改名 / 合併後按「復原」,工作區 POU 的對應沒有還原,驗證報找不到單元 | 已修正 | 復原點一併記錄 POU 對應;之後手動改過的不覆蓋 |
| RV-11 | 次要 | 實際案例 | 範例取出手臂:上電時模具已經開著,切到自動後不會取那一次,與需求不符 | 已修正 | 只有警報復歸後才略過這次開模 |
| RV-12 | 次要 | 實際案例 | 範例殺菌釜:溫度反覆掉下來時,實際 55 秒只累計 50 秒,超過需求的 1 % 誤差 | 已修正 | 以毫秒累計,暫停時不捨去不足一秒的部分 |
| SM-05 | 次要 | 模擬 | ×1「即時」速度不準:20 ms 快 20 %、35 ms 慢 30 % | 已修正 | 依實際經過時間補足;誤差 4 % 以內 |
| SM-06 | 次要 | 模擬 | IF / CASE / 迴圈條件出錯時沒有行號,編輯器標不到位置 | 已修正 | 附行號 |
| SM-07 | 次要 | 模擬 | 執行中按單步鍵,之後又自己繼續跑 | 已修正 | 停下來前進一個週期 |
| SP-10 | 次要 | 控制規格 | 回答檔只認得一種寫法;續行、null、物件被默默丟掉或存成文字 | 已修正 | 接受常見寫法;沒採用的行列出來 |
| SP-11 | 次要 | 控制規格 | 規格有單元在程式裡找不到時沒有提示;`--unit` 在 check 與 test 接受的名稱不同 | 已修正 | 列為警告;兩邊相同 |
| SP-12 | 次要 | 控制規格 | 常數寫成 `60.0 / 2.0`、`LTIME#90s` 時說「沒有初值」,無法比對 | 已修正 | 可計算的常數都比對 |
| SP-13 | 次要 | 控制規格 | 逾時 0 秒或 1e12 秒、負的回差、重複題號、2026-02-31 的簽核日期通過檢查 | 已修正 | 報錯 |
| UI-01 | 次要 | 畫面版面 | 手機寬度(或右欄拉窄)時,情境表格的「設定輸入」「預期輸出」只剩 9 px,看不到也改不了 | 已修正 | 每一步改成直式,欄位 240 px |
| UI-02 | 次要 | 畫面版面 | 機架通道表的類比「量程」說明疊在「來源」連結上,兩邊都看不清楚 | 已修正 | 欄寬依內容調整 |
| GN-12 | 易用性 | 產生與設定 | 需求空白時顯示內部訊息 | 已修正 | 說明要填什麼,游標移到該欄 |
| GN-16 | 易用性 | 多 POU 工作區 | 用到排在後面的功能塊時,訊息說「平台不支援這個型別」 | 已修正 | 直接說要調整順序 |
| LT-25 | 易用性 | 情境測試 | 變數晶片漏掉有位址的變數;回授規則名稱重複;重新整理後情境消失 | 已修正 | 修正;情境會保留 |
| RE-23 | 易用性 | 機架與類比 | 清空「組態 JSON」就刪掉機架並收起面板 | 已修正 | 清空只提示,貼上新內容後生效 |
| RE-24 | 易用性 | 機架與類比 | 小量程的工程值看不出變化(半量程顯示 0.00 MPa) | 已修正 | 依量程決定小數位數 |
| RE-25 | 易用性 | 匯出 | 匯出頁:編輯器空白時顯示內部訊息;程式有檢查錯誤時沒有提醒 | 已修正 | 說明要做什麼;最上面提示檢查錯誤 |
| SM-08 | 易用性 | 模擬 | 時間長度 1.1h 多算 1 個週期;超過上限時的訊息看不出怎麼調整 | 已修正 | 修正;說明要縮短時間或加大掃描週期 |
| CA-05 | 文件 | 情境測試 | 情境 `restart` 之後現場輸入回到初值,手冊沒有說明,容易把「輸入沒有重新設定」誤認為程式錯誤 | 已修正 | 手冊中英文 18.2 節補上說明與寫法 |
<!-- /auto -->

### 3.3 程式碼審查發現的缺陷(F2a、F2c)

同一天另外兩次工作逐條核對 PR #116–#120 的審查意見並再審查一次範例程式,修正 13 項,不含在上表。最重要的兩項都在地熱範例 `FB_PlantMaster`:
急停一解除(主汽閥還沒關到位)泵與風扇會自己恢復;鎖定中「關到位」極限開關斷線,停著的泵會自己啟動。
改為自保持後,以隨機輸入跑 60,000 週期,違規由 647 次降為 0。完整清單見 [`docs/test_report_F2a.md`](test_report_F2a.md)、[`docs/test_report_F2c.md`](test_report_F2c.md)。

沒有列為缺陷、但使用時要知道的行為見 [第 6 節](#6-已知限制)。

## 4. 功能驗收

### 功能矩陣

<!-- auto:matrix -->
| # | 功能區 | 案例 | 通過 | 檢查 | 截圖 | 手冊 |
|---:|---|---:|---:|---:|---:|---|
| 1 | [安裝、啟動與介面](#area-1) | 2 | 2 | 4 | 1 | 1.1、2、18.3 |
| 2 | [控制規格(客戶需求 → 簽核)](#area-2) | 11 | 11 | 42 | 10 | 6.4、6.5、16.1、16.3、16.4 |
| 3 | [需求輸入與點位表](#area-3) | 6 | 6 | 18 | 4 | 3、5.1、9.2、18.1 |
| 4 | [LLM 產生與自動修正](#area-4) | 9 | 9 | 27 | 7 | 2、4、5、5.2、6、8、14 |
| 5 | [多 POU 工作區](#area-5) | 5 | 5 | 15 | 3 | 5.3 |
| 6 | [靜態檢查與廠牌 Profile](#area-6) | 7 | 7 | 19 | 3 | 6、6.1、6.2、6.3、13 |
| 7 | [虛擬 PLC 模擬](#area-7) | 8 | 8 | 23 | 6 | 7、7.1、7.2、7.3、17 |
| 8 | [S7-1200 機架與類比量程](#area-8) | 5 | 5 | 14 | 3 | 7.5、10 |
| 9 | [情境測試與覆蓋率](#area-9) | 8 | 8 | 23 | 6 | 8、8.1、8.2、13、14、18.2 |
| 10 | [匯出到各廠牌](#area-10) | 7 | 7 | 25 | 5 | 9、9.1、9.2、9.3、9.4、10、13 |
| 11 | [廠內文件檢索(RAG)](#area-11) | 2 | 2 | 5 | 2 | 11 |
| 12 | [綜合範例](#area-12) | 2 | 2 | 6 | 2 | 15、16 |
| 13 | [版面、主題與可用性](#area-13) | 6 | 6 | 16 | 4 | 8、12、18.3 |
| 14 | [指令列與實務題庫](#area-14) | 5 | 5 | 15 | 0 | 13、14、17 |
| 15 | [強健性與安全](#area-15) | 5 | 5 | 12 | 0 | 1.1、6.5、8、17 |
<!-- /auto -->

每個案例列出步驟、預期、實際與檢查項目;截圖上的編號對應圖說。指令列案例附實際輸出(過長時省略中間)。

<!-- auto:acceptance -->
<a id="area-1"></a>

### 4.1 安裝、啟動與介面

#### AT-1.1 指令列可執行並顯示版本 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 執行 `plc-st --version` | 顯示版本號 |
| 2. 執行 `plc-st --help` | 列出全部子指令 |

**實際**:python -m plc_st 1.0.0rc1;--help 列出 run、check、export、generate、workspace、spec、hw、test、bench、eval、serve、tags、index、search(手冊 1.1)

檢查:✔ 版本號格式正確、✔ 說明列出 14 個主要子指令

```
$ plc-st --version
python -m plc_st 1.0.0rc1
[exit 0]
```

```
$ plc-st --help
usage: python -m plc_st [-h] [--version]
                        {run,check,spec,tags,generate,test,workspace,merge,index,search,export,assumptions,eval,bench,profiles,hw,serve} ...

PLC Structured Text(IEC 61131-3)產生、檢查、模擬、情境測試與多廠牌匯出

positional arguments:
…(共 33 列)
  --version             show program's version number and exit
[exit 0]
```

#### AT-1.2 Web UI 載入:七個頁籤、狀態列、快捷鍵切換 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 瀏覽器開啟 http://127.0.0.1:8765 | 頁籤依序為 規格 / 產生 / 模擬 / 測試 / 匯出 / 文件 / 設定 |
| 2. 依序按 Alt+0 ~ Alt+6 | 每個快捷鍵切到對應頁籤 |
|  | 沒有 JavaScript 錯誤 |

**實際**:頁籤:規格、產生、模擬、測試、匯出、文件、設定;Profile 選單 9 種;快捷鍵 7/7 正確(手冊 2、18.3)

檢查:✔ 頁籤順序正確、✔ Alt+0 ~ Alt+6 都切到正確頁籤

![AT-1.2 主畫面 ① 廠牌 Profile ② 狀態列 ③ 頁籤導覽 ④ ST 編輯器 ⑤ 頁籤內容 ⑥ 問題 / 輸出](screenshots/v1_acceptance/01_2_overview.png)

<a id="area-2"></a>

### 4.2 控制規格(客戶需求 → 簽核)

#### AT-2.1 客戶需求 → AI 規格草稿,沒有來源的內容改回 TBD — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 「規格」頁選範例需求「小型地熱發電示範機組輔機」→「載入範例需求」 | 需求文字與 repo 的檔案相同 |
| 2. 載入 `gpt-5.4-mini` 對這份需求的真實草稿(內建,未修改) | 拆成 4 個單元、提出 37 個待確認問題 |
| 3. 查看摘要、I/O 估算與「已改回 TBD」清單 | 接點極性、互鎖、安全責任沒有引用原文的 17 項改回 TBD,完整度約 50 % |

**實際**:單元:Separator、CoolingWaterPumpSet、CoolingTower、PlantMaster;未回答 37 / 37;改回 TBD 17 項;完整度 50%(79/158);DI 10 → 12、DQ 14 → 17、AI 3 → 4、AQ 0 → 0(手冊 6.5、16.1)

檢查:✔ 需求文字 = examples/geothermal/request.txt、✔ 4 個單元、✔ 37 題都還沒回答、✔ 17 項改回 TBD、✔ 完整度 50 % 左右

![AT-2.1 AI 草稿摘要 ① 單元拆分、控制功能、I/O 估算與改回 TBD 的項目](screenshots/v1_acceptance/02_1_draft.png)

#### AT-2.2 37 題回答寫回規格;不能寫成互鎖的條件不採用 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 填入示範工程師的 37 個回答(`examples/geothermal/02_answers.txt`) | 回答寫回對應欄位,完整度提高到 99 % 以上 |
| 2. 按「帶入回答再整理」 | 「不會自己重新啟動」不是每個掃描週期都成立的條件 → 未採用並說明 |
|  | 還有錯誤時不能產生 |

**實際**:⚠ 寫回 62 項 · 完整度 50% → 99.4% · 未採用 1 項;未採用Q36不是單純的確認,也不是條件式;同意請只回答「確認」,要修改請寫「expr: 條件」(例:expr: NOT (pump AND low_level))(手冊 16.1)

檢查:✔ 寫回 62 項、✔ 完整度 ≥ 99 %、✔ 1 項未採用、✔ 說明未採用的原因(Q36)、✔ 規格還有錯誤 → 用規格產生停用

![AT-2.2 待確認問題 ① 逐題回答 ② 未回答題數](screenshots/v1_acceptance/02_2_answers.png)

![AT-2.2 回答帶入後 ① 完整度與待補清單](screenshots/v1_acceptance/02_2_after.png)

#### AT-2.3 表格直接補 TBD:來源自動標示、題目自動結案、非數字不寫入 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 以離線示範草稿(mock)開始 | 切到編輯模式並聚焦該欄 |
| 2. 在「規格內容」按 LEVEL_HIGH 的 **TBD** | 來源自動設為「使用者」,對應的問題自動結案,完整度上升 |
| 3. 輸入 85;再改成「85%」 | 「85%」標紅並說明,規格仍是 85 |

**實際**:完整度 36.1%(13/36) → 41.7%(15/36);LEVEL_HIGH = 85(來源 user);輸入「85%」→ ✘ 「85%」不是數字:數值只填數字,單位填在右邊欄位(例 85、-12.5);還沒決定請清空(= TBD)(手冊 6.5)

檢查:✔ 寫入 85、來源 user、✔ 題目結案:未回答 8 / 9、✔ 完整度上升、✔ 85% → 紅框說明,規格不變

![AT-2.3 規格表格編輯 ① 直接輸入數值 ② 來源自動設為使用者](screenshots/v1_acceptance/02_3_edit.png)

#### AT-2.4 點位改名連動,合併單元時列出衝突 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 把點位改名為 `estop_healthy` | 互鎖條件、安全功能一起改名,沒有新的錯誤 |
| 2. 新增單元 AlarmLamp,放一個同名但型別不同的點位 | 型別衝突 → 不合併,說明哪個欄位衝突 |
| 3. 合併兩個單元 |  |

**實際**:estop_ok → estop_healthy,互鎖變成「estop_healthy OR NOT pump_run」;合併:✘ AlarmLamp 與 TransferPump 有 1 處衝突,請先在表格改名或改成一致再合併: - pump_run 的型別:AlarmLamp 為 INT,TransferPump 為 BOOL(手冊 6.5)

檢查:✔ 互鎖條件同步改名、✔ 安全功能同步改名、✔ 沒有新的錯誤、✔ 列出衝突、不合併

![AT-2.4 合併單元 ① 合併衝突說明 ② 同名點位、型別不同](screenshots/v1_acceptance/02_4_merge.png)

#### AT-2.5 簽核;內容一改變,簽核立即失效 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入定稿規格(完整度 100 %) | 顯示簽核人、日期與規格雜湊 |
| 2. 簽核人填「驗收工程師」→「簽核規格」 | 改變後立即顯示「簽核已失效」 |
| 3. 把一個設定值改成別的數字 | 復原到簽核時的內容 → 恢復有效 |
| 4. 按「復原」 |  |

**實際**:✔ 驗收工程師 於 2026-12-23 簽核(雜湊 5118c45623490dd4) → 改成 301 後:✘ 簽核失效:規格在 驗收工程師 2026-12-23 簽核後已改變(雜湊 5118c45623490dd4 → 480dba80396811eb) → 復原後有效(手冊 6.5)

檢查:✔ 完整度 100 %、✔ 簽核資訊正確、✔ 修改後簽核失效、✔ 復原後簽核恢復有效

![AT-2.5 簽核 ① 內容改變 → 簽核失效](screenshots/v1_acceptance/02_5_stale.png)

#### AT-2.6 用規格產生單一程式:點位、需求、情境一次帶入,檔頭附極性與簽核 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入「水塔供水」規格並簽核 | 「產生」頁顯示使用中的規格 |
| 2. 按「產生此單元」(離線示範 provider:mock) | 程式常數等於規格數值,檔頭附接線極性、安全責任與簽核 |
|  | 產生後核對與規格一致 |

**實際**:mock provider(離線示範,不是真實 LLM);完成(修正 1 輪,RAG 片段 0);WaterTank · 完整度 100% · ✔ 已簽核 · 雜湊 5118c45623490dd4;常數 LEVEL_ON = 300、LEVEL_OFF = 800、ALARM_HIGH_SP = 950、ALARM_LOW_SP = 100(手冊 6.5)

檢查:✔ 使用控制規格已勾選、✔ 檔頭附簽核、✔ 檔頭附接線極性、✔ 4 個設定值常數與規格相同

![AT-2.6 用規格產生 ① 使用中的規格 ② 現場極性與安全責任變成檢核清單 ③ 檔頭附規格的極性與簽核](screenshots/v1_acceptance/02_6_generated.png)

#### AT-2.7 依單元建立多 POU 工作區:每個單元一個 FB,主程式自動接線 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入地熱輔機定稿規格(4 單元、已簽核) | 4 個 FUNCTION_BLOCK(由 LLM 依規格產生)+ 主程式(由規格自動產生) |
| 2. 按「依單元建立多 POU 工作區」 | 主程式把單元間的訊號接好 |

**實際**:FB_Separator、FB_PlantMaster、FB_CoolingWaterPumpSet、FB_CoolingTower、Main;主程式 103 列、28 條輸入接線(手冊 16.3)

檢查:✔ 4 個 FB 由 LLM 產生、✔ 主程式是產生好的程式碼、✔ 主程式宣告 4 個實例並接線

![AT-2.7 依單元建立的工作區 ① 4 個 FB + 主程式 ② 自動產生的接線主程式](screenshots/v1_acceptance/02_7_workspace.png)

#### AT-2.8 程式與規格一致檢查:常數改錯、急停極性寫反都抓得到 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入地熱輔機定稿規格,編輯器放參考程式 | 參考程式符合規格 |
| 2. 「檢查編輯器程式」→ 一致 | 指出哪個常數與規格不同 |
| 3. 把高高液位設定值改成 95 再檢查 | 急停寫反 → 情境不通過 |
| 4. 指令列:急停極性寫反的程式跑規格的互鎖與情境 |  |

**實際**:參考程式:✔ 編輯器程式與規格「WaterTank」一致;改錯後:✘ 編輯器程式與規格「WaterTank」有 1 處不一致 error line 20: spec[WaterTank]: 設定值 ALARM_HIGH_SP 程式為 960,規格為 950;急停寫反:exit 1(手冊 6.4、16.4)

檢查:✔ 參考程式一致、✔ 指出 ALARM_HIGH_SP 與規格不同、✔ 急停極性寫反 → 情境不通過

```
$ plc-st test <tmp>/estop_reversed.st examples/geothermal/geothermal.scenario.json --spec examples/geothermal/03_final.spec.json
模擬 8 h 17 min 49 s(298,690 個掃描週期;快轉跳過 298,496 個 = 99.94%)· 耗時 0.07 s
設備回授 5 條規則 · 觸發 3 次(主汽閥開到位 0、主汽閥關到位 1、泵1建壓 0、泵2建壓 0、補水後水位恢復 2)
類比通道:SeparatorLevel 4-20mA(0…27648 = 4…20 mA) → 0…100 %;SeparatorPressure 4-20mA(0…27648 = 4…20 mA) → 0…10 bar;ReturnWaterTemperature 4-20mA(0…27648 = 4…20 mA) → 0…100 °C
FAIL step 上電待機:全部停止、沒有警報: AlarmLamp expected False got True
FAIL step 按啟動 → 1 號泵先轉,主汽閥不開: Pump1RunCmd expected True got False
FAIL step 建壓後才開主汽閥: MainSteamValveCmd expected True got False
…(共 63 列)
說明:[PlantMaster] 互鎖「AlarmLampOnAnyAlarm」引用晚一個掃描週期的單元間訊號(CoolingTowerAlarm、CoolingWaterPumpAlarm),整合情境不逐週期檢查(單元情境仍會檢查)
[exit 1]
```

![AT-2.8 程式與規格不一致 ① 與規格不同的常數 ② 點一下跳到該行](screenshots/v1_acceptance/02_8_mismatch.png)

#### AT-2.9 指令列走完規格流程:草稿 → 回答 → 檢查 → 簽核 → 點位表 → 情境 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. `spec refine` 帶入回答 | 每一步都有檔案輸出 |
| 2. `spec check` 檢查定稿 | 定稿完整度 100 %、0 錯誤 |
| 3. `spec sign` 簽核、`spec tags` 匯出點位表、`spec scenario` 產生情境骨架 | 點位表可再被 `plc-st tags` 讀取 |

**實際**:完整度 100.0%(215/215)· 簽核:示範工程師 於 2026-12-23 簽核(雜湊 0e886db297e1659f);情境骨架 7 步、3 條不變式(手冊 6.4)

檢查:✔ 定稿 100 %、✔ 簽核寫入檔案、✔ 點位表 → VAR 宣告、✔ 情境骨架附互鎖不變式

```
$ plc-st spec refine examples/geothermal/01_draft.spec.json --answers examples/geothermal/02_answers.txt -o <tmp>/refined.json
略過(不是「題號: 回答」):(自行撰寫的匿名範例:示範工程師逐題回答 01_draft.spec.json 的 37 個待確認問題;數值皆為示範值,不是任何實際專案)
略過(不是「題號: 回答」):用法:plc-st spec refine examples/geothermal/01_draft.spec.json --answers examples/
略過(不是「題號: 回答」):只有「Qn: 回答」的行會被讀取,其他行(# 開頭的題目)是給人看的。
寫回 Q4:SEP_LEVEL_HIGH = 60
…(共 107 列)
wrote <tmp>/refined.json
[exit 0]
```

```
$ plc-st spec check examples/geothermal/03_final.spec.json
完整度 100.0%(215/215)· 簽核:示範工程師 於 2026-12-23 簽核(雜湊 0e886db297e1659f)
info: [PlantMaster] safety EmergencyStop: 由認證安全裝置實作;主控 PLC 程式只能是功能層備援,不可取代
info: [PlantMaster] safety SeparatorHighPressureTrip: 由認證安全裝置實作;主控 PLC 程式只能是功能層備援,不可取代
[exit 0]
```

```
$ plc-st spec sign examples/spec/water_tank.spec.json --by 驗收工程師 --date 2026-12-23 -o <tmp>/signed.json
signed by 驗收工程師 2026-12-23 hash 5118c45623490dd4 -> <tmp>/signed.json
[exit 0]
```

```
$ plc-st spec tags examples/geothermal/03_final.spec.json --unit Separator -o <tmp>/sep.csv
wrote <tmp>/sep.csv (7 points)
[exit 0]
```

```
$ plc-st tags <tmp>/sep.csv
VAR_OUTPUT
  SeparatorAlarm : BOOL; (* 分離器警報 *)
  SeparatorTrip : BOOL; (* 分離器跳脫(高高液位 / 高壓 / 訊號故障),鎖定到復歸 *)
END_VAR
VAR
  SeparatorLevel AT %IW112 : INT; (* 分離器液位計 4-20 mA,0–100 % = 原始值 0…27648 [斷線=-32768] *)
  SeparatorPressure AT %IW114 : INT; (* 分離器壓力計 4-20 mA,0–10 bar = 原始值 0…27648 [斷線=-32768] *)
  DrainValveCmd AT %Q0.0 : BOOL; (* 排水閥開關命令 *)
…(共 11 列)
END_VAR
[exit 0]
```

#### AT-2.10 「JSON 編輯」改了還沒套用就簽核:先擋下,修改不會消失 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入水塔範例,展開「JSON 編輯」把啟動液位 300 改成 310 | 第一次簽核被擋下並說明 |
| 2. 直接按「簽核規格」 | 套用後簽核的是 310 |
| 3. 套用 JSON 後再簽核 |  |

**實際**:已載入範例規格:水塔供水(9 點、互鎖 3、安全功能 2) | 「JSON 編輯」有修改還沒有套用:請先按「套用 JSON」,或按「放棄修改」(手冊 6.5)

檢查:✔ 沒有簽到舊內容、✔ 修改還在、✔ 說明要先套用、✔ 簽核的是 310

![AT-2.10 JSON 未套用 ① 改了還沒套用 ② 先套用或放棄修改](screenshots/v1_acceptance/02_10_json_dirty.png)

#### AT-2.11 極性檢查:正確的警示燈與故障狀態不誤報,停止極性寫反會報 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 以水塔規格檢查「急停時亮燈、急停恢復才離開故障狀態」的正確程式 | 正確程式 0 個極性錯誤 |
| 2. 把停止條件寫反再檢查 | 寫反時指出哪個輸入、該怎麼寫 |

**實際**:error: line 5: spec[M]: 極性:motor 的自保持條件含 `stop`,但 stop 為 NO 接點(按下 / 觸發 / 斷線時 = TRUE):正常(未觸發)時 motor 無法運轉;應寫成 `NOT stop`(手冊 6.4)

檢查:✔ 正確程式 0 錯誤、✔ 寫反:stop 與 estop_ok 都報

```
$ plc-st check <tmp>/good.st --spec <tmp>/m.spec.json
[exit 0]
```

```
$ plc-st check <tmp>/bad.st --spec <tmp>/m.spec.json
error: line 5: spec[M]: 極性:motor 的自保持條件含 `stop`,但 stop 為 NO 接點(按下 / 觸發 / 斷線時 = TRUE):正常(未觸發)時 motor 無法運轉;應寫成 `NOT stop`
error: line 5: spec[M]: 極性:motor 的自保持條件含 `NOT estop_ok`,但 estop_ok 為 NC 接點(按下 / 觸發 / 斷線時 = FALSE):正常(未觸發)時 motor 無法運轉;應寫成 `estop_ok`
[exit 1]
```

<a id="area-3"></a>

### 4.3 需求輸入與點位表

#### AT-3.1 貼上點位表立即預覽:統計、位址、接線極性 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 「產生」頁貼上 6 點點位表(含 NC 停止鈕、急停、類比輸入) | 依輸入 / 輸出統計點數,列出位址 |
| 2. 查看預覽 | 說明欄顯示接線極性(例 NC;TRUE = 急停未按下) |
| 3. 按「點位表 → VAR 宣告」 | 編輯器出現有位址的 VAR 宣告 |

**實際**:預覽:點位預覽 輸入 4;宣告例:estop_ok AT %I0.2 : BOOL; (* 急停迴路正常 [NC; TRUE=急停未按下; 斷線=FALSE; 安全=backup] *)(手冊 5.1、18.1)

檢查:✔ 顯示極性、✔ 沒有錯誤、✔ 6 個點位都有位址

![AT-3.1 點位表預覽 ① 每個點位的方向、位址與接線極性 ② 轉成 VAR 宣告](screenshots/v1_acceptance/03_1_preview.png)

#### AT-3.2 錯誤的點位表:標示哪一列、為什麼,而且不呼叫 LLM — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 貼上有重複名稱、不合法識別字與型別錯誤的點位表 | 錯誤列標紅並說明 |
| 2. 按「產生 ST」 | 產生被擋下,沒有呼叫 LLM |

**實際**:標紅 2 列:3 start BOOL 內部 %I0.1 ✘ 與第 2 行名稱重複 / 4 2nd pump BOOL 內部 %Q0.0 ✘ name '2nd pump' 不是合法識別字(手冊 5.1)

檢查:✔ 標出 2 列錯誤(重複、不合法名稱)、✔ 型別打錯(INTT)提醒、✔ 沒有送出產生請求、✔ 編輯器內容不變

![AT-3.2 點位表錯誤 ① 錯誤的列與原因](screenshots/v1_acceptance/03_2_bad_tags.png)

#### AT-3.3 上傳 Excel 存出的 Big5 點位表,中文註解正確 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 上傳以 Big5 編碼存檔的 CSV(繁體中文 Windows 的 Excel「CSV(逗號分隔)」) | 中文註解正確顯示 |
|  | 指令列讀同一個檔案結果相同 |

**實際**:註解:啟動按鈕、馬達(Web 與指令列相同)(手冊 5.1)

檢查:✔ Web:啟動按鈕、馬達、✔ CLI 相同

```
$ plc-st tags <tmp>/big5.csv
VAR
  start AT %IX0.0 : BOOL; (* 啟動按鈕 *)
  motor AT %QX0.0 : BOOL; (* 馬達 *)
END_VAR
[exit 0]
```

#### AT-3.4 五種廠牌的標籤表下載 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 貼上點位表 | 五個檔案都能下載,內容包含點位名稱與中文註解 |
| 2. 依序選 TIA Portal、Studio 5000、GX Works3、Sysmac Studio、CODESYS 並按「下載」 |  |

**實際**:tags_tia.xlsx(2,154 bytes)、tags_logix.CSV(1,204 bytes)、tags_gxworks.txt(531 bytes)、tags_sysmac.txt(608 bytes)、tags_codesys.gvl.st(453 bytes)(手冊 9.2)

檢查:✔ tags_tia.xlsx 內容正確、✔ tags_logix.CSV 內容正確、✔ tags_gxworks.txt 內容正確、✔ tags_sysmac.txt 內容正確、✔ tags_codesys.gvl.st 內容正確

![AT-3.4 標籤表匯出 ① 目標廠牌 ② 下載 ③ 提醒與對映說明](screenshots/v1_acceptance/03_4_tag_export.png)

#### AT-3.5 VAR 宣告放進程式後可直接通過檢查 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 點位表 → VAR 宣告 | 0 錯誤 |
| 2. 在宣告後補上一行自保持邏輯並檢查 |  |

**實際**:check:1 則提醒、0 error(手冊 5.1)

檢查:✔ check exit 0

```
$ plc-st tags <tmp>/p.csv
VAR
  start_pb AT %I0.0 : BOOL; (* 啟動按鈕 [NO; TRUE=按下] *)
  stop_pb AT %I0.1 : BOOL; (* 停止按鈕 [NC; TRUE=未按下; 斷線=FALSE] *)
  estop_ok AT %I0.2 : BOOL; (* 急停迴路正常 [NC; TRUE=急停未按下; 斷線=FALSE; 安全=backup] *)
  level AT %IW96 : INT; (* 水槽液位原始值 *)
  pump_run AT %Q0.0 : BOOL; (* 泵浦接觸器 *)
  alarm_lamp AT %Q0.1 : BOOL; (* 警報燈 *)
END_VAR
[exit 0]
```

```
$ plc-st check <tmp>/p.st --profile siemens-s7-1200
warning: line 3: dialect: in TIA Portal absolute addresses belong in the PLC tag table; the SCL export moves located variables there
[exit 0]
```

#### AT-3.6 從 Excel 複製貼上點位表(TAB 分隔);少了表頭時說明 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 貼上 TAB 分隔的表格(從 Excel 選取後複製的格式) | 自動辨識分隔符號,預覽與 CSV 相同 |
| 2. 再貼上沒有表頭的表格 | 說明第一列要寫欄位名稱 |

**實際**:點位預覽 ✘ 1 處錯誤 第一列必須是表頭(欄位名稱,例:name,type,direction,init,comment,address),目前是「start_pb,BOOL,IN,,啟動按鈕,%I0.0,NO,按下,,none」(手冊 3、18.1)

檢查:✔ TAB 分隔的預覽與 CSV 相同、✔ 指令列也能讀、✔ 少了表頭時說明

```
$ plc-st tags <tmp>/x.tsv
VAR
  start_pb AT %I0.0 : BOOL; (* 啟動按鈕 [NO; TRUE=按下] *)
…(共 8 列)
END_VAR
[exit 0]
```

![AT-3.6 從 Excel 貼上 ① 從 Excel 貼上(TAB 分隔) ② 預覽與 CSV 相同](screenshots/v1_acceptance/03_6_excel_paste.png)

<a id="area-4"></a>

### 4.4 LLM 產生與自動修正

#### AT-4.1 初稿 → 檢查 → 自動修正 → 差異比較(離線示範) — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 「設定」選 mock(離線示範) | 初稿有未宣告變數 → 修正 1 輪後通過 |
| 2. 用預設需求按「產生 ST」 | 時間軸列出每輪錯誤與耗時,差異標出新增的宣告 |

**實際**:mock provider(離線示範,不是真實 LLM):每輪錯誤數 1 → 0;差異:初稿 → 第 1 輪 +1 −0(手冊 5.2)

檢查:✔ 情境驗證使用預設勾選、✔ 初稿有錯、修正 1 輪後 0 錯、✔ 差異顯示新增 alarm_lamp 宣告

![AT-4.1 自動修正流程 ① 初稿 → 第 1 輪修正 ② 修正前後差異](screenshots/v1_acceptance/04_1_repair.png)

#### AT-4.2 產生中按「停止」:保留已完成的輪次 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. Provider mock、Model `demo-slow`(每次呼叫延遲 0.8 秒) | 立即停止,顯示保留的輪數 |
| 2. 初稿完成後按「停止」 | 可以馬上再產生一次 |

**實際**:已停止(保留 1 輪,編輯器為最後一輪程式碼);再產生一次:完成(修正 1 輪,RAG 片段 0)(mock)(手冊 5.2)

檢查:✔ 保留 1 輪、✔ 可再次產生

![AT-4.2 停止產生 ① 標示已停止 ② 保留的輪數](screenshots/v1_acceptance/04_2_stop.png)

#### AT-4.3 平台規則隨 Profile 改變 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 分別以 iec、siemens-s7-1200、rockwell 產生 | iec 沒有平台規則;S7-1200 與 Rockwell 顯示規則條數與內容 |
| 2. 看時間軸的平台規則徽章 |  |

**實際**:iec:無;siemens-s7-1200 平台規則 8 條;rockwell 平台規則 9 條(手冊 5.2、6)

檢查:✔ iec 沒有平台規則、✔ S7-1200 有規則、✔ Rockwell 9 條

#### AT-4.4 情境 JSON 打錯字:先提示使用者,不呼叫 LLM — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 「測試」頁情境留下不完整的 JSON | 說明情境哪裡有錯 |
| 2. 按「產生 ST」(勾選以情境驗證) | 沒有消耗 LLM 修正輪 |

**實際**:STError: bad scenario JSON: Expecting value: line 1 column 58 (char 57)(手冊 5.2、8)

檢查:✔ 說明情境 JSON 有錯、✔ 時間軸沒有任何一輪

#### AT-4.5 真實 LLM(OpenAI):題庫 BM-02 正逆轉互鎖,由需求 + 點位表 + 情境產生 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. Provider openai、Model `gpt-5.4-mini`、修正 3 輪 | 真實 API 完成並回報 token 用量 |
| 2. 帶入 BM-02 需求、點位表與情境,按「產生 ST」 | 產生完整的 PROGRAM |
| 3. 以指令列再檢查一次並跑情境 | 介面顯示的通過 / 未通過,與指令列重跑檢查、情境(含逐週期互鎖)相同;模型沒寫對時照實標示 |

**實際**:openai gpt-5.4-mini:openai · gpt-5.4-mini 1 輪 · 共 4037 ms tokens 輸入 892 / 輸出 716 ✔ 初稿即通過;初稿錯誤 0 個 → 修正 0 輪 → 情境通過(手冊 14)

檢查:✔ 真實 API 呼叫完成,沒有服務錯誤、✔ 回報 token 用量、✔ 產生完整的 PROGRAM、✔ 介面的判定與指令列重跑(檢查 + 情境)一致

```
$ plc-st check <tmp>/out.st
[exit 0]
```

```
$ plc-st test <tmp>/out.st plc_st/benchmark_tasks/02_fwd_rev_interlock/scenario.json
PASS
[exit 0]
```

![AT-4.5 真實 LLM(gpt-5.4-mini) ① 模型、耗時與 token 用量 ② 每一輪的檢查結果 ③ 產生的程式](screenshots/v1_acceptance/04_5_openai.png)

#### AT-4.6 真實 LLM(Gemini):同一題 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. Provider gemini、Model `gemini-2.5-flash`,其餘同上 | 同上 |

**實際**:gemini gemini-2.5-flash:gemini · gemini-2.5-flash 4 輪 · 共 11254 ms tokens 輸入 7,921 / 輸出 4,565 ✘ 3 輪修正後仍有 11 個錯誤;初稿錯誤 11 個 → 修正 3 輪 → **情境仍不通過**,介面標示未通過:FAIL step 上電即可正轉: fwd expected True got False、FAIL step 放開自保持: fwd expected True got False、FAIL step 正轉中按逆轉無效: fwd expected True got False、FAIL step 放開逆轉: fwd expected True got False、FAIL step 放開停止,等待中: wait_lamp expected True got False、FAIL step 等待中按逆轉無效: wait_lamp expected True got False、FAIL step 持續按住,2 秒後才啟動逆轉: rev expected True got False、FAIL step 放開逆轉自保持: rev expected True got False、FAIL step 停止與正轉同時按: ⚠ 停止優先 violated at cycle 44、FAIL step 停止與正轉同時按: fwd expected False got True、FAIL step 只剩正轉按鈕: fwd expected True got False(手冊 14)

檢查:✔ 真實 API 呼叫完成,沒有服務錯誤、✔ 回報 token 用量、✔ 產生完整的 PROGRAM、✔ 介面的判定與指令列重跑(檢查 + 情境)一致

```
$ plc-st check <tmp>/out.st
[exit 0]
```

```
$ plc-st test <tmp>/out.st plc_st/benchmark_tasks/02_fwd_rev_interlock/scenario.json
FAIL step 上電即可正轉: fwd expected True got False
FAIL step 放開自保持: fwd expected True got False
FAIL step 正轉中按逆轉無效: fwd expected True got False
FAIL step 放開逆轉: fwd expected True got False
…(共 14 列)
⚠ 未覆蓋狀態:MotorControlProg 第 59 行 CASE state:20
[exit 1]
```

![AT-4.6 真實 LLM(gemini-2.5-flash) ① 模型、耗時與 token 用量 ② 每一輪的檢查結果 ③ 產生的程式](screenshots/v1_acceptance/04_6_gemini.png)

#### AT-4.7 錯誤的金鑰與自訂 Base URL:訊息清楚,伺服器的金鑰不外送 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 填一個錯誤的 OpenAI 金鑰後產生 | 顯示服務端的 401 說明,畫面沒有完整金鑰 |
| 2. 清空金鑰、填自訂 Base URL 後產生 | 自訂 Base URL 沒有金鑰 → 拒絕並說明,不使用環境變數的金鑰 |

**實際**:錯誤金鑰:LLMError: LLM request failed: HTTP 401 Unauthorized — Incorrect API key provided: sk-inval******************00;自訂 Base URL:STError: 使用自訂 Base URL 時請在「API Key」欄填入該服務的金鑰(不需要金鑰的本機服務可填任意文字);伺服器環境變數的金鑰只會送到官方網址(手冊 4)

檢查:✔ 顯示 HTTP 401、✔ 不顯示完整金鑰、✔ 自訂網址需要自己的金鑰

![AT-4.7 金鑰保護 ① 拒絕把伺服器金鑰送到自訂網址](screenshots/v1_acceptance/04_7_key.png)

#### AT-4.8 編輯器原本的程式可以還原;重新整理後需求與點位表還在 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 編輯器放一段自己改過的程式,按「產生 ST」 | 產生後可以換回原本的程式 |
| 2. 按時間軸的「還原原本的程式」 | 需求文字與點位表保留 |
| 3. 重新整理頁面 |  |

**實際**:還原後與原本的程式逐字相同;重新整理後需求 27 字、點位表 3 點都在(手冊 5、2)

檢查:✔ 編輯器換成產生的程式、✔ 換回原本的程式、✔ 重新整理後需求與點位表還在

![AT-4.8 還原原本的程式 ① 換回原本的程式 ② 產生的每一輪](screenshots/v1_acceptance/04_8_restore.png)

#### AT-4.9 切換 Provider 時不沿用上一家的金鑰 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. Provider openai 填入測試用金鑰、模型與 Base URL | gemini 的欄位是空白並提示要填這一家的金鑰 |
| 2. 切換到 gemini | 切回後還原 |
| 3. 再切回 openai |  |

**實際**:gemini:三欄空白;切回 openai:還原(金鑰只留在頁面記憶體)(手冊 4)

檢查:✔ 三個欄位換成空白、✔ 提示要填這一家的金鑰、✔ 切回後還原

![AT-4.9 切換 Provider ① 切換到 gemini ② 不沿用 openai 的金鑰](screenshots/v1_acceptance/04_9_provider.png)

<a id="area-5"></a>

### 4.5 多 POU 工作區

#### AT-5.1 儲槽範例:TYPE → FB → PROGRAM 逐一驗證並合併 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 切到「多 POU 工作區」,載入「儲槽轉送站」 | 三個 POU 依序通過,FB 單元情境 8/8、整合情境 6/6、CASE 100 % |
| 2. 按「逐一產生 / 驗證」 | 合併後的程式放進編輯器 |

**實際**:E_Tank:—、FB_Valve:8 步 PASS、Main:6 步 PASS;✔ 工作區完成:3 個 POU 已驗證(本次處理 3 個,0.0 s),合併 86 行 → 編輯器(手冊 5.3)

檢查:✔ 三個 POU 全部通過、✔ 合併順序 TYPE → FB → PROGRAM

![AT-5.1 工作區逐一驗證 ① 每個 POU 的驗證狀態 ② 合併後的程式](screenshots/v1_acceptance/05_1_tank.png)

#### AT-5.2 FB 有錯時停在該 POU,後面的不處理 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入範例後,把 FB_Valve 的開閥條件改錯 | FB 標示 ✘ 並列出不符的步驟 |
| 2. 按「逐一產生 / 驗證」 | PROGRAM 沒有被處理,編輯器不變 |

**實際**:TYPE E_Tank ✔、FB FB_Valve ✘、PRG Main ○;error: scenario step 閥全關待機: qOpen expected False but program produced True error: scenario step 開閥命令 → 線圈 ON: qOpen expected True but program produced False error: scenario step 到達全開: qOpen expected T(手冊 5.3)

檢查:✔ 已改錯一行、✔ FB ✘、PROGRAM 未處理、✔ 編輯器不變、✔ 列出不符的步驟

![AT-5.2 單元情境不通過 ① FB 單元情境不通過 ② 不符的步驟](screenshots/v1_acceptance/05_2_fail.png)

#### AT-5.3 新增、改名、移動、刪除 POU;名稱重複或保留字即時提示 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入儲槽範例,新增一個 FUNCTION_BLOCK | 重複與保留字立即說明,不能產生 |
| 2. 改名為 FB_Valve(重複)、IF(保留字)、FB_Pump | 正常名稱可移動與刪除 |
| 3. 上移後刪除 |  |

**實際**:FB_Valve → 名稱 FB_Valve 與其他 POU 重複;IF → 名稱 IF 是 ST 保留字;FB_Pump → 可用;上移後 E_Tank,FB_Pump,FB_Valve,Main(手冊 5.3)

檢查:✔ 重複名稱、✔ 保留字、✔ 正常名稱沒有錯誤、✔ 上移一格、✔ 刪除

#### AT-5.4 指令列產生同一份合併程式 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. `plc-st workspace examples/workspace/tank_ws.json -o tank.st` | 三個 POU 通過,輸出與 Web UI 相同 |
| 2. `plc-st merge` 合併個別檔案 |  |

**實際**:工作區完成:3 個 POU 已驗證,合併 86 行 → <tmp>/tank.st(手冊 5.3)

檢查:✔ 3 個 POU 已驗證、✔ 與 Web UI 逐字相同

```
$ plc-st workspace examples/workspace/tank_ws.json -o <tmp>/tank.st
[1/3] ✔ TYPE E_Tank(既有程式)· check 0 error / 1 warning
    warning: line 3: dialect: enumeration E_Tank: TIA Portal has no user-defined enumeration types; the SCL export writes each value as an integer literal with the name in a comment (alternatively define the values as constants in the PLC tag table)
[2/3] ✔ FUNCTION_BLOCK FB_Valve(既有程式)· check 0 error / 0 warning · 單元情境 PASS 8/8
[3/3] ✔ PROGRAM Main(既有程式)· check 0 error / 0 warning · 整合情境 PASS 6/6 · CASE 4/4(100%)
warning: line 3: dialect: enumeration E_Tank: TIA Portal has no user-defined enumeration types; the SCL export writes each value as an integer literal with the name in a comment (alternatively define the values as constants in the PLC tag table)
工作區完成:3 個 POU 已驗證,合併 86 行 → <tmp>/tank.st
[exit 0]
```

#### AT-5.5 用到排在後面的功能塊:直接說要調整順序 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 儲槽範例新增 FB_Pump(程式裡使用 FB_Valve),移到 FB_Valve 前面 | 停在 FB_Pump,訊息指出 FB_Valve 排在後面 |
| 2. 按「逐一產生 / 驗證」 | 調整順序後全部通過 |
| 3. 下移後再驗證 |  |

**實際**:error: 用到的 FB_Valve 排在這個 POU 後面:被使用的 POU 要排在前面,請用上移 / 下移調整順序(手冊 5.3)

檢查:✔ 指出順序、✔ 調整後 4 個 POU 都通過

![AT-5.5 POU 順序 ① 停在 FB_Pump ② 說明要調整順序 ③ 上移 / 下移](screenshots/v1_acceptance/05_5_order.png)

<a id="area-6"></a>

### 4.6 靜態檢查與廠牌 Profile

#### AT-6.1 型別與未宣告變數:指出行號,點一下跳到該行 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 貼上有三種問題的程式 | 列出未宣告變數、型別不符(錯誤)與寫入 VAR_INPUT(警告) |
| 2. 按「靜態檢查」 | 編輯器標示行號並跳到該行 |
| 3. 點第一個問題 |  |

**實際**:✘ 檢查 2 錯 / 1 警告;error line 4: undeclared variable undefined_x / error line 5: type mismatch: BOOL assigned to INT / warning line 6: write to input variable start(手冊 6)

檢查:✔ 2 個錯誤、1 個警告、✔ 第 4 行有標示、✔ 第 5 行有標示、✔ 第 6 行有標示、✔ 跳到第 4 行

![AT-6.1 靜態檢查 ① 錯誤行標示 ② 問題清單,點一下跳行](screenshots/v1_acceptance/06_1_errors.png)

#### AT-6.2 工控安全規則 safety:永假分支、分支內計時器、危險側預設值 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 貼上三種「能編譯但有風險」的寫法並檢查 | CASE 分支內不可能成立的條件 → error |
|  | 計時器只在分支內呼叫、急停輸入預設 TRUE → 警告 |

**實際**:✘ 檢查 1 錯 / 2 警告;error line 6: safety: condition 'st = 110' is always FALSE inside CASE st branch 40 (st is / warning line 5: safety: TON tMove is only called inside IF/CASE branches — while the branc / warning line 2: safety: safety-related input I_EStop defaults to TRUE — a broken wire or u(手冊 6.1)

檢查:✔ 永假分支為 error、✔ 分支內計時器警告、✔ 急停預設 TRUE 警告

![AT-6.2 工控安全檢查 ① safety: 開頭的工控安全提醒](screenshots/v1_acceptance/06_2_safety.png)

#### AT-6.3 方言警告隨 Profile 改變 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 同一支程式依序選 iec、siemens-s7-1200、rockwell | iec 0 警告;rockwell 提示沒有 TON、TIME 常數等差異 |

**實際**:iec:✔ 檢查 0 錯 / 0 警告;siemens-s7-1200:✔ 檢查 0 錯 / 0 警告;rockwell:✔ 檢查 0 錯 / 2 警告;例:warning line 4: dialect: Logix has no IEC TON block; use an FBD_TIMER tag with the TONR instruction(手冊 6)

檢查:✔ iec 0 錯 0 警告、✔ rockwell 有方言警告

#### AT-6.4 列舉型別:寫錯狀態名稱會被抓到 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. CASE 標籤寫成不存在的列舉成員 | 指出不是列舉成員 |
| 2. 改正後重新檢查 | 改正後 0 錯誤 |

**實際**:✘ 檢查 1 錯 / 0 警告 → error line 7: undeclared variable RUNN;改正後 ✔ 檢查 0 錯 / 0 警告(手冊 6.2)

檢查:✔ 抓到 RUNN、✔ 改正後 0 錯

#### AT-6.5 輸出位址重疊、FB 實例陣列索引越界 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 檢查兩支程式:%QW0 與 %QX0.1 都被寫入;實例陣列用到不存在的索引 | 兩者都是 error,並說明原因 |

**實際**:error: line 4: output Q_Pump2 at %QX0.1 overlaps output Q_State at %QW0 and the program writes both (lines 6 and 7): writing one c;error: line 3: array index 4 out of range [1..3] for t(手冊 6、6.3)

檢查:✔ 位址重疊為 error、✔ 索引越界為 error

```
$ plc-st check <tmp>/overlap.st
error: line 4: output Q_Pump2 at %QX0.1 overlaps output Q_State at %QW0 and the program writes both (lines 6 and 7): writing one changes the other's physical output bits; give each output its own address (keep internal values such as a state word in %M or a plain variable)
[exit 1]
```

```
$ plc-st check <tmp>/arr.st
error: line 3: array index 4 out of range [1..3] for t
[exit 1]
```

#### AT-6.6 指令列 check 的結束代碼可用於自動化 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 檢查正確的範例、檢查有錯的程式、檢查截斷的程式 | 0、1、1;截斷的程式說明缺少 END_PROGRAM |

**實際**:exit 0 / 1;error: line 1: syntax: PROGRAM P has no END_PROGRAM (the answer may be truncated); end the program with END_PROGRAM(手冊 6、13)

檢查:✔ 正確範例 exit 0、✔ 截斷 exit 1 並說明

```
$ plc-st check examples/motor.st
[exit 0]
```

```
$ plc-st check <tmp>/cut.st
error: line 1: syntax: PROGRAM P has no END_PROGRAM (the answer may be truncated); end the program with END_PROGRAM
[exit 1]
```

#### AT-6.7 IEC 合法寫法都接受;宣告初值、引數、運算的型別錯誤逐行指出 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 貼上用到位置引數、宣告初值、不照順序的具名引數、`CONTINUE`、`&`、`TIME * REAL` 的程式 | 第一支 0 錯 0 警告,而且執行結果正確 |
| 2. 再貼上六行各有一個型別錯誤的程式 | 第二支每一行各列一個錯誤 |

**實際**:① ✔ 檢查 0 錯 / 0 警告;最後一列 40,400,50,10,6,4,True,True,15000,1.5;② ✘ 檢查 7 錯 / 0 警告(手冊 6)

檢查:✔ 合法寫法:0 錯 0 警告、✔ 執行結果:y = 10、k = 4、q = TRUE、d = 15 s、✔ 七個錯誤各在自己的行

```
$ plc-st run <tmp>/good.st --cycles 40
cycle,time_ms,x,y,i,k,a,q,d,f
…(共 41 列)
40,400,50,10,6,4,True,True,15000,1.5
[exit 0]
```

![AT-6.7 型別檢查 ① 有錯的行 ② 每行一個說明,點一下跳到該行](screenshots/v1_acceptance/06_7_types.png)

<a id="area-7"></a>

### 4.7 虛擬 PLC 模擬

#### AT-7.1 互動模擬:按鈕切換輸入、單步、連續執行,互鎖即時可見 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入正逆轉互鎖參考程式 | fwd 燈亮並自保持 |
| 2. 單步:切換 fwd_btn | 正轉中按逆轉無效(互鎖) |
| 3. 正轉中切換 rev_btn | 停止後 wait_lamp 亮 2 秒,時間到才可反向 |
| 4. 按停止後連續執行 2.5 秒 |  |

**實際**:fwd 自保持、反向被互鎖擋下;停止後 wait_lamp 亮 2000 ms(手冊 7)

檢查:✔ fwd 自保持、✔ 正轉中逆轉無效、✔ 停止後等待燈亮、✔ 等待約 2 秒

![AT-7.1 互動模擬:停止後 wait_lamp 亮,等待 2 秒 ① 執行 / 暫停 / 單步 / 斷電重啟 ② 輸入開關與輸出燈號 ③ 掃描週期與模擬時間](screenshots/v1_acceptance/07_1_interactive.png)

#### AT-7.2 批次執行:輸入事件腳本與波形 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 預設馬達程式,事件 2:start=true、40:start=false、60:stop=true | motor 在第 3 週期亮、第 61 週期熄 |
| 2. 執行 80 個週期(10 ms) | TON 500 ms 後計數器加 1 |
| 3. 波形游標移到第 60 週期附近 | 面板同步顯示游標所在週期的值 |

**實際**:80 週期;motor 第 3 週期 TRUE、第 61 週期 FALSE;cnt 在 530 ms 變成 1;游標 週期 48 · 480 ms(手冊 7.1)

檢查:✔ motor 第 3 週期亮、✔ motor 第 61 週期熄、✔ 計數器有增加、✔ 500 ms 後計數

![AT-7.2 批次執行與波形 ① 輸入事件腳本 ② 每個變數一條波形 ③ 游標讀值](screenshots/v1_acceptance/07_2_batch.png)

#### AT-7.3 長時程:2 小時保溫,計時器快轉且結果與逐週期相同 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. T#2h 保溫程式,掃描週期 100 ms、時間長度 2.1h | 75,600 個週期在數秒內完成 |
| 2. 執行(超過 5,000 週期自動改用長時程模式) | heater 在 2 小時整關閉 |

**實際**:75,600 週期(2 h 6 min 0 s)· 快轉跳過 99.99% · 變化點 4 列 · 耗時 0 s;heater 開 2.0000 h;操作到結果 0.4 s(手冊 7.2)

檢查:✔ 75,600 週期、✔ 快轉跳過 99 % 以上、✔ 2 小時整關閉

![AT-7.3 長時程模擬 ① 模擬 2.1 小時的統計 ② 只保留變化點,虛線為快轉區間](screenshots/v1_acceptance/07_3_long.png)

#### AT-7.4 斷電重啟:RETAIN 保留,其餘回初值 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 執行有 RETAIN 計數與一般輸出的程式 | RETAIN 計數不變,一般變數回到初值 |
| 2. 按「斷電重啟」 |  |

**實際**:斷電前 {"total":3,"run":true} → 斷電後 {"total":3,"run":false}(手冊 7.3)

檢查:✔ 斷電前 total = 3、run = TRUE、✔ 斷電後 total = 3、run = FALSE

#### AT-7.5 執行期錯誤:停止並標示行號(含 IF 條件) — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 陣列索引會超出範圍的程式,錯誤發生在 IF 條件 | 模擬停止,訊息附行號,編輯器標示該行 |

**實際**:模擬錯誤:STError: line 4: array index 4 out of range [1..3] for a(手冊 7)

檢查:✔ 標示第 4 行、✔ 訊息說明索引範圍

![AT-7.5 執行期錯誤 ① 第 4 行標示 ② 狀態:錯誤 ③ 錯誤訊息附行號](screenshots/v1_acceptance/07_5_error.png)

#### AT-7.6 不合理的輸入先擋下:掃描週期 0、INT 70000、打錯的事件值 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 掃描週期填 0 後批次執行 | 每一項都說明原因,不執行、不寫入 |
| 2. 事件值寫成 `TRUE;` |  |
| 3. INT 輸入填 70000 |  |

**實際**:① 掃描週期要填 1 以上的整數(ms),目前是「0」;② STError: start is BOOL; cannot set it to 'TRUE;';③ 模擬錯誤:掃描週期要填 1 以上的整數(ms),目前是「0」 | 模擬錯誤:STError: start is BOOL; cannot set it to 'TRUE;' | n 是 INT,可輸入 -32,768 ~ 32,767;70000 沒有寫入(手冊 7、17)

檢查:✔ 掃描週期、✔ 事件值、✔ INT 範圍

#### AT-7.7 波形訊號篩選與釘選 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 執行多軸範例批次(變數很多) | 只畫符合條件的訊號,釘選的排最上面並記住 |
| 2. 選「輸出」檢視,釘選一個訊號,搜尋 ax |  |

**實際**:全部:顯示 127 / 127 條;輸出:顯示 24 / 127 條;搜尋 Ax1 + 釘選:顯示 6 / 127 條 · 釘選 1(手冊 7.1)

檢查:✔ 篩選後條數減少、✔ 釘選排第一

![AT-7.7 波形訊號篩選 ① 檢視 / 搜尋 ② 釘選的訊號在最上面](screenshots/v1_acceptance/07_7_signals.png)

#### AT-7.8 計時器依 PLC 時鐘計時:同一週期呼叫兩次、隔一段時間才呼叫,結果和實機一致 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 同一個 TON(1 秒)在每個掃描週期呼叫兩次 | 第一個在第 11 個週期(1 秒)成立,不是第 6 個 |
| 2. 另一個 TON 呼叫 3 個週期後停 11 個週期再呼叫 | 第二個一恢復呼叫就成立(時間沒有停) |
| 3. 以獨立編譯器 matiec 執行同一支程式逐週期對照 | 兩邊每個週期都相同 |

**實際**:a 在第 11 週期、b 在第 15 週期成立;matiec 對照:f2_timer_called_twice_per_scan 14 週期 一致;f2_timer_skipped_then_resumed 40 週期 一致(手冊 7.1、docs/differential_report.md)

檢查:✔ 呼叫兩次:第 11 個週期成立、✔ 停 11 個週期後恢復:第 15 個週期立刻成立、✔ 與 matiec 逐週期一致(沒有 matiec 時略過)

![AT-7.8 計時器 ① qa 在 1 秒成立;qb 在恢復呼叫時立刻成立](screenshots/v1_acceptance/07_8_timer_clock.png)

<a id="area-8"></a>

### 4.8 S7-1200 機架與類比量程

#### AT-8.1 液位槽範例:機架示意圖與通道綁定 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 「模擬」頁 →「試用:液位槽範例」 | CPU 1214C + 4 個模組,12 個通道綁定到變數,組態沒有錯誤 |
| 2. 查看機架與通道綁定 |  |

**實際**:已綁定 12 / 64;CPU 1214C DC/DC/DC + SM 1221 DI16、SM 1222 DQ16、SM 1231 AI4、SM 1232 AQ2(手冊 7.5)

檢查:✔ 12 個通道已綁定、✔ 4 個模組

![AT-8.1 S7-1200 機架 ① 機架示意圖,燈號 = 通道 ② 綁定的通道數 ③ I/O 用量](screenshots/v1_acceptance/08_1_rack.png)

#### AT-8.2 燈號跟著模擬:啟動後泵浦輸出燈亮,液位高時出料閥開 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 停止 / 急停 / 低液位設為正常,按啟動 | Q_Pump(%Q0.0)燈亮 |
| 2. 類比輸入 AI_Level 拉到 50 % | 液位 > 20 % → Q_Valve(%Q0.1)燈亮,閥開度輸出跟著液位 |

**實際**:AI_Level 50 % → 原始值 13824(27648 × 50 %);AQ_ValvePos = 13824(手冊 7.5)

檢查:✔ Q_Pump 燈亮、✔ Q_Valve 燈亮、✔ 50 % = 原始值 13824

![AT-8.2 機架跟著模擬 ① 泵浦、出料閥輸出燈亮 ② 以工程值模擬類比輸入](screenshots/v1_acceptance/08_2_live.png)

#### AT-8.3 類比換算:0 / 25 / 100 % 與超量程,以公式核對 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 依序輸入 0、25、100、110 % | 原始值與手算相同;110 % 仍在量測範圍、標示超出 |
| 2. 以 27648 × 百分比 ÷ 100 自行計算比對 |  |

**實際**:0 % → 0、25 % → 6912、100 % → 27648、110 % → 30413(手冊 7.5、10)

檢查:✔ 0 % = 0、✔ 25 % = 6912、✔ 100 % = 27648、✔ 110 % = 30413

#### AT-8.4 訊號斷線:通道紅燈、程式同一週期停機 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 泵浦運轉中按 AI_Level 的「斷線」 | 原始值 -32768(低於量測範圍),通道燈紅、讀值標示斷線 |
|  | 泵浦與出料閥關閉、警報燈亮 |

**實際**:AI_Level = -32768;Q_Pump = FALSE、Q_Valve = false、Q_AlarmLamp = TRUE(手冊 7.5)

檢查:✔ 斷線原始值 -32768、✔ 泵浦停止、警報亮、✔ 標示斷線

![AT-8.4 類比訊號斷線 ① 通道紅燈、警報燈亮 ② 斷線 / 下溢](screenshots/v1_acceptance/08_4_wirebreak.png)

#### AT-8.5 組態與位址錯誤:指出是哪個插槽、哪個點位 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. `plc-st hw check` 檢查有 4 種錯誤的點位表 | 每個錯誤說明原因 |
| 2. `plc-st hw address` 依機架自動配置沒有位址的點位表 | 自動配置的位址都在機架通道上 |

**實際**:檢查:機架組態 examples/rack/s7_1200_demo.json · 示範機架(原型組合) / Siemens SIMATIC S7-1200(CPU 韌體 V4.x,訂貨號 …40-0XB0) · Profile siemens-s7-1200 · 位址:S7 位元組定址(TIA Portal 寫法)(手冊 10)

檢查:✔ 列出多個問題、✔ 自動配置後匯出 TIA 標籤表

```
$ plc-st hw check examples/rack/s7_1200_demo.json --tags examples/rack/tank_mistakes.csv
機架組態 examples/rack/s7_1200_demo.json · 示範機架(原型組合)
  Siemens SIMATIC S7-1200(CPU 韌體 V4.x,訂貨號 …40-0XB0) · Profile siemens-s7-1200 · 位址:S7 位元組定址(TIA Portal 寫法)
  位置      型號                I/O    位址             依據
  CPU 內建  CPU 1214C DC/DC/DC  DI 14  %I0.0 – %I1.5    手冊
                                DQ 10  %Q0.0 – %Q1.1    手冊
                                AI 2   %IW64 – %IW66    手冊
  插槽 2    SM 1221 DI16        DI 16  %I8.0 – %I9.7    手冊
  插槽 3    SM 1222 DQ16        DQ 16  %Q12.0 – %Q13.7  推定
  插槽 4    SM 1231 AI4         AI 4   %IW128 – %IW134  推定
  插槽 5    SM 1232 AQ2         AQ 2   %QW144 – %QW146  推定
  通道合計:DI 30 · DQ 26 · AI 6 · AQ 2
  類比通道(量程 = 組態 analog;「預設」= 型錄第一個量程,待實機):
…(共 35 列)
  warning: line 12: hw: AI_Press 的 %IW129 與插槽 4 SM 1231 AI4 的類比通道對不齊:每個類比通道是一個 16 位元字(%IW128、%IW130),請以 INT 讀取 %IW128
[exit 0]
```

```
$ plc-st tags examples/rack/tank_unassigned.csv --format tia --rack examples/rack/s7_1200_demo.json -o <tmp>/t.xlsx
warning: I_StartPB: 點位表未指定位址,依機架配置 %I0.0(CPU 1214C DC/DC/DC 內建 DI 通道 0)
warning: I_StopOk: 點位表未指定位址,依機架配置 %I0.1(CPU 1214C DC/DC/DC 內建 DI 通道 1)
warning: I_EStopOk: 點位表未指定位址,依機架配置 %I0.2(CPU 1214C DC/DC/DC 內建 DI 通道 2)
warning: I_LevelHigh: 點位表未指定位址,依機架配置 %I0.3(CPU 1214C DC/DC/DC 內建 DI 通道 3)
warning: I_LevelLow: 點位表未指定位址,依機架配置 %I0.4(CPU 1214C DC/DC/DC 內建 DI 通道 4)
warning: Q_Pump: 點位表未指定位址,依機架配置 %Q0.0(CPU 1214C DC/DC/DC 內建 DQ 通道 0)
warning: Q_Valve: 點位表未指定位址,依機架配置 %Q0.1(CPU 1214C DC/DC/DC 內建 DQ 通道 1)
warning: level: INT 輸入未指定位址,暫放 %MW0:依機架只自動配置 BOOL 數位點(數值點可能是 HMI 設定值或計數);若是類比輸入請在點位表填位址(機架空的 AI 通道:%IW64、%IW66、%IW128、%IW130…)
warning: sp_level: 點位表未指定位址,自動配置 %MW2
warning: sp_level: PLC 變數表沒有初值欄,初值 800 未匯出(請在啟動 OB100 指派)
wrote <tmp>/t.xlsx (2319 bytes, 10 warnings)
[exit 0]
```

<a id="area-9"></a>

### 4.9 情境測試與覆蓋率

#### AT-9.1 題庫 BM-02:情境全部通過,互鎖在每個週期檢查 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入正逆轉互鎖參考程式與情境 | PASS,顯示步驟數與檢查數 |
| 2. 按「執行情境」 | 不變式(fwd 與 rev 不可同時)每個掃描週期檢查 |

**實際**:PASS · 14/14 步驟 · 26 項檢查;🛡 全域不變式 2 條(每個掃描週期檢查)(手冊 8、14)

檢查:✔ PASS、✔ 有全域不變式

![AT-9.1 情境測試通過 ① 步驟:設定 → 等待 → 預期 ② 測試結果 ③ 每個週期都檢查的不變式](screenshots/v1_acceptance/09_1_pass.png)

#### AT-9.2 互鎖寫錯:指出哪個不變式、第幾個週期 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 把參考程式的互鎖條件拿掉(正轉中可直接逆轉) | FAIL,指出違反的不變式與週期、不符的步驟 |
| 2. 執行同一份情境 |  |

**實際**:FAIL step 正轉中按逆轉無效: ⚠ 正逆轉互鎖 違反 @第 9 週期 FAIL step 正轉中按逆轉無效: rev expected false got true FAIL step 放開逆轉: ⚠ 正逆轉互鎖 違反 @第 12 週期 FAIL step 等待中按逆轉無效: rev expected false got true FAIL step 等待中按逆轉無效: wait_lamp expected true got false FAIL step 兩方向同時按都不啟動: ⚠ 正逆轉互鎖 違反 @第(手冊 8)

檢查:✔ 已改錯、✔ FAIL、✔ 指出違反的不變式與週期

![AT-9.2 互鎖寫錯被抓到 ① 違反的不變式與不符的步驟](screenshots/v1_acceptance/09_2_fail.png)

#### AT-9.3 表格編輯與 JSON 來回,內容不遺失 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 表格新增一步並填寫 | JSON 出現新步驟,其他欄位(不變式、回授)保留 |
| 2. 切到 JSON,再切回表格 |  |

**實際**:步驟 15 → 16;回授規則 4 條保留(手冊 8)

檢查:✔ 多一步、✔ 回授規則保留、✔ 原有步驟內容不變、✔ 回到表格仍是 16 步

#### AT-9.4 CASE 狀態覆蓋率:列出沒走到的狀態並可跳到該行 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 夾具續作範例,只跑正常流程的情境 | 情境 PASS 但覆蓋率只有 5/7,列出 RESUME、ALARM |
| 2. 看覆蓋率卡片,點未覆蓋的狀態 | 點一下跳到該分支 |

**實際**:PASS · 6/6 步驟 · 12 項檢查;CASE 狀態覆蓋率 ⚠ 5/7 個標籤 · 71.4% 2 個未覆蓋 整個情境期間每個 CASE 走過的標籤與 ELSE;FUNCTION_BLOCK 內的 CASE 合併所有實例。未覆蓋的狀態請補情境步驟(例如 restart 或設定輸入直接進入該狀態)。 clamp_resume 第 46 行;行 75,欄 1(手冊 8.1)

檢查:✔ 情境 PASS、✔ 覆蓋率 5/7、✔ 列出 RESUME 與 ALARM、✔ 跳到 RESUME 分支

![AT-9.4 CASE 狀態覆蓋率 ① 沒走到的狀態 ② 點狀態跳到該分支](screenshots/v1_acceptance/09_4_coverage.png)

#### AT-9.5 設備回授:煞車打開回授由規則模擬,停用規則 = 模擬故障 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 升降機煞車範例:Q_Brake → 延遲 → 回授輸入 | 回授自動出現,情境通過 |
| 2. 執行情境(含停用回授的故障步驟) | 停用回授後程式逾時報警 |

**實際**:PASS · 15/15 步驟 · 55 項檢查;🔌 設備回授 4 條規則 · 觸發 31 次(煞車放開 13、下降到底 6、上升到頂 8、夾爪夾緊 4);⏩ 長時程:模擬 2 h 0 min 48 s(72,478 個掃描週期,快轉跳過 72,288 個,結果與逐週期相同);規則 4 條(手冊 8.2)

檢查:✔ PASS、✔ 回授規則有觸發

![AT-9.5 設備回授規則 ① PLC 輸出 → 延遲 → 寫回輸入 ② 規則數](screenshots/v1_acceptance/09_5_feedback.png)

#### AT-9.6 指令列:--require-coverage 讓覆蓋率不足時失敗 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 同一支程式分別跑正常流程與完整情境 | 正常流程 exit 1、完整情境 exit 0 |

**實際**:⚠ 未覆蓋狀態:clamp_resume 第 46 行 CASE st:E_Clamp#RESUME, E_Clamp#ALARM FAIL coverage: 71.4% < 100%;CASE 覆蓋率 7/7 個標籤(100%)(手冊 8.1、13)

檢查:✔ 正常流程 exit 1、✔ 完整情境 exit 0

```
$ plc-st test examples/clamp_resume.st examples/clamp_resume.happy.json --require-coverage
PASS
CASE 覆蓋率 5/7 個標籤(71.4%)
⚠ 未覆蓋狀態:clamp_resume 第 46 行 CASE st:E_Clamp#RESUME, E_Clamp#ALARM
FAIL coverage: 71.4% < 100%
[exit 1]
```

```
$ plc-st test examples/clamp_resume.st examples/clamp_resume.scenario.json --require-coverage
PASS
CASE 覆蓋率 7/7 個標籤(100%)
[exit 0]
```

#### AT-9.7 情境寫錯時先擋下,不會變成沒有檢查的 PASS — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 情境 JSON 把 `expect` 拼成 `expected` | 指出不認得的欄位並提示正確名稱 |
| 2. 表格欄位用了全形分號,按「執行情境」與「JSON」 | 欄位標紅框、不執行、不切換,原本的內容不變 |

**實際**:① STError: step 啟動: unknown field 'expected' (did you mean 'expect'?); allowed: name, set, e;② STError: step 啟動: unknown field 'expected' (did you mean 'expect'?); allowed: name, set, expect, cycles, ms, observe, feedback, restart, invariants, todo (a name starting with _ is a comment)(手冊 8.1、18.2)

檢查:✔ 提示正確欄位名稱、✔ 仍在表格模式、內容不變、沒有執行、✔ 說明有欄位格式錯誤

![AT-9.7 情境表格 ① 紅框:分號要用半形](screenshots/v1_acceptance/09_7_invalid.png)

#### AT-9.8 改了程式之後,舊的 PASS 會標示過期 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 情境通過後修改程式 | 狀態列改為「結果已過期」 |
| 2. 再執行一次 | 重跑後顯示新的結果 |

**實際**:✔ 情境 PASS 4/4 → ⚠ 情境結果已過期,請重跑 → ✘ 情境 FAIL 1(手冊 8.1)

檢查:✔ 先通過、✔ 標示過期、✔ 重跑後不通過

![AT-9.8 改程式之後 ① 狀態列:結果已過期 ② 舊結果變淡並註明](screenshots/v1_acceptance/09_8_stale.png)

<a id="area-10"></a>

### 4.10 匯出到各廠牌

#### AT-10.1 六種格式可用性與下載內容 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入正逆轉互鎖程式,開「匯出」頁 | 每張卡片顯示可匯出或警告數 |
| 2. 逐一下載 6 種格式 | 檔案內容是各廠牌的格式 |

**實際**:plcopen ✔ 可匯出、scl ✔ 可匯出、l5x ⚠ 2 警告、gxworks ✔ 可匯出、sysmac ✔ 可匯出、st ✔ 可匯出;program.xml 1,833 bytes、program.scl 1,222 bytes、program.L5X 2,605 bytes、program.txt 726 bytes、program.txt 703 bytes、program.st 600 bytes(手冊 9)

檢查:✔ 6 種格式都可匯出、✔ plcopen 內容正確、✔ scl 內容正確、✔ l5x 內容正確、✔ gxworks 內容正確、✔ sysmac 內容正確、✔ st 內容正確

![AT-10.1 匯出頁 ① 六種格式:可匯出、警告數、方言說明 ② 現場假設檢核卡](screenshots/v1_acceptance/10_1_cards.png)

#### AT-10.2 Siemens SCL:PROGRAM 轉成 FB + 背景資料塊 + OB — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 按 SCL 卡片的「預覽」 | 預覽含 FUNCTION_BLOCK、DATA_BLOCK、ORGANIZATION_BLOCK |
|  | 計時器改為 TON_TIME / IEC_TIMER 寫法 |

**實際**:預覽 program.scl(49 行);FUNCTION_BLOCK "FwdRevInterlock_FB"、DATA_BLOCK "FwdRevInterlock_DB"、ORGANIZATION_BLOCK "FwdRevInterlock"(手冊 9.1)

檢查:✔ FB + DB + OB、✔ 計時器為 TOF_TIME

![AT-10.2 SCL 預覽 ① TIA Portal 可匯入的 SCL](screenshots/v1_acceptance/10_2_scl.png)

#### AT-10.3 PLCopen XML 通過 TC6 官方 XSD 驗證 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 匯出 5 支程式(含多 POU、列舉、結構)為 PLCopen XML 並驗證 | 5 支都通過 XSD |

**實際**:5 / 5 支通過 PLCopen TC6 XSD(手冊 9)

檢查:✔ reference.st、✔ lift4.st、✔ enum_station.st、✔ struct_export.st、✔ geothermal.st

```
$ plc-st export plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st --format plcopen --validate -o <tmp>/x.xml
schema: OK (PLCopen TC6 v2.01)
[exit 0]
```

```
$ plc-st export examples/multiaxis/lift4.st --format plcopen --validate -o <tmp>/x.xml
schema: OK (PLCopen TC6 v2.01)
info: 程式列出 6 項現場電氣 / 接線假設,匯入實機前請逐項確認(plc-st assumptions examples/multiaxis/lift4.st)
[exit 0]
```

```
$ plc-st export examples/enum_station.st --format plcopen --validate -o <tmp>/x.xml
schema: OK (PLCopen TC6 v2.01)
[exit 0]
```

```
$ plc-st export examples/struct_export.st --format plcopen --validate -o <tmp>/x.xml
schema: OK (PLCopen TC6 v2.01)
[exit 0]
```

```
$ plc-st export examples/geothermal/geothermal.st --format plcopen --validate -o <tmp>/x.xml
schema: OK (PLCopen TC6 v2.01)
info: 程式列出 23 項現場電氣 / 接線假設,匯入實機前請逐項確認(plc-st assumptions examples/geothermal/geothermal.st)
[exit 0]
```

#### AT-10.4 不能匯出的格式:說明原因,不輸出錯的檔案 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入四柱升降平台(FB 實例陣列) | 標示不支援並說明原因,下載鈕停用 |
| 2. 看 L5X、GX Works3、Sysmac 卡片 | SCL、PLCopen 仍可匯出 |

**實際**:l5x:export l5x: 標籤 ax 陣列須 ≤3 維且下界為 0(Logix 陣列從 0 起算);gxworks:export gxworks: 含自訂 FUNCTION/FUNCTION_BLOCK,此格式尚未支援(TYPE STRUCT 已支援;FUNCTION/FUN;sysmac:export sysmac: 含自訂 FUNCTION/FUNCTION_BLOCK,此格式尚未支援(TYPE STRUCT 已支援;FUNCTION/FUNC(手冊 9.3)

檢查:✔ SCL、PLCopen 可匯出、✔ 不支援的格式都有原因、✔ 下載鈕停用

![AT-10.4 不支援的格式 ① 不支援的原因 ② 仍可匯出的格式](screenshots/v1_acceptance/10_4_unsupported.png)

#### AT-10.5 現場電氣 / 接線假設檢核卡:邏輯改變要重新確認 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 載入有假設註解的輸送線程式 | 勾選會記住 |
| 2. 全部勾選,重新整理頁面 | 程式邏輯改變 → 勾選全部清除 |
| 3. 改一行邏輯 |  |

**實際**:6 / 6 已確認 → 重新整理保留 → 改 T#3s 為 T#4s 後 0 / 6 已確認(手冊 9.4)

檢查:✔ 6 / 6 已確認、✔ 重新整理後保留、✔ 改邏輯後 0 / 6

![AT-10.5 現場假設檢核卡 ① 匯入實機前逐項確認](screenshots/v1_acceptance/10_5_assumptions.png)

#### AT-10.6 位址依機架:匯出頁核對程式位址,標籤表附量程 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 地熱輔機程式 + 機架組態,匯出 TIA 標籤表與 SCL(指令列) | 標籤表 24 點,位址都在機架通道 |
|  | SCL 檔頭附現場假設 |

**實際**:交叉檢查:沒有問題(位址都在模組的通道上、種類與型別相符、沒有重複);SCL 467 行(手冊 9.2、10)

檢查:✔ 位址檢查 0 問題、✔ 標籤表為 xlsx、✔ SCL 附安全責任說明

```
$ plc-st tags examples/geothermal/geothermal.csv --format tia --rack examples/geothermal/rack.json -o <tmp>/g.xlsx
wrote <tmp>/g.xlsx (3477 bytes, 0 warnings)
[exit 0]
```

```
$ plc-st hw check examples/geothermal/rack.json --tags examples/geothermal/geothermal.csv
機架組態 examples/geothermal/rack.json · 小型地熱發電示範機組輔機控制(匿名示範)
  Siemens SIMATIC S7-1200(CPU 韌體 V4.x,訂貨號 …40-0XB0) · Profile siemens-s7-1200 · 位址:S7 位元組定址(TIA Portal 寫法)
  位置      型號                I/O    位址             依據
  CPU 內建  CPU 1214C DC/DC/DC  DI 14  %I0.0 – %I1.5    手冊
…(共 22 列)
交叉檢查:沒有問題(位址都在模組的通道上、種類與型別相符、沒有重複)
[exit 0]
```

```
$ plc-st export examples/geothermal/geothermal.st --format scl -o <tmp>/g.scl
warning: line 41: enumeration E_Plant: TIA Portal has no user-defined enumeration types; the SCL export writes each value as an integer literal with the name in a comment (alternatively define the values as constants in the PLC tag table)
warning: line 47: enumeration E_Pump: TIA Portal has no user-defined enumeration types; the SCL export writes each value as an integer literal with the name in a comment (alternatively define the values as constants in the PLC tag table)
warning: line 373: in TIA Portal absolute addresses belong in the PLC tag table; the SCL export moves located variables there
info: 程式列出 23 項現場電氣 / 接線假設,匯入實機前請逐項確認(plc-st assumptions examples/geothermal/geothermal.st)
[exit 0]
```

#### AT-10.7 Rockwell L5X:運轉中斷電再上電,馬達不會自己重新啟動 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 匯出急停復歸程式(BM-10)為 L5X 並預覽 | `MainRoutine` 開頭有第一次掃描設回初值的區塊 |
| 2. 以「標籤斷電保留」的條件,在 29 題題庫的情境中逐步斷電再上電,和 IEC 程式比對 | 復電後每個輸出都和 IEC 程式相同 |

**實際**:IF S:FS THEN safety_ok := 0; motor := 0; estop_lamp := 0; flash := 0; END_IF;;題庫斷電比對:Ran 3 tests OK(手冊 9.2、實機驗證清單 HV-R13)

檢查:✔ safety_ok、motor 設回 0、✔ 題庫逐步斷電比對全部相同

![AT-10.7 Rockwell L5X ① L5X 預覽:第一次掃描把非 RETAIN 變數設回初值](screenshots/v1_acceptance/10_7_l5x_first_scan.png)

<a id="area-11"></a>

### 4.11 廠內文件檢索(RAG)

#### AT-11.1 範例廠內 SOP:載入、查詢命中正確段落 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 「文件」頁 →「載入範例廠內 SOP」 | 2 份文件加入索引 |
| 2. 查詢「堵料光電遮斷多久要停機?」 | 第一筆命中包含「5 秒」的規定 |

**實際**:0.193 [SOP-CV-02_二號輸送線啟停.md] …- **堵料**:CV2 運轉中 `I_JamPE` 連續遮斷 **5 s** → 視為堵料,全線立即停止並警報;遮斷未滿 5 s 就恢復則重新計時。 - **警報保持**:原因消失後警報仍保持;排除原因後按復歸才清除並回到停止狀態,須再按啟動依序啟動(不自動再啟動)。 - 堵料停機後光電仍被遮斷表示物料尚未清除,此時按復歸**無效**;(手冊 11)

檢查:✔ 兩份文件、✔ 第一筆提到堵料與 5 秒

![AT-11.1 文件檢索 ① 已索引的文件 ② 檢索結果與來源、相似度](screenshots/v1_acceptance/11_1_rag.png)

#### AT-11.2 上傳 Markdown、Word、Big5 文字檔;損壞的檔案說明原因 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 一次選 4 個檔案上傳(其中一個損壞) | 3 份加入、1 份說明原因 |
| 2. 查詢只出現在 Word 檔的內容 | 查得到 Word 檔內容 |

**實際**:索引共 3 個片段 · 1 份沒有加入 — 損壞.docx:不是有效的 Word 文件(.docx):檔案損壞、有密碼保護,或其實是舊版 .doc;請用 Word 另存成 .docx;命中:0.587 [軸承溫度.docx] 軸承溫度高於 75 度時,循環水泵必須立即停機。(手冊 11)

檢查:✔ 測試用 Word 檔已建立、✔ 3 份加入、1 份說明、✔ 命中 Word 檔內容

![AT-11.2 上傳文件 ① 哪一份沒有加入、為什麼 ② 成功加入的文件 ③ Word 檔內容可檢索](screenshots/v1_acceptance/11_2_upload.png)

<a id="area-12"></a>

### 4.12 綜合範例

#### AT-12.1 四柱同步升降平台:三個 POU 驗證、38 步整合情境、機架與 SCL — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 工作區範例「四柱同步升降平台」→ 逐一驗證 | 單元 14/14、整合 38/38、CASE 14/14 |
| 2. 「測試」頁再跑一次 | 52 點點位表與機架一起套用 |
| 3. 「匯出」頁看 SCL |  |

**實際**:E_AxisState、FB_Axis 14 步 PASS、Lift4 38 步 PASS;PASS · 38/38 步驟 · 298 項檢查;🔌 設備回授 21 條規則 · 觸發 438 次(鎖銷1 30、伺服1 30、煞車1 30、上極限1 9、下極限1 11、鎖銷2 30、伺服2 30、煞車2 28、上極限2 7、下極限2 11、鎖銷3 30、伺服3 30、煞車3 30、上極限3 9、下極限3 11、鎖銷4 30、伺服4 30、煞車4 30、上極限4 9、下極限4 11、給油壓力;機架 已綁定 52 / 62(手冊 15)

檢查:✔ 合併 = examples/multiaxis/lift4.st、✔ 整合情境 PASS 38/38、✔ 機架通道已綁定

![AT-12.1 四柱升降平台 ① TYPE / FB / PROGRAM 全部通過 ② 整合情境 38 步](screenshots/v1_acceptance/12_1_lift4.png)

#### AT-12.2 地熱輔機:依控制規格驗證、模擬 8 小時、改錯的程式被抓到 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 工作區範例「小型地熱輔機」→ 逐一驗證 | 4 個 FB + 主程式全部通過,模擬 8 h 以上 |
| 2. 指令列對合併檔套用規格互鎖再測 | 錯誤版本不通過 |
| 3. 把「先停泵才關主汽閥」的錯誤版本拿來測 |  |

**實際**:FB_Separator 20 步、FB_PlantMaster 48 步、FB_CoolingWaterPumpSet 23 步、FB_CoolingTower 16 步、GeoAux 67 步;模擬 8 h 17 min 49 s(298,690 個掃描週期;快轉跳過 298,209 個 = 99.84%)· 耗時 0.14 s;錯誤版本 exit 1(手冊 16)

檢查:✔ 合併 = geothermal.st、✔ 含規格互鎖 PASS、✔ 設定值 85 → 95 的版本不通過

```
$ plc-st test examples/geothermal/geothermal.st examples/geothermal/geothermal.scenario.json --spec examples/geothermal/03_final.spec.json --require-coverage
模擬 8 h 17 min 49 s(298,690 個掃描週期;快轉跳過 298,209 個 = 99.84%)· 耗時 0.14 s
設備回授 5 條規則 · 觸發 57 次(主汽閥開到位 16、主汽閥關到位 19、泵1建壓 18、泵2建壓 2、補水後水位恢復 2)
類比通道:SeparatorLevel 4-20mA(0…27648 = 4…20 mA) → 0…100 %;SeparatorPressure 4-20mA(0…27648 = 4…20 mA) → 0…10 bar;ReturnWaterTemperature 4-20mA(0…27648 = 4…20 mA) → 0…100 °C
PASS
CASE 覆蓋率 10/10 個標籤(100%)
說明:[PlantMaster] 互鎖「AlarmLampOnAnyAlarm」引用晚一個掃描週期的單元間訊號(CoolingTowerAlarm、CoolingWaterPumpAlarm),整合情境不逐週期檢查(單元情境仍會檢查)
[exit 0]
```

```
$ plc-st test <tmp>/bad.st examples/geothermal/geothermal.scenario.json --spec examples/geothermal/03_final.spec.json
模擬 8 h 17 min 49 s(298,690 個掃描週期;快轉跳過 298,246 個 = 99.85%)· 耗時 0.13 s
設備回授 5 條規則 · 觸發 50 次(主汽閥開到位 14、主汽閥關到位 16、泵1建壓 16、泵2建壓 2、補水後水位恢復 2)
類比通道:SeparatorLevel 4-20mA(0…27648 = 4…20 mA) → 0…100 %;SeparatorPressure 4-20mA(0…27648 = 4…20 mA) → 0…10 bar;ReturnWaterTemperature 4-20mA(0…27648 = 4…20 mA) → 0…100 °C
FAIL step 液位升到 86 %:同一個週期關主汽閥、開排水閥、警報: ⚠ 水不能進汽輪機:高高液位 / 高壓時主汽閥必關(需求第 1 點,跨單元) violated at cycle 289482
FAIL step 液位升到 86 %:同一個週期關主汽閥、開排水閥、警報: ⚠ 規格:Separator:TripOnHighLevelOrPressure violated at cycle 289482
…(共 22 列)
說明:[PlantMaster] 互鎖「AlarmLampOnAnyAlarm」引用晚一個掃描週期的單元間訊號(CoolingTowerAlarm、CoolingWaterPumpAlarm),整合情境不逐週期檢查(單元情境仍會檢查)
[exit 1]
```

![AT-12.2 地熱輔機工作區 ① 四個 FB + 自動接線主程式 ② 整合情境 67 步、模擬 8 小時](screenshots/v1_acceptance/12_2_geo.png)

<a id="area-13"></a>

### 4.13 版面、主題與可用性

#### AT-13.1 手機(Pixel 7):所有頁籤都不必左右捲動,可切換程式碼 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 以手機尺寸與觸控開啟 | 每一頁寬度都在畫面內 |
| 2. 逐一開啟 7 個頁籤 | 模擬與 I/O 面板可用 |
| 3. 切到「程式碼」並執行模擬 |  |

**實際**:412×839:7 頁都沒有水平溢出;觸控切換 start → motor = TRUE(手冊 12)

檢查:✔ 7 個頁籤都沒有水平溢出、✔ 觸控切換輸入有效

![AT-13.1 手機版 ① 觸控開關與燈號 ② 下方導覽列](screenshots/v1_acceptance/13_1_mobile.png)

#### AT-13.2 寬螢幕雙頁籤:模擬與測試並排 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 1920 × 1080 開啟,按「雙頁籤」 | 兩個頁籤同時顯示、不重疊 |
| 2. 右欄選「測試」 |  |

**實際**:模擬 725–1310 px、測試 1322–1908 px(手冊 12)

檢查:✔ 兩欄並排不重疊

![AT-13.2 雙頁籤(1920 × 1080) ① 左:模擬 ② 右:測試 ③ 雙頁籤開關](screenshots/v1_acceptance/13_2_dual.png)

#### AT-13.3 深色主題:文字對比符合 WCAG AA(4.5:1) — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 切換為深色主題 | 每一組都 ≥ 4.5,重新整理後保留 |
| 2. 計算主要文字與背景的對比 |  |

**實際**:#tab_gen h2 14.18、#tab_gen label 7.02、#tab_gen .hint 7.02、#gutter div 14.18、#nav button.on 6.06、#nav button:not(.on):not(.mcode) 7.02、#gensafe 12.26、#st_chk 7.22;最低 6.06:1(8 組)(手冊 12)

檢查:✔ 對比都 ≥ 4.5、✔ 重新整理後仍是深色

![AT-13.3 深色主題](screenshots/v1_acceptance/13_3_dark.png)

#### AT-13.4 只用鍵盤操作:編輯、檢查、模擬 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 游標在編輯器,Tab 縮排、Ctrl + / 註解 | 每個快捷鍵都有作用,焦點不會被困在編輯器 |
| 2. Ctrl + Shift + Enter 檢查、Ctrl + Enter 執行 |  |
| 3. Esc 後 Tab 離開編輯器 |  |

**實際**:註解 / 取消註解、檢查、執行都可用鍵盤完成;焦點可離開編輯器(手冊 12、18.3)

檢查:✔ Ctrl + / 註解、✔ Ctrl + Enter 執行並切到模擬頁、✔ Esc 後 Tab 離開編輯器

#### AT-13.5 隱私:取消「記住程式碼草稿」立即清除;API Key 從不儲存 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 輸入程式、規格需求與 API Key | 瀏覽器儲存空間沒有程式、需求與金鑰 |
| 2. 取消「記住程式碼草稿」並重新整理 |  |

**實際**:取消勾選後 localStorage 沒有程式碼、需求文字與金鑰(手冊 12)

檢查:✔ 勾選時會記住程式草稿、✔ 金鑰沒有存、✔ 取消後程式與需求都清除、✔ 重新整理後不還原

#### AT-13.6 手機上編輯並執行情境:每一步直式顯示 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 以手機尺寸開啟「測試」頁 | 名稱、設定輸入、等待、預期輸出都看得到也改得了 |
| 2. 改步驟 1 的設定輸入,執行情境 | 全部通過 |
| 3. 把步驟 2 的預期輸出改成錯的,再執行一次 | 步驟 2 下方顯示失敗與實際值 |

**實際**:欄寬 238 / 262 / 58 / 262 px;步驟 2:失敗 @700 ms✘ motor=FALSE (預期 TRUE)(手冊 8、12)

檢查:✔ 名稱、設定輸入、預期輸出欄都有 180 px 以上、✔ 沒有水平捲動、✔ 修改後的情境通過、✔ 步驟 2 顯示失敗與實際值

![AT-13.6 手機版情境測試 ① 一步一塊:名稱、設定輸入、等待、預期輸出 ② 這一步的結果](screenshots/v1_acceptance/13_6_mobile_test.png)

<a id="area-14"></a>

### 4.14 指令列與實務題庫

#### AT-14.1 從需求到匯出:一條龍指令列流程 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. `tags` 轉 VAR | 每一步 exit 0,最後得到 SCL |
| 2. `generate`(mock) |  |
| 3. `check` → `test` → `export` |  |

**實際**:generate(mock,離線示範)→ check → test PASS → export SCL,全部 exit 0(手冊 13)

檢查:✔ 情境通過、✔ SCL 有內容

```
$ plc-st generate "按 start 啟動 motor 並自保持,按 stop 停止" --tags <tmp>/p.csv --provider mock --scenario <tmp>/s.json -o <tmp>/m.st
info: auto-repair used 1 round(s)
[exit 0]
```

```
$ plc-st check <tmp>/m.st
[exit 0]
```

```
$ plc-st test <tmp>/m.st <tmp>/s.json
PASS
[exit 0]
```

```
$ plc-st export <tmp>/m.st --format scl -o <tmp>/m.scl
info: 程式列出 3 項現場電氣 / 接線假設,匯入實機前請逐項確認(plc-st assumptions <tmp>/m.st)
[exit 0]
```

#### AT-14.2 `run`:輸入事件與週期記錄 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 執行 60 週期,指定輸入事件並輸出 CSV | CSV 每列一個週期,數值正確;型別不符的值被拒絕 |

**實際**:cycle,time_ms,start,stop,motor,cnt ;第 3 週期 3,30,True,False,True,0 ;error: start is BOOL; cannot set it to 'on'(手冊 13)

檢查:✔ 61 列(含表頭)、✔ 第 3 週期 motor = True、✔ start=on 被拒絕並說明

```
$ plc-st run examples/motor.st --cycles 60 --at 2:start=TRUE --at 40:start=FALSE --trace <tmp>/r.csv
[exit 0]
```

```
$ plc-st run examples/motor.st --cycles 1 --set start=on
error: start is BOOL; cannot set it to 'on'
[exit 1]
```

#### AT-14.3 實務工控題庫 30 題:參考解全部通過 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. `plc-st bench` | 30 / 30 通過(點位一致、檢查、情境含逐週期互鎖、≥ 3 種廠牌匯出) |

**實際**:30 題;通過 30,失敗 0(手冊 14)

檢查:✔ 30 題通過、失敗 0

```
$ plc-st bench
PASS  BM-01  馬達啟停自保持 + 過載跳脫與復歸  [匯出 5/5: plcopen✓ scl✓ l5x✓ gxworks✓ sysmac✓]
PASS  BM-02  馬達正逆轉互鎖 + 換向停頓時間  [匯出 5/5: plcopen✓ scl✓ l5x✓ gxworks✓ sysmac✓]
PASS  BM-03  星-三角降壓啟動  [匯出 5/5: plcopen✓ scl✓ l5x✓ gxworks✓ sysmac✓]
PASS  BM-04  十字路口交通號誌 + 夜間閃黃  [匯出 5/5: plcopen✓ scl✓ l5x✓ gxworks✓ sysmac✓]
PASS  BM-05  水塔液位回差控制 + 高低警報與感測器故障  [匯出 5/5: plcopen✓ scl✓ l5x✓ gxworks✓ sysmac✓]
PASS  BM-06  輸送帶金屬件分揀(FIFO 追蹤)  [匯出 5/5: plcopen✓ scl✓ l5x✓ gxworks✓ sysmac✓]
…(共 32 列)
30 題;通過 30,失敗 0
[exit 0]
```

#### AT-14.4 評測工具流程(mock)與現場假設清單 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. `plc-st eval --provider mock` 跑一題 | 產生報告檔(mock 只驗證流程,不算評測結果) |
| 2. `plc-st assumptions` 列出現場假設 | 列出 6 項假設與行號 |

**實際**:eval 流程完成(mock provider 只驗證流程);現場電氣 / 接線假設 6 項(上機前請逐項到現場確認接線與設定):(手冊 13、14)

檢查:✔ 報告檔已產生、✔ 6 項假設

```
$ plc-st eval --provider mock --model demo --cases TC-01 --out <tmp>/e.md
demo: 1/1 PASS
report: <tmp>/e.md/20261224_095720/report.md
[demo] run 1/1 TC-01 PASS rounds=1 0.0s
[exit 0]
```

```
$ plc-st assumptions examples/sop_conveyor.st
現場電氣 / 接線假設 6 項(上機前請逐項到現場確認接線與設定):
  [ ] 第 10 行  啟動、復歸按鈕為常開(NO)接點:按下 = TRUE
  [ ] 第 11 行  停止按鈕為常閉(NC)接線:未按 = TRUE,按下或斷線 = FALSE → 全線依序停止
  [ ] 第 12 行  急停由安全繼電器以硬體切斷三台馬達電源;I_EStopOk 接安全繼電器輔助接點,正常 = TRUE
  [ ] 第 13 行  三台過載繼電器的輔助接點為常閉:正常 = TRUE,跳脫或斷線 = FALSE
  [ ] 第 14 行  堵料光電為遮光動作(遮斷 = TRUE),輸出型式(PNP / NPN)與 PLC 輸入模組相符
  [ ] 第 15 行  馬達接觸器沒有回授接點:程式以輸出狀態代表運轉,不偵測接觸器熔著或未吸合
[exit 0]
```

#### AT-14.5 錯誤輸入:說明清楚、exit 1,沒有 Python 錯誤堆疊 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 不存在的檔案、壞掉的 JSON、資料夾當檔案、二進位檔、未知 Profile | 都以 error: 開頭說明,沒有 Traceback |

**實際**:error: 找不到檔案:no_such_file.st / error: bad scenario JSON: Expecting value: line 1 column 12 (char 11) / error: examples 是資料夾,需要檔案 / error: pic.csv:無法辨識文字編碼或不是文字檔(支援 UTF-8、有 BOM 的 UTF-16、Big5);請另存成 UTF-8 / error: unknown profile 'abb'; available: iec, codesys, siemens-s7-1200 / error: 機架組態不是合法的 JSON:Expecting value: line 1 column 12 (char 11) / error: spec: JSON 格式錯誤:Expecting value: line 1 column 12 (char 11)(手冊 17)

檢查:✔ check no_such_file.st、✔ test examples/motor.st、✔ check examples、✔ tags /tmp/plcst-at-YYqe4K/pic.csv、✔ check examples/motor.st、✔ hw check、✔ spec check

```
$ plc-st check no_such_file.st
error: 找不到檔案:no_such_file.st
[exit 1]
```

```
$ plc-st test examples/motor.st <tmp>/bad.json
error: bad scenario JSON: Expecting value: line 1 column 12 (char 11)
[exit 1]
```

```
$ plc-st check examples
error: examples 是資料夾,需要檔案
[exit 1]
```

```
$ plc-st tags <tmp>/pic.csv
error: pic.csv:無法辨識文字編碼或不是文字檔(支援 UTF-8、有 BOM 的 UTF-16、Big5);請另存成 UTF-8 再試
[exit 1]
```

```
$ plc-st check examples/motor.st --profile abb
error: unknown profile 'abb'; available: iec, codesys, siemens-s7-1200, siemens-s7-1500, rockwell, mitsubishi, omron, strict, saturate
[exit 1]
```

```
$ plc-st hw check <tmp>/bad.json
error: 機架組態不是合法的 JSON:Expecting value: line 1 column 12 (char 11)
[exit 1]
```

```
$ plc-st spec check <tmp>/bad.json
error: spec: JSON 格式錯誤:Expecting value: line 1 column 12 (char 11)
[exit 1]
```

<a id="area-15"></a>

### 4.15 強健性與安全

#### AT-15.1 API 收到錯誤型別 / 結構:一律回 400 並說明 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 對 12 個端點各送 6 種錯誤型別的欄位(72 筆) | 沒有 5xx、沒有斷線、訊息不含 Python 內部錯誤 |

**實際**:72 筆請求:200 × 4、400 × 68(手冊 17)

檢查:✔ 只有 200 / 400、✔ 沒有內部訊息

#### AT-15.2 其他網站的網頁不能操作本機伺服器 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 帶其他網站的 Origin、偽造 Host 送出請求 | 回 403;自己的頁面照常使用 |

**實際**:跨來源 403、偽造 Host 403、同來源 200;請求來自其他網站(http://evil.example),已拒絕。請直接開啟 plc-st serve 顯示的網址;經(手冊 1.1)

檢查:✔ 跨來源 403、✔ 偽造 Host 403、✔ 同來源 200

#### AT-15.3 惡意內容只當文字顯示,不會執行 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 匯入含 HTML / 腳本的規格、點位表、情境 | 沒有任何腳本被執行 |
| 2. 逐頁顯示 |  |

**實際**:規格、點位表、情境共 9 處帶腳本的欄位都只顯示為文字(手冊 6.5、8)

檢查:✔ 沒有執行腳本

#### AT-15.4 靜態檔案:不能讀到套件以外的檔案 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 以 ../ 與編碼後的路徑讀取 | 全部 404 / 400,規格 JSON 裡的檔案路徑也被拒絕 |

**實際**:狀態碼 404、404、404、404、404;STError: spec: Web UI 不讀取伺服器上的點位表檔案(tags),請把點位寫進單元的 io(手冊 17)

檢查:✔ 路徑穿越都被拒絕、✔ 規格不能指向伺服器檔案

#### AT-15.5 大型程式:2,000 行的檢查、模擬、匯出時間 — ✔ 通過

| 步驟 | 預期 |
|---|---|
| 1. 產生 400 台馬達、約 2,000 行的程式 | 各步驟在 10 秒內完成 |
| 2. 檢查、執行 1,000 個週期、匯出 PLCopen |  |

**實際**:2,009 行、1200 個變數:檢查 0.4 s、模擬 1,000 週期 1.7 s、匯出 PLCopen 0.1 s(手冊 17)

檢查:✔ 0 錯、✔ 模擬完成、✔ 匯出完成、✔ 每一步 < 10 秒
<!-- /auto -->

## 5. 回歸測試

### 5.1 單元測試

<!-- auto:unit -->
| 檔案 | 測試 | 子測試 | 結果 |
|---|---:|---:|---|
| `test_a2a` | 31 |  | ✔ |
| `test_a2b` | 32 |  | ✔ |
| `test_a3_ci` | 7 |  | ✔ |
| `test_aoi_l5x` | 25 |  | ✔ |
| `test_array` | 7 |  | ✔ |
| `test_b3` | 11 |  | ✔ |
| `test_c1` | 20 | 30 | ✔ |
| `test_c2` | 18 | 40 | ✔ |
| `test_c3` | 19 | 42 | ✔ |
| `test_c4` | 31 | 48 | ✔ |
| `test_cases` | 10 | 54 | ✔ |
| `test_checker` | 8 |  | ✔ |
| `test_cli` | 4 |  | ✔ |
| `test_d1` | 22 |  | ✔ |
| `test_d2` | 21 | 91 | ✔ |
| `test_d2b` | 37 | 14 | ✔ |
| `test_d3` | 28 | 363 | ✔ |
| `test_dialect` | 15 |  | ✔ |
| `test_differential` | 11 | 194 | ✔ |
| `test_docreader` | 4 |  | ✔ |
| `test_e1` | 41 |  | ✔ |
| `test_e10` | 31 | 206 | ✔ |
| `test_e11_h0` | 19 |  | ✔ |
| `test_e11_h1` | 30 | 109 | ✔ |
| `test_e11_h2` | 49 | 29 | ✔ |
| `test_e11_h3` | 23 |  | ✔ |
| `test_e11_h3b` | 7 |  | ✔ |
| `test_e11_h4` | 17 | 10 | ✔ |
| `test_e11_h5` | 22 | 32 | ✔ |
| `test_e11_h6` | 21 | 19 | ✔ |
| `test_e12` | 36 | 11 | ✔ |
| `test_e12b` | 18 | 5 | ✔ |
| `test_e13` | 24 |  | ✔ |
| `test_e14` | 31 |  | ✔ |
| `test_e15` | 33 |  | ✔ |
| `test_e16` | 23 |  | ✔ |
| `test_e16b` | 46 | 144 | ✔ |
| `test_e17` | 27 | 66 | ✔ |
| `test_e2a` | 28 | 32 | ✔ |
| `test_e2b` | 19 | 5 | ✔ |
| `test_e3a` | 25 | 9 | ✔ |
| `test_e3b` | 18 | 93 | ✔ |
| `test_e4` | 24 |  | ✔ |
| `test_e5` | 40 | 62 | ✔ |
| `test_e6` | 22 |  | ✔ |
| `test_e7` | 33 |  | ✔ |
| `test_e8_review` | 12 |  | ✔ |
| `test_e8a` | 37 |  | ✔ |
| `test_e8b` | 10 |  | ✔ |
| `test_e9` | 17 |  | ✔ |
| `test_embed` | 5 |  | ✔ |
| `test_eval1219` | 4 |  | ✔ |
| `test_export` | 8 |  | ✔ |
| `test_f1a` | 18 | 54 | ✔ |
| `test_f1b` | 19 | 257 | ✔ |
| `test_f2` | 45 | 1329 | ✔ |
| `test_f2_export` | 30 | 155 | ✔ |
| `test_f2_lang` | 25 | 24 | ✔ |
| `test_f2_spec` | 16 | 66 | ✔ |
| `test_f2a` | 31 | 55 | ✔ |
| `test_f2c` | 7 |  | ✔ |
| `test_f2f` | 25 | 34 | ✔ |
| `test_inout` | 3 |  | ✔ |
| `test_interpreter` | 10 |  | ✔ |
| `test_iss1218` | 11 | 7 | ✔ |
| `test_iss1219` | 8 |  | ✔ |
| `test_l5x_struct` | 7 |  | ✔ |
| `test_llm` | 13 |  | ✔ |
| `test_llm_eval` | 12 | 14 | ✔ |
| `test_m31` | 4 |  | ✔ |
| `test_m32` | 9 |  | ✔ |
| `test_m34` | 45 |  | ✔ |
| `test_m34_review` | 18 |  | ✔ |
| `test_m36` | 31 |  | ✔ |
| `test_m37` | 17 |  | ✔ |
| `test_m37_review` | 14 |  | ✔ |
| `test_m38` | 16 |  | ✔ |
| `test_m39` | 16 |  | ✔ |
| `test_m40` | 10 |  | ✔ |
| `test_m41` | 16 |  | ✔ |
| `test_m42` | 16 |  | ✔ |
| `test_m43` | 22 |  | ✔ |
| `test_m43_review` | 15 |  | ✔ |
| `test_manual_sync` | 8 | 147 | ✔ |
| `test_multidim` | 4 |  | ✔ |
| `test_plcopen_schema` | 5 | 29 | ✔ |
| `test_pou_export` | 21 |  | ✔ |
| `test_profiles` | 3 |  | ✔ |
| `test_qa1` | 38 | 12 | ✔ |
| `test_qa2` | 10 | 15 | ✔ |
| `test_qa3` | 23 | 23 | ✔ |
| `test_qa5` | 21 | 52 | ✔ |
| `test_rag` | 8 |  | ✔ |
| `test_review_m29` | 29 | 17 | ✔ |
| `test_scenario` | 5 |  | ✔ |
| `test_scl_struct` | 5 |  | ✔ |
| `test_stdlib_probe` | 4 |  | ✔ |
| `test_struct` | 9 |  | ✔ |
| `test_struct_array` | 6 |  | ✔ |
| `test_struct_arrfield` | 12 |  | ✔ |
| `test_struct_copy` | 4 |  | ✔ |
| `test_struct_elem` | 5 |  | ✔ |
| `test_struct_export` | 6 |  | ✔ |
| `test_timer_edge` | 7 |  | ✔ |
| `test_u8` | 16 | 4 | ✔ |
| `test_ui4` | 10 |  | ✔ |
| `test_ui5` | 11 |  | ✔ |
| `test_ui6` | 9 |  | ✔ |
| `test_ui7` | 5 |  | ✔ |
| `test_ui8` | 5 |  | ✔ |
| `test_userpou` | 8 |  | ✔ |
| `test_web` | 14 |  | ✔ |
<!-- /auto -->

### 5.2 UI E2E

<!-- auto:ui -->
| 腳本 | 涵蓋內容 | 檢查 | 結果 |
|---|---|---:|---|
| `ui_a2a` | A2a UI 測試:常用標準函式(examples/stdlib_a2a.st:BYTE ROL 跑馬燈、BCD、FIND/MID/CONCAT、STRING(n)、MUX)。 | 11/11 | ✔ |
| `ui_a2b` | A2b UI 測試:日期時間型別(examples/datetime_demo.st):檢查、I/O 面板 IEC 格式顯示、TOD# 強制值、情境 JSON、匯出卡片。 | 11/11 | ✔ |
| `ui_c1` | C1 UI 測試:實務題庫情境(逐週期不變式 invariants、observe)在「測試」頁的顯示。 | 11/11 | ✔ |
| `ui_c2` | C2 UI 測試:題庫第 11–20 題在「測試」頁執行、錯誤解被抓到、可攜性警告(step / integral)在靜態檢查顯示。 | 9/9 | ✔ |
| `ui_c3` | C3 UI 測試:題庫第 21–30 題在「測試」頁執行、錯誤解被抓到、TOD 題匯出卡片、f_edge 關鍵字警告。 | 12/12 | ✔ |
| `ui_c4` | C4 UI 測試:LLM 服務錯誤(額度用完 402、非 JSON 503)時,產生頁顯示服務端的錯誤說明,而不是只有「HTTP Error 402」。 | 11/11 | ✔ |
| `ui_d1` | D1 UI 測試:安裝版(pip install . / Docker 映像)的 Web UI。 | 8/8 | ✔ |
| `ui_d2` | D2 操作手冊 E2E:以題庫 BM-02 正逆轉互鎖,走完「需求 → 產生 → 檢查 → 模擬 → 情境測試 → 匯出」整個流程, | 31/31 | ✔ |
| `ui_d2b` | D2b UI 測試(使用者實測 P0): | 15/15 | ✔ |
| `ui_d3` | D3 UI 測試:實機驗證探測程式 examples/hw_validation/l5x_arrays.st、L5X 陣列初值(D3-F1)、 | 11/11 | ✔ |
| `ui_e1` | E1(= D2d)UI 測試:工控安全 lint(U11 CASE 永假分支、U12 分支內計時器、U13 危險側預設值)、 | 18/18 | ✔ |
| `ui_e10` | E10 UI 測試:U7 現場電氣 / 接線假設檢核卡。 | 32/32 | ✔ |
| `ui_e11_h0` | E11 H0 瀏覽器驗證:S7-1200 模組正視圖模型庫(plc_st/web/hw/s7_1200/,由 `plc-st serve` 的 GET /hw/… 提供)。 | 8/8 | ✔ |
| `ui_e11_h3` | E11 H3(第 1 次)UI 測試:「模擬」頁機架卡片(S7-1200)。 | 47/47 | ✔ |
| `ui_e11_h3b` | E11 H3(第 2 次)UI 測試:「模擬」頁機架燈號跟著模擬(S7-1200)。 | 52/52 | ✔ |
| `ui_e11_h4` | E11 H4 UI 測試:「模擬」頁機架的類比模組換算(S7-1200)。 | 34/34 | ✔ |
| `ui_e11_h5` | E11 H5 UI 測試:匯出整合 —「位址依機架」。 | 22/22 | ✔ |
| `ui_e11_h6` | E11 H6 UI 測試:S7-1200 機型與模組整合驗收(H1–H5 串起來;使用手冊第 9 章「選擇機型與模組」的操作流程)。 | 37/37 | ✔ |
| `ui_e12a` | E12a UI 測試:大型多軸綜合範例(examples/multiaxis/ 四柱同步升降平台)在 Web UI 走一遍 —— | 16/16 | ✔ |
| `ui_e12b` | E12b UI 測試:大型多軸範例(examples/multiaxis/ 四柱同步升降平台)從「產生」頁多 POU 工作區開始,在 Web UI 完整走一遍 —— | 26/26 | ✔ |
| `ui_e13` | E13 控制規格:點位表接線極性欄位(contact / active / fail_state / safety)在 Web UI 的預覽與 VAR 宣告。 | 4/4 | ✔ |
| `ui_e14` | E14 規格 → 驗證資產:規格產生的檔頭(點位極性 / 安全責任)在「產生」頁假設檢核卡直接列出、「匯出」頁 SCL 預覽附安全責任清單、 | 6/6 | ✔ |
| `ui_e16a` | E16a「規格」頁籤:客戶需求 → AI 規格草稿(mock provider,離線)→ 待確認問題逐題回答 → 帶入回答再整理(確定性寫回) | 22/22 | ✔ |
| `ui_e16b` | E16b「規格」頁籤第 2 次:規格表格直接編輯(補 TBD → 題目自動結案、改名連動、增刪列、單元合併 / 改名、復原、簽核失效)與 | 42/42 | ✔ |
| `ui_e17` | E17 從客戶需求到 PLC(examples/geothermal/)在 Web UI 走一遍:範例需求 → AI 草稿(內建的真實 LLM 草稿,離線)→ 逐題回答 → 雙線圈被擋下 | 15/15 | ✔ |
| `ui_e2a` | E2a UI 測試:列舉型別(U15)— 靜態檢查的列舉規則、I/O 面板顯示成員名稱與下拉選單強制、波形以名稱標示、 | 15/15 | ✔ |
| `ui_e2b` | E2b UI 測試:列舉型別的方言提示與全格式匯出(U15)— examples/enum_station.st 靜態檢查、S7-1200 方言提示、 | 14/14 | ✔ |
| `ui_e2e` | Web UI 端到端測試(Node Playwright)。先啟動 `python -m plc_st serve --port 8765`,再於 repo 根目錄執行: | 130/130 | ✔ |
| `ui_e3a` | E3a UI 測試:功能塊實例陣列(U16)— 靜態檢查(索引範圍、未加索引呼叫、成員不存在、從未呼叫)、U12 安全 lint 支援實例陣列、 | 15/15 | ✔ |
| `ui_e3b` | E3b UI 測試:功能塊實例陣列匯出(U16)— SCL(PROGRAM → FB + 背景 DB + OB、多重背景陣列、TON → TON_TIME)、 | 14/14 | ✔ |
| `ui_e4` | E4 UI 測試:CASE 狀態覆蓋率(U14)— 情境測試頁執行後顯示覆蓋率卡片(每個 CASE 的標籤 ✔ / ⚠)、 | 18/18 | ✔ |
| `ui_e5` | E5 UI 測試(= D2c): | 16/16 | ✔ |
| `ui_e6` | E6 UI 測試:長時程模擬(U18)— 模擬頁批次執行的「時間長度」與「長時程模式」(計時器快轉、只保留變化點)、 | 19/19 | ✔ |
| `ui_e7` | E7 UI 測試:設備回授模型(U19)— 「測試」頁的設備回授規則表(由情境 JSON 載入、編輯同步回 JSON、新增 / 刪除、延遲格式檢查)、 | 22/22 | ✔ |
| `ui_e8b` | E8b UI 測試(U17 多 POU 工作區 UI): | 41/41 | ✔ |
| `ui_e9` | E9 UI 測試:U6 波形訊號篩選 / 釘選 + U3b「文件」頁一鍵載入範例廠內 SOP。 | 47/47 | ✔ |
| `ui_f1a` | F1a UI 測試:實機驗證清單新項目在 Web UI 上的「預期」實際操作一次。 | 12/12 | ✔ |
| `ui_f1b` | F1b 手冊 / README 稽核的 UI E2E: | 10/10 | ✔ |
| `ui_f2` | F2 完整功能測試發現的介面缺陷 → 回歸:連按「執行」/ 執行中單步、斷電重啟不弄壞虛擬 PLC、掃描週期與批次週期數檢查、事件值依型別解析、 | 17/17 | ✔ |
| `ui_f2a` | F2a 審查意見修正在 Web UI 的驗證:單元改名 → 工作區對應跟著改;對應到不存在的單元 → 報錯;同名點位位址衝突擋下; | 9/9 | ✔ |
| `ui_f2b` | F2 完整功能測試發現的介面缺陷(第二批)→ 回歸:情境表格格式錯誤不再清掉內容、含分號 / 負索引的情境來回不變、載入壞檔看得到檔案本身、 | 22/22 | ✔ |
| `ui_f2c` | F2 完整功能測試發現的介面缺陷(第三批)→ 回歸:情境內容跳脫、需求空白、重新整理後保留需求與點位表、還原原本的程式、Excel 貼上的點位表、 | 20/20 | ✔ |
| `ui_f2d` | F2 UI E2E:版面掃描 —— 各頁籤在 5 種寬度下,文字不互相重疊、輸入欄位不被擠扁、整頁沒有水平捲動。 | 7/7 | ✔ |
| `ui_f2f` | F2f 發布前審查意見修正在 Web UI 的驗證:快轉不再讓重新啟用的計時器提早到時;規格單元改名 / 合併後按「復原」,工作區 POU 的對應與 | 9/9 | ✔ |
| `ui_m34` | M34 UI 測試:CONSTANT / RETAIN / VAR_TEMP 與直接位址(點位表、檢查、模擬、斷電重啟、情境、匯出)。 | 18/18 | ✔ |
| `ui_m35` | M35 UI 測試:自訂 FUNCTION_BLOCK → Rockwell L5X Add-On Instruction(檢查、模擬、匯出卡片、預覽)。 | 9/9 | ✔ |
| `ui_m36` | M36 UI 測試:整個陣列傳入 VAR_IN_OUT / VAR_INPUT、陣列整體賦值(檢查、模擬、L5X COP、初值範圍檢查)。 | 9/9 | ✔ |
| `ui_m37` | M37 UI 測試:直接位址共用記憶體(%IB0 與 %IX0.x、%MW0 與 %MX 旗標同步;IEC 與 Siemens 位元組順序)。 | 7/7 | ✔ |
| `ui_m38` | M38 UI 測試:點位表 → 各廠牌標籤表匯出(TIA xlsx / Studio 5000 CSV / GX Works3 / Sysmac / CODESYS GVL)。 | 10/10 | ✔ |
| `ui_m39` | M39 UI 測試:點位表匯出依廠牌換算位址(IEC word 編號 ⇄ S7 位元組)+ Studio 5000 ALIAS 槽號。 | 14/14 | ✔ |
| `ui_m40` | M40 UI 測試:串流產生 —— 每輪完成即更新時間軸、進行中列、停止按鈕、錯誤事件、舊 API 後援。 | 19/19 | ✔ |
| `ui_m41` | M41 UI 測試:ARRAY OF STRUCT 且 STRUCT 含 ARRAY 欄位(examples/recipe_slots.st)。 | 8/8 | ✔ |
| `ui_m42` | M42 UI 測試:TYPE STRUCT 匯出至 Mitsubishi GX Works3 / Omron Sysmac Studio(examples/struct_gx_sysmac.st)。 | 9/9 | ✔ |
| `ui_m43` | M43 UI 測試:VAR_GLOBAL / VAR_EXTERNAL(examples/global_vars.st)。 | 11/11 | ✔ |
| `ui_qa1` | F2h QA1 UI 測試:安全檢查補兩條(從未寫入的內部 BOOL、永遠不成立且因此少掉功能的分支) | 12/12 | ✔ |
| `ui_qa23` | F2h QA2 + QA3 UI 測試:檔案 / 內容太大看得到原因(不再是連線中斷)、錯誤訊息寫出改法(INT_TO_INT、列舉轉整數、輸入位址重疊)、 | 13/13 | ✔ |
| `ui_qa45` | F2h QA4 + QA5 UI 測試:「匯出」頁顯示目前的程式對情境測試的狀態(還沒測、過期、未通過、通過…,都不阻擋匯出); | 31/31 | ✔ |
| `ui_ui8` | UI8 UI 測試:寬螢幕(≥1600px)雙頁籤 —— 右側同時顯示兩個頁籤(例:模擬 + 測試)。 | 22/22 | ✔ |
<!-- /auto -->

### 5.3 題庫、範例、交叉驗證與打包

<!-- auto:tools -->
| 項目 | 結果 | 輸出摘要 |
|---|---|---|
| 實務工控題庫參考解 | ✔ | 30 題;通過 30,失敗 0 |
| 範例 check + PLCopen XSD + 情境 | ✔ | 29 支範例、19 個情境、4 個多 POU 工作區、6 個機架組態;失敗 0 |
| 標準函式庫覆蓋率 | ✔ | 總計 112 項: OK 112 |
| 實機驗證包 | ✔ | 144 個檔案 |
| 套件內範例與 examples/ 一致 | ✔ | 一致 |
| 手冊目錄同步 | ✔ | 中、英兩份都是最新 |
| 中英文手冊同步 | ✔ | 69 / 69 節同步,0 個問題 |
| 建立建置環境(build) | ✔ | 完成 |
| 安裝 build | ✔ | 完成 |
| 建置 wheel / sdist | ✔ | Successfully built plc_st_auto-1.0.0.tar.gz and plc_st_auto-1.0.0-py3-none-any.whl |
| 乾淨 venv | ✔ | 完成 |
| pip install wheel[xsd] | ✔ | 完成 |
| 安裝版檢查(check_install --bin) | ✔ | 25/25 通過,失敗 0 |
| plc_st_auto-1.0.0-py3-none-any.whl | ✔ | 1071 KB |
| plc_st_auto-1.0.0.tar.gz | ✔ | 1344 KB |
<!-- /auto -->

### 5.4 依產品目標驗收(F2b)

| 目標 | 驗收方式 | 結果 |
|---|---|---|
| 1 多種輸入產生 ST | 文字、上傳檔案、點位表、控制規格、客戶需求 → AI 草稿 → 回答 → 簽核 → 工作區(UI E2E `e2e`、`c1`、`e16a`、`e16b`、`e17`) | ✔ |
| 2 RAG | 索引範例 SOP(9 段)、查「急停 復歸」命中 SOP-CV-02 / SOP-PLC-01;產生時附來源(`e9`) | ✔ |
| 3 四家 LLM | OpenAI、Gemini **真實呼叫**成功(見下表);Claude 為使用者 2026-12-19 實測,本次沒有金鑰;Ollama 只有單元測試 | ✔ / 部分未實測 |
| 4 虛擬 PLC | 模擬儀表板、情境、設備回授、長時程快轉、機架回放(`e2e`、`e6`、`e7`、`e11_*`);地熱整合情境模擬 8 h 17 min | ✔ |
| 5 多廠牌模擬 | 9 個 Profile × `motor.st`:檢查、執行、情境 | 9 / 9 ✔ |

真實 LLM 端對端(F2b,沒有使用 mock):

| 測試 | `gpt-5.4-mini` | `gemini-2.5-flash` |
|---|---|---|
| 範例 SOP 需求 + 點位表 + RAG + 情境修正(最多 3 輪),S7-1200 | 檢查 0 error;情境 **3 項不符** → 工具判定失敗(exit 1) | 檢查 0 error;情境 **3 項不符** → 工具判定失敗(exit 1) |
| 地熱需求 → 規格草稿 | 4 個單元、23 項沒有來源的內容改回 TBD、41 題待確認 | 5 次中 4 次成功(4 個單元);1 次回覆不是合法 JSON → 明確報錯 |
| 抽樣評測 TC-01、BM-01 – 03(各 1 次) | 1 / 4 | 1 / 4 |

這兩個較便宜的模型常常寫不對,和 44 題評測一致。工具的價值是寫錯時被情境、互鎖與規格檢查擋下來;**沒有情境的產生結果,檢查 0 error 不代表行為正確**。

## 6. 已知限制

| 項目 | 說明 |
|---|---|
| 實機驗證 | 尚未進行;匯出檔只通過格式驗證(PLCopen XSD)、再匯入比對與依廠牌手冊建立的規則檢查 |
| 極性檢查的範圍 | 只看自保持與同一個 IF 的閂鎖兩種結構。停止與啟動分開兩個 IF、中間變數、RS 正反器、巢狀 IF、總閘門寫反時不會報;要靠互鎖與情境測試。列入 v1.1 |
| 陣列型 STRUCT 整體當參數 | 不支援,會明確報錯(v1.1) |
| matiec 交叉驗證 | 96 支程式中 9 支有差異,都已判定為 matiec 本身的缺陷或規格允許的差異(`docs/differential_report.md`) |
| LLM 評測 | 有 / 無規格的對照見 `docs/eval_report_20261223_spec.md`;Claude 兩個模型於 2026-12-27 補測(`docs/eval_report_20261227_claude.md`):44 題 × 3 次 106/132 與 79/132,規格 + 情境 40/42 |
| 安全等級 | 本工具產生的是一般控制程式,不是安全等級程式;急停與高風險保護必須實作在認證的安全裝置 |

## 7. 重現方式

```
bash tools/build_matiec.sh                                                     # matiec(交叉驗證用,約 1 分鐘)
export NODE_PATH=$(npm root -g)                                                # Playwright
python tools/regression.py --work /tmp/reg                                     # 單元 + UI + 題庫與工具 + 打包
python -m plc_st serve --port 8765 &                                           # 驗收需要執行中的服務;AT-4.5 / 4.6 需要 OPENAI_API_KEY、GEMINI_API_KEY
node tests/acceptance/run.js docs/screenshots/v1_acceptance                    # 功能驗收(截圖 + results.json)
python tools/build_test_report.py --write                                      # 由 docs/test_data/v1.0/*.json 產生本報告的表格
```
