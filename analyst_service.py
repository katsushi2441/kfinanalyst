# coding: utf-8
"""vendor/FinRobot(固定コミット)の日本語層を使ったレポート生成サービス.

LLMの既定はローカルgemma4(無料)。KFINANALYST_LLM=deepseek で有料レールに切替
(kcbrain/kfxbrainと同じ二層方針: 無料/内部=gemma、課金=DeepSeek)。
"""
from __future__ import annotations

import os
import sys

_VENDOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor", "FinRobot")
if _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)

from finrobot_jp import JapaneseLLM, JapaneseMarketAnalyst  # noqa: E402

import store  # noqa: E402


def generate_report(report_id: int, symbol: str, market: str) -> None:
    """バックグラウンドスレッドから呼ばれる。結果はreportsテーブルへ."""
    try:
        provider = os.environ.get("KFINANALYST_LLM", "ollama")
        analyst = JapaneseMarketAnalyst(llm=JapaneseLLM(provider=provider))
        content = analyst.report(symbol, market=market)
        if not content or len(content) < 100:
            raise RuntimeError(f"レポートが短すぎます ({len(content or '')} chars)")
        store.finish_report(report_id, content, None)
    except Exception as exc:
        store.finish_report(report_id, None, str(exc)[:500])
