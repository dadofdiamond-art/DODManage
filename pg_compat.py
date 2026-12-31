"""PostgreSQL (Supabase) connection pool & sqlite3-compatible row/placeholder adapter."""

from __future__ import annotations

import os
import sqlite3
import threading
from typing import Any

try:
    import psycopg2  # type: ignore
    import psycopg2.extras  # type: ignore
    import psycopg2.pool  # type: ignore

    INTEGRITY_ERRORS: tuple[type[BaseException], ...] = (
        sqlite3.IntegrityError,
        psycopg2.IntegrityError,
    )
except ImportError:  # pragma: no cover
    psycopg2 = None  # type: ignore
    INTEGRITY_ERRORS = (sqlite3.IntegrityError,)

_POOL_LOCK = threading.Lock()
_PG_POOL: Any = None
_PG_POOL_DSN: str | None = None
_PG_DISABLED_UNTIL: float = 0.0


def get_supabase_db_url() -> str:
    return (os.environ.get("SUPABASE_DB_URL") or os.environ.get("DATABASE_URL") or "").strip()


def use_supabase() -> bool:
    """Return True when Supabase Postgres is configured and not bypassed by pytest."""
    if psycopg2 is None:
        return False
    if "PYTEST_CURRENT_TEST" in os.environ and os.environ.get("USE_SUPABASE_FOR_TEST") != "1":
        return False
    return bool(get_supabase_db_url())


def schema_for_db_path(db_path: str | None) -> str:
    base = os.path.basename(db_path or "").lower()
    if base.startswith("moren_"):
        return "moren"
    if base.startswith("prideaux_"):
        return "prideaux"
    return "dod"


def _get_pg_pool():
    global _PG_POOL, _PG_POOL_DSN, _PG_DISABLED_UNTIL
    import time

    dsn = get_supabase_db_url()
    if not dsn:
        raise RuntimeError("SUPABASE_DB_URL is not configured.")
    if time.monotonic() < _PG_DISABLED_UNTIL:
        raise RuntimeError("Supabase Postgres temporarily unavailable (cooldown).")
    if _PG_POOL is not None and _PG_POOL_DSN == dsn:
        return _PG_POOL
    with _POOL_LOCK:
        if _PG_POOL is not None and _PG_POOL_DSN == dsn:
            return _PG_POOL
        try:
            _PG_POOL = psycopg2.pool.ThreadedConnectionPool(
                minconn=1,
                maxconn=12,
                dsn=dsn,
                connect_timeout=3,
            )
            _PG_POOL_DSN = dsn
            return _PG_POOL
        except Exception:
            _PG_DISABLED_UNTIL = time.monotonic() + 30.0
            raise


class HybridRow(dict):
    """Row supporting both column-name lookup (row['col']) and integer index (row[0])."""

    def __init__(self, items: list[tuple[str, Any]]):
        super().__init__(items)
        self._values = [v for _k, v in items]

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _to_hybrid_rows(cursor: Any) -> list[HybridRow]:
    if cursor.description is None:
        return []
    cols = [desc[0] for desc in cursor.description]
    return [HybridRow(list(zip(cols, row))) for row in cursor.fetchall()]


def _translate_qmarks(sql: str) -> str:
    """Replace SQLite ? placeholders with PostgreSQL %s outside single-quoted literals."""
    out: list[str] = []
    in_single = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class _PgCursorWrapper:
    def __init__(self, rows: list[HybridRow], rowcount: int = 0):
        self._rows = rows
        self.rowcount = rowcount

    def fetchone(self) -> HybridRow | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[HybridRow]:
        return self._rows


class PgConnectionWrapper:
    """Sqlite3-compatible wrapper around a pooled psycopg2 connection."""

    def __init__(self, raw_conn: Any, schema: str = "public"):
        self._conn = raw_conn
        self._schema = schema
        with self._conn.cursor() as cur:
            cur.execute(f"SET search_path TO {schema}, public")

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> _PgCursorWrapper:
        pg_sql = _translate_qmarks(sql)
        with self._conn.cursor() as cur:
            cur.execute(pg_sql, tuple(params) if params else None)
            rows = _to_hybrid_rows(cur)
            return _PgCursorWrapper(rows, cur.rowcount)

    def executescript(self, script: str) -> None:
        with self._conn.cursor() as cur:
            for stmt in script.split(";"):
                cleaned = stmt.strip()
                if cleaned:
                    cur.execute(cleaned)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()


def borrow_pg_connection(schema: str = "public") -> tuple[Any, PgConnectionWrapper]:
    pool = _get_pg_pool()
    raw_conn = pool.getconn()
    try:
        if getattr(raw_conn, "closed", 0):
            raise RuntimeError("Closed pooled connection")
        wrapper = PgConnectionWrapper(raw_conn, schema=schema)
        return raw_conn, wrapper
    except Exception:
        try:
            pool.putconn(raw_conn, close=True)
        except Exception:
            pass
        raw_conn = pool.getconn()
        try:
            wrapper = PgConnectionWrapper(raw_conn, schema=schema)
            return raw_conn, wrapper
        except Exception:
            pool.putconn(raw_conn, close=True)
            raise


def return_pg_connection(raw_conn: Any) -> None:
    pool = _get_pg_pool()
    is_closed = bool(getattr(raw_conn, "closed", 0))
    pool.putconn(raw_conn, close=is_closed)
