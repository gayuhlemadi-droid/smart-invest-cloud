/* Smart Invest — sinkron antar perangkat (laptop, HP) untuk portofolio, ⭐ watchlist & kurs.
   Data dienkripsi di perangkat dengan kata sandi dashboard (AES-256-GCM, PBKDF2 310 ribu) lalu dititipkan ke topik
   rahasia ntfy.sh (nama topik = hash kata sandi); server (cloud/sync.py → sync.enc) mengarsipkan versi terbaru yang valid.
   File ini dimuat setelah skrip utama index.html (disisipkan cloud/pwa.py saat terbit) dan membungkus fungsinya. */
(() => {
/* ---------- Sinkron antar perangkat: portofolio, ⭐ watchlist, kurs (terenkripsi dengan kata sandi dashboard, lewat ntfy.sh + arsip sync.enc) ---------- */
const SY = { topic: null, timer: null, busy: false, ok: 0, err: 0, remote: 0, bad: 0, msg: "" };
async function syTopic() { if (SY.topic) return SY.topic; const h = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(PW + ":sync"))); return (SY.topic = "si-" + [...h].map((x) => x.toString(16).padStart(2, "0")).join("").slice(0, 32)); }
async function encryptJS(obj, pw) {
  const salt = crypto.getRandomValues(new Uint8Array(16)), iv = crypto.getRandomValues(new Uint8Array(12)), ITER = 310000;
  let raw = new TextEncoder().encode(JSON.stringify(obj)), gz = typeof CompressionStream !== "undefined";
  if (gz) raw = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream("gzip"))).arrayBuffer());
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({ name: "PBKDF2", salt, iterations: ITER, hash: "SHA-256" }, base, { name: "AES-GCM", length: 256 }, false, ["encrypt"]);
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, raw));
  const e64 = (u) => { let s = ""; for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode(...u.subarray(i, i + 8192)); return btoa(s); };
  return { v: 1, kdf: "PBKDF2-SHA256", iter: ITER, gzip: gz, salt: e64(salt), iv: e64(iv), ct: e64(ct) };
}
/* Penggabungan per item (LWW-element-set): setiap posisi portofolio / ⭐ punya waktu tambah & waktu hapus.
   Dua perangkat yang mengubah data berbeda tidak saling menimpa — hasilnya gabungan, dan penghapusan tetap terbawa. */
