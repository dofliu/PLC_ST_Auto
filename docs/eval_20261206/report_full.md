# LLM 產生 ST 對照評測

日期:2026-12-06 15:18　每案重複:1 次　自動修正上限:2 輪

> 判定條件寫在 `plc_st/llm_eval.py`,在看到任何產出之前就固定;PASS = 最終無靜態檢查 error 且所有行為檢查通過。
> 「一次正確」= 第 0 輪就沒有 error(未經修正)。LLM 每次輸出不同,通過率請以重複次數解讀。

## 總覽

> ERROR = API 呼叫失敗(網路、額度、HTTP 錯誤)等環境問題,不是模型產生的程式有錯;通過率分母仍含 ERROR,請另看該欄。

| 模型 | 通過 | 通過率 | 一次正確 | 平均修正輪數 | 平均秒數 | API 呼叫 | 輸入 token | 輸出 token | 估計費用 | ERROR |
|---|---|---|---|---|---|---|---|---|---|---|
| `gpt-4.1-mini` | 18/44 | 41% | 17/44 | 0.39 | 13.9 | 63 | 59,596 | 54,013 | $0.1103 | 0 |
| `gpt-5-mini` | 31/44 | 70% | 22/44 | 0.36 | 57.6 | 59 | 60,990 | 223,856 | $0.4630 | 1 |

## 分組

| 模型 | TC 功能案例 通過 | BM 實務題庫 通過 |
|---|---|---|
| `gpt-4.1-mini` | 9/14 (64%) | 9/30 (30%) |
| `gpt-5-mini` | 11/14 (79%) | 20/30 (67%) |

### 實務題庫未通過項目(次數)

> 一題可能同時有多項不通過;「執行例外/ERROR」= 產生的程式無法在虛擬 PLC 執行、無法擷取程式碼,或 API 呼叫失敗(ERROR)。「安全不變式」= 情境中逐週期檢查的互鎖/安全條件被違反(最需要注意)。「僅晚 1 週期」= 診斷:情境不符全部只是比期望晚 1 個掃描週期(同輸入多掃 1 次即符合),仍判 FAIL。

| 模型 | 點位不一致 | check error | 情境不符 | 其中僅晚 1 週期 | 安全不變式 | PLCopen XSD | 匯出 <3 | 執行例外/ERROR |
|---|---|---|---|---|---|---|---|---|
| `gpt-4.1-mini` | 0 | 1 | 21 | 2 | 4 | 0 | 0 | 0 |
| `gpt-5-mini` | 1 | 1 | 9 | 3 | 0 | 0 | 0 | 1 |

## 各案例

