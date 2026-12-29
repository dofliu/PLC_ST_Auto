// E11 H5 UI 測試:匯出整合 —「位址依機架」。
// 「產生」頁匯出標籤表:有機架組態時出現「位址依機架」(TIA:沒有位址的 BOOL 輸入 / 輸出配置到機架空的 DI / DQ 通道、
// 類比點註解附量程與工程值、位址與機架交叉檢查;其他格式只提醒)→ 取消勾選回到原本行為 →
// 「匯出」頁「位址依機架」提示(程式 AT 位址與機架對照、類比通道量程、位址錯誤可跳到該行、Profile 不同的提醒、組態錯誤)→
// 一鍵「TIA 標籤表(依機架)」→ 清除機架後提示消失 → 手機。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e11_h5.js [截圖資料夾]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e11_h5') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });
const UNASSIGNED = fs.readFileSync(path.join(ROOT, 'examples/rack/tank_unassigned.csv'), 'utf8');

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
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
  const T = async (t, p = pg) => { await p.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const setVal = (sel, v, p = pg) => p.$eval(sel, (e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }, v);
  // 按「下載」並取得送出的 payload 與回應(下載本身由瀏覽器處理)
  const tagExport = async (p = pg) => {
    // 先清掉上一次的結果:回應到達之後畫面才更新,不清掉會讀到舊文字(2026-12-28 CI 失敗的原因)
    await p.evaluate(() => { document.getElementById('tagexpout').innerHTML = ''; });
    const [rq] = await Promise.all([p.waitForResponse(r => r.url().endsWith('/api/tags/export')), p.click('#tagexpbtn')]);
    const body = await rq.json(); await p.waitForFunction(() => document.getElementById('tagexpst'));
    return { sent: rq.request().postDataJSON(), body, st: await p.innerText('#tagexpout') };
  };
  const banner = (p = pg) => p.evaluate(() => { const e = document.getElementById('exprack');
    return { hidden: e.hidden, cls: e.className, text: e.innerText, m: (e.querySelector('.h .m') || {}).textContent || '', badge: (e.querySelector('.h .badge') || {}).textContent || '',
      iss: [...e.querySelectorAll('.iss')].map(x => ({ line: +x.dataset.line, text: x.textContent })), an: [...e.querySelectorAll('.an span')].map(x => x.textContent) }; });
  const expWait = async (pred, p = pg) => { await p.waitForFunction(pred, null, { timeout: 8000 }); return banner(p); };

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));

  // ---- 1. 沒有機架:「產生」頁沒有「位址依機架」、「匯出」頁沒有提示 ----
  await T('gen');
  ok('E11H5-01 沒有機架組態時「產生」頁沒有「位址依機架」選項', await pg.$eval('#tagrackw', e => e.hidden));
  await T('exp'); await pg.waitForFunction(() => document.querySelectorAll('#expcards .xcard').length > 3);
  ok('E11H5-02 沒有機架組態時「匯出」頁沒有「位址依機架」提示', (await banner()).hidden);

  // ---- 2. 試用液位槽範例(機架 + 點位表 + 程式)→「產生」頁出現「位址依機架」 ----
  await T('sim');
  await pg.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");
  await pg.click('#rkempty button:has-text("試用:液位槽範例")');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await T('gen');
  await pg.selectOption('#tagfmt', 'tia');
  let hint = await pg.innerText('#tagrackh');
  ok('E11H5-03 有機架時「位址依機架」預設勾選,說明 TIA 的配置規則與機架型號',
    !(await pg.$eval('#tagrackw', e => e.hidden)) && await pg.$eval('#tagrack', e => e.checked) && hint.includes('CPU 1214C DC/DC/DC + 4 個模組') && hint.includes('沒有位址的 BOOL'), hint);

  // ---- 3. 沒有位址的點位表 → TIA 依機架配置 ----
  await setVal('#tags', UNASSIGNED);
  let x = await tagExport();
  const R = x.body.rack || {};
  ok('E11H5-04 匯出時送出機架組態;回應 applied、配置 7 點(5 個 DI + 2 個 DQ,CPU 內建通道)',
    x.sent.rack && x.sent.rack.cpu === 'CPU 1214C DC/DC/DC' && R.applied && R.assigned.length === 7 &&
    R.assigned.map(a => a.address).join(',') === '%I0.0,%I0.1,%I0.2,%I0.3,%I0.4,%Q0.0,%Q0.1', JSON.stringify(R.assigned && R.assigned.map(a => a.address)));
  ok('E11H5-05 INT 輸入 level 沒有位址:暫放 %MW0 並列出機架空的 AI 通道(不自動配置類比)',
    R.memory.length === 1 && R.memory[0].name === 'level' && x.body.warnings.some(w => w.startsWith('level: INT 輸入未指定位址,暫放 %MW0') && w.includes('%IW128')), x.body.warnings.join(' | '));
  ok('E11H5-06 狀態列顯示「位址依機架:配置 7 點、類比 0 點附量程、1 點暫放 %M」,提醒逐項列出',
    x.st.includes('位址依機架(CPU 1214C DC/DC/DC + 4 個模組):配置 7 點、類比 0 點附量程、1 點暫放 %M') && x.st.includes('依機架配置 %I0.0(CPU 1214C DC/DC/DC 內建 DI 通道 0)'), x.st);
  await shotClip(['#tags', '#tagexpout'], '01_tags_rack.png');

  // ---- 4. 範例點位表(含類比)→ 註解附量程 ----
  await pg.evaluate(() => { $('tags').value = rk.cat.example.tags_csv; $('tags').dispatchEvent(new Event('input', { bubbles: true })); });
  x = await tagExport();
  const an = (x.body.rack || {}).analog || [];
  ok('E11H5-07 類比點 3 個附通道與量程:AI_Level = 插槽 4 SM 1231 AI4 AI.0 · 4-20mA → 0…100 %',
    an.length === 3 && an[0].name === 'AI_Level' && an[0].text === '插槽 4 SM 1231 AI4 AI.0 · 4-20mA(0…27648 = 4…20 mA) → 0…100 %' && x.st.includes('類比 3 點附量程'), JSON.stringify(an));

  // ---- 5. 取消勾選 → 原本行為(不帶機架) ----
  await pg.uncheck('#tagrack');
  x = await tagExport();
  ok('E11H5-08 取消「位址依機架」:不送機架組態、回應沒有機架摘要、狀態列沒有 🧩', !x.sent.rack && x.body.rack == null && !x.st.includes('🧩'), x.st.slice(0, 80));
  await pg.check('#tagrack');

  // ---- 6. 其他格式:只提醒 ----
  await pg.selectOption('#tagfmt', 'logix');
  hint = await pg.innerText('#tagrackh');
  x = await tagExport();
  ok('E11H5-09 Logix:說明只套用 TIA;匯出第一筆提醒「只套用 TIA Portal 標籤表」、Alias 槽號依 Studio 5000 I/O 組態',
    hint.includes('只套用 TIA Portal 標籤表') && x.body.rack && x.body.rack.applied === false && x.body.warnings[0].includes('只套用 TIA Portal 標籤表') &&
    x.body.warnings[0].includes('Alias 槽號') && x.st.includes('機架只套用 TIA 標籤表'), x.body.warnings[0]);
  await pg.selectOption('#tagfmt', 'tia');

  // ---- 7.「匯出」頁提示 ----
  await T('exp');
  let bn = await expWait(() => !document.getElementById('exprack').hidden && document.querySelector('#exprack .an'));
  ok('E11H5-10 「匯出」頁「位址依機架」:S7-1200 · CPU 1214C DC/DC/DC + 4 個模組,12 個 I/O 位址都在機架通道上',
    bn.m === 'Siemens SIMATIC S7-1200 · CPU 1214C DC/DC/DC + 4 個模組' && bn.badge === '✔ 12 個 I/O 位址都在機架通道上' && bn.cls === 'exprack', `${bn.m} | ${bn.badge} | ${bn.cls}`);
  ok('E11H5-11 類比通道量程列出 3 個(AI_Level、AI_Temp、AQ_ValvePos),並說明 SCL 檔頭位址 / 其他廠牌維持原文',
    bn.an.length === 3 && bn.an[0].includes('插槽 4 SM 1231 AI4 AI.0 · 4-20mA') && bn.text.includes('AQ_ValvePos %QW144') && bn.text.includes('沒有機架型錄,I/O 位址維持程式原文'), JSON.stringify(bn.an));
  await shotClip(['#tab_exp .card h2', '#exprack'], '02_export_rack.png');

  // ---- 8. 程式位址改錯 → 警告、跳到該行 ----
  await pg.evaluate(() => { const c = $('code'); c.value = c.value.replace('%IW128', '%IW200'); c.dispatchEvent(new Event('input', { bubbles: true })); });
  bn = await expWait(() => /與機架不符/.test(document.getElementById('exprack').innerText));
  const bad = bn.iss[0] || {};
  ok('E11H5-12 AI_Level 改成 %IW200:⚠ 1 個 AT 位址與機架不符,訊息說明不在任何模組上', bn.badge === '⚠ 1 個 AT 位址與機架不符' && bn.cls.includes('wn') &&
    bad.text.includes('AI_Level 的 %IW200 不在機架任何模組上'), JSON.stringify(bn.iss));
  await shotClip(['#tab_exp .card h2', '#exprack'], '03_export_rack_warn.png');
  await pg.click('#exprack .iss');
  const sel = await pg.evaluate(() => { const ta = $('code'); return ta.value.slice(0, ta.selectionStart).split('\n').length; });
  ok('E11H5-13 點警告跳到程式該行', sel === bad.line, `caret line ${sel}, issue line ${bad.line}`);
  await pg.evaluate(() => { const c = $('code'); c.value = c.value.replace('%IW200', '%IW128'); c.dispatchEvent(new Event('input', { bubbles: true })); });
  await T('exp');
  await expWait(() => /都在機架通道上/.test(document.getElementById('exprack').innerText));

  // ---- 9. Profile 不同 → 提醒 ----
  await pg.selectOption('#profile', 'iec');
  bn = await expWait(() => /建議把 Profile 切換為/.test(document.getElementById('exprack').innerText));
  ok('E11H5-14 Profile 改為 iec:提示以 IEC word 編號比對、建議切換為 siemens-s7-1200', bn.text.includes('建議把 Profile 切換為 siemens-s7-1200'), bn.badge);
  await pg.selectOption('#profile', 'siemens-s7-1200');
  await expWait(() => /都在機架通道上/.test(document.getElementById('exprack').innerText) && !/建議把 Profile/.test(document.getElementById('exprack').innerText));

  // ---- 10. 一鍵「TIA 標籤表(依機架)」 ----
  const [r10] = await Promise.all([pg.waitForResponse(r => r.url().endsWith('/api/tags/export')), pg.click('#exprack button:has-text("TIA 標籤表(依機架)")')]);
  const j10 = await r10.json(); await pg.waitForFunction(() => /位址依機架/.test((document.getElementById('tagrackst') || {}).textContent || ''));
  ok('E11H5-15 「TIA 標籤表(依機架)」:切到「產生」頁、格式 TIA、勾選位址依機架並匯出',
    await pg.$eval('#tab_gen', e => e.classList.contains('on')) && await pg.$eval('#tagfmt', e => e.value) === 'tia' && r10.request().postDataJSON().rack && j10.rack.applied, JSON.stringify(j10.rack && j10.rack.analog.length));

  // ---- 11. 組態錯誤 → 提示與匯出錯誤 ----
  await pg.evaluate(() => { const c = rkClone(rk.cfg); c.slots['3'] = { model: 'SM 1222 DQ16', start: { DQ: 0 } }; rkSetCfg(c); });
  await T('exp');
  bn = await expWait(() => /機架組態 1 個錯誤/.test(document.getElementById('exprack').innerText));
  ok('E11H5-16 機架位址重疊:「匯出」頁 ✘ 機架組態 1 個錯誤並列出原因', bn.cls.includes('er') && bn.text.includes('位址重疊'), bn.badge);
  await T('gen');
  await pg.evaluate(() => { document.getElementById('tagexpout').innerHTML = ''; });
  const [r11] = await Promise.all([pg.waitForResponse(r => r.url().endsWith('/api/tags/export')), pg.click('#tagexpbtn')]);
  await pg.waitForFunction(() => document.getElementById('tagexpst'));
  const st11 = await pg.innerText('#tagexpout');
  ok('E11H5-17 組態有錯誤時 TIA 依機架匯出明確拒絕(同 hw assign),不產生檔案', r11.status() === 400 && st11.includes('機架組態有 1 個錯誤,請先修正'), st11.slice(0, 120));

  // ---- 12. 清除機架 → 選項與提示消失 ----
  await pg.evaluate(() => rackClear());
  ok('E11H5-18 清除機架後「位址依機架」選項隱藏', await pg.$eval('#tagrackw', e => e.hidden));
  await T('exp');
  bn = await expWait(() => document.getElementById('exprack').hidden);
  ok('E11H5-19 清除機架後「匯出」頁提示隱藏', bn.hidden);

  // ---- 13. 重新載入:機架組態從記憶還原,選項跟著出現 ----
  await pg.evaluate(() => rackDemo());
  await pg.reload(); await ready();
  await T('gen');
  ok('E11H5-20 重新載入後機架組態從記憶還原,「位址依機架」選項出現', !(await pg.$eval('#tagrackw', e => e.hidden)) && (await pg.innerText('#tagrackh')).includes('CPU 1214C DC/DC/DC'));

  // ---- 14. 手機 ----
  const mctx = await b.newContext({ ...devices['iPhone 13'] });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push('mobile: ' + e)); mp.on('dialog', d => d.accept());
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(() => tab('sim'));
  await mp.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");
  await mp.evaluate(() => rackTry());
  await mp.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await mp.evaluate(() => tab('exp'));
  await mp.waitForFunction(() => !document.getElementById('exprack').hidden && document.querySelector('#exprack .an'));
  await mp.$eval('#exprack', e => e.scrollIntoView());
  const mob = await mp.evaluate(() => ({ page: document.documentElement.scrollWidth, vw: innerWidth, box: document.getElementById('exprack').scrollWidth <= document.getElementById('exprack').clientWidth + 1 }));
  ok('E11H5-21 手機:「位址依機架」提示換行排列、頁面不橫向溢出', mob.page <= mob.vw && mob.box, JSON.stringify(mob));
  await clearToasts(mp); await mp.screenshot({ path: S + '04_mobile.png' });
  await mctx.close();

  ok('E11H5-22 沒有 JavaScript 錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} passed`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();