const SYKEYS = new Set(["si_pf", "si_wl", "si_kurs", "si_pfv"]);
const _set = LS.set;
const arr = (v) => { try { const a = JSON.parse(v || "[]"); return Array.isArray(a) ? a : []; } catch { return []; } };
const kOf = (s, x) => (s === "pf" ? JSON.stringify(x) : String(x));
let META = (() => { try { return JSON.parse(LS.get("si_sync_meta") || "{}") || {}; } catch { return {}; } })();
META.pf ||= {}; META.wl ||= {}; META.kt ||= 0;
for (const x of PF) META.pf[kOf("pf", x)] ||= [1, 0];
for (const k of WL) META.wl[k] ||= [1, 0];
const saveMeta = () => _set.call(LS, "si_sync_meta", JSON.stringify(META));
saveMeta();
const alive = (s) => Object.keys(META[s]).filter((k) => META[s][k][0] > META[s][k][1]);
const syLocal = () => ({ pf: PF, wl: [...WL], kurs: LS.get("si_kurs") || "", pfv: LS.get("si_pfv") || "aset", meta: META });
function syMark() { LS.set("si_sync_t", String(Date.now())); clearTimeout(SY.timer); SY.timer = setTimeout(syPush, 1200); syInd("⏳ menyinkronkan…"); }
async function syPush() {
  if (!PW) return;
  try {
    const t = Date.now(), env = JSON.stringify(await encryptJS({ t, ...syLocal() }, PW)), tp = await syTopic(), n = Math.ceil(env.length / 3800);
    for (let i = 0; i < n; i++) { const r = await fetch("https://ntfy.sh/" + tp, { method: "POST", body: `${t}|${i}|${n}|${env.slice(i * 3800, (i + 1) * 3800)}` }); if (!r.ok) throw new Error(r.status); }
    SY.ok = Date.now(); SY.err = 0; SY.pushed = t;
  } catch { SY.err = Date.now(); }
  syInd();
}
function syNorm(d, t) { // payload lama (tanpa meta) → semua itemnya dianggap ditambah pada waktu t
  if (d.meta && d.meta.pf) return { pf: d.meta.pf || {}, wl: d.meta.wl || {}, kt: d.meta.kt || 0 };
  const m = { pf: {}, wl: {}, kt: t };
  (Array.isArray(d.pf) ? d.pf : []).forEach((x) => (m.pf[kOf("pf", x)] = [t, 0]));
  (Array.isArray(d.wl) ? d.wl : []).forEach((k) => (m.wl[k] = [t, 0]));
  return m;
}
function syMerge(d, t) {
  const R = syNorm(d, t); let ch = false;
  for (const s of ["pf", "wl"]) for (const [k, v] of Object.entries(R[s])) {
    const o = META[s][k] || [0, 0], n = [Math.max(o[0], +v[0] || 0), Math.max(o[1], +v[1] || 0)];
    if (n[0] !== o[0] || n[1] !== o[1]) { META[s][k] = n; ch = true; } }
  if ((R.kt || 0) > (META.kt || 0)) { META.kt = R.kt; SY.applying = true; try { if (d.kurs != null) LS.set("si_kurs", d.kurs); if (d.pfv) LS.set("si_pfv", d.pfv); } finally { SY.applying = false; } ch = true; }
  return { ch, R };
}
function syAhead(R) { // apakah perangkat ini punya sesuatu yang belum ada di data jarak jauh
  for (const s of ["pf", "wl"]) for (const [k, v] of Object.entries(META[s])) { const o = R[s][k]; if (!o || v[0] > o[0] || v[1] > o[1]) return true; }
  return (META.kt || 0) > (R.kt || 0);
}
function syRebuild() {
  const pfk = new Set(alive("pf")), keep = PF.filter((x) => pfk.has(kOf("pf", x))), have = new Set(keep.map((x) => kOf("pf", x)));
  const add = [...pfk].filter((k) => !have.has(k)).sort((a, b) => META.pf[a][0] - META.pf[b][0]).map((k) => { try { return JSON.parse(k); } catch { return null; } }).filter(Boolean);
  SY.applying = true;
  try { PF = keep.concat(add); LS.set("si_pf", JSON.stringify(PF)); WL.clear(); alive("wl").forEach((k) => WL.add(k)); LS.set("si_wl", JSON.stringify([...WL])); saveMeta(); }
  finally { SY.applying = false; }
  if ($("#sheet").hidden) render();
}
async function syPull(force) {
  if (!PW || SY.busy) return; SY.busy = true; SY.bad = 0;
  try {
    const cands = [];
    try { const r = await fetch("sync.enc?t=" + Date.now(), { cache: "no-store" }); if (r.ok) { const j = await r.json(); if (j && j.env) cands.push({ t: +j.t, env: j.env }); } } catch {}
    let net = false;
    try { const txt = await (await fetch(`https://ntfy.sh/${await syTopic()}/json?poll=1&since=all`)).text(); net = true; const parts = {};
      for (const line of txt.split("\n")) { let m; try { m = JSON.parse(line); } catch { continue; } if (m.event !== "message" || typeof m.message !== "string") continue;
        const a = m.message.split("|"); if (a.length < 4) continue; (parts[a[0]] ||= { n: +a[2], c: {} }).c[+a[1]] = a.slice(3).join("|"); }
      for (const [t, p] of Object.entries(parts)) if (Object.keys(p.c).length === p.n) { try { cands.push({ t: +t, env: JSON.parse(Array.from({ length: p.n }, (_, k) => p.c[k]).join("")) }); } catch {} } } catch {}
    cands.sort((a, b) => b.t - a.t);
    const seen = new Set(), use = cands.filter((c) => !seen.has(c.t) && seen.add(c.t)).slice(0, force ? 12 : 4);
    let ch = false, newest = null, ok = 0;
    for (const c of use) { if (!force && c.t <= (SY.merged || 0) && c.t !== use[0].t) break;
      try { const d = await decrypt(c.env, PW); const r = syMerge(d, c.t); ch = ch || r.ch; if (!newest) newest = r.R; ok++; } catch { SY.bad++; } }
    if (ok) SY.merged = use[0].t;
    if (ch) syRebuild();
    SY.remote = use.length ? use[0].t : 0;
    const hasLocal = alive("pf").length || alive("wl").length;
    if ((newest ? syAhead(newest) : hasLocal && !SY.bad) && SY.pushed !== -1) await syPush();
    if (force) SY.msg = ok ? (ch ? "Data perangkat lain digabung." : "Sudah sama dengan perangkat lain.") : !cands.length ? "Belum ada data dari perangkat lain — buka dashboard di perangkat yang berisi portofolio agar datanya terkirim." : "Data perangkat lain tidak bisa dibuka — pastikan kata sandi dashboard sama persis di semua perangkat.";
    if (net) { SY.ok = Date.now(); SY.err = 0; } else SY.err = Date.now();
  } finally { SY.busy = false; syInd(); }
}
function syInd(msg) { const el = $("#syst"); if (!el) return;
  el.innerHTML = msg || (SY.err && SY.err >= SY.ok ? '<span class="warn">⚠ sinkron gagal — data tetap tersimpan di perangkat ini, dicoba lagi otomatis</span>' : SY.ok ? `<span class="up">☁ tersinkron</span> <span class="mute">${new Date(SY.ok).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" })}${SY.bad ? " · " + SY.bad + " data tak terbaca" : ""}</span>` : '<span class="mute">☁ menyinkronkan…</span>')
    + ` <button class="chip" id="sy_force" style="padding:2px 8px;font-size:11px">⟳ Ambil dari perangkat lain</button>${SY.msg ? `<div class="tiny" style="margin-top:3px">${SY.msg}</div>` : ""}`;
  const b = $("#sy_force"); if (b) b.onclick = async () => { b.disabled = true; b.textContent = "menarik…"; await syPull(true); }; }
