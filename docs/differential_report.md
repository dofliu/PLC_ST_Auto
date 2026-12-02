# 交叉驗證報告:虛擬 PLC vs matiec

> 階段 B(v1.0 衝刺)。以開源 IEC 61131-3 編譯器 **matiec**(beremiz/matiec,OpenPLC 使用;固定 commit `dd35fae`,2026-11-15)
> 作為獨立參考實作,替代目前無法進行的實機驗證。最後更新:2026-12-02(B1 + B2 第一批)。

## 方法
- `tools/build_matiec.sh`:clone + autotools 建置 `iec2c`(雲端約 30 秒;需 bison、flex)。
- `tests/differential/runner.py`:對每個案例自動附加 `CONFIGURATION`(單一 task、`INTERVAL` = 掃描週期),
  `iec2c` → C,產生 C 測試主程式(逐週期寫入輸入 → `config_run__` → 印出觀察變數 → `__CURRENT_TIME` 前進一個週期),
  `gcc` 編譯執行;虛擬 PLC 用同一組輸入逐週期執行,逐變數比對(REAL 相對誤差 1e-6)。
- `tests/test_differential.py`:matiec 不存在時略過;CI 有獨立 job 建置 matiec(快取)後執行。
- 案例可宣告 `expect_diff`(已知差異):該變數允許不一致,但差異**必須仍存在**,任何一方行為改變都會讓測試失敗、提醒更新本報告。

## 結果(第一批 13 支程式)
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

## 交叉驗證發現並已修正的虛擬 PLC 缺陷
| 編號 | 缺陷 | 判定 | 修正 |
|---|---|---|---|
| B-F1 | 標準 FB 呼叫未知參數被靜默接受(例:CODESYS 寫法 `CTU(RESET := r)`,IEC 名稱是 `R`;VPLC 多塞一個欄位、重置**完全沒作用**),未知輸出 `=>` 拋 KeyError | VPLC 錯(matiec 編譯期報錯;檢查器原本就會報) | 執行期報 `CTU has no input RESET` / `has no output`;輸入值依型別截斷(`PV := 70000` → INT) |
| B-F2 | CTUD 同一次呼叫 CU、CD 同時上升緣時 CV + 1 | VPLC 錯(IEC 文字 `IF NOT (CU AND CD)`,兩者抵銷) | 同時上升緣 CV 不變 |

## 已知差異(未修改,待實機判定)
| 編號 | 差異 | 說明 |
|---|---|---|
| KD1 | CTD / CTUD 遞減下限 | IEC 文字為 `CV > PVmin`(可遞減為負,Siemens IEC_Counter 同);matiec 與 CODESYS 停在 0。VPLC 依 IEC 文字。matiec 的 CTUD 遞增上限也是 `CV < PV`(IEC 為 PVmax)。**待實機**:CODESYS/TwinCAT CTD 是否停在 0 |
| KD2 | F_TRIG 第一次掃描 | matiec 依 IEC 文字 `M` 初值 FALSE,首次呼叫 CLK=FALSE 時輸出一次 TRUE;VPLC 不輸出(避免開機誤觸發)。**待實機**:各廠牌首次掃描行為 |
| KD3 | REAL_TO_INT 剛好 .5 | VPLC 遠離零捨入(2.5 → 3、−2.5 → −3);matiec 銀行家捨入(2.5 → 2)。非 .5 值一致。**待實機**:CODESYS / Siemens / Omron 的捨入方式 |
| KD4 | `WORD + 常數` | matiec 依 IEC 嚴格型別拒絕(ADD 只接受 ANY_NUM);VPLC 與 CODESYS 允許。不影響執行結果,僅可攜性;案例改用 OR |
| KD5 | STRING 最大長度 | matiec 預設 126 字元(`STR_MAX_LEN`),VPLC 依宣告 / 254。字串案例將避開超長字串(B3) |

## 後續(B3)
擴充到 ≥ 40 支:字串函式、陣列、STRUCT、自訂 FUNCTION / FB、TIME 運算、更多溢位與型別轉換、FOR/WHILE/CASE。
