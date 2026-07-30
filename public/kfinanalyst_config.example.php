<?php
// 実ファイル kfinanalyst_config.php はデプロイ時のみ作成(gitignore対象)。
define('KFINANALYST_API_BASE', getenv('KFINANALYST_API_BASE') ?: 'http://YOUR-BACKEND-HOST:18351');
