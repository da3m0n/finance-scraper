from __future__ import annotations

import os
import yfinance as yf
import argparse
import requests
import pandas as pd
import xlsxwriter
from bs4 import BeautifulSoup
from pathlib import Path
from typing import Iterable, List, Dict, Any, Tuple
from dataclasses import dataclass, field


# --- Data Structures ---

@dataclass
class Cell:
    value: str
    fmt: dict = field(default_factory=dict)


@dataclass
class Row:
    cells: List[Cell]


@dataclass
class StatementConfig:
    slug: str
    sheet_name: str


STATEMENTS: Dict[str, StatementConfig] = {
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


# --- Scraping Logic ---

def extract_visible_text(cell) -> str:
    """Extracts text while handling the mobile/desktop span switches on the site."""
    desktop_span = cell.find("span", class_="hidden sm:inline")
    if desktop_span:
        return desktop_span.get_text(strip=True)

    inner_div = cell.find("div")
    if inner_div:
        return inner_div.get_text(strip=True)

    import copy
    cell_copy = copy.copy(cell)
    for mobile_span in cell_copy.find_all("span", class_="inline"):
        if "sm:hidden" in mobile_span.get("class", []) or "sm:inline" not in mobile_span.get("class", []):
            mobile_span.decompose()

    return cell_copy.get_text(strip=True)


def extract_financial_table(html: str) -> Tuple[List[Row], List[Row]]:
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", class_="financials-table")

    if not table:
        raise ValueError("Financials table not found on the page")

    # 1. Process Header
    thead = table.find("thead")
    header_rows = []
    for tr in thead.find_all("tr"):
        cells = [
            Cell(extract_visible_text(c), {"bold": True})
            for c in tr.find_all(["th", "td"])
        ]
        header_rows.append(Row(cells=cells))

    # 2. Process Body Rows
    data_rows: List[Row] = []
    for tr in table.find("tbody").find_all("tr"):
        cells = tr.find_all(["th", "td"])
        row_cells = []
        for cell in cells:
            text = extract_visible_text(cell)
            classes = cell.get("class", [])

            # Identify formatting flags based on CSS classes
            fmt = {
                "is_red": any("text-red" in cls for cls in classes),
                "is_green": any("text-green" in cls for cls in classes),
                "bold": any("bold" in cls for cls in classes)
            }
            row_cells.append(Cell(text, fmt))
        data_rows.append(Row(row_cells))

    return header_rows, data_rows


# --- Excel Export & Formatting ---

def create_format_cache(workbook):
    """Caches XlsxWriter format objects to stay under the internal limit."""
    cache = {}

    def get_format(fmt_dict):
        if not fmt_dict or not any(fmt_dict.values()):
            return None

        # Create a unique key for the specific combination of styles
        key = tuple(sorted(fmt_dict.items()))
        if key in cache:
            return cache[key]

        props = {}
        if fmt_dict.get("bold"):
            props["bold"] = True
        if fmt_dict.get("is_red"):
            props["font_color"] = "#FF0000"
        if fmt_dict.get("is_green"):
            props["font_color"] = "#008000"

        fmt = workbook.add_format(props)
        cache[key] = fmt
        return fmt

    return get_format


def export_statement(writer, sheet_name, company, statement, period, header, rows):
    wb = writer.book
    ws = wb.add_worksheet(sheet_name)
    writer.sheets[sheet_name] = ws

    get_format = create_format_cache(wb)

    # Write Title
    title_fmt = wb.add_format({"bold": True, "font_size": 16})
    num_cols = len(header[0].cells)
    ws.merge_range(0, 0, 0, num_cols - 1, f"{company} - {statement} ({period})", title_fmt)

    # Write Headers (starting row 2)
    current_row = 2
    for h_row in header:
        for c, cell in enumerate(h_row.cells):
            ws.write(current_row, c, cell.value, get_format(cell.fmt))
        current_row += 1

    # Write Data Rows (preserves the formatting from 'all_scraper.py' and 'row_data.png')
    for d_row in rows:
        for c, cell in enumerate(d_row.cells):
            ws.write(current_row, c, cell.value, get_format(cell.fmt))
        current_row += 1

    # Freeze the first column and the header rows
    ws.freeze_panes(2 + len(header), 1)

    # Auto-size columns based on content
    auto_size_columns(ws, header, rows)


def auto_size_columns(ws, header, rows):
    num_cols = len(header[0].cells)
    for col in range(num_cols):
        max_len = 0
        # Check header lengths
        for h_row in header:
            max_len = max(len(str(h_row.cells[col].value)), max_len)
        # Check data row lengths
        for d_row in rows:
            max_len = max(len(str(d_row.cells[col].value)), max_len)
        ws.set_column(col, col, max_len + 2)


# --- Execution Flow ---

def scrape_symbol_to_excel(symbol, statements, period="quarterly", output_path=None):
    symbol = symbol.lower()
    default_path = f"output/{symbol}/{symbol}_Financials_{period}.xlsx"
    output_path = Path(output_path or default_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Get Company Name via yfinance
    ticker = yf.Ticker(symbol)
    company_name = ticker.info.get('shortName', symbol.upper())

    with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
        for key in statements:
            cfg = STATEMENTS[key]
            url = f"https://stockanalysis.com/stocks/{symbol}/financials{cfg.slug}/?p={period}"

            print(f"Scraping {key} for {symbol}...")
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
            resp.raise_for_status()

            header, rows = extract_financial_table(resp.text)

            export_statement(
                writer,
                sheet_name=cfg.sheet_name,
                company=company_name,
                statement=key,
                period=period,
                header=header,
                rows=rows
            )

    print(f"Success! Saved to: {output_path}")
    return output_path


def main():
    parser = argparse.ArgumentParser(description="Scrape StockAnalysis financials to Excel.")
    parser.add_argument("symbol", help="Stock ticker (e.g. MSFT)")
    parser.add_argument("-p", "--period", default="quarterly", help="annual or quarterly")
    parser.add_argument("-s", "--statements", nargs="+",
                        choices=["income", "balance-sheet", "cash-flow", "ratios"],
                        default=["income", "ratios"])

    args = parser.parse_args()
    scrape_symbol_to_excel(args.symbol, args.statements, args.period)


if __name__ == "__main__":
    main()