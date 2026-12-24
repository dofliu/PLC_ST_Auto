// E11 H3(第 1 次)UI 測試:「模擬」頁機架卡片(S7-1200)。
// 型錄下拉選單(GET /api/hw/catalog)→ 載入示範機架(H0 模組正視圖拼接:CPU + 4 個 SM + 導軌,熄燈圖為底、亮燈從精靈圖貼上)→
// 試用液位槽範例(程式 + 點位表 + Profile)→ 通道燈綁定變數(點位表 / 程式 AT 位址)、滑鼠提示、通道表(跳行、標出燈號)→
// 記住組態(重新整理)→ 點位表故意寫錯(交叉檢查清單、跳到點位表行)→ 點位表 ↔ 程式位址不一致 → CPU 換小(裝不上的模組紅框、ERROR / 插槽選單紅框)
// → 空插槽 → 組態 JSON(start 覆蓋造成位址重疊 → DIAG 紅、JSON 錯誤訊息)→ Profile 提示與一鍵切換 → 縮放 → 深色主題 → 手機 → 清除。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e11_h3.js [截圖資料夾]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e11_h3') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });
const rd = f => fs.readFileSync(path.join(ROOT, f), 'utf8');
const TANK_ST = rd('examples/rack/tank_s7_1200.st'), TANK_CSV = rd('examples/rack/tank_s7_1200.csv'), MISTAKES = rd('examples/rack/tank_mistakes.csv');

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e))); pg.on('dialog', d => d.accept());  // F2:取代自己設定的機架前會先確認
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const clearToasts = p => p.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  // 頁面本身不捲動(頁籤欄內捲動):比視窗高的卡片先暫時把視窗拉高再截圖,截完還原
  const shotEl = async (sel, f, p = pg) => { await clearToasts(p); const vp = p.viewportSize();
    const h = await p.evaluate(s => { document.getElementById('drawer').style.visibility = 'hidden'; return document.querySelector(s).getBoundingClientRect().height; }, sel);
    if (h + 200 > vp.height) await p.setViewportSize({ width: vp.width, height: Math.ceil(h + 260) });
    await p.$eval(sel, e => e.scrollIntoView()); await p.waitForTimeout(200);
    await (await p.$(sel)).screenshot({ path: S + f }); await p.evaluate(() => { document.getElementById('drawer').style.visibility = ''; }); await p.setViewportSize(vp); };
  const shot = async (f, p = pg) => { await clearToasts(p); await p.waitForTimeout(150); await p.screenshot({ path: S + f }); };
  const T = async (t, p = pg) => { await p.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  // 等機架卡片反映最新組態 / 程式 / 點位表(去抖動 600 ms + API;rk.seq 不再變動且沒有待送出的計時器)
  const settle = async (p = pg) => { await p.waitForTimeout(80); await p.evaluate(() => rackRefresh()); await p.waitForTimeout(120); };
  const st = (p = pg) => p.evaluate(() => {
    const q = s => [...document.querySelectorAll(s)];
    return { badge: document.getElementById('rkbadge').textContent, empty: !document.getElementById('rkempty').hidden, view: !document.getElementById('rkview').hidden,
      mods: q('#rkstage .rkmod').map(e => e.dataset.place), leds: q('#rkstage .rkled').length, on: q('#rkstage .rkled.on').map(e => (e.dataset.ch || e.dataset.place + ':' + e.dataset.led)),
      alt: q('#rkstage .rkled.alt').map(e => e.dataset.place + ':' + e.dataset.led), slots: q('#rkstage .rkslot').map(e => (e.classList.contains('bad') ? 'bad:' : 'gap:') + e.dataset.slot),
      bad: q('#rackcard select.rkbad').map(e => e.id), iss: document.getElementById('rkiss').innerText, sum: document.getElementById('rksum').innerText,
      cfgsum: document.getElementById('rkcfgsum').textContent, zl: document.getElementById('rkzl').textContent, st: document.getElementById('rkst').textContent };
  });

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));  // 頁籤欄寬一點,截圖看得到整個示範機架

  // ---- 1. 「模擬」頁機架卡片:未設定 + 型錄下拉選單 ----
  await T('sim');
  await pg.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");
  let s = await st();
  const opts = await pg.evaluate(() => ({ cpu: document.querySelectorAll('#rk_cpu option').length - 1, fam: [...document.querySelectorAll('#rk_cpu optgroup')].map(g => g.label),
    sb: document.querySelectorAll('#rk_sb option').length - 1, slots: [...document.querySelectorAll('#rkslots select')].map(e => e.options.length - 1),
    dis: [...document.querySelectorAll('#rkslots select, #rk_sb')].every(e => e.disabled), after: document.getElementById('rackcard').previousElementSibling.textContent.includes('虛擬 PLC') }));
  ok('E11H3-01 「模擬」頁「虛擬 PLC」卡片之後有機架卡片;未設定時顯示說明、不畫機架', opts.after && s.badge === '未設定' && s.empty && !s.view, JSON.stringify(s.badge));
  ok('E11H3-02 下拉選單來自 GET /api/hw/catalog:CPU 13 種(5 個系列分組)、訊號板 9 種、插槽 2–9 各 18 種擴充模組', opts.cpu === 13 && opts.fam.length === 5 && opts.sb === 9 &&
    opts.slots.length === 8 && opts.slots.every(n => n === 18), JSON.stringify(opts));
  ok('E11H3-03 還沒選 CPU 時訊號板與插槽選單停用;沒有機架時組態收合(不佔版面),說明框有「設定機架 / 載入示範機架 / 試用」', opts.dis &&
    await pg.evaluate(() => !document.getElementById('rkcfgbox').open && document.querySelectorAll('#rkempty button').length === 3));
  await shotEl('#rackcard', '01_empty.png');

  await pg.click('#rkempty button:has-text("設定機架")');
  ok('E11H3-03b 「設定機架」展開組態並把焦點放在 CPU 選單', await pg.evaluate(() => document.getElementById('rkcfgbox').open && document.activeElement.id === 'rk_cpu'));

  // ---- 2. 載入示範機架 ----
  await pg.click('#rkempty button:has-text("載入示範機架")');
  await pg.waitForFunction("!document.getElementById('rkview').hidden && document.querySelectorAll('#rkstage .rkmod').length>=5");
  await pg.waitForFunction("[...document.querySelectorAll('#rkstage img')].every(i=>i.complete&&i.naturalWidth>0)");
  s = await st();
  const sel = await pg.evaluate(() => ['rk_cpu', 'rk_sb', 'rk_s2', 'rk_s3', 'rk_s4', 'rk_s5', 'rk_s6'].map(id => document.getElementById(id).value));
  ok('E11H3-04 載入示範機架:選單 = CPU 1214C DC/DC/DC + 插槽 2–5(SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ2)', JSON.stringify(sel) ===
    JSON.stringify(['CPU 1214C DC/DC/DC', '', 'SM 1221 DI16', 'SM 1222 DQ16', 'SM 1231 AI4', 'SM 1232 AQ2', '']), JSON.stringify(sel));
  const img = await pg.evaluate(() => ({ imgs: [...document.querySelectorAll('#rkstage .rkmod>img')].map(i => i.getAttribute('src')), rail: getComputedStyle(document.querySelector('#rkstage .rkrail')).backgroundImage,
    xs: [...document.querySelectorAll('#rkstage>.rkmod')].map(e => [parseFloat(e.style.left), parseFloat(e.style.width)]) }));
  ok('E11H3-05 機架圖:5 張模組正視圖(H0 模型庫 /hw/s7_1200/*.off.webp,左右相接)+ 導軌', img.imgs.length === 5 && img.imgs.every(x => /^\/hw\/s7_1200\/.+\.off\.webp$/.test(x)) &&
    img.xs.every((x, i) => i === 0 || Math.abs(x[0] - (img.xs[i - 1][0] + img.xs[i - 1][1])) < 0.5) && img.rail.includes('rail.webp'), JSON.stringify(img.xs));
  ok('E11H3-06 燈號 71 顆(CPU 29、SM 17 / 17 / 5 / 3);預設程式沒有 AT 位址 → 通道燈全滅、DIAG 綠 ×4、RUN/STOP 黃(STOP)、ERROR 滅', s.leds === 71 &&
    s.on.filter(x => !x.includes('DIAG')).length === 0 && s.on.filter(x => x.includes('DIAG')).length === 4 && JSON.stringify(s.alt) === '["cpu:RUN"]', JSON.stringify(s.on) + ' ' + JSON.stringify(s.alt));
  ok('E11H3-07 沒有可綁定的位址時提示怎麼做(address 欄、AT %I0.0、試用範例);徽章「已綁定 0 / 64」', s.badge === '已綁定 0 / 64' && s.iss.includes('沒有 %I / %Q 位址可綁定'), s.badge + ' / ' + s.iss.slice(0, 60));
  const sumOk = s.sum.includes('DI 30 · DQ 26 · AI 6 · AQ 2') && s.sum.includes('✔ 組態可安裝') && s.cfgsum.includes('CPU 1214C DC/DC/DC + 擴充模組 4 個');
  ok('E11H3-08 摘要:組態可安裝、DI 30 · DQ 26 · AI 6 · AQ 2、5 V 匯流排耗電 / 可供', sumOk && /5 V 背板匯流排 \d+ \/ 1600 mA/.test(s.sum), s.sum.replace(/\n/g, ' '));
  const capsOf = () => pg.evaluate(() => [...document.querySelectorAll('#rkstage .rkcap')].map(e => e.innerText.replace(/\n/g, ' | ')));
  let caps = await capsOf();
  ok('E11H3-09 預設 Profile iec:提示以 IEC word 編號比對、可一鍵切換;模組下方的位址也用 IEC 寫法(%IX0.0、CPU AI %IW32)', s.iss.includes('目前 Profile 為 iec') &&
    caps.length === 5 && caps[0].includes('DI %IX0.0–%IX1.5') && caps[0].includes('AI %IW32–%IW33'), JSON.stringify(caps.slice(0, 2)));
  ok('E11H3-10 組態記住在 localStorage plcst.rack,組態 JSON 同步', await pg.evaluate(() => JSON.parse(localStorage.getItem('plcst.rack')).slots['4'].model === 'SM 1231 AI4' &&  // E11 H4:示範機架的插槽 4 加了類比量程(物件寫法)
    JSON.parse(document.getElementById('rkjson').value).cpu === 'CPU 1214C DC/DC/DC'));

  // ---- 3. 試用液位槽範例:程式 + 點位表 + Profile → 通道燈綁定 ----
  await pg.click('#rkcfgbox button:has-text("試用:液位槽範例")');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  s = await st();
  const filled = await pg.evaluate(() => ({ code: document.getElementById('code').value.includes('PROGRAM TankFill'), tags: document.getElementById('tags').value.split('\n').filter(Boolean).length, prof: document.getElementById('profile').value }));
  ok('E11H3-11 試用液位槽範例:編輯器 = TankFill、「產生」頁點位表 13 點、Profile 改為 siemens-s7-1200', filled.code && filled.tags === 14 && filled.prof === 'siemens-s7-1200', JSON.stringify(filled));
  const chOn = s.on.filter(x => !x.includes(':DIAG')).sort();
  ok('E11H3-12 綁定的 11 個有燈號的通道亮綠燈(CPU DI 0–2 / DQ 0–1、SM DI16 0–2、DQ16 0、AI4 0、AQ2 0;CPU 內建 AI 沒有燈)', JSON.stringify(chOn) ===
    JSON.stringify(['2:DI.0', '2:DI.1', '2:DI.2', '3:DQ.0', '4:AI.0', '5:AQ.0', 'cpu:DI.0', 'cpu:DI.1', 'cpu:DI.2', 'cpu:DQ.0', 'cpu:DQ.1']), JSON.stringify(chOn));
  ok('E11H3-13 交叉檢查乾淨:「✔ 點位表與程式的 I/O 位址都在機架的通道上」', s.iss.includes('✔ 點位表與程式的 I/O 位址都在機架的通道上') && s.badge === '已綁定 12 / 64', s.iss.slice(0, 80));
  caps = await capsOf();
  ok('E11H3-13b Profile siemens-s7-1200:模組下方標示插槽、型號與 TIA 預設位址(插槽 2 %I8.0–%I9.7、插槽 5 %QW144–%QW146)', caps.length === 5 && caps[0].includes('插槽 1 · CPU') &&
    caps[0].includes('DI %I0.0–%I1.5') && caps[1].includes('插槽 2') && caps[1].includes('%I8.0–%I9.7') && caps[4].includes('AQ %QW144–%QW146') && !s.iss.includes('目前 Profile'), JSON.stringify(caps));
  // 亮燈 = 從精靈圖貼上:背景圖為燈號精靈圖、位置 = −(x − pad)
  const sprite = await pg.evaluate(() => { const e = document.querySelector('#rkstage .rkled[data-ch="2:DI.1"]'), cs = getComputedStyle(e);
    return { bg: cs.backgroundImage, pos: cs.backgroundPosition, left: e.style.left, w: e.style.width, glow: getComputedStyle(e, '::after').opacity }; });
  const idx = await pg.evaluate(async () => (await fetch('/hw/s7_1200/index.json')).json());
  const L = idx.models['SM 1221 DI16'].leds.find(l => l.id === 'DI.1'), P = idx.led_pad_px;
  ok('E11H3-14 亮燈從 SM 1221 DI16 的燈號精靈圖貼上(位置 = 燈號座標 − 2 px 邊界)+ 光暈', sprite.bg.includes('sm-1221-di16.leds.webp') &&
    sprite.pos === `${(P - L.x).toFixed(1).replace(/\.0$/, '')}px ${(P - L.y).toFixed(1).replace(/\.0$/, '')}px` && parseFloat(sprite.left) === +(L.x - P).toFixed(1) && sprite.glow === '1', JSON.stringify(sprite));
  await pg.$eval('#rackcard', e => e.scrollIntoView());
  await shotEl('#rackcard', '02_tank_bound.png');

  // 滑鼠提示
  await pg.hover('#rkstage .rkled[data-ch="2:DI.2"]');
  await pg.waitForFunction("!document.getElementById('rktip').hidden");
  let tip = await pg.innerText('#rktip');
  ok('E11H3-15 滑鼠移到燈號:通道、位址、模組與綁定的變數(點位表 / 程式行號)', tip.includes('數位輸入 通道 2') && tip.includes('%I8.2') && tip.includes('插槽 2') &&
    tip.includes('I_PumpFb') && tip.includes('點位表第 7 行') && tip.includes('程式第 15 行'), tip.replace(/\n/g, ' | '));
  await shot('03_tooltip.png');
  await pg.hover('#rkstage .rkled[data-ch="3:DQ.5"]');
  tip = await pg.innerText('#rktip');
  ok('E11H3-16 未綁定的通道:「未綁定變數」', tip.includes('數位輸出 通道 5') && tip.includes('%Q12.5') && tip.includes('未綁定變數'), tip.replace(/\n/g, ' | '));
  await pg.hover('#rkstage .rkled[data-led="RUN"]');
  tip = await pg.innerText('#rktip');
  ok('E11H3-17 RUN/STOP 燈說明:黃 = STOP(尚未跟著模擬)', tip.includes('黃 = STOP') && tip.includes('尚未跟著模擬'), tip.replace(/\n/g, ' | '));
  await pg.mouse.move(5, 5);
  ok('E11H3-18 滑鼠移開提示消失', await pg.evaluate(() => document.getElementById('rktip').hidden));

  // 通道表
  await pg.click('#rkchbox summary');
  const tb = await pg.evaluate(() => ({ rows: [...document.querySelectorAll('#rkch tr.ch')].map(r => r.dataset.ch), mods: document.querySelectorAll('#rkch tr.mod').length,
    temp: [...document.querySelectorAll('#rkch tr.ch')].find(r => r.dataset.ch === 'cpu:AI.0').innerText.replace(/\s+/g, ' ') }));
  ok('E11H3-19 通道表:12 個已綁定通道依模組分組(含沒有燈號的 CPU 內建 AI0 = AI_Temp %IW64)', tb.rows.length === 12 && tb.mods === 5 && tb.temp.includes('%IW64') && tb.temp.includes('AI_Temp'), JSON.stringify(tb));
  await pg.check('#rkchall');
  ok('E11H3-20 勾選「列出全部通道」:64 個通道', await pg.evaluate(() => document.querySelectorAll('#rkch tr.ch').length) === 64);
  await pg.uncheck('#rkchall');
  await pg.click('#rkch tr.ch[data-ch="4:AI.0"] td.ad');
  ok('E11H3-21 點通道表的一列:機架上標出該燈號(閃爍外框)', await pg.evaluate(() => document.querySelector('#rkstage .rkled[data-ch="4:AI.0"]').classList.contains('flash')));
  await pg.click('#rkch tr.ch[data-ch="5:AQ.0"] button[data-line]');
  ok('E11H3-22 點通道表的「程式 21」:編輯器跳到第 21 行(AQ_ValvePos 的 AT 宣告)', await pg.evaluate(() => { const ta = document.getElementById('code');
    return ta.value.slice(0, ta.selectionStart).split('\n').length === 21 && ta.value.slice(ta.selectionStart, ta.selectionEnd).includes('AQ_ValvePos AT %QW144'); }));
  await T('sim');

  // ---- 4. 重新整理:記住組態 ----
  await pg.reload(); await ready();
  await T('sim');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  s = await st();
  ok('E11H3-23 重新整理後機架組態還在(plcst.rack),綁定重新計算', s.mods.length === 5 && s.badge === '已綁定 12 / 64' && (await pg.inputValue('#rk_s5')) === 'SM 1232 AQ2', s.badge);

  // ---- 5. 點位表故意寫錯:交叉檢查清單 + 跳到點位表行 ----
  await pg.evaluate(t => { const e = document.getElementById('tags'); e.value = t; e.dispatchEvent(new Event('input')); }, MISTAKES);
  await settle();
  s = await st();
  const tagIss = await pg.evaluate(() => [...document.querySelectorAll('#rkiss button[data-tline]')].map(b => +b.dataset.tline));
  ok('E11H3-24 點位表 × 機架:9 個警告(同一通道、通道不存在、不在模組上、位元接到類比通道、類比型別 / 對齊…)', tagIss.length === 9 && s.iss.includes('點位表 × 機架') &&
    s.iss.includes('與 I_StartPB(第 2 行)接在同一個通道') && s.iss.includes('不在機架任何模組上') && s.iss.includes('類比通道'), JSON.stringify(tagIss));
  const dupLed = await pg.evaluate(() => document.querySelector('#rkstage .rkled[data-ch="cpu:DI.0"]').classList.contains('dup'));
  ok('E11H3-25 兩個變數接在同一個通道:燈號加黃色外框,提示列出兩個變數', dupLed);
  await shotEl('#rackcard', '04_mistakes.png');
  await pg.click('#rkiss button[data-tline="5"]');
  const sel5 = await pg.evaluate(() => { const ta = document.getElementById('tags'); return { tab: document.getElementById('tab_gen').classList.contains('on'), txt: ta.value.slice(ta.selectionStart, ta.selectionEnd) }; });
  ok('E11H3-26 點警告:切到「產生」頁並選取點位表第 5 行', sel5.tab && sel5.txt.startsWith('I_Door,BOOL'), JSON.stringify(sel5));
  await T('sim');

  // ---- 6. 點位表 ↔ 程式位址不一致、程式 AT 不在模組上 ----
  await pg.evaluate(t => { const e = document.getElementById('tags'); e.value = t; e.dispatchEvent(new Event('input')); }, TANK_CSV);
  await pg.evaluate(src => { document.getElementById('code').value = src; }, TANK_ST.replace('I_StartPB AT %I0.0', 'I_StartPB AT %I0.5').replace('Q_AlarmLamp AT %Q12.0', 'Q_AlarmLamp AT %Q20.0'));
  await settle();
  s = await st();
  const mm = await pg.evaluate(() => [...document.querySelectorAll('#rkiss button[data-line]')].map(b => b.dataset.line + ':' + b.textContent.slice(0, 40)));
  ok('E11H3-27 點位表 ↔ 程式位址不一致(I_StartPB:點位表 %I0.0、程式 %I0.5)列出並可跳到程式行;程式 AT %Q20.0 不在模組上', s.iss.includes('點位表 ↔ 程式') &&
    s.iss.includes('點位表第 2 行為 %I0.0,程式第 10 行為 %I0.5') && s.iss.includes('程式 AT 位址 × 機架') && s.iss.includes('Q_AlarmLamp 的 %Q20.0 不在機架任何模組上'), JSON.stringify(mm));
  ok('E11H3-28 兩個來源各自綁定:cpu:DI.0 只來自點位表、cpu:DI.5 只來自程式', await pg.evaluate(() => {
    const on = id => document.querySelector(`#rkstage .rkled[data-ch="${id}"]`).classList.contains('on'); return on('cpu:DI.0') && on('cpu:DI.5'); }));
  await pg.evaluate(src => { document.getElementById('code').value = src; }, TANK_ST);
  await settle();

  // ---- 7. CPU 換小:裝不上的模組 ----
  await pg.selectOption('#rk_cpu', 'CPU 1212C DC/DC/DC');
  await settle();
  s = await st();
  ok('E11H3-29 CPU 1212C(最多 2 個擴充模組):插槽 4、5 畫成紅色虛線框「無法安裝」,選單紅框,CPU ERROR 紅燈,徽章 ✘ 2 個組態錯誤', JSON.stringify(s.slots) === '["bad:4","bad:5"]' &&
    JSON.stringify(s.bad) === '["rk_s4","rk_s5"]' && s.on.includes('cpu:ERROR') && s.badge === '✘ 2 個組態錯誤' && s.iss.includes('最多接 2 個擴充模組'), JSON.stringify(s));
  ok('E11H3-30 CPU 1212C 不能接的插槽 6–9 停用(已填的 4、5 保留並說明)', await pg.evaluate(() => [6, 7, 8, 9].every(n => document.getElementById('rk_s' + n).disabled) &&
    !document.getElementById('rk_s4').disabled && document.getElementById('rk_s4').title.includes('最多接 2 個')));
  await pg.hover('#rkstage .rkslot[data-slot="4"]');
  tip = await pg.innerText('#rktip');
  ok('E11H3-31 滑鼠移到紅框:型號與裝不上的原因', tip.includes('SM 1231 AI4 無法安裝') && tip.includes('最多接 2 個擴充模組'), tip.replace(/\n/g, ' | '));
  await pg.$eval('#rackcard', e => e.scrollIntoView());
  await shotEl('#rackcard', '05_cpu_too_small.png');
  await pg.selectOption('#rk_cpu', 'CPU 1214C DC/DC/DC');
  await settle();

  // ---- 8. 空插槽 ----
  await pg.selectOption('#rk_s3', '');
  await settle();
  s = await st();
  ok('E11H3-32 插槽 3 清空:畫成灰色虛線「空插槽」+ 警告(實體上不能跳過插槽,待實機)', JSON.stringify(s.slots) === '["gap:3"]' && s.iss.includes('插槽 3 空著') &&
    s.badge.startsWith('已綁定') && !s.on.includes('cpu:ERROR'), JSON.stringify(s.slots));
  ok('E11H3-33 插槽 3 的 Q_AlarmLamp(%Q12.0)不在模組上 → 點位表與程式都列出', s.iss.includes('Q_AlarmLamp 的 %Q12.0 不在機架任何模組上'));
  await pg.selectOption('#rk_s3', 'SM 1222 DQ16');
  await settle();

  // ---- 9. 組態 JSON:start 覆蓋 → 位址重疊 → DIAG 紅 ----
  await pg.click('#rkjsonbox summary');
  const cfg = JSON.parse(await pg.inputValue('#rkjson'));
  cfg.slots['2'] = { model: 'SM 1221 DI8', start: { DI: 0 } };
  await pg.fill('#rkjson', JSON.stringify(cfg, null, 1));
  await pg.waitForTimeout(700); await settle();
  s = await st();
  ok('E11H3-34 組態 JSON 改插槽 2 為 SM 1221 DI8 並指定起始 %I0.0:選單同步、位址重疊錯誤 → 插槽 2 DIAG 紅、CPU ERROR 紅', (await pg.inputValue('#rk_s2')) === 'SM 1221 DI8' &&
    s.alt.includes('2:DIAG') && s.on.includes('cpu:ERROR') && s.iss.includes('位址重疊'), JSON.stringify(s.alt));
  await pg.hover('#rkstage .rkled[data-place="2"][data-led="DIAG"]');
  tip = await pg.innerText('#rktip');
  ok('E11H3-35 滑鼠移到紅色 DIAG:列出該模組的組態錯誤', tip.includes('DIAG 紅') && tip.includes('位址重疊'), tip.replace(/\n/g, ' | '));
  await pg.$eval('#rackcard', e => e.scrollIntoView());
  await shotEl('#rackcard', '06_overlap_diag.png');
  await pg.fill('#rkjson', '{"cpu": "CPU 1214C DC/DC/DC",');
  await pg.waitForTimeout(700);
  ok('E11H3-36 組態 JSON 格式錯誤:顯示錯誤、機架維持上一個有效組態', (await pg.innerText('#rkjsonst')).includes('JSON 格式錯誤') && (await st()).mods.length === 5);
  await pg.fill('#rkjson', '{"cpu": "CPU 9999"}');
  await pg.waitForTimeout(700); await settle();
  s = await st();
  ok('E11H3-37 型錄沒有的 CPU:狀態列顯示伺服器的說明、不畫機架', s.st.includes('型錄中沒有硬體型號') && !s.view && s.badge === '✘ 組態無法解析', s.st);
  await pg.click('#rkcfgbox button:has-text("載入示範機架")');
  await settle();

  // ---- 10. Profile 提示 ----
  await pg.selectOption('#profile', 'iec');
  await settle();
  s = await st();
  ok('E11H3-38 Profile 不是 S7-1200:提示 IEC word 編號比對與「切換為 siemens-s7-1200」;IEC 定址下 %IW128 不在模組上', s.iss.includes('目前 Profile 為 iec') &&
    s.iss.includes('IEC word 編號') && s.sum.includes('IEC word 編號'), s.iss.slice(0, 120));
  await pg.click('#rkprof button');
  await settle();
  s = await st();
  ok('E11H3-39 一鍵切換 Profile → siemens-s7-1200,提示消失、綁定恢復 12 個', (await pg.inputValue('#profile')) === 'siemens-s7-1200' && !s.iss.includes('目前 Profile 為') && s.badge === '已綁定 12 / 64', s.badge);

  // ---- 11. 縮放 ----
  const z0 = await pg.evaluate(() => parseFloat(document.getElementById('rksize').style.width));
  await pg.click('#rackcard button[aria-label="放大機架"]');
  const z1 = await pg.evaluate(() => ({ w: parseFloat(document.getElementById('rksize').style.width), z: document.getElementById('rkzl').textContent, m: localStorage.getItem('plcst.rkzoom') }));
  await pg.click('#rackcard button[aria-label="機架符合寬度"]');
  const z2 = await pg.evaluate(() => parseFloat(document.getElementById('rksize').style.width));
  ok('E11H3-40 放大 / 符合寬度:舞台等比例縮放、縮放比例記住', z1.w > z0 && z1.m !== null && z1.m !== '"fit"' && Math.abs(z2 - z0) < 1, `${z0} → ${JSON.stringify(z1)} → ${z2}`);

  // ---- 12. 深色主題 ----
  await pg.evaluate(() => setTheme('dark'));
  await pg.$eval('#rackcard', e => e.scrollIntoView());
  await shotEl('#rackcard', '07_dark.png');
  const plate = await pg.evaluate(() => getComputedStyle(document.getElementById('rkwrap')).backgroundImage);
  ok('E11H3-41 深色主題:機架底板改深色', plate.includes('rgb(58, 65, 74)'), plate.slice(0, 80));
  await pg.evaluate(() => setTheme('light'));

  // ---- 13. 手機:機架橫向捲動、點燈號看提示 ----
  const mctx = await b.newContext({ ...devices['iPhone 13'] });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push('mobile: ' + String(e)));
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(c => { localStorage.setItem('plcst.rack', JSON.stringify(c)); }, JSON.parse(await pg.evaluate(() => localStorage.getItem('plcst.rack'))));
  await mp.reload(); await ready(mp);
  await mp.click('#nav button[data-t=sim]');
  await mp.waitForFunction("document.querySelectorAll('#rkstage .rkmod').length>=5");
  await mp.evaluate(() => rackTry());
  await mp.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await mp.$eval('#rackcard', e => e.scrollIntoView());
  const mob = await mp.evaluate(() => { const w = document.getElementById('rkwrap'); return { sw: w.scrollWidth, cw: w.clientWidth, page: document.documentElement.scrollWidth, vw: innerWidth, z: document.getElementById('rkzl').textContent }; });
  ok('E11H3-42 手機寬度:機架在框內橫向捲動(40%)、頁面本身不橫向溢出', mob.sw > mob.cw && mob.page <= mob.vw && mob.z === '40%', JSON.stringify(mob));
  await mp.$eval('#rkwrap', e => { e.scrollLeft = 120; });
  await mp.tap('#rkstage .rkled[data-led="DI.0"][data-place="cpu"]');
  await mp.waitForTimeout(200);
  const mtip = await mp.evaluate(() => ({ hidden: document.getElementById('rktip').hidden, t: document.getElementById('rktip').innerText }));
  ok('E11H3-43 手機:點燈號顯示提示(綁定的變數)', !mtip.hidden && mtip.t.includes('%I0.0') && mtip.t.includes('I_StartPB'), mtip.t.replace(/\n/g, ' | '));
  await clearToasts(mp); await mp.screenshot({ path: S + '08_mobile.png' });
  await mctx.close();

  // ---- 14. 清除機架 ----
  await pg.click('#rkcfgbox button:has-text("清除機架")');
  s = await st();
  ok('E11H3-44 清除機架:回到未設定、記憶移除', s.badge === '未設定' && s.empty && !s.view && await pg.evaluate(() => localStorage.getItem('plcst.rack') === null), s.badge);

  ok('E11H3-45 沒有 JavaScript 錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} passed`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();
