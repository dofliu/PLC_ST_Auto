// 字幕帶(1920×120)與片頭 / 流程 / 結果 / 片尾卡片算圖。compose.py --states 先產生 cards/bands.json,再執行:
//   NODE_PATH=$(npm root -g) node promo/test_video/cards.js <工作資料夾> [--only bands|cards|<卡片名>]
// 卡片內容在 cards.json(環境變數 CARDS 可指定另一支影片的檔案)(數字來自測試報告,改了重跑即可);動畫以固定時間 t 算每一格,結果可重現。
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const work = path.resolve(process.argv[2]), only = (process.argv.indexOf('--only') > 0) ? process.argv[process.argv.indexOf('--only') + 1] : '';
const OUT = path.join(work, 'cards'), FPS = 30;
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const FONT = `font-family:Inter,"Noto Sans TC","Noto Sans CJK TC","WenQuanYi Zen Hei",sans-serif`;

const BAND_CSS = `*{box-sizing:border-box;margin:0}body{width:1920px;height:120px;overflow:hidden;background:#0e1a2b;color:#fff;${FONT}}
.b{display:grid;grid-template-columns:330px 1fr 440px;height:120px;align-items:center;padding:6px 32px 0;gap:26px}
.tc{display:flex;flex-direction:column;gap:5px;border-right:1px solid #2a3d5c;height:84px;justify-content:center;padding-right:18px;min-width:0}
.tc .id{align-self:flex-start;background:#2f6bff;border-radius:6px;padding:2px 11px;font-size:19px;font-weight:700;letter-spacing:.5px}
.tc .zh{font-size:23px;font-weight:700;white-space:nowrap}.tc .en{font-size:14.5px;color:#8fa6c8;white-space:nowrap}
.cap{min-width:0}.cap .zh{font-size:33px;font-weight:700;line-height:1.24;white-space:nowrap}.cap .en{font-size:19px;color:#a9bddb;line-height:1.3;margin-top:4px;white-space:nowrap}
.ck{display:flex;flex-direction:column;gap:7px;align-items:flex-end;min-width:0}
.ck div{max-width:440px;background:#123a2a;border:1px solid #2b8a5b;color:#8ff0bd;border-radius:20px;padding:4px 15px;font-size:19px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ck div.old{opacity:.55;font-size:17px;padding:3px 13px}`;

function bandHtml(key) {
  const [, tc, cap, checks] = JSON.parse(key);
  return `<div class="b"><div class="tc">${tc ? `<span class="id">${esc(tc[0])}</span><span class="zh">${esc(tc[1])}</span><span class="en">${esc(tc[2])}</span>` : ''}</div>
<div class="cap">${cap ? `<div class="zh">${esc(cap[0])}</div><div class="en">${esc(cap[1])}</div>` : ''}</div>
<div class="ck">${checks.map((c, i) => `<div class="${i < checks.length - 1 ? 'old' : ''}">✔ ${esc(c)}</div>`).join('')}</div></div>`;
}

