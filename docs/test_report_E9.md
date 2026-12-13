# 測試報告 E9(U6、U3b):波形訊號篩選 / 釘選 + 「文件」頁一鍵載入範例廠內 SOP

日期:2026-12-13

來源:
- **U6**(使用者建議 P2):19–24 個 I/O 的程式(分揀產線、地熱電廠)波形要上下捲動,無法同屏對照最上方的輸入與最下方的輸出。
- **U3b**(使用者建議,原 D2c):RAG 的入門門檻 —— 使用者手邊沒有整理好的文件時,不知道 RAG 能帶來什麼;希望隨套件附範例廠內 SOP,一鍵載入。

完成條件(todo.md 階段 E9):「模擬」頁波形上方的訊號篩選 / 釘選列(勾選、釘選排最上面、名稱搜尋、全部 / 只看輸入 / 只看輸出、記住選擇,
互動模擬與批次 / 長時程共用);「文件」頁「載入範例廠內 SOP」(自行撰寫的匿名文件、沿用 E8b 的 samples 打包 / `tools/build_samples.py` /
check_install 機制、一鍵加入索引並帶出範例查詢);UI E2E + 截圖 + 手冊 7.2 / 10。

## 實作內容

### U6 波形訊號篩選 / 釘選(`plc_st/web/index.html`)
波形卡片的縮放列下方新增**訊號列**(執行過模擬才出現):

| 元件 | 行為 |
|---|---|
| 檢視 `全部 / 輸入 / 輸出 / 釘選` | 輸入 = VAR_INPUT、VAR_IN_OUT;輸出 = PROGRAM 的 VAR_OUTPUT(實例陣列元素 `ax[1].busy` 這類 FB 成員輸出不算,只在「全部」);釘選 = 只畫釘選的 |
| 搜尋框 | 名稱子字串、不分大小寫;空白 / 逗號 / 頓號分隔多個關鍵字為「或」;`Esc` / 清除鈕清空 |
| 選擇訊號(展開) | 每個訊號一個晶片:勾選 = 畫、📌 = 釘選;未畫的晶片變淡並在 title 說明原因(未勾選 / 不屬於「輸入」/ 不符合搜尋);晶片清單也依搜尋篩選;全部勾選 / 全部取消勾選 / 清除釘選 |
| 釘選 | 依釘選順序畫在最上面、**不受檢視與搜尋影響**,左緣強調色條、與其餘訊號之間一條分隔線;取消勾選已釘選的訊號 = 取消釘選並隱藏 |
| 點波形左側名稱 | 釘選 / 取消釘選(滑過時手指游標 + 提示);拖曳平移後放開不算點擊,名稱區雙擊不觸發「全覽」 |
| 計數 | `顯示 4 / 20 條 · 釘選 4`;0 條時警告色,畫布顯示「沒有符合篩選的訊號」;畫布 `aria-label` 列出畫出的訊號 |
| 記住 | `localStorage plcst.wvsig = {view, hide, pins}`(名稱小寫、各最多 300 筆;**搜尋字不記**),換程式後同名訊號沿用;「設定 → 清除記憶」一併重設 |

畫圖只改 `draw()` 的軌道清單(`wsigOrder()`:釘選的依釘選順序 + 其餘依原順序),所以互動模擬、一般批次、長時程(只保留變化點)三種波形自動共用;
游標讀值、縮放、平移不受影響;欄位組成改變(換程式)時才重建晶片清單,執行中每次重畫不重建。I/O 面板維持原樣。

### U3b 範例廠內 SOP
- **兩份自行撰寫的虛構文件**(`examples/docs/sop/`,「範例工廠」,開頭註明虛構、不對應任何真實工廠;repo 公開,不含使用者實測文件內容):
  - `sop_plc01_coding.md` → 來源名稱 `SOP-PLC-01_程式撰寫規範.md`:適用範圍與非安全等級、命名規則(`I_` / `Q_` / `PB` / 常閉 `Ok`)、急停與安全輸入
    (常閉、不可初值 TRUE、不可自動再啟動、上電須復歸)、自保持與單一指派、計時器 / 邊緣偵測在分支外每週期呼叫、警報栓鎖與 1 Hz 閃爍、
    列舉 + CASE 狀態機(不可在分支內比對其他狀態)、4–20 mA 斷線(NAMUR NE 43)、檔頭註解。4 段 ST 範例。
  - `sop_cv02_conveyor.md` → `SOP-CV-02_二號輸送線啟停.md`:三段輸送帶 CV1 → CV2 → CV3 的點位表、啟動預警 3 s、下游先啟動(間隔 2 s)、
    上游先停(間隔 3 s)、急停 / 過載立即全停、堵料光電連續遮斷 5 s、警報保持與復歸(光電未恢復不可復歸)、測試要點。
  - 每一節寫成一個段落(標題與內容之間不空行),切塊後每個片段都從標題開始(5 + 3 個片段,皆 ≤ 800 字),檢索不會只拿到半節。
