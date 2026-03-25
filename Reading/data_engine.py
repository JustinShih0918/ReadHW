"""
data_engine.py — Data Engine for the Reading Homework Grading Pipeline.

Responsibilities:
  - Connect to Google Sheets
  - Read student submissions based on hw_config.yaml column mapping
  - Build structured markdown for each student
  - Return a list of StudentSubmission objects
"""

import os
import sys
from dataclasses import dataclass
from typing import Optional

import gspread
import yaml
from google.oauth2.service_account import Credentials

# Add project root to path for shared config
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from class_config import ClassConfig


@dataclass
class StudentSubmission:
    """A single student's homework submission."""
    name: str
    student_id: str
    department: str
    row_number: int          # 1-indexed row in the sheet
    answers: dict            # question_label → answer_text
    markdown: str            # formatted markdown for LLM


def _col_letter_to_index(letter: str) -> int:
    """Convert column letter (A, B, ..., Z, AA, ...) to 1-based index."""
    result = 0
    for ch in letter.upper():
        result = result * 26 + (ord(ch) - ord("A") + 1)
    return result


def load_hw_config(hw_config_path: str) -> dict:
    """Load homework-specific config from YAML."""
    with open(hw_config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def connect_sheet(class_config: ClassConfig, hw_config: dict) -> gspread.Worksheet:
    """Connect to Google Sheets and return the target worksheet.

    Uses spreadsheet_name from hw_config if provided,
    otherwise falls back to class_config defaults.
    """
    client = class_config.get_gspread_client()

    spreadsheet_name = hw_config.get("sheet", {}).get(
        "spreadsheet_name",
        class_config.google_sheets.spreadsheet_name,
    )
    worksheet_name = hw_config.get("sheet", {}).get(
        "worksheet",
        class_config.google_sheets.default_worksheet,
    )

    spreadsheet = client.open(spreadsheet_name)
    return spreadsheet.worksheet(worksheet_name)


def build_markdown(name: str, student_id: str, department: str, answers: dict) -> str:
    """Build a structured markdown block from one student's answers.

    Args:
        name: Student name.
        student_id: Student ID.
        department: Department / 系級.
        answers: dict of {question_label: answer_text}.

    Returns:
        Formatted markdown string.
    """
    lines = [f"## 學生：{name}（{student_id}）— {department}", ""]

    # Skip identity fields — they're in the header
    skip_keys = {"姓名", "學號", "系級"}
    for question, answer in answers.items():
        if question in skip_keys:
            continue
        answer_text = str(answer).strip() if answer else "（未作答）"
        lines.append(f"### {question}")
        lines.append(answer_text)
        lines.append("")

    return "\n".join(lines)


def fetch_submissions(
    class_config: ClassConfig,
    hw_config: dict,
    target_student: Optional[str] = None,
) -> list[StudentSubmission]:
    """Fetch all student submissions from Google Sheets.

    Args:
        class_config: Loaded ClassConfig.
        hw_config: Loaded homework config dict.
        target_student: If set, only return this student's submission (by name).

    Returns:
        List of StudentSubmission objects.
    """
    ws = connect_sheet(class_config, hw_config)

    questions = hw_config.get("questions", {})
    start_row = hw_config.get("sheet", {}).get("start_row", 2)
    end_row = hw_config.get("sheet", {}).get("end_row", None)

    # Get all values (row-major)
    all_values = ws.get_all_values()

    submissions = []

    # Determine row range
    last_row = len(all_values) if end_row is None else min(end_row, len(all_values))

    for row_idx in range(start_row - 1, last_row):  # 0-indexed
        row = all_values[row_idx]

        # Read each question's answer
        answers = {}
        for q_label, col_letter in questions.items():
            col_idx = _col_letter_to_index(col_letter) - 1  # 0-indexed
            value = row[col_idx] if col_idx < len(row) else ""
            answers[q_label] = value

        name = answers.get("姓名", "").strip()
        student_id = answers.get("學號", "").strip()
        department = answers.get("系級", "").strip()

        # Skip empty rows
        if not name and not student_id:
            continue

        # Filter by target student if specified
        if target_student and target_student not in name:
            continue

        md = build_markdown(name, student_id, department, answers)

        submissions.append(StudentSubmission(
            name=name,
            student_id=student_id,
            department=department,
            row_number=row_idx + 1,  # 1-indexed
            answers=answers,
            markdown=md,
        ))

    return submissions


# ── CLI test ────────────────────────────────────────────────────
if __name__ == "__main__":
    CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "class_config.yaml")
    HW_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "hw_config.yaml")

    config = ClassConfig.load(CONFIG_PATH)
    hw_cfg = load_hw_config(HW_CONFIG_PATH)

    subs = fetch_submissions(config, hw_cfg)
    print(f"Fetched {len(subs)} submissions\n")
    for s in subs[:2]:  # preview first 2
        print(s.markdown)
        print("=" * 60)
