"""Daftar aset awal untuk screener. Bisa diubah tanpa mengubah kode lain.

Catatan bias: daftar ini berisi emiten yang masih tercatat saat ini (survivorship bias).
Hasil backtest/screening atas daftar ini tidak mewakili saham yang sudah delisting.
"""

IDX = {
    "BBCA": ("Bank Central Asia", "Keuangan"), "BBRI": ("Bank Rakyat Indonesia", "Keuangan"),
    "BMRI": ("Bank Mandiri", "Keuangan"), "BBNI": ("Bank Negara Indonesia", "Keuangan"),
    "BRIS": ("Bank Syariah Indonesia", "Keuangan"), "TLKM": ("Telkom Indonesia", "Infrastruktur"),
    "ASII": ("Astra International", "Industri"), "UNVR": ("Unilever Indonesia", "Konsumer Primer"),
    "ICBP": ("Indofood CBP", "Konsumer Primer"), "INDF": ("Indofood Sukses Makmur", "Konsumer Primer"),
    "KLBF": ("Kalbe Farma", "Kesehatan"), "MIKA": ("Mitra Keluarga", "Kesehatan"),
    "ADRO": ("Alamtri Resources", "Energi"), "PTBA": ("Bukit Asam", "Energi"),
    "ITMG": ("Indo Tambangraya Megah", "Energi"), "MEDC": ("Medco Energi", "Energi"),
    "PGAS": ("Perusahaan Gas Negara", "Energi"), "ANTM": ("Aneka Tambang", "Barang Baku"),
    "INCO": ("Vale Indonesia", "Barang Baku"), "MDKA": ("Merdeka Copper Gold", "Barang Baku"),
    "INKP": ("Indah Kiat Pulp & Paper", "Barang Baku"), "SMGR": ("Semen Indonesia", "Barang Baku"),
    "CPIN": ("Charoen Pokphand", "Konsumer Primer"), "JPFA": ("Japfa Comfeed", "Konsumer Primer"),
    "AMRT": ("Sumber Alfaria Trijaya", "Konsumer Primer"), "MAPI": ("Mitra Adiperkasa", "Konsumer Non-Primer"),
    "ACES": ("Aspirasi Hidup Indonesia", "Konsumer Non-Primer"), "GOTO": ("GoTo Gojek Tokopedia", "Teknologi"),
    "BUKA": ("Bukalapak", "Teknologi"), "EXCL": ("XLSmart Telecom", "Infrastruktur"),
    "ISAT": ("Indosat", "Infrastruktur"), "TOWR": ("Sarana Menara Nusantara", "Infrastruktur"),
    "JSMR": ("Jasa Marga", "Infrastruktur"), "CTRA": ("Ciputra Development", "Properti"),
    "BSDE": ("Bumi Serpong Damai", "Properti"), "PWON": ("Pakuwon Jati", "Properti"),
    "UNTR": ("United Tractors", "Industri"), "AKRA": ("AKR Corporindo", "Energi"),
    "HRUM": ("Harum Energy", "Energi"), "BRPT": ("Barito Pacific", "Barang Baku"),
}

US = {
    "AAPL": ("Apple", "Teknologi"), "MSFT": ("Microsoft", "Teknologi"), "NVDA": ("NVIDIA", "Semikonduktor"),
    "GOOGL": ("Alphabet", "Teknologi"), "AMZN": ("Amazon", "Konsumer"), "META": ("Meta Platforms", "Teknologi"),
    "TSLA": ("Tesla", "Otomotif"), "AVGO": ("Broadcom", "Semikonduktor"), "AMD": ("AMD", "Semikonduktor"),
    "TSM": ("TSMC", "Semikonduktor"), "ASML": ("ASML", "Semikonduktor"), "MU": ("Micron", "Semikonduktor"),
    "QCOM": ("Qualcomm", "Semikonduktor"), "INTC": ("Intel", "Semikonduktor"), "ORCL": ("Oracle", "Teknologi"),
    "CRM": ("Salesforce", "Teknologi"), "PLTR": ("Palantir", "AI/Software"), "ADBE": ("Adobe", "Teknologi"),
    "NFLX": ("Netflix", "Media"), "JPM": ("JPMorgan Chase", "Keuangan"), "BAC": ("Bank of America", "Keuangan"),
    "GS": ("Goldman Sachs", "Keuangan"), "V": ("Visa", "Keuangan"), "MA": ("Mastercard", "Keuangan"),
    "BRK-B": ("Berkshire Hathaway", "Keuangan"), "XOM": ("Exxon Mobil", "Energi"), "CVX": ("Chevron", "Energi"),
    "LLY": ("Eli Lilly", "Kesehatan"), "UNH": ("UnitedHealth", "Kesehatan"), "JNJ": ("Johnson & Johnson", "Kesehatan"),
    "WMT": ("Walmart", "Konsumer"), "COST": ("Costco", "Konsumer"), "KO": ("Coca-Cola", "Konsumer"),
    "CAT": ("Caterpillar", "Industri"), "GE": ("GE Aerospace", "Industri"),
}

