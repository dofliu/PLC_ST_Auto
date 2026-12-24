// 測試影片錄製框架:真實操作 Web UI 並錄下畫面(不是示意動畫)。
//
// - Xvfb 虛擬螢幕 2880×1440 + 有視窗的 Chromium(kiosk,DSF 2 → 版面等同 1440×720)+ ffmpeg x11grab 30 fps 無損擷取;
//   合成時縮成 1920×960(超取樣,字很銳利),放大特寫 1.5 倍以內仍是原生解析度。
// - 畫面與字幕分離:錄製時只記事件(字幕、測試案例、通過的檢查、放大、加速區段)到 timeline.json,
//   字幕帶由 cards.js 算圖、compose.py 合成 —— 改字幕不用重錄。
// - 每個場景獨立:setup() 先把系統狀態準備好(不錄),run() 才開始錄;可只重錄一個場景(--only)。
// - 「✔」一定來自 R.check() 真的檢查過畫面狀態;不成立就中止錄製,影片裡不會出現沒驗證過的通過。
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const VW = 1440, VH = 720, DSF = 2, FPS = 30, MINCAP = 3.8;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ease = t => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;

// 頁面內的游標與點擊漣漪(Xvfb 沒有系統游標);pointer-events:none 不影響操作
const OVERLAY = `(() => {
  if (window.__cur) return;
  const mk = () => {
    if (!document.body || document.getElementById('__cur')) return;
    const st = document.createElement('style');
    st.textContent = '#__cur{position:fixed;left:0;top:0;width:26px;height:26px;z-index:2147483646;pointer-events:none;filter:drop-shadow(0 1px 2px rgba(0,0,0,.45))}'
      + '.__rip{position:fixed;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;z-index:2147483645;pointer-events:none;border:3px solid #ff8a00;animation:__rip .55s ease-out forwards}'
      + '@keyframes __rip{from{transform:scale(.6);opacity:.95}to{transform:scale(4.2);opacity:0}}'
      + '#__sync{position:fixed;inset:0;background:#ff00ff;z-index:2147483647;pointer-events:none}';
    document.head.appendChild(st);
    const c = document.createElement('div'); c.id = '__cur';
    c.innerHTML = '<svg viewBox="0 0 26 26" width="26" height="26"><path d="M4 2l0 18 5-4.6 3.4 7.6 3.4-1.5-3.4-7.4 6.8-.3z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.body.appendChild(c);
    const pos = JSON.parse(sessionStorage.getItem('__curpos') || '[720,360]');
    const put = (x, y) => { c.style.transform = 'translate(' + (x - 4) + 'px,' + (y - 2) + 'px)'; };
    put(pos[0], pos[1]);
    addEventListener('mousemove', e => { put(e.clientX, e.clientY); try { sessionStorage.setItem('__curpos', JSON.stringify([e.clientX, e.clientY])); } catch (x) {} }, true);
    addEventListener('mousedown', e => { const r = document.createElement('div'); r.className = '__rip'; r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px'; document.body.appendChild(r); setTimeout(() => r.remove(), 600); }, true);
    // 瀏覽器原生的提示框(title)在虛擬螢幕上會出現在錯的位置,錄影時不顯示;介面自己的提示不受影響
    addEventListener('mouseover', e => { for (let n = e.target; n && n.hasAttribute; n = n.parentElement) if (n.hasAttribute('title')) n.removeAttribute('title'); }, true);
    window.__cur = true;
  };
  if (document.body) mk(); else addEventListener('DOMContentLoaded', mk);
})()`;

class Recorder {
  constructor(o) {
    this.out = path.resolve(o.out); this.url = o.url; this.disp = o.display || ':95'; this.scale = o.scale || 1;
    fs.mkdirSync(this.out, { recursive: true });
    this.pos = [720, 360]; this.errs = [];
  }

  async start() {
    this.xvfb = spawn('Xvfb', [this.disp, '-screen', '0', `${VW * DSF}x${VH * DSF}x24`, '-nocursor'], { stdio: 'ignore' });
    await sleep(900);
    const prof = path.join(this.out, 'profile'); fs.rmSync(prof, { recursive: true, force: true });
    this.ctx = await chromium.launchPersistentContext(prof, {
      headless: false, viewport: null, locale: 'zh-TW', acceptDownloads: true,
      env: { ...process.env, DISPLAY: this.disp, LANG: 'zh_TW.UTF-8', LANGUAGE: 'zh_TW' },
      args: [`--app=${this.url}`, '--kiosk', `--force-device-scale-factor=${DSF}`, `--window-size=${VW},${VH}`, '--window-position=0,0',
        '--lang=zh-TW', '--disable-features=Translate,TranslateUI', '--no-first-run'],
      ignoreDefaultArgs: ['--enable-automation'],
    });
    await this.ctx.addInitScript(OVERLAY);
    this.pg = this.ctx.pages()[0];
    this.pg.on('pageerror', e => this.errs.push(String(e)));
    this.pg.on('dialog', d => { this.lastDialog = d.message(); d.accept(); });
    await this.pg.reload(); await this.ready();
    const dim = await this.pg.evaluate(() => [innerWidth, innerHeight, devicePixelRatio]);
    if (dim.join() !== [VW, VH, DSF].join()) throw new Error('視窗大小不符:' + dim);
  }

