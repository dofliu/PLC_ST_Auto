# 測試報告:E12a 大型多軸綜合驗收(第 1 次)— 匿名多軸範例 + 整合測試

> 2026-12-17 · v1.0 階段 E12(預估 2 次;本次 E12a = 範例、情境、整合單元測試、UI 快速走查;E12b = Web UI 完整走查與手冊章節)。
> 範例為**自行撰寫的匿名設備**(四柱同步升降平台),不使用使用者實測的原始文件、專案名稱或設計內容。
> 機架位址與類比數字沿用 E11(Siemens S7-1200 系統手冊 03/2014),**尚未在實機確認**(HV-S11 / HV-S12)。

## 範圍
| 項目 | 內容 |
|---|---|
| 範例 | `examples/multiaxis/`:`types.st`(`E_AxisState` 9 個狀態、`E_Seq` 5 個狀態)、`fb_axis.st`(FUNCTION_BLOCK FB_Axis:鎖銷 + 伺服 + 保持煞車 + 上下極限,每一步等回授、逾時 / 失去回授 / 極限矛盾 → FAULT)、`main.st`(PROGRAM Lift4:`ax : ARRAY[1..4] OF FB_Axis`、順序 / 彙總 / 保護、2 h 集中給油、RETAIN 計數、6 項現場假設)、`lift4_ws.json`(多 POU 工作區)→ 合併為 `lift4.st`(360 行) |
| 機架 / 點位表 | `rack.json`:S7-1200 原型組合 **CPU 1214C DC/DC/DC + SM 1221 DI16 + SM 1222 DQ16 + SM 1231 AI4**(荷重 4–20 mA → 0…20 t);`lift4.csv` 52 點(27 DI / 24 DQ / 1 AI),宣告由 `plc-st tags` 產生 |
| 情境 | `fb_axis.unit.json`(FB 單元情境 14 步、5 條回授規則、4 條不變式);`lift4.scenario.json`(整合情境 38 步、**21 條設備回授規則**、**8 條逐週期安全不變式**、荷重工程值 / 斷線、warm 重啟、兩段 2.5 h 長時程待機) |
| 單元測試 | `tests/test_e12.py` 36 項(下表) |
| UI 走查 | `tests/ui_e12a.js` 16 項(CI 已加入),截圖 `docs/screenshots/e12a/` 2 張 |
| 工具 | `tools/ci_examples.py`:情境配對與機架交叉檢查涵蓋所有範例子資料夾(`examples/multiaxis/`);多 POU 工作區的 POU 片段檔(`*_ws.json` 的 `file`)不能單獨執行 / 檢查,改由工作區步驟驗證,情境與機架只用合併後的程式 |

## 範例如何串起階段 E
| 階段 E 功能 | 在範例中的用法 | 驗證 |
|---|---|---|
| E1 工控安全 lint | 計時器全在分支外每週期呼叫、安全輸入沒有預設 TRUE、CASE 分支內不比對選擇子 | IEC 0 個問題、S7-1200 0 個 `safety:`;三種典型錯誤寫法(看門狗移進分支、急停輸入 `:= TRUE`、TRAVEL 分支內比對 `seq = POWER_UP`)都被抓到 |
| E2 列舉 | `E_AxisState` / `E_Seq`,情境以名稱比對(`"ax[2].FaultAt": "BRAKE_OPEN"`) | SCL 匯出寫成數值 + 名稱註解 |
| E3 FB 實例陣列 | `ax : ARRAY[1..4] OF FB_Axis`,每軸明確接線,FOR 迴圈彙總 `ax[i].IsLocked` 等 | 情境讀 `ax[1..4].State`;SCL 為 FB Static 區多重背景陣列 |
| E4 CASE 覆蓋率 | FB 9 個狀態(合併四個實例)+ 主程式 5 個狀態 | 14/14(100%);拿掉軸故障步驟 → 13/14、未覆蓋 `E_AxisState#FAULT`、`--require-coverage` exit 1 |
| E6 長時程 | 2 h 集中給油間隔,兩段 2.5 h 待機 | 模擬 5 h 1 min 49 s(181,091 個週期)**0.48 s**,快轉跳過 99.58%;`--no-fast` 逐週期 97.5 s,逐步結果與覆蓋率**完全相同** |
| E7 設備回授 | 每軸 5 條(鎖銷 300 ms、伺服 500 ms(急停時 STO 斷電:條件讀 `I_EStopOk`)、煞車 200 ms、上 / 下行程 4 s,第 3 軸 4.5 s)+ 給油壓力 1.5 s | 停用規則注入故障:煞車放不開、上極限不動作(傾斜)、給油管路堵塞 |
| E8 多 POU 工作區 | TYPE → FB_Axis(單元情境)→ PROGRAM Lift4(整合情境) | 三個 POU 依序驗證,合併結果與 `lift4.st` **逐字相同** |
| E10 現場假設 | 檔頭 `ASSUMPTIONS:` 6 項(常閉停止鈕、急停 STO、光柵、彈簧鎖銷 / 煞車、伺服就緒、荷重 4–20 mA、非安全等級) | `extract()` 6 項;匯出時提示 |
| E11 S7-1200 | 52 個 AT 位址依原型機架 | 組態 0 問題、點位表 0 問題、綁定 52 / 62 通道;量程可由機架取得;TIA 標籤表依機架(類比註解)、BOOL 位址清空後 51 點依序配置到機架通道(沒有落到 `%M`) |

