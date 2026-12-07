# Roadmap(每個里程碑 ≤ 2 小時)

## 📌 v1.0 衝刺計畫(2026-11-28 起;每次排程先讀這裡,選下一個未完成項目,完成後打勾)
**凍結規則**:v1.0 前不做新的冷門語法特性(STRUCT 欄位為 ARRAY OF STRUCT、`ARRAY[*]`、外部讀取 `fb.arr[i]`、新匯出格式細節等),
一律放「v1.1 backlog」;只有題庫或交叉驗證實際需要時才做。發現的既有缺陷可當作當次項目修正。階段提早完成就直接進入下一階段。
**結案條件**:階段 D 完成並打 tag v1.0.0 → 寫 `docs/status_report_final.md`、標記「🏁 v1.0 結案」;或到 2026-12-12(台北時間)不論進度只做收尾並標記「🏁 結案」;
或連續 3 次排程因外部阻擋沒有可合併進展 → 寫明原因並標記「⏸ 暫停」。

### 階段 A 標準函式庫與正確性稽核(預計 11/28–11/30)
- [x] A1 `docs/stdlib_coverage.md`:對照 IEC 61131-3 第 3 版標準函式/標準 FB 表逐項標示(2026-11-28;`tools/stdlib_probe.py` 自動探測 112 項:OK 60 / 結果錯誤 7 / 未支援 45 = 53%)
- [x] A2 補齊缺口(拆兩次):
  - [x] A2a 依型別寬度的 SHL/SHR/ROL/ROR 與 AND/OR/XOR/NOT(含中間值)、`BOOL_TO_STRING`、MUX、MOVE、EXPT、MID/FIND/INSERT/DELETE/REPLACE、多引數 CONCAT、`STRING(n)`、`STRING_TO_*`、BCD、`TRUNC_xxx`、CODESYS `TO_xxx`、函式形式 ADD/GT/AND…(2026-11-29;覆蓋率 60 → 97/112 = 87%,WRONG 7 → 0;`tests/test_a2a.py` 31 項、`tests/ui_a2a.js` 11 項、`docs/test_report_A2a.md`)
  - [x] A2b TIME/LTIME/TOD/DATE/DT 常數、型別與運算函式(`ADD_TOD_TIME`、`SUB_DT_DT`、`CONCAT_DATE_TOD`、`DT_TO_TOD`…)、`TIME_TO_STRING` 改為 `T#1s500ms` 格式(原輸出毫秒數字)、`T#-22h30m` 負號作用於整個時間(原只作用於第一段)、型別化計數器 `CTU_DINT`/`CTD_UDINT`…、`LTON`/`TON_LTIME`、`WSTRING`/`CHAR`;profile/方言/匯出(PLCopen TOD/DATE/DT、Sysmac 型別名稱、L5X/GX 明確拒絕)、情境與 `--set` 可寫 `TOD#08:00:00`、I/O 面板 IEC 格式顯示(2026-11-30;覆蓋率 97 → **112/112 = 100%**;`tests/test_a2b.py` 32 項、`tests/ui_a2b.js` 11 項、`docs/test_report_A2b.md`;profile 型別差異**待實機**)
  - 每個函式至少一個邊界值測試,檢查器與方言警告同步更新;`tests/test_stdlib_probe.py` 的 `BASELINE_OK` 隨之調高
- [x] A3 GitHub Actions CI(unittest + PLCopen XSD 驗證;無法啟動就略過、改自我審查);README「目前狀態」改為實際狀態(2026-12-01;`.github/workflows/ci.yml`:Python 3.10/3.12 單元測試 + `tools/ci_examples.py`(23 範例 check + TC6 XSD、3 情境)+ stdlib 探測 + UI E2E(a2a/a2b);本機 3.10/3.11 皆 634 項通過;`tests/test_a3_ci.py` 6 項、`docs/test_report_A3.md`)
- 完成目標:常用標準函式與 FB 覆蓋率 ≥ 95%,ROL/ROR 等寬度錯誤修正並有回歸測試

