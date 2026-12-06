# 測試報告 C4:實務題庫併入 `eval`(14 → 44 題)+ 真實 LLM 評測

日期:2026-12-06

## 內容
| 項目 | 說明 |
|---|---|
| 題庫併入評測 | `plc_st/llm_eval.py` 載入 `tests/benchmark/tasks/` 30 題為 BM-01–BM-30 案例(`suite="bench"`),與 TC-01–TC-14(`suite="tc"`)合計 44 題。`python -m plc_st eval --suite all\|tc\|bench`(預設 all),`--cases` 可混合 `TC-01,BM-03` |
| 題庫題目怎麼交給 LLM | 與 Web UI 相同:需求文字 + 點位表經 `tags_to_var_blocks` 轉成 VAR 宣告(含註解、位址、CONSTANT/RETAIN)。只以**靜態檢查錯誤**回饋修正;情境(含逐週期互鎖/安全不變式)是**盲測**,不放進 prompt、也不回饋 |
| 題庫判定 | 與參考解相同(`benchmark.validate_source`):`points_match`、`check_clean`、`scenario_pass`、`safety_invariants`(新,逐週期不變式違反單獨統計)、`plcopen_xsd`、`exports_ge_3` 全部通過才 PASS |
| API 失敗 = ERROR | 新增 `LLMError`(`STError` 子類別,既有 Web/CLI 處理不變):網路、HTTP 4xx/5xx、額度用完、回應格式不符。評測記為 **ERROR**(不算模型 FAIL),報告多一欄 ERROR。HTTP 錯誤訊息改為「HTTP 402 Payment Required — 服務端說明」(原本只有 `HTTP Error 402: Payment Required`,使用者不知道是額度問題) |
| 報告 | 新增「分組」(TC / BM 通過率)與「實務題庫未通過項目」(點位、check、情境、**其中僅晚 1 週期**、安全不變式、XSD、匯出、執行例外);失敗明細列出點位差異、安全不變式、情境不符 |
| 「僅晚 1 週期」診斷 | `run_scenario_detail(probe_late=True)`:expect 不符時複製 PLC、相同輸入多掃描 1 次再比對。**只是診斷,判定不放寬**(判定條件在看到產出前就固定)。用來區分「邏輯錯」與「狀態轉移後下一週期才輸出」 |
| UI 缺陷修正 | ① 產生失敗時「產生流程」時間軸停在「初稿產生中…/⟳ 進行中」;修正輪中途失敗則顯示誤導的「0 輪修正後仍有 1 個錯誤」→ 改為「✘ 產生失敗(初稿未完成 / 第 n 輪修正未完成)」。② 頂端狀態列「檢查 n 錯」只在按檢查/自動檢查時更新,LLM 產生的每一輪、完成、套用某一輪後仍顯示舊狀態(例:問題抽屜 1 錯、狀態列「✔ 0 錯」)→ 三處都同步 |

## 真實評測發現的工具缺陷(已修正)
真實 LLM 產出是最好的檢查器測試資料。以下都是模型寫出、但我們的工具處理不當的情形:

