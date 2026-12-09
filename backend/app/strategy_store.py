"""Penyimpanan konfigurasi strategi + riwayat versi. Perubahan hanya terjadi atas permintaan pengguna."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .analysis import kalimasada, recommend, standard_ta
from .models import AuditLog, StrategyConfig, StrategyConfigHistory, now_utc

DEFAULTS = {
    "kalimasada": (kalimasada.DEFAULT_PARAMS, kalimasada.EMPTY_RULES),
    "standard": (standard_ta.DEFAULT_PARAMS, {}),
    "rec_crypto": (recommend.CRYPTO_WEIGHTS, {}),
    "rec_stock": (recommend.STOCK_WEIGHTS, {}),
}
ENGINES = tuple(DEFAULTS)


def get_config(db: Session, engine: str) -> StrategyConfig:
    cfg = db.scalar(select(StrategyConfig).where(StrategyConfig.engine == engine))
    if cfg is None:
        params, rules = DEFAULTS[engine]
        cfg = StrategyConfig(engine=engine, version=1, params=dict(params), rules=dict(rules))
        db.add(cfg)
        db.flush()
        db.add(StrategyConfigHistory(config_id=cfg.id, version=1, params=cfg.params, rules=cfg.rules,
                                     note="Konfigurasi awal (parameter dasar, tanpa aturan entry/exit)", changed_by="system"))
        db.commit()
    return cfg


def as_dict(cfg: StrategyConfig) -> dict:
    return {"engine": cfg.engine, "version": cfg.version, "params": cfg.params, "rules": cfg.rules,
            "updated_at": cfg.updated_at.isoformat() if cfg.updated_at else None}


def update_config(db: Session, engine: str, params: dict | None, rules: dict | None, note: str, actor: str) -> StrategyConfig:
    cfg = get_config(db, engine)
    new_params = {**cfg.params, **(params or {})}
    new_rules = rules if rules is not None else cfg.rules
    cfg.version += 1
    cfg.params, cfg.rules, cfg.updated_at = new_params, new_rules, now_utc()
    db.add(StrategyConfigHistory(config_id=cfg.id, version=cfg.version, params=new_params, rules=new_rules, note=note, changed_by=actor))
    db.add(AuditLog(actor=actor, action=f"strategy_update:{engine}", detail={"version": cfg.version, "note": note}))
    db.commit()
    return cfg


def history(db: Session, engine: str) -> list[dict]:
    cfg = get_config(db, engine)
    rows = db.scalars(select(StrategyConfigHistory).where(StrategyConfigHistory.config_id == cfg.id)
                      .order_by(StrategyConfigHistory.version.desc())).all()
    return [{"version": h.version, "params": h.params, "rules": h.rules, "note": h.note, "changed_by": h.changed_by,
             "changed_at": h.changed_at.isoformat() if h.changed_at else None} for h in rows]
