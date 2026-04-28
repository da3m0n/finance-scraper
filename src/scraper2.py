from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Any

import requests
import pandas as pd
import xlsxwriter
from bs4 import BeautifulSoup
from numpy.ma.extras import count_masked
from pandas.core.interchange.dataframe_protocol import DataFrame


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

def extract_financial_table(html: str) -> tuple[list[str], list[Row]]:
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

def extract_financial_table2(html: str) -> tuple[list[Any], list[Row]]:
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
    return extract_financial_table(html)

    # return header, structured_rows


def structured_to_dataframe3(header: List[Row[Cell]], rows: List[Row]) -> pd.DataFrame:
    data = [[cell.value for cell in row.cells] for row in rows]

    first_row = header[0]
    print(first_row)

    header_row = [cell.value for cell in first_row.cells]
    print(header_row)

    df = pd.DataFrame(data, columns=header_row)
    # df = pd.DataFrame(data)


    # Drop empty columns
    df = df.replace("", pd.NA).dropna(axis=1, how="all")

    return df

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


def scrape_statement_info_from_url(url: str):
    html = fetch_html(url)

    header, structured_rows = extract_financial_table(html)
    # df = structured_to_dataframe(header, structured_rows)
    df = structured_to_dataframe(header, structured_rows)

    company_name = fetch_company_name(html)
    # print(df)
    return df, structured_rows, company_name, header

def scrape_statement(symbol: str, key: str, period: str = "quarterly"):
    cfg =  STATEMENTS[key]
    url = f"https://stockanalysis.com/stocks/{symbol}/financials{cfg.slug}/?p={period}"

    html = fetch_html(url)
    # header, rows = extract_financial_table(html)

    df, rows, company_name, header = scrape_statement_info_from_url(url)

    # df = pd.DataFrame([[c.value for c in r.cells] for r in rows])
    df2 = df.set_index(df.columns[0])

    return df, df2, rows, company_name, header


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



