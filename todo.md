# TODO

## 📌 v1.0 衝刺計畫(2026-11-28 起;每次排程先讀這裡,選下一個未完成項目,完成後打勾)
**範圍(2026-12-08 使用者決定)**:v1.0 = 階段 A–D + 使用者實測回饋全部項目(U3b、U6、U7、U10–U20)+ S7-1200 機型與模組(H0–H6),
**功能完整、經使用者確認後才發布**(階段 E 功能完整化 → 階段 F 發布)。
**凍結規則**:除上述項目外,v1.0 前不做新的冷門語法特性(STRUCT 欄位為 ARRAY OF STRUCT、`ARRAY[*]`、外部讀取 `fb.arr[i]`、新匯出格式細節等),
一律放「v1.1 backlog」;只有題庫、交叉驗證或階段 E 項目實際需要時才做。發現的既有缺陷可當作當次項目修正。階段提早完成就直接進入下一階段。
**結案條件**:階段 F 完成並打 tag v1.0.0 → 寫 `docs/status_report_final.md`、標記「🏁 v1.0 結案」;或到 **2027-01-10**(台北時間)不論進度只做收尾並標記「🏁 結案」;
或連續 3 次排程因外部阻擋沒有可合併進展 → 寫明原因並標記「⏸ 暫停」(等待使用者確認發布不算外部阻擋)。
**注意**:排程設定本身原本寫 2026-12-12 結案,使用者需同步更新排程指示;若排程指示仍是 12/12,以排程指示為準。

### 階段 A 標準函式庫與正確性稽核(預計 11/28–11/30)
- [x] A1 `docs/stdlib_coverage.md`:對照 IEC 61131-3 第 3 版標準函式/標準 FB 表逐項標示(2026-11-28;`tools/stdlib_probe.py` 自動探測 112 項:OK 60 / 結果錯誤 7 / 未支援 45 = 53%)
- [x] A2 補齊缺口(拆兩次):
  - [x] A2a 依型別寬度的 SHL/SHR/ROL/ROR 與 AND/OR/XOR/NOT(含中間值)、`BOOL_TO_STRING`、MUX、MOVE、EXPT、MID/FIND/INSERT/DELETE/REPLACE、多引數 CONCAT、`STRING(n)`、`STRING_TO_*`、BCD、`TRUNC_xxx`、CODESYS `TO_xxx`、函式形式 ADD/GT/AND…(2026-11-29;覆蓋率 60 → 97/112 = 87%,WRONG 7 → 0;`tests/test_a2a.py` 31 項、`tests/ui_a2a.js` 11 項、`docs/test_report_A2a.md`)
  - [x] A2b TIME/LTIME/TOD/DATE/DT 常數、型別與運算函式(`ADD_TOD_TIME`、`SUB_DT_DT`、`CONCAT_DATE_TOD`、`DT_TO_TOD`…)、`TIME_TO_STRING` 改為 `T#1s500ms` 格式(原輸出毫秒數字)、`T#-22h30m` 負號作用於整個時間(原只作用於第一段)、型別化計數器 `CTU_DINT`/`CTD_UDINT`…、`LTON`/`TON_LTIME`、`WSTRING`/`CHAR`;profile/方言/匯出(PLCopen TOD/DATE/DT、Sysmac 型別名稱、L5X/GX 明確拒絕)、情境與 `--set` 可寫 `TOD#08:00:00`、I/O 面板 IEC 格式顯示(2026-11-30;覆蓋率 97 → **112/112 = 100%**;`tests/test_a2b.py` 32 項、`tests/ui_a2b.js` 11 項、`docs/test_report_A2b.md`;profile 型別差異**待實機**)
  - 每個函式至少一個邊界值測試,檢查器與方言警告同步更新;`tests/test_stdlib_probe.py` 的 `BASELINE_OK` 隨之調高
- [x] A3 GitHub Actions CI(unittest + PLCopen XSD 驗證;無法啟動就略過、改自我審查);README「目前狀態」改為實際狀態(2026-12-01;`.github/workflows/ci.yml`:Python 3.10/3.12 單元測試 + `tools/ci_examples.py`(23 範例 check + TC6 XSD、3 情境)+ stdlib 探測 + UI E2E(a2a/a2b);本機 3.10/3.11 皆 634 項通過;`tests/test_a3_ci.py` 6 項、`docs/test_report_A3.md`)
- 完成目標:常用標準函式與 FB 覆蓋率 ≥ 95%,ROL/ROR 等寬度錯誤修正並有回歸測試

### 階段 B 獨立參考實作交叉驗證(預計 12/1–12/3,替代目前無法進行的實機驗證)
- [x] B1 嘗試在雲端建置 matiec(iec2c → C → gcc)或 rusty;一次排程內建不起來就記錄原因,改用手算期望值對照表(2026-12-02;`tools/build_matiec.sh` 建置成功,固定 commit `dd35fae`,約 30 秒;`docs/test_report_B1.md`)
- [x] B2 `tests/differential/`:同一支 ST + 同一組輸入序列,逐掃描週期比對虛擬 PLC 與參考實作輸出(2026-12-02;`runner.py` + 第一批 13 支、`tests/test_differential.py` 9 項、CI `differential` job;抓到並修正 B-F1 標準 FB 未知參數靜默接受(CTU `RESET`)、B-F2 CTUD 同時上升緣;已知差異 KD1–KD5 見 `docs/differential_report.md`,**待實機**)
- [x] B3 ≥ 40 支程式(四則運算、溢位、型別轉換、計時器、計數器、邊緣偵測、字串、陣列、STRUCT、自訂 FB)結果一致;不一致逐一判定並寫入 `docs/differential_report.md`(2026-12-03;共 **47 支**:40 支完全一致、7 支含已判定差異;新增 `cases_more.py` 34 支;修正 B-F3 SR/RS 的 IEC 參數名 `S1/R`、`S/R1` 被拒絕、B-F4 TON 執行中調大 PT 使 Q 掉回、B-F5 REAL 改為 IEEE 單精度儲存;新增已知差異 KD6 `DINT_TO_TIME` 秒 vs 毫秒、KD7 TIME 解析度、KD9 整數中間值寬度(**待實機**);matiec 缺陷 M-D1 `TIME * 負數`;`tests/test_b3.py` 11 項、`docs/test_report_B3.md`)

### 階段 C 實務工控題庫(預計 12/4–12/8)
- [x] C1 `tests/benchmark/` 架構 + 前 10 題(需求文字、點位表 CSV、情境 JSON 含互鎖/安全逐週期檢查、參考解 .st)(2026-12-04;`plc_st/benchmark.py` 載入/驗證 + `python -m plc_st bench`、CI 步驟;情境新增 `invariants`(每掃描週期求值的 ST 布林運算式)與 `observe`(步驟期間須出現的值);BM-01–BM-10 參考解全部通過點位表一致性、check、情境、5/5 廠牌匯出(TC6 XSD);修正既有缺陷:點位表註解含半形逗號未加引號時 `parse_tags` 崩潰(AttributeError)→ 明確錯誤;UI 情境頁顯示「⚠ 名稱 違反 @第 n 週期」、observe 結果、🛡 標記與全域不變式數;`tests/test_c1.py` 20 項(含 7 個故意寫錯的解答必須被抓到)、`tests/ui_c1.js` 11 項、`docs/test_report_C1.md`)
- [x] C2 第 11–20 題(2026-12-05;BM-11 批次配料、BM-12 混合槽、BM-13 三層電梯、BM-14 溫控回差+超溫栓鎖、BM-15 PI 抗飽和、BM-16 SFC 氣壓缸步進、BM-17 洗車機、BM-18 自動門防夾、BM-19 空壓機輪替、BM-20 包裝計數;20/20 通過 check + 情境 + 5/5 匯出;題庫參考解併入 matiec 交叉驗證 `cases_bench.py`(67 支,題庫 20/20 一致);發現並修正可攜性缺陷 C-P1–C-P3:`step`/`integral` 等 IEC 關鍵字與 OpenPLC 標準庫 FB 名稱當變數 matiec 編譯失敗卻無警告 → 檢查器新增警告;`tests/test_c2.py` 15 項(10 個變異解全被抓出)、`tests/ui_c2.js` 9 項、`docs/test_report_C2.md`)
  - [x] C2b PR #69 審查修正(2026-12-06):BM-11 重量跳過 B 目標時 B 閥多開一週期 → 閥門以重量把關;BM-20 推箱中 reset 脈衝結束後箱數又變 1 → `box_pending`;兩題情境補邊界步驟、3 個回歸變異測試(`docs/test_report_C2.md` C2b)
- [x] C3 第 21–30 題(2026-12-06;BM-21 集水井雙泵交替、BM-22 秤重分級、BM-23 三色塔燈、BM-24 二段速輸送帶、BM-25 收捲張力、BM-26 加藥定比、BM-27 CIP 清洗(暫停式累計計時)、BM-28 旋轉分度台、BM-29 照明時段(TOD 跨午夜)、BM-30 運轉時數累計(RETAIN);30/30 通過 check + 情境 + ≥3 種匯出(29 題 5/5、BM-29 TOD 3/3,L5X/GX 明確拒絕);matiec 交叉驗證 77 支(題庫 30 支:28 完全一致、BM-27/30 差異經修正版 matiec 證明全部來自 **matiec 缺陷 M-D5**「TIME 加總剛好整秒未正規化,`T#500ms + T#500ms >= T#1s` 為 FALSE」,OpenPLC 同樣受影響);交叉驗證工具支援 TOD 字串輸入、比對 RETAIN 點位、`matiec_fix` 修正版比對;`f_edge` 警告訊息改為 edge-detection qualifier;`tests/test_c3.py` 19 項(13 個變異解全被抓出)、`tests/ui_c3.js` 12 項、`docs/test_report_C3.md`)
- [x] C4 30 題全部通過 check + 情境 + ≥3 種廠牌匯出(PLCopen TC6 XSD 通過);併入 `eval`(14 → 44 題)(2026-12-06;`eval --suite all|tc|bench`,題庫為盲測(情境與逐週期安全不變式不放進 prompt、不回饋),報告新增分組通過率、題庫未通過分類(含安全不變式、「僅晚 1 週期」診斷);API 失敗記為 ERROR 並顯示服務端說明(`LLMError`)。**真實評測**(OpenAI,每題 1 次):gpt-5-mini **31/44**(TC 11/14、BM 20/30)、gpt-4.1-mini **18/44**(TC 9/14、BM 9/30;三次執行 21/25/18,單次誤差約 ±4 題),見 `docs/eval_report_20261206_openai.md`;Gemini 金鑰 HTTP 402 額度用完未跑。評測發現並修正工具缺陷:**C4-F1** `T#5S` 等大寫時間單位被誤判語法錯誤(IEC 合法、matiec 接受;修正前 gpt-4.1-mini 7 題被誤判、修正輪還被誤導成 `T0S`)、C4-F2–F5 `END_CONSTANT`/缺 END_VAR/程式中段 VAR/`VAR_CONSTANT`/SCL `BEGIN` 錯誤訊息改為可修正的說明;UI:產生失敗時時間軸卡在「進行中」、狀態列檢查數不隨產生更新;`tests/test_c4.py` 31 項、`tests/ui_c4.js` 11 項(本機假 LLM 端點)、交叉驗證 78 支、單元 744 項、`docs/test_report_C4.md`)

### 階段 D 發布準備(D1–D3 完成;D4 併入階段 F2)
- [x] D1 `pyproject.toml`(`pip install .` → `plc-st` 指令)、Dockerfile(serve)(2026-12-07;套件名 `plc-st-auto`、版本 `1.0.0rc1`(取自 `plc_st.__version__`,D4 改為 1.0.0)、核心零相依、`[xsd]` extra 裝 lxml;題庫由 `tests/benchmark/tasks/` 搬到 `plc_st/benchmark_tasks/` 隨套件安裝(否則安裝版 `bench`/`eval --suite bench` 沒有題目);`serve --host`(預設 127.0.0.1;非本機位址印出「無登入驗證、伺服器 API 金鑰可被他人使用」警告)、`--version`、`/api/version` 與設定頁「關於」卡片;多階段 Dockerfile(wheel + lxml、非 root、HEALTHCHECK、`/opt/plc-st/examples`)、`.dockerignore`;`tools/check_install.py`(在 repo 外驗證安裝版 13 項 / `--url` 驗證執行中的服務 5 項);CI 新增 `package` job(build → 乾淨 venv 安裝 → check_install → docker build/run → 題庫);本機:wheel/sdist 建置無警告、venv 13/13、**Docker 映像實際建置執行** 5/5 + 題庫 30/30 + UI E2E(C1–C3、D1)40/40;`tests/test_d1.py` 22 項、`tests/ui_d1.js` 8 項、單元 766 項、`docs/test_report_D1.md`)
- [x] D2 `docs/user_manual.md`:需求 → 產生 → 模擬 → 情境測試 → 匯出 完整操作手冊(附截圖)(2026-12-07;15 節,以 BM-02 走完安裝 → 需求/點位表 → LLM 設定 → 產生 → check/Profile → 模擬/波形 → 情境(含失敗判讀、產生時以情境驗證)→ 匯出/標籤表 → RAG → 手機 → 指令列(實測輸出)→ 題庫/評測 → 疑難排解 → 附錄;13 張截圖由 `tests/ui_d2.js` 自動產生(31 項;LLM 回應為本機固定端點,model 標示 `demo-fixed-reply`,手冊明寫非真實輸出),另附真實 gpt-5-mini 產生 BM-02 範例;`tests/test_d2.py` 21 項(手冊 22 行 `plc-st` 指令以 `cli.build_parser()` 解析、第 12 節流程實際執行比對輸出);撰寫時發現並修正 **D2-F1** 產生頁預設勾選的情境驗證用的是內建馬達範例情境,貼上別的點位表時 3 輪修正全耗在 `unknown variable start` → 情境直接變數不在點位表也不在需求文字時略過並說明(FB 成員 `t.Q` 不列入);**D2-F2** `END_IF` 等複合敘述缺 `;` check 無提示,matiec/OpenPLC 卻編譯失敗(真實 gpt-5-mini 輸出 8 處)→ 所有 Profile 可攜性警告 + 3 支範例補分號、matiec 對照測試;單元 787 項、UI E2E ui_d2 31/31、ui_e2e 130/130、m40/c1–c4/d1 全過、`docs/test_report_D2.md`)
- [x] D3 `docs/hardware_validation_checklist.md`:彙整 todo.md 所有「待實機」項目為可勾選清單(廠牌/版本、匯入步驟、預期結果、範例檔)(2026-12-08,提前一天;**44 項**:TIA 8、Studio 5000 9、GX Works3 5、Sysmac 5、CODESYS/TwinCAT 7、行為探測 9、OpenPLC 1,每廠牌另加「基本匯入 BM-01」與「計時器 BM-02」P1 項,第 9 節列出每種結果對應要改的程式;`examples/hw_validation/` 11 支不需接線的探測程式(KD1/2/3/6/9、有號 SHR、字串範圍、`step`、TON 週期、M-D5、L5X 陣列),清單上「虛擬 PLC」16 行與「matiec」9 行的預期值由測試實際執行比對;`tools/hw_pack.py` 一次產生驗證包(43 檔 + 探測 × 5 格式、`--zip`);撰寫時發現並修正 **D3-F1** L5X 匯出**靜默丟掉陣列初值**(匯入後全為 0,AOI 區域陣列亦同;常數陣列一律拒絕)→ `<Data><Array>` Decorated 資料、**D3-F2** STRING/STRUCT/FB 實例初值不會進 L5X 卻無提示 → Rockwell 方言警告、**D3-F3** Logix 建議 TONR/TOFR/CTUD 搭配 TIMER/COUNTER 標籤 → FBD_TIMER/FBD_COUNTER、**D3-F4** 匯出頁預覽停在舊程式;新發現 matiec 拒絕 `SHR(INT)`(IEC 規定 ANY_BIT,檢查器尚無警告);`tests/test_d3.py` 28 項、`tests/ui_d3.js` 11 項、單元 852 項(matiec 已建置,0 略過)、UI E2E 22 套 396/396、`docs/test_report_D3.md`、截圖 `docs/screenshots/d3/`)
- [ ] D4 → 移到階段 F2(v1.0 範圍擴大後,全專案回歸與發布放在最後)

### 📥 使用者實測建議(2026-12-07 納入;U 編號 = 建議編號)
**排序原則**:P0 是實測踩到的缺陷,v1.0 前修;P1 只在不延誤 D3/D4 的前提下做,來不及就整批移到 v1.1;P2 直接進 v1.1 backlog。(2026-12-08 起:P1、P2 全部併入 v1.0,見階段 E。)D3/D4 最晚 12/11 完成,12/12 只做收尾。
預定順序:12/8 D2b、D3 完成 → **階段 E(E1 = D2d 從 12/9 開始,依序到 E12)→ 階段 F 發布**(2026-12-08 使用者決定擴大 v1.0 範圍)。
- [x] **D2b P0 修正 + 測試隔離**(2026-12-08 完成)
  - [x] U1 LLM 回應被截斷:Claude `max_tokens` 寫死 4096(`plc_st/llm.py`),使用者實測 24 點位地熱電廠聯鎖(約 212 行 ST)輸出到一半被截斷,
    只報 `no ST code found in LLM response`,看不出原因;調到 8192 後第 0 輪就通過。→ 預設 8192,開放 CLI `--max-tokens`、UI 設定、`eval` 傳遞;
    偵測截斷:Claude `stop_reason == "max_tokens"`、OpenAI `finish_reason == "length"`、Gemini `finishReason == "MAX_TOKENS"`、Ollama `done_reason == "length"`
    → `LLMError`「LLM 回應因達到 max_tokens 上限被截斷,請調高上限或精簡規格」;`extract_st` 看到 `PROGRAM` 開頭卻沒有 `END_PROGRAM` 時也提示可能截斷。
    每家各一個截斷回應的單元測試(假 transport),UI 錯誤訊息 E2E。
  - [x] U2 點位表有解析錯誤時阻止「產生 ST」:預覽已顯示「✕ 1 處錯誤」(例:comment 含 `重量(公克,450~550g)`)仍可送出,送出後才報錯
    → 按下時攔截、提示並捲到錯誤列;`tags.py` 多欄錯誤訊息指出是哪個欄位多了逗號、示範用雙引號包住。
  - [x] U5 測試環境隔離(使用者 Windows 環境:已設 `OPENAI_API_KEY`、已裝 `pypdf`):`test_embed.test_errors` 清除所有 LLM/embedding 金鑰環境變數;
    `read_pdf` 目前只在 pypdf **拋例外**時回退 stdlib,pypdf 回傳空字串時不回退 → 空結果也回退;在「已裝 pypdf + 已設金鑰」環境實測兩個測試。
  - **結果**(2026-12-08;`tests/test_d2b.py` 37 項、`tests/ui_d2b.js` 15 項、`docs/test_report_D2b.md`、截圖 `docs/screenshots/d2b/`):
    U1 Claude 預設 8192、`generate`/`eval --max-tokens`、設定頁「最大輸出 tokens」(會記住、送到 API);OpenAI 官方 `max_completion_tokens`/相容服務 `max_tokens`、Gemini `maxOutputTokens`、Ollama `num_predict`(未指定時沿用服務端預設,避免推理模型被 8192 截斷);四家截斷訊號 → `LLMTruncated`(訊息含原因與目前上限),UI 顯示「調高最大輸出 tokens」按鈕直達設定頁;`extract_st` 對「有 PROGRAM 沒有 END_PROGRAM」提示可能截斷。U2 `validate_tags` 在 CLI `generate --tags`、`/api/generate`、UI 三處把關(不呼叫 LLM),UI 列出錯誤、選取錯誤行、捲到預覽錯誤列;多欄錯誤以欄位合理性 + 括號平衡推測是哪一欄(註解/陣列初值),附加好雙引號的整列;CLI `--tags` 改用 utf-8-sig(Excel BOM)。U5 `tests/_env.py` `no_api_keys()`(移除而非設空字串、只在 with 內生效;`test_llm` 原本直接 `os.environ.pop` 會永久刪除);`read_pdf` 在 pypdf 回傳空字串時也回退 stdlib;模擬使用者環境(4 個金鑰 + 回傳空字串的 pypdf)重跑 6 個受影響測試全過;順手修 `test_c4` 未裝 lxml 時 XSD 測試誤判(main 上 Python 3.11/3.12 原本 1 項失敗)。**未能重現**使用者 Windows 的原始失敗(本機 pypdf 3.17/4.3/5.1/6.17 對測試 PDF 都拋例外、設金鑰時測試也通過),修正為防禦性處理,請使用者在 Windows 重跑 `python -m unittest discover -s tests` 確認。單元 824 項(3.11/3.12/3.13)、UI E2E 21 套 385/385、題庫 30/30
- [x] **D2c P1 準確率與成本透明**(= 階段 E5,2026-12-10 完成 U4、U3a;U3b → E9)
  - [x] U4 依 Profile 把方言禁忌注入 system prompt:實測 `--profile rockwell` 時 Claude 仍用 IEC `R_TRIG` 觸發方言警告 → 由 `profiles.py`/`dialect.py`
    產生各廠牌規則(Rockwell:無 TIME/`T#`、IEC FB 改 TONR/TOFR/OSRI/CTUD;S7-1200:無 64 位元整數、LTIME/DT;Mitsubishi/Omron 型別限制…),
    放進 `build_prompt()`;單元測試驗證 prompt 內容,有金鑰時以題庫 `--profile rockwell` 比較方言警告數。
  - [x] U3a 產生流程時間軸顯示每輪與總計 input/output tokens(重用 `llm_eval._Usage`),可填單價估算費用(同 `eval --price`)。(E5 2026-12-10 完成)
  - [x] U3b 「文件」頁一鍵「載入範例廠內 SOP」(隨套件附範例文件),降低 RAG 入門門檻;手冊第 10 節同步。(→ 階段 E9,2026-12-13 完成)
- [x] U8 Claude 44 題基準(**2026-12-19 使用者實測 `--repeat 1`**:claude-sonnet-5-5 35/44(題庫 26/30)、claude-haiku-5-5 24/44(題庫 18/30),見 `docs/eval_report_20261219_user.md`;`--repeat 3` 留給有金鑰的排程補足)(`claude-sonnet-5-5`、`claude-haiku-5-5`,`--suite all --repeat 3`)作為 v1.0 發布頁多模型對照:雲端排程環境**沒有 `ANTHROPIC_API_KEY`**,
  排程無法執行 → 需使用者在本機執行
  `plc-st eval --provider claude --model claude-sonnet-5-5 --model claude-haiku-5-5 --suite all --repeat 3`,把 `eval_out/<時間>/report.md` 放到 `docs/`;
  或在雲端環境設定金鑰,排程偵測到就自動跑(見排程備忘)。不以 mock 結果代替。
