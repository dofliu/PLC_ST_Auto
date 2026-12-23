// E16b「規格」頁籤第 2 次:規格表格直接編輯(補 TBD → 題目自動結案、改名連動、增刪列、單元合併 / 改名、復原、簽核失效)與
// ⑥「用規格產生」(單一程式、多 POU 工作區、情境骨架、點位表、建議機架、核對程式),以及隱私設定、注入防護、手機版、暗色主題。mock provider,離線。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e16b.js [截圖資料夾]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e16b') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });
const cell = (u, k, i, f) => `#spview [data-u="${u}"]${k ? `[data-k="${k}"][data-i="${i}"]` : ':not([data-k])'}[data-f="${f}"]`;

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  let dlgMode = 'accept'; const dlgs = [];
  pg.on('dialog', d => { dlgs.push(d.message()); if (dlgMode === 'dismiss') d.dismiss(); else d.accept(); });
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: String(d) }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d !== '' ? '  [' + String(d).slice(0, 260) + ']' : '')); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const synced = (p = pg) => p.waitForFunction(() => sp.chk === sp.rev && !sp.t);            // 最後一次編輯已經檢查完
  const idle = () => pg.waitForFunction(() => genCtl === null && /完成|✘|停止/.test(document.getElementById('genst').textContent), null, { timeout: 30000 });
  const flow = () => pg.evaluate(() => [...document.querySelectorAll('#spflow li')].map(l => l.dataset.k + (l.classList.contains('done') ? '✔' : l.classList.contains('cur') ? '▶' : '')).join(' '));
  const txt = sel => pg.evaluate(s => { const e = document.querySelector(s); return e ? e.innerText : ''; }, sel);
  const spec = fn => pg.evaluate(fn);
  const pct = () => txt('#sppct');
  const clean = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  const shot = async (name, top) => { if (top) await pg.evaluate(s => document.querySelector(s).scrollIntoView({ block: 'start' }), top); await pg.waitForTimeout(150); await clean(); await pg.screenshot({ path: S + name }); };
  const setCell = async (u, k, i, f, v, sel) => { if (sel) await pg.selectOption(cell(u, k, i, f), v); else await pg.fill(cell(u, k, i, f), v); };

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));
  await T('set'); await pg.selectOption('#prov', 'mock'); await T('spec');
  await pg.click('text=載入範例需求');
  await pg.waitForFunction(() => document.getElementById('spreq').value.length > 50);
  await pg.click('#spdraftbtn');
  await pg.waitForFunction(() => /草稿完成|✘/.test(document.getElementById('spst').textContent), null, { timeout: 15000 });

  // ---- 1. 檢視 → 編輯 ----
  ok('E16B-01 規格內容預設為檢視;TBD 儲存格是可按的按鈕', await pg.getAttribute('#spmode_v', 'aria-pressed') === 'true'
    && await pg.$$eval('#spview .tbdb', x => x.length) >= 8 && !(await pg.$('#spview input')), await pg.$$eval('#spview .tbdb', x => x.length));
  await shot('01_view_tbd.png', '#spview');
  await pg.click('#spview .tbdb[data-ed="0.setpoints.0.value"]');
  const foc = () => pg.evaluate(() => document.activeElement.getAttribute('aria-label') || document.activeElement.id);
  ok('E16B-02 按下 TBD → 切到編輯模式並聚焦該欄位(LEVEL_HIGH 數值)', await foc() === 'LEVEL_HIGH 數值' && await pg.getAttribute('#spmode_e', 'aria-pressed') === 'true', await foc());

  // ---- 2. 填數值:來源自動設為使用者、題目自動結案、焦點不遺失 ----
  await pg.keyboard.type('8'); await synced(); await pg.keyboard.type('5');
  await synced();
  const f2 = await spec(() => ({ lbl: document.activeElement.getAttribute('aria-label'), val: document.activeElement.value, caret: document.activeElement.selectionStart, row: sp.res.spec.units[0].setpoints[0], src: document.querySelector('#spview [data-k=setpoints][data-i="0"][data-f=source]').value }));
  ok('E16B-03 輸入 85:檢查結果更新時焦點與游標不動,來源自動設為「使用者」', f2.lbl === 'LEVEL_HIGH 數值' && f2.val === '85' && f2.caret === 2 && f2.row.value === 85 && f2.row.source === 'user' && f2.src === 'user', JSON.stringify(f2));
  ok('E16B-04 對應的待確認問題自動結案(未回答 8 / 9,Q2 標示「已由表格填寫」),完整度上升', (await txt('#spqn')) === '未回答 8 / 9'
    && await pg.$eval('#spq_Q2', e => e.closest('.spq').innerText.includes('已由表格填寫')) && parseFloat(await pct()) > 36.1, await pct());
  await pg.fill(cell(0, 'setpoints', 0, 'value'), '85%');
  const bad = await spec(() => { const e = document.querySelector('#spview [data-k=setpoints][data-i="0"][data-f=value]'); return { cls: e.classList.contains('bad'), aria: e.getAttribute('aria-invalid'), msg: document.getElementById('spedst').textContent, v: sp.res.spec.units[0].setpoints[0].value }; });
  ok('E16B-05 不是數字(85%)→ 紅框與說明,不寫入規格(仍是 85)', bad.cls && bad.aria === 'true' && bad.msg.includes('不是數字') && bad.v === 85, JSON.stringify(bad));
  await pg.fill(cell(0, 'setpoints', 0, 'value'), ''); await synced();
  ok('E16B-06 清空數值 → 回到 TBD,題目重新打開(未回答 9 / 9)', (await txt('#spqn')) === '未回答 9 / 9' && await spec(() => sp.res.spec.units[0].setpoints[0].value === 'TBD' && sp.res.spec.units[0].setpoints[0].source === 'tbd'));

  // ---- 3. 待補清單可點 → 跳到欄位 ----
  await pg.evaluate(() => [...document.querySelectorAll('#spisslist li[data-item="io stop_pb"]')].find(l => l.dataset.msg.includes('安全等級')).querySelector('button').click());
  const g1 = await foc();
  await pg.evaluate(() => [...document.querySelectorAll('#spisslist li')].find(l => l.dataset.item === 'setpoint LEVEL_LOW 回差').click());
  const g2 = await foc();
  await pg.evaluate(() => [...document.querySelectorAll('#spisslist li')].find(l => l.dataset.item === 'question Q1').click());
  const g3 = await foc();
  ok('E16B-07 點「完整度」待補項目 → 聚焦對應欄位(安全等級 / 回差 / 題目)', g1 === 'stop_pb 安全等級' && g2 === 'LEVEL_LOW 回差' && g3 === 'spq_Q1', [g1, g2, g3].join(' / '));
  ok('E16B-08 跳到欄位時標題列不會被捲走(只有頁籤內容捲動)', await spec(() => document.scrollingElement.scrollTop === 0 && document.body.scrollTop === 0 && document.querySelector('header').getBoundingClientRect().top === 0));

  // ---- 4. 表格補完其餘 TBD ----
  for (const [k, i, f, v, sel] of [['setpoints', 0, 'value', '85'], ['setpoints', 1, 'value', '20'], ['setpoints', 1, 'hysteresis', '5'], ['timeouts', 0, 'seconds', '30'],
    ['io', 0, 'contact', 'NO', 1], ['io', 0, 'active', '按下'], ['io', 0, 'safety', 'none', 1], ['io', 1, 'contact', 'NC', 1], ['io', 1, 'active', '未按下'], ['io', 1, 'fail_state', 'FALSE', 1], ['io', 1, 'safety', 'none', 1],
    ['io', 2, 'contact', 'NC', 1], ['io', 2, 'active', '急停未按下'], ['io', 2, 'fail_state', 'FALSE', 1], ['io', 2, 'safety', 'hardwired', 1], ['interlocks', 0, 'source', 'user', 1], ['safety_functions', 0, 'responsibility', 'safety_relay', 1]]) await setCell(0, k, i, f, v, sel);
  await synced();
  ok('E16B-09 全部在表格填寫:8 題自動結案,只剩沒有對應欄位的一般問題', (await txt('#spqn')) === '未回答 1 / 9', `${await pct()} ${await txt('#spqn')}`);
  await shot('02_edit_table.png', '#spview');
  await pg.fill('#spq_Q1', '不需要,只有自動'); await pg.click('#sprefbtn');
  await pg.waitForFunction(() => /寫回|✘/.test(document.getElementById('sprefst').textContent));
  ok('E16B-10 一般問題回答後完整度 100%;表格值不變;流程到 ⑤ 簽核', (await pct()).startsWith('100%') && (await flow()).includes('full✔ sign▶')
    && await spec(() => { const u = sp.res.spec.units[0]; return u.setpoints[0].value === 85 && u.setpoints[1].hysteresis === 5 && u.timeouts[0].seconds === 30 && u.io[2].safety === 'hardwired'; }), await txt('#sprefst'));

  // ---- 5. 回答後在表格改值:再整理不會被舊回答蓋回去;看不懂的回答不寫入並說明 ----
  await pg.fill('#spq_Q3', '30 %,回差 5'); await pg.click('#sprefbtn');
  await pg.waitForFunction(() => sp.res.spec.units[0].setpoints[1].value === 30);
  await setCell(0, 'setpoints', 1, 'value', '25'); await synced();
  await pg.fill('#spq_Q4', '45 秒'); await pg.click('#sprefbtn');
  await pg.waitForFunction(() => sp.res.spec.units[0].timeouts[0].seconds === 45);
  ok('E16B-11 表格改過的值(25)不會被先前的回答(30)蓋回去;新的回答(45 秒)有寫入', await spec(() => sp.res.spec.units[0].setpoints[1].value === 25));
  await pg.fill('#spq_Q4', '大約 30 到 60 秒'); await pg.click('#sprefbtn');
  await pg.waitForFunction(() => /未採用/.test(document.getElementById('sprefst').textContent));
  ok('E16B-12 有歧義的回答不寫入(仍是 45),列出未採用的原因', await spec(() => sp.res.spec.units[0].timeouts[0].seconds === 45) && (await txt('#spnotapp')).includes('Q4'), (await txt('#spnotapp')).replace(/\n/g, ' '));

  // ---- 6. 改名連動 ----
  await pg.fill(cell(0, 'io', 2, 'name'), 'estop_healthy'); await pg.press(cell(0, 'io', 2, 'name'), 'Tab');
  await pg.waitForFunction(() => sp.res.spec.units[0].interlocks[0].expr.includes('estop_healthy')); await synced();
  const rn = await spec(() => { const u = sp.res.spec.units[0]; return { ex: u.interlocks[0].expr, io: u.safety_functions[0].io, q: u.open_questions.filter(q => q.target && q.target.name === 'estop_healthy').length, err: sp.res.check.errors, dom: document.querySelector('#spview [data-k=interlocks][data-f=expr]').value }; });
  ok('E16B-13 點位改名:互鎖條件、安全功能、題目一起改名,畫面同步,沒有新的錯誤', rn.ex === 'estop_healthy OR NOT pump_run' && rn.io[0] === 'estop_healthy' && rn.q === 1 && rn.err === 0 && rn.dom === rn.ex, JSON.stringify(rn));
  await pg.fill(cell(0, 'setpoints', 0, 'name'), 'level'); await pg.press(cell(0, 'setpoints', 0, 'name'), 'Tab');
  const dup = await spec(() => ({ n: sp.res.spec.units[0].setpoints[0].name, m: document.getElementById('spedst').textContent }));
  ok('E16B-14 名稱與點位重複 → 紅框說明,不寫入', dup.n === 'LEVEL_HIGH' && await pg.$eval(cell(0, 'setpoints', 0, 'name'), e => e.classList.contains('bad')), JSON.stringify(dup));
  await pg.fill(cell(0, 'setpoints', 0, 'name'), 'LEVEL_HIGH'); await pg.press(cell(0, 'setpoints', 0, 'name'), 'Tab');

  // ---- 7. 新增 / 刪除列、復原、重新規劃機架 ----
  await pg.click('#spview [data-add="0.io"]');
  const fnew = await foc();
  await pg.keyboard.type('fault_lamp'); await pg.keyboard.press('Tab'); await pg.waitForTimeout(50);
  await pg.selectOption(cell(0, 'io', 5, 'direction'), 'OUT'); await synced();
  ok('E16B-15 新增點位:聚焦新列名稱;I/O 估算與建議機架標示「點位已改變」', fnew.includes('名稱') && await pg.isVisible('#spstale') && await spec(() => sp.res.spec.units[0].io.length === 6), fnew);
  await pg.click('#spstale button'); await pg.waitForFunction(() => !sp.res.plan_stale);
  ok('E16B-16 重新規劃機架:新點位配到 %Q 位址、既有位址不變', await spec(() => { const io = sp.res.spec.units[0].io; return /^%Q/.test(io[5].address) && io[0].address === '%I0.0' && sp.res.spec.plan.io_estimate.DQ === 2; }), await spec(() => sp.res.spec.units[0].io[5].address));
  dlgs.length = 0; dlgMode = 'dismiss';
  await pg.click('#spview [data-del="0.setpoints.1"]');           // LEVEL_LOW 沒有被互鎖引用 → 直接刪;estop_healthy 有引用 → 先確認
  await synced();
  const d1 = await spec(() => sp.res.spec.units[0].setpoints.length);
  await pg.click('#spview [data-del="0.io.2"]'); const d2 = await spec(() => sp.res.spec.units[0].io.length);
  dlgMode = 'accept';
  await pg.click('#spundo'); await pg.waitForFunction(() => sp.res.spec.units[0].setpoints.length === 2);
  ok('E16B-17 刪除被引用的點位先確認(取消不刪);一般列直接刪,按「復原」還原(數值 25、回差 5)', d1 === 1 && d2 === 6 && dlgs.some(m => m.includes('estop_healthy 被互鎖 / 安全功能引用 2 處'))
    && await spec(() => sp.res.spec.units[0].setpoints[1].value === 25 && sp.res.spec.units[0].setpoints[1].hysteresis === 5), dlgs.join(' / '));

  // ---- 8. 簽核 → 編輯立即失效(只提示一次)→ 復原 → 簽核恢復有效 ----
  await pg.fill('#spby', '王工程師'); await pg.fill('#spdate', '2026-12-23'); await pg.click('#spsignbtn');
  await pg.waitForFunction(() => sp.res.check.signoff.state === 'valid'); await clean();
  await pg.fill(cell(0, 'io', 0, 'comment'), '啟動按鈕(綠)');
  const st0 = await txt('#spsignst');
  await pg.fill(cell(0, 'io', 0, 'comment'), '啟動按鈕(綠色)'); await synced();
  const nt = await pg.$$eval('#toasts .toast', x => x.filter(t => t.innerText.includes('簽核失效')).length);
  ok('E16B-18 簽核後編輯:立即顯示簽核失效,提示只出現一次', st0.includes('簽核失效') && nt === 1 && await spec(() => sp.res.check.signoff.state === 'stale'), `${st0.slice(0, 40)} toasts=${nt}`);
  await pg.click('#spundo'); await pg.waitForFunction(() => sp.res.check.signoff.state === 'valid');
  ok('E16B-19 復原到簽核時的內容 → 簽核恢復有效', (await txt('#spsignst')).includes('王工程師 於 2026-12-23 簽核'));
  await pg.fill('#spq_Q1', '想改成有手動模式'); dlgs.length = 0; dlgMode = 'dismiss'; await pg.click('#spsignbtn'); await pg.waitForTimeout(200); dlgMode = 'accept';
  ok('E16B-20 有回答還沒「帶入回答再整理」就簽核 → 先提醒題號', dlgs.some(m => m.includes('Q1') && m.includes('還沒按')), dlgs.join(' / '));
  await pg.fill('#spq_Q1', '不需要,只有自動');

  // ---- 9. 用規格產生:單一程式 ----
  await pg.evaluate(() => document.getElementById('spgen').scrollIntoView({ block: 'end' })); await pg.waitForTimeout(150); await clean(); await pg.screenshot({ path: S + '03_generate_card.png' });
  await pg.evaluate(() => { document.getElementById('scn').value = JSON.stringify({ scan_ms: 10, steps: [{ name: 'x', set: { start: true }, ms: 10, expect: {} }] }); scnFromJson(true); });
  dlgs.length = 0;
  await pg.click('#spgenu button[data-g=gen]'); await idle();
  ok('E16B-21 「產生此單元」:先列出會取代的內容(自己改過的情境;預設需求不算),再帶入並開始產生', dlgs.length === 1 && dlgs[0].includes('「測試」頁情境') && !dlgs[0].includes('需求文字'), dlgs.join(' / ').replace(/\n/g, ' '));
  const code = await pg.inputValue('#code');
  ok('E16B-22 產生的程式:檔頭附規格極性 / 安全責任 / 簽核,常數 = 規格數值,時間軸完成', code.includes('estop_healthy(%I0.2):NC 接點,TRUE = 急停未按下') && code.includes('王工程師 2026-12-23 簽核')
    && /LEVEL_HIGH : INT := 85/.test(code) && /DRY_RUN_TIMEOUT : TIME := T#45s/.test(code) && (await txt('#genst')).includes('完成') && await pg.$$eval('#gentl .tl li', x => x.length) >= 2, `${(await txt('#genst')).trim()} / ${(await txt('#gentl')).replace(/\n/g, ' ').slice(0, 160)}`);
  ok('E16B-23 「產生」頁顯示使用中的規格(單元、完整度、簽核、雜湊),Profile 依建議機架改為 siemens-s7-1200', await pg.isChecked('#usespec') && (await txt('#usespecst')).includes('TransferPump · 完整度 100% · ✔ 已簽核')
    && await pg.$eval('#profile', e => e.value) === 'siemens-s7-1200', await txt('#usespecst'));
  ok('E16B-24 點位預覽的說明欄顯示接線極性', (await txt('#tagpv')).includes('[NC; TRUE=急停未按下; 斷線=FALSE; 安全=hardwired]'));
  ok('E16B-25 流程 ⑥ 完成', (await flow()) === 'req✔ draft✔ ans✔ full✔ sign✔ gen✔', await flow());
  await shot('04_generated.png', '#spuse');

  // ---- 10. 情境骨架的「待補」備註 ----
  await T('test');
  const n0 = await pg.$$eval('#scnbody .sctodo', x => x.length);
  await shot('05_scenario_todo.png');
  await pg.click('#scnbody .sctodo button');
  ok('E16B-26 「測試」頁顯示每一步的待補備註,按「已補好」即移除(JSON 同步)', n0 >= 4 && await pg.$$eval('#scnbody .sctodo', x => x.length) === n0 - 1
    && await spec(() => JSON.parse(document.getElementById('scn').value).steps.filter(s => s.todo).length) === n0 - 1, n0);

  // ---- 11. 檢查編輯器程式是否符合規格 ----
  await T('spec');
  await pg.click('#spgenu button[data-g=chk]'); await pg.waitForSelector('#spchkres');
  const c1 = await txt('#spchkres');
  await pg.evaluate(() => { const c = document.getElementById('code'); c.value = c.value.replace('LEVEL_HIGH : INT := 85', 'LEVEL_HIGH : INT := 99'); });
  await pg.click('#spgenu button[data-g=chk]'); await pg.waitForFunction(() => /不一致/.test(document.getElementById('spchkres').textContent));
  const c2 = await txt('#spgenout');
  await pg.click('#spgenout button.iss'); const ln = await spec(() => { const t = document.getElementById('code'); return t.value.slice(t.selectionStart, t.selectionEnd); });
  ok('E16B-27 檢查編輯器程式:一致 → ✔;常數改成 99 → 指出不一致,點問題跳到該行', c1.includes('一致') && c1.includes('✔') && c2.includes('85') && c2.includes('99') && ln.includes('LEVEL_HIGH'), ln.trim());

  // ---- 12. 情境 / 點位表 / 機架 各自送出 ----
  await pg.click('#sprackbtn'); await pg.waitForFunction(() => document.getElementById('tab_sim').classList.contains('on') && rk.res);
  ok('E16B-28 建議機架 → 模擬頁:套用 CPU 1214C + SM 1231 AI4', await spec(() => rk.cfg.cpu === 'CPU 1214C DC/DC/DC' && rk.cfg.slots['2'].model === 'SM 1231 AI4'), await txt('#rkbadge'));

  // ---- 13. 多單元:合併衝突、改名、依單元建立工作區 ----
  await T('spec');
  await pg.click('#spaddunit'); await pg.waitForFunction(() => sp.res.spec.units.length === 2);
  const fu = await spec(() => document.activeElement.dataset.f);
  await pg.fill(cell(1, '', 0, 'uname'), 'AlarmLamp'); await pg.press(cell(1, '', 0, 'uname'), 'Tab');
  await pg.waitForFunction(() => sp.res.spec.units[1].name === 'AlarmLamp');
  for (const [i, nm, ty, dir] of [[0, 'pump_run', 'INT', 'IN'], [1, 'horn', 'BOOL', 'OUT']]) {
    await pg.click('#spview [data-add="1.io"]'); await pg.keyboard.type(nm); await pg.keyboard.press('Tab'); await pg.waitForTimeout(60);
    await pg.fill(cell(1, 'io', i, 'type'), ty); await pg.press(cell(1, 'io', i, 'type'), 'Tab'); await pg.waitForTimeout(60); await pg.selectOption(cell(1, 'io', i, 'direction'), dir); await pg.waitForTimeout(60);
  }
  await synced();
  await pg.selectOption('#spview select[data-merge="1"]', 'TransferPump'); await pg.waitForFunction(() => /衝突/.test(document.getElementById('spedst').textContent));
  const cf = await txt('#spedst');
  ok('E16B-29 新增單元並改名(聚焦單元名稱);合併時同名點位型別衝突 → 不合併,列出衝突內容', fu === 'uname' && cf.includes('pump_run 的型別') && cf.includes('INT') && await spec(() => sp.res.spec.units.length === 2), cf.replace(/\n/g, ' '));
  await pg.evaluate(() => document.querySelectorAll('.spunit.sped')[1].scrollIntoView({ block: 'start' })); await pg.waitForTimeout(150); await clean(); await pg.screenshot({ path: S + '06_merge_conflict.png' });
  await pg.fill(cell(1, 'io', 0, 'type'), 'BOOL'); await pg.press(cell(1, 'io', 0, 'type'), 'Tab'); await synced();
  await pg.fill(cell(1, '', 0, 'description'), '泵浦運轉時鳴笛提醒'); await synced();

  dlgs.length = 0;
  await pg.click('#spwsbtn'); await pg.waitForFunction(() => ws.pous.some(p => p.name === 'FB_AlarmLamp') && document.getElementById('tab_gen').classList.contains('on'));
  const w0 = await spec(() => ws.pous.map(p => [p.name, p.unit, p.src, p.kind]));
  ok('E16B-30 依單元建立工作區:每個單元一個 FB(由 LLM 產生)、主程式為自動接線程式;未簽核與會取代的內容先確認', JSON.stringify(w0) === JSON.stringify([['FB_TransferPump', 'TransferPump', 'llm', 'fb'], ['FB_AlarmLamp', 'AlarmLamp', 'llm', 'fb'], ['Main', '', 'code', 'program']])
    && dlgs.length === 1 && dlgs[0].includes('簽核已失效') && dlgs[0].includes('點位表'), JSON.stringify(w0) + dlgs.join('/').replace(/\n/g, ' '));
  const main = await spec(() => ws.pous[2].code);
  ok('E16B-31 主程式:每個 FB 一個實例、同名接線(pump_run 由 TransferPump 傳給 AlarmLamp)', /FB_TransferPump/.test(main) && /pump_run := pump_run/.test(main) && /horn => horn|horn := /.test(main), main.split('\n').filter(l => /u_|=>/.test(l)).join(' ').slice(0, 200));
  await pg.click('#genbtn'); await idle();
  const wd = await spec(() => ({ st: ws.pous.map(p => p.st), g: document.getElementById('genst').textContent, m: document.getElementById('wsmerge').innerText, iss: ws.pous.map(p => p.res && p.res.issues ? p.res.issues.filter(i => i.severity === 'error').map(i => i.msg) : p.res) }));
  ok('E16B-32 逐一產生 / 驗證:FB 帶單元規格(互鎖不變式、常數核對)全部通過 → 合併,流程 ⑥ 完成', wd.st.every(s => s === 'ok') && wd.g.includes('工作區完成') && (await flow()).endsWith('gen✔'), wd.g + JSON.stringify(wd.iss));
  ok('E16B-33 合併後的程式:檔頭附規格極性與簽核狀態,兩個 FB 與主程式都在', await spec(() => { const c = document.getElementById('code').value; return c.includes('control spec TransferPump') && c.includes('簽核已失效') && /FUNCTION_BLOCK FB_AlarmLamp/.test(c) && /PROGRAM Main/.test(c); }));
  await pg.click('#wstabs button[data-i="0"]');
  ok('E16B-34 POU 分頁顯示對應的規格單元', await pg.isVisible('#wsunit') && await pg.$eval('#wsunit', e => e.value) === 'TransferPump');
  await shot('07_workspace.png', '#wsbox');
  await T('spec'); await clean();
  await setCell(0, 'setpoints', 0, 'value', '90'); await synced();
  ok('E16B-35 規格改變(85 → 90)→ 工作區 POU 需重新驗證、流程 ⑥ 取消', await spec(() => ws.pous.every(p => p.st === 'none')) && !(await flow()).endsWith('gen✔') && (await txt('#toasts')).includes('需要重新驗證'), await flow());

  // ---- 14. 規格有錯誤 → 不可產生 ----
  await setCell(0, 'interlocks', 0, 'expr', 'estop_healthy OR NOT no_such_point'); await synced();
  const e1 = await spec(() => ({ gen: document.querySelector('#spgenu button[data-g=gen]').disabled, ws: document.getElementById('spwsbtn').disabled, mark: document.querySelector('#spview [data-k=interlocks][data-f=expr]').classList.contains('sv-er'), t: document.querySelector('#spview [data-k=interlocks][data-f=expr]').title }));
  await T('gen'); await pg.click('#genbtn'); await pg.waitForFunction(() => /控制規格有/.test(document.getElementById('genout').textContent));
  ok('E16B-36 互鎖引用不存在的點位:儲存格紅框、產生按鈕停用;「產生」頁也會擋下(未呼叫 LLM)', e1.gen && e1.ws && e1.mark && e1.t.includes('no_such_point') && (await txt('#genout')).includes('未呼叫 LLM'), e1.t);
  await T('spec'); await setCell(0, 'interlocks', 0, 'expr', 'estop_healthy OR NOT pump_run'); await synced();

  // ---- 14b. 載入別的範例 → 不可沿用目前的規格 ----
  const wsKeep = await spec(() => JSON.stringify(ws.pous.map(p => ({ kind: p.kind, name: p.name, o: { src: p.src, req: p.req, code: p.code, scn: p.scn, unit: p.unit } }))));
  await T('gen'); await pg.selectOption('#wsexsel', 'tank'); await pg.click('#wsexbtn'); await pg.waitForFunction(() => ws.pous.some(p => p.name === 'FB_Valve'));
  ok('E16B-36b 載入工作區範例 → 自動取消「使用控制規格」(不把不相干的規格送給 LLM)', !(await pg.isChecked('#usespec')) && (await txt('#usespecst')).includes('未使用') && !(await pg.isVisible('#wsunit')), await txt('#usespecst'));
  await pg.evaluate(k => { ws.pous = JSON.parse(k).map(p => wsNew(p.kind, p.name, p.o)); ws.cur = 0; wsRender(); wsSave(); }, wsKeep); await pg.check('#usespec'); await pg.waitForTimeout(350); await T('spec');

  // ---- 15. 重新整理還原;取消「記住程式碼草稿」→ 規格、需求、回答都不保存 ----
  await pg.reload(); await ready(); await pg.waitForFunction(() => sp.res && sp.use);
  ok('E16B-37 重新整理後還原:規格(含表格修改)、使用控制規格、工作區的單元對應', await spec(() => sp.res.spec.units[0].setpoints[0].value === 90 && document.getElementById('usespec').checked && ws.pous[0].unit === 'TransferPump'));
  await T('set'); await pg.uncheck('#keepcode');
  const keys = await spec(() => Object.keys(localStorage).filter(k => /^plcst\.spec(req|ans|use|gen)?$/.test(k)));
  await T('spec'); await pg.fill('#spreq', '機密需求文字');
  const keys2 = await spec(() => Object.keys(localStorage).filter(k => (localStorage.getItem(k) || '').includes('機密需求') || /^plcst\.spec(req|ans|use|gen)?$/.test(k)));
  await pg.reload(); await ready(); await pg.waitForTimeout(300);
  ok('E16B-38 取消「記住程式碼草稿」:規格 / 需求 / 回答立即清掉且不再寫入,重新整理後空白', keys.length === 0 && keys2.length === 0 && await pg.isVisible('#spempty') && (await pg.inputValue('#spreq')) === '', keys.concat(keys2).join(','));
  await T('set'); await pg.check('#keepcode'); await T('spec');

  // ---- 16. 匯入的規格含 HTML / 引號 → 當文字顯示,不執行 ----
  const X = '"><img src=x onerror="window.__xss=1">\'';
  const evil = { project: X, units: [{ name: 'U1', description: X, functions: [X], io: [{ name: 'a', type: 'BOOL', direction: 'IN', active: X, comment: X }], setpoints: [{ name: 'S1', value: 1, unit: X, source: 'user', comment: X }], timeouts: [], sequences: [{ name: X, steps: [X] }],
    interlocks: [{ name: X, expr: 'a', source: 'user' }], safety_functions: [{ name: X, responsibility: 'tbd', io: ['a'], description: X }], open_questions: [{ id: 'Q1', question: X, answer: X }] }],
  plan: { spare_percent: X, io_estimate: { DI: X, DQ: 0, AI: 0, AQ: 0 }, io_with_spare: { DI: X }, rack: { cpu: X, slots: { [X]: X } }, rack_totals: { DI: X }, rack_notes: [X], external_inputs: [X] }, draft: { round: X, provider: X, model: X, reverted: [], not_applied: [{ id: 'Q1', msg: X }] } };
  await pg.setInputFiles('#spfile', { name: 'evil.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(evil)) });
  await pg.waitForFunction(() => sp.res && sp.res.units[0].name === 'U1'); await pg.waitForTimeout(150);
  await pg.click('#spmode_e'); await pg.waitForTimeout(250);
  const inj = await spec(() => ({ x: window.__xss, img: document.querySelectorAll('#tab_spec img,#tab_gen img').length, v: document.querySelector('#spview [data-k=io][data-f=active]').value }));
  ok('E16B-39 匯入含 HTML 的規格:檢視與編輯都當文字顯示,不執行', inj.x === undefined && inj.img === 0 && inj.v === X, JSON.stringify(inj));

  // ---- 17. 暗色主題與手機版 ----
  await pg.selectOption('#spexsel', 'water_tank'); await pg.click('text=載入範例規格'); await pg.waitForFunction(() => sp.res.units[0].name === 'WaterTank');
  await pg.click('#spmode_e'); await pg.evaluate(() => setTheme('dark')); await shot('08_edit_dark.png', '#spview'); await pg.evaluate(() => setTheme('auto'));
  const mctx = await b.newContext({ ...devices['iPhone 13'] }); const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push('m:' + e)); mp.on('dialog', d => d.accept());
  await mp.goto(URL0); await ready(mp); await mp.click('#nav button[data-t=spec]'); await mp.waitForFunction(() => document.querySelectorAll('#spexsel option').length > 0);
  await mp.selectOption('#spexsel', 'water_tank'); await mp.click('text=載入範例規格'); await mp.waitForFunction(() => sp.res);
  await mp.click('#spmode_e'); await mp.waitForTimeout(200);
  const mo = await mp.evaluate(() => ({ w: document.documentElement.scrollWidth, c: document.documentElement.clientWidth, t: document.getElementById('tabpane').scrollWidth - document.getElementById('tabpane').clientWidth }));
  await mp.evaluate(() => document.querySelector('.spunit.sped').scrollIntoView({ block: 'start' })); await mp.waitForTimeout(150); await mp.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await mp.screenshot({ path: S + '09_mobile_edit.png' });
  ok('E16B-40 手機版:編輯表格在框內捲動,頁面沒有水平捲動', mo.w <= mo.c + 1 && mo.t <= 1, JSON.stringify(mo));

  ok('E16B-41 沒有頁面錯誤', errs.length === 0, errs.join(' | '));
  const fail = res.filter(r => !r.pass).length;
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  await b.close();
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('ERROR', e); process.exit(2); });
