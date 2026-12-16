# 測試報告:E11 H5 匯出整合 — 位址依機架(S7-1200)

> 2026-12-16 · v1.0 階段 E11(H1 → H2 → H0 → H3a → H3b → H4 → **H5** → H6)。
> 機架與類比數字沿用 H1 型錄(Siemens S7-1200 系統手冊 03/2014,A5E02486680-AG)與 H4 換算,**尚未在實機確認**(HV-S11 / HV-S12)。

## 範圍
| 項目 | 內容 |
|---|---|
| 標籤表 | `export_tags(..., rack=)`、`plc-st tags --format tia --rack rack.json`、`POST /api/tags/export` 的 `rack`:TIA PLC 變數表**位址依機架** |
| 匯出頁 | `POST /api/export/status` 的 `rack` → 「匯出」頁「位址依機架」提示:程式 AT 位址與機架交叉檢查、類比通道量程、Profile 提醒 |
| 實機對照表 | `plc-st hw sheet rack.json [-o sheet.md]`:HV-S11 每個模組的預期位址 + 「實際位址」空欄、HV-S12 每個類比通道的測試點與預期原始值 / 輸出 |
| 實機驗證包 | `tools/hw_pack.py`:`rack/`(機架組態 + 液位槽範例)、index.md 機架摘要、`hv_s11_s12_sheet.md`、`hv_s11_tags_rack.xlsx`、`hv_s12_tags_rack.xlsx` |
| 其他格式 | Logix / GX Works3 / Sysmac / CODESYS 帶機架 → 內容不變,警告第一筆說明沒有套用(沒有型錄;Logix 另提醒 Alias 槽號依 Studio 5000 I/O 組態) |

## 設計重點
- **TIA 依機架的規則**(`tagexport.rack_rows`):
  1. 沒有位址的 BOOL 輸入 / 輸出 → 直接呼叫 `rack.assign()`(與 `plc-st hw assign` 同一段程式:CPU 內建 → 訊號板 → 插槽 2、3…,已有位址的通道跳過)。
  2. 配置不到的輸入 / 輸出改放 **%M** 並說明:BOOL 通道不足 →「機架 DI 通道不足(共 30 點),輸入暫放 %M…(實機上沒有接到端子)」;
     INT 等數值點 →「依機架只自動配置 BOOL 數位點(數值點可能是 HMI 設定值或計數);若是類比輸入請在點位表填位址(機架空的 AI 通道:…)」。
     **原本(沒有機架)的行為**是依方向放進 %I / %Q 區(例:INT 輸入 → `%IW2`,CPU 1214C 沒有這個位元組,實機上永遠不會變化);依機架時 I / Q 區只放機架上真的有的通道。
  3. 位址接到類比通道的點位 → 註解附 `[插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %]`(通道位置 + 量程 + 工程值,`analog.Channel.describe()`)。
  4. 全部點位與機架交叉檢查(`rack.check_points`,與 `hw check --tags` 相同)→ `hw:` 警告。
  5. 機架組態有錯誤(例:位址重疊)→ 拒絕匯出(同 `hw assign`),訊息列出前 3 個錯誤。
- **定址**:點位表位址照 `addressing`(`iec` = word 編號、`s7` = 位元組)解讀;指令列指定 `--rack` 時預設 `s7`(機架是 S7-1200),
  Web 依「位址定址」選單(預設依 Profile,與機架卡的交叉檢查相同)。配置寫回點位表的位址格式跟著定址(`%IX0.0` / `%I0.0`),TIA 一律輸出位元組定址。
- **匯出頁提示**:Siemens SCL 檔頭的 PLC 變數表位址 = 程式 AT 位址,所以提示列出 AT 位址與機架的交叉檢查(規則同 checker 的 `hw:`,警告可點擊跳行)與類比通道量程;
  其他格式沒有機架型錄,I/O 位址維持程式原文。Profile 不是 Siemens 時提醒以 IEC word 編號比對並建議切換。
- **實機對照表的預期值**:測試點(額定下限 / 中點 / 上限、上衝、上溢、下衝、斷線或下溢、不支援負值的負電壓)取 0.1(小量程 0.01)的整數倍,
  預期原始值與狀態直接由 `analog.Channel` 算出 → 與虛擬 PLC 的換算永遠一致;同一模組量程相同的通道合併成一張表。

