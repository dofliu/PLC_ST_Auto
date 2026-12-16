# 測試報告:E11 H6 機型與模組整合驗收 + 使用手冊「選擇機型與模組」

> 2026-12-16 · v1.0 階段 E11(H1 → H2 → H0 → H3a → H3b → H4 → H5 → **H6**,E11 完成)。
> 型錄與類比數字沿用 H1(Siemens S7-1200 系統手冊 03/2014,A5E02486680-AG)與 H4 換算,**尚未在實機確認**(HV-S11 / HV-S12)。

## 範圍
| 項目 | 內容 |
|---|---|
| 手冊範例 | `examples/rack/mixer_1215c/`(自行撰寫的加熱攪拌槽):**非示範機架** CPU 1215C DC/DC/DC + 訊號板 SB 1231 AI1 + 插槽 2 SM 1223 DI8/DQ8;`rack.json`(類比量程 / 工程值)、`mixer.csv`、`mixer_mistakes.csv`(四種錯誤)、`mixer.st`、`mixer.scenario.json`(17 步) |
| 補足的組合 | H1–H5 尚未涵蓋的 **訊號板類比**(SB 1231 AI1 %IW80,0–20 mA:沒有斷線、有下溢)、**CPU 內建 AQ**(1215C %QW64,0–20 mA)、**SM 1223 數位混合模組**、**IEC 定址的點位表 / 程式**(`%IW40` = 位元組 80) |
| UI E2E | `tests/ui_e11_h6.js` 37 項:新組態從下拉選單建立 → 點位表交叉檢查 → 程式綁定 → 量程 / 工程值 → 互動模擬 → 情境 → TIA 標籤表依機架 → 匯出頁 → 下載 rack.json 給 `hw sheet` → IEC 定址 → 手機(CI 已加入) |
| 手冊 | 新增 **第 10 節「選擇機型與模組(S7-1200)」**(10.1 選擇 CPU 與模組 → 10.2 位址配置與交叉檢查 → 10.3 機架燈號跟著模擬 → 10.4 類比換算與情境 → 10.5 位址依機架匯出與實機對照表),8 張整合截圖;原第 10–15 節順延為 11–16(目錄、錨點、內文「第 N 節」與 README 的章節引用同步) |
| 範例工具 | `tools/ci_examples.py` 與 `tools/hw_pack.py` 支援 `examples/rack/` 子資料夾(一個子資料夾一組機架 + 點位表 + 程式 + 情境) |
| 走查修正 | 機架卡片徽章原本只看組態:點位表有 4 個交叉檢查警告時仍是綠色「已綁定 7 / 45」→ 附「· ⚠ 4」並改黃色(滑鼠提示說明) |

## 設計重點
- **為什麼用新範例**:H3–H5 的 E2E 都以「試用:液位槽範例」(示範機架 1214C + 4 個 SM)為主;H6 改成使用者實際會做的事 ——
  從空白開始用下拉選單選型號、上傳自己的點位表與程式 —— 並刻意選 H 系列沒有走過的組合(訊號板類比、CPU 內建 AQ、SM 1223、IEC 定址)。
  範例的位址全部是手冊數字(CPU 內建、訊號板、插槽 2),沒有推定值。
- **範例放子資料夾**:`tools/ci_examples.py` 會把同資料夾的每個點位表 / .st 與每個機架組態交叉檢查(要求 0 個 `hw:` 警告),
  兩組機架放同一層會互相檢查失敗;改為遞迴搜尋 `examples/rack/**/`,一個子資料夾一組。`tools/hw_pack.py` 的 `rack/` 也保留子資料夾
  (117 → 122 個檔案);情境配對、`test_a3_ci` 計數、`test_e11_h5` 驗證包比對、`test_e10` 假設稽核(+1 支 4 項)跟著更新。
