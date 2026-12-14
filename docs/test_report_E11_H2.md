# 測試報告 E11 H2:機架組態與位址配置、點位表交叉檢查

日期:2026-12-14

來源:todo.md「📌 v1.0 衝刺計畫」階段 E11 的第二步(細節見「📌 實體 PLC 機型與模組」H2 與 H1 完成時寫下的下一步)。

完成條件:組態 JSON(CPU + 訊號板 + 各插槽模組,型號用 `hwcatalog.find()`,可逐模組覆蓋起始位址)→ 檢查插槽數 ≤ CPU 可接數、
訊號板 ≤ 1、覆蓋後位址不重疊 → 以 H1 型錄展開每個通道的 S7 位元組位址 → 與點位表交叉檢查(點數超出、位址不在任何模組 / 不存在的通道、
類比點接到數位通道、型別不符、兩個點位接同一通道)→ 檢查器 / 點位表預覽警告(前綴 `hw:`)、CLI `plc-st hw check`,順帶 5 V 匯流排電流預算;
**不做 UI(H3)**。其他廠牌目前沒有型錄 → H2 只做 S7-1200,其餘維持文字說明。

## 實作內容

### 新模組 `plc_st/rack.py`
- **組態**(範例 `examples/rack/s7_1200_demo.json`,原型組合 CPU 1214C DC/DC/DC + SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ2):
  ```json
  {"name": "…", "catalog": "s7_1200", "cpu": "CPU 1214C DC/DC/DC", "sb": null,
   "slots": {"2": "SM 1221 DI16", "3": "SM 1222 DQ16", "4": "SM 1231 AI4", "5": "SM 1232 AQ2"}}
  ```
  型號可寫代號、名稱或訂貨號;每個位置也可寫 `{"model": "SM 1231 AI4", "start": {"AI": "%IW96"}}` 覆蓋起始位址
  (位元組編號或位址字串;只有一種 I/O 的模組可寫 `"start": 96`),摘要「依據」欄顯示「自訂」。
- `build(config)`:**結構錯誤丟 STError**(不是合法 JSON / 物件、未知欄位(例 `slot` 打錯)、缺 cpu、cpu 不是 CPU 或不存在 / 不明確、
  slots 不是物件、位置寫法不對);**其餘問題收進 `rack.issues`**,一次列出全部:
  - 錯誤:插槽號不是數字 / 不在 2–9(插槽 1 提示是 CPU)、插槽重複、型號不存在、種類不對(插槽只能放 SM、`sb` 只能放訊號板)、
    超出 CPU 可接數(CPU 1211C 不能接、1212C 只有插槽 2–3)、起始位址覆蓋不合法(類比要偶數、超出程序映像區 1024 位元組、
    模組沒有該種 I/O、多種 I/O 卻只給一個數字、位址區不對或不是位元組開頭)、**覆蓋後位址重疊**(列出兩個模組與共用的位元組)、
    **5 V 背板匯流排耗電超過 CPU 可供電流**。
  - 警告:插槽中間空著(S7-1200 擴充模組以匯流排連接器一個接一個裝,實體上不能跳過插槽;標「待實機」)。
- 位址配置:每個位置每種 I/O 一列(與 H1 `default_io()` 相同欄位 + 位置 / 模組),再展開成**每個通道**
  (`%I0.0`…、`%IW128`…,含序號);重疊的位元組只算第一個模組的通道。`rack.totals`(DI / DQ / AI / AQ 通道數)、
  `rack.bus`(模組耗電 / CPU 可供)、`summary()`(JSON;CLI `--json`、Web API、H3 共用)。
