# LLM 產生 ST 對照評測

日期:2026-12-26 21:17　每案重複:3 次　自動修正上限:2 輪　輸出上限:16384 tokens

> 判定條件寫在 `plc_st/llm_eval.py`,在看到任何產出之前就固定;PASS = 最終無靜態檢查 error 且所有行為檢查通過。
> 「一次正確」= 第 0 輪就沒有 error(未經修正)。LLM 每次輸出不同,通過率請以重複次數解讀。

## 總覽

> ERROR = API 呼叫失敗(網路、額度、HTTP 錯誤)等環境問題,不是模型產生的程式有錯;通過率分母仍含 ERROR,請另看該欄。

| 模型 | 通過 | 通過率 | 一次正確 | 平均修正輪數 | 平均秒數 | API 呼叫 | 輸入 token | 輸出 token | 估計費用 | ERROR |
|---|---|---|---|---|---|---|---|---|---|---|
| `claude-haiku-5-5` | 79/132 | 60% | 71/132 | 0.08 | 20.1 | 143 | 240,056 | 618,919 | — | 0 |
| `claude-sonnet-5-5` | 106/132 | 80% | 94/132 | 0.09 | 14.1 | 144 | 234,061 | 266,879 | — | 0 |

## 分組

| 模型 | TC 功能案例 通過 | BM 實務題庫 通過 |
|---|---|---|
| `claude-haiku-5-5` | 23/42 (55%) | 56/90 (62%) |
| `claude-sonnet-5-5` | 33/42 (79%) | 73/90 (81%) |

### 實務題庫未通過項目(次數)

> 一題可能同時有多項不通過;「執行例外/ERROR」= 產生的程式無法在虛擬 PLC 執行、無法擷取程式碼,或 API 呼叫失敗(ERROR)。「安全不變式」= 情境中逐週期檢查的互鎖/安全條件被違反(最需要注意)。「僅晚 1 週期」= 診斷:情境不符全部只是比期望晚 1 個掃描週期(同輸入多掃 1 次即符合),仍判 FAIL。

| 模型 | 點位不一致 | check error | 情境不符 | 其中僅晚 1 週期 | 安全不變式 | PLCopen XSD | 匯出 <3 | 執行例外/ERROR |
|---|---|---|---|---|---|---|---|---|
| `claude-haiku-5-5` | 0 | 0 | 34 | 13 | 3 | 0 | 1 | 0 |
| `claude-sonnet-5-5` | 0 | 0 | 17 | 3 | 0 | 0 | 0 | 0 |

## 各次執行

| 模型 | 執行 | 通過 | TC | 題庫 | ERROR |
|---|---|---|---|---|---|
| `claude-haiku-5-5` | 1 | 27/44 | 8/14 | 19/30 | 0 |
| `claude-haiku-5-5` | 2 | 25/44 | 7/14 | 18/30 | 0 |
| `claude-haiku-5-5` | 3 | 27/44 | 8/14 | 19/30 | 0 |
| `claude-sonnet-5-5` | 1 | 34/44 | 11/14 | 23/30 | 0 |
| `claude-sonnet-5-5` | 2 | 37/44 | 11/14 | 26/30 | 0 |
| `claude-sonnet-5-5` | 3 | 35/44 | 11/14 | 24/30 | 0 |

## 題目穩定度

| 模型 | 每次都通過 | 有時通過 | 從未通過 |
|---|---|---|---|
| `claude-haiku-5-5` | 20 | 13:BM-02, BM-04, BM-06, BM-10, BM-12, BM-13, BM-14, BM-17, BM-20, BM-26, BM-28, TC-07, TC-12 | 11:BM-03, BM-05, BM-11, BM-16, BM-18, BM-24, TC-01, TC-02, TC-04, TC-08, TC-09 |
| `claude-sonnet-5-5` | 32 | 7:BM-02, BM-04, BM-05, BM-14, BM-21, TC-01, TC-12 | 5:BM-03, BM-24, BM-26, TC-08, TC-09 |

