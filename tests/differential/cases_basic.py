"""交叉驗證案例(B2 第一批):四則運算、溢位、計時器、計數器、邊緣偵測。"""

CASES = [
    dict(name="arith_int_overflow",
         st="""PROGRAM main
VAR_INPUT a : INT; b : INT; END_VAR
VAR_OUTPUT s : INT; p : INT; d : INT; m : INT; END_VAR
s := a + b; p := a * b; d := a / b; m := a MOD b;
END_PROGRAM""",
         cycles=[{"a": 7, "b": 2}, {"a": -7, "b": 2}, {"a": 32767, "b": 1}, {"a": 300, "b": 300},
                 {"a": -32768, "b": -1}, {"a": 7, "b": -3}],
         observe=["s", "p", "d", "m"]),
    dict(name="ton_basic",
         st="""PROGRAM main
VAR_INPUT x : BOOL; END_VAR
VAR t : TON; END_VAR
VAR_OUTPUT q : BOOL; et : TIME; END_VAR
t(IN := x, PT := T#30ms); q := t.Q; et := t.ET;
END_PROGRAM""",
         cycles=[{"x": True}, {}, {}, {}, {}, {"x": False}, {"x": True}, {}],
         observe=["q", "et", "t.Q"]),
    dict(name="ctu_r_trig",
         st="""PROGRAM main
VAR_INPUT x : BOOL; r : BOOL; END_VAR
VAR c : CTU; e : R_TRIG; END_VAR
VAR_OUTPUT q : BOOL; cv : INT; edge : BOOL; END_VAR
e(CLK := x); edge := e.Q;
c(CU := x, R := r, PV := 3); q := c.Q; cv := c.CV;
END_PROGRAM""",
         cycles=[{"x": True}, {"x": False}, {"x": True}, {}, {"x": False}, {"x": True}, {"x": False},
                 {"r": True}, {"r": False}],
         observe=["q", "cv", "edge"]),
]