setInterval(() => { if (PW && document.visibilityState === "visible") syPull(); }, 60000);
document.addEventListener("visibilitychange", () => { if (PW && document.visibilityState === "visible") syPull(); });

LS.set = function (k, v) {
  if (!SY.applying && (k === "si_pf" || k === "si_wl")) { // catat item yang ditambah / dihapus di perangkat ini
    const s = k === "si_pf" ? "pf" : "wl", now = Date.now();
    const before = new Set(arr(LS.get(k)).map((x) => kOf(s, x))), after = new Set(arr(v).map((x) => kOf(s, x)));
    for (const a of after) if (!before.has(a) || !(META[s][a] && META[s][a][0] > META[s][a][1])) META[s][a] = [now, (META[s][a] || [0, 0])[1]];
    for (const b of before) if (!after.has(b)) META[s][b] = [(META[s][b] || [1, 0])[0], now];
    saveMeta();
  }
  if (!SY.applying && (k === "si_kurs" || k === "si_pfv")) { META.kt = Date.now(); saveMeta(); }
  _set.call(LS, k, v); if (SYKEYS.has(k) && !SY.applying) syMark();
};
const _load = load; load = async function (pw) { const r = await _load(pw); syPull(); return r; };
const _pfPage = pfPage; pfPage = function () {
  return _pfPage().replace(/(data-info="pf"[^>]*>i<\/span>)<\/h2>/, '$1</h2><span id="syst" class="tiny" style="margin-right:auto;margin-left:8px"></span>')
    .replace(/Data portofolio hanya tersimpan[^<]*/, "Portofolio, ⭐ watchlist, dan kurs tersinkron otomatis antar perangkat (laptop &amp; HP) — dienkripsi dengan kata sandi dashboard sebelum dikirim, jadi server tidak bisa membaca isinya. Ekspor/Impor tetap bisa dipakai untuk cadangan.");
};
const _pfBind = pfBind; pfBind = function () { _pfBind(); if (TAB === "pf") syInd(); };
if (INFO.pf) INFO.pf[1] = INFO.pf[1].replace(/Data hanya tersimpan di perangkat ini[^.]*\./, "Data <b>tersinkron otomatis</b> antar perangkat yang memakai kata sandi dashboard yang sama (laptop, HP): dienkripsi di perangkat lalu dititipkan lewat layanan ntfy.sh dan arsip dashboard — keduanya hanya melihat data acak. Bila dua perangkat mengubah bersamaan, perubahan terakhir yang dipakai.");
Object.assign(window, { syPull, syPush, SY });
if (D && PW) { syPull(); if (TAB === "pf") render(); }
})();
