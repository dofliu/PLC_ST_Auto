# 實際案例(最終驗收)

五個自行撰寫的虛構案例,用來驗證「需求 → 真實 LLM 寫程式 → 虛擬 PLC 測試 → 匯出」。結果見 [`docs/test_report_cases.md`](../../docs/test_report_cases.md)。

| 資料夾 | 案例 | Profile |
|---|---|---|
| `tunnel/` | 公路隧道通風(含 S7-1200 機架 `rack.json`) | `siemens-s7-1200` |
| `retort/` | 食品殺菌釜 | `rockwell` |
| `coldroom/` | 冷凍庫壓縮機與除霜(24 小時情境) | `codesys` |
| `takeout/` | 射出機取出手臂;規定在 `SOP-IM-07.md` | `mitsubishi` |
| `wastewater/` | 食品廠廢水處理:客戶需求 → 規格 → 四個功能塊 | `siemens-s7-1200` |

前四個案例的檔案:`<名稱>.req.txt` 需求、`.csv` 點位表、`.scenario.json` 給 LLM 的情境、`.holdout.json` **沒有給 LLM 看過的保留情境**、`.st` 人寫的參考解。

```
plc-st test examples/cases/tunnel/tunnel.st examples/cases/tunnel/tunnel.holdout.json --profile siemens-s7-1200
plc-st generate @examples/cases/tunnel/tunnel.req.txt --tags examples/cases/tunnel/tunnel.csv --scenario examples/cases/tunnel/tunnel.scenario.json --profile siemens-s7-1200 --provider gemini --model gemini-2.5-pro -o tunnel_llm.st
plc-st workspace examples/cases/wastewater/wastewater_ws.json -o wastewater.st                                  # 參考解
plc-st workspace examples/cases/wastewater/wastewater_llm.json --provider openai --model gpt-5.4 -o ww_llm.st   # 四個 FB 由 LLM 產生
```

`wastewater/` 的規格由 `01_draft.spec.json`(真實 LLM 草稿)、`02_answers.txt`(40 題回答)、`03_edits.json`(人工整理)重建:`python tools/build_wastewater.py`。
