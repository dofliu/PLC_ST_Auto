# IEC 61131-3 標準函式 / 標準 FB 覆蓋率(A1 2026-11-28 盤點;A2a 2026-11-29、A2b 2026-11-30 更新)

對照 IEC 61131-3 第 3 版(2013)表 22–37(型別轉換、數值、算術、位移、位元邏輯、選擇、比較、字串、時間日期函式)
與表 43–46(雙穩態、邊緣偵測、計數器、計時器標準 FB),逐項在虛擬 PLC 執行一次並跑靜態檢查器。
本表由 `python tools/stdlib_probe.py` 自動產生(每項:宣告 + 一行陳述式 + 期望值),A2 修正後重跑即可更新。

狀態定義:
- **OK** 已支援:執行結果等於期望值,檢查器無錯誤
- **WRONG** 部分支援:可以執行但結果錯誤(最危險:LLM 產生的程式在模擬中「看起來正常」,上實機才出錯)
- **CHECKER** 執行正確但檢查器誤報
- **MISSING** 未支援:語法或執行期錯誤

## 摘要

| 類別 | 項目數 | OK | WRONG | MISSING |
|---|---|---|---|---|
| 型別轉換 | 18 | 18 | 0 | 0 |
| 數值 | 12 | 12 | 0 | 0 |
| 算術 | 10 | 10 | 0 | 0 |
| 位移 | 9 | 9 | 0 | 0 |
| 位元邏輯 | 6 | 6 | 0 | 0 |
| 選擇 | 5 | 5 | 0 | 0 |
| 比較 | 5 | 5 | 0 | 0 |
| 字串 | 11 | 11 | 0 | 0 |
| 時間日期 | 17 | 17 | 0 | 0 |
| 基本型別 | 6 | 6 | 0 | 0 |
| 標準 FB | 13 | 13 | 0 | 0 |
| **合計** | **112** | **112** | **0** | **0** |

目前覆蓋率:**112/112 = 100%**(A1 盤點時 60/112 = 53%;A2a 後 97/112 = 87%;v1.0 目標 ≥ 95% 已達成)。

## A2a 修正內容(2026-11-29)

### 原本結果錯誤(WRONG)→ 已修正並有回歸測試(`tests/test_a2a.py`)
1. **ROL / ROR** 依第一個運算元的宣告型別寬度(BYTE 8 / WORD 16 / DWORD 32 / LWORD 64,有號整數同寬度)運算,
   旋轉次數取 `N MOD 寬度`;`N` 為負數時報錯。寬度可由變數、陣列元素、STRUCT 欄位、`*_TO_xxx` / `TO_xxx` 轉換結果推得;
   未具型別的整數字面值依數值大小取 16 / 32 / 64 位元(維持舊行為)。
2. **SHL / SHR** 中間值依型別寬度截斷(`SHL(w,1) = 0` 正確),`N ≥ 寬度` 得 0;有號整數 `SHR` 為算術右移(CODESYS/TwinCAT 行為)。
3. **NOT** 用於無號 / 位元字串型別時遮罩至型別寬度(`(NOT b) = 16#F0` 正確);有號整數維持二補數 `NOT 0 = -1`。
4. **BOOL_TO_STRING / TO_STRING / CONCAT 內的 BOOL** 得 `'TRUE'` / `'FALSE'`。

### 新增支援
- 選擇 / 指派:`MUX`(K 超出範圍報錯)、`MOVE`
- 算術:`EXPT`、`ATAN2`(非 IEC,CODESYS/TwinCAT 有)、函式形式 `ADD`(可多引數)`SUB` `MUL`(可多引數)`DIV` `MOD`
- 比較:`GT` `GE` `EQ` `LE` `LT`(可延伸:`GT(a,b,c)` = a>b AND b>c)、`NE`;位元邏輯函式形式 `AND` `OR` `XOR`(可多引數)
- 字串:`MID` `FIND` `INSERT` `DELETE` `REPLACE`(P 超出範圍時報錯)、多引數 `CONCAT`、`STRING(n)` / `STRING[n]` 宣告
  (指派與初值超過長度時截斷;檢查器對過長字串字面值提出警告;PLCopen `<string length="n"/>`、TIA `String[n]`、
  GX Works3 `String(n)`、Sysmac `STRING[n]`、Logix 固定 82 字元的 `STRING`)
