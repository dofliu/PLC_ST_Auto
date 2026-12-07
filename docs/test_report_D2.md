# 測試報告 D2:使用者操作手冊(`docs/user_manual.md`)

日期:2026-12-07

## 內容
| 項目 | 說明 |
|---|---|
| `docs/user_manual.md` | 15 節:安裝(pip / Docker / 安裝驗證)→ 介面總覽 → 需求與點位表 → LLM 設定 → 產生 → 靜態檢查與 Profile → 模擬(互動、批次波形)→ 情境測試(載入、失敗判讀、產生時以情境驗證)→ 匯出(卡片、不支援原因、標籤表)→ RAG → 手機/寬螢幕 → 指令列完整流程(實際輸出)→ 題庫與評測(含真實 gpt-5-mini 範例)→ 疑難排解 → 附錄(點位表、情境 JSON、快捷鍵)。全程以題庫 BM-02 正逆轉互鎖為例 |
| 截圖 `docs/screenshots/D2/` | 13 張(1440×900 @2x,手機 390×844),由 `tests/ui_d2.js` 自動產生,介面改版後重跑即可更新 |
| 截圖誠實性 | 產生流程截圖的 LLM 回應來自本機固定回應端點,Model 顯示為 `demo-fixed-reply`(設定頁截圖後才改名),手冊明寫「不是真實模型輸出」;真實模型結果另以 2026-12-07 實際執行的 gpt-5-mini 範例說明(第 13.3 節) |
| 文件測試 | `tests/test_d2.py`:手冊每一行 `plc-st …` 指令以 CLI parser 解析(旗標寫錯即失敗)、第 12 節指令列流程實際執行並比對手冊中的輸出摘錄、圖片與檔案路徑存在 |
| CLI | `plc_st/cli.py` 把 parser 抽成 `build_parser()`(行為不變),供文件測試使用 |
| CI | UI E2E 加 `ui_d2.js`;`differential` job(有 matiec)加跑 `tests.test_d2.MissingSemicolon` |

## 撰寫手冊時發現並修正的缺陷
| 編號 | 缺陷 | 修正 |
|---|---|---|
| **D2-F1** | 產生頁「以『測試』頁情境驗證並修正」**預設勾選**,而測試頁預設是內建的馬達範例情境(`start`/`motor`/`t.Q`)。使用者照手冊貼上自己的點位表(BM-02)直接按「產生 ST」,每一輪修正都卡在 `scenario could not run: unknown variable start`,3 輪全部用完(實測 mock:初稿 → 3 輪皆同一錯誤),而且這個回饋等於要求 LLM 加入不相干的 `start` 變數 | UI(`scnMismatch()`):有點位表時,情境直接設定/比對的變數(set/expect/observe 中的單純名稱,通常就是 I/O)若既不在點位表、也沒出現在需求文字 → 本次略過情境驗證,toast 說明原因並在按鈕旁註明「已略過情境驗證:情境變數 start, motor 不在點位表也不在需求文字」。FB 成員/陣列元素(`t.Q`、`a[1]`)不列入判斷,維持 M9 行為(`ui_e2e.js` 69c 仍通過)。沒有點位表時不改變行為 |
| **D2-F2** | 真實 gpt-5-mini 產生的 BM-02 程式 `END_IF` 後都沒有分號。本工具與 CODESYS 接受,check 0 錯 0 警告,但 **matiec/OpenPLC 編譯失敗**(`';' missing at the end of statement`,8 個錯誤)。使用者照流程「check 通過 → 匯出」仍會在 OpenPLC 失敗 | `dialect.py`:`END_IF`/`END_CASE`/`END_FOR`/`END_WHILE`/`END_REPEAT` 後下一個 token 不是 `;` → 所有 Profile 都出可攜性警告(`END_IF without ';': IEC 61131-3 ends every statement with ';' and matiec/OpenPLC rejects it (some IDEs accept it); write END_IF;`),帶行號。範例 `m32_escape_round.st`、`review_m29.st`、`struct_arrfield.st` 補上分號(3 檔 4 處)。以 matiec 實際編譯確認:有警告的寫法失敗、補分號後成功;補分號後的 gpt-5-mini 程式 check 0 警告、情境仍 PASS |

## 測試結果
### 單元測試
```
python -m unittest discover -s tests
Ran 787 tests in 61.6s — OK          (D1 時 766 項;新增 tests/test_d2.py 21 項;matiec 已建置,交叉驗證 78 支也實際執行)
```
`tests/test_d2.py`(21 項):
- `Manual`(4):圖片存在且 D2 截圖全被引用;章節涵蓋完整流程、保留安全提醒與截圖來源說明;**手冊 22 行 `plc-st` 指令全部可被 parser 解析**,涵蓋 tags/generate/check/run/test/export/index/search/bench/eval/serve;手冊提到的 repo 路徑存在。
- `CliWalkthrough`(9):以 BM-02 複本實際執行手冊第 12 節:`tags`、`generate --provider mock`、`check`(含 Rockwell 2 個警告與手冊文字一致)、`run`(trace 前 5 列與手冊一致)、`test`(PASS)、`export` plcopen(TC6 XSD OK)/scl/l5x、`tags --format tia|logix`(`wrote tags.xlsx (2042 bytes, 6 warnings)`)、`index`/`search`、`bench --tasks BM-02`。
- `UiScenarioGuard`(1):D2-F1 規則存在且產生時使用。
- `MissingSemicolon`(7):5 種複合敘述各自警告且行號正確;有分號、註解夾在中間、同一行巢狀都不誤報;巢狀內層缺分號只報內層;字串/註解中的關鍵字不誤判;6 種 Profile 都是 warning 不是 error;23 支範例 + 30 題參考解無此警告;**matiec 對照**(有警告的寫法 iec2c 失敗、補分號後成功)。

