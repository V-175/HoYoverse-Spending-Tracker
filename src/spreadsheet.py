"""Write the four-sheet Excel workbook from purchases + analytics summary."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .analytics import Summary, display

log = logging.getLogger(__name__)

CURRENCY_FMT = '"$"#,##0.00'
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="305496")


def _style_header(ws: Worksheet, row: int = 1) -> None:
    for cell in ws[row]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center")


def _autofit(ws: Worksheet) -> None:
    for col_cells in ws.columns:
        values = [str(c.value) if c.value is not None else "" for c in col_cells]
        width = max((len(v) for v in values), default=10) + 2
        ws.column_dimensions[get_column_letter(col_cells[0].column)].width = min(width, 40)


def _apply_currency(ws: Worksheet, columns: list[int], start_row: int = 2) -> None:
    for row in ws.iter_rows(min_row=start_row):
        for col_idx in columns:
            if col_idx <= len(row):
                row[col_idx - 1].number_format = CURRENCY_FMT


def _write_raw(ws: Worksheet, df: pd.DataFrame) -> None:
    headers = [
        "Purchase Date", "Game", "Item", "Price", "Subtotal", "Tax", "Total",
        "Currency", "UID", "Receipt ID", "Order ID", "Classified By",
    ]
    ws.append(headers)
    if df.empty:
        return
    sorted_df = df.sort_values("purchase_date", ascending=False)
    for _, r in sorted_df.iterrows():
        ws.append([
            r["purchase_date"].date() if hasattr(r["purchase_date"], "date") else r["purchase_date"],
            display(r["game"]),
            r["item"],
            float(r["price"]),
            float(r["subtotal"]),
            float(r["tax"]),
            float(r["total"]),
            r["currency"],
            r["uid"],
            r["receipt_id"],
            r["order_id"],
            r["classified_by"],
        ])
    _apply_currency(ws, columns=[4, 5, 6, 7])


def _write_monthly(ws: Worksheet, summary: Summary) -> None:
    pivot = summary.monthly_pivot
    if pivot.empty:
        ws.append(["No data"])
        return
    headers = ["Month"] + [display(c) if c != "Total" else "Total" for c in pivot.columns]
    ws.append(headers)
    for idx, row in pivot.iterrows():
        ws.append([idx] + [float(v) for v in row.tolist()])
    _apply_currency(ws, columns=list(range(2, len(headers) + 1)))


def _write_yearly(ws: Worksheet, summary: Summary) -> None:
    pivot = summary.yearly_pivot
    if pivot.empty:
        ws.append(["No data"])
        return
    headers = ["Year"] + [display(c) if c != "Total" else "Total" for c in pivot.columns]
    ws.append(headers)
    for idx, row in pivot.iterrows():
        ws.append([int(idx)] + [float(v) for v in row.tolist()])
    _apply_currency(ws, columns=list(range(2, len(headers) + 1)))


def _write_items(ws: Worksheet, summary: Summary) -> None:
    headers = ["Game", "Item", "Count", "Total"]
    ws.append(headers)
    if summary.item_breakdown.empty:
        return
    for _, r in summary.item_breakdown.iterrows():
        ws.append([display(r["game"]), r["item"], int(r["count"]), float(r["total"])])
    _apply_currency(ws, columns=[4])


def build_workbook(df: pd.DataFrame, summary: Summary, out_path: str | Path) -> Path:
    """Write the four-sheet workbook and return the resolved output path."""
    wb = Workbook()
    wb.remove(wb.active)

    raw = wb.create_sheet("Raw Transactions")
    _write_raw(raw, df)
    _style_header(raw)
    raw.freeze_panes = "A2"
    _autofit(raw)

    monthly = wb.create_sheet("Monthly Summary")
    _write_monthly(monthly, summary)
    _style_header(monthly)
    monthly.freeze_panes = "B2"
    _autofit(monthly)

    yearly = wb.create_sheet("Yearly Summary")
    _write_yearly(yearly, summary)
    _style_header(yearly)
    yearly.freeze_panes = "B2"
    _autofit(yearly)

    items = wb.create_sheet("Item Breakdown")
    _write_items(items, summary)
    _style_header(items)
    items.freeze_panes = "A2"
    _autofit(items)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    log.info("Wrote spreadsheet to %s", out)
    return out
