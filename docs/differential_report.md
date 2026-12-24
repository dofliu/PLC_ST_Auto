# 交叉驗證報告:虛擬 PLC vs matiec

> 階段 B(v1.0 衝刺)。以開源 IEC 61131-3 編譯器 **matiec**(beremiz/matiec,OpenPLC 使用;固定 commit `dd35fae`,2026-11-15)
> 作為獨立參考實作,替代目前無法進行的實機驗證。最後更新:2026-12-23(F2:共 96 支程式)。

## 方法
- `tools/build_matiec.sh`:clone + autotools 建置 `iec2c`(雲端約 30 秒;需 bison、flex)。
- `tests/differential/runner.py`:對每個案例自動附加 `CONFIGURATION`(單一 task、`INTERVAL` = 掃描週期),
  `iec2c` → C,產生 C 測試主程式(逐週期寫入輸入 → `config_run__` → 印出觀察變數 → `__CURRENT_TIME` 前進一個週期),
  `gcc` 編譯執行;虛擬 PLC 用同一組輸入逐週期執行,逐變數比對(REAL 相對誤差 1e-6)。
- `tests/test_differential.py`:matiec 不存在時略過;CI 有獨立 job 建置 matiec(快取)後執行。
- 案例可宣告 `expect_diff`(已知差異):該變數允許不一致,但差異**必須仍存在**,任何一方行為改變都會讓測試失敗、提醒更新本報告。

## 結果

**總計 96 支程式**:87 支完全一致、9 支含已知差異或參考實作缺陷(每個不一致都已判定是哪一方錯,見下方)。
其中第三批 30 支為實務工控題庫參考解(C2 20 支 + C3 10 支);第四批(階段 E)6 支為列舉型別(E2a 2 支 + E2b 匯出降轉 2 支)與功能塊實例陣列(E3a 2 支);第五批 12 支為 F2 完整功能測試發現的語意缺陷,修正後逐一對照。

### 第一批(B2,13 支,`tests/differential/cases_basic.py`)
| 案例 | 內容 | 結果 |
|---|---|---|
| arith_int_overflow | INT + − × / MOD、溢位環繞、−32768 / −1 | 一致 |
| dint_overflow_div | DINT 溢位、負數除法與 MOD 符號 | 一致 |
| unsigned_wrap | UINT/USINT 環繞、WORD OR | 一致 |
| real_arith | REAL/LREAL、SQRT、ABS、EXPT | 一致 |
| type_conversion | REAL_TO_INT、TRUNC、DINT_TO_SINT/INT/USINT 截斷 | 已知差異 KD3 |
| type_conversion_nonhalf | REAL_TO_INT / REAL_TO_DINT(非 .5) | 一致 |
| bit_ops_width | BYTE/WORD/DWORD 的 SHL/SHR/ROL/ROR、NOT | 一致(驗證 A2a 修正) |
| sel_mux_limit_minmax | SEL、MUX、LIMIT、多引數 MAX/MIN | 一致 |
| ton_basic | TON Q/ET、中途放開重來 | 一致 |
| tof_tp | TOF、TP | 一致 |
| ctu_r_trig | CTU(R)、R_TRIG | 一致 |
| ctd_ctud_nonneg | CTD、CTUD、F_TRIG(CV 不為負) | 一致(修正 B-F2 後) |
| ctd_ctud_f_trig | CTD/CTUD 遞減到負數、F_TRIG 首次掃描 | 已知差異 KD1、KD2 |