| 案例 | `gpt-4.1-mini` | `gpt-5-mini` |
|---|---|---|
| TC-01 馬達啟停自保持與停止優先 | ✅ 1/1 | ✅ 1/1 |
| TC-02 星三角降壓啟動與互鎖 | ❌ 0/1 | ✅ 1/1 |
| TC-03 工件計數 CTU + 上升緣 | ❌ 0/1 | ✅ 1/1 |
| TC-04 交通號誌狀態機時序 | ❌ 0/1 | ✅ 1/1 |
| TC-05 點位表 CSV 嚴格綁定 | ✅ 1/1 | ✅ 1/1 |
| TC-06 RAG 規範:5 點滑動平均 | ✅ 1/1 | ✅ 1/1 |
| TC-07 Siemens S7-1200 溫控回差 | ❌ 0/1 | ✅ 1/1 |
| TC-08 Rockwell 輸送帶與計數 | ✅ 1/1 | ❌ 0/1 |
| TC-09 PLCopen TC6 XSD 驗證 | ❌ 0/1 | ❌ 0/1 |
| TC-10 多廠牌匯出 | ✅ 1/1 | ✅ 1/1 |
| TC-11 情境驅動自動修正 | ✅ 1/1 | ✅ 1/1 |
| TC-12 INT 防溢位與清除 | ✅ 1/1 | ❌ 0/1 |
| TC-13 模糊需求的安全假設 | ✅ 1/1 | ✅ 1/1 |
| TC-14 Web API /api/generate | ✅ 1/1 | ✅ 1/1 |
| BM-01 馬達啟停自保持 + 過載跳脫與復歸 | ✅ 1/1 | ✅ 1/1 |
| BM-02 馬達正逆轉互鎖 + 換向停頓時間 | ❌ 0/1 | ✅ 1/1 |
| BM-03 星-三角降壓啟動 | ❌ 0/1 | ✅ 1/1 |
| BM-04 十字路口交通號誌 + 夜間閃黃 | ✅ 1/1 | ✅ 1/1 |
| BM-05 水塔液位回差控制 + 高低警報與感測器故障 | ✅ 1/1 | ✅ 1/1 |
| BM-06 輸送帶金屬件分揀(FIFO 追蹤) | ❌ 0/1 | ✅ 1/1 |
| BM-07 停車場車位計數 + 斷電保持 | ✅ 1/1 | ✅ 1/1 |
| BM-08 警報確認與閃爍(ISA-18.2 簡化) | ✅ 1/1 | ✅ 1/1 |
| BM-09 手動/自動模式切換(加壓泵最短運轉時間) | ❌ 0/1 | ✅ 1/1 |
| BM-10 緊急停止、安全門與復歸 | ❌ 0/1 | ✅ 1/1 |
| BM-11 雙料批次配料(秤重) | ❌ 0/1 | ❌ 0/1 |
| BM-12 混合槽加熱攪拌(多批次) | ❌ 0/1 | ❌ 0/1 |
| BM-13 三層樓電梯(呼叫登記、順向停靠) | ❌ 0/1 | ❌ 0/1 |
| BM-14 加熱爐溫控(回差 + 超溫栓鎖保護) | ✅ 1/1 | ✅ 1/1 |
| BM-15 流量 PI 控制(手自動無擾切換 + 抗積分飽和) | ✅ 1/1 | ✅ 1/1 |
| BM-16 SFC 風格步進:氣壓缸 A+ B+ B- A-(單次/連續 + 逾時故障) | ❌ 0/1 | ❌ 0/1 |
| BM-17 自動洗車機(五段計時 + 車輛離開中止) | ❌ 0/1 | ❌ 0/1 |
| BM-18 自動門(保持開啟計時 + 防夾反向 + 夜間上鎖) | ❌ 0/1 | ❌ 0/1 |
| BM-19 雙空壓機主備輪替(Lead/Lag + 故障切換) | ❌ 0/1 | ❌ 0/1 |
| BM-20 包裝裝箱計數(滿箱推出 + 總箱數斷電保持) | ❌ 0/1 | ✅ 1/1 |
| BM-21 集水井雙泵交替(高高液位雙泵 + 過載接手 + 乾轉保護) | ❌ 0/1 | ✅ 1/1 |
| BM-22 秤重分級(穩定延時 + 三級分流 + 分級計數) | ❌ 0/1 | ❌ 0/1 |
| BM-23 三色塔燈 + 蜂鳴器(狀態優先權、閃爍、10 秒自動靜音) | ❌ 0/1 | ✅ 1/1 |
| BM-24 二段速輸送帶(低速起動、換速空檔時間、接觸器互鎖) | ❌ 0/1 | ❌ 0/1 |
| BM-25 收捲張力不感帶調速 + 斷線偵測栓鎖 | ✅ 1/1 | ✅ 1/1 |
| BM-26 加藥定比(流量脈衝比例 + 藥槽低液位延時保護) | ❌ 0/1 | ❌ 0/1 |
| BM-27 CIP 原位清洗順序(溫度不足暫停計時 + 中止排液) | ❌ 0/1 | ✅ 1/1 |
| BM-28 旋轉分度台(定位、夾緊加工、逾時故障、循環停止) | ❌ 0/1 | ✅ 1/1 |
| BM-29 照明時段控制(TOD 跨午夜 + 照度延時 + 手動延長可重新計時) | ❌ 0/1 | ✅ 1/1 |
| BM-30 設備運轉時數累計(不遺失未滿 1 秒 + 保養提醒 + 斷電保持) | ✅ 1/1 | ✅ 1/1 |

## 失敗與修正明細

**`gpt-4.1-mini` run 1 TC-02 — FAIL**
- 未通過的行為檢查:main_on_whole_run, star_off_at_5s, delta_on_after_star_off, delta_on_by_6s

