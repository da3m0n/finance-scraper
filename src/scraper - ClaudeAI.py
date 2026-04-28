"""
Financial Statement Scraper
Scrapes financial tables from stockanalysis.com and exports to Excel.
"""

import time
import re
from dataclasses import dataclass
from typing import Optional

import requests
from bs4 import BeautifulSoup
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


# ── Configuration ─────────────────────────────────────────────────────────────

BASE_URL = "https://stockanalysis.com/stocks/{ticker}/financials"

STATEMENTS = {
    "Income Statement": "",
    "Balance Sheet":    "/balance-sheet",
    "Cash Flow":        "/cash-flow-statement",
    "Ratios":           "/ratios",
}

PERIOD = "quarterly"   # "annual" or "quarterly"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

# ── Styles ─────────────────────────────────────────────────────────────────────

HEADER_FILL   = PatternFill("solid", start_color="1F3864")   # dark navy
SUB_FILL      = PatternFill("solid", start_color="2E75B6")   # mid blue
ALT_FILL      = PatternFill("solid", start_color="EBF3FB")   # light blue
WHITE_FILL    = PatternFill("solid", start_color="FFFFFF")

HEADER_FONT   = Font(name="Arial", bold=True, color="FFFFFF", size=11)
SUB_FONT      = Font(name="Arial", bold=True, color="FFFFFF", size=10)
LABEL_FONT    = Font(name="Arial", size=10, color="000000")
NUMBER_FONT   = Font(name="Arial", size=10, color="00008B")  # blue = hard input
TITLE_FONT    = Font(name="Arial", bold=True, size=14, color="1F3864")

THIN_BORDER   = Border(
    bottom=Side(style="thin", color="BDD7EE"),
    top=Side(style="thin", color="BDD7EE"),
)


# ── Scraping ───────────────────────────────────────────────────────────────────

@dataclass
class StatementData:
    name: str
    headers: list[str]
    rows: list[tuple[str, list[str]]]   # (row_label, [values])


def fetch_statement(ticker: str, path_suffix: str, period: str) -> Optional[StatementData]:
    url = f"{BASE_URL.format(ticker=ticker.lower())}{path_suffix}/?p={period}"
    print(f"  Fetching: {url}")

    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"  ERROR fetching {url}: {e}")
        return None

    soup = BeautifulSoup(resp.text, "html.parser")

    # stockanalysis uses a table with class containing "financials-table"
    table = soup.find("table", class_=re.compile(r"financials-table"))
    if not table:
        # Fallback: try any <table> on the page
        table = soup.find("table")
    if not table:
        print("  ERROR: No table found on page")
        return None

    # --- Headers (column dates) ---
    col_headers: list[str] = []
    thead = table.find("thead")
    if thead:
        for th in thead.find_all("th"):
            col_headers.append(th.get_text(strip=True))
    # First column is usually empty / "Quarter" label
    if col_headers and col_headers[0].lower() in ("", "quarter", "year", "period"):
        col_headers = col_headers[1:]

    # --- Rows ---
    rows: list[tuple[str, list[str]]] = []
    tbody = table.find("tbody")
    if tbody:
        for tr in tbody.find_all("tr"):
            cells = tr.find_all(["td", "th"])
            if not cells:
                continue
            label = cells[0].get_text(strip=True)
            values = [c.get_text(strip=True) for c in cells[1:]]
            rows.append((label, values))

    return StatementData(name="", headers=col_headers, rows=rows)


# ── Excel writing ──────────────────────────────────────────────────────────────

def write_sheet(wb: Workbook, sheet_name: str, data: StatementData, ticker: str) -> None:
    ws = wb.create_sheet(title=sheet_name[:31])  # Excel max 31 chars

    # Title row
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(data.headers) + 1)
    title_cell = ws.cell(row=1, column=1,
                         value=f"{ticker.upper()} – {sheet_name} ({PERIOD.capitalize()})")
    title_cell.font = TITLE_FONT
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 24

    # Column headers (row 2)
    ws.cell(row=2, column=1, value="").fill = HEADER_FILL
    for col_idx, col_label in enumerate(data.headers, start=2):
        cell = ws.cell(row=2, column=col_idx, value=col_label)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = THIN_BORDER
    ws.row_dimensions[2].height = 20

    # Data rows
    for row_offset, (label, values) in enumerate(data.rows):
        excel_row = row_offset + 3
        is_alt = row_offset % 2 == 1
        fill = ALT_FILL if is_alt else WHITE_FILL

        # Label cell
        label_cell = ws.cell(row=excel_row, column=1, value=label)
        label_cell.font = LABEL_FONT
        label_cell.fill = fill
        label_cell.border = THIN_BORDER
        label_cell.alignment = Alignment(horizontal="left", indent=1)

        # Value cells
        for col_offset, raw_val in enumerate(values):
            cell = ws.cell(row=excel_row, column=col_offset + 2, value=raw_val)
            cell.font = NUMBER_FONT
            cell.fill = fill
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="right")

    # Column widths
    ws.column_dimensions["A"].width = 38
    for col_idx in range(2, len(data.headers) + 2):
        ws.column_dimensions[get_column_letter(col_idx)].width = 14

    # Freeze panes (freeze top 2 rows + col A)
    ws.freeze_panes = ws.cell(row=3, column=2)

    # Source note at bottom
    note_row = len(data.rows) + 4
    note = ws.cell(row=note_row, column=1,
                   value=f"Source: stockanalysis.com  |  Scraped automatically")
    note.font = Font(name="Arial", italic=True, size=8, color="888888")


def remove_default_sheet(wb: Workbook) -> None:
    if "Sheet" in wb.sheetnames:
        del wb["Sheet"]


# ── Main ───────────────────────────────────────────────────────────────────────

def scrape_financials(ticker: str, period: str = PERIOD, output_path: str = None) -> str:
    if output_path is None:
        output_path = f"{ticker.upper()}_financials_{period}.xlsx"

    print(f"\n{'='*60}")
    print(f"  Scraping financials for: {ticker.upper()}  [{period}]")
    print(f"{'='*60}")

    wb = Workbook()
    remove_default_sheet(wb)

    for sheet_name, path_suffix in STATEMENTS.items():
        print(f"\n[{sheet_name}]")
        data = fetch_statement(ticker, path_suffix, period)
        if data is None:
            print(f"  Skipping {sheet_name} – no data retrieved.")
            continue
        if not data.rows:
            print(f"  Skipping {sheet_name} – table was empty.")
            continue
        write_sheet(wb, sheet_name, data, ticker)
        print(f"  ✓  Written {len(data.rows)} rows × {len(data.headers)} columns")
        time.sleep(1.2)   # polite delay between requests

    if not wb.sheetnames:
        print("\nNo data was scraped – nothing saved.")
        return ""

    wb.save(output_path)
    print(f"\n✅  Saved: {output_path}")
    return output_path


# ── CLI entry point ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Scrape financials from stockanalysis.com")
    parser.add_argument("ticker",  help="Stock ticker symbol, e.g. MA, AAPL, MSFT")
    parser.add_argument("--period", choices=["annual", "quarterly"], default="quarterly",
                        help="Reporting period (default: quarterly)")
    parser.add_argument("--output", default=None,
                        help="Output .xlsx file path (default: TICKER_financials_PERIOD.xlsx)")
    args = parser.parse_args()

    scrape_financials(args.ticker, args.period, args.output)
