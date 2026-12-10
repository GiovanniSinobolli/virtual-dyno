// Shared by both pages: styles, the header with the engine selector, and a line chart.
const $ = id => document.getElementById(id);
async function api(u, o) {
  const r = await fetch(u, o), d = await r.json();
  if (r.status === 503) {
    document.body.innerHTML = '<main><div class="card"><h2>The demo is full</h2><p>Every session slot is in use right now. Try again in a few minutes.</p></div></main>';
    throw new Error('busy');
  }
  if (r.status === 401) { location.reload(); throw new Error('session expired'); }  // a new session starts on reload
  return d;
}
const get = u => api(u);
const post = (u, b) => api(u, {method: 'POST', body: JSON.stringify(b || {})});
const RUN_COLORS = ['#ff5a36', '#4da3ff', '#3ddc84', '#f5c542', '#c58bff'];

document.head.insertAdjacentHTML('beforeend', `<style>
:root{--bg:#0e1116;--card:#171c24;--line:#2a3140;--fg:#e8ecf2;--mute:#8b95a7;--acc:#ff5a36;--blue:#4da3ff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.4 system-ui,sans-serif}
main{max-width:1100px;margin:0 auto;padding:16px}
header{display:flex;align-items:center;gap:14px;margin-bottom:14px;flex-wrap:wrap}
nav{display:flex;gap:6px;align-items:center;flex:1}
nav a{color:var(--mute);text-decoration:none;padding:6px 12px;border-radius:8px}
nav a.on{background:#232a36;color:var(--fg)}
select,button{background:#232a36;color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:6px 12px;font:inherit}
button{cursor:pointer}button:hover:not(:disabled){border-color:var(--acc)}button:disabled{opacity:.5}
button.on{border-color:var(--acc)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px;margin-bottom:12px}
.lbl{color:var(--mute);font-size:12px;text-transform:uppercase;letter-spacing:.06em}
.ctl{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
canvas{width:100%;display:block}
</style>`);

async function header(page) {
  const {cars, active} = await get('/cars');
  $('nav').innerHTML =
    `<a href="/" class="${page === 'live' ? 'on' : ''}">Dashboard &amp; dyno</a>` +
    `<a href="/tune" class="${page === 'tune' ? 'on' : ''}">Tune</a>` +
    `<select id="car" title="Engine">${cars.map(c => `<option value="${c.id}"${c.id === active ? ' selected' : ''}>${c.name}</option>`).join('')}</select>`;
  $('car').onchange = async e => { await post('/car', {id: e.target.value}); location.reload(); };
}

// series: [{pts:[[x,y],...], color, width, dash, label, dots:[[x,y],...]}]
function lineChart(cv, series, o = {}) {
  const c = cv.getContext('2d'), W = cv.width, H = cv.height, L = 46, B = 24, T = 26, R = 10;
  const all = series.flatMap(s => s.pts);
  c.clearRect(0, 0, W, H);
  c.font = '12px system-ui';
  if (!all.length) { c.fillStyle = '#8b95a7'; c.fillText(o.empty || 'No data yet', L + 10, H / 2); return; }
  const x0 = Math.min(...all.map(p => p[0])), x1 = Math.max(...all.map(p => p[0]));
  const top = Math.max(...all.map(p => p[1])) * 1.05, s = top > 300 ? 100 : top > 120 ? 50 : 20;
  const y1 = Math.ceil(top / s) * s;
  const X = x => L + (x - x0) / (x1 - x0 || 1) * (W - L - R), Y = y => H - B - y / y1 * (H - B - T);
  c.strokeStyle = '#2a3140'; c.lineWidth = 1; c.fillStyle = '#8b95a7'; c.textAlign = 'right';
  for (let i = 0; i <= 4; i++) {
    const y = y1 * i / 4;
    c.beginPath(); c.moveTo(L, Y(y)); c.lineTo(W - R, Y(y)); c.stroke(); c.fillText(Math.round(y), L - 6, Y(y) + 4);
  }
  c.textAlign = 'center';
  for (let x = Math.ceil(x0 / 1000) * 1000; x <= x1; x += 1000) c.fillText(x, X(x), H - 6);
  series.forEach(s => {
    c.strokeStyle = s.color; c.lineWidth = s.width || 2; c.setLineDash(s.dash || []); c.beginPath();
    s.pts.forEach((p, i) => i ? c.lineTo(X(p[0]), Y(p[1])) : c.moveTo(X(p[0]), Y(p[1])));
    c.stroke(); c.setLineDash([]);
    (s.dots || []).forEach(p => { c.fillStyle = '#ff4d4d'; c.beginPath(); c.arc(X(p[0]), Y(p[1]), 3.5, 0, 7); c.fill(); });
  });
  c.textAlign = 'left'; let lx = L + 8;
  series.filter(s => s.label).forEach(s => {
    c.fillStyle = s.color; c.fillRect(lx, 11, 14, 3); c.fillStyle = '#e8ecf2'; c.fillText(s.label, lx + 18, 16);
    lx += 30 + c.measureText(s.label).width;
  });
}