- **參考解與情境**(驗證 SOP 本身是對的、可實作的):`examples/sop_conveyor.st`(列舉 8 狀態、TON 狀態計時、R_TRIG、警報栓鎖)、
  `examples/sop_conveyor.csv`(輸入 8 / 輸出 6)、`examples/sop_conveyor.scenario.json`(27 步、4 條不變式,**只用點位表上的 I/O**,
  所以也能拿來驗證 LLM 依 SOP 產生的程式)、`examples/sop_conveyor.req.txt`(試用需求:只寫「依 SOP-PLC-01 / SOP-CV-02 撰寫…」,不含任何時間與條件)。
- **打包**:`tools/build_samples.py` 改為多個目標,新增 `plc_st/samples/sop_docs.json`(文件全文、6 個範例查詢、試用需求 / 點位表 / 情境);
  `--check` 比對兩個範例;`pyproject.toml` 的 `samples/*.json` 已涵蓋;`tools/check_install.py` 加「`index --sample` + `search`」與「`GET /api/rag/sample`」兩項。
- **後端**(`plc_st/web.py`、`plc_st/rag.py`):
  - `GET /api/rag/sample`:範例說明(文件名稱與字數、範例查詢、試用內容),不改索引;`POST /api/rag/sample`:加入索引(embedder 規則同 `/api/rag/add`),
    已在索引中的同名文件略過(重複按不重複加入),回傳 `added` / `skipped` / 文件清單。
  - `GET /api/rag/status`:已索引文件清單(依加入順序的來源與片段數、embedder);`/api/rag/add`、`/api/rag/clear` 也回傳清單。
  - `rag.sample_sop()` / `SAMPLE_SOP`(Web 與 CLI 共用)、`VectorStore.reindex()`(批次加入後重建一次)。
- **UI「文件」頁**:加入索引按鈕下方列出**已索引文件**(片段數、範例徽章、切換到此頁或重新整理時從伺服器讀回);「手邊沒有文件?」框 + 「載入範例廠內 SOP」;
  「檢索測試」下方 6 個**範例查詢晶片**(點一下就查詢),載入後自動帶出第一個查詢的結果;檢索結果改為顯示片段中**查詢詞最密集的約 240 字**
  (原本固定顯示前 200 字,命中的規定常在後面看不到);**「試用:依範例 SOP 產生程式」**卡片:填入需求、點位表(觸發預覽)、「測試」頁情境,
  勾選「使用 RAG 文件檢索」與「以情境驗證並修正」、切到產生頁(需求 / 點位表 / 情境已被使用者改過時先確認;工作區模式先切回單一程式)。
- **CLI**:`plc-st index --sample -o sop.idx.json`(可與文件路徑並用;兩者都沒有時 exit 2 並說明)。

### 順手修正的既有缺陷
- **RAG 加入文件時 embedding 失敗會留下沒有向量的片段**:`add_text` 先把片段加進 `docs` 再算向量,embedding 服務失敗(例:金鑰錯、服務沒開)時
  片段留在索引、向量沒有更新,之後 dense 檢索 `zip(docs, vecs)` 對不上(修正前以假 embedder 重現:失敗後索引留下 1 個片段)
  → `/api/rag/add` 與 `/api/rag/sample` 失敗時回復到加入前。
- **空索引留著前一次失敗的 dense embedder**:選 OpenAI embedding 加入失敗後改回 TF-IDF,下一次加入仍用 dense embedder(又失敗)→ 空索引時回到 TF-IDF。

## 測試

