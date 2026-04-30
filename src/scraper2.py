from __future__ import annotations

import os
import yfinance as yf
from pathlib import Path
from typing import Dict, Iterable, List, Any
from models import Cell, Row, StatementConfig


import requests
import pandas as pd
import xlsxwriter
from bs4 import BeautifulSoup
from numpy.ma.extras import count_masked
from pandas.core.interchange.dataframe_protocol import DataFrame

from export_to_excel5 import export_to_excel5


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

    print("in scrape_statement")
    df, rows, header = scrape_statement_info_from_url(url)

    # df = pd.DataFrame([[c.value for c in r.cells] for r in rows])
    df2 = df.set_index(df.columns[0])

    return df, df2, rows, header

def scrape_statement_lite(symbol: str, key: str, period: str = "quarterly"):
    cfg =  STATEMENTS[key]
    url = f"https://stockanalysis.com/stocks/{symbol}/financials{cfg.slug}/?p={period}"

    # html = fetch_html(url)
    # header, rows = extract_financial_table(html)

    print("in scrape_statement_lite")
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


def scrape_symbol_to_excel2(
        symbol: str,
        statements: Iterable[str] = ("income", "balance-sheet", "cash-flow"),
        period: str = "quarterly",
        output_path=None) -> Path:

    symbol = symbol.lower()

    default_path = f"output/{symbol}/{symbol}_Financials_{period}.xlsx"
    output_path = Path(output_path or default_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # df, df2, rows, company_name, header = scrape_statement(symbol, "income", period)
    # company_name = fetch_company_name()

    dat = yf.Ticker(symbol)
    print(f"Dat info: {dat.info['shortName']}")
    company_name = dat.info['shortName']

    # from edgar import Company
    # company = Company("MSFT")
    # financials = company.get_financials()
    # income_statement = financials.income_statement()


    with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
        wb = writer.book
        for key in statements:
            print(f"getting {key}")

            cfg = STATEMENTS[key]
            url = build_stockanalysis_url(symbol, key, period=period)
            # print(f"Scraping {key} from: {url} inside scrape_symbol_to_excel")
            # df_raw, structured_rows, company_name, header = scrape_statement_info_from_url(url)
            # df, df2, rows, company_name, header = scrape_statement(symbol, key, period)

            rows, header, df = scrape_statement_lite(symbol, key, period)
            worksheet = wb.add_worksheet(cfg.sheet_name)
            writer.sheets[cfg.sheet_name] = worksheet

            # Title
            period_label = period.capitalize()
            title_text = f"{company_name} ({symbol}) - {period_label} {cfg.sheet_name}"
            title_fmt = wb.add_format({"bold": True, "font_size": 13, "align": "left", "valign": "vcenter"})
            worksheet.merge_range(0, 0, 0, len(df.columns), title_text, title_fmt)
            worksheet.write(0, 0, title_text, title_fmt)
            worksheet.set_row(0, 22)
            worksheet.freeze_panes(2, 1)

            # export_to_excel5 gives me the output I want
            temp = export_to_excel5(output_path, STATEMENTS[key].sheet_name, header, rows)
            temp.to_excel(writer, index=False, header=False)

            for row in enumerate(df.columns):
                print(f"row: {row}")

            # df_raw, structured_rows, company_name, header = scrape_statement_from_url(url)

            # print(df)
            # df.to_excel("multiindex_output2.xlsx")
            # write_sheet(wb, STATEMENTS[key].sheet_name, df, rows, company_name, symbol, header)
            # to_excel_multiheader(df, output_path, STATEMENTS[key].sheet_name)
            # save_to_excel_clean(df, output_path, sheet_name=key)
            # export_to_excel("bob.xlsx", "Income", header, rows, output_path)

    return output_path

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
    print(f"Dat info: {dat.info['shortName']}")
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

    title_fmt = wb.add_format({
        "bold": True,
        "font_size": 18,
        "align": "left",
    })

    header_fmt = wb.add_format({
        "bold": True,
        "align": "center",
        "valign": "vcenter",
        "border": 1,
        "bg_color": "#D9E1F2",

    })

    num_cols = len(header[0].cells)
    title_text = f"{company} - {statement} - {period}"

    ws.merge_range(0, 0, 0, num_cols - 1, title_text, title_fmt)

    start_row = 2

    for r, header_row in enumerate(header):
        for c, cell in enumerate(header_row.cells):
            ws.write(start_row  + r, c, cell.value, header_fmt)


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