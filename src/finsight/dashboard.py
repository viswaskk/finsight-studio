#!/usr/bin/env python3
"""
Dashboard Generation Module for FinSight Studio
Aggregates statement records, runs analytical aggregates, and generates the interactive HTML dashboard.
"""

import argparse
import collections
import http.server
import json
import os
import re
import shutil
import socketserver
import statistics
import sys
import urllib.parse
import webbrowser
from datetime import datetime
from typing import Any

from finsight import gemini as gemini_processor
from finsight.config import (
    categorize_transaction,
    env_truthy,
    get_clean_merchant,
    is_bill_payment,
    load_budgets,
    load_card_mappings,
    load_categories,
    load_dotenv,
    parse_env_paths,
    parse_iso_date,
    resolve_password,
)
from finsight.parsers import (
    collect_pdf_files_from_dirs,
    load_transactions_from_csv,
    parse_pdf_batch,
    sort_files_by_date,
)
from finsight.paths import PROJECT_ROOT, TEMPLATES_DIR


def standardize_transactions(
    transactions: list[dict[str, Any]],
    categories: dict[str, list[str]]
) -> list[dict[str, Any]]:
    """
    Standardizes transaction attributes, parses rewards points, cleans raw descriptions,
    and extracts merchant/counterparty details.
    """
    standardized: list[dict[str, Any]] = []
    payment_patterns = categories.get("Payment") or categories.get("__payments__")

    for tx in transactions:
        desc = str(tx.get('description', ''))
        amount = float(tx.get('amount', 0.0))
        date_obj = parse_iso_date(tx.get('date'))

        card = tx.get('card', 'Unknown')
        account_type = tx.get('account_type', 'credit')
        is_payment = bool(tx.get('is_payment')) or (
            (account_type == "credit") and is_bill_payment(desc, payment_patterns)
        )

        if is_payment:
            standardized.append({
                'date': date_obj,
                'description': desc,
                'amount': amount,
                'points': int(tx.get('points', 0) or 0),
                'is_payment': True,
                'card': card,
                'account_type': account_type,
                'category': tx.get('category', 'Payment'),
                'merchant': tx.get('merchant', 'Payment'),
                'counterparty': tx.get('counterparty', 'Payment'),
                'description_type': tx.get('description_type', 'transfer')
            })
            continue

        raw_points = int(tx.get('points', 0) or 0)
        if account_type == "credit" and raw_points == 0:
            # Extract point suffix values (e.g. HDFC card descriptions suffix "+ 295")
            match = re.search(r'\s+([\+\-]\s*\d+)\s*$', desc)
            if match:
                pts_str = match.group(1).replace(" ", "")
                try:
                    points = int(pts_str)
                    desc = desc[:match.start()].strip()
                except ValueError:
                    points = raw_points
            else:
                points = raw_points
        else:
            points = raw_points

        standardized.append({
            'date': date_obj,
            'description': desc,
            'amount': amount,
            'points': points,
            'is_payment': False,
            'card': card,
            'account_type': account_type,
            'category': tx.get('category'),
            'merchant': tx.get('merchant'),
            'counterparty': tx.get('counterparty'),
            'description_type': tx.get('description_type')
        })

    return standardized


