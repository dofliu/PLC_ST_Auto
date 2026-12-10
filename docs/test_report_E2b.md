# 測試報告 E2b(U15):列舉型別 — 方言提示與全格式匯出

日期:2026-12-10

來源:使用者大型多軸設備實測回饋 U15(狀態機要用列舉型別)。E2a(2026-12-09)完成解析、虛擬 PLC、檢查器、情境與 UI;
E2a 期間含列舉的程式只能匯出純 ST,其他 5 種格式明確拒絕。**E2b(本次)**:各廠牌方言提示與 6 種格式全部可匯出,
並證明匯出時的改寫不改變程式行為。

## 實作內容

### 各格式怎麼匯出列舉
| 格式 | 平台對列舉的支援 | 匯出方式 |
|---|---|---|
| PLCopen XML | CODESYS / TwinCAT 有列舉 | 原生 `<dataType><baseType><enum><values><value name value/>…</values><baseType><INT/></baseType></enum>`;型別預設值不是第一個成員時加 `<initialValue>`;變數型別 `<derived name="E_Seq"/>`;程式本體不改。TC6 XSD 通過 |
| Siemens SCL | **TIA Portal 沒有使用者列舉型別** | 宣告改為基底整數型別(`seq : INT`)、引用寫成數值並把名稱留在註解(`seq := 90 (*E_Seq#ALARM*);`、CASE 標籤 `0 (*E_Seq#IDLE*):`、範圍 `20 (*…*)..30 (*…*):`);檔頭 `//` 註解列出對照表 |
| Rockwell L5X | Logix 沒有列舉 | 同上;**無號基底(USINT / UINT / BYTE…)改用 DINT**(Logix 只有有號整數,值放不下時 LINT,再放不下報錯);對照表寫在 MainRoutine 開頭的 `//` 註解;FB → AOI 的參數與區域陣列同樣轉換 |
| GX Works3 | 沒有列舉 | 同上(標籤型別 `Word [Signed]`);檔頭 `(* *)` 對照表(不巢狀) |
| Sysmac Studio | 有列舉,以成員名稱直接引用 | `Data Types / Enumerations` 表(`Enumeration / Enumerator / Value`)+ 變數表型別為列舉名稱 + 本體寫成員名稱(`seq := ALARM;`)。**不同列舉有同名成員**、或**變數與成員同名**時裸名稱無法區分 → 明確拒絕並說明 |
| 純 ST | — | 原樣 |

**為什麼用數值字面量而不是常數**:CASE 標籤能不能用常數各家規則不一(Logix 要求字面量),也不必處理 AOI / FC 看不到程式層常數、
常數名稱衝突等問題;數值 + 名稱註解在所有平台都是合法 ST,讀的人仍看得到名稱。

**未給初值的列舉變數**:IEC 規定為第一個成員(例 `E_Mode : (MANUAL := 1, AUTO := 2)` → 1),轉成整數的平台會初始化成 0(不是任何成員)
→ 匯出時**明確補上**第一個成員(或型別預設值)的數值,範圍含 VAR / VAR_INPUT / VAR_OUTPUT / VAR_TEMP(各格式再移到本體開頭指派)/
STRUCT 欄位 / 陣列(`[3(10 (*E_Step#IDLE*))]`,大小以 VAR CONSTANT 計算);VAR_IN_OUT、VAR_EXTERNAL 不補(參照別處的儲存區),
FUNCTION 的 VAR_INPUT / VAR_OUTPUT 不補(TIA FC 參數沒有預設值、呼叫時必須給)。值為 0 時不必補。

### 改寫的實作(`plc_st/enumlower.py`)
- `lexer.scan()`:與 `tokenize()` 同一套規則的原文層級 token(含位置),字串、註解、`T#5s`、`16#FF` 不會被誤認。
- `lower_enums(src, mode)`:只改寫列舉相關的 token,其餘文字與註解原樣保留。引用判斷與 `parser.resolve_enums()` 一致:
  `E#X`、`E.X`(E 不是變數時)、裸名稱(該 POU 沒有同名變數、只有一個列舉有此成員);`s.X`(成員存取)、`f(X := …)`(具名參數)、
  `X(…)`(呼叫)、POU 自己的同名輸入變數都不改。二元運算子後的負值加括號(`0 - (-1) (*E_Step#ERR*)`)。
  無法安全改寫時報錯(不明確名稱、不存在的成員、改寫區間重疊),不輸出半成品。