### 階段 B 獨立參考實作交叉驗證(預計 12/1–12/3,替代目前無法進行的實機驗證)
- [x] B1 嘗試在雲端建置 matiec(iec2c → C → gcc)或 rusty;一次排程內建不起來就記錄原因,改用手算期望值對照表(2026-12-02;`tools/build_matiec.sh` 建置成功,固定 commit `dd35fae`,約 30 秒;`docs/test_report_B1.md`)
- [x] B2 `tests/differential/`:同一支 ST + 同一組輸入序列,逐掃描週期比對虛擬 PLC 與參考實作輸出(2026-12-02;`runner.py` + 第一批 13 支、`tests/test_differential.py` 9 項、CI `differential` job;抓到並修正 B-F1 標準 FB 未知參數靜默接受(CTU `RESET`)、B-F2 CTUD 同時上升緣;已知差異 KD1–KD5 見 `docs/differential_report.md`,**待實機**)
- [x] B3 ≥ 40 支程式(四則運算、溢位、型別轉換、計時器、計數器、邊緣偵測、字串、陣列、STRUCT、自訂 FB)結果一致;不一致逐一判定並寫入 `docs/differential_report.md`(2026-12-03;共 **47 支**:40 支完全一致、7 支含已判定差異;新增 `cases_more.py` 34 支;修正 B-F3 SR/RS 的 IEC 參數名 `S1/R`、`S/R1` 被拒絕、B-F4 TON 執行中調大 PT 使 Q 掉回、B-F5 REAL 改為 IEEE 單精度儲存;新增已知差異 KD6 `DINT_TO_TIME` 秒 vs 毫秒、KD7 TIME 解析度、KD9 整數中間值寬度(**待實機**);matiec 缺陷 M-D1 `TIME * 負數`;`tests/test_b3.py` 11 項、`docs/test_report_B3.md`)

### 階段 C 實務工控題庫(預計 12/4–12/8)
- [x] C1 `tests/benchmark/` 架構 + 前 10 題(需求文字、點位表 CSV、情境 JSON 含互鎖/安全逐週期檢查、參考解 .st)(2026-12-04;`plc_st/benchmark.py` 載入/驗證 + `python -m plc_st bench`、CI 步驟;情境新增 `invariants`(每掃描週期求值的 ST 布林運算式)與 `observe`(步驟期間須出現的值);BM-01–BM-10 參考解全部通過點位表一致性、check、情境、5/5 廠牌匯出(TC6 XSD);修正既有缺陷:點位表註解含半形逗號未加引號時 `parse_tags` 崩潰(AttributeError)→ 明確錯誤;UI 情境頁顯示「⚠ 名稱 違反 @第 n 週期」、observe 結果、🛡 標記與全域不變式數;`tests/test_c1.py` 20 項(含 7 個故意寫錯的解答必須被抓到)、`tests/ui_c1.js` 11 項、`docs/test_report_C1.md`)
- [x] C2 第 11–20 題(2026-12-05;BM-11 批次配料、BM-12 混合槽、BM-13 三層電梯、BM-14 溫控回差+超溫栓鎖、BM-15 PI 抗飽和、BM-16 SFC 氣壓缸步進、BM-17 洗車機、BM-18 自動門防夾、BM-19 空壓機輪替、BM-20 包裝計數;20/20 通過 check + 情境 + 5/5 匯出;題庫參考解併入 matiec 交叉驗證 `cases_bench.py`(67 支,題庫 20/20 一致);發現並修正可攜性缺陷 C-P1–C-P3:`step`/`integral` 等 IEC 關鍵字與 OpenPLC 標準庫 FB 名稱當變數 matiec 編譯失敗卻無警告 → 檢查器新增警告;`tests/test_c2.py` 15 項(10 個變異解全被抓出)、`tests/ui_c2.js` 9 項、`docs/test_report_C2.md`)
  - [x] C2b PR #69 審查修正(2026-12-06):BM-11 重量跳過 B 目標時 B 閥多開一週期 → 閥門以重量把關;BM-20 推箱中 reset 脈衝結束後箱數又變 1 → `box_pending`;兩題情境補邊界步驟、3 個回歸變異測試(`docs/test_report_C2.md` C2b)
