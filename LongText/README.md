# LongText Homework Grading Pipeline

The LongText grading system is a specialized pipeline orchestrated by `grade_longtext.py`. It is designed to read student texts from Google Sheets, locate associated local Markdown (`.md`) files, extract keywords (Map phase), summarize class-wide concepts (Reduce phase), and evaluate the long-form text against a custom rubric.

## Pipeline Overview

1. **Docs Engine**: Connects to Google Sheets to find rows with pending status, and loads the corresponding local Markdown files containing the student submissions.
2. **Keyword Engine (Map Phase)**: Extracts keywords from each student's submission and writes them to the Sheet.
3. **Keyword Engine (Reduce Phase)**: Consolidates all extracted keywords into a single class-wide keyword report (`class_keyword_report.md`).
4. **Grading Loop**: Builds a prompt using the rubric, the class-wide keyword report, and the student's text. Calls the LLM (e.g., Gemini) to generate a score and feedback, then writes them back to Google Sheets.

## Data Placement

The `docs_engine.py` module automatically matches pending students in the Google Sheet with local Markdown files. 

By default, files should be organized inside the `LongText/data/` directory with the following structure:
1. **Student Folders**: You must provide a directory for each student whose name **begins with their Student ID**. 
   - Good examples: `LongText/data/111193013 (張家欣)/` or `LongText/data/112033230_陳郁翔/`.
2. **Markdown Files (`.md`)**: Inside that student's folder, there must be at least one `.md` file containing the essay.
   - Preferred filename format: `{student_id}_{student_name}.md` (e.g. `111193013_張家欣.md`).
   - If it can't find that exact name, it will automatically fall back to using the **first `.md` file** it finds in the folder.

## Usage

This module is designed to be run within the Docker container. 

```bash
# Run the full pipeline for all pending students
docker exec -it hw_grading_bot python LongText/grade_longtext.py

# Preview changes without writing data to Google Sheets
docker exec -it hw_grading_bot python LongText/grade_longtext.py --dry-run

# Grade for a specific student (partial name match is supported)
docker exec -it hw_grading_bot python LongText/grade_longtext.py --student "張君葳"

# Start from / End at specific students (exact match required)
docker exec -it hw_grading_bot python LongText/grade_longtext.py --start-from "王小明"
docker exec -it hw_grading_bot python LongText/grade_longtext.py --end-at "李大華"

# Skip Map or Reduce phases (useful if they are already completed or you want to reuse existing data)
docker exec -it hw_grading_bot python LongText/grade_longtext.py --skip-map
docker exec -it hw_grading_bot python LongText/grade_longtext.py --skip-reduce
```

## Configuration
- **Module Settings (`hw_config_longtext.yaml`)**: Defines the model to use, prompt files, formatting mappings, and the specific column setups for LongText.
