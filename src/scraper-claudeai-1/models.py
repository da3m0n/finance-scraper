from typing import Dict, Iterable, List, Any
from dataclasses import dataclass, field

class Cell:
    """A single spreadsheet cell with a value and optional format flags."""

    def __init__(self, value: str, fmt: dict | None = None):
        self.value = value
        self.fmt: dict = fmt or {}

    def __repr__(self) -> str:
        return f"Cell({self.value!r}, fmt={self.fmt})"


@dataclass
class Row:
    cells: List[Cell]


@dataclass
class StatementConfig:
    slug: str
    sheet_name: str
