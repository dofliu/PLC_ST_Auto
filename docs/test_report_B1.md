# 測試報告 B1(+ B2 框架):matiec 參考實作建置與交叉驗證執行器

日期:2026-12-02

## 內容
- B1:在雲端成功建置 matiec(`tools/build_matiec.sh`,固定 commit `dd35fae`;約 30 秒)。未使用 rusty。
- B2:`tests/differential/runner.py`(案例 → matiec C 程式 → gcc → 逐週期比對)、第一批 13 支程式 `tests/differential/cases_basic.py`、
  `tests/test_differential.py`;CI 新增 `differential` job(apt 安裝 bison/flex,快取 matiec)。
- 交叉驗證抓到 2 個虛擬 PLC 缺陷並修正(B-F1 標準 FB 未知參數靜默接受、B-F2 CTUD 同時上升緣),5 項已知差異記錄於 `docs/differential_report.md`。

## 測試結果
| 項目 | 結果 |
|---|---|
| 全部單元測試(Python 3.11,含 lxml) | 643 項通過(0 skipped) |
| `tests.test_differential` | 9 項通過(含 13 支程式逐週期比對,約 10 秒) |
| 修正前(還原 `plc_st/interpreter.py`)跑新測試 | 5 項失敗(B-F1 × 3、B-F2 × 2)→ 證明回歸測試有效 |
| `tools/ci_examples.py` | 23 支範例 check + TC6 XSD、3 個情境;失敗 0 |

無介面變動,不需 UI E2E / 截圖。
