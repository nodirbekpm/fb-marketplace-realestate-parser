"""
database.py -- SQLite baza + deduplikatsiya.

DEDUPLIKATSIYA QOIDASI (talab bo'yicha):
  Quyidagi 6 maydon TO'LIQ mos kelsa -> takror deb hisoblanadi, bazaga yozilmaydi:
    Type, Beds, Baths, City, State, Square Feet
  Buning uchun har yozuvga shu 6 maydondan `dedup_key` yasaladi va UNIQUE indeks qo'yiladi.
"""
import sqlite3
import threading
import logging
from datetime import datetime

import config

log = logging.getLogger("db")


def _norm(v) -> str:
    """Dedup uchun qiymatni normallashtiradi (bo'sh/None -> 'none')."""
    if v is None or str(v).strip() == "":
        return "none"
    return str(v).strip().lower()


def make_dedup_key(rec: dict) -> str:
    """6 maydondan takrorlanmaslik kaliti yasaydi."""
    return "|".join(_norm(rec.get(f)) for f in
                    ("type", "beds", "baths", "city", "state", "square_feet"))


class Database:
    def __init__(self, path=None):
        self.path = str(path or config.DB_PATH)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS listings (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_id     TEXT,
                    price       INTEGER,
                    type        TEXT,
                    beds        NUMERIC,
                    baths       NUMERIC,
                    city        TEXT,
                    state       TEXT,
                    square_feet INTEGER,
                    url         TEXT,
                    description TEXT,
                    title       TEXT,
                    dedup_key   TEXT UNIQUE,
                    created_at  TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_created ON listings(created_at);
                """
            )
            self._conn.commit()

    def insert(self, rec: dict) -> bool:
        """Yozuvni qo'shadi. Takror (dedup_key mavjud) bo'lsa False qaytaradi."""
        key = make_dedup_key(rec)
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT OR IGNORE INTO listings
                (item_id, price, type, beds, baths, city, state, square_feet,
                 url, description, title, dedup_key, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    rec.get("item_id"), rec.get("price"), rec.get("type"),
                    rec.get("beds"), rec.get("baths"), rec.get("city"),
                    rec.get("state"), rec.get("square_feet"), rec.get("url"),
                    rec.get("description"), rec.get("title"), key,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            self._conn.commit()
            # rowcount == 1 -> yangi qo'shildi; 0 -> takror (IGNORE qilindi)
            return cur.rowcount == 1

    def count(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]

    def latest(self, limit: int = 1000) -> list[dict]:
        """Oxirgi N ta yozuvni (yangi -> eski) qaytaradi."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM listings ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def all(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM listings ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict:
        """Status uchun qisqacha statistika."""
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
            last = self._conn.execute(
                "SELECT created_at FROM listings ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return {"total": total, "last_added": last[0] if last else None}

    def close(self):
        with self._lock:
            self._conn.close()
