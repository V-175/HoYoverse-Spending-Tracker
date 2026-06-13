"""HoYoverse Spending Tracker CLI.

Subcommands (mutually exclusive):
  --fetch       Pull new receipt emails from Gmail and parse them into the DB.
  --report      Generate the xlsx + pdf from the cached DB.
  --all         Equivalent to --fetch followed by --report.
  --reclassify  Re-run game attribution over every cached row using the current
                config/item_mapping.json.
  --sample      Build sample xlsx + pdf from mock receipts (no Gmail required).
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "hoyoverse_purchases.db"
DEFAULT_CONFIG = ROOT / "config" / "item_mapping.json"
DEFAULT_OUTPUT = ROOT / "output"
LOG_FILE = ROOT / "tracker.log"


def setup_logging(verbose: bool) -> None:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    if root.handlers:
        return

    stdout = logging.StreamHandler(sys.stdout)
    stdout.setLevel(logging.DEBUG if verbose else logging.INFO)
    stdout.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(stdout)

    file_handler = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=5_000_000, backupCount=3, encoding="utf-8",
    )
    file_handler.setLevel(logging.WARNING)
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(file_handler)


def cmd_fetch(args: argparse.Namespace) -> int:
    from src import gmail_client
    from src.classifier import ItemMapping, classify
    from src.database import PurchaseRow, init_db
    from src.parser import parse_receipt

    log = logging.getLogger("fetch")
    mapping = ItemMapping.load(args.config)
    db = init_db(args.db)
    try:
        creds = gmail_client.authenticate(
            credentials_path=args.credentials, token_path=args.token,
        )
        service = gmail_client.build_service(creds)

        seen = parsed = inserted = skipped = 0
        for msg_id in gmail_client.list_message_ids(service):
            seen += 1
            if db.is_message_processed(msg_id):
                skipped += 1
                continue
            try:
                message = gmail_client.get_message(service, msg_id)
                body = gmail_client.extract_body(message)
                r = parse_receipt(body)
            except Exception:
                log.exception("Failed processing message %s", msg_id)
                continue

            if r is None:
                db.mark_message_processed(msg_id)
                continue

            game, source = classify(
                r.item, r.uid, r.receipt_id, mapping,
                get_uid_game=db.get_uid_game, set_uid_game=db.set_uid_game,
            )
            db.upsert_purchase(PurchaseRow(
                receipt_id=r.receipt_id, order_id=r.order_id, message_id=msg_id,
                item=r.item, price=r.price, subtotal=r.subtotal, tax=r.tax,
                total=r.total, currency=r.currency, uid=r.uid,
                purchase_date=r.purchase_date, game=game, classified_by=source,
            ))
            db.mark_message_processed(msg_id)
            parsed += 1
            inserted += 1

        db.update_fetch_state(last_message_id=None)
        log.info(
            "Fetch complete: scanned=%d parsed=%d inserted=%d skipped(already_done)=%d",
            seen, parsed, inserted, skipped,
        )
    finally:
        db.close()
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    from src import analytics, pdf_report, spreadsheet
    from src.database import init_db

    log = logging.getLogger("report")
    db = init_db(args.db)
    try:
        df = analytics.to_dataframe(db.all_purchases())
    finally:
        db.close()

    if df.empty:
        log.warning("No purchases in DB yet — run --fetch first (or --sample for a demo).")
    summary = analytics.build_summary(df)

    today = date.today().isoformat()
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    xlsx = spreadsheet.build_workbook(df, summary, out_dir / f"hoyoverse_spending_{today}.xlsx")
    pdf = pdf_report.build_report(summary, out_dir / f"hoyoverse_report_{today}.pdf")
    log.info("Generated %s and %s", xlsx, pdf)
    return 0


def cmd_reclassify(args: argparse.Namespace) -> int:
    from src.classifier import ItemMapping, classify
    from src.database import init_db

    log = logging.getLogger("reclassify")
    mapping = ItemMapping.load(args.config)
    db = init_db(args.db)
    try:
        rows = db.all_purchases()
        changed = 0
        for r in rows:
            game, source = classify(
                r.item, r.uid, r.receipt_id, mapping,
                get_uid_game=db.get_uid_game, set_uid_game=db.set_uid_game,
            )
            if game != r.game or source != r.classified_by:
                db.update_classification(r.receipt_id, game, source)
                changed += 1
        log.info("Reclassified %d/%d rows", changed, len(rows))
    finally:
        db.close()
    return 0


def cmd_sample(args: argparse.Namespace) -> int:
    from src.samples import generate_samples
    xlsx, pdf = generate_samples(config_path=args.config, output_dir=args.output)
    print(f"Wrote: {xlsx}")
    print(f"Wrote: {pdf}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="hoyoverse-tracker",
        description="Track HoYoverse spending via Gmail receipt parsing.",
    )
    p.add_argument("--db", default=str(DEFAULT_DB),
                   help=f"Path to SQLite cache (default: {DEFAULT_DB.name})")
    p.add_argument("--config", default=str(DEFAULT_CONFIG),
                   help="Path to item_mapping.json")
    p.add_argument("--output", default=str(DEFAULT_OUTPUT),
                   help="Directory to write xlsx/pdf into")
    p.add_argument("--credentials", default="credentials.json",
                   help="Path to Google OAuth client file")
    p.add_argument("--token", default="token.json",
                   help="Path to cached Gmail OAuth token")
    p.add_argument("-v", "--verbose", action="store_true")

    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fetch", action="store_true")
    mode.add_argument("--report", action="store_true")
    mode.add_argument("--all", action="store_true")
    mode.add_argument("--reclassify", action="store_true")
    mode.add_argument("--sample", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(args.verbose)

    if args.sample:
        return cmd_sample(args)
    if args.reclassify:
        return cmd_reclassify(args)
    if args.fetch:
        return cmd_fetch(args)
    if args.report:
        return cmd_report(args)
    if args.all:
        rc = cmd_fetch(args)
        if rc != 0:
            return rc
        return cmd_report(args)
    return 1  # unreachable; argparse enforces required group


if __name__ == "__main__":
    sys.exit(main())