def scrape_symbol_to_excel2(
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

            df_raw, structured_rows, company_name, header = scrape_statement_info_from_url(url)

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


def write_sheet(wb, statement_type, df, rows, company_name, symbol, header):
    ws = wb.add_worksheet(statement_type)

    title_text = f"{company_name} ({symbol} - {statement_type}"
    title_fmt = wb.add_format({"bold": True, "font_size": 15, "align": "left", "valign": "vcenter"})

    ws.merge_range(0, 0, 0, len(df.columns), company_name, title_fmt)
    # ws.set_row(0, 22)
    # ws.freeze_panes(2, 1)

    with pd.ExcelWriter('financial_report.xlsx', engine='openpyxl') as writer:
        df.to_excel(
            writer,
            sheet_name='Income Statement',
            index=False,
            merge_cells=True,
            freeze_panes=(2, 1)  # Freezes first 2 rows (headers) and column A
        )
    # for x in enumerate(df):
    #     print(x)
    #
    # for r, label in enumerate(df.index + 1):
    #     ws.write(r + 1, 0, label)

def to_excel_multiheader(df: DataFrame, filepath: Path, sheetname: str):
    """
    Write DataFrame with MultiIndex columns to Excel without showing the row index.
    """
    with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
        # Write with index=True (required for MultiIndex columns)
        df.to_excel(
            writer,
            sheet_name=sheetname,
            index=True,
            merge_cells=True,
            freeze_panes=(3, 2)
        )

        # Remove the index column after writing
        ws = writer.sheets[sheetname]
        # ws.delete_cols(1)

        # Optional: Auto-adjust column widths
        for column in ws.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            ws.column_dimensions[column_letter].width = adjusted_width

    pass


def save_to_excel_clean(df: pd.DataFrame, filepath: Path, sheet_name: str):
    """
    Save DataFrame with 2-row MultiIndex header to Excel cleanly using xlsxwriter.
    - Preserves nice merged multi-level header
    - Hides the index column
    - Auto-adjusts column widths safely
    """
    sheet_name = "test.xlsx"
    # df.to_excel(sheet_name)
    with pd.ExcelWriter(filepath, engine='xlsxwriter') as writer:
        df.to_excel(sheet_name, filepath.name)
        # Write with index=True (required for MultiIndex columns)
        # df.to_excel(
            # writer,
            # sheet_name=sheet_name
        #     index=True,
        #     merge_cells=True,
        #     freeze_panes=(2, 2)  # 2 header rows + index column + first data column
        # )

        # worksheet = writer.sheets[sheet_name]
        # workbook = writer.book

        # Hide the index column (column A with 0,1,2...)
        # worksheet.set_column(0, 0, None, None, {'hidden': True})

        # --- Formatting ---
    #     header_format = workbook.add_format({
    #         'bold': True,
    #         'bg_color': '#D9E1F2',
    #         'border': 1,
    #         'align': 'center',
    #         'valign': 'vcenter'
    #     })
    #
    #     # Apply header formatting (skip hidden index column)
    #     for col_idx in range(len(df.columns)):
    #         # Top level (Fiscal Quarter, etc.)
    #         top_value = df.columns.get_level_values(0)[col_idx]
    #         worksheet.write(0, col_idx + 1, top_value, header_format)
    #
    #         # Second level (Period Ending / dates)
    #         bottom_value = df.columns.get_level_values(1)[col_idx]
    #         worksheet.write(1, col_idx + 1, bottom_value, header_format)
    #
    #     # --- Safe Auto-adjust Column Widths ---
    #     for i, col_name in enumerate(df.columns, start=1):  # start=1 because index is hidden
    #         # Get max length in this column safely
    #         col_data = df.iloc[:, i - 1]
    #         data_max = col_data.astype(str).map(len).max()
    #         if pd.isna(data_max):  # in case column is empty
    #             data_max = 0
    #
    #         header_max = max(len(str(top_value)), len(str(bottom_value)))
    #
    #         max_len = max(data_max, header_max) + 3
    #         worksheet.set_column(i, i, min(max_len, 60))
    #
    # print(f"✅ Successfully saved to: {filepath}")
    # print(f"   Sheet: {sheet_name} | Multi-level header preserved")


def scrape_symbol_to_excel(
        symbol: str,
        statements: Iterable[str] = ("income", "balance-sheet", "cash-flow"),
        period: str = "quarterly",
        output_path=None) -> Path:

    symbol = symbol.lower()
    # output_path = Path(output_path or f"{symbol}.xlsx")
    default_path = f"output/{symbol}/{symbol}_Financials_{period}.xlsx"
    output_path = Path(output_path or default_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)


    df, df2, rows, company_name, header = scrape_statement(symbol, "income", period)


    with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
        wb = writer.book
        for key in statements:
            # df_raw, structured_rows, company_name, header = scrape_statement_from_url(url)
            df, df2, rows, company_name, header = scrape_statement(symbol, key, period)
            # print(df)
            # df.to_excel("multiindex_output2.xlsx")
            write_sheet(wb, STATEMENTS[key].sheet_name, df, rows, company_name, symbol, header)
            # to_excel_multiheader(df, output_path, STATEMENTS[key].sheet_name)
            # save_to_excel_clean(df, output_path, sheet_name=key)
            # export_to_excel("bob.xlsx", "Income", header, rows, output_path)
            # export_to_excel5(output_path, STATEMENTS[key].sheet_name, header, rows, output_path)
    return output_path

def extract_row(row):
    return [cell.value for cell in row.cells]


import os
import pandas as pd

def extract_row(row):
    """Convert Row(cells=[Cell,...]) → list of values"""
    return [cell.value for cell in row.cells]

def export_to_excelXXX(spreadsheet_name, table_name, header, rows, output_path):
    header_data = [extract_row(r) for r in header]
    row_data = [extract_row(r) for r in rows]

    max_len = max(
        max(len(r) for r in header_data),
        max(len(r) for r in row_data)
    )

    header_data = [r + [""] * (max_len - len(r)) for r in header_data]
    row_data = [r + [""] * (max_len - len(r)) for r in row_data]

    full_data = header_data + row_data
    df = pd.DataFrame(full_data)

    df.set_index(df.columns[0], inplace=True)

    output_path = Path(output_path)
    if output_path.suffix == ".xlsx":
        output_dir = output_path.parent
        file_name = output_path.name
    else:
        output_dir = output_path
        file_name = spreadsheet_name if spreadsheet_name.endswith(".xlsx") else spreadsheet_name + ".xlsx"

    output_dir.mkdir(parents=True, exist_ok=True)
    file_path = output_dir / file_name

    # with pd.ExcelWriter(file_path, engine="xlsxwriter") as writer:
    #     df.to_excel(writer, sheet_name=table_name, index=False, header=False)

    print(f"Saved to: {file_path}")

    df.to_excel("multiindex_output3.xlsx", index=False)
    # pass

def export_to_excel(spreadsheet_name, table_name, header, rows, output_path):
    # --- Step 1: Convert header ---
    header_data = [extract_row(r) for r in header]

    # Ensure equal length (VERY important)
    max_len = max(len(r) for r in header_data)
    header_data = [r + [""] * (max_len - len(r)) for r in header_data]

    # --- Step 2: Convert rows ---
    row_data = [extract_row(r) for r in rows]
    row_data = [r + [""] * (max_len - len(r)) for r in row_data]

    # --- Step 3: Build MultiIndex columns ---
    columns = list(zip(*header_data))
    multi_columns = pd.MultiIndex.from_tuples(columns)

    # --- Step 4: Create DataFrame ---
    df = pd.DataFrame(row_data, columns=multi_columns)
    #
    # --- Step 5: Set first column as index ---
    df.set_index(df.columns[0], inplace=True)

    df.to_excel("multiindex_output3.xlsx")
    pass

    # df.index.name = None
    # with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
    #     df.to_excel()

    # --- Step 6: Optional cleaning ---
    df = df.replace("—", None)
    print (type(df))

    # df = df.applymap(lambda x: x.strip() if isinstance(x, str) else x)
    # df = df.apply(lambda col: col.map(lambda x: x.strip() if isinstance(x, str) else x))

    # --- Step 7: Write to Excel ---
    # If output_path includes a file, split it
    print("Output path:", output_path)

    from pathlib import Path

    output_path = Path(output_path)

    if output_path.suffix == ".xlsx":
        output_dir = output_path.parent
        file_name = output_path.name
    else:
        output_dir = output_path
        file_name = spreadsheet_name if spreadsheet_name.endswith(".xlsx") else spreadsheet_name + ".xlsx"

    # Create directory
    output_dir.mkdir(parents=True, exist_ok=True)

    file_path = output_dir / file_name
    with pd.ExcelWriter(file_path, engine="xlsxwriter") as writer:
        df.to_excel(writer, sheet_name=table_name)

    print(f"Saved to: {file_path}")

import os
import pandas as pd
from pathlib import Path

def extract_row(row):
    return [cell.value for cell in row.cells]

def export_to_excel5(spreadsheet_name, table_name, header, rows, output_path):
    header_data = [extract_row(r) for r in header]
    row_data = [extract_row(r) for r in rows]

    max_len = max(
        max(len(r) for r in header_data),
        max(len(r) for r in row_data)
    )

    header_data = [r + [""] * (max_len - len(r)) for r in header_data]
    row_data = [r + [""] * (max_len - len(r)) for r in row_data]

    full_data = header_data + row_data

    df = pd.DataFrame(full_data)

    output_path = Path(output_path)

    if output_path.suffix == ".xlsx":
        output_dir = output_path.parent
        file_name = output_path.name
    else:
        output_dir = output_path
        file_name = spreadsheet_name if spreadsheet_name.endswith(".xlsx") else spreadsheet_name + ".xlsx"

    output_dir.mkdir(parents=True, exist_ok=True)
    file_path = output_dir / file_name

    import shutil, tempfile

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
        tmp_path = tmp.name
    print(f"Start writing: {file_path}")
    with pd.ExcelWriter(tmp_path, engine="xlsxwriter") as writer:
        df.to_excel(writer, index=False, header=False)
    print(f"Done writing: {file_path}")
    shutil.move(tmp_path, file_path)
    #
    # print(pd.__version__)
    # print(xlsxwriter.__version__)

    # with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
    #     df.to_excel(writer,index=False, header=False)
    #     print(type(file_path))
    #     print(file_path)
    #     df.to_excel(file_name, index=False, header=False)



    # print(f"Saved to: {file_path}")