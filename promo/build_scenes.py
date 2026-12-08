"""產生介紹影片的 10 個場景 HTML(以 intro-video 技能的場景模板為底)。改文案後重跑本檔再單景重渲即可。"""
import json, os, re, sys

TPL = sys.argv[1] if len(sys.argv) > 1 else "scene_template.html"
OUT = os.path.dirname(os.path.abspath(__file__))
tpl = open(TPL, encoding="utf-8").read()
CSS_MARK = "/* ▼▼ 本景專屬 CSS 寫在這 ▼▼ */"
FX = re.search(r"<!-- 粒子層.*?</script>\n", tpl, re.S).group(0)
BODY = re.search(r"<!-- ▼▼ 本景內容.*?<!-- ▲▲ 本景內容到此 ▲▲ -->", tpl, re.S).group(0)

COMMON_CSS = """
.row{display:flex;align-items:center}
.mono{font-family:"Noto Sans Mono CJK TC","DejaVu Sans Mono",monospace}
.h2{font-size:84px;font-weight:900;line-height:1.15;text-align:center;
 background:linear-gradient(100deg,#f4f8ff 20%,#9be8db 55%,#c4b5fd 90%);-webkit-background-clip:text;background-clip:text;color:transparent}
.code{font-family:"Noto Sans Mono CJK TC","DejaVu Sans Mono",monospace;font-size:30px;line-height:1.62;color:#dbe7f5}
.kw{color:#c4b5fd;font-weight:700}.ty{color:#5eead4}.num{color:#fcd34d}.cm{color:#7c8aa0;font-style:italic}
.ok{color:#34d399}.bad{color:#fb7185}.warn{color:#fbbf24}
.ln{opacity:0;animation:typ .35s ease-out both;animation-delay:var(--d,0s);white-space:pre}
@keyframes typ{from{opacity:0;transform:translateX(-18px)}to{opacity:1;transform:none}}
.lit{opacity:.25;animation:lit .5s ease-out both;animation-delay:var(--d,0s)}
@keyframes lit{from{opacity:.25}to{opacity:1}}
"""

def scene(name, title, dur, body, css="", fx=False):
    html = tpl.replace("<title>SceneXX 標題</title>", f"<title>{title}</title>")
    html = html.replace(CSS_MARK, CSS_MARK + COMMON_CSS + css)
    if not fx:
        html = html.replace(FX, "")
    html = html.replace('<div class="stage" style="z-index:2">', f'<div class="stage" style="z-index:2;--dur:{dur}s">')
    html = html.replace(BODY, body)
    open(os.path.join(OUT, name), "w", encoding="utf-8").write(html)
    return {"file": name, "duration": dur}

S = []
# 1 開場 ------------------------------------------------------------
S.append(scene("scene01_open.html", "開場", 7, """
 <div class="kicker in" style="--d:.15s">IEC 61131-3 · STRUCTURED TEXT</div>
 <div class="h1 pop" style="--d:.5s;margin-top:34px;font-size:170px">PLC ST Studio</div>
 <div class="sub in" style="--d:1.2s;margin-top:34px">從控制需求到<span class="accent">可上機</span>的 PLC 程式</div>
 <div class="row" style="gap:28px;margin-top:64px">
  <div class="chip pop" style="--d:1.9s">🧠 LLM + RAG 產生</div>
  <div class="chip pop" style="--d:2.2s">⚙️ 虛擬 PLC 驗證</div>
  <div class="chip pop" style="--d:2.5s">🏭 五大廠牌匯出</div>
 </div>""", fx=True))

