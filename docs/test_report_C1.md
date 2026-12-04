# 測試報告 C1:實務工控題庫架構 + 前 10 題

日期:2026-12-04

## 內容
- **題庫格式** `tests/benchmark/tasks/NN_slug/`:`task.json`(題號、標題、標籤、匯出清單)、`requirement.md`(需求文字)、
  `points.csv`(點位表)、`scenario.json`(情境 + 逐週期互鎖/安全條件)、`reference.st`(參考解)。
- **`plc_st/benchmark.py`**:`load_tasks`、`Task.prompt()`(需求 + 點位表,C4 給 LLM 用)、`points_mismatch`(名稱/型別/區段/位址/CONSTANT/RETAIN)、
  `validate_source`(點位表 → check → 情境 → 匯出;PLCopen 須過 TC6 XSD 且 ≥3 種格式成功)。CLI `python -m plc_st bench [--tasks] [--no-xsd] [-v]`,CI 新增此步驟。
- **情境擴充**(`plc_st/scenario.py`):
  - `invariants`:ST 布林運算式,頂層(全程)或步驟內(僅該步驟),**每個掃描週期**結束後求值;違反時回報第幾週期,每步每條只記第一次。
    運算式語法錯誤、非 BOOL、未知變數皆明確報錯。
  - `observe`:步驟期間變數必須出現過所列的每個值,用於閃爍/脈波等無法以單一時間點判定的行為。
- **前 10 題**(全部 5/5 廠牌匯出成功):

| 題號 | 題目 | 不變式重點 |
|---|---|---|
| BM-01 | 馬達啟停自保持 + 過載跳脫與復歸 | 停止/過載/故障時不得運轉 |
| BM-02 | 正逆轉互鎖 + 換向停頓 2 s | 正逆轉不同時、停止優先 |
| BM-03 | 星-三角降壓啟動 | Y/Δ 不同時、Δ 需主接觸器 |
| BM-04 | 交通號誌 + 夜間閃黃 | 兩向不同時綠/黃、每向一盞燈(observe 閃黃) |
| BM-05 | 水塔液位回差 + 高低警報 + 感測器故障 | >80% 不抽水、故障/高警報停泵 |
| BM-06 | 輸送帶金屬件分揀(FIFO 8 筆) | 停機推桿不動作 |
| BM-07 | 停車場計數(CONSTANT 容量、RETAIN、暖重啟) | 0 ≤ 車數 ≤ 容量、滿位不開柵欄 |
| BM-08 | 警報確認與閃爍 | 蜂鳴器=未確認、已確認恆亮(observe 閃爍) |
| BM-09 | 手動/自動切換 + 最短運轉 3 s | 模式燈恰一、故障停泵 |
| BM-10 | 緊急停止、安全門與復歸(上升緣) | 急停/開門/未復歸不得運轉 |

- 時序檢查點取在理想時序的各步驟中段,容許每個計時步驟多 1 個掃描週期(常見的計時器重新觸發寫法),避免日後 LLM 解答因合理實作差異被誤判。
- **既有缺陷修正**:點位表註解含半形逗號且未加引號時,`parse_tags` 拋出 `AttributeError` 崩潰 → 改為 `STError: too many columns; quote fields that contain commas`;
  `preview_tags`(UI 點位表預覽)原本靜默丟棄多出的欄位 → 該列標示錯誤。
- **UI**:情境頁步驟結果顯示「✘ ⚠ 名稱 違反 @第 n 週期」(滑鼠提示為運算式)、observe 顯示「未出現 X(出現過 …)」、
  含步驟不變式/observe 的步驟顯示 🛡、表格模式顯示「🛡 全域不變式 N 條」;輸出區與 CLI `test` 的失敗訊息含週期數;`/api/test` failures 附 `cycle`。

## 測試結果
| 項目 | 結果 |
|---|---|
| 全部單元測試(Python 3.11,含 lxml) | **674 項通過**(1 項 skip 同前) |
| `tests/test_c1.py` | 20 項通過:10 題參考解、7 個變異解(停止非優先、拿掉互鎖、Y/Δ 重疊、未宣告 RETAIN、復歸用準位非上升緣、警報燈不閃、點位型別錯)全部被抓出、不變式/observe/點位表/CLI |
| `python -m plc_st bench` | 10/10 PASS,每題 5/5 匯出(PLCopen TC6 XSD 通過) |
| `tests/ui_c1.js` | 11/11 PASS |
| 回歸 UI E2E | `ui_e2e.js` 130/130、`ui_a2b.js` 11/11、`ui_m40.js` 19/19 |
| `tools/ci_examples.py` | 23 支範例、3 個情境;失敗 0 |

## 截圖(`docs/screenshots/c1/`)
- `01_bm02_pass.png`:BM-02 參考解情境全部通過,顯示全域不變式 2 條
- `02_bm02_interlock_violation.png`:拿掉互鎖的錯誤解 →「⚠ 正逆轉互鎖 違反 @第 9 週期」
- `03_bm08_observe_fail.png`:警報燈恆亮不閃 → `lamp(observe) 未出現 FALSE`
- `04_bm08_pass.png`:BM-08 參考解通過

## 限制
- 題庫參考解只在虛擬 PLC 上驗證;各廠牌實機行為(計時器重新觸發的週期差、TOF 上電狀態)**待實機**。
- 尚未併入 `eval`(C4)。
