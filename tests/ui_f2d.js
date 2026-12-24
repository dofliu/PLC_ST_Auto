// F2 UI E2E:版面掃描 —— 各頁籤在 5 種寬度下,文字不互相重疊、輸入欄位不被擠扁、整頁沒有水平捲動。
//   python -m plc_st serve --port 8765 &
//   NODE_PATH=$(npm root -g) node tests/ui_f2d.js <截圖資料夾>
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..') + '/', read = p => fs.readFileSync(ROOT + p, 'utf8');
const URL = process.env.PLC_URL || 'http://127.0.0.1:8765/', OUT = process.argv[2] || 'shots', BM = 'plc_st/benchmark_tasks/02_fwd_rev_interlock/';
const res = [], ok = (n, c, d = '') => { res.push({ pass: !!c }); console.log(`${c ? 'PASS' : 'FAIL'} ${n}${d ? '  [' + d + ']' : ''}`); };

// 頁面內:列出相交的文字框(不同元素)、寬度小於 34 px 的輸入欄、整頁水平捲動
const SCAN = () => {
  const vis = e => { const s = getComputedStyle(e); return s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  const shut = e => { for (let d = e.closest('details:not([open])'); d; d = d.parentElement && d.parentElement.closest('details:not([open])')) { const m = d.querySelector(':scope>summary'); if (!(m && m.contains(e))) return true; } return false; };
  const cut = (a, n) => { const q = n.getBoundingClientRect(); return { l: Math.max(a.l, q.left), t: Math.max(a.t, q.top), r: Math.min(a.r, q.right), b: Math.min(a.b, q.bottom) }; }, some = a => a.r - a.l > 2 && a.b - a.t > 2;
  // 文字框 + 外層的捲動區(由內而外)。overflow:hidden 遮住的部分不算;捲動區內沒捲到的部分要算(捲過去就看得到)
  const item = (r, e, s) => {
    let a = { l: r.left, t: r.top, r: r.right, b: r.bottom }; const sc = [];
    for (let n = e; n && n !== document.documentElement; n = n.parentElement) { const o = getComputedStyle(n), f = o.overflowX + o.overflowY; if (/auto|scroll/.test(f)) sc.push(n); else if (/hidden|clip/.test(f) && !sc.length) a = cut(a, n); if (o.position === 'fixed') break; }
    return some(a) ? { ...a, s, e, sc } : null;
  };
  // 兩個文字框在同一個捲動區內直接比;各自在不同的捲動區時,先切掉超出自己捲動區的部分
  const meet = (a, b) => {
    const c = a.sc.find(n => b.sc.includes(n)); let x = a, y = b;
    for (const n of a.sc) { if (n === c) break; x = cut(x, n); } for (const n of b.sc) { if (n === c) break; y = cut(y, n); }
    return some(x) && some(y) ? [Math.min(x.r, y.r) - Math.max(x.l, y.l), Math.min(x.b, y.b) - Math.max(x.t, y.t)] : [0, 0];
  };
  const float = e => { for (let n = e; n; n = n.parentElement) if (/fixed|sticky/.test(getComputedStyle(n).position)) return true; return false; };
  const T = [], out = [], SKIP = '#edwrap,.edwrap,.editor,#editor,#toasts', w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) {
    const s = n.nodeValue.trim(), e = n.parentElement;
    if (!s || !e || /^(SCRIPT|STYLE|OPTION|TITLE|TEXTAREA)$/.test(e.tagName) || !vis(e) || shut(e) || e.closest(SKIP)) continue;
    const g = document.createRange(); g.selectNodeContents(n);
    for (const r of g.getClientRects()) { const c = item(r, e, s.slice(0, 24)); if (c) T.push(c); }
  }
  for (const e of document.querySelectorAll('select,input:not([type=checkbox]):not([type=radio]):not([type=range]),textarea')) {
    if (e.closest(SKIP) || !vis(e) || shut(e)) continue;
    const r = e.getBoundingClientRect(), name = e.id || e.getAttribute('aria-label') || ''; if (!r.width) continue;
    if (r.width < 34) out.push(`欄位只有 ${r.width.toFixed(0)}px:${name}`);
    const c = item(r, e.parentElement, `<${e.tagName.toLowerCase()} ${name}>`); if (c) T.push({ ...c, e });
  }
  T.sort((a, b) => a.t - b.t);
  for (let i = 0; i < T.length; i++) for (let j = i + 1; j < T.length && T[j].t < T[i].b; j++) {
    const a = T[i], b = T[j]; if (a.r - b.l <= 3 || b.r - a.l <= 3 || a.e === b.e || a.e.contains(b.e) || b.e.contains(a.e)) continue;
    const [x, y] = meet(a, b); if (x > 3 && y > 5 && !float(a.e) && !float(b.e)) out.push(`重疊:${a.s} ╳ ${b.s}(${x.toFixed(0)}×${y.toFixed(0)})`);
  }
  if (document.scrollingElement.scrollWidth > innerWidth + 1) out.push('整頁水平捲動');
  return [...new Set(out)];
};

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const b = await chromium.launch(), errs = [];
  const SIZES = [[1440, 900], [1180, 800], [1024, 768], [820, 1180], [390, 844]];
  const one = async ([W, H]) => {
    const cx = await b.newContext({ viewport: { width: W, height: H }, locale: 'zh-TW', deviceScaleFactor: W < 500 ? 2 : 1 }), pg = await cx.newPage(), bad = []; let states = 0;
    pg.setDefaultTimeout(60000); pg.on('dialog', d => d.accept()); pg.on('pageerror', e => errs.push(`${W}: ${e}`));
    const T = async t => { await pg.evaluate(x => tab(x), t); await pg.waitForTimeout(250); };
    const open = () => pg.evaluate(() => document.querySelectorAll('#tabpane details').forEach(d => { d.open = true; }));
    const click = (sel, text) => pg.evaluate(([s, t]) => { const e = [...document.querySelectorAll(s)].find(x => x.textContent.includes(t)); if (!e) throw new Error('找不到 ' + t); e.click(); }, [sel, text]);
    const scan = async name => { states++; const r = await pg.evaluate(SCAN); if (r.length) { bad.push(`${name}:${r.slice(0, 3).join(' / ')}${r.length > 3 ? ` …共 ${r.length}` : ''}`); await pg.screenshot({ path: `${OUT}/bad_${W}_${states}.png` }); } };
    await pg.goto(URL); await pg.waitForFunction("document.querySelectorAll('#profile option').length>3"); await pg.waitForTimeout(500);
    for (const t of ['spec', 'gen', 'sim', 'test', 'exp', 'rag', 'set']) { await T(t); await scan('空白 ' + t); await open(); await pg.waitForTimeout(150); await scan('全部展開 ' + t); }
    await T('spec'); await pg.waitForFunction(() => document.querySelectorAll('#spexsel option').length > 1);
    for (const id of ['geothermal_draft', 'geothermal']) { await pg.evaluate(x => { document.getElementById('spexsel').value = x; }, id); await click('#tab_spec button', '載入範例規格'); await pg.waitForFunction(() => sp.res && sp.chk === sp.rev); await pg.waitForTimeout(400); await open(); await scan('規格 ' + id); }
    await pg.evaluate(() => { const e = [...document.querySelectorAll('#tab_spec button')].find(x => x.textContent.trim() === '編輯'); e.click(); }); await pg.waitForTimeout(500); await scan('規格表格編輯');
    await T('gen'); await pg.evaluate(() => document.getElementById('genmode_w').click()); await pg.waitForFunction(() => document.querySelectorAll('#wsexsel option').length === 3);
    await pg.evaluate(() => { document.getElementById('wsexsel').value = 'geothermal'; document.getElementById('wsexbtn').click(); }); await pg.waitForFunction(() => ws.pous.length && ws.pous[ws.pous.length - 1].name === 'GeoAux'); await pg.waitForTimeout(400); await scan('工作區');
    await pg.evaluate(() => document.getElementById('genbtn').click()); await pg.waitForFunction(() => ws.pous.every(p => p.st === 'ok')); await pg.waitForTimeout(400); await open(); await scan('工作區驗證完成');
    await T('test'); await pg.evaluate(() => document.getElementById('tstbtn').click()); await pg.waitForFunction(() => /^\s*(PASS|FAIL)/.test(document.getElementById('tstout').innerText)); await pg.waitForTimeout(400); await open(); await scan('情境結果');
    await T('sim'); await pg.evaluate(() => document.getElementById('sim_step').click()); await pg.waitForTimeout(700); await open(); await pg.waitForTimeout(400); await scan('模擬與機架');
    await T('exp'); await pg.waitForFunction(() => document.querySelectorAll('#expcards .xcard').length === 6); await pg.waitForTimeout(400); await open(); await scan('匯出');
    await T('sim'); await click('#rackcard button', '液位槽範例'); await pg.waitForFunction(() => document.getElementById('rkbadge').textContent.startsWith('已綁定 12')); await pg.evaluate(() => document.getElementById('sim_step').click()); await pg.waitForTimeout(700); await open(); await scan('機架:類比通道表');
    if (W === 1440) { await pg.evaluate(() => { document.getElementById('rkchbox').scrollIntoView({ block: 'center' }); document.getElementById('toasts').innerHTML = ''; }); await pg.waitForTimeout(200); await pg.screenshot({ path: OUT + '/01_rack_channel_table.png' }); }
    await pg.evaluate(([c, s]) => { document.getElementById('code').value = c; document.getElementById('scn').value = s; scnFromJson(true); }, [read(BM + 'reference.st'), read(BM + 'scenario.json')]); await T('test'); await pg.evaluate(() => document.getElementById('tstbtn').click()); await pg.waitForFunction(() => document.getElementById('tstout').innerText.trim().startsWith('PASS')); await pg.waitForTimeout(400); await scan('情境表格');
    if (W === 390) {
      await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; document.querySelector('.scnq').scrollIntoView({ block: 'start' }); }); await pg.waitForTimeout(200); await pg.screenshot({ path: OUT + '/02_phone_scenario.png' });
      const wd = await pg.evaluate(() => [...document.querySelectorAll('#scnbody tr.main:nth-of-type(1) input[data-k=set],#scnbody tr.main:nth-of-type(1) input[data-k=expect]')].map(e => Math.round(e.getBoundingClientRect().width)));
      await pg.fill('#scnbody input[data-k=set] >> nth=0', 'stop=TRUE'); const j = await pg.evaluate(() => JSON.parse(document.getElementById('scn').value).steps[0].set);
      ok('F2UI-65 手機寬度下情境表格改成直式,「設定輸入」「預期輸出」看得到也改得了(原本只剩 9 px)', wd.length === 2 && wd.every(x => x > 180) && j.stop === true, wd.join('、') + ' px ' + JSON.stringify(j));
    }
    ok(`F2UI-${60 + SIZES.findIndex(s => s[0] === W)} 寬 ${W} px:${states} 個畫面狀態沒有文字重疊、過窄欄位或整頁水平捲動`, !bad.length, bad.slice(0, 4).join(' | '));
    await cx.close();
  };
  const todo = [...SIZES]; await Promise.all([0, 1].map(async () => { while (todo.length) await one(todo.shift()); }));      // 一次 2 個視窗:全部同時開在較慢的 CI 機器上會逾時
  ok('F2UI-66 全程沒有 JS 例外', errs.length === 0, errs.join(' / '));
  const n = res.filter(r => r.pass).length; console.log(`\n${n}/${res.length} PASS`);
  await b.close(); process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error('SCRIPT ERROR', e); process.exit(2); });
