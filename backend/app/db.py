from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Buat tabel bila belum ada. Beberapa worker bisa start bersamaan, jadi tabrakan
    pembuatan tabel pertama kali dicoba ulang alih-alih menghentikan server."""
    import time

    from . import models  # noqa: F401  (registrasi tabel)

    for attempt in range(6):
        try:
            Base.metadata.create_all(bind=engine)
            _add_missing_columns()
            return
        except Exception:
            if attempt == 5:
                raise
            time.sleep(1 + attempt)


def _add_missing_columns() -> None:
    """Migrasi ringan: tambahkan kolom baru (nullable) ke tabel lama tanpa menghapus data."""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have or not col.nullable:
                    continue
                ctype = col.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {ctype}'))
