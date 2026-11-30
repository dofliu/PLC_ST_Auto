# 測試報告 A2b:時間日期型別與運算、型別化標準 FB、WSTRING / CHAR

日期:2026-11-30(v1.0 衝刺計畫 階段 A 第 2 項的後半;A2 完成)

## 範圍
- **型別與常數**:`LTIME`、`TOD`(`TIME_OF_DAY`)、`DATE`、`DT`(`DATE_AND_TIME`);`LT#`/`LTIME#`、`TOD#`、`D#`/`DATE#`、`DT#` 常數(前綴不分大小寫);
  `T#1h_30m` 底線、`us`/`ns` 單位。內部皆以毫秒整數表示(TOD 午夜起算、DATE/DT 自 1970-01-01 UTC 起算;LTIME 模擬解析度 1 ms)。
- **函式**:`ADD_TOD_TIME` `SUB_TOD_TIME` `ADD_DT_TIME` `SUB_DT_TIME` `SUB_TOD_TOD` `SUB_DATE_DATE` `SUB_DT_DT` `CONCAT_DATE_TOD`
  `DT_TO_TOD` `DT_TO_DATE`(含長名)、`ADD_LTIME` `SUB_LTIME`、`TIME_TO_LTIME` 等互轉、`*_TO_STRING` / 通用 `TO_STRING` 依型別輸出 IEC 格式。
- **標準 FB**:`CTU/CTD/CTUD_{DINT,LINT,UDINT,ULINT}`(上下限依型別)、`LTON` `LTOF` `LTP`、`TON_LTIME` `TOF_LTIME` `TP_LTIME`。
- **字串型別**:`WSTRING`(雙引號字串、`$"` 跳脫、`WSTRING(n)`)、`CHAR`。
- **檢查器**:日期時間型別互相指定報型別不符;`TOD - TOD` → TIME、`TOD + TIME` → TOD;`DATE + TIME`、`TOD + TOD` 報錯;函式回傳型別推斷。
- **profile / 方言 / 匯出**:Rockwell、S7-1200、MELSEC、Sysmac 不支援的型別(依手冊近似,**待實機**);Rockwell 對日期常數警告、型別化 FB 沿用 Logix 對應建議;
  PLCopen `<TOD/>` `<DATE/>` `<DT/>`(TC6 XSD 通過,LTIME 以 derived 輸出)、Sysmac `TIME_OF_DAY` / `DATE_AND_TIME`、L5X / GX Works3 明確拒絕。
- **外部給值**:CLI `--set t=TOD#08:00:00`、情境 JSON 的 `set` 與 `expect` 可寫時間日期常數;UI 強制值接受同樣寫法;I/O 面板與波形以 `TOD#…` `D#…` `DT#…` 顯示。

## 順帶修正的既有缺陷
| 缺陷 | 修正前 | 修正後 |
|---|---|---|
| `TIME_TO_STRING(T#1s500ms)` | `'1500'` | `'T#1s500ms'`(CODESYS 格式) |
| `T#-22h30m` | -21.5 h(負號只作用於第一段) | -22.5 h(負號作用於整個時間,IEC) |
| 匯出器字串遮罩 | 雙引號字串內的 `;` 會切斷宣告 | 認得 `"..."` |

## 結果
| 項目 | 結果 |
|---|---|
| 標準函式探測 `tools/stdlib_probe.py` | OK 97 → **112 / 112(100%)**;WRONG 0、MISSING 0(v1.0 目標 ≥ 95% 達成) |
| 單元測試(全部) | **628 項通過**、0 略過;新增 `tests/test_a2b.py` 32 項;`BASELINE_OK` 97 → 112 |
| UI E2E `tests/ui_a2b.js` | **11/11 PASS**(截圖 `docs/screenshots/a2b/`) |
| UI E2E 回歸 `tests/ui_a2a.js` / `tests/ui_e2e.js` | **11/11**、**130/130 PASS**(截圖輸出至暫存目錄) |
| 範例檢查器回歸(examples + golden 共 36 檔) | 與修改前**完全相同** |
| 新範例 `examples/datetime_demo.st` + `.scenario.json` | 檢查無問題、情境 3/3 步 8 項檢查通過、PLCopen XSD 通過 |

## 邊界值測試重點(`tests/test_a2b.py`)
- `TOD#23:00:00 + T#2h` 回繞為 01:00;`SUB_TOD_TIME(TOD#00:30, T#1h)` = 23:30;`SUB_TOD_TOD` / `SUB_DT_DT` 結果可為負
- `D#2024-02-29` 閏日、`D#2023-02-29` / `TOD#24:00:00` / `TOD#12:60:00` 解析即報錯;`DT_TO_DATE(…23:59:59.999)` 只留整日
- `ADD_DT_TIME(DT#2026-11-30-23:59:59, T#1s)` 跨日到 12-01;`LTIME#1500us` → 2 ms(模擬解析度)
- `CTD_DINT` PV = 100000(超出 INT)、`CTD_UDINT` 在 0 停止、原 `CTU` 仍在 32767 停止
- 外部給值 `"D#2026-01-01 junk"` 報錯、純數字字串視為毫秒

## 截圖
| 檔案 | 內容 |
|---|---|
| `01_editor_check.png` | datetime_demo.st 靜態檢查無問題 |
| `02_check_mismatch.png` | `now_tod := T#1h30m` → type mismatch: TIME assigned to TOD |
| `03_sim_io_panel.png` | I/O 面板 `TOD#09:30:00`、`D#2026-11-30`、`DT#2026-11-30-09:30:00` |
| `04_scenario_pass.png` / `05_scenario_fail.png` | 期望值寫 TOD#/DT#/T# 的情境通過;錯誤期望被偵測 |
| `06_export_cards.png` | PLCopen / SCL 可匯出,L5X / GX Works3 / Sysmac(LTIME)拒絕並說明 |

## 已知限制 / 待實機
- profile 型別差異(S7-1200 無 LTIME/DT、MELSEC 無日期時間型別、Sysmac 無 LTIME)依手冊整理,**待實機確認**。
- 情境失敗訊息的實際值仍以毫秒數字顯示(期望值保留原文字);LTIME 解析度 1 ms;具型別字面值寬度(`BYTE#16#81`)列入 v1.1 backlog。