## 未通過原因(每次執行只計一個主要原因)

| 模型 | 原因 | 次數 | 題目 |
|---|---|---|---|
| `claude-haiku-5-5` | 情境不符 | 18 | BM-03×3, BM-05×3, BM-06, BM-10, BM-13, BM-14×2, BM-17, BM-18×3, BM-24×3 |
| `claude-haiku-5-5` | 改了變數名稱(情境找不到變數) | 15 | TC-01×2, TC-02×2, TC-04×3, TC-08×3, TC-09×3, TC-12×2 |
| `claude-haiku-5-5` | 情境不符,只晚 1 個掃描週期 | 13 | BM-04, BM-11×3, BM-12, BM-13, BM-16×3, BM-20, BM-26×2, BM-28 |
| `claude-haiku-5-5` | 違反安全不變式 | 3 | BM-02×2, BM-06 |
| `claude-haiku-5-5` | 行為檢查不符:heater_when_cold, cooler_when_hot | 2 | TC-07×2 |
| `claude-haiku-5-5` | 行為檢查不符:main_on_whole_run, star_first, star_off_at_5s, delta_on_after_star_off, delta_on_by_6s | 1 | TC-02 |
| `claude-haiku-5-5` | 行為檢查不符:start_on, self_hold, stop_priority | 1 | TC-01 |
| `claude-sonnet-5-5` | 情境不符 | 14 | BM-02, BM-03×3, BM-04×2, BM-05×2, BM-14×2, BM-21, BM-24×3 |
| `claude-sonnet-5-5` | 改了變數名稱(情境找不到變數) | 6 | TC-08×3, TC-09×3 |
| `claude-sonnet-5-5` | 情境不符,只晚 1 個掃描週期 | 3 | BM-26×3 |
| `claude-sonnet-5-5` | 行為檢查不符:start_on, self_hold, stop_priority | 2 | TC-01×2 |
| `claude-sonnet-5-5` | 行為檢查不符:caps_at_32767 | 1 | TC-12 |

## 方言警告

> 最終程式的 `dialect:` 警告(目標平台上有風險、需人工轉換或匯出時會改寫的寫法);E5 起 system prompt 依 Profile 帶入平台規則,可用 `eval --profile rockwell` 等比較注入前後。

| 模型 | 方言警告總數 | 平均每題 | 最常見類別 |
|---|---|---|---|
| `claude-haiku-5-5` | 10 | 0.08 | %…(7); in TIA Portal absolute addresses belong in the PLC tag table(3) |
| `claude-sonnet-5-5` | 0 | 0.00 | — |

## 各案例

