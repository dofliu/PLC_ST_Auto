# 測試報告:E12b 大型多軸綜合驗收(第 2 次)— Web UI 完整走查 + 手冊章節

> 2026-12-17 · v1.0 階段 E12(預估 2 次;E12a = 範例、情境、整合單元測試,E12b = 本次 Web UI 完整走查與手冊章節)。
> 範例是 E12a 自行撰寫的**匿名設備**「四柱同步升降平台」(`examples/multiaxis/`),不使用使用者實測的原始文件、專案名稱或設計內容。
> 本次完成後**階段 E 12/12**,下一步階段 F 發布。機架位址與類比數字沿用 E11,**尚未在實機確認**(HV-S11 / HV-S12)。

## 範圍
| 項目 | 內容 |
|---|---|
| 範例檔 | `plc_st/samples/workspace_lift4.json`(隨套件安裝):`tools/build_samples.py` 由 `examples/multiaxis/lift4_ws.json` 的三個 POU + 情境、`rack.json`、`lift4.csv` 組成(`--check` 與單元測試確認一致);儲槽轉送站範例加 `"id": "tank"` |
| API | `GET /api/workspace/examples`(範例選單:id、名稱、說明、Profile、POU 摘要、是否附機架 / 點位表)、`GET /api/workspace/example/<id>`(`tank`、`lift4`;未知 id → 404 並列出可用 id);`GET /api/workspace/example` 不帶 id 仍是儲槽轉送站(E8b 相容) |
| 情境摘要 | `/api/workspace/verify`(與工作區產生)的 `scenario` 多了 `t_ms`(最後一步結束的模擬時間)、`fast_forward`(快轉統計)、`feedback = {rules, fires}`(有設備回授規則時) |
| UI | 「產生」頁多 POU 工作區:「載入範例」改為**範例選單**(儲槽轉送站 / 四柱同步升降平台(多軸 · 機架))+ 按鈕;範例附點位表與機架組態時**一併套用**到「產生」頁點位表與「模擬」頁機架卡片(工作區 / 自己的點位表 / 不同的機架會被取代時先列出確認,取消則全部不變;沒有附的範例不動它們);POU 結果列新增「🔌 回授 n 條」(滑過看觸發次數)與長時程「⏩ 模擬 5 h 1 min 49 s」(≥ 1 萬個週期才顯示,滑過看週期數與快轉) |
| 手冊 | 新增**第 15 節「綜合演練:大型多軸範例(四柱同步升降平台)」** 15.1–15.5(載入 → 逐一驗證 → 情境 → 機架回放 / 釘選 → SCL 匯出 / 現場假設 → 指令列對照),原第 15–16 節順延為 16–17(目錄、`17.2` 連結同步);5.3 範例選單與 API 說明 |
| README | 狀態(E1–E12 完成、階段 E 12/12)、E8b 段落、「大型多軸綜合範例(E12)」加 Web UI 走查與截圖 |
| 測試 | `tests/test_e12b.py` 18 項、`tests/ui_e12b.js` 26 項(CI 已加入)、`tools/check_install.py` +1 項(`--url` 10/10) |

