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
            "missing_elements": ", ".join(r.get("missing_elements") or []),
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

    # -- Breakdown by missing element --
    fail_results = [r for r in results if r["status"] == "FAIL"]
    if fail_results:
        from collections import Counter
        element_counter: Counter = Counter()
        for r in fail_results:
            for elem in (r.get("missing_elements") or []):
                element_counter[elem] += 1
        print("-" * 50)
        print("  FAIL breakdown by missing element:")
        for elem, count in sorted(element_counter.items()):
            print(f"    missing {elem:20s}: {count}")

    print("=" * 50)
    print()

    return summary


def generate_review_report(results: list, output_dir: str) -> str:
    """Create a review folder containing only FAIL cases with annotated images.

    Cases are grouped into subfolders by which element(s) are missing so the
    teacher can handle each failure category separately:
      review/missing_face/          — no face detected
      review/missing_venue_context/ — face OK but no screen/person visible
      review/missing_<a>+<b>/       — multiple elements missing
      review/ERROR/                 — detection errors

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

    # Group by missing elements → subfolder name
    def _group_key(r: dict) -> str:
        elems = sorted(r.get("missing_elements") or ["unknown"])
        return "missing_" + "+".join(elems)

    groups: dict[str, list] = {}
    for r in fail_results:
        key = _group_key(r)
        groups.setdefault(key, []).append(r)

    all_fail_results = fail_results  # keep for global summary

    for group_name, group_results in sorted(groups.items()):
        group_dir = os.path.join(review_dir, group_name)
        os.makedirs(group_dir, exist_ok=True)

        for r in group_results:
            annotated = r.get("annotated_image_path")
            if annotated and os.path.exists(annotated):
                shutil.copy2(annotated, os.path.join(group_dir, os.path.basename(annotated)))

            original = r.get("photo_file")
            if original and os.path.exists(original):
                shutil.copy2(original, os.path.join(group_dir, f"original_{os.path.basename(original)}"))

        # Per-group summary file
        group_summary_path = os.path.join(group_dir, "summary.txt")
        with open(group_summary_path, "w", encoding="utf-8") as f:
            f.write(f"Group: {group_name}\n")
            f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
            f.write(f"Count: {len(group_results)}\n")
            f.write("=" * 60 + "\n\n")
            for r in group_results:
                f.write(f"Student: {r['student_id']} — {r['student_name']}\n")
                f.write(f"Status:  {r['status']}\n")
                missing = r.get("missing_elements") or []
                if missing:
                    f.write(f"Missing: {', '.join(missing)}\n")
                if r.get("essential_check"):
                    for k, v in r["essential_check"].items():
                        f.write(f"  essential/{k}: {'Found' if v else 'NOT FOUND'}\n")
                if r.get("context_check"):
                    for k, v in r["context_check"].items():
                        f.write(f"  context/{k}:  {'Found' if v else 'NOT FOUND'}\n")
                if r.get("details"):
                    f.write(f"Details: {r['details']}\n")
                f.write("-" * 40 + "\n")

    # Top-level index listing all groups
    index_path = os.path.join(review_dir, "review_summary.txt")
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(f"FAIL Cases for Human Review\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
        f.write(f"Total FAIL/ERROR: {len(all_fail_results)}\n")
        f.write("=" * 60 + "\n\n")
        for group_name, group_results in sorted(groups.items()):
            f.write(f"[{group_name}]  ({len(group_results)} cases)\n")
            for r in group_results:
                f.write(f"  {r['student_id']}  {r['student_name']}\n")
            f.write("\n")

    group_list = ", ".join(f"{name}({len(g)})" for name, g in sorted(groups.items()))
    print(f"[INFO] Review folder: {review_dir}  [{group_list}]")
    return review_dir
