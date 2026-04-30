import os
import pandas as pd

from models import Cell, Row

from pathlib import Path
from typing import Dict, Iterable, List, Any

def extract_row(row):
    return [cell.value for cell in row.cells]

def export_to_excel5(
        output_path:Path,
        spreadsheet_name: str,
        header: List[Row],
        rows: List[Row],
        ):

    header_data = [extract_row(r) for r in header]
    row_data = [extract_row(r) for r in rows]

    max_len = max(
        max(len(r) for r in header_data),
        max(len(r) for r in row_data)
    )

    header_data = [r + [""] * (max_len - len(r)) for r in header_data]
    row_data = [r + [""] * (max_len - len(r)) for r in row_data]

    full_data = header_data + row_data

    return pd.DataFrame(full_data)

def build_dataframe(rows: List[Row]) -> pd.DataFrame:
    pass