## UI 走查 `tests/ui_e12b.js`(26 項,CI 已加入)
| 編號 | 測試 | 結果 |
|---|---|---|
| 01–02 | 範例選單兩個選項(預設儲槽轉送站),與 `GET /api/workspace/examples` 一致(lift4 附機架與點位表) | ✔ |
| 03 | 已有工作區、自己的點位表、不同機架(示範機架)時載入 → 確認訊息列出三項;按取消 → 分頁、點位表、機架都不變 | ✔ |
| 04–05 | 確定 → `TYPE E_AxisState ○` / `FB FB_Axis ○` / `PRG Lift4 ○`、Profile `siemens-s7-1200`;點位表 52 點、機架 CPU 1214C + 3 個模組,提示列出套用內容 | ✔ |
| 06–07 | FB 分頁:既有程式碼(只驗證)、「14 步 · 回授 5 條」、參數晶片 23 個(11 入 12 出,不含內部變數 `tWd`);PRG 分頁「整合情境 38 步 · 回授 21 條」 | ✔ |
| 08–09 | 「逐一產生 / 驗證」:三個皆 ✔、約 0.6 s、合併 360 行;**編輯器內容與 `examples/multiaxis/lift4.st` 逐字相同** | ✔ |
| 10–11 | FB_Axis 結果「check 0 錯 · 單元情境 PASS 14/14 · CASE 9/9 · 🔌 回授 5 條」(短情境沒有 ⏩);Lift4「整合情境 PASS 38/38 · CASE 14/14 · 🔌 回授 21 條 · ⏩ 模擬 5 h 1 min 49 s」,滑過「181,091 個掃描週期,快轉跳過 180,333 個」 | ✔ |
| 12–14 | 時間軸「POU 3/3 · PROGRAM Lift4」驗證通過;合併預覽(check 0 錯、POU 位置晶片 TYPE 第 3 行 / FB 第 17 行 / PRG 第 152 行、整合情境已放到「測試」頁),點晶片跳行 | ✔ |
| 15–16 | 「測試」頁已帶入整合情境(回授 21 條)→ PASS 38/38、`CASE 100%`、⏩ 長時程 5 h,數秒內完成 | ✔ |
| 17–20 | 「模擬」頁機架(範例帶入)「已綁定 52 / 62」綠色、CPU + 插槽 2 / 3 / 4;批次 110 週期套用 21 條回授 → 最後一週期四軸上極限亮、輸出全 OFF;釘選 13 個訊號(「釘選」檢視);游標在上升途中 → 插槽 3 DQ 16 點與鎖銷 / 伺服 / 煞車回授燈亮 | ✔ |
| 21–23 | 匯出卡片 PLCopen / SCL / ST 可匯出、L5X / GX / Sysmac 不支援;SCL 預覽含 `FUNCTION_BLOCK "FB_Axis"`、`"Lift4_FB"` + `DATA_BLOCK "Lift4_DB"` + `ORGANIZATION_BLOCK "Lift4"`、`ax : ARRAY[1..4] OF "FB_Axis";`、`TON_TIME`;現場假設 6 項 0 / 6 → 逐項勾選 → 6 / 6、卡片變綠 | ✔ |
| 24 | 再載入儲槽轉送站:只確認工作區,點位表與機架保留(該範例沒有附) | ✔ |
| 25–26 | 全程沒有 JS 例外;手機版(iPhone 13,390 px)載入多軸範例,範例選單與按鈕在畫面內、頁面不水平捲動 | ✔ |

截圖(`docs/screenshots/e12b/`,手冊第 15 節使用 01–04):
- `01_ws_lift4_loaded.png`:載入後的三個 POU 分頁,FB_Axis 的程式碼、單元情境「14 步 · 回授 5 條」與參數晶片
- `02_ws_lift4_verified.png`:逐一驗證完成,Lift4 結果列(PASS 38/38、CASE 14/14、回授 21 條、模擬 5 h 1 min 49 s)與合併預覽(360 行、POU 位置晶片)
- `03_sim_rack_replay.png`:「模擬」頁範例機架回放上升途中(插槽 3 DQ 16 點全亮)+ 釘選波形
- `04_export_scl_assumptions.png`:「匯出」頁現場假設 6 / 6 已確認、匯出卡片、SCL 預覽
- `05_mobile_ws.png`:手機版工作區範例選單

