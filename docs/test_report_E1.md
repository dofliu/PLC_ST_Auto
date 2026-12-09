# 測試報告 E1(= D2d):工控安全 lint + Gemini 預設模型 + 非安全等級提示

日期:2026-12-09

來源:使用者以真實大型多軸設備設計書實測(2026-12-08 回饋 U9–U20)。單軸簡化版在 Web UI 已「靜態檢查 0 錯 / 0 警告、
情境 10/10 通過」,工程師逐行審查後仍判定**不能上機**。本項把其中三種可以靜態判斷的危險寫法做成檢查規則,並處理兩個小修正。
(repo 為公開,以下只用自行撰寫的最小重現,不含原始文件內容。)

## 修正內容
| 編號 | 問題 | 修正 |
|---|---|---|
| **U11** CASE 永假分支(error) | `CASE st OF 40:` 分支內寫 `IF st = 110 THEN …`(原意:從 110 狀態啟動時先解除機構鎖定)。進入 40 的分支時 `st` 一定是 40,條件永不成立 → 實機從 110 啟動時沒有解鎖就動作,會損壞機構 | `plc_st/safety_lint.py` `_CaseLint`:分支標籤(含範圍 `10..50`、多標籤 `10, 20`、VAR CONSTANT)都能在編譯期求值時,依執行順序走訪分支內敘述,找出 `sel = k` / `sel <> k`(含左右對調、`EQ`/`NE` 函式、指派右側、巢狀 IF/CASE/FOR)。`=` 且 k 不在標籤內 → 永遠 FALSE;`<>` 且 k 不在標籤內 → 永遠 TRUE;單一標籤分支內 `sel <> 自己` → 永遠 FALSE;ELSE 分支內比對其他分支的標籤同理。**error**,訊息以 `safety:` 開頭,會回饋 LLM 修正。<br>**不報**(寧可漏報):比對前分支內可能改寫了選擇子(直接指派、FB `=>` 輸出、自訂 FB/函式的 VAR_IN_OUT、呼叫選擇子所屬的 FB 實例 `CASE ax.State`、選擇子是全域或 VAR_IN_OUT 時呼叫任何自訂 POU)、迴圈內任何位置改寫、`RETURN` 之後、比對對象不是常數、標籤不是常數(列舉在 E2 處理)。ELSIF 條件依 IEC 語意以進入 IF 前的值判斷(前一分支的指派不影響) |
| **U12** 分支內才呼叫的計時器(warning) | `TON`/`TOF`/`TP`/`CTU`/`CTD`/`R_TRIG`/`F_TRIG` 只寫在 CASE/IF 分支內 → 跳離狀態後 IN 沒被清成 FALSE,ET/Q 停在舊值,下次進入同一狀態會**立刻到期**;邊緣偵測漏掉或補發邊緣 | `_branch_calls`:實例(含 `LTON`、型別化計數器、**內含計時器/邊緣偵測的自訂 FB 實例**,遞迴判斷)只要有一次呼叫在每條執行路徑都會執行(分支外、IF/ELSE 每個分支都有、CASE/ELSE 每個分支都有、REPEAT 內)就不報;有以 `IN := FALSE`(CLK/CU/CD := FALSE)呼叫的重設也不報(使用者建議的另一種改法)。PROGRAM 與 FUNCTION_BLOCK 本體各自檢查。訊息附兩種改法:`t(IN := <條件>, PT := …)` 每週期呼叫,或離開狀態時 `t(IN := FALSE)`。RS/SR、不含計時器的自訂 FB 不報 |
| **U13** 危險側預設值(warning) | 安全相關 BOOL 輸入初值為 `TRUE`(實測:`I_EStop`、`I_DumpOk`)→ 斷線或沒接線時被當成「正常」 | `is_safety_name()`:名稱依底線/大小寫切字(`I_DumpOk` → i/dump/ok、`EStop` → e/stop → estop),含 EStop/Emergency/Safety/Safe/Permit/Permissive/Ok/Clamped/Engaged/Locked/Interlock/Guard;全小寫複合字(`estopok`、`safetyok`)以前綴判斷。含 Pressed/Active/Fault/Alarm/Trip/Open/Not/Lost… 的名稱 TRUE 代表異常,預設 TRUE 反而是安全側,**不報**;`Unlocked`、`book`、`token` 不會被誤判。適用 `VAR_INPUT`(PROGRAM 與 FB)與 `%I` 位址變數;VAR_OUTPUT 與一般內部變數不報。**點位表預覽**同步提醒(方向 IN 或 `%I` 位址、BOOL、初值 TRUE),顯示「⚠ n 項安全提醒」但不阻擋產生 |
| **U10** | Gemini 預設模型 `gemini-2.0-flash` 已被 Google 下架(HTTP 404) | `DEFAULT_MODELS["gemini"] = "gemini-2.5-flash"`;`/api/version` 回傳各 provider 預設模型,設定頁 Model 欄位的 placeholder 顯示「預設 gemini-2.5-flash」並隨 provider 切換;手冊表格更新 |
| **U20** | 需明示本工具不產生安全等級程式 | 產生頁(LLM 產生卡片)與匯出頁加上「⚠ 非安全等級(Non-Safety-Rated)控制邏輯…ISO 13849 / IEC 61508…」提示;手冊「使用前請先了解」、README 開頭同步 |