| 案例 | `claude-haiku-5-5` | `claude-sonnet-5-5` |
|---|---|---|
| TC-01 馬達啟停自保持與停止優先 | ❌ 0/3 | ⚠️ 1/3 |
| TC-02 星三角降壓啟動與互鎖 | ❌ 0/3 | ✅ 3/3 |
| TC-03 工件計數 CTU + 上升緣 | ✅ 3/3 | ✅ 3/3 |
| TC-04 交通號誌狀態機時序 | ❌ 0/3 | ✅ 3/3 |
| TC-05 點位表 CSV 嚴格綁定 | ✅ 3/3 | ✅ 3/3 |
| TC-06 RAG 規範:5 點滑動平均 | ✅ 3/3 | ✅ 3/3 |
| TC-07 Siemens S7-1200 溫控回差 | ⚠️ 1/3 | ✅ 3/3 |
| TC-08 Rockwell 輸送帶與計數 | ❌ 0/3 | ❌ 0/3 |
| TC-09 PLCopen TC6 XSD 驗證 | ❌ 0/3 | ❌ 0/3 |
| TC-10 多廠牌匯出 | ✅ 3/3 | ✅ 3/3 |
| TC-11 情境驅動自動修正 | ✅ 3/3 | ✅ 3/3 |
| TC-12 INT 防溢位與清除 | ⚠️ 1/3 | ⚠️ 2/3 |
| TC-13 模糊需求的安全假設 | ✅ 3/3 | ✅ 3/3 |
| TC-14 Web API /api/generate | ✅ 3/3 | ✅ 3/3 |
| BM-01 馬達啟停自保持 + 過載跳脫與復歸 | ✅ 3/3 | ✅ 3/3 |
| BM-02 馬達正逆轉互鎖 + 換向停頓時間 | ⚠️ 1/3 | ⚠️ 2/3 |
| BM-03 星-三角降壓啟動 | ❌ 0/3 | ❌ 0/3 |
| BM-04 十字路口交通號誌 + 夜間閃黃 | ⚠️ 2/3 | ⚠️ 1/3 |
| BM-05 水塔液位回差控制 + 高低警報與感測器故障 | ❌ 0/3 | ⚠️ 1/3 |
| BM-06 輸送帶金屬件分揀(FIFO 追蹤) | ⚠️ 1/3 | ✅ 3/3 |
| BM-07 停車場車位計數 + 斷電保持 | ✅ 3/3 | ✅ 3/3 |
| BM-08 警報確認與閃爍(ISA-18.2 簡化) | ✅ 3/3 | ✅ 3/3 |
| BM-09 手動/自動模式切換(加壓泵最短運轉時間) | ✅ 3/3 | ✅ 3/3 |
| BM-10 緊急停止、安全門與復歸 | ⚠️ 2/3 | ✅ 3/3 |
| BM-11 雙料批次配料(秤重) | ❌ 0/3 | ✅ 3/3 |
| BM-12 混合槽加熱攪拌(多批次) | ⚠️ 2/3 | ✅ 3/3 |
| BM-13 三層樓電梯(呼叫登記、順向停靠) | ⚠️ 1/3 | ✅ 3/3 |
| BM-14 加熱爐溫控(回差 + 超溫栓鎖保護) | ⚠️ 1/3 | ⚠️ 1/3 |
| BM-15 流量 PI 控制(手自動無擾切換 + 抗積分飽和) | ✅ 3/3 | ✅ 3/3 |
| BM-16 SFC 風格步進:氣壓缸 A+ B+ B- A-(單次/連續 + 逾時故障) | ❌ 0/3 | ✅ 3/3 |
| BM-17 自動洗車機(五段計時 + 車輛離開中止) | ⚠️ 2/3 | ✅ 3/3 |
| BM-18 自動門(保持開啟計時 + 防夾反向 + 夜間上鎖) | ❌ 0/3 | ✅ 3/3 |
| BM-19 雙空壓機主備輪替(Lead/Lag + 故障切換) | ✅ 3/3 | ✅ 3/3 |
| BM-20 包裝裝箱計數(滿箱推出 + 總箱數斷電保持) | ⚠️ 2/3 | ✅ 3/3 |
| BM-21 集水井雙泵交替(高高液位雙泵 + 過載接手 + 乾轉保護) | ✅ 3/3 | ⚠️ 2/3 |
| BM-22 秤重分級(穩定延時 + 三級分流 + 分級計數) | ✅ 3/3 | ✅ 3/3 |
| BM-23 三色塔燈 + 蜂鳴器(狀態優先權、閃爍、10 秒自動靜音) | ✅ 3/3 | ✅ 3/3 |
| BM-24 二段速輸送帶(低速起動、換速空檔時間、接觸器互鎖) | ❌ 0/3 | ❌ 0/3 |
| BM-25 收捲張力不感帶調速 + 斷線偵測栓鎖 | ✅ 3/3 | ✅ 3/3 |
| BM-26 加藥定比(流量脈衝比例 + 藥槽低液位延時保護) | ⚠️ 1/3 | ❌ 0/3 |
| BM-27 CIP 原位清洗順序(溫度不足暫停計時 + 中止排液) | ✅ 3/3 | ✅ 3/3 |
| BM-28 旋轉分度台(定位、夾緊加工、逾時故障、循環停止) | ⚠️ 2/3 | ✅ 3/3 |
| BM-29 照明時段控制(TOD 跨午夜 + 照度延時 + 手動延長可重新計時) | ✅ 3/3 | ✅ 3/3 |
| BM-30 設備運轉時數累計(不遺失未滿 1 秒 + 保養提醒 + 斷電保持) | ✅ 3/3 | ✅ 3/3 |

