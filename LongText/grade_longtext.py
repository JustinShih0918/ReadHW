"""
grade_longtext.py — Main Pipeline Orchestrator for the LongText Grading System.

Pipeline steps:
  1. Docs Engine    → read Sheet (Pending rows), load local markdown text
  2. Keyword Engine Map phase → extract keywords per student, write to Sheet
  3. Keyword Engine Reduce phase → produce class keyword report
  4. Grading loop   → for each student: build prompt, call LLM, write back score/feedback/status

Usage:
    python grade_longtext.py                        # full pipeline
    python grade_longtext.py --dry-run              # preview, no writes
    python grade_longtext.py --student "王小明"    # single student
    python grade_longtext.py --skip-map             # skip Map phase (keywords already in Sheet)
    python grade_longtext.py --skip-reduce          # skip Reduce phase (use existing report file)
    python grade_longtext.py --start-from "王小明" # resume from a specific student
    python grade_longtext.py --end-at "李大華"     # stop after a specific student
"""

import argparse
import os
import sys
import time

# ---------- Path setup ----------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE_DIR, ".."))

from class_config import ClassConfig

# Our engines
from docs_engine import (
    load_hw_config,
    fetch_submissions,
    populate_text,
    connect_sheet,
    LongTextSubmission,
)
from keyword_engine import run_map_phase, run_reduce_phase

# Reuse the existing model engine (with updated score clamp)
sys.path.insert(0, os.path.join(BASE_DIR, "..", "Reading"))
from model_engine import grade_student

import gspread


# ── Paths ────────────────────────────────────────────────────────
CONFIG_PATH    = os.path.join(BASE_DIR, "..", "class_config.yaml")
HW_CONFIG_PATH = os.path.join(BASE_DIR, "hw_config_longtext.yaml")


# ── Prompt Builder ───────────────────────────────────────────────

def build_grading_prompt(
    student: LongTextSubmission,
    hw_config: dict,
    class_keyword_report: str,
) -> tuple[str, str]:
    """Build system and user prompts for the final grading step.

    Loads the rubric template from prompt_file (in hw_config),
    injects {class_keyword_report} and {student_text} placeholders.

    Returns:
        (system_prompt, user_prompt)
    """
    prompt_file = hw_config.get("prompt_file", "grading_rubric.md")
    prompt_path = os.path.join(BASE_DIR, prompt_file)

    with open(prompt_path, "r", encoding="utf-8") as f:
        template = f.read()

    # Calculate word count (excluding spaces/newlines)
    word_count = len(student.plain_text.replace(" ", "").replace("\n", "")) if student.plain_text else 0

    # Fill placeholders
    filled = template.replace("{class_keyword_report}", class_keyword_report or "（無）")
    filled = filled.replace("{student_text}", student.plain_text or "（未提供）")
    filled = filled.replace("{word_count}", str(word_count))

    # The rubric markdown IS the system prompt; user prompt is minimal
    system_prompt = filled
    user_prompt = (
        f"請批改以下學生的作業（{student.name}，學號 {student.student_id}）。\n"
        f"【系統提示：本篇作業實際字數為 {word_count} 字】\n"
        "請嚴格以 JSON 格式回覆：{\"score\": <0-100>, \"feedback\": \"<中文評語>\"}"
    )
    return system_prompt, user_prompt


# ── Writeback ────────────────────────────────────────────────────

def _col_letter_to_index(letter: str) -> int:
    result = 0
    for ch in letter.upper():
        result = result * 26 + (ord(ch) - ord("A") + 1)
    return result


def write_result(
    worksheet: gspread.Worksheet,
    sub: LongTextSubmission,
    score: int,
    feedback: str,
    hw_config: dict,
) -> None:
    """Write score, feedback, and status=Completed to the Sheet row."""
    cols = hw_config["columns"]
    status_values = hw_config.get("status_values", {})
    completed_status = status_values.get("completed", "已完成")

    score_col    = _col_letter_to_index(cols["score"])
    feedback_col = _col_letter_to_index(cols["feedback"])
    status_col   = _col_letter_to_index(cols["status"])

    worksheet.update_cells([
        gspread.Cell(row=sub.row_number, col=score_col,    value=score),
        gspread.Cell(row=sub.row_number, col=feedback_col, value=feedback),
        gspread.Cell(row=sub.row_number, col=status_col,   value=completed_status),
    ], value_input_option="USER_ENTERED")


