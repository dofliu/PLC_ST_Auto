# 測試報告 E14:規格 → 驗證資產與 prompt(2026-12-21)

使用者決定 U21:規格項目盡量變成確定性的檢查。E13 建立規格資料模型與檢查;E14 把**簽核後的規格直接轉成產生與驗證要用的東西**,
全部是確定性轉換(不經過 LLM)。下一步 E15 AI 規格訪談、E16 Web UI「規格」頁籤。

## 新增內容
| 項目 | 說明 |
|---|---|
| `plc_st/spec_assets.py` | `invariants`(互鎖 → 逐週期不變式;TBD / 語法錯誤略過)、`scenario_skeleton`(情境骨架)、`merge_invariants`(既有情境加上規格不變式,同名 / 同運算式不重複)、`prompt_section`(CONTROL SPECIFICATION 區段)、`assumption_lines` / `header_block` / `apply_header`(點位極性、斷線值、安全責任 → 檔頭假設,冪等、同一單元換新) |
| `plc-st spec scenario` | 情境骨架:初始步驟(BOOL 輸入設在正常值:NC 急停 = TRUE、其他 = FALSE)、每個啟停順序步驟、每個逾時(秒數 + 2 週期,長步驟自動快轉)、每個停止 / 跳脫輸入的觸發與復歸、類比斷線(放最後);每步 `todo` 寫明要補的 set / expect;骨架可直接 `plc-st test`(沒有 expect 的步驟只檢查不變式) |
| `plc-st spec prompt` / `spec header` | 印出 prompt 區段;規格檔頭(`--st` 套到程式) |
| `plc-st generate --spec [--unit]` | prompt 加 CONTROL SPECIFICATION(設定值 / 逾時照規格名稱與數值宣告,**TBD 不得自行假設**,宣告為 0 並註明 TBD;極性寫法;安全責任;已回答 / 未回答的問題);沒有 `--tags` 時用規格點位、省略需求時用單元 `description`;每輪另跑 `check --spec`,error 回饋修正;規格互鎖成為情境不變式(沒有 `--scenario` 時用骨架);輸出檔頭附規格的極性與安全責任 |
| `plc-st test --spec` | 情境加上規格不變式(名稱「規格:…」) |
| `plc-st export --spec` | 匯出檔附點位極性與安全責任清單(經由 E10 的 `_carry_assumptions` 帶進 PROGRAM / OB 本體) |
| 多 POU 工作區 | 工作區 JSON 頂層 `"spec"`、POU 的 `"unit"`(或與單元同名)→ 該 POU 的 prompt 加規格區段、單元情境加規格不變式 |
| 範例 | `examples/spec/fwd_rev.spec.json`(BM-02)、`examples/spec/star_delta.spec.json`(BM-03)、`examples/spec/water_tank.scenario.json`(由骨架補好的水塔情境,15 步) |
| 手冊 | 6.4 節「規格 → 驗證資產與 prompt」、2.1 功能索引一列 |

假設檢核卡「預先填好」:規格檔頭就是 `(* ASSUMPTIONS (control spec 單元): … *)`,現有的檢核卡(產生 / 匯出頁)與 `plc-st assumptions`
直接列出,不再只靠 LLM 寫的假設;Web UI 從規格一鍵帶入在 E16「規格」頁籤做。

## 離線驗證:規格不變式抓到故意寫錯的程式
情境**拿掉所有 expect 與原本的不變式**,只留輸入時序 + 規格互鎖產生的不變式(`tests/test_e14.py` `mutation_table`):

| 案例 | 程式 | 違反的規格不變式 |
|---|---|---|
| BM-02 正逆轉 | 參考解 | — |
| | 運轉中可直接換向(拿掉靜止條件) | 規格:正逆轉互鎖 |
| | 停止不優先(同時按正轉時不停) | 規格:停止優先 |
| BM-03 星三角 | 參考解 | — |
| | 過載不停機 | 規格:停止 / 過載時全部斷開 |
| | 拿掉切換空檔與星形互鎖 | 規格:星形三角形互鎖 |
| 水塔(E13 範例) | 參考解 | — |
| | 溢流不停泵 | 規格:溢流時泵浦停止 |
| | 急停不停泵 | 規格:急停時泵浦停止 |

參考解 0 違反、6 個故意寫錯的版本 6 / 6 抓到。三份規格完整度 100%、`check --spec` 對參考解 0 error
(BM-02 / BM-03 參考解把計時常數寫成 `T#2s` 字面值 → 只有「建議宣告 VAR CONSTANT」warning)。
三份規格的情境骨架在參考解上執行 0 失敗;完整情境加規格不變式 0 失敗。

## 測試結果
| 測試 | 結果 |
|---|---|
| `tests/test_e14.py`(新,31 項:不變式 / 骨架 / 合併 / 單元對應、離線突變驗證、檔頭與檢核卡 / 匯出 4 種格式、prompt 區段與 TBD、`generate_checked` 規格 error 與不變式違反回饋、CLI generate / test / export / spec scenario / prompt / header、多單元對應、工作區 spec) | 31/31 |
| 全部單元測試(matiec 已建置,0 略過) | **1566/1566** |
| `tests/ui_e14.js`(新,CI 已加入):檢核卡列出規格檔頭 8 項、NC 急停極性與安全責任、SCL 預覽的安全責任在 OB / FB 本體內、參考程式 + 規格不變式 PASS 15/15、拿掉溢流停泵 → 「規格:溢流時泵浦停止」違反(含週期)、無頁面錯誤 | 6/6 |
| 題庫參考解 `plc-st bench` | 30/30 |
| `tools/ci_examples.py` | 29 支範例、13 情境、2 工作區、3 機架,0 失敗 |

截圖(`docs/screenshots/e14/`):`01_spec_assumption_card.png` 產生頁檢核卡列出規格的極性與安全責任、
`02_export_scl_safety_list.png` SCL 匯出預覽附安全責任清單、`03_test_spec_invariant_fail.png` 測試頁規格不變式抓到溢流不停泵。

## 限制 / 後續
- 情境骨架的順序步驟只有名稱(規格的順序是文字),set / expect 由人補;E15 AI 規格訪談可協助把順序寫成結構化步驟。
- Web UI 從規格產生 / 帶入骨架與檔頭在 E16「規格」頁籤;目前 Web 的產生與工作區 API 尚未接受規格。
- 本次有 `OPENAI_API_KEY`:有 / 無規格的 LLM 通過率對照依計畫在 E17 以完整範例實測(本次為離線驗證)。
