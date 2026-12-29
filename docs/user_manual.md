# PLC ST Auto 使用者操作手冊

[English version](user_manual_en.md)(內容相同;兩份由 `tools/manual_sync.py` 檢查同步)

適用版本:1.0.0rc1(`plc-st --version`、Web UI「設定」頁「關於」卡片可查詢)· 撰寫日期:2026-12-07 · 逐節稽核:2026-12-18 · 最近更新:2026-12-23(完整功能測試後修訂)

**依功能找章節**:見 [2.1 功能索引](#21-功能索引依功能找章節)(每個功能的 Web UI 位置、指令列與章節)。

PLC ST Auto 把「控制需求」變成可匯入 PLC 工程軟體的 IEC 61131-3 Structured Text(ST),流程是:

**需求輸入 → LLM 產生(可搭配 RAG 文件)→ 靜態檢查 → 虛擬 PLC 模擬 → 情境測試 → 匯出到各廠牌格式**

本手冊用一個完整例子從頭走到尾:題庫 **BM-02「馬達正逆轉互鎖 + 換向停頓時間」**
(檔案在 `plc_st/benchmark_tasks/02_fwd_rev_interlock/`:`requirement.md` 需求、`points.csv` 點位表、
`scenario.json` 驗收情境、`reference.st` 參考解)。每一步都有 Web UI 操作與對應的指令列寫法。

> **使用前請先了解**
> - 產生的程式**一定要由人審查**,並在廠牌官方工程軟體編譯、在實機或廠牌模擬器上測試後才能上線。本工具的虛擬 PLC 與檢查器
>   是開發輔助,**目前尚未在任何實體 PLC 上驗證過匯入結果**(待驗證項目整理在 `docs/hardware_validation_checklist.md`)。
> - 方言警告是保守的啟發式規則,「沒有警告」**不代表**目標 IDE 一定能編譯。
> - Web UI **沒有登入驗證**,只應在本機或可信任的網路使用(其他網站的網頁送來的請求會被拒絕,見 [1.3](#13-確認安裝))。
> - **非安全等級(Non-Safety-Rated)控制邏輯**:本工具產生的是一般控制程式,不是安全等級程式。急停與高風險保護必須實作在
>   認證的安全 PLC / 安全繼電器(ISO 13849 / IEC 61508),主控程式中的安全條件只算功能層備援。
>   「靜態檢查 0 錯、情境全部通過」**不代表**可直接用於實機(工控安全檢查見 [6.1](#61-工控安全檢查safety))。

## 目錄
1. [安裝與啟動](#1-安裝與啟動)
   - [1.1 用 pip 安裝(建議)](#11-用-pip-安裝建議) · [1.2 用 Docker(只跑 Web UI,不用裝 Python)](#12-用-docker只跑-web-ui不用裝-python) · [1.3 確認安裝](#13-確認安裝)
2. [介面總覽](#2-介面總覽)
   - [2.1 功能索引(依功能找章節)](#21-功能索引依功能找章節)
3. [步驟一:需求與點位表](#3-步驟一需求與點位表)
4. [步驟二:設定 LLM](#4-步驟二設定-llm)
5. [步驟三:產生 ST](#5-步驟三產生-st)
   - [5.1 依廠牌 Profile 的平台規則](#51-依廠牌-profile-的平台規則) · [5.2 token 用量與估算費用](#52-token-用量與估算費用) · [5.3 多 POU 工作區(先逐一產生並驗證 FB,再組裝主程式)](#53-多-pou-工作區先逐一產生並驗證-fb再組裝主程式)
6. [步驟四:靜態檢查與廠牌 Profile](#6-步驟四靜態檢查與廠牌-profile)
   - [6.1 工控安全檢查(safety:)](#61-工控安全檢查safety) · [6.2 列舉型別(ENUM)](#62-列舉型別enum) · [6.3 功能塊實例陣列(多軸、多泵、多工站)](#63-功能塊實例陣列多軸多泵多工站) · [6.4 控制規格檢查(spec)](#64-控制規格檢查spec) · [6.5 AI 規格訪談(從客戶需求開始)](#65-ai-規格訪談從客戶需求開始)
7. [步驟五:虛擬 PLC 模擬](#7-步驟五虛擬-plc-模擬)
   - [7.1 互動模擬](#71-互動模擬) · [7.2 批次執行與波形](#72-批次執行與波形) · [7.3 長時程模擬(計時器快轉)](#73-長時程模擬計時器快轉) · [7.4 波形訊號篩選與釘選](#74-波形訊號篩選與釘選) · [7.5 機架視圖(S7-1200)](#75-機架視圖s7-1200) · [7.6 類比模組換算(原始值 ⇄ 工程值、斷線與超量程)](#76-類比模組換算原始值--工程值斷線與超量程)
8. [步驟六:情境測試](#8-步驟六情境測試)
   - [8.1 載入與執行](#81-載入與執行) · [8.2 失敗時怎麼看](#82-失敗時怎麼看) · [8.3 產生時用情境驗證](#83-產生時用情境驗證) · [8.4 CASE 狀態覆蓋率](#84-case-狀態覆蓋率) · [8.5 設備回授模型](#85-設備回授模型)
9. [步驟七:匯出到各廠牌](#9-步驟七匯出到各廠牌)
   - [9.1 匯出卡片](#91-匯出卡片) · [9.2 匯出時常見的不支援原因](#92-匯出時常見的不支援原因) · [9.3 點位表 → 各廠牌標籤表](#93-點位表--各廠牌標籤表) · [9.4 現場電氣 / 接線假設檢核卡(匯出前確認)](#94-現場電氣--接線假設檢核卡匯出前確認)
10. [選擇機型與模組(S7-1200)](#10-選擇機型與模組s7-1200)
    - [10.1 選擇 CPU 與模組](#101-選擇-cpu-與模組) · [10.2 位址配置與交叉檢查](#102-位址配置與交叉檢查) · [10.3 機架燈號跟著模擬](#103-機架燈號跟著模擬) · [10.4 類比換算與情境](#104-類比換算與情境) · [10.5 位址依機架匯出與實機對照表](#105-位址依機架匯出與實機對照表)
11. [RAG 文件庫](#11-rag-文件庫)
    - [11.1 範例廠內 SOP(一鍵載入)](#111-範例廠內-sop一鍵載入)
12. [手機、平板與寬螢幕](#12-手機平板與寬螢幕)
13. [指令列完整流程](#13-指令列完整流程)
14. [實務題庫與 LLM 評測](#14-實務題庫與-llm-評測)
    - [14.1 實務題庫](#141-實務題庫) · [14.2 LLM 評測](#142-llm-評測) · [14.3 真實模型產生範例(BM-02 · gpt-5-mini)](#143-真實模型產生範例bm-02--gpt-5-mini)
15. [綜合演練:大型多軸範例(四柱同步升降平台)](#15-綜合演練大型多軸範例四柱同步升降平台)
    - [15.1 載入範例、逐一驗證三個 POU](#151-載入範例逐一驗證三個-pou) · [15.2 情境測試:21 條設備回授、8 條不變式、5 h 長時程](#152-情境測試21-條設備回授8-條不變式5-h-長時程) · [15.3 模擬:機架回放與釘選波形](#153-模擬機架回放與釘選波形) · [15.4 匯出 S7-1200:SCL 與現場假設](#154-匯出-s7-1200scl-與現場假設) · [15.5 指令列對照](#155-指令列對照)
16. [綜合演練:從客戶需求到 PLC(小型地熱輔機)](#16-綜合演練從客戶需求到-plc小型地熱輔機)
    - [16.1 客戶需求 → AI 草稿 → 逐題回答](#161-客戶需求--ai-草稿--逐題回答) · [16.2 人工整理與簽核](#162-人工整理與簽核) · [16.3 依單元建立工作區、逐一驗證](#163-依單元建立工作區逐一驗證) · [16.4 規格能抓到哪些錯誤](#164-規格能抓到哪些錯誤) · [16.5 機架模擬與匯出](#165-機架模擬與匯出)
17. [疑難排解](#17-疑難排解)
18. [附錄:檔案格式與快捷鍵](#18-附錄檔案格式與快捷鍵)
    - [18.1 點位表 CSV](#181-點位表-csv) · [18.2 情境 JSON](#182-情境-json) · [18.3 快捷鍵](#183-快捷鍵) · [18.4 介面用語中英對照](#184-介面用語中英對照)

---

## 1. 安裝與啟動

### 1.1 用 pip 安裝(建議)
需要 Python 3.10 以上。在 repo 根目錄:
```
pip install ".[xsd]"      # [xsd] 會一併安裝 lxml,用於 PLCopen TC6 XSD 驗證;不需要可只寫 pip install .
plc-st --version          # 例:plc-st 1.0.0rc1
plc-st serve              # Web UI:瀏覽器開 http://127.0.0.1:8765
```
核心功能不需要任何外部套件。安裝後 `plc-st <指令>` 與 `python -m plc_st <指令>` 完全相同;Web UI、PLCopen XSD、30 題實務題庫都隨套件安裝。
不想安裝也可以直接在 repo 內用 `python -m plc_st <指令>`。

### 1.2 用 Docker(只跑 Web UI,不用裝 Python)
```
docker build -t plc-st .
docker run --rm -p 127.0.0.1:8765:8765 plc-st                     # 開 http://127.0.0.1:8765
docker run --rm -p 127.0.0.1:8765:8765 -e OPENAI_API_KEY plc-st   # 伺服器端 LLM 金鑰(UI 沒填 API Key 時使用)
```
- `-p` 請綁 `127.0.0.1`:伺服器設了 API 金鑰時,連得到這個埠的人都能用你的金鑰呼叫 LLM。
- 容器內附範例 `/opt/plc-st/examples`。連主機上的 Ollama:加 `--add-host=host.docker.internal:host-gateway`,
  UI 的 Base URL 填 `http://host.docker.internal:11434`。
- 指令列也能在容器裡跑:`docker run --rm -v "$PWD:/work" --user "$(id -u):$(id -g)" plc-st plc-st check /work/main.st`。

### 1.3 確認安裝
```
python tools/check_install.py --bin <venv>/bin/plc-st     # 在 repo 外驗證安裝版
python tools/check_install.py --url http://127.0.0.1:8765 # 驗證執行中的 Web 服務
```
`serve` 預設只聽 `127.0.0.1`;`--host 0.0.0.0` 會對外開放並印出「無登入驗證」警告,只在容器或可信任網路使用。

**只服務自己的頁面**:其他網站的網頁對本機伺服器送出的請求(瀏覽器會帶不同的 `Origin`)、把別的網域名稱指到本機的請求,一律回 HTTP 403。
經反向代理或開發環境的轉址服務開啟時,用 `--allow-host` 放行那個主機名稱(可重複):
```
plc-st serve --allow-host plc.example.com
```

---

## 2. 介面總覽

![介面總覽:① 頂列 ② 狀態列 ③ 頁籤導覽 ④ ST 程式碼 ⑤ 頁籤內容 ⑥ 問題 / 輸出(畫面為第 15 節多軸範例逐一驗證完成後的「產生」頁)](screenshots/f1b/01_overview_annotated.png)

| # | 區域 | 說明 |
|---|---|---|
| ① | 頂列 | 廠牌 **Profile** 下拉(影響檢查、方言警告、溢位行為、送給 LLM 的平台規則與 I/O 位址的解讀)、**雙頁籤**(視窗寬度 ≥ 1600 px 才出現)、主題(自動 / 亮 / 暗) |
| ② | 狀態列 | 檢查、模擬、情境、LLM 四個狀態膠囊:點「檢查」打開下方的問題清單,點「模擬」「情境」「LLM」切到模擬 / 測試 / 設定頁 |
| ③ | 頁籤導覽 | **規格 / 產生 / 模擬 / 測試 / 匯出 / 文件 / 設定**,鍵盤 `Alt`+`0`~`6`(從客戶需求開始 = `Alt`+`0`「規格」);手機改為底部導覽列(見 [第 12 節](#12-手機平板與寬螢幕)) |
| ④ | ST 程式碼 | 編輯器:行號、語法色彩、輸入後自動檢查並在行號標記錯誤 / 警告;下方可載入 `.st`、「靜態檢查」、「下載 .st」 |
| ⑤ | 頁籤內容 | 目前頁籤的卡片(見下表) |
| ⑥ | 問題 / 輸出 | 檢查結果(錯誤 / 警告數)與問題清單,點一行就跳到程式該行 |

④ 與 ⑤ 中間的分欄把手可拖曳(或聚焦後用 ←/→,雙擊還原)。介面會在瀏覽器記住 provider、model、Base URL、修正輪數、Profile、模擬參數、
分欄寬度與程式碼草稿、需求文字、點位表,以及控制規格、多 POU 工作區、機架組態、波形的釘選與假設檢核卡的勾選;**API Key 一律不儲存**
(「設定」頁「介面記憶」卡片可取消「記住程式碼草稿」—— 需求文字、點位表、控制規格與工作區也會立即清掉 —— 或「清除記憶」)。

**各頁籤的卡片**(由上而下;連結為本手冊的章節):

| 頁籤 | 卡片與主要元件 |
|---|---|
| **規格** | **客戶需求 → 控制規格**:需求文字、「AI 擬出規格草稿」、載入範例 / 匯入 / 下載規格 JSON · **規劃摘要**:單元、I/O 估算、建議機架、「重新規劃機架」 · **待確認問題**:逐題回答、「帶入回答再整理」 · **完整度**:百分比與待補清單(點項目跳到欄位) · **規格內容**:「檢視 / 編輯」表格、「新增單元」、合併單元、「復原」、JSON 編輯 · **簽核** · **用規格產生**:「產生此單元(單一程式)」、「依單元建立多 POU 工作區」、情境骨架 / 點位表 / 建議機架送到其他頁、「檢查編輯器程式」([6.5](#65-ai-規格訪談從客戶需求開始)) |
| **產生** | **需求輸入**:右上角「單一程式 / 多 POU 工作區」切換([5.3](#53-多-pou-工作區先逐一產生並驗證-fb再組裝主程式));需求文字與上傳、點位表 CSV 與點位預覽、「點位表 → VAR 宣告」、「匯出標籤表」與「位址定址」([3](#3-步驟一需求與點位表)、[9.3](#93-點位表--各廠牌標籤表));工作區的 POU 分頁與範例選單 · **LLM 產生**:「使用控制規格」(有規格時出現)、「使用 RAG 文件檢索」、「以「測試」頁情境驗證並修正」、「產生 ST」(工作區時為「逐一產生 / 驗證」)、非安全等級提示([5](#5-步驟三產生-st)) · **現場電氣 / 接線假設**檢核卡(產生後或程式有假設註解時出現,[9.4](#94-現場電氣--接線假設檢核卡匯出前確認)) · **產生流程**時間軸:每輪結果、差異 / 套用、tokens 與估算費用([5.2](#52-token-用量與估算費用)) |
| **模擬** | **虛擬 PLC**:執行 / 暫停 / 單步 / 重設 / 斷電重啟、速度、掃描週期、批次週期數、「套用設備回授規則」、I/O 面板([7.1](#71-互動模擬)) · **機架(S7-1200)**:機架組態、機架圖與燈號、類比輸入模擬、交叉檢查、通道表([7.5](#75-機架視圖s7-1200)、[7.6](#76-類比模組換算原始值--工程值斷線與超量程)、[第 10 節](#10-選擇機型與模組s7-1200)) · **波形**:批次執行(輸入事件、時間長度、長時程模式)、訊號列(全部 / 輸入 / 輸出 / 釘選、搜尋)([7.2](#72-批次執行與波形)–[7.4](#74-波形訊號篩選與釘選)) |
| **測試** | **情境測試**:表格 / JSON、🛡 全域不變式、步驟表與變數晶片、🔌 設備回授規則、「載入情境 JSON 檔」、「執行情境」、結果(含長時程摘要)與 **CASE 狀態覆蓋率**([第 8 節](#8-步驟六情境測試)) |
| **匯出** | 🧩 位址依機架提示(設定了機架時)、現場電氣 / 接線假設檢核卡、6 種格式卡片(下載 / 預覽 / 方言警告)、非安全等級提示([第 9 節](#9-步驟七匯出到各廠牌)) |
| **文件** | **RAG 文件庫**:Embedder、「加入索引」、「載入範例廠內 SOP」、已索引文件 · **檢索測試**與範例查詢 · **試用:依範例 SOP 產生程式**(載入範例 SOP 後出現)([第 11 節](#11-rag-文件庫)) |
| **設定** | **LLM 設定**:Provider、Model、API Key、Base URL、自動修正輪數、最大輸出 tokens、輸入 / 輸出單價([第 4 節](#4-步驟二設定-llm)) · **介面記憶** · **關於**(版本) |

### 2.1 功能索引(依功能找章節)
v1.0 的每個功能在 Web UI 的位置、對應的指令列與詳細說明(標 E1–E17 的是 v1.0 衝刺階段 E 新增的功能):

| 功能 | Web UI 位置 | 指令列 | 手冊 |
|---|---|---|---|
| 需求與點位表 | 產生 → 需求輸入 | `plc-st tags` | [3](#3-步驟一需求與點位表) |
| LLM 產生與自動修正 | 產生 → LLM 產生、產生流程 | `plc-st generate` | [5](#5-步驟三產生-st) |
| 依 Profile 的平台規則(E5) | ① 頂列 Profile | `plc-st generate --profile` | [5.1](#51-依廠牌-profile-的平台規則) |
| tokens 與估算費用(E5) | 產生流程時間軸、設定 → 輸入 / 輸出單價 | `plc-st generate --price` | [5.2](#52-token-用量與估算費用) |
| 多 POU 工作區(E8) | 產生 → 需求輸入「多 POU 工作區」 | `plc-st workspace`、`plc-st merge`、`plc-st test --pou` | [5.3](#53-多-pou-工作區先逐一產生並驗證-fb再組裝主程式) |
| 靜態檢查與方言警告 | ④ 編輯器、⑥ 問題 / 輸出 | `plc-st check --profile` | [6](#6-步驟四靜態檢查與廠牌-profile) |
| 工控安全檢查 `safety:`(E1) | ⑥ 問題 / 輸出、點位預覽 | `plc-st check` | [6.1](#61-工控安全檢查safety) |
| 列舉型別 ENUM(E2) | 編輯器、I/O 面板下拉選單、匯出 | `plc-st check`、`plc-st export` | [6.2](#62-列舉型別enum) |
| 功能塊實例陣列(E3) | I/O 面板、波形、匯出 | `plc-st run`、`plc-st export` | [6.3](#63-功能塊實例陣列多軸多泵多工站) |
| 互動模擬、批次波形 | 模擬 → 虛擬 PLC、波形 | `plc-st run --at` | [7.1](#71-互動模擬)、[7.2](#72-批次執行與波形) |
| 長時程模擬(計時器快轉,E6) | 模擬 → 波形「時間長度」「長時程模式」;情境測試自動快轉 | `plc-st test --no-fast` | [7.3](#73-長時程模擬計時器快轉) |
| 波形訊號篩選與釘選(E9) | 模擬 → 波形的訊號列 | — | [7.4](#74-波形訊號篩選與釘選) |
| S7-1200 機架視圖(E11 H0 / H3) | 模擬 → 機架(S7-1200) | `plc-st hw check` | [7.5](#75-機架視圖s7-1200)、[10.3](#103-機架燈號跟著模擬) |
| 類比模組換算(E11 H4) | 機架 → 類比輸入模擬、通道表「量程」 | `plc-st test --rack` | [7.6](#76-類比模組換算原始值--工程值斷線與超量程)、[10.4](#104-類比換算與情境) |
| 情境測試與逐週期不變式 | 測試 → 情境測試 | `plc-st test` | [8](#8-步驟六情境測試) |
| CASE 狀態覆蓋率(E4) | 測試 → CASE 狀態覆蓋率 | `plc-st test --require-coverage` | [8.4](#84-case-狀態覆蓋率) |
| 設備回授模型(E7) | 測試 → 🔌 設備回授規則;模擬 →「套用設備回授規則」 | `plc-st test`、`plc-st run --feedback` | [8.5](#85-設備回授模型) |
| 匯出 6 種格式 | 匯出 → 格式卡片 | `plc-st export --format` | [9.1](#91-匯出卡片) |
| 標籤表、位址依機架(E11 H5) | 產生 → 匯出標籤表;匯出 → 🧩 位址依機架 | `plc-st tags --format --rack` | [9.3](#93-點位表--各廠牌標籤表)、[10.5](#105-位址依機架匯出與實機對照表) |
| 現場假設檢核卡(E10) | 產生 / 匯出 → 現場電氣 / 接線假設 | `plc-st assumptions` | [9.4](#94-現場電氣--接線假設檢核卡匯出前確認) |
| 控制規格:完整度、簽核、程式與規格一致(E13) | 規格 → 完整度、簽核;用規格產生 →「檢查編輯器程式」 | `plc-st spec check`、`plc-st spec sign`、`plc-st check --spec` | [6.4](#64-控制規格檢查spec) |
| 規格 → 情境骨架 / 不變式 / prompt / 檔頭安全責任(E14) | 規格 → 用規格產生;產生 →「使用控制規格」 | `plc-st spec scenario`、`plc-st generate --spec`、`plc-st test --spec`、`plc-st export --spec` | [6.4](#64-控制規格檢查spec) |
| AI 規格訪談:需求文字 → 單元拆解 / 機架建議 / 規格草稿 / 待確認問題(E15) | 「規格」頁籤(Alt+0) | `plc-st spec draft`、`plc-st spec refine` | [6.5](#65-ai-規格訪談從客戶需求開始) |
| 規格表格編輯、單元合併、依單元建立多 POU 工作區(E16) | 規格 → 規格內容「編輯」、用規格產生 | `plc-st spec workspace`、`plc-st spec merge-units`、`plc-st spec rename-unit`、`plc-st spec replan` | [6.5](#65-ai-規格訪談從客戶需求開始) |
| 硬體型錄、機架組態與位址配置(E11 H1 / H2) | 模擬 → 機架 → 機架組態 | `plc-st hw list`、`plc-st hw show`、`plc-st hw assign`、`plc-st hw sheet`、`plc-st check --rack` | [10.1](#101-選擇-cpu-與模組)、[10.2](#102-位址配置與交叉檢查) |
| RAG 文件庫、範例廠內 SOP(E9) | 文件 | `plc-st index --sample`、`plc-st search` | [11](#11-rag-文件庫)、[11.1](#111-範例廠內-sop一鍵載入) |
| 手機、平板、雙頁籤 | 底部導覽(≤ 820 px)、頂列「雙頁籤」(≥ 1600 px) | — | [12](#12-手機平板與寬螢幕) |
| 實務題庫、LLM 評測 | — | `plc-st bench`、`plc-st eval --suite` | [14](#14-實務題庫與-llm-評測) |
| 從客戶需求到 PLC 的完整範例(E17) | 規格 → 範例需求 / 範例規格;產生 → 多 POU 工作區 → 範例選單 | `plc-st workspace examples/geothermal/geothermal_ws.json` | [16](#16-綜合演練從客戶需求到-plc小型地熱輔機) |
| 大型多軸綜合範例(E12) | 產生 → 多 POU 工作區 → 範例選單 | `plc-st workspace examples/multiaxis/lift4_ws.json` | [15](#15-綜合演練大型多軸範例四柱同步升降平台) |

---

## 3. 步驟一:需求與點位表

在「**產生**」頁的「需求輸入」卡片:

1. **需求文字**:直接打字,或按「選擇檔案」上傳 `.txt` / `.md`(本例上傳 `requirement.md`)。
   寫清楚輸入/輸出名稱、互鎖與安全條件、時間值、上電行為;越具體,LLM 越不需要猜。
2. **點位表 CSV**:貼上(可直接從 Excel 複製表格)或上傳(本例 `points.csv`)。右下方會即時預覽每一列的方向、位址與錯誤,並統計輸入/輸出數量。
3. 需要時可按「**點位表 → VAR 宣告**」把點位表直接轉成宣告貼到編輯器,或在「匯出標籤表」選廠牌下載標籤表(見 [9.3](#93-點位表--各廠牌標籤表))。

卡片右上角的「單一程式 / 多 POU 工作區」:一般程式用「單一程式」(本章的例子);多軸、多泵這類大型設備可切到「多 POU 工作區」,
先逐一產生並驗證功能塊再組裝主程式(見 [5.3](#53-多-pou-工作區先逐一產生並驗證-fb再組裝主程式)、[第 15 節](#15-綜合演練大型多軸範例四柱同步升降平台))。

![需求與點位表](screenshots/D2/01_requirement_tags.png)

點位表格式(第一列為表頭;分隔符號可以是逗號、TAB 或分號,依表頭自動判斷):
```
name,type,direction,init,comment,address
fwd_btn,BOOL,IN,,正轉按鈕,
fwd,BOOL,OUT,,正轉接觸器,%QX0.0
```
- `direction`:`IN` / `OUT` / `INOUT` / `VAR` / `CONST` / `RETAIN`;`address`(選用)填 IEC 直接位址,如 `%IX0.0`、`%QW2`。
- 接線極性(選用,E13):`contact`(`NO` / `NC`)、`active`(TRUE 代表什麼,例「未按下」)、`fail_state`(斷線時讀到的值)、
  `safety`(`none` / `backup` / `hardwired`)。有填時 VAR 宣告與各廠牌標籤表的註解會帶上 `[NC; TRUE=未按下; 斷線=FALSE; 安全=hardwired]`,
  並可用控制規格檢查極性(見 [6.4](#64-控制規格檢查spec));沒有這些欄位的舊點位表照常可用。
- 點位預覽的「說明」欄會一併顯示接線極性。已經有控制規格時,「規格」頁的「點位表 → 產生頁」可直接帶入(見 [6.5](#65-ai-規格訪談從客戶需求開始))。
- 檔案編碼:UTF-8、有 BOM 的 UTF-16、**Big5** 都能讀(繁體中文 Windows 的 Excel「CSV(逗號分隔)」存出來是 Big5);不是文字的檔案會說明,不會顯示亂碼。
- 名稱是 ST 保留字(例 `IF`)→ 錯誤;型別不是標準 IEC 型別(例 `INTT`)→ 提醒(可能是打錯字,也可能是程式裡自訂的 TYPE)。
- 註解裡有半形逗號時請用雙引號包起來,例如 `stop,BOOL,IN,,"停止按鈕(NC,紅色)"`。沒加引號時點位預覽會標示「✘ 1 處錯誤」,
  並指出是哪一欄多了逗號、附上加好引號的整列可直接複製。
- **點位表有錯誤時按「產生 ST」不會呼叫 LLM**:產生頁會列出每一處錯誤(行號 + 原因),選取點位表中出錯的那一行並把預覽捲到錯誤列;
  修正後再按一次即可。指令列 `generate --tags` 也一樣先檢查,有錯誤時 exit 1、不呼叫 LLM。

---

## 4. 步驟二:設定 LLM

在「**設定**」頁選擇 Provider、Model,填 API Key:

![LLM 設定](screenshots/D2/02_llm_settings.png)

| Provider | 金鑰(UI 留空時改用伺服器環境變數) | 預設 Model(Model 欄留空時) | 備註 |
|---|---|---|---|
| `openai` | `OPENAI_API_KEY` | `gpt-4o` | 可填 `gpt-5.4-mini` 等(`gpt-5-mini` 已於 2026-12 下架,HTTP 404);Base URL 可指向相容 OpenAI API 的服務 |
| `claude` | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5` | |
| `gemini` | `GEMINI_API_KEY` | `gemini-2.5-flash` | 原預設 `gemini-2.0-flash` 已被 Google 下架(HTTP 404),1.0 起改為 2.5 |
| `ollama` | 不需要 | `llama3.1` | 本機模型,Base URL 預設 `http://localhost:11434` |
| `mock` | 不需要 | `demo` | **離線示範**,不是真的 LLM:依點位表產生簡單自保持程式,初稿故意少一個宣告以展示修正流程 |

- API Key 只送到你自己啟動的本機伺服器,不會存在瀏覽器;錯誤訊息也不會帶出金鑰。切換 Provider 時,金鑰、Model 與 Base URL 會換成那一家填過的值(沒填過就是空白),
  不會把上一家的金鑰送到另一家;切回去時還原(只留在這個頁面,重新整理後要再填金鑰)。「文件」頁的 Embedder 與 Embedding API Key 也一樣。
- **自訂 Base URL**:要以 `http://` 或 `https://` 開頭,並在「API Key」欄填入該服務自己的金鑰(不需要金鑰的本機服務可填任意文字)。
  伺服器環境變數的金鑰只會送到官方網址 —— 否則任何連得到伺服器的人都能填自己的網址把金鑰要走。
- 「自動修正輪數」(預設 3):檢查或情境不通過時,把錯誤回饋給 LLM 再改的最多次數,0 表示只產生初稿。
- 「最大輸出 tokens」(空白 = 預設):LLM 單次回應的輸出上限。Claude 預設 32000(v1.0.0rc1 以前固定 4096,之後調為 8192、16384;`claude-haiku-5-5` 會先思考,思考的 tokens 也算在上限內,多狀態機程式用 16384 仍會被截斷,2026-12-27 起改為 32000)。這只是上限,沒用到的部分不計費;
  OpenAI / Gemini / Ollama 預設沿用服務端設定。回應因達到上限被截斷時,產生頁會直接說明(例:`stop_reason=max_tokens … max_tokens=32000`)
  並提供「調高「最大輸出 tokens」」按鈕;更大的程式可再調高(例 64000)。OpenAI 推理模型(gpt-5 系列)的上限包含推理 token。
- 「輸入單價 / 輸出單價」(USD / 百萬 tokens,可選):填入後「產生流程」時間軸會估算每輪與總計費用(見 [5.2](#52-token-用量與估算費用))。
  **本工具不內建任何價格**,請依 provider 官方價目表自行填寫;單價會記在這台瀏覽器,改單價時時間軸即時重算。
- 頁面最下方「關於」顯示版本,回報問題時請附上。

---

## 5. 步驟三:產生 ST

回到「**產生**」頁,在「LLM 產生」卡片按「**產生 ST**」。

- **使用控制規格**(「規格」頁有規格時出現,E16):勾選後 prompt 帶入設定值、接線極性、互鎖與安全責任,每一輪除了靜態檢查也核對程式與規格一致、
  互鎖在每個掃描週期成立,程式檔頭附上規格的極性與簽核狀態。旁邊顯示單元、完整度、簽核狀態與規格雜湊;規格有錯誤時不會呼叫 LLM(見 [6.5](#65-ai-規格訪談從客戶需求開始))。
- **點位表**(沒有使用控制規格時):每一輪都核對程式是否照點位表宣告。漏掉的點位、改了的名稱、不同的型別 / 位址 / 常數值是錯誤,會要求 LLM 改回來;
  點位表沒寫位址、程式自己加了位址時是警告,請對照接線確認。
- **使用 RAG 文件檢索**:勾選後,會從「文件」頁建立的索引取出相關片段放進 prompt(見 [第 11 節](#11-rag-文件庫))。
- **以「測試」頁情境驗證並修正**(預設勾選):靜態檢查通過後,再用「測試」頁目前的情境在虛擬 PLC 跑一次,不符的步驟也回饋給 LLM 修正。
  第一次產生時測試頁通常還是內建的馬達範例情境;如果情境直接設定/比對的變數(不含 `t.Q` 這類 FB 成員)**既不在點位表、也沒出現在需求文字**,
  系統會自動略過情境驗證並在按鈕旁說明(例:「已略過情境驗證:情境變數 start, motor 不在點位表也不在需求文字」),
  避免修正輪被不相干的情境耗掉。要用情境驗證,請先到「測試」頁載入這個程式的情境(見 [8.3](#83-產生時用情境驗證))。
  情境 JSON 本身有錯(少括號、不變式語法錯誤……)時直接說明,不會呼叫 LLM。

產生過程以串流顯示在「**產生流程**」時間軸:每完成一輪就更新編輯器、錯誤標記與狀態列,進行中可按「■ 停止」(已完成的輪次會保留;正在進行的那一次呼叫服務端仍會算完並計費,之後不再送出)。

![產生流程時間軸](screenshots/D2/03_generate_timeline.png)

時間軸怎麼讀:
- 每一列是一輪(初稿、第 1 輪修正…),顯示 ✔ 通過或 ✘ 錯誤數、耗時、行數,以及該輪的錯誤內容。
- 「**差異**」顯示這一輪相對上一輪改了哪些行(綠色為新增);「**套用**」把那一輪的程式碼放回編輯器。
- 最後的程式碼會自動放進左側編輯器。編輯器裡原本有你自己寫或改過的程式時,時間軸標頭會出現「**還原原本的程式**」,按下就換回來(工作區合併後也有)。
- 「**↻ 自動重試**」與次數:服務忙碌(HTTP 429 或 5xx)時工具會自己重送,最多 3 次,間隔 2、4、8 秒;服務要求等更久時照它的秒數(超過 60 秒就不等,直接說明)。
  等待期間該列顯示「服務忙碌(HTTP 429),約 2 秒後自動重試(1/3)」,這時按「■ 停止」不會再送出。
  逾時不會重送(那一次可能已經計費);額度用完、金鑰錯誤這類重送也沒有用的錯誤會立刻顯示。指令列、工作區、規格訪談與 embedding 也一樣。
  次數可用環境變數 `PLC_ST_LLM_RETRIES` 調整(0–10,`0` = 不重試)。

> **截圖說明**:為了讓畫面可重現,本手冊第 5、8.3 節截圖中的 LLM 回應來自 `tests/ui_d2.js` 的本機固定回應端點
> (Model 顯示為 `demo-fixed-reply`,內容為題庫參考解,初稿故意少宣告 `coast : TOF`)。真實模型的輸出每次都不同,
> 實際表現見 [14.2](#142-llm-評測)(三家模型 44 題)、[14.3](#143-真實模型產生範例bm-02--gpt-5-mini) 與 `docs/eval_report_20261227_claude.md`。

**產生之後一定要讀程式**:確認互鎖、停止優先、上電狀態等安全條件確實寫在程式裡,而不是只「通過了這次的測試」。

**現場假設**:system prompt 要求 LLM 在程式檔頭以固定格式 `(* ASSUMPTIONS: - … *)` 列出程式依賴的接線前提
(停止鈕 NO / NC、急停迴路、感測器極性、換相死區…)。產生完成後「LLM 產生」卡片下方出現「⚠️ 現場電氣 / 接線假設確認」卡,
請逐項到現場確認後勾選(見 [9.4](#94-現場電氣--接線假設檢核卡匯出前確認))。

### 5.1 依廠牌 Profile 的平台規則

產生時,頁面右上角選的**廠牌 Profile** 會決定送給 LLM 的 system prompt 多帶哪些「平台規則」(1.0 起;原本只寫一行 `Target vendor: rockwell`,
實測 LLM 仍照 IEC 習慣寫 `R_TRIG`、`T#5s`,檢查時才冒出一堆方言警告)。規則由檢查器與匯出器使用的同一份方言知識自動產生,
說的都是「目標平台沒有、匯出會中止或會出方言警告」的寫法;程式仍是在虛擬 PLC 上模擬的 IEC 61131-3 ST,所以**不會**要求 LLM 寫
廠牌專屬指令(例如 Rockwell 的 `TONR` 在這裡無法模擬)。

| Profile | 主要規則(節錄) |
|---|---|
| 所有 Profile | `END_IF;` `END_CASE;` 等每個敘述都要加分號(既有真實 LLM 輸出中最常見的方言警告);不用 `STEP`、`R_EDGE`、`EN`、`PID` 等關鍵字或標準名稱當變數名 |
| `siemens-s7-1200` | 不宣告 `LINT`/`ULINT`/`LWORD`/`LTIME`/`DT`;寫 IEC ST 而不是 TIA SCL 原始檔(不加 `#`、不寫 `"DB".member`、`REGION`);PROGRAM 會匯出成 `FB "P_FB"` + 背景 DB + OB,所以 PROGRAM 不用 VAR_IN_OUT、其他 POU 不要叫 `P_FB`/`P_DB`;計時器寫 IEC 的 `TON`(匯出改 `TON_TIME`);直接位址只放在 PROGRAM;不用 VAR_GLOBAL;保留字 `DB`、`FB`、`OB`、`REGION`… |
| `siemens-s7-1500` | 同上,但型別沒有限制 |
| `rockwell` | 只用 BOOL/SINT/INT/DINT/LINT/REAL/LREAL/STRING;時間一律 DINT 毫秒(`PT := FillTime_ms`,不寫 `T#`);邊緣偵測手寫 one-shot、自保持寫布林式(不用 `R_TRIG`/`RS`);不用 `TP`、不宣告計時器陣列;陣列從 0 起算;沒有 VAR_TEMP / VAR_GLOBAL / 自訂 FUNCTION;STRING / STRUCT 欄位不給初值 |
| `mitsubishi` | 不宣告 64 位元與日期時間型別;標籤名稱不可像 MELSEC 裝置(`T1`、`C5`、`M100`、`Y1F`…,改 `tDelay`、`cntParts`);全部寫在一個 PROGRAM(匯出不支援自訂 FUNCTION_BLOCK) |
| `omron` | 用 `TIME`(已是 64 位元),不用 `LTIME`;全部寫在一個 PROGRAM;列舉成員名稱不可重複 |
| `codesys` / `strict` / `saturate` | 保留字(`THIS`、`POINTER`…)/ 整數溢位會當機 / 溢位會飽和 |
| `iec` | 只有「所有 Profile」那兩條 |

時間軸標頭的「**rockwell 平台規則 9 條**」徽章表示這次 prompt 帶了幾條規則,滑鼠移上去可看全文;修正輪也帶著同一份 system prompt。
規則只是降低出錯機率,**產生後仍以檢查器的方言警告為準**;要比較注入前後的差異,見 [14.2](#142-llm-評測) 的 `eval --profile`。

### 5.2 token 用量與估算費用

每一輪右側顯示該輪的「輸入 / 輸出 tokens」,標頭顯示總計;設定頁填了單價時再加上估算費用:

![時間軸 tokens 與估算費用](screenshots/e5/03_timeline_cost.png)

- token 數是**服務端回報的值**(Claude `usage`、OpenAI `usage`、Gemini `usageMetadata`(含 2.5 系列的思考 token)、Ollama `eval_count`),不是估算;
  服務沒有回報(部分 OpenAI 相容服務)時顯示「**tokens 未回報**」,不會顯示 0。`mock` 不經 API,不顯示 tokens。
- 估算費用 = 輸入 tokens × 輸入單價 + 輸出 tokens × 輸出單價(單價為 USD / 百萬 tokens)。修正輪會把上一輪程式碼與錯誤一起送出,
  所以**修正輪的輸入 token 通常比初稿多**;一次就通過能省下大部分費用(使用者實測:RAG 讓一次正確率提高後,估算費用約減少六成)。
- 回應被截斷或 API 失敗時,已經送出的呼叫(含失敗那一次)仍會計費,時間軸標頭照樣列出。
- 指令列:`plc-st generate ... --price 3,15` 結束時印出 `info: tokens 輸入 3,000 / 輸出 300(2 次呼叫) · 估算 $0.0135`(見 [第 13 節](#13-指令列完整流程))。

---

### 5.3 多 POU 工作區(先逐一產生並驗證 FB,再組裝主程式)
大型設備(多軸、多泵、多工站)一次叫 LLM 寫完整支程式,錯誤多、修正慢,也很難知道哪一段有問題。
**多 POU 工作區**把程式拆成幾個 POU(FUNCTION_BLOCK / FUNCTION / TYPE / PROGRAM),**依序逐一產生、逐一驗證**:

1. 每個 FB 各自產生 → 靜態檢查 →(選用)**FB 單元情境**,有 error 就把錯誤回饋 LLM 修正(同第 5 節的修正輪);
2. 後面的 POU 產生時,prompt 只附上**已驗證 POU 的介面**(標頭 + VAR_INPUT / VAR_OUTPUT / VAR_IN_OUT,不含內部變數與本體),
   LLM 只需要宣告實例並呼叫;如果 LLM 又把已驗證的 FB 重寫一遍,**保留已驗證版本**並在結果列出警告;
3. 最後組裝 PROGRAM(整合情境驗證),全部合併成一份原始碼 —— check、模擬、情境測試、匯出都和單一檔案相同。

任何一個 POU 修正輪數用完仍有 error 就**停止**,後面的 POU 不會產生(避免在壞掉的 FB 上組裝主程式)。

> 產生單一程式時(第 5 節),system prompt 也已改為「一個 PROGRAM,重複邏輯可以在它前面定義 FUNCTION_BLOCK」;
> PROGRAM 寫在前、FB 寫在後也可以檢查與模擬,匯出時會自動依相依順序重排(TIA 等平台要求被呼叫的區塊先定義)。

#### 在 Web UI 操作(E8b)
1. 「產生」頁「需求輸入」卡片右上角切到 **多 POU 工作區**(切回「單一程式」即恢復原本的需求欄)。第一次切換時工作區只有一個
   `PROGRAM Main`(帶入原本的需求文字);工作區下方的範例選單選「儲槽轉送站」(預設)再按 **載入範例**,可直接載入 `examples/workspace/` 的三個 POU
   (TYPE `E_Tank`、電動閥 `FB_Valve` + 8 步單元情境、主程式 `Main` + 6 步整合情境;Profile 改為 `siemens-s7-1200`);
   選「四柱同步升降平台(多軸 · 機架)」則載入[第 15 節](#15-綜合演練大型多軸範例四柱同步升降平台)的大型多軸範例(一併套用點位表與 S7-1200 機架)。

   ![工作區分頁(載入範例)](screenshots/e8b/01_ws_example.png)

2. **POU 分頁列**:每個分頁顯示種類(`TYPE` / `FB` / `FC` / `PRG`)、名稱與狀態(`○` 未驗證、`⟳` 進行中、`✔` 已驗證、`✘` 驗證未通過)。
   右側選種類後按 **新增 POU**(TYPE 放最前面、FB / FUNCTION 放在 PROGRAM 之前);分頁內可改種類與名稱(必須是識別字、不可重複,也不可以是保留字或與標準型別 / 功能塊同名,例 `IF`、`TON`)、
   `↑` / `↓` 調整順序、刪除。**分頁順序就是產生順序**:被呼叫的 POU 要在前面,**PROGRAM 只能有一個且固定在最後**。
3. 每個分頁的內容:
   | 欄位 | 說明 |
   |---|---|
   | 來源 | **由 LLM 依需求產生**(填「需求」)或 **使用既有程式碼(只驗證)**(貼上已在現場用過的 FB、手寫的 TYPE;不呼叫 LLM)。手動修改 LLM 產生的程式碼會自動改為「使用既有程式碼」,避免下次被重新產生覆蓋 |
   | 需求 | 只描述這個 POU;**寫清楚輸入 / 輸出名稱與型別**,單元情境才對得上 |
   | 程式碼 | 只放這個 POU;LLM 每一輪的結果即時顯示在這裡(不會改動左側編輯器)。TYPE 的名稱請填區塊內任一個型別名稱 |
   | 單元情境 / 整合情境 | 選用,格式同「測試」頁情境 JSON。FB / FUNCTION 為**單元情境**(set / expect 直接用參數名稱,下方晶片列出參數,點一下插入名稱);PROGRAM 為**整合情境**(在主程式 + 前面已驗證的 POU 上執行,可含設備回授規則)。可先在「測試」頁用表格編輯,再按 **從「測試」頁複製** |
4. 按「LLM 產生」卡片的 **逐一產生 / 驗證**:依分頁順序處理每個尚未驗證的 POU —— 需求 → LLM 產生(含修正輪,情境不符的步驟也回饋修正);
   既有程式碼 → 只做 check + 情境。**任何一個 POU 未通過就停在那個分頁**,列出問題(點有行號的問題會選取 POU 程式碼該行),後面的 POU 不處理;用到排在後面的 POU 時會直接說要調整順序;
   也可以只按分頁內的 **產生此 POU / 驗證此 POU**(前面的 POU 必須已驗證)。產生中可按「停止」,已驗證的 POU 保留。

   ![FB 單元情境不符,停在 FB 分頁](screenshots/e8b/03_ws_fail.png)

5. **產生流程時間軸**標頭顯示目前的 POU(例 `POU 2/3 · FUNCTION_BLOCK FB_Valve`)與每輪 tokens;點分頁可看該 POU 自己的時間軸,
   「差異」比較修正輪、「套用」把某一輪的程式碼放回**該 POU 分頁**(改為使用既有程式碼,需重新驗證)。

   ![LLM 逐一產生:FB 初稿單元情境不符 → 修正 1 輪通過](screenshots/e8b/04_ws_llm_timeline.png)

6. 全部通過後**自動合併**(TYPE → FB / FUNCTION → PROGRAM)放進左側編輯器,並把 PROGRAM 的整合情境放到「測試」頁;
   合併預覽列出 check 結果與每個 POU 在合併後的起始行(點一下跳到編輯器該行)。之後照常 **檢查 / 模擬 / 測試 / 匯出**。
   修改分頁後可按 **合併 → 編輯器** 重新合併(預覽會提示「工作區在合併後已變更」)。

   ![合併放進編輯器](screenshots/e8b/02_ws_done.png)

- **變更後重新驗證**:改了某個 POU(名稱、種類、需求、程式碼、情境、順序),或**重新產生**一個已驗證的 POU(「產生此 POU」會換掉程式碼),
  它與**後面所有 POU** 都回到未驗證(後面的 POU 是以前面的已驗證版本為前提;重新產生途中失敗或按「停止」也一樣);
  變更廠牌 Profile 時全部回到未驗證;主程式由 LLM 產生時,改了點位表也要重新產生主程式。再按「逐一產生 / 驗證」會從**第一個未驗證的 POU 起把後面全部重跑**(前面已驗證的略過,不重複花 LLM 費用)。
- 「停止」:中止目前的 LLM 呼叫或驗證,**不會自動合併**,編輯器保持原樣。工作區某個 POU 的時間軸「套用」只會放回那個 POU
  (POU 已刪除或已切回單一程式時只提示,不會覆蓋編輯器)。
- 點位表只提供給 PROGRAM(FB 的 I/O 一律走參數)。工作區(模式、分頁、需求、程式碼、情境與驗證狀態)記在這台瀏覽器,
  重新整理後還原;設定頁取消「記住程式碼草稿」時**立即清掉**已存的工作區內容(只留模式),之後也不還原。
  (仍建議不要在共用電腦處理機密程式:關閉這個設定之前存下的其他分頁或瀏覽器設定檔不受影響。)

#### 工作區 JSON 與指令列

**工作區 JSON**(範例 `examples/workspace/tank_ws.json`:儲槽轉送站,TYPE + 電動閥 FB + 主程式):
```json
{"profile": "siemens-s7-1200",
 "max_rounds": 3,
 "pous": [
  {"kind": "type", "name": "E_Tank", "file": "types.st"},
  {"kind": "fb", "name": "FB_Valve", "file": "fb_valve.st", "scenario": "fb_valve.unit.json"},
  {"kind": "program", "name": "Main", "file": "main.st", "scenario": "main.scenario.json"}
 ]}
```
| 欄位 | 說明 |
|---|---|
| `kind` | `fb`(FUNCTION_BLOCK)、`function`、`program`、`type`;**PROGRAM 最多一個且必須在最後** |
| `name` | POU 名稱(PROGRAM 可省略,預設 `Main`) |
| `file` / `code` | 既有程式:只驗證、不呼叫 LLM(已在現場用過的 FB、手寫的 TYPE) |
| `requirement` | 交給 LLM 產生的需求(`@檔名` 讀檔);**建議寫清楚 FB 的輸入 / 輸出名稱與型別**,單元情境才對得上 |
| `scenario` | 情境檔(或直接寫 JSON 物件);FB / FUNCTION 為**單元情境**,PROGRAM 為整合情境 |
| `tags`(頂層) | 點位表 CSV,只提供給 PROGRAM(FB 不直接使用 `AT %I/%Q` 位址,輸入輸出一律走參數,才能重複使用) |

路徑相對於 JSON 檔。把 `file` 換成 `requirement` 就由 LLM 產生(見 `examples/workspace/tank_llm.json`)。

**FB 單元情境**:情境直接用 FB 的參數名稱 set / expect。工具自動產生測試外殼 `PROGRAM Test_<FB>`(FB 的輸入 / 輸出同名成為
程式的輸入 / 輸出、每個掃描週期呼叫一次;FUNCTION 的回傳值放在輸出 `result`),FB 原始碼的行號不變:
```json
{"scan_ms": 100,
 "steps": [
  {"name": "閥全關待機", "set": {"fbClosed": true}, "ms": 200, "expect": {"isClosed": true, "qOpen": false}},
  {"name": "關閥卡在中間 → 5 s 逾時警報", "set": {"cmdOpen": false, "fbOpened": false}, "ms": 5100,
   "expect": {"alarm": true, "qOpen": false}}
 ]}
```

**指令列**
```
plc-st workspace examples/workspace/tank_ws.json -o tank.st
```
```
[1/3] ✔ TYPE E_Tank(既有程式)· check 0 error / 1 warning
    warning: line 3: dialect: enumeration E_Tank: TIA Portal has no user-defined enumeration types; …
[2/3] ✔ FUNCTION_BLOCK FB_Valve(既有程式)· check 0 error / 0 warning · 單元情境 PASS 8/8
[3/3] ✔ PROGRAM Main(既有程式)· check 0 error / 0 warning · 整合情境 PASS 6/6 · CASE 4/4(100%)
工作區完成:3 個 POU 已驗證,合併 86 行 → tank.st
```
- LLM 產生:`plc-st workspace examples/workspace/tank_llm.json --provider claude --model claude-sonnet-5-5 -o tank.st`
  (`--max-rounds`、`--index`(每個 POU 以自己的需求檢索 RAG)、`--price`、`--json`、`--out-dir 資料夾`(每個 POU 另存 `<名稱>.st`))
- 單獨測一個 FB:`plc-st test examples/workspace/fb_valve.st examples/workspace/fb_valve.unit.json --pou FB_Valve`
- 合併幾個 POU 檔(依相依順序重排、PROGRAM 最後,並檢查):`plc-st merge main.st fb_valve.st types.st -o all.st`

**Web API**(UI 使用,也可自行呼叫):`/api/generate`(含 `/stream`)加 `pou_kind` / `pou_name` / `verified`(只產生一個 POU,
已驗證 POU 只以介面放進 prompt)、`/api/workspace/verify`(既有程式碼的單一 POU:check + 單元 / 整合情境,回傳 FB 介面)、
`/api/workspace/merge`(合併 + check + 每個 POU 的起始行)、`/api/workspace/generate`(整個工作區,非串流)、
`GET /api/workspace/examples`(範例清單)與 `GET /api/workspace/example/<id>`(`tank` 儲槽轉送站、`lift4` 四柱同步升降平台、`geothermal` 小型地熱輔機;
不帶 id 為 `tank`;UI「載入範例」,範例隨套件安裝)、`/api/test` 加 `pou`(FB 單元情境)。`/api/workspace/verify` 的情境摘要含
模擬時間 `t_ms`、快轉統計 `fast_forward` 與設備回授 `feedback`(`{rules, fires}`)。

## 6. 步驟四:靜態檢查與廠牌 Profile

編輯器在輸入後會自動檢查;也可按「靜態檢查」或 `Ctrl`+`Shift`+`Enter`。結果顯示在狀態列(例:✔ 檢查 0 錯 / 2 警告)與底部「問題 / 輸出」,點一行就跳到該行。

檢查內容:語法、未宣告變數、型別不符(指派、宣告初值、FB / FUNCTION 引數、比較與運算;`start AND level` 這種 BOOL 與數值混用也算,少寫了比較)、寫入 `VAR_INPUT`、常數或 FB 的輸出、
FB 呼叫參數、陣列索引越界(常數)與上下界、整數初值超出範圍、直接位址大小/重疊,以及依 Profile 的型別限制與**方言警告**。
可能遺失資料但各廠牌大多接受的寫法只列**警告**:較大的整數指派給較小的型別(`INT := DINT`,請改用 `DINT_TO_INT`)、放不下的常數、在 `FOR` 迴圈內改寫迴圈變數、
`TIME` 直接和數字比較(`t.ET > 500`,請寫 `T#500ms`)。Profile 為 `rockwell` 時,`PT := 毫秒變數(DINT)` 與時間和數字比較是正常寫法,不報。
**PROGRAM 標頭與 END_PROGRAM 要成對**:有 `END_PROGRAM` 卻沒有 `PROGRAM <名稱>`(或反過來)→ 語法錯誤,產生時回饋 LLM 補上(2026-12-19 使用者實測 `gpt-5.4-mini` 有 6 題漏寫標頭,原本檢查通過、匯出才失敗);只有 VAR + 敘述的片段仍可模擬,但無法匯出,LLM 產生時也算錯誤。
**輸出位址重疊**:兩個位址重疊的 `%Q` 變數都被程式寫入(例 `Q_Pump2 AT %QX0.1` 與 `Q_State AT %QW0`,寫 `Q_State := 90` 會把
Q_Pump2 的實際輸出改成 TRUE)→ **錯誤**,產生時回饋 LLM 修正;狀態字這類內部值請放 `%M` 或一般變數。只讀回整個輸出位元組、
`%M` 的刻意共用(兩個變數用重疊的 `%M` 位址,[7.1](#71-互動模擬) 的 I/O 面板會標示共用)不受影響。輸入位址重疊見 [6.1](#61-工控安全檢查safety)。
**訊息直接寫出改法**:找不到函式時說明原因與要改成什麼。例:`INT_TO_INT(raw)` → 「raw is already INT … write raw instead」;`INT_TO_FLOAT(a)` → `INT_TO_REAL(a)`;
把計時器當函式呼叫 `ok := t1(IN := x)` → 「call it as its own statement … read its output, e.g. t1.Q」。產生時同樣的文字會回饋給 LLM。

![錯誤訊息直接寫出改法](screenshots/qa23/02_messages.png)

![Rockwell profile 方言警告](screenshots/D2/04_check_profile.png)

上圖把頂列 Profile 切到 `rockwell`:同一支程式出現 2 個方言警告(Logix 沒有 IEC `TOF` 功能塊,要改用 `FBD_TIMER` 標籤 + `TOFR` 指令;
Logix 沒有 `T#` 時間常數)。切回 `siemens-s7-1200` 則 0 錯 0 警告。

| Profile | 用途 |
|---|---|
| `iec` | IEC 61131-3 通用(預設) |
| `codesys` | CODESYS V3 / TwinCAT |
| `siemens-s7-1200`、`siemens-s7-1500` | TIA Portal SCL(S7-1200 無 64 位元整數、LTIME/DT) |
| `rockwell` | Studio 5000 Logix(只有有號整數、無 TIME/日期型別) |
| `mitsubishi` | GX Works3 / MELSEC iQ-F |
| `omron` | Sysmac Studio NJ/NX |

完整清單與各自的溢位行為:`plc-st profiles`。

**可攜性警告(所有 Profile 都會出現)**:例如 `END_IF without ';'`。IEC 61131-3 規定每個敘述(包含 IF/CASE/FOR/WHILE/REPEAT)都以 `;` 結尾;
CODESYS 與本工具接受省略,但 **matiec/OpenPLC 會編譯失敗**。LLM 常省略這個分號(見 [14.3](#143-真實模型產生範例bm-02--gpt-5-mini)),看到警告請補上 `END_IF;`。
其他同類警告:變數名稱是 IEC 關鍵字(`step`、`r_edge`)、與 OpenPLC 標準庫 FB 同名(`integral`、`pid`)等。

**支援的寫法(與 IEC / matiec 一致)**:FB 可用位置引數 `t(TRUE, T#2s)`、宣告時給輸入初值 `t : TON := (PT := T#2s);`,標準函式可用具名引數且順序不拘
(`LIMIT(IN := x, MN := 0, MX := 10)`,名稱寫錯會報錯),整個 `STRUCT` 可以當 FB / FUNCTION 的引數(型別要相同),迴圈可用 `EXIT` 與 `CONTINUE`,`&` 等於 `AND`。
`ARRAY OF STRUCT` 整個當引數還不支援,請改傳單一元素或用 `VAR_IN_OUT` 傳基本型別陣列。

### 6.1 工控安全檢查(safety:)

使用者以真實多軸設備實測時,有一支程式「靜態檢查 0 錯 / 0 警告、情境 10/10 通過」,工程師逐行審查後仍判定**不能上機**。
以下六種寫法由檢查器標出,訊息以 `safety:` 開頭(所有 Profile 都會檢查):

| 規則 | 嚴重度 | 例子 | 為什麼危險 / 怎麼改 |
|---|---|---|---|
| CASE 永假/永真分支 | **error**(會回饋 LLM 修正) | `CASE st OF 40:` 分支內寫 `IF st = 110 THEN …` | 進到 40 的分支時 `st` 一定是 40,條件永遠不成立;原意「從 110 啟動時先解除機構鎖定」永遠不會執行,實機會撞壞機構。把判斷移到 CASE 之前或 110 的分支,或另用變數記住前一個狀態。`st <> 110` 永遠成立、ELSE 分支比對其他分支的標籤同理。分支內先改寫了 `st`(含 `=>` 輸出、VAR_IN_OUT)之後的比對不報 |
| 計時器 / 邊緣偵測 / 計數器只在分支內呼叫 | warning | `CASE st OF 40: tMove(IN := TRUE, PT := T#5s);` | 離開狀態後 `tMove` 不再被呼叫,IN 不會被清成 FALSE,ET 停在舊值;下次回到 40 可能**立刻到期**。改成在分支外每個掃描週期呼叫 `tMove(IN := st = 40, PT := T#5s);`,或在切換狀態時呼叫 `tMove(IN := FALSE);`。R_TRIG/F_TRIG 會漏掉或補發邊緣;內含計時器的自訂 FB 實例同樣適用 |
| 危險側預設值 | warning | `VAR_INPUT I_EStop : BOOL := TRUE;` | 名稱表示「安全/正常/允許」的 BOOL 輸入(EStop、Safety、Permit、Ok、Clamped、Locked、Interlock…)預設 TRUE:斷線或沒接線時會被當成「正常」。改為預設 FALSE(斷線即安全);`EStopPressed`、`SafetyFault` 這類 TRUE 表示異常的名稱不報 |
| 讀取但從未寫入的內部 BOOL | warning(產生時多修一輪) | `VAR reset_pb : BOOL; END_VAR` 之後只寫 `rt_reset(CLK := reset_pb);` | 沒有任何地方寫入,永遠是 FALSE:等它的邏輯(例:警報復歸)永遠不會動作。通常是把按鈕或感測器宣告成內部變數,改放 `VAR_INPUT` 或給 `%I` / `%M` 位址。初值 TRUE、常數、全域變數、有位址的變數(HMI 可寫)不報 |
| 永遠不會執行的 IF / ELSIF 分支 | warning(產生時多修一輪) | `fault := NOT ok; IF fault THEN alarm := TRUE; ELSIF reset AND NOT ok THEN alarm := FALSE; END_IF;` | `fault` 為 FALSE 時 `ok` 一定是 TRUE,復歸分支永遠進不去,警報無法復歸。訊息會寫出被哪個條件擋住、少掉哪個動作;通常是極性(NOT)寫反或順序寫反(`level > 50` 放在 `level > 80` 前面)。只報**會少掉功能**的分支;多寫一次的保護、`IF Q_Fwd AND Q_Rev` 這種互鎖防呆不報 |
| 輸入位址重疊 | warning(產生時多修一輪) | `level AT %ID0 : REAL;` 與 `start_pb AT %IX0.0 : BOOL;` | `%ID0` 就是第 0–3 個位元組,按鈕是其中一個位元:按下按鈕,液位值也跟著變。邏輯看起來沒錯,情境只會顯示「輸出不符」。訊息會寫出重疊的位址、佔用的位元組與一個程式沒用到的位址(實際位址仍要照接線決定)。兩個輸入寫成同一個位址也會報;`%M` 只報 REAL / TIME 和位元或較窄的數值重疊。用 `BYTE` / `WORD` 讀整組位元、用 `WORD` 拆開 REAL(通訊暫存器)是刻意的寫法,不報 |

![工控安全檢查](screenshots/e1/01_safety_lint.png)

點位表預覽也會對「方向 IN、BOOL、初值 TRUE、名稱像安全訊號」的列顯示 ⚠ 安全提醒(不阻擋產生)。
產生時 error 會回饋 LLM 修正。最後三種警告也會一起回饋;只剩警告時**只多修一輪**,時間軸顯示「⚠ n 項安全警告,已回饋 LLM 多修一輪」;
那一輪若改壞了(檢查或情境不通過),會採用修正前已通過的版本,標頭顯示「採用初稿」或「採用第 n 輪修正」,警告留給人工處理。
其他 warning 只列在時間軸與問題清單,請人工判斷。

![永遠是 FALSE 的變數與永遠不會執行的分支](screenshots/qa1/01_check.png)

> 這些規則都是**寧可漏報、不誤報**的靜態規則:沒有警告不代表程式安全。30 題題庫參考解與 `examples/` 皆無誤報
> (`examples/aoi_l5x.st` 有 1 項經判定為真問題的提示,保留作為示範),詳見 `docs/test_report_E1.md`、`docs/test_report_QA1.md`、`docs/test_report_QA2_QA3.md`。

### 6.2 列舉型別(ENUM)

狀態機的狀態用列舉比用 `INT` 常數清楚,也能讓檢查器抓出「寫錯狀態值」:
```
TYPE E_Step : (IDLE := 0, CLAMP := 10, WORK := 20, UNCLAMP := 30, FAULT := 99); END_TYPE
...
VAR seq : E_Step; END_VAR          // 沒給初值 = 第一個成員 IDLE(IEC 規定,不是 0)
CASE seq OF
  IDLE:          IF I_Start THEN seq := CLAMP; END_IF;
  E_Step.CLAMP:  ...                // CODESYS 限定寫法
  E_Step#WORK:   ...                // IEC 型別限定寫法
END_CASE;
```
- 定義:成員可省略數值(從 0 起、每個加 1)、可指定基底整數型別(`TYPE E : (A, B) DINT;` 或 `TYPE E : DINT (A := 1, B := 2);`,預設 INT)、
  可指定型別預設值(`TYPE E : (A, B, C) := B; END_TYPE`);一個 `TYPE … END_TYPE` 區塊可放多個 STRUCT / 列舉定義。
- 引用:`E_Step#WORK`、`E_Step.WORK`、裸名稱 `WORK` 都可以;兩個列舉有同名成員時裸名稱不明確,請寫 `E_Step#WORK`。
  變數名稱與成員同名時(識別字不分大小寫,例如變數 `auto` 與成員 `AUTO`)變數優先,檢查器會警告。
- 檢查規則:

| 寫法 | 結果 |
|---|---|
| `seq := 25;`(25 不是成員) | **error**:列出所有成員與數值;比較 `seq = 25` 永遠不成立、CASE 標籤 `25:` 永遠不會執行,同樣是 error |
| `seq := 20;`(20 是 WORK) | warning:建議改寫為 `E_Step#WORK`(嚴格 IEC / TwinCAT strict 列舉不接受整數) |
| `seq := mode;`(另一個列舉) | **error**:型別不符(比較、CASE 標籤同理) |
| `seq := n;` / `n := seq;`(INT 變數) | warning:隱含的整數 ↔ 列舉轉換(CODESYS 接受,嚴格編譯器不接受)。`n := seq;` 的訊息附上可以直接貼上的寫法 `CASE seq OF E_Step#IDLE: n := 0; … END_CASE;`;指派的是固定成員時建議直接寫數值 |
| `seq + 1` | warning:列舉做算術,結果是整數而不是合法狀態 |

  [6.1](#61-工控安全檢查safety) 的 CASE 永假分支規則也看得懂列舉常數,訊息直接用成員名稱
  (例:`condition 'seq = E_Step#FAULT' is always FALSE inside CASE seq branch E_Step#WORK`)。
- 模擬與測試:I/O 面板與波形顯示成員名稱(列舉輸入以下拉選單強制);情境 `set` / `expect` / `observe`、批次事件、
  CLI `--set seq=WORK` 都可直接寫 `WORK`、`E_Step#WORK` 或數值;情境失敗訊息也以名稱顯示(`seq=WORK (預期 'UNCLAMP')`)。

![列舉:I/O 面板下拉選單與波形](screenshots/e2a/04_wave_enum.png)

- 匯出(E2b):各廠牌對使用者列舉型別的支援不同,匯出器依平台轉換,轉換前後在虛擬 PLC 與 matiec 上逐週期一致:

| 格式 | 列舉怎麼匯出 |
|---|---|
| PLCopen XML(CODESYS / TwinCAT) | 原生 `<dataType><enum>`(具名值、基底型別、型別預設值),程式本體不改 |
| Siemens SCL(S7-1200 / 1500) | **TIA 沒有使用者列舉型別** → 宣告改為基底整數型別(`seq : INT`),引用寫成數值並把名稱留在註解:`seq := 90 (*E_Seq#ALARM*);`、CASE 標籤 `0 (*E_Seq#IDLE*):`;檔頭 `//` 註解列出對照表 |
| Rockwell L5X | 同上(Logix 沒有列舉);無號基底(USINT/UINT…)改用 `DINT`;對照表寫在 MainRoutine 開頭 |
| Mitsubishi GX Works3 | 同上(`Word [Signed]` 標籤) |
| Omron Sysmac Studio | `Data Types / Enumerations` 表(成員與數值)+ 程式中以成員名稱引用(`seq := ALARM;`);不同列舉有同名成員、或變數與成員同名時無法以裸名稱區分,匯出會說明原因 |

  未給初值的列舉變數在轉成整數的格式中會**明確補上第一個成員的數值**(例 `I_Mode : INT := 1 (*E_Mode#MANUAL*);`),
  否則平台會初始化成 0(不是任何成員)。選 S7-1200 / Rockwell / Mitsubishi Profile 時,檢查器在每個列舉定義行提示上述轉換。
  完整範例:`examples/enum_station.st`(分度轉盤加壓工站)與 `examples/enum_station.scenario.json`。

![匯出:SCL 的列舉轉成數值 + 名稱註解](screenshots/e2b/02_export_scl_enum_literals.png)


### 6.3 功能塊實例陣列(多軸、多泵、多工站)

同樣的設備有好幾台時,把 FB 實例宣告成陣列,用 FOR 迴圈每個掃描週期呼叫每一個元素:
```
VAR
  ax : ARRAY[1..4] OF FB_Axis;     // 4 個獨立實例,各自保留內部計時器與故障栓鎖
  tDeb : ARRAY[0..7] OF TON;       // 標準 FB 也可以:TON / TOF / TP / CTU / CTD / CTUD / R_TRIG / F_TRIG / SR / RS
END_VAR
FOR i := 1 TO 4 DO
  ax[i](Enable := TRUE, MoveReq := run, Reset := I_Reset);
  Q_Fault := Q_Fault OR ax[i].Fault;
END_FOR;
```
- 支援:一維與多維(`ARRAY[1..2, 0..3] OF CTU`、`g[r, c](...)`)、運算式索引(`ax[k + 1].Done`)、自訂 FB 內的實例陣列、
  VAR_GLOBAL 實例陣列、先寫輸入再呼叫(`ax[2].go := TRUE; ax[2]();`)、RETAIN(暖啟動時每個元素各自保留 FB 內的 RETAIN 變數)。
  本工具目前不支援實例陣列初值(例 CODESYS 的 `[(PT := T#1s), (PT := T#2s)]`,會明確報錯),請在程式中呼叫時傳入參數。
- 檢查規則:常數索引超出範圍、索引個數不對、索引不是整數 → error;`ax(...)` 沒加索引 → error(提示 `ax[i](...)`);
  成員不存在 → error;**讀寫成員卻從未呼叫的實例**(單一實例也適用)→ warning:輸出永遠停在初值(VAR_GLOBAL 實例可能在其他 POU 呼叫,不檢查)。
  [6.1](#61-工控安全檢查safety) 的「計時器只在分支內呼叫」規則也看實例陣列:FOR 迴圈逐一呼叫是正常寫法不報,只在 IF/CASE 分支內呼叫 `t[i](...)` 才報。
- 模擬與測試:I/O 面板與波形**自動列出每個元素的輸出**(`ax[1].Busy`、`ax[1].InPos`…、`tDeb[0].Q`、`tDeb[0].ET`;每個陣列最多列前 64 個元素),
  以燈號顯示、不能強制(輸出每次呼叫都會重算);FB 的**輸入**可以強制(情境 `set`、批次事件 `2:ax[3].MoveTime=T#3s`、CLI `--set ax[3].MoveTime=T#3s`)。
  情境 `expect` / `observe` / 不變式都可寫 `ax[2].Busy`;索引超出範圍時明確報錯。單一 FB 實例的輸出(`t.Q`)維持原本做法:不自動列在 I/O 面板,但可在情境中讀取與強制輸入。
- 完整範例:`examples/fb_array_axes.st`(四軸定位,以強制 `ax[3].MoveTime` 模擬第 3 軸卡住 → 看門狗故障 → 全部停止)與 `examples/fb_array_axes.scenario.json`。
- 匯出(E3b):
  | 格式 | 實例陣列的輸出 |
  |---|---|
  | PLCopen XML | `<array><baseType><derived name="FB_Axis"/>`(TC6 XSD 通過;CODESYS / TwinCAT 支援 FB 實例陣列) |
  | Siemens SCL | **多重背景陣列**:`ax : ARRAY[1..4] OF "FB_Axis"` 放在 FB 的 Static 區,呼叫寫法不變;`ARRAY OF TON` → `ARRAY OF TON_TIME`。PROGRAM 轉成 FB + 背景 DB + OB(見 [9.1](#91-匯出卡片)) |
  | Rockwell L5X | 自訂 FB 實例陣列 → **AOI 標籤陣列**,`ax[i](Go := x, Done => d)` 改寫為 `ax[i].Go := x;` / `FB_Axis(ax[i]);` / `d := ax[i].Done;`;Logix 陣列從 0 起算,下界不是 0 時明確報錯。`ARRAY OF TON` 等標準 FB 陣列明確拒絕(Logix ST 沒有 IEC 計時器呼叫,需改成 `FBD_TIMER` 陣列 + `TONR`) |
  | GX Works3 / Sysmac | 明確拒絕(兩家的 FB 實例陣列寫法未經實機確認);請改成獨立實例(`tm_0`、`tm_1`…)或改用 PLCopen / SCL / ST |

  選擇 S7-1200/1500、Rockwell、Mitsubishi、Omron Profile 時,靜態檢查會在實例陣列的宣告行提示上述轉換。
  另外,IEC 第 2 版的編譯器(matiec / OpenPLC)**不支援** FB 實例陣列,需手動展開成獨立實例。

![實例陣列:I/O 面板自動列出每軸輸出](screenshots/e3a/03_sim_io_fb_array.png)

![實例陣列:批次波形 — 第 3 軸卡住後看門狗故障、全部停止](screenshots/e3a/04_wave_fb_array.png)

![實例陣列匯出:SCL 的 PROGRAM 轉成 FB + 背景 DB + OB(OB 只呼叫背景 DB)](screenshots/e3b/03_export_scl_db_ob.png)

![ARRAY OF TON:L5X / GX Works3 / Sysmac 明確拒絕並說明改寫方式](screenshots/e3b/05_export_ton_array_rejections.png)

### 6.4 控制規格檢查(spec)
需求、點位與功能邏輯由人提供並簽核;在產生 ST **之前**先把它寫成結構化的「控制規格」(JSON),檢查就不必靠 LLM 猜(E13)。
本節說明規格的內容與指令列;在 Web UI「規格」頁籤操作(表格編輯、簽核、用規格產生)與從客戶需求文字開始擬草稿見 [6.5](#65-ai-規格訪談從客戶需求開始)。範例:`examples/spec/water_tank.spec.json` 與 `examples/spec/water_tank.st`(題庫 BM-05 改寫)。

規格內容(每個單元 `units[]` 對應一個 PROGRAM / FUNCTION_BLOCK):
| 欄位 | 內容 |
|---|---|
| `io` | 點位(與點位表相同欄位,加 `contact` / `active` / `fail_state` / `safety`,停止類可加 `role: "stop"`);或 `"tags": "points.csv"` |
| `setpoints` / `timeouts` | 設定值(`value`、`unit`、選用 `hysteresis`)與逾時秒數(`seconds`);`name` 即程式中的常數名稱 |
| `sequences` | 啟停順序(文字步驟) |
| `interlocks` | 互鎖條件:ST 布林運算式,每個掃描週期都必須成立,例 `NOT (pump AND alarm_high)` |
| `safety_functions` | 安全功能與責任:`safety_relay` / `safety_plc`(認證安全裝置)/ `plc_backup`(主控 PLC 只做功能層備援) |
| `open_questions` | 待確認問題(`question` / `answer`) |
| `signoff` | 簽核:誰、何時、規格內容雜湊(規格之後改變 → 簽核失效) |

**每個數值都要有來源** `source`:`user`(使用者 / 業主)、`doc`(文件)、`tbd`(待確認)。沒有來源的數值視為待補 —— 原則是「AI 只找缺口與提問,不替人填數值」。

```
plc-st spec check examples/spec/water_tank.spec.json          # 完整度 % + 待補清單;--strict:未達 100% 或未簽核 → exit 1
plc-st spec sign examples/spec/water_tank.spec.json --by 王工程師   # 寫入簽核(姓名、日期、雜湊)
plc-st spec tags examples/spec/water_tank.spec.json -o points.csv   # 規格的 io → 點位表(含極性欄位)
plc-st check examples/spec/water_tank.st --spec examples/spec/water_tank.spec.json   # 程式與規格一致
```

`spec check` 列出:TBD 或沒有來源的數值、設定值沒有單位、BOOL 輸入沒有接點型式 / 沒寫 TRUE 代表什麼、NC 輸入沒寫斷線狀態、
停止類輸入沒有安全等級、互鎖引用不存在的點位、語法錯誤或結果不是 TRUE / FALSE(例 `level`、`pump AND LIMIT_SP`)、安全功能沒有責任歸屬、未回答的待確認問題、簽核狀態;
以及名稱不是合法識別字或是保留字、位址與方向 / 型別矛盾、兩個點位用同一個位址、同一輸出由兩個單元驅動(雙線圈)、常數與點位同名(E16)、**同名點位在兩個單元寫了不同的位址**(同名 = 同一個點位;兩個不同的接點要取不同名稱,否則只會接到其中一個)。
單元間訊號(其他單元輸出的同名點位)與 HMI / 內部訊號(`kind: "internal"`、沒有位址)沒有現場接線,不要求接點型式與斷線讀值。
規格有錯誤時,`generate --spec`、`workspace`、`spec prompt`、`spec scenario` 會列出錯誤並 exit 1(不呼叫 LLM);`test --spec` 在互鎖有錯誤時也一樣,不會略過看不懂的互鎖後顯示 PASS。

`check --spec`(訊息以 `spec[單元]:` 開頭)檢查:
- 規格的點位都有宣告,型別相同(不同 → error),方向 / 位址不同 → warning;
- 設定值與逾時常數:程式中同名常數的初值與規格不同 → error(`T#10m` 與 600 s 視為相同;初值可以是 `60.0 / 2.0`、`BASE * 2` 這類常數運算);沒有宣告 → warning(數值可能寫死在程式中);
- **停止類輸入的極性**(error):NC 接點按下 / 斷線時為 FALSE,所以停止條件要寫 `NOT estop_ok`、自保持要寫 `AND estop_ok`;
  NO 接點相反。只檢查兩種明確的結構:自保持指派 `out := (start OR out) AND …` 的 AND 項(含 `NOT (stop OR …)` 這種整組反相),以及同一個 IF 中把輸出設回 FALSE
  (或狀態機回到初始狀態)那個分支條件的 OR 項。跳脫時才亮的警示燈、失電煞車、故障狀態等輸入恢復正常才離開,這些正確寫法不會報;
  其他寫法(停止與啟動分開兩個 IF、中間變數、RS 正反器、巢狀 IF、最後一行總閘門)**不在檢查範圍**,寫反了也不會報 —— 請用互鎖與情境測試把關;
- **類比原始值直接和工程值設定值比較** → error(E17;規格的建議機架設定了量程與工程值時檢查):例 `ReturnWaterTemperature > COOLING_FAN_START_TEMP`,
  前者是模組的 0…27648,後者是 32 °C;訊息附換算式;
- 標成 `hardwired` 的輸出(由安全繼電器驅動)被程式寫入 → error;責任為 `plc_backup` 的安全功能,其輸入在程式中沒有被讀取 → warning;
- 規格有多個單元、程式裡只有其中幾個 → warning 列出沒有檢查到的單元(只想檢查一個單元請用 `--unit`,可寫單元名稱或它的 POU 名稱)。

題庫 30 題參考解依點位表推定接點型式後 0 誤報;把接點型式反過來,11 個停止類輸入抓到 10 個(另 1 個是「循環停止」請求)。

**規格 → 驗證資產與 prompt(E14)**:簽核後的規格直接轉成產生與驗證要用的東西,全部是確定性的轉換(不經過 LLM):

```
plc-st spec scenario examples/spec/water_tank.spec.json -o tank.scenario.json   # 情境骨架:互鎖 → 逐週期不變式 + 待補步驟
plc-st test examples/spec/water_tank.st examples/spec/water_tank.scenario.json --spec examples/spec/water_tank.spec.json
plc-st spec prompt examples/spec/water_tank.spec.json                            # 送給 LLM 的 CONTROL SPECIFICATION 區段
plc-st generate --provider openai --model gpt-5.4-mini --spec examples/spec/water_tank.spec.json -o tank.st
plc-st spec header examples/spec/water_tank.spec.json --st examples/spec/water_tank.st -o tank.st   # 檔頭附極性 / 安全責任
plc-st export examples/spec/water_tank.st --format scl --spec examples/spec/water_tank.spec.json -o tank.scl
```

| 規格項目 | 轉成 | 用在 |
|---|---|---|
| 互鎖 `interlocks` | 情境的逐週期不變式(名稱以「規格:」開頭) | `test --spec`、`generate --spec`(違反 → 回饋 LLM 修正)、工作區單元情境。情境裡已有同名但條件不同的不變式(規格改過)→ 兩個都檢查;引用 FB 內部點位(方向 VAR)的互鎖自動寫成 `uut.名稱` / `實例.名稱` |
| 啟停順序 / 逾時 / 停止類輸入 / 類比斷線值 | 情境骨架的步驟(初始值、每個順序步驟、逾時秒數 + 2 週期、觸發與復歸、斷線),每步 `todo` 寫明要補的 set / expect | `spec scenario` → 補好後 `plc-st test` |
| 設定值 / 逾時 / 極性 / 安全責任 / 已回答與未回答的問題 | prompt 的「CONTROL SPECIFICATION」區段:常數名稱與數值照規格宣告,**TBD 不得自行假設**(宣告為 0 並註明 TBD) | `generate --spec`、工作區 JSON 頂層 `"spec"`(POU 的 `"unit"` 或同名單元) |
| 點位極性、斷線值、安全責任、規格雜湊與簽核 | 程式檔頭 `(* ASSUMPTIONS (control spec 單元): … *)` | 現場假設檢核卡([9.4](#94-現場電氣--接線假設檢核卡匯出前確認))直接列出;匯出時帶進 PROGRAM 本體 → 匯出檔附安全責任清單 |

`generate --spec`:沒有 `--tags` 時用規格的點位當點位表、省略需求文字時用單元的 `description`;每一輪除了 `check` 也跑 `check --spec`,
規格不一致(例:常數值不同、極性寫反)的 error 與不變式違反一樣回饋 LLM 修正;沒有 `--scenario` 時以情境骨架驗證(沒有 expect 的步驟只檢查不變式);
輸出的程式檔頭附規格的極性與安全責任。離線驗證(`tests/test_e14.py`):題庫 BM-02、BM-03 與水塔範例寫成規格,**只用規格產生的不變式**
(情境的 expect 拿掉)→ 參考解 0 違反,6 個故意寫錯的版本(換向互鎖、停止優先、過載、Y-Δ 互鎖、溢流、急停)全部抓到。

### 6.5 AI 規格訪談(從客戶需求開始)
客戶只有一段需求文字時(例:「冷卻水循環系統,兩台泵一用一備……」),先請 LLM 擬出**控制系統**的規格草稿,再由人逐題回答待確認問題(E15)。以下先說明指令列,Web UI「規格」頁籤在本節後半。範例需求:`examples/spec/cooling_loop.req.txt`(自行撰寫的匿名範例)。

```
plc-st spec draft @examples/spec/cooling_loop.req.txt --provider openai --model gpt-5.4-mini -o loop.spec.json --rack-out loop_rack.json
plc-st spec refine loop.spec.json --answer "Q8=回差 2" --answer "Q12=NC 常閉接點,TRUE=迴路正常,斷線讀到 FALSE,hardwired"
plc-st spec refine loop.spec.json --answers answers.txt --provider openai --model gpt-5.4-mini   # 每行「Q3: 回答」或 JSON {"Q3": "…"}
plc-st spec check loop.spec.json        # 完整度與待補清單(與 6.4 相同)
plc-st hw check loop_rack.json          # 建議的機架(第 10 節)
```

`spec draft` 的輸出(規格 JSON,可直接用 6.4 的所有指令):
- **單元拆解**:每個單元(一個 PROGRAM / FUNCTION_BLOCK)的說明、控制功能清單、點位(`kind`:DI / DQ / AI / AQ)、設定值、逾時、啟停順序、互鎖、安全功能;
- **控制系統規劃** `plan`:I/O 估算(不同單元同名的點位算同一點)與預留 20 %(`--spare`)→ 建議的 S7-1200 機架
  (CPU 1214C DC/DC/DC,不足時依序加 SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ4,量程先填 4–20 mA 待確認),
  以機架檢查驗證插槽數與 5 V 匯流排;BOOL 點位依 `hw assign` 規則配置位址,類比點依序配置到擴充模組通道。超過 8 個插槽時列出提醒;
- `plan.external_inputs`:**不在本工具範圍**、需由製程 / 專業工程師提供的輸入(製程設計、設備選型與計算、預算、工期、法規許可);
- **待確認問題**:LLM 提的問題,加上每個 TBD 數值、接線極性不完整的 BOOL 輸入(需求只寫了「NC」時,只問還缺的 TRUE 代表什麼、斷線讀值、安全等級)、待確認的互鎖、沒有責任歸屬的安全功能各一題(題號 Q1、Q2…)。

**AI 只找缺口與提問,不替人填數值**,由程式確定性把關(不論 LLM 怎麼回答):
| LLM 填的內容 | 保留的條件 | 否則 |
|---|---|---|
| 設定值 / 回差 / 逾時秒數 | 附 `quote` 一字不差引用需求原文或人的回答,且數值出現在引文中(逾時可由分 / 小時換算)。**硬體型號與標準編號不算數值**(`CPU 1214C`、`S7-1200`、`IEC 61131-3`) | 改回 TBD |
| 接點型式 / TRUE 代表什麼 / 斷線值 / 安全等級 | 引文寫到這一點(NO / NC、常開 / 常閉、hardwired / 備援);斷線值要在引文中寫明**同一個** TRUE / FALSE | 改回 TBD(輸出點不需要接點型式,直接略過) |
| 安全責任 | 引文寫到安全繼電器 / 安全 PLC / 備援 | 改回 TBD |
| 互鎖運算式 | 只引用存在的點位 / 常數,且至少引用一個輸出(只有輸入的條件程式無法保證) | 改回 TBD;保留的也一律**待人確認**(來源 tbd) |
| 說明、註解、順序步驟中的數字 | 需求原文或回答中有這個數字 | 該數字改成 TBD |
| I/O 位址 | —(由機架規劃配置) | 移除 |

改回的項目列在輸出摘要與規格的 `draft.reverted`;來源:引文在需求原文 → `doc`,在人的回答 → `user`。

`spec refine` 帶入回答:①對應某個欄位的題目(數值、逾時、點位極性、互鎖、安全責任)以確定性規則直接寫回,來源 `user`
(例:「20 %,回差 5」→ 設定值 20、回差 5;「1.5 min」→ 90 秒;「NC 常閉接點,TRUE=迴路正常,斷線讀到 FALSE,hardwired」→ 四個極性欄位;
互鎖回答「確認」或「expr: NOT (pump AND low_level)」。「確認」只對當時題目上顯示的條件有效:LLM 之後改寫條件時,題目會換成新條件並要求重新回答);②有 `--provider` 時再請 LLM 依回答更新規格(增減點位、功能、新問題),一樣經過上表把關;
③保留原本的位址、題目與回答,重新規劃機架(使用中的模組留在原插槽,新模組加在後面,既有位址不會失效;不在機架上的位址列為提醒);④簽核一律移除(規格已改變)。實測紀錄見 `docs/test_report_E15.md`。

回答檔 `--answers` 每行一題:`Q3: 回答`、`Q3 回答`、`- Q3:回答` 都可以(題號不分大小寫,也可用規格裡自訂的題號),同一行可寫多題,回答要分行時後面的行請縮排;`#` 開頭是註解。
不屬於任何一題的行會列為「略過」。題目沒有題號、或兩個單元用了相同題號時,會自動編成不同的題號。

寫回的原則(E16):**看得懂、而且只有一種解讀才寫** ——「大概 80 到 90」「待確認」「85 或 90」這類回答不寫入,列為「未採用」並說明原因;只寫「這次新增或文字有改變」的回答,先前的回答不會蓋掉你之後在表格改的數值;`--provider` 時 LLM 也不能更改或刪除人已確認的內容(列為「保留」)。

**調整單元、建立工作區(E16)**:LLM 對單元的拆分每次可能不同,由人決定要不要合併;規格確定後可一次建立多 POU 工作區:

```
plc-st spec rename-unit loop.spec.json --unit Pump1 --name CirculationPumps
plc-st spec merge-units loop.spec.json --unit Pump2 --into CirculationPumps   # 同名且相容的點位併成一筆;有衝突 → 列出全部並 exit 1
plc-st spec replan loop.spec.json --rack-out loop_rack.json                    # 點位改變後重新估算 I/O 與建議機架(保留既有位址)
plc-st spec workspace loop.spec.json -o loop_ws.json                           # 每個單元一個 FB(需求 + 單元情境)+ 自動接線的主程式
plc-st workspace loop_ws.json --provider openai --model gpt-5.4-mini -o loop.st
```

`spec workspace` 的主程式是**依規格確定性產生的接線程式**(不經 LLM):宣告全部實體點位、每個 FB 一個實例、以同名參數接線,單元間訊號由產生它的單元先呼叫。同一輸出由兩個單元驅動、同名點位型別或位址不同等會造成危險或接不起來的規格一律拒絕並列出原因。

**Web UI「規格」頁籤**(第一個頁籤,<kbd>Alt</kbd>+<kbd>0</kbd>;E16):上方流程列 ① 需求文字 → ② AI 草稿 → ③ 回答待確認問題 → ④ 完整度 100% → ⑤ 簽核 → ⑥ 用規格產生,
目前所在步驟以藍色標示。

1. **客戶需求 → 控制規格**:貼上或上傳需求文字(「載入範例需求」= `examples/spec/cooling_loop.req.txt` 或 `examples/geothermal/request.txt`),按 **AI 擬出規格草稿**
   (使用「設定」頁的 LLM;mock 可離線示範)。也可以「載入範例規格」(`examples/spec/` 三份、第 16 節的草稿與定稿)或「匯入 JSON」既有規格;**下載規格 JSON** 可交給指令列 `spec check` / `generate --spec`。
2. **規劃摘要**:單元與功能、I/O 估算(含預留)、建議 S7-1200 機架、需由製程工程師提供的項目,以及「LLM 填了沒有來源的內容 → 已改回 TBD」清單。
3. **待確認問題**:每題一個輸入框(<kbd>Enter</kbd> 跳下一題),回答格式同 `spec refine`;按 **帶入回答再整理** 後列出確定性寫回的項目、未採用的回答與原因,以及完整度變化。
   已在規格表格填好的欄位,對應的題目自動結案並標示「✔ 已由表格填寫」。
   勾選「也請 LLM 依回答更新規格」時另外呼叫 LLM(同樣經來源把關,會花 token)。AI 擬稿與整理期間規格頁會鎖定,完成後恢復。
4. **完整度**:百分比、進度條與待補清單(錯誤 → 待補 → 警告 → 提醒),同 `plc-st spec check`。**點清單的項目**會切到編輯並聚焦對應的欄位或題目。
5. **規格內容**:點位與接線極性、設定值、逾時、啟停順序、互鎖、安全功能與責任的表格。右上角切換「檢視 / 編輯」,檢視時按琥珀色的 **TBD** 直接進入該欄位:
   - 數值欄只填數字(單位在旁邊的欄位),填入後來源自動設為「使用者」;清空 = 改回 TBD。格式不對時紅框並說明,不會寫入規格。
   - 名稱在離開欄位時套用,同單元的互鎖條件、安全功能與題目一起改名;其他單元有同名點位(單元間訊號、共用輸入)時會詢問是否一起改。
   - 「實體」取消勾選 = HMI / 通訊 / 內部訊號,不佔 I/O 通道。增刪點位後規劃摘要會提示「點位已改變」,按「重新規劃機架」更新。
   - 每個單元可改名、指定 POU 名稱、「合併到…」其他單元或刪除;「↶ 復原」可逐步還原(包含刪除與合併)。
   - 「JSON 編輯(進階)」可直接修改後「套用 JSON」;還沒套用就按簽核、產生或下載時會先提醒(也可以「放棄修改」)。
6. **簽核**:簽核人、日期 → 記錄規格雜湊;之後規格任何改變(表格編輯、再整理、套用 JSON、匯入)簽核即顯示 **簽核失效**,已簽核時再整理會先確認。
7. **用規格產生**(規格有錯誤時停用;未達 100% 或未簽核會先提醒,TBD 的設定值宣告為 0 並標註,不會由 LLM 猜):
   - **產生此單元(單一程式)**:把需求、點位表、規格與情境骨架帶到「產生」「測試」頁並開始產生,效果同 `generate --spec`;會取代的內容先列出確認。
   - **依單元建立多 POU 工作區**:每個單元一個 FUNCTION_BLOCK(由 LLM 依規格產生,各自有單元情境與互鎖不變式),主程式是自動產生的接線程式;到「產生」頁按「逐一產生 / 驗證」。
     之後規格有改變時,已驗證的 POU 會標示需要重新驗證。
   - **情境骨架 → 測試頁**(每一步的「📝 待補」說明要補哪些 set / expect,補好後按「已補好」)、**點位表 → 產生頁**、**建議機架 → 模擬頁**。
   - **檢查編輯器程式**:核對目前編輯器的程式與規格一致(同 `check --spec`),點問題跳到該行。

規格、需求文字與尚未送出的回答都記在瀏覽器(重新整理後還原;「清除」只清規格與回答;取消「設定 → 介面記憶 → 記住程式碼草稿」則完全不保存)。

![規格頁籤:AI 草稿的規劃摘要與待確認問題](screenshots/e16a/01_draft_questions.png)

![規格表格直接編輯:TBD 補完後題目自動結案](screenshots/e16b/02_edit_table.png)

![依單元建立的多 POU 工作區:每個 FB 帶規格單元,主程式自動接線](screenshots/e16b/07_workspace.png)

**Web API**:`GET /api/spec/examples`;`POST /api/spec/draft`、`/api/spec/refine`、`/api/spec/check`(`settle: true` 讓表格已填好的題目結案)、`/api/spec/sign`、`/api/spec/edit`(`op`:`rename_unit` / `merge_units` / `delete_unit` / `add_unit` / `replan`)、`/api/spec/workspace`、`/api/spec/assets`(一個單元的需求文字、點位表、情境骨架、檔頭、程式核對)。
`/api/generate`、`/api/workspace/verify`、`/api/workspace/merge` 都接受 `spec`(+ `unit`)。規格只接受內容,不會讀取伺服器上的檔案。

---

## 7. 步驟五:虛擬 PLC 模擬

### 7.1 互動模擬
在「**模擬**」頁:
1. 設定「掃描週期 ms」(本例 100;要填 1 以上的整數,空白、0 或負值會說明而不執行)。
2. 按「**單步**」執行一個掃描週期,或「**執行**」連續掃描(速度 ×0.2 / ×1 / ×10,×1 依實際經過時間計算)、「暫停」、「重設」(變數回初值)、
   「**斷電重啟**」(暖啟動:`RETAIN` 變數保留,其餘回初值)。
3. I/O 面板:BOOL 輸入是開關,輸出是燈號,數值直接顯示。切換或輸入的值先以**琥珀色外框**標示為待寫入,下一個掃描週期才生效(跟真的 PLC 一樣):
   執行中 = 下一個掃描週期、暫停時 = 按「單步」或「執行」之後、還沒開始模擬 = 立即單步一次;改回原值即取消。
   整數輸入超出型別範圍(例 INT 填 70000)會說明可用範圍,不會寫入。REAL 計算溢位時顯示紅色的 `+∞` / `NaN`。

![互動模擬:正轉中按逆轉無效](screenshots/D2/05_sim_io.png)

上圖:先按 `fwd_btn` 正轉(`fwd` 燈亮),放開後自保持;正轉中再按 `rev_btn`,`rev` 不會亮(互鎖)。

「測試」頁情境有**設備回授規則**時(見 [8.5](#85-設備回授模型)),模擬頁出現「**套用設備回授規則**」(預設勾選;沒有規則時不顯示):
被規則驅動的輸入(例:`I_BrakeReleased`)在 I/O 面板標示「回授」、開關停用,會依延遲自動跟著輸出改變;取消勾選後按「重設」即恢復手動切換。
批次執行(一般與長時程)也套用同一份規則,結果列出「🔌 設備回授 4 條(觸發 8 次)」。

### 7.2 批次執行與波形
展開「批次執行(輸入事件腳本)」,每行寫 `週期:變數=值`,設定「批次週期數」後按「**執行並繪製波形**」:
```
2:fwd_btn=true
4:fwd_btn=false
15:stop=true
17:stop=false
20:rev_btn=true
50:rev_btn=false
```
![批次執行波形](screenshots/D2/06_sim_wave.png)

波形每個變數一軌:滾輪縮放、拖曳平移、移動游標讀值(游標所在週期的值會同步顯示在 I/O 面板)、雙擊全覽。
上圖可以看到:第 15 週期按停止 → `fwd` 斷開、`wait_lamp` 亮 2 秒;這段期間一直按著 `rev_btn`,`rev` 要等 `wait_lamp` 熄滅後才吸合,
`fwd` 與 `rev` 從未同時為 TRUE。
訊號多(例:20 個以上的 I/O)時,用波形上方的訊號列只看關注的幾條、把要對照的輸入與輸出釘選在一起,見 [7.4](#74-波形訊號篩選與釘選)。

事件的值依變數型別解析:`TRUE` / `FALSE`、`12`、`16#FF`、`1.5`、`T#5s`、列舉名稱、`'文字'`;看不懂的值(例 `TRUE;`)會指出是哪個變數、什麼型別,不會自動猜。

執行期錯誤(例如陣列越界、除以零、迴圈超過 100,000 次)會停止模擬並在編輯器標出行號,錯誤發生在 `IF` / `CASE` / 迴圈條件時也一樣。

**計時器依 PLC 時鐘計時**,和實機相同:同一個計時器在一個掃描週期內呼叫兩次,時間不會變兩倍;有幾個週期沒有呼叫(例如寫在 `CASE` 分支裡),
下次呼叫時 `ET` 會一次補上經過的時間,可能立刻到期(見 [6.1](#61-工控安全檢查safety))。

### 7.3 長時程模擬(計時器快轉)
保溫 2 h、冷卻 30 min、泵浦每 8 h 輪替這類程式,以 100 ms 掃描逐週期模擬要幾萬到幾十萬個週期,一般批次上限 5,000 週期(10 ms 掃描只有 50 秒)。
長時程模擬用**計時器快轉**:某個掃描週期執行完,如果除了「計時器(TON / TOF / TP / LTON…,含 FB 內與實例陣列)的經過時間往前走」以外
**所有變數與 FB 內部狀態都沒變**,下一個週期一定走完全相同的路徑 → 直接跳到下一個計時器到期前一個週期,到期那一週期照常執行。
所以結果(每個變數、計時器 ET、CASE 覆蓋率命中次數、不變式違反的週期、週期數與時間)與逐週期執行**完全相同**,只是快很多。

範例 `examples/soak_oven.st`(熱處理爐:升溫 → 保溫 2 h → 冷卻 30 min,升溫 45 min 逾時警報):

![長時程批次:4 h(144,000 週期)0.002 s 跑完,波形只保留變化點](screenshots/e6/01_long_batch.png)

- 「模擬」頁展開「批次執行」:**時間長度**填 `4h`(也可 `7200s`、`90min`、`500ms`;填了就優先於批次週期數,下方顯示換算的週期數),
  勾「**長時程模式**」(週期數超過 5,000 時會自動勾選並提示),按「執行並繪製波形」。
- 輸入事件除了 `週期:變數=值`,也可以用時間寫:`40min:I_TempReached=true`、`11600s:I_Start=true`、`11600.3s:I_Start=false`
  (換算為「時間 ÷ 掃描週期」四捨五入後的週期之前套用)。
- 結果列:`144,000 週期(4 h 0 min 0 s)· 快轉跳過 99.98% · 變化點 11 列 · 耗時 0.002 s`。長時程模式的波形**只保留數值有變化的週期**:
  每一列的值維持到下一列,週期不連續處畫虛線,軸下方第二列標示中間經過的時間(`+2h`、`+40m`、`+1m40s`);游標讀值以 `2 h 40 min 0 s` 顯示時間。
- 上限:1,000 萬週期、2 萬個變化點(超過後只再列出最終狀態,結果列提示)、單次 30 秒(超過時停在當時的週期並提示)。

情境測試**預設就會快轉**(不用設定),`"ms": 7200000` 的步驟也能直接寫。超過 1 萬個週期的情境在結果下方顯示
「⏩ 長時程:模擬 4 h 5 min 1 s(147,011 個掃描週期,快轉跳過 146,987 個,結果與逐週期相同)」:

![長時程情境:約 4 h 的情境 12/12 PASS](screenshots/e6/03_long_scenario.png)

指令列 `plc-st test` 對長時程情境多印一行模擬時間與快轉統計(短情境輸出不變);`--no-fast` 改回逐週期執行,可用來比對:
```
plc-st test examples/soak_oven.st examples/soak_oven.scenario.json --require-coverage
plc-st test examples/soak_oven.st examples/soak_oven.scenario.json --no-fast
```
```
模擬 4 h 5 min 1 s(147,011 個掃描週期;快轉跳過 146,987 個 = 99.98%)· 耗時 0.00 s
PASS
CASE 覆蓋率 6/6 個標籤(100%)
模擬 4 h 5 min 1 s(147,011 個掃描週期;逐週期執行(未快轉))· 耗時 4.94 s
PASS
CASE 覆蓋率 6/6 個標籤(100%)
```
**什麼時候不會快轉**(自動退回逐週期,結果一樣正確,只是不會變快):
- 程式、不變式或 observe **讀取正在計時的計時器 ET**(例:`IF t.ET >= T#3s THEN …`、`ET => et`、顯示剩餘時間):ET 每週期都在變,
  無法保證跳過的週期內門檻不會成立。要快轉的話改用另一個計時器的 `Q` 判斷門檻。
- 持續閃爍 / 振盪的計時器(例:500 ms 閃爍燈):每次只能跳到下一次閃爍前,快轉幅度受最短的計時器限制。
- 每個週期都在變的程式:累加器、斜坡、PID 積分、自由執行的計數器等。

### 7.4 波形訊號篩選與釘選
I/O 一多(分揀產線、多段輸送線常見 20 個以上),波形要上下捲動,最上面的輸入和最下面的輸出沒辦法同屏對照。
波形上方的**訊號列**(執行過模擬後出現)可以只畫關注的 5–8 條:

![訊號列:「釘選」檢視只畫 4 條,按啟動後 CV3 → CV2 → CV1 依序啟動、停止時 CV1 → CV2 → CV3 依序停止](screenshots/e9/02_wave_pinned_inputs_outputs.png)

- **檢視**:`全部`(預設)/ `輸入`(VAR_INPUT、VAR_IN_OUT)/ `輸出`(PROGRAM 的 VAR_OUTPUT;實例陣列元素 `ax[1].busy` 這類 FB 成員輸出不算)/ `釘選`(只畫釘選的)。
- **搜尋**:輸入名稱的一部分(不分大小寫);多個關鍵字用空白或逗號分隔,符合任一個就畫(例:`cv lamp`)。
- **選擇訊號**(展開):每個訊號一個晶片,取消勾選 = 不畫;按晶片上的 📌 = **釘選**,釘選的訊號依釘選順序畫在波形最上面、
  不受檢視與搜尋影響,與其餘訊號之間有一條分隔線。取消勾選已釘選的訊號會同時取消釘選。
- **在波形左側的名稱上點一下**也能釘選 / 取消釘選(滑過時游標變成手指並提示);拖曳平移後放開不算點擊。
- 右側顯示「顯示 4 / 20 條 · 釘選 4」;`全部顯示` 清除搜尋與隱藏、回到「全部」(釘選保留);「全部勾選 / 全部取消勾選 / 清除釘選」在展開的清單下方。
- **會記住**:檢視、隱藏與釘選以訊號名稱(不分大小寫)存在瀏覽器,重新整理或改程式後,同名訊號沿用(搜尋字不記);
  「設定 → 介面記憶 → 清除記憶」一併重設。互動模擬、一般批次與長時程波形都用同一份選擇;I/O 面板不受影響。

範例:`examples/sop_conveyor.st`(三段輸送線,20 個訊號),批次事件
`0:I_EStopOk=true`、`0:I_CV1OlOk=true`…`5:I_StartPB=true`、`140:I_StopOk=false`(完整寫法見 `tests/ui_e9.js`),
釘選 `I_StartPB`、`Q_CV3`、`Q_CV2`、`Q_CV1` 後切到「釘選」檢視,就能在同一屏看到「下游先啟動、上游先停」的順序(上圖)。

### 7.5 機架視圖(S7-1200)
(從選型到匯出走一遍的例子見 [第 10 節 選擇機型與模組](#10-選擇機型與模組s7-1200)。)
「模擬」頁「虛擬 PLC」卡片下方的**機架**卡片,把實際的 CPU 與擴充模組畫成機架示意圖,並把每個 I/O 通道的燈號**綁定**到
點位表與程式中有 I/O 位址(`AT %I0.0`、點位表 address 欄)的變數,上機前就能看出「哪個變數接在哪個端子、有沒有接錯」。

![機架卡片:CPU 1214C + SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ2,液位槽範例綁定的 12 個通道亮綠燈](screenshots/e11_h3/02_tank_bound.png)

- **組態**:CPU(插槽 1)、訊號板 SB、插槽 2–9 的下拉選單(型錄 S7-1200 全系列:CPU 13 種、擴充模組 18 種、訊號板 9 種);
  CPU 接不了的插槽自動停用(1211C 不能接、1212C 只到插槽 3)。「載入示範機架」= 原型組合;「試用:液位槽範例」另外把
  `examples/rack/` 的點位表與程式放進「產生」頁與編輯器、Profile 改為 `siemens-s7-1200`。
  展開「組態 JSON」可直接貼上 `plc-st hw check` 用的組態檔(含 `start` 自訂起始位址;先清空再貼也可以,清空時不會移除機架),或「下載 rack.json」給指令列使用;組態會記住。
  自己設定過的機架,在載入示範、試用範例、清除機架或把 CPU 改回「(未設定)」之前都會先確認。
- **機架圖**:H0 模組正視圖依型錄寬度左右相接,訊號板疊在 CPU 正面,模組下方標示插槽、型號與位址範圍(TIA Portal 預設配置;
  插槽 3–9 與類比模組為推定,待實機 HV-S11)。自行建模的示意外觀,不是廠商照片、不含商標。縮放鈕可放大 / 縮小 / 符合寬度;
  手機或窄欄時機架在框內左右捲動。
- **燈號(還沒執行模擬時)**:已綁定變數的通道亮**綠燈**;兩個變數接在同一個通道時燈號加**黃色外框**;
  CPU 的 RUN/STOP 為**黃燈(STOP)**;機架組態有錯誤時 CPU 的 **ERROR 紅燈**、出問題模組的 **DIAG 紅燈**(正常為綠)。
  裝不上的模組畫成**紅色虛線框**(例:CPU 1212C 接到插槽 4),空著的插槽畫成灰色虛線框。
- **燈號跟著模擬**(按「執行」或「單步」之後):燈號改為**亮燈 = TRUE**,綁定的通道加**淺灰外框**(看得出哪些通道有接線),
  卡片上方的狀態列顯示「執行中 / 暫停 / 批次回放 · 週期 · 時間」。互動模擬每個掃描週期更新;批次與長時程執行後顯示最後一個週期,
  **游標移到波形上就回放那個週期**(離開波形回到最後一個週期)。
  - **點數位輸入燈 = I/O 面板的開關**:待寫入的燈加**琥珀色閃爍外框**,I/O 面板的開關同步;執行中下一個掃描週期生效,
    暫停時按「單步」或「執行」後生效;再點一次取消。`WORD` / `BYTE` 整組讀取(例 `DI_Word AT %IW8 : WORD`)時點哪顆燈就切換哪個位元
    (S7:`%I8.0` = 位元 8)。鍵盤可用 Tab 移到輸入燈、空白鍵或 Enter 切換。
  - 輸出燈由程式決定、不可點;被**設備回授規則**驅動的輸入(見 [8.5](#85-設備回授模型))加**藍色外框**、不可點;批次回放時唯讀。
  - **類比通道**:模組下方的讀值晶片顯示 `通道 · 原始值 · 工程值`(還沒模擬時顯示綁定的變數名稱與量程;CPU 內建類比與類比訊號板
    沒有燈號,只在這裡顯示),類比模組的通道燈亮綠 = 有模擬值;點類比輸入的燈號或讀值會跳到 I/O 面板該變數的數值欄輸入原始值。
    通道表多一欄「模擬值」(原始值後附 mA / V 與工程值)。量程、工程值、斷線與超量程見下方 [7.6](#76-類比模組換算原始值--工程值斷線與超量程)。
  - **RUN/STOP 綠** = 執行中或批次回放(錄製時為執行狀態)、**黃** = 暫停或停止;**ERROR 紅** = 機架組態錯誤或模擬執行期錯誤
    (例:陣列索引超出範圍;互動模擬與批次執行都會),修正後重新開始模擬即熄滅;滑鼠移到 ERROR 燈可看錯誤訊息。
  - 燈號只跟著**程式**宣告的 `AT` 變數:只在點位表、程式宣告沒有 AT 或位址不同的變數沒有模擬值,燈號畫**灰色虛線外框**,
    滑鼠移過去會說明原因(與交叉檢查「模擬與匯出依程式」一致)。
  - 程式或掃描週期改過、模擬沒在執行時,機架回到「綁定」顯示並提示重新開始模擬;執行中修改程式時燈號繼續跟著(仍在執行修改前的程式)。

![液位槽範例互動模擬:啟動後泵浦 Q_Pump 與出料閥 Q_Valve 亮、AI_Level 原始值 13824 → 閥開度讀值 13824,通道表「模擬值」欄](screenshots/e11_h3b/01_live_pump_valve.png)

![批次執行後游標停在第 151 週期:機架回放那個週期的燈號與讀值](screenshots/e11_h3b/02_replay_cursor.png)
- **滑鼠移到燈號**(手機:點一下;可切換的輸入燈點一下 = 切換並顯示):通道種類與序號、位址、所在模組、綁定的變數(型別、點位表第幾行 · 程式第幾行);
  `WORD` / `BYTE` 整組讀取數位通道時另顯示是變數的第幾個位元;模擬時另有模擬值、待寫入的值與可以做的操作(或不能切換的原因)。
- **交叉檢查清單**(卡片下方):機架組態(位址重疊、插槽超出、空插槽…)、點位表 × 機架、程式 AT 位址 × 機架
  (規則同 `plc-st hw check`:不在模組上、通道不存在、位元接到類比通道、類比型別 / 對齊、兩個變數接同一通道)、
  點位表 ↔ 程式(同一個變數位址不一致、程式宣告少了 AT)。程式的行號可點、點位表的行號會切到「產生」頁並選取那一行。
- **通道表**(展開):每個模組的通道、位址、綁定的變數與**模擬值**(含沒有燈號的 CPU 內建類比);點一列會在機架上閃爍標出該燈號。
- **定址**:位址依目前的 Profile 解讀(與檢查器、虛擬 PLC 相同)。Profile 不是 `siemens-s7-1200` 時會提示改用 IEC word 編號
  比對(`%IW32` = 位元組 64–65),按「切換為 siemens-s7-1200」即可。

只綁定寫法正確的位址:`INT` 接在數位通道、類比通道對不齊或跨兩個通道、`%M` 都不綁定,原因列在交叉檢查清單。

### 7.6 類比模組換算(原始值 ⇄ 工程值、斷線與超量程)
S7-1200 類比模組把訊號換成 16 位元**原始值**:電流 0 / 4–20 mA 與 0–10 V 的額定範圍 = 0…27648、±10 V 等雙極性 = -27648…27648;
超出額定的**上衝**仍可量測到約 117.6 %(4–20 mA 為 22.81 mA = 32511),再高就是**上溢 32767**;低於下衝下限是**下溢 -32768**,
4–20 mA 低於 1.185 mA(原始值 < -4864)代表**斷線**。數字摘自 S7-1200 系統手冊(表 A-56 / A-59 / A-79 / A-80 / A-138 / A-159~A-162),
**全部待實機**(實機驗證 HV-S12:斷線時的回報值與「啟用斷線診斷」的關係、通道燈 / DIAG 顏色)。

- **量程與工程值寫在機架組態** `analog`(每個通道;沒寫的用型錄列出的第一個量程,TIA Portal 新增模組時的預設,標「預設」):
  ```json
  "4": {"model": "SM 1231 AI4", "analog": {
    "AI.0": {"range": "4-20mA", "scale": [0, 100], "unit": "%", "note": "液位傳送器"},
    "AI.1": "4-20mA"}}
  ```
  `range` 為該模組可選的量程(`plc-st hw show "SM 1231 AI4"` 列出;寫 `4–20 mA`、`+-10V` 也認得),`scale` = 額定範圍對應的工程值
  [下限, 上限] (同 S7 的 `NORM_X` + `SCALE_X`),`unit` 為工程單位。量程不在模組清單 → 組態錯誤(該通道先用預設量程)、
  通道不存在 → 錯誤;SM 1231 / SM 1234 的電壓 / 電流每 2 通道一組選擇,同組不同 → 警告。CPU 內建類比也能寫(`"cpu": {"model": …, "analog": …}`)。
  「載入示範機架」已設好:SM 1231 AI4 通道 0 = 4–20 mA → 0…100 %、SM 1232 AQ2 通道 0 = 4–20 mA → 0…100 %。
- **通道表「量程」欄**:類比通道的下拉選單改量程(寫進組態 `analog`,保留 scale 與備註);工程值 `scale` 請在組態 JSON 設定。
- **讀值晶片與燈號**:模擬時晶片第 3 欄顯示工程值(沒有 scale 時為 mA / V);**斷線 / 上溢 / 下溢** → 晶片紅框紅字、類比模組的
  **通道燈紅**、該模組 **DIAG 紅**(示意;實機行為待 HV-S12);下衝 / 上衝仍在量測範圍,只在文字標「下衝」「上衝」。
  類比輸出(AQ)上溢 / 下溢 = 輸出 STOP 模式替代值(預設 0),4–20 mA 輸出 -6913…-32512 限制為 0 mA。
- **類比輸入模擬**(互動模擬中,機架下方):程式有 `AT` 綁定的每個類比輸入一列 —— 拖曳滑桿或輸入**工程值**(沒有 scale 時為 mA / V)
  → 換算成原始值寫入(同 I/O 面板,下一個掃描週期生效);**斷線**(4–20 mA)/ **上溢** / **下溢**按鈕模擬傳送器故障。

![液位槽範例:液位傳送器斷線 → SM 1231 通道燈與 DIAG 紅、讀值晶片「斷線」、類比輸入模擬列紅字;程式停機並亮警報燈](screenshots/e11_h4/02_wire_break.png)

- **情境可寫工程值與故障**:情境頂層 `"analog"` 指定量程(或由機架組態取得:「測試」頁有機架組態時自動帶入、指令列 `plc-st test --rack rack.json`),
  `set` 可寫 `{"eng": 50}`(工程值)、`{"mA": 12}` / `{"V": 5}`(訊號值)、`{"raw": 13824}` 或 `"wire_break"` / `"overflow"` / `"underflow"`
  (斷線 / 上溢 / 下溢,也可寫中文);`expect` 可寫 `{"eng": 50, "tol": 0.5}`(容差預設為額定範圍的 0.5 %)、`{"mA": 16, "tol": 0.01}`
  或狀態字串;數字仍是原始值。情境表格也可直接輸入 `AI_Level={"eng": 50}`。不符時實際值顯示 `13824(12 mA · 50 %)`。
  範例:`examples/rack/tank_s7_1200.scenario.json`(液位 % / mA、閥開度工程值、上溢與斷線 → 停機警報、下衝不是斷線,12 步)。
  ```json
  {"analog": {"AI_Level": {"range": "4-20mA", "scale": [0, 100], "unit": "%"}},
   "steps": [{"set": {"AI_Level": {"eng": 50}}, "ms": 100, "expect": {"AQ_ValvePos": {"eng": 50}}},
             {"set": {"AI_Level": "wire_break"}, "ms": 100, "expect": {"Q_AlarmLamp": true}}]}
  ```
- **指令列**:`plc-st hw check rack.json` 列出每個類比通道的量程與工程值;`plc-st test prog.st scn.json --rack rack.json`。

---

## 8. 步驟六:情境測試

情境 = 一連串「設定輸入 → 等待 → 比對預期輸出」的步驟,外加**每個掃描週期都要成立**的安全條件(不變式)。它是這個工具最重要的驗收手段。

### 8.1 載入與執行
在「**測試**」頁,「載入情境 JSON 檔」上傳 `scenario.json`,按「**執行情境**」:

![情境測試全部通過](screenshots/D2/07_test_pass.png)

- 表格模式:每列是一個步驟(名稱、設定輸入 `變數=值; …`、等待週期或 ms、預期輸出),可直接編輯、上下移動、新增/刪除;
  點下方變數晶片可插入到目前欄位(有 `PROGRAM` 時只列主程式的變數)。「JSON」切換到原始 JSON,兩邊雙向同步。
- 欄位格式錯誤(例如用了全形分號、等待時間是負數)會標**紅框**,滑鼠移上去說明原因;修正之前不能執行、不能切到 JSON,也不能拿來產生程式。
  文字值含分號或引號時寫成 `"a;b"`。
- 掃描週期:情境檔沒有寫 `scan_ms` 時用 10 ms。情境檔有寫 `profile` 時以它為準(結果下方會註明),和 `plc-st test` 相同。
- 情境和程式碼草稿一起記在這個瀏覽器,重新整理後還在(「設定 → 介面記憶」可關閉)。合併多 POU 工作區要換成整合情境時,會先問是否取代你自己載入或改過的情境。
- 「🛡 全域不變式 2 條(每個掃描週期檢查)」:本例是 `正逆轉互鎖 NOT (fwd AND rev)` 與 `停止優先 NOT (stop AND (fwd OR rev))`。
- 由控制規格產生的情境骨架([6.5](#65-ai-規格訪談從客戶需求開始))每一步會顯示「📝 待補」說明要補的設定與預期值;補好後按「已補好」移除。
- 執行後每步顯示 ✔ 通過 / ✘ 失敗、實際值與時間點;狀態列顯示「✔ 情境 PASS 14/14」。之後改了程式、情境或廠牌 Profile,狀態列改為「⚠ 情境結果已過期,請重跑」;改回原樣就恢復。
  「匯出」頁最上方也會顯示這個狀態(見 [9.1](#91-匯出卡片))。
  單次執行最多 30 秒,超過時停在當時的步驟並說明;更長的測試請用指令列 `plc-st test`(沒有時間限制)。

### 8.2 失敗時怎麼看
把互鎖故意寫錯(正轉中也接受逆轉指令)再執行:

![互鎖違反](screenshots/D2/08_test_fail_interlock.png)

失敗步驟標紅,顯示「⚠ 正逆轉互鎖 違反 @第 9 週期」——不只是某個時間點的輸出不對,而是**第幾個掃描週期**兩個接觸器同時吸合。
用這個週期數回到「模擬」頁批次執行同樣的輸入,就能在波形上看到出錯的瞬間。

### 8.3 產生時用情境驗證
情境載入後再回「產生」頁按「產生 ST」(保持勾選「以『測試』頁情境驗證並修正」):靜態檢查通過的程式還會跑情境,
不符的步驟(例:「scenario step 等待中按逆轉無效: rev expected False but program produced True」)回饋給 LLM 修正。

![以情境驗證並修正](screenshots/D2/09_generate_with_scenario.png)

> 注意:修正 prompt 會包含情境的步驟名稱與期望值,LLM 可能「針對測試」修改。產生後請再讀一次程式,並用你沒給 LLM 看過的情境再測一次。

情境 JSON 欄位見 [18.2](#182-情境-json)。

### 8.4 CASE 狀態覆蓋率
情境全部 PASS 不代表每個狀態都測過。實測中一支狀態機 10/10 PASS,但情境都從初始狀態出發,
從來沒有走過「停在動作中途斷電 → 再上電」這條最危險的路徑。執行情境後,「測試」頁下方的
「**CASE 狀態覆蓋率**」卡片會列出程式裡每個 `CASE` 敘述走過與沒走過的標籤:

![CASE 狀態覆蓋率:正常流程 6/6 PASS,但 RESUME 與 ALARM 未覆蓋](screenshots/e4/01_coverage_partial.png)

- 範例 `examples/clamp_resume.st`(夾持移載站,列舉狀態 + RETAIN)搭配只走正常流程的 `examples/clamp_resume.happy.json`:
  6/6 PASS,但覆蓋率只有 **5/7 個標籤(71.4%)**,`⚠ E_Clamp#RESUME`(斷電再上電後先回安全位置)與 `⚠ E_Clamp#ALARM`(逾時 / 急停)沒有走過;
  狀態列顯示「✔ 情境 PASS 6/6 · CASE 71.4%」(黃色)。
- 每個標籤一個晶片:✔ 走過(滑鼠移上去顯示走過幾次掃描)、⚠ 沒走過;**點晶片跳到該分支所在行**,點「… 第 n 行 CASE st」跳到 CASE。
- 計算方式:每個標籤算一項(`10, 20:` 算兩項;範圍 `100..199:` 算一項,落在範圍內任一值即可);有寫 `ELSE` 時 ELSE 也算一項。
  巢狀 CASE、從未執行到的分支裡的 CASE、FUNCTION 內的 CASE 都會列出;**FUNCTION_BLOCK 內的 CASE 合併所有實例**(含實例陣列每個元素),
  任一實例走過就算涵蓋;宣告了卻從未呼叫的 FB 實例,其 CASE 標籤全部未覆蓋。
- `ELSE ;`(明確寫出「什麼都不做」)也算有 ELSE。單獨測一個 FB(`plc-st test --pou FB_名稱` 或工作區的單元情境)時,只計算這個 FB 自己的 CASE。
- 沒有 `ELSE` 時,若選擇子出現不屬於任何標籤的值,另外提示「⚠ 選擇子出現沒有對應標籤的值(無 ELSE,不執行任何分支):7」——
  常見原因是漏寫狀態或寫錯狀態編號。

補上「移載中斷電再上電(`"restart": "warm"`)」、「夾不到 5 s 逾時」、「急停斷線」等步驟(`examples/clamp_resume.scenario.json`,15 步)後為 7/7 = 100%:

![CASE 狀態覆蓋率 100%](screenshots/e4/03_coverage_full.png)

指令列 `plc-st test` 在結果後印出覆蓋率(程式沒有 CASE 時不印);加 `--require-coverage`(預設 100,也可寫 `--require-coverage 80`)
時覆蓋率未達門檻也會 exit 1,可放進 CI;`--json` 輸出 `passed` / `failures` / `coverage` / `steps`:
```
plc-st test examples/clamp_resume.st examples/clamp_resume.happy.json --require-coverage
plc-st test examples/clamp_resume.st examples/clamp_resume.scenario.json --require-coverage
```
```
PASS
CASE 覆蓋率 5/7 個標籤(71.4%)
⚠ 未覆蓋狀態:clamp_resume 第 46 行 CASE st:E_Clamp#RESUME, E_Clamp#ALARM
FAIL coverage: 71.4% < 100%
exit 1
PASS
CASE 覆蓋率 7/7 個標籤(100%)
exit 0
```
(`exit n` 為指令結束碼。)覆蓋率 100% 只表示每個狀態**至少進去過一次**,不代表每條轉移、每個條件組合都測過;
要特別補「從每個狀態斷電再上電」、「每個狀態下急停」這類異常路徑。

### 8.5 設備回授模型
實際設備的程式每一步都在等現場回授:放煞車後等「煞車放開確認」、伸出氣缸後等「伸出到位」、夾爪夾緊後等「夾緊確認」。
沒有回授模型時,情境必須自己算好時間、在每一步手寫「0.5 s 後 `I_BrakeReleased := TRUE`」,多軸設備動輒數十個事件,
而且程式只要改了一點時序,這些事件就全部要重算。**設備回授規則**改成描述「設備怎麼回應 PLC 輸出」,由虛擬 PLC 自動產生這些輸入:

| 欄位 | 說明 |
|---|---|
| `name` | 規則名稱(步驟停用 / 啟用時用;省略為 `目標 ← 條件`) |
| `when` | 條件,**ST 布林運算式**(可讀輸出、輸入、FB 成員、其他規則的目標),例 `Q_BrakeRelease`、`Q_MotorDown OR (I_AtBottom AND NOT Q_MotorUp)` |
| `target` | 被驅動的輸入(或內部變數;程式的輸出不可當目標) |
| `delay` / `off_delay` | 條件成立 / 不成立後經過多久目標才改變:毫秒數字或 `"500ms"`、`"2s"`、`"1.5min"`、`"1h"`、`"T#1s500ms"`(預設 0) |
| `value` / `off_value` | 目標在條件成立 / 不成立時的值(預設 TRUE / FALSE;**非 BOOL 目標兩個都要給**,例如類比回授 `80.5` / `20.0`);接到類比通道的目標可寫工程值 `{"eng": 50}` 或 `"wire_break"` |
| `initial` | 開始時的回授狀態;省略時以初始狀態求值條件(設備一開始就處於穩態) |
| `enabled` | `false`:一開始停用 |

範例 `examples/brake_lift.st`(升降夾取站:放煞車 → 下降到底 → 夾取 → 上升到頂 → 鎖煞車,每一步有回授逾時,警報復歸時不在上極限就先回原點)
的情境 `examples/brake_lift.scenario.json` 用 4 條規則模擬現場:
```json
"feedback": [
 {"name": "煞車放開", "when": "Q_BrakeRelease", "target": "I_BrakeReleased", "delay": "500ms", "off_delay": "200ms"},
 {"name": "下降到底", "when": "Q_MotorDown OR (I_AtBottom AND NOT Q_MotorUp)", "target": "I_AtBottom", "delay": "3s", "off_delay": "300ms"},
 {"name": "上升到頂", "when": "Q_MotorUp OR (I_AtTop AND NOT Q_MotorDown)", "target": "I_AtTop", "delay": "3s", "off_delay": "300ms", "initial": true},
 {"name": "夾爪夾緊", "when": "Q_Grip", "target": "I_Gripped", "delay": "400ms", "off_delay": "300ms"}
]
```
- 「下降到底」的條件讀自己的目標:馬達下降 3 s 後到底,**停下來後仍在下極限**,直到馬達上升 0.3 s 後才離開——用一行運算式描述「位置會保持」的感測器。
  馬達只運轉一部分就停(例如中途急停),再次運轉時重新計 3 s(簡化模型,不記錄行程位置)。
- 「上升到頂」寫 `"initial": true`:設備一上電就在上極限。
- **時序**:每個掃描週期結束後求值所有條件,到期的規則同時寫入目標,**下一個掃描週期**程式才讀到(延遲 0 = 下一週期)。
  條件在延遲期間又變回去就重新計時(短於延遲的脈衝不會讓設備動作)。不變式、observe 與波形取樣看到的是「這個週期程式讀到的輸入 + 產生的輸出」;
  步驟的 `expect` 看到的是步驟結束時刻(含剛寫入的回授)的值。
- **模擬故障**:步驟加 `"feedback": {"煞車放開": false}` 停用規則——目標維持原值、可以用 `set` 改寫(例:下降中把 `I_BrakeReleased` 設 FALSE 模擬確認訊號斷線);
  `"feedback": {"煞車放開": true}` 重新啟用,從目標目前的值開始再跟隨。**啟用中的規則,其目標不能被 `set` 改寫**(會報錯並提示先停用),避免情境與規則互相覆蓋。
- PLC 斷電再上電(`restart`)不影響設備:啟用中的規則在重啟後立即把目前的回授值寫回目標。
- 與 [7.3 長時程快轉](#73-長時程模擬計時器快轉)相容:快轉只跳到「下一個回授到期」之前,到期那一週期照常執行,結果與逐週期完全相同
  (`brake_lift` 情境約 2 h、7.2 萬個週期 0.02 s 跑完;`--no-fast` 逐週期約 5 s,結果相同)。條件讀取計時中的 `ET` 時不快轉。

在「測試」頁的表格模式,步驟表下方的「**🔌 設備回授規則**」可以直接新增、修改、刪除規則(延遲格式錯誤以紅框提示),與 JSON 同步;
停用 / 啟用規則的步驟在 # 欄顯示 `🔌停` / `🔌啟`(於 JSON 模式編輯)。執行情境後,「觸發」欄列出每條規則改變目標的次數:

![設備回授規則與情境結果:15/15 PASS,觸發 31 次](screenshots/e7/01_rules_and_result.png)

`brake_lift` 情境 15 步(其中 3 步注入故障:煞車放不開、下降中煞車確認訊號斷線、夾爪感測器斷線;另有上升途中急停後保持夾緊、復歸回原點、待機 2 h)
全部 PASS、CASE 覆蓋率 8/8;故意改錯的程式(不等煞車確認就驅動馬達、沒有回授逾時、警報時放開工件、不等夾緊確認就上升、回原點也計數)都會被抓到。

模擬頁使用同一份規則(I/O 面板的「回授」標記,見 [7.1](#71-互動模擬));長時程批次的波形可以看到回授跟著輸出延遲改變:

![長時程批次套用設備回授規則](screenshots/e7/03_long_batch_feedback.png)

指令列:`plc-st test` 有回授規則時多印一行觸發次數;`plc-st run --feedback 規則.json`(JSON 規則清單,或含 `"feedback"` 的情境檔)讓逐週期 trace 也套用規則:
```
plc-st test examples/brake_lift.st examples/brake_lift.scenario.json
plc-st run examples/brake_lift.st --cycles 40 --scan-ms 100 --at 1:I_EStopOk=true --at 2:I_Start=true --feedback examples/brake_lift.scenario.json
```
```
模擬 2 h 0 min 48 s(72,478 個掃描週期;快轉跳過 72,288 個 = 99.74%)· 耗時 0.02 s
設備回授 4 條規則 · 觸發 31 次(煞車放開 13、下降到底 6、上升到頂 8、夾爪夾緊 4)
PASS
CASE 覆蓋率 8/8 個標籤(100%)
```
回授規則是**簡化的設備模型**(延遲跟隨),用來讓等待回授、逾時、故障處理的邏輯可以被測;它不是設備的物理模擬,
實機的動作時間、感測器抖動與機構行程仍要在現場確認。

---

## 9. 步驟七:匯出到各廠牌

### 9.1 匯出卡片
「**匯出**」頁開啟時自動檢查每種格式能否匯出,每張卡片顯示:可匯出 / 不支援(附原因)/ 方言警告數(展開可點擊跳行)、檔案大小,
以及「下載」「預覽」。
匯出頁與產生頁下方都有「⚠ 非安全等級(Non-Safety-Rated)控制邏輯」提示:匯出的程式不能取代安全 PLC / 安全繼電器。
程式有靜態檢查錯誤時,頁面最上方會列出錯誤數與「看問題」:檔案仍可下載,但在廠牌軟體裡一樣無法編譯,請先修正。有語法錯誤的程式不能匯出。

**情境測試狀態**:「可匯出」只代表格式轉得出來,不代表動作正確。頁面最上方會顯示目前這支程式的情境測試狀態,下載時再提醒一次;都**不阻擋匯出**。

| 顯示 | 意思 |
|---|---|
| ⚠ 目前的程式還沒有情境測試結果 | 還沒測過,或重新整理過頁面(結果不保留)。按「執行情境」可以直接在這一頁測 |
| ⚠ 情境測試結果已過期 | 測試之後改過程式、情境、廠牌 Profile 或機架組態(情境有工程值、斷線時)。會寫出改了哪一項 |
| ✘ 情境測試未通過 | 寫出幾項不符與第一項的內容。上機前請先修正 |
| ✘ 情境無法執行 | 例:「測試」頁還是別的程式的情境 |
| ⚠ 沒有檢查任何輸出 | 沒有步驟填「預期輸出」,也沒有不變式真的檢查到(例:沒有步驟、等待都是 0),這樣的情境一定會通過 |
| ✔ 情境測試通過 | 列出步數、不變式、CASE 覆蓋率與還沒補的步驟。產生時或工作區驗證時已用同一份情境測過,也算數 |

![匯出頁:情境測試未通過,仍可匯出](screenshots/qa45/02_export_failed.png)

![匯出卡片與 PLCopen 預覽](screenshots/D2/10_export_cards.png)

| 卡片 | 檔案 | 匯入方式(概要,請以實際軟體版本為準) |
|---|---|---|
| PLCopen XML | `program.xml` | CODESYS / TwinCAT 等:匯入 PLCopenXML。輸出通過官方 TC6 v2.01 XSD 驗證 |
| Siemens SCL | `program.scl` | TIA Portal:外部原始檔 → 新增 → 從原始檔產生區塊;有直接位址時檔頭附 PLC 變數表。**PROGRAM 有靜態變數或 FB 實例時輸出 `FUNCTION_BLOCK "P_FB"` + 背景 DB `"P_DB"` + `ORGANIZATION_BLOCK "P"`**(TIA 的 OB 沒有 Static 區;OB 只呼叫 `"P_DB"();`,監看表用 `"P_DB".變數`);`TON` → `TON_TIME`、`CTU` → `CTU_INT`;標準函式補上參數名稱(`LIMIT(MN := …, IN := …, MX := …)`,TIA 要求),`EXPT(a, b)`、`ADD(a, b)` 這類函式寫法改成 `a ** b`、`a + b` |
| Rockwell L5X | `program.L5X` | Studio 5000:匯入 Program(L5X 的 TargetType 為 Program);`FUNCTION_BLOCK` 轉 Add-On Instruction。**第一次掃描會把非 RETAIN 變數設回初值**,原因見 [9.2](#92-匯出時常見的不支援原因) |
| Mitsubishi GX Works3 | `program.txt` | 標籤表(Tab 分隔,可貼上)+ ST 本體;裝置需人工指定 |
| Omron Sysmac Studio | `program.txt` | 變數表(Tab 分隔)+ ST 本體 |
| 純 ST | `program.st` | 任何 IEC 61131-3 編輯器 |

**位址依機架**(E11 H5):「模擬」頁設定了 S7-1200 機架(見 [7.5](#75-機架視圖s7-1200))時,匯出頁最上方出現「🧩 位址依機架」提示:
程式 `AT` 位址與機架交叉檢查(✔ 都在機架通道上 / ⚠ 幾個不符,點擊跳到該行;規則同 `check --rack`)、接到類比通道的變數與量程
(例 `AI_Level %IW128 · 插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %`),Profile 不是 Siemens 時建議切換。
Siemens SCL 檔頭的 PLC 變數表位址就是程式的 `AT` 位址;PLCopen / L5X / GX Works3 / Sysmac 沒有機架型錄,I/O 位址維持程式原文。
「TIA 標籤表(依機架)」按鈕直接到「產生」頁以位址依機架匯出 PLC 變數表(9.3)。

![匯出頁:位址依機架提示](screenshots/e11_h5/02_export_rack.png)

匯入各廠牌軟體的實際結果**尚未在實機上確認**;實機驗證清單見 `docs/hardware_validation_checklist.md`([實機驗證清單](hardware_validation_checklist.md):59 項,每項有匯入步驟、預期結果與範例檔;
S7-1200 的建議順序在清單第 0 節,多軸綜合範例是 HV-S13、現場假設註解是否保留是 HV-S14;Rockwell 請優先做 HV-R13「運轉中斷電再上電」)。CASE 覆蓋率、設備回授、長時程快轉等只存在虛擬 PLC 裡的功能
不需要實機驗證,清單 1.1 節逐項說明它們與實機的關係。
`python tools/hw_pack.py -o hw_pack --zip` 會把清單中每一項要匯入的檔案一次產生好(原始碼目錄執行),並附上同一支程式在虛擬 PLC 上的情境結果(`hv_*_test.txt`)當作對照。

### 9.2 匯出時常見的不支援原因
- L5X 不支援自訂 `FUNCTION`(Logix 沒有可在運算式內呼叫的使用者函式),請改寫成 `FUNCTION_BLOCK`。
- 含 TOD/DATE/DT 的程式不能匯出 L5X 與 GX Works3(兩者沒有對應型別),卡片會說明原因。
- 64 位元型別:GX Works3 沒有 `LINT` / `ULINT` / `LWORD`,Logix 只有 `LINT`;這些變數直接改成較短的型別會截斷數值,所以拒絕匯出。
- `VAR_GLOBAL` 目前只匯出到 PLCopen(`<globalVars>`)。
- FB 實例陣列:L5X 只接受下界 0 的自訂 FB 實例陣列;標準 FB 陣列(`ARRAY OF TON`)不能匯出 L5X / GX Works3 / Sysmac(見 [6.3](#63-功能塊實例陣列多軸多泵多工站))。
- 列舉型別:Sysmac 以成員名稱直接引用,不同列舉有同名成員(或變數與成員同名)時拒絕並說明;其他格式都可匯出(轉換方式見 [6.2](#62-列舉型別enum))。

**Rockwell 與 IEC 的三個差異(匯出時自動處理,請知道發生了什麼)**
- **斷電後標籤保留舊值**:Logix 的標籤一律保留斷電前的值,IEC 則只有 `RETAIN` 保留、其餘回初值。不處理的話,運轉中停電再送電,自保持的輸出會**自己重新啟動**。
  匯出的 `MainRoutine` 因此有一段 `IF S:FS THEN … END_IF;`(第一次掃描),把非 `RETAIN` 變數設回初值;Add-On Instruction 則用 `Prescan` 常式做同樣的事。
  整個宣告為 `VAR RETAIN` 的 FB 實例不設回初值;同一個 FB 有的實例保持、有的沒有時,AOI 做不到,匯出會拒絕並說明改法(在 FB 內把要保持的變數宣告為 `VAR RETAIN`,或拆成兩個 FB)。
  沒有自動處理的變數(有初值的 `STRING`、超過 256 個元素的陣列、計數器)會列在該區塊的註解。請保留這一段,並在實機做 HV-R13 確認。
- **型別比較窄**:`UINT` / `UDINT` / `WORD` 等會變成有號的 `INT` / `DINT`,`LREAL` 變成 `REAL`。卡片與 `plc-st export` 會逐一列出變數,值可能超出時請先改用較大的型別。
- **BOOL 陣列長度是 32 的倍數**:`ARRAY[0..9] OF BOOL` 匯出為 `BOOL[32]`,多出來的元素不會用到。

### 9.3 點位表 → 各廠牌標籤表
「產生」頁需求卡片的「匯出標籤表」:選格式後按「下載」。下方列出提醒(本例 6 個點位都沒有填位址,TIA 自動配置為 `%I0.0`…`%Q0.2`)。

![TIA 標籤表匯出與提醒](screenshots/D2/11_tag_export.png)

| 格式 | 檔案 | 說明 |
|---|---|---|
| Siemens TIA Portal | `tags_tia.xlsx` | PLC 變數表(PLC tags → Import);沒有位址的點位自動配置 |
| Rockwell Studio 5000 | 標籤 `.CSV` | 可加 Alias 槽號(`I=1,Q=2` → `Local:1:I.Data.n`) |
| Mitsubishi GX Works3 / Omron Sysmac | Tab 分隔文字 | 可直接貼上;IEC 位址寫在註解 |
| CODESYS / TwinCAT | GVL | 保留 `AT` 位址 |

點位註解裡的換行(Excel 的 Alt+Enter)在標籤表裡改成空白,一個點位固定一列。Studio 5000 的 BOOL 陣列長度補到 32 的倍數並提醒。

「位址定址」決定點位表裡的 `%QW2` 指什麼:IEC/CODESYS 是第 2 個 word,Siemens S7 是位元組 2;預設依目前 Profile。

**位址依機架**(E11 H5):設定了機架(「模擬」頁機架卡片)時,匯出標籤表下方多一個「位址依機架」勾選(預設勾選)。TIA Portal 標籤表:
- 沒有位址的 **BOOL 輸入 / 輸出**依序配置到機架空的 DI / DQ 通道(CPU 內建 → 訊號板 → 插槽 2、3…;與 `plc-st hw assign` 相同),
  不會再配置到 CPU 沒有的位元組(例 CPU 1214C 只有 14 點 DI,第 15 點起到插槽 2 的 `%I8.0`);
- 配置不到的輸入 / 輸出(通道不足、INT 等數值點)改放 `%M` 並說明原因,數值點另列出機架空的類比通道(類比點請在點位表填 `%IW` / `%QW`);
  沒有機架時這類點位會被放進 `%IW2` 之類不存在的位址;
- 接到類比通道的點位,註解附通道與量程:`[插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %]`;
- 位址與機架交叉檢查,問題以 `hw:` 列在提醒;機架組態有錯誤(例位址重疊)時拒絕匯出並列出原因。

其他格式(Studio 5000 / GX Works3 / Sysmac / CODESYS)沒有機架型錄,內容不變,只在第一筆提醒說明。取消勾選即回到原本的自動配置。
訊號板類比、CPU 內建 AQ 與 IEC 定址點位表的例子見 [10.5](#105-位址依機架匯出與實機對照表)。

![產生頁:位址依機架匯出 TIA 標籤表](screenshots/e11_h5/01_tags_rack.png)

### 9.4 現場電氣 / 接線假設檢核卡(匯出前確認)
程式常隱含接線前提:停止鈕是常開還是常閉、急停由誰切斷、感測器 PNP / NPN 與 TRUE 代表什麼、正反轉換相要停頓多久……
這些寫錯時**靜態檢查、模擬與情境測試都抓不到**(情境裡的 TRUE / FALSE 也是依同一個假設寫的),只能到現場確認。
工具從程式註解抽出這些假設,在「產生」頁與「匯出」頁變成逐項勾選的檢核卡。

**假設怎麼寫**:LLM 依 system prompt 在檔頭以固定格式列出(手寫程式也建議這樣寫):
```st
(* ASSUMPTIONS:
   - Stop push button is wired NC: stop = FALSE while pressed or when the wire is broken.
   - E-stop is cut by a safety relay; I_EStopOk = TRUE when the safety circuit is healthy.
*)
```
也認得:單行 `(* Assumption: … *)`、`// ASSUME …`、中文 `(* 現場假設: … *)` / `(* 假設:… *)`(中文須接冒號或標題單獨一行;
「假設溫度過高則停機」是「如果」的意思,不算)、連續的 `//` 註解,以及檔頭說明區塊中的 `Assumptions:` / `現場假設:` 小節
(到空白行、另一個「標籤:」或非項目的文字為止;範例 `examples/sop_conveyor.st` 第 9–15 行)。項目符號 `-`、`*`、`1.`、`(1)` 各開始一項,
縮排較深的下一行接在同一項後面;重複的項目只列一次。

**檢核卡**:「產生」頁在產生完成後(或程式中有假設時)出現在「LLM 產生」卡片下方;「匯出」頁在匯出卡片上方。兩處是同一份勾選:
每項有勾選框、假設內容與「第 N 行」(點擊跳到該行),右上角顯示「n / 總數 已確認」(例「0 / 6 已確認」)。

![匯出頁:現場假設檢核卡與匯出卡片提示](screenshots/e10/02_export_unconfirmed.png)

- **未全部確認**:檢核卡顯示「⚠ 尚有 n 項未確認 — 建議全部確認後再匯出(不阻擋匯出)」,每張可匯出的卡片也顯示提示,
  按「下載」照常下載,並以警告訊息提醒。全部勾選後卡片變綠色、提示消失。
- **勾選依程式記住**(只記在這個瀏覽器,`plcst.asm`;「設定 → 介面記憶 → 清除記憶」一併清除;**不是**正式的簽核紀錄):

| 程式的變更 | 勾選 |
|---|---|
| 只改註解、排版、識別字大小寫 | 保留 |
| 改了某一項假設的文字 | 只有那一項要重新確認 |
| 改了程式邏輯(任何敘述、宣告、常數) | **全部要重新確認**(程式可能已不再符合原本的接線) |
| 改回原本的程式 | 原本的勾選回來 |

- **沒有假設註解**:匯出頁顯示「未列出」與寫法提示(產生過的話「產生」頁也顯示)。沒有列出不代表沒有假設,上機前仍要確認接線。
- **匯出檔也帶著假設**:PLCopen / SCL / L5X / GX Works3 / Sysmac 的輸出不會保留檔頭的註解(PLCopen / L5X / GX Works3 / Sysmac 連宣告區的註解也不保留),
  所以匯出時把這些位置上的假設整理成一段 `(* ASSUMPTIONS (field wiring / electrical; confirm on site before commissioning): … *)`
  放在 PROGRAM 本體開頭,在工程軟體裡打開程式就看得到;寫在本體內的假設註解原樣保留、不重複。沒有假設的程式匯出結果不變。
  匯入 TIA Portal / Studio 5000 之後這段註解(與中文)是否完整保留**待實機**:實機驗證清單 HV-S14(SCL)、HV-R12(L5X)。

![範例 sop_conveyor.st:檔頭「現場假設」小節 6 項](screenshots/e10/05_sop_conveyor_export.png)

指令列:`plc-st assumptions prog.st` 列出假設(`--json` 輸出 JSON);`plc-st export` 遇到有假設的程式會在 stderr 提醒(見 [第 13 節](#13-指令列完整流程))。

---

## 10. 選擇機型與模組(S7-1200)

這一章用一個**新的例子**從頭走一遍「實際的 PLC 長什麼樣子」:選擇 CPU 與模組 → 位址配置與交叉檢查 → 機架燈號跟著模擬 →
類比換算與情境 → 位址依機架匯出與實機對照表。每個功能的完整說明在 [7.5 機架視圖](#75-機架視圖s7-1200)、
[7.6 類比模組換算](#76-類比模組換算原始值--工程值斷線與超量程)、[9.1](#91-匯出卡片) / [9.3](#93-點位表--各廠牌標籤表) 與
[第 13 節](#13-指令列完整流程),這裡只把它們串起來。目前只有 **Siemens S7-1200** 有硬體型錄(CPU 13 種、擴充模組 SM 18 種、訊號板 SB 9 種,
`plc-st hw list` 列出);型錄數字摘自 S7-1200 系統手冊,**全部待實機**(實機驗證清單 HV-S11 位址、HV-S12 類比)。

例子是自行撰寫的**加熱攪拌槽**(`examples/rack/mixer_1215c/`),刻意不用示範機架,改用 CPU 1215C + 訊號板 + 數位混合模組:

| 檔案 | 內容 |
|---|---|
| `examples/rack/mixer_1215c/rack.json` | 機架組態:CPU 1215C DC/DC/DC + 訊號板 SB 1231 AI1 + 插槽 2 SM 1223 DI8/DQ8,類比量程與工程值 |
| `examples/rack/mixer_1215c/mixer.csv` | 點位表(11 點,位址依機架填好) |
| `examples/rack/mixer_1215c/mixer_mistakes.csv` | 故意寫錯 4 處的點位表(練習交叉檢查) |
| `examples/rack/mixer_1215c/mixer.st` | 程式:啟動 / 停止、槽蓋互鎖、加熱回差、過溫與類比故障停機、攪拌速度命令 |
| `examples/rack/mixer_1215c/mixer.scenario.json` | 情境 17 步(工程值、mA / V、下溢、上溢) |

| 點位 | 位址 | 接在哪裡 | 說明 |
|---|---|---|---|
| I_StartPB / I_StopOk / I_EStopOk / I_AgitatorFb | %I0.0–%I0.3 | CPU 內建 DI | 啟動(常開)、停止(常閉)、急停迴路正常、攪拌接觸器回授 |
| I_LidClosed | %I8.0 | 插槽 2 SM 1223 DI.0 | 槽蓋關閉 |
| Q_Agitator | %Q0.0 | CPU 內建 DQ | 攪拌馬達 |
| Q_Heater / Q_AlarmLamp | %Q8.0 / %Q8.1 | 插槽 2 SM 1223 DQ.0 / DQ.1 | 加熱器、警報燈 |
| AI_Temp | %IW64 | CPU 內建 AI0(0–10 V) | 槽溫 0…150 °C |
| AI_Flow | %IW80 | 訊號板 SB 1231 AI1(0–20 mA) | 循環流量 0…20 m³/h |
| AQ_Speed | %QW64 | CPU 內建 AQ0(0–20 mA) | 攪拌變頻器速度命令 0…1500 rpm |

### 10.1 選擇 CPU 與模組
「**模擬**」頁的**機架**卡片 → 「設定機架」:

1. **CPU(插槽 1)**:13 種 CPU 依系列分組,選項後面是內建 I/O(例 `CPU 1215C DC/DC/DC · DI14 DQ10 AI2 AQ2`)。
   還沒選 CPU 時訊號板與插槽都停用。選型時先看內建點數夠不夠:**只有 1215C / 1217C 有內建類比輸出(AQ)**;
   CPU 決定能接幾個擴充模組(1211C 不能接、1212C 最多 2 個、其他 8 個),超過的插槽自動停用。
2. **訊號板 SB**:裝在 CPU 正面、**不佔插槽**,適合只差 1–4 點的情況(本例 SB 1231 AI1 加 1 點類比輸入)。
3. **插槽 2–9**:擴充模組從插槽 2 **連續**往右裝(實體上用匯流排連接器一個接一個);中間空著會警告「插槽 3 空著」。
   本例插槽 2 = SM 1223 DI8/DQ8(8 入 8 出的數位混合模組)。

選好後立刻畫出機架(訊號板疊在 CPU 正面),模組下方是 **TIA Portal 預設位址**;卡片下方顯示「✔ 組態可安裝」、通道合計
(本例 DI 22 · DQ 18 · AI 3 · AQ 2)與 **5 V 背板匯流排耗電**(200 / 1600 mA,超過 CPU 可供電流時為錯誤)。
Profile 不是 `siemens-s7-1200` 時,位址以 IEC word 編號顯示並提示「切換為 siemens-s7-1200」,按一下即可(之後的檢查、模擬、匯出都用 S7 位元組定址)。

![從下拉選單建立 CPU 1215C + SB 1231 AI1 + SM 1223 DI8/DQ8:模組下方是預設位址,5 V 匯流排 200 / 1600 mA](screenshots/e11_h6/01_config_dropdowns.png)

組態會記在瀏覽器;展開「組態 JSON」可直接貼上組態檔,或「下載 rack.json」給指令列用(同一個檔案格式)。指令列查型錄:
```
plc-st hw show "CPU 1215C DC/DC/DC"
plc-st hw show "SB 1231 AI1"
```
`hw show` 列出內建 / 模組的 I/O、預設位址與依據(手冊 / 推定)、可選的類比量程、5 V 耗電與尺寸。本例的位址全部是**手冊**數字
(CPU 內建 %I0.0 / %Q0.0 / %IW64 / %QW64、訊號板 %IW80、插槽 2 %I8.0 / %Q8.0);插槽 3 以後與擴充類比模組是**推定**,待實機 HV-S11。

### 10.2 位址配置與交叉檢查
點位表的 address 欄依模組下方的位址範圍填寫;也可以**留空**,匯出 TIA 標籤表時勾選「位址依機架」自動配置(10.5),
或用 `plc-st hw assign` 寫回點位表。填好後機架上**有綁定變數的通道亮綠燈**,卡片下方的**交叉檢查清單**列出位址的問題。

在「產生」頁上傳故意寫錯的 `mixer_mistakes.csv`,回到「模擬」頁:

| 點位表 | 寫錯的位址 | 交叉檢查訊息 | 改成 |
|---|---|---|---|
| 第 6 行 I_LidClosed | `%I1.6` | 通道不存在:CPU 1215C 內建的 DI 只有 14 點(%I0.0–%I1.5) | `%I8.0`(SM 1223) |
| 第 8 行 Q_Heater | `%Q0.0` | 與 Q_Agitator(第 7 行)接在同一個通道(燈號加黃框) | `%Q8.0` |
| 第 10 行 AI_Temp | `%IW65` | 與 CPU 內建的類比通道對不齊:每個類比通道是一個 16 位元字(%IW64、%IW66) | `%IW64` |
| 第 11 行 AI_Flow | `%IW82` | 不在機架任何模組上:實機上這個輸入永遠不會變化(訊號板 SB 1231 AI1 只有 %IW80) | `%IW80` |

卡片標題的徽章同時顯示警告數「**已綁定 7 / 45 · ⚠ 4**」(黃色);點清單中的「點位表第 11 行」會切到「產生」頁並選取那一行。

![交叉檢查:四種位址錯誤、同一通道的燈號黃框、徽章「已綁定 7 / 45 · ⚠ 4」](screenshots/e11_h6/02_cross_check.png)

改用正確的 `mixer.csv` → 「✔ 點位表與程式的 I/O 位址都在機架的通道上」、徽章「已綁定 11 / 45」(綠色)。接著在「程式碼」頁載入
`mixer.st`(宣告由 `plc-st tags mixer.csv` 產生,`AT %I0.0` 等位址與點位表相同):通道表(展開「通道表」)每一列的來源都是
「點位表 N · 程式 M」;點位表與程式的位址不一致或宣告少了 `AT` 時,清單會多一組「點位表 ↔ 程式」。

- **IEC 定址的點位表**:習慣 CODESYS 寫法(`%IW40` = 第 40 個 word = 位元組 80)時,把 Profile 設成 `iec` / `codesys`,
  機架以 IEC word 編號比對(模組下方顯示 `SB AI %IW40`、CPU `AQ %QW32`),同樣綁定 11 個通道;匯出 TIA 標籤表時
  「位址定址」依 Profile 把 `%IW40` 換成 TIA 的 `%IW80` 並逐筆提醒,結果與 S7 寫法的點位表完全相同。
- **程式語法錯誤**時只顯示點位表的綁定;**點位表格式錯誤**時先在「產生」頁的點位預覽修正。

指令列(故意寫錯的點位表、程式 AT 位址):
```
plc-st hw check examples/rack/mixer_1215c/rack.json --tags examples/rack/mixer_1215c/mixer_mistakes.csv
plc-st check examples/rack/mixer_1215c/mixer.st --rack examples/rack/mixer_1215c/rack.json
```
```text
組態檢查:沒有問題
點位表 examples/rack/mixer_1215c/mixer_mistakes.csv:11 個點位 · I/O 位址 11 個 · 沒有位址的 BOOL 輸入 / 輸出 0 個
交叉檢查:4 個警告
  warning: line 6: hw: I_LidClosed 的 %I1.6 通道不存在:CPU 1215C DC/DC/DC 內建的 DI 只有 14 點(%I0.0–%I1.5)
  warning: line 8: hw: Q_Heater 的 %Q0.0 與 Q_Agitator(第 7 行)接在同一個通道
  …
```
`hw check` 前半段是機架摘要(每個位置的位址範圍與依據、類比量程、5 V 匯流排);點位表用 IEC 定址時加 `--addressing iec`。
`check --rack` 對程式的 `AT` 位址做同樣的檢查(`hw:` 警告);本例 0 個 `hw:` 警告(TIA 的 `dialect:` 提醒是說 SCL 匯出會把位址移到 PLC 變數表)。

### 10.3 機架燈號跟著模擬
按「單步」或「執行」開始互動模擬後,燈號改為**亮 = TRUE**(綁定的通道加淺灰外框),卡片上方顯示「暫停 · 週期 …」:

1. **點輸入燈 = I/O 面板的開關**:點 CPU 的 DI.1(停止鈕常閉 = TRUE)、DI.2(急停迴路正常)、DI.3(攪拌回授)與
   **SM 1223 的 DI.0(槽蓋關閉)**,待寫入的燈閃琥珀色框,下一個掃描週期生效。
2. 在機架下方的**類比輸入模擬**輸入槽溫 **25 °C**、流量 **5 m³/h**(換算成原始值 4608 / 6912 寫入)。
3. 點 DI.0(啟動)→ 單步 → 再點一次放開:攪拌(CPU DQ.0)與加熱器(SM 1223 DQ.0)的燈亮;CPU 內建 AQ0 的讀值晶片
   顯示 `16589 900.0 rpm`(滑鼠移過去:原始值 16589 → 12.00 mA · 900.0 rpm)。

![互動模擬:CPU 與 SM 1223 的燈號跟著變數、讀值晶片顯示槽溫 25 °C / 速度 900 rpm / 流量 5 m³/h,下方類比輸入模擬列](screenshots/e11_h6/04_live.png)

輸出燈由程式決定、不可點;RUN/STOP 綠 = 執行中、黃 = 暫停;執行期錯誤時 ERROR 紅燈。燈號只跟著**程式**宣告的 `AT` 變數
(只寫在點位表的變數沒有模擬值,畫灰色虛線框)。批次執行後游標移到波形上可回放那個週期的燈號(見 7.5)。

### 10.4 類比換算與情境
**量程**:用下拉選單建立的組態還沒有 `analog`,每個類比通道是**型錄第一個量程**(TIA Portal 新增模組時的預設,標「預設」):
CPU 內建 AI 0–10 V、CPU 內建 AQ 0–20 mA、**SB 1231 AI1 則是 ±10V**。本例的流量計是 0–20 mA,所以要改量程:
展開「通道表」→ 訊號板 AI.0 的「量程」下拉選 **0-20mA**(寫進組態 `sb.analog`)。**工程值**(°C、m³/h、rpm)在組態 JSON 設定 ——
展開「組態 JSON」貼上 `examples/rack/mixer_1215c/rack.json`,或在對應位置加上:
```json
"cpu": {"model": "CPU 1215C DC/DC/DC", "analog": {
  "AI.0": {"range": "0-10V", "scale": [0, 150], "unit": "°C", "note": "槽溫傳送器 0–10 V"},
  "AQ.0": {"range": "0-20mA", "scale": [0, 1500], "unit": "rpm", "note": "攪拌變頻器速度命令"}}},
"sb": {"model": "SB 1231 AI1", "analog": {
  "AI.0": {"range": "0-20mA", "scale": [0, 20], "unit": "m³/h", "note": "循環流量計 0–20 mA(沒有斷線偵測)"}}}
```
`scale` = 額定範圍(0…27648)對應的工程值,同 S7 的 `NORM_X` + `SCALE_X`。通道表與讀值晶片隨即顯示「→ 0…150 °C」等。

![量程與工程值:讀值晶片顯示量程,11 個通道綁定](screenshots/e11_h6/03_bound_ranges.png)

**類比輸入模擬列**依量程提供不同的故障按鈕:CPU 內建 0–10 V **不支援負值**(範圍 0…176.4 °C,只有「上溢」);
訊號板 0–20 mA 有「上溢」「下溢」但**沒有「斷線」**—— 0–20 mA 的 0 mA 仍是合法讀值,接線斷掉時讀到的就是 0
(要偵測斷線請用 4–20 mA 傳送器並選有 4–20 mA 量程的模組,例 SM 1231 AI4,見 7.6)。按流量計的「下溢」(-32768)→ 單步:
訊號板讀值晶片紅框「下溢」,程式同一個掃描週期停機、警報燈(SM 1223 DQ.1)亮。訊號板與 CPU 內建類比**沒有通道燈與 DIAG**,
故障只顯示在讀值晶片與模擬列(實機的指示方式待 HV-S12)。

![流量計下溢:訊號板讀值紅框、攪拌與加熱器停止、警報燈亮](screenshots/e11_h6/05_underflow.png)

**情境**(「測試」頁「載入情境 JSON 檔」選 `mixer.scenario.json` → 執行 → `PASS · 17/17 步驟 · 37 項檢查`):
- 類比輸入可寫工程值 `{"eng": 25}`、訊號值 `{"V": 3.8}` / `{"mA": 1}`、`"underflow"` / `"overflow"`;輸出比對 `{"eng": 900}`
  (容差預設額定範圍的 0.5 %)或 `{"mA": 12, "tol": 0.01}`。
- 量程寫在情境頂層 `"analog"`;**刪掉 `analog` 時由機架組態取得**(「測試」頁有機架時自動帶入、指令列加 `--rack`;兩邊都有時情境優先)。
- 不符時實際值附訊號值與工程值,例:期望 800 rpm → `expected {"eng":800} got "16589(12 mA · 900 rpm)"`。
- 類比變數建議宣告成 `INT`;宣告成 `WORD` / `UINT` 時,負的原始值(下衝、斷線)以同一個 16 位元字判讀,情境與機架顯示的結果相同。
- `--rack` 的機架組態有錯誤(例如量程寫錯)時不執行情境,先列出錯誤;變數位址不在機架的類比通道上時,訊息會寫出位址。
- **換算的量化誤差**:60 °C 換成原始值是 11059,程式換回來是 59.9989 °C(< 60),所以情境用 **61 °C** 測「≥ 60 °C 停止加熱」;
  在邊界值上比對時請留意(或在程式裡用回差 / 容差)。

```
plc-st test examples/rack/mixer_1215c/mixer.st examples/rack/mixer_1215c/mixer.scenario.json --rack examples/rack/mixer_1215c/rack.json
```
```text
類比通道:AI_Temp 0-10V(0…27648 = 0…10 V) → 0…150 °C;AI_Flow 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h;AQ_Speed 0-20mA(0…27648 = 0…20 mA) → 0…1500 rpm
PASS
```

### 10.5 位址依機架匯出與實機對照表
- **TIA 標籤表**(「產生」頁 → 匯出標籤表選 Siemens TIA Portal,「位址依機架」預設勾選,見 9.3):類比點的註解附通道與量程,
  例 `AI_Flow` → `[訊號板 SB 1231 AI1 AI.0 · 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h]`;沒有位址的 BOOL 點位依序配置到
  **CPU 內建 → 訊號板 → 插槽 2…** 的空通道(把 `mixer.csv` 的 BOOL 位址清空再匯出:5 個輸入 = %I0.0–%I0.4、3 個輸出 = %Q0.0–%Q0.2;
  要接在 SM 1223 的點位請在點位表自己填位址)。

![位址依機架匯出 TIA 標籤表:BOOL 點位配置到 CPU 內建通道、類比 3 點附量程](screenshots/e11_h6/07_tags_rack.png)

- **匯出頁**最上方「🧩 位址依機架」:程式 `AT` 位址與機架對照(本例「✔ 11 個 I/O 位址都在機架通道上」)與類比通道清單;
  「TIA 標籤表(依機架)」一鍵回到「產生」頁匯出。Siemens SCL 匯出檔頭的 PLC 變數表位址就是程式的 `AT` 位址。

![匯出頁:CPU 內建 AI / 訊號板 AI / CPU 內建 AQ 的量程](screenshots/e11_h6/08_export_rack.png)

- **實機對照表**:「下載 rack.json」後用 `plc-st hw sheet` 產生 Markdown 對照表 —— HV-S11 每個模組的預期位址與「實際位址」空欄、
  HV-S12 每個類比通道的測試點(額定下限 / 中點 / 上限、上衝、上溢,0–20 mA 輸入的下衝 / 下溢,CPU 內建 AI 的負電壓、
  CPU 內建 AQ 的「-1000 → 0 mA(限制為 0)」)與預期原始值,到實機逐列填寫。

```
plc-st tags examples/rack/mixer_1215c/mixer.csv --format tia --rack examples/rack/mixer_1215c/rack.json -o tags_tia.xlsx
plc-st hw sheet examples/rack/mixer_1215c/rack.json -o hw_sheet.md
```

**上機前的順序**(對照 `docs/hardware_validation_checklist.md`):TIA Portal 裝置檢視照 `rack.json` 放入相同的 CPU、訊號板與模組
(不要手動改位址)→ 裝置總覽的位址與對照表一致(HV-S11;不同時把實際起始位址寫進組態 `start` 再 `plc-st hw check`)→
各類比通道設成組態的量程 → 匯入 TIA 標籤表與 SCL → 監看表確認類比讀值與工程值(HV-S12)→ 依程式檔頭的**現場假設**逐項確認接線(9.4)。
虛擬 PLC 與機架圖是開發輔助,**本程式不是安全等級控制邏輯**:急停與加熱器過溫保護必須由硬體安全迴路 / 獨立過溫保護器切斷。

---

## 11. RAG 文件庫

把設備手冊、公司程式規範、函式庫說明加入索引,產生時勾選「使用 RAG 文件檢索」,LLM 會優先依文件內容撰寫,減少編造不存在的函式。

在「**文件**」頁:
1. 選 Embedder:`TF-IDF`(離線,預設)、`hash` 向量(離線)、Ollama / OpenAI / Gemini embedding(需金鑰或本機服務)。
2. 選擇檔案(`.txt .md .st .csv .json .docx .pdf`)→「加入索引」。
3. 用「檢索測試」確認查得到想要的片段。

一次可選多個檔案;讀不了的檔案(損壞的 Word、掃描影像 PDF、空白檔)會說明原因,其他檔案照常加入。文字檔可用 UTF-8、UTF-16 或 Big5;
舊版 `.doc` 請另存成 `.docx`。單一檔案上限 37 MB,超過時畫面會寫出檔案大小,請拆成幾個較小的檔案。指令列索引整個資料夾時同樣略過並列出讀不了的檔案。

![RAG 文件庫](screenshots/D2/12_rag.png)

加入後,按鈕下方列出**已索引的文件**與各自的片段數(重新整理頁面也會從伺服器讀回)。檢索結果只顯示每個片段中與查詢最相關的約 240 字(前後以 … 省略)。
Web UI 的索引存在伺服器記憶體,重啟就消失;要長期使用請用指令列建立索引檔(`plc-st index`,見第 13 節)。

### 11.1 範例廠內 SOP(一鍵載入)
手邊還沒有文件時,按「**載入範例廠內 SOP**」把隨附的兩份範例文件加入索引(離線 TF-IDF 即可,重複按不會重複加入),
自動帶出第一個範例查詢的檢索結果:

![載入範例廠內 SOP:已索引文件 2 份、範例查詢晶片與檢索結果](screenshots/e9/04_rag_sample_loaded.png)

- 兩份文件是本專案**自行撰寫的虛構範例**(「範例工廠」,不對應任何真實工廠):
  `SOP-PLC-01_程式撰寫規範.md`(命名規則、急停與安全輸入、計時器寫在分支外、警報保持與復歸、狀態機、4–20 mA 斷線)、
  `SOP-CV-02_二號輸送線啟停.md`(啟動預警 3 s、下游先啟動、上游先停、急停 / 過載 / 堵料 5 s)。原始檔在 `examples/docs/sop/`。
- 「檢索測試」下方的**範例查詢**晶片(例:「堵料光電遮斷多久要停機?」)點一下就查詢,可以看到 RAG 取回的是哪一段。
- 出現「**試用:依範例 SOP 產生程式**」卡片:按「填入範例需求、點位表與情境,勾選 RAG」→ 產生頁填入需求(只寫「依 SOP-PLC-01 /
  SOP-CV-02 撰寫二號輸送線的程式」,**沒有寫任何時間與條件**)與點位表(輸入 8 / 輸出 6),「測試」頁換成依 SOP 撰寫的情境
  (27 步、4 條不變式,只用點位表上的 I/O),並勾選「使用 RAG 文件檢索」與「以情境驗證並修正」(已修改過的需求 / 點位表 / 情境會先確認)。
  到「設定」選好 LLM 後按「產生 ST」:LLM 必須從 SOP 取得時間與異常處理規定,情境才會通過。
- 參考解 `examples/sop_conveyor.st` 在「測試」頁 **PASS 27/27 · CASE 100%**;情境會抓到違反 SOP 的寫法(啟動順序顛倒、沒有預警、
  停止時一起停、警報不保持、堵料光電未恢復就能復歸、堵料時間不對…)。
- 要換成自己的規範:「清空」後加入貴廠文件即可;範例只是示範流程。

指令列:
```
plc-st index --sample -o sop.idx.json
plc-st search sop.idx.json "堵料光電遮斷多久要停機?" --top-k 1
plc-st generate @examples/sop_conveyor.req.txt --tags examples/sop_conveyor.csv --index sop.idx.json --provider openai -o conveyor.st
plc-st test conveyor.st examples/sop_conveyor.scenario.json
```
(`index --sample` 使用隨套件安裝的同一份範例,pip 安裝版也能用;可與自己的文件路徑一起寫:`plc-st index 我的文件 --sample -o idx.json`。)

---

## 12. 手機、平板與寬螢幕

- 寬度 ≤ 820px 時改為底部導覽列,「程式碼」與各頁籤一次顯示一個;點問題清單會自動切到編輯器並定位。
- 情境表格的寬度不到 500px 時(手機,或把右欄拉窄),每一步改成直式:名稱、設定輸入、等待、預期輸出各一行(見下圖)。
- 寬度 ≥ 1600px 時可按頂列「雙頁籤」,右側同時顯示兩個頁籤(例:模擬看波形 + 測試跑情境)。右欄用上方的下拉選單、`Shift`+點頁籤
  或 `Alt`+`Shift`+`0`~`6` 指定,可「對調」;視窗變窄時自動回到單頁籤。

![雙頁籤(1920 px):左欄「模擬」—— 多軸範例批次回放上升途中的機架燈號與釘選波形;右欄「測試」—— 21 條設備回授規則、PASS 38/38、CASE 14/14](screenshots/f1b/02_dual_sim_test.png)

<img src="screenshots/D2/13_mobile_test.png" alt="手機版情境測試" width="300">

---

## 13. 指令列完整流程

同一個例子用指令列走一遍(以下輸出為實際執行結果)。先把 BM-02 的檔案複製到工作資料夾:
```
cp plc_st/benchmark_tasks/02_fwd_rev_interlock/requirement.md req.md
cp plc_st/benchmark_tasks/02_fwd_rev_interlock/points.csv points.csv
cp plc_st/benchmark_tasks/02_fwd_rev_interlock/scenario.json scenario.json
```
(pip 安裝版的題庫位置:`python -c "import plc_st, os; print(os.path.dirname(plc_st.__file__))"` 底下的 `benchmark_tasks/`。)

**點位表 → VAR 宣告**
```
plc-st tags points.csv
```
```
VAR_INPUT
  fwd_btn : BOOL; (* 正轉按鈕 *)
  rev_btn : BOOL; (* 逆轉按鈕 *)
  stop : BOOL; (* 停止按鈕 *)
END_VAR
VAR_OUTPUT
  fwd : BOOL; (* 正轉接觸器 *)
...
```

**產生**(`@檔案` 表示從檔案讀需求;`--scenario` 讓情境也參與修正;沒有金鑰可先用 `--provider mock` 試流程)
```
plc-st generate @req.md --tags points.csv --provider mock -o mock.st
plc-st generate @req.md --tags points.csv --provider openai --model gpt-5.4-mini --scenario scenario.json -o main.st
plc-st generate @req.md --tags points.csv --provider claude --index docs.idx.json --top-k 4 -o main.st
plc-st generate @req.md --tags points.csv --provider claude --max-tokens 16000 -o main.st
plc-st generate @req.md --tags points.csv --provider openai --model gpt-5.4-mini --profile rockwell --price 0.25,2 -o main.st
```
產生後自動執行 check;有修正時印出 `info: auto-repair used 1 round(s)`。`--profile` 決定 prompt 帶入的平台規則(見 [5.1](#51-依廠牌-profile-的平台規則));
每次結束印出服務端回報的 token 用量,加 `--price 輸入,輸出`(USD / 百萬 tokens)時一併估算費用(見 [5.2](#52-token-用量與估算費用))。回應被截斷時印出
`error: LLM response truncated (stop_reason=max_tokens; …)`,請用 `--max-tokens` 調高(`eval` 也有同名選項)。

**靜態檢查**(有 error 時 exit 1;警告不影響 exit code)
```
plc-st check main.st
plc-st check main.st --profile rockwell
```
```
warning: line 13: dialect: Logix has no IEC TOF block; use an FBD_TIMER tag with the TOFR instruction
warning: line 16: dialect: Logix has no T# literal; use DINT milliseconds
```

**模擬**(輸出每個掃描週期的 CSV;`--at 週期:變數=值` 指定週期設定輸入,`--trace` 寫到檔案)
```
plc-st run main.st --cycles 6 --scan-ms 100 --at 1:fwd_btn=true --at 3:fwd_btn=false
```
```
cycle,time_ms,fwd_btn,rev_btn,stop,fwd,rev,wait_lamp
1,100,False,False,False,False,False,False
2,200,True,False,False,True,False,False
3,300,True,False,False,True,False,False
4,400,False,False,False,True,False,False
...
```

**情境測試**(不符時列出 FAIL 並 exit 1,可放進 CI;程式有 CASE 時另印 CASE 狀態覆蓋率,`--require-coverage` 見 [8.4](#84-case-狀態覆蓋率))
```
plc-st test main.st scenario.json
```
```
PASS
```

**匯出**
```
plc-st export main.st --format plcopen --validate -o main.xml
plc-st export main.st --format scl -o main.scl
plc-st export main.st --format l5x -o main.L5X
```
```
schema: OK (PLCopen TC6 v2.01)
```
`--format`:`plcopen`、`scl`、`l5x`、`gxworks`、`sysmac`、`st`。`--validate` 需要 lxml(`pip install ".[xsd]"`)。
目標廠牌要注意的地方(型別變窄、需要改寫的寫法)會以 `warning: line n: …` 印在 stderr,和匯出頁卡片的「方言警告」相同;有語法錯誤的程式不會匯出。

**現場假設**(見 [9.4](#94-現場電氣--接線假設檢核卡匯出前確認))
```
plc-st assumptions examples/sop_conveyor.st
```
```
現場電氣 / 接線假設 6 項(上機前請逐項到現場確認接線與設定):
  [ ] 第 10 行  啟動、復歸按鈕為常開(NO)接點:按下 = TRUE
  [ ] 第 11 行  停止按鈕為常閉(NC)接線:未按 = TRUE,按下或斷線 = FALSE → 全線依序停止
  ...
```
`--json` 輸出 `items`(text / line / key)、`logic`、`count`。程式有假設時,`plc-st export` 會在 stderr 印
`info: 程式列出 6 項現場電氣 / 接線假設,匯入實機前請逐項確認(plc-st assumptions …)`(不影響輸出與 exit code)。

**標籤表**
```
plc-st tags points.csv --format tia -o tags.xlsx
plc-st tags points.csv --format logix --logix-slots I=1,Q=2 -o tags.csv
```
```
warning: fwd_btn: 點位表未指定位址,自動配置 %I0.0
...
wrote tags.xlsx (2042 bytes, 6 warnings)
```

**多 POU 工作區**(見 [5.3](#53-多-pou-工作區先逐一產生並驗證-fb再組裝主程式))
```
plc-st workspace examples/workspace/tank_ws.json -o tank.st
plc-st test examples/workspace/fb_valve.st examples/workspace/fb_valve.unit.json --pou FB_Valve
plc-st merge main.st fb_valve.st types.st -o all.st
```

**RAG 索引**
```
plc-st index examples/docs -o docs.idx.json
plc-st search docs.idx.json "TON 計時器" --top-k 1
plc-st index --sample -o sop.idx.json
```
(`--sample`:加入隨套件安裝的範例廠內 SOP,見 [11.1](#111-範例廠內-sop一鍵載入)。)

**S7-1200 硬體型錄**(CPU、擴充模組 SM、訊號板 SB 的訂貨號、點數、預設位址與類比量程;數字摘自 Siemens 系統手冊並附表號,**待實機**確認)
```
plc-st hw list
plc-st hw list --type sm
plc-st hw show "CPU 1214C DC/DC/DC"
plc-st hw show "SM 1231 AI4" --slot 3
plc-st hw show 6ES7232-4HB32-0XB0 --json
```
```
SM 1231 AI4(SM 1231 AI 4 x 13 bit)  訂貨號 6ES7 231-4HD32-0XB0
  類型:擴充模組 SM · Profile siemens-s7-1200
  I/O:類比輸入 AI 4 點
  預設位址(插槽 3;TIA Portal 自動配置,可在裝置組態變更):
    AI  4 點  %IW112 – %IW118  8 位元組  推定
  類比輸入量程(每 2 通道一組設定):
    ...
    4-20mA  0…27648 = 4…20 mA;上衝到 32511(22.81 mA)、下衝到 -4864(1.185 mA);低於 -4864 表示斷線(open wire)
...
```
型號可寫代號、完整名稱或訂貨號(不分大小寫與空白,`Relay` = `RLY`;CPU 要寫版本,`1214C` 會列出 3 個候選)。預設位址的「依據」:
**手冊** = 手冊圖表直接寫出(CPU 內建、訊號板、插槽 2 的數位模組),**推定** = 依每個位置「數位 4 位元組、類比 16 位元組」的規律推定
(插槽 3–9 與類比模組),須在 TIA Portal 的裝置總覽確認。完整型錄與類比值表見 `docs/hardware_catalog.md`。

**機架組態、位址配置與點位表交叉檢查**(E11 H2;目前只有 S7-1200 型錄,其他廠牌維持文字說明;Web UI 的機架視圖在 H3 加入;
從選型到匯出的完整例子見 [第 10 節](#10-選擇機型與模組s7-1200))

機架組態是一個 JSON 檔,寫出 CPU、訊號板與每個插槽的模組(型號寫法同 `hw show`:代號、名稱或訂貨號):
```json
{"name": "示範機架(原型組合)", "cpu": "CPU 1214C DC/DC/DC", "sb": null,
 "slots": {"2": "SM 1221 DI16", "3": "SM 1222 DQ16", "4": "SM 1231 AI4", "5": "SM 1232 AQ2"}}
```
TIA Portal 的裝置組態可以改模組的起始位址(實際配置待實機 HV-S11 確認),有改過的模組寫成
`{"model": "SM 1231 AI4", "start": {"AI": "%IW96"}}`(起始位元組或位址;只有一種 I/O 的模組也可寫 `"start": 96`),
摘要的「依據」欄會顯示「自訂」。
```
plc-st hw check examples/rack/s7_1200_demo.json
plc-st hw check examples/rack/s7_1200_demo.json --tags examples/rack/tank_mistakes.csv
plc-st hw check examples/rack/s7_1200_demo.json --tags examples/rack/tank_s7_1200.csv --strict
plc-st hw assign examples/rack/s7_1200_demo.json --tags examples/rack/tank_unassigned.csv -o points_addr.csv
plc-st check examples/rack/tank_s7_1200.st --rack examples/rack/s7_1200_demo.json
plc-st tags examples/rack/tank_unassigned.csv --format tia --rack examples/rack/s7_1200_demo.json -o tags_tia.xlsx
plc-st hw sheet examples/rack/s7_1200_demo.json -o hw_sheet.md
```
```
機架組態 examples/rack/s7_1200_demo.json · 示範機架(原型組合)
  Siemens SIMATIC S7-1200(CPU 韌體 V4.x,訂貨號 …40-0XB0) · Profile siemens-s7-1200 · 位址:S7 位元組定址(TIA Portal 寫法)
  位置      型號                I/O    位址             依據
  CPU 內建  CPU 1214C DC/DC/DC  DI 14  %I0.0 – %I1.5    手冊
                                DQ 10  %Q0.0 – %Q1.1    手冊
                                AI 2   %IW64 – %IW66    手冊
  插槽 2    SM 1221 DI16        DI 16  %I8.0 – %I9.7    手冊
  插槽 3    SM 1222 DQ16        DQ 16  %Q12.0 – %Q13.7  推定
  插槽 4    SM 1231 AI4         AI 4   %IW128 – %IW134  推定
  插槽 5    SM 1232 AQ2         AQ 2   %QW144 – %QW146  推定
  通道合計:DI 30 · DQ 26 · AI 6 · AQ 2
  5 V 背板匯流排:模組耗電 430 mA / CPU 1214C DC/DC/DC 可供 1600 mA(不含通訊模組 CM)
  ...
組態檢查:沒有問題
點位表 examples/rack/tank_mistakes.csv:11 個點位 · I/O 位址 11 個 · 沒有位址的 BOOL 輸入 / 輸出 0 個
交叉檢查:9 個警告
  warning: line 3: hw: I_StopOk 的 %I0.0 與 I_StartPB(第 2 行)接在同一個通道
  warning: line 4: hw: I_Spare 的 %I1.6 通道不存在:CPU 1214C DC/DC/DC 內建的 DI 只有 14 點(%I0.0–%I1.5)
  warning: line 5: hw: I_Door 的 %I2.0 不在機架任何模組上(%I 區已配置:…):實機上這個輸入永遠不會變化
  warning: line 9: hw: AI_Level(INT)的 %IW8 是插槽 2 SM 1221 DI16 的數位通道(%I8.0–%I9.7),不是類比通道
  ...
```

同一個組態檔也能貼到 Web UI「模擬」頁機架卡片的「組態 JSON」(見 [7.5 機架視圖](#75-機架視圖s7-1200)),卡片的「下載 rack.json」可存回給指令列使用。

- **組態檢查**(錯誤 → exit 1):型號不存在或種類不對(插槽只能放 SM、`sb` 只能放訊號板)、插槽超出 CPU 可接數
  (CPU 1211C 不能接、1212C 只有插槽 2–3)、起始位址覆蓋不合法(類比要偶數、超出程序映像區)、覆蓋後位址重疊、
  5 V 背板匯流排耗電超過 CPU 可供電流;插槽中間空著是警告(S7-1200 模組一個接一個裝,實體上不能跳過插槽)。
- **點位表交叉檢查**(警告,`hw:` 開頭;`--strict` 時 exit 1):位址不在任何模組上、通道不存在(例 CPU 1214C 只有 14 點 DI,
  `%I1.6` 不存在)、BOOL 接到類比通道的位元組、INT 等數值型別接到數位模組(`WORD` / `BYTE` 整組讀取數位點不警告)、
  類比通道對不齊(`%IW129`、`%ID128`、`%IB66`)、類比通道宣告為 `WORD` / `UINT`(負值會變成大正數,建議 `INT`)、
  型別與位址大小不符、兩個點位接同一通道、數位輸入 / 輸出點數多於機架通道數;`%M` 位址不檢查。
- 點位表用 IEC word 編號(`%IW32` = 位元組 64)時加 `--addressing iec`;`--json` 輸出機架摘要、每個通道與問題清單(Web API `POST /api/hw/rack` 相同)。
- `hw assign`:把沒有位址的 **BOOL 輸入 / 輸出**依序配置到空的 DI / DQ 通道(CPU 內建 → 訊號板 → 插槽 2、3…,已有位址的點位保留),
  配置結果列在 stderr;INT 等數值點位不自動配置(常是 HMI 設定值或計數),類比點請手動填 `%IW` / `%QW`。
- `check --rack`:程式中的 `AT` 位址做同樣的交叉檢查(英文 `hw:` 警告,格式與其他檢查訊息相同;陣列逐元素檢查、同一陣列的同類問題合併成一筆);
  沒指定 `--profile` 時用機架的 `siemens-s7-1200`。產生 ST(`generate`)目前不帶機架組態。
- `tags --format tia --rack`(E11 H5):TIA PLC 變數表位址依機架(規則見 [9.3](#93-點位表--各廠牌標籤表));指定 `--rack` 時點位表定址預設 `s7`。
  其他格式加 `--rack` 只會在 stderr 第一筆提醒沒有套用;沒有 `--format` 時 `--rack` 是錯誤(要把位址寫回點位表請用 `hw assign`)。
- `hw sheet`(E11 H5):**實機對照表**(Markdown)——HV-S11 每個模組的預期位址與「實際位址」空欄、HV-S12 每個類比通道的測試點
  (額定下限 / 中點 / 上限、上衝、上溢、下衝、斷線或下溢)與預期原始值 / 輸出;預期值由虛擬 PLC 的換算算出,可直接印出到現場填寫。
  `tools/hw_pack.py` 產生的實機驗證包也附這份對照表、機架組態 `rack/` 與位址依機架的 TIA 標籤表。

**模組正視圖模型庫**(E11 H0):型錄的 40 個型號都有自行建模的示意正視圖(Blender 算圖,不是廠商照片、不含商標)與每顆燈的像素座標,
隨套件安裝;`plc-st serve` 以 `GET /hw/s7_1200/index.json` 與 `/hw/s7_1200/<型號>.off.webp` 等提供,Web UI 的機架視圖(H3)用它顯示燈號。
重新產生(開發者)見 `tools/blender/README.md`。

**Web UI**
```
plc-st serve --port 8765
```

---

## 14. 實務題庫與 LLM 評測

### 14.1 實務題庫
30 題貼近現場的控制需求(馬達啟停、正逆轉、星三角、交通號誌、水塔、輸送帶分揀、批次配料、三層電梯、溫控、PI、SFC 步進、
CIP 清洗、照明時段…),每題有需求、點位表、含逐週期互鎖/安全條件的情境與參考解。可當作:
- 寫需求與情境的範本(參考 `plc_st/benchmark_tasks/*/requirement.md`、`scenario.json` 的寫法);
- 驗證工具本身:
```
plc-st bench
plc-st bench --tasks BM-02 -v
```
```
PASS  BM-02  馬達正逆轉互鎖 + 換向停頓時間  [匯出 5/5: plcopen✓ scl✓ l5x✓ gxworks✓ sysmac✓]
```

### 14.2 LLM 評測
比較不同模型在 44 題(14 個功能案例 + 30 題題庫)上的表現。題庫是**盲測**:LLM 只拿到需求與點位表,情境與安全不變式不放進 prompt。
```
plc-st eval --provider claude --model claude-haiku-5-5 --model claude-sonnet-5-5 --suite all --repeat 3
plc-st eval --provider openai --model gpt-5.4-mini --suite bench
```
輸出 `eval_out/<時間>/report.md`(通過率、一次正確率、修正輪數、耗時、token、未通過分類、方言警告)與每一輪的 `.st`。

`--profile rockwell`(1.0 起)讓題庫以該 Profile 產生與檢查(prompt 帶平台規則,TC-07 / TC-08 固定 S7-1200 / Rockwell),報告「方言警告」一節列出總數與最常見類別。
與注入平台規則前的輸出比較:
```
python tools/dialect_stats.py docs/eval_20261206/results_*.json --profile rockwell   # 注入前(2026-12-06 輸出,iec prompt)
plc-st eval --provider openai --model gpt-5.4-mini --suite bench --profile rockwell   # 注入後
python tools/dialect_stats.py eval_out/<時間>/results_*.json --profile rockwell
```
把 `--repeat 3` 拆成幾個行程同時跑比較快,跑完再合併(同一份報告,另列各次通過數、每題穩定度與未通過原因):
```
python tools/eval_merge.py run1/results_*.json run2/results_*.json run3/results_*.json -o merged
```
**實測結果**(階段 E 的新 prompt:平台規則、允許 FB、假設固定格式):

| 模型 | 通過率 | 功能案例 TC | 題庫 BM | 題庫安全不變式違反 | 平均每題 | 日期與次數 |
|---|---:|---:|---:|---:|---:|---|
| `claude-sonnet-5-5` | **106/132(80%)** | 33/42 | **73/90** | 0 | 14.1 s | 2026-12-27,每題 3 次 |
| `claude-haiku-5-5` | 79/132(60%) | 23/42 | 56/90 | 3 | 20.1 s | 2026-12-27,每題 3 次 |
| `gpt-5.4-mini` | 17/44(39%) | 10/14 | 7/30 | 2 | 8.0 s | 2026-12-19,每題 1 次 |
| `gemini-2.5-flash` | 15/44(34%) | 7/14 | 8/30 | 1 | 4.1 s | 2026-12-19,每題 1 次 |

Claude 見 `docs/eval_report_20261227_claude.md`,其他見 `docs/eval_report_20261219_user.md`(使用者實測;當時 Claude 每題 1 次為 35/44 與 24/44,和這次一致)。

- 平台規則注入後(5.1),`gpt-5.4-mini` 的 rockwell 題庫方言警告每支 0.63 項(注入前 9.5 項)、型別錯誤 0(注入前 96 項);S7-1200 / iec 0 項。
- 現場假設固定格式(9.4)遵循率 100%(225 / 225 支,舊 prompt 39.9%)。
- 沒有點位表的功能案例(TC)會有模型自行改變數名稱(例 `stop` 改成 `stop_pb`),情境直接 `unknown variable` —— 實務上請一律附點位表。
- **停止鈕要寫明 NO / NC**:只寫「`stop` 停止」時,兩個 Claude 模型常假設是常閉(`stop = FALSE` 才停)。極性和現場不同時,靜態檢查看不出來;請寫在點位表或控制規格([6.4](#64-控制規格檢查spec)),並逐條確認「現場假設」清單([9.4](#94-現場電氣--接線假設檢核卡匯出前確認))。
- 2026-12-06 舊 prompt:`gpt-5-mini` 31/44(題庫 20/30,該模型已下架)、`gpt-4.1-mini` 18/44(題庫 9/30),見 `docs/eval_report_20261206_openai.md`。

也就是說,**最好的模型在題庫仍有 17 / 90 次沒有通過**,這正是需要情境測試與逐週期不變式的原因。把情境放進修正迴圈後,`claude-sonnet-5-5` 在另一組 7 題由 10/21 升到 21/21。

### 14.3 真實模型產生範例(BM-02 · gpt-5-mini)
2026-12-07 以第 13 節的指令(當時為 `--provider openai --model gpt-5-mini --scenario scenario.json`;`gpt-5-mini` 已於 2026-12 下架)實際產生一次:
- 共 2 次呼叫(初稿 + 1 輪修正),約 63 秒;產生的程式通過 check,14 步情境(含互鎖不變式)PASS。
- 程式寫法與參考解不同(用 `TON` + `F_TRIG` + 自保持旗標,而不是 `TOF`),但行為符合需求——情境測試驗的是行為,不是寫法。
- check 回報 **8 個 `END_IF without ';'` 警告**:這份程式拿去 matiec/OpenPLC 編譯會失敗(8 個錯誤),補上分號後即可編譯、情境仍 PASS。
  這是手冊撰寫時發現並新增的檢查(本工具與 CODESYS 接受省略分號,原本沒有任何提示)。

每次產生的結果都會不同;請把它當作「需要審查與測試的草稿」。

---

## 15. 綜合演練:大型多軸範例(四柱同步升降平台)

前面各章各自介紹一個功能;這一章用一支**大型多軸程式**把它們串起來,從「產生」頁的多 POU 工作區一路走到 S7-1200 匯出,
作為實際專案的操作範本。範例是本專案**自行撰寫的匿名設備**「四柱同步升降平台」(`examples/multiaxis/`):四支立柱各有機械鎖銷、
伺服驅動器、保持煞車與上下極限,四軸同步上升 / 下降。三個 POU 都附既有程式碼,**整章不需要 LLM 金鑰**。

| 檔案 | 內容 |
|---|---|
| `examples/multiaxis/types.st` | TYPE:軸狀態 `E_AxisState`(9 個狀態)、主順序 `E_Seq`(5 個狀態)兩個列舉 |
| `examples/multiaxis/fb_axis.st` | FUNCTION_BLOCK `FB_Axis`(單一立柱軸):解鎖 → 伺服 ON → 放煞車 → 就緒 → 移動,斷電順序相反;每一步等現場回授,逾時 / 就緒中失去回授 / 上下極限同時 ON → FAULT 並記下在哪一步故障 |
| `examples/multiaxis/fb_axis.unit.json` | FB 單元情境 14 步、5 條設備回授規則 |
| `examples/multiaxis/main.st` | PROGRAM `Lift4`:`ax : ARRAY[1..4] OF FB_Axis`、順序 IDLE → POWER_UP → TRAVEL → POWER_DOWN / ALARM、保護(急停、軸故障、荷重 4–20 mA 斷線 / 上溢、光柵、四軸到位時間差 > 2 s 傾斜、超載只能下降)、每 2 h 集中給油、6 項現場假設 |
| `examples/multiaxis/lift4.scenario.json` | 整合情境 38 步:21 條設備回授規則、8 條逐週期安全不變式、荷重工程值與斷線、warm 重啟、兩段 2.5 h 待機 |
| `examples/multiaxis/lift4_ws.json` | 多 POU 工作區(TYPE → FB → PROGRAM);合併結果即 `examples/multiaxis/lift4.st`(360 行) |
| `examples/multiaxis/rack.json`、`examples/multiaxis/lift4.csv` | S7-1200 原型機架(CPU 1214C DC/DC/DC + SM 1221 DI16 + SM 1222 DQ16 + SM 1231 AI4)與 52 點點位表 |

| 步驟 | 用到的功能 | 詳細說明 |
|---|---|---|
| 15.1 載入範例、逐一驗證 POU | 多 POU 工作區、列舉、FB 實例陣列、單元 / 整合情境 | [5.3](#53-多-pou-工作區先逐一產生並驗證-fb再組裝主程式)、[6.2](#62-列舉型別enum)、[6.3](#63-功能塊實例陣列多軸多泵多工站) |
| 15.2 情境測試 | 設備回授、不變式、長時程快轉、CASE 覆蓋率 | [8.4](#84-case-狀態覆蓋率)、[8.5](#85-設備回授模型)、[7.3](#73-長時程模擬計時器快轉) |
| 15.3 模擬 | 機架回放、波形釘選 | [7.4](#74-波形訊號篩選與釘選)、[7.5](#75-機架視圖s7-1200) |
| 15.4 匯出 | SCL(FB + 背景 DB + OB)、現場假設檢核卡、標籤表依機架 | [9.1](#91-匯出卡片)、[9.4](#94-現場電氣--接線假設檢核卡匯出前確認)、[10.5](#105-位址依機架匯出與實機對照表) |

### 15.1 載入範例、逐一驗證三個 POU
1. 「**產生**」頁 → 需求輸入卡片右上角切到「**多 POU 工作區**」。
2. 工作區下方的範例選單選「**四柱同步升降平台(多軸 · 機架)**」→ 按「**載入範例**」。工作區、「產生」頁點位表或「模擬」頁機架組態
   已有自己的內容時,會先列出要取代哪些項目讓你確認(按取消就什麼都不改)。載入後:
   - 三個 POU 分頁:`TYPE E_AxisState`、`FB FB_Axis`、`PRG Lift4`,狀態都是 ○ 未驗證,來源都是「使用既有程式碼(只驗證)」;
   - Profile 改為 `siemens-s7-1200`;
   - 同時套用範例的**點位表 52 點**(「產生」頁)與 **S7-1200 原型機架**(「模擬」頁機架卡片),提示訊息會列出。
   (另一個範例「儲槽轉送站」沒有附機架與點位表,載入它時不會動到這兩項。)
3. 點 `FB_Axis` 分頁:單元情境徽章「14 步 · 回授 5 條」,下方的參數晶片只列 FB 介面(11 個輸入 + 12 個輸出,內部變數不列)。
   單元情境直接用 FB 的參數名稱寫 set / expect,工具自動產生測試外殼;5 條回授規則模擬鎖銷 / 伺服 / 煞車 / 上下行程。

![載入「四柱同步升降平台」:三個 POU 分頁,FB_Axis 的程式碼、單元情境 14 步 · 回授 5 條與參數晶片](screenshots/e12b/01_ws_lift4_loaded.png)

4. 按「**逐一產生 / 驗證**」(或在每個分頁按「驗證此 POU」):依序驗證 TYPE → FB → PROGRAM,後面的 POU 以前面已驗證的版本為前提,
   約 1 秒完成、自動合併放進編輯器。每個分頁的結果列:

   | POU | 結果列 |
   |---|---|
   | `E_AxisState` | ✔ 已驗證 · check 0 錯 / 2 警告(TIA 沒有使用者列舉型別,SCL 匯出改寫成數值 + 名稱註解) |
   | `FB_Axis` | ✔ 已驗證 · check 0 錯 / 0 警告 · 單元情境 PASS 14/14 · CASE 9/9 · 🔌 回授 5 條 |
   | `Lift4` | ✔ 已驗證 · check 0 錯 / 2 警告 · 整合情境 PASS 38/38 · CASE 14/14 · 🔌 回授 21 條 · ⏩ 模擬 5 h 1 min 49 s |

   - 「🔌 回授 n 條」滑過可看觸發次數;「⏩ 模擬 …」只在 1 萬個掃描週期以上的長時程情境出現,滑過可看週期數與快轉跳過的週期
     (本例 181,091 個週期、跳過 180,333 個)。
   - `Lift4` 的 2 個警告是 S7-1200 方言提示:FB 實例陣列在 SCL 會成為多重背景陣列、AT 位址會移到 PLC 變數表(見 15.4),不是錯誤。
   - CASE 14/14 = FB_Axis 的 9 個狀態(四個實例合併計算)+ Lift4 的 5 個狀態。
5. 合併結果卡片:「✔ 已合併 360 行放進編輯器」、POU 位置晶片(`TYPE E_AxisState, E_Seq · 第 3 行`、`FB FB_Axis · 第 17 行`、
   `PRG Lift4 · 第 152 行`,點一下跳到編輯器該行),並說明「Lift4 的整合情境已放到『測試』頁」。編輯器內容與
   `examples/multiaxis/lift4.st` **逐字相同**(也就是指令列 `plc-st workspace` 的輸出)。

![逐一驗證完成:Lift4 整合情境 PASS 38/38、CASE 14/14、回授 21 條、模擬 5 h 1 min 49 s;合併 360 行與 POU 位置晶片](screenshots/e12b/02_ws_lift4_verified.png)

> 想看單元情境擋下錯誤:在 `FB_Axis` 分頁把程式碼改壞(例如拿掉看門狗計時器的逾時判斷),再按「逐一產生 / 驗證」——FB 分頁變 ✘、
> 列出不符的步驟,`Lift4` 不會被處理(後面的 POU 以前面的 POU 為前提)。改回原樣再驗證即可。實際用 LLM 時,這就是
> 「先把 FB 做對、再組裝主程式」的流程:把分頁來源改成「由 LLM 依需求產生」並寫需求(見 5.3)。

### 15.2 情境測試:21 條設備回授、8 條不變式、5 h 長時程
切到「**測試**」頁:合併時已帶入 `Lift4` 的整合情境(設備回授規則表 21 條)。按「**執行情境**」:

- 結果 `PASS · 38/38 步驟`,狀態列 `✔ 情境 PASS 38/38 · CASE 100%`;
- `⏩ 長時程:模擬 5 h 1 min 49 s(181,091 個掃描週期,快轉跳過 180,333 個,結果與逐週期相同)`,實際約 0.5 秒;
- CASE 覆蓋率卡片 14/14:FB_Axis 9 個狀態、Lift4 5 個狀態全部走過。

情境的內容(每一步的名稱就是說明):正常上升 / 下降、已在上方再按上升不動作、超載 17 t 不允許上升、上升途中停止(停在中間)再上升;
保護:下降途中光柵遮斷、第 2 軸煞車放不開(停用回授規則注入故障 → `BRAKE_OPEN` 2 s 逾時 FAULT)、第 2 軸上極限不動作(其他三軸到位 2 s
後**傾斜保護**)、上升途中超載 18 t、荷重訊號斷線、上升途中急停(伺服被 STO 斷電但依序上鎖);其他:停電再復電(warm,RETAIN 上升次數
保留)、夜間待機 2.5 h 自動給油、給油管路堵塞 2.5 h 後保養燈。8 條**逐週期**不變式(各軸上下互斥、四軸方向一致、運轉時煞車已放開且鎖銷
已解除、到極限後不再往同方向運轉、急停 / 光柵 / 警報 / 荷重異常時沒有任何軸運轉、超載不上升)在 18 萬個週期裡一次都沒有違反。

![「測試」頁:21 條設備回授規則、38/38 PASS、長時程快轉、CASE 覆蓋率 14/14(FB_Axis 9 個狀態合併四個實例)](screenshots/e12a/01_test_coverage.png)

> 練習覆蓋率:拿掉注入軸故障的兩步(停用 / 恢復回授規則「煞車2」),並在下一步「傾斜保護」的 `set` 補上 `"I_LowerPB": false`
> (下降鈕原本由被拿掉的步驟放開;情境裡按鈕狀態會延續到後面的步驟)再執行:情境仍然全部 PASS,但覆蓋率變 13/14、
> FB_Axis 那一列出現 `⚠ 未覆蓋狀態:E_AxisState#FAULT` —— 全部 PASS 不代表每個狀態都測過(使用者實測時正是這種情形)。
> 指令列加 `--require-coverage` 時未滿 100% 會 exit 1,可以放進 CI。

### 15.3 模擬:機架回放與釘選波形
切到「**模擬**」頁:機架卡片已是範例機架(CPU 1214C + 插槽 2 SM 1221 DI16 / 插槽 3 SM 1222 DQ16 / 插槽 4 SM 1231 AI4),
徽章「**已綁定 52 / 62**」(點位表與合併後程式的 52 個 I/O 全部對到通道、沒有警告)。接著批次執行一次上升循環:

1. 波形卡片展開「批次執行」:掃描週期 `100` ms、週期數 `110`,事件腳本:
   ```
   0:I_EStopOk=TRUE
   0:I_GuardOk=TRUE
   0:I_StopOk=TRUE
   0:AI_Load=6912
   5:I_RaisePB=TRUE
   7:I_RaisePB=FALSE
   ```
   (`AI_Load=6912` 是 4–20 mA 原始值,= 荷重 5 t;其餘現場輸入由設備回授規則跟隨。)
2. 確認「**套用設備回授規則**」已勾選(共用「測試」頁的 21 條規則)→ 執行。最後一個週期:四軸上極限燈(插槽 2 DI.12–15)亮、
   輸出全部熄滅(已上鎖)。
3. 波形上方「選擇訊號」把關注的訊號 📌 釘選(本例:`seq`、上升鈕、第 1 軸鎖銷 / 伺服 / 煞車的命令與回授、第 1 / 3 軸上升與上極限、運轉燈),
   切到「釘選」檢視只畫這些。
4. 滑鼠移到上升途中(約第 46 週期):機架回放那個週期——插槽 3 的 16 個輸出(四軸解鎖 / 伺服 / 放煞車 / 上升)全亮、鎖銷 / 伺服 / 煞車回授燈亮;
   波形上看得到第 3 軸行程慢 0.5 s(規則延遲 4.5 s),仍在 2 s 傾斜容許內。

![機架回放上升途中的燈號(插槽 3 DQ 16 點全亮)+ 釘選的交握波形,游標在第 46 週期](screenshots/e12b/03_sim_rack_replay.png)

### 15.4 匯出 S7-1200:SCL 與現場假設
切到「**匯出**」頁:

- 卡片:**PLCopen XML / Siemens SCL / 純 ST 可匯出**;Rockwell L5X 不支援(實例陣列下界須為 0)、GX Works3 / Sysmac 不支援
  (尚未支援自訂 FUNCTION_BLOCK),卡片寫明原因。
- SCL「**預覽**」:`FUNCTION_BLOCK "FB_Axis"`;PROGRAM `Lift4` 改為 `FUNCTION_BLOCK "Lift4_FB"` + 背景資料塊 `DATA_BLOCK "Lift4_DB"` +
  `ORGANIZATION_BLOCK "Lift4"`(TIA 的 OB 沒有靜態區),四軸實例陣列成為多重背景陣列 `ax : ARRAY[1..4] OF "FB_Axis";`,
  `TON` → `TON_TIME`,列舉寫成數值 + 名稱註解,檔頭列出要先建立的 PLC 變數(52 個 AT 位址)。這個結構是 S7-1200 實機最優先要確認的項目
  (實機驗證清單 HV-S1、HV-S10)。
- 卡片上方的「**現場電氣 / 接線假設確認**」列出程式檔頭的 6 項假設(常閉停止鈕、急停 STO、光柵輔助輸出、彈簧鎖銷 / 煞車失電保持、
  伺服就緒訊號、荷重 4–20 mA 量程,以及「非安全等級」聲明),到現場逐項確認後勾選,6 / 6 時卡片變綠。
- 需要 TIA 標籤表時:「產生」頁「匯出標籤表」選 TIA 並勾「位址依機架」(類比點註解附量程,見 10.5)。
- **上實機**:實機驗證清單 **HV-S13** 是這個範例的 TIA Portal 匯入步驟 —— 裝置組態同 `rack.json`、匯入位址依機架的變數表與 SCL、編譯,
  再用 PLCSIM 做一段**不必接回授**的冒煙測試(上電警報 → 復歸 → 上升 → 四軸解除鎖銷 → 2 s 沒有鎖銷回授 → 逾時故障、警報 → 復歸),
  每一步的預期值都由虛擬 PLC 實際執行確認。`tools/hw_pack.py` 產生的驗證包附 `multiaxis/` 與 `hv_s13_*` 檔案。

![匯出頁:現場假設 6 / 6 已確認、PLCopen / SCL / ST 可匯出,SCL 預覽(列舉對照、PLC 變數表)](screenshots/e12b/04_export_scl_assumptions.png)

### 15.5 指令列對照
同一個流程的指令列版本(在 repo 根目錄執行,範例檔用相對路徑;`lift4.st` 等輸出寫在目前資料夾):
```
plc-st workspace examples/multiaxis/lift4_ws.json -o lift4.st
plc-st test lift4.st examples/multiaxis/lift4.scenario.json --require-coverage
plc-st hw check examples/multiaxis/rack.json --tags examples/multiaxis/lift4.csv
plc-st export lift4.st --format scl -o lift4.scl
plc-st tags examples/multiaxis/lift4.csv --format tia --rack examples/multiaxis/rack.json -o lift4_tags.xlsx
```
`workspace` 逐一印出三個 POU 的結果(`[2/3] ✔ FUNCTION_BLOCK FB_Axis(既有程式)· check 0 error / 0 warning · 單元情境 PASS 14/14 · CASE 9/9(100%)`),
最後 `工作區完成:3 個 POU 已驗證,合併 360 行 → lift4.st`;`test` 印出模擬時間與快轉比例、21 條回授規則的觸發次數、類比通道量程與覆蓋率;`hw check` 確認組態與 52 個點位
「沒有問題」;`export` 提醒程式列出 6 項現場假設。手機上也能操作(「產生」頁的範例選單與按鈕在畫面內,見第 12 節)。

**LLM 產生版**:`examples/multiaxis/lift4_llm.json` 保留 `types.st`,FB_Axis 與 Lift4 改由 LLM 依需求文字逐一產生,同樣以單元情境 14 步與整合情境 38 步驗證(需求文字由使用者撰寫並實測:2026-12-19 `claude-sonnet-5-5`、`gpt-5.4-mini` 都是 2 次呼叫、0 輪修正就通過,見 `docs/eval_report_20261219_user.md`)。指令:`plc-st workspace examples/multiaxis/lift4_llm.json --provider claude --model claude-sonnet-5-5 -o lift4_llm.st`(需要 API 金鑰)。

---

## 16. 綜合演練:從客戶需求到 PLC(小型地熱輔機)

第 15 節從「已經知道要寫什麼」開始;這一章從**客戶的一段文字**開始,走完 AI 擬稿 → 逐題回答 → 人工整理 → 簽核 → 產生 → 驗證 → 匯出 S7-1200。
範例是本專案**自行撰寫的匿名設備**(`examples/geothermal/`):汽水分離器、循環水泵一用一備、冷卻水塔、起停順序與控制盤。所有數值都是示範值,不可直接用於實機。
只有第 1 步的草稿來自真實 LLM(已存成檔案),**整章不需要金鑰**。

| 步驟 | 用到的功能 | 詳細說明 |
|---|---|---|
| 16.1 需求 → AI 草稿 → 回答 | 「規格」頁籤、來源把關、待確認問題 | [6.5](#65-ai-規格訪談從客戶需求開始) |
| 16.2 人工整理與簽核 | 規格表格編輯、完整度、簽核 | [6.4](#64-控制規格檢查spec)、[6.5](#65-ai-規格訪談從客戶需求開始) |
| 16.3 依單元建立工作區、逐一驗證 | 多 POU 工作區、單元 / 整合情境、規格互鎖 | [5.3](#53-多-pou-工作區先逐一產生並驗證-fb再組裝主程式)、[8](#8-步驟六情境測試) |
| 16.4 規格能抓到哪些錯誤 | 規格一致檢查、不變式 | [6.4](#64-控制規格檢查spec) |
| 16.5 機架模擬與匯出 | 機架視圖、類比換算、SCL、現場假設 | [7.5](#75-機架視圖s7-1200)、[9](#9-步驟七匯出到各廠牌)、[10](#10-選擇機型與模組s7-1200) |

### 16.1 客戶需求 → AI 草稿 → 逐題回答
1. 「**規格**」頁 → 範例需求選「**小型地熱發電示範機組輔機**」→「載入範例需求」。需求像真的客戶會寫的:有幾個明確數字(32 / 28 °C、補水 10 分鐘),
   也有不少留白(「液位太高」「一段時間沒有建壓」)。
2. 有金鑰時按「AI 擬出規格草稿」;沒有金鑰就在「或載入既有規格」選「**小型地熱輔機:AI 草稿(37 題待回答)**」—— 這是 `gpt-5.4-mini` 的實際輸出,沒有修改。
   草稿拆成 4 個單元,提出 37 題;**17 項沒有來源的內容(接點極性、互鎖、安全責任)被改回 TBD**,完整度 50 %。

![AI 草稿:4 個單元、I/O 估算與建議機架、17 項改回 TBD](screenshots/e17/01_draft.png)

3. 逐題回答後按「帶入回答再整理」。`examples/geothermal/02_answers.txt` 是示範工程師的 37 個回答(指令列可直接 `--answers` 帶入),寫回 62 個欄位,完整度 99.4 %。
   - 答案後面可以加說明:「60 %,回差 20(降到 40 % 關排水閥)」—— 括號裡的數字與答案一致就會忽略;不一致(「80 %(或 85 %)」)則視為有歧義,不寫入。
   - Q36「不會自己重新啟動」**未採用**:它不是每個掃描週期都成立的條件,不能寫成互鎖,要由順序的鎖定狀態實作,再用情境測試驗證。

![回答帶入後:完整度與待補清單 —— 雙線圈、REAL 放不進類比通道](screenshots/e17/03_after_answers.png)

### 16.2 人工整理與簽核
回答完還不能直接產生。完整度清單列出 AI 拆分單元時留下的問題,最重要的一個:**主汽閥同時由 `Separator` 與 `PlantMaster` 兩個單元驅動**(雙線圈,後執行的會蓋掉前面的)。
`examples/geothermal/03_edits.json` 記下 61 項人工整理與原因,都是「規格內容 → 編輯」表格做得到的操作:

| 整理 | 為什麼 |
|---|---|
| 主汽閥只由 `PlantMaster` 驅動,`Separator` 改為輸出跳脫訊號 `SeparatorTrip` | 一個實體輸出只能有一個驅動者 |
| 6 個點位改名(`Pump1Trip` → `Pump1OverloadOK`……) | TRUE 代表「未跳脫」,名稱卻叫 Trip,停止條件很容易寫反 |
| 類比點 REAL → INT,補上量程 | 模組給的是 0…27648 原始值,REAL 放不進 `%IW` |
| 單元間的 8 個訊號改為內部訊號 | 6 個被草稿配成實體輸出 `%Q` |
| 補主汽閥極限開關、15 秒閥逾時、11 條互鎖 | 回答裡的決定要變成可檢查的條件 |
| `PlantMaster` 移到泵與冷卻水塔之前 | 急停時泵與風扇在同一個掃描週期停止 |

選「**小型地熱輔機:定稿(4 單元、已簽核)**」可直接看整理後的結果:完整度 100 %、0 錯誤、15 條互鎖。單元間訊號在位址欄顯示來源(例 `← Separator`),不要求接點極性。

![定稿規格:單元間訊號顯示來源單元,全部欄位都有內容](screenshots/e17/04_final_spec.png)

### 16.3 依單元建立工作區、逐一驗證
1. 按「**依單元建立多 POU 工作區**」:四個 FUNCTION_BLOCK 由 LLM 依規格產生,主程式 `Main` 由規格**自動接線**(不經 LLM)。單元間有循環依賴時,檔頭會列出哪些訊號晚一個掃描週期。
2. 想直接看完成的程式:「產生」頁的範例選單選「**小型地熱輔機(控制規格 · 機架)**」→「載入範例」。規格、S7-1200 機架與 24 點點位表會一起套用。
3. 按「**逐一產生 / 驗證**」,約 1 秒完成:

   | POU | 結果 |
   |---|---|
   | `FB_Separator` | 單元情境 PASS 20/20 |
   | `FB_PlantMaster` | 單元情境 PASS 48/48 · CASE 6/6 |
   | `FB_CoolingWaterPumpSet` | 單元情境 PASS 23/23 · CASE 4/4 |
   | `FB_CoolingTower` | 單元情境 PASS 16/16 |
   | `GeoAux` | 整合情境 PASS 67/67 · CASE 10/10 · 模擬 8 h 17 min 49 s |

   每個 FB 的單元情境都自動加上該單元的規格互鎖;合併後的程式檔頭附四個單元的接線極性、安全責任與簽核雜湊,內容與 `examples/geothermal/geothermal.st` 逐字相同。

![逐一驗證完成:五個 POU 都通過,整合情境 67 步、模擬 8 小時](screenshots/e17/05_workspace_verified.png)

4. 到「**測試**」頁執行整合情境:啟動順序、換備用泵、停機順序、高高液位、高壓、急停、兩台泵都失敗、過低水位、閥卡住、訊號斷線、補水逾時……每一種故障之後都確認「復歸前按啟動沒有用、復歸後不會自己啟動」,急停**一解除**(主汽閥還沒關到位)也確認泵與風扇不會自己恢復。

![整合情境 67 步全部通過](screenshots/e17/06_test_pass.png)

### 16.4 規格能抓到哪些錯誤
把參考程式故意改錯 17 種,看四種方法各抓到哪些(`tests/test_e17.py` 每次實測,完整表格在 `examples/geothermal/README.md`):

| 方法 | 抓到 | 說明 |
|---|---|---|
| 程式與規格一致(`check --spec`) | 2 / 17 | 設定值、逾時寫錯 |
| 規格互鎖,逐週期 | 7 / 17 | 不需要任何預期輸出;漏接急停、高高液位不跳脫、兩台泵同時運轉…… |
| 單元情境 | 17 / 17 | |
| 整合情境 | 16 / 17 | 「跳脫沒有鎖定」看不出來:整廠層級還有 `PlantMaster` 的鎖定擋著 |

規格互鎖是**寫好規格就免費得到**的防線,但它只能證明「不該發生的沒有發生」;機組能不能正常啟動,一定要靠情境的預期輸出。
真實 LLM 的對照結果(`docs/eval_report_20261223_spec.md`)也支持這一點:靜態檢查通過的程式有 73 % 行為不對;有預期輸出的情境進入修正迴圈後,較單純的題目通過率由 9/24 升到 18/24。
兩個 Claude 模型重做同一組題目(`docs/eval_report_20261227_claude.md`):只給需求 19/42、給規格 24/42、規格 + 情境 40/42;只給需求時,靜態檢查全部通過,但 55 % 行為不對。

> 這次評測還發現一個編譯器不會警告的錯誤:把類比**原始值**直接和工程值比較(`ReturnWaterTemperature > 32`,原始值其實是 0…27648)。
> 機架組態設定了量程與工程值時,`check --spec` 會列為 error 並附上換算式。

### 16.5 機架模擬與匯出
切到「**模擬**」頁:機架卡片已套用 CPU 1214C DC/DC/DC + SM 1221 DI16 + SM 1231 AI4,24 個點位全部綁定。批次執行可用下列事件(掃描週期 `100` ms、`120` 個週期),設備回授規則共用「測試」頁的 5 條:
```
0:StopPB=true
0:EStopOK=true
0:HighPressureRelayOK=true
0:Pump1OverloadOK=true
0:Pump2OverloadOK=true
0:TankPumpLevelOK=true
0:SeparatorLevel=9677
0:SeparatorPressure=16589
0:ReturnWaterTemperature=9677
5:StartPB=true
8:StartPB=false
```
(9677 = 35 %、35 °C;16589 = 6 bar。)最後一個週期:1 號泵、主汽閥、運轉燈與風扇的輸出燈都亮。

![機架模擬:啟動後 1 號泵、主汽閥、運轉燈、風扇輸出亮](screenshots/e17/07_rack_sim.png)

「**匯出**」頁可匯出 PLCopen XML、Siemens SCL 與純 ST;檢核卡列出 23 項現場接線與安全責任,匯入實機前逐項確認。

指令列對照:
```
plc-st spec refine examples/geothermal/01_draft.spec.json --answers examples/geothermal/02_answers.txt -o refined.spec.json
plc-st spec check examples/geothermal/03_final.spec.json
plc-st workspace examples/geothermal/geothermal_ws.json -o geothermal.st
plc-st test geothermal.st examples/geothermal/geothermal.scenario.json --spec examples/geothermal/03_final.spec.json --require-coverage
plc-st export geothermal.st --format scl -o geothermal.scl
plc-st tags examples/geothermal/geothermal.csv --format tia --rack examples/geothermal/rack.json -o geothermal_tags.xlsx
```
合併檔加 `--spec` 而沒有指定 `--unit` 時,會套用程式中全部單元的互鎖;引用「晚一個掃描週期的單元間訊號」的互鎖只在單元情境檢查,並列出說明。

---

## 17. 疑難排解

| 狀況 | 原因與處理 |
|---|---|
| 產生失敗「HTTP 402 … prepayment credits are depleted」 | LLM 服務額度用完,到該服務的帳單頁加值。錯誤會記為服務錯誤,不是程式問題 |
| 產生失敗「HTTP 401 / 403」 | API Key 錯誤或沒有該 model 的權限;UI 沒填 Key 時會用伺服器環境變數 |
| Ollama 連不上 | 確認 `ollama serve` 在跑、Base URL 正確;Docker 內要用 `http://host.docker.internal:11434` 並加 `--add-host` |
| 每輪修正都是「scenario could not run: unknown variable …」 | 測試頁的情境不是這個程式的,或情境檢查的內部變數(例 `t.Q`)名稱與程式不同。有點位表時,情境的直接變數不在點位表/需求文字會自動略過;否則請到測試頁載入正確情境、在需求中寫明內部變數名稱,或取消勾選情境驗證 |
| 產生失敗「LLM response truncated … 被截斷」 | 回應達到輸出上限(訊息中的 `max_tokens=`),程式只產生一半。到設定頁調高「最大輸出 tokens」(例 16000)、指令列加 `--max-tokens 16000`,或把規格拆小 |
| 產生失敗「no complete ST code … has PROGRAM but no END_PROGRAM」 | 服務端沒回報截斷原因(部分 OpenAI 相容服務)但程式沒寫完,處理方式同上 |
| 點位表「too many columns」/ 預覽「這一列有 n 欄、表頭只有 m 欄」 | 某一欄含半形逗號(通常是註解或陣列初值),依訊息示範用雙引號包住該欄 |
| 點位表「第一列必須是表頭」 | 第一列要寫欄位名稱(至少有 `name`、`type`),例:`name,type,direction,init,comment,address`;從 Excel 複製時要連表頭一起選 |
| 「點位表有 n 處錯誤,已停止產生(未呼叫 LLM)」 | 依清單修正點位表(多出的逗號、重複名稱、非法識別字、方向/位址不一致)後再產生 |
| `--validate` 或 XSD 驗證被略過 | 沒裝 lxml:`pip install ".[xsd]"` |
| 檢查出現 `END_IF without ';'` 等可攜性警告 | 依訊息修正(補分號、改變數名稱);不修正在 CODESYS 可能可用,但 OpenPLC 等嚴格編譯器會失敗 |
| 巢狀註解 `(* (* *) *)` 報語法錯誤 | 多數 PLC 與 matiec 預設不支援巢狀註解,請改寫 |
| 匯出卡片「不支援」 | 卡片會寫原因(例:L5X 不支援 FUNCTION、Logix/GX 無 TOD 型別);依建議改寫或換格式 |
| 「Base URL 要以 http:// 或 https:// 開頭」/「使用自訂 Base URL 時請在「API Key」欄填入該服務的金鑰」 | 見 [第 4 節](#4-步驟二設定-llm):補上通訊協定;自訂服務要用自己的金鑰,伺服器環境變數的金鑰只送官方網址 |
| HTTP 403「請求來自其他網站」/「不是本機位址」 | 直接開啟 `plc-st serve` 顯示的網址;經反向代理或轉址服務使用時加 `--allow-host 主機名稱`(見 [1.3](#13-確認安裝)) |
| 「無法辨識文字編碼或不是文字檔」 | 檔案不是文字(圖片、試算表 `.xlsx`……),或編碼不是 UTF-8 / UTF-16(有 BOM)/ Big5;在 Excel 另存成 CSV 再上傳 |
| 產生失敗「HTTP 429 / 503 …(已自動重試 3 次仍然失敗…)」 | 服務太忙:過幾分鐘再試,或換一個模型。常發生時可調高重試次數,例 `PLC_ST_LLM_RETRIES=5` |
| 產生失敗「HTTP 429」,而且沒有重試 | 訊息寫額度或餘額用完、已達每日上限,或單一請求超過上限:重送沒有用,請儲值、隔天再試,或精簡需求與文件 |
| 產生失敗「服務在 300 秒內沒有回應完」 | 較強的推理模型一次回應可能要好幾分鐘:稍後再試、換較快的模型,或在啟動前設環境變數 `PLC_ST_LLM_TIMEOUT=600`(秒) |
| `serve` 啟動失敗:位址已被使用 | 換埠:`plc-st serve --port 8766` |
| 介面設定怪怪的 | 「設定 → 介面記憶 → 清除記憶」 |

---

## 18. 附錄:檔案格式與快捷鍵

### 18.1 點位表 CSV
| 欄位 | 必填 | 說明 |
|---|---|---|
| `name` | 是 | 變數名稱 |
| `type` | 是 | `BOOL`、`INT`、`REAL`、`TIME`、`ARRAY[0..9] OF INT`… |
| `direction` | 否(預設 `VAR`) | `IN` / `OUT` / `INOUT` / `VAR` / `CONST` / `RETAIN` |
| `init` | 否 | 初值 |
| `comment` | 否 | 說明(含逗號要加雙引號) |
| `address` | 否 | IEC 直接位址 `%IX0.0`、`%QW2`、`%MD10`… |
| `contact` | 否 | 接點型式 `NO` / `NC`(BOOL 輸入) |
| `active` | 否 | TRUE 代表什麼,例「未按下」 |
| `fail_state` | 否 | 斷線時讀到的值:BOOL 填 `TRUE` / `FALSE`,類比填數值 |
| `safety` | 否 | `none` / `backup` / `hardwired` |

### 18.2 情境 JSON
以下為各欄位的寫法示意(變數取自不同題目,不是同一支程式的情境;完整範例見 `plc_st/benchmark_tasks/*/scenario.json`):
```json
{"scan_ms": 100,
 "invariants": [{"name": "正逆轉互鎖", "expr": "NOT (fwd AND rev)"}],
 "steps": [
  {"name": "上電即可正轉", "set": {"fwd_btn": true}, "expect": {"fwd": true, "rev": false}},
  {"name": "等待中按逆轉無效", "set": {"rev_btn": true}, "ms": 1000, "expect": {"rev": false}},
  {"name": "警報燈閃爍", "ms": 2000, "observe": {"lamp": [true, false]}},
  {"name": "斷電再上電", "restart": "warm", "cycles": 1, "expect": {"hours": 12}}
 ]}
```
| 欄位 | 說明 |
|---|---|
| `scan_ms` | 掃描週期(ms,1 以上的整數);沒寫為 10 |
| `name`、`description`、`_…` | 說明用;名稱以 `_` 開頭的欄位是註解,會略過。**其他沒有列在這張表的欄位會報錯**並提示相近的名稱(例:`expected` → `expect`),避免拼錯時檢查整個消失卻顯示 PASS |
| `profile` | 選用:執行時的廠牌 Profile(影響溢位與位元組順序);沒寫時用畫面上方或 `--profile` 指定的 |
| `invariants`(頂層或步驟內) | ST 布林運算式,**每個掃描週期結束**都檢查;違反時回報第幾個週期 |
| `steps[].set` | 這一步開始時設定的輸入(可用 `t.PT`、`a[2]`、`s.f` 等;列舉變數可寫成員名稱 `"WORK"` 或 `"E_Step#WORK"`) |
| `steps[].cycles` / `ms` | 掃描幾個週期,或幾毫秒(向上取整);都沒寫為 1 週期 |
| `steps[].expect` | 這一步結束時的預期值(可比對 FB 成員 `t.Q`;列舉可寫成員名稱) |
| `steps[].observe` | 這一步期間變數必須**出現過**清單中的每個值(閃爍、脈波) |
| `steps[].restart` | `"warm"`(保留 RETAIN)或 `"cold"`,模擬斷電再上電。**現場輸入也回到初值**(BOOL = FALSE、數值 = 0),仍然成立的輸入要在同一步的 `set` 重新寫一次(例 `"estop_ok": true`);由設備回授規則驅動的輸入會自動寫回 |
| `fast_forward` | 預設 `true`:計時器快轉(長時程情境數秒內跑完,結果與逐週期相同,見 [7.3](#73-長時程模擬計時器快轉));`false` 改為逐週期執行 |
| `feedback` | 設備回授規則清單 `[{"name", "when", "target", "delay", "off_delay"}]`(見 [8.5](#85-設備回授模型)) |
| `steps[].feedback` | `{"規則名稱": false}` 停用 / `true` 啟用回授規則(模擬設備故障 / 修復) |
| `analog` | 類比變數的量程與工程值 `{"AI_Level": {"range": "4-20mA", "scale": [0, 100], "unit": "%"}}`(見 [10.4](#104-類比換算與情境));有機架組態時不必寫 |
| `spec`、`steps[].todo` | 控制規格產生的情境骨架使用(見 [6.5](#65-ai-規格訪談從客戶需求開始)) |

### 18.3 快捷鍵
| 按鍵 | 功能 |
|---|---|
| `Ctrl`+`Enter` | 執行模擬 |
| `Ctrl`+`Shift`+`Enter` | 靜態檢查 |
| `Ctrl`+`/` | 註解切換 |
| `Tab` / `Shift`+`Tab` | 縮排(先按 `Esc` 再按 Tab 可離開編輯器) |
| `Alt`+`0`~`6` | 切換頁籤(規格、產生、模擬、測試、匯出、文件、設定) |
| `Alt`+`Shift`+`0`~`6` / `Shift`+點頁籤 | 雙頁籤模式指定右欄 |
| `Enter` | 規格表格:套用並移到下一列同一欄;待確認問題:跳到下一題 |
| `Alt`+`R` / `Alt`+`P` / `Alt`+`S` | 模擬執行 / 暫停 / 單步 |

### 18.4 介面用語中英對照
Web UI 只有繁體中文。英文版手冊的介面名稱一律用下表的譯名;最後一段是手冊內文的固定術語。

| 中文標籤 | 英文譯名 | 所在頁籤 |
|---|---|---|
| `規格` | Spec | 頁籤 |
| `產生` | Generate | 頁籤 |
| `模擬` | Simulate | 頁籤 |
| `測試` | Test | 頁籤 |
| `匯出` | Export | 頁籤 |
| `文件` | Documents | 頁籤 |
| `設定` | Settings | 頁籤 |
| `程式碼` | Code | 頁籤 |
| `廠牌 Profile` | Vendor profile | 頂列 |
| `雙頁籤` / `對調` | Split view / Swap | 頂列 |
| `自動` / `亮色` / `暗色` | Auto / Light / Dark | 頂列 |
| `檢查` / `模擬` / `情境` | Check / Simulation / Scenario | 狀態列 |
| `尚未執行` | Not run yet | 狀態列 |
| `ST 程式碼` | ST code | 編輯器 |
| `靜態檢查` / `下載 .st` | Static check / Download .st | 編輯器 |
| `問題 / 輸出` | Problems / Output | 編輯器 |
| `錯誤` / `警告` | Error / Warning | 編輯器 |
| `客戶需求 → 控制規格` | Customer requirement → Control spec | 規格 |
| `需求文字` | Requirement text | 規格、產生 |
| `AI 草稿` / `回答待確認問題` / `用規格產生` | AI draft / Answer open questions / Generate from spec | 規格 |
| `AI 擬出規格草稿` | Draft spec with AI | 規格 |
| `載入範例需求` / `載入範例規格` | Load example requirement / Load example spec | 規格 |
| `匯入 JSON` / `下載規格 JSON` / `清除` | Import JSON / Download spec JSON / Clear | 規格 |
| `規劃摘要` | Plan summary | 規格 |
| `建議機架` | Suggested rack | 規格 → 規劃摘要 |
| `LLM 填了沒有來源的內容 → 已改回 TBD` | Unsourced LLM content → reset to TBD | 規格 → 規劃摘要 |
| `待確認問題` | Open questions | 規格 |
| `未回答` / `帶入回答再整理` | Unanswered / Apply answers | 規格 → 待確認問題 |
| `也請 LLM 依回答更新規格` | Also let the LLM update the spec | 規格 → 待確認問題 |
| `完整度` | Completeness | 規格 |
| `待補` / `提醒` | To do / Note | 規格 → 完整度 |
| `規格內容` | Spec contents | 規格 |
| `點位與接線極性` | I/O points and wiring polarity | 規格 → 規格內容 |
| `接點` / `TRUE 代表` / `斷線讀值` / `安全等級` | Contact / TRUE means / Value on wire break / Safety level | 規格 → 規格內容 |
| `設定值` / `逾時` / `啟停順序` / `互鎖` | Setpoints / Timeouts / Start/stop sequences / Interlocks | 規格 → 規格內容 |
| `安全功能與責任` / `責任歸屬` | Safety functions and responsibility / Responsibility | 規格 → 規格內容 |
| `檢視` / `編輯` / `復原` | View / Edit / Undo | 規格 → 規格內容 |
| `新增單元` / `刪除單元` / `合併到…` | Add unit / Delete unit / Merge into… | 規格 → 規格內容 |
| `重新規劃機架` | Re-plan rack | 規格 → 規劃摘要 |
| `JSON 編輯(進階)` / `套用 JSON` / `放棄修改` | JSON editor (advanced) / Apply JSON / Discard changes | 規格 → 規格內容 |
| `簽核` | Sign-off | 規格 |
| `簽核人` / `簽核規格` / `重新簽核` / `簽核失效` | Signed off by / Sign off spec / Sign off again / Sign-off invalid | 規格 → 簽核 |
| `產生此單元(單一程式)` / `檢查編輯器程式` | Generate this unit (single program) / Check editor program | 規格 → 用規格產生 |
| `情境骨架 → 測試頁` / `點位表 → 產生頁` / `建議機架 → 模擬頁` | Scenario skeleton → Test tab / I/O list → Generate tab / Suggested rack → Simulate tab | 規格 → 用規格產生 |
| `依單元建立多 POU 工作區` | Create multi-POU workspace by unit | 規格 → 用規格產生 |
| `需求輸入` | Requirements | 產生 |
| `使用控制規格` / `規格單元` | Use control spec / Spec unit | 產生 → LLM 產生 |
| `單一程式` / `多 POU 工作區` | Single program / Multi-POU workspace | 產生 → 需求輸入 |
| `點位表 CSV` / `點位預覽` | I/O list CSV / I/O preview | 產生 → 需求輸入 |
| `點位表 → VAR 宣告` | I/O list → VAR declarations | 產生 → 需求輸入 |
| `匯出標籤表` / `位址定址` | Export tag table / Addressing | 產生 → 需求輸入 |
| `位址依機架` | Addresses from rack | 產生 → 需求輸入、匯出 |
| `新增 POU` / `清空工作區` | Add POU / Clear workspace | 產生 → 多 POU 工作區 |
| `由 LLM 依需求產生` / `使用既有程式碼(只驗證)` | Generate with LLM / Use existing code (verify only) | 產生 → 多 POU 工作區 |
| `單元情境` / `整合情境` | Unit scenario / Integration scenario | 產生 → 多 POU 工作區 |
| `從「測試」頁複製` | Copy from Test tab | 產生 → 多 POU 工作區 |
| `產生此 POU` / `驗證此 POU` | Generate this POU / Verify this POU | 產生 → 多 POU 工作區 |
| `未驗證` / `進行中` / `已驗證` / `驗證未通過` | Not verified / In progress / Verified / Verification failed | 產生 → 多 POU 工作區 |
| `合併 → 編輯器` | Merge → editor | 產生 → 多 POU 工作區 |
| `載入範例` | Load example | 產生 → 多 POU 工作區 |
| `儲槽轉送站` | Tank transfer station | 產生 → 多 POU 工作區 |
| `四柱同步升降平台(多軸 · 機架)` | Four-column synchronized lift (multi-axis · rack) | 產生 → 多 POU 工作區 |
| `小型地熱輔機(控制規格 · 機架)` | Small geothermal auxiliaries (control spec · rack) | 產生 → 多 POU 工作區 |
| `LLM 產生` | LLM generation | 產生 |
| `使用 RAG 文件檢索` | Use RAG retrieval | 產生 → LLM 產生 |
| `以「測試」頁情境驗證並修正` | Verify and repair with the Test tab scenario | 產生 → LLM 產生 |
| `產生 ST` | Generate ST | 產生 → LLM 產生 |
| `逐一產生 / 驗證` | Generate / verify all | 產生 → LLM 產生 |
| `停止` | Stop | 產生 → LLM 產生 |
| `非安全等級(Non-Safety-Rated)控制邏輯` | Non-safety-rated control logic | 產生 → LLM 產生、匯出 |
| `產生流程` | Generation timeline | 產生 |
| `初稿` / `輪修正` | First draft / Repair round | 產生 → 產生流程 |
| `差異` / `套用` / `還原原本的程式` | Diff / Apply / Restore previous program | 產生 → 產生流程 |
| `平台規則` / `tokens 未回報` | Platform rules / Tokens not reported | 產生 → 產生流程 |
| `調高「最大輸出 tokens」` | Raise max output tokens | 產生 → 產生流程 |
| `現場電氣 / 接線假設` / `現場電氣 / 接線假設確認` | Field wiring assumptions / Confirm field wiring assumptions | 產生、匯出 |
| `已確認` / `未列出` / `清除勾選` | Confirmed / None listed / Clear checkmarks | 產生、匯出 |
| `虛擬 PLC` | Virtual PLC | 模擬 |
| `執行` / `暫停` / `單步` | Run / Pause / Single scan | 模擬 → 虛擬 PLC |
| `重設` / `斷電重啟` | Reset / Power cycle | 模擬 → 虛擬 PLC |
| `停止` / `執行中` / `暫停` / `批次回放` | Stopped / Running / Paused / Batch replay | 模擬 → 虛擬 PLC |
| `掃描週期 ms` / `批次週期數` | Scan cycle (ms) / Batch cycles | 模擬 → 虛擬 PLC |
| `套用設備回授規則` | Apply device feedback rules | 模擬 → 虛擬 PLC |
| `輸入` / `輸出` / `內部變數` | Inputs / Outputs / Internal variables | 模擬 → 虛擬 PLC |
| `回授` / `待寫入` | Feedback / Pending write | 模擬 → 虛擬 PLC |
| `機架(S7-1200)` | Rack (S7-1200) | 模擬 |
| `機架組態` | Rack configuration | 模擬 → 機架(S7-1200) |
| `設定機架` / `載入示範機架` / `清除機架` | Configure rack / Load demo rack / Clear rack | 模擬 → 機架(S7-1200) |
| `試用:液位槽範例` | Try it: level tank example | 模擬 → 機架(S7-1200) |
| `CPU(插槽 1)` / `訊號板 SB` | CPU (slot 1) / Signal board (SB) | 模擬 → 機架(S7-1200) |
| `組態 JSON` / `下載 rack.json` | Configuration JSON / Download rack.json | 模擬 → 機架(S7-1200) |
| `組態可安裝` / `已綁定` | Configuration valid / Bound | 模擬 → 機架(S7-1200) |
| `切換為` | Switch to | 模擬 → 機架(S7-1200) |
| `點位表 ↔ 程式` | I/O list ↔ program | 模擬 → 機架(S7-1200) |
| `通道表` / `列出全部通道(含未綁定)` | Channel table / List all channels (including unbound) | 模擬 → 機架(S7-1200) |
| `模擬值` / `量程` / `預設` | Simulated value / Range / Default | 模擬 → 機架(S7-1200) |
| `類比輸入模擬` | Analog input simulation | 模擬 → 機架(S7-1200) |
| `斷線` / `上溢` / `下溢` / `上衝` / `下衝` | Wire break / Overflow / Underflow / Overshoot / Undershoot | 模擬 → 機架(S7-1200) |
| `波形` | Waveform | 模擬 |
| `批次執行(輸入事件腳本)` | Batch run (input event script) | 模擬 → 波形 |
| `時間長度` / `長時程模式` | Duration / Long-run mode | 模擬 → 波形 |
| `執行並繪製波形` | Run and plot waveform | 模擬 → 波形 |
| `全部` / `輸入` / `輸出` / `釘選` | All / Inputs / Outputs / Pinned | 模擬 → 波形 |
| `全部顯示` / `選擇訊號` | Show all / Select signals | 模擬 → 波形 |
| `全部勾選` / `全部取消勾選` / `清除釘選` | Check all / Uncheck all / Unpin all | 模擬 → 波形 |
| `情境測試` | Scenario test | 測試 |
| `表格` | Table | 測試 → 情境測試 |
| `載入情境 JSON 檔` / `執行情境` | Load scenario JSON file / Run scenario | 測試 → 情境測試 |
| `全域不變式` | Global invariants | 測試 → 情境測試 |
| `設定輸入` / `等待` / `預期輸出` | Set inputs / Wait / Expected outputs | 測試 → 情境測試 |
| `設備回授規則` | Device feedback rules | 測試 → 情境測試 |
| `ON 延遲` / `OFF 延遲` / `觸發` | ON delay / OFF delay / Triggers | 測試 → 情境測試 |
| `新增步驟` / `新增回授規則` | Add step / Add feedback rule | 測試 → 情境測試 |
| `通過` / `失敗` | Passed / Failed | 測試 → 情境測試 |
| `CASE 狀態覆蓋率` | CASE state coverage | 測試 |
| `未覆蓋狀態` | Uncovered states | 測試 → CASE 狀態覆蓋率 |
| `情境測試通過` / `情境測試未通過` / `情境測試結果已過期` | Scenario test passed / Scenario test failed / Scenario test result is out of date | 匯出 |
| `可匯出` / `不支援` | Exportable / Not supported | 匯出 |
| `方言警告` | Dialect warnings | 匯出 |
| `下載` | Download | 產生 → 需求輸入、匯出 |
| `預覽` / `重新檢查` | Preview / Recheck | 匯出 |
| `機架視圖` / `TIA 標籤表(依機架)` | Rack view / TIA tag table (from rack) | 匯出 |
| `RAG 文件庫` | RAG document library | 文件 |
| `加入索引` / `清空` | Add to index / Clear index | 文件 → RAG 文件庫 |
| `載入範例廠內 SOP` | Load example plant SOPs | 文件 → RAG 文件庫 |
| `檢索測試` | Retrieval test | 文件 |
| `搜尋` / `範例查詢` | Search / Example queries | 文件 → 檢索測試 |
| `試用:依範例 SOP 產生程式` | Try it: generate from the example SOPs | 文件 |
| `填入範例需求、點位表與情境,勾選 RAG` | Fill in the example data and enable RAG | 文件 |
| `LLM 設定` | LLM settings | 設定 |
| `自動修正輪數` / `最大輸出 tokens` | Auto-repair rounds / Max output tokens | 設定 → LLM 設定 |
| `輸入單價` / `輸出單價` | Input price / Output price | 設定 → LLM 設定 |
| `離線示範` | Offline demo | 設定 → LLM 設定 |
| `介面記憶` | UI memory | 設定 |
| `記住程式碼草稿` / `清除記憶` | Remember code draft / Clear memory | 設定 → 介面記憶 |
| `關於` | About | 設定 |
| `點位表` / `點位` / `標籤表` | I/O list / I/O point / tag table | 術語 |
| `控制規格` / `規格草稿` | control spec / draft spec | 術語 |
| `情境` / `步驟` / `不變式` | scenario / step / invariant | 術語 |
| `設備回授` / `快轉` / `長時程` | device feedback / fast-forward / long run | 術語 |
| `掃描週期` / `逐週期` | scan cycle / per scan | 術語 |
| `暖啟動` / `冷啟動` | warm restart / cold restart | 術語 |
| `機架` / `插槽` / `通道` / `燈號` | rack / slot / channel / LED | 術語 |
| `擴充模組` / `訊號板` | signal module (SM) / signal board (SB) | 術語 |
| `原始值` / `工程值` / `訊號值` | raw value / engineering value / signal value | 術語 |
| `回差` / `交叉檢查` / `方言` | hysteresis / cross-check / dialect | 術語 |
| `現場假設` / `功能層備援` | field assumption / functional backup | 術語 |
| `待實機` / `推定` | pending hardware validation / inferred | 術語 |
| `常開` / `常閉` / `自保持` / `復歸` | normally open (NO) / normally closed (NC) / seal-in / reset | 術語 |
| `題庫` / `參考解` | benchmark suite / reference solution | 術語 |
| `實例陣列` / `多重背景` / `背景 DB` | instance array / multi-instance / instance DB | 術語 |

---

本手冊截圖由 UI 測試自動產生(需先 `plc-st serve`):第 3 – 9、11、12 節為 `tests/ui_d2.js`
(`NODE_PATH=$(npm root -g) node tests/ui_d2.js`)、第 2、12 節的介面總覽與雙頁籤為 `tests/ui_f1b.js`,其他截圖為各功能的 `tests/ui_*.js`;
介面改版後重跑即可更新。手冊中的指令由 `tests/test_d2.py` 逐行解析並實際執行驗證;目錄由 `python tools/manual_toc.py --write` 依章節標題產生,
介面文字、功能索引的指令與錨點由 `tests/test_f1b.py` 檢查。
