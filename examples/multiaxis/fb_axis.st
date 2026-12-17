(* FB_Axis:四柱同步升降平台的單一立柱軸(E12 多軸綜合範例,自行撰寫的匿名設備)。
   每軸有機械鎖銷、伺服驅動器、保持煞車與上下極限;主程式以 ax : ARRAY[1..4] OF FB_Axis 呼叫四軸。
   上電順序:解除鎖銷 → 伺服 ON → 放開煞車 → 就緒(伺服保持位置);斷電順序相反:煞車鎖上 → 伺服 OFF、鎖銷插回。
   每一步都等現場回授,逾時(StepTimeout / MoveTimeout)→ FAULT 並記下在哪一步(FaultAt);
   就緒 / 運轉中失去鎖銷、伺服或煞車回授、上下極限同時 ON(感測器矛盾)→ FAULT。
   FAULT 時全部輸出 OFF(煞車與鎖銷為彈簧作用 = 失電保持),回授全部 OFF 後才能復歸。
   看門狗在 CASE 外每週期呼叫(U12);狀態改變的那一週期 IN 為 FALSE → 每一步重新計時。
   本 FB 不使用 AT 直接位址(多 POU 工作區規則:I/O 一律經由 VAR_INPUT / VAR_OUTPUT,主程式接線)。 *)
FUNCTION_BLOCK FB_Axis
VAR_INPUT
  Enable : BOOL;                (* 主程式命令:上電就緒(TRUE)/ 斷電上鎖(FALSE) *)
  MoveUp : BOOL;                (* 上升命令(就緒後才動作) *)
  MoveDown : BOOL;              (* 下降命令(就緒後才動作) *)
  Reset : BOOL;                 (* 故障復歸 *)
  Unlocked : BOOL;              (* 鎖銷已解除 *)
  DriveReady : BOOL;            (* 伺服驅動器就緒 *)
  BrakeOpen : BOOL;             (* 煞車已放開 *)
  TopSw : BOOL;                 (* 上極限 *)
  BottomSw : BOOL;              (* 下極限 *)
  StepTimeout : TIME := T#2s;   (* 鎖銷 / 伺服 / 煞車回授逾時 *)
  MoveTimeout : TIME := T#10s;  (* 行程逾時 *)
END_VAR
VAR_OUTPUT
  Unlock : BOOL;                (* 鎖銷解除電磁閥 *)
  ServoOn : BOOL;               (* 伺服 ON *)
  BrakeRelease : BOOL;          (* 放開煞車 *)
  Up : BOOL;                    (* 上升運轉 *)
  Down : BOOL;                  (* 下降運轉 *)
  IsReady : BOOL;               (* 就緒:伺服保持、煞車放開,可以移動 *)
  IsLocked : BOOL;              (* 已上鎖:LOCKED 且鎖銷 / 伺服 / 煞車回授都已 OFF *)
  AtTop : BOOL;                 (* 在上方(上極限 ON、下極限 OFF) *)
  AtBottom : BOOL;              (* 在下方(下極限 ON、上極限 OFF) *)
  Faulted : BOOL;               (* 故障中(State = FAULT) *)
  FaultAt : E_AxisState;        (* 在哪一步故障 *)
  State : E_AxisState;
END_VAR
VAR
  stLast : E_AxisState;
  tWd : TON;                    (* 回授 / 行程看門狗 *)
  tmo : TIME;
  swFault : BOOL;               (* 上下極限同時 ON *)
END_VAR

swFault := TopSw AND BottomSw;
AtTop := TopSw AND NOT BottomSw;
AtBottom := BottomSw AND NOT TopSw;

(* 每一步等待回授的逾時時間(LOCKED / READY / FAULT 不計時) *)
IF State = E_AxisState#MOVING THEN
  tmo := MoveTimeout;
ELSIF State = E_AxisState#UNLOCKING OR State = E_AxisState#SERVO_ON OR State = E_AxisState#BRAKE_OPEN
      OR State = E_AxisState#BRAKE_CLOSE OR State = E_AxisState#LOCKING THEN
  tmo := StepTimeout;
