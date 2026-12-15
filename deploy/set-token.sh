#!/usr/bin/env bash
# Ganti token GitHub (dan rapikan Chat ID Telegram) di VPS, lalu mulai ulang layanan.
#   ssh -t root@IP "bash /opt/smart-invest/deploy/set-token.sh"
set -u
ENV=/etc/smartinvest.env
[ "$(id -u)" = 0 ] || { echo "Jalankan sebagai root."; exit 1; }
read -rsp "Tempel token GitHub (tidak tampil di layar), lalu Enter: " T </dev/tty; echo
T=$(printf '%s' "$T" | sed 's/\x1b\[20[01]~//g' | tr -cd 'A-Za-z0-9_')   # buang kode paste terminal & spasi
case "$T" in github_pat_*|ghp_*) ;; *) echo "Yang tertempel bukan token GitHub (panjang ${#T}, harus diawali github_pat_). Salin tokennya dulu, lalu ulangi."; exit 1;; esac
code=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $T" https://api.github.com/repos/gayuhlemadi-droid/smart-invest-cloud)
if [ "$code" != 200 ]; then echo "Token DITOLAK GitHub (kode $code). Tidak disimpan — cek lagi tokennya."; exit 1; fi
read -rp "Chat ID Telegram [Enter = 7718397521,8920467609]: " C </dev/tty
C=$(printf '%s' "${C:-7718397521,8920467609}" | sed 's/\x1b\[20[01]~//g' | tr -cd '0-9,-')
grep -v -E '^(GITHUB_TOKEN|TELEGRAM_CHAT_ID)=' $ENV > $ENV.new
printf 'GITHUB_TOKEN=%s\nTELEGRAM_CHAT_ID=%s\n' "$T" "$C" >> $ENV.new
chown root:smartinvest $ENV.new && chmod 640 $ENV.new && mv -f $ENV.new $ENV
unset T
systemctl restart smartinvest-loop smartinvest-fast
echo "Tersimpan. Token valid, Chat ID: $C. Layanan dimulai ulang — dashboard terbit ±3 menit lagi."