## 失敗與修正明細

**`claude-haiku-5-5` run 1 TC-01 — FAIL**
- 例外:`STError: unknown variable start`

**`claude-haiku-5-5` run 1 TC-02 — FAIL**
- 未通過的行為檢查:main_on_whole_run, star_first, star_off_at_5s, delta_on_after_star_off, delta_on_by_6s

**`claude-haiku-5-5` run 1 TC-03 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 32: CTU has no input RESET`

**`claude-haiku-5-5` run 1 TC-04 — FAIL**
- 例外:`STError: unknown variable green`

**`claude-haiku-5-5` run 1 TC-05 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 13: syntax: PROGRAM tank_fill_drain_ctrl has no END_PROGRAM (the answer may be truncated); end the program with END_PROGRAM`

**`claude-haiku-5-5` run 1 TC-08 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-haiku-5-5` run 1 TC-09 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-haiku-5-5` run 1 TC-12 — FAIL**
- 例外:`STError: unknown variable clear`

**`claude-haiku-5-5` run 1 BM-02 — FAIL**
- 未通過的行為檢查:scenario_pass, safety_invariants
- 安全不變式:停止與正轉同時按: ⚠ 停止優先 期望 True 實際 False(第 44 週期)
- 情境:上電即可正轉: fwd 期望 True 實際 False
- 情境:放開自保持: fwd 期望 True 實際 False
- 情境:正轉中按逆轉無效: fwd 期望 True 實際 False

**`claude-haiku-5-5` run 1 BM-03 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止後重新從星形開始: km_main 期望 True 實際 False
- 情境:放開停止後重新從星形開始: km_star 期望 True 實際 False
- 情境:星形中: km_star 期望 True 實際 False

**`claude-haiku-5-5` run 1 BM-04 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:全紅: phase 期望 6 實際 5 [晚 1 週期即符合]
- 情境:全紅: ew_red 期望 True 實際 False [晚 1 週期即符合]

**`claude-haiku-5-5` run 1 BM-05 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:回升到 150 警報保持: alarm_low 期望 True 實際 False
- 情境:降到 900 警報保持: alarm_high 期望 True 實際 False

**`claude-haiku-5-5` run 1 BM-10 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動: motor 期望 True 實際 False
- 情境:放開自保持: motor 期望 True 實際 False
- 情境:放開復歸、啟動: motor 期望 True 實際 False

**`claude-haiku-5-5` run 1 BM-11 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動: valve_a 期望 True 實際 False [晚 1 週期即符合]
- 情境:A 料到量: valve_b 期望 True 實際 False [晚 1 週期即符合]
- 情境:B 料到量: mixer 期望 True 實際 False [晚 1 週期即符合]

**`claude-haiku-5-5` run 1 BM-12 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動 → 進液: inlet 期望 True 實際 False [晚 1 週期即符合]
- 情境:高液位 → 加熱攪拌: agitator 期望 True 實際 False [晚 1 週期即符合]
- 情境:高液位 → 加熱攪拌: heater 期望 True 實際 False [晚 1 週期即符合]

**`claude-haiku-5-5` run 1 BM-13 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:1 樓呼叫 → 開門: door_open 期望 True 實際 False [晚 1 週期即符合]
- 情境:3 樓呼叫 → 上行: up 期望 True 實際 False
- 情境:離開 1 樓: up 期望 True 實際 False

**`claude-haiku-5-5` run 1 BM-16 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動 → A 伸出: ya 期望 True 實際 False [晚 1 週期即符合]
- 情境:A 伸出到位 → B 伸出: yb 期望 True 實際 False [晚 1 週期即符合]
- 情境:B 伸出到位 → B 縮回: yb 期望 False 實際 True [晚 1 週期即符合]

