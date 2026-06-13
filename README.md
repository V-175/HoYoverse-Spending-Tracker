# HoYoverse Spending Tracker

Parses HoYoverse receipt emails from your Gmail inbox into a local SQLite cache and produces an Excel workbook + analytical PDF report showing your spending across **Genshin Impact**, **Honkai: Star Rail**, and **Zenless Zone Zero** over time.

## Features
- Pulls every receipt matching `from:no-reply@email.hoyoverse.com subject:"Receipt from HoYoverse"` (no result cap).
- Caches parsed purchases in SQLite so re-runs only process new emails.
- Game attribution by item name, with a **self-learning UID -> game map** as a fallback (the UID of the first unambiguous item locks that account's game).
- Excel workbook: Raw Transactions, Monthly Summary, Yearly Summary, Item Breakdown — formatted with bold headers, frozen panes, currency cells.
- PDF report: executive summary, per-game sections, and five charts (lifetime bar, monthly stacked, cumulative line, pie, top-10 items).
- All money values stored as `Decimal` to avoid float drift.
- Sample mode (no Gmail required) to preview output before connecting your real inbox.

## Quick start
```powershell
# 1. install deps
python -m pip install -r requirements.txt

# 2. preview sample outputs (no Gmail setup needed)
python main.py --sample
# -> output/sample_hoyoverse_spending.xlsx
# -> output/sample_hoyoverse_report.pdf

# 3. drop credentials.json (see below) into the project root, then:
python main.py --fetch        # pull new receipts
python main.py --report       # build today's xlsx + pdf
python main.py --all          # both
python main.py --reclassify   # re-run game attribution on cached rows
```

## Gmail API setup (one-time)
1. Go to the [Google Cloud Console](https://console.cloud.google.com/) and create a new project (any name is fine).
2. **APIs & Services -> Library** -> search "Gmail API" -> **Enable**.
3. **APIs & Services -> OAuth consent screen** -> User type **External** -> fill in app name + your own email as support/dev contact -> save. Add yourself as a **Test user** while the app is in "Testing".
4. **APIs & Services -> Credentials** -> **Create Credentials -> OAuth client ID** -> Application type **Desktop app** -> name it (e.g. "hoyoverse-tracker") -> create.
5. Click the download icon next to the new client, save the file as **`credentials.json`** in this project's root directory (next to `main.py`).
6. First run of `python main.py --fetch` will open your browser for consent and write a `token.json` next to `credentials.json`. Subsequent runs reuse the token silently (refreshed automatically).

The OAuth scope is **read-only** (`gmail.readonly`) — this tool cannot modify or send mail.

`credentials.json` and `token.json` are gitignored.

## CLI reference
```text
python main.py [--db PATH] [--config PATH] [--output DIR]
               [--credentials PATH] [--token PATH] [-v]
               (--fetch | --report | --all | --reclassify | --sample)
```

| Flag           | What it does                                                                     |
| -------------- | -------------------------------------------------------------------------------- |
| `--fetch`      | Auth with Gmail, fetch every matching receipt, parse + classify + upsert into DB |
| `--report`     | Read DB and write `output/hoyoverse_spending_YYYY-MM-DD.xlsx` and `..._report.pdf` |
| `--all`        | `--fetch` then `--report`                                                        |
| `--reclassify` | Re-runs `classifier.classify` over every cached purchase                         |
| `--sample`     | Build sample xlsx + pdf from mock receipts, no Gmail required                    |
| `-v`           | Verbose logging (DEBUG to stdout)                                                |

Warnings/errors are also written to `tracker.log` (rotating, 5 MB).

## Extending game attribution
Open [config/item_mapping.json](config/item_mapping.json) and add the new item name(s) to the appropriate game's list. Then:
```powershell
python main.py --reclassify
```
This re-runs attribution over every cached purchase without re-hitting Gmail. Any rows still marked `Unknown` are logged to `tracker.log` so you can spot what's missing.

## Project layout
```
hoyoverse-tracker/
├── README.md
├── requirements.txt
├── main.py                       # CLI entry point
├── config/
│   └── item_mapping.json         # item -> game lookup (easily extensible)
├── src/
│   ├── gmail_client.py           # OAuth + MIME walking
│   ├── parser.py                 # receipt text -> Receipt
│   ├── database.py               # SQLite cache
│   ├── classifier.py             # item + self-learning UID -> game
│   ├── analytics.py              # summary statistics (pandas)
│   ├── spreadsheet.py            # openpyxl workbook
│   ├── pdf_report.py             # reportlab + matplotlib report
│   └── samples.py                # mock receipts + sample driver
├── tests/                        # pytest fixtures and parser tests
└── output/                       # generated xlsx + pdf
```

## Decisions documented for the curious
- **Python 3.10+** required (`X | Y` union syntax, modern dataclasses).
- **reportlab** chosen over weasyprint to avoid Windows GTK/Pango system dependencies.
- **Self-learning UID map** rather than the spec's UID-prefix heuristic — HoYoverse UIDs encode region, not game, so the prefix alone can't distinguish Genshin/HSR/ZZZ. The first unambiguous item on a UID locks that account's game; future ambiguous items inherit it.
- **`Decimal` everywhere** for money. Pandas converts to `float` for aggregations; final report values are re-quantized back to two decimal places.
- **Lazy imports** for Google + BeautifulSoup so parser tests and `--sample` run without the Gmail stack installed.
- **Currency**: receipts use `US$`. The currency token is parsed and stored as `USD`. Aggregations assume a single currency.

## Running tests
```powershell
python -m pytest tests/
```
Parser correctness is independent of Gmail — fixtures live in [tests/fixtures/](tests/fixtures/).

## Troubleshooting
- **"Missing credentials.json"** — see Gmail API setup above; the file must be in the project root.
- **OAuth redirect fails** — make sure you're using a Desktop app OAuth client, not a Web app one. The `run_local_server` flow needs the Desktop type.
- **Token expired / refresh failed** — delete `token.json` and re-run `--fetch`; you'll be prompted to consent again.
- **An item shows as `Unknown`** — add the product name to [config/item_mapping.json](config/item_mapping.json) and run `--reclassify`.
