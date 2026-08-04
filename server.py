#!/usr/bin/env python3
# coding: utf-8
"""Kurage Finanalyst (kfinanalyst) — built on FinRobot (Apache 2.0).

マルチテナントのAIアナリストSaaS。認証はkurage.exbridge.jpの共通Xログイン
(AIxSNS OAuth2)で行い、PHPプロキシ(public/kfinanalyst.php)が検証済みの
Xユーザー名を X-Kfinanalyst-User ヘッダ+共有トークンで渡してくる。
kfreqaihlと同じ「1テナント=1 Xアカウント」。ポートは18351(実測空き)。

画面はKurageシリーズ共通デザイン(karchitect.phpと同一トークンの白ベース、
左上にKurageさんアイコン)。未ログインのトップはLP、言語はurl2pub方式
(?lang=en/ja + Cookie保持)で日英切替。
"""
from __future__ import annotations

import html
import os
import threading
import urllib.parse

import base64
import json as jsonlib
import secrets as pysecrets

import markdown as md
import requests
import uvicorn
from fastapi import Body, Cookie, FastAPI, Form, Header, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

import analyst_service
import store

PORT = int(os.environ.get("KFINANALYST_PORT", "18351"))
MAX_WATCH = int(os.environ.get("KFINANALYST_MAX_WATCH", "10"))
# リバースプロキシ(kurage.exbridge.jp/kfinanalyst.php)配下で動かすときの前置パス
BASE = os.environ.get("KFINANALYST_BASE_PATH", "")
# PHPプロキシとの共有トークン。これが無いヘッダは信用しない(直叩き対策)
PROXY_TOKEN = os.environ.get("KFINANALYST_PROXY_TOKEN", "")
# 機械用エンドポイント(/v1/report)の内部トークン。Bankrハンドラだけが持つ
API_TOKEN = os.environ.get("KFINANALYST_API_TOKEN", "")
# Bankr x402サービスURL(課金レール)。レポート生成 $0.05/本
BANKR_SERVICE_URL = os.environ.get(
    "KFINANALYST_BANKR_URL",
    "https://x402.bankr.bot/0x444fadbd6e1fed0cfbf7613b6c9f91b9021eecbd/kfinanalyst")
REPORT_PRICE_LABEL = "$0.05 (USDC / x402)"
LP_URL = "https://kfina.exbridge.jp/"
AVATAR_URL = "https://kurage.exbridge.jp/images/kurage_avatar_face.webp"

app = FastAPI(title="Kurage Finanalyst")

