# kfinanalyst — Kurage Finanalyst

**built on FinRobot (Apache 2.0)** — "FinRobot" は AI4Finance Foundation の商標です。
本製品は同財団の公式製品ではなく、名称にも商標を含めません（上流TRADEMARK_POLICY.md準拠）。

会員ごとにウォッチリスト（日本株・米国株・暗号資産・FX）を持ち、AIアナリストが
日本語のマーケットレポートをオンデマンド生成するマルチテナントSaaS。
kfreqaihlと同じ方式B（1プロセス・1sqlite台帳）。

## 公開URL

- LP(英語): https://kfina.exbridge.jp/ ／ 日本語: https://kfina.exbridge.jp/kfinanalyst.html
- アプリ: https://kurage.exbridge.jp/kfinanalyst.php (PHP透過プロキシ → :18351)
  - アプリ側は `KFINANALYST_BASE_PATH=/kfinanalyst.php` で全リンクを前置する
  - ドメイン対応: 正式名=kfinanalyst、LPドメインのみ短縮形kfina(意図的な短縮。tajp方式)

## 構成

- `vendor/FinRobot/` — [katsushi2441/FinRobot](https://github.com/katsushi2441/FinRobot)
  （日本語ファースト派生fork）を固定コミットで配置。`VENDOR_COMMIT` 参照
- `server.py` — FastAPI。**0.0.0.0:18351**（実測で確保した18300番台空きポート）
  - **認証はX(旧Twitter)必須**: kurage.exbridge.jp共通ログイン(AIxSNS OAuth2)を
    public/kfinanalyst.php が確定し、検証済みXユーザー名を
    `X-Kfinanalyst-User` + 共有トークン(`.env` の KFINANALYST_PROXY_TOKEN)で渡す。
    kfreqaihlと同じ「1テナント=1 Xアカウント」
  - ウォッチリスト（最大10件）、レポート生成（バックグラウンドスレッド）、`GET /health`
  - **X投稿(シェア)**: ダッシュボードとレポート画面にWeb Intent
    (x.com/intent/post)のシェアボタン。ユーザー自身のXアカウントから投稿される
  - **ウォレット連携(任意)**: ダッシュボードで0xアドレスを登録。将来のx402課金・
    URLAI特典用で、未設定でも全機能利用可
- `store.py` — sqlite台帳（users/sessions/watchlist/reports）
- `analyst_service.py` — vendorの `finrobot_jp.JapaneseMarketAnalyst` を呼ぶ

## LLMプロバイダ（kfreqaihl/kcbrain/kfxbrainと同じ振り分け）

- 一般ユーザー: **DeepSeek**（x402課金レールと同じ系列。`DEEPSEEK_API_KEY` は `.env`）
- admin（`KFINANALYST_ADMIN`、既定 xb_bittensor）のみ: 運営内部のローカルLLM
- `KFINANALYST_LLM` で全ユーザー強制上書き（検証用）

## セットアップ

```bash
python3.10 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp systemd/kfinanalyst.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now kfinanalyst
```

## 免責

本サービスは情報提供のみを目的とし、投資助言ではありません。
