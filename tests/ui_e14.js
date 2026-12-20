// E14 規格 → 驗證資產:規格產生的檔頭(點位極性 / 安全責任)在「產生」頁假設檢核卡直接列出、「匯出」頁 SCL 預覽附安全責任清單、
// 「測試」頁以規格互鎖產生的不變式抓到故意寫錯的程式(溢流不停泵)。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e14.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e14') + '/';
fs.mkdirSync(S, { recursive: true });
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const SPEC = 'examples/spec/water_tank.spec.json';
const PY = (...a) => execFileSync('python', ['-m', 'plc_st', ...a]).toString();
const CODE = PY('spec', 'header', SPEC, '--st', 'examples/spec/water_tank.st');
const BAD = CODE.replace('NOT overflow_ok OR ', '');
// 情境:補好的水塔情境 + 規格不變式(同 plc-st test --spec)
const SCN = execFileSync('python', ['-c', `import json,sys
from plc_st.spec import load_spec
from plc_st.spec_assets import merge_invariants
print(json.dumps(merge_invariants(open('examples/spec/water_tank.scenario.json',encoding='utf-8').read(), load_spec('${SPEC}')), ensure_ascii=False, indent=1))`]).toString();

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.waitForTimeout(150); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();

  // ---- 1. 「產生」頁:規格檔頭 → 假設檢核卡 ----
  await T('gen'); await pg.fill('#code', CODE);
  await pg.waitForFunction("!document.getElementById('genasm').hidden && document.getElementById('genasm').textContent.includes('安全責任')", null, { timeout: 8000 });
  const card = await pg.innerText('#genasm');
  const n = (card.match(/0 \/ (\d+) 已確認/) || [])[1];
  ok('E14UI-1 規格檔頭 8 項(7 項極性 / 安全責任 + 規格雜湊)直接出現在假設檢核卡(0 / 8 已確認)', n === '8', card.split('\n')[0] + ' ' + (n || ''));
  ok('E14UI-2 檢核卡列出 NC 急停極性與安全責任「急停:認證安全繼電器」',
     card.includes('estop_ok(%I0.1):NC 接點') && card.includes('安全責任「急停」:認證安全繼電器'), card.replace(/\n/g, ' | ').slice(0, 220));
  await pg.evaluate(() => document.getElementById('genasm').scrollIntoView({ block: 'start' }));
  await shot('01_spec_assumption_card.png');

  // ---- 2. 「匯出」頁:SCL 預覽附安全責任清單 ----
  await T('exp');
  await pg.waitForSelector('#expcards .xcard[data-fmt=scl] button.s', { timeout: 8000 });
  await pg.click('#expcards .xcard[data-fmt=scl] button.s');
  await pg.waitForFunction("document.getElementById('exppv').textContent.includes('安全責任')", null, { timeout: 8000 });
  const pv = await pg.textContent('#exppv');
  const iB = pv.indexOf('BEGIN'), iS = pv.indexOf('安全責任「溢流保護」');
  ok('E14UI-3 SCL 匯出預覽:安全責任清單在 OB / FB 本體的假設註解內', iB > 0 && iS > iB, `BEGIN@${iB} 安全責任@${iS}`);
  await pg.evaluate(() => { const p = document.getElementById('exppv'); const i = p.textContent.indexOf('ASSUMPTIONS'); p.scrollTop = Math.max(0, p.textContent.slice(0, i).split('\n').length - 3) * 18; document.getElementById('exppvbox').scrollIntoView({ block: 'start' }); });
  await shot('02_export_scl_safety_list.png');

  // ---- 3. 「測試」頁:規格不變式抓到故意寫錯的程式 ----
  const run = async code => {
    await T('gen'); await pg.fill('#code', code);
    await T('test'); await pg.click('#scnmode_j'); await pg.fill('#scn', SCN);
    await pg.click('#scnmode_t'); await pg.waitForTimeout(150);
    await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
    await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
    await pg.waitForTimeout(200);
    return pg.innerText('#tstout');
  };
  let out = await run(CODE);
  ok('E14UI-4 參考程式 + 規格不變式:PASS 15/15', out.trim().startsWith('PASS · 15/15'), out.slice(0, 80));
  out = await run(BAD);
  ok('E14UI-5 拿掉溢流停泵 → 規格不變式「規格:溢流時泵浦停止」違反(含週期)', out.includes('規格:溢流時泵浦停止') && /週期|cycle/.test(out), out.replace(/\n/g, ' | ').slice(0, 260));
  await pg.evaluate(() => document.getElementById('tstout').scrollIntoView({ block: 'center' }));
  await shot('03_test_spec_invariant_fail.png');

  ok('E14UI-6 沒有頁面錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();
