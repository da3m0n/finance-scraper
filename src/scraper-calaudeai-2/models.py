from typing import Dict, Iterable, List, Any
from dataclasses import dataclass, field

@dataclass
class Cell:
    """A single table cell with its display value and optional XlsxWriter fmt."""
    value: str
    bold: bool = False
    is_red: bool = False
    is_green: bool = False


@dataclass
class Row:
    cells: List[Cell]


@dataclass
class StatementConfig:
    slug: str
    sheet_name: str
