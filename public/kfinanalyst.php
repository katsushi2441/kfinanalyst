<?php
// Kurage Finanalyst (kfinanalyst) — kurage.exbridge.jp 上の公開入口。
// 1) 共通Xログイン(AIxSNS OAuth2 / auth_common.php)で認証を確定し、
// 2) 検証済みXユーザー名を X-Kfinanalyst-User + 共有トークンでバックエンド(:18351)へ渡す
//    透過リバースプロキシとして動く。
// アプリ側が KFINANALYST_BASE_PATH=/kfinanalyst.php で全リンクを前置済み。
require_once __DIR__ . '/config.php';
require_once __DIR__ . '/auth_common.php';
require_once __DIR__ . '/kfinanalyst_config.php';

$THIS_FILE = 'kfinanalyst.php';
if (isset($_GET['login'])) {
    header('Location: ' . url2ai_auth_login_url('/' . $THIS_FILE));
    exit;
}
if (isset($_GET['logout'])) {
    header('Location: ' . url2ai_auth_logout_url('/' . $THIS_FILE));
    exit;
}

$auth = url2ai_auth_bootstrap();
$logged_in = !empty($auth['logged_in']);
$username = $logged_in ? (string)($auth['session_user'] ?? '') : '';

$base = rtrim(KFINANALYST_API_BASE, '/');
$path = isset($_SERVER['PATH_INFO']) && $_SERVER['PATH_INFO'] !== '' ? $_SERVER['PATH_INFO'] : '/';
$qs = isset($_SERVER['QUERY_STRING']) ? $_SERVER['QUERY_STRING'] : '';
$url = $base . $path . ($qs !== '' ? '?' . $qs : '');
$method = $_SERVER['REQUEST_METHOD'];

$headers = array();
if (!empty($_SERVER['CONTENT_TYPE'])) {
    $headers[] = 'Content-Type: ' . $_SERVER['CONTENT_TYPE'];
}
if ($logged_in && $username !== '') {
    $headers[] = 'X-Kfinanalyst-User: ' . $username;
    $headers[] = 'X-Kfinanalyst-Token: ' . KFINANALYST_PROXY_TOKEN;
}

$ch = curl_init($url);
curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
curl_setopt($ch, CURLOPT_HEADER, true);
curl_setopt($ch, CURLOPT_FOLLOWLOCATION, false);
curl_setopt($ch, CURLOPT_CUSTOMREQUEST, $method);
curl_setopt($ch, CURLOPT_HTTPHEADER, $headers);
curl_setopt($ch, CURLOPT_CONNECTTIMEOUT, 8);
curl_setopt($ch, CURLOPT_TIMEOUT, 300);
if ($method !== 'GET' && $method !== 'HEAD') {
    curl_setopt($ch, CURLOPT_POSTFIELDS, file_get_contents('php://input'));
}
$resp = curl_exec($ch);
$status = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
$headerSize = (int)curl_getinfo($ch, CURLINFO_HEADER_SIZE);
$err = curl_error($ch);
curl_close($ch);

if ($resp === false) {
    http_response_code(502);
    header('Content-Type: text/plain; charset=utf-8');
    echo "Kurage Finanalyst backend unreachable: " . $err;
    exit;
}

$rawHeaders = substr($resp, 0, $headerSize);
$body = substr($resp, $headerSize);

http_response_code($status ?: 502);
foreach (explode("\r\n", $rawHeaders) as $line) {
    if (stripos($line, 'Content-Type:') === 0 || stripos($line, 'Location:') === 0) {
        header($line, true);
    } elseif (stripos($line, 'Set-Cookie:') === 0) {
        header($line, false);
    }
}
echo $body;
