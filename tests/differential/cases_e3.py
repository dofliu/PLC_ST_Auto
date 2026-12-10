"""交叉驗證案例(階段 E):E3a 功能塊實例陣列。
matiec 依 IEC 61131-3 第 2 版,**不接受** `ARRAY[..] OF <FB>`(iec2c:invalid item data type in array specification;
FB 實例陣列是第 3 版才加入的)。所以每個案例另附 `matiec_st`:把實例陣列手動展開成獨立實例
(`ax : ARRAY[1..3] OF FB_Axis` → `ax_1, ax_2, ax_3 : FB_Axis`,迴圈內呼叫展開成逐一呼叫),
虛擬 PLC 執行陣列版、matiec 執行展開版,逐週期比對程式輸出 → 證明每個元素是各自保留狀態的獨立實例,
索引運算式(FOR 迴圈變數、運算式索引、二維索引)都呼叫 / 讀到正確的元素。"""

_AXIS_FB = """FUNCTION_BLOCK FB_Axis
VAR_INPUT go : BOOL; pt : TIME; END_VAR
VAR_OUTPUT busy : BOOL; done : BOOL; moves : INT; END_VAR
VAR t : TON; c : CTU; END_VAR
t(IN := go, PT := pt);
c(CU := t.Q, R := FALSE, PV := 100);
busy := go AND NOT t.Q;
done := t.Q;
moves := c.CV;
END_FUNCTION_BLOCK
"""

