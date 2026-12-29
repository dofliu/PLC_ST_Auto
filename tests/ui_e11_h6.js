// E11 H6 UI 測試:S7-1200 機型與模組整合驗收(H1–H5 串起來;使用手冊第 9 章「選擇機型與模組」的操作流程)。
// 非示範機架從下拉選單建立:CPU 1215C DC/DC/DC + 訊號板 SB 1231 AI1 + 插槽 2 SM 1223 DI8/DQ8(examples/rack/mixer_1215c/ 加熱攪拌槽)→
// Profile 一鍵切換 → 上傳點位表(故意寫錯的:交叉檢查四種錯誤、徽章警告、點行號跳到點位表;正確的)→ 載入程式(綁定 11 個通道)→
// 通道表改訊號板量程、貼上組態 JSON(工程值)→ 互動模擬(CPU 內建 / 訊號板類比輸入模擬列、SM 1223 輸入輸出燈、CPU 內建 AQ 讀值、
// 流量計下溢 → 停機警報)→ 情境(量程寫在檔案 / 由機架取得)→「產生」頁 TIA 標籤表依機架(類比註解、沒有位址的 BOOL 配置到 CPU 內建通道)→
// 「匯出」頁位址依機架 → 下載 rack.json 給指令列 hw sheet → IEC 定址的點位表與程式 → 手機。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e11_h6.js [截圖資料夾]
const { chromium, devices } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e11_h6') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
const EX = path.join(ROOT, 'examples', 'rack', 'mixer_1215c') + '/';
fs.mkdirSync(S, { recursive: true });
const rd = f => fs.readFileSync(EX + f, 'utf8');
const RACK = rd('rack.json'), CSV = rd('mixer.csv'), ST = rd('mixer.st');
// S7 位元組定址 → IEC 定址(%I0.0 → %IX0.0、%IW80 → %IW40),同 tests/test_e11_h6.py 的 to_iec()
const toIec = t => t.replace(/%([IQ])(\d+)\.(\d+)/g, '%$1X$2.$3').replace(/%([IQ])W(\d+)/g, (m, a, n) => `%${a}W${Math.floor(+n / 2)}`);
const stripBool = t => t.split('\n').map((l, i) => { const c = l.split(','); if (i && c[1] === 'BOOL') c[c.length - 1] = ''; return c.join(','); }).join('\n');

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
  const led = ch => `#rkstage .rkled[data-ch="${ch}"]`;
  const inView = async (sel, p = pg) => { await p.$eval(sel, e => e.scrollIntoView({ block: 'center', inline: 'nearest' })); await p.waitForTimeout(120); };
  const clickLed = async (ch, p = pg) => { await clearToasts(p); await inView(led(ch), p); await p.click(led(ch), { force: true }); };
  const step = async (p = pg) => { await p.click('#sim_step'); await p.waitForFunction(() => !sim.busy); await p.waitForTimeout(60); };
  const tipOf = async (sel, p = pg) => { await inView(sel, p); await p.mouse.move(2, 2); await p.hover(sel, { force: true }); await p.waitForFunction("!document.getElementById('rktip').hidden"); return (await p.innerText('#rktip')).replace(/\n/g, ' | '); };
  const badge = (p = pg) => p.evaluate(() => { const e = document.getElementById('rkbadge'); return { text: e.textContent, cls: e.className, title: e.title }; });
  const st = (p = pg) => p.evaluate(() => {
    const q = s => [...document.querySelectorAll(s)], id = e => e.dataset.ch || e.dataset.place + ':' + e.dataset.led, box = document.getElementById('rkais');
    return { on: q('#rkstage .rkled.on').map(id).filter(x => !x.endsWith(':DIAG')).sort(), red: q('#rkstage .rkled.alt').map(id).filter(x => !x.endsWith(':RUN')).sort(),
      dup: q('#rkstage .rkled.dup').map(id), mods: q('#rkstage .rkmod').map(e => e.dataset.place), caps: q('#rkstage .rkcap').map(e => e.querySelector('.rkcapt').innerText.replace(/\n/g, ' / ')),
      av: q('#rkstage .rkav').map(e => e.dataset.ch + '=' + e.querySelector('i').textContent + '|' + (e.querySelector('u') || {}).textContent + (e.classList.contains('flt') ? '!' : '') + (e.classList.contains('pend') ? '*' : '')),
      ais: box.hidden ? null : q('#rkais .rkai').map(r => ({ ch: r.dataset.ch, name: r.dataset.name, out: r.querySelector('output').textContent, lab: r.querySelector('small').textContent,
        rng: [r.querySelector('input[type=range]').min, r.querySelector('input[type=range]').max].map(Number), sp: [...r.querySelectorAll('button[data-sp]')].map(x => x.textContent) })),
      diag: q('#rkstage .rkled[data-led=DIAG]').map(e => e.dataset.place + (e.classList.contains('alt') ? ':red' : ':green')),
      iss: document.getElementById('rkiss').innerText, sum: document.getElementById('rksum').innerText, cfgsum: document.getElementById('rkcfgsum').textContent,
      json: document.getElementById('rkjson').value, mode: sim.mode, spend: JSON.stringify(sim.pend) };
  });
  const io = (name, p = pg) => p.evaluate(n => { const e = document.querySelector(`#io [aria-label="${n}"]`); if (!e) return null;
    return { on: e.classList.contains('on'), pend: e.classList.contains('pend'), value: e.value }; }, name);
  const last = (name, p = pg) => p.evaluate(n => sim.rows[sim.rows.length - 1][sim.meta.findIndex(m => m.name === n) + 2], name);
  const aiRow = ch => `#rkais .rkai[data-ch="${ch}"]`;
  const setAi = async (ch, v, p = pg) => { const s = aiRow(ch) + ' input[type=number]'; await p.fill(s, String(v)); await p.dispatchEvent(s, 'change'); };
  const table = (p = pg) => p.evaluate(() => Object.fromEntries([...document.querySelectorAll('#rkch tr.ch')].map(r => [r.dataset.ch, {
    ad: r.querySelector('td.ad').innerText.trim(), vn: r.querySelector('td.vn').innerText.trim(), rg: r.querySelector('td.rg').innerText.replace(/\s+/g, ' ').trim(),
    sel: r.querySelector('select[data-rg]') ? [...r.querySelector('select[data-rg]').options].map(o => o.value) : null, src: r.lastElementChild.innerText.trim() }])));
  const tagExport = async (p = pg) => {
    // 先清掉上一次的結果:回應到達之後畫面才更新,不清掉會讀到舊文字(2026-12-28 CI 失敗的原因)
    await p.evaluate(() => { document.getElementById('tagexpout').innerHTML = ''; });
    const [rq] = await Promise.all([p.waitForResponse(r => r.url().endsWith('/api/tags/export')), p.click('#tagexpbtn')]);
    const body = await rq.json(); await p.waitForFunction(() => document.getElementById('tagexpst'));
    return { sent: rq.request().postDataJSON(), body, st: await p.innerText('#tagexpout') };
  };
  const banner = (p = pg) => p.evaluate(() => { const e = document.getElementById('exprack');
    return { hidden: e.hidden, cls: e.className, text: e.innerText, m: (e.querySelector('.h .m') || {}).textContent || '', badge: (e.querySelector('.h .badge') || {}).textContent || '',
      an: [...e.querySelectorAll('.an span')].map(x => x.textContent) }; });
  const setText = (sel, v, p = pg) => p.$eval(sel, (e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); }, v);

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));

  // ---- 1. 從下拉選單建立新組態(H1 型錄 / H3a 組態)----
  await T('sim');
  ok('E11H6-01 一開始沒有機架:徽章「未設定」、顯示「設定機架」', (await badge()).text === '未設定' && !(await pg.$eval('#rkempty', e => e.hidden)));
  await pg.click('#rkempty button:has-text("設定機架")');
  await pg.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");
  const sel0 = await pg.evaluate(() => ({ open: document.getElementById('rkcfgbox').open, focus: document.activeElement.id,
    groups: [...document.querySelectorAll('#rk_cpu optgroup')].map(g => g.label + ':' + g.children.length).join(','),
    sb: document.getElementById('rk_sb').disabled, slots: [...document.querySelectorAll('#rkslots select')].every(s => s.disabled) }));
  ok('E11H6-02 「設定機架」展開組態並聚焦 CPU 下拉:13 種 CPU 依系列分組;還沒選 CPU 時訊號板與插槽停用', sel0.open && sel0.focus === 'rk_cpu' &&
    sel0.groups === 'CPU 1211C:3,CPU 1212C:3,CPU 1214C:3,CPU 1215C:3,CPU 1217C:1' && sel0.sb && sel0.slots, JSON.stringify(sel0));
  await pg.selectOption('#rk_cpu', 'CPU 1215C DC/DC/DC');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 0 / 28')");
  let s = await st();
  const en = await pg.evaluate(() => [document.getElementById('rk_sb').disabled, ...[...document.querySelectorAll('#rkslots select')].map(x => x.disabled)].some(Boolean));
  ok('E11H6-03 選 CPU 1215C DC/DC/DC:28 個內建通道(DI 14 / DQ 10 / AI 2 / AQ 2)、訊號板與插槽 2–9 可選、組態 JSON 同步',
    !en && JSON.stringify(JSON.parse(s.json)) === JSON.stringify({ catalog: 's7_1200', cpu: 'CPU 1215C DC/DC/DC', sb: null, slots: {} }) && s.mods.join() === 'cpu', s.json);
  await pg.selectOption('#rk_sb', 'SB 1231 AI1');
  await pg.waitForFunction("document.getElementById('rkcfgsum').textContent.includes('SB 1231 AI1')");
  await pg.selectOption('#rk_s2', 'SM 1223 DI8/DQ8');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 0 / 45')");
  s = await st();
  ok('E11H6-04 加訊號板 SB 1231 AI1 與插槽 2 SM 1223 DI8/DQ8:45 個通道、訊號板疊在 CPU 上、5 V 匯流排 200 / 1600 mA',
    s.cfgsum === 'CPU 1215C DC/DC/DC + SB 1231 AI1 + 擴充模組 1 個' && s.mods.join() === 'cpu,sb,2' && s.sum.includes('✔ 組態可安裝') &&
    s.sum.includes('DI 22 · DQ 18 · AI 3 · AQ 2') && s.sum.includes('5 V 背板匯流排 200 / 1600 mA') &&
    JSON.stringify(JSON.parse(s.json)) === JSON.stringify({ catalog: 's7_1200', cpu: 'CPU 1215C DC/DC/DC', sb: 'SB 1231 AI1', slots: { 2: 'SM 1223 DI8/DQ8' } }), `${s.cfgsum} | ${s.sum.replace(/\n/g, ' · ')}`);
  ok('E11H6-05 預設 Profile iec:模組下方以 IEC word 編號標示(CPU AI %IW32–%IW33、AQ %QW32–%QW33、SB AI %IW40),提示切換為 siemens-s7-1200',
    s.caps[0].includes('AI %IW32–%IW33') && s.caps[0].includes('AQ %QW32–%QW33') && s.caps[0].includes('SB AI %IW40') && s.iss.includes('建議把 Profile 切換為 siemens-s7-1200'), s.caps[0]);
  await pg.click('#rkprof button');
  await pg.waitForFunction("document.getElementById('profile').value==='siemens-s7-1200' && !document.getElementById('rkprof')");
  s = await st();
  ok('E11H6-06 一鍵切換為 siemens-s7-1200:位址改為 TIA 寫法(CPU AQ %QW64–%QW66、SB AI %IW80、插槽 2 %I8.0–%I8.7 / %Q8.0–%Q8.7)',
    s.caps[0].includes('AQ %QW64–%QW66') && s.caps[0].includes('SB AI %IW80') && s.caps[1].includes('DI %I8.0–%I8.7') && s.caps[1].includes('DQ %Q8.0–%Q8.7'), s.caps.join(' || '));
  await pg.selectOption('#rk_s4', 'SM 1222 DQ8');
  await pg.waitForFunction(() => document.getElementById('rkiss').innerText.includes('插槽 3 空著'));
  const gap = { b: await badge(), slots: await pg.$$eval('#rkstage .rkslot', x => x.map(e => e.innerText.replace(/\n/g, ' '))) };
  ok('E11H6-07 插槽 4 裝模組、插槽 3 空著 → 組態警告(實體上不能跳過插槽)、徽章黃色、插槽 3 畫成空插槽', gap.b.cls.includes('wn') && gap.slots.join() === '插槽 3 空插槽', JSON.stringify(gap));
  await pg.selectOption('#rk_s4', '');
  await pg.waitForFunction(() => !document.getElementById('rkiss').innerText.includes('插槽 3 空著'));
  await pg.waitForFunction("[...document.querySelectorAll('#rkstage img')].every(i=>i.complete&&i.naturalWidth>0)");
  await pg.mouse.move(5, 5);
  await shotClip(['#rackcard'], '01_config_dropdowns.png');
  await pg.evaluate(() => { document.getElementById('rkcfgbox').open = false; });  // 之後的截圖聚焦在機架與徽章(組態收合;手冊 9.1 已有下拉選單畫面)

  // ---- 2. 點位表 → 交叉檢查(H2)----
  await T('gen');
  await pg.setInputFiles('#tagsfile', EX + 'mixer_mistakes.csv');
  await pg.waitForFunction(() => document.getElementById('tags').value.includes('%IW82'));
  await T('sim');
  await pg.waitForFunction(() => document.getElementById('rkiss').innerText.includes('點位表 × 機架'), null, { timeout: 8000 });
  s = await st();
  let bd = await badge();
  const lines = await pg.$$eval('#rkiss button.iss[data-tline]', x => x.map(e => +e.dataset.tline));
  ok('E11H6-08 上傳故意寫錯的點位表:「點位表 × 機架」四種錯誤(通道不存在、兩個點位同一通道、類比對不齊、不在模組上)',
    lines.join() === '6,8,10,11' && s.iss.includes('I_LidClosed 的 %I1.6 通道不存在') && s.iss.includes('Q_Heater 的 %Q0.0 與 Q_Agitator(第 7 行)接在同一個通道') &&
    s.iss.includes('AI_Temp 的 %IW65 與 CPU 1215C DC/DC/DC 內建的類比通道對不齊') && s.iss.includes('AI_Flow 的 %IW82 不在機架任何模組上'), lines.join());
  ok('E11H6-09 徽章反映交叉檢查警告:「已綁定 7 / 45 · ⚠ 4」黃色(原本只看組態、仍是綠色);同一通道的燈號黃框',
    bd.text === '已綁定 7 / 45 · ⚠ 4' && bd.cls.includes('wn') && bd.title.includes('交叉檢查 4 個警告') && s.dup.join() === 'cpu:DQ.0', JSON.stringify(bd));
  await pg.mouse.move(5, 5);
  await shotClip(['#rackcard'], '02_cross_check.png');
  await pg.click('#rkiss button.iss[data-tline="11"]');
  const tsel = await pg.evaluate(() => { const ta = document.getElementById('tags'); return { tab: document.getElementById('tab_gen').classList.contains('on'), text: ta.value.slice(ta.selectionStart, ta.selectionEnd) }; });
  ok('E11H6-10 點「點位表第 11 行」→ 切到「產生」頁並選取那一行', tsel.tab && tsel.text.startsWith('AI_Flow,INT,IN') && tsel.text.endsWith('%IW82'), JSON.stringify(tsel));
  await pg.setInputFiles('#tagsfile', EX + 'mixer.csv');
  await pg.waitForFunction(() => !document.getElementById('tags').value.includes('%IW82'));
  await T('sim');
  await pg.waitForFunction(() => document.getElementById('rkbadge').textContent === '已綁定 11 / 45', null, { timeout: 8000 });
  s = await st(); bd = await badge();
  ok('E11H6-11 上傳正確的點位表:✔ 位址都在機架的通道上、徽章「已綁定 11 / 45」綠色(沒有提示)', s.iss.includes('✔ 點位表與程式的 I/O 位址都在機架的通道上') &&
    bd.cls === 'badge ok' && bd.title === '', JSON.stringify(bd));
  await pg.setInputFiles('#codefile', EX + 'mixer.st');
  await pg.waitForFunction(() => document.getElementById('code').value.includes('PROGRAM MixerHeat'));
  await pg.click('#rkchbox summary');
  await pg.waitForFunction(() => { const r = document.querySelector('#rkch tr.ch[data-ch="sb:AI.0"]'); return r && r.lastElementChild.innerText.includes('程式'); }, null, { timeout: 8000 });
  let tb = await table();
  ok('E11H6-12 載入程式(.st):11 個通道都同時綁定點位表與程式 AT(來源欄「點位表 N · 程式 M」)、點位表 ↔ 程式一致',
    Object.keys(tb).length === 11 && Object.values(tb).every(r => /^點位表 \d+ · 程式 \d+$/.test(r.src)) && tb['2:DI.0'].vn === 'I_LidClosed' && tb['2:DQ.0'].vn === 'Q_Heater' &&
    !(await st()).iss.includes('點位表 ↔ 程式') && (await badge()).text === '已綁定 11 / 45', JSON.stringify(Object.fromEntries(Object.entries(tb).map(([k, v]) => [k, v.src]))));

  // ---- 3. 類比量程與工程值(H4)----
  s = await st();
  ok('E11H6-13 讀值晶片顯示量程:CPU 內建 AI0 0-10V、CPU 內建 AQ0 0-20mA、訊號板 AI0 為型錄第一個量程 ±10V(預設)', JSON.stringify(s.av) ===
    JSON.stringify(['cpu:AI.0=AI_Temp|0-10V', 'cpu:AQ.0=AQ_Speed|0-20mA', 'sb:AI.0=AI_Flow|±10V']), JSON.stringify(s.av));
  ok('E11H6-14 通道表:訊號板 AI.0 量程下拉 ±10V / ±5V / ±2.5V / 0-20mA(SB 1231 AI1 沒有 4–20 mA)、標「(預設)」',
    JSON.stringify(tb['sb:AI.0'].sel) === '["±10V","±5V","±2.5V","0-20mA"]' && tb['sb:AI.0'].rg.includes('(預設)') && JSON.stringify(tb['cpu:AQ.0'].sel) === '["0-20mA"]', JSON.stringify(tb['sb:AI.0']));
  await pg.selectOption('#rkch select[data-rg="sb:AI.0"]', '0-20mA');
  await pg.waitForFunction(() => { const c = JSON.parse(document.getElementById('rkjson').value); return c.sb && c.sb.analog; });
  await pg.waitForFunction(() => (document.querySelector('#rkstage .rkav[data-ch="sb:AI.0"] u') || {}).textContent === '0-20mA');
  s = await st();
  ok('E11H6-15 通道表改成 0-20mA → 寫進組態 sb.analog、讀值晶片同步', JSON.stringify(JSON.parse(s.json).sb) === JSON.stringify({ model: 'SB 1231 AI1', analog: { 'AI.0': '0-20mA' } }), JSON.stringify(JSON.parse(s.json).sb));
  await pg.click('#rkcfgbox > summary');  // 展開「機架組態」→「組態 JSON」貼上範例組態
  await pg.click('#rkjsonbox summary');
  await pg.fill('#rkjson', RACK);
  await pg.waitForFunction(() => { const r = document.querySelector('#rkch tr.ch[data-ch="sb:AI.0"] td.rg'); return r && r.innerText.includes('m³/h'); }, null, { timeout: 8000 });
  tb = await table(); s = await st();
  ok('E11H6-16 貼上範例組態 JSON(analog 含 scale / unit):通道表顯示工程值範圍 0…150 °C、0…20 m³/h、0…1500 rpm,組態摘要不變',
    tb['cpu:AI.0'].rg.includes('→ 0…150 °C') && tb['sb:AI.0'].rg.includes('→ 0…20 m³/h') && tb['cpu:AQ.0'].rg.includes('→ 0…1500 rpm') && !tb['sb:AI.0'].rg.includes('(預設)') &&
    s.cfgsum === 'CPU 1215C DC/DC/DC + SB 1231 AI1 + 擴充模組 1 個' && (await badge()).text === '已綁定 11 / 45', JSON.stringify([tb['cpu:AI.0'].rg, tb['sb:AI.0'].rg, tb['cpu:AQ.0'].rg]));
  await pg.click('#rkjsonbox summary');
  await pg.click('#rkcfgbox > summary');
  await pg.click('#rkchbox summary');
  let tip = await tipOf('#rkstage .rkav[data-ch="sb:AI.0"]');
  ok('E11H6-17 訊號板讀值提示:量程 0-20mA → 0…20 m³/h、組態備註「循環流量計」', tip.includes('0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h') && tip.includes('循環流量計'), tip);
  await pg.mouse.move(5, 5);
  await shotClip(['#rackcard'], '03_bound_ranges.png');

  // ---- 4. 互動模擬:燈號跟著模擬(H3b)、類比輸入模擬列(H4)----
  await step();
  s = await st();
  ok('E11H6-18 單步開始互動模擬:讀值改顯示工程值(0.00 °C / 0.00 rpm / 0.00 m³/h)', s.mode === 'pause' && JSON.stringify(s.av) ===
    JSON.stringify(['cpu:AI.0=0|0.00 °C', 'cpu:AQ.0=0|0.00 rpm', 'sb:AI.0=0|0.00 m³/h']), JSON.stringify(s.av));
  const A0 = (s.ais || [])[0] || {}, A1 = (s.ais || [])[1] || {};
  ok('E11H6-19 類比輸入模擬列:CPU 內建 AI.0 0–10 V(0…176.4 °C,不支援負值、只有「上溢」)、訊號板 AI.0 0–20 mA(-3.52…23.52 m³/h,「上溢」「下溢」,沒有斷線)',
    s.ais && s.ais.length === 2 && A0.name === 'AI_Temp' && A0.lab.startsWith('CPU 內建 AI.0') && A0.rng[0] === 0 && Math.abs(A0.rng[1] - 176.383) < 0.01 && JSON.stringify(A0.sp) === '["上溢"]' &&
    A1.name === 'AI_Flow' && A1.lab.startsWith('訊號板 AI.0 · 0-20mA') && Math.abs(A1.rng[0] + 3.5185) < 0.01 && Math.abs(A1.rng[1] - 23.5178) < 0.01 && JSON.stringify(A1.sp) === '["上溢","下溢"]', JSON.stringify(s.ais));
  for (const ch of ['cpu:DI.1', 'cpu:DI.2', '2:DI.0', 'cpu:DI.3']) await clickLed(ch);
  await setAi('cpu:AI.0', 25); await setAi('sb:AI.0', 5);
  s = await st();
  ok('E11H6-20 點 CPU 與 SM 1223 的輸入燈(停止鈕、急停、槽蓋、回授)+ 輸入 25 °C / 5 m³/h → 待寫入(原始值 4608 / 6912),I/O 面板同步',
    s.spend === '{"I_StopOk":true,"I_EStopOk":true,"I_LidClosed":true,"I_AgitatorFb":true,"AI_Temp":4608,"AI_Flow":6912}' && (await io('I_LidClosed')).pend && (await io('AI_Flow')).value === '6912', s.spend);
  await step(); await clickLed('cpu:DI.0'); await step(); await clickLed('cpu:DI.0'); await step();
  s = await st();
  ok('E11H6-21 按啟動:攪拌(CPU DQ.0)與加熱器(SM 1223 DQ.0)燈亮;CPU 內建 AQ0 讀值 16589 → 900.0 rpm',
    s.on.includes('cpu:DQ.0') && s.on.includes('2:DQ.0') && !s.on.includes('2:DQ.1') && s.av.includes('cpu:AQ.0=16589|900.0 rpm') && s.av.includes('cpu:AI.0=4608|25.00 °C') &&
    (await io('Q_Heater')).on && await last('AQ_Speed') === 16589, JSON.stringify({ on: s.on, av: s.av }));
  tip = await tipOf('#rkstage .rkav[data-ch="cpu:AQ.0"]');
  ok('E11H6-22 CPU 內建 AQ0 提示:原始值 16589 → 12.00 mA · 900.0 rpm', tip.includes('原始值 16589 → 12.00 mA · 900.0 rpm'), tip);
  await pg.mouse.move(5, 5);
  await shotClip(['#rackcard'], '04_live.png');
  await pg.click(aiRow('sb:AI.0') + ' button[data-sp="uf"]'); await step();
  s = await st();
  ok('E11H6-23 流量計「下溢」(-32768):訊號板讀值紅框「下溢」、模擬列紅字;程式同一個週期停機(攪拌、加熱器熄、AQ 0)、警報燈(SM 1223 DQ.1)亮',
    s.av.includes('sb:AI.0=-32768|下溢!') && s.ais[1].out === 'AI_Flow = -32768 → 下溢(< -3.52 mA)' && !s.on.includes('cpu:DQ.0') && !s.on.includes('2:DQ.0') &&
    s.on.includes('2:DQ.1') && s.av.includes('cpu:AQ.0=0|0.00 rpm'), JSON.stringify({ on: s.on, av: s.av }));
  ok('E11H6-24 訊號板沒有通道燈 / DIAG:插槽 2 的 DIAG 維持綠色(故障不在 SM 1223)、沒有紅色通道燈', JSON.stringify(s.diag) === '["2:green"]' && !s.red.length, JSON.stringify({ diag: s.diag, red: s.red }));
  await pg.mouse.move(5, 5);
  await shotClip(['#rackcard'], '05_underflow.png');
  await setAi('sb:AI.0', 5); await step();
  s = await st();
  ok('E11H6-25 流量恢復 5 m³/h:讀值恢復、警報燈栓鎖(需按啟動確認)', s.av.includes('sb:AI.0=6912|5.00 m³/h') && s.on.includes('2:DQ.1'), JSON.stringify(s.av));
  await pg.click('#sim_reset').catch(() => {});

  // ---- 5. 情境(H4:工程值 / 訊號值 / 下溢 / 上溢;量程寫在檔案或由機架取得)----
  await T('test');
  await pg.setInputFiles('#scnfile', EX + 'mixer.scenario.json');
  await pg.waitForFunction(() => document.getElementById('scn').value.includes('AI_Flow'));
  await pg.evaluate(() => tst());
  await pg.waitForFunction(() => /^(PASS|FAIL)/.test(document.getElementById('tstout').textContent));
  let out = await pg.innerText('#tstout');
  ok('E11H6-26 載入情境檔(analog 寫在檔案):17 步全部 PASS', out.startsWith('PASS · 17/17 步驟'), out.slice(0, 120));
  await pg.evaluate(() => { const j = JSON.parse(document.getElementById('scn').value); delete j.analog; document.getElementById('scn').value = JSON.stringify(j, null, 1); scnFromJson(); });
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; tst(); });
  await pg.waitForFunction(() => /^(PASS|FAIL)/.test(document.getElementById('tstout').textContent));
  out = await pg.innerText('#tstout');
  ok('E11H6-27 刪掉情境的 analog:量程改由機架組態取得(訊號板類比、CPU 內建 AI / AQ),17 步仍 PASS', out.startsWith('PASS · 17/17 步驟'), out.slice(0, 120));
  await shotClip(['#tstout'], '06_scenario.png').catch(() => {});
  await pg.evaluate(() => { const j = JSON.parse(document.getElementById('scn').value); j.steps[1].expect.AQ_Speed = { eng: 800 }; document.getElementById('scn').value = JSON.stringify(j); scnFromJson(); });
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; tst(); });
  await pg.waitForFunction(() => document.getElementById('tstout').textContent.startsWith('FAIL'));
  out = await pg.innerText('#tstout');
  ok('E11H6-28 期望速度 800 rpm → FAIL,實際值附 mA 與工程值', out.includes('expected {"eng":800} got "16589(12 mA · 900 rpm)"'), out.slice(0, 300));

  // ---- 6. 匯出(H5):TIA 標籤表依機架、匯出頁提示、rack.json → hw sheet ----
  await T('gen');
  await pg.selectOption('#tagfmt', 'tia');
  let x = await tagExport();
  let R = x.body.rack || {};
  ok('E11H6-29 TIA 標籤表依機架:位址都已填 → 配置 0 點;類比 3 點附通道與量程(CPU 內建 AI.0、訊號板 AI.0、CPU 內建 AQ.0)',
    x.sent.rack && R.applied && R.assigned.length === 0 && R.memory.length === 0 && (R.analog || []).map(a => a.text).join(' | ') ===
    'CPU 1215C DC/DC/DC 內建 AI.0 · 0-10V(0…27648 = 0…10 V) → 0…150 °C | 訊號板 SB 1231 AI1 AI.0 · 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h | CPU 1215C DC/DC/DC 內建 AQ.0 · 0-20mA(0…27648 = 0…20 mA) → 0…1500 rpm' &&
    x.st.includes('位址依機架(CPU 1215C DC/DC/DC + 2 個模組):配置 0 點、類比 3 點附量程'), JSON.stringify(R.analog));
  await setText('#tags', stripBool(CSV));
  x = await tagExport(); R = x.body.rack || {};
  ok('E11H6-30 BOOL 點位沒有位址 → 依序配置到 CPU 內建通道 %I0.0–%I0.4、%Q0.0–%Q0.2(與 hw assign 相同),類比點保留',
    R.assigned.map(a => a.address).join(',') === '%I0.0,%I0.1,%I0.2,%I0.3,%I0.4,%Q0.0,%Q0.1,%Q0.2' && R.analog.length === 3 && x.st.includes('配置 8 點、類比 3 點附量程'), x.st.slice(0, 160));
  await shotClip(['#tags', '#tagexpout'], '07_tags_rack.png');
  await setText('#tags', CSV);
  await T('exp');
  await pg.waitForFunction(() => !document.getElementById('exprack').hidden && document.querySelector('#exprack .an'), null, { timeout: 8000 });
  let bn = await banner();
  ok('E11H6-31 「匯出」頁位址依機架:CPU 1215C DC/DC/DC + 2 個模組、11 個 I/O 位址都在機架通道上、類比通道 3 個',
    bn.m === 'Siemens SIMATIC S7-1200 · CPU 1215C DC/DC/DC + 2 個模組' && bn.badge === '✔ 11 個 I/O 位址都在機架通道上' && bn.an.length === 3 &&
    bn.text.includes('AI_Flow %IW80') && bn.an.some(a => a.includes('訊號板 SB 1231 AI1 AI.0 · 0-20mA')) && bn.an.some(a => a.includes('CPU 1215C DC/DC/DC 內建 AQ.0 · 0-20mA')), `${bn.m} | ${bn.badge} | ${bn.an.join(' / ')}`);
  await shotClip(['#tab_exp .card h2', '#exprack'], '08_export_rack.png');
  await T('sim');
  const [dl] = await Promise.all([pg.waitForEvent('download'), pg.evaluate(() => rackDl())]);
  const dlPath = path.join(S, '.rack_download.json'); await dl.saveAs(dlPath);
  const dlCfg = JSON.parse(fs.readFileSync(dlPath, 'utf8'));
  let sheet = '';
  try { sheet = execFileSync(process.env.PYTHON || 'python', ['-m', 'plc_st', 'hw', 'sheet', dlPath], { cwd: ROOT, encoding: 'utf8' }); } catch (e) { sheet = 'ERR ' + e.message; }
  fs.unlinkSync(dlPath);
  ok('E11H6-32 「下載 rack.json」= 目前組態(含 analog);指令列 plc-st hw sheet 產生實機對照表(訊號板 0–20 mA 有下溢、沒有斷線測試點)',
    JSON.stringify(dlCfg) === JSON.stringify(JSON.parse(RACK)) && sheet.includes('### 訊號板 SB 1231 AI1 AI.0 · %IW80 · 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h') &&
    sheet.includes('| 下溢 | -4.5 mA | -32768 | 下溢 | — |') && sheet.includes('| 13824 | 10 mA · 750 rpm | 額定 |'), sheet.slice(0, 120));

  // ---- 7. IEC 定址的點位表與程式(%IW40 = 位元組 80)----
  await pg.selectOption('#profile', 'iec');
  await setText('#tags', toIec(CSV));
  await pg.evaluate(t => { document.getElementById('code').value = t; }, toIec(ST));
  await pg.waitForFunction(() => document.getElementById('rkiss').innerText.includes('目前 Profile 為 iec') && document.getElementById('rkbadge').textContent.startsWith('已綁定 11'), null, { timeout: 8000 });
  s = await st(); bd = await badge();
  await pg.click('#rkchbox summary');
  await pg.waitForFunction(() => document.querySelector('#rkch tr.ch[data-ch="sb:AI.0"]'));
  tb = await table();
  ok('E11H6-33 Profile iec + IEC 定址的點位表 / 程式:同樣 11 個通道綁定(徽章沒有警告;Profile 提示另列),位址以 IEC 顯示(SB AI %IW40、CPU AQ %QW32、槽蓋 %IX8.0)',
    bd.text === '已綁定 11 / 45' && s.caps[0].includes('SB AI %IW40') && tb['sb:AI.0'].ad === '%IW40' && tb['cpu:AQ.0'].ad === '%QW32' && tb['2:DI.0'].ad === '%IX8.0' &&
    tb['sb:AI.0'].vn === 'AI_Flow' && Object.values(tb).every(r => /^點位表 \d+ · 程式 \d+$/.test(r.src)), JSON.stringify({ bd, sb: tb['sb:AI.0'] }));
  await pg.click('#rkchbox summary');
  await T('gen');
  x = await tagExport(); R = x.body.rack || {};
  ok('E11H6-34 TIA 標籤表依機架(點位表定址依 Profile = IEC):%IW40 → %IW80 等 3 個位址換成 TIA 位元組定址並提醒,類比註解與 S7 定址相同',
    x.sent.addressing === 'iec' && x.body.warnings.some(w => w.startsWith('AI_Flow: %IW40 依 IEC 定址') && w.endsWith('→ %IW80')) && R.analog.length === 3 &&
    R.analog[1].text === '訊號板 SB 1231 AI1 AI.0 · 0-20mA(0…27648 = 0…20 mA) → 0…20 m³/h', x.body.warnings.join(' | ').slice(0, 300));
  await T('exp');
  bn = await (async () => { await pg.waitForFunction(() => /建議把 Profile 切換為/.test(document.getElementById('exprack').innerText), null, { timeout: 8000 }); return banner(); })();
  ok('E11H6-35 「匯出」頁:IEC 定址的程式 AT 位址也都在機架通道上,並建議切換為 siemens-s7-1200', bn.badge === '✔ 11 個 I/O 位址都在機架通道上' &&
    bn.text.includes('建議把 Profile 切換為 siemens-s7-1200'), `${bn.badge} | ${bn.text.slice(0, 200)}`);
  await T('sim');
  await pg.mouse.move(5, 5);
  await shotClip(['#rackcard'], '09_iec.png');

  // ---- 8. 手機 ----
  const mctx = await b.newContext({ ...devices['iPhone 13'] });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push('mobile: ' + e)); mp.on('dialog', d => d.accept());
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(() => tab('sim'));
  await mp.evaluate(async ([cfg, csv, code]) => { await rkInit(); $('profile').value = 'siemens-s7-1200'; $('profile').dispatchEvent(new Event('change', { bubbles: true }));
    $('tags').value = csv; $('tags').dispatchEvent(new Event('input')); $('code').value = code; await rkSetCfg(JSON.parse(cfg)); }, [RACK, CSV, ST]);
  await mp.waitForFunction("document.getElementById('rkbadge').textContent==='已綁定 11 / 45'");
  await mp.evaluate(() => simStep()); await mp.waitForFunction(() => sim.mode === 'pause' && !sim.busy);
  await mp.waitForFunction(() => !document.getElementById('rkais').hidden);
  await mp.evaluate(() => { document.getElementById('rkcfgbox').open = false; });
  await mp.$eval('#rkview', e => e.scrollIntoView());
  const mob = await mp.evaluate(() => ({ page: document.documentElement.scrollWidth, vw: innerWidth, wrap: document.getElementById('rkwrap').clientWidth,
    ais: document.getElementById('rkais').scrollWidth <= document.getElementById('rkais').clientWidth + 1, rows: document.querySelectorAll('#rkais .rkai').length }));
  ok('E11H6-36 手機:1215C 機架在框內、類比輸入模擬列 2 列換行排列、頁面不橫向溢出', mob.page <= mob.vw && mob.ais && mob.rows === 2 && mob.wrap <= mob.vw, JSON.stringify(mob));
  await clearToasts(mp); await mp.screenshot({ path: S + '10_mobile.png' });
  await mctx.close();

  ok('E11H6-37 沒有 JavaScript 錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} passed`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();