**`claude-haiku-5-5` run 1 BM-18 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:有人 → 開門: open_motor 期望 True 實際 False
- 情境:滿 3 秒關門: close_motor 期望 True 實際 False
- 情境:關門中有人 → 反向開門: open_motor 期望 True 實際 False

**`claude-haiku-5-5` run 1 BM-24 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止、起動仍按著 → 低速起動: k_low 期望 True 實際 False

**`claude-haiku-5-5` run 1 BM-27 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 40: duplicate declaration CAUSTIC_MS`; `error: line 62: write to CONSTANT caustic_ms`; `error: line 74: write to CONSTANT caustic_ms`

**`claude-haiku-5-5` run 2 TC-01 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-haiku-5-5` run 2 TC-02 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-haiku-5-5` run 2 TC-04 — FAIL**
- 例外:`STError: unknown variable green`

**`claude-haiku-5-5` run 2 TC-05 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 14: syntax: PROGRAM tank_level_ctrl has no END_PROGRAM (the answer may be truncated); end the program with END_PROGRAM`

**`claude-haiku-5-5` run 2 TC-07 — FAIL**
- 未通過的行為檢查:heater_when_cold, cooler_when_hot

**`claude-haiku-5-5` run 2 TC-08 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-haiku-5-5` run 2 TC-09 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-haiku-5-5` run 2 TC-12 — FAIL**
- 例外:`STError: unknown variable clear`

**`claude-haiku-5-5` run 2 BM-02 — FAIL**
- 未通過的行為檢查:scenario_pass, safety_invariants
- 安全不變式:停止與正轉同時按: ⚠ 停止優先 期望 True 實際 False(第 44 週期)
- 情境:上電即可正轉: fwd 期望 True 實際 False
- 情境:放開自保持: fwd 期望 True 實際 False
- 情境:正轉中按逆轉無效: fwd 期望 True 實際 False

**`claude-haiku-5-5` run 2 BM-03 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:按啟動: km_main 期望 True 實際 False [晚 1 週期即符合]
- 情境:按啟動: km_star 期望 True 實際 False [晚 1 週期即符合]
- 情境:5 秒後星形斷開(切換空檔): km_star 期望 False 實際 True [晚 1 週期即符合]

**`claude-haiku-5-5` run 2 BM-05 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:回升到 150 警報保持: alarm_low 期望 True 實際 False
- 情境:降到 900 警報保持: alarm_high 期望 True 實際 False

**`claude-haiku-5-5` run 2 BM-06 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:分揀口工件 1: pusher 期望 True 實際 False
- 情境:分揀口離開(推桿保持 0.5 秒內): pusher 期望 True 實際 False
- 情境:分揀口工件 4: pusher 期望 True 實際 False

**`claude-haiku-5-5` run 2 BM-11 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動: valve_a 期望 True 實際 False [晚 1 週期即符合]
- 情境:A 料到量: valve_b 期望 True 實際 False [晚 1 週期即符合]
- 情境:B 料到量: mixer 期望 True 實際 False [晚 1 週期即符合]

**`claude-haiku-5-5` run 2 BM-13 — FAIL**
- 未通過的行為檢查:scenario_pass, exports_ge_3
- 情境:1 樓呼叫 → 開門: door_open 期望 True 實際 False [晚 1 週期即符合]
- 情境:1 樓呼叫 → 開門: lamp1 期望 False 實際 True [晚 1 週期即符合]
- 情境:3 樓呼叫 → 上行: up 期望 True 實際 False [晚 1 週期即符合]

**`claude-haiku-5-5` run 2 BM-14 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:溫度低於設定時復歸: over_temp 期望 False 實際 True
- 情境:溫度低於設定時復歸: heater 期望 True 實際 False
- 情境:高設定值加熱: heater 期望 True 實際 False

