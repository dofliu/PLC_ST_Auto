# 實機驗證清單(Hardware Validation Checklist)

> v1.0 · 2026-12-08 建立(D3);2026-12-10 E2b 新增列舉匯出 5 項(HV-S9、HV-R10、HV-M6、HV-O6、HV-C8);
> 2026-12-10 E3b 新增 FB 實例陣列 3 項(HV-S10、HV-R11、HV-C9),**SCL 匯出的 PROGRAM 改為 FB + 背景 DB + OB**(HV-S1–S4、S9 的步驟已同步)。
> 2026-12-14 E11 H1 新增 HV-S11(S7-1200 硬體型錄的點數與預設 I/O 位址,只需 TIA Portal 裝置組態)。
> 2026-12-14 E11 H2:HV-S11 加上機架組態對照(plc-st hw check 範例組態)與插槽留空的記錄項目。
> 2026-12-15 E11 H4 新增 HV-S12(S7-1200 類比模組換算:原始值、上衝 / 上溢、4–20 mA 斷線的回報值與通道燈 / DIAG)。
> 2026-12-16 E11 H5:HV-S11 / HV-S12 加上**實機對照表**(plc-st hw sheet:預期位址與類比測試點,留「實際」欄填寫)與**位址依機架的 PLC 變數表**(plc-st tags 加 --rack);驗證包附機架組態 rack/ 與 index.md 機架摘要。
> 2026-12-18 F1a 補齊階段 E 新功能:HV-S13(E12 多軸綜合範例:多 POU 合併的 SCL + 位址依機架的變數表 + 不接回授的 PLCSIM 冒煙測試)、
> HV-S14 / HV-R12(E10 匯出檔中的現場假設註解與中文註解在 TIA Portal / Studio 5000 匯入後是否保留)、HV-S15(E11 H3 機架視圖燈號與實機對照,STOP 時的輸出);
> 新增 [1.1 節](#11-不需要實機驗證的功能):CASE 覆蓋率、設備回授、長時程快轉等只存在虛擬 PLC / 本工具裡的功能不需要實機;驗證包附多軸範例 multiaxis/,並執行清單中的 plc-st test 存下虛擬 PLC 參考結果。
> 2026-12-23 F2 新增 HV-R13(Rockwell:運轉中斷電再上電,馬達不可自己重新啟動);L5X 匯出的 MainRoutine 開頭多了 `IF S:FS THEN … END_IF;`、AOI 多了 Prescan 常式、BOOL 陣列長度補齊到 32 的倍數;SCL 的標準函式呼叫改為具名參數(HV-S15 一併確認)。
> PLC_ST_Auto 的匯出檔與模擬結果目前只經過三種**非實機**驗證:虛擬 PLC、PLCopen TC6 XSD、matiec(OpenPLC 使用的編譯器,
> 交叉驗證見 [`docs/differential_report.md`](differential_report.md))。**沒有任何一項在實體 PLC 或廠牌軟體上確認過。**
> 這份清單把散落在 `todo.md` 與各測試報告中標示「待實機」的項目,整理成可以逐項照做、勾選、回報的步驟。

## 0. 怎麼用

1. **產生驗證包**(所有要匯入的檔案一次備齊):
   ```bash
   python tools/hw_pack.py -o hw_pack --zip      # 原始碼目錄;產生 hw_pack/ 與 hw_pack.zip
   ```
   會執行本清單中每一個 export / tags / check / hw / test 指令(輸出檔名就是指令裡的 `-o`;沒有 `-o` 的存成 `<編號>_<指令>.txt`,
   `test` 是同一支程式在虛擬 PLC 上的情境結果,當作實機的對照),並把 `examples/hw_validation/` 的探測程式
   匯出為 PLCopen XML / SCL / Sysmac / GX Works3 / L5X 放在 `probes/`,機架範例放在 `rack/`、多軸綜合範例放在 `multiaxis/`,
   `index.md` 列出每一項對應的檔案與匯出警告。
   也可以手動逐條執行清單中的指令(安裝版用 `plc-st`,原始碼目錄用 `python -m plc_st`)。
2. **挑你有的平台**做對應章節;每個平台先做 P1 的「基本匯入」——它不通過,同平台其他項目多半也不會通過。
3. **每項填寫**:軟體版本、CPU/韌體、測試日期,勾選結果;不符時記下錯誤訊息全文或截圖。
4. **回報**:把勾選後的本檔(或截圖)交回。排程依結果修正匯出器或虛擬 PLC,並刪除 `todo.md` 中對應的「待實機」;
   各結果會導致哪些修改見 [第 9 節](#9-結果與後續修正對照)。
5. **不在清單上的功能**:CASE 覆蓋率、設備回授模型、長時程快轉、波形釘選等只存在虛擬 PLC / 本工具裡,不需要實機驗證,
   每一項與實機的關係見 [1.1 節](#11-不需要實機驗證的功能)。

結果記號:☐ 未測 ・ ✅ 符合預期 ・ ❌ 不符 ・ ⚠ 部分符合(請說明)

### 本專案的實際機型:Siemens S7-1200(2026-12-08 使用者確認)
建議用 **TIA Portal + S7-PLCSIM** 依序驗證(專案中加入實際的 S7-1200 CPU 型號與韌體;PLCSIM 模擬 S7-1200 需韌體 V4.0 以上):

| 順序 | 項目 | 需要什麼 | 說明 |
|---|---|---|---|
| 1 | HV-S1、HV-S2 | TIA 編譯 + PLCSIM | 基本匯入(PROGRAM → FB + 背景 DB + OB)與計時器(`TON_TIME` 多重背景);不通過的話先回報,其他項目暫停 |
| 1b | HV-S10 | TIA 編譯 + PLCSIM | FB 實例陣列(多軸 / 多工站的寫法)→ 多重背景陣列 |
| 1c | HV-S11 | 只需 TIA 裝置組態 | 硬體型錄的預設 I/O 位址(插槽 3–9 與類比模組為推定):不必匯入程式,隨時可以先做;機架組態與點位表交叉檢查以此為準 |
| 1d | HV-S12 | 實機 + 類比模組(訊號產生器或可調電流源) | 類比原始值換算、上溢 / 下溢與 4–20 mA 斷線的回報值;PLCSIM 不模擬類比電氣訊號,需要實際模組 |
| 1e | HV-S13 | TIA 編譯 + PLCSIM(裝置組態同 HV-S11) | 多軸綜合範例(與實際設備同類型):多 POU 合併、多重背景陣列、列舉常數、RETAIN、位址依機架的變數表一起編譯;PLCSIM 冒煙測試不必接回授。建議 HV-S1、HV-S10 通過後再做 |
| 1f | HV-S14 | 只需 TIA | 匯出檔中的現場假設註解與中文註解在產生區塊後是否保留(做 HV-S1 時就能順便看中文註解) |
| 2 | HV-K6、HV-K3 | PLCSIM | 驗證包 `probes/kd6_dint_to_time.scl`、`probes/kd3_round_half.scl`;最可能造成實機事故的兩個差異 |
| 3 | HV-S3、HV-S4、HV-S8 | TIA 編譯(+ PLCSIM) | 自訂 FC/FB/OB、OB 內 CONSTANT/RETAIN、TOD |
| 4 | HV-S5 | PLCSIM | 輸入請在 PLCSIM 的 **SIM table** 設定 `%I0.0`/`%I0.1`,不要用強制表(PLCSIM 的強制支援因版本而異) |
| 5 | HV-S6、HV-S7 | 只需 TIA | 變數表 xlsx 匯入;HV-S7 只做 S7-1200 那一半(預期 `DT`、`LTIME` 編譯錯誤) |
| 6 | HV-K1、HV-K2、HV-K9、HV-K10、HV-A1、HV-A2 | PLCSIM | 驗證包 `probes/*.scl`;HV-K2 請在 PLCSIM 冷啟動(MRES 或重新下載)後測 |
| 7 | HV-K11 | 實機較佳 | PLCSIM 依電腦時鐘執行,不是即時系統,`q_scan` 只能當參考;有實體 CPU 時再測一次 |
| 8 | HV-S15 | 實機(PLCSIM 沒有模組燈號) | 機架視圖的燈號與實機對照:CPU 切到 STOP 時的輸出與燈號、MAINT / ERROR;可與 HV-S12 同一次接線完成 |

所有探測程式與第 2 節用到的範例,以 S7-1200 profile(`--profile siemens-s7-1200`)靜態檢查都沒有型別錯誤。
其他廠牌(第 3–6、8 節)暫不需要做;有機會接觸到再補。

**優先順序**:P1 = 決定該格式能不能用,或影響 LLM 產生程式最常見的寫法;P2 = 進階語法與標籤表;P3 = 邊界行為。
沒有實體 PLC 時,大多數項目用廠牌軟體的**模擬器**(PLCSIM、CODESYS Control Win、Studio 5000 Emulate、GX Simulator3、Sysmac 模擬)也能驗證;
探測程式(第 7 節)的結果仍以實機為準。

## 1. 總覽

| 編號 | 平台 | 項目 | 來源 | 檔案 | 優先 |
|---|---|---|---|---|---|
| HV-S1 | TIA Portal | 基本匯入 BM-01 → SCL | M12 | BM-01 | P1 |
| HV-S2 | TIA Portal | 計時器 FB 實例 BM-02 → SCL | M12 | BM-02 | P1 |
| HV-S3 | TIA Portal | 自訂 FC / FB / OB | M33 | `examples/userpou_export.st` | P2 |
| HV-S4 | TIA Portal | OB 內 VAR CONSTANT / RETAIN、檔頭 PLC 變數表 | M34 | `examples/qualifiers_m34.st` | P2 |
| HV-S5 | TIA Portal | %M 位元與 %MW 字組的位元組順序 | M37 | `examples/shared_memory.st` | P2 |
| HV-S6 | TIA Portal | PLC 變數表 xlsx 匯入與位址換算 | M38 / M39 | `examples/points_addr.csv` | P2 |
| HV-S7 | TIA Portal | S7-1200 / S7-1500 型別支援(LTIME、DT) | A2b | `examples/datetime_demo.st` | P3 |
| HV-S8 | TIA Portal | TOD 型別與常數 BM-29 | C3 | BM-29 | P3 |
| HV-S9 | TIA Portal | 列舉 → 整數字面量 + 名稱註解(CASE 標籤) | E2b | `examples/enum_station.st` | P2 |
| HV-S10 | TIA Portal | FB 實例陣列 → 多重背景陣列、PROGRAM → FB + 背景 DB + OB | E3b | `examples/fb_array_axes.st`、`examples/hw_validation/e3b_fb_array0.st` | P1 |
| HV-S11 | TIA Portal | S7-1200 硬體型錄:點數、訂貨號與預設 I/O 位址(裝置總覽)、機架組態、位址依機架的 PLC 變數表 | E11 H1 / H2 / H5 | `docs/hardware_catalog.md` | P2 |
| HV-S12 | S7-1200 實機 | 類比模組換算:原始值 ⇄ mA / V、上衝 / 上溢、4–20 mA 斷線回報值、通道燈與 DIAG、變數表類比註解 | E11 H4 / H5 | `examples/rack/tank_s7_1200.st` + `.scenario.json` | P2 |
| HV-S13 | TIA Portal | 多軸綜合範例:多 POU 合併的 SCL(多重背景陣列 + 列舉常數 + RETAIN)、位址依機架的 PLC 變數表、PLCSIM 冒煙測試 | E12 / E8 | `examples/multiaxis/lift4.st` | P1 |
| HV-S14 | TIA Portal | 匯出檔中的現場假設(ASSUMPTIONS)註解與中文註解是否保留 | E10 | `examples/sop_conveyor.st` | P2 |
| HV-S15 | S7-1200 實機 | 機架視圖燈號與實機對照:I/O 通道燈、CPU STOP 時的輸出與燈號、MAINT / ERROR | E11 H3 | `examples/rack/tank_s7_1200.st` | P3 |
| HV-R1 | Studio 5000 | 基本匯入 BM-01 → L5X | M13 | BM-01 | P1 |
| HV-R2 | Studio 5000 | IEC 計時器需改寫 BM-02 → L5X | M30 | BM-02 | P1 |
| HV-R3 | Studio 5000 | 多維陣列 Tag `Dimensions` 分隔符 | M29 | `examples/hw_validation/l5x_arrays.st` | P2 |
| HV-R4 | Studio 5000 | 陣列初值 `<Array>` 資料(D3 新增) | D3 | `examples/hw_validation/l5x_arrays.st` | P2 |
| HV-R5 | Studio 5000 | COP 改寫與 AOI 陣列 InOut | M36 | `examples/hw_validation/l5x_arrays.st` | P2 |
| HV-R6 | Studio 5000 | 自訂 FB → Add-On Instruction | M35 | `examples/aoi_l5x.st` | P2 |
| HV-R7 | Studio 5000 | 純量 `<Data>` 初值與 Constant 標籤 | M34 | `examples/qualifiers_m34.st` | P2 |
| HV-R8 | Studio 5000 | 標籤 CSV(Import Tags) | M38 | `examples/points.csv` | P2 |
| HV-R9 | Studio 5000 | ALIAS 列(`Local:槽:I.Data.n`) | M39 | `examples/points_addr.csv` | P2 |
| HV-R10 | Studio 5000 | 列舉 → INT/DINT 標籤 + 數值字面量 | E2b | `examples/enum_station.st` | P3 |
| HV-R11 | Studio 5000 | 自訂 FB 實例陣列 → AOI 標籤陣列 | E3b | `examples/hw_validation/e3b_fb_array0.st` | P2 |
| HV-R12 | Studio 5000 | MainRoutine 中的現場假設(ASSUMPTIONS)註解與中文註解是否保留 | E10 | `examples/sop_conveyor.st` | P3 |
| HV-R13 | Studio 5000 | 運轉中斷電再上電:非保持變數回到初值,馬達不自動重新啟動(`S:FS` 區塊與 AOI Prescan 常式) | F2 | BM-01、BM-10、`examples/aoi_l5x.st` | P1 |
| HV-M1 | GX Works3 | 基本匯入 BM-01(標籤表 + ST 貼上) | M14 | BM-01 | P1 |
| HV-M2 | GX Works3 | 計時器 FB 實例 BM-02 | M14 | BM-02 | P1 |
| HV-M3 | GX Works3 | 結構體定義表、陣列型別寫法 | M42 | `examples/struct_gx_sysmac.st` | P2 |
| HV-M4 | GX Works3 | 全域標籤表貼上 | M38 | `examples/points.csv` | P2 |
| HV-M5 | GX Works3 | iQ-F 型別支援(無日期時間型別) | A2b | `examples/datetime_demo.st` | P3 |
| HV-M6 | GX Works3 | 列舉 → Word [Signed] 標籤 + 數值字面量 | E2b | `examples/enum_station.st` | P3 |
| HV-O1 | Sysmac Studio | 基本匯入 BM-01(變數表 + ST 貼上) | M15 | BM-01 | P1 |
| HV-O2 | Sysmac Studio | 計時器 FB 實例 BM-02 | M15 | BM-02 | P1 |
| HV-O3 | Sysmac Studio | 結構體成員初值、STRUCT 整體賦值 | M42 | `examples/struct_gx_sysmac.st` | P2 |
| HV-O4 | Sysmac Studio | 全域變數表貼上 | M38 | `examples/points.csv` | P2 |
| HV-O5 | Sysmac Studio | 型別支援(無 LTIME)與 TOD BM-29 | A2b / C3 | `examples/datetime_demo.st`、BM-29 | P3 |
| HV-O6 | Sysmac Studio | 列舉資料型別表、成員名稱引用 | E2b | `examples/enum_station.st` | P2 |
| HV-C1 | CODESYS / TwinCAT | 基本匯入 BM-01 → PLCopen XML | M12 | BM-01 | P1 |
| HV-C2 | CODESYS / TwinCAT | 計時器 FB 實例 BM-02 → PLCopen XML | M12 | BM-02 | P1 |
| HV-C3 | CODESYS / TwinCAT | 自訂 FUNCTION / FUNCTION_BLOCK | M33 | `examples/userpou_export.st` | P2 |
| HV-C4 | CODESYS / TwinCAT | VAR_GLOBAL → GVL、全域常數陣列界限 | M43 / M43b | `examples/global_vars.st` | P2 |
| HV-C5 | CODESYS / TwinCAT | %MX 與 %MW 位元對應 | M37 | `examples/shared_memory.st` | P2 |
| HV-C6 | CODESYS / TwinCAT | GVL 標籤表(word 編號) | M38 / M39 | `examples/points_addr.csv` | P2 |
| HV-C7 | CODESYS / TwinCAT | RETAIN 斷電保持 BM-30 | C3 | BM-30 | P2 |
| HV-C8 | CODESYS / TwinCAT | PLCopen `<enum>` 匯入、第一個成員非 0 的預設值 | E2b | `examples/enum_station.st` | P2 |
| HV-C9 | CODESYS / TwinCAT | 自訂 FB 實例陣列 → PLCopen XML | E3b | `examples/fb_array_axes.st` | P2 |
| HV-K1 | 所有 IEC 平台 | CTD 遞減下限(KD1) | B2 | `examples/hw_validation/kd1_ctd_lower_bound.st` | P3 |
| HV-K2 | 所有 IEC 平台 | F_TRIG 第一次掃描(KD2) | B2 | `examples/hw_validation/kd2_ftrig_first_scan.st` | P3 |
| HV-K3 | 所有 IEC 平台 | REAL_TO_INT 遇 .5 的捨入(KD3) | B2 | `examples/hw_validation/kd3_round_half.st` | P1 |
| HV-K6 | 所有 IEC 平台 | DINT_TO_TIME 單位(KD6) | B3 | `examples/hw_validation/kd6_dint_to_time.st` | P1 |
| HV-K9 | 所有 IEC 平台 | INT 相乘中間值寬度(KD9) | B3 | `examples/hw_validation/kd9_int_intermediate.st` | P2 |
| HV-K10 | 所有 IEC 平台 | `step` 等關鍵字當變數名稱 | C2 | `examples/hw_validation/c2_keyword_step.st` | P3 |
| HV-K11 | 所有 IEC 平台 | TON 成立的掃描週期、TOF 上電狀態 | C1 / M30 | `examples/hw_validation/c1_ton_cycles.st` | P2 |
| HV-A1 | 所有 IEC 平台 | 有號整數 SHR、BYTE 位移寬度 | A2a | `examples/hw_validation/a2a_shift_signed.st` | P3 |
| HV-A2 | 所有 IEC 平台 | 字串位置超出範圍 | A2a | `examples/hw_validation/a2a_string_range.st` | P3 |
| HV-P1 | OpenPLC | matiec TIME 整秒缺陷 M-D5 | C3 | `examples/hw_validation/md5_time_sum.st` | P2 |

BM-xx 是實務題庫的參考解:`plc_st/benchmark_tasks/<編號>_*/reference.st`(需求、點位表、情境在同一資料夾)。
BM-01 馬達啟停(無計時器,各廠牌都能直接用)是「基本匯入」的共同測試程式;BM-02 正逆轉互鎖含一個 TOF 實例,用來確認計時器 FB 的對應。

### 1.1 不需要實機驗證的功能

下列功能只存在虛擬 PLC 或本工具裡(測試、顯示、產生流程),實體 PLC 上沒有對應的東西,**不需要實機驗證**;
它們產出的程式碼與匯出檔仍由上表各格式的項目涵蓋。「實機相關」欄是與該功能有關、需要實機確認的項目。

| 功能 | 來源 | 為什麼不需要實機 | 實機相關 |
|---|---|---|---|
| 工控安全檢查(CASE 永假分支、分支內計時器、安全輸入預設 TRUE) | E1 | 靜態檢查原始碼,結果是修改程式;不產生任何 PLC 端的東西 | — |
| 列舉型別、FB 實例陣列在虛擬 PLC 上的執行與檢查 | E2a / E3a | 虛擬 PLC 的行為由單元測試與 matiec 交叉驗證確認 | 匯出:HV-S9、S10、R10、R11、M6、O6、C8、C9 |
| CASE 狀態覆蓋率 | E4 | 情境測試時在虛擬 PLC 上記錄走過的分支;實機沒有對應功能 | — |
| 依 Profile 注入 prompt 的平台規則、tokens / 費用 | E5 | LLM 產生流程;規則有沒有效以評測(`plc-st eval --suite bench --profile rockwell`)衡量 | 產生的程式照各格式項目匯入 |
| 長時程模擬(計時器快轉) | E6 | 只是加速模擬,快轉與逐週期結果相同由 `tests/test_e6.py` 逐週期比對;實機一律依實際時間執行 | HV-K11(計時器在實機成立的掃描週期) |
| 設備回授模型 | E7 | 在虛擬 PLC 上代替現場回授訊號的測試替身;實機用真實的感測器與回授 | HV-S13 的 PLCSIM 冒煙測試刻意不給回授 |
| 多 POU 工作區(逐一產生 / 驗證、合併) | E8 | 產生與驗證流程;合併後就是一般 IEC 原始碼 | HV-S3、HV-C3(自訂 FB)、HV-S13(工作區合併的多軸範例) |
| 波形訊號篩選 / 釘選、範例廠內 SOP 與 RAG | E9 | 顯示與文件檢索 | — |
| 現場假設檢核卡(逐項勾選) | E10 | 勾選紀錄只存在瀏覽器;到現場確認接線本身是人工作業 | HV-S14、HV-R12(匯出檔中的假設註解是否保留) |
| 模組正視圖、機架視圖的燈號 | E11 H0 / H3 | 示意圖;燈號 = 虛擬 PLC 的變數值 | HV-S15(燈號與 STOP 時的行為對照) |
| 情境測試、逐週期安全不變式 | C1 / E7 | 測試框架;實機上的對應是照步驟操作與觀察 | HV-S13(冒煙測試步驟) |

硬體型錄、機架組態與位址配置(E11 H1 / H2)、類比換算(E11 H4)、依機架匯出(E11 H5)**需要**實機確認,分別是 HV-S11、HV-S12。

---

## 2. Siemens TIA Portal(S7-1200 / S7-1500)

共同步驟(SCL 原始檔):專案樹 →「外部原始檔」→「新增外部檔案」選 `.scl` → 右鍵「從原始檔產生區塊」→ 編譯(軟體,全部重建)。
SCL 檔開頭若有 `// === PLC 變數表 ===` 註解,先依該表在「PLC 變數」建立變數(或用 HV-S6 的 xlsx 匯入)。
**E3b 起的程式結構**:TIA 的 OB 只有 Temp / Constant 區(沒有 Static、沒有 Input/Output 參數),所以有靜態變數或 FB 實例的 PROGRAM `P`
匯出為 `FUNCTION_BLOCK "P_FB"`(原 VAR / VAR_INPUT / VAR_OUTPUT 與本體)+ 背景 DB `DATA_BLOCK "P_DB"` + `ORGANIZATION_BLOCK "P"`(本體只有 `"P_DB"();`);
監看表用 `"P_DB".變數`。IEC 計時器 / 計數器型別改為 TIA 名稱(`TON` → `TON_TIME`、`CTU` → `CTU_INT`…),呼叫寫法不變。
只有 VAR_TEMP / VAR CONSTANT / AT 位址變數的 PROGRAM 仍直接輸出為 OB。
**中文註解的編碼**:匯出檔是 UTF-8(沒有 BOM)。產生的區塊中中文註解若變成亂碼,用記事本「另存新檔」選「UTF-8(有 BOM)」再匯入一次,
並把哪一種可以記在 HV-S14。

- [ ] **HV-S1 基本匯入:BM-01 → SCL**(P1)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 韌體 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/01_motor_start_stop/reference.st --format scl -o hv_s1_bm01.scl`
  - 步驟:依共同步驟產生區塊並編譯;Main [OB1] 不需修改(匯出檔自帶呼叫背景 DB 的 OB)。下載到 PLC/PLCSIM,
    用監看表操作 `"MotorStartStop_DB".start`、`.stop`、`.overload`、`.reset`。
  - 預期:產生 `FUNCTION_BLOCK "MotorStartStop_FB"`、背景 DB `"MotorStartStop_DB"`、`ORGANIZATION_BLOCK "MotorStartStop"`(程式循環 OB),
    編譯 0 錯誤;`start` → `motor` = TRUE;`overload` → `motor` = FALSE、`fault_lamp` = TRUE;過載解除後 `reset` → `fault_lamp` = FALSE。
  - 不符時記錄:編譯錯誤訊息與行號;OB 若沒有被建立成「Program cycle」OB(或與 Main [OB1] 衝突),記下 TIA 的訊息與 OB 編號;
    背景 DB 若需要手動產生,記下步驟。

- [ ] **HV-S2 計時器 FB 實例:BM-02 → SCL**(P1)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st --format scl -o hv_s2_bm02.scl`
  - 步驟:同 HV-S1(監看表變數加上 `"FwdRevInterlock_DB".` 前綴)。`fwd_btn` 脈衝 → `fwd` = TRUE;`stop` 脈衝 → `fwd` = FALSE、`wait_lamp` 約 2 s 為 TRUE;等待中按 `rev_btn` 無效,2 s 後才有效。
  - 預期:`coast : TOF_TIME` 在 `"FwdRevInterlock_FB"` 的 Static 區以多重背景(multi-instance)建立,`T#2s` 被接受;時序與情境一致(`plc-st test plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st plc_st/benchmark_tasks/02_fwd_rev_interlock/scenario.json` 在虛擬 PLC 上 PASS)。
  - 不符時記錄:TOF 宣告或呼叫的錯誤訊息(例:要求 `IEC_TIMER`,或 `TOF_TIME` 不被接受)。

- [ ] **HV-S3 自訂 FC / FB / OB**(P2;來源 M33)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/userpou_export.st --format scl -o hv_s3_userpou.scl`
  - 預期:產生 `FUNCTION "Scale" : REAL`、`FUNCTION "Clamp" : INT`、`FUNCTION_BLOCK "Latch"`、`FUNCTION_BLOCK "Main_FB"`、
    背景 DB `"Main_DB"`、`ORGANIZATION_BLOCK "Main"`(若專案已有 Main [OB1],名稱衝突時記下 TIA 的處理方式);
    ① FC 內未加 `#` 的區域變數由 TIA 自動補上;② 呼叫改為具名參數(`"Scale"(raw := …)`)可編譯;③ `"Main_FB"` 內的 `VAR_TEMP` 初值已移到本體開頭。
  - 不符時記錄:哪一項不接受,請附錯誤訊息。

- [ ] **HV-S4 OB 內 VAR CONSTANT / VAR RETAIN、檔頭 PLC 變數表**(P2;來源 M34)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/qualifiers_m34.st --format scl -o hv_s4_qualifiers.scl`
  - 步驟:先依檔頭建立 PLC 變數 `start %I0.0`、`sensor %I0.1`、`motor %Q0.0`、`speed %QW2`、`full %M1.0`,再產生區塊。
  - 預期:`"Conveyor_FB"` 的 `VAR CONSTANT`(N、MAX_COUNT)、`VAR RETAIN total`(FB 的 Static 區,保持性由背景 DB `"Conveyor_DB"` 決定)被接受;
    `slots : ARRAY[0..3] OF INT := [1, 2, 3, 4]` 初值被接受;暖啟動後 `"Conveyor_DB".total` 保持原值。
  - 注意:SCL 檔頭位址照原始碼輸出,視為 S7 位元組定址(`%QW2` = 位元組 2–3);原始碼若以 IEC word 編號撰寫,請改用 HV-S6 換算後的位址。
  - 不符時記錄:RETAIN / CONSTANT 區段的錯誤訊息,以及 TIA 建議的寫法(例:改到背景 DB 或全域 DB)。

- [ ] **HV-S5 %M 位元與 %MW 字組的位元組順序**(P2;來源 M37)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/shared_memory.st --format scl -o hv_s5_shared_memory.scl`
  - 步驟:依檔頭建立 PLC 變數後產生區塊;把 `%I0.0` 設為 TRUE(start),讀 `%MW0`;再把 `%I0.1` 設為 TRUE(stop),讀 `%MW0`。實機用監看表強制;**PLCSIM 用 SIM table 設定輸入**。
  - 虛擬 PLC:`plc-st run examples/shared_memory.st --cycles 2 --set start=TRUE --profile siemens-s7-1500` → `status=256`
  - 虛擬 PLC:`plc-st run examples/shared_memory.st --cycles 2 --set start=TRUE --set stop=TRUE --profile siemens-s7-1500` → `status=128`
  - 預期:Siemens 為 big-endian:`%M0.0` 是 `%MW0` 的 bit 8(只按 start → `%MW0` = 16#0100 = 256),`%M1.7` 是 bit 7(start+stop → 16#0080 = 128)。
  - 不符時記錄:兩種情況下 `%MW0` 的實際值(十六進位)。

- [ ] **HV-S6 PLC 變數表 xlsx 匯入與位址換算**(P2;來源 M38 / M39)
  - 環境:TIA Portal V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st tags examples/points_addr.csv --format tia -o hv_s6_tags_tia.xlsx`
  - 步驟:PLC 變數 →「匯入」→ 選 `hv_s6_tags_tia.xlsx`。
  - 預期:匯入 PLC Tags 6 筆、User Constants 1 筆(`MAX_COUNT` = 1000);`speed` 由 IEC `%QW2` 換算為 `%QW4`;
    `total`、`batch` 自動配置 `%MD0`、`%MD4`;`total` 需在「保持性」範圍內(匯出警告已提醒)。
  - 不符時記錄:匯入錯誤訊息(欄位名稱、工作表名稱、位址格式)。

- [ ] **HV-S7 S7-1200 / S7-1500 型別支援(LTIME、DT)**(P3;來源 A2b)
  - 環境:TIA Portal V____ ・ CPU ________(S7-1200 與 S7-1500 各一)・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/datetime_demo.st --format scl -o hv_s7_datetime.scl`
  - 檢查器:`plc-st check examples/datetime_demo.st --profile siemens-s7-1200`(預期回報 `DT`、`LTIME` 兩個型別錯誤);`siemens-s7-1500` 無錯誤。
  - 預期:S7-1200 編譯時 `DT`、`LTIME` 報錯(S7-1200 用 `DTL`),其餘 `TOD`、`DATE`、`TIME` 函式可編譯;S7-1500 全部可編譯。
  - 不符時記錄:實際不支援的型別/函式清單(用來修正 `plc_st/profiles.py` 的 S7-1200 / S7-1500 型別表)。

- [ ] **HV-S8 TOD 型別與常數:BM-29 照明時段**(P3;來源 C3)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/29_lighting_tod/reference.st --format scl -o hv_s8_bm29.scl`
  - 預期:`TOD`(TIA 為 `Time_Of_Day`)與 `TOD#18:00:00` 常數被接受;跨午夜時段(例 22:00 → 06:00)判斷與情境一致。
  - 不符時記錄:TOD 宣告或比較運算的錯誤訊息。

- [ ] **HV-S9 列舉 → 整數字面量 + 名稱註解**(P2;來源 E2b;S7-1200 狀態機最常用的寫法)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/enum_station.st --format scl -o hv_s9_enum.scl`
  - 步驟:依共同步驟產生區塊並編譯;監看表:`I_EStopOk`、`I_PressUp` = TRUE,`I_Mode` 先維持初值,按 `I_Start` → `seq` 不動;
    `I_Mode` = 2 → `seq` = 10;`I_InPos` = TRUE → 20 → 約 200 ms 後 30。
  - 預期:TIA 沒有使用者列舉型別,匯出檔把 `E_Seq` 宣告成 `INT`、引用寫成 `20 (*E_Seq#SETTLE*)`(含 CASE 標籤 `0 (*E_Seq#IDLE*):`),
    檔頭 `//` 註解列出對照表;編譯 0 錯誤;`I_Mode` 初值 1(MANUAL,IEC 規定未給初值的列舉 = 第一個成員,不是 0);
    時序與虛擬 PLC 情境一致(`plc-st test examples/enum_station.st examples/enum_station.scenario.json` PASS)。
  - 不符時記錄:CASE 標籤後的 `(* *)` 註解、`"IndexStation_FB"` 的 `VAR_INPUT` 初值是否被接受。監看表變數加上 `"IndexStation_DB".` 前綴。

- [ ] **HV-S10 FB 實例陣列 → 多重背景陣列、PROGRAM → FB + 背景 DB + OB**(P1;來源 E3b;多軸 / 多工站程式的基本寫法)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 韌體 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/fb_array_axes.st --format scl -o hv_s10_fb_array.scl`
  - 探測:`plc-st export examples/hw_validation/e3b_fb_array0.st --format scl -o hv_s10_probe.scl`
  - 步驟:依共同步驟產生區塊並編譯(產生 FB `"FB_Axis"`、FB `"MultiAxis_FB"`、背景 DB `"MultiAxis_DB"`、OB `"MultiAxis"`);
    監看表加入 `"MultiAxis_DB".I_Start`、`I_Stop`、`I_Reset`、`Q_AllInPos`、`Q_Fault`、`ax[3].MoveTime`。按 `I_Start` → 約 300 ms 後 `Q_AllInPos` = TRUE;
    `I_Stop` → 把 `ax[3].MoveTime` 改為 `T#3s` → 再按 `I_Start` → 約 1 s 後 `Q_Fault` = TRUE、全部停止;`ax[3].MoveTime` 改回 `T#300ms`、`I_Reset` → 故障清除。
    探測程式另外產生區塊,冷啟動後讀 `"E3B_FbArray0_DB"` 的四個輸出。
  - 預期:`ax : ARRAY[1..4] OF "FB_Axis"` 在 FB 的 Static 區成為多重背景陣列,`ax[i](...)` 以變數索引呼叫可編譯;`"FB_Axis"` 內 `tMove : TON_TIME`;
    OB 本體只有 `"MultiAxis_DB"();`;時序與虛擬 PLC 情境一致(`plc-st test examples/fb_array_axes.st examples/fb_array_axes.scenario.json` PASS)。
    探測程式:`q_sum` = 34、`q_first` = 10、`q_last` = 7、`q_done` = TRUE。
  - 不符時記錄:多重背景陣列宣告或以變數索引呼叫的錯誤訊息(較舊的 TIA 版本 / CPU 韌體可能不支援,請附版本)、OB 的類型與編號、背景 DB 的產生方式。

- [ ] **HV-S11 S7-1200 硬體型錄:點數、訂貨號與預設 I/O 位址**(P2;來源 E11 H1;機架組態的位址自動配置與點位表交叉檢查以此為準)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 韌體 V____ ・ 擴充模組 / 訊號板 ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st hw list`(型錄與預設位址表;驗證包中為 `hv_s11_hw.txt`,完整表格見 `docs/hardware_catalog.md`)、
    `plc-st hw check examples/rack/s7_1200_demo.json`(下面「沒有實際模組時」那 4 個模組的機架組態與每個模組的位址;驗證包中為 `hv_s11_hw_check.txt`)、
    `plc-st hw sheet examples/rack/s7_1200_demo.json -o hv_s11_s12_sheet.md`(E11 H5 實機對照表:每個模組的預期位址與「實際位址」空欄、HV-S12 的類比測試點)、
    `plc-st tags examples/rack/tank_unassigned.csv --format tia --rack examples/rack/s7_1200_demo.json -o hv_s11_tags_rack.xlsx`(E11 H5:點位表沒有位址的點依機架配置的 PLC 變數表)
  - 步驟:新專案 →「新增裝置」選實驗室的 CPU(版本與韌體要選對)→ 在裝置檢視把實際使用的擴充模組**依插槽順序**拖到插槽 2、3…
    (有訊號板也放上),**不要手動改位址** → 打開「裝置總覽」(Device overview),逐列記下 I address / Q address 與訂貨號。
    沒有實際模組時,用 SM 1221 DI16(插槽 2)、SM 1222 DQ16(插槽 3)、SM 1231 AI4(插槽 4)、SM 1232 AQ2(插槽 5)。
  - 預期:CPU 內建 DI / DQ = I / Q 0 起、AI = I 64 起(CPU 1215C / 1217C 的 AQ = Q 64 起)、訊號板 = 數位 4 / 類比 80 起;
    插槽 n 的數位模組 = 4 × n 起、類比模組 = 64 + 16 × n 起(上例:I 8…9、Q 12…13、I 128…135、Q 144…147);
    點數、訂貨號、模組寬度與 plc-st hw show(後接型號或訂貨號)顯示的相同。型錄中標「推定」的(插槽 3–9、類比模組)是這一項主要要確認的內容。
    結果直接填在 `hv_s11_s12_sheet.md` 的「實際位址」欄。
  - 標籤表(E11 H5):PLC 變數 →「匯入」選 `hv_s11_tags_rack.xlsx`。預期:匯入 0 錯誤;`I_StartPB`…`I_LevelLow` = %I0.0–%I0.4、
    `Q_Pump` / `Q_Valve` = %Q0.0 / %Q0.1(都在 CPU 內建 I/O 上,不會超出 CPU 1214C 的 14 點 DI / 10 點 DQ);
    INT 輸入 `level` 沒有位址 → 放 %MW0(依機架只自動配置 BOOL 數位點,匯出警告列出機架空的 AI 通道)、`sp_level` = %MW2。
  - 不符時記錄:裝置總覽截圖(含插槽、I address、Q address、型號、訂貨號欄)與模組拖入的順序(TIA 可能依加入順序而不是插槽配置位址)。
    也請把實際位址寫進機架組態檔的 `start`(例 `{"model": "SM 1231 AI4", "start": {"AI": 96}}`),再跑一次 plc-st hw check 確認沒有重疊,連同組態檔回報;
    插槽中間留空(例只放插槽 2 與 4)時 CPU 的反應(組態錯誤或模組錯位)也請記錄(E11 H2 目前只發警告)。

- [ ] **HV-S12 S7-1200 類比模組換算:原始值、上溢 / 下溢、4–20 mA 斷線**(P2;來源 E11 H4;虛擬 PLC 的類比輸入模擬、情境 `{"eng": 50}` / `"wire_break"` 以此為準)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 韌體 V____ ・ 類比模組 ________ ・ 訊號源(電流源 / 電壓源 / 傳送器)________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`examples/rack/tank_s7_1200.st`(液位槽,AI_Level = SM 1231 AI4 通道 0、4–20 mA;斷線 / 超量程 → 停機警報)、
    `examples/rack/tank_s7_1200.scenario.json`(虛擬 PLC 的預期)、`plc-st hw show "SM 1231 AI4"`(量程與原始值表)、
    `hv_s11_s12_sheet.md` 的「HV-S12 類比換算」(每個類比通道的測試點、預期原始值 / 輸出,實際值填在表中)、
    `plc-st tags examples/rack/tank_s7_1200.csv --format tia --rack examples/rack/s7_1200_demo.json -o hv_s12_tags_rack.xlsx`(E11 H5:類比點註解附通道與量程)
  - 步驟:裝置組態把 SM 1231 AI4 通道 0 設為「電流 4–20 mA」並**啟用斷線診斷**(通道 1 同一組也設電流),通道 0 接可調電流源;
    監看表看 `AI_Level`(%IW128),依序給 4 / 12 / 20 / 21.6 / 23.5 mA,再拔掉接線(斷線),最後回到 12 mA;
    另把 SM 1232 AQ2 通道 0 設 4–20 mA,用電表量 `AQ_ValvePos` = 0 / 13824 / 27648 / 32767 時的輸出電流。
  - 預期(型錄,待確認):AI 4 mA = 0、12 mA = 13824、20 mA = 27648、21.6 mA ≈ 30413(上衝)、> 22.81 mA = 32767(上溢);
    斷線(< 1.185 mA)= -32768(下溢),通道燈紅、模組 DIAG 紅並產生診斷中斷;AQ 13824 = 12 mA、32767(上溢)= STOP 模式替代值(預設 0 mA)。
    匯入 `hv_s12_tags_rack.xlsx` 後 `AI_Level` 的註解結尾為 `[插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %]`(註解若被截斷,記下 TIA 註解欄的長度上限)。
  - 不符時記錄:斷線時的實際原始值(-32768 或 32767,是否與「啟用斷線診斷」設定有關)、通道燈 / DIAG 的顏色與閃爍、
    CPU 診斷緩衝區訊息;以及 CPU 內建 AI(0–10 V)輸入負電壓或超過 11.76 V 時的讀值。結果請回報,以修正 `plc_st/analog.py` 與型錄。

- [ ] **HV-S13 多軸綜合範例:多 POU 合併的 SCL 與位址依機架的 PLC 變數表**(P1;來源 E12 / E8;與實際設備同類型的整合驗收)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 韌體 V____ ・ 擴充模組 ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/multiaxis/lift4.st --format scl -o hv_s13_lift4.scl`(四柱同步升降平台,手冊第 15 節;多 POU 工作區合併後的 TYPE + `FB_Axis` + `PROGRAM Lift4`)、
    `plc-st tags examples/multiaxis/lift4.csv --format tia --rack examples/multiaxis/rack.json -o hv_s13_tags_rack.xlsx`(52 點,位址依機架)、
    `plc-st hw check examples/multiaxis/rack.json --tags examples/multiaxis/lift4.csv`(組態與點位表交叉檢查都沒有問題;驗證包中為 `hv_s13_hw.txt`)
  - 虛擬 PLC 參考:`plc-st test examples/multiaxis/lift4.st examples/multiaxis/lift4.scenario.json`(完整動作 38 步 PASS、CASE 14/14、21 條設備回授、模擬約 5 h;驗證包中為 `hv_s13_test.txt`)
  - 步驟:① 裝置組態同 HV-S11 的原型:CPU 1214C DC/DC/DC、插槽 2 SM 1221 DI16、插槽 3 SM 1222 DQ16、插槽 4 SM 1231 AI4(通道 0 / 1 設電流 4–20 mA;插槽 5 有沒有 SM 1232 都可以)。
    ② PLC 變數 →「匯入」`hv_s13_tags_rack.xlsx`(SCL 檔頭的 `// === PLC 變數表` 註解是同一份清單,匯入 xlsx 後不必手動建立)。
    ③ 外部原始檔加入 `hv_s13_lift4.scl` → 從原始檔產生區塊 → 編譯。
    ④ **冒煙測試(不必接回授)**:下載到 PLCSIM(或實機)後冷啟動,用 SIM table(實機用監看表)依序操作,監看 `"Lift4_DB".seq`、`"Lift4_DB".alarmAt`、
    `"Lift4_DB".ax[1].State`、`"Lift4_DB".ax[1].FaultAt` 與 `"Q_Ax1_Unlock"`…`"Q_Ax4_Unlock"`、`"Q_RunLamp"`、`"Q_AlarmLamp"`:
    a. 上電(輸入全部 FALSE,急停迴路未正常)→ 警報;
    b. `I_EStopOk`、`I_GuardOk`、`I_StopOk` 設 TRUE(`AI_Load` 維持 0 = 0 t)→ 警報保持(`seq` 仍為 90);按一下 `I_ResetPB` → 待機;
    c. 按一下 `I_RaisePB` → 上電順序第一步:四軸解除鎖銷;
    d. 不給鎖銷回授,等 2 s(`FB_Axis` 的 StepTimeout)→ 四軸逾時故障 → 警報、輸出全部 OFF;
    e. 按住 `I_ResetPB` 約 0.5 s → 四軸回到 LOCKED、待機。
  - 虛擬 PLC:`plc-st run examples/multiaxis/lift4.st --cycles 3 --scan-ms 100` → `seq=90` `alarmAt=0` `Q_AlarmLamp=TRUE` `Q_Ax1_Unlock=FALSE`
  - 虛擬 PLC:`plc-st run examples/multiaxis/lift4.st --cycles 12 --scan-ms 100 --at 2:I_EStopOk=TRUE --at 2:I_GuardOk=TRUE --at 2:I_StopOk=TRUE --at 4:I_ResetPB=TRUE --at 6:I_ResetPB=FALSE --at 8:I_RaisePB=TRUE --at 10:I_RaisePB=FALSE` → `seq=10` `Q_RunLamp=TRUE` `Q_Ax1_Unlock=TRUE` `Q_Ax4_Unlock=TRUE` `Q_AlarmLamp=FALSE`
  - 虛擬 PLC:`plc-st run examples/multiaxis/lift4.st --cycles 40 --scan-ms 100 --at 2:I_EStopOk=TRUE --at 2:I_GuardOk=TRUE --at 2:I_StopOk=TRUE --at 4:I_ResetPB=TRUE --at 6:I_ResetPB=FALSE --at 8:I_RaisePB=TRUE --at 10:I_RaisePB=FALSE` → `seq=90` `alarmAt=10` `Q_Ax1_Unlock=FALSE` `Q_Ax4_Unlock=FALSE` `Q_AlarmLamp=TRUE`
  - 虛擬 PLC:`plc-st run examples/multiaxis/lift4.st --cycles 50 --scan-ms 100 --at 2:I_EStopOk=TRUE --at 2:I_GuardOk=TRUE --at 2:I_StopOk=TRUE --at 4:I_ResetPB=TRUE --at 6:I_ResetPB=FALSE --at 8:I_RaisePB=TRUE --at 10:I_RaisePB=FALSE --at 42:I_ResetPB=TRUE --at 45:I_ResetPB=FALSE` → `seq=0` `alarmAt=10` `Q_AlarmLamp=FALSE`
  - 預期:產生 `FUNCTION_BLOCK "FB_Axis"`、`FUNCTION_BLOCK "Lift4_FB"`、背景 DB `"Lift4_DB"`、`ORGANIZATION_BLOCK "Lift4"`,編譯 0 錯誤:
    `ax : ARRAY[1..4] OF "FB_Axis"` 成為多重背景陣列(同 HV-S10)、列舉為 `INT` + 數值字面量與名稱註解(同 HV-S9;`FB_Axis` 的 `State`、`FaultAt` 也是 `INT`)、
    `VAR RETAIN`(`nLifts`、`nLube` : `UDINT`)與 `VAR CONSTANT`(`LUBE_INTERVAL : TIME := T#2h`)被接受(同 HV-S4)、計時器為 `TON_TIME`、按鈕上升緣為 `R_TRIG`;
    變數表匯入 52 筆 0 錯誤,`AI_Load` = %IW128 的註解結尾為 `[插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…20 t]`;
    冒煙測試 a–e 的監看值同上列虛擬 PLC 結果:`seq` 依序 90(ALARM)→ 90 → 0(IDLE)→ 10(POWER_UP)→ 90 → 0,`ax[1].State` 在 c 為 10(UNLOCKING)、d 為 90(FAULT)、e 為 0(LOCKED);
    d 之後 `alarmAt` = 10(在 POWER_UP 發生)、四軸 `FaultAt` = 10(在 UNLOCKING 逾時),復歸後兩者都保留原值。
    完整的上升 / 下降需要 20 個回授訊號(每軸鎖銷、伺服就緒、煞車、上下極限),在虛擬 PLC 以設備回授模型驗證(見「虛擬 PLC 參考」);
    有實際機構時再依 `examples/multiaxis/lift4.scenario.json` 的步驟逐步對照。
  - 不符時記錄:編譯錯誤訊息與行號(先確認用到同類寫法的 HV-S4 / S9 / S10 是否通過)、變數表匯入錯誤;冒煙測試哪一步、哪個變數不同(含實際值)。

- [ ] **HV-S14 現場假設(ASSUMPTIONS)註解與中文註解是否保留**(P2;來源 E10;「產生」/「匯出」頁的現場假設檢核卡列的就是這些項目)
  - 環境:TIA Portal V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/sop_conveyor.st --format scl -o hv_s14_assumptions.scl`(範例廠內 SOP 的二號輸送線,檔頭「現場假設」6 項;
    `plc-st assumptions examples/sop_conveyor.st` 列出這 6 項)
  - 背景:廠牌軟體匯入時通常不保留區塊以外的檔頭註解,所以匯出器把程式中的假設整理成
    `(* ASSUMPTIONS (field wiring / electrical; confirm on site before commissioning): … *)` 放在**程式本體的開頭**(SCL 是 `"ConveyorLine_FB"` 的 `BEGIN` 之後)。
  - 步驟:依共同步驟產生區塊(不必下載);打開 `"ConveyorLine_FB"`,看程式本體開頭,以及介面中變數的中文註解(例 `I_StopOk` 的「停止按鈕(常閉…)」)。
  - 預期:本體第一段就是上述 `(* ASSUMPTIONS … *)` 區塊註解,6 項都在、順序與上面 assumptions 指令列出的相同、中文沒有亂碼;介面的中文註解正常顯示。
    檔頭的 `//` 註解(列舉對照表、PROGRAM → FB 的說明)在區塊以外,不保留是預期行為。
  - 有控制規格的程式(E14、E17)另外看一份:`plc-st export examples/geothermal/geothermal.st --format scl -o hv_s14_spec_assumptions.scl`,打開 `"GeoAux_FB"`。
    預期本體開頭的假設區塊有 23 項,包含點位極性(例「StopPB(%I0.3):NC 接點,TRUE = 未按下」)、**安全責任清單**(例「安全責任「EmergencyStop」:認證安全繼電器」)與規格簽核雜湊。
  - 不符時記錄:假設區塊被刪掉、被移到別處(例如區塊屬性的「註解」欄)或變成亂碼;中文亂碼時依共同步驟改存「UTF-8(有 BOM)」再匯入,
    記下哪一種編碼可以(用來決定 SCL 匯出是否加 BOM)。

- [ ] **HV-S15 機架視圖燈號與實機對照:I/O 通道燈、CPU STOP 時的輸出、MAINT / ERROR**(P3;來源 E11 H3;「模擬」頁機架卡片的燈號是虛擬 PLC 變數值的示意)
  - 環境:TIA Portal V____ ・ CPU ________ ・ 韌體 V____ ・ 擴充模組 ________ ・ 日期 ____ ・ 結果 ☐(PLCSIM 沒有模組燈號,需要實機)
  - 檔案:`examples/rack/tank_s7_1200.st`(液位槽;示範機架 `examples/rack/s7_1200_demo.json`,與 HV-S12 相同的模組與接線,可接著做)、
    `plc-st export examples/rack/tank_s7_1200.st --format scl -o hv_s15_tank.scl`
  - 步驟:① Web「模擬」頁機架卡片「試用:液位槽範例」→ 單步開始互動模擬,點燈號(或 I/O 面板)讓 `I_StopOk`、`I_EStopOk`、`I_LevelLow`、`I_PumpFb` = TRUE,
    類比輸入模擬列把 `AI_Level` 設為 12 mA(50 %),按一下 `I_StartPB` → 記下機架圖亮的燈。
    ② 實機下載同一支程式,用實際開關(或強制表)給相同的輸入、AI 通道 0 接 12 mA → 逐顆對照 CPU、SM 1221、SM 1222 的通道燈與 SM 1232 的輸出。
    ③ TIA 線上把 CPU 切到 STOP → 記下輸出(`Q_Pump` %Q0.0、`Q_Valve` %Q0.1、`AQ_ValvePos` 的實際電流)與燈號;Web 按「暫停」對照機架圖。
    ④ 用強制表強制一個輸入(例 `%I8.0:P`)→ 記下 MAINT 燈,以及輸入通道燈跟著實際接線還是強制值。
    ⑤(選做)TIA 裝置組態把插槽 3 換成不同的模組再下載(組態不符)→ 記下 CPU ERROR、該模組 DIAG 的亮法;CPU 內建 AI 0 給超過 11.76 V(上溢)時 CPU 有沒有燈號或診斷訊息。
  - 預期(機架圖,①③④ 由 `tests/ui_f1a.js` 實際操作驗證):①亮 CPU DI .1 / .2、SM 1221 DI .1 / .2、CPU DQ .0(`Q_Pump`)/ .1(`Q_Valve`,液位 50 % > 20 %),
    SM 1222 DQ .0(`Q_AlarmLamp`)不亮,`AQ_ValvePos` = 13824(12 mA),RUN/STOP 綠;③機架圖暫停時 RUN/STOP 黃、輸出燈**維持最後的值**;
    ④機架圖的 MAINT 燈不會亮(示意);⑤機架組態錯誤時 CPU ERROR 紅、該模組 DIAG 紅。
    實機(依 S7-1200 系統手冊,待確認):②通道燈與虛擬 PLC 的變數值一致;③STOP 時數位輸出改為替代值(預設 OFF)、類比輸出依「對 CPU STOP 的反應」設定,RUN/STOP 黃;
    ④強制時 MAINT 黃燈。
  - 不符時記錄:每顆燈的實際顏色與亮 / 閃爍,STOP 時各輸出的實際值,以及 TIA 裝置組態中「對 CPU STOP 的反應」的設定值;
    結果用來決定機架視圖在暫停 / STOP 時是否改顯示替代值、MAINT / ERROR / DIAG 的亮法是否要改。

## 3. Rockwell Studio 5000 Logix Designer

共同步驟:匯出的 L5X 是 **Program**(`TargetType="Program"`)。在控制器的 Task(例 MainTask)上右鍵 →「Add」→「Import Program…」→ 選 `.L5X`;
匯入對話框若提示衝突,選「Create」。之後 Verify Controller。

- [ ] **HV-R1 基本匯入:BM-01 → L5X**(P1)
  - 環境:Studio 5000 V____ ・ 控制器 ________(或 Emulate)・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/01_motor_start_stop/reference.st --format l5x -o hv_r1_bm01.L5X`
  - 預期:匯入 Program `MotorStartStop`(Program 標籤 start/stop/overload/reset/motor/fault_lamp,`Usage` Input/Output)、
    ST Routine `MainRoutine`(開頭是 `IF S:FS THEN` 區塊:第一次掃描把 `motor`、`fault_lamp` 設回 0);Verify 0 錯誤;執行行為同 HV-S1。
  - 不符時記錄:匯入錯誤(XML 屬性、SoftwareRevision 版本 `v32.00`)或 Verify 錯誤。

- [ ] **HV-R2 IEC 計時器需改寫:BM-02 → L5X**(P1;來源 M30 方言訊息)
  - 環境:Studio 5000 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st --format l5x -o hv_r2_bm02.L5X`
  - 檢查器:`plc-st check plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st --profile rockwell`(預期 2 個方言警告:TOF → TOFR、`T#` → DINT 毫秒)
  - 預期:匯入成功但 **Verify 在 `coast(IN := …, PT := T#2s)` 報錯**(Logix 沒有 IEC TOF 與 `T#`);依警告把 `coast` 標籤型別改為 `FBD_TIMER`,
    本體改為 `coast.PRE := 2000; coast.TimerEnable := fwd OR rev; TOFR(coast);`(`coast.Q` 改讀 `coast.DN`)後 Verify 通過。
  - 注意:匯出的 `coast` 標籤型別目前是 `TIMER`(階梯圖 TON/TOF 用);D3 已把方言警告改為「ST 的 TOFR 用 `FBD_TIMER`」,
    若確認 ST 中 `TIMER` 不能搭配 TOFR,匯出器的標籤型別也會改為 `FBD_TIMER` / `FBD_COUNTER`。
  - 不符時記錄:若未改寫就 Verify 通過,或改寫後仍失敗,請附訊息(用來修正 `plc_st/dialect.py` 的 Logix 對應建議)。

- [ ] **HV-R3 多維陣列 Tag `Dimensions` 分隔符**(P2;來源 M29)
  - 環境:Studio 5000 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/hw_validation/l5x_arrays.st --format l5x -o hv_r3_l5x_arrays.L5X`
  - 預期:Tag `m`、`m_copy` 的 `Dimensions="2 3"`(空白分隔)可匯入為 `INT[2,3]`。
  - 不符時記錄:若報錯,把 L5X 中兩處 `Dimensions="2 3"` 改為 `Dimensions="2,3"` 再匯入,記下哪一種成功。

- [ ] **HV-R4 陣列初值 `<Array>` 資料**(P2;D3 新增)
  - 環境:Studio 5000 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:同 HV-R3(`hv_r3_l5x_arrays.L5X`)。
  - 預期:Tag `m` 匯入後的值為 `m[0,0..2]` = 1, 2, 3、`m[1,0..2]` = 4, 5, 6(L5X 內為
    `<Data Format="Decorated"><Array DataType="INT" Dimensions="2,3" Radix="Decimal"><Element Index="[0,0]" Value="1"/>…`)。
    D3 之前陣列初值匯出時被丟掉(匯入後全為 0,與虛擬 PLC 不同),本項確認新寫法。
  - 不符時記錄:匯入錯誤訊息,或匯入後 `m` 的實際值。

- [ ] **HV-R5 COP 改寫與 AOI 陣列 InOut**(P2;來源 M36)
  - 環境:Studio 5000 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:同 HV-R3。
  - 虛擬 PLC:`plc-st run examples/hw_validation/l5x_arrays.st --cycles 10` → `m_sum=7` `snap0=50` `snap4=10` `hist_len_ok=TRUE`
  - 預期:AOI `ShiftReg` 的 `buf` 參數為 `INT[5]`、`Usage="InOut"`;程式中 `snap := hist` 與 `m_copy := m` 改寫為
    `COP(hist[0], snap[0], 5);`、`COP(m[0,0], m_copy[0,0], 6);`;Verify 通過,RUN 後 5 次掃描以上監看值同虛擬 PLC。
  - 不符時記錄:Verify 錯誤或監看值。

- [ ] **HV-R6 自訂 FUNCTION_BLOCK → Add-On Instruction**(P2;來源 M35)
  - 環境:Studio 5000 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/aoi_l5x.st --format l5x -o hv_r6_aoi.L5X`
  - 預期:匯入後出現 AOI `Latch`、`Accum`(含 EnableIn/EnableOut、Input/Output、InOut `shared`、LocalTags 與 `DefaultData` 初值,
    `Accum.buf` 初值 1, 2, 3, 4);兩個 AOI 各有 `Logic` 與 `Prescan` 兩個常式,屬性「Prescan」已勾選;
    `Latch` 內的 `R_TRIG` **預期 Verify 報錯**,需依方言警告改為 `OSRI`。
  - 不符時記錄:`DefaultData` 格式、InOut 參數的 `Radix` 屬性、AOI 版本屬性的錯誤訊息。

- [ ] **HV-R7 純量 `<Data>` 初值與 Constant 標籤**(P2;來源 M34)
  - 環境:Studio 5000 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/qualifiers_m34.st --format l5x -o hv_r7_qualifiers.L5X`
  - 預期:`N` = 4、`MAX_COUNT` = 1000 為 Constant 標籤;`slots` 初值 1, 2, 3, 4;`total` 一般標籤(Logix 標籤本來就保持)。
  - 不符時記錄:匯入後標籤值與 Constant 屬性。

- [ ] **HV-R8 標籤 CSV(Import Tags)**(P2;來源 M38)
  - 環境:Studio 5000 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st tags examples/points.csv --format logix -o hv_r8_tags.csv`
  - 步驟:Tools →「Import」→「Tags and Logic Comments…」→ 選 CSV(控制器範圍)。
  - 預期:匯入 `start`、`stop`、`motor`(BOOL)、`cnt`(INT)等標籤,說明欄為點位表註解(含中文)。
  - 不符時記錄:CSV 版本列(`0.3`)、欄位或編碼的錯誤訊息。

- [ ] **HV-R9 ALIAS 列**(P2;來源 M39)
  - 環境:Studio 5000 V____ ・ I/O 模組:輸入槽 1、輸出槽 2(或依實際修改指令)・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st tags examples/points_addr.csv --format logix --logix-slots I=1,Q=2 -o hv_r9_alias.csv`
  - 預期:`start` → `Local:1:I.Data.0`、`sensor` → `Local:1:I.Data.1`、`motor` → `Local:2:O.Data.0` 的 ALIAS 標籤;`speed` 為一般 INT 標籤。
  - 不符時記錄:ALIAS 列(`SPECIFIER` 欄)的錯誤訊息;模組資料成員名稱若不是 `Data`,記下實際名稱。

- [ ] **HV-R10 列舉 → INT / DINT 標籤 + 數值字面量**(P3;來源 E2b)
  - 環境:Studio 5000 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/enum_station.st --format l5x -o hv_r10_enum.L5X`
  - 預期:Logix 沒有列舉型別,`seq`、`I_Mode` 為 `INT` 標籤(無號基底的列舉改用 `DINT`),`I_Mode` 的 `<Data>` 初值 1;
    MainRoutine 第 0–2 行是 `//` 對照表註解,本體 `seq := 90 (*E_Seq#ALARM*);`、CASE 標籤 `0 (*E_Seq#IDLE*):` 可驗證(Verify)。
    計時器另依 HV-R2 改寫。
  - 不符時記錄:CASE 標籤後註解或 `//` 註解行的錯誤訊息。

- [ ] **HV-R11 自訂 FB 實例陣列 → AOI 標籤陣列**(P2;來源 E3b)
  - 環境:Studio 5000 V____ ・ 控制器 ________(或 Emulate)・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/hw_validation/e3b_fb_array0.st --format l5x -o hv_r11_aoi_array.L5X`
  - 虛擬 PLC:`plc-st run examples/hw_validation/e3b_fb_array0.st --cycles 12` → `q_sum=34` `q_first=10` `q_last=7` `q_done=True`
  - 預期:匯入 AOI `FB_Cnt` 與 Program 標籤 `ax`(DataType `FB_Cnt`、`Dimensions="4"`);MainRoutine 的呼叫改寫為
    `ax[i].Go := run AND scans > i;` + `FB_Cnt(ax[i]);`(以陣列元素當 AOI 背景標籤、變數索引),Verify 通過;RUN 後監看值同虛擬 PLC。
  - 注意:Logix 陣列從 0 起算,下界不是 0 的 FB 實例陣列(例 `ARRAY[1..4] OF FB_Axis`)匯出時明確報錯;
    `ARRAY OF TON` 等標準 FB 陣列不匯出(Logix ST 沒有 IEC 計時器呼叫,需改成 `FBD_TIMER` 陣列 + `TONR`,見 HV-R2)。
  - 不符時記錄:Verify 錯誤(AOI 背景標籤能否用變數索引的陣列元素)。

- [ ] **HV-R12 MainRoutine 中的現場假設(ASSUMPTIONS)註解與中文註解**(P3;來源 E10)
  - 環境:Studio 5000 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/sop_conveyor.st --format l5x -o hv_r12_assumptions.L5X`(同 HV-S14 的二號輸送線,6 項現場假設)
  - 預期:匯入 Program `ConveyorLine` 後打開 ST Routine `MainRoutine`:第 0–1 行是 `//` 列舉對照表、第 2–9 行是
    `(* ASSUMPTIONS (field wiring / electrical; confirm on site before commissioning): … *)` 區塊(6 項),中文沒有亂碼(L5X 是 UTF-8,XML 宣告 `encoding="UTF-8"`);
    這些註解在 Verify 時不產生錯誤(計時器 `tmrStep` 等的 Verify 錯誤屬於 HV-R2,依該項改寫)。
  - 不符時記錄:註解被刪除或亂碼、多行 `(* *)` 註解或 `//` 註解的錯誤訊息。

- [ ] **HV-R13 運轉中斷電再上電:馬達不可自己重新啟動**(P1;來源 F2)
  - 環境:Studio 5000 V____ ・ 控制器 ________(**要實機**;沒有實機時以 PROGRAM → RUN 切換代替,並註明)・ 日期 ____ ・ 結果 ☐
  - 為什麼要做:Logix 的標籤斷電後保留舊值(ST 的 `:=` 是保持式指派),和 IEC 的非 RETAIN 變數相反。
    F2 之前匯出的程式在復電後 `motor` 仍為 1,會自己重新啟動;現在 MainRoutine 開頭以 `IF S:FS THEN` 把非 RETAIN 變數設回初值,AOI 則用 Prescan 常式。
  - 檔案:HV-R1 的 `hv_r1_bm01.L5X`,以及
    `plc-st export plc_st/benchmark_tasks/10_estop_reset/reference.st --format l5x -o hv_r13_bm10.L5X`(計時器先依 HV-R2 改寫)
  - 步驟:**輸出不接實際負載**。① 起動到 `motor` = 1 → 切斷控制器電源 10 秒 → 送電(鑰匙在 RUN)。② 同一支程式在 RUN 中切到 PROGRAM 再切回 RUN。
    ③ BM-10 在 `safety_ok` = 1、`motor` = 1 時重做 ①②,期間 `estop_ok`、`door_closed` 保持 1。
    ④ 保持的 FB 實例(F2f):把 `examples/aoi_l5x.st` 第 32 行的 `VAR` 改為 `VAR RETAIN` 再匯出一次,`start` 按兩次後斷電再送電。
  - 預期:送電後第一次掃描起 `motor` = 0、`safety_ok` = 0,要再按復歸 / 啟動才會運轉;`examples/aoi_l5x.st` 匯入後送電,AOI 實例 `l1.q`、`l1.n` = 0。
    ④ 相反:`l1.n` 送電後仍是斷電前的值(2),兩個 AOI 的屬性「Prescan」都沒有勾選。
  - 虛擬 PLC:BM-10 在情境中加 `"restart": "warm"` 的步驟,`safety_ok`、`motor` 立即回到 FALSE。
  - 不符時記錄:哪個標籤保留了舊值、控制器韌體版本、AOI 的 Prescan 常式是否有匯入。

## 4. Mitsubishi GX Works3(iQ-R / iQ-F)

共同步驟:匯出的 `.txt` 分三段——結構體定義(若有)、**標籤表**(Tab 分隔)、**ST 本體**。標籤表各段直接從文字編輯器複製,
貼到「標籤設定」(全域或區域)表格;ST 本體貼到 ST 程式本體編輯器;轉換(全部轉換)。

- [ ] **HV-M1 基本匯入:BM-01**(P1)
  - 環境:GX Works3 V____ ・ CPU ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/01_motor_start_stop/reference.st --format gxworks -o hv_m1_bm01.gx.txt`
  - 預期:標籤表 `Class / Label Name / Data Type / Initial Value` 欄位順序可直接貼上(`Bit` 型別);ST 本體轉換 0 錯誤;行為同 HV-S1。
  - 不符時記錄:貼上後錯位的欄位、轉換錯誤訊息。

- [ ] **HV-M2 計時器 FB 實例:BM-02**(P1)
  - 環境:GX Works3 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st --format gxworks -o hv_m2_bm02.gx.txt`
  - 預期:`coast` 的型別需手動選 GX Works3 的 `TOF` 函式塊(或 `TOF_10`);`T#2s` 被接受;時序同 HV-S2。
  - 不符時記錄:實例型別名稱與 PT 寫法。

- [ ] **HV-M3 結構體定義表與陣列型別寫法**(P2;來源 M42)
  - 環境:GX Works3 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/struct_gx_sysmac.st --format gxworks -o hv_m3_struct.gx.txt`
  - 預期:「資料型別 → 結構體」新增後,`Structure / Label Name / Data Type / Initial Value` 成員列可貼上;
    標籤陣列型別目前寫成 `ARRAY[0..3] OF INT`——GX Works3 原生寫法可能是 `Word [Signed](0..3)`;結構體整體賦值可轉換。
  - 不符時記錄:成員表欄位順序、陣列型別實際接受的寫法(確認後 v1.1 backlog 的「MELSEC 陣列型別寫法」才會實作)。

- [ ] **HV-M4 全域標籤表貼上**(P2;來源 M38)
  - 環境:GX Works3 V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st tags examples/points.csv --format gxworks -o hv_m4_labels.gx.txt`
  - 預期:`Label Name / Data Type / Class / Assign (Device/Label) / Initial Value / Constant / Comment` 可貼上全域標籤表;裝置欄空白需手動指定 X/Y。
  - 不符時記錄:欄位順序。

- [ ] **HV-M5 iQ-F 型別支援**(P3;來源 A2b)
  - 環境:GX Works3 V____ ・ CPU FX5U(或其他 iQ-F)・ 日期 ____ ・ 結果 ☐
  - 檢查器:`plc-st check examples/datetime_demo.st --profile mitsubishi`(預期 `TOD`、`DATE`、`DT`、`LTIME` 共 5 個型別錯誤)
  - 預期:iQ-F 也不接受這些型別(日期時間以時鐘函式處理);若 GX Works3 其實接受某些型別,記下來修正 `plc_st/profiles.py`。

- [ ] **HV-M6 列舉 → Word [Signed] 標籤 + 數值字面量**(P3;來源 E2b)
  - 環境:GX Works3 V____ ・ CPU ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/enum_station.st --format gxworks -o hv_m6_enum.gx.txt`
  - 預期:GX Works3 沒有列舉型別,`seq`、`I_Mode` 為 `Word [Signed]` 標籤(`I_Mode` 初值 1);ST 本體的 `90 (*E_Seq#ALARM*)`、
    CASE 標籤 `0 (*E_Seq#IDLE*):` 轉換 0 錯誤;檔頭的對照表是 `(* *)` 註解,不必貼上。
  - 不符時記錄:CASE 標籤寫法的轉換錯誤。

## 5. Omron Sysmac Studio(NJ / NX)

共同步驟:匯出的 `.txt` 含**變數表**(Tab 分隔)與 **ST 本體**。變數表貼到 POU 的區域變數表(或全域變數表),ST 本體貼到 ST 編輯器;建置(Build)。

- [ ] **HV-O1 基本匯入:BM-01**(P1)
  - 環境:Sysmac Studio V____ ・ CPU ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/01_motor_start_stop/reference.st --format sysmac -o hv_o1_bm01.sysmac.txt`
  - 預期:變數表欄位可貼上;建置 0 錯誤;行為同 HV-S1。
  - 不符時記錄:欄位順序、建置錯誤。

- [ ] **HV-O2 計時器 FB 實例:BM-02**(P1)
  - 環境:Sysmac Studio V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st --format sysmac -o hv_o2_bm02.sysmac.txt`
  - 預期:`coast : TOF` 與 `T#2s` 被接受;時序同 HV-S2。

- [ ] **HV-O3 結構體成員初值、STRUCT 整體賦值**(P2;來源 M42)
  - 環境:Sysmac Studio V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/struct_gx_sysmac.st --format sysmac -o hv_o3_struct.sysmac.txt`
  - 預期:Data Types → Structures 表(`Structure / Member / Base Type / Initial Value`)可貼上;變數初值 `(a := 1)`、`[..]` 寫法被接受;STRUCT 整體賦值可建置。
  - 不符時記錄:成員初值欄與變數初值實際接受的寫法。

- [ ] **HV-O4 全域變數表貼上**(P2;來源 M38)
  - 環境:Sysmac Studio V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st tags examples/points.csv --format sysmac -o hv_o4_globals.sysmac.txt`
  - 預期:`Name / Data Type / Initial Value / AT / Retain / Constant / Network Publish / Comment` 可貼上全域變數表。

- [ ] **HV-O5 型別支援(無 LTIME)與 TOD:BM-29**(P3;來源 A2b / C3)
  - 環境:Sysmac Studio V____ ・ 日期 ____ ・ 結果 ☐
  - 檢查器:`plc-st check examples/datetime_demo.st --profile omron`(預期只有 `LTIME` 一個型別錯誤;Sysmac 的 TIME 已是 64 位元 ns)
  - 檔案:`plc-st export plc_st/benchmark_tasks/29_lighting_tod/reference.st --format sysmac -o hv_o5_bm29.sysmac.txt`
  - 預期:`TIME_OF_DAY` 變數與 `TOD#` 常數被接受;CHAR 型別確實不存在。

- [ ] **HV-O6 列舉資料型別表、成員名稱引用**(P2;來源 E2b)
  - 環境:Sysmac Studio V____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/enum_station.st --format sysmac -o hv_o6_enum.sysmac.txt`
  - 步驟:Data Types → Enumerations 依 `Enumeration / Enumerator / Value` 表新增 `E_Mode`、`E_Seq`,再貼變數表與 ST 本體。
  - 預期:列舉值可指定數值(MANUAL = 1、ALARM = 90);本體以成員名稱引用(`seq := ALARM;`、CASE 標籤 `IDLE:`)可建置;
    變數表 `I_Mode` 初值 `MANUAL`;時序同 HV-S9。
  - 不符時記錄:列舉值欄位能否指定數值、成員名稱是否必須全專案唯一(匯出器目前遇到不同列舉同名成員會拒絕)、
    是否接受 `E_Seq#ALARM` 限定寫法。

## 6. CODESYS V3 / TwinCAT 3(PLCopen XML)

共同步驟:CODESYS「專案 → 匯入 PLCopenXML…」;TwinCAT 在 PLC 專案上右鍵「Import PLCopenXML…」。匯入後在任務設定中呼叫匯入的 PROGRAM
(例:MainTask 加入 `FwdRevInterlock`),建置。所有 PLCopen 檔都已通過 TC6 v2.01 XSD。

- [ ] **HV-C1 基本匯入:BM-01 → PLCopen XML**(P1)
  - 環境:CODESYS V3.5 SP__ / TwinCAT 3.1.____ ・ 目標 ________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/01_motor_start_stop/reference.st --format plcopen -o hv_c1_bm01.xml`
  - 預期:匯入 POU `MotorStartStop`(PROGRAM,ST);建置 0 錯誤;行為同 HV-S1。

- [ ] **HV-C2 計時器 FB 實例:BM-02 → PLCopen XML**(P1)
  - 環境:CODESYS / TwinCAT 版本 ____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/02_fwd_rev_interlock/reference.st --format plcopen -o hv_c2_bm02.xml`
  - 預期:`coast : TOF` 由標準庫解析;時序同 HV-S2。

- [ ] **HV-C3 自訂 FUNCTION / FUNCTION_BLOCK**(P2;來源 M33)
  - 環境:CODESYS / TwinCAT 版本 ____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/userpou_export.st --format plcopen -o hv_c3_userpou.xml`
  - 預期:匯入 4 個 POU(`Scale`、`Clamp` 為 FUNCTION 且回傳型別正確,`Latch` 為 FUNCTION_BLOCK,`Main` 為 PROGRAM);建置 0 錯誤。

- [ ] **HV-C4 VAR_GLOBAL → GVL、全域常數陣列界限**(P2;來源 M43 / M43b)
  - 環境:CODESYS / TwinCAT 版本 ____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/global_vars.st --format plcopen -o hv_c4_globals.xml`
  - 預期:`<resource><globalVars>` 匯入後建立 GVL(含 CONSTANT 區段);FB 內 `VAR_EXTERNAL` 被接受或可直接存取全域;
    以全域常數 `G_LIMIT` 等作為陣列界限可建置。
  - 不符時記錄:全域變數匯入到哪裡(或被忽略)、VAR_EXTERNAL 的錯誤訊息。

- [ ] **HV-C5 %MX 與 %MW 位元對應**(P2;來源 M37)
  - 環境:CODESYS / TwinCAT 版本 ____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/shared_memory.st --format plcopen -o hv_c5_shared_memory.xml`
  - 步驟:寫入 `start` = TRUE(或強制 `%IX0.0`),讀 `status`(`%MW0`);再加上 `stop` = TRUE。
  - 虛擬 PLC:`plc-st run examples/shared_memory.st --cycles 2 --set start=TRUE --profile codesys` → `status=1`
  - 虛擬 PLC:`plc-st run examples/shared_memory.st --cycles 2 --set start=TRUE --set stop=TRUE --profile codesys` → `status=32768`
  - 預期:little-endian:`%MX0.0` 是 `%MW0` 的 bit 0(start → 1),`%MX1.7` 是 bit 15(start+stop → 16#8000 = 32768)。
  - 不符時記錄:兩種情況下 `status` 的實際值。TwinCAT 的 `%MX`/`%MW` 對應若與 CODESYS 不同請分開記錄。

- [ ] **HV-C6 GVL 標籤表(word 編號)**(P2;來源 M38 / M39)
  - 環境:CODESYS / TwinCAT 版本 ____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st tags examples/points_addr.csv --format codesys -o hv_c6_gvl.st`
  - 步驟:新增 GVL,把檔案內容貼上(取代預設內容);建置。
  - 預期:`speed AT %QW2 : INT` 保留 IEC word 編號;`MAX_COUNT` 在 `VAR_GLOBAL CONSTANT`、`total` 在 `VAR_GLOBAL RETAIN`;建置 0 錯誤。

- [ ] **HV-C7 RETAIN 斷電保持:BM-30 運轉時數**(P2;來源 C3)
  - 環境:CODESYS / TwinCAT 版本 ____ ・ 目標(需支援保持記憶體)________ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export plc_st/benchmark_tasks/30_runtime_meter/reference.st --format plcopen -o hv_c7_bm30.xml`
  - 步驟:`running` = TRUE 運轉約 10 s → 記下 `total_s`、`starts` → 暖重啟(Reset warm,或斷電再上電)→ 再讀。
  - 預期:暖重啟後 `total_s`、`svc_s`、`starts` 保持原值(VAR RETAIN),`run_t`、`frac` 回初值;冷重啟(Reset cold)全部歸零。
  - 不符時記錄:重啟後的值,以及使用的重啟方式。

- [ ] **HV-C8 PLCopen `<enum>` 匯入、第一個成員非 0 的預設值**(P2;來源 E2b)
  - 環境:CODESYS / TwinCAT 版本 ____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/enum_station.st --format plcopen -o hv_c8_enum.xml`
  - 預期:匯入後產生 DUT `E_Mode`、`E_Seq`(具名值、基底 INT);本體 `E_Seq#ALARM` 寫法可編譯(CODESYS 慣用 `E_Seq.ALARM`,
    兩種都應接受);**`I_Mode` 未給初值時為 MANUAL(1)**——IEC 規定為第一個成員,虛擬 PLC 亦同;若平台初始化為 0(不是任何成員),
    匯出器需改為替列舉變數明確補上初值。
  - 不符時記錄:`I_Mode` 上電後的值、`#` 寫法的編譯錯誤。

- [ ] **HV-C9 FB 實例陣列 → PLCopen XML**(P2;來源 E3b)
  - 環境:CODESYS / TwinCAT 版本 ____ ・ 日期 ____ ・ 結果 ☐
  - 檔案:`plc-st export examples/fb_array_axes.st --format plcopen -o hv_c9_fb_array.xml`
  - 預期:變數 `ax` 的型別 `<array><dimension lower="1" upper="4"/><baseType><derived name="FB_Axis"/></baseType></array>` 匯入為
    `ARRAY[1..4] OF FB_Axis`(CODESYS / TwinCAT 支援 FB 實例陣列),建置 0 錯誤;時序同 HV-S10。
    `ARRAY OF TON` 同樣以 `<derived name="TON"/>` 當陣列元素型別輸出(TC6 XSD 已通過)。
  - 不符時記錄:匯入後 `ax` 的型別、`ax[i](...)` 的建置錯誤。

## 7. 行為探測程式(所有 IEC 平台)

`examples/hw_validation/*.st` 是不需要接線的小程式:自己產生測試脈衝,把結果放在輸出變數,下載後讀監看表即可。
每支程式開頭的註解寫了各實作的預期值;驗證包的 `probes/` 有 PLCopen XML / SCL / Sysmac / GX Works3 / L5X 版本(格式不支援時 `index.md` 會說明原因)。
「虛擬 PLC」一行是本工具的結果(`tests/test_d3.py` 會實際執行比對);「matiec」一行是參考實作的結果(已建置 matiec 時同樣會比對)。
**請在每項的「實機結果」填平台與實際值**——這些項目沒有「對錯」,是要知道各平台的行為,決定虛擬 PLC 是否要依 Profile 調整。

- [ ] **HV-K1 CTD 遞減下限(KD1)**(P3)
  - 虛擬 PLC:`plc-st run examples/hw_validation/kd1_ctd_lower_bound.st --cycles 25` → `cv_out=-2` `q_out=TRUE`
  - matiec:`cv_out=0` `q_out=TRUE`
  - 判讀:IEC 文字是 `CV > PVmin`(可為負,Siemens IEC_Counter 相同);CODESYS 標準庫與 matiec 停在 0。
  - 實機結果:平台 ________ 版本 ____ → `cv_out` = ____ ・ 平台 ________ → `cv_out` = ____

- [ ] **HV-K2 F_TRIG 第一次掃描(KD2)**(P3)
  - 虛擬 PLC:`plc-st run examples/hw_validation/kd2_ftrig_first_scan.st --cycles 12` → `ft_first=FALSE` `ft_fired=FALSE` `rt_first=TRUE` `rt_fired=TRUE`
  - matiec:`ft_first=TRUE` `ft_fired=TRUE` `rt_first=TRUE` `rt_fired=TRUE`
  - 判讀:IEC 文字的 F_TRIG 內部 `M` 初值 FALSE,CLK 一開始就是 FALSE 時第一次掃描輸出 TRUE;虛擬 PLC 刻意不輸出以避免開機誤觸發。
    請以**冷啟動**測試(暖啟動時實例狀態可能保留)。
  - 實機結果:平台 ________ → `ft_first` = ____ `ft_fired` = ____

- [ ] **HV-K3 REAL_TO_INT 遇 .5 的捨入(KD3)**(P1)
  - 虛擬 PLC:`plc-st run examples/hw_validation/kd3_round_half.st --cycles 1` → `pos_25=3` `neg_25=-3` `pos_35=4` `pos_24=2` `pos_26=3`
  - matiec:`pos_25=2` `neg_25=-2` `pos_35=4` `pos_24=2` `pos_26=3`
  - 判讀:虛擬 PLC 遠離零捨入;matiec 銀行家捨入(五成雙);若得 2 / −2 / 3 / 2 / 2 則該平台是無條件捨去。類比換算(例 `REAL_TO_INT(raw * 0.5)`)剛好 .5 時會差 1。
  - 實機結果:平台 ________ → ____ / ____ / ____ / ____ / ____ ・ 平台 ________ → ____ / ____ / ____ / ____ / ____

- [ ] **HV-K6 DINT_TO_TIME / TIME_TO_DINT 的單位(KD6)**(P1)
  - 虛擬 PLC:`plc-st run examples/hw_validation/kd6_dint_to_time.st --cycles 1` → `t_out=T#1s500ms` `ms_out=2000` `unit_is_ms=TRUE`
  - matiec:`t_out=T#25m` `ms_out=2` `unit_is_ms=FALSE`
  - 判讀:IEC 第 3 版沒有定義整數 ⇄ TIME 的單位。LLM 產生的程式常寫 `DINT_TO_TIME(毫秒數)`;
    若目標平台以秒為單位,計時會差 1000 倍——這是**最可能造成實機事故**的差異,請優先確認。
  - 實機結果:平台 ________ → `t_out` = ____ `ms_out` = ____ ・ 平台 ________ → `t_out` = ____ `ms_out` = ____

- [ ] **HV-K9 INT 相乘的中間值寬度(KD9)**(P2)
  - 虛擬 PLC:`plc-st run examples/hw_validation/kd9_int_intermediate.st --cycles 1` → `wide=90000` `narrow=24464`
  - matiec:`wide=24464` `narrow=24464`
  - 判讀:`INT_TO_DINT(a * b)` 的 `a * b` 依 IEC 型別規則是 INT,300 × 300 先回繞成 24464 再轉 DINT(matiec、預期 Siemens);
    CODESYS 在 32 位元暫存器運算得 90000(虛擬 PLC 同)。安全寫法是先轉型再乘:`INT_TO_DINT(a) * INT_TO_DINT(b)`。
  - 實機結果:平台 ________ → `wide` = ____(S7-1500 / Omron 特別需要)

- [ ] **HV-K10 `step` 等 IEC 關鍵字當變數名稱**(P3;來源 C2)
  - 虛擬 PLC:`plc-st run examples/hw_validation/c2_keyword_step.st --cycles 3` → `step=3`
  - matiec:`編譯失敗`
  - 檢查器:`plc-st check examples/hw_validation/c2_keyword_step.st`(預期 1 個可攜性警告)
  - 實機結果:平台 ________ → ☐ 可編譯 ☐ 編譯失敗(訊息 ____)

- [ ] **HV-K11 TON 成立的掃描週期、TOF 上電狀態**(P2;來源 C1 / M30)
  - 步驟:把任務設為**固定週期 10 ms**(CODESYS:MainTask Cyclic t#10ms;TIA:循環中斷 OB30 = 10 ms 並把程式放在 OB30)。PLCSIM 不是即時系統,結果只能當參考,以實體 CPU 為準。
  - 虛擬 PLC:`plc-st run examples/hw_validation/c1_ton_cycles.st --cycles 20` → `q_scan=6` `tof_q0=FALSE`
  - matiec:`q_scan=6` `tof_q0=FALSE`
  - 判讀:IN 上升的第 1 次掃描 ET = 0,第 6 次掃描 ET = 50 ms → Q。實機依系統時間計時,±1(5 或 7)屬正常;
    差 2 以上時,題庫情境「等待 n 週期」的期望值需要放寬。
  - 實機結果:平台 ________ → `q_scan` = ____ `tof_q0` = ____

- [ ] **HV-A1 有號整數 SHR、BYTE 位移寬度**(P3;來源 A2a)
  - 虛擬 PLC:`plc-st run examples/hw_validation/a2a_shift_signed.st --cycles 1` → `shr_neg=-4` `shl_byte=2` `rol_byte=3` `ror_byte=96`
  - matiec:`編譯失敗`
  - 判讀:IEC 規定 SHL/SHR/ROL/ROR 的輸入為 ANY_BIT,matiec 因此拒絕 `SHR(INT)`(D3 以 matiec 實測發現;BYTE 三項 matiec 與虛擬 PLC 一致)。
    虛擬 PLC 對有號整數採算術右移(CODESYS / TwinCAT 行為);邏輯右移的平台 `shr_neg` = 16380。
  - 實機結果:平台 ________ → `shr_neg` = ____(TIA 對 INT 的 SHR 特別需要)・ BYTE 三項 ____ / ____ / ____

- [ ] **HV-A2 字串位置超出範圍**(P3;來源 A2a)
  - 虛擬 PLC:`plc-st run examples/hw_validation/a2a_string_range.st --cycles 1` → `執行期錯誤`
  - 判讀:虛擬 PLC 刻意比實機嚴格(報錯並停止),讓問題在模擬就浮現;CODESYS 預期回傳空字串,TIA 預期回傳空字串並令 ENO = FALSE。
  - 實機結果:平台 ________ → `in_range` = ____ `out_mid` = ____(是否報錯/停機:____)

## 8. OpenPLC(免費,最容易先做)

OpenPLC Runtime 以 matiec 編譯 ST,不需要授權,適合在沒有商用軟體時先驗證。OpenPLC Editor 新增 ST 程式、把探測程式的本體與變數貼上,
編譯後上傳到 Runtime(或用 Editor 內建模擬)。

- [ ] **HV-P1 matiec TIME 整秒缺陷 M-D5**(P2;來源 C3)
  - 環境:OpenPLC Editor ____ / Runtime ____(commit 或下載日期)・ 日期 ____ ・ 結果 ☐
  - 虛擬 PLC:`plc-st run examples/hw_validation/md5_time_sum.st --cycles 1` → `ge_1s=TRUE` `eq_1s=TRUE` `diff_ok=TRUE`
  - matiec:`ge_1s=FALSE` `eq_1s=FALSE` `diff_ok=TRUE`
  - 判讀:matiec 標準庫 `__normalize_timespec` 剛好 1 秒時不進位,`T#500ms + T#500ms >= T#1s` 為 FALSE;以 TIME 加總累計計時(BM-27 CIP、BM-30 運轉時數)
    在整秒邊界會晚一個掃描週期。若 OpenPLC 也得 FALSE,即確認 OpenPLC 受影響(可回報上游 beremiz/matiec,由使用者決定)。
  - 實機結果:`ge_1s` = ____ `eq_1s` = ____ `diff_ok` = ____

## 9. 結果與後續修正對照

| 項目 | 若結果是… | 後續修改 |
|---|---|---|
| HV-x1 / HV-x2 | 基本匯入失敗 | 優先修正該格式的匯出器(`plc_st/export.py`),並在手冊第 9 節註明 |
| HV-S1 / HV-S3 / HV-S4 | 匯出的 OB 不是程式循環 OB、或與 Main [OB1] 衝突 | SCL 匯出改為不產生 OB,檔頭說明在 Main [OB1] 呼叫 `"P_DB"();` |
| HV-S2 / HV-S10 | `TON_TIME` 不被接受(需 `IEC_TIMER`)或多重背景陣列不支援 | 改 `plc_st/export.py` 的 `_SCL_FBTYPE`;多重背景陣列不支援時 SCL 匯出改為展開成獨立實例或明確拒絕 |
| HV-R11 | AOI 背景標籤不能用變數索引的陣列元素 | L5X 匯出改為明確拒絕自訂 FB 實例陣列(恢復 E3a 前的行為)或展開成獨立 AOI 標籤 |
| HV-S13 | 多軸範例編譯失敗(HV-S4 / S9 / S10 卻都通過)或冒煙測試的值不同 | 依錯誤訊息修正 SCL 匯出(多 POU 合併的順序、列舉降轉、RETAIN 區段);監看值不同時以 `lift4.scenario.json` 在虛擬 PLC 重現並修正差異 |
| HV-R13 | 復電後仍有標籤保留舊值 | 改 `plc_st/export.py` 的 `_l5x_reset`(補上遺漏的變數種類);`S:FS` 或 Prescan 常式不如預期時改用 Power-Up Handler 或啟動例行程式,**確認前不要讓匯出的程式直接驅動負載** |
| HV-S14 / HV-R12 | 假設註解沒有保留,或中文亂碼 | 匯出器把假設改放到廠牌會保留的位置(區塊屬性註解、L5X `Description`);需要 BOM 時 SCL 匯出改為 UTF-8 加 BOM |
| HV-S15 | STOP 時輸出改為替代值、燈號亮法與機架圖不同 | 機架視圖暫停 / 停止時改顯示替代值,調整 MAINT / ERROR / DIAG 燈號規則(`plc_st/web/` 機架卡片) |
| HV-C9 | 匯入後 FB 實例陣列型別錯誤 | 改 `to_plcopen` 的陣列型別輸出 |
| HV-S5 / HV-C5 | 位元組順序與預期相反 | 修正 `plc_st/memory.py` 該 profile 的 endian |
| HV-S7 / HV-M5 / HV-O5 | 型別支援與預期不同 | 修正 `plc_st/profiles.py` 型別表與 `docs/stdlib_coverage.md` |
| HV-R2 / HV-R6 | Logix 對應建議不正確 | 修正 `plc_st/dialect.py` 的 `_LOGIX_EQUIV` 對應 |
| HV-R2 | ST 的 TOFR/TONR 確認要 `FBD_TIMER` | `plc_st/export.py` `_L5X_TYPE` 與 `plc_st/tagexport.py` 的 TON/TOF/TP → `FBD_TIMER`、CTU/CTD/CTUD → `FBD_COUNTER` |
| HV-R3 | 需要逗號 `"2,3"` | 改 `plc_st/export.py` Tag 的 `Dimensions` 分隔符,更新 `tests/test_review_m29.py` |
| HV-R4 / HV-R7 | `<Data>` 格式被拒絕 | 改 `_l5x_data` / `_l5x_array_data` 的輸出格式 |
| HV-M3 / HV-O3 | 欄位順序或陣列寫法不同 | 改 `to_gxworks` / `to_sysmac` 並做 v1.1 backlog「MELSEC 陣列型別寫法」 |
| HV-K1 / HV-K2 / HV-K3 / HV-K9 / HV-A1 | 某平台與虛擬 PLC 不同 | 依 Profile 調整虛擬 PLC 行為(例:`codesys` profile 的 CTD 停在 0),或在檢查器加可攜性警告 |
| HV-K6 | 某平台以秒為單位 | 該 Profile 的 `DINT_TO_TIME` 改為秒,並在 `check --profile` 對 `DINT_TO_TIME` 發出單位警告 |
| HV-K10 | 某平台拒絕 `step` | 該平台方言警告改為錯誤 |
| HV-K11 | 差 2 個掃描週期以上 | 放寬題庫情境的計時容差 |
| HV-P1 | OpenPLC 同樣為 FALSE | 確認 M-D5 影響 OpenPLC;由使用者決定是否回報上游 |

驗證完成的項目請在 `todo.md` 對應的「待實機」後面註明結果(例:「✅ 實機 2026-12-xx TIA V19 / S7-1215C」),並把本清單該項打勾。
