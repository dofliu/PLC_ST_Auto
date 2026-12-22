// E16a「規格」頁籤:客戶需求 → AI 規格草稿(mock provider,離線)→ 待確認問題逐題回答 → 帶入回答再整理(確定性寫回)
// → 完整度 100% → 簽核(姓名、日期、雜湊)→ JSON 修改後簽核失效;重新整理後還原;範例規格表格;下載 JSON;Alt+0;雙頁籤;手機版。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e16a.js [截圖資料夾]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e16a') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });
const REQ = fs.readFileSync(path.join(ROOT, 'examples', 'spec', 'cooling_loop.req.txt'), 'utf8').trim();
const WT = JSON.parse(fs.readFileSync(path.join(ROOT, 'examples', 'spec', 'water_tank.spec.json'), 'utf8'));
// mock 草稿(TransferPump)的待確認問題:依 target 回答(一般問題 Q1 沒有 target)
const ANS = { '': '不需要,只有自動', LEVEL_HIGH: '85 %', LEVEL_LOW: '20 %,回差 5', DRY_RUN_TIMEOUT: '30 秒', start_pb: 'NO,TRUE=按下,none',
  stop_pb: 'NC,TRUE=未按下,斷線 FALSE,none', estop_ok: 'NC,TRUE=急停未按下,斷線 FALSE,hardwired', '急停時泵浦停止': '確認', '急停': 'safety_relay' };

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  let dlgMode = 'accept'; const dlgs = [];
  pg.on('dialog', d => { dlgs.push(d.message()); if (dlgMode === 'dismiss') d.dismiss(); else d.accept(); });
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const vis = sel => pg.isVisible(sel);
  const flow = () => pg.evaluate(() => [...document.querySelectorAll('#spflow li')].map(l => l.dataset.k + (l.classList.contains('done') ? '✔' : l.classList.contains('cur') ? '▶' : '')).join(' '));
  const pct = () => pg.evaluate(() => { const e = document.getElementById('sppct'); return e ? e.textContent : ''; });
  const shot = async (name, sel) => {
    await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
    if (sel) { const el = await pg.$(sel); await el.screenshot({ path: S + name }); } else await pg.screenshot({ path: S + name });
  };

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));

  // ---- 1. 頁籤:第一個、Alt+0、空白狀態 ----
  const first = await pg.evaluate(() => [...document.querySelectorAll('#nav button:not(.mcode)')].map(b => b.dataset.t)[0]);
  await pg.keyboard.press('Alt+Digit0');
  ok('E16A-01 「規格」是第一個頁籤,Alt+0 切換', first === 'spec' && await vis('#tab_spec') && !(await vis('#tab_gen'))
    && await pg.getAttribute('#nav button[data-t=spec]', 'aria-current') === 'page', first);
  ok('E16A-02 尚無規格:空白提示、其他卡片隱藏、下載 / 清除停用、流程停在 ① 需求文字', await vis('#spempty') && !(await vis('#spsum')) && !(await vis('#spqcard'))
    && await pg.isDisabled('#spdlbtn') && await pg.isDisabled('#spclrbtn') && (await flow()).startsWith('req▶'), await flow());
  await pg.keyboard.press('Alt+Digit1');
  const backGen = await vis('#tab_gen');
  await pg.keyboard.press('Alt+Digit0');
  ok('E16A-03 Alt+1 仍是「產生」(原有快捷鍵不變)', backGen && await vis('#tab_spec'));

  // ---- 2. 範例需求 → AI 草稿(mock)----
  await pg.click('text=載入範例需求');
  await pg.waitForFunction(() => document.getElementById('spreq').value.length > 50);
  ok('E16A-04 載入範例需求 = examples/spec/cooling_loop.req.txt,流程 ① 完成', (await pg.inputValue('#spreq')).trim() === REQ && (await flow()).startsWith('req✔ draft▶'), await flow());
  await T('set'); await pg.selectOption('#prov', 'mock'); await T('spec');
  await pg.click('#spdraftbtn');
  await pg.waitForFunction(() => /草稿完成|✘/.test(document.getElementById('spst').textContent), null, { timeout: 15000 });
  const st = await pg.innerText('#spst');
  ok('E16A-05 AI 擬出規格草稿:1 個單元、待確認 9 題、改回 TBD 3 項', st.includes('1 個單元') && st.includes('待確認 9 題') && st.includes('改回 TBD 3 項'), st);
  const sum = await pg.innerText('#spsum');
  ok('E16A-06 規劃摘要:單元與功能、I/O 估算、建議 S7-1200 機架、外部輸入、LLM 改回 TBD 清單', sum.includes('TransferPump') && sum.includes('乾轉保護')
    && sum.includes('I/O 估算(含預留 20%)') && sum.includes('CPU 1214C DC/DC/DC') && sum.includes('SM 1231 AI4') && sum.includes('泵浦與管路選型')
    && sum.includes('已改回 TBD(3 項)') && sum.includes('LEVEL_HIGH'), sum.replace(/\n/g, ' | ').slice(0, 300));
  const p0 = await pct();
  const nq = await pg.$$eval('#spqs .spq', x => x.length);
  ok('E16A-07 待確認問題 9 題(未回答 9 / 9)、完整度 < 100%、規格表格 TBD 標示', nq === 9 && (await pg.innerText('#spqn')) === '未回答 9 / 9'
    && /^\d+(\.\d+)?%/.test(p0) && !p0.startsWith('100') && await pg.$$eval('#spview td.tbd', x => x.length) >= 5, `${nq} ${p0}`);
  await pg.evaluate(() => document.getElementById('spsum').scrollIntoView({ block: 'start' }));
  await shot('01_draft_questions.png');

  // ---- 3. 逐題回答 → 帶入回答再整理 ----
  const qs = await pg.evaluate(() => sp.res.questions.map(q => ({ id: q.id, t: q.target ? q.target.name : '' })));
  for (const q of qs.slice(0, 4)) await pg.fill(`#spq_${q.id}`, ANS[q.t]);
  await pg.reload(); await ready();
  ok('E16A-08 重新整理後還原:需求文字、規格草稿、尚未送出的回答', await vis('#tab_spec') && (await pg.inputValue('#spreq')).trim() === REQ
    && await pg.$$eval('#spqs .spq', x => x.length) === 9 && (await pg.inputValue(`#spq_${qs[1].id}`)) === ANS[qs[1].t]);
  for (const q of qs.slice(4)) await pg.fill(`#spq_${q.id}`, ANS[q.t]);
  await pg.click('#sprefbtn');
  await pg.waitForFunction(() => /寫回|✘/.test(document.getElementById('sprefst').textContent), null, { timeout: 15000 });
  const rs = await pg.innerText('#sprefst');
  const applied = await pg.innerText('#spapplied');
  ok('E16A-09 帶入回答:確定性寫回(數值 / 回差 / 秒數 / 極性 / 安全責任)、完整度 → 100%', rs.includes('→ 100%') && applied.includes('LEVEL_HIGH = 85')
    && applied.includes('DRY_RUN_TIMEOUT = 30 s') && applied.includes('estop_ok contact = NC') && applied.includes('急停 responsibility = safety_relay'), rs + ' | ' + applied.split('\n').length);
  ok('E16A-10 回答後:未回答 0 / 9、規格表格沒有 TBD、完整度條滿格、流程到 ⑤ 簽核', (await pg.innerText('#spqn')) === '未回答 0 / 9'
    && await pg.$$eval('#spview td.tbd', x => x.length) === 0 && await pg.$eval('#spcheck .spmeter', e => e.classList.contains('full'))
    && (await flow()).includes('full✔ sign▶'), await flow());
  const tbl = await pg.innerText('#spview');
  ok('E16A-11 規格表格:設定值 85 % / 回差 5、逾時 30、estop_ok NC 斷線 FALSE hardwired、責任 認證安全繼電器', /LEVEL_HIGH\s+85\s+%/.test(tbl) && /LEVEL_LOW\s+20\s+%\s+5/.test(tbl)
    && /DRY_RUN_TIMEOUT\s+30/.test(tbl) && /estop_ok.*NC.*FALSE\s+hardwired/.test(tbl) && tbl.includes('認證安全繼電器'), tbl.replace(/\n/g, ' | ').slice(0, 200));

  // ---- 4. 簽核 → 修改 JSON → 簽核失效 ----
  await pg.fill('#spby', '王工程師'); await pg.fill('#spdate', '2026-12-23');
  await pg.click('#spsignbtn');
  await pg.waitForFunction(() => sp.res && sp.res.check.signoff.state === 'valid');
  const sg = await pg.innerText('#spsignst');
  const hash = await pg.evaluate(() => sp.res.hash);
  ok('E16A-12 簽核:姓名、日期、規格雜湊;流程 ⑤ 完成', sg.includes('王工程師 於 2026-12-23 簽核') && sg.includes(hash) && (await flow()).includes('sign✔'), sg);
  await pg.evaluate(() => document.getElementById('spcheck').scrollIntoView({ block: 'start' }));
  await shot('02_complete_100.png');
  await pg.evaluate(() => document.getElementById('spsign').scrollIntoView({ block: 'center' }));
  await shot('02b_signed.png', '#spsign');
  await pg.click('#spview summary');
  const j = JSON.parse(await pg.inputValue('#spjson'));
  j.units[0].setpoints[0].value = 90;
  await pg.fill('#spjson', JSON.stringify(j, null, 1));
  await pg.click('text=套用 JSON');
  await pg.waitForFunction(() => sp.res && sp.res.check.signoff.state === 'stale');
  ok('E16A-13 修改規格(JSON 編輯)→ 簽核失效(紅字)、完整度仍重新計算', (await pg.innerText('#spsignst')).includes('簽核失效') && /LEVEL_HIGH\s+90/.test(await pg.innerText('#spview')),
    (await pg.innerText('#spsignst')).slice(0, 80));
  await pg.click('#spsignbtn'); await pg.waitForFunction(() => sp.res.check.signoff.state === 'valid');
  dlgs.length = 0;
  await pg.fill(`#spq_${qs[0].id}`, '只有自動模式');
  await pg.click('#sprefbtn');
  await pg.waitForFunction(() => sp.res.check.signoff.state === 'unsigned');
  ok('E16A-14 已簽核的規格再整理:先確認、整理後簽核移除', dlgs.some(m => m.includes('簽核將失效')) && (await pg.innerText('#spsignst')).includes('尚未簽核'), dlgs.join(' / '));

  // ---- 5. 下載 JSON ----
  const [dl] = await Promise.all([pg.waitForEvent('download'), pg.click('#spdlbtn')]);
  const dlp = S + '_download.json'; await dl.saveAs(dlp);
  const got = JSON.parse(fs.readFileSync(dlp, 'utf8')); fs.unlinkSync(dlp);
  ok('E16A-15 下載規格 JSON:檔名 = 單元名稱,內容 = 目前規格', dl.suggestedFilename() === 'TransferPump.spec.json'
    && JSON.stringify(got) === JSON.stringify(await pg.evaluate(() => sp.res.spec)), dl.suggestedFilename());

  // ---- 6. 範例規格(取消 → 不變;確定 → 水塔供水)----
  dlgMode = 'dismiss';
  await pg.selectOption('#spexsel', 'water_tank'); await pg.click('text=載入範例規格');
  await pg.waitForTimeout(300);
  const still = await pg.evaluate(() => sp.res.units[0].name);
  dlgMode = 'accept';
  await pg.click('text=載入範例規格');
  await pg.waitForFunction(() => sp.res && sp.res.units[0].name === 'WaterTank');
  const io = await pg.$$eval('#spview table.spio tr', x => x.length - 1);
  const il = await pg.$$eval('#spview table.spil tr', x => x.length - 1);
  ok('E16A-16 載入範例規格:先確認(取消不變)、水塔供水 9 點 / 互鎖 ' + WT.units[0].interlocks.length + ' 條、完整度 100%、待確認問題已回答(未回答 0 / 1)',
    still === 'TransferPump' && io === WT.units[0].io.length && il === WT.units[0].interlocks.length && (await pct()).startsWith('100%')
    && (await pg.innerText('#spqn')) === '未回答 0 / 1' && (await pg.inputValue('#spq_Q1')).startsWith('-32768'), `${io} ${il} ${await pct()} ${await pg.innerText('#spqn')}`);
  await pg.evaluate(() => document.getElementById('spview').scrollIntoView({ block: 'start' }));
  await shot('03_example_tables.png');

  // ---- 7. 匯入錯誤 JSON、清除 ----
  await pg.setInputFiles('#spfile', { name: 'bad.json', mimeType: 'application/json', buffer: Buffer.from('{"units": []}') });
  await pg.waitForFunction(() => [...document.querySelectorAll('#toasts .toast')].some(t => t.textContent.includes('規格無法載入')));
  ok('E16A-17 匯入結構錯誤的規格:錯誤提示、目前規格不變', await pg.evaluate(() => sp.res.units[0].name) === 'WaterTank');
  await pg.click('#spclrbtn');
  await pg.waitForFunction(() => !sp.res);
  ok('E16A-18 清除:回到空白狀態、需求文字保留、記憶清除', await vis('#spempty') && (await pg.inputValue('#spreq')).trim() === REQ
    && await pg.evaluate(() => JSON.parse(localStorage.getItem('plcst.spec'))) === null);

  // ---- 8. 草稿錯誤(需求空白)、雙頁籤 ----
  await pg.fill('#spreq', ' ');
  await pg.click('#spdraftbtn');
  ok('E16A-19 需求空白不呼叫 LLM(提示)', await vis('#spempty') && (await pg.innerText('#spst')).includes('草稿完成') === false);
  const opt = await pg.$$eval('#tab2sel option', x => x.map(o => o.value));
  ok('E16A-20 雙頁籤右欄可選「規格」', opt[0] === 'spec' && opt.includes('gen'), opt.join(','));

  // ---- 9. 手機版 ----
  const m = await b.newContext({ ...devices['Pixel 7'] });
  const mp = await m.newPage(); mp.on('pageerror', e => errs.push('mobile: ' + String(e)));
  await mp.goto(URL0); await mp.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await mp.click('#nav button[data-t=set]'); await mp.selectOption('#prov', 'mock');
  await mp.click('#nav button[data-t=spec]'); await mp.click('text=載入範例需求');
  await mp.waitForFunction(() => document.getElementById('spreq').value.length > 50);
  await mp.click('#spdraftbtn'); await mp.waitForFunction(() => /草稿完成/.test(document.getElementById('spst').textContent), null, { timeout: 15000 });
  const ow = await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  ok('E16A-21 手機版:草稿與問題可用、頁面沒有水平捲動(表格在框內捲動)', ow && await mp.isVisible('#spqs .spq'));
  await mp.evaluate(() => document.getElementById('spqcard').scrollIntoView({ block: 'start' }));
  await mp.screenshot({ path: S + '04_mobile_questions.png' });
  await m.close();

  ok('E16A-22 沒有頁面錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();
