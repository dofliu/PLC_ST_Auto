# 測試報告 E3b(U16):功能塊實例陣列 — 各廠牌匯出

日期:2026-12-10

來源:使用者大型多軸設備實測回饋 U16。E3a 已完成虛擬 PLC、檢查器、外部名稱與 UI;E3b(本次)處理 5 種匯出格式。
實際目標機型是 **Siemens S7-1200**,所以 SCL 是重點;過程中發現 SCL 匯出的程式結構本身在 TIA 上不能用(見下),一併修正。

## 實作內容

### Siemens SCL(`plc_st/export.py` `to_scl`)
**既有缺陷**:PROGRAM 一律輸出為 `ORGANIZATION_BLOCK`,並把 `VAR`、`VAR_INPUT`、`VAR_OUTPUT`(含 FB 實例)原樣放進 OB。
TIA Portal 的 OB 介面只有 Temp / Constant(與系統啟動資訊),**沒有 Static 區、沒有 Input/Output 參數**;FB 實例在 OB 中也沒有背景 DB 可放。
這代表幾乎所有匯出的 SCL 程式(含 30 題題庫參考解)在 TIA 上都不能直接產生區塊——實例陣列只是讓問題更明顯。

**修正後的結構**(有需要跨掃描保存的變數時):

```
// PROGRAM MultiAxis → FB "MultiAxis_FB" + 背景 DB "MultiAxis_DB" + OB "MultiAxis":…
FUNCTION_BLOCK "MultiAxis_FB"          ← 原 PROGRAM 的 VAR_INPUT / VAR_OUTPUT / VAR / VAR_TEMP / VAR CONSTANT 與本體(逐字相同)
VAR
  ax : ARRAY[1..4] OF "FB_Axis";      ← 實例陣列 = FB Static 區的多重背景陣列,呼叫 ax[i](...) 寫法不變
END_VAR
…
DATA_BLOCK "MultiAxis_DB"              ← 背景 DB
"MultiAxis_FB"
BEGIN
END_DATA_BLOCK

ORGANIZATION_BLOCK "MultiAxis"         ← 程式循環 OB,只呼叫背景 DB
BEGIN
"MultiAxis_DB"();
END_ORGANIZATION_BLOCK
```

| 規則 | 說明 |
|---|---|
| 何時轉成 FB + DB + OB | PROGRAM 有任何非 CONSTANT 的 VAR / VAR_INPUT / VAR_OUTPUT(排除 AT 位址變數,它們仍移到檔頭 PLC 變數表) |
| 何時維持 OB | 只有 VAR_TEMP / VAR CONSTANT / AT 位址變數(既有 67 支程式中只有 `examples/shared_memory.st`) |
| 監看 | 變數在背景 DB:`"MultiAxis_DB".I_Start`、`"MultiAxis_DB".ax[3].MoveTime` |
| 明確報錯 | PROGRAM 的 VAR_IN_OUT(OB 沒有參數可傳)、已有名為 `P_FB` / `P_DB` 的 POU 或型別 |
| 標準 FB 型別 | 宣告中改為 TIA 的多重背景型別:`TON/TOF/TP` → `TON_TIME/TOF_TIME/TP_TIME`、`LTON…` → `TON_LTIME…`、`CTU/CTD/CTUD` → `CTU_INT/CTD_INT/CTUD_INT`;單一實例與陣列都改,型別化變體(`CTU_DINT`、`TON_LTIME`)、`R_TRIG`/`F_TRIG` 不動;註解與字串內不改 |

### PLCopen XML
E3a 起已輸出 `<array><dimension …/><baseType><derived name="FB_Axis"/></baseType></array>`;本次補測試:一維 / 多維(`ARRAY[0..1, 1..3] OF CTU`)、
自訂 FB / TON 陣列都通過 TC6 v2.01 XSD,本體呼叫原樣保留(CODESYS / TwinCAT 支援 FB 實例陣列,實機驗證 HV-C9)。

### Rockwell L5X
| 寫法 | 原本 | 現在 |
|---|---|---|
| 自訂 FB 實例陣列 `ax : ARRAY[0..3] OF FB_Cnt` | 明確拒絕 | **AOI 標籤陣列**:Tag `DataType="FB_Cnt" Dimensions="4"`;`ax[i](Go := x, Done => d);` → `ax[i].Go := x;` / `FB_Cnt(ax[i]);` / `d := ax[i].Done;`(運算式索引、AOI 內的實例陣列也可) |
| 下界不是 0(`ARRAY[1..4] OF FB_Axis`) | 明確拒絕 | 明確拒絕(Logix 陣列從 0 起算,既有標籤規則) |
| `ax(...)` 未加索引 / 對單一實例加索引 | — | 明確報錯 |
| 標準 FB 陣列 `ARRAY OF TON` | **輸出 TIMER 陣列 + 原樣呼叫 `tm[i](IN := …)`**(Logix 不接受) | 明確拒絕,訊息說明改寫:`FBD_TIMER` 陣列 + `tm[i].PRE := 毫秒; tm[i].TimerEnable := 條件; TONR(tm[i]);`、`.Q` 改讀 `.DN`(CTU 等只給方言對應建議) |

