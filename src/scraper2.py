from __future__ import annotations

import os
import yfinance as yf
from pathlib import Path
from typing import Dict, Iterable, List, Any
from models import Cell, Row, StatementConfig
# from utils import create_formats

import argparse
import requests
import pandas as pd
import xlsxwriter
import utils

from bs4 import BeautifulSoup
from numpy.ma.extras import count_masked
from pandas.core.interchange.dataframe_protocol import DataFrame

STATEMENTS: dict[str, StatementConfig] = {
    # /financials/?p=quarterly
    "income": StatementConfig(
        slug="",
        sheet_name="Income Statement"),
    "balance-sheet": StatementConfig(
        slug="/balance-sheet",
        sheet_name="Balance Sheet"),
    "cash-flow": StatementConfig(
        slug="/cash-flow-statement",
        sheet_name="Cash Flow"),
    "ratios": StatementConfig(
        slug="/ratios",
        sheet_name="Ratios"),
}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0 Safari/537.36"
)


def extract_visible_text(cell) -> str:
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

def extract_financial_table(html: str) -> tuple[list[str], list[Row]]:
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", class_="financials-table")

    if not table:
        raise ValueError("Financials table not found on the page")  # or handle gracefully

    thead = table.find("thead")
    header = []

    # bold_fmt = .add_format({"bottom": 6})
    for tr in thead.find_all("tr"):
        cells = [
            Cell(extract_visible_text(c), {"bold": True})
            for c in tr.find_all(["th", "td"])  # also catch any <td> in header
        ]
        header.append(Row(cells=cells))

    rows: List[Row] = []

    for tr in table.find("tbody").find_all("tr"):
        cells = tr.find_all(["th", "td"])
        row_cells = []
        is_bold = False

        for i, cell in enumerate(cells):
            text = extract_visible_text(cell)
            classes = cell.get("class", [])

            is_red = any("text-red" in cls for cls in classes)
            is_green = any("text-green" in cls for cls in classes)
            bold = any("bold" in cls for cls in classes)
            fmt = {"is_red": is_red, "is_green": is_green, "bold": bold}

            # print("CLASSES:", classes)
            # print("FLAGS:", is_red, is_green, bold)

            if i == 0 and bold:
                is_bold = True

            row_cells.append(Cell(text, fmt))
        rows.append(Row(row_cells))
    return header, rows


def structured_to_dataframe(header: List[Row[Cell]], rows: List[Row[Cell]]) -> pd.DataFrame:
    data = [[cell.value for cell in row.cells] for row in rows]

    header_2D = [[cell.value for cell in row.cells] for row in header[:2]]

    multi_cols = pd.MultiIndex.from_arrays(header_2D)

    df = pd.DataFrame(data, columns=multi_cols)

    # Drop empty columns
    # df = df.replace("", pd.NA).dropna(axis=1, how="all")
    # print(df)
    return df

def fetch_html(url: str) -> str:
    print(f"Fetching HTML from: {url} inside fetch_url")
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    resp.raise_for_status()
    html = resp.text
    print(f"Fetched {len(html)} characters of HTML")
    return html