- 使用者回報的 RAG 實驗(未經排程重現,引用時須註明「使用者實測」):6 組 RAG vs 無 RAG(Claude Sonnet 5.5),通過率 2/3 → 3/3、一次正確率 0% → 66.7%、
  三案總耗時 225.97 s → 77.26 s(−65.8%)、估算費用 $0.5956 → $0.2260(−62.1%,主要是修正輪重寫整支程式的輸出 token 減少),本機 TF-IDF 檢索 < 2 ms。
  U3a 完成後可在 UI 直接看到這類差異;可作為 v1.0 發布說明中 RAG 價值的依據。

### 📥 使用者實測回饋 2:大型多軸設備專案(2026-12-08 納入;編號接續 U9–U20)
**來源**:使用者以一份真實大型設備的 PLC 順序動作設計書(9 個 POU、45+ 陣列 I/O、60+ 參數、15 項安全功能、28 個長時程測試案例)實測 v1.0.0rc1(`ab98a82`)。
單軸簡化版在 Web UI 通過「靜態檢查 0 錯 / 0 警告」與「10/10 情境」,但經工程師逐行審查**仍不能用於實機**。
(repo 為公開,原始文件與專案名稱不放進 repo;以下只記錄問題本身。)
**排序**:2026-12-08 使用者決定**全部併入 v1.0**(功能完整、確認後再發布),執行順序見「階段 E」。
- [x] U9(P0)大型程式被 `max_tokens = 4096` 截斷並誤報 `no ST code found` → **D2b 已修**(預設 8192、四家截斷偵測、UI「調高最大輸出 tokens」)
- [x] **D2d P0 工控安全 Lint + 小修正**(= 階段 E1,2026-12-09 完成,結果見階段 E 的 E1)
  - [x] U10 Gemini 預設模型 `gemini-2.0-flash` 已被 Google 下架(404)→ 改 `gemini-2.5-flash`(`plc_st/llm.py` 預設、UI 下拉、手冊、測試)
  - [x] U11 **CASE 永假分支**:`CASE st OF 40:` 分支內寫 `IF st = 110 THEN …`(進入 40 時 st 已不是 110,條件永不成立 →
    從 110 狀態啟動時沒有先解除機構鎖定就動作,實機會損壞機構)。規則:`CASE v OF c:` 分支內比對 `v = k`(k 為不在該分支標籤內的常數)、
    且在該敘述之前分支內沒有對 v 賦值(含 `=>` 輸出、VAR_IN_OUT 傳入)→ **error**(可證明永假,會回饋 LLM 修正);`v <> k` 永真同理
  - [x] U12 **計時器/邊緣偵測寫在分支內**:`TON`/`TOF`/`TP`/`CTU`/`CTD`/`R_TRIG`/`F_TRIG`(含自訂 FB 內)只在 `CASE`/`IF` 分支內呼叫 →
    **warning**(跳離狀態後 IN 沒被清成 FALSE,下次進入同一狀態會立刻到期;建議在分支外每週期呼叫,或在狀態切換時以 IN := FALSE 呼叫一次重設)
  - [x] U13 **危險側預設值**:名稱含 `EStop`/`Estop`/`Safety`/`Safe`/`Permit`/`Ok`/`DumpOk`/`Clamped`/`Engaged`/`Locked`/`Interlock` 等的 BOOL 輸入
    (`VAR_INPUT`、`%I` 位址、點位表 IN)初值為 `TRUE` → **warning**(斷線/漏接會被當成「正常」;應預設 FALSE,斷線即安全)
  - [x] U20 **非安全等級提示**:產生頁與匯出頁、手冊、README 加上「本工具產生的是非安全等級(Non-Safety-Rated)控制邏輯;急停與高風險保護必須實作在
    認證安全 PLC / 安全繼電器(ISO 13849 / IEC 61508),主控程式中的安全條件只算功能層備援」
  - 完成條件:三條 lint 各有正例/反例單元測試(含上述實測寫法的最小重現),30 題題庫參考解與 `examples/` 不得出現誤報(若有命中要逐一判定是真問題或規則需收斂);
    U11–U13 的訊息放進 `generate` 修正 prompt(只回饋 error,warning 列在結果區);UI E2E:檢查結果顯示三種新訊息、提示文字;`docs/test_report_D2d.md`
- [x] U14(P1,→ E4)**CASE 狀態覆蓋率**(E4 2026-12-10 完成):情境測試結束後列出「未涵蓋的 CASE 狀態與分支」(例:`⚠ 未覆蓋狀態:110, 75, 210`);
  實測中 10/10 PASS 卻因情境從初始狀態出發,沒測到「從 110 啟動 → 40」這條最致命的路徑
- [x] U15(P1,→ E2)`TYPE E_State : (IDLE := 0, RUN := 10); END_TYPE` 列舉型別(解析、`E_State#RUN`、檢查、各格式匯出)— E2a(解析/虛擬 PLC/檢查/情境/UI)2026-12-09 完成,E2b 方言與全格式匯出 2026-12-10 完成
- [x] U16(P1,→ E3)功能塊實例陣列 `ARRAY[1..4] OF FB_Axis`,含 `ARRAY OF TON`(原本報「is not a function block instance」);多軸/多泵/多工站必備 — E3a(虛擬 PLC/檢查器/外部名稱/UI)、E3b(各廠牌匯出)2026-12-10 完成
- [x] U17(P2,→ E8;E8a 後端、E8b UI 2026-12-12 完成)多 POU 工作區:UI 可建立/切換多個 POU(先逐一產生並驗證 FB,再由主程式組裝);system prompt 目前要求「exactly one PROGRAM」,改為允許 FB + PROGRAM
- [x] U18(P2,→ E6,2026-12-11 完成)長時程模擬:UI 批次上限 5000 週期(100 ms 掃描只有 8.3 分鐘),實測被迫把 10 s 縮成 200 ms → 無輸入事件區間的計時器快轉或可設定的長時程模式(7200 s 等級)
- [x] U19(P2,→ E7,2026-12-11 完成)簡易設備回授模型(plant feedback hook):情境/模擬可設定「`Q_BrakeRelease` ON 後 0.5 s 令 `I_BrakeReleased := TRUE`」這類延遲回授,不必手寫數十個事件

### 📥 使用者決定 3:規格完整化與「從客戶需求開始」(2026-12-19 納入 v1.0;編號接續 U21–U22)
- **U21 規格完整化**(使用者 2026-12-19 決定併入 v1.0):需求、點位與功能邏輯仍由人提供並簽核;在產生 ST **之前**加一段結構化的「控制規格」,讓產生與驗證更確定:
  ①控制規格與邏輯邊界(設定值、回差、逾時秒數、啟停順序、互鎖條件)②點位表與實體接線極性(I/O 名稱、型別、位址、NO / NC、TRUE 代表什麼、感測器斷線或異常時讀到的值)
  ③安全責任分配(急停、光柵、超溫跳脫等高風險保護由認證安全繼電器 / 安全 PLC 實作,主控 PLC 程式只算功能層備援)。
  原則:**LLM 只找缺口與提問,不替人填數值**;規格項目盡量變成確定性的檢查(互鎖 → 逐週期不變式、逾時 / 順序 → 情境骨架、極性 → 檢查器);人簽核後規格版本與產出的程式綁在一起。
  依據:2026-12-19 使用者實測 —— 給 claude-sonnet-5-5 廠內 SOP(等於給規格)後由 19 處不符變成一次通過;沒有點位表的 TC 題模型會自行改變數名稱。
- **U22 從客戶需求開始**(使用者 2026-12-19):廠商提出建廠需求(例:小型地熱發電示範機組)→ AI 協助拆解系統與單元、列出待確認問題、擬出「控制系統規劃」
  (單元 / 功能清單、I/O 估算 → 建議的機架組態、每個單元的控制規格草稿)→ 各單元進入 U21 規格 → 多 POU 工作區產生與驗證 → 匯出。
  範圍:本工具負責**控制系統**部分;製程設計、設備選型與計算、預算、工期、法規許可不在範圍內(規劃書中列為「需由製程 / 專業工程師提供」的輸入)。
  範例一律自行撰寫的匿名設備,不使用使用者實際專案的文件與設計內容(repo 公開)。

### 階段 E 功能完整化(2026-12-08 使用者決定併入 v1.0;每項 ≤2h,依序做;細節見上方 U 編號與下方「📌 實體 PLC 機型與模組」)
- [x] E1 = D2d P0 工控安全 Lint + 小修正(U10 Gemini 預設模型、U11 CASE 永假分支、U12 分支內計時器、U13 危險側預設值、U20 非安全等級提示)(2026-12-09;新增 `plc_st/safety_lint.py`,訊息以 `safety:` 開頭、所有 Profile 都檢查:**U11 error** CASE 分支內比對選擇子的其他值(`=` 永假、`<>` 永真、單一標籤 `<> 自己`、ELSE 分支比對其他標籤),標籤可含範圍與 VAR CONSTANT,比對前可能改寫選擇子(指派、`=>`、VAR_IN_OUT、呼叫所屬 FB、全域/IN_OUT 別名、迴圈內改寫)一律不報,ELSIF 依 IEC 語意判斷;**U12 warning** TON/TOF/TP/LTON/計數器/R_TRIG/F_TRIG 與**內含計時器的自訂 FB 實例**只在分支內呼叫(每條路徑都呼叫或有 `IN := FALSE` 重設則不報);**U13 warning** 安全名稱(EStop/Safety/Permit/Ok/Clamped/Locked/Interlock…,Pressed/Fault/Open 等異常語意除外)的 BOOL 輸入(VAR_INPUT、`%I`)預設 TRUE,點位表預覽同步「⚠ 安全提醒」;IF/CASE AST 附行號;system prompt 加三條規則;U11 error 進修正 prompt、warning 不進(測試確認);**U10** Gemini 預設 `gemini-2.5-flash`、設定頁 Model 欄顯示各 provider 預設模型(`/api/version` `default_models`);**U20** 產生頁、匯出頁、手冊、README 非安全等級提示;手冊新增 6.1 工控安全檢查;順手修既有缺陷:產生結果的問題清單帶行號時以預設藍色按鈕顯示、文字看不清楚。誤報稽核:30 題參考解 0、examples/ 34 支只有 `aoi_l5x.st` 1 項(判定為真問題,加註保留)、單元測試 796 次 check 0 誤報;既有真實 LLM 輸出 208 段有 44 項 U12 warning(抽查 BM-04 為真問題)。`tests/test_e1.py` 41 項、`tests/ui_e1.js` 18 項(CI 已加入)、單元 893 項(matiec 已建置,0 略過)、UI E2E 23 套 414/414、題庫 30/30、`docs/test_report_E1.md`、截圖 `docs/screenshots/e1/`;本次環境無任何 LLM 金鑰,system prompt 新規則的真實評測留到 E5)
- [x] E2 U15 列舉型別(2026-12-10 完成):E2a 解析 / 虛擬 PLC / 檢查器(`TYPE E_State : (IDLE := 0, RUN := 10); END_TYPE`、`E_State#RUN` 與裸名稱、CASE 標籤、
  與整數比較的規則、I/O 面板與波形顯示名稱、情境可寫名稱);E2b 方言與全格式匯出(PLCopen `<enum>`、SCL、L5X/GX 無列舉 → 轉常數並提示、Sysmac);
  U11 永假分支規則支援列舉常數
  - [x] E2a 解析 / 虛擬 PLC / 檢查器 / 情境與 UI(2026-12-09;語法:成員可省略數值、基底型別寫在前或後、型別預設值、一個 TYPE 區塊多個定義;引用 `E#X`、`E.X`、裸名稱統一改寫為 enum 節點(同名變數優先、多個列舉同名成員為不明確);虛擬 PLC 以基底整數儲存、**未給初值為第一個成員**(IEC);STRUCT 欄位/陣列/FB 參數/FUNCTION 回傳/VAR_GLOBAL/`AT %MW` 皆可;檢查器:非成員整數 → error(指派/比較/CASE 標籤,列出成員與數值)、成員整數 → 建議 `E#X`、不同列舉 → error、INT ↔ 列舉與列舉算術 → warning、不明確/遮蔽/未知成員;**U11 永假分支支援列舉常數**、訊息用名稱;情境 set/expect/observe、CLI `--set`、批次事件可寫名稱,結果附 `actual_text`;UI I/O 面板列舉輸入下拉選單、波形匯流排顯示名稱;E2b 前非 st 匯出明確拒絕(原本 PLCopen/SCL/L5X 會靜默丟掉 TYPE);順手修既有缺陷:IF/ELSIF 條件內的錯誤沒有行號、CLI `--set x=abc` 直接丟 ValueError;matiec 交叉驗證 +2 支一致(共 80 支);`tests/test_e2a.py` 28 項、`tests/ui_e2a.js` 15 項(CI 已加入)、單元 921 項(matiec 已建置,0 略過)、UI E2E 24 套 429/429、題庫 30/30、手冊 6.2、`docs/test_report_E2a.md`、截圖 `docs/screenshots/e2a/`)
  - [x] E2b 方言與全格式匯出(2026-12-10;新增 `plc_st/enumlower.py`:原文層級改寫(`lexer.scan()` 與 lexer 同規則、引用判斷同 `resolve_enums`,成員存取/具名參數/呼叫/同名變數不改,其餘文字與註解原樣保留);**PLCopen** 原生 `<dataType><enum>`(具名值、基底型別、型別預設值,TC6 XSD 通過);**SCL / L5X / GX Works3**(沒有使用者列舉型別)宣告改基底整數型別、引用寫成數值 + 名稱註解 `seq := 90 (*E_Seq#ALARM*);`(CASE 標籤同,不依賴各家「常數可否當 CASE 標籤」規則)、檔頭/MainRoutine 對照表,**未給初值的列舉變數明確補第一個成員的數值**(VAR/INPUT/OUTPUT/TEMP/STRUCT 欄位/陣列;IN_OUT、EXTERNAL、FUNCTION 參數不補),L5X 無號基底改 DINT;**Sysmac** 列舉資料型別表 + 成員名稱引用,不同列舉同名成員或變數遮蔽成員時明確拒絕;方言提示:S7-1200/1500、Rockwell、Mitsubishi 在列舉定義行說明轉換、Omron 同名成員;E2a 的 Rockwell「列舉初值不會匯出到 L5X」誤報移除,新增 Rockwell「STRUCT 欄位初值不會進 L5X UDT」提示(既有靜默丟失,10 支既有範例命中、皆真問題);**原程式 / 數值降轉 / 名稱降轉在虛擬 PLC 上逐週期一致**,降轉輸出經 matiec 交叉驗證 +2 支一致(共 82 支,runner 新增 `matiec_st`);順手修既有缺陷:**一個 TYPE 區塊兩個以上 STRUCT 時 5 種格式匯出全部失敗**(E2a 起允許多定義,匯出仍用單一正規式)、CASE 標籤裸名稱範圍 `MOVE..DWELL:` 解析失敗、編輯器 `E_Seq#ALARM` 只上色到 `E_Seq#A`;範例 `examples/enum_station.st` + 情境 10 步;實機驗證清單 +5 項(HV-S9/R10/M6/O6/C8,共 49 項);稽核:既有 78 支程式 5 種匯出輸出與 main 完全相同;`tests/test_e2b.py` 19 項、`tests/ui_e2b.js` 14 項(CI 已加入)、單元 940 項(matiec 已建置,0 略過)、UI E2E 25 套 443/443、題庫 30/30、範例 24 支 + 4 情境、手冊 6.2 / 9.2、`docs/test_report_E2b.md`、截圖 `docs/screenshots/e2b/`)
- [x] E3 U16 功能塊實例陣列(2026-12-10 完成;`ARRAY[1..4] OF FB_Axis`、`ARRAY OF TON`):E3a 虛擬 PLC / 檢查器 / 外部名稱 `axis[2].busy`(強制、情境、I/O 面板);
  E3b 匯出(PLCopen、SCL 多重背景陣列、L5X AOI/計時器陣列、GX/Sysmac,不支援的明確說明)
  - [x] E3a 虛擬 PLC / 檢查器 / 外部名稱 / U12(2026-12-10;`FBArray`:每個元素獨立實例(列優先),一維/多維、運算式索引、自訂 FB 內與 VAR_GLOBAL 實例陣列、先寫輸入再無參數呼叫、暖啟動逐元素保留 FB 內 RETAIN,實例陣列初值明確拒絕;外部名稱 `ax[2].busy`、`t[0].ET` 可讀值 / 情境 expect・observe・不變式 / 強制 FB 輸入(`ax[3].MoveTime=T#3s`,情境 set、CLI `--set`、批次事件);**快照 / I/O 面板 / 波形自動列出實例陣列每個元素的純量輸出**(燈號、不可強制,每個陣列前 64 個元素;單一實例維持原行為,既有程式欄位不變);檢查器:常數索引範圍、索引個數 / 型別、`ax(...)` 未加索引、成員不存在、**讀寫成員卻從未呼叫的 FB 實例 warning**(單一實例也適用,全域 / 外部不檢查);U12 支援實例陣列(FOR 迴圈逐一呼叫不算分支);matiec(IEC 第 2 版)**不支援** FB 實例陣列(原計畫寫「支援」有誤)→ 交叉驗證以手動展開版比對 +2 支一致(共 84 支);順手修既有缺陷:標準 FB 寫入不存在的成員 `t.FOO := 1` 靜默新增欄位、讀不存在的成員丟 KeyError、執行期錯誤印出 Python tuple、Web 批次事件不能寫陣列元素 `2:x[1]=true`;範例 `examples/fb_array_axes.st`(四軸定位)+ 情境 7 步;誤報稽核:既有 91 支程式 + 203 支真實 LLM 輸出 0 次;`tests/test_e3a.py` 25 項、`tests/ui_e3a.js` 15 項(CI 已加入)、單元 965 項(matiec 已建置,0 略過)、UI E2E 26 套 458/458、題庫 30/30、範例 25 支 + 5 情境、手冊 6.3、`docs/test_report_E3a.md`、截圖 `docs/screenshots/e3a/`)
  - [x] E3b 匯出(2026-12-10;**SCL**:TIA 的 OB 沒有 Static 區 / Input・Output 參數,原本把 PROGRAM 的 VAR、VAR_INPUT/OUTPUT 與 FB 實例直接放進 OB(既有缺陷,TIA 不會接受)→ 有靜態變數或 FB 實例的 PROGRAM `P` 改為 `FUNCTION_BLOCK "P_FB"` + 背景 DB `DATA_BLOCK "P_DB"` + `ORGANIZATION_BLOCK "P"`(本體只有 `"P_DB"();`),實例陣列成為 FB Static 區的多重背景陣列(`ax : ARRAY[1..4] OF "FB_Axis"`,呼叫寫法不變),只有 VAR_TEMP / CONSTANT / AT 變數的 PROGRAM 維持 OB;PROGRAM 的 VAR_IN_OUT、`P_FB`/`P_DB` 名稱衝突明確報錯;宣告中 `TON/TOF/TP/LTON…/CTU/CTD/CTUD` → `TON_TIME/TOF_TIME/TP_TIME/TON_LTIME…/CTU_INT/CTD_INT/CTUD_INT`(單一實例與陣列,型別化變體不動);**PLCopen** `<array><baseType><derived name="FB_Axis"/>`(一維 / 多維、TON / CTU,TC6 XSD 通過);**L5X** 自訂 FB 實例陣列 → AOI 標籤陣列(`ax[i](Go := x, Done => d)` → `ax[i].Go := x;` / `FB_Cnt(ax[i]);` / `d := ax[i].Done;`,運算式索引、AOI 內的實例陣列;下界非 0、未加索引、對單一實例加索引明確報錯),標準 FB 陣列明確拒絕並說明 `FBD_TIMER` 陣列 + `TONR(t[i])` 改寫(原本輸出呼叫寫法 Logix 不接受的 TIMER 陣列);**GX Works3 / Sysmac** 標準 FB 陣列明確拒絕(寫法未經實機確認,原本原樣輸出);方言提示:S7 / Rockwell / Mitsubishi / Omron 在實例陣列宣告行說明轉換;一致性:SCL FB 本體與原 PROGRAM 本體逐字相同、L5X AOI 改寫轉回 IEC 後在虛擬 PLC 上逐週期一致;稽核:既有 67 支程式 PLCopen / GX / Sysmac 輸出與 main 完全相同、L5X 只有 2 支實例陣列程式改變、SCL 65 支改為 FB + DB + OB(OB 內 0 個 VAR 區段);「展開成獨立實例」給 IEC 第 2 版平台 → 評估後放 v1.1 backlog;UI 匯出預覽上限 80 → 400 行(OB 在檔尾原本看不到);順手修既有缺陷:GX 方言把 `tDeb`、`cAdd` 等名稱誤判為 MELSEC 裝置(T/C/D/M 是 10 進位編號);實機驗證清單 +3 項(HV-S10 P1、HV-R11、HV-C9,共 52 項)、HV-S1–S4 / S9 步驟同步新結構、探測程式 `examples/hw_validation/e3b_fb_array0.st`;`tests/test_e3b.py` 18 項、`tests/ui_e3b.js` 14 項(CI 已加入)、單元 983 項(matiec 已建置,0 略過)、UI E2E 27 套(結果見報告)、題庫 30/30、範例 25 支 + 5 情境、matiec 交叉驗證 84 支、手冊 6.3 / 9.1 / 9.2、`docs/test_report_E3b.md`、截圖 `docs/screenshots/e3b/`)