### 單元測試 `tests/test_e9.py`(17 項)
| 類別 | 項目 |
|---|---|
| 範例打包 | `sop_docs.json` = `build_samples.render(build_sop())`、`--check` 兩個範例一致、`SAMPLE_SOP` 路徑、`samples/*.json` 隨套件;文件 / 查詢 / 試用內容與 examples 相同、虛構聲明;每個片段從標題開始且 ≤ 800 字 |
| SOP 內容正確 | 文件內 4 段 ST 範例包進宣告後 **check 0 錯 0 警告**(含工控安全 lint);參考解點位表一致、iec 0 問題、S7-1200 無 error、情境 27/27、CASE 8/8;情境只用點位表名稱;**7 個違反 SOP 的變異全被情境抓到**(啟動順序顛倒、沒有預警、啟動間隔 1 s、停止時一起停、警報不保持、堵料光電未恢復就能復歸、堵料 3 s) |
| 檢索 | 6 個範例查詢的 TF-IDF 第一名片段含對應規定(5 個也限定文件);試用需求不含時間,但 RAG top 4 涵蓋 `3 s`、`2 s`、`5 s`、下游先啟動、上游先停、連續遮斷、不自動再啟動、光電恢復後才可復歸 |
| API | status / sample(GET 不改索引)、sample 載入 5 + 3 片段且重複載入略過、add / clear 回傳清單、embedder 規則(hash 可載入、混用 400、空索引回到 TF-IDF)、**embedding 失敗回復**、mock 產生勾選 RAG 取回 4 個片段、UI 元件存在 |
| CLI | `index --sample` 8 個片段、`search` 命中 SOP-PLC-01、與文件路徑並用 9 個片段、沒有路徑也沒有 `--sample` exit 2 |

撰寫測試時抓到範例文件本身的錯誤:警報保持範例用了 `rtResetPB.Q` 卻沒有呼叫 `rtResetPB(CLK := I_ResetPB)`(check 警告「used but never called」)
→ 文件補上呼叫。**這正是要測 SOP 範例的原因**:RAG 會把文件原樣交給 LLM,文件寫錯 LLM 就照抄。

### UI E2E `tests/ui_e9.js`(47 項,CI 已加入)
| # | 項目 |
|---|---|
| 01–03 | 未模擬時不顯示訊號列;`sop_conveyor.st` 批次 260 週期:「顯示 20 / 20 條」、20 個晶片;20 條時波形高於框(U6 的實測問題) |
| 04–06 | 「輸入」8 條、「輸出」6 條、`aria-pressed` 同步 |
| 07–10 | 釘選 Q_CV1、I_StartPB → 依釘選順序在最上面且不重複、晶片標示;「輸入」檢視釘選仍在最上面;「釘選」檢視只畫 2 條 |
| 11–16 | 搜尋 `cv`(釘選 + 5 條、晶片清單同步篩選)、`HORN, lamp`(或)、檢視與搜尋同時作用、無符合時提示「(釘選的照常顯示)」、清除釘選後 0 條警告色與畫布提示 |
| 17–19 | 取消勾選 → 不畫、晶片變淡;取消勾選已釘選的訊號 = 取消釘選並隱藏 |
| 20–22 | 在波形左側點最下方輸出 `Q_AlarmLamp` 的名稱 → 釘選到最上面、再點取消;從名稱區拖曳平移不會誤釘選 |
| 23–27 | localStorage 內容(搜尋字不存);重新整理後還原「釘選」檢視與 4 條釘選、隱藏也還原;4 條同屏可見 CV3 → CV2 → CV1 依序啟動;「全部顯示」 |
| 28–30 | 互動模擬(重設、單步)與長時程批次(2 h)套用同一份選擇 |
| 31–32 | 深色主題晶片;「清除記憶」重設 |
| 33–38 | 文件頁空索引狀態;一鍵載入:清單 2 份(5 + 3 片段、範例徽章)、6 個查詢晶片、自動帶出第一個查詢且片段聚焦在「自動再啟動」;點晶片「堵料…」→ 第一名 SOP-CV-02 含「連續遮斷 5 s」;再按不重複 |
| 39–41 | 試用:點位表被改過時先確認(取消則不變);確認後填入需求 / 點位表(輸入 8 / 輸出 6)/ 情境 27 步、勾選 RAG 與情境驗證、切到產生頁;mock 產生(離線)取回 RAG 片段 4 |
| 42 | 參考解在「測試」頁 PASS 27/27 · CASE 100% |
| 43–44 | 重新整理後從伺服器讀回清單;清空後清單 / 晶片 / 試用卡片 / 結果隱藏 |
| 45–47 | 手機版 390 px:訊號列換行、搜尋框可用、不水平捲動;文件頁不水平捲動;全程無 JS 例外 |

