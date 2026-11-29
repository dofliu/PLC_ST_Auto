# 測試報告 A2a:標準函式庫補齊(依型別寬度的位元運算 + 常用缺漏函式)

日期:2026-11-29(v1.0 衝刺計畫 階段 A 第 2 項的前半)

## 範圍
- **正確性修正**:`ROL`/`ROR` 不再寫死 16 位元,改依運算元宣告型別(BYTE/WORD/DWORD/LWORD 及有號整數);
  `SHL`/`SHR`/`NOT` 中間值依型別寬度截斷;`BOOL_TO_STRING` 得 `'TRUE'`/`'FALSE'`。
- **新增函式**:`MUX` `MOVE` `EXPT` `ATAN2`;函式形式 `ADD` `SUB` `MUL` `DIV` `MOD` `AND` `OR` `XOR` `GT` `GE` `EQ` `LE` `LT` `NE`;
  `MID` `FIND` `INSERT` `DELETE` `REPLACE`、多引數 `CONCAT`;`STRING_TO_*`、BCD 轉換、型別化 `TRUNC_xxx`、通用 `TO_xxx`;
  `ADD_TIME` `SUB_TIME` `MUL_TIME` `DIV_TIME`;`LWORD` 型別。
- **宣告**:`STRING(n)` / `STRING[n]`(變數、陣列、STRUCT 欄位、FUNCTION 回傳型別),指派/初值超長截斷。
- **檢查器**:標準函式回傳型別推斷(例如 `i := MID(...)` 報型別不符)、過長字串字面值警告。
- **匯出**:`STRING(n)` → PLCopen `<string length="n"/>`(TC6 XSD 通過)、TIA `String[n]`、GX Works3 `String(n)`、Sysmac `STRING[n]`、Logix `STRING`。
- **方言**:新標準函式名稱用作變數名稱時提示(例:`examples/aoi_l5x.st` 的 `add` 變數現在會有可攜性提示,僅警告)。

## 結果
| 項目 | 結果 |
|---|---|
| 標準函式探測 `tools/stdlib_probe.py` | OK 60 → **97 / 112(87%)**;WRONG 7 → **0**;MISSING 45 → 15(全部為 A2b 時間日期、型別化 FB、CHAR/WSTRING) |
| 單元測試(全部) | **596 項通過**、0 略過(本次安裝 lxml,PLCopen XSD 測試不再略過);新增 `tests/test_a2a.py` 31 項 |
| `tests/test_stdlib_probe.py` | `BASELINE_OK` 60 → 97 |
| UI E2E `tests/ui_a2a.js` | **11/11 PASS**(截圖 `docs/screenshots/a2a/`) |
| UI E2E 全回歸 `tests/ui_e2e.js` | **130/130 PASS**(截圖輸出至暫存目錄,未覆蓋 repo 內既有截圖) |
| 範例檢查器回歸(examples + golden 共 35 檔) | 與修改前相同,只多 1 則方言警告(`aoi_l5x.st` 變數 `add`) |

## 邊界值測試重點(`tests/test_a2a.py`)
- `ROL(BYTE 16#81, 9)` = 3(次數取 MOD 8)、`ROR(…, 8)` 不變、`ROL(…, 0)` 不變、負的次數報錯
- `SHL(WORD 16#8000, 1) = 0`、`SHL(w, 16) = 0`;`SHL(INT 16#4000, 1) = -32768`、`SHR(INT -8, 1) = -4`
- 寬度由陣列元素、STRUCT 欄位、`INT_TO_BYTE(129)` 推得;未具型別字面值維持 16 位元
- `MUX(3, a, b, c)` 報 K 超出範圍;`DIV(1, 0)` 報除以零;引數個數錯誤報錯
- `MID('ABC', 1, 4)` / `MID(…, 1, 0)` / `INSERT(…, 4)` / `DELETE(…, 1, 0)` 報位置超出範圍;`FIND(…, '')` = 0
- `STRING_TO_INT('AB')` 報錯、`'16#FF'` = 255;`BCD_TO_INT(16#1A)` 報非 BCD、`INT_TO_BCD(-1)` 報錯
- `TRUNC_SINT(200.5)` 繞回 -56、`TO_UINT(-1)` = 65535
- `STRING(0)` / `STRING(n)`(非常數)報錯
- 範例 `examples/stdlib_a2a.st`:跑馬燈 16#80 → 16#01(舊版會變 256 再被截成 0,燈全滅)

## 截圖
- `01_editor_check.png` 範例靜態檢查無錯誤
- `02_check_type_and_length.png` `MID` 指派給 INT 的型別錯誤、超過 `STRING(8)` 的截斷警告
- `03_sim_running_light.png` 虛擬 PLC:BYTE 跑馬燈波形、BCD、MUX、字串結果
- `04_export_cards.png` 五種廠牌匯出卡片皆可匯出
- `05_export_scl_preview.png` SCL 預覽 `lot : String[8]`

## 已知限制 / 待實機
- 具型別字面值(`BYTE#16#81`)lexer 尚未保留型別,位移時以數值大小判斷寬度(16/32/64)。
- 字串位置超出範圍時模擬報錯;實機行為各廠牌不同(CODESYS 回傳空字串、TIA 設 ENO=FALSE)→ 列入實機驗證清單。
- 有號整數 `SHR` 採算術右移(CODESYS/TwinCAT);TIA 對 INT 的 `SHR` 行為**待實機**確認。
- Logix `STRING` 固定 82 字元,`STRING(n)` 長度資訊於 L5X 匯出時捨棄。