**`gpt-4.1-mini` run 1 TC-03 — FAIL**
- 未通過的行為檢查:ready_at_10

**`gpt-4.1-mini` run 1 TC-04 — FAIL**
- 未通過的行為檢查:order_g_y_r_g, green_about_5s, yellow_about_2s, red_about_5s

**`gpt-4.1-mini` run 1 TC-07 — FAIL**
- 例外:`STError: line 16: expected := or ( after ('var', 'BEGIN')`
- 第 0 輪錯誤(已回饋修正):`error: line 16: syntax: expected := or ( after ('var', 'BEGIN')`
- 第 1 輪錯誤(已回饋修正):`error: line 16: syntax: expected := or ( after ('var', 'BEGIN')`
- 第 2 輪錯誤(已回饋修正):`error: line 16: syntax: expected := or ( after ('var', 'BEGIN')`

**`gpt-4.1-mini` run 1 TC-09 — FAIL**
- 未通過的行為檢查:motor1_first

**`gpt-4.1-mini` run 1 BM-02 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開停止,等待中: wait_lamp 期望 True 實際 False
- 情境:等待中按逆轉無效: rev 期望 False 實際 True
- 情境:等待中按逆轉無效: wait_lamp 期望 True 實際 False

**`gpt-4.1-mini` run 1 BM-03 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:放開,星形運轉中: km_star 期望 True 實際 False
- 情境:放開,星形運轉中: km_delta 期望 False 實際 True
- 情境:放開,星形運轉中: running 期望 False 實際 True

**`gpt-4.1-mini` run 1 BM-06 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:分揀口工件 1: pusher 期望 True 實際 False
- 情境:分揀口離開(推桿保持 0.5 秒內): pusher 期望 True 實際 False
- 情境:分揀口工件 4: pusher 期望 True 實際 False
- 第 0 輪錯誤(已回饋修正):`error: line 88: syntax: unexpected keyword VAR: variable declarations are not allowed inside the code body; move this VAR ... END_VAR block before the first statement`

**`gpt-4.1-mini` run 1 BM-09 — FAIL**
- 未通過的行為檢查:scenario_pass, safety_invariants
- 安全不變式:壓力恢復但未滿 3 秒: ⚠ 最短運轉時間內不得停機 期望 True 實際 False(第 35 週期)
- 情境:壓力恢復但未滿 3 秒: pump 期望 True 實際 False
- 第 0 輪錯誤(已回饋修正):`error: line 57: unknown function pump_run_timer`; `error: line 57: TON has no input TON`

**`gpt-4.1-mini` run 1 BM-10 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:復歸: safety_ok 期望 True 實際 False
- 情境:啟動: motor 期望 True 實際 False
- 情境:放開自保持: motor 期望 True 實際 False

**`gpt-4.1-mini` run 1 BM-11 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動: valve_a 期望 True 實際 False [晚 1 週期即符合]
- 情境:A 料到量: valve_b 期望 True 實際 False [晚 1 週期即符合]
- 情境:B 料到量: mixer 期望 True 實際 False
- 第 0 輪錯誤(已回饋修正):`error: line 15: syntax: VAR_CONSTANT is not a valid section; write VAR CONSTANT ... END_VAR (qualifier separated by a space) before the first statement`

**`gpt-4.1-mini` run 1 BM-12 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動 → 進液: inlet 期望 True 實際 False [晚 1 週期即符合]
- 情境:高液位 → 加熱攪拌: agitator 期望 True 實際 False [晚 1 週期即符合]
- 情境:高液位 → 加熱攪拌: heater 期望 True 實際 False [晚 1 週期即符合]
- 第 0 輪錯誤(已回饋修正):`error: line 51: syntax: unexpected keyword VAR: variable declarations are not allowed inside the code body; move this VAR ... END_VAR block before the first statement`

**`gpt-4.1-mini` run 1 BM-13 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:1 樓呼叫 → 開門: door_open 期望 True 實際 False
- 情境:1 樓呼叫 → 開門: lamp1 期望 False 實際 True
- 情境:3 樓呼叫 → 上行: up 期望 True 實際 False

