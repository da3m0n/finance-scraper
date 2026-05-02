from models import Cell, Row, StatementConfig
from typing import Dict, Iterable, List, Optional

STATEMENTS: Dict[str, StatementConfig] = {
    "income": StatementConfig(slug="", sheet_name="Income Statement"),
    "balance-sheet": StatementConfig(slug="/balance-sheet", sheet_name="Balance Sheet"),
    "cash-flow": StatementConfig(slug="/cash-flow-statement", sheet_name="Cash Flow"),
    "ratios": StatementConfig(slug="/ratios", sheet_name="Ratios"),
}

class FormatCache:
    """
    Lazily create XlsxWriter format objects and cache them by property key
    so we never exceed the workbook's format-object limit.
    """

    def __init__(self, workbook):
        self._wb = workbook
        self._cache: dict[tuple, object] = {}

        # Pre-build the shared formats used for structural elements.
        self.title = workbook.add_format({
            "bold": True,
            "font_size": 18,
            "align": "left",
        })
        self.col_header = workbook.add_format({
            "bold": True,
            "border": 1,
            "align": "center",
            "bg_color": "#D6E4F0",
        })
        self.stripe = workbook.add_format({"bg_color": "#EBF3FB"})
        self.stripe_bottom_border = workbook.add_format({
            "bg_color": "#EBF3FB",
            "bottom": 6,
        })

    def get(self, bold: bool = False, is_red: bool = False, is_green: bool = False):
        """Return (and cache) a format for the given combination of flags."""
        key = (bold, is_red, is_green)
        if key in self._cache:
            return self._cache[key]

        props: dict = {}
        if bold:
            props["bold"] = True
        if is_red:
            props["font_color"] = "#C0392B"
        elif is_green:
            props["font_color"] = "#27AE60"

        fmt = self._wb.add_format(props) if props else None
        self._cache[key] = fmt
        return fmt


def auto_size_columns(worksheet, header_rows: list[Row], data_rows: list[Row]) -> None:
    num_cols = max(len(r.cells) for r in header_rows + data_rows)
    for col in range(num_cols):
        max_len = 0
        for row in header_rows + data_rows:
            if col < len(row.cells):
                max_len = max(max_len, len(str(row.cells[col].value)))
        worksheet.set_column(col, col, max_len + 2)


def write_statement_sheet(
    writer,
    sheet_name: str,
    company: str,
    statement_key: str,
    period: str,
    header_rows: list[Row],
    data_rows: list[Row],
) -> None:
    """
    Write one complete statement sheet.

    All rows — both header and data — are written via the xlsxwriter worksheet
    API so that Cell-level formatting is preserved.  Pandas is NOT used for
    writing (that was the root cause of the lost formatting).
    """
    wb = writer.book
    ws = wb.add_worksheet(sheet_name)
    writer.sheets[sheet_name] = ws

    fmt = FormatCache(wb)

    num_cols = len(header_rows[0].cells)
    title_text = f"{company}  |  {STATEMENTS[statement_key].sheet_name}  |  {period.title()}"
    ws.merge_range(0, 0, 0, num_cols - 1, title_text, fmt.title)

    # ---- header rows (row 2 onward) ----
    HEADER_START = 2
    for r, hrow in enumerate(header_rows):
        for c, cell in enumerate(hrow.cells):
            ws.write(HEADER_START + r, c, cell.value, fmt.col_header)

    # Freeze panes below header
    data_start = HEADER_START + len(header_rows)
    ws.freeze_panes(data_start, 1)

    # ---- data rows ----
    for r, row in enumerate(data_rows):
        abs_row = data_start + r
        even = (r % 2 == 0)

        for c, cell in enumerate(row.cells):
            # Determine cell-level format.
            # Merge striping (bg) with any text-colour / bold flags.
            cell_fmt = _merged_format(wb, fmt, cell, even)
            ws.write(abs_row, c, cell.value, cell_fmt)

    # Bottom border on last header row
    border_fmt = wb.add_format({"bottom": 6})
    ws.conditional_format(
        data_start - 1, 0, data_start - 1, num_cols - 1,
        {"type": "no_errors", "format": border_fmt},
    )

    auto_size_columns(ws, header_rows, data_rows)


# Module-level format cache shared across _merged_format calls within a wb.
_MERGED_FMT_CACHE: dict[tuple, object] = {}


def _merged_format(wb, fmt_cache: FormatCache, cell: Cell, striped: bool):
    """
    Build (and cache) a format that combines striping with cell-level flags.
    A new wb.add_format call is only made for previously unseen combinations.
    """
    key = (id(wb), striped, cell.bold, cell.is_red, cell.is_green)
    if key in _MERGED_FMT_CACHE:
        return _MERGED_FMT_CACHE[key]

    props: dict = {}
    if striped:
        props["bg_color"] = "#EBF3FB"
    if cell.bold:
        props["bold"] = True
    if cell.is_red:
        props["font_color"] = "#C0392B"
    elif cell.is_green:
        props["font_color"] = "#27AE60"

    result = wb.add_format(props) if props else None
    _MERGED_FMT_CACHE[key] = result
    return result
