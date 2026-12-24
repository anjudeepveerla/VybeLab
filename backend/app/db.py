"""Database engine and small query helpers. SQL is written to run on SQLite and MySQL/MariaDB."""
import json
from datetime import datetime, timezone
from typing import Any, Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine

from .config import settings

_engine: Engine | None = None


def engine() -> Engine:
    global _engine
    if _engine is None:
        s = settings()
        url = s.db_url
        if url.startswith("sqlite"):
            _engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})

            @event.listens_for(_engine, "connect")
            def _pragmas(dbapi_con, _):
                cur = dbapi_con.cursor()
                cur.execute("PRAGMA journal_mode = WAL")
                cur.execute("PRAGMA foreign_keys = ON")
                cur.execute("PRAGMA busy_timeout = 15000")
                cur.execute("PRAGMA synchronous = NORMAL")
                cur.close()
        else:
            _engine = create_engine(url, pool_size=s.db_pool_size, pool_recycle=280, pool_pre_ping=True)
    return _engine


def reset_engine() -> None:
    """Tests: drop the engine so the next call reads the settings again."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def get_con() -> Iterator[Connection]:
    """FastAPI dependency: one transaction per request. Commits on success, rolls back on any error."""
    with engine().begin() as con:
        yield con


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def all_(con: Connection, sql: str, **params: Any) -> list[dict]:
    return [dict(r) for r in con.execute(text(sql), params).mappings()]


def one(con: Connection, sql: str, **params: Any) -> dict | None:
    r = con.execute(text(sql), params).mappings().first()
    return dict(r) if r else None


def scalar(con: Connection, sql: str, **params: Any) -> Any:
    return con.execute(text(sql), params).scalar()


def run(con: Connection, sql: str, **params: Any):
    return con.execute(text(sql), params)


def insert(con: Connection, table: str, **values: Any) -> int | None:
    """Insert a row and return its new id (for autoincrement tables)."""
    cols = ", ".join(values)
    marks = ", ".join(":" + k for k in values)
    res = con.execute(text(f"INSERT INTO {table} ({cols}) VALUES ({marks})"), values)
    return res.lastrowid


def upsert(con: Connection, table: str, keys: list[str], values: dict[str, Any]) -> None:
    """Insert a row, or update its non-key columns when the key already exists."""
    cols = ", ".join(values)
    marks = ", ".join(":" + k for k in values)
    rest = [k for k in values if k not in keys]
    if con.dialect.name in ("mysql", "mariadb"):
        sql = f"INSERT INTO {table} ({cols}) VALUES ({marks}) ON DUPLICATE KEY UPDATE " + \
              ", ".join(f"{k} = VALUES({k})" for k in rest)
    else:
        sql = f"INSERT INTO {table} ({cols}) VALUES ({marks}) ON CONFLICT ({', '.join(keys)}) DO UPDATE SET " + \
              ", ".join(f"{k} = excluded.{k}" for k in rest)
    con.execute(text(sql), values)


def loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except ValueError:
        return default


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def log_activity(con: Connection, user_id: int | None, kind: str, detail: Any = "") -> None:
    """Record what someone did, for the admin panel."""
    insert(con, "activity", user_id=user_id, kind=kind, detail=str(detail or "")[:300], at=now_iso())