def fetch_company_name(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.find("h1")
    if h1:
        text = h1.get_text(strip=True)
        name = text.split("(")[0].strip()
        if name:
            return name
    return "Unknown"


def scrape_statement_info_from_url(url: str):
    html = fetch_html(url)

    header, structured_rows = extract_financial_table(html)
    # df = structured_to_dataframe(header, structured_rows)
    df = structured_to_dataframe(header, structured_rows)

    # company_name = fetch_company_name(html)

    return df, structured_rows, header

def scrape_statement(symbol: str, key: str, period: str = "quarterly"):
    cfg =  STATEMENTS[key]
    url = f"https://stockanalysis.com/stocks/{symbol}/financials{cfg.slug}/?p={period}"

    # html = fetch_html(url)
    # header, rows = extract_financial_table(html)

    df, rows, header = scrape_statement_info_from_url(url)

    # df = pd.DataFrame([[c.value for c in r.cells] for r in rows])
    df2 = df.set_index(df.columns[0])

    return df, df2, rows, header

def scrape_statement_lite(symbol: str, key: str, period: str = "quarterly"):
    cfg =  STATEMENTS[key]
    url = f"https://stockanalysis.com/stocks/{symbol}/financials{cfg.slug}/?p={period}"

    # html = fetch_html(url)
    # header, rows = extract_financial_table(html)

    df, rows, header = scrape_statement_info_from_url(url)

    # df = pd.DataFrame([[c.value for c in r.cells] for r in rows])
    df2 = df.set_index(df.columns[0])

    return rows, header, df

def build_stockanalysis_url(
        symbol: str,
        statement_key: str,
        period: str = "quarterly"
) -> str:
    symbol = symbol.lower()
    cfg = STATEMENTS[statement_key]
    base = f"https://stockanalysis.com/stocks/{symbol}/financials{cfg.slug}/"
    return f"{base}?p={period}"

def extract_row(row):
    return [cell.value for cell in row.cells]

def scrape_symbol_to_excel(
        symbol: str,
        statements: Iterable[str] = ("income", "balance-sheet", "cash-flow"),
        period: str = "quarterly",
        output_path=None) -> Path:

    symbol = symbol.lower()

    default_path = f"output/{symbol}/{symbol}_Financials_{period}.xlsx"
    output_path = Path(output_path or default_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    dat = yf.Ticker(symbol)
    # print(f"Dat info: {dat.info['shortName']}")
    company_name = dat.info['shortName']

    with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
        for key in statements:
            rows, header, df = scrape_statement_lite(symbol, key, period)

            export_statement(
                writer,
                sheet_name=key,
                company=company_name,
                statement=key,
                period=period,
                header=header,
                rows=rows
            )

            df = pd.DataFrame([[cell.value for cell in row.cells] for row in rows])

            df.to_excel(
                writer,
                sheet_name=key,
                startrow=2 + len(header),
                startcol=0,
                index=False,
                header=False)

    return output_path

def export_statement(
        writer: ExcelWriter,
        sheet_name: str,
        company: str,
        statement: str,
        period: str,
        header: List[Row],
        rows: List[Row]
):
    wb = writer.book
    ws = wb.add_worksheet(sheet_name)
    writer.sheets[sheet_name] = ws

    formats = utils.create_formats(wb)
    get_format = utils.create_format_cache(wb)

    num_cols = len(header[0].cells)
    title_text = f"{company} - {statement} - {period}"

    ws.merge_range(0, 0, 0, num_cols - 1, title_text, formats["title"])

    start_row = 2

    # fmt = get_format({"is_red": True})
    # ws.write(3,0, "FORCED RED", fmt)

    for r, header_row in enumerate(header):
        for c, cell in enumerate(header_row.cells):

            fmt_dict = {
                "is_red": getattr(cell, "is_red", False),
                "is_green": getattr(cell, "is_green", False),
                "bold": getattr(cell, "bold", False),
            }
            # print(f"fmt_dict: {fmt_dict}")

            if any(fmt_dict.values()):
                fmt = get_format(fmt_dict)
            else:
                fmt = None
            # print("CELL:", cell.value, cell.fmt)
            ws.write(start_row  + r, c, cell.value, fmt)


    ws.freeze_panes(start_row + len(header), 1)

    data_start_row = start_row + len(header)
    data_end_row = data_start_row + len(rows) - 1
    last_col = len(header[0].cells) - 1

    border_format = wb.add_format({"bottom": 6})
    ws.conditional_format(
        start_row + len(header) - 1,
        0,
        start_row + len(header) - 1,
        last_col,
        {"type": "no_errors", "format": border_format}
    )
    ws.conditional_format(
        data_start_row,
        0,
        data_end_row,
        last_col,
        {
            "type": "formula",
            "criteria": "=MOD(ROW(),2)=1",
            "format": wb.add_format({"bg_color": "#EBF3FB"})
        }
    )

    auto_size_columns(ws, header, rows)

def auto_size_columns(worksheet: Worksheet, header: List[Row], rows: List[Row]):
    num_cols = len(header[0].cells)

    for col in range(num_cols):
        max_len = 0

        for header_row in header:
            val = str(header_row.cells[col].value)
            max_len = max(len(val), max_len)

        for row in rows:
            val = str(row.cells[col].value)
            max_len = max(len(val), max_len)

        worksheet.set_column(col, col, max_len + 2)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scrape StockAnalysis financials into an Excel workbook."
    )

    parser.add_argument(
        "symbol",
        help="Stock ticker symbol, e.g. MA, AAPL, MSFT",
    )

    parser.add_argument(
        "-p",
        "--period",
        # choices=["annual", "quarterly", "ttm"],
        default="quarterly",
        help="Financial period type on StockAnalysis (default: quarterly)"
    )

    parser.add_argument(
        "-s",
        "--statements",
        nargs="+",
        choices=["income", "balance-sheet", "cash-flow", "ratios"],
        # default=["income", "balance-sheet", "cash-flow", "ratios"],
        default=["income", "ratios"],
        help="Which statements to scrape (default: income, balance-sheet)"
    )

    parser.add_argument(
        "-o",
        "--output-path",
        # default="output",
        help="Output Excel filename (default: <SYMBOL>_financials_<period>.xlsx)"
    )

    args = parser.parse_args()

    scrape_symbol_to_excel(
        symbol=args.symbol,
        statements=args.statements,
        period=args.period,
        output_path=args.output_path
    )

    print("STATEMENTS keys:", list(STATEMENTS.keys()))

if __name__ == "__main__":
    main()