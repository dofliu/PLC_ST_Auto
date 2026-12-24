# 從客戶需求到 PLC:小型地熱發電示範機組輔機控制

**自行撰寫的匿名範例**:設備為虛構,所有數值都是示範值,不是任何實際專案,也不可直接用於實機。
控制範圍是汽輪機 / 發電機以外的輔機:汽水分離器、循環水泵(一用一備)、冷卻水塔、起停順序與控制盤。

這個資料夾示範一段客戶需求文字怎麼一路變成可匯入 TIA Portal 的 S7-1200 SCL,每一步都有檔案,全部可以離線重現(只有第 1 步的草稿來自真實 LLM)。
圖文版走查見使用手冊第 16 節。

```
request.txt ──AI 擬稿──▶ 01_draft.spec.json ──02_answers.txt(37 題回答)──▶ 規格 ──03_edits.json(61 項人工整理)──▶ 03_final.spec.json(簽核)
                                                                                                                      │
   geothermal.st ◀──合併── fb_*.st(四個 FB)+ main.st(自動接線)◀──依單元建立工作區 / 點位表 / 機架 ─────────────────┘
        │
        └──▶ 檢查、單元情境、整合情境(規格互鎖逐週期檢查)──▶ SCL、變數表、PLCopen
```

## 檔案
| 檔案 | 內容 | 誰寫的 |
|---|---|---|
| `request.txt` | 客戶需求(7 點) | 人 |
| `01_draft.spec.json` | AI 規格草稿:4 個單元、37 個待確認問題、17 項沒有來源的內容改回 TBD | 真實 LLM(下方說明),未修改 |
| `02_answers.txt` | 37 題的回答 | 人(示範工程師) |
| `03_edits.json` | 回答帶入後的 61 項人工整理,每一項附原因 | 人 |
| `03_final.spec.json` | 定稿規格:完整度 100 %、0 錯誤、已簽核 | `tools/build_geothermal.py` |
| `fb_separator.st`、`fb_plant_master.st`、`fb_pump_set.st`、`fb_cooling_tower.st` | 四個 FUNCTION_BLOCK(參考解) | 人 |
| `fb_*.unit.json`、`geothermal.scenario.json` | 單元情境(20 / 48 / 23 / 16 步)、整合情境(67 步) | 人 |
| `main.st`、`geothermal.st`、`geothermal.csv`、`rack.json` | 接線主程式、合併程式(468 行)、點位表(24 點)、機架組態 | `tools/build_geothermal.py` |
| `geothermal_ws.json` | 多 POU 工作區(`plc-st workspace`) | 人 |

**草稿怎麼來的**:2026-12-23 以 `plc-st spec draft @examples/geothermal/request.txt --provider openai --model gpt-5.4-mini` 執行 5 次,
五次都拆成 4 個單元,但名稱、點位數(25–45)與題數(37–56)每次不同;這裡採用第 2 次,**沒有人工修改**。
`gemini-2.5-flash` 執行 1 次,同樣拆成 4 個單元(26 題)。

## 走一遍
在 repo 根目錄執行(`plc-st` 與 `python -m plc_st` 相同)。

**1. AI 草稿**(需要金鑰;想直接用現成的草稿就跳過)
```
plc-st spec draft @examples/geothermal/request.txt --provider openai --model gpt-5.4-mini -o draft.spec.json
```

**2. 帶入回答** — 37 題寫回 62 個欄位;Q36「不會自己重新啟動」不是每個掃描週期都成立的條件,不能寫成互鎖,列為「未採用」並說明原因:
```
plc-st spec refine examples/geothermal/01_draft.spec.json --answers examples/geothermal/02_answers.txt -o refined.spec.json
plc-st spec workspace refined.spec.json -o ws.json
error: spec: 無法依單元建立工作區,請先處理 1 個問題:
- 輸出 MainSteamValveCmd 同時由單元 Separator、PlantMaster 驅動(雙線圈:後執行的會蓋掉前面的)。請把其中一個改名、把其中一個改成輸入(IN),或把這些單元合併
```
AI 的單元拆分看起來合理,但讓兩個單元都控制主汽閥 —— 這正是要由人整理的地方。

**3. 人工整理與簽核** — `03_edits.json` 的 61 項主要是:
- 主汽閥只由 `PlantMaster` 驅動,分離器改為輸出跳脫訊號 `SeparatorTrip`;單元之間的 8 個訊號改為內部訊號(6 個在草稿中配成實體輸出 `%Q`,2 個是新增的);
- 6 個點位改名,讓名稱和極性一致(`TRUE` = 未跳脫,名稱卻叫 `Pump1Trip`,很容易把停止條件寫反);
- 類比點由 REAL 改成 INT 原始值,補上量程;水槽的兩個浮球分成兩個點位;
- 補上主汽閥極限開關、15 秒閥逾時與 11 條互鎖,把回答的決定寫進功能清單。

```
python tools/build_geothermal.py --check          # 01 + 02 + 03_edits → 定稿,逐檔比對
plc-st spec check examples/geothermal/03_final.spec.json
完整度 100.0%(215/215)· 簽核:示範工程師 於 2026-12-23 簽核
```