def calculate_analysis(
    transactions: list[dict[str, Any]],
    categories: dict[str, list[str]]
) -> dict[str, Any]:
    """
    Computes clean spending aggregations, monthly trends, categories distributions,
    and merchant statistics for dashboard and AI engine usage.
    """
    # First standardize transactions attributes
    standardized_txs = standardize_transactions(transactions, categories)

    net_spending = 0.0
    total_debited = 0.0
    total_credited = 0.0
    total_points = 0

    all_months = set()
    all_categories = set()
    monthly_spending = collections.defaultdict(float)
    monthly_credits = collections.defaultdict(float)
    category_spending = collections.defaultdict(float)
    category_monthly_spending = collections.defaultdict(lambda: collections.defaultdict(float))
    day_of_week_spending = collections.defaultdict(float)
    merchant_spending = collections.defaultdict(float)
    merchant_counts = collections.defaultdict(int)

    formatted_transactions: list[dict[str, Any]] = []

    for tx in standardized_txs:
        amount = tx['amount']
        desc = tx['description']
        date_obj = tx['date']
        points = tx['points']
        is_payment = tx['is_payment']
        card = tx['card']
        account_type = tx['account_type']

        # Determine assigned category and merchant
        assigned_cat = tx.get('category') or (categorize_transaction(desc, categories) if not is_payment else 'Payment')
        assigned_merchant = tx.get('merchant') or (get_clean_merchant(desc, categories) if not is_payment else 'Payment')
        assigned_counterparty = tx.get('counterparty') or assigned_merchant or desc

        formatted_transactions.append({
            'date': date_obj.strftime("%Y-%m-%d %H:%M"),
            'description': desc,
            'points': points,
            'amount': amount,
            'category': assigned_cat,
            'is_payment': is_payment,
            'month': date_obj.strftime("%Y-%m"),
            'card': card,
            'merchant': assigned_merchant,
            'counterparty': assigned_counterparty,
            'description_type': tx.get('description_type') or 'unknown',
            'account_type': account_type
        })

        if is_payment:
            if amount > 0:
                total_credited += amount
            continue

        total_points += points
        month_key = date_obj.strftime("%Y-%m")
        day_name = date_obj.strftime("%A")
        all_months.add(month_key)
        all_categories.add(assigned_cat)

        if amount < 0:
            # Outflow
            spent_amt = abs(amount)
            total_debited += spent_amt
            net_spending += spent_amt

            monthly_spending[month_key] += spent_amt
            category_spending[assigned_cat] += spent_amt
            category_monthly_spending[month_key][assigned_cat] += spent_amt
            day_of_week_spending[day_name] += spent_amt

            merchant_spending[assigned_merchant] += spent_amt
            merchant_counts[assigned_merchant] += 1
        else:
            # Inflow / Refund
            total_credited += amount
            net_spending -= amount
            monthly_credits[month_key] += amount

    # Chronological month options
    unique_months = sorted(all_months)
    num_months = len(unique_months) if unique_months else 1
    avg_monthly_spend = net_spending / num_months

    months_options: list[dict[str, str]] = []
    for m in unique_months:
        try:
            dt = datetime.strptime(m, "%Y-%m")
            m_name = dt.strftime("%B %Y")
        except Exception:
            m_name = m
        months_options.append({'value': m, 'label': m_name})

    # Volatility CV metric
    monthly_net = []
    for m in unique_months:
        monthly_net.append(monthly_spending.get(m, 0.0) - monthly_credits.get(m, 0.0))

    volatility_cv = 0.0
    volatility_level = "Low"
    if len(monthly_net) >= 2:
        std_dev = statistics.stdev(monthly_net)
        mean_val = statistics.mean(monthly_net)
        if mean_val > 0:
            volatility_cv = (std_dev / mean_val) * 100.0
            if volatility_cv > 50.0:
                volatility_level = "High"
            elif volatility_cv > 25.0:
                volatility_level = "Moderate"

    # Sort categories and merchants
    sorted_categories = sorted(category_spending.items(), key=lambda x: x[1], reverse=True)
    sorted_merchants = sorted(merchant_spending.items(), key=lambda x: x[1], reverse=True)[:10]

    # Days spending standards
    days_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    day_spending_list = [day_of_week_spending.get(d, 0.0) for d in days_order]

    weekend_spend = day_of_week_spending.get("Saturday", 0.0) + day_of_week_spending.get("Sunday", 0.0)
    weekday_spend = sum(day_of_week_spending.values()) - weekend_spend
    weekend_ratio = (weekend_spend / (weekend_spend + weekday_spend) * 100.0) if (weekend_spend + weekday_spend) > 0 else 0.0

    return {
        'net_spending': net_spending,
        'total_debited': total_debited,
        'total_credited': total_credited,
        'total_points': total_points,
        'avg_monthly_spend': avg_monthly_spend,
        'num_transactions': len(formatted_transactions),
        'unique_months': unique_months,
        'months_options': months_options,
        'monthly_spending_values': [monthly_spending.get(m, 0.0) for m in unique_months],
        'monthly_credits_values': [monthly_credits.get(m, 0.0) for m in unique_months],
        'categories': [c[0] for c in sorted_categories],
        'category_spending': [c[1] for c in sorted_categories],
        'days': days_order,
        'day_spending': day_spending_list,
        'merchants': [m[0] for m in sorted_merchants],
        'merchant_spending': [m[1] for m in sorted_merchants],
        'transactions': formatted_transactions,
        'categories_list': sorted(all_categories),
        'weekend_ratio': weekend_ratio,
        'volatility_cv': volatility_cv,
        'volatility_level': volatility_level
    }


def build_dashboard_analysis(
    transactions: list[dict[str, Any]],
    categories: dict[str, list[str]],
    api_key: str | None = None,
    gemini_cache: str = "gemini_cache.json",
    enrich_model: str | None = None,
    insights_model: str | None = None,
    strict_scrub: bool = False,
) -> dict[str, Any]:
    """Runs standardization before optional Gemini enrichment and generates scoped insights."""
    working_txs = standardize_transactions(transactions, categories)

    client = None
    eff_enrich_model = enrich_model or gemini_processor.DEFAULT_ENRICH_MODEL
    eff_insights_model = insights_model or enrich_model or gemini_processor.DEFAULT_INSIGHTS_MODEL

    if api_key and gemini_processor:
        client = gemini_processor.create_gemini_client(api_key)
        if client is not None:
            print(f"🤖 Pluggable Gemini enabled. Enriching transactions using Gemini ({eff_enrich_model})...")
            try:
                working_txs = gemini_processor.enrich_transactions_with_gemini(
                    working_txs,
                    api_key,
                    categories,
                    cache_path=gemini_cache,
                    model=eff_enrich_model,
                    strict_scrub=strict_scrub,
                    client=client,
                )
            except Exception as e:
                print(
                    f"Warning: Gemini transaction enrichment failed: {e}. Falling back to offline analytics.",
                    file=sys.stderr,
                )
    else:
        print("ℹ️ No Gemini API key provided or processor unavailable. Using offline rules classification.")

    analysis_data = calculate_analysis(working_txs, categories)

    if api_key and client is not None:
        print("🤖 Generating Smart Spending Insights via Gemini...")
        insights_by_tab: dict[str, list[dict[str, Any]]] = {}
        for scope in ("credit", "bank"):
            scoped_txs = [tx for tx in working_txs if tx.get("account_type", "credit") == scope]
            if not scoped_txs:
                continue
            scoped_stats = calculate_analysis(scoped_txs, categories)
            try:
                scoped_insights = gemini_processor.generate_gemini_insights(
                    scoped_stats,
                    scoped_txs,
                    api_key,
                    model=eff_insights_model,
                    scope=scope,
                    cache_path=gemini_cache,
                    strict_scrub=strict_scrub,
                    client=client,
                )
                if scoped_insights:
                    insights_by_tab[scope] = scoped_insights
            except Exception as e:
                print(
                    f"Warning: Gemini smart insights generation failed for '{scope}': {e}.",
                    file=sys.stderr,
                )

        if insights_by_tab:
            total_insights = sum(len(v) for v in insights_by_tab.values())
            print(f"✓ Successfully generated {total_insights} smart Gemini insight(s)!")
            analysis_data["gemini_insights_by_tab"] = insights_by_tab
            analysis_data["gemini_insights"] = (
                insights_by_tab.get("credit") or insights_by_tab.get("bank") or []
            )

    return analysis_data


def save_dashboard_json(data: dict[str, Any], output_file: str) -> str:
    """Saves the computed dashboard analytical dataset into a decoupled JSON file."""
    dashboard_data = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'transactions': data['transactions'],
        'categories_list': data['categories_list'],
        'months_options': data['months_options'],
        'unique_months': data['unique_months']
    }

    if 'gemini_insights' in data:
        dashboard_data['gemini_insights'] = data['gemini_insights']
    if 'gemini_insights_by_tab' in data:
        dashboard_data['gemini_insights_by_tab'] = data['gemini_insights_by_tab']
    if data.get('budgets'):
        dashboard_data['budgets'] = data['budgets']

    output_dir = os.path.dirname(os.path.abspath(output_file))
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    json_output_path = os.path.join(output_dir, "dashboard_data.json")

    with open(json_output_path, 'w', encoding='utf-8') as f:
        json.dump(dashboard_data, f, indent=2, ensure_ascii=False)

    print(f"✓ Spending analysis data saved to: {json_output_path}")
    return json_output_path