開發中 E2E 抓到兩處並修正:搜尋沒有符合、但有釘選訊號時晶片清單沒有「沒有名稱符合」提示(只剩釘選晶片,看不出搜尋沒結果)→ 釘選晶片後附提示;
測試本身點擊名稱時畫布不在視窗內 → 先把波形框捲進畫面。

截圖 `docs/screenshots/e9/`:`01_wave_all_signals.png`(20 條全部畫出,要捲動)、`02_wave_pinned_inputs_outputs.png`(「釘選」檢視 4 條,
CV3 → CV2 → CV1 依序啟動、依序停止)、`03_wave_chips_dark.png`、`04_rag_sample_loaded.png`(載入範例:已索引文件、範例查詢、聚焦片段)、
`05_rag_query_chip.png`、`06_rag_demo_filled.png`(試用:產生頁已填入並勾選 RAG)、`07_sop_scenario_pass.png`(參考解 27/27)、
`08_wave_filter_mobile.png`、`09_rag_sample_mobile.png`。

### 全專案回歸
| 項目 | 結果 |
|---|---|
| 單元測試 | **1178 項通過**(matiec 已建置,交叉驗證 0 略過;Python 3.13) |
| UI E2E | **33 套 635/635** 通過(E8 審查修正時 32 套 588 項 + 本次 `ui_e9` 47 項;波形改動影響的 ui_e2e 130/130、ui_e2a / e3a / m41 的波形軌道測試皆通過) |
| 題庫 `plc-st bench` | 30/30 |
| 範例 `tools/ci_examples.py` | 29 支範例 + 9 個情境 + 1 個多 POU 工作區,失敗 0(新增 `sop_conveyor`) |
| 打包 | 實際建置 wheel(含 `plc_st/samples/sop_docs.json`)→ 乾淨 venv 安裝 → `tools/check_install.py --bin` **16/16**(新增 `index --sample` + `search`、`GET /api/rag/sample` 兩項) |

### 真實 LLM
本次排程環境 `OPENAI_API_KEY`、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY` 都沒有設定,**未以真實 LLM 執行「依範例 SOP 產生」**
(E2E 的 mock provider 只確認 RAG 片段有送進產生流程,不是 LLM 評測)。有金鑰時的對照方法(RAG 價值的可重現實驗):
```
plc-st index --sample -o sop.idx.json
plc-st generate @examples/sop_conveyor.req.txt --tags examples/sop_conveyor.csv --index sop.idx.json --provider openai --model gpt-5-mini -o with_rag.st
plc-st generate @examples/sop_conveyor.req.txt --tags examples/sop_conveyor.csv --provider openai --model gpt-5-mini -o no_rag.st
plc-st test with_rag.st examples/sop_conveyor.scenario.json
plc-st test no_rag.st examples/sop_conveyor.scenario.json
```
預期:沒有 RAG 時 LLM 不知道預警 3 s、間隔 2 s / 3 s、堵料 5 s 與復歸條件,情境應大量不符;有 RAG 時應可通過(或經情境回饋修正後通過)。

## 限制與後續
- 訊號列的釘選順序以釘選先後決定,尚不能拖曳排序(v1.1);晶片清單沒有依分類分組(訊號上百個時建議用搜尋)。
- 範例 SOP 只有兩份、以 TF-IDF 檢索;需求只寫「依 SOP」時取回的是 SOP-CV-02 全部 + SOP-PLC-01 開頭,程式撰寫規範的細節(計時器寫法、警報範例)
  不一定被取回 —— 情境檢查的是行為,不受影響;要讓規範細節也進 prompt,可在需求中點名(例:「計時器寫法依 SOP-PLC-01 第 5 節」)或提高 `top_k`。
- 「試用」只示範流程;要用在自己的設備,請「清空」後加入貴廠的文件。