- `export._typedefs()`:TYPE 區塊逐一切出定義(STRUCT / 列舉),取代原本只認「一個區塊一個 STRUCT」的正規式(見下方既有缺陷)。

### 方言提示(`plc_st/dialect.py`)
| Profile | 提示 |
|---|---|
| siemens-s7-1200 / 1500 | 每個列舉定義行:`enumeration E_Seq: TIA Portal has no user-defined enumeration types; the SCL export writes each value as an integer literal with the name in a comment (alternatively define the values as constants in the PLC tag table)` |
| rockwell / mitsubishi | 同上(Logix / GX Works3) |
| omron | 不同列舉同名成員:`enumeration value STOP exists in both A1 and A2: Sysmac Studio references enumerators by bare name …` |
| codesys / iec | 無(原生支援) |

- **E2a 的 Rockwell 誤報修正**:`last : E_Step := E_Step#IDLE` 原本被提示「initial value … is not exported to L5X」;E2b 起列舉初值匯出為整數字面量,不再提示。
- **新增 Rockwell 提示(既有缺口)**:STRUCT 欄位初值(`f : INT := 3`)與「列舉欄位隱含的非 0 預設成員」在 L5X 的 UDT 沒有對應(Logix UDT 成員沒有預設值,
  匯出器一直是靜默丟掉)→ `STRUCT member initial value is not exported to L5X …` / `STRUCT member of enumeration type E starts at A (1) in IEC but at 0 after L5X import`。
  誤報稽核:repo 內 10 支既有 STRUCT 範例在 rockwell Profile 下新增此提示,逐一確認都是有欄位初值的 STRUCT(`_l5x_datatypes` 確實不輸出),屬真問題。

### 順手修正的既有缺陷
- **一個 TYPE 區塊含兩個以上 STRUCT 時,PLCopen / SCL / L5X / GX / Sysmac 匯出全部失敗**(`export: 無法解析 STRUCT 欄位 'END_STRUCT'`):
  E2a 開放一個 TYPE 區塊多個定義,但匯出器仍以 `TYPE x : STRUCT … END_STRUCT END_TYPE` 單一正規式比對,第一個 STRUCT 的欄位吃到下一個定義 → `_typedefs()` 逐一切分。
- **CASE 標籤裸名稱範圍 `MOVE..DWELL:` 解析失敗**(`expected := or ( after MOVE`):`_label_ahead()` 只認 `X:`、`X,`,沒有 `X..` → 補上
  (`E#A..E#B:` 原本就可以)。由 Sysmac 名稱模式的等價測試發現。
- **編輯器語法上色**:`E_Seq#ALARM` 只有 `E_Seq#A` 被上色(`#A` 被當成 16 進位數字)→ 列舉字面量整段上色,`16#FF`、`INT#5`、`T#200ms` 不受影響。

### 範例
`examples/enum_station.st`(分度轉盤加壓工站,自行撰寫的匿名範例):`E_Mode : (MANUAL := 1, AUTO := 2)`(第一個成員非 0)、
`E_Seq` 6 個狀態、兩個 TON 在分支外每週期呼叫(U12)、急停輸入預設 FALSE(U13);`examples/enum_station.scenario.json` 10 步
(上電模式 MANUAL、手動不啟動、自動分度 → 穩定 200 ms → 加壓 → 上升 → 完成、第 2 件加壓逾時 3 s → 警報、急停斷線中不可復歸、恢復後復歸)+ 2 個不變式。
IEC / CODESYS / OMRON Profile 檢查 0 項;撰寫時範例的計時器原本取名 `settle`,被檢查器(遮蔽成員 SETTLE)與 Sysmac 匯出(裸名稱衝突)同時擋下,改名 `tSettle`。

