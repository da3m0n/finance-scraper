from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List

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

    # Extract header from <thead> — use only the last <tr> row, as some
    # tables have two header rows (e.g. a fiscal quarter row above the date row).
    thead = table.find("thead")
    if thead is None:
        raise ValueError("No <thead> found in financials table.")

    thead_rows = thead.find_all("tr")
    # The last row in thead contains the actual column headers (dates / labels)
    header_cells = thead_rows[-1].find_all(["th", "td"])
    header = [cell.get_text(strip=True) for cell in header_cells]

    # If there are rows above the date row in thead (e.g. "Fiscal Quarter"),
    # capture them so they appear as the first data row(s) in the output.
    extra_header_rows = []
    for tr in thead_rows[:-1]:
        cells = tr.find_all(["th", "td"])
        if not cells:
            continue
        row = [cell.get_text(strip=True) for cell in cells]
        # Pad or trim to match header length
        if len(row) < len(header):
            row += [""] * (len(header) - len(row))
        else:
            row = row[:len(header)]
        extra_header_rows.append(row)

    # Extract all body rows from <tbody>
    tbody = table.find("tbody")
    if tbody is None:
        raise ValueError("No <tbody> found in financials table.")

    rows: List[List[str]] = []
    for tr in tbody.find_all("tr"):
        cells = tr.find_all(["th", "td"])
        if not cells:
            continue
        row = [cell.get_text(strip=True) for cell in cells]
        rows.append(row)

    if not rows:
        raise ValueError("Found financials table, but it contained no rows.")

    # Prepend any extra thead rows (e.g. Fiscal Quarter) as the first data rows
    all_rows = extra_header_rows + rows

    # Make DataFrame
    df = pd.DataFrame(all_rows, columns=header)

    # --- Basic cleaning ---

    # Drop columns that are entirely NaN or empty strings
    df = df.replace("", pd.NA).dropna(axis=1, how="all")

    # Drop any columns literally named 'Upgrade'
    if "Upgrade" in df.columns:
        df = df.drop(columns=["Upgrade"])

    # Drop rows whose first column is 'Upgrade'
    first_col = df.columns[0]
    df = df[df[first_col] != "Upgrade"]

    # Replace any individual "Upgrade" cells within valid rows with NaN
    df = df.replace("Upgrade", pd.NA)

    if df.empty:
        raise ValueError("Table was parsed but resulting DataFrame is empty.")

    return df


def scrape_statement_from_url(url: str) -> tuple[pd.DataFrame, str]:
    """High-level helper that goes URL -> (DataFrame, company_name)."""
    html = fetch_html(url)
    df = extract_financial_table(html)
    company_name = fetch_company_name(html)
    print(f"Scraped DataFrame with shape: {df.shape}")
    return df, company_name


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

            # Write everything manually so alternating colours apply to every cell.
            # We still use to_excel to register the sheet, then overwrite all cells.
            df_clean.to_excel(writer, sheet_name=cfg.sheet_name, startrow=1)
            worksheet = writer.sheets[cfg.sheet_name]

            # --- Title row ---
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
            first_col_width = max(len(str(v)) for v in df_clean.index)
            worksheet.set_column(0, 0, max(first_col_width, 20) + 2)

            for col_idx, col_name in enumerate(df_clean.columns, start=1):
                max_len = max(
                    len(str(col_name)),
                    # df_clean.iloc[:, col_idx - 1].astype(str).map(len).max()
                    df_clean.iloc[:, col_idx - 1].apply(lambda x: len(str(x)) if pd.notnull(x) else 0).max()
                )
                worksheet.set_column(col_idx, col_idx, min(max(max_len + 2, 10), 30))

            # --- Identify special rows ---
            percent_mask = df_clean.index.to_series().str.contains(
                "growth|change|margin", case=False, na=False
            )
            # The date row is whichever row has the label "Period Ending" (or the
            # first row if the statement doesn't have one, e.g. generic statements)
            date_label_matches = df_clean.index.to_series().str.contains(
                "Period Ending|Fiscal Quarter", case=False, na=False
            )
            date_row_df_idx = date_label_matches.idxmax() if date_label_matches.any() else None

            # --- Write column header row (excel row 1) with header format ---
            header_fmt = workbook.add_format({"bold": True, "align": "center", "bg_color": "#D9E1F2"})
            worksheet.write(1, 0, df_clean.index.name or "", header_fmt)
            for col_idx, col_name in enumerate(df_clean.columns, start=1):
                worksheet.write(1, col_idx, col_name, header_fmt)

            # --- Write all data rows ---
            for row_idx, row_label in enumerate(df_clean.index):
                excel_row = row_idx + 2  # +1 title, +1 header

                is_date_row   = (row_label == date_row_df_idx)
                is_percent_row = percent_mask.iloc[row_idx]
                is_even        = row_idx % 2 == 0
                row_bg         = ROW_COLOUR_EVEN if is_even else ROW_COLOUR_ODD

                if is_date_row:
                    lbl_fmt = date_row_fmt
                    val_fmt = date_row_fmt
                elif is_percent_row:
                    lbl_fmt = label_fmt_even if is_even else label_fmt_odd
                    val_fmt = percent_fmt_even if is_even else percent_fmt_odd
                else:
                    lbl_fmt = label_fmt_even if is_even else label_fmt_odd
                    val_fmt = number_fmt_even if is_even else number_fmt_odd

                # Write row label
                worksheet.write(excel_row, 0, str(row_label), lbl_fmt)

                # Write data cells
                for col_idx in range(1, df_clean.shape[1] + 1):
                    val = df_clean.iloc[row_idx, col_idx - 1]

                    if is_date_row:
                        worksheet.write(excel_row, col_idx, str(val) if pd.notna(val) else "", val_fmt)
                    elif pd.notna(val):
                        worksheet.write_number(excel_row, col_idx, float(val), val_fmt)
                    else:
                        worksheet.write_blank(excel_row, col_idx, None, val_fmt)

                # Conditional green/red formatting for percent rows
                if is_percent_row:
                    green_pct = workbook.add_format({"font_color": "green", "num_format": "0.00%", "bg_color": row_bg})
                    red_pct   = workbook.add_format({"font_color": "red",   "num_format": "0.00%", "bg_color": row_bg})
                    last_col  = df_clean.shape[1]

                    # worksheet.conditional_format(
                    #     excel_row, 1, excel_row, last_col,
                    #     {"type": "cell", "criteria": ">", "value": 0, "format": green_pct}
                    # )
                    # worksheet.conditional_format(
                    #     excel_row, 1, excel_row, last_col,
                    #     {"type": "cell", "criteria": "<", "value": 0, "format": red_pct}
                    # )
                    # worksheet.conditional_format(
                    #     excel_row, 1, excel_row, last_col,
                    #     {"type": "icon_set", "icon_style": "3_arrows"}
                    # )

    return output_path


