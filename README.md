# FinSight Studio

Privacy-first financial statement parser and offline-ready personal finance dashboard for Indian credit cards and bank accounts.

## Key Features

- **Multi-Bank PDF Parsing**: Modular parsers under `src/finsight/parsers/` for HDFC Credit Cards, HDFC Savings/Current Accounts (with running-balance sign reconstruction), ICICI Credit Cards, and SBI Bank Accounts (Format A and Format B).
- **Portal CSV Import**: Ingest bank and card CSV exports via `--csv` (with `--csv-card` and `--csv-account-type` overrides). For `.xls` or `.xlsx` downloads from bank portals, export/save as `.csv` first.
- **Cross-Statement Deduplication**: Occurrence-indexed deduplication drops overlapping rows across adjacent statement PDFs while keeping legitimate identical same-day charges within a statement.
- **100% Offline Interactive Dashboard**: Vendored Chart.js (`chart.umd.min.js`) and system typography require zero external network requests.
- **Security & Privacy Hardening**: Local preview server binds strictly to `127.0.0.1` with a strict file allowlist (`dashboard.html`, `dashboard_data.json`, and `dashboard_assets/*`), disables permissive CORS, and builds table/insights DOM nodes safely without raw HTML injection.
- **Analytics & UX**:
  - Separate **Credit Cards** and **Bank Accounts** views with accurate sign and repayment accounting.
  - Tab-scoped Card, Category, Month, Indian Financial Year (`Apr–Mar`), and Custom Date filters plus Reset Filters.
  - Click-to-filter charts across category slices, monthly trend bars, and top merchants.
  - **Category Budgets** progress cards (`config/budgets.json`) with warning (`>= 80%`) and exceeded (`> 100%`) indicators.
  - **Recurring Commitments** detector surfacing subscriptions and fixed monthly outflows (`>= 3` months, monthly cadence, low amount variance).
  - Decoupled table sorting, 150 ms debounced search across merchant/counterparty/narration/card/category, 100-row pagination with Show All, and **Export CSV** (with formula-injection neutralization).
- **Optional Gemini AI Coach**: Clean up cryptic narrations and generate scoped Coach Insights locally cached in `gemini_cache.json`, with automatic reference/account/phone scrubbing (`--strict-scrub` for aggressive UPI/name redaction).

## Installation

Python 3.10+ is required. Install in editable mode from the repository root:

```bash
# Core PDF/CSV parsing and offline dashboard
pip install -e .

# Optional: include google-genai for AI enrichment and Smart Coach
pip install -e ".[ai]"

# Development: include pytest and ruff
pip install -e ".[dev]"
```

## Quick Start

### One-Command Launcher & `.env` Setup

The fastest way to set up `.venv`, install dependencies, and open the dashboard is with the included launcher scripts (`start.sh` for macOS/Linux, `start.bat` or `start.ps1` for Windows):

```bash
# macOS / Linux (first run creates .venv and installs dependencies automatically)
./start.sh
```

```bat
:: Windows Command Prompt (or double-click start.bat in Explorer)
start.bat
```

```powershell
# Windows PowerShell
.\start.ps1

# If PowerShell blocks script execution due to ExecutionPolicy:
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

On first run, if `.env` is not configured yet, the launcher opens the dashboard using the bundled synthetic dataset (`assets/demo_data.csv`). Once `.venv` exists, subsequent runs skip `pip install` and launch straight into the dashboard.

To point the launcher and CLI at your own PDF statements permanently, copy `.env.example` to `.env` (which is gitignored):

```bash
# macOS / Linux
cp .env.example .env
```

```bat
:: Windows
copy .env.example .env
```

Edit `.env` to configure a single folder (`FINSIGHT_STATEMENTS_DIR`) or multiple folders separated by semicolons (`FINSIGHT_STATEMENTS_DIRS`):

```dotenv
# Single folder (macOS / Linux)
FINSIGHT_STATEMENTS_DIR=~/Documents/Statements
FINSIGHT_NAME="YOUR NAME ON STATEMENT"
FINSIGHT_PROMPT_PASSWORD=true