- `check_points(rack, points, addressing, lang)`:點位交叉檢查(全部是警告;英文給 checker 與 LLM 修正迴圈、中文給點位表與 CLI):

  | 代號 | 情況 | 例 |
  |---|---|---|
  | `no-module` | 位址不在任何模組上(列出該區已配置的範圍;輸入「永遠不會變化」/ 輸出「不會接到任何端子」) | `%I2.0`、`%Q4.0` |
  | `no-channel` | 在模組佔用的位元組內,但通道不存在 | CPU 1214C 只有 14 點 DI → `%I1.6` |
  | `bit-on-analog` | 位元位址落在類比通道的位元組 | `%I64.0` → CPU 內建 AI 0(`%IW64`) |
  | `number-on-digital` | INT 等數值型別接到數位模組(`BYTE` / `WORD` / `DWORD` 整組讀取數位點**不警告**) | `INT %IW8` |
  | `analog-access` | 與類比通道對不齊:奇數位址、`%ID` 一次讀兩個通道、`%IB` 只讀半個 | `%IW129`、`%ID128`、`%IB66` |
  | `analog-type` | 類比通道宣告為 `WORD` / `UINT`(下衝負值會變成大正數,建議 `INT`) | `WORD %IW64` |
  | `type-size` / `type-place` | 型別與位址大小不符 / 型別不能放 I/O 位址(只在點位表檢查;程式由 checker 既有錯誤處理,不重複) | `BOOL %IW64`、`TON %I0.1` |
  | `duplicate` | 兩個點位接同一通道(位元或類比字;整組讀取與位元的別名不算) | 兩個 `%I0.0` |
  | `partial` | 整組讀取有部分位元組不在模組上 | `DWORD %ID0`(CPU 1214C 只到位元組 1) |
  | `count` | 數位輸入 / 輸出 BOOL 點數(沒位址的依方向、有位址的依 `%I` / `%Q`)多於機架通道數 | 31 個輸入 vs 30 個 DI |

  `%M` 與無法解析的位址不檢查;`addressing="iec"` 時以 IEC word 編號比對(`%IW32` = 位元組 64),訊息中的範圍也換成 IEC 寫法;
  中文訊息經 `tidy()` 去掉中文字之間的空白(模板一律以空白分隔)。
- `points_from_decls()` / `program_points()`:程式中 `AT` 宣告(PROGRAM、全域、FB / FUNCTION 內)→ 點位;**陣列逐元素展開**
  (位址依大小連續,邊界可用常數),同一陣列的同類問題合併成一筆並附「另有 N 個元素」。
- `assign(rack, csv)`:沒有位址的 **BOOL 輸入 / 輸出**依序配置到空的 DI / DQ 通道(CPU 內建 → 訊號板 → 插槽 2、3…),已有位址的點位保留、
  其通道不再配置;INT 等數值點位不自動配置(題庫 30 題的 `INT,OUT` 多半是計數 / 步驟號、`INT,IN` 常是設定值或已換算的工程值,
  自動接到類比通道會錯),列在「未配置」並提示手動填 `%IW` / `%QW`;通道不足列出;寫回 CSV 時保留原欄位與引號,沒有 address 欄就新增
  (也認得 `addr` / `位址`)。點位表有錯誤時先丟 STError。

### 整合
- `checker.check(src, profile, rack=None)`:有機架時加 `hw:` 警告(英文、帶宣告行號);profile 與機架不同時提醒
  (`rack is a siemens-s7-1200 configuration … check the program with --profile siemens-s7-1200`);機架組態有錯誤時摘要一行。
  沒有機架時行為完全不變。
- `tags.preview_tags(text, rack=None, addressing="s7")`:有機架時每列加 `hw`(訊息清單)、結果加 `hw: {warnings, issues}`;
  沒有機架時輸出與原本相同(既有 UI 不受影響;H3 再顯示)。
- CLI:
  ```
  plc-st hw check rack.json [--tags points.csv] [--addressing s7|iec] [--json] [--strict]
  plc-st hw assign rack.json --tags points.csv [-o out.csv] [--addressing s7|iec]
  plc-st check prog.st --rack rack.json [--profile …]      # 沒指定 --profile 時用機架的 siemens-s7-1200
  ```
  `hw check`:機架摘要表(位置 / 型號 / I/O / 位址 / 依據)、通道合計、5 V 匯流排、組態檢查、點位表交叉檢查;
  組態錯誤或點位表本身有錯 → exit 1,交叉檢查是警告(`--strict` 時 exit 1)。
- Web API:`POST /api/hw/rack`(`{rack, csv?, addressing?}` → 機架摘要 + 通道 + 交叉檢查)、`/api/check` 與 `/api/tags/preview` 可帶 `rack`;
  組態錯誤回 400。
- 範例 `examples/rack/`:`s7_1200_demo.json`、`tank_s7_1200.csv`(位址都對)、`tank_mistakes.csv`(故意寫錯,每一列一種問題)、
  `tank_unassigned.csv`(沒有位址,示範 `hw assign`)、`tank_s7_1200.st`(液位槽進料,宣告由 `plc-st tags` 產生,check + 機架 0 個 `hw:` 警告;
  3 項 ASSUMPTIONS)。`tools/ci_examples.py` 新增:每個 `examples/rack/*.json` 組態 0 問題、同資料夾點位表(`*_mistakes.csv` 除外)與 `.st` 交叉檢查 0 警告。
