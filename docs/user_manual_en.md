# PLC ST Auto User Manual
<!-- zh:0 sha:c792e66fd2 -->

[Traditional Chinese version (繁體中文)](user_manual.md) (same content; `tools/manual_sync.py` checks that both stay in sync)

The Web UI and all screenshots are in Traditional Chinese; UI labels are given as **English (中文)**, see the glossary in [18.4](#184-ui-label-glossary).

Applies to version: 1.0.0rc1 (shown by `plc-st --version` and on the **About (關於)** card of the **Settings (設定)** tab) · Written: 2026-12-07 · Section-by-section audit: 2026-12-18 · Last updated: 2026-12-23 (revised after the full functional test)

**Find a section by feature**: see [2.1 Feature index](#21-feature-index-find-the-section-for-a-feature) (Web UI location, command line and section for each feature).

PLC ST Auto turns "control requirements" into IEC 61131-3 Structured Text (ST) that can be imported into PLC engineering software. The workflow is:

**Requirements → LLM generation (optionally with RAG documents) → static check → virtual PLC simulation → scenario test → export to vendor formats**

This manual follows one complete example from start to finish: **BM-02 "Motor forward/reverse interlock + dwell time before reversing"** from the benchmark suite
(files in `plc_st/benchmark_tasks/02_fwd_rev_interlock/`: `requirement.md` = requirement, `points.csv` = I/O list,
`scenario.json` = acceptance scenario, `reference.st` = reference solution). Every step shows the Web UI operation and the corresponding command line.

> **Read this before you use the tool**
> - Generated programs **must always be reviewed by a person**, compiled in the vendor's official engineering software, and tested on real hardware or in the vendor's simulator before they go live.
>   The virtual PLC and the checker of this tool are development aids; **so far, no import result has been validated on any physical PLC** (the items still to be validated are collected in `docs/hardware_validation_checklist.md`).
> - Dialect warnings are conservative heuristic rules. "No warning" does **not** mean that the target IDE will definitely compile the program.
> - The Web UI has **no login**. Use it only on your own computer or on a trusted network (requests sent by web pages of other sites are rejected, see [1.3](#13-verify-the-installation)).
> - **Non-safety-rated control logic**: this tool generates ordinary control programs, not safety-rated programs. Emergency stop and high-risk protection must be implemented in a
>   certified safety PLC / safety relay (ISO 13849 / IEC 61508); safety conditions in the main control program count only as functional backup.
>   "Static check 0 errors, all scenarios passed" does **not** mean that the program can be used directly on a real machine (for the industrial safety checks see [6.1](#61-industrial-safety-checks-safety)).

## Contents
1. [Installation and startup](#1-installation-and-startup)
   - [1.1 Install with pip (recommended)](#11-install-with-pip-recommended) · [1.2 Run with Docker (Web UI only, no Python needed)](#12-run-with-docker-web-ui-only-no-python-needed) · [1.3 Verify the installation](#13-verify-the-installation)
2. [User interface overview](#2-user-interface-overview)
   - [2.1 Feature index (find the section for a feature)](#21-feature-index-find-the-section-for-a-feature)
3. [Step 1: Requirement and I/O list](#3-step-1-requirement-and-io-list)
4. [Step 2: Set up the LLM](#4-step-2-set-up-the-llm)
5. [Step 3: Generate ST](#5-step-3-generate-st)
   - [5.1 Platform rules by vendor profile](#51-platform-rules-by-vendor-profile) · [5.2 Token usage and cost estimate](#52-token-usage-and-cost-estimate) · [5.3 Multi-POU workspace (generate and verify FBs first, then assemble the main program)](#53-multi-pou-workspace-generate-and-verify-fbs-first-then-assemble-the-main-program)
6. [Step 4: Static check and vendor profiles](#6-step-4-static-check-and-vendor-profiles)
   - [6.1 Industrial safety checks (safety:)](#61-industrial-safety-checks-safety) · [6.2 Enumeration types (ENUM)](#62-enumeration-types-enum) · [6.3 Function block instance arrays (multiple axes, pumps, stations)](#63-function-block-instance-arrays-multiple-axes-pumps-stations) · [6.4 Control specification checks (spec)](#64-control-specification-checks-spec) · [6.5 AI specification interview (start from a customer requirement)](#65-ai-specification-interview-start-from-a-customer-requirement)
7. [Step 5: Virtual PLC simulation](#7-step-5-virtual-plc-simulation)
   - [7.1 Interactive simulation](#71-interactive-simulation) · [7.2 Batch run and waveform](#72-batch-run-and-waveform) · [7.3 Long simulations (timer fast-forward)](#73-long-simulations-timer-fast-forward) · [7.4 Filtering and pinning waveform signals](#74-filtering-and-pinning-waveform-signals) · [7.5 Rack view (S7-1200)](#75-rack-view-s7-1200) · [7.6 Analog module scaling (raw values ⇄ engineering values, wire break and over-range)](#76-analog-module-scaling-raw-values--engineering-values-wire-break-and-over-range)
8. [Step 6: Scenario tests](#8-step-6-scenario-tests)
   - [8.1 Load and run](#81-load-and-run) · [8.2 Reading a failure](#82-reading-a-failure) · [8.3 Verifying generated code with a scenario](#83-verifying-generated-code-with-a-scenario) · [8.4 CASE state coverage](#84-case-state-coverage) · [8.5 Device feedback model](#85-device-feedback-model)
9. [Step 7: Export to vendor formats](#9-step-7-export-to-vendor-formats)
   - [9.1 Export cards](#91-export-cards) · [9.2 Common reasons why an export is refused](#92-common-reasons-why-an-export-is-refused) · [9.3 I/O list → vendor tag tables](#93-io-list--vendor-tag-tables) · [9.4 Checklist of field wiring assumptions (confirm before export)](#94-checklist-of-field-wiring-assumptions-confirm-before-export)
10. [Choosing the CPU and modules (S7-1200)](#10-choosing-the-cpu-and-modules-s7-1200)
    - [10.1 Choose the CPU and modules](#101-choose-the-cpu-and-modules) · [10.2 Address assignment and cross-check](#102-address-assignment-and-cross-check) · [10.3 Rack LEDs follow the simulation](#103-rack-leds-follow-the-simulation) · [10.4 Analog scaling and scenarios](#104-analog-scaling-and-scenarios) · [10.5 Export with rack addresses and the hardware check sheet](#105-export-with-rack-addresses-and-the-hardware-check-sheet)
11. [RAG document library](#11-rag-document-library)
    - [11.1 Sample plant SOPs (one-click load)](#111-sample-plant-sops-one-click-load)
12. [Phones, tablets and wide screens](#12-phones-tablets-and-wide-screens)
13. [Complete command-line workflow](#13-complete-command-line-workflow)
14. [Benchmark tasks and LLM evaluation](#14-benchmark-tasks-and-llm-evaluation)
    - [14.1 Industrial benchmark tasks](#141-industrial-benchmark-tasks) · [14.2 LLM evaluation](#142-llm-evaluation) · [14.3 Example generated by a real model (BM-02 · gpt-5-mini)](#143-example-generated-by-a-real-model-bm-02--gpt-5-mini)
15. [Walkthrough: large multi-axis example (four-column synchronous lift)](#15-walkthrough-large-multi-axis-example-four-column-synchronous-lift)
    - [15.1 Load the example and verify the three POUs](#151-load-the-example-and-verify-the-three-pous) · [15.2 Scenario test: 21 feedback rules, 8 invariants, 5 h long run](#152-scenario-test-21-feedback-rules-8-invariants-5-h-long-run) · [15.3 Simulation: rack replay and pinned waveforms](#153-simulation-rack-replay-and-pinned-waveforms) · [15.4 Export for S7-1200: SCL and field assumptions](#154-export-for-s7-1200-scl-and-field-assumptions) · [15.5 Command-line equivalents](#155-command-line-equivalents)
16. [Walkthrough: from customer requirement to PLC (small geothermal auxiliaries)](#16-walkthrough-from-customer-requirement-to-plc-small-geothermal-auxiliaries)
    - [16.1 Customer requirement → AI draft → answer the questions](#161-customer-requirement--ai-draft--answer-the-questions) · [16.2 Manual clean-up and sign-off](#162-manual-clean-up-and-sign-off) · [16.3 Create a workspace by unit and verify each unit](#163-create-a-workspace-by-unit-and-verify-each-unit) · [16.4 Which mistakes the specification catches](#164-which-mistakes-the-specification-catches) · [16.5 Rack simulation and export](#165-rack-simulation-and-export)
17. [Troubleshooting](#17-troubleshooting)
18. [Appendix: file formats and shortcuts](#18-appendix-file-formats-and-shortcuts)
    - [18.1 I/O list CSV](#181-io-list-csv) · [18.2 Scenario JSON](#182-scenario-json) · [18.3 Keyboard shortcuts](#183-keyboard-shortcuts) · [18.4 UI label glossary](#184-ui-label-glossary)

---

## 1. Installation and startup
<!-- zh:1 sha:e7523640d6 -->

### 1.1 Install with pip (recommended)
<!-- zh:1.1 sha:56bd47ca9e -->
Requires Python 3.10 or later. In the root directory of the repo:
```
pip install ".[xsd]"      # [xsd] also installs lxml, which is used for PLCopen TC6 XSD validation; if you do not need it, just use: pip install .
plc-st --version          # example: plc-st 1.0.0rc1
plc-st serve              # Web UI: open http://127.0.0.1:8765 in a browser
```
The core functions need no external packages. After installation, `plc-st <command>` and `python -m plc_st <command>` are exactly the same. The Web UI, the PLCopen XSD and the benchmark suite with 30 industrial tasks are installed with the package.
If you do not want to install it, you can also use `python -m plc_st <command>` directly in the repo.

### 1.2 Run with Docker (Web UI only, no Python needed)
<!-- zh:1.2 sha:cd959dd8f5 -->
```
docker build -t plc-st .
docker run --rm -p 127.0.0.1:8765:8765 plc-st                     # open http://127.0.0.1:8765
docker run --rm -p 127.0.0.1:8765:8765 -e OPENAI_API_KEY plc-st   # LLM key on the server side (used when the API Key field in the UI is empty)
```
- Bind `-p` to `127.0.0.1`: if an API key is set on the server, anyone who can reach this port can call the LLM with your key.
- The container includes the examples in `/opt/plc-st/examples`. To connect to Ollama on the host, add `--add-host=host.docker.internal:host-gateway`
  and enter `http://host.docker.internal:11434` as the Base URL in the UI.
- The command line also works in the container: `docker run --rm -v "$PWD:/work" --user "$(id -u):$(id -g)" plc-st plc-st check /work/main.st`.

### 1.3 Verify the installation
<!-- zh:1.3 sha:7ac8dc2058 -->
```
python tools/check_install.py --bin <venv>/bin/plc-st     # verify the installed version from outside the repo
python tools/check_install.py --url http://127.0.0.1:8765 # verify a running web service
```
By default, `serve` listens only on `127.0.0.1`. `--host 0.0.0.0` opens it to the network and prints a "no login" (無登入驗證) warning; use it only in a container or on a trusted network.

**It serves only its own pages**: requests that web pages of other sites send to the local server (the browser sends a different `Origin`), and requests that use another domain name pointing to this computer, are always answered with HTTP 403.
If you open the UI through a reverse proxy or the port-forwarding service of a development environment, allow that host name with `--allow-host` (can be repeated):
```
plc-st serve --allow-host plc.example.com
```

---

## 2. User interface overview
<!-- zh:2 sha:d8cb09a00e -->

![User interface overview: ① top bar ② status bar ③ tab navigation ④ ST code ⑤ tab content ⑥ Problems / Output (the screen shows the Generate tab after each POU of the multi-axis example in section 15 was verified)](screenshots/f1b/01_overview_annotated.png)

| # | Area | Description |
|---|---|---|
| ① | Top bar | **Vendor profile (廠牌 Profile)** drop-down (affects the checks, the dialect warnings, the overflow behavior, the platform rules sent to the LLM and how I/O addresses are interpreted), **Split view (雙頁籤)** (appears only when the window is ≥ 1600 px wide), theme (**Auto (自動)** / **Light (亮色)** / **Dark (暗色)**) |
| ② | Status bar | Four status pills: **Check (檢查)**, **Simulation (模擬)**, **Scenario (情境)** and **LLM**. Click **Check** to open the problem list at the bottom; click **Simulation**, **Scenario** or **LLM** to go to the **Simulate (模擬)**, **Test (測試)** or **Settings (設定)** tab |
| ③ | Tab navigation | **Spec (規格)** / **Generate (產生)** / **Simulate** / **Test** / **Export (匯出)** / **Documents (文件)** / **Settings**, keyboard `Alt`+`0` to `6` (start from a customer requirement = `Alt`+`0`, **Spec**). On phones this becomes a navigation bar at the bottom (see [section 12](#12-phones-tablets-and-wide-screens)) |
| ④ | **ST code (ST 程式碼)** | Editor: line numbers, syntax colors, automatic check after you type, with errors / warnings marked at the line number. Below it you can load a `.st` file, run **Static check (靜態檢查)** and use **Download .st (下載 .st)** |
| ⑤ | Tab content | The cards of the current tab (see the table below) |
| ⑥ | **Problems / Output (問題 / 輸出)** | Check result (number of errors / warnings) and the problem list; click a line to jump to that line of the program |

You can drag the splitter between ④ and ⑤ (or focus it and use ←/→; double-click to restore). The UI remembers the following in the browser: provider, model, Base URL, number of repair rounds, profile, simulation parameters,
split width, code draft, requirement text and I/O list, as well as the control spec, the multi-POU workspace, the rack configuration, the pinned waveform signals and the checkmarks of the assumption checklist. **The API Key is never stored**
(on the **UI memory (介面記憶)** card of the **Settings** tab you can uncheck **Remember code draft (記住程式碼草稿)** — the requirement text, the I/O list, the control spec and the workspace are then also cleared immediately — or press **Clear memory (清除記憶)**).

**Cards of each tab** (from top to bottom; the links lead to sections of this manual):

| Tab | Cards and main controls |
|---|---|
| **Spec** | **Customer requirement → Control spec (客戶需求 → 控制規格)**: **Requirement text (需求文字)**, **Draft spec with AI (AI 擬出規格草稿)**, load examples / **Import JSON (匯入 JSON)** / **Download spec JSON (下載規格 JSON)** · **Plan summary (規劃摘要)**: units, I/O estimate, **Suggested rack (建議機架)**, **Re-plan rack (重新規劃機架)** · **Open questions (待確認問題)**: answer them one by one, **Apply answers (帶入回答再整理)** · **Completeness (完整度)**: percentage and to-do list (click an item to jump to the field) · **Spec contents (規格內容)**: tables with **View / Edit (檢視 / 編輯)**, **Add unit (新增單元)**, merging units, **Undo (復原)**, JSON editing · **Sign-off (簽核)** · **Generate from spec (用規格產生)**: **Generate this unit (single program) (產生此單元(單一程式))**, **Create multi-POU workspace by unit (依單元建立多 POU 工作區)**, sending the scenario skeleton / I/O list / suggested rack to other tabs, **Check editor program (檢查編輯器程式)** ([6.5](#65-ai-specification-interview-start-from-a-customer-requirement)) |
| **Generate** | **Requirements (需求輸入)**: switch **Single program / Multi-POU workspace (單一程式 / 多 POU 工作區)** at the top right ([5.3](#53-multi-pou-workspace-generate-and-verify-fbs-first-then-assemble-the-main-program)); requirement text and upload, **I/O list CSV (點位表 CSV)** and **I/O preview (點位預覽)**, **I/O list → VAR declarations (點位表 → VAR 宣告)**, **Export tag table (匯出標籤表)** and **Addressing (位址定址)** ([3](#3-step-1-requirement-and-io-list), [9.3](#93-io-list--vendor-tag-tables)); POU tabs and example menu of the workspace · **LLM generation (LLM 產生)**: **Use control spec (使用控制規格)** (appears when there is a spec), **Use RAG retrieval (使用 RAG 文件檢索)**, **Verify and repair with the Test tab scenario (以「測試」頁情境驗證並修正)**, **Generate ST (產生 ST)** (in a workspace: **Generate / verify all (逐一產生 / 驗證)**), **Non-safety-rated control logic (非安全等級(Non-Safety-Rated)控制邏輯)** notice ([5](#5-step-3-generate-st)) · **Field wiring assumptions (現場電氣 / 接線假設)** checklist (appears after generation or when the program contains assumption comments, [9.4](#94-checklist-of-field-wiring-assumptions-confirm-before-export)) · **Generation timeline (產生流程)**: result of each round, **Diff / Apply (差異 / 套用)**, tokens and estimated cost ([5.2](#52-token-usage-and-cost-estimate)) |
| **Simulate** | **Virtual PLC (虛擬 PLC)**: **Run / Pause / Single scan / Reset / Power cycle (執行 / 暫停 / 單步 / 重設 / 斷電重啟)**, speed, **Scan cycle (ms) (掃描週期 ms)**, **Batch cycles (批次週期數)**, **Apply device feedback rules (套用設備回授規則)**, I/O panel ([7.1](#71-interactive-simulation)) · **Rack (S7-1200) (機架(S7-1200))**: **Rack configuration (機架組態)**, rack drawing and LEDs, **Analog input simulation (類比輸入模擬)**, cross-check, **Channel table (通道表)** ([7.5](#75-rack-view-s7-1200), [7.6](#76-analog-module-scaling-raw-values--engineering-values-wire-break-and-over-range), [section 10](#10-choosing-the-cpu-and-modules-s7-1200)) · **Waveform (波形)**: batch run (input events, **Duration (時間長度)**, **Long-run mode (長時程模式)**), signal bar (**All / Inputs / Outputs / Pinned (全部 / 輸入 / 輸出 / 釘選)**, search) ([7.2](#72-batch-run-and-waveform)–[7.4](#74-filtering-and-pinning-waveform-signals)) |
| **Test** | **Scenario test (情境測試)**: **Table (表格)** / JSON, 🛡 **Global invariants (全域不變式)**, step table and variable chips, 🔌 **Device feedback rules (設備回授規則)**, **Load scenario JSON file (載入情境 JSON 檔)**, **Run scenario (執行情境)**, results (including the long-run summary) and **CASE state coverage (CASE 狀態覆蓋率)** ([section 8](#8-step-6-scenario-tests)) |
| **Export** | 🧩 **Addresses from rack (位址依機架)** notice (when a rack is configured), field wiring assumptions checklist, 6 format cards (**Download / Preview / Dialect warnings (下載 / 預覽 / 方言警告)**), **Non-safety-rated control logic** notice ([section 9](#9-step-7-export-to-vendor-formats)) |
| **Documents** | **RAG document library (RAG 文件庫)**: Embedder, **Add to index (加入索引)**, **Load example plant SOPs (載入範例廠內 SOP)**, indexed documents · **Retrieval test (檢索測試)** and **Example queries (範例查詢)** · **Try it: generate from the example SOPs (試用:依範例 SOP 產生程式)** (appears after the example SOPs are loaded) ([section 11](#11-rag-document-library)) |
| **Settings** | **LLM settings (LLM 設定)**: Provider, Model, API Key, Base URL, **Auto-repair rounds (自動修正輪數)**, **Max output tokens (最大輸出 tokens)**, **Input price / Output price (輸入單價 / 輸出單價)** ([section 4](#4-step-2-set-up-the-llm)) · **UI memory** · **About (關於)** (version) |

### 2.1 Feature index (find the section for a feature)
<!-- zh:2.1 sha:935a63bc43 -->
For every feature of v1.0: its location in the Web UI, the corresponding command line and the detailed description (features marked E1–E17 were added in stage E of the v1.0 sprint):

| Feature | Location in the Web UI | Command line | Manual |
|---|---|---|---|
| Requirement and I/O list | **Generate (產生)** → **Requirements (需求輸入)** | `plc-st tags` | [3](#3-step-1-requirement-and-io-list) |
| LLM generation and automatic repair | **Generate** → **LLM generation (LLM 產生)**, **Generation timeline (產生流程)** | `plc-st generate` | [5](#5-step-3-generate-st) |
| Platform rules by profile (E5) | ① top bar: **Vendor profile (廠牌 Profile)** | `plc-st generate --profile` | [5.1](#51-platform-rules-by-vendor-profile) |
| Tokens and estimated cost (E5) | **Generation timeline**; **Settings (設定)** → **Input price / Output price (輸入單價 / 輸出單價)** | `plc-st generate --price` | [5.2](#52-token-usage-and-cost-estimate) |
| Multi-POU workspace (E8) | **Generate** → **Requirements**: **Multi-POU workspace (多 POU 工作區)** | `plc-st workspace`, `plc-st merge`, `plc-st test --pou` | [5.3](#53-multi-pou-workspace-generate-and-verify-fbs-first-then-assemble-the-main-program) |
| Static check and dialect warnings | ④ editor, ⑥ **Problems / Output (問題 / 輸出)** | `plc-st check --profile` | [6](#6-step-4-static-check-and-vendor-profiles) |
| Industrial safety checks `safety:` (E1) | ⑥ **Problems / Output**, **I/O preview (點位預覽)** | `plc-st check` | [6.1](#61-industrial-safety-checks-safety) |
| Enumeration types ENUM (E2) | Editor, drop-down lists in the I/O panel, export | `plc-st check`, `plc-st export` | [6.2](#62-enumeration-types-enum) |
| Function block instance arrays (E3) | I/O panel, waveform, export | `plc-st run`, `plc-st export` | [6.3](#63-function-block-instance-arrays-multiple-axes-pumps-stations) |
| Interactive simulation, batch waveform | **Simulate (模擬)** → **Virtual PLC (虛擬 PLC)**, **Waveform (波形)** | `plc-st run --at` | [7.1](#71-interactive-simulation), [7.2](#72-batch-run-and-waveform) |
| Long simulations (timer fast-forward, E6) | **Simulate** → **Waveform**: **Duration (時間長度)**, **Long-run mode (長時程模式)**; scenario tests fast-forward automatically | `plc-st test --no-fast` | [7.3](#73-long-simulations-timer-fast-forward) |
| Filtering and pinning waveform signals (E9) | **Simulate** → signal bar of the **Waveform** card | — | [7.4](#74-filtering-and-pinning-waveform-signals) |
| S7-1200 rack view (E11 H0 / H3) | **Simulate** → **Rack (S7-1200) (機架(S7-1200))** | `plc-st hw check` | [7.5](#75-rack-view-s7-1200), [10.3](#103-rack-leds-follow-the-simulation) |
| Analog module scaling (E11 H4) | Rack → **Analog input simulation (類比輸入模擬)**, **Range (量程)** in the **Channel table (通道表)** | `plc-st test --rack` | [7.6](#76-analog-module-scaling-raw-values--engineering-values-wire-break-and-over-range), [10.4](#104-analog-scaling-and-scenarios) |
| Scenario tests and per-scan invariants | **Test (測試)** → **Scenario test (情境測試)** | `plc-st test` | [8](#8-step-6-scenario-tests) |
| CASE state coverage (E4) | **Test** → **CASE state coverage (CASE 狀態覆蓋率)** | `plc-st test --require-coverage` | [8.4](#84-case-state-coverage) |
| Device feedback model (E7) | **Test** → 🔌 **Device feedback rules (設備回授規則)**; **Simulate** → **Apply device feedback rules (套用設備回授規則)** | `plc-st test`, `plc-st run --feedback` | [8.5](#85-device-feedback-model) |
| Export to 6 formats | **Export (匯出)** → format cards | `plc-st export --format` | [9.1](#91-export-cards) |
| Tag tables, addresses from rack (E11 H5) | **Generate** → **Export tag table (匯出標籤表)**; **Export** → 🧩 **Addresses from rack (位址依機架)** | `plc-st tags --format --rack` | [9.3](#93-io-list--vendor-tag-tables), [10.5](#105-export-with-rack-addresses-and-the-hardware-check-sheet) |
| Field assumption checklist (E10) | **Generate** / **Export** → **Field wiring assumptions (現場電氣 / 接線假設)** | `plc-st assumptions` | [9.4](#94-checklist-of-field-wiring-assumptions-confirm-before-export) |
| Control spec: completeness, sign-off, program matches the spec (E13) | **Spec (規格)** → **Completeness (完整度)**, **Sign-off (簽核)**; **Generate from spec (用規格產生)** → **Check editor program (檢查編輯器程式)** | `plc-st spec check`, `plc-st spec sign`, `plc-st check --spec` | [6.4](#64-control-specification-checks-spec) |
| Spec → scenario skeleton / invariants / prompt / safety responsibility in the file header (E14) | **Spec** → **Generate from spec**; **Generate** → **Use control spec (使用控制規格)** | `plc-st spec scenario`, `plc-st generate --spec`, `plc-st test --spec`, `plc-st export --spec` | [6.4](#64-control-specification-checks-spec) |
| AI specification interview: requirement text → unit breakdown / suggested rack / draft spec / open questions (E15) | **Spec** tab (Alt+0) | `plc-st spec draft`, `plc-st spec refine` | [6.5](#65-ai-specification-interview-start-from-a-customer-requirement) |
| Editing the spec in tables, merging units, creating a multi-POU workspace by unit (E16) | **Spec** → **Spec contents (規格內容)**: **Edit (編輯)**; **Generate from spec** | `plc-st spec workspace`, `plc-st spec merge-units`, `plc-st spec rename-unit`, `plc-st spec replan` | [6.5](#65-ai-specification-interview-start-from-a-customer-requirement) |
| Hardware catalog, rack configuration and address assignment (E11 H1 / H2) | **Simulate** → Rack → **Rack configuration (機架組態)** | `plc-st hw list`, `plc-st hw show`, `plc-st hw assign`, `plc-st hw sheet`, `plc-st check --rack` | [10.1](#101-choose-the-cpu-and-modules), [10.2](#102-address-assignment-and-cross-check) |
| RAG document library, example plant SOPs (E9) | **Documents (文件)** | `plc-st index --sample`, `plc-st search` | [11](#11-rag-document-library), [11.1](#111-sample-plant-sops-one-click-load) |
| Phones, tablets, split view | Navigation bar at the bottom (≤ 820 px), **Split view (雙頁籤)** in the top bar (≥ 1600 px) | — | [12](#12-phones-tablets-and-wide-screens) |
| Benchmark suite, LLM evaluation | — | `plc-st bench`, `plc-st eval --suite` | [14](#14-benchmark-tasks-and-llm-evaluation) |
| Complete example from customer requirement to PLC (E17) | **Spec** → example requirement / example spec; **Generate** → **Multi-POU workspace** → example menu | `plc-st workspace examples/geothermal/geothermal_ws.json` | [16](#16-walkthrough-from-customer-requirement-to-plc-small-geothermal-auxiliaries) |
| Large multi-axis example (E12) | **Generate** → **Multi-POU workspace** → example menu | `plc-st workspace examples/multiaxis/lift4_ws.json` | [15](#15-walkthrough-large-multi-axis-example-four-column-synchronous-lift) |

---

## 3. Step 1: Requirement and I/O list
<!-- zh:3 sha:9f3ddf95af -->

On the **Requirements (需求輸入)** card of the **Generate (產生)** tab:

1. **Requirement text (需求文字)**: type it in, or press "Choose file" to upload a `.txt` / `.md` file (this example uploads `requirement.md`).
   State the input/output names, the interlocks and safety conditions, the time values and the power-up behavior clearly. The more specific the text is, the less the LLM has to guess.
2. **I/O list CSV (點位表 CSV)**: paste it (you can copy the table directly from Excel) or upload a file (this example: `points.csv`). At the lower right, a live preview shows the direction, the address and any errors of every row, and counts the inputs/outputs.
3. If needed, press **I/O list → VAR declarations (點位表 → VAR 宣告)** to convert the I/O list directly into declarations in the editor, or select a vendor at **Export tag table (匯出標籤表)** and download the tag table (see [9.3](#93-io-list--vendor-tag-tables)).

The switch **Single program / Multi-POU workspace (單一程式 / 多 POU 工作區)** is at the top right of the card. Use **Single program** for ordinary programs (the example in this chapter). For large equipment with several axes or pumps, you can switch to **Multi-POU workspace**:
first generate and verify the function blocks one by one, then assemble the main program (see [5.3](#53-multi-pou-workspace-generate-and-verify-fbs-first-then-assemble-the-main-program), [section 15](#15-walkthrough-large-multi-axis-example-four-column-synchronous-lift)).

![Requirement and I/O list](screenshots/D2/01_requirement_tags.png)

I/O list format (the first row is the header; the separator can be a comma, a TAB or a semicolon and is detected from the header):
```
name,type,direction,init,comment,address
fwd_btn,BOOL,IN,,Forward button,
fwd,BOOL,OUT,,Forward contactor,%QX0.0
```
- `direction`: `IN` / `OUT` / `INOUT` / `VAR` / `CONST` / `RETAIN`; `address` (optional): an IEC direct address such as `%IX0.0`, `%QW2`.
- Wiring polarity (optional, E13): `contact` (`NO` / `NC`), `active` (what TRUE means, for example "not pressed"), `fail_state` (the value read on a wire break),
  `safety` (`none` / `backup` / `hardwired`). If these columns are filled in, the comments in the VAR declarations and in the vendor tag tables include `[NC; TRUE=未按下; 斷線=FALSE; 安全=hardwired]`
  (NC; TRUE = not pressed; wire break = FALSE; safety = hardwired), and the polarity can be checked with the control spec (see [6.4](#64-control-specification-checks-spec)). Older I/O lists without these columns still work.
- The description column (說明) of the **I/O preview (點位預覽)** also shows the wiring polarity. If you already have a control spec, **I/O list → Generate tab (點位表 → 產生頁)** on the **Spec (規格)** tab fills in the list for you (see [6.5](#65-ai-specification-interview-start-from-a-customer-requirement)).
- File encoding: UTF-8, UTF-16 with BOM and **Big5** can be read (Excel on Traditional Chinese Windows saves "CSV (Comma delimited)" files as Big5). If a file is not a text file, the tool says so and does not show garbled characters.
- A name that is an ST reserved word (for example `IF`) → error. A type that is not a standard IEC type (for example `INTT`) → note (it may be a typo, or a TYPE defined in your program).
- If a comment contains a comma, enclose it in double quotes, for example `stop,BOOL,IN,,"stop button (NC, red)"`. Without the quotes, the **I/O preview** shows "✘ 1 error" (✘ 1 處錯誤),
  tells you which column has the extra comma, and gives the whole row with the quotes added, ready to copy.
- **If the I/O list contains errors, Generate ST (產生 ST) does not call the LLM**: the **Generate** tab lists every error (line number + reason), selects the faulty line in the I/O list and scrolls the preview to the faulty row.
  Correct it and press the button again. The command line `generate --tags` also checks first; if there are errors it ends with exit 1 and does not call the LLM.

---

## 4. Step 2: Set up the LLM
<!-- zh:4 sha:187c73c219 -->

On the **Settings (設定)** tab, select the Provider and the Model and enter the API Key:

![LLM settings](screenshots/D2/02_llm_settings.png)

| Provider | Key (if empty in the UI, the server environment variable is used) | Default Model (when the Model field is empty) | Notes |
|---|---|---|---|
| `openai` | `OPENAI_API_KEY` | `gpt-4o` | You can enter `gpt-5.4-mini` and others (`gpt-5-mini` was withdrawn in 2026-12, HTTP 404); the Base URL can point to a service that is compatible with the OpenAI API |
| `claude` | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5` | |
| `gemini` | `GEMINI_API_KEY` | `gemini-2.5-flash` | The previous default `gemini-2.0-flash` has been withdrawn by Google (HTTP 404); since 1.0 the default is 2.5 |
| `ollama` | not needed | `llama3.1` | Local model; the default Base URL is `http://localhost:11434` |
| `mock` | not needed | `demo` | **Offline demo (離線示範)**, not a real LLM: creates a simple seal-in program from the I/O list; one declaration is deliberately missing in the first draft to demonstrate the repair process |

- The API Key is sent only to the local server that you started yourself and is not stored in the browser. Error messages do not reveal the key either. When you switch the Provider, the key, the Model and the Base URL change to the values that you entered for that provider (empty if you have not entered any),
  so the key of one provider is never sent to another one. When you switch back, they are restored (they are kept only in this page; after a reload you have to enter the key again). The same applies to the Embedder and the Embedding API Key on the **Documents (文件)** tab.
- **Custom Base URL**: it must start with `http://` or `https://`, and you must enter the key of that service in the "API Key" field (for a local service that needs no key, enter any text).
  The key from the server environment variable is sent only to the official URL — otherwise anyone who can reach the server could enter their own URL and obtain the key.
- **Auto-repair rounds (自動修正輪數)** (default 3): the maximum number of times that errors are sent back to the LLM for correction when the check or the scenario fails; 0 means that only the first draft is generated.
- **Max output tokens (最大輸出 tokens)** (empty = default): the output limit for a single LLM response. The default for Claude is 32000 (before v1.0.0rc1 it was fixed at 4096, later 8192 and 16384; `claude-haiku-5-5` thinks before it answers and the thinking tokens count towards the limit, so programs with several state machines were still truncated at 16384; 32000 since 2026-12-27). This is only a limit, unused tokens are not billed;
  OpenAI / Gemini / Ollama use the server-side setting by default. If a response is truncated because it reached the limit, the **Generate (產生)** tab says so directly (example: `stop_reason=max_tokens … max_tokens=32000`)
  and offers the button **Raise max output tokens (調高「最大輸出 tokens」)**; for larger programs you can raise the limit further (for example 64000). For OpenAI reasoning models (gpt-5 series), the limit includes the reasoning tokens.
- **Input price / Output price (輸入單價 / 輸出單價)** (USD per million tokens, optional): if they are filled in, the **Generation timeline (產生流程)** estimates the cost of each round and the total cost (see [5.2](#52-token-usage-and-cost-estimate)).
  **The tool has no built-in prices**; enter them yourself from the official price list of the provider. The prices are remembered in this browser, and the timeline is recalculated immediately when you change them.
- **About (關於)** at the bottom of the tab shows the version. Include it when you report a problem.

---

## 5. Step 3: Generate ST
<!-- zh:5 sha:a4b6c377d7 -->

Go back to the **Generate (產生)** tab and press **Generate ST (產生 ST)** on the **LLM generation (LLM 產生)** card.

- **Use control spec (使用控制規格)** (appears when the **Spec (規格)** tab contains a spec, E16): when checked, the prompt includes the setpoints, wiring polarity, interlocks and safety responsibility. In every round, in addition to the static check, the tool verifies that the program matches the spec
  and that the interlocks hold in every scan cycle; the polarity and the sign-off status of the spec are added to the file header of the program. The unit, completeness, sign-off status and spec hash are shown next to the checkbox. If the spec contains errors, the LLM is not called (see [6.5](#65-ai-specification-interview-start-from-a-customer-requirement)).
- **I/O list** (when no control spec is used): every round checks that the program declares the points exactly as in the I/O list. Missing points, changed names and different types / addresses / constant values are errors, and the LLM is told to correct them;
  an address that the program adds although the I/O list has none is a warning: check it against the wiring.
- **Use RAG retrieval (使用 RAG 文件檢索)**: when checked, relevant passages from the index built on the **Documents (文件)** tab are added to the prompt (see [section 11](#11-rag-document-library)).
- **Verify and repair with the Test tab scenario (以「測試」頁情境驗證並修正)** (checked by default): after the static check has passed, the current scenario of the **Test (測試)** tab is also run on the virtual PLC, and steps that do not match are sent back to the LLM for repair as well.
  The first time you generate a program, the **Test** tab usually still contains the built-in motor example scenario. If the variables that the scenario sets or compares directly (not counting FB members such as `t.Q`) are **neither in the I/O list nor mentioned in the requirement text**,
  the system automatically skips the scenario verification and says so next to the button (example: "Scenario verification skipped: the scenario variables start, motor are neither in the I/O list nor in the requirement text" (已略過情境驗證:情境變數 start, motor 不在點位表也不在需求文字)),
  so that repair rounds are not wasted on an unrelated scenario. If you want to verify with a scenario, first load the scenario of this program on the **Test** tab (see [8.3](#83-verifying-generated-code-with-a-scenario)).
  If the scenario JSON itself is faulty (missing bracket, syntax error in an invariant…), the tool says so directly and does not call the LLM.

The generation is streamed to the **Generation timeline (產生流程)**: after each round, the editor, the error markers and the status bar are updated. While it is running you can press **■ Stop (■ 停止)** (completed rounds are kept; the call in progress is still completed and billed by the provider, but nothing more is sent after it).

![Generation timeline](screenshots/D2/03_generate_timeline.png)

How to read the timeline:
- Each row is one round (**First draft (初稿)**, **Repair round 1 (第 1 輪修正)**…). It shows ✔ passed or ✘ the number of errors, the elapsed time, the number of lines, and the errors of that round.
- **Diff (差異)** shows which lines this round changed compared with the previous round (green = added); **Apply (套用)** puts the code of that round back into the editor.
- The final code is placed in the editor on the left automatically. If the editor contained a program that you wrote or changed yourself, the header of the timeline shows **Restore previous program (還原原本的程式)**; press it to get your program back (it is also offered after a workspace merge).
- **↻ Retried automatically (↻ 自動重試)** and the number of times: if the service is busy (HTTP 429 or 5xx), the tool sends the request again by itself, up to 3 times, after 2, 4 and 8 seconds. If the service asks for a longer wait, the tool waits that long (if it is more than 60 seconds, it does not wait but tells you so).
  While it waits, the row shows "Service busy (HTTP 429), automatic retry in about 2 seconds (1/3)" (服務忙碌(HTTP 429),約 2 秒後自動重試(1/3)); if you press **■ Stop (■ 停止)** now, nothing more is sent.
  A timeout is not retried (that call may already have been billed). Errors that a retry cannot fix, such as a used-up quota or a wrong key, are shown immediately. The command line, the workspace, the spec interview and embeddings work the same way.
  You can change the number of retries with the environment variable `PLC_ST_LLM_RETRIES` (0–10, `0` = no retries).

> **About the screenshots**: to make the screens reproducible, the LLM replies in the screenshots of sections 5 and 8.3 come from the local fixed-reply endpoint in `tests/ui_d2.js`
> (the Model is shown as `demo-fixed-reply`; the content is the reference solution from the benchmark suite, and the declaration `coast : TOF` is deliberately missing in the first draft). The output of a real model is different every time;
> for real results see [14.2](#142-llm-evaluation) (models of three providers, 44 tasks), [14.3](#143-example-generated-by-a-real-model-bm-02--gpt-5-mini) and `docs/eval_report_20261227_claude.md`.

**Always read the program after generation**: make sure that safety conditions such as interlocks, stop priority and the power-up state are really written in the program, and that it has not just "passed this particular test".

**Field assumptions**: the system prompt requires the LLM to list, in the file header of the program and in the fixed format `(* ASSUMPTIONS: - … *)`, the wiring conditions that the program depends on
(stop button NO / NC, emergency stop circuit, sensor polarity, dead time when reversing a motor…). When the generation is finished, the card **⚠️ Confirm field wiring assumptions (⚠️ 現場電氣 / 接線假設確認)** appears below the **LLM generation** card.
Confirm each item on site, then check it off (see [9.4](#94-checklist-of-field-wiring-assumptions-confirm-before-export)).

### 5.1 Platform rules by vendor profile
<!-- zh:5.1 sha:6a0842e882 -->

During generation, the **Vendor profile (廠牌 Profile)** selected at the top right of the page determines which additional "platform rules" are included in the system prompt for the LLM (since 1.0; before that, the prompt contained only the line `Target vendor: rockwell`,
and tests showed that the LLM still wrote `R_TRIG` and `T#5s` out of IEC habit, so that a large number of dialect warnings appeared only at the check). The rules are generated automatically from the same dialect knowledge that the checker and the exporter use.
They all describe constructs that "do not exist on the target platform, abort the export or cause dialect warnings". The program is still IEC 61131-3 ST that is simulated on the virtual PLC, so the LLM is **not** asked to write
vendor-specific instructions (for example, Rockwell's `TONR` cannot be simulated here).

| Profile | Main rules (excerpt) |
|---|---|
| All profiles | Every statement needs a semicolon, including `END_IF;` and `END_CASE;` (a missing one is the most common dialect warning in existing real LLM output); do not use keywords or standard names such as `STEP`, `R_EDGE`, `EN`, `PID` as variable names |
| `siemens-s7-1200` | Do not declare `LINT`/`ULINT`/`LWORD`/`LTIME`/`DT`; write IEC ST, not a TIA SCL source file (no `#`, no `"DB".member`, no `REGION`); a PROGRAM is exported as `FB "P_FB"` + instance DB + OB, so do not use VAR_IN_OUT in the PROGRAM and do not name other POUs `P_FB`/`P_DB`; write timers as IEC `TON` (the export changes it to `TON_TIME`); use direct addresses only in the PROGRAM; do not use VAR_GLOBAL; reserved words `DB`, `FB`, `OB`, `REGION`… |
| `siemens-s7-1500` | Same as above, but without restrictions on types |
| `rockwell` | Use only BOOL/SINT/INT/DINT/LINT/REAL/LREAL/STRING; write all times as DINT milliseconds (`PT := FillTime_ms`, not `T#`); write edge detection as a manual one-shot and seal-in as a Boolean expression (do not use `R_TRIG`/`RS`); do not use `TP`, do not declare timer arrays; arrays start at 0; no VAR_TEMP / VAR_GLOBAL / user-defined FUNCTION; no initial values for STRING / STRUCT fields |
| `mitsubishi` | Do not declare 64-bit types or date/time types; label names must not look like MELSEC devices (`T1`, `C5`, `M100`, `Y1F`…; use names such as `tDelay`, `cntParts`); write everything in one PROGRAM (the export does not support user-defined FUNCTION_BLOCKs) |
| `omron` | Use `TIME` (it is already 64-bit), not `LTIME`; write everything in one PROGRAM; enumeration member names must be unique |
| `codesys` / `strict` / `saturate` | Reserved words (`THIS`, `POINTER`…) / integer overflow faults the controller / overflow saturates |
| `iec` | Only the two rules of "All profiles" |

The badge "**rockwell platform rules: 9**" (rockwell 平台規則 9 條) in the timeline header shows how many rules this prompt contained; hover over it to read the full text. Repair rounds use the same system prompt.
The rules only reduce the probability of mistakes; **after generation, the dialect warnings of the checker are still what counts**. To compare results with and without the rules, see `eval --profile` in [14.2](#142-llm-evaluation).

### 5.2 Token usage and cost estimate
<!-- zh:5.2 sha:516cfb7f8e -->

At the right of each round you see its "input / output tokens" (輸入 / 輸出 tokens); the header shows the total. If prices are entered on the **Settings (設定)** tab, the estimated cost is added:

![Timeline with tokens and estimated cost](screenshots/e5/03_timeline_cost.png)

- The token counts are **the values reported by the provider** (Claude `usage`, OpenAI `usage`, Gemini `usageMetadata` (including the thinking tokens of the 2.5 series), Ollama `eval_count`), not estimates.
  If a service does not report them (some OpenAI-compatible services), the timeline shows **Tokens not reported (tokens 未回報)**, not 0. `mock` does not use an API and shows no tokens.
- Estimated cost = input tokens × input price + output tokens × output price (prices in USD per million tokens). A repair round sends the code of the previous round together with the errors,
  so **a repair round usually has more input tokens than the first draft**. A program that passes at the first attempt saves most of the cost (user test: after RAG raised the first-attempt success rate, the estimated cost fell by about 60 %).
- If a response is truncated or the API fails, the calls that were already sent (including the failed one) are still billed; the timeline header lists them as usual.
- Command line: at the end, `plc-st generate ... --price 3,15` prints `info: tokens 輸入 3,000 / 輸出 300(2 次呼叫) · 估算 $0.0135` (tokens input 3,000 / output 300 (2 calls) · estimated $0.0135; see [section 13](#13-complete-command-line-workflow)).

---

### 5.3 Multi-POU workspace (generate and verify FBs first, then assemble the main program)
<!-- zh:5.3 sha:e2434a38fa -->
If you ask the LLM to write the whole program for large equipment (several axes, pumps or stations) in one go, you get many errors and slow repairs, and it is hard to tell which part is wrong.
The **Multi-POU workspace (多 POU 工作區)** splits the program into several POUs (FUNCTION_BLOCK / FUNCTION / TYPE / PROGRAM), which are **generated and verified one by one, in order**:

1. Each FB is generated on its own → static check → (optional) **FB unit scenario**; errors are sent back to the LLM for repair (the same repair rounds as in section 5);
2. When later POUs are generated, the prompt contains only the **interfaces of the verified POUs** (header + VAR_INPUT / VAR_OUTPUT / VAR_IN_OUT, without the internal variables and the body).
   The LLM only has to declare instances and call them. If the LLM rewrites a verified FB anyway, **the verified version is kept** and the result lists a warning;
3. Finally the PROGRAM is assembled (and verified with the integration scenario), and everything is merged into one source file — check, simulation, scenario test and export then work exactly as for a single file.

If any POU still has errors after all repair rounds are used up, the process **stops** and the later POUs are not generated (so that the main program is not assembled on top of a broken FB).

> For the generation of a single program (section 5), the system prompt has also been changed to "one PROGRAM; repeated logic may be defined as a FUNCTION_BLOCK in front of it".
> A source with the PROGRAM first and the FBs after it can also be checked and simulated; the export automatically reorders the POUs by dependency (platforms such as TIA require a called block to be defined first).

#### Using the Web UI (E8b)
1. On the **Requirements (需求輸入)** card of the **Generate (產生)** tab, switch to **Multi-POU workspace** at the top right (switching back to **Single program (單一程式)** restores the original requirement field). When you switch for the first time, the workspace contains only one
   `PROGRAM Main` (with the original requirement text). To load the three POUs of `examples/workspace/` directly, select **Tank transfer station (儲槽轉送站)** (default) in the example menu below the workspace and press **Load example (載入範例)**
   (TYPE `E_Tank`, motorized valve `FB_Valve` + unit scenario with 8 steps, main program `Main` + integration scenario with 6 steps; the profile changes to `siemens-s7-1200`).
   **Four-column synchronized lift (multi-axis · rack) (四柱同步升降平台(多軸 · 機架))** loads the large multi-axis example of [section 15](#15-walkthrough-large-multi-axis-example-four-column-synchronous-lift) instead (including its I/O list and S7-1200 rack).

   ![Workspace tabs (example loaded)](screenshots/e8b/01_ws_example.png)

2. **POU tab bar**: each tab shows the kind (`TYPE` / `FB` / `FC` / `PRG`), the name and the status (`○` **Not verified (未驗證)**, `⟳` **In progress (進行中)**, `✔` **Verified (已驗證)**, `✘` **Verification failed (驗證未通過)**).
   Select a kind at the right and press **Add POU (新增 POU)** (a TYPE is placed first, an FB / FUNCTION is placed before the PROGRAM). Inside a tab you can change the kind and the name (it must be an identifier, must be unique, and must not be a reserved word or the name of a standard type / function block, for example `IF`, `TON`),
   change the order with `↑` / `↓`, and delete the POU. **The tab order is the generation order**: a POU that is called must come before its caller, and **there can be only one PROGRAM, which is always last**.
3. Contents of each tab:
   | Field | Description |
   |---|---|
   | Source | **Generate with LLM (由 LLM 依需求產生)** (fill in the "Requirement") or **Use existing code (verify only) (使用既有程式碼(只驗證))** (paste an FB that you have already used in the field, or a handwritten TYPE; the LLM is not called). If you edit code generated by the LLM, the source automatically changes to **Use existing code (verify only)**, so that the next generation does not overwrite it |
   | Requirement | Describe only this POU; **state the names and types of the inputs / outputs clearly**, otherwise the unit scenario will not match |
   | Code | Only this POU; the result of every LLM round is shown here live (the editor on the left is not changed). For a TYPE, enter the name of any one of the types in the block as the name |
   | **Unit scenario / Integration scenario (單元情境 / 整合情境)** | Optional; same format as the scenario JSON of the **Test (測試)** tab. For an FB / FUNCTION it is a **unit scenario** (set / expect use the parameter names directly; the chips below list the parameters, click one to insert its name). For the PROGRAM it is an **integration scenario** (runs on the main program + the verified POUs before it, and may contain device feedback rules). You can first edit the scenario in the table on the **Test** tab and then press **Copy from Test tab (從「測試」頁複製)** |
4. Press **Generate / verify all (逐一產生 / 驗證)** on the **LLM generation (LLM 產生)** card. Every POU that is not yet verified is processed in tab order: requirement → LLM generation (including repair rounds; steps that do not match the scenario are also sent back for repair);
   existing code → check + scenario only. **If a POU fails, the process stops at its tab** and lists the problems (click a problem with a line number to select that line in the POU code); later POUs are not processed. If a POU uses one that comes after it, the message tells you directly to change the order.
   You can also press just **Generate this POU / Verify this POU (產生此 POU / 驗證此 POU)** inside a tab (the POUs before it must already be verified). During generation you can press **Stop (停止)**; verified POUs are kept.

   ![FB unit scenario does not match: the process stops at the FB tab](screenshots/e8b/03_ws_fail.png)

5. The header of the **Generation timeline (產生流程)** shows the current POU (example `POU 2/3 · FUNCTION_BLOCK FB_Valve`) and the tokens of each round. Click a tab to see the timeline of that POU.
   **Diff (差異)** compares repair rounds; **Apply (套用)** puts the code of a round back into **that POU tab** (its source changes to existing code, and it must be verified again).

   ![The LLM generates one POU at a time: the unit scenario fails on the first draft of the FB → passed after 1 repair round](screenshots/e8b/04_ws_llm_timeline.png)

6. When all POUs have passed, they are **merged automatically** (TYPE → FB / FUNCTION → PROGRAM) into the editor on the left, and the integration scenario of the PROGRAM is put on the **Test** tab.
   The merge preview lists the check result and the start line of each POU in the merged source (click it to jump to that line in the editor). Then continue with **check / simulation / test / export** as usual.
   If you change a tab afterwards, press **Merge → editor (合併 → 編輯器)** to merge again (the preview shows "The workspace has changed since the merge" (工作區在合併後已變更)).

   ![Merged into the editor](screenshots/e8b/02_ws_done.png)

- **Verify again after a change**: if you change a POU (name, kind, requirement, code, scenario, order) or **regenerate** a verified POU (**Generate this POU** replaces the code),
  that POU and **all POUs after it** return to **Not verified** (later POUs are based on the verified versions of the earlier ones; the same applies if the regeneration fails halfway or you press **Stop**).
  If you change the **Vendor profile (廠牌 Profile)**, all POUs return to **Not verified**; if the main program is generated by the LLM, it must also be regenerated after you change the I/O list. **Generate / verify all** then **reruns everything from the first POU that is not verified** (the verified POUs before it are skipped, so they cause no further LLM cost).
- **Stop** aborts the current LLM call or verification, **does not merge automatically**, and leaves the editor as it is. **Apply** in the timeline of a workspace POU puts the code back only into that POU
  (if the POU has been deleted or you have switched back to **Single program**, you only get a notice; the editor is not overwritten).
- The I/O list is given only to the PROGRAM (the I/O of an FB always goes through its parameters). The workspace (mode, tabs, requirements, code, scenarios and verification status) is remembered in this browser
  and restored after a page reload. If you uncheck **Remember code draft (記住程式碼草稿)** on the **Settings (設定)** tab, the stored workspace contents are **cleared immediately** (only the mode is kept) and are not restored later either.
  (We still recommend that you do not work on confidential programs on a shared computer: other browser tabs or browser profiles saved before you turned this setting off are not affected.)

#### Workspace JSON and command line

**Workspace JSON** (example `examples/workspace/tank_ws.json`: tank transfer station, TYPE + motorized valve FB + main program):
```json
{"profile": "siemens-s7-1200",
 "max_rounds": 3,
 "pous": [
  {"kind": "type", "name": "E_Tank", "file": "types.st"},
  {"kind": "fb", "name": "FB_Valve", "file": "fb_valve.st", "scenario": "fb_valve.unit.json"},
  {"kind": "program", "name": "Main", "file": "main.st", "scenario": "main.scenario.json"}
 ]}
```
| Field | Description |
|---|---|
| `kind` | `fb` (FUNCTION_BLOCK), `function`, `program`, `type`; **at most one PROGRAM, and it must be last** |
| `name` | POU name (can be omitted for the PROGRAM, default `Main`) |
| `file` / `code` | Existing code: it is only verified, the LLM is not called (an FB already used in the field, a handwritten TYPE) |
| `requirement` | The requirement from which the LLM generates the POU (`@filename` reads a file); **we recommend stating the names and types of the FB's inputs / outputs clearly**, otherwise the unit scenario will not match |
| `scenario` | Scenario file (or the JSON object itself); for an FB / FUNCTION it is a **unit scenario**, for the PROGRAM an integration scenario |
| `tags` (top level) | I/O list CSV, given only to the PROGRAM (an FB does not use `AT %I/%Q` addresses directly; all inputs and outputs go through parameters, otherwise it could not be reused) |

Paths are relative to the JSON file. Replace `file` with `requirement` to have the LLM generate the POU (see `examples/workspace/tank_llm.json`).

**FB unit scenario**: the scenario uses the parameter names of the FB directly in set / expect. The tool automatically creates a test harness `PROGRAM Test_<FB>` (the inputs / outputs of the FB become
inputs / outputs of the program with the same names, and the FB is called once per scan cycle; the return value of a FUNCTION is in the output `result`). The line numbers of the FB source do not change:
```json
{"scan_ms": 100,
 "steps": [
  {"name": "Valve fully closed, standby", "set": {"fbClosed": true}, "ms": 200, "expect": {"isClosed": true, "qOpen": false}},
  {"name": "Valve stuck halfway while closing → 5 s timeout alarm", "set": {"cmdOpen": false, "fbOpened": false}, "ms": 5100,
   "expect": {"alarm": true, "qOpen": false}}
 ]}
```

**Command line**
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
- LLM generation: `plc-st workspace examples/workspace/tank_llm.json --provider claude --model claude-sonnet-5-5 -o tank.st`
  (`--max-rounds`, `--index` (each POU searches the RAG index with its own requirement), `--price`, `--json`, `--out-dir <folder>` (also saves each POU as `<name>.st`))
- Test a single FB: `plc-st test examples/workspace/fb_valve.st examples/workspace/fb_valve.unit.json --pou FB_Valve`
- Merge several POU files (reordered by dependency, PROGRAM last, then checked): `plc-st merge main.st fb_valve.st types.st -o all.st`

**Web API** (used by the UI; you can also call it yourself): `/api/generate` (including `/stream`) with `pou_kind` / `pou_name` / `verified` (generates only one POU;
verified POUs are included in the prompt only as interfaces), `/api/workspace/verify` (a single POU with existing code: check + unit / integration scenario, returns the FB interface),
`/api/workspace/merge` (merge + check + start line of each POU), `/api/workspace/generate` (the whole workspace, not streamed),
`GET /api/workspace/examples` (list of examples) and `GET /api/workspace/example/<id>` (`tank` = tank transfer station, `lift4` = four-column synchronized lift, `geothermal` = small geothermal auxiliaries;
without an id: `tank`; used by **Load example** in the UI; the examples are installed with the package), and `/api/test` with `pou` (FB unit scenario). The scenario summary of `/api/workspace/verify` contains
the simulated time `t_ms`, the fast-forward statistics `fast_forward` and the device feedback `feedback` (`{rules, fires}`).

## 6. Step 4: Static check and vendor profiles
<!-- zh:6 sha:dcab3a29bf -->

The editor checks the program automatically after you type; you can also press **Static check (靜態檢查)** or `Ctrl`+`Shift`+`Enter`. The result appears in the status bar (example: "✔ Check 0 errors / 2 warnings" (✔ 檢查 0 錯 / 2 警告)) and in **Problems / Output (問題 / 輸出)** at the bottom; click a line to jump to it.

The check covers syntax, undeclared variables, type mismatches (assignments, initial values in declarations, FB / FUNCTION arguments, comparisons and operations; mixing BOOL and a number as in `start AND level` also counts, a comparison is missing), writing to a `VAR_INPUT`, a constant or an FB output,
FB call parameters, array indexes out of range (constants) and array bounds, integer initial values out of range, the size/overlap of direct addresses, and, depending on the profile, type restrictions and **dialect warnings**.
Constructs that may lose data but are accepted by most vendors give only a **warning**: assigning a larger integer to a smaller type (`INT := DINT`; use `DINT_TO_INT` instead), constants that do not fit, changing the loop variable inside a `FOR` loop,
and comparing a `TIME` directly with a number (`t.ET > 500`; write `T#500ms`). With the `rockwell` profile, `PT := milliseconds_variable` (a DINT) and comparing a time with a number are normal notation and are not reported.
**The PROGRAM header and END_PROGRAM must come in pairs**: `END_PROGRAM` without `PROGRAM <name>` (or the other way round) → syntax error; during generation it is sent back to the LLM to be completed (in the user test of 2026-12-19, `gpt-5.4-mini` left out the header in 6 tasks; before this rule existed, the check passed and only the export failed). A fragment that contains only VAR + statements can still be simulated but cannot be exported; in LLM generation it also counts as an error.
**Overlapping output addresses**: the program writes to two `%Q` variables whose addresses overlap (example: `Q_Pump2 AT %QX0.1` and `Q_State AT %QW0`; writing `Q_State := 90` changes
the physical output of Q_Pump2 to TRUE) → **error**, which is sent back to the LLM for repair during generation. Put internal values such as status words in `%M` or in ordinary variables. Only reading back a complete output byte,
or sharing `%M` on purpose (two variables with overlapping `%M` addresses; the I/O panel in [7.1](#71-interactive-simulation) marks them as shared), is not affected. For overlapping input addresses see [6.1](#61-industrial-safety-checks-safety).
**The message says how to fix the problem**: when a function is not found, it gives the reason and the replacement. Examples: `INT_TO_INT(raw)` → "raw is already INT … write raw instead"; `INT_TO_FLOAT(a)` → `INT_TO_REAL(a)`;
a timer called like a function, `ok := t1(IN := x)` → "call it as its own statement … read its output, e.g. t1.Q". During generation the same text is sent back to the LLM.

![Error messages that say how to fix the problem](screenshots/qa23/02_messages.png)

![Dialect warnings with the Rockwell profile](screenshots/D2/04_check_profile.png)

In the picture above, the **Vendor profile (廠牌 Profile)** in the top bar is set to `rockwell`: the same program now gives 2 dialect warnings (Logix has no IEC `TOF` function block; use an `FBD_TIMER` tag + the `TOFR` instruction instead;
Logix has no `T#` time literals). If you switch back to `siemens-s7-1200`, there are 0 errors and 0 warnings.

| Profile | Use |
|---|---|
| `iec` | Generic IEC 61131-3 (default) |
| `codesys` | CODESYS V3 / TwinCAT |
| `siemens-s7-1200`, `siemens-s7-1500` | TIA Portal SCL (S7-1200 has no 64-bit integers and no LTIME/DT) |
| `rockwell` | Studio 5000 Logix (signed integers only, no TIME/date types) |
| `mitsubishi` | GX Works3 / MELSEC iQ-F |
| `omron` | Sysmac Studio NJ/NX |

Complete list with the overflow behavior of each profile: `plc-st profiles`.

**Portability warnings (they appear with every profile)**: for example `END_IF without ';'`. IEC 61131-3 requires every statement (including IF/CASE/FOR/WHILE/REPEAT) to end with `;`.
CODESYS and this tool accept a missing semicolon, but **compilation fails in matiec/OpenPLC**. LLMs often leave out this semicolon (see [14.3](#143-example-generated-by-a-real-model-bm-02--gpt-5-mini)); when you see the warning, write `END_IF;`.
Other warnings of this kind: a variable name is an IEC keyword (`step`, `r_edge`) or has the same name as an FB in the OpenPLC standard library (`integral`, `pid`), and so on.

**Supported notation (consistent with IEC / matiec)**: FBs accept positional arguments `t(TRUE, T#2s)` and initial input values in the declaration `t : TON := (PT := T#2s);`. Standard functions accept named arguments in any order
(`LIMIT(IN := x, MN := 0, MX := 10)`; a wrong name gives an error). A whole `STRUCT` can be an argument of an FB / FUNCTION (the types must be the same). Loops can use `EXIT` and `CONTINUE`, and `&` is the same as `AND`.
A whole `ARRAY OF STRUCT` is not yet supported as an argument; pass single elements, or pass an array of an elementary type with `VAR_IN_OUT`.

### 6.1 Industrial safety checks (safety:)
<!-- zh:6.1 sha:8e558f85eb -->

In a user test with real multi-axis equipment, one program had "static check 0 errors / 0 warnings, scenario 10/10 passed", but the engineer who reviewed it line by line still decided that it **must not run on the machine**.
The checker reports the following six patterns. The messages start with `safety:` (checked with every profile):

| Rule | Severity | Example | Why it is dangerous / how to fix it |
|---|---|---|---|
| Condition in a CASE branch that is always false/always true | **error** (sent back to the LLM for repair) | `IF st = 110 THEN …` inside the branch `CASE st OF 40:` | In branch 40, `st` is always 40, so the condition is never true. The original intention "when starting from 110, release the mechanical lock first" is never executed, and on the real machine the mechanism would crash and be damaged. Move the test before the CASE or into branch 110, or use another variable to remember the previous state. The same applies to `st <> 110`, which is always true, and to an ELSE branch that compares with the labels of other branches. A comparison after `st` has been rewritten inside the branch (including by `=>` outputs and VAR_IN_OUT) is not reported |
| Timer / edge detection / counter called only inside a branch | warning | `CASE st OF 40: tMove(IN := TRUE, PT := T#5s);` | After the state is left, `tMove` is no longer called, IN is not reset to FALSE, and ET keeps its old value; the next time state 40 is entered, the timer may **expire immediately**. Instead, call `tMove(IN := st = 40, PT := T#5s);` outside the branch in every scan cycle, or call `tMove(IN := FALSE);` when the state changes. R_TRIG/F_TRIG would miss an edge or report it late; the same applies to instances of user-defined FBs that contain timers |
| Default value on the dangerous side | warning | `VAR_INPUT I_EStop : BOOL := TRUE;` | A BOOL input whose name means "safe/healthy/permitted" (EStop, Safety, Permit, Ok, Clamped, Locked, Interlock…) has the default TRUE: on a wire break or without wiring it is treated as "healthy". Change the default to FALSE (wire break = safe). Names such as `EStopPressed` and `SafetyFault`, where TRUE means a fault, are not reported |
| Internal BOOL that is read but never written | warning (one extra repair round during generation) | `VAR reset_pb : BOOL; END_VAR` and then only `rt_reset(CLK := reset_pb);` | Nothing writes the variable, so it is always FALSE, and the logic that waits for it (for example an alarm reset) never acts. Usually a push button or sensor was declared as an internal variable: move it to `VAR_INPUT` or give it a `%I` / `%M` address. Variables with the initial value TRUE, constants, global variables and variables with an address (an HMI can write them) are not reported |
| IF / ELSIF branch that never runs | warning (one extra repair round during generation) | `fault := NOT ok; IF fault THEN alarm := TRUE; ELSIF reset AND NOT ok THEN alarm := FALSE; END_IF;` | When `fault` is FALSE, `ok` is always TRUE, so the reset branch is never entered and the alarm cannot be reset. The message says which condition blocks the branch and which action is lost. The usual cause is wrong polarity (NOT) or wrong order (`level > 50` before `level > 80`). Only branches that **lose a function** are reported; a protection that is written twice, or an interlock self-check such as `IF Q_Fwd AND Q_Rev`, is not reported |
| Overlapping input addresses | warning (one extra repair round during generation) | `level AT %ID0 : REAL;` and `start_pb AT %IX0.0 : BOOL;` | `%ID0` is bytes 0–3, and the push button is one bit of them: when the button is pressed, the level value changes as well. The logic looks correct, and the scenario only shows "unexpected output". The message gives the overlapping addresses, the bytes in use and an address that the program does not use (the real address still depends on the wiring). Two inputs at the same address are reported as well; for `%M`, only a REAL / TIME that overlaps with a bit or a narrower number is reported. Reading a group of bits as `BYTE` / `WORD`, or splitting a REAL into `WORD` (communication registers), is done on purpose and is not reported |

![Industrial safety checks](screenshots/e1/01_safety_lint.png)

The **I/O preview (點位預覽)** also shows a ⚠ safety note (安全提醒) for rows with "direction IN, BOOL, initial value TRUE, name looks like a safety signal" (this does not block the generation).
During generation, errors are sent back to the LLM for repair. The last three warnings are sent back together with them; if only warnings are left, there is **one extra round only**; the timeline shows "⚠ n safety warnings, sent back to the LLM for one more round" (安全警告,已回饋 LLM 多修一輪).
If that round breaks the program (the check or the scenario fails), the version that had already passed is used: the header shows "first draft used" (採用初稿) or "repair round n used" (採用第 n 輪修正), and the warnings are left to a person.
All other warnings are only listed in the timeline and in the problem list and must be judged by a person.

![Variable that is always FALSE and branch that never runs](screenshots/qa1/01_check.png)

> These are all static rules that **would rather miss a problem than raise a false alarm**: no warning does not mean that the program is safe. The reference solutions of the 30 benchmark tasks and `examples/` give no false alarms
> (`examples/aoi_l5x.st` has 1 message that was judged to be a real problem; it is kept as a demonstration). See `docs/test_report_E1.md`, `docs/test_report_QA1.md` and `docs/test_report_QA2_QA3.md` for details.

### 6.2 Enumeration types (ENUM)
<!-- zh:6.2 sha:135dfcd2c8 -->

For the states of a state machine, enumerations are clearer than `INT` constants, and they let the checker find "wrong state values":
```
TYPE E_Step : (IDLE := 0, CLAMP := 10, WORK := 20, UNCLAMP := 30, FAULT := 99); END_TYPE
...
VAR seq : E_Step; END_VAR          // no initial value = the first member, IDLE (IEC rule; not 0)
CASE seq OF
  IDLE:          IF I_Start THEN seq := CLAMP; END_IF;
  E_Step.CLAMP:  ...                // CODESYS qualified notation
  E_Step#WORK:   ...                // IEC typed notation
END_CASE;
```
- Definition: members can omit the value (starting from 0, each one +1); you can specify the integer base type (`TYPE E : (A, B) DINT;` or `TYPE E : DINT (A := 1, B := 2);`, default INT)
  and a default value for the type (`TYPE E : (A, B, C) := B; END_TYPE`); one `TYPE … END_TYPE` block can contain several STRUCT / enumeration definitions.
- Reference: `E_Step#WORK`, `E_Step.WORK` and the bare name `WORK` are all allowed. If two enumerations have a member with the same name, the bare name is ambiguous; write `E_Step#WORK`.
  If a variable and a member have the same name (identifiers are not case-sensitive, for example the variable `auto` and the member `AUTO`), the variable takes priority and the checker gives a warning.
- Check rules:

| Notation | Result |
|---|---|
| `seq := 25;` (25 is not a member) | **error**: all members and values are listed; the comparison `seq = 25` is never true and the CASE label `25:` is never executed, so these are errors too |
| `seq := 20;` (20 is WORK) | warning: we suggest writing `E_Step#WORK` instead (strict IEC / TwinCAT strict enumerations do not accept integers) |
| `seq := mode;` (another enumeration) | **error**: type mismatch (the same applies to comparisons and CASE labels) |
| `seq := n;` / `n := seq;` (INT variable) | warning: implicit integer ↔ enumeration conversion (CODESYS accepts it, strict compilers do not). The message for `n := seq;` contains code that can be pasted directly, `CASE seq OF E_Step#IDLE: n := 0; … END_CASE;`; if a fixed member is assigned, it suggests writing the number |
| `seq + 1` | warning: arithmetic on an enumeration; the result is an integer, not a valid state |

  The rule for always-false CASE branches in [6.1](#61-industrial-safety-checks-safety) also understands enumeration constants; the message uses the member names directly
  (example: `condition 'seq = E_Step#FAULT' is always FALSE inside CASE seq branch E_Step#WORK`).
- Simulation and test: the I/O panel and the waveform show the member names (enumeration inputs are forced with a drop-down list). In the scenario `set` / `expect` / `observe`, in batch events
  and in the CLI `--set seq=WORK`, you can write `WORK`, `E_Step#WORK` or the number directly. Scenario failure messages also show the names (`seq=WORK (預期 'UNCLAMP')`, that is, expected 'UNCLAMP').

![Enumeration: drop-down list in the I/O panel, and waveform](screenshots/e2a/04_wave_enum.png)

- Export (E2b): vendors differ in their support for user-defined enumeration types, so the exporter converts them for each platform. Before and after the conversion, the behavior on the virtual PLC and in matiec is identical in every scan:

| Format | How enumerations are exported |
|---|---|
| PLCopen XML (CODESYS / TwinCAT) | Native `<dataType><enum>` (named values, base type, default value of the type); the program body is not changed |
| Siemens SCL (S7-1200 / 1500) | **TIA has no user-defined enumeration types** → the declaration changes to the integer base type (`seq : INT`), and references are written as numbers with the name kept in a comment: `seq := 90 (*E_Seq#ALARM*);`, CASE label `0 (*E_Seq#IDLE*):`; a `//` comment in the file header lists the mapping table |
| Rockwell L5X | Same as above (Logix has no enumerations); unsigned base types (USINT/UINT…) are changed to `DINT`; the mapping table is at the beginning of MainRoutine |
| Mitsubishi GX Works3 | Same as above (`Word [Signed]` labels) |
| Omron Sysmac Studio | `Data Types / Enumerations` table (members and values) + references by member name in the program (`seq := ALARM;`); if different enumerations have members with the same name, or a variable has the same name as a member, the bare names cannot be told apart, and the export explains the reason |

  In the formats that are converted to integers, an enumeration variable without an initial value is **explicitly given the value of the first member** (example: `I_Mode : INT := 1 (*E_Mode#MANUAL*);`),
  because otherwise the platform would initialize it to 0 (which is not a member). With the S7-1200 / Rockwell / Mitsubishi profiles, the checker points out this conversion at the line of each enumeration definition.
  Complete example: `examples/enum_station.st` (rotary indexing table with a press station) and `examples/enum_station.scenario.json`.

![Export: enumerations in SCL converted to numbers + name comments](screenshots/e2b/02_export_scl_enum_literals.png)


### 6.3 Function block instance arrays (multiple axes, pumps, stations)
<!-- zh:6.3 sha:f809e30745 -->

If you have several units of the same equipment, declare the FB instances as an array and call each element in every scan cycle with a FOR loop:
```
VAR
  ax : ARRAY[1..4] OF FB_Axis;     // 4 independent instances, each with its own internal timers and fault latch
  tDeb : ARRAY[0..7] OF TON;       // standard FBs work too: TON / TOF / TP / CTU / CTD / CTUD / R_TRIG / F_TRIG / SR / RS
END_VAR
FOR i := 1 TO 4 DO
  ax[i](Enable := TRUE, MoveReq := run, Reset := I_Reset);
  Q_Fault := Q_Fault OR ax[i].Fault;
END_FOR;
```
- Supported: one-dimensional and multi-dimensional arrays (`ARRAY[1..2, 0..3] OF CTU`, `g[r, c](...)`), index expressions (`ax[k + 1].Done`), instance arrays inside user-defined FBs,
  VAR_GLOBAL instance arrays, writing the inputs first and then calling (`ax[2].go := TRUE; ax[2]();`), RETAIN (at a warm restart, each element keeps the RETAIN variables inside its FB).
  This tool currently does not support initial values for instance arrays (for example `[(PT := T#1s), (PT := T#2s)]` in CODESYS; you get a clear error message). Pass the parameters when you call the instances in the program instead.
- Check rules: constant index out of range, wrong number of indexes, index is not an integer → error; `ax(...)` without an index → error (hint: `ax[i](...)`);
  member does not exist → error; **an instance whose members are read or written but which is never called** (also applies to single instances) → warning: its outputs stay at their initial values forever (VAR_GLOBAL instances may be called in other POUs and are not checked).
  The rule "timer called only inside a branch" in [6.1](#61-industrial-safety-checks-safety) also covers instance arrays: calling the elements one by one in a FOR loop is normal and is not reported; `t[i](...)` is reported only if it is called inside an IF/CASE branch.
- Simulation and test: the I/O panel and the waveform **automatically list the outputs of each element** (`ax[1].Busy`, `ax[1].InPos`…, `tDeb[0].Q`, `tDeb[0].ET`; at most the first 64 elements of each array).
  They are shown as LEDs and cannot be forced (the outputs are recalculated at every call); the **inputs** of an FB can be forced (scenario `set`, batch event `2:ax[3].MoveTime=T#3s`, CLI `--set ax[3].MoveTime=T#3s`).
  Scenario `expect` / `observe` / invariants can all use `ax[2].Busy`; an index out of range gives a clear error message. The outputs of a single FB instance (`t.Q`) work as before: they are not listed automatically in the I/O panel, but in a scenario you can read them and force the inputs.
- Complete example: `examples/fb_array_axes.st` (four-axis positioning; forcing `ax[3].MoveTime` simulates that axis 3 is stuck → watchdog fault → everything stops) and `examples/fb_array_axes.scenario.json`.
- Export (E3b):
  | Format | Output of instance arrays |
  |---|---|
  | PLCopen XML | `<array><baseType><derived name="FB_Axis"/>` (passes the TC6 XSD; CODESYS / TwinCAT support FB instance arrays) |
  | Siemens SCL | **Multi-instance array**: `ax : ARRAY[1..4] OF "FB_Axis"` in the Static section of the FB, the call notation does not change; `ARRAY OF TON` → `ARRAY OF TON_TIME`. The PROGRAM is converted to FB + instance DB + OB (see [9.1](#91-export-cards)) |
  | Rockwell L5X | Array of user-defined FB instances → **AOI tag array**, `ax[i](Go := x, Done => d)` is rewritten as `ax[i].Go := x;` / `FB_Axis(ax[i]);` / `d := ax[i].Done;`; Logix arrays start at 0, so a lower bound other than 0 gives a clear error message. Arrays of standard FBs such as `ARRAY OF TON` are explicitly refused (Logix ST has no IEC timer call; rewrite them as an `FBD_TIMER` array + `TONR`) |
  | GX Works3 / Sysmac | Explicitly refused (the notation for FB instance arrays in these two has not been confirmed on real hardware); rewrite them as separate instances (`tm_0`, `tm_1`…) or use PLCopen / SCL / ST |

  With the S7-1200/1500, Rockwell, Mitsubishi and Omron profiles, the static check points out this conversion at the declaration line of the instance array.
  Note also that compilers for IEC edition 2 (matiec / OpenPLC) **do not support** FB instance arrays; you have to expand them into separate instances by hand.

![Instance array: the I/O panel automatically lists the outputs of each axis](screenshots/e3a/03_sim_io_fb_array.png)

![Instance array: batch waveform — after axis 3 gets stuck, watchdog fault and everything stops](screenshots/e3a/04_wave_fb_array.png)

![Export of an instance array: the PROGRAM in SCL is converted to FB + instance DB + OB (the OB only calls the instance DB)](screenshots/e3b/03_export_scl_db_ob.png)

![ARRAY OF TON: L5X / GX Works3 / Sysmac explicitly refuse it and explain how to rewrite it](screenshots/e3b/05_export_ton_array_rejections.png)

### 6.4 Control specification checks (spec)
<!-- zh:6.4 sha:8a37b3346f -->
The requirement, the I/O points and the functional logic are provided and signed off by people. Write them down as a structured "control spec" (JSON) **before** you generate ST; then the checks do not have to rely on guesses by the LLM (E13).
This section describes the contents of the spec and the command line. For the **Spec (規格)** tab of the Web UI (table editing, **Sign-off (簽核)**, **Generate from spec (用規格產生)**) and for drafting a spec from the customer's requirement text, see [6.5](#65-ai-specification-interview-start-from-a-customer-requirement). Example: `examples/spec/water_tank.spec.json` and `examples/spec/water_tank.st` (adapted from BM-05 of the benchmark suite).

Contents of the spec (each unit in `units[]` corresponds to one PROGRAM / FUNCTION_BLOCK):
| Field | Contents |
|---|---|
| `io` | I/O points (same columns as the I/O list, plus `contact` / `active` / `fail_state` / `safety`; stop-type inputs can also have `role: "stop"`); or `"tags": "points.csv"` |
| `setpoints` / `timeouts` | Setpoints (`value`, `unit`, optional `hysteresis`) and timeouts in seconds (`seconds`); `name` is the name of the constant in the program |
| `sequences` | Start/stop sequences (steps as text) |
| `interlocks` | Interlock conditions: ST Boolean expressions that must hold in every scan cycle, for example `NOT (pump AND alarm_high)` |
| `safety_functions` | Safety functions and responsibility: `safety_relay` / `safety_plc` (certified safety device) / `plc_backup` (the main PLC is only a functional backup) |
| `open_questions` | Open questions (`question` / `answer`) |
| `signoff` | Sign-off: who, when, and the hash of the spec contents (the spec changes afterwards → the sign-off becomes invalid) |

**Every value must have a source** `source`: `user` (user / plant owner), `doc` (document), `tbd` (to be confirmed). A value without a source counts as still missing — the principle is "the AI only looks for gaps and asks questions; it does not fill in values for people".

```
plc-st spec check examples/spec/water_tank.spec.json          # completeness % + to-do list; --strict: below 100% or not signed off → exit 1
plc-st spec sign examples/spec/water_tank.spec.json --by 王工程師   # write the sign-off (name, date, hash)
plc-st spec tags examples/spec/water_tank.spec.json -o points.csv   # io of the spec → I/O list (with the polarity columns)
plc-st check examples/spec/water_tank.st --spec examples/spec/water_tank.spec.json   # the program matches the spec
```

`spec check` lists: values that are TBD or have no source, setpoints without a unit, BOOL inputs without a contact type / without a statement of what TRUE means, NC inputs without the state on a wire break,
stop-type inputs without a safety level, interlocks that reference an I/O point that does not exist, that contain a syntax error or whose result is not TRUE / FALSE (for example `level`, `pump AND LIMIT_SP`), safety functions without a responsible party, unanswered open questions, and the sign-off status;
also names that are not valid identifiers or are reserved words, addresses that contradict the direction / type, two I/O points that use the same address, the same output driven by two units (double coil), constants with the same name as an I/O point (E16), and **an I/O point with the same name that has different addresses in two units** (same name = same point; give two different contacts different names, otherwise only one of them is connected).
Signals between units (I/O points with the same name as an output of another unit) and HMI / internal signals (`kind: "internal"`, no address) have no field wiring, so a contact type and a value on wire break are not required.
If the spec contains errors, `generate --spec`, `workspace`, `spec prompt` and `spec scenario` list them and end with exit 1 (the LLM is not called). `test --spec` does the same if an interlock contains an error; it never skips an interlock that it cannot understand and then shows PASS.

`check --spec` (its messages start with `spec[<unit>]:`) checks:
- All I/O points of the spec are declared, with the same type (different → error); a different direction / address → warning;
- Constants for setpoints and timeouts: the constant with the same name in the program has a different initial value than the spec → error (`T#10m` and 600 s count as the same; the initial value may be a constant expression such as `60.0 / 2.0` or `BASE * 2`); not declared → warning (the value may be hard-coded in the program);
- **Polarity of stop-type inputs** (error): an NC contact is FALSE when it is pressed / when the wire is broken, so the stop condition must be written as `NOT estop_ok` and the seal-in as `AND estop_ok`;
  for an NO contact it is the other way round. Only two unambiguous structures are checked: the AND terms of a seal-in assignment `out := (start OR out) AND …` (including an inverted group such as `NOT (stop OR …)`), and the OR terms in the condition of the branch that sets the output back to FALSE
  within the same IF (or returns the state machine to its initial state). Correct notation is not reported: a warning lamp that is on only while tripped, a fail-safe brake, a fault state that is left only when the input is healthy again.
  Other notation (stop and start in two separate IFs, intermediate variables, RS flip-flops, nested IFs, a final gate in the last line) is **outside the scope of this check** and is not reported even if it is inverted — use interlocks and scenario tests for these;
- **An analog raw value is compared directly with a setpoint in engineering units** → error (E17; checked if the suggested rack of the spec defines a range and engineering values): in `ReturnWaterTemperature > COOLING_FAN_START_TEMP`,
  for example, the first is 0…27648 from the module and the second is 32 °C; the message includes the conversion formula;
- The program writes to an output marked `hardwired` (driven by a safety relay) → error; an input of a safety function with the responsibility `plc_backup` is not read in the program → warning;
- The spec has several units but the program contains only some of them → warning that lists the units that were not checked (to check only one unit, use `--unit` with the name of the unit or of its POU).

With the contact types inferred from the I/O lists, the 30 reference solutions of the benchmark suite give 0 false alarms. With the contact types inverted, 10 of the 11 stop-type inputs are caught (the other one is a "cycle stop" request).

**Spec → verification assets and prompt (E14)**: the signed-off spec is converted directly into what is needed for generation and verification. All conversions are deterministic (without the LLM):

```
plc-st spec scenario examples/spec/water_tank.spec.json -o tank.scenario.json   # scenario skeleton: interlocks → per-scan invariants + steps to be completed
plc-st test examples/spec/water_tank.st examples/spec/water_tank.scenario.json --spec examples/spec/water_tank.spec.json
plc-st spec prompt examples/spec/water_tank.spec.json                            # the CONTROL SPECIFICATION section that is sent to the LLM
plc-st generate --provider openai --model gpt-5.4-mini --spec examples/spec/water_tank.spec.json -o tank.st
plc-st spec header examples/spec/water_tank.spec.json --st examples/spec/water_tank.st -o tank.st   # add polarity / safety responsibility to the file header
plc-st export examples/spec/water_tank.st --format scl --spec examples/spec/water_tank.spec.json -o tank.scl
```

| Spec item | Converted to | Used in |
|---|---|---|
| Interlocks `interlocks` | Per-scan invariants of the scenario (their names start with "Spec:" (規格:)) | `test --spec`, `generate --spec` (violation → sent back to the LLM for repair), workspace unit scenarios. If the scenario already contains an invariant with the same name but a different condition (the spec was changed) → both are checked; an interlock that refers to an internal point of an FB (direction VAR) is automatically written as `uut.name` / `instance.name` |
| Start/stop sequences / timeouts / stop-type inputs / analog values on wire break | Steps of the scenario skeleton (initial values, every sequence step, timeout seconds + 2 scan cycles, trip and reset, wire break); `todo` in each step states which set / expect you have to add | `spec scenario` → after you complete it, `plc-st test` |
| Setpoints / timeouts / polarity / safety responsibility / answered and unanswered questions | "CONTROL SPECIFICATION" section of the prompt: constant names and values are declared as in the spec, and **the LLM must not assume a value for a TBD** (it is declared as 0 and marked TBD) | `generate --spec`, `"spec"` at the top level of the workspace JSON (`"unit"` of the POU, or the unit with the same name) |
| I/O polarity, values on wire break, safety responsibility, spec hash and sign-off | Program file header `(* ASSUMPTIONS (control spec <unit>): … *)` | Listed directly in the checklist of field assumptions ([9.4](#94-checklist-of-field-wiring-assumptions-confirm-before-export)); when exporting, they are carried into the PROGRAM body → the exported file includes the list of safety responsibilities |

`generate --spec`: without `--tags`, the I/O points of the spec are used as the I/O list; if you omit the requirement text, the `description` of the unit is used. In every round, `check --spec` runs in addition to `check`,
and errors about deviations from the spec (for example a different constant value or inverted polarity) are sent back to the LLM for repair, just like violated invariants. Without `--scenario`, the program is verified with the scenario skeleton (steps without expect only check the invariants).
The file header of the generated program states the polarity and the safety responsibility from the spec. Offline verification (`tests/test_e14.py`): BM-02 and BM-03 of the benchmark suite and the water tank example were written as specs. With **only the invariants generated from the spec**
(expect removed from the scenarios) → 0 violations in the reference solutions, and all 6 deliberately wrong versions were caught (reversing interlock, stop priority, overload, Y-Δ interlock, overflow, emergency stop).

### 6.5 AI specification interview (start from a customer requirement)
<!-- zh:6.5 sha:6f4666056c -->
If the customer has provided only a requirement text (for example: "Cooling water circulation system, two pumps, one duty and one standby…"), first let the LLM draft the spec of the **control system**; then a person answers the open questions one by one (E15). The command line is described first; the **Spec (規格)** tab of the Web UI follows in the second half of this section. Example requirement: `examples/spec/cooling_loop.req.txt` (a self-written, anonymous example).

```
plc-st spec draft @examples/spec/cooling_loop.req.txt --provider openai --model gpt-5.4-mini -o loop.spec.json --rack-out loop_rack.json
plc-st spec refine loop.spec.json --answer "Q8=回差 2" --answer "Q12=NC 常閉接點,TRUE=迴路正常,斷線讀到 FALSE,hardwired"
plc-st spec refine loop.spec.json --answers answers.txt --provider openai --model gpt-5.4-mini   # one "Q3: answer" per line, or JSON {"Q3": "…"}
plc-st spec check loop.spec.json        # completeness and to-do list (same as in 6.4)
plc-st hw check loop_rack.json          # the suggested rack (section 10)
```

Output of `spec draft` (a spec JSON that works directly with all commands of 6.4):
- **Unit breakdown**: for each unit (one PROGRAM / FUNCTION_BLOCK) a description, the list of control functions, I/O points (`kind`: DI / DQ / AI / AQ), setpoints, timeouts, start/stop sequences, interlocks and safety functions;
- **Control system plan** `plan`: I/O estimate (I/O points with the same name in different units count as one point) plus 20 % spare (`--spare`) → suggested S7-1200 rack
  (CPU 1214C DC/DC/DC; if it is not sufficient, SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ4 are added in this order; the range is preset to 4–20 mA and has to be confirmed).
  The rack check verifies the number of slots and the 5 V bus. BOOL points get their addresses according to the rules of `hw assign`; analog points are assigned to the signal module channels in order. If more than 8 slots are needed, a note is listed;
- `plan.external_inputs`: inputs that are **outside the scope of this tool** and have to be provided by process / specialist engineers (process design, equipment selection and calculation, budget, schedule, regulatory permits);
- **Open questions**: the questions asked by the LLM, plus one question for each TBD value, each BOOL input with incomplete wiring polarity (if the requirement only says "NC", the question only asks for what is still missing: what TRUE means, the value read on a wire break, the safety class), each interlock to be confirmed, and each safety function without a responsible party (numbered Q1, Q2…).

**The AI only looks for gaps and asks questions; it does not fill in values for people.** The program enforces this deterministically (whatever the LLM answers):
| Content filled in by the LLM | Condition for keeping it | Otherwise |
|---|---|---|
| Setpoint / hysteresis / timeout seconds | It has a `quote` that cites the requirement text or a person's answer word for word, and the value appears in the quote (timeouts may be converted from minutes / hours). **Hardware models and standard numbers do not count as values** (`CPU 1214C`, `S7-1200`, `IEC 61131-3`) | Reset to TBD |
| Contact type / what TRUE means / value on wire break / safety level | The quote states this point (NO / NC, normally open / normally closed, hardwired / backup); for the value on wire break, the quote must state the **same** TRUE / FALSE | Reset to TBD (outputs need no contact type and are simply skipped) |
| Safety responsibility | The quote mentions a safety relay / safety PLC / backup | Reset to TBD |
| Interlock expression | It references only existing I/O points / constants, and at least one output (a program cannot guarantee a condition that contains only inputs) | Reset to TBD; expressions that are kept are also always **to be confirmed by a person** (source tbd) |
| Numbers in descriptions, comments and sequence steps | The number appears in the requirement text or in an answer | The number is replaced by TBD |
| I/O address | — (assigned by the rack planning) | Removed |

Items that were reset are listed in the output summary and in `draft.reverted` of the spec. Source: quote found in the requirement text → `doc`; quote found in a person's answer → `user`.

`spec refine` applies the answers: ① Answers to questions that belong to a field (value, timeout, I/O polarity, interlock, safety responsibility) are written back directly by deterministic rules, with the source `user`
(examples: "20 %, hysteresis 5" (20 %,回差 5) → setpoint 20, hysteresis 5; "1.5 min" → 90 seconds; "NC normally closed contact, TRUE=loop healthy, wire break reads FALSE, hardwired" (NC 常閉接點,TRUE=迴路正常,斷線讀到 FALSE,hardwired) → the four polarity fields;
for an interlock, answer "confirm" (確認) or "expr: NOT (pump AND low_level)". "Confirm" applies only to the condition shown in the question at that time: if the LLM rewrites the condition later, the question shows the new condition and must be answered again). ② With `--provider`, the LLM is then also asked to update the spec from the answers (add/remove I/O points and functions, new questions); the same rules as in the table above apply.
③ The existing addresses, questions and answers are kept, and the rack is planned again (modules in use stay in their slots and new modules are added after them, so existing addresses remain valid; addresses that are not on the rack are listed as reminders). ④ The sign-off is always removed (the spec has changed). For a record of real tests see `docs/test_report_E15.md`.

The answer file for `--answers` has one question per line: `Q3: answer`, `Q3 answer` and `- Q3: answer` are all accepted (the question numbers are not case-sensitive, and you can use your own numbers from the spec). A line may contain several questions; if an answer needs more than one line, indent the following lines; lines that start with `#` are comments.
Lines that do not belong to any question are listed as "skipped" (略過). Questions without a number, or with the same number in two units, are renumbered automatically so that every number is unique.

Rule for writing back (E16): **an answer is written only if it can be understood and has exactly one interpretation** — answers such as "about 80 to 90", "to be confirmed" or "85 or 90" are not written; they are listed as "not applied" (未採用) with the reason. Only answers that are "new this time or changed in their text" are written, so an earlier answer does not overwrite a value that you changed later in the tables. With `--provider`, the LLM cannot change or delete content that a person has already confirmed either (listed as "kept" (保留)).

**Adjusting the units and creating the workspace (E16)**: the LLM may split the units differently every time; a person decides whether to merge them. When the spec is settled, you can create a multi-POU workspace in one step:

```
plc-st spec rename-unit loop.spec.json --unit Pump1 --name CirculationPumps
plc-st spec merge-units loop.spec.json --unit Pump2 --into CirculationPumps   # compatible I/O points with the same name are merged into one; conflicts → all of them are listed, exit 1
plc-st spec replan loop.spec.json --rack-out loop_rack.json                    # after the I/O points have changed: estimate the I/O and the suggested rack again (existing addresses are kept)
plc-st spec workspace loop.spec.json -o loop_ws.json                           # one FB per unit (requirement + unit scenario) + main program with automatic wiring
plc-st workspace loop_ws.json --provider openai --model gpt-5.4-mini -o loop.st
```

The main program of `spec workspace` is a **wiring program that is generated deterministically from the spec** (without the LLM): it declares all physical I/O points and one instance of each FB, and connects parameters of the same name; for signals between units, the unit that produces the signal is called first. A spec that would be dangerous or cannot be connected (for example the same output driven by two units, or I/O points with the same name but different types or addresses) is always refused, and the reasons are listed.

**The Spec tab of the Web UI** (first tab, <kbd>Alt</kbd>+<kbd>0</kbd>; E16): the flow bar at the top shows ① **Requirement text (需求文字)** → ② **AI draft (AI 草稿)** → ③ **Answer open questions (回答待確認問題)** → ④ **Completeness (完整度)** 100% → ⑤ **Sign-off (簽核)** → ⑥ **Generate from spec (用規格產生)**;
the current step is marked in blue.

1. **Customer requirement → Control spec (客戶需求 → 控制規格)**: paste or upload the requirement text (**Load example requirement (載入範例需求)** = `examples/spec/cooling_loop.req.txt` or `examples/geothermal/request.txt`) and press **Draft spec with AI (AI 擬出規格草稿)**
   (uses the LLM from the **Settings (設定)** tab; with mock you can demonstrate it offline). You can also load an existing spec with **Load example spec (載入範例規格)** (the three in `examples/spec/`, the draft and the final version of section 16) or **Import JSON (匯入 JSON)**. The file from **Download spec JSON (下載規格 JSON)** can be used on the command line with `spec check` / `generate --spec`.
2. **Plan summary (規劃摘要)**: units and functions, I/O estimate (including spare), suggested S7-1200 rack, items that the process engineer has to provide, and the list **Unsourced LLM content → reset to TBD (LLM 填了沒有來源的內容 → 已改回 TBD)**.
3. **Open questions (待確認問題)**: one input field per question (<kbd>Enter</kbd> jumps to the next question); the answer format is the same as for `spec refine`. After you press **Apply answers (帶入回答再整理)**, you see the items that were written back deterministically, the answers that were not applied with the reason, and the change in completeness.
   If you have already filled in a field in the spec tables, the corresponding question is closed automatically and marked "✔ Filled in from the table" (✔ 已由表格填寫).
   If you check **Also let the LLM update the spec (也請 LLM 依回答更新規格)**, the LLM is called in addition (with the same source checks; this costs tokens). While the AI is drafting or updating the spec, the tab is locked; it is released when the LLM has finished.
4. **Completeness**: percentage, progress bar and to-do list (**Error (錯誤)** → **To do (待補)** → **Warning (警告)** → **Note (提醒)**), same as `plc-st spec check`. **Clicking an item in the list** switches to editing and focuses the corresponding field or question.
5. **Spec contents (規格內容)**: tables for **I/O points and wiring polarity (點位與接線極性)**, **Setpoints (設定值)**, **Timeouts (逾時)**, **Start/stop sequences (啟停順序)**, **Interlocks (互鎖)** and **Safety functions and responsibility (安全功能與責任)**. Switch between **View / Edit (檢視 / 編輯)** at the top right. In **View**, click an amber **TBD** to go directly to that field:
   - Enter only the number in a value field (the unit is in the field next to it); the source is then set to "User" (使用者) automatically. Clearing the field = back to TBD. If the format is wrong, the field gets a red frame with an explanation, and nothing is written to the spec.
   - A name is applied when you leave the field; the interlock conditions, safety functions and questions of the same unit are renamed together with it. If other units have an I/O point with the same name (signals between units, shared inputs), you are asked whether to rename it there as well.
   - Unchecking "Physical" (實體) = HMI / communication / internal signal, which does not occupy an I/O channel. After you add or delete I/O points, the plan summary shows "I/O points have changed" (點位已改變); press **Re-plan rack (重新規劃機架)** to update it.
   - Each unit can be renamed, given a POU name, merged into another unit with **Merge into… (合併到…)**, or deleted; **↶ Undo (↶ 復原)** goes back step by step (including deletions and merges).
   - In **JSON editor (advanced) (JSON 編輯(進階))** you can edit the JSON directly and then press **Apply JSON (套用 JSON)**. If you press sign-off, generate or download before you have applied it, you are reminded first (or press **Discard changes (放棄修改)**).
6. **Sign-off**: **Signed off by (簽核人)** and date → the hash of the spec is recorded. After that, any change to the spec (table editing, applying answers, applying JSON, import) makes the sign-off show **Sign-off invalid (簽核失效)**. If the spec is already signed off, you have to confirm before answers are applied.
7. **Generate from spec** (disabled while the spec contains errors; if the spec is below 100% or not signed off, you get a reminder first; TBD setpoints are declared as 0 and marked, the LLM does not guess them):
   - **Generate this unit (single program) (產生此單元(單一程式))**: transfers the requirement, I/O list, spec and scenario skeleton to the **Generate (產生)** and **Test (測試)** tabs and starts the generation; same effect as `generate --spec`. The contents that will be replaced are listed first for you to confirm.
   - **Create multi-POU workspace by unit (依單元建立多 POU 工作區)**: one FUNCTION_BLOCK per unit (generated by the LLM from the spec, each with its own unit scenario and interlock invariants); the main program is an automatically generated wiring program. Then press **Generate / verify all (逐一產生 / 驗證)** on the **Generate** tab.
     If the spec changes later, verified POUs are marked as needing verification again.
   - **Scenario skeleton → Test tab (情境骨架 → 測試頁)** (the "📝 To do" (📝 待補) note of each step states which set / expect to add; when you have added them, press "Done" (已補好)), **I/O list → Generate tab (點位表 → 產生頁)**, **Suggested rack → Simulate tab (建議機架 → 模擬頁)**.
   - **Check editor program (檢查編輯器程式)**: checks whether the program in the editor matches the spec (same as `check --spec`); click a problem to jump to its line.

The spec, the requirement text and answers that you have not yet submitted are remembered in the browser (restored after a page reload; **Clear (清除)** clears only the spec and the answers; if you uncheck **Settings → UI memory → Remember code draft (設定 → 介面記憶 → 記住程式碼草稿)**, nothing is stored at all).

![Spec tab: plan summary and open questions of an AI draft](screenshots/e16a/01_draft_questions.png)

![Editing the spec directly in the tables: when a TBD is filled in, its question is closed automatically](screenshots/e16b/02_edit_table.png)

![Multi-POU workspace created by unit: each FB has its spec unit, and the main program is wired automatically](screenshots/e16b/07_workspace.png)

**Web API**: `GET /api/spec/examples`; `POST /api/spec/draft`, `/api/spec/refine`, `/api/spec/check` (`settle: true` closes questions that have already been answered by filling in the tables), `/api/spec/sign`, `/api/spec/edit` (`op`: `rename_unit` / `merge_units` / `delete_unit` / `add_unit` / `replan`), `/api/spec/workspace`, `/api/spec/assets` (requirement text, I/O list, scenario skeleton, file header and program check of one unit).
`/api/generate`, `/api/workspace/verify` and `/api/workspace/merge` all accept `spec` (+ `unit`). The spec is accepted only as content; no files on the server are read.

---

## 7. Step 5: Virtual PLC simulation
<!-- zh:7 sha:217f140456 -->

### 7.1 Interactive simulation
<!-- zh:7.1 sha:770b1303f9 -->
On the **Simulate (模擬)** tab:
1. Set **Scan cycle (ms) (掃描週期 ms)** (100 in this example; it must be an integer of 1 or more. If it is empty, 0 or negative, the tool explains this and does not run).
2. Press **Single scan (單步)** to execute one scan cycle, or **Run (執行)** to scan continuously (speed ×0.2 / ×1 / ×10; ×1 follows the real elapsed time), **Pause (暫停)**, **Reset (重設)** (variables return to their initial values),
   **Power cycle (斷電重啟)** (warm restart: `RETAIN` variables are kept, all others return to their initial values).
3. I/O panel: BOOL inputs are switches, outputs are LEDs, and numbers are shown directly. A value that you switch or enter is first marked with an **amber frame** as **Pending write (待寫入)** and takes effect only in the next scan cycle (as on a real PLC):
   running = next scan cycle; paused = after you press **Single scan** or **Run**; simulation not started yet = one single scan immediately. Changing it back to the original value cancels it.
   If an integer input is outside the range of its type (for example 70000 for an INT), the tool states the permitted range and does not write the value. If a REAL calculation overflows, `+∞` / `NaN` is shown in red.

![Interactive simulation: pressing reverse while running forward has no effect](screenshots/D2/05_sim_io.png)

In the picture above: first press `fwd_btn` to run forward (the `fwd` LED is on); after you release it, the output seals in. If you press `rev_btn` while running forward, `rev` does not come on (interlock).

If the scenario on the **Test (測試)** tab has **Device feedback rules (設備回授規則)** (see [8.5](#85-device-feedback-model)), **Apply device feedback rules (套用設備回授規則)** appears on the **Simulate** tab (checked by default; not shown if there are no rules):
inputs driven by a rule (example: `I_BrakeReleased`) are marked **Feedback (回授)** in the I/O panel, their switches are disabled, and they follow the outputs automatically with the delay of the rule. To return to manual switching, uncheck the box and press **Reset**.
Batch runs (normal and long runs) apply the same rules; the result shows "🔌 Device feedback: 4 rules (triggered 8 times)" (🔌 設備回授 4 條(觸發 8 次)).

### 7.2 Batch run and waveform
<!-- zh:7.2 sha:cc53d26d7e -->
Expand **Batch run (input event script) (批次執行(輸入事件腳本))**, write one `cycle:variable=value` per line (`週期:變數=值` in the UI), set **Batch cycles (批次週期數)** and press **Run and plot waveform (執行並繪製波形)**:
```
2:fwd_btn=true
4:fwd_btn=false
15:stop=true
17:stop=false
20:rev_btn=true
50:rev_btn=false
```
![Batch run waveform](screenshots/D2/06_sim_wave.png)

The waveform has one track per variable: mouse wheel = zoom, drag = pan, move the cursor = read values (the values of the cycle at the cursor are also shown in the I/O panel), double-click = full view.
In the picture above you can see: stop is pressed in cycle 15 → `fwd` drops out and `wait_lamp` is on for 2 seconds; `rev_btn` is held down during this time, but `rev` picks up only after `wait_lamp` has gone off;
`fwd` and `rev` are never TRUE at the same time.
If there are many signals (for example 20 or more I/O), use the signal bar above the waveform to show only the signals you are interested in, and pin the inputs and outputs that you want to compare next to each other, see [7.4](#74-filtering-and-pinning-waveform-signals).

Event values are parsed according to the type of the variable: `TRUE` / `FALSE`, `12`, `16#FF`, `1.5`, `T#5s`, enumeration names, `'text'`. If a value cannot be understood (for example `TRUE;`), the tool tells you which variable it is and what type it has; it does not guess.

Runtime errors (for example array index out of range, division by zero, a loop with more than 100,000 iterations) stop the simulation and mark the line number in the editor; this also applies if the error occurs in an `IF` / `CASE` / loop condition.

**Timers run on the PLC clock**, as on real hardware: if the same timer is called twice in one scan cycle, the time does not double. If it is not called for several cycles (for example because it is written inside a `CASE` branch),
the next call adds the whole elapsed time to `ET` at once, and the timer may expire immediately (see [6.1](#61-industrial-safety-checks-safety)).

### 7.3 Long simulations (timer fast-forward)
<!-- zh:7.3 sha:a523d1ceca -->
Programs with a soak time of 2 h, a cooling time of 30 min or a pump rotation every 8 h need tens of thousands to hundreds of thousands of cycles when they are simulated scan by scan with a scan of 100 ms; a normal batch run is limited to 5,000 cycles (only 50 seconds with a 10 ms scan).
Long simulations use **timer fast-forward**: if, after a scan cycle has been executed, only "the elapsed time of timers (TON / TOF / TP / LTON…, including those inside FBs and in instance arrays)" has moved on, and otherwise
**no variable and no internal FB state has changed**, the next cycle is certain to take exactly the same path → the simulation jumps directly to the cycle before the next timer expires, and the cycle in which it expires is executed normally.
The results (every variable, the ET of the timers, the CASE coverage hit counts, the cycles in which an invariant is violated, the number of cycles and the time) are therefore **exactly the same** as with per-scan execution, only much faster.

Example `examples/soak_oven.st` (heat-treatment oven: heat-up → soak 2 h → cooling 30 min, timeout alarm after 45 min of heat-up):

![Long batch run: 4 h (144,000 cycles) finished in 0.002 s; the waveform keeps only the change points](screenshots/e6/01_long_batch.png)

- On the **Simulate (模擬)** tab, expand **Batch run (input event script) (批次執行(輸入事件腳本))**: enter `4h` in **Duration (時間長度)** (`7200s`, `90min`, `500ms` also work; if it is filled in, it takes priority over **Batch cycles (批次週期數)**, and the resulting number of cycles is shown below it),
  check **Long-run mode (長時程模式)** (checked automatically with a notice if there are more than 5,000 cycles), and press **Run and plot waveform (執行並繪製波形)**.
- Besides `cycle:variable=value`, input events can also be written with a time: `40min:I_TempReached=true`, `11600s:I_Start=true`, `11600.3s:I_Start=false`
  (applied before the cycle that results from "time ÷ scan cycle", rounded).
- Result line: `144,000 週期(4 h 0 min 0 s)· 快轉跳過 99.98% · 變化點 11 列 · 耗時 0.002 s` (144,000 cycles (4 h 0 min 0 s) · 99.98% skipped by fast-forward · 11 rows of change points · took 0.002 s). In long-run mode the waveform **keeps only the cycles in which a value changes**:
  the values of each row hold until the next row, gaps between cycles are drawn as dashed lines, and the second line below the axis shows the time that passes in between (`+2h`, `+40m`, `+1m40s`); the cursor readout shows the time as `2 h 40 min 0 s`.
- Limits: 10,000,000 cycles, 20,000 change points (beyond that, only the final state is added, with a notice in the result line), 30 seconds per run (after that, it stops at the current cycle with a notice).

Scenario tests **fast-forward by default** (no setting needed), and you can simply write steps with `"ms": 7200000`. For a scenario with more than 10,000 cycles, the following is shown below the result:
"⏩ Long run: simulated 4 h 5 min 1 s (147,011 scan cycles, 146,987 skipped by fast-forward, results identical to per-scan execution)" (⏩ 長時程:模擬 4 h 5 min 1 s(147,011 個掃描週期,快轉跳過 146,987 個,結果與逐週期相同)):

![Long-run scenario: a scenario of about 4 h, 12/12 PASS](screenshots/e6/03_long_scenario.png)

On the command line, `plc-st test` prints one more line with the simulated time and the fast-forward statistics for long-run scenarios (the output for short scenarios does not change). `--no-fast` switches back to per-scan execution, which you can use to compare:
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
**When fast-forward is not used** (the simulation automatically falls back to per-scan execution; the results are just as correct, only not faster):
- The program, an invariant or observe **reads the ET of a running timer** (examples: `IF t.ET >= T#3s THEN …`, `ET => et`, display of the remaining time): ET changes in every cycle,
  so there is no guarantee that a threshold is not reached within the skipped cycles. If you want fast-forward, use the `Q` of another timer to test the threshold.
- Timers that blink / oscillate continuously (example: a 500 ms blinking lamp): each jump can only go to just before the next blink, so the shortest timer limits how far the simulation can fast-forward.
- Programs in which something changes in every cycle: accumulators, ramps, PID integration, free-running counters and so on.

### 7.4 Filtering and pinning waveform signals
<!-- zh:7.4 sha:071565d017 -->
When there are many I/O (20 or more are common on sorting lines and multi-section conveyors), you have to scroll the waveform up and down, and you cannot compare the inputs at the top with the outputs at the bottom on one screen.
With the **signal bar** above the waveform (it appears after a simulation has been run), you can draw only the 5–8 signals you are interested in:

![Signal bar: the Pinned view draws only 4 signals; after start is pressed, CV3 → CV2 → CV1 start in sequence, and on a stop, CV1 → CV2 → CV3 stop in sequence](screenshots/e9/02_wave_pinned_inputs_outputs.png)

- **View**: **All (全部)** (default) / **Inputs (輸入)** (VAR_INPUT, VAR_IN_OUT) / **Outputs (輸出)** (VAR_OUTPUT of the PROGRAM; FB member outputs such as `ax[1].busy` of an instance array element do not count) / **Pinned (釘選)** (draws only the pinned signals).
- **Search (搜尋)**: enter part of a name (not case-sensitive). Separate several keywords with spaces or commas; a signal is drawn if it matches any of them (example: `cv lamp`).
- **Select signals (選擇訊號)** (expand it): one chip per signal; unchecked = not drawn. Press 📌 on a chip = **pin** the signal: pinned signals are drawn at the top of the waveform in the order in which you pinned them,
  are not affected by the view and the search, and are separated from the other signals by a line. Unchecking a pinned signal also unpins it.
- **Clicking a name at the left of the waveform** also pins / unpins the signal (when you hover over it, the cursor changes to a hand and a hint appears); releasing the button after dragging to pan does not count as a click.
- At the right you see "Showing 4 / 20 signals · 4 pinned" (顯示 4 / 20 條 · 釘選 4). **Show all (全部顯示)** clears the search and the hidden signals and returns to **All** (the pins are kept). **Check all / Uncheck all / Unpin all (全部勾選 / 全部取消勾選 / 清除釘選)** are below the expanded list.
- **It is remembered**: the view, the hidden signals and the pins are stored in the browser by signal name (not case-sensitive). After a page reload or a change of the program, signals with the same name keep their settings (the search text is not remembered);
  **Settings → UI memory → Clear memory (設定 → 介面記憶 → 清除記憶)** resets them too. Interactive simulation, normal batch runs and long-run waveforms all use the same selection; the I/O panel is not affected.

Example: `examples/sop_conveyor.st` (three-section conveyor, 20 signals) with the batch events
`0:I_EStopOk=true`, `0:I_CV1OlOk=true`…`5:I_StartPB=true`, `140:I_StopOk=false` (for the complete list see `tests/ui_e9.js`).
Pin `I_StartPB`, `Q_CV3`, `Q_CV2` and `Q_CV1` and switch to the **Pinned** view: on one screen you see the sequence "downstream starts first, upstream stops first" (picture above).

### 7.5 Rack view (S7-1200)
<!-- zh:7.5 sha:45633e53a8 -->
(For an example that goes all the way from selecting the hardware to the export, see [section 10, Choosing the CPU and modules](#10-choosing-the-cpu-and-modules-s7-1200).)
The **Rack (S7-1200) (機架(S7-1200))** card below the **Virtual PLC (虛擬 PLC)** card on the **Simulate (模擬)** tab draws the actual CPU and signal modules as a schematic rack and **binds** the LED of every I/O channel to
the variable that has this I/O address in the I/O list and in the program (`AT %I0.0`, address column of the I/O list). Before you go to the machine, you can already see "which variable is connected to which terminal, and whether anything is connected wrongly".

![Rack card: CPU 1214C + SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ2; the 12 channels bound by the level tank example are lit green](screenshots/e11_h3/02_tank_bound.png)

- **Configuration**: drop-down lists for **CPU (slot 1) (CPU(插槽 1))**, **Signal board (SB) (訊號板 SB)** and slots 2–9 (the catalog covers the whole S7-1200 series: 13 CPUs, 18 signal modules, 9 signal boards).
  Slots that the CPU cannot use are disabled automatically (1211C: no signal modules; 1212C: only up to slot 3). **Load demo rack (載入示範機架)** = the prototype combination. **Try it: level tank example (試用:液位槽範例)** also puts the
  I/O list and the program from `examples/rack/` into the **Generate (產生)** tab and the editor, and changes the profile to `siemens-s7-1200`.
  Expand **Configuration JSON (組態 JSON)** to paste a configuration file as used by `plc-st hw check` (including `start` for custom start addresses; you can also clear the field first and then paste, clearing it does not remove the rack), or press **Download rack.json (下載 rack.json)** to use the configuration on the command line. The configuration is remembered.
  If you have configured a rack yourself, you are asked to confirm before the demo rack is loaded, the example is tried, the rack is cleared (**Clear rack (清除機架)**) or the CPU is set back to "(not set)" (`(未設定)`).
- **Rack drawing**: the front views of the modules (H0) are joined side by side with their catalog widths, and the signal board is placed on the front of the CPU. Below each module you see the slot, the model and the address range (default assignment of TIA Portal;
  slots 3–9 and analog modules are inferred, pending hardware validation HV-S11). The appearance is a schematic model made for this project; it is not a photo from the manufacturer and contains no trademarks. The zoom buttons enlarge / reduce the rack / fit it to the width;
  on phones or in narrow columns, the rack scrolls horizontally inside its frame.
- **LEDs (before a simulation is run)**: channels with a bound variable are lit **green**. If two variables are connected to the same channel, the LED gets a **yellow frame**.
  RUN/STOP of the CPU is **yellow (STOP)**. If the rack configuration contains errors, the **ERROR LED** of the CPU is **red** and the **DIAG LED** of the faulty module is **red** (normally green).
  A module that cannot be installed is drawn as a **red dashed frame** (example: slot 4 on a CPU 1212C); an empty slot is drawn as a gray dashed frame.
- **LEDs follow the simulation** (after you press **Run (執行)** or **Single scan (單步)**): the meaning of the LEDs changes to **lit = TRUE**, and bound channels get a **light gray frame** (so that you can see which channels are wired).
  The status line at the top of the card shows "Running / Paused / Batch replay · cycle · time" (執行中 / 暫停 / 批次回放 · 週期 · 時間). In interactive simulation the LEDs are updated in every scan cycle; after a batch run or long run, the last cycle is shown.
  **Move the cursor over the waveform to replay that cycle** (when you leave the waveform, the rack returns to the last cycle).
  - **Clicking a digital input LED = the switch in the I/O panel**: an LED marked **Pending write (待寫入)** gets a **blinking amber frame**, and the switch in the I/O panel changes with it. While running, the change takes effect in the next scan cycle;
    while paused, it takes effect after you press **Single scan** or **Run**. Click again to cancel. If a `WORD` / `BYTE` reads a whole group (example: `DI_Word AT %IW8 : WORD`), clicking an LED toggles the corresponding bit
    (S7: `%I8.0` = bit 8). With the keyboard, use Tab to move to an input LED and Space or Enter to toggle it.
  - Output LEDs are controlled by the program and cannot be clicked. Inputs driven by **Device feedback rules (設備回授規則)** (see [8.5](#85-device-feedback-model)) get a **blue frame** and cannot be clicked. During batch replay, everything is read-only.
  - **Analog channels**: the readout chip below the module shows `channel · raw value · engineering value` (before a simulation it shows the name of the bound variable and the range; the built-in analog channels of the CPU and analog signal boards
    have no LED and are shown only here). The channel LED of an analog module lit green = there is a simulated value. Click the LED or the readout of an analog input to jump to the number field of that variable in the I/O panel, where you enter the raw value.
    The channel table gets an additional column **Simulated value (模擬值)** (the raw value followed by mA / V and the engineering value). For the range, engineering values, wire break and over-range see [7.6](#76-analog-module-scaling-raw-values--engineering-values-wire-break-and-over-range) below.
  - **RUN/STOP green** = running or batch replay (the PLC was in RUN when the data was recorded), **yellow** = paused or stopped. **ERROR red** = error in the rack configuration or runtime error in the simulation
    (example: array index out of range; in interactive simulation as well as in batch runs); after you correct it and restart the simulation, the LED goes off. Hover over the ERROR LED to see the error message.
  - The LEDs follow only `AT` variables that are declared in the **program**. A variable that is only in the I/O list, or whose declaration in the program has no AT or a different address, has no simulated value; its LED is drawn with a **gray dashed frame**,
    and hovering over it shows the reason (consistent with "simulation and export follow the program" (模擬與匯出依程式) in the cross-check).
  - If the program or the scan cycle was changed and the simulation is not running, the rack returns to the display of the bindings and asks you to restart the simulation. If you change the program while the simulation is running, the LEDs continue to follow it (the program from before the change is still being executed).

![Interactive simulation of the level tank example: after start, the pump Q_Pump and the discharge valve Q_Valve are lit, AI_Level raw value 13824 → valve position readout 13824, and the column Simulated value of the channel table](screenshots/e11_h3b/01_live_pump_valve.png)

![After a batch run the cursor is at cycle 151: the rack replays the LEDs and readouts of that cycle](screenshots/e11_h3b/02_replay_cursor.png)
- **Hover over an LED** (phone: tap it; for an input LED that can be toggled, a tap = toggle and show): type and number of the channel, address, module, bound variable (type, line number in the I/O list · line number in the program).
  If a `WORD` / `BYTE` reads a group of digital channels, you also see which bit of the variable it is. During a simulation you also see the simulated value, the pending value and what you can do (or why the LED cannot be toggled).
- **Cross-check list** (at the bottom of the card): rack configuration (overlapping addresses, slot out of range, empty slots…), I/O list × rack, AT addresses of the program × rack
  (same rules as `plc-st hw check`: not on any module, channel does not exist, bit connected to an analog channel, analog type / alignment, two variables connected to the same channel),
  **I/O list ↔ program (點位表 ↔ 程式)** (different addresses for the same variable, AT missing in the declaration in the program). You can click the line numbers of the program; clicking a line number of the I/O list switches to the **Generate** tab and selects that line.
- **Channel table (通道表)** (expand it): the channels of each module, their addresses, the bound variables and the **simulated value** (including the built-in analog channels of the CPU, which have no LED). Click a row to make its LED blink on the rack.
- **Addressing**: the addresses are interpreted according to the current profile (as in the checker and the virtual PLC). If the profile is not `siemens-s7-1200`, a notice tells you that IEC word numbers are used
  for the comparison (`%IW32` = bytes 64–65); press **Switch to siemens-s7-1200 (切換為 siemens-s7-1200)** to change it.

Only correctly written addresses are bound: an `INT` on a digital channel, an analog address that is not aligned with a channel or that spans two channels, and `%M` are not bound. The reasons are listed in the cross-check list.

### 7.6 Analog module scaling (raw values ⇄ engineering values, wire break and over-range)
<!-- zh:7.6 sha:49785522a2 -->
The S7-1200 analog modules convert the signal into a 16-bit **raw value**: the rated range of the currents 0 / 4–20 mA and of 0–10 V = 0…27648; bipolar ranges such as ±10 V = -27648…27648.
**Overshoot (上衝)** beyond the rated range can still be measured up to about 117.6 % (for 4–20 mA this is 22.81 mA = 32511); above that it is **Overflow (上溢)** 32767. Below the lower undershoot limit it is **Underflow (下溢)** -32768;
with 4–20 mA, a current below 1.185 mA (raw value < -4864) means **Wire break (斷線)**. The numbers are taken from the S7-1200 system manual (tables A-56 / A-59 / A-79 / A-80 / A-138 / A-159 to A-162);
**all of them are pending hardware validation** (hardware validation HV-S12: the value reported on a wire break and how it depends on "enable wire-break diagnostics", the colors of the channel LED / DIAG).

- **The range and the engineering values are written in the rack configuration** as `analog` (for each channel; a channel without an entry uses the first range listed in the catalog, which is the default of TIA Portal for a new module, marked **Default (預設)**):
  ```json
  "4": {"model": "SM 1231 AI4", "analog": {
    "AI.0": {"range": "4-20mA", "scale": [0, 100], "unit": "%", "note": "Level transmitter"},
    "AI.1": "4-20mA"}}
  ```
  `range` is one of the ranges that the module offers (listed by `plc-st hw show "SM 1231 AI4"`; `4–20 mA` and `+-10V` are also recognized), `scale` = the engineering values that correspond to the rated range
  [lower limit, upper limit] (like `NORM_X` + `SCALE_X` in S7), and `unit` is the engineering unit. The range is not in the list of the module → configuration error (the channel uses the default range for the time being);
  the channel does not exist → error. On the SM 1231 / SM 1234, voltage / current is selected for groups of 2 channels; different settings within a group → warning. You can also configure the built-in analog channels of the CPU (`"cpu": {"model": …, "analog": …}`).
  **Load demo rack (載入示範機架)** already contains: SM 1231 AI4 channel 0 = 4–20 mA → 0…100 %, SM 1232 AQ2 channel 0 = 4–20 mA → 0…100 %.
- **Range (量程) column of the Channel table (通道表)**: change the range of an analog channel with the drop-down list (it is written to `analog` in the configuration; scale and note are kept). Set the engineering values `scale` in the configuration JSON.
- **Readout chips and LEDs**: during a simulation, the third field of the chip shows the engineering value (mA / V if there is no scale). **Wire break / overflow / underflow** → chip with a red frame and red text,
  **red channel LED** on the analog module, and **red DIAG** on that module (schematic; the real behavior is pending HV-S12). Undershoot / overshoot are still within the measuring range and are only marked in the text as **Undershoot (下衝)** / **Overshoot**.
  For an analog output (AQ), overflow / underflow = the output takes the substitute value for STOP mode (default 0); for a 4–20 mA output, -6913…-32512 is limited to 0 mA.
- **Analog input simulation (類比輸入模擬)** (during interactive simulation, below the rack): one row for each analog input that is bound with `AT` in the program — drag the slider or enter the **engineering value** (mA / V if there is no scale)
  → it is converted to a raw value and written (as in the I/O panel, it takes effect in the next scan cycle). The buttons **Wire break** (4–20 mA) / **Overflow** / **Underflow** simulate a fault of the transmitter.

![Level tank example: wire break of the level transmitter → channel LED and DIAG of the SM 1231 are red, the readout chip shows Wire break, and the row in the analog input simulation has red text; the program shuts down and turns on the alarm lamp](screenshots/e11_h4/02_wire_break.png)

- **Scenarios can use engineering values and faults**: `"analog"` at the top level of the scenario defines the ranges (or they are taken from the rack configuration: automatically on the **Test (測試)** tab if a rack is configured, on the command line with `plc-st test --rack rack.json`).
  In `set` you can write `{"eng": 50}` (engineering value), `{"mA": 12}` / `{"V": 5}` (signal value), `{"raw": 13824}`, or `"wire_break"` / `"overflow"` / `"underflow"`
  (wire break / overflow / underflow; the Chinese terms are accepted too). In `expect` you can write `{"eng": 50, "tol": 0.5}` (default tolerance: 0.5 % of the rated range), `{"mA": 16, "tol": 0.01}`
  or a status string; plain numbers are still raw values. In the scenario table you can also enter `AI_Level={"eng": 50}` directly. If a value does not match, the actual value is shown as `13824(12 mA · 50 %)`.
  Example: `examples/rack/tank_s7_1200.scenario.json` (level in % / mA, valve position in engineering values, overflow and wire break → shutdown and alarm, undershoot is not a wire break, 12 steps).
  ```json
  {"analog": {"AI_Level": {"range": "4-20mA", "scale": [0, 100], "unit": "%"}},
   "steps": [{"set": {"AI_Level": {"eng": 50}}, "ms": 100, "expect": {"AQ_ValvePos": {"eng": 50}}},
             {"set": {"AI_Level": "wire_break"}, "ms": 100, "expect": {"Q_AlarmLamp": true}}]}
  ```
- **Command line**: `plc-st hw check rack.json` lists the range and the engineering values of each analog channel; `plc-st test prog.st scn.json --rack rack.json`.

---

## 8. Step 6: Scenario tests
<!-- zh:8 sha:bc92542abd -->

A scenario is a series of steps "set inputs → wait → compare with the expected outputs", plus safety conditions that **must hold in every scan cycle** (invariants). It is the most important acceptance check in this tool.

### 8.1 Load and run
<!-- zh:8.1 sha:b1bbb889ac -->
On the **Test (測試)** tab, upload `scenario.json` with **Load scenario JSON file (載入情境 JSON 檔)** and press **Run scenario (執行情境)**:

![Scenario test: all steps passed](screenshots/D2/07_test_pass.png)

- **Table (表格)** mode: each row is one step with a name, **Set inputs (設定輸入)** in the form `variable=value; …`, **Wait (等待)** in scan cycles or ms, and **Expected outputs (預期輸出)**.
  You can edit the cells directly, move rows up or down, and add or delete rows. Click a variable chip below the table to insert the variable into the current field
  (if there is a `PROGRAM`, only the variables of the main program are listed). **JSON** switches to the raw JSON; the two views stay in sync.
- A field with a format error (for example a full-width semicolon or a negative wait time) gets a **red frame**; hover over it to see the reason.
  Until you correct it, you cannot run the scenario, switch to JSON or use the scenario to generate a program. Write a text value that contains a semicolon or a quotation mark as `"a;b"`.
- Scan cycle: 10 ms if the scenario file has no `scan_ms`. If the scenario file has a `profile`, that profile is used (a note below the result says so), the same as in `plc-st test`.
- The browser remembers the scenario together with the code draft, so it is still there after a page reload (you can turn this off under **Settings → UI memory (設定 → 介面記憶)**).
  If you merge a multi-POU workspace and its integration scenario would replace a scenario that you loaded or edited yourself, you are asked first.
- "🛡 Global invariants: 2 (checked in every scan cycle)" (🛡 全域不變式 2 條(每個掃描週期檢查)): in this example they are
  `正逆轉互鎖 NOT (fwd AND rev)` (forward/reverse interlock) and `停止優先 NOT (stop AND (fwd OR rev))` (stop has priority).
- In a scenario skeleton generated from a control spec ([6.5](#65-ai-specification-interview-start-from-a-customer-requirement)), every step shows "📝 To do" (📝 待補) with the settings and expected values
  that you still have to add. When you have added them, press **Done (已補好)** to remove the note.
- After the run, each step shows ✔ **Passed (通過)** or ✘ **Failed (失敗)**, the actual values and the time. The status bar shows "✔ Scenario PASS 14/14" (✔ 情境 PASS 14/14).
  If you then change the program, the scenario or the vendor profile, the status bar changes to "⚠ Scenario result is out of date, please run again" (⚠ 情境結果已過期,請重跑); if you undo the change, the result is valid again.
  The top of the **Export (匯出)** tab shows the same status (see [9.1](#91-export-cards)).
  A single run is limited to 30 seconds. After that it stops at the step it has reached and tells you so. For longer tests use `plc-st test` on the command line (no time limit).

### 8.2 Reading a failure
<!-- zh:8.2 sha:eb8d42c1a1 -->
Break the interlock on purpose (accept the reverse command while running forward) and run the scenario again:

![Interlock violated](screenshots/D2/08_test_fail_interlock.png)

The failed step turns red and shows "⚠ Forward/reverse interlock violated @ cycle 9" (⚠ 正逆轉互鎖 違反 @第 9 週期). This tells you more than "an output is wrong at some point in time":
you see **in which scan cycle** both contactors were energized at the same time.
With this cycle number, go back to the **Simulate (模擬)** tab and batch-run the same inputs. The waveform then shows the moment of the error.

### 8.3 Verifying generated code with a scenario
<!-- zh:8.3 sha:2811ae74e0 -->
With a scenario loaded, go back to the **Generate (產生)** tab and press **Generate ST (產生 ST)**. Leave **Verify and repair with the Test tab scenario (以「測試」頁情境驗證並修正)** checked.
A program that passes the static check is then also run against the scenario. Steps that do not match are fed back to the LLM for repair,
for example `scenario step 等待中按逆轉無效: rev expected False but program produced True` (the step name means "pressing reverse has no effect while waiting").

![Verify and repair with a scenario](screenshots/D2/09_generate_with_scenario.png)

> Note: the repair prompt contains the step names and the expected values of the scenario, so the LLM may change the code just to pass the test. After generation, read the program again and test it once more with a scenario that the LLM has not seen.

For the fields of the scenario JSON see [18.2](#182-scenario-json).

### 8.4 CASE state coverage
<!-- zh:8.4 sha:03e0d8e701 -->
PASS for the whole scenario does not mean that every state was tested. In practice, one state machine passed 10/10, but its scenario always started from the initial state.
The most dangerous path, "power lost in the middle of a motion → power back on", was never taken. After you run a scenario,
the **CASE state coverage (CASE 狀態覆蓋率)** card at the bottom of the **Test (測試)** tab lists, for every `CASE` statement in the program, which labels were visited and which were not:

![CASE state coverage: normal sequence 6/6 PASS, but RESUME and ALARM are not covered](screenshots/e4/01_coverage_partial.png)

- The example `examples/clamp_resume.st` (clamp and transfer station, enumerated states + RETAIN) with `examples/clamp_resume.happy.json`, which covers only the normal sequence:
  6/6 PASS, but coverage is only **5/7 labels (71.4%)**. `⚠ E_Clamp#RESUME` (after a power cycle, first return to the safe position) and `⚠ E_Clamp#ALARM` (timeout / E-stop) were not visited.
  The status bar shows "✔ Scenario PASS 6/6 · CASE 71.4%" (✔ 情境 PASS 6/6 · CASE 71.4%) in yellow.
- One chip per label: ✔ visited (hover over it to see in how many scans), ⚠ not visited. **Click a chip to jump to the line of that branch**; click "… line n CASE st" (… 第 n 行 CASE st) to jump to the CASE.
- How it is counted: every label is one item (`10, 20:` counts as two; a range `100..199:` counts as one, and any value inside the range covers it). If there is an `ELSE`, the ELSE is one item too.
  Nested CASE statements, CASE statements in branches that were never executed, and CASE statements inside a FUNCTION are all listed. **For a CASE inside a FUNCTION_BLOCK, all instances are combined** (including every element of an instance array):
  a label is covered as soon as any instance visits it. If an FB instance is declared but never called, all its CASE labels are uncovered.
- `ELSE ;` (an explicit "do nothing") also counts as an ELSE. When you test a single FB (`plc-st test --pou FB_Name`, or a unit scenario in the workspace), only the CASE statements of that FB are counted.
- If there is no `ELSE` and the selector takes a value that matches no label, you also see "⚠ The selector had a value without a matching label (no ELSE, no branch is executed): 7"
  (⚠ 選擇子出現沒有對應標籤的值(無 ELSE,不執行任何分支):7). The usual cause is a missing state or a wrong state number.

After adding steps such as "power cycle during the transfer (`"restart": "warm"`)", "nothing clamped, 5 s timeout" and "E-stop wire break" (`examples/clamp_resume.scenario.json`, 15 steps), coverage is 7/7 = 100%:

![CASE state coverage 100%](screenshots/e4/03_coverage_full.png)

On the command line, `plc-st test` prints the coverage after the result (nothing is printed if the program has no CASE). With `--require-coverage` (default 100; you can also write `--require-coverage 80`),
coverage below the threshold also gives exit 1, so you can use it in CI. `--json` outputs `passed` / `failures` / `coverage` / `steps`:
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
(`exit n` is the exit code of the command. `CASE 覆蓋率 5/7 個標籤` = CASE coverage 5/7 labels; `未覆蓋狀態` = uncovered states, here in the CASE on line 46.)

A coverage of 100% only means that every state was entered **at least once**. It does not mean that every transition and every combination of conditions was tested.
Make sure to add abnormal paths such as "power cycle from every state" and "E-stop in every state".

### 8.5 Device feedback model
<!-- zh:8.5 sha:f38c187f88 -->
A program for a real machine waits for field feedback in every step: after releasing the brake it waits for "brake released", after extending a cylinder for "extended", after closing the gripper for "gripped".
Without a feedback model, you have to work out the timing yourself and write "after 0.5 s `I_BrakeReleased := TRUE`" by hand in every step. A multi-axis machine easily needs dozens of such events,
and after any small timing change in the program you have to recalculate all of them. **Device feedback rules (設備回授規則)** describe instead "how the device responds to the PLC outputs"; the virtual PLC then generates these inputs automatically:

| Field | Description |
|---|---|
| `name` | Rule name (used when a step disables / enables the rule; if omitted: `target ← condition`) |
| `when` | Condition, an **ST Boolean expression** (it can read outputs, inputs, FB members and the targets of other rules), e.g. `Q_BrakeRelease`, `Q_MotorDown OR (I_AtBottom AND NOT Q_MotorUp)` |
| `target` | The input that is driven (or an internal variable; an output of the program cannot be a target) |
| `delay` / `off_delay` | How long after the condition becomes true / false the target changes: a number in milliseconds or `"500ms"`, `"2s"`, `"1.5min"`, `"1h"`, `"T#1s500ms"` (default 0) |
| `value` / `off_value` | Value of the target while the condition is true / false (default TRUE / FALSE; **for a non-BOOL target you must give both**, e.g. analog feedback `80.5` / `20.0`); for a target on an analog channel you can write an engineering value `{"eng": 50}` or `"wire_break"` |
| `initial` | Feedback state at the start; if omitted, the condition is evaluated with the initial state (the device is in steady state from the start) |
| `enabled` | `false`: disabled at the start |

The example `examples/brake_lift.st` is a lift and grip station: release brake → lower to the bottom → grip → raise to the top → lock brake. Every step has a feedback timeout. If the lift is not at the upper limit when an alarm is reset, it returns to the home position first.
Its scenario `examples/brake_lift.scenario.json` simulates the field with 4 rules:
```json
"feedback": [
 {"name": "煞車放開", "when": "Q_BrakeRelease", "target": "I_BrakeReleased", "delay": "500ms", "off_delay": "200ms"},
 {"name": "下降到底", "when": "Q_MotorDown OR (I_AtBottom AND NOT Q_MotorUp)", "target": "I_AtBottom", "delay": "3s", "off_delay": "300ms"},
 {"name": "上升到頂", "when": "Q_MotorUp OR (I_AtTop AND NOT Q_MotorDown)", "target": "I_AtTop", "delay": "3s", "off_delay": "300ms", "initial": true},
 {"name": "夾爪夾緊", "when": "Q_Grip", "target": "I_Gripped", "delay": "400ms", "off_delay": "300ms"}
]
```
The rule names are `煞車放開` (brake released), `下降到底` (at the bottom), `上升到頂` (at the top) and `夾爪夾緊` (gripper closed).

- The condition of `下降到底` (at the bottom) reads its own target. The lift reaches the bottom after the motor has run down for 3 s, **stays at the lower limit after the motor stops**, and leaves it only after the motor has run up for 0.3 s.
  One expression describes a sensor whose position "holds". If the motor stops part of the way (for example because of an E-stop), the 3 s start again from zero on the next run (simplified model; the travel position is not recorded).
- `上升到頂` (at the top) has `"initial": true`: the device is at the upper limit as soon as power is on.
- **Timing**: all conditions are evaluated at the end of every scan cycle. The rules that are due write their targets at the same time, and the program reads them in the **next scan cycle** (delay 0 = next cycle).
  If the condition changes back during the delay, the timing starts again (a pulse shorter than the delay does not move the device). Invariants, observe and the waveform samples see "the inputs the program read in this cycle + the outputs it produced".
  The `expect` of a step sees the values at the moment the step ends (including feedback that has just been written).
- **Simulating faults**: add `"feedback": {"煞車放開": false}` to a step to disable a rule. The target keeps its value and can be changed with `set` (for example, set `I_BrakeReleased` to FALSE while lowering to simulate a wire break of the confirmation signal).
  `"feedback": {"煞車放開": true}` enables the rule again; it starts from the present value of the target and follows from there. **The target of an enabled rule cannot be changed with `set`** (you get an error that tells you to disable the rule first).
  This prevents the scenario and the rule from overwriting each other.
- A PLC power cycle (`restart`) does not affect the device: enabled rules write the present feedback values back to their targets immediately after the restart.
- It works together with [7.3 fast-forward in long simulations](#73-long-simulations-timer-fast-forward): fast-forward only jumps to just before "the next feedback that is due", and the cycle in which it is due is executed normally. The result is exactly the same as with per-scan execution
  (the `brake_lift` scenario, about 2 h or 72,000 cycles, finishes in 0.02 s; per-scan execution with `--no-fast` takes about 5 s, with the same result). There is no fast-forward while a condition reads the `ET` of a running timer.

In **Table (表格)** mode on the **Test (測試)** tab, you can add, edit and delete rules directly under **🔌 Device feedback rules (🔌 設備回授規則)** below the step table (a wrong delay format is marked with a red frame); the rules stay in sync with the JSON.
Steps that disable / enable a rule show `🔌停` (disable) / `🔌啟` (enable) in the # column (edit them in JSON mode). After you run the scenario, the **Triggers (觸發)** column shows how many times each rule changed its target:

![Device feedback rules and scenario result: 15/15 PASS, 31 triggers](screenshots/e7/01_rules_and_result.png)

The `brake_lift` scenario has 15 steps. 3 of them inject faults: the brake does not release, wire break of the brake confirmation signal while lowering, wire break of the gripper sensor. It also covers an E-stop on the way up with the grip held, the return to the home position after a reset, and 2 h of standby.
All steps PASS and CASE coverage is 8/8. Programs with deliberate mistakes are all caught: driving the motor without waiting for the brake confirmation, no feedback timeout, releasing the workpiece on an alarm, raising without waiting for the grip confirmation, and also counting when the lift only returns to the home position.

The **Simulate (模擬)** tab uses the same rules (see the **Feedback (回授)** mark in the I/O panel, [7.1](#71-interactive-simulation)). In the waveform of a long batch run you can see how the feedback follows the outputs with a delay:

![Long batch run with device feedback rules](screenshots/e7/03_long_batch_feedback.png)

Command line: if there are feedback rules, `plc-st test` prints one more line with the trigger counts. `plc-st run --feedback rules.json` (a JSON list of rules, or a scenario file that contains `"feedback"`) applies the rules to the per-scan trace as well:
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
(In English: simulated 2 h 0 min 48 s, 72,478 scan cycles, of which fast-forward skipped 72,288 = 99.74%, run time 0.02 s; 4 device feedback rules, 31 triggers: brake released 13, at the bottom 6, at the top 8, gripper closed 4; CASE coverage 8/8 labels.)

Feedback rules are a **simplified device model** (the feedback follows with a delay). They make it possible to test logic that waits for feedback, times out or handles faults. They are not a physical simulation of the device:
you still have to confirm the real motion times, sensor bounce and mechanical travel on site.

---

## 9. Step 7: Export to vendor formats
<!-- zh:9 sha:42a5af291d -->

### 9.1 Export cards
<!-- zh:9.1 sha:0162302010 -->
When you open the **Export (匯出)** tab, it checks automatically whether the program can be exported to each format. Each card shows **Exportable (可匯出)** or **Not supported (不支援)** (with the reason), the number of **Dialect warnings (方言警告)**
(expand them and click one to jump to the line), the file size, and the **Download (下載)** and **Preview (預覽)** buttons.
Both the Export tab and the **Generate (產生)** tab show the notice "⚠ **Non-safety-rated control logic (非安全等級(Non-Safety-Rated)控制邏輯)**" at the bottom: the exported program cannot replace a safety PLC or a safety relay.
If the program has static check errors, the top of the page shows the number of errors and a **Show problems (看問題)** button. You can still download the file, but it will not compile in the vendor software either, so correct the errors first. A program with syntax errors cannot be exported.

**Scenario test status**: "Exportable" only means that the format can be produced, not that the program behaves correctly. The top of the page shows the scenario test status of the current program, and a reminder appears when you download. Neither of them **blocks the export**.

| Display | Meaning |
|---|---|
| ⚠ No scenario test result for the current program yet (目前的程式還沒有情境測試結果) | It has not been tested, or the page was reloaded (results are not kept). Press **Run scenario (執行情境)** to test it right on this page |
| ⚠ Scenario test result is out of date (情境測試結果已過期) | The program, the scenario, the vendor profile or the rack configuration (if the scenario uses engineering values or a wire break) was changed after the test. The message says which one |
| ✘ Scenario test failed (情境測試未通過) | Shows the number of mismatches and the first one. Correct the program before you put it on a machine |
| ✘ Scenario cannot be run (情境無法執行) | For example, the Test tab still contains the scenario of another program |
| ⚠ No output was checked (沒有檢查任何輸出) | No step has **Expected outputs (預期輸出)** and no invariant was really checked (for example, no steps, or every wait is 0); such a scenario always passes |
| ✔ Scenario test passed (情境測試通過) | Lists the number of steps, the invariants, the CASE coverage and the steps still to be completed. A test with the same scenario during generation or workspace verification also counts |

![Export tab: scenario test failed, export still possible](screenshots/qa45/02_export_failed.png)

![Export cards and PLCopen preview](screenshots/D2/10_export_cards.png)

| Card | File | How to import (summary; follow your actual software version) |
|---|---|---|
| PLCopen XML | `program.xml` | CODESYS / TwinCAT and others: import PLCopenXML. The output passes validation against the official TC6 v2.01 XSD |
| Siemens SCL | `program.scl` | TIA Portal: External source files → Add new external file → Generate blocks from source. If the program has direct addresses, the file header contains the PLC tag table. **If the PROGRAM has static variables or FB instances, the output is `FUNCTION_BLOCK "P_FB"` + instance DB `"P_DB"` + `ORGANIZATION_BLOCK "P"`** (an OB in TIA has no Static section; the OB only calls `"P_DB"();`, and in the watch table you use `"P_DB".variable`); `TON` → `TON_TIME`, `CTU` → `CTU_INT`; parameter names are added to standard functions (`LIMIT(MN := …, IN := …, MX := …)`, required by TIA), and function notation such as `EXPT(a, b)` and `ADD(a, b)` becomes `a ** b` and `a + b` |
| Rockwell L5X | `program.L5X` | Studio 5000: import the Program (the TargetType of the L5X is Program); a `FUNCTION_BLOCK` becomes an Add-On Instruction. **The first scan sets non-RETAIN variables back to their initial values**; for the reason see [9.2](#92-common-reasons-why-an-export-is-refused) |
| Mitsubishi GX Works3 | `program.txt` | Tag table (tab-separated, can be pasted) + ST body; you have to assign the devices manually |
| Omron Sysmac Studio | `program.txt` | Variable table (tab-separated) + ST body |
| Plain ST | `program.st` | Any IEC 61131-3 editor |

**Addresses from rack (位址依機架)** (E11 H5): if an S7-1200 rack is configured on the **Simulate (模擬)** tab (see [7.5](#75-rack-view-s7-1200)), the notice "🧩 Addresses from rack" appears at the top of the Export tab. It shows:
the cross-check of the program's `AT` addresses against the rack (✔ all on rack channels / ⚠ number of mismatches, click to jump to the line; same rules as `check --rack`), and the variables on analog channels with their ranges
(e.g. `AI_Level %IW128 · 插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %`; `插槽 4` = slot 4). If the vendor profile is not Siemens, it suggests switching the profile.
The addresses in the PLC tag table in the Siemens SCL file header are the `AT` addresses of the program. PLCopen / L5X / GX Works3 / Sysmac have no rack catalog, so the I/O addresses stay as written in the program.
The **TIA tag table (from rack) (TIA 標籤表(依機架))** button takes you directly to the Generate tab to export the PLC tag table with addresses from the rack (9.3).

![Export tab: notice Addresses from rack](screenshots/e11_h5/02_export_rack.png)

The actual results of the import into the vendor software have **not been confirmed on real hardware yet**. The hardware validation checklist is in `docs/hardware_validation_checklist.md` ([hardware validation checklist](hardware_validation_checklist.md)). It has 59 items, each with import steps, expected result and example files.
The recommended order for the S7-1200 is in section 0 of the checklist; HV-S13 is the combined multi-axis example, and HV-S14 checks whether the field assumption comments are kept. For Rockwell, do HV-R13 "power cycle while running" first.
Functions that exist only in the virtual PLC, such as CASE coverage, device feedback and long-run fast-forward, need no hardware validation; section 1.1 of the checklist explains one by one how they relate to real hardware.
`python tools/hw_pack.py -o hw_pack --zip` creates all files to import for every item of the checklist in one go (run it in the source code directory). It also adds the scenario results of the same programs on the virtual PLC (`hv_*_test.txt`) for comparison.

### 9.2 Common reasons why an export is refused
<!-- zh:9.2 sha:a60da0fb2c -->
- L5X does not support user-defined `FUNCTION`s (Logix has no user function that can be called inside an expression). Rewrite them as `FUNCTION_BLOCK`s.
- Programs with TOD/DATE/DT cannot be exported to L5X or GX Works3 (neither has a corresponding type); the card gives the reason.
- 64-bit types: GX Works3 has no `LINT` / `ULINT` / `LWORD`, and Logix only has `LINT`. Simply changing these variables to a shorter type would truncate the values, so the export is refused.
- `VAR_GLOBAL` is currently exported only to PLCopen (`<globalVars>`).
- FB instance arrays: L5X accepts only instance arrays of user-defined FBs with lower bound 0. Arrays of standard FBs (`ARRAY OF TON`) cannot be exported to L5X / GX Works3 / Sysmac (see [6.3](#63-function-block-instance-arrays-multiple-axes-pumps-stations)).
- Enumeration types: Sysmac refers to the members directly by name. If different enumerations have members with the same name (or a variable has the same name as a member), the export is refused with an explanation. All other formats can be exported (for the conversion see [6.2](#62-enumeration-types-enum)).

**Three differences between Rockwell and IEC (handled automatically during export, but you should know what happens)**
- **Tags keep their old values after a power loss**: Logix tags always keep the values they had before the power loss. In IEC only `RETAIN` variables do; all others go back to their initial values. Without special handling, a seal-in output would **restart by itself** when the power fails and returns while the machine is running.
  The exported `MainRoutine` therefore contains a block `IF S:FS THEN … END_IF;` (first scan) that sets non-`RETAIN` variables back to their initial values; an Add-On Instruction does the same in its `Prescan` routine.
  An FB instance that is declared as a whole with `VAR RETAIN` is not set back. If some instances of the same FB are retained and others are not, an AOI cannot do this: the export is refused and tells you what to change (declare the variables to keep as `VAR RETAIN` inside the FB, or split it into two FBs).
  Variables that are not handled automatically (`STRING` with an initial value, arrays with more than 256 elements, counters) are listed in the comment of that block. Keep this block, and confirm the behavior on real hardware with HV-R13.
- **Narrower types**: `UINT` / `UDINT` / `WORD` and others become signed `INT` / `DINT`, and `LREAL` becomes `REAL`. The card and `plc-st export` list the variables one by one. If a value could go out of range, change to a larger type first.
- **BOOL array lengths are multiples of 32**: `ARRAY[0..9] OF BOOL` is exported as `BOOL[32]`; the extra elements are not used.

### 9.3 I/O list → vendor tag tables
<!-- zh:9.3 sha:1f35d39e5e -->
Use **Export tag table (匯出標籤表)** on the **Requirements (需求輸入)** card of the **Generate (產生)** tab: select a format, then press **Download (下載)**. Notes are listed below it (in this example none of the 6 I/O points has an address, and the TIA export automatically assigns `%I0.0`…`%Q0.2`).

![TIA tag table export with notes](screenshots/D2/11_tag_export.png)

| Format | File | Description |
|---|---|---|
| Siemens TIA Portal | `tags_tia.xlsx` | PLC tag table (PLC tags → Import); I/O points without an address are assigned automatically |
| Rockwell Studio 5000 | Tag `.CSV` | Alias slot numbers can be added (`I=1,Q=2` → `Local:1:I.Data.n`) |
| Mitsubishi GX Works3 / Omron Sysmac | Tab-separated text | Can be pasted directly; the IEC address is written in the comment |
| CODESYS / TwinCAT | GVL | Keeps the `AT` addresses |

Line breaks in the comment of an I/O point (Alt+Enter in Excel) become spaces in the tag table, so every I/O point is always one row. For Studio 5000, the length of BOOL arrays is increased to a multiple of 32, and a note says so.

**Addressing (位址定址)** determines what `%QW2` in the I/O list means: word number 2 in IEC/CODESYS, byte 2 in Siemens S7. The default follows the current vendor profile.

**Addresses from rack (位址依機架)** (E11 H5): if a rack is configured (rack card on the **Simulate (模擬)** tab), there is an additional checkbox Addresses from rack below Export tag table (checked by default). For the TIA Portal tag table:
- **BOOL inputs / outputs** without an address are assigned in order to the free DI / DQ channels of the rack (CPU built-in → signal board → slots 2, 3…; the same as `plc-st hw assign`).
  They are no longer assigned to bytes that the CPU does not have (e.g. the CPU 1214C has only 14 DI points; from the 15th point on, assignment continues at `%I8.0` in slot 2);
- Inputs / outputs that cannot be assigned (not enough channels, or numeric points such as INT) are placed in `%M`, with the reason. For numeric points, the free analog channels of the rack are listed as well (enter `%IW` / `%QW` for analog points in the I/O list).
  Without a rack, such points are placed at addresses that do not exist, such as `%IW2`;
- For I/O points on an analog channel, the channel and range are added to the comment: `[插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %]` (`插槽 4` = slot 4);
- The addresses are cross-checked against the rack, and problems are listed in the notes with the prefix `hw:`. If the rack configuration has errors (e.g. overlapping addresses), the export is refused and the reasons are listed.

The other formats (Studio 5000 / GX Works3 / Sysmac / CODESYS) have no rack catalog. Their content does not change; only the first note says so. Uncheck the box to go back to the original automatic assignment.
For examples with an analog signal board, the built-in AQ of the CPU and an I/O list with IEC addressing, see [10.5](#105-export-with-rack-addresses-and-the-hardware-check-sheet).

![Generate tab: TIA tag table export with Addresses from rack](screenshots/e11_h5/01_tags_rack.png)

### 9.4 Checklist of field wiring assumptions (confirm before export)
<!-- zh:9.4 sha:bb7b9995ba -->
Programs often contain implicit wiring assumptions: is the stop button NO or NC, what cuts the power on an E-stop, is the sensor PNP or NPN and what does TRUE mean, how long is the dead time when the motor reverses, and so on.
If one of them is wrong, **the static check, the simulation and the scenario tests cannot find it** (the TRUE / FALSE values in the scenario are based on the same assumption). You can only confirm it on site.
The tool extracts these assumptions from the program comments and turns them into a checklist card with one checkbox per item on the **Generate (產生)** tab and the **Export (匯出)** tab.

**How to write assumptions**: following the system prompt, the LLM lists them in the file header in a fixed format (this is also recommended for handwritten programs):
```st
(* ASSUMPTIONS:
   - Stop push button is wired NC: stop = FALSE while pressed or when the wire is broken.
   - E-stop is cut by a safety relay; I_EStopOk = TRUE when the safety circuit is healthy.
*)
```
The tool also recognizes: single-line `(* Assumption: … *)` and `// ASSUME …`; the Chinese forms `(* 現場假設: … *)` / `(* 假設:… *)` (the Chinese keyword must be followed by a colon or be a heading on a line of its own;
`假設溫度過高則停機`, "if the temperature is too high, stop", does not count, because the word means "if" there); consecutive `//` comments; and an `Assumptions:` / `現場假設:` section in the description block of the file header
(it ends at an empty line, at another "label:" or at text that is not a list item; example: `examples/sop_conveyor.st`, lines 9–15). Each bullet `-`, `*`, `1.` or `(1)` starts a new item;
a following line with deeper indentation belongs to the same item. Repeated items are listed only once.

**The checklist card**: on the Generate tab it appears below the **LLM generation (LLM 產生)** card when generation is finished (or when the program contains assumptions); on the Export tab it is above the export cards. Both places share the same checkmarks.
Each item has a checkbox, the text of the assumption and "line N" (第 N 行; click it to jump to the line). The top right corner shows "n / total **Confirmed (已確認)**", e.g. "0 / 6 Confirmed" (0 / 6 已確認).

![Export tab: checklist of field assumptions and notice on the export cards](screenshots/e10/02_export_unconfirmed.png)

- **Not all confirmed**: the checklist card shows "⚠ n items not confirmed yet — we recommend confirming all of them before you export (export is not blocked)" (⚠ 尚有 n 項未確認 — 建議全部確認後再匯出(不阻擋匯出)). Every exportable card shows a notice as well.
  **Download (下載)** works as usual and shows a warning message as a reminder. When all items are checked, the card turns green and the notices disappear.
- **The checkmarks are remembered per program** (only in this browser, `plcst.asm`; **Settings → UI memory → Clear memory (設定 → 介面記憶 → 清除記憶)** deletes them too; they are **not** a formal sign-off record):

| Change in the program | Checkmarks |
|---|---|
| Only comments, formatting or upper/lower case of identifiers | Kept |
| The text of one assumption | Only this item must be confirmed again |
| The program logic (any statement, declaration or constant) | **All items must be confirmed again** (the program may no longer match the original wiring) |
| Changed back to the original program | The original checkmarks come back |

- **No assumption comments**: the Export tab shows **None listed (未列出)** and a hint on how to write them (the Generate tab shows this too if you have generated a program). None listed does not mean that there are no assumptions. You still have to confirm the wiring before you go to the machine.
- **The exported files contain the assumptions as well**: the PLCopen / SCL / L5X / GX Works3 / Sysmac outputs do not keep the comments in the file header (PLCopen / L5X / GX Works3 / Sysmac do not keep the comments in the declaration section either).
  On export, the assumptions from these places are therefore collected in one comment `(* ASSUMPTIONS (field wiring / electrical; confirm on site before commissioning): … *)`
  at the start of the PROGRAM body, so you see them when you open the program in the engineering software. Assumption comments inside the body are kept as they are and are not repeated. The export of a program without assumptions does not change.
  Whether this comment (and the Chinese text in it) is kept completely after the import into TIA Portal / Studio 5000 is **pending hardware validation**: hardware validation checklist HV-S14 (SCL), HV-R12 (L5X).

![Example sop_conveyor.st: the field assumptions section in the file header with 6 items](screenshots/e10/05_sop_conveyor_export.png)

Command line: `plc-st assumptions prog.st` lists the assumptions (`--json` gives JSON output). If the program has assumptions, `plc-st export` prints a reminder on stderr (see [section 13](#13-complete-command-line-workflow)).

---

## 10. Choosing the CPU and modules (S7-1200)
<!-- zh:10 sha:5530f1c73d -->

This chapter uses a **new example** to go through "what the real PLC looks like" from the beginning: choose the CPU and modules → address assignment and cross-check → rack LEDs follow the simulation →
analog scaling and scenarios → export with rack addresses and the hardware check sheet. The full description of each function is in [7.5 Rack view](#75-rack-view-s7-1200),
[7.6 Analog module scaling](#76-analog-module-scaling-raw-values--engineering-values-wire-break-and-over-range), [9.1](#91-export-cards) / [9.3](#93-io-list--vendor-tag-tables) and
[section 13](#13-complete-command-line-workflow); this chapter only puts them together. At present, only the **Siemens S7-1200** has a hardware catalog (13 CPUs, 18 signal modules (SM), 9 signal boards (SB);
`plc-st hw list` lists them). The catalog figures are taken from the S7-1200 system manual and are **all pending hardware validation** (hardware validation checklist HV-S11 for addresses, HV-S12 for analog).

The example is a **heated mixing tank** written for this project (`examples/rack/mixer_1215c/`). It deliberately does not use the demo rack, but a CPU 1215C + signal board + mixed digital module:

| File | Contents |
|---|---|
| `examples/rack/mixer_1215c/rack.json` | Rack configuration: CPU 1215C DC/DC/DC + signal board SB 1231 AI1 + slot 2 SM 1223 DI8/DQ8, analog ranges and engineering values |
| `examples/rack/mixer_1215c/mixer.csv` | I/O list (11 points, addresses filled in to match the rack) |
| `examples/rack/mixer_1215c/mixer_mistakes.csv` | I/O list with 4 deliberate mistakes (to practice the cross-check) |
| `examples/rack/mixer_1215c/mixer.st` | Program: start / stop, lid interlock, heating hysteresis, stop on overtemperature and analog fault, agitator speed command |
| `examples/rack/mixer_1215c/mixer.scenario.json` | Scenario with 17 steps (engineering values, mA / V, underflow, overflow) |

| I/O point | Address | Connected to | Description |
|---|---|---|---|
| I_StartPB / I_StopOk / I_EStopOk / I_AgitatorFb | %I0.0–%I0.3 | CPU built-in DI | Start (NO), stop (NC), E-stop circuit OK, agitator contactor feedback |
| I_LidClosed | %I8.0 | Slot 2 SM 1223 DI.0 | Tank lid closed |
| Q_Agitator | %Q0.0 | CPU built-in DQ | Agitator motor |
| Q_Heater / Q_AlarmLamp | %Q8.0 / %Q8.1 | Slot 2 SM 1223 DQ.0 / DQ.1 | Heater, alarm lamp |
| AI_Temp | %IW64 | CPU built-in AI0 (0–10 V) | Tank temperature 0…150 °C |
| AI_Flow | %IW80 | Signal board SB 1231 AI1 (0–20 mA) | Circulation flow 0…20 m³/h |
| AQ_Speed | %QW64 | CPU built-in AQ0 (0–20 mA) | Speed command for the agitator VFD 0…1500 rpm |

### 10.1 Choose the CPU and modules
<!-- zh:10.1 sha:ae3afa32d7 -->
On the **Simulate (模擬)** tab, go to the **Rack (S7-1200) (機架(S7-1200))** card and press **Configure rack (設定機架)**:

1. **CPU (slot 1) (CPU(插槽 1))**: the 13 CPUs are grouped by series, and each option shows the built-in I/O (e.g. `CPU 1215C DC/DC/DC · DI14 DQ10 AI2 AQ2`).
   The signal board and the slots are disabled until you have selected a CPU. When you choose a CPU, first check whether it has enough built-in I/O: **only the 1215C / 1217C have built-in analog outputs (AQ)**.
   The CPU also determines how many signal modules you can add (none for the 1211C, at most 2 for the 1212C, 8 for the others); slots beyond this number are disabled automatically.
2. **Signal board (SB) (訊號板 SB)**: it is mounted on the front of the CPU and **does not use a slot**. It is suitable when you need only 1–4 more points (in this example the SB 1231 AI1 adds 1 analog input).
3. **Slots 2–9 (插槽 2–9)**: install the signal modules from slot 2 to the right **without gaps** (physically, bus connectors join one module to the next). A gap gives the warning "slot 3 is empty" (插槽 3 空著).
   In this example, slot 2 = SM 1223 DI8/DQ8 (mixed digital module with 8 inputs and 8 outputs).

The rack is drawn immediately after your selection (the signal board sits on the front of the CPU). Below the modules you see the **TIA Portal default addresses**. The bottom of the card shows "✔ **Configuration valid (組態可安裝)**", the channel totals
(here DI 22 · DQ 18 · AI 3 · AQ 2) and the **load on the 5 V backplane bus** (200 / 1600 mA; it is an error if the load is higher than the current the CPU can supply).
If the vendor profile is not `siemens-s7-1200`, the addresses are shown with IEC word numbers, together with the button **Switch to siemens-s7-1200 (切換為 siemens-s7-1200)**. Just press it (from then on, check, simulation and export all use S7 byte addressing).

![CPU 1215C + SB 1231 AI1 + SM 1223 DI8/DQ8 built from the drop-down lists: default addresses below the modules, 5 V bus 200 / 1600 mA](screenshots/e11_h6/01_config_dropdowns.png)

The browser remembers the configuration. Expand **Configuration JSON (組態 JSON)** to paste a configuration file directly, or use **Download rack.json (下載 rack.json)** for the command line (the file format is the same). To look up the catalog on the command line:
```
plc-st hw show "CPU 1215C DC/DC/DC"
plc-st hw show "SB 1231 AI1"
```
`hw show` lists the I/O of the CPU / module, the default addresses and their basis (手冊 = manual, 推定 = inferred), the selectable analog ranges, the 5 V load and the dimensions. All addresses in this example are figures from the **manual**
(CPU built-in I/O %I0.0 / %Q0.0 / %IW64 / %QW64, signal board %IW80, slot 2 %I8.0 / %Q8.0). Slots from 3 on and analog signal modules are **inferred**, pending hardware validation HV-S11.

### 10.2 Address assignment and cross-check
<!-- zh:10.2 sha:a0518e06e5 -->
Fill in the address column of the I/O list according to the address ranges below the modules. You can also **leave it empty** and have the addresses assigned automatically when you export the TIA tag table with **Addresses from rack (位址依機架)** checked (10.5),
or write them back to the I/O list with `plc-st hw assign`. When the addresses are filled in, **channels with a bound variable have a green LED** on the rack, and the **cross-check list** at the bottom of the card shows address problems.

On the **Generate (產生)** tab, upload `mixer_mistakes.csv`, which contains deliberate mistakes, and go back to the **Simulate (模擬)** tab:

| I/O list | Wrong address | Cross-check message | Change to |
|---|---|---|---|
| Line 6 I_LidClosed | `%I1.6` | Channel does not exist: the CPU 1215C has only 14 built-in DI points (%I0.0–%I1.5) | `%I8.0` (SM 1223) |
| Line 8 Q_Heater | `%Q0.0` | On the same channel as Q_Agitator (line 7) (the LED has an additional yellow frame) | `%Q8.0` |
| Line 10 AI_Temp | `%IW65` | Not aligned with the built-in analog channels of the CPU: each analog channel is one 16-bit word (%IW64, %IW66) | `%IW64` |
| Line 11 AI_Flow | `%IW82` | Not on any module of the rack: on real hardware this input would never change (the signal board SB 1231 AI1 only has %IW80) | `%IW80` |

The badge in the card title also shows the number of warnings: "**Bound 7 / 45 · ⚠ 4**" (已綁定 7 / 45 · ⚠ 4) in yellow. Click "I/O list line 11" (點位表第 11 行) in the list to go to the Generate tab with that line selected.

![Cross-check: four kinds of address errors, yellow frame around the LED of a shared channel, badge "Bound 7 / 45 · ⚠ 4"](screenshots/e11_h6/02_cross_check.png)

With the correct `mixer.csv` you see "✔ All I/O addresses in the I/O list and the program are on rack channels" (✔ 點位表與程式的 I/O 位址都在機架的通道上) and the badge "Bound 11 / 45" (已綁定 11 / 45) in green. Next, load
`mixer.st` on the **Code (程式碼)** tab (the declarations were generated with `plc-st tags mixer.csv`, so `AT %I0.0` and the other addresses are the same as in the I/O list). In the channel table (expand **Channel table (通道表)**), the source of every row is
"I/O list N · program M" (點位表 N · 程式 M). If an address in the I/O list and in the program is different, or a declaration has no `AT`, the list contains an additional group **I/O list ↔ program (點位表 ↔ 程式)**.

- **I/O list with IEC addressing**: if you are used to the CODESYS notation (`%IW40` = word number 40 = byte 80), set the vendor profile to `iec` / `codesys`.
  The rack is then compared by IEC word number (below the modules you see `SB AI %IW40` and, for the CPU, `AQ %QW32`), and 11 channels are bound as before. When you export the TIA tag table,
  **Addressing (位址定址)** follows the profile: `%IW40` becomes the TIA address `%IW80`, with a note for every address. The result is exactly the same as with the I/O list in S7 notation.
- If the program has a **syntax error**, only the bindings of the I/O list are shown. If the I/O list has a **format error**, correct it first in the **I/O preview (點位預覽)** on the Generate tab.

Command line (I/O list with deliberate mistakes, AT addresses of the program):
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
(In English: configuration check, no problems; 11 I/O points, 11 I/O addresses, 0 BOOL inputs / outputs without an address; cross-check, 4 warnings. These are the messages of the table above.)

The first part of the `hw check` output is the rack summary (address range and basis for each position, analog ranges, 5 V bus). If the I/O list uses IEC addressing, add `--addressing iec`.
`check --rack` does the same check for the `AT` addresses of the program (`hw:` warnings). This example has 0 `hw:` warnings (the TIA `dialect:` notes say that the SCL export moves the addresses to the PLC tag table).

### 10.3 Rack LEDs follow the simulation
<!-- zh:10.3 sha:734265f7a7 -->
Press **Single scan (單步)** or **Run (執行)** to start the interactive simulation. The LEDs now mean **on = TRUE** (bound channels have an additional light gray frame), and the top of the card shows "Paused · cycle …" (暫停 · 週期 …):

1. **Click an input LED = operate the switch in the I/O panel**: click DI.1 (NC stop button = TRUE), DI.2 (E-stop circuit OK) and DI.3 (agitator feedback) on the CPU and
   **DI.0 (lid closed) on the SM 1223**. LEDs with a pending write get a blinking amber frame; the change takes effect in the next scan cycle.
2. In the **Analog input simulation (類比輸入模擬)** row below the rack, enter the tank temperature **25 °C** and the flow **5 m³/h** (they are converted and written as the raw values 4608 / 6912).
3. Click DI.0 (start) → Single scan → click DI.0 again to release it: **agitator (CPU DQ.0)** and **heater (SM 1223 DQ.0)** light up. The readout chip of the built-in AQ0
   shows `16589 900.0 rpm` (hover over it: raw value 16589 → 12.00 mA · 900.0 rpm).

![Interactive simulation: the LEDs of the CPU and the SM 1223 follow the variables, the readout chips show tank temperature 25 °C / speed 900 rpm / flow 5 m³/h, with the analog input simulation row below](screenshots/e11_h6/04_live.png)

The output LEDs are controlled by the program and cannot be clicked. RUN/STOP is green = running, yellow = paused; the ERROR LED is red on a runtime error. The LEDs follow only the `AT` variables declared in the **program**
(variables that exist only in the I/O list have no simulated value and get a gray dashed frame). After a batch run, move the cursor over the waveform to replay the LEDs of that cycle (see 7.5).

### 10.4 Analog scaling and scenarios
<!-- zh:10.4 sha:e4ecee1041 -->
**Range (量程)**: a configuration built from the drop-down lists has no `analog` yet. Each analog channel then uses the **first range in the catalog** (the default when you add the module in TIA Portal, marked **Default (預設)**):
built-in AI of the CPU 0–10 V, built-in AQ of the CPU 0–20 mA, but the **SB 1231 AI1 is ±10V**. The flow meter in this example is 0–20 mA, so you have to change the range:
expand **Channel table (通道表)** → in the Range drop-down list of the signal board AI.0, select **0-20mA** (it is written to `sb.analog` in the configuration). Set the **engineering values** (°C, m³/h, rpm) in the configuration JSON:
expand **Configuration JSON (組態 JSON)** and paste `examples/rack/mixer_1215c/rack.json`, or add the following in the corresponding places:
```json
"cpu": {"model": "CPU 1215C DC/DC/DC", "analog": {
  "AI.0": {"range": "0-10V", "scale": [0, 150], "unit": "°C", "note": "tank temperature transmitter 0–10 V"},
  "AQ.0": {"range": "0-20mA", "scale": [0, 1500], "unit": "rpm", "note": "speed command for the agitator VFD"}}},
"sb": {"model": "SB 1231 AI1", "analog": {
  "AI.0": {"range": "0-20mA", "scale": [0, 20], "unit": "m³/h", "note": "circulation flow meter 0–20 mA (no wire break detection)"}}}
```
`scale` = the engineering values that correspond to the rated range (0…27648), the same as `NORM_X` + `SCALE_X` in S7. The channel table and the readout chips immediately show "→ 0…150 °C" and so on.

![Ranges and engineering values: the readout chips show the range, 11 channels are bound](screenshots/e11_h6/03_bound_ranges.png)

The **Analog input simulation (類比輸入模擬)** row offers different fault buttons depending on the range. The built-in 0–10 V inputs of the CPU **do not support negative values** (range 0…176.4 °C, only **Overflow (上溢)**).
The signal board with 0–20 mA has Overflow and **Underflow (下溢)**, but **no** button for **Wire break (斷線)**: with 0–20 mA, 0 mA is still a valid reading, so if the wire breaks you simply read 0
(to detect a wire break, use a 4–20 mA transmitter and a module with a 4–20 mA range, e.g. SM 1231 AI4, see 7.6). Press Underflow (-32768) for the flow meter → **Single scan (單步)**:
the readout chip of the signal board shows Underflow in a red frame, the program stops the machine in the same scan cycle, and the alarm lamp (SM 1223 DQ.1) lights up. The signal board and the built-in analog channels of the CPU have **no channel LEDs and no DIAG LED**;
the fault is shown only on the readout chip and in the simulation row (how the real hardware indicates it is pending HV-S12).

![Underflow of the flow meter: red frame around the signal board value, agitator and heater stopped, alarm lamp on](screenshots/e11_h6/05_underflow.png)

**Scenario** (on the **Test (測試)** tab, select `mixer.scenario.json` with **Load scenario JSON file (載入情境 JSON 檔)** → run it → `PASS · 17/17 步驟 · 37 項檢查`, i.e. 17/17 steps, 37 checks):
- For analog inputs you can write an engineering value `{"eng": 25}`, a signal value `{"V": 3.8}` / `{"mA": 1}`, or `"underflow"` / `"overflow"`. For outputs, compare with `{"eng": 900}`
  (the default tolerance is 0.5% of the rated range) or `{"mA": 12, "tol": 0.01}`.
- The ranges are written in `"analog"` at the top level of the scenario. **If you delete `analog`, they are taken from the rack configuration** (on the Test tab automatically if there is a rack, on the command line with `--rack`; if both exist, the scenario has priority).
- If a value does not match, the actual value is shown together with the signal value and the engineering value. Example, expected 800 rpm → `expected {"eng":800} got "16589(12 mA · 900 rpm)"`.
- We recommend declaring analog variables as `INT`. If they are declared as `WORD` / `UINT`, negative raw values (undershoot, wire break) are interpreted from the same 16-bit word, so the scenario and the rack show the same result.
- If the rack configuration given with `--rack` contains errors (for example a wrong range), the scenario is not run and the errors are listed first. If the address of a variable is not on an analog channel of the rack, the message states the address.
- **Quantization error of the conversion**: 60 °C converted to a raw value is 11059, and the program converts this back to 59.9989 °C (< 60). The scenario therefore uses **61 °C** to test "stop heating at ≥ 60 °C".
  Keep this in mind when you compare at a limit value (or use hysteresis / a tolerance in the program).

```
plc-st test examples/rack/mixer_1215c/mixer.st examples/rack/mixer_1215c/mixer.scenario.json --rack examples/rack/mixer_1215c/rack.json
```
```text
類比通道:AI_Temp 0-10V(0…27648 = 0…10 V) → 0…150 °C;AI_Flow 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h;AQ_Speed 0-20mA(0…27648 = 0…20 mA) → 0…1500 rpm
PASS
```
(`類比通道` = analog channels.)

### 10.5 Export with rack addresses and the hardware check sheet
<!-- zh:10.5 sha:75f0ff63d3 -->
- **TIA tag table** (**Generate (產生)** tab → **Export tag table (匯出標籤表)**, select Siemens TIA Portal; **Addresses from rack (位址依機架)** is checked by default, see 9.3): the channel and range are added to the comment of analog points,
  e.g. `AI_Flow` → `[訊號板 SB 1231 AI1 AI.0 · 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h]` (`訊號板` = signal board). BOOL points without an address are assigned in order to the free channels of
  **CPU built-in → signal board → slot 2…** (if you delete the BOOL addresses in `mixer.csv` and export again: 5 inputs = %I0.0–%I0.4, 3 outputs = %Q0.0–%Q0.2;
  for points that must be connected to the SM 1223, enter the address in the I/O list yourself).

![TIA tag table export with Addresses from rack: BOOL points assigned to built-in CPU channels, 3 analog points with their range](screenshots/e11_h6/07_tags_rack.png)

- "🧩 Addresses from rack" at the top of the **Export (匯出)** tab: comparison of the program's `AT` addresses with the rack (here "✔ All 11 I/O addresses are on rack channels" (✔ 11 個 I/O 位址都在機架通道上)) and the list of analog channels.
  **TIA tag table (from rack) (TIA 標籤表(依機架))** takes you back to the Generate tab with one click for the export. The addresses in the PLC tag table in the header of the Siemens SCL export are the `AT` addresses of the program.

![Export tab: ranges of the CPU built-in AI / signal board AI / CPU built-in AQ](screenshots/e11_h6/08_export_rack.png)

- **Hardware check sheet**: press **Download rack.json (下載 rack.json)**, then use `plc-st hw sheet` to create a check sheet in Markdown. For HV-S11, it contains the expected addresses of every module and an empty "actual address" column.
  For HV-S12, it contains the test points of every analog channel (rated lower limit / midpoint / upper limit, overshoot, overflow, undershoot / underflow of 0–20 mA inputs, negative voltage at the built-in AI of the CPU,
  "-1000 → 0 mA (limited to 0)" for the built-in AQ of the CPU) and the expected raw values. Fill it in line by line at the real hardware.

```
plc-st tags examples/rack/mixer_1215c/mixer.csv --format tia --rack examples/rack/mixer_1215c/rack.json -o tags_tia.xlsx
plc-st hw sheet examples/rack/mixer_1215c/rack.json -o hw_sheet.md
```

**Order of work before you go to the machine** (compare with `docs/hardware_validation_checklist.md`): in the TIA Portal device view, insert the same CPU, signal board and modules as in `rack.json`
(do not change the addresses manually) → the addresses in the device overview must match the check sheet (HV-S11; if they differ, write the actual start address to `start` in the configuration and run `plc-st hw check` again) →
set every analog channel to the range in the configuration → import the TIA tag table and the SCL → check the analog readings and engineering values in a watch table (HV-S12) → confirm the wiring item by item against the **field assumptions** in the program header (9.4).
The virtual PLC and the rack drawing are development aids, and **this program is not safety-rated control logic**: on an E-stop and on overtemperature of the heater, the power must be cut by a hardwired safety circuit / an independent overtemperature protection device.

---

## 11. RAG document library
<!-- zh:11 sha:109a05ea81 -->

Add equipment manuals, company programming standards and library documentation to the index. If you check **Use RAG retrieval (使用 RAG 文件檢索)** when you generate, the LLM bases the program primarily on the content of these documents and is less likely to invent functions that do not exist.

On the **Documents (文件)** tab:
1. Select the embedder: `TF-IDF` (offline, default), `hash` vectors (offline), or Ollama / OpenAI / Gemini embeddings (need an API key or a local service).
2. Select files (`.txt .md .st .csv .json .docx .pdf`) → **Add to index (加入索引)**.
3. Use **Retrieval test (檢索測試)** to confirm that the passages you want are found.

You can select several files at once. If a file cannot be read (damaged Word file, scanned PDF, empty file), the reason is shown and the other files are added as usual. Text files can be UTF-8, UTF-16 or Big5;
save old `.doc` files as `.docx`. A single file can have up to 37 MB; above this limit the page shows the size of the file: split it into several smaller files. When you index a whole folder on the command line, files that cannot be read are skipped and listed in the same way.

![RAG document library](screenshots/D2/12_rag.png)

After you add files, the **indexed documents** and the number of chunks of each one are listed below the buttons (after a page reload they are read back from the server). The retrieval result shows only the about 240 characters of each chunk that are most relevant to the query (… marks text that is left out before and after).
The index of the Web UI is kept in the memory of the server and is lost when the server restarts. For permanent use, create an index file on the command line (`plc-st index`, see section 13).

### 11.1 Sample plant SOPs (one-click load)
<!-- zh:11.1 sha:0496a7bbbd -->
If you have no documents at hand yet, press **Load example plant SOPs (載入範例廠內 SOP)** to add the two supplied sample documents to the index (offline TF-IDF is sufficient; if you press it again, they are not added twice).
The retrieval result of the first example query then appears automatically:

![Load example plant SOPs: 2 indexed documents, example query chips and the retrieval result](screenshots/e9/04_rag_sample_loaded.png)

- The two documents are **fictitious samples written for this project** ("Example plant"; they do not correspond to any real plant):
  `SOP-PLC-01_程式撰寫規範.md` (programming standard: naming rules, E-stop and safety inputs, timers called outside the branches, alarm latching and reset, state machines, 4–20 mA wire break) and
  `SOP-CV-02_二號輸送線啟停.md` (starting and stopping conveyor line 2: 3 s start warning, downstream starts first, upstream stops first, E-stop / overload / 5 s material jam). The source files are in `examples/docs/sop/`.
- Click one of the **Example queries (範例查詢)** chips below **Retrieval test (檢索測試)** (e.g. "How long may the jam photo-eye be blocked before the line stops?" (堵料光電遮斷多久要停機?)) to run the query and see which passage RAG retrieves.
- The card **Try it: generate from the example SOPs (試用:依範例 SOP 產生程式)** appears. Press **Fill in the example data and enable RAG (填入範例需求、點位表與情境,勾選 RAG)** → the **Generate (產生)** tab is filled in with the requirement (it only says "write the program for conveyor line 2 according to SOP-PLC-01 /
  SOP-CV-02" and **does not contain any times or conditions**) and the I/O list (8 inputs / 6 outputs). The **Test (測試)** tab gets a scenario written according to the SOPs
  (27 steps, 4 invariants, using only the I/O in the I/O list), and **Use RAG retrieval (使用 RAG 文件檢索)** and **Verify and repair with the Test tab scenario (以「測試」頁情境驗證並修正)** are checked (if you have already changed the requirement / I/O list / scenario, you are asked first).
  Select an LLM on the **Settings (設定)** tab, then press **Generate ST (產生 ST)**: the scenario only passes if the LLM takes the times and the rules for abnormal situations from the SOPs.
- The reference solution `examples/sop_conveyor.st` gives **PASS 27/27 · CASE 100%** on the Test tab. The scenario catches code that violates the SOPs (wrong start order, no start warning,
  everything stops at the same time, alarm not latched, reset possible although the jam photo-eye is still blocked, wrong jam time, and so on).
- To use your own standards, press **Clear index (清空)** and add the documents of your plant. The samples only demonstrate the workflow.

Command line:
```
plc-st index --sample -o sop.idx.json
plc-st search sop.idx.json "堵料光電遮斷多久要停機?" --top-k 1
plc-st generate @examples/sop_conveyor.req.txt --tags examples/sop_conveyor.csv --index sop.idx.json --provider openai -o conveyor.st
plc-st test conveyor.st examples/sop_conveyor.scenario.json
```
(`index --sample` uses the same samples, which are installed with the package, so it also works in the pip version. You can combine it with the path of your own documents: `plc-st index my_docs --sample -o idx.json`.)

---

## 12. Phones, tablets and wide screens
<!-- zh:12 sha:5278601a57 -->

- If the width is ≤ 820px, the navigation bar is at the bottom, and **Code (程式碼)** and the other tabs are shown one at a time. Tap an entry in the problem list to switch to the editor and jump to the position.
- If the scenario table is narrower than 500px (on a phone, or when you make the right column narrow), each step is shown vertically: name, set inputs (設定輸入), wait (等待) and expected outputs (預期輸出) on one line each (see the picture below).
- If the width is ≥ 1600px, you can press **Split view (雙頁籤)** in the top bar to show two tabs on the right side at the same time (e.g. **Simulate (模擬)** for the waveform + **Test (測試)** to run the scenario). Choose the right column with the drop-down list above it, with `Shift`+click on a tab,
  or with `Alt`+`Shift`+`0`~`6`. **Swap (對調)** exchanges the two columns. If the window becomes narrower, the UI returns to a single tab automatically.

![Split view (1920 px): left column Simulate with the rack LEDs and pinned waveforms of the multi-axis example on the way up (batch replay); right column Test with 21 device feedback rules, PASS 38/38, CASE 14/14](screenshots/f1b/02_dual_sim_test.png)

<img src="screenshots/D2/13_mobile_test.png" alt="Scenario test on a phone" width="300">

---

## 13. Complete command-line workflow
<!-- zh:13 sha:743d8ea431 -->

This section goes through the same example on the command line (the outputs below are actual results). First copy the files of BM-02 to your working folder:
```
cp plc_st/benchmark_tasks/02_fwd_rev_interlock/requirement.md req.md
cp plc_st/benchmark_tasks/02_fwd_rev_interlock/points.csv points.csv
cp plc_st/benchmark_tasks/02_fwd_rev_interlock/scenario.json scenario.json
```
(In the pip version, the benchmark suite is in `benchmark_tasks/` below the folder that `python -c "import plc_st, os; print(os.path.dirname(plc_st.__file__))"` prints.)

**I/O list → VAR declarations**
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

**Generate** (`@file` means that the requirement is read from a file; `--scenario` includes the scenario in the repair; without an API key you can try the workflow with `--provider mock` first)
```
plc-st generate @req.md --tags points.csv --provider mock -o mock.st
plc-st generate @req.md --tags points.csv --provider openai --model gpt-5.4-mini --scenario scenario.json -o main.st
plc-st generate @req.md --tags points.csv --provider claude --index docs.idx.json --top-k 4 -o main.st
plc-st generate @req.md --tags points.csv --provider claude --max-tokens 16000 -o main.st
plc-st generate @req.md --tags points.csv --provider openai --model gpt-5.4-mini --profile rockwell --price 0.25,2 -o main.st
```
After generation, the static check (`check`) runs automatically. If there were repairs, `info: auto-repair used 1 round(s)` is printed. `--profile` determines which platform rules are included in the prompt (see [5.1](#51-platform-rules-by-vendor-profile)).
At the end of every run, the token usage reported by the service is printed; with `--price input,output` (USD per million tokens) the cost is estimated as well (see [5.2](#52-token-usage-and-cost-estimate)). If the response is truncated,
`error: LLM response truncated (stop_reason=max_tokens; …)` is printed; increase the limit with `--max-tokens` (`eval` has an option with the same name).

**Static check** (exit 1 if there are errors; warnings do not affect the exit code)
```
plc-st check main.st
plc-st check main.st --profile rockwell
```
```
warning: line 13: dialect: Logix has no IEC TOF block; use an FBD_TIMER tag with the TOFR instruction
warning: line 16: dialect: Logix has no T# literal; use DINT milliseconds
```

**Simulate** (outputs a CSV with one line per scan cycle; `--at cycle:variable=value` sets an input in the given cycle, `--trace` writes to a file)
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

**Scenario test** (mismatches are listed as FAIL with exit 1, so you can use it in CI; if the program has a CASE, the CASE state coverage is printed as well; for `--require-coverage` see [8.4](#84-case-state-coverage))
```
plc-st test main.st scenario.json
```
```
PASS
```

**Export**
```
plc-st export main.st --format plcopen --validate -o main.xml
plc-st export main.st --format scl -o main.scl
plc-st export main.st --format l5x -o main.L5X
```
```
schema: OK (PLCopen TC6 v2.01)
```
`--format`: `plcopen`, `scl`, `l5x`, `gxworks`, `sysmac`, `st`. `--validate` needs lxml (`pip install ".[xsd]"`).
Points to note for the target vendor (narrower types, code that has to be rewritten) are printed on stderr as `warning: line n: …`; they are the same as the **Dialect warnings (方言警告)** on the export cards. Programs with syntax errors are not exported.

**Field assumptions** (see [9.4](#94-checklist-of-field-wiring-assumptions-confirm-before-export))
```
plc-st assumptions examples/sop_conveyor.st
```
```
現場電氣 / 接線假設 6 項(上機前請逐項到現場確認接線與設定):
  [ ] 第 10 行  啟動、復歸按鈕為常開(NO)接點:按下 = TRUE
  [ ] 第 11 行  停止按鈕為常閉(NC)接線:未按 = TRUE,按下或斷線 = FALSE → 全線依序停止
  ...
```
(In English: 6 field wiring assumptions; before you go to the machine, confirm the wiring and settings on site item by item. Line 10: start and reset buttons are NO contacts, pressed = TRUE.
Line 11: stop button is wired NC, not pressed = TRUE, pressed or wire break = FALSE → the whole line stops in sequence.)

`--json` outputs `items` (text / line / key), `logic` and `count`. If the program has assumptions, `plc-st export` prints this on stderr:
`info: 程式列出 6 項現場電氣 / 接線假設,匯入實機前請逐項確認(plc-st assumptions …)` ("the program lists 6 field wiring assumptions; confirm them one by one before you import it into real hardware"). This does not affect the output or the exit code.

**Tag tables**
```
plc-st tags points.csv --format tia -o tags.xlsx
plc-st tags points.csv --format logix --logix-slots I=1,Q=2 -o tags.csv
```
```
warning: fwd_btn: 點位表未指定位址,自動配置 %I0.0
...
wrote tags.xlsx (2042 bytes, 6 warnings)
```
(The warning says: no address in the I/O list, `%I0.0` was assigned automatically.)

**Multi-POU workspace** (see [5.3](#53-multi-pou-workspace-generate-and-verify-fbs-first-then-assemble-the-main-program))
```
plc-st workspace examples/workspace/tank_ws.json -o tank.st
plc-st test examples/workspace/fb_valve.st examples/workspace/fb_valve.unit.json --pou FB_Valve
plc-st merge main.st fb_valve.st types.st -o all.st
```

**RAG index**
```
plc-st index examples/docs -o docs.idx.json
plc-st search docs.idx.json "TON 計時器" --top-k 1
plc-st index --sample -o sop.idx.json
```
(`--sample` adds the sample plant SOPs that are installed with the package, see [11.1](#111-sample-plant-sops-one-click-load).)

**S7-1200 hardware catalog** (order numbers, number of points, default addresses and analog ranges of the CPUs, signal modules (SM) and signal boards (SB); the figures are taken from the Siemens system manual, with table numbers, and are **pending hardware validation**)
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
(In English: `訂貨號` = order number; type: signal module (SM); I/O: 4 analog inputs (AI). Default address in slot 3, assigned automatically by TIA Portal, can be changed in the device configuration: 4 AI points, 8 bytes, inferred.
Analog input ranges, one setting for every 2 channels: 4-20mA with overshoot up to 32511 (22.81 mA) and undershoot down to -4864 (1.185 mA); a value below -4864 means a wire break.)

You can write the model as a short code, full name or order number (upper/lower case and spaces do not matter, `Relay` = `RLY`; for a CPU you have to include the version: `1214C` lists 3 candidates). The basis (依據) of a default address:
**manual (手冊)** = stated directly in a figure or table of the manual (CPU built-in I/O, signal board, digital module in slot 2); **inferred (推定)** = inferred from the pattern "4 bytes digital, 16 bytes analog" for each position
(slots 3–9 and analog modules); you have to confirm it in the device overview of TIA Portal. For the complete catalog and the analog value tables see `docs/hardware_catalog.md`.

**Rack configuration, address assignment and I/O list cross-check** (E11 H2; at present there is only an S7-1200 catalog, for other vendors there is still only a text description; the rack view of the Web UI was added in H3;
for a complete example from the selection of the hardware to the export see [section 10](#10-choosing-the-cpu-and-modules-s7-1200))

The rack configuration is a JSON file that states the CPU, the signal board and the module in every slot (write the models as in `hw show`: short code, name or order number):
```json
{"name": "示範機架(原型組合)", "cpu": "CPU 1214C DC/DC/DC", "sb": null,
 "slots": {"2": "SM 1221 DI16", "3": "SM 1222 DQ16", "4": "SM 1231 AI4", "5": "SM 1232 AQ2"}}
```
In the device configuration of TIA Portal you can change the start address of a module (the actual assignment is pending hardware validation HV-S11). Write a module with a changed address as
`{"model": "SM 1231 AI4", "start": {"AI": "%IW96"}}` (start byte or address; for a module with only one kind of I/O you can also write `"start": 96`).
The basis (依據) column of the summary then shows "custom" (自訂).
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
(In English: the table columns are position / model / I/O / address / basis, `CPU 內建` = CPU built-in, `插槽` = slot; then channel totals; 5 V backplane bus: module load 430 mA / the CPU supplies 1600 mA (communication modules (CM) not included).
Configuration check: no problems. Cross-check: 9 warnings, among them: line 3, same channel as I_StartPB (line 2); line 4, channel does not exist, the CPU has only 14 built-in DI points;
line 5, not on any module of the rack, on real hardware this input would never change; line 9, the address is a digital channel of SM 1221 DI16 in slot 2, not an analog channel.)

You can also paste the same configuration file into **Configuration JSON (組態 JSON)** on the rack card of the **Simulate (模擬)** tab in the Web UI (see [7.5 Rack view](#75-rack-view-s7-1200)). **Download rack.json (下載 rack.json)** on the card saves it for use on the command line.

- **Configuration check** (error → exit 1): the model does not exist or is of the wrong kind (only SMs can go into a slot, only a signal board into `sb`); the slot is beyond the number the CPU supports
  (none for the CPU 1211C, only slots 2–3 for the 1212C); an invalid start address override (analog addresses must be even; address outside the process image); overlapping addresses after an override;
  the load on the 5 V backplane bus is higher than the current the CPU can supply. An empty slot in between is a warning (S7-1200 modules are installed one next to the other; physically you cannot skip a slot).
- **I/O list cross-check** (warnings that start with `hw:`; exit 1 with `--strict`): the address is not on any module; the channel does not exist (e.g. the CPU 1214C has only 14 DI points,
  `%I1.6` does not exist); BOOL on a byte of an analog channel; numeric type such as INT on a digital module (no warning if `WORD` / `BYTE` reads a whole group of digital points);
  address not aligned with an analog channel (`%IW129`, `%ID128`, `%IB66`); analog channel declared as `WORD` / `UINT` (negative values become large positive numbers, `INT` is recommended);
  the type does not match the address size; two I/O points on the same channel; more digital inputs / outputs than channels in the rack. `%M` addresses are not checked.
- If the I/O list uses IEC word numbers (`%IW32` = byte 64), add `--addressing iec`. `--json` outputs the rack summary, every channel and the list of problems (the same as the Web API `POST /api/hw/rack`).
- `hw assign`: assigns **BOOL inputs / outputs** without an address in order to free DI / DQ channels (CPU built-in → signal board → slots 2, 3…; I/O points that already have an address keep it).
  The result is listed on stderr. Numeric points such as INT are not assigned automatically (they are often HMI setpoints or counts); for analog points enter `%IW` / `%QW` manually.
- `check --rack`: does the same cross-check for the `AT` addresses in the program (`hw:` warnings in English, in the same format as the other check messages; arrays are checked element by element, and problems of the same kind in one array are combined into one message).
  If you do not specify `--profile`, `siemens-s7-1200` from the rack is used. Generating ST (`generate`) does not include the rack configuration at present.
- `tags --format tia --rack` (E11 H5): the addresses in the TIA PLC tag table come from the rack (for the rules see [9.3](#93-io-list--vendor-tag-tables)). With `--rack`, the default addressing of the I/O list is `s7`.
  For other formats, `--rack` only gives a first note on stderr that it was not applied. `--rack` without `--format` is an error (to write the addresses back to the I/O list, use `hw assign`).
- `hw sheet` (E11 H5): **hardware check sheet** (Markdown). For HV-S11: the expected addresses of every module and an empty "actual address" column. For HV-S12: the test points of every analog channel
  (rated lower limit / midpoint / upper limit, overshoot, overflow, undershoot, wire break or underflow) and the expected raw values / outputs. The expected values are calculated with the scaling of the virtual PLC. You can print the sheet and fill it in on site.
  The hardware validation pack created by `tools/hw_pack.py` also contains this check sheet, the rack configuration `rack/` and the TIA tag table with addresses from the rack.

**Library of module front views** (E11 H0): for all 40 models in the catalog there is a schematic front view modeled for this project (rendered with Blender; not a vendor photo, without trademarks) and the pixel coordinates of every LED.
They are installed with the package. `plc-st serve` provides them as `GET /hw/s7_1200/index.json`, `/hw/s7_1200/<model>.off.webp` and so on, and the rack view of the Web UI (H3) uses them to show the LEDs.
To create them again (for developers), see `tools/blender/README.md`.

**Web UI**
```
plc-st serve --port 8765
```

---

## 14. Benchmark tasks and LLM evaluation
<!-- zh:14 sha:9e4c7ff5f7 -->

### 14.1 Industrial benchmark tasks
<!-- zh:14.1 sha:b7c2765cbe -->
The benchmark suite has 30 control tasks that are close to real plant requirements (motor start/stop, forward/reverse, star-delta, traffic lights, water tower, conveyor sorting, batch dosing, three-floor elevator, temperature control, PI, SFC step sequence,
CIP cleaning, lighting schedule, and so on). Every task has a requirement, an I/O list, a scenario with per-scan interlock / safety conditions, and a reference solution. You can use them:
- as templates for writing requirements and scenarios (see how `plc_st/benchmark_tasks/*/requirement.md` and `scenario.json` are written);
- to verify the tool itself:
```
plc-st bench
plc-st bench --tasks BM-02 -v
```
```
PASS  BM-02  馬達正逆轉互鎖 + 換向停頓時間  [匯出 5/5: plcopen✓ scl✓ l5x✓ gxworks✓ sysmac✓]
```
(BM-02 = motor forward/reverse interlock + dwell time before reversing; `匯出 5/5` = export 5/5.)

### 14.2 LLM evaluation
<!-- zh:14.2 sha:f6f58e71bf -->
The evaluation compares how different models perform on 44 tasks (14 functional cases + the benchmark suite with 30 tasks). The benchmark suite is a **blind test**: the LLM only gets the requirement and the I/O list. The scenario and the safety invariants are not included in the prompt.
```
plc-st eval --provider claude --model claude-haiku-5-5 --model claude-sonnet-5-5 --suite all --repeat 3
plc-st eval --provider openai --model gpt-5.4-mini --suite bench
```
The output is `eval_out/<時間>/report.md` (`<時間>` = the time of the run) with the pass rate, first-attempt success rate, repair rounds, run time, tokens, categories of failures and dialect warnings, and the `.st` of every round.

`--profile rockwell` (from version 1.0) generates and checks the benchmark suite with this profile (the prompt includes the platform rules; TC-07 / TC-08 are fixed to S7-1200 / Rockwell). The section "Dialect warnings" (方言警告) of the report lists the total number and the most frequent categories.
To compare with the outputs from before the platform rules were added to the prompt:
```
python tools/dialect_stats.py docs/eval_20261206/results_*.json --profile rockwell   # before the rules were added (outputs of 2026-12-06, iec prompt)
plc-st eval --provider openai --model gpt-5.4-mini --suite bench --profile rockwell   # after the rules were added
python tools/dialect_stats.py eval_out/<時間>/results_*.json --profile rockwell
```
It is faster to split `--repeat 3` into several processes that run at the same time and to merge the results afterwards (the same report, plus the passes of each run, the stability of each task and the reasons for failures):
```
python tools/eval_merge.py run1/results_*.json run2/results_*.json run3/results_*.json -o merged
```
**Measured results** (new prompt of stage E: platform rules, FBs allowed, fixed format for assumptions):

| Model | Pass rate | Functional cases TC | Benchmark suite BM | Safety invariant violations in the suite | Average per task | Date and runs |
|---|---:|---:|---:|---:|---:|---|
| `claude-sonnet-5-5` | **106/132 (80%)** | 33/42 | **73/90** | 0 | 14.1 s | 2026-12-27, 3 runs per task |
| `claude-haiku-5-5` | 79/132 (60%) | 23/42 | 56/90 | 3 | 20.1 s | 2026-12-27, 3 runs per task |
| `gpt-5.4-mini` | 17/44 (39%) | 10/14 | 7/30 | 2 | 8.0 s | 2026-12-19, 1 run per task |
| `gemini-2.5-flash` | 15/44 (34%) | 7/14 | 8/30 | 1 | 4.1 s | 2026-12-19, 1 run per task |

For Claude see `docs/eval_report_20261227_claude.md`, for the others `docs/eval_report_20261219_user.md` (user test; at that time Claude reached 35/44 and 24/44 with 1 run per task, which agrees with the new result).

- With the platform rules in the prompt (5.1), `gpt-5.4-mini` has 0.63 dialect warnings per program in the rockwell benchmark suite (9.5 before the rules were added) and 0 type errors (96 before); S7-1200 / iec: 0.
- The fixed format for field assumptions (9.4) was followed in 100% of the programs (225 / 225; 39.9% with the old prompt).
- In the functional cases (TC) without an I/O list, some models changed variable names on their own (e.g. `stop` became `stop_pb`), and the scenario stopped immediately with `unknown variable`. In practice, always supply an I/O list.
- **State NO / NC for every stop button**: if the requirement only says "`stop` stops the motor", both Claude models often assume a normally closed contact (only `stop = FALSE` stops). The static check cannot see a polarity that differs from the site. Write it in the I/O list or in the control specification ([6.4](#64-control-specification-checks-spec)), and confirm every item of the field assumptions list ([9.4](#94-checklist-of-field-wiring-assumptions-confirm-before-export)).
- Old prompt of 2026-12-06: `gpt-5-mini` 31/44 (benchmark suite 20/30; this model has been withdrawn), `gpt-4.1-mini` 18/44 (benchmark suite 9/30), see `docs/eval_report_20261206_openai.md`.

In other words, **even the best model did not pass 17 / 90 runs of the benchmark suite**. This is exactly why you need scenario tests and per-scan invariants. With the scenario in the repair loop, `claude-sonnet-5-5` went from 10/21 to 21/21 on another set of 7 tasks.

### 14.3 Example generated by a real model (BM-02 · gpt-5-mini)
<!-- zh:14.3 sha:939a183f6b -->
On 2026-12-07 one real generation was made with the command from section 13 (at that time `--provider openai --model gpt-5-mini --scenario scenario.json`; `gpt-5-mini` was withdrawn in 2026-12):
- 2 calls in total (first draft + 1 repair round), about 63 seconds. The generated program passed the static check, and the 14-step scenario (including the interlock invariants) was PASS.
- The code is different from the reference solution (it uses `TON` + `F_TRIG` + a seal-in flag instead of `TOF`), but the behavior meets the requirement. A scenario test checks the behavior, not the way the code is written.
- The static check reported **8 `END_IF without ';'` warnings**: this program would fail to compile in matiec/OpenPLC (8 errors). With the semicolons added it compiles, and the scenario is still PASS.
  This check was added after the problem was found while writing this manual (this tool and CODESYS accept a missing semicolon, and originally there was no message at all).

Every generation gives a different result. Treat it as "a draft that needs review and testing".

---

## 15. Walkthrough: large multi-axis example (four-column synchronous lift)
<!-- zh:15 sha:32ca1602a6 -->

The chapters so far each describe one function. This chapter combines them in one **large multi-axis program**, from the multi-POU workspace on the **Generate (產生)** tab all the way to the S7-1200 export,
as a pattern for real projects. The example is an **anonymous machine written for this project**, the "four-column synchronized lift" (`examples/multiaxis/`): each of the four columns has a mechanical locking pin,
a servo drive, a holding brake, and upper and lower limits; the four axes move up / down synchronously. All three POUs come with existing code, so **no LLM API key is needed in this chapter**.

| File | Contents |
|---|---|
| `examples/multiaxis/types.st` | TYPE: two enumerations, axis state `E_AxisState` (9 states) and main sequence `E_Seq` (5 states) |
| `examples/multiaxis/fb_axis.st` | FUNCTION_BLOCK `FB_Axis` (one column axis): unlock → servo ON → release brake → ready → move; power-down in the reverse order. Every step waits for field feedback; timeout / feedback lost while ready / upper and lower limit ON at the same time → FAULT, and the step in which the fault occurred is recorded |
| `examples/multiaxis/fb_axis.unit.json` | FB unit scenario with 14 steps, 5 device feedback rules |
| `examples/multiaxis/main.st` | PROGRAM `Lift4`: `ax : ARRAY[1..4] OF FB_Axis`, sequence IDLE → POWER_UP → TRAVEL → POWER_DOWN / ALARM, protection (E-stop, axis fault, wire break / overflow of the 4–20 mA load signal, light curtain, tilt if the arrival times of the four axes differ by > 2 s, only lowering allowed with overload), centralized greasing every 2 h, 6 field assumptions |
| `examples/multiaxis/lift4.scenario.json` | Integration scenario with 38 steps: 21 device feedback rules, 8 per-scan safety invariants, load as engineering value and with wire break, warm restart, two standby periods of 2.5 h |
| `examples/multiaxis/lift4_ws.json` | Multi-POU workspace (TYPE → FB → PROGRAM); the merged result is `examples/multiaxis/lift4.st` (360 lines) |
| `examples/multiaxis/rack.json`, `examples/multiaxis/lift4.csv` | S7-1200 prototype rack (CPU 1214C DC/DC/DC + SM 1221 DI16 + SM 1222 DQ16 + SM 1231 AI4) and I/O list with 52 points |

| Step | Functions used | Details |
|---|---|---|
| 15.1 Load the example, verify the POUs one by one | Multi-POU workspace, enumerations, FB instance arrays, unit / integration scenarios | [5.3](#53-multi-pou-workspace-generate-and-verify-fbs-first-then-assemble-the-main-program), [6.2](#62-enumeration-types-enum), [6.3](#63-function-block-instance-arrays-multiple-axes-pumps-stations) |
| 15.2 Scenario test | Device feedback, invariants, long-run fast-forward, CASE coverage | [8.4](#84-case-state-coverage), [8.5](#85-device-feedback-model), [7.3](#73-long-simulations-timer-fast-forward) |
| 15.3 Simulation | Rack replay, pinned waveforms | [7.4](#74-filtering-and-pinning-waveform-signals), [7.5](#75-rack-view-s7-1200) |
| 15.4 Export | SCL (FB + instance DB + OB), checklist of field assumptions, tag table with addresses from the rack | [9.1](#91-export-cards), [9.4](#94-checklist-of-field-wiring-assumptions-confirm-before-export), [10.5](#105-export-with-rack-addresses-and-the-hardware-check-sheet) |

### 15.1 Load the example and verify the three POUs
<!-- zh:15.1 sha:709b9f4b9b -->
1. On the **Generate (產生)** tab, switch to **Multi-POU workspace (多 POU 工作區)** in the top right corner of the **Requirements (需求輸入)** card.
2. In the example menu below the workspace, select **Four-column synchronized lift (multi-axis · rack) (四柱同步升降平台(多軸 · 機架))** → press **Load example (載入範例)**. If the workspace, the I/O list on the Generate tab or the rack configuration on the **Simulate (模擬)** tab
   already has content of your own, you first see a list of what will be replaced and have to confirm it (if you cancel, nothing is changed). After loading:
   - There are three POU tabs: `TYPE E_AxisState`, `FB FB_Axis`, `PRG Lift4`. All have the status ○ **Not verified (未驗證)** and the source **Use existing code (verify only) (使用既有程式碼(只驗證))**;
   - The vendor profile is changed to `siemens-s7-1200`;
   - The **I/O list with 52 points** (Generate tab) and the **S7-1200 prototype rack** (rack card on the Simulate tab) of the example are applied at the same time; a message lists them.
   (The other example, **Tank transfer station (儲槽轉送站)**, has no rack and no I/O list; if you load it, these two are not touched.)
3. Click the `FB_Axis` tab: the badge of the **Unit scenario (單元情境)** shows "14 steps · 5 feedback rules" (14 步 · 回授 5 條). The parameter chips below it list only the interface of the FB (11 inputs + 12 outputs; internal variables are not listed).
   The unit scenario uses the parameter names of the FB directly in set / expect, and the tool generates the test harness automatically. The 5 feedback rules simulate the locking pin / servo / brake / upward and downward travel.

![Four-column synchronized lift loaded: three POU tabs, the code of FB_Axis, unit scenario with 14 steps · 5 feedback rules, and parameter chips](screenshots/e12b/01_ws_lift4_loaded.png)

4. Press **Generate / verify all (逐一產生 / 驗證)** (or press **Verify this POU (驗證此 POU)** on every tab): TYPE → FB → PROGRAM are verified in this order, and each POU is based on the verified versions of the POUs before it.
   This takes about 1 second; the result is merged automatically and put into the editor. The result line on each tab:

   | POU | Result line |
   |---|---|
   | `E_AxisState` | ✔ **Verified (已驗證)** · check 0 errors / 2 warnings (TIA has no user-defined enumeration types; the SCL export writes numeric values + name comments instead) |
   | `FB_Axis` | ✔ Verified · check 0 errors / 0 warnings · unit scenario PASS 14/14 · CASE 9/9 · 🔌 5 feedback rules |
   | `Lift4` | ✔ Verified · check 0 errors / 2 warnings · integration scenario PASS 38/38 · CASE 14/14 · 🔌 21 feedback rules · ⏩ simulated 5 h 1 min 49 s |

   - Hover over "🔌 n feedback rules" (🔌 回授 n 條) to see the number of triggers. "⏩ Simulated …" (⏩ 模擬 …) appears only for long-run scenarios of 10,000 scan cycles or more; hover over it to see the number of cycles and how many of them fast-forward skipped
     (in this example 181,091 cycles, 180,333 skipped).
   - The 2 warnings of `Lift4` are S7-1200 dialect notes, not errors: in SCL, the FB instance array becomes a multi-instance array, and the AT addresses move to the PLC tag table (see 15.4).
   - CASE 14/14 = the 9 states of FB_Axis (the four instances are counted together) + the 5 states of Lift4.
5. The merge result card shows "✔ 360 lines merged and put into the editor" (✔ 已合併 360 行放進編輯器), chips with the position of each POU (`TYPE E_AxisState, E_Seq · 第 3 行`, `FB FB_Axis · 第 17 行`,
   `PRG Lift4 · 第 152 行`; `第 3 行` = line 3; click a chip to jump to that line in the editor), and the note "the integration scenario of Lift4 has been put on the Test tab" (Lift4 的整合情境已放到「測試」頁). The content of the editor is
   **identical character for character** to `examples/multiaxis/lift4.st` (which is also the output of `plc-st workspace` on the command line).

![All POUs verified: Lift4 integration scenario PASS 38/38, CASE 14/14, 21 feedback rules, simulated 5 h 1 min 49 s; 360 lines merged and chips with the POU positions](screenshots/e12b/02_ws_lift4_verified.png)

> If you want to see how the unit scenario stops a mistake: break the code on the `FB_Axis` tab (for example, remove the timeout check of the watchdog timer) and press Generate / verify all again. The FB tab changes to ✘ and
> lists the steps that do not match, and `Lift4` is not processed (each POU is based on the POUs before it). Restore the original code and verify again. When you use a real LLM, this is the workflow
> "first get the FB right, then assemble the main program": change the source on the tab to **Generate with LLM (由 LLM 依需求產生)** and write the requirement (see 5.3).

### 15.2 Scenario test: 21 feedback rules, 8 invariants, 5 h long run
<!-- zh:15.2 sha:2bc783be63 -->
Switch to the **Test (測試)** tab. The merge has already loaded the integration scenario of `Lift4` (21 rules in the table **Device feedback rules (設備回授規則)**). Press **Run scenario (執行情境)**:

- Result `PASS · 38/38 步驟` (38/38 steps), status bar `✔ 情境 PASS 38/38 · CASE 100%` (`情境` = scenario);
- `⏩ 長時程:模擬 5 h 1 min 49 s(181,091 個掃描週期,快轉跳過 180,333 個,結果與逐週期相同)` ("long run: simulated 5 h 1 min 49 s; 181,091 scan cycles, 180,333 skipped by fast-forward, results identical to per-scan execution"); this takes only about 0.5 seconds;
- CASE coverage card 14/14: all 9 states of FB_Axis and all 5 states of Lift4 were visited.

Contents of the scenario (the name of each step is its description): normal raising / lowering; no movement if you press raise again at the top; no raising with an overload of 17 t; stop on the way up (it stops in the middle), then raise again.
Protection: light curtain interrupted on the way down; the brake of axis 2 does not release (the fault is injected by disabling the feedback rule → `BRAKE_OPEN` 2 s timeout, FAULT); the upper limit of axis 2 does not respond
(**tilt protection** 2 s after the other three axes have arrived); overload of 18 t on the way up; wire break of the load signal; E-stop on the way up (STO cuts the power of the servos, but the axes are still locked in sequence).
Others: power failure and return (warm, the RETAIN count of raising operations is kept); automatic greasing during 2.5 h of night standby; maintenance lamp after 2.5 h with a blocked grease line.
The 8 **per-scan** invariants (up and down are mutually exclusive on each axis; the four axes move in the same direction; while an axis is moving, its brake is released and its locking pin is withdrawn;
no further movement in the same direction after a limit is reached; no axis moves on E-stop / light curtain / alarm / abnormal load signal; no raising with overload) were not violated once in 180,000 cycles.

![Test tab: 21 device feedback rules, 38/38 PASS, long-run fast-forward, CASE coverage 14/14 (9 states of FB_Axis, four instances combined)](screenshots/e12a/01_test_coverage.png)

> Coverage exercise: remove the two steps that inject the axis fault (disable / enable the feedback rule `煞車2`, "brake 2"), and add `"I_LowerPB": false` to the `set` of the next step, "tilt protection" (傾斜保護).
> (The lower button was released by the steps you removed; in a scenario, the state of a button carries over to the following steps.) Run it again: the scenario is still completely PASS, but coverage drops to 13/14, and
> the FB_Axis row shows `⚠ 未覆蓋狀態:E_AxisState#FAULT` (uncovered state). All steps PASS does not mean that every state was tested (this is exactly what happened in a user test).
> On the command line, `--require-coverage` gives exit 1 if coverage is below 100%, so you can use it in CI.

### 15.3 Simulation: rack replay and pinned waveforms
<!-- zh:15.3 sha:96f861133b -->
Switch to the **Simulate (模擬)** tab. The rack card already contains the example rack (CPU 1214C + slot 2 SM 1221 DI16 / slot 3 SM 1222 DQ16 / slot 4 SM 1231 AI4),
and the badge shows "**Bound 52 / 62**" (已綁定 52 / 62): all 52 I/O of the I/O list and the merged program are on channels, and there are no warnings. Now batch-run one raising cycle:

1. On the **Waveform (波形)** card, expand **Batch run (input event script) (批次執行(輸入事件腳本))**: scan cycle `100` ms, number of cycles `110`, event script:
   ```
   0:I_EStopOk=TRUE
   0:I_GuardOk=TRUE
   0:I_StopOk=TRUE
   0:AI_Load=6912
   5:I_RaisePB=TRUE
   7:I_RaisePB=FALSE
   ```
   (`AI_Load=6912` is the raw value of the 4–20 mA signal, = 5 t load; all other field inputs follow the device feedback rules.)
2. Make sure that **Apply device feedback rules (套用設備回授規則)** is checked (it uses the same 21 rules as the **Test (測試)** tab) → run. In the last cycle, the upper limit LEDs of the four axes (slot 2 DI.12–15) are on
   and all outputs are off (locked).
3. Above the waveform, use **Select signals (選擇訊號)** to pin 📌 the signals you want to watch (in this example `seq`, the raise button, command and feedback of the locking pin / servo / brake of axis 1, raise and upper limit of axes 1 / 3, running lamp).
   Switch to the **Pinned (釘選)** view to plot only these signals.
4. Move the mouse to a point on the way up (about cycle 46). The rack replays this cycle: all 16 outputs of slot 3 are on (unlock / servo / release brake / raise for the four axes), and the locking pin / servo / brake feedback LEDs are on.
   In the waveform you can see that the travel of axis 3 is 0.5 s slower (rule delay 4.5 s), which is still within the tilt tolerance of 2 s.

![Rack replay of the LEDs on the way up (all 16 DQ points of slot 3 are on) + pinned handshake waveforms, cursor at cycle 46](screenshots/e12b/03_sim_rack_replay.png)

### 15.4 Export for S7-1200: SCL and field assumptions
<!-- zh:15.4 sha:092ed3c81a -->
Switch to the **Export (匯出)** tab:

- Cards: **PLCopen XML / Siemens SCL / plain ST can be exported**. Rockwell L5X is not supported (the lower bound of the instance array must be 0), and GX Works3 / Sysmac are not supported
  (user-defined FUNCTION_BLOCKs are not supported yet). The cards state the reason.
- SCL **Preview (預覽)**: `FUNCTION_BLOCK "FB_Axis"`; PROGRAM `Lift4` becomes `FUNCTION_BLOCK "Lift4_FB"` + instance data block `DATA_BLOCK "Lift4_DB"` +
  `ORGANIZATION_BLOCK "Lift4"` (an OB in TIA has no Static section); the instance array of the four axes becomes the multi-instance array `ax : ARRAY[1..4] OF "FB_Axis";`;
  `TON` → `TON_TIME`; enumerations are written as numeric values + name comments; the file header lists the PLC tags that you have to create first (52 AT addresses). This structure is the first thing to confirm on a real S7-1200
  (hardware validation checklist HV-S1, HV-S10).
- **Confirm field wiring assumptions (現場電氣 / 接線假設確認)** above the cards lists the 6 assumptions in the program header (NC stop button, E-stop with STO, auxiliary output of the light curtain, spring-applied locking pins / brakes that hold when de-energized,
  servo ready signal, 4–20 mA range of the load signal, and the statement "not safety-rated"). Confirm them on site one by one and check them; at 6 / 6 the card turns green.
- If you need the TIA tag table: on the **Generate (產生)** tab, select TIA under **Export tag table (匯出標籤表)** and check **Addresses from rack (位址依機架)** (the range is added to the comment of analog points, see 10.5).
- **On real hardware**: item **HV-S13** of the hardware validation checklist contains the steps for importing this example into TIA Portal: device configuration as in `rack.json`, import the tag table with addresses from the rack and the SCL, compile.
  Then do a smoke test in PLCSIM that **does not need any feedback to be connected** (alarm at power-on → reset → raise → unlock the four axes → no locking pin feedback for 2 s → timeout fault, alarm → reset).
  The expected values of every step were confirmed by actually running it on the virtual PLC. The validation pack created by `tools/hw_pack.py` contains `multiaxis/` and the `hv_s13_*` files.

![Export tab: 6 / 6 field assumptions confirmed, PLCopen / SCL / ST exportable, SCL preview (enumeration mapping, PLC tag table)](screenshots/e12b/04_export_scl_assumptions.png)

### 15.5 Command-line equivalents
<!-- zh:15.5 sha:7c2541b686 -->
The same workflow on the command line (run it in the root directory of the repo, the example files have relative paths; `lift4.st` and the other outputs are written to the current folder):
```
plc-st workspace examples/multiaxis/lift4_ws.json -o lift4.st
plc-st test lift4.st examples/multiaxis/lift4.scenario.json --require-coverage
plc-st hw check examples/multiaxis/rack.json --tags examples/multiaxis/lift4.csv
plc-st export lift4.st --format scl -o lift4.scl
plc-st tags examples/multiaxis/lift4.csv --format tia --rack examples/multiaxis/rack.json -o lift4_tags.xlsx
```
`workspace` prints the results of the three POUs one by one (`[2/3] ✔ FUNCTION_BLOCK FB_Axis(既有程式)· check 0 error / 0 warning · 單元情境 PASS 14/14 · CASE 9/9(100%)`; `既有程式` = existing code, `單元情境` = unit scenario)
and finally `工作區完成:3 個 POU 已驗證,合併 360 行 → lift4.st` ("workspace finished: 3 POUs verified, 360 lines merged"). `test` prints the simulated time and the fast-forward ratio, the trigger counts of the 21 feedback rules, the ranges of the analog channels and the coverage.
`hw check` confirms "no problems" (沒有問題) for the configuration and the 52 I/O points. `export` reminds you that the program lists 6 field assumptions. This also works on a phone (the example menu and the buttons on the **Generate (產生)** tab fit on the screen, see section 12).

**LLM-generated version**: `examples/multiaxis/lift4_llm.json` keeps `types.st`, but FB_Axis and Lift4 are generated one after the other by an LLM from requirement texts and verified with the same unit scenario (14 steps) and integration scenario (38 steps).
A user wrote and tested the requirement texts: on 2026-12-19, `claude-sonnet-5-5` and `gpt-5.4-mini` both passed with 2 calls and 0 repair rounds, see `docs/eval_report_20261219_user.md`.
Command: `plc-st workspace examples/multiaxis/lift4_llm.json --provider claude --model claude-sonnet-5-5 -o lift4_llm.st` (needs an API key).

---

## 16. Walkthrough: from customer requirement to PLC (small geothermal auxiliaries)
<!-- zh:16 sha:1e0c25415c -->

Section 15 starts at the point where you "already know what to write". This chapter starts with **a piece of text from the customer** and goes through AI draft → answer the questions → manual clean-up → sign-off → generate → verify → export for the S7-1200.
The example is an **anonymous plant written for this project** (`examples/geothermal/`): steam-water separator, circulating water pumps (one duty, one standby), cooling tower, start/stop sequence and control panel. All values are demonstration values and must not be used directly on real equipment.
Only the draft in step 1 comes from a real LLM (it is saved as a file); **no API key is needed in this chapter**.

| Step | Functions used | Details |
|---|---|---|
| 16.1 Requirement → AI draft → answers | **Spec (規格)** tab, check for unsourced content, open questions | [6.5](#65-ai-specification-interview-start-from-a-customer-requirement) |
| 16.2 Manual clean-up and sign-off | Editing the spec in tables, completeness, sign-off | [6.4](#64-control-specification-checks-spec), [6.5](#65-ai-specification-interview-start-from-a-customer-requirement) |
| 16.3 Create a workspace by unit, verify the units one by one | Multi-POU workspace, unit / integration scenarios, spec interlocks | [5.3](#53-multi-pou-workspace-generate-and-verify-fbs-first-then-assemble-the-main-program), [8](#8-step-6-scenario-tests) |
| 16.4 Which mistakes the spec catches | Check of the program against the spec, invariants | [6.4](#64-control-specification-checks-spec) |
| 16.5 Rack simulation and export | Rack view, analog scaling, SCL, field assumptions | [7.5](#75-rack-view-s7-1200), [9](#9-step-7-export-to-vendor-formats), [10](#10-choosing-the-cpu-and-modules-s7-1200) |

### 16.1 Customer requirement → AI draft → answer the questions
<!-- zh:16.1 sha:7d30664a49 -->
1. On the **Spec (規格)** tab, select the example requirement **Auxiliaries of a small geothermal demonstration unit (小型地熱發電示範機組輔機)** → **Load example requirement (載入範例需求)**. The requirement is written the way a real customer would write it: there are a few definite numbers (32 / 28 °C, 10 minutes for make-up water),
   but also many gaps ("level too high", "no pressure build-up for some time").
2. If you have an API key, press **Draft spec with AI (AI 擬出規格草稿)**. If not, select **Small geothermal auxiliaries: AI draft (37 open questions) (小型地熱輔機:AI 草稿(37 題待回答))** under **Or load an existing spec (或載入既有規格)**. This is the actual output of `gpt-5.4-mini`, without changes.
   The draft is divided into 4 units and asks 37 questions. **17 items without a source (contact polarity, interlocks, safety responsibility) were reset to TBD**; completeness is 50%.

![AI draft: 4 units, I/O estimate and suggested rack, 17 items reset to TBD](screenshots/e17/01_draft.png)

3. Answer the questions one by one, then press **Apply answers (帶入回答再整理)**. `examples/geothermal/02_answers.txt` contains the 37 answers of the demonstration engineer (on the command line you can pass it directly with `--answers`). They are written to 62 fields, and completeness becomes 99.4%.
   - You can add an explanation after the answer: `60 %,回差 20(降到 40 % 關排水閥)` (60%, hysteresis 20, close the drain valve when the level is down to 40%). If the numbers in the brackets agree with the answer, they are ignored.
     If they do not agree, as in `80 %(或 85 %)` (80%, or 85%), the answer is regarded as ambiguous and is not written.
   - Q36 "does not restart by itself" was **not applied** (未採用): this is not a condition that holds in every scan cycle, so it cannot be written as an interlock. It has to be implemented with a latched state in the sequence and then verified with a scenario test.

![After the answers have been applied: completeness and to-do list with a double coil and REAL values that do not fit into an analog channel](screenshots/e17/03_after_answers.png)

### 16.2 Manual clean-up and sign-off
<!-- zh:16.2 sha:f97fb8f63e -->
You cannot generate the program right after you have answered the questions. The **Completeness (完整度)** list shows the problems that remained when the AI divided the plant into units. The most important one: **the main steam valve is driven by two units at the same time, `Separator` and `PlantMaster`** (double coil: the unit executed later overwrites the earlier one).
`examples/geothermal/03_edits.json` records 61 manual edits with their reasons. All of them can be done in the tables under **Spec contents → Edit (規格內容 → 編輯)**:

| Edit | Why |
|---|---|
| The main steam valve is driven only by `PlantMaster`; `Separator` outputs the trip signal `SeparatorTrip` instead | A physical output may have only one driver |
| 6 I/O points renamed (`Pump1Trip` → `Pump1OverloadOK`, …) | TRUE means "not tripped", but the name says Trip; it is very easy to write the stop condition the wrong way round |
| Analog points REAL → INT, ranges added | The module supplies raw values 0…27648; a REAL does not fit into `%IW` |
| 8 signals between the units changed to internal signals | In the draft, 6 of them were assigned as physical outputs `%Q` |
| Limit switches of the main steam valve, 15 seconds valve timeout and 11 interlocks added | The decisions in the answers have to become conditions that can be checked |
| `PlantMaster` moved before the pumps and the cooling tower | On an E-stop, the pumps and the fan stop in the same scan cycle |

Select **Small geothermal auxiliaries: final version (4 units, signed off) (小型地熱輔機:定稿(4 單元、已簽核))** to see the result directly: completeness 100%, 0 errors, 15 interlocks. For signals between units, the address column shows the source (e.g. `← Separator`), and no contact polarity is required.

![Final spec: signals between units show their source unit, and all fields have content](screenshots/e17/04_final_spec.png)

### 16.3 Create a workspace by unit and verify each unit
<!-- zh:16.3 sha:2aeb5d4777 -->
1. Press **Create multi-POU workspace by unit (依單元建立多 POU 工作區)**: the four FUNCTION_BLOCKs are generated by the LLM from the spec, and the main program `Main` is **wired automatically** from the spec (without the LLM). If there are circular dependencies between units, the file header lists which signals are one scan cycle late.
2. If you want to see the finished program directly: on the **Generate (產生)** tab, select **Small geothermal auxiliaries (control spec · rack) (小型地熱輔機(控制規格 · 機架))** in the example menu → **Load example (載入範例)**. The spec, the S7-1200 rack and the I/O list with 24 points are applied at the same time.
3. Press **Generate / verify all (逐一產生 / 驗證)**; this takes about 1 second:

   | POU | Result |
   |---|---|
   | `FB_Separator` | Unit scenario PASS 20/20 |
   | `FB_PlantMaster` | Unit scenario PASS 48/48 · CASE 6/6 |
   | `FB_CoolingWaterPumpSet` | Unit scenario PASS 23/23 · CASE 4/4 |
   | `FB_CoolingTower` | Unit scenario PASS 16/16 |
   | `GeoAux` | Integration scenario PASS 67/67 · CASE 10/10 · simulated 8 h 17 min 49 s |

   The unit scenario of every FB automatically includes the spec interlocks of that unit. The file header of the merged program contains the wiring polarity, the safety responsibility and the sign-off hash of the four units. The content is identical character for character to `examples/geothermal/geothermal.st`.

![All POUs verified: five POUs passed, integration scenario with 67 steps, 8 hours simulated](screenshots/e17/05_workspace_verified.png)

4. Run the integration scenario on the **Test (測試)** tab: start sequence, changeover to the standby pump, stop sequence, high-high level, high pressure, E-stop, both pumps failed, tank level too low, valve stuck, signal wire break, make-up water timeout, and so on. After every fault, the scenario confirms that "pressing start before the reset has no effect, and the plant does not start by itself after the reset". It also confirms that the pumps and the fan do not start again by themselves **the moment the E-stop is released** (while the main steam valve is not yet closed).

![Integration scenario: all 67 steps passed](screenshots/e17/06_test_pass.png)

### 16.4 Which mistakes the specification catches
<!-- zh:16.4 sha:d3a6c5d017 -->
The reference program was deliberately changed in 17 wrong ways to see which of these mistakes each of four methods catches (`tests/test_e17.py` measures this on every run; the complete table is in `examples/geothermal/README.md`):

| Method | Caught | Description |
|---|---|---|
| Program matches the spec (`check --spec`) | 2 / 17 | Wrong setpoints and timeouts |
| Spec interlocks, per scan | 7 / 17 | No expected outputs are needed; E-stop not connected, no trip on high-high level, both pumps running at the same time, … |
| Unit scenarios | 17 / 17 | |
| Integration scenario | 16 / 17 | "Trip is not latched" is not visible: at plant level, the latch in `PlantMaster` still blocks it |

The spec interlocks are a line of defense that you **get for free once the spec is written**, but they can only prove that "what must not happen did not happen". Whether the plant can start correctly must be shown by the expected outputs of a scenario.
The comparison with real LLMs (`docs/eval_report_20261223_spec.md`) supports this as well: of the programs that passed the static check, 73% behaved incorrectly. When a scenario with expected outputs was included in the repair loop, the pass rate of the simpler tasks rose from 9/24 to 18/24.
The two Claude models did the same set of tasks again (`docs/eval_report_20261227_claude.md`): requirement only 19/42, with a specification 24/42, specification + scenario 40/42. With the requirement only, all programs passed the static check, but 55 % behaved incorrectly.

> This evaluation also found a mistake that no compiler warns about: comparing an analog **raw value** directly with an engineering value (`ReturnWaterTemperature > 32`, although the raw value is actually 0…27648).
> If the range and the engineering values are set in the rack configuration, `check --spec` reports this as an error and adds the conversion formula.

### 16.5 Rack simulation and export
<!-- zh:16.5 sha:989557947e -->
Switch to the **Simulate (模擬)** tab. CPU 1214C DC/DC/DC + SM 1221 DI16 + SM 1231 AI4 are already applied on the rack card, and all 24 I/O points are bound. For the batch run you can use the following events (scan cycle `100` ms, `120` cycles); the 5 device feedback rules of the **Test (測試)** tab are used here as well:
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
(9677 = 35%, 35 °C; 16589 = 6 bar.) In the last cycle, the output LEDs of pump 1, the main steam valve, the running lamp and the fan are all on.

![Rack simulation: after the start, the outputs of pump 1, main steam valve, running lamp and fan are on](screenshots/e17/07_rack_sim.png)

On the **Export (匯出)** tab you can export PLCopen XML, Siemens SCL and plain ST. The checklist card lists 23 items for field wiring and safety responsibility; confirm them one by one before you import the program into real hardware.

Command-line equivalents:
```
plc-st spec refine examples/geothermal/01_draft.spec.json --answers examples/geothermal/02_answers.txt -o refined.spec.json
plc-st spec check examples/geothermal/03_final.spec.json
plc-st workspace examples/geothermal/geothermal_ws.json -o geothermal.st
plc-st test geothermal.st examples/geothermal/geothermal.scenario.json --spec examples/geothermal/03_final.spec.json --require-coverage
plc-st export geothermal.st --format scl -o geothermal.scl
plc-st tags examples/geothermal/geothermal.csv --format tia --rack examples/geothermal/rack.json -o geothermal_tags.xlsx
```
If you use `--spec` with the merged file and do not specify `--unit`, the interlocks of all units in the program are applied. Interlocks that refer to "signals between units that are one scan cycle late" are checked only in the unit scenarios, and a note about this is listed.

---

## 17. Troubleshooting
<!-- zh:17 sha:c85692a2d7 -->

| Problem | Cause and solution |
|---|---|
| Generation fails with "HTTP 402 … prepayment credits are depleted" | The credits of the LLM service are used up; top up on the billing page of that service. The error is recorded as a service error; it is not a problem of the program |
| Generation fails with "HTTP 401 / 403" | The API key is wrong or has no permission for this model. If no key is entered in the UI, the environment variable of the server is used |
| No connection to Ollama | Make sure that `ollama serve` is running and the Base URL is correct. Inside Docker, use `http://host.docker.internal:11434` and add `--add-host` |
| Every repair round reports "scenario could not run: unknown variable …" | The scenario on the **Test (測試)** tab does not belong to this program, or an internal variable that the scenario checks (e.g. `t.Q`) has a different name in the program. If there is an I/O list and direct variables of the scenario are not in the I/O list / requirement text, the scenario verification is skipped automatically. Otherwise, load the correct scenario on the Test tab, state the names of the internal variables in the requirement, or uncheck the scenario verification |
| Generation fails with "LLM response truncated … (被截斷)" | The response has reached the output limit (`max_tokens=` in the message), and only half of the program was generated. Increase **Max output tokens (最大輸出 tokens)** on the **Settings (設定)** tab (e.g. 16000), add `--max-tokens 16000` on the command line, or split the specification into smaller parts |
| Generation fails with "no complete ST code … has PROGRAM but no END_PROGRAM" | The service did not report the reason for the truncation (some OpenAI-compatible services), but the program is not complete. The solution is the same as above |
| I/O list: "too many columns" / preview: "this row has n columns, but the header has only m" (這一列有 n 欄、表頭只有 m 欄) | A field contains a comma (usually the comment or the initial value of an array). Enclose this field in double quotes as shown in the message |
| I/O list: "the first row must be the header" (第一列必須是表頭) | The first row must contain the column names (at least `name` and `type`), for example `name,type,direction,init,comment,address`; when you copy from Excel, include the header row |
| "The I/O list has n errors, generation stopped (LLM not called)" (點位表有 n 處錯誤,已停止產生(未呼叫 LLM)) | Correct the I/O list according to the list of errors (extra commas, duplicate names, invalid identifiers, mismatch of direction and address), then generate again |
| `--validate` or the XSD validation is skipped | lxml is not installed: `pip install ".[xsd]"` |
| Check shows portability warnings such as `END_IF without ';'` | Correct the program according to the message (add the semicolon, rename the variable). Without the correction it may work in CODESYS, but strict compilers such as OpenPLC will fail |
| Nested comments `(* (* *) *)` give a syntax error | Most PLCs and matiec do not support nested comments by default; rewrite them |
| An export card shows **Not supported (不支援)** | The card gives the reason (e.g. L5X does not support FUNCTION, Logix/GX have no TOD type). Rewrite the code as suggested or choose another format |
| "Base URL must start with http:// or https://" (Base URL 要以 http:// 或 https:// 開頭) / "With a custom Base URL, enter the key of that service in the API Key field" (使用自訂 Base URL 時請在「API Key」欄填入該服務的金鑰) | See [section 4](#4-step-2-set-up-the-llm): add the protocol. A custom service needs its own key; the key in the environment variable of the server is only sent to the official URL |
| HTTP 403 "request from another website" (請求來自其他網站) / "not a local address" (不是本機位址) | Open the URL shown by `plc-st serve` directly. If you use a reverse proxy or a forwarding service, add `--allow-host hostname` (see [1.3](#13-verify-the-installation)) |
| "Cannot recognize the text encoding, or not a text file" (無法辨識文字編碼或不是文字檔) | The file is not text (image, spreadsheet `.xlsx`, …), or the encoding is not UTF-8 / UTF-16 (with BOM) / Big5. Save it as CSV in Excel and upload it again |
| Generation fails with "HTTP 429 / 503 … (still failing after 3 automatic retries …)" (已自動重試 3 次仍然失敗) | The service is too busy: try again in a few minutes or use another model. If it happens often, increase the number of retries, e.g. `PLC_ST_LLM_RETRIES=5` |
| Generation fails with "HTTP 429" without any retry | The message says that the quota or credit is used up, the daily limit is reached, or a single request is over the limit. A retry does not help: top up, try again the next day, or shorten the requirement and the documents |
| Generation fails with **(服務在 300 秒內沒有回應完)** "no complete reply within 300 s" | Stronger reasoning models can take several minutes per reply: retry later, use a faster model, or set the environment variable `PLC_ST_LLM_TIMEOUT=600` (seconds) before starting |
| `serve` does not start: address already in use | Use another port: `plc-st serve --port 8766` |
| The UI settings behave strangely | **Settings → UI memory → Clear memory (設定 → 介面記憶 → 清除記憶)** |

---

## 18. Appendix: file formats and shortcuts
<!-- zh:18 sha:6f98a71613 -->

### 18.1 I/O list CSV
<!-- zh:18.1 sha:7c8d35a3e4 -->
| Column | Required | Description |
|---|---|---|
| `name` | Yes | Variable name |
| `type` | Yes | `BOOL`, `INT`, `REAL`, `TIME`, `ARRAY[0..9] OF INT`… |
| `direction` | No (default `VAR`) | `IN` / `OUT` / `INOUT` / `VAR` / `CONST` / `RETAIN` |
| `init` | No | Initial value |
| `comment` | No | Description (use double quotes if it contains a comma) |
| `address` | No | IEC direct address `%IX0.0`, `%QW2`, `%MD10`… |
| `contact` | No | Contact type `NO` / `NC` (BOOL inputs) |
| `active` | No | What TRUE means, for example "not pressed" |
| `fail_state` | No | Value read on a wire break: `TRUE` / `FALSE` for BOOL, a number for analog |
| `safety` | No | `none` / `backup` / `hardwired` |

### 18.2 Scenario JSON
<!-- zh:18.2 sha:6e8a48488c -->
The following example shows how to write each field (the variables come from different tasks, this is not the scenario of one program; for complete examples see `plc_st/benchmark_tasks/*/scenario.json`):
```json
{"scan_ms": 100,
 "invariants": [{"name": "forward/reverse interlock", "expr": "NOT (fwd AND rev)"}],
 "steps": [
  {"name": "forward possible right after power-on", "set": {"fwd_btn": true}, "expect": {"fwd": true, "rev": false}},
  {"name": "pressing reverse has no effect while waiting", "set": {"rev_btn": true}, "ms": 1000, "expect": {"rev": false}},
  {"name": "alarm lamp flashes", "ms": 2000, "observe": {"lamp": [true, false]}},
  {"name": "power cycle", "restart": "warm", "cycles": 1, "expect": {"hours": 12}}
 ]}
```
| Field | Description |
|---|---|
| `scan_ms` | Scan cycle (ms, integer of 1 or more); 10 if omitted |
| `name`, `description`, `_…` | For explanation; fields whose name starts with `_` are comments and are ignored. **Any other field that is not in this table gives an error** with a suggestion of a similar name (e.g. `expected` → `expect`). This prevents a typing error from silently removing a whole check while the result still shows PASS |
| `profile` | Optional: vendor profile used for the run (affects overflow and byte order); if omitted, the one selected at the top of the page or with `--profile` is used |
| `invariants` (top level or inside a step) | ST Boolean expressions, checked **at the end of every scan cycle**; if one is violated, the number of the cycle is reported |
| `steps[].set` | Inputs that are set at the start of this step (`t.PT`, `a[2]`, `s.f` and so on are possible; for enumeration variables you can write the member name `"WORK"` or `"E_Step#WORK"`) |
| `steps[].cycles` / `ms` | Number of scan cycles, or number of milliseconds (rounded up); 1 cycle if both are omitted |
| `steps[].expect` | Expected values at the end of this step (FB members `t.Q` can be compared; for enumerations you can write the member name) |
| `steps[].observe` | Every value in the list must have **occurred** in the variable at some time during this step (flashing, pulses) |
| `steps[].restart` | `"warm"` (RETAIN is kept) or `"cold"`, simulates a power cycle. **Field inputs also return to their initial value** (BOOL = FALSE, numbers = 0); write every input that is still true again in the `set` of the same step (e.g. `"estop_ok": true`). Inputs driven by equipment feedback rules are written back automatically |
| `fast_forward` | Default `true`: timer fast-forward (long-run scenarios finish within seconds, with the same results as per-scan execution, see [7.3](#73-long-simulations-timer-fast-forward)); `false` switches to per-scan execution |
| `feedback` | List of device feedback rules `[{"name", "when", "target", "delay", "off_delay"}]` (see [8.5](#85-device-feedback-model)) |
| `steps[].feedback` | `{"rule name": false}` disables / `true` enables a feedback rule (simulates a device fault / its repair) |
| `analog` | Range and engineering values of analog variables `{"AI_Level": {"range": "4-20mA", "scale": [0, 100], "unit": "%"}}` (see [10.4](#104-analog-scaling-and-scenarios)); not needed if there is a rack configuration |
| `spec`, `steps[].todo` | Used by scenario skeletons that are generated from a control spec (see [6.5](#65-ai-specification-interview-start-from-a-customer-requirement)) |

### 18.3 Keyboard shortcuts
<!-- zh:18.3 sha:cc56ff2412 -->
| Key | Function |
|---|---|
| `Ctrl`+`Enter` | Run the simulation |
| `Ctrl`+`Shift`+`Enter` | **Static check (靜態檢查)** |
| `Ctrl`+`/` | Toggle comment |
| `Tab` / `Shift`+`Tab` | Indent / unindent (to leave the editor, press `Esc` first, then Tab) |
| `Alt`+`0`~`6` | Switch to a tab (**Spec (規格)**, **Generate (產生)**, **Simulate (模擬)**, **Test (測試)**, **Export (匯出)**, **Documents (文件)**, **Settings (設定)**) |
| `Alt`+`Shift`+`0`~`6` / `Shift`+click on a tab | **Split view (雙頁籤)**: choose the tab in the right column |
| `Enter` | Tables of the spec: apply and move to the same column in the next row; **Open questions (待確認問題)**: go to the next question |
| `Alt`+`R` / `Alt`+`P` / `Alt`+`S` | Simulation: **Run (執行)** / **Pause (暫停)** / **Single scan (單步)** |

### 18.4 UI label glossary
<!-- zh:18.4 sha:edd719349d -->
The Web UI exists only in Traditional Chinese. For the names in the UI, the English manual always uses the translations in the table below. The last part of the table contains the fixed terms used in the text of the manual.

| Chinese label | English name | Where |
|---|---|---|
| `規格` | Spec | Tab |
| `產生` | Generate | Tab |
| `模擬` | Simulate | Tab |
| `測試` | Test | Tab |
| `匯出` | Export | Tab |
| `文件` | Documents | Tab |
| `設定` | Settings | Tab |
| `程式碼` | Code | Tab |
| `廠牌 Profile` | Vendor profile | Top bar |
| `雙頁籤` / `對調` | Split view / Swap | Top bar |
| `自動` / `亮色` / `暗色` | Auto / Light / Dark | Top bar |
| `檢查` / `模擬` / `情境` | Check / Simulation / Scenario | Status bar |
| `尚未執行` | Not run yet | Status bar |
| `ST 程式碼` | ST code | Editor |
| `靜態檢查` / `下載 .st` | Static check / Download .st | Editor |
| `問題 / 輸出` | Problems / Output | Editor |
| `錯誤` / `警告` | Error / Warning | Editor |
| `客戶需求 → 控制規格` | Customer requirement → Control spec | Spec |
| `需求文字` | Requirement text | Spec, Generate |
| `AI 草稿` / `回答待確認問題` / `用規格產生` | AI draft / Answer open questions / Generate from spec | Spec |
| `AI 擬出規格草稿` | Draft spec with AI | Spec |
| `載入範例需求` / `載入範例規格` | Load example requirement / Load example spec | Spec |
| `匯入 JSON` / `下載規格 JSON` / `清除` | Import JSON / Download spec JSON / Clear | Spec |
| `規劃摘要` | Plan summary | Spec |
| `建議機架` | Suggested rack | Spec → Plan summary |
| `LLM 填了沒有來源的內容 → 已改回 TBD` | Unsourced LLM content → reset to TBD | Spec → Plan summary |
| `待確認問題` | Open questions | Spec |
| `未回答` / `帶入回答再整理` | Unanswered / Apply answers | Spec → Open questions |
| `也請 LLM 依回答更新規格` | Also let the LLM update the spec | Spec → Open questions |
| `完整度` | Completeness | Spec |
| `待補` / `提醒` | To do / Note | Spec → Completeness |
| `規格內容` | Spec contents | Spec |
| `點位與接線極性` | I/O points and wiring polarity | Spec → Spec contents |
| `接點` / `TRUE 代表` / `斷線讀值` / `安全等級` | Contact / TRUE means / Value on wire break / Safety level | Spec → Spec contents |
| `設定值` / `逾時` / `啟停順序` / `互鎖` | Setpoints / Timeouts / Start/stop sequences / Interlocks | Spec → Spec contents |
| `安全功能與責任` / `責任歸屬` | Safety functions and responsibility / Responsibility | Spec → Spec contents |
| `檢視` / `編輯` / `復原` | View / Edit / Undo | Spec → Spec contents |
| `新增單元` / `刪除單元` / `合併到…` | Add unit / Delete unit / Merge into… | Spec → Spec contents |
| `重新規劃機架` | Re-plan rack | Spec → Plan summary |
| `JSON 編輯(進階)` / `套用 JSON` / `放棄修改` | JSON editor (advanced) / Apply JSON / Discard changes | Spec → Spec contents |
| `簽核` | Sign-off | Spec |
| `簽核人` / `簽核規格` / `重新簽核` / `簽核失效` | Signed off by / Sign off spec / Sign off again / Sign-off invalid | Spec → Sign-off |
| `產生此單元(單一程式)` / `檢查編輯器程式` | Generate this unit (single program) / Check editor program | Spec → Generate from spec |
| `情境骨架 → 測試頁` / `點位表 → 產生頁` / `建議機架 → 模擬頁` | Scenario skeleton → Test tab / I/O list → Generate tab / Suggested rack → Simulate tab | Spec → Generate from spec |
| `依單元建立多 POU 工作區` | Create multi-POU workspace by unit | Spec → Generate from spec |
| `需求輸入` | Requirements | Generate |
| `使用控制規格` / `規格單元` | Use control spec / Spec unit | Generate → LLM generation |
| `單一程式` / `多 POU 工作區` | Single program / Multi-POU workspace | Generate → Requirements |
| `點位表 CSV` / `點位預覽` | I/O list CSV / I/O preview | Generate → Requirements |
| `點位表 → VAR 宣告` | I/O list → VAR declarations | Generate → Requirements |
| `匯出標籤表` / `位址定址` | Export tag table / Addressing | Generate → Requirements |
| `位址依機架` | Addresses from rack | Generate → Requirements, Export |
| `新增 POU` / `清空工作區` | Add POU / Clear workspace | Generate → Multi-POU workspace |
| `由 LLM 依需求產生` / `使用既有程式碼(只驗證)` | Generate with LLM / Use existing code (verify only) | Generate → Multi-POU workspace |
| `單元情境` / `整合情境` | Unit scenario / Integration scenario | Generate → Multi-POU workspace |
| `從「測試」頁複製` | Copy from Test tab | Generate → Multi-POU workspace |
| `產生此 POU` / `驗證此 POU` | Generate this POU / Verify this POU | Generate → Multi-POU workspace |
| `未驗證` / `進行中` / `已驗證` / `驗證未通過` | Not verified / In progress / Verified / Verification failed | Generate → Multi-POU workspace |
| `合併 → 編輯器` | Merge → editor | Generate → Multi-POU workspace |
| `載入範例` | Load example | Generate → Multi-POU workspace |
| `儲槽轉送站` | Tank transfer station | Generate → Multi-POU workspace |
| `四柱同步升降平台(多軸 · 機架)` | Four-column synchronized lift (multi-axis · rack) | Generate → Multi-POU workspace |
| `小型地熱輔機(控制規格 · 機架)` | Small geothermal auxiliaries (control spec · rack) | Generate → Multi-POU workspace |
| `LLM 產生` | LLM generation | Generate |
| `使用 RAG 文件檢索` | Use RAG retrieval | Generate → LLM generation |
| `以「測試」頁情境驗證並修正` | Verify and repair with the Test tab scenario | Generate → LLM generation |
| `產生 ST` | Generate ST | Generate → LLM generation |
| `逐一產生 / 驗證` | Generate / verify all | Generate → LLM generation |
| `停止` | Stop | Generate → LLM generation |
| `非安全等級(Non-Safety-Rated)控制邏輯` | Non-safety-rated control logic | Generate → LLM generation, Export |
| `產生流程` | Generation timeline | Generate |
| `初稿` / `輪修正` | First draft / Repair round | Generate → Generation timeline |
| `差異` / `套用` / `還原原本的程式` | Diff / Apply / Restore previous program | Generate → Generation timeline |
| `平台規則` / `tokens 未回報` | Platform rules / Tokens not reported | Generate → Generation timeline |
| `調高「最大輸出 tokens」` | Raise max output tokens | Generate → Generation timeline |
| `現場電氣 / 接線假設` / `現場電氣 / 接線假設確認` | Field wiring assumptions / Confirm field wiring assumptions | Generate, Export |
| `已確認` / `未列出` / `清除勾選` | Confirmed / None listed / Clear checkmarks | Generate, Export |
| `虛擬 PLC` | Virtual PLC | Simulate |
| `執行` / `暫停` / `單步` | Run / Pause / Single scan | Simulate → Virtual PLC |
| `重設` / `斷電重啟` | Reset / Power cycle | Simulate → Virtual PLC |
| `停止` / `執行中` / `暫停` / `批次回放` | Stopped / Running / Paused / Batch replay | Simulate → Virtual PLC |
| `掃描週期 ms` / `批次週期數` | Scan cycle (ms) / Batch cycles | Simulate → Virtual PLC |
| `套用設備回授規則` | Apply device feedback rules | Simulate → Virtual PLC |
| `輸入` / `輸出` / `內部變數` | Inputs / Outputs / Internal variables | Simulate → Virtual PLC |
| `回授` / `待寫入` | Feedback / Pending write | Simulate → Virtual PLC |
| `機架(S7-1200)` | Rack (S7-1200) | Simulate |
| `機架組態` | Rack configuration | Simulate → Rack (S7-1200) |
| `設定機架` / `載入示範機架` / `清除機架` | Configure rack / Load demo rack / Clear rack | Simulate → Rack (S7-1200) |
| `試用:液位槽範例` | Try it: level tank example | Simulate → Rack (S7-1200) |
| `CPU(插槽 1)` / `訊號板 SB` | CPU (slot 1) / Signal board (SB) | Simulate → Rack (S7-1200) |
| `組態 JSON` / `下載 rack.json` | Configuration JSON / Download rack.json | Simulate → Rack (S7-1200) |
| `組態可安裝` / `已綁定` | Configuration valid / Bound | Simulate → Rack (S7-1200) |
| `切換為` | Switch to | Simulate → Rack (S7-1200) |
| `點位表 ↔ 程式` | I/O list ↔ program | Simulate → Rack (S7-1200) |
| `通道表` / `列出全部通道(含未綁定)` | Channel table / List all channels (including unbound) | Simulate → Rack (S7-1200) |
| `模擬值` / `量程` / `預設` | Simulated value / Range / Default | Simulate → Rack (S7-1200) |
| `類比輸入模擬` | Analog input simulation | Simulate → Rack (S7-1200) |
| `斷線` / `上溢` / `下溢` / `上衝` / `下衝` | Wire break / Overflow / Underflow / Overshoot / Undershoot | Simulate → Rack (S7-1200) |
| `波形` | Waveform | Simulate |
| `批次執行(輸入事件腳本)` | Batch run (input event script) | Simulate → Waveform |
| `時間長度` / `長時程模式` | Duration / Long-run mode | Simulate → Waveform |
| `執行並繪製波形` | Run and plot waveform | Simulate → Waveform |
| `全部` / `輸入` / `輸出` / `釘選` | All / Inputs / Outputs / Pinned | Simulate → Waveform |
| `全部顯示` / `選擇訊號` | Show all / Select signals | Simulate → Waveform |
| `全部勾選` / `全部取消勾選` / `清除釘選` | Check all / Uncheck all / Unpin all | Simulate → Waveform |
| `情境測試` | Scenario test | Test |
| `表格` | Table | Test → Scenario test |
| `載入情境 JSON 檔` / `執行情境` | Load scenario JSON file / Run scenario | Test → Scenario test |
| `全域不變式` | Global invariants | Test → Scenario test |
| `設定輸入` / `等待` / `預期輸出` | Set inputs / Wait / Expected outputs | Test → Scenario test |
| `設備回授規則` | Device feedback rules | Test → Scenario test |
| `ON 延遲` / `OFF 延遲` / `觸發` | ON delay / OFF delay / Triggers | Test → Scenario test |
| `新增步驟` / `新增回授規則` | Add step / Add feedback rule | Test → Scenario test |
| `通過` / `失敗` | Passed / Failed | Test → Scenario test |
| `CASE 狀態覆蓋率` | CASE state coverage | Test |
| `未覆蓋狀態` | Uncovered states | Test → CASE state coverage |
| `情境測試通過` / `情境測試未通過` / `情境測試結果已過期` | Scenario test passed / Scenario test failed / Scenario test result is out of date | Export |
| `可匯出` / `不支援` | Exportable / Not supported | Export |
| `方言警告` | Dialect warnings | Export |
| `下載` | Download | Generate → Requirements, Export |
| `預覽` / `重新檢查` | Preview / Recheck | Export |
| `機架視圖` / `TIA 標籤表(依機架)` | Rack view / TIA tag table (from rack) | Export |
| `RAG 文件庫` | RAG document library | Documents |
| `加入索引` / `清空` | Add to index / Clear index | Documents → RAG document library |
| `載入範例廠內 SOP` | Load example plant SOPs | Documents → RAG document library |
| `檢索測試` | Retrieval test | Documents |
| `搜尋` / `範例查詢` | Search / Example queries | Documents → Retrieval test |
| `試用:依範例 SOP 產生程式` | Try it: generate from the example SOPs | Documents |
| `填入範例需求、點位表與情境,勾選 RAG` | Fill in the example data and enable RAG | Documents |
| `LLM 設定` | LLM settings | Settings |
| `自動修正輪數` / `最大輸出 tokens` | Auto-repair rounds / Max output tokens | Settings → LLM settings |
| `輸入單價` / `輸出單價` | Input price / Output price | Settings → LLM settings |
| `離線示範` | Offline demo | Settings → LLM settings |
| `介面記憶` | UI memory | Settings |
| `記住程式碼草稿` / `清除記憶` | Remember code draft / Clear memory | Settings → UI memory |
| `關於` | About | Settings |
| `點位表` / `點位` / `標籤表` | I/O list / I/O point / tag table | Term |
| `控制規格` / `規格草稿` | control spec / draft spec | Term |
| `情境` / `步驟` / `不變式` | scenario / step / invariant | Term |
| `設備回授` / `快轉` / `長時程` | device feedback / fast-forward / long run | Term |
| `掃描週期` / `逐週期` | scan cycle / per scan | Term |
| `暖啟動` / `冷啟動` | warm restart / cold restart | Term |
| `機架` / `插槽` / `通道` / `燈號` | rack / slot / channel / LED | Term |
| `擴充模組` / `訊號板` | signal module (SM) / signal board (SB) | Term |
| `原始值` / `工程值` / `訊號值` | raw value / engineering value / signal value | Term |
| `回差` / `交叉檢查` / `方言` | hysteresis / cross-check / dialect | Term |
| `現場假設` / `功能層備援` | field assumption / functional backup | Term |
| `待實機` / `推定` | pending hardware validation / inferred | Term |
| `常開` / `常閉` / `自保持` / `復歸` | normally open (NO) / normally closed (NC) / seal-in / reset | Term |
| `題庫` / `參考解` | benchmark suite / reference solution | Term |
| `實例陣列` / `多重背景` / `背景 DB` | instance array / multi-instance / instance DB | Term |

---

The screenshots in this manual are created automatically by the UI tests (start `plc-st serve` first): sections 3 – 9, 11 and 12 by `tests/ui_d2.js`
(`NODE_PATH=$(npm root -g) node tests/ui_d2.js`), the user interface overview and the split view in sections 2 and 12 by `tests/ui_f1b.js`, and the other screenshots by the `tests/ui_*.js` of each function.
After a change of the UI, run them again to update the screenshots. The commands in the manual are parsed line by line and actually executed for verification by `tests/test_d2.py`. The table of contents is created from the headings by `python tools/manual_toc.py --write`;
`tests/test_f1b.py` checks the UI texts and the commands and anchors of the feature index.