## 單元測試 `tests/test_e11_h5.py`(22 項)
| 類別 | 測試 | 結果 |
|---|---|---|
| TIA 依機架 | 液位槽(沒有位址):7 點位址與 `hw assign` 相同(%I0.0–%I0.4、%Q0.0 / %Q0.1)、INT 輸入 `level` → %MW0 並列出空的 AI 通道、VAR 照舊 %MW2 | ✔ |
| TIA 依機架 | 沒有機架時 INT 輸入 → `%IW2`(不存在的位元組),依機架 → %MW0 | ✔ |
| TIA 依機架 | 31 個 BOOL 輸入(1 個已接 %I0.0):%I0.1 起 → CPU 最後 %I1.5 → 插槽 2 %I8.0–%I9.7 → 第 30 個改放 %M + 點數警告 | ✔ |
| TIA 依機架 | 類比註解 3 個(AI_Level / AI_Temp / AQ_ValvePos)、數位點與 VAR 註解不變;組態改量程(0–20 mA → 0…500 kPa)註解跟著變 | ✔ |
| TIA 依機架 | IEC 定址:`%IW64` = 位元組 128 = 插槽 4 AI.0 → TIA `%IW128` + 註解;配置的 `%IX0.0` → `%I0.0` | ✔ |
| TIA 依機架 | `tank_mistakes.csv`:`hw:` 警告與 `check_points` 逐字相同(9 個) | ✔ |
| TIA 依機架 | 組態位址重疊 → STError;型號不存在 → STError;JSON 文字 / Rack 物件 / dict 結果相同;info 可省略 | ✔ |
| 其他格式 | Logix / GX Works3 / Sysmac / CODESYS:內容與不帶機架相同(Logix 檔頭時間除外)、第一筆警告說明、`applied = False` | ✔ |
| CLI | `tags --format tia --rack` 預設 s7(類比註解正確);明確 `--addressing iec` → `hw:` 警告;沒有 `--rack` 時預設仍是 iec | ✔ |
| CLI | `tags --rack` 沒有 `--format` → exit 1,指向 `hw assign`;`hw sheet` stdout 與 `-o` 檔案內容相同 | ✔ |
| 對照表 | 型錄 7 種輸入量程:每個測試點的狀態(額定 / 上衝 / 上溢 32767 / 下衝 / 斷線 / 下溢 -32768 / 負值讀 0)與 `Channel` 一致 | ✔ |
| 對照表 | 3 種輸出量程:前 3 點 = 額定下限 / 中點 / 上限、上衝上限 = 上衝、32767 = 上溢、沒有重複 | ✔ |
| 對照表 | CPU 1215C + SB 1232 AQ1 + SM 1223 + SM 1234:每個位址列一列、訊號板與混合模組的類比表;組態警告列在表頭 | ✔ |
| Web API | `/api/tags/export` 帶 / 不帶 rack、GX Works3 帶 rack;`/api/export/status` 的 rack 摘要(12 點 0 警告、3 個類比)、位址改錯 1 警告、Profile iec 提醒、語法錯誤、組態無法解析、沒有 rack 不回傳 | ✔ |
| 驗證包 | `rack/` 與 `examples/rack/` 逐檔相同、index.md 機架摘要、對照表 = `R.sheet()`、兩個 xlsx 的位址與註解;清單 HV-S11 / HV-S12 的指令 | ✔ |
| UI / CI | 頁面元件與 `rack` 參數、CI 執行 `ui_e11_h5.js` | ✔ |

