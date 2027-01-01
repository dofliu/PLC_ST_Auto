# PLC ST Auto

[![CI](https://github.com/dofliu/PLC_ST_Auto/actions/workflows/ci.yml/badge.svg)](https://github.com/dofliu/PLC_ST_Auto/actions/workflows/ci.yml)

PLC Structured Text (IEC 61131-3 ST) 開發工具:輸入需求 → LLM(搭配 RAG)產生 ST → 虛擬 PLC 驗證 → 輸出可上傳實體 PLC 的程式碼。

**📖 操作手冊:[`docs/user_manual.md`](docs/user_manual.md)**(安裝 → 需求 → 產生 → 模擬 → 情境測試 → 匯出,附截圖與指令列對照;
依功能找章節:[功能索引](docs/user_manual.md#21-功能索引依功能找章節))
**📖 English user manual: [`docs/user_manual_en.md`](docs/user_manual_en.md)** (complete translation; `tools/manual_sync.py` and CI keep both versions in sync)

![PLC ST Studio 雙頁籤:左欄「模擬」—— 四柱同步升降平台批次回放的 S7-1200 機架燈號與釘選波形;右欄「測試」—— 21 條設備回授規則、情境 PASS 38/38、CASE 覆蓋率 100%](docs/screenshots/f1b/02_dual_sim_test.png)

> ⚠ **非安全等級(Non-Safety-Rated)控制邏輯**:本工具產生的是一般控制程式,不是安全等級程式。急停與高風險保護必須實作在
> 認證的安全 PLC / 安全繼電器(ISO 13849 / IEC 61508),主控程式中的安全條件只算功能層備援;上機前請由合格工程師逐行審查,
> 並在廠牌官方工具與實機(或 PLCSIM 等廠牌模擬器)上測試。

## 目標功能
1. 多種輸入:文字、檔案上傳、點位表格(CSV)
2. RAG:外部文件向量庫,降低幻覺
3. LLM:Gemini / GPT / Claude / Ollama 可設定
4. 虛擬 PLC:載入 ST 後以掃描週期模擬執行
5. 多廠牌模擬 profile(Siemens / Rockwell / Mitsubishi / CODESYS / Omron …)
6. 排程開發:見 `roadmap.md`、`todo.md`

## 目前狀態(2027-01-01)
**v1.0.0 已於 2027-01-01 經使用者確認後發布**:下載與安裝檔見 [GitHub Releases](https://github.com/dofliu/PLC_ST_Auto/releases/tag/v1.0.0);完成內容、還沒驗證的部分與下一步見 [結案報告](docs/status_report_final.md)。
**各廠牌實機匯入都還沒有驗證**,上機前請先照 [`docs/hardware_validation_checklist.md`](docs/hardware_validation_checklist.md) 確認。
- **完整功能測試報告**:[`docs/test_report_v1.0.md`](docs/test_report_v1.0.md) —— 功能驗收 88 個案例(附標註截圖)全部通過;探索性測試與發布前審查找到並修正 116 項缺陷(最後 12 項見 [`docs/test_report_F2f.md`](docs/test_report_F2f.md))。
- **實際案例驗收**:[`docs/test_report_cases.md`](docs/test_report_cases.md) —— 五個全新案例(隧道通風、食品殺菌釜、冷凍庫、射出機取出手臂、食品廠廢水處理)由真實 LLM 從需求跑到匯出;`gemini-2.5-pro` 五題全過,其他模型寫錯的程式都被情境或保留情境擋下。`claude-sonnet-5-5` 五題都一次通過(2026-12-27 補測)。
- 測試:單元測試 2001 項通過(Python 3.10–3.13);GitHub Actions CI 執行單元測試、範例 check + PLCopen XSD + 情境、題庫、58 套 UI E2E(Playwright)、
  打包(wheel 安裝 + Docker),以及與開源編譯器 matiec 的逐掃描週期交叉驗證(`tools/build_matiec.sh`、`docs/differential_report.md`:96 支程式,87 支完全一致、9 支為已判定的已知差異或 matiec 自身缺陷)。
- 標準函式庫:探測 112/112 項(100%,`docs/stdlib_coverage.md`)。實務工控題庫 30 題(`plc-st bench`):參考解皆通過點位表一致性、check、逐週期互鎖情境與 ≥ 3 種廠牌匯出。
- LLM 評測 44 題(14 功能案例 + 30 題題庫,題庫為盲測):**claude-sonnet-5-5 106/132(80%,每題 3 次;題庫 73/90、安全不變式違反 0)**、claude-haiku-5-5 79/132(60%)
  (2026-12-27,[`docs/eval_report_20261227_claude.md`](docs/eval_report_20261227_claude.md));與 2026-12-19 使用者實測(每題 1 次:35/44、24/44)一致,同一次實測 gpt-5.4-mini 17/44、gemini-2.5-flash 15/44。
  平台規則注入後 rockwell 方言警告每支 9.5 → 0.63 項、現場假設格式遵循率 100%、範例 SOP 加 RAG 後 claude-sonnet-5-5 由 19 處不符變成一次通過(`docs/eval_report_20261219_user.md`;舊 prompt 見 `docs/eval_report_20261206_openai.md`)。
- 有 / 無控制規格的真實 LLM 對照:同樣的資訊寫成規格,一次寫對的比例沒有明顯變高;把有預期輸出的情境放進修正迴圈才明顯改善 —— 兩個 Claude 模型由 24/42 升到 **40/42**(只給需求 19/42;claude-sonnet-5-5 21/21),
  `gpt-5.4-mini`、`gemini-2.5-flash` 由 12/42 升到 20/42(只給需求 11/42)。只給需求時,靜態檢查通過的程式有一半以上行為不對。規格的價值在先把數值、極性、互鎖定下來,並由程式確定性地抓錯(`docs/eval_report_20261223_spec.md`)。
- 實機驗證:各廠牌實機匯入**尚未驗證**。`docs/hardware_validation_checklist.md` 列出 59 項待驗證項目(每項有匯入步驟、預期結果、範例檔;S7-1200 建議順序見清單第 0 節,
  含多軸綜合範例 HV-S13 的 PLCSIM 冒煙測試;CASE 覆蓋率、設備回授、快轉等虛擬 PLC 專屬功能不需實機,見清單 1.1 節),
  `python tools/hw_pack.py -o hw_pack --zip` 一次產生所有要匯入的檔案(附虛擬 PLC 情境結果);歡迎有實機的使用者協助勾選回報。
- 核心不需外部套件(PLCopen XSD 驗證需 lxml:`pip install ".[xsd]"`)。開發歷程:M1–M43、UI1–UI8、A1–A3、B1–B3、C1–C4、D1–D3、E1–E17、F1–F2(見 `roadmap.md`)。

## 功能一覽
每個功能在 Web UI 的位置見手冊 [2.1 功能索引](docs/user_manual.md#21-功能索引依功能找章節);標 E1–E17 的是 v1.0 衝刺階段 E 依使用者實測回饋新增的功能。

| 功能 | 說明 | 指令列 | 手冊 |
|---|---|---|---|
| 需求輸入 | 文字、上傳 .txt / .md、點位表 CSV(即時預覽、錯誤列提示、轉成 VAR 宣告) | `plc-st tags` | [3](docs/user_manual.md#3-步驟一需求與點位表) |
| LLM 產生 + 自動修正 | Gemini / OpenAI / Claude / Ollama(另有離線示範 `mock`);檢查或情境不通過時把錯誤回饋 LLM 修正,串流時間軸顯示每一輪;服務忙碌(HTTP 429 / 5xx)自動重試 | `plc-st generate` | [5](docs/user_manual.md#5-步驟三產生-st) |
| 平台規則、tokens 與費用(E5) | 依廠牌 Profile 把方言規則放進 prompt;時間軸顯示每輪 tokens 與估算費用 | `plc-st generate --profile --price` | [5.1](docs/user_manual.md#51-依廠牌-profile-的平台規則)、[5.2](docs/user_manual.md#52-token-用量與估算費用) |
| 多 POU 工作區(E8) | 先逐一產生並驗證 FB(可附單元情境),再以已驗證 FB 的介面組裝主程式 | `plc-st workspace` / `merge` | [5.3](docs/user_manual.md#53-多-pou-工作區先逐一產生並驗證-fb再組裝主程式) |
| RAG 文件庫(E9) | TF-IDF / 向量嵌入索引降低幻覺;範例廠內 SOP 一鍵載入 | `plc-st index` / `search` | [11](docs/user_manual.md#11-rag-文件庫) |
| 靜態檢查 | 語法、型別、未宣告變數、直接位址重疊、9 種廠牌 Profile 的方言與可攜性警告 | `plc-st check` | [6](docs/user_manual.md#6-步驟四靜態檢查與廠牌-profile) |
| 工控安全檢查(E1) | CASE 永假分支(error)、計時器 / 邊緣偵測只在分支內呼叫、安全輸入預設 TRUE;非安全等級提示 | `plc-st check` | [6.1](docs/user_manual.md#61-工控安全檢查safety) |
| 列舉、FB 實例陣列(E2、E3) | `TYPE E_Step : (IDLE, RUN)`、`ARRAY[1..4] OF FB_Axis` / `ARRAY OF TON`:模擬、檢查與各廠牌匯出 | `plc-st check` / `export` | [6.2](docs/user_manual.md#62-列舉型別enum)、[6.3](docs/user_manual.md#63-功能塊實例陣列多軸多泵多工站) |
| 虛擬 PLC 模擬 | 掃描週期模擬、I/O 面板、斷電重啟(RETAIN)、批次執行與波形 | `plc-st run` | [7](docs/user_manual.md#7-步驟五虛擬-plc-模擬) |
| 長時程模擬(E6) | 計時器快轉:數小時的情境數秒內跑完,結果與逐週期執行相同 | `plc-st test` | [7.3](docs/user_manual.md#73-長時程模擬計時器快轉) |
| 波形篩選與釘選(E9) | 訊號多時只畫關注的幾條,輸入與輸出同屏對照 | — | [7.4](docs/user_manual.md#74-波形訊號篩選與釘選) |
| 情境測試 | 輸入序列 + 預期輸出 + 每個掃描週期都檢查的安全不變式 | `plc-st test` | [8](docs/user_manual.md#8-步驟六情境測試) |
| CASE 狀態覆蓋率(E4) | 列出情境沒有走過的狀態;未達門檻時 exit 1(可放進 CI) | `plc-st test --require-coverage` | [8.4](docs/user_manual.md#84-case-狀態覆蓋率) |
| 設備回授模型(E7) | 以延遲跟隨規則自動產生現場回授,步驟可停用規則注入設備故障 | `plc-st test`、`plc-st run --feedback` | [8.5](docs/user_manual.md#85-設備回授模型) |
| 多廠牌匯出 | PLCopen XML(TC6 XSD 驗證)、Siemens SCL、Rockwell L5X、Mitsubishi GX Works3、Omron Sysmac、純 ST;各廠牌標籤表;匯出頁顯示目前程式的情境測試狀態(還沒測、過期、未通過時提醒,不阻擋) | `plc-st export` | [9](docs/user_manual.md#9-步驟七匯出到各廠牌) |
| 現場假設檢核卡(E10) | 程式檔頭的接線假設變成匯出前逐項勾選的清單,匯出檔也帶著假設 | `plc-st assumptions` | [9.4](docs/user_manual.md#94-現場電氣--接線假設檢核卡匯出前確認) |
| 控制規格(E13、E14) | 產生前先寫結構化規格(設定值、逾時、互鎖、接線極性、安全責任,每個數值有來源);完整度檢查、簽核,程式與規格一致(NC 停止鈕極性寫反 → error);互鎖轉成逐週期不變式、規格帶進 prompt 與程式檔頭 | `plc-st spec check`、`plc-st check --spec`、`plc-st generate --spec` | [6.4](docs/user_manual.md#64-控制規格檢查spec) |
| AI 規格訪談(E15) | 從客戶需求文字開始:LLM 擬出單元拆解、I/O 估算 → 建議 S7-1200 機架、規格草稿與待確認問題;沒有引用來源的數值 / 極性 / 安全責任一律改回 TBD,回答後 `refine` 寫回 | `plc-st spec draft`、`plc-st spec refine` | [6.5](docs/user_manual.md#65-ai-規格訪談從客戶需求開始) |
| 「規格」頁籤:表格編輯、簽核、用規格產生(E16) | 逐題回答或直接在表格補完 TBD、改名連動、單元合併、完整度與簽核(內容改變即失效);一鍵產生單一程式,或依單元建立多 POU 工作區(主程式自動接線) | `plc-st spec workspace` / `merge-units` / `rename-unit` / `replan` | [6.5](docs/user_manual.md#65-ai-規格訪談從客戶需求開始) |
| 從客戶需求到 PLC 的完整範例(E17) | 小型地熱輔機:需求文字 → 真實 LLM 草稿 → 37 題回答 → 人工整理與簽核 → 四個 FB + 自動接線主程式 → 機架模擬 → SCL;附有 / 無規格的真實 LLM 對照(`docs/eval_report_20261223_spec.md`) | `plc-st workspace examples/geothermal/geothermal_ws.json` | [16](docs/user_manual.md#16-綜合演練從客戶需求到-plc小型地熱輔機) |
| S7-1200 機型與模組(E11) | 硬體型錄、機架組態與位址配置、機架視圖(燈號跟著模擬)、類比換算與斷線、位址依機架匯出 | `plc-st hw` | [10](docs/user_manual.md#10-選擇機型與模組s7-1200) |
| 實務題庫與 LLM 評測 | 30 題實務工控題庫、44 題評測(通過率、一次正確率、tokens) | `plc-st bench` / `eval` | [14](docs/user_manual.md#14-實務題庫與-llm-評測) |
| 大型多軸綜合範例(E12) | 四柱同步升降平台:多 POU、設備回授、長時程、機架回放、SCL 匯出一次串起來 | `plc-st workspace` | [15](docs/user_manual.md#15-綜合演練大型多軸範例四柱同步升降平台) |

## 安裝
需要 Python 3.10 以上。
```
pip install ".[xsd]"          # 在 repo 根目錄;[xsd] 會裝 lxml(PLCopen TC6 XSD 驗證),不需要可只寫 pip install .
plc-st --version
plc-st check examples/motor.st
plc-st serve                  # Web UI:http://127.0.0.1:8765
```
不下載原始碼,直接安裝 v1.0.0:
```
pip install "plc-st-auto[xsd] @ https://github.com/dofliu/PLC_ST_Auto/releases/download/v1.0.0/plc_st_auto-1.0.0-py3-none-any.whl"
```
安裝後 `plc-st <指令>` 與 `python -m plc_st <指令>` 完全相同(下文範例兩種寫法通用)。Web UI、PLCopen XSD 與 30 題實務題庫都隨套件安裝。

Docker(只跑 Web UI,不用裝 Python):
```
docker build -t plc-st .
docker run --rm -p 127.0.0.1:8765:8765 plc-st                    # 開 http://127.0.0.1:8765
docker run --rm -p 127.0.0.1:8765:8765 -e OPENAI_API_KEY plc-st  # 伺服器端 LLM 金鑰(UI 沒填 API Key 時使用)
docker run --rm -v "$PWD:/work" --user "$(id -u):$(id -g)" plc-st plc-st check /work/main.st   # 指令列
```
容器內附 `/opt/plc-st/examples`。連主機上的 Ollama:加 `--add-host=host.docker.internal:host-gateway`,UI 的 Base URL 填 `http://host.docker.internal:11434`。
**Web UI 沒有登入驗證**:`-p` 請綁 `127.0.0.1`,不要直接對外開放(伺服器設了 API 金鑰時,連得到的人都能用它呼叫 LLM)。
安裝驗證:`python tools/check_install.py --bin <venv>/bin/plc-st`(在 repo 外執行安裝版 13 項)或 `--url http://127.0.0.1:8765`(執行中的服務)。

## 使用
```python
from plc_st import VirtualPLC
plc = VirtualPLC(open("examples/motor.st").read())
plc.set_input("start", True)
plc.scan(10)
print(plc.get("motor"))
```
測試:`python3 -m unittest discover -s tests -v`;範例批次檢查:`python3 tools/ci_examples.py`(需 lxml,或加 `--no-xsd`)

## CLI (M2)
```
python -m plc_st run examples/motor.st --cycles 10 --scan-ms 100 --set stop=false --at 1:start=true --trace out.csv
python -m plc_st tags examples/points.csv   # CSV 點位表 → VAR 宣告
python -m plc_st tags examples/points_addr.csv --format tia -o tags.xlsx   # 點位表 → 各廠牌標籤表(M38)
```
點位表欄位: `name,type,direction(IN/OUT/INOUT/VAR/CONST/RETAIN),init,comment,address`。`address` 選用,填 IEC 直接位址(`%IX0.0`、`%QW2`…)時宣告為 `name AT %IX0.0 : BOOL;`(範例 `examples/points_addr.csv`)。

## 靜態檢查 (M4)
```
python -m plc_st check examples/motor.st --profile siemens-s7-1200
```

## LLM 產生 (M5)
```
export ANTHROPIC_API_KEY=...   # 或 OPENAI_API_KEY / GEMINI_API_KEY;ollama 不需金鑰
python -m plc_st generate "馬達啟停,停止優先" --provider claude --tags examples/points.csv -o out.st
```
產生後自動執行 `check`;LLM 輸出仍須經虛擬 PLC 與廠牌官方工具驗證。
沒有金鑰時可用 `--provider mock`(離線示範,初稿故意留一個錯誤,展示自動修正流程)。Web UI 產生頁會顯示每一輪的檢查結果、耗時與修正差異,點位表貼上後即時預覽(UI5)。
產生採串流(M40,`POST /api/generate/stream` 回傳 NDJSON):每一輪完成就更新時間軸與編輯器,進行中的輪次顯示「修正中」,可按「停止」中斷(保留已完成的輪次,伺服器不再呼叫 LLM)。示範慢速回應可用 `mock` + model `demo-slow`。

依廠牌 Profile 的平台規則(E5,U4):`--profile`(Web UI 右上角)決定 system prompt 帶入哪些平台規則 —— 由檢查器 / 匯出器同一份方言知識自動產生
(S7-1200:不用 64 位元整數 / `LTIME` / `DT`、寫 IEC ST 而非 TIA SCL、PROGRAM 匯出成 FB + 背景 DB + OB;Rockwell:時間用 DINT 毫秒、手寫 one-shot 取代 `R_TRIG`、
陣列從 0 起算;Mitsubishi:標籤不可像 `T1`、`M100` 等裝置名稱…),所有 Profile 另帶「`END_IF;` 要加分號」等可攜性規則
(2026-12-06 既有真實 LLM 輸出 83 支中,413 項方言警告有 395 項是 `END_IF` 沒有分號)。
token 用量與費用(E5,U3a):Web UI 產生時間軸顯示每輪與總計的輸入 / 輸出 tokens(服務端回報值),設定頁填入單價(USD / 百萬 tokens,不內建價格)後估算費用;
指令列 `generate --price 3,15` 結束時印出 `info: tokens 輸入 3,000 / 輸出 300(2 次呼叫) · 估算 $0.0135`。`eval --profile rockwell` 以目標 Profile 評測並列出方言警告。
細節見手冊 5.1 / 5.2、`docs/test_report_E5.md`。

![產生時間軸的 tokens 與估算費用](docs/screenshots/e5/03_timeline_cost.png)

## RAG (M6)
```
python -m plc_st index examples/docs -o docs.idx.json      # 文件/資料夾 → 索引
python -m plc_st search docs.idx.json "TON 計時器"
python -m plc_st generate "..." --index docs.idx.json --top-k 4
python -m plc_st index --sample -o sop.idx.json            # E9:隨套件安裝的範例廠內 SOP(虛構)
```
範例廠內 SOP(E9,U3b):Web UI「文件」頁按「**載入範例廠內 SOP**」一鍵加入兩份自行撰寫的虛構文件(`examples/docs/sop/`:
程式撰寫規範、二號輸送線啟停 SOP),列出已索引文件、範例查詢晶片(結果只顯示片段中命中的那一段);「試用:依範例 SOP 產生程式」
填入只寫「依 SOP…」的需求、點位表與依 SOP 撰寫的 27 步情境並勾選 RAG —— LLM 要從文件取得預警 3 s、下游先啟動、堵料 5 s 等規定才會通過
(參考解 `examples/sop_conveyor.st` PASS 27/27、7 個違反 SOP 的變異全被情境抓到)。細節見手冊 11.1。

![載入範例廠內 SOP](docs/screenshots/e9/04_rag_sample_loaded.png)

## 情境測試 (M8)
```
python -m plc_st test examples/motor.st examples/motor_scenario.json
```
JSON:`steps` 每步 `set` 輸入 → 掃描 `cycles`/`ms` → 比對 `expect`(支援 `t.Q` 這類 FB 成員);不符 exit 1。
C1 起:頂層或步驟內 `"invariants": [{"name": "正逆轉互鎖", "expr": "NOT (fwd AND rev)"}]` 為 ST 布林運算式,
**每個掃描週期**都檢查(違反時回報第幾週期);步驟內 `"observe": {"lamp": [true, false]}` 要求該步驟期間變數出現過每個值(閃爍、脈波)。

CASE 狀態覆蓋率(E4,U14):情境結束後列出每個 `CASE` 走過與沒走過的標籤 / ELSE(含列舉名稱、範圍、巢狀 CASE、FUNCTION 與 FUNCTION_BLOCK 內的 CASE,
FB 合併所有實例),沒有 ELSE 時另列出選擇子出現過、卻不屬於任何標籤的值。全部 PASS 但沒走過「斷電再上電」等異常路徑時會直接顯示出來:
```
python -m plc_st test examples/clamp_resume.st examples/clamp_resume.happy.json --require-coverage
PASS
CASE 覆蓋率 5/7 個標籤(71.4%)
⚠ 未覆蓋狀態:clamp_resume 第 46 行 CASE st:E_Clamp#RESUME, E_Clamp#ALARM
FAIL coverage: 71.4% < 100%
```
`--require-coverage [PCT]` 未達門檻時 exit 1、`--json` 輸出完整結果;Web UI「測試」頁顯示覆蓋率卡片(點標籤跳到該分支),API `/api/test` 回傳 `coverage`。
完整情境 `examples/clamp_resume.scenario.json`(含 `"restart": "warm"`、逾時、急停)為 7/7。細節見手冊 8.4、`docs/test_report_E4.md`。

![CASE 狀態覆蓋率](docs/screenshots/e4/01_coverage_partial.png)

長時程模擬(E6,U18):保溫 2 h、冷卻 30 min 這類數小時的情境以**計時器快轉**執行 —— 某個掃描週期除了計時器經過時間以外狀態完全不變時,
直接跳到下一個計時器到期前(程式 / 不變式讀取計時中的 ET 時自動退回逐週期),結果與逐週期執行完全相同(30 題題庫與範例情境、隨機輸入逐段比對完整內部狀態)。
情境預設啟用(`"fast_forward": false` 或 `--no-fast` 關閉);Web UI 批次執行可填「時間長度」`4h`、事件寫成 `40min:I_TempReached=true`,
勾「長時程模式」後波形只保留變化點(上限 1,000 萬週期):
```
python -m plc_st test examples/soak_oven.st examples/soak_oven.scenario.json
模擬 4 h 5 min 1 s(147,011 個掃描週期;快轉跳過 146,987 個 = 99.98%)· 耗時 0.00 s
PASS
CASE 覆蓋率 6/6 個標籤(100%)
```
`--no-fast` 逐週期執行同一個情境約 5 秒、結果相同。細節見手冊 7.3、`docs/test_report_E6.md`。

![長時程模擬](docs/screenshots/e6/01_long_batch.png)

設備回授模型(E7,U19):情境 JSON 頂層 `"feedback"` 描述「設備怎麼回應 PLC 輸出」,不必逐一手寫輸入事件 ——
例如 `{"name": "煞車放開", "when": "Q_BrakeRelease", "target": "I_BrakeReleased", "delay": "500ms", "off_delay": "200ms"}`
(`when` 是 ST 布林運算式,可描述「到位後保持」的極限開關);步驟加 `"feedback": {"煞車放開": false}` 停用規則模擬故障。
互動模擬、批次執行(含長時程快轉,結果與逐週期相同)、情境測試共用同一份規則,「測試」頁有規則編輯表:
```
python -m plc_st test examples/brake_lift.st examples/brake_lift.scenario.json
模擬 2 h 0 min 48 s(72,478 個掃描週期;快轉跳過 72,288 個 = 99.74%)· 耗時 0.02 s
設備回授 4 條規則 · 觸發 31 次(煞車放開 13、下降到底 6、上升到頂 8、夾爪夾緊 4)
PASS
CASE 覆蓋率 8/8 個標籤(100%)
```
細節見手冊 8.5、`docs/test_report_E7.md`。

![設備回授規則](docs/screenshots/e7/01_rules_and_result.png)

多 POU 工作區(E8,U17):大型設備不必一次叫 LLM 寫完整支程式 —— 工作區 JSON 列出 POU(`fb` / `function` / `type` / `program`),
**依序逐一產生、逐一驗證**(每個 FB 各自 check + 選用的**單元情境**,情境直接用 FB 的參數名稱),後面的 POU 只看到已驗證 POU 的**介面**,
LLM 重寫已驗證 FB 時保留已驗證版本;任何一個 POU 驗證失敗就停止,最後組裝 PROGRAM 並合併成一份可 check / 模擬 / 匯出的原始碼。
既有 FB 可直接給檔案(只驗證不呼叫 LLM)。單一程式產生時 system prompt 也允許在 PROGRAM 前定義 FUNCTION_BLOCK,
PROGRAM 寫在前也能檢查,匯出時自動依相依順序重排:
```
python -m plc_st workspace examples/workspace/tank_ws.json -o tank.st
[1/3] ✔ TYPE E_Tank(既有程式)· check 0 error / 1 warning
[2/3] ✔ FUNCTION_BLOCK FB_Valve(既有程式)· check 0 error / 0 warning · 單元情境 PASS 8/8
[3/3] ✔ PROGRAM Main(既有程式)· check 0 error / 0 warning · 整合情境 PASS 6/6 · CASE 4/4(100%)
工作區完成:3 個 POU 已驗證,合併 86 行 → tank.st
python -m plc_st test examples/workspace/fb_valve.st examples/workspace/fb_valve.unit.json --pou FB_Valve
python -m plc_st merge main.st fb_valve.st types.st -o all.st
```
LLM 版見 `examples/workspace/tank_llm.json`(`--provider openai` 等)。
Web UI(E8b):「產生」頁切到 **多 POU 工作區**,每個 POU 一個分頁(需求或既有程式碼 + 單元情境),按「逐一產生 / 驗證」依序處理,
任何一個未通過就停在該分頁;全部通過後自動合併放進編輯器,主程式的整合情境放到「測試」頁(範例選單可直接載入儲槽轉送站,
或大型多軸範例「四柱同步升降平台」(E12b,連同點位表與 S7-1200 機架,見下方「大型多軸綜合範例」))。

![多 POU 工作區:合併放進編輯器](docs/screenshots/e8b/02_ws_done.png)

細節見手冊 5.3、`docs/test_report_E8a.md`、`docs/test_report_E8b.md`。

## 實務工控題庫 (C1)
```
python -m plc_st bench              # 驗證全部題目的參考解
python -m plc_st bench --tasks BM-02,BM-10 -v
```
`plc_st/benchmark_tasks/NN_slug/`(D1 前在 `tests/benchmark/tasks/`):`task.json`、`requirement.md`(需求)、`points.csv`(點位表)、`scenario.json`(含逐週期互鎖/安全條件)、
`reference.st`(參考解)。驗證:點位表與宣告一致 → check 無 error → 情境通過 → PLCopen(TC6 XSD)/SCL/L5X/GX Works3/Sysmac 匯出,
PLCopen 必須通過且至少 3 種成功。目前 30 題:馬達啟停、正逆轉互鎖、星三角、交通號誌、水塔液位、輸送帶分揀、停車場計數、警報確認、手動/自動、緊急停止與復歸(C1);批次配料、混合槽、三層電梯、溫控回差、PI 流量、SFC 氣壓缸、洗車機、自動門、空壓機輪替、包裝計數(C2);集水井雙泵交替、秤重分級、三色塔燈、二段速輸送帶、收捲張力、加藥定比、CIP 清洗、旋轉分度台、照明時段(TOD)、運轉時數累計(C3)。

## 產生時情境驗證 (M9)
```
python -m plc_st generate @req.txt --scenario examples/motor_scenario.json --provider claude -o out.st
```
靜態檢查通過後在虛擬 PLC 跑情境,不符的步驟會回饋 LLM 修正(受 `--max-rounds` 限制)。
LLM 單次回應的輸出上限用 `--max-tokens N` 調整(Claude 預設 32000,其他沿用服務端預設);回應被截斷時會明確報錯(`LLM response truncated … 被截斷`),不會只說找不到程式碼。

## LLM 評測 (M30、C4)
```
python -m plc_st eval --provider claude --model claude-haiku-5-5 --model claude-sonnet-5-5 --repeat 3
python -m plc_st eval --provider openai --model gpt-5.4-mini --suite bench    # 只跑 30 題實務題庫(gpt-5-mini 已於 2026-12 下架)
```
共 44 題(`--suite all`,預設):
- `tc` 14 個功能案例 TC-01–TC-14(工控原語、點位表、RAG、方言、TC6 XSD、多廠牌匯出、情境修正、防溢位、安全假設、Web API),判定條件固定寫在 `plc_st/llm_eval.py`。
- `bench` 30 題實務工控題庫 BM-01–BM-30(C4):LLM 收到需求文字 + 點位表,只以靜態檢查錯誤回饋修正;情境(含逐週期互鎖/安全不變式)為**盲測**。
  判定與參考解相同:點位一致、check 無 error、情境通過、無安全不變式違反、PLCopen TC6 XSD 通過、≥3 種廠牌匯出。

輸出 `eval_out/<時間>/report.md`(通過率、一次正確率、修正輪數、耗時、token、分組通過率、題庫未通過項目分類;
加 `--price 模型=輸入,輸出` 可估算費用)與每一輪產生的 `.st`。`--cases TC-01,BM-04` 可只跑部分案例。
API 呼叫失敗(網路、額度用完、HTTP 錯誤)記為 **ERROR**,不算模型 FAIL,並顯示服務端錯誤說明。

## 工控安全檢查(E1)
`check` 另外檢查六種「靜態檢查 0 錯、情境全過,實機卻會出事」的寫法(訊息以 `safety:` 開頭,所有 Profile 都會檢查,詳見手冊 6.1):
- **error** CASE 永假/永真分支:`CASE st OF 40:` 分支內寫 `IF st = 110 THEN`(進到 40 時 st 一定是 40,條件永不成立);產生時會回饋 LLM 修正。
- **warning** 計時器 / R_TRIG / 計數器(含內含計時器的自訂 FB 實例)只在 IF/CASE 分支內呼叫:離開狀態後 IN 沒被清成 FALSE,下次進入可能立刻到期。
- **warning** 名稱表示「安全/正常/允許」的 BOOL 輸入(EStop、Safety、Permit、Ok、Clamped、Locked、Interlock…)預設 TRUE:斷線會被當成正常。點位表預覽同步提醒。
- **warning** 內部 BOOL 被讀取但從未寫入(例:復歸鈕宣告成內部變數),永遠是 FALSE;產生時會回饋 LLM 多修一輪。
- **warning** IF / ELSIF 分支永遠不會執行,而且因此少掉功能(例:唯一的 `alarm := FALSE`);產生時會回饋 LLM 多修一輪,改壞了就保留原本通過的版本。
- **warning** 輸入位址重疊(例:`level AT %ID0 : REAL` 與按鈕 `%IX0.0`):按下按鈕,液位值也跟著變;訊息寫出重疊的位址與沒用到的位址,產生時會回饋 LLM。

找不到函式、列舉轉整數等訊息直接寫出改法(例:`INT_TO_INT(raw)` → 直接寫 `raw`),LLM 收到的也是同一份文字。

規則寧可漏報、不誤報;30 題題庫參考解與 `examples/` 無誤報(`docs/test_report_E1.md`、`docs/test_report_QA1.md`、`docs/test_report_QA2_QA3.md`)。Gemini 預設模型改為 `gemini-2.5-flash`(2.0 已下架)。

## 現場假設檢核卡(E10)
程式常隱含接線前提(停止鈕 NO / NC、急停迴路、感測器極性、換相死區…),寫錯時靜態檢查、模擬與情境測試都抓不到。
system prompt 要求 LLM 在檔頭以固定格式列出:
```st
(* ASSUMPTIONS:
   - Stop push button is wired NC: stop = FALSE while pressed.
   - E-stop is cut by a safety relay; I_EStopOk = TRUE when healthy.
*)
```
Web UI「產生」頁(產生完成後)與「匯出」頁顯示「⚠️ 現場電氣 / 接線假設確認」卡,逐項到現場確認後勾選;未全部確認時匯出卡片提示、下載時提醒(不阻擋)。
勾選依程式記住:只改註解或排版保留、改了某項文字只清該項、**改了程式邏輯全部重新確認**。也認得 `(* Assumption: … *)`、`// ASSUME …`、`(* 現場假設: … *)` 與檔頭說明中的小節
(範例 `examples/sop_conveyor.st`)。PLCopen / SCL / L5X / GX Works3 / Sysmac 匯出時把檔頭(與宣告區)的假設整理到 PROGRAM 本體開頭,工程軟體裡也看得到。
```
python -m plc_st assumptions examples/sop_conveyor.st        # 列出 6 項;--json 輸出 JSON
```

![現場假設檢核卡](docs/screenshots/e10/02_export_unconfirmed.png)

細節見手冊 9.4、`docs/test_report_E10.md`。

## S7-1200 硬體型錄、機架組態、模組正視圖與機架視圖(E11 H0–H3)
實際目標機型 S7-1200 的 CPU、擴充模組(SM)與訊號板(SB)型錄,作為機架組態、位址配置與點位表交叉檢查(H2)、機架視圖(H3)的資料基礎。
數字(訂貨號、點數、尺寸、5 V 匯流排電流、類比原始值範圍、預設位址)摘自 Siemens S7-1200 系統手冊 03/2014(A5E02486680-AG),每筆附表號,
**全部尚未在實機上確認**;預設位址分「手冊」(CPU 內建、訊號板、插槽 2 數位)與「推定」(插槽 3–9、類比模組,須在 TIA Portal 裝置總覽確認)。
```
python -m plc_st hw list                                   # CPU 13 種、SM 18 種、SB 9 種 + 預設位址表
python -m plc_st hw show "CPU 1214C DC/DC/DC"              # 內建 I/O %I0.0–%I1.5、%Q0.0–%Q1.1、%IW64–%IW66
python -m plc_st hw show "SM 1231 AI4" --slot 3            # %IW112–%IW118(推定)、量程與原始值範圍、4–20 mA 斷線門檻
python -m plc_st hw show 6ES7232-4HB32-0XB0 --json         # 也可用訂貨號;--json 給程式使用
```
完整型錄與類比值表:`docs/hardware_catalog.md`(由 `tools/build_hw_doc.py` 產生)。細節 `docs/test_report_E11_H1.md`。

### 機架組態、位址配置與點位表交叉檢查(E11 H2)
機架組態 JSON(CPU + 訊號板 + 各插槽模組,可逐模組覆蓋起始位址)→ 依型錄展開每個通道的 S7 位址 → 與點位表 / 程式的 `AT` 位址交叉檢查,
上機前就抓出「位址沒有模組」「通道不存在」「數位 / 類比接錯」「兩個點位接同一通道」「點數超過通道數」等接線表錯誤。
```
python -m plc_st hw check examples/rack/s7_1200_demo.json                                         # 位址配置 + 組態檢查
python -m plc_st hw check examples/rack/s7_1200_demo.json --tags examples/rack/tank_mistakes.csv  # 點位表交叉檢查(9 個警告)
python -m plc_st hw assign examples/rack/s7_1200_demo.json --tags examples/rack/tank_unassigned.csv -o points_addr.csv
python -m plc_st check examples/rack/tank_s7_1200.st --rack examples/rack/s7_1200_demo.json    # 程式 AT 位址(hw: 警告)
```
組態錯誤(插槽超出 CPU 可接數、種類不對、位址重疊、5 V 匯流排電流超過)→ exit 1;交叉檢查為 `hw:` 警告(`--strict` 時 exit 1)。
`hw assign` 把沒有位址的 BOOL 輸入 / 輸出依序配置到空的 DI / DQ 通道。Web API:`POST /api/hw/rack`,`/api/check` 與 `/api/tags/preview` 可帶 `rack`
(Web UI 機架視圖見下方 H3)。細節見手冊 13、`docs/test_report_E11_H2.md`。

![機架組態與點位表交叉檢查](docs/screenshots/e11_h2/01_hw_check.png)

### 模組正視圖模型庫(E11 H0)
型錄的 40 個型號(CPU 13、SM 18、SB 9)各自以 Blender 程序化建模、無頭算圖(**自行建模的示意外觀**,不是廠商照片、不含商標;
寬度取型錄,燈號依點數排列):底圖(燈全滅)+ 燈號精靈圖(主色 / 替代色:RUN 綠 / STOP 黃、DIAG 與類比通道故障紅)+ `index.json`
(每顆燈的像素座標,以種類 + 序號對應機架通道),隨套件安裝,`plc-st serve` 以 `GET /hw/s7_1200/…` 提供;模組圖左右不留白,可直接並排成任意機架,
訊號板圖疊在 CPU 的 SB 位置,Web UI 的機架視圖(H3)直接使用。重新產生見 `tools/blender/README.md`,細節 `docs/test_report_E11_H0.md`。

![由模型庫拼出的示範機架](docs/screenshots/e11_h0/01_rack_run.png)

### 機架視圖(E11 H3,Web UI「模擬」頁)
「模擬」頁的**機架**卡片:CPU / 訊號板 / 插槽 2–9 下拉選單(型錄全系列,CPU 接不了的插槽自動停用)或貼上 `hw check` 的組態 JSON →
以模組正視圖拼出機架(模組下方標示插槽、型號與位址範圍)→ 每個通道的燈號**綁定**點位表與程式中 `AT` 位址的變數:
已綁定的通道亮綠燈、兩個變數接同一通道加黃框、組態錯誤時 CPU ERROR 與該模組 DIAG 紅燈、裝不上的模組畫紅色虛線框;
滑鼠移到燈號顯示通道位址、模組與變數(點位表 / 程式行號),下方列出組態、點位表、程式 AT 位址的交叉檢查與「點位表 ↔ 程式位址不一致」,
通道表點一列可在機架上標出燈號。「試用:液位槽範例」一鍵載入示範機架 + 點位表 + 程式;組態會記住。API:`GET /api/hw/catalog`、
`POST /api/hw/rack`(帶 `code` / `profile` 時回傳通道綁定)。細節見手冊 7.5、`docs/test_report_E11_H3a.md`。

**燈號跟著模擬**(H3 第 2 次):互動模擬每個掃描週期、批次 / 長時程執行(波形游標移到哪個週期就回放哪個週期)都把變數值送到機架 ——
亮燈 = TRUE、綁定的通道加外框;**點數位輸入燈 = I/O 面板開關**(待寫入閃爍、`WORD` 整組讀取切換該位元、鍵盤可操作),
設備回授驅動的輸入藍框不可點;類比通道在模組下方顯示原始值;CPU RUN/STOP 綠 = 執行 / 回放、黃 = 暫停,ERROR 紅 = 組態或執行期錯誤;
只在點位表或程式沒有 AT 的變數畫虛線外框並說明原因。細節見手冊 7.5、`docs/test_report_E11_H3b.md`。

![機架燈號跟著模擬:液位槽範例啟動後泵浦與出料閥亮、AI 原始值 13824 → 閥開度 13824](docs/screenshots/e11_h3b/01_live_pump_valve.png)

### 類比模組換算(E11 H4)
機架組態的每個類比通道可設**量程**與**工程值**(`"analog": {"AI.0": {"range": "4-20mA", "scale": [0, 100], "unit": "%"}}`,
沒寫的用型錄預設量程;通道表「量程」欄也能改)→ `plc_st/analog.py` 依 S7-1200 型錄換算 原始值 ⇄ mA / V ⇄ 工程值,
含上衝 / 下衝、**上溢 32767 / 下溢 -32768、4–20 mA 斷線**(數字摘自系統手冊,全部待實機 HV-S12)。機架讀值晶片顯示工程值,
斷線 / 超量程時通道燈與模組 DIAG 變紅;互動模擬的「類比輸入模擬」列可拖曳工程值或按「斷線 / 上溢 / 下溢」。
情境 `set` 可寫 `{"eng": 50}`、`{"mA": 12}`、`"wire_break"`,`expect` 可寫 `{"eng": 50, "tol": 0.5}`(量程寫在情境 `analog`,
或由機架組態取得:`plc-st test prog.st scn.json --rack rack.json`、「測試」頁有機架時自動帶入)。範例 `examples/rack/tank_s7_1200.scenario.json`
(液位 %、閥開度、上溢與斷線 → 停機警報)。細節見手冊 7.6、`docs/test_report_E11_H4.md`。

![類比模組換算:液位傳送器斷線 → 通道燈與 DIAG 紅、讀值晶片「斷線」、程式停機警報](docs/screenshots/e11_h4/02_wire_break.png)

### 匯出整合:位址依機架(E11 H5)
有機架組態時,**TIA Portal PLC 變數表**的位址依機架:沒有位址的 BOOL 輸入 / 輸出配置到機架空的 DI / DQ 通道(同 `hw assign`,
不會再配置到 CPU 沒有的位元組),配置不到的點(通道不足、INT 等數值點)改放 `%M` 並說明,類比點註解附通道與量程
(`[插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %]`),位址與機架交叉檢查列為 `hw:` 提醒;其他廠牌沒有型錄,只提醒沒有套用。
「匯出」頁最上方顯示「位址依機架」:程式 `AT` 位址與機架對照(不符可點擊跳行)與類比通道量程。
`plc-st hw sheet` 產生**實機對照表**(HV-S11 預期位址、HV-S12 類比測試點與預期原始值,留「實際」欄給現場填寫),實機驗證包也附上。
```
python -m plc_st tags examples/rack/tank_unassigned.csv --format tia --rack examples/rack/s7_1200_demo.json -o tags_tia.xlsx
python -m plc_st hw sheet examples/rack/s7_1200_demo.json -o hw_sheet.md
```
細節見手冊 9.1 / 9.3 / 13、`docs/test_report_E11_H5.md`。

![匯出頁:位址依機架](docs/screenshots/e11_h5/02_export_rack.png)

### 從選型到匯出走一遍(E11 H6,手冊第 10 節)
手冊新增第 10 節「選擇機型與模組」,以自行撰寫的**加熱攪拌槽**(`examples/rack/mixer_1215c/`:**CPU 1215C DC/DC/DC + 訊號板 SB 1231 AI1 +
插槽 2 SM 1223 DI8/DQ8**,非示範機架)串起 H1–H5:下拉選單選 CPU 與模組 → 點位表交叉檢查(`mixer_mistakes.csv` 四種錯誤;
有警告時機架徽章顯示「已綁定 7 / 45 · ⚠ 4」)→ 程式 AT 綁定 → 機架燈號跟著模擬(CPU 內建 0–10 V 槽溫、訊號板 0–20 mA 流量、
CPU 內建 AQ 速度命令)→ 情境 17 步(工程值 / 下溢 / 上溢,量程可由機架取得)→ TIA 標籤表依機架、`hw sheet` 實機對照表;
IEC 定址的點位表(`%IW40` = 位元組 80)匯出結果與 S7 寫法相同。UI E2E `tests/ui_e11_h6.js` 37 項走完整個流程。
```
python -m plc_st hw check examples/rack/mixer_1215c/rack.json --tags examples/rack/mixer_1215c/mixer_mistakes.csv
python -m plc_st test examples/rack/mixer_1215c/mixer.st examples/rack/mixer_1215c/mixer.scenario.json --rack examples/rack/mixer_1215c/rack.json
```
細節見手冊 10、`docs/test_report_E11_H6.md`。

![從下拉選單建立 CPU 1215C + SB 1231 AI1 + SM 1223 機架,互動模擬中燈號與類比讀值跟著變數](docs/screenshots/e11_h6/04_live.png)

## 大型多軸綜合範例(E12)
`examples/multiaxis/` 是自行撰寫的匿名設備 **四柱同步升降平台**,把階段 E 的新功能串在一支「大型」程式裡驗收:
多 POU 工作區(`lift4_ws.json`:TYPE 兩個列舉 → FUNCTION_BLOCK `FB_Axis` 先通過單元情境 → PROGRAM `Lift4`,合併為 `lift4.st` 360 行)、
四軸 FB 實例陣列 `ax : ARRAY[1..4] OF FB_Axis`(每軸鎖銷 + 伺服 + 保持煞車 + 上下極限,每一步等回授、逾時記下故障步驟)、
S7-1200 原型機架(CPU 1214C + SM 1221 DI16 + SM 1222 DQ16 + SM 1231 AI4,52 個 I/O 依機架配置,荷重 4–20 mA → 0…20 t)、
6 項現場假設、安全 lint 乾淨。整合情境 38 步用 **21 條設備回授規則**模擬四軸現場(急停時伺服 STO 斷電、停用規則注入煞車放不開 / 上極限不動作 /
給油管路堵塞)、**8 條逐週期安全不變式**、warm 重啟與兩段 2.5 h 待機:模擬 5 h(18 萬個掃描週期)快轉 0.5 秒跑完、與逐週期結果相同,
**CASE 覆蓋率 14/14**;單元測試另以 11 種故意寫錯的程式(放煞車不等鎖銷、沒有傾斜保護、超載仍可上升、急停不警報…)確認情境都抓得到。
```
python -m plc_st workspace examples/multiaxis/lift4_ws.json -o lift4.st
python -m plc_st test examples/multiaxis/lift4.st examples/multiaxis/lift4.scenario.json --require-coverage
python -m plc_st hw check examples/multiaxis/rack.json --tags examples/multiaxis/lift4.csv
python -m plc_st check examples/multiaxis/lift4.st --rack examples/multiaxis/rack.json
```
**在 Web UI 走一遍**(E12b,不需 LLM 金鑰):「產生」頁切到「多 POU 工作區」→ 範例選單選「四柱同步升降平台(多軸 · 機架)」→「載入範例」
(三個 POU 分頁,並一併套用 52 點點位表與 S7-1200 原型機架;會取代既有內容時先確認)→「逐一產生 / 驗證」:FB_Axis 單元情境 PASS 14/14 · CASE 9/9 ·
回授 5 條、Lift4 整合情境 PASS 38/38 · CASE 14/14 · 回授 21 條 · ⏩ 模擬 5 h 1 min 49 s,約 1 秒後合併 360 行放進編輯器(與 `lift4.st` 逐字相同)
→「測試」頁整合情境已帶入 →「模擬」頁機架「已綁定 52 / 62」、批次回放與釘選波形 →「匯出」頁 SCL 預覽(FB + 背景 DB + OB、多重背景陣列)與現場假設檢核卡。
完整步驟見手冊第 15 節「綜合演練:大型多軸範例」;細節見 `docs/test_report_E12a.md`、`docs/test_report_E12b.md`。

![四柱同步升降平台:工作區逐一驗證完成(整合情境 38/38、CASE 14/14、回授 21 條、模擬 5 h),合併 360 行](docs/screenshots/e12b/02_ws_lift4_verified.png)

![四柱同步升降平台:機架回放上升途中的燈號,釘選的交握波形(第 3 軸晚 0.5 s 到位)](docs/screenshots/e12a/02_rack_replay.png)

## 注意:「無警告」不等於相容
`check` 的廠牌方言檢查(`plc_st/dialect.py`)是保守的啟發式規則,只涵蓋少數已知差異。
未出現警告不能視為通過該廠牌 IDE/PLC 的編譯或相容性驗證,上傳實機前請以廠牌官方工具再驗證。

## Web UI
`python -m plc_st serve --port 8765`(或 `plc-st serve`)後開啟 http://127.0.0.1:8765 (預設僅本機;`--host 0.0.0.0` 會對外開放並印出警告,Docker 容器內使用)。設定頁「關於」顯示版本(`/api/version`)。

| 桌機 1440×900(① 頂列 ② 狀態列 ③ 頁籤導覽 ④ ST 程式碼 ⑤ 頁籤內容 ⑥ 問題 / 輸出,說明見手冊第 2 節) | 手機(底部導覽) |
|---|---|
| ![介面總覽](docs/screenshots/f1b/01_overview_annotated.png) | ![手機版情境測試](docs/screenshots/D2/13_mobile_test.png) |

版面(UI7):整頁不捲動;程式碼欄與頁籤欄中間的分欄把手可拖曳(或聚焦後用 ←/→、Shift 加大步距、Home/End,雙擊或 Enter 還原 50%)。

雙頁籤(UI8,視窗寬度 ≥1600px):按頂列「雙頁籤」後右側同時顯示兩個頁籤(例:左欄模擬看波形、右欄測試跑情境;本頁最上方的截圖)。右欄用上方下拉選單、`Shift`+點頁籤或 `Alt+Shift+1~6` 指定,可「對調」;設定會記住,視窗變窄時自動回到單頁籤。
寬度 ≤820px(手機/平板直向)改為底部導覽列,「程式碼」鍵與各頁籤一次顯示一個;點問題清單會自動切到編輯器並定位。
介面會記住 provider/model/base URL、修正輪數、廠牌 profile、模擬參數、最後頁籤、分欄寬度與程式碼草稿(瀏覽器 localStorage,前綴 `plcst.`);**API Key 一律不儲存**。設定頁可關閉「記住程式碼草稿」或「清除記憶」。
無障礙:第一個 Tab 為「跳到程式碼編輯器」、問題抽屜可用鍵盤開關、所有互動元素有可讀名稱(E2E 稽核)。

UI 功能測試:`PYTHONPATH=. CHROMIUM_PATH=<chromium> python tests/ui_smoke.py`(需 playwright)。報告見 `docs/test_report_M11.md`。

程式碼編輯器(UI3):行號、ST 語法色彩、輸入後自動檢查並在行號/程式行標記錯誤與警告、點擊問題清單或行號跳到該行、游標行/欄顯示。
模擬儀表板(UI4):執行/暫停/單步/重設與速度(×0.2/×1/×10)、I/O 面板(BOOL 輸入開關、輸出燈號、數值即時顯示;暫停時切換的輸入於下一掃描生效)、波形每變數一軌(STRING 以文字帶顯示、長名稱截斷)、滾輪縮放/拖曳平移/游標讀值/雙擊全覽;波形訊號列(E9,U6):全部 / 輸入 / 輸出 / 釘選檢視、名稱搜尋、勾選隱藏、📌 釘選的排在最上面(點波形左側名稱也可釘選),會記住,互動 / 批次 / 長時程共用(手冊 7.4);批次執行(事件腳本)後游標移動時 I/O 面板回放該週期值。快捷鍵 `Alt+R` 執行/暫停、`Alt+S` 單步。API:`/api/sim/start|step|stop`。執行期錯誤訊息帶行號並標記於編輯器。

情境測試與匯出(UI6):情境可用表格編輯(步驟名稱/設定輸入 `變數=值; …`/等待 ms 或週期/預期輸出),與 JSON 雙向切換,變數晶片一鍵插入;執行後逐步顯示 ✔/✘ 與實際值。匯出頁以 6 張廠牌卡片顯示可否匯出、不支援原因、方言警告(點擊跳行)與預覽。API:`/api/test`(回傳 `steps`)、`/api/export/status`。
快捷鍵:`Ctrl+Enter` 執行模擬、`Ctrl+Shift+Enter` 靜態檢查、`Ctrl+/` 註解切換、`Tab`/`Shift+Tab` 縮排(先按 `Esc` 再按 Tab 可離開編輯器)、`THEN`/`DO` 等之後 Enter 自動縮排。
E2E:`python tools/run_ui_e2e.py`(全部 UI 腳本平行執行,約 3 分鐘;`python tools/run_ui_e2e.py e17 f2a` 只跑指定的),或 `python -m plc_st serve --port 8765` 後 `NODE_PATH=$(npm root -g) node tests/ui_e2e.js [截圖資料夾]`(`UI3_SHOTS=`/`UI4_SHOTS=`/`UI5_SHOTS=`/`UI6_SHOTS=`/`UI7_SHOTS=` 指定各階段截圖資料夾)。

## 陣列 (M17)
支援一維 `ARRAY[lo..hi] OF T`(可帶初始值 `:= [1,2,3]`),以 `a[i]` 讀寫;越界於靜態檢查(常數索引)與執行期皆報錯。
`--set buf[2]=5`、情境與 trace 以 `buf[0]`、`buf[1]`… 欄位呈現。尚不支援多維陣列、STRUCT;PLCopen 匯出為 `<array>`,其他廠牌匯出保留原 ST 宣告文字。

## 修飾詞與直接位址(M34)
支援 `VAR CONSTANT`、`VAR RETAIN`(含 `PERSISTENT`)、`VAR_TEMP` 與 `name AT %IX0.0 : BOOL`(%I/%Q/%M),範例 `examples/qualifiers_m34.st`。
- 虛擬 PLC:寫入常數會報錯;`VAR_TEMP` 每個掃描週期重新初始化;`%I` 變數是輸入、`%Q` 是輸出;Web UI「斷電重啟」或情境步驟 `"restart": "warm"|"cold"` 可驗證 RETAIN 行為。
- 檢查:寫入常數、型別與位址大小不符為 error;位址**部分**重疊為 warning(Siemens 以 byte 定址,IEC/CODESYS 以大小定址);完全包含的別名(位元在字內、REAL 與 DWORD 同位址)不警告;兩個輸入共用位元(例 REAL 與 BOOL)為 warning,見「工控安全檢查」。
- 共用記憶體(M37,範例 `examples/shared_memory.st`):重疊的直接位址在虛擬 PLC 中共用位元組,寫入 `%MW0` 時 `%MX0.0` 立即同步,強制 `%IB0` 即可一次設定 8 個輸入位元。位元組順序依 profile:IEC/CODESYS little-endian(`%MX0.0` = `%MW0` bit 0),Siemens big-endian(`%M0.0` = `%MW0` bit 8)。模擬面板以 ⇄ 標記共用的變數。
- 匯出:PLCopen 帶 `constant`/`retain`/`address`;Siemens SCL 把位址變數移到檔頭的 PLC 變數表(需在 TIA 建立)並在本體加引號;L5X 以 `Constant="true"` + 初值、位址寫入 Description;GX Works3 / Sysmac 在表格列出類別與 IEC 位址,裝置需人工指定。細節與限制見 `docs/test_report_M34.md`。

## 匯出
`python -m plc_st export examples/motor.st --format plcopen|scl|l5x|gxworks|sysmac|st -o out`(Web UI 亦有「匯出」按鈕)。PLCopen XML 可匯入 CODESYS 等;scl=Siemens TIA、l5x=Rockwell Studio 5000、gxworks=Mitsubishi GX Works3(標籤表+ST)、sysmac=Omron Sysmac Studio(變數表+ST);匯出後請在目標 IDE 編譯確認。

自訂 `FUNCTION` / `FUNCTION_BLOCK`(M33,範例 `examples/userpou_export.st`):PLCopen XML 每個 POU 輸出一個 `<pou>`(`function` 帶 `returnType`、`functionBlock`、`program`,通過 TC6 XSD);Siemens SCL 輸出 `FUNCTION "F" : T`(FC)/`FUNCTION_BLOCK`/`ORGANIZATION_BLOCK`(E3b 起 PROGRAM 有靜態變數時為 FB + 背景 DB + OB),函式呼叫自動改為 `"F"(x := a, …)` 具名引數,FC 區域變數改 `VAR_TEMP` 並在本體開頭補初值。Rockwell L5X(M35,範例 `examples/aoi_l5x.st`;E3b 起支援 AOI 標籤陣列):每個 `FUNCTION_BLOCK` 轉成 `<AddOnInstructionDefinition>`(VAR_INPUT/OUTPUT → Input/Output 參數、VAR_IN_OUT → 必要 InOut 參數、其餘 → LocalTags),呼叫 `inst(a := x, q => y);` 自動改寫為 `inst.a := x; FB(inst, <InOut…>); y := inst.q;`;L5X 仍不支援 `FUNCTION`(Logix 無運算式內可呼叫的使用者函式),GX Works3、Sysmac 尚未支援,匯出卡片會說明原因。

`TYPE ... STRUCT` → GX Works3 / Sysmac(M42,範例 `examples/struct_gx_sysmac.st`):匯出檔開頭多一段結構體定義表(GX:Structure / Label Name / Data Type / Initial Value,成員型別換成 MELSEC 型別;Sysmac:Structure / Member / Base Type / Initial Value)。GX Works3 結構體標籤的初值無法寫在單一欄位,改列在「Structured Label Initial Values」逐一成員(`ax.home.x 5`、`marks[3].y 20`);Sysmac 保留 IEC 初值寫法 `(home := (x := 5), …)`。欄位順序與初值寫法尚待實機確認,見 `docs/test_report_M42.md`。

`VAR_GLOBAL` / `VAR_EXTERNAL`(M43,範例 `examples/global_vars.st`):`VAR_GLOBAL [CONSTANT|RETAIN]` 可寫在頂層(CODESYS GVL 寫法,TYPE / FUNCTION / FUNCTION_BLOCK 之間皆可)或 PROGRAM 內;FUNCTION / FUNCTION_BLOCK 以 `VAR_EXTERNAL [CONSTANT]` 參照(也接受 CODESYS 式直接存取)。虛擬 PLC 所有實例共用同一份全域值(含 RETAIN 斷電重啟、AT 位址共用記憶體),I/O 面板標示 `GLOBAL`;檢查器回報找不到 VAR_GLOBAL、型別/陣列範圍不符、常數未宣告 CONSTANT、寫入常數、與 PROGRAM 變數衝突、FB 區域變數遮蔽全域;Siemens / Rockwell / Mitsubishi / Omron 方言會提示各平台的全域資料寫法。匯出:PLCopen XML 頂層全域 → `<resource><globalVars>`、`VAR_EXTERNAL` → `<externalVars>`(通過 TC6 XSD);SCL / L5X / GX Works3 / Sysmac 暫不支援並在匯出卡片說明原因。

點位表 → 各廠牌標籤表(M38):`python -m plc_st tags points.csv --format tia|logix|gxworks|sysmac|codesys [-o 檔案]`,Web UI「需求輸入」卡片的「匯出標籤表」下拉選單亦可下載。
- `tia`:TIA Portal PLC 變數表 `.xlsx`(PLC tags → Import),`PLC Tags` + `User Constants` 工作表;沒有位址的點位自動配置(IN→%I、OUT→%Q、其餘→%M,RETAIN 先配置從 MB0 起),FB/陣列/LREAL 等非基本型別略過並提醒改放 DB
- `logix`:Studio 5000 標籤 CSV(`TAG` 列、RADIX/Constant 屬性、陣列改 0 起算、TON→TIMER、WORD→INT 等替代);標籤 CSV 不含初值,需要初值請用 L5X
- `gxworks` / `sysmac`:GX Works3 全域標籤 / Sysmac 全域變數(Tab 分隔可貼上);IEC 位址寫入註解,裝置/I/O Map 需人工指定
- `codesys`:CODESYS / TwinCAT GVL(`VAR_GLOBAL` / `CONSTANT` / `RETAIN`,保留 `AT` 位址)
- 每個格式都會回傳提醒清單(CLI 印在 stderr、UI 列在按鈕下方);位址依廠牌換算(M39):`--addressing iec|s7` 指定點位表的定址(預設 iec,`%QW2` = 第 2 個 word),TIA 輸出位元組定址(→ `%QW4`)、CODESYS GVL 輸出 word 編號;Studio 5000 可加 `--logix-slots I=1,Q=2` 把 BOOL 位元位址建成 ALIAS `Local:1:I.Data.n`。UI 的「位址定址」預設依廠牌 Profile。細節 `docs/test_report_M38.md`、`docs/test_report_M39.md`

陣列參數與整體賦值(M36,範例 `examples/array_inout.st`):`VAR_IN_OUT` / `VAR_INPUT` 可宣告為陣列並傳入整個陣列變數(元素型別與每維長度須相同,下界可不同;VAR_IN_OUT 呼叫後寫回),`b := a;` 可整體複製同形狀陣列;L5X 匯出自動改寫為 `COP(a[0], b[0], n);`。靜態檢查也會指出整數初值超出型別範圍(例 `SINT := 300`)。

列舉型別(E2a,U15):`TYPE E_Step : (IDLE := 0, CLAMP := 10, WORK := 20) := IDLE; END_TYPE`(可省略數值、基底型別寫在前 `TYPE E : DINT (…)` 或後 `(…) DINT`,一個 TYPE 區塊可放多個定義),程式中以 `E_Step#WORK`、`E_Step.WORK` 或裸名稱 `WORK` 引用;未給初值時為第一個成員(IEC)。CASE 標籤、比較、STRUCT 欄位、陣列、FB 參數、FUNCTION 回傳、`AT %MW` 皆可使用。檢查器:整數不是成員 → error(列出成員與數值)、整數是成員 → 建議改寫為 `E#X`、不同列舉互相指派/比較 → error、同名成員不明確 → error、變數遮蔽成員 → warning;U11 永假分支規則支援列舉常數。情境 `set`/`expect`/`observe`、UI 強制、CLI `--set step=WORK`、批次事件都可寫成員名稱;I/O 面板以下拉選單強制、波形以名稱顯示。matiec 交叉驗證 2 支一致。細節 `docs/test_report_E2a.md`。

列舉匯出(E2b):PLCopen 輸出原生 `<dataType><enum>`(CODESYS / TwinCAT);TIA SCL、Rockwell L5X、GX Works3 沒有使用者列舉型別 → 宣告改為基底整數型別、引用寫成數值並把名稱留在註解(`seq := 90 (*E_Seq#ALARM*);`,CASE 標籤同),檔頭列出對照表,未給初值的列舉變數明確補上第一個成員的數值;Sysmac 輸出列舉資料型別表並以成員名稱引用。降轉前後在虛擬 PLC 上逐週期一致,降轉後的程式另經 matiec 交叉驗證 2 支一致。S7-1200 / Rockwell / Mitsubishi Profile 在列舉定義行提示轉換方式。範例 `examples/enum_station.st`(含情境)。細節 `docs/test_report_E2b.md`。

功能塊實例陣列(E3a,U16):`ax : ARRAY[1..4] OF FB_Axis;`、`tm : ARRAY[0..3] OF TON;`(一維 / 多維、自訂 FB 內、VAR_GLOBAL),每個元素是獨立實例;以 `ax[i](...)`(FOR 迴圈)呼叫、`ax[k + 1].Done` 讀成員。檢查器:常數索引範圍、未加索引呼叫、成員不存在 → error,讀寫成員卻從未呼叫的實例 → warning;U12 分支內計時器規則支援實例陣列(FOR 迴圈逐一呼叫不報)。I/O 面板與波形自動列出每個元素的輸出(`ax[1].Busy`…),情境 / 批次事件 / CLI `--set` 可寫 `ax[3].MoveTime=T#3s` 強制 FB 輸入。matiec(IEC 第 2 版)不支援 FB 陣列,交叉驗證以展開版比對 2 支一致。範例 `examples/fb_array_axes.st`(四軸定位,含情境)。細節 `docs/test_report_E3a.md`。

實例陣列匯出(E3b):PLCopen 以 `<array><baseType><derived name="FB_Axis"/>` 輸出(TC6 XSD 通過);**Siemens SCL:TIA 的 OB 沒有靜態區,有靜態變數或 FB 實例的 PROGRAM `P` 改為 `FUNCTION_BLOCK "P_FB"` + 背景 DB `"P_DB"` + 只呼叫 `"P_DB"();` 的 `ORGANIZATION_BLOCK "P"`**,實例陣列成為 FB Static 區的多重背景陣列,`TON` / `CTU` 型別改為 `TON_TIME` / `CTU_INT`(呼叫寫法不變);Rockwell L5X:自訂 FB 實例陣列 → AOI 標籤陣列(`ax[i].Go := x; FB_Cnt(ax[i]);`,下界須為 0,改寫前後在虛擬 PLC 上逐週期一致),標準 FB 陣列明確拒絕並說明 `FBD_TIMER` + `TONR` 改寫;GX Works3 / Sysmac 明確拒絕(寫法未經實機確認)。S7 / Rockwell / Mitsubishi / Omron Profile 在實例陣列宣告行提示轉換方式;實機驗證清單新增 HV-S10 / HV-R11 / HV-C9 與探測程式 `examples/hw_validation/e3b_fb_array0.st`。細節 `docs/test_report_E3b.md`。

ARRAY OF STRUCT 的 STRUCT 含陣列欄位(M41,範例 `examples/recipe_slots.st`):`slots[i].setp[j]` 讀寫(含多維外層/內層、巢狀 STRUCT)、元素初值 `[(setp := [10, 20, 30]), ...]`、元素與單一 STRUCT 互相整體複製、元素的陣列欄位可整體讀寫 `b := slots[i].setp;` 或傳入 `VAR_IN_OUT`(呼叫後寫回該元素)。情境/波形/強制輸入的名稱為 `slots[2].setp[1]`。
PLCopen 可加 `--validate` 以官方 TC6 v2.01 XSD(`plc_st/schemas/`)驗證結構,失敗時 exit 1(需 `pip install lxml`)。
