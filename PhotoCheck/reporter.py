"""
reporter.py — Result aggregation and reporting for photo verification.

Generates:
  - Detailed CSV report with per-student results
  - Summary statistics printed to console
  - Review folder with FAIL cases + annotated images for human review
"""

import os
import shutil
from datetime import datetime

import pandas as pd


def generate_csv_report(results: list, output_path: str) -> str:
    """Generate a detailed CSV report.

    Args:
        results: List of dicts, each containing:
            - student_id, student_name, status, essential_check,
              faces_detected, objects_detected, details, photo_file
        output_path: Path to save the CSV file.

    Returns:
        Absolute path to the saved CSV.
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    rows = []
    for r in results:
        essential_str = ""
        if r.get("essential_check"):
            essential_str = " | ".join(
                f"{k}: {'✅' if v else '❌'}" for k, v in r["essential_check"].items()
            )

        objects_str = ""
        if r.get("objects_detected"):
            objects_str = " | ".join(
                f"{k}: {v}" for k, v in r["objects_detected"].items()
            )

        rows.append({
            "student_id": r["student_id"],
            "student_name": r["student_name"],
            "status": r["status"],
            "essential_check": essential_str,
            "faces_detected": r.get("faces_detected", 0),
            "objects_detected": objects_str,
            "details": r.get("details", ""),
            "photo_file": r.get("photo_file", ""),
        })

    df = pd.DataFrame(rows)
    df.to_csv(output_path, index=False, encoding="utf-8-sig")
    print(f"[INFO] CSV report saved: {output_path}")
    return os.path.abspath(output_path)


def generate_summary(results: list) -> dict:
    """Print and return summary statistics.

    Args:
        results: List of result dicts.

    Returns:
        dict with counts: total, pass, fail, missing, error
    """
    total = len(results)
    pass_count = sum(1 for r in results if r["status"] == "PASS")
    fail_count = sum(1 for r in results if r["status"] == "FAIL")
    missing_count = sum(1 for r in results if r["status"] == "MISSING")
    error_count = sum(1 for r in results if r["status"] == "ERROR")

    summary = {
        "total": total,
        "pass": pass_count,
        "fail": fail_count,
        "missing": missing_count,
        "error": error_count,
    }

    print()
    print("=" * 50)
    print(f"  VERIFICATION SUMMARY")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 50)
    print(f"  Total   : {total}")
    print(f"  PASS    : {pass_count}")
    print(f"  FAIL    : {fail_count}")
    print(f"  MISSING : {missing_count}")
    if error_count > 0:
        print(f"  ERROR   : {error_count}")
    print("-" * 50)
    print(f"  Pass rate: {pass_count / total * 100:.1f}%" if total > 0 else "  No students.")
    print("=" * 50)
    print()

    return summary


def generate_review_report(results: list, output_dir: str) -> str:
    """Create a review folder containing only FAIL cases with annotated images.

    This folder is designed for quick human review — the teacher only needs
    to look at photos that failed automated verification.

    Args:
        results: List of result dicts.
        output_dir: Directory to create the review folder in.

    Returns:
        Path to the review folder.
    """
    review_dir = os.path.join(output_dir, "review")
    os.makedirs(review_dir, exist_ok=True)

    fail_results = [r for r in results if r["status"] in ("FAIL", "ERROR")]

    if not fail_results:
        print("[INFO] No FAIL cases -- nothing to review.")
        return review_dir

    # Copy annotated images for failed students
    for r in fail_results:
        annotated = r.get("annotated_image_path")
        if annotated and os.path.exists(annotated):
            dest = os.path.join(review_dir, os.path.basename(annotated))
            shutil.copy2(annotated, dest)

        # Also copy the original photo for reference
        original = r.get("photo_file")
        if original and os.path.exists(original):
            dest = os.path.join(review_dir, f"original_{os.path.basename(original)}")
            shutil.copy2(original, dest)

    # Write a simple text summary of fail cases
    summary_path = os.path.join(review_dir, "review_summary.txt")
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write(f"FAIL Cases for Human Review\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
        f.write(f"Total FAIL/ERROR: {len(fail_results)}\n")
        f.write("=" * 60 + "\n\n")

        for r in fail_results:
            f.write(f"Student: {r['student_id']} — {r['student_name']}\n")
            f.write(f"Status:  {r['status']}\n")
            if r.get("essential_check"):
                for k, v in r["essential_check"].items():
                    f.write(f"  {k}: {'Found' if v else 'NOT FOUND'}\n")
            if r.get("details"):
                f.write(f"Details: {r['details']}\n")
            f.write("-" * 40 + "\n")

    print(f"[INFO] Review folder created: {review_dir} ({len(fail_results)} cases)")
    return review_dir
