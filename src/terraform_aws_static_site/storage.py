"""SQLite history/audit repository.

One append-only ``events`` table backs query history, job registries,
validation runs and request audits across the service layer. Payloads are
JSON; kind/status are indexed columns so filtering and pagination stay in
SQL instead of loading everything into memory.
"""
from __future__ import annotations
import json, sqlite3, threading
from datetime import datetime, timezone
from pathlib import Path
from .errors import NotFoundError, StorageError, ValidationError

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

class HistoryRepository:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        try:
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            with self._conn:
                self._conn.execute(
                    "CREATE TABLE IF NOT EXISTS events ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, "
                    "status TEXT NOT NULL DEFAULT 'ok', label TEXT NOT NULL DEFAULT '', "
                    "payload TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL)")
                self._conn.execute("CREATE INDEX IF NOT EXISTS idx_events_kind ON events(kind, id DESC)")
                self._conn.execute("CREATE INDEX IF NOT EXISTS idx_events_status ON events(status)")
        except sqlite3.Error as exc:
            raise StorageError(f"cannot open history database {self.path}: {exc}") from exc
        self._lock = threading.Lock()

    def record(self, kind: str, payload: dict, *, status: str = "ok", label: str = "") -> dict:
        if not kind or not isinstance(payload, dict):
            raise ValidationError("record needs a kind and a dict payload")
        with self._lock:
            try:
                cur = self._conn.execute(
                    "INSERT INTO events(kind,status,label,payload,created_at) VALUES(?,?,?,?,?)",
                    (kind, status, label, json.dumps(payload, default=str), _now()))
                self._conn.commit()
            except sqlite3.Error as exc:
                raise StorageError(str(exc)) from exc
            return self.get(int(cur.lastrowid))

    def get(self, event_id: int) -> dict:
        row = self._conn.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"no history record {event_id}")
        return self._row(row)

    def list(self, *, kind: str | None = None, status: str | None = None,
             query: str | None = None, limit: int = 20, offset: int = 0) -> dict:
        if limit < 1 or limit > 500:
            raise ValidationError("limit must be between 1 and 500")
        if offset < 0:
            raise ValidationError("offset must be >= 0")
        clauses, params = [], []
        if kind:
            clauses.append("kind=?"); params.append(kind)
        if status:
            clauses.append("status=?"); params.append(status)
        if query:
            clauses.append("(label LIKE ? OR payload LIKE ?)")
            params += [f"%{query}%", f"%{query}%"]
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        total = self._conn.execute(f"SELECT COUNT(*) FROM events{where}", params).fetchone()[0]
        rows = self._conn.execute(
            f"SELECT * FROM events{where} ORDER BY id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset]).fetchall()
        return {"items": [self._row(r) for r in rows], "total": int(total),
                "limit": limit, "offset": offset,
                "has_more": offset + len(rows) < total}

    def count(self, *, kind: str | None = None, status: str | None = None) -> int:
        return self.list(kind=kind, status=status, limit=1)["total"]

    def stats(self) -> dict:
        by_kind = {r[0]: r[1] for r in self._conn.execute(
            "SELECT kind, COUNT(*) FROM events GROUP BY kind")}
        by_status = {r[0]: r[1] for r in self._conn.execute(
            "SELECT status, COUNT(*) FROM events GROUP BY status")}
        return {"total": sum(by_kind.values()), "by_kind": by_kind, "by_status": by_status}

    def prune(self, *, keep: int) -> int:
        """Delete all but the newest ``keep`` records. Returns rows removed."""
        if keep < 0:
            raise ValidationError("keep must be >= 0")
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM events WHERE id NOT IN (SELECT id FROM events ORDER BY id DESC LIMIT ?)",
                (keep,))
            self._conn.commit()
            return int(cur.rowcount)

    def close(self) -> None:
        self._conn.close()

    @staticmethod
    def _row(row) -> dict:
        return {"id": row["id"], "kind": row["kind"], "status": row["status"],
                "label": row["label"], "payload": json.loads(row["payload"]),
                "created_at": row["created_at"]}