- `tools/check_install.py` +1 項(安裝版 `hw check` 範例:64 個通道、9 個警告)。
- 實機驗證清單 HV-S11(仍為 53 項)加上 `plc-st hw check examples/rack/s7_1200_demo.json` 對照、TIA 位址不同時寫進組態檔 `start` 再檢查、插槽留空時 CPU 反應的記錄;`tools/hw_pack.py` 同一項目第二個同類指令改存 `<編號>_hw_<子指令>.txt`(原本會覆蓋 `hv_s11_hw.txt`),驗證包 107 個檔案。

## 驗證

### `tests/test_e11_h2.py` 49 項
| 類別 | 內容 |
|---|---|
| RackConfig(8) | 範例機架 0 問題、5 個位置、通道合計、匯流排 430 / 1600 mA;代號 / 訂貨號 / 簡寫與數字或字串插槽鍵結果相同;**12 種結構錯誤丟 STError**;**16 種組態錯誤各收集成一筆**(插槽 1 / 10 / x、SB 或 CPU 放插槽、型號不存在、SM 當訊號板、1211C / 1212C 插槽限制、6 種起始位址錯誤)+ CPU 的 start 錯誤丟出;覆蓋後重疊(數位 1 位元組、類比 4 位元組,重疊通道歸第一個模組);插槽空著警告;匯流排預算(改小 CPU 可供電流 → 錯誤;最滿組態 1530 mA 不超過);覆蓋起始位址(字串、整數、小寫種類) |
| Addresses(3) | 範例機架 64 個通道逐一比對;**13 種 CPU、9 種 SB、18 種 SM × 插槽 2–9 共 144 種**的展開結果與 H1 `default_io()` 相同;最滿機架(CPU 1215C + SB + 8 個模組)通道不重複 |
| CrossCheck(13) | 範例點位表 0 警告;故意寫錯的點位表 9 個警告逐行比對代號與訊息;數位整組讀取 / 部分不在模組 / 數值接數位;通道不存在與類比位元組(含插槽 5 的輸出);類比存取 5 種;型別與大小(type_check 關掉時不報);重複通道(位元、類比、`%QX0.0` = `%Q0.0`);`%M` 與壞位址略過;點數超出(輸入 31 / 30、輸出 27 / 26、有位址與 `%M` 的計算方式、count 可關);IEC word 定址;英文訊息;中文空白整理 |
| Arrays(2) | 陣列展開(位元、字、常數邊界、多維、IEC 定址);合併訊息(「另有 7 個元素」、兩個陣列接同一組類比通道) |
| CheckerIntegration(6) | `hw:` 警告行號與內容、都是 warning、沒有機架時不變、JSON 文字;profile 不符與組態錯誤摘要;型別錯誤不重複;語法錯誤 / 組態結構錯誤;全域與 FB 內的 AT;**範例程式 0 個 hw 警告且模擬正確**(啟動後泵浦 ON、50 % → AQ 13824),宣告與點位表位址一致 |
| TagPreview(4) | 有機架時每列 `hw` 與總數;沒有機架時輸出不變;有錯誤的列略過;IEC 定址 |
| Assign(5) | 範例 7 個配置、1 個未配置(INT)、結果再檢查 0 警告、行數不變;保留既有位址、`addr` 欄、空白列、引號內逗號;通道不足;IEC 寫法與「CPU → 訊號板」順序;壞點位表 / 定址拒絕 |
| Cli(5) | `hw check` 摘要表與各段文字、`--tags` 乾淨 / 9 個警告、`--strict`;組態錯誤 exit 1、結構錯誤只到 stderr、點位表錯誤 exit 1、`--json`;`hw assign -o`、`--addressing iec`、組態錯誤拒絕配置;`check --rack`(預設用機架 profile、profile 不符警告、沒有機架時無 hw);parser |
| WebApi(2) | `/api/hw/rack`(含 csv、JSON 文字、與 `report()` 相同、缺 cpu 回 400);`/api/check`、`/api/tags/preview` 帶 / 不帶 rack、組態錯誤 400 |
| Examples(2) | 範例檔內容;故意寫錯的點位表涵蓋 7 種問題;ci_examples 有涵蓋機架範例 |

