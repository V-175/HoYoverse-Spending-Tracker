"""SQLite cache for parsed purchases and learned UID -> game mappings."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Iterable

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PurchaseRow:
    receipt_id: str
    order_id: str
    message_id: str | None
    item: str
    price: Decimal
    subtotal: Decimal
    tax: Decimal
    total: Decimal
    currency: str
    uid: str
    purchase_date: date
    game: str
    classified_by: str


_SCHEMA = """
CREATE TABLE IF NOT EXISTS purchases (
    receipt_id     TEXT PRIMARY KEY,
    order_id       TEXT NOT NULL,
    message_id     TEXT,
    item           TEXT NOT NULL,
    price          TEXT NOT NULL,
    subtotal       TEXT NOT NULL,
    tax            TEXT NOT NULL,
    total          TEXT NOT NULL,
    currency       TEXT NOT NULL,
    uid            TEXT NOT NULL,
    purchase_date  TEXT NOT NULL,
    game           TEXT NOT NULL,
    classified_by  TEXT NOT NULL,
    parsed_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS uid_game_map (
    uid                 TEXT PRIMARY KEY,
    game                TEXT NOT NULL,
    locked_by_receipt_id TEXT NOT NULL,
    locked_at           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fetch_state (
    id                       INTEGER PRIMARY KEY CHECK (id = 1),
    last_processed_message_id TEXT,
    last_run_at              TEXT
);

CREATE TABLE IF NOT EXISTS processed_messages (
    message_id TEXT PRIMARY KEY,
    processed_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def upsert_purchase(self, row: PurchaseRow) -> None:
        self.conn.execute(
            """
            INSERT INTO purchases (receipt_id, order_id, message_id, item, price,
                subtotal, tax, total, currency, uid, purchase_date, game,
                classified_by, parsed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(receipt_id) DO UPDATE SET
                order_id=excluded.order_id,
                message_id=COALESCE(excluded.message_id, purchases.message_id),
                item=excluded.item,
                price=excluded.price,
                subtotal=excluded.subtotal,
                tax=excluded.tax,
                total=excluded.total,
                currency=excluded.currency,
                uid=excluded.uid,
                purchase_date=excluded.purchase_date,
                game=excluded.game,
                classified_by=excluded.classified_by,
                parsed_at=excluded.parsed_at
            """,
            (
                row.receipt_id,
                row.order_id,
                row.message_id,
                row.item,
                str(row.price),
                str(row.subtotal),
                str(row.tax),
                str(row.total),
                row.currency,
                row.uid,
                row.purchase_date.isoformat(),
                row.game,
                row.classified_by,
                datetime.utcnow().isoformat(timespec="seconds"),
            ),
        )
        self.conn.commit()

    def has_receipt(self, receipt_id: str) -> bool:
        cur = self.conn.execute(
            "SELECT 1 FROM purchases WHERE receipt_id = ?", (receipt_id,)
        )
        return cur.fetchone() is not None

    def mark_message_processed(self, message_id: str) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO processed_messages (message_id, processed_at)"
            " VALUES (?, ?)",
            (message_id, datetime.utcnow().isoformat(timespec="seconds")),
        )
        self.conn.commit()

    def is_message_processed(self, message_id: str) -> bool:
        cur = self.conn.execute(
            "SELECT 1 FROM processed_messages WHERE message_id = ?", (message_id,)
        )
        return cur.fetchone() is not None

    def get_uid_game(self, uid: str) -> str | None:
        cur = self.conn.execute(
            "SELECT game FROM uid_game_map WHERE uid = ?", (uid,)
        )
        row = cur.fetchone()
        return row["game"] if row else None

    def set_uid_game(self, uid: str, game: str, receipt_id: str) -> None:
        self.conn.execute(
            """
            INSERT INTO uid_game_map (uid, game, locked_by_receipt_id, locked_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(uid) DO NOTHING
            """,
            (uid, game, receipt_id, datetime.utcnow().isoformat(timespec="seconds")),
        )
        self.conn.commit()

    def all_purchases(self) -> list[PurchaseRow]:
        cur = self.conn.execute(
            "SELECT * FROM purchases ORDER BY purchase_date DESC, receipt_id DESC"
        )
        return [self._row_to_purchase(r) for r in cur.fetchall()]

    def update_classification(self, receipt_id: str, game: str, classified_by: str) -> None:
        self.conn.execute(
            "UPDATE purchases SET game = ?, classified_by = ? WHERE receipt_id = ?",
            (game, classified_by, receipt_id),
        )
        self.conn.commit()

    def update_fetch_state(self, last_message_id: str | None) -> None:
        self.conn.execute(
            """
            INSERT INTO fetch_state (id, last_processed_message_id, last_run_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                last_processed_message_id = excluded.last_processed_message_id,
                last_run_at = excluded.last_run_at
            """,
            (last_message_id, datetime.utcnow().isoformat(timespec="seconds")),
        )
        self.conn.commit()

    def get_fetch_state(self) -> tuple[str | None, str | None]:
        cur = self.conn.execute(
            "SELECT last_processed_message_id, last_run_at FROM fetch_state WHERE id = 1"
        )
        row = cur.fetchone()
        if not row:
            return (None, None)
        return (row["last_processed_message_id"], row["last_run_at"])

    @staticmethod
    def _row_to_purchase(r: sqlite3.Row) -> PurchaseRow:
        return PurchaseRow(
            receipt_id=r["receipt_id"],
            order_id=r["order_id"],
            message_id=r["message_id"],
            item=r["item"],
            price=Decimal(r["price"]),
            subtotal=Decimal(r["subtotal"]),
            tax=Decimal(r["tax"]),
            total=Decimal(r["total"]),
            currency=r["currency"],
            uid=r["uid"],
            purchase_date=date.fromisoformat(r["purchase_date"]),
            game=r["game"],
            classified_by=r["classified_by"],
        )


def init_db(path: str | Path) -> Database:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    db = Database(p)
    log.info("Initialized database at %s", p)
    return db


def bulk_insert(db: Database, rows: Iterable[PurchaseRow]) -> int:
    n = 0
    for row in rows:
        db.upsert_purchase(row)
        n += 1
    return n
