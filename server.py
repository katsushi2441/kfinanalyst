#!/usr/bin/env python3
# coding: utf-8
"""Kurage Finanalyst (kfinanalyst) — built on FinRobot (Apache 2.0).

マルチテナントのAIアナリストSaaS。認証はkurage.exbridge.jpの共通Xログイン
(AIxSNS OAuth2)で行い、PHPプロキシ(public/kfinanalyst.php)が検証済みの
Xユーザー名を X-Kfinanalyst-User ヘッダ+共有トークンで渡してくる。
kfreqaihlと同じ「1テナント=1 Xアカウント」。ポートは18351(実測空き)。
"""
from __future__ import annotations

import html
import os
import threading
import urllib.parse

import markdown as md
import uvicorn
from fastapi import FastAPI, Form, Header, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

import analyst_service
import store

PORT = int(os.environ.get("KFINANALYST_PORT", "18351"))
MAX_WATCH = int(os.environ.get("KFINANALYST_MAX_WATCH", "10"))
# リバースプロキシ(kurage.exbridge.jp/kfinanalyst.php)配下で動かすときの前置パス
BASE = os.environ.get("KFINANALYST_BASE_PATH", "")
# PHPプロキシとの共有トークン。これが無いヘッダは信用しない(直叩き対策)
PROXY_TOKEN = os.environ.get("KFINANALYST_PROXY_TOKEN", "")
LP_URL = "https://kfina.exbridge.jp/"

app = FastAPI(title="Kurage Finanalyst")

_STYLE = """
:root{--paper:#f7fcfc;--ink:#173b4a;--muted:#587782;--aqua:#23bdb7;--line:#b9dedf}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);
font-family:"Noto Sans JP","Hiragino Sans",system-ui,sans-serif;line-height:1.8}
header{background:#fff;border-bottom:1px solid var(--line)}
.bar{max-width:920px;margin:0 auto;padding:14px 20px;display:flex;justify-content:space-between;align-items:center}
.brand{font-weight:800}.brand small{color:var(--muted);font-weight:400;margin-left:8px;font-size:11px}
main{max-width:920px;margin:0 auto;padding:28px 20px 60px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:24px;margin-bottom:20px}
h1{font-size:26px;margin:0 0 12px}h2{font-size:19px;border-bottom:2px solid var(--aqua);padding-bottom:6px}
input,select{padding:9px 12px;border:1px solid var(--line);border-radius:8px;font-size:14px}
button{padding:9px 18px;border:0;border-radius:8px;background:var(--aqua);color:#fff;font-weight:700;cursor:pointer}
button.ghost{background:#fff;color:var(--ink);border:1px solid var(--line)}
a.xshare{display:inline-block;padding:9px 18px;border-radius:8px;background:#111;color:#fff;
font-weight:700;text-decoration:none;font-size:14px}
table{width:100%;border-collapse:collapse}td,th{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;font-size:14px}
.muted{color:var(--muted);font-size:12px}.status-done{color:#0b8a4b}.status-pending{color:#b8860b}.status-failed{color:#c0392b}
.report-body{background:#fff}a{color:#0089a1}
"""


def _page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} | Kurage Finanalyst</title><style>{_STYLE}</style></head>
<body><header><div class="bar"><div class="brand">Kurage Finanalyst
<small>built on FinRobot (Apache 2.0)</small></div>
<nav><a href="{BASE}/dashboard">ダッシュボード</a></nav></div></header>
<main>{body}</main></body></html>""")


def _login_page() -> HTMLResponse:
    return _page("Xでログイン", f"""
