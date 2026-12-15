// E11 H0 瀏覽器驗證:S7-1200 模組正視圖模型庫(plc_st/web/hw/s7_1200/,由 `plc-st serve` 的 GET /hw/… 提供)。
// 本次沒有 UI 變更;這支在真正的瀏覽器裡載入隨套件的模型庫,確認 H3 機架視圖可以直接使用:
// index.json 40 個型號、每張 WebP 能解碼且大小 = index.json、燈號精靈圖在每顆燈的位置有顏色正確的主色(上半)
// 與替代色(下半,RUN/STOP 的 STOP 黃、DIAG / 類比故障紅)、燈以外全透明、底圖在燈的位置是熄燈;
// 再用與原型相同的做法(熄燈圖為底、亮的燈從精靈圖貼上 + 光暈)拼出示範機架並截圖。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e11_h0.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e11_h0') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });

// 測試頁(不屬於產品 UI):與 Web UI 同源,才能讀取模型圖像素
const PAGE = `<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>模型庫檢查</title>
<style>body{margin:0;background:#f4f6f8;color:#1d2329;font:14px/1.5 system-ui,"Noto Sans TC",sans-serif}
main{padding:16px}h1{font-size:18px;margin:0 0 4px}p{margin:0 0 12px;color:#5d6b78}
.rack{background:linear-gradient(#c9ced3,#b7bdc3);border-radius:8px;padding:10px 0;margin:0 0 16px;overflow-x:auto}
canvas{display:block}.grid{display:flex;flex-wrap:wrap;gap:14px 10px;align-items:flex-end}
.cell{display:flex;flex-direction:column;align-items:center;gap:4px;font-size:11px;color:#5d6b78}
.cell img{height:156px;background:#c9ced3;border-radius:4px}.cell.sb img{height:54px}
h2{font-size:15px;margin:16px 0 8px}</style></head><body><main id="m"></main></body></html>`;

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  await pg.route('**/__e11h0.html', r => r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: PAGE }));
  await pg.goto(URL0 + '__e11h0.html');

  // ---- 1. index.json + 每張圖解碼、大小 ----
  const idx = await pg.evaluate(async () => (await fetch('/hw/s7_1200/index.json')).json());
  const ids = Object.keys(idx.models);
  ok('E11H0-01 GET /hw/s7_1200/index.json:40 個型號(CPU 13、SM 18、SB 9)', ids.length === 40 &&
    ids.filter(i => idx.models[i].type === 'cpu').length === 13 && ids.filter(i => idx.models[i].type === 'sb').length === 9, ids.length);
  const sizes = await pg.evaluate(async idx => {
    const load = src => new Promise((ok, no) => { const im = new Image(); im.onload = () => ok(im); im.onerror = () => no(src); im.src = src; });
    const bad = []; let n = 0;
    for (const [id, m] of Object.entries(idx.models)) {
      const off = await load('/hw/s7_1200/' + m.off); n++;
      if (off.naturalWidth !== m.w || off.naturalHeight !== m.h) bad.push(id + ' off');
      if (m.leds_img) { const sp = await load('/hw/s7_1200/' + m.leds_img); n++; if (sp.naturalWidth !== m.w || sp.naturalHeight !== 2 * m.h) bad.push(id + ' leds'); }
    }
    const rail = await load('/hw/s7_1200/' + idx.rail.img); n++;
    if (rail.naturalWidth !== idx.rail.w || rail.naturalHeight !== idx.rail.h) bad.push('rail');
    return { n, bad };
  }, idx);
  ok('E11H0-02 每張 WebP 在瀏覽器解碼成功且像素大小 = index.json(底圖、燈號精靈圖、導軌)', sizes.bad.length === 0 && sizes.n === 40 + 38 + 1,
    `${sizes.n} 張;${sizes.bad.join(', ')}`);

  // ---- 2. 燈號精靈圖的每顆燈:位置、顏色、替代色、燈以外透明 ----
  const px = await pg.evaluate(async idx => {
    const load = src => new Promise(ok => { const im = new Image(); im.onload = () => ok(im); im.src = src; });
    const out = { leds: 0, alt: 0, wrongOn: [], wrongAlt: [], dark: [], opaque: 0, baseLit: [] };
    const hue = (r, g, b) => (g > r * 1.08 && g > b * 1.3) ? 'g' : (r > g * 1.6 && r > b * 1.6) ? 'r' : (r > b * 1.5 && g > b * 1.3) ? 'y' : '?';
    for (const [id, m] of Object.entries(idx.models)) {
      if (!m.leds_img) continue;
      const sp = await load('/hw/s7_1200/' + m.leds_img), off = await load('/hw/s7_1200/' + m.off);
      const c = document.createElement('canvas'); c.width = m.w; c.height = 2 * m.h;
      const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(sp, 0, 0);
      const d = x.getImageData(0, 0, m.w, 2 * m.h).data;
      const c2 = document.createElement('canvas'); c2.width = m.w; c2.height = m.h;
      const x2 = c2.getContext('2d', { willReadFrequently: true }); x2.drawImage(off, 0, 0);
      const d2 = x2.getImageData(0, 0, m.w, m.h).data;
      const at = (arr, w, X, Y) => { const i = (Math.round(Y) * w + Math.round(X)) * 4; return [arr[i], arr[i + 1], arr[i + 2], arr[i + 3]]; };
      const mask = new Uint8Array(m.w * 2 * m.h);
      for (const L of m.leds) {
        out.leds++;
        const cx = L.x + L.w / 2, cy = L.y + L.h / 2;
        const [r, g, b2, a] = at(d, m.w, cx, cy), lum = r + g + b2;
        const [r0, g0, b0] = at(d2, m.w, cx, cy);
        if (a < 200 || hue(r, g, b2) !== L.on) out.wrongOn.push(`${id} ${L.id} rgba(${r},${g},${b2},${a}) ≠ ${L.on}`);
        if (lum < (r0 + g0 + b0) + 150) out.dark.push(`${id} ${L.id}`);
        if (r0 + g0 + b0 > 330) out.baseLit.push(`${id} ${L.id}`);
        if (L.alt) {
          out.alt++;
          const [ra, ga, ba, aa] = at(d, m.w, cx, cy + m.h);
          if (aa < 200 || hue(ra, ga, ba) !== L.alt) out.wrongAlt.push(`${id} ${L.id} rgba(${ra},${ga},${ba},${aa}) ≠ ${L.alt}`);
        }
        for (const dy of L.alt ? [0, m.h] : [0]) {
          for (let Y = Math.floor(L.y) - idx.led_pad_px - 1; Y <= L.y + L.h + idx.led_pad_px + 1; Y++)
            for (let X = Math.floor(L.x) - idx.led_pad_px - 1; X <= L.x + L.w + idx.led_pad_px + 1; X++)
              if (X >= 0 && X < m.w && Y >= 0 && Y < m.h) mask[(Y + dy) * m.w + X] = 1;
        }
      }
      for (let i = 0; i < m.w * 2 * m.h; i++) if (!mask[i] && d[i * 4 + 3] > 8) out.opaque++;
    }
    return out;
  }, idx);
  ok('E11H0-03 每顆燈在精靈圖上半有主色(綠 / 黃 / 紅,顏色與 index.json 相同)', px.wrongOn.length === 0 && px.leds === 579,
    `${px.leds} 顆;${px.wrongOn.slice(0, 4).join('; ')}`);
  ok('E11H0-04 有替代色的燈在下半顯示替代色(CPU RUN/STOP 黃、SM DIAG 與類比通道紅)', px.wrongAlt.length === 0 && px.alt === 13 + 18 + 28,
    `${px.alt} 顆;${px.wrongAlt.slice(0, 4).join('; ')}`);
  ok('E11H0-05 亮燈比底圖同位置亮、底圖在燈的位置是熄燈', px.dark.length === 0 && px.baseLit.length === 0,
    `${px.dark.slice(0, 3).join(', ')} ${px.baseLit.slice(0, 3).join(', ')}`);
  ok('E11H0-06 精靈圖在燈以外的區域全透明(只放燈號區塊,檔案小)', px.opaque === 0, `${px.opaque} 個不透明像素`);

  // ---- 3. 拼出示範機架(與原型相同:熄燈圖為底 + 亮的燈從精靈圖貼上 + 光暈),SB 疊在 CPU 的 SB 位置 ----
  const rack = await pg.evaluate(async idx => {
    const load = src => new Promise(ok => { const im = new Image(); im.onload = () => ok(im); im.src = '/hw/s7_1200/' + src; });
    const order = ['CPU 1214C DC/DC/DC', 'SM 1221 DI16', 'SM 1222 DQ16', 'SM 1231 AI4', 'SM 1232 AQ2'];
    const SB = 'SB 1223 DI2/DQ2';
    const on = { 'CPU 1214C DC/DC/DC': ['RUN', 'P1.LINK', 'DI.0', 'DI.3', 'DI.9', 'DQ.0', 'DQ.5', 'DQ.8'],
      'SM 1221 DI16': ['DIAG', 'DI.0', 'DI.1', 'DI.6', 'DI.12'], 'SM 1222 DQ16': ['DIAG', 'DQ.0', 'DQ.4', 'DQ.10', 'DQ.11'],
      'SM 1231 AI4': ['DIAG', 'AI.0', 'AI.1', 'AI.2'], 'SM 1232 AQ2': ['DIAG', 'AQ.0'], [SB]: ['DI.0', 'DQ.1'] };
    const alt = { 'SM 1231 AI4': ['AI.3'], 'SM 1232 AQ2': ['AQ.1'] };  // AI.3 斷線 / AQ.1 故障 → 紅
    const COL = { g: '40,255,90', y: '255,176,0', r: '255,40,30' };
    const m = document.getElementById('m');
    m.innerHTML = '<h1>S7-1200 模組正視圖模型庫(E11 H0)</h1><p>由 /hw/s7_1200/ 的 WebP 拼出的示範機架:CPU 1214C DC/DC/DC + SB 1223 DI2/DQ2 + SM 1221 DI16 / SM 1222 DQ16 / SM 1231 AI4 / SM 1232 AQ2(上:RUN;下:STOP,AI.3 / AQ.1 故障紅)。自行建模的示意外觀,不含廠商商標。</p>';
    const total = order.reduce((s, id) => s + idx.models[id].w, 0) + 150;
    const H = idx.models[order[0]].h;
    const rail = await load(idx.rail.img);
    const imgs = {};
    for (const id of [...order, SB]) imgs[id] = { off: await load(idx.models[id].off), sp: await load(idx.models[id].leds_img) };
    const draw = (stop) => {
      const wrap = document.createElement('div'); wrap.className = 'rack';
      const c = document.createElement('canvas'); c.width = total; c.height = H; c.style.width = (total / 2) + 'px';
      wrap.appendChild(c); m.appendChild(wrap);
      const x = c.getContext('2d');
      for (let X = 0; X < total; X += idx.rail.w) x.drawImage(rail, X, idx.rail.y);
      const glows = [];
      const put = (id, ox, oy) => {
        const md = idx.models[id], im = imgs[id];
        x.drawImage(im.off, ox, oy);
        const p = idx.led_pad_px;
        for (const L of md.leds) {
          let state = (on[id] || []).includes(L.id) ? 'on' : (alt[id] || []).includes(L.id) ? 'alt' : null;
          if (L.id === 'RUN') state = stop ? 'alt' : 'on';
          if (!state) continue;
          const sy = L.y - p + (state === 'alt' ? md.h : 0);
          x.drawImage(im.sp, L.x - p, sy, L.w + 2 * p, L.h + 2 * p, ox + L.x - p, oy + L.y - p, L.w + 2 * p, L.h + 2 * p);
          glows.push([ox + L.x + L.w / 2, oy + L.y + L.h / 2, Math.max(L.w, L.h) * 1.5, COL[state === 'alt' ? L.alt : L.on]]);
        }
      };
      let X = 0;
      for (const id of order) {
        put(id, X, 0);
        const sb = idx.models[id].sb_area;
        if (sb) put(SB, X + sb.x, sb.y);
        X += idx.models[id].w;
      }
      x.globalCompositeOperation = 'lighter';
      for (const [cx, cy, r, rgb] of glows) {
        const g = x.createRadialGradient(cx, cy, 0, cx, cy, r);
        g.addColorStop(0, `rgba(${rgb},0.32)`); g.addColorStop(1, `rgba(${rgb},0)`);
        x.fillStyle = g; x.fillRect(cx - r, cy - r, 2 * r, 2 * r);
      }
      return glows.length;
    };
    const lit = [draw(false), draw(true)];
    // 型號一覽(底圖)
    const sec = (title, type) => {
      const h = document.createElement('h2'); h.textContent = title; m.appendChild(h);
      const g = document.createElement('div'); g.className = 'grid'; m.appendChild(g);
      for (const [id, md] of Object.entries(idx.models)) {
        if (md.type !== type || (type === 'cpu' && !/DC\/DC\/DC/.test(id))) continue;
        const cell = document.createElement('div'); cell.className = 'cell' + (type === 'sb' ? ' sb' : '');
        cell.innerHTML = `<img alt="${id}" src="/hw/s7_1200/${md.off}"><span>${id}</span>`; g.appendChild(cell);
      }
    };
    sec('CPU(各系列 DC/DC/DC;AC/DC/RLY、DC/DC/RLY 版本另有各自的圖)', 'cpu');
    sec('擴充模組 SM(18 種)', 'sm');
    sec('訊號板 SB(9 種,疊在 CPU 中央的 SB 位置)', 'sb');
    await Promise.all([...document.images].map(im => im.decode()));
    return { lit, width: total };
  }, idx);
  ok('E11H0-07 拼出示範機架:CPU + SB + 4 個 SM + 導軌,RUN / STOP 兩種狀態都畫得出來', rack.lit[0] === rack.lit[1] && rack.lit[0] === 28 && rack.width > 1300,
    JSON.stringify(rack));
  await pg.waitForTimeout(300);
  const rk = await pg.$$('.rack');
  await rk[0].screenshot({ path: S + '01_rack_run.png' });
  await pg.evaluate(() => window.scrollTo(0, 0));
  await pg.screenshot({ path: S + '02_library.png', fullPage: true });

  ok('E11H0-08 沒有 JavaScript 錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} passed`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();
