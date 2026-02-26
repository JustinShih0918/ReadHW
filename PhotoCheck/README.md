# PhotoCheck — Homework Photo Verification Pipeline

Automatically verify student-submitted event selfies using YOLOv8. Detects faces and event-related objects, marks each student as **PASS** / **FAIL** / **MISSING**, and generates reports for quick human review.

## Quick Start

### 1. Install dependencies

```bash
cd PhotoCheck
pip install -r requirements.txt
```

### 2. Prepare student list

Edit `student_list.csv` with your student roster:

```csv
student_id,student_name
112345678,王小明
112345679,李小華
```

### 3. Collect photos

Students upload photos named `{StudentID}_{StudentName}_{EventName}.jpg` into `PhotoCheck/photos/`.

Example: `112345678_王小明_校園導覽.jpg`

### 4. Configure

Edit `config.yaml` — key fields:

```yaml
homework_name: "Event_Selfie_HW1"
event_name: "校園導覽"

# ALL must be detected to PASS
essential_classes: ["face", "person"]

# Informational only, logged but don't affect pass/fail
target_classes: ["chair", "dining table", "tv"]
```

### 5. Run

```bash
bash run.sh              # normal run
bash run.sh --dry-run    # check file matching only (no detection)
bash run.sh --config other_hw.yaml  # use a different config
```

### 6. Review results

- `results/<homework_name>_results.csv` — full report with per-student status
- `results/review/` — only FAIL/ERROR cases with annotated images for quick human check
- `results/annotated/` — all images with detection boxes drawn

## Project Structure

```
PhotoCheck/
├── config.yaml          # all configurable settings
├── student_list.csv     # student roster (student_id, student_name)
├── detector.py          # YOLO face + object detection
├── pipeline.py          # main orchestration
├── reporter.py          # CSV report + review folder generation
├── requirements.txt     # Python dependencies
├── run.sh               # entry point script
├── photos/              # student-uploaded photos (gitignored)
└── results/             # output reports + annotated images (gitignored)
```

## Device Support

| Device | Flag | Notes |
|--------|------|-------|
| Mac M1/M2 (MPS) | `device: "mps"` | Default, ~24ms/image |
| NVIDIA GPU | `device: "cuda"` | For server deployment |
| CPU | `device: "cpu"` | Fallback |
| Auto-detect | `device: "auto"` | Tries mps → cuda → cpu |

## Deploy for a New Homework

Copy `config.yaml`, change these fields:

```yaml
homework_name: "New_HW_Name"
event_name: "新活動名稱"
essential_classes: ["face", "person"]
target_classes: ["chair", "banner"]
```

## Pass/Fail Logic

- **PASS**: All `essential_classes` detected (logical AND)
- **FAIL**: Any `essential_class` missing — saved to `results/review/` for human review
- **MISSING**: No photo file found matching the student
