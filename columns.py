"""
columns.py — Output column declarations for the ReadHW project.

Provides OutputColumn, a lightweight registry that maps logical column names
(e.g., SCORE, FEEDBACK) to physical Google Sheets column letters.

Columns are auto-loaded from class_config.yaml at import time.

Usage:
    from columns import OutputColumn

    col = OutputColumn.SCORE          # registry member
    col.col          -> "D"           # column letter
    col.col_index    -> 4             # column index (1-based)
    col.description  -> "作業分數"     # human-readable description

    # Iterate all columns:
    for c in OutputColumn:
        print(c.name, c.col)

    # Lookup by string:
    col = OutputColumn.get("SCORE")
"""

import os
from typing import Iterator, Optional

import yaml


def _col_letter_to_index(letter: str) -> int:
    """Convert a column letter (A, B, ..., Z, AA, AB, ...) to 1-based index."""
    result = 0
    for ch in letter.upper():
        result = result * 26 + (ord(ch) - ord("A") + 1)
    return result


class _Column:
    """A single column definition."""

    def __init__(self, name: str, col: str, description: str = ""):
        self.name = name
        self.col = col.upper()
        self.description = description

    @property
    def col_index(self) -> int:
        """1-based column index (A=1, B=2, ..., Z=26, AA=27)."""
        return _col_letter_to_index(self.col)

    def __repr__(self) -> str:
        return f"Column({self.name}={self.col})"


class _OutputColumnRegistry:
    """
    Registry of output column declarations.

    Supports attribute access (OutputColumn.SCORE), iteration,
    and string lookup (OutputColumn.get("SCORE")).
    """

    def __init__(self):
        self._columns: dict[str, _Column] = {}
        self._loaded = False

    def init_from_dict(self, columns_dict: dict) -> None:
        """Populate columns from a dict (from YAML config)."""
        if self._loaded:
            return
        for name, info in columns_dict.items():
            key = name.upper()
            if isinstance(info, str):
                self._columns[key] = _Column(key, info)
            else:
                self._columns[key] = _Column(
                    key,
                    info.get("col", "A"),
                    info.get("description", ""),
                )
        self._loaded = True

    def init_from_config(self, config_path: str) -> None:
        """Load columns from a class_config.yaml file."""
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.init_from_dict(cfg.get("columns", {}))

    def get(self, name: str) -> _Column:
        """Look up a column by name (case-insensitive)."""
        key = name.upper()
        if key not in self._columns:
            raise KeyError(
                f"Column '{key}' not declared. "
                f"Available: {list(self._columns.keys())}"
            )
        return self._columns[key]

    def __getattr__(self, name: str) -> _Column:
        # Called for attribute access like OutputColumn.SCORE
        if name.startswith("_"):
            raise AttributeError(name)
        return self.get(name)

    def __iter__(self) -> Iterator[_Column]:
        return iter(self._columns.values())

    def __len__(self) -> int:
        return len(self._columns)

    def __contains__(self, name: str) -> bool:
        return name.upper() in self._columns

    def __repr__(self) -> str:
        names = list(self._columns.keys())
        return f"OutputColumn({names})"


# ── Singleton instance ──────────────────────────────────────────
OutputColumn = _OutputColumnRegistry()

# Auto-load if class_config.yaml exists next to this file
_auto_config = os.path.join(os.path.dirname(os.path.abspath(__file__)), "class_config.yaml")
if os.path.exists(_auto_config):
    OutputColumn.init_from_config(_auto_config)
