"""
Persistent SQLite Clinical Conversation Memory
==============================================

Stores multi-turn clinical consultations, agent traces, and case summaries
so clinicians can save, browse, resume, and follow up on patient cases.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional
import uuid


class ConversationMemory:
    """Thread-safe SQLite-backed clinical conversation store."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            data_dir = Path(__file__).resolve().parent.parent / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            db_path = data_dir / "conversations.db"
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
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    specialty TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    sender TEXT NOT NULL,
                    text TEXT NOT NULL,
                    agent_trace_json TEXT DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, id);
                """
            )

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _derive_title(text: str) -> str:
        clean = " ".join(text.strip().split())
        if clean.startswith("[") and "]" in clean:
            # Strip optional [17yo Male | BP ...] prefix if followed by clinical text
            after = clean.split("]", 1)[1].strip()
            if after:
                clean = after
        return (clean[:58] + "...") if len(clean) > 58 else (clean or "New Clinical Case")

    def create_conversation(self, title: Optional[str] = None) -> Dict[str, Any]:
        conv_id = uuid.uuid4().hex[:12]
        now = self._now_iso()
        resolved_title = (title or "New Clinical Case").strip()[:80]
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO conversations (id, title, specialty, created_at, updated_at) VALUES (?, ?, '', ?, ?)",
                (conv_id, resolved_title, now, now),
            )
        return {
            "id": conv_id,
            "title": resolved_title,
            "specialty": "",
            "created_at": now,
            "updated_at": now,
            "message_count": 0,
        }

    def list_conversations(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.title, c.specialty, c.created_at, c.updated_at,
                       COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_conversation(self, conv_id: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            c_row = conn.execute(
                "SELECT id, title, specialty, created_at, updated_at FROM conversations WHERE id = ?",
                (conv_id,),
            ).fetchone()
            if not c_row:
                return None
            m_rows = conn.execute(
                """
                SELECT id, role, sender, text, agent_trace_json, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY id ASC
                """,
                (conv_id,),
            ).fetchall()

        messages = []
        for r in m_rows:
            try:
                trace = json.loads(r["agent_trace_json"] or "[]")
            except json.JSONDecodeError:
                trace = []
            messages.append({
                "id": r["id"],
                "role": r["role"],
                "sender": r["sender"],
                "text": r["text"],
                "agent_trace": trace,
                "created_at": r["created_at"],
            })

        conv = dict(c_row)
        conv["message_count"] = len(messages)
        conv["messages"] = messages
        return conv

    def add_message(
        self,
        conv_id: str,
        role: str,
        sender: str,
        text: str,
        agent_trace: Optional[List[Dict[str, Any]]] = None,
        specialty: Optional[str] = None,
    ) -> Dict[str, Any]:
        now = self._now_iso()
        trace_json = json.dumps(agent_trace or [], ensure_ascii=False)
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT id, title FROM conversations WHERE id = ?", (conv_id,)
            ).fetchone()
            if not existing:
                conn.execute(
                    "INSERT INTO conversations (id, title, specialty, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                    (conv_id, self._derive_title(text), specialty or "", now, now),
                )
            else:
                # Auto-title on first user message if still default
                if role == "user" and existing["title"] in ("New Clinical Case", ""):
                    conn.execute(
                        "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                        (self._derive_title(text), now, conv_id),
                    )
                elif specialty:
                    conn.execute(
                        "UPDATE conversations SET specialty = ?, updated_at = ? WHERE id = ?",
                        (specialty, now, conv_id),
                    )
                else:
                    conn.execute(
                        "UPDATE conversations SET updated_at = ? WHERE id = ?",
                        (now, conv_id),
                    )

            cur = conn.execute(
                """
                INSERT INTO messages (conversation_id, role, sender, text, agent_trace_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (conv_id, role, sender, text, trace_json, now),
            )
            msg_id = cur.lastrowid
        return {
            "id": msg_id,
            "conversation_id": conv_id,
            "role": role,
            "sender": sender,
            "text": text,
            "agent_trace": agent_trace or [],
            "created_at": now,
        }

    def delete_conversation(self, conv_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
            return cur.rowcount > 0

    def build_context_summary(self, conv_id: str, max_messages: int = 8) -> str:
        """Build concise prior-turn clinical context for follow-up queries."""
        conv = self.get_conversation(conv_id)
        if not conv or not conv["messages"]:
            return ""
        recent = conv["messages"][-max_messages:]
        lines = ["PRIOR CONVERSATION HISTORY (for follow-up continuity):"]
        for m in recent:
            speaker = "Clinician" if m["role"] == "user" else "CDSS"
            snippet = " ".join(m["text"].split())[:420]
            lines.append(f"- {speaker}: {snippet}")
        return "\n".join(lines)
