# 測試報告 B3:交叉驗證擴充到 47 支程式

日期:2026-12-03

## 內容
- 新增 `tests/differential/cases_more.py` 34 支程式(字串 4、陣列 4、STRUCT 3、自訂 FUNCTION/FB 4、TIME 運算與計時器 5、
  控制結構 3、溢位與型別轉換 6、雙穩態/邏輯/邊緣/號誌/計數 5),與 B2 第一批合計 **47 支**。
- `runner.py`:修正基本型別陣列元素與 STRUCT 欄位的 matiec C 存取式(需 `.value`)。
- 結果:40 支完全一致;7 支含已判定的差異(KD1、KD2、KD3、KD6、KD7、KD9、matiec 缺陷 M-D1),以 `expect_diff` 鎖定。
- 交叉驗證抓到 3 個虛擬 PLC 缺陷並修正:
  - **B-F3** SR / RS 只接受 CODESYS 參數名,IEC 標準 `SR(S1, R)`、`RS(S, R1)` 執行期被拒絕 → 兩套名稱都接受。
  - **B-F4** TON 的 Q 成立後在執行中調大 PT,Q 掉回 FALSE → Q 鎖住到 IN 變 FALSE(同 matiec / CODESYS)。
  - **B-F5** REAL 以雙精度儲存 → 改為 IEEE 單精度(LREAL 不變);REAL 與字面值比較以單精度比較,`r = 0.1` 仍為 TRUE。
- 詳細判定見 `docs/differential_report.md`。

## 測試結果
| 項目 | 結果 |
|---|---|
| 全部單元測試(Python 3.11,含 lxml、matiec) | 654 項通過 |
| `tests.test_differential`(47 支逐週期比對) | 通過,約 25 秒 |
| `tests.test_b3`(11 項回歸) | 通過;還原修正前 `plc_st/interpreter.py` 時 8 項失敗 → 證明回歸測試有效 |
| `tools/ci_examples.py` | 23 支範例 check + TC6 XSD、3 個情境;失敗 0 |
| `tools/stdlib_probe.py` | 112/112 OK(REAL 32 位元精度項目仍通過) |

## 行為變更注意
- REAL 變數現在是單精度:`r := 0.1` 後讀值為 0.10000000149011612;情境測試比較 REAL 本來就有 1e-6 相對容差,不受影響。
- `tests/test_m37_review.py::test_unshared_real_unchanged` 期望值改為與共用位址 REAL 相同的單精度值。

無介面變動,不需 UI E2E / 截圖。

## 待實機
KD6(`DINT_TO_TIME` 單位)、KD9(INT 中間值是否回繞)、KD1–KD3(計數器界限、F_TRIG 首次掃描、.5 捨入)。