const CARD_CSS = `*{box-sizing:border-box;margin:0}body{width:1920px;height:1080px;overflow:hidden;color:#fff;${FONT};
background:radial-gradient(1200px 700px at 78% 12%,#1c3f86 0%,transparent 62%),radial-gradient(900px 600px at 8% 96%,#0f4a4d 0%,transparent 60%),#0b1524}
.grid{position:absolute;inset:0;background-image:linear-gradient(#ffffff08 1px,transparent 1px),linear-gradient(90deg,#ffffff08 1px,transparent 1px);background-size:60px 60px}
.wrap{position:absolute;inset:0;padding:96px 130px;display:flex;flex-direction:column;justify-content:center}
.k{font-size:27px;letter-spacing:5px;color:#7fb0ff;font-weight:600}h1{font-size:104px;line-height:1.12;font-weight:800;margin:16px 0 14px}
h2{font-size:60px;font-weight:800;margin-bottom:10px}.sub{font-size:36px;color:#c8d7ee;line-height:1.5}.en{color:#93a9c9}
.a{will-change:transform,opacity}.note{font-size:25px;color:#ffcf7d;margin-top:34px;line-height:1.55}
.flow{display:flex;gap:16px;margin-top:52px}.flow .s{flex:1;background:#13233b;border:1px solid #2b4570;border-radius:16px;padding:26px 14px 22px;text-align:center}
.flow .n{font-size:21px;color:#7fb0ff;font-weight:700}.flow .t{font-size:34px;font-weight:800;margin:9px 0 5px}.flow .d{font-size:19.5px;color:#a9bddb;line-height:1.45}
.st{display:grid;grid-template-columns:repeat(4,1fr);gap:22px;margin-top:38px}.st .c{background:#13233b;border:1px solid #2b4570;border-radius:16px;padding:24px 26px}
.st .v{font-size:56px;font-weight:800;color:#8ff0bd;line-height:1.1;white-space:nowrap}.st .l{font-size:24px;font-weight:700;margin-top:8px}.st .e{font-size:17.5px;color:#93a9c9;margin-top:3px}
.mx{width:100%;border-collapse:separate;border-spacing:10px;margin-top:22px;table-layout:fixed}.mx th{font-size:24px;color:#9fc0f5;font-weight:700;padding:4px}.mx th:first-child{width:29%}
.mx td{background:#13233b;border:1px solid #2b4570;border-radius:12px;padding:13px 10px;text-align:center;font-size:25px;font-weight:700;line-height:1.3}.mx td:first-child{text-align:left;padding-left:22px}.mx td small{display:block;font-size:17.5px;font-weight:500;color:#a9bddb;margin-top:3px}
.mx .g{color:#8ff0bd;border-color:#2b8a5b;background:#10301f}.mx .y{color:#ffcf7d;border-color:#8a6a2b;background:#33280f}.mx .r{color:#ff9d9d;border-color:#8a3b3b;background:#331616}
.ls{margin-top:30px;display:grid;gap:16px}.ls .i{display:grid;grid-template-columns:64px 1fr;align-items:center;background:#13233b;border:1px solid #2b4570;border-radius:14px;padding:17px 24px}.ls .n{font-size:36px;font-weight:800;color:#7fb0ff}.ls b{font-size:29px;display:block}.ls span{font-size:21px;color:#a9bddb;line-height:1.4}
.url{font-size:40px;font-weight:700;color:#8fc1ff;margin-top:26px}`;

const A = (d, html, cls = '') => `<div class="a ${cls}" data-d="${d}">${html}</div>`;
const CARDS = {
  title: c => `<div class="grid"></div><div class="wrap">${A(0, `<div class="k">${esc(c.kicker)}</div>`)}${A(.15, `<h1>${esc(c.title)}</h1>`)}${A(.35, `<div class="sub">${esc(c.sub)}</div><div class="sub en" style="font-size:27px">${esc(c.sub_en)}</div>`)}${A(.8, `<div class="note">${esc(c.note)}</div>`)}</div>`,
  flow: c => `<div class="grid"></div><div class="wrap">${A(0, `<div class="k">${esc(c.kicker)}</div><h2>${esc(c.title)}</h2>`)}<div class="flow">${c.steps.map((s, i) => `<div class="s a" data-d="${.25 + i * .22}"><div class="n">${i + 1}</div><div class="t">${esc(s[0])}</div><div class="d">${esc(s[1])}</div></div>`).join('')}</div>${A(2.1, `<div class="note">${esc(c.note)}</div>`)}</div>`,
  summary: c => `<div class="grid"></div><div class="wrap">${A(0, `<div class="k">${esc(c.kicker)}</div><h2>${esc(c.title)}</h2>`)}<div class="st">${c.stats.map((s, i) => `<div class="c a" data-d="${.2 + i * .12}"><div class="v">${esc(s[0])}</div><div class="l">${esc(s[1])}</div><div class="e">${esc(s[2])}</div></div>`).join('')}</div>${A(1.5, `<div class="note">${esc(c.note)}</div>`)}</div>`,
  matrix: c => `<div class="grid"></div><div class="wrap">${A(0, `<div class="k">${esc(c.kicker)}</div><h2>${esc(c.title)}</h2>`)}<table class="mx"><tr>${c.head.map(h => `<th>${esc(h)}</th>`).join('')}</tr>${c.rows.map((r, i) => `<tr>${r.map((x, j) => j ? `<td class="a ${x[0]}" data-d="${.25 + i * .22 + j * .05}">${esc(x[1])}${x[2] ? `<small>${esc(x[2])}</small>` : ''}</td>` : `<td class="a" data-d="${.2 + i * .22}">${esc(x)}</td>`).join('')}</tr>`).join('')}</table>${A(1.6, `<div class="note" style="margin-top:14px">${esc(c.note)}</div>`)}</div>`,
  list: c => `<div class="grid"></div><div class="wrap">${A(0, `<div class="k">${esc(c.kicker)}</div><h2>${esc(c.title)}</h2>`)}<div class="ls">${c.items.map((x, i) => `<div class="i a" data-d="${.25 + i * .3}"><div class="n">${i + 1}</div><div><b>${esc(x[0])}</b><span>${esc(x[1])}</span></div></div>`).join('')}</div>${c.note ? A(1.8, `<div class="note">${esc(c.note)}</div>`) : ''}</div>`,
  end: c => `<div class="grid"></div><div class="wrap">${A(0, `<div class="k">${esc(c.kicker)}</div>`)}${A(.12, `<h1 style="font-size:88px">${esc(c.title)}</h1>`)}${A(.3, `<div class="sub">${esc(c.sub)}</div>`)}${A(.5, `<div class="url">${esc(c.url)}</div>`)}${A(.8, `<div class="note">${esc(c.note)}</div>`)}</div>`,
};

(async () => {
  const b = await chromium.launch(), pg = await b.newPage({ viewport: { width: 1920, height: 1080 } });
  if (!only || only === 'bands') {
    const keys = JSON.parse(fs.readFileSync(path.join(OUT, 'bands.json'), 'utf8'));
    await pg.setViewportSize({ width: 1920, height: 120 }); await pg.setContent(`<style>${BAND_CSS}</style><div id="r"></div>`);
    let bad = 0;
    for (let i = 0; i < keys.length; i++) {
      const over = await pg.evaluate(h => { const r = document.getElementById('r'); r.innerHTML = h; return [...r.querySelectorAll('.tc,.cap')].filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.innerText.replace(/\n/g, ' | ')); }, bandHtml(keys[i]));
      if (over.length) { bad++; console.log('字幕過長:', over.join(' ‖ ')); }
      await pg.screenshot({ path: path.join(OUT, `band_${String(i).padStart(3, '0')}.png`) });
    }
    console.log(`字幕帶 ${keys.length} 張${bad ? `,${bad} 張過長` : ''}`);
    if (bad) process.exitCode = 1;
  }
  if (only !== 'bands') {
    const C = JSON.parse(fs.readFileSync(process.env.CARDS || path.join(__dirname, 'cards.json'), 'utf8'));
    await pg.setViewportSize({ width: 1920, height: 1080 });
    for (const [name, c] of Object.entries(C)) {
      if (only && only !== 'cards' && only !== name) continue;
      const dir = path.join(OUT, name), n = Math.round(Math.min(c.sec, 3.2) * FPS); fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true });
      await pg.setContent(`<style>${CARD_CSS}</style>${CARDS[c.type || name](c)}`); await pg.waitForTimeout(150);
      const over = await pg.evaluate(() => document.querySelector('.wrap').scrollHeight > 1081 || [...document.querySelectorAll('.a *,.a')].some(e => e.getBoundingClientRect().right > 1905));
      if (over) { console.log(`卡片 ${name}:內容超出畫面`); process.exitCode = 1; }
      for (let i = 0; i < n; i++) {
        await pg.evaluate(t => document.querySelectorAll('.a').forEach(e => { const k = Math.max(0, Math.min(1, (t - +e.dataset.d) / .55)), q = 1 - Math.pow(1 - k, 3); e.style.opacity = q; e.style.transform = `translateY(${(1 - q) * 34}px)`; }), i / FPS);
        await pg.screenshot({ path: path.join(dir, String(i).padStart(4, '0') + '.png') });
      }
      console.log(`卡片 ${name}:${n} 格(${c.sec} s)`);
    }
  }
  await b.close();
})();
