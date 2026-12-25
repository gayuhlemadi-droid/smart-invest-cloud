/* Smart Invest — Futures metode ke-3: Breakout & Retest 4 jam (data dari cloud/brk.py).
   Menyisipkan tombol ③, daftar setup, lembar detail bergaya setup mentor (area bertahan, target bertahap, invalidation, risiko 1%),
   garis miring di grafik, dan rekam jejak ketiga metode. Dimuat setelah live.js (disisipkan cloud/pwa.py saat terbit). */
(() => {
const dec = (v) => { const a = Math.abs(v); return a >= 10000 ? 1 : a >= 1 ? 2 : a > 0 ? Math.min(12, Math.max(4, 3 - Math.floor(Math.log10(a)))) : 0; };
const f = (v) => v == null || isNaN(v) ? "–" : Number(v).toLocaleString("id-ID", { minimumFractionDigits: dec(v), maximumFractionDigits: dec(v) });
const p1 = (v) => nf(v, 1) + "%";
const ST = { "SIAP ENTRY": ["b-BELI", "🎯 SIAP ENTRY"], "TUNGGU RETEST": ["b-WASPADA", "↩️ TUNGGU RETEST"], "TUNGGU BREAKOUT": ["b-PANTAU", "⏳ TUNGGU BREAKOUT"], "SUDAH JALAN": ["b-PANTAU", "🚀 SUDAH JALAN"], "SYARAT KURANG": ["b-HINDARI", "SYARAT KURANG"] };
const ORD = Object.keys(ST), F3 = { s: "" };
const stB = (b) => `<span class="badge ${ST[b.status][0]}">${ST[b.status][1]}</span>`;
const garis = (b) => b.side === "LONG" ? "garis turun (descending resistance)" : "garis naik (ascending support)";
const kurang = (b) => b.checks.filter((c) => !c.ok).map((c) => c.title);
const kecil = (b) => kurang(b).map((t) => /^BTC/.test(t) ? t : t[0].toLowerCase() + t.slice(1)).join("; ");
const all3 = () => (D.sop?.rows || []).filter((r) => r.brk).map((r) => ({ ...r.brk, vol: r.vol24, chg: r.chg24 }));
const WR = { sop: 1, tr: 2, bk: 3 };
const rec = () => D.sop?.brk?.record;

function teks(b) { // kalimat ringkas seperti setup mentor
  const up = b.side === "LONG", P = b.plan;
  if (b.status === "TUNGGU BREAKOUT") return `${b.symbol} masih tertahan ${garis(b)} berumur ${nf(b.line.days, 0)} hari, jaraknya tinggal ${nf(Math.abs(b.dist_pct), 1)}%. Setup baru aktif bila candle 4 jam <b>tutup ${up ? "di atas" : "di bawah"} ${f(b.trigger)}</b>.${b.ok ? "" : ` Kalau tembus sekarang, syarat yang belum terpenuhi: ${kecil(b)}.`}`;
  const a = b.area || { lo: P.zone_lo, hi: P.zone_hi };
  const inti = `${b.symbol} menembus ${garis(b)} berumur ${nf(b.line.days, 0)} hari pada H4. Selama area <b>${f(a.lo)}–${f(a.hi)}</b> bertahan sebagai ${up ? "support" : "resistance"}, ada peluang lanjut ${up ? "naik" : "turun"} bertahap menuju ${P.tps.map((t) => f(t.v)).join(" → ")}.`;
  if (b.status === "SYARAT KURANG") return `${b.symbol} menembus ${garis(b)} pada H4, tetapi <b>belum layak diikuti</b>. Syarat yang belum terpenuhi: ${kecil(b)}. Di uji historis, breakout yang tidak lolos syarat hasilnya setara lempar koin (±50%).`;
  if (b.status === "TUNGGU RETEST") return inti + ` Harga sudah menjauh dari zona entry, jadi <b>jangan dikejar</b>; tunggu kembali ke ${f(P.zone_lo)}–${f(P.zone_hi)}.`;
  if (b.status === "SUDAH JALAN") return inti + (b.hit ? ` Target ${P.tps[b.hit - 1].n} sudah tercapai, jadi terlambat untuk masuk baru.` : " Waktu entry (3 hari setelah breakout) sudah lewat.");
  return inti + (b.retest ? " Harga sedang menguji ulang area ini (retest)." : "");
}
function bukti() {
  const R = rec(), B = D.sop?.brk; if (!R) return "";
  const s = B.stats || {}, nyata = [1, 2, 3].map((m) => s[m] || { n: 0, w1: 0, open: 0 }), tot = nyata.reduce((a, x) => a + x.n, 0);
  const sejak = B.since ? new Date(B.since * 1000).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Jakarta" }) : null;
  return `<div class="card" style="margin-top:12px"><h2>Tingkat keberhasilan</h2>
  <table class="small" style="width:100%;border-collapse:collapse"><tr class="mute tiny"><td>Metode</td><td style="text-align:right">Uji historis</td><td style="text-align:right">Nyata</td></tr>
  ${R.compare.rows.map(([n, k, w, w26], i) => `<tr style="border-top:1px solid var(--line)"><td style="padding:7px 0"><b>${n}</b><br><span class="tiny mute">${nf(k, 0)} sinyal</span></td><td style="text-align:right"><b class="mono ${w > R.breakeven ? "up" : "down"}">${p1(w)}</b><br><span class="tiny mute">2026: ${p1(w26)}</span></td>
    <td style="text-align:right" class="mono">${nyata[i].n ? `${nf(100 * nyata[i].w1 / nyata[i].n, 0)}%<br><span class="tiny mute">${nyata[i].w1} dari ${nyata[i].n}</span>` : `<span class="mute">–</span>`}${nyata[i].open ? `<br><span class="tiny mute">${nyata[i].open} berjalan</span>` : ""}</td></tr>`).join("")}</table>
  <p class="tiny mute" style="margin:8px 0 0">Angka = berapa % sinyal yang mencapai TP1 (1:1) sebelum kena SL. Impas setelah biaya ±${p1(R.breakeven)}. Uji: ${esc(R.compare.period)}. Khusus 2026 selisih ③ dan ① tipis, jadi kolom "Nyata" yang akan membuktikan. Kolom "Nyata" dicatat otomatis ${sejak ? "sejak " + sejak : "mulai sekarang"}${tot < 30 ? " dan baru bermakna setelah puluhan sinyal" : ""}.</p>
  <details class="tiny" style="margin-top:6px"><summary>Rincian uji metode ③</summary><ul class="clean">
  <li>${esc(R.major.label)}, batas 20 hari: ${nf(R.major.n, 0)} sinyal · TP1 ${p1(R.major.wr1)} · TP2 ${p1(R.major.wr2)} · TP3 ${p1(R.major.wr3)}</li>
  <li>LONG ${p1(R.major.LONG.wr1)} (${R.major.LONG.n}) · SHORT ${p1(R.major.SHORT.wr1)} (${nf(R.major.SHORT.n, 0)})</li>
  <li>Per tahun: ${R.major.years.map(([y, n, w]) => `${y} ${p1(w)}`).join(" · ")} — <b class="warn">menurun di 2026</b></li>
  <li>${esc(R.check.label)}, tidak dipakai saat menyusun aturan: TP1 ${p1(R.check.wr1)}; khusus 2026 hanya ${p1(R.check.years[0][2])}. Jadi metode ini untuk koin besar saja.</li>
  <li>Tanpa lima syarat, breakout garis miring hanya ${p1(R.nofilter)}.</li>
  <li>Rentang wajar (keyakinan 95%): ${R.ci[0]}–${R.ci[1]}%. Biaya 0,14% sudah dihitung; funding dan slippage besar belum.</li></ul></details></div>`;
}
function page() {
  const S = D.sop, B = S?.brk; if (!B) return `<div class="card empty">Metode Breakout & Retest belum tersedia — tunggu pembaruan berikutnya (±3 menit).</div>`;
  const L = all3(), cnt = (s) => L.filter((b) => b.status === s).length, bt = B.btc;
  let rows = F3.s ? L.filter((b) => b.status === F3.s || b.side === F3.s) : L.filter((b) => b.status !== "SYARAT KURANG");
  rows.sort((a, b) => ORD.indexOf(a.status) - ORD.indexOf(b.status) || (b.ok ? 1 : 0) - (a.ok ? 1 : 0) || Math.abs(a.dist_pct ?? 0) - Math.abs(b.dist_pct ?? 0));
  const head = `<div class="card"><h2>Breakout & Retest · 4 jam</h2>
    <div class="small">${S.rows.length} koin futures volume terbesar · ${wib(S.generated_at)}</div>
    <p class="small" style="margin:8px 0 0">Mencari garis miring yang menahan harga lama lalu ditembus dari dasar (LONG) atau dari puncak (SHORT). Rencananya berisi area yang harus bertahan, target bertahap, dan invalidation.</p>
    ${bt ? `<p class="small" style="margin:8px 0 0">BTC ${bt.d50 > 0 ? '<b class="up">di atas</b>' : '<b class="down">di bawah</b>'} EMA 50 harian (${bt.d50 > 0 ? "+" : ""}${nf(bt.d50 * 100, 1)}%) → ${bt.d50 > 0 ? "setup LONG boleh aktif." : "setup LONG ditahan dulu, hanya SHORT yang bisa aktif."}</p>` : ""}</div>
  <div class="toolbar" style="margin-top:12px">${[["", `Utama ${L.length - cnt("SYARAT KURANG")}`], ["SIAP ENTRY", `🎯 Siap entry ${cnt("SIAP ENTRY")}`], ["TUNGGU RETEST", `↩️ Tunggu retest ${cnt("TUNGGU RETEST")}`], ["TUNGGU BREAKOUT", `⏳ Tunggu breakout ${cnt("TUNGGU BREAKOUT")}`], ["SUDAH JALAN", `🚀 Sudah jalan ${cnt("SUDAH JALAN")}`], ["LONG", "LONG"], ["SHORT", "SHORT"], ["SYARAT KURANG", `Syarat kurang ${cnt("SYARAT KURANG")}`]].map(([k, n]) => `<button class="chip ${F3.s === k ? "on" : ""}" data-bkf="${k}">${n}</button>`).join("")}</div>`;
  const list = rows.map((b) => { const P = b.plan, bad = kurang(b);
    return `<div class="item" data-bk="${esc(b.symbol)}"><div><span class="sym">${esc(b.symbol)}</span> ${biasB(b.side)}
    <div class="small"><span class="mono" data-lp="${esc(b.symbol)}">${f(b.price)}</span> · ${pct(b.chg)} · garis ${nf(b.line.days, 0)} hari, ${b.line.touch}× sentuh</div>
    ${P ? `<div class="tiny" style="margin-top:3px">Zona <span class="mono">${f(P.zone_lo)}–${f(P.zone_hi)}</span> · SL <span class="mono down">${f(P.sl)}</span> · TP1 <span class="mono up">${f(P.tp1)}</span></div>`
      : `<div class="tiny" style="margin-top:3px">Tembus bila candle 4J tutup ${b.side === "LONG" ? "di atas" : "di bawah"} <b class="mono">${f(b.trigger)}</b> (jarak ${nf(Math.abs(b.dist_pct), 1)}%)</div>`}
    ${bad.length ? `<div class="tiny mute" style="margin-top:3px">Belum terpenuhi: ${esc(kecil(b))}</div>` : ""}
    ${P && b.ok ? planChip(planFrom(b.side, P), b.price) : ""}</div>
    <div style="text-align:right">${stB(b)}${P && b.ok ? `<div class="tiny mono" style="margin-top:6px">R:R 1:2–1:${nf(P.tps[P.tps.length - 1].rr, 1)}</div>` : ""}</div></div>`; }).join("");
  const sr = L.filter((b) => b.status === "SIAP ENTRY"), sama = Math.max(...["LONG", "SHORT"].map((d) => sr.filter((b) => b.side === d).length));
  const awas = sama >= 3 ? `<p class="small warn" style="margin:10px 0">⚠️ ${sama} sinyal searah aktif bersamaan. Itu pada dasarnya satu taruhan pada arah pasar, jadi bagi risiko 1% di antaranya, jangan 1% per koin.</p>` : "";
  return head + awas + `<div class="list">${list || `<div class="empty">Tidak ada setup di kategori ini sekarang. Di data historis, rata-rata hanya sekitar 1–2 sinyal per hari dari semua koin.</div>`}</div>` + bukti() +
    `<p class="tiny mute" style="margin-top:12px">Garis dan area dideteksi otomatis, jadi selalu cek grafik. Bukan perintah transaksi.</p>`;
}
/* ---- tombol ③ + catatan keberhasilan di metode ① dan ② ---- */
const sw = () => `<div class="seg" style="margin-bottom:12px;width:100%;display:flex">${[["sop", "① SOP"], ["tr", "② Technical"], ["bk", "③ Breakout"]].map(([k, n]) => `<button data-fm="${k}" class="${FM === k ? "on" : ""}" style="flex:1;padding:7px 4px">${n}</button>`).join("")}</div>`;
const note = () => { const R = rec(), r = R && R.compare.rows[WR[FM] - 1]; return r ? `<p class="tiny mute" style="margin:-4px 0 10px">Uji historis metode ini: TP1 kena lebih dulu <b class="${r[2] > R.breakeven ? "up" : "down"}">${p1(r[2])}</b> (impas ±${p1(R.breakeven)}). Khusus 2026: ${p1(r[3])}. Bandingkan ketiga metode di tab ③.</p>` : ""; };
sopPage = function () { return sw() + (FM === "bk" ? page() : note() + (FM === "tr" ? trPage() : sopPage1())); };
const _rd = render;
render = function () { const x = _rd.apply(this, arguments);
  document.querySelectorAll("[data-bk]").forEach((el) => (el.onclick = () => openBrk(el.dataset.bk)));
  document.querySelectorAll("[data-bkf]").forEach((b) => (b.onclick = () => { F3.s = b.dataset.bkf; render(); })); return x; };
/* ---- detail ---- */
let TF3 = "4h";
async function openBrk(sym) {
  const r = (D.sop?.rows || []).find((x) => x.symbol === sym), b = r?.brk; if (!b) return; const P = b.plan, R = rec(), W = R?.major[b.side], up = b.side === "LONG";
  const wr = [W?.wr1, W?.wr2, W?.wr3];
  $("#sheetbody").innerHTML = `<div class="row"><div><div class="big">H4 | ${esc(sym)} | ${b.side}</div><div class="small mute">Breakout & Retest · perpetual</div></div><div style="text-align:right">${stB(b)}</div></div>
  <div class="row" style="margin-top:10px"><span class="mono" style="font-size:22px;font-weight:800" data-lp="${esc(sym)}">${f(b.price)}</span><span class="small">${pct(r.chg24)} 24j · vol ${usd(r.vol24)}</span></div>
  <div class="explain"><p>${teks(b)}</p>${P && b.ok ? `<p>Invalidation: <b class="mono down">${f(P.sl)}</b> · risiko per trade: <b>1%</b></p>` : ""}<p class="tiny" id="bk_live"></p></div>
  <div class="row" style="flex-wrap:wrap"><div class="seg" id="bkr">${[["1h", "1J"], ["4h", "4J"], ["1d", "1H"]].map(([k, n]) => `<button data-sc="${k}" class="${TF3 === k ? "on" : ""}">${n}</button>`).join("")}</div></div>
  <div id="bkchart" style="margin-top:8px"><div class="empty small">Memuat grafik…</div></div>
  <div class="legend tiny mute"><span><i style="background:#f87171"></i>${up ? "resistance miring" : "support miring"}</span>${P ? '<span><i style="background:#f97316"></i>zona entry</span><span><i style="background:#f04444"></i>SL</span><span><i style="background:#2dd4bf"></i>TP</span>' : ""}</div>
  ${P ? `<h2 style="margin-top:14px">Rencana</h2><div class="kv"><div>Zona entry<b class="mono">${f(P.zone_lo)}–${f(P.zone_hi)}</b></div><div>Invalidation / SL<b class="mono down">${f(P.sl)} <span class="tiny">(${nf(P.sl_pct, 1)}%)</span></b></div>
    ${b.area ? `<div>Area yang harus bertahan<b class="mono">${f(b.area.lo)}–${f(b.area.hi)}</b><span class="tiny mute">${b.area.n}× disentuh</span></div>` : ""}
    ${P.tps.map((t, i) => `<div>${t.n} <span class="tiny mute">1:${nf(t.rr, t.rr % 1 ? 1 : 0)}</span><b class="mono up">${f(t.v)}</b><span class="tiny mute">${wr[i] && b.ok ? `tercapai ${p1(wr[i])} (uji)` : i === 3 ? "puncak awal garis".replace("puncak", up ? "puncak" : "dasar") : ""}${t.star ? `${wr[i] && b.ok ? " · " : ""}dekat ${up ? "resistance" : "support"} lama` : ""}</span></div>`).join("")}</div>
    <p class="tiny mute">Cara bertahap: ambil sebagian di TP1 lalu geser SL ke harga entry, sisanya dibiarkan ke TP2–${P.tps[P.tps.length - 1].n}. Makin jauh target, makin kecil peluangnya.</p>
    ${b.ok ? `<div class="card" style="margin-top:6px"><h2>Ukuran posisi</h2><div class="row" style="gap:8px"><label class="f" style="flex:1;margin:0">Modal (USD)<input id="sz_cap" inputmode="decimal" value="${esc(LS.get("si_capusd") || "")}" placeholder="mis. 5000"></label><label class="f" style="width:90px;margin:0">Risiko %<input id="sz_r" inputmode="decimal" value="${esc(LS.get("si_riskp") || "1")}"></label></div><div id="sz_out" class="kv"></div></div>` : ""}` : ""}
  <h2 style="margin-top:14px">Syarat</h2><div>${b.checks.map((c) => `<div class="row small" style="align-items:flex-start;padding:7px 0;border-bottom:1px solid var(--line)"><span style="width:18px">${ck(c.ok)}</span><span style="flex:1"><b>${esc(c.title)}</b><br><span class="mute">${esc(c.detail)}</span></span></div>`).join("")}</div>
  ${bukti()}<button class="btn" id="close" style="margin-top:14px">Tutup</button>`;
  $("#sheet").hidden = false; for (let e = $("#sheetbody"); e && e !== document.body; e = e.parentElement) e.scrollTop = 0; liveApply(false); $("#close").onclick = () => ($("#sheet").hidden = true);
  const size = () => { const o = $("#sz_out"); if (!o) return; const num = (v) => parseFloat(String(v).replace(/\s/g, "").replace(/\.(?=\d{3}(\D|$))/g, "").replace(",", "."));
    const cap = num($("#sz_cap").value), rk = num($("#sz_r").value); LS.set("si_capusd", $("#sz_cap").value); LS.set("si_riskp", $("#sz_r").value);
    if (!(cap > 0 && rk > 0)) { o.innerHTML = '<div class="small mute">Isi modal untuk menghitung.</div>'; return; }
    const risk = cap * rk / 100, qty = risk / Math.abs(P.entry - P.sl), nom = qty * P.entry, lev = nom / cap;
    o.innerHTML = `<div>Rugi bila kena SL<b class="mono down">$${nf(risk, 2)}</b></div><div>Jumlah<b class="mono">${nf(qty, qty >= 100 ? 0 : 4)} ${esc(sym)}</b></div><div>Nominal posisi<b class="mono">$${nf(nom, 2)}</b></div><div>Leverage efektif<b class="mono ${lev > 3 ? "warn" : "up"}">${nf(lev, 2)}×</b></div>${rk > 2 ? '<div class="warn">Risiko di atas 2% per trade.</div>' : ""}`; };
  if ($("#sz_cap")) { $("#sz_cap").oninput = $("#sz_r").oninput = size; size(); }
  const liveNote = () => { const e = $("#bk_live"); if (!e || $("#sheet").hidden) return clearInterval(tm); const x = LV.p[sym]; if (!(x > 0)) return; let t = "";
    if (!P) { const over = up ? x >= b.trigger : x <= b.trigger, d = Math.abs(b.trigger / x - 1) * 100; const nx = new Date((Math.floor(Date.now() / 14400e3) + 1) * 14400e3).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jakarta" });
      t = over ? `<b class="warn">Harga live sudah melewati ${f(b.trigger)}. Tunggu candle 4 jam tutup pukul ${nx} WIB untuk konfirmasi.</b>` : `Jarak live ke titik tembus: <b>${nf(d, 2)}%</b> · candle 4 jam berikutnya tutup pukul ${nx} WIB.`; }
    if (e._t !== t) { e._t = t; e.innerHTML = t; } };
  const tm = setInterval(liveNote, 1000); liveNote();
  const paint = async () => { const w = $("#bkchart"); if (!w) return; const tf = TF3; let cs = null;
    try { cs = await getBars(sym, tf); } catch { cs = (C?.[`crypto:${sym}`] || {})[tf] || (C?.[`sop:${sym}`] || {})[tf]; }
    if (tf !== TF3 || !$("#bkchart")) return; if (!cs) { chartKill(); w.innerHTML = `<div class="empty small">Grafik ${tf} untuk ${esc(sym)} belum tersedia.</div>`; return; }
    const step = { "1h": 3600, "4h": 14400, "1d": 86400 }[tf], n = cs.t.length, need = cs.t.filter((t) => t >= b.line.t0).length + 14;
    tvChart(w, cs, { levels: [], plan: P ? planFrom(b.side, P) : null, showInd: false, intraday: tf !== "1d", focus: Math.max(tf === "1d" ? 90 : 120, Math.min(n, need)), key: "bk:" + sym, tf, live: sym, kline: true });
    const c = CHL, LW = window.LightweightCharts; if (!c || !LW || c.key !== "bk:" + sym) return;
    try { const Lr = b.line, y = (t) => Lr.y0 + Lr.slope * (t - Lr.t0) / 14400, end = b.t_break ? b.t_break + 6 * 14400 : Infinity;
      const T = c.full.t, i0 = Math.max(0, T.findIndex((t) => t + step > Lr.t0)), pts = T.slice(i0).filter((t) => t <= end).map((t) => ({ time: t + WIB_S, value: y(Math.max(t, Lr.t0)) }));
      const s = c.chart.addSeries(LW.LineSeries, { color: "#f87171", lineWidth: 2, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false }); s.setData(pts);
      if (!P) c.cs.createPriceLine({ price: b.trigger, color: "#f59e0b", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "tembus" });
      if (b.area && P) for (const v of [b.area.lo, b.area.hi]) c.cs.createPriceLine({ price: v, color: "rgba(45,212,191,.55)", lineWidth: 1, lineStyle: 1, axisLabelVisible: false, title: "" });
      if (b.t_break && LW.createSeriesMarkers) { const tb = T.filter((t) => t < b.t_break).pop(); if (tb != null) LW.createSeriesMarkers(c.cs, [{ time: tb + WIB_S, position: up ? "belowBar" : "aboveBar", color: "#38bdf8", shape: up ? "arrowUp" : "arrowDown", text: "Breakout" }]); }
    } catch (e) { console.log("brk", e); } };
  document.querySelectorAll("#bkr button").forEach((x) => (x.onclick = () => { TF3 = x.dataset.sc; document.querySelectorAll("#bkr button").forEach((q) => q.classList.toggle("on", q === x)); paint(); }));
  try { await loadCharts(); } catch {} paint();
}
Object.assign(window, { openBrk });
if (D && TAB === "sop") render();
})();
