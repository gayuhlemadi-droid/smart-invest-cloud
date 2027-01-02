/* Smart Invest — analisa tambahan (bukan penentu) untuk metode ① Screening SOP dan ② Technical Research: breakout & retest H4 (cloud/brk.py) + indikator 15m–Daily (cloud/mtf.py).
   Menambah baris "Breakout H4" dan "Indikator 15m–1J" di daftar, tabel indikator per timeframe, bagian penjelasan + garis miring di detail & grafik, dan tingkat keberhasilan sebelum/sesudah.
   Dimuat setelah live.js (disisipkan cloud/pwa.py saat terbit). */
(() => {
const dec = (v) => { const a = Math.abs(v); return a >= 10000 ? 1 : a >= 1 ? 2 : a > 0 ? Math.min(12, Math.max(4, 3 - Math.floor(Math.log10(a)))) : 0; };
const f = (v) => v == null || isNaN(v) ? "–" : Number(v).toLocaleString("id-ID", { minimumFractionDigits: dec(v), maximumFractionDigits: dec(v) });
const p1 = (v) => nf(v, 1) + "%";
if (FM !== "tr" && FM !== "sop") { FM = "sop"; LS.set("si_fm", FM); }
const row = (sym) => (D?.sop?.rows || []).find((r) => r.symbol === sym);
const V = { DUKUNG: ["up", "✓ mendukung"], LAWAN: ["down", "✗ berlawanan"] };
const lab = (v) => V[v.v] || (v.pass ? ["mute", "– netral"] : ["mute", "– belum ada"]);
const judge = (r, fm) => fm === "tr" ? r?.tr5?.bk : r?.bk;
const SUP = { KUAT: "up", SEDANG: "warn", LEMAH: "down" };
const judgeM = (r, fm) => fm === "tr" ? r?.tr5?.mt : r?.mt;
const sideOf = (r, fm) => fm === "tr" ? r?.tr5?.bias : r?.side === "bearish" ? "SHORT" : "LONG";
const labM = (m) => m.pass ? ["up", `✓ ${m.yes}/${m.of} searah`] : m.opp1h != null ? ["down", "✗ breakout 1J berlawanan"] : ["warn", `✗ baru ${m.yes}/${m.of} searah`];
const setup = (r, v) => v && v.use && r.brk ? r.brk[v.use] : null;

function bukti() { // sebelum vs sesudah disaring breakout
  const B = D.sop?.brk, R = B?.record; if (!R || !R.filter) return "";
  const i = FM === "tr" ? 1 : 0, W = R.filter.rows[i].slice(1), z0 = { n: 0, w1: 0, open: 0 }, g = (k) => B.stats?.[`${i + 1}${k}`] || z0, sum = (...k) => k.map(g).reduce((x, y) => ({ n: x.n + y.n, w1: x.w1 + y.w1, open: x.open + y.open }), z0), N = [sum("k", "s", "l"), sum("k"), sum("s"), sum("l")];
  const sejak = new Date((B.since || Date.now() / 1000) * 1000).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Jakarta" });
  const c = (w) => `<b class="mono ${w > R.breakeven ? "up" : "down"}">${p1(w)}</b>`;
  const ny = (q) => q.n ? `<b class="mono">${nf(100 * q.w1 / q.n, 0)}%</b><br><span class="tiny mute">${q.w1} dari ${q.n}${q.open ? `, ${q.open} berjalan` : ""}</span>` : `<span class="tiny mute">${q.open ? q.open + " berjalan" : "belum ada"}</span>`;
  return `<div class="card" style="margin-top:12px"><h2>Keberhasilan sinyal siap entry menurut pendukung</h2>
  <table class="small" style="width:100%;border-collapse:collapse"><tr class="mute tiny" style="vertical-align:bottom"><td></td>${R.filter.heads.map((h) => `<td style="text-align:right;padding-left:6px">${esc(h)}</td>`).join("")}</tr>
  ${R.filter.cols.map((n, k) => W[0][k] == null ? "" : `<tr style="border-top:1px solid var(--line)"><td style="padding:7px 0">${esc(n)}</td>${W.map((w) => `<td style="text-align:right">${c(w[k])}</td>`).join("")}</tr>`).join("")}
  <tr style="border-top:1px solid var(--line)"><td style="padding:7px 0"><b>Nyata</b><br><span class="tiny mute">sejak ${sejak}</span></td>${N.map((q) => `<td style="text-align:right">${ny(q)}</td>`).join("")}</tr></table>
  <p class="tiny mute" style="margin:8px 0 0">% sinyal yang kena TP1 (1:1) sebelum SL. Impas setelah biaya ±${p1(R.breakeven)}. ${esc(R.filter.note)}</p></div>`;
}
const _sp = sopPage;
sopPage = function () { return _sp.apply(this, arguments) + (D.sop ? bukti() : ""); };
const _rd = render;
render = function () { const x = _rd.apply(this, arguments);
  if (D && TAB === "sop") document.querySelectorAll("#main .item[data-sop],#main .item[data-tr]").forEach((el) => {
    const r = row(el.dataset.sop || el.dataset.tr), fm = el.dataset.tr ? "tr" : "sop", v = judge(r, fm), m = judgeM(r, fm); if ((!v && !m) || el.querySelector(".bkl")) return;
    const d = document.createElement("div"); d.className = "tiny bkl"; d.style.marginTop = "3px";
    const u = (fm === "tr" ? r.tr5 : r).sup; d.innerHTML = [u && ["Analisa pendukung", [SUP[u.level], u.level]]].filter(Boolean).map(([n, [c, t]]) => `${n}: <b class="${c}">${t}</b>`).join("<br>");
    const box = el.firstElementChild, chip = box.querySelector("[data-chip]"); chip ? box.insertBefore(d, chip) : box.appendChild(d); });
  return x; };

/* ---- detail: tabel indikator 15m–Daily ---- */
const IND = [["bk", "Breakout garis"], ["rsi", "RSI 14"], ["dmi", "DMI / ADX"], ["e50", "Harga vs EMA 50"], ["obv", "Volume (OBV)"], ["ema", "EMA 13/21"], ["st", "Supertrend"], ["macd", "MACD"], ["ext", "Jarak dari SMA 20"]];
const PENENTU = { "1h": ["bk", "rsi", "dmi"], "15m": ["e50", "obv"] };
function tabelInd(sym, fm) {
  const r = row(sym), X = r?.mtf, m = judgeM(r, fm), side = sideOf(r, fm); if (!X || !m) return ""; const sg = side === "SHORT" ? -1 : 1, opp = side === "SHORT" ? "LONG" : "SHORT", [c, t] = labM(m);
  const sel = (tf, k) => { const q = X[tf]; if (!q) return ["mute", "–"];
    if (k === "bk") { const b = q.bk; return !b ? ["mute", "–"] : b[opp] != null ? ["down", "✗ lawan"] : b[side] != null ? ["up", "✓ searah"] : ["mute", "tidak ada"]; }
    if (k === "ext") { const e = q.ext; return e == null ? ["mute", "–"] : [e * sg >= 1 ? "warn" : "mute", `${nf(e, 1)}×`]; }
    const ok = q[k] === sg, ket = k === "rsi" ? " " + nf(q.rsi_v, 0) : k === "dmi" && q.adx != null ? " " + nf(q.adx, 0) : ""; return [ok ? "up" : "down", (ok ? "✓" : "✗") + ket]; };
  const hit = ["15m", "1h", "4h", "1d"].map((tf) => X[tf] ? ["rsi", "dmi", "e50", "obv", "ema", "st", "macd"].filter((k) => X[tf][k] === sg).length : null);
  return `<h2 style="margin-top:14px">Indikator 15m – Daily <span class="tiny ${c}" style="text-transform:none;letter-spacing:0">${t}</span></h2><p class="small" style="margin:6px 0">${esc(m.text)}</p>
  <table class="tiny" style="width:100%;border-collapse:collapse;text-align:center"><tr class="mute"><td style="text-align:left;padding:5px 0">Mendukung ${side}?</td><td>15m</td><td>1J</td><td>4J</td><td>Daily</td></tr>
  ${IND.map(([k, n]) => `<tr style="border-top:1px solid var(--line)"><td style="text-align:left;padding:6px 0">${n}</td>${["15m", "1h", "4h", "1d"].map((tf) => { const [q, x] = sel(tf, k); return `<td class="${q}" style="${PENENTU[tf]?.includes(k) ? "background:rgba(56,189,248,.13);font-weight:700" : ""}">${x}</td>`; }).join("")}</tr>`).join("")}
  <tr style="border-top:1px solid var(--line)"><td style="text-align:left;padding:6px 0"><b>Searah</b></td>${hit.map((h) => `<td><b>${h == null ? "–" : h + "/7"}</b></td>`).join("")}</tr></table>
  <p class="tiny mute" style="margin:6px 0 0">Semua ini keterangan tambahan; keputusan tetap dari aturan ${fm === "tr" ? "② Technical Research" : "① SOP"}. Kotak biru dipakai untuk menilai pendukung KUAT/SEDANG/LEMAH. RSI dan ADX ditulis angkanya; jarak SMA 20 dalam ATR.</p>`;
}
/* ---- detail: bagian "Breakout & retest H4" di lembar ① dan ② ---- */
function bagian(sym, fm) {
  const r = row(sym), v = judge(r, fm); if (!v) return ""; const b = setup(r, v), P = b?.plan, up = b?.side === "LONG", [c, t] = lab(v), sah = b?.ok && P;
  let isi = `<p class="small" style="margin:6px 0">${esc(v.text)}</p>`;
  if (b && b.status === "SYARAT KURANG") isi += `<p class="small mute" style="margin:6px 0">Garis miring ${up ? "turun" : "naik"} memang sudah ditembus, tetapi tidak dihitung sah. Yang kurang: ${esc(b.checks.filter((q) => !q.ok).map((q) => /^BTC/.test(q.title) ? q.title : q.title[0].toLowerCase() + q.title.slice(1)).join("; "))}.</p>`;
  if (sah) isi += `<div class="kv">${b.area ? `<div>Area yang harus bertahan<b class="mono">${f(b.area.lo)}–${f(b.area.hi)}</b><span class="tiny mute">${b.area.n}× disentuh</span></div>` : ""}
    <div>Batal (invalidation)<b class="mono down">${f(P.sl)}</b></div><div>Arah breakout<b class="${up ? "up" : "down"}">${b.side}</b><span class="tiny mute">garis ${nf(b.line.days, 0)} hari, ${b.line.touch}× sentuh</span></div>
    <div>Target bertahap<b class="mono" style="font-size:.86em">${P.tps.map((q) => f(q.v)).join(" → ")}</b></div></div>`;
  return `<h2 style="margin-top:14px">Breakout & retest H4 <span class="tiny ${c}" style="text-transform:none;letter-spacing:0">${t}</span></h2>${isi}`;
}
const pasang = (fm) => (sym) => { const l = document.querySelector("#sheetbody .legend"); if (!l || document.getElementById("bkbox")) return;
  const h = bagian(sym, fm) + tabelInd(sym, fm); if (!h) return; const d = document.createElement("div"); d.id = "bkbox"; const u = (fm === "tr" ? row(sym).tr5 : row(sym)).sup; d.innerHTML = (u ? `<h2 style="margin-top:14px">Analisa tambahan <span class="tiny ${SUP[u.level]}" style="text-transform:none;letter-spacing:0">${u.level}</span></h2><p class="small" style="margin:6px 0">${esc(u.text)}</p>` : "") + h; const cl = document.getElementById("close"); cl && document.getElementById("sheetbody").contains(cl) ? cl.before(d) : l.after(d);
  const b = setup(row(sym), judge(row(sym), fm)); if (b?.line) l.insertAdjacentHTML("beforeend", `<span><i style="background:#f87171"></i>garis miring H4</span>`); };
const _os = openSop, _ot = openTr, sisipS = pasang("sop"), sisipT = pasang("tr");
openSop = function (sym) { const x = _os.apply(this, arguments); sisipS(sym); return x; };
openTr = function (sym) { const x = _ot.apply(this, arguments); sisipT(sym); return x; };

/* ---- garis miring di grafik ---- */
const TFS = { "15m": 900, "30m": 1800, "45m": 2700, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800 };
const _tv = tvChart;
tvChart = function (w, full, o) {
  _tv.apply(this, arguments); const m = /^(sop|tr):(.+)$/.exec(o?.key || ""), c = CHL, LW = window.LightweightCharts; if (!m || !c || !LW || c.key !== o.key) return;
  const r = row(m[2]), b = setup(r || {}, judge(r, m[1])); if (!b?.line || !c.full?.t?.length) return;
  try { const L = b.line, st = TFS[o.tf] || 14400, y = (t) => L.y0 + L.slope * (t - L.t0) / 14400, end = b.t_break ? b.t_break + 6 * 14400 : Infinity;
    const pts = c.full.t.filter((t) => t + st > L.t0 && t <= end).map((t) => ({ time: t + WIB_S, value: y(Math.max(t, L.t0)) })); if (pts.length < 2) return;
    const s = c.chart.addSeries(LW.LineSeries, { color: "#f87171", lineWidth: 2, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false, autoscaleInfoProvider: () => null }); s.setData(pts);
  } catch (e) { console.log("brk", e); } };
/* ---- TP di grafik detail aset: sama dengan cloud/fib.py → TP1 1:1, TP2 1:2, lalu dua target struktur berikutnya (≥ 0,5R) ---- */
const _fj = fibJS;
fibJS = function (full, long = true) {
  const p = _fj(full, long); if (!p?.fib) return p; const sg = long ? 1 : -1, { start: a, end: b } = p.fib, ext = (x) => a + (b - a) * x; let prev = p.e + sg * 2 * p.R;
  const t = [[p.e + sg * p.R, "1:1"], [prev, "2R"]]; for (const [v, f] of [[b, "Swing " + (long ? "high" : "low")], [ext(1.272), "Fib 1,272"], [ext(1.618), "Fib 1,618"], [ext(2), "Fib 2,0"]]) if (t.length < 4 && sg * (v - prev) > .5 * p.R) { t.push([v, f]); prev = v; }
  p.tps = t.map(([v, f], i) => ({ n: "TP" + (i + 1), v, f, rr: Math.abs(v - p.e) / p.R, star: false })); return p;
};
if (D && TAB === "sop") render();
})();
