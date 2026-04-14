"""
docs_engine.py — Data Engine for the LongText Grading Pipeline.

Responsibilities:
  - Connect to Google Sheet (control console)
  - Find rows where status == "待處理" (Pending)
  - Read student essay text from local markdown files in data/ folder
  - Return a list of LongTextSubmission objects
"""

import os
import re
import sys
from dataclasses import dataclass, field
from typing import Optional

import gspread
import yaml

# Add project root for shared ClassConfig
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from class_config import ClassConfig


# ── Data Model ──────────────────────────────────────────────────

@dataclass
class LongTextSubmission:
    """A single student's long-text homework submission."""
    name: str
    student_id: str
    row_number: int          # 1-indexed row in the Sheet
    plain_text: str = ""     # extracted plain text from local markdown file
    keywords: str = ""       # pre-existing keywords in Sheet (if any)
    error: Optional[str] = None


# ── Local File Discovery ────────────────────────────────────────

# Folder pattern: "studentID (name)"
_FOLDER_PATTERN = re.compile(r"^(\S+)\s+\((.+)\)$")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def find_student_markdown(
    student_id: str,
    student_name: str,
    data_dir: str,
) -> tuple[Optional[str], Optional[str]]:
    """Find the markdown file for a student in the data directory.

    Searches for a folder matching the student_id, then looks for
    a .md file inside it.

    Args:
        student_id:   Student ID (e.g. "112033108")
        student_name: Student name (e.g. "胡晉銓")
        data_dir:     Absolute path to the data directory.

    Returns:
        Tuple of (file_path, error_message).
        error_message is None on success.
    """
    if not os.path.isdir(data_dir):
        return None, f"Data directory not found: {data_dir}"

    # Look for a folder that starts with the student_id
    matching_folder = None
    for entry in os.listdir(data_dir):
        entry_path = os.path.join(data_dir, entry)
        if os.path.isdir(entry_path) and entry.startswith(student_id):
            matching_folder = entry_path
            break

    if not matching_folder:
        return None, f"找不到學生資料夾: {student_id} ({student_name})"

    # Find .md file inside the folder
    md_files = [f for f in os.listdir(matching_folder) if f.endswith(".md")]
    if not md_files:
        return None, f"資料夾中找不到 .md 檔案: {matching_folder}"

    # Prefer a file matching studentID_name.md, otherwise take the first .md
    target_name = f"{student_id}_{student_name}.md"
    if target_name in md_files:
        return os.path.join(matching_folder, target_name), None
    else:
        return os.path.join(matching_folder, md_files[0]), None


def read_markdown_text(file_path: str, max_chars: int = 0) -> tuple[str, Optional[str]]:
    """Read a markdown file and return its text content.

    Args:
        file_path:  Path to the markdown file.
        max_chars:  Truncate text at this many characters (0 = no limit).

    Returns:
        Tuple of (plain_text, error_message).
        error_message is None on success.
    """
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read().strip()
        # Remove null bytes to prevent embedded null byte errors downstream
        text = text.replace('\x00', '')
        if max_chars and len(text) > max_chars:
            text = text[:max_chars]
        return text, None
    except Exception as e:
        return "", str(e)


# ── Sheet Reader ─────────────────────────────────────────────────

def _col_letter_to_index(letter: str) -> int:
    """Convert column letter (A, B, ..., Z, AA, ...) to 1-based index."""
    result = 0
    for ch in letter.upper():
        result = result * 26 + (ord(ch) - ord("A") + 1)
    return result