## 單元測試 `tests/test_e12b.py`(18 項)
| 類別 | 測試 | 結果 |
|---|---|---|
| Sample | `workspace_lift4.json` = `build_lift4()` 輸出、`--check` 一致;內容:三個 POU 程式碼 / 情境與 `examples/multiaxis/` 原檔逐字相同、沒有 LLM 需求、機架 = `rack.json`、點位表 = `lift4.csv`(52 點)、files 都存在;儲槽轉送站 `id` 與 `WS_EXAMPLES` 順序 | ✔ |
| ExampleApi | 清單(id / 名稱 / 機架 / 點位表旗標、不帶程式碼);`/api/workspace/example` = `/tank`、`/lift4` = 範例檔;未知 id、`..`、`../../etc/passwd`、`lift4.json`、空字串、大寫 → 404 | ✔ |
| VerifyChain | 依 UI 順序(已驗證 POU trim 後以空白行相接)逐一驗證:0 錯誤、0 個 `safety:` / `hw:`;FB 摘要 14 步 9/9、回授 5 條、`t_ms` 31800、週期 < 1 萬;Lift4 38 步 14/14、回授 21 條、181,091 週期、`t_ms` = 5 h 1 min 49.1 s、快轉 > 99%;合併 = `lift4.st`、0 錯誤、位置 3 / 17 / 152、360 行;範例機架 + 點位表 + 合併程式 → 綁定 52 / 62 通道、0 問題;沒有回授規則的情境摘要沒有 `feedback`;**手冊 15.1 的練習**:FB_Axis 看門狗逾時失效 → 單元情境在「煞車放不開」步驟失敗 | ✔ |
| Page | 範例選單選項 = `WS_EXAMPLES`(順序相同)、載入 API、結果列徽章與機架 / 點位表套用 | ✔ |
| DocsAndTooling | CI 有 `ui_e12b.js`、安裝檢查有 `/api/workspace/example/lift4`;手冊第 15 節位置(疑難排解之前)、目錄連結、17.x 重編號、截圖存在(e12b ≥ 4 張)、關鍵字;**章節「指令列對照」5 個指令依序實際執行**(workspace → test --require-coverage → hw check → export SCL → TIA 標籤表依機架)全部 exit 0,輸出與章節摘錄一致、合併檔 = `lift4.st`;README | ✔ |

## 撰寫時的發現
- **POU 結果列看不出長時程與回授**:E8b 的結果列只有「情境 PASS n/n · CASE」,整合情境模擬了 5 小時、21 條回授規則觸發 438 次,
  在工作區裡完全看不出來(只有到「測試」頁才看得到)→ 情境摘要加 `t_ms` / `fast_forward` / `feedback`,結果列顯示「🔌 回授 21 條」
  「⏩ 模擬 5 h 1 min 49 s」。
- **範例只有程式沒有硬體**:多軸範例的價值有一半在 S7-1200 機架(52 個 AT 位址、荷重類比),若載入範例只換工作區,合併後還要自己貼
  機架組態與點位表才能看到機架回放 → 範例附機架與點位表時一併套用(取代前先確認,沿用「試用:液位槽範例」的規則)。
- 手冊練習「拿掉軸故障步驟看覆蓋率掉到 13/14」:情境的按鈕狀態會延續,只刪注入故障的兩步會讓下一步沒有下降鈕的上升緣而失敗
  (E12a 也遇到)→ 手冊寫明要在「傾斜保護」步驟補 `"I_LowerPB": false`,與 `tests/test_e12.py` 的做法一致。

## 回歸
| 項目 | 結果 |
|---|---|
| 單元測試(全部,matiec 已建置) | **1451 項通過**、0 略過(本次新增 18 項) |
| UI E2E(本機 13 套) | **518/518**:`ui_e12b` 26、`ui_e8b` 41(範例按鈕改為選單後仍相容)、`ui_e12a` 16、`ui_e2e` 130、`ui_e11_h3` 47、`ui_e11_h3b` 52、`ui_e11_h6` 37、`ui_e10` 32、`ui_e7` 22、`ui_e4` 18、`ui_e6` 19、`ui_e9` 47、`ui_d2` 31;其餘套件由 CI 執行 |
| `tools/check_install.py --url` | 10/10(+1:範例清單與 lift4) |
| `tools/build_samples.py --check` | 4 個範例檔一致 |
| 題庫 `plc-st bench` | 30/30 |
| `tools/ci_examples.py` | 29 支範例、12 個情境、2 個多 POU 工作區、3 個機架組態;失敗 0 |

## 未完成 / 下一步
- **LLM 需求版多軸工作區**:多軸範例目前只有既有程式碼(只驗證)。有 LLM 金鑰時再撰寫 `lift4_llm.json`(FB_Axis 與 Lift4 的需求文字)並以
  `plc-st workspace … --provider openai --model gpt-5-mini` 實測 LLM 逐一產生;本次環境沒有任何 LLM 金鑰,未撰寫、未執行(不以 mock 代替)。
- 階段 F:F1 手冊 / README 補齊(全手冊截圖更新、目錄)、實機驗證清單補 H 系列與階段 E 新功能項目(例:多軸範例的 SCL 多重背景陣列在 TIA 匯入);
  F2 全專案回歸 → `docs/test_report_v1.0.md` → 等待使用者確認發布。
