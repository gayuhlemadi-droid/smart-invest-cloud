/* Smart Invest — Kondisi berita & pasar untuk menentukan waktu masuk (data: cloud/news.py → D.sop.news).
   Bilah status di Beranda, Futures, Spot, Kripto, IDX, AS + peringatan di lembar detail. Keterangan saja: tier, status, dan sinyal tidak diubah.
   Guncangan BTC juga dicek langsung dari candle Binance tiap menit di browser, jadi tidak menunggu pembaruan server. */
(() => {
const LV = { TAHAN: ["down", "⛔", "TAHAN ENTRY BARU", "#7f1d1d", "#1f0a0c"], WASPADA: ["warn", "⚠️", "WASPADA", "#713f12", "#1c1304"], NORMAL: ["up", "✅", "NORMAL", "#14532d", "#06170d"] };
const PS = { crypto: "Kripto", us: "Saham AS", idx: "Saham IDX", gold: "Emas" }, KAT = { perang: "Perang / geopolitik", hack: "Peretasan", fed: "Suku bunga", inflasi: "Inflasi / ekonomi", tarif: "Tarif", regulasi: "Regulasi", etf: "ETF / likuidasi", pasar: "Pasar" };
const TABM = { home: "crypto", sop: "crypto", spot: "crypto", crypto: "crypto", idx: "idx", us: "us" };
const jw = (t) => new Date(t * 1000).toLocaleString("id-ID", { timeZone: "Asia/Jakarta", weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) + " WIB";
const lalu = (t) => { const m = Math.max(0, (Date.now() / 1000 - t) / 60); return m < 60 ? `${nf(m, 0)} mnt lalu` : m < 1440 ? `${nf(m / 60, 0)} jam lalu` : `${nf(m / 1440, 0)} hari lalu`; };
const aman = (u) => /^https:\/\//.test(u || "") ? esc(u) : "";
/* ---- cadangan tanpa server: bila berita dari server lebih tua dari 15 menit, browser mengambil RSS langsung dari media (yang mengizinkan akses lintas situs) ---- */
const ALL = ["crypto", "us", "gold", "idx"], RSS = [["ANTARA", "id", ["idx"], "https://www.antaranews.com/rss/ekonomi.xml", false], ["ANTARA", "id", ALL, "https://www.antaranews.com/rss/dunia.xml", true], ["The New York Times", "en", ALL, "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", true], ["The New York Times", "en", ["us", "gold"], "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml", false], ["CryptoPotato", "en", ["crypto"], "https://cryptopotato.com/feed/", false]];
const RXK = [["perang", /\b(war|wars|air ?strikes?|missiles?|invasion|invades?|bomb(s|ed|ing)?|retaliat\w*|military|perang(?! (harga|dagang|tarif|diskon))|rudal|invasi|militer|serangan (udara|as|israel|iran|rusia)|((us|israel|iran|russia|trump)\b|u\.s\.).{0,40}\b(strikes?(?! (a )?(deal|agreement|record))|attacks?)|(as|israel|iran|rusia|amerika|trump)\b.{0,40}\b(serang|menyerang|gempur|bombardir))\b/i], ["hack", /\b(hack(s|ed|ers?|ing)?|exploit(s|ed)?|breach|stolen|drained|bankrupt\w*|insolven\w*|diretas|peretas\w*|dibobol|bangkrut|pailit)\b/i], ["fed", /\b(fed|fomc|federal reserve|rate (hikes?|cuts?)|interest rates?|suku bunga|bi[- ]rate|bank indonesia|hawkish|dovish)\b/i], ["inflasi", /\b(inflation|cpi|pce|payrolls?|jobs report|inflasi|data tenaga kerja|resesi|recession)\b/i], ["tarif", /\b(tariffs?|trade war|tarif (trump|as|impor)|perang dagang|sanctions?|sanksi)\b/i], ["regulasi", /\b(sec|cftc|regulat\w+|lawsuit|sues?|ban(s|ned)?|regulasi|ojk|bappebti|gugat\w*|larang\w*)\b/i], ["etf", /\b(etfs?|outflows?|inflows?|liquidat\w+|likuidasi)\b/i]];
const RXP = /\b(bitcoin|btc|ether(eum)?|crypto\w*|kripto|oil|minyak|stocks?|saham|ihsg|wall street|gold|emas|rupiah|markets?|pasar|bursa)\b/i, BOB = { perang: 3, hack: 3, fed: 2.5, inflasi: 2, tarif: 2, regulasi: 1.5, etf: 1.5, pasar: 0 };
let LV2 = { t: 0, items: [] }, SEDOT = 0; // hasil ambil langsung dari browser
const okT = (N) => Math.max(N.ok || 0, LV2.t);
function bacaRss(xml, [src, lang, m, , penting]) {
  return [...new DOMParser().parseFromString(xml, "text/xml").getElementsByTagName("item")].map((e) => { const g = (k) => (e.getElementsByTagName(k)[0]?.textContent || "").trim(), title = g("title").slice(0, 180), k = (RXK.find(([, r]) => r.test(title)) || ["pasar"])[0]; return { title, src, lang, m, k, p: RXP.test(title), url: g("link"), t: Math.floor(Date.parse(g("pubDate")) / 1000) }; })
    .filter((i) => i.title && i.t && /^https:\/\//.test(i.url) && Date.now() / 1000 - i.t < 129600 && (penting ? ["perang", "fed", "tarif", "inflasi"].includes(i.k) : i.p || i.k !== "pasar" || i.m[0] === "crypto"));
}
async function ambilSendiri() {
  const N = D?.sop?.news, now = Date.now() / 1000; if (!N || document.hidden || now - (N.ok || 0) < 900 || now - SEDOT < 300) return; SEDOT = now;
  const R = await Promise.allSettled(RSS.map(async (f) => { const c = new AbortController(), w = setTimeout(() => c.abort(), 15000); try { const r = await fetch(f[3], { signal: c.signal, cache: "no-store" }); if (!r.ok) throw new Error(r.status); return bacaRss(await r.text(), f); } finally { clearTimeout(w); } }));
  const ok = R.filter((r) => r.status === "fulfilled"); if (!ok.length) return; LV2 = { t: now, items: ok.flatMap((r) => r.value) }; pasang();
}
function beritaM(m) { // gabungan server + ambil langsung, terbaru dan terpenting lebih dulu
  const N = D.sop.news; if (!LV2.items.length) return N.items.filter((i) => i.m.includes(m));
  const s = new Set(), now = Date.now() / 1000, sk = (i) => (BOB[i.k] || 0) + (RXP.test(i.title) ? 1.5 : 0) + (i.lang === "id" ? 1 : 0) - (now - i.t) / 10800;
  return [...LV2.items, ...N.items].filter((i) => i.m.includes(m) && now - i.t < 129600).sort((a, b) => sk(b) - sk(a)).filter((i) => { const k = i.title.toLowerCase().replace(/\W+/g, "").slice(0, 70); return !s.has(k) && s.add(k); });
}
function topikM(m, t0) { // kemungkinan pemicu: dari server bila datanya lebih baru dari guncangan, selain itu dari berita yang diambil browser
  const N = D.sop.news; if (N.t >= t0) { const x = N.topik?.[m]; return x && x.media >= 3 ? x.nama : null; }
  const c = {}; beritaM(m).forEach((i) => { if (i.k !== "pasar" && i.t >= t0 - 10800) c[i.k] = (c[i.k] || 0) + 1; }); const b = Object.entries(c).sort((a, z) => z[1] - a[1])[0]; return b && b[1] >= 2 ? KAT[b[0]] : null;
}
let SH; // guncangan terbaru menurut browser (undefined = belum dicek)
function guncang(d) { // aturan sama dengan news.guncangan di server: ≥ 2,5% dalam 1 jam atau ≥ 4% dalam 4 jam
  const c = d.c, n = c.length, now = Date.now() / 1000, ev = [];
  for (let i = 16; i < n; i++) { const t = Math.min(d.t[i] + 900, now); if (now - t > 86400) continue; const a = (c[i] / c[i - 4] - 1) * 100, b = (c[i] / c[i - 16] - 1) * 100; if (Math.abs(a) >= 2.5 || Math.abs(b) >= 4) ev.push(Math.abs(a) / 2.5 >= Math.abs(b) / 4 ? { t, p: a, j: 1 } : { t, p: b, j: 4 }); }
  if (!ev.length) return null; const L = ev[ev.length - 1], g = ev.filter((e) => e.p * L.p > 0); let f = L; for (let i = g.length - 1; i >= 0; i--) { if (f.t - g[i].t > 14400) break; f = g[i]; }
  const top = g.filter((e) => e.t >= f.t).reduce((x, e) => Math.abs(e.p) > Math.abs(x.p) ? e : x, L); return { arah: L.p < 0 ? "turun" : "naik", t0: f.t, t: L.t, pct: top.p, jam: top.j };
}
function kondisi(m) { // gabungan server + cek langsung di browser
  const N = D?.sop?.news; if (!N) return null; const s = N.status?.[m] || { level: "NORMAL", why: [] }; let { level } = s, why = s.why.slice();
  if (m === "crypto" && SH && !(N.shock && N.shock.t > SH.t + 900)) { // browser hanya boleh menambah peringatan, tidak menghapus
    const srv = N.shock; if (srv) why = why.slice(1); // kalimat guncangan dari server diganti dengan yang dihitung saat ini
    { const u = (Date.now() / 1000 - SH.t) / 3600, tp = topikM("crypto", SH.t0); level = u < 12 ? "TAHAN" : "WASPADA"; why.unshift(`BTC ${SH.arah} ${nf(Math.abs(SH.pct), 1)}% dalam ${SH.jam} jam (mulai ${jw(SH.t0)})${tp ? `, kemungkinan terkait ${tp}` : ""}.`); }
  }
  return { level, why, N };
}
const saran = (m, l) => l === "TAHAN" ? "Tunda entry baru dulu dan pastikan SL posisi yang terbuka sudah terpasang. Untuk investasi, jangan beli sekaligus; bagi beberapa tahap." : l === "WASPADA" ? "Boleh pantau setup, tetapi harga bisa melompat. Perkecil ukuran posisi atau tunggu setelah acaranya lewat." : "Tidak ada guncangan besar atau acara penting dalam 24 jam.";
function bar(m) {
  const k = kondisi(m); if (!k) return ""; const [c, ic, nm, bd, bg] = LV[k.level], a = k.N.agenda.find((e) => e.m.includes(m) && e.t > Date.now() / 1000);
  const top = TAB === "home" ? list(m, 4) : "";
  return `<div id="bbar" style="background:${bg};border:1px solid ${bd};border-radius:12px;padding:11px 13px;margin-bottom:12px;cursor:pointer"><div class="row"><b class="${c}">${ic} Berita & pasar ${PS[m].toLowerCase()}: ${nm}</b><span class="tiny mute" style="white-space:nowrap">Lihat ›</span></div>
  ${k.why.map((w) => `<div class="small" style="margin-top:5px">${esc(w)}</div>`).join("")}${a ? `<div class="tiny mute" style="margin-top:5px">📅 Berikutnya: ${esc(a.nama)}, ${jw(a.t)}</div>` : ""}${N_lama(k.N)}${top}</div>`;
}
const N_lama = (N) => Date.now() / 1000 - okT(N) > 2700 ? `<div class="tiny warn" style="margin-top:5px">Berita terakhir berhasil diambil ${okT(N) ? lalu(okT(N)) : "–"}. Cek juga sumber lain.</div>` : Date.now() / 1000 - (N.ok || 0) > 5400 ? `<div class="tiny mute" style="margin-top:5px">Server belum memperbarui sejak ${lalu(N.ok)}; berita di sini diambil langsung oleh perangkat ini.</div>` : "";
function list(m, n) {
  const v = beritaM(m).slice(0, n); if (!v.length) return `<div class="small mute" style="margin-top:8px">Berita belum bisa diambil.</div>`;
  return `<ul class="clean small" style="margin:8px 0 0">${v.map((i) => `<li style="margin:7px 0"><a href="${aman(i.url)}" target="_blank" rel="noopener noreferrer" data-blink>${esc(i.title)}</a> <span class="tiny mute">— ${esc(i.src)}, ${lalu(i.t)}${i.k !== "pasar" ? ` · <b class="${i.k === "perang" || i.k === "hack" ? "down" : "warn"}">${KAT[i.k]}</b>` : ""}</span></li>`).join("")}</ul>`;
}
function buka(m) {
  const k = kondisi(m); if (!k) return; const [c, ic, nm] = LV[k.level], N = k.N;
  const el = document.getElementById("sheetbody"); el.innerHTML = `<div class="row"><h2 style="margin:0">Berita & waktu masuk</h2><button class="ib" id="close">✕</button></div>
  <div class="seg" style="margin:10px 0">${Object.entries(PS).map(([x, n]) => `<button data-bm="${x}" class="${x === m ? "on" : ""}">${n}</button>`).join("")}</div>
  <div class="explain"><p><b class="${c}">${ic} ${PS[m]}: ${nm}</b></p>${k.why.map((w) => `<p class="small">${esc(w)}</p>`).join("")}<p class="small">${saran(m, k.level)}</p></div>
  <h2 style="margin-top:14px">Berita terbaru</h2>${list(m, 14)}
  <h2 style="margin-top:14px">Kalender penting</h2>${N.agenda.filter((e) => e.m.includes(m)).map((e) => `<div class="row small" style="padding:7px 0;border-bottom:1px solid var(--line)"><span>${esc(e.nama)}</span><span class="mute" style="white-space:nowrap">${jw(e.t)}</span></div>`).join("") || '<p class="small mute">Tidak ada dalam 35 hari.</p>'}
  <p class="tiny mute" style="margin-top:12px">${m === "crypto" ? "TAHAN = kurang dari 12 jam sejak BTC bergerak ≥ 2,5% dalam 1 jam atau ≥ 4% dalam 4 jam. Di uji historis (Agu 2024 – Nov 2026), sinyal siap entry pada masa itu mencapai TP1 37,7%, dibanding 46,6% di waktu lain. Selisihnya belum pasti karena kejadiannya sedikit. " : "Peringatan saham dan emas belum diuji historis. "}Topik berita dideteksi otomatis dari judul dan bisa keliru, jadi baca dulu beritanya. Keterangan ini tidak mengubah sinyal. Berita diperiksa ${okT(N) ? lalu(okT(N)) : "–"}${LV2.t > (N.ok || 0) ? " (langsung dari perangkat ini, karena server belum memperbarui)" : ""}.</p>`;
  document.getElementById("sheet").hidden = false; document.getElementById("close").onclick = () => (document.getElementById("sheet").hidden = true); el.parentElement.scrollTop = 0; el.querySelectorAll("[data-bm]").forEach((b) => (b.onclick = () => buka(b.dataset.bm)));
}
function pasang() {
  document.getElementById("bbar")?.remove(); const m = TABM[TAB], M = document.getElementById("main"); if (!m || !M || !D) return; const h = bar(m); if (!h) return;
  M.insertAdjacentHTML("afterbegin", h); const b = document.getElementById("bbar"); b.onclick = (e) => { if (!e.target.closest("[data-blink]")) buka(m); };
}
const _r = render; render = function () { const x = _r.apply(this, arguments); pasang(); ambilSendiri(); return x; };
/* lembar detail: peringatan singkat di atas grafik, hanya bila tidak normal */
function detail(m) {
  const l = document.getElementById("sheetbody"); if (!l || l.querySelector("#bdet")) return; const k = kondisi(m); if (!k || k.level === "NORMAL") return;
  const [c, ic, nm, bd, bg] = LV[k.level], d = document.createElement("div"); d.id = "bdet"; d.style.cssText = `background:${bg};border:1px solid ${bd};border-radius:12px;padding:9px 12px;margin:10px 0;cursor:pointer`;
  d.innerHTML = `<b class="small ${c}">${ic} Berita: ${nm}</b> <span class="small">${esc(k.why[0] || "")}</span>`; d.onclick = () => buka(m);
  const g = l.firstElementChild; g ? g.after(d) : l.append(d);
}
const bungkus = (f, pasar) => function () { const x = f.apply(this, arguments); try { detail(pasar(arguments[0])); } catch (e) { console.log("berita", e); } return x; };
openSop = bungkus(openSop, () => "crypto"); openTr = bungkus(openTr, () => "crypto"); openSpot = bungkus(openSpot, (s) => s === "XAU" ? "gold" : "crypto"); openDetail = bungkus(openDetail, (k) => k.split(":")[0]);
async function cek() { if (document.hidden) return; try { const v = guncang(await bnK("BTC", "15m")), a = JSON.stringify([SH?.t0, SH?.arah, SH === undefined]), b = JSON.stringify([v?.t0, v?.arah, false]); SH = v; if (D && a !== b) pasang(); } catch { /* pakai hitungan server */ } }
cek(); setInterval(() => { cek(); ambilSendiri(); }, 60000); if (D) { pasang(); ambilSendiri(); }
document.addEventListener("visibilitychange", () => { if (!document.hidden) { cek(); ambilSendiri(); } });
Object.assign(window, { beritaBuka: buka });
})();