**`claude-haiku-5-5` run 2 BM-15 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 22: undeclared variable sp`; `error: line 22: undeclared variable pv`; `error: line 24: undeclared variable auto`

**`claude-haiku-5-5` run 2 BM-16 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動 → A 伸出: ya 期望 True 實際 False [晚 1 週期即符合]
- 情境:A 伸出到位 → B 伸出: yb 期望 True 實際 False [晚 1 週期即符合]
- 情境:B 伸出到位 → B 縮回: yb 期望 False 實際 True [晚 1 週期即符合]

**`claude-haiku-5-5` run 2 BM-18 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:上鎖中門被推開 → 自動關門: close_motor 期望 True 實際 False
- 情境:上鎖關門中有人 → 仍須反向開門: open_motor 期望 True 實際 False
- 情境:上鎖時人離開立即關門: close_motor 期望 True 實際 False

**`claude-haiku-5-5` run 2 BM-21 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 25: undeclared variable next_pump`; `error: line 26: undeclared variable next_pump`; `error: line 30: undeclared variable ol1`

**`claude-haiku-5-5` run 2 BM-24 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:再起動 → 低速: k_low 期望 True 實際 False [晚 1 週期即符合]
- 情境:放開停止、起動仍按著 → 低速起動: k_low 期望 True 實際 False

**`claude-haiku-5-5` run 2 BM-26 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:衝程 200 ms 後結束: dose 期望 False 實際 True [晚 1 週期即符合]
- 第 0 輪錯誤(已回饋修正):`error: line 67: unknown function DINT`

**`claude-haiku-5-5` run 2 BM-28 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:復歸 → 待機、工位保持: fault 期望 False 實際 True [晚 1 週期即符合]
- 情境:復歸 → 鬆開夾緊: fault 期望 False 實際 True [晚 1 週期即符合]
- 情境:復歸 → 鬆開夾緊: clamp 期望 False 實際 True [晚 1 週期即符合]

**`claude-haiku-5-5` run 3 TC-01 — FAIL**
- 未通過的行為檢查:start_on, self_hold, stop_priority

**`claude-haiku-5-5` run 3 TC-02 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-haiku-5-5` run 3 TC-03 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 25: syntax: expected a variable name or END_VAR, got 'CONSTANT' (missing END_VAR?)`
- 第 1 輪錯誤(已回饋修正):`error: line 32: CTU has no input RESET`

**`claude-haiku-5-5` run 3 TC-04 — FAIL**
- 例外:`STError: unknown variable green`

**`claude-haiku-5-5` run 3 TC-07 — FAIL**
- 未通過的行為檢查:heater_when_cold, cooler_when_hot

**`claude-haiku-5-5` run 3 TC-08 — FAIL**
- 例外:`STError: unknown variable stop`
- 第 0 輪錯誤(已回饋修正):`error: line 38: syntax: unexpected keyword END_VAR`

