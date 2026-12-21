# 測試報告 E15:AI 規格訪談(2026-12-22)

使用者決定 U22「從客戶需求開始」:客戶只有一段需求文字時,由 LLM 擬出**控制系統**的規格草稿(單元拆解、控制系統規劃、每個單元的規格與待確認問題),
人逐題回答後 `refine` 帶入。原則(U21):**AI 只找缺口與提問,不替人填數值** —— 由程式確定性把關,不依賴 LLM 是否遵守指示。
下一步 E16 Web UI「規格」頁籤、E17 從客戶需求到 PLC 的完整範例。

## 新增內容
| 項目 | 說明 |
|---|---|
| `plc_st/spec_draft.py` | `draft` / `refine` 流程;`sanitize`(來源把關)、`auto_questions`(待確認問題)、`apply_answers`(確定性寫回)、`plan_rack`(I/O 估算 → 建議機架 + 位址)、`format_draft`(摘要) |
| `plc-st spec draft` | `REQUIREMENT\|@檔案 --provider … [--spare 20] [-o spec.json] [--rack-out rack.json]`;stderr 印出摘要(單元與功能、I/O 估算、建議機架、不在範圍的外部輸入、改回 TBD 的項目、待確認問題、完整度) |
| `plc-st spec refine` | `FILE --answers 檔案 / --answer Qn=… [--provider …]`;省略 provider 時只做確定性寫回 |
| mock provider | 認得 `CONTROL SPEC DRAFT` / `CONTROL SPEC REFINE`:草稿為固定示範(故意填 1 個沒來源的設定值、1 個沒引文的接點型式、1 個沒引文的安全責任 → 3 項改回 TBD),refine 原樣回傳 |
| 範例 | `examples/spec/cooling_loop.req.txt`(自行撰寫的匿名需求:冷卻水循環,兩台泵一用一備、冷卻塔風扇 32 / 28 °C、低液位、建壓逾時、急停、燈號) |
| 手冊 / README | 手冊 6.5 節「AI 規格訪談(從客戶需求開始)」、2.1 功能索引、目錄;README 功能一覽表一列 |

## 確定性把關規則
| LLM 填的內容 | 保留的條件 | 否則 |
|---|---|---|
| 設定值 / 回差 / 逾時秒數 | `quote` 一字不差出現在需求原文(→ `doc`)或人的回答(→ `user`),且數值是引文中的數字(逾時可 ×60 / ×3600) | 改回 TBD,記入 `draft.reverted` |
| 接點型式 / active / 斷線值 / 安全等級 | 有來源的引文且寫到這一點(NO/NC、常開/常閉、斷線、hardwired/備援);輸出點的接點型式 / 斷線值直接略過;非停止類點位的 `safety: none` 視為預設 | 改回 TBD |
| 安全責任 | 引文寫到安全繼電器 / 安全 PLC / 備援 | 改回 TBD |
| 互鎖 | 語法正確、只引用存在的點位 / 常數、至少引用一個輸出 | 改回 TBD;保留的也一律 `source: tbd`,自動出一題「是否正確」待人確認 |
| 說明、註解、功能、順序步驟中的數字 | 數字出現在需求原文或回答 | 該數字改成 TBD(識別字中的數字如 `pump1` 不動) |
| I/O 位址 | — | 移除(由機架規劃配置) |
| 單元 / 點位 / 常數名稱 | 合法 ST 識別字、不重複 | 單元改名 `UnitN`;點位 / 常數略過並記錄 |

## 機架規劃
I/O 估算以實體點位計(不同單元同名的點位算同一點、共用位址),預留 20 %(`--spare`)→ CPU 1214C DC/DC/DC(內建 DI 14 / DQ 10;內建 AI 只有 0–10 V,
現場類比一律放擴充模組)+ 依序 SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ4(類比量程先填 4–20 mA 待確認)→ `rack.build` 驗證插槽數與
5 V 匯流排 → BOOL 點位以 `rack.assign`(= `hw assign`)配置、類比點依序配置擴充模組通道。超過 8 個插槽、通道不足列在 `plan.rack_notes`。
`--rack-out` 輸出的組態可直接 `plc-st hw check` / `tags --rack` / 模擬頁使用。refine 保留既有位址,新增點位接續配置。

## 單元測試(`tests/test_e15.py` 33 項,LLM 回覆全部用腳本 / mock,不連網)
- 數值:有引文保留(doc)、沒引文 / 引文不在需求 / 數值不在引文 → TBD、分鐘換算、回差、`unit: "TBD"` 清空、自由文字數字、識別字數字不動、位址移除、名稱修正;
- 極性:有引文保留、沒引文 / 引文沒寫到 → TBD、輸出點略過、停止類 `safety: none` 需要來源、安全責任關鍵字;
- 互鎖:不存在的點位 / 只有輸入 / 語法錯誤 → TBD、保留的為 tbd 並出題;
- 待確認問題:編號、target、重跑不重複;確定性寫回(數值 + 回差、1.5 min → 90 s、NC / TRUE= / 斷線 / hardwired、常開 / 一般點位、安全繼電器、互鎖「確認」/ `expr:`)→ 完整度 100 %;
- 機架:小系統只加 AI 模組、位址;大系統加 DI16 ×2 / DQ16 / AQ4、共用點位同位址、位址不重複;超過 8 槽提醒;既有位址保留;
- 流程:draft(prompt 含標記與需求、規格可直接 `spec check` / `spec scenario`)、錯誤回覆、無 fence 的 JSON、refine(只確定性、帶 LLM:引文來自回答 → user、沒來源 → TBD、位址保留、新題目接續編號不跳號、簽核移除、未知題號錯誤)、回答檔格式;
- mock provider 與 CLI(draft → 回答檔 refine → `hw check` / `spec check`;參數錯誤 exit 1)。