**4. 依單元建立工作區,逐一驗證** — 主程式由規格自動產生,四個 FB 可以自己寫,或讓 LLM 依規格產生(`plc-st spec workspace` 的輸出就是 LLM 版工作區):
```
plc-st workspace examples/geothermal/geothermal_ws.json -o geothermal.st
[1/5] ✔ FUNCTION_BLOCK FB_Separator(既有程式)· check 0 error / 0 warning · 單元情境 PASS 20/20
[2/5] ✔ FUNCTION_BLOCK FB_PlantMaster(既有程式)· check 0 error / 1 warning · 單元情境 PASS 48/48 · CASE 6/6(100%)
[3/5] ✔ FUNCTION_BLOCK FB_CoolingWaterPumpSet(既有程式)· check 0 error / 1 warning · 單元情境 PASS 23/23 · CASE 4/4(100%)
[4/5] ✔ FUNCTION_BLOCK FB_CoolingTower(既有程式)· check 0 error / 0 warning · 單元情境 PASS 16/16
[5/5] ✔ PROGRAM GeoAux(既有程式)· check 0 error / 1 warning · 整合情境 PASS 67/67 · CASE 10/10(100%)
```
warning 是 TIA Portal 的方言提示(沒有列舉型別、位址要建在變數表),匯出 SCL 時會自動轉換。

**5. 合併後再測一次** — 規格的互鎖在每個掃描週期檢查,模擬 8 小時 17 分(計時器快轉,實際不到 1 秒):
```
plc-st check examples/geothermal/geothermal.st --profile siemens-s7-1200 --spec examples/geothermal/03_final.spec.json
plc-st test examples/geothermal/geothermal.st examples/geothermal/geothermal.scenario.json --spec examples/geothermal/03_final.spec.json --require-coverage
```

**6. 機架與匯出** — CPU 1214C DC/DC/DC + SM 1221 DI16 + SM 1231 AI4;DI 13、DQ 8、AI 3(含 20 % 預留為 16 / 10 / 4):
```
plc-st hw check examples/geothermal/rack.json --tags examples/geothermal/geothermal.csv
plc-st export examples/geothermal/geothermal.st --format scl -o geothermal.scl
plc-st tags examples/geothermal/geothermal.csv --format tia --rack examples/geothermal/rack.json -o geothermal_tags.xlsx
plc-st assumptions examples/geothermal/geothermal.st          # 23 項現場接線 / 安全責任,匯入實機前逐項確認
```

## 規格能抓到哪些錯誤
把參考解故意改錯 17 種(`tests/test_e17.py` 每次實測),四種方法各自抓到哪些:

| 寫錯的地方 | 程式與規格一致 | 規格互鎖(逐週期) | 單元情境 | 整合情境 |
|---|---|---|---|---|
| 急停極性寫反 | — | — | ✔ | ✔ |
| 停止鈕(NC)當成 NO | — | — | ✔ | ✔ |
| 漏接急停 | — | ✔ | ✔ | ✔ |
| 高高液位不跳脫 | — | ✔ | ✔ | ✔ |
| 跳脫沒有鎖定 | — | — | ✔ | — |
| 分離器跳脫不關主汽閥 | — | ✔ | ✔ | ✔ |
| 液位計斷線沒有處理 | — | ✔ | ✔ | ✔ |
| 換泵時兩台同時運轉 | — | ✔ | ✔ | ✔ |
| 運轉中水位過低不停泵 | — | ✔ | ✔ | ✔ |
| 沒有建壓就開主汽閥 | — | — | ✔ | ✔ |
| 先停泵才關主汽閥 | — | — | ✔ | ✔ |
| 停過的泵自己恢復運轉 | — | — | ✔ | ✔ |
| 風扇啟停寫反 | — | — | ✔ | ✔ |
| 設定值寫錯(85 → 95 %) | ✔ | ✔ | ✔ | ✔ |
| 補水逾時寫成 10 秒 | ✔ | — | ✔ | ✔ |
| 復歸後自動啟動(啟動鈕用準位) | — | — | ✔ | ✔ |
| 主汽閥沒有逾時保護 | — | — | ✔ | ✔ |

- 「規格互鎖」一欄**沒有用到任何預期輸出**,只靠規格的互鎖就抓到 7 種,都是最危險的那幾類(漏接急停、高高液位不跳脫、兩台泵同時運轉……)。
- 沒有一種方法能單獨抓到全部:「跳脫沒有鎖定」只有單元情境看得出來,因為整廠層級還有 `PlantMaster` 的鎖定擋著。
- 「停過的泵自己恢復運轉」是審查時在參考解本身找到的錯誤(v1.0 前分兩次修正):①急停時主汽閥還沒關到位就解除急停 ②高壓或分離器跳脫的鎖定中,關到位極限開關斷線 ——
  泵與風扇都會自己啟動,②連從來沒有按過啟動也會。現在的寫法是自保持:條件含泵自己上一週期的命令,只能繼續運轉、不能自己啟動。原本的情境等閥關到位後才檢查,所以沒抓到;
  規格互鎖只看「當下」的條件也抓不到 —— **停止條件解除的那一刻、以及鎖定中每一個回授訊號斷線,都要有自己的步驟**。
  隨機輸入測試(`tests/test_f2c.py`)另外檢查「沒有按啟動就不會開始運轉」。
- 急停極性寫反時機組根本無法啟動,互鎖當然都成立 —— 所以情境一定要有「正常啟動」的預期輸出。

## 安全責任
急停與分離器高壓跳脫由**認證安全繼電器以硬線執行**(直接切斷主汽閥電磁閥、泵與風扇接觸器的控制電源);本程式只讀取輔助接點並同步取消命令,是功能層備援,
不是安全等級程式。設定值、量程、逾時都是示範值,實際專案要由合格工程師依設備與法規決定。