- [x] E4 U14 CASE 狀態覆蓋率:`plc-st test` 與 UI 測試頁列出未涵蓋的 CASE 標籤(含列舉名稱、ELSE、巢狀 CASE、FB 內的 CASE),可選 `--require-coverage`(2026-12-10;新增 `plc_st/coverage.py`:`VirtualPLC.coverage` 預設關閉,情境測試時記錄每個 CASE 命中的**分支與標籤**(判斷順序不變,30 題參考解 + 範例逐週期快照與關閉時完全相同);靜態列出程式 / FUNCTION_BLOCK / FUNCTION 內所有 CASE(含巢狀、迴圈內、從未執行到的分支裡的 CASE);每個標籤一項(`10, 20:` 兩項、範圍一項)+ 有寫的 ELSE 一項;列舉標籤一律顯示 `型別#成員`;**FB 內的 CASE 合併所有實例**(含實例陣列每個元素,未呼叫的 FB 全部未覆蓋);沒有 ELSE 時記下不屬於任何標籤的選擇子值(列舉顯示名稱 / 「不是成員」);覆蓋率跨 `restart` 累計;parser CASE 節點新增 ELSE 所在行;`run_scenario_full` → `{steps, coverage}`(`run_scenario_detail` / `run_scenario` 格式不變);**CLI** `plc-st test` 印 `CASE 覆蓋率 5/7 個標籤(71.4%)` 與 `⚠ 未覆蓋狀態:clamp_resume 第 46 行 CASE st:E_Clamp#RESUME, E_Clamp#ALARM`(沒有 CASE 時輸出不變)、`--require-coverage [PCT]`(未達門檻 exit 1)、`--json`;**Web** `/api/test` 回傳 `coverage`,「測試」頁覆蓋率卡片(每個標籤 ✔ / ⚠ 晶片,點擊跳到分支行;狀態列 `✔ 情境 PASS 6/6 · CASE 71.4%` PASS 未滿 100% 為警告色);範例 `examples/clamp_resume.st`(夾持移載站,列舉 7 狀態 + RETAIN,斷電再上電先進 RESUME)+ `clamp_resume.happy.json`(正常流程 6/6 PASS 但 5/7 = U14 實測情形)+ `clamp_resume.scenario.json`(15 步含 warm restart / 逾時 / 急停 → 7/7);稽核:30 題題庫有 CASE 的 10 題與 `enum_station` 情境皆已 100%(不需補步驟,測試固定);`tests/test_e4.py` 24 項、`tests/ui_e4.js` 18 項(CI 已加入)、單元 1007 項(matiec 已建置,0 略過)、UI E2E 28 套 490/490、題庫 30/30、範例 26 支 + 6 情境、手冊 8.4、README、`docs/test_report_E4.md`、截圖 `docs/screenshots/e4/`)
- [x] E5 = D2c:U4 依 Profile 把方言禁忌注入 prompt(含 S7-1200)+ U3a 時間軸每輪與總計 tokens/費用(2026-12-10;**U4** `dialect.prompt_rules()` / `platform_prompt()` 由檢查器與匯出器同一份方言知識產生英文平台規則(型別取自 `profiles.py` 型別表、保留字 `_RESERVED`、MELSEC 裝置名稱 `_DEVICE`、Logix 對應 `_LOGIX_EQUIV`、列舉匯出、S7 的 PROGRAM → FB + DB + OB 限制(PROGRAM 不可 VAR_IN_OUT、`P_FB`/`P_DB` 名稱)、`TON` → `TON_TIME`、寫 IEC ST 而非 TIA SCL、L5X 陣列下界 0 / 無自訂 FUNCTION、GX/Sysmac 無自訂 FB 與 FB 實例陣列;Rockwell 時間改 DINT 毫秒(虛擬 PLC 行為與 `T#` 相同)、手寫 one-shot 取代 `R_TRIG`、布林自保持取代 `RS`),只要求避開會出警告 / 讓匯出中止的寫法、不要求廠牌專屬指令;所有 Profile 加可攜性規則(`END_IF;` 分號、不用關鍵字當變數名);`SYSTEM_PROMPT` 的 `Target vendor` 改為 `{portability}` + `{platform}`(平台規則優先於一般規則,修正輪同一份);規則條數 s7-1200 8 / s7-1500 7 / rockwell 9 / mitsubishi 5 / omron 5 / iec 0;Web 時間軸「rockwell 平台規則 9 條」徽章(滑過看全文);**規則為真**的離線測試:Never declare 清單 = 型別表差集且逐一被 check 報錯、保留字與 MELSEC 範例逐一出警告、S7 / L5X / GX / Sysmac 匯出中止條件逐一驗證、依 Rockwell 規則改寫後方言警告 6 類 → 只剩 IEC TON 1 項且 L5X 匯出成功;**離線基準** `tools/dialect_stats.py`:2026-12-06 真實 LLM 輸出 83 支(注入前、iec prompt)iec 413 項方言警告中 395 項是 `END_IF` 沒有分號,rockwell 792 項 + 96 型別 error(`T#` 152、`R_TRIG` 96…);`eval --profile` + 報告「方言警告」一節(有金鑰時比較注入前後);**U3a** `llm_eval._Usage` 移到 `llm.UsageMeter`(評測與 Web 共用)+ `usage_of()`,順手修既有缺陷:Gemini 2.5 思考 token(`thoughtsTokenCount`)沒算進輸出、評測費用低估;服務未回報用量時標示「未回報」而非 0;Web 每輪 / 總計 usage,**失敗(截斷 / API 錯誤)時也回報已消耗的 token**;UI 設定頁輸入 / 輸出單價(USD / 百萬 tokens,不內建價格、會記住),時間軸每輪與總計 tokens · 估算費用,改單價即時重算;CLI `generate` 印 `info: tokens 輸入 3,000 / 輸出 300(2 次呼叫) · 估算 $0.0135`(`--price IN,OUT`);`tests/test_e5.py` 40 項、`tests/ui_e5.js` 16 項(本機假 OpenAI 端點,CI 已加入)、單元 1047 項(matiec 已建置,0 略過)、UI E2E 29 套 506/506、題庫 30/30、手冊 4 / 5.1 / 5.2 / 12 / 13.2、README、`docs/test_report_E5.md`、截圖 `docs/screenshots/e5/`;**本次環境三個金鑰都沒有設定,真實 LLM 前後對照未執行**(不以 mock 代替,指令見手冊 13.2))
- [x] E6 U18 長時程模擬:無輸入事件區間的計時器快轉(或「快轉到 t」)、UI 批次上限放寬,7200 s 等級情境要能在數秒內跑完且結果與逐週期一致(2026-12-11;**快轉原理**:`VirtualPLC.ff_begin()` 記下完整狀態 → 真正執行 1 個掃描週期 → `ff_end()` 比對,除了計時器(TON/TOF/TP 與 LTON 等子類別,含 FB 內、實例陣列)經過時間以外狀態完全相同、且這個週期沒有讀取前進中計時器的 ET(程式 `t.ET`、`ET =>`、不變式、observe)→ 直接跳到下一個計時器到期前(`k = min((PT − el − 1) // 每週期增量)`),CASE 覆蓋率命中次數同步乘上;狀態完全靜止時跳過全部;程式改寫 ET、浮點時間、計時器倒退一律不快轉;跳太短(閃爍燈)時暫緩探測,最差比逐週期慢約 10%;**情境預設快轉**(`"fast_forward": false` 關閉),結果新增 `fast_forward` 統計;**CLI** `plc-st test` ≥ 1 萬週期時印 `模擬 4 h 5 min 1 s(147,011 個掃描週期;快轉跳過 146,987 個 = 99.98%)· 耗時 0.00 s`(短情境輸出不變)、`--no-fast`;**Web** `/api/run` `long: true` 長時程批次(上限 1,000 萬週期、只回傳變化點、2 萬列 / 30 秒保護),`/api/test` 回傳 `fast_forward`;**UI** 批次「時間長度」(`4h`/`7200s`/`90min`)、「長時程模式」(超過 5,000 週期自動勾選)、事件可寫時間 `40min:x=true`、波形快轉區間虛線 + 第二列經過時間 `+2h`、游標顯示時間、情境頁「⏩ 長時程」摘要;範例 `examples/soak_oven.st`(熱處理爐保溫 2 h)+ 情境 12 步約 4 h;**效能**:soak_oven 147,011 週期 0.006 s vs 逐週期 5.09 s、10 ms 掃描 147 萬週期 0.004 s vs 50 s,結果完全相同;**等價性**:30 題 + 7 個範例情境原長度與拉長 20 倍逐步結果 / 覆蓋率相同、隨機輸入每段完整內部狀態相同(開發時擴大版 68 支 × 100 段 0 不一致)、Web 長時程變化點與逐週期批次 168 次一致、讀取 ET / 不變式 / observe / 執行期錯誤週期相同;`tests/test_e6.py` 22 項、`tests/ui_e6.js` 19 項(CI 已加入)、單元 1069 項(matiec 已建置,0 略過)、UI E2E 30 套 525/525、題庫 30/30、範例 27 支 + 7 情境、手冊 7.3 / 15.2、README、`docs/test_report_E6.md`、截圖 `docs/screenshots/e6/`;互動模擬維持逐週期)
- [x] E7 U19 設備回授模型:情境 / 模擬中的延遲回授規則(例:`Q_BrakeRelease` ON 0.5 s 後令 `I_BrakeReleased := TRUE`),JSON 格式、UI 編輯、手冊(2026-12-11;新增 `plc_st/feedback.py`:情境頂層 `"feedback": [{"name", "when", "target", "delay", "off_delay"}]`,`when` 為 ST 布林運算式(可讀輸出 / 輸入 / FB 成員 / 其他規則的目標,`Q_MotorDown OR (I_AtBottom AND NOT Q_MotorUp)` 描述「到位後保持」的極限開關),延遲可寫毫秒、`500ms`/`2s`/`1.5min`/`T#1s500ms`,`value`/`off_value`(類比目標)、`initial`(省略 = 初始穩態)、`enabled`;**語意**:每個掃描週期結束後(不變式 / observe / 波形取樣之後)求值,到期的規則同時寫入、下一週期讀到,短於延遲的脈衝重新計時;步驟 `"feedback": {"名稱": false}` 停用(目標保持、可 set)/ `true` 重新啟用(以目前值為起點),**啟用中規則的目標被 set 明確報錯**;斷電重啟後寫回回授值;13 種設定錯誤明確訊息(未知 / 輸出 / 重複目標、條件語法 / 非 BOOL、延遲格式、拼錯欄位…);**E6 快轉相容**:規則在探測週期內求值(讀取計時中 ET 不快轉),`quiet()` = 下一個回授到期前可跳過的週期數,到期週期照常執行;**CLI** `plc-st test` 印 `設備回授 4 條規則 · 觸發 31 次(…)`(沒有規則時輸出不變)、`plc-st run --feedback`;**Web** `/api/run`(一般 / 長時程)、`/api/sim/start` 接受 `feedback`,回傳 `driven`,強制被驅動輸入 400;**UI**「測試」頁表格模式「🔌 設備回授規則」編輯表(與 JSON 同步、格式紅框、觸發次數欄、步驟 🔌停 / 🔌啟 標記)、結果「🔌 設備回授 … 觸發 n 次」;「模擬」頁「套用設備回授規則」(互動模擬與批次共用測試頁規則,I/O 面板被驅動輸入標「回授」並停用開關);範例 `examples/brake_lift.st`(升降夾取站:煞車 / 上下極限 / 夾爪回授、看門狗逾時、警報保持夾緊、復歸回原點)+ 情境 15 步約 2 h(3 種故障注入、急停、待機 2 h,CASE 8/8);**等價性**:brake_lift 快轉 0.02 s vs 逐週期 5.02 s 完全相同、soak_oven 加回授規則相同、題庫 22 題 × 2 組隨機回授規則 44 次執行相同(開發時擴大版 198 次執行、300 萬週期 0 不一致)、Web 長時程變化點 = 逐週期批次變化列;5 個故意改錯的變異全被抓到;`tests/test_e7.py` 33 項、`tests/ui_e7.js` 22 項(CI 已加入)、單元 1102 項(matiec 已建置,0 略過)、UI E2E 31 套 547/547、題庫 30/30、範例 28 支 + 8 情境、手冊 7.1 / 8.5 / 15.2、README、`docs/test_report_E7.md`、截圖 `docs/screenshots/e7/`)
- [x] E8 U17 多 POU 工作區(2026-12-12 完成):E8a 後端(prompt 允許 FB + PROGRAM、先逐一產生並驗證 FB 再組裝主程式);E8b UI POU 分頁
  - [x] E8a 後端(2026-12-12;**parser** END_PROGRAM 之後可再定義 FUNCTION_BLOCK / FUNCTION / TYPE / VAR_GLOBAL(原本 `expected eof`,語意與寫在前面相同),兩個 PROGRAM 明確報錯;新增 `plc_st/workspace.py`:`split`(依頂層關鍵字切 POU,接回 = 原文)、`normalize`(穩定相依排序,順序已正確時**原文不變**)、`merge`(多檔合併,版面 TYPE → VAR_GLOBAL → FB / FUNCTION → PROGRAM,重複定義 / 多個 PROGRAM / POU 外敘述明確報錯)、`interface`(標頭 + VAR_INPUT / OUTPUT / IN_OUT 原文,不含內部變數與本體)、`harness`(FB / FUNCTION 單元測試外殼 `PROGRAM Test_<FB>`,FB 參數同名成為程式 I/O,FB 行號不變)、`generate_pou` / `generate_workspace`(逐一產生 → check + 選用單元 / 整合情境 → error 回饋修正;已驗證 POU 只以介面提供;**LLM 重寫已驗證 FB → 保留已驗證版本**並警告;缺目標 POU 回饋修正;任何一個驗證失敗就停止);**prompt** `SYSTEM_PROMPT` 輸出規則改為 `{output}`:單一程式產生允許在 PROGRAM 前定義 FB / FUNCTION,工作區為單一 POU 規則(FB 不用點位表位址、點位表只給 PROGRAM);`extract_st` 無程式碼區塊時保留 PROGRAM 前後的 FB、**FB 與 PROGRAM 分成多個程式碼區塊時合併**;單一程式只回答 FB 沒有 PROGRAM → error 回饋;mock 支援單一 FB / FUNCTION;**匯出**前 `normalize`(PROGRAM 在前的原始碼 SCL 也是 FB 在前,既有程式匯出不變);**CLI** `plc-st workspace ws.json`(每個 POU 一行結果、`--json` / `--out-dir` / `--index` / `--price`,失敗中止 exit 1)、`plc-st test --pou FB`、`plc-st merge`;**Web API** `/api/generate`(含串流)加 `pou_kind` / `pou_name` / `verified`、`/api/workspace/generate`、`/api/workspace/merge`(含介面)、`/api/test` 加 `pou`;範例 `examples/workspace/`(儲槽轉送站:TYPE + 電動閥 FB 單元情境 8 步 + 主程式整合情境 6 步含 4 條設備回授規則,CASE 4/4;`tank_ws.json` 全部給檔案、`tank_llm.json` LLM 版),`tools/ci_examples.py` 加入工作區驗證;誤報稽核:既有 28 支範例 + 探測程式 + 30 題參考解 normalize 原文不變;`tests/test_e8a.py` 37 項、單元 1139 項(本機未建置 matiec,6 項略過,CI differential 會跑)、UI E2E 31 套 547/547(本次無介面變更)、題庫 30/30、手冊 5.3 / 12、README、`docs/test_report_E8a.md`;本次環境無 LLM 金鑰,真實 LLM 工作區產生未執行)
  - [x] E8b UI POU 分頁(2026-12-12;「產生」頁「單一程式 / 多 POU 工作區」切換;**POU 分頁列**(種類縮寫、名稱、狀態 ○ 未驗證 / ⟳ / ✔ / ✘,←/→ 鍵切換)、新增(TYPE 放最前、FB / FUNCTION 插在 PROGRAM 前、PROGRAM 只能一個且固定最後)、改種類 / 改名(識別字、不分大小寫不可重複,即時提示)/ 上下移 / 刪除;每個分頁:來源「由 LLM 依需求產生 / 使用既有程式碼(只驗證)」、需求、程式碼(LLM 每輪結果即時顯示在分頁、不改編輯器;手動修改自動改為既有程式碼)、單元 / 整合情境 JSON(步數 / 回授徽章、FB 參數晶片、從「測試」頁複製)、「產生此 POU / 驗證此 POU」(前面須已驗證)、結果列與可點行號的問題清單;**逐一產生 / 驗證**:計畫檢查(名稱 / 重複 / PROGRAM 最後 / 需求或程式碼 / 情境 JSON)→ 依序處理**未驗證**的 POU(既有程式碼 → 新增 `POST /api/workspace/verify`;需求 → `/api/generate/stream` 帶 `pou_kind` / `pou_name` / `verified`,點位表只給 PROGRAM),任何一個未通過就停在該分頁、後面不處理,停止鈕保留已驗證 POU,全部通過自動合併;時間軸 `POU 2/3 · FUNCTION_BLOCK FB_Valve` 徽章、每個 POU 自己的時間軸、「套用」放回 POU 分頁;**合併 → 編輯器**(`/api/workspace/merge`):POU 起始行晶片跳行、PROGRAM 整合情境放到「測試」頁、合併後變更提示、測試 / 模擬 / 匯出捷徑;變更某個 POU → 它與後面的 POU 重新驗證、變更 Profile 全部重新驗證;記住工作區(取消「記住程式碼草稿」時不存內容);「載入範例(儲槽轉送站)」= `GET /api/workspace/example`,範例 `plc_st/samples/workspace_tank.json` 隨套件安裝(`tools/build_samples.py` 由 examples/workspace 產生、`--check` 與測試確認一致,`tools/check_install.py` 檢查已打包);後端 `workspace.verify_pou`(`generate_workspace` 的既有程式碼改用它,行為不變);開發中 E2E 抓到本次引入的缺陷(`genStream` 行尾註解吃掉同一行的 fetch,LLM 產生失敗)並修正;`tests/test_e8b.py` 10 項、`tests/ui_e8b.js` 34 項(本機假 OpenAI 端點:FB 修正輪、Main 只看到 FB 介面、重寫 FB 被丟掉、停止;CI 已加入)、單元 1149 項(本機未建置 matiec,6 項略過,CI differential 會跑)、UI E2E 32 套 581/581(ui_e2e 波形 3 項改為先把畫布捲進畫面,既有的偶發失敗)、題庫 30/30、範例 28 支 + 8 情境 + 1 工作區、手冊 5.3 改寫為 UI 操作、README、`docs/test_report_E8b.md`、截圖 `docs/screenshots/e8b/`;本次環境無 LLM 金鑰,真實 LLM 工作區產生未執行)
  - [x] E8 審查修正(2026-12-13;使用者指示優先修正 PR #93 的「重新產生功能區塊後下游仍顯示通過」與「關閉記住草稿後舊內容仍留在瀏覽器」,自動審查其餘 5 項一併修正:**#93** 重新產生 / 程式碼被改動時後面的 POU 先失效(失敗、停止也維持),「逐一產生」從第一個未驗證的 POU 起後面全部重跑;取消「記住程式碼草稿」立即清掉已存工作區、載入時不還原;驗證最後一個 POU 時「停止」不再自動合併(`api()` 帶 AbortSignal,合併前再檢查);已刪除 POU / 單一程式模式下按工作區時間軸「套用」只提示、不覆蓋編輯器;**#92** 單元測試外殼與介面帶上介面宣告用到的 `VAR CONSTANT`(`ARRAY[1..N]`);無 POU 標頭的回答回報缺少目標 POU(原本 0 輪「通過」);POU 相依排除區域變數 / STRUCT 欄位 / 成員 / 具名參數(區域變數 `main` 與 PROGRAM `Main` 同名的假循環使 SCL 匯出順序錯誤);驗證被停止時 POU 時間軸標示「已停止」;`tests/test_e8_review.py` 12 項(修正前 10 項失敗)、`tests/ui_e8b.js` 34 → 41 項(新增 7 項修正前全部失敗)、單元 1161 項、UI E2E 32 套 588/588、題庫 30/30、`docs/test_report_E8b.md` 文末、手冊 5.3、截圖 `docs/screenshots/e8b/08–09`)
- [x] E9 U6 波形訊號篩選/釘選 + U3b「文件」頁一鍵載入範例廠內 SOP(2026-12-13;**U6** 「模擬」頁波形上方**訊號列**(執行過模擬才出現):檢視 `全部 / 輸入 / 輸出 / 釘選`(輸入 = VAR_INPUT / IN_OUT、輸出 = PROGRAM 的 VAR_OUTPUT,實例陣列 FB 成員輸出不算)、名稱搜尋(不分大小寫,空白 / 逗號分隔多個為「或」)、「選擇訊號」晶片(勾選 = 畫、📌 = 釘選,未畫的變淡並說明原因、清單依搜尋篩選、全部勾選 / 全部取消 / 清除釘選);**釘選的依釘選順序畫在最上面、不受檢視與搜尋影響**(左緣色條 + 分隔線),取消勾選已釘選的 = 取消釘選;**點波形左側名稱也能釘選**(拖曳平移不算點擊);`顯示 4 / 20 條 · 釘選 4`、0 條警告與畫布提示;記住 `plcst.wvsig`(名稱小寫,搜尋字不記,「清除記憶」一併重設);只改 `draw()` 的軌道清單 → 互動模擬、一般批次、長時程波形共用,I/O 面板不變;**U3b** 自行撰寫的虛構「範例工廠」文件 `examples/docs/sop/`:SOP-PLC-01 程式撰寫規範(命名、急停 / 安全輸入、計時器在分支外、警報栓鎖、列舉狀態機、4–20 mA,4 段 ST 範例)、SOP-CV-02 二號輸送線啟停(預警 3 s、下游先啟動 2 s、上游先停 3 s、急停 / 過載 / 堵料 5 s、光電未恢復不可復歸),每節一段落 → 每個片段從標題開始;參考解 `examples/sop_conveyor.st` + 點位表 + **只用點位表 I/O 的 27 步情境**(4 條不變式,CASE 8/8)+ 試用需求(只寫「依 SOP…」不含時間);`tools/build_samples.py` 多目標 → `plc_st/samples/sop_docs.json`(文件、6 個範例查詢、試用內容),`--check` 與測試確認一致、check_install +2 項;**API** `GET /api/rag/sample`(說明,不改索引)/ `POST /api/rag/sample`(加入,同名略過不重複)/ `GET /api/rag/status`(已索引文件清單),add / clear 也回傳清單;**UI**「文件」頁已索引文件清單(範例徽章、從伺服器讀回)、「載入範例廠內 SOP」、6 個範例查詢晶片、檢索結果改顯示**查詢詞最密集的約 240 字**(原本固定前 200 字常看不到命中處)、「試用:依範例 SOP 產生程式」(填入需求 / 點位表 / 情境、勾選 RAG 與情境驗證,改過的內容先確認);**CLI** `plc-st index --sample`;**SOP 內容驗證**:文件內 ST 範例 check 0 錯 0 警告(撰寫時抓到範例漏呼叫 `rtResetPB(...)` 並修正)、7 個違反 SOP 的變異解全被情境抓到、6 個範例查詢 TF-IDF 第一名正確、試用需求的 RAG top 4 涵蓋全部時間與異常規定;順手修既有缺陷:**RAG 加入時 embedding 失敗留下沒有向量的片段**(修正前重現 1 個殘留)→ 失敗回復、空索引留著失敗的 dense embedder → 回到 TF-IDF;`tests/test_e9.py` 17 項、`tests/ui_e9.js` 47 項(CI 已加入)、單元 1178 項(matiec 已建置,0 略過)、UI E2E 33 套 635/635、題庫 30/30、範例 29 支 + 9 情境 + 1 工作區、wheel 安裝檢查 16/16、手冊 7.2 / 7.4 / 10 / 10.1 / 12、README、`docs/test_report_E9.md`、截圖 `docs/screenshots/e9/`;本次環境無 LLM 金鑰,真實 LLM「依 SOP 產生」有 / 無 RAG 對照未執行(指令見報告))
- [x] E10 U7 安全假設檢核卡(抽出 `(* Assumptions: ... *)` 等假設註解,逐項勾選後才建議匯出)(2026-12-13;新增 `plc_st/assumptions.py`:與 lexer 同規則找註解(字串內不算、語法錯誤也能抽),認得 `(* ASSUMPTIONS: - … *)` 固定格式(項目符號各一項、縮排較深的下一行接續)、單行 `(* Assumption: … *)` / `// ASSUME …`(動詞句保留整句)、中文 `假設:` / `現場假設:`(須接冒號或單獨一行,「假設溫度過高則停機」不算)、連續 `//` 與橫幅註解、檔頭說明區塊中的小節(到空白行 / 另一個「標籤:」/ 非項目文字為止);去重、中文續行不插空白、每項附行號;**依程式記住**:`logic` = token(去註解與空白、識別字大寫)雜湊,`key` = 雜湊(logic + 項目文字)→ 只改註解 / 排版保留、改某項文字只清該項、改邏輯全部重新確認、改回原程式勾選回來(`plcst.asm`,最多 500 筆);**system prompt** 原「需求不明確時用註解說明假設」改為檔頭固定格式 `(* ASSUMPTIONS: - <assumption> *)`(NO/NC、急停迴路、感測器極性、換相死區、回授、類比範圍,只記錄不改邏輯;所有 Profile 與工作區);mock 依自身邏輯列 3 項(初稿 / 修正輪相同);`extract_st` 無程式碼區塊時保留 PROGRAM 前的假設區塊;**匯出**:開發時發現 PLCopen / SCL / L5X / GX Works3 / Sysmac 都不保留檔頭註解(前四者連宣告區也不保留)→ 把這些位置上的假設整理成 `(* ASSUMPTIONS (… confirm on site before commissioning): … *)` 放在 PROGRAM 本體開頭,每種格式每項恰好一次,沒有假設的程式原文不變(輸出與修改前相同);**API** `POST /api/assumptions`;**UI**「產生」頁(產生完成 / 合併後,或程式中有假設時)與「匯出」頁匯出卡片上方的「⚠️ 現場電氣 / 接線假設確認」卡(勾選、第 N 行跳行、n / 總數徽章、全部確認變綠、清除勾選,兩處同步),未全部確認時每張可匯出卡片提示、下載照常並以警告提醒(不阻擋),沒有假設時「未列出」+ 寫法提示,清除介面記憶一併清除;**CLI** `plc-st assumptions [--json]`、`plc-st export` 有假設時 stderr 提醒;範例 `examples/sop_conveyor.st` 檔頭「現場假設」小節 6 項;**真實輸出稽核(不需金鑰)**:Claude 12 支 12 支都寫了 Assumptions 區塊(34 項)、gpt-5-mini / gpt-4.1-mini 203 段中 81 段(39.9%,舊 prompt)166 項 / 不重複 94 項逐一核對 0 誤判(稽核時抓到並修正獨立 `(* *)` 註解被當續行),範例 44 支 + 30 題參考解只有 sop_conveyor 6 項;`tests/test_e10.py` 31 項、`tests/ui_e10.js` 32 項(CI 已加入)、單元 1209 項(matiec 已建置,0 略過)、UI E2E 34 套 667/667、題庫 30/30、範例 29 支 + 9 情境 + 1 工作區、手冊 5 / 9.4 / 12、README、`docs/test_report_E10.md`、截圖 `docs/screenshots/e10/`;本次環境無 LLM 金鑰,新固定格式的真實遵循率未驗證)
- [x] E11 S7-1200 機型與模組(2026-12-14–16 完成):H1 硬體型錄 → H2 機架組態與位址配置、點位表交叉檢查 → H0 Blender 模型庫 → H3 UI 機架視圖(2 次)→ H4 類比模組 → H5 匯出整合 → H6 E2E/手冊
  (細節見「📌 實體 PLC 機型與模組」;H1 開始前若使用者仍未提供型號,先用原型的 CPU 1214C DC/DC/DC + SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4,另加 SM 1232 AQ)
  - [x] H1 硬體型錄(2026-12-14;資料 `plc_st/hardware/s7_1200.json`(套件資料)+ 模組 `plc_st/hwcatalog.py`:數字摘自 Siemens S7-1200 系統手冊 03/2014(A5E02486680-AG,下載後逐表核對,每筆附表號),**全部待實機**;**CPU 13 種**(1211C / 1212C / 1214C / 1215C × DC/DC/DC、AC/DC/RLY、DC/DC/RLY + 1217C DC/DC/DC:訂貨號、內建 DI / DQ / AI / AQ、最多 SM 0 / 2 / 8、SB 1、CM 3、5 V 匯流排 750 / 1000 / 1600 mA、24 V 感測器電源、尺寸)、**擴充模組 SM 18 種**(SM 1221 / 1222 / 1223 數位 12 種、SM 1231 AI4 / AI8 / AI4 HF、SM 1232 AQ2 / AQ4、SM 1234 AI4/AQ2)、**訊號板 SB 9 種**;**預設位址表**(CPU 0 / 64、SB 4 / 80、插槽 n 數位 4n / 類比 64 + 16n):CPU、SB、插槽 2 數位為**手冊**(第 109 頁裝置總覽、表 9-57),插槽 3–9 與類比模組為**推定**(手冊與網路搜尋都找不到官方數字);**類比值表示**輸入 7 / 輸出 3 種量程(額定 ±27648 / 0–27648、上衝 32511、下衝 -32512 / -4864、上溢 / 下溢、4–20 mA 斷線門檻 -4864、輸出 4–20 mA 下衝 -6912 = 0 mA);`validate()` 每次載入都跑(欄位、profile、訂貨號格式 / 唯一 / 系列 / 版本碼、名稱與代號點數 = io、佔用 ≤ 預留、位址不重疊且在程序映像區內、上衝 / 下衝工程值 = 線性換算…),有問題 `load()` 丟 STError;`find()`(代號 / 名稱 / 訂貨號、不分大小寫與空白、Relay = RLY、舊訂貨號、唯一部分比對、不明確時列出候選)、`default_io()`(TIA 寫法 `%IW112`–`%IW118`)、`cpu_slots()`、`scale()`;**CLI** `plc-st hw list [--type] [--json]`、`plc-st hw show 型號 [--slot N] [--json]`;`docs/hardware_catalog.md` 由 `tools/build_hw_doc.py` 產生(`--check`);實機驗證清單 +1 項 **HV-S11**(TIA 裝置總覽對照點數與預設位址,共 53 項),`tools/hw_pack.py` 也執行清單中的 `plc-st hw`(106 檔);打包 `hardware/*.json`、wheel 安裝檢查 +2(18/18);開發中全套測試抓到子套件違反打包慣例(test_d1)→ 改為模組;`tests/test_e11_h1.py` 30 項(19 種改壞的型錄全被抓到、每個 CPU × SB × 插槽 × 模組的最壞情況不重疊、手冊數字逐項對照)、單元 1239 項(本機未建置 matiec,6 項略過)、題庫 30/30、範例 29 支 + 9 情境 + 1 工作區、README、手冊 12、`docs/test_report_E11_H1.md`、截圖 `docs/screenshots/e11_h1/`(CLI 畫面;本次無 Web UI 變更))
  - [x] H2 機架組態與位址配置、點位表交叉檢查(2026-12-14;新增 `plc_st/rack.py`:組態 JSON(`examples/rack/s7_1200_demo.json`,CPU + 訊號板 + 插槽 2–9,型號同 `hw show` 寫法,可逐模組 `{"model", "start": {"AI": "%IW96"}}` 覆蓋起始位址)→ `build()`:結構錯誤丟 STError(未知欄位、缺 / 錯 CPU…),其餘收進 `rack.issues`(插槽不存在 / 重複、種類不對、超出 CPU 可接數(1211C 不能接、1212C 只到插槽 3)、起始位址不合法、**覆蓋後位址重疊**、**5 V 匯流排耗電超過 CPU 可供**為錯誤;插槽中間空著為警告(待實機))→ 每個通道的 S7 位元組位址(與 H1 `default_io()` 一致,144 種 SM × 插槽逐一比對)→ `check_points()` 交叉檢查 10 種問題(不在模組上、通道不存在、位元接到類比通道、數值型別接數位模組(`WORD` / `BYTE` 整組讀取不警告)、類比通道對不齊 / 宣告為 `WORD`、型別與位址大小、兩個點位同一通道、整組讀取部分不在模組上、數位輸入 / 輸出點數超過通道數),英文給 checker、中文給點位表;`%M` 不檢查;`addressing="iec"`;陣列逐元素展開、同類問題合併;`assign()` 把沒有位址的 BOOL 輸入 / 輸出依序配置到空的 DI / DQ 通道(INT 等數值點位不自動配置:題庫裡多半是計數 / 設定值);**整合**:`check(src, profile, rack=)` 的 `hw:` 警告(profile 不符、組態錯誤摘要)、`preview_tags(text, rack=)` 每列 `hw`(沒有機架時輸出不變)、CLI `plc-st hw check rack.json [--tags] [--addressing] [--json] [--strict]`、`plc-st hw assign rack.json --tags … [-o]`、`plc-st check --rack`、Web API `POST /api/hw/rack`(`/api/check`、`/api/tags/preview` 可帶 `rack`);範例 `examples/rack/`(組態、正確 / 故意寫錯 / 沒有位址的點位表、液位槽程式 `tank_s7_1200.st`),`tools/ci_examples.py` 驗證機架範例,`tools/check_install.py` +1(19/19);開發中全套測試抓到 `test_e10` 誤報稽核(新範例刻意列 3 項 ASSUMPTIONS)→ 更新稽核清單;`tests/test_e11_h2.py` 49 項、單元 1288 項(matiec 未建置,6 項略過)、ui_e2e 130/130、ui_d2b / m39 / m34、題庫 30/30、`docs/test_report_E11_H2.md`、截圖 `docs/screenshots/e11_h2/`(CLI 畫面;本次無 Web UI 變更))
  - [x] H0 Blender 模型庫(2026-12-15;**型錄全部 40 個型號**(CPU 13、SM 18、SB 9;原計畫先做原型 4 個 + SM 1232 AQ2)各自算正視圖;`tools/blender/` 三段式產生器:`s7_1200_models.py` **外觀規格**(純 Python:寬度取型錄 `size_mm`、燈號依 `io` 點數(數位每 8 點一列、SM 類比每通道一顆、CPU 內建類比與類比訊號板沒有通道燈)、狀態燈(CPU `RUN` 綠 / STOP 黃、`ERROR`、`MAINT`、每個 PROFINET 埠 `LINK` + `RX/TX`(1215C / 1217C 兩個埠);SM `DIAG` 綠 / 故障紅;類比通道故障紅)、端子標示依版本與點數(AC 版 `L1 N PE`、繼電器 `1L 2L`…)、CPU 上的訊號板位置;版面檢查(元素在正面 / 中段凸出帶內、互不重疊、文字估算寬度))→ `render_models.py`(bpy 5.3.0、Python 3.13 獨立 venv、無頭 Cycles 32 samples,約 7 分鐘;沿用原型材質 / 門蓋 / 燈窗 / RJ45,**一次一個模組、左右不留白**可直接並排、燈光相對模組中心 → 並排無接縫;**算圖時把 Blender 投影的 LED 外框與規格換算的像素座標比對**,40 個型號誤差 0 px)→ `build_models.py`(WebP 底圖 + **燈號精靈圖**(上半主色、下半替代色、燈以外全透明)+ `index.json`(每顆燈 `kind` + `index` 對應 H2 `rack.channels`、`sb_area`、`spec_hash`)+ 可水平重複的 DIN 導軌圖;`--check` 不需要 Blender / Pillow);輸出 `plc_st/web/hw/s7_1200/`(80 檔約 470 KB,隨套件安裝),Web `GET /hw/<型錄>/<檔名>`(只限 .webp / .json,路徑穿越 / 其他副檔名 404);開發中發現並修正:**原型的 AgX 色調把亮燈洗成粉色**(綠燈中心 (185, 230, 179)、紅 (250, 158, 145)、黃 (235, 213, 168),降低發光強度也一樣,瀏覽器驗證抓到)→ Standard 色調 + 燈材質調整(外殼幾乎不變,綠 (73, 255, 102)、紅 (255, 80, 61))、原型導軌金屬正視時反射出燈的形狀;**燈號位置與使用者檢視過的原型逐顆相同**(68 顆 ≤ 0.5 px,測試抓到類比模組燈列高 0.2 mm 的差異並對齊原型);`tests/test_e11_h0.py` 19 項(9 種改壞的版面全被抓到、spec_hash、H2 示範機架 + SB 66 個通道對得到燈、Web 路由)、`tests/ui_e11_h0.js` 8 項(瀏覽器解碼 79 張 WebP、579 顆燈主色 / 59 顆替代色顏色正確、精靈圖燈以外 0 個不透明像素、拼出示範機架;CI 已加入)、單元 1307 項(matiec 未建置,6 項略過)、`tools/check_install.py` +1、`tools/blender/README.md`、手冊 12、README、`docs/test_report_E11_H0.md`、截圖 `docs/screenshots/e11_h0/`)
  - [x] H3a UI 機架視圖第 1 次:組態 + 機架圖 + 通道綁定(2026-12-15;**後端** `GET /api/hw/catalog`(CPU 13 / SM 18 / SB 9、每個 CPU 可接插槽、寬度與 H0 模型庫一致、液位槽範例 `plc_st/samples/rack_s7_1200.json` 由 `tools/build_samples.py` 從 `examples/rack/` 產生);`rack.py` 通道 `id`(`cpu:DI.3`、`2:AI.0` = 模型庫燈號 kind.index)、組態問題標位置 `places`(位址重疊兩個模組、SB / 插槽錯誤、空插槽;5 V 匯流排屬整個機架)、裝不上的模組 `rejected`;**通道綁定** `bindings()`:位元位址、BYTE / WORD / DWORD 整組讀取數位通道記**位元序號**(S7 big-endian、IEC little-endian,與虛擬 PLC 共用記憶體逐位元比對一致)、類比對齊 16 位元;INT 接數位通道、類比對不齊 / 跨通道、%M 不綁定(開發時截圖看到故意寫錯的 `INT %IW8` 讓 16 顆燈全亮 → 收斂為只綁定位元字串型別,與 H2 規則一致);點位表 + 程式合併兩邊行號、陣列 AT 逐元素;`mismatches()` 點位表 ↔ 程式位址不一致 / 宣告缺 AT;`view()` + `POST /api/hw/rack` 帶 `code` / `profile`(定址依 Profile,不帶時輸出與 H2 相同);**UI**「模擬」頁機架卡片:沒有機架時組態收合 + 「設定機架 / 載入示範機架 / 試用:液位槽範例」;CPU / SB / 插槽 2–9 下拉(CPU 接不了的插槽停用、裝不上的紅框)與組態 JSON 同步(含 `start`,下載 rack.json),記住 `plcst.rack` / `plcst.rkzoom`;**機架圖**(DOM 舞台原圖像素 + 整體縮放):底圖依寬度相接、SB 疊在 sb_area、導軌重複、亮燈 = 精靈圖背景 + 光暈,模組下方標插槽 / 型號 / 位址範圍,空插槽灰框、裝不上的紅框;燈號:已綁定通道綠、同通道兩變數黃框、RUN/STOP 黃(STOP)、組態錯誤 CPU ERROR 與該模組 DIAG 紅;滑鼠 / 觸控提示(通道、位址、模組、變數、點位表 / 程式行號、位元序號)、交叉檢查清單(組態 / 點位表 / 程式 AT / 點位表 ↔ 程式,行號可點)、Profile 提示一鍵切換、通道表(點列閃爍燈號)、縮放(符合寬度最小 40%,手機框內橫捲)、深色主題;`tests/test_e11_h3.py` 23 項、`tests/ui_e11_h3.js` 47 項(CI 已加入)、單元 1330 項(matiec 未建置,6 項略過)、UI E2E 36 套 722/722、題庫 30/30、`tools/check_install.py` +1(9/9)、手冊 7.5 / 12、README、`docs/test_report_E11_H3a.md`、截圖 `docs/screenshots/e11_h3/`)
  - [x] H3b UI 機架視圖第 2 次:燈號跟著互動模擬 / 批次(2026-12-15;**資料流** 互動模擬每個掃描週期、批次 / 長時程的最後一個週期與**波形游標所在週期**都經過 `ioShow()` → `rkLive()`(屬於互動或批次以列所在的波形判斷,開始互動模擬時 `ioShow` 在 `simMode` 之前),燈號只取**程式**宣告的 `AT` 綁定(依名稱對快照欄位、整組讀取取 `bit` 位元,以算術取位元避免 JS 32 位元限制),只在點位表 / 程式沒有 AT / 位址不同 → 灰色虛線外框、提示引用交叉檢查訊息,功能塊內的 AT 變數提示改放 PROGRAM 層;程式 / 掃描週期 / 回授規則改過且沒在執行 → 回到 H3a 綁定顯示並提示重新開始,執行中改程式繼續跟著並提示;**燈號** 亮 = TRUE、已綁定淺灰外框(開發時綠框 16 顆並排看起來像全亮 → 改淺灰,綠色只留給亮燈)、待寫入琥珀閃爍框、設備回授驅動藍框;RUN/STOP 綠 = 執行中 / 批次回放(錄製時為執行狀態)、黃 = 暫停 / 錯誤停止,ERROR 紅 = 組態錯誤或**執行期錯誤**(互動與批次;錯誤屬於目前程式才顯示)、DIAG 不變,圖例隨狀態(虛線 / 藍框 / 閃爍出現時才列);**點數位輸入燈 = I/O 面板開關**(抽出共用 `simSet`:待寫入與 I/O 開關同步、改回目前的值 = 取消待寫入、WORD / BYTE 整組讀取切換該位元、`role=switch` + Tab 聚焦提示 + 空白鍵 / Enter、手機點按 = 切換 + 提示),批次回放 / 回授驅動 / 輸出 / 尚未開始模擬不可點並說明原因;**類比讀值晶片**(模組下方深底亮字,未模擬 = 變數名稱、模擬 = 原始值與待寫入值,CPU 內建類比 / 類比訊號板沒有燈號也看得到,點類比輸入跳到 I/O 面板數值欄)、通道表「模擬值」欄、**狀態列**(執行中 / 暫停 / 批次回放 · 週期 · 時間(長時程以時分)、游標 / 最後一個週期、模擬錯誤訊息);提示隨掃描更新、鍵盤聚焦的燈被捲進畫面時提示改為重新定位;順手修既有缺陷:**多維 AT 陣列綁定名稱 `grid[#0]` 對不到快照 `grid[1,0]`**(燈號永遠沒有模擬值)→ 改列優先索引(修正前新測試 2 項失敗)、可點燈號 class `.sw` 與 I/O 開關全域樣式衝突(未亮的燈變灰底)→ `.rksw`;`tests/test_e11_h3b.py` 7 項、`tests/ui_e11_h3b.js` 52 項(CI 已加入)、單元 1337 項、UI E2E 37 套 774/774、題庫 30/30、範例 29 支 + 9 情境 + 1 工作區 + 1 機架組態、wheel 安裝檢查 9/9(--url)、手冊 7.5、README、`docs/test_report_E11_H3b.md`、截圖 `docs/screenshots/e11_h3b/`)
  - [x] H4 類比模組換算(2026-12-15;新增 `plc_st/analog.py`:依 H1 型錄 `analog_ranges` 換算 **原始值 ⇄ 訊號(mA / V)⇄ 工程值**(`scale` [下限, 上限] 對應額定範圍,同 S7 NORM_X + SCALE_X),狀態 額定 / 上衝 / 下衝 / **上溢 32767 / 下溢 -32768 / 4–20 mA 斷線**(< -4864,表 A-138)、CPU 內建 0–10 V 不支援負值(讀 0)、輸出上溢 / 下溢 = STOP 替代值、4–20 mA 輸出 -6913…-32512 夾到 0 mA、四捨五入遠離 0、量程名稱寬鬆比對(`4–20 mA`、`+-10V`);**機架組態** 每個位置可寫 `"analog": {"AI.0": {"range", "scale", "unit", "note"}}`(字串 = 只寫量程;沒寫 = 型錄第一個量程 = TIA 新增模組時的預設,標「預設」),量程不在模組清單 → 錯誤並用預設、通道不存在 → 錯誤、結構錯誤 → 插槽拒絕、SM 1231 / 1234 同組電壓 / 電流不同 → 警告(表 A-137 selectable in groups of 2);`channels[].analog` 給 UI、`rack.analog_map()` 程式 AT 綁定 → 量程(含陣列元素)、`hw check` 列出類比通道;示範機架 SM 1231 AI.0 / SM 1232 AQ.0 = 4–20 mA → 0…100 %;**情境** 頂層 `analog`(或機架組態:`plc-st test --rack`、`/api/test` 帶 `rack`)→ `set` 可寫 `{"eng"}` / `{"mA"}` / `{"V"}` / `{"raw"}` / `"wire_break"` / `"overflow"` / `"underflow"`(也可寫中文),`expect` 工程值 / 訊號值容差(預設額定 0.5 %)與狀態字串,步驟結果附 `set_raw`、不符時實際值 `13824(12 mA · 50 %)`,沒有量程時明確報錯;**液位槽範例** 加傳送器故障停機(`ai_fault`)與 12 步情境 `examples/rack/tank_s7_1200.scenario.json`(CI 範例也跑 `examples/rack/` 的情境);**UI** 讀值晶片第 3 欄(未模擬 = 量程、模擬 = 工程值 / 訊號值)、斷線 / 上溢 / 下溢 → 晶片紅框、**通道燈紅、模組 DIAG 紅**、圖例說明;提示列出量程、組態備註與換算;通道表「量程」下拉(寫進組態 analog)與模擬值附 mA / 工程值;**類比輸入模擬列**(互動模擬中:滑桿 / 數值輸入工程值 → 原始值寫入,斷線 / 上溢 / 下溢按鈕);情境表格可輸入 `{"eng": 50}`;順手修 H3b 的 RUN 綠燈光暈為黃色(光暈色改為主色 / 替代色兩個變數);實機驗證清單新增 **HV-S12**(54 項);`tests/test_e11_h4.py` 17 項(含 JS 與 Python 換算逐點一致 230+ 例)、`tests/ui_e11_h4.js` 34 項(CI 已加入)、單元 1354 項、UI E2E(CI 26 套)542/542、題庫 30/30、範例 29 支 + 10 情境、手冊 7.5 / 7.6、README、`docs/test_report_E11_H4.md`、截圖 `docs/screenshots/e11_h4/`)
  - [x] H5 匯出整合:位址依機架(2026-12-16;**TIA 標籤表** `export_tags(..., rack=)` / `plc-st tags --format tia --rack rack.json`(指定 `--rack` 時點位表定址預設 s7)/ `POST /api/tags/export` 的 `rack`:沒有位址的 BOOL 輸入 / 輸出直接呼叫 `rack.assign()` 配置到機架空的 DI / DQ 通道(與 `hw assign` 同一段程式)、配置不到的輸入 / 輸出(通道不足、INT 等數值點)改放 **%M** 並說明(數值點列出機架空的 AI / AQ 通道;原本沒有機架時 INT 輸入會被放到 `%IW2` 這種 CPU 沒有的位元組)、類比點註解附 `[插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %]`、全部點位與機架交叉檢查列為 `hw:` 提醒、組態有錯誤時拒絕(同 `hw assign`);**其他格式**(Logix / GX Works3 / Sysmac / CODESYS)沒有型錄 → 內容不變、提醒第一筆說明沒有套用(Logix 另提醒 Alias 槽號依 Studio 5000 I/O 組態);**實機對照表** `plc-st hw sheet rack.json [-o]`(`rack.sheet()`):HV-S11 每個模組的預期位址 + 「實際位址」空欄、HV-S12 每個類比通道的測試點(額定下限 / 中點 / 上限、上衝、上溢、下衝、斷線或下溢、不支援負值的負電壓)與預期原始值 / 輸出,預期值直接由 `analog.Channel` 算出;**實機驗證包** `tools/hw_pack.py` 加 `rack/`(examples/rack/ 全部檔案)、index.md 機架摘要(`format_rack`,含類比量程),清單 HV-S11 / HV-S12 加 `hw sheet` 與兩個 `tags --rack` 指令(`hv_s11_s12_sheet.md`、`hv_s11_tags_rack.xlsx`、`hv_s12_tags_rack.xlsx`,項目數仍 54);**Web** 「產生」頁匯出標籤表有機架時多「位址依機架」勾選(說明依格式改變、匯出後摘要「配置 7 點、類比 3 點附量程、1 點暫放 %M」),「匯出」頁最上方「🧩 位址依機架」提示(`POST /api/export/status` 帶 `rack` / `profile` → `rack.export_summary()`:程式 AT 位址交叉檢查(可點擊跳行)、類比通道量程、Profile 提醒、組態錯誤),「TIA 標籤表(依機架)」一鍵匯出;開發時截圖發現手機上類比清單擠成窄欄 → 600 px 以下單欄,E10 的檢核卡要緊接匯出卡片(E10UI-12)→ 提示放在檢核卡之上;`tests/test_e11_h5.py` 22 項、`tests/ui_e11_h5.js` 22 項(CI 已加入)、單元 1376 項(matiec 未建置,6 項略過)、相關 UI E2E 7 套 211/211、題庫 30/30、範例 29 支 + 10 情境 + 1 工作區 + 1 機架組態、`hw_pack` 117 個檔案 0 失敗、wheel 安裝檢查 23/23(+2)、手冊 9.1 / 9.3 / 12、README、`docs/test_report_E11_H5.md`、截圖 `docs/screenshots/e11_h5/`)
  - [x] H6 E2E + 截圖 + 使用手冊「選擇機型與模組」(2026-12-16;**手冊範例** `examples/rack/mixer_1215c/`(自行撰寫的加熱攪拌槽,**非示範機架** CPU 1215C DC/DC/DC + 訊號板 SB 1231 AI1 + 插槽 2 SM 1223 DI8/DQ8;`rack.json` 類比量程 / 工程值(CPU AI 0–10 V → 0…150 °C、SB 0–20 mA → 0…20 m³/h、CPU AQ 0–20 mA → 0…1500 rpm)、`mixer.csv`、故意寫錯 4 處的 `mixer_mistakes.csv`、`mixer.st`(0 個 hw: / safety: 警告、4 項現場假設)、`mixer.scenario.json` 17 步(工程值 / V / mA / 下溢 / 上溢,量程可由機架取得));補 H 系列沒走過的組合:**訊號板類比**(0–20 mA 沒有斷線、有下溢)、**CPU 內建 AQ**、**SM 1223**、**IEC 定址的點位表 / 程式**(`%IW40` = 位元組 80:綁定、類比量程、情境、TIA 依機架與 S7 寫法逐格相同);**UI E2E** `tests/ui_e11_h6.js` 37 項(CI 已加入):下拉選單建立組態 → Profile 一鍵切換 → 交叉檢查四種錯誤、點行號跳點位表 → 程式綁定 → 通道表改量程、貼上組態 JSON → 互動模擬(CPU / SB 類比輸入模擬列、SM 1223 燈、CPU AQ 讀值、下溢停機)→ 情境 → TIA 依機架 → 匯出頁 → 下載 rack.json 給 `hw sheet` → IEC 定址 → 手機;**手冊第 10 節「選擇機型與模組(S7-1200)」** 10.1–10.5 + 8 張整合截圖(原第 10–15 節順延為 11–16,目錄 / 錨點 / 內文 / README 引用同步;章節指令由測試實際執行);`tools/ci_examples.py`、`tools/hw_pack.py` 支援 `examples/rack/` 子資料夾(驗證包 122 檔);**走查修正**:機架徽章原本只看組態,點位表有交叉檢查警告時仍是綠色 → 附「· ⚠ n」改黃色;寫情境時抓到換算的量化誤差(60 °C → 原始值 11059 → 59.9989 °C)寫進手冊 10.4;`tests/test_e11_h6.py` 21 項、單元 1397 項(matiec 未建置,6 項略過)、UI E2E 相關 10 套 415/415、題庫 30/30、範例 29 支 + 11 情境 + 1 工作區 + 2 機架組態、`hw_pack` 122 檔 0 失敗、wheel 安裝檢查 23/23、README、`docs/test_report_E11_H6.md`、截圖 `docs/screenshots/e11_h6/`)
- [x] E12 大型多軸綜合驗收(2026-12-17 完成):自行撰寫一支匿名的多軸範例(4 軸 FB 實例陣列、列舉狀態、長計時、設備回授、安全 lint 乾淨、CASE 覆蓋率 100%)與情境,
  作為階段 E 新功能的整合測試與手冊範例(不使用使用者原始文件)(預估 2 次:E12a 範例 + 情境 + 整合單元測試、E12b Web UI 完整走查 + 手冊章節)
  - [x] E12a 匿名多軸範例 + 情境 + 整合測試(2026-12-17;`examples/multiaxis/` **四柱同步升降平台**(自行撰寫的匿名設備):`types.st`(`E_AxisState` 9 個狀態、`E_Seq` 5 個)、`fb_axis.st` FUNCTION_BLOCK FB_Axis(鎖銷 + 伺服 + 保持煞車 + 上下極限:解鎖 → 伺服 ON → 放煞車 → 就緒 → 移動,斷電順序相反;每一步等回授,逾時 / 就緒中失去回授 / 上下極限同時 ON → FAULT 記下 FaultAt,回授全 OFF 才能復歸;不用 AT)、`main.st` PROGRAM Lift4(`ax : ARRAY[1..4] OF FB_Axis` 每軸明確接線、FOR 迴圈彙總;順序 IDLE → POWER_UP → TRAVEL → POWER_DOWN、ALARM;保護:急停、軸故障、荷重 4–20 mA 斷線 / 上溢、上電與行程中光柵遮斷、到位時間差 > 2 s 傾斜、上升中超載,超載只能下降,停止鈕在目前位置上鎖;每 2 h 集中給油 5 s、3 s 沒壓力 → 保養燈;RETAIN 上升 / 給油次數;6 項現場假設)、`lift4_ws.json` 多 POU 工作區 → 合併 `lift4.st`(360 行,與工作區輸出逐字相同);**S7-1200 原型機架** `rack.json`(CPU 1214C DC/DC/DC + SM 1221 DI16 + SM 1222 DQ16 + SM 1231 AI4,荷重 4–20 mA → 0…20 t)+ `lift4.csv` 52 點(27 DI / 24 DQ / 1 AI,宣告由 `plc-st tags` 產生):組態 0 問題、交叉檢查 0 問題、綁定 52 / 62 通道;**情境** `fb_axis.unit.json`(FB 單元 14 步、5 條回授、CASE 9/9)、`lift4.scenario.json`(38 步、**21 條設備回授**(每軸鎖銷 / 伺服(急停 STO:條件讀 `I_EStopOk`)/ 煞車 / 上下行程 4 s,第 3 軸 4.5 s,+ 給油壓力)、**8 條逐週期不變式**(上下互斥、四軸方向一致、運轉時煞車放開且鎖銷解除、防超行程、急停 / 光柵 / 警報 / 荷重異常時不運轉、超載不上升)、停用規則注入煞車放不開 / 上極限不動作(傾斜)/ 給油管路堵塞、荷重工程值與斷線、warm 重啟、兩段 2.5 h 待機)→ PASS、**CASE 14/14**;模擬 5 h 1 min(18 萬週期)快轉 **0.48 s**、`--no-fast` 97.5 s 結果完全相同;S7-1200 檢查只有 4 個 `dialect:` 提示、0 個 `safety:` / `hw:`,匯出 PLCopen(XSD)/ SCL(FB + DB + OB、多重背景陣列)/ ST,L5X(陣列下界須 0)/ GX / Sysmac(自訂 FB)明確拒絕;撰寫時抓到 FB 輸出 `Fault` 與列舉成員 `FAULT` 同名(檢查器警告 → 改 `Faulted`);`tools/ci_examples.py` 涵蓋所有範例子資料夾、工作區 POU 片段檔改由工作區驗證(`ws_parts()`),E3a / E3b / E10 範例稽核同步;`tests/test_e12.py` 36 項(**11 種故意寫錯的程式全被情境抓到**、拿掉軸故障步驟覆蓋率 13/14、長時程前段與給油縮短版逐週期 = 快轉、機架 / TIA 標籤表依機架 / Web API)、`tests/ui_e12a.js` 16 項(CI 已加入)、單元 1433 項(matiec 已建置,0 略過)、範例 29 支 + 12 情境 + 2 工作區 + 3 機架組態、題庫 30/30、`docs/test_report_E12a.md`、截圖 `docs/screenshots/e12a/`;本次環境無 LLM 金鑰,LLM 依需求產生多軸工作區未執行)
  - [x] E12b Web UI 完整走查 + 手冊章節(2026-12-17;**範例檔** `plc_st/samples/workspace_lift4.json`(隨套件安裝)由 `tools/build_samples.py` 從 `examples/multiaxis/` 組成(三個 POU 與情境 + `rack.json` + `lift4.csv`,`--check` 與測試確認一致),儲槽轉送站範例加 `id`;**API** `GET /api/workspace/examples`(範例選單)、`GET /api/workspace/example/<id>`(`tank` / `lift4`,未知 id 404 並列出可用 id;不帶 id 仍是儲槽轉送站);`/api/workspace/verify` 情境摘要加 `t_ms` / `fast_forward` / `feedback = {rules, fires}`;**UI**「產生」頁多 POU 工作區「載入範例」改為範例選單(儲槽轉送站 / 四柱同步升降平台(多軸 · 機架))+ 按鈕,範例附點位表與機架組態時一併套用到「產生」頁點位表與「模擬」頁機架卡片(會取代工作區 / 自己的點位表 / 不同機架時先列出確認,取消則全部不變;沒有附的範例不動它們),POU 結果列加「🔌 回授 n 條」(滑過看觸發次數)與長時程「⏩ 模擬 5 h 1 min 49 s」(≥ 1 萬週期,滑過看週期數與快轉);**走查**:載入 → 逐一驗證 0.6 s(FB_Axis 14/14 · CASE 9/9 · 回授 5 條、Lift4 38/38 · CASE 14/14 · 回授 21 條 · ⏩ 5 h)→ 合併 360 行與 `lift4.st` 逐字相同 →「測試」PASS 38/38 · CASE 100% →「模擬」機架已綁定 52 / 62、批次回放 + 釘選波形 →「匯出」SCL 預覽(FB + 背景 DB + OB、多重背景陣列)、現場假設 6 / 6;**手冊第 15 節「綜合演練:大型多軸範例」** 15.1–15.5(原第 15–16 節順延為 16–17,章節指令由測試依序實際執行)、5.3 範例選單與 API、README;`tests/test_e12b.py` 18 項、`tests/ui_e12b.js` 26 項(CI 已加入)、單元 1451 項(matiec 已建置,0 略過)、UI E2E 本機 13 套 518/518、題庫 30/30、範例 29 支 + 12 情境 + 2 工作區 + 3 機架組態、`tools/check_install.py --url` 10/10(+1)、`docs/test_report_E12b.md`、截圖 `docs/screenshots/e12b/`;本次環境無 LLM 金鑰,LLM 需求版多軸工作區(`lift4_llm.json`)未撰寫、未執行)

- [x] E13–E17 規格完整化與從客戶需求開始(U21、U22;2026-12-19 使用者決定併入 v1.0,**F2 之前完成**;每項 ≤2h,依序做)
  - [x] E13 規格資料模型與確定性檢查(後端 + CLI):`plc_st/spec.py` 控制規格 JSON(專案 / 單元、設定值含單位與回差、逾時、啟停順序、互鎖條件(ST 布林運算式)、I/O、
    安全功能與責任 `safety_relay` / `safety_plc` / `plc_backup`、待確認問題 `open_questions`、簽核 `signoff`(誰、何時、規格內容雜湊;規格改變即失效),每個數值記錄來源
    「使用者 / 文件 / TBD」);點位表新增**選用**欄位 `contact`(NO / NC)、`active`(TRUE 代表什麼)、`fail_state`(斷線時讀到的值)、`safety`(none / backup / hardwired),
    舊點位表照常可用、各廠牌標籤表註解帶上極性;`plc-st spec check`:完整度(TBD 欄位、沒有數值的設定、互鎖引用不存在的點位、安全功能沒有責任歸屬、NC 輸入沒寫斷線狀態)
    → 完整度百分比與待補清單;`plc-st check --spec`:程式與規格一致(規格的 I/O 都有宣告、NC 停止鈕的停止條件寫成 `NOT stop` 這類極性檢查、設定值常數一致、
    標成 hardwired 的保護在程式中只能是備援);單元測試、範例規格 1 份(題庫題目改寫)。(2026-12-20 完成;`plc_st/spec.py` 規格 JSON + 來源 user / doc / tbd + 簽核雜湊;`plc-st spec check`(完整度 % 與待補清單,`--strict` / `--json`)、`spec sign`、`spec tags`;`plc-st check --spec [--unit]`:點位宣告 / 型別 / 方向 / 位址、設定值與逾時常數、**停止類輸入極性**(自保持 AND 項、IF 停止分支與狀態機回到初始狀態的 OR 項)、hardwired 輸出被寫入、plc_backup 輸入未讀取、簽核失效;點位表選用欄位 contact / active / fail_state / safety(預覽與 tags 驗證,VAR 宣告與 5 種廠牌標籤表註解帶極性,舊點位表輸出不變);範例 `examples/spec/water_tank.{st,spec.json}`(BM-05 改寫);稽核:題庫 30 題參考解 0 誤報、接點反置 11 個停止輸入抓到 10 個;手冊 3 / 6.4 / 2.1;`tests/test_e13.py` 24 項、`tests/ui_e13.js` 4 項(CI 已加入)、單元 1535 項(matiec 已建置,0 略過)、`docs/test_report_E13.md`、截圖 `docs/screenshots/e13/`;同次排程 gpt-5.4-mini 題庫重跑 7/30、PLCopen 未通過 6 → 0(`docs/eval_report_20261220_openai.md`))
  - [x] E14 規格 → 驗證資產與 prompt:互鎖 → 情境的逐週期不變式、啟停順序 / 逾時 → 情境骨架(`plc-st spec scenario`)、極性與安全責任 → 現場假設檢核卡預先填好
    (不再只靠 LLM 抽取)、規格 → system prompt 的「CONTROL SPECIFICATION(以此為準,不得自行假設數值)」區段(`generate --spec`、工作區的單元規格)、
    匯出檔頭附安全責任清單;以題庫幾題寫成規格,離線驗證規格產生的不變式能抓到參考解的故意寫錯版本。(2026-12-21 完成;`plc_st/spec_assets.py`:互鎖 → 逐週期不變式、`plc-st spec scenario` 情境骨架(初始正常值、順序步驟、逾時、停止輸入觸發 / 復歸、類比斷線,每步 todo)、`spec prompt` CONTROL SPECIFICATION 區段(TBD 不得自行假設)、`spec header` 極性 / 安全責任檔頭(假設檢核卡直接列出);`generate --spec`(規格點位、description 當需求、`check --spec` error 與不變式違反回饋修正、輸出附檔頭)、`test --spec`、`export --spec`(匯出檔附安全責任清單)、工作區頂層 `"spec"` / POU `"unit"`;範例 `examples/spec/fwd_rev.spec.json`(BM-02)、`star_delta.spec.json`(BM-03)、`water_tank.scenario.json`;離線驗證:只用規格不變式(拿掉 expect)→ 參考解 0 違反、6 個故意寫錯版本 6/6 抓到;手冊 6.4 / 2.1;`tests/test_e14.py` 31 項、`tests/ui_e14.js` 6 項(CI 已加入)、`docs/test_report_E14.md`、截圖 `docs/screenshots/e14/`)
  - [x] E15 AI 規格訪談(U22 起點):`plc-st spec draft "客戶需求文字"` → LLM 擬出系統 / 單元拆解、控制系統規劃(單元與功能清單、I/O 估算 → 建議的 S7-1200 機架組態,
    沿用 H 系列型錄與 `hw assign`)與每個單元的規格草稿,**所有數值與極性先標 TBD 並列出待確認問題**(LLM 填了沒有來源的數值 → 檢查器標出並改回 TBD);
    `plc-st spec refine` 帶入人的回答再整理;mock provider 腳本回覆供測試;有金鑰時以範例需求實測三家。(2026-12-22 完成;`plc_st/spec_draft.py`:`spec draft` 需求文字 → LLM 草稿(單元 / 功能 / 點位 kind / 設定值 / 逾時 / 順序 / 互鎖 / 安全功能 / 問題 / `plan.external_inputs` 不在範圍的外部輸入)→ **確定性來源把關**(數值、極性、安全責任要有一字不差的引文且引文寫到該點,否則改回 TBD;互鎖須引用輸出且一律待人確認;自由文字中無來源的數字 → TBD;位址移除)→ 自動待確認問題(帶 target)→ I/O 估算 + 預留 20 % → 建議 S7-1200 機架(1214C + SM 1221/1222/1231/1232,`rack.build` 驗證、`hw assign` 配置位址、同名點位共用);`spec refine` 確定性寫回回答(數值 / 回差 / 分鐘換算 / NC・TRUE=・斷線・hardwired / 安全責任 / 互鎖確認或 expr)+ 選用 LLM 更新(同樣把關)、保留位址與題目、移除簽核;mock provider 示範草稿;範例 `examples/spec/cooling_loop.req.txt`;真實實測 gpt-5.4-mini / gemini-2.5-flash:需求明載的 32 / 28 °C 保留、草稿改回 TBD 9 / 8 項、0 錯誤,refine 後完整度 92.3 % / 98.6 %(Claude 待金鑰);修正題號跳號;手冊 6.5 / 2.1、README;`tests/test_e15.py` 33 項、單元 1593 passed / 6 skipped(matiec 未建置)、`docs/test_report_E15.md`、截圖 `docs/screenshots/e15/`)
  - [x] E16 Web UI「規格」頁籤:需求文字 → AI 草稿 → 待確認問題(逐題回答)→ 規格表格(設定值 / 順序 / 互鎖 / 點位極性 / 安全責任)→ 完整度與待補清單
    → 簽核(姓名、日期、規格雜湊;規格改變後簽核失效)→「用規格產生」(單一程式,或依單元建立多 POU 工作區;不變式與情境骨架送「測試」頁、機架建議送「模擬」頁);UI E2E 與截圖。
    - [x] E16a 後端 API + 「規格」頁籤:需求 → AI 草稿 → 待確認問題 → 完整度 → 簽核(2026-12-23;`/api/spec/examples|draft|refine|check|sign|assets`,`/api/generate` 與 `/api/workspace/generate` 接受 `spec`(+ `unit`,同 CLI `generate --spec`:單元 description、規格點位表、CONTROL SPECIFICATION、互鎖不變式 / 骨架、程式與規格一致、檔頭);`spec_hash` 整數浮點正規化(瀏覽器 JSON 來回簽核不失效);套件 `samples/spec_examples.json`(範例需求 + 3 份範例規格);「規格」頁籤為第一個頁籤、Alt+0(Alt+1~6 不變)、雙頁籤可選:流程列 ①–⑥、範例需求 / 上傳、AI 草稿、範例規格 / 匯入 / 下載 JSON / 清除、規劃摘要(I/O 估算、建議機架、改回 TBD 清單)、待確認問題逐題回答 → 帶入回答再整理(選用 LLM)、完整度進度條與待補清單、規格內容表格(TBD 標示)+ JSON 編輯、簽核(失效紅字、已簽核再整理先確認);瀏覽器記憶還原;手冊 6.5 / 2.1、README;`tests/test_e16.py` 22 項、`tests/ui_e16a.js` 22/22(CI 已加入)、單元 1615 passed / 6 skipped、既有 UI 回歸 7 套全過、`docs/test_report_E16a.md`、截圖 `docs/screenshots/e16a/`)
    - [x] E16b 規格表格直接編輯 + 「用規格產生」(2026-12-23;**規格內容「檢視 / 編輯」**:點位極性 / 設定值 / 逾時 / 順序 / 互鎖 / 安全責任六種表格直接編輯、增刪列,TBD 補好後對應題目自動結案、改名連動(互鎖、安全功能、題目、其他單元同名點位)、單元改名 / 新增 / 刪除 / 合併(衝突全部列出)、復原、點位改變提示重新規劃機架、待補清單點項目跳到欄位、簽核後一編輯立即失效;**用規格產生**:單一程式(需求 / 點位表 / 規格 / 情境骨架一次帶入)、依單元建立多 POU 工作區(每單元一個 FB + 確定性接線主程式,不經 LLM)、情境骨架 → 測試頁(顯示每步「待補」)、點位表 → 產生頁(預覽顯示極性)、建議機架 → 模擬頁、檢查編輯器程式;「產生」頁「使用控制規格」列、工作區 POU 規格單元、規格改變需重新驗證;後端 `plc_st/spec_edit.py`、`plc_st/spec_answers.py`,`/api/spec/edit|workspace`、check `settle`、`/api/workspace/verify|merge` 接受規格,CLI `spec rename-unit|merge-units|replan|workspace`;修正:規格 API 可讀伺服器檔案、回答判讀過於寬鬆(162 種寫法 55 種寫錯 → 有歧義不寫入)、再整理蓋回表格值、LLM 再整理漏項消失、未跳脫欄位、隱私設定未涵蓋規格;`tests/test_e16b.py` 46 項、`tests/ui_e16b.js` 42/42(CI 已加入)、單元 1668 passed、既有 UI 47 套全部重跑、`docs/test_report_E16b.md`、截圖 `docs/screenshots/e16b/`)
  - [x] E17 從客戶需求到 PLC 的完整範例 + 文件(2026-12-23;**範例** `examples/geothermal/`(自行撰寫的匿名設備:汽水分離器、循環水泵一用一備、冷卻水塔、起停順序與控制盤):客戶需求 → `gpt-5.4-mini` 真實草稿(4 單元、37 題、17 項改回 TBD,未修改)→ 37 題回答 → 61 項人工整理(每項附原因)→ 定稿簽核(100 %、15 條互鎖)→ 四個 FB + 自動接線主程式(465 行)→ 單元情境 20 / 44 / 23 / 16 步、整合情境 64 步(8 h 17 min)→ S7-1200 機架 + SCL / 變數表 / PLCopen;`tools/build_geothermal.py --check` 逐檔重現;**Web UI** 範例需求選單、AI 草稿 / 定稿範例規格、工作區範例「小型地熱輔機」(規格 + 機架 + 點位表一起套用);**真實 LLM 對照** `docs/eval_report_20261223_spec.md`(7 題 × 3 次 × 2 模型):無規格 11/42、有規格 12/42(沒有差異)、規格 + 有預期輸出的情境進修正迴圈 20/42;靜態檢查 0 error 的程式 73 % 行為不對;Claude 待金鑰;**修正**:合併檔 `test --spec` 套用全部單元互鎖、晚一個掃描週期的單元間訊號不誤報、單元情境 CASE 覆蓋率只算受測 FB、合併檔頭附規格、回答括號說明、**類比原始值直接和工程值比較 → error**(第一輪 14 次 → 0);改錯 16 種:規格一致 2、規格互鎖 7、單元情境 16、整合情境 15;手冊第 16 節(原 16、17 節順延)、2.1 功能索引、README、實機驗證清單 HV-S14 補安全責任清單;`tests/test_e17.py` 27 項、`tests/ui_e17.js` 15/15(CI 已加入)、單元 1695 passed、既有 UI 48 套全部重跑、`docs/test_report_E17.md`、截圖 `docs/screenshots/e17/`)

### 階段 F v1.0 發布
- [x] F1 手冊(`docs/user_manual.md`)、README 補齊階段 E 所有新功能(含截圖);實機驗證清單補 H 系列與新功能相關項目(預估 2 次:F1a 實機驗證清單 + 驗證包、F1b 手冊稽核 + README 功能表 + 截圖)
  - [x] F1a 實機驗證清單補齊階段 E / H 系列 + 驗證包加入多軸範例(2026-12-18;`docs/hardware_validation_checklist.md` 54 → **58 項**:**HV-S13**(P1,E12 / E8)多軸綜合範例 —— 多 POU 合併的 SCL(多重背景陣列 + 列舉常數 + RETAIN)+ 位址依機架的 PLC 變數表(52 點)+ **不必接回授的 PLCSIM 冒煙測試**(上電警報 → 警報保持 → 復歸 → 上升 → 四軸解除鎖銷 → 2 s 沒有鎖銷回授逾時 → 警報 → 復歸,4 行虛擬 PLC 預期值由 `tests/test_d3.py` 實際執行比對)、**HV-S14**(P2,E10)TIA 匯入後 `(* ASSUMPTIONS … *)` 區塊與中文註解是否保留、**HV-R12**(P3,E10)Studio 5000 MainRoutine 同上、**HV-S15**(P3,E11 H3)機架視圖燈號與實機對照(通道燈、CPU STOP 時的替代值、強制時 MAINT、組態不符 ERROR / DIAG);**1.1 節「不需要實機驗證的功能」**(安全 lint、CASE 覆蓋率、平台規則 prompt、長時程快轉、設備回授、多 POU 工作區、波形釘選 / RAG、假設檢核卡、機架示意圖、情境與不變式,各列相關 HV 項目);第 0 節 S7-1200 建議順序加 S13 / S14 / S15、第 2 節「中文註解的編碼」(匯出檔 UTF-8 沒有 BOM,亂碼時改存有 BOM 並記在 HV-S14)、第 9 節後續修正對照;**驗證包** `tools/hw_pack.py` 也執行清單中的 `plc-st test`(虛擬 PLC 參考結果 `hv_s2/s9/s10/s13_test.txt`,情境不通過 → exit 1)、附 `multiaxis/` 與 index.md 多軸機架摘要(122 → 141 列 / 149 檔,0 失敗);手冊 9.1 / 9.4 / 15.4、README;`tests/test_f1a.py` 18 項(新項目的預期值逐一對照匯出器 / 虛擬 PLC:SCL 區塊與宣告、變數表註解、假設區塊位置與 6 項順序、SCL 沒有 BOM、L5X 行號、冒煙測試 a–e 逐步、液位槽燈號通道;todo.md 階段 E / H 的「待實機」都有對應項目;錨點連結)、`tests/ui_f1a.js` 12 項(HV-S15 ①③④ 在 Web 機架實際操作、HV-S13 / S14 SCL 預覽;CI 已加入)、`docs/test_report_F1a.md`、截圖 `docs/screenshots/f1a/`;本次三個 LLM 金鑰仍都沒有設定)
  - [x] 使用者實測回報修正(2026-12-19;ISS-20261219):`gpt-5.4-mini` 題庫 6 題漏寫 `PROGRAM <名稱>` 標頭(有 END_PROGRAM),parse / check 0 error、匯出才失敗 → 解析器:有 END_PROGRAM 沒有標頭、有標頭沒有 END_PROGRAM 都是語法錯誤(行號 + 改法);產生流程:回答沒有 PROGRAM 的片段也是 error 回饋修正(片段仍可模擬);誤報稽核 106 支 .st + 203 段既有 LLM 輸出 0 命中;`examples/multiaxis/lift4_llm.json` 收進 repo(使用者撰寫);`tests/test_iss1219.py` 8 項、`tests/test_e8a.py` 片段改為 error、手冊 6 / 15.5、`docs/test_report_ISS1219.md`、單元 1511 項
  - [x] 使用者每日 QA 回報修正(2026-12-18;ISSUE_TRACKER ISS-20261218-01 ~ 03):**01** Windows 上 `rack.sheet()` 標題路徑用 `\`、CLI `hw sheet` 用 `/`,`test_e11_h6` 比對失敗 → `sheet()` 自己把路徑換成 `/`(CLI 不再各自處理,模擬 Windows 路徑測試);**02** `Q_State AT %QW0` 與 `Q_Pump1/2 AT %QX0.0/0.1`、`Q_Alarm AT %QX0.2` 都被寫入,`Q_State := 90` 在急停中把 Q_Pump2 輸出改成 TRUE,check / safety lint 原本 0 錯 0 警告(完全包含的重疊被當成刻意別名)→ **兩個位址重疊的 `%Q` 變數都被寫入(指派、陣列元素、FB `=>` 輸出)→ error**(iec / codesys / S7 定址皆是,回饋 LLM 修正);只寫其中一個(讀回輸出位元組,如 `shared_memory.st`)、`%M` 共用記憶體(M37)、`%I` 維持原行為;誤報稽核:106 支範例 / 參考解 / 探測程式 + 203 段既有真實 LLM 輸出 × 2 種定址 = 618 次 0 誤報;**03** `claude-haiku-5-5` 多狀態機程式被 8192 截斷 → Claude 預設 `max_tokens` 16384(`--max-tokens` / 設定頁照舊可改);`tests/test_iss1218.py` 11 項、`tests/test_d2b.py` / `tests/ui_d2b.js` 預設值同步、手冊 4 / 6、README、`docs/test_report_ISS1218.md`)
  - [x] F1b 手冊逐節稽核(階段 E 章節、第 2 節介面總覽、第 3–9 節截圖以 `tests/ui_d2.js` 重新產生)、README「目前狀態」改為功能表與截圖更新(2026-12-18;**手冊目錄**改為每一章、每一節都列出(17 章 + 42 節),新增 `tools/manual_toc.py` 依標題產生 / 檢查目錄(10 章以後子清單縮排 4 格);**第 2 節介面總覽**改寫:① – ⑥ 區域標號截圖(多軸範例畫面)+ 區域表 + 各頁籤的卡片表(連到章節),修正「狀態列點一下跳到對應頁籤」(「檢查」實際是打開問題清單);**2.1 功能索引**(新):25 個功能 × Web UI 位置 × 指令列 × 章節,E1–E12(含 E11 H0–H5)全部列出,手冊開頭與 README 都連到這裡;**逐節稽核**:208 種「…」引用逐一對照 Web UI 原始碼,改正 3 處與介面不符的描述(I/O 面板待寫入是琥珀色外框、沒有「待套用」字樣;非安全等級提示全名;假設檢核卡是「n / 總數 已確認」),「清除記憶」位置統一、第 3 節補單一程式 / 多 POU 切換、第 12 節補雙頁籤右欄指定與截圖;**第 3–9 節截圖** `tests/ui_d2.js` 重新產生 13 張(31/31),文字逐張對照;**README**「目前狀態」由整段歷程改為精簡摘要 + 「功能一覽」表(19 列,連到手冊章節與指令),首圖換成雙頁籤(模擬機架回放 + 測試 PASS 38/38)、Web UI 一節換掉 2026-11 的 UI7 / UI8 截圖;`tests/test_f1b.py` 19 項(目錄同步、164 個錨點、功能索引 34 個指令的子指令 / 旗標存在於 CLI、32 個粗體按鈕標籤都在 Web UI、截圖尺寸、README 連結)、`tests/ui_f1b.js` 10 項(第 2 節 48 個元件都在所寫的頁籤、狀態列與 Alt+1~6、雙頁籤;CI 已加入)、`tests/test_e12b.py` 目錄連結同步、CI 抓到 `tests/ui_e12b.js` E12B-05 既有競態(載入範例的提示在機架組態檢查後才出現)→ 改為等待提示本身、單元 1499 項(matiec 已建置,0 略過)、`docs/test_report_F1b.md`、截圖 `docs/screenshots/f1b/`;本次三個 LLM 金鑰仍都沒有設定)
- [ ] F2(原 D4)全專案回歸(單元 + 全部 UI E2E + 題庫 + 交叉驗證 + `tools/hw_pack.py`)→ `docs/test_report_v1.0.md`。**回歸已完成(2026-12-24),等待使用者確認發布**
  - [x] F2a 回歸前逐條核對 PR #116–#120 審查意見(2026-12-24;20 條中 8 條先前已修、**12 條仍成立全部修正**:範例 `FB_PlantMaster` 急停一解除(主汽閥還沒關到位)泵與風扇自己恢復 → 停機鎖存到人工復歸;「確認」套用到 LLM 同一次改寫的互鎖 → 先寫回再問 LLM、條件改變重新出題;同名點位位址衝突只接第一個 → error;斷線極性與引文相反仍通過;硬體型號 / 標準編號當成數值來源;單元改名後工作區略過規格檢查;重新規劃機架讓既有位址失效;同名舊互鎖蓋掉新條件;單元名稱含冒號遺失互鎖;互鎖引用 FB 內部點位無法驗證;只寫 NC 時不出題;附檔頭後行號錯位;`tests/test_f2a.py` 31 項、`tests/ui_f2a.js` 9 項(CI 已加入)、`tools/run_ui_e2e.py` 平行執行全部 UI E2E、交叉驗證 67 → 22 s、手冊 6.4 / 6.5 / 16、`docs/test_report_F2a.md`、截圖 `docs/screenshots/f2a/`)
  - [x] F2b 全專案回歸(2026-12-24;`docs/test_report_v1.0.md`:單元 1726 passed / 0 skipped、UI E2E **50 套 1032 / 1032**、題庫 30 / 30、標準函式庫 112 / 112、範例批次失敗 0、實機驗證包失敗 0、wheel 安裝檢查 25 / 25;五項產品目標逐一驗收;真實 LLM:OpenAI、Gemini 端對端可用,但 SOP 範例各有 3 項情境不符(工具正確擋下),Claude 待金鑰;58 項實機驗證仍待做)
  - [x] F2c 合併 F2 前再審查(2026-12-24;乾淨容器重跑單元 1726、UI E2E 1032 / 1032、題庫、標準函式庫全部通過 → PR #121 合併;審查又找到同類問題:範例 `FB_PlantMaster` 在高壓 / 分離器跳脫的鎖定中,「關到位」極限開關一斷線,停著的泵與風扇就自己啟動(從來沒按過啟動也會)→ 改為自保持,只能繼續運轉、不能自己啟動,移除 `stopAllLatch`;隨機輸入 60,000 週期違規 647 → 0;單元情境 48 步、整合情境 67 步;`tests/test_f2c.py` 7 項、`docs/test_report_F2c.md`)
  **發布前需使用者確認**:回歸報告完成後由使用者在此寫「✅ 使用者確認可發布(日期)」;排程看到才把版本改為 1.0.0、tag v1.0.0、建立 GitHub Release
  (附 wheel/sdist、`hw_pack.zip`、實機驗證清單連結、非安全等級聲明);未確認時只回報「等待使用者確認」,不打 tag

**預估**:階段 E 約 22 次排程、階段 F 2 次;每天一次約到 2027-01 第一週。2026-12-19 追加 E13–E17 約 5 次排程,F2 1–2 次;仍在 2027-01-10 之前。

**下一步**:**F2 回歸已完成(2026-12-24),等待使用者確認發布**:看過 `docs/test_report_v1.0.md` 後,由使用者依上方階段 F2「發布前需使用者確認」的說明加上確認列(目前**尚未確認**)→ 下一次排程把版本改為 1.0.0(`plc_st.__version__`、手冊版本列)、打 tag v1.0.0、建立 GitHub Release、寫 `docs/status_report_final.md`。尚未確認時,排程只回報「等待使用者確認」。**E13–E17 全部完成**(E17 2026-12-23,`docs/test_report_E17.md`)。**E16b 已完成**(2026-12-23,`docs/test_report_E16b.md`:規格表格直接編輯 + 用規格產生)。**E16a 已完成**(2026-12-23,`docs/test_report_E16a.md`:規格 API + 頁籤需求 → 草稿 → 問題 → 完整度 → 簽核)。**E15 已完成**(2026-12-22,`docs/test_report_E15.md`;E15 後續:Claude 實測待 `ANTHROPIC_API_KEY`;LLM 的單元拆分在不同次執行不穩定(1–5 個),留給 E16 UI 讓人合併 / 改名;機架規劃只涵蓋 S7-1200 G1、超過 8 槽只提醒)。**E14 已完成**(2026-12-21,`docs/test_report_E14.md`;E14 後續:情境骨架的順序步驟只有名稱、set / expect 由人補(E15 可協助結構化);Web 產生 / 工作區 API 接受規格與一鍵帶入骨架 / 檔頭留給 E16;有 / 無規格的 LLM 通過率對照在 E17 實測)。**E13 已完成**(2026-12-20,`docs/test_report_E13.md`;E13 後續:回差只做完整度檢查、點位預覽「說明」欄顯示極性留給 E16)。**金鑰(2026-12-20)**:`OPENAI_API_KEY`、`GEMINI_API_KEY` 可用(Gemini 402 已恢復),`ANTHROPIC_API_KEY` 沒有 → U8 `--repeat 3` 仍待補;新待辦① gpt-5.4-mini 題庫已重跑(7/30,PLCopen 未通過 6 → 0,但本次沒有出現漏寫標頭,修正路徑未在真實評測觸發,`docs/eval_report_20261220_openai.md`)。E13–E17 依序做完才做 F2。**F1 已完成**(F1a 2026-12-18 實機驗證清單 54 → 58 項;F1b 2026-12-18 手冊逐節稽核 —— 完整目錄(`tools/manual_toc.py`)、第 2 節介面總覽改寫 + 2.1 功能索引、3 處介面描述修正、第 3–9 節 13 張截圖重新產生、README「目前狀態」改為摘要 + 功能一覽表;階段 E 12/12 已於 2026-12-17 完成)。**下一次先檢查金鑰**(2026-12-18 兩次排程三個金鑰都沒有設定;**2026-12-19 使用者表示已設定雲端環境**,且已在本機完成三家 44 題等真實評測 —— `docs/eval_report_20261219_user.md`;有金鑰時只做「📌 排程備忘」第一條剩下的項目),**再做 E13**(2026-12-19 使用者決定:規格完整化 U21 與「從客戶需求開始」U22 併入 v1.0,E13–E17 依序做完才做 F2);E17 完成後**F2 全專案回歸**:單元 + 全部 UI E2E(`tests/ui_*.js` 44 個腳本,含 CI 外的 `ui_e2e.js`、M34–M43、M40、UI8)+ 題庫 + `tools/ci_examples.py` + matiec 交叉驗證 + `tools/hw_pack.py` + 打包(wheel / sdist、乾淨 venv `tools/check_install.py`)→ `docs/test_report_v1.0.md`,一次排程做不完時分 F2a / F2b → **等待使用者確認發布**(todo.md 階段 F2 出現「✅ 使用者確認可發布」才把版本改為 1.0.0(`plc_st.__version__`、手冊版本列 —— `tests/test_f1b.py` 會檢查兩者一致)、打 tag)。有 LLM 金鑰時撰寫 `lift4_llm.json` 實測 LLM 逐一產生多軸工作區。**F1b 後續**:改了手冊章節標題後執行 `python tools/manual_toc.py --write`;介面改版後 `plc-st serve` + `node tests/ui_d2.js`、`node tests/ui_f1b.js` 重新產生截圖。**2026-12-19 使用者實測**(`docs/eval_report_20261219_user.md`,使用者本機、每題 1 次):U8 與 E5 / E8b / E9 / E10 / E12 的「待金鑰」評測都已完成(sonnet 35/44、haiku 24/44、gpt-5.4-mini 17/44、gemini-2.5-flash 15/44;rockwell 方言警告每支 9.5 → 0.63、型別錯誤 96 → 0;假設格式 225/225;範例 SOP 加 RAG 後 sonnet 一次通過;`lift4_llm.json` sonnet / gpt-5.4-mini 0 輪修正通過),下方各項「待金鑰」只剩排程重現。**新待辦**:①~~`gpt-5.4-mini` 題庫「PLCopen 未通過」6 題分類~~ → 2026-12-19 完成(ISS-20261219:使用者分析原始輸出,6 題都是 LLM 漏寫 `PROGRAM <名稱>` 標頭,原本 parse / check 靜默接受 → 解析器改為語法錯誤、產生時沒有 PROGRAM 的片段也算 error 回饋修正,`docs/test_report_ISS1219.md`;有金鑰時重跑 gpt-5.4-mini 題庫確認);②~~`lift4_llm.json`~~ → 已收進 `examples/multiaxis/lift4_llm.json`(使用者撰寫並實測);③OpenAI `gpt-5-mini` 已下架(HTTP 404),手冊 / README / 範例的指令已改為 `gpt-5.4-mini` 或 `claude-sonnet-5-5`(歷史數字保留);④TC 無點位表時模型改變數名稱(v1.1 評估在 TC 需求補變數名稱表)。**F1a 後續 / 待實機**:HV-S14 若 TIA 需要 UTF-8 BOM 才能正確顯示中文註解 → SCL 匯出改加 BOM(清單第 2 節與 `tests/test_f1a.py` 一起改);HV-S15 若實機 STOP 時輸出改為替代值 → 機架視圖暫停 / 停止時改顯示替代值(v1.1 評估);HV-S13 建議在 HV-S1、HV-S10 通過後做。**E12b 後續**:多軸範例的 LLM 需求版(`lift4_llm.json`)待金鑰;POU 結果列的「⏩ 模擬」只在 ≥ 1 萬週期時顯示(與「測試」頁相同門檻)。**E11 H6 後續**:工程值 `scale` 目前只能在組態 JSON 設定(通道表只改量程,v1.1 評估);訊號板 / CPU 內建類比故障時機架圖只在讀值晶片顯示(實機的指示方式待 HV-S12);`hw sheet examples/rack/mixer_1215c/rack.json` 可作為 CPU 1215C + 訊號板組合的 HV-S11 對照表。**E11 H5 後續**:SCL 匯出檔頭的 PLC 變數表也可加通道 / 量程註解(目前只在「匯出」頁提示列出);機架組態仍只存在瀏覽器與 `rack.json`(多 POU 工作區 / 專案檔整合留 v1.1 評估);`generate` 帶機架通道表進 prompt 仍未做(H2 後續)。**E11 H5 待實機**:HV-S11 匯入 `hv_s11_tags_rack.xlsx` 後位址與裝置總覽一致;HV-S12 匯入 `hv_s12_tags_rack.xlsx` 後類比點註解是否完整保留(TIA 註解欄長度上限)。**E11 H4 後續**:批次事件(`run --at`、UI 批次事件框)與 `observe` 還不能寫工程值(只有情境 set / expect 與互動模擬);I/O 面板數值欄只收原始值(工程值在機架下方的類比輸入模擬列);溫度模組(TC / RTD,原始值 0.1 °C)未收錄。**E11 H4 待實機**:HV-S12(斷線時回報 -32768 或 32767、與「啟用斷線診斷」的關係、通道燈 / DIAG 顏色、CPU 內建 AI 負電壓讀值)。**E11 H3b 後續 / 待實機**:實機 STOP 時輸出為替代值、通道燈在 STOP 時的狀態未比對(目前燈號 = 虛擬 PLC 變數值的示意);虛擬 PLC 的 AT 陣列不與其他 AT 變數共用記憶體(M37 設計),同一通道兩個變數時燈號取程式中第一個有模擬值的綁定(交叉檢查已警告)。**E11 H3a 後續**:機架組態目前只存在瀏覽器(H5 匯出整合時評估放進匯出包 / 實機驗證清單);PROFINET 埠燈與 MAINT 為示意。**E11 H1 待實機**:HV-S11(插槽 3–9 與類比模組的推定位址);實驗室確切型號仍待使用者提供(型錄已涵蓋整個 S7-1200 G1 系列)。**E11 H2 待實機**:插槽中間空著時實機的行為(組態不符錯誤或模組錯位,目前為警告);做 HV-S11 時若 TIA 位址與推定不同,用組態檔 `start` 對照裝置總覽修改後以 `plc-st hw check` 確認。**E11 H2 後續**:H3 顯示 `hw` 警告與通道;24 V 感測器電源預算需要每個模組的 24 V 耗電(型錄尚未收錄);`generate` 帶機架通道表進 prompt(H5 或之後評估);其他廠牌(MELSEC X/Y、Logix 槽位、Omron、CODESYS)的位址配置等有型錄再做。**E10 待金鑰**:有 `OPENAI_API_KEY` 時跑 `plc-st eval --provider openai --model gpt-5-mini --suite bench`,以 `plc-st assumptions` 統計每支輸出的假設項目數(舊 prompt 只有 39.9% 列出假設),確認新固定格式的遵循率,寫進評測報告。**E10 後續(v1.1 候選,需使用者決定)**:確認紀錄匯出(誰、何時、哪一版程式)作為簽核依據(匯出檔中的 ASSUMPTIONS 註解在 TIA Portal / Studio 5000 匯入後是否保留,F1a 已列為實機驗證 HV-S14 / HV-R12)。**E9 待金鑰**:有 `OPENAI_API_KEY` 時跑報告中的「依範例 SOP 產生」有 / 無 RAG 對照(`plc-st index --sample` → `generate @examples/sop_conveyor.req.txt` 加 / 不加 `--index` → `plc-st test … examples/sop_conveyor.scenario.json`),結果寫進評測報告,作為 v1.0 發布說明中 RAG 價值的排程實測依據(目前只有使用者實測數據)。**E9 後續(v1.1)**:訊號列拖曳排序、晶片分組。**E8b 待金鑰**:有 `OPENAI_API_KEY` 時在 UI「載入範例」把 FB_Valve 與 Main 改為「由 LLM 依需求產生」跑一次「逐一產生 / 驗證」(或 `plc-st workspace examples/workspace/tank_llm.json --provider openai --model gpt-5-mini`),並以 `plc-st eval` 比較 system prompt 允許 FB 前後的 44 題通過率。**E8 後續(v1.1)**:POU 分頁內的單元情境表格編輯、POU 程式碼欄行號 / 語法色彩、多個 PROGRAM / 工作(task)排程。**E7 後續(不在 v1.0 範圍)**:類比連續變化(升溫曲線、液位積分)的設備模型、行程位置記憶、感測器抖動;規則編輯表內直接編輯步驟的停用 / 啟用。**E6 後續(不在 v1.0 範圍)**:讀取計時中 ET 的程式無法快轉(可研究以 ET 比較式的門檻推算跳躍點)、互動模擬的「快轉到 t」按鈕。**E5 待金鑰**:有 `OPENAI_API_KEY` 時跑 `plc-st eval --provider openai --model gpt-5-mini --suite bench --profile rockwell` 與 `--profile siemens-s7-1200`,用 `tools/dialect_stats.py` 和 `docs/test_report_E5.md` 的離線基準(注入前 rockwell 792 項)比較,結果寫進評測報告。**E4 後續(不在 v1.0 範圍,有需要再議)**:IF/ELSIF 分支覆蓋率、轉移覆蓋率、把「未覆蓋狀態」回饋 LLM 補情境。**E3b 待實機**:SCL 的 PROGRAM → FB + 背景 DB + OB 結構(HV-S1、HV-S10)是 S7-1200 實機最優先要確認的項目。D3 留下的小缺陷(`SHR(INT)` 可攜性警告、語法錯誤一次列出、巢狀註解訊息、可攜性警告進修正 prompt)在相關項目有餘裕時順手做。**金鑰**:2026-12-09、2026-12-10、2026-12-11、2026-12-12、2026-12-13、2026-12-14、2026-12-15、2026-12-16、2026-12-17、2026-12-18 各次排程環境 `OPENAI_API_KEY`、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY` 都沒有設定,真實 LLM 評測暫時無法執行(需使用者確認雲端環境設定)。

## 📌 排程備忘(每次排程先讀這裡)
- **2026-12-19 使用者環境**:TIA Portal + PLCSIM(一般版,沒有公開的自動化 API)、S7-1200 實機(有 OPC UA)、CODESYS 已安裝。實機驗證清單照第 0 節以 TIA + PLCSIM 手動做;情境在原廠環境自動執行的閉環測試放 v1.1(見 v1.1 backlog)。
- **2026-12-19 更新**:下面第 1–4 項已由使用者在本機完成(`docs/eval_report_20261219_user.md`;OpenAI 用 `gpt-5.4-mini`,`gpt-5-mini` 已下架)。有金鑰的排程只需:BM-01 冒煙確認金鑰可用 → U8 `--repeat 3` 補足重複次數 → 上方「新待辦」①②。
- **2026-12-17 使用者指示(優先)**:下一次排程可以試 `ANTHROPIC_API_KEY`、`GEMINI_API_KEY`、`OPENAI_API_KEY` 三個金鑰。下一次排程**先做金鑰實測,再做 F1**:
  1. 檢查三個金鑰是否存在(只看有無,不印內容),每家先用一題(`plc-st eval --provider <p> --model <m> --cases BM-01`)確認可用;402 / 401 等服務錯誤照實記錄(不以 mock 代替)。
  2. **U8 Claude 44 題**:`plc-st eval --provider claude --model claude-haiku-5-5 --model claude-sonnet-5-5 --suite all --repeat 3`;一次排程跑不完時先 `--repeat 1`,其餘下次補,報告註明次數。
     與 `docs/eval_report_20261109_haiku_vs_sonnet.md`、`docs/eval_report_20261206_openai.md` 比較。
  3. **OpenAI / Gemini 新 prompt 對照**(E5 平台規則、E8 允許 FB、E10 假設固定格式之後的第一次真實評測):`plc-st eval --provider openai --model gpt-5-mini --suite all`
     (2026-12-06 舊 prompt 31/44)、`--suite bench --profile rockwell` 與 `--profile siemens-s7-1200`(`tools/dialect_stats.py` 對照 E5 離線基準:注入前 rockwell 792 項方言警告)、
     `plc-st eval --provider gemini --model gemini-2.5-flash --suite all`;以 `plc-st assumptions` 統計假設區塊遵循率(舊 prompt 39.9%)。
  4. 時間允許再做:E9 依範例 SOP 產生有 / 無 RAG 對照、E8b `plc-st workspace examples/workspace/tank_llm.json --provider openai --model gpt-5-mini`、E12 撰寫 `lift4_llm.json` 實測 LLM 逐一產生多軸工作區。
  5. 結果寫進 `docs/eval_report_<日期>_<provider>.md`,README / 手冊 14.2 節(LLM 評測)與 v1.0 發布說明引用;每項 ≤2h,做不完的留在「下一步」。
- **2026-11-09 起使用者暫時無法在本機執行**:排程自行往下推進,只做不需要使用者的工作。
- 2026-12-07 使用者新增「📌 實體 PLC 機型與模組」(H0–H6,見下方;2026-12-08 由 PR #74 合併進 main)。2026-12-08 使用者決定**併入 v1.0**(階段 E11)。2026-12-08 使用者確認實際機型為 **S7-1200**(實機驗證也以 TIA Portal + PLCSIM / S7-1200 為主,見 `docs/hardware_validation_checklist.md` 第 0 節)。
- 2026-12-06 雲端環境金鑰實測:`OPENAI_API_KEY` **可用**(C4 已跑 gpt-5-mini / gpt-4.1-mini);`GEMINI_API_KEY` 有效但 **HTTP 402「prepayment credits are depleted」**(需使用者到 Google AI Studio 加值後才能跑 Gemini);`ANTHROPIC_API_KEY` 仍**沒有**。若某次排程偵測到 Anthropic 金鑰已設定,
  就跑 `python -m plc_st eval --provider claude --model claude-haiku-5-5 --model claude-sonnet-5-5 --suite all --repeat 3`(44 題;使用者建議 U8,作為 v1.0 發布頁的多模型對照),
  並與 `docs/eval_report_20261109_haiku_vs_sonnet.md`、`docs/eval_report_20261206_openai.md` 比較。
- **2026-12-09 金鑰狀態**:本次排程環境 `OPENAI_API_KEY`、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY` **都沒有設定**(12/06 時 OpenAI 可用),E1 的真實評測無法執行;不以 mock 代替。之後的排程先檢查金鑰是否存在(只看有無,不印出內容)。2026-12-09 第二次排程(E2a)、2026-12-10(E2b、E3a、E3b、E4、E5)、2026-12-11(E6、E7)、2026-12-12(E8a、E8b)、2026-12-13(E8 審查修正、E9、E10)、2026-12-14(E11 H1、E11 H2)、2026-12-15(E11 H0、E11 H3a、E11 H3b、E11 H4)、2026-12-16(E11 H5、E11 H6)、2026-12-17(E12a、E12b)、2026-12-18(F1a;使用者 12/17 指示要試三個金鑰,本次檢查仍都沒有設定)、2026-12-18 第二次排程(F1b)同樣三個都沒有。
- matiec 交叉驗證:雲端容器預設沒有 flex/bison,`tools/build_matiec.sh` 會失敗(exit 2);先 `apt-get install -y flex bison autoconf automake` 再建置(約 1 分鐘),否則 5 項交叉驗證測試會被略過。
- 2026-12-07 使用者提供實測建議 U1–U8(見衝刺計畫「📥 使用者實測建議」):P0 在 D2b 修,P1 在 D2c(不得延誤 D3/D4),P2 進 v1.1(2026-12-08 起 P1、P2 併入 v1.0 階段 E)。
- 2026-12-08 使用者提供大型多軸專案實測回饋 U9–U20(見衝刺計畫「📥 使用者實測回饋 2」):U9 已在 D2b 修;P0(U10–U13、U20)在 12/9 D2d 做;U14–U19 與 H0–H6、U3b、U6、U7 **全部併入 v1.0**(階段 E,使用者 2026-12-08 決定:功能完整、確認後再發布;排程結束日改 2027-01-10,需使用者同步更新排程指示)。repo 公開,不要把原始文件或專案名稱寫進 repo。
- **暫緩(需要使用者)**:Haiku `unknown variable stop` 的 4 個 .st 檔;Studio 5000 / TIA Portal 等實機匯入確認。
- 建議順序:依上方「📌 v1.0 衝刺計畫」。每次一個 ≤2h 里程碑,做完測試、截圖、報告、PR、合併、雲端紀錄。

## M43b ✅ PR #60 審查意見修正(`docs/test_report_M43b.md`)
- [x] 外部/全域陣列界限先求常數值再比對;EXTERNAL CONSTANT 綁可寫全域報錯;PLCopen 本地常數可引用全域常數
- [x] FB 內整份複製全域 STRUCT / ARRAY OF STRUCT 元素;帶 %I/%Q 位址的全域依 glob 旗標提前初始化
- [x] 單元 15 項(`tests/test_m43_review.py`,修正前 11 項失敗)、截圖 `docs/screenshots/m43b/`;**尚未實機驗證**
## M43 ✅ VAR_GLOBAL / VAR_EXTERNAL(`docs/test_report_M43.md`)
- [x] 語法:頂層 / PROGRAM 內 `VAR_GLOBAL [CONSTANT|RETAIN]`、POU 內 `VAR_EXTERNAL [CONSTANT]`;FB 內 VAR_GLOBAL、EXTERNAL 初值/AT 位址明確報錯
- [x] 虛擬 PLC:FB/函式變數表連到全域 scope(VAR_EXTERNAL 與直接存取),本地同名遮蔽;RETAIN 暖重啟、AT 共用記憶體、常數保護皆適用
- [x] 檢查器 + 方言(Siemens/Rockwell/Mitsubishi/Omron 提示);PLCopen `<resource><globalVars>` / `<externalVars>`(TC6 XSD 通過);SCL/L5X/GX/Sysmac 拒絕並說明原因
- [x] UI I/O 面板 `GLOBAL` 標記;單元 22 項(`tests/test_m43.py`)、E2E 11 項(`tests/ui_m43.js`)、截圖 `docs/screenshots/m43/`
- [ ] 待後續:VAR_GLOBAL 匯出至 SCL(全域 DB)、L5X(controller 標籤)、GX Works3 / Sysmac 全域表;從 PROGRAM 外讀取 `fb.arr[i]`(既有限制:indexing a non-array expression)
## M42 ✅ TYPE STRUCT 匯出 GX Works3 / Sysmac Studio(`docs/test_report_M42.md`)
- [x] GX Works3:結構體定義表(MELSEC 型別)、結構體/ARRAY OF STRUCT 標籤初值展開為逐一成員(巢狀、多維、`n(v)` 重複)
- [x] Sysmac:Data Types / Structures 表、IEC 初值原樣保留;非 STRUCT 的 TYPE 與 FUNCTION/FUNCTION_BLOCK 仍拒絕並說明原因
- [x] 單元 16 項(`tests/test_m42.py`)、E2E 9 項(`tests/ui_m42.js`)、截圖 `docs/screenshots/m42/`;`ui_e2e.js` 51 改用 FB 範例
- [ ] **待實機**:GX Works3 結構體成員表貼上欄位順序、標籤陣列型別寫法(`Word [Signed](0..9)`?);Sysmac 結構體成員初值、STRUCT 整體賦值
## M41 ✅ ARRAY OF STRUCT 且 STRUCT 含 ARRAY 欄位(`docs/test_report_M41.md`)
- [x] 虛擬 PLC:陣列欄位以「外層維度 + 欄位維度」列優先儲存;`a[i].f[j]`、多維外層、巢狀 STRUCT、元素初值、RETAIN 暖重啟、FB 內與 VAR_TEMP
- [x] 元素 ⇄ STRUCT 整體複製(深拷貝)、元素陣列欄位整體讀寫/傳入 VAR_IN_OUT 寫回;外部名稱 `a[i].f[j]`(強制、讀值、快照、情境)
- [x] I/O 面板長名稱只縮名稱部分,外層 `[i]` 與 `.f[j]` 永遠可見;修正 `ui_e2e.js` 64/65(M40 串流後需等流程完成)
- [x] 單元 16 項(`tests/test_m41.py`)、E2E 8 項(`tests/ui_m41.js`)、截圖 `docs/screenshots/m41/`
- [ ] 待後續:STRUCT 欄位為 `ARRAY OF STRUCT`、ARRAY OF STRUCT 整體傳遞/賦值
## M40 ✅ 產生流程串流顯示(`docs/test_report_M40.md`)
- [x] `POST /api/generate/stream`(NDJSON:start / round / done / error),每輪完成即送出;用戶端斷線即停止呼叫 LLM
- [x] UI:進行中列(初稿產生中 / 第 n 輪修正中)、即時更新編輯器/錯誤標記/問題抽屜、「停止」按鈕、狀態列進度、舊伺服器自動退回 `/api/generate`
- [x] mock `demo-slow` 慢速模式;單元 10 項(`tests/test_m40.py`,含真實 HTTP 逐行到達)、E2E 19 項(`tests/ui_m40.js`)、截圖 `docs/screenshots/m40/`
## UI8 ✅ 寬螢幕(≥1600px)雙頁籤(`docs/test_report_UI8.md`)
- [x] 頂列「雙頁籤」按鈕、右欄選單/對調/關閉、導覽列虛線標示右欄、Shift+點 / Alt+Shift+1~6 指定右欄
- [x] 內部切頁不會換掉已在右欄的頁籤;右欄匯出/測試自動初始化;雙頁籤分欄另存(預設 34%);<1600px 自動退回
- [x] 單元 5 項(`tests/test_ui8.py`)、E2E 22 項(`tests/ui_ui8.js`)、截圖 `docs/screenshots/ui8/`
## M39 ✅ 點位表匯出依廠牌換算位址 + Studio 5000 ALIAS(`docs/test_report_M39.md`)
- [x] `convert_addr` iec⇄s7、`addressing` 選項(CLI/API/UI,UI 依 profile 自動)
- [x] TIA 輸出位元組定址並以換算後位元組自動配置(修正 M38 自動配置與 IEC word 位址重疊);GVL 輸出 word 編號
- [x] Studio 5000 `--logix-slots I=1,Q=2` → ALIAS `Local:槽:I.Data.n`;單元 16 項、UI 14 項、截圖 `docs/screenshots/m39/`
- [ ] **待實機**:Studio 5000 匯入 ALIAS 列、TIA 匯入換算後位址
## M38 ✅ 點位表 → 各廠牌標籤表匯出(`docs/test_report_M38.md`)
- [x] `plc_st/tagexport.py`:TIA xlsx(stdlib zip,PLC Tags + User Constants)、Studio 5000 標籤 CSV、GX Works3 全域標籤、Sysmac 全域變數、CODESYS GVL
- [x] TIA 自動配置位址(位元組定址、word 偶數對齊、RETAIN 先配置、避開已用位址);各格式型別替代與提醒清單
- [x] CLI `tags --format X -o`、API `/api/tags/export`(xlsx 以 base64)、UI 下拉 + 下載 + 提醒;單元 16 項、UI 10 項、截圖 `docs/screenshots/m38/`
- [ ] **待實機**:TIA Portal 匯入 xlsx、Studio 5000 Import Tags CSV、GX Works3 / Sysmac 貼上欄位順序確認
## M37 ✅ 虛擬 PLC 直接位址共用記憶體(`docs/test_report_M37.md`)
- [x] `plc_st/memory.py` process image:重疊位址變數共用位元組;IEC/CODESYS little-endian + 依大小定址,Siemens big-endian + byte 定址
- [x] 所有寫入路徑同步(指派、強制、FB `=>` 輸出、FOR 變數、初值、暖/冷重啟、RETAIN);REAL⇄DWORD、INT⇄UINT 別名
- [x] 檢查器:完全包含的別名不再警告,只有部分重疊(例 S7 `%MW0`/`%MW1`)警告
- [x] Web UI ⇄ 共用標記(tooltip 列出共用對象)、I/O 列名稱不再被位址標記擠掉;單元 17 項、UI 7 項、截圖 `docs/screenshots/m37/`
- [ ] **待實機**:CODESYS / TIA Portal 確認 %MX 與 %MW 位元對應
- [x] M37b 審查修正:同位址 REAL 讀回同精度、陣列重疊位址必警告(陣列不同步);`tests/test_m37_review.py` 14 項、`docs/test_report_M37b.md`
- [ ] 虛擬 PLC 同步陣列元素與重疊純量(目前僅警告)
## M35 ✅ 自訂 FUNCTION_BLOCK → Rockwell L5X Add-On Instruction(`docs/test_report_M35.md`)
- [x] AOI 定義:EnableIn/EnableOut、Input/Output(基本型別純量,含預設值)、InOut(Required)、LocalTags(陣列/巢狀 AOI/常數)、VAR_TEMP 重新初始化
- [x] 呼叫改寫(程式與 AOI 內):具名/位置引數、`=>` 輸出、IF/CASE 內、字串/註解不動;不合法情況明確報錯
- [x] 匯出閘門:只含 FUNCTION_BLOCK 可匯出 L5X,含 FUNCTION 仍拒絕並建議改寫;單元 25 項、UI 9 項、截圖 `docs/screenshots/m35/`
- [ ] **待實機**:Studio 5000 匯入 AOI 定義(DefaultData 格式、InOut 的 Radix、AOI 內 R_TRIG 需改 OSRI)
## M34 ✅ VAR CONSTANT / RETAIN / VAR_TEMP 與直接位址 AT %I/%Q/%M(`docs/test_report_M34.md`)
- [x] 語法 + 虛擬 PLC:常數寫入保護、VAR_TEMP 每週期重新初始化、%I/%Q 變數作為輸入/輸出、斷電重啟(暖/冷)
- [x] 檢查器:寫入 CONSTANT、位址大小不符、位址重疊(依廠牌定址);方言:Siemens/Rockwell/Mitsubishi/Omron 位址與 VAR_TEMP 提示
- [x] 匯出:修飾詞不再併入變數名稱;PLCopen 屬性/address、SCL PLC 變數表、L5X Constant+初值、GX/Sysmac 欄位;常數陣列邊界展開
- [x] 點位表 `address` 欄與 CONST/RETAIN、情境 `restart`、UI 標籤與「斷電重啟」;單元 45 項、UI 18 項、截圖 `docs/screenshots/m34/`
- [x] M34b 審查修正:FB 內 RETAIN 暖重啟、SCL 不改字串、VAR_TEMP 陣列(當機修正 + 匯出逐元素指派)、L5X 初值範圍、常數回寫檢查(`tests/test_m34_review.py` 18 項)
- [ ] **待實機**:TIA OB 內 VAR CONSTANT/RETAIN、Studio 5000 `<Data>` 初值匯入
## M33 ✅ 自訂 FUNCTION / FUNCTION_BLOCK 匯出 PLCopen XML 與 Siemens SCL(`docs/test_report_M33.md`)
- [x] `split_pous()`:依序切出 FUNCTION / FUNCTION_BLOCK / PROGRAM(註解、字串內關鍵字不誤判)
- [x] PLCopen:`pouType=function|functionBlock|program`、`returnType`,TC6 XSD 驗證通過
- [x] SCL:FC / FB / OB、呼叫加引號 + 位置引數改具名、FC 區域變數改 VAR_TEMP 並補初值
- [x] L5X 明確說明需 AOI;單元 21 項、E2E 6 項、截圖 `docs/screenshots/m33/`
- [ ] **待實機**:TIA Portal 匯入 .scl 確認(FC 內未加 `#` 的區域變數、OB 的 VAR_INPUT 區段)
## M31 ✅ 檢查器補合法 IEC 語法 + 評測保存每輪程式碼(`docs/test_report_M31.md`)
- [x] lexer:型別前綴常數 `INT#5` `REAL#1.5` `BOOL#1`、進位常數 `16#FF` `8#17` `2#1010`、底線分隔 `1_000`
- [x] 標準轉換函式:`*_TO_TIME`、`TIME_TO_*`、其餘缺少的 `*_TO_*`(依 profile 型別)
- [x] 陣列重複初值 `[5(0.0)]`、`[2(1), 3(0)]`
- [x] `llm_eval`:`rounds_log` 保存每輪程式碼,輸出各輪 .st
- [x] 以 2026-11-09 的錯誤訊息建立回歸測試;報告 `docs/test_report_M31.md`
## M32 ✅ EXIT/字串跳脫/REAL→INT 捨入(`docs/test_report_M32.md`)
- [x] F1 EXIT 迴圈外 · [x] F2 `$` 跳脫 · [x] F3 捨入一致 + cycles 友善錯誤 · [x] TC-09 lxml 缺件改略過
## UI1 ✅ 100vh 外框/頁籤/狀態列/問題抽屜(`docs/test_report_UI1.md`)
## UI2 ✅ 設計 token、亮/暗主題切換、按鈕/卡片/SVG 圖示/toast、WCAG AA 對比(`docs/test_report_UI2.md`)
## UI3 ✅ 編輯器:行號、ST 語法色彩、自動檢查行標記、點問題跳行、快捷鍵;語法錯誤帶行號(`docs/test_report_UI3.md`);下一個 UI4(模擬儀表板),見 `docs/ui_redesign_plan.md`
## UI4 ✅ 模擬儀表板:執行/暫停/單步/重設、I/O 開關與燈號、波形軌道/STRING/縮放/游標、執行期錯誤行號(`docs/test_report_UI4.md`)
## UI6 ✅ 情境表格編輯器(表格⇄JSON、變數晶片、逐步 ✔/✘ 與實際值)+ 匯出卡片(可匯出/不支援原因/方言警告/預覽)(`docs/test_report_UI6.md`);下一個 UI5
## UI5 ✅ 產生流程時間軸、修正輪 diff/套用、點位表即時預覽、mock 離線 provider、情境驗證勾選(`docs/test_report_UI5.md`);下一個 UI7
## UI7 ✅ 可拖曳分欄、手機底部導覽、設定記憶(不含金鑰)、無障礙稽核、README 截圖(`docs/test_report_UI7.md`);UI 改版全部完成
## M1 ✅
- [x] lexer / parser / interpreter / FB 標準庫 / 測試
## M2 ✅
- [x] CLI: `python -m plc_st run file.st --cycles N --set x=1 --at C:x=1`
- [x] CSV 點位表 → VAR 宣告產生器 (`python -m plc_st tags points.csv`)
- [x] 每週期 trace 輸出(CSV)
## M3 ✅
- [x] vendor profile 抽象(`plc_st/profiles.py`):型別支援 + 溢位行為(wrap/saturate/fault)
- [x] CLI `--profile`、`profiles` 指令
## M4 ✅
- [x] 靜態檢查器 `plc_st/checker.py`:未宣告變數、型別不符、輸入變數被寫入、FB 成員/呼叫參數、profile 型別限制
- [x] CLI `python -m plc_st check file.st --profile X`(有 error 則 exit 1)
## M4b ✅
- [x] 廠牌方言警告 `plc_st/dialect.py`(保留字/與標準函式同名、MELSEC 裝置位址標籤、Logix 無 T#/**/IEC FB;僅 warning,已整合進 check)
## M5 ✅
- [x] `plc_st/llm.py`:Gemini/OpenAI/Claude/Ollama provider(stdlib HTTP、transport 可注入)、prompt 模板、ST 擷取
- [x] CLI `generate`(`--provider --model --base-url --tags -o`),產生後自動 `check`
## M6 ✅
- [x] `plc_st/rag.py`:切塊、TF-IDF(含 CJK bigram)向量庫、JSON 持久化
- [x] CLI `index` / `search`,`generate --index --top-k` 注入檢索片段
## M7 ✅
- [x] 產生→check→把錯誤回饋 LLM 自動修正迴圈(`generate --max-rounds N`,預設 3)
## M8 ✅
- [x] `plc_st/scenario.py` + CLI `test file.st scenario.json`(輸入時序 + 預期輸出,不符 exit 1)
## M9 ✅
- [x] `generate --scenario`:check 通過後以情境驗證,失敗回饋 LLM 修正
## M10 ✅
- [x] `plc_st/docreader.py`:docx(stdlib)、PDF(pypdf 或 stdlib 簡易解析)納入 RAG `index`
## M11 ✅
- [x] Web UI:`python -m plc_st serve`(stdlib http.server;需求/CSV/檔案輸入、LLM 設定、RAG 上傳、檢查、虛擬 PLC 波形、情境測試)
- [x] UI 功能測試 `tests/ui_smoke.py` + 截圖 + `docs/test_report_M11.md`
## M12 ✅
- [x] `plc_st/export.py`:PLCopen XML、Siemens SCL(.scl)、純 ST;CLI `export`、Web UI 匯出按鈕
- [x] 測試 `tests/test_export.py`、UI 匯出下載 + `docs/test_report_M12.md`
## M13 ✅
- [x] `plc_st/embed.py`:可替換 embedding(hash/OpenAI/Ollama/Gemini),`index --embedder`,索引保存 embedder 規格
- [x] Rockwell L5X 匯出(CLI + Web UI)、`docs/test_report_M13.md`
## M14 ✅
- [x] Mitsubishi GX Works3 匯出(CLI `export --format gxworks` + Web UI)
- [x] Web UI 提供 embedder 選項
## M15 ✅
- [x] Omron Sysmac Studio 匯出(CLI `--format sysmac` + Web UI)
- [x] README 匯出格式說明
## M6 修補 ✅
- [x] 切塊參數檢查(size>0、0<=overlap<size)、`index` 排除輸出檔、`add_path` 批次只重建一次索引
## M16 ✅
- [x] CTUD FB、ASIN/ACOS/ATAN、FLOOR/CEIL、SHL/SHR/ROL/ROR、LEN/CONCAT/LEFT/RIGHT
- [x] 測試與 `docs/test_report_M16.md`
## M17 ✅
- [x] `ARRAY[lo..hi] OF T` 一維陣列:宣告/初始值 `[1,2,3]`、索引讀寫、越界檢查(執行期+靜態)、CASE 範圍 `..` 詞法修正
- [x] PLCopen XML 匯出 `<array>`;測試 `tests/test_array.py`、`docs/test_report_M17.md`
## M18 ✅
- [x] 使用者自訂 `FUNCTION`(回傳值、RETURN、具名/位置參數)與 `FUNCTION_BLOCK`(實例狀態保存、`inst.out` 存取)
- [x] 靜態檢查涵蓋 POU 本體/呼叫參數;遞迴深度保護;非 st 格式匯出遇自訂 POU 明確報錯
- [x] 測試 `tests/test_userpou.py`、`docs/test_report_M18.md`
## M18b ✅ PLCopen XML 結構修正
- [x] 陣列初值改為 `<initialValue><arrayValue><value>…</value></arrayValue></initialValue>`
- [x] STRING 型別改為 TC6 規定的 `<string/>`(schema 驗證時發現)
- [x] `validate_plcopen()` + CLI `export --validate`;`tests/test_plcopen_schema.py` 以 TC6 XSD 驗證
## M19 ✅
- [x] `TYPE ... STRUCT` 巢狀結構、初始化、欄位存取(解譯/檢查);測試 `tests/test_struct.py`、`docs/test_report_M19.md`
## M20 ✅
- [x] `VAR_IN_OUT` 寫回(自訂 FUNCTION / FUNCTION_BLOCK;非變數引數明確報錯)、函式可作為陳述式呼叫
- [x] 檢查器支援 inout 作為呼叫參數;`tests/test_inout.py`、`examples/inout.st`、`docs/test_report_M20.md`
## M21 ✅
- [x] 多維陣列 `ARRAY[a..b, c..d]`(列優先、`m[i,j]`、檢查、PLCopen 多 dimension);`tests/test_multidim.py`、`examples/matrix.st`、`docs/test_report_M21.md`
## M22 ✅
- [x] STRUCT 整體賦值(含巢狀)、檢查器同型別驗證;`tests/test_struct_copy.py`、`examples/struct_copy.st`、`docs/test_report_M22.md`
## M23 ✅
- [x] `ARRAY OF STRUCT`(`a[i].f` 讀寫、檢查、外部存取);`tests/test_struct_array.py`、`examples/struct_array.st`、`docs/test_report_M23.md`
## M24 ✅
- [x] 陣列元素整體賦值 `ms[1] := x`、ARRAY OF STRUCT 初始值;`tests/test_struct_elem.py`、`examples/struct_elem.st`、`docs/test_report_M24.md`
## M25 ✅
- [x] STRUCT → PLCopen `dataType`(巢狀/ARRAY/初始值,TC6 XSD 驗證通過);`tests/test_struct_export.py`、`examples/struct_export.st`、`docs/test_report_M25.md`
## M26 ✅
- [x] STRUCT → Siemens SCL UDT(`TYPE "X"`)匯出、型別引用加引號;`tests/test_scl_struct.py`、`docs/test_report_M26.md`
## M27 ✅
- [x] STRUCT → Rockwell L5X UDT(DataType)匯出、標籤陣列 Dimensions;`tests/test_l5x_struct.py`、`examples/struct_l5x.st`、`docs/test_report_M27.md`
## M28 ✅
- [x] STRUCT 內含 ARRAY 欄位(一/多維、初始值、整體賦值深拷貝、檢查);`tests/test_struct_arrfield.py`、`examples/struct_arrfield.st`、`docs/test_report_M28.md`
## M29 ✅ PR #31/#32 審查修正
- [x] L5X:8 個 BOOL、邊界運算式完整解析、字串感知解析、隱藏 host 不撞名;執行期拒絕未索引陣列寫入;實例陣列初值
- [ ] **待實機**:Studio 5000 匯入確認多維 Tag `Dimensions` 分隔符(空白 vs 逗號)
## 全專案測試 2026-11-09 ✅
- [x] 204 單元測試、CLI 矩陣、API 健全性、UI E2E 24/24(`tests/ui_e2e.js`)、報告 `docs/test_report_full_20261109.md`
- [x] 修正:手機版水平捲動、執行狀態顏色殘留
- [x] 修復環境干擾:read_pdf fallback 支援 pypdf 異常轉 stdlib、OpenAIEmbedder 隔離環境變數測試
## Claude LLM 真實產生與全功能評測 2026-11-09 ✅
- [x] 14 項專屬評測案例 (`run_claude_eval.py`):工控原語、CSV 點位約束、RAG、方言、TC6 XSD、多廠牌匯出、情境閉環、邊界安全、Web API
- [x] 通過率 14/14 (100%),詳細評測報告與數據: `docs/test_report_claude_st_generation.md`、`docs/claude_eval_results.json`、`docs/claude_eval_artifacts/`
## M30 ✅ LLM 評測整合
- [x] `python -m plc_st eval`(多模型、重複、token、對照報告);修補原腳本判定漏洞(TC-09 XSD 結果被忽略等)
- [x] Rockwell 方言訊息:R_TRIG→OSRI 等逐一對應
- [x] 修正虛擬 PLC 計時器提早一個掃描週期觸發(TON/TOF/TP)
- [x] Haiku / Sonnet 對照已由使用者本機執行,結果與分析:`docs/eval_report_20261109_haiku_vs_sonnet.md`
## M36 ✅
- [x] 整個陣列傳入 VAR_IN_OUT / VAR_INPUT(解譯/檢查,形狀與型別檢查)、`a := b` 陣列整體賦值、L5X `COP` 改寫、初值超出型別範圍檢查;`tests/test_m36.py`、`tests/ui_m36.js`、`examples/array_inout.st`、`docs/test_report_M36.md`
- [ ] **待實機**:Studio 5000 確認 COP 改寫與 AOI 陣列 InOut
## UI 改版(規劃中,詳見 `docs/ui_redesign_plan.md`)
目標:一個畫面看完不用捲動、頁籤切換、重要資訊(檢查/模擬/情境/LLM 狀態)常駐、更有質感
- [x] UI1 100vh 外框 + 常駐狀態列 + 左側頁籤 + 程式碼常駐 + 底部問題抽屜(功能不變)
- [x] UI2 視覺系統:設計 token、亮/暗主題切換、元件、SVG 圖示、toast
- [x] UI3 程式碼編輯器:行號、ST 語法色彩、錯誤行標記、點擊跳行、快捷鍵
- [x] UI4 模擬儀表板:執行/暫停/單步、I/O 開關與燈號、波形改進
- [x] UI6 測試與匯出:情境表格編輯器、匯出卡片
- [x] UI5 產生流程時間軸、修正輪 diff、點位表預覽
- [x] UI7 響應式(手機底部導覽)、可拖曳分欄、設定記憶、無障礙、README 截圖
## 下一步候選(v1.0 前已完成者)
- [x] 寬螢幕(≥1600px)右側同時顯示兩個頁籤(例:模擬+測試)(UI8)
- [x] 產生流程串流顯示(每輪完成即更新時間軸)(M40)
- [x] 匯出時展開 VAR CONSTANT 陣列邊界(M34)
- [x] ARRAY OF STRUCT 且 STRUCT 含 ARRAY 欄位(M41)
- [x] GX Works3 / Sysmac STRUCT 匯出(M42)
- [x] 自訂 POU 的 PLCopen/SCL 匯出(M33)
- [x] 自訂 FUNCTION_BLOCK → Rockwell L5X Add-On Instruction(M35)
- [x] VAR_IN_OUT / VAR_INPUT 傳入整個陣列、陣列整體賦值、L5X COP 改寫(M36)
- [x] 匯出支援 `VAR CONSTANT` / `RETAIN` 區段修飾詞(M34)
- [x] 靜態檢查:初值超出宣告型別範圍(M36)
- [x] `VAR_GLOBAL` / `VAR_EXTERNAL`(多 POU 共用變數、PLCopen 匯出)(M43)
- [x] 虛擬 PLC 模擬位址共用記憶體(%MW0 與 %MX0.0 重疊時同步)(M37)
- [x] 點位表匯出為各廠牌可匯入格式(M38)
- [x] 點位表匯出時依廠牌換算 IEC 位址 word 編號並可選 Logix Alias 列(M39)

## 📌 實體 PLC 機型與模組(使用者 2026-12-07 提出;2026-12-08 併入 v1.0 階段 E11)
**目標**:介面可選擇實際的 CPU 型號與 I/O 擴充模組,顯示機架示意圖;模擬時每個通道燈號跟著變數動作,位址依模組自動配置並與點位表交叉檢查,讓「模擬 → 上傳實機」更接近現場。
**排程位置**:v1.0 階段 E11(E1–E10 之後、階段 F 發布之前;2026-12-08 使用者決定)。
**使用者方向(2026-12-07)**:主要機型為 **Siemens S7-1200 / S7-1500**;模組外觀用 **Blender** 建模算圖以求真實細緻。
**2026-12-08 使用者確認:實際使用 S7-1200**。先做 S7-1200(CPU + SM 擴充模組 + 訊號板),S7-1500 延後到 S7-1200 完成之後再評估。
原型已完成並經使用者檢視:`prototypes/s7_1200/`(`bpy` 無頭 Cycles 程式化建模 CPU 1214C + SM 1221/1222/1231、照片風格算圖、
介面用正視圖「全滅/全亮」兩張 + 68 顆 LED 像素座標,示範頁以虛擬 PLC 實際軌跡驅動燈號)。正式版沿用此做法。
**原則**:機架與模組為自行建模的示意外觀(標「示意圖」),**不使用廠商產品照片或商標**;型錄數字(點數、位址範圍、類比原始值範圍)註明來源型錄與版本,未經實機確認的標「待實機」;
不做硬體組態檔匯出(TIA 裝置組態、GX Works3 模組組態等格式封閉、無法驗證)。
**待使用者確認**:實驗室 S7-1200 的確切型號——CPU(1211C / 1212C / 1214C / 1215C / 1217C,以及 DC/DC/DC、AC/DC/RLY、DC/DC/RLY 版本)、韌體版本、TIA Portal 版本、擴充模組(例:SM 1221 DI、SM 1222 DQ、SM 1223 DI/DQ、SM 1231 AI、SM 1232 AQ)與訊號板(SB);
其他廠牌暫不建模(維持文字型錄)。

- [x] H0 Blender 模型庫:把原型整理成可重用的模組產生器(每個型號一組參數:寬度、燈號排列、端子標示),**先做 S7-1200**(CPU 1211C/1212C/1214C/1215C/1217C、SM 12xx、SB)
  算出正視圖 + LED 座標(S7-1500:CPU 151x 含前面板顯示器、35 mm 模組、U 形連接器、前連接器,延後);`tools/blender/` + 算圖產物納入 `plc_st/web/hw/`(WebP)(2026-12-15 完成 S7-1200 型錄全部 40 個型號:`tools/blender/`、`plc_st/web/hw/s7_1200/`(約 470 KB)、`GET /hw/s7_1200/…`;燈號位置與原型相同)
- [x] H1 硬體型錄:`plc_st/hardware/` 資料檔(CPU:廠牌、型號、對應 profile、內建 I/O 點數與位址起點、可接模組數;模組:類型、通道數、位址大小、類比訊號與原始值範圍、來源型錄)+ 資料一致性測試(通道數、位址不重疊、profile 存在)(2026-12-14 完成:CPU 13 種、SM 18 種、SB 9 種,`plc_st/hwcatalog.py`、`plc-st hw list / show`、`docs/hardware_catalog.md`;插槽 3–9 與類比模組的預設位址為推定,待 HV-S11)
- [x] H2 機架組態與位址配置:組態 JSON(CPU + 各槽模組)→ 依廠牌規則自動配置位址(S7 位元組定址、MELSEC X/Y、Logix `Local:槽:I.Data`、Omron 單元變數、CODESYS %IX/%QX)→ 與點位表交叉檢查(點數超出、位址不存在、類比點接到數位通道、型別不符),檢查器警告;CLI `hw`(2026-12-14 完成 S7-1200:`plc_st/rack.py`、`plc-st hw check / assign`、`check --rack`、`POST /api/hw/rack`;其他廠牌沒有型錄,維持文字說明)
- [x] H3 UI 機架視圖:Blender 正視圖拼接機架(CPU + 模組;熄燈圖為底、亮的 LED 從亮燈圖貼上 + 光暈,做法同原型),通道 LED 綁定變數、點輸入通道可切換、輸出隨模擬亮滅、類比通道顯示原始值/工程值;CPU 的 RUN / STOP / ERR 燈對應模擬執行 / 暫停 / 執行期錯誤;手機寬度可橫向捲動(2026-12-15 完成:第 1 次 H3a 組態、機架圖、通道綁定、提示與交叉檢查清單、手機橫捲;第 2 次 H3b 燈號跟著互動模擬 / 批次回放(波形游標)、點輸入燈切換、類比原始值讀值、RUN / STOP / ERROR)
- [x] H4 類比模組換算:原始值 ⇄ 工程值、情境可寫原始值或工程值、超量程與 4–20 mA 斷線模擬(各廠牌數值依型錄,待實機)(2026-12-15 完成 S7-1200:`plc_st/analog.py`、機架組態 `analog`、情境 eng / mA / wire_break、UI 類比輸入模擬列與紅燈;待實機 HV-S12)
- [x] H5 匯出整合:標籤表匯出(M38/M39)改用模組實際位址、L5X ALIAS 依實際槽位;機架組態摘要併入實機驗證清單(2026-12-16 完成 S7-1200:TIA 標籤表位址依機架 + 類比註解、匯出頁「位址依機架」提示、`plc-st hw sheet` 實機對照表、驗證包 `rack/` 與機架摘要;L5X ALIAS / 其他廠牌沒有型錄 → 維持文字說明並在匯出時提醒;待實機 HV-S11 / HV-S12)
- [x] H6 E2E + 截圖 + 使用手冊「選擇機型與模組」章節(2026-12-16 完成:手冊第 10 節、`examples/rack/mixer_1215c/` 非示範機架範例(CPU 1215C + SB 1231 AI1 + SM 1223)、`tests/ui_e11_h6.js` 37 項;S7-1500 與其他廠牌型錄延後)

## v1.1 backlog(v1.0 凍結期間不做,除非題庫/交叉驗證需要)
- **閉環測試(2026-12-19 使用者討論)**:情境測試加「遠端 PLC」執行後端 —— 同一份情境 JSON 經 OPC UA 在 **S7-1200 實機**(使用者有 OPC UA)或 **CODESYS Control Win**(使用者已安裝;腳本匯入 PLCopen XML、編譯、下載)上執行。限制:實機的 `%I` 每週期被實體輸入覆蓋 → 匯出時產生「測試模式」輸入對應層;外部連線與掃描週期不同步 → 不變式只能抽樣,逐週期判定仍以虛擬 PLC 為準;一般版 PLCSIM 沒有公開 API(PLCSIM Advanced 的 API 不支援 S7-1200,需以使用者版本確認)。
(U3b、U6、U7、U14–U19、H0–H6 已於 2026-12-08 併入 v1.0 階段 E)
- [ ] GX Works3 標籤陣列型別改為 MELSEC 寫法 `Word [Signed](0..9)`(待實機確認後)
- [ ] GX Works3 / Sysmac 自訂 FUNCTION / FUNCTION_BLOCK 匯出
- [ ] 自訂 FUNCTION → L5X(提升為 AOI 並把運算式內呼叫拆成暫存實例)
- [ ] VAR_GLOBAL → SCL 全域 DB / L5X controller 標籤 / GX・Sysmac 全域表
- [ ] 從外部讀取 FB 陣列成員元素 `fb.arr[i]`(與 `x := fb.arr` 一起做)
- [ ] 具型別字面值寬度(`ROL(BYTE#16#81, 1)` 目前依數值取 16 位元)、`LTOD`/`LDATE`/`LDT`、LTIME ns 解析度(A2b 剩餘)
- [ ] GX Works3 點位表 IEC 位元位址 → X/Y 裝置(依機種選 8/16 進位)
- [ ] STRUCT 欄位為 ARRAY OF STRUCT
- [ ] FB 實例陣列「展開成獨立實例」匯出(給 IEC 第 2 版平台 OpenPLC / matiec 與 GX Works3 / Sysmac):宣告展開為 `ax_1…ax_n`,常數索引直接改名,變數索引(FOR 迴圈內 `ax[i](...)`、`ax[i].Done`)需展開迴圈或改成 CASE 分派(E3b 評估:寫法與副作用規則複雜,v1.0 以明確拒絕 + 手冊說明處理;交叉驗證的 `matiec_st` 為手動展開範例)
- [ ] ARRAY OF STRUCT 整體傳遞/賦值、`ARRAY[*]` 可變長度 VAR_IN_OUT
- [ ] FB VAR_OUTPUT 陣列整體讀出 `x := fb.arr`
- [ ] LLM 回應 token 級串流(各 provider 的 stream API,邊產生邊顯示程式碼)
- [ ] `spec draft`:LLM 回覆不是合法 JSON 時自動重試一次(2026-12-24 `gemini-2.5-flash` 5 次中 1 次;目前顯示錯誤,重按即可)