# Kurageシリーズ共通LPデザイン(karchitect.phpと同一トークンの白ベース)
_STYLE = """
:root{--indigo:#2f6bd8;--cyan:#0b91a7;--ink:#17324d;--muted:#64788a;--border:#dbe6ee;--coin:#b98422}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);background:#ffffff;
  font-family:"Noto Sans JP",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;line-height:1.8}
.disp{font-family:"Zen Maru Gothic","Noto Sans JP",sans-serif}
header{border-bottom:1px solid var(--border);background:#fff}
.bar{max-width:960px;margin:0 auto;padding:10px 20px;display:flex;justify-content:space-between;align-items:center;gap:10px}
.brandlink{display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--ink);font-weight:900;font-size:16px}
.brandlink em{font-style:normal;color:var(--indigo)}
.mini-mark{width:34px;height:34px;border-radius:50%;border:2px solid var(--cyan);object-fit:cover}
.nav{display:flex;align-items:center;gap:8px;font-size:12px;flex-wrap:wrap}
.nav a{color:var(--muted);text-decoration:none;border:1px solid var(--border);border-radius:999px;padding:4px 12px;background:#fff;font-weight:700}
.nav a.on{color:#fff;background:linear-gradient(90deg,#0b91a7,#2f6bd8);border:0}
main{max-width:960px;margin:0 auto;padding:0 20px 60px}
.hero{padding:56px 0 40px;text-align:center}
.mark{width:96px;height:96px;border-radius:50%;border:3px solid var(--cyan);object-fit:cover;
  box-shadow:0 10px 26px rgba(11,145,167,.22)}
h1{margin:18px 0 6px;font-size:clamp(30px,5vw,44px);font-weight:900;letter-spacing:.01em}
h1 em{font-style:normal;color:var(--indigo)}
.tagline{display:block;margin:0 0 18px;color:var(--cyan);font-size:14px;font-weight:800;letter-spacing:.12em}
.lead{max-width:640px;margin:0 auto 28px;color:var(--muted);font-size:15px}
.cta{display:inline-block;padding:15px 36px;border-radius:999px;color:#fff;text-decoration:none;font-weight:900;font-size:16px;
  background:linear-gradient(90deg,#0b91a7,#2f6bd8);box-shadow:0 10px 26px rgba(11,145,167,.30);transition:transform .15s;border:0;cursor:pointer}
.cta:hover{transform:translateY(-2px)}
.cta-note{display:block;margin-top:12px;color:var(--muted);font-size:12px}
h2.sec{margin:48px 0 8px;font-size:14px;color:var(--cyan);text-transform:uppercase;letter-spacing:.1em;font-weight:800}
h3.sec-title{margin:0 0 18px;font-size:24px;font-weight:900}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
@media(max-width:760px){.grid3{grid-template-columns:1fr}}
.fcard{padding:20px;border:1px solid var(--border);border-radius:16px;background:#fff;box-shadow:0 10px 26px rgba(25,72,78,.06)}
.fcard .ic{font-size:24px}
.fcard b{display:block;margin:8px 0 4px;font-size:15px}
.fcard p{margin:0;color:var(--muted);font-size:12.5px}
.steps{counter-reset:st;display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
@media(max-width:760px){.steps{grid-template-columns:1fr}}
.step{position:relative;padding:20px 20px 20px 58px;border:1px solid var(--border);border-radius:16px;background:#fff}
.step::before{counter-increment:st;content:counter(st);position:absolute;left:16px;top:18px;width:30px;height:30px;
  display:grid;place-items:center;border-radius:50%;color:#fff;font-weight:900;
  background:linear-gradient(135deg,#0b91a7,#2f6bd8);font-family:"Zen Maru Gothic",sans-serif}
.step b{display:block;font-size:14px}
.step p{margin:4px 0 0;color:var(--muted);font-size:12px}
.report-demo{border:1px solid var(--border);border-radius:18px;background:#fbfdfe;padding:26px 28px;
  box-shadow:0 10px 26px rgba(25,72,78,.06);max-width:760px;margin:0 auto;text-align:left}
.report-demo .rd-head{display:flex;align-items:center;gap:10px;margin-bottom:12px;flex-wrap:wrap}
.report-demo .rd-badge{font-size:11px;font-weight:800;letter-spacing:.08em;color:#fff;padding:4px 12px;border-radius:999px;
  background:linear-gradient(90deg,#0b91a7,#2f6bd8)}
.report-demo h4{margin:0;font-size:16px}
.report-demo h5{margin:14px 0 4px;font-size:13px;color:var(--indigo)}
.report-demo p{margin:0;color:var(--muted);font-size:12.5px}
.report-demo .rd-foot{margin-top:14px;padding-top:10px;border-top:1px dashed var(--border);color:var(--muted);font-size:11px}
.note-card{margin-top:14px;padding:16px 18px;border:1px solid var(--border);border-radius:14px;background:#fbfdfe;color:var(--muted);font-size:12.5px}
.note-card a{color:var(--indigo)}
.card{padding:24px;border:1px solid var(--border);border-radius:16px;background:#fff;box-shadow:0 10px 26px rgba(25,72,78,.06);margin:20px 0}
.card h2{margin:0 0 14px;font-size:19px;font-weight:900;border-bottom:2px solid var(--cyan);padding-bottom:8px}
.card h1{font-size:24px;margin:0 0 12px}
input,select{padding:9px 12px;border:1px solid var(--border);border-radius:10px;font-size:14px}
button{padding:9px 18px;border:0;border-radius:999px;color:#fff;font-weight:800;cursor:pointer;font-size:13px;
  background:linear-gradient(90deg,#0b91a7,#2f6bd8)}
button.ghost{background:#fff;color:var(--ink);border:1px solid var(--border)}
a.xshare{display:inline-block;padding:9px 18px;border-radius:999px;background:#111;color:#fff;
  font-weight:800;text-decoration:none;font-size:13px}
table{width:100%;border-collapse:collapse}
td,th{padding:9px 10px;border-bottom:1px solid var(--border);text-align:left;font-size:14px}
th{color:var(--muted);font-size:11px;letter-spacing:.06em;text-transform:uppercase}
.muted{color:var(--muted);font-size:12px}
.status-done{color:#16805f;font-weight:700}.status-pending{color:#b8860b;font-weight:700}.status-failed{color:#c0392b;font-weight:700}
.report-body h1,.report-body h2,.report-body h3{border:0;font-size:19px;margin:18px 0 6px}
a{color:var(--indigo)}
footer{padding:28px 20px 40px;border-top:1px solid var(--border);color:var(--muted);text-align:center;font-size:12px;margin-top:40px}
footer a{color:var(--indigo)}
"""

