"""SQLite persistence: CRM shadow, conversation memory, quotes, orders, event dedup,
audit log and run ledger.

Everything is scoped by run_id because every sandbox run brings 1,000 new personas.
State survives crashes: restarting the agent resumes from what is stored here.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from gc_agent.domain.models import Channel, Lead, LeadStatus, Message, Order, Quote

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    is_real INTEGER NOT NULL,
    agent_version TEXT,
    change_note TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    summary TEXT
);
CREATE TABLE IF NOT EXISTS leads (
    run_id TEXT NOT NULL,
    lead_id TEXT NOT NULL,
    status TEXT NOT NULL,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, lead_id)
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    lead_id TEXT NOT NULL,
    channel TEXT NOT NULL,
    direction TEXT NOT NULL,
    body TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_messages_lead ON messages(run_id, lead_id, id);
CREATE TABLE IF NOT EXISTS quotes (
    run_id TEXT NOT NULL,
    quote_id TEXT NOT NULL,
    lead_id TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, quote_id)
);
CREATE INDEX IF NOT EXISTS ix_quotes_lead ON quotes(run_id, lead_id);
CREATE TABLE IF NOT EXISTS orders (
    run_id TEXT NOT NULL,
    lead_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    quote_id TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, lead_id)          -- one order per lead, enforced by the DB too
);
CREATE TABLE IF NOT EXISTS events_seen (
    run_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    processed_at TEXT NOT NULL,
    PRIMARY KEY (run_id, event_id)
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    lead_id TEXT,
    kind TEXT NOT NULL,
    data TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_audit_lead ON audit_log(run_id, lead_id, id);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(SCHEMA)

    # ------------------------------------------------------------------ helpers
    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def _rows(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --------------------------------------------------------------------- runs
    def start_run(self, run_id: str, *, is_real: bool, agent_version: str = "", change_note: str = "") -> None:
        self._exec(
            "INSERT OR IGNORE INTO runs(run_id, is_real, agent_version, change_note, started_at) VALUES (?,?,?,?,?)",
            (run_id, int(is_real), agent_version, change_note, _now()),
        )

    def finish_run(self, run_id: str, summary: dict[str, Any]) -> None:
        self._exec("UPDATE runs SET finished_at=?, summary=? WHERE run_id=?", (_now(), json.dumps(summary), run_id))

    def count_real_runs(self) -> int:
        return self._rows("SELECT COUNT(*) AS n FROM runs WHERE is_real=1")[0]["n"]

    def list_runs(self) -> list[dict[str, Any]]:
        out = []
        for r in self._rows("SELECT * FROM runs ORDER BY started_at"):
            d = dict(r)
            d["summary"] = json.loads(d["summary"]) if d["summary"] else None
            out.append(d)
        return out

    # -------------------------------------------------------------------- leads
    def upsert_lead(self, run_id: str, lead: Lead) -> None:
        self._exec(
            "INSERT INTO leads(run_id, lead_id, status, data, updated_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT(run_id, lead_id) DO UPDATE SET status=excluded.status, data=excluded.data, updated_at=excluded.updated_at",
            (run_id, lead.lead_id, lead.status.value, lead.model_dump_json(), _now()),
        )

    def get_lead(self, run_id: str, lead_id: str) -> Lead | None:
        rows = self._rows("SELECT data FROM leads WHERE run_id=? AND lead_id=?", (run_id, lead_id))
        return Lead.model_validate_json(rows[0]["data"]) if rows else None

    def iter_leads(self, run_id: str) -> Iterator[Lead]:
        for r in self._rows("SELECT data FROM leads WHERE run_id=? ORDER BY lead_id", (run_id,)):
            yield Lead.model_validate_json(r["data"])

    def status_counts(self, run_id: str) -> dict[str, int]:
        rows = self._rows("SELECT status, COUNT(*) AS n FROM leads WHERE run_id=? GROUP BY status", (run_id,))
        return {r["status"]: r["n"] for r in rows}

    # ----------------------------------------------------------------- messages
    def add_message(self, run_id: str, msg: Message) -> None:
        self._exec(
            "INSERT INTO messages(run_id, lead_id, channel, direction, body, at) VALUES (?,?,?,?,?,?)",
            (run_id, msg.lead_id, msg.channel.value, msg.direction, msg.body, (msg.at.isoformat() if msg.at else _now())),
        )

    def conversation(self, run_id: str, lead_id: str) -> list[Message]:
        rows = self._rows(
            "SELECT * FROM messages WHERE run_id=? AND lead_id=? ORDER BY id", (run_id, lead_id)
        )
        return [
            Message(lead_id=r["lead_id"], channel=Channel(r["channel"]), direction=r["direction"], body=r["body"],
                    at=datetime.fromisoformat(r["at"]))
            for r in rows
        ]

    # ------------------------------------------------------------------- quotes
    def add_quote(self, run_id: str, quote: Quote) -> None:
        self._exec(
            "INSERT OR REPLACE INTO quotes(run_id, quote_id, lead_id, data, created_at) VALUES (?,?,?,?,?)",
            (run_id, quote.quote_id, quote.lead_id, quote.model_dump_json(), _now()),
        )

    def quotes_for(self, run_id: str, lead_id: str) -> list[Quote]:
        rows = self._rows("SELECT data FROM quotes WHERE run_id=? AND lead_id=? ORDER BY created_at", (run_id, lead_id))
        return [Quote.model_validate_json(r["data"]) for r in rows]

    def get_quote(self, run_id: str, quote_id: str) -> Quote | None:
        rows = self._rows("SELECT data FROM quotes WHERE run_id=? AND quote_id=?", (run_id, quote_id))
        return Quote.model_validate_json(rows[0]["data"]) if rows else None

    # ------------------------------------------------------------------- orders
    def get_order(self, run_id: str, lead_id: str) -> Order | None:
        rows = self._rows("SELECT data FROM orders WHERE run_id=? AND lead_id=?", (run_id, lead_id))
        return Order.model_validate_json(rows[0]["data"]) if rows else None

    def add_order(self, run_id: str, order: Order) -> bool:
        """Returns False if the lead already has an order (one order per lead)."""
        try:
            self._exec(
                "INSERT INTO orders(run_id, lead_id, order_id, quote_id, data, created_at) VALUES (?,?,?,?,?,?)",
                (run_id, order.lead_id, order.order_id, order.quote_id, order.model_dump_json(), _now()),
            )
            return True
        except sqlite3.IntegrityError:
            return False

    # ------------------------------------------------------------- event dedup
    def mark_event_seen(self, run_id: str, event_id: str) -> bool:
        """Atomically mark an event as processed. Returns False if it was already seen."""
        try:
            self._exec("INSERT INTO events_seen(run_id, event_id, processed_at) VALUES (?,?,?)", (run_id, event_id, _now()))
            return True
        except sqlite3.IntegrityError:
            return False

    # -------------------------------------------------------------------- audit
    def audit(self, run_id: str, kind: str, data: dict[str, Any], lead_id: str | None = None) -> None:
        self._exec(
            "INSERT INTO audit_log(run_id, lead_id, kind, data, at) VALUES (?,?,?,?,?)",
            (run_id, lead_id, kind, json.dumps(data, ensure_ascii=False, default=str), _now()),
        )

    def audit_entries(self, run_id: str, lead_id: str | None = None, kind: str | None = None) -> list[dict[str, Any]]:
        sql, params = "SELECT * FROM audit_log WHERE run_id=?", [run_id]
        if lead_id is not None:
            sql += " AND lead_id=?"
            params.append(lead_id)
        if kind is not None:
            sql += " AND kind=?"
            params.append(kind)
        rows = self._rows(sql + " ORDER BY id", tuple(params))
        return [{**dict(r), "data": json.loads(r["data"])} for r in rows]

    # ----------------------------------------------------------------------- kv
    def kv_get(self, key: str, default: str | None = None) -> str | None:
        rows = self._rows("SELECT value FROM kv WHERE key=?", (key,))
        return rows[0]["value"] if rows else default

    def kv_set(self, key: str, value: str) -> None:
        self._exec("INSERT INTO kv(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def save_approval(self, run_id: str, lead_id: str, quote_id: str, approval_id: str) -> None:
        self.kv_set(f"appr:{run_id}:{lead_id}:{quote_id}", approval_id)

    def get_approval(self, run_id: str, lead_id: str, quote_id: str) -> str | None:
        return self.kv_get(f"appr:{run_id}:{lead_id}:{quote_id}")