## UI E2E `tests/ui_e11_h5.js`(22 項,CI 已加入)
| 編號 | 測試 | 結果 |
|---|---|---|
| 01–02 | 沒有機架:「產生」頁沒有「位址依機架」、「匯出」頁沒有提示 | ✔ |
| 03 | 試用液位槽範例後:「位址依機架」預設勾選、說明 TIA 規則與「CPU 1214C DC/DC/DC + 4 個模組」 | ✔ |
| 04–06 | 沒有位址的點位表 → 送出機架組態、配置 7 點(%I0.0–%I0.4、%Q0.0 / %Q0.1)、level 暫放 %MW0 並列出空 AI 通道、狀態列摘要 | ✔ |
| 07 | 範例點位表 → 類比 3 點附通道與量程 | ✔ |
| 08 | 取消勾選 → 不送機架、沒有摘要(原本行為) | ✔ |
| 09 | Logix → 說明只套用 TIA,匯出第一筆提醒含 Alias 槽號 | ✔ |
| 10–11 | 「匯出」頁提示:S7-1200 · CPU 1214C DC/DC/DC + 4 個模組、✔ 12 個 I/O 位址都在機架通道上、類比 3 個、SCL / 其他廠牌說明 | ✔ |
| 12–13 | 程式 `%IW128` 改 `%IW200` → ⚠ 1 個 AT 位址與機架不符、點擊跳到第 19 行 | ✔ |
| 14 | Profile 改 iec → 建議切換為 siemens-s7-1200 | ✔ |
| 15 | 「TIA 標籤表(依機架)」→ 切到「產生」頁、TIA、勾選並匯出 | ✔ |
| 16–17 | 機架位址重疊 → 「匯出」頁 ✘ 組態錯誤;TIA 依機架匯出拒絕(400) | ✔ |
| 18–20 | 清除機架 → 選項與提示隱藏;重新載入 → 機架從記憶還原、選項出現 | ✔ |
| 21–22 | 手機(iPhone 13)不橫向溢出;沒有 JavaScript 錯誤 | ✔ |

開發時截圖發現手機上類比清單兩欄擠成窄欄 → 600 px 以下改為單欄;E10 的 UI 測試要求檢核卡緊接在匯出卡片上方(E10UI-12)→ 提示放在檢核卡之上。

## 回歸
| 項目 | 結果 |
|---|---|
| 全部單元測試 | **1376 項通過**(matiec 未建置,6 項略過;CI differential job 會跑) |
| UI E2E(相關) | `ui_e11_h5` 22/22、`ui_e11_h4` 34/34、`ui_e11_h3` 47/47、`ui_e11_h3b` 52/52、`ui_e10` 32/32、`ui_m38` 10/10、`ui_m39` 14/14 |
| `tools/ci_examples.py` | 29 支範例、10 個情境、1 個多 POU 工作區、1 個機架組態;失敗 0 |
| 題庫 `plc-st bench` | 30/30 |
| `tools/build_samples.py --check` | 一致 |
| `tools/hw_pack.py` | 117 個檔案、失敗 0(含 `rack/` 6 個檔案、對照表與 2 個依機架的 TIA 標籤表) |
| `tools/check_install.py --bin`(乾淨 venv 安裝 wheel) | 23/23(+2:`hw sheet`、`tags --format tia --rack`;本機未裝 lxml,`--no-xsd`) |

## 截圖 `docs/screenshots/e11_h5/`
| 檔案 | 內容 |
|---|---|
| `01_tags_rack.png` | 「產生」頁:勾選「位址依機架」匯出 TIA 標籤表 → 7 點依機架配置、level 暫放 %MW0 並列出空的 AI 通道 |
| `02_export_rack.png` | 「匯出」頁「位址依機架」:✔ 12 個 I/O 位址都在機架通道上、3 個類比通道的量程 |
| `03_export_rack_warn.png` | AI_Level 改成 %IW200 → ⚠ 1 個 AT 位址與機架不符(可點擊跳行) |
| `04_mobile.png` | 手機:提示換行排列 |

## 待實機 / 後續
- **HV-S11**:匯入 `hv_s11_tags_rack.xlsx`,位址與裝置總覽一致;對照表「實際位址」欄填寫(插槽 3–9 與類比模組的推定位址)。
- **HV-S12**:匯入 `hv_s12_tags_rack.xlsx` 後類比點註解是否完整保留(TIA 註解欄長度上限);對照表的類比測試點實際讀值。
- **後續**:SCL 匯出檔頭的 PLC 變數表也可加上通道 / 量程註解(目前只在「匯出」頁提示列出);機架組態仍只存在瀏覽器與 `rack.json` 檔
  (多 POU 工作區 / 專案檔整合留待 v1.1 評估);其他廠牌(Logix 槽位、MELSEC X/Y、Omron、CODESYS)有型錄再做。