開發中抓到的問題:第一次全套測試 `test_e10` 的誤報稽核(範例中只有 `sop_conveyor.st` 有 ASSUMPTIONS)因新範例程式刻意列了 3 項假設而失敗
→ 稽核清單加入 `examples/rack/tank_s7_1200.st: 3`;自己的測試資料有兩處寫錯(兩個陣列刻意重疊卻預期沒有重複、輸出模組寫成 `%ID144`),
程式行為正確,改測試資料。

### 回歸
| 項目 | 結果 |
|---|---|
| 全部單元測試 | **1288 項通過**(+49;本機未建置 matiec,6 項交叉驗證略過,CI differential job 會跑;本次未改虛擬 PLC / 匯出器) |
| 範例 | `tools/ci_examples.py --no-xsd`:29 支範例 + 9 情境 + 1 工作區 + **1 個機架組態** 0 失敗 |
| 題庫 / 標準函式庫 / 型錄文件 | `python -m plc_st bench --no-xsd` 30/30、`tools/stdlib_probe.py` 112/112、`tools/build_hw_doc.py --check` OK |
| wheel 安裝檢查 | 本機 `pip wheel` → 乾淨 venv 安裝 → `tools/check_install.py --bin … --no-xsd` **19/19**(+1:安裝版 `hw check`);wheel 內含 `plc_st/rack.py` |
| UI E2E | 本次沒有改 `index.html`(API 只新增選用欄位);本機重跑點位表 / 匯出相關 ui_d2b 15/15、ui_m39 14/14、ui_m34 18/18 與主套件 ui_e2e **130/130**,CI ui-e2e job 照常跑全部套件 |
| 實機驗證包 | `tools/hw_pack.py` 107 個檔案(+1 `hv_s11_hw_check.txt`);`tests/test_d3.py` 通過(清單指令可解析、驗證包無失敗)。開發中 test_d3 抓到清單開頭說明裡反引號包住的 `plc-st hw check`(沒有參數)被當成要執行的指令 → 改為不加反引號 |
| 靜態檢查 | pyflakes:`plc_st/rack.py`、`tests/test_e11_h2.py` 與修改過的模組 0 問題 |

## 截圖(`docs/screenshots/e11_h2/`)
H2 沒有 Web UI(機架視圖是 H3),截圖為指令實際輸出的終端機畫面(HTML 等寬字型算圖,deviceScaleFactor 2):

| 檔案 | 內容 |
|---|---|
| `01_hw_check.png` | `plc-st hw check examples/rack/s7_1200_demo.json --tags examples/rack/tank_mistakes.csv`:機架摘要(手冊 = 綠、推定 = 黃)、通道合計、5 V 匯流排、組態檢查,以及故意寫錯的點位表 9 個 `hw:` 警告 |
| `02_hw_assign_check.png` | `plc-st hw assign`(7 個 BOOL 點位配置到 CPU 內建 DI / DQ、INT 未配置)→ 配置後 `hw check --strict` 0 警告 → `plc-st check wrong_at.st --rack …`(程式 AT 位址:同一通道、沒有模組、`%ID` 對不齊、陣列超出 SM 1222 DQ16 合併成一筆) |

## 已知限制與後續
- 只有 S7-1200 型錄;MELSEC X/Y、Logix `Local:槽:I.Data`、Omron 單元變數、CODESYS 的位址配置規則維持文字說明(沒有型錄可驗證)。
- **待實機**:插槽 3–9 與類比模組的預設位址是推定(HV-S11);TIA Portal 若依模組加入順序配置位址,用組態檔的 `start` 對照裝置總覽修改。
  插槽中間空著時實機的行為(組態不符錯誤或模組錯位)也待實機確認。
- 24 V 感測器電源預算未做(型錄只有 CPU 可供電流,沒有每個模組的 24 V 耗電)。通訊模組 CM 不在型錄,匯流排預算不含 CM。
- `generate` 目前不帶機架組態(LLM 產生時不知道通道位址);可在 H5 或之後評估把通道表放進 prompt。
- 下一步依計畫:**H0 Blender 模型庫** → H3 UI 機架視圖(會用到 `/api/hw/rack` 與 `preview_tags(rack=…)` 的 `hw` 欄位)→ H4 → H5 → H6。
