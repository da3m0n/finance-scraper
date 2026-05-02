from __future__ import annotations

import copy
import os
import argparse
import requests
import pandas as pd
import yfinance as yf
import utils


from bs4 import BeautifulSoup
from pathlib import Path
from typing import Dict, Iterable, List, Any
from dataclasses import dataclass, field
from models import Cell, Row, StatementConfig

import xlsxwriter
from xlsxwriter import Workbook
from xlsxwriter.worksheet import Worksheet

# ---------------------------------------------------------------------------
# Statement registry
# ---------------------------------------------------------------------------

STATEMENTS: dict[str, StatementConfig] = {
    "income": StatementConfig(slug="", sheet_name="Income Statement"),
    "balance-sheet": StatementConfig(slug="/balance-sheet", sheet_name="Balance Sheet"),
    "cash-flow": StatementConfig(slug="/cash-flow-statement", sheet_name="Cash Flow"),
    "ratios": StatementConfig(slug="/ratios", sheet_name="Ratios"),
}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0 Safari/537.36"
)


# ---------------------------------------------------------------------------
# Scraping helpers
# ---------------------------------------------------------------------------

def extract_visible_text(cell) -> str:
    """Return the desktop-visible text from a table cell element."""
    desktop_span = cell.find("span", class_="hidden sm:inline")
    if desktop_span:
        return desktop_span.get_text(strip=True)

    inner_div = cell.find("div")
    if inner_div:
        return inner_div.get_text(strip=True)

    cell_copy = copy.copy(cell)
    for mobile_span in cell_copy.find_all("span", class_="inline"):
        classes = mobile_span.get("class", [])
        if "sm:hidden" in classes or "sm:inline" not in classes:
            mobile_span.decompose()

    return cell_copy.get_text(strip=True)


def extract_financial_table(html: str) -> tuple[list[Row], list[Row]]:
    """Parse the financials table from raw HTML.

    Returns:
        header: list of Row objects (typically 2 rows — period labels)
        rows:   list of Row objects (the financial data)
    """
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", class_="financials-table")

    if not table:
        raise ValueError("Financials table not found on the page")

    # --- Header ---
    thead = table.find("thead")
    header: list[Row] = []
    for tr in thead.find_all("tr"):
        cells = [
            Cell(extract_visible_text(c), {"bold": True})
            for c in tr.find_all(["th", "td"])
        ]
        header.append(Row(cells=cells))

    # --- Body ---
    rows: list[Row] = []
    for tr in table.find("tbody").find_all("tr"):
        raw_cells = tr.find_all(["th", "td"])
        row_cells: list[Cell] = []

        for i, cell in enumerate(raw_cells):
            text = extract_visible_text(cell)
            classes = cell.get("class", [])

            is_red   = any("text-red"   in cls for cls in classes)
            is_green = any("text-green" in cls for cls in classes)
            bold     = any("bold"       in cls for cls in classes)

            row_cells.append(Cell(text, {"is_red": is_red, "is_green": is_green, "bold": bold}))

        rows.append(Row(row_cells))

    return header, rows


def fetch_html(url: str) -> str:
    print(f"Fetching: {url}")
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    resp.raise_for_status()
    print(f"  → {len(resp.text):,} characters")
    return resp.text