_HEAD_EXTRA = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Zen+Maru+Gothic:wght@700;900&family=Noto+Sans+JP:wght@400;600;800&display=swap" rel="stylesheet">
<script async src="https://www.googletagmanager.com/gtag/js?id=G-BP0650KDFR"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments)}gtag('js',new Date());gtag('config','G-BP0650KDFR');</script>
"""


def _footer(lang: str) -> str:
    if lang == "en":
        note = "Informational only — not investment advice."
    else:
        note = "本サービスは情報提供のみを目的とし、投資助言ではありません。"
    return (f'<footer>Kurage Finanalyst — <a href="https://kurage.exbridge.jp/">'
            f'{"Kurage Project" if lang == "en" else "Kurageプロジェクト"}</a> · '
            f'<a href="https://github.com/katsushi2441/kfinanalyst" target="_blank" rel="noopener">GitHub</a> · '
            f'built on <a href="https://github.com/katsushi2441/FinRobot" target="_blank" rel="noopener">FinRobot</a> (Apache 2.0) · '
            f'<a href="https://kurage.exbridge.jp/tokusho.php">'
            f'{"Legal notice (Japanese law)" if lang == "en" else "特定商取引法に基づく表記"}</a>'
            f"<br>{note}</footer>")


def _page(title: str, body: str, nav: str = "", lang: str = "ja") -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} | Kurage Finanalyst</title>{_HEAD_EXTRA}<style>{_STYLE}</style></head>
<body><header><div class="bar">
<a class="brandlink disp" href="{BASE}/"><img class="mini-mark" src="{AVATAR_URL}" alt="Kurage">Kurage <em>Finanalyst</em></a>
<nav class="nav">{nav}</nav>
</div></header>
<main>{body}</main>
{_footer(lang)}</body></html>""")


_LP = {
    "ja": {
        "title": "あなたのウォッチリストに、専属AIアナリストを。",
        "tagline": "あなたのウォッチリストに、専属AIアナリストを。",
        "lead": ("気になる銘柄を登録するだけで、Kurageさんが<b>日本語のマーケットレポート</b>を執筆します。"
                 "値動きの整理、テクニカル所見、リスク要因、まとめまで——"
                 "日本株・米国株・暗号資産・FXの4市場に対応。オープンソース（built on FinRobot, Apache 2.0）です。"),
        "cta": "🪼 Xでログインして無料で始める",
        "cta_note": "登録はXログインだけ。ウォッチリスト登録は無料、レポート生成は $0.05/本(x402・ウォレット払い)です。",
        "features_t": "できること",
        "features": [
            ("📈", "日本語のアナリストレポート", "サマリー・価格動向・テクニカル所見・リスク要因・まとめの構成で、自然な日本語のレポートを生成します。"),
            ("🗾", "4市場に対応", "日本株(7203.T)・米国株(AAPL)・暗号資産(BTC-USD)・FX(USDJPY=X)。ウォッチリストは最大10銘柄。"),
            ("🧠", "Kurage brainシリーズ連携", "kcbrain(暗号資産)・kfxbrain(FX)・ksbrain(日本株)の判断APIの所見をレポートに添付できます。"),
            ("🧷", "事実を作らない設計", "取得できたデータだけで書き、無い項目は「データなし」と明示。ハルシネーションを構造で抑えます。"),
            ("🪶", "軽快なAIで毎日回せる", "レポート生成はDeepSeek系の高速モデル。フロンティアモデル不要の設計だから、気軽に何度でも生成できます。"),
            ("🔓", "オープンソース", "日本語アナリスト層はFinRobotの公開forkとして公開。構成もコードも全部見られます。"),
        ],
        "how_t": "使い方は3ステップ",
        "steps": [
            ("Xでログイン", "登録不要。ウォッチリストとレポートはXアカウントごとに分離されます。"),
            ("銘柄を登録", "7203.T や BTC-USD のようにシンボルを入れるだけ。市場を選んで最大10件。"),
            ("レポートを受け取る", "「レポート生成」を押して1〜2分。気に入ったらそのままXでシェアできます。"),
        ],
        "sample_t": "実際の生成例（抜粋）",
        "note": ('Kurage Finanalystは<a href="https://github.com/katsushi2441/FinRobot" target="_blank" rel="noopener">'
                 "FinRobotの日本語ファースト派生fork</a>の上に構築されたオープンソース構成です。"
                 '"FinRobot"はAI4Finance Foundationの商標であり、本サービスは公式製品ではありません。'
                 "本サービスは情報提供のみを目的とし、投資助言ではありません。投資は自己責任で行ってください。"),
        "nav_login": "Xでログイン",
    },
    "en": {
        "title": "A dedicated AI analyst for your watchlist.",
        "tagline": "A DEDICATED AI ANALYST FOR YOUR WATCHLIST",
        "lead": ("Register the symbols you care about and Kurage writes <b>market reports in natural Japanese</b>: "
                 "price action, technical notes, risk factors and a summary. Four markets — JP stocks (7203.T), "
                 "US stocks (AAPL), crypto (BTC-USD) and FX (USDJPY=X). Open architecture, built on FinRobot (Apache 2.0)."),
        "cta": "🪼 Sign in with X — free",
        "cta_note": "X login only. Watchlists are free; report generation costs $0.05 each (x402, paid from your wallet).",
        "features_t": "What it does",
        "features": [
            ("📈", "Analyst reports in Japanese", "Structured as summary, price action, technical notes, risk factors and conclusion — written in natural Japanese."),
            ("🗾", "Four markets", "JP stocks, US stocks, crypto and FX. Up to 10 symbols per watchlist."),
            ("🧠", "Kurage brain family", "Optional judgments from kcbrain (crypto), kfxbrain (FX) and ksbrain (JP equities) can be attached."),
            ("🧷", "No fabricated facts", "Reports use only fetched data; missing items are explicitly marked as unavailable."),
            ("🪶", "Fast, affordable AI", "Reports are generated with fast DeepSeek-class models — no frontier model required."),
            ("🔓", "Open source", "The Japanese analyst layer is a public FinRobot fork; the service itself is on GitHub too."),
        ],
        "how_t": "Three steps",
        "steps": [
            ("Sign in with X", "No registration form. Watchlists and reports are isolated per X account."),
            ("Add symbols", "Type 7203.T or BTC-USD, pick the market, up to 10 symbols."),
            ("Get the report", "Press generate and wait 1–2 minutes. Share it on X if you like it."),
        ],
        "sample_t": "A real generated report (excerpt)",
        "note": ('Kurage Finanalyst is built on a <a href="https://github.com/katsushi2441/FinRobot" target="_blank" '
                 'rel="noopener">Japanese-first derivative fork of FinRobot</a> (Apache 2.0). "FinRobot" is a trademark '
                 "of AI4Finance Foundation; this service is an independent derivative, not the official FinRobot product. "
                 "Informational only — not investment advice."),
        "nav_login": "Sign in with X",
    },
}