# Kategori kripto (narasi). Pemetaan ini label kategori, bukan penilaian kualitas.
CRYPTO_CATEGORY = {
    "BTC": "Layer 1", "ETH": "Layer 1", "SOL": "Layer 1", "BNB": "Layer 1", "ADA": "Layer 1", "AVAX": "Layer 1",
    "SUI": "Layer 1", "APT": "Layer 1", "NEAR": "Layer 1 / AI", "TON": "Layer 1", "DOT": "Layer 0", "ATOM": "Layer 0",
    "TRX": "Layer 1", "XRP": "Payments", "XLM": "Payments", "LTC": "Payments", "BCH": "Payments",
    "ARB": "Layer 2", "OP": "Layer 2", "POL": "Layer 2", "MATIC": "Layer 2", "STRK": "Layer 2", "MNT": "Layer 2",
    "LINK": "Oracle", "PYTH": "Oracle", "UNI": "DeFi", "AAVE": "DeFi", "MKR": "DeFi", "SKY": "DeFi", "CRV": "DeFi",
    "LDO": "DeFi", "PENDLE": "DeFi", "JUP": "DeFi", "HYPE": "DeFi", "ENA": "DeFi", "ONDO": "RWA",
    "FET": "AI", "RENDER": "AI / DePIN", "TAO": "AI", "WLD": "AI", "VIRTUAL": "AI", "FIL": "Storage / DePIN",
    "AR": "Storage", "HNT": "DePIN", "IMX": "Gaming", "GALA": "Gaming", "SAND": "Gaming", "AXS": "Gaming",
    "TIA": "Modular", "INJ": "DeFi", "XMR": "Privacy", "ZEC": "Privacy", "DOGE": "Meme", "SHIB": "Meme",
    "PEPE": "Meme", "WIF": "Meme", "BONK": "Meme", "ETC": "Layer 1", "HBAR": "Layer 1", "ICP": "Layer 1",
    "ALGO": "Layer 1", "SEI": "Layer 1", "KAS": "Layer 1", "STX": "Layer 2",
}

# Universe kripto cadangan bila CoinGecko tidak tersedia (tanpa data kapitalisasi).
CRYPTO_FALLBACK = ["BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "AVAX", "LINK", "DOT", "NEAR", "SUI", "ARB", "OP", "UNI", "AAVE", "FET", "RENDER", "INJ", "TIA", "ONDO"]


def describe(market: str, symbol: str) -> dict:
    s = symbol.upper()
    if market == "idx" and s in IDX:
        return {"name": IDX[s][0], "sector": IDX[s][1]}
    if market == "us" and s in US:
        return {"name": US[s][0], "sector": US[s][1]}
    if market == "crypto":
        return {"name": s, "sector": CRYPTO_CATEGORY.get(s, "Lainnya")}
    return {"name": s, "sector": ""}


def search(q: str) -> list[dict]:
    q = q.strip().upper()
    out = []
    for mkt, table in (("idx", IDX), ("us", US)):
        for k, (name, sector) in table.items():
            if q in k or q in name.upper() or q in sector.upper():
                out.append({"market": mkt, "symbol": k, "name": name, "sector": sector})
    for k, cat in CRYPTO_CATEGORY.items():
        if q in k or q in cat.upper():
            out.append({"market": "crypto", "symbol": k, "name": k, "sector": cat})
    if q and not any(o["symbol"] == q for o in out):
        # Ticker di luar daftar tetap bisa dianalisis
        out += [{"market": m, "symbol": q, "name": q, "sector": "?"} for m in ("idx", "us", "crypto")]
    return out[:40]
