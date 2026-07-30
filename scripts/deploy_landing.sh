#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
set -a
. /home/kojima/work/aixec/.env
set +a

remote="/web/kfina_exbridge_jp"
files=(
  "landing/index.html:index.html"
  "landing/kfinanalyst.html:kfinanalyst.html"
  "landing/assets/style.css:assets/style.css"
  "landing/assets/kfinanalyst-ogp.png:assets/kfinanalyst-ogp.png"
  "landing/assets/kurage_avatar_face.webp:assets/kurage_avatar_face.webp"
  "landing/robots.txt:robots.txt"
  "landing/sitemap.xml:sitemap.xml"
)

for item in "${files[@]}"; do
  local_path="${item%%:*}"
  remote_path="${item#*:}"
  curl --fail --ftp-create-dirs -T "$local_path" \
    "ftp://${FTP_USER}:${FTP_PASS}@${FTP_HOST}${remote}/${remote_path}"
  echo "deployed: ${remote_path}"
done

echo "https://kfina.exbridge.jp/"