<div class="card"><h1>AIがあなたのウォッチリストを分析する</h1>
<p>気になる銘柄を登録すると、AIアナリストが日本語のマーケットレポートを生成します。
日本株(7203.T)・米国株(AAPL)・暗号資産(BTC-USD)・FX(USDJPY=X)に対応。</p>
<p><a class="xshare" href="{BASE}?login=1">Xでログインして始める</a></p>
<p class="muted">ログインにはX(旧Twitter)アカウントを使用します(kurageシリーズ共通ログイン)。
Kurage Finanalyst is built on FinRobot (Apache 2.0) — FinRobot is a trademark of
AI4Finance Foundation. 本サービスは情報提供のみを目的とし、投資助言ではありません。</p></div>""")


def _user(x_user: str | None, token: str | None) -> dict:
    if not PROXY_TOKEN or token != PROXY_TOKEN or not x_user:
        raise HTTPException(status_code=401, detail="login required")
    return store.get_or_create_user(x_user)


def _share_url(text: str) -> str:
    return ("https://x.com/intent/post?" +
            urllib.parse.urlencode({"text": text, "url": LP_URL}))


@app.get("/health")
def health():
    return {"status": "ok", "service": "kfinanalyst"}


@app.get("/", response_class=HTMLResponse)
def index(x_kfinanalyst_user: str | None = Header(default=None),
          x_kfinanalyst_token: str | None = Header(default=None)):
    try:
        _user(x_kfinanalyst_user, x_kfinanalyst_token)
    except HTTPException:
        return _login_page()
    return RedirectResponse(f"{BASE}/dashboard", status_code=302)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(x_kfinanalyst_user: str | None = Header(default=None),
              x_kfinanalyst_token: str | None = Header(default=None)):
    try:
        user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    except HTTPException:
        return _login_page()
    watches = store.list_watch(user["id"])
    reports = store.list_reports(user["id"])
    watch_rows = "".join(
        f"<tr><td>{html.escape(w['symbol'])}</td><td>{w['market']}</td>"
        f"<td><form method='post' action='{BASE}/api/report' style='display:inline'>"
        f"<input type='hidden' name='symbol' value='{html.escape(w['symbol'])}'>"
        f"<input type='hidden' name='market' value='{w['market']}'>"
        f"<button>レポート生成</button></form> "
        f"<form method='post' action='{BASE}/api/unwatch' style='display:inline'>"
        f"<input type='hidden' name='symbol' value='{html.escape(w['symbol'])}'>"
        f"<button class='ghost'>削除</button></form></td></tr>"
        for w in watches) or "<tr><td colspan=3 class='muted'>まだ登録がありません</td></tr>"
    report_rows = "".join(
        f"<tr><td><a href='{BASE}/report/{r['id']}'>#{r['id']}</a></td>"
        f"<td>{html.escape(r['symbol'])}</td>"
        f"<td class='status-{r['status']}'>{r['status']}</td>"
        f"<td class='muted'>{r['created_at'][:16]}</td></tr>"
        for r in reports) or "<tr><td colspan=4 class='muted'>まだレポートがありません</td></tr>"
    wallet = html.escape(user.get("wallet_address") or "")
    share = _share_url("Kurage Finanalyst でAIアナリストに銘柄レポートを書かせています 🪼📈")
    return _page("ダッシュボード", f"""