  async stop() { try { await this.ctx.close(); } finally { this.xvfb.kill(); } }

  ready() { return this.pg.waitForFunction("document.querySelectorAll('#profile option').length>3"); }

  // 清空瀏覽器記憶並寫入這個場景需要的狀態(localStorage,鍵不含 plcst. 前綴),重新載入
  async reset(store = {}) {
    await this.pg.goto(this.url + 'api/version');              // 先離開頁面:離開時會存草稿,在原頁面清空會被寫回去
    await this.pg.evaluate(s => { Object.keys(localStorage).forEach(k => localStorage.removeItem(k)); for (const k in s) localStorage.setItem('plcst.' + k, JSON.stringify(s[k])); }, store);
    await this.pg.goto(this.url); await this.ready(); await this.pg.waitForTimeout(400);
  }

  now() { return (performance.now() - this.t0) / 1000; }

  ev(type, data = {}) { this.events.push({ t: +this.now().toFixed(3), type, ...data }); }

  async scene(sc) {
    const file = path.join(this.out, sc.id + '.mkv'), pg = this.pg;
    fs.rmSync(path.join(this.out, sc.id + '.json'), { force: true });   // 重錄失敗或還沒錄完時不留舊的事件檔:否則合成會把舊字幕配上新畫面
    if (sc.setup) await sc.setup(this);
    this.pos = [860, 34]; await pg.mouse.move(...this.pos);       // 準備階段的滑鼠停在哪裡都不影響開場畫面
    await pg.evaluate(() => { const t = document.getElementById('toasts'); if (t) t.innerHTML = ''; });
    // 同步:先蓋滿洋紅色,擷取開始後移除;compose.py 以最後一格洋紅的下一格當 t = 0
    await pg.evaluate(() => { const d = document.createElement('div'); d.id = '__sync'; document.body.appendChild(d); });
    await sleep(150);
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'x11grab', '-draw_mouse', '0', '-thread_queue_size', '512', '-framerate', String(FPS),
      '-video_size', `${VW * DSF}x${VH * DSF}`, '-i', this.disp, '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '0', file], { stdio: ['pipe', 'inherit', 'inherit'] });
    const closed = new Promise(r => ff.on('close', r));
    await sleep(900);
    await pg.evaluate(() => new Promise(r => { document.getElementById('__sync').remove(); requestAnimationFrame(() => requestAnimationFrame(r)); }));
    this.t0 = performance.now(); this.events = []; this.capT = null; this.skipped = 0;
    let err = null;
    try { await sc.run(this); await this.capWait(); } catch (e) { err = e; }
    this.ev('end');
    await sleep(250);
    ff.stdin.write('q'); await closed;
    if (err) { await pg.screenshot({ path: path.join(this.out, sc.id + '_error.png') }).catch(() => {}); throw err; }
    const rec = { id: sc.id, title: sc.title, title_en: sc.title_en, file: path.basename(file), events: this.events };
    fs.writeFileSync(path.join(this.out, sc.id + '.json'), JSON.stringify(rec, null, 1));
    console.log(`✔ ${sc.id} ${sc.title}  ${this.now().toFixed(1)} s · ${this.events.filter(e => e.type === 'check').length} 項檢查`);
    return rec;
  }

  // ---- 字幕 / 測試案例 / 檢查 ----
  // 字幕在成片至少停留 MINCAP 秒(加速區段以壓縮後的時間計);上一句還沒看完就等一下再換
  async cap(zh, en) { await this.capWait(); this.ev('cap', { zh, en }); this.capT = this.outNow(); }
  async capWait() { if (this.capT != null) await sleep(Math.max(0, MINCAP - (this.outNow() - this.capT)) * 1000); }
  outNow() { return this.now() - this.skipped; }
  tc(id, zh, en) { this.ev('tc', { id, zh, en }); }
  // cond:布林值,或 page.evaluate 的函式;label 顯示在畫面右側「✔ …」
  async check(label, cond, arg) {
    const ok = typeof cond === 'function' ? await this.pg.evaluate(cond, arg) : cond;
    if (!ok) throw new Error('檢查不成立:' + label);
    this.ev('check', { label });
  }
  async until(label, fn, timeout = 30000, arg) { await this.pg.waitForFunction(fn, arg, { timeout }); if (label) this.ev('check', { label }); }

