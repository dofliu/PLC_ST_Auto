# 測試報告 E8a(U17):多 POU 工作區(後端)

日期:2026-12-12

來源:使用者大型多軸設備實測回饋 U17 —— 一次叫 LLM 寫完整支多軸程式,錯誤多、修正慢、無法分辨哪一段出錯;
system prompt 也硬性要求「exactly one PROGRAM」,LLM 不能把重複的軸 / 泵 / 工站邏輯寫成 FUNCTION_BLOCK。

完成條件(todo.md 階段 E8a):system prompt 允許 FUNCTION_BLOCK / FUNCTION + PROGRAM;「先逐一產生並驗證 FB,再由主程式組裝」的流程
(CLI / API:POU 清單、每個 FB 各自 check、可選 FB 單元情境;主程式產生時把已驗證 FB 的介面放進 prompt,且不得重寫 FB 本體);
多 POU 原始碼合併後 check / 模擬 / 匯出維持現有行為。UI POU 分頁留給 E8b。

## 實作內容

### 解析順序(`plc_st/parser.py`)
- **END_PROGRAM 之後可再定義 FUNCTION_BLOCK / FUNCTION / TYPE / VAR_GLOBAL**(原本報 `syntax: expected eof, got 'FUNCTION_BLOCK'`)。
  IEC 沒有規定 POU 順序,LLM 先寫 PROGRAM 再寫 FB、多個檔案合併都會遇到;語意與寫在前面完全相同(情境逐步結果相同)。
- 兩個 PROGRAM 明確報錯:`only one PROGRAM is supported per source (call the other logic as a FUNCTION_BLOCK instance from one PROGRAM)`。

### 工作區模組(新增 `plc_st/workspace.py`)
| 函式 | 說明 |
|---|---|
| `split(src)` | 以 `lexer.scan()` 依頂層關鍵字切出 TYPE / VAR_GLOBAL / FUNCTION / FUNCTION_BLOCK / PROGRAM,每段含前置註解,所有段落接起來 = 原文(不遺失任何文字,含 `END_TYPE;`、檔尾註解);TYPE 區塊列出所有定義的型別名稱;POU 外的敘述、缺少 END_xxx 明確報錯 |
| `normalize(src)` | 穩定的相依排序(被引用的 FB / FUNCTION / TYPE 在前、PROGRAM 最後);**順序已正確時回傳原物件(原文不變)**;沒有 POU 的舊寫法不動 |
| `merge(sources)` | 多個檔案 / 片段 → 一份原始碼(版面:TYPE → VAR_GLOBAL → FB / FUNCTION(相依排序)→ PROGRAM);同名定義在兩處(訊息列出兩個檔名)、超過一個 PROGRAM、POU 外的敘述(附檔名與行號)明確報錯 |
| `interface(src, name)` | FB / FUNCTION 的介面原文:前置說明註解 + 標頭(FUNCTION 含回傳型別)+ VAR_INPUT / VAR_OUTPUT / VAR_IN_OUT 區段(含初值與行內註解)+ END_xxx;**不含內部變數與本體** |
| `harness(src, name)` | 單元測試外殼:原始碼中的 PROGRAM 換成同行數的空行(**FB 行號不變**),檔尾加 `PROGRAM Test_<name>`:FB 的 VAR_INPUT / VAR_OUTPUT 原文成為程式的輸入 / 輸出、VAR_IN_OUT 成為程式變數、實例每週期以同名參數呼叫;FUNCTION 的回傳值放在輸出 `result`;與 FB 成員同名時改用 `uut1` / `result1` |
| `generate_pou(...)` | 單一 POU 的產生 → check(+ 單元 / 整合情境)→ error 回饋修正(同 `generate_checked`) |
| `generate_workspace(...)` | 依計畫逐一處理 POU,已驗證 POU 以介面提供給後續 POU;任何一個驗證失敗就停止;全部通過後合併並 check |

**LLM 回覆的處理**(`_select`):只保留本次要求的 POU 與 LLM 新增的輔助定義(例如自己需要的 TYPE / 輔助 FB);
**重寫已驗證 POU → 丟掉並保留已驗證版本**(warning:`the answer redefined verified FUNCTION_BLOCK FB_Latch; the verified version is kept …`);
FB 步驟多寫的 PROGRAM 丟掉(warning);缺少目標 POU → error `the answer must define FUNCTION_BLOCK FB_Latch ... (it contained: PROGRAM Main)` 回饋修正。

**檢查方式**(`evaluate_pou`):本次 POU 在前、已驗證 POU 接在後面一起 check(**行號與 LLM 寫的程式碼相同**);
已驗證範圍內的 warning 不重複列出,error 標示 `(in the verified POUs, line 6) …`;check 沒有 error 才跑情境
(FB / FUNCTION 用單元測試外殼,PROGRAM 用整合情境),不符的步驟以 error 回饋。

