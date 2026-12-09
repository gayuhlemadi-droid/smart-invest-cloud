"""Konfigurasi aplikasi. Semua secret dibaca dari environment server, tidak pernah dikirim ke frontend."""
import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


@dataclass(frozen=True)
class Settings:
    # live = hanya data pasar asli; demo = data sintetis berlabel DEMO untuk pengujian.
    # Kedua mode TIDAK pernah dicampur: di mode live, kegagalan API menghasilkan error, bukan data demo.
    data_mode: str = field(default_factory=lambda: _env("DATA_MODE", "live").lower())
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///./smart_invest.db"))
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL", ""))
    cors_origins: str = field(default_factory=lambda: _env("CORS_ORIGINS", "http://localhost:3000"))
    http_timeout: float = float(os.getenv("HTTP_TIMEOUT", "15"))
    rate_limit_per_minute: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))

    # API key opsional (tahap berikutnya). Kosong = fitur terkait tampil "data belum tersedia".
    coingecko_api_key: str = field(default_factory=lambda: _env("COINGECKO_API_KEY"))
    finnhub_api_key: str = field(default_factory=lambda: _env("FINNHUB_API_KEY"))
    alpha_vantage_api_key: str = field(default_factory=lambda: _env("ALPHA_VANTAGE_API_KEY"))
    coinglass_api_key: str = field(default_factory=lambda: _env("COINGLASS_API_KEY"))
    etherscan_api_key: str = field(default_factory=lambda: _env("ETHERSCAN_API_KEY"))
    arkham_api_key: str = field(default_factory=lambda: _env("ARKHAM_API_KEY"))
    nansen_api_key: str = field(default_factory=lambda: _env("NANSEN_API_KEY"))

    # Biaya default (dapat diubah per request)
    fee_idx_buy_pct: float = 0.15
    fee_idx_sell_pct: float = 0.25
    fee_us_pct: float = 0.10
    fee_crypto_pct: float = 0.10

    @property
    def mode(self) -> str:
        """Mode aktif: pengaturan di aplikasi (halaman Pengaturan) mengalahkan .env."""
        try:
            from .security import get_setting

            v = (get_setting("DATA_MODE", env_fallback=False) or self.data_mode).lower()
        except Exception:
            v = self.data_mode
        return "demo" if v == "demo" else "live"

    @property
    def is_demo(self) -> bool:
        return self.mode == "demo"


settings = Settings()