def fetch_company_name(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.find("h1")
    if h1:
        name = h1.get_text(strip=True).split("(")[0].strip()
        if name:
            return name
    return "Unknown"


def build_stockanalysis_url(symbol: str, statement_key: str, period: str = "quarterly") -> str:
    cfg = STATEMENTS[statement_key]
    base = f"https://stockanalysis.com/stocks/{symbol.lower()}/financials{cfg.slug}/"
    return f"{base}?p={period}"


# ---------------------------------------------------------------------------
# Scraping entry points
# ---------------------------------------------------------------------------

def scrape_statement(symbol: str, key: str, period: str = "quarterly") -> tuple[list[Row], list[Row]]:
    """Fetch and parse one financial statement.

    Returns:
        header: list[Row]
        rows:   list[Row]
    """
    url = build_stockanalysis_url(symbol, key, period)
    html = fetch_html(url)
    return extract_financial_table(html)


# ---------------------------------------------------------------------------
# Excel export
# ---------------------------------------------------------------------------

def _get_fmt(cell: Cell) -> dict:
    """Safely extract format flags from a Cell, regardless of storage style."""
    if isinstance(cell.fmt, dict):
        return {
            "is_red":   cell.fmt.get("is_red",   False),
            "is_green": cell.fmt.get("is_green", False),
            "bold":     cell.fmt.get("bold",     False),
        }
    # Fallback: no formatting
    return {"is_red": False, "is_green": False, "bold": False}


def auto_size_columns(worksheet: Worksheet, header: list[Row], rows: list[Row]) -> None:
    num_cols = len(header[0].cells)
    for col in range(num_cols):
        max_len = max(
            (len(str(row.cells[col].value)) for row in header + rows if col < len(row.cells)),
            default=8,
        )
        worksheet.set_column(col, col, max_len + 2)


def export_statement(
    writer: pd.ExcelWriter,
    sheet_name: str,
    company: str,
    statement: str,
    period: str,
    header: list[Row],
    rows: list[Row],
) -> None:
    """Write a single statement to a new worksheet with full formatting."""

    wb: Workbook = writer.book
    ws: Worksheet = wb.add_worksheet(sheet_name)
    writer.sheets[sheet_name] = ws

    formats   = utils.create_formats(wb)
    get_format = utils.create_format_cache(wb)

    num_cols   = len(header[0].cells)
    title_text = f"{company} — {statement} ({period})"
    ws.merge_range(0, 0, 0, num_cols - 1, title_text, formats["title"])

    # --- Header rows (start at row 2 to leave row 0 for the title) ---
    HEADER_START = 2
    for r, header_row in enumerate(header):
        for c, cell in enumerate(header_row.cells):
            fmt_dict = _get_fmt(cell)
            fmt = get_format(fmt_dict) if any(fmt_dict.values()) else formats.get("header")
            ws.write(HEADER_START + r, c, cell.value, fmt)

    # --- Data rows ---
    DATA_START = HEADER_START + len(header)

    # Alternating row background
    last_col   = num_cols - 1
    data_end   = DATA_START + len(rows) - 1
    ws.conditional_format(
        DATA_START, 0, data_end, last_col,
        {
            "type":     "formula",
            "criteria": "=MOD(ROW(),2)=1",
            "format":   wb.add_format({"bg_color": "#EBF3FB"}),
        },
    )

    # Thick border under the last header row
    ws.conditional_format(
        DATA_START - 1, 0, DATA_START - 1, last_col,
        {"type": "no_errors", "format": wb.add_format({"bottom": 6})},
    )

    # Write each data row with its cell-level formatting
    for r, row in enumerate(rows):
        for c, cell in enumerate(row.cells):
            fmt_dict = _get_fmt(cell)
            fmt = get_format(fmt_dict) if any(fmt_dict.values()) else None
            ws.write(DATA_START + r, c, cell.value, fmt)

    ws.freeze_panes(DATA_START, 1)
    auto_size_columns(ws, header, rows)


def scrape_symbol_to_excel(
    symbol: str,
    statements: Iterable[str] = ("income", "balance-sheet", "cash-flow"),
    period: str = "quarterly",
    output_path: str | Path | None = None,
) -> Path:
    """Scrape all requested statements and write to a single Excel workbook."""

    symbol = symbol.lower()
    default_path = f"output/{symbol}/{symbol}_Financials_{period}.xlsx"
    output_path = Path(output_path or default_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    company_name = yf.Ticker(symbol).info.get("shortName", symbol.upper())

    with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
        for key in statements:
            header, rows = scrape_statement(symbol, key, period)
            export_statement(
                writer,
                sheet_name=key,
                company=company_name,
                statement=key,
                period=period,
                header=header,
                rows=rows,
            )
            # NOTE: No second df.to_excel() call — export_statement writes
            # everything including the data rows with their formatting.

    print(f"Saved: {output_path}")
    return output_path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scrape StockAnalysis financials into an Excel workbook."
    )
    parser.add_argument("symbol", help="Ticker symbol, e.g. AAPL, MSFT")
    parser.add_argument(
        "-p", "--period", default="quarterly",
        help="Financial period (default: quarterly)",
    )
    parser.add_argument(
        "-s", "--statements",
        nargs="+",
        choices=list(STATEMENTS.keys()),
        default=["income", "ratios"],
        help="Statements to scrape (default: income ratios)",
    )
    parser.add_argument(
        "-o", "--output-path",
        help="Output Excel path (default: output/<symbol>/<symbol>_Financials_<period>.xlsx)",
    )

    args = parser.parse_args()
    scrape_symbol_to_excel(
        symbol=args.symbol,
        statements=args.statements,
        period=args.period,
        output_path=args.output_path,
    )


if __name__ == "__main__":
    main()