_SAMPLE_JA = """
<div class="report-demo">
  <div class="rd-head"><span class="rd-badge">AI REPORT</span><h4 class="disp">銘柄レポート：トヨタ自動車 (7203.T)</h4></div>
  <h5>1. サマリー</h5>
  <p>トヨタ自動車は、直近で堅調な上昇トレンドを形成しており、5日間の騰落率でもプラス圏を維持しています。PERは約10.6倍と割安感があり、3%を超える配当利回りも魅力的な水準です。</p>
  <h5>2. 価格動向</h5>
  <p>直近5日間で+5.97%と、短期的には強い買い意欲が見て取れます。期間内の高値（3,224.0円）に近い水準まで推移しており、上値を追う展開となっています。</p>
  <div class="rd-foot">{foot}</div>
</div>"""


def _login_page(lang: str = "ja") -> HTMLResponse:
    lang = "en" if lang == "en" else "ja"
    t = _LP[lang]
    features = "".join(
        f'<div class="fcard"><span class="ic">{ic}</span><b>{b}</b><p>{p}</p></div>'
        for ic, b, p in t["features"])
    steps = "".join(f"<div class='step'><b>{b}</b><p>{p}</p></div>" for b, p in t["steps"])
    sample_foot = ("※本サービスが実際に生成したレポートの抜粋です。AIによる自動生成で、投資助言ではありません。"
                   if lang == "ja" else
                   "Excerpt from a report actually generated by this service. AI-generated, informational only — not investment advice.")
    other = "en" if lang == "ja" else "ja"
    nav = (f'<a href="{BASE}/?lang=ja" class="{"on" if lang == "ja" else ""}">日本語</a>'
           f'<a href="{BASE}/?lang=en" class="{"on" if lang == "en" else ""}">English</a>'
           f'<a href="{BASE}?login=1">{t["nav_login"]}</a>')
    body = f"""
<section class="hero">
  <img class="mark" src="{AVATAR_URL}" alt="Kurage">
  <h1 class="disp">Kurage <em>Finanalyst</em></h1>
  <span class="tagline disp">{t["tagline"]}</span>
  <p class="lead">{t["lead"]}</p>
  <a class="cta disp" href="{BASE}?login=1">{t["cta"]}</a>
  <span class="cta-note">{t["cta_note"]}</span>
</section>
<h2 class="sec disp">FEATURES</h2><h3 class="sec-title disp">{t["features_t"]}</h3>
<div class="grid3">{features}</div>
<h2 class="sec disp">HOW IT WORKS</h2><h3 class="sec-title disp">{t["how_t"]}</h3>
<div class="steps">{steps}</div>
<h2 class="sec disp">SAMPLE</h2><h3 class="sec-title disp">{t["sample_t"]}</h3>
{_SAMPLE_JA.format(foot=sample_foot)}
<div class="note-card">{t["note"]}</div>
<section class="hero" style="padding:44px 0 8px">
  <a class="cta disp" href="{BASE}?login=1">{t["cta"]}</a>
  <span class="cta-note">{t["cta_note"]}</span>
</section>"""
    resp = _page(t["title"], body, nav=nav, lang=lang)
    resp.set_cookie("kfina_lang", lang, max_age=31536000, path="/")
    return resp