### Prompt(`plc_st/llm.py`)
- `SYSTEM_PROMPT` 第一行改為 `{output}`:單一程式產生(`OUTPUT_RULE`)改為「一個 PROGRAM;邏輯重複(軸、泵、工站)時**可以先定義 FUNCTION_BLOCK / FUNCTION**,
  以實例或實例陣列呼叫;PROGRAM 在最後且只有一個」。其餘規則、可攜性規則與 E5 平台規則不變。
- 工作區單一 POU:`Output exactly one complete FUNCTION_BLOCK FB_Pump ... END_FUNCTION_BLOCK …`、「不寫 PROGRAM、不使用點位表直接位址,I/O 一律走參數」;
  PROGRAM:「已驗證 POU 會自動加入:宣告實例並呼叫,never redefine, copy or rewrite them」。
- user prompt:`Verified POUs (already implemented and tested; use them as they are, do NOT redefine them)` + 介面程式碼區塊;
  **點位表只給 PROGRAM**;`Requirement for FUNCTION_BLOCK FB_Pump:`。修正 prompt 改為「output the complete corrected FUNCTION_BLOCK」。
- `extract_st(text, kind)`:沒有程式碼區塊時從第一個 POU 關鍵字取到最後一個 END_xxx(原本只取 PROGRAM..END_PROGRAM,PROGRAM 前的 FB 會被丟掉);
  **FB 與 PROGRAM 分成多個程式碼區塊回答時合併所有含 POU 的區塊**(第一個區塊已完整則照舊);截斷判斷依要求的 POU 種類。
- 單一程式產生時**只回答 FB、沒有 PROGRAM**(check 會當成空的主程式而通過)→ error `the answer has no PROGRAM ... END_PROGRAM (it only defined: FB FB_Latch)` 回饋修正。
- Mock provider(離線示範):工作區模式產生單一 FB(自保持)/ FUNCTION;主程式宣告並呼叫已驗證 FB;單一程式模式輸出與之前相同。

### 匯出(`plc_st/export.py`)
`export()` 先 `normalize()`:PROGRAM 在前的原始碼,SCL 也是 `FUNCTION_BLOCK "FB_Valve"` 在 `"Main_FB"` 之前(TIA 要求被呼叫的區塊先定義),
輸出與 FB 在前的原始碼完全相同。順序已正確時原文不變 → **既有範例 / 題庫 / 探測程式的所有匯出結果不變**(測試逐一確認 `normalize(src) is src`)。

### 介面
- **CLI** `plc-st workspace FILE.json [--provider … --model … --max-rounds N --index IDX --price IN,OUT --out-dir DIR --json -o merged.st]`:
  ```
  [1/3] ✔ TYPE E_Tank(既有程式)· check 0 error / 1 warning
  [2/3] ✔ FUNCTION_BLOCK FB_Valve(既有程式)· check 0 error / 0 warning · 單元情境 PASS 8/8
  [3/3] ✔ PROGRAM Main(既有程式)· check 0 error / 0 warning · 整合情境 PASS 6/6 · CASE 4/4(100%)
  工作區完成:3 個 POU 已驗證,合併 86 行 → tank.st
  ```
  失敗時 `[2/3] ✘ FUNCTION_BLOCK FB_Valve …` + 問題清單 + `工作區中止:FB_Valve 驗證未通過(修正輪數用完),後續 POU 未產生`(exit 1、不輸出程式碼)。
  所有 POU 都給 `file` 時不呼叫 LLM。
- **CLI** `plc-st test FILE SCENARIO --pou FB_Valve`(FB / FUNCTION 單元情境)、`plc-st merge A.st B.st … [-o out.st]`(合併 + check)。
- **Web API**(E8b UI 使用):`/api/generate`(含串流)加 `pou_kind` / `pou_name` / `verified` → 只產生一個 POU(回傳 `scenario` 摘要);
  `/api/workspace/generate`(整個工作區,非串流)、`/api/workspace/merge`(合併 + check + 每個 POU 的種類 / 名稱 / 行號 / 介面)、`/api/test` 加 `pou`。
- **工作區 JSON**:`pous: [{kind: fb|function|program|type, name, file|code|requirement, scenario}]`、`profile`、`tags`(只給 PROGRAM)、`max_rounds`;
  計畫驗證:PROGRAM 最多一個且在最後、名稱為識別字且不重複、TYPE 必須給程式碼、未知欄位明確報錯。

### 範例 `examples/workspace/`(儲槽轉送站,自行撰寫)
- `types.st`:`E_Tank : (IDLE, FILL, DRAIN, FAULT)`;`fb_valve.st`:電動閥(開閥命令、全開 / 全關極限開關、動作逾時警報保持、卡住時復歸無效);
  `fb_valve.unit.json`:8 步單元情境;`main.st`:兩個 FB_Valve 實例 + 列舉狀態機;`main.scenario.json`:4 條設備回授規則(E7)、
  互鎖不變式、進料閥故障注入 → 逾時故障 → 修復復歸,6 步、CASE 4/4。