### 其他
- **Parser**:IF/CASE 的 AST 附上行號(`("if", 分支, else, [各分支行號])`、`("case", 選擇子, 分支, else, CASE 行號, [各分支行號])`),
  加在 tuple 尾端,既有使用者(虛擬 PLC、檢查器)以索引取值不受影響。
- **System prompt** 加三條規則(計時器/邊緣偵測在分支外每週期呼叫、CASE 分支內不要比對選擇子的其他值、安全輸入預設 FALSE),減少 LLM 一開始就寫出這些模式。
- **修正 prompt**:沿用既有機制,只有 error 會回饋(U11);U12/U13 warning 列在時間軸與問題清單(測試確認 warning 不進修正 prompt)。
- **既有 UI 缺陷修正**:產生完成後 `#genout` 的問題清單沿用 `#chkout` 的 `<button class="iss">`,但樣式只套在 `#chkout`,**帶行號的警告以預設藍色按鈕顯示、文字幾乎看不清楚**
  (原本方言警告也會;這次 safety 警告讓它更常出現)→ 樣式同時套用 `#genout`,E2E 以計算後背景色驗證。

## 誤報稽核(完成條件:題庫參考解與 examples/ 不得誤報)
| 語料 | 數量 | safety 命中 | 判定 |
|---|---|---|---|
| 30 題題庫參考解 `plc_st/benchmark_tasks/*/reference.st` | 30 | 0 | — |
| `examples/**/*.st`(含 `hw_validation/`) | 34 | 1 | `examples/aoi_l5x.st` 第 36 行 warning:`Accum` 實例 `acc` 只在 `IF start THEN` 內呼叫,內含 `Latch` 的 `R_TRIG`。start 為 FALSE 時不呼叫,`R_TRIG` 看不到下降緣,之後再按 start 不會產生上升緣 → **真問題**(該範例的觀察值剛好沒用到 `inner.n`,所以結果不受影響)。範例用途是示範「分支內 AOI 呼叫」的 L5X 轉換(`test_aoi_l5x` 檢查縮排),保留寫法並在該行加註說明 |
| 單元測試中經過 `check()` 的所有程式(含 tests/ 內 .st、各測試內嵌程式) | 796 次呼叫 | 0(扣除 `test_e1` 刻意寫的正例與上列 `aoi_l5x.st`) | — |
| 既有真實 LLM 輸出(`docs/eval_20261206/` gpt-5-mini、gpt-4.1-mini 共 208 段程式) | 208 | 44 項 warning,0 error | 抽查 BM-04 交通號誌(gpt-5-mini):t1–t6 與 r_t1–r_t6 只在「非夜間模式」的 ELSE 分支內呼叫,夜間模式切回時 `t1` 的 ET 可能停在舊值,綠燈提早結束 → **真問題**,正是 U12 描述的情形 |

另以 268 段可解析的程式(repo 內所有 .st、文件與評測 JSON 中的程式碼)執行 `safety_issues()`:0 次例外,合計 0.15 秒;2000 個分支的 CASE 檢查 0.19 秒。

## 測試結果
### 單元測試
```
python -m unittest discover -s tests          (Python 3.13,已裝 lxml,matiec 已建置)
Ran 893 tests — OK                            (D3 時 852 項;新增 tests/test_e1.py 41 項)
python tools/ci_examples.py → 23 支範例、3 個情境;失敗 0
python -m plc_st bench      → 30 題;通過 30,失敗 0
```
`tests/test_e1.py`(41 項):
- `ParserLineTests`(1):IF/ELSIF、CASE 與各分支的行號。
- `FieldReproTests`(2):實測最小重現 → 1 error(第 19 行 `st = 110` 永假)+ 3 warning(I_EStop、I_DumpOk、tMove);依訊息建議改寫後 0 項。
- `CaseAlwaysFalseTests`(19):`=`、左右對調、`EQ()`、指派右側;`<>` 永真、單一標籤 `<> 自己` 永假;自身標籤/範圍內不報;範圍外報;先改寫後不報(直接、巢狀 IF 內);**ELSIF 在前一分支指派後仍報**(IEC 語意);比對後改寫則之後不再判斷;迴圈內改寫不報、無改寫報;非常數比對不報;VAR CONSTANT 標籤與比對值;ELSE 分支;FB `=>` 輸出、VAR_IN_OUT 改寫不報、傳別的變數仍報;選擇子為 FB 成員 `ax.State`(呼叫 `ax()` 後不報);全域選擇子 + 呼叫會改寫全域的 FB 不報;FB 本體內巢狀 CASE;RETURN;**generate 修正 prompt 帶 U11 error、不帶 U12 warning,warning 仍在結果內**。
- `BranchTimerTests`(7):TON/R_TRIG/F_TRIG/CTU 只在分支內 → 4 項(行號正確);分支外有呼叫、IF/ELSE 與 CASE/ELSE 每條路徑都呼叫 → 不報(少 ELSE 仍報);`t(IN := FALSE)` 重設 → 不報;SR、不含計時器的 FB 不報;**內含計時器的巢狀自訂 FB**(Axis → Inner → TON)只在分支內 → 報;FB 本體內的計時器。
- `SafeDefaultTests`(4):13 個應判定為安全名稱、12 個不應判定(EStopPressed、SafetyFault、Unlocked、GuardOpen、book、token…);VAR_INPUT 與 `%I` 位址報、VAR_OUTPUT/內部變數/預設 FALSE/無初值不報;FB VAR_INPUT(訊息含 `of Axis`、行號);點位表預覽 2 項提醒(含 `%I` 位址列),OUT 列不提醒,錯誤數 0。
- `CorpusNoFalsePositiveTests`(2):30 題參考解 0 項;examples/ 只有判定過的 `aoi_l5x.st` 第 36 行。
- `ConfigTests`(3):Gemini 預設 `gemini-2.5-flash` 且 URL 使用該模型;`/api/version` 的 `default_models`(不含 mock);system prompt 含三條規則。
- `NonSafetyNoticeTests`(2):UI 兩處提示(`#gensafe`、`#expsafe`)、手冊與 README 都有 Non-Safety-Rated 與 ISO 13849。

