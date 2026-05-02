from __future__ import annotations

import copy
import os
import argparse
import requests
import pandas as pd
import yfinance as yf
import utils

from bs4 import BeautifulSoup
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from dataclasses import dataclass, field
from models import Cell, Row, StatementConfig

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# STATEMENTS: Dict[str, StatementConfig] = {
#     "income": StatementConfig(slug="", sheet_name="Income Statement"),
#     "balance-sheet": StatementConfig(slug="/balance-sheet", sheet_name="Balance Sheet"),
#     "cash-flow": StatementConfig(slug="/cash-flow-statement", sheet_name="Cash Flow"),
#     "ratios": StatementConfig(slug="/ratios", sheet_name="Ratios"),
# }

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0 Safari/537.36"
)


# ---------------------------------------------------------------------------
# Scraping helpers
# ---------------------------------------------------------------------------

def extract_visible_text(cell: html) -> str:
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
    """
    Parse the financials table from raw HTML.

    Returns:
        header_rows: list of Row (typically 2 rows: quarter labels + period-end dates)
        data_rows:   list of Row (all body rows with formatting flags on each Cell)
    """
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", class_="financials-table")

    if not table:
        raise ValueError("Financials table not found on the page")

    # ---- header ----
    header_rows: list[Row] = []
    thead = table.find("thead")
    for tr in thead.find_all("tr"):
        cells = [
            Cell(value=extract_visible_text(c), bold=True)
            for c in tr.find_all(["th", "td"])
        ]
        header_rows.append(Row(cells=cells))

    # ---- body ----
    data_rows: list[Row] = []
    for tr in table.find("tbody").find_all("tr"):
        raw_cells = tr.find_all(["th", "td"])
        row_cells: list[Cell] = []

        for i, td in enumerate(raw_cells):
            text = extract_visible_text(td)
            classes = td.get("class", [])

            is_red   = any("text-red"   in cls for cls in classes)
            is_green = any("text-green" in cls for cls in classes)
            bold     = any("bold"       in cls for cls in classes)

            row_cells.append(Cell(value=text, bold=bold, is_red=is_red, is_green=is_green))

        data_rows.append(Row(row_cells))

    return header_rows, data_rows


def fetch_html(url: str) -> str:
    print(f"  Fetching: {url}")
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    resp.raise_for_status()
    print(f"  Received {len(resp.text):,} characters")
    return resp.text


def fetch_company_name(symbol: str) -> str:
    try:
        info = yf.Ticker(symbol).info
        return info.get("shortName") or info.get("longName") or symbol.upper()
    except Exception:
        return symbol.upper()


def scrape_statement(
    symbol: str,
    key: str,
    period: str = "quarterly",
) -> tuple[list[Row], list[Row]]:
    """Fetch and parse one financial statement.  Returns (header_rows, data_rows)."""
    cfg = utils.STATEMENTS[key]
    url = f"https://stockanalysis.com/stocks/{symbol}/financials{cfg.slug}/?p={period}"
    html = fetch_html(url)
    return extract_financial_table(html)




# ---------------------------------------------------------------------------
# Main orchestrator
# ---------------------------------------------------------------------------

def scrape_symbol_to_excel(
    symbol: str,
    statements: Iterable[str] = ("income", "balance-sheet", "cash-flow"),
    period: str = "quarterly",
    output_path: Optional[str] = None,
) -> Path:
    symbol = symbol.lower()
    default_path = f"output/{symbol}/{symbol}_Financials_{period}.xlsx"
    out = Path(output_path or default_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    company_name = fetch_company_name(symbol)
    print(f"Company: {company_name}")

    with pd.ExcelWriter(out, engine="xlsxwriter") as writer:
        for key in statements:
            print(f"\nScraping: {key}")
            header_rows, data_rows = scrape_statement(symbol, key, period)

            utils.write_statement_sheet(
                writer=writer,
                sheet_name=key,
                company=company_name,
                statement_key=key,
                period=period,
                header_rows=header_rows,
                data_rows=data_rows,
            )

    print(f"\nSaved → {out}")
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scrape StockAnalysis financials into a formatted Excel workbook."
    )
    parser.add_argument("symbol", help="Ticker symbol, e.g. AAPL, MSFT, IREN")
    parser.add_argument(
        "-p", "--period",
        default="quarterly",
        help="Period type: annual | quarterly (default: quarterly)",
    )
    parser.add_argument(
        "-s", "--statements",
        nargs="+",
        choices=list(utils.STATEMENTS.keys()),
        default=["income", "ratios"],
        help="Statements to scrape (default: income ratios)",
    )
    parser.add_argument(
        "-o", "--output-path",
        help="Output .xlsx path (default: output/<symbol>/<symbol>_Financials_<period>.xlsx)",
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
