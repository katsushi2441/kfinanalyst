<?php
// 実ファイル kfinanalyst_config.php はデプロイ時のみ作成(gitignore対象)。
define('KFINANALYST_API_BASE', getenv('KFINANALYST_API_BASE') ?: 'http://YOUR-BACKEND-HOST:18351');
// バックエンドと共有する秘密トークン(バックエンド側 .env の KFINANALYST_PROXY_TOKEN と同値)
define('KFINANALYST_PROXY_TOKEN', getenv('KFINANALYST_PROXY_TOKEN') ?: 'CHANGE-ME');