- `tank_ws.json`(全部給檔案,CI 驗證)、`tank_llm.json`(FB_Valve 與 Main 給需求,LLM 版)。
- `tools/ci_examples.py` 新增 `examples/*/*_ws.json` 工作區驗證(每個 POU check + 情境,合併後 PLCopen XSD)。

## 測試結果

### 單元測試 `tests/test_e8a.py`(37 項)
| 類別 | 項目 |
|---|---|
| 解析順序 | PROGRAM 在前、FB / TYPE 在後 check 相同且情境逐步結果 / 覆蓋率相同;兩個 PROGRAM 報錯;END_PROGRAM 後的 VAR_GLOBAL |
| split / normalize / merge | 切分種類 / 名稱 / 行號、接回 = 原文;POU 外敘述與缺 END 報錯;**既有 28 支範例 + hw_validation 探測程式 + 30 題參考解 normalize 原文不變**;FB 相依重排、冪等;merge 版面、輸入順序無關、4 種錯誤訊息;PROGRAM 在前的 SCL / PLCopen 匯出與 FB 在前相同 |
| interface / harness | 介面不含內部變數與本體、FUNCTION 回傳型別、TYPE 原文;外殼保留 FB 行號;FB / FUNCTION / VAR_IN_OUT / 名稱衝突;範例 FB_Valve 8/8 與 **3 個故意改錯的變異全被單元情境抓到** |
| Prompt | 預設 system prompt 允許 FB;FB / PROGRAM 步驟的輸出規則、已驗證 POU 只給介面、點位表只給 PROGRAM、平台規則照常注入;`extract_st` 無程式碼區塊 / 多個程式碼區塊 / 截斷;單一程式只回答 FB → error 修正;mock 單一程式輸出不變 |
| 逐一產生 | FB 修正輪(修正 prompt 含錯誤與 FUNCTION_BLOCK);單元情境不符回饋;缺目標 POU + 多寫 PROGRAM;**主程式重寫已驗證 FB → 保留已驗證版本**(情境用的是已驗證版本);LLM 新增的輔助 FB 保留;已驗證範圍的 error 標示 |
| 工作區 | 全部給程式碼(事件順序、合併結果、覆蓋率);LLM 流程與**驗證失敗即停止**(主程式不呼叫 LLM);`tank_llm.json` 流程(腳本回覆,非 LLM 評測);mock 工作區;計畫驗證 9 種錯誤 |
| CLI / Web | `workspace` 範例輸出、`--json` / `--out-dir`、FB 情境失敗中止 exit 1;`merge` 與重複定義;`test --pou` 與名稱錯誤;mock 工作區;`/api/workspace/merge`、`/api/test` pou、`/api/generate` 單一 POU(FB → 主程式)、`/api/workspace/generate` |

### 全專案回歸
| 項目 | 結果 |
|---|---|
| 單元測試 | 1139 項通過(6 項略過 = 本機未建置 matiec 的交叉驗證,CI differential job 會執行) |
| UI E2E(31 套,本次無介面變更,回歸確認) | 31 套 547/547 通過(產生相關的 ui_e5 / ui_d2b / ui_e1 / ui_d2 / ui_e2e / ui_ui8 在最終程式碼上重跑亦全數通過) |
| 題庫 `plc-st bench` | 30/30 |
| 範例 `tools/ci_examples.py` | 28 支範例 + 8 個情境 + 1 個多 POU 工作區,失敗 0 |

### 真實 LLM
本次排程環境 `OPENAI_API_KEY`、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY` 都沒有設定,**未以真實 LLM 執行工作區產生**(不以 mock 代替評測)。
有金鑰時:`plc-st workspace examples/workspace/tank_llm.json --provider openai --model gpt-5-mini -o tank.st`,
並以 `plc-st eval` 比較 system prompt 改為允許 FB 前後的 44 題通過率(單一程式產生的規則只多了「可以先定義 FB」一句)。

## 限制與後續
- E8b:UI POU 分頁(建立 / 切換 / 逐一產生 / 單元情境 / 合併預覽),使用本次的 API。
- TYPE 只能給程式碼(LLM 產生的 FB / PROGRAM 可以在回答中自己定義 TYPE,會一起保留)。
- 一份原始碼仍只支援一個 PROGRAM(多個 PROGRAM 的工作需求請寫成 FB 由主程式呼叫);多個 PROGRAM / 工作(task)排程不在 v1.0 範圍。
- VAR_GLOBAL 寫在 PROGRAM 內、FB 以 VAR_EXTERNAL 使用時,FB 單元測試外殼沒有那些全域變數(請改寫成頂層 VAR_GLOBAL 或 FB 參數)。
