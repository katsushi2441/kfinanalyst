# coding: utf-8
"""kfinanalyst テナント台帳 (sqlite)。

kfreqaihl(tenant_store.py)と同じ方式B: 複数ユーザーの行を1つのsqliteに持つ。
認証はメール+パスワード(scrypt)とHttpOnlyセッションクッキー。
"""
from __future__ import annotations

import datetime
import hashlib
import os
import secrets
import sqlite3
import threading

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "kfinanalyst.sqlite")
SESSION_DAYS = 30

_lock = threading.Lock()


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        salt TEXT NOT NULL,
        display_name TEXT NOT NULL,
        tier TEXT NOT NULL DEFAULT 'free',
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        expires_at TEXT NOT NULL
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


def _hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1).hex()


def create_user(email: str, password: str, display_name: str) -> dict:
    email = email.strip().lower()
    if not email or "@" not in email:
        raise ValueError("メールアドレスが不正です")
    if len(password) < 8:
        raise ValueError("パスワードは8文字以上にしてください")
    salt = os.urandom(16)
    with _lock:
        conn = _conn()
        try:
            conn.execute(
                "INSERT INTO users (email, password_hash, salt, display_name, created_at)"
                " VALUES (?,?,?,?,?)",
                (email, _hash(password, salt), salt.hex(), display_name or email.split("@")[0], _now()),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise ValueError("このメールアドレスは登録済みです")
        finally:
            conn.close()
    return login(email, password)


def login(email: str, password: str) -> dict:
    email = email.strip().lower()
    with _lock:
        conn = _conn()
        row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not row or _hash(password, bytes.fromhex(row["salt"])) != row["password_hash"]:
            conn.close()
            raise ValueError("メールアドレスまたはパスワードが違います")
        token = secrets.token_urlsafe(32)
        expires = (datetime.datetime.now(datetime.timezone.utc)
                   + datetime.timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
        conn.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?,?,?)",
                     (token, row["id"], expires))
        conn.commit()
        conn.close()
    return {"token": token, "user_id": row["id"], "display_name": row["display_name"]}


def logout(token: str) -> None:
    with _lock:
        conn = _conn()
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))
        conn.commit()
        conn.close()


def user_by_token(token: str) -> dict | None:
    if not token:
        return None
    conn = _conn()
    row = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id"
        " WHERE s.token=? AND s.expires_at > ?", (token, _now())).fetchone()
    conn.close()
    return dict(row) if row else None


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
