# 測試報告:F1a 實機驗證清單補齊階段 E / H 系列 + 驗證包加入多軸範例

> 2026-12-18 · v1.0 階段 F1(拆兩次:**F1a = 本次**實機驗證清單與驗證包;F1b = 使用手冊逐節稽核、README 功能表與截圖更新)。
> 本次是文件與工具,沒有改 Web UI 或匯出器的行為;清單上新寫的每個「預期值」都由測試實際執行匯出器 / 虛擬 PLC 比對。
> 所有項目仍是**待實機**(本工具沒有在任何實體 PLC 上驗證過)。
> 排程開始前先依使用者 2026-12-17 指示檢查 LLM 金鑰:`ANTHROPIC_API_KEY`、`GEMINI_API_KEY`、`OPENAI_API_KEY` **都沒有設定**
> (連續第 10 天),U8 Claude 44 題與 OpenAI / Gemini 新 prompt 對照仍無法執行(不以 mock 代替)。

## 範圍
| 項目 | 內容 |
|---|---|
| 實機驗證清單 | `docs/hardware_validation_checklist.md` 54 → **58 項**:**HV-S13**(P1,E12 / E8)多軸綜合範例 —— 多 POU 合併的 SCL(多重背景陣列、列舉常數、RETAIN)+ 位址依機架的 PLC 變數表 + **不必接回授的 PLCSIM 冒煙測試**(上電警報 → 警報保持 → 復歸 → 上升 → 四軸解除鎖銷 → 2 s 沒有鎖銷回授逾時 → 警報 → 復歸,4 行「虛擬 PLC」預期值由既有 `tests/test_d3.py` 實際執行比對);**HV-S14**(P2,E10)TIA 匯入後現場假設 `(* ASSUMPTIONS … *)` 區塊與中文註解是否保留;**HV-R12**(P3,E10)Studio 5000 MainRoutine 同上;**HV-S15**(P3,E11 H3)機架視圖燈號與實機對照(通道燈、CPU STOP 時的輸出與替代值、強制時的 MAINT、組態不符的 ERROR / DIAG) |
| 1.1 節 | **不需要實機驗證的功能**:工控安全檢查(E1)、列舉 / 實例陣列的虛擬 PLC 執行(E2a / E3a)、**CASE 覆蓋率(E4)**、平台規則 prompt(E5)、**長時程快轉(E6)**、**設備回授(E7)**、多 POU 工作區(E8)、波形釘選 / RAG(E9)、假設檢核卡(E10)、機架示意圖(E11 H0 / H3)、情境與不變式 —— 每項寫明為什麼不需要實機、與哪個 HV 項目相關;需要實機的 H 系列(H1 / H2 / H4 / H5)指向 HV-S11、HV-S12 |
| 其他清單修改 | 第 0 節:驗證包也執行 `plc-st test`、`multiaxis/` 資料夾、S7-1200 建議順序加 1e HV-S13 / 1f HV-S14 / 8 HV-S15;第 2 節共同步驟加「中文註解的編碼」(匯出檔 UTF-8 沒有 BOM,亂碼時改存有 BOM 再匯入並記在 HV-S14);HV-S11 來源補 E11 H2;第 9 節加 HV-S13 / S14 / R12 / S15 的後續修正對照 |
| 驗證包 | `tools/hw_pack.py`:**執行清單中的 `plc-st test`**(同一支程式在虛擬 PLC 上的情境結果 `hv_s2_test.txt`、`hv_s9_test.txt`、`hv_s10_test.txt`、`hv_s13_test.txt`,情境不通過 → exit 1;同一項目第二個 test 指令加程式檔名,不互相覆蓋)、**`multiaxis/`**(`examples/multiaxis/` 9 個檔案)、`index.md`「多軸綜合範例(E12:HV-S13)」段落(機架摘要);122 → **141 列 / 149 個檔案**,0 失敗 |
| 手冊 / README | 手冊 9.1(58 項、S7-1200 順序、1.1 節、驗證包附情境結果)、9.4(假設註解匯入後是否保留待實機 HV-S14 / HV-R12)、15.4(上實機 = HV-S13 與冒煙測試);README 實機驗證段落與「尚未完成」 |
| 測試 | `tests/test_f1a.py` 18 項、`tests/ui_f1a.js` 12 項(CI 已加入) |

## 單元測試 `tests/test_f1a.py`(18 項)
| 類別 | 測試 | 結果 |
|---|---|---|
| ChecklistItems | 4 個新項目的優先順序與來源(`E12 / E8`、`E10`、`E11 H3`)、總覽 58 列、S7-1200 建議順序表列出 S13 / S14 / S15;手冊與 README 的「58 項」;**todo.md「下一步」中每個階段 E / H 的「待實機」**(E3b、E11 H1 / H2 / H3b / H4 / H5)與 F1 指定的 E10、E12 在總覽來源欄都有對應;1.1 節每一列(E1、E4、E5、E6、E7、E8、E9、E10)與「實機相關」欄的 HV 編號都存在(含「S10、R10…」縮寫);清單內所有錨點連結對得到標題(GitHub 錨點規則) | ✔ |
| HvS13MultiAxis | SCL 匯出:清單寫的區塊名稱、`ax : ARRAY[1..4] OF "FB_Axis"`、`FaultAt` / `State : INT`、`TON_TIME`、CASE 標籤 `0 (*E_AxisState#LOCKED*):`、`VAR RETAIN nLifts / nLube : UDINT`、`LUBE_INTERVAL : TIME := T#2h`、`R_TRIG`、OB 只有 `"Lift4_DB"();`、BEGIN 後第一段是假設區塊;TIA 變數表 52 列、`AI_Load` %IW128 註解結尾 = 清單上的字串、0 個 `hw:` 警告;`hw check` 組態與交叉檢查都沒有問題;**冒煙測試 a–e 在同一次執行中逐步檢查**(`seq` 90 → 90 → 0 → 10 → 90 → 0、四軸 State 10 → 90 → 0、`alarmAt` / `FaultAt` = 10 且復歸後保留);清單括號裡的列舉名稱 = 數值;參考情境 38 步 / 21 條回授 | ✔ |
| HvS14R12Assumptions | sop_conveyor 6 項假設;SCL `"ConveyorLine_FB"` BEGIN 之後第一段 = 假設區塊、6 項順序與 `assumptions.extract` 相同、整份只出現一次、檔頭只有 `//` 註解;SCL 檔**沒有 BOM**(清單寫的「UTF-8(沒有 BOM)」,將來依 HV-S14 結果加 BOM 時這裡要一起改);L5X 宣告 UTF-8、Program `ConveyorLine`、MainRoutine 第 0–1 行 `//`、第 2 行假設標題、第 3–8 行 6 項、第 9 行 `*)`、`tmrStep` 標籤 | ✔ |
| HvS15RackLeds | 液位槽在清單步驟 ① 的輸入下:`Q_Pump` / `Q_Valve` TRUE、`Q_AlarmLamp` FALSE(4 s 後也不警報)、`AQ_ValvePos` 13824;示範機架綁定:CPU DI.1 / DI.2、插槽 2 DI.1 / DI.2、CPU DQ.0 / DQ.1、插槽 3 DQ.0 對應的變數 = 清單寫的 | ✔ |
| HwPackF1a | 驗證包 0 失敗;4 個 `hv_*_test.txt` 為 PASS(多軸 CASE 14/14)、`hv_s13_hw.txt` 交叉檢查沒有問題、新匯出檔非空、`multiaxis/` 與原檔逐字相同、`index.md` 多軸段落與機架摘要;**情境不通過 → 失敗**、同一項目兩個 test 指令 → `hv_x1_test.txt` / `hv_x1_test_fb_array_axes.txt` | ✔ |

## UI 走查 `tests/ui_f1a.js`(12 項,CI 已加入)
| 編號 | 測試 | 結果 |
|---|---|---|
| 01 | 「模擬」頁機架卡片「試用:液位槽範例」→ 示範機架 + 液位槽程式,MAINT 不亮、RUN 黃 | ✔ |
| 02–04 | **HV-S15 ①**:單步後點燈切換 `I_StopOk`、`I_EStopOk`、`I_LevelLow`、`I_PumpFb`,`AI_Level` = 13824,按一下啟動 → 亮的通道燈 = CPU DI .1 / .2、SM 1221 DI .1 / .2、CPU DQ .0 / .1(類比通道有模擬值為綠),SM 1222 DQ .0 不亮;讀值 AI 13824、AQ 13824;暫停中 RUN 黃、ERROR / MAINT 不亮 | ✔ |
| 05–06 | **HV-S15 ③**:執行 → RUN 綠,3.5 s 後輸出燈不變(有接觸器回授,不警報);暫停 → RUN 黃、**輸出燈維持最後的值**(實機 STOP 時改為替代值,是要對照的差異) | ✔ |
| 07 | **HV-S15 ④**:全程 MAINT 不亮(示意) | ✔ |
| 08–10 | **HV-S13 / HV-S14**:多軸範例匯出卡片 PLCopen / SCL / ST 可匯出;SCL 預覽有 FB_Axis、Lift4_FB(多重背景陣列、VAR RETAIN)、DB、OB;Lift4_FB 的 BEGIN 之後第一段 = 6 項假設區塊,與匯出頁檢核卡 6 項相同 | ✔ |
| 11–12 | 截圖時預覽捲到 Lift4_FB(以文字範圍量位置);沒有 JavaScript 錯誤 | ✔ |

截圖(`docs/screenshots/f1a/`):
- `01_hv_s15_rack_paused.png`:HV-S15 ① 的輸入、執行 3.5 s 後暫停 —— 機架圖上要和實機逐顆對照的燈(RUN/STOP 黃 = 暫停,輸出燈維持)
- `02_hv_s13_s14_scl_preview.png`:多軸範例 SCL 預覽 —— `"Lift4_FB"` 的多重背景陣列 / RETAIN / CONSTANT 與 BEGIN 後的現場假設區塊(HV-S13 編譯、HV-S14 匯入後要看的位置)

## 撰寫時的發現
- **驗證包沒有虛擬 PLC 的對照結果**:HV-S2 / S9 / S10 都寫「時序與虛擬 PLC 情境一致(`plc-st test …` PASS)」,但 `hw_pack.py` 只執行
  export / tags / check / hw,在 TIA 電腦上(通常沒有安裝本工具)看不到虛擬 PLC 的結果 → 驗證包也執行清單中的 `plc-st test`,
  存成 `hv_*_test.txt`,情境不通過時驗證包失敗(清單與範例不同步)。
- **中文註解的編碼沒有人確認過**:每個 SCL 匯出檔都有中文註解(BM-01 就有 8 行),檔案是 UTF-8 沒有 BOM;TIA 讀外部原始檔時的編碼判斷
  沒有經過實機確認 → 第 2 節共同步驟寫明亂碼時的處理(改存有 BOM 再匯入),HV-S14 記錄結果;測試固定「沒有 BOM」的現況,
  將來依實機結果修改匯出器時清單與測試一起改。
- **多軸範例在 PLCSIM 上沒有回授就跑不動**:完整動作需要 20 個回授訊號,在 SIM table 手動依序給不實際 → HV-S13 設計一段不必接回授的冒煙測試,
  剛好走過 FB 實例陣列、列舉、計時器逾時、警報栓鎖與復歸;每一步的預期值由虛擬 PLC 逐步確認。
- 截圖時 SCL 預覽用「行數 × 行高」捲動會因長行換行而偏移,改用文字範圍(Range)量出實際位置。

## 回歸
| 項目 | 結果 |
|---|---|
| 單元測試(Python 3.13,matiec 已建置) | **1469 項全部通過**,0 略過(1451 + `test_f1a` 18);改 todo / roadmap / 手冊 / README 後,讀這些檔案的 10 個測試檔再跑一次 243 項通過 |
| UI E2E(本次相關;沒有修改 Web UI 程式) | `ui_f1a` 12/12 |
| 實機驗證包 `tools/hw_pack.py --zip` | 141 列 / 149 個檔案,0 失敗(4 個 `hv_*_test.txt` 皆 PASS) |
| 題庫 `plc-st bench` | 30/30 |
| 範例 `tools/ci_examples.py` | 29 支範例、12 個情境、2 個多 POU 工作區、3 個機架組態,0 失敗 |
| 產生檔一致性 | `tools/build_samples.py --check`、`tools/build_hw_doc.py --check` 一致 |

## 未完成 / 後續
- **F1b**(下一次):使用手冊逐節稽核階段 E 章節與第 2 節介面總覽、`tests/ui_d2.js` 重新產生第 3–9 節截圖、README「目前狀態」改為功能表。
- LLM 金鑰仍未設定:U8 Claude 44 題、OpenAI / Gemini 新 prompt 對照、E9 RAG 對照、E8b / E12 LLM 工作區實測都待金鑰。
- 清單中所有項目待實機;HV-S13 建議在 HV-S1、HV-S10 通過後做。