def _user(x_user: str | None, token: str | None) -> dict:
    if not PROXY_TOKEN or token != PROXY_TOKEN or not x_user:
        raise HTTPException(status_code=401, detail="login required")
    return store.get_or_create_user(x_user)


def _share_url(text: str) -> str:
    return ("https://x.com/intent/post?" +
            urllib.parse.urlencode({"text": text, "url": LP_URL}))


def _resolve_lang(lang: str, cookie_lang: str | None) -> str:
    if lang in ("ja", "en"):
        return lang
    return "en" if cookie_lang == "en" else "ja"


_APP_NAV = (f'<a href="{BASE}/dashboard">ダッシュボード</a>'
            f'<a href="{BASE}?logout=1">ログアウト</a>')


@app.get("/health")
def health():
    return {"status": "ok", "service": "kfinanalyst"}




@app.post("/v1/report")
def machine_report(payload: dict = Body(...), x_api_key: str | None = Header(default=None)):
    """Bankr x402課金レール専用($0.05/本)。Bankrハンドラだけが内部トークンを持つ。"""
    if not API_TOKEN or x_api_key != API_TOKEN:
        raise HTTPException(status_code=401, detail="invalid api key")
    symbol = str(payload.get("symbol") or "").strip()
    market = str(payload.get("market") or "stock").strip()
    username = str(payload.get("username") or "").strip() or None
    if not symbol or len(symbol) > 20:
        raise HTTPException(status_code=400, detail="symbol is required (max 20 chars)")
    if market not in ("stock", "crypto", "fx"):
        raise HTTPException(status_code=400, detail="market must be stock|crypto|fx")
    try:
        result = analyst_service.generate_paid_report(symbol, market, username)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"report generation failed: {str(exc)[:300]}")
    return {
        "ok": True, "symbol": symbol, "market": market,
        "report_id": result["report_id"], "report_markdown": result["content"],
        "language": "ja",
        "disclaimer": "AI-generated, informational only, not investment advice.",
    }


def _fetch_x402_challenge(symbol: str, market: str, username: str):
    """Bankrエンドポイントを無支払いで叩き、402チャレンジ(accepts[])を取得する。"""
    try:
        resp = requests.post(f"{BANKR_SERVICE_URL}/report",
                             json={"symbol": symbol, "market": market, "username": username},
                             timeout=30)
    except Exception as exc:
        return None, f"Bankr endpoint unreachable: {exc}"
    if resp.status_code != 402:
        return None, f"unexpected status {resp.status_code} from Bankr: {resp.text[:200]}"
    try:
        return resp.json(), None
    except Exception:
        return None, "invalid 402 challenge from Bankr"


