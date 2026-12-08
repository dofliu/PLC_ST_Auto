# 測試報告 D2b:使用者實測 P0 修正(U1 回應截斷、U2 點位表把關、U5 測試環境隔離)

日期:2026-12-08

使用者 2026-12-07 回報的實測問題中,列為 P0(v1.0 前必修)的三項。

## 修正內容
| 編號 | 問題(使用者實測) | 修正 |
|---|---|---|
| **U1** | 24 點位地熱電廠聯鎖(約 212 行 ST)用 Claude 產生,輸出到一半被截斷,只報 `no ST code found in LLM response`,看不出原因;把上限改成 8192 後第 0 輪就通過。原因:`plc_st/llm.py` 的 Claude `max_tokens` 寫死 4096 | **上限**:`DEFAULT_MAX_TOKENS = 8192`(Claude Messages API 必填);所有 provider 都接受 `max_tokens`:OpenAI 官方 API 送 `max_completion_tokens`(gpt-5/o 系列推理模型只接受這個)、自訂 Base URL 的相容服務送 `max_tokens`、Gemini `generationConfig.maxOutputTokens`、Ollama `options.num_predict`。OpenAI/Gemini/Ollama **未指定時不送**,沿用服務端預設:OpenAI 推理模型的上限包含推理 token,硬設 8192 反而可能讓原本正常的 gpt-5-mini 被截斷。<br>**設定入口**:CLI `generate --max-tokens N`、`eval --max-tokens N`(評測報告標頭顯示「輸出上限」)、`/api/generate` 與串流的 `max_tokens`、Web UI 設定頁「最大輸出 tokens」(會記住;API Key 仍不記住)。<br>**截斷偵測**:Claude `stop_reason == "max_tokens"`、OpenAI `finish_reason == "length"`(含 content 為 null)、Gemini `finishReason == "MAX_TOKENS"`(含沒有 parts 的回應)、Ollama `done_reason == "length"` → `LLMTruncated`(`LLMError` 子類別),訊息含原因與目前上限:`LLM response truncated (stop_reason=max_tokens; claude claude-sonnet-5-5, max_tokens=8192) — LLM 回應因達到 max_tokens 上限被截斷,請調高上限(指令列 --max-tokens、Web UI 設定頁「最大輸出 tokens」)或精簡規格`。截斷的回應不送檢查、不進修正輪(半截程式修正只會再被截斷)。評測記為 ERROR(分母仍計入)。<br>**備援**:服務端沒回報原因時,`extract_st` 看到「有 `PROGRAM` 開頭、沒有 `END_PROGRAM`」也提示可能被截斷。<br>**UI**:錯誤區顯示完整原因 + 「調高『最大輸出 tokens』」按鈕(切到設定頁並把游標放在欄位上) |
| **U2** | 點位表 comment 含 `重量(公克,450~550g)` 時,預覽已顯示「✘ 1 處錯誤」,仍可按「產生 ST」,送出後才報錯 | **把關**:`tags.validate_tags()`(與預覽同一套規則:欄位數、重複名稱、非法識別字、方向、位址)在三處攔下且**不呼叫 LLM**:UI「產生 ST」、`/api/generate`(含串流)、CLI `generate --tags`。UI 列出每一處錯誤(行號 + 原因),在點位表輸入框選取第一個錯誤行,並把預覽表捲到錯誤列。<br>**訊息**:多欄錯誤原本只說 `too many columns; quote fields that contain commas (extra: '450~550g)')`。現在推測是哪一欄多了逗號:把相鄰欄位併回後,名稱/方向/型別/位址合理、括號(含全形)平衡者優先,同分優先 comment。訊息附上加好雙引號、可直接複製的整列,例如 `這一列有 6 欄、表頭只有 5 欄:「comment」欄的 '重量(公克,450~550g)' 含半形逗號,請用雙引號包住該欄,例如:weight,INT,IN,0,"重量(公克,450~550g)"`。陣列初值 `[1,2,3]` 會判為 init 欄。<br>**順手**:CLI `generate --tags` 改用 `utf-8-sig` 讀檔(Excel 另存的 CSV 帶 BOM 時,第一欄原本會變成 `﻿name`;`tags` 指令原本就是 utf-8-sig) |
| **U5** | 使用者 Windows 環境(已設 `OPENAI_API_KEY`、已裝 `pypdf`)單元測試失敗:`test_embed.test_errors` 與 PDF 讀取 | **測試隔離**:新增 `tests/_env.py` `no_api_keys()`:在 with 區塊內**移除**(不是設成空字串)`OPENAI_API_KEY`/`GEMINI_API_KEY`/`GOOGLE_API_KEY`/`ANTHROPIC_API_KEY`,離開時還原。用在 `test_embed`(並加 Gemini 缺金鑰)、`test_llm`(原本 `os.environ.pop("ANTHROPIC_API_KEY")` **永久刪除**使用者的環境變數,影響後續測試)、`test_c4`、`test_llm_eval`。<br>**read_pdf**:原本只在 pypdf **拋例外**時改用 stdlib 解析,pypdf 回傳空字串(部分版本或字型編碼抽不出文字)時直接回傳空字串 → 現在空結果也回退;兩者都沒有文字才回傳空字串。<br>**順手**:`test_c4.test_plcopen_xsd_failure_counts` 在未裝 lxml 的環境誤判(評測略過 XSD,mock 不生效)。`main` 上 Python 3.11/3.12 本來就有這 1 項失敗,改為固定 XSD 可用 |