- **情境的量化誤差**:60 °C 換成原始值是 11059,程式換回來是 59.9989 °C(< 60),「槽溫 60 °C → 停止加熱」第一次寫情境時失敗;
  改用 61 °C 並寫進手冊 10.4(邊界值比對要留意,或在程式用回差)。
- **徽章**:`rkXw()` = 點位表交叉檢查(格式錯誤算 1)+ 程式 AT 交叉檢查(語法錯誤算 1)+ 點位表 ↔ 程式不一致;Profile 提示不算
  (另有一鍵切換)。只在沒有組態錯誤時附加,既有測試的「已綁定 12 / 64」「✘ 2 個組態錯誤」等狀態不變。

## 單元測試 `tests/test_e11_h6.py`(21 項)
| 類別 | 測試 | 結果 |
|---|---|---|
| Example | 組態 0 問題、45 通道(DI 22 / DQ 18 / AI 3 / AQ 2)、5 V 200 / 1600 mA、CPU AQ %QW64–%QW66 / SB AI %IW80 / 插槽 2 位址全部「手冊」 | ✔ |
| Example | 類比組態:CPU AI 0–10 V → 0…150 °C、SB 0–20 mA → 0…20 m³/h(沒有斷線門檻)、CPU AQ 0–20 mA → 0…1500 rpm、沒寫的通道 = 預設 | ✔ |
| Example | `mixer.csv` 0 問題;`mixer_mistakes.csv` 第 6 / 8 / 10 / 11 行四種錯誤(通道不存在、同一通道、類比對不齊、不在模組上) | ✔ |
| Example | `mixer.st`:0 錯誤、0 個 `hw:` / `safety:` 警告、4 項現場假設;`view()` 綁定 11 個通道(名稱逐一比對)、沒有不一致 | ✔ |
| Example | 情境 17 步 PASS;刪掉 `analog` 後 `plc-st test --rack` 由機架取得量程 PASS、沒有 `--rack` 時明確報錯 | ✔ |
| Example | 量化誤差:61 °C 步驟、手冊有說明 | ✔ |
| IecAddressing | 轉換後的程式 / 點位表(`%IX8.0`、`%IW40`、`%QW32`) | ✔ |
| IecAddressing | `check_points(addressing="iec")` 0 問題(用 s7 讀一定有錯)、`check(profile="iec")` 只有 Profile 提醒、`view()` 綁定與 S7 版完全相同、模組位址 `AI %IW40` | ✔ |
| IecAddressing | `analog_map(..., "iec")` 3 個類比、`/api/test`(Profile iec、量程由機架)17 步 PASS | ✔ |
| IecAddressing | TIA 標籤表依機架:IEC 與 S7 點位表輸出**逐格相同**、3 筆 IEC → TIA 位址換算提醒、類比註解相同 | ✔ |
| Export | TIA 依機架類比註解(CPU 內建 AI / 訊號板 AI / CPU 內建 AQ)、0 警告 | ✔ |
| Export | BOOL 位址清空 → %I0.0–%I0.4、%Q0.0–%Q0.2(CPU 內建優先,與 `hw assign` 相同) | ✔ |
| Export | `hw sheet`:訊號板列、0–20 mA 中點 / 下溢、沒有斷線測試點、CPU AQ 750 rpm / 限制為 0;CLI = `rack.sheet()` | ✔ |
| Export | Web API:`/api/hw/rack` 11 / 45、`/api/export/status` 11 點 0 問題 2 個模組、`/api/tags/export` 類比 3 | ✔ |
| Tooling | `tools/ci_examples.py` 驗證子資料夾的機架與情境 | ✔ |
| Tooling | `tools/hw_pack.py` 複製 `rack/mixer_1215c/` 5 個檔案 | ✔ |
| UiAndCi | CI 執行 `ui_e11_h6.js`、E2E 使用手冊範例;徽章計入交叉檢查警告 | ✔ |
| Manual | 第 10 節存在、目錄連結、10.1–10.5 標題 | ✔ |
| Manual | 章節引用的 8 張截圖與 5 個範例檔都存在 | ✔ |
| Manual | 章節中的 `plc-st hw show / hw check / check / test / tags / hw sheet` 指令全部實際執行、exit 0 | ✔ |

