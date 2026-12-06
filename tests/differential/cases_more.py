"""交叉驗證案例(B3 第二批):字串、陣列、STRUCT、自訂 FUNCTION / FB、TIME 運算、
控制結構(FOR / WHILE / REPEAT / CASE / EXIT)、更多溢位與型別轉換、雙穩態、數學函式。"""

CASES = [
    # ---------- 字串 ----------
    dict(name="string_basic",
         st="""PROGRAM main
VAR_INPUT a : STRING; b : STRING; END_VAR
VAR_OUTPUT c : STRING; n : INT; l : STRING; r : STRING; m : STRING; END_VAR
c := CONCAT(a, b); n := LEN(c); l := LEFT(c, 3); r := RIGHT(c, 2); m := MID(c, 3, 2);
END_PROGRAM""",
         cycles=[{"a": "Motor", "b": "_01"}, {"a": "", "b": "XY"}, {"a": "ABCDEFG", "b": ""}],
         observe=["c", "n", "l", "r", "m"]),
    dict(name="string_find_edit",
         st="""PROGRAM main
VAR_INPUT s : STRING; END_VAR
VAR_OUTPUT f : INT; ins : STRING; del : STRING; rep : STRING; END_VAR
f := FIND(s, 'AB'); ins := INSERT(s, '--', 2); del := DELETE(s, 2, 3); rep := REPLACE(s, 'xyz', 1, 2);
END_PROGRAM""",
         cycles=[{"s": "12AB34AB"}, {"s": "ABCDEF"}, {"s": "zzzzz"}],
         observe=["f", "ins", "del", "rep"]),
    dict(name="string_compare_conv",
         st="""PROGRAM main
VAR_INPUT a : STRING; b : STRING; i : INT; END_VAR
VAR_OUTPUT is_eq : BOOL; is_lt : BOOL; is_gt : BOOL; si : STRING; n : INT; END_VAR
is_eq := a = b; is_lt := a < b; is_gt := a > b; si := INT_TO_STRING(i); n := STRING_TO_INT(a);
END_PROGRAM""",
         cycles=[{"a": "123", "b": "123", "i": -45}, {"a": "100", "b": "99", "i": 0},
                 {"a": "7", "b": "70", "i": 32767}],
         observe=["is_eq", "is_lt", "is_gt", "si", "n"]),
    dict(name="string_build_loop",
         st="""PROGRAM main
VAR_INPUT n : INT; END_VAR
VAR i : INT; END_VAR
VAR_OUTPUT s : STRING; k : INT; END_VAR
s := '';
FOR i := 1 TO n DO s := CONCAT(s, INT_TO_STRING(i)); s := CONCAT(s, ','); END_FOR;
k := LEN(s);
END_PROGRAM""",
         cycles=[{"n": 0}, {"n": 3}, {"n": 12}],
         observe=["s", "k"]),
    # ---------- 陣列 ----------
    dict(name="array_sum_max",
         st="""PROGRAM main
VAR_INPUT x : INT; END_VAR
VAR buf : ARRAY[1..5] OF INT; i : INT; idx : INT := 1; END_VAR
VAR_OUTPUT sum : INT; mx : INT; avg : REAL; END_VAR
buf[idx] := x; idx := idx + 1; IF idx > 5 THEN idx := 1; END_IF;
sum := 0; mx := buf[1];
FOR i := 1 TO 5 DO sum := sum + buf[i]; IF buf[i] > mx THEN mx := buf[i]; END_IF; END_FOR;
avg := INT_TO_REAL(sum) / 5.0;
END_PROGRAM""",
         cycles=[{"x": 3}, {"x": 9}, {"x": -4}, {"x": 7}, {"x": 1}, {"x": 20}, {"x": -30}],
         observe=["sum", "mx", "avg"]),
    dict(name="array_bubble_sort",
         st="""PROGRAM main
VAR_INPUT a0 : INT; a1 : INT; a2 : INT; a3 : INT; END_VAR
VAR i : INT; j : INT; t : INT; swapped : BOOL; END_VAR
VAR_OUTPUT a : ARRAY[0..3] OF INT; END_VAR
a[0] := a0; a[1] := a1; a[2] := a2; a[3] := a3;
FOR i := 0 TO 2 DO
  swapped := FALSE;
  FOR j := 0 TO 2 - i DO
    IF a[j] > a[j + 1] THEN t := a[j]; a[j] := a[j + 1]; a[j + 1] := t; swapped := TRUE; END_IF;
  END_FOR;
  IF NOT swapped THEN EXIT; END_IF;
END_FOR;
END_PROGRAM""",
         cycles=[{"a0": 4, "a1": 3, "a2": 2, "a3": 1}, {"a0": -1, "a1": 5, "a2": 0, "a3": 5},
                 {"a0": 1, "a1": 2, "a2": 3, "a3": 4}],
         observe=["a[0]", "a[1]", "a[2]", "a[3]"]),
    dict(name="array_shift_register",
         st="""PROGRAM main
VAR_INPUT x : BOOL; END_VAR
VAR i : INT; END_VAR
VAR_OUTPUT q : ARRAY[1..4] OF BOOL; cnt : INT; END_VAR
FOR i := 4 TO 2 BY -1 DO q[i] := q[i - 1]; END_FOR;
q[1] := x; cnt := 0;
FOR i := 1 TO 4 DO IF q[i] THEN cnt := cnt + 1; END_IF; END_FOR;
END_PROGRAM""",
         cycles=[{"x": True}, {"x": False}, {"x": True}, {}, {"x": False}, {}, {}, {}],
         observe=["q[1]", "q[2]", "q[3]", "q[4]", "cnt"]),
    dict(name="array_2d_init",
         st="""PROGRAM main
VAR_INPUT r : INT; c : INT; END_VAR
VAR m : ARRAY[1..2, 1..3] OF INT := [1, 2, 3, 4, 5, 6]; v : ARRAY[0..4] OF DINT := [2(10), 3(-1)]; END_VAR
VAR_OUTPUT x : INT; y : DINT; tot : DINT; END_VAR
VAR k : INT; END_VAR
x := m[r, c]; y := v[c];
tot := 0; FOR k := 0 TO 4 DO tot := tot + v[k]; END_FOR;
END_PROGRAM""",
         cycles=[{"r": 1, "c": 1}, {"r": 2, "c": 3}, {"r": 2, "c": 2}],
         observe=["x", "y", "tot"]),
    # ---------- STRUCT ----------
    dict(name="struct_fields",
         st="""TYPE Axis : STRUCT pos : REAL; vel : REAL; enable : BOOL; cnt : INT; END_STRUCT; END_TYPE
PROGRAM main
VAR_INPUT v : REAL; e : BOOL; END_VAR
VAR ax : Axis; END_VAR
VAR_OUTPUT p : REAL; c : INT; END_VAR
ax.vel := v; ax.enable := e;
IF ax.enable THEN ax.pos := ax.pos + ax.vel * 0.01; ax.cnt := ax.cnt + 1; END_IF;
p := ax.pos; c := ax.cnt;
END_PROGRAM""",
         cycles=[{"v": 100.0, "e": True}, {}, {"e": False}, {"v": -50.0, "e": True}],
         observe=["p", "c", "ax.vel"]),
    dict(name="struct_copy_nested",
         st="""TYPE Pt : STRUCT x : INT; y : INT; END_STRUCT; END_TYPE
TYPE Seg : STRUCT a : Pt; b : Pt; name : STRING; END_STRUCT; END_TYPE
PROGRAM main
VAR_INPUT dx : INT; END_VAR
VAR s1 : Seg; s2 : Seg; END_VAR
VAR_OUTPUT len2 : DINT; bx : INT; END_VAR
s1.a.x := 1; s1.a.y := 2; s1.b.x := s1.a.x + dx; s1.b.y := 2 * dx; s1.name := 'L';
s2 := s1; s2.b.x := s2.b.x + 100;
len2 := INT_TO_DINT((s1.b.x - s1.a.x) * (s1.b.x - s1.a.x) + (s1.b.y - s1.a.y) * (s1.b.y - s1.a.y));
bx := s2.b.x;
END_PROGRAM""",
         cycles=[{"dx": 3}, {"dx": -4}, {"dx": 60}],
         observe=["len2", "bx", "s1.b.x"]),
    dict(name="array_of_struct",
         st="""TYPE Slot : STRUCT id : INT; busy : BOOL; END_STRUCT; END_TYPE
PROGRAM main
VAR_INPUT park : INT; leave : INT; END_VAR
VAR lot : ARRAY[1..4] OF Slot; i : INT; END_VAR
VAR_OUTPUT used : INT; first_free : INT; END_VAR
IF park >= 1 AND park <= 4 THEN lot[park].busy := TRUE; lot[park].id := park * 10; END_IF;
IF leave >= 1 AND leave <= 4 THEN lot[leave].busy := FALSE; END_IF;
used := 0; first_free := 0;
FOR i := 1 TO 4 DO
  IF lot[i].busy THEN used := used + 1; ELSIF first_free = 0 THEN first_free := i; END_IF;
END_FOR;
END_PROGRAM""",
         cycles=[{"park": 1}, {"park": 3}, {"park": 2, "leave": 0}, {"park": 0, "leave": 1}, {"park": 4},
                 {"park": 1}],
         observe=["used", "first_free"]),
    # ---------- 自訂 FUNCTION / FB ----------
    dict(name="user_function",
         st="""FUNCTION Scale : REAL
VAR_INPUT raw : INT; lo : REAL; hi : REAL; END_VAR
Scale := lo + (hi - lo) * INT_TO_REAL(raw) / 27648.0;
END_FUNCTION
FUNCTION Clamp : INT
VAR_INPUT x : INT; mn : INT; mx : INT; END_VAR
IF x < mn THEN Clamp := mn; RETURN; END_IF;
IF x > mx THEN Clamp := mx; RETURN; END_IF;
Clamp := x;
END_FUNCTION
PROGRAM main
VAR_INPUT raw : INT; END_VAR
VAR_OUTPUT eng : REAL; c : INT; END_VAR
eng := Scale(raw, -20.0, 80.0); c := Clamp(raw, 0, 27648);
END_PROGRAM""",
         cycles=[{"raw": 0}, {"raw": 13824}, {"raw": 27648}, {"raw": -100}, {"raw": 30000}],
         observe=["eng", "c"]),
    dict(name="user_fb_debounce",
         st="""FUNCTION_BLOCK Debounce
VAR_INPUT x : BOOL; n : INT; END_VAR
VAR_OUTPUT q : BOOL; END_VAR
VAR cnt : INT; END_VAR
IF x <> q THEN cnt := cnt + 1; IF cnt >= n THEN q := x; cnt := 0; END_IF; ELSE cnt := 0; END_IF;
END_FUNCTION_BLOCK
PROGRAM main
VAR_INPUT raw : BOOL; END_VAR
VAR d1 : Debounce; d2 : Debounce; END_VAR
VAR_OUTPUT q1 : BOOL; q2 : BOOL; END_VAR
d1(x := raw, n := 2); q1 := d1.q;
d2(x := raw, n := 3); q2 := d2.q;
END_PROGRAM""",
         cycles=[{"raw": True}, {}, {"raw": False}, {"raw": True}, {}, {}, {"raw": False}, {}, {}, {}],
         observe=["q1", "q2", "d1.cnt"]),
    dict(name="user_fb_in_out_timer",
         st="""FUNCTION_BLOCK Accum
VAR_IN_OUT total : DINT; END_VAR
VAR_INPUT delta : INT; act : BOOL; END_VAR
VAR_OUTPUT calls : INT; tq : BOOL; END_VAR
VAR t : TON; END_VAR
IF act THEN total := total + INT_TO_DINT(delta); calls := calls + 1; END_IF;
t(IN := act, PT := T#25ms); tq := t.Q;
END_FUNCTION_BLOCK
PROGRAM main
VAR_INPUT e : BOOL; a : INT; END_VAR
VAR acc : Accum; END_VAR
VAR_OUTPUT tot : DINT; c : INT; tq : BOOL; END_VAR
acc(total := tot, delta := a, act := e); c := acc.calls; tq := acc.tq;
END_PROGRAM""",
         cycles=[{"e": True, "a": 5}, {}, {"a": -2}, {}, {"e": False}, {"e": True, "a": 1000}],
         observe=["tot", "c", "tq"]),
    dict(name="user_fb_state_machine",
         st="""FUNCTION_BLOCK StarDelta
VAR_INPUT start : BOOL; stop : BOOL; END_VAR
VAR_OUTPUT km : BOOL; ky : BOOL; kd : BOOL; phase : INT; END_VAR
VAR t : TON; END_VAR
IF stop THEN phase := 0; END_IF;
CASE phase OF
  0: km := FALSE; ky := FALSE; kd := FALSE; IF start AND NOT stop THEN phase := 1; END_IF;
  1: km := TRUE; ky := TRUE; kd := FALSE; IF t.Q THEN phase := 2; END_IF;
  2: ky := FALSE; IF NOT t.Q THEN phase := 3; END_IF;
  3: kd := TRUE;
ELSE phase := 0;
END_CASE;
t(IN := phase = 1, PT := T#30ms);
END_FUNCTION_BLOCK
PROGRAM main
VAR_INPUT st : BOOL; sp : BOOL; END_VAR
VAR sd : StarDelta; END_VAR
VAR_OUTPUT km : BOOL; ky : BOOL; kd : BOOL; s : INT; END_VAR
sd(start := st, stop := sp); km := sd.km; ky := sd.ky; kd := sd.kd; s := sd.phase;
END_PROGRAM""",
         cycles=[{"st": True}, {"st": False}, {}, {}, {}, {}, {}, {}, {"sp": True}, {"sp": False}],
         observe=["km", "ky", "kd", "s"]),
    # ---------- TIME 運算 ----------
    dict(name="time_arith",
         st="""PROGRAM main
VAR_INPUT t1 : TIME; k : INT; END_VAR
VAR_OUTPUT a : TIME; b : TIME; c : TIME; longer : BOOL; END_VAR
a := t1 + T#1s500ms; b := t1 - T#2s; c := t1 * k; longer := t1 > T#1s;
END_PROGRAM""",
         cycles=[{"t1": 250, "k": 3}, {"t1": 3000, "k": -2}, {"t1": 0, "k": 10}],
         observe=["a", "b", "c", "longer"],
         expect_diff={"c": "M-D1 matiec 缺陷:TIME × 負整數結果錯誤(T#3s * -2 得 -8.147s;VPLC -6s 正確)"}),
    dict(name="time_literal_case",  # C4:LLM 常寫大寫單位 T#5S(IEC 合法,matiec 接受;C4 前 VPLC 誤判語法錯誤)
         st="""PROGRAM main
VAR_INPUT go : BOOL; END_VAR
VAR_OUTPUT a : TIME; b : TIME; c : TIME; d : TIME; q : BOOL; END_VAR
VAR t : TON; END_VAR
a := T#5S; b := TIME#1H2M; c := T#5_000MS + T#1.5S; d := t#2m30S;
t(IN := go, PT := T#300MS); q := t.Q;
END_PROGRAM""",
         cycles=[{"go": False}, {"go": True}, {"go": True}, {"go": True}, {"go": True}, {"go": False}],
         observe=["a", "b", "c", "d", "q"]),
    dict(name="time_conversions",
         st="""PROGRAM main
VAR_INPUT d : DINT; r : REAL; END_VAR
VAR_OUTPUT t : TIME; t2 : TIME; dv : TIME; back : DINT; END_VAR
t := DINT_TO_TIME(d); t2 := t / 4; dv := DIV(t, 3); back := TIME_TO_DINT(t2);
END_PROGRAM""",
         cycles=[{"d": 1000, "r": 0.0}, {"d": 7, "r": 0.0}, {"d": 86400000, "r": 0.0}],
         observe=["t", "t2", "dv", "back"],
         expect_diff={"t": "KD6 DINT_TO_TIME:matiec 以秒為單位;VPLC 依 CODESYS / Siemens / TwinCAT 以毫秒",
                      "t2": "KD6 同上(來源 TIME 不同)", "dv": "KD6 同上",
                      "back": "KD6 TIME_TO_DINT 同樣是秒 vs 毫秒"}),
    dict(name="time_div_mul_ms",
         st="""PROGRAM main
VAR_INPUT t : TIME; k : DINT; END_VAR
VAR_OUTPUT q : TIME; m : TIME; d : TIME; span : TIME; END_VAR
q := t / 4; m := t * 3; d := DIV(t, k); span := MAX(t, T#250ms) - MIN(t, T#250ms);
END_PROGRAM""",
         cycles=[{"t": 1000, "k": 2}, {"t": 2000, "k": 8}, {"t": 100, "k": 5}],
         observe=["q", "m", "d", "span"]),
    dict(name="time_resolution_ms",
         st="""PROGRAM main
VAR_INPUT t : TIME; END_VAR
VAR_OUTPUT q : TIME; END_VAR
q := t / 4;
END_PROGRAM""",
         cycles=[{"t": 7}, {"t": 10}, {"t": 1001}],
         observe=["q"],
         expect_diff={"q": "KD7 TIME 解析度:VPLC 為 1 ms(同 CODESYS TIME、Siemens TIME),T#7ms / 4 = T#1ms;"
                           "matiec 以奈秒保存得 1.75 ms"}),
    dict(name="timer_et_pt_change",
         st="""PROGRAM main
VAR_INPUT x : BOOL; pt : TIME; END_VAR
VAR t : TON; END_VAR
VAR_OUTPUT q : BOOL; et : TIME; remain : TIME; END_VAR
t(IN := x, PT := pt); q := t.Q; et := t.ET; remain := pt - t.ET;
END_PROGRAM""",
         cycles=[{"x": True, "pt": 50}, {}, {}, {"pt": 20}, {}, {"pt": 100}, {}, {"x": False}],
         observe=["q", "et", "remain"]),
    # ---------- 控制結構 ----------
    dict(name="while_repeat_gcd",
         st="""PROGRAM main
VAR_INPUT a : DINT; b : DINT; END_VAR
VAR x : DINT; y : DINT; t : DINT; n : DINT; END_VAR
VAR_OUTPUT g : DINT; steps : INT; fact : DINT; END_VAR
x := a; y := b; steps := 0;
WHILE y <> 0 DO t := x MOD y; x := y; y := t; steps := steps + 1; END_WHILE;
g := x;
fact := 1; n := 0;
REPEAT n := n + 1; fact := fact * n; UNTIL n >= 5 END_REPEAT;
END_PROGRAM""",
         cycles=[{"a": 48, "b": 18}, {"a": 17, "b": 5}, {"a": 0, "b": 9}, {"a": 1071, "b": 462}],
         observe=["g", "steps", "fact"]),
    dict(name="case_ranges",
         st="""PROGRAM main
VAR_INPUT k : INT; END_VAR
VAR_OUTPUT r : INT; END_VAR
CASE k OF
  1, 3, 5: r := 1;
  10..19: r := 2;
  -5..-1: r := 3;
  20: r := 4;
ELSE r := 0;
END_CASE;
END_PROGRAM""",
         cycles=[{"k": 3}, {"k": 10}, {"k": 19}, {"k": -3}, {"k": 20}, {"k": 2}, {"k": 0}],
         observe=["r"]),
    dict(name="for_by_exit_continue",
         st="""PROGRAM main
VAR_INPUT lim : INT; END_VAR
VAR i : INT; END_VAR
VAR_OUTPUT s : INT; last : INT; cnt : INT; END_VAR
s := 0; cnt := 0;
FOR i := 10 TO 0 BY -3 DO s := s + i; cnt := cnt + 1; END_FOR;
last := 0;
FOR i := 1 TO 100 DO IF i * i > lim THEN EXIT; END_IF; last := i; END_FOR;
END_PROGRAM""",
         cycles=[{"lim": 50}, {"lim": 0}, {"lim": 10000}],
         observe=["s", "last", "cnt"]),
    # ---------- 溢位與型別轉換 ----------
    dict(name="sint_lint_overflow",
         st="""PROGRAM main
VAR_INPUT a : SINT; b : LINT; END_VAR
VAR_OUTPUT s : SINT; n : SINT; p : LINT; q : LINT; END_VAR
s := a + 100; n := -a; p := b * 1000000; q := b / -7;
END_PROGRAM""",
         cycles=[{"a": 100, "b": 9223372036854}, {"a": -128, "b": -22}, {"a": 27, "b": 5}],
         observe=["s", "n", "p", "q"]),
    dict(name="int_word_casts",
         st="""PROGRAM main
VAR_INPUT i : INT; w : WORD; END_VAR
VAR_OUTPUT a : WORD; b : INT; c : UINT; d : DINT; e : BYTE; f : DWORD; END_VAR
a := INT_TO_WORD(i); b := WORD_TO_INT(w); c := INT_TO_UINT(i); d := WORD_TO_DINT(w);
e := WORD_TO_BYTE(w); f := INT_TO_DWORD(i);
END_PROGRAM""",
         cycles=[{"i": -1, "w": 65535}, {"i": -32768, "w": 32768}, {"i": 1234, "w": 0x1FF}],
         observe=["a", "b", "c", "d", "e", "f"]),
    dict(name="bool_int_real_casts",
         st="""PROGRAM main
VAR_INPUT x : BOOL; i : DINT; r : LREAL; END_VAR
VAR_OUTPUT a : INT; b : BOOL; c : REAL; d : LINT; e : UINT; END_VAR
a := BOOL_TO_INT(x); b := INT_TO_BOOL(DINT_TO_INT(i)); c := LREAL_TO_REAL(r); d := LREAL_TO_LINT(r);
e := REAL_TO_UINT(LREAL_TO_REAL(r));
END_PROGRAM""",
         cycles=[{"x": True, "i": 0, "r": 1.25}, {"x": False, "i": 7, "r": 123456.75},
                 {"x": True, "i": -1, "r": 65534.2}],
         observe=["a", "b", "c", "d", "e"]),
    dict(name="real_special",
         st="""PROGRAM main
VAR_INPUT x : REAL; END_VAR
VAR_OUTPUT a : REAL; b : REAL; c : REAL; d : REAL; e : REAL; f : REAL; END_VAR
a := SIN(x); b := COS(x); c := LN(ABS(x) + 1.0); d := LOG(ABS(x) + 1.0); e := EXP(x / 4.0); f := ATAN(x);
END_PROGRAM""",
         cycles=[{"x": 0.0}, {"x": 1.0}, {"x": -3.14159}, {"x": 10.0}],
         observe=["a", "b", "c", "d", "e", "f"], tol=1e-5),
    dict(name="int_div_real_mix",
         st="""PROGRAM main
VAR_INPUT a : INT; b : INT; END_VAR
VAR_OUTPUT q : INT; r : REAL; p : REAL; m : INT; END_VAR
q := a / b; r := INT_TO_REAL(a) / INT_TO_REAL(b); p := INT_TO_REAL(a / b) * 2.0; m := ABS(a) MOD 7;
END_PROGRAM""",
         cycles=[{"a": 7, "b": 2}, {"a": -7, "b": 2}, {"a": 1, "b": 3}, {"a": -32767, "b": 10}],
         observe=["q", "r", "p", "m"]),
    dict(name="int_intermediate_width",
         st="""PROGRAM main
VAR_INPUT a : INT; b : INT; END_VAR
VAR_OUTPUT d : DINT; r : INT; END_VAR
d := INT_TO_DINT(a * b); r := (a * b) / 100;
END_PROGRAM""",
         cycles=[{"a": 100, "b": 100}, {"a": 300, "b": 300}, {"a": -200, "b": 200}],
         observe=["d", "r"],
         expect_diff={"d": "KD9 中間結果寬度:IEC / matiec / Siemens 依運算元型別 INT 回繞(300*300 → 24464);"
                           "VPLC 中間值不回繞、指定時才截斷(同 CODESYS 32 位元暫存器提升);"
                           "r 一致(matiec 產生的 C 程式 INT 乘法也以 int 提升)"}),
    # ---------- 邏輯 / 雙穩態 / 邊緣 ----------
    dict(name="sr_rs_bistable",
         st="""PROGRAM main
VAR_INPUT s : BOOL; r : BOOL; END_VAR
VAR f1 : SR; f2 : RS; END_VAR
VAR_OUTPUT q1 : BOOL; q2 : BOOL; END_VAR
f1(S1 := s, R := r); q1 := f1.Q1;
f2(S := s, R1 := r); q2 := f2.Q1;
END_PROGRAM""",
         cycles=[{"s": True}, {"s": False}, {"r": True}, {"r": False}, {"s": True, "r": True}, {"s": False},
                 {"r": False}],
         observe=["q1", "q2"]),
    dict(name="bool_logic_xor",
         st="""PROGRAM main
VAR_INPUT a : BOOL; b : BOOL; c : BOOL; END_VAR
VAR_OUTPUT x : BOOL; y : BOOL; z : BOOL; w : BOOL; END_VAR
x := a XOR b XOR c; y := a AND NOT b OR c; z := NOT (a OR b) AND c; w := (a = b) <> c;
END_PROGRAM""",
         cycles=[{"a": False, "b": False, "c": False}, {"a": True}, {"b": True}, {"c": True},
                 {"a": False}, {"b": False}],
         observe=["x", "y", "z", "w"]),
    dict(name="r_trig_counter_pulse",
         st="""PROGRAM main
VAR_INPUT btn : BOOL; END_VAR
VAR rt : R_TRIG; ft : F_TRIG; latch : BOOL; END_VAR
VAR_OUTPUT presses : INT; releases : INT; toggle : BOOL; END_VAR
rt(CLK := btn); ft(CLK := btn);
IF rt.Q THEN presses := presses + 1; toggle := NOT toggle; END_IF;
IF ft.Q AND presses > 0 THEN releases := releases + 1; END_IF;
END_PROGRAM""",
         cycles=[{"btn": True}, {}, {"btn": False}, {"btn": True}, {"btn": False}, {}, {"btn": True}],
         observe=["presses", "releases", "toggle"]),
    dict(name="ton_chain_traffic",
         st="""PROGRAM main
VAR_INPUT run : BOOL; END_VAR
VAR tg : TON; ty : TON; tr : TON; ph : INT; END_VAR
VAR_OUTPUT g : BOOL; y : BOOL; r : BOOL; END_VAR
IF NOT run THEN ph := 0; END_IF;
tg(IN := run AND ph = 0, PT := T#30ms); ty(IN := ph = 1, PT := T#10ms); tr(IN := ph = 2, PT := T#20ms);
IF tg.Q THEN ph := 1; ELSIF ty.Q THEN ph := 2; ELSIF tr.Q THEN ph := 0; END_IF;
g := run AND ph = 0; y := ph = 1; r := ph = 2 OR NOT run;
END_PROGRAM""",
         cycles=[{"run": True}] + [{}] * 10 + [{"run": False}, {"run": True}],
         observe=["g", "y", "r"]),
    dict(name="ctu_ctd_beyond_pv",
         st="""PROGRAM main
VAR_INPUT x : BOOL; r : BOOL; END_VAR
VAR c : CTU; u : CTD; END_VAR
VAR_OUTPUT q : BOOL; cv : INT; uq : BOOL; ucv : INT; END_VAR
c(CU := x, R := r, PV := 2); q := c.Q; cv := c.CV;
u(CD := x, LD := r, PV := 2); uq := u.Q; ucv := u.CV;
END_PROGRAM""",
         cycles=[{"r": True}, {"r": False}, {"x": True}, {"x": False}, {"x": True}, {"x": False},
                 {"x": True}, {"x": False}],
         observe=["q", "cv", "uq", "ucv"],
         expect_diff={"cv": "KD1 CTU 上限:IEC 文字 CV < PVmax(超過 PV 繼續計數);matiec 停在 PV",
                      "ucv": "KD1 CTD 下限:IEC 文字 CV > PVmin 可遞減為負;matiec 停在 0"}),
]
