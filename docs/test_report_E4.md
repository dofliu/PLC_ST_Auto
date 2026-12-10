# 測試報告 E4(U14):CASE 狀態覆蓋率

日期:2026-12-10

來源:使用者大型多軸設備實測回饋 U14 — 單軸簡化版情境 10/10 PASS,但所有情境都從初始狀態出發,
沒有測到「停在 110 狀態時斷電 → 再上電從 110 啟動 → 40」這條最致命的路徑。情境「全部通過」不代表每個狀態都測過,
需要工具直接列出沒走過的狀態。

## 實作內容

### 覆蓋率記錄(`plc_st/coverage.py`、`plc_st/interpreter.py`)
- `VirtualPLC.coverage`:預設 `None`(互動模擬、批次執行不記錄、不影響效能);情境測試時設為 `{}`,
  每次執行 CASE 記下**符合的分支與標籤**(或 ELSE;沒有分支符合且沒有 ELSE 時記下選擇子的值,去重、最多 8 個)。
- 判斷順序與原本相同(依序比對每個分支的每個標籤,第一個符合者執行),只是多記錄命中的是哪一個標籤;
  `test_coverage_does_not_change_execution` 以 30 題參考解 + 範例逐週期比對啟用 / 不啟用的快照完全相同。
- `case_sites(ast)` 靜態列出所有 CASE(程式 → FUNCTION_BLOCK → FUNCTION;含巢狀、IF / FOR / WHILE / REPEAT 內、**從未執行到的分支裡的 CASE**)。
- parser 的 CASE 節點新增第 7 欄「ELSE 所在行」(原本只有 CASE 行與各分支行),UI 點 ELSE 晶片可跳到 ELSE。

### 計算規則
| 項目 | 規則 |
|---|---|
| 覆蓋項目 | 每個標籤一項:`10, 20:` 兩項;範圍 `100..199:` 一項(落在範圍內任一值即涵蓋);有寫 ELSE 時 ELSE 一項 |
| 標籤文字 | 數值、負數、`VAR CONSTANT` 名稱、`K_B..K_C`、`2 * K_A`;列舉一律顯示 `型別#成員`(原始碼寫裸名稱 `RUN` 也顯示 `E_S#RUN`) |
| FUNCTION_BLOCK | 以**程式碼**計算:所有實例(含實例陣列每個元素)合併,任一實例走過即涵蓋;宣告了卻從未呼叫的 FB,其 CASE 全部未覆蓋 |
| 沒有 ELSE | 選擇子出現不屬於任何標籤的值 → `unmatched`(不計入百分比);標籤全是同一列舉時顯示成員名稱,非成員顯示 `7(不是 E_S 的成員)` |
| 沒有 CASE | `total = 0`、`percent = null`;CLI 不印覆蓋率(輸出與 E4 前相同),UI 顯示「程式沒有 CASE 敘述」 |
| 斷電再上電 | 覆蓋率跨 `"restart": "warm"/"cold"` 持續累計(整個情境期間) |

### 介面
- **情境 API**:`run_scenario_full(source, spec)` → `{"steps", "coverage"}`;`run_scenario_detail` / `run_scenario` 回傳格式不變(題庫、評測、`generate --scenario` 不受影響)。
  新增 `failures(steps)` 共用(CLI、Web 原本各寫一份)。
- **CLI** `plc-st test`:結果後印 `CASE 覆蓋率 5/7 個標籤(71.4%)` 與每個有缺口的 CASE 一行
  `⚠ 未覆蓋狀態:clamp_resume 第 46 行 CASE st:E_Clamp#RESUME, E_Clamp#ALARM`;
  `--require-coverage [PCT]`(預設 100)未達門檻 → `FAIL coverage: 71.4% < 100%`、exit 1(0–100 以外的值明確報錯);
  `--json` 輸出 `passed` / `failures` / `coverage` / `steps`。
- **Web** `/api/test` 回傳 `coverage`;「測試」頁在結果下方顯示「CASE 狀態覆蓋率」卡片:
  徽章 `⚠ 5/7 個標籤 · 71.4%`(100% 時綠色 ✔)、每個 CASE 一列(`clamp_resume 第 46 行 CASE st`,點擊跳到 CASE)、
  每個標籤一個晶片(✔ 走過,提示顯示走過幾次掃描 / ⚠ 未覆蓋,點擊跳到該分支行)、未覆蓋清單與補情境建議、無 ELSE 的未定義值;
  狀態列 pill 帶覆蓋率(`✔ 情境 PASS 6/6 · CASE 71.4%`,PASS 但未滿 100% 時為警告色),toast 提示未覆蓋數;執行期錯誤時隱藏卡片。

### 範例
- `examples/clamp_resume.st`(自行撰寫的匿名範例:夾持移載站,列舉狀態 `E_Clamp` 7 個 + RETAIN 狀態保存;
  上電第一個掃描週期若停在動作中途則先進入 `RESUME` 回安全位置,不直接續跑;逾時與急停進 `ALARM`;計時器在分支外每週期呼叫,安全 lint 乾淨)。
