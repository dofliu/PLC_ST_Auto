# 測試報告 E5(= D2c):依 Profile 注入平台規則(U4)+ 產生時間軸 tokens / 費用(U3a)

日期:2026-12-10

來源:使用者實測建議 U4 —「`--profile rockwell` 時 Claude 仍用 IEC `R_TRIG`,檢查時才出現方言警告」;
U3a —「產生流程看不到每輪花了多少 token / 錢,RAG 省下多少費用要自己算」。

## 實作內容

### U4 平台規則注入 system prompt(`plc_st/dialect.py`、`plc_st/llm.py`)
- `dialect.prompt_rules(profile)` / `platform_prompt(profile)`:依 Profile 產生英文規則清單,來源與檢查器、匯出器相同:
  - 型別:`profiles.py` 型別表(與 `check()` 的「type X not supported by profile」同一張表)→「use only … Never declare …」。
  - 保留字:`_RESERVED`;MELSEC 裝置名稱:`_DEVICE`;Logix 對應指令:`_LOGIX_EQUIV`;列舉匯出:`_ENUM_HINT`。
  - 匯出中止條件:S7 的 PROGRAM → `FB "P_FB"` + 背景 DB + OB(PROGRAM 不可 VAR_IN_OUT、名稱衝突)、L5X 陣列下界 0 / 無自訂 FUNCTION、
    GX Works3 / Sysmac 不支援自訂 FUNCTION_BLOCK 與 FB 實例陣列、Rockwell STRING / STRUCT 欄位初值不匯出。
  - 程式仍在虛擬 PLC 上以 IEC ST 模擬,規則**只要求避開**目標平台沒有、會被報警告或讓匯出中止的寫法,不要求寫廠牌專屬指令
    (Rockwell 的 `TONR` 在這裡無法模擬);Rockwell 的時間改用 DINT 毫秒(`PT := FillTime_ms`)— 已確認虛擬 PLC 行為與 `T#5s` 一致。
- `dialect.portability_rules()`:所有 Profile 共用(`END_IF;` 等要加分號、不用 IEC 關鍵字 / 標準名稱當變數名)。
- `SYSTEM_PROMPT` 結尾由 `- Target vendor: {vendor}.` 改為 `{portability}` + `{platform}`;`llm.system_prompt(vendor)` 組合;
  平台段落註明「these rules take precedence over the general rules above」(一般規則的 `T#2s` 範例與 Rockwell 規則衝突時以平台規則為準)。
  未知 vendor 字串維持舊格式 `Target vendor: x.`。修正輪沿用同一份 system prompt。
- 規則條數:iec 0、codesys 1、siemens-s7-1200 8、siemens-s7-1500 7、rockwell 9、mitsubishi 5、omron 5、strict 1、saturate 1;
  system prompt 由 iec 的 1,654 字元增為 1,917(saturate)– 3,510 字元(Rockwell;測試限制 < 7,000)。
- Web:`start` / `done` 事件與 `/api/generate` 回傳 `profile`、`platform_rules`;時間軸標頭「rockwell 平台規則 9 條」徽章(滑過顯示全文)。

### U3a tokens / 費用(`plc_st/llm.py`、`plc_st/web.py`、`plc_st/cli.py`、`plc_st/web/index.html`)
- `llm_eval._Usage` 移到 `llm.UsageMeter`(評測與 Web 共用,保留舊名 alias),解析抽成 `usage_of()`;
  **順手修既有缺陷**:Gemini 2.5 的思考 token(`thoughtsTokenCount`,依官方計價算輸出)原本沒算進輸出 token,評測費用低估。
- `reported` 計數:回應沒有附用量的呼叫(部分 OpenAI 相容服務)不再當成 0 token,而是標示「未回報」。
- Web:每個 `round` 事件附該輪 `usage`(calls / input_tokens / output_tokens / reported),`done` 附總計;
  **失敗時**(回應被截斷、API 錯誤)錯誤事件與 `/api/generate` 錯誤回應附已消耗的 token(含失敗那一次,實際已計費)。
- UI:設定頁「輸入單價 / 輸出單價(USD / 百萬 tokens,可選)」— 不內建價格、會記住;時間軸每輪顯示 `1,200 / 150 tokens · $0.0045`,
  標頭顯示總計與估算費用;改單價即時重算(不重新呼叫 LLM);未回報顯示「tokens 未回報」;mock 不顯示。
- CLI:`generate` 結束時印 `info: tokens 輸入 3,000 / 輸出 300(2 次呼叫) · 估算 $0.0135`(`--price IN,OUT`,格式錯誤時不呼叫 LLM;
  截斷失敗也照印)。
- 評測:`eval --profile <name>` 讓題庫以目標 Profile 產生與檢查(TC-07 / TC-08 固定 S7-1200 / Rockwell),
  `report.md` 新增「方言警告」一節(總數、平均每題、最常見類別);`tools/dialect_stats.py` 離線統計既有輸出的方言警告。

## 離線基準(注入平台規則前)

本次排程環境 `OPENAI_API_KEY`、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY` **都沒有設定**,無法做真實 LLM 前後對照(不以 mock 代替)。
改以既有真實 LLM 輸出(`docs/eval_20261206/`,gpt-5-mini + gpt-4.1-mini 的 83 支最終程式,當時是 iec prompt、沒有平台規則)
用 `tools/dialect_stats.py` 依各 Profile 重新檢查,作為「注入前」基準,並標出新規則針對的類別:

| Profile | 方言警告 | 型別不支援 error | 新規則針對的類別(項數) | 不針對 / 無法避免 |
|---|---|---|---|---|
| iec | 413 | 0 | `END_IF`/`END_CASE`/`END_FOR` 沒有分號 411、`step` 關鍵字 1、`integral` 撞名 1 | — |
| rockwell | 792 | 96 | 分號 411、`T#` 152、`R_TRIG` 96、`F_TRIG` 7、`TOD` 7、型別 error 96 | IEC `TON` 86(規則明說需人工轉換)、直接位址 17 |
| siemens-s7-1200 | 481 | 0 | 分號 411 | `%IX` 位元位址 51 / 位址放 PLC 變數表 17(匯出自動轉換,屬提示) |
| mitsubishi | 446 | 9 | 分號 411、裝置名稱標籤 9、型別 error 9 | 直接位址 17 |
| omron | 430 | 0 | 分號 411 | 直接位址 17 |

