import os
import sqlite3
import time
from contextlib import contextmanager
from typing import Any


DB_PATH = os.getenv("PROXYPOOL_DB", os.path.join("data", "proxypool.sqlite3"))


@contextmanager
def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL UNIQUE,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_crawled_at INTEGER,
                last_error TEXT,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                node_key TEXT NOT NULL UNIQUE,
                protocol TEXT NOT NULL,
                name TEXT,
                server TEXT NOT NULL,
                port INTEGER NOT NULL,
                country TEXT,
                raw TEXT NOT NULL,
                latency_ms INTEGER,
                usable INTEGER NOT NULL DEFAULT 0,
                fail_count INTEGER NOT NULL DEFAULT 0,
                source_url TEXT,
                first_seen_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL,
                last_checked_at INTEGER
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES('check_interval_minutes', '30')"
        )


def add_source(url: str) -> None:
    now = int(time.time())
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO sources(url, created_at) VALUES(?, ?)",
            (url.strip(), now),
        )


def list_sources() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM sources ORDER BY id DESC").fetchall()
        return [dict(row) for row in rows]


def update_source_result(url: str, error: str | None) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE sources SET last_crawled_at=?, last_error=? WHERE url=?",
            (int(time.time()), error, url),
        )


def delete_source(source_id: int) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM sources WHERE id=?", (source_id,))


def upsert_node(node: dict[str, Any], source_url: str) -> None:
    now = int(time.time())
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO nodes(
                node_key, protocol, name, server, port, country, raw, source_url,
                first_seen_at, last_seen_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(node_key) DO UPDATE SET
                name=excluded.name,
                country=COALESCE(excluded.country, nodes.country),
                raw=excluded.raw,
                source_url=excluded.source_url,
                last_seen_at=excluded.last_seen_at
            """,
            (
                node["node_key"],
                node["protocol"],
                node.get("name"),
                node["server"],
                int(node["port"]),
                node.get("country"),
                node["raw"],
                source_url,
                now,
                now,
            ),
        )


def list_nodes(filters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    filters = filters or {}
    where = []
    args: list[Any] = []
    if filters.get("country"):
        where.append("country = ?")
        args.append(filters["country"])
    if filters.get("protocol"):
        where.append("protocol = ?")
        args.append(filters["protocol"])
    if filters.get("usable") is not None:
        where.append("usable = ?")
        args.append(1 if filters["usable"] else 0)
    if filters.get("max_latency") is not None:
        where.append("latency_ms IS NOT NULL AND latency_ms <= ?")
        args.append(int(filters["max_latency"]))
    sql = "SELECT * FROM nodes"
    if where:
        sql += " WHERE " + " AND ".join(where)
    if filters.get("sort") == "latency":
        sql += " ORDER BY latency_ms IS NULL, latency_ms ASC"
    else:
        sql += " ORDER BY last_seen_at DESC"
    limit = int(filters.get("limit", 500))
    sql += " LIMIT ?"
    args.append(limit)
    with connect() as conn:
        return [dict(row) for row in conn.execute(sql, args).fetchall()]


def set_check_result(node_id: int, usable: bool, latency_ms: int | None) -> None:
    with connect() as conn:
        if usable:
            conn.execute(
                """
                UPDATE nodes
                SET usable=1, latency_ms=?, fail_count=0, last_checked_at=?
                WHERE id=?
                """,
                (latency_ms, int(time.time()), node_id),
            )
        else:
            conn.execute(
                """
                UPDATE nodes
                SET usable=0, latency_ms=NULL, fail_count=fail_count+1, last_checked_at=?
                WHERE id=?
                """,
                (int(time.time()), node_id),
            )


def purge_dead_nodes(max_fail_count: int = 3) -> int:
    with connect() as conn:
        cur = conn.execute("DELETE FROM nodes WHERE fail_count >= ?", (max_fail_count,))
        return cur.rowcount


def stats() -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN usable=1 THEN 1 ELSE 0 END) AS usable,
                AVG(CASE WHEN usable=1 THEN latency_ms ELSE NULL END) AS avg_latency
            FROM nodes
            """
        ).fetchone()
        by_protocol = conn.execute(
            "SELECT protocol, COUNT(*) AS count FROM nodes GROUP BY protocol ORDER BY count DESC"
        ).fetchall()
        return {
            "total": row["total"] or 0,
            "usable": row["usable"] or 0,
            "avg_latency": round(row["avg_latency"] or 0),
            "by_protocol": [dict(item) for item in by_protocol],
        }


def get_setting(key: str, default: str) -> str:
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