def load_hw_config(hw_config_path: str) -> dict:
    """Load the long-text homework config YAML."""
    with open(hw_config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def connect_sheet(class_config: ClassConfig, hw_config: dict) -> gspread.Worksheet:
    """Connect to Google Sheets and return the target worksheet."""
    client = class_config.get_gspread_client()
    spreadsheet_name = hw_config["sheet"]["spreadsheet_name"]
    worksheet_name = hw_config["sheet"]["worksheet"]
    spreadsheet = client.open(spreadsheet_name)
    return spreadsheet.worksheet(worksheet_name)


def fetch_submissions(
    class_config: ClassConfig,
    hw_config: dict,
    target_student: Optional[str] = None,
    pending_only: bool = True,
) -> list[LongTextSubmission]:
    """Read the control Sheet and return submissions needing grading.

    Args:
        class_config:    Loaded ClassConfig.
        hw_config:       Loaded long-text hw config dict.
        target_student:  If set, only return this student (by name, partial match).
        pending_only:    If True, only return rows where status == "待處理".

    Returns:
        List of LongTextSubmission objects (plain_text is NOT yet populated).
    """
    ws = connect_sheet(class_config, hw_config)
    cols = hw_config["columns"]
    status_values = hw_config.get("status_values", {})
    pending_status = status_values.get("pending", "待處理")

    start_row = hw_config["sheet"].get("start_row", 2)
    end_row = hw_config["sheet"].get("end_row", None)

    name_col   = _col_letter_to_index(cols["student_name"]) - 1
    id_col     = _col_letter_to_index(cols["student_id"])   - 1
    status_col = _col_letter_to_index(cols["status"])       - 1
    kw_col     = _col_letter_to_index(cols["keywords"])     - 1

    all_values = ws.get_all_values()
    last_row = len(all_values) if end_row is None else min(end_row, len(all_values))

    submissions = []
    for row_idx in range(start_row - 1, last_row):
        row = all_values[row_idx]

        def cell(idx: int) -> str:
            return row[idx].strip() if idx < len(row) else ""

        name       = cell(name_col)
        student_id = cell(id_col)
        status     = cell(status_col)
        keywords   = cell(kw_col)

        # Skip header / empty rows
        if not name and not student_id:
            continue

        # Filter by pending status
        if pending_only and status != pending_status:
            continue

        # Filter by specific student
        if target_student and target_student not in name:
            continue

        submissions.append(LongTextSubmission(
            name=name,
            student_id=student_id,
            row_number=row_idx + 1,  # 1-indexed
            keywords=keywords,
        ))

    return submissions


# ── Text Loader (Local) ─────────────────────────────────────────

def populate_text(
    submissions: list[LongTextSubmission],
    hw_config: dict,
) -> None:
    """Read local markdown files for each submission in-place.

    Looks up each student's folder in data_dir by student_id,
    reads the .md file, and populates submission.plain_text.
    Sets submission.error on failure.
    """
    data_dir_rel = hw_config.get("data_dir", "data")
    data_dir = os.path.join(BASE_DIR, data_dir_rel)
    max_chars = hw_config.get("max_chars", 0)

    for sub in submissions:
        md_path, err = find_student_markdown(sub.student_id, sub.name, data_dir)
        if err:
            sub.error = err
            print(f"   ⚠ {sub.name} ({sub.student_id}): {err}")
            continue

        text, read_err = read_markdown_text(md_path, max_chars)
        if read_err:
            sub.error = f"讀取檔案失敗: {read_err}"
            print(f"   ❌ {sub.name}: {read_err}")
        else:
            sub.plain_text = text
            print(f"   ✅ {sub.name}: {len(text)} chars from {os.path.basename(md_path)}")


# ── CLI test ─────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    BASE_DIR_CLI = os.path.dirname(os.path.abspath(__file__))
    CONFIG_PATH = os.path.join(BASE_DIR_CLI, "..", "class_config.yaml")
    HW_CONFIG_PATH = os.path.join(BASE_DIR_CLI, "hw_config_longtext.yaml")

    parser = argparse.ArgumentParser(description="Test docs_engine standalone")
    parser.add_argument("--student", type=str, default=None,
                        help="Filter by student name")
    parser.add_argument("--all-status", action="store_true",
                        help="Fetch all rows, not just 待處理")
    args = parser.parse_args()

    from class_config import ClassConfig
    config = ClassConfig.load(CONFIG_PATH)
    hw_cfg = load_hw_config(HW_CONFIG_PATH)

    print("📊 Fetching submissions from Google Sheet...")
    subs = fetch_submissions(
        config, hw_cfg,
        target_student=args.student,
        pending_only=not args.all_status,
    )
    print(f"   Found {len(subs)} submission(s)\n")

    print("📄 Loading local markdown files...")
    populate_text(subs, hw_cfg)

    print("\n=== Preview ===")
    for s in subs[:2]:
        print(f"Student: {s.name} ({s.student_id})")
        print(f"Text preview: {s.plain_text[:200]}...")
        if s.error:
            print(f"Error: {s.error}")
        print("=" * 60)