- [x] C3 第 21–30 題(2026-12-06;BM-21 集水井雙泵交替、BM-22 秤重分級、BM-23 三色塔燈、BM-24 二段速輸送帶、BM-25 收捲張力、BM-26 加藥定比、BM-27 CIP 清洗(暫停式累計計時)、BM-28 旋轉分度台、BM-29 照明時段(TOD 跨午夜)、BM-30 運轉時數累計(RETAIN);30/30 通過 check + 情境 + ≥3 種匯出(29 題 5/5、BM-29 TOD 3/3,L5X/GX 明確拒絕);matiec 交叉驗證 77 支(題庫 30 支:28 完全一致、BM-27/30 差異經修正版 matiec 證明全部來自 **matiec 缺陷 M-D5**「TIME 加總剛好整秒未正規化,`T#500ms + T#500ms >= T#1s` 為 FALSE」,OpenPLC 同樣受影響);交叉驗證工具支援 TOD 字串輸入、比對 RETAIN 點位、`matiec_fix` 修正版比對;`f_edge` 警告訊息改為 edge-detection qualifier;`tests/test_c3.py` 19 項(13 個變異解全被抓出)、`tests/ui_c3.js` 12 項、`docs/test_report_C3.md`)
- [x] C4 30 題全部通過 check + 情境 + ≥3 種廠牌匯出(PLCopen TC6 XSD 通過);併入 `eval`(14 → 44 題)(2026-12-06;`eval --suite all|tc|bench`,題庫為盲測(情境與逐週期安全不變式不放進 prompt、不回饋),報告新增分組通過率、題庫未通過分類(含安全不變式、「僅晚 1 週期」診斷);API 失敗記為 ERROR 並顯示服務端說明(`LLMError`)。**真實評測**(OpenAI,每題 1 次):gpt-5-mini **31/44**(TC 11/14、BM 20/30)、gpt-4.1-mini **18/44**(TC 9/14、BM 9/30;三次執行 21/25/18,單次誤差約 ±4 題),見 `docs/eval_report_20261206_openai.md`;Gemini 金鑰 HTTP 402 額度用完未跑。評測發現並修正工具缺陷:**C4-F1** `T#5S` 等大寫時間單位被誤判語法錯誤(IEC 合法、matiec 接受;修正前 gpt-4.1-mini 7 題被誤判、修正輪還被誤導成 `T0S`)、C4-F2–F5 `END_CONSTANT`/缺 END_VAR/程式中段 VAR/`VAR_CONSTANT`/SCL `BEGIN` 錯誤訊息改為可修正的說明;UI:產生失敗時時間軸卡在「進行中」、狀態列檢查數不隨產生更新;`tests/test_c4.py` 31 項、`tests/ui_c4.js` 11 項(本機假 LLM 端點)、交叉驗證 78 支、單元 744 項、`docs/test_report_C4.md`)

### 階段 D v1.0 發布收尾(預計 12/9–12/11)
- [ ] D1 `pyproject.toml`(`pip install .` → `plc-st` 指令)、Dockerfile(serve)
- [ ] D2 `docs/user_manual.md`:需求 → 產生 → 模擬 → 情境測試 → 匯出 完整操作手冊(附截圖)
- [ ] D3 `docs/hardware_validation_checklist.md`:彙整 todo.md 所有「待實機」項目為可勾選清單(廠牌/版本、匯入步驟、預期結果、範例檔)
- [ ] D4 全專案回歸(單元 + 全部 UI E2E + 題庫 + 交叉驗證)→ `docs/test_report_v1.0.md`,tag `v1.0.0` + GitHub Release

