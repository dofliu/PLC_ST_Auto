# 測試報告 E16a:Web UI「規格」頁籤 —— 後端 API + 需求 → 草稿 → 問題 → 完整度 → 簽核(2026-12-23)

E16 拆成兩次:**E16a**(本次)把 E13–E15 的控制規格流程放進 Web UI,從客戶需求一路做到簽核;
**E16b**(下一次)做規格表格直接編輯與「用規格產生」(單一程式 / 依單元建立多 POU 工作區、不變式與情境骨架送「測試」頁、建議機架送「模擬」頁)。

## 新增內容
| 項目 | 說明 |
|---|---|
| `GET /api/spec/examples` | 範例需求(`examples/spec/cooling_loop.req.txt`)與三份範例規格(水塔供水、捲揚馬達正逆轉、星-三角);套件檔 `plc_st/samples/spec_examples.json` 由 `tools/build_samples.py` 產生(`--check` 與測試確認一致) |
| `POST /api/spec/draft` | 需求文字 → AI 規格草稿(E15 `spec_draft.draft`,含來源把關、自動待確認問題、建議機架);回傳規格、雜湊、單元摘要、待確認問題、完整度、改回 TBD 清單、token 用量 |
| `POST /api/spec/refine` | `answers {"Q1": "…"}`(空白回答忽略,至少一題)→ 確定性寫回;`use_llm` 時也請 LLM 依回答更新;回傳寫回清單 `applied` |
| `POST /api/spec/check` | 規格(物件或 JSON 文字)→ 完整度 / 待補清單 / 錯誤數 / 簽核狀態;Web UI 不讀伺服器檔案,`tags` 引用 CSV 的單元回 400 |
| `POST /api/spec/sign` | 簽核人、日期(YYYY-MM-DD,預設今天)→ 加上 `signoff`(雜湊) |
| `POST /api/spec/assets` | 單元的點位表 CSV、prompt 區段、情境骨架(含互鎖不變式)、檔頭、建議機架;給 `code` 時另附程式與規格一致檢查(E16b 使用) |
| `/api/generate`、`/api/workspace/generate` 接受 `spec`(+ `unit`) | 同 CLI `generate --spec`:需求空白時用單元 description、沒給點位表時用規格 io、prompt 加 CONTROL SPECIFICATION、情境加互鎖不變式(沒有情境時用骨架)、程式與規格一致檢查的 error 回饋修正、結果加上檔頭;回傳 `spec: {unit, hash}` |
| 規格雜湊正規化 | `spec_hash` 先把整數值的浮點數(32.0)轉成整數:同一份規格經瀏覽器 JSON 來回(JavaScript 沒有 32.0)雜湊不變,CLI 簽核的檔案在 Web UI 仍顯示「已簽核」 |
| 「規格」頁籤 | 第一個頁籤、<kbd>Alt</kbd>+<kbd>0</kbd>(原 Alt+1~6 不變)、雙頁籤右欄可選;流程列 ①–⑥;卡片:客戶需求 → 控制規格(範例需求、上傳、AI 草稿、範例規格、匯入 / 下載 JSON、清除)、規劃摘要、待確認問題(逐題輸入、Enter 跳下一題、帶入回答再整理、選用 LLM)、完整度(進度條 + 待補清單)、規格內容表格(點位極性 / 設定值 / 逾時 / 順序 / 互鎖 / 安全責任,TBD 琥珀色)+ JSON 編輯、簽核(失效時紅字) |
| 記憶 | 需求文字、規格、尚未送出的回答、簽核人存在瀏覽器;重新整理後還原(以 `/api/spec/check` 重新計算) |
| 手冊 / README | 手冊 6.5 節「Web UI『規格』頁籤」段落 + 截圖、2.1 功能索引;README 功能一覽表 |

