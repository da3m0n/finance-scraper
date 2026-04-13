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

def scrape_statement_from_url(url: str) -> pd.DataFrame:
    """High-level helper that goes URL -> DataFrame."""
    html = fetch_html(url)
    df = extract_financial_table(html)
    print(f"Scraped DataFrame with shape: {df.shape}")
    return df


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

    with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
        workbook = writer.book

        green_text = workbook.add_format({"font_color": "green"})
        red_text = workbook.add_format({"font_color": "red"})
        percent_fmt = workbook.add_format({"num_format": "0.00%", "align": "right"})
        number_fmt = workbook.add_format({"num_format": "0.0%", "align": "right"})
        header_fmt = workbook.add_format({"bold": True})
        label_format = workbook.add_format({"align": "left"})

        for key in statements:
            cfg = STATEMENTS[key]
            url = build_stockanalysis_url(symbol, key, period=period)
            print(f"Scraping {key} from: {url}")
            df_raw = scrape_statement_from_url(url)

            if key == "income":
                df_clean = clean_income_df(df_raw)
            else:
                df_clean = clean_generic_df(df_raw)

            df_clean.to_excel(writer, sheet_name=cfg.sheet_name)

            worksheet = writer.sheets[cfg.sheet_name]

            # for col_idx, col_name in enumerate(df_clean.columns, start=1):
            #     max_len = len(str(col_name))
            #
            #     col_values= df_clean[col_name].astype(str)
            #     max_len = max(max_len, col_values.map(len).max())
            #
            #     worksheet.set_column(col_idx, col_idx, max_len + 2)
            #
            # first_col_len = max(len(str(v)) for v in df_clean.index)
            # worksheet.set_column(0, 0, first_col_len + 2)

            worksheet.freeze_panes(1, 1)
            worksheet.set_column(0, 0, 30)

            # for i, col in enumerate(df_clean.columns, start=1):
            #     worksheet.set_column(i, i, number_fmt)

            for i in range(1, df_clean.shape[1] + 1):
                worksheet.set_column(i, i, 14, number_fmt)

            percent_rows = df_clean.index.to_series().str.contains(
                "growth|change|margin", case=False, na=False
            )

            # loop through rows and format only percent rows
            # for row_name, is_percent in percent_rows.items():
            for row_idx, is_percent in enumerate(percent_rows):
                if not is_percent:
                    continue

                for col in range(1, df_clean.shape[1] + 1):
                    val = df_clean.iloc[row_idx, col - 1]

                    if pd.notna(val):
                        worksheet.write_number(
                            row_idx + 1,  # +1 for header row
                            col,
                            val,
                            percent_fmt
                        )

                # row = df_clean.index.get_loc(row_idx)

                first_col = 1
                last_col = df_clean.shape[1]

                # worksheet.set_row(row + 1, None, percent_fmt)
                worksheet.set_row(row_idx + 1)
                worksheet.set_column(
                    1, df_clean.shape[1],
                    None,
                    percent_fmt
                )

                worksheet.conditional_format(
                    row_idx + 1, first_col,
                    row_idx  + 1, last_col,
                    {
                        "type": "cell",
                        "criteria": ">",
                        "value": 0,
                        "format": green_text
                    }
                )

                worksheet.conditional_format(
                    row_idx + 1, first_col,
                    row_idx + 1, last_col,
                    {
                        "type": "cell",
                        "criteria": "<",
                        "value": 0,
                        "format": red_text
                    }
                )

                worksheet.conditional_format(
                    row_idx + 1, first_col,
                    row_idx + 1, last_col,
                    {
                        "type": "icon_set",
                        "icon_style": "3_arrows"
                    }
                )

    return output_path