def write_error_status(
    worksheet: gspread.Worksheet,
    sub: LongTextSubmission,
    hw_config: dict,
) -> None:
    """Mark a row as 錯誤 in the status column."""
    cols = hw_config["columns"]
    status_values = hw_config.get("status_values", {})
    error_status = status_values.get("error", "錯誤")
    status_col = _col_letter_to_index(cols["status"])
    worksheet.update_cell(sub.row_number, status_col, error_status)


# ── CLI ──────────────────────────────────────────────────────────

def parse_args():
    parser = argparse.ArgumentParser(
        description="LongText Homework Grading Pipeline"
    )
    parser.add_argument("--dry-run",      action="store_true",
                        help="Preview without writing to Google Sheets")
    parser.add_argument("--student",      type=str, default=None,
                        help="Grade a specific student (partial name match)")
    parser.add_argument("--skip-map",     action="store_true",
                        help="Skip Map phase (use keywords already in Sheet)")
    parser.add_argument("--skip-reduce",  action="store_true",
                        help="Skip Reduce phase (use existing report file)")
    parser.add_argument("--start-from",  type=str, default=None,
                        help="Resume grading from this student name (exact match)")
    parser.add_argument("--end-at",      type=str, default=None,
                        help="Stop grading after this student name (exact match)")
    parser.add_argument("--hw-config",   type=str, default=HW_CONFIG_PATH,
                        help="Path to homework config YAML")
    return parser.parse_args()


# ── Main ─────────────────────────────────────────────────────────

