# coding: utf-8
"""kfinanalyst テナント台帳 (sqlite)。

kfreqaihl(tenant_store.py)と同じ方式B: 複数ユーザーの行を1つのsqliteに持つ。
認証はkurage.exbridge.jp側の共通Xログイン(AIxSNS OAuth2)が済ませ、
PHPプロキシが検証済みXユーザー名を信頼ヘッダで渡してくる。
バックエンドはx_usernameをキーに行を作るだけ(パスワード・セッションを持たない)。
"""
from __future__ import annotations

import datetime
import os
import re
import sqlite3
import threading

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "kfinanalyst.sqlite")

_lock = threading.Lock()


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        x_username TEXT UNIQUE NOT NULL,
        display_name TEXT NOT NULL,
        wallet_address TEXT,
        tier TEXT NOT NULL DEFAULT 'free',
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS watchlist (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        symbol TEXT NOT NULL,
        market TEXT NOT NULL DEFAULT 'stock',
        created_at TEXT NOT NULL,
        UNIQUE(user_id, symbol)
    );
    CREATE TABLE IF NOT EXISTS reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        symbol TEXT NOT NULL,
        market TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        content_md TEXT,
        error TEXT,
        created_at TEXT NOT NULL,
        finished_at TEXT
    );
    """)
    return conn


def get_or_create_user(x_username: str) -> dict:
    """共通Xログイン済みユーザー名から行を取得(無ければ作成)."""
    x_username = str(x_username or "").strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", x_username):
        raise ValueError("Xユーザー名が不正です")
    with _lock:
        conn = _conn()
        row = conn.execute("SELECT * FROM users WHERE x_username=?", (x_username,)).fetchone()
        if not row:
            conn.execute(
                "INSERT INTO users (x_username, display_name, created_at) VALUES (?,?,?)",
                (x_username, x_username, _now()))
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE x_username=?", (x_username,)).fetchone()
        conn.close()
    return dict(row)


def set_wallet(user_id: int, address: str) -> None:
    address = str(address or "").strip()
    if address and not re.fullmatch(r"0x[0-9a-fA-F]{40}", address):
        raise ValueError("ウォレットアドレスは 0x + 40桁の16進数で入力してください")
    with _lock:
        conn = _conn()
        conn.execute("UPDATE users SET wallet_address=? WHERE id=?", (address or None, user_id))
        conn.commit()
        conn.close()


def add_watch(user_id: int, symbol: str, market: str) -> None:
    symbol = symbol.strip()
    if not symbol or len(symbol) > 20:
        raise ValueError("シンボルが不正です")
    if market not in ("stock", "crypto", "fx"):
        raise ValueError("marketはstock/crypto/fxのいずれかです")
    with _lock:
        conn = _conn()
        conn.execute(
            "INSERT OR IGNORE INTO watchlist (user_id, symbol, market, created_at) VALUES (?,?,?,?)",
            (user_id, symbol, market, _now()))
        conn.commit()
        conn.close()


def remove_watch(user_id: int, symbol: str) -> None:
    with _lock:
        conn = _conn()
        conn.execute("DELETE FROM watchlist WHERE user_id=? AND symbol=?", (user_id, symbol))
        conn.commit()
        conn.close()


def list_watch(user_id: int) -> list[dict]:
    conn = _conn()
    rows = conn.execute(
        "SELECT symbol, market, created_at FROM watchlist WHERE user_id=? ORDER BY id",
        (user_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def create_report(user_id: int, symbol: str, market: str) -> int:
    with _lock:
        conn = _conn()
        cur = conn.execute(
            "INSERT INTO reports (user_id, symbol, market, created_at) VALUES (?,?,?,?)",
            (user_id, symbol, market, _now()))
        conn.commit()
        report_id = cur.lastrowid
        conn.close()
    return report_id


def finish_report(report_id: int, content_md: str | None, error: str | None) -> None:
    with _lock:
        conn = _conn()
        conn.execute(
            "UPDATE reports SET status=?, content_md=?, error=?, finished_at=? WHERE id=?",
            ("done" if content_md else "failed", content_md, error, _now(), report_id))
        conn.commit()
        conn.close()


def get_report(user_id: int, report_id: int) -> dict | None:
    conn = _conn()
    row = conn.execute("SELECT * FROM reports WHERE id=? AND user_id=?",
                       (report_id, user_id)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_reports(user_id: int, limit: int = 30) -> list[dict]:
    conn = _conn()
    rows = conn.execute(
        "SELECT id, symbol, market, status, created_at, finished_at FROM reports"
        " WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]
