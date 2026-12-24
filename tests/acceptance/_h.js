// 驗收案例共用的小工具(檔名不符合 aNN_*.js,執行器不會當成案例模組)
const fs = require('fs');
const path = require('path');

const cell = (u, k, i, f) => `#spview [data-u="${u}"]${k ? `[data-k="${k}"][data-i="${i}"]` : ':not([data-k])'}[data-f="${f}"]`;
module.exports = {
  cell,
  // 等最後一次規格編輯檢查完
  synced: t => t.until(() => sp.chk === sp.rev && !sp.t),
  // 左側程式碼欄寬度(%):頁籤內容要看清楚時縮小
  split: (t, p) => t.pg.evaluate(x => setSplit(x), p),
  async spec(t, id, units) {
    await t.tab('spec'); await t.until(() => document.querySelectorAll('#spexsel option').length > 1);
    await t.pg.selectOption('#spexsel', id); await t.pg.click('text=載入範例規格');
    await t.until(n => sp.res && sp.res.units.length === n && sp.chk === sp.rev, 15000, units);
  },
  async code(t, src) { await t.pg.evaluate(s => { document.getElementById('code').value = s; }, src); await t.pg.waitForTimeout(100); },   // 與「開啟檔案」相同的路徑
  // 即時檢查結束(狀態列「檢查 n 錯 / n 警告」對應目前的程式)
  async checked(t) { await t.pg.evaluate(() => chk()); await t.until(() => /檢查 \d+ 錯/.test(document.getElementById('st_chk').textContent)); return (await t.text('#st_chk')).trim(); },
  genDone: (t, ms = 60000) => t.until(() => genCtl === null && document.getElementById('genstop').hidden && /完成|✘|停止|\S/.test(document.getElementById('genst').textContent + document.getElementById('genout').textContent), ms),
  async scenario(t, obj) { await t.tab('test'); await t.pg.evaluate(s => { document.getElementById('scn').value = s; scnFromJson(true); }, typeof obj === 'string' ? obj : JSON.stringify(obj)); },
  async runScenario(t) { await t.pg.evaluate(() => { document.getElementById('tstout').textContent = ''; }); await t.pg.click('#tstbtn'); await t.until(() => /PASS|FAIL|✘|error/i.test(document.getElementById('tstout').textContent), 40000); return t.text('#tstout'); },
  async batch(t, { scan = '10', cycles = '80', dur = '', events = '' }) {
    await t.tab('sim'); await t.pg.evaluate(() => { document.getElementById('batchbox').open = true; document.getElementById('runst').textContent = ''; });
    await t.pg.fill('#scan', scan); await t.pg.fill('#cycles', cycles); await t.pg.fill('#dur', dur); await t.pg.fill('#events', events);
    await t.pg.click('#batchbtn'); await t.until(() => document.getElementById('runst').textContent.trim(), 45000); return (await t.text('#runst')).trim();
  },
  // 波形資料:某個變數在各列的值
  col: (t, name) => t.pg.evaluate(n => { const k = lastWave.columns.findIndex(c => c.toLowerCase() === n.toLowerCase()); return lastWave.rows.map(r => [r[0], r[1], r[k]]); }, name),
  toasts: t => t.pg.evaluate(() => [...document.querySelectorAll('#toasts .toast')].map(x => x.innerText).join(' | ')),
  async download(t, click) { const [d] = await Promise.all([t.pg.waitForEvent('download'), click()]); const f = path.join(t.tmp, d.suggestedFilename()); await d.saveAs(f); return { name: d.suggestedFilename(), path: f, text: () => fs.readFileSync(f, 'utf8'), size: fs.statSync(f).size }; },
  write(t, name, data) { const f = path.join(t.tmp, name); fs.writeFileSync(f, data); return f; },
  csvTags: 'name,type,direction,init,comment,address,contact,active,fail_state,safety\n'
    + 'start_pb,BOOL,IN,,啟動按鈕,%I0.0,NO,按下,,none\nstop_pb,BOOL,IN,,停止按鈕,%I0.1,NC,未按下,FALSE,none\nestop_ok,BOOL,IN,,急停迴路正常,%I0.2,NC,急停未按下,FALSE,backup\n'
    + 'level,INT,IN,,水槽液位原始值,%IW96,,,,\npump_run,BOOL,OUT,,泵浦接觸器,%Q0.0,,,,\nalarm_lamp,BOOL,OUT,,警報燈,%Q0.1,,,,\n',
};
