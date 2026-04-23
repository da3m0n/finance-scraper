from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Any

import requests
import pandas as pd
from bs4 import BeautifulSoup


@dataclass
class Cell:
    value: str
    is_red: bool = False
    is_green: bool = False
    is_bold: bool = False


@dataclass
class Row:
    cells: List[Cell]


@dataclass
class StatementConfig:
    slug: str
    sheet_name: str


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
    # 1. Try to find the desktop-specific span first
    desktop_span = cell.find("span", class_="hidden sm:inline")
    if desktop_span:
        return desktop_span.get_text(strip=True)

    # 2. Check for the "Fiscal Quarter" structure where text is often inside a div
    # or just a direct child of the cell
    inner_div = cell.find("div")
    if inner_div:
        return inner_div.get_text(strip=True)

    # 3. Fallback: Get text but ignore the mobile-only spans
    # We create a copy to avoid destroying the original soup tree during extraction
    import copy
    cell_copy = copy.copy(cell)
    for mobile_span in cell_copy.find_all("span", class_="inline"):
        if "sm:hidden" in mobile_span.get("class", []) or "sm:inline" not in mobile_span.get("class", []):
            mobile_span.decompose()

    return cell_copy.get_text(strip=True)

def test(html: str) -> tuple[list[str], list[Row]]:
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", class_="financials-table")

    if not table:
        raise ValueError("Financials table not found on the page")  # or handle gracefully

    thead = table.find("thead")
    header = []

    for tr in thead.find_all("tr"):
        cells = [
            Cell(extract_visible_text(c), is_bold=True)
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

            is_red = "text-red" in str(classes)
            is_green = "text-green" in str(classes)
            bold = "bolded" in str(classes)

            if i == 0 and bold:
                is_bold = True

            row_cells.append(Cell(text, is_red, is_green, is_bold))
        rows.append(Row(row_cells))
    return header, rows

def extract_financial_table(html: str) -> tuple[list[Any], list[Row]]:
    soup = BeautifulSoup(html, "lxml")

    tables = soup.find_all("table", class_="financials-table")

    if not tables:
        raise ValueError("No financial tables found.")

    table = tables[0]  # take first one
    thead = table.find("thead")
    tbody = table.find("tbody")

    if not thead or not tbody:
        raise ValueError("Missing thead or tbody.")

    # --- HEADERS ---
    thead_rows = thead.find_all("tr")

    header_cells = thead_rows[-1].find_all(["th", "td"])
    header = [extract_visible_text(c) for c in header_cells]

    structured_rows: List[Row] = []
    res = []

    # test_res = test(html)
    return test(html)

    # return header, structured_rows


def structured_to_dataframe(header: List[Row[Cell]], rows: List[Row]) -> pd.DataFrame:
    data = [[cell.value for cell in row.cells] for row in rows]
    # df = pd.DataFrame(data, columns=header)
    df = pd.DataFrame(data)


    # Drop empty columns
    df = df.replace("", pd.NA).dropna(axis=1, how="all")

    return df


def fetch_html(url: str) -> str:
    """Fetch a page and return HTML text, raising for HTTP errors."""
    print(f"Fetching HTML from: {url}")
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    resp.raise_for_status()
    html = resp.text
    print(f"Fetched {len(html)} characters of HTML")
    return html


def fetch_company_name(html: str) -> str:
    """Extract the company name from a StockAnalysis page."""
    soup = BeautifulSoup(html, "lxml")
    # StockAnalysis renders the company name in an <h1> tag
    h1 = soup.find("h1")
    if h1:
        # The h1 text is usually "Microsoft (MSFT) Stock Price & Overview" — grab just the company name
        text = h1.get_text(strip=True)
        # Strip everything from the first '(' onward
        name = text.split("(")[0].strip()
        if name:
            return name
    return "Unknown"


def scrape_statement_from_url(url: str):
    html = fetch_html(url)

    header, structured_rows = extract_financial_table(html)
    df = structured_to_dataframe(header[0], structured_rows)

    company_name = fetch_company_name(html)

    return df, structured_rows, company_name, header


def build_stockanalysis_url(
        symbol: str,
        statement_key: str,
        period: str = "quarterly"
) -> str:
    """
     Build a StockAnalysis financials URL for a given ticker + statement.

     Examples:
         income (quarterly):
             https://stockanalysis.com/stocks/ma/financials/?p=quarterly
         balance sheet (quarterly):
             https://stockanalysis.com/stocks/ma/financials/balance-sheet/?p=quarterly
     """
    symbol = symbol.lower()
    cfg = STATEMENTS[statement_key]
    base = f"https://stockanalysis.com/stocks/{symbol}/financials{cfg.slug}/"
    return f"{base}?p={period}"



def scrape_symbol_to_excel(
        symbol: str,
        statements: Iterable[str] = ("income", "balance-sheet", "cash-flow"),
        period: str = "quarterly",
        output_path: str | Path | None = None,
) -> Path:
    symbol = symbol.upper()

    default_path = f"output/{symbol}/{symbol}_Financials_{period}.xlsx"
    output_path = Path(output_path or default_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    statements = list(statements)
    invalid = [k for k in statements if k not in STATEMENTS]
    if invalid:
        raise ValueError(f"Unknown statement keys: {invalid}. Valid keys: {list(STATEMENTS.keys())}")

    ROW_COLOUR_ODD = "#FFFFFF"  # 'red' #
    ROW_COLOUR_EVEN = "#F0F4FA"

    with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
        workbook = writer.book

        for key in statements:
            cfg = STATEMENTS[key]
            url = build_stockanalysis_url(symbol, key, period=period)
            print(f"Scraping {key} from: {url}")

            df_raw, structured_rows, company_name, header = scrape_statement_from_url(url)

            # if key == "income":
            #     df_clean = clean_income_df(df_raw)
            # else:
            #     df_clean = clean_generic_df(df_raw)

            worksheet = workbook.add_worksheet(cfg.sheet_name)
            writer.sheets[cfg.sheet_name] = worksheet

            # Title
            period_label = period.capitalize()
            title_text = f"{company_name} ({symbol}) - {period_label} {cfg.sheet_name}"
            title_fmt = workbook.add_format({"bold": True, "font_size": 13, "align": "left", "valign": "vcenter"})
            worksheet.merge_range(0, 0, 0, len(df_raw.columns), title_text, title_fmt)
            worksheet.write(0, 0, title_text, title_fmt)
            worksheet.set_row(0, 22)

            # worksheet.freeze_panes(2, 1)
    return output_path