**`gpt-4.1-mini` run 1 BM-15 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 34: syntax: expected := or ( after ('var', 'FUNCTION_LIMIT')`
- 第 1 輪錯誤(已回饋修正):`error: line 25: syntax: unexpected keyword FUNCTION`

**`gpt-4.1-mini` run 1 BM-16 — FAIL**
- 未通過的行為檢查:check_clean, scenario_pass
- 情境:執行錯誤: line 34: R_TRIG has no input C
- 最終錯誤:`error: line 34: R_TRIG has no input C`
- 第 0 輪錯誤(已回饋修正):`error: line 34: R_TRIG has no input C`
- 第 1 輪錯誤(已回饋修正):`error: line 34: R_TRIG has no input C`
- 第 2 輪錯誤(已回饋修正):`error: line 34: R_TRIG has no input C`

**`gpt-4.1-mini` run 1 BM-17 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:3 秒後泡沫: stage 期望 2 實際 0
- 情境:3 秒後泡沫: soap 期望 True 實際 False
- 情境:4 秒後刷洗: stage 期望 3 實際 0

**`gpt-4.1-mini` run 1 BM-18 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:滿 3 秒關門: close_motor 期望 True 實際 False
- 情境:人離開 3 秒後關門: close_motor 期望 True 實際 False
- 第 0 輪錯誤(已回饋修正):`error: line 127: syntax: unexpected token ')'`

**`gpt-4.1-mini` run 1 BM-19 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:壓力回升 620 副機保持: c1 期望 True 實際 False
- 情境:壓力回升 620 副機保持: c2 期望 True 實際 False
- 情境:壓力 650 副機停: c1 期望 True 實際 False

**`gpt-4.1-mini` run 1 BM-20 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:推箱中: pusher 期望 True 實際 False
- 情境:推箱中: conveyor 期望 False 實際 True
- 情境:推箱中: count 期望 6 實際 0
- 第 0 輪錯誤(已回饋修正):`error: line 125: syntax: unexpected keyword VAR: variable declarations are not allowed inside the code body; move this VAR ... END_VAR block before the first statement`

**`gpt-4.1-mini` run 1 BM-21 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:低於低點 → 停止並交替: next_pump 期望 2 實際 1
- 情境:再次到高點 → 2 號泵抽水: p1 期望 False 實際 True
- 情境:再次到高點 → 2 號泵抽水: p2 期望 True 實際 False

**`gpt-4.1-mini` run 1 BM-22 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:第 1 件:穩定 500 g → 判定: gate_ok 期望 True 實際 False
- 情境:下限 480:480 g 穩定 → 判定: gate_ok 期望 True 實際 False
- 情境:479:479 g 穩定 → 判定: gate_reject 期望 True 實際 False

**`gpt-4.1-mini` run 1 BM-23 — FAIL**
- 未通過的行為檢查:scenario_pass, safety_invariants
- 安全不變式:閒置 → 黃燈恆亮: ⚠ 閒置黃燈恆亮 期望 True 實際 False(第 1 週期)
- 情境:閒置 → 黃燈恆亮: yellow 期望 True 實際 False
- 情境:運轉 → 綠燈: green 期望 True 實際 False
- 情境:警告 → 黃燈閃爍、不響: yellow(observe) 期望 True 實際 [False]

**`gpt-4.1-mini` run 1 BM-24 — FAIL**
- 未通過的行為檢查:scenario_pass, safety_invariants
- 安全不變式:放開起動,低速未滿 2 秒: ⚠ 未滿 2 秒不得高速 期望 True 實際 False(第 15 週期)
- 情境:放開起動,低速未滿 2 秒: k_low 期望 True 實際 False
- 情境:放開起動,低速未滿 2 秒: k_high 期望 False 實際 True
- 情境:低速滿 2 秒 → 換速空檔: k_high 期望 False 實際 True
- 第 0 輪錯誤(已回饋修正):`error: line 21: syntax: unexpected character '狀'`
- 第 1 輪錯誤(已回饋修正):`error: line 18: syntax: unexpected character '狀'`

**`gpt-4.1-mini` run 1 BM-26 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:晃動中脈衝 1: low_alarm 期望 False 實際 True
- 第 0 輪錯誤(已回饋修正):`error: unknown function DINT`
- 第 1 輪錯誤(已回饋修正):`error: line 66: unknown function INT`

**`gpt-4.1-mini` run 1 BM-27 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:開始 → 預沖洗: pump 期望 True 實際 False [晚 1 週期即符合]
- 情境:開始 → 預沖洗: v_water 期望 True 實際 False [晚 1 週期即符合]
- 情境:完成後再開始: pump 期望 True 實際 False [晚 1 週期即符合]
- 第 0 輪錯誤(已回饋修正):`error: line 31: duplicate declaration pump`; `error: line 32: duplicate declaration v_water`; `error: line 33: duplicate declaration v_caustic`

**`gpt-4.1-mini` run 1 BM-28 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:重新開始: motor 期望 True 實際 False
- 情境:到第 4 工位: station 期望 4 實際 3
- 情境:夾緊到位訊號沒來,2 秒逾時 → 故障: clamp 期望 True 實際 False
- 第 0 輪錯誤(已回饋修正):`error: line 69: syntax: unexpected keyword FUNCTION`
- 第 1 輪錯誤(已回饋修正):`error: line 76: syntax: unexpected keyword VAR: variable declarations are not allowed inside the code body; move this VAR ... END_VAR block before the first statement`

**`gpt-4.1-mini` run 1 BM-29 — FAIL**
- 未通過的行為檢查:scenario_pass, safety_invariants
- 安全不變式:放開,再過 29 分鐘仍亮: ⚠ 手動延長期間恆亮 期望 True 實際 False(第 1469 週期)
- 情境:按手動延長 → 亮: light_main 期望 True 實際 False
- 情境:放開,20 分鐘後仍亮: light_main 期望 True 實際 False
- 情境:再按一次(重新計 30 分鐘): light_main 期望 True 實際 False

**`gpt-5-mini` run 1 TC-02 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 11: syntax: expected id, got '*'`

**`gpt-5-mini` run 1 TC-08 — FAIL**
- 例外:`STError: unknown variable stop`

**`gpt-5-mini` run 1 TC-09 — FAIL**
- 例外:`STError: unknown variable stop`

**`gpt-5-mini` run 1 TC-12 — FAIL**
- 例外:`STError: unknown variable pulse`

**`gpt-5-mini` run 1 BM-03 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 27: syntax: VAR_CONSTANT is not a valid section; write VAR CONSTANT ... END_VAR (qualifier separated by a space) before the first statement`

**`gpt-5-mini` run 1 BM-04 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 48: syntax: expected id, got '*'`

**`gpt-5-mini` run 1 BM-06 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 16: syntax: VAR_CONSTANT is not a valid section; write VAR CONSTANT ... END_VAR (qualifier separated by a space) before the first statement`
- 第 1 輪錯誤(已回饋修正):`error: line 21: syntax: VAR_RETAIN is not a valid section; write VAR RETAIN ... END_VAR (qualifier separated by a space) before the first statement`

**`gpt-5-mini` run 1 BM-08 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 39: syntax: VAR_RETAIN is not a valid section; write VAR RETAIN ... END_VAR (qualifier separated by a space) before the first statement`

**`gpt-5-mini` run 1 BM-10 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 52: R_TRIG has no input IN`; `error: line 53: R_TRIG has no input IN`; `error: line 54: R_TRIG has no input IN`

**`gpt-5-mini` run 1 BM-11 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動: valve_a 期望 True 實際 False [晚 1 週期即符合]
- 情境:A 料到量: valve_b 期望 True 實際 False [晚 1 週期即符合]
- 情境:B 料到量: mixer 期望 True 實際 False [晚 1 週期即符合]

**`gpt-5-mini` run 1 BM-12 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:高液位 → 加熱攪拌: agitator 期望 True 實際 False [晚 1 週期即符合]
- 情境:高液位 → 加熱攪拌: heater 期望 True 實際 False [晚 1 週期即符合]
- 情境:第 2 批高液位: heater 期望 True 實際 False [晚 1 週期即符合]
- 第 0 輪錯誤(已回饋修正):`error: line 51: R_TRIG has no input IN`; `error: line 52: R_TRIG has no input IN`; `error: line 53: F_TRIG has no input IN`

**`gpt-5-mini` run 1 BM-13 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:1 樓呼叫 → 開門: lamp1 期望 False 實際 True
- 情境:到達 3 樓 → 停止開門: lamp3 期望 False 實際 True [晚 1 週期即符合]
- 情境:到達 2 樓(有登記)停靠: lamp2 期望 False 實際 True [晚 1 週期即符合]
- 第 0 輪錯誤(已回饋修正):`error: line 31: syntax: VAR_CONSTANT is not a valid section; write VAR CONSTANT ... END_VAR (qualifier separated by a space) before the first statement`

**`gpt-5-mini` run 1 BM-16 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:啟動 → A 伸出: ya 期望 True 實際 False [晚 1 週期即符合]
- 情境:A 伸出到位 → B 伸出: yb 期望 True 實際 False [晚 1 週期即符合]
- 情境:B 伸出到位 → B 縮回: yb 期望 False 實際 True [晚 1 週期即符合]
- 第 0 輪錯誤(已回饋修正):`error: line 103: syntax: expected ;, got 'ELSE'`

**`gpt-5-mini` run 1 BM-17 — ERROR**
- 例外:`LLMError: LLM request failed: [Errno 104] Connection reset by peer`

**`gpt-5-mini` run 1 BM-18 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:上鎖中門被推開 → 自動關門: close_motor 期望 True 實際 False
- 情境:上鎖關門中有人 → 仍須反向開門: open_motor 期望 True 實際 False

**`gpt-5-mini` run 1 BM-19 — FAIL**
- 未通過的行為檢查:points_match, check_clean, scenario_pass
- 點位:parse: line 32: VAR_RETAIN is not a valid section; write VAR RETAIN ... END_VAR (qualifier separated by a space) before the first statement
- 情境:執行錯誤: line 32: VAR_RETAIN is not a valid section; write VAR RETAIN ... END_VAR (qualifier separated by a space) before the first statement
- 最終錯誤:`error: line 32: syntax: VAR_RETAIN is not a valid section; write VAR RETAIN ... END_VAR (qualifier separated by a space) before the first statement`
- 第 0 輪錯誤(已回饋修正):`error: line 10: syntax: expected id, got '*'`
- 第 1 輪錯誤(已回饋修正):`error: line 25: syntax: VAR_CONSTANT is not a valid section; write VAR CONSTANT ... END_VAR (qualifier separated by a space) before the first statement`
- 第 2 輪錯誤(已回饋修正):`error: line 32: syntax: VAR_RETAIN is not a valid section; write VAR RETAIN ... END_VAR (qualifier separated by a space) before the first statement`

**`gpt-5-mini` run 1 BM-22 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:第 1 件:穩定 500 g → 判定: gate_ok 期望 True 實際 False
- 情境:下限 480:480 g 穩定 → 判定: gate_ok 期望 True 實際 False
- 情境:479:479 g 穩定 → 判定: gate_reject 期望 True 實際 False

**`gpt-5-mini` run 1 BM-24 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:低速滿 2 秒 → 換速空檔: k_low 期望 False 實際 True [晚 1 週期即符合]
- 情境:空檔 300 ms 後接通高速: k_high 期望 True 實際 False
- 情境:空檔後切回低速: k_low 期望 True 實際 False [晚 1 週期即符合]

**`gpt-5-mini` run 1 BM-26 — FAIL**
- 未通過的行為檢查:scenario_pass
- 情境:衝程 200 ms 後結束: dose 期望 False 實際 True [晚 1 週期即符合]

**`gpt-5-mini` run 1 BM-27 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 38: duplicate declaration T_DRAIN`; `error: line 69: call target t_drain is not a declared function block`; `error: t_drain is TIME, has no member Q`

**`gpt-5-mini` run 1 BM-28 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 76: syntax: unexpected keyword VAR: variable declarations are not allowed inside the code body; move this VAR ... END_VAR block before the first statement`
- 第 1 輪錯誤(已回饋修正):`error: line 69: duplicate declaration T_INDEX_TIMEOUT`; `error: line 70: duplicate declaration T_CLAMP_WAIT`; `error: line 71: duplicate declaration T_UNCLAMP_WAIT`

**`gpt-5-mini` run 1 BM-30 — PASS**
- 第 0 輪錯誤(已回饋修正):`error: line 32: R_TRIG has no input IN`; `error: line 37: R_TRIG has no input IN`