## UI E2E `tests/ui_e11_h6.js`(37 項,CI 已加入)
| 編號 | 測試 | 結果 |
|---|---|---|
| 01–02 | 沒有機架 → 「設定機架」展開組態並聚焦 CPU;13 種 CPU 依系列分組;沒選 CPU 時訊號板 / 插槽停用 | ✔ |
| 03 | 選 CPU 1215C DC/DC/DC:28 通道、訊號板與插槽 2–9 可選、組態 JSON 同步 | ✔ |
| 04 | 加 SB 1231 AI1 + 插槽 2 SM 1223 DI8/DQ8:45 通道、SB 疊在 CPU 上、5 V 200 / 1600 mA | ✔ |
| 05–06 | 預設 Profile iec:IEC 位址(AI %IW32–%IW33、SB AI %IW40)與提示;一鍵切換 → TIA 位址 | ✔ |
| 07 | 插槽 3 空著 → 組態警告、徽章黃色、空插槽框;移除後消失 | ✔ |
| 08–10 | 上傳 `mixer_mistakes.csv`:四種錯誤;徽章「已綁定 7 / 45 · ⚠ 4」黃色 + 提示;同一通道黃框;點「點位表第 11 行」→ 選取那一行 | ✔ |
| 11–12 | 上傳 `mixer.csv` → ✔、徽章綠色;載入 `mixer.st` → 11 個通道都是「點位表 N · 程式 M」 | ✔ |
| 13–17 | 讀值晶片預設量程(SB = ±10V);通道表 SB 量程 4 種;改 0-20mA 寫進 `sb.analog`;貼上範例組態 JSON → 工程值範圍;SB 提示含組態備註 | ✔ |
| 18–19 | 單步:工程值讀值;類比輸入模擬列 CPU 0–10 V(0…176.4 °C、只有上溢)與 SB 0–20 mA(-3.52…23.52、上溢 / 下溢、沒有斷線) | ✔ |
| 20–22 | 點 CPU 與 SM 1223 輸入燈 + 25 °C / 5 m³/h 待寫入;按啟動 → 攪拌(CPU DQ.0)與加熱器(SM 1223 DQ.0)亮、CPU AQ0 16589 → 900.0 rpm(提示 12.00 mA) | ✔ |
| 23–25 | 流量計下溢 → SB 讀值紅框、同週期停機、警報燈(SM 1223 DQ.1)亮;SB 沒有通道燈 / DIAG(插槽 2 DIAG 維持綠);恢復後警報栓鎖 | ✔ |
| 26–28 | 情境檔 17/17 PASS;刪掉 analog(量程由機架)17/17 PASS;期望 800 rpm → FAIL `16589(12 mA · 900 rpm)` | ✔ |
| 29–30 | TIA 依機架:類比 3 點附量程(配置 0 點);BOOL 位址清空 → 配置 8 點到 CPU 內建通道 | ✔ |
| 31 | 匯出頁:CPU 1215C DC/DC/DC + 2 個模組、✔ 11 個 I/O 位址、3 個類比通道 | ✔ |
| 32 | 「下載 rack.json」= 目前組態(含 analog)→ `python -m plc_st hw sheet` 產生對照表(SB 0–20 mA 下溢、CPU AQ 750 rpm) | ✔ |
| 33–35 | Profile iec + IEC 點位表 / 程式:11 通道綁定、IEC 位址顯示;TIA 依機架送出 `addressing: iec`、%IW40 → %IW80 提醒、類比註解相同;匯出頁 ✔ 11 + 建議切換 | ✔ |
| 36–37 | 手機(iPhone 13):機架在框內、類比輸入列 2 列、頁面不橫向溢出;沒有 JavaScript 錯誤 | ✔ |