### GX Works3 / Sysmac
含自訂 FB 的程式本來就明確拒絕;**標準 FB 實例陣列原本原樣輸出**(兩家的寫法都未經實機確認)→ 改為明確拒絕,建議改成獨立實例(`tm_0`、`tm_1`…)或改用 PLCopen / SCL / ST。

### 方言提示(`plc_st/dialect.py`)
實例陣列宣告行(只報一次;IEC / CODESYS / strict 不報):
| Profile | 提示 |
|---|---|
| siemens-s7-1200 / 1500 | SCL 匯出為 FB 內的多重背景陣列(PROGRAM → FB + instance DB + OB、TON → TON_TIME);以變數索引呼叫需最佳化存取,請以實際 CPU / TIA 版本確認 |
| rockwell | 自訂 FB:AOI 標籤陣列 `FB(ax[i])`、需從 0 起算;標準 FB:L5X 匯出會停止,改寫為 Logix 標籤陣列 |
| mitsubishi / omron | 匯出不支援 FB 實例陣列,請宣告獨立實例 |

### 「展開成獨立實例」(IEC 第 2 版 OpenPLC / matiec)
評估:常數索引可直接改名,但 FOR 迴圈內的變數索引(`ax[i](...)`、`ax[i].Done`)需要展開迴圈或改成 CASE 分派,還要處理索引運算式的副作用與迴圈變數的最終值;
v1.0 以「matiec 不支援」的手冊說明 + 明確的方言 / 匯出訊息處理,展開輸出放 **v1.1 backlog**(交叉驗證的 `matiec_st` 是手動展開範例)。

### 順手修正的既有缺陷
- **SCL 程式結構**(上述):PROGRAM 的靜態變數 / FB 實例放進 OB。
- **L5X `ARRAY OF TON`**:輸出 Logix 不接受的呼叫寫法而沒有任何提示 → 明確拒絕並說明改寫。
- **GX Works3 方言誤報**:`_DEVICE` 把所有裝置字母都當 16 進位編號,`tDeb`、`cAdd`、`Dead` 被判為 MELSEC 裝置 → 只有 X / Y / B / W 是 16 進位,M / D / T / C / L / F / V / S / R / Z 為 10 進位。
- **UI 匯出預覽只顯示前 80 行**:SCL 的背景 DB 與 OB 在檔尾,四軸範例(88 行)看不到 OB → 上限改為 400 行(預覽框本身可捲動)。

## 測試結果

### 單元測試(`tests/test_e3b.py` 18 項)
| 類別 | 項目 |
|---|---|
| SCL(8) | 四軸範例 FB + DB + OB 結構與順序、OB 內沒有 VAR;多重背景陣列與 `TON_TIME`;**FB 本體與原 PROGRAM 本體逐字相同**;11 種標準 FB 型別對映(註解 / 字串不改);維持 OB 的 3 種情況;PLC 變數表 + FB 內引號;VAR_IN_OUT / 名稱衝突報錯;**稽核**:所有範例與 30 題參考解的 OB 內 0 個 VAR 區段、宣告中沒有 `TON;`、66 支中 65 支為 FB + DB + OB |
| PLCopen(1) | 4 支程式 TC6 XSD 通過、一維 / 多維陣列型別、本體呼叫保留 |
| L5X(4) | 探測程式 Tag 與呼叫改寫;**逐週期一致**:L5X 的 `FB_Cnt(ax[i]);` 轉回 IEC `ax[i]();` 與原程式在虛擬 PLC 上 14 個週期快照相同;輸出 `=>`、運算式索引、AOI 內實例陣列;5 種錯誤 |
| GX / Sysmac(1) | `ARRAY OF TON` 明確拒絕、單一 TON 照常、自訂 FB 既有拒絕 |
| 方言(2) | 各 Profile 訊息、只報一次、無誤報(只有 2 支含實例陣列的程式命中) |
| MELSEC 裝置名稱(1) | 8 個裝置名稱命中、6 個一般名稱不命中 |
| 探測程式(1) | 靜態檢查 0 訊息、12 週期後 34 / 10 / 7 / TRUE、3 種格式可匯出 |