### UI E2E
| 測試 | 結果 |
|---|---|
| `tests/ui_d2.js`(新) | **31/31 PASS**:上傳需求檔與點位表、即時預覽 3 入 3 出;設定頁版本;D2-F1 略過範例情境並列出變數、修正 prompt 不含情境錯誤;初稿 ✘(未宣告 `coast`)→ 第 1 輪 ✔;LLM 收到需求與點位表、修正 prompt 帶 check 錯誤;S7-1200 0 錯 0 警告、Rockwell 2 個方言警告;互動模擬(fwd 亮、正轉中按逆轉 rev 不亮);批次波形(停止後 wait_lamp 亮、2 秒後 rev 才啟動、從未同時吸合);載入情境 14 步 + 不變式 2 條、PASS 14/14;互鎖寫錯 → 「正逆轉互鎖 違反 @第 9 週期」;載入情境後再產生 → 情境失敗回饋 → 第 1 輪通過、結果與參考解相同、再跑情境 PASS;匯出卡片 6/6、PLCopen 預覽、**下載 program.xml(TC6 XSD 驗證通過)**、下載 SCL;TIA 標籤表 .xlsx 下載與 6 項提醒;RAG 加入與檢索;手機寬度情境測試、無橫向捲動;全程無 JS 錯誤 |
| `tests/ui_e2e.js` | 130/130 PASS(含 69c:情境只檢查 `t.Q` 時仍送出情境驗證) |
| `tests/ui_m40.js` | 19/19 |
| `tests/ui_c1.js` / `ui_c2.js` / `ui_c3.js` / `ui_c4.js` / `ui_d1.js` | 11/11、9/9、12/12、11/11、8/8 |

### 其他
- 題庫 `plc-st bench`:30/30;範例 `tools/ci_examples.py`:23 支 + 3 情境,失敗 0;標準函式探測 112/112。
- 真實 LLM(OpenAI gpt-5-mini,2026-12-07,1 次):BM-02 + 情境驗證,初稿 + 1 輪修正、63 秒,check 通過、情境 PASS;程式用 `TON`+`F_TRIG`+旗標而非 `TOF`。matiec 編譯:原樣 8 個錯誤(缺分號)→ D2-F2 → 補分號後成功。

## 截圖(`docs/screenshots/D2/`)
| 檔案 | 內容 |
|---|---|
| `01_requirement_tags.png` | 上傳需求檔與點位表,點位預覽 |
| `02_llm_settings.png` | LLM 設定(openai / gpt-5-mini)與「關於」版本 |
| `03_generate_timeline.png` | 產生流程時間軸:初稿 ✘ 2 錯 → 第 1 輪 ✔,差異 +3 −0;略過範例情境的說明 |
| `04_check_profile.png` | Rockwell profile:0 錯 / 2 方言警告,問題抽屜 |
| `05_sim_io.png` | 互動模擬:正轉中按逆轉無效 |
| `06_sim_wave.png` | 批次事件腳本與波形、游標讀值 |
| `07_test_pass.png` | 情境 14 步全部通過、全域不變式 2 條 |
| `08_test_fail_interlock.png` | 互鎖寫錯:⚠ 正逆轉互鎖 違反 @第 9 週期 |
| `09_generate_with_scenario.png` | 以情境驗證並修正:情境失敗回饋 → 第 1 輪通過 |
| `10_export_cards.png` | 6 張匯出卡片(L5X 2 警告)與 PLCopen 預覽 |
| `11_tag_export.png` | TIA 標籤表下載與自動配置位址提醒 |
| `12_rag.png` | RAG 加入文件與檢索結果 |
| `13_mobile_test.png` | 手機 390×844 情境測試 |

另有 `program.xml`(UI 下載的 PLCopen,TC6 XSD 驗證通過)、`results.json`(E2E 逐項結果)。

## 已知限制
- 手冊中各廠牌軟體的匯入步驟為概要,**尚未在實機/官方軟體確認**;D3 會整理為實機驗證清單。
- D2-F1 是 UI 端的啟發式判斷:情境直接比對的內部變數(非 FB 成員)若沒寫在點位表或需求中,也會被略過(會顯示原因);API/CLI 明確傳入的情境不受影響。
- D2-F2 只檢查複合敘述結尾;其他 matiec 嚴格之處(例:巢狀註解)已有既有錯誤訊息。
