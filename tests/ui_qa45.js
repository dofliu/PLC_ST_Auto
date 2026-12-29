// F2h QA4 + QA5 UI 測試:「匯出」頁顯示目前的程式對情境測試的狀態(還沒測、過期、未通過、通過…,都不阻擋匯出);
// LLM 服務忙碌(HTTP 429 / 5xx)自動重試時,時間軸看得到在等什麼、每一輪重試幾次,按「停止」後不再送出。
// LLM 以本機假 OpenAI 相容端點取代(結果固定、不需金鑰)。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_qa45.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/qa45') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const STUB_PORT = +(process.env.STUB_PORT || 8823);
fs.mkdirSync(S, { recursive: true });
const read = f => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');

// 滅菌程式(自行撰寫的最小範例):門關著就開始計時 —— 沒有按啟動也會顯示「滅菌完成」。靜態檢查 0 錯誤,只有情境看得出來
const STER = `PROGRAM Sterilizer
VAR_INPUT start_pb, door_closed : BOOL; END_VAR
VAR_OUTPUT steam_valve, done_lamp : BOOL; END_VAR
VAR running : BOOL; hold : TON; END_VAR
IF start_pb AND door_closed THEN running := TRUE; END_IF;
IF NOT door_closed THEN running := FALSE; END_IF;
hold(IN := door_closed, PT := T#500ms);
steam_valve := running AND NOT hold.Q;
done_lamp := hold.Q;
END_PROGRAM
`;
const GOOD = STER.replace('hold(IN := door_closed,', 'hold(IN := running,');
const SCN = { scan_ms: 100, steps: [
  { name: '只關門,不按啟動', set: { door_closed: true }, ms: 1000, expect: { done_lamp: false, steam_valve: false } },
  { name: '按啟動', set: { start_pb: true }, ms: 200, expect: { steam_valve: true } },
  { name: '時間到', set: { start_pb: false }, ms: 600, expect: { done_lamp: true, steam_valve: false } }] };

let script = [], hits = 0;
const stub = http.createServer((req, res) => {
  req.on('data', () => {}); req.on('end', () => {
    const r = script[Math.min(hits++, script.length - 1)];
    const body = typeof r === 'string' ? { choices: [{ message: { content: '```st\n' + r + '\n```' }, finish_reason: 'stop' }], usage: { prompt_tokens: 800, completion_tokens: 300 } } : { error: { message: r.msg } };
    res.writeHead(typeof r === 'string' ? 200 : r.code, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(body));
  });
});

