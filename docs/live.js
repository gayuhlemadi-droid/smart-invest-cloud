/* Smart Invest — harga live lebih jelas:
   • warna harga bertahan hijau/merah sesuai arah tick terakhir + kilatan latar setiap berubah;
   • harga sangat kecil (mis. PEPE 0,000003674) tampil 4 angka penting, jadi perubahan per detik terlihat;
   • koin yang hanya ada di Binance Futures (tidak di Spot, mis. saham perpetual) ikut aliran harga futures (fstream).
   Dimuat setelah skrip utama index.html (disisipkan cloud/pwa.py saat terbit). */
(() => {
const st = document.createElement("style");
st.textContent = "[data-lp]{border-radius:4px;transition:color .25s}.lp-up{color:var(--up)!important}.lp-dn{color:var(--down)!important}" +
  ".lpf-u{animation:lpfu .9s ease-out}.lpf-d{animation:lpfd .9s ease-out}@keyframes lpfu{0%{background:rgba(34,197,94,.55)}100%{background:transparent}}@keyframes lpfd{0%{background:rgba(240,68,68,.55)}100%{background:transparent}}" +
  ".lp-ar{font-size:.75em;margin-left:2px}";
document.head.appendChild(st);
const dec = (v) => Math.min(12, Math.max(4, 3 - Math.floor(Math.log10(Math.abs(v) || 1e-12))));
const fmt = (v) => Math.abs(v) >= 0.01 ? px(v) : Number(v).toLocaleString("id-ID", { minimumFractionDigits: dec(v), maximumFractionDigits: dec(v) });
const _la = liveApply;
liveApply = function (flash) {
  _la(flash);
  document.querySelectorAll("[data-lp]").forEach((el) => {
    const p = LV.p[el.dataset.lp]; if (p == null) return;
    if (Math.abs(p) < 0.01) { const t = fmt(p); if (el.textContent !== t) el.textContent = t; }
    const prev = el._lpv;
    if (prev != null && p !== prev) { const up = p > prev; el.classList.remove("fu", "fd", "lpf-u", "lpf-d"); el.classList.toggle("lp-up", up); el.classList.toggle("lp-dn", !up); void el.offsetWidth; el.classList.add(up ? "lpf-u" : "lpf-d"); }
    el._lpv = p;
  });
};
/* aliran harga Binance Futures untuk simbol yang tidak ada di Spot */
const FS = { spot: null, ws: null, subs: new Set(), id: 1, retry: 0 };
async function spotSet() { if (FS.spot) return FS.spot;
  try { const r = await fetch("https://data-api.binance.vision/api/v3/ticker/price", { cache: "no-store" }); const j = await r.json();
    FS.spot = new Set(j.filter((x) => x.symbol.endsWith("USDT")).map((x) => x.symbol.slice(0, -4))); } catch { FS.spot = null; }
  return FS.spot; }
function want() { const s = new Set(); document.querySelectorAll("[data-lp]").forEach((el) => s.add(el.dataset.lp)); if (CHL && CHL.bsym) s.add(CHL.bsym);
  const only = (x) => x && x !== "XAU" && x !== "PAXG" && FS.spot && !FS.spot.has(x);
  const w = new Set([...s].filter(only).map((x) => x.toLowerCase() + "usdt@miniTicker"));
  if (CHL && CHL.live && CHL.kline && only(CHL.bsym)) w.add(CHL.bsym.toLowerCase() + "usdt@kline_" + CHL.tf); // candle berjalan
  return w; }
function fsSync() { const ws = FS.ws; if (!ws || ws.readyState !== 1) return; const w = want();
  const add = [...w].filter((x) => !FS.subs.has(x)), del = [...FS.subs].filter((x) => !w.has(x));
  if (add.length) ws.send(JSON.stringify({ method: "SUBSCRIBE", params: add, id: FS.id++ })); if (del.length) ws.send(JSON.stringify({ method: "UNSUBSCRIBE", params: del, id: FS.id++ })); FS.subs = w; }
async function fsConnect() {
  if (!D || !PW || document.visibilityState !== "visible") return; if (!(await spotSet())) return;
  if (!want().size) { if (FS.ws) { try { FS.ws.close(); } catch {} FS.ws = null; } return; }
  if (FS.ws && FS.ws.readyState <= 1) return fsSync();
  let ws; try { ws = new WebSocket("wss://fstream.binance.com/market/ws"); } catch { return; }
  FS.ws = ws; FS.subs = new Set();
  ws.onopen = () => { FS.retry = 0; fsSync(); };
  ws.onmessage = (ev) => { let d; try { d = JSON.parse(ev.data); } catch { return; } if (d && d.e === "24hrMiniTicker") { lvSet(d.s.replace(/USDT$/, ""), +d.c); }
    else if (d && d.e === "kline" && CHL && CHL.kline && d.k && d.k.i === CHL.tf) chartKline(d.s.replace(/USDT$/, ""), d.k); };
  ws.onclose = () => { if (FS.ws === ws) FS.ws = null; };
  ws.onerror = () => { try { ws.close(); } catch {} };
}
setInterval(fsConnect, 4000);
/* Grafik selalu memakai harga yang sama dengan angka di judul.
   Candle dari server (koin yang tidak ada di Spot) hanya berisi candle yang SUDAH tutup, jadi candle berjalan dibuat di sini
   dari harga live; bila aliran live tidak masuk, dari harga server terbaru (angka yang sama dengan judul). */
const TFSEC = { "15m": 900, "30m": 1800, "45m": 2700, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800 };
const bucket = (tf, t) => tf === "1w" ? Math.floor((t - 345600) / 604800) * 604800 + 345600 : Math.floor(t / TFSEC[tf]) * TFSEC[tf];
const isFut = (key) => /^(sop|tr):/.test(key || "");
const srvPx = (s) => (D?.sop?.rows || []).find((r) => r.symbol === s)?.price;
const nowPx = (s) => LV.p[s] ?? srvPx(s);
const _tv = tvChart;
tvChart = function (wrap, full, o) {
  const p = o && isFut(o.key) && TFSEC[o.tf] ? nowPx(o.live) : null, n = full?.t?.length;
  if (p > 0 && n) { const b = bucket(o.tf, Date.now() / 1000), L = full.t[n - 1], c = full.c[n - 1];
    if (b > L) full = { t: [...full.t, b], o: [...full.o, c], h: [...full.h, Math.max(c, p)], l: [...full.l, Math.min(c, p)], c: [...full.c, p], v: full.v ? [...full.v, 0] : full.v }; }
  _tv(wrap, full, o); setTimeout(fsConnect, 0);
};
const _ck = chartKline;
chartKline = function (sym, k) { if (CHL && sym === CHL.bsym) CHL._k = Date.now(); _ck(sym, k); };
setInterval(() => {
  const c = CHL; if (!c || !isFut(c.key) || !TFSEC[c.tf]) return;
  const live = LV.p[c.bsym] != null, p = nowPx(c.bsym);
  const h = document.querySelector("#sheetbody [data-lp]"); // beri tahu bila angka di judul belum live
  if (h) { let e = document.getElementById("lpnote"); if (!e) { e = document.createElement("span"); e.id = "lpnote"; e.className = "tiny mute"; e.style.marginLeft = "8px"; h.after(e); }
    const t = live ? "" : `per ${wib(D.generated_at)}, belum live`; if (e.textContent !== t) e.textContent = t; }
  if (!(p > 0) || Date.now() - (c._k || 0) < 5000) return; // candle live masuk → tidak perlu bantuan
  const L = c.last, b = bucket(c.tf, Date.now() / 1000) + WIB_S;
  if (b > L.time) chartBar({ time: b, open: L.close, high: Math.max(L.close, p), low: Math.min(L.close, p), close: p });
  else if (L.close !== p) chartBar({ time: L.time, open: L.open, high: Math.max(L.high, p), low: Math.min(L.low, p), close: p });
}, 1000);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") fsConnect(); });
/* Data server: cek status.json (kecil) tiap 20 detik dan saat aplikasi dibuka lagi; data lengkap diambil hanya bila ada yang baru.
   Ditunda selama lembar detail terbuka atau ada isian yang sedang diketik, supaya tidak hilang. */
const UP = { busy: false, pend: false, at: 0 };
const typing = () => { const a = document.activeElement; if (a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) && a.closest("#main")) return true;
  return TAB === "pf" && [...document.querySelectorAll("#main input:not([type=checkbox]),#main textarea")].some((e) => e.value !== e.defaultValue); };
const idle = () => $("#sheet").hidden && !typing();
async function upLoad() { if (UP.busy) return; UP.busy = true; try { await load(PW); UP.pend = false; } catch {} UP.busy = false; }
async function upCheck() {
  if (!D || !PW || document.visibilityState !== "visible" || UP.busy || Date.now() - UP.at < 5000) return; UP.at = Date.now();
  try { const r = await fetch("status.json?t=" + Date.now(), { cache: "no-store" }); if (!r.ok) return; const g = (await r.json()).generated_at;
    if (g && Date.parse(g) > Date.parse(D.generated_at)) { UP.pend = true; if (idle()) upLoad(); } } catch {}
}
setInterval(upCheck, 20000);
setInterval(() => { if (UP.pend && D && PW && idle()) upLoad(); }, 1000);
document.addEventListener("visibilitychange", upCheck); window.addEventListener("focus", upCheck);
/* Label rencana di daftar Futures ("Di zona entry", "Kena SL", …) dihitung ulang tiap detik dari harga live. */
function chips() {
  if (!D || TAB !== "sop" || !$("#sheet").hidden) return;
  document.querySelectorAll("#main .item[data-sop],#main .item[data-tr]").forEach((el) => {
    const s = el.dataset.sop || el.dataset.tr, x = LV.p[s], r = x > 0 && (D.sop?.rows || []).find((q) => q.symbol === s), c = r && el.querySelector('[data-chip],div[style*="font-weight:700"]'); if (!c) return; c.dataset.chip = 1;
    let p = null; if (el.dataset.sop) p = r.plan && planFrom(r.side === "bearish" ? "SHORT" : "LONG", r.plan);
    else { const t = r.tr5, z = t?.area?.zone, q = t?.plan; p = q && z ? (q.tps ? planFrom(t.bias, q) : mkPlan(t.bias, z.lo, z.hi, q.entry, q.sl, q.tp1, q.tp2)) : null; }
    const st = p && planState(p, x); if (st && c.textContent !== st.s) { c.textContent = st.s; c.style.color = st.c; } });
}
setInterval(chips, 1000);
Object.assign(window, { FS, UP });
})();
