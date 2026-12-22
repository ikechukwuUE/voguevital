"""SQLite-backed local guideline changes that preserve source corpora."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class PicoPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    population: Optional[str] = None
    intervention: Optional[str] = None
    comparison: Optional[str] = None
    outcome: Optional[str] = None


class GuidelinePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    condition_name: Optional[str] = Field(default=None, max_length=300)
    source: Optional[str] = Field(default=None, max_length=300)
    source_url: Optional[str] = Field(default=None, max_length=2048)
    evidence_level: Optional[str] = Field(default=None, max_length=100)
    recommendation_grade: Optional[str] = Field(default=None, max_length=100)
    introduction: Optional[str] = Field(default=None, max_length=100_000)
    full_text: str = Field(default="", max_length=1_000_000)
    clinical_features: list[str] = Field(default_factory=list, max_length=500)
    investigations: list[str] = Field(default_factory=list, max_length=500)
    treatment_plan: Dict[str, Any] = Field(default_factory=dict)
    pico_elements: Optional[PicoPayload] = None
    differential_diagnoses: list[str] = Field(default_factory=list, max_length=500)
    complications: list[str] = Field(default_factory=list, max_length=500)
    prevention: list[str] = Field(default_factory=list, max_length=500)
    contraindications: list[str] = Field(default_factory=list, max_length=500)
    safety_alerts: list[str] = Field(default_factory=list, max_length=500)
    other_investigations: Optional[str] = Field(default=None, max_length=100_000)
    definitive_treatment: Optional[str] = Field(default=None, max_length=100_000)
    prognosis: Optional[str] = Field(default=None, max_length=100_000)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title must not be blank")
        return value

    @classmethod
    def validate_record(cls, payload: Dict[str, Any]) -> "GuidelinePayload":
        record = cls.model_validate(payload)
        if not (
            record.full_text.strip()
            or record.introduction
            or record.clinical_features
            or record.investigations
            or record.treatment_plan
            or record.pico_elements
        ):
            raise ValueError("Provide guideline text or structured clinical content.")
        return record


class GuidelineOverlayStore:
    """Stores administrator-managed additions, overrides, and source tombstones."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            data_dir = Path(__file__).resolve().parent.parent / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            db_path = data_dir / "guidelines.db"
        else:
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _init_schema(self) -> None:
        with self._lock, self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS guideline_changes (
                    record_id TEXT PRIMARY KEY,
                    dataset TEXT NOT NULL CHECK (dataset IN ('nstg', 'epfl')),
                    operation TEXT NOT NULL CHECK (operation IN ('upsert', 'delete')),
                    payload_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    CHECK (
                        (operation = 'delete' AND payload_json IS NULL)
                        OR (operation = 'upsert' AND payload_json IS NOT NULL)
                    )
                );
                CREATE TABLE IF NOT EXISTS guideline_store_meta (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    revision INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO guideline_store_meta (singleton, revision)
                VALUES (1, 0);
                """
            )

    @staticmethod
    def new_record_id() -> str:
        return f"managed:{uuid4()}"

    def get_change(self, record_id: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM guideline_changes WHERE record_id = ?",
                (record_id,),
            ).fetchone()
        return self._deserialize(row) if row else None

    def list_changes(self) -> Dict[str, Dict[str, Any]]:
        with self._lock, self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM guideline_changes ORDER BY record_id"
            ).fetchall()
        return {row["record_id"]: self._deserialize(row) for row in rows}

    def revision(self) -> int:
        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT revision FROM guideline_store_meta WHERE singleton = 1"
            ).fetchone()
        return int(row["revision"])

    def save(
        self,
        record_id: str,
        dataset: str,
        payload: Dict[str, Any],
    ) -> None:
        validated = GuidelinePayload.validate_record(payload)
        self._write_change(
            record_id=record_id,
            dataset=dataset,
            operation="upsert",
            payload=validated.model_dump(mode="json"),
        )

    def tombstone(self, record_id: str, dataset: str) -> None:
        self._write_change(
            record_id=record_id,
            dataset=dataset,
            operation="delete",
            payload=None,
        )

    def remove_managed(self, record_id: str) -> bool:
        with self._lock, self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                "DELETE FROM guideline_changes WHERE record_id = ? AND record_id LIKE 'managed:%'",
                (record_id,),
            )
            if cursor.rowcount:
                connection.execute(
                    "UPDATE guideline_store_meta SET revision = revision + 1 WHERE singleton = 1"
                )
            return bool(cursor.rowcount)

    def restore_source(self, record_id: str) -> bool:
        with self._lock, self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                DELETE FROM guideline_changes
                WHERE record_id = ? AND operation = 'delete' AND record_id NOT LIKE 'managed:%'
                """,
                (record_id,),
            )
            if cursor.rowcount:
                connection.execute(
                    "UPDATE guideline_store_meta SET revision = revision + 1 WHERE singleton = 1"
                )
            return bool(cursor.rowcount)

    def _write_change(
        self,
        record_id: str,
        dataset: str,
        operation: str,
        payload: Optional[Dict[str, Any]],
    ) -> None:
        if dataset not in {"nstg", "epfl"}:
            raise ValueError("dataset must be 'nstg' or 'epfl'.")
        if not record_id or len(record_id) > 512 or "\x00" in record_id:
            raise ValueError("record_id is invalid.")

        payload_json = (
            json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            if payload is not None
            else None
        )
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO guideline_changes
                    (record_id, dataset, operation, payload_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(record_id) DO UPDATE SET
                    dataset = excluded.dataset,
                    operation = excluded.operation,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (record_id, dataset, operation, payload_json, now, now),
            )
            connection.execute(
                "UPDATE guideline_store_meta SET revision = revision + 1 WHERE singleton = 1"
            )

    @staticmethod
    def _deserialize(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "record_id": row["record_id"],
            "dataset": row["dataset"],
            "operation": row["operation"],
            "payload": (
                json.loads(row["payload_json"])
                if row["payload_json"] is not None
                else None
            ),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


guideline_store = GuidelineOverlayStore()

__all__ = [
    "GuidelineOverlayStore",
    "GuidelinePayload",
    "ValidationError",
    "guideline_store",
]