### 第二批(B3,34 支 + C4 1 支,`tests/differential/cases_more.py`)
| 案例 | 內容 | 結果 |
|---|---|---|
| string_basic | CONCAT、LEN、LEFT、RIGHT、MID(含空字串) | 一致 |
| string_find_edit | FIND、INSERT、DELETE、REPLACE | 一致 |
| string_compare_conv | 字串 = < >、INT_TO_STRING、STRING_TO_INT | 一致 |
| string_build_loop | FOR 迴圈中累接字串 | 一致 |
| array_sum_max | 環形緩衝、總和、最大值、平均 | 一致 |
| array_bubble_sort | 泡沫排序(巢狀 FOR + EXIT) | 一致 |
| array_shift_register | BOOL 陣列移位暫存器、FOR BY -1 | 一致 |
| array_2d_init | 二維陣列初值、`n(v)` 重複初值 | 一致 |
| struct_fields | STRUCT 欄位讀寫與累加 | 一致 |
| struct_copy_nested | 巢狀 STRUCT、整體複製(深拷貝) | 一致 |
| array_of_struct | ARRAY OF STRUCT 停車格 | 一致 |
| user_function | 自訂 FUNCTION(類比換算)、RETURN | 一致 |
| user_fb_debounce | 自訂 FB 兩個實例各自保留狀態 | 一致 |
| user_fb_in_out_timer | 自訂 FB 的 VAR_IN_OUT、FB 內 TON | 一致 |
| user_fb_state_machine | 星三角 CASE 狀態機 + TON | 一致 |
| time_arith | TIME 加減乘、比較 | 一致,另 1 項 matiec 缺陷 M-D1 |
| time_literal_case | 大寫單位 `T#5S`、`TIME#1H2M`、`T#5_000MS`、`T#1.5S`、TON `PT := T#300MS`(C4 新增) | 一致(修正 C4-F1 後;修正前 VPLC 誤判為語法錯誤) |
| time_conversions | DINT_TO_TIME、TIME_TO_DINT、TIME / n、DIV | 已知差異 KD6 |
| time_div_mul_ms | TIME / 4、* 3、DIV、MAX − MIN | 一致 |
| time_resolution_ms | T#7ms / 4 | 已知差異 KD7 |
| timer_et_pt_change | TON 執行中改 PT(調小、調大) | 一致(修正 B-F4 後) |
| while_repeat_gcd | WHILE(輾轉相除)、REPEAT(階乘) | 一致 |
| case_ranges | CASE 多值、範圍、負範圍、ELSE | 一致 |
| for_by_exit_continue | FOR BY −3、EXIT | 一致 |
| sint_lint_overflow | SINT 溢位、−(−128)、LINT 乘除 | 一致 |
| int_word_casts | INT⇄WORD/UINT/DWORD/BYTE 位元型態轉換 | 一致 |
| bool_int_real_casts | BOOL_TO_INT、INT_TO_BOOL、LREAL_TO_REAL/LINT、REAL_TO_UINT | 一致 |
| real_special | SIN、COS、LN、LOG、EXP、ATAN | 一致(修正 B-F5 後) |
| int_div_real_mix | 整數除法截斷、REAL 除法、MOD | 一致 |
| int_intermediate_width | INT_TO_DINT(INT × INT) 中間值溢位 | 已知差異 KD9 |
| sr_rs_bistable | SR(S1, R)、RS(S, R1) 置位/復位優先 | 一致(修正 B-F3 後) |
| bool_logic_xor | XOR 鏈、AND/OR/NOT 優先序、BOOL 比較 | 一致 |
| r_trig_counter_pulse | R_TRIG/F_TRIG 計數與交替切換 | 一致 |
| ton_chain_traffic | 三段 TON 交通號誌循環 | 一致 |
| ctu_ctd_beyond_pv | CTU 超過 PV、CTD 低於 0 | 已知差異 KD1 |

### 第三批(C2,20 支,`tests/differential/cases_bench.py`)
實務工控題庫 BM-01–BM-20 的參考解,以各題情境 JSON 的輸入時序(`ms` 依掃描週期 100 ms 換算,截斷於 `restart` 步驟)
逐週期比對點位表所有 OUT 點位,共 2,150 個掃描週期:**20/20 完全一致**(含 TON/TOF/TP、R_TRIG/F_TRIG、CASE 狀態機、REAL PI 運算)。

可攜性發現(虛擬 PLC 接受、matiec 編譯失敗;屬於程式寫法問題而非語意差異):
| 編號 | 寫法 | matiec | 處理 |
|---|---|---|---|
| C-P1 | 變數名 `step`(IEC SFC 關鍵字 STEP;同類 TRANSITION、ACTION、EN/ENO…) | 語法錯誤 | 檢查器發出可攜性警告;題庫改名 `seq_step` |
| C-P2 | 變數名 `integral`(IEC 第 1 版附錄 FB INTEGRAL,OpenPLC 標準庫內建;同類 DERIVATIVE、PID、RAMP、HYSTERESIS) | 宣告錯誤 | 同上;題庫改名 `i_term` |
| C-P3 | 變數名 `dt`(DATE_AND_TIME 縮寫) | 宣告錯誤 | 原本就有警告,但題庫參考解漏改;改名 `ts`,並新增「參考解不得有任何檢查警告」測試 |

