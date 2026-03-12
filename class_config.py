"""
class_config.py — Central class configuration loader for the ReadHW project.

Provides:
  - ClassConfig.load(path)  → typed config object
  - Student roster from CSV
  - Google Sheets connection helpers
  - Column lookup helpers

Usage:
    from class_config import ClassConfig

    config = ClassConfig.load("class_config.yaml")
    print(config.students)            # list[Student]
    print(config.students_df)         # pandas DataFrame
    print(config.get_col("SCORE"))    # "D"
    ws = config.get_worksheet()       # gspread Worksheet
"""

import os
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd
import yaml


# ─── Data Models ────────────────────────────────────────────────

@dataclass
class ClassInfo:
    """Metadata about the class / semester."""
    name: str = ""
    year: int = 2026
    semester: int = 1


@dataclass
class Student:
    """A single student record."""
    id: str = ""
    name: str = ""
    group: int = 0


@dataclass
class GoogleSheetsConfig:
    """Google Sheets connection parameters."""
    service_account_file: str = "credentials.json"
    spreadsheet_name: str = ""
    default_worksheet: str = "one"
    start_row: int = 2
    apps_script_url: str = ""


@dataclass
class ColumnDef:
    """Definition of a single output column."""
    col: str = "A"
    description: str = ""

    @property
    def col_index(self) -> int:
        """1-based column index (A=1, B=2, ..., Z=26, AA=27, ...)."""
        result = 0
        for ch in self.col.upper():
            result = result * 26 + (ord(ch) - ord("A") + 1)
        return result


# ─── Main Config ────────────────────────────────────────────────