- 轉換:`STRING_TO_*`(無法轉換時報錯)、`*_TO_BCD` / `BCD_TO_*` / `INT_TO_BCD_WORD` / `WORD_BCD_TO_INT` 等(非 BCD 數字報錯)、
  型別化 `TRUNC_INT` / `REAL_TRUNC_DINT` 等、CODESYS 通用 `TO_INT` `TO_REAL` `TO_STRING`……
- 時間:`ADD_TIME` `SUB_TIME` `MUL_TIME` `DIV_TIME`
- 型別:`LWORD`(S7-1200 與 MELSEC iQ-F profile 不支援)
- 檢查器:標準函式回傳型別推斷(字串函式 → STRING、`FIND`/`LEN` → INT、比較函式 → BOOL、轉換函式 → 目標型別),
  例如 `i := MID(s, 1, 1)` 會報型別不符;引數個數錯誤於執行時明確報錯。
- 方言:新增的標準函式名稱(`MUX`、`FIND`、`ADD`……)用作變數名稱時提示改名。

## A2b 修正內容(2026-11-30,回歸測試 `tests/test_a2b.py`)

### 時間日期型別與常數
- 型別 `LTIME`、`TOD`(別名 `TIME_OF_DAY`)、`DATE`、`DT`(別名 `DATE_AND_TIME`);常數 `LTIME#`/`LT#`、`TOD#hh:mm[:ss[.fff]]`、
  `D#`/`DATE#yyyy-mm-dd`、`DT#yyyy-mm-dd-hh:mm:ss[.fff]`(前綴不分大小寫);`T#1h_30m` 底線分隔、`us`/`ns` 單位。
- 內部表示:皆為毫秒整數 —— TIME/LTIME 為時間長度、TOD 為午夜起算、DATE/DT 為 1970-01-01 00:00 起算(UTC)。
  指派到 TOD 時超過 24 h 回繞;指派到 DATE 時只保留整日。**LTIME 模擬解析度為 1 ms**(實機為 ns,1.5 µs 以下的差異不會呈現)。
- 不合法的日期 / 時刻常數(`TOD#24:00:00`、`D#2023-02-29`)解析時即報錯。

### 時間日期函式
`ADD_TOD_TIME` `SUB_TOD_TIME`(午夜回繞)、`ADD_DT_TIME` `SUB_DT_TIME`、`SUB_TOD_TOD` `SUB_DATE_DATE` `SUB_DT_DT`(結果可為負)、
`CONCAT_DATE_TOD`、`DT_TO_TOD` `DT_TO_DATE`(含長名 `DATE_AND_TIME_TO_TIME_OF_DAY` / `DATE_AND_TIME_TO_DATE`)、
`ADD_LTIME` `SUB_LTIME`、`TIME_TO_LTIME` / `LTIME_TO_TIME`、`TOD_TO_DINT` / `DINT_TO_TIME` 等整數互轉、`TO_TOD` / `TO_DATE`……
- **`TIME_TO_STRING` 原本輸出毫秒數字(`'1500'`),已修正為 CODESYS 格式 `'T#1s500ms'`**;`TOD_TO_STRING` → `'TOD#07:05:09.050'`、
  `DATE_TO_STRING` → `'D#2026-11-30'`、`DT_TO_STRING` → `'DT#2026-11-30-08:00:00'`;通用 `TO_STRING(x)` 依引數宣告型別輸出相同格式。

### 型別化標準 FB 與字串型別
- `CTU_DINT` `CTU_LINT` `CTU_UDINT` `CTU_ULINT`(CTD / CTUD 同):PV/CV 為對應型別,計數上下限依型別範圍(原 CTU 仍在 32767 停止)。
- `LTON` `LTOF` `LTP`(CODESYS)與 `TON_LTIME` `TOF_LTIME` `TP_LTIME`(IEC 第 3 版):PT/ET 為 LTIME。
- `WSTRING`(雙引號字串 `"..."`,`$"` 跳脫,可用 `WSTRING(n)`)、`CHAR`(只保留第一個字元)。模擬時 WSTRING 與 STRING 同為 Unicode 字串。

### 檢查器 / 方言 / profile / 匯出
- 檢查器:`TIME`→`TOD`、`DATE`→`DT` 等不同型別互相指定報型別不符;`TIME` ⇄ `LTIME` 允許;`TOD - TOD` / `DATE - DATE` / `DT - DT` 推斷為 TIME;
  `TOD ± TIME`、`DT ± TIME` 推斷為 TOD / DT;`DATE + TIME`、`TOD + TOD` 報錯並建議改用函式;時間日期函式回傳型別推斷。
