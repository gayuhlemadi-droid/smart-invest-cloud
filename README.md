# Smart Invest Cloud

Versi cloud gratis dari Smart Invest: berjalan otomatis di **GitHub Actions** (±tiap 30 menit) walau laptop mati.

- **Alert Telegram** saat kondisi baru terpenuhi (aturan di `cloud/rules.json`).
- **Rekomendasi watchlist** (`cloud/watchlist.json`) + alert bila rekomendasi berubah.
- **Ringkasan harian** sekali sehari setelah 07:30 WIB.
- **Dashboard** di GitHub Pages (`docs/index.html`), datanya **terenkripsi AES-256-GCM** (`docs/data.enc`) — hanya bisa dibuka dengan kata sandi dashboard.

## Secret yang perlu diisi
Repo → Settings → Secrets and variables → Actions → New repository secret:

| Nama | Isi |
|---|---|
| `DASH_PASSWORD` | Kata sandi dashboard (≥ 16 karakter, unik) — wajib |
| `TELEGRAM_BOT_TOKEN` | Token bot dari @BotFather |
| `TELEGRAM_CHAT_ID` | Chat ID Telegram |
| `COINMARKETCAP_API_KEY`, `COINGECKO_API_KEY`, `FINNHUB_API_KEY`, `ETHERSCAN_API_KEY` | Opsional |

## Keamanan
- Kode bersifat publik; **tidak ada secret di dalam kode**. Token & key hanya di GitHub Secrets.
- Data dashboard dan status alert dienkripsi sebelum disimpan. `docs/status.json` hanya berisi info teknis.
- Tidak ada akses ke akun bursa; aplikasi tidak bisa bertransaksi.

Analisis berbasis aturan, bukan nasihat keuangan.
