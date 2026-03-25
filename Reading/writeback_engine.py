"""
writeback_engine.py — Write Back Engine for the Reading Homework Grading Pipeline.

Responsibilities:
  - Accept grading results (row_number, score, feedback)
  - Write scores and feedback to the correct columns on Google Sheets
  - Use batch update for efficiency
  - Print a summary log
"""

import gspread
import yaml


def _col_letter_to_index(letter: str) -> int:
    """Convert column letter (A, B, ..., Z, AA, ...) to 1-based index."""
    result = 0
    for ch in letter.upper():
        result = result * 26 + (ord(ch) - ord("A") + 1)
    return result


def write_results(
    worksheet: gspread.Worksheet,
    hw_config: dict,
    results: list[dict],
    dry_run: bool = False,
) -> None:
    """Write grading results back to Google Sheets.

    Args:
        worksheet: The gspread Worksheet to write to.
        hw_config: The homework config dict (for output column mapping).
        results: List of dicts with keys: row_number, score, feedback.
        dry_run: If True, only print results without writing.
    """
    output_cfg = hw_config.get("output", {})
    score_col = _col_letter_to_index(output_cfg.get("score", "N"))
    feedback_col = _col_letter_to_index(output_cfg.get("feedback", "O"))

    if dry_run:
        print("\n" + "=" * 60)
        print("🔍 DRY RUN — Results preview (not writing to Google Sheets)")
        print("=" * 60)
        for r in results:
            print(f"  Row {r['row_number']}: {r['name']}（{r['student_id']}）")
            print(f"    Score: {r['score']}")
            print(f"    Feedback: {r['feedback'][:80]}...")
            print()
        return

    # Batch update for efficiency
    cells_to_update = []

    for r in results:
        row = r["row_number"]
        score = r.get("score")
        feedback = r.get("feedback", "")

        if score is not None:
            cells_to_update.append(
                gspread.Cell(row=row, col=score_col, value=score)
            )
        if feedback:
            cells_to_update.append(
                gspread.Cell(row=row, col=feedback_col, value=feedback)
            )

    if cells_to_update:
        worksheet.update_cells(cells_to_update, value_input_option="USER_ENTERED")


def print_summary(results: list[dict]) -> None:
    """Print a summary table of all grading results."""
    print("\n" + "=" * 60)
    print("📊 Grading Summary")
    print("=" * 60)
    print(f"{'Name':<12} {'ID':<12} {'Score':<6} {'Feedback'}")
    print("-" * 60)

    scores = []
    for r in results:
        name = r.get("name", "?")
        sid = r.get("student_id", "?")
        score = r.get("score", "N/A")
        feedback = r.get("feedback", "")[:40]
        print(f"{name:<12} {sid:<12} {str(score):<6} {feedback}...")
        if isinstance(score, int):
            scores.append(score)

    if scores:
        avg = sum(scores) / len(scores)
        print("-" * 60)
        print(f"Average score: {avg:.2f} / 5  ({len(scores)} students)")
    print()
