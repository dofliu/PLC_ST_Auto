# 測試報告 E10(U7):現場電氣 / 接線假設檢核卡

日期:2026-12-13

來源:
- **U7**(使用者建議 P2)安全假設檢核卡:把程式中的假設註解抽出,在產生結果區顯示「⚠️ 現場電氣 / 接線假設確認」
  (停止鈕 NO / NC、換相死區…),逐項勾選確認後才建議匯出。
- 背景(使用者實測回饋 2):單軸簡化版通過「靜態檢查 0 錯 / 0 警告」與「10/10 情境」,工程師逐行審查仍判定不能上機。
  接線前提寫錯(例:程式以為停止鈕是常開、現場接常閉)時,靜態檢查、模擬與情境測試**都抓不到** —— 情境裡的 TRUE / FALSE 也是依同一個假設寫的。

完成條件(todo.md 階段 E10):從程式註解抽出現場假設(`(* Assumptions: … *)`、`(* 假設:… *)`、`ASSUME` 等,每條一項),
在產生結果區與「匯出」頁顯示「⚠️ 現場電氣 / 接線假設確認」卡,逐項勾選確認後才建議匯出(未全部確認時匯出卡片提示、不阻擋;
程式內容改變時重新確認,依程式記住勾選);system prompt 要求 LLM 在檔頭以固定格式列出假設(只要求列出、不改寫程式);
範例 SOP 的 `sop_conveyor.st` 補假設註解當示範;單元 + UI E2E + 截圖 + 手冊。

## 實作內容

### 假設抽取(新增 `plc_st/assumptions.py`)
與 lexer 同一套 token 規則找註解(字串內的 `(*`、`//` 不算;無法辨識的字元略過,語法錯誤的程式也能抽取),再依下列規則抽出項目:

| 寫法 | 結果 |
|---|---|
| `(* ASSUMPTIONS:` 換行 `- …` 換行 `*)`(**system prompt 要求的固定格式**) | 每個項目一項;縮排比項目符號深的下一行接在同一項後面 |
| `(* Assumption: sensor is PNP *)`、`(* Assumptions — x *)`、`(* ASSUMPTIONS (confirm on site): x *)` | 標題後同一行的文字一項;同一個註解內換行接續 |
| `// ASSUME conveyor speed sensor is PNP`、`(* Assumed the valve is closed *)` | 動詞開頭(Assume / Assumes / Assumed)沒有冒號 → 保留整句 |
| `(* 現場假設:` / `(* 假設:…` / `假定:` / `前提條件`(單獨一行) | 中文標題**須接冒號或單獨一行**;`(* 假設溫度過高則停機 *)`(「如果」的意思)不算 |
| 連續的 `//` 註解、每行一個 `(* … *)` 的橫幅 | 合併成一段;另一個獨立的 `(* … *)` 不會被當成上一句的續行 |
| 檔頭說明區塊中的 `Assumptions:` / `現場假設:` 小節 | 到空白行、另一個「標籤:」(`Inputs:`、`Author: X` 這類非項目行)或非項目文字為止 |
| 項目符號 | `-` `*` `•` `·` `+` `1.` `1)` `(1)` `a)` `①`,`- [ ]` 核取框;JavaDoc 式左側 `*` 欄自動去掉;沒有項目符號時每個非空行一項(空行結束) |

項目文字壓縮空白、去掉尾端裝飾;中日韓文字續行不插空白(「開關,」+「在抵達」→「開關,在抵達」);重複項目(不分大小寫)只列一次;
單項超過 400 字截斷。每項附**行號**(項目開始的那一行)。

### 勾選記憶(依程式記住)
`summary(src)` → `{items: [{text, line, key}], logic, count}`:
- `logic`:`lexer.scan()` 的 token(不含註解與空白;識別字、關鍵字轉大寫;字串內容保留大小寫)的 SHA-1 前 16 碼;tokenize 失敗時退回「去掉註解、壓縮空白」的文字。
- `key` = SHA-1(`logic` + 正規化的項目文字)前 16 碼。UI 把已確認的 key 存在 `localStorage plcst.asm`(最多 500 筆)。

