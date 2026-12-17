(* E12 多軸綜合範例:四柱同步升降平台的狀態列舉(多 POU 工作區的 TYPE 檔,自行撰寫的匿名設備)。
   E_AxisState = 單一立柱軸 FB_Axis 的狀態;E_Seq = 主程式 Lift4 的順序狀態。 *)
TYPE
  E_AxisState : (LOCKED := 0, UNLOCKING := 10, SERVO_ON := 20, BRAKE_OPEN := 30, READY := 40,
                 MOVING := 50, BRAKE_CLOSE := 60, LOCKING := 70, FAULT := 90);
  E_Seq : (IDLE := 0, POWER_UP := 10, TRAVEL := 20, POWER_DOWN := 30, ALARM := 90);
END_TYPE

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

(* Lift4:四柱同步升降平台主程式(E12 多軸綜合範例,自行撰寫的匿名設備;多 POU 工作區 lift4_ws.json 的 PROGRAM)。
   四支立柱各由一個 FB_Axis 實例控制(ax : ARRAY[1..4] OF FB_Axis),主程式只做順序、彙總與保護:
   待機(上鎖)→ 上電(各軸解鎖 → 伺服 ON → 放煞車)→ 全部就緒 → 同步上升 / 下降 → 全部到位 → 斷電上鎖 → 待機。
   保護:急停、伺服故障 / 回授逾時(FB_Axis FAULT)、荷重 4–20 mA 斷線 / 上溢 → 警報;上電 / 行程中光柵遮斷、
   各軸到位時間差超過 2 s(傾斜)、上升中超載 → 警報;超載時只能下降;停止鈕 → 在目前位置斷電上鎖。
   集中給油:每 2 h 自動給油 5 s,給油泵運轉 3 s 內沒有壓力 → 保養提示燈(只提示,不停機)。
   I/O 宣告由 plc-st tags examples/multiaxis/lift4.csv 產生,位址依 examples/multiaxis/rack.json(S7-1200 原型組合)。
   ASSUMPTIONS:
   - I_StopOk 為常閉停止按鈕(未按 = TRUE);I_EStopOk 來自安全繼電器輔助接點(急停迴路正常 = TRUE),急停同時以 STO 切斷四台伺服驅動器
   - I_GuardOk 來自安全光柵控制器的輔助輸出(未遮斷 = TRUE);光柵本身的停機功能由安全迴路完成
   - 鎖銷與煞車皆為彈簧作用、失電保持:Q_AxN_Unlock / Q_AxN_BrakeRel 為 OFF 時鎖銷插入、煞車鎖上
   - I_AxN_Ready 為伺服驅動器就緒輸出(伺服 ON 完成、無異常 = TRUE),驅動器異常或 STO 斷電時 OFF
   - AI_Load 為 SM 1231 AI4 通道 0 的 4–20 mA 荷重放大器(原始值 0…27648 = 0…20 t),額定荷重 16 t
   - 本程式不是安全等級控制邏輯:急停、光柵、防墜(煞車 / 鎖銷)必須由安全繼電器 / 安全 PLC 與安全煞車控制實作,這裡的保護只算功能層備援 *)
