(* 二號輸送線 啟停控制(虛構範例;依範例廠內 SOP 撰寫的參考解)
   依據:SOP-PLC-01 範例工廠 PLC 程式撰寫規範、SOP-CV-02 二號輸送線啟停作業標準
         (examples/docs/sop/,「文件」頁「載入範例廠內 SOP」)
   用途:三段輸送帶 CV1 → CV2 → CV3(CV3 在最下游)
         啟動:預警蜂鳴 3 s → CV3 → 2 s → CV2 → 2 s → CV1(下游先啟動)
         停止:CV1 先停 → 3 s → CV2 → 3 s → CV3(上游先停,讓皮帶上的物料送完)
         急停 / 任一過載 / 堵料連續 5 s → 全線立即停止、警報保持(燈號 1 Hz 閃爍),
         排除原因後按復歸才清除,之後須再按啟動(不自動再啟動;上電後也須先復歸)
   現場假設(上機前逐項到現場確認;Web UI 匯出頁可逐項勾選):
   - 啟動、復歸按鈕為常開(NO)接點:按下 = TRUE
   - 停止按鈕為常閉(NC)接線:未按 = TRUE,按下或斷線 = FALSE → 全線依序停止
   - 急停由安全繼電器以硬體切斷三台馬達電源;I_EStopOk 接安全繼電器輔助接點,正常 = TRUE
   - 三台過載繼電器的輔助接點為常閉:正常 = TRUE,跳脫或斷線 = FALSE
   - 堵料光電為遮光動作(遮斷 = TRUE),輸出型式(PNP / NPN)與 PLC 輸入模組相符
   - 馬達接觸器沒有回授接點:程式以輸出狀態代表運轉,不偵測接觸器熔著或未吸合
   版本:1.1  日期:2026-12-13
   注意:非安全等級控制邏輯;急停必須由安全繼電器切斷馬達電源,本程式只做功能層備援 *)
TYPE E_LineState : (IDLE := 0, PREWARN := 10, START_CV3 := 20, START_CV2 := 30, RUNNING := 40,
                    STOP_CV1 := 50, STOP_CV2 := 60, ALARM := 90); END_TYPE

PROGRAM ConveyorLine
VAR_INPUT
    I_StartPB : BOOL;   (* 啟動按鈕(常開) *)
    I_StopOk : BOOL;    (* 停止按鈕(常閉:未按 = TRUE) *)
    I_ResetPB : BOOL;   (* 復歸按鈕(常開) *)
    I_EStopOk : BOOL;   (* 急停迴路正常(安全繼電器輔助接點) *)
    I_CV1OlOk : BOOL;   (* CV1 過載繼電器正常(常閉) *)
    I_CV2OlOk : BOOL;   (* CV2 過載繼電器正常(常閉) *)
    I_CV3OlOk : BOOL;   (* CV3 過載繼電器正常(常閉) *)
    I_JamPE : BOOL;     (* CV2 末端堵料光電(遮斷 = TRUE) *)
END_VAR
VAR_OUTPUT
    Q_CV1 : BOOL;       (* CV1 馬達接觸器(最上游) *)
    Q_CV2 : BOOL;       (* CV2 馬達接觸器 *)
    Q_CV3 : BOOL;       (* CV3 馬達接觸器(最下游) *)
    Q_Horn : BOOL;      (* 啟動預警蜂鳴器 *)
    Q_RunLamp : BOOL;   (* 運轉燈 *)
    Q_AlarmLamp : BOOL; (* 警報燈(警報保持中 1 Hz 閃爍) *)
END_VAR
VAR
    state : E_LineState;
    prevState : E_LineState;
    alarmActive : BOOL;
    faultNow : BOOL;
    blink : BOOL;
    stepPT : TIME;
    rtStartPB : R_TRIG;
    rtResetPB : R_TRIG;
    tmrStep : TON;      (* 目前狀態已停留的時間(狀態一改變就重新計時) *)
    tmrJam : TON;       (* 堵料:CV2 運轉中光電連續遮斷 *)
    tmrBlink : TON;     (* 警報燈閃爍基準 *)
