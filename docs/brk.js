/* Smart Invest — analisa breakout & retest H4 sebagai penyaring metode ① Screening SOP dan ② Technical Research (data dari cloud/brk.py).
   Menambah baris "Breakout H4" di daftar, bagian penjelasan + garis miring di detail & grafik, dan tingkat keberhasilan sebelum/sesudah.
   Dimuat setelah live.js (disisipkan cloud/pwa.py saat terbit). */
(() => {
const dec = (v) => { const a = Math.abs(v); return a >= 10000 ? 1 : a >= 1 ? 2 : a > 0 ? Math.min(12, Math.max(4, 3 - Math.floor(Math.log10(a)))) : 0; };
const f = (v) => v == null || isNaN(v) ? "–" : Number(v).toLocaleString("id-ID", { minimumFractionDigits: dec(v), maximumFractionDigits: dec(v) });
const p1 = (v) => nf(v, 1) + "%";
if (FM !== "tr" && FM !== "sop") { FM = "sop"; LS.set("si_fm", FM); }
const row = (sym) => (D?.sop?.rows || []).find((r) => r.symbol === sym);
const V = { DUKUNG: ["up", "✓ mendukung"], LAWAN: ["down", "✗ berlawanan, sinyal ditahan"] };
const lab = (v) => V[v.v] || (v.pass ? ["mute", "– tidak ada yang melawan"] : ["warn", "– belum ada, LONG ditahan"]);
const judge = (r, fm) => fm === "tr" ? r?.tr5?.bk : r?.bk;
const setup = (r, v) => v && v.use && r.brk ? r.brk[v.use] : null;

function bukti() { // sebelum vs sesudah disaring breakout
  const B = D.sop?.brk, R = B?.record; if (!R || !R.filter) return "";
  const i = FM === "tr" ? 1 : 0, [nama, a, b] = R.filter.rows[i], z0 = { n: 0, w1: 0, open: 0 }, s = B.stats?.[i + 1] || z0, h = B.stats?.[`${i + 1}h`] || z0, sm = { n: s.n + h.n, w1: s.w1 + h.w1, open: s.open + h.open };
  const sejak = new Date((B.since || Date.now() / 1000) * 1000).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Jakarta" });
  const c = (w) => `<b class="mono ${w > R.breakeven ? "up" : "down"}">${p1(w)}</b>`;
  const ny = (q) => q.n ? `<b class="mono">${nf(100 * q.w1 / q.n, 0)}%</b><br><span class="tiny mute">${q.w1} dari ${q.n}${q.open ? `, ${q.open} berjalan` : ""}</span>` : `<span class="tiny mute">${q.open ? q.open + " berjalan" : "belum ada"}</span>`;
  return `<div class="card" style="margin-top:12px"><h2>Tingkat keberhasilan sinyal siap entry</h2>
  <table class="small" style="width:100%;border-collapse:collapse"><tr class="mute tiny"><td></td><td style="text-align:right">Tanpa breakout</td><td style="text-align:right">Dengan breakout</td></tr>
  ${R.filter.cols.map((n, k) => a[k] == null ? "" : `<tr style="border-top:1px solid var(--line)"><td style="padding:7px 0">${esc(n)}</td><td style="text-align:right">${c(a[k])}</td><td style="text-align:right">${c(b[k])}</td></tr>`).join("")}
  <tr style="border-top:1px solid var(--line)"><td style="padding:7px 0"><b>Nyata</b><br><span class="tiny mute">sejak ${sejak}</span></td><td style="text-align:right">${ny(sm)}</td><td style="text-align:right">${ny(s)}</td></tr></table>
  <p class="tiny mute" style="margin:8px 0 0">% sinyal yang kena TP1 (1:1) sebelum SL. Impas setelah biaya ±${p1(R.breakeven)}. ${esc(R.filter.note)}</p></div>`;
}
/* rencana yang ditahan breakout: label "Di zona entry" diganti supaya tidak dikira boleh masuk */
let hS = null, hM = null;
const ditahan = (p) => { if (hS !== D?.sop) { hS = D?.sop; hM = new Map(); (hS?.rows || []).forEach((r) => { if (r.bk && !r.bk.pass && r.plan) hM.set(`${r.side !== "bearish"}|${r.plan.sl}`, r.bk); const t = r.tr5; if (t?.bk && !t.bk.pass && t.plan) hM.set(`${t.bias !== "SHORT"}|${t.plan.sl}`, t.bk); }); }
  return hM.get(`${!!p.L}|${p.sl}`); };
const _ps = planState;
planState = function (p, x) { const s = _ps(p, x), v = s && !/^[❌🚀]/u.test(s.s) && ditahan(p); return v ? { c: "#f59e0b", s: "⛔ Ditahan breakout H4", t: `⛔ Jangan masuk dulu. ${v.text}` } : s; };
const _sp = sopPage;
sopPage = function () { return _sp.apply(this, arguments) + (D.sop ? bukti() : ""); };
const _rd = render;
render = function () { const x = _rd.apply(this, arguments);
  if (D && TAB === "sop") document.querySelectorAll("#main .item[data-sop],#main .item[data-tr]").forEach((el) => {
    const v = judge(row(el.dataset.sop || el.dataset.tr), el.dataset.tr ? "tr" : "sop"); if (!v || el.querySelector(".bkl")) return;
    const [c, t] = lab(v), d = document.createElement("div"); d.className = "tiny bkl"; d.style.marginTop = "3px"; d.innerHTML = `Breakout H4: <b class="${c}">${t}</b>`;
    const box = el.firstElementChild, chip = box.querySelector("[data-chip]"); chip ? box.insertBefore(d, chip) : box.appendChild(d); });
  return x; };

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
  const h = bagian(sym, fm); if (!h) return; const d = document.createElement("div"); d.id = "bkbox"; d.innerHTML = h; l.after(d);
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
if (D && TAB === "sop") render();
})();
