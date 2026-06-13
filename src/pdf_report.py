"""Generate the analytical PDF report (reportlab + matplotlib)."""

from __future__ import annotations

import io
import logging
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # headless rendering — no GUI backend required
import matplotlib.pyplot as plt
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from .analytics import Summary, display

log = logging.getLogger(__name__)

GAME_COLORS = {
    "genshin": "#4FA3D9",   # cyan-blue
    "hsr": "#C77DFF",       # purple
    "zzz": "#F4A261",       # orange
    "Unknown": "#9E9E9E",
}


def _fmt_money(d: Decimal | float) -> str:
    return f"${float(d):,.2f}"


def _chart_lifetime_bar(summary: Summary) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(7, 3.5))
    games = list(summary.lifetime_by_game.keys())
    values = [float(summary.lifetime_by_game[g]) for g in games]
    colors_list = [GAME_COLORS.get(g, "#888") for g in games]
    ax.bar([display(g) for g in games], values, color=colors_list)
    ax.set_title("Lifetime Spend by Game")
    ax.set_ylabel("USD")
    for i, v in enumerate(values):
        ax.text(i, v, _fmt_money(v), ha="center", va="bottom", fontsize=9)
    fig.tight_layout()
    return _save_fig(fig)


def _chart_monthly_stacked(summary: Summary) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(7.5, 3.5))
    pivot = summary.monthly_pivot.drop(columns=["Total"], errors="ignore")
    if pivot.empty:
        ax.text(0.5, 0.5, "No data", ha="center", va="center", transform=ax.transAxes)
    else:
        pivot.plot(
            kind="bar", stacked=True, ax=ax,
            color=[GAME_COLORS.get(c, "#888") for c in pivot.columns],
        )
        ax.set_title("Monthly Spend by Game")
        ax.set_xlabel("Month")
        ax.set_ylabel("USD")
        ax.legend(
            [display(c) for c in pivot.columns],
            loc="upper left", fontsize=8,
        )
        # Thin xticks if many months
        if len(pivot.index) > 18:
            for i, label in enumerate(ax.get_xticklabels()):
                if i % 3 != 0:
                    label.set_visible(False)
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right", fontsize=8)
    fig.tight_layout()
    return _save_fig(fig)


def _chart_cumulative(summary: Summary) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(7.5, 3.5))
    cum = summary.cumulative_by_game
    if cum.empty:
        ax.text(0.5, 0.5, "No data", ha="center", va="center", transform=ax.transAxes)
    else:
        for col in cum.columns:
            ax.plot(cum.index, cum[col], label=display(col),
                    color=GAME_COLORS.get(col, "#888"), linewidth=2)
        ax.set_title("Cumulative Spend Over Time")
        ax.set_ylabel("USD")
        ax.legend(fontsize=8)
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right", fontsize=8)
    fig.tight_layout()
    return _save_fig(fig)


def _chart_pie(summary: Summary) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(5, 4))
    games = list(summary.lifetime_by_game.keys())
    values = [float(summary.lifetime_by_game[g]) for g in games]
    if sum(values) == 0:
        ax.text(0.5, 0.5, "No data", ha="center", va="center", transform=ax.transAxes)
    else:
        ax.pie(
            values, labels=[display(g) for g in games],
            colors=[GAME_COLORS.get(g, "#888") for g in games],
            autopct="%1.1f%%", startangle=90,
        )
        ax.set_title("Spend Distribution")
    fig.tight_layout()
    return _save_fig(fig)


def _chart_top_items(summary: Summary) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(7.5, 4))
    top = summary.top_items_overall
    if top.empty:
        ax.text(0.5, 0.5, "No data", ha="center", va="center", transform=ax.transAxes)
    else:
        ax.barh(top["item"][::-1], top["count"][::-1], color="#5C677D")
        ax.set_title("Top 10 Most Purchased Items")
        ax.set_xlabel("Purchase Count")
    fig.tight_layout()
    return _save_fig(fig)


def _save_fig(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def _table_from_df(df: pd.DataFrame, money_cols: list[str] | None = None) -> Table:
    money_cols = money_cols or []
    data = [list(df.columns)]
    for _, row in df.iterrows():
        formatted = []
        for col in df.columns:
            v = row[col]
            if col in money_cols:
                formatted.append(_fmt_money(v))
            elif isinstance(v, float):
                formatted.append(f"{v:,.2f}")
            else:
                formatted.append(str(v))
        data.append(formatted)
    t = Table(data, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#305496")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.whitesmoke, colors.white]),
    ]))
    return t


