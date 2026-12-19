# 測試報告:使用者實測回報修正(ISS-20261219)

> 2026-12-19 · 使用者以本機真實評測(`docs/eval_report_20261219_user.md`)分析 `gpt-5.4-mini` 題庫「PLCopen 未通過」的 6 題原始輸出後回報。
> 屬於「發現的既有缺陷」。另把使用者撰寫並實測的多軸工作區 `lift4_llm.json` 收進 repo。

| 項目 | 內容 |
|---|---|
| 現象 | BM-02、BM-03、BM-07、BM-09、BM-24、BM-28 的輸出是 `(* ASSUMPTIONS … *)` → VAR 區 → 本體 → `END_PROGRAM`,**沒有 `PROGRAM <名稱>`**(BM-28 只在註解裡出現 program 一字);`parse()` 通過、`check()` 0 error,修正迴圈沒有回饋,最後匯出 PLCopen 才報「找不到 PROGRAM ... END_PROGRAM」 |
| 原因 | 解析器允許沒有 PROGRAM 標頭的片段(只有 VAR + 敘述,虛擬 PLC 模擬用的便利寫法),但同時出現 `END_PROGRAM` 時沒有檢查;反過來有 `PROGRAM` 標頭沒有 `END_PROGRAM` 也接受。產生流程的 `_missing_program` 遇到片段直接交給 check |
| 修正 | **解析器**:有 `END_PROGRAM` 沒有 `PROGRAM <名稱>` → `line N: END_PROGRAM without a PROGRAM header; the program must start with 'PROGRAM <name>' before its first VAR block …`;有標頭沒有 `END_PROGRAM` → `line N: PROGRAM X has no END_PROGRAM (the answer may be truncated) …`。兩者都是語法錯誤 → check、Web UI 問題清單與 LLM 修正迴圈都看得到。**產生流程**:回答完全沒有 PROGRAM(片段)→ error「the answer has no PROGRAM <name> ... END_PROGRAM wrapper …」回饋修正(片段仍可在虛擬 PLC 模擬,但無法匯出)。多 POU 工作區的 PROGRAM 分頁原本就檢查 POU 標頭,不受影響 |
| 影響 | 題庫評測中這類輸出現在歸類為 check error,且會先經過修正迴圈;不是匯出器缺陷 |

## 測試
| 項目 | 結果 |
|---|---|
| `tests/test_iss1219.py` 8 項 | ✔ 回報寫法(註解含 program 一字)→ 1 個 error、行號 = END_PROGRAM 那行、iec / S7-1200 / Rockwell 都報;有標頭沒有 END_PROGRAM → error 在標頭行;完整程式 0 error 可匯出、片段 0 error 且虛擬 PLC 照常模擬;BM-02 參考解拿掉 PROGRAM 行 → 題庫驗證 check 就失敗、原參考解通過;修正迴圈:漏標頭 → 第 1 輪 prompt 帶錯誤 → 補上後通過且可匯出;片段回答 → 回饋 error;工作區 PROGRAM 分頁 → 既有標頭檢查回饋修正;`lift4_llm.json` 載入、TYPE → FB → PROGRAM 順序、需求文字重點、以範例程式當腳本回覆時合併結果 = `lift4.st` |
| `tests/test_e8a.py` | 原本「沒有 PROGRAM 的片段回答不回饋」改為回饋 error(其餘不變) |
| 誤報稽核 | repo 內 106 支 `.st`(範例、題庫參考解、探測程式、文件)+ 203 段既有真實 LLM 輸出(`docs/**/*.json`),新規則 **0 次命中** |
| 題庫 / 範例 | `plc-st bench` 30/30;`tools/ci_examples.py` 29 支範例、12 情境、2 工作區、3 機架組態,0 失敗 |
| 全部單元測試 | **1511 項通過**(matiec 已建置,0 略過) |

## 後續
- 有 API 金鑰的排程重跑 `plc-st eval --provider openai --model gpt-5.4-mini --suite bench`,確認這 6 題經修正迴圈補上標頭後的結果。
- `plc-st workspace examples/multiaxis/lift4_llm.json --provider claude --model claude-sonnet-5-5` 可由排程重現使用者的多軸 LLM 實測。