既有測試配合新結構更新 5 項斷言(`test_export`、`test_pou_export` ×2、`test_scl_struct`、`test_aoi_l5x` 實例陣列改為可匯出)。
全部單元測試:**983 項通過**(matiec 已建置,0 略過;E3a 時 965 項)。

### 匯出稽核(main vs 本分支,既有 67 支程式 × 5 種格式)
| 格式 | 相同 | 改變 |
|---|---|---|
| PLCopen / GX Works3 / Sysmac | 67 / 67 / 67 | 0 |
| L5X | 65 | 2(`fb_array_axes.st` 錯誤訊息改為「下界為 0」、探測程式可匯出) |
| SCL | 2(`shared_memory.st` 維持 OB、`global_vars.st` 既有拒絕) | 65(FB + DB + OB、TON → TON_TIME) |

### UI E2E(`tests/ui_e3b.js` 14 項,CI 已加入)
| # | 項目 | 截圖 |
|---|---|---|
| 01–02 | 四軸範例 IEC 0 錯 0 警告;S7-1200 在 `ax` 宣告行一則提示 | `01_check_s7_1200_fb_array_hint.png` |
| 03 | 匯出卡片:PLCopen / SCL / ST 可匯出,L5X(下界)/ GX / Sysmac 明確拒絕 | |
| 04–05 | SCL 預覽:`"MultiAxis_FB"`(多重背景陣列)+ `"MultiAxis_DB"` + OB 只呼叫背景 DB;`TON_TIME` | `02_export_scl_program_fb_db_ob.png`、`03_export_scl_db_ob.png` |
| 06–07 | PLCopen 陣列型別;下載 `program.scl` 結構相同 | |
| 08–09 | 探測程式 L5X:`ax` 標籤 `FB_Cnt[4]`、`FB_Cnt(ax[i]);` | `04_export_l5x_aoi_array.png` |
| 10–12 | `ARRAY OF TON`:L5X 說明 `TONR(tDeb[i])` 改寫、GX / Sysmac「未經實機確認」、SCL `ARRAY[0..3] OF TON_TIME` | `05_export_ton_array_rejections.png` |
| 13 | Rockwell Profile 的 AOI 陣列提示 | `06_check_rockwell_aoi_array_hint.png` |
| 14 | 全程無 JS 例外 | |

全部 UI E2E:**27 套 472/472 通過**(既有 26 套 458 項 + `ui_e3b.js` 14 項;含 `ui_e2e.js` 的 SCL 預覽 / 下載與 `ui_e2b.js` 的 `ORGANIZATION_BLOCK "IndexStation"`)。

### 其他回歸
- 題庫參考解 `plc-st bench`:30/30(匯出欄位 SCL 全部 ✓)。
- 範例 `tools/ci_examples.py`:25 支範例、5 個情境,失敗 0。
- matiec 交叉驗證 `tests/test_differential.py`:84 支,結果與 E3a 相同。
- 實機驗證包 `tools/hw_pack.py`:105 個檔案,清單中所有 export 指令成功。

## 實機驗證清單(52 項,+3)
- **HV-S10**(P1,S7-1200 第 1b 順位):四軸範例 → 多重背景陣列、PROGRAM → FB + 背景 DB + OB;探測程式 `examples/hw_validation/e3b_fb_array0.st`。
- **HV-R11**(P2):探測程式 → AOI 標籤陣列,確認 AOI 背景標籤能否用變數索引的陣列元素。
- **HV-C9**(P2):四軸範例 → PLCopen 匯入 CODESYS / TwinCAT。
- HV-S1–S4、S9 的步驟與預期改為新結構(監看表加 `"P_DB".` 前綴;HV-S4 的 `VAR RETAIN` 現在在 FB Static 區,原本「預期可能被拒絕」的問題一併解決);
  第 9 節新增「OB 不是程式循環 OB / 與 Main [OB1] 衝突」「`TON_TIME` 不被接受」「AOI 背景標籤不能變數索引」的後續修正對照。

## 限制與待實機
- SCL 結構(FB + 背景 DB + 程式循環 OB)、`TON_TIME` 型別名稱、S7-1200 以變數索引呼叫多重背景陣列,依 Siemens 文件與 TIA 慣例撰寫,**尚未在 TIA Portal / PLCSIM 上確認**(HV-S1、HV-S2、HV-S10)。
  若產生的 OB 沒有被建立成程式循環 OB 或與 Main [OB1] 衝突,後續改為不產生 OB、改在 Main [OB1] 呼叫 `"P_DB"();`。
- Logix AOI 背景標籤使用變數索引的陣列元素(`FB_Cnt(ax[i])`)待 HV-R11。
- 本次環境沒有任何 LLM 金鑰(`OPENAI_API_KEY`、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY` 都未設定);E3b 不涉及 prompt,沒有需要的真實評測。