- `examples/clamp_resume.happy.json`:只走正常流程 6 步 → **6/6 PASS,覆蓋率 5/7**(`RESUME`、`ALARM` 未覆蓋)= U14 的實測情形。
- `examples/clamp_resume.scenario.json`:15 步(含移載中 `"restart": "warm"`、夾不到 5 s 逾時、按住啟動不可復歸、急停斷線)+ 2 條全域不變式 → **7/7 = 100%**。
- 既有範例情境:`enum_station` 6/6、其餘 4 個情境的程式沒有 CASE。**30 題題庫參考解**有 CASE 的 10 題(BM-04/11/12/13/16/17/18/24/27/28)情境覆蓋率皆為 100%,
  不需要補步驟;測試固定這個結果(之後改情境不能退步)。

## 測試結果

### 單元測試 `tests/test_e4.py`(24 項)
| 類別 | 內容 |
|---|---|
| 核心(11) | 標籤 / 範圍 / ELSE 與行號、100%、沒有 CASE、無 ELSE 的 unmatched(去重、上限 8)、巢狀 CASE(未執行分支內)、FOR / WHILE / REPEAT / IF 內、列舉標籤與 unmatched 名稱、常數 / 負數 / 運算式標籤、FB 實例陣列合併與未呼叫 FB、FUNCTION、AST 的 ELSE 行 |
| 情境(7) | U14 正常流程 6/6 PASS 但 5/7、完整情境 7/7 且 restart 後累計、happy 檔是完整情境的子集、手冊 8.4 指令輸出與實際執行相同、`run_scenario_detail` 與 `probe_late` 不受影響、啟用覆蓋率不改變執行(30 題 + 範例逐週期快照)、題庫與範例 100% |
| CLI / Web(6) | 印出覆蓋率、`--require-coverage`(100 / 70 / 150 報錯)、失敗時仍印覆蓋率、沒有 CASE 時輸出不變、`--json`、`/api/test` 的 `coverage`(行號、執行期錯誤 400 不含 coverage) |

全部單元測試:**1007 項通過**(983 → 1007;matiec 已建置,0 略過)。

### UI E2E `tests/ui_e4.js`(18 項,CI 已加入)
| # | 項目 |
|---|---|
| 01–06 | 正常流程 6/6 PASS;卡片 `5/7 個標籤 · 71.4%`(黃);CASE 位置;7 個標籤晶片 ✔/⚠ 與行號;未覆蓋提示與補情境建議;pill `✔ 情境 PASS 6/6 · CASE 71.4%`(警告色) |
| 07 | 點「⚠ E_Clamp#RESUME」→ 編輯器選取第 75 行 |
| 08–11 | 完整情境 15/15 PASS、7/7 = 100%(綠)、pill 綠色、晶片提示走過次數 |
| 12 | 沒有 CASE 的程式(motor):「程式沒有 CASE 敘述」、pill 不帶覆蓋率 |
| 13–14 | FB 實例陣列內的 CASE 以 FB 名稱列出(3 實例合併)、無 ELSE 的未定義值 7 |
| 15 | 情境執行期錯誤 → 卡片隱藏 |
| 16–17 | 深色主題;手機 390 px 無水平捲動 |
| 18 | 全程無 JS 例外 |

截圖 `docs/screenshots/e4/`:`01_coverage_partial.png`(正常流程 5/7)、`02_jump_to_uncovered.png`、`03_coverage_full.png`(7/7)、
`04_fb_array_unmatched.png`、`05_coverage_dark.png`、`06_coverage_mobile.png`。

### 回歸
- 全部 UI E2E:**28 套 490/490 通過**(既有 27 套 472 項 + `ui_e4.js` 18 項;含情境測試頁相關的 `ui_e2e.js`、`ui_c1.js`、`ui_e2a.js`、`ui_e3a.js`、`ui_d2.js`)。
- 題庫 `plc-st bench`:30/30;範例 `tools/ci_examples.py`:26 支範例、6 個情境,失敗 0。
- matiec 交叉驗證(單元測試內):84 支,結果不變。
- 手冊 `tests/test_d2.py`(第 12 節指令實際執行比對):通過(motor / BM-02 沒有 CASE,`plc-st test` 輸出仍為 `PASS`)。

## 決定與限制
- **FB 內 CASE 合併所有實例**(不分實例計算):覆蓋率的目的是「每段程式碼的每個狀態都被測過」;
  多軸各自的狀態請用情境 `expect` / `observe` 個別確認(例:`ax[2].st`)。
- 覆蓋率 100% 只表示每個狀態至少進入過一次,**不是**轉移覆蓋率或條件覆蓋率;手冊 8.4 提醒要特別補「每個狀態斷電再上電」、「每個狀態下急停」等異常路徑。
- 只計算 CASE;IF / ELSIF 分支覆蓋率不在 U14 範圍(未列入 v1.0)。
- `generate --scenario`(產生時以情境驗證)與 `bench` / `eval` 目前不顯示覆蓋率(回傳格式不變);若之後要把「未覆蓋狀態」回饋 LLM,另列項目。