## 情境 `lift4.scenario.json`(38 步)
正常:上升一次(上電交握 → 同步上升 → 斷電上鎖)、已在上方再按上升不動作、下降、超載 17 t 不允許上升、上升途中停止(停在中間)、從中間再上升。
保護:下降途中光柵遮斷 → 警報(四軸依序上鎖,不是軸故障)、第 2 軸煞車放不開 → BRAKE_OPEN 2 s 逾時 FAULT → 警報(其他三軸上鎖)→ 修好復歸、
第 2 軸上極限不動作 → 其他三軸到位 2 s 後**傾斜保護**、上升途中超載 18 t → 警報(復歸後只能下降卸載)、荷重訊號斷線(待機中也警報、斷線中不可復歸)、
上升途中急停(伺服被 STO 斷電但依序上鎖)。其他:停電再復電(warm,RETAIN 上升次數保留)、夜間待機 2.5 h 自動給油、給油管路堵塞 2.5 h 後保養燈(不停機)、
保養燈亮時仍可操作、清除後復歸。
逐週期不變式:各軸上下互斥、四軸方向一致、運轉時煞車已放開且鎖銷已解除、放煞車前鎖銷已解除、到極限後不再往同方向運轉(防超行程)、
急停 / 光柵 / 警報時沒有任何軸運轉、超載時不上升、荷重訊號異常時沒有任何軸運轉。

## 單元測試 `tests/test_e12.py`(36 項)
| 類別 | 測試 | 結果 |
|---|---|---|
| Files | 9 個範例檔都在、標明自行撰寫;規模:52 個 I/O(28 IN / 24 OUT)、52 個 AT、兩個列舉、FB 9 個狀態、> 350 行 | ✔ |
| Workspace | 計畫 TYPE → FB → PROGRAM、Profile siemens-s7-1200;三個 POU 全部驗證(FB 14 步 9/9、整合 38 步 14/14);合併 = `lift4.st`(`merge()` 也相同);FB 介面不含內部變數、FB 沒有 AT;`unit_test()` 直接執行;CLI `workspace` 輸出與摘要 | ✔ |
| Check | IEC 0 個問題;S7-1200(含機架)只有 4 個 `dialect:`(列舉 ×2、實例陣列、AT 位址);U11 / U12 / U13 變異;`Fault` 與列舉成員 `FAULT` 同名的警告(撰寫時抓到、已改名 `Faulted`) | ✔ |
| Scenario | 38 步 PASS、覆蓋率標籤逐一比對;21 條規則都有觸發(給油壓力 2 次);8 條不變式、四軸都寫到、沒有違反;快轉 > 99%、長時程步驟 90,000 週期;**長時程前段逐週期 = 快轉**;**給油間隔縮短版(2 min)逐週期 = 快轉**;荷重工程值 / 斷線;warm 重啟 RETAIN | ✔ |
| Mutations | **11 種故意寫錯的程式全部被抓到**(放煞車不等鎖銷、沒有傾斜保護、超載仍可上升、急停不觸發警報、光柵遮斷不停機、FB 沒有看門狗、荷重斷線沒偵測、上升次數沒有斷電保持、給油壓力沒有檢查、行程中停止鈕無效、到極限不停),每個都在預期的步驟或不變式失敗;拿掉軸故障步驟 → 13/14、CLI `--require-coverage` exit 1 | ✔ |
| Rack | 組態 0 問題、DI 30 / DQ 26 / AI 6、5 V 350 / 1600 mA、插槽 2 / 3 / 4 位址;點位表 0 問題、綁定 52 個通道(抽查 4 個);量程由機架取得(CLI `--rack` PASS、沒有 `--rack` 明確報錯);TIA 標籤表 52 列、類比註解;BOOL 位址清空 → 51 點依機架配置、位址不重複、沒有 `%M`、配置結果再交叉檢查 0 問題;`hw sheet` | ✔ |
| AssumptionsAndExport | 6 項假設;PLCopen TC6 XSD;SCL(`FB_Axis`、`Lift4_FB` + `Lift4_DB` + OB、多重背景陣列、`TON_TIME`、列舉註解、51 個 BOOL PLC 變數);ST;L5X(陣列下界須為 0)/ GX Works3 / Sysmac(自訂 FB 尚未支援)明確拒絕 | ✔ |
| WebApi | `/api/workspace/verify`(FB 單元情境 14 步 9/9、介面)、`/api/test`(量程由機架)、`/api/check` 0 個 `hw:` / `safety:`、`/api/hw/rack` 綁定 52 | ✔ |
| CiExamples | `scenario_pairs()` 含 `examples/multiaxis/lift4.scenario.json`;`ws_parts()` = types / fb_axis / main | ✔ |