PROGRAM Lift4
VAR
  I_RaisePB AT %I0.0 : BOOL; (* 上升按鈕(常開) *)
  I_LowerPB AT %I0.1 : BOOL; (* 下降按鈕(常開) *)
  I_StopOk AT %I0.2 : BOOL; (* 停止按鈕(常閉:未按 = TRUE) *)
  I_ResetPB AT %I0.3 : BOOL; (* 復歸按鈕(常開) *)
  I_EStopOk AT %I0.4 : BOOL; (* 急停迴路正常(安全繼電器輔助接點) *)
  I_GuardOk AT %I0.5 : BOOL; (* 安全光柵正常(未遮斷 = TRUE) *)
  I_LubePress AT %I0.6 : BOOL; (* 集中給油壓力開關 *)
  I_Ax1_BottomSw AT %I1.0 : BOOL; (* 第 1 軸下極限 *)
  I_Ax2_BottomSw AT %I1.1 : BOOL; (* 第 2 軸下極限 *)
  I_Ax3_BottomSw AT %I1.2 : BOOL; (* 第 3 軸下極限 *)
  I_Ax4_BottomSw AT %I1.3 : BOOL; (* 第 4 軸下極限 *)
  I_Ax1_Unlocked AT %I8.0 : BOOL; (* 第 1 軸鎖銷已解除 *)
  I_Ax2_Unlocked AT %I8.1 : BOOL; (* 第 2 軸鎖銷已解除 *)
  I_Ax3_Unlocked AT %I8.2 : BOOL; (* 第 3 軸鎖銷已解除 *)
  I_Ax4_Unlocked AT %I8.3 : BOOL; (* 第 4 軸鎖銷已解除 *)
  I_Ax1_Ready AT %I8.4 : BOOL; (* 第 1 軸伺服就緒(驅動器 STO 斷電或異常時 OFF) *)
  I_Ax2_Ready AT %I8.5 : BOOL; (* 第 2 軸伺服就緒(驅動器 STO 斷電或異常時 OFF) *)
  I_Ax3_Ready AT %I8.6 : BOOL; (* 第 3 軸伺服就緒(驅動器 STO 斷電或異常時 OFF) *)
  I_Ax4_Ready AT %I8.7 : BOOL; (* 第 4 軸伺服就緒(驅動器 STO 斷電或異常時 OFF) *)
  I_Ax1_BrakeOpen AT %I9.0 : BOOL; (* 第 1 軸煞車已放開 *)
  I_Ax2_BrakeOpen AT %I9.1 : BOOL; (* 第 2 軸煞車已放開 *)
  I_Ax3_BrakeOpen AT %I9.2 : BOOL; (* 第 3 軸煞車已放開 *)
  I_Ax4_BrakeOpen AT %I9.3 : BOOL; (* 第 4 軸煞車已放開 *)
  I_Ax1_TopSw AT %I9.4 : BOOL; (* 第 1 軸上極限 *)
  I_Ax2_TopSw AT %I9.5 : BOOL; (* 第 2 軸上極限 *)
  I_Ax3_TopSw AT %I9.6 : BOOL; (* 第 3 軸上極限 *)
  I_Ax4_TopSw AT %I9.7 : BOOL; (* 第 4 軸上極限 *)
  AI_Load AT %IW128 : INT; (* 平台荷重 4–20 mA 原始值(SM 1231 AI4 通道 0;0…27648 = 0…20 t) *)
  Q_Ax1_Down AT %Q0.0 : BOOL; (* 第 1 軸下降運轉 *)
  Q_Ax2_Down AT %Q0.1 : BOOL; (* 第 2 軸下降運轉 *)
  Q_Ax3_Down AT %Q0.2 : BOOL; (* 第 3 軸下降運轉 *)
  Q_Ax4_Down AT %Q0.3 : BOOL; (* 第 4 軸下降運轉 *)
  Q_RunLamp AT %Q0.4 : BOOL; (* 運轉燈 *)
  Q_AlarmLamp AT %Q0.5 : BOOL; (* 警報燈 *)
  Q_Lube AT %Q0.6 : BOOL; (* 集中給油泵 *)
  Q_MaintLamp AT %Q0.7 : BOOL; (* 保養提示燈(給油壓力異常) *)
  Q_Ax1_Unlock AT %Q12.0 : BOOL; (* 第 1 軸鎖銷解除電磁閥 *)
  Q_Ax2_Unlock AT %Q12.1 : BOOL; (* 第 2 軸鎖銷解除電磁閥 *)
  Q_Ax3_Unlock AT %Q12.2 : BOOL; (* 第 3 軸鎖銷解除電磁閥 *)
  Q_Ax4_Unlock AT %Q12.3 : BOOL; (* 第 4 軸鎖銷解除電磁閥 *)
  Q_Ax1_ServoOn AT %Q12.4 : BOOL; (* 第 1 軸伺服 ON *)
  Q_Ax2_ServoOn AT %Q12.5 : BOOL; (* 第 2 軸伺服 ON *)
  Q_Ax3_ServoOn AT %Q12.6 : BOOL; (* 第 3 軸伺服 ON *)
  Q_Ax4_ServoOn AT %Q12.7 : BOOL; (* 第 4 軸伺服 ON *)
  Q_Ax1_BrakeRel AT %Q13.0 : BOOL; (* 第 1 軸放開煞車 *)
  Q_Ax2_BrakeRel AT %Q13.1 : BOOL; (* 第 2 軸放開煞車 *)
  Q_Ax3_BrakeRel AT %Q13.2 : BOOL; (* 第 3 軸放開煞車 *)
  Q_Ax4_BrakeRel AT %Q13.3 : BOOL; (* 第 4 軸放開煞車 *)
  Q_Ax1_Up AT %Q13.4 : BOOL; (* 第 1 軸上升運轉 *)
  Q_Ax2_Up AT %Q13.5 : BOOL; (* 第 2 軸上升運轉 *)
  Q_Ax3_Up AT %Q13.6 : BOOL; (* 第 3 軸上升運轉 *)
  Q_Ax4_Up AT %Q13.7 : BOOL; (* 第 4 軸上升運轉 *)
  ax : ARRAY[1..4] OF FB_Axis;    (* 四支立柱 *)
  seq : E_Seq;
  alarmAt : E_Seq;                 (* 在哪個順序狀態發生警報 *)
  dirUp : BOOL;                    (* 這次行程方向:TRUE = 上升 *)
  rRaise : R_TRIG;
  rLower : R_TRIG;
  i : INT;
  nAtTarget : INT;                 (* 已到達行程終點的軸數 *)
  allLocked : BOOL;
  allReady : BOOL;
  allTop : BOOL;
  allBottom : BOOL;
  anyFault : BOOL;
  load_t : REAL;                   (* 荷重 t(換算後) *)
  overload : BOOL;
  loadFault : BOOL;                (* 荷重訊號斷線 / 上溢 *)
  permit : BOOL;
  alarmReq : BOOL;
  axEnable : BOOL;
  cmdUp : BOOL;
  cmdDown : BOOL;
  tSkew : TON;                     (* 傾斜保護:有軸到位、其他軸還沒到 *)
  lubeReq : BOOL;
  lubeFault : BOOL;
  tLubeIv : TON;                   (* 給油間隔 *)
  tLubeOn : TON;                   (* 給油時間 *)
  tLubeChk : TON;                  (* 給油壓力確認 *)