### 第三批續(C3,10 支,BM-21–BM-30)
同一套轉換;C3 起觀察變數另含點位表的 RETAIN 點位(BM-07 `occupied`、BM-20 `boxes`、BM-30 `total_s`/`svc_s`/`starts`,舊題重跑仍一致)。
BM-29 的 `rtc_tod`(TOD)輸入以字串 `TOD#18:00:00` 寫在情境中,`runner.py` 改為先轉成毫秒再寫入 matiec 的 timespec。

| 題號 | 週期數 | 結果 |
|---|---|---|
| BM-21 集水井雙泵交替 | 29 | 一致 |
| BM-22 秤重分級 | 107 | 一致 |
| BM-23 三色塔燈 | 258 | 一致 |
| BM-24 二段速輸送帶 | 122 | 一致 |
| BM-25 收捲張力 | 273 | 一致 |
| BM-26 加藥定比 | 219 | 一致 |
| BM-27 CIP 清洗 | 390 | **matiec 缺陷 M-D5**:鹼洗有效時間 `c_acc + c_t.ET` 剛好 5 s 時 matiec 判定未滿,晚一個掃描週期換階段;以修正後的 matiec 比對完全一致 |
| BM-28 旋轉分度台 | 288 | 一致 |
| BM-29 照明時段(TOD) | 5,131 | 一致(含跨午夜、30 分鐘 TOF) |
| BM-30 運轉時數累計 | 304 | **matiec 缺陷 M-D5**:未滿 1 秒累計 `frac` 剛好 `T#1s` 時不進位,秒數晚一個週期;以修正後的 matiec 比對完全一致 |

- **驗證方式**:`runner.MATIEC_FIXES["M-D5"]` 把 matiec 標頭 `__normalize_timespec` 的 `>`/`<` 改成 `>=`/`<=`(只複製到暫存工作目錄,不改建置結果),
  `compare(case, fixed=True)` 必須**零差異**(`test_matiec_defect_explains_all_diffs`),證明差異全部來自該缺陷;原版 matiec 以 `expect_diff` 標記且差異必須仍存在。
- **可攜性發現 C-P4**:初版參考解把 R_TRIG 實例取名 `f_edge`,matiec 編譯失敗(`R_EDGE`/`F_EDGE` 是 IEC 邊緣偵測修飾關鍵字)。檢查器原本就會警告
  (`test_references_have_no_warnings` 也會擋下),改名 `fault_trig`/`pulse_trig`;警告訊息改為「edge-detection qualifier」並建議 `f_edge_trig`(原本誤寫成 SFC/configuration、建議 `_no`)。

### 第四批(階段 E,4 支,`tests/differential/cases_e2.py`)
| 案例 | 內容 | 結果 |
|---|---|---|
| `enum_state_machine` | 列舉狀態機:裸名稱與 `E#X` 標籤、指派、`seq := E_Step#FAULT` 優先、`last := seq`(12 週期) | 一致 |
| `enum_default_fb_function` | 型別預設值 `TYPE E_Mode : (OFF, MAN, AUTO) := MAN`(未給初值的變數為 MAN = 1)、FUNCTION 回傳列舉、FB 列舉輸入/輸出、`=`/`<>` 比較(8 週期) | 一致 |
| `enum_lowered_station` | **E2b**:虛擬 PLC 執行 `examples/enum_station.st`(具名值、第一個成員非 0 的 `E_Mode`、TON),matiec 編譯 `lower_enums()` 降轉後的整數程式(SCL / L5X / GX 匯出用的同一份改寫)(35 週期:模式、分度、穩定、加壓、急停、復歸) | 一致 |
| `enum_lowered_fb_function` | **E2b**:負值成員 `ERR := -1`(`0 - ERR` → `0 - (-1)`)、DINT 基底 + 型別預設值、CASE 範圍 `E#A..E#B`、`E.X` 寫法、STRUCT 欄位與陣列補第一個成員初值、FUNCTION 回傳與 FB 輸出(12 週期) | 一致 |

- matiec 依 IEC 第 2 版:列舉成員**不能指定數值**(`(IDLE := 0, RUN := 10)` 是第 3 版具名值寫法,`iec2c` 報「')' missing at the end of enumerated specification」)、
  不接受 CODESYS 的 `E.X` 限定寫法 → 交叉驗證案例用 `(A, B, C)` 與 `E#X`,觀察列舉變數時比對成員序號(兩邊都從 0 起算)。給值與 `E.X` 寫法由單元測試涵蓋(`tests/test_e2a.py`)。
