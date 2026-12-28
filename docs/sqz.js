/* Smart Invest — "Analisa Chart" per timeframe: garis miring (kuning), zona supply/demand, stochastic dengan lingkaran merah di persilangan terakhir, dan kesimpulannya.
   Futures ① ②: 15m, 30m, 1J, 4J, Daily. Spot, Kripto, Saham, Emas: Daily, Weekly. Keterangan tambahan, bukan penentu (tidak mengubah tier, status, atau alert).
   Dihitung di browser dengan rumus yang sama dengan cloud/sqz.py (server memakainya untuk tanda di daftar Futures). Dimuat setelah brk.js. */
(() => {
const dec = (v) => { const a = Math.abs(v); return a >= 10000 ? 0 : a >= 1000 ? 1 : a >= 1 ? 2 : a > 0 ? Math.min(12, 3 - Math.floor(Math.log10(a))) : 0; };
const f = (v) => v == null || isNaN(v) ? "–" : Number(v).toLocaleString("id-ID", { minimumFractionDigits: dec(v), maximumFractionDigits: dec(v) });
const row = (s) => (D?.sop?.rows || []).find((r) => r.symbol === s);
const RK = { TINGGI: 2, SEDANG: 1, RENDAH: 0 }, SEC = { "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800 };
const NM = { "15m": "15m", "30m": "30m", "1h": "1J", "4h": "4J", "1d": "Daily", "1w": "Weekly" }, NP = { "15m": "15 menit", "30m": "30 menit", "1h": "1 jam", "4h": "4 jam", "1d": "Daily", "1w": "Weekly" };
const FT = ["15m", "30m", "1h", "4h", "1d"], ST = ["1d", "1w"], PIL = { fut: "4h", spot: "1d" };
/* uji historis (target = SL = 1,5× ATR, maks. 10 candle): [biasa, saat ada ≥ 2 tanda]; Daily: [biasa, saat potensi tinggi] */
const REC = { "15m": { LONG: [48.6, 48.1], SHORT: [51.2, 51.6] }, "30m": { LONG: [47.8, 47.6], SHORT: [52.2, 51.5] }, "1h": { LONG: [47.8, 47], SHORT: [52.2, 51.8] }, "4h": { LONG: [48.2, 47.3], SHORT: [51.8, 51.9] }, "1d": { LONG: [47.6, 55.3], SHORT: [52.4, 61.2] } };
const crosses = (S) => { const r = []; for (let i = 1; i < S.k.length; i++) { if (S.d[i - 1] == null || S.k[i - 1] == null || S.k[i] == null) continue; const a = S.k[i - 1] - S.d[i - 1], b = S.k[i] - S.d[i], up = a <= 0 && b > 0; if (!up && !(a >= 0 && b < 0)) continue; const w = a / (a - b); r.push({ i, d: up ? 1 : -1, w, v: S.k[i - 1] + w * (S.k[i] - S.k[i - 1]) }); } return r; };
/* ---- hitungan (sama persis dengan cloud/sqz.py + brk.lines; hanya memakai candle yang sudah tutup) ---- */
const FRESH = 10, NEAR = 1.5;
const atrA = (H, L, C) => { const n = C.length, r = Array(n).fill(NaN); let s = 0; const tr = []; for (let i = 0; i < n; i++) { const p = C[i ? i - 1 : 0]; tr.push(Math.max(H[i] - L[i], Math.abs(H[i] - p), Math.abs(L[i] - p))); s += tr[i]; if (i > 13) s -= tr[i - 14]; if (i > 12) r[i] = s / 14; } return r; };
const pivot = (X, k) => { const r = []; for (let i = k; i < X.length - k; i++) { let ok = true; for (let j = i - k; ok && j <= i + k; j++) if (X[j] > X[i]) ok = false; if (ok) r.push(i); } return r; };
function garisA(H, C, A, start) { // garis turun dari pasangan puncak: tembus {candle: garis}, utuh = masih menahan
  const P = pivot(H, 4), n = C.length, out = {}, live = [];
  for (let x = 0; x < P.length; x++) for (let z = x + 1; z < P.length; z++) { const a = P[x], b = P[z]; if (b - a > 300) break;
    if (b - a < 18 || H[b] >= H[a] || Math.min(n, b + 121) <= start) continue;
    const s = (H[b] - H[a]) / (b - a), end = Math.min(n, b + 121); let j = -1; for (let i = a + 1; i < end; i++) if (C[i] > H[a] + s * (i - a) + .15 * A[i]) { j = i; break; }
    const br = j > 0 ? j : n; if ((j > 0 && br <= b + 4) || br - a < 18 || (j < 0 && end < n)) continue;
    const at = A[Math.min(br, n - 1)], drop = -(s * (br - a)) / at; let bad = false, touch = 0; for (const q of P) if (q >= a && q <= br - 5) { const d = (H[a] + s * (q - a) - H[q]) / A[q]; if (d < -.6) { bad = true; break; } if (Math.abs(d) <= .35) touch++; }
    if (bad || !(drop >= 2.5)) continue; const g = { a, s, br, touch };
    if (j < 0) live.push(g); else if (!out[br] || touch > out[br].touch || (touch === out[br].touch && br - a > br - out[br].a)) out[br] = g; }
  return [out, live];
}
function garisD(o, sg, price) {
  const up = sg > 0, H = (up ? o.h : o.l).map((v) => v * sg), L = (up ? o.l : o.h).map((v) => v * sg), C = o.c.map((v) => v * sg), A = atrA(H, L, C), n = C.length, p = price * sg, [out, live] = garisA(H, C, A, n - FRESH - 14);
  const pack = (q, k) => ({ t0: o.t[q.a], i0: q.a, y0: sg * H[q.a], slope: sg * q.s, touch: q.touch, days: n - q.a, ...k }), ks = Object.keys(out).map(Number).sort((a, b) => a - b), nw = ks.filter((b, i) => (!i || b - ks[i - 1] >= 12) && b >= n - FRESH).pop();
  if (nw != null && C[n - 1] > H[out[nw].a] + out[nw].s * (n - 1 - out[nw].a)) return pack(out[nw], { state: "tembus", ago: n - 1 - nw });
  let B = null; for (const q of live) { const now = H[q.a] + q.s * (n - q.a), dist = (now - p) / A[n - 1]; if (dist > -.5 && dist <= 4 && (!B || q.touch > B.q.touch || (q.touch === B.q.touch && q.a < B.q.a))) B = { q, now, dist }; }
  return B ? pack(B.q, { state: "tertahan", now: sg * B.now, dist: B.dist }) : null;
}
function zonaA(o, price) {
  const A = atrA(o.h, o.l, o.c), n = o.c.length, R = {};
  for (const [sg, nm] of [[1, "supply"], [-1, "demand"]]) { const up = sg > 0, h = up ? o.h : o.l.map((v) => -v), l = up ? o.l : o.h.map((v) => -v), c = up ? o.c : o.c.map((v) => -v), z = [];
    for (const i of pivot(h, 2)) { if (i < 15 || i > n - 3 || isNaN(A[i]) || h[i] - Math.min(...l.slice(i + 1, i + 6)) < 2 * A[i]) continue; let ok = true; for (let j = i + 1; ok && j < n; j++) if (c[j] > h[i]) ok = false; if (!ok) continue;
      const body = up ? Math.min(o.o[i], o.c[i]) : -Math.max(o.o[i], o.c[i]), a = Math.max(body, h[i] - 1.5 * A[i]), b = h[i]; if (b < price * sg) continue; const [lo, hi] = [a * sg, b * sg].sort((x, y) => x - y); z.push({ lo, hi, t0: o.t[i] }); }
    z.sort((x, y) => Math.abs((up ? x.lo : x.hi) - price) - Math.abs((up ? y.lo : y.hi) - price)); const k = []; for (const q of z) if (k.every((w) => q.hi < w.lo || q.lo > w.hi)) k.push(q); R[nm] = k.slice(0, 2); }
  return R;
}
function analisa(o, price, fund) { // o = candle yang sudah tutup, maks. 200 terakhir
  const n = o.c.length; if (n < 60 || !(price > 0)) return null; const S = stoch(o), k = S.k.slice(-4), d = S.d.slice(-4), l20 = o.l.slice(-20), h20 = o.h.slice(-20), lo = Math.min(...l20), hi = Math.max(...h20), pos = hi > lo ? (price - lo) / (hi - lo) : .5, r = { k: k[3], d: d[3], fund: fund ?? null, zones: zonaA(o, price) };
  for (const [sg, nm] of [[1, "LONG"], [-1, "SHORT"]]) { const L = garisD(o, sg, price), x = k.map((v, i) => (v - d[i]) * sg), e = sg > 0 ? l20.indexOf(lo) : h20.indexOf(hi);
    const sig = { garis: !!L && (L.state === "tembus" || L.dist <= NEAR), stoch: x[3] > 0 && x.slice(0, 3).some((v) => v <= 0) && (sg > 0 ? Math.min(...k) <= 50 : Math.max(...k) >= 50), dasar: e <= 16 && (sg > 0 ? pos <= .5 : pos >= .5), funding: fund == null ? null : fund * sg < 0 };
    r[nm] = { tek: +sig.garis + +sig.stoch + +sig.dasar, sig, line: L }; }
  return r;
}

/* ---- kesimpulan ---- */
function nilai(q, tf) { // Daily: aturan yang terbukti di uji historis. Timeframe lain tidak punya keunggulan yang terbukti → tidak pernah "tinggi"
  for (const s of ["LONG", "SHORT"]) { const z = q[s], g = z.sig, hot = tf === "1d" && (s === "SHORT" ? g.garis && g.stoch : z.tek >= 2 && g.funding); z.level = hot ? "TINGGI" : z.tek >= 2 ? "SEDANG" : "RENDAH"; }
  const a = q.LONG, b = q.SHORT; q.side = RK[b.level] > RK[a.level] || (RK[a.level] === RK[b.level] && b.tek > a.tek) ? "SHORT" : "LONG"; q.level = q[q.side].level; return q;
}
const nama = (s, q) => s === "LONG" ? (q.fund < 0 ? "short squeeze" : "kenaikan") : q.fund > .0105 ? "long squeeze" : "penurunan";
const lama = (n, tf) => { const h = n * SEC[tf] / 86400; return tf === "1w" ? `${n} minggu` : h >= 2 ? `${nf(h, 0)} hari` : `${nf(h * 24, 0)} jam`; };
function hitung(o0, tf, fund) { // candle berjalan dibuang dari hitungan, tetapi tetap digambar
  if (!o0?.t?.length) return null; const n0 = o0.t.length, run = o0.t[n0 - 1] + SEC[tf] > Date.now() / 1000, m = 200 + (run ? 1 : 0), o = Object.fromEntries(["t", "o", "h", "l", "c"].map((k) => [k, o0[k].slice(-m)]));
  const cl = run ? Object.fromEntries(Object.entries(o).map(([k, a]) => [k, a.slice(0, -1)])) : o, q = analisa(cl, o.c[o.c.length - 1], fund); return q ? { o, run, q: nilai(q, tf) } : null;
}
function gambar(sym, tf, { o, run, q }) {
  const side = q.side, S = stoch(o), N = o.c.length, L = q[side].line || q[side === "LONG" ? "SHORT" : "LONG"].line, n0 = Math.max(0, N - Math.max(60, Math.min(90, (L?.days || 0) + 12))), n = N - n0, W = 400, P = 262, R = 58, G = 18, Q = 108, X = W - R, bw = (X - 12) / (n + 4), x = (i) => 6 + (i - n0 + .5) * bw;
  const zs = [...q.zones.supply.map((z) => ["#ef4444", z]), ...q.zones.demand.slice(0, 1).map((z) => ["#22c55e", z])], last = o.c[N - 1];
  let hi = Math.max(...o.h.slice(n0)), lo = Math.min(...o.l.slice(n0)); const sp = hi - lo; zs.forEach(([, z]) => { if (z.hi < hi + .25 * sp) hi = Math.max(hi, z.hi); if (z.lo > lo - .25 * sp) lo = Math.min(lo, z.lo); }); const m = (hi - lo) * .05; hi += m; lo -= m;
  const y = (v) => 6 + (P - 12) * (hi - v) / (hi - lo), T0 = P, B0 = T0 + G, ys = (v) => B0 + 6 + (Q - 12) * (100 - v) / 100, ix = (t) => { const i = o.t.findIndex((u) => u >= t); return i < 0 ? N - 1 : i; }; let s = "";
  for (let k = 0; k < 6; k++) { const v = lo + (hi - lo) * (k + .5) / 6; s += `<line x1="0" x2="${X}" y1="${y(v)}" y2="${y(v)}" stroke="#16202c"/>${Math.abs(y(v) - y(last)) > 13 ? `<text x="${X + 5}" y="${y(v) + 3.5}" fill="#8b9bb0" font-size="10">${f(v)}</text>` : ""}`; }
  zs.forEach(([c, z]) => { const a = Math.max(0, x(Math.max(n0, ix(z.t0))) - bw / 2), t = Math.max(0, y(z.hi)), b = Math.min(P, y(z.lo)); if (b <= t) return; s += `<rect x="${a}" y="${t}" width="${X - a}" height="${b - t}" fill="${c}" fill-opacity=".2" stroke="${c}" stroke-opacity=".6"/><line x1="${a}" x2="${X}" y1="${(t + b) / 2}" y2="${(t + b) / 2}" stroke="#fff" stroke-opacity=".35"/>`; });
  for (let i = n0; i < N; i++) { const u = o.c[i] >= o.o[i], c = u ? "#e8eef5" : "#c084fc", t = y(Math.max(o.o[i], o.c[i])), h = Math.max(1, Math.abs(y(o.o[i]) - y(o.c[i]))), w = Math.max(1.6, bw * .68); s += `<line x1="${x(i)}" x2="${x(i)}" y1="${y(o.h[i])}" y2="${y(o.l[i])}" stroke="${c}"/><rect x="${x(i) - w / 2}" y="${t}" width="${w}" height="${h}" fill="${u ? "#0b1119" : c}" stroke="${c}" stroke-width=".9"/>`; }
  if (L) { const a = Math.max(n0, L.i0), e = N + 2, v = (i) => L.y0 + L.slope * (i - L.i0); s += `<line x1="${x(a)}" y1="${y(v(a))}" x2="${x(e)}" y2="${y(v(e))}" stroke="#facc15" stroke-width="1.8" clip-path="url(#sqc)"/>`; }
  const tag = (Y, t, c, k) => `<rect x="${X + 1}" y="${Y - 8}" width="${R - 2}" height="16" rx="2" fill="${c}"/><text x="${X + 5}" y="${Y + 3.8}" fill="${k}" font-size="10.5" font-weight="700">${t}</text>`;
  s += `<line x1="0" x2="${X}" y1="${y(last)}" y2="${y(last)}" stroke="#e8eef5" stroke-dasharray="2 3" stroke-opacity=".7"/>${tag(y(last), f(last), "#f1f5f9", "#0b1119")}<line x1="0" x2="${W}" y1="${T0}" y2="${T0}" stroke="#223041"/>`;
  [80, 50, 20].forEach((v) => (s += `<line x1="0" x2="${X}" y1="${ys(v)}" y2="${ys(v)}" stroke="#5b6b7f" stroke-dasharray="5 5" stroke-opacity="${v === 50 ? .4 : .8}"/>`));
  [80, 20].forEach((v) => { if (Math.abs(S.k[N - 1] - v) > 24 && Math.abs(S.d[N - 1] - v) > 24) s += `<text x="${X + 5}" y="${ys(v) + 3.5}" fill="#8b9bb0" font-size="10">${v}</text>`; });
  const path = (a, c) => `<polyline fill="none" stroke="${c}" stroke-width="1.5" points="${a.map((v, i) => i >= n0 && v != null ? `${x(i).toFixed(1)},${ys(v).toFixed(1)}` : "").filter(Boolean).join(" ")}"/>`; s += path(S.d, "#a78bfa") + path(S.k, "#f1f5f9");
  const cr = crosses(S).pop(); let ket = ""; if (cr && cr.i > n0) { s += `<circle cx="${x(cr.i - 1 + cr.w)}" cy="${ys(cr.v)}" r="15" fill="none" stroke="#ef4444" stroke-width="2"/>`; const ago = N - 1 - cr.i; ket = `<tspan fill="${cr.d > 0 ? "#22c55e" : "#f87171"}" font-weight="700"> ${cr.d > 0 ? "▲ potong naik" : "▼ potong turun"}</tspan> ${ago ? `${ago} candle lalu` : run ? "di candle berjalan" : "di candle terakhir"}`; }
  s += `<text x="8" y="${T0 + 13}" fill="#8b9bb0" font-size="10">Stochastic 5,3,3${ket}</text>`;
  const k = S.k[N - 1], d = S.d[N - 1]; let yk = ys(k), yd = ys(d); if (Math.abs(yk - yd) < 17) { const c = (yk + yd) / 2, g = k >= d ? -8.5 : 8.5; yk = c + g; yd = c - g; } const cl = (v) => Math.max(B0 + 8, Math.min(B0 + Q - 8, v)); s += tag(cl(yk), nf(k, 1), "#f1f5f9", "#0b1119") + tag(cl(yd), nf(d, 1), "#a78bfa", "#0b1119");
  const jam = SEC[tf] < 14400, hr = (t) => new Date(t * 1000).toLocaleString("id-ID", tf === "1w" ? { month: "short", year: "2-digit", timeZone: "UTC" } : { day: "numeric", month: "short", ...(jam ? { hour: "2-digit", minute: "2-digit" } : {}), timeZone: SEC[tf] < 86400 ? "Asia/Jakarta" : "UTC" });
  for (let j = 0; j < 4; j++) { const i = n0 + Math.round(n * (j + .5) / 4); if (o.t[i]) s += `<text x="${x(i)}" y="${B0 + Q + 13}" text-anchor="middle" fill="#8b9bb0" font-size="9.5">${hr(o.t[i])}</text>`; }
  return `<svg viewBox="0 0 ${W} ${B0 + Q + 18}" style="width:100%;display:block;background:#0b1119;border:1px solid var(--line);border-radius:12px" role="img" aria-label="Grafik ${NP[tf]} ${esc(sym)}"><clipPath id="sqc"><rect x="0" y="0" width="${X}" height="${P}"/></clipPath>${s}<text x="8" y="17" fill="#e8eef5" font-size="11.5" font-weight="700">${esc(sym)} · ${NP[tf]}</text></svg>`;
}
function teks(x, tf, q) {
  const { side, level } = q, s = q[side], g = s.sig, up = side === "LONG", ar = up ? "naik" : "turun", L = s.line, z = up ? q.zones.supply : q.zones.demand, zn = up ? "Supply" : "Demand", r = [], nm = esc(x.nama), h1 = tf === "1d", [a, b] = REC[tf]?.[side] || [];
  const inti = level === "TINGGI" ? `<b>${nm} cukup menarik dan berpotensi ${nama(side, q)}</b> (peluang bergerak ${ar} cepat).` : level === "SEDANG" ? `<b>${nm} mulai menarik ke arah ${ar} di ${NP[tf]}</b> (${s.tek} dari 3 tanda)${h1 ? `, tetapi belum cukup untuk disebut berpotensi tinggi` : ""}.` : `Belum ada arah yang jelas untuk ${nm} di ${NP[tf]}.`;
  r.push([g.garis, L ? L.state === "tembus" ? `Garis ${up ? "turun" : "naik"} (${lama(L.days, tf)}) sudah ditembus ${L.ago ? L.ago + " candle lalu" : "pada candle terakhir"}.` : `${up ? "Tertahan garis turun" : "Ditopang garis naik"} (${lama(L.days, tf)}) di sekitar <b>${f(L.now)}</b>. ${g.garis ? "" : "Jaraknya masih jauh. "}Pemicu: candle ${NP[tf]} tutup ${up ? "di atas" : "di bawah"} garis.` : `Tidak ada garis ${up ? "turun" : "naik"} yang dekat dengan harga.`]);
  r.push([g.stoch, `Stochastic ${nf(q.k, 0)} / ${nf(q.d, 0)}: ${g.stoch ? `baru memotong ${ar}` : `belum ada persilangan ${ar} yang baru`} (candle yang sudah tutup).`]);
  r.push([g.dasar, g.dasar ? `Harga bertahan di dekat ${up ? "dasar" : "puncak"} 20 candle tanpa membuat ${up ? "low" : "high"} baru.` : `Belum terlihat harga bertahan di ${up ? "dasar" : "puncak"} 20 candle.`]);
  if (q.fund != null && (h1 || x.fut)) r.push([up ? g.funding : null, `Funding rata-rata ${nf(q.fund, 4)}%: ${q.fund < 0 ? "posisi SHORT yang membayar" : "posisi LONG yang membayar"}${q.fund >= 0 && q.fund <= .0105 ? ", masih di tingkat normal" : up === q.fund < 0 ? ", jadi rawan terjebak" : ""}.`]);
  if (x.fut && x.oi != null) r.push([null, `OI 24 jam ${x.oi > 0 ? "+" : ""}${nf(x.oi, 1)}% (keterangan, belum diuji).`]);
  const zt = z.length ? `${zn} terdekat <b class="mono">${f(z[0].lo)}–${f(z[0].hi)}</b>${z[1] ? `; bila tembus, berikutnya <b class="mono">${f(z[1].lo)}–${f(z[1].hi)}</b>` : ""}.` : `Tidak ada zona ${zn.toLowerCase()} segar di ${up ? "atas" : "bawah"} harga.`;
  const awas = x.fut ? (x.arah && x.arah !== side && level !== "RENDAH" ? `Perhatian: arah ini berlawanan dengan setup ${x.arah} di atas.` : "") : !up && level !== "RENDAH" ? "Untuk Spot artinya: tunda beli dulu, atau tunggu harga sampai di area demand." : "";
  const uji = tf === "1w" ? "Weekly belum bisa dibuktikan: data uji baru ±1,5 tahun dan hasilnya berubah-ubah mengikuti arah pasar." : h1 ? (level === "TINGGI" ? `Uji kripto 38 koin: kondisi seperti ini berhasil ${nf(b, 1)}%, dibanding ${nf(a, 1)}% di hari biasa${up ? " (tahun 2025 hanya 50,8%)" : ""}.` : "Hanya potensi tinggi yang terbukti unggul di uji historis.") : `Uji 38 koin 2024–2026: tanda ${ar} di ${NP[tf]} berhasil ${nf(b, 1)}%, hampir sama dengan hari biasa (${nf(a, 1)}%). Jangan dijadikan alasan tunggal; arah Daily lebih bisa dipegang.`;
  return `<p style="margin:10px 0 6px">${inti}</p><p class="small" style="margin:6px 0">${zt}</p>${r.map(([ok, t]) => `<div class="row small" style="align-items:flex-start;padding:4px 0"><span style="width:18px">${ck(ok)}</span><span style="flex:1">${t}</span></div>`).join("")}${awas ? `<p class="small warn" style="margin:6px 0">${awas}</p>` : ""}
  <p class="tiny mute" style="margin:6px 0 0">Analisa tambahan, bukan penentu keputusan. Kuning = garis miring, merah = supply, hijau = demand, lingkaran merah = persilangan stochastic terakhir. ${uji}${x.saham ? " Aturan ini baru diuji di kripto, belum di saham atau emas." : ""}</p>`;
}
/* ---- kotak di lembar detail ---- */
let BX = null; // { id, x, tfs, tf, get }
async function data(b, tf) { let o = null; try { o = await b.get(tf); } catch {} return o; }
async function isi(b) {
  const d = document.getElementById("sqbox"), tf = b.tf; if (!d || BX !== b) return; d.querySelectorAll("[data-sq]").forEach((e) => e.classList.toggle("on", e.dataset.sq === tf));
  const h = hitung(await data(b, tf), tf, b.x.fund); if (BX !== b || b.tf !== tf || !document.body.contains(d)) return; const el = d.querySelector(".sqisi"), tg = d.querySelector(".sqtag");
  if (!h) { tg.textContent = ""; el.innerHTML = `<div class="empty small">Riwayat ${NP[tf]} ${esc(b.x.nama)} belum cukup untuk dianalisa (butuh 60 candle).</div>`; return; }
  const { side, level } = h.q; tg.className = `tiny sqtag ${level === "RENDAH" ? "mute" : side === "LONG" ? "up" : "down"}`; tg.textContent = level === "TINGGI" ? `potensi ${nama(side, h.q)}: tinggi` : level === "SEDANG" ? `condong ${side === "LONG" ? "naik" : "turun"}` : "belum ada arah";
  try { el.innerHTML = gambar(b.x.nama, tf, h) + teks(b.x, tf, h.q); } catch (e) { console.log("sqz", e); }
}
async function panah(b) { // ringkasan arah di tiap tombol
  for (const tf of b.tfs) { const h = hitung(await data(b, tf), tf, b.x.fund); if (BX !== b) return; const e = document.querySelector(`#sqbox [data-sq="${tf}"] i`); if (e) { const v = h?.q; e.className = !v || v.level === "RENDAH" ? "mute" : v.side === "LONG" ? "up" : "down"; e.textContent = !v || v.level === "RENDAH" ? " –" : v.side === "LONG" ? " ▲" : " ▼"; } }
}
function pasang(id, x, tfs, get) {
  const l = document.querySelector("#sheetbody .legend"); if (!l || document.getElementById("sqbox")) return;
  const b = (BX = { id, x, tfs, get, tf: PIL[x.fut ? "fut" : "spot"] }), d = document.createElement("div"); d.id = "sqbox";
  d.innerHTML = `<h2 style="margin-top:16px">Analisa Chart <span class="tiny sqtag" style="text-transform:none;letter-spacing:0"></span></h2><div class="seg" style="margin-bottom:8px">${tfs.map((t) => `<button data-sq="${t}">${NM[t]}<i style="font-style:normal"></i></button>`).join("")}</div><div class="sqisi"><div class="empty small">Memuat analisa…</div></div>`;
  l.after(d); l.insertAdjacentHTML("beforeend", `<span class="sqleg"><i style="background:none;border:2px solid #ef4444;width:11px;height:11px;border-radius:50%;box-sizing:border-box"></i>persilangan stochastic</span>`);
  d.querySelectorAll("[data-sq]").forEach((e) => (e.onclick = () => { b.tf = PIL[x.fut ? "fut" : "spot"] = e.dataset.sq; isi(b); })); isi(b).then(() => panah(b));
}
const dariC = async (keys, tf) => { try { await loadCharts(); } catch {} for (const k of keys) if (C?.[k]?.[tf]?.t?.length) return C[k][tf]; return null; };
const ambil = (sym, keys) => async (tf) => { let o = null; if (sym) try { o = await getBars(sym, tf); } catch {} return o?.t?.length ? o : dariC(keys, tf); };
const fut = (sym, fm) => { const r = row(sym); if (!r) return; const w = fm === "tr" ? r.tr5?.bias : r.side === "bullish" ? "LONG" : r.side === "bearish" ? "SHORT" : null;
  pasang(`${fm}:${sym}`, { nama: sym, fut: true, fund: r.sqz?.fund ?? r.funding ?? null, oi: r.oi_c24 ?? null, arah: w === "LONG" || w === "SHORT" ? w : null }, FT, ambil(sym, [`sop:${sym}`, `crypto:${sym}`])); };
const _s = openSop, _t = openTr, _d = openDetail, _p = openSpot;
openSop = function (sym) { const x = _s.apply(this, arguments); fut(sym, "sop"); return x; };
openTr = function (sym) { const x = _t.apply(this, arguments); fut(sym, "tr"); return x; };
openDetail = function (key) { const x = _d.apply(this, arguments), [m, s] = key.split(":"), k = m === "crypto"; pasang(key, { nama: m === "gold" ? "Emas" : s, saham: !k, fund: k ? row(s)?.sqz?.fund ?? null : null }, ST, ambil(k ? s : m === "gold" ? "XAU" : null, [key])); return x; };
openSpot = function (s) { const x = _p.apply(this, arguments), g = s === "XAU"; pasang("spot:" + s, { nama: g ? "Emas" : s, saham: g, fund: g ? null : row(s)?.sqz?.fund ?? null }, ST, ambil(s, [g ? "gold:XAU" : "crypto:" + s])); return x; };
/* daftar Futures: hanya ditulis bila potensi Daily tinggi (dihitung server) */
const _r = render;
render = function () { const x = _r.apply(this, arguments);
  if (D && TAB === "sop") document.querySelectorAll("#main .item[data-sop],#main .item[data-tr]").forEach((el) => { const q = row(el.dataset.sop || el.dataset.tr)?.sqz; if (!q || el.querySelector(".sqz")) return; const s = ["SHORT", "LONG"].find((k) => q[k]?.level === "TINGGI"); if (!s) return;
    const d = document.createElement("div"); d.className = "tiny sqz"; d.style.marginTop = "3px"; d.innerHTML = `⚡ <b class="${s === "LONG" ? "up" : "down"}">Berpotensi ${nama(s, q)}</b> (Daily)`; el.firstElementChild.appendChild(d); });
  return x; };
/* grafik utama: lingkaran merah di persilangan stochastic terakhir */
const _tv = tvChart;
tvChart = function (w, full, o) {
  _tv.apply(this, arguments); const c = CHL, bx = document.getElementById("sqbox"), pb = document.getElementById("pabox"), lg = document.querySelector("#sheetbody .legend");
  if (bx && pb && lg && lg.nextElementSibling !== bx) lg.after(bx); // tepat di bawah grafik, sebelum panel price action
  const b = BX; if (b && bx && o?.tf && b.chart !== o.tf) { const awal = b.chart == null; b.chart = o.tf; if (b.tfs.includes(o.tf) && b.tf !== o.tf && (!awal || b.x.fut)) { b.tf = o.tf; isi(b); } } // ikut timeframe grafik utama
  if (!c?.full || c.key !== o?.key) return; const k = c.chart.panes()[1]?.getSeries()[0], T = c.full.t, z = k && crosses(stoch(c.full)).pop(), leg = document.querySelector("#sheetbody .sqleg"); if (leg) leg.hidden = !z; if (!z) return;
  try { const ch = c.chart, t1 = T[z.i - 1] + WIB_S, t2 = T[z.i] + WIB_S; k.attachPrimitive({ paneViews: () => [{ zOrder: () => "top", renderer: () => ({ draw: (g) => g.useMediaCoordinateSpace(({ context: x }) => {
    const a = ch.timeScale().timeToCoordinate(t1), e = ch.timeScale().timeToCoordinate(t2), y = k.priceToCoordinate(z.v); if (a == null || e == null || y == null) return; x.beginPath(); x.arc(a + (e - a) * z.w, y, 13, 0, 2 * Math.PI); x.strokeStyle = "#ef4444"; x.lineWidth = 2; x.stroke(); }) }) }] });
  } catch (e) { console.log("sqz", e); } };
if (D && TAB === "sop") render();
Object.assign(window, { sqzHitung: hitung });
})();