# Or multiple folders separated by `;` (Windows example)
# FINSIGHT_STATEMENTS_DIRS='C:\Users\YourName\Documents\HDFC;C:\Users\YourName\Documents\ICICI'
```

Useful launcher flags:
- `./start.sh --demo` (or `start.bat --demo` / `.\start.ps1 --demo`): launch the bundled demo data even when `.env` is configured.
- `--ai`: install optional Gemini AI dependencies (`pip install -e ".[ai]"`) and re-sync `.venv`. (Fresh `.venv` installs also include `.[ai]` automatically if `GEMINI_API_KEY` or `FINSIGHT_INSTALL_AI=true` is set in `.env`.)
- `--reinstall`: force re-running `pip install -e` inside `.venv`.

### Manual CLI Quick Start

If you prefer activating `.venv` manually, try the dashboard with the bundled synthetic dataset:

```bash
finsight-dashboard --csv assets/demo_data.csv
```

Or generate from PDF statements without starting a server:

```bash
export FINSIGHT_PDF_PASSWORD="your-statement-password"
finsight-dashboard --dir /path/to/statements --name "YOUR NAME ON STATEMENT" --no-serve --no-open
```

Backward-compatible wrapper scripts `generate_dashboard.py` and `parse_statement.py` remain supported at the repository root.

## CLI Reference

### `finsight-dashboard`

```bash
# Parse one or more directories of PDFs recursively and open dashboard on 127.0.0.1
finsight-dashboard --dir ./statements/credit_cards --dir ./statements/bank --name "CARDHOLDER NAME"

# Launch bundled demo data directly
finsight-dashboard --demo

# Use an explicit .env file or bypass .env auto-loading
finsight-dashboard --env-file ~/finances.env
finsight-dashboard --no-env --csv assets/demo_data.csv

# Prompt interactively for PDF password (recommended over --password)
finsight-dashboard --file statement.pdf --name "CARDHOLDER NAME" --prompt-password

# Import a bank CSV export with an explicit account label and type
finsight-dashboard --csv bank_export.csv --csv-card "HDFC Savings (*9012)" --csv-account-type bank

# Scan only top-level directory and fail fast on any corrupt/unsupported PDF
finsight-dashboard --dir ./statements --name "CARDHOLDER NAME" --no-recursive --strict

# Optional Gemini enrichment + Smart Insights (reads GEMINI_API_KEY env var if --gemini-key omitted)
finsight-dashboard --csv assets/demo_data.csv --strict-scrub
```

Key options:
- `--dir PATH`: directory containing PDF statements; repeat `--dir` to combine multiple folders.
- `--env-file PATH` / `--no-env`: load defaults from a specific `.env` file, or skip loading `./.env`.
- `--categories PATH`, `--cards PATH`, `--budgets PATH`: override config file paths (default resolution checks working directory first, then `config/`).
- `--gemini-model` / `--gemini-insights-model`: override default Gemini models (`gemini-3.5-flash-lite` for batch description cleanup, `gemini-3.6-flash` for insights).
- `--strict-scrub`: aggressively redact UPI handles and personal names before sending descriptions to Gemini.

### `finsight-parse`

Export standardized CSV data directly to stdout or inspect category summaries (also supports repeated `--dir`, `--env-file`, and `--no-env`):

```bash
finsight-parse --dir ./statements/cards --dir ./statements/bank --name "CARDHOLDER NAME" --addheaders > transactions.csv
finsight-parse --dir ./statements --name "CARDHOLDER NAME" --summary --categories config/categories.json
```

## Configuration (`config/`)

Personal config files are gitignored so private card details, merchant overrides, and budgets stay local:

- `config/categories.json`: Tracked generic category keyword rules.
- `config/categories.local.json`: Optional gitignored overrides deep-merged on top of `categories.json`.
- `config/cards.json`: Copy `config/cards.json.example` to map masked account digits or PDF filename prefixes to friendly names.
- `config/budgets.json`: Copy `config/budgets.json.example` to set monthly category limits:

```json
{
  "Food & Dining": 15000,
  "Groceries": 12000,
  "Shopping": 15000,
  "Travel": 20000,
  "Utilities": 6000
}
```

## Privacy & Gemini AI

- By default, **zero network requests** are made during parsing or dashboard viewing.
- Gemini API calls occur only when you pass `--gemini-key` or set `GEMINI_API_KEY`.
- Before calling Gemini, transaction strings have long reference IDs, card/account digit sequences, and 10-digit phone numbers redacted (plus UPI handles/names when `--strict-scrub` is enabled).
- Both batch merchant cleanup and insight generation are cached atomically per batch in `gemini_cache.json` keyed on scrubbed inputs and a SHA-256 summary fingerprint so unchanged re-runs avoid repeat API calls.

## Development & Verification

Run the Python test suite, Node JS unit tests, and linter from the repository root:

```bash
python3 -m pytest -v
node --test tests/js/*.test.mjs
ruff check .
```