## UI 走查 `tests/ui_e12a.js`(16 項,CI 已加入)
| 編號 | 測試 | 結果 |
|---|---|---|
| 01–02 | 載入 `lift4.st`(361 行、四軸實例陣列);S7-1200 檢查 0 錯誤、0 個 `safety:`、只有 4 個方言提示 | ✔ |
| 03–04 | 上傳點位表、貼上機架組態 JSON:徽章「已綁定 52 / 62」綠色;機架圖 CPU + 插槽 2 / 3 / 4 | ✔ |
| 05–09 | 載入情境:回授規則 21 條;38/38 PASS(298 項檢查);長時程 5 h、快轉、0.6 s 完成;狀態列「✔ 情境 PASS 38/38 · CASE 100%」;覆蓋率卡片 14/14 | ✔ |
| 10–12 | 「模擬」頁批次 110 週期(掃描 100 ms)套用 21 條規則;最後一週期四軸上極限亮、輸出全 OFF;釘選 14 個訊號(「釘選」檢視);游標停在第 46 週期(上升途中)→ 插槽 3 DQ 16 點全亮、鎖銷 / 伺服 / 煞車回授燈亮 | ✔ |
| 13–15 | 現場假設 6 項;匯出卡片 PLCopen / SCL / ST 可匯出、L5X / GX / Sysmac 不支援並說明;沒有頁面錯誤 | ✔ |

截圖:
- `docs/screenshots/e12a/01_test_coverage.png`:「測試」頁 21 條設備回授規則、38/38 PASS、長時程快轉、CASE 覆蓋率 14/14(FB_Axis 9 個狀態合併四個實例)
- `docs/screenshots/e12a/02_rack_replay.png`:「模擬」頁機架(CPU 1214C + SM 1221 / 1222 / 1231)回放上升途中的燈號 + 釘選的交握波形(第 3 軸晚 0.5 s 到位)

## 撰寫範例時的發現
- **列舉成員與變數同名**:FB 輸出原名 `Fault`,與 `E_AxisState#FAULT` 不分大小寫同名 → 檢查器警告「variable Fault hides enumeration value」;改名 `Faulted`。
  這正是 LLM 產生多 POU 程式時容易出現的寫法,檢查器能抓到(加入回歸測試)。
- **情境的按鈕狀態會延續**:拿掉兩個步驟後,前一步按住的「下降鈕」沒有放開,後面的下降步驟沒有上升緣而失敗 —— 情境撰寫要注意按鈕要放開再按(變異測試裡補上放開)。
- **工作區片段檔不能單獨檢查**:`main.st` 用到 `fb_axis.st` 的 FB_Axis,單獨檢查會報「not a function block instance」。三個遞迴掃描 `examples/` 的稽核測試
  (E3a 新訊息、E3b 方言提示、E10 假設)與 `tools/ci_examples.py` 改為略過工作區片段、檢查合併後的 `lift4.st`。
- **其他廠牌**:L5X 要求陣列下界 0(`ARRAY[1..4] OF FB_Axis` 拒絕)、GX Works3 / Sysmac 尚未支援自訂 FB —— 皆為已知限制、訊息明確;目標機型 S7-1200 的 SCL 可匯出。

## 回歸
| 項目 | 結果 |
|---|---|
| 單元測試(全部,matiec 已建置) | 1433 項通過(本次新增 36 項;另更新 `test_a3_ci`、`test_e3a`、`test_e3b`、`test_e10` 的範例稽核) |
| `tools/ci_examples.py` | 29 支範例、12 個情境、2 個多 POU 工作區、3 個機架組態;失敗 0 |
| 題庫 `plc-st bench` | 30/30 |
| `tools/build_samples.py --check` | 一致 |
| UI | `tests/ui_e12a.js` 16/16(本次沒有修改 UI 程式碼;其餘 UI E2E 由 CI 執行) |

## 未完成 / 下一步(E12b)
- Web UI 完整走查:「產生」頁多 POU 工作區載入多軸範例(目前「載入範例」只有儲槽轉送站;需把 `examples/multiaxis/` 加進 `tools/build_samples.py` 與範例選單)、
  逐一驗證三個 POU 的分頁狀態與覆蓋率、長時程互動、匯出 SCL 預覽。
- 使用手冊新章節「大型多軸範例」(從 POU 分頁 → 情境 / 回授 / 覆蓋率 → 機架 → 匯出,附截圖);README 對應段落。
- 有 LLM 金鑰時:以 `lift4_ws.json` 的需求版(FB 與主程式改為 requirement)實測 LLM 逐一產生(本次環境沒有任何 LLM 金鑰,未執行;不以 mock 代替)。
