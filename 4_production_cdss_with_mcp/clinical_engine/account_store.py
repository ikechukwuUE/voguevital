"""SQLite persistence for VogueVital accounts and per-user LLM preferences."""
from __future__ import annotations

from datetime import datetime, timezone
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from werkzeug.security import check_password_hash, generate_password_hash


class AccountStore:
    """Thread-safe account store for password and Google-authenticated users."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            data_dir = Path(__file__).resolve().parent.parent / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            db_path = data_dir / "accounts.db"
        else:
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    password_hash TEXT,
                    google_sub TEXT UNIQUE,
                    is_admin INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS account_llm_settings (
                    account_id INTEGER PRIMARY KEY,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL DEFAULT '',
                    encrypted_api_key TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
                );
                """
            )

    @staticmethod
    def _public_user(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": str(row["id"]),
            "email": row["email"],
            "name": row["name"],
            "is_admin": bool(row["is_admin"]),
        }

    def has_admin(self) -> bool:
        with self._lock, self._connect() as conn:
            return conn.execute(
                "SELECT 1 FROM accounts WHERE is_admin = 1 LIMIT 1"
            ).fetchone() is not None

    def create_password_account(
        self, email: str, name: str, password: str, request_admin: bool = False
    ) -> Dict[str, Any]:
        password_hash = generate_password_hash(password)
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            is_admin = request_admin and conn.execute(
                "SELECT 1 FROM accounts WHERE is_admin = 1 LIMIT 1"
            ).fetchone() is None
            cursor = conn.execute(
                """
                INSERT INTO accounts (email, name, password_hash, is_admin, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (email, name, password_hash, int(is_admin), now),
            )
            row = conn.execute(
                "SELECT * FROM accounts WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._public_user(row)

    def authenticate_password(self, email: str, password: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM accounts WHERE email = ?", (email,)
            ).fetchone()
        if row is None or not row["password_hash"] or not check_password_hash(
            row["password_hash"], password
        ):
            return None
        return self._public_user(row)

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM accounts WHERE id = ?", (user_id,)
            ).fetchone()
        return self._public_user(row) if row else None

    def authenticate_google(
        self, email: str, name: str, google_sub: str, allow_create: bool = True
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM accounts WHERE google_sub = ?", (google_sub,)
            ).fetchone()
            if row:
                return self._public_user(row)

            row = conn.execute(
                "SELECT * FROM accounts WHERE email = ?", (email,)
            ).fetchone()
            if row:
                if row["google_sub"]:
                    raise ValueError("This email is already linked to another Google account.")
                conn.execute(
                    "UPDATE accounts SET google_sub = ? WHERE id = ?",
                    (google_sub, row["id"]),
                )
                row = conn.execute(
                    "SELECT * FROM accounts WHERE id = ?", (row["id"],)
                ).fetchone()
                return self._public_user(row)

            if not allow_create:
                raise ValueError("Registration is currently closed.")
            cursor = conn.execute(
                """
                INSERT INTO accounts (email, name, google_sub, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (email, name, google_sub, now),
            )
            row = conn.execute(
                "SELECT * FROM accounts WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._public_user(row)

    def get_llm_settings(self, user_id: str) -> Dict[str, str]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT provider, model, encrypted_api_key
                FROM account_llm_settings WHERE account_id = ?
                """,
                (user_id,),
            ).fetchone()
        if not row:
            return {}
        return {
            "provider": row["provider"],
            "model": row["model"],
            "encrypted_api_key": row["encrypted_api_key"],
        }

    def save_llm_settings(
        self, user_id: str, provider: str, model: str, encrypted_api_key: str
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO account_llm_settings
                    (account_id, provider, model, encrypted_api_key)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(account_id) DO UPDATE SET
                    provider = excluded.provider,
                    model = excluded.model,
                    encrypted_api_key = excluded.encrypted_api_key
                """,
                (user_id, provider, model, encrypted_api_key),
            )
