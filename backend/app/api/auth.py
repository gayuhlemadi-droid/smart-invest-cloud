"""Login, akun pertama, sesi, pengguna, dan pengaturan."""
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import security as sec
from ..db import get_db
from ..models import AuditLog, SessionToken, User

router = APIRouter(prefix="/api")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() != "false"


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?"))[:64]


def current(request: Request) -> dict:
    u = getattr(request.state, "user", None)
    if not u:
        raise HTTPException(401, "Silakan login.")
    return u


def admin(u: dict = Depends(current)) -> dict:
    if u["role"] != "admin":
        raise HTTPException(403, "Hanya admin yang boleh melakukan ini.")
    return u


def _set_cookie(resp: Response, tok: str, exp) -> None:
    resp.set_cookie(sec.SESSION_COOKIE, tok, expires=exp, httponly=True, secure=COOKIE_SECURE, samesite="strict", path="/")


class Creds(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)


class SetupIn(Creds):
    code: str = Field(min_length=6, max_length=20)


@router.get("/auth/status")
def status(request: Request, db: Session = Depends(get_db)):
    has_user = bool(db.scalar(select(func.count()).select_from(User)))
    user = sec.session_user(db, request.cookies.get(sec.SESSION_COOKIE))
    return {"setup_required": not has_user,
            "user": {"email": user.email, "role": user.role} if user else None}