**`claude-haiku-5-5` run 3 TC-09 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-haiku-5-5` run 3 BM-03 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:按啟動: km_main 期望 True 實際 False [晚 1 週期即符合]
- 情境:按啟動: km_star 期望 True 實際 False [晚 1 週期即符合]
- 情境:5 秒後星形斷開(切換空檔): km_star 期望 False 實際 True [晚 1 週期即符合]

**`claude-haiku-5-5` run 3 BM-05 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:回升到 150 警報保持: alarm_low 期望 True 實際 False
- 情境:降到 900 警報保持: alarm_high 期望 True 實際 False

**`claude-haiku-5-5` run 3 BM-06 — FAIL**
- 未通過的行為檢查:scenario_pass, safety_invariants
- 安全不變式:復歸: ⚠ 輸送帶跟隨 run 期望 True 實際 False(第 68 週期)

**`claude-haiku-5-5` run 3 BM-11 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動: valve_a 期望 True 實際 False [晚 1 週期即符合]
- 情境:A 料到量: valve_b 期望 True 實際 False [晚 1 週期即符合]
- 情境:B 料到量: mixer 期望 True 實際 False [晚 1 週期即符合]

**`claude-haiku-5-5` run 3 BM-14 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:溫度低於設定時復歸: over_temp 期望 False 實際 True
- 情境:溫度低於設定時復歸: heater 期望 True 實際 False
- 情境:高設定值加熱: heater 期望 True 實際 False

**`claude-haiku-5-5` run 3 BM-16 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動 → A 伸出: ya 期望 True 實際 False [晚 1 週期即符合]
- 情境:A 伸出到位 → B 伸出: yb 期望 True 實際 False [晚 1 週期即符合]
- 情境:B 伸出到位 → B 縮回: yb 期望 False 實際 True [晚 1 週期即符合]

**`claude-haiku-5-5` run 3 BM-17 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:5 秒後沖洗: stage 期望 4 實際 3 [晚 1 週期即符合]
- 情境:5 秒後沖洗: brush 期望 False 實際 True [晚 1 週期即符合]
- 情境:3 秒後吹乾: stage 期望 5 實際 4

**`claude-haiku-5-5` run 3 BM-18 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:有人 → 開門: open_motor 期望 True 實際 False
- 情境:滿 3 秒關門: close_motor 期望 True 實際 False
- 情境:人離開 3 秒後關門: close_motor 期望 True 實際 False

**`claude-haiku-5-5` run 3 BM-20 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:新空箱到位: conveyor 期望 True 實際 False [晚 1 週期即符合]

**`claude-haiku-5-5` run 3 BM-22 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 26: undeclared variable at_scale`; `error: line 31: undeclared variable at_scale`; `error: line 31: undeclared variable run`

**`claude-haiku-5-5` run 3 BM-24 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止、起動仍按著 → 低速起動: k_low 期望 True 實際 False

**`claude-haiku-5-5` run 3 BM-26 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:衝程 200 ms 後結束: dose 期望 False 實際 True [晚 1 週期即符合]

**`claude-sonnet-5-5` run 1 TC-01 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 15: syntax: END_INPUT is not valid; every VAR / VAR_INPUT / VAR CONSTANT ... section must end with END_VAR`

**`claude-sonnet-5-5` run 1 TC-06 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 12: syntax: END_INPUT is not valid; every VAR / VAR_INPUT / VAR CONSTANT ... section must end with END_VAR`

**`claude-sonnet-5-5` run 1 TC-07 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 22: syntax: BEGIN is Siemens SCL source syntax, not IEC 61131-3 ST; remove it (statements follow the last END_VAR directly)`

**`claude-sonnet-5-5` run 1 TC-08 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-sonnet-5-5` run 1 TC-09 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-sonnet-5-5` run 1 TC-12 — FAIL**
- 未通過的行為檢查:caps_at_32767

**`claude-sonnet-5-5` run 1 BM-02 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:持續按住,2 秒後才啟動逆轉: rev 期望 True 實際 False
- 情境:放開逆轉自保持: rev 期望 True 實際 False
- 情境:只剩正轉按鈕: fwd 期望 True 實際 False

**`claude-sonnet-5-5` run 1 BM-03 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止後重新從星形開始: km_main 期望 True 實際 False
- 情境:放開停止後重新從星形開始: km_star 期望 True 實際 False
- 情境:星形中: km_star 期望 True 實際 False

**`claude-sonnet-5-5` run 1 BM-04 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:NS 黃: phase 期望 2 實際 4
- 情境:NS 黃: ns_yellow 期望 True 實際 False
- 情境:NS 黃: ew_red 期望 True 實際 False

**`claude-sonnet-5-5` run 1 BM-05 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:回升到 150 警報保持: alarm_low 期望 True 實際 False

**`claude-sonnet-5-5` run 1 BM-06 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 33: undeclared variable pe_entry`; `error: line 34: undeclared variable pe_divert`; `error: line 35: undeclared variable run`

**`claude-sonnet-5-5` run 1 BM-14 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:溫度低於設定時復歸: over_temp 期望 False 實際 True
- 情境:溫度低於設定時復歸: heater 期望 True 實際 False
- 情境:高設定值加熱: heater 期望 True 實際 False