### UI E2E(`tests/ui_e1.js`,18 項;本機假 Claude 端點,不呼叫真實 API)
```
18/18 PASS
```
| # | 項目 |
|---|---|
| 01–06 | 實測重現:狀態列「✘ 檢查 1 錯 / 3 警告」;問題清單顯示 U11 error(第 19 行)、U12 warning(第 23 行,含兩種改法)、U13 warning(第 3、4 行);行號欄 19 標紅、3/4/23 標黃;點錯誤跳到第 19 行 |
| 07 | 依建議改寫後 0 錯 0 警告 |
| 08–10 | 產生:初稿 ✘ 1 錯 · 3 警告 → 第 1 輪修正通過(仍 3 警告);修正 prompt 含 safety error、不含 warning;system prompt 含工控安全規則 |
| 11、11b | 產生頁「非安全等級」提示;產生結果的警告清單以文字樣式顯示(背景透明)、不超出卡片寬度(既有缺陷修正) |
| 12 | 匯出頁「非安全等級」提示 |
| 13 | 點位表預覽「⚠ 2 項安全提醒」(I_EStop、`%IX0.3` 的 GuardLocked),仍可轉成 VAR 宣告 |
| 14–15 | Provider 選 gemini 時 Model 欄顯示「預設 gemini-2.5-flash」,切到 openai 變「預設 gpt-4o」 |
| 16–17 | 手機 390px 提示可讀、無水平捲動;無 JS 例外 |

截圖(`docs/screenshots/e1/`):
- `01_safety_lint.png`:實測重現的三種訊息與行號標記
- `02_generate_repair_notice.png`:產生結果(警告清單修正後)、非安全等級提示、修正時間軸
- `03_export_notice.png`:匯出頁提示
- `04_tag_preview_warn.png`:點位表預覽安全提醒
- `05_gemini_default_model.png`:設定頁 Gemini 預設模型
- `06_mobile_notice.png`:手機寬度

### 既有 UI E2E 回歸(23 套,含本次)
```
a2a 11/11  a2b 11/11  c1 11/11  c2 9/9  c3 12/12  c4 11/11  d1 8/8  d2 31/31  d2b 15/15  d3 11/11  e1 18/18
e2e 130/130  m34 18/18  m35 9/9  m36 9/9  m37 7/7  m38 10/10  m39 14/14  m40 19/19  m41 8/8  m42 9/9  m43 11/11  ui8 22/22
合計 414/414
```
(`ui_m35` 的 `aoi_l5x.st` 檢查結果現在多 1 項 safety warning,該測試只要求沒有 error,仍通過。)

## 未做 / 限制(誠實說明)
- **真實 LLM 評測未執行**:本次排程環境沒有設定 `OPENAI_API_KEY`(12/06 時可用)、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY`,
  原本要以 gpt-5-mini 跑 BM-04/13/16 比較 system prompt 新規則前後的差異,指令啟動即因缺金鑰結束。**不以 mock 結果代替**;
  system prompt 的效果留待 E5(依 Profile 注入方言規則)有金鑰時一併評測。
- 既有評測結果(12/06)中 44 項 U12 warning 不影響當時的通過判定(判定看 error);若重跑,U11 error 會讓含永假分支的答案判為未通過(預期行為)。
- U11 只判斷 `=`、`<>`;`<`、`>` 等關係運算與列舉標籤(E2)尚未處理。U12 不處理 FB 實例陣列(E3)。
- U13 以名稱判斷,命名不含上述字(例:中文拼音、`X12_3`)的安全輸入抓不到;規則只是輔助,不能取代人工審查。
- **待實機**:無(本項為靜態規則,不涉及匯入格式)。