@router.post("/auth/setup")
def setup(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    if db.scalar(select(func.count()).select_from(User)):
        raise HTTPException(409, "Akun sudah dibuat. Silakan login.")
    if sec.limiter.blocked(f"ip:{ip}", "setup"):
        raise HTTPException(429, "Terlalu banyak percobaan. Tunggu 15 menit.")
    if not sec.consume_setup_code(db, body.code):
        sec.limiter.fail(f"ip:{ip}", "setup")
        raise HTTPException(403, "Kode setup salah. Lihat kode di jendela terminal Smart Invest.")
    probs = sec.password_problems(body.password)
    if probs:
        raise HTTPException(422, " ".join(probs))
    u = User(email=body.email.strip().lower(), password_hash=sec.hash_password(body.password), role="admin")
    db.add(u)
    db.commit()
    tok, exp = sec.create_session(db, u, ip, request.headers.get("user-agent", ""))
    _set_cookie(response, tok, exp)
    sec.audit(db, u.email, "account_created", ip=ip, role="admin")
    return {"ok": True, "user": {"email": u.email, "role": u.role}}


@router.post("/auth/login")
def login(body: Creds, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    email = body.email.strip().lower()
    keys = (f"ip:{ip}", f"user:{email}")
    if sec.limiter.blocked(*keys):
        sec.audit(db, email, "login_blocked", ip=ip)
        raise HTTPException(429, "Terlalu banyak percobaan gagal. Coba lagi 15 menit lagi.")
    u = db.scalar(select(User).where(User.email == email))
    # Hash tetap dihitung walau akun tidak ada, agar waktu respons tidak membocorkan keberadaan akun
    ok = sec.verify_password(body.password, u.password_hash if u else sec.hash_password("x" * 12))
    if not u or not ok:
        sec.limiter.fail(*keys)
        sec.audit(db, email, "login_failed", ip=ip)
        raise HTTPException(401, "Email atau password salah.")
    sec.limiter.reset(*keys)
    tok, exp = sec.create_session(db, u, ip, request.headers.get("user-agent", ""))
    _set_cookie(response, tok, exp)
    sec.audit(db, u.email, "login", ip=ip)
    return {"ok": True, "user": {"email": u.email, "role": u.role}}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    sec.revoke_session(db, request.cookies.get(sec.SESSION_COOKIE))
    response.delete_cookie(sec.SESSION_COOKIE, path="/")
    return {"ok": True}


class PwIn(BaseModel):
    old_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


@router.post("/auth/password")
def change_password(body: PwIn, request: Request, u: dict = Depends(current), db: Session = Depends(get_db)):
    user = db.get(User, u["id"])
    if not sec.verify_password(body.old_password, user.password_hash):
        raise HTTPException(403, "Password lama salah.")
    probs = sec.password_problems(body.new_password)
    if probs:
        raise HTTPException(422, " ".join(probs))
    user.password_hash = sec.hash_password(body.new_password)
    db.commit()
    n = sec.revoke_all(db, user.id, except_tok=request.cookies.get(sec.SESSION_COOKIE))
    sec.audit(db, user.email, "password_changed", other_sessions_revoked=n)
    return {"ok": True, "other_sessions_revoked": n}


@router.get("/auth/sessions")
def sessions(u: dict = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(select(SessionToken).where(SessionToken.user_id == u["id"], SessionToken.revoked.is_(False))
                      .order_by(SessionToken.last_seen_at.desc())).all()
    return [{"id": s.id, "created_at": s.created_at.isoformat(), "last_seen_at": s.last_seen_at.isoformat(),
             "ip": s.ip, "user_agent": s.user_agent} for s in rows]


@router.post("/auth/sessions/revoke-others")
def revoke_others(request: Request, u: dict = Depends(current), db: Session = Depends(get_db)):
    n = sec.revoke_all(db, u["id"], except_tok=request.cookies.get(sec.SESSION_COOKIE))
    sec.audit(db, u["email"], "sessions_revoked", count=n)
    return {"revoked": n}


# ---------- Pengguna (admin) ----------
class NewUser(Creds):
    role: str = Field("viewer", pattern="^(admin|viewer)$")


@router.get("/users")
def users(_: dict = Depends(admin), db: Session = Depends(get_db)):
    return [{"id": x.id, "email": x.email, "role": x.role, "created_at": x.created_at.isoformat()} for x in db.scalars(select(User))]


@router.post("/users")
def add_user(body: NewUser, a: dict = Depends(admin), db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Email sudah terdaftar.")
    probs = sec.password_problems(body.password)
    if probs:
        raise HTTPException(422, " ".join(probs))
    db.add(User(email=email, password_hash=sec.hash_password(body.password), role=body.role))
    db.commit()
    sec.audit(db, a["email"], "user_created", email=email, role=body.role)
    return {"ok": True}


@router.delete("/users/{uid}")
def del_user(uid: int, a: dict = Depends(admin), db: Session = Depends(get_db)):
    if uid == a["id"]:
        raise HTTPException(400, "Tidak bisa menghapus akun sendiri.")
    x = db.get(User, uid)
    if not x:
        raise HTTPException(404, "Pengguna tidak ditemukan.")
    sec.revoke_all(db, uid)
    db.delete(x)
    db.commit()
    sec.audit(db, a["email"], "user_deleted", email=x.email)
    return {"ok": True}


@router.get("/audit")
def audit_log(_: dict = Depends(admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(100)).all()
    return [{"time": r.created_at.isoformat(), "actor": r.actor, "action": r.action, "detail": r.detail} for r in rows]


# ---------- Pengaturan ----------
@router.get("/settings")
def get_settings(_: dict = Depends(current)):
    from ..config import settings as app_settings

    out = {}
    for k, (label, secret) in sec.SETTING_KEYS.items():
        v = app_settings.mode if k == "DATA_MODE" else sec.get_setting(k)
        out[k] = {"label": label, "secret": secret, "configured": bool(v), "value": sec.masked(v, secret)}
    return out


class SettingIn(BaseModel):
    key: str
    value: str | None = Field(None, max_length=500)


@router.put("/settings")
def put_setting(body: SettingIn, a: dict = Depends(admin), db: Session = Depends(get_db)):
    if body.key not in sec.SETTING_KEYS:
        raise HTTPException(400, "Pengaturan tidak dikenal.")
    if body.key == "DATA_MODE" and body.value not in ("live", "demo"):
        raise HTTPException(422, "DATA_MODE harus live atau demo.")
    sec.set_setting(db, body.key, body.value, a["email"])
    if body.key == "DATA_MODE":
        from ..cache import cache  # noqa: F401  (cache sudah dipisah per mode)
    return {"ok": True}