<div class="card"><h1>@{html.escape(user['x_username'])} さんのダッシュボード</h1>
<p><a class="xshare" href="{html.escape(share)}" target="_blank" rel="noopener">Xでこのサービスを紹介する</a>
<a href="{BASE}?logout=1" class="muted" style="margin-left:14px">ログアウト</a></p></div>
<div class="card"><h2>ウォッチリスト ({len(watches)}/{MAX_WATCH})</h2>
<form method="post" action="{BASE}/api/watch">
<input name="symbol" placeholder="例: 7203.T / AAPL / BTC-USD" required>
<select name="market"><option value="stock">株式</option>
<option value="crypto">暗号資産</option><option value="fx">FX</option></select>
<button>追加</button></form>
<table><tr><th>シンボル</th><th>市場</th><th>操作</th></tr>{watch_rows}</table></div>
<div class="card"><h2>レポート履歴</h2>
<table><tr><th>ID</th><th>シンボル</th><th>状態</th><th>作成</th></tr>{report_rows}</table>
<p class="muted">生成には1〜2分かかります。pendingの場合はページを再読み込みしてください。</p></div>
<div class="card"><h2>ウォレット連携(任意)</h2>
<p class="muted">将来のx402課金・URLAI保有特典で使用します。今は未設定でも全機能を利用できます。</p>
<form method="post" action="{BASE}/api/wallet">
<input name="address" placeholder="0x…(空欄で解除)" value="{wallet}" style="width:420px;max-width:100%">
<button>保存</button></form></div>
<p class="muted">本サービスは情報提供のみを目的とし、投資助言ではありません。投資は自己責任で行ってください。</p>""")


@app.post("/api/watch")
def watch(symbol: str = Form(...), market: str = Form("stock"),
          x_kfinanalyst_user: str | None = Header(default=None),
          x_kfinanalyst_token: str | None = Header(default=None)):
    user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    if len(store.list_watch(user["id"])) >= MAX_WATCH:
        return _page("上限", f'<div class="card"><p>ウォッチリストは{MAX_WATCH}件までです。</p>'
                             f"<a href='{BASE}/dashboard'>戻る</a></div>")
    try:
        store.add_watch(user["id"], symbol, market)
    except ValueError as exc:
        return _page("エラー", f'<div class="card"><p>{html.escape(str(exc))}</p>'
                              f"<a href='{BASE}/dashboard'>戻る</a></div>")
    return RedirectResponse(f"{BASE}/dashboard", status_code=302)


@app.post("/api/unwatch")
def unwatch(symbol: str = Form(...),
            x_kfinanalyst_user: str | None = Header(default=None),
            x_kfinanalyst_token: str | None = Header(default=None)):
    user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    store.remove_watch(user["id"], symbol)
    return RedirectResponse(f"{BASE}/dashboard", status_code=302)


@app.post("/api/wallet")
def set_wallet(address: str = Form(""),
               x_kfinanalyst_user: str | None = Header(default=None),
               x_kfinanalyst_token: str | None = Header(default=None)):
    user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    try:
        store.set_wallet(user["id"], address)
    except ValueError as exc:
        return _page("エラー", f'<div class="card"><p>{html.escape(str(exc))}</p>'
                              f"<a href='{BASE}/dashboard'>戻る</a></div>")
    return RedirectResponse(f"{BASE}/dashboard", status_code=302)


@app.post("/api/report")
def request_report(symbol: str = Form(...), market: str = Form("stock"),
                   x_kfinanalyst_user: str | None = Header(default=None),
                   x_kfinanalyst_token: str | None = Header(default=None)):
    user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    report_id = store.create_report(user["id"], symbol.strip(), market)
    # LLM生成は数十秒〜数分かかるのでスレッドで実行(1GPUなのでanalyst側で直列)
    thread = threading.Thread(
        target=analyst_service.generate_report,
        args=(report_id, symbol.strip(), market, user["x_username"]),
        daemon=True)
    thread.start()
    return RedirectResponse(f"{BASE}/report/{report_id}", status_code=302)


@app.get("/report/{report_id}", response_class=HTMLResponse)
def view_report(report_id: int,
                x_kfinanalyst_user: str | None = Header(default=None),
                x_kfinanalyst_token: str | None = Header(default=None)):
    try:
        user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    except HTTPException:
        return _login_page()
    report = store.get_report(user["id"], report_id)
    if not report:
        raise HTTPException(status_code=404)
    if report["status"] == "pending":
        body = ('<div class="card"><h1>生成中…</h1><p>AIアナリストが執筆しています。'
                "1〜2分ほどでこのページを再読み込みしてください。</p>"
                f"<p class='muted'>{html.escape(report['symbol'])} / {report['market']}</p></div>")
    elif report["status"] == "failed":
        body = (f'<div class="card"><h1>生成に失敗しました</h1>'
                f"<p class='muted'>{html.escape(report.get('error') or '')}</p>"
                f"<a href='{BASE}/dashboard'>ダッシュボードへ</a></div>")
    else:
        rendered = md.markdown(report["content_md"] or "", extensions=["tables"])
        share = _share_url(
            f"{report['symbol']} のAIアナリストレポートを Kurage Finanalyst で生成しました 🪼📈")
        body = (f'<div class="card report-body">{rendered}</div>'
                f"<p><a class='xshare' href='{html.escape(share)}' target='_blank' rel='noopener'>"
                "このレポートをXでシェア</a></p>"
                "<p class='muted'>本レポートはAIによる自動生成です。情報提供のみを目的とし、"
                f"投資助言ではありません。</p><a href='{BASE}/dashboard'>ダッシュボードへ</a>")
    return _page(f"レポート #{report_id}", body)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
