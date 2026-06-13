"""Parse HoYoverse receipt email bodies into structured Receipt records."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Receipt:
    item: str
    price: Decimal
    subtotal: Decimal
    tax: Decimal
    total: Decimal
    currency: str
    uid: str
    receipt_id: str
    order_id: str
    purchase_date: date


# Anchored on labels at line starts so we don't accidentally match values inside
# unrelated HTML attributes or footer text.
_RE_PRICE = re.compile(r"^\s*Price\s+([\d,]+\.\d{2})\s*$", re.MULTILINE)
_RE_SUBTOTAL = re.compile(r"^\s*Subtotal\s+([\d,]+\.\d{2})\s*$", re.MULTILINE)
_RE_TAX = re.compile(r"^\s*Tax\s+([\d,]+\.\d{2})\s*$", re.MULTILINE)
# Total may be prefixed with a currency token like "US$", "$", or "CA$".
_RE_TOTAL = re.compile(
    r"^\s*Total\s+([A-Z]{0,3}\$|\$)?\s*([\d,]+\.\d{2})\s*$",
    re.MULTILINE,
)
_RE_UID = re.compile(r"^\s*UID:\s*([\d*]+)\s*$", re.MULTILINE)
_RE_RECEIPT_ID = re.compile(r"^\s*Receipt ID:\s*(\d+)\s*$", re.MULTILINE)
_RE_ORDER_ID = re.compile(r"^\s*Order ID:\s*(\d+)\s*$", re.MULTILINE)
_RE_PURCHASE_DATE = re.compile(
    r"^\s*Purchase Date:\s*(\d{4}-\d{2}-\d{2})\s*$", re.MULTILINE
)


def _money(raw: str) -> Decimal:
    return Decimal(raw.replace(",", ""))


def _extract_item_name(body: str, price_match: re.Match[str]) -> str | None:
    """Item name is the closest non-empty line above the Price line.

    The HoYoverse receipt format puts the product name as the first content
    line of the body, immediately followed by `Price ...`. We walk backward
    from the Price line to find it; this tolerates extra blank lines and
    leading boilerplate.
    """
    before = body[: price_match.start()]
    for line in reversed(before.splitlines()):
        cleaned = line.strip()
        if cleaned:
            return cleaned
    return None


def parse_receipt(body: str) -> Receipt | None:
    """Parse a receipt email body into a Receipt, or return None if malformed.

    Logs a warning and returns None when any required field is missing rather
    than raising — the caller can skip and continue processing other emails.
    """
    if not body:
        log.warning("Empty receipt body, skipping")
        return None

    price_m = _RE_PRICE.search(body)
    subtotal_m = _RE_SUBTOTAL.search(body)
    tax_m = _RE_TAX.search(body)
    total_m = _RE_TOTAL.search(body)
    uid_m = _RE_UID.search(body)
    receipt_id_m = _RE_RECEIPT_ID.search(body)
    order_id_m = _RE_ORDER_ID.search(body)
    purchase_date_m = _RE_PURCHASE_DATE.search(body)

    missing = [
        name
        for name, m in [
            ("Price", price_m),
            ("Subtotal", subtotal_m),
            ("Tax", tax_m),
            ("Total", total_m),
            ("UID", uid_m),
            ("Receipt ID", receipt_id_m),
            ("Order ID", order_id_m),
            ("Purchase Date", purchase_date_m),
        ]
        if m is None
    ]
    if missing:
        log.warning("Malformed receipt, missing fields: %s", ", ".join(missing))
        return None

    assert price_m and subtotal_m and tax_m and total_m
    assert uid_m and receipt_id_m and order_id_m and purchase_date_m

    item = _extract_item_name(body, price_m)
    if not item:
        log.warning("Could not extract item name from receipt")
        return None

    currency_token = (total_m.group(1) or "").strip()
    # Normalize currency to ISO-ish: "US$" -> "USD", bare "$" -> "USD".
    if currency_token in {"US$", "$", ""}:
        currency = "USD"
    elif currency_token.endswith("$"):
        currency = currency_token[:-1] + "D"
    else:
        currency = currency_token or "USD"

    try:
        return Receipt(
            item=item,
            price=_money(price_m.group(1)),
            subtotal=_money(subtotal_m.group(1)),
            tax=_money(tax_m.group(1)),
            total=_money(total_m.group(2)),
            currency=currency,
            uid=uid_m.group(1),
            receipt_id=receipt_id_m.group(1),
            order_id=order_id_m.group(1),
            purchase_date=date.fromisoformat(purchase_date_m.group(1)),
        )
    except (ValueError, ArithmeticError) as exc:
        log.warning("Failed to coerce receipt fields: %s", exc)
        return None