| 程式的變更 | 勾選 |
|---|---|
| 只改註解、排版、識別字大小寫 | 保留(`logic` 不變) |
| 改了某一項假設的文字 | 只有那一項要重新確認 |
| 改了程式邏輯 | **全部要重新確認**(程式可能已不再符合原本的接線) |
| 改回原本的程式 | 原本的勾選回來(依程式記住) |

### system prompt / mock / 回覆擷取(`plc_st/llm.py`)
- 原規則「If the requirement is ambiguous, state the assumption in a (* comment *).」改為固定格式(所有 Profile、單一程式與多 POU 工作區都有):
  ```
  - Start the code with the field wiring / electrical assumptions the program relies on, one per line, exactly in this form:
    (* ASSUMPTIONS:
       - <assumption>
    *)
    Cover what applies: NO/NC wiring of push buttons and switches (what TRUE means), E-stop / safety circuit, sensor type and
    polarity (PNP/NPN, TRUE = detected), changeover / interlock dead time, actuator feedback, analog range and units, and anything
    assumed because the requirement is ambiguous. The list only documents the program as written; never change the logic because of it.
  ```
  範例項目寫 `<assumption>` 而不是具體內容,避免 LLM 照抄(例如每支程式都寫「停止鈕常閉」卻與程式邏輯不符)。
- **mock provider** 依它產生的自保持邏輯列出 3 項假設(停止鈕常開、TRUE = 按下 → `AND NOT stop`;接觸器無回授),初稿與修正輪相同
  (時間軸差異仍是 `+1 −0`),離線即可示範整個流程。
- `extract_st`:LLM 沒有用程式碼區塊回答時,原本從第一個 POU 關鍵字開始擷取,檔頭的假設清單會遺失 → 緊接在第一個 POU 前、含假設標題的
  `(* … *)` 一併保留(一般註解維持原行為)。

### 匯出檔帶著假設(`plc_st/export.py` `_carry_assumptions`)
開發時發現(既有行為):**PLCopen / SCL / L5X / GX Works3 / Sysmac 匯出都不保留 PROGRAM 之前的註解**(SCL 保留宣告區與本體原文;
其他四種只保留 POU 本體原文,宣告區註解也遺失)。固定格式把假設寫在檔頭,匯出後在 TIA Portal / Studio 5000 等工程軟體就看不到了。
→ 匯出這五種格式時,把會遺失位置上的假設(檔頭、POU 之間;SCL 以外另含宣告區)整理成一段註解,放在 **PROGRAM 本體開頭**:
```
(* ASSUMPTIONS (field wiring / electrical; confirm on site before commissioning):
   - 停止按鈕為常閉(NC)接線:未按 = TRUE,按下或斷線 = FALSE → 全線依序停止
   ...
*)
```
- 寫在本體內的假設註解原樣保留、不重複 → 每種格式每項**恰好出現一次**;FB 前面的假設也放進 PROGRAM 本體(主程式一處看全部)。
- 項目內的 `(*` / `*)`(`//` 註解可能含有)拆開成 `( *` / `* )`,不會提早結束註解。
- **沒有假設的程式原文不變**(`_carry_assumptions(src) is src`),既有程式的匯出輸出完全相同;純 ST 格式保留整份原文,不需要。

### Web API / UI(`plc_st/web.py`、`plc_st/web/index.html`)
- `POST /api/assumptions {code}` → `{items, logic, count}`(空程式回傳 0 項;`code` 不是字串 → 400)。
- **「產生」頁**:「LLM 產生」卡片與「產生流程」之間的檢核卡 —— 產生完成(含多 POU 工作區合併)後,或編輯器程式中有假設時顯示。
- **「匯出」頁**:匯出卡片上方的檢核卡(沒有假設時顯示「未列出」與 `(* ASSUMPTIONS: - … *)` 寫法提示)。
- 兩處是同一份勾選:每項有勾選框、假設內容、「第 N 行」(點擊跳到該行);右上角「已確認 n / 總數」徽章;已確認的列淡綠底;
  全部確認後卡片左緣變綠、「✔ 現場假設已全部確認」;「清除勾選」只清目前這支程式。
- **未全部確認**:檢核卡「⚠ 尚有 n 項未確認 — 建議全部確認後再匯出(不阻擋匯出)」、每張可匯出的卡片「⚠ 尚有 n 項現場假設未確認 · 建議確認後再匯出」、
  按「下載」照常下載並以警告 toast 提醒。