## 回歸
| 項目 | 結果 |
|---|---|
| 全部單元測試(`python -m unittest discover -s tests`) | **1397 項通過**(+21;matiec 未建置,6 項略過,CI differential job 會跑) |
| UI E2E | `ui_e11_h6` **37/37**、`ui_e11_h5` 22/22、`ui_e11_h4` 34/34、`ui_e11_h3b` 52/52、`ui_e11_h3` 47/47、`ui_e11_h0` 8/8、`ui_e2e` 130/130、`ui_d2` 31/31、`ui_e10` 32/32、`ui_e7` 22/22 |
| `tools/ci_examples.py`(含 TC6 XSD) | 29 支範例、**11 個情境**、1 個多 POU 工作區、**2 個機架組態**;失敗 0 |
| 題庫 `plc-st bench` | 30/30 |
| `tools/stdlib_probe.py --summary` | 112/112 |
| `tools/build_samples.py --check` | 一致 |
| `tools/hw_pack.py` | **122 個檔案**(+5:`rack/mixer_1215c/`)、失敗 0 |
| `tools/check_install.py` | `--bin`(乾淨 venv 安裝 wheel)23/23、`--url` 9/9(本機未裝 lxml,`--no-xsd`) |

## 截圖 `docs/screenshots/e11_h6/`
| 檔案 | 內容 | 手冊 |
|---|---|---|
| `01_config_dropdowns.png` | 下拉選單建立 CPU 1215C + SB 1231 AI1 + SM 1223 DI8/DQ8,模組下方預設位址、5 V 匯流排 | 10.1 |
| `02_cross_check.png` | 交叉檢查四種錯誤、同一通道黃框、徽章「已綁定 7 / 45 · ⚠ 4」 | 10.2 |
| `03_bound_ranges.png` | 11 個通道綁定、讀值晶片顯示量程 | 10.4 |
| `04_live.png` | 互動模擬:CPU / SM 1223 燈號、讀值 25 °C / 900 rpm / 5 m³/h、類比輸入模擬列 | 10.3(README) |
| `05_underflow.png` | 流量計下溢:SB 讀值紅框、停機、警報燈亮 | 10.4 |
| `06_scenario.png` | 情境 PASS 17/17(37 項檢查) | — |
| `07_tags_rack.png` | TIA 標籤表依機架:BOOL 點位配置到 CPU 內建通道、類比 3 點附量程 | 10.5 |
| `08_export_rack.png` | 匯出頁:CPU 內建 AI / 訊號板 AI / CPU 內建 AQ 的量程 | 10.5 |
| `09_iec.png` | Profile iec:IEC 位址(`%IX0.0`、`SB AI %IW40`)與切換提示 | — |
| `10_mobile.png` | 手機:機架與讀值晶片 | — |

## 待實機 / 後續
- **HV-S11**:CPU 1215C 內建 AQ(%QW64)、訊號板(%IW80)、SM 1223 插槽 2 的位址在 TIA 裝置總覽確認(`plc-st hw sheet examples/rack/mixer_1215c/rack.json`
  可產生這個組合的對照表);實驗室確切型號仍待使用者提供(型錄涵蓋整個 S7-1200 G1 系列)。
- **HV-S12**:SB 1231 AI1 0–20 mA 的下衝 / 下溢實際讀值;訊號板 / CPU 內建類比故障時實機的指示方式(機架圖目前只在讀值晶片顯示,沒有通道燈 / DIAG)。
- **後續(v1.1 評估)**:工程值 `scale` 目前只能在組態 JSON 設定(通道表只改量程);機架組態仍只存在瀏覽器與 `rack.json`;
  SCL 匯出檔頭加通道 / 量程註解、`generate` 帶機架通道表進 prompt(H2 / H5 後續)。
