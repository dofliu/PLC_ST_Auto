// E11 H4 UI 測試:「模擬」頁機架的類比模組換算(S7-1200)。
// 液位槽範例(示範機架:SM 1231 AI4 的 AI.0 = 4–20 mA → 0…100 %、SM 1232 AQ2 的 AQ.0 = 4–20 mA → 0…100 %、CPU 內建 AI0 = 0–10 V 預設量程):
// 讀值晶片第 3 欄(未模擬 = 量程、模擬 = 工程值 / 訊號值)→ 類比輸入模擬列(滑桿 / 數值 → 原始值寫入、與 I/O 面板同步)→
// 啟動後液位 50 % → 閥開度 50 %(12 mA)→ 斷線(-32768:通道燈紅、模組 DIAG 紅、讀值晶片紅框、程式停機警報)→ 恢復 → 上溢 →
// 通道表量程下拉(改量程寫進組態 analog,0–20 mA 沒有「斷線」按鈕)→「測試」頁情境用工程值 / 斷線(由機架組態取得量程)→ 手機。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e11_h4.js [截圖資料夾]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e11_h4') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  pg.on('dialog', d => d.accept());
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const clearToasts = p => p.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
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
  const led = ch => `#rkstage .rkled[data-ch="${ch}"]`;
  const inView = async (sel, p = pg) => { await p.$eval(sel, e => e.scrollIntoView({ block: 'center', inline: 'nearest' })); await p.waitForTimeout(120); };
  const clickLed = async (ch, p = pg) => { await clearToasts(p); await inView(led(ch), p); await p.click(led(ch), { force: true }); };
  const step = async (p = pg) => { await p.click('#sim_step'); await p.waitForFunction(() => !sim.busy); await p.waitForTimeout(60); };
  const tipOf = async (sel, p = pg) => { await inView(sel, p); await p.mouse.move(2, 2); await p.hover(sel, { force: true }); await p.waitForFunction("!document.getElementById('rktip').hidden"); return (await p.innerText('#rktip')).replace(/\n/g, ' | '); };
  const st = (p = pg) => p.evaluate(() => {
    const q = s => [...document.querySelectorAll(s)], id = e => e.dataset.ch || e.dataset.place + ':' + e.dataset.led;
    const box = document.getElementById('rkais');
    return { on: q('#rkstage .rkled.on').map(id).filter(x => !x.endsWith(':DIAG')).sort(), red: q('#rkstage .rkled.alt').map(id).filter(x => !x.endsWith(':RUN')).sort(),
      av: q('#rkstage .rkav').map(e => e.dataset.ch + '=' + e.querySelector('i').textContent + '|' + (e.querySelector('u') || {}).textContent + (e.classList.contains('flt') ? '!' : '') + (e.classList.contains('pend') ? '*' : '')),
      ais: box.hidden ? null : q('#rkais .rkai').map(r => ({ ch: r.dataset.ch, name: r.dataset.name, out: r.querySelector('output').textContent, flt: r.querySelector('output').classList.contains('flt'),
        num: r.querySelector('input[type=number]').value, rng: [r.querySelector('input[type=range]').min, r.querySelector('input[type=range]').max].map(Number),
        sp: [...r.querySelectorAll('button[data-sp]')].map(x => x.textContent) })),
      leg: document.getElementById('rklegend').innerText, spend: JSON.stringify(sim.pend), mode: sim.mode };
  });
  const io = (name, p = pg) => p.evaluate(n => { const e = document.querySelector(`#io [aria-label="${n}"]`); if (!e) return null;
    return { on: e.classList.contains('on'), pend: e.classList.contains('pend'), value: e.value, text: e.textContent }; }, name);
  const last = (name, p = pg) => p.evaluate(n => sim.rows[sim.rows.length - 1][sim.meta.findIndex(m => m.name === n) + 2], name);
  const aiRow = ch => `#rkais .rkai[data-ch="${ch}"]`;

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));
  await T('sim');
  await pg.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");

  // ---- 1. 液位槽範例:讀值晶片第 3 欄 = 量程,通道表量程欄 ----
  await pg.click('#rkempty button:has-text("試用:液位槽範例")');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await pg.waitForFunction("[...document.querySelectorAll('#rkstage img')].every(i=>i.complete&&i.naturalWidth>0)");
  let s = await st();
  ok('E11H4-01 未模擬:讀值晶片第 3 欄顯示量程(CPU 內建 AI0 0-10V 預設、AI_Level / AQ_ValvePos 4-20mA)、沒有類比輸入模擬列', JSON.stringify(s.av) ===
    JSON.stringify(['cpu:AI.0=AI_Temp|0-10V', '4:AI.0=AI_Level|4-20mA', '5:AQ.0=AQ_ValvePos|4-20mA']) && s.ais === null, JSON.stringify(s.av));
  const geo = await pg.evaluate(() => ({ stage: parseFloat(document.getElementById('rkstage').style.height), caps: [...document.querySelectorAll('#rkstage .rkcap')].map(e => e.offsetTop + e.offsetHeight),
    chips: [...document.querySelectorAll('#rkstage .rkav')].map(e => { const c = e.closest('.rkcap'); return e.offsetLeft + e.offsetWidth <= c.offsetWidth + 1; }) }));
  ok('E11H4-02 讀值晶片加寬後仍在模組說明區內、機架舞台高度包含讀值晶片', geo.caps.every(y => y <= geo.stage) && geo.chips.every(Boolean), JSON.stringify(geo));
  let tip = await tipOf('#rkstage .rkav[data-ch="4:AI.0"]');
  ok('E11H4-03 讀值提示列出量程與工程值、組態備註(液位傳送器)', tip.includes('量程 4-20mA(0…27648 = 4…20 mA) → 0…100 %') && tip.includes('液位傳送器'), tip);
  tip = await tipOf('#rkstage .rkav[data-ch="cpu:AI.0"]');
  ok('E11H4-04 沒寫在組態的通道標「型錄預設量程,待實機」', tip.includes('量程 0-10V(0…27648 = 0…10 V)') && tip.includes('型錄預設量程'), tip);
  await pg.click('#rkchbox summary');
  await pg.waitForFunction(() => document.querySelector('#rkch select[data-rg="4:AI.0"]'));
  const tb = await pg.evaluate(() => Object.fromEntries([...document.querySelectorAll('#rkch tr.ch')].map(r => { const sel = r.querySelector('select[data-rg]');
    return [r.dataset.ch, sel ? sel.value + '|' + [...sel.options].length + '|' + [...r.querySelectorAll('td.rg small')].map(x => x.textContent.trim()).join(' ') : r.querySelector('td.rg').innerText.trim()]; })));
  ok('E11H4-05 通道表「量程」欄:AI_Level 下拉 4-20mA(SM 1231 AI4 可選 5 種)、顯示工程值範圍 → 0…100 %', tb['4:AI.0'].startsWith('4-20mA|5|') && tb['4:AI.0'].includes('→ 0…100 %') &&
    !tb['4:AI.0'].includes('(預設)'), JSON.stringify(tb));
  ok('E11H4-05b CPU 內建 AI0 量程下拉只有 0-10V 且標「(預設)」、AQ_ValvePos 4-20mA → 0…100 %、數位通道空白', tb['cpu:AI.0'].startsWith('0-10V|1|') && tb['cpu:AI.0'].includes('(預設)') &&
    tb['5:AQ.0'].startsWith('4-20mA|3|') && tb['5:AQ.0'].includes('→ 0…100 %') && tb['cpu:DI.0'] === '', JSON.stringify(tb));
  await pg.click('#rkchbox summary');

  // ---- 2. 單步:讀值晶片顯示工程值 / 訊號值;類比輸入模擬列 ----
  await step();
  s = await st();
  ok('E11H4-06 單步 = 開始互動模擬(暫停)', s.mode === 'pause', s.mode);
  ok('E11H4-07 模擬中:讀值晶片第 3 欄改顯示工程值(AI_Level 0 → 0.00 %、AQ 0.00 %)或訊號值(AI_Temp 0.00 V)', JSON.stringify(s.av) ===
    JSON.stringify(['cpu:AI.0=0|0.00 V', '4:AI.0=0|0.00 %', '5:AQ.0=0|0.00 %']), JSON.stringify(s.av));
  ok('E11H4-08 類比輸入模擬列:程式綁定的 2 個類比輸入(AI_Temp 訊號值 0…11.76 V、AI_Level 工程值 -17.6…117.6 %),4–20 mA 有「斷線」、0–10 V 沒有斷線 / 下溢',
    s.ais && s.ais.length === 2 && s.ais[0].name === 'AI_Temp' && s.ais[1].name === 'AI_Level' && JSON.stringify(s.ais[1].sp) === '["斷線","上溢"]' &&
    JSON.stringify(s.ais[0].sp) === '["上溢"]' && Math.abs(s.ais[1].rng[0] + 17.59) < 0.01 && Math.abs(s.ais[1].rng[1] - 117.59) < 0.01 && Math.abs(s.ais[0].rng[1] - 11.759) < 0.01 &&
    s.ais[1].out === 'AI_Level = 0 → 4.00 mA · 0.00 %' && s.ais[1].num === '0', JSON.stringify(s.ais));
  // 啟動:停止鈕常閉、急停正常、低液位、按一下啟動再放開
  for (const ch of ['cpu:DI.1', 'cpu:DI.2', '2:DI.1', 'cpu:DI.0']) await clickLed(ch);
  await step(); await clickLed('cpu:DI.0'); await step();
  ok('E11H4-09 啟動 → 泵浦運轉(液位 0 % < 20 %,出料閥不開)', (await io('Q_Pump')).on && !(await io('Q_Valve')).on);

  // ---- 3. 輸入工程值 50 % → 原始值 13824;閥開度 50 %(12 mA)----
  await pg.fill(aiRow('4:AI.0') + ' input[type=number]', '50'); await pg.dispatchEvent(aiRow('4:AI.0') + ' input[type=number]', 'change');
  s = await st();
  ok('E11H4-10 輸入工程值 50(%)→ 待寫入原始值 13824,與 I/O 面板同步(數值欄 13824 + 待寫入框)、讀值晶片 13824* / 50.00 %', s.spend === '{"AI_Level":13824}' &&
    (await io('AI_Level')).value === '13824' && (await io('AI_Level')).pend && s.av.includes('4:AI.0=13824|50.00 %*') && s.ais[1].out.includes('(待寫入)'), JSON.stringify({ sp: s.spend, av: s.av }));
  await step();
  s = await st();
  ok('E11H4-11 單步:液位 50 % → 出料閥開、閥開度 AQ_ValvePos = 13824 → 晶片 50.00 %', (await io('Q_Valve')).on && await last('AQ_ValvePos') === 13824 &&
    s.av.includes('5:AQ.0=13824|50.00 %'), JSON.stringify(s.av));
  tip = await tipOf('#rkstage .rkav[data-ch="5:AQ.0"]');
  ok('E11H4-12 類比輸出提示:原始值 13824 → 12.00 mA · 50.00 %', tip.includes('原始值 13824 → 12.00 mA · 50.00 %') && tip.includes('模擬值:13824'), tip);
  // 滑桿:拖到 75 % 附近 → 寫入對應原始值
  await pg.$eval(aiRow('4:AI.0') + ' input[type=range]', e => { e.value = '75'; e.dispatchEvent(new Event('input', { bubbles: true })); });
  s = await st();
  ok('E11H4-13 拖曳滑桿到 75 % → 待寫入 20736(16 mA)、數值欄同步 75', s.spend === '{"AI_Level":20736}' && s.ais[1].num === '75', JSON.stringify({ sp: s.spend, n: s.ais[1].num }));
  await step();
  await pg.click('#rkchbox summary');
  await pg.waitForFunction(() => document.querySelector('#rkch tr.ch[data-ch="4:AI.0"] td.lv').innerText.trim() !== '—');
  const tv = await pg.evaluate(() => Object.fromEntries([...document.querySelectorAll('#rkch tr.ch')].map(r => [r.dataset.ch, r.querySelector('td.lv').innerText.trim()])));
  ok('E11H4-14 通道表「模擬值」:類比原始值後面附訊號值 · 工程值', tv['4:AI.0'] === '20736 16.00 mA · 75.00 %' && tv['5:AQ.0'] === '20736 16.00 mA · 75.00 %' && tv['cpu:AI.0'] === '0 0.00 V', JSON.stringify(tv));
  await pg.click('#rkchbox summary');
  await pg.mouse.move(5, 5);
  await shotClip(['#rackcard'], '01_analog_live.png');

  // ---- 4. 斷線:通道燈紅、DIAG 紅、晶片紅框、程式停機警報 ----
  await pg.click(aiRow('4:AI.0') + ' button[data-sp="wb"]');
  s = await st();
  ok('E11H4-15 按「斷線」→ 待寫入 -32768(4–20 mA 低於 1.185 mA)', s.spend === '{"AI_Level":-32768}' && s.av.includes('4:AI.0=-32768|斷線!*'), JSON.stringify(s.av));
  await step();
  s = await st();
  ok('E11H4-16 單步:AI.0 通道燈變紅、插槽 4 DIAG 紅、讀值晶片紅框「斷線」,圖例說明類比故障', JSON.stringify(s.red) === JSON.stringify(['4:AI.0', '4:DIAG']) &&
    !s.on.includes('4:AI.0') && s.av.includes('4:AI.0=-32768|斷線!') && s.leg.includes('斷線 / 上溢 / 下溢'), JSON.stringify({ red: s.red, av: s.av, leg: s.leg }));
  ok('E11H4-17 類比輸入模擬列紅字「斷線 / 下溢(< 1.185 mA)」', s.ais[1].flt && s.ais[1].out === 'AI_Level = -32768 → 斷線 / 下溢(< 1.185 mA)', s.ais[1].out);
  ok('E11H4-18 液位槽程式:傳送器故障 → 同一個掃描週期停機(泵浦、出料閥熄)、警報燈亮、閥開度 0', !(await io('Q_Pump')).on && !(await io('Q_Valve')).on &&
    (await io('Q_AlarmLamp')).on && await last('AQ_ValvePos') === 0 && s.on.includes('3:DQ.0'), JSON.stringify(s.on));
  tip = await tipOf(led('4:AI.0'));
  ok('E11H4-19 紅燈提示:原始值 -32768 → 斷線 / 下溢', tip.includes('原始值 -32768 → 斷線 / 下溢'), tip);
  tip = await tipOf('#rkstage .rkled[data-place="4"][data-led="DIAG"]');
  ok('E11H4-19b DIAG 提示仍是組態狀態(類比故障看通道燈)', tip.includes('DIAG'), tip);
  await pg.mouse.move(5, 5);
  await shotClip(['#rackcard'], '02_wire_break.png');

  // ---- 5. 恢復 → 燈號回綠;上溢 ----
  await pg.fill(aiRow('4:AI.0') + ' input[type=number]', '50'); await pg.dispatchEvent(aiRow('4:AI.0') + ' input[type=number]', 'change');
  await step();
  s = await st();
  ok('E11H4-20 恢復 50 %:通道燈回綠、DIAG 回綠、晶片不再紅框(警報燈栓鎖,需按啟動確認)', !s.red.length && s.on.includes('4:AI.0') && s.av.includes('4:AI.0=13824|50.00 %') &&
    (await io('Q_AlarmLamp')).on, JSON.stringify({ red: s.red, av: s.av }));
  await pg.click(aiRow('4:AI.0') + ' button[data-sp="of"]'); await step();
  s = await st();
  ok('E11H4-21 按「上溢」→ 32767:通道燈紅、晶片「上溢」、模擬列「上溢(> 22.81 mA)」', s.red.includes('4:AI.0') && s.av.includes('4:AI.0=32767|上溢!') &&
    s.ais[1].out === 'AI_Level = 32767 → 上溢(> 22.81 mA)', JSON.stringify({ av: s.av, out: s.ais[1].out }));
  await pg.fill(aiRow('4:AI.0') + ' input[type=number]', '-5'); await pg.dispatchEvent(aiRow('4:AI.0') + ' input[type=number]', 'change'); await step();
  s = await st();
  ok('E11H4-22 -5 %(3.2 mA)是下衝、仍在量測範圍:不是故障(綠燈),顯示「下衝」', !s.red.length && await last('AI_Level') === -1382 && s.ais[1].out === 'AI_Level = -1382 → 3.20 mA · -5.00 %(下衝)', s.ais[1].out);

  // ---- 6. 通道表改量程 → 寫進組態 analog;0–20 mA 沒有斷線按鈕 ----
  await pg.click('#rkchbox summary');
  await pg.check('#rkchall');  // 列出全部通道(AI.1 未綁定)
  await pg.waitForFunction(() => document.querySelector('#rkch select[data-rg="4:AI.1"]'));
  await pg.selectOption('#rkch select[data-rg="4:AI.0"]', '0-20mA');
  await pg.waitForFunction(() => { const r = document.querySelector('#rkais .rkai[data-ch="4:AI.0"]'); return r && r.querySelector('small').textContent.includes('0-20mA'); });
  s = await st();
  const cfg = await pg.evaluate(() => JSON.parse(document.getElementById('rkjson').value).slots['4'].analog['AI.0']);
  ok('E11H4-23 通道表把 AI.0 改成 0-20mA:寫進組態 analog(保留 scale / 備註)、組態 JSON 同步、模擬列沒有「斷線」按鈕', cfg.range === '0-20mA' && JSON.stringify(cfg.scale) === '[0,100]' &&
    cfg.note === '液位傳送器' && JSON.stringify(s.ais[1].sp) === '["上溢","下溢"]', JSON.stringify({ cfg, sp: s.ais[1].sp }));
  const iss = await pg.innerText('#rkiss');
  ok('E11H4-24 同一組 AI.0 0-20mA / AI.1 4-20mA 都是電流 → 沒有警告', !iss.includes('同一組'), iss);
  await pg.waitForFunction(() => document.querySelector('#rkch select[data-rg="4:AI.1"]'));
  await pg.selectOption('#rkch select[data-rg="4:AI.1"]', '±10V');
  await pg.waitForFunction(() => document.getElementById('rkiss').innerText.includes('同一組'));
  ok('E11H4-25 AI.1 改成 ±10V(電壓)→ 組態警告「同一組(電壓 / 電流每 2 通道一組選擇)」', (await pg.innerText('#rkiss')).includes('AI.0 0-20mA、AI.1 ±10V 同一組'));
  await pg.evaluate(() => { const r = document.querySelector('#rkch tr.mod:nth-last-of-type(1)') && [...document.querySelectorAll('#rkch tr.mod')].find(x => x.textContent.includes('SM 1231'));
    if (r) { const w = r.closest('.scnwrap'); w.scrollTop = r.offsetTop - 40; } });  // 通道表捲到 SM 1231 AI4(量程下拉)
  await shotClip(['#rkiss', '#rkchbox'], '03_channel_ranges.png');
  await pg.waitForFunction(() => document.querySelector('#rkch select[data-rg="4:AI.1"]'));
  await pg.selectOption('#rkch select[data-rg="4:AI.1"]', '4-20mA');
  await pg.waitForFunction(() => !document.getElementById('rkiss').innerText.includes('同一組'));
  await pg.waitForFunction(() => document.querySelector('#rkch select[data-rg="4:AI.0"]'));
  await pg.selectOption('#rkch select[data-rg="4:AI.0"]', '4-20mA');
  await pg.waitForFunction(() => { const r = document.querySelector('#rkais .rkai[data-ch="4:AI.0"]'); return r && r.querySelector('small').textContent.includes('4-20mA'); });
  await pg.uncheck('#rkchall'); await pg.click('#rkchbox summary');

  // ---- 7. 「測試」頁:情境以工程值 / 斷線寫入(由機架組態取得量程)----
  const scn = JSON.parse(fs.readFileSync(path.join(ROOT, 'examples', 'rack', 'tank_s7_1200.scenario.json'), 'utf8'));
  delete scn.analog; delete scn._comment;
  await T('test');
  await pg.evaluate(t => { document.getElementById('scn').value = t; scnFromJson(); }, JSON.stringify(scn, null, 1));
  const cell = await pg.evaluate(() => scn.rows[3].set);
  ok('E11H4-26 情境表格顯示類比寫法:AI_Level={"eng":50}', cell.includes('AI_Level={"eng":50}'), cell);
  await pg.evaluate(() => tst());
  await pg.waitForFunction(() => document.getElementById('tstout').textContent.length > 0);
  let out = await pg.innerText('#tstout');
  ok('E11H4-27 執行情境(情境沒寫 analog,量程由機架組態取得):液位工程值、16 mA、上溢、斷線 12 步全部 PASS', out.startsWith('PASS · 12/12 步驟'), out);
  await pg.evaluate(() => { const j = JSON.parse(document.getElementById('scn').value); j.steps[3].expect.AQ_ValvePos = { eng: 40 }; document.getElementById('scn').value = JSON.stringify(j); scnFromJson(); });
  await pg.evaluate(() => tst());
  await pg.waitForFunction(() => document.getElementById('tstout').textContent.startsWith('FAIL'));
  out = await pg.innerText('#tstout');
  ok('E11H4-28 期望閥開度 40 % → FAIL,實際值顯示原始值與工程值「13824(12 mA · 50 %)」', out.includes('expected {"eng":40} got "13824(12 mA · 50 %)"'), out);
  await shotClip(['#tstout'], '04_test_fail_text.png').catch(() => {});
  // 表格模式改值後仍保留物件寫法
  await pg.evaluate(() => { scn.mode = 'table'; scnRender(); scn.rows[3].set = 'AI_Level={"eng": 50}; I_LevelLow=FALSE'; scnToJson(); });
  const sj = await pg.evaluate(() => JSON.parse(document.getElementById('scn').value).steps[3].set);
  ok('E11H4-29 情境表格輸入 {"eng": 50} 解析成物件(JSON 同步)', JSON.stringify(sj) === '{"AI_Level":{"eng":50},"I_LevelLow":false}', JSON.stringify(sj));
  await pg.evaluate(() => rackClear());
  await pg.evaluate(() => tst());
  await pg.waitForFunction(() => /錯誤|has no analog range/.test(document.getElementById('tstout').textContent));
  out = await pg.innerText('#tstout');
  ok('E11H4-30 清除機架後同一情境:明確說明 AI_Level 沒有量程(請在情境 analog 指定或用機架組態)', out.includes('has no analog range') && out.includes('"analog"'), out);

  // ---- 8. 手機:類比輸入模擬列不橫向溢出 ----
  const mctx = await b.newContext({ ...devices['iPhone 13'] });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push('mobile: ' + e)); mp.on('dialog', d => d.accept());
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(() => tab('sim'));
  await mp.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");
  await mp.evaluate(() => rackTry());
  await mp.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await mp.evaluate(() => simStep()); await mp.waitForFunction(() => sim.mode === 'pause' && !sim.busy);
  await mp.waitForFunction(() => !document.getElementById('rkais').hidden);
  await mp.tap('#rkais .rkai[data-ch="4:AI.0"] button[data-sp="wb"]');
  await mp.waitForFunction(() => !sim.busy); await mp.evaluate(() => simStep()); await mp.waitForFunction(() => !sim.busy);
  await mp.$eval('#rkais', e => e.scrollIntoView());
  const mob = await mp.evaluate(() => ({ page: document.documentElement.scrollWidth, vw: innerWidth, box: document.getElementById('rkais').scrollWidth <= document.getElementById('rkais').clientWidth + 1,
    out: document.querySelector('#rkais .rkai[data-ch="4:AI.0"] output').textContent }));
  ok('E11H4-31 手機:類比輸入模擬列換行排列、頁面不橫向溢出;點「斷線」→ 單步後顯示斷線', mob.page <= mob.vw && mob.box && mob.out.includes('斷線'), JSON.stringify(mob));
  await clearToasts(mp); await mp.screenshot({ path: S + '05_mobile.png' });
  await mctx.close();

  ok('E11H4-32 沒有 JavaScript 錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} passed`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();
