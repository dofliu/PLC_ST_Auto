# 測試報告 A3:GitHub Actions CI + README 目前狀態(2026-12-01)

## 內容
- `.github/workflows/ci.yml`(push main / PR / 手動):
  - `unit`(Python 3.10、3.12):安裝 lxml → `python -m unittest discover -s tests` → `python tools/ci_examples.py` → `python tools/stdlib_probe.py --summary`
  - `ui-e2e`:Node 20 + Playwright Chromium,啟動 `plc_st serve` 後跑 `tests/ui_a2a.js`、`tests/ui_a2b.js`,截圖上傳為 artifact
- `tools/ci_examples.py`:examples/ 每支 .st 靜態檢查(無 error)+ PLCopen 匯出並以 TC6 v2.01 XSD 驗證,並執行所有 `*scenario.json` 情境;`--no-xsd` 可在無 lxml 時使用
- README 加 CI 徽章,「目前狀態」改為實際狀態(原寫 597 測試、覆蓋率 87%)

## 本機結果
| 項目 | 結果 |
|---|---|
| 單元測試 Python 3.11(lxml 6.x) | 634 項 OK |
| 單元測試 Python 3.10(uv venv + lxml) | 634 項 OK |
| `tools/ci_examples.py`(3.10 / 3.11) | 23 範例 + 3 情境,失敗 0 |
| `tests/test_a3_ci.py` | 6 項 OK |
| `ui_a2a.js` / `ui_a2b.js`(CI 同款步驟) | 11/11、11/11 PASS |

## 備註
- 先前雲端環境沒有 lxml,`tests/test_plcopen_schema.py` 等 XSD 測試實際是被略過;CI 會安裝 lxml 讓它們真的執行。
- 本項目無介面變動,不另存截圖。
- GitHub Actions 實際執行結果見 PR 頁面;若帳號額度不足無法啟動,以上本機結果即為自我審查依據。
