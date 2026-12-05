# 測試報告 C2:實務工控題庫第 11–20 題

日期:2026-12-05

## 內容
| 題號 | 題目 | 逐週期不變式重點 | 變異測試(錯誤解必須被抓到) |
|---|---|---|---|
| BM-11 | 雙料批次配料(秤重) | A/B 閥不同時、排料不加料、停止全關、A/B 不超量 | 啟動用準位非上升緣 → 放開停止後自行啟動 |
| BM-12 | 混合槽加熱攪拌(多批次) | 進排液不同時、高液位不進液、加熱器須浸液、加熱須攪拌 | 加熱器未檢查低液位 |
| BM-13 | 三層樓電梯(呼叫登記、順向停靠) | 上下行不同時、門開不運行、3 樓不上行、1 樓不下行 | 上行未在 3 樓停止 |
| BM-14 | 加熱爐溫控(回差 + 超溫栓鎖) | 未致能/超溫不加熱、上限回差、絕對上限 | 超溫未栓鎖 |
| BM-15 | 流量 PI(無擾切換 + 抗積分飽和) | 輸出 0–100、上下限旗標、手動時輸出=手動值;步驟不變式「1 秒內離開飽和」 | 拿掉抗積分飽和 |
| BM-16 | SFC 風格步進:氣壓缸 A+ B+ B- A- | B 伸出時 A 必須動作、步驟範圍 | A 縮回時 B 仍伸出 |
| BM-17 | 自動洗車機(五段計時 + 中止) | 吹乾/泡沫與清水不同時、無車刷子不轉、急停全關 | 車輛離開不中止 |
| BM-18 | 自動門(保持計時 + 防夾 + 上鎖) | 開關門不同時、有人不關門、極限不再動作 | 關門中有人只停不反向 |
| BM-19 | 雙空壓機 Lead/Lag 輪替 + 故障切換 | 故障機不運轉、未致能/高壓全停、主機編號 | 主機不輪替 |
| BM-20 | 包裝裝箱計數(TP 推箱 + RETAIN) | 輸送帶與推桿不同時、件數 0–6、滿箱/無空箱不輸送 | 遮光期間每週期計數 |

- 時序檢查點同 C1:取在理想時序中段、容許計時步驟多 1 個掃描週期;REAL(BM-15)以步驟不變式檢查範圍,避免不同但正確的 PI 寫法被誤判。
- **交叉驗證**:新增 `tests/differential/cases_bench.py`,把 BM-01–BM-20 參考解 + 情境輸入時序轉成 matiec 逐週期比對案例(2,150 週期)→ **20/20 一致**;交叉驗證總數 47 → 67 支。
- **發現的既有缺陷(可攜性)**:變數名 `step`(SFC 關鍵字)、`integral`(OpenPLC/matiec 標準庫 INTEGRAL FB)虛擬 PLC 接受但 matiec 編譯失敗,
  檢查器原本沒有警告 → `plc_st/dialect.py` 新增 IEC 關鍵字(STEP/TRANSITION/ACTION/EN/ENO…)與 IEC 第 1 版附錄 FB(INTEGRAL/DERIVATIVE/PID/RAMP/HYSTERESIS)可攜性警告;
  題庫 `step`→`seq_step`、`integral`→`i_term`、`dt`→`ts`(原有警告但參考解漏改)、`floor`→`cur_floor`(與 FLOOR 函式同名)。詳見 `docs/differential_report.md` C-P1–C-P3。
- `tests/test_inout.py` 原本的「無錯誤」過濾條件寫錯(`getattr(d, "level", ...)` 恆為 error,實際把警告也算進去),改為 `severity == "error"`。
- CI:`ui-e2e` job 加入 `tests/ui_c2.js`;`differential` job 自動包含題庫案例;`bench` 步驟自動涵蓋 20 題。

## 測試結果
| 項目 | 結果 |
|---|---|
| 全部單元測試(Python 3.11,含 lxml、matiec) | **689 項通過**(C1 為 674) |
| `tests/test_c2.py` | 15 項:20 題清單、10 題參考解(≥2 條不變式、5/5 匯出)、可攜性警告 3 項、10 個變異解全部被抓出 |
| `python -m plc_st bench` | **20/20 PASS**,每題 5/5 匯出(PLCopen TC6 XSD 通過) |
| `tests/test_differential.py`(matiec) | 67 支:60 一致、7 支已知差異(同 B3) |
| `tests/ui_c2.js` | 9/9 PASS |
| 回歸 UI E2E | `ui_c1.js` 11/11、`ui_e2e.js` 130/130 |
| `tools/ci_examples.py` | 23 支範例、3 個情境;失敗 0 |

## 截圖(`docs/screenshots/c2/`)
- `01_bm13_elevator_pass.png`:BM-13 電梯參考解情境全部通過(全域不變式 4 條)
- `02_bm18_no_reverse_fail.png`:防夾不反向的錯誤解 →「關門中有人 → 反向開門」失敗
- `03_bm15_windup_fail.png`:拿掉抗積分飽和 →「⚠ 已離開 100% 違反 @第 122 週期」
- `04_keyword_warning.png`:靜態檢查對 `step`、`integral` 發出可攜性警告

## 限制
- 參考解只在虛擬 PLC 與 matiec 上驗證;各廠牌實機行為(計時器重新觸發的週期差、RETAIN 行為)**待實機**。
- `step` 在 CODESYS/TIA 是否被拒絕未實機確認(警告措辭為「matiec 拒絕、其他編譯器可能拒絕」)。