def main():
    args = parse_args()

    # ── 1. Load Configs ──────────────────────────────────────────
    print("📂 Loading configs...")
    config = ClassConfig.load(CONFIG_PATH)
    hw_cfg = load_hw_config(args.hw_config)

    hw_name    = hw_cfg.get("homework", {}).get("name", "Unknown")
    score_range = hw_cfg.get("homework", {}).get("score_range", [0, 100])
    model_name = hw_cfg.get("model", {}).get("model_name", "gemini-2.0-flash")
    provider   = hw_cfg.get("model", {}).get("provider", "gemini")

    print(f"   Homework : {hw_name}")
    print(f"   Score    : {score_range[0]}-{score_range[1]}")
    print(f"   Model    : {model_name} ({provider})")
    print()

    # ── 2. Docs Engine: Fetch + Extract text ─────────────────────
    print("📊 Docs Engine: Fetching submissions from Google Sheet...")
    submissions = fetch_submissions(
        config, hw_cfg,
        target_student=args.student,
        pending_only=True,
    )

    if not submissions:
        print("❌ No pending submissions found.")
        if args.student:
            print(f"   (filtered by student: {args.student})")
        return

    # Handle --start-from / --end-at
    if args.start_from and not args.student:
        idx = next((i for i, s in enumerate(submissions) if s.name == args.start_from), None)
        if idx is None:
            print(f"❌ Student '{args.start_from}' not found.")
            return
        submissions = submissions[idx:]
        print(f"   ⏭  Starting from {args.start_from}. {len(submissions)} submission(s) remaining.")

    if args.end_at and not args.student:
        idx = next((i for i, s in enumerate(submissions) if s.name == args.end_at), None)
        if idx is None:
            print(f"❌ Student '{args.end_at}' not found in remaining list.")
            return
        submissions = submissions[:idx + 1]
        print(f"   🛑 Stopping at {args.end_at}. Grading {len(submissions)} submission(s).")

    print(f"   Found {len(submissions)} pending submission(s)\n")

    print("📄 Loading local markdown files...")
    populate_text(submissions, hw_cfg)
    print()

    # Connect to Sheet (for write-back)
    ws = None
    if not args.dry_run:
        ws = connect_sheet(config, hw_cfg)

    # ── 3. Keyword Engine: Map Phase ─────────────────────────────
    if not args.skip_map:
        print("🔑 Keyword Engine — Map Phase (extracting per-student keywords)...")
        run_map_phase(submissions, hw_cfg, ws, dry_run=args.dry_run)
        print()
    else:
        print("⏩ Skipping Map phase (--skip-map)\n")

    # ── 4. Keyword Engine: Reduce Phase ──────────────────────────
    class_keyword_report = ""
    report_path = os.path.join(
        BASE_DIR, hw_cfg.get("keyword_report_file", "class_keyword_report.md")
    )

    if not args.skip_reduce:
        print("🔮 Keyword Engine — Reduce Phase (building class report)...")
        class_keyword_report = run_reduce_phase(
            submissions, hw_cfg,
            output_file=report_path if not args.dry_run else None,
            dry_run=args.dry_run,
        )
        print()
    else:
        print("⏩ Skipping Reduce phase (--skip-reduce)")
        # Try loading existing report
        if os.path.exists(report_path):
            with open(report_path, "r", encoding="utf-8") as f:
                class_keyword_report = f.read()
            print(f"   📂 Loaded existing report: {report_path} ({len(class_keyword_report)} chars)\n")
        else:
            print(f"   ⚠ No existing report found at {report_path}, grading without class context.\n")

    # ── 5. Grading Loop ──────────────────────────────────────────
    print("📝 Grading Loop — calling LLM for each student...")
    valid_subs = [s for s in submissions if not s.error and s.plain_text]
    error_subs = [s for s in submissions if s.error or not s.plain_text]

    if error_subs:
        print(f"   ⚠ {len(error_subs)} submission(s) skipped due to earlier errors:")
        for s in error_subs:
            print(f"     - {s.name}: {s.error or 'no text extracted'}")
        print()

    results = []
    total = len(valid_subs)

    for i, sub in enumerate(valid_subs, 1):
        print(f"[{i}/{total}] 📝 Grading: {sub.name}（{sub.student_id}）...")

        if args.dry_run:
            preview = sub.plain_text[:150].replace("\n", " ")
            print(f"   📄 Text preview: {preview}...")
            print(f"   🔑 Keywords: {sub.keywords or '（未提取）'}")
            results.append({
                "name": sub.name, "student_id": sub.student_id,
                "score": "DRY-RUN", "feedback": "", "error": None,
            })
            continue

        # Build prompt
        system_prompt, user_prompt = build_grading_prompt(sub, hw_cfg, class_keyword_report)

        # Call LLM
        print(f"   🤖 Calling {model_name} ({provider})...")
        grade_result = grade_student(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_name=model_name,
            provider=provider,
            score_min=score_range[0],
            score_max=score_range[1],
        )

        if grade_result.error:
            print(f"   ❌ Error: {grade_result.error}")
            if ws:
                write_error_status(ws, sub, hw_cfg)
        else:
            print(f"   ✅ Score: {grade_result.score}/{score_range[1]}")
            print(f"   💬 {grade_result.feedback[:80]}...")
            if ws:
                write_result(ws, sub, grade_result.score, grade_result.feedback, hw_cfg)
                print(f"   💾 Written to Sheet (row {sub.row_number})")

        results.append({
            "name": sub.name,
            "student_id": sub.student_id,
            "score": grade_result.score,
            "feedback": grade_result.feedback,
            "error": grade_result.error,
        })

        # Rate-limit buffer
        if i < total:
            delay = 5.0 if provider == "gemini" else 0.5
            time.sleep(delay)

    # ── 6. Summary ───────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("📊 Grading Summary")
    print("=" * 60)
    print(f"{'Name':<12} {'ID':<12} {'Score':<7} Preview")
    print("-" * 60)

    scores = []
    errors = []
    for r in results:
        score_str = str(r["score"]) if r["score"] is not None else "ERR"
        fb_preview = (r.get("feedback") or "")[:35]
        print(f"{r['name']:<12} {r['student_id']:<12} {score_str:<7} {fb_preview}")
        if isinstance(r["score"], int):
            scores.append(r["score"])
        if r.get("error"):
            errors.append(r)

    if scores:
        avg = sum(scores) / len(scores)
        print("-" * 60)
        print(f"Average: {avg:.1f}/{score_range[1]}  ({len(scores)} students graded)")

    if errors:
        print(f"\n⚠️  {len(errors)} error(s):")
        for r in errors:
            print(f"   - {r['name']}: {r['error']}")
    print()

    if args.dry_run:
        print("🔍 DRY RUN complete — nothing was written to Google Sheets.")


if __name__ == "__main__":
    main()