### 無法重現的部分(誠實說明)
- 本機以 pypdf 6.17.0,以及另建 venv 安裝 3.17.4 / 4.3.1 / 5.1.0,讀取測試用 PDF 都拋 `PdfReadError: startxref not found`,所以原本的回退路徑會生效,測試通過。
- 設定全部 4 個金鑰環境變數(假值)跑完整單元測試,修正前也是 787 項全過。
- 使用者 Windows 上的失敗可能與平台或特定 pypdf 版本有關,這次無法重現。修正以防禦方式處理:空結果回退、移除環境變數而非設空字串。
- 另以 `UserEnvironmentSimulation` 模擬最壞情況:4 個金鑰都已設定,且 pypdf 讀所有 PDF 都回傳空字串。在這個環境下重跑 6 個受影響測試,全部通過,使用者的環境變數也原樣保留。
- **請使用者在 Windows 重跑 `python -m unittest discover -s tests` 確認。**

## 測試結果
### 單元測試
```
python -m unittest discover -s tests          (Python 3.13,已裝 pypdf 6.17 + lxml)
Ran 824 tests — OK (skipped=4)                 (D2 時 787 項;新增 tests/test_d2b.py 37 項)
OPENAI_API_KEY=… GEMINI_API_KEY=… ANTHROPIC_API_KEY=… GOOGLE_API_KEY=… python -m unittest discover -s tests
Ran 824 tests — OK (skipped=4)                 (模擬已設金鑰的環境)
python3.11 / python3.12 -m unittest discover -s tests   (未裝 lxml)
Ran 824 tests — OK (skipped=18)                (修正前 main 上 1 項失敗:test_c4 XSD 測試)
python -m plc_st bench → 30 題;通過 30,失敗 0
pyflakes(本次修改的檔案):無新增警告
```
`tests/test_d2b.py`(37 項):
- `MaxTokensPayload`(6):Claude 預設 8192、可改 16000;OpenAI 官方送 `max_completion_tokens`、相容 Base URL 送 `max_tokens`、未指定不送;Gemini/Ollama 欄位;非法值(`abc`、0、負數、`1.5`)拒絕、UI 送來的字串 `"2048"` 接受、空字串 = 預設;`get_provider`/mock 接受。
- `TruncationDetected`(6):四家截斷回應各一個(假 transport),都丟 `LLMTruncated`,訊息含原因、「被截斷」、`--max-tokens`、「最大輸出 tokens」,不再是 `no ST code found`;訊息顯示上限(8192 / service default);正常回應不受影響;Gemini 沒有 parts 的截斷、OpenAI content 為 null 的截斷;修正輪被截斷時明確報錯(呼叫 2 次後停止)。
- `ExtractHint`(3):未結束的 ```st 區塊、沒有圍欄、前有說明文字三種截斷都提示 END_PROGRAM/被截斷;沒有 PROGRAM 的回答維持原訊息;完整程式照常擷取。
- `MaxTokensPlumbing`(8):CLI `generate --max-tokens 12000` 送到 API、截斷時 exit 1 並印出原因與上限;CLI 預設 8192 且成功產生;`/api/generate` 傳遞 `max_tokens`、截斷回 400 `LLMTruncated`;串流最後一個事件為 error 且含上限;`eval` 結果 JSON 與報告標頭顯示輸出上限;CLI `eval --max-tokens` 傳到 provider;評測遇截斷記 ERROR 並保留訊息。
- `TagTableGuard`(8):parse 訊息指出 `field 'comment'` 並附加引號整列;**示範整列確實可解析**;預覽中文訊息;陣列初值判為 init、全形括號、有 address 欄時保留位址;`validate_tags` 列出全部 3 處錯誤、正確表不丟例外;`/api/generate` 點位表錯誤時回 400 且 **LLM 呼叫 0 次**,加上引號後才呼叫;CLI `generate --tags` 錯誤時 exit 1、HTTP 呼叫 0 次;帶 BOM 的 CSV 正常。
- `PdfFallback`(4):pypdf 回傳空字串/0 頁、拋例外、未安裝時都回退 stdlib;pypdf 有文字時優先用 pypdf。
- `UserEnvironmentSimulation`(2):模擬使用者環境重跑 6 個受影響測試全過且環境變數保留;`no_api_keys()` 離開後還原。

### UI E2E(Playwright,`python -m plc_st serve --port 8765`)
`tests/ui_d2b.js` 15/15(本機假 Claude 端點 127.0.0.1:8798,不需金鑰、不產生費用):

| 編號 | 項目 | 結果 |
|---|---|---|
| D2BUI-00 | 設定頁有「最大輸出 tokens」,預設空白 | PASS |
| D2BUI-01 | 截斷時顯示「被截斷」與 `stop_reason=max_tokens`,不是 `no ST code found` | PASS |
| D2BUI-02 | 訊息顯示上限 8192,假端點收到的 `max_tokens` 也是 8192(原本 4096) | PASS |
| D2BUI-03 | 截斷時不進修正輪(只呼叫 1 次)、時間軸標示產生失敗 | PASS |
| D2BUI-04 | 顯示「調高『最大輸出 tokens』」按鈕;訊息不含 API 金鑰 | PASS |
| D2BUI-05 | 按鈕切到設定頁並聚焦欄位 | PASS |
| D2BUI-06 | 調高為 16000 後產生成功,端點收到 16000 | PASS |
| D2BUI-07 | 重新整理後記住 16000,API Key 不記住 | PASS |
| D2BUI-08 | 點位表有錯誤時按「產生 ST」不呼叫 LLM | PASS |
| D2BUI-09 | 列出「第 3 行」「comment」欄與加引號示範 | PASS |
| D2BUI-10 | 點位表輸入框選取錯誤的那一行 | PASS |
| D2BUI-11 | 預覽錯誤列可見、產生鈕恢復、停止鈕隱藏 | PASS |
| D2BUI-12 | 依提示加雙引號後正常產生 | PASS |
| D2BUI-13 | 手機 390px 錯誤清單顯示、無水平捲動 | PASS |
| D2BUI-14 | 無 JS 例外 | PASS |

全部 UI E2E 回歸(21 套):a2a 11、a2b 11、c1 11、c2 9、c3 12、c4 11、d1 8、d2 31、**d2b 15**、e2e 130、m34 18、m35 9、m36 9、m37 7、m38 10、m39 14、m40 19、m41 8、m42 9、m43 11、ui8 22 → **385/385 PASS**。

回歸中發現並修正一個本次引入的問題:第一版 `gen()` 先 `await` 點位表檢查,之後才標示「產生中…」。`ui_d2` 的 D2-17–D2-20 在等待期間讀到上一次的「完成(」狀態,判斷錯誤(4 項失敗);使用者快速連按也可能重複觸發。改為先同步標示進行中、建立 AbortController,再檢查點位表,檢查失敗時復原。修正後 `ui_d2` 31/31。

CI:`.github/workflows/ci.yml` UI E2E 步驟加入 `ui_d2b.js`。

## 截圖(`docs/screenshots/d2b/`)
| 檔案 | 內容 |
|---|---|
| `01_truncated_error.png` | 回應被截斷:原因、上限與「調高最大輸出 tokens」按鈕 |
| `02_settings_max_tokens.png` | 設定頁「最大輸出 tokens」欄位與說明 |
| `03_tag_errors_block_generate.png` | 點位表有錯誤:停止產生、錯誤清單、選取錯誤行、預覽錯誤列 |
| `04_tags_fixed_generated.png` | 加上雙引號後預覽通過並產生 |
| `05_mobile_tag_errors.png` | 手機寬度的錯誤清單 |

手冊截圖 `docs/screenshots/D2/02_llm_settings.png` 以 `tests/ui_d2.js` 重新產生(多了「最大輸出 tokens」欄位)。

## 文件
- `docs/user_manual.md`:第 3 節點位表(逗號加引號示範、有錯誤時不產生)、第 4 節「最大輸出 tokens」、第 11 節 `--max-tokens` 範例(由 `tests/test_d2.py` 以 parser 驗證)、第 14 節疑難排解新增 3 列。
- `README.md`:目前狀態、`--max-tokens` 說明。

## 已知限制
- 沒有真實 Claude 金鑰(雲端環境無 `ANTHROPIC_API_KEY`)。截斷行為以各家 API 文件的回應格式驗證(假 transport/假端點),沒有對真實服務實測,使用者的實測結果(上限 8192 時第 0 輪通過)與預設值一致。
- U5 原始失敗未能重現(見上),需使用者在 Windows 確認。
- 推測「哪一欄多了逗號」是啟發式;推測錯時訊息仍正確指出欄位數不符,示範列可能要手動調整引號位置。