CASES += [
    dict(name="tof_tp",
         st="""PROGRAM main
VAR_INPUT x : BOOL; END_VAR
VAR f : TOF; p : TP; END_VAR
VAR_OUTPUT fq : BOOL; fet : TIME; pq : BOOL; pet : TIME; END_VAR
f(IN := x, PT := T#20ms); fq := f.Q; fet := f.ET;
p(IN := x, PT := T#30ms); pq := p.Q; pet := p.ET;
END_PROGRAM""",
         cycles=[{"x": True}, {"x": False}, {}, {}, {}, {"x": True}, {}, {}, {}, {}, {"x": False}, {}],
         observe=["fq", "fet", "pq", "pet"]),
    dict(name="ctd_ctud_f_trig",
         st="""PROGRAM main
VAR_INPUT u : BOOL; d : BOOL; ld : BOOL; r : BOOL; END_VAR
VAR c1 : CTD; c2 : CTUD; ft : F_TRIG; END_VAR
VAR_OUTPUT q1 : BOOL; cv1 : INT; qu : BOOL; qd : BOOL; cv2 : INT; fe : BOOL; END_VAR
c1(CD := d, LD := ld, PV := 2); q1 := c1.Q; cv1 := c1.CV;
c2(CU := u, CD := d, R := r, LD := ld, PV := 2); qu := c2.QU; qd := c2.QD; cv2 := c2.CV;
ft(CLK := u); fe := ft.Q;
END_PROGRAM""",
         cycles=[{"ld": True}, {"ld": False}, {"d": True}, {"d": False}, {"d": True}, {"d": False},
                 {"d": True}, {"d": False}, {"u": True}, {"u": False}, {"u": True}, {"u": False},
                 {"u": True}, {"u": False}, {"r": True}, {"r": False}],
         observe=["q1", "cv1", "qu", "qd", "cv2", "fe"],
         expect_diff={"cv1": "KD1 CTD 下限:IEC 文字 CV > PVmin 可遞減為負;matiec(與 CODESYS)停在 0",
                      "cv2": "KD1 CTUD 下限同上",
                      "qd": "KD1 CV 不同導致 QD 不同",
                      "qu": "KD1 CV 不同導致 QU 不同",
                      "fe": "KD2 F_TRIG 首次掃描:matiec 依 IEC 文字 M 初值 FALSE,CLK=FALSE 時輸出一次 TRUE"}),
    dict(name="ctd_ctud_nonneg",
         st="""PROGRAM main
VAR_INPUT u : BOOL; d : BOOL; ld : BOOL; r : BOOL; END_VAR
VAR c1 : CTD; c2 : CTUD; ft : F_TRIG; END_VAR
VAR_OUTPUT q1 : BOOL; cv1 : INT; qu : BOOL; qd : BOOL; cv2 : INT; fe : BOOL; END_VAR
c1(CD := d, LD := ld, PV := 3); q1 := c1.Q; cv1 := c1.CV;
c2(CU := u, CD := d, R := r, LD := ld, PV := 3); qu := c2.QU; qd := c2.QD; cv2 := c2.CV;
ft(CLK := u); fe := ft.Q;
END_PROGRAM""",
         cycles=[{"u": True, "ld": True}, {"ld": False}, {"d": True}, {"d": False}, {"u": False},
                 {"d": True}, {"d": False}, {"u": True}, {"u": False}, {"u": True, "d": True},
                 {"u": False, "d": False}, {"r": True}, {"r": False}],
         observe=["q1", "cv1", "qu", "qd", "cv2", "fe"]),
    dict(name="dint_overflow_div",
         st="""PROGRAM main
VAR_INPUT a : DINT; b : DINT; END_VAR
VAR_OUTPUT s : DINT; p : DINT; d : DINT; m : DINT; END_VAR
s := a + b; p := a * b; d := a / b; m := a MOD b;
END_PROGRAM""",
         cycles=[{"a": 2147483647, "b": 1}, {"a": 100000, "b": 100000}, {"a": -9, "b": 4},
                 {"a": 9, "b": -4}, {"a": -2147483648, "b": 3}],
         observe=["s", "p", "d", "m"]),
    dict(name="unsigned_wrap",
         st="""PROGRAM main
VAR_INPUT a : UINT; b : USINT; END_VAR
VAR_OUTPUT s : UINT; t : USINT; w : WORD; END_VAR
s := a + 1; t := b * 2; w := UINT_TO_WORD(a) OR 16#0001;
END_PROGRAM""",
         cycles=[{"a": 65535, "b": 200}, {"a": 0, "b": 128}, {"a": 1234, "b": 127}],
         observe=["s", "t", "w"]),
    dict(name="real_arith",
         st="""PROGRAM main
VAR_INPUT x : REAL; y : LREAL; END_VAR
VAR_OUTPUT a : REAL; b : REAL; c : LREAL; d : LREAL; e : REAL; END_VAR
a := x * 1.5 + 0.1; b := SQRT(ABS(x)); c := y / 3.0; d := EXPT(y, 2.0); e := x / 7.0;
END_PROGRAM""",
         cycles=[{"x": 2.0, "y": 10.0}, {"x": -3.25, "y": 1e10}, {"x": 0.1, "y": -0.5}],
         observe=["a", "b", "c", "d", "e"]),
    dict(name="type_conversion",
         st="""PROGRAM main
VAR_INPUT r : REAL; i : DINT; END_VAR
VAR_OUTPUT a : INT; b : DINT; c : REAL; d : SINT; e : INT; f : USINT; END_VAR
a := REAL_TO_INT(r); b := TRUNC(r); c := DINT_TO_REAL(i); d := DINT_TO_SINT(i);
e := DINT_TO_INT(i); f := DINT_TO_USINT(i);
END_PROGRAM""",
         cycles=[{"r": 2.5, "i": 300}, {"r": 3.5, "i": -129}, {"r": -2.5, "i": 70000},
                 {"r": -1.7, "i": 255}, {"r": 1.49, "i": -1}],
         observe=["a", "b", "c", "d", "e", "f"],
         expect_diff={"a": "KD3 REAL_TO_INT 剛好 .5:VPLC 遠離零捨入(2.5→3),matiec 銀行家捨入(2.5→2)"}),
    dict(name="type_conversion_nonhalf",
         st="""PROGRAM main
VAR_INPUT r : REAL; END_VAR
VAR_OUTPUT a : INT; b : DINT; END_VAR
a := REAL_TO_INT(r); b := REAL_TO_DINT(r * 1000.0);
END_PROGRAM""",
         cycles=[{"r": 1.4}, {"r": 1.6}, {"r": -1.6}, {"r": -0.4}, {"r": 123.456}],
         observe=["a", "b"]),
    dict(name="bit_ops_width",
         st="""PROGRAM main
VAR_INPUT b : BYTE; w : WORD; dw : DWORD; n : INT; END_VAR
VAR_OUTPUT b1 : BYTE; b2 : BYTE; b3 : BYTE; w1 : WORD; w2 : WORD; d1 : DWORD; d2 : DWORD; nb : BYTE; END_VAR
b1 := SHL(b, n); b2 := ROL(b, n); b3 := ROR(b, n); w1 := ROL(w, n); w2 := SHR(w, n);
d1 := ROL(dw, n); d2 := ROR(dw, n); nb := NOT b;
END_PROGRAM""",
         cycles=[{"b": 0x81, "w": 0x8001, "dw": 0x80000001, "n": 1},
                 {"b": 0xF0, "w": 0x1234, "dw": 0x12345678, "n": 4},
                 {"b": 0x01, "w": 0xFFFF, "dw": 0xFFFF0000, "n": 7}],
         observe=["b1", "b2", "b3", "w1", "w2", "d1", "d2", "nb"]),
    dict(name="sel_mux_limit_minmax",
         st="""PROGRAM main
VAR_INPUT g : BOOL; k : INT; x : INT; END_VAR
VAR_OUTPUT s : INT; m : INT; l : INT; mx : INT; mn : INT; END_VAR
s := SEL(g, 10, 20); m := MUX(k, 100, 200, 300); l := LIMIT(0, x, 50);
mx := MAX(x, 5, 7); mn := MIN(x, -5);
END_PROGRAM""",
         cycles=[{"g": False, "k": 0, "x": 60}, {"g": True, "k": 2, "x": -10}, {"k": 1, "x": 6}],
         observe=["s", "m", "l", "mx", "mn"]),
]
