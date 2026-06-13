"""Tests for the receipt parser. Each fixture exercises a different game or
edge case; we assert every parsed field to lock in the regex contract."""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

# Make `src` importable when running pytest from the project root.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.parser import parse_receipt  # noqa: E402

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def load(name: str) -> str:
    return (FIXTURE_DIR / name).read_text(encoding="utf-8")


def test_hsr_nameless_glory_spec_sample() -> None:
    r = parse_receipt(load("hsr_nameless_glory.txt"))
    assert r is not None
    assert r.item == "Nameless Glory"
    assert r.price == Decimal("9.99")
    assert r.subtotal == Decimal("9.99")
    assert r.tax == Decimal("0.00")
    assert r.total == Decimal("9.99")
    assert r.currency == "USD"
    assert r.uid == "600****433"
    assert r.receipt_id == "2057300023639017344"
    assert r.order_id == "2057300031362359296"
    assert r.purchase_date == date(2026, 5, 20)


def test_genshin_genesis_crystals_with_quantity_suffix() -> None:
    r = parse_receipt(load("genshin_genesis_crystals.txt"))
    assert r is not None
    assert r.item == "Genesis Crystals x6480"
    assert r.price == Decimal("99.99")
    assert r.tax == Decimal("8.25")
    assert r.total == Decimal("108.24")
    assert r.purchase_date == date(2024, 11, 3)


def test_genshin_welkin_low_tier() -> None:
    r = parse_receipt(load("genshin_welkin.txt"))
    assert r is not None
    assert r.item == "Blessing of the Welkin Moon"
    assert r.total == Decimal("5.40")
    assert r.uid == "600123456"


def test_hsr_oneiric_shard() -> None:
    r = parse_receipt(load("hsr_oneiric_shard.txt"))
    assert r is not None
    assert r.item == "Oneiric Shard x1980"
    assert r.total == Decimal("32.46")
    assert r.purchase_date == date(2025, 6, 12)


def test_zzz_monochrome() -> None:
    r = parse_receipt(load("zzz_monochrome.txt"))
    assert r is not None
    assert r.item == "Monochrome x1990"
    assert r.subtotal == Decimal("29.99")
    assert r.uid == "800555111"


def test_malformed_missing_total_returns_none(caplog: pytest.LogCaptureFixture) -> None:
    result = parse_receipt(load("malformed_missing_total.txt"))
    assert result is None
    # Should log a warning naming the missing field, not raise.
    assert any("Total" in rec.message for rec in caplog.records)


def test_empty_body_returns_none() -> None:
    assert parse_receipt("") is None


def test_decimal_not_float() -> None:
    """Money fields must be Decimal so summed totals don't drift."""
    r = parse_receipt(load("hsr_nameless_glory.txt"))
    assert r is not None
    assert isinstance(r.price, Decimal)
    assert isinstance(r.total, Decimal)
