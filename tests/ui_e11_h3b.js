// E11 H3(第 2 次)UI 測試:「模擬」頁機架燈號跟著模擬(S7-1200)。
// 液位槽範例:未模擬 = 第 1 次的綁定顯示 → 單步(暫停:外框 = 已綁定、輸入燈可點、RUN 黃)→ 點輸入燈 = I/O 面板開關
// (待寫入閃爍、與 I/O 面板同步、連點取消、鍵盤空白鍵)→ 啟動 → 泵浦輸出燈亮 → 改 AI 原始值 → 出料閥燈 / 閥開度讀值 →
// 執行(RUN 綠)/ 暫停 / 執行中改程式 → 批次回放(唯讀、RUN 綠、波形游標回放任一週期)→ 長時程 → 執行期錯誤(ERROR 紅:互動 / 批次)→
// 設備回授驅動的輸入(藍框、不可切換)→ WORD 整組讀取切換位元、只在點位表 / 程式沒有 AT 的變數(虛線、提示原因)→
// 程式修改後回到綁定顯示 → 深色主題 → 手機點按切換 → 沒有機架時模擬照常。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e11_h3b.js [截圖資料夾]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e11_h3b') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });

const ERR_ST = `PROGRAM ErrDemo
VAR
  I_Div AT %I0.0 : BOOL; (* TRUE → 索引超出範圍(執行期錯誤) *)
  Q_Ok AT %Q0.0 : BOOL;
  arr : ARRAY[0..3] OF INT;
  idx : INT;
  r : INT;
END_VAR
IF I_Div THEN idx := 9; ELSE idx := 0; END_IF;
r := arr[idx];
Q_Ok := NOT I_Div;
END_PROGRAM
`;
const WORD_ST = `PROGRAM WordDemo
VAR
  DI_Word AT %IW8 : WORD; (* SM 1221 DI16 整組讀取:%I8.0 = 位元 8、%I9.0 = 位元 0 *)
  Q_Any AT %Q0.0 : BOOL;
  X_NoAt : BOOL; (* 點位表有位址、程式宣告沒有 AT *)
END_VAR
Q_Any := DI_Word <> 0 OR X_NoAt;
END_PROGRAM
`;
const WORD_CSV = `name,type,direction,init,comment,address
DI_Word,WORD,IN,,整組讀取,%IW8
Q_Any,BOOL,OUT,,,%Q0.0
I_Spare,BOOL,IN,,只在點位表,%I0.5
X_NoAt,BOOL,IN,,程式沒有 AT,%I0.6
`;
const FB_SCN = JSON.stringify({ scan_ms: 10, feedback: [{ name: '泵浦接觸器回授', when: 'Q_Pump', target: 'I_PumpFb', delay: '200ms' }],
  steps: [{ name: '待機', cycles: 1, expect: {} }] });
