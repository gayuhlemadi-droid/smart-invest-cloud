#!/usr/bin/env bash
# Siklus analisis penuh di VPS (dijalankan systemd smartinvest-loop): tarik kode terbaru → analisis → terbitkan dashboard.
set -u
D=/opt/smart-invest; cd $D
export RUNNER_TEMP=$D/.tmp; mkdir -p "$RUNNER_TEMP"
INTERVAL=${SI_INTERVAL:-180}
AUTH="AUTHORIZATION: basic $(printf 'x-access-token:%s' "${GITHUB_TOKEN:-}" | base64 -w0)"
git config user.name "smart-invest-bot"; git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
while true; do
  t0=$(date +%s)
  git fetch -q origin main && git reset -q --hard origin/main
  h=$(sha1sum cloud/requirements.txt | cut -c1-40)
  if [ "$h" != "$(cat .req 2>/dev/null)" ]; then .venv/bin/pip install -q -r cloud/requirements.txt websockets && echo "$h" > .req; fi
  rm -rf out && mkdir -p out
  if git fetch -q --depth 1 origin site; then git show FETCH_HEAD:state.enc > out/state.enc 2>/dev/null || rm -f out/state.enc; fi
  if timeout 900 .venv/bin/python cloud/run.py; then
    .venv/bin/python - <<'PY'
import json; p = "out/status.json"; s = json.load(open(p)); s["runner"] = "vps"; json.dump(s, open(p, "w"), indent=1, ensure_ascii=False)
PY
    mkdir -p live && cp out/data.enc live/.data.enc && mv -f live/.data.enc live/data.enc   # rencana untuk fast.py
    cp -r docs/. out/ && .venv/bin/python cloud/pwa.py out >/dev/null && touch out/.nojekyll
    ( cd out
      export GIT_DIR=../.git GIT_WORK_TREE=. GIT_INDEX_FILE="$RUNNER_TEMP/site.index"
      rm -f "$GIT_INDEX_FILE"; git add -A
      c=$(git commit-tree "$(git write-tree)" -m "dashboard: pembaruan otomatis (VPS)")
      git -c http.extraheader="$AUTH" push -q -f origin "$c:refs/heads/site" ) || echo "gagal menerbitkan dashboard (cek GITHUB_TOKEN)"
  else
    echo "analisis gagal; coba lagi siklus berikutnya"
  fi
  sl=$(( INTERVAL - ($(date +%s) - t0) )); [ $sl -gt 5 ] && sleep $sl
done