@dataclass
class ClassConfig:
    """Central configuration for the ReadHW project."""

    class_info: ClassInfo = field(default_factory=ClassInfo)
    students: list = field(default_factory=list)        # list[Student]
    google_sheets: GoogleSheetsConfig = field(default_factory=GoogleSheetsConfig)
    columns: dict = field(default_factory=dict)          # name -> ColumnDef

    # Internal: the directory containing the config file (for resolving relative paths)
    _base_dir: str = field(default=".", repr=False)

    # ── Loaders ─────────────────────────────────────────────────

    @classmethod
    def load(cls, config_path: str) -> "ClassConfig":
        """Load a ClassConfig from a YAML file.

        Args:
            config_path: Path to class_config.yaml.

        Returns:
            A fully populated ClassConfig instance.
        """
        with open(config_path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)

        base_dir = os.path.dirname(os.path.abspath(config_path))
        config = cls(_base_dir=base_dir)

        # -- Class info --
        ci = raw.get("class_info", {})
        config.class_info = ClassInfo(
            name=ci.get("name", ""),
            year=ci.get("year", 2026),
            semester=ci.get("semester", 1),
        )

        # -- Students (from CSV) --
        csv_rel = raw.get("student_list_csv", "students.csv")
        csv_path = os.path.join(base_dir, csv_rel)
        if os.path.exists(csv_path):
            config.students = cls._load_students_csv(csv_path)
        else:
            print(f"[WARN] Student list CSV not found: {csv_path}")

        # -- Google Sheets --
        gs = raw.get("google_sheets", {})
        config.google_sheets = GoogleSheetsConfig(
            service_account_file=gs.get("service_account_file", "credentials.json"),
            spreadsheet_name=gs.get("spreadsheet_name", ""),
            default_worksheet=gs.get("default_worksheet", "one"),
            start_row=gs.get("start_row", 2),
            apps_script_url=gs.get("apps_script_url", ""),
        )

        # -- Columns --
        cols_raw = raw.get("columns", {})
        config.columns = {}
        for name, info in cols_raw.items():
            if isinstance(info, str):
                config.columns[name.upper()] = ColumnDef(col=info)
            else:
                config.columns[name.upper()] = ColumnDef(
                    col=info.get("col", "A"),
                    description=info.get("description", ""),
                )

        # Initialize OutputColumn enum
        from columns import OutputColumn
        OutputColumn.init_from_dict(cols_raw)

        return config

    @staticmethod
    def _load_students_csv(csv_path: str) -> list:
        """Load students from a CSV file.

        Expected columns: student_id, student_name, group (optional)
        """
        df = pd.read_csv(csv_path, dtype={"student_id": str})

        required = {"student_id", "student_name"}
        if not required.issubset(set(df.columns)):
            raise ValueError(
                f"Student CSV must have columns: {required}. "
                f"Found: {set(df.columns)}"
            )

        students = []
        for _, row in df.iterrows():
            students.append(Student(
                id=str(row["student_id"]),
                name=str(row["student_name"]),
                group=int(row.get("group", 0)) if "group" in df.columns else 0,
            ))
        return students

    # ── Helpers ──────────────────────────────────────────────────

    @property
    def students_df(self) -> pd.DataFrame:
        """Return the student list as a pandas DataFrame."""
        return pd.DataFrame([
            {"student_id": s.id, "student_name": s.name, "group": s.group}
            for s in self.students
        ])

    def get_col(self, name: str) -> str:
        """Get the column letter for a logical column name.

        Args:
            name: Logical column name (e.g., "SCORE", "FEEDBACK").

        Returns:
            Column letter string (e.g., "D").

        Raises:
            KeyError: If column name is not declared.
        """
        key = name.upper()
        if key not in self.columns:
            raise KeyError(
                f"Column '{key}' not declared in config. "
                f"Available: {list(self.columns.keys())}"
            )
        return self.columns[key].col

    def get_col_index(self, name: str) -> int:
        """Get the 1-based column index for a logical column name.

        Args:
            name: Logical column name (e.g., "SCORE").

        Returns:
            1-based integer (e.g., 4 for column "D").
        """
        key = name.upper()
        if key not in self.columns:
            raise KeyError(
                f"Column '{key}' not declared in config. "
                f"Available: {list(self.columns.keys())}"
            )
        return self.columns[key].col_index

    def resolve_path(self, relative_path: str) -> str:
        """Resolve a path relative to the config file's directory."""
        return os.path.join(self._base_dir, relative_path)

    def get_gspread_client(self):
        """Create and return an authorized gspread client.

        Requires the `gspread` and `google-auth` packages.
        """
        import gspread
        from google.oauth2.service_account import Credentials

        scopes = [
            "https://www.googleapis.com/auth/drive",
            "https://www.googleapis.com/auth/spreadsheets",
        ]
        sa_path = self.resolve_path(self.google_sheets.service_account_file)
        creds = Credentials.from_service_account_file(sa_path, scopes=scopes)
        return gspread.authorize(creds)

    def get_worksheet(self, worksheet_name: Optional[str] = None):
        """Open and return a gspread Worksheet.

        Args:
            worksheet_name: Name of the worksheet tab.
                            Defaults to google_sheets.default_worksheet.

        Returns:
            gspread.Worksheet instance.
        """
        client = self.get_gspread_client()
        spreadsheet = client.open(self.google_sheets.spreadsheet_name)
        ws_name = worksheet_name or self.google_sheets.default_worksheet
        return spreadsheet.worksheet(ws_name)

    # ── Group helpers ────────────────────────────────────────────

    _GROUP_NAMES = {
        1: "one", 2: "two", 3: "three", 4: "four", 5: "five",
        6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten",
        11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen",
        15: "fifteen", 16: "sixteen", 17: "seventeen", 18: "eighteen",
        19: "nineteen", 20: "twenty",
    }

    def group_name(self, group_num: int) -> str:
        """Get the English word for a group number (used as sheet tab name)."""
        return self._GROUP_NAMES.get(group_num, f"group{group_num}")

    def get_students_by_group(self, group_num: int) -> list:
        """Return students belonging to a specific group."""
        return [s for s in self.students if s.group == group_num]
