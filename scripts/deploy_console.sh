#!/usr/bin/env bash
# kurage.exbridge.jp へ kfinanalyst.php(公開入口プロキシ)をデプロイする(ksbrainと同型)。
# kfinanalyst_config.php はバックエンドURLを含むためgitignore。
set -euo pipefail
cd "$(dirname "$0")/.."
set -a
. /home/kojima/work/aixec/.env
set +a

remote="/web/kurage_exbridge_jp"
curl --fail --ftp-create-dirs -T public/kfinanalyst.php \
  "ftp://${FTP_USER}:${FTP_PASS}@${FTP_HOST}${remote}/kfinanalyst.php"

if [[ -f public/kfinanalyst_config.php ]]; then
  curl --fail --ftp-create-dirs -T public/kfinanalyst_config.php \
    "ftp://${FTP_USER}:${FTP_PASS}@${FTP_HOST}${remote}/kfinanalyst_config.php"
fi

echo "deployed: https://kurage.exbridge.jp/kfinanalyst.php"