全部單元測試:**1593 passed、6 skipped**(skip 為本容器未建置 matiec 的交叉驗證,CI 有建置)。本次沒有介面變動,未跑 UI E2E(mock provider 只在新標記出現時改變行為)。

## 真實 LLM 實測(2026-12-22,`examples/spec/cooling_loop.req.txt`,每家 1 次)
環境有 `OPENAI_API_KEY`、`GEMINI_API_KEY`,沒有 `ANTHROPIC_API_KEY`(Claude 待補)。refine 的回答由腳本依題目種類給固定答案(模擬工程師回答)。

| 項目 | OpenAI gpt-5.4-mini | Gemini gemini-2.5-flash |
|---|---|---|
| 單元 | 1(CoolingWaterSystem) | 1(CoolingWaterUnit) |
| I/O 估算 DI / DQ / AI / AQ | 11 / 6 / 1 / 0 | 8 / 6 / 1 / 0 |
| 建議機架 | CPU 1214C + SM 1231 AI4 | CPU 1214C + SM 1231 AI4 |
| 草稿時間 | 11.0 s | 5.2 s |
| 需求中明載的數值保留(有引文) | 32 °C、28 °C(doc) | 32 °C、28 °C(doc) |
| 草稿改回 TBD | 9 項(極性、安全責任、互鎖) | 8 項(極性、安全責任、互鎖) |
| 待確認問題(LLM 自己提的) | 25(8) | 16(3) |
| 草稿完整度 / 規格錯誤 | 44.0 % / 0 | 47.4 % / 0 |
| refine:確定性寫回欄位 | 38 | 29 |
| refine:LLM 再填但沒來源 → TBD | 14(多為 NO 點位推定斷線值 FALSE,回答沒提) | 11 |
| refine 後完整度 / 錯誤 / 待補 | 92.3 % / 0 / 8 | 98.6 % / 0 / 1 |
| refine 時間 | 8.6 s | 4.3 s |

觀察:
- 兩家都會「好心」填入接點型式、斷線值、安全等級與「急停由安全繼電器」這類需求沒寫的內容(草稿 8–27 項,視提示版本),全部被改回 TBD;
  prompt 改版(明確要求需求中有的數值要填並引用、互鎖定義、語言)後,需求中明載的 32 / 28 °C 兩家都正確保留為 `doc`。
- 互鎖:LLM 常寫成只有輸入的條件(`NOT low_level`、`EStop_OK`、`NOT (主泵回授 AND 備泵回授)`),每週期成立的意思變成「低液位永遠不會發生」,
  確定性規則改回 TBD 並提示應寫成輸出與條件的關係。
- 同一需求 gpt-5.4-mini 在不同次執行拆成 1、3、4、5 個單元(prompt 調整前後);單元拆分屬於規劃判斷,留給人在 E16 UI 確認。
- 截圖用的第二次 OpenAI 執行拆成 3 個單元、37 題,refine 後 86.1 %(`docs/screenshots/e15/`)。

## 實測中發現並修正
- `auto_questions` 以 `setdefault("id", nid())` 指定題號,已有題號的題目也會消耗號碼 → refine 後新題目跳號(Q38–Q58 空著)。改為只對沒有題號的題目編號,測試檢查題號連續。
- 輸出點名稱含 trip(`lamp_trip`)的 `safety: none` 被當成停止類輸入記錄為改回 → 輸出點的 none 一律視為預設。
- 設定值 `unit: "TBD"` 被 `spec check` 當成已填 → 清空。

## 截圖
- `docs/screenshots/e15/draft_openai.png`:`spec draft`(OpenAI)摘要 —— 單元與功能、I/O 估算與建議機架、外部輸入、改回 TBD 的項目、待確認問題、完整度。
- `docs/screenshots/e15/refine_check_rack.png`:`spec refine` 確定性寫回、`spec check` 待補清單、`hw check` 建議機架。

## 後續
- E16 Web UI「規格」頁籤:需求文字 → 草稿 → 逐題回答 → 表格 → 完整度 → 簽核 → 用規格產生;單元拆分可在 UI 合併 / 改名。
- Claude(`ANTHROPIC_API_KEY`)實測待金鑰;E17 以地熱示範機組單元做完整範例並比較有 / 無規格的通過率。
- 規劃只涵蓋 S7-1200 G1 型錄;超過 8 個擴充模組時只提醒(分散式 I/O 未收錄)。