  // ---- 操作 ----
  async box(sel) {
    if (Array.isArray(sel)) return { x: sel[0], y: sel[1], width: 0, height: 0 };
    const el = typeof sel === 'string' ? this.pg.locator(sel).first() : sel;
    const b = await el.boundingBox(); if (!b) throw new Error('找不到元素:' + sel); return b;
  }
  // 元素不在畫面內(或被蓋住)時先平滑捲動過去 —— 不會點到看不見的位置
  async reveal(sel) {
    if (Array.isArray(sel)) return;
    const el = typeof sel === 'string' ? this.pg.locator(sel).first() : sel, b = await el.boundingBox();
    const vis = b && await el.evaluate((e, [x, y]) => { const t = document.elementFromPoint(x, y); return !!t && (e === t || e.contains(t) || t.contains(e)); }, [b.x + b.width / 2, b.y + b.height / 2]);
    if (!vis) { await el.evaluate(e => e.scrollIntoView({ block: 'center', behavior: 'smooth' })); await sleep(700); }
  }
  async move(sel, { ms = 650, dx = 0.5, dy = 0.5 } = {}) {
    await this.reveal(sel);
    const b = await this.box(sel), x = b.x + b.width * dx, y = b.y + b.height * dy, [x0, y0] = this.pos, d = Math.hypot(x - x0, y - y0);
    const T = Math.max(180, Math.min(ms, 220 + d * 0.9)), t0 = performance.now();
    for (;;) { const t = Math.min(1, (performance.now() - t0) / T), k = ease(t);
      await this.pg.mouse.move(x0 + (x - x0) * k, y0 + (y - y0) * k - Math.sin(Math.PI * k) * Math.min(26, d * 0.05)); if (t >= 1) break; await sleep(8); }
    this.pos = [x, y];
  }
  async click(sel, o = {}) { await this.move(sel, o); await sleep(o.pre ?? 120); await this.pg.mouse.down(); await sleep(60); await this.pg.mouse.up(); await sleep(o.post ?? 260); }
  async select(sel, value) { await this.move(sel); await sleep(120); await this.pg.selectOption(sel, value); await sleep(260); }
  // 逐字輸入(看得出在打字);long = 貼上整段
  async type(sel, text, { cps = 24, clear = true } = {}) {
    await this.click(sel, { post: 80 }); if (clear) { await this.pg.keyboard.press('Control+A'); await this.pg.keyboard.press('Delete'); }
    for (const ch of text) { await this.pg.keyboard.insertText(ch); await sleep(1000 / cps); }
  }
  async paste(sel, text) { await this.click(sel, { post: 120 }); await this.pg.keyboard.press('Control+A'); await this.pg.keyboard.insertText(text); await sleep(200); }
  // 平滑捲動頁籤內容區(讓 sel 到容器內 at 比例處)
  async scroll(sel, { at = 0.08, ms = 900, cont = '#tabpane' } = {}) {
    await this.pg.evaluate(async ([s, a, T, c]) => {
      const el = typeof s === 'string' ? document.querySelector(s) : null; if (!el) throw new Error('scroll: ' + s);
      let box = el.parentElement; while (box && !(box.scrollHeight > box.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
      box = box || document.scrollingElement;
      const top = box === document.scrollingElement ? 0 : box.getBoundingClientRect().top, y0 = box.scrollTop;
      const y1 = Math.max(0, Math.min(box.scrollHeight - box.clientHeight, y0 + el.getBoundingClientRect().top - top - box.clientHeight * a));
      const t0 = performance.now(), ez = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      await new Promise(r => { const f = () => { const t = Math.min(1, (performance.now() - t0) / T); box.scrollTop = y0 + (y1 - y0) * ez(t); t < 1 ? requestAnimationFrame(f) : r(); }; f(); });
    }, [sel, at, ms, cont]);
    await sleep(120);
  }
  hold(ms) { return sleep(ms); }
  // 放大特寫:sel 元素(或 [x,y,w,h] CSS px)填滿畫面;null = 還原。只記事件,由合成時縮放
  async zoom(sel, { pad = 14, ms = 650, max = 1.9 } = {}) {
    if (!sel) { this.ev('zoom', { rect: null, ms }); await sleep(ms); return; }
    let r = Array.isArray(sel) && sel.length === 4 ? { x: sel[0], y: sel[1], width: sel[2], height: sel[3] } : await this.box(sel);
    let w = r.width + pad * 2, h = r.height + pad * 2; const cx = r.x + r.width / 2, cy = r.y + r.height / 2;
    w = Math.max(w, h * 2, VW / max); h = w / 2; if (w >= VW) { w = VW; h = VH; }
    const x = Math.max(0, Math.min(VW - w, cx - w / 2)), y = Math.max(0, Math.min(VH - h, cy - h / 2));
    this.ev('zoom', { rect: [x, y, w, h].map(v => +v.toFixed(1)), ms }); await sleep(ms);
  }
  // 等待區段(例:真實 LLM 回應)在成片壓縮成 max 秒,畫面右上角標示實際秒數
  async fast(label, max, fn) { this.ev('fast', { label, max }); const t = this.now(); const r = await fn(), real = this.now() - t; this.ev('fastend', { real: +real.toFixed(1) }); this.skipped += Math.max(0, real - max); return r; }
}

module.exports = { Recorder, sleep, VW, VH, DSF, FPS };
