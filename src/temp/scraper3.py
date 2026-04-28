from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable

import requests
import pandas as pd
from bs4 import BeautifulSoup
from urllib3.util import url

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0 Safari/537.36"
)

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


from typing import List
from bs4 import BeautifulSoup
import pandas as pd


def extract_financial_table(html: str) -> pd.DataFrame:
    """
    Given HTML from a StockAnalysis financials page, extract the main
    <table class="financials-table ..."> into a pandas DataFrame,
    using only BeautifulSoup (no pandas.read_html).
    """
    lower_html = html.lower()
    if "access denied" in lower_html or "just a moment" in lower_html:
        raise RuntimeError(
            "The response HTML looks like a bot-protection or access-denied page, "
            "not the actual financials table."
        )

    soup = BeautifulSoup(html, "lxml")

    # Find the financials table
    table = soup.find("table", class_="financials-table")
    if table is None:
        raise ValueError(
            "No <table class='financials-table'> found in HTML; "
            "the site structure may have changed."
        )

    # Extract rows: first row is header, rest are data
    rows: List[List[str]] = []
    for tr in table.find_all("tr"):
        cells = tr.find_all(["th", "td"])
        if not cells:
            continue
        row = [cell.get_text(strip=True) for cell in cells]
        rows.append(row)

    if not rows:
        raise ValueError("Found financials table, but it contained no rows.")

    header = rows[0]
    data_rows = rows[1:]

    # Make DataFrame
    df = pd.DataFrame(data_rows, columns=header)

    # --- Basic cleaning ---

    # Drop columns that are entirely NaN or empty strings
    df = df.replace("", pd.NA).dropna(axis=1, how="all")

    # Drop any columns literally named 'Upgrade'
    if "Upgrade" in df.columns:
        df = df.drop(columns=["Upgrade"])

    # Drop rows whose first column is 'Upgrade' (if present)
    first_col = df.columns[0]
    df = df[df[first_col] != "Upgrade"]

    if df.empty:
        raise ValueError("Table was parsed but resulting DataFrame is empty.")

    return df

from pathlib import Path
import pandas as pd

def scrape_statement_from_url(url: str) -> tuple[pd.DataFrame, str]:
    """High-level helper that goes URL -> (DataFrame, company_name)."""
    html = fetch_html(url)
    df = extract_financial_table(html)
    company_name = fetch_company_name(html)
    print(f"Scraped DataFrame with shape: {df.shape}")
    return df, company_name


# def scrape_statement_from_url(url: str) -> pd.DataFrame:
#     """High-level helper that goes URL -> DataFrame"""
#     html = fetch_html(url)
#     return extract_financial_table(html)

from pathlib import Path
from typing import Iterable
import pandas as pd

# ... STATEMENTS and other functions above ...
def clean_income_df(df_raw: pd.DataFrame) -> pd.DataFrame:
    """
    Clean the income statement DataFrame:
    - First column → index (line item names)
    - Convert most rows to numeric
    - Preserve 'Period Ending' and growth/change/margin rows as text (with % signs).
    """
    # Make the first column the index (line item names)
    first_col = df_raw.columns[0]
    df = df_raw.set_index(first_col)

    # Allow mixed types (numbers + strings) in columns
    df = df.astype(object)

    # Build masks for which rows we want to treat specially
    idx = df.index.to_series()

    # Rows that represent growth / change / margin (keep % strings)
    percent_mask = idx.str.contains(
        "growth|change|margin",
        case=False,
        na=False,
    )

    # Row that holds the date strings (keep as text)
    date_mask = idx.eq("Period Ending")

    # Everything else can be treated as numeric
    numeric_mask = ~(percent_mask | date_mask)

    for col in df.columns:
        s = df[col].astype(str)

        # ---- Numeric rows: convert to numbers ----
        s_num = (
            s[numeric_mask]
            .str.replace(",", "", regex=False)
            .str.replace("%", "", regex=False)
            .replace({"—": None, "-": None})
        )
        numeric_values = pd.to_numeric(s_num, errors="coerce")

        s_pct = (
            s[percent_mask]
            .str.replace(",", "", regex=False)
            .str.replace("%", "", regex=False)
            .replace({"-": None, "-": None})
        )

        pct_values = pd.to_numeric(s_pct, errors="coerce") / 100

        new_col = pd.Series(index=df.index, dtype=object)
        new_col[numeric_mask] = numeric_values
        new_col[percent_mask] = pct_values
        new_col[date_mask] = s[date_mask]
        # special_mask = percent_mask | date_mask
        # new_col[special_mask] = s_all[special_mask]

        df[col] = new_col

    return df

