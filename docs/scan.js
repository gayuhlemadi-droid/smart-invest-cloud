/* Smart Invest — kartu "Menarik di luar pantauan" di tab Saham IDX & Saham AS (hasil cloud/scan.py, 1× per hari bursa).
   Dimuat setelah skrip utama index.html (disisipkan cloud/pwa.py saat terbit). */
(() => {
const IX = { idx: "IHSG", us: "S&P 500" };
const tgl = (d) => new Date(d + "T00:00:00Z").toLocaleDateString("id-ID", { timeZone: "UTC", day: "numeric", month: "long", year: "numeric" });
function card(m) {
  const S = D.scan?.[m];
  if (!S) return `<div class="card" style="margin-bottom:12px"><h2>🔎 Menarik di luar pantauan ${ii("scan")}</h2><p class="small mute">Pemindaian pertama sedang berjalan. Hasilnya muncul di sini dan di Telegram.</p></div>`;
  const cur = (p) => m === "idx" ? "Rp" + nf(p, 0) : "$" + nf(p, 2), t = S.track || {};
  const tr = Object.entries(t).map(([k, v]) => `setelah ${k === "w1" ? 1 : 4} minggu rata-rata <b class="${v.avg >= 0 ? "up" : "down"}">${pct(v.avg, 1)}</b> (${IX[m]} ${pct(v.idx, 1)}), ${v.win} dari ${v.n} mengalahkan indeks`).join("; ");
  return `<div class="card" style="margin-bottom:12px"><h2>🔎 Menarik di luar pantauan ${ii("scan")}</h2>
  <div class="tiny mute">Penutupan ${tgl(S.session)} · ${nf(S.scanned, 0)} saham dipindai, ${nf(S.liquid, 0)} cukup ramai</div>
  ${S.picks.map((p) => `<div style="padding:9px 0;border-bottom:1px solid var(--line)"><div class="row"><span><b>${esc(p.s)}</b> <span class="small mute">${esc(p.name)}</span></span><span class="sp"></span><span class="mono small">${cur(p.p)} ${pct(p.c1, 1)}</span></div>
    <div class="small">✅ ${esc(p.why.join("; "))}</div>${p.risk.length ? `<div class="small warn">⚠️ ${esc(p.risk.join("; "))}</div>` : ""}
    <a class="tiny" href="https://finance.yahoo.com/quote/${encodeURIComponent(p.s + (m === "idx" ? ".JK" : ""))}" target="_blank" rel="noopener noreferrer">Lihat grafik di Yahoo Finance</a></div>`).join("") || '<p class="small">Tidak ada saham baru yang memenuhi syarat pada hari itu.</p>'}
  <p class="tiny mute" style="margin:8px 0 0">Rekam jejak: ${tr || "belum ada, mulai terlihat ±1 minggu setelah saham pertama dikabarkan"}. Layak dilihat, bukan sinyal beli.</p></div>`;
}
INFO.scan = ["Menarik di luar pantauan", "Setiap hari bursa, semua saham IDX dan S&P 500 dipindai. Maksimal 5 saham per pasar dikabarkan ke Telegram bila memenuhi <b>semua</b> syarat:<br><br><b>1.</b> Ramai: rata-rata transaksi 20 hari ≥ Rp5 miliar (IDX) atau US$20 juta (AS).<br><b>2.</b> Tren naik: harga di atas rata-rata 50 dan 200 hari.<br><b>3.</b> Kenaikan 3 bulan lebih kuat dari ≥ 70% saham ramai lainnya.<br><b>4.</b> Menembus harga tertinggi 6 bulan, atau volume ≥ 2× rata-rata di dekat harga tertinggi itu.<br><b>5.</b> Belum naik terlalu tajam (menyaring saham gorengan).<br><br>Saham yang sudah dipantau tidak diulang, dan saham yang sama tidak dikabarkan lagi dalam 14 hari. Syarat ini aturan umum yang belum diuji ke data historis; karena itu hasilnya dicatat setelah 1 dan 4 minggu dan dibandingkan dengan indeks."];
const _mp = marketPage; marketPage = function (m) { return (m === "idx" || m === "us" ? card(m) : "") + _mp(m); };
if (D && (TAB === "idx" || TAB === "us")) render();
})();