@app.get("/", response_class=HTMLResponse)
def index(lang: str = "",
          x_kfinanalyst_user: str | None = Header(default=None),
          x_kfinanalyst_token: str | None = Header(default=None),
          kfina_lang: str | None = Cookie(default=None)):
    resolved = _resolve_lang(lang, kfina_lang)
    try:
        _user(x_kfinanalyst_user, x_kfinanalyst_token)
    except HTTPException:
        return _login_page(resolved)
    if lang:  # ログイン済みでも言語切替リンクからはLPを見せる
        return _login_page(resolved)
    return RedirectResponse(f"{BASE}/dashboard", status_code=302)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(need_wallet: str = "",
              x_kfinanalyst_user: str | None = Header(default=None),
              x_kfinanalyst_token: str | None = Header(default=None),
              kfina_lang: str | None = Cookie(default=None)):
    try:
        user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    except HTTPException:
        return _login_page(_resolve_lang("", kfina_lang))
    watches = store.list_watch(user["id"])
    reports = store.list_reports(user["id"])
    watch_rows = "".join(
        f"<tr><td><b>{html.escape(w['symbol'])}</b></td><td>{w['market']}</td>"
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
        f"<td><b>{html.escape(r['symbol'])}</b></td>"
        f"<td class='status-{r['status']}'>{r['status']}</td>"
        f"<td class='muted'>{r['created_at'][:16]}</td></tr>"
        for r in reports) or "<tr><td colspan=4 class='muted'>まだレポートがありません</td></tr>"
    wallet = html.escape(user.get("wallet_address") or "")
    share = _share_url("Kurage Finanalyst でAIアナリストに銘柄レポートを書かせています 🪼📈")
    is_admin = user["x_username"] == analyst_service.ADMIN_USERNAME
    price_note = ("" if is_admin else
                  f"レポート生成は <b>{REPORT_PRICE_LABEL}</b> / 本（Bankr x402・紐づけウォレットから支払い）。")
    wallet_alert = ""
    if need_wallet:
        wallet_alert = ('<div class="card" style="border-color:#e7c07a;background:#fffaf0">'
                        f'<h2 class="disp">ウォレット設定が必要です</h2>'
                        f'<p>レポート生成は有料（{REPORT_PRICE_LABEL}/本）です。'
                        "下の<b>ウォレット連携</b>で支払いに使う0xアドレスを保存してから、もう一度お試しください。</p></div>")
    body = f"""
<div class="card"><h1 class="disp">@{html.escape(user['x_username'])} さんのダッシュボード</h1>
<p><a class="xshare" href="{html.escape(share)}" target="_blank" rel="noopener">𝕏 このサービスを紹介する</a></p></div>
{wallet_alert}<div class="card"><h2 class="disp">ウォッチリスト ({len(watches)}/{MAX_WATCH})</h2>
<p class="muted">{price_note}</p>
<form method="post" action="{BASE}/api/watch">
<input name="symbol" placeholder="例: 7203.T / AAPL / BTC-USD" required>
<select name="market"><option value="stock">株式</option>
<option value="crypto">暗号資産</option><option value="fx">FX</option></select>
<button>追加</button></form>
<table><tr><th>シンボル</th><th>市場</th><th>操作</th></tr>{watch_rows}</table></div>
<div class="card"><h2 class="disp">レポート履歴</h2>
<table><tr><th>ID</th><th>シンボル</th><th>状態</th><th>作成</th></tr>{report_rows}</table>
<p class="muted">生成には1〜2分かかります。pendingの場合はページを再読み込みしてください。</p></div>
<div class="card"><h2 class="disp">ウォレット連携(任意)</h2>
<p class="muted">レポート生成のx402支払い(Bankr / Base USDC)に使用するウォレットです。ウォッチリスト登録・レポート閲覧は無料です。</p>
<form method="post" action="{BASE}/api/wallet">
<input name="address" placeholder="0x…(空欄で解除)" value="{wallet}" style="width:420px;max-width:100%">
<button>保存</button></form></div>
<p class="muted">本サービスは情報提供のみを目的とし、投資助言ではありません。投資は自己責任で行ってください。</p>"""
    return _page("ダッシュボード", body, nav=_APP_NAV)


@app.post("/api/watch")
def watch(symbol: str = Form(...), market: str = Form("stock"),
          x_kfinanalyst_user: str | None = Header(default=None),
          x_kfinanalyst_token: str | None = Header(default=None)):
    user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    if len(store.list_watch(user["id"])) >= MAX_WATCH:
        return _page("上限", f'<div class="card"><p>ウォッチリストは{MAX_WATCH}件までです。</p>'
                             f"<a href='{BASE}/dashboard'>戻る</a></div>", nav=_APP_NAV)
    try:
        store.add_watch(user["id"], symbol, market)
    except ValueError as exc:
        return _page("エラー", f'<div class="card"><p>{html.escape(str(exc))}</p>'
                              f"<a href='{BASE}/dashboard'>戻る</a></div>", nav=_APP_NAV)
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
                              f"<a href='{BASE}/dashboard'>戻る</a></div>", nav=_APP_NAV)
    return RedirectResponse(f"{BASE}/dashboard", status_code=302)