# 2 輸入 ------------------------------------------------------------
S.append(scene("scene02_input.html", "多種輸入", 7, """
 <div class="kicker in" style="--d:.1s">INPUT</div>
 <div class="h2 in" style="--d:.3s;margin-top:18px">多種輸入,一個目標</div>
 <div class="row" style="gap:70px;margin-top:70px">
  <div style="display:flex;flex-direction:column;gap:30px">
   <div class="card fly" style="--d:.8s;padding:28px 36px;width:560px"><div style="font-size:36px;font-weight:800">📝 文字需求</div>
    <div style="font-size:28px;color:#aab8cc;margin-top:8px">正逆轉 · 電氣互鎖 · 停止優先</div></div>
   <div class="card fly" style="--d:1.2s;padding:28px 36px;width:560px"><div style="font-size:36px;font-weight:800">📄 上傳規格文件</div>
    <div style="font-size:28px;color:#aab8cc;margin-top:8px">PDF / Word / 手冊 → RAG 向量庫</div></div>
   <div class="card fly" style="--d:1.6s;padding:28px 36px;width:560px"><div style="font-size:36px;font-weight:800">📊 點位表 CSV</div>
    <div class="mono" style="font-size:26px;color:#7ff0df;margin-top:8px">fwd_btn,BOOL,IN,,正轉按鈕</div></div>
  </div>
  <div class="flow" style="--d:2.2s">➜</div>
  <div class="core pop" style="--d:2.6s"><div class="coreIn">ST</div></div>
  <div class="flow" style="--d:3.4s">➜</div>
  <div class="card in" style="--d:3.8s;padding:26px 34px">
   <div class="code" style="font-size:26px"><span class="kw">PROGRAM</span> FwdRev<br>&nbsp;&nbsp;<span class="kw">VAR_INPUT</span> fwd_btn : <span class="ty">BOOL</span>; …<br>&nbsp;&nbsp;coast(IN := fwd <span class="kw">OR</span> rev,<br>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;PT := <span class="num">T#2s</span>);<br><span class="kw">END_PROGRAM</span></div>
  </div>
 </div>""", css="""
.fly{opacity:0;animation:fly .9s cubic-bezier(.16,1,.3,1) both;animation-delay:var(--d)}
@keyframes fly{from{opacity:0;transform:translateX(-160px)}to{opacity:1;transform:none}}
.flow{font-size:80px;color:#2dd4bf;opacity:0;animation:rise .8s ease-out both;animation-delay:var(--d)}
.core{width:260px;height:260px;border-radius:50%;display:flex;align-items:center;justify-content:center;
 background:radial-gradient(circle at 40% 35%,rgba(45,212,191,.55),rgba(139,92,246,.35) 70%);
 border:2px solid rgba(155,232,219,.6)}
.coreIn{font-size:110px;font-weight:900;color:#f4f8ff;animation:pulse 2.4s ease-in-out infinite}
@keyframes pulse{0%,100%{text-shadow:0 0 20px rgba(45,212,191,.4)}50%{text-shadow:0 0 60px rgba(45,212,191,.9)}}
"""))

# 3 產生 ------------------------------------------------------------
S.append(scene("scene03_generate.html", "LLM 產生", 8, """
 <div class="kicker in" style="--d:.1s">GENERATE</div>
 <div class="h2 in" style="--d:.3s;margin-top:16px;font-size:76px">產生 → 檢查 → 自動修正</div>
 <div class="row" style="gap:60px;margin-top:56px;align-items:center">
  <div style="display:flex;flex-direction:column;gap:22px;width:640px">
   <div class="step lit" style="--d:.8s">🔎 RAG 檢索廠牌手冊與範例</div>
   <div class="step lit" style="--d:1.6s">🧠 LLM 產生初稿<div class="prov">Gemini · GPT · Claude · Ollama</div></div>
   <div class="step lit" style="--d:2.4s">🧪 靜態檢查 <span class="pill bad">✘ 1 錯</span></div>
   <div class="step lit" style="--d:3.2s">🔁 錯誤回饋 LLM,第 1 輪修正</div>
   <div class="step lit okstep" style="--d:4.0s">✅ 通過檢查與情境測試</div>
  </div>
  <div class="shot in" style="--d:1.2s;width:900px"><img src="assets/asset_01.png"></div>
 </div>""", css="""
.step{font-size:34px;font-weight:700;padding:20px 30px;border-radius:18px;background:rgba(20,32,52,.85);
 border:1.5px solid rgba(150,200,255,.2)}
.okstep{border-color:rgba(52,211,153,.6);background:rgba(16,60,48,.6)}
.prov{font-size:24px;font-weight:500;color:#9be8db;margin-top:6px;letter-spacing:.04em}
.pill{font-size:26px;padding:4px 14px;border-radius:10px;background:rgba(251,113,133,.15);border:1px solid rgba(251,113,133,.5);white-space:nowrap}
"""))

