/* Smart Invest — tab "Potensi 2×": screening koin kripto berpeluang naik ≥ 2× dalam ±3–6 bulan (hasil cloud/moon.py → moon.enc).
   Dimuat setelah skrip utama index.html (disisipkan cloud/pwa.py saat terbit). */
(() => {
const MN = { d: null, loading: false, err: "", f: "", tf: "1w" };
if (!TABS.some((t) => t[0] === "moon")) TABS.splice(TABS.findIndex((t) => t[0] === "crypto") + 1, 0, ["moon", "Potensi 2×"]);
const PART = { trend: ["Tren mingguan", "moon_trend"], rs: ["Kekuatan relatif", "moon_rs"], breakout: ["Breakout & kompresi", "moon_brk"], volume: ["Volume & akumulasi", "moon_vol"], room: ["Ruang ke ATH", "moon_room"], supply: ["Kapitalisasi & pasokan", "moon_sup"] };
const LBL = { Tinggi: "b-BELI", Sedang: "b-WASPADA", Spekulatif: "b-PANTAU", Rendah: "b-HINDARI" };
const usdS = (v) => { if (v == null) return "–"; const a = Math.abs(v); return a >= 1e9 ? "$" + nf(v / 1e9, 2) + " M" : a >= 1e6 ? "$" + nf(v / 1e6, 0) + " jt" : "$" + nf(v, 0); };
const bar = (v, c) => `<div style="height:6px;border-radius:4px;background:#1b2733;overflow:hidden;margin-top:3px"><div style="width:${Math.round(v * 100)}%;height:100%;background:${c || col(v * 100)}"></div></div>`;
async function mnLoad(force) {
  if (MN.loading || (MN.d && !force)) return; MN.loading = true; MN.err = "";
  try { const r = await fetch("moon.enc?t=" + Date.now(), { cache: "no-store" }); if (!r.ok) throw new Error("Hasil screening belum tersedia — dihitung otomatis oleh server (±6 jam sekali). Coba lagi beberapa menit lagi.");
    MN.d = await decrypt(await r.json(), PW); } catch (e) { MN.err = e.message || "Gagal memuat."; }
  MN.loading = false; if (TAB === "moon" && $("#sheet").hidden) render();
}
function moonPage() {
  if (!MN.d) { mnLoad(); return `<div class="card empty">${MN.err ? esc(MN.err) : "Memuat screening Potensi 2×…"}</div>`; }
  const M = MN.d, B = M.backtest || {}, btc = M.btc || {};
  let rows = M.rows.slice();
  if (MN.f === "70") rows = rows.filter((r) => r.score >= 70); else if (MN.f === "55") rows = rows.filter((r) => r.score >= 55);
  else if (MN.f === "small") rows = rows.filter((r) => r.mc && r.mc <= 3e8); else if (MN.f === "mid") rows = rows.filter((r) => r.mc > 3e8 && r.mc <= 3e9);
  else if (MN.f === "ath") rows = rows.filter((r) => r.room >= 2); else if (MN.f === "wl") rows = rows.filter((r) => WL.has("crypto:" + r.symbol));
  const bk = (B.buckets || []).map((b) => `<tr><td>${b.label}</td><td class="mono">${nf(b.n, 0)}</td><td class="mono up">${nf(b.hit, 1)}%</td><td class="mono down">${nf(b.crash, 1)}%</td><td class="mono">+${nf(b.med_max, 0)}%</td></tr>`).join("");
  const head = `<div class="card"><h2>Potensi naik 2× (±3–6 bulan) ${ii("moon")}</h2>
    <div class="small">${M.analyzed} koin dianalisa dari ${M.universe} koin (CoinGecko top 500 yang diperdagangkan di Binance) · ${wib(M.generated_at)} · dihitung ulang ±6 jam</div>
    <div class="small" style="margin-top:6px">Kondisi pasar: BTC ${btc.bull ? '<b class="up">di atas</b>' : '<b class="down">di bawah</b>'} rata-rata 200 hari${btc.dist != null ? ` (${btc.dist > 0 ? "+" : ""}${nf(btc.dist, 1)}%)` : ""} — ${btc.bull ? "musim altcoin lebih mungkin" : "pasar lemah, skor dikurangi 15%"}.</div>
    ${B.n ? `<details class="small" style="margin-top:8px"><summary><b>Uji historis (backtest)</b>: rata-rata koin naik 2× dalam ${B.horizon_w} minggu ${nf(B.base_hit, 1)}% · skor teknikal ≥ 70: ${nf((B.buckets || []).find((b) => b.label === "≥ 70")?.hit, 1)}%</summary>
      <p class="tiny mute">${nf(B.n, 0)} kasus koin-minggu dari ${B.coins} koin, ${B.from} s.d. ${B.to}. "Naik 2×" = harga tertinggi dalam ${B.horizon_w} minggu berikutnya ≥ 2× harga saat sinyal. "Turun ≥ 40%" = harga terendah ≤ 60% dari harga saat sinyal (bisa terjadi keduanya). Hanya koin yang masih terdaftar sekarang (bias survivorship → angka cenderung terlalu optimis).</p>
      <table class="small" style="width:100%;border-collapse:collapse;text-align:center"><tr><th>Skor teknikal</th><th>Kasus</th><th>Capai 2×</th><th>Turun ≥ 40%</th><th>Median naik maks.</th></tr>${bk}</table></details>` : ""}</div>
  <div class="toolbar" style="margin-top:12px">${[["", "Semua"], ["70", "Skor ≥ 70"], ["55", "Skor ≥ 55"], ["small", "Cap < $300 jt"], ["mid", "Cap $300 jt–3 M"], ["ath", "ATH ≥ 2× harga"], ["wl", "⭐ Watchlist"]].map(([k, n]) => `<button class="chip ${MN.f === k ? "on" : ""}" data-mnf="${k}">${n}</button>`).join("")}</div>`;
  const list = rows.map((r) => `<div class="item" data-moon="${esc(r.symbol)}"><div>${wlStar("crypto:" + r.symbol)}<span class="sym">${esc(r.symbol)}</span> <span class="small mute">${esc(r.name)}</span>
    <div class="small"><span class="mono" data-lp="${esc(r.symbol)}">${px(r.price)}</span> · 30H ${pct(r.chg30, 0)} · 13M ${pct(r.ret13, 0)} · cap ${usdS(r.mc)}</div>
    <div class="tiny" style="margin-top:3px">Target 2× <b class="mono up">${px(r.plan.t2x)}</b> · ATH ${nf(r.room, 1)}× harga · zona beli <span class="mono">${px(r.plan.buy_lo)}–${px(r.plan.buy_hi)}</span> · batal < <span class="mono down">${px(r.plan.inval)}</span></div>
    <div class="tiny mute" style="margin-top:2px">${esc((r.reasons[0] || {}).t || "").slice(0, 140)}…</div></div>
    <div style="text-align:right"><span class="badge ${LBL[r.label] || "b-PANTAU"}">${r.label}</span><div class="score mono" style="color:${col(r.score)};margin-top:4px">${nf(r.score, 0)}</div>${r.hist ? `<div class="tiny mute">historis ${nf(r.hist.hit, 0)}%</div>` : ""}</div></div>`).join("");
  return head + `<div class="list">${list || '<div class="empty">Tidak ada koin di kategori ini.</div>'}</div>
  <p class="tiny mute" style="margin-top:12px">Skor 0–100 = tren 25 + kekuatan relatif 20 + breakout 20 + volume 15 + ruang ke ATH 10 + pasokan 10, dikurangi penalti (terlalu panas, likuiditas tipis, pasar lemah). Ini daftar kandidat untuk diteliti, bukan jaminan naik 2× dan bukan perintah transaksi. Gunakan ukuran posisi kecil (koin kecil bisa turun 50%+).</p>`;
}
async function openMoon(sym) {
  const r = MN.d?.rows.find((x) => x.symbol === sym); if (!r) return;
  const P = r.plan, H = r.hist;
  $("#sheetbody").innerHTML = `<div class="row"><div><div class="big">${esc(sym)} <span class="small mute">${esc(r.name)}</span></div><div class="small mute">Potensi 2× · peringkat market cap #${r.rank ?? "–"}</div></div>
    <div style="text-align:right"><span class="badge ${LBL[r.label] || "b-PANTAU"}">${r.label}</span><div class="mono" style="font-size:22px;font-weight:800;color:${col(r.score)}">${nf(r.score, 0)}</div></div></div>
  <div class="row" style="margin-top:6px"><span class="mono" style="font-size:22px;font-weight:800" data-lp="${esc(sym)}">${px(r.price)}</span>${wlStar("crypto:" + sym)}</div>
  ${H ? `<div class="explain"><b>Peluang historis</b><p>Di uji historis, koin dengan skor teknikal setara (${H.label}, sekarang ${nf(r.tscore, 0)}) <b class="up">mencapai 2× dalam 26 minggu pada ${nf(H.hit, 1)}% kasus</b>, tetapi <b class="down">${nf(H.crash, 1)}% kasus sempat turun ≥ 40%</b> (dari ${nf(H.n, 0)} kasus; median kenaikan maksimum +${nf(H.med_max, 0)}%). Rata-rata semua koin: ${nf(MN.d.backtest.base_hit, 1)}% capai 2×.</p></div>` : ""}
  <div class="row" style="flex-wrap:wrap;margin-top:8px"><div class="seg" id="mntf">${[["1d", "1H"], ["1w", "1Mg"]].map(([k, n]) => `<button data-mt="${k}" class="${MN.tf === k ? "on" : ""}">${n}</button>`).join("")}</div></div>
  <div id="mnchart" style="margin-top:8px"><div class="empty small">Memuat grafik…</div></div>
  <div class="legend tiny mute"><span><i style="background:#22c55e"></i>target 2×</span><span><i style="background:#a3e635"></i>ATH</span><span><i style="background:#f97316"></i>zona beli</span><span><i style="background:#f04444"></i>batal</span></div>
  <h2 style="margin-top:14px">Rencana</h2>
  <div class="kv"><div>Zona beli<b class="mono">${px(P.buy_lo)}–${px(P.buy_hi)}</b></div><div>Batal (close mingguan)<b class="mono down">${px(P.inval)} <span class="tiny">(−${nf(P.sl_pct, 1)}%)</span></b></div>
    <div>Target 2×<b class="mono up">${px(P.t2x)}</b></div><div>ATH<b class="mono up">${px(P.ath)} <span class="tiny">(${nf(r.room, 1)}×)</span></b></div>
    <div>R:R ke 2×<b class="mono">1:${nf(P.rr2x, 1)}</b></div><div>Resistance berikutnya<b class="mono">${P.res.length ? P.res.slice(0, 3).map(px).join(" · ") : "–"}</b></div></div>
  <p class="tiny mute">Zona beli = pullback ke EMA 21 minggu / retest level breakout (jangan kejar lonjakan). Batal bila candle MINGGUAN tutup di bawah level batal. Ambil sebagian di resistance berikutnya, sisanya menuju 2×/ATH.</p>
  <h2 style="margin-top:14px">Kenapa masuk daftar ${ii("moon")}</h2>
  ${r.reasons.map((x) => { const k = Object.entries(PART).find(([, v]) => v[0] === x.k || (x.k === "Breakout" && v[1] === "moon_brk") || (x.k === "Volume" && v[1] === "moon_vol") || (x.k === "Ruang naik" && v[1] === "moon_room") || (x.k === "Tren" && v[1] === "moon_trend"))?.[0];
    const v = k ? r.parts[k] : null; return `<div style="margin:10px 0"><div class="row"><b class="small">${esc(x.k)}</b>${k ? ` ${ii(PART[k][1])}<span class="sp"></span><span class="tiny mono" style="color:${col(v * 100)}">${nf(v * 100, 0)}/100 · bobot ${MN.d.weights[k]}</span>` : ""}</div>${v != null ? bar(v) : ""}<p class="small" style="margin:6px 0 0">${esc(x.t)}</p></div>`; }).join("")}
  <h2 style="margin-top:14px">Risiko & hal yang perlu dicek</h2><ul class="clean small">${r.risks.map((k) => `<li>⚠️ ${esc(k)}</li>`).join("")}</ul>
  <div class="kv" style="margin-top:8px"><div>Perubahan 7H / 30H<b class="mono">${pct(r.chg7, 0)} / ${pct(r.chg30, 0)}</b></div><div>200H / 1T<b class="mono">${pct(r.chg200, 0)} / ${pct(r.chg1y, 0)}</b></div>
    <div>Market cap / FDV<b class="mono">${usdS(r.mc)} / ${usdS(r.fdv)}</b></div><div>Volume 24 jam<b class="mono">${usdS(r.vol24)}</b></div>
    <div>RSI mingguan<b class="mono">${r.rsi_w ?? "–"}</b></div><div>Jarak ke EMA 21W<b class="mono">${r.ext > 0 ? "+" : ""}${nf(r.ext, 0)}%</b></div></div>
  <p class="tiny mute" style="margin-top:10px">Bukan jaminan & bukan nasihat keuangan. Koin kecil sangat volatil — gunakan porsi kecil dari modal dan patuhi level batal.</p>
  <button class="btn" id="close" style="margin-top:14px">Tutup</button>`;
  $("#sheet").hidden = false; liveApply(false); $("#close").onclick = () => ($("#sheet").hidden = true);
  document.querySelectorAll("#sheetbody [data-star]").forEach((el) => (el.onclick = (e) => { e.stopPropagation(); wlToggle(el.dataset.star); el.classList.toggle("on"); el.textContent = el.classList.contains("on") ? "★" : "☆"; }));
  const paint = async () => { const w = $("#mnchart"); if (!w) return; const tf = MN.tf; let cs = null;
    try { cs = await getBars(sym, tf); } catch {}
    if (tf !== MN.tf || !$("#mnchart")) return;
    if (!cs) { chartKill(); w.innerHTML = '<div class="empty small">Grafik belum tersedia (pasangan USDT Binance).</div>'; return; }
    tvChart(w, cs, { levels: [{ n: "2×", v: P.t2x, c: "#22c55e" }, { n: "ATH", v: P.ath, c: "#a3e635" }, { n: "beli", v: P.buy_hi, c: "#f97316" }, { n: "", v: P.buy_lo, c: "#f97316" }, { n: "batal", v: P.inval, c: "#f04444" }],
      showInd: true, intraday: false, focus: tf === "1w" ? 156 : 240, key: "mn:" + sym, tf, live: sym, kline: true }); };
  document.querySelectorAll("#mntf button").forEach((b) => (b.onclick = () => { MN.tf = b.dataset.mt; document.querySelectorAll("#mntf button").forEach((x) => x.classList.toggle("on", x === b)); paint(); }));
  paint();
}
Object.assign(INFO, {
  moon: ["Potensi naik 2× — cara kerja", "Tidak ada indikator yang bisa memastikan sebuah koin naik 2×. Bagian ini menggabungkan faktor-faktor yang dalam riset & praktik paling konsisten muncul <b>sebelum</b> kenaikan besar kripto, lalu <b>mengujinya ke data historis</b> supaya peluangnya terukur:<br><br><b>1. Tren mingguan (25)</b> — harga di atas EMA 21 minggu yang menanjak, EMA 10W > EMA 21W.<br><b>2. Kekuatan relatif (20)</b> — kenaikan 13 minggu dibanding BTC dan dibanding koin lain. Momentum lintas-koin adalah faktor paling konsisten di studi akademik pasar kripto (Liu & Tsyvinski 2021; Liu, Tsyvinski & Wu 2022).<br><b>3. Breakout & kompresi (20)</b> — menembus tertinggi 26 minggu setelah volatilitas (lebar Bollinger) menyempit.<br><b>4. Volume & akumulasi (15)</b> — volume 4 minggu vs 26 minggu, arah OBV.<br><b>5. Ruang ke ATH (10)</b> — makin jauh di bawah ATH, makin realistis target 2×.<br><b>6. Kapitalisasi & pasokan (10)</b> — market cap kecil–menengah lebih mudah berlipat; FDV jauh di atas market cap = risiko unlock.<br><b>Penalti</b>: sudah terlalu panas (jauh di atas EMA 21W / RSI mingguan > 82), likuiditas tipis, BTC di bawah rata-rata 200 hari.<br><br><b>Uji historis</b>: skor teknikal (faktor 1–5) dihitung untuk setiap koin di setiap minggu memakai data sampai minggu itu saja, lalu dicek apakah harga tertinggi 26 minggu berikutnya ≥ 2×. Tabel di atas menunjukkan hasilnya apa adanya — termasuk seberapa sering harga justru turun ≥ 40%. Hasil historis tidak menjamin hasil ke depan.<br><br><b>Label</b>: Tinggi ≥ 70 · Sedang 55–70 · Spekulatif 40–55 · Rendah < 40. Data: CoinGecko (market cap, FDV, ATH) + Binance (candle harian & mingguan), dihitung ulang ±6 jam."],
  moon_trend: ["Tren mingguan", "Nilai penuh bila harga di atas EMA 21 minggu (40%), EMA 10W di atas EMA 21W (30%), dan EMA 21W menanjak dalam 4 minggu (30%). Kenaikan 2× jarang terjadi saat tren mingguan masih turun."],
  moon_rs: ["Kekuatan relatif", "Separuh dari selisih kenaikan 13 minggu koin dibanding BTC, separuh dari peringkatnya dibanding semua koin yang dianalisa. Koin yang memimpin pasar cenderung terus memimpin dalam beberapa minggu–bulan (efek momentum)."],
  moon_brk: ["Breakout & kompresi", "Nilai tertinggi bila harga menembus tertinggi 26 minggu sebelumnya; sebagian bila masih ≤ 10–25% di bawahnya. Ditambah bonus bila lebar Bollinger mingguan sempat sangat sempit dalam 8 minggu terakhir (volatilitas rendah biasanya diikuti gerakan besar)."],
  moon_vol: ["Volume & akumulasi", "Rasio volume 4 minggu terhadap 26 minggu (≥ 2× = penuh) dan arah OBV mingguan 8 minggu. Kenaikan yang didukung volume lebih bisa dipercaya."],
  moon_room: ["Ruang ke ATH", "ATH ≥ 3× harga sekarang = nilai penuh. Bila ATH < 2× harga, target 2× berarti harus mencetak harga tertinggi baru."],
  moon_sup: ["Kapitalisasi & pasokan", "Market cap $30 jt–1,5 M dinilai paling ideal; > $5 M lebih sulit berlipat. FDV/MC ≤ 1,3× = sebagian besar token sudah beredar; > 2× = banyak token terkunci yang bisa dilepas (unlock) dan menekan harga."],
});
const _mp = marketPage; marketPage = function (m) { return m === "moon" ? moonPage() : _mp(m); };
const _render = render; render = function () { _render(); if (TAB === "moon") {
  document.querySelectorAll("[data-moon]").forEach((el) => (el.onclick = () => openMoon(el.dataset.moon)));
  document.querySelectorAll("[data-mnf]").forEach((b) => (b.onclick = () => { MN.f = b.dataset.mnf; render(); })); } };
Object.assign(window, { openMoon, mnLoad });
if (D && TAB === "moon") render();
})();
