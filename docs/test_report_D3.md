# D3 測試報告:實機驗證清單

日期:2026-12-08(台北時間)・ 項目:v1.0 衝刺計畫 D3

## 目標
把 `todo.md` 與各測試報告中散落的「待實機」項目,整理成使用者可逐項照做、勾選、回報的實機驗證清單
(廠牌/軟體版本、匯入步驟、預期結果、範例檔)。

## 產出
| 檔案 | 內容 |
|---|---|
| `docs/hardware_validation_checklist.md` | **44 項**:TIA Portal 8、Studio 5000 9、GX Works3 5、Sysmac 5、CODESYS/TwinCAT 7、行為探測 9、OpenPLC 1;總覽表(來源里程碑、範例檔、P1–P3 優先)、每項的環境欄/匯入步驟/預期結果/不符時記錄,第 9 節「結果 → 後續修改」對照表 |
| `examples/hw_validation/*.st` | 11 支探測程式(不需接線,自己產生脈衝、結果放在輸出變數):KD1 CTD 下限、KD2 F_TRIG 首次掃描、KD3 .5 捨入、KD6 `DINT_TO_TIME` 單位、KD9 INT 中間值、A2a 有號 SHR / 字串範圍、C2 `step` 關鍵字、C1 TON 週期、M-D5 TIME 整秒、L5X 陣列(M29/M36) |
| `tools/hw_pack.py` | 驗證包產生器:執行清單中每個 export / tags / check 指令(43 個輸出檔),探測程式另外匯出 5 種格式到 `probes/`,`index.md` 列出檔案與匯出警告,`--zip` 打包;清單與匯出器不同步時 exit 1 |
| `tests/test_d3.py` | 單元 28 項 |
| `tests/ui_d3.js` | UI E2E 11 項,截圖 `docs/screenshots/d3/` |

### 清單涵蓋的待實機來源
todo.md:M29、M33、M34、M35、M36、M37、M38、M39、M42、M43/M43b;交叉驗證報告:KD1、KD2、KD3、KD6、KD9、M-D5;
測試報告:A2a(有號 SHR、字串範圍)、A2b(各 profile 型別)、C1(計時器週期、TOF 上電)、C2(`step`)、C3(TOD、RETAIN)。
另外每個廠牌加上「基本匯入」(BM-01,P1)與「計時器 FB 實例」(BM-02)兩項——之前沒有任何一項確認過最基本的匯入。
`tests/test_d3.py::TodoCoverage` 會在 todo.md 新增「待實機」而清單沒有對應項目時失敗。

### 預期值經過實際執行
清單中「虛擬 PLC:`plc-st run …` → `x=…`」16 行由 `VplcExpectations` 逐一執行比對;「matiec:…」9 行由
`MatiecExpectations` 以 matiec 實際編譯執行比對(本機已建置 matiec;CI differential job 也會跑)。
探測程式開頭註解的虛擬 PLC 值也會比對(使用者在廠牌 IDE 裡只看得到註解)。matiec 實測結果:

| 探測 | 虛擬 PLC | matiec |
|---|---|---|
| KD1 CTD | `cv_out=-2` | `cv_out=0` |
| KD2 F_TRIG | `ft_first=FALSE` | `ft_first=TRUE` |
| KD3 REAL_TO_INT(2.5 / −2.5) | 3 / −3 | 2 / −2 |
| KD6 `DINT_TO_TIME(1500)` | `T#1s500ms` | `T#25m` |
| KD9 `INT_TO_DINT(300*300)` | 90000 | 24464 |
| C1 TON 50 ms @10 ms | 第 6 次掃描 | 第 6 次掃描 |
| M-D5 `T#500ms + T#500ms >= T#1s` | TRUE | FALSE |
| A2a `SHR(INT)` | −4 | **編譯失敗**(新發現,見下) |
| C2 `step` 變數 | 可執行 | 編譯失敗 |