ALLOWED_DASHBOARD_ASSETS = {
    "chart.umd.min.js": "application/javascript; charset=utf-8",
    "dashboard.css": "text/css; charset=utf-8",
    "dashboard_core.js": "application/javascript; charset=utf-8",
    "dashboard.js": "application/javascript; charset=utf-8",
}


def copy_dashboard_assets(template_dir: str, output_html_path: str) -> None:
    """Copies the dashboard HTML template and static offline assets to the output directory."""
    abs_output_html = os.path.abspath(output_html_path)
    output_dir = os.path.dirname(abs_output_html)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    template_html = os.path.join(template_dir, "dashboard.html")
    if os.path.exists(template_html) and os.path.abspath(template_html) != abs_output_html:
        try:
            shutil.copy2(template_html, abs_output_html)
            print(f"✓ Copied static HTML dashboard template to: {output_html_path}")
        except Exception as e:
            print(f"Warning: Could not copy static HTML template: {e}", file=sys.stderr)

    src_assets_dir = os.path.join(template_dir, "dashboard_assets")
    dst_assets_dir = os.path.join(output_dir, "dashboard_assets")
    if os.path.isdir(src_assets_dir) and os.path.abspath(src_assets_dir) != os.path.abspath(dst_assets_dir):
        try:
            os.makedirs(dst_assets_dir, exist_ok=True)
            for entry in os.scandir(src_assets_dir):
                if entry.is_file():
                    shutil.copy2(entry.path, os.path.join(dst_assets_dir, entry.name))
        except Exception as e:
            print(f"Warning: Could not copy dashboard assets: {e}", file=sys.stderr)