- E2b 的兩支案例以 `matiec_st` 指定 matiec 編譯的原文(降轉後的整數程式),虛擬 PLC 仍執行原程式 → 證明匯出降轉不改變行為。VAR_TEMP 不放進案例:降轉會補 `tmp : INT := 10`,IEC 第 2 版 / matiec 不接受 VAR_TEMP 初值(實際匯出時各格式都把 VAR_TEMP 初值移到本體開頭指派,由單元測試涵蓋)。撰寫時另發現測試程式把 FB 輸出取名 `step`(IEC 關鍵字,matiec 拒絕;檢查器本來就會警告),已改名。
- 撰寫案例時發現的語意一致性:輸入變數取名 `auto`、`off` 時,`m := AUTO` 的 `AUTO` 是**變數**(識別字不分大小寫),matiec 報型別不符;
  虛擬 PLC 同樣以變數優先,檢查器報「variable auto hides enumeration value E_Mode#AUTO」+ 型別不符 error,三方一致。成員名 `MID` 與標準函式同名時 matiec 拒絕(同 M-D2 保留字),案例改名。

**E3a 功能塊實例陣列(2 支,`tests/differential/cases_e3.py`)**
| 案例 | 內容 | 結果 |
|---|---|---|
| `fb_array_axes` | `ARRAY[1..3] OF FB_Axis`(FB 內 TON + CTU)、FOR 迴圈呼叫與讀輸出、運算式索引 `ax[pick].done`(19 週期 × 11 觀察值) | 一致 |
| `std_fb_arrays` | TON[0..3](不同 PT,含 ET)、TOF[1..2]、R_TRIG[1..3] + 計數、二維 CTU `cu[1, k]` / `cu[k, 1]`(18 週期 × 13 觀察值) | 一致 |

- matiec 依 IEC 第 2 版**不接受** `ARRAY[..] OF <FB>`(`iec2c`:invalid item data type in array specification;實例陣列是第 3 版才加入)。
  兩支案例以 `matiec_st` 提供**手動展開版**(`ax_1, ax_2, ax_3 : FB_Axis`、迴圈展開、運算式索引改成 IF),虛擬 PLC 執行陣列版 →
  證明每個元素是各自保留狀態的獨立實例,FOR 迴圈變數、運算式索引、二維索引都呼叫 / 讀到正確的元素。
  撰寫時變數 `sel`(標準函式 SEL)、`en`(IEC 關鍵字)被 matiec 拒絕(檢查器本來就會警告),已改名。

### 第五批(F2 完整功能測試,12 支,`tests/differential/cases_f2.py`)
| 案例 | 內容 | 修正前的虛擬 PLC | 結果 |
|---|---|---|---|
| `f2_timer_called_twice_per_scan` | 同一週期對同一個 TON / TOF / TP 呼叫兩次 | 每呼叫一次加一個掃描週期,計時走兩倍快 | 一致 |
| `f2_timer_skipped_then_resumed` | 計時中有 11 個週期沒有呼叫,之後再呼叫 | 只加一個掃描週期,`Q` 太晚成立、TP 脈波太長 | 一致 |
| `f2_fb_initial_values` | `t : TON := (PT := T#300ms)`、自訂 FB 的宣告初值 | 宣告初值被忽略(PT = 0) | 一致 |
| `f2_fb_positional_arguments` | `t(TRUE, T#200ms)`、`f(30, 50)` | 執行期錯誤 | 一致 |
| `f2_named_arguments_any_order` | `LIMIT(IN := x, MN := 0, MX := 10)`、SEL / SHL / LEFT / MUX 不照順序 | 依書寫順序帶入,上下限沒有作用 | 一致 |
| `f2_conversion_inside_expression` | `WORD_TO_INT(w) < 0`、`INT_TO_REAL(DINT_TO_INT(d))` | 轉換結果超出目標型別範圍(65535、70000) | 一致 |
| `f2_lint_division` | LINT 除法與 MOD,含最大值與負數 | 經過浮點,2^53 以上失去精度 | 一致 |
| `f2_power_left_to_right` | `a ** b ** a`(= 64) | 由右至左(= 512) | 一致 |
| `f2_string_right_longer_than_text` | `RIGHT(s, n)`,n 大於字串長度 | 少字元 | 一致 |
| `f2_struct_arguments` | 整個 STRUCT 傳給 FB 與 FUNCTION | 報「used without member」 | 一致 |
| `f2_continue_and_ampersand` | FOR / WHILE 的 CONTINUE、`&`、`int#5` | 語法錯誤 | 一致 |
| `f2_time_times_real` | `T#10s * 1.5`、`T#12s / 1.5`、`b := 1` | 檢查器誤報型別不符 | 一致 |

