# 測試報告 E3a(U16):功能塊實例陣列 — 虛擬 PLC、檢查器、外部名稱

日期:2026-12-10

來源:使用者大型多軸設備實測回饋 U16(多軸 / 多泵 / 多工站需要 `ARRAY[1..4] OF FB_Axis`、`ARRAY OF TON`;
原本 `ax[i](...)` 報「is not a function block instance」,讀 `t[0].Q` 報「TON element has no member Q」)。
E3a(本次)完成虛擬 PLC、檢查器、外部名稱(讀值 / 強制 / 快照 / 情境 / CLI / Web I/O 面板與波形)與 U12 安全 lint;
各廠牌匯出(SCL 多重背景陣列、L5X、GX / Sysmac 說明)在 E3b。

## 實作內容

### 虛擬 PLC(`plc_st/interpreter.py`)
- 宣告 `ARRAY[..] OF <標準 FB 或自訂 FB>` 建立 `FBArray`:每個元素是獨立實例(各自保留計時器、邊緣偵測、內部變數),列優先存放。
  一維 / 多維、界限可用 VAR CONSTANT;給初值 → 明確錯誤(本工具不支援 CODESYS 的實例陣列初值)。
- 呼叫 `ax[i](...)`、`g[r, c](...)`,讀寫成員 `ax[k + 1].done`、`ax[2].go := TRUE`(先寫輸入再無參數呼叫,輸入值保留)。
  索引每次求值;超出範圍、索引個數不對、`ax(...)` 沒加索引、對單一實例加索引 → 執行期錯誤(帶行號)。
- 自訂 FB 內的實例陣列、VAR_GLOBAL 實例陣列(FB 內直接存取)、RETAIN:暖啟動時逐元素保留 FB 內 RETAIN 變數、冷啟動全部回初值。
- 共用的成員存取 `_fb_ref` / `_fb_get` / `_fb_set`(單一實例與陣列元素同一路徑)。

### 外部名稱
| 介面 | 支援 |
|---|---|
| `get()`(情境 expect / observe、不變式、CLI) | `ax[2].busy`、`t[0].ET`、`g[1,2].CV`(空白不影響) |
| `set_input()`(情境 set、CLI `--set`、批次事件、UI 強制) | FB 輸入 `ax[3].MoveTime=T#3s`(TIME 字串、列舉名稱依成員型別轉換);單一實例 `t.PT` 也可以 |
| `snapshot()`(CLI run 輸出欄、Web I/O 面板、波形) | 每個實例陣列元素的**純量輸出**:`ax[1].Busy`、`tm[0].Q`、`tm[0].ET`;每個陣列最多前 64 個元素(`FB_SNAPSHOT_MAX`,讀值不受限) |
| `member_info()`(Web `_meta`) | 成員宣告型別(列舉顯示列舉名稱)與區段;FB 輸出標 `section: output`、`fb: true` → I/O 面板以燈號顯示、`/api/sim/step` 拒絕強制 |

單一 FB 實例的輸出(`t.Q`)**不**自動加入快照:既有程式的 I/O 面板與波形欄位完全不變(單一實例的輸出通常已指派給程式變數)。

### 檢查器(`plc_st/checker.py`)
| 寫法 | 訊息 |
|---|---|
| `tm[4](...)`(界限 0..3) | error:`array index 4 out of range [0..3] for tm` |
| `tm(...)` | error:`tm is an array of TON; call one element: tm[i](...)` |
| `tm[1, 2](...)` / `tm[TRUE](...)` | error:索引個數 / 索引不是整數 |
| `x[1](...)`(x 是 INT 陣列) | error:`call target x[1] is not a function block instance (x is ARRAY OF INT)` |
| `tm[0].QQ` / `tm.Q` | error:`TON has no member QQ` / `tm is an array of TON; use tm[i].Q` |
| 讀寫成員卻從未呼叫(陣列與單一實例) | warning:`function block instance t1 (TON) is used but never called — its outputs never update`;VAR_GLOBAL / VAR_EXTERNAL / VAR_IN_OUT 實例可能在別處呼叫,不檢查 |

自訂 FB 型別名稱在訊息中改用宣告時的大小寫(`FB_Axis`,原本顯示 parser 轉成的 `FB_AXIS`)。

### U12 安全 lint(`plc_st/safety_lint.py`)
「計時器 / 邊緣偵測 / 計數器只在分支內呼叫」規則支援實例陣列:以元素呼叫 `t[i](...)` 判斷;**FOR 迴圈逐一呼叫是正常寫法,不算分支**
(單一實例維持原規則);只在 IF / CASE 內呼叫 → warning `safety: TON tStep[i] is only called inside IF/CASE branches …`;
每條路徑都呼叫或有 `t[i](IN := FALSE)` 重設 → 不報;含計時器的自訂 FB 實例陣列同樣檢查。

