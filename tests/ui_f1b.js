// F1b 手冊 / README 稽核的 UI E2E:
//  01 介面總覽(1440×900):載入多軸範例並逐一驗證後,在畫面上標出 ①–⑥ 六個區域(手冊第 2 節的區域表)
//  02 雙頁籤(1920×1080):左欄「模擬」(機架回放 + 釘選波形)、右欄「測試」(情境 PASS + CASE 覆蓋率)—— README 首圖、手冊第 12 節
//  手冊第 2 節「各頁籤的卡片」與 2.1「功能索引」寫到的每個 Web UI 位置,都對得到畫面上的元件,而且在該頁籤之內;
//  狀態列四個膠囊的行為(檢查 → 問題抽屜、模擬 / 情境 / LLM → 對應頁籤)、Alt+1~6 切換頁籤。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_f1b.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/f1b') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });
// 一次上升循環(同 ui_e12b.js):現場輸入正常、荷重 5 t、第 5 週期按上升鈕 0.2 s;其餘輸入由設備回授規則跟隨
const EVENTS = ['0:I_EStopOk=TRUE', '0:I_GuardOk=TRUE', '0:I_StopOk=TRUE', '0:AI_Load=6912', '5:I_RaisePB=TRUE', '7:I_RaisePB=FALSE'].join('\n');
const PINS = ['seq', 'I_RaisePB', 'Q_Ax1_Unlock', 'I_Ax1_Unlocked', 'Q_Ax1_BrakeRel', 'Q_Ax1_Up', 'I_Ax1_TopSw', 'Q_Ax3_Up', 'I_Ax3_TopSw', 'Q_RunLamp'];
// 手冊第 2 節:頁籤 → 該頁籤內必須找得到的元件(卡片 / 按鈕 / 欄位)
const WHERE = {
  gen: ['#genmode_s', '#genmode_w', '#req', '#tags', '#tagpv', '#wsexsel', '#wsexbtn', '#userag', '#usescn', '#genbtn', '#gensafe', '#genasm', '#gentl'],
  sim: ['#sim_run', '#sim_step', '#sim_power', '#simspeed', '#io', '#usefb', '#rackcard', '#rkjson', '#rkch', '#rkais', '#batchbox', '#dur', '#longmode', '#wsigbar'],
  test: ['#scnmode_t', '#scnmode_j', '#scninv', '#fbbox', '#scnfile', '#tstbtn', '#tstcov'],
  exp: ['#exprack', '#expasm', '#expcards', '#expsafe'],
  rag: ['#ragsamplebtn'],
  set: ['#prov', '#model', '#base', '#key', '#rounds', '#maxtok', '#pricein', '#priceout', '#aboutcard'],
};

