"""Summary statistics computed from the purchase cache.

Returns a Summary dataclass whose fields are pre-aggregated DataFrames / dicts
ready for the spreadsheet and PDF report layers to render.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Iterable

import pandas as pd

from .classifier import GAME_DISPLAY_NAMES
from .database import PurchaseRow

log = logging.getLogger(__name__)

GAME_COLUMNS = ["genshin", "hsr", "zzz", "Unknown"]


def to_dataframe(rows: Iterable[PurchaseRow]) -> pd.DataFrame:
    records = []
    for r in rows:
        records.append(
            {
                "receipt_id": r.receipt_id,
                "order_id": r.order_id,
                "item": r.item,
                "price": float(r.price),
                "subtotal": float(r.subtotal),
                "tax": float(r.tax),
                "total": float(r.total),
                "currency": r.currency,
                "uid": r.uid,
                "purchase_date": r.purchase_date,
                "game": r.game,
                "classified_by": r.classified_by,
            }
        )
    if not records:
        return pd.DataFrame(
            columns=[
                "receipt_id", "order_id", "item", "price", "subtotal", "tax",
                "total", "currency", "uid", "purchase_date", "game", "classified_by",
            ]
        )
    df = pd.DataFrame.from_records(records)
    df["purchase_date"] = pd.to_datetime(df["purchase_date"])
    df["year_month"] = df["purchase_date"].dt.strftime("%Y-%m")
    df["year"] = df["purchase_date"].dt.year
    return df


@dataclass
class Summary:
    grand_total: Decimal
    transaction_count: int
    first_purchase: date | None
    last_purchase: date | None
    avg_monthly_spend: Decimal
    lifetime_by_game: dict[str, Decimal]
    txn_count_by_game: dict[str, int]
    most_purchased_item_by_game: dict[str, tuple[str, int]]
    monthly_pivot: pd.DataFrame
    yearly_pivot: pd.DataFrame
    item_breakdown: pd.DataFrame
    top_items_overall: pd.DataFrame
    cumulative_by_game: pd.DataFrame
    highest_single_month: dict
    longest_streak_months: dict[str, int]
    yoy_change: pd.DataFrame
    avg_txn_size_by_game: dict[str, Decimal]
    cost_per_day_by_game: dict[str, Decimal]
    games_present: list[str] = field(default_factory=list)


def _empty_summary() -> Summary:
    empty_df = pd.DataFrame()
    return Summary(
        grand_total=Decimal("0.00"),
        transaction_count=0,
        first_purchase=None,
        last_purchase=None,
        avg_monthly_spend=Decimal("0.00"),
        lifetime_by_game={},
        txn_count_by_game={},
        most_purchased_item_by_game={},
        monthly_pivot=empty_df,
        yearly_pivot=empty_df,
        item_breakdown=empty_df,
        top_items_overall=empty_df,
        cumulative_by_game=empty_df,
        highest_single_month={},
        longest_streak_months={},
        yoy_change=empty_df,
        avg_txn_size_by_game={},
        cost_per_day_by_game={},
    )


def _longest_streak(months: list[str]) -> int:
    """Longest run of consecutive YYYY-MM months in the input."""
    if not months:
        return 0
    unique_sorted = sorted(set(months))
    longest = current = 1
    for prev, curr in zip(unique_sorted, unique_sorted[1:]):
        py, pm = map(int, prev.split("-"))
        cy, cm = map(int, curr.split("-"))
        gap_months = (cy - py) * 12 + (cm - pm)
        if gap_months == 1:
            current += 1
            longest = max(longest, current)
        else:
            current = 1
    return longest


def build_summary(df: pd.DataFrame) -> Summary:
    if df.empty:
        return _empty_summary()

    games_present = [g for g in GAME_COLUMNS if g in df["game"].unique()]

    grand_total = Decimal(f"{df['total'].sum():.2f}")
    transaction_count = len(df)
    first_purchase = df["purchase_date"].min().date()
    last_purchase = df["purchase_date"].max().date()

    months_span = (
        (last_purchase.year - first_purchase.year) * 12
        + (last_purchase.month - first_purchase.month)
        + 1
    )
    avg_monthly_spend = (grand_total / months_span).quantize(Decimal("0.01")) if months_span else Decimal("0.00")

    lifetime_by_game = {
        g: Decimal(f"{df.loc[df['game'] == g, 'total'].sum():.2f}")
        for g in games_present
    }
    txn_count_by_game = {
        g: int((df["game"] == g).sum()) for g in games_present
    }

    most_purchased: dict[str, tuple[str, int]] = {}
    for g in games_present:
        sub = df[df["game"] == g]
        if sub.empty:
            continue
        counts = sub.groupby("item").size().sort_values(ascending=False)
        most_purchased[g] = (str(counts.index[0]), int(counts.iloc[0]))

    monthly_pivot = (
        df.pivot_table(
            index="year_month", columns="game", values="total",
            aggfunc="sum", fill_value=0.0,
        )
        .reindex(columns=games_present, fill_value=0.0)
        .sort_index()
    )
    monthly_pivot["Total"] = monthly_pivot.sum(axis=1)

    yearly_pivot = (
        df.pivot_table(
            index="year", columns="game", values="total",
            aggfunc="sum", fill_value=0.0,
        )
        .reindex(columns=games_present, fill_value=0.0)
        .sort_index()
    )
    yearly_pivot["Total"] = yearly_pivot.sum(axis=1)

    item_breakdown = (
        df.groupby(["game", "item"])
        .agg(count=("receipt_id", "count"), total=("total", "sum"))
        .reset_index()
        .sort_values(["game", "total"], ascending=[True, False])
    )

    top_items_overall = (
        df.groupby("item")
        .agg(count=("receipt_id", "count"), total=("total", "sum"))
        .reset_index()
        .sort_values("count", ascending=False)
        .head(10)
    )

    cum = df.sort_values("purchase_date").copy()
    cum_pivot = (
        cum.pivot_table(
            index="purchase_date", columns="game", values="total",
            aggfunc="sum", fill_value=0.0,
        )
        .reindex(columns=games_present, fill_value=0.0)
        .sort_index()
        .cumsum()
    )

    monthly_totals_only_games = monthly_pivot[games_present]
    max_cell = monthly_totals_only_games.stack().idxmax()
    max_val = monthly_totals_only_games.stack().max()
    highest_single_month = {
        "year_month": max_cell[0],
        "game": max_cell[1],
        "amount": Decimal(f"{max_val:.2f}"),
    }

    longest_streak_months = {
        g: _longest_streak(df.loc[df["game"] == g, "year_month"].tolist())
        for g in games_present
    }

    yoy_change = yearly_pivot[games_present].pct_change().fillna(0.0).round(4) * 100
    yoy_change = yoy_change.add_suffix(" YoY %")

    avg_txn_size_by_game = {
        g: Decimal(f"{df.loc[df['game'] == g, 'total'].mean():.2f}")
        for g in games_present
    }

    today = pd.Timestamp.today().normalize()
    cost_per_day_by_game: dict[str, Decimal] = {}
    for g in games_present:
        sub = df[df["game"] == g]
        first = sub["purchase_date"].min()
        days = max(1, (today - first).days)
        cost_per_day_by_game[g] = Decimal(f"{sub['total'].sum() / days:.4f}")

    return Summary(
        grand_total=grand_total,
        transaction_count=transaction_count,
        first_purchase=first_purchase,
        last_purchase=last_purchase,
        avg_monthly_spend=avg_monthly_spend,
        lifetime_by_game=lifetime_by_game,
        txn_count_by_game=txn_count_by_game,
        most_purchased_item_by_game=most_purchased,
        monthly_pivot=monthly_pivot,
        yearly_pivot=yearly_pivot,
        item_breakdown=item_breakdown,
        top_items_overall=top_items_overall,
        cumulative_by_game=cum_pivot,
        highest_single_month=highest_single_month,
        longest_streak_months=longest_streak_months,
        yoy_change=yoy_change,
        avg_txn_size_by_game=avg_txn_size_by_game,
        cost_per_day_by_game=cost_per_day_by_game,
        games_present=games_present,
    )


def display(game: str) -> str:
    return GAME_DISPLAY_NAMES.get(game, game)