# 4 靜態檢查 --------------------------------------------------------
code4 = [
 '<span class="kw">PROGRAM</span> Mixer', '<span class="kw">VAR</span>',
 '  step      : <span class="ty">INT</span>;', '  start_tod : <span class="ty">TOD</span>;',
 '  t         : <span class="ty">TON</span>;', '<span class="kw">END_VAR</span>',
 'start_tod := <span class="num">T#8h</span>;', 't(IN := step = <span class="num">2</span>, PT := <span class="num">T#5s</span>);',
 'mixer := t.Q;', '<span class="kw">END_PROGRAM</span>']
lines = "".join(f'<div class="ln{" hl-w" if i==2 else " hl-e" if i in (6,8) else ""}" style="--d:{.5+i*.22:.2f}s">'
                f'<span class="no">{i+1:>2}</span>  {l}</div>' for i, l in enumerate(code4))
S.append(scene("scene04_check.html", "靜態檢查", 8, f"""
 <div class="kicker in" style="--d:.1s">STATIC CHECK · DIALECTS</div>
 <div class="h2 in" style="--d:.3s;margin-top:16px;font-size:76px">寫得出來,也要寫得對</div>
 <div class="row" style="gap:50px;margin-top:50px;align-items:flex-start">
  <div class="card code" style="padding:30px 40px;width:820px">{lines}</div>
  <div style="display:flex;flex-direction:column;gap:20px;width:760px">
   <div class="iss pop" style="--d:3.2s"><b class="warn">⚠ 第 3 行</b> step 是 IEC 關鍵字(SFC),<br>matiec 等嚴格編譯器會拒絕</div>
   <div class="iss pop" style="--d:3.7s"><b class="bad">✘ 第 7 行</b> 型別不符:TIME 指派給 TOD</div>
   <div class="iss pop" style="--d:4.2s"><b class="bad">✘ 第 9 行</b> 未宣告的變數 mixer</div>
   <div class="row pop" style="--d:4.9s;gap:14px;flex-wrap:wrap;margin-top:10px">
    <span class="badge">IEC</span><span class="badge">CODESYS</span><span class="badge">S7-1500</span>
    <span class="badge">Rockwell</span><span class="badge">三菱</span><span class="badge">Omron</span></div>
   <div class="pop" style="--d:5.3s;font-size:28px;color:#aab8cc">依目標廠牌提示方言差異與保留字</div>
  </div>
 </div>""", css="""
.no{color:#4b5b73}
.hl-w{animation:typ .35s ease-out var(--d) both,hw 1s ease-out 3.2s both}
.hl-e{animation:typ .35s ease-out var(--d) both,he 1s ease-out 3.7s both}
@keyframes hw{to{background:rgba(251,191,36,.16);box-shadow:inset 4px 0 0 #fbbf24}}
@keyframes he{to{background:rgba(251,113,133,.16);box-shadow:inset 4px 0 0 #fb7185}}
.iss{font-size:31px;line-height:1.5;padding:20px 28px;border-radius:18px;background:rgba(20,32,52,.88);border:1.5px solid rgba(150,200,255,.2)}
"""))

# 5 虛擬 PLC 波形 --------------------------------------------------
S.append(scene("scene05_vplc.html", "虛擬 PLC", 8, """
 <div class="kicker in" style="--d:.1s">VIRTUAL PLC · SCAN CYCLE</div>
 <div class="h2 in" style="--d:.3s;margin-top:16px;font-size:76px">虛擬 PLC 逐週期執行</div>
 <div class="row in" style="--d:.7s;gap:40px;margin-top:50px;align-items:stretch">
  <div class="card" style="width:400px;padding:34px;display:flex;flex-direction:column;gap:26px">
   <div style="font-size:28px;color:#aab8cc">掃描週期</div>
   <div id="cyc" class="mono" style="font-size:96px;font-weight:800;color:#5eead4;line-height:1">0</div>
   <div class="io"><span>start</span><i id="L0"></i></div>
   <div class="io"><span>stop</span><i id="L1"></i></div>
   <div class="io"><span>motor</span><i id="L2"></i></div>
   <div class="io"><span>t.Q</span><i id="L3"></i></div>
   <div class="io"><span>cnt</span><b id="cnt" class="mono" style="font-size:40px;color:#fcd34d">0</b></div>
  </div>
  <div class="card" style="padding:30px 36px">
   <svg width="1180" height="560" viewBox="0 0 1180 560">
    <defs><clipPath id="clip"><rect id="rv" x="0" y="0" width="0" height="560"/></clipPath></defs>
    <g font-size="28" font-family="Noto Sans Mono CJK TC,monospace" fill="#9be8db">
     <text x="0" y="68">start</text><text x="0" y="168">stop</text><text x="0" y="268">motor</text>
     <text x="0" y="368">t.Q</text><text x="0" y="478">cnt</text></g>
    <g id="grid" stroke="rgba(232,238,247,.08)"></g>
    <g clip-path="url(#clip)" fill="none" stroke-width="4" id="tr"></g>
    <line id="cur" x1="140" x2="140" y1="20" y2="540" stroke="#fcd34d" stroke-width="2" stroke-dasharray="6 6"/>
   </svg>
  </div>
 </div>
<script>
const N=80,X0=140,W=1020,dx=W/N;
const sig={start:c=>c>=2&&c<40,stop:c=>c>=60,motor:c=>c>=2&&c<60,tq:c=>c>=52&&c<60};
const cntv=c=>c<52?0:Math.min(c-51,8);
function path(f,yHi,yLo){let d='',p=null;for(let c=0;c<=N;c++){const y=f(c)?yHi:yLo,x=X0+c*dx;
 d+=(c==0?'M':'L')+x+' '+(p===null?y:p)+(p!==null&&p!==y?' L'+x+' '+y:'');p=y;}return d;}
const tr=document.getElementById('tr'),g=document.getElementById('grid');
for(let c=0;c<=N;c+=10){const l=document.createElementNS('http://www.w3.org/2000/svg','line');
 l.setAttribute('x1',X0+c*dx);l.setAttribute('x2',X0+c*dx);l.setAttribute('y1',20);l.setAttribute('y2',540);g.appendChild(l);}
[['start',40,'#5eead4'],['stop',140,'#fb7185'],['motor',240,'#a78bfa'],['tq',340,'#fcd34d']].forEach(([k,y,col])=>{
 const p=document.createElementNS('http://www.w3.org/2000/svg','path');p.setAttribute('d',path(sig[k],y,y+44));
 p.setAttribute('stroke',col);tr.appendChild(p);});
let d='',py=530;for(let c=0;c<=N;c++){const x=X0+c*dx,y=530-cntv(c)*11;d+=(c?'L'+x+' '+py+' L':'M')+x+' '+y;py=y;}
const pc=document.createElementNS('http://www.w3.org/2000/svg','path');pc.setAttribute('d',d);pc.setAttribute('stroke','#fcd34d');tr.appendChild(pc);
const T0=1.0,T1=5.6;
function tick(){const t=performance.now()/1000;const f=Math.max(0,Math.min(1,(t-T0)/(T1-T0)));const c=Math.round(f*N);
 document.getElementById('rv').setAttribute('width',X0+f*W);
 const cx=X0+f*W;const cu=document.getElementById('cur');cu.setAttribute('x1',cx);cu.setAttribute('x2',cx);
 document.getElementById('cyc').textContent=c;document.getElementById('cnt').textContent=cntv(c);
 ['start','stop','motor','tq'].forEach((k,i)=>document.getElementById('L'+i).className=sig[k](c)?'on':'');
 requestAnimationFrame(tick);}
requestAnimationFrame(tick);
</script>""", css="""
.io{display:flex;justify-content:space-between;align-items:center;font-size:32px;font-family:"Noto Sans Mono CJK TC",monospace}
.io i{width:34px;height:34px;border-radius:50%;background:#1e293b;border:2px solid #334155}
.io i.on{background:#34d399;box-shadow:0 0 24px #34d399;border-color:#6ee7b7}
"""))

