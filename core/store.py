"""Persistence adapters: local SQLite for development and Supabase Postgres for deployment."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteStore:
    def __init__(self, path: str = "clearprop_local.db") -> None:
        self.path = path
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS import_batches (
                id TEXT PRIMARY KEY, created_at TEXT NOT NULL, source_name TEXT NOT NULL,
                total_records INTEGER NOT NULL, summary_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS property_records (
                id TEXT PRIMARY KEY, batch_id TEXT NOT NULL, record_id TEXT NOT NULL,
                raw_record TEXT NOT NULL, normalized_record TEXT NOT NULL, issues TEXT NOT NULL,
                changes TEXT NOT NULL, duplicate_group TEXT, duplicate_type TEXT,
                status TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id TEXT PRIMARY KEY, batch_id TEXT NOT NULL, record_pk TEXT NOT NULL,
                action TEXT NOT NULL, actor TEXT NOT NULL, before_json TEXT, after_json TEXT,
                reason TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_records_batch ON property_records(batch_id);
            CREATE INDEX IF NOT EXISTS idx_records_status ON property_records(status);
            """)

    def create_batch(self, source_name: str, records: list[dict[str, Any]], summary: dict[str, Any]) -> str:
        batch_id = str(uuid.uuid4())
        created = now_iso()
        with self._connect() as conn:
            conn.execute("INSERT INTO import_batches VALUES (?,?,?,?,?)", (batch_id, created, source_name, len(records), json.dumps(summary)))
            for item in records:
                pk = str(uuid.uuid4())
                conn.execute("""INSERT INTO property_records
                    (id,batch_id,record_id,raw_record,normalized_record,issues,changes,duplicate_group,duplicate_type,status,updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (
                    pk, batch_id, item["record_id"], json.dumps(item["raw_record"]),
                    json.dumps(item["normalized_record"]), json.dumps(item["issues"]),
                    json.dumps(item["changes"]), item.get("duplicate_group"), item.get("duplicate_type"),
                    item["status"], created))
        return batch_id

    def list_batches(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM import_batches ORDER BY created_at DESC").fetchall()
        return [{**dict(r), "summary": json.loads(r["summary_json"])} for r in rows]

    def list_records(self, batch_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM property_records WHERE 1=1"
        args: list[Any] = []
        if batch_id:
            sql += " AND batch_id=?"; args.append(batch_id)
        if status:
            sql += " AND status=?"; args.append(status)
        sql += " ORDER BY updated_at DESC, record_id"
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [self._decode(r) for r in rows]

    @staticmethod
    def _decode(row) -> dict[str, Any]:
        d = dict(row)
        for key in ("raw_record", "normalized_record", "issues", "changes"):
            d[key] = json.loads(d[key])
        return d

    def update_record(self, record_pk: str, status: str, normalized: dict[str, Any], issues: list[dict[str, Any]], actor: str, reason: str) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM property_records WHERE id=?", (record_pk,)).fetchone()
            if not row:
                raise ValueError("Record not found")
            before = {"status": row["status"], "normalized_record": json.loads(row["normalized_record"]), "issues": json.loads(row["issues"])}
            conn.execute("UPDATE property_records SET status=?, normalized_record=?, issues=?, updated_at=? WHERE id=?", (status, json.dumps(normalized), json.dumps(issues), now_iso(), record_pk))
            conn.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?,?,?)", (
                str(uuid.uuid4()), row["batch_id"], record_pk, "review", actor,
                json.dumps(before), json.dumps({"status": status, "normalized_record": normalized, "issues": issues}), reason, now_iso()))

    def audit_for_batch(self, batch_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM audit_log WHERE batch_id=? ORDER BY created_at DESC", (batch_id,)).fetchall()
        events = []
        for row in rows:
            event = dict(row)
            event["before_state"] = json.loads(event.pop("before_json")) if event.get("before_json") else None
            event["after_state"] = json.loads(event.pop("after_json")) if event.get("after_json") else None
            events.append(event)
        return events


class SupabaseStore:
    def __init__(self, url: str, key: str) -> None:
        from supabase import create_client
        self.client = create_client(url, key)

    def create_batch(self, source_name: str, records: list[dict[str, Any]], summary: dict[str, Any]) -> str:
        batch_id = str(uuid.uuid4())
        self.client.table("import_batches").insert({"id": batch_id, "source_name": source_name, "total_records": len(records), "summary": summary}).execute()
        rows = []
        for item in records:
            rows.append({
                "id": str(uuid.uuid4()), "batch_id": batch_id, "record_id": item["record_id"],
                "raw_record": item["raw_record"], "normalized_record": item["normalized_record"],
                "issues": item["issues"], "changes": item["changes"],
                "duplicate_group": item.get("duplicate_group"), "duplicate_type": item.get("duplicate_type"),
                "status": item["status"],
            })
        for start in range(0, len(rows), 100):
            self.client.table("property_records").insert(rows[start:start+100]).execute()
        return batch_id

    def list_batches(self) -> list[dict[str, Any]]:
        return self.client.table("import_batches").select("*").order("created_at", desc=True).execute().data or []

    def list_records(self, batch_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        query = self.client.table("property_records").select("*")
        if batch_id: query = query.eq("batch_id", batch_id)
        if status: query = query.eq("status", status)
        return query.order("created_at", desc=True).execute().data or []

    def update_record(self, record_pk: str, status: str, normalized: dict[str, Any], issues: list[dict[str, Any]], actor: str, reason: str) -> None:
        current = self.client.table("property_records").select("*").eq("id", record_pk).single().execute().data
        if not current:
            raise ValueError("Record not found")
        self.client.table("property_records").update({"status": status, "normalized_record": normalized, "issues": issues, "updated_at": now_iso()}).eq("id", record_pk).execute()
        self.client.table("audit_log").insert({
            "id": str(uuid.uuid4()), "batch_id": current["batch_id"], "record_pk": record_pk,
            "action": "review", "actor": actor, "before_state": {
                "status": current["status"], "normalized_record": current["normalized_record"], "issues": current["issues"]},
            "after_state": {"status": status, "normalized_record": normalized, "issues": issues}, "reason": reason,
        }).execute()

    def audit_for_batch(self, batch_id: str) -> list[dict[str, Any]]:
        return self.client.table("audit_log").select("*").eq("batch_id", batch_id).order("created_at", desc=True).execute().data or []


def build_store(secrets: Any = None):
    """Use Supabase when configured; otherwise use a local SQLite file."""
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_KEY")
    if secrets is not None:
        try:
            url = url or secrets.get("SUPABASE_URL")
            key = key or secrets.get("SUPABASE_KEY")
        except Exception:
            pass
    if url and key:
        return SupabaseStore(url, key), "supabase"
    return SQLiteStore(), "sqlite"
