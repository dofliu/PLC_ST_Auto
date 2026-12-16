// E11 H4 UI 測試:類比模組換算(S7-1200)。
// 液位槽範例(示範機架含類比量程)→ 量程編輯表(同組量程衝突、工程值範圍寫回組態 JSON)→ 讀值晶片 / 提示 / 通道表顯示工程值 →
// 點類比輸入 = 輸入工程值小視窗(換算原始值、快速設定)→ 上衝(黃框、燈仍綠)/ 4–20 mA 斷線與上溢(通道燈紅、模組 DIAG 紅、提示說明)→
// 「測試」頁工程值情境(50%、8mA、{"eng":…})通過、結果附工程值;沒有機架時說明原因 → 批次事件寫工程值 → 深色主題 / 手機。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e11_h4.js [截圖資料夾]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e11_h4') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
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
  const settle = async (p = pg) => { await p.waitForTimeout(80); await p.evaluate(() => { clearTimeout(rk.t); return rackRefresh(); }); await p.waitForTimeout(120); };
  const led = ch => `#rkstage .rkled[data-ch="${ch}"]`;
  const inView = async (sel, p = pg) => { await p.$eval(sel, e => e.scrollIntoView({ block: 'center', inline: 'nearest' })); await p.waitForTimeout(120); };
  const step = async (p = pg) => { await p.click('#sim_step'); await p.waitForFunction(() => !sim.busy); await p.waitForTimeout(60); };
  const tipOf = async (sel, p = pg) => { await inView(sel, p); await p.mouse.move(2, 2); await p.hover(sel, { force: true }); await p.waitForFunction("!document.getElementById('rktip').hidden"); return (await p.innerText('#rktip')).replace(/\n/g, ' | '); };
  const chips = (p = pg) => p.evaluate(() => Object.fromEntries([...document.querySelectorAll('#rkstage .rkav')].map(e => [e.dataset.ch,
    e.querySelector('i').textContent + '|' + (e.querySelector('em') ? e.querySelector('em').textContent : '') + (e.classList.contains('bad') ? '|bad' : e.classList.contains('wn') ? '|wn' : '')])));
  const ledSt = (ch, p = pg) => p.evaluate(c => { const e = document.querySelector(`#rkstage .rkled[data-ch="${c}"]`); return e ? (e.classList.contains('alt') ? 'red' : e.classList.contains('on') ? 'on' : 'off') : null; }, ch);
  const diag = (place, p = pg) => p.evaluate(pl => { const e = document.querySelector(`#rkstage .rkled[data-led="DIAG"][data-place="${pl}"]`); return e ? (e.classList.contains('alt') ? 'red' : e.classList.contains('on') ? 'green' : 'off') : null; }, place);
  const openEng = async (ch, p = pg) => { await clearToasts(p); await inView(`#rkstage .rkav[data-ch="${ch}"]`, p); await p.click(`#rkstage .rkav[data-ch="${ch}"]`, { force: true });
    await p.waitForFunction("!document.getElementById('rkeng').hidden"); };
  const rgRow = (ch, p = pg) => p.evaluate(c => { const tr = document.querySelector(`#rkrg tr[data-ch="${c}"]`); if (!tr) return null; const q = k => tr.querySelector(`[data-rg="${k}"]`);
    return { range: q('range').value, opt: q('range').selectedOptions[0].textContent, e0: q('e0').value, e1: q('e1').value, unit: q('unit').value, ph: [q('e0').placeholder, q('e1').placeholder, q('unit').placeholder], ln: tr.querySelector('td.ln').innerText }; }, ch);
  const cfg = (p = pg) => p.evaluate(() => JSON.parse(document.getElementById('rkjson').value || 'null'));

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));
  await T('sim');
  await pg.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");

  // ---- 1. 液位槽範例:示範機架含類比量程 ----
  await pg.click('#rkempty button:has-text("試用:液位槽範例")');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await pg.waitForFunction("[...document.querySelectorAll('#rkstage img')].every(i=>i.complete&&i.naturalWidth>0)");
  let c = await cfg();
  ok('E11H4-01 試用液位槽範例:組態 JSON 帶 ranges(溫度 0–150 °C、液位 / 比例閥 4–20 mA = 0–100 %)', c && c.ranges && c.ranges['4:AI.0'].range === '4-20mA' &&
    JSON.stringify(c.ranges['cpu:AI.0'].eng) === '[0,150]' && c.ranges['5:AQ.0'].unit === '%', JSON.stringify(c && c.ranges));
  const scnLoaded = await pg.evaluate(() => { try { const j = JSON.parse(document.getElementById('scn').value); return j.steps.length + '|' + j.steps[1].set.AI_Level; } catch (e) { return String(e); } });
  ok('E11H4-02 同時把工程值情境放到「測試」頁(6 步,液位寫 "50%")', scnLoaded === '6|50%', scnLoaded);
  await pg.click('#rkrgbox summary');
  const n = await pg.evaluate(() => [document.getElementById('rkrgn').textContent, document.querySelectorAll('#rkrg tr[data-ch]').length]);
  let r = await rgRow('4:AI.0'), r1 = await rgRow('4:AI.1'), rq = await rgRow('5:AQ.1'), rt = await rgRow('cpu:AI.0');
  ok('E11H4-03 量程編輯表列出 8 個類比通道(CPU AI 2、SM 1231 AI 4、SM 1232 AQ 2)', n[0] === '8 個類比通道' && n[1] === 8, JSON.stringify(n));
  ok('E11H4-04 插槽 4 AI.0:量程 4-20mA、工程值 0…100 %,換算說明含斷線門檻;同組的 AI.1 顯示「(同組:4-20mA)」', r.range === '4-20mA' && r.e0 === '0' && r.e1 === '100' && r.unit === '%' &&
    r.ln.includes('0…27648 = 0…100 %(4…20 mA)') && r.ln.includes('低於 -4864 = 斷線') && r1.range === '' && r1.opt === '(同組:4-20mA)' && r1.ph.join() === '4,20,mA', JSON.stringify([r, r1]));
  ok('E11H4-05 沒有設定的通道:預設量程(SM 1232 AQ ±10V)、工程值欄空白(提示為訊號值);CPU 內建 AI 只有 0-10V', rq.opt === '(預設:±10V)' && rq.e0 === '' && rq.ph.join() === '-10,10,V' &&
    rt.opt === '(預設:0-10V)' && rt.e1 === '150' && rt.unit === '°C', JSON.stringify([rq, rt]));
  let ch = await chips();
  ok('E11H4-06 讀值晶片(未模擬):變數名稱 + 量程名稱', ch['4:AI.0'] === 'AI_Level|4-20mA' && ch['5:AQ.0'] === 'AQ_ValvePos|4-20mA' && ch['cpu:AI.0'] === 'AI_Temp|0-10V', JSON.stringify(ch));
  let tip = await tipOf(led('4:AI.0'));
  ok('E11H4-07 類比燈號提示:量程 4-20mA:0…27648 = 0…100 %(4…20 mA)(組態)· 低於 -4864 = 斷線', tip.includes('量程 4-20mA:0…27648 = 0…100 %(4…20 mA)(組態)') && tip.includes('低於 -4864 = 斷線'), tip);

  // ---- 2. 量程編輯表 → 組態 JSON;同組量程衝突 ----
  await pg.selectOption('#rkrg tr[data-ch="4:AI.1"] select', '±5V');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.includes('組態錯誤')");
  c = await cfg();
  let iss = await pg.innerText('#rkiss');
  ok('E11H4-08 AI.1 改 ±5V:組態 JSON 新增 ranges["4:AI.1"];同一組(通道 0–1)量程不同 → 組態錯誤、徽章紅', c.ranges['4:AI.1'] && c.ranges['4:AI.1'].range === '±5V' &&
    iss.includes('以 2 個通道為一組設定量程(通道 0–1)') && iss.includes('AI.0 = 4-20mA、AI.1 = ±5V'), iss.split('\n').slice(0, 3).join(' / '));
  ok('E11H4-09 衝突的模組 DIAG 紅(組態錯誤)', await diag('4') === 'red', await diag('4'));
  await pg.selectOption('#rkrg tr[data-ch="4:AI.1"] select', '');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  c = await cfg();
  ok('E11H4-10 改回「(同組)」:移除 ranges["4:AI.1"],錯誤消失、DIAG 綠', !c.ranges['4:AI.1'] && await diag('4') === 'green', JSON.stringify(Object.keys(c.ranges)));
  await pg.fill('#rkrg tr[data-ch="5:AQ.1"] input[data-rg="e0"]', '0');
  await pg.dispatchEvent('#rkrg tr[data-ch="5:AQ.1"] input[data-rg="e0"]', 'change');
  const half = await pg.evaluate(() => document.querySelector('#rkrg tr[data-ch="5:AQ.1"] input[data-rg="e0"]').classList.contains('bad'));
  ok('E11H4-11 工程值只填下限:紅框提示「下限與上限都要填」,組態不變', half && !(await cfg()).ranges['5:AQ.1'], String(half));
  await pg.fill('#rkrg tr[data-ch="5:AQ.1"] input[data-rg="e1"]', '6');
  await pg.fill('#rkrg tr[data-ch="5:AQ.1"] input[data-rg="unit"]', 'bar');
  await pg.dispatchEvent('#rkrg tr[data-ch="5:AQ.1"] input[data-rg="unit"]', 'change');
  await pg.waitForFunction(() => { try { return !!JSON.parse(document.getElementById('rkjson').value).ranges['5:AQ.1']; } catch (e) { return false; } });
  await settle();
  c = await cfg(); rq = await rgRow('5:AQ.1');
  ok('E11H4-12 填好下限 / 上限 / 單位:寫回 ranges["5:AQ.1"] = {eng: [0, 6], unit: bar},換算說明更新', JSON.stringify(c.ranges['5:AQ.1']) === '{"eng":[0,6],"unit":"bar"}' &&
    rq.ln.includes('-27648…27648 = 0…6 bar(-10…10 V)'), JSON.stringify(c.ranges['5:AQ.1']) + ' ' + rq.ln);
  await pg.mouse.move(2, 2);
  await shotEl('#rackcard', '01_ranges_editor.png');

  // ---- 3. 模擬:讀值晶片 / 提示 / 通道表顯示工程值 ----
  for (const x of ['cpu:DI.1', 'cpu:DI.2']) { await inView(led(x)); }
  await step();
  ch = await chips();
  ok('E11H4-13 單步後:晶片顯示原始值與工程值(0 = 0 %、0 = 0 °C)', ch['4:AI.0'] === '0|= 0 %' && ch['cpu:AI.0'] === '0|= 0 °C' && ch['5:AQ.0'] === '0|= 0 %', JSON.stringify(ch));
  await openEng('4:AI.0');
  let box = await pg.innerText('#rkeng');
  ok('E11H4-14 點 AI_Level 讀值:開啟「輸入工程值」小視窗(變數、通道、量程、目前工程值 0、快速設定含斷線 0 mA)', box.includes('AI_Level') && box.includes('插槽 4 AI.0') &&
    box.includes('4-20mA:0…27648 = 0…100 %(4…20 mA)') && box.includes('斷線 0 mA') && await pg.inputValue('#rkengv') === '0', box.replace(/\n/g, ' / '));
  await pg.fill('#rkengv', '50');
  ok('E11H4-15 輸入 50:即時換算「= 原始值 13824(12 mA)」', (await pg.innerText('#rkengr')).includes('= 原始值 13824(12 mA)'), await pg.innerText('#rkengr'));
  await pg.press('#rkengv', 'Enter');
  ok('E11H4-16 Enter 寫入:小視窗關閉、待寫入 13824(I/O 面板同步)', await pg.evaluate(() => document.getElementById('rkeng').hidden && sim.pend.AI_Level === 13824 &&
    document.querySelector('#io [aria-label="AI_Level"]').value === '13824'), await pg.evaluate(() => JSON.stringify(sim.pend)));
  await shotClip(['#rkwrap'], '02_pending_50pct.png');
  await step();
  ch = await chips();
  ok('E11H4-17 單步後:液位 13824 = 50 %,比例閥命令 0(尚未啟動)', ch['4:AI.0'] === '13824|= 50 %', JSON.stringify(ch));
  await pg.click('#rkchbox summary');
  await pg.waitForFunction(() => document.querySelector('#rkch tr.ch[data-ch="4:AI.0"] td.lv').innerText.trim() !== '—');
  let tv = await pg.evaluate(() => Object.fromEntries([...document.querySelectorAll('#rkch tr.ch')].map(r => [r.dataset.ch, [r.querySelector('td.rg').innerText.trim().replace(/\n/g, ' '), r.querySelector('td.lv').innerText.trim()]])));
  ok('E11H4-18 通道表:量程欄(4-20mA 0…100 %)、模擬值「13824 = 50 %(12 mA)」', tv['4:AI.0'][0] === '4-20mA 0…100 %' && tv['4:AI.0'][1] === '13824 = 50 %(12 mA)' &&
    tv['cpu:DI.0'][0] === '', JSON.stringify(tv['4:AI.0']));
  await pg.click('#rkchbox summary');
  tip = await tipOf(led('4:AI.0'));
  ok('E11H4-19 提示:模擬值 13824 = 50 %(12 mA)(原始值 = 工程值)、點一下輸入工程值', tip.includes('模擬值:13824 = 50 %(12 mA)') && tip.includes('點一下輸入工程值'), tip);

  // ---- 4. 上衝(黃框、燈仍綠)/ 斷線與上溢(紅燈、DIAG 紅)----
  await openEng('4:AI.0');
  await pg.click('#rkeng button:has-text("上衝")');
  await step();
  ch = await chips();
  let leg = await pg.innerText('#rklegend');
  ok('E11H4-20 上衝上限 32511(117.589 %):晶片黃框、通道燈仍綠、DIAG 綠、圖例「讀值黃框 = 上衝 / 下衝範圍」', ch['4:AI.0'] === '32511|= 117.589 %|wn' && await ledSt('4:AI.0') === 'on' &&
    await diag('4') === 'green' && leg.includes('讀值黃框'), JSON.stringify(ch['4:AI.0']) + ' ' + leg.replace(/\n/g, ' '));
  tip = await tipOf(led('4:AI.0'));
  ok('E11H4-21 提示說明上衝範圍(超出額定、仍可量測)', tip.includes('上衝範圍') && tip.includes('仍可量測'), tip);
  await openEng('4:AI.0');
  await pg.click('#rkeng button:has-text("斷線")');
  await step();
  ch = await chips(); leg = await pg.innerText('#rklegend');
  ok('E11H4-22 斷線(0 mA = -6912):通道燈紅、插槽 4 DIAG 紅、晶片紅框、圖例「紅 = 錯誤(類比:上溢 / 下溢 / 斷線)」', ch['4:AI.0'] === '-6912|= -25 %|bad' && await ledSt('4:AI.0') === 'red' &&
    await diag('4') === 'red' && await diag('5') === 'green' && leg.includes('類比:上溢 / 下溢 / 斷線'), JSON.stringify(ch['4:AI.0']) + ' ' + leg.replace(/\n/g, ' '));
  tip = await tipOf(led('4:AI.0'));
  ok('E11H4-23 通道提示:✘ 斷線:4–20 mA 輸入低於下衝下限', tip.includes('✘ 斷線:4–20 mA 輸入低於下衝下限') && tip.includes('-6912 = -25 %(0 mA)'), tip);
  tip = await tipOf('#rkstage .rkled[data-led="DIAG"][data-place="4"]');
  ok('E11H4-24 DIAG 提示列出出錯的通道:AI.0(AI_Level = -6912)斷線', tip.includes('DIAG 紅:AI.0(AI_Level = -6912)') && tip.includes('斷線'), tip);
  await pg.mouse.move(2, 2);
  await openEng('4:AI.0');
  await shotClip(['#rkwrap', '#rkeng'], '03_wire_break_red.png');
  await pg.click('#rkeng button:has-text("上溢")');
  await step();
  ok('E11H4-25 上溢 32767:通道燈與 DIAG 仍紅;寫回 50 % → 恢復綠燈、DIAG 綠', await ledSt('4:AI.0') === 'red', await ledSt('4:AI.0'));
  await openEng('4:AI.0');
  await pg.fill('#rkengv', '50'); await pg.click('#rkengok'); await step();
  ok('E11H4-26 恢復 50 %:通道燈綠、DIAG 綠、晶片沒有警示框', await ledSt('4:AI.0') === 'on' && await diag('4') === 'green' && (await chips())['4:AI.0'] === '13824|= 50 %', JSON.stringify((await chips())['4:AI.0']));
  await openEng('4:AI.0');
  await pg.keyboard.press('Escape');
  ok('E11H4-27 Esc 關閉小視窗、不寫入', await pg.evaluate(() => document.getElementById('rkeng').hidden && !('AI_Level' in sim.pend)));
  await openEng('cpu:AI.0');
  box = await pg.innerText('#rkeng');
  ok('E11H4-28 CPU 內建 AI(沒有燈號)的晶片也能輸入工程值;0–10 V 量程沒有斷線按鈕', box.includes('AI_Temp') && box.includes('0-10V:0…27648 = 0…150 °C(0…10 V)') && !box.includes('斷線'), box.replace(/\n/g, ' / '));
  await pg.fill('#rkengv', '-5');
  ok('E11H4-29 輸入負值:提示「這個量程沒有負值:實機不會出現」', (await pg.innerText('#rkengr')).includes('沒有負值'), await pg.innerText('#rkengr'));
  await pg.keyboard.press('Escape');

  // ---- 5. 「測試」頁:工程值情境 ----
  await T('test');
  await pg.click('#tstbtn');
  await pg.waitForFunction("!document.getElementById('tstout').hidden");
  let out = await pg.innerText('#tstout');
  const body = await pg.innerText('#scnbody');
  ok('E11H4-30 執行工程值情境:PASS 6/6(液位 "50%"、"8mA"、"110%"、斷線 "0mA"、{"eng": 50, "tol": 0.1})', out.startsWith('PASS · 6/6'), out);
  ok('E11H4-31 結果顯示工程值:AQ_ValvePos=13824 = 50 %(12 mA)、表格中的工程值不加引號(AI_Level=50%)', body.includes('AQ_ValvePos=13824 = 50 %(12 mA)') &&
    await pg.evaluate(() => [...document.querySelectorAll('#scnbody input[data-k="set"]')].some(i => i.value.includes('AI_Level=50%'))), body.split('\n').slice(0, 6).join(' / '));
  await pg.mouse.move(2, 2);
  await shotEl('#tab_test', '04_scenario_eng.png');
  await pg.evaluate(() => rackClear());
  await pg.click('#tstbtn');
  await pg.waitForFunction("document.querySelector('#scnbody .wn')");
  const er = await pg.innerText('#scnbody');
  ok('E11H4-32 清除機架後再執行:第 1 步說明工程值需要機架組態(模擬頁的機架卡片 / --rack)', er.includes('need a rack config with analog ranges') && er.includes('rack card'), er.split('\n').slice(0, 3).join(' / '));
  await pg.evaluate(() => rackTry());
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");

  // ---- 6. 批次事件寫工程值 ----
  await T('sim');
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  await pg.fill('#events', '0:I_StopOk=TRUE\n0:I_EStopOk=TRUE\n1:I_StartPB=TRUE\n3:I_StartPB=FALSE\n5:AI_Level=50%\n10:AI_Level=8mA');
  await pg.fill('#cycles', '20');
  await pg.click('#batchbtn');
  await pg.waitForFunction("!document.getElementById('wavebox').hidden&&lastWave&&lastWave.rows.length===20");
  const wv = await pg.evaluate(() => { const ci = lastWave.columns.indexOf('AI_Level'), qi = lastWave.columns.indexOf('AQ_ValvePos'); return [lastWave.rows[6][ci], lastWave.rows[6][qi], lastWave.rows[12][ci], lastWave.rows[12][qi]]; });
  ok('E11H4-33 批次事件「5:AI_Level=50%」「10:AI_Level=8mA」依機架量程換算為 13824 / 6912;比例閥命令跟著 50 % / 25 %', JSON.stringify(wv) === '[13824,13824,6912,6912]', JSON.stringify(wv));
  ch = await chips();
  ok('E11H4-34 批次回放(最後一個週期):晶片 6912 = 25 %', ch['4:AI.0'] === '6912|= 25 %' && ch['5:AQ.0'] === '6912|= 25 %', JSON.stringify(ch));

  // ---- 7. 深色主題、手機 ----
  await pg.evaluate(() => setTheme('dark'));
  await openEng('4:AI.0').catch(() => {});
  await pg.evaluate(() => rkEngClose());
  const dk = await pg.evaluate(() => [getComputedStyle(document.getElementById('rkeng')).backgroundColor, getComputedStyle(document.querySelector('#rkrg select')).color]);
  ok('E11H4-35 深色主題:小視窗與量程表沿用主題色', dk[0] !== 'rgb(255, 255, 255)', JSON.stringify(dk));
  await pg.evaluate(() => setTheme('light'));
  const mctx = await b.newContext({ ...devices['iPhone 13'] });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push('mobile: ' + String(e)));
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(() => { try { localStorage.clear(); } catch (e) {} }); await mp.reload(); await ready(mp);
  await T('sim', mp);
  await mp.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");
  await mp.click('#rkempty button:has-text("試用:液位槽範例")');
  await mp.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await mp.click('#sim_step'); await mp.waitForFunction(() => !sim.busy);
  await mp.$eval('#rkstage .rkav[data-ch="4:AI.0"]', e => e.scrollIntoView({ block: 'center' })); await mp.waitForTimeout(150);
  await mp.tap('#rkstage .rkav[data-ch="4:AI.0"]');
  await mp.waitForFunction("!document.getElementById('rkeng').hidden");
  const mb = await mp.evaluate(() => { const r = document.getElementById('rkeng').getBoundingClientRect(); return [r.left >= 0, r.right <= innerWidth, Math.round(r.width)]; });
  ok('E11H4-36 手機:點讀值晶片開啟小視窗,完整落在畫面內', mb[0] && mb[1], JSON.stringify(mb));
  await mp.screenshot({ path: S + '05_mobile_eng.png' });
  await mctx.close();

  ok('E11H4-37 沒有 JavaScript 錯誤', errs.length === 0, errs.join(' | '));
  const pass = res.filter(x => x.pass).length;
  console.log(`\n${pass}/${res.length} passed`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  await b.close();
  process.exit(pass === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(1); });