ELSE
  tmo := T#0s;
END_IF;
tWd(IN := State = stLast AND tmo > T#0s, PT := tmo);
stLast := State;

IF State <> E_AxisState#LOCKED AND State <> E_AxisState#FAULT THEN
  IF tWd.Q OR swFault
     OR ((State = E_AxisState#READY OR State = E_AxisState#MOVING) AND NOT (Unlocked AND DriveReady AND BrakeOpen)) THEN
    FaultAt := State;
    State := E_AxisState#FAULT;
  END_IF;
END_IF;

CASE State OF
  E_AxisState#LOCKED:
    IF Enable THEN
      State := E_AxisState#UNLOCKING;
    END_IF;
  E_AxisState#UNLOCKING:
    IF NOT Enable THEN
      State := E_AxisState#LOCKING;
    ELSIF Unlocked THEN
      State := E_AxisState#SERVO_ON;
    END_IF;
  E_AxisState#SERVO_ON:
    IF NOT Enable THEN
      State := E_AxisState#LOCKING;
    ELSIF DriveReady THEN
      State := E_AxisState#BRAKE_OPEN;
    END_IF;
  E_AxisState#BRAKE_OPEN:
    IF NOT Enable THEN
      State := E_AxisState#BRAKE_CLOSE;
    ELSIF BrakeOpen THEN
      State := E_AxisState#READY;
    END_IF;
  E_AxisState#READY:
    IF NOT Enable THEN
      State := E_AxisState#BRAKE_CLOSE;
    ELSIF (MoveUp AND NOT MoveDown AND NOT AtTop) OR (MoveDown AND NOT MoveUp AND NOT AtBottom) THEN
      State := E_AxisState#MOVING;
    END_IF;
  E_AxisState#MOVING:
    IF NOT Enable THEN
      State := E_AxisState#BRAKE_CLOSE;
    ELSIF MoveUp = MoveDown OR (MoveUp AND AtTop) OR (MoveDown AND AtBottom) THEN
      State := E_AxisState#READY;
    END_IF;
  E_AxisState#BRAKE_CLOSE:
    IF NOT BrakeOpen THEN
      State := E_AxisState#LOCKING;
    END_IF;
  E_AxisState#LOCKING:
    IF NOT Unlocked AND NOT DriveReady THEN
      State := E_AxisState#LOCKED;
    END_IF;
  E_AxisState#FAULT:
    IF Reset AND NOT Unlocked AND NOT DriveReady AND NOT BrakeOpen AND NOT swFault THEN
      State := E_AxisState#LOCKED;
    END_IF;
END_CASE;

(* 輸出依狀態(煞車鎖上時伺服仍保持位置;LOCKING / LOCKED / FAULT 全部 OFF) *)
Unlock := State = E_AxisState#UNLOCKING OR State = E_AxisState#SERVO_ON OR State = E_AxisState#BRAKE_OPEN
          OR State = E_AxisState#READY OR State = E_AxisState#MOVING OR State = E_AxisState#BRAKE_CLOSE;
ServoOn := State = E_AxisState#SERVO_ON OR State = E_AxisState#BRAKE_OPEN OR State = E_AxisState#READY
           OR State = E_AxisState#MOVING OR State = E_AxisState#BRAKE_CLOSE;
BrakeRelease := State = E_AxisState#BRAKE_OPEN OR State = E_AxisState#READY OR State = E_AxisState#MOVING;
Up := State = E_AxisState#MOVING AND MoveUp AND NOT MoveDown;
Down := State = E_AxisState#MOVING AND MoveDown AND NOT MoveUp;
IsReady := State = E_AxisState#READY;
IsLocked := State = E_AxisState#LOCKED AND NOT Unlocked AND NOT DriveReady AND NOT BrakeOpen;
Faulted := State = E_AxisState#FAULT;
END_FUNCTION_BLOCK
