"""
grade.py — Main Pipeline Orchestrator for the Reading Homework Grading System.

Orchestrates the 4-engine pipeline:
  1. Data Engine    → fetch student submissions from Google Sheets
  2. Prompt Engine  → build grading prompts
  3. Model Engine   → send to LLM, get scores + feedback
  4. Write Back     → write results back to Google Sheets

Usage:
    python grade.py                          # full pipeline
    python grade.py --dry-run                # preview only, no writeback
    python grade.py --student "王小明"       # grade single student
    python grade.py --dry-run --student "X"  # preview single student
"""

import argparse
import os
import sys
import time

# Add project root to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from class_config import ClassConfig

from data_engine import load_hw_config, fetch_submissions, connect_sheet
from prompt_engine import build_prompt, get_prompt_preview
from model_engine import grade_student
from writeback_engine import write_results, print_summary


# ── Paths ───────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "..", "class_config.yaml")
HW_CONFIG_PATH = os.path.join(BASE_DIR, "hw_config.yaml")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Reading Homework Grading Pipeline"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview results without writing to Google Sheets",
    )
    parser.add_argument(
        "--student",
        type=str,
        default=None,
        help="Grade a specific student by name (partial match)",
    )
    parser.add_argument(
        "--hw-config",
        type=str,
        default=HW_CONFIG_PATH,
        help="Path to homework config YAML",
    )
    parser.add_argument(
        "--preview-prompt",
        action="store_true",
        help="Print the grading prompt and exit",
    )
    parser.add_argument(
        "--start-from",
        type=str,
        default=None,
        help="Resume grading starting exactly from this student name",
    )
    parser.add_argument(
        "--end-at",
        type=str,
        default=None,
        help="Stop grading after exactly this student name",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    # ── 1. Load Configs ─────────────────────────────────────────
    print("📂 Loading configs...")
    config = ClassConfig.load(CONFIG_PATH)
    hw_cfg = load_hw_config(args.hw_config)

    hw_name = hw_cfg.get("homework", {}).get("name", "Unknown")
    score_range = hw_cfg.get("homework", {}).get("score_range", [1, 5])
    model_name = hw_cfg.get("model", {}).get("model_name", "gpt-4o-mini")

    print(f"   Homework: {hw_name}")
    print(f"   Score range: {score_range[0]}-{score_range[1]}")
    print(f"   Model: {model_name}")
    print()

    # Preview prompt mode
    if args.preview_prompt:
        print("=== GRADING PROMPT PREVIEW ===")
        print(get_prompt_preview(hw_cfg))
        return

    # ── 2. Data Engine: Fetch Submissions ───────────────────────
    print("📊 Data Engine: Fetching submissions from Google Sheets...")
    submissions = fetch_submissions(config, hw_cfg, target_student=args.student)

    if not submissions:
        print("❌ No submissions found!")
        if args.student:
            print(f"   (filtered by student: {args.student})")
        return

    # Handle --start-from logic
    if args.start_from and not args.student:
        start_idx = 0
        for i, sub in enumerate(submissions):
            if sub.name == args.start_from:
                start_idx = i
                break
        else:
            print(f"❌ Could not find student '{args.start_from}' in the submissions.")
            return
        submissions = submissions[start_idx:]
        print(f"   ⏭  Skipping to {args.start_from}. Remaining: {len(submissions)} submission(s)")

    # Handle --end-at logic
    if args.end_at and not args.student:
        end_idx = len(submissions)
        for i, sub in enumerate(submissions):
            if sub.name == args.end_at:
                end_idx = i + 1
                break
        else:
            print(f"❌ Could not find student '{args.end_at}' in the remaining submissions.")
            return
        submissions = submissions[:end_idx]
        print(f"   🛑 Stopping at {args.end_at}. Grading {len(submissions)} submission(s) in this run.")

    if not args.start_from and not args.end_at and not args.student:
        print(f"   Found {len(submissions)} submission(s)")
    print()

    # ── 3. Prompt + Model Engine: Grade Each Student ────────────
    results = []
    total = len(submissions)

    # Initialize sheet for incremental save
    ws = None
    if not args.dry_run:
        ws = connect_sheet(config, hw_cfg)

    for i, sub in enumerate(submissions, 1):
        print(f"[{i}/{total}] 📝 Grading: {sub.name}（{sub.student_id}）...")

        # Prompt Engine: build prompt
        system_prompt, user_prompt = build_prompt(sub.markdown, hw_cfg)

        if args.dry_run:
            print(f"   📄 Markdown preview:")
            for line in sub.markdown.split("\n")[:8]:
                print(f"      {line}")
            print(f"      ...")

        # Model Engine: call LLM
        print(f"   🤖 Calling {model_name} (provider: {hw_cfg.get('model', {}).get('provider', 'openai')})...")
        grade_result = grade_student(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_name=model_name,
            provider=hw_cfg.get("model", {}).get("provider", "openai"),
        )

        if grade_result.error:
            print(f"   ❌ Error: {grade_result.error}")
        else:
            print(f"   ✅ Score: {grade_result.score}/5")
            print(f"   💬 Feedback: {grade_result.feedback[:60]}...")

        current_result = {
            "row_number": sub.row_number,
            "name": sub.name,
            "student_id": sub.student_id,
            "score": grade_result.score,
            "feedback": grade_result.feedback,
            "error": grade_result.error,
        }
        results.append(current_result)

        # Incremental writeback (every 10 students)
        if ws and not grade_result.error:
            if i % 10 == 0 or i == total:
                chunk = [r for r in results[-10:] if r["error"] is None]
                if chunk:
                    # Don't print the verbose success message every time, just a small status
                    write_results(ws, hw_cfg, chunk, dry_run=False)
                    print(f"   💾 Saved progress for {len(chunk)} students to Google Sheets.")

        # Delay to avoid rate limits (Gemini free tier allows 15 RPM -> sleep 5s to be safe)
        if i < total:
            delay = 5.0 if hw_cfg.get("model", {}).get("provider") == "gemini" else 0.5
            time.sleep(delay)

    # ── 4. Summary & Final Write ────────────────────────────────
    # Filter out errored results
    valid_results = [r for r in results if r["error"] is None]

    if args.dry_run:
        write_results(None, hw_cfg, valid_results, dry_run=True)
    else:
        # We already wrote chunks, but if the total isn't exactly divisible by 10,
        # the remainder has already beㄊen handled by `i == total` above.
        print(f"\n✅ Total {len(valid_results)} students processed successfully.")

    # ── 5. Summary ──────────────────────────────────────────────
    print_summary(results)

    # Report errors
    errors = [r for r in results if r["error"] is not None]
    if errors:
        print(f"⚠️  {len(errors)} student(s) had errors:")
        for r in errors:
            print(f"   - {r['name']}: {r['error']}")


if __name__ == "__main__":
    main()