### 順手修正的既有缺陷
- **標準 FB 成員寫入靜默新增欄位**:`t.FOO := 1` 原本在 TON 實例上新增一個沒有作用的欄位 → 明確錯誤 `TON t has no member FOO`;
  寫入時依成員型別截斷(與呼叫參數一致)。讀不存在的成員原本丟 Python `KeyError` → `STError`。
- **Web 批次事件不能寫陣列元素**:`2:x[1]=true` 被判為「事件格式錯誤」(名稱只接受 `[\w.]+`)→ 可寫 `x[1]`、`ax[3].MoveTime`。
- 執行期錯誤訊息的呼叫目標原本印出 Python tuple(`('index', ('var', 'ax'), …) is not a function block instance`)→ `ax[i]`。
- **`tests/ui_a2a.js` 競態**(PR #86 的 CI 抓到):第一次按「單步」後只等 I/O 面板出現(面板在啟動回應時就以週期 0 的值建好)就讀 `seg` / `speed` / `lot`,單步回應較慢時讀到初值 → A2a-04–07 失敗。以 Playwright 把 `/api/sim/step` 回應延遲 800 ms 可穩定重現(修正前 7/11、`seg=0`),改為等 `#simclk` 顯示週期 1 再讀值後 11/11;`tests/ui_e3a.js` 的單步也改為等週期變化而非固定延遲。

### 範例
`examples/fb_array_axes.st`(四軸定位,自行撰寫的匿名範例):`ax : ARRAY[1..4] OF FB_Axis`,FB 內兩個 TON(模擬移動時間、看門狗),
FOR 迴圈每週期呼叫四軸;情境 `examples/fb_array_axes.scenario.json` 7 步、2 條不變式(含 `ax[3].Fault`)、observe `ax[3].Busy`,
以強制 `ax[3].MoveTime := T#3s` 模擬第 3 軸卡住 → 看門狗 1 s 後故障 → 全部停止 → 復歸 → 再啟動全部到位。
靜態檢查 0 錯 0 警告;`tools/ci_examples.py` 25 支範例、5 個情境全部通過。

## 測試結果

### 單元測試(`tests/test_e3a.py` 25 項)
| 類別 | 項目 |
|---|---|
| 虛擬 PLC(7) | TON 陣列各元素獨立(不同 PT)、自訂 FB 陣列 + FOR + 運算式索引、先寫輸入再無參數呼叫、二維 CTU 陣列 / FB 內 R_TRIG 陣列 / VAR_GLOBAL 實例陣列、執行期錯誤(行號、5 種寫法)、宣告錯誤、暖 / 冷啟動 RETAIN |
| 外部名稱(5) | get / set_input / snapshot / member_info 與錯誤訊息、列舉成員(set 名稱、情境 actual_text)、快照上限 64、CLI run(欄位含 `ax[4].Fault`、`--set ax[2].MoveTime`)與 test、Web `_meta` / 拒絕強制輸出 / `/api/run` 事件 |
| 情境(4) | 範例 7/7、**變異:迴圈內固定呼叫 ax[1]** 必須失敗、**變異:故障只看第 1 軸** 必須失敗、元素成員不變式與 `probe_late`(deepcopy 含實例陣列) |
| 檢查器(4) | 範例 0 訊息、12 種錯誤寫法、從未呼叫(4 個正例;全域實例與有呼叫者不報)、examples/ + 30 題參考解無新訊息 |
| U12(4) | FOR 迴圈 / 逐一呼叫不報、CASE / IF 內報、重設呼叫或全路徑呼叫不報、含 TON 的自訂 FB 陣列 |
| matiec(1) | 記錄 `iec2c` 拒絕 `ARRAY OF TON`(`invalid item data type in array specification`) |

全部單元測試:**965 項通過**(matiec 已建置,0 略過;E2b 時 940 項)。

### matiec 交叉驗證(`tests/differential/cases_e3.py` +2 支,共 84 支)
matiec 依 IEC 第 2 版,**不接受 FB 實例陣列**(第 3 版才加入;todo 原本寫「matiec 支援 FB 陣列」有誤,已更正)。
因此每支案例另附 `matiec_st`:把實例陣列手動展開成獨立實例(`ax_1, ax_2, ax_3 : FB_Axis`、迴圈展開、運算式索引改成 IF),
虛擬 PLC 跑陣列版、matiec 跑展開版,逐週期比對:
| 案例 | 內容 | 週期 | 結果 |
|---|---|---|---|
| `fb_array_axes` | 自訂 FB 陣列(內含 TON + CTU)、FOR 迴圈呼叫與讀輸出、`ax[pick].done` 運算式索引 | 19 × 11 個觀察值 | 完全一致 |
| `std_fb_arrays` | TON[0..3](不同 PT,含 ET)、TOF[1..2]、R_TRIG[1..3] + 計數、二維 CTU `cu[1, k]` / `cu[k, 1]` | 18 × 13 個觀察值 | 完全一致 |

### 誤報 / 回歸稽核
- 「從未呼叫」與實例陣列相關的新訊息:examples/ 與題庫參考解等 91 支 0 次、`docs/eval_20261206/` 真實 LLM 輸出 203 支 0 次。
- 題庫 `plc-st bench` 30/30;`tools/ci_examples.py` 25 支範例 + 5 個情境全部通過。
- 既有程式的快照欄位不變(單一實例不加欄位),既有 UI E2E 全部通過(見下)。

### UI E2E(`tests/ui_e3a.js`,15 項,CI 已加入)
| # | 內容 |
|---|---|
| 01 | 四軸範例靜態檢查 0 錯 0 警告 |
| 02–03 | `ax[5]` 索引超出範圍、`ax(...)` 未加索引、`ax[1].Moving` 成員不存在 → error(行號正確) |
| 04 | U12:`tStep[i]` 只在 CASE 內呼叫 → safety warning;FOR 迴圈的 `tAll` 不報 |
| 05 | 讀 `tNever[1].Q` 但從未呼叫 → warning |
| 06–08 | I/O 面板自動列出 `ax[1].Busy` … `ax[4].Fault` 12 個燈號(BOOL、不可強制);按啟動後 `ax[1].Busy`、`Q_Busy` 亮 |
| 09 | API:強制 FB 輸出被拒絕、強制 FB 輸入 `ax[2].MoveTime` 可以;meta `section=output`、`fb=true` |
| 10 | 批次事件 `2:ax[3].MoveTime=T#3s`:波形 `ax[1].InPos` 第 33 週期到位、`ax[3].Fault` 與 `Q_Fault` 第 103 週期同時變 TRUE、全部停止 |
| 11–12 | 範例情境 7/7 步、21 項檢查通過;表格顯示 `ax[2].Busy=TRUE`、`ax[3].Fault=TRUE` |
| 13 | 期望值改錯 → FAIL 指出 `ax[1].Fault` |
| 14 | 情境寫到 `ax[7]` → `array index 7 out of range [1..4] for ax` |
| 15 | 全程無 JS 例外 |

全部 UI E2E:**26 套 458/458 PASS**(E2b 時 25 套 443 項;ui_e2e 130/130、ui_m40 19/19、ui_d2 31/31 等既有套件不受影響)。

截圖(`docs/screenshots/e3a/`):
| 檔案 | 內容 |
|---|---|
| `01_check_fb_array_errors.png` | 索引超出範圍 / 未加索引 / 成員不存在的 error |
| `02_lint_fb_array.png` | U12 實例陣列 safety warning 與「從未呼叫」warning |
| `03_sim_io_fb_array.png` | I/O 面板自動列出每軸輸出燈號 |
| `04_wave_fb_array.png` | 批次波形:第 3 軸卡住 → 看門狗故障 → 全部停止 |
| `05_scenario_pass.png` | 範例情境 7/7 |
| `06_scenario_fail_element.png` | 期望值錯誤時指出元素名稱 |

## 限制 / 待做
- **匯出(E3b)**:目前 5 種格式原樣保留 `ARRAY[..] OF FB` 宣告與呼叫,尚未逐家確認(TIA 需多重背景、Logix 的 TIMER 陣列不能這樣呼叫、
  GX / Sysmac 規則待查)。E3b 會逐家轉換或明確拒絕,並補實機驗證清單項目。
- 不支援:實例陣列初值、巢狀成員外部讀取 `ax[1].tMove.ET`、把實例 / 實例陣列當參數傳遞(v1.1 backlog)。
- IEC 第 2 版編譯器(matiec / OpenPLC)不支援 FB 實例陣列;要在 OpenPLC 執行需手動展開(E3b 評估是否提供展開輸出)。
- LLM 金鑰:本次排程環境 `OPENAI_API_KEY`、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY` 都沒有設定,未做真實評測(本項目不涉及 prompt)。
