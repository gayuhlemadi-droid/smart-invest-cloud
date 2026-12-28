/* Smart Invest — "Analisa Daily" di detail Futures ① dan ②: grafik harian dengan garis miring (kuning), zona supply/demand, stochastic yang diberi tanda,
   dan potensi short/long squeeze (data dari cloud/sqz.py). Keterangan tambahan, bukan penentu. Juga menandai persilangan stochastic di grafik utama.
   Dimuat setelah brk.js (disisipkan cloud/pwa.py saat terbit). */
(() => {
const dec = (v) => { const a = Math.abs(v); return a >= 10000 ? 0 : a >= 1000 ? 1 : a >= 1 ? 2 : a > 0 ? Math.min(12, 3 - Math.floor(Math.log10(a))) : 0; };
const f = (v) => v == null || isNaN(v) ? "–" : Number(v).toLocaleString("id-ID", { minimumFractionDigits: dec(v), maximumFractionDigits: dec(v) });
const row = (s) => (D?.sop?.rows || []).find((r) => r.symbol === s);
const REC = { LONG: [47.5, 55.1], SHORT: [52.5, 59] }, RK = { TINGGI: 2, SEDANG: 1, RENDAH: 0 }, COL = { TINGGI: "up", SEDANG: "warn", RENDAH: "mute" };
// di uji historis, sinyal SHORT unggul justru saat funding normal → jangan disebut long squeeze kecuali funding memang tinggi
const nama = (s, q) => s === "LONG" ? "short squeeze" : q.fund > .0105 ? "long squeeze" : "penurunan";
const pilih = (q) => RK[q.SHORT.level] > RK[q.LONG.level] || (RK[q.SHORT.level] === RK[q.LONG.level] && q.SHORT.yes > q.LONG.yes) ? "SHORT" : "LONG";
const crosses = (S) => { const r = []; for (let i = 1; i < S.k.length; i++) { const a = S.k[i - 1] - S.d[i - 1], b = S.k[i] - S.d[i]; if (S.d[i - 1] == null || S.k[i - 1] == null) continue; if (a <= 0 && b > 0) r.push([i, 1]); else if (a >= 0 && b < 0) r.push([i, -1]); } return r; };

function gambar(sym, o, q, side) { // grafik Daily: candle + garis kuning + kotak supply/demand + stochastic bertanda
  const S = stoch(o), N = o.c.length, n0 = Math.max(0, N - Math.max(60, Math.min(90, (q[side].line?.days || 0) + 12))), n = N - n0, W = 400, P = 262, R = 58, G = 14, Q = 104, X = W - R, bw = (X - 12) / (n + 4), x = (i) => 6 + (i - n0 + .5) * bw;
  const zs = [...q.zones.supply.map((z) => ["#ef4444", z]), ...q.zones.demand.slice(0, 1).map((z) => ["#22c55e", z])], L = q[side].line || q[side === "LONG" ? "SHORT" : "LONG"].line, last = o.c[N - 1];
  let hi = Math.max(...o.h.slice(n0)), lo = Math.min(...o.l.slice(n0)); const sp = hi - lo; zs.forEach(([, z]) => { if (z.hi < hi + .25 * sp) hi = Math.max(hi, z.hi); if (z.lo > lo - .25 * sp) lo = Math.min(lo, z.lo); }); const m = (hi - lo) * .05; hi += m; lo -= m;
  const y = (v) => 6 + (P - 12) * (hi - v) / (hi - lo), T0 = P + G, ys = (v) => T0 + 6 + (Q - 12) * (100 - v) / 100, ix = (t) => { let i = o.t.findIndex((u) => u + 86400 > t); return i < 0 ? N - 1 : i; }; let s = "";
  for (let k = 0; k < 6; k++) { const v = lo + (hi - lo) * (k + .5) / 6; s += `<line x1="0" x2="${X}" y1="${y(v)}" y2="${y(v)}" stroke="#16202c"/><text x="${X + 5}" y="${y(v) + 3.5}" fill="#8b9bb0" font-size="10">${f(v)}</text>`; }
  zs.forEach(([c, z]) => { const a = Math.max(0, x(Math.max(n0, ix(z.t0))) - bw / 2), t = Math.max(0, y(z.hi)), b = Math.min(P, y(z.lo)); if (b <= t) return; s += `<rect x="${a}" y="${t}" width="${X - a}" height="${b - t}" fill="${c}" fill-opacity=".2" stroke="${c}" stroke-opacity=".6"/><line x1="${a}" x2="${X}" y1="${(t + b) / 2}" y2="${(t + b) / 2}" stroke="#fff" stroke-opacity=".35"/>`; });
  for (let i = n0; i < N; i++) { const u = o.c[i] >= o.o[i], c = u ? "#e8eef5" : "#c084fc", t = y(Math.max(o.o[i], o.c[i])), h = Math.max(1, Math.abs(y(o.o[i]) - y(o.c[i]))), w = Math.max(1.6, bw * .68); s += `<line x1="${x(i)}" x2="${x(i)}" y1="${y(o.h[i])}" y2="${y(o.l[i])}" stroke="${c}"/><rect x="${x(i) - w / 2}" y="${t}" width="${w}" height="${h}" fill="${u ? "#0b1119" : c}" stroke="${c}" stroke-width=".9"/>`; }
  if (L) { const v = (t) => L.y0 + L.slope * (t - L.t0) / 86400, a = Math.max(n0, ix(L.t0)), e = N + 2, te = o.t[N - 1] + 3 * 86400; s += `<line x1="${x(a)}" y1="${y(v(Math.max(o.t[a], L.t0)))}" x2="${x(e)}" y2="${y(v(te))}" stroke="#facc15" stroke-width="1.8"/>`; }
  const tag = (Y, t, c, k) => `<rect x="${X + 1}" y="${Y - 8}" width="${R - 2}" height="16" rx="2" fill="${c}"/><text x="${X + 5}" y="${Y + 3.8}" fill="${k}" font-size="10.5" font-weight="700">${t}</text>`;
  s += `<line x1="0" x2="${X}" y1="${y(last)}" y2="${y(last)}" stroke="#e8eef5" stroke-dasharray="2 3" stroke-opacity=".7"/>${tag(y(last), f(last), "#f1f5f9", "#0b1119")}<line x1="0" x2="${W}" y1="${T0}" y2="${T0}" stroke="#223041"/>`;
  [80, 50, 20].forEach((v) => (s += `<line x1="0" x2="${X}" y1="${ys(v)}" y2="${ys(v)}" stroke="#5b6b7f" stroke-dasharray="5 5" stroke-opacity="${v === 50 ? .4 : .8}"/>`));
  [80, 20].forEach((v) => { if (Math.abs(S.k[N - 1] - v) > 24 && Math.abs(S.d[N - 1] - v) > 24) s += `<text x="${X + 5}" y="${ys(v) + 3.5}" fill="#8b9bb0" font-size="10">${v}</text>`; });
  const path = (a, c) => `<polyline fill="none" stroke="${c}" stroke-width="1.5" points="${a.map((v, i) => i >= n0 && v != null ? `${x(i).toFixed(1)},${ys(v).toFixed(1)}` : "").filter(Boolean).join(" ")}"/>`; s += path(S.d, "#a78bfa") + path(S.k, "#f1f5f9");
  const cr = crosses(S).pop(); if (cr && cr[0] >= n0) { const [i, d] = cr, cy = Math.max(T0 + 18, Math.min(T0 + Q - 18, ys((S.k[i] + S.d[i]) / 2))), cx = Math.min(x(i), X - 18); s += `<circle cx="${cx}" cy="${cy}" r="16" fill="none" stroke="#ef4444" stroke-width="1.8"/><text x="${cx - 21}" y="${cy + 4}" text-anchor="end" fill="${d > 0 ? "#22c55e" : "#f87171"}" font-size="10.5" font-weight="700">${d > 0 ? "▲ naik" : "▼ turun"}</text>`; }
  const k = S.k[N - 1], d = S.d[N - 1]; let yk = ys(k), yd = ys(d); if (Math.abs(yk - yd) < 17) { const c = (yk + yd) / 2, g = k >= d ? -8.5 : 8.5; yk = c + g; yd = c - g; } const cl = (v) => Math.max(T0 + 8, Math.min(T0 + Q - 8, v)); s += tag(cl(yk), nf(k, 1), "#f1f5f9", "#0b1119") + tag(cl(yd), nf(d, 1), "#a78bfa", "#0b1119");
  const bl = o.t.map((t, i) => [new Date(t * 1000), i]).filter(([t, i]) => i > n0 + 2 && t.getUTCDate() === 1); s += bl.map(([t, i]) => `<text x="${x(i)}" y="${T0 + Q + 13}" text-anchor="middle" fill="#8b9bb0" font-size="10">${t.toLocaleDateString("id-ID", { month: "short", timeZone: "UTC" })}</text>`).join("");
  return { svg: `<svg viewBox="0 0 ${W} ${T0 + Q + 18}" style="width:100%;display:block;background:#0b1119;border:1px solid var(--line);border-radius:12px" role="img" aria-label="Grafik Daily ${esc(sym)}"><text x="8" y="17" fill="#e8eef5" font-size="11.5" font-weight="700">${esc(sym)}/USDT · Daily</text>${s}</svg>`, cr, k, d, ago: cr ? N - 1 - cr[0] : null };
}
function teks(sym, q, side, g) {
  const s = q[side], up = side === "LONG", L = s.line, z = up ? q.zones.supply : q.zones.demand, zn = up ? "Supply" : "Demand", r = [];
  const inti = s.level === "TINGGI" ? `<b>${esc(sym)} cukup menarik dan berpotensi ${nama(side, q)}</b> (peluang bergerak ${up ? "naik" : "turun"} cepat).` : s.level === "SEDANG" ? `${esc(sym)} mulai menarik ke arah ${side}, tetapi funding belum mendukung. <b>Belum cukup untuk disebut berpotensi ${nama(side, q)}.</b>` : `Belum ada potensi squeeze atau penurunan yang jelas di ${esc(sym)}.`;
  if (L) r.push([s.sig.garis, L.state === "tembus" ? `Garis ${up ? "turun" : "naik"} Daily (${L.days} hari) sudah ditembus ${L.ago ? L.ago + " hari lalu" : "pada candle terakhir"}.` : `Tertahan garis ${up ? "turun" : "naik"} Daily (${L.days} hari) di sekitar <b>${f(L.now)}</b>. ${s.sig.garis ? "" : "Jaraknya masih jauh. "}Pemicu: candle Daily tutup ${up ? "di atas" : "di bawah"} garis.`]); else r.push([false, `Tidak ada garis ${up ? "turun" : "naik"} Daily yang dekat dengan harga.`]);
  r.push([s.sig.stoch, `Stochastic Daily ${nf(q.k, 0)} / ${nf(q.d, 0)}: ${s.sig.stoch ? `baru memotong ${up ? "naik" : "turun"}` : `belum ada persilangan ${up ? "naik" : "turun"} yang baru`}.`]);
  r.push([s.sig.dasar, s.sig.dasar ? `Harga bertahan di dekat ${up ? "dasar" : "puncak"} 20 hari tanpa membuat ${up ? "low" : "high"} baru.` : `Belum terlihat harga bertahan di ${up ? "dasar" : "puncak"} 20 hari.`]);
  r.push([s.sig.funding, q.fund == null ? "Funding tidak tersedia." : `Funding rata-rata ${nf(q.fund, 4)}%: ${s.sig.funding ? `posisi ${up ? "SHORT" : "LONG"} yang membayar${!up && q.fund <= .0105 ? ", tetapi masih di tingkat normal" : ", jadi rawan terjebak"}` : `tidak menunjukkan ${up ? "SHORT" : "LONG"} menumpuk`}.`]);
  r.push([s.sig.oi, q.oi24 == null ? "Data OI 24 jam tidak tersedia." : `OI 24 jam ${q.oi24 > 0 ? "+" : ""}${nf(q.oi24, 1)}%: ${s.sig.oi ? "posisi baru bertambah melawan arah ini" : "belum ada penambahan posisi yang mencolok"} (keterangan, belum diuji).`]);
  const zt = z.length ? `${zn} terdekat <b class="mono">${f(z[0].lo)}–${f(z[0].hi)}</b>${z[1] ? `; bila tembus, berikutnya <b class="mono">${f(z[1].lo)}–${f(z[1].hi)}</b>` : ""}.` : `Tidak ada zona ${zn.toLowerCase()} segar di ${up ? "atas" : "bawah"} harga.`;
  return `<p style="margin:10px 0 6px">${inti}</p><p class="small" style="margin:6px 0">${zt}</p>${r.map(([ok, t]) => `<div class="row small" style="align-items:flex-start;padding:4px 0"><span style="width:18px">${ck(ok)}</span><span style="flex:1">${t}</span></div>`).join("")}`;
}
async function pasang(sym, fm) {
  const r = row(sym), q = r?.sqz, l = document.querySelector("#sheetbody .legend"); if (!q || !l || document.getElementById("sqbox")) return;
  const side = pilih(q), s = q[side], mine = fm === "tr" ? r.tr5?.bias : r.side === "bullish" ? "LONG" : r.side === "bearish" ? "SHORT" : null, [a, b] = REC[side], d = document.createElement("div"); d.id = "sqbox";
  const kepala = `<h2 style="margin-top:16px">Analisa Daily <span class="tiny ${s.level === "TINGGI" && side === "SHORT" ? "down" : COL[s.level]}" style="text-transform:none;letter-spacing:0">${s.level === "RENDAH" ? "belum ada potensi yang jelas" : `potensi ${nama(side, q)}: ${s.level.toLowerCase()}`}</span></h2>`;
  const kaki = `${mine && /LONG|SHORT/.test(mine) && mine !== side && s.level !== "RENDAH" ? `<p class="small warn" style="margin:6px 0">Perhatian: arah ini berlawanan dengan setup ${mine} di atas.</p>` : ""}<p class="tiny mute" style="margin:6px 0 0">Analisa tambahan, bukan penentu keputusan. Kuning = garis miring, kotak merah = supply, hijau = demand, lingkaran = persilangan stochastic terakhir; candle paling kanan masih berjalan. Uji 38 koin (Mar 2024 – Nov 2025): potensi ${nama(side, q)} tinggi berhasil ${nf(b, 1)}%, dibanding ${nf(a, 1)}% di hari biasa.</p>`;
  d.innerHTML = kepala + `<div class="empty small">Memuat grafik Daily…</div>`; l.after(d); l.insertAdjacentHTML("beforeend", `<span><i style="background:#22c55e;width:9px;height:9px;border-radius:50%"></i>stochastic potong naik</span><span><i style="background:#f04444;width:9px;height:9px;border-radius:50%"></i>potong turun</span>`);
  let o = null; try { o = await getBars(sym, "1d"); } catch { try { await loadCharts(); } catch {} o = (C?.[`sop:${sym}`] || {})["1d"] || (C?.[`crypto:${sym}`] || {})["1d"]; }
  if (!document.body.contains(d)) return; let g = null; try { if (o?.t?.length > 30) g = gambar(sym, o, q, side); } catch (e) { console.log("sqz", e); }
  d.innerHTML = kepala + (g ? g.svg : `<div class="empty small">Grafik Daily ${esc(sym)} belum tersedia.</div>`) + teks(sym, q, side, g) + kaki;
}
const _s = openSop, _t = openTr;
openSop = function (sym) { const x = _s.apply(this, arguments); pasang(sym, "sop"); return x; };
openTr = function (sym) { const x = _t.apply(this, arguments); pasang(sym, "tr"); return x; };
/* daftar: hanya ditulis bila potensinya tinggi */
const _r = render;
render = function () { const x = _r.apply(this, arguments);
  if (D && TAB === "sop") document.querySelectorAll("#main .item[data-sop],#main .item[data-tr]").forEach((el) => { const q = row(el.dataset.sop || el.dataset.tr)?.sqz; if (!q || el.querySelector(".sqz")) return; const s = pilih(q); if (q[s].level !== "TINGGI") return;
    const d = document.createElement("div"); d.className = "tiny sqz"; d.style.marginTop = "3px"; d.innerHTML = `⚡ <b class="${s === "LONG" ? "up" : "down"}">Berpotensi ${nama(s, q)}</b> (Daily)`; el.firstElementChild.appendChild(d); });
  return x; };
/* tanda persilangan stochastic di grafik utama */
const _tv = tvChart;
tvChart = function (w, full, o) { _tv.apply(this, arguments); const c = CHL, LW = window.LightweightCharts; if (!c?.full || !LW?.createSeriesMarkers || o?.showInd === false) return;
  try { const k = c.chart.panes()[1]?.getSeries()[0]; if (!k) return; const S = stoch(c.full), m = crosses(S).filter(([i, d]) => d > 0 ? Math.min(S.k[i - 1], S.d[i - 1]) <= 50 : Math.max(S.k[i - 1], S.d[i - 1]) >= 50).slice(-6);
    LW.createSeriesMarkers(k, m.map(([i, d], j) => ({ time: c.full.t[i] + WIB_S, position: d > 0 ? "belowBar" : "aboveBar", color: d > 0 ? "#22c55e" : "#f04444", shape: "circle", size: j === m.length - 1 ? 1.6 : .8 })));
  } catch (e) { console.log("sqz", e); } };
if (D && TAB === "sop") render();
})();
