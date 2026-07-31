# coding: utf-8
"""vendor/FinRobot(固定コミット)の日本語層を使ったレポート生成サービス.

LLMプロバイダはkfreqaihlと同じユーザー別振り分け:
  admin(KFINANALYST_ADMIN, 既定xb_bittensor) -> ローカルOllama(運営内部)
  一般ユーザー -> DeepSeek(x402課金レールと同じ系列)
KFINANALYST_LLM を設定すると全ユーザーで強制上書き(検証用)。
"""
from __future__ import annotations

import os
import sys

_VENDOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor", "FinRobot")
if _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)

from finrobot_jp import JapaneseLLM, JapaneseMarketAnalyst  # noqa: E402

import store  # noqa: E402

ADMIN_USERNAME = os.environ.get("KFINANALYST_ADMIN", "xb_bittensor")


def provider_for(username: str) -> str:
    forced = os.environ.get("KFINANALYST_LLM", "").strip()
    if forced:
        return forced
    return "ollama" if username == ADMIN_USERNAME else "deepseek"


def generate_report(report_id: int, symbol: str, market: str, username: str) -> None:
    """バックグラウンドスレッドから呼ばれる。結果はreportsテーブルへ."""
    try:
        provider = provider_for(username)
        analyst = JapaneseMarketAnalyst(llm=JapaneseLLM(provider=provider))
        content = analyst.report(symbol, market=market)
        if not content or len(content) < 100:
            raise RuntimeError(f"レポートが短すぎます ({len(content or '')} chars)")
        store.finish_report(report_id, content, None)
    except Exception as exc:
        store.finish_report(report_id, None, str(exc)[:500])


def generate_paid_report(symbol: str, market: str, username: str | None) -> dict:
    """Bankr課金レール(/v1/report)用: DeepSeekで同期生成し、usernameがあれば履歴に保存."""
    analyst = JapaneseMarketAnalyst(llm=JapaneseLLM(provider="deepseek"))
    content = analyst.report(symbol, market=market)
    if not content or len(content) < 100:
        raise RuntimeError(f"report too short ({len(content or '')} chars)")
    report_id = None
    if username:
        user = store.get_or_create_user(username)
        report_id = store.create_report(user["id"], symbol, market)
        store.finish_report(report_id, content, None)
    return {"report_id": report_id, "content": content}