- profile:Rockwell 無 TIME/LTIME/TOD/DATE/DT/WSTRING/CHAR;S7-1200 無 LTIME、DT(用 DTL);MELSEC iQ-F 無日期時間型別與 CHAR;
  Sysmac 無 LTIME(其 TIME 已是 64 位元 ns)與 CHAR。**以上為依手冊整理的近似,待實機確認。**
- 方言:Rockwell 對 `TOD#` / `D#` / `DT#` / `LTIME#` 常數警告;`LTON` / `CTU_DINT` 等沿用基本 FB 的 Logix 對應建議。
- 匯出:PLCopen 輸出 `<TOD/>` `<DATE/>` `<DT/>` `<wstring/>`(別名正規化,TC6 XSD 通過),TC6 v2.01 沒有 LTIME,以
  `<derived name="LTIME"/>` 輸出;Sysmac 對映為 `TIME_OF_DAY` / `DATE_AND_TIME`;L5X / GX Works3 遇到沒有對應的型別明確拒絕並說明原因。
  匯出器的字串遮罩也認得雙引號字串(`"x;y"` 不會被切斷)。

### 仍未支援(列入 v1.1 backlog)
| 項目 | 備註 |
|---|---|
| 具型別字面值的寬度(`ROL(BYTE#16#81, 1)` 目前依數值取 16 位元) | lexer 尚未保留型別前綴;宣告變數不受影響 |
| `LTOD` / `LDATE` / `LDT`、`SPLIT_DT` / `CONCAT_DT` 等第 3 版延伸 | 少見 |
| 實機時鐘(`RTC`、CODESYS `SysTimeRtcGet`、Siemens `RD_SYS_T`) | 虛擬 PLC 沒有牆上時鐘,可用情境測試強制給值 |

### 已支援、已確認正確
`*_TO_*` 整數/實數/BOOL/TIME 互轉(含溢位繞回與捨入)、`TRUNC`、`*_TO_STRING`、全部數值函式(ABS…ATAN)、
`**` 與 `MOD` 運算子(負數取餘數依 IEC 截斷)、`AND`/`OR`/`XOR`/`NOT` 運算子、
`SEL` / 多引數 `MAX`/`MIN` / `LIMIT`、比較運算子與字串比較、`LEN`/`LEFT`/`RIGHT`、
`TIME` 加減乘除與比較、標準 FB `TON` `TOF` `TP`(含 `ET`)`CTU` `CTD` `CTUD` `R_TRIG` `F_TRIG` `SR` `RS`,以及上列 A2a 新增項目。

## 完整探測結果

