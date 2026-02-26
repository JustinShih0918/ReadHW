"""
pipeline.py — Main orchestration for the homework photo verification pipeline.

Usage:
    python3 pipeline.py                    # uses default config.yaml
    python3 pipeline.py --config my.yaml   # uses custom config
    python3 pipeline.py --dry-run          # show matching without detection
"""

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Optional

import pandas as pd
import yaml

from detector import PhotoDetector
from reporter import generate_csv_report, generate_review_report, generate_summary


def load_config(config_path: str) -> dict:
    """Load pipeline configuration from YAML."""
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    return config


def load_student_list(csv_path: str) -> pd.DataFrame:
    """Load student list CSV.

    Expected columns: student_id, student_name
    """
    df = pd.read_csv(csv_path, dtype={"student_id": str})
    required_cols = {"student_id", "student_name"}
    if not required_cols.issubset(set(df.columns)):
        raise ValueError(
            f"Student list must have columns: {required_cols}. "
            f"Found: {set(df.columns)}"
        )
    return df


def build_expected_filename(student_id: str, student_name: str,
                            config: dict) -> str:
    """Build the expected filename stem from config naming pattern.

    e.g., pattern="{student_id}_{student_name}_{event_name}"
          -> "112345678_王小明_校園導覽"
    """
    pattern = config.get("naming_pattern", "{student_id}_{student_name}_{event_name}")
    return pattern.format(
        student_id=student_id,
        student_name=student_name,
        event_name=config.get("event_name", ""),
    )


def find_student_photo(student_id: str, student_name: str,
                       config: dict) -> Optional[str]:
    """Find the student's photo in the photo directory.

    Tries exact match first, then falls back to matching by student_id prefix.
    """
    photo_dir = config["photo_dir"]
    extensions = config.get("supported_extensions", [".jpg", ".jpeg", ".png", ".heic"])
    expected_stem = build_expected_filename(student_id, student_name, config)

    # 1. Try exact match: {expected_stem}.{ext}
    for ext in extensions:
        exact_path = os.path.join(photo_dir, f"{expected_stem}{ext}")
        if os.path.exists(exact_path):
            return exact_path

    # 2. Fallback: match by student_id prefix
    if os.path.exists(photo_dir):
        for fname in os.listdir(photo_dir):
            fpath = os.path.join(photo_dir, fname)
            if not os.path.isfile(fpath):
                continue
            _, ext = os.path.splitext(fname)
            if ext.lower() not in extensions:
                continue
            # Check if filename starts with student_id
            if fname.startswith(student_id):
                return fpath

    return None


def run_pipeline(config_path: str = "config.yaml", dry_run: bool = False):
    """Run the full verification pipeline.

    Args:
        config_path: Path to the YAML config file.
        dry_run: If True, only show file matching without running detection.
    """
    # -- Load config --
    config = load_config(config_path)
    homework_name = config.get("homework_name", "Unknown")
    photo_dir = config.get("photo_dir", "photos/")
    results_dir = config.get("results_dir", "results/")
    essential_classes = config.get("essential_classes", ["face", "person"])
    target_classes = config.get("target_classes", [])

    print("="*60)
    print(f"  Homework Photo Verification Pipeline")
    print("="*60)
    print(f"  Homework      : {homework_name}")
    print(f"  Photo dir     : {photo_dir}")
    print(f"  Essential     : {essential_classes}")
    print(f"  Target (info) : {target_classes}")
    print("="*60)
    print()

    # -- Ensure directories exist --
    os.makedirs(photo_dir, exist_ok=True)
    os.makedirs(results_dir, exist_ok=True)
    annotated_dir = os.path.join(results_dir, "annotated")
    os.makedirs(annotated_dir, exist_ok=True)

    # -- Load student list --
    student_list_path = config.get("student_list", "student_list.csv")
    students = load_student_list(student_list_path)
    print(f"[INFO] Loaded {len(students)} students from {student_list_path}")

    # -- Initialize detector (skip in dry-run) --
    detector = None
    if not dry_run:
        detector = PhotoDetector(config)

    # -- Process each student --
    results = []
    total = len(students)

    for idx, row in students.iterrows():
        sid = str(row["student_id"])
        sname = str(row["student_name"])
        progress = f"[{idx + 1}/{total}]"

        # Find photo
        photo_path = find_student_photo(sid, sname, config)

        if photo_path is None:
            print(f"{progress} MISSING  {sid} {sname} -- no photo found")
            results.append({
                "student_id": sid,
                "student_name": sname,
                "status": "MISSING",
                "essential_check": None,
                "faces_detected": 0,
                "objects_detected": {},
                "details": "No photo file found",
                "photo_file": "",
                "annotated_image_path": "",
            })
            continue

        if dry_run:
            print(f"{progress} FOUND    {sid} {sname} -- {photo_path}")
            results.append({
                "student_id": sid,
                "student_name": sname,
                "status": "DRY_RUN",
                "essential_check": None,
                "faces_detected": 0,
                "objects_detected": {},
                "details": f"Photo found: {photo_path}",
                "photo_file": photo_path,
                "annotated_image_path": "",
            })
            continue

        # Run detection
        print(f"{progress} ANALYZE  {sid} {sname} -- {os.path.basename(photo_path)}")
        detection = detector.detect(
            photo_path,
            save_annotated=True,
            output_dir=annotated_dir
        )

        if detection.error:
            print(f"         ERROR: {detection.error}")
            results.append({
                "student_id": sid,
                "student_name": sname,
                "status": "ERROR",
                "essential_check": None,
                "faces_detected": 0,
                "objects_detected": {},
                "details": f"Detection error: {detection.error}",
                "photo_file": photo_path,
                "annotated_image_path": "",
            })
            continue

        # Check essential classes
        essential_result = detector.check_essential(detection, essential_classes)
        status = "PASS" if essential_result["passed"] else "FAIL"

        # Log target classes (informational)
        target_found = {
            cls: detection.objects_found.get(cls, 0) for cls in target_classes
        }

        marker = "PASS" if status == "PASS" else "FAIL"
        essential_str = ", ".join(f"{k}={'Y' if v else 'N'}" for k, v in essential_result['details'].items())
        target_str = ", ".join(f"{k}={v}" for k, v in target_found.items()) if target_found else "none"
        print(f"         -> {marker:4s} | faces={detection.faces_found} | essential: [{essential_str}] | targets: [{target_str}]")

        results.append({
            "student_id": sid,
            "student_name": sname,
            "status": status,
            "essential_check": essential_result["details"],
            "faces_detected": detection.faces_found,
            "objects_detected": detection.objects_found,
            "details": str(essential_result["details"]),
            "photo_file": photo_path,
            "annotated_image_path": detection.annotated_image_path or "",
        })

    # -- Generate reports --
    csv_path = os.path.join(results_dir, f"{homework_name}_results.csv")
    generate_csv_report(results, csv_path)
    generate_review_report(results, results_dir)
    generate_summary(results)

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Homework Photo Verification Pipeline"
    )
    parser.add_argument(
        "--config", "-c",
        default="config.yaml",
        help="Path to config YAML (default: config.yaml)"
    )
    parser.add_argument(
        "--dry-run", "-d",
        action="store_true",
        help="Only show file matching, skip detection"
    )
    args = parser.parse_args()

    run_pipeline(config_path=args.config, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