## 撰寫清單時發現並修正的缺陷
| 編號 | 缺陷(修正前實測) | 修正 |
|---|---|---|
| D3-F1 | **L5X 匯出靜默丟掉陣列初值**:`m : ARRAY[0..1,0..2] OF INT := [1,2,3,4,5,6]` 匯出後 Tag 沒有 `<Data>`,匯入 Studio 5000 全部為 0,虛擬 PLC 的 `m_sum = 7` 到實機會是 0;AOI 區域陣列(`examples/aoi_l5x.st` 的 `Accum.buf := [1,2,3,4]`)同樣被丟掉;`VAR CONSTANT` 陣列則一律拒絕匯出 | 基本型別陣列輸出 `<Data Format="Decorated"><Array DataType Dimensions="2,3" Radix><Element Index="[i,j]" Value/>…`(列優先、`n(v)` 重複、未列出補 0、TIME → DINT 毫秒、REAL 用 Float);AOI 區域標籤輸出 `DefaultData`;元素不是字面量或超出 Logix 範圍時報錯而不是靜默丟掉;常數陣列可匯出。格式待實機 HV-R4 |
| D3-F2 | STRING / STRUCT / FB 實例的初值(例 `msg : STRING := 'READY'`)匯出 L5X 時同樣被丟掉,且**沒有任何提示** | Rockwell 方言警告「initial value of msg (STRING) is not exported to L5X … set the value in Studio 5000 or assign it on the first scan (IF S:FS THEN … END_IF)」;`check --profile rockwell` 與匯出卡片都會顯示;VAR_TEMP(由本體開頭指派)與其他廠牌不警告 |
| D3-F3 | Logix 方言建議「use a TIMER tag with the TONR instruction」:ST 的 TONR / TOFR / CTUD 使用 `FBD_TIMER` / `FBD_COUNTER`(`TIMER` / `COUNTER` 是階梯圖指令用的;R_TRIG 的建議原本就寫 `FBD_ONESHOT`) | 訊息改為 FBD_TIMER / FBD_COUNTER;匯出的標籤型別仍為 TIMER,待實機 HV-R2 確認後再改(第 9 節對照表) |
| D3-F4 | 匯出頁預覽停在舊程式:預覽 L5X 後換程式碼,卡片已更新但下方預覽仍是上一支程式的內容 | 記住正在預覽的格式,卡片重新整理時同步更新預覽;該格式變成不支援時隱藏預覽 |

新發現、未修改(列入下一步):IEC 規定 SHL/SHR/ROL/ROR 輸入為 ANY_BIT,matiec 拒絕 `SHR(INT)`,檢查器目前沒有可攜性警告(HV-A1 會確認 TIA/CODESYS 行為)。

## 測試結果
| 項目 | 結果 |
|---|---|
| 單元測試 `python -m unittest discover -s tests`(Python 3.13,matiec 已建置,0 略過) | **852 項通過**(原 824 + D3 28;交叉驗證 78 支實際執行) |
| `tests/test_d3.py` | 28/28:清單結構 5、待實機覆蓋 3、驗證包 2、虛擬 PLC 預期值 3、matiec 預期值 1、L5X 陣列初值 9、Rockwell 初值警告 3、Logix 計時器建議 1、手冊連結 1 |
| `python tools/hw_pack.py -o hw_pack --zip` | exit 0;43 個清單輸出 + 11 支探測 × 5 格式(PLCopen 11/11 通過 TC6 XSD) |
| UI E2E `tests/ui_d3.js` | **11/11** |
| UI E2E 回歸(其餘 21 套) | 385/385(ui_e2e 130、ui_d2 31、ui_m40 19…;預覽修正後重跑) |

既有測試調整:`test_a2b`(2 處)、`test_d2`(手冊指令輸出 1 處)改為新的 FBD_TIMER / FBD_COUNTER 訊息;`test_d2` 拿掉對清單檔的路徑例外。

## UI 實測(`tests/ui_d3.js`)
| # | 項目 | 結果 |
|---|---|---|
| D3-01 | l5x_arrays.st 靜態檢查無錯誤 | PASS |
| D3-02 | 模擬 7 週期 m_sum=7、snap0=50、snap4=10(同清單 HV-R5) | PASS |
| D3-03 | Rockwell L5X 卡片可匯出 | PASS |
| D3-04 | L5X 預覽含 `<Array … Dimensions="2,3">` 與元素 `[1,2]`=6 | PASS |
| D3-05 | L5X 預覽含 COP 改寫與 AOI 陣列 InOut | PASS |
| D3-06 | Rockwell 卡片:STRING、STRUCT 初值不會匯出的警告,INT 不警告 | PASS |
| D3-07 | Rockwell 卡片:TON → FBD_TIMER + TONR | PASS |
| D3-08 | PLCopen 卡片不受影響 | PASS |
| D3-10 | 換程式後 L5X 預覽自動更新 | PASS |
| D3-11 | 預覽中的格式變成不支援時隱藏預覽 | PASS |
| D3-09 | 全程無 JS 錯誤 | PASS |

## 截圖(`docs/screenshots/d3/`)
- `01_sim_l5x_arrays.png`:探測程式在虛擬 PLC 的結果
- `02_export_l5x_array_init.png`:L5X 預覽中的陣列初值 `<Array>`
- `03_rockwell_init_warnings.png`:Rockwell 卡片的初值警告與 FBD_TIMER 建議,預覽已跟著換成新程式

## 其他變更
- `docs/user_manual.md`:第 9.1 節連到清單與 `tools/hw_pack.py`,開頭注意事項改指向清單。
- CI:differential job 加跑 `tests.test_d3.MatiecExpectations`;UI E2E 步驟加入 `ui_d3.js`。

## 限制
- 清單中各廠牌軟體的操作步驟依公開文件與一般操作整理,選單名稱可能因版本不同;**本次沒有任何實機或廠牌軟體可用,清單本身也未經實機演練**。
- D3-F1 的 `<Array>` 格式、D3-F3 的 FBD_TIMER 都依 Rockwell 文件慣例撰寫,同樣列為待實機(HV-R4、HV-R2)。