END_VAR
VAR RETAIN
  nLifts : UDINT;                  (* 完成上升次數(斷電保持) *)
  nLube : UDINT;                   (* 給油次數(斷電保持) *)
END_VAR
VAR CONSTANT
  LOAD_MAX : REAL := 16.0;         (* 額定荷重 t(達到即超載) *)
  SKEW_MAX : TIME := T#2s;         (* 各軸到位時間差上限 *)
  LUBE_INTERVAL : TIME := T#2h;    (* 集中給油間隔 *)
  LUBE_TIME : TIME := T#5s;        (* 每次給油時間 *)
  LUBE_CHECK : TIME := T#3s;       (* 給油泵運轉後多久內要有壓力 *)
END_VAR

(* 1. 按鈕上升緣、荷重換算(SM 1231 4–20 mA:低於 1.185 mA 為斷線 / 下溢,高於 22.81 mA 為上溢) *)
rRaise(CLK := I_RaisePB);
rLower(CLK := I_LowerPB);
loadFault := AI_Load < -4864 OR AI_Load > 32511;
load_t := INT_TO_REAL(AI_Load) / 27648.0 * 20.0;
overload := load_t >= LOAD_MAX;

(* 2. 四軸狀態彙總(上一個掃描週期的 FB 輸出) *)
allLocked := TRUE;
allReady := TRUE;
allTop := TRUE;
allBottom := TRUE;
anyFault := FALSE;
nAtTarget := 0;
FOR i := 1 TO 4 DO
  allLocked := allLocked AND ax[i].IsLocked;
  allReady := allReady AND ax[i].IsReady;
  allTop := allTop AND ax[i].AtTop;
  allBottom := allBottom AND ax[i].AtBottom;
  anyFault := anyFault OR ax[i].Faulted;
  IF (dirUp AND ax[i].AtTop) OR (NOT dirUp AND ax[i].AtBottom) THEN
    nAtTarget := nAtTarget + 1;
  END_IF;
END_FOR;

