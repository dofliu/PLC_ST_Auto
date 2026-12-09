# 測試報告 E2a(U15):列舉型別 — 解析 / 虛擬 PLC / 檢查器

日期:2026-12-09

來源:使用者以大型多軸設備實測(2026-12-08 回饋 U15):狀態機以 `INT` 常數表示狀態,寫錯狀態值(例 `st := 45`)時檢查器與情境都看不出來;
希望能用 `TYPE E_State : (IDLE := 0, RUN := 10); END_TYPE`。E2 拆兩次:**E2a**(本次)解析、虛擬 PLC、檢查器、情境/UI 以名稱給值與顯示;
**E2b** 方言警告與各廠牌匯出(PLCopen `<enum>`、SCL、L5X/GX 無列舉 → 轉常數並提示、Sysmac)。

## 實作內容
| 範圍 | 內容 |
|---|---|
| **語法** | `TYPE E : (A, B := 5, C); END_TYPE`(省略數值 = 前一個 + 1,第一個為 0;可為負、16#)、基底型別寫在後 `(…) DINT`(CODESYS)或前 `TYPE E : DINT (A := 1, B := 2)`(IEC 第 3 版具名值),預設 INT、必須是整數型別、成員值不可超出基底範圍;型別預設值 `:= B` / `:= E#B` / `:= E.B`。**一個 TYPE 區塊可含多個定義**(STRUCT 與列舉混合,原本只能一個)。重複成員、重複型別名稱(與 STRUCT / FB / FUNCTION)報錯 |
| **引用** | lexer 新增 `E_State#RUN` token(`T#5s`、`BOOL#TRUE`、`INT#5`、`16#FF`、`TOD#…` 不受影響)。解析完成後 `resolve_enums()` 把 `E#X`、CODESYS 的 `E.X`(E 不是變數時)與裸名稱 `X`(該 POU 沒有同名變數、只有一個列舉有此成員時)統一改寫成 `("enum", 型別, 成員, 值)` 節點,範圍含程式本體、宣告初值、陣列界限、STRUCT 欄位初值、各 FUNCTION/FB(各自的變數與全域變數會遮蔽成員)。CASE 標籤可寫三種寫法(含 `E.X:`) |
| **虛擬 PLC** | 列舉變數以基底整數型別儲存(所有運算、溢位、位址共用記憶體沿用整數語意);**未給初值時為第一個成員**(IEC 61131-3 表 11,不是 0)或型別預設值;STRUCT 欄位、陣列、STRUCT 內陣列欄位、FB 輸入/輸出、FUNCTION 回傳、VAR_GLOBAL/EXTERNAL、`AT %MW` 皆可。`enum_of(名稱)`(含 `a[2]`、`s.f`)、`enum_literal()`:外部給值接受 `RUN`、`E#RUN`、`E.RUN`、數字;不是成員 → 錯誤並列出成員;非列舉變數給識別字 → `n is INT; cannot set it to 'FOO'`。指派給成員 → 錯誤;不明確的裸名稱(另行解析的情境不變式)→ 錯誤並建議 `E#X` |
| **檢查器** | 見下表。另:列舉基底型別不被 Profile 支援時報錯;`AT %MW` 以基底型別計算大小;變數與成員同名(不分大小寫)→ warning |
| **安全 lint(U11)** | `_cint` 認得列舉常數 → CASE 永假/永真分支規則支援列舉標籤與比對值;訊息以名稱顯示(`'seq = E_Step#FAULT' is always FALSE inside CASE seq branch E_Step#WORK (seq is E_Step#WORK here, never E_Step#FAULT …)`) |
| **情境 / CLI / Web** | 情境 `set`/`expect`/`observe` 可寫名稱;列舉變數的結果另附 `actual_text`(成員名稱;不是成員時 `7 (not a E_Step value)`),`actual` 維持整數。CLI `run --set seq=WORK`、`test` 失敗訊息顯示名稱。`/api/sim/*`、`/api/run` 的 meta:`type` 為列舉名稱、`enum` 為成員表 |
| **UI** | I/O 面板:列舉輸入以下拉選單(`AUTO (1)`)強制,其他列舉變數顯示成員名稱;波形:列舉以匯流排(文字)顯示成員名稱,游標讀值同;情境表格可直接輸入 `seq=WORK`、逐步結果與失敗訊息顯示名稱;批次事件腳本可寫列舉名稱與 `T#5s` |
| **匯出(暫行)** | E2b 前,含列舉的程式匯出 PLCopen/SCL/L5X/GX/Sysmac 一律明確拒絕(原本 PLCopen/SCL/L5X 會**靜默丟掉 TYPE 定義**產生無法匯入的檔案);純 ST 可匯出。以語法分析判斷(初版正規式會把 STRUCT 的 `STRING(20)` 誤判,已加測試) |

### 檢查規則
| 寫法 | 嚴重度 | 訊息(節錄) |
|---|---|---|
| `x := 7;`(7 不是成員)、宣告初值 `:= 7` | error | `7 is not a value of E_State (IDLE=0, RUN=10, FAULT=99); the variable would hold an invalid state` |
| `x = 11`(比較) | error | `…; the comparison never matches` |
| CASE 標籤 `42:` | error | `…; this branch can never run` |
| `x := 10;` / `x = 10` / 標籤 `0:`(是成員) | warning | `integer 10 used for E_State; write E_State#RUN (strict IEC typing / TwinCAT 'strict' enums reject integers)` |
| `x := m;` / `x = m` / 標籤 `E_Mode#AUTO:`(另一個列舉) | error | `type mismatch: E_Mode value assigned to / compared with / used as a CASE label for E_State` |
| `x := b;`(BOOL)、`b := x;` | error | `type mismatch` |
| `x := n;` / `n < x`(INT 變數) | warning | `implicit INT / E_State conversion: the integer may not be a valid E_State value` |
| `n := x;` | warning | `E_State assigned to INT relies on implicit enum-to-integer conversion (CODESYS allows it, strict IEC compilers do not)` |
| `n := x + 1;` | warning | `arithmetic + on enumeration E_State: the result is a plain integer, not a valid state` |
| INT 選擇子 + 列舉標籤 | warning | `CASE label E_State#RUN on INT selector relies on implicit enum-to-integer conversion` |
| `x := STOP;`(兩個列舉都有 STOP) | error | `STOP is ambiguous: a value of A1 and A2; write A1#STOP` |
| `E_State#BOGUS`、`Foo#BAR`、`RUN := x;` | error | `has no value BOGUS (IDLE, RUN, FAULT)`、`unknown enumeration type Foo`、`cannot assign to enumeration value` |
| 變數 `auto` 與成員 `AUTO` 同名 | warning | `variable auto hides enumeration value E_Mode#AUTO (identifiers are case-insensitive)` |

## 順手修正的既有缺陷
- **IF / ELSIF 條件內的錯誤沒有行號**:檢查器 `cond()` 一律以第 0 行回報(例 `IF t_drain.Q THEN` 的 `t_drain is TIME, has no member Q`),
  UI 無法標示、點了也不會跳行 → 改用 E1 已附在 AST 上的 IF/ELSIF 行號。以 repo 內 293 段程式(所有 .st 與評測 JSON 中的 LLM 輸出)比對 main:
  唯一差異是 3 段既有 LLM 輸出的 5 個 error 現在帶行號,其餘檢查結果完全相同。
- **CLI `--set x=abc`** 原本 `parse_value` 直接丟 ValueError(Python traceback 風格的錯誤)→ 識別字交給虛擬 PLC 依型別解析,非列舉變數回報明確錯誤(`tests/test_a2b.py` 對應斷言更新)。

## matiec 交叉驗證(`tests/differential/cases_e2.py`,2 支)
| 案例 | 內容 | 結果 |
|---|---|---|
| `enum_state_machine` | 列舉狀態機 12 週期(裸名稱、`E#X` 標籤、FAULT 優先、`last := seq`) | **一致** |
| `enum_default_fb_function` | 型別預設值 `:= MAN`、FUNCTION 回傳列舉、FB 列舉輸入/輸出、`=`/`<>` 比較 8 週期 | **一致** |

matiec(IEC 第 2 版)不支援成員給值與 `E.X` 寫法,案例用 `(A, B, C)` 與 `E#X`(比對成員序號);撰寫時遇到的「變數 `auto` 遮蔽成員 `AUTO`」
三方(matiec 型別錯誤、虛擬 PLC 變數優先、檢查器 warning + error)一致。交叉驗證總數 78 → **80 支**(71 一致、9 已判定差異),見 `docs/differential_report.md`。

## 測試結果
### 單元測試
```
python -m unittest discover -s tests          (Python 3.13,已裝 lxml,matiec 已建置)
Ran 921 tests — OK                            (E1 時 893 項;新增 tests/test_e2a.py 28 項)
python -m unittest tests.test_differential    → 11 項 OK(80 支逐週期比對)
python tools/ci_examples.py → 23 支範例、3 個情境;失敗 0
python -m plc_st bench      → 30 題;通過 30,失敗 0
```
`tests/test_e2a.py`(28 項):
- `TestLexParse`(6):`E#X` token 不影響 `T#5s`/`BOOL#TRUE`/`INT#5`/`16#FF`/`TOD#`;省略數值、負值、16#、基底型別前/後、型別預設值三種寫法;一個 TYPE 區塊 STRUCT + 列舉(欄位初值為列舉);7 種定義錯誤;三種引用改寫為 enum 節點(含宣告初值);同名變數優先、不明確名稱維持變數。
- `TestVirtualPLC`(6):預設值為第一個成員(非 0;含型別預設值、陣列、STRUCT 欄位);狀態機執行;CASE 範圍 `IDLE..RUN`、比較、列舉 → INT;強制輸入 5 種寫法與 3 種錯誤;FB/FUNCTION/VAR_GLOBAL/`%MW` 共用記憶體;執行期錯誤(指派給成員、不存在成員、未知型別、不明確名稱)。
- `TestChecker`(8):示範程式 9 種 Profile 皆 0 項(方言提示另計:僅 rockwell 1 項「列舉初值不會匯出到 L5X」,E2b 處理);11 種指派情形、比較 5 種、CASE 標籤(行號正確,共 4 項)、不明確與遮蔽、宣告初值、`AT %MW`、U11 列舉版(行號、訊息用名稱)。
- `TestScenarioCliWeb`(6):情境以名稱 set/expect/observe + 不變式通過;自訂 FB 實例成員 `ax.state` 以名稱比對;失敗附 `actual_text`(expect 與 observe);不存在名稱報錯並指出步驟;CLI `run --set seq=WORK`、`test` 失敗訊息顯示名稱;Web meta(type/enum)、強制、`/api/test`。
- `TestExportInterim`(2):5 種格式明確拒絕、st 可匯出;STRUCT 含 `STRING(20)` 不被誤判。

### UI E2E(`tests/ui_e2a.js`,15 項,CI 已加入)
```
15/15 PASS
```
| # | 項目 |
|---|---|
| 01 | 列舉範例(三種引用寫法)靜態檢查 0 錯 0 警告 |
| 02–03 | `seq := 25` → error 列出成員與數值;`I_Mode = E_Step#WORK` → 型別不符 error(**IF 條件帶行號 27**);`seq := 20` → warning 建議 `E_Step#WORK` |
| 04 | U11:WORK 分支內 `seq = E_Step#FAULT` → error,訊息用列舉名稱 |
| 05–07 | I/O 面板:`seq` 顯示 IDLE、型別欄 E_Step;`I_Mode` 下拉選單 `MAN (0)`/`AUTO (1)`;選 AUTO + 啟動 → seq = CLAMP、Q_Clamp 亮 |
| 08 | 批次事件寫 `I_Mode=AUTO`,40 週期波形 seq/I_Mode 為匯流排,依序出現 IDLE→CLAMP→WORK→UNCLAMP→FAULT |
| 09–13 | 情境以名稱給值/比對 5/5 通過;逐步結果顯示 `seq=IDLE`/`seq=CLAMP`;表格直接輸入 `seq=UNCLAMP` 不被判格式錯誤;失敗顯示 `seq=WORK (預期 'UNCLAMP')`、`got "WORK"`;不存在名稱 `WORKING` 列出可用成員 |
| 14 | 匯出頁:5 種廠牌格式說明「列舉型別…排定 E2b」,純 ST 可匯出 |
| 15 | 全程無 JS 例外 |

截圖 `docs/screenshots/e2a/`:01 檢查規則、02 U11 列舉版、03 I/O 面板下拉選單、04 波形、05 情境通過、06 失敗以名稱顯示、07 匯出頁。

### UI 回歸(全部 24 套)
```
a2a 11 · a2b 11 · c1 11 · c2 9 · c3 12 · c4 11 · d1 8 · d2 31 · d2b 15 · d3 11 · e1 18 · e2a 15 · e2e 130 · m34 18 · m35 9 · m36 9 · m37 7
· m38 10 · m39 14 · m40 19 · m41 8 · m42 9 · m43 11 · ui8 22  → 429/429 PASS
```

## 已知限制 / 後續
- **E2b**:方言警告(S7-1200/1500 SCL 沒有使用者列舉、Logix/GX 沒有列舉 → 轉 DINT/INT 常數)與 PLCopen `<enum>`、SCL、L5X、GX、Sysmac 匯出;
  完成後把列舉範例加入 `examples/`(目前 `tools/ci_examples.py` 會對每支範例做 PLCopen 匯出,E2a 期間不能放)。
- 點位表(CSV)的型別欄尚不能寫列舉(點位表沒有 TYPE 定義的位置);需要時在 ST 編輯器補上 TYPE 區塊。
- `{attribute 'qualified_only'}` / `'strict'` 等 CODESYS pragma 不支援(lexer 不認得 `{`);檢查器的 warning 已依 strict 規則提醒。
- 本次環境沒有任何 LLM API 金鑰(`OPENAI_API_KEY`、`ANTHROPIC_API_KEY` 皆未設定),未做真實 LLM 評測;system prompt 未修改。