@app.post("/api/report")
def request_report(symbol: str = Form(...), market: str = Form("stock"),
                   x_kfinanalyst_user: str | None = Header(default=None),
                   x_kfinanalyst_token: str | None = Header(default=None)):
    user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    symbol = symbol.strip()

    if user["x_username"] == analyst_service.ADMIN_USERNAME:
        # 運営内部のみ無料(ローカルLLM)。一般ユーザーは必ずx402課金レール
        report_id = store.create_report(user["id"], symbol, market)
        thread = threading.Thread(
            target=analyst_service.generate_report,
            args=(report_id, symbol, market, user["x_username"]),
            daemon=True)
        thread.start()
        return RedirectResponse(f"{BASE}/report/{report_id}", status_code=302)

    if not user.get("wallet_address"):
        return RedirectResponse(f"{BASE}/dashboard?need_wallet=1", status_code=302)

    challenge, err = _fetch_x402_challenge(symbol, market, user["x_username"])
    if challenge is None:
        return _page("エラー", f'<div class="card"><h1 class="disp">課金レールに接続できません</h1>'
                              f"<p class='muted'>{html.escape(err or '')}</p>"
                              f"<a href='{BASE}/dashboard'>ダッシュボードへ</a></div>", nav=_APP_NAV)
    return _payment_page(user, symbol, market, challenge)


@app.post("/api/report/pay")
def pay_report(payload: dict = Body(...),
               x_kfinanalyst_user: str | None = Header(default=None),
               x_kfinanalyst_token: str | None = Header(default=None)):
    """ブラウザで署名したx402支払いをBankrへ中継し、生成結果のreport_idを返す。"""
    user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    payment = payload.get("payment")
    symbol = str(payload.get("symbol") or "").strip()
    market = str(payload.get("market") or "stock").strip()
    if not payment or not symbol:
        return JSONResponse({"ok": False, "error": "payment and symbol are required"}, status_code=400)
    x_payment = base64.b64encode(
        jsonlib.dumps(payment, separators=(",", ":")).encode("utf-8")).decode("ascii")
    try:
        resp = requests.post(
            f"{BANKR_SERVICE_URL}/report",
            json={"symbol": symbol, "market": market, "username": user["x_username"]},
            headers={"X-PAYMENT": x_payment},
            timeout=280)
    except Exception as exc:
        return JSONResponse({"ok": False, "error": f"課金レール接続エラー: {exc}"}, status_code=502)
    if resp.status_code == 402:
        return JSONResponse({"ok": False,
                             "error": "支払いが受理されませんでした(残高・ネットワークをご確認ください)",
                             "detail": resp.text[:300]}, status_code=402)
    if resp.status_code != 200:
        return JSONResponse({"ok": False, "error": f"生成に失敗しました (status {resp.status_code})",
                             "detail": resp.text[:300]}, status_code=502)
    try:
        data = resp.json()
        report_id = data.get("report_id")
    except Exception:
        report_id = None
    if not report_id:
        return JSONResponse({"ok": False, "error": "生成結果の保存を確認できませんでした"}, status_code=502)
    return {"ok": True, "report_id": report_id, "redirect": f"{BASE}/report/{report_id}"}


