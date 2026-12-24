/* Smart Invest — kartu "Menarik di luar pantauan" di tab Kripto, Saham IDX & Saham AS (hasil cloud/scan.py, 1× per hari).
   Tiap baris bisa diketuk: membuka lembar detail yang sama dengan aset pantauan (grafik, skor, rencana entry).
   Dimuat setelah skrip utama index.html (disisipkan cloud/pwa.py saat terbit). */
(() => {
const IX = { idx: "IHSG", us: "S&P 500", crypto: "BTC" }, NOUN = { idx: "saham", us: "saham", crypto: "koin" };
const tgl = (d) => new Date(d + "T00:00:00Z").toLocaleDateString("id-ID", { timeZone: "UTC", day: "numeric", month: "long", year: "numeric" });
const small = (p) => Number(p).toLocaleString("id-ID", { maximumFractionDigits: p >= 1 ? 2 : Math.min(12, 3 - Math.floor(Math.log10(p))) });
const picks = () => ["crypto", "idx", "us"].flatMap((m) => (D?.scan?.[m]?.picks || []).map((p) => ({ m, p, key: m + ":" + p.s })));
const canOpen = (m, p) => !!p.a && (m === "crypto" || !!p.bars);
function card(m) {
  const S = D.scan?.[m], n = NOUN[m];
  if (!S) return `<div class="card" style="margin-bottom:12px"><h2>🔎 Menarik di luar pantauan ${ii("scan")}</h2><p class="small mute">Pemindaian pertama sedang berjalan. Hasilnya muncul di sini dan di Telegram.</p></div>`;
  const cur = (p) => m === "idx" ? "Rp" + nf(p, 0) : "$" + small(p), t = S.track || {};
  const tr = Object.entries(t).map(([k, v]) => `setelah ${k === "w1" ? 1 : 4} minggu rata-rata <b class="${v.avg >= 0 ? "up" : "down"}">${pct(v.avg, 1)}</b> (${IX[m]} ${pct(v.idx, 1)}), ${v.win} dari ${v.n} mengalahkan ${IX[m]}`).join("; ");
  return `<div class="card" style="margin-bottom:12px"><h2>🔎 Menarik di luar pantauan ${ii("scan")}</h2>
  <div class="tiny mute">Penutupan ${tgl(S.session)} · ${nf(S.scanned, 0)} ${n} dipindai, ${nf(S.liquid, 0)} cukup ramai</div>
  ${S.picks.map((p) => { const ok = canOpen(m, p); return `<div ${ok ? `data-scan="${m}:${esc(p.s)}" role="button" tabindex="0"` : ""} style="padding:9px 0;border-bottom:1px solid var(--line)${ok ? ";cursor:pointer" : ""}"><div class="row"><span><b>${esc(p.s)}</b> <span class="small mute">${esc(p.name === p.s ? "" : p.name)}</span></span><span class="sp"></span><span class="mono small">${cur(p.p)} ${pct(p.c1, 1)}</span></div>
    <div class="small">✅ ${esc(p.why.join("; "))}</div>${p.risk.length ? `<div class="small warn">⚠️ ${esc(p.risk.join("; "))}</div>` : ""}
    <div class="tiny" style="margin-top:3px;color:var(--acc,#38bdf8)">${ok ? `${p.a.score != null ? `Skor ${nf(p.a.score, 0)} · ` : ""}Ketuk untuk grafik & analisa ›` : `<a href="${m === "crypto" ? "https://www.binance.com/en/trade/" + encodeURIComponent(p.s) + "_USDT" : "https://finance.yahoo.com/quote/" + encodeURIComponent(p.s + (m === "idx" ? ".JK" : ""))}" target="_blank" rel="noopener noreferrer">Lihat grafik di ${m === "crypto" ? "Binance" : "Yahoo Finance"}</a>`}</div></div>`; }).join("") || `<p class="small">Tidak ada ${n} baru yang memenuhi syarat pada hari itu.</p>`}
  <p class="tiny mute" style="margin:8px 0 0">Rekam jejak: ${tr || `belum ada, mulai terlihat ±1 minggu setelah ${n} pertama dikabarkan`}. Layak dilihat, bukan sinyal beli.</p></div>`;
}
/* grafik saham pindaian: harian dari server, mingguan & bulanan dibentuk di sini */
const _lc = loadCharts;
loadCharts = async function () {
  const r = await _lc();
  if (C) for (const { p, key } of picks()) if (p.bars && !C[key]) C[key] = { "1d": p.bars,
    "1w": aggBars(p.bars, (t) => { const d = Math.floor(t / 86400); return (d - ((d + 3) % 7)) * 86400; }),
    "1M": aggBars(p.bars, (t) => { const d = new Date(t * 1000); return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1) / 1000; }) };
  return r;
};
function openScan(key) {
  const x = picks().find((k) => k.key === key); if (!x || !canOpen(x.m, x.p)) return;
  const had = (D.screener?.[x.m] || []).some((r) => r.symbol === x.p.s);
  (D.names ||= {})[key] = x.p.name === x.p.s ? "" : x.p.name;
  if (x.p.spark) (D.series ||= {})[key] ||= { c: x.p.spark };
  if (had) return openDetail(key);
  const L = ((D.screener ||= {})[x.m] ||= []); // lembar detail membaca asetnya dari daftar screener; dipasang sebentar saja
  L.push({ ...x.p.a, symbol: x.p.s, name: x.p.name });
  try { openDetail(key); } finally { L.pop(); }
}
INFO.scan = ["Menarik di luar pantauan", "Setiap hari semua saham IDX, S&P 500, dan koin spot USDT di Binance dipindai. Maksimal 5 per pasar dikabarkan ke Telegram bila memenuhi <b>semua</b> syarat:<br><br><b>1.</b> Ramai: rata-rata transaksi 20 hari ≥ Rp5 miliar (IDX), US$20 juta (AS), atau US$3 juta (kripto).<br><b>2.</b> Tren naik: harga di atas rata-rata 50 dan 200 hari.<br><b>3.</b> Kenaikan 3 bulan lebih kuat dari ≥ 70% saham/koin ramai lainnya.<br><b>4.</b> Menembus harga tertinggi 6 bulan, atau volume ≥ 2× rata-rata di dekat harga tertinggi itu.<br><b>5.</b> Belum naik terlalu tajam (menyaring saham gorengan dan koin yang sedang dipompa).<br><br>Yang sudah dipantau tidak diulang, dan yang sudah dikabarkan tidak diulang dalam 14 hari. Syarat ini aturan umum yang belum diuji ke data historis; karena itu hasilnya dicatat setelah 1 dan 4 minggu dan dibandingkan dengan IHSG, S&P 500, atau BTC."];
const _mp = marketPage; marketPage = function (m) { return (IX[m] ? card(m) : "") + _mp(m); };
document.addEventListener("click", (e) => { if (e.target.closest("[data-info],a")) return; const el = e.target.closest("[data-scan]"); if (el) openScan(el.dataset.scan); });
document.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.matches?.("[data-scan]")) openScan(e.target.dataset.scan); });
if (D && IX[TAB]) render();
})();
