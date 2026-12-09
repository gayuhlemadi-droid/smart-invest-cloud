"""Keamanan: hash password, sesi login, kunci enkripsi, pengaturan terenkripsi.

Prinsip:
- Password disimpan sebagai hash scrypt (tidak bisa dibalik).
- Token sesi acak 256-bit; database hanya menyimpan hash SHA-256-nya.
- Cookie sesi: HttpOnly, SameSite=Strict, Secure bila diakses lewat HTTPS.
- Permintaan yang mengubah data wajib membawa header X-Requested-With (penangkal CSRF).
- API key & token Telegram dienkripsi (Fernet/AES) dengan kunci di volume data server.
- Percobaan login gagal dibatasi per IP dan per akun.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import AppSetting, AuditLog, SessionToken, User

log = logging.getLogger("security")
DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
SESSION_COOKIE = "si_session"
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "14"))
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "smartinvest"


# ---------- Password ----------
def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    n, r, p = 2**14, 8, 1
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        calc = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except Exception:
        return False


def password_problems(pw: str) -> list[str]:
    errs = []
    if len(pw) < 10:
        errs.append("Minimal 10 karakter.")
    if pw.lower() == pw or pw.upper() == pw:
        errs.append("Gunakan huruf besar dan huruf kecil.")
    if not any(ch.isdigit() for ch in pw):
        errs.append("Sertakan minimal satu angka.")
    return errs


# ---------- Kunci & kode setup ----------
_lock = threading.Lock()


def _data_file(name: str) -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR / name


def fernet() -> Fernet:
    with _lock:
        f = _data_file("secret.key")
        if not f.exists():
            try:  # 'x' = hanya dibuat bila belum ada (aman bila API & worker start bersamaan)
                with open(f, "xb") as fh:
                    fh.write(Fernet.generate_key())
                os.chmod(f, 0o600)
            except FileExistsError:
                time.sleep(0.2)
            except OSError:
                pass
        return Fernet(f.read_bytes().strip())


def setup_code(db: Session) -> str | None:
    """Kode sekali pakai untuk membuat akun pertama. Dicetak di log server (jendela terminal)."""
    if db.scalar(select(func.count()).select_from(User)):
        return None
    f = _data_file("setup_code")
    if not f.exists():
        f.write_text(f"{secrets.randbelow(10**8):08d}")
    code = f.read_text().strip()
    return code


def announce_setup_code(db: Session) -> None:
    code = setup_code(db)
    if code:
        banner = "=" * 60
        msg = f"\n{banner}\n  KODE SETUP AKUN PERTAMA: {code[:4]}-{code[4:]}\n  Buka aplikasi, lalu masukkan kode ini untuk membuat akun.\n{banner}\n"
        print(msg, flush=True)


def consume_setup_code(db: Session, given: str) -> bool:
    code = setup_code(db)
    ok = bool(code) and hmac.compare_digest(code, "".join(ch for ch in given if ch.isdigit()))
    if ok:
        _data_file("setup_code").unlink(missing_ok=True)
    return ok


# ---------- Sesi ----------
def _hash_token(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def create_session(db: Session, user: User, ip: str, ua: str) -> tuple[str, datetime]:
    tok = secrets.token_urlsafe(32)
    exp = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    db.add(SessionToken(token_hash=_hash_token(tok), user_id=user.id, expires_at=exp, ip=ip[:64], user_agent=ua[:300]))
    db.commit()
    return tok, exp


def session_user(db: Session, tok: str | None) -> User | None:
    if not tok or len(tok) > 200:
        return None
    s = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(tok)))
    now = datetime.now(timezone.utc)
    if not s or s.revoked:
        return None
    exp = s.expires_at if s.expires_at.tzinfo else s.expires_at.replace(tzinfo=timezone.utc)
    if exp < now:
        return None
    last = s.last_seen_at if s.last_seen_at.tzinfo else s.last_seen_at.replace(tzinfo=timezone.utc)
    if now - last > timedelta(minutes=5):
        s.last_seen_at = now
        db.commit()
    return db.get(User, s.user_id)


def revoke_session(db: Session, tok: str | None) -> None:
    if not tok:
        return
    s = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(tok)))
    if s:
        s.revoked = True
        db.commit()


def revoke_all(db: Session, user_id: int, except_tok: str | None = None) -> int:
    keep = _hash_token(except_tok) if except_tok else None
    n = 0
    for s in db.scalars(select(SessionToken).where(SessionToken.user_id == user_id, SessionToken.revoked.is_(False))):
        if s.token_hash != keep:
            s.revoked = True
            n += 1
    db.commit()
    return n


# ---------- Pembatasan login ----------
class LoginLimiter:
    """Maks 5 gagal per 15 menit per IP dan per akun; setelah itu dikunci 15 menit."""

    def __init__(self, max_fail: int = 5, window: int = 900) -> None:
        self.max_fail, self.window = max_fail, window
        self.fails: dict[str, deque] = defaultdict(deque)

    def _prune(self, key: str) -> deque:
        q = self.fails[key]
        while q and q[0] < time.time() - self.window:
            q.popleft()
        return q

    def blocked(self, *keys: str) -> bool:
        return any(len(self._prune(k)) >= self.max_fail for k in keys)

    def fail(self, *keys: str) -> None:
        for k in keys:
            self._prune(k).append(time.time())

    def reset(self, *keys: str) -> None:
        for k in keys:
            self.fails.pop(k, None)


limiter = LoginLimiter()


def audit(db: Session, actor: str, action: str, **detail) -> None:
    db.add(AuditLog(actor=actor, action=action, detail=detail))
    db.commit()


# ---------- Pengaturan terenkripsi ----------
SETTING_KEYS = {
    "ETHERSCAN_API_KEY": ("Etherscan API key (whale tracking)", True),
    "COINGECKO_API_KEY": ("CoinGecko Demo API key", True),
    "COINMARKETCAP_API_KEY": ("CoinMarketCap Basic API key", True),
    "FINNHUB_API_KEY": ("Finnhub API key (fundamental saham AS)", True),
    "TELEGRAM_BOT_TOKEN": ("Token bot Telegram", True),
    "TELEGRAM_CHAT_ID": ("Chat ID Telegram", False),
    "CAPITAL": ("Modal total untuk perhitungan eksposur", False),
    "DATA_MODE": ("Mode data: live atau demo", False),
}
_cache: dict[str, tuple[float, str | None]] = {}


def set_setting(db: Session, key: str, value: str | None, actor: str) -> None:
    if key not in SETTING_KEYS:
        raise KeyError(key)
    row = db.get(AppSetting, key)
    if value is None or value == "":
        if row:
            db.delete(row)
    else:
        enc = fernet().encrypt(value.strip().encode()).decode()
        if row:
            row.value_enc, row.updated_at, row.updated_by = enc, datetime.now(timezone.utc), actor
        else:
            db.add(AppSetting(key=key, value_enc=enc, is_secret=SETTING_KEYS[key][1], updated_by=actor))
    db.commit()
    _cache.pop(key, None)
    audit(db, actor, "setting_update", key=key, cleared=not value)


def get_setting(key: str, default: str | None = None, env_fallback: bool = True) -> str | None:
    """Baca pengaturan (cache 30 dtk). Fallback ke variabel lingkungan."""
    fb = (os.getenv(key) if env_fallback else None) or default
    hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1] if hit[1] is not None else fb
    from .db import SessionLocal

    val = None
    try:
        with SessionLocal() as db:
            row = db.get(AppSetting, key)
            if row:
                val = fernet().decrypt(row.value_enc.encode()).decode()
    except (InvalidToken, Exception) as e:  # tabel belum ada / kunci berubah
        log.debug("get_setting %s: %s", key, e)
    _cache[key] = (time.time() + 30, val)
    return val if val is not None else fb


def masked(value: str | None, secret: bool) -> str | None:
    if not value:
        return None
    if not secret:
        return value
    return ("•" * 6) + value[-4:] if len(value) > 6 else "••••"