**`claude-sonnet-5-5` run 1 BM-24 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止、起動仍按著 → 低速起動: k_low 期望 True 實際 False

**`claude-sonnet-5-5` run 1 BM-26 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:衝程 200 ms 後結束: dose 期望 False 實際 True [晚 1 週期即符合]

**`claude-sonnet-5-5` run 2 TC-01 — FAIL**
- 未通過的行為檢查:start_on, self_hold, stop_priority

**`claude-sonnet-5-5` run 2 TC-03 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 30: CTU has no input RESET`

**`claude-sonnet-5-5` run 2 TC-08 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-sonnet-5-5` run 2 TC-09 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-sonnet-5-5` run 2 TC-12 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 13: syntax: END_INPUT is not valid; every VAR / VAR_INPUT / VAR CONSTANT ... section must end with END_VAR`

**`claude-sonnet-5-5` run 2 BM-03 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止後重新從星形開始: km_main 期望 True 實際 False
- 情境:放開停止後重新從星形開始: km_star 期望 True 實際 False
- 情境:星形中: km_star 期望 True 實際 False

**`claude-sonnet-5-5` run 2 BM-14 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:溫度低於設定時復歸: over_temp 期望 False 實際 True
- 情境:溫度低於設定時復歸: heater 期望 True 實際 False
- 情境:高設定值加熱: heater 期望 True 實際 False

**`claude-sonnet-5-5` run 2 BM-24 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止、起動仍按著 → 低速起動: k_low 期望 True 實際 False

**`claude-sonnet-5-5` run 2 BM-26 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:衝程 200 ms 後結束: dose 期望 False 實際 True [晚 1 週期即符合]

**`claude-sonnet-5-5` run 3 TC-01 — FAIL**
- 未通過的行為檢查:start_on, self_hold, stop_priority

**`claude-sonnet-5-5` run 3 TC-07 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 15: syntax: END_INPUT is not valid; every VAR / VAR_INPUT / VAR CONSTANT ... section must end with END_VAR`

**`claude-sonnet-5-5` run 3 TC-08 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-sonnet-5-5` run 3 TC-09 — FAIL**
- 例外:`STError: unknown variable stop`

**`claude-sonnet-5-5` run 3 TC-11 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: scenario step fire_detected: alarm expected True but program produced False`; `error: scenario step siren_delay: siren expected True but program produced False`; `error: scenario step reset_alarm: alarm expected False but program produced True`

**`claude-sonnet-5-5` run 3 BM-03 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止後重新從星形開始: km_main 期望 True 實際 False
- 情境:放開停止後重新從星形開始: km_star 期望 True 實際 False
- 情境:星形中: km_star 期望 True 實際 False

**`claude-sonnet-5-5` run 3 BM-04 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:NS 黃: phase 期望 2 實際 4
- 情境:NS 黃: ns_yellow 期望 True 實際 False
- 情境:NS 黃: ew_red 期望 True 實際 False

**`claude-sonnet-5-5` run 3 BM-05 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:回升到 150 警報保持: alarm_low 期望 True 實際 False

**`claude-sonnet-5-5` run 3 BM-08 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 56: syntax: expected := or ( after unacked1`

**`claude-sonnet-5-5` run 3 BM-21 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:抽乾 → 主泵換成健康的 1 號: next_pump 期望 1 實際 2
- 情境:抽乾,2 號過載不交替: next_pump 期望 1 實際 2
- 情境:2 號過載排除,1 號主泵抽水: p1 期望 True 實際 False

**`claude-sonnet-5-5` run 3 BM-22 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 28: undeclared variable at_scale`; `error: line 28: undeclared variable run`; `error: line 44: undeclared variable at_scale`

**`claude-sonnet-5-5` run 3 BM-24 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止、起動仍按著 → 低速起動: k_low 期望 True 實際 False

**`claude-sonnet-5-5` run 3 BM-26 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:衝程 200 ms 後結束: dose 期望 False 實際 True [晚 1 週期即符合]