def create_dashboard_server(
    html_path: str,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> tuple[socketserver.TCPServer, int]:
    """Creates a locked-down localhost HTTP server serving only the dashboard files."""
    abs_html_path = os.path.abspath(html_path)
    html_dir = os.path.dirname(abs_html_path)
    html_file = os.path.basename(abs_html_path)
    json_path = os.path.join(html_dir, "dashboard_data.json")
    assets_dir = os.path.join(html_dir, "dashboard_assets")

    class AllowlistedDashboardHandler(http.server.BaseHTTPRequestHandler):
        def _send_bytes(self, status: int, content_type: str, payload: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            req_path = urllib.parse.urlsplit(self.path).path
            target_file: str | None = None
            content_type = "application/octet-stream"

            if req_path in ("/", f"/{html_file}"):
                target_file = abs_html_path
                content_type = "text/html; charset=utf-8"
            elif req_path == "/dashboard_data.json":
                target_file = json_path
                content_type = "application/json; charset=utf-8"
            elif req_path.startswith("/dashboard_assets/"):
                asset_name = req_path[len("/dashboard_assets/"):]
                if asset_name in ALLOWED_DASHBOARD_ASSETS:
                    target_file = os.path.join(assets_dir, asset_name)
                    content_type = ALLOWED_DASHBOARD_ASSETS[asset_name]

            if not target_file or not os.path.isfile(target_file):
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found")
                return

            try:
                with open(target_file, "rb") as f:
                    data = f.read()
                self._send_bytes(200, content_type, data)
            except OSError:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found")

        def log_message(self, format: str, *args: Any) -> None:
            pass

    class ReusableTCPServer(socketserver.TCPServer):
        allow_reuse_address = True

    httpd = ReusableTCPServer((host, port), AllowlistedDashboardHandler)
    actual_port = httpd.server_address[1]
    return httpd, actual_port


def serve_dashboard(html_path: str, no_open: bool = False) -> None:
    """Serves the dashboard via a locked-down localhost HTTP server."""
    html_file = os.path.basename(os.path.abspath(html_path))
    port = 8000
    server_started = False

    while not server_started and port < 9000:
        try:
            httpd, actual_port = create_dashboard_server(html_path, host="127.0.0.1", port=port)
            server_started = True
            with httpd:
                print("\n==========================================================")
                print("✓ FinSight Studio Analytics Server is now active!")
                print(f"  ➜  Dashboard: http://127.0.0.1:{actual_port}/{html_file}")
                print(f"  ➜  Data API:  http://127.0.0.1:{actual_port}/dashboard_data.json")
                print("==========================================================\n")
                print("Press Ctrl+C to stop the local server and exit.")

                if not no_open:
                    webbrowser.open(f"http://127.0.0.1:{actual_port}/{html_file}")

                try:
                    httpd.serve_forever()
                except KeyboardInterrupt:
                    print("\nStopping Spend Analytics local server...")
        except OSError:
            port += 1


def main() -> None:
    """CLI orchestration wrapper for dashboard builder."""
    parser = argparse.ArgumentParser(description="Generate premium financial analytics HTML dashboard")
    group = parser.add_mutually_exclusive_group(required=False)
    group.add_argument("--csv", help="Path to pre-parsed transaction CSV file")
    group.add_argument(
        "--dir",
        action="append",
        help="Path to a directory containing PDF statements (may be repeated)",
    )
    group.add_argument("--file", help="Path to a single PDF statement")
    group.add_argument("--json", help="Path to existing dashboard JSON data to serve")
    group.add_argument(
        "--demo",
        action="store_true",
        help="Launch dashboard with the bundled demo dataset",
    )
    parser.add_argument(
        "--demo-if-unconfigured",
        action="store_true",
        help=argparse.SUPPRESS,
    )

    parser.add_argument("--env-file", default=None, help="Path to a .env file for default settings")
    parser.add_argument("--no-env", action="store_true", help="Do not load settings from .env")
    parser.add_argument("--name", help="Cardholder name (required for PDF parsing)")
    parser.add_argument(
        "--password",
        default="",
        help="PDF password (prefer FINSIGHT_PDF_PASSWORD env var or --prompt-password to avoid shell history)",
    )
    parser.add_argument(
        "--prompt-password",
        action="store_true",
        help="Prompt interactively for the PDF password without echoing input",
    )
    parser.add_argument("--categories", default=None, help="Path to categories JSON file")
    parser.add_argument("--cards", default=None, help="Path to cards mapping JSON file")
    parser.add_argument("--budgets", default=None, help="Path to monthly category budgets JSON file")
    parser.add_argument("--output", default=None, help="Output path for the HTML dashboard")
    parser.add_argument("--sortformat", help="Date format in PDF filenames for sorting (e.g., %%d-%%m-%%Y)")
    parser.add_argument("--no-open", action="store_true", help="Do not open dashboard in browser automatically")
    parser.add_argument("--no-serve", action="store_true", help="Do not start the local HTTP web server")
    parser.add_argument("--no-recursive", action="store_true", help="Do not scan subdirectories when using --dir")
    parser.add_argument("--strict", action="store_true", help="Fail immediately on any corrupt/unsupported PDF")
    parser.add_argument("--csv-card", help="Default Card/Account label when importing bank CSV exports")
    parser.add_argument(
        "--csv-account-type",
        choices=["credit", "bank"],
        help="Override account type when importing CSV exports",
    )
    parser.add_argument("--debug", action="store_true", help="Enable debug logging for PDF parsing")

    # Pluggable Gemini Configurations
    parser.add_argument("--gemini-key", help="Gemini API Key (can also set GEMINI_API_KEY env var)")
    parser.add_argument("--gemini-cache", default=None, help="Path to Gemini descriptions cache file")
    parser.add_argument(
        "--gemini-model",
        default=None,
        help="Gemini model override for both enrichment and insights (defaults to flash-lite / 3.6-flash)",
    )
    parser.add_argument(
        "--gemini-insights-model",
        default=None,
        help="Gemini model override specifically for generating Smart Insights",
    )
    parser.add_argument(
        "--strict-scrub",
        action="store_true",
        help="Aggressively redact UPI handles and personal names before sending descriptions to Gemini",
    )

    args = parser.parse_args()

    if not args.no_env:
        try:
            load_dotenv(args.env_file)
        except FileNotFoundError as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)

    categories_path = args.categories or os.environ.get("FINSIGHT_CATEGORIES") or "categories.json"
    cards_path = args.cards or os.environ.get("FINSIGHT_CARDS") or "cards.json"
    budgets_path = args.budgets or os.environ.get("FINSIGHT_BUDGETS") or "budgets.json"
    output_path = os.path.expanduser(args.output or os.environ.get("FINSIGHT_OUTPUT") or "dashboard.html")
    sortformat = args.sortformat or os.environ.get("FINSIGHT_SORTFORMAT") or None
    name = args.name or os.environ.get("FINSIGHT_NAME") or None
    prompt_password = args.prompt_password or env_truthy(os.environ.get("FINSIGHT_PROMPT_PASSWORD"))
    no_recursive = args.no_recursive or env_truthy(os.environ.get("FINSIGHT_NO_RECURSIVE"))
    strict = args.strict or env_truthy(os.environ.get("FINSIGHT_STRICT"))
    no_open = args.no_open or env_truthy(os.environ.get("FINSIGHT_NO_OPEN"))
    no_serve = args.no_serve or env_truthy(os.environ.get("FINSIGHT_NO_SERVE"))
    csv_card = args.csv_card or os.environ.get("FINSIGHT_CSV_CARD") or None
    csv_account_type = args.csv_account_type or os.environ.get("FINSIGHT_CSV_ACCOUNT_TYPE") or None
    gemini_cache = os.path.expanduser(
        args.gemini_cache or os.environ.get("FINSIGHT_GEMINI_CACHE") or "gemini_cache.json"
    )
    gemini_model = args.gemini_model or os.environ.get("FINSIGHT_GEMINI_MODEL") or None
    gemini_insights_model = args.gemini_insights_model or os.environ.get("FINSIGHT_GEMINI_INSIGHTS_MODEL") or None
    strict_scrub = args.strict_scrub or env_truthy(os.environ.get("FINSIGHT_STRICT_SCRUB"))

    effective_csv: str | None = None
    effective_dirs: list[str] = []
    effective_file: str | None = None
    effective_json: str | None = None

    if args.demo:
        effective_csv = str(PROJECT_ROOT / "assets" / "demo_data.csv")
    elif args.csv:
        effective_csv = os.path.expanduser(args.csv)
    elif args.dir:
        effective_dirs = [os.path.expanduser(d) for d in args.dir]
    elif args.file:
        effective_file = os.path.expanduser(args.file)
    elif args.json:
        effective_json = os.path.expanduser(args.json)
    else:
        env_dirs: list[str] = []
        seen_dirs: set[str] = set()
        for candidate_dir in (
            parse_env_paths(os.environ.get("FINSIGHT_STATEMENTS_DIR"))
            + parse_env_paths(os.environ.get("FINSIGHT_STATEMENTS_DIRS"))
        ):
            if candidate_dir not in seen_dirs:
                seen_dirs.add(candidate_dir)
                env_dirs.append(candidate_dir)

        if env_dirs:
            effective_dirs = env_dirs
        elif os.environ.get("FINSIGHT_CSV_FILE", "").strip():
            effective_csv = os.path.expanduser(os.environ["FINSIGHT_CSV_FILE"].strip())
        elif args.demo_if_unconfigured:
            print(
                "No statement folders configured in .env. Launching with demo dataset "
                "(copy .env.example to .env to use your own statements)."
            )
            effective_csv = str(PROJECT_ROOT / "assets" / "demo_data.csv")
        else:
            print(
                "Error: No input source specified. Pass --csv, --dir, --file, --json, or --demo, "
                "or set FINSIGHT_STATEMENTS_DIR / FINSIGHT_STATEMENTS_DIRS in .env.",
                file=sys.stderr,
            )
            sys.exit(2)

    template_dir = str(TEMPLATES_DIR)

    if effective_json:
        if not os.path.exists(effective_json):
            print(f"Error: JSON file not found: {effective_json}", file=sys.stderr)
            sys.exit(1)

        output_dir = os.path.dirname(os.path.abspath(output_path))
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
        target_json = os.path.join(output_dir, "dashboard_data.json")

        if os.path.abspath(effective_json) != os.path.abspath(target_json):
            try:
                shutil.copy2(effective_json, target_json)
                print(f"✓ Copied existing JSON data from {effective_json} to {target_json}")
            except Exception as e:
                print(f"Error copying JSON data: {e}", file=sys.stderr)
                sys.exit(1)
        else:
            print(f"✓ Using existing JSON data at {target_json}")

        copy_dashboard_assets(template_dir, output_path)

        if not no_serve:
            serve_dashboard(output_path, no_open=no_open)
        else:
            if not no_open:
                abs_path = os.path.abspath(output_path)
                print("Opening dashboard in default browser...")
                webbrowser.open(f"file://{abs_path}")
        sys.exit(0)

    # Load custom structures
    categories = load_categories(categories_path)
    cards_mapping = load_card_mappings(cards_path)
    budgets = load_budgets(budgets_path)

    transactions: list[dict[str, Any]] = []

    if effective_csv:
        if not os.path.exists(effective_csv):
            print(f"Error: CSV file not found: {effective_csv}", file=sys.stderr)
            sys.exit(1)

        print(f"Loading transactions from CSV: {effective_csv}")
        try:
            transactions = load_transactions_from_csv(
                effective_csv,
                default_card=csv_card,
                default_account_type=csv_account_type,
            )
        except Exception as e:
            print(f"Error importing CSV file {effective_csv}: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        if not name:
            print(
                "Error: --name is required when parsing PDF statements (pass --name or set FINSIGHT_NAME in .env).",
                file=sys.stderr,
            )
            sys.exit(1)

        password = resolve_password(args.password, prompt_password=prompt_password)
        pdf_files: list[str] = []
        if effective_dirs:
            try:
                pdf_files = collect_pdf_files_from_dirs(effective_dirs, recursive=not no_recursive)
            except FileNotFoundError as e:
                print(f"Error: {e}", file=sys.stderr)
                sys.exit(1)
            if not pdf_files:
                print(
                    f"Error: No PDF files found in directories: {', '.join(effective_dirs)}",
                    file=sys.stderr,
                )
                sys.exit(1)
        elif effective_file:
            if not os.path.exists(effective_file):
                print(f"Error: File not found: {effective_file}", file=sys.stderr)
                sys.exit(1)
            pdf_files.append(effective_file)

        if sortformat and pdf_files:
            sort_files_by_date(pdf_files, sortformat)

        print(f"Found {len(pdf_files)} statement PDF(s). Parsing...")
        try:
            result = parse_pdf_batch(
                pdf_files,
                name,
                password,
                cards_mapping=cards_mapping,
                debug=args.debug,
                strict=strict,
            )
        except Exception as e:
            print(f"Error parsing statements: {e}", file=sys.stderr)
            sys.exit(1)

        if result.duplicates_removed:
            print(f"Note: Deduplicated {result.duplicates_removed} overlapping transaction(s).")

        if result.skipped_files:
            print(f"Skipped {len(result.skipped_files)} statement(s):", file=sys.stderr)
            for skipped_path, err in result.skipped_files:
                print(f"  - {os.path.basename(skipped_path)}: {err}", file=sys.stderr)

        for tx in result.merged_transactions:
            transactions.append({
                'date': tx.date,
                'description': tx.description,
                'points': tx.points,
                'amount': tx.amount,
                'card': tx.card,
                'account_type': getattr(tx, 'account_type', 'credit')
            })

    if not transactions:
        print("No transactions loaded or extracted. Exiting.", file=sys.stderr)
        sys.exit(1)

    print(f"Successfully loaded {len(transactions)} transaction records.")
    transactions.sort(key=lambda x: x['date'])

    api_key = args.gemini_key or os.environ.get("GEMINI_API_KEY")
    analysis_data = build_dashboard_analysis(
        transactions,
        categories,
        api_key=api_key,
        gemini_cache=gemini_cache,
        enrich_model=gemini_model,
        insights_model=gemini_insights_model,
        strict_scrub=strict_scrub,
    )
    if budgets:
        analysis_data["budgets"] = budgets

    # Serialize analysis data to JSON
    save_dashboard_json(analysis_data, output_path)

    # Copy static template HTML and offline assets
    copy_dashboard_assets(template_dir, output_path)

    # Serve dashboard locally
    if not no_serve:
        serve_dashboard(output_path, no_open=no_open)
    else:
        if not no_open:
            abs_path = os.path.abspath(output_path)
            print("Opening dashboard in default browser...")
            webbrowser.open(f"file://{abs_path}")


if __name__ == "__main__":
    main()
