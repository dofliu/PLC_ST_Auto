// D3 UI 測試:實機驗證探測程式 examples/hw_validation/l5x_arrays.st、L5X 陣列初值(D3-F1)、
// Rockwell 卡片的「初值不會匯出」警告(D3-F2)與 FBD_TIMER 建議(D3-F3)。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_d3.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/d3') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });
(async () => {
  const b = await chromium.launch();
  const pg = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push(!!c); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: S + f }); };
  const src = fs.readFileSync(R + 'examples/hw_validation/l5x_arrays.st', 'utf8');
  await pg.goto(URL0);
  await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });

  // 1. 探測程式靜態檢查
  await pg.fill('#code', src);
  await pg.click('text=靜態檢查'); await pg.waitForFunction("document.getElementById('chkout').textContent.length>0");
  const chk = await pg.innerText('#chkout');
  ok('D3-01 l5x_arrays.st 靜態檢查無錯誤', !/error/i.test(chk), chk.replace(/\n/g, ' | ').slice(0, 120));

  // 2. 模擬:結果與實機驗證清單 HV-R5 的「虛擬 PLC」值一致
  await T('sim');
  await pg.click('#sim_step'); await pg.waitForSelector('#io .ior');
  const val = async n => pg.evaluate(n => { const r = [...document.querySelectorAll('#io .ior')].find(e => e.querySelector('.nm').textContent == n); return r ? r.querySelector('.val').textContent : null; }, n);
  const stepOnce = async () => { const c = await pg.innerText('#simclk'); await pg.click('#sim_step'); await pg.waitForFunction(c => document.getElementById('simclk').textContent != c, c); };
  for (let i = 0; i < 6; i++) await stepOnce();
  const v = { m_sum: await val('m_sum'), snap0: await val('snap0'), snap4: await val('snap4') };
  ok('D3-02 模擬 7 週期:m_sum=7、snap0=50、snap4=10(同清單 HV-R5)', v.m_sum === '7' && v.snap0 === '50' && v.snap4 === '10', JSON.stringify(v));
  await shot('01_sim_l5x_arrays.png');

  // 3. 匯出:L5X 預覽含陣列初值 <Array> 與 COP 改寫
  await T('exp');
  await pg.waitForSelector('#expcards .xcard[data-fmt=l5x]'); await pg.waitForTimeout(800);
  const card = async f => pg.evaluate(f => { const c = document.querySelector(`#expcards .xcard[data-fmt=${f}]`); return { ok: c.classList.contains('ok'), text: c.innerText }; }, f);
  const cl = await card('l5x');
  ok('D3-03 Rockwell L5X 卡片可匯出', cl.ok, cl.text.replace(/\n/g, ' ').slice(0, 120));
  const preview = async f => { const btn = pg.locator(`#expcards .xcard[data-fmt=${f}] button`, { hasText: '預覽' }); await btn.first().click(); await pg.waitForSelector('#exppvbox:not([hidden])'); await pg.waitForTimeout(300); return pg.innerText('#exppv'); };
  const pv = await preview('l5x');
  ok('D3-04 L5X 預覽含陣列初值 <Array Dimensions="2,3"> 與元素 [1,2]=6', pv.includes('<Array DataType="INT" Dimensions="2,3" Radix="Decimal">') && pv.includes('<Element Index="[1,2]" Value="6"/>'));
  ok('D3-05 L5X 預覽含 COP 改寫與 AOI 陣列 InOut', pv.includes('COP(m[0,0], m_copy[0,0], 6);') && pv.includes('Name="buf" TagType="Base" DataType="INT" Dimensions="5" Usage="InOut"'));
  await pg.evaluate(() => { const p = document.getElementById('exppv'); const i = p.textContent.indexOf('<Tag Name="m"'); if (i > 0) { const r = document.createRange(); const n = p.firstChild; if (n && n.nodeType === 3) { r.setStart(n, i); r.collapse(true); const rect = r.getBoundingClientRect(); p.scrollTop += rect.top - p.getBoundingClientRect().top - 20; } } });
  await shot('02_export_l5x_array_init.png');

  // 4. STRING / STRUCT / TON 初值:Rockwell 卡片列出「不會匯出到 L5X」警告與 FBD_TIMER 建議
  const src2 = "TYPE Motor : STRUCT speed : INT; END_STRUCT END_TYPE\nPROGRAM P\nVAR\n  msg : STRING := 'READY';\n  m : Motor := (speed := 5);\n  t : TON;\n  n : INT := 3;\nEND_VAR\nt(IN := n > 0, PT := T#1s);\nEND_PROGRAM\n";
  await pg.fill('#code', src2); await pg.waitForTimeout(1500);
  await pg.evaluate(() => { const d = document.querySelector('#expcards .xcard[data-fmt=l5x] details'); if (d) d.open = true; });
  const c2 = await card('l5x');
  ok('D3-06 Rockwell 卡片警告:msg(STRING)、m(Motor)初值不會匯出,n(INT)不警告',
    c2.text.includes('initial value of msg (STRING) is not exported to L5X') && c2.text.includes('initial value of m (Motor)') && !c2.text.includes('initial value of n'),
    c2.text.replace(/\n/g, ' ').slice(0, 200));
  ok('D3-07 Rockwell 卡片:TON 改用 FBD_TIMER 標籤 + TONR', c2.text.includes('use an FBD_TIMER tag with the TONR instruction'));
  await pg.locator('#expcards .xcard[data-fmt=l5x]').scrollIntoViewIfNeeded();
  await shot('03_rockwell_init_warnings.png');
  const cc = await card('plcopen');
  ok('D3-08 PLCopen 卡片不受影響(無 L5X 初值警告)', cc.ok && !cc.text.includes('not exported to L5X'), cc.text.replace(/\n/g, ' ').slice(0, 100));
  // 5. 預覽跟著程式碼更新(原本停在上一支程式的 L5X 內容)
  await pg.waitForFunction(() => document.getElementById('exppv').textContent.includes('Name="msg"'), null, { timeout: 5000 }).catch(() => {});
  const pv2 = await pg.innerText('#exppv'), pvt2 = await pg.innerText('#exppvt');
  ok('D3-10 換程式後 L5X 預覽自動更新為新程式(含 msg、不含 m_copy)', pv2.includes('Name="msg"') && !pv2.includes('m_copy') && /L5X/.test(pvt2), pvt2);
  await pg.fill('#code', fs.readFileSync(R + 'examples/userpou_export.st', 'utf8')); await pg.waitForTimeout(1500);
  const hid = await pg.evaluate(() => document.getElementById('exppvbox').hidden);
  ok('D3-11 預覽中的格式變成不支援(含 FUNCTION)時隱藏預覽', hid === true);
  ok('D3-09 全程無 JS 錯誤', errs.length === 0, errs.join(' | '));
  const n = res.filter(Boolean).length;
  console.log(`${n}/${res.length} PASS`);
  await b.close();
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });
