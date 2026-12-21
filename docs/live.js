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
  return new Set([...s].filter((x) => x && x !== "XAU" && x !== "PAXG" && FS.spot && !FS.spot.has(x)).map((x) => x.toLowerCase() + "usdt@miniTicker")); }
function fsSync() { const ws = FS.ws; if (!ws || ws.readyState !== 1) return; const w = want();
  const add = [...w].filter((x) => !FS.subs.has(x)), del = [...FS.subs].filter((x) => !w.has(x));
  if (add.length) ws.send(JSON.stringify({ method: "SUBSCRIBE", params: add, id: FS.id++ })); if (del.length) ws.send(JSON.stringify({ method: "UNSUBSCRIBE", params: del, id: FS.id++ })); FS.subs = w; }
async function fsConnect() {
  if (!D || !PW || document.visibilityState !== "visible") return; if (!(await spotSet())) return;
  if (!want().size) { if (FS.ws) { try { FS.ws.close(); } catch {} FS.ws = null; } return; }
  if (FS.ws && FS.ws.readyState <= 1) return fsSync();
  let ws; try { ws = new WebSocket("wss://fstream.binance.com/ws"); } catch { return; }
  FS.ws = ws; FS.subs = new Set();
  ws.onopen = () => { FS.retry = 0; fsSync(); };
  ws.onmessage = (ev) => { let d; try { d = JSON.parse(ev.data); } catch { return; } if (d && d.e === "24hrMiniTicker") { LV.wsOk = Math.max(LV.wsOk || 0, Date.now()); lvSet(d.s.replace(/USDT$/, ""), +d.c); } };
  ws.onclose = () => { if (FS.ws === ws) FS.ws = null; };
  ws.onerror = () => { try { ws.close(); } catch {} };
}
setInterval(fsConnect, 4000);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") fsConnect(); });
Object.assign(window, { FS });
})();