def clean_generic_df(df_raw: pd.DataFrame) -> pd.DataFrame:
    """
    Generic cleaner for balance sheet, cash flow, ratios:
    - First column → index
    - Try to convert everything to numeric (non-numeric becomes NaN).
    """
    first_col = df_raw.columns[0]
    df = df_raw.set_index(first_col)

    df = df.astype(object)

    for col in df.columns:
        s = df[col].astype(str)
        s = (
            s.str.replace(",", "", regex=False)
             .str.replace("%", "", regex=False)
             .replace({"—": None, "-": None})
        )
        df[col] = pd.to_numeric(s, errors="coerce")

    return df

def scrape_symbol_to_excel(
    symbol: str,
    statements: Iterable[str] = ("income", "balance-sheet", "cash-flow"),
    period: str = "quarterly",
    output_path: str | Path | None = None,
) -> Path:
    """
    Scrape multiple financial statements for a ticker and write them
    into a single Excel file (one sheet per statement).

    Returns the Path to the saved Excel file.
    """
    symbol = symbol.upper()

    # if output_path is None:
    #     output_path = Path(f"../output/{symbol}/{symbol}_Financials_{period}.xlsx")
    # else:
    #     output_path = Path(output_path)
    #
    # output_path.parent.mkdir(parents=True, exist_ok=True)

    # Set the path
    default_path = f"output/{symbol}/{symbol}_Financials_{period}.xlsx"
    output_path = Path(output_path or default_path)

    # Ensure the directory exists
    output_path.parent.mkdir(parents=True, exist_ok=True)


    # --- 1) Validate statement keys *before* touching ExcelWriter ---
    statements = list(statements)

    invalid = [k for k in statements if k not in STATEMENTS]
    if invalid:
        raise ValueError(
            f"Unknown statement keys: {invalid}. "
            f"Valid keys are: {list(STATEMENTS.keys())}"
        )

    # sheets_written = 0
    # errors: dict[str, str] = {}

    # Alternating row background colours
    ROW_COLOUR_ODD  = "#FFFFFF"  # white
    ROW_COLOUR_EVEN = "#F0F4FA"  # light blue-grey

    with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
        workbook = writer.book

        green_text = workbook.add_format({"font_color": "green"})
        red_text   = workbook.add_format({"font_color": "red"})

        # Percent formats — odd/even variants for alternating rows
        percent_fmt_odd  = workbook.add_format({"num_format": "0.00%", "align": "right", "bg_color": ROW_COLOUR_ODD})
        percent_fmt_even = workbook.add_format({"num_format": "0.00%", "align": "right", "bg_color": ROW_COLOUR_EVEN})

        # Number formats — odd/even variants
        number_fmt_odd  = workbook.add_format({"num_format": "#,##0.00", "align": "right", "bg_color": ROW_COLOUR_ODD})
        number_fmt_even = workbook.add_format({"num_format": "#,##0.00", "align": "right", "bg_color": ROW_COLOUR_EVEN})

        # Label (first column) formats — odd/even variants
        label_fmt_odd  = workbook.add_format({"align": "left", "bg_color": ROW_COLOUR_ODD})
        label_fmt_even = workbook.add_format({"align": "left", "bg_color": ROW_COLOUR_EVEN})

        # Date row (row 2 / index 0 of data): bold, slightly larger, tinted background
        DATE_ROW_COLOUR = "#C9D9F0"  # slightly darker blue
        date_row_fmt = workbook.add_format({
            "bold": True,
            "font_size": 11,
            "align": "center",
            "bg_color": DATE_ROW_COLOUR,
        })

        for key in statements:
            cfg = STATEMENTS[key]
            url = build_stockanalysis_url(symbol, key, period=period)
            print(f"Scraping {key} from: {url}")
            df_raw, company_name = scrape_statement_from_url(url)

            if key == "income":
                df_clean = clean_income_df(df_raw)
            else:
                df_clean = clean_generic_df(df_raw)

            # Write DataFrame at row 1 (0-indexed), leaving row 0 for the title
            df_clean.to_excel(writer, sheet_name=cfg.sheet_name, startrow=1)

            worksheet = writer.sheets[cfg.sheet_name]

            # --- Title row: "Company Name (SYMBOL) - Period Statement" ---
            period_label = period.capitalize()
            title_text = f"{company_name} ({symbol}) - {period_label} {cfg.sheet_name}"
            title_fmt = workbook.add_format({
                "bold": True,
                "font_size": 13,
                "align": "left",
                "valign": "vcenter",
            })
            worksheet.merge_range(0, 0, 0, df_clean.shape[1], title_text, title_fmt)
            worksheet.set_row(0, 22)

            # Freeze top 2 rows (title + column header) and first column
            worksheet.freeze_panes(2, 1)

            # --- Auto column widths ---
            # First column: based on longest index label
            first_col_width = max(len(str(v)) for v in df_clean.index)
            first_col_width = max(first_col_width, 20)  # minimum width
            worksheet.set_column(0, 0, first_col_width + 2)

            # Data columns: based on longest value or header, with a sensible min/max
            for col_idx, col_name in enumerate(df_clean.columns, start=1):
                max_len = len(str(col_name))
                col_values = df_clean.iloc[:, col_idx - 1].dropna().astype(str)

                if not col_values.empty:
                    max_len = max(max_len, col_values.map(len).max())

                col_width = min(max(max_len + 2, 10), 30)  # clamp between 10 and 30
                worksheet.set_column(col_idx, col_idx, col_width)

            percent_rows = df_clean.index.to_series().str.contains(
                "growth|change|margin", case=False, na=False
            )

            # --- Date row (first data row, excel row index 2) ---
            # The "Period Ending" row sits at df index 0 for income, or similar for others
            # date_row_excel = 2  # row 0=title, row 1=header, row 2=first data row
            # for col in range(0, df_clean.shape[1] + 1):
            #     if col == 0:
            #         val = df_clean.index[0]
            #     else:
            #         val = df_clean.iloc[0, col - 1]
            #     worksheet.write(date_row_excel, col, str(val) if pd.notna(val) else "", date_row_fmt)

            # --- Alternating row colours + percent formatting ---
            for row_idx, is_percent in enumerate(percent_rows):
                # +2 offset: +1 for title row, +1 for column header row
                excel_row = row_idx + 2

                # Skip the date row — already formatted above
                if excel_row == date_row_excel:
                    continue

                is_even = row_idx % 2 == 0
                row_bg   = ROW_COLOUR_EVEN if is_even else ROW_COLOUR_ODD
                num_fmt  = number_fmt_even if is_even else number_fmt_odd
                pct_fmt  = percent_fmt_even if is_even else percent_fmt_odd
                lbl_fmt  = label_fmt_even if is_even else label_fmt_odd

                # Write label (first column)
                worksheet.write(excel_row, 0, str(df_clean.index[row_idx]), lbl_fmt)

                # Write data columns
                for col in range(1, df_clean.shape[1] + 1):
                    val = df_clean.iloc[row_idx, col - 1]

                    max_len = len(str(col_name))
                    col_values = df_clean.iloc[:, col_idx - 1].astype(str)
                    max_len = max(max_len, col_values.map(len).max())
                    col_width = min(max(max_len + 2, 10), 30)  # clamp between 10 and 30
                    worksheet.set_column(col_idx, col_idx, col_width)

                if is_percent:
                    first_col = 1
                    last_col  = df_clean.shape[1]

                    # Green/red conditional formatting for percent rows
                    green_pct = workbook.add_format({"font_color": "green", "num_format": "0.00%", "bg_color": row_bg})
                    red_pct   = workbook.add_format({"font_color": "red",   "num_format": "0.00%", "bg_color": row_bg})

                    worksheet.conditional_format(
                        excel_row, first_col, excel_row, last_col,
                        {"type": "cell", "criteria": ">", "value": 0, "format": green_pct}
                    )
                    worksheet.conditional_format(
                        excel_row, first_col, excel_row, last_col,
                        {"type": "cell", "criteria": "<", "value": 0, "format": red_pct}
                    )
                    worksheet.conditional_format(
                        excel_row, first_col, excel_row, last_col,
                        {"type": "icon_set", "icon_style": "3_arrows"}
                    )

    return output_path