## 測試
| 類別 | 結果 |
|---|---|
| `tests/test_e16.py`(新) | **22 項通過**:範例端點與套件檔同步;草稿形狀(雜湊、mock 改回 TBD 3 項、單元計數、問題、未簽核、建議 CPU 1214C);需求空白 400;回答寫回 85 / 30 s、完整度上升、round 2、回答保存在題目;錯誤(沒有回答、題號不存在、answers 不是物件、只有空白回答);簽核 → JSON 來回仍有效 → 改設定值失效(warning)→ refine 移除簽核;簽核人 / 日期驗證、預設今天;整數浮點雜湊相同、CLI 簽核檔 JSON 來回有效;錯誤規格(缺 spec、units 空、JSON 文字錯、tags CSV);JSON 文字輸入;資產(點位表、prompt、不變式 = 情境 invariants、檔頭、範例程式與規格一致 0 error、程式缺點位 → spec error、未知單元 400、scan_ms);`/api/generate` 用 description + 檔頭 + spec 檢查、沒有 spec 時行為不變、規格 prompt 與點位表確實送到 provider、`/api/workspace/generate` 接受 spec |
| 全部單元測試 | **1615 passed / 6 skipped**(matiec 未建置) |
| `tests/ui_e16a.js`(新,已加入 CI) | **22/22 PASS**(見下) |
| 既有 UI E2E 回歸 | `ui_ui8` 22/22、`ui_f1b` 10/10、`ui_e14` 6/6、`ui_e13` 4/4、`ui_e12b` 26/26、`ui_d2` 31/31、`ui_e10` 32/32(輸出到暫存資料夾,repo 截圖不變) |

### ui_e16a.js(mock provider,離線)
1. 「規格」是第一個頁籤、Alt+0 切換;尚無規格時空白提示、下載 / 清除停用、流程停在 ①;Alt+1 仍是「產生」
2. 載入範例需求 → AI 擬出規格草稿:1 個單元、待確認 9 題、改回 TBD 3 項;規劃摘要(功能、I/O 估算含預留 20 %、建議 CPU 1214C + SM 1231 AI4、外部輸入、改回 TBD 清單);完整度 36.1 %、表格 TBD 標示
3. 先答 4 題 → 重新整理 → 需求、草稿與尚未送出的回答都還原 → 答完 9 題 → 帶入回答:寫回 17 項、36.1 % → **100 %**、未回答 0 / 9、表格沒有 TBD、流程到 ⑤
4. 簽核(王工程師 2026-12-23、雜湊)→ JSON 編輯把 LEVEL_HIGH 改 90 → **簽核失效**;重新簽核後再整理 → 先確認、簽核移除
5. 下載 JSON(`TransferPump.spec.json` = 目前規格)
6. 載入範例規格(取消 → 不變;確定 → 水塔供水 9 點、互鎖 3 條、100 %、Q1 已回答);匯入結構錯誤的 JSON → 錯誤提示、規格不變;清除 → 空白狀態、需求保留
7. 需求空白不呼叫 LLM;雙頁籤右欄可選「規格」;手機版(Pixel 7)草稿與問題可用、沒有水平捲動;沒有頁面錯誤

## 截圖(`docs/screenshots/e16a/`)
- `01_draft_questions.png`:AI 草稿的規劃摘要、改回 TBD 清單與待確認問題
- `02_complete_100.png`:回答後完整度 100 %、規格內容表格
- `02b_signed.png`:簽核卡片
- `03_example_tables.png`:範例規格(水塔供水)表格
- `04_mobile_questions.png`:手機版待確認問題

## 限制 / 後續(E16b)
- 規格表格目前唯讀,修改走「JSON 編輯(進階)」;E16b 加表格直接編輯(設定值、極性、責任下拉)。
- 「用規格產生」按鈕、送「測試」頁的不變式 / 情境骨架、送「模擬」頁的建議機架在 E16b(後端 `/api/generate` 的 `spec`、`/api/spec/assets` 已就緒)。
- LLM 的單元拆分不穩定(E15 實測 1–5 個):E16b 評估單元改名 / 合併。
- 本次草稿只用 mock 驗證 UI 流程;真實 LLM 的草稿品質沿用 E15 實測(gpt-5.4-mini / gemini-2.5-flash),Claude 待 `ANTHROPIC_API_KEY`。
