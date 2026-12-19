"""Arsip sinkron antar perangkat (portofolio, ⭐ watchlist, kurs) untuk dashboard.

Perangkat (laptop/HP) mengenkripsi datanya dengan kata sandi dashboard lalu mengirimnya ke topik rahasia ntfy.sh
(nama topik = hash kata sandi, lihat docs/sync.js). ntfy hanya menyimpan pesan ±12 jam, jadi tiap siklus versi terbaru
yang valid (bisa didekripsi dengan DASH_PASSWORD) diterbitkan sebagai out/sync.enc. Versi sebelumnya diambil dari branch
site (FETCH_HEAD) sehingga arsip tetap ada walau tidak ada perubahan. Tanpa DASH_PASSWORD (mis. langkah terbit GitHub
Actions) arsip lama hanya diteruskan. Dipanggil oleh cloud/pwa.py.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import subprocess
import urllib.request
from pathlib import Path


def _decrypt(env: dict, pw: str):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv, ct = (base64.b64decode(env[k]) for k in ("salt", "iv", "ct"))
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=int(env.get("iter", 310000))).derive(pw.encode())
    raw = AESGCM(key).decrypt(iv, ct, None)
    return json.loads(gzip.decompress(raw) if env.get("gzip") else raw)


LOCAL = Path(__file__).resolve().parent.parent / ".cache" / "sync.enc"  # salinan di VPS (tidak ikut git reset)
SITE = "https://raw.githubusercontent.com/gayuhlemadi-droid/smart-invest-cloud/site/sync.enc"


def _previous() -> dict | None:
    """Arsip terakhir: branch site (FETCH_HEAD) → salinan lokal VPS → unduh langsung dari branch site.
    Ambil yang paling baru, supaya arsip tidak pernah hilang hanya karena satu langkah git fetch gagal."""
    found = []
    try:
        found.append(json.loads(subprocess.run(["git", "show", "FETCH_HEAD:sync.enc"], capture_output=True, check=True, timeout=30).stdout))
    except Exception:  # noqa: BLE001
        pass
    try:
        found.append(json.loads(LOCAL.read_text()))
    except Exception:  # noqa: BLE001
        pass
    if not found:
        try:
            with urllib.request.urlopen(urllib.request.Request(SITE, headers={"User-Agent": "smart-invest"}), timeout=20) as r:
                found.append(json.loads(r.read()))
        except Exception:  # noqa: BLE001
            pass
    found = [d for d in found if isinstance(d, dict) and d.get("env")]
    return max(found, key=lambda d: int(d.get("t", 0))) if found else None


def _latest(pw: str, after: int) -> dict | None:
    topic = "si-" + hashlib.sha256((pw + ":sync").encode()).hexdigest()[:32]
    req = urllib.request.Request(f"https://ntfy.sh/{topic}/json?poll=1&since=all", headers={"User-Agent": "smart-invest"})
    with urllib.request.urlopen(req, timeout=20) as r:
        text = r.read().decode()
    parts: dict = {}
    for line in text.splitlines():
        try:
            m = json.loads(line)
            if m.get("event") != "message":
                continue
            t, i, n, chunk = m["message"].split("|", 3)
            parts.setdefault(int(t), {"n": int(n), "c": {}})["c"][int(i)] = chunk
        except Exception:  # noqa: BLE001
            continue
    for t in sorted(parts, reverse=True):
        if t <= after:
            break
        p = parts[t]
        if len(p["c"]) != p["n"]:
            continue
        try:
            env = json.loads("".join(p["c"][k] for k in range(p["n"])))
            _decrypt(env, pw)  # hanya data dari pemilik kata sandi
        except Exception:  # noqa: BLE001
            continue
        return {"t": t, "env": env}
    return None


def archive(out: Path) -> str:
    prev = _previous()
    best, note = prev, "arsip lama" if prev else "kosong"
    pw = os.getenv("DASH_PASSWORD", "").strip()
    if pw:
        try:
            new = _latest(pw, int(prev["t"]) if prev else 0)
            if new:
                best, note = new, "diperbarui"
        except Exception as e:  # noqa: BLE001
            note += f" (ntfy: {type(e).__name__})"
    if best:
        (out / "sync.enc").write_text(json.dumps(best))
        try:
            LOCAL.parent.mkdir(parents=True, exist_ok=True)
            LOCAL.write_text(json.dumps(best))
        except Exception:  # noqa: BLE001
            pass
    return note
