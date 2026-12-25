/* Smart Invest — mesin harga live.
   • Satu harga per koin (LV.p) dipakai bersama oleh judul, daftar, grafik, dan kotak status; digambar serentak ≤ 0,2 detik setelah data masuk.
   • Koin spot: Binance (transaksi real-time untuk koin yang dibuka, 1 detik untuk daftar).
     Koin yang hanya ada di Futures: OKX → Binance Futures → Bybit; yang pertama mengirim data dipakai, pindah otomatis bila putus.
   • Koneksi yang diam (mis. setelah HP terkunci) diputus dan disambung ulang dalam beberapa detik; selama itu harga diambil lewat REST tiap detik.
   • Bila tidak ada bursa yang bisa dihubungi, dipakai harga server terakhir dan ditulis jelas "belum live".
   Dimuat setelah skrip utama index.html (disisipkan cloud/pwa.py saat terbit). */
(() => {
const st = document.createElement("style");
st.textContent = "[data-lp]{border-radius:4px;transition:color .25s}.lp-up{color:var(--up)!important}.lp-dn{color:var(--down)!important}" +
  ".lpf-u{animation:lpfu .9s ease-out}.lpf-d{animation:lpfd .9s ease-out}@keyframes lpfu{0%{background:rgba(34,197,94,.55)}100%{background:transparent}}@keyframes lpfd{0%{background:rgba(240,68,68,.55)}100%{background:transparent}}" +
  ".lp-ar{font-size:.75em;margin-left:2px}";
document.head.appendChild(st);
const dec = (v) => { const a = Math.abs(v); return a >= 10000 ? 1 : a >= 1 ? 2 : a > 0 ? Math.min(12, Math.max(4, 3 - Math.floor(Math.log10(a)))) : 0; };
const fmt = (v) => v == null || isNaN(v) ? "–" : Number(v).toLocaleString("id-ID", { minimumFractionDigits: dec(v), maximumFractionDigits: dec(v) });
const fmtAxis = (v) => Number(v).toLocaleString("id-ID", { maximumFractionDigits: dec(v) });
const TFSEC = { "15m": 900, "30m": 1800, "45m": 2700, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800 };
const bucket = (tf, t) => tf === "1w" ? Math.floor((t - 345600) / 604800) * 604800 + 345600 : Math.floor(t / TFSEC[tf]) * TFSEC[tf];
const J = (x) => JSON.stringify(x), ms = () => Date.now();
const visible = () => document.visibilityState === "visible";
const srvRow = (s) => (D?.sop?.rows || []).find((r) => r.symbol === s);

/* ---- sumber data ---- */
const FUT = ["okx", "bnf", "byb"];
const NET = { spot: null, spotAt: 0, own: {}, ev: {}, at: {}, off: 0, tick: 0, rest: 0, restBusy: false, cg: 0, first: LS.get("si_fsrc") || "okx" };
try { const x = JSON.parse(LS.get("si_spot") || "null"); if (x && x.l?.length > 100) { NET.spot = new Set(x.l); NET.spotAt = x.t; } } catch {}
async function spotLoad() { // daftar koin spot Binance (menentukan sumber tiap koin); disimpan 6 jam
  if (NET.spotBusy || (NET.spot && ms() - NET.spotAt < 6 * 3600e3) || ms() - (NET.spotTry || 0) < 5000) return; NET.spotBusy = true; NET.spotTry = ms();
  try { const j = await (await fetch("https://data-api.binance.vision/api/v3/ticker/price", { cache: "no-store" })).json();
    const l = j.filter((x) => x.symbol.endsWith("USDT") && +x.price > 0).map((x) => x.symbol.slice(0, -4)); if (l.length) { NET.spot = new Set(l); NET.spotAt = ms(); if (l.length > 100) LS.set("si_spot", J({ t: ms(), l })); } } catch {}
  NET.spotBusy = false; step();
}
const futOnly = (s) => !!NET.spot && !NET.spot.has(toB(s));
const order = (s) => { const f = [NET.first, ...FUT.filter((k) => k !== NET.first)]; return !NET.spot ? ["bns", ...f] : NET.spot.has(s) ? ["bns", "okx"] : f; };
const inst = (s) => s + (NET.spot && NET.spot.has(s) ? "-USDT" : "-USDT-SWAP");
const opened = (k) => { const c = CHL; return c && c.live && !$("#sheet").hidden && NET.own[c.bsym] === k ? c.bsym : null; };
const BN_TF = new Set(["15m", "30m", "1h", "4h", "1d", "1w", "1M"]);
const bnStreams = (k) => (need) => { const o = new Set(["btcusdt@miniTicker"]); need.forEach((s) => o.add(s.toLowerCase() + "usdt@miniTicker")); // BTC = denyut tiap detik
  const c = CHL, s = c && c.live && need.has(c.bsym) ? c.bsym.toLowerCase() + "usdt" : null; if (s) { o.add(s + "@aggTrade"); if (BN_TF.has(c.tf)) o.add(s + "@kline_" + c.tf); } return o; };
const bnSend = (add, del) => [add.length && J({ method: "SUBSCRIBE", params: add, id: ms() % 1e9 }), del.length && J({ method: "UNSUBSCRIBE", params: del, id: (ms() + 1) % 1e9 })];
const bnMsg = (k) => (d) => { if (!d.e || !d.s) return; const s = d.s.replace(/USDT$/, "");
  if (d.e === "24hrMiniTicker") tick(k, s, +d.c, d.E); else if (d.e === "aggTrade") tick(k, s, +d.p, d.E);
  else if (d.e === "kline") { bar(k, s, d.k.i, d.k.t / 1000, d.k.o, d.k.h, d.k.l, d.k.c, d.k.v); tick(k, s, +d.k.c, d.E); } };
const okSend = (add, del) => { const f = (op, l) => l.map((x) => J({ op, args: [{ channel: x.split("|")[0], instId: x.split("|")[1] }] })); return [...f("subscribe", add), ...f("unsubscribe", del)]; };
const okSym = (d) => (d.arg?.instId || "").split("-USDT")[0];
const OK_TF = { "15m": "candle15m", "30m": "candle30m", "1h": "candle1H", "4h": "candle4H", "1d": "candle1Dutc", "1w": "candle1Wutc" };
const BY_TF = { "15m": "15", "30m": "30", "1h": "60", "4h": "240", "1d": "D", "1w": "W" };
const mk = (o) => ({ ws: null, subs: new Set(), at: {}, got: {}, last: 0, born: 0, next: 0, fail: 0, ping: 0, ...o });
const SRC = {
  bns: mk({ url: "wss://data-stream.binance.vision/ws", quiet: 4000, streams: bnStreams("bns"), send: bnSend, msg: bnMsg("bns") }),
  bnf: mk({ url: "wss://fstream.binance.com/market/ws", quiet: 5000, streams: bnStreams("bnf"), send: bnSend, msg: bnMsg("bnf") }),
  okx: mk({ url: "wss://ws.okx.com:8443/ws/v5/public", quiet: 9000, beat: "ping", streams: (n) => new Set([...n].map((s) => "tickers|" + inst(s))), send: okSend,
    msg: (d) => { const x = d.data?.[0]; if (d.arg?.channel === "tickers" && x) tick("okx", okSym(d), +x.last, +x.ts); } }),
  okb: mk({ url: "wss://ws.okx.com:8443/ws/v5/business", quiet: 9000, beat: "ping", streams: (n) => new Set([...n].map((s) => OK_TF[CHL?.tf] + "|" + inst(s))), send: okSend, // candle koin yang dibuka
    msg: (d) => { const x = d.data?.[0], tf = Object.keys(OK_TF).find((t) => OK_TF[t] === d.arg?.channel); if (x && tf) bar("okx", okSym(d), tf, x[0] / 1000, x[1], x[2], x[3], x[4], x[5]); } }),
  byb: mk({ url: "wss://stream.bybit.com/v5/public/linear", quiet: 9000, beat: '{"op":"ping"}',
    streams: (n) => { const o = new Set([...n].map((s) => `tickers.${s}USDT`)), c = CHL; if (c && c.live && n.has(c.bsym) && BY_TF[c.tf]) o.add(`kline.${BY_TF[c.tf]}.${c.bsym}USDT`); return o; },
    send: (add, del) => [...add.map((x) => J({ op: "subscribe", args: [x] })), ...del.map((x) => J({ op: "unsubscribe", args: [x] }))],
    msg: (d) => { const [a, b, c] = (d.topic || "").split("."); if (a === "tickers") { if (d.data?.lastPrice) tick("byb", b.replace(/USDT$/, ""), +d.data.lastPrice, d.ts); }
      else if (a === "kline") { const x = d.data?.[0], tf = Object.keys(BY_TF).find((t) => BY_TF[t] === b); if (x) bar("byb", c.replace(/USDT$/, ""), tf, x.start / 1000, x.open, x.high, x.low, x.close, x.volume); } } }),
};
const alive = (k) => { const S = SRC[k]; return !!S.ws && S.ws.readyState === 1 && ms() - S.last < S.quiet; };
const serving = (k, s) => !!SRC[k] && alive(k) && !!SRC[k].got[s];
function kill(k, bad) { const S = SRC[k], w = S.ws; S.ws = null; S.subs = new Set(); S.at = {}; S.got = {}; if (bad) { S.fail++; S.next = ms() + Math.min(20000, 400 * 2 ** Math.min(S.fail, 6)); }
  if (w) { w.onopen = w.onmessage = w.onclose = w.onerror = null; try { w.close(); } catch {} } if (k === "bns") LV.ws = null; }
function connect(k) {
  const S = SRC[k]; if (S.ws || ms() < S.next) return; let w;
  try { w = new WebSocket(S.url); } catch { S.fail++; S.next = ms() + 20000; S.born = S.born || 1; return; }
  S.ws = w; S.born = S.last = ms(); if (k === "bns") LV.ws = w;
  w.onopen = () => { S.last = ms(); S.fail = 0; step(); };
  w.onmessage = (e) => { S.last = ms(); if (k === "bns") LV.wsOk = S.last; if (e.data === "pong") return; let d; try { d = JSON.parse(e.data); } catch { return; } if (d) S.msg(d); };
  w.onclose = () => { if (S.ws === w) { kill(k, true); setTimeout(step, 450); } };
  w.onerror = () => {};
}
function sync(k, need) {
  const S = SRC[k]; if (!S.ws || S.ws.readyState !== 1) return;
  let w = S.streams(need); if (k === "okx" && S.subs.size < 80) w = new Set([...w, ...S.subs]); // OKX membatasi jumlah permintaan per jam: langganan lama dibiarkan
  const add = [...w].filter((x) => !S.subs.has(x)), del = [...S.subs].filter((x) => !w.has(x));
  need.forEach((s) => { S.at[s] ||= ms(); }); Object.keys(S.at).forEach((s) => { if (!need.has(s)) { delete S.at[s]; delete S.got[s]; } });
  if (add.length || del.length) S.send(add, del).filter(Boolean).forEach((m) => S.ws.send(m));
  S.subs = w;
}
/* ---- tiap detik: pilih sumber, sambungkan, periksa kesehatan koneksi ---- */
function step() {
  if (!D || !PW || !visible()) return; spotLoad(); const t = ms(); NET.t0 ||= t;
  for (const k in SRC) { const S = SRC[k]; if (!S.ws) continue;
    if (S.ws.readyState === 0 && t - S.born > 6000) kill(k, true);
    else if (S.ws.readyState === 1) { if (t - S.last > S.quiet) { kill(k); S.fail = 1; S.next = 0; } else if (S.beat && t - S.last > 3500 && t - S.ping > 3500) { S.ping = t; S.ws.send(S.beat); } } }
  const W = new Set(lvWanted().map(toB)); if (CHL && CHL.live && CHL.bsym) W.add(CHL.bsym);
  const need = Object.fromEntries(Object.keys(SRC).map((k) => [k, new Set()]));
  for (const s of W) for (const k of order(s)) { const S = SRC[k]; need[k].add(s); if (serving(k, s)) break;
    if (!S.born || (S.ws && S.ws.readyState === 0 && S.fail === 0) || (S.ws && S.ws.readyState === 1 && t - (S.at[s] || t) < 3000)) break; } // beri waktu dulu, baru coba sumber berikutnya
  const o = opened("okx"); if (o && OK_TF[CHL.tf]) need.okb.add(o);
  for (const k in SRC) { const S = SRC[k]; if (need[k].size || k === "bns") { S.idle = 0; connect(k); sync(k, need[k]); } else if (S.ws) { S.idle ||= t; if (t - S.idle > 30000) { kill(k); S.fail = 0; } } }
  // tidak ada aliran untuk koin ini → harga server terakhir (bila lebih baru), supaya judul & grafik tetap sama
  const g = Date.parse(D.sop?.generated_at || 0) || 0;
  for (const s of W) if (futOnly(s) && !serving(NET.own[s], s)) { const r = srvRow(s); if (r && r.price > 0 && g > (NET.ev[s] || 0)) { NET.own[s] = "srv"; NET.ev[s] = g; setPx(s, r.price); } }
  if (t - Math.max(LV.wsOk || 0, NET.t0) > 2500) restPoll([...W].filter((s) => !futOnly(s)));
  note();
}
async function restPoll(l) { // cadangan saat aliran Binance putus: harga lewat REST tiap detik
  if (!l.length || NET.restBusy || ms() < NET.rest) return; NET.restBusy = true;
  try { const g = await Promise.race([lvBinance(l), new Promise((_, no) => setTimeout(() => no(new Error("lama")), 4000))]); const t = ms() + NET.off; for (const [s, p] of Object.entries(g)) if (ms() - (NET.at[s] || 0) > 2000) { NET.own[s] = "rest"; NET.ev[s] = t; NET.tick = ms(); setPx(s, p); } NET.rest = ms() + 900; } catch { NET.rest = ms() + 5000; }
  NET.restBusy = false;
}
/* ---- data masuk ---- */
function mine(k, s) { const o = NET.own[s]; if (o === k) return true; const r = order(s); if (serving(o, s) && r.indexOf(o) < r.indexOf(k)) return false; NET.own[s] = k; return true; }
function sane(k, s, p) { if (k === "bns") return true; const r = srvRow(s); return !(r && r.price > 0) || (p / r.price < 1.6 && p / r.price > 0.6); } // beda satuan kontrak / koin lain bernama sama
function tick(k, s, p, ev) {
  if (!(p > 0) || !sane(k, s, p)) return; SRC[k].got[s] = true; if (!mine(k, s)) return;
  if (ev) { if (ev < (NET.ev[s] || 0) && NET.src?.[s] === k) return; NET.off = ev - ms(); }
  (NET.src ||= {})[s] = k; NET.ev[s] = ev || ms(); NET.at[s] = NET.tick = ms(); setPx(s, p);
  if (k !== "bns" && futOnly(s) && NET.first !== k && !alive(NET.first)) { NET.first = k; LS.set("si_fsrc", k); } // ingat bursa yang bisa dihubungi
}
function bar(k, s, tf, t, o, h, l, c, v) { const C0 = CHL; if (!C0 || !C0.live || s !== C0.bsym || tf !== C0.tf || C0.bsym === "PAXG" || !mine(k, s)) return; if (!sane(k, s, +c)) return;
  C0._b = { time: t + WIB_S, open: +o, high: +h, low: +l, close: +c, v: +v }; if (C0._p == null) C0._p = +c; paint(); }
function setPx(s, p) { lvSet(s, p); paint(); }
/* ---- gambar: judul, daftar, dan grafik sekaligus ---- */
let paintT = 0, paintAt = 0;
function paint() { if (paintT) return; paintT = setTimeout(() => { paintT = 0; paintAt = ms(); LV.dirty = false; chartPaint(); paintPx(); chips(); note(); }, Math.max(0, 200 - (ms() - paintAt))); }
function paintPx() {
  const ch = [];
  document.querySelectorAll("[data-lp]").forEach((el) => {
    const p = LV.p[el.dataset.lp]; if (p == null) return; const t = fmt(p); if (el.textContent !== t) el.textContent = t;
    const prev = el._lpv; if (prev != null && p !== prev) { const up = p > prev; el.classList.remove("fu", "fd", "lpf-u", "lpf-d"); el.classList.toggle("lp-up", up); el.classList.toggle("lp-dn", !up); ch.push([el, up]); }
    el._lpv = p; });
  if (ch.length) { void document.body.offsetWidth; ch.forEach(([el, up]) => el.classList.add(up ? "lpf-u" : "lpf-d")); }
}
const goldShut = () => { const d = new Date(ms() + NET.off), w = d.getUTCDay(), h = d.getUTCHours(); return w === 6 || (w === 0 && h < 23) || (w === 5 && h >= 22) || h === 22; };
const canRoll = (c) => !!TFSEC[c.tf] && !(c.bsym === "PAXG" && !c.kline && goldShut());
function chartPaint() {
  const c = CHL; if (!c || !c.live) return; let b = { time: c.last.time, open: c.last.open, high: c.last.high, low: c.last.low, close: c.last.close }; const B = c._b;
  if (B && B.time >= b.time) b = { time: B.time, open: B.open, high: B.high, low: B.low, close: B.close };
  const p = c._p; if (p > 0) {
    const t = canRoll(c) ? bucket(c.tf, (ms() + NET.off) / 1000) + WIB_S : 0;
    if (t > b.time) b = { time: t, open: b.close, high: Math.max(b.close, p), low: Math.min(b.close, p), close: p };
    else b = { ...b, high: Math.max(b.high, p), low: Math.min(b.low, p), close: p }; }
  const L = c.last; if (b.time === L.time && b.close === L.close && b.high === L.high && b.low === L.low && b.open === L.open) return;
  if (b.time > L.time && c.full) { const F = c.full, n = F.c.length - 1; if (c.T[n] === L.time) { F.o[n] = L.open; F.h[n] = L.high; F.l[n] = L.low; F.c[n] = L.close; } // candle lama selesai
    F.t.push(b.time - WIB_S); F.o.push(b.open); F.h.push(b.high); F.l.push(b.low); F.c.push(b.close); if (F.v) F.v.push(0); c.T.push(b.time); c._ind = null; }
  chartBar(b);
  if (c.vs && B && B.time === b.time) c.vs.update({ time: b.time, value: B.v, color: b.close >= b.open ? "rgba(34,197,94,.35)" : "rgba(240,68,68,.35)" });
}
chartTick = function (sym, price) { const c = CHL; if (!c || sym !== c.bsym) return; const g = sym === "PAXG" && !c.kline ? goldBasis(price) : 1; if (g) c._p = price * g; };
chartKline = function () {};
const _tv = tvChart;
tvChart = function (wrap, full, o) {
  const isL = o && o.live && full?.t?.length, key = isL ? (o.live === "PAXG" && !o.kline ? "XAU" : o.live) : null;
  if (isL) { full = Object.fromEntries(["t", "o", "h", "l", "c", "v"].filter((k) => full[k]).map((k) => [k, full[k].slice()])); // salinan: candle berjalan ditambahkan di sini
    const p = LV.p[key] ?? srvRow(o.live)?.price, n = full.t.length - 1;
    if (p > 0 && canRoll({ tf: o.tf, bsym: o.live, kline: o.kline })) { const b = bucket(o.tf, (ms() + NET.off) / 1000), c = full.c[n];
      if (b > full.t[n]) { full.t.push(b); full.o.push(c); full.h.push(Math.max(c, p)); full.l.push(Math.min(c, p)); full.c.push(p); if (full.v) full.v.push(0); } } }
  _tv(wrap, full, o); const c = CHL; if (!isL || !c || c.key !== o.key) return;
  if (LV.p[key] > 0) c._p = LV.p[key];
  try { const d = dec(c.last.close); c.chart.applyOptions({ localization: { locale: "id-ID", priceFormatter: fmtAxis } }); c.cs.applyOptions({ priceFormat: { type: "price", precision: d, minMove: Math.pow(10, -d) } });
    const leg = $("#tvleg"), tm = (t) => new Date((t - WIB_S) * 1000).toLocaleString("id-ID", { day: "2-digit", month: "short", ...(o.intraday ? { hour: "2-digit", minute: "2-digit" } : { year: "2-digit" }), timeZone: "Asia/Jakarta" });
    const lg = (b) => { if (b && leg) leg.innerHTML = `<span class="mute">${tm(b.time)}</span> O <b>${fmt(b.open)}</b> H <b>${fmt(b.high)}</b> L <b>${fmt(b.low)}</b> C <b class="${b.close >= b.open ? "up" : "down"}">${fmt(b.close)}</b>`; };
    c.legend = lg; c.chart.subscribeCrosshairMove((q) => lg((q && q.time != null ? q.seriesData.get(c.cs) : null) || c.last)); lg(c.last); } catch {}
  chartPaint(); paintPx(); setTimeout(step, 0);
};
const _rd = render; render = function () { const x = _rd.apply(this, arguments); if (D) { paintPx(); chips(); setTimeout(step, 0); } return x; }; // halaman baru langsung memakai harga live
/* candle koin khusus Futures langsung dari OKX (sampai detik ini); bila tidak bisa, grafik memakai candle server */
const _gb = getBars; let okTry = 0;
getBars = async function (sym, tf) {
  if (!futOnly(sym)) { const d = await _gb(sym, tf), b = toB(sym), n = d?.c?.length; if (n && sym !== "XAU" && LV.p[b] == null) { NET.own[b] = "rest"; NET.ev[b] = ms(); setPx(b, d.c[n - 1]); } return d; } // belum ada harga live: pakai candle terbaru
  const iv = OK_TF[tf]; if (!iv || ms() < okTry) throw new Error("Pakai candle server.");
  try { const r = await fetch(`https://www.okx.com/api/v5/market/candles?instId=${sym}-USDT-SWAP&bar=${iv.slice(6)}&limit=300`, { cache: "no-store", signal: AbortSignal.timeout(4000) }); const x = (await r.json()).data || []; if (x.length < 30) throw new Error("kosong");
    x.reverse(); const f = (i) => x.map((k) => +k[i]); if (LV.p[sym] == null) { NET.own[sym] = "rest"; NET.ev[sym] = ms(); setPx(sym, +x[x.length - 1][4]); } return { t: x.map((k) => Math.floor(k[0] / 1000)), o: f(1), h: f(2), l: f(3), c: f(4), v: f(5) }; } catch (e) { if (e.message !== "kosong") okTry = ms() + 300000; throw e; }
};
/* ---- keterangan status ---- */
const isLive = (s) => NET.own[s] === "rest" ? ms() - NET.tick < 5000 : serving(NET.own[s], s);
function note() {
  const c = CHL, h = document.querySelector("#sheetbody [data-lp]");
  if (h) { const s = toB(h.dataset.lp); let e = document.getElementById("lpnote"); if (!e) { e = document.createElement("span"); e.id = "lpnote"; e.className = "tiny"; e.style.marginLeft = "8px"; h.after(e); }
    const t = isLive(s) ? '<span class="up">● live</span>' : NET.own[s] === "srv" ? `<span class="warn">per ${wib(D.sop?.generated_at)}, belum live</span>` : '<span class="mute">menyambung…</span>'; if (e._t !== t) { e._t = t; e.innerHTML = t; } }
}
liveApply = function () { // pewaktu 1 detik bawaan: portofolio & indikator; angka harga digambar oleh paint()
  if (TAB === "pf") pfUpdate(); paintPx(); chips(); const ind = $("#live"); if (!ind) return; const a = (ms() - NET.tick) / 1000;
  const x = !NET.tick ? "" : a < 4 ? '<span class="up" data-info="live">● live</span>' : `<span class="warn" data-info="live">● ${a < 120 ? nf(a, 0) + " dtk" : nf(a / 60, 0) + " mnt"}</span>`; if (ind.innerHTML !== x) ind.innerHTML = x;
};
lvConnect = step; lvSync = () => {};
liveTick = async function () { step(); // CoinGecko hanya untuk koin yang tidak punya sumber lain
  if (!D || !visible() || ms() - NET.cg < 30000) return; const m = lvWanted().filter((s) => s !== "XAU" && LV.p[s] == null && !srvRow(s)); if (!m.length) return; NET.cg = ms();
  try { for (const [s, p] of Object.entries(await lvGecko(m))) if (LV.p[s] == null) setPx(s, p); } catch {} };
setInterval(step, 1000);
const wake = () => { if (!visible()) return; for (const k in SRC) { const S = SRC[k]; S.next = 0; if (S.ws && ms() - S.last > 2500) { kill(k); S.fail = 0; } } NET.rest = 0; okTry = 0; step(); };
document.addEventListener("visibilitychange", wake); window.addEventListener("online", wake); window.addEventListener("focus", wake); window.addEventListener("pageshow", wake);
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
  document.querySelectorAll("#main .item[data-sop],#main .item[data-tr],#main .item[data-bk]").forEach((el) => {
    const s = el.dataset.sop || el.dataset.tr || el.dataset.bk, x = LV.p[s], r = x > 0 && (D.sop?.rows || []).find((q) => q.symbol === s), c = r && el.querySelector('[data-chip],div[style*="font-weight:700"]'); if (!c) return; c.dataset.chip = 1;
    let p = null; if (el.dataset.bk) p = r.brk?.plan && planFrom(r.brk.side, r.brk.plan); else if (el.dataset.sop) p = r.plan && planFrom(r.side === "bearish" ? "SHORT" : "LONG", r.plan);
    else { const t = r.tr5, z = t?.area?.zone, q = t?.plan; p = q && z ? (q.tps ? planFrom(t.bias, q) : mkPlan(t.bias, z.lo, z.hi, q.entry, q.sl, q.tp1, q.tp2)) : null; }
    const st = p && planState(p, x); if (st && c.textContent !== st.s) { c.textContent = st.s; c.style.color = st.c; } });
}
INFO.live = ["Harga live", "Harga <b>kripto</b> bergerak begitu ada transaksi di bursa (koin yang dibuka) atau tiap detik (daftar), dan angka di judul selalu sama dengan candle terakhir di grafik.<br><br>Sumber: Binance; untuk koin yang hanya ada di Futures: OKX, lalu Binance Futures, lalu Bybit. Bila koneksi putus, disambung ulang otomatis.<br><br><b>● live</b> = harga terbaru. <b>● N dtk</b> = data terakhir masuk N detik lalu. <b>belum live</b> = bursa tidak bisa dihubungi, jadi dipakai harga server.<br><br>Emas mengikuti PAXG (token emas) yang disesuaikan ke harga XAU. Saham IDX & AS memakai data tertunda dari Yahoo, jadi tidak live."];
Object.assign(window, { NET, SRC, UP });
})();