> 最大宗是 `END_IF` 沒有分號(395 項;matiec / OpenPLC 會編譯失敗),現在所有 Profile 的 prompt 都有這條規則。
> 有金鑰後執行 `plc-st eval --provider openai --model gpt-5-mini --suite bench --profile rockwell`,再用
> `python tools/dialect_stats.py eval_out/<時間>/results_*.json --profile rockwell` 與上表比較(手冊 13.2)。

規則「說的是真的」以單元測試離線驗證(`PromptRulesAreTrueTests`):
- 每個 Profile 的「Never declare」清單 = 全部型別 − Profile 型別表,且逐一宣告都會被 `check()` 報 error。
- 保留字逐一宣告都會出方言警告;MELSEC 範例名稱 `X0, Y1F, B0, W10, M100, D200, T1, C5` 都符合 `_DEVICE`,建議名稱都不符合。
- S7 規則:PROGRAM 的 VAR_IN_OUT、`P_FB` 名稱衝突確實讓 SCL 匯出中止;`TON` 匯出為 `TON_TIME`。
- Rockwell 規則:1 起算陣列、自訂 FUNCTION 確實讓 L5X 匯出中止;依規則改寫的程式(DINT 毫秒、手寫 one-shot、布林自保持、0 起算陣列)
  方言警告由 6 類降為只剩 IEC `TON` 1 項、L5X 匯出成功、虛擬 PLC 計時行為與 `T#5s` 相同。
- 可攜性規則:`_END_STMT` 每個關鍵字都在規則內,缺分號確實出警告。

## 測試

| 項目 | 結果 |
|---|---|
| `tests/test_e5.py` | 40 項通過(prompt 內容 9、規則與檢查器 / 匯出一致 10、各家 API system 欄位與修正輪 2、usage 解析與計量 5、Web 6、eval --profile 4、CLI 5) |
| 單元測試全部 | 1047 項通過(matiec 已建置,0 略過) |
| `tests/ui_e5.js` | 16/16 通過(本機假 OpenAI 相容端點 127.0.0.1:8796,固定回應與 usage;不是 LLM 評測) |
| UI E2E 全部 | 29 套 506/506 通過 |
| 題庫參考解 `plc-st bench` | 30/30 |

既有測試調整:`tests/test_e1.py` 原本斷言 `SYSTEM_PROMPT` 含 `{vendor}`,改為 `{platform}`(佔位符改名,三條安全規則斷言不變)。

### UI E2E 項目(`tests/ui_e5.js`)
| 編號 | 內容 |
|---|---|
| E5UI-00 | 設定頁有輸入 / 輸出單價欄位,預設空白(不內建價格) |
| E5UI-01 | Rockwell:LLM 收到的 system prompt 含平台規則,修正輪帶同一份 |
| E5UI-02/03 | 時間軸總計 tokens 3,000 / 360、每輪 1,200 / 150 與 1,800 / 210;未填單價不顯示費用 |
| E5UI-04 | 「rockwell 平台規則 9 條」徽章,title 為 9 條規則全文 |
| E5UI-05 | 填入單價 2.5 / 10 後不重新產生即顯示 $0.0111、每輪 $0.0045 / $0.0066 |
| E5UI-06 | 重新整理後記住單價,API Key 不記住 |
| E5UI-07/08 | S7-1200:型別限制、FB + DB + OB、`TON_TIME` 規則;8 條;$0.0035 |
| E5UI-09 | iec:沒有平台規則段落與徽章(可攜性規則仍在) |
| E5UI-10 | 服務未回報用量 →「tokens 未回報」 |
| E5UI-11 | 回應被截斷而失敗時,仍顯示已消耗 1,500 / 4,096 tokens 與 $0.0447 |
| E5UI-12 | mock 不顯示 tokens |
| E5UI-13/14 | 深色主題、手機版 390 px 不水平捲動 |
| E5UI-15 | 全程無 JS 例外、畫面不含 API 金鑰 |

## 截圖(`docs/screenshots/e5/`)
- `01_timeline_tokens_rockwell.png`:Rockwell 產生(初稿 1 錯 → 第 1 輪修正通過),每輪 tokens 與平台規則徽章
- `02_settings_price.png`:設定頁單價欄位
- `03_timeline_cost.png`:填入單價後的估算費用
- `04_truncated_tokens.png`:回應被截斷時仍顯示已消耗的 tokens 與費用
- `05_timeline_cost_dark.png`:深色主題
- `06_timeline_mobile.png`:手機版

## 限制 / 待辦
- **真實 LLM 前後對照尚未執行**(三個金鑰都沒有設定);規則效果目前只有離線基準與「規則為真」測試。有金鑰時依上方指令比較。
- 規則以英文寫在 system prompt,每次呼叫增加約 260–1,860 字元(英文約 4 字元 / token,約 70–470 tokens 輸入,依 Profile);以 E5 的 token 顯示可直接觀察。
- 點位表帶 `%IX` 位址時,S7 / Rockwell / Mitsubishi / Omron 的位址提示警告仍會出現(匯出端轉換,屬提示),規則不針對。
