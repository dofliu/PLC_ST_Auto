# 測試報告 E8b(U17):多 POU 工作區 UI

日期:2026-12-12

來源:使用者大型多軸設備實測回饋 U17 —— 一次叫 LLM 寫完整支多軸程式,錯誤多、修正慢、無法分辨哪一段出錯。
E8a 已完成後端(逐一產生 / 驗證 POU、已驗證 POU 只以介面提供、合併);本次 E8b 把流程做進 Web UI。

完成條件(todo.md 階段 E8b):「產生」頁 POU 分頁(建立 / 切換 / 刪除 POU、每個 POU 的需求與單元情境)、逐一產生(串流時間軸)、
已驗證標記、合併預覽後送進既有 檢查 / 模擬 / 測試 / 匯出;使用 E8a 的 API;記住工作區、載入 `examples/workspace` 範例;UI E2E、截圖、手冊 5.3 改寫為 UI 操作。

## 實作內容

### 「產生」頁:多 POU 工作區模式(`plc_st/web/index.html`)
- 「需求輸入」卡片右上角 **單一程式 / 多 POU 工作區** 切換。工作區模式隱藏單一需求欄與「以測試頁情境驗證」勾選(每個 POU 有自己的情境),
  「產生 ST」按鈕改為 **逐一產生 / 驗證**,點位表標示「只提供給 PROGRAM」。第一次切換時工作區只有 `PROGRAM Main`(帶入原需求文字)。
- **POU 分頁列**(`role=tablist`,←/→/Home/End 鍵切換):種類縮寫(TYPE / FB / FC / PRG)、名稱、狀態(`○` 未驗證、`⟳` 進行中、`✔` 已驗證、`✘` 驗證未通過)。
  **新增 POU**(TYPE 放在最前面、FB / FUNCTION 插在 PROGRAM 之前、PROGRAM 只能一個且固定最後;已有 PROGRAM 時選項停用)、
  改種類(改成 PROGRAM 時移到最後;第二個 PROGRAM 拒絕)、改名(識別字、不分大小寫不可重複,即時紅框提示)、上下移動(PROGRAM 的移動鈕停用)、刪除(有內容時確認)。
- **每個分頁**:來源 **由 LLM 依需求產生 / 使用既有程式碼(只驗證)**(TYPE 只能給程式碼);需求;程式碼(LLM 每輪結果即時顯示在這裡,**不改動編輯器**;
  手動修改 LLM 產生的程式碼自動改為「使用既有程式碼」,避免下次被重新產生覆蓋);單元情境(FB / FUNCTION)或整合情境(PROGRAM)JSON,
  步數 / 回授規則數徽章、JSON 錯誤紅框,參數晶片(FB 的 VAR_INPUT / OUTPUT / IN_OUT,FUNCTION 另加 `result`;點一下插入名稱)、**從「測試」頁複製**
  (可先在「測試」頁用表格編輯);**產生此 POU / 驗證此 POU**(前面的 POU 必須已驗證,否則提示);結果列(check 錯 / 警告數、情境 PASS / FAIL、CASE 覆蓋、修正輪數)
  與問題清單(點有行號的問題選取 POU 程式碼該行)。
- **逐一產生 / 驗證**:先檢查計畫(名稱、重複、PROGRAM 最後、要處理的 POU 有需求或程式碼、情境 JSON 格式;有問題就切到該分頁並提示,不呼叫 API),
  依分頁順序處理**尚未驗證**的 POU(已驗證的略過,不重複花 LLM 費用):既有程式碼 → `/api/workspace/verify`;需求 → `/api/generate/stream`
  (`pou_kind` / `pou_name` / `verified` = 前面已驗證 POU 的程式碼、情境、點位表只給 PROGRAM),**任何一個未通過就停在該分頁**,後面的 POU 不處理;
  「停止」中止目前的 LLM 呼叫,已驗證的 POU 保留;處理中表單停用。全部通過後**自動合併**。
- **產生流程時間軸**:標頭顯示目前 POU(`POU 2/3 · FUNCTION_BLOCK FB_Valve`),既有程式碼顯示為「驗證」一輪;每個 POU 保留自己的時間軸(點分頁切換),
  「差異」照舊,「套用」把那一輪的程式碼放回**該 POU 分頁**(改為使用既有程式碼、需重新驗證)。
- **合併 → 編輯器**(`/api/workspace/merge`):合併後的原始碼放進編輯器(自動檢查、記住草稿),PROGRAM 的整合情境放到「測試」頁;
  合併預覽列出 check 結果、每個 POU 的起始行(點一下跳到編輯器該行)、合併時尚未驗證的 POU、**合併後工作區又變更**的提示,以及 測試 / 模擬 / 匯出 捷徑。
- **重新驗證規則**:任何 POU 變更(名稱、種類、來源、需求、程式碼、情境、順序、新增 / 刪除)→ 它與**後面所有 POU** 回到未驗證(後面的 POU 以前面的已驗證版本為前提);
  變更廠牌 Profile → 全部回到未驗證。
- **記住工作區**(localStorage `plcst.ws`:模式、目前分頁、每個 POU 的種類 / 名稱 / 來源 / 需求 / 程式碼 / 情境 / 驗證狀態與結果);
  設定頁取消「記住程式碼草稿」時只記住模式,不記住內容。**載入範例(儲槽轉送站)**:`GET /api/workspace/example`,Profile 改為範例的 `siemens-s7-1200`。
- 共用程式小幅重構:`genStream` 可帶 `onRound`(工作區把每輪程式碼放進 POU,單一程式照舊更新編輯器)、`renderTL` 支援 POU 徽章與「驗證」列、
  `tlApply` 依時間軸來源決定放回編輯器或 POU、`varsOf()` 由 `scnVars()` 抽出共用。

### 後端
- `plc_st/workspace.py`:新增 `verify_pou(code, kind, name, verified, vendor, scenario)`(既有程式碼的單一 POU 驗證:取出目標 POU、
  重寫已驗證 POU / 多餘的 PROGRAM 丟掉並警告、缺少目標 POU 為 error,與已驗證 POU 一起 check,無 error 才跑單元 / 整合情境),
  `generate_workspace` 的「既有程式碼」改用它(行為不變);缺少目標 POU 的訊息對 TYPE 區塊列出型別名稱(`it contained: TYPE E_Tank`)。
- `plc_st/web.py`:`POST /api/workspace/verify`(kind / name / code / verified / scenario / profile → code、issues、情境摘要、FB / FUNCTION 介面);
  `GET /api/workspace/example`。
- 範例隨套件安裝:`plc_st/samples/workspace_tank.json`(由 `tools/build_samples.py` 從 `examples/workspace/` 的 tank_ws.json(程式碼)+ tank_llm.json(需求)產生,
  `--check` 與單元測試確認兩者一致);`pyproject.toml` package-data 加 `samples/*.json`;`tools/check_install.py` 的伺服器檢查加 `GET /api/workspace/example`
  (CI package job 的安裝版與 Docker 都會檢查範例有打包)。

## 測試結果

### 單元測試 `tests/test_e8b.py`(10 項)
| 類別 | 項目 |
|---|---|
| verify_pou | 範例 TYPE → FB(單元 8 步)→ PROGRAM(整合 6 步)逐一驗證;故意改錯的 FB 被單元情境抓到;目標 POU 不存在(列出 TYPE 型別名稱)、重寫已驗證 FB 與多餘 PROGRAM 丟掉並警告;`generate_workspace` 既有程式碼結果與 E8a 相同 |
| Web API | `/api/workspace/verify` 三步驟鏈(S7 方言 warning、FB 介面不含內部變數、整合情境 CASE 全覆蓋);缺已驗證 FB → check error 不跑情境;缺目標 POU → 介面 None;情境 JSON 錯誤;非識別字 / 缺 code / 未知種類 → 400;`/api/workspace/example` 內容、每個 POU 依序驗證通過、合併 |
| 打包 | 範例檔與 `examples/workspace/` 一致(`tools/build_samples.py --check`);package-data 與 check_install 含範例 |
| 頁面 | index.html 含工作區元件與 API 呼叫 |

### UI E2E `tests/ui_e8b.js`(34 項,2026-12-13 審查修正後 41 項;本機假 OpenAI 相容端點;CI 已加入)
| # | 項目 |
|---|---|
| 01–02 | 預設單一程式;切到工作區:需求欄 / 情境驗證勾選隱藏、按鈕「逐一產生 / 驗證」、預設 PROGRAM Main 帶入原需求、點位表標示 |
| 03–04 | 載入範例:三個分頁未驗證、Profile 改為 siemens-s7-1200;FB 分頁程式碼、單元情境 8 步、參數晶片只列 FB 介面 |
| 05–10 | 逐一驗證(不需 LLM)三個 ✔ → 合併 86 行(TYPE → FB → PROGRAM)→ 合併預覽 / POU 起始行晶片(點擊跳到第 37 行)/ 整合情境放到測試頁;主程式結果整合情境 PASS 6/6、CASE 4/4、時間軸 `POU 3/3 · PROGRAM Main`「驗證通過」;「測試」頁 PASS 6/6 · CASE 100%;「匯出」頁 PLCopen / SCL 可匯出 |
| 11–14 | 修改 FB → FB 與 Main 回到未驗證、TYPE 維持 ✔、合併預覽提示已變更;前面未驗證時「驗證此 POU」被擋;逐一產生在 FB 單元情境 FAIL 停止(列出 `scenario step … qOpen`,Main 未處理);修正後只驗證 FB |
| 15–21 | **LLM 逐一產生**(假端點):FB 初稿單元情境不符 → 修正 prompt 含不符步驟 → 第 1 輪通過;FB 請求含已驗證 TYPE、不含點位表;Main 請求只有 FB 介面(有 `travelTime`、沒有內部變數 `tTravel`)且有點位表;Main 回答重寫 FB → 丟掉(合併後只有一個 FB_Valve、保留 `T#5s`)並警告;點 FB 分頁顯示它自己的時間軸(2 輪、tokens);「套用」初稿放回 FB 分頁而非編輯器;產生中「停止」:TYPE 保留 ✔、FB 回到未驗證、表單恢復可編輯 |
| 22–28 | 新增 FB(插在 PROGRAM 前、名稱欄聚焦、PROGRAM 選項停用);名稱非識別字 / 重複提示且逐一產生被擋;上移、PROGRAM 移動鈕停用、第二個 PROGRAM 拒絕;刪除;情境 JSON 錯誤 → 徽章與切到該分頁;參數晶片插入、從「測試」頁複製;再次逐一產生全部 ✔ 且預覽不再提示已變更 |
| 29–32 | 變更 Profile → 全部未驗證;重新整理還原模式 / 分頁 / 狀態 / 程式碼 / 情境;切回單一程式恢復原介面;單一程式 mock 產生照舊(時間軸無 POU 徽章) |
| 33–39 | **PR #93 審查修正**(2026-12-13 新增,見文末):重新產生已驗證的 FB 時 Main 一開始就失效、FB 通過後仍需重新驗證;重新產生途中停止 → FB 與 Main 都未驗證;驗證最後一個 POU 時停止(以 route 延遲回應)→ 不合併、編輯器不變;再按逐一產生從 Main 起重跑;已刪除 POU / 單一程式模式下按工作區時間軸「套用」只提示、不覆蓋編輯器;取消「記住程式碼草稿」立即清掉已存工作區、重新整理不還原 |
| 40–41 | 手機版 390 px 不水平捲動;全程無 JS 例外 |

截圖 `docs/screenshots/e8b/`:`01_ws_example.png`(載入範例)、`02_ws_done.png`(逐一驗證完成、合併預覽)、`03_ws_fail.png`(FB 單元情境 FAIL)、
`04_ws_llm_timeline.png`(LLM 逐一產生:FB 修正輪時間軸與差異)、`05_ws_test_page.png`(測試頁整合情境 PASS)、`06_ws_mobile.png`、`07_ws_dark.png`。