## 測試結果

### 單元測試
```
python -m unittest discover -s tests          (Python 3.13,已裝 lxml,matiec 已建置)
Ran 940 tests — OK                            (E2a 時 921 項;新增 tests/test_e2b.py 19 項,0 略過)
python -m unittest tests.test_differential    → 11 項 OK(82 支逐週期比對)
python tools/ci_examples.py → 24 支範例、4 個情境;失敗 0(新增 enum_station.st + 情境,PLCopen XSD 通過)
python -m plc_st bench      → 30 題;通過 30,失敗 0
python -m unittest tests.test_d3 → 28 項 OK(實機驗證清單 49 項、hw_pack 產生檔案)
```
`tests/test_e2b.py`(19 項):
- `TestTypeBlocks`(2):一個 TYPE 區塊兩個 STRUCT 5 種格式可匯出 + XSD(既有缺陷回歸);STRUCT 與列舉混在同一區塊,欄位補第一個成員(3,不是 0)。
- `TestLowering`(8):`scan()` 與 lexer 一致(註解 / 字串內的 `E#X` 不算);數值模式 17 個改寫點(E.X、DINT 基底、STRUCT 欄位、FUNCTION 回傳與參數不補預設、
  CASE 範圍、型別預設值、EXTERNAL 不補、陣列 `[3(…)]`、VAR_TEMP、VAR CONSTANT 陣列大小、負值括號、原註解保留);**原程式 / 數值模式 / 名稱模式在虛擬 PLC 上
  14 週期所有變數(含 FB 內部)完全一致**(綜合程式含 VAR_GLOBAL、FB、FUNCTION、VAR_TEMP、負值成員);範例工站 30 週期三方一致;名稱模式;
  不該改寫的 6 種情況(成員存取、具名參數、FB 自己的同名輸入、字串、註解、STRUCT 欄位名稱);錯誤(Sysmac 同名成員、變數遮蔽、不存在成員、語法錯誤);對照表文字。
- `TestFormats`(5):PLCopen `<enum>` / DINT 基底 / 型別預設值 `<initialValue>` / `<derived>` / XSD;SCL(檔頭對照表、FB、`FUNCTION "F" : INT`、FC 暫存變數初值移到本體);
  L5X(USINT 基底 → DINT、`<Data>` 初值、AOI 輸出參數 DefaultData、AOI 區域陣列初值、ULINT 超出範圍報錯);GX 與 Sysmac(標籤 / 變數表 / 列舉表 / STRUCT 欄位);範例 6 格式 + 情境。
- `TestDialect`(3):4 種 Profile 各 2 則提示、iec/codesys/omron 無;omron 同名成員(行號);Rockwell 列舉初值不再誤報、STRUCT 欄位初值 2 則、列舉欄位隱含預設值。
- `TestParserFix`(1):裸名稱範圍 CASE 標籤。

既有測試更新:`tests/test_e2a.py` 的暫行拒絕測試改為「6 種格式全部可匯出」;`tests/test_m42.py` 的「列舉 TYPE 明確拒絕」改為驗證 GX Works3 轉換結果。

### matiec 交叉驗證(`tests/differential/cases_e2.py` +2 支,共 82 支)
| 案例 | 內容 | 結果 |
|---|---|---|
| `enum_lowered_station` | 虛擬 PLC 執行 `examples/enum_station.st`(IEC 第 3 版具名值,matiec 不支援);matiec 編譯 `lower_enums()` 降轉後的整數程式,35 週期 | **一致** |
| `enum_lowered_fb_function` | 負值成員、DINT 基底 + 型別預設值、`E#A..E#B` 範圍、`E.X`、STRUCT 欄位與陣列補初值、FUNCTION 回傳 / FB 輸出,12 週期 | **一致** |

runner 新增選用欄位 `matiec_st`(matiec 編譯另一份原文,虛擬 PLC 仍執行 `st`)。撰寫時遇到:matiec(IEC 第 2 版文法)不接受 VAR_TEMP 初值
—— 降轉的中間形式會補 `tmp : INT := 10`,但實際匯出時 SCL / L5X / GX 都把 VAR_TEMP 初值移到本體開頭指派,所以只影響中間形式,案例不含 VAR_TEMP。