END_VAR

(* 邊緣偵測與計時器每個掃描週期都在分支外呼叫一次(SOP-PLC-01 第 5 節) *)
rtStartPB(CLK := I_StartPB);
rtResetPB(CLK := I_ResetPB);
tmrJam(IN := I_JamPE AND Q_CV2, PT := T#5s);
tmrBlink(IN := NOT tmrBlink.Q, PT := T#500ms);
IF tmrBlink.Q THEN
    blink := NOT blink;
END_IF;

(* 警報保持:原因消失後仍保持,排除原因後按復歸(上升緣)才清除(SOP-PLC-01 第 6 節);
   堵料停機後 CV2 已停、計時條件消失,但光電仍被遮斷 = 物料還沒清除 → 不可復歸(SOP-CV-02 第 5 節) *)
faultNow := NOT I_EStopOk OR NOT I_CV1OlOk OR NOT I_CV2OlOk OR NOT I_CV3OlOk OR tmrJam.Q;
IF faultNow THEN
    alarmActive := TRUE;
ELSIF rtResetPB.Q AND NOT I_JamPE THEN
    alarmActive := FALSE;
END_IF;

(* 狀態停留時間:預警與停止間隔 3 s、啟動間隔 2 s *)
IF state = E_LineState#START_CV3 OR state = E_LineState#START_CV2 THEN
    stepPT := T#2s;
ELSE
    stepPT := T#3s;
END_IF;
tmrStep(IN := state = prevState, PT := stepPT);
prevState := state;

IF alarmActive THEN
    state := E_LineState#ALARM;
END_IF;

CASE state OF
    E_LineState#IDLE:
        IF rtStartPB.Q AND I_StopOk THEN
            state := E_LineState#PREWARN;
        END_IF;
    E_LineState#PREWARN:
        IF NOT I_StopOk THEN
            state := E_LineState#IDLE;
        ELSIF tmrStep.Q THEN
            state := E_LineState#START_CV3;
        END_IF;
    E_LineState#START_CV3:
        IF NOT I_StopOk THEN
            state := E_LineState#STOP_CV2;      (* 只有 CV3 在轉:CV3 再轉 3 s 後停 *)
        ELSIF tmrStep.Q THEN
            state := E_LineState#START_CV2;
        END_IF;
    E_LineState#START_CV2:
        IF NOT I_StopOk THEN
            state := E_LineState#STOP_CV1;
        ELSIF tmrStep.Q THEN
            state := E_LineState#RUNNING;
        END_IF;
    E_LineState#RUNNING:
        IF NOT I_StopOk THEN
            state := E_LineState#STOP_CV1;
        END_IF;
    E_LineState#STOP_CV1:
        IF tmrStep.Q THEN
            state := E_LineState#STOP_CV2;
        END_IF;
    E_LineState#STOP_CV2:
        IF tmrStep.Q THEN
            state := E_LineState#IDLE;
        END_IF;
    E_LineState#ALARM:
        IF NOT alarmActive THEN
            state := E_LineState#IDLE;          (* 回到停止狀態,須再按啟動 *)
        END_IF;
END_CASE;

(* 每個輸出只在一處指派(SOP-PLC-01 第 4 節) *)
Q_Horn := state = E_LineState#PREWARN;
Q_CV3 := state = E_LineState#START_CV3 OR state = E_LineState#START_CV2 OR state = E_LineState#RUNNING
         OR state = E_LineState#STOP_CV1 OR state = E_LineState#STOP_CV2;
Q_CV2 := state = E_LineState#START_CV2 OR state = E_LineState#RUNNING OR state = E_LineState#STOP_CV1;
Q_CV1 := state = E_LineState#RUNNING;
Q_RunLamp := state = E_LineState#RUNNING;
Q_AlarmLamp := alarmActive AND blink;
END_PROGRAM