**下一步**:階段 C 完成(4/4),進入階段 D。D1 `pyproject.toml`(`pip install .` → `plc-st` 指令,`plc_st/web`、`plc_st/schemas` 等資料檔要打包;題庫 `tests/benchmark/tasks/` 目前在套件外,安裝版 `eval --suite bench` 會沒有題目 → 考慮搬進 `plc_st/benchmark_tasks/` 或以 package data 一併安裝)、Dockerfile(`serve` 需改聽 0.0.0.0 選項,目前僅 127.0.0.1)。之後 D2 操作手冊、D3 實機驗證清單、D4 全專案回歸與 v1.0.0 tag。C4 評測發現、可在 D 階段順手修的小缺陷:① 語法錯誤一次只回報第一個,修正迴圈每輪只能修一個(gpt-5-mini BM-19 同時有巢狀註解、`VAR_CONSTANT`、`VAR_RETAIN`,2 輪用完)→ 對已知 LLM 常見錯誤寫法整份掃描一次列出;② 巢狀註解 `(* (* *) *)` 維持報錯(matiec 預設與多數 PLC 不支援),但訊息 `expected := or ( after still` 應改為「不支援巢狀註解」。

## 📌 v1.1 規劃:實體 PLC 機型與模組(使用者 2026-12-07 提出)
**目標**:介面可選擇實際的 CPU 型號與 I/O 擴充模組,顯示機架示意圖;模擬時每個通道燈號跟著變數動作,位址依模組自動配置並與點位表交叉檢查,讓「模擬 → 上傳實機」更接近現場。
**排程位置**:v1.0.0 發布後(v1.0 剩 D1–D4,約 5 次排程剛好排到 12/11;提前做會延後發布)。目前排程到 2026-12-12 結案,v1.1 需要新的排程指示。
**使用者方向(2026-12-07)**:主要機型為 **Siemens S7-1200 / S7-1500**;模組外觀用 **Blender** 建模算圖以求真實細緻。
原型已完成並經使用者檢視:`prototypes/s7_1200/`(`bpy` 無頭 Cycles 程式化建模 CPU 1214C + SM 1221/1222/1231、照片風格算圖、
介面用正視圖「全滅/全亮」兩張 + 68 顆 LED 像素座標,示範頁以虛擬 PLC 實際軌跡驅動燈號)。正式版沿用此做法。
**原則**:機架與模組為自行建模的示意外觀(標「示意圖」),**不使用廠商產品照片或商標**;型錄數字(點數、位址範圍、類比原始值範圍)註明來源型錄與版本,未經實機確認的標「待實機」;
不做硬體組態檔匯出(TIA 裝置組態、GX Works3 模組組態等格式封閉、無法驗證)。
**待使用者確認**:實驗室實際使用的 S7-1200 / S7-1500 CPU 與模組型號(例:CPU 1214C/1215C、CPU 1511-1 PN/1513-1 PN、SM 1221/1222/1231/1232、S7-1500 DI/DQ/AI 模組);
其他廠牌暫不建模(維持文字型錄)。

- [ ] H0 Blender 模型庫:把原型整理成可重用的模組產生器(每個型號一組參數:寬度、燈號排列、端子標示),S7-1200(CPU 1211C/1212C/1214C/1215C、SM 12xx)與
  S7-1500(CPU 151x 含前面板顯示器、35 mm 模組、U 形連接器、前連接器)各自算出正視圖 + LED 座標;`tools/blender/` + 算圖產物納入 `plc_st/web/hw/`(WebP)
