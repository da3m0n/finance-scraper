from typing import List
from dataclasses import dataclass

@dataclass
class Cell:
    def __init__(self, value, fmt=None):
        self.value = value
        self.fmt = fmt or {}

    # value: str
    # is_red: bool = False
    # is_green: bool = False
    # is_bold: bool = False


@dataclass
class Row:
    cells: List[Cell]


@dataclass
class StatementConfig:
    slug: str
    sheet_name: str