## 交叉驗證發現並已修正的虛擬 PLC 缺陷
| 編號 | 缺陷 | 判定 | 修正 |
|---|---|---|---|
| B-F1 | 標準 FB 呼叫未知參數被靜默接受(例:CODESYS 寫法 `CTU(RESET := r)`,IEC 名稱是 `R`;VPLC 多塞一個欄位、重置**完全沒作用**),未知輸出 `=>` 拋 KeyError | VPLC 錯(matiec 編譯期報錯;檢查器原本就會報) | 執行期報 `CTU has no input RESET` / `has no output`;輸入值依型別截斷(`PV := 70000` → INT) |
| B-F2 | CTUD 同一次呼叫 CU、CD 同時上升緣時 CV + 1 | VPLC 錯(IEC 文字 `IF NOT (CU AND CD)`,兩者抵銷) | 同時上升緣 CV 不變 |
| B-F3 | SR / RS 只接受 CODESYS 參數名(`SET1`/`RESET`、`SET`/`RESET1`);IEC 標準名 `SR(S1, R)`、`RS(S, R1)` 在 B-F1 之後執行期被拒絕(`SR has no input S1`) | VPLC 錯(IEC 61131-3 表 43 名稱) | 兩套名稱都接受,檢查器同步 |
| B-F4 | TON:Q 成立後 IN 仍為 TRUE 時把 PT 調大,Q 掉回 FALSE、ET 從舊 PT 繼續累加 | VPLC 錯(matiec 與 CODESYS 標準庫:Q 成立後保持到 IN 變 FALSE,ET 停在當時的 PT) | Q 成立後鎖住、不再累加 |
| B-F5 | REAL 以 Python 雙精度儲存(`SIN(-3.14159)` 得 −2.65e−6,matiec −2.54e−6;REAL 累加 0.1 一千次得 99.99999999999859,實機單精度約 99.99905) | VPLC 錯(IEC REAL 為 32 位元) | REAL 儲存時捨入為 IEEE 單精度(超出範圍為 ±inf);REAL 與字面值比較以單精度比較(`r = 0.1` 仍為 TRUE,同 CODESYS);LREAL 不變 |
| C4-F1 | 持續時間單位只接受小寫(`T#5S`、`T#100MS`、`TIME#1H2M` 報「unexpected character '#'」)、數字不可含底線(`T#5_000ms`)。C4 真實 LLM 評測中 gpt-4.1-mini 有 7 題(TC-02、BM-03/10/12/16/24/28)第 0 輪因此被判語法錯誤,其中 BM-12/16/28 用完 2 輪修正仍卡在此錯誤(BM-16 第 1 輪還被誤導改成未宣告變數 `T0S`) | VPLC 錯(IEC 61131-3 單位大小寫皆可;matiec 接受全部寫法) | lexer 單位不分大小寫、數字可含 `_`;新增交叉驗證案例 `time_literal_case`(零差異) |