開發中 E2E 抓到並修正一個本次引入的缺陷:在 `genStream` 那一行行尾加註解時把同一行後面的 `fetch` 也註解掉(語法檢查通過、執行時 `r is not defined`),
單一程式與工作區的 LLM 產生都會失敗 —— 由 E8BUI-16 / 32 發現,修正後全數通過。

### 全專案回歸
| 項目 | 結果 |
|---|---|
| 單元測試 | 1149 項通過(6 項略過 = 本機未建置 matiec 的交叉驗證,CI differential job 會執行) |
| UI E2E | **32 套 581/581** 通過(E8a 時 31 套 547 項 + 本次 `ui_e8b` 34 項) |
| 題庫 `plc-st bench` | 30/30 |
| 範例 `tools/ci_examples.py` | 28 支範例 + 8 個情境 + 1 個多 POU 工作區,失敗 0 |
| 打包 | 實際建置 wheel,確認含 `plc_st/samples/workspace_tank.json` 與 `web/index.html` |

回歸中發現並處理:
- 工作區情境框的按鈕列原本重用 `.scnfoot` class,`ui_e2e` 以 `.scnfoot button` 找「測試」頁的「新增步驟」時先抓到隱藏的工作區按鈕 → 改用專屬的 `.wsscnfoot`(CSS 選擇器不再撞名)。
- `ui_e2e` 的波形縮放 / 游標 / 拖曳平移 3 項(36、37、37b)依前一個頁籤留下的捲動位置取得畫布座標,畫布可能剛好在視窗底下(y≈781 / 視窗 800),
  滑鼠事件落在視窗外而失敗;**以 main 版本的頁面重跑也會失敗**(既有的不穩定)→ 測試改為先把畫布捲進畫面再取座標,修正後連續兩次 130/130。
- 自我審查補強:LLM 產生失敗 / 停止時,時間軸也存進該 POU(之後點分頁仍看得到);產生中按「合併 → 編輯器」改為提示而不是沒有反應。

### 真實 LLM
本次排程環境 `OPENAI_API_KEY`、`GEMINI_API_KEY`、`ANTHROPIC_API_KEY` 都沒有設定,**未以真實 LLM 執行 UI 工作區產生**(E2E 用本機假端點,不是 LLM 評測)。
有金鑰時:UI「載入範例」→ FB_Valve 與 Main 改為「由 LLM 依需求產生」→「逐一產生 / 驗證」,或指令列 `plc-st workspace examples/workspace/tank_llm.json --provider openai --model gpt-5-mini`。

## 限制與後續
- POU 單元情境在分頁內是 JSON(表格編輯可先在「測試」頁完成再「從「測試」頁複製」);分頁內直接表格編輯放 v1.1。
- POU 程式碼欄是一般文字框(沒有行號 / 語法色彩);合併後在左側編輯器檢查與編輯。
- 一份原始碼只支援一個 PROGRAM(同 E8a);多個 PROGRAM / 工作(task)排程不在 v1.0 範圍。

## PR #92 / #93 審查修正(2026-12-13)

PR #92、#93 合併後,自動程式碼審查(chatgpt-codex-connector)在兩個 PR 共提出 7 項 P2 意見;使用者 2026-12-13 指示優先修正
「重新產生功能區塊後下游仍顯示通過」與「關閉記住草稿後舊內容仍留在瀏覽器」,其餘 5 項同屬工作區流程的真缺陷,一併修正。

