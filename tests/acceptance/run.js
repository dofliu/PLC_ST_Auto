// F2 功能驗收測試執行器:依手冊的使用順序實際操作 Web UI 與指令列,每個案例記錄「步驟 / 預期 / 實際」並附標註截圖,
// 結果寫成 results.json,docs/test_report_v1.0.md 的驗收章節由 tools/build_test_report.py 從它產生(報告裡的「實際」不是手寫的)。
//
//   python -m plc_st serve --port 8765 &
//   NODE_PATH=$(npm root -g) node tests/acceptance/run.js <輸出資料夾> [--only a02,a05] [--lanes 3]
//
// 案例模組:tests/acceptance/aNN_*.js,匯出 { area: '章節名稱', order: NN, cases: [case…] }。case:
//   { id: 'AT-2.1', title, ref: '手冊 6.5', steps: ['…'], expect: ['…'], run: async t => { … } }
// t 提供:pg(Playwright page,每個案例都是乾淨的瀏覽器狀態)、url、fresh(store)、check(說明, 條件)、actual(文字)、
//   shot(檔名, { marks: [[選擇器, 說明]…], clip: 選擇器, full })、cli(引數陣列, { ok, input, cwd })、api(路徑, body)、tmp(暫存資料夾)、mobile()。
// 任何一個 check 不成立或丟出例外 → 該案例 FAIL(照實寫進報告),其他案例繼續。
const { chromium, devices } = require('playwright');
const { spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const argv = process.argv.slice(2), opt = n => { const i = argv.indexOf(n); return i < 0 ? null : argv[i + 1]; };
const OUT = path.resolve(argv[0] && !argv[0].startsWith('--') ? argv[0] : 'docs/screenshots/v1_acceptance');
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..', '..');
const PY = process.env.PYTHON || 'python';
const only = (opt('--only') || '').split(',').filter(Boolean), lanes = Math.max(1, +(opt('--lanes') || 2));
fs.mkdirSync(OUT, { recursive: true });

class T {
  constructor(browser, c, mod) { Object.assign(this, { browser, c, mod, url: URL0, root: ROOT, checks: [], actuals: [], shots: [], cmds: [], errs: [], n: 0 }); this.tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'plcst-at-')); }
  async open(o = {}) {
    this.ctx = await this.browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true, locale: 'zh-TW', ...o });
    this.pg = await this.ctx.newPage(); this.dialogs = []; this.dialogMode = 'accept';
    this.pg.on('pageerror', e => this.errs.push(String(e)));
    this.pg.on('dialog', d => { this.dialogs.push(d.message()); this.dialogMode === 'dismiss' ? d.dismiss() : d.accept(); });
    await this.pg.goto(URL0); await this.ready(); return this.pg;
  }
  ready() { return this.pg.waitForFunction("document.querySelectorAll('#profile option').length>3"); }
  // 清空瀏覽器記憶,並寫入 store(鍵不含 plcst. 前綴)後重新載入
  async fresh(store = {}) { await this.pg.evaluate(s => { localStorage.clear(); for (const k in s) localStorage.setItem('plcst.' + k, JSON.stringify(s[k])); }, store); await this.pg.reload(); await this.ready(); await this.pg.waitForTimeout(300); }
  async mobile(name = 'Pixel 7') { await this.ctx.close(); return this.open({ viewport: undefined, deviceScaleFactor: undefined, ...devices[name] }); }
  tab(t) { return this.pg.click(`#nav button[data-t=${t}]`); }
  text(sel) { return this.pg.innerText(sel); }
  check(label, cond) { this.checks.push({ label, ok: !!cond }); if (!cond) throw new Error('檢查不成立:' + label); }
  actual(s) { this.actuals.push(String(s).replace(/\s+/g, ' ').trim()); }
  async until(fn, timeout = 30000, arg) { await this.pg.waitForFunction(fn, arg, { timeout }); }
  // 截圖:marks 在元素外框加編號標註(①②…),說明列在報告的圖說
  async shot(name, { marks = [], clip = null, full = false, pad = 10, scroll = null, caption = '' } = {}) {
    const pg = this.pg, NUM = '①②③④⑤⑥⑦⑧⑨';
    await pg.evaluate(() => { const t = document.getElementById('toasts'); if (t) t.innerHTML = ''; });
    if (scroll) { await pg.evaluate(s => { const e = document.querySelector(s); e.scrollIntoView({ block: 'start' }); for (let p = e.parentElement; p; p = p.parentElement) if (p.scrollTop > 0) { p.scrollTop -= 34; break; } }, scroll); await pg.waitForTimeout(200); }
    await pg.evaluate(([ms, num]) => { ms.forEach(([sel], i) => { const e = [...document.querySelectorAll(sel)].find(x => x.offsetParent !== null || x.getClientRects().length); if (!e) throw new Error('標註找不到元素:' + sel);
      const r = e.getBoundingClientRect(), d = document.createElement('div'), L = Math.max(2, r.left - 4), T0 = Math.max(2, r.top - 4); d.className = '__mk'; if (r.bottom < 12 || r.top > innerHeight - 12 || r.right < 0 || r.left > innerWidth) throw new Error('標註的元素不在畫面內:' + sel); d.style.cssText = `position:fixed;left:${L}px;top:${T0}px;width:${Math.min(innerWidth - 2, r.right + 4) - L}px;height:${Math.min(innerHeight - 2, r.bottom + 4) - T0}px;box-sizing:border-box;border:2.5px solid #e4572e;border-radius:8px;z-index:2147483000;pointer-events:none;box-shadow:0 0 0 2px #ffffffb0`;
      const b = document.createElement('div'); b.textContent = i + 1;  // 編號依序找放得下的位置:上方 → 左側 → 下方 → 框內右上角
      const at = r.width < 260 && r.top > 14 && r.right < innerWidth - 14 ? 'right:-12px;top:-14px' : r.top > 30 ? 'left:' + (r.left > 6 ? -3 : 3) + 'px;top:-26px' : r.left > 32 ? 'left:-29px;top:2px' : r.bottom < innerHeight - 30 ? 'left:3px;bottom:-26px' : 'right:3px;top:3px';
      b.style.cssText = `position:absolute;${at};min-width:23px;height:23px;border-radius:12px;background:#e4572e;color:#fff;font:700 14px/23px system-ui;text-align:center;padding:0 5px;box-shadow:0 0 0 2px #fff`; d.appendChild(b); document.body.appendChild(d); }) }, [marks, NUM]);
    const file = `${name}.png`, p = { path: path.join(OUT, file) };
    if (clip) { const b = await pg.locator(clip).first().boundingBox(), vp = pg.viewportSize() || { width: 1440, height: 900 }; const x = Math.max(0, b.x - pad), y = Math.max(0, b.y - pad); p.clip = { x, y, width: Math.min(vp.width - x, b.width + 2 * pad), height: Math.min(vp.height - y, b.height + 2 * pad) }; }
    else if (full) p.fullPage = true;
    await pg.screenshot(p); await pg.evaluate(() => document.querySelectorAll('.__mk').forEach(e => e.remove()));
    this.shots.push({ file, caption: [caption, ...marks.map((m, i) => `${NUM[i]} ${m[1]}`)].filter(Boolean).join(' ') });
  }
  // 執行 plc-st 指令(在 repo 內以 python -m plc_st 執行);記錄指令、exit code 與輸出供報告引用
  cli(args, { ok = true, input, cwd = ROOT, show = true, lines = 14, env } = {}) {
    const r = spawnSync(PY, ['-m', 'plc_st', ...args], { cwd, input, encoding: 'utf8', maxBuffer: 1 << 26, env: { ...process.env, PYTHONPATH: ROOT, PYTHONIOENCODING: 'utf-8', ...(env || {}) } });
    const out = ((r.stdout || '') + (r.stderr || '')).split(this.tmp).join('<tmp>').split(ROOT).join('.');
    if (show) { const ls = out.trimEnd().split('\n'); this.cmds.push({ cmd: 'plc-st ' + args.map(a => /[\s"'()]/.test(a) ? JSON.stringify(a) : a).join(' ').split(this.tmp).join('<tmp>').split(ROOT + '/').join(''), exit: r.status, out: ls.length > lines ? [...ls.slice(0, lines - 2), `…(共 ${ls.length} 列)`, ls[ls.length - 1]].join('\n') : ls.join('\n') }); }
    if (ok === true && r.status !== 0) throw new Error(`plc-st ${args[0]} exit ${r.status}:${out.slice(-400)}`);
    if (ok === false && r.status === 0) throw new Error(`plc-st ${args[0]} 應該失敗卻 exit 0`);
    return { code: r.status, out, stdout: r.stdout || '', stderr: r.stderr || '' };
  }
  async api(p, body) { const r = await fetch(URL0.replace(/\/$/, '') + p, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); return { status: r.status, json: await r.json().catch(() => null) }; }
  read(p) { return fs.readFileSync(path.join(ROOT, p), 'utf8'); }
}

(async () => {
  const mods = fs.readdirSync(__dirname).filter(f => /^a\d\d_.*\.js$/.test(f)).sort().filter(f => !only.length || only.some(o => f.startsWith(o)));
  const jobs = mods.flatMap(f => { const m = require(path.join(__dirname, f)); return m.cases.map(c => ({ c, m, file: f })); });
  const ids = jobs.map(j => j.c.id), dup = ids.filter((x, i) => ids.indexOf(x) !== i); if (dup.length) throw new Error('案例編號重複:' + dup);
  const browser = await chromium.launch(), results = [], chain = {}; let next = 0;
  const lane = async () => { while (next < jobs.length) { const j = jobs[next++]; if (j.m.serial) await (chain[j.file] = (chain[j.file] || Promise.resolve()).then(() => one(j))); else await one(j); } };   // serial:共用伺服器狀態的模組依序執行
  const one = async ({ c, m }) => { const t = new T(browser, c, m), t0 = Date.now(); let err = null;
    try { await t.open(); await t.fresh(); await c.run(t); if (t.errs.length) throw new Error('頁面 JS 錯誤:' + t.errs.join(' | ')); } catch (e) { err = String(e.message || e).split('\n').slice(0, 6).join(' ').slice(0, 700); await t.pg?.screenshot({ path: path.join(OUT, `FAIL_${c.id}.png`) }).catch(() => {}); }
    await t.ctx?.close().catch(() => {}); fs.rmSync(t.tmp, { recursive: true, force: true });
    results.push({ id: c.id, area: m.area, order: m.order, title: c.title, ref: c.ref || '', steps: c.steps, expect: c.expect, actual: t.actuals, checks: t.checks, cmds: t.cmds, shots: t.shots, pass: !err, error: err, sec: +((Date.now() - t0) / 1000).toFixed(1) });
    console.log(`${err ? 'FAIL' : 'PASS'} ${c.id} ${c.title}  [${t.checks.length} 項檢查,${((Date.now() - t0) / 1000).toFixed(1)} s]${err ? '\n     ' + err : ''}`); };
  await Promise.all(Array.from({ length: lanes }, lane)); await browser.close();
  const key = r => r.id.replace(/[^\d.]/g, '').split('.').map(x => x.padStart(3, '0')).join('.');
  const rf = path.join(OUT, 'results.json'); let all = results;
  if (only.length && fs.existsSync(rf)) { const got = new Set(ids); all = JSON.parse(fs.readFileSync(rf, 'utf8')).filter(r => !got.has(r.id)).concat(results); }   // 只重跑部分 → 合併
  all.sort((a, b) => key(a) < key(b) ? -1 : 1); fs.writeFileSync(rf, JSON.stringify(all, null, 1));
  const pass = results.filter(r => r.pass).length; console.log(`\n${pass}/${results.length} PASS`); process.exit(pass === results.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(1); });