## 已知差異(未修改,待實機判定)
| 編號 | 差異 | 說明 |
|---|---|---|
| KD1 | CTD / CTUD 遞減下限 | IEC 文字為 `CV > PVmin`(可遞減為負,Siemens IEC_Counter 同);matiec 與 CODESYS 停在 0。VPLC 依 IEC 文字。matiec 的 CTUD 遞增上限也是 `CV < PV`(IEC 為 PVmax)。**待實機**:CODESYS/TwinCAT CTD 是否停在 0 |
| KD2 | F_TRIG 第一次掃描 | matiec 依 IEC 文字 `M` 初值 FALSE,首次呼叫 CLK=FALSE 時輸出一次 TRUE;VPLC 不輸出(避免開機誤觸發)。**待實機**:各廠牌首次掃描行為 |
| KD3 | REAL_TO_INT 剛好 .5 | VPLC 遠離零捨入(2.5 → 3、−2.5 → −3);matiec 銀行家捨入(2.5 → 2)。非 .5 值一致。**待實機**:CODESYS / Siemens / Omron 的捨入方式 |
| KD4 | `WORD + 常數` | matiec 依 IEC 嚴格型別拒絕(ADD 只接受 ANY_NUM);VPLC 與 CODESYS 允許。不影響執行結果,僅可攜性;案例改用 OR |
| KD5 | STRING 最大長度 | matiec 預設 126 字元(`STR_MAX_LEN`);VPLC 依宣告長度 `STRING(n)` 截斷(變數、STRUCT 欄位、參數、強制值都一樣),沒有宣告長度時**不限制**。實機預設長度不同(CODESYS 80、TIA 254、Logix 82),長字串請明確宣告長度 |
| KD6 | `DINT_TO_TIME` / `TIME_TO_DINT` 單位 | matiec 以**秒**為單位(`DINT_TO_TIME(1000)` = 1000 s);VPLC 依 CODESYS / TwinCAT / Siemens 以**毫秒**。IEC 第 3 版未定義整數⇄TIME 轉換,屬實作定義。**待實機**:確認目標廠牌單位(LLM 產生程式常用 `DINT_TO_TIME(ms)`) |
| KD7 | TIME 解析度 | VPLC 為 1 ms(同 CODESYS `TIME`、Siemens `TIME`),`T#7ms / 4` = `T#1ms`;matiec 以奈秒保存得 1.75 ms。需要次毫秒請用 LTIME |
| KD9 | 整數中間結果寬度 | `INT_TO_DINT(a * b)`(a、b 為 INT,300 × 300):matiec / Siemens 依 IEC 型別規則在 INT 回繞(24464);VPLC 中間值不回繞、指定時才截斷(90000,同 CODESYS 在 32 位元暫存器運算)。單純 `r := a * b` 兩者一致。**待實機**:Siemens S7-1500 / Omron 中間值行為 |

## 參考實作(matiec)自身缺陷
| 編號 | 缺陷 | 說明 |
|---|---|---|
| M-D1 | `TIME * 負整數` 結果錯誤 | `T#3s * -2` matiec 得 −8.147 s(timespec 正規化錯誤),VPLC −6 s 正確;案例以 expect_diff 標記 |
| M-D2 | 保留字較多 | matiec 把 `EQ`/`LT`/`GT`/`EN`/`ADD`/`STEP` 等當保留字,不能當變數名;案例已改名。VPLC 接受(CODESYS 也接受 `step`、`lt` 等),不影響執行結果 |
| M-D3 | 嚴格型別 | `DINT + INT`、`DINT * INT` 不做隱式擴展(IEC 嚴格);VPLC 與 CODESYS 允許。案例改用 `INT_TO_DINT`,同 KD4 |
| M-D4 | FB 內部變數 | matiec 允許從外部讀取 FB 的 `VAR`(如 `acc.t.Q`);VPLC 只開放輸入/輸出(IEC 封裝)。案例改由 FB 輸出 |
| M-D5 | TIME 加總剛好整秒未正規化 | `lib/C/iec_std_lib.h` 的 `__normalize_timespec` 以 `tv_nsec > 1000000000` 判斷進位,剛好 1e9 ns 時不進位;`__time_cmp` 先比秒,於是 `T#500ms + T#500ms >= T#1s` 為 **FALSE**、`= T#1s` 也為 FALSE(VPLC 為 TRUE,正確;`T#1500ms - T#500ms` 則正常)。**OpenPLC 執行期同樣受影響**:以 TIME 加總累計計時(暫停式計時、運轉時數)在整秒邊界會晚一個掃描週期。案例 BM-27、BM-30 以 `matiec_fix` 標記,最小重現見 `test_md5_time_normalization`。修正只需把兩個比較改成 `>=`/`<=`(可考慮回報上游 beremiz/matiec,待使用者決定) |

## 執行方式
```bash
bash tools/build_matiec.sh             # 一次,約 30 秒(需 bison、flex、gcc)
python -m unittest tests.test_differential   # 96 支逐週期比對 + M-D5 修正版比對,約 75 秒
```
新增案例:在 `tests/differential/cases_more.py` 加一個 dict(格式見 `runner.py` 開頭說明)。
注意 matiec 保留字(M-D2)與嚴格型別(M-D3)。
