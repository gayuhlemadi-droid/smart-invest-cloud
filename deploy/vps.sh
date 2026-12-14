#!/usr/bin/env bash
# Pasang Smart Invest di VPS Ubuntu 22.04/24.04 (jalankan sebagai root, cukup sekali):
#   curl -fsSL https://raw.githubusercontent.com/gayuhlemadi-droid/smart-invest-cloud/main/deploy/vps.sh | bash
# Hasil: 2 layanan systemd yang jalan terus & otomatis hidup lagi bila VPS restart:
#   smartinvest-loop  analisis penuh + terbitkan dashboard tiap ±3 menit
#   smartinvest-fast  pantau harga Futures live (detik) → alert Telegram "MASUK AREA ENTRY" / "SIAP ENTRY"
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Jalankan sebagai root (sudo -i)."; exit 1; }
D=/opt/smart-invest; ENV=/etc/smartinvest.env; REPO=https://github.com/gayuhlemadi-droid/smart-invest-cloud
export DEBIAN_FRONTEND=noninteractive
echo "== 1/6 Paket sistem & keamanan dasar"
timedatectl set-timezone Asia/Jakarta || true
apt-get update -q
apt-get install -yq git python3-venv python3-pip ufw unattended-upgrades fail2ban curl ca-certificates >/dev/null
dpkg-reconfigure -f noninteractive unattended-upgrades >/dev/null 2>&1 || true
ufw allow OpenSSH >/dev/null && ufw --force enable >/dev/null   # tidak ada port lain yang dibuka
if ! swapon --show | grep -q .; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
echo "== 2/6 Pengguna khusus & kode"
id smartinvest >/dev/null 2>&1 || useradd -r -m -d /var/lib/smartinvest -s /usr/sbin/nologin smartinvest
[ -d $D/.git ] || git clone -q $REPO $D
chown -R smartinvest: $D
echo "== 3/6 Python (beberapa menit)"
sudo -u smartinvest python3 -m venv $D/.venv
sudo -u smartinvest $D/.venv/bin/pip install -q --upgrade pip
sudo -u smartinvest $D/.venv/bin/pip install -q -r $D/cloud/requirements.txt websockets
echo "== 4/6 Data rahasia (diketik sendiri, tidak tampil di layar)"
if [ ! -s $ENV ]; then
  read -rsp "Kata sandi dashboard (sama dengan DASH_PASSWORD di GitHub): " DP </dev/tty; echo
  read -rsp "Token bot Telegram: " TT </dev/tty; echo
  read -rp  "Chat ID Telegram (pisahkan koma bila lebih dari satu): " TC </dev/tty
  read -rsp "Token GitHub (fine-grained, repo smart-invest-cloud, Contents: Read and write): " GT </dev/tty; echo
  read -rsp "API key CoinMarketCap (opsional, Enter untuk lewati): " CM </dev/tty; echo
  umask 077
  printf 'DASH_PASSWORD=%s\nTELEGRAM_BOT_TOKEN=%s\nTELEGRAM_CHAT_ID=%s\nGITHUB_TOKEN=%s\nCOINMARKETCAP_API_KEY=%s\nSI_RUNNER=vps\nSI_FAST=1\n' \
    "$DP" "$TT" "$TC" "$GT" "$CM" > $ENV
  unset DP TT TC GT CM
fi
chown root:smartinvest $ENV && chmod 640 $ENV
echo "== 5/6 Layanan systemd"
for n in loop fast; do
  if [ $n = loop ]; then EX="/bin/bash $D/deploy/loop.sh"; else EX="$D/.venv/bin/python $D/cloud/fast.py"; fi
  cat > /etc/systemd/system/smartinvest-$n.service <<UNIT
[Unit]
Description=Smart Invest ($n)
After=network-online.target
Wants=network-online.target
[Service]
User=smartinvest
WorkingDirectory=$D
EnvironmentFile=$ENV
ExecStart=$EX
Restart=always
RestartSec=20
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true
[Install]
WantedBy=multi-user.target
UNIT
done
systemctl daemon-reload
systemctl enable --now smartinvest-loop smartinvest-fast
echo "== 6/6 Selesai. Cek status: systemctl status smartinvest-loop smartinvest-fast --no-pager"
echo "   Log: journalctl -u smartinvest-loop -f   (Ctrl+C untuk keluar)"