# 6 情境測試 --------------------------------------------------------
rows = [("上電待機", ""), ("按正轉 → 正轉運轉", ""), ("正轉中按逆轉無效", ""), ("停止優先", ""), ("等待 2 秒才可逆轉", "")]
rws = "".join(f'<div class="tr"><span>{i+1}. {n}</span><b class="okm pop" style="--d:{1.0+i*.45:.2f}s">✔ 通過</b></div>'
              for i, (n, _) in enumerate(rows))
S.append(scene("scene06_scenario.html", "情境測試", 8, f"""
 <div class="kicker in" style="--d:.1s">SCENARIO · INVARIANTS</div>
 <div class="h2 in" style="--d:.3s;margin-top:16px;font-size:76px">每個掃描週期都檢查安全互鎖</div>
 <div class="row" style="gap:50px;margin-top:50px;align-items:flex-start">
  <div class="card in" style="--d:.6s;width:760px;padding:30px 36px">
   <div style="font-size:30px;font-weight:800;margin-bottom:16px">BM-02 正逆轉互鎖 · 參考解</div>
   {rws}
   <div class="row" style="gap:14px;margin-top:22px;flex-wrap:wrap">
    <span class="badge mono" style="font-size:24px">🛡 NOT (fwd AND rev)</span>
    <span class="badge mono" style="font-size:24px">🛡 NOT (stop AND (fwd OR rev))</span></div>
  </div>
  <div class="alertwrap"><div class="card alert" style="width:780px;padding:34px 40px">
   <div style="font-size:30px;color:#fda4af;font-weight:700">錯誤解:拿掉電氣互鎖</div>
   <div style="font-size:46px;font-weight:900;margin-top:14px">⚠ 正逆轉互鎖 違反</div>
   <div class="mono" style="font-size:40px;color:#fb7185;margin-top:8px">@ 第 9 週期</div>
   <svg width="700" height="150" style="margin-top:20px">
    <g font-size="26" font-family="monospace" fill="#9be8db"><text x="0" y="40">fwd</text><text x="0" y="115">rev</text></g>
    <path d="M90 50 L250 50 L250 20 L690 20" stroke="#5eead4" stroke-width="4" fill="none"/>
    <path d="M90 125 L400 125 L400 95 L690 95" stroke="#a78bfa" stroke-width="4" fill="none"/>
    <rect x="400" y="10" width="290" height="125" fill="rgba(251,113,133,.22)" stroke="#fb7185" stroke-dasharray="6 5"/>
   </svg>
  </div></div>
 </div>
 <div class="sub in" style="--d:5.6s;margin-top:40px;font-size:32px">實務工控題庫 20 題 · 每題附「故意寫錯」的解答,必須被抓到</div>
""", css="""
.tr{display:flex;justify-content:space-between;font-size:30px;padding:12px 4px;border-bottom:1px solid rgba(150,200,255,.12)}
.okm{color:#34d399;white-space:nowrap}
.alertwrap{opacity:0;animation:pop .8s cubic-bezier(.2,1.4,.35,1) 3.6s both}
.alert{border-color:rgba(251,113,133,.7);background:linear-gradient(165deg,rgba(70,20,34,.92),rgba(30,10,20,.94));animation:shake .5s ease-in-out 4.3s 1}
@keyframes shake{0%,100%{transform:none}20%{transform:translateX(-14px)}40%{transform:translateX(12px)}60%{transform:translateX(-8px)}80%{transform:translateX(5px)}}
"""))

