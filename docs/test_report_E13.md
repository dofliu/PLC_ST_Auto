# 測試報告 E13:控制規格資料模型與確定性檢查(2026-12-20)

使用者決定 U21(2026-12-19):需求、點位與功能邏輯由人提供並簽核,在產生 ST 之前加一段結構化的「控制規格」,
規格項目盡量變成確定性檢查。E13 是後端與指令列;E14 規格 → 不變式 / 情境骨架 / prompt,E16 Web UI 規格頁籤。

## 新增內容
| 項目 | 說明 |
|---|---|
| `plc_st/spec.py` | 規格 JSON(`spec_version` 1):單元 `units[]` 的 `io`(或 `tags` CSV)、`setpoints`(單位、回差)、`timeouts`、`sequences`、`interlocks`(ST 布林運算式)、`safety_functions`(責任 `safety_relay` / `safety_plc` / `plc_backup`)、`open_questions`;每個數值的來源 `source`(`user` / `doc` / `tbd`);`signoff`(誰、何時、內容雜湊,規格改變即失效) |
| `plc-st spec check` | 完整度百分比與待補清單:TBD 或沒有來源的數值、設定值沒有單位、回差待確認、BOOL 輸入沒有接點型式 / 沒寫 TRUE 代表什麼、NC 輸入沒有斷線狀態、停止類輸入沒有安全等級、互鎖語法錯誤或引用不存在的點位 / 常數、安全功能沒有責任或引用不存在的點位、未回答的問題、簽核狀態;規格有錯 exit 1,`--strict` 未達 100% 或未簽核也 exit 1;`--json` |
| `plc-st spec sign` / `spec tags` | 寫入簽核;規格 io → 點位表 CSV(含極性欄位,`-o`) |
| `plc-st check --spec [--unit]` | 程式與規格一致(`spec[單元]:`):點位宣告與型別(error)、方向 / 位址(warning)、設定值與逾時常數(不同 → error,`T#10m` = 600 s;沒有宣告 → warning)、**停止類輸入極性**(error,兩種結構:自保持 AND 項、IF 停止分支 / 狀態機回到初始狀態的 OR 項)、`hardwired` 輸出被寫入(error)、`plc_backup` 安全功能的輸入沒有被讀取(warning)、簽核失效(warning) |
| 點位表選用欄位 | `contact`(NO / NC)、`active`、`fail_state`、`safety`(none / backup / hardwired):值不合法時預覽與 `tags` 都報錯(行號);VAR 宣告與 TIA / Logix / GX Works3 / Sysmac / CODESYS 標籤表註解帶 `[NC; TRUE=未按下; 斷線=FALSE; 安全=hardwired]`;**舊點位表輸出完全不變** |
| 範例 | `examples/spec/water_tank.{st,spec.json}`:題庫 BM-05 水塔改寫,加急停 NC(hardwired)、停止鈕 NO、溢流浮球 NC(plc_backup)、供水逾時;完整度 100%、`check --spec` 0 問題 |
| 手冊 | 3 節點位表欄位、**6.4 控制規格檢查(spec)**、2.1 功能索引一列、目錄 |

## 誤報 / 漏報稽核
- **題庫 30 題參考解**:依點位表產生規格(註解寫「常閉」或名稱 `*_ok` → NC,停止類名稱 → NO)→ `check --spec` **0 error**。
- **漏報**:同樣 11 個停止類輸入把接點型式反過來(等於程式極性寫反)→ 抓到 **10 / 11**;BM-28 的 `stop` 是「循環停止」請求
  (`IF stop THEN stop_req := TRUE`,本循環結束才停),不在兩種結構內,刻意不猜。
- 警示燈 `lamp := NOT estop_ok`、閂鎖警報 `ELSIF ack AND estop_ok THEN alarm := FALSE`(AND 項不是停止觸發)不報。

## 測試結果
| 測試 | 結果 |
|---|---|
| `tests/test_e13.py`(新,24 項:模型 / 雜湊 / 簽核、完整度、極性 NC/NO/比較式/自保持/狀態機、常數、hardwired / plc_backup、單元對應、FB 單元、CLI、題庫稽核、點位表極性欄位與各廠牌註解) | 24/24 |
| 全部單元測試(matiec 已建置,0 略過) | **1535/1535** |
| `tests/ui_e13.js`(新,CI 已加入):規格轉出的點位表預覽 0 錯誤、VAR 宣告帶極性註解、contact 寫錯時預覽標示錯誤、無頁面錯誤 | 4/4 |
| 題庫參考解 `plc-st bench` | 30/30 |
| `tools/ci_examples.py` | 29 支範例、12 情境、2 工作區、3 機架,0 失敗 |

## 截圖(`docs/screenshots/e13/`)
- `01_tags_polarity_var.png`:規格轉出的點位表 → VAR 宣告,註解帶接線極性
- `02_tags_polarity_error.png`:contact 寫成 `N/C` → 點位預覽「✘ contact 'N/C' 應為 NO / NC」
- `03_cli_spec_check.png`:`spec check` 草稿完整度 87.5% 與待補清單;`check --spec` 抓到 NC 急停寫反(line 53)

## 同次排程:LLM 金鑰與 gpt-5.4-mini 題庫重跑
`OPENAI_API_KEY`、`GEMINI_API_KEY` 可用(Gemini 先前的 402 已恢復),`ANTHROPIC_API_KEY` 沒有。
gpt-5.4-mini 題庫 7/30(與使用者 12/19 相同),PLCopen 未通過 6 → 0 —— 見 `docs/eval_report_20261220_openai.md`。

## 後續(E14 起)
- 互鎖 → 情境不變式、順序 / 逾時 → 情境骨架、極性與安全責任 → 假設檢核卡、規格 → system prompt(E14)。
- 回差目前只做完整度檢查,不比對程式常數(程式寫法多樣:`SP - HYS`、獨立的 ON / OFF 常數);E14 以情境驗證。
- 點位預覽的「說明」欄還沒顯示極性(E16 規格頁籤一起做)。