| 類別 | 項目 | 狀態 | 說明 |
|---|---|---|---|
| 型別轉換 | INT_TO_REAL 等 *_TO_* | OK |  |
| 型別轉換 | REAL_TO_INT(2.5) 捨入 | OK | IEC:四捨五入(CODESYS 同) |
| 型別轉換 | DINT_TO_INT 截斷溢位 | OK |  |
| 型別轉換 | TRUNC | OK |  |
| 型別轉換 | TRUNC_INT(型別化) | OK |  |
| 型別轉換 | STRING_TO_INT | OK |  |
| 型別轉換 | INT_TO_STRING | OK |  |
| 型別轉換 | REAL_TO_STRING | OK |  |
| 型別轉換 | BOOL_TO_STRING | OK |  |
| 型別轉換 | INT_TO_BCD | OK |  |
| 型別轉換 | BCD_TO_INT | OK |  |
| 型別轉換 | TIME_TO_DINT | OK |  |
| 型別轉換 | DINT_TO_TIME | OK |  |
| 型別轉換 | TO_INT(通用,CODESYS) | OK |  |
| 型別轉換 | TO_REAL(通用,CODESYS) | OK |  |
| 型別轉換 | BYTE_TO_WORD | OK |  |
| 型別轉換 | INT_TO_UINT(-1) | OK |  |
| 型別轉換 | LREAL_TO_REAL | OK |  |
| 數值 | ABS | OK |  |
| 數值 | SQRT | OK |  |
| 數值 | LN | OK |  |
| 數值 | LOG | OK |  |
| 數值 | EXP | OK |  |
| 數值 | SIN | OK |  |
| 數值 | COS | OK |  |
| 數值 | TAN | OK |  |
| 數值 | ASIN | OK |  |
| 數值 | ACOS | OK |  |
| 數值 | ATAN | OK |  |
| 數值 | ATAN2(第 3 版附加) | OK |  |
| 算術 | ADD(函式形式) | OK |  |
| 算術 | SUB | OK |  |
| 算術 | MUL | OK |  |
| 算術 | DIV(整數截斷) | OK |  |
| 算術 | MOD(函式形式) | OK |  |
| 算術 | MOD 運算子(負數) | OK |  |
| 算術 | EXPT | OK |  |
| 算術 | ** 運算子 | OK |  |
| 算術 | MOVE | OK |  |
| 算術 | INT 溢位繞回 | OK |  |
| 位移 | SHL WORD | OK |  |
| 位移 | SHL 中間值依型別截斷 | OK |  |
| 位移 | SHR WORD | OK |  |
| 位移 | ROL WORD | OK |  |
| 位移 | ROL BYTE | OK |  |
| 位移 | ROR BYTE | OK |  |
| 位移 | ROL DWORD | OK |  |
| 位移 | ROR DWORD | OK |  |
| 位移 | ROL n ≥ 寬度 | OK |  |
| 位元邏輯 | AND WORD | OK |  |
| 位元邏輯 | OR / XOR WORD | OK |  |
| 位元邏輯 | NOT BYTE | OK |  |
| 位元邏輯 | NOT 中間值依型別截斷 | OK |  |
| 位元邏輯 | AND(函式形式) | OK |  |
| 位元邏輯 | NOT(函式形式) | OK |  |
| 選擇 | SEL | OK |  |
| 選擇 | MAX(多引數) | OK |  |
| 選擇 | MIN(多引數) | OK |  |
| 選擇 | LIMIT | OK |  |
| 選擇 | MUX | OK |  |
| 比較 | 運算子 > >= = <> <= < | OK |  |
| 比較 | GT(函式形式,可多引數) | OK |  |
| 比較 | EQ(函式形式) | OK |  |
| 比較 | GE/LE/LT/NE(函式形式) | OK |  |
| 比較 | 字串比較 | OK |  |
| 字串 | LEN | OK |  |
| 字串 | LEFT | OK |  |
| 字串 | RIGHT | OK |  |
| 字串 | MID | OK |  |
| 字串 | CONCAT(2 引數) | OK |  |
| 字串 | CONCAT(多引數) | OK |  |
| 字串 | INSERT | OK |  |
| 字串 | DELETE | OK |  |
| 字串 | REPLACE | OK |  |
| 字串 | FIND | OK |  |
| 字串 | STRING 長度上限 STRING(n) | OK |  |
| 時間日期 | TIME + TIME | OK |  |
| 時間日期 | TIME * INT | OK |  |
| 時間日期 | TIME / INT | OK |  |
| 時間日期 | ADD_TIME / SUB_TIME | OK |  |
| 時間日期 | MUL_TIME / DIV_TIME | OK |  |
| 時間日期 | TIME 比較 | OK |  |
| 時間日期 | TOD# 常數 | OK |  |
| 時間日期 | TIME_OF_DAY# 常數 | OK |  |
| 時間日期 | D# 常數 | OK |  |
| 時間日期 | DT# 常數 | OK |  |
| 時間日期 | ADD_TOD_TIME | OK |  |
| 時間日期 | SUB_TOD_TOD | OK |  |
| 時間日期 | SUB_DATE_DATE | OK |  |
| 時間日期 | ADD_DT_TIME | OK |  |
| 時間日期 | CONCAT_DATE_TOD | OK |  |
| 時間日期 | DT_TO_TOD / DT_TO_DATE | OK |  |
| 時間日期 | LTIME# 常數 | OK |  |
| 基本型別 | LREAL / LINT | OK |  |
| 基本型別 | USINT / UDINT / ULINT | OK |  |
| 基本型別 | LWORD | OK |  |
| 基本型別 | CHAR | OK |  |
| 基本型別 | WSTRING | OK |  |
| 基本型別 | REAL 32 位元精度 | OK | IEC REAL 為 32 位元;兩邊皆轉為 REAL 時相等 |
| 標準 FB | TON | OK |  |
| 標準 FB | TOF | OK |  |
| 標準 FB | TP | OK |  |
| 標準 FB | CTU | OK |  |
| 標準 FB | CTD | OK |  |
| 標準 FB | CTUD | OK |  |
| 標準 FB | CTU_DINT / CTU_UDINT(型別化) | OK |  |
| 標準 FB | R_TRIG | OK |  |
| 標準 FB | F_TRIG | OK |  |
| 標準 FB | SR | OK |  |
| 標準 FB | RS | OK |  |
| 標準 FB | TON 經過時間 ET | OK |  |
| 標準 FB | LTON / TON_LTIME(第 3 版) | OK |  |