- 編輯器內容變更(輸入、載入檔案、產生、套用)後 0.6 s 重新抽取;「設定 → 清除介面記憶」一併清除勾選。

### CLI(`plc_st/cli.py`)
- `plc-st assumptions prog.st`:`現場電氣 / 接線假設 6 項(上機前請逐項到現場確認接線與設定):` + 每項 `[ ] 第 N 行  …`;沒有時說明寫法;`--json`;一律 exit 0。
- `plc-st export`:程式有假設時在 stderr 印 `info: 程式列出 6 項現場電氣 / 接線假設,匯入實機前請逐項確認(plc-st assumptions …)`(不影響輸出與 exit code)。

### 範例
`examples/sop_conveyor.st` 檔頭說明區塊加「現場假設(上機前逐項到現場確認;Web UI 匯出頁可逐項勾選):」小節 6 項
(啟動 / 復歸常開、停止常閉、急停由安全繼電器切斷、過載常閉、堵料光電遮光動作與 PNP / NPN、接觸器無回授),內容與程式邏輯一致;
`check` 0 錯、SOP 情境 27/27、CASE 8/8 不變。

## 驗證

### 真實 LLM 輸出稽核(repo 內既有的真實輸出,不需金鑰)
| 資料 | 程式 | 含假設註解 | 抽出項目 | 核對 |
|---|---|---|---|---|
| `tests/llm_eval_golden/`(2026-11-09 `claude-sonnet-5-5` 實際輸出;TC-09 / TC-14 為手寫,不計) | 12 | **12(100%)** | 34 | 全部是 `(* Assumptions:` 區塊,含多行續行(TC-02「…If a normally closed stop button is used, invert it at the input mapping.」接成一項) |
| `docs/eval_20261206/`(gpt-5-mini、gpt-4.1-mini,舊 prompt) | 203 | 81(39.9%) | 166(不重複 94) | 94 項逐一人工核對:都來自明確的 `Assumption(s)` / `Assume` / `假設:` / `假定:` 標題,**0 誤判** |

- 稽核時抓到並修正 1 個抽取缺陷:VAR 區內 `(* 假設:… *)` 下一行是另一個獨立註解 `(* 物理 I/O(直接對應 tag table 地址) *)`,
  原本被當成續行接進同一項 → 獨立的 `(* … *)` 不再當續行(連續 `//` 註解仍可接續,需縮排較深)。已加回歸測試。
- 舊 prompt 只寫「需求不明確時用註解說明假設」,gpt-5-mini / gpt-4.1-mini 有 40% 的程式列出假設、格式不一(英文 / 中文 / 檔頭 / VAR 行尾);
  Claude 12 支全部列出。新的固定格式規則對真實模型的遵循率**需要金鑰才能驗證**(本次排程環境沒有任何 LLM 金鑰,不以 mock 代替):
  `plc-st eval --provider openai --model gpt-5-mini --suite bench` 後以 `plc-st assumptions` 統計每支輸出的項目數。

### 誤報稽核
- `examples/`(含 `hw_validation/`、`workspace/`,共 44 支)與 30 題題庫參考解:只有刻意補上的 `examples/sop_conveyor.st`(6 項),其他 0 項。
- 沒有假設的程式 `_carry_assumptions` 回傳原物件 → PLCopen / SCL / L5X / GX Works3 / Sysmac 匯出與修改前完全相同;
  只有含假設的程式(sop_conveyor.st、tests 的 TC-01 宣告區假設)輸出多一段註解。PLCopen 輸出仍通過 TC6 v2.01 XSD。

### 單元測試 `tests/test_e10.py`(31 項)
抽取規則 11 項(固定格式與續行、單行 / 動詞句 / 限定詞、VAR 行尾、中文須冒號、連續註解與橫幅、獨立註解不接續、說明區塊小節、
項目符號與 JavaDoc 欄、非假設、去重 / 中文續行 / 截斷、語法錯誤)、記憶鍵 3 項(logic 雜湊不受註解 / 排版 / 大小寫影響、
key 隨文字與邏輯變化、註解區塊跳脫)、稽核 4 項(範例與題庫 0 誤報、sop_conveyor 6 項、Claude 12 支、OpenAI 203 段統計)、
prompt 3 項(所有 Profile 與工作區、mock 與邏輯一致且初稿 / 修正輪相同、`extract_st` 無程式碼區塊)、匯出 5 項
(6 種格式各一次 + XSD、宣告區、FB 前的假設、無假設原文不變、sop_conveyor)、Web 2 項、CLI 2 項、手冊 / README 1 項。

### UI E2E `tests/ui_e10.js`(32 項,CI 已加入)
預設程式不顯示 / 匯出頁「未列出」→ mock 產生檔頭有固定格式 → 「產生」頁 3 項、行號、警告狀態、位置 → 勾選與匯出頁同步 → 跳行 →
匯出卡片提示、未確認仍可下載並提醒 → 全部確認變綠、提示消失、下載不再提醒 → 重新整理保留 → 只改註解保留 → 改文字只清該項 →
改邏輯全部重新確認 → 改回原程式勾選回來 → 清除勾選 → sop_conveyor 中文小節 6 項(第 10–15 行)→ SCL 預覽帶入假設各一次 →
匯出卡片更新 → 無假設程式(未產生 / 產生後)→ 清除介面記憶 → 深色主題 → 手機版不水平捲動 → 無 JS 例外。

### 回歸
| 項目 | 結果 |
|---|---|
| 單元測試 | 1209 項 OK(matiec 已建置,0 略過;原 1178 + E10 31) |
| UI E2E | **34 套 667/667**(原 33 套 635 + `ui_e10.js` 32) |
| 題庫參考解 `plc-st bench` | 30/30(匯出 5/5) |
| 範例 `tools/ci_examples.py` | 29 支範例、9 個情境、1 個多 POU 工作區,失敗 0 |
| 標準函式庫 `tools/stdlib_probe.py` | 112/112 |
| 隨套件範例 `tools/build_samples.py --check` | workspace_tank.json、sop_docs.json 一致 |

UI E2E 34 套逐套結果:a2a 11、a2b 11、c1 11、c2 9、c3 12、c4 11、d1 8、d2 31、d2b 15、d3 11、e1 18、**e10 32**、e2a 15、e2b 14、
e2e 130、e3a 15、e3b 14、e4 18、e5 16、e6 19、e7 22、e8b 41、e9 47、m34 18、m35 9、m36 9、m37 7、m38 10、m39 14、m40 19、m41 8、m42 9、
m43 11、ui8 22,全部通過。mock 的第 3 項假設措辭調整(「motor drives the motor contactor coil」→「drives the contactor / relay coil」,
輸出不一定是馬達)後重啟伺服器,重跑與 mock 產生相關的 ui_e10 / ui_e2e / ui_m40 / ui_e8b / ui_e9 也全部通過,截圖為調整後版本。

## 截圖(`docs/screenshots/e10/`)
| 檔案 | 內容 |
|---|---|
| `01_gen_assumptions_card.png` | mock 產生後「產生」頁檢核卡(1 / 3 已確認) |
| `02_export_unconfirmed.png` | 「匯出」頁檢核卡 + 每張匯出卡片的未確認提示 |
| `03_export_all_confirmed.png` | 全部確認(綠色、提示消失) |
| `04_logic_changed_reconfirm.png` | 程式邏輯改變 → 0 / 3,全部重新確認 |
| `05_sop_conveyor_export.png` | 範例 sop_conveyor.st 中文檔頭小節 6 項 |
| `06_export_dark.png` | 深色主題 |
| `07_export_mobile.png` | 手機版(390 px) |

## 已知限制與後續
- 勾選只記在瀏覽器(localStorage),**不是正式的簽核紀錄**;換電腦 / 清除記憶就沒有了。是否需要「確認紀錄匯出(誰、何時、哪一版程式)」留待使用者決定(v1.1 候選)。
- 中文「假設」沒有冒號、後面直接接文字時不算(避免把「如果」的用法當成假設);手冊說明建議寫法。
- 抽取只看註解;程式沒有寫出來的假設不會出現(卡片的「未列出」提示提醒使用者仍要確認接線)。
- 真實 LLM 對新固定格式的遵循率待金鑰驗證(見上方指令)。
- F1 實機驗證清單可加一項:匯出檔中的 `ASSUMPTIONS` 註解在 TIA Portal / Studio 5000 匯入後是否保留在程式本體。
