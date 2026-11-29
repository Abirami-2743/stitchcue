"""Small SQLite store. The version number guards against confirming stale orders."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import ROOT


def db_path() -> Path:
    return Path(os.getenv("DB_PATH") or ROOT / "data" / "orders.db")


@contextmanager
def connect():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL,
        status TEXT NOT NULL, version INTEGER NOT NULL,
        created_at TEXT NOT NULL, confirmed_at TEXT, customer_reply TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS reviews (
        order_id INTEGER PRIMARY KEY, name TEXT NOT NULL, rating INTEGER NOT NULL,
        comment TEXT NOT NULL, created_at TEXT NOT NULL)""")
    try:
        with con:
            yield con
    finally:
        con.close()


def _to_dict(row: sqlite3.Row) -> dict:
    order = dict(row)
    order["data"] = json.loads(order["data"])
    return order


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create(data: dict) -> dict:
    with connect() as con:
        cur = con.execute("INSERT INTO orders (data, status, version, created_at) VALUES (?, 'draft', 1, ?)",
                          (json.dumps(data), now()))
        new_id = cur.lastrowid
    return get(new_id)


def get(order_id: int) -> dict | None:
    with connect() as con:
        row = con.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return _to_dict(row) if row else None


def all_orders() -> list[dict]:
    with connect() as con:
        rows = con.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    return [_to_dict(r) for r in rows]


def update(order_id: int, expected_version: int, **changes) -> bool:
    """Apply changes only if nobody else changed the order in between."""
    if "data" in changes:
        changes["data"] = json.dumps(changes["data"])
    columns = ", ".join(f"{name} = ?" for name in changes)  # names come from our code only
    with connect() as con:
        cur = con.execute(f"UPDATE orders SET {columns}, version = version + 1 WHERE id = ? AND version = ?",
                          (*changes.values(), order_id, expected_version))
    return cur.rowcount == 1


def delete(order_id: int) -> None:
    with connect() as con:
        con.execute("DELETE FROM orders WHERE id = ?", (order_id,))


def add_review(order_id: int, name: str, rating: int, comment: str) -> bool:
    """One review per order; returns False if it already has one."""
    with connect() as con:
        cur = con.execute("INSERT OR IGNORE INTO reviews VALUES (?, ?, ?, ?, ?)",
                          (order_id, name, rating, comment, now()))
    return cur.rowcount == 1


def reviews() -> list[dict]:
    with connect() as con:
        rows = con.execute("SELECT * FROM reviews ORDER BY created_at DESC, order_id DESC").fetchall()
    return [dict(r) for r in rows]
