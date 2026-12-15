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
const syLocal = () => ({ pf: PF, wl: [...WL], kurs: LS.get("si_kurs") || "", pfv: LS.get("si_pfv") || "aset" });
function syMark() { LS.set("si_sync_t", String(Date.now())); clearTimeout(SY.timer); SY.timer = setTimeout(syPush, 1200); syInd("⏳ menyinkronkan…"); }
async function syPush() {
  if (!PW) return;
  try {
    const t = +LS.get("si_sync_t") || Date.now(), env = JSON.stringify(await encryptJS({ t, ...syLocal() }, PW)), tp = await syTopic(), n = Math.ceil(env.length / 3800);
    for (let i = 0; i < n; i++) { const r = await fetch("https://ntfy.sh/" + tp, { method: "POST", body: `${t}|${i}|${n}|${env.slice(i * 3800, (i + 1) * 3800)}` }); if (!r.ok) throw new Error(r.status); }
    SY.ok = Date.now(); SY.err = 0;
  } catch { SY.err = Date.now(); }
  syInd();
}
function syApply(d, t, merge) {
  SY.applying = true; try {
  let pf = Array.isArray(d.pf) ? d.pf : [], wl = Array.isArray(d.wl) ? d.wl : [];
  if (merge) { const seen = new Set(pf.map((x) => JSON.stringify(x))); pf = pf.concat(PF.filter((x) => !seen.has(JSON.stringify(x)))); wl = [...new Set([...wl, ...WL])]; }
  PF = pf; LS.set("si_pf", JSON.stringify(PF)); WL.clear(); wl.forEach((k) => WL.add(k)); LS.set("si_wl", JSON.stringify([...WL]));
  if (d.kurs != null && (d.kurs || !merge)) LS.set("si_kurs", d.kurs); if (d.pfv) LS.set("si_pfv", d.pfv);
  LS.set("si_sync_t", String(merge ? Date.now() : t)); if (merge) syPush();
  } finally { SY.applying = false; }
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
    const lt = +LS.get("si_sync_t") || 0, hasLocal = PF.length || WL.size; let applied = false;
    SY.remote = cands.length ? cands[0].t : 0;
    for (const c of cands) { if (lt && c.t <= lt && !force) break; try { const d = await decrypt(c.env, PW); syApply(d, c.t, force || (!lt && hasLocal)); applied = true; SY.msg = force ? `Data perangkat lain (${new Date(c.t).toLocaleString("id-ID", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}) digabung.` : ""; break; } catch { SY.bad++; } }
    if (force && !applied) SY.msg = !cands.length ? "Belum ada data dari perangkat lain." : "Data perangkat lain tidak bisa dibuka — pastikan kata sandi dashboard sama persis di semua perangkat.";
    if (!applied && !force && hasLocal && (!lt || !cands.length || lt > cands[0].t)) { if (!lt) LS.set("si_sync_t", String(Date.now())); await syPush(); }
    if (net) { SY.ok = Date.now(); SY.err = 0; } else SY.err = Date.now();
  } finally { SY.busy = false; syInd(); }
}
function syInd(msg) { const el = $("#syst"); if (!el) return;
  el.innerHTML = msg || (SY.err && SY.err >= SY.ok ? '<span class="warn">⚠ sinkron gagal — data tetap tersimpan di perangkat ini, dicoba lagi otomatis</span>' : SY.ok ? `<span class="up">☁ tersinkron</span> <span class="mute">${new Date(SY.ok).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" })}${SY.bad ? " · " + SY.bad + " data tak terbaca" : ""}</span>` : '<span class="mute">☁ menyinkronkan…</span>')
    + ` <button class="chip" id="sy_force" style="padding:2px 8px;font-size:11px">⟳ Ambil dari perangkat lain</button>${SY.msg ? `<div class="tiny" style="margin-top:3px">${SY.msg}</div>` : ""}`;
  const b = $("#sy_force"); if (b) b.onclick = async () => { b.disabled = true; b.textContent = "menarik…"; await syPull(true); }; }
setInterval(() => { if (PW && document.visibilityState === "visible") syPull(); }, 60000);
document.addEventListener("visibilitychange", () => { if (PW && document.visibilityState === "visible") syPull(); });

const SYKEYS = new Set(["si_pf", "si_wl", "si_kurs", "si_pfv"]);
const _set = LS.set; LS.set = function (k, v) { _set.call(LS, k, v); if (SYKEYS.has(k) && !SY.applying) syMark(); };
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