| 來源 | 問題 | 修正 |
|---|---|---|
| #93 r4898953763 | 重新產生已驗證的 POU(「產生此 POU」)只換掉它的程式碼,後面的 Main 仍顯示 ✔(沿用舊的整合情境結果),之後「逐一產生」略過 Main 就合併 | LLM 重新產生開始前就讓**後面所有 POU 失效**(之後失敗或停止也維持);既有程式碼驗證時若程式碼被改動(去掉重寫的已驗證 POU)同樣處理;「逐一產生」改為從第一個未驗證的 POU 起**後面全部重跑** |
| #93 r4898953769 | 取消「記住程式碼草稿」只清掉編輯器草稿,已存的工作區(需求 / 程式碼 / 情境)要等下一次工作區變更才覆寫,重新整理仍會還原 | 勾選變更時**立即**覆寫(只留模式);載入時設定為關閉就不還原、並清掉殘留內容 |
| #93 r4898953771 | 驗證最後一個(既有程式碼)POU 時按「停止」被忽略:驗證請求沒有中止訊號、迴圈只在每個 POU 開始前檢查,回應到了就自動合併、覆蓋編輯器與測試頁情境 | `api()` 可帶 AbortSignal,驗證 / 一次性產生 / 自動合併都傳入;迴圈結束後、合併前再檢查一次 |
| #93 r4898953773 | 刪除 POU 或清空工作區後,它的時間軸仍在;按「套用」時 `wsApply()` 找不到 POU,落到單一程式的套用,整個編輯器被換成那一個 POU | 工作區時間軸只能套用到它的 POU:POU 已刪除 → 提示;不在工作區模式 → 提示切回;都不覆蓋編輯器 |
| #92 r4897753187 | FB 介面宣告用到區域常數(`VAR CONSTANT N`、`VAR_INPUT a : ARRAY[1..N]`)時,單元測試外殼只複製介面區段,`unknown variable N` | 外殼與介面都帶上介面宣告用到的 `VAR CONSTANT` 區段(常數初值再引用的常數也一併帶上,依原始順序;沒用到的不帶) |
| #92 r4897753192 | LLM 回答沒有 POU 標頭(只有 `VAR_OUTPUT … END_VAR` + 敘述)時切分失敗,`_select` 不回報缺少目標;checker 接受無標頭程式 → 0 輪就「通過」,工作區則在合併時丟例外 | 切分失敗時(去掉註解後)找不到目標 POU 標頭 → 缺少目標 POU 的 error 回饋修正;有標頭但切不開才交給 check 報語法錯誤 |
| #92 r4897753195 | POU 相依把所有識別字都算進去:FB 的區域變數 `main` 與 PROGRAM `Main` 同名形成假循環,normalize 無法把 FB 排到前面,SCL 匯出 `Main_FB` 先引用 `FB_Test` 後定義 | 相依只看真正的引用:排除區域宣告的變數與 STRUCT 欄位、成員存取 `x.name`、呼叫的具名參數 `name :=` / `name =>` |

### 測試
- `tests/test_e8_review.py`(12 項):常數(FB 陣列參數、常數連鎖、FUNCTION、verify_pou)、無標頭回答(_select、generate_pou 修正 1 輪、工作區結構化失敗、verify_pou)、
  相依(區域變數與 PROGRAM 同名 → normalize / SCL / merge 順序正確;具名參數、成員、STRUCT 欄位不算相依;既有範例 normalize 原文不變)、頁面含修正程式。
  **以修正前的 `workspace.py` 執行:10 項失敗**(其餘 2 項為既有範例不變的稽核與頁面檢查)。
- `tests/ui_e8b.js` 新增 E8BUI-33–39(共 41 項)。**以修正前的頁面執行:新增 7 項全部失敗**(例:修正前按停止後仍「合併 86 行」、
  再按逐一產生「本次處理 0 個」略過 Main),修正後 41/41。
- 自我審查另補兩處:驗證被「停止」時,該 POU 的時間軸標示「■ 已停止」(原本點分頁仍顯示上一次的「驗證通過」;第一輪前就停止時時間軸也保留標頭);
  判斷驗證是否改動了程式碼時忽略前後空白(只差結尾換行不讓後面的 POU 失效)。
- 全專案回歸:單元測試 1161 項通過(6 項略過 = 本機未建置 matiec 的交叉驗證);**UI E2E 32 套 588/588**;題庫 30/30;
  範例 28 支 + 8 情境 + 1 個工作區,失敗 0。上述兩處補強後再跑 `ui_e8b` 41/41,以及產生流程相關的 `ui_m40`、`ui_e5`、`ui_e2e`、`ui_d2b`、`ui_c4`、`ui_e1`、`ui_d2` 全過。
- 截圖:`docs/screenshots/e8b/08_ws_regen_invalidates.png`(重新產生 FB 時 Main 立即回到未驗證)、`09_ws_stop_no_merge.png`(驗證中停止:不合併、時間軸「已停止」)。

