# SOP-PLC-01 範例工廠 PLC 程式撰寫規範(虛構範例)
> 本文件是 PLC ST Auto 隨附的**虛構範例**,用來示範「文件」頁的 RAG 文件庫:勾選「使用 RAG 文件檢索」後,LLM 會先檢索這些規範再撰寫程式。
> 內容由專案自行撰寫,不對應任何真實工廠;實際使用時請換成貴廠自己的規範與設備資料。

## 1. 適用範圍與安全等級
- 適用於一般控制程式(**非安全等級**),以 IEC 61131-3 Structured Text 撰寫;目標機型 Siemens S7-1200 / S7-1500,其他廠牌同樣適用。
- 急停、護門、光柵等安全功能必須由認證的安全繼電器或安全 PLC 實作(ISO 13849 / IEC 61508);主控程式中的急停條件只算功能層備援,不可取代安全迴路。
- 上機前須由合格工程師逐行審查,並在虛擬 PLC 完成情境測試。

## 2. 命名規則
- 數位輸入 `I_`、數位輸出 `Q_`、類比輸入 / 輸出 `AI_` / `AQ_`(例:`I_StartPB`、`Q_CV1`、`AI_LevelmA`)。
- 常開按鈕加 `PB` 字尾;常閉接點一律以「正常 = TRUE」命名並加 `Ok` 字尾(例:`I_StopOk`、`I_EStopOk`、`I_CV1OlOk`)。
- 計時器實例 `tmr`、計數器 `cnt`、上升緣 / 下降緣偵測 `rt` / `ft`(例:`tmrStep`、`cntParts`、`rtStartPB`)。
- 列舉型別 `E_`、功能塊 `FB_`;順序控制的狀態變數一律叫 `state`。
- 名稱用英文 PascalCase;不用 IEC 關鍵字或標準函式庫名稱當變數名(例:`step`、`time`、`on`、`integral`)。
- `IF` / `CASE` / `FOR` 結尾一律寫 `END_IF;`、`END_CASE;`、`END_FOR;`(含分號,部分編譯器缺分號會失敗)。

## 3. 急停與安全輸入
- 急停、過載繼電器、門檢開關、停止按鈕一律接**常閉接點(NC)**;斷線時讀到 FALSE,設備即停止(故障安全)。
- 安全相關輸入**不可給初值 TRUE**(`VAR_INPUT`、點位表都不行),否則斷線或漏接會被當成正常。
- 急停或過載發生時全部輸出**立即**停止,不走停止順序。
- 急停解除後**不可自動再啟動**:須先排除原因、按復歸 `I_ResetPB` 清除警報,再按啟動 `I_StartPB` 才能重新運轉。
- 上電時急停迴路尚未接通也視為急停,須按復歸後才能啟動。

## 4. 馬達啟停與輸出指派
- 啟動按鈕取上升緣、停止按鈕用常閉接點,以自保持寫法:
```st
rtStartPB(CLK := I_StartPB);
runReq := (runReq OR rtStartPB.Q) AND I_StopOk AND I_EStopOk AND NOT alarmActive;
Q_Motor1 := runReq;
```
- 每個輸出**只在一處指派**(建議在程式最後依狀態計算),不可在多個 IF 分支裡分別設定 TRUE / FALSE。

## 5. 計時器與邊緣偵測
- TON / TOF / TP、CTU / CTD、R_TRIG / F_TRIG **每個掃描週期都要在 IF / CASE 分支外呼叫一次**,條件寫在 `IN` 參數。
- 理由:寫在分支內時,離開該分支後 IN 不會被清成 FALSE,下次進入同一狀態計時器可能立刻到期。
- 狀態停留時間用一個計時器加 `prevState`,狀態一改變就重新計時(呼叫寫在 CASE 之前):
```st
tmrStep(IN := state = prevState, PT := T#3s);
prevState := state;
```

## 6. 警報保持與復歸
- 警報發生時**栓鎖保持**;原因消失後仍保持,直到原因已排除且操作員按復歸(上升緣)才清除。
- 警報保持中警報燈以 1 Hz 閃爍,復歸後熄滅:
```st
rtResetPB(CLK := I_ResetPB);
faultNow := NOT I_EStopOk OR NOT I_M1OlOk;
IF faultNow THEN
    alarmActive := TRUE;
ELSIF rtResetPB.Q THEN
    alarmActive := FALSE;
END_IF;
tmrBlink(IN := NOT tmrBlink.Q, PT := T#500ms);
IF tmrBlink.Q THEN
    blink := NOT blink;
END_IF;
Q_AlarmLamp := alarmActive AND blink;
```

## 7. 狀態機
- 順序控制以 `E_` 列舉型別 + `CASE state OF` 撰寫,不使用魔術數字;每個狀態寫明離開條件。
- 警報時先把 `state` 設為 ALARM 再進入 CASE;ALARM 狀態只在警報清除後回到 IDLE(停止狀態)。
- 等待外部條件(到位、壓力)的狀態要設逾時監視,逾時即進入 ALARM。
- CASE 分支內不可再比對 `state` 是否等於其他狀態值(例:在 `E_LineState#IDLE:` 分支內寫 `IF state = E_LineState#RUNNING`),進入該分支時條件永遠不成立。
- 斷電再上電時從 IDLE 重新開始,不可直接恢復到運轉中狀態。

## 8. 類比量(4–20 mA)
- 換算工程值前先檢查斷線:低於 3.6 mA 或高於 21 mA 視為訊號異常(NAMUR NE 43)。
- 訊號異常時保持最後一次有效值並發出警報,相關設備依安全側動作(例:液位異常時停止進料泵)。
```st
wireBreak := AI_LevelmA < 3.6 OR AI_LevelmA > 21.0;
IF NOT wireBreak THEN
    levelPct := LIMIT(0.0, (AI_LevelmA - 4.0) / 16.0 * 100.0, 100.0);
END_IF;
```

## 9. 註解與版本
- 每個 POU 開頭寫檔頭註解:用途、依據的 SOP 編號、版本、日期、注意事項(含非安全等級聲明)。
- 修改既有程式時在檔頭變更紀錄加一行:日期、修改人、修改內容。