def build_report(summary: Summary, out_path: str | Path) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out), pagesize=LETTER,
        leftMargin=0.6 * inch, rightMargin=0.6 * inch,
        topMargin=0.6 * inch, bottomMargin=0.6 * inch,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleBig", parent=styles["Title"], fontSize=28, leading=34,
    )
    h2 = styles["Heading2"]
    h3 = styles["Heading3"]
    body = styles["BodyText"]

    story = []

    # ---- Cover ----
    story.append(Spacer(1, 1.5 * inch))
    story.append(Paragraph("HoYoverse Spending Report", title_style))
    story.append(Spacer(1, 0.3 * inch))
    if summary.transaction_count:
        story.append(Paragraph(
            f"Genshin Impact &middot; Honkai: Star Rail &middot; Zenless Zone Zero",
            body,
        ))
        story.append(Spacer(1, 0.2 * inch))
        story.append(Paragraph(
            f"Date range: {summary.first_purchase} &mdash; {summary.last_purchase}",
            body,
        ))
    else:
        story.append(Paragraph("No purchases on record.", body))
    story.append(Paragraph(
        f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}", body,
    ))
    story.append(PageBreak())

    if summary.transaction_count == 0:
        story.append(Paragraph("Nothing to report yet — run --fetch.", body))
        doc.build(story)
        log.info("Wrote PDF report to %s", out)
        return out

    # ---- Executive Summary ----
    story.append(Paragraph("Executive Summary", h2))
    exec_rows = [
        ["Grand total spent", _fmt_money(summary.grand_total)],
        ["Total transactions", str(summary.transaction_count)],
        ["First purchase", str(summary.first_purchase)],
        ["Most recent purchase", str(summary.last_purchase)],
        ["Average monthly spend", _fmt_money(summary.avg_monthly_spend)],
    ]
    if summary.highest_single_month:
        h = summary.highest_single_month
        exec_rows.append([
            "Highest single month",
            f"{_fmt_money(h['amount'])} in {h['year_month']} ({display(h['game'])})",
        ])
    t = Table(exec_rows, hAlign="LEFT", colWidths=[2.5 * inch, 3.5 * inch])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
    ]))
    story.append(t)
    story.append(Spacer(1, 0.25 * inch))
    story.append(PageBreak())

    # ---- Per-game sections ----
    for game in summary.games_present:
        story.append(Paragraph(display(game), h2))
        lifetime = summary.lifetime_by_game.get(game, Decimal("0"))
        txns = summary.txn_count_by_game.get(game, 0)
        most = summary.most_purchased_item_by_game.get(game)
        avg_txn = summary.avg_txn_size_by_game.get(game, Decimal("0"))
        cpd = summary.cost_per_day_by_game.get(game, Decimal("0"))
        streak = summary.longest_streak_months.get(game, 0)

        per_game = [
            ["Total spent", _fmt_money(lifetime)],
            ["Total transactions", str(txns)],
            ["Average transaction size", _fmt_money(avg_txn)],
            ["Cost per day owned", _fmt_money(cpd)],
            ["Longest purchase streak", f"{streak} consecutive month(s)"],
            ["Most purchased item", f"{most[0]} ({most[1]}x)" if most else "—"],
        ]
        story.append(Table(per_game, colWidths=[2.5 * inch, 3.5 * inch], hAlign="LEFT"))
        story.append(Spacer(1, 0.15 * inch))

        # Yearly breakdown for this game
        if not summary.yearly_pivot.empty and game in summary.yearly_pivot.columns:
            story.append(Paragraph("Yearly breakdown", h3))
            year_df = summary.yearly_pivot[[game]].copy()
            year_df.columns = ["Total"]
            year_df = year_df.reset_index().rename(columns={"year": "Year"})
            year_df["Year"] = year_df["Year"].astype(int)
            story.append(_table_from_df(year_df, money_cols=["Total"]))
            story.append(Spacer(1, 0.15 * inch))

        # Top items for this game
        items_for_game = summary.item_breakdown[summary.item_breakdown["game"] == game]
        if not items_for_game.empty:
            story.append(Paragraph("Items", h3))
            display_df = items_for_game[["item", "count", "total"]].rename(
                columns={"item": "Item", "count": "Count", "total": "Total"}
            )
            story.append(_table_from_df(display_df.head(15), money_cols=["Total"]))

        story.append(PageBreak())

    # ---- Charts ----
    story.append(Paragraph("Charts", h2))
    story.append(Image(_chart_lifetime_bar(summary), width=6.5 * inch, height=3.0 * inch))
    story.append(Spacer(1, 0.15 * inch))
    story.append(Image(_chart_pie(summary), width=4.5 * inch, height=3.5 * inch))
    story.append(PageBreak())
    story.append(Image(_chart_monthly_stacked(summary), width=7.0 * inch, height=3.5 * inch))
    story.append(Spacer(1, 0.15 * inch))
    story.append(Image(_chart_cumulative(summary), width=7.0 * inch, height=3.5 * inch))
    story.append(PageBreak())
    story.append(Image(_chart_top_items(summary), width=7.0 * inch, height=4.0 * inch))

    # ---- YoY change appendix ----
    if not summary.yoy_change.empty:
        story.append(PageBreak())
        story.append(Paragraph("Year-over-Year Change", h2))
        yoy_df = summary.yoy_change.reset_index().rename(columns={"year": "Year"})
        yoy_df["Year"] = yoy_df["Year"].astype(int)
        story.append(_table_from_df(yoy_df))

    doc.build(story)
    log.info("Wrote PDF report to %s", out)
    return out
