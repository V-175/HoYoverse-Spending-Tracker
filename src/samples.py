"""Generate sample spreadsheet + PDF from hand-crafted mock receipts.

Lets you preview output without configuring Gmail. Uses a fresh ephemeral DB so
the real `hoyoverse_purchases.db` is never touched.
"""

from __future__ import annotations

import logging
import tempfile
from datetime import datetime
from pathlib import Path

from . import analytics, pdf_report, spreadsheet
from .classifier import ItemMapping, classify
from .database import Database, PurchaseRow, init_db
from .parser import parse_receipt

log = logging.getLogger(__name__)


def _receipt(
    item: str, price: str, tax: str, total: str, uid: str,
    receipt_id: str, order_id: str, purchase_date: str,
) -> str:
    return (
        f"{item}\n"
        f"Price {price}\n"
        f"Subtotal {price}\n"
        f"Tax {tax}\n"
        f"Total US${total}\n"
        f"Payment Method: Credit Card/Debit Card ending in - ****\n"
        f"UID: {uid}\n"
        f"Receipt ID: {receipt_id}\n"
        f"Order ID: {order_id}\n"
        f"Purchase Date: {purchase_date}\n"
        f"Do not save payment method\n"
    )


# 14 fixtures spanning 2023-2026 across all three games + one Unknown item to
# exercise the warning path.
MOCK_RECEIPTS: list[str] = [
    _receipt("Genesis Crystals x6480", "99.99", "8.25", "108.24",
             "600123456", "1000000000000000001", "1000000000000000002", "2023-03-15"),
    _receipt("Blessing of the Welkin Moon", "4.99", "0.41", "5.40",
             "600123456", "1000000000000000010", "1000000000000000011", "2023-04-01"),
    _receipt("Blessing of the Welkin Moon", "4.99", "0.41", "5.40",
             "600123456", "1000000000000000020", "1000000000000000021", "2023-05-01"),
    _receipt("Genesis Crystals x3280", "49.99", "4.12", "54.11",
             "600123456", "1000000000000000030", "1000000000000000031", "2023-10-22"),
    _receipt("Oneiric Shard x1980", "29.99", "2.47", "32.46",
             "700987654", "1100000000000000001", "1100000000000000002", "2024-01-20"),
    _receipt("Nameless Glory", "9.99", "0.82", "10.81",
             "700987654", "1100000000000000010", "1100000000000000011", "2024-02-15"),
    _receipt("Oneiric Shard x8080", "99.99", "8.25", "108.24",
             "700987654", "1100000000000000020", "1100000000000000021", "2024-06-30"),
    _receipt("Nameless Honor", "19.99", "1.65", "21.64",
             "700987654", "1100000000000000030", "1100000000000000031", "2024-09-05"),
    _receipt("Monochrome x1990", "29.99", "2.47", "32.46",
             "800555111", "1200000000000000001", "1200000000000000002", "2024-07-10"),
    _receipt("Inter-Knot Membership", "4.99", "0.41", "5.40",
             "800555111", "1200000000000000010", "1200000000000000011", "2024-08-12"),
    _receipt("New Eridu City Pass", "9.99", "0.82", "10.81",
             "800555111", "1200000000000000020", "1200000000000000021", "2024-08-14"),
    _receipt("Genesis Crystals x6480", "99.99", "8.25", "108.24",
             "600123456", "1000000000000000040", "1000000000000000041", "2025-02-09"),
    _receipt("Monochrome x3880", "49.99", "4.12", "54.11",
             "800555111", "1200000000000000030", "1200000000000000031", "2025-04-18"),
    _receipt("Mystery Limited Bundle", "1.99", "0.16", "2.15",  # Unknown classification
             "800555111", "1200000000000000040", "1200000000000000041", "2025-06-01"),
]


def generate_samples(
    config_path: str | Path = "config/item_mapping.json",
    output_dir: str | Path = "output",
) -> tuple[Path, Path]:
    """Produce sample_hoyoverse_spending.xlsx and sample_hoyoverse_report.pdf."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    mapping = ItemMapping.load(config_path)

    with tempfile.TemporaryDirectory() as tmp:
        db = init_db(Path(tmp) / "sample.db")
        try:
            for body in MOCK_RECEIPTS:
                r = parse_receipt(body)
                if r is None:
                    continue
                game, source = classify(
                    r.item, r.uid, r.receipt_id, mapping,
                    get_uid_game=db.get_uid_game,
                    set_uid_game=db.set_uid_game,
                )
                db.upsert_purchase(PurchaseRow(
                    receipt_id=r.receipt_id, order_id=r.order_id, message_id=None,
                    item=r.item, price=r.price, subtotal=r.subtotal, tax=r.tax,
                    total=r.total, currency=r.currency, uid=r.uid,
                    purchase_date=r.purchase_date, game=game, classified_by=source,
                ))
            df = analytics.to_dataframe(db.all_purchases())
        finally:
            db.close()

    summary = analytics.build_summary(df)
    xlsx = spreadsheet.build_workbook(df, summary, out / "sample_hoyoverse_spending.xlsx")
    pdf = pdf_report.build_report(summary, out / "sample_hoyoverse_report.pdf")
    log.info("Sample outputs ready: %s, %s", xlsx, pdf)
    return xlsx, pdf