- [ ] H1 硬體型錄:`plc_st/hardware/` 資料檔(CPU:廠牌、型號、對應 profile、內建 I/O 點數與位址起點、可接模組數;模組:類型、通道數、位址大小、類比訊號與原始值範圍、來源型錄)+ 資料一致性測試(通道數、位址不重疊、profile 存在)
- [ ] H2 機架組態與位址配置:組態 JSON(CPU + 各槽模組)→ 依廠牌規則自動配置位址(S7 位元組定址、MELSEC X/Y、Logix `Local:槽:I.Data`、Omron 單元變數、CODESYS %IX/%QX)→ 與點位表交叉檢查(點數超出、位址不存在、類比點接到數位通道、型別不符),檢查器警告;CLI `hw`
- [ ] H3 UI 機架視圖:Blender 正視圖拼接機架(CPU + 模組;熄燈圖為底、亮的 LED 從亮燈圖貼上 + 光暈,做法同原型),通道 LED 綁定變數、點輸入通道可切換、輸出隨模擬亮滅、類比通道顯示原始值/工程值;CPU 的 RUN / STOP / ERR 燈對應模擬執行 / 暫停 / 執行期錯誤;手機寬度可橫向捲動
- [ ] H4 類比模組換算:原始值 ⇄ 工程值、情境可寫原始值或工程值、超量程與 4–20 mA 斷線模擬(各廠牌數值依型錄,待實機)
- [ ] H5 匯出整合:標籤表匯出(M38/M39)改用模組實際位址、L5X ALIAS 依實際槽位;機架組態摘要併入實機驗證清單
- [ ] H6 E2E + 截圖 + 使用手冊「選擇機型與模組」章節