(async () => {
  await new Promise(r => stub.listen(STUB_PORT, '127.0.0.1', r));
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
  const pg = await ctx.newPage(); pg.setDefaultTimeout(10000);
  const errs = []; pg.on('pageerror', e => errs.push(String(e))); pg.on('dialog', d => d.accept());
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + String(d).replace(/\s+/g, ' ').slice(0, 260) + ']' : '')); };
  const shot = async f => { await pg.waitForTimeout(250); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const clear = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  const toasts = () => pg.evaluate(() => [...document.querySelectorAll('#toasts .toast')].map(t => t.textContent).join(' | '));
  const setCode = c => pg.evaluate(c => { document.getElementById('code').value = c; }, c);
  const setScn = j => pg.setInputFiles('#scnfile', { name: 's.json', mimeType: 'application/json', buffer: Buffer.from(typeof j === 'string' ? j : JSON.stringify(j)) });
  const st = () => pg.evaluate(() => { const e = document.getElementById('expscn'); return { st: e.hidden ? '' : e.dataset.st, cls: e.className, t: e.innerText.replace(/\s+/g, ' '), pill: document.getElementById('st_tst').textContent }; });
  const until = v => pg.waitForFunction(v => { const e = document.getElementById('expscn'); return !e.hidden && e.dataset.st === v; }, v, { timeout: 8000 }).catch(() => {}).then(st);
  const cards = () => pg.waitForFunction(() => document.querySelectorAll('#expcards .xcard').length === 6);
  const download = async () => { await clear(); const [d] = await Promise.all([pg.waitForEvent('download'), pg.click('.xcard[data-fmt=scl] .xdl')]);
    await pg.waitForFunction(() => /已匯出/.test(document.getElementById('toasts').textContent)); await pg.waitForTimeout(400); return [d.suggestedFilename(), await toasts()]; };
  const fresh = async () => { await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} }); await pg.reload(); await ready(); };
  await pg.goto(URL0); await ready(); await fresh();

  // 產生 / 工作區直接採用的結論,要和實際再跑一次情境相同
  const again = async () => { const a = (await st()).st; await pg.evaluate(() => tst()); const b = (await st()).st, by = (await st()).t; return [a === b && !/產生時|工作區驗證時/.test(by), `${a} / ${b}`]; };

  // ---- QA4:四種狀態 ----
  await setCode(STER); await T('test'); await setScn(SCN); await T('exp'); await cards();
  let s = await until('none');
  ok('QA4UI-01 還沒測:匯出頁提醒,附「執行情境」按鈕', s.st === 'none' && s.cls.includes('wn') && /還沒有情境測試結果/.test(s.t) && await pg.isVisible('[data-scnrun]'), s.t);
  await shot('01_export_not_tested.png');
  let d = await download();
  ok('QA4UI-02 不阻擋:照樣下載,並以提示說明還沒有測試結果', d[0] === 'program.scl' && /上機前提醒:還沒有情境測試結果/.test(d[1]), d[1]);

  await pg.click('[data-scnrun]'); s = await until('fail');
  ok('QA4UI-03 直接在匯出頁執行 → 未通過:紅色、寫出第一項不符(門關著沒按啟動就「完成」)', s.st === 'fail' && s.cls.includes(' er') && /第一項:步驟「只關門,不按啟動」的 done_lamp 預期 FALSE,實際 TRUE/.test(s.t), s.t);
  ok('QA4UI-04 靜態檢查 0 錯誤、每種格式仍可匯出(只有情境看得出問題)', await pg.isHidden('#expnote') && (await pg.$$('.xcard.ok .xdl:not([disabled])')).length === 6);
  d = await download();
  ok('QA4UI-05 未通過時仍可下載,提示寫出項數', d[0] === 'program.scl' && /情境測試未通過\(\d+ 項不符\)/.test(d[1]), d[1]);
  await clear(); await shot('02_export_failed.png');
  await pg.click('#expscn .acts button:has-text("看「測試」頁")');
  ok('QA4UI-06 「看「測試」頁」切到測試頁,看得到失敗的步驟', await pg.isVisible('#tab_test') && /只關門,不按啟動/.test(await pg.innerText('#tstout')));

  await T('exp'); await setCode(GOOD); s = await until('stale');
  ok('QA4UI-07 改了程式 → 過期,說明改了什麼、上次的結果', s.st === 'stale' && /上次未通過之後改過程式/.test(s.t) && /已過期/.test(s.pill), s.t);
  await cards(); await shot('03_export_stale.png');
  await pg.click('[data-scnrun]'); s = await until('ok');
  ok('QA4UI-08 修好再測 → 通過:綠色一行,沒有按鈕', s.st === 'ok' && s.cls.includes(' ok') && /情境測試通過 3 步/.test(s.t) && !(await pg.$('#expscn button')), s.t);
  d = await download();
  ok('QA4UI-09 通過後下載不再提醒情境', d[0] === 'program.scl' && !/情境/.test(d[1]), d[1]);
  await clear(); await shot('04_export_passed.png');

  // ---- 過期的判斷 ----
  await setCode(GOOD + '\n'); const a1 = await st(); await setCode(GOOD); const a2 = await st();
  ok('QA4UI-10 改了又改回原樣 → 結果仍然有效,狀態列一起恢復', a1.st === 'stale' && a2.st === 'ok' && /PASS 3\/3/.test(a2.pill), a1.pill + ' → ' + a2.pill);
  await pg.selectOption('#profile', 'rockwell'); const p1 = await st(); await pg.selectOption('#profile', 'iec'); const p2 = await st();
  ok('QA4UI-11 換廠牌 Profile → 過期(溢位等行為不同);換回來恢復', p1.st === 'stale' && /廠牌 Profile/.test(p1.t) && /已過期/.test(p1.pill) && p2.st === 'ok', p1.t);
  await T('test'); await pg.click('#scnmode_j'); await pg.click('#scnmode_t'); const m1 = await st();
  ok('QA4UI-12 切換表格 / JSON 模式只是換寫法 → 不算過期', m1.st === 'ok', m1.st);
  await pg.click('#scnbody button[data-act=del][data-i="2"]'); const r1 = await st();
  ok('QA4UI-13 刪掉一個步驟 → 過期,狀態列不再顯示 PASS', r1.st === 'stale' && /改過情境/.test(r1.t) && /已過期/.test(r1.pill), r1.pill);
  await setScn({ steps: [{ set: { door_closed: true }, cycles: 5 }] }); await pg.click('#tstbtn'); s = await until('empty');
  ok('QA4UI-14 情境沒有任何預期值 → 不算通過,說明「一定會通過」', s.st === 'empty' && s.cls.includes('wn') && /沒有檢查任何輸出/.test(s.t) && await pg.evaluate(() => document.getElementById('st_tst').classList.contains('wn')), s.t);
  // 有寫不變式,但沒有步驟 / 等待 0 → 一個掃描週期都沒跑,連 FALSE 都會「通過」(PR #132 審查)
  const nochk = []; for (const j of [{ invariants: ['FALSE'], steps: [] }, { invariants: ['FALSE'], steps: [{ cycles: 0 }] }, { steps: [{ ms: 0, invariants: ['FALSE'] }] }]) { await pg.evaluate(async j => { document.getElementById('scn').value = JSON.stringify(j); scnFromJson(true); await tst(); }, j); nochk.push([(await st()).st, /^PASS/.test(await pg.evaluate(() => document.getElementById('tstout').textContent))].join()); }
  await pg.evaluate(async () => { document.getElementById('scn').value = '{"invariants":["done_lamp OR NOT done_lamp"],"steps":[{"ms":100}]}'; scnFromJson(true); await tst(); }); nochk.push((await st()).st);
  ok('QA4UI-23 不變式一次都沒檢查到 → 同樣不算通過;有掃描週期才算', nochk.join(' ') === 'empty,true empty,true empty,true ok', nochk.join(' '));
  await setScn(read('examples/motor_scenario.json')); await pg.click('#tstbtn'); s = await until('err');
  ok('QA4UI-15 別的程式的情境 → 無法執行,提示要換情境', s.st === 'err' && /unknown variable/.test(s.t) && /別的程式/.test(s.t), s.t);
  await setScn(SCN); await pg.click('#tstbtn'); await until('ok');
  await pg.reload(); await ready(); await T('exp'); s = await until('none');
  ok('QA4UI-16 重新整理後程式草稿還在,但結果沒有保留 → 顯示「還沒有」', /door_closed/.test(await pg.inputValue('#code')) && s.st === 'none', s.t);
  await setCode(''); await pg.waitForFunction(() => document.getElementById('expscn').hidden);
  ok('QA4UI-17 編輯器沒有程式 → 不顯示情境狀態', (await st()).st === '');

  // 別人給的情境檔:步驟名稱、預期值含 HTML → 匯出頁的提醒以文字顯示
  const evil = '<img src=x onerror="window.__hit=1">';
  await pg.evaluate(async e => { document.getElementById('code').value = 'PROGRAM P\nVAR_INPUT s : STRING(200); END_VAR\nVAR_OUTPUT q : STRING(200); END_VAR\nq := s;\nEND_PROGRAM\n'; document.getElementById('scn').value = JSON.stringify({ steps: [{ name: e, set: { s: e }, cycles: 1, expect: { q: e + '!' } }] }); scnFromJson(true); await tst(); }, evil); await pg.waitForTimeout(200);
  const h = await pg.evaluate(() => [window.__hit, document.querySelectorAll('#expscn img').length, document.getElementById('expscn').textContent.includes('<img src=x')]);
  ok('QA4UI-25 情境檔的步驟名稱、預期值含 HTML:以文字顯示,不會執行', !h[0] && h[1] === 0 && h[2], JSON.stringify(h));

  // 工程值只寫在設備回授規則裡:改機架量程會改變結果 → 過期(PR #132 審查);沒有工程值的情境不受機架影響
  const rack = hi => pg.evaluate(hi => rkSetCfg({ catalog: 's7_1200', cpu: { model: 'CPU 1214C DC/DC/DC', analog: { 'AI.0': { range: '0-10V', scale: [0, hi], unit: '%' } } }, sb: null, slots: {} }), hi);
  const AIP = 'PROGRAM P\nVAR level AT %IW64 : INT; END_VAR\nVAR_INPUT go : BOOL; END_VAR\nVAR_OUTPUT high : BOOL; END_VAR\nhigh := level > 10000;\nEND_PROGRAM\n';
  const rkrun = async j => { await rack(100); await pg.evaluate(async ([c, j]) => { document.getElementById('code').value = c; document.getElementById('scn').value = JSON.stringify(j); scnFromJson(true); await tst(); }, [AIP, j]); const a = (await st()).st; await rack(200); return [a, await st()]; };
  await pg.selectOption('#profile', 'siemens-s7-1200');
  const k1 = await rkrun({ feedback: [{ when: 'go', target: 'level', value: { eng: 50 }, off_value: 0 }], steps: [{ set: { go: true }, cycles: 3, expect: { high: true } }] });
  await pg.evaluate(() => tst()); const k1b = (await st()).st;
  const k2 = await rkrun({ steps: [{ set: { level: 12000 }, cycles: 1, expect: { high: true } }] });
  ok('QA4UI-24 回授規則用工程值:改機架量程 → 過期(重跑確實變成未通過);沒有工程值時不受影響', k1[0] === 'ok' && k1[1].st === 'stale' && /機架組態/.test(k1[1].t) && k1b === 'fail' && k2[0] === 'ok' && k2[1].st === 'ok', [k1[0], k1[1].st, k1b, k2[0], k2[1].st].join(' '));
  await pg.evaluate(() => rackClear(true)); await pg.selectOption('#profile', 'iec');

  // ---- QA5:自動重試 + 產生時驗證過的情境直接採用 ----
  await T('set'); await pg.selectOption('#prov', 'openai'); await pg.fill('#model', 'stub-model'); await pg.fill('#key', 'sk-stub-0123456789'); await pg.fill('#base', `http://127.0.0.1:${STUB_PORT}/v1`); await pg.fill('#rounds', '2');
  await T('gen'); await pg.fill('#req', '滅菌鍋:start_pb 啟動、door_closed 門關閉;steam_valve 進蒸汽 0.5 秒後 done_lamp 亮。'); await pg.fill('#tags', '');
  if (!(await pg.isChecked('#usescn'))) await pg.check('#usescn');
  await pg.evaluate(j => { document.getElementById('scn').value = JSON.stringify(j); scnFromJson(true); }, SCN);
  hits = 0; script = [{ code: 429, msg: 'Rate limit reached, slow down' }, STER, { code: 503, msg: 'overloaded' }, GOOD];
  await pg.click('#genbtn'); await pg.waitForSelector('#tlretry', { timeout: 8000 });
  let t = await pg.innerText('#gentl li.pend');
  ok('QA5UI-01 服務忙碌:時間軸說明在等什麼、第幾次', /服務忙碌\(HTTP 429\),約 \d 秒後自動重試\(1\/3\)/.test(t) && /Rate limit/.test(await pg.getAttribute('#tlretry', 'title')), t);
  await pg.locator('#gentl').scrollIntoViewIfNeeded(); await shot('05_retry_waiting.png');
  await pg.waitForFunction(() => /^ 完成/.test(document.getElementById('genst').textContent), null, { timeout: 20000 });
  t = await pg.$$eval('#gentl li', l => l.map(x => (x.querySelector('[data-retries]') || { textContent: '-' }).textContent.trim()));
  ok('QA5UI-02 完成後每一輪標示重試次數,內容和沒有重試時相同', t.length === 2 && t.every(x => /自動重試 1 次/.test(x)) && hits === 4 && (await pg.inputValue('#code')).trim() === GOOD.trim(), t.join(' / '));
  ok('QA5UI-03 滑過看得到每次的 HTTP 狀態與等待秒數', /HTTP 503,等 [\d.]+ 秒/.test(await pg.locator('[data-retries]').nth(1).getAttribute('title')));
  await clear(); await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'center' })); await shot('06_retry_done.png');
  await T('exp'); s = await until('ok');
  ok('QA4UI-18 產生時已用同一份情境驗證 → 匯出頁直接顯示通過(註明是產生時)', s.st === 'ok' && /產生時測試/.test(s.t) && /情境通過\(產生時\)/.test(s.pill), s.t);
  const g1 = await again();
  await T('gen'); hits = 0; script = [STER]; await pg.evaluate(() => { document.getElementById('rounds').value = '0'; }); await pg.click('#genbtn'); await pg.waitForFunction(() => /^ 完成/.test(document.getElementById('genst').textContent), null, { timeout: 20000 });
  await T('exp'); s = await until('fail');
  ok('QA4UI-19 產生後情境仍未通過 → 匯出頁顯示未通過與第一項', s.st === 'fail' && /done_lamp 預期 FALSE,實際 TRUE/.test(s.t), s.t);
  const g2 = await again();

  await T('gen'); hits = 0; script = [{ code: 503, msg: 'overloaded' }]; await pg.click('#genbtn'); await pg.waitForSelector('#tlretry', { timeout: 8000 }); await pg.click('#genstop');
  await pg.waitForFunction(() => /已停止/.test(document.getElementById('genst').textContent)); await pg.waitForTimeout(3200);
  ok('QA5UI-04 等待期間按「停止」→ 不再送出(只有第一次呼叫)', hits === 1, `呼叫 ${hits} 次`);
  hits = 0; script = [{ code: 429, msg: 'Your prepayment credits are depleted.' }]; const t0 = Date.now(); await pg.click('#genbtn'); await pg.waitForFunction(() => /credits are depleted/.test(document.getElementById('genout').textContent), null, { timeout: 8000 });
  ok('QA5UI-05 額度用完也是 429,但重送沒有用 → 立刻顯示原因', hits === 1 && Date.now() - t0 < 1800, `呼叫 ${hits} 次、${Date.now() - t0} ms`);

  // ---- 工作區、雙欄、手機 ----
  await fresh(); await T('gen'); await pg.evaluate(() => wsMode(true)); await pg.selectOption('#wsexsel', 'tank'); await pg.click('#wsexbtn'); await pg.waitForFunction(() => ws.pous.length > 1, null, { timeout: 8000 });
  await pg.click('#genbtn'); await pg.waitForFunction(() => /工作區完成|未通過|合併失敗/.test(document.getElementById('genst').textContent), null, { timeout: 30000 });
  await T('exp'); s = await until('ok');
  ok('QA4UI-20 多 POU 工作區逐一驗證並合併後 → 匯出頁直接顯示整合情境通過', s.st === 'ok' && /工作區驗證時測試/.test(s.t), s.t + ' / ' + await pg.evaluate(() => document.getElementById('genst').textContent));
  const g3 = await again(); ok('QA4UI-22 直接採用的結論(產生通過、產生未通過、工作區)和再跑一次情境相同', g1[0] && g2[0] && g3[0], [g1, g2, g3].map(x => x[1]).join('、'));
  await clear(); await pg.setViewportSize({ width: 390, height: 844 }); await setCode(STER); await T('exp'); await until('stale');
  const w = await pg.evaluate(() => ({ over: document.documentElement.scrollWidth - innerWidth, r: document.getElementById('expscn').getBoundingClientRect().right, h: [...document.querySelectorAll('#expscn button')].map(x => x.getBoundingClientRect().right) }));
  ok('QA4UI-21 手機寬度:提醒與按鈕都在畫面內', w.over <= 0 && w.r <= 390 && w.h.length === 2 && w.h.every(x => x <= 390), JSON.stringify(w));
  await shot('07_mobile.png');
  ok('QA45UI-99 沒有 JavaScript 錯誤', !errs.length, errs.join(' | '));
  await b.close(); stub.close();
  const np = res.filter(r => r.pass).length; fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1)); console.log(`${np}/${res.length} PASS`); process.exit(np === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });
