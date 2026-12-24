/* Smart Invest — Analisa price action di grafik Futures (Screening SOP & Technical Research).
   Berdasarkan riset 21 Des 2026:
   • Zona support/resistance = pivot fractal TERKONFIRMASI → clustering lebar ATR → skor (jumlah pantulan, peluruhan waktu,
     volume, konfluensi timeframe besar, angka bulat, volume profile) → status (aktif/tembus/flip/usang).   (Osler 2000; Chung & Bellotti 2021)
   • Struktur pasar HH/HL/LH/LL + BOS/CHoCH dari pivot terkonfirmasi (tanpa repaint).
   • Pola candlestick HANYA sebagai konfirmasi kecil di lokasi zona, dan hanya pola yang rekam jejaknya terbaik (Bulkowski; Moser & Brauneis 2026).
   • Peluang naik/turun = skor logit dengan bobot riset (tren TF besar 0,30 · struktur 0,20 · momentum 0,15 · lokasi S/R 0,15 · candle/sweep/volume/futures 0,05),
     dibatasi maks ±65% karena edge realistis hanya beberapa poin di atas 50%. Rekam jejak dihitung ulang pada grafik yang dibuka (walk-forward, tanpa melihat masa depan).
   Dimuat setelah skrip utama index.html (disisipkan cloud/pwa.py saat terbit). */
(() => {
const TFS = { "15m": 900, "30m": 1800, "45m": 2700, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800 };
const HTF = { "15m": "1h", "30m": "4h", "45m": "4h", "1h": "4h", "4h": "1d", "1d": "1w", "1w": null };
const CFG = { "15m": [5, 150, 400, 16], "30m": [5, 150, 400, 16], "45m": [4, 120, 350, 12], "1h": [5, 150, 400, 24], "4h": [4, 120, 300, 12], "1d": [3, 100, 250, 10], "1w": [2, 60, 150, 6] }; // pivot N, half-life, usang, horizon
const TFN = { "15m": "15 menit", "30m": "30 menit", "45m": "45 menit", "1h": "1 jam", "4h": "4 jam", "1d": "harian", "1w": "mingguan" };
const W = { htf: 0.30, st: 0.20, mom: 0.15, loc: 0.15, cdl: 0.05, swp: 0.05, vol: 0.05, fut: 0.05 }, K = 0.6;
const PAT = { // nama, arah, bobot, syarat lokasi; hanya pola dengan rekam jejak terbaik (lihat riset)
  MS: ["Morning star", 1, 1], EvS: ["Evening star", -1, 1], "3BC": ["Three black crows", -1, 1], "3WS": ["Three white soldiers", 1, 0.5],
  BE: ["Bearish engulfing", -1, 1], BuE: ["Bullish engulfing", 1, 0.5], PP: ["Piercing pattern", 1, 0.7], HM: ["Hammer", 1, 0.5], SS: ["Shooting star", -1, 0.5],
  BuH: ["Bullish harami", 1, 0.4], BeH: ["Bearish harami", -1, 0.4], HKb: ["Hikkake (bullish)", 1, 0.8], HKs: ["Hikkake (bearish)", -1, 0.8] };
const PA = { on: (LS.get("si_pa") ?? "1") !== "0", res: null, ctx: null };
const clip = (x, a = -1, b = 1) => Math.max(a, Math.min(b, x));
const emaA = (a, n) => { const k = 2 / (n + 1), o = []; let e = null; a.forEach((v, i) => { e = e == null ? v : v * k + e * (1 - k); o[i] = i >= n - 1 ? e : null; }); return o; };
function atrA(F, n = 14) { const o = []; let a = null; for (let i = 0; i < F.c.length; i++) { const tr = i ? Math.max(F.h[i] - F.l[i], Math.abs(F.h[i] - F.c[i - 1]), Math.abs(F.l[i] - F.c[i - 1])) : F.h[i] - F.l[i]; a = a == null ? tr : (a * (n - 1) + tr) / n; o[i] = a; } return o; }
function smaA(a, n) { const o = []; let s = 0; for (let i = 0; i < a.length; i++) { s += a[i] || 0; if (i >= n) s -= a[i - n] || 0; o[i] = i >= n - 1 ? s / n : null; } return o; }
function prep(F, tf) {
  const [N] = CFG[tf] || CFG["1h"], n = F.c.length, piv = [], vs = smaA(F.v || F.c.map(() => 0), 20);
  for (let i = N; i < n - N; i++) {
    let H = true, L = true;
    for (let j = i - N; j <= i + N; j++) { if (j === i) continue; if (F.h[j] > F.h[i] || (j < i && F.h[j] === F.h[i])) H = false; if (F.l[j] < F.l[i] || (j < i && F.l[j] === F.l[i])) L = false; if (!H && !L) break; }
    const vr = vs[i] ? (F.v[i] || 0) / vs[i] : 1;
    if (H) piv.push({ i, p: F.h[i], k: "H", vr }); if (L) piv.push({ i, p: F.l[i], k: "L", vr });
  }
  return { F, tf, N, piv, atr: atrA(F), e13: emaA(F.c, 13), e21: emaA(F.c, 21), vs };
}
const roundStep = (p) => Math.pow(10, Math.floor(Math.log10(Math.max(p, 1e-12)))) / 10;
function zonesAt(P, end, htfZ) {
  const { F, N, tf } = P, [, hl, stale] = CFG[tf], a = P.atr[end], lb = Math.max(0, end - 600), price = F.c[end];
  const ps = P.piv.filter((p) => p.i >= lb && p.i + N <= end).sort((x, y) => x.p - y.p); if (!ps.length || !a) return [];
  // volume profile (bin 0,1 ATR) → bin padat (HVN) = 20% teratas
  const bw = 0.1 * a, vp = new Map(); for (let i = lb; i <= end; i++) { const b = Math.round((F.h[i] + F.l[i] + F.c[i]) / 3 / bw); vp.set(b, (vp.get(b) || 0) + (F.v?.[i] || 0)); }
  const vv = [...vp.values()].sort((x, y) => y - x), hvnMin = vv[Math.max(0, Math.floor(vv.length * 0.2) - 1)] || Infinity;
  const cl = []; let cur = [ps[0]];
  for (const p of ps.slice(1)) { if (p.p - cur[cur.length - 1].p <= 0.35 * a) cur.push(p); else { cl.push(cur); cur = [p]; } } cl.push(cur);
  const out = [];
  for (const c of cl) {
    const lo0 = Math.min(...c.map((p) => p.p)), hi0 = Math.max(...c.map((p) => p.p)), mid = (lo0 + hi0) / 2, half = Math.min(Math.max((hi0 - lo0) / 2, 0.125 * a), 0.5 * a);
    const z = { lo: mid - half, hi: mid + half, mid, first: Math.min(...c.map((p) => p.i)), last: Math.max(...c.map((p) => p.i)), nH: c.filter((p) => p.k === "H").length, nL: c.filter((p) => p.k === "L").length };
    const idx = [...new Set(c.map((p) => p.i))].sort((x, y) => x - y); z.touches = idx.filter((v, k) => !k || v - idx[k - 1] > 3).length;
    let side = 0; z.breaks = 0; z.lastBreak = null;
    for (let b = z.last + 1; b <= end; b++) { const s = F.c[b] > z.hi + 0.25 * a ? 1 : F.c[b] < z.lo - 0.25 * a ? -1 : 0; if (s && side && s !== side) { z.breaks++; z.lastBreak = b; } if (s) side = s; }
    const age = end - z.last; if (age > stale || z.breaks >= 3) continue;
    const vr = c.reduce((s, p) => s + Math.min(p.vr, 3), 0) / c.length, step = roundStep(mid), rn = Math.abs(mid - Math.round(mid / step) * step) <= 0.25 * a;
    const hz = (htfZ || []).find((h) => h.lo <= z.hi && h.hi >= z.lo);
    let hv = false; for (let b = Math.floor(z.lo / bw); b <= Math.ceil(z.hi / bw); b++) if ((vp.get(b) || 0) >= hvnMin) { hv = true; break; }
    let s = Math.log1p(z.touches) + 0.8 * Math.pow(0.5, age / hl) + 0.5 * vr / 3 + (hz ? 0.7 * Math.max(0.5, hz.score / 100) : 0) + (rn ? 0.3 : 0) + (hv ? 0.3 : 0) - 0.6 * z.breaks;
    Object.assign(z, { age, vr, rn, htf: !!hz, hvn: hv, score: Math.round(clip(100 * s / 4.5, 0, 100)) });
    z.role = z.hi < price ? "S" : z.lo > price ? "R" : "IN";
    z.flip = z.breaks > 0 && ((z.role === "S" && z.nH > z.nL) || (z.role === "R" && z.nL > z.nH));
    if (z.score >= 12) out.push(z);
  }
  // non-max suppression (jarak < 0,5 ATR) lalu 3 terkuat di atas & 3 di bawah harga (terkuat × kedekatan)
  const keep = []; for (const z of out.sort((x, y) => y.score - x.score)) if (!keep.some((k) => z.lo - k.hi < 0.5 * a && k.lo - z.hi < 0.5 * a)) keep.push(z);
  const key = (z) => z.score * Math.exp(-Math.abs(z.mid - price) / (8 * a));
  const up = keep.filter((z) => z.role === "R").sort((x, y) => key(y) - key(x)).slice(0, 3), dn = keep.filter((z) => z.role === "S").sort((x, y) => key(y) - key(x)).slice(0, 3), inn = keep.filter((z) => z.role === "IN").slice(0, 1);
  return [...inn, ...up, ...dn];
}
function structAt(P, end) {
  const { F, N } = P, conf = P.piv.filter((p) => p.i + N <= end).sort((x, y) => x.i + 0 - y.i);
  const H = conf.filter((p) => p.k === "H"), L = conf.filter((p) => p.k === "L"); let lab = 0, lbl = "range";
  if (H.length >= 2 && L.length >= 2) { const hh = H[H.length - 1].p > H[H.length - 2].p, hl = L[L.length - 1].p > L[L.length - 2].p;
    lab = hh && hl ? 1 : !hh && !hl ? -1 : 0; lbl = (hh ? "HH" : "LH") + " + " + (hl ? "HL" : "LL"); }
  // BOS / CHoCH: close menembus pivot terkonfirmasi terakhir
  const ev = []; let st = 0, ph = null, pl = null, k = 0; const byConf = conf.slice().sort((x, y) => x.i - y.i);
  for (let b = Math.max(0, end - 400); b <= end; b++) {
    while (k < byConf.length && byConf[k].i + N <= b) { const p = byConf[k++]; if (p.k === "H") ph = { ...p, used: false }; else pl = { ...p, used: false }; }
    if (ph && !ph.used && F.c[b] > ph.p) { ev.push({ b, from: ph.i, lvl: ph.p, dir: 1, t: st === -1 ? "CHoCH" : "BOS" }); st = 1; ph.used = true; }
    if (pl && !pl.used && F.c[b] < pl.p) { ev.push({ b, from: pl.i, lvl: pl.p, dir: -1, t: st === 1 ? "CHoCH" : "BOS" }); st = -1; pl.used = true; }
  }
  const last = ev[ev.length - 1]; let x = lab;
  if (last && last.t === "CHoCH" && Math.sign(lab) !== last.dir && end - last.b <= 40) x = 0.5 * last.dir;
  return { x, lab, lbl, ev, state: st, last };
}
function pats(F, i, a) { // pola yang selesai di candle i
  if (i < 10) return [];
  const o = F.o, h = F.h, l = F.l, c = F.c, B = (j) => Math.abs(c[j] - o[j]), up = (j) => c[j] > o[j], dn = (j) => c[j] < o[j];
  let ab = 0; for (let j = i - 10; j < i; j++) ab += B(j); ab /= 10;
  const preDn = (s) => c[s - 1] < c[s - 6], preUp = (s) => c[s - 1] > c[s - 6], out = [];
  const uw = (j) => h[j] - Math.max(o[j], c[j]), lw = (j) => Math.min(o[j], c[j]) - l[j];
  if (dn(i - 2) && B(i - 2) >= ab && B(i - 1) <= 0.35 * B(i - 2) && Math.max(o[i - 1], c[i - 1]) <= c[i - 2] + 0.1 * a && up(i) && c[i] > (o[i - 2] + c[i - 2]) / 2 && preDn(i - 2)) out.push("MS");
  if (up(i - 2) && B(i - 2) >= ab && B(i - 1) <= 0.35 * B(i - 2) && Math.min(o[i - 1], c[i - 1]) >= c[i - 2] - 0.1 * a && dn(i) && c[i] < (o[i - 2] + c[i - 2]) / 2 && preUp(i - 2)) out.push("EvS");
  if ([i - 2, i - 1, i].every((j) => dn(j) && B(j) >= 0.6 * ab && lw(j) <= 0.35 * B(j)) && c[i] < c[i - 1] && c[i - 1] < c[i - 2] && o[i - 1] <= o[i - 2] && o[i] <= o[i - 1] && preUp(i - 2)) out.push("3BC");
  if ([i - 2, i - 1, i].every((j) => up(j) && B(j) >= 0.6 * ab && uw(j) <= 0.35 * B(j)) && c[i] > c[i - 1] && c[i - 1] > c[i - 2] && o[i - 1] >= o[i - 2] && o[i] >= o[i - 1] && preDn(i - 2)) out.push("3WS");
  if (up(i - 1) && dn(i) && o[i] >= c[i - 1] && c[i] <= o[i - 1] && B(i) > B(i - 1) && preUp(i - 1)) out.push("BE");
  if (dn(i - 1) && up(i) && o[i] <= c[i - 1] && c[i] >= o[i - 1] && B(i) > B(i - 1) && preDn(i - 1)) out.push("BuE");
  if (dn(i - 1) && B(i - 1) >= ab && up(i) && o[i] < c[i - 1] && c[i] > (o[i - 1] + c[i - 1]) / 2 && c[i] < o[i - 1] && preDn(i - 1)) out.push("PP");
  if (B(i) > 0 && lw(i) >= 2 * B(i) && uw(i) <= 0.3 * B(i) + 0.05 * (h[i] - l[i]) && preDn(i)) out.push("HM");
  if (B(i) > 0 && uw(i) >= 2 * B(i) && lw(i) <= 0.3 * B(i) + 0.05 * (h[i] - l[i]) && preUp(i)) out.push("SS");
  const inBody = Math.max(o[i], c[i]) <= Math.max(o[i - 1], c[i - 1]) && Math.min(o[i], c[i]) >= Math.min(o[i - 1], c[i - 1]) && B(i) < 0.6 * B(i - 1);
  if (dn(i - 1) && B(i - 1) >= ab && up(i) && inBody && preDn(i - 1)) out.push("BuH");
  if (up(i - 1) && B(i - 1) >= ab && dn(i) && inBody && preUp(i - 1)) out.push("BeH");
  for (let j = i - 4; j <= i - 2; j++) { // hikkake: inside bar j, false break j+1, konfirmasi close menembus sisi lain inside bar ≤ 3 candle
    if (!(h[j] < h[j - 1] && l[j] > l[j - 1])) continue; const f = j + 1;
    if (h[f] < h[j] && l[f] < l[j] && c[i] > h[j] && ![...Array(i - f - 1).keys()].some((k) => c[f + 1 + k] > h[j])) out.push("HKb");
    if (l[f] > l[j] && h[f] > h[j] && c[i] < l[j] && ![...Array(i - f - 1).keys()].some((k) => c[f + 1 + k] < l[j])) out.push("HKs");
  }
  return out;
}
const near = (z, v, a) => v >= z.lo - 0.35 * a && v <= z.hi + 0.35 * a;
function patsAtZones(P, from, to, zones) { // hanya pola di lokasi zona yang searah perannya
  const { F } = P, res = [];
  for (let i = Math.max(10, from); i <= to; i++) { const a = P.atr[i]; for (const k of pats(F, i, a)) { const [nm, dir, w] = PAT[k], lo = Math.min(F.l[i], F.l[i - 1], F.l[i - 2]), hi = Math.max(F.h[i], F.h[i - 1], F.h[i - 2]);
    const z = zones.find((z) => dir > 0 ? (z.role !== "R" || z.flip) && near(z, lo, a) : (z.role !== "S" || z.flip) && near(z, hi, a));
    if (z) res.push({ i, k, nm, dir, w, z }); } }
  return res;
}
function htfAt(Q, tEnd) { // candle TF besar terakhir yang SUDAH tutup sebelum tEnd
  if (!Q) return null; const sec = TFS[Q.tf]; let j = Q.F.t.length - 1; while (j >= 0 && Q.F.t[j] + sec > tEnd) j--; return j >= 30 ? j : null;
}
function featAt(P, end, Q, fut) {
  const { F } = P, a = P.atr[end], price = F.c[end], tEnd = F.t[end] + TFS[P.tf];
  const j = htfAt(Q, tEnd), htfZ = j != null ? zonesAt(Q, j, null) : null;
  const Z = zonesAt(P, end, htfZ), S = structAt(P, end), x = {}, why = [];
  if (j != null) { const up = Q.e13[j] > Q.e21[j], ab = Q.F.c[j] > Q.e21[j]; x.htf = (up ? 0.5 : -0.5) + (ab ? 0.5 : -0.5);
    why.push(["htf", `Tren ${TFN[Q.tf]}: EMA13 ${up ? "di atas" : "di bawah"} EMA21, harga ${ab ? "di atas" : "di bawah"} EMA21`]); }
  else { const up = P.e13[end] > P.e21[end], ab = price > P.e21[end]; x.htf = ((up ? 0.5 : -0.5) + (ab ? 0.5 : -0.5)) * 0.7; why.push(["htf", `Tren ${TFN[P.tf]}: EMA13 ${up ? "di atas" : "di bawah"} EMA21`]); }
  x.st = S.x; why.push(["st", `Struktur ${TFN[P.tf]}: ${S.lbl}${S.last ? ` · terakhir ${S.last.t} ${S.last.dir > 0 ? "naik" : "turun"} ${end - S.last.b} candle lalu` : ""}`]);
  let sd = 0, m = 0; for (let i = end - 49; i <= end; i++) { const r = Math.log(F.c[i] / F.c[i - 1]); sd += r * r; m++; } sd = Math.sqrt(sd / m) * Math.sqrt(20);
  const r20 = Math.log(price / F.c[end - 20]); x.mom = sd ? clip(r20 / sd / 2) : 0; why.push(["mom", `Momentum 20 candle ${r20 >= 0 ? "+" : ""}${nf(r20 * 100, 1)}%`]);
  const sup = Z.filter((z) => (z.role === "S" || z.role === "IN") && z.score >= 60 && price <= z.hi + 0.5 * a && price >= z.lo - 0.5 * a).sort((p, q) => q.score - p.score)[0];
  const res = Z.filter((z) => (z.role === "R" || z.role === "IN") && z.score >= 60 && price >= z.lo - 0.5 * a && price <= z.hi + 0.5 * a).sort((p, q) => q.score - p.score)[0];
  x.loc = sup && x.htf >= 0 ? 1 : res && x.htf <= 0 ? -1 : sup ? 0.3 : res ? -0.3 : 0;
  if (sup) why.push(["loc", `Harga di support kuat ${pxs(sup.lo)}–${pxs(sup.hi)} (skor ${sup.score}, ${sup.touches}× pantulan)`]);
  else if (res) why.push(["loc", `Harga di resistance kuat ${pxs(res.lo)}–${pxs(res.hi)} (skor ${res.score}, ${res.touches}× pantulan)`]);
  else why.push(["loc", "Harga tidak di zona kuat (di tengah)"]);
  const cp = patsAtZones(P, end - 2, end, Z); x.cdl = clip(cp.reduce((s, p) => s + p.dir * p.w, 0));
  if (cp.length) why.push(["cdl", "Pola di zona: " + cp.map((p) => p.nm).join(", ")]);
  x.swp = 0; for (let i = end - 2; i <= end; i++) for (const z of Z) {
    if (z.role !== "R" && F.l[i] < z.lo && F.c[i] > z.lo) { x.swp = 1; why.push(["swp", `Sweep di bawah support ${pxs(z.lo)} lalu close kembali (stop hunt)`]); }
    if (z.role !== "S" && F.h[i] > z.hi && F.c[i] < z.hi) { x.swp = -1; why.push(["swp", `Sweep di atas resistance ${pxs(z.hi)} lalu close kembali`]); } }
  const vr = P.vs[end] ? (F.v[end] || 0) / P.vs[end] : 1; x.vol = vr >= 1.5 ? Math.sign(F.c[end] - F.o[end]) * clip((vr - 1) / 1.5, 0, 1) : 0;
  if (x.vol) why.push(["vol", `Volume ${nf(vr, 1)}× rata-rata pada candle ${F.c[end] >= F.o[end] ? "naik" : "turun"}`]);
  x.fut = 0;
  if (fut) { let f = 0, n = 0; const fr = fut.funding;
    if (fr != null) { const v = fr > 0.1 ? -1 : fr > 0.05 ? -0.5 : fr < -0.08 ? 1 : fr < -0.03 ? 0.5 : 0; f += v; n++; if (v) why.push(["fut", `Funding ${nf(fr, 4)}%: ${v < 0 ? "posisi long ramai (rawan long squeeze)" : "posisi short ramai (rawan short squeeze)"}`]); }
    if (fut.oi != null && fut.chg != null) { const v = fut.chg > 0 ? (fut.oi > 0 ? 0.5 : -0.3) : (fut.oi > 0 ? -0.5 : 0.3); f += v; n++;
      why.push(["fut", `24 jam: harga ${fut.chg > 0 ? "naik" : "turun"}, OI ${fut.oi > 0 ? "naik" : "turun"} → ${fut.chg > 0 ? (fut.oi > 0 ? "posisi baru mendorong naik" : "naik karena short ditutup (rawan berhenti)") : (fut.oi > 0 ? "posisi short baru menekan" : "turun karena long ditutup")}`]); }
    x.fut = n ? clip(f / n) : 0; }
  let z = 0; for (const k in W) z += W[k] * (x[k] || 0);
  const p = 1 / (1 + Math.exp(-K * z));
  return { x, z, p, Z, S, cp, why, a, price, htfZ, j };
}
function track(P, Q) { // rekam jejak walk-forward pada grafik ini (fitur hanya dari candle yang sudah tutup sebelum titik uji)
  const n = P.F.c.length - 1, H = CFG[P.tf][3], step = Math.max(1, Math.floor(H / 4)), start = Math.max(120, n - 1 - H - 450);
  let ok = 0, nn = 0, up = 0, okU = 0, nU = 0, okD = 0, nD = 0;
  for (let i = start; i + H <= n - 1; i += step) {
    const f = featAt(P, i, Q, null); if (Math.abs(f.p - 0.5) < 0.03) continue;
    const real = P.F.c[i + H] > P.F.c[i], pr = f.p > 0.5; nn++; if (real) up++; if (pr === real) ok++;
    if (pr) { nU++; if (real) okU++; } else { nD++; if (!real) okD++; } }
  if (nn < 15) return null;
  const hit = ok / nn, base = Math.max(up, nn - up) / nn, ci = 1.96 * Math.sqrt(hit * (1 - hit) / nn);
  return { n: nn, hit, base, ci, H, upU: nU ? okU / nU : null, nU, dnD: nD ? okD / nD : null, nD, edge: hit - base };
}
function analyze(F, tf, Fh, fut) {
  const n = F.c.length; if (n < 140 || !CFG[tf]) return null;
  const C = Object.fromEntries(["t", "o", "h", "l", "c", "v"].map((k) => [k, (F[k] || F.c.map(() => 0)).slice(0, n - 1)])); // hanya candle yang sudah tutup
  const P = prep(C, tf), Q = Fh && HTF[tf] && Fh.c.length > 60 ? prep(Fh, HTF[tf]) : null, end = C.c.length - 1;
  const f = featAt(P, end, Q, fut), tr = track(P, Q), mark = patsAtZones(P, end - 60, end, f.Z).slice(-3);
  const noEdge = Math.abs(f.p - 0.5) < 0.03 || (tr && tr.hit <= tr.base);
  return { ...f, tf, P, tr, mark, noEdge, ev: f.S.ev.slice(-2), live: F.c[n - 1] };
}
/* ---------------- harga sangat kecil (mis. PEPE 0,000004123): tampilkan 4 angka penting ---------------- */
const decOf = (v) => { const a = Math.abs(v); return a >= 1000 ? 0 : a >= 1 ? 2 : Math.min(12, Math.max(4, 3 - Math.floor(Math.log10(a || 1e-12)))); };
const pxs = (v) => v == null || isNaN(v) ? "–" : Math.abs(v) >= 0.01 ? px(v) : Number(v).toLocaleString("id-ID", { minimumFractionDigits: decOf(v), maximumFractionDigits: decOf(v) });
const PLX = (W, xl) => Math.max(xl == null ? W * 0.7 : xl + 8, W * 0.7); // area rencana = ±30% kanan grafik
planOverlay = function (chart, cs, p, n) {
  const box = $("#tvc").parentElement, cv = document.createElement("canvas");
  cv.style.cssText = "position:absolute;left:0;top:0;pointer-events:none;z-index:2"; box.appendChild(cv);
  [[p.sl, "#f04444"], [p.lo, "#f97316"], [p.hi, "#f97316"], ...p.tps.map((t) => [t.v, "#14b8a6"])].forEach(([v, c]) => cs.createPriceLine({ price: v, color: c, lineVisible: false, axisLabelVisible: true, title: "" }));
  let sig = "";
  const draw = () => {
    if (!CHL || CHL.chart !== chart || !cv.isConnected) return; requestAnimationFrame(draw);
    const ts = chart.timeScale(), Wd = ts.width(); let H; try { H = chart.panes()[0].getHeight(); } catch { H = box.clientHeight; }
    const y = (v) => cs.priceToCoordinate(v), xl = ts.logicalToCoordinate(n - 1), price = CHL.last?.close;
    const key = [Wd, H, y(p.sl), y(p.tps[p.tps.length - 1].v), y(p.e), xl, price].join("|"); if (key === sig || !Wd || !H) return; sig = key;
    const dpr = window.devicePixelRatio || 1; cv.width = Wd * dpr; cv.height = H * dpr; cv.style.width = Wd + "px"; cv.style.height = H + "px";
    const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, Wd, H);
    const x1 = Wd - 2, x0 = Math.min(PLX(Wd, xl), Wd - 60), vis = (yy) => yy != null && yy > -2 && yy < H + 2;
    g.font = "700 10px system-ui, sans-serif"; g.textBaseline = "middle"; g.textAlign = "right";
    const used = [], lab = (t, yy, c) => { if (!vis(yy) || used.some((u) => Math.abs(u - yy) < 12)) return; used.push(yy); const w = g.measureText(t).width + 6; g.fillStyle = "rgba(11,18,25,.85)"; g.fillRect(x1 - w, yy - 7, w, 14); g.fillStyle = c; g.fillText(t, x1 - 3, yy); };
    const line = (v, c, dash) => { const yy = y(v); if (!vis(yy)) return; g.strokeStyle = c; g.lineWidth = 1.2; g.setLineDash(dash || [5, 4]); g.beginPath(); g.moveTo(x0, yy); g.lineTo(x1, yy); g.stroke(); g.setLineDash([]); };
    const ya = y(p.hi), yb = y(p.lo);
    if (ya != null && yb != null) { const t = Math.min(ya, yb), h = Math.max(4, Math.abs(yb - ya)); g.fillStyle = "rgba(249,115,22,.28)"; g.fillRect(x0, t, x1 - x0, h); g.strokeStyle = "#f97316"; g.lineWidth = 1; g.strokeRect(x0 + .5, t + .5, x1 - x0 - 1, h - 1); }
    line(p.sl, "#f04444");
    if (p.inv != null) line(p.inv, "rgba(248,113,113,.55)", [2, 4]);
    p.tps.forEach((tp) => { const done = p.L ? price >= tp.v : price <= tp.v; line(tp.v, done ? "rgba(34,197,94,.45)" : "#2dd4bf", done ? [] : null); });
    const yE = y(p.e), lastTp = p.tps[p.tps.length - 1], yT = y(lastTp.v);
    if (yE != null && yT != null) { const ax0 = x0 + 6, ax1 = x0 + (x1 - x0) * 0.45, ty = Math.max(4, Math.min(H - 4, yT));
      g.strokeStyle = "rgba(45,212,191,.8)"; g.lineWidth = 1.4; g.setLineDash([4, 4]); g.beginPath(); g.moveTo(ax0, yE); g.lineTo(ax1, ty); g.stroke(); g.setLineDash([]);
      const an = Math.atan2(ty - yE, ax1 - ax0); g.fillStyle = "#2dd4bf"; g.beginPath(); g.moveTo(ax1, ty); g.lineTo(ax1 - 8 * Math.cos(an - 0.45), ty - 8 * Math.sin(an - 0.45)); g.lineTo(ax1 - 8 * Math.cos(an + 0.45), ty - 8 * Math.sin(an + 0.45)); g.closePath(); g.fill(); }
    lab("ENTRY", ya != null && yb != null ? (ya + yb) / 2 : null, "#fb923c");
    lab(`SL ${nf(Math.abs(p.sl / p.e - 1) * 100, 1)}%`, y(p.sl), "#f87171");
    p.tps.forEach((tp) => { const done = p.L ? price >= tp.v : price <= tp.v; lab(`${done ? "✓" : ""}${tp.n}`, y(tp.v), done ? "#86efac" : "#2dd4bf"); });
    [[p.sl, "SL"], ...p.tps.map((t) => [t.v, t.n])].forEach(([v, nm]) => { const yy = y(v); if (yy == null || vis(yy)) return; const up = yy < 0; lab(`${up ? "↑" : "↓"} ${nm}`, up ? 30 : H - 12, nm === "SL" ? "#f87171" : "#2dd4bf"); });
    g.textAlign = "right"; g.fillStyle = "rgba(232,238,245,.75)"; g.font = "700 10px system-ui, sans-serif"; g.fillText(`${p.L ? "LONG" : "SHORT"} · RR maks 1:${nf(lastTp.rr, 1)}`, x1 - 3, 40);
    const st = planState(p, price), el = $("#tvst");
    if (el && st) { let t = st.t; if (Math.abs(p.e) < 0.01) { const vals = t.startsWith("❌ Harga menembus") ? [p.inv] : t.startsWith("❌") ? [p.sl] : [p.lo, p.hi]; for (const v of vals) t = t.replace(px(v), pxs(v)); }
      el.innerHTML = esc(t) + (p.local ? ` <span class="tiny mute">(Fibonacci dari grafik ${esc(CHL.tf || "")} yang dibuka)</span>` : ""); el.style.borderColor = st.c; el.style.color = st.c; }
  };
  requestAnimationFrame(draw);
};
/* ---------------- gambar di grafik ---------------- */
function overlay(chart, cs, R, n, hasPlan) {
  const box = $("#tvc").parentElement, cv = document.createElement("canvas");
  cv.style.cssText = "position:absolute;left:0;top:0;pointer-events:none;z-index:1"; box.appendChild(cv);
  const k = (z) => z.score * Math.exp(-Math.abs(z.mid - R.live) / (8 * R.a));
  const show = [...R.Z.filter((z) => z.role === "IN" && z.score >= 40), ...R.Z.filter((z) => z.role === "R").sort((a, b) => k(b) - k(a)).slice(0, 2), ...R.Z.filter((z) => z.role === "S").sort((a, b) => k(b) - k(a)).slice(0, 2)];
  const ev = R.ev.slice(-1), mk = R.mark.filter((m) => R.P.F.c.length - 1 - m.i <= 20).slice(-1);
  let sig = "";
  const draw = () => {
    if (!CHL || CHL.chart !== chart || !cv.isConnected) return; requestAnimationFrame(draw);
    const ts = chart.timeScale(), Wd = ts.width(); let Hh; try { Hh = chart.panes()[0].getHeight(); } catch { Hh = box.clientHeight; }
    const y = (v) => cs.priceToCoordinate(v), x = (i) => ts.logicalToCoordinate(i), xl = x(n);
    const key = [Wd, Hh, y(R.price), xl, x(n - 60), PA.on].join("|"); if (key === sig || !Wd || !Hh) return; sig = key;
    const dpr = window.devicePixelRatio || 1; cv.width = Wd * dpr; cv.height = Hh * dpr; cv.style.width = Wd + "px"; cv.style.height = Hh + "px";
    const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, Wd, Hh); if (!PA.on) return;
    const xr = hasPlan ? Math.min(PLX(Wd, xl), Wd - 60) - 4 : Wd; // jangan menimpa area rencana di kanan
    g.font = "600 9px system-ui, sans-serif"; g.textBaseline = "middle"; const used = [];
    for (const z of show) {
      const y1 = y(z.hi), y2 = y(z.lo); if (y1 == null || y2 == null || (y1 < 0 && y2 < 0) || (y1 > Hh && y2 > Hh)) continue;
      const col = z.flip ? "192,132,252" : z.role === "S" ? "34,197,94" : z.role === "R" ? "240,68,68" : "234,179,8";
      const xs = Math.max(0, Math.min(x(z.first) ?? 0, xr - 40)), t = Math.min(y1, y2), h = Math.max(2, Math.abs(y2 - y1));
      g.fillStyle = `rgba(${col},${0.05 + 0.11 * z.score / 100})`; g.fillRect(xs, t, xr - xs, h);
      g.strokeStyle = `rgba(${col},${0.25 + 0.35 * z.score / 100})`; g.lineWidth = 1; g.setLineDash(z.breaks ? [3, 4] : []);
      g.beginPath(); g.moveTo(xs, t + .5); g.lineTo(xr, t + .5); g.moveTo(xs, t + h - .5); g.lineTo(xr, t + h - .5); g.stroke(); g.setLineDash([]);
      const ly = t + h / 2; if (used.some((u) => Math.abs(u - ly) < 12)) continue; used.push(ly);
      const lab = `${z.flip ? "flip " : ""}${z.role === "S" ? "S" : z.role === "R" ? "R" : "zona"} ${z.score}`, tw = g.measureText(lab).width + 5;
      g.fillStyle = "rgba(11,18,25,.7)"; g.fillRect(2, ly - 6, tw, 12); g.fillStyle = `rgba(${col},.95)`; g.textAlign = "left"; g.fillText(lab, 4.5, ly);
    }
    for (const e of ev) { const yy = y(e.lvl), xa = x(e.from), xb = x(e.b); if (yy == null || xa == null || xb == null || yy < 0 || yy > Hh || xb > xr) continue;
      const c = e.dir > 0 ? "rgba(56,189,248,.85)" : "rgba(251,146,60,.85)"; g.strokeStyle = c; g.lineWidth = 1; g.setLineDash(e.t === "CHoCH" ? [3, 3] : []); g.beginPath(); g.moveTo(xa, yy); g.lineTo(xb, yy); g.stroke(); g.setLineDash([]);
      g.fillStyle = c; g.textAlign = "center"; g.fillText(e.t, (xa + xb) / 2, yy + (e.dir > 0 ? -7 : 7)); }
    for (const m of mk) { const xx = x(m.i), F = R.P.F; if (xx == null || xx < 0 || xx > xr) continue; const yy = m.dir > 0 ? y(F.l[m.i]) + 12 : y(F.h[m.i]) - 12; if (yy == null) continue;
      g.fillStyle = m.dir > 0 ? "#4ade80" : "#f87171"; g.textAlign = "center"; g.fillText(`${m.dir > 0 ? "▲" : "▼"}${m.k}`, xx, yy); }
  };
  requestAnimationFrame(draw);
}
/* ---------------- panel ringkasan ---------------- */
function panel(R, sym) {
  if (!R) return '<div class="card small mute" style="margin-top:8px">Analisa price action butuh minimal ±140 candle.</div>';
  const pu = R.p, dir = R.noEdge ? 0 : pu > 0.5 ? 1 : -1, pct0 = (v) => nf(v * 100, 0) + "%";
  const head = dir ? `<b class="${dir > 0 ? "up" : "down"}">${dir > 0 ? "Condong NAIK" : "Condong TURUN"} — peluang ${dir > 0 ? "naik" : "turun"} ≈${pct0(dir > 0 ? pu : 1 - pu)}</b>` : `<b class="warn">TIDAK ADA EDGE — peluang naik ${pct0(pu)}</b>`;
  const contrib = R.why.map(([k, t]) => ({ k, t, v: W[k] * (R.x[k] || 0) })).sort((a, b) => Math.abs(b.v) - Math.abs(a.v));
  const T = R.tr, H = CFG[R.tf][3];
  const zl = (z) => `<li><span class="mono">${pxs(z.lo)}–${pxs(z.hi)}</span> · ${z.flip ? '<b style="color:#c084fc">flip</b> ' : ""}<b class="${z.role === "S" ? "up" : z.role === "R" ? "down" : "warn"}">${z.role === "S" ? "support" : z.role === "R" ? "resistance" : "harga di dalam zona"}</b> · kekuatan <b>${z.score}</b>/100 <span class="tiny mute">(${z.touches}× pantulan${z.htf ? " · searah zona TF besar" : ""}${z.rn ? " · angka bulat" : ""}${z.hvn ? " · volume padat" : ""}${z.breaks ? ` · ${z.breaks}× ditembus` : ""} · ${nf(Math.abs(z.mid / R.live - 1) * 100, 2)}% dari harga)</span></li>`;
  const sup = R.Z.filter((z) => z.role !== "R").sort((a, b) => b.mid - a.mid), res = R.Z.filter((z) => z.role === "R").sort((a, b) => a.mid - b.mid);
  return `<div class="card" style="margin-top:10px"><div class="row"><h2 style="margin:0">Analisa price action ${TFN[R.tf]}</h2><span class="sp"></span><button class="chip" id="pa_tg" style="padding:2px 8px;font-size:11px">${PA.on ? "Sembunyikan zona" : "Tampilkan zona"}</button></div>
  <p class="small" style="margin:8px 0 4px">${head} <span class="tiny mute">dalam ±${H} candle (${TFN[R.tf]}) ke depan</span></p>
  <div style="height:8px;border-radius:5px;background:linear-gradient(90deg,#f04444 0%,#f04444 ${pct0(1 - pu)},#22c55e ${pct0(1 - pu)})"></div>
  <p class="tiny mute" style="margin:4px 0 0">Batas maksimum sengaja ±65%: riset menunjukkan edge realistis dari price action hanya beberapa poin di atas 50%.</p>
  ${T ? `<div class="explain" style="margin-top:8px"><b>Rekam jejak di grafik ini</b><p>Diuji pada ${T.n} titik di masa lalu grafik ${esc(sym)} ${TFN[R.tf]} (tanpa melihat data sesudahnya): tebakan arah ${T.H} candle ke depan benar <b>${pct0(T.hit)} ± ${pct0(T.ci)}</b>, dibanding <b>${pct0(T.base)}</b> bila selalu menebak arah mayoritas. ${T.edge > 0.03 ? '<b class="up">Ada keunggulan di grafik ini.</b>' : T.edge > 0 ? '<b class="warn">Keunggulan tipis — perlakukan sebagai petunjuk lemah.</b>' : '<b class="down">Tidak lebih baik dari tebakan sederhana di grafik ini — jangan jadikan dasar entry.</b>'}${T.nU && T.nD ? ` <span class="tiny mute">(sinyal naik benar ${pct0(T.upU)} dari ${T.nU}; sinyal turun benar ${pct0(T.dnD)} dari ${T.nD})</span>` : ""}</p></div>` : ""}
  <h2 style="margin-top:12px">Alasan (urut paling berpengaruh)</h2>
  <ul class="clean small">${contrib.map((c) => `<li>${c.v > 0.004 ? "🟢" : c.v < -0.004 ? "🔴" : "⚪"} ${esc(c.t)}</li>`).join("")}</ul>
  <h2 style="margin-top:12px">Resistance terdekat</h2><ul class="clean small">${res.map(zl).join("") || '<li class="mute">Tidak ada zona di atas harga dalam data ini.</li>'}</ul>
  <h2 style="margin-top:12px">Support terdekat</h2><ul class="clean small">${sup.map(zl).join("") || '<li class="mute">Tidak ada zona di bawah harga dalam data ini.</li>'}</ul>
  ${R.mark.length ? `<h2 style="margin-top:12px">Pola candle di zona (60 candle terakhir)</h2><ul class="clean small">${R.mark.map((m) => `<li>${m.dir > 0 ? "▲" : "▼"} <b>${m.nm}</b> <span class="tiny mute">${R.P.F.c.length - 1 - m.i} candle lalu, di ${m.z.role === "S" ? "support" : m.z.role === "R" ? "resistance" : "zona"} ${pxs(m.z.lo)}–${pxs(m.z.hi)}</span></li>`).join("")}</ul>` : ""}
  ${R.ev.length ? `<p class="small" style="margin-top:8px">Struktur: ${R.ev.map((e) => `<b>${e.t}</b> ${e.dir > 0 ? "naik" : "turun"} di <span class="mono">${pxs(e.lvl)}</span> (${R.P.F.c.length - 1 - e.b} candle lalu)`).join(" · ")}</p>` : ""}
  <details class="tiny" style="margin-top:8px"><summary>Cara membaca & dasar riset</summary><p style="line-height:1.5">
  <b>Kotak hijau</b> = support, <b>merah</b> = resistance, <b>ungu (FLIP)</b> = level yang sudah ditembus dan berganti peran, <b>kuning</b> = harga sedang di dalam zona; makin pekat = makin kuat. Garis putus-putus = zona pernah ditembus.
  Kekuatan zona naik bila sering memantulkan harga, masih baru, bervolume besar, searah zona timeframe besar, dekat angka bulat, atau di area volume padat — sesuai riset Osler (Federal Reserve NY, 2000) dan Chung & Bellotti (2021): level yang sering memantul cenderung memantul lagi, tetapi kekuatannya meluruh seiring waktu.
  <b>BOS</b> = penembusan struktur searah tren, <b>CHoCH</b> = penembusan berlawanan (tanda awal pembalikan). Pivot baru dihitung setelah ${R.P.N} candle sesudahnya terbentuk, jadi tidak berubah-ubah (tanpa repaint).
  Label pola (▲/▼ MS, EvS, BE, 3BC, HM, SS, PP, BuH/BeH, HKb/HKs) hanya muncul bila pola terjadi di zona yang sesuai. Pola candle sendirian hampir tidak punya keunggulan setelah biaya (Marshall-Young-Rose 2006; Moser & Brauneis 2026), jadi bobotnya kecil.
  Peluang dihitung dari tren timeframe besar (30%), struktur (20%), momentum (15%), lokasi di zona (15%), pola candle, sweep, volume, dan data futures (masing-masing 5%). Bukan jaminan; gunakan bersama rencana entry, SL, dan ukuran posisi.</p></details></div>`;
}
/* ---------------- sambungkan ke grafik Futures ---------------- */
const _tv = tvChart;
tvChart = function (wrap, full, o) {
  _tv(wrap, full, o);
  const lastP = full.c[full.c.length - 1];
  if (CHL && Math.abs(lastP) < 0.01) { try { // koin harga sangat kecil: sumbu & legenda pakai 4 angka penting
    const d = decOf(lastP), C0 = CHL; C0.chart.applyOptions({ localization: { locale: "id-ID", priceFormatter: pxs } }); C0.cs.applyOptions({ priceFormat: { type: "price", precision: d, minMove: Math.pow(10, -d) } });
    const leg = $("#tvleg"), lg = (b) => { if (!b || !leg) return; const up = b.close >= b.open; leg.innerHTML = `<span class="mute">${new Date((b.time - 7 * 3600) * 1000).toLocaleString("id-ID", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jakarta" })}</span> O <b>${pxs(b.open)}</b> H <b>${pxs(b.high)}</b> L <b>${pxs(b.low)}</b> C <b class="${up ? "up" : "down"}">${pxs(b.close)}</b>`; };
    C0.legend = lg; lg(C0.last); C0.chart.subscribeCrosshairMove((p) => { const b = p && p.time != null ? p.seriesData.get(C0.cs) : null; lg(b || C0.last); }); } catch {} }
  const key = o && o.key || "", isF = key.startsWith("sop:") || key.startsWith("tr:");
  const old = document.getElementById("pabox"); if (old && !isF) old.remove();
  if (!isF || !CHL || !CFG[o.tf]) return;
  const sym = key.split(":")[1], tf = o.tf, chart = CHL.chart, cs = CHL.cs, n = full.c.length;
  let box = document.getElementById("pabox");
  if (!box) { box = document.createElement("div"); box.id = "pabox"; const leg = wrap.nextElementSibling; (leg && leg.classList.contains("legend") ? leg : wrap).after(box); }
  box.innerHTML = '<div class="card small mute" style="margin-top:8px">Menganalisa price action…</div>';
  const token = (PA.tok = (PA.tok || 0) + 1);
  (async () => {
    let Fh = null; const h = HTF[tf]; if (h) { try { Fh = await getBars(sym, h); } catch {} }
    if (token !== PA.tok || !CHL || CHL.chart !== chart) return;
    const r = (D.sop?.rows || []).find((x) => x.symbol === sym), fut = r ? { funding: r.funding, oi: r.oi_c24, chg: r.chg24 } : null;
    let R = null; try { R = analyze(full, tf, Fh ? { ...Fh, c: Fh.c.slice(0, -1), o: Fh.o.slice(0, -1), h: Fh.h.slice(0, -1), l: Fh.l.slice(0, -1), t: Fh.t.slice(0, -1), v: (Fh.v || []).slice(0, -1) } : null, fut); } catch (e) { console.log("pa", e); }
    if (token !== PA.tok) return;
    PA.res = R; box.innerHTML = panel(R, sym);
    if (R) overlay(chart, cs, R, n - 1, !!o.plan);
    const tg = document.getElementById("pa_tg"); if (tg) tg.onclick = () => { PA.on = !PA.on; LS.set("si_pa", PA.on ? "1" : "0"); tg.textContent = PA.on ? "Sembunyikan zona" : "Tampilkan zona"; };
  })();
};
Object.assign(window, { PA, paAnalyze: analyze });
})();