## 已完成里程碑
- M1 ST 解譯核心:lexer/parser/interpreter、掃描週期、TON/TOF/CTU/R_TRIG/F_TRIG ✅
- M2 虛擬 PLC CLI + 點位表格(CSV)匯入/強制值/trace ✅
- M3 廠牌 profile:型別支援/溢位行為(iec、codesys、siemens、rockwell、mitsubishi、omron、strict、saturate;為近似模擬)✅
- M4 靜態檢查/驗證器(未宣告變數、型別不符、輸入被寫入、FB 呼叫)✅;廠牌方言警告(M4b ✅)
- M5 LLM provider 抽象(Gemini/GPT/Claude/Ollama,HTTP,stdlib)+ prompt 模板 ✅
- M6 RAG:文件切塊、TF-IDF 向量庫(可替換 embedding 為後續)、檢索注入 prompt ✅
- M7 ✅ 產生→驗證→自動修正迴圈
- M8 ✅ 測試情境腳本(輸入時序+預期輸出)自動驗證(`test` 指令)
- M9 ✅ generate 整合情境驗證(`--scenario`)
- M10 ✅ PDF/docx 讀取
- M11 ✅ Web UI(`serve` 指令:輸入方式、設定、RAG、虛擬 PLC 面板、波形、情境測試)
- M12 ✅ 匯出:PLCopen XML、Siemens SCL(`export` 指令 + UI)
- M13 ✅ 可替換 embedding;Rockwell L5X 匯出
- M14 ✅ Mitsubishi GX Works3 匯出;Web UI embedder 選項
- M15 ✅ Omron 匯出;README 補完
- M16 ✅ CTUD 計數器、標準函式擴充(位移、取整、字串)
- M17 ✅ ARRAY 一維陣列(解譯/檢查/PLCopen 匯出)
- M18 ✅ 使用者自訂 FUNCTION / FUNCTION_BLOCK(解譯/檢查;僅 st 格式匯出)
- M18b ✅ PLCopen XML 以 TC6 XSD 驗證;修正陣列初值與 STRING 型別
- M19 ✅ STRUCT / TYPE(巢狀、初始化、欄位存取;僅 st 格式匯出)
- M20 ✅ VAR_IN_OUT 寫回、函式陳述式呼叫
- M21 ✅ 多維陣列(解譯/檢查/PLCopen 匯出)
- M22 ✅ STRUCT 整體賦值(解譯/檢查)
- M23 ✅ ARRAY OF STRUCT(解譯/檢查)
- M24 ✅ ARRAY OF STRUCT 初始值、元素整體賦值
- M25 ✅ STRUCT PLCopen dataType 匯出(TC6 XSD 驗證)
- M26 ✅ STRUCT → Siemens SCL UDT 匯出
- M27 ✅ STRUCT → Rockwell L5X UDT 匯出
- M28 ✅ STRUCT 內含 ARRAY 欄位(解譯/檢查)
- M29 ✅ PR #31/#32 審查意見修正(L5X 匯出健全性、陣列寫入/初值);Dimensions 分隔符待實機確認
- UI1–UI7 Web UI 改版(UI1–UI7 ✅):單一畫面 + 頁籤 + 常駐狀態列 + 視覺系統 + 程式碼編輯器,見 `docs/ui_redesign_plan.md`
- M30 ✅ LLM 評測工具(`eval`)、Logix 方言對應、計時器邊緣時序修正
- M31 ✅ 檢查器補合法 IEC 語法(型別前綴/進位常數、TIME 轉換、陣列重複初值)+ 評測保存每輪程式碼
- M32 ✅ EXIT 位置、字串 $ 跳脫、REAL→INT 捨入
- M33 ✅ 自訂 FUNCTION / FUNCTION_BLOCK 匯出 PLCopen XML(TC6 XSD 驗證)與 Siemens SCL(FC/FB/OB)
- M34 ✅ VAR CONSTANT / RETAIN / VAR_TEMP、直接位址 AT %I/%Q/%M(解譯/檢查/方言/六種匯出)、點位表位址欄、斷電重啟模擬
- M35 ✅ 自訂 FUNCTION_BLOCK → Rockwell L5X Add-On Instruction(參數/區域標籤/巢狀 AOI、IEC 呼叫改寫為 Logix AOI 呼叫)
- M36 ✅ 整個陣列傳入 VAR_IN_OUT / VAR_INPUT、陣列整體賦值(L5X 轉 COP)、初值超出型別範圍的靜態檢查
- M37 ✅ 虛擬 PLC 直接位址共用記憶體(重疊位址同步、依廠牌位元組順序)、部分重疊才警告、UI ⇄ 標記;M37b 修正同位址 REAL 精度、陣列重疊警告
- M38 ✅ 點位表 → 各廠牌標籤表(TIA PLC 變數 xlsx、Studio 5000 標籤 CSV、GX Works3 全域標籤、Sysmac 全域變數、CODESYS GVL)、TIA 自動配置位址
- M39 ✅ 點位表匯出依廠牌換算位址(IEC word 編號 ⇄ S7 位元組)、TIA 自動配置避讓修正、Studio 5000 ALIAS(本機 I/O 槽號)
- UI8 ✅ 寬螢幕(≥1600px)雙頁籤:右側同時顯示兩個頁籤(例:模擬 + 測試),右欄指定/對調/記憶
- M40 ✅ 產生流程串流顯示(NDJSON 逐輪事件、進行中列、可停止、舊 API 後援)
- M41 ✅ ARRAY OF STRUCT 且 STRUCT 含 ARRAY 欄位(`a[i].f[j]`、元素初值/整體複製、陣列欄位整體讀寫與 VAR_IN_OUT 寫回)
- M42 ✅ TYPE STRUCT 匯出 GX Works3 / Sysmac Studio(結構體定義表、GX 結構體標籤初值逐一成員展開)
- M43 ✅ `VAR_GLOBAL` / `VAR_EXTERNAL`(頂層 GVL / PROGRAM 內全域、FB/函式共用、檢查器與方言提示、PLCopen globalVars / externalVars 匯出)
- M43b ✅ PR #60 審查修正(常數界限求值、EXTERNAL CONSTANT 綁定、PLCopen 全域常數、FB 內全域 STRUCT 複製、位址全域初始化順序)