(* 3. 保護:任何狀態的急停 / 軸故障 / 荷重訊號異常,上電與行程中的光柵、傾斜、上升超載 → 警報 *)
tSkew(IN := seq = E_Seq#TRAVEL AND nAtTarget > 0 AND nAtTarget < 4, PT := SKEW_MAX);
permit := I_EStopOk AND I_GuardOk AND I_StopOk AND NOT loadFault;
alarmReq := NOT I_EStopOk OR anyFault OR loadFault
            OR ((seq = E_Seq#POWER_UP OR seq = E_Seq#TRAVEL) AND (NOT I_GuardOk OR tSkew.Q OR (dirUp AND overload)));
IF alarmReq AND seq <> E_Seq#ALARM THEN
  alarmAt := seq;
  seq := E_Seq#ALARM;
END_IF;

(* 4. 順序 *)
CASE seq OF
  E_Seq#IDLE:
    IF permit AND allLocked AND rRaise.Q AND NOT allTop AND NOT overload THEN
      dirUp := TRUE;
      seq := E_Seq#POWER_UP;
    ELSIF permit AND allLocked AND rLower.Q AND NOT allBottom THEN
      dirUp := FALSE;
      seq := E_Seq#POWER_UP;
    END_IF;
  E_Seq#POWER_UP:
    IF NOT I_StopOk THEN
      seq := E_Seq#POWER_DOWN;
    ELSIF allReady THEN
      seq := E_Seq#TRAVEL;
    END_IF;
  E_Seq#TRAVEL:
    IF nAtTarget = 4 THEN
      IF dirUp THEN
        nLifts := nLifts + 1;
      END_IF;
      seq := E_Seq#POWER_DOWN;
    ELSIF NOT I_StopOk THEN
      seq := E_Seq#POWER_DOWN;
    END_IF;
  E_Seq#POWER_DOWN:
    IF allLocked THEN
      seq := E_Seq#IDLE;
    END_IF;
  E_Seq#ALARM:
    (* 復歸鈕同時復歸 FB_Axis 的 FAULT;各軸回到上鎖後(按住約 0.2 s)才回待機 *)
    IF I_ResetPB AND I_EStopOk AND NOT loadFault AND allLocked THEN
      seq := E_Seq#IDLE;
    END_IF;
END_CASE;

(* 5. 四軸命令與接線(每個掃描週期呼叫全部四軸) *)
axEnable := seq = E_Seq#POWER_UP OR seq = E_Seq#TRAVEL;
cmdUp := seq = E_Seq#TRAVEL AND dirUp;
cmdDown := seq = E_Seq#TRAVEL AND NOT dirUp;
ax[1](Enable := axEnable, MoveUp := cmdUp, MoveDown := cmdDown, Reset := I_ResetPB,
      Unlocked := I_Ax1_Unlocked, DriveReady := I_Ax1_Ready, BrakeOpen := I_Ax1_BrakeOpen,
      TopSw := I_Ax1_TopSw, BottomSw := I_Ax1_BottomSw,
      Unlock => Q_Ax1_Unlock, ServoOn => Q_Ax1_ServoOn, BrakeRelease => Q_Ax1_BrakeRel, Up => Q_Ax1_Up, Down => Q_Ax1_Down);
ax[2](Enable := axEnable, MoveUp := cmdUp, MoveDown := cmdDown, Reset := I_ResetPB,
      Unlocked := I_Ax2_Unlocked, DriveReady := I_Ax2_Ready, BrakeOpen := I_Ax2_BrakeOpen,
      TopSw := I_Ax2_TopSw, BottomSw := I_Ax2_BottomSw,
      Unlock => Q_Ax2_Unlock, ServoOn => Q_Ax2_ServoOn, BrakeRelease => Q_Ax2_BrakeRel, Up => Q_Ax2_Up, Down => Q_Ax2_Down);
ax[3](Enable := axEnable, MoveUp := cmdUp, MoveDown := cmdDown, Reset := I_ResetPB,
      Unlocked := I_Ax3_Unlocked, DriveReady := I_Ax3_Ready, BrakeOpen := I_Ax3_BrakeOpen,
      TopSw := I_Ax3_TopSw, BottomSw := I_Ax3_BottomSw,
      Unlock => Q_Ax3_Unlock, ServoOn => Q_Ax3_ServoOn, BrakeRelease => Q_Ax3_BrakeRel, Up => Q_Ax3_Up, Down => Q_Ax3_Down);
ax[4](Enable := axEnable, MoveUp := cmdUp, MoveDown := cmdDown, Reset := I_ResetPB,
      Unlocked := I_Ax4_Unlocked, DriveReady := I_Ax4_Ready, BrakeOpen := I_Ax4_BrakeOpen,
      TopSw := I_Ax4_TopSw, BottomSw := I_Ax4_BottomSw,
      Unlock => Q_Ax4_Unlock, ServoOn => Q_Ax4_ServoOn, BrakeRelease => Q_Ax4_BrakeRel, Up => Q_Ax4_Up, Down => Q_Ax4_Down);

(* 6. 集中給油:每 LUBE_INTERVAL 給油 LUBE_TIME;給油泵運轉 LUBE_CHECK 內沒有壓力 → 保養提示(復歸鈕清除) *)
tLubeIv(IN := NOT lubeReq, PT := LUBE_INTERVAL);
IF tLubeIv.Q THEN
  lubeReq := TRUE;
END_IF;
tLubeOn(IN := lubeReq, PT := LUBE_TIME);
tLubeChk(IN := lubeReq AND NOT I_LubePress, PT := LUBE_CHECK);
IF tLubeChk.Q THEN
  lubeFault := TRUE;
ELSIF I_ResetPB AND NOT lubeReq THEN
  lubeFault := FALSE;
END_IF;
IF tLubeOn.Q THEN
  lubeReq := FALSE;
  nLube := nLube + 1;
END_IF;
Q_Lube := lubeReq;

(* 7. 指示燈 *)
Q_RunLamp := seq = E_Seq#POWER_UP OR seq = E_Seq#TRAVEL OR seq = E_Seq#POWER_DOWN;
Q_AlarmLamp := seq = E_Seq#ALARM;
Q_MaintLamp := lubeFault;
END_PROGRAM
