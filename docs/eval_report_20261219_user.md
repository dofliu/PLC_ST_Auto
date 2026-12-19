# LLM 評測報告(使用者實測):三家模型 44 題 + 階段 E 整合實測

> **使用者實測**:2026-12-19 由使用者在本機 Windows(Python 3.12,`ANTHROPIC_API_KEY`、`OPENAI_API_KEY`、`GEMINI_API_KEY` 皆已設定)
> 以 `main` commit `33ddbdf`(階段 E 全部功能、F1a、F1b、ISS-20261218 修正)執行。本頁整理使用者回報的數字,**排程環境尚未重現**;
> 原始輸出(每題 `.st`、`results_*.json`、`report.md`)保留在使用者本機,未進 repo。每題只跑 1 次(`--repeat 1`),
> 依 2026-12-06 的經驗,單次執行的通過數誤差約 ±4 題(`docs/eval_report_20261206_openai.md`)。

## 0. 重點
1. **OpenAI `gpt-5-mini` 已下架**:`HTTP 404 … The model 'gpt-5-mini' has been deprecated`。OpenAI 改用現行同級的 **`gpt-5.4-mini`**;
   手冊與範例指令已改寫(2026-12-06 的歷史數字仍標示 `gpt-5-mini`)。本工具 OpenAI 的預設 model 是 `gpt-4o`,不受影響。
2. **`claude-sonnet-5-5` 最好**:44 題 **35/44(80%)**、題庫 **26/30(87%)**、安全不變式違反 0、方言警告 0,平均每題 15.0 s。
3. **E5 平台規則注入有效**:rockwell 題庫方言警告每支 9.5 項 → 0.63 項,型別錯誤 96 → 0;S7-1200 / iec 0 項。
4. **E10 假設固定格式遵循率 100%**(225 / 225 支,舊 prompt 39.9%)。
5. **E9 RAG**:`claude-sonnet-5-5` 無 RAG 19 處不符 → 有 RAG 一次 PASS。
6. **E12 多軸範例 LLM 版**:`claude-sonnet-5-5`、`gpt-5.4-mini` 都是 2 次呼叫、0 輪修正就通過 FB 單元情境 14/14 與整合情境 38/38(21 條回授、8 條不變式、5 h 長時程)。

## 1. 44 題全套(`plc-st eval --provider <p> --model <m> --suite all --repeat 1`)

| 模型 | Prompt | 總通過 | TC(14) | 題庫(30) | 一次正確 | 平均修正輪 | 平均秒數 | 呼叫 | 輸入 / 輸出 tokens |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **claude-sonnet-5-5** | 2026-12-19(E5 / E8 / E10) | **35/44** | 9/14 | **26/30** | 33/44 | 0.05 | 15.0 s | 46 | 72,770 / 91,135 |
| claude-haiku-5-5 | 2026-12-19 | 24/44 | 6/14 | 18/30 | 23/44 | 0.09 | 20.2 s | 48 | 81,339 / 202,717 |
| gpt-5.4-mini | 2026-12-19 | 17/44 | 10/14 | 7/30 | 13/44 | 0.57 | 8.0 s | 69 | 93,603 / 51,168 |
| gemini-2.5-flash | 2026-12-19 | 15/44 | 7/14 | 8/30 | 13/44 | 0.20 | 4.1 s | 53 | 65,299 / 48,110 |
| *gpt-5-mini(已下架)* | *2026-12-06(舊 prompt)* | *31/44* | *11/14* | *20/30* | *22/44* | *0.36* | *57.6 s* | *59* | *60,990 / 223,856* |
| *gpt-4.1-mini* | *2026-12-06(舊 prompt)* | *18/44* | *9/14* | *9/30* | *17/44* | *0.39* | *13.9 s* | *63* | *59,596 / 54,013* |

題庫未通過分類(一題可同時屬於多類):

| 模型 | 點位不一致 | check error | 情境不符 | 其中僅晚 1 週期 | 安全不變式違反 | PLCopen 未通過 | 匯出 < 3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-sonnet-5-5 | 0 | 0 | 4 | 1 | **0** | 0 | 0 |
| claude-haiku-5-5 | 0 | 0 | 12 | 4 | 1 | 0 | 0 |
| gpt-5.4-mini | 6 | 2 | 20 | 2 | 2 | 6 | 8 |
| gemini-2.5-flash | 5 | 0 | 21 | 3 | 1 | 0 | 1 |

