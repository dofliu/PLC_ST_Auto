// 第 13 章 版面、主題、鍵盤與隱私(手冊 2、12、18.3)
const { split, code, batch } = require('./_h.js');
const over = t => t.pg.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }));

module.exports = { area: '版面、主題與可用性', order: 13, cases: [
  { id: 'AT-13.1', title: '手機(Pixel 7):所有頁籤都不必左右捲動,可切換程式碼', ref: '手冊 12',
    steps: ['以手機尺寸與觸控開啟', '逐一開啟 7 個頁籤', '切到「程式碼」並執行模擬'], expect: ['每一頁寬度都在畫面內', '模擬與 I/O 面板可用'],
    run: async t => {
      await t.mobile(); const bad = []; for (const x of ['spec', 'gen', 'sim', 'test', 'exp', 'rag', 'set']) { await t.tab(x); await t.pg.waitForTimeout(250); const o = await over(t); if (o.sw > o.cw + 1) bad.push(`${x} ${o.sw}>${o.cw}`); } t.check('7 個頁籤都沒有水平溢出', bad.length === 0);
      await t.tab('sim'); await t.pg.tap('#sim_step'); await t.until(() => sim.rows.length > 1); await t.pg.tap('.sw[aria-label=start]'); await t.pg.tap('#sim_step'); await t.until(() => sim.rows.length > 2 && !sim.busy); t.check('觸控切換輸入有效', await t.pg.evaluate(() => sim.rows[sim.rows.length - 1][sim.cols.indexOf('motor')] === true)); const vp = t.pg.viewportSize(); t.actual(`${vp.width}×${vp.height}:7 頁都沒有水平溢出;觸控切換 start → motor = TRUE`);
      await t.shot('13_1_mobile', { marks: [['#io', '觸控開關與燈號'], ['#nav', '下方導覽列']], caption: '手機版' });
    } },
  { id: 'AT-13.2', title: '寬螢幕雙頁籤:模擬與測試並排', ref: '手冊 12',
    steps: ['1920 × 1080 開啟,按「雙頁籤」', '右欄選「測試」'], expect: ['兩個頁籤同時顯示、不重疊'],
    run: async t => {
      await t.pg.setViewportSize({ width: 1920, height: 1080 }); await t.pg.click('#dualbtn'); await t.tab('sim'); await t.pg.selectOption('#tab2sel', 'test'); await batch(t, { events: '2:start=true\n40:start=false\n60:stop=true' }); const r = await t.pg.evaluate(() => ['tab_sim', 'tab_test'].map(i => { const b = document.getElementById(i).getBoundingClientRect(); return [Math.round(b.left), Math.round(b.right)]; }));
      t.check('兩欄並排不重疊', r[0][1] <= r[1][0] + 1 && r[1][1] <= 1921); t.actual(`模擬 ${r[0].join('–')} px、測試 ${r[1].join('–')} px`); await t.pg.evaluate(() => document.getElementById('wavebox').scrollIntoView({ block: 'end' })); await t.shot('13_2_dual', { marks: [['#tab_sim', '左:模擬'], ['#tab_test', '右:測試'], ['#dualbtn', '雙頁籤開關']], caption: '雙頁籤(1920 × 1080)' });
    } },
  { id: 'AT-13.3', title: '深色主題:文字對比符合 WCAG AA(4.5:1)', ref: '手冊 12',
    steps: ['切換為深色主題', '計算主要文字與背景的對比'], expect: ['每一組都 ≥ 4.5,重新整理後保留'],
    run: async t => {
      await t.pg.evaluate(() => setTheme('dark')); await t.pg.waitForTimeout(500); const lum = await t.pg.evaluate(() => { const L = c => { const [r, g, b] = c.match(/\d+(\.\d+)?/g).map(Number).slice(0, 3).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; }, R = (a, b) => { const x = L(a), y = L(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); }, bgOf = e => { for (; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor; if (c !== 'rgba(0, 0, 0, 0)' && !/, 0\)$/.test(c)) return c; } return 'rgb(255,255,255)'; };
        return ['#tab_gen h2', '#tab_gen label', '#tab_gen .hint', '#gutter div', '#nav button.on', '#nav button:not(.on):not(.mcode)', '#gensafe', '#st_chk'].map(s => { const e = document.querySelector(s); return [s, +R(getComputedStyle(e).color, bgOf(e)).toFixed(2)]; }); });
      t.actual(lum.map(x => x.join(' ')).join('、')); t.check('對比都 ≥ 4.5', lum.every(x => x[1] >= 4.5)); await t.pg.reload(); await t.ready(); t.check('重新整理後仍是深色', await t.pg.evaluate(() => getComputedStyle(document.body).backgroundColor !== 'rgb(243, 245, 248)')); t.actual(`最低 ${Math.min(...lum.map(x => x[1]))}:1(${lum.length} 組)`); await batch(t, {}); await t.shot('13_3_dark', { marks: [], caption: '深色主題' });
    } },
  { id: 'AT-13.4', title: '只用鍵盤操作:編輯、檢查、模擬', ref: '手冊 12、18.3',
    steps: ['游標在編輯器,Tab 縮排、Ctrl + / 註解', 'Ctrl + Shift + Enter 檢查、Ctrl + Enter 執行', 'Esc 後 Tab 離開編輯器'], expect: ['每個快捷鍵都有作用,焦點不會被困在編輯器'],
    run: async t => {
      await t.pg.focus('#code'); await t.pg.keyboard.press('Control+Home'); await t.pg.keyboard.press('Control+/'); t.check('Ctrl + / 註解', (await t.pg.inputValue('#code')).startsWith('// PROGRAM')); await t.pg.keyboard.press('Control+/'); await t.pg.keyboard.press('Control+Shift+Enter'); await t.until(() => /檢查 0 錯/.test(document.getElementById('st_chk').textContent));
      await t.pg.keyboard.press('Control+Enter'); await t.until(() => /模擬 80 週期/.test(document.getElementById('st_run').textContent)); t.check('Ctrl + Enter 執行並切到模擬頁', await t.pg.isVisible('#tab_sim')); await t.pg.focus('#code'); await t.pg.keyboard.press('Escape'); await t.pg.keyboard.press('Tab'); t.check('Esc 後 Tab 離開編輯器', await t.pg.evaluate(() => document.activeElement.id !== 'code')); t.actual('註解 / 取消註解、檢查、執行都可用鍵盤完成;焦點可離開編輯器');
    } },
  { id: 'AT-13.5', title: '隱私:取消「記住程式碼草稿」立即清除;API Key 從不儲存', ref: '手冊 12',
    steps: ['輸入程式、規格需求與 API Key', '取消「記住程式碼草稿」並重新整理'], expect: ['瀏覽器儲存空間沒有程式、需求與金鑰'],
    run: async t => {
      await code(t, 'PROGRAM SecretPlant\nEND_PROGRAM\n'); await t.tab('spec'); await t.pg.fill('#spreq', '機密需求 ABC-789'); await t.tab('set'); await t.pg.fill('#key', 'sk-test-privacy-000'); await t.pg.waitForTimeout(700); const has = () => t.pg.evaluate(() => JSON.stringify(localStorage)); const a = await has(); t.check('勾選時會記住程式草稿', a.includes('SecretPlant')); t.check('金鑰沒有存', !a.includes('sk-test-privacy')); await t.pg.uncheck('#keepcode'); await t.pg.waitForTimeout(700); const b = await has(); t.check('取消後程式與需求都清除', !b.includes('SecretPlant') && !b.includes('ABC-789')); await t.pg.reload(); await t.ready(); t.check('重新整理後不還原', !(await t.pg.inputValue('#code')).includes('SecretPlant')); t.actual('取消勾選後 localStorage 沒有程式碼、需求文字與金鑰');
    } },
  { id: 'AT-13.6', title: '手機上編輯並執行情境:每一步直式顯示', ref: '手冊 8、12',
    steps: ['以手機尺寸開啟「測試」頁', '改步驟 1 的設定輸入,執行情境', '把步驟 2 的預期輸出改成錯的,再執行一次'], expect: ['名稱、設定輸入、等待、預期輸出都看得到也改得了', '全部通過', '步驟 2 下方顯示失敗與實際值'],
    run: async t => {
      await t.mobile(); await t.tab('test'); await t.pg.waitForTimeout(300); const F = (i, k) => `#scnbody input[data-i="${i}"][data-k=${k}]`;
      const w = await t.pg.evaluate(() => ['name', 'set', 'n', 'expect'].map(k => Math.round(document.querySelector(`#scnbody input[data-i="0"][data-k=${k}]`).getBoundingClientRect().width))); t.check('名稱、設定輸入、預期輸出欄都有 180 px 以上', [w[0], w[1], w[3]].every(x => x >= 180) && w[2] >= 50); const o = await over(t); t.check('沒有水平捲動', o.sw <= o.cw + 1);
      await t.pg.fill(F(0, 'set'), 'start=TRUE; stop=FALSE'); await t.pg.tap('#tstbtn'); await t.until(() => /^\s*PASS/.test(document.getElementById('tstout').innerText)); t.check('修改後的情境通過', await t.pg.evaluate(() => JSON.parse(document.getElementById('scn').value).steps[0].set.stop === false));
      await t.pg.fill(F(1, 'expect'), 'motor=TRUE'); await t.pg.tap('#tstbtn'); await t.until(() => /^\s*FAIL/.test(document.getElementById('tstout').innerText)); const r = await t.pg.innerText('#scnbody tr.rrow.fail'); t.check('步驟 2 顯示失敗與實際值', /失敗/.test(r) && /motor=FALSE/.test(r)); t.actual(`欄寬 ${w.join(' / ')} px;步驟 2:${r}`);
      await t.pg.evaluate(() => { document.activeElement.blur(); document.querySelector('.scnq').scrollIntoView({ block: 'start' }); }); await t.pg.waitForTimeout(3600); await t.shot('13_6_mobile_test', { marks: [['#scnbody tr.main', '一步一塊:名稱、設定輸入、等待、預期輸出'], ['#scnbody tr.rrow.fail', '這一步的結果']], caption: '手機版情境測試' });
    } },
] };