def _payment_page(user: dict, symbol: str, market: str, challenge: dict) -> HTMLResponse:
    wallet = user.get("wallet_address") or ""
    challenge_js = jsonlib.dumps(challenge, ensure_ascii=False)
    body = f"""
<div class="card"><h1 class="disp">レポート生成の支払い</h1>
<table>
<tr><th>シンボル</th><td><b>{html.escape(symbol)}</b> ({html.escape(market)})</td></tr>
<tr><th>価格</th><td><b>{REPORT_PRICE_LABEL}</b> / 1レポート</td></tr>
<tr><th>支払い</th><td>Bankr x402 (Base / USDC)</td></tr>
<tr><th>紐づけウォレット</th><td><code>{html.escape(wallet)}</code></td></tr>
</table>
<p style="margin-top:16px"><button class="cta disp" id="payBtn">🪼 ウォレットで支払って生成する</button></p>
<p class="muted" id="payStatus">MetaMask等のBase対応ウォレットで署名します。支払い後、生成に1〜2分かかります。</p>
<a href="{BASE}/dashboard">キャンセルしてダッシュボードへ</a></div>
<script>
const CHALLENGE = {challenge_js};
const LINKED = "{wallet}".toLowerCase();
const PAY_URL = "{BASE}/api/report/pay";
const SYMBOL = {jsonlib.dumps(symbol)};
const MARKET = {jsonlib.dumps(market)};
const st = (m) => document.getElementById("payStatus").textContent = m;
document.getElementById("payBtn").addEventListener("click", async () => {{
  try {{
    if (!window.ethereum) {{ st("ウォレット拡張(MetaMask等)が見つかりません"); return; }}
    const accs = await window.ethereum.request({{method: "eth_requestAccounts"}});
    const acct = accs[0];
    if (LINKED && acct.toLowerCase() !== LINKED)
      st("注意: 接続中のウォレットが紐づけアドレスと異なります(このウォレットから支払います)");
    try {{ await window.ethereum.request({{method: "wallet_switchEthereumChain",
      params: [{{chainId: "0x2105"}}]}}); }} catch (e) {{}}
    const acc = (CHALLENGE.accepts || []).find(a => a.scheme === "exact") || (CHALLENGE.accepts || [])[0];
    if (!acc) {{ st("支払い条件を取得できませんでした"); return; }}
    const rand = new Uint8Array(32); crypto.getRandomValues(rand);
    const nonce = "0x" + Array.from(rand).map(b => b.toString(16).padStart(2, "0")).join("");
    const auth = {{ from: acct, to: acc.payTo, value: String(acc.maxAmountRequired),
      validAfter: "0", validBefore: String(Math.floor(Date.now()/1000) + (acc.maxTimeoutSeconds || 600)),
      nonce: nonce }};
    const typed = {{
      types: {{
        EIP712Domain: [{{name:"name",type:"string"}},{{name:"version",type:"string"}},
          {{name:"chainId",type:"uint256"}},{{name:"verifyingContract",type:"address"}}],
        TransferWithAuthorization: [{{name:"from",type:"address"}},{{name:"to",type:"address"}},
          {{name:"value",type:"uint256"}},{{name:"validAfter",type:"uint256"}},
          {{name:"validBefore",type:"uint256"}},{{name:"nonce",type:"bytes32"}}]
      }},
      domain: {{ name: (acc.extra && acc.extra.name) || "USD Coin",
        version: (acc.extra && acc.extra.version) || "2",
        chainId: 8453, verifyingContract: acc.asset }},
      primaryType: "TransferWithAuthorization", message: auth }};
    st("ウォレットで署名してください…");
    const sig = await window.ethereum.request({{method: "eth_signTypedData_v4",
      params: [acct, JSON.stringify(typed)]}});
    const payment = {{ x402Version: CHALLENGE.x402Version || 1, scheme: acc.scheme,
      network: acc.network, payload: {{ signature: sig, authorization: auth }} }};
    st("支払いを送信し、レポートを生成しています(1〜2分)…");
    const r = await fetch(PAY_URL, {{method: "POST",
      headers: {{"Content-Type": "application/json"}},
      body: JSON.stringify({{payment: payment, symbol: SYMBOL, market: MARKET}})}});
    const d = await r.json();
    if (d.ok) {{ location.href = d.redirect; }}
    else {{ st("エラー: " + (d.error || "不明") + (d.detail ? " / " + d.detail : "")); }}
  }} catch (e) {{ st("エラー: " + (e && e.message ? e.message : e)); }}
}});
</script>"""
    return _page("支払い", body, nav=_APP_NAV)


@app.get("/report/{report_id}", response_class=HTMLResponse)
def view_report(report_id: int,
                x_kfinanalyst_user: str | None = Header(default=None),
                x_kfinanalyst_token: str | None = Header(default=None),
                kfina_lang: str | None = Cookie(default=None)):
    try:
        user = _user(x_kfinanalyst_user, x_kfinanalyst_token)
    except HTTPException:
        return _login_page(_resolve_lang("", kfina_lang))
    report = store.get_report(user["id"], report_id)
    if not report:
        raise HTTPException(status_code=404)
    if report["status"] == "pending":
        body = ('<div class="card"><h1 class="disp">生成中…</h1><p>AIアナリストが執筆しています。'
                "1〜2分ほどでこのページを再読み込みしてください。</p>"
                f"<p class='muted'>{html.escape(report['symbol'])} / {report['market']}</p></div>")
    elif report["status"] == "failed":
        body = (f'<div class="card"><h1 class="disp">生成に失敗しました</h1>'
                f"<p class='muted'>{html.escape(report.get('error') or '')}</p>"
                f"<a href='{BASE}/dashboard'>ダッシュボードへ</a></div>")
    else:
        rendered = md.markdown(report["content_md"] or "", extensions=["tables"])
        share = _share_url(
            f"{report['symbol']} のAIアナリストレポートを Kurage Finanalyst で生成しました 🪼📈")
        body = (f'<div class="card report-body">{rendered}</div>'
                f"<p><a class='xshare' href='{html.escape(share)}' target='_blank' rel='noopener'>"
                "𝕏 このレポートをシェア</a></p>"
                "<p class='muted'>本レポートはAIによる自動生成です。情報提供のみを目的とし、"
                f"投資助言ではありません。</p><a href='{BASE}/dashboard'>ダッシュボードへ</a>")
    return _page(f"レポート #{report_id}", body, nav=_APP_NAV)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