(async () => {
  const b = await chromium.launch();
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const errs = [];
  const open = async (w, h) => {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 2 });
    const pg = await ctx.newPage(); pg.on('pageerror', e => errs.push(String(e))); pg.on('dialog', d => d.accept());
    const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
    await pg.goto(URL0); await ready();
    await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
    await pg.reload(); await ready();
    return { ctx, pg };
  };
  const loadLift4 = async pg => {      // 多 POU 工作區 → 範例「四柱同步升降平台」→ 逐一產生 / 驗證(既有程式碼,不需 LLM)
    await pg.click('#genmode_w'); await pg.selectOption('#wsexsel', 'lift4'); await pg.click('#wsexbtn');
    await pg.waitForFunction("document.querySelectorAll('#wstabs button').length===3");
    // 範例的機架組態送伺服器檢查之後才顯示「已載入範例」提示(載入流程結束)
    await pg.waitForFunction(() => [...document.querySelectorAll('#toasts .toast')].some(t => t.textContent.includes('已載入範例「四柱同步升降平台」')), null, { timeout: 15000 });
    await pg.click('#genbtn');
    await pg.waitForFunction("document.getElementById('genstop').hidden && /✔|✘|已停止/.test(document.getElementById('genst').textContent)", null, { timeout: 90000 });
    return pg.innerText('#genst');
  };
  const T = (pg, t) => pg.click(`#nav button[data-t=${t}]`);
  const clearToasts = pg => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });

  // ---- 1. 介面總覽 1440×900 ----
  {
    const { ctx, pg } = await open(1440, 900);
    const g = await loadLift4(pg);
    ok('F1B-01 多軸範例逐一驗證完成、合併 360 行放進編輯器(介面總覽的畫面)', g.includes('工作區完成') && g.includes('合併 360 行'), g);

    // 頁籤 → 元件:每個元件存在,而且在該頁籤的內容區之內
    const miss = [];
    for (const [t, sels] of Object.entries(WHERE)) {
      for (const s of sels) {
        const inTab = await pg.evaluate(([s, t]) => { const e = document.querySelector(s); return !!e && !!e.closest('#tab_' + t); }, [s, t]);
        if (!inTab) miss.push(`${t}:${s}`);
      }
    }
    const n = Object.values(WHERE).reduce((a, x) => a + x.length, 0);
    ok(`F1B-02 手冊第 2 節列出的 ${n} 個介面元件都在所寫的頁籤內`, !miss.length, miss.join(', ') || `${n} 個`);

    // 狀態列:檢查 → 開問題抽屜;模擬 / 情境 / LLM → 對應頁籤
    const cur = () => pg.evaluate(() => document.querySelector('#nav button.on').dataset.t);
    const closeDrawer = () => pg.evaluate(() => { if (!document.getElementById('chkout').hidden) openDrawer(); });   // openDrawer() 無引數 = 切換
    await closeDrawer(); await pg.click('#st_chk');
    const drawerOpen = await pg.getAttribute('#drawer [aria-controls=chkout]', 'aria-expanded');
    await pg.click('#st_run'); const t1 = await cur();
    await pg.click('#st_tst'); const t2 = await cur();
    await pg.click('#st_llm'); const t3 = await cur();
    ok('F1B-03 狀態列:「檢查」打開問題抽屜、「模擬」「情境」「LLM」切到模擬 / 測試 / 設定頁', drawerOpen === 'true' && t1 === 'sim' && t2 === 'test' && t3 === 'set', `${drawerOpen} ${t1} ${t2} ${t3}`);
    await closeDrawer();

    // Alt+1~6
    const order = [];
    for (let k = 1; k <= 6; k++) { await pg.keyboard.press('Alt+' + k); await pg.waitForTimeout(60); order.push(await cur()); }
    ok('F1B-04 Alt+1~6 依序切到 產生 / 模擬 / 測試 / 匯出 / 文件 / 設定', order.join() === 'gen,sim,test,exp,rag,set', order.join());

    // 頂列:Profile(多軸範例改為 siemens-s7-1200)、雙頁籤(1440 px 時隱藏或停用)、主題
    const top = await pg.evaluate(() => ({ prof: document.getElementById('profile').value, theme: document.getElementById('themelbl').textContent,
      dual: getComputedStyle(document.getElementById('dualbtn')).display }));
    ok('F1B-05 頂列:Profile = siemens-s7-1200(範例套用)、主題「自動」、雙頁籤按鈕在 < 1600 px 時不顯示', top.prof === 'siemens-s7-1200' && top.theme === '自動' && top.dual === 'none', JSON.stringify(top));

    // 標出六個區域(只畫在截圖上,不影響操作)
    await T(pg, 'gen'); await clearToasts(pg);
    await pg.evaluate(() => { document.getElementById('wst2').click();
      const t = document.getElementById('tab_gen'); t.scrollTop += document.getElementById('wstabs').getBoundingClientRect().top - t.getBoundingClientRect().top - 12; });
    await pg.waitForTimeout(200);
    const marks = await pg.evaluate(() => {
      const regions = [['header', '①'], ['#statusbar', '②'], ['#nav', '③'], ['#codepane', '④'], ['#tabpane', '⑤'], ['#drawer', '⑥']];
      const ov = document.createElement('div'); ov.id = 'f1bmarks';
      ov.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:99999';
      const out = [];
      for (const [sel, n] of regions) {
        const r = document.querySelector(sel).getBoundingClientRect();
        const box = document.createElement('div');
        box.style.cssText = `position:fixed;left:${r.left + 2}px;top:${r.top + 2}px;width:${r.width - 4}px;height:${r.height - 4}px;border:2.5px dashed #e8590c;border-radius:6px`;
        const tag = document.createElement('div'); tag.textContent = n;
        // ① 放在 Profile 下拉的左邊(右端是主題鈕)、③ 放在導覽列下方,其他放在區域右上角
        const pr = document.getElementById('profile').getBoundingClientRect();
        const tx = sel === 'header' ? pr.left - 40 : sel === '#nav' ? r.left + r.width / 2 - 15 : r.right - 40,
          ty = sel === '#nav' ? r.bottom - 40 : r.top + (r.height > 60 ? 6 : r.height / 2 - 15);
        tag.style.cssText = `position:fixed;left:${tx}px;top:${ty}px;width:30px;height:30px;border-radius:50%;background:#e8590c;color:#fff;font:700 20px/30px system-ui;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.35)`;
        ov.append(box, tag); out.push(sel + ':' + Math.round(r.width) + 'x' + Math.round(r.height));
      }
      document.body.append(ov); return out;
    });
    ok('F1B-06 六個區域都有大小(頂列、狀態列、頁籤導覽、程式碼、頁籤內容、問題 / 輸出)', marks.length === 6 && marks.every(m => !/:0x|x0$/.test(m)), marks.join(' '));
    await pg.screenshot({ path: S + '01_overview_annotated.png' });
    await pg.evaluate(() => document.getElementById('f1bmarks').remove());
    await ctx.close();
  }

  // ---- 2. 雙頁籤 1920×1080:模擬(機架回放 + 釘選波形)+ 測試(情境 PASS + CASE 覆蓋率) ----
  {
    const { ctx, pg } = await open(1920, 1080);
    await loadLift4(pg);
    await T(pg, 'test'); await pg.click('#tstbtn');
    await pg.waitForFunction(() => /^(PASS|FAIL|STError)/.test(document.getElementById('tstout').textContent), null, { timeout: 60000 });
    const pill = await pg.textContent('#st_tst');
    ok('F1B-07 「測試」頁:多軸整合情境 PASS 38/38、CASE 100%', pill.includes('PASS 38/38') && pill.includes('CASE 100%'), pill);
    await T(pg, 'sim');
    await pg.waitForFunction(() => document.getElementById('rkbadge').textContent.startsWith('已綁定'), null, { timeout: 10000 }).catch(() => {});
    await pg.evaluate(ev => { document.getElementById('batchbox').open = true; document.getElementById('events').value = ev; document.getElementById('cycles').value = '110';
      document.getElementById('scan').value = '100'; document.getElementById('dur').value = ''; longUi(); }, EVENTS);
    await pg.click('#batchbtn');
    await pg.waitForFunction(() => sim.mode === 'replay' && lastWave && lastWave.rows.length === 110, null, { timeout: 20000 });
    await pg.evaluate(ps => { wsig.pins = ps.map(x => x.toLowerCase()); wsig.view = 'pin'; wsigApply(); document.getElementById('batchbox').open = false; }, PINS);
    await pg.evaluate(() => { dualToggle(true); setTab2('test'); setSplit(28); document.getElementById('rkcfgbox').open = false; });
    await pg.waitForTimeout(300);
    const dual = await pg.evaluate(() => ({ on: document.body.classList.contains('dual'),
      vis: ['tab_sim', 'tab_test'].map(id => { const r = document.getElementById(id).getBoundingClientRect(); return Math.round(r.left) + '+' + Math.round(r.width); }) }));
    const [sl, tl] = dual.vis.map(v => v.split('+').map(Number));
    ok('F1B-08 雙頁籤(1920 px):左欄模擬、右欄測試並排顯示', dual.on && sl[1] > 300 && tl[1] > 300 && tl[0] > sl[0] + sl[1] - 5, JSON.stringify(dual));
    // 游標停在上升途中(第 45 週期):機架回放那個週期的燈號
    await pg.evaluate(() => { const t = document.getElementById('tab_sim'); t.scrollTop += document.getElementById('rackcard').getBoundingClientRect().top - t.getBoundingClientRect().top - 8;
      document.getElementById('tstcov').scrollIntoView({ block: 'end' }); });
    await pg.waitForTimeout(200);
    const r = await pg.evaluate(() => { const c = document.getElementById('wave').getBoundingClientRect(); return { x: c.left, y: c.top, w: c.width, span: wv.span, i0: wv.i0 }; });
    if (r.y > 0 && r.y < 1060) { await pg.mouse.move(r.x + 132 + (45 - r.i0 + 0.5) * (r.w - 142) / r.span, r.y + 30); await pg.waitForTimeout(150); }
    const on = await pg.evaluate(() => [...document.querySelectorAll('#rkstage .rkled.on')].length);
    ok('F1B-09 機架燈號跟著批次回放(有亮燈)', on > 10, `${on} 顆亮燈`);
    await clearToasts(pg);
    await pg.screenshot({ path: S + '02_dual_sim_test.png' });
    await ctx.close();
  }

  ok('F1B-10 全程沒有 JS 例外', !errs.length, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  console.log(`${pass}/${res.length} PASS`);
  process.exit(pass === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(1); });