- `claude-sonnet-5-5` 題庫只有 BM-03、BM-05、BM-24、BM-26 未通過。
- **TC 沒有點位表的題目會被改名**:`claude-haiku-5-5` 有 6 題(`stop` ×3、`green`、`raw_in`、`clear`)、`claude-sonnet-5-5` 有 TC-08 / TC-09
  自行改了變數名稱,情境直接 `unknown variable`(2026-11-09 Claude 評測已見過)。有點位表的題庫沒有這個問題 → 實務上請一律附點位表。
- 「PLCopen 未通過」欄是 PLCopen 匯出結果不是 ok(XSD 不符**或匯出時發生例外**)。`gpt-5.4-mini` 的 6 題(BM-02、03、07、09、24、28)經使用者分析原始輸出:**都是 LLM 漏寫 `PROGRAM <名稱>` 標頭**(有 `END_PROGRAM`),不是匯出器缺陷;但解析與檢查原本靜默接受(0 error),修正迴圈沒有機會補上 → 已修正為語法錯誤並回饋 LLM(`docs/test_report_ISS1219.md`)。
- `gpt-5.4-mini` 速度快但題庫 7/30,接近 2026-12-06 的 `gpt-4.1-mini`(9/30),遠低於已下架的推理模型 `gpt-5-mini`(20/30)。

## 2. E5 平台規則注入:方言警告(`tools/dialect_stats.py`)

| 組別 | Profile | 可解析程式 | 方言警告 | 每支 | 型別不支援 error | 最常見 |
|---|---|---:|---:|---:|---:|---|
| *注入前(2026-12-06,iec prompt)* | iec | 83 | 413 | 4.98 | 0 | `END_IF` 缺分號(395) |
| *注入前(2026-12-06,iec prompt)* | rockwell | 83 | 792 | 9.54 | 96 | `T#`(152)、`R_TRIG`(96)… |
| gpt-5.4-mini 44 題 | iec | 43 | **0** | 0 | 0 | — |
| gpt-5.4-mini 題庫 `--profile siemens-s7-1200` | siemens-s7-1200 | 30 | **0** | 0 | 0 | —(題庫 10/30) |
| gpt-5.4-mini 題庫 `--profile rockwell` | rockwell | 30 | **19** | 0.63 | **0** | `Logix has no IEC TON block`(19)(題庫 7/30) |
| claude-sonnet-5-5 44 題 | iec | 42 | 0 | 0 | 0 | — |
| claude-haiku-5-5 44 題 | iec | 38 | 1 | 0.03 | 0 | 變數 `tOn` 遮蔽標準名稱 |
| gemini-2.5-flash 44 題 | iec | 42 | 1 | 0.02 | 0 | 變數 `integral` 與 OpenPLC `INTEGRAL` 同名 |

rockwell 剩下的 19 項都是 `TON` 的提醒:程式仍要在虛擬 PLC 上以 IEC ST 模擬,所以平台規則刻意**不**要求寫 Logix 專屬的 `TONR`(手冊 5.1)。

## 3. E10 現場假設固定格式(`plc_st.assumptions.extract()`)

| 組別 | 模型 | 符合格式 / 可解析 | 遵循率 | 平均條數 |
|---|---|---:|---:|---:|
| *舊 prompt(`docs/test_report_E10.md`)* | — | — | *39.9%* | — |
| 44 題 | claude-haiku-5-5 | 38 / 38 | 100% | 10.1 |
| 44 題 | claude-sonnet-5-5 | 42 / 42 | 100% | 9.1 |
| 44 題 | gpt-5.4-mini | 43 / 43 | 100% | 7.7 |
| 題庫 rockwell | gpt-5.4-mini | 30 / 30 | 100% | 8.6 |
| 題庫 siemens-s7-1200 | gpt-5.4-mini | 30 / 30 | 100% | 8.5 |
| 44 題 | gemini-2.5-flash | 42 / 42 | 100% | 5.6 |
| **合計** | | **225 / 225** | **100%** | 8.3 |

## 4. E9 範例廠內 SOP:有 / 無 RAG(`examples/sop_conveyor`)
流程:`plc-st index --sample` → `generate @examples/sop_conveyor.req.txt --tags examples/sop_conveyor.csv`(加 / 不加 `--index`)→ `plc-st test … examples/sop_conveyor.scenario.json`。

| 模型 | 模式 | 呼叫 | 輸入 / 輸出 tokens | 情境 | 說明 |
|---|---|---:|---|---|---|
| claude-sonnet-5-5 | 無 RAG | 1 | 1,677 / 4,772 | FAIL(19 處) | 不知道「下游先啟動、預警、上游先停」 |
| claude-sonnet-5-5 | **有 RAG** | 1 | 4,066 / 4,781 | **PASS**(CASE 8/9) | 一次通過 |
| gpt-5.4-mini | 無 RAG | 2 | 5,048 / 3,659 | FAIL(23 處,不變式違反 8) | |
| gpt-5.4-mini | 有 RAG | 1 | 2,854 / 2,149 | FAIL(14 處,不變式違反 **0**) | tokens 少 43% |
| gemini-2.5-flash | 無 RAG | 1 | 1,066 / 2,211 | FAIL(13 處) | |
| gemini-2.5-flash | 有 RAG | 1 | 2,721 / 2,681 | ERROR | 改了點位名稱 → `unknown variable I_EStopOk` |

這是 RAG 價值的第一份排程外實測數據(先前只有 6 組使用者實驗);每個組合各 1 次。

## 5. E8b / E12 多 POU 工作區 LLM 產生

| 工作區 | 模型 | FB | 主程式 | 呼叫 | 輸入 / 輸出 tokens | 結果 |
|---|---|---|---|---:|---|---|
| `examples/workspace/tank_llm.json` | claude-sonnet-5-5 | FB_Valve 單元 8/8(0 輪) | Main 整合 6/6(0 輪) | 2 | 5,002 / 4,432 | 完成(130 行) |
| 同上 | gpt-5.4-mini | FB_Valve 修正 3 輪仍不符(回到全關後復歸) | 未執行 | 4 | 6,869 / 2,077 | 正確中止 |
| 同上 | gemini-2.5-flash | FB_Valve 修正 3 輪仍不符(卡住時復歸無效) | 未執行 | 4 | 7,549 / 2,262 | 正確中止 |
| 多軸 `lift4_llm.json`(使用者撰寫,未進 repo) | claude-sonnet-5-5 | FB_Axis 單元 14/14(0 輪,CASE 16/17) | Lift4 整合 38/38(0 輪,CASE 21/22) | 2 | 10,934 / 9,458 | 完成(389 行) |
| 同上 | gpt-5.4-mini | FB_Axis 14/14(CASE 16/16) | Lift4 38/38(CASE 21/21) | 2 | 6,026 / 4,466 | 完成(391 行) |
| 同上 | gemini-2.5-flash | FB_Axis 14/14(CASE 9/10) | 修正 3 輪仍有 15 處不符(超行程 / 急停 / 超載不變式違反) | 5 | 34,758 / 18,275 | 正確中止(安全攔截) |

多軸工作區的 `lift4_llm.json`:保留 `types.st`,FB_Axis 與 Lift4 由 LLM 依需求文字產生,以 `fb_axis.unit.json` 與 `lift4.scenario.json` 驗證(附 `lift4.csv` 52 點)。

## 6. 對工具的意義與待辦
- **建議模型**:實務題目以 `claude-sonnet-5-5` 最穩(題庫 26/30、0 不變式違反);速度優先時 `gemini-2.5-flash` 最快但題庫 8/30。
  不管哪個模型,題庫仍有 13%–77% 的題目最後沒有通過 —— 情境測試與逐週期不變式是必要的,這次 Gemini 多軸版的安全漏洞也是在整合情境被攔下。
- **待辦(F2 或之後)**:
  1. ~~`gpt-5.4-mini` 題庫「PLCopen 未通過」6 題分類~~ → 已完成:LLM 漏寫 PROGRAM 標頭,檢查器改為語法錯誤並回饋修正(`docs/test_report_ISS1219.md`);有金鑰的排程可重跑 gpt-5.4-mini 題庫確認。
  2. ~~`lift4_llm.json` 收進 repo~~ → 已完成:`examples/multiaxis/lift4_llm.json`(使用者撰寫)。
  3. TC 無點位表的改名問題屬評測設計(盲測不給點位表);v1.1 評估在 TC 需求文字補上變數名稱表。
  4. 有金鑰的排程:`--repeat 3` 補足 U8 的重複次數,確認單次誤差。