const TANK_EVENTS = '0:I_StopOk=TRUE\n0:I_EStopOk=TRUE\n0:I_LevelLow=TRUE\n1:I_StartPB=TRUE\n3:I_StartPB=FALSE\n5:AI_Level=13824';

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  pg.on('dialog', d => d.accept());
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const clearToasts = p => p.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  // 頁面本身不捲動(頁籤欄內捲動):比視窗高的區塊先暫時把視窗拉高再截圖,截完還原
  const shotClip = async (sels, f, p = pg) => { await clearToasts(p); const vp = p.viewportSize();
    const h = await p.evaluate(ss => { document.getElementById('drawer').style.visibility = 'hidden'; const r = ss.map(s => document.querySelector(s).getBoundingClientRect());
      return Math.max(...r.map(x => x.bottom)) - Math.min(...r.map(x => x.top)); }, sels);
    if (h + 200 > vp.height) await p.setViewportSize({ width: vp.width, height: Math.ceil(h + 260) });
    await p.$eval(sels[0], e => e.scrollIntoView()); await p.waitForTimeout(250);
    const clip = await p.evaluate(ss => { const r = ss.map(s => document.querySelector(s).getBoundingClientRect()), x = Math.min(...r.map(v => v.left)), y = Math.min(...r.map(v => v.top));
      return { x, y, width: Math.max(...r.map(v => v.right)) - x, height: Math.max(...r.map(v => v.bottom)) - y }; }, sels);
    await p.screenshot({ path: S + f, clip }); await p.evaluate(() => { document.getElementById('drawer').style.visibility = ''; }); await p.setViewportSize(vp); };
  const shotEl = (sel, f, p = pg) => shotClip([sel], f, p);
  const T = async (t, p = pg) => { await p.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  // 等機架卡片反映最新程式 / 點位表:取消去抖動中的重新整理(它晚 600 ms 重畫機架會關掉提示),直接重新整理
  const settle = async (p = pg) => { await p.waitForTimeout(80); await p.evaluate(() => { clearTimeout(rk.t); return rackRefresh(); }); await p.waitForTimeout(120); };
  const led = ch => `#rkstage .rkled[data-ch="${ch}"]`;
  // 先把元素捲進畫面、等捲動事件送完(捲動會隱藏提示),再點 / 移過去
  const inView = async (sel, p = pg) => { await p.$eval(sel, e => e.scrollIntoView({ block: 'center', inline: 'nearest' })); await p.waitForTimeout(120); };
  const clickLed = async (ch, p = pg) => { await clearToasts(p); await inView(led(ch), p); await p.click(led(ch), { force: true }); };
  const step = async (p = pg) => { await p.click('#sim_step'); await p.waitForFunction(() => !sim.busy); await p.waitForTimeout(60); };
  const tipOf = async (sel, p = pg) => { await inView(sel, p); await p.mouse.move(2, 2); await p.hover(sel, { force: true }); await p.waitForFunction("!document.getElementById('rktip').hidden"); return (await p.innerText('#rktip')).replace(/\n/g, ' | '); };
  const st = (p = pg) => p.evaluate(() => {
    const q = s => [...document.querySelectorAll(s)], id = e => e.dataset.ch || e.dataset.place + ':' + e.dataset.led, lab = document.getElementById('rklive');
    return { on: q('#rkstage .rkled.on').map(id).filter(x => !x.endsWith(':DIAG')).sort(), bd: q('#rkstage .rkled.bd').map(id).sort(), ns: q('#rkstage .rkled.ns').map(id).sort(),
      pend: q('#rkstage .rkled.pend').map(id).sort(), sw: q('#rkstage .rkled.rksw').map(id).sort(), drv: q('#rkstage .rkled.drv').map(id).sort(),
      av: q('#rkstage .rkav').map(e => e.dataset.ch + '=' + e.querySelector('i').textContent + (e.classList.contains('pend') ? '*' : '')),
      run: q('#rkstage .rkled[data-led="RUN"]').map(e => e.classList.contains('on') ? 'g' : e.classList.contains('alt') ? 'y' : '-').join(''),
      err: q('#rkstage .rkled[data-led="ERROR"]').map(e => e.classList.contains('on') ? 'r' : '-').join(''),
      live: lab.hidden ? '' : lab.innerText, leg: document.getElementById('rklegend').innerText, mode: sim.mode, spend: JSON.stringify(sim.pend) };
  });
  const io = (name, p = pg) => p.evaluate(n => { const e = document.querySelector(`#io [aria-label="${n}"]`); if (!e) return null;
    return { checked: e.getAttribute('aria-checked'), on: e.classList.contains('on'), pend: e.classList.contains('pend'), value: e.value, text: e.textContent }; }, name);

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));
  await T('sim');
  await pg.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");

  // ---- 1. 液位槽範例:未執行模擬 = 第 1 次的綁定顯示 ----
  await pg.click('#rkempty button:has-text("試用:液位槽範例")');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await pg.waitForFunction("[...document.querySelectorAll('#rkstage img')].every(i=>i.complete&&i.naturalWidth>0)");
  let s = await st();
  const BOUND = ['2:DI.0', '2:DI.1', '2:DI.2', '3:DQ.0', '4:AI.0', '5:AQ.0', 'cpu:DI.0', 'cpu:DI.1', 'cpu:DI.2', 'cpu:DQ.0', 'cpu:DQ.1'];
  ok('E11H3B-01 未執行模擬:維持第 1 次的綁定顯示(11 顆綁定的燈亮、沒有外框、RUN 黃、圖例「已綁定變數的通道」、沒有模擬狀態列)', JSON.stringify(s.on) === JSON.stringify(BOUND) &&
    !s.bd.length && !s.sw.length && s.run === 'y' && s.err === '-' && s.leg.includes('已綁定變數的通道') && s.live === '', JSON.stringify(s));
  ok('E11H3B-02 類比通道讀值晶片(模組下方;CPU 內建 AI 沒有燈號也看得到):未模擬時顯示綁定的變數名稱', JSON.stringify(s.av) ===
    JSON.stringify(['cpu:AI.0=AI_Temp', '4:AI.0=AI_Level', '5:AQ.0=AQ_ValvePos']), JSON.stringify(s.av));
  const geo = await pg.evaluate(() => ({ stage: parseFloat(document.getElementById('rkstage').style.height), caps: [...document.querySelectorAll('#rkstage .rkcap')].map(e => e.offsetTop + e.offsetHeight) }));
  ok('E11H3B-03 機架舞台高度包含讀值晶片(說明區不被裁切)', geo.caps.every(y => y <= geo.stage), JSON.stringify(geo));
  await clickLed('cpu:DI.1');
  ok('E11H3B-04 尚未開始模擬時點輸入燈:不會啟動模擬,提示「執行模擬後燈號跟著變數」', await pg.evaluate(() => sim.id === null && sim.mode === 'stop') &&
    (await pg.innerText('#rktip')).includes('執行模擬後燈號跟著變數'), await pg.innerText('#rktip'));

  // ---- 2. 單步:暫停,燈號跟著模擬 ----
  await step();
  s = await st();
  ok('E11H3B-05 單步後(暫停):狀態列「暫停 · 週期 1」、RUN 黃、圖例改為「亮燈 = TRUE / 外框 = 已綁定」', s.mode === 'pause' && /暫停 · 週期 1 · 10 ms/.test(s.live) && s.run === 'y' &&
    s.leg.includes('亮燈 = TRUE') && s.leg.includes('外框 = 已綁定'), s.live + ' / ' + s.leg.replace(/\n/g, ' '));
  ok('E11H3B-06 輸入全為 FALSE → 數位燈全滅,類比通道有模擬值(綠);11 個綁定通道都有外框', JSON.stringify(s.on) === JSON.stringify(['4:AI.0', '5:AQ.0']) &&
    JSON.stringify(s.bd) === JSON.stringify(BOUND) && !s.ns.length, JSON.stringify(s.on));
  ok('E11H3B-07 可點的只有綁定 BOOL 輸入的 6 顆燈(CPU DI 0–2、SM 1221 DI 0–2);輸出燈不可點', JSON.stringify(s.sw) ===
    JSON.stringify(['2:DI.0', '2:DI.1', '2:DI.2', 'cpu:DI.0', 'cpu:DI.1', 'cpu:DI.2']), JSON.stringify(s.sw));
  ok('E11H3B-08 讀值晶片改顯示原始值(0)', JSON.stringify(s.av) === JSON.stringify(['cpu:AI.0=0', '4:AI.0=0', '5:AQ.0=0']), JSON.stringify(s.av));
  const aria = await pg.evaluate(() => { const e = document.querySelector('#rkstage .rkled[data-ch="cpu:DI.1"]'); return [e.getAttribute('role'), e.tabIndex, e.getAttribute('aria-checked'), e.getAttribute('aria-label')]; });
  ok('E11H3B-09 可點的燈有 role=switch、可用 Tab 聚焦、aria-checked 與名稱(變數 + 位址)', aria[0] === 'switch' && aria[1] === 0 && aria[2] === 'false' && aria[3] === 'I_StopOk(%I0.1)', JSON.stringify(aria));

  // ---- 3. 點輸入燈 = I/O 面板開關 ----
  await clickLed('cpu:DI.1');
  s = await st();
  let sw = await io('I_StopOk');
  ok('E11H3B-10 點 I_StopOk 的燈:待寫入(亮 + 閃爍外框)、與 I/O 面板開關同步(勾選 + 待寫入框)', s.pend.join() === 'cpu:DI.1' && s.on.includes('cpu:DI.1') &&
    s.spend === '{"I_StopOk":true}' && sw.checked === 'true' && sw.pend && s.leg.includes('待寫入'), JSON.stringify({ pend: s.pend, spend: s.spend, sw }));
  let tip = await tipOf(led('cpu:DI.1'));
  ok('E11H3B-11 提示:模擬值 FALSE、待寫入 TRUE(按「單步」或「執行」後生效)、點一下切換', tip.includes('模擬值:FALSE') && tip.includes('待寫入:TRUE') && tip.includes('點一下切換'), tip);
  await clickLed('cpu:DI.1');
  s = await st(); sw = await io('I_StopOk');
  ok('E11H3B-12 再點一次 = 取消待寫入(燈熄、I/O 面板開關回到未勾選)', !s.pend.length && s.spend === '{}' && !s.on.includes('cpu:DI.1') && sw.checked === 'false' && !sw.pend, JSON.stringify({ s: s.spend, sw }));
  await pg.click('#io [aria-label="I_EStopOk"]');
  s = await st();
  ok('E11H3B-13 反過來在 I/O 面板切換開關:機架燈同步顯示待寫入', s.pend.join() === 'cpu:DI.2' && s.on.includes('cpu:DI.2'), JSON.stringify(s.pend));
  for (const ch of ['cpu:DI.1', '2:DI.1', 'cpu:DI.0']) await clickLed(ch);
  await step();
  s = await st();
  ok('E11H3B-14 啟動(停止鈕常閉、急停正常、低液位、按啟動)→ 單步:輸入燈亮、泵浦輸出燈 Q_Pump(%Q0.0)亮', !s.pend.length &&
    ['cpu:DI.0', 'cpu:DI.1', 'cpu:DI.2', '2:DI.1', 'cpu:DQ.0'].every(x => s.on.includes(x)) && !s.on.includes('cpu:DQ.1') && (await io('Q_Pump')).on, JSON.stringify(s.on));
  await inView(led('cpu:DI.0')); await pg.mouse.move(2, 2); await pg.focus(led('cpu:DI.0'));
  ok('E11H3B-15 鍵盤:Tab 聚焦輸入燈時顯示提示', await pg.evaluate(() => !document.getElementById('rktip').hidden && document.getElementById('rktip').innerText.includes('I_StartPB')));
  await pg.keyboard.press('Space');
  await step();
  s = await st();
  ok('E11H3B-16 鍵盤空白鍵切換(放開啟動鈕)→ 單步:啟動燈熄,自保持 → 泵浦仍亮', !s.on.includes('cpu:DI.0') && s.on.includes('cpu:DQ.0'), JSON.stringify(s.on));

  // ---- 4. 類比:改 AI 原始值 → 出料閥 / 閥開度 ----
  await pg.fill('#io input[aria-label="AI_Level"]', '13824'); await pg.dispatchEvent('#io input[aria-label="AI_Level"]', 'change');
  s = await st();
  ok('E11H3B-17 在 I/O 面板輸入 AI_Level = 13824:機架讀值晶片顯示待寫入的原始值', s.av.includes('4:AI.0=13824*'), JSON.stringify(s.av));
  await step();
  s = await st();
  ok('E11H3B-18 單步:液位 50 % > 20 % → 出料閥燈 Q_Valve(%Q0.1)亮、閥開度 AQ_ValvePos 讀值 13824', s.on.includes('cpu:DQ.1') &&
    JSON.stringify(s.av) === JSON.stringify(['cpu:AI.0=0', '4:AI.0=13824', '5:AQ.0=13824']), JSON.stringify(s.av));
  tip = await tipOf('#rkstage .rkav[data-ch="5:AQ.0"]');
  ok('E11H3B-19 讀值晶片也有提示:類比輸出通道、AQ_ValvePos、模擬值 13824(原始值)、輸出不可強制', tip.includes('類比輸出 通道 0') && tip.includes('AQ_ValvePos') &&
    tip.includes('模擬值:13824') && tip.includes('原始值') && tip.includes('不可強制'), tip);
  await pg.click('#rkchbox summary');
  await pg.waitForFunction(() => document.querySelector('#rkch tr.ch[data-ch="4:AI.0"] td.lv').innerText.trim() !== '—');  // <details> 的 toggle 事件是非同步的
  const tv = await pg.evaluate(() => Object.fromEntries([...document.querySelectorAll('#rkch tr.ch')].map(r => [r.dataset.ch, r.querySelector('td.lv').innerText.trim()])));
  // E11 H4 起示範機架有類比量程:類比值寫成「原始值 = 工程值(訊號值)」
  ok('E11H3B-20 通道表「模擬值」欄:數位 TRUE / FALSE、類比原始值(H4:= 工程值)', tv['cpu:DQ.0'].includes('TRUE') && tv['2:DI.0'].includes('FALSE') && tv['4:AI.0'] === '13824 = 50 %(12 mA)' && tv['cpu:AI.0'] === '0 = 0 °C(0 V)', JSON.stringify(tv));
  await pg.mouse.move(5, 5);
  await shotEl('#rackcard', '01_live_pump_valve.png');
  await pg.click('#rkchbox summary');
  await clearToasts(pg);
  await pg.click('#rkstage .rkav[data-ch="4:AI.0"]', { force: true });
  // E11 H4:有量程的類比輸入先開「輸入工程值」小視窗,其中「到 I/O 面板輸入原始值」= H3b 原本的行為
  await pg.waitForFunction("!document.getElementById('rkeng').hidden");
  await pg.click('#rkengio');
  ok('E11H3B-21 點類比輸入的燈號 / 讀值:跳到 I/O 面板 AI_Level 的數值欄(可直接輸入原始值;H4 起經工程值小視窗的按鈕)', await pg.evaluate(() => document.activeElement && document.activeElement.getAttribute('aria-label') === 'AI_Level'));
  // 深色主題(讀值晶片維持深底亮字)
  await pg.evaluate(() => setTheme('dark'));
  await pg.mouse.move(2, 2); await pg.waitForTimeout(150);
  await shotEl('#rackcard', '06_dark.png');
  const dk = await pg.evaluate(() => [getComputedStyle(document.querySelector('#rkstage .rkav')).backgroundColor, getComputedStyle(document.querySelector('#rkstage .rkav.lv i')).color]);
  ok('E11H3B-21b 深色主題:讀值晶片維持深底亮綠字(兩種主題都清楚)', dk[0] === 'rgb(29, 34, 40)' && dk[1] === 'rgb(109, 255, 143)', JSON.stringify(dk));
  await pg.evaluate(() => setTheme('auto'));

  // ---- 5. 執行 / 暫停 / 執行中修改程式 ----
  await pg.click('#sim_run');
  await pg.waitForFunction(() => document.getElementById('rklive').innerText.includes('執行中'));
  s = await st();
  ok('E11H3B-22 執行:RUN/STOP 綠、狀態列「▶ 執行中」', s.run === 'g' && s.mode === 'run', s.live);
  await pg.evaluate(() => { const c = document.getElementById('code'); c.value += '\n(* 執行中修改 *)\n'; }); await settle();
  await pg.waitForTimeout(150);
  s = await st();
  ok('E11H3B-23 執行中修改程式:燈號繼續跟著(仍在執行舊程式)並提示', s.run === 'g' && s.bd.length === 11 && s.live.includes('模擬仍在執行修改前的程式'), s.live);
  await pg.click('#sim_pause');
  await pg.waitForFunction(() => sim.mode === 'pause' && !sim.busy); await pg.waitForTimeout(100);
  s = await st();
  ok('E11H3B-24 暫停後(程式已修改):回到綁定顯示,提示重新開始模擬', s.run === 'y' && !s.bd.length && JSON.stringify(s.on) === JSON.stringify(BOUND) && s.live.includes('已修改'), s.live);
  await step();
  s = await st();
  ok('E11H3B-25 單步 = 以新程式重新開始:燈號再次跟著模擬(輸入回初值、泵浦熄)', s.bd.length === 11 && !s.on.includes('cpu:DQ.0') && /週期 1 ·/.test(s.live), s.live);

  // ---- 6. 批次回放 + 波形游標 ----
  await pg.evaluate(ev => { document.getElementById('batchbox').open = true; document.getElementById('events').value = ev; document.getElementById('cycles').value = '400'; document.getElementById('dur').value = ''; longUi(); }, TANK_EVENTS);
  await pg.click('#batchbtn');
  await pg.waitForFunction(() => sim.mode === 'replay' && lastWave && lastWave.rows.length === 400);
  await pg.waitForTimeout(100);
  s = await st();
  ok('E11H3B-26 批次執行後:狀態列「批次回放 · 週期 400(最後一個週期)」、RUN 綠、輸入燈不可點', s.live.includes('批次回放') && s.live.includes('週期 400') && s.live.includes('最後一個週期') &&
    s.run === 'g' && !s.sw.length, s.live);
  ok('E11H3B-27 最後一個週期:泵浦 3 s 沒有接觸器回授 → 警報燈 Q_AlarmLamp(%Q12.0)亮、泵浦 / 出料閥熄、閥開度 0', s.on.includes('3:DQ.0') && !s.on.includes('cpu:DQ.0') &&
    !s.on.includes('cpu:DQ.1') && s.av.includes('5:AQ.0=0') && s.av.includes('4:AI.0=13824'), JSON.stringify(s));
  tip = await tipOf(led('cpu:DI.1'));
  ok('E11H3B-28 批次回放時的提示:唯讀(按「執行」或「單步」開始互動模擬後可以切換)', tip.includes('批次回放(唯讀)'), tip);
  await pg.evaluate(() => { const bx = document.getElementById('wavebox'); bx.scrollTop = 0; bx.scrollIntoView({ block: 'center' }); }); await pg.waitForTimeout(120);
  const hover = async idx => { const r = await pg.evaluate(() => { const c = document.getElementById('wave').getBoundingClientRect(); return { x: c.left, y: c.top, w: c.width, span: wv.span, i0: wv.i0 }; });
    await pg.mouse.move(r.x + 132 + (idx - r.i0 + 0.5) * (r.w - 142) / r.span, r.y + 30); await pg.waitForTimeout(80); };
  await hover(150);
  s = await st();
  ok('E11H3B-29 把游標移到波形第 150 週期:機架回放那個週期(泵浦亮、出料閥亮、閥開度 13824、警報熄),狀態列標示「游標」', s.live.includes('週期 151') && s.live.includes('游標') &&
    s.on.includes('cpu:DQ.0') && s.on.includes('cpu:DQ.1') && !s.on.includes('3:DQ.0') && s.av.includes('5:AQ.0=13824'), s.live + ' ' + JSON.stringify(s.on));
  // 截圖:機架 + 波形,游標停在第 150 週期(先把視窗拉高、捲到機架卡片,再移游標,最後截圖)
  await clearToasts(pg);
  const vp0 = pg.viewportSize();
  await pg.evaluate(() => { document.getElementById('batchbox').open = false; document.getElementById('drawer').style.visibility = 'hidden'; });
  const hh = await pg.evaluate(() => document.getElementById('wavebox').getBoundingClientRect().bottom - document.getElementById('rackcard').getBoundingClientRect().top);
  await pg.setViewportSize({ width: vp0.width, height: Math.ceil(hh + 400) });
  await pg.evaluate(() => { document.getElementById('rackcard').scrollIntoView(); document.getElementById('wavebox').scrollTop = 0; }); await pg.waitForTimeout(300);
  await hover(150);
  const clip2 = await pg.evaluate(() => { const a = document.getElementById('rackcard').getBoundingClientRect(), w = document.getElementById('wavebox').getBoundingClientRect();
    return { x: a.left, y: a.top, width: a.width, height: w.bottom - a.top }; });
  ok('E11H3B-29b 截圖時游標仍在第 150 週期(機架顯示泵浦與出料閥亮)', (await st()).live.includes('游標') && (await st()).on.includes('cpu:DQ.0'));
  await pg.screenshot({ path: S + '02_replay_cursor.png', clip: clip2 });
  await pg.evaluate(() => { document.getElementById('drawer').style.visibility = ''; document.getElementById('batchbox').open = true; }); await pg.setViewportSize(vp0);
  await pg.evaluate(() => { const bx = document.getElementById('wavebox'); bx.scrollTop = 0; bx.scrollIntoView({ block: 'center' }); }); await pg.waitForTimeout(120);
  await hover(150);
  await pg.mouse.move(5, 5); await pg.waitForTimeout(80);
  s = await st();
  ok('E11H3B-30 游標離開波形:回到最後一個週期', s.live.includes('週期 400') && s.on.includes('3:DQ.0'), s.live);

  // ---- 7. 長時程(E6 計時器快轉)----
  await pg.evaluate(() => { document.getElementById('dur').value = '2h'; longUi(); });
  await pg.click('#batchbtn');
  await pg.waitForFunction(() => sim.mode === 'replay' && lastWave && lastWave.long);
  await pg.waitForTimeout(100);
  s = await st();
  ok('E11H3B-31 長時程 2 h(720,000 週期,只保留變化點):機架顯示最後一個週期、時間以時分顯示', s.live.includes('週期 720,000') && /2 h|2h|2:00/.test(s.live) && s.on.includes('3:DQ.0') && s.run === 'g', s.live);
  await pg.evaluate(() => { document.getElementById('dur').value = ''; document.getElementById('longmode').checked = false; longUi(); });

  // ---- 8. 執行期錯誤 → ERROR 紅 ----
  await pg.evaluate(src => { document.getElementById('code').value = src; const t = document.getElementById('tags'); t.value = ''; t.dispatchEvent(new Event('input')); }, ERR_ST); await settle();
  s = await st();
  ok('E11H3B-32 換程式後(批次回放屬於舊程式):回到綁定顯示(新程式的 I_Div / Q_Ok)並提示重新開始', !s.bd.length && s.live.includes('已修改') && s.on.join() === 'cpu:DI.0,cpu:DQ.0', s.live + ' ' + JSON.stringify(s.on));
  await step();
  await clickLed('cpu:DI.0');
  await step();
  s = await st();
  ok('E11H3B-33 互動模擬執行期錯誤(陣列索引超出範圍):ERROR 紅、RUN/STOP 黃(停止)、狀態列「✘ 模擬錯誤」', s.mode === 'err' && s.err === 'r' && s.run === 'y' && s.live.includes('模擬錯誤'), s.live);
  tip = await tipOf('#rkstage .rkled[data-led="ERROR"]');
  ok('E11H3B-34 ERROR 燈提示列出錯誤訊息', tip.includes('模擬錯誤') && tip.includes('out of range'), tip);
  await shotEl('#rackcard', '03_runtime_error.png');
  await step();
  s = await st();
  ok('E11H3B-35 再按「單步」重新開始:ERROR 熄、回到暫停', s.mode === 'pause' && s.err === '-' && s.run === 'y', s.live);
  await pg.evaluate(() => { document.getElementById('events').value = '2:I_Div=TRUE'; document.getElementById('cycles').value = '10'; });
  await pg.click('#batchbtn');
  await pg.waitForFunction(() => document.getElementById('runst').classList.contains('er'));
  s = await st();
  ok('E11H3B-36 批次執行錯誤也讓 ERROR 紅(狀態列附錯誤訊息)', s.err === 'r' && s.live.includes('out of range'), s.live);
  await step();
  ok('E11H3B-37 之後單步成功:ERROR 熄', (await st()).err === '-');
  await pg.evaluate(() => { document.getElementById('events').value = '這行不是事件'; });
  await pg.click('#batchbtn');
  await pg.waitForFunction(() => document.getElementById('runst').classList.contains('er'));
  s = await st();
  ok('E11H3B-37b 事件格式錯誤(送出前的輸入錯誤)不讓 ERROR 亮', s.err === '-' && (await pg.innerText('#runst')).includes('事件格式錯誤'), s.live);

  // ---- 9. 設備回授驅動的輸入 ----
  await pg.evaluate(() => rackTry()); await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await T('test'); await pg.click('#scnmode_j'); await pg.fill('#scn', FB_SCN); await pg.click('#scnmode_t'); await pg.waitForTimeout(150);
  await T('sim');
  await step();
  s = await st();
  ok('E11H3B-38 套用設備回授規則:被回授驅動的 I_PumpFb 燈藍框、不可點,圖例「藍框 = 設備回授驅動」', s.drv.join() === '2:DI.2' && !s.sw.includes('2:DI.2') && s.leg.includes('藍框'), JSON.stringify(s.drv));
  tip = await tipOf(led('2:DI.2'));
  ok('E11H3B-39 回授驅動的輸入提示「由設備回授規則「泵浦接觸器回授」驅動,不可手動切換」', tip.includes('由設備回授規則「泵浦接觸器回授」驅動'), tip);
  await clickLed('2:DI.2');
  ok('E11H3B-40 點回授驅動的燈不會寫入', (await st()).spend === '{}');
  for (const ch of ['cpu:DI.1', 'cpu:DI.2', '2:DI.1', 'cpu:DI.0']) await clickLed(ch);
  await step();
  await pg.evaluate(async () => { await simTick(30); });
  s = await st();
  ok('E11H3B-41 泵浦啟動 200 ms 後回授規則令 I_PumpFb := TRUE → 燈自動亮(不會觸發警報)', s.on.includes('cpu:DQ.0') && s.on.includes('2:DI.2') && !s.on.includes('3:DQ.0'), JSON.stringify(s.on));
  await shotEl('#rackcard', '04_feedback_driven.png');
  await pg.uncheck('#usefb');

  // ---- 10. WORD 整組讀取 + 只在點位表 / 程式沒有 AT 的變數 ----
  await pg.evaluate(t => { const e = document.getElementById('tags'); e.value = t; e.dispatchEvent(new Event('input')); }, WORD_CSV);
  await pg.evaluate(src => { document.getElementById('code').value = src; }, WORD_ST); await settle();
  await step();
  s = await st();
  ok('E11H3B-42 DI_Word AT %IW8:SM 1221 十六顆燈都可點;只在點位表的 I_Spare 與程式沒有 AT 的 X_NoAt → 虛線外框(沒有模擬值)',
    s.sw.filter(x => x.startsWith('2:DI.')).length === 16 && JSON.stringify(s.ns) === '["cpu:DI.5","cpu:DI.6"]' && s.leg.includes('虛線'), JSON.stringify({ ns: s.ns, n: s.sw.length }));
  await clickLed('2:DI.0');
  const w1 = await io('DI_Word');
  ok('E11H3B-43 點 %I8.0 的燈 = 切換 DI_Word 的位元 8(S7 big-endian):I/O 面板 DI_Word 待寫入 256', w1.value === '256' && w1.pend, JSON.stringify(w1));
  await step();
  await clickLed('2:DI.8'); await step();
  s = await st();
  ok('E11H3B-44 再點 %I9.0(位元 0)→ DI_Word = 257:兩顆燈亮、Q_Any 亮', s.on.includes('2:DI.0') && s.on.includes('2:DI.8') && !s.on.includes('2:DI.1') && s.on.includes('cpu:DQ.0') &&
    (await io('DI_Word')).text === '' && await pg.evaluate(() => sim.rows[sim.rows.length - 1][sim.meta.findIndex(m => m.name === 'DI_Word') + 2] === 257), JSON.stringify(s.on));
  tip = await tipOf(led('2:DI.0'));
  ok('E11H3B-45 整組讀取的提示:「DI_Word = 257 的位元 8」、點一下切換這個位元', tip.includes('DI_Word = 257 的位元 8') && tip.includes('切換這個位元'), tip);
  tip = await tipOf(led('cpu:DI.5'));
  const tip2 = await tipOf(led('cpu:DI.6'));
  ok('E11H3B-46 虛線外框的提示說明原因:I_Spare「程式沒有宣告這個變數(只在點位表)」、X_NoAt「宣告沒有 AT 位址」', tip.includes('沒有模擬值') && tip.includes('程式沒有宣告這個變數') &&
    tip2.includes('沒有模擬值') && tip2.includes('沒有 AT 位址'), tip + ' // ' + tip2);
  await pg.mouse.move(5, 5);
  await shotEl('#rackcard', '05_word_and_unbound.png');

  // ---- 12. 手機:點按輸入燈切換 ----
  const mctx = await b.newContext({ ...devices['iPhone 13'] });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push('mobile: ' + e)); mp.on('dialog', d => d.accept());
  await mp.goto(URL0); await ready(mp);
  await mp.click('#nav button[data-t=sim]').catch(() => {});
  await mp.evaluate(() => tab('sim'));
  await mp.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");
  await mp.evaluate(() => rackTry());
  await mp.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await mp.evaluate(() => simStep()); await mp.waitForFunction(() => sim.mode === 'pause' && !sim.busy);
  await mp.$eval('#rackcard', e => e.scrollIntoView());
  await mp.$eval('#rkwrap', e => { e.scrollLeft = 120; });
  await clearToasts(mp);
  await mp.tap('#rkstage .rkled[data-ch="cpu:DI.1"]');
  await mp.waitForTimeout(200);
  const mob = await mp.evaluate(() => ({ pend: JSON.stringify(sim.pend), tip: document.getElementById('rktip').hidden ? '' : document.getElementById('rktip').innerText, page: document.documentElement.scrollWidth, vw: innerWidth }));
  ok('E11H3B-48 手機:點按輸入燈 = 切換(待寫入)並顯示提示;頁面不橫向溢出', mob.pend === '{"I_StopOk":true}' && mob.tip.includes('待寫入:TRUE') && mob.page <= mob.vw, JSON.stringify(mob));
  await clearToasts(mp); await mp.screenshot({ path: S + '07_mobile.png' });
  await mctx.close();

  // ---- 13. 沒有機架時模擬照常 ----
  await pg.click('#rkcfgbox button:has-text("清除機架")');
  await pg.evaluate(() => { document.getElementById('code').value = 'PROGRAM P\nVAR_INPUT start : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nq := start;\nEND_PROGRAM\n'; });
  await step(); await pg.click('#io [aria-label="start"]'); await step();
  const nr = await pg.evaluate(() => ({ view: !document.getElementById('rkview').hidden, live: document.getElementById('rklive').textContent }));
  ok('E11H3B-49 沒有機架組態:互動模擬與 I/O 面板開關照常(輸出燈亮),機架狀態列清空', (await io('q')).on && !nr.view && nr.live === '', JSON.stringify({ q: await io('q'), nr }));

  ok('E11H3B-50 沒有 JavaScript 錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} passed`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();