CASES = [
    dict(name="fb_array_axes",
         st=_AXIS_FB + """PROGRAM main
VAR_INPUT go : ARRAY[1..3] OF BOOL; pick : INT := 1; END_VAR
VAR_OUTPUT busy : ARRAY[1..3] OF BOOL; done : ARRAY[1..3] OF BOOL; moves : ARRAY[1..3] OF INT;
  selDone : BOOL; allDone : BOOL; END_VAR
VAR ax : ARRAY[1..3] OF FB_Axis; i : INT; END_VAR
FOR i := 1 TO 3 DO
  ax[i](go := go[i], pt := T#20ms * i);
  busy[i] := ax[i].busy;
  done[i] := ax[i].done;
  moves[i] := ax[i].moves;
END_FOR;
selDone := ax[pick].done;
allDone := ax[1].done AND ax[2].done AND ax[3].done;
END_PROGRAM""",
         matiec_st=_AXIS_FB + """PROGRAM main
VAR_INPUT go : ARRAY[1..3] OF BOOL; pick : INT := 1; END_VAR
VAR_OUTPUT busy : ARRAY[1..3] OF BOOL; done : ARRAY[1..3] OF BOOL; moves : ARRAY[1..3] OF INT;
  selDone : BOOL; allDone : BOOL; END_VAR
VAR ax_1 : FB_Axis; ax_2 : FB_Axis; ax_3 : FB_Axis; END_VAR
ax_1(go := go[1], pt := T#20ms * 1);
busy[1] := ax_1.busy; done[1] := ax_1.done; moves[1] := ax_1.moves;
ax_2(go := go[2], pt := T#20ms * 2);
busy[2] := ax_2.busy; done[2] := ax_2.done; moves[2] := ax_2.moves;
ax_3(go := go[3], pt := T#20ms * 3);
busy[3] := ax_3.busy; done[3] := ax_3.done; moves[3] := ax_3.moves;
IF pick = 1 THEN selDone := ax_1.done; ELSIF pick = 2 THEN selDone := ax_2.done; ELSE selDone := ax_3.done; END_IF;
allDone := ax_1.done AND ax_2.done AND ax_3.done;
END_PROGRAM""",
         cycles=[{}, {"go[1]": True}, {"go[2]": True}, {"go[3]": True}, {}, {"pick": 2}, {}, {}, {"pick": 3},
                 {"go[1]": False}, {}, {}, {"go[1]": True}, {}, {}, {}, {"go[2]": False, "go[3]": False}, {}, {}],
         observe=["busy[1]", "busy[2]", "busy[3]", "done[1]", "done[2]", "done[3]",
                  "moves[1]", "moves[2]", "moves[3]", "selDone", "allDone"]),
    dict(name="std_fb_arrays",
         st="""PROGRAM main
VAR_INPUT x : ARRAY[1..3] OF BOOL; enable : BOOL; END_VAR
VAR_OUTPUT q : ARRAY[0..3] OF BOOL; et : ARRAY[0..3] OF TIME; off : ARRAY[1..2] OF BOOL;
  cnt : ARRAY[1..3] OF INT; c12 : INT; c21 : INT; END_VAR
VAR tm : ARRAY[0..3] OF TON; tf : ARRAY[1..2] OF TOF; rt : ARRAY[1..3] OF R_TRIG;
  cu : ARRAY[1..2, 1..2] OF CTU; i : INT; k : INT; END_VAR
FOR i := 0 TO 3 DO
  tm[i](IN := enable, PT := T#10ms * (i + 1));
  q[i] := tm[i].Q;
  et[i] := tm[i].ET;
END_FOR;
FOR i := 1 TO 2 DO
  tf[i](IN := x[i], PT := T#30ms);
  off[i] := tf[i].Q;
END_FOR;
FOR i := 1 TO 3 DO
  rt[i](CLK := x[i]);
  IF rt[i].Q THEN cnt[i] := cnt[i] + 1; END_IF;
END_FOR;
k := 2;
cu[1, k](CU := x[1], R := NOT enable, PV := 3);
cu[k, 1](CU := x[2], R := NOT enable, PV := 3);
c12 := cu[1, 2].CV;
c21 := cu[2, 1].CV;
END_PROGRAM""",
         matiec_st="""PROGRAM main
VAR_INPUT x : ARRAY[1..3] OF BOOL; enable : BOOL; END_VAR
VAR_OUTPUT q : ARRAY[0..3] OF BOOL; et : ARRAY[0..3] OF TIME; off : ARRAY[1..2] OF BOOL;
  cnt : ARRAY[1..3] OF INT; c12 : INT; c21 : INT; END_VAR
VAR tm_0 : TON; tm_1 : TON; tm_2 : TON; tm_3 : TON; tf_1 : TOF; tf_2 : TOF;
  rt_1 : R_TRIG; rt_2 : R_TRIG; rt_3 : R_TRIG; cu_1_2 : CTU; cu_2_1 : CTU; END_VAR
tm_0(IN := enable, PT := T#10ms * 1); q[0] := tm_0.Q; et[0] := tm_0.ET;
tm_1(IN := enable, PT := T#10ms * 2); q[1] := tm_1.Q; et[1] := tm_1.ET;
tm_2(IN := enable, PT := T#10ms * 3); q[2] := tm_2.Q; et[2] := tm_2.ET;
tm_3(IN := enable, PT := T#10ms * 4); q[3] := tm_3.Q; et[3] := tm_3.ET;
tf_1(IN := x[1], PT := T#30ms); off[1] := tf_1.Q;
tf_2(IN := x[2], PT := T#30ms); off[2] := tf_2.Q;
rt_1(CLK := x[1]); IF rt_1.Q THEN cnt[1] := cnt[1] + 1; END_IF;
rt_2(CLK := x[2]); IF rt_2.Q THEN cnt[2] := cnt[2] + 1; END_IF;
rt_3(CLK := x[3]); IF rt_3.Q THEN cnt[3] := cnt[3] + 1; END_IF;
cu_1_2(CU := x[1], R := NOT enable, PV := 3);
cu_2_1(CU := x[2], R := NOT enable, PV := 3);
c12 := cu_1_2.CV;
c21 := cu_2_1.CV;
END_PROGRAM""",
         cycles=[{}, {"enable": True}, {"x[1]": True}, {"x[1]": False, "x[2]": True}, {"x[1]": True}, {"x[3]": True},
                 {"x[1]": False, "x[2]": False}, {"x[1]": True}, {}, {"x[1]": False}, {}, {}, {"enable": False},
                 {"x[2]": True}, {}, {"enable": True, "x[2]": False}, {}, {}],
         observe=["q[0]", "q[1]", "q[2]", "q[3]", "et[0]", "et[3]", "off[1]", "off[2]",
                  "cnt[1]", "cnt[2]", "cnt[3]", "c12", "c21"]),
]