### 誤報 / 回歸稽核
以 `origin/main` 的 worktree 對照 repo 內 79 支 .st(examples、題庫參考解、tests)× 9 種 Profile 的檢查結果與 5 種格式的匯出輸出:
- **既有 78 支程式的 5 種匯出輸出完全相同**(去掉時間戳);
- 檢查差異只有:新範例的列舉提示(S7-1200 / 1500 / Rockwell / Mitsubishi 各 2 則),以及 Rockwell 新增的 STRUCT 欄位初值提示(10 支既有範例,真問題,見上)。

### UI E2E(`tests/ui_e2b.js`,14 項,CI 已加入)
```
14/14 PASS
```
| # | 項目 |
|---|---|
| 01–02 | 範例靜態檢查 IEC 0 錯 0 警告;S7-1200 Profile 列出 E_Mode、E_Seq 兩則「TIA 沒有使用者列舉型別」提示 |
| 03–04 | 匯出頁 6 種格式全部可匯出(E2a 時 5 種拒絕);SCL 卡片方言警告含列舉提示 |
| 05–09 | 預覽:SCL(對照表、`seq : INT`、`I_Mode : INT := 1 (*E_Mode#MANUAL*)`、數值 CASE 標籤)、PLCopen `<enum>`、Sysmac 列舉表與成員名稱、L5X INT 標籤與 MainRoutine 對照表、GX `Word [Signed]` |
| 10 | 下載 `program.scl` 內容正確 |
| 11 | 不同列舉同名成員:Sysmac 卡片「✘ 不支援」並說明需改名,SCL 仍可匯出 |
| 12 | 範例情境 10/10 步通過 |
| 13 | 全程無 JS 例外 |
| 14 | 編輯器上色:`E_Seq#ALARM` 整段為常數 |

`tests/ui_e2a.js` 第 14 項改為「6 種格式全部可匯出」(截圖 `07_export_all_formats.png`)。
全部 UI E2E:**25 套 443/443 PASS**(E2a 時 24 套 429 項;ui_m40 19/19、ui_e2e 130/130、ui_d3 11/11 等既有套件不受影響)。

截圖(`docs/screenshots/e2b/`):
| 檔案 | 內容 |
|---|---|
| `01_check_s7_1200_enum_hint.png` | S7-1200 Profile 的列舉方言提示 |
| `02_export_scl_enum_literals.png` | 匯出頁 SCL 預覽:CASE 標籤為數值 + 名稱註解 |
| `03_export_plcopen_enum.png` | PLCopen `<enum>` 資料型別 |
| `04_export_sysmac_enum_table.png` | Sysmac 列舉表、變數表與成員名稱 |
| `05_export_sysmac_duplicate.png` | 同名成員時 Sysmac 卡片拒絕並說明 |
| `06_scenario_enum_station.png` | 範例情境 10/10 |

## 實機驗證清單(+5 項,共 49 項)
HV-S9(TIA:CASE 標籤後的註解、I_Mode 初值 1)、HV-R10(Logix)、HV-M6(GX Works3)、HV-O6(Sysmac 列舉表、成員名稱唯一性、`E#X` 寫法)、
HV-C8(CODESYS / TwinCAT 匯入 `<enum>`;**未給初值的列舉變數是否為第一個成員**,若平台初始化為 0,匯出器需改為明確補初值)。

## 限制 / 待實機
- 所有廠牌的列舉匯出**尚未在實機上確認**(見上方 5 項)。
- L5X 的 STRUCT 欄位初值(含列舉欄位的非 0 預設成員)仍無法寫入 UDT,改為 Rockwell 方言提示。
- Sysmac 的列舉基底型別無法指定(匯出表只有成員與數值);是否接受 `E#X` 限定寫法待實機。
- LLM 金鑰:本次排程環境 `OPENAI_API_KEY`、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY` 都沒有設定,未做真實評測(本項目不涉及 prompt)。