| 編號 | 發現 | 判定 | 處理 |
|---|---|---|---|
| C4-F1 | `T#5S`、`T#100MS`、`TIME#1H2M`、`T#5_000MS` 被判「unexpected character '#'」 | **VPLC/檢查器錯**:IEC 61131-3 持續時間單位大小寫皆可、數字可含底線;matiec 全部接受(已實測) | lexer 單位不分大小寫、數字可含 `_`;交叉驗證新增 `time_literal_case`(與 matiec 零差異)。修正前 gpt-4.1-mini 7 題第 0 輪被誤判,其中 BM-12/16/28 用完 2 輪修正仍卡住;BM-16 還被誤導把 `T#3S` 改成未宣告變數 `T0S`。gpt-5-mini 的 BM-02/BM-12 同樣被誤導成 `T2S` |
| C4-F2 | `VAR CONSTANT … END_CONSTANT` 報「line 34: expected :, got 'IF'」(錯誤行號、看不出原因),模型 3 輪都改不掉 | 模型寫錯,但**錯誤訊息無法引導修正** | 「line 29: END_CONSTANT is not valid; every VAR … section must end with END_VAR」;未寫 END_VAR 就開始程式碼或下一區段 →「expected a variable name or END_VAR, got 'IF' (missing END_VAR?)」 |
| C4-F3 | 程式碼中間寫 VAR 區塊只報「unexpected keyword VAR」 | 模型寫錯,訊息不夠明確 | 加上「variable declarations are not allowed inside the code body; move this VAR … END_VAR block before the first statement」 |
| C4-F4 | `VAR_CONSTANT` / `VAR_RETAIN` 報「expected := or ( after ('var', 'VAR_CONSTANT')」;TC-08 模型第 1 輪把 `VAR_CONSTANT` 改成同樣錯的 `VAR_RETAIN` | 模型寫錯,訊息看不懂(還印出內部 tuple) | 「VAR_CONSTANT is not a valid section; write VAR CONSTANT … END_VAR」;一般情形改印變數名稱(`expected := or ( after a`) |
| C4-F5 | Siemens SCL 的 `BEGIN`(TC-07 需求提到 S7-1200;gpt-4.1-mini TC-07、gpt-5-mini BM-02 皆出現)報同樣看不懂的訊息,3 輪都改不掉 | 模型寫錯,訊息無法引導 | 「BEGIN is Siemens SCL source syntax, not IEC 61131-3 ST; remove it」;變數名稱 `begin` 仍合法 |

> 最終評測已含 C4-F1–F4;C4-F5(`BEGIN`)由最終評測的修正輪紀錄發現,於該次執行後才加入,下次評測即適用。

## 真實 LLM 評測
OpenAI(雲端金鑰可用),每題 1 次、修正上限 2 輪。完整報告:`docs/eval_report_20261206_openai.md`(原始結果與每輪程式碼:`docs/eval_20261206/`)。

| 模型 | 合計 | TC 功能案例 | BM 實務題庫 | 一次正確 | 題庫安全不變式違反 | 估計費用 |
|---|---|---|---|---|---|---|
| `gpt-5-mini` | **31/44(70%)** | 11/14 | 20/30 | 22/44 | 0 題 | US$0.46 |
| `gpt-4.1-mini` | **18/44(41%)** | 9/14 | 9/30 | 17/44 | 4 題 | US$0.11 |

- gpt-5-mini 有 1 題(BM-17)API 連線被重置 → 正確記為 **ERROR**(新行為),單獨重跑為 FAIL(急停放開後自行繼續)。
- 同一個 gpt-4.1-mini 三次完整執行為 21(修正前工具)、25、18/44:單次誤差約 ±4 題。
- 題庫未通過的題目幾乎都是 check 通過但行為不符 → **LLM 程式上傳前必須跑情境/互鎖驗證**。
- Gemini:HTTP 402「prepayment credits are depleted」(需使用者加值),未跑;Claude:無金鑰,未跑。不以 mock 充數。

## 測試結果
| 項目 | 結果 |
|---|---|
| 全部單元測試(Python 3.11,含 lxml、matiec 交叉驗證) | **744 項通過**(C3 為 713),0 略過 |
| `tests/test_c4.py` | 31 項:44 題分組/篩選、30 題參考解經評測流程一次通過、prompt 含需求與點位表但不含情境、互鎖違反標為安全不變式、點位改名/改型別、check 錯誤與修正迴圈、情境不符不回饋、XSD 失敗、無程式碼、僅晚 1 週期診斷(仍 FAIL)、HTTP 402/503/網路錯誤 → LLMError、ERROR 不算 FAIL、報告分組與題庫表、CLI `--suite`、mock 離線跑題庫、C4-F1–F5 回歸、`end_pos` 等以 END_ 開頭的合法名稱不受影響 |
| `tests/test_llm_eval.py` | 原 14 案例參考解全部通過(改以 `select_cases("tc")` 篩選) |
| `tests/test_differential.py`(matiec) | 78 支:69 一致、9 支已判定差異;新增 `time_literal_case` 零差異 |
| `python -m plc_st bench` | **30/30 PASS**(29 題 5/5 匯出、BM-29 3/3;PLCopen TC6 XSD 通過)— C4 完成條件 |
| `tests/ui_c4.js`(本機假 LLM 端點,不需金鑰) | **11/11 PASS**:402 顯示狀態碼與服務端說明、不含金鑰、時間軸標示失敗、503 非 JSON 本文、修正輪中斷保留初稿、狀態列與最後一輪一致、恢復後正常產生、無 JS 例外;修正前 index.html 跑同一測試 8/11(C4UI-04b、05b、05c 失敗) |
| 回歸 UI E2E | `ui_m40.js` 19/19(串流、停止、連線錯誤)、`ui_e2e.js` 130/130 |
| `tools/ci_examples.py` / stdlib 探測 | 23 支範例、3 個情境失敗 0 / 112/112 |
| CI | `ui-e2e` job 加入 `ui_c4.js` |

## 截圖(`docs/screenshots/c4/`)
- `01_api_402_credits_depleted.png`:LLM 服務回 402 時顯示「HTTP 402 Payment Required — Your prepayment credits are depleted…」,時間軸標示「✘ 產生失敗(初稿未完成)」
- `02_api_503_html_body.png`:服務回 503 HTML 本文時顯示本文摘要
- `03_api_fail_during_repair.png`:初稿有錯、第 1 輪修正時服務中斷 → 保留初稿、標示「第 1 輪修正未完成」
- `04_api_recovered.png`:同一設定服務恢復後正常產生
- `05_eval_report.png`:真實評測報告(總覽、分組、題庫未通過項目)

## 限制
- 每個模型每題只跑 1 次(控制費用)。同一模型 gpt-4.1-mini 三次完整執行分別為 21、25、18/44,**單次結果誤差約 ±4 題**,模型比較請看趨勢,不要看個位數差距。
- Gemini:金鑰有效但「prepayment credits are depleted」(HTTP 402),需使用者到 Google AI Studio 加值;未跑 Gemini。Claude:雲端仍無 `ANTHROPIC_API_KEY`,未跑。
- 題庫情境以 100 ms 掃描逐週期判定,對「狀態轉移後下一週期才輸出」也判 FAIL(報告另列「僅晚 1 週期」)。實機上 1 個掃描週期的延遲多半無害,但安全相關的「立即」要求(停止、過載、急停)仍應同週期反應。
- 評測的價格為估算(gpt-4.1-mini US$0.40/US$1.60、gpt-5-mini US$0.25/US$2.00 每百萬輸入/輸出 token,依 OpenAI 公布價目;實際帳單以 OpenAI 為準)。