# 7 戲劇景:獨立參考實作 -------------------------------------------
S.append(scene("scene07_reference.html", "交叉驗證", 8, """
 <div class="kicker in" style="--d:.3s;color:#fcd34d">INDEPENDENT REFERENCE</div>
 <div class="shk"><div class="h1 pop" style="--d:.7s;margin-top:26px;font-size:128px">不是自己驗證自己</div></div>
 <div class="row" style="gap:44px;margin-top:56px">
  <div class="card pop side" style="--d:1.8s">⚙️ 虛擬 PLC<div class="cap">本專案直譯器</div></div>
  <div class="vs in" style="--d:2.3s">⇄<div class="cap" style="color:#fcd34d">逐週期比對</div></div>
  <div class="card pop side" style="--d:2.0s">🔧 matiec<div class="cap">OpenPLC 核心 · ST → C → gcc</div></div>
 </div>
 <div class="row" style="gap:20px;margin-top:60px">
  <div class="stat in" style="--d:3.0s"><b data-n="67">0</b><span>支程式</span></div>
  <div class="stat in" style="--d:3.3s"><b data-n="60">0</b><span>支完全一致</span></div>
  <div class="stat in" style="--d:3.6s"><b data-n="5">0</b><span>個直譯器缺陷被揪出並修正</span></div>
 </div>
<script>
function tick(){const t=performance.now()/1000;document.querySelectorAll('[data-n]').forEach((e,i)=>{
 const f=Math.max(0,Math.min(1,(t-3.2-i*.3)/1.6));e.textContent=Math.round(e.dataset.n*(1-Math.pow(1-f,3)));});
 requestAnimationFrame(tick);}requestAnimationFrame(tick);
</script>""", css="""
.bg{background:radial-gradient(1000px 700px at 50% 40%,rgba(251,191,36,.10),transparent 65%),linear-gradient(160deg,#0b1220,#04060b)!important}
.shk{animation:shake2 .45s ease-in-out 1.45s 1}
@keyframes shake2{0%,100%{transform:none}25%{transform:translateX(-12px)}50%{transform:translateX(10px)}75%{transform:translateX(-6px)}}
.side{font-size:44px;font-weight:900;padding:30px 48px;text-align:center;min-width:460px}
.cap{font-size:26px;font-weight:500;color:#aab8cc;margin-top:8px}
.vs{font-size:90px;color:#fcd34d;text-align:center;font-weight:900}
.stat{text-align:center;width:420px}.stat b{display:block;font-size:110px;font-weight:900;color:#fcd34d;line-height:1}
.stat span{font-size:30px;color:#cbd5e1}
"""))

# 8 匯出 ------------------------------------------------------------
vendors = [("PLCopen XML", "CODESYS · TwinCAT", "✔ TC6 XSD"), ("Siemens SCL", "TIA Portal S7-1200/1500", ""),
           ("Rockwell L5X", "Studio 5000", ""), ("三菱 GX Works3", "MELSEC iQ-R / iQ-F", ""), ("Omron Sysmac", "NJ / NX 系列", "")]
cards = "".join(f'<div class="card pop vc" style="--d:{1.4+i*.3:.1f}s"><div class="vn">{n}</div><div class="vs2">{s}</div>'
                + (f'<div class="badge" style="margin-top:14px;font-size:24px">{b}</div>' if b else "") + "</div>"
                for i, (n, s, b) in enumerate(vendors))
S.append(scene("scene08_export.html", "跨廠牌匯出", 7, f"""
 <div class="kicker in" style="--d:.1s">MULTI-VENDOR EXPORT</div>
 <div class="h2 in" style="--d:.3s;margin-top:16px">一份 ST,五種廠牌格式</div>
 <div class="pop stcore" style="--d:.8s;margin-top:50px">.st</div>
 <div class="row" style="gap:22px;margin-top:46px;align-items:stretch">{cards}</div>
 <div class="sub in" style="--d:3.2s;margin-top:46px;font-size:32px">點位表 → TIA 變數表 · Logix 標籤 · GX 全域標籤 · Sysmac 全域變數 · CODESYS GVL</div>
""", css="""
.stcore{font-size:64px;font-weight:900;padding:18px 54px;border-radius:22px;background:rgba(45,212,191,.16);border:2px solid rgba(45,212,191,.6);color:#c8fff6}
.vc{width:300px;padding:28px 18px;text-align:center;align-self:stretch}
.vn{font-size:32px;font-weight:900;white-space:nowrap}.vs2{font-size:24px;color:#aab8cc;margin-top:8px}
"""))

# 9 數據 ------------------------------------------------------------
stats = [("692", "項自動測試"), ("112/112", "IEC 標準函式 / FB"), ("20", "題實務工控題庫"), ("67", "支交叉驗證程式")]
tiles = "".join(f'<div class="card pop tile" style="--d:{.9+i*.3:.1f}s"><b>{n}</b><span>{s}</span></div>' for i, (n, s) in enumerate(stats))
S.append(scene("scene09_quality.html", "用測試說話", 7, f"""
 <div class="kicker in" style="--d:.1s">QUALITY</div>
 <div class="h2 in" style="--d:.3s;margin-top:16px">用測試說話</div>
 <div class="row" style="gap:30px;margin-top:60px">{tiles}</div>
 <div class="row in" style="--d:2.4s;gap:20px;margin-top:56px">
  <span class="badge">GitHub Actions CI</span><span class="badge">Playwright UI E2E</span>
  <span class="badge">PLCopen TC6 XSD</span><span class="badge">matiec 對帳</span></div>
""", css="""
.tile{width:390px;padding:40px 16px;text-align:center}
.tile b{display:block;font-size:80px;font-weight:900;color:#5eead4;line-height:1.05;white-space:nowrap}
.tile span{font-size:30px;color:#cbd5e1}
""").copy())
# 第 9 景用 ui8 雙頁籤截圖當底
p9 = os.path.join(OUT, "scene09_quality.html")
h = open(p9, encoding="utf-8").read().replace('<div class="stage"',
    '<div class="hero-img"><img src="assets/asset_02.png" style="opacity:.34"></div><div class="scrim" style="--scrim:.72"></div><div class="stage"', 1)
open(p9, "w", encoding="utf-8").write(h)

# 10 CTA ------------------------------------------------------------
S.append(scene("scene10_cta.html", "PLC ST Studio", 7, """
 <div class="h1 pop" style="--d:.3s;font-size:150px">PLC ST Studio</div>
 <div class="row" style="gap:26px;margin-top:46px">
  <div class="chip pop" style="--d:1.0s">✍️ 產生</div><div class="chip pop" style="--d:1.25s">🧪 驗證</div>
  <div class="chip pop" style="--d:1.5s">📦 匯出</div></div>
 <div class="sub in mono" style="--d:2.0s;margin-top:56px;font-size:44px;color:#9be8db">github.com/dofliu/PLC_ST_Auto</div>
 <div class="sub in" style="--d:2.5s;margin-top:20px;font-size:30px">v1.0 衝刺中 · 各廠牌實機驗證進行中</div>
""", fx=True))

trans = ["fade", "smoothleft", "circleopen", "smoothup", "fade", "fadeblack", "circleopen", "smoothleft", "fade"]
for s, tr in zip(S, trans):
    s["transition"] = tr
json.dump({"fps": 30, "width": 1920, "height": 1080, "xfade": 0.6, "scenes": S},
          open(os.path.join(OUT, "storyboard.json"), "w"), ensure_ascii=False, indent=1)
print("ok", len(S), sum(s["duration"] for s in S))
