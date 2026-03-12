"""
read_and_write.py — Read homework PDFs, grade with GPT, write to Google Sheets.

Uses ClassConfig for student list, Google Sheets connection, and column mapping.
"""

import os
import sys
import json

import pdfplumber
from openai import OpenAI

# Add project root to path for shared config
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from class_config import ClassConfig

# ========= Settings =========
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "class_config.yaml")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
PDF_FOLDER = os.path.join(os.path.dirname(__file__), "HW")
MODEL_NAME = "gpt-4o-mini"
# ============================

# Initialize OpenAI
client = OpenAI(api_key=OPENAI_API_KEY)


# ---- Step 1: Read PDF ----
def extract_text_from_pdf(pdf_path):
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            if page.extract_text():
                text += page.extract_text() + "\n"
    return text.strip()


# ---- Step 2: Grade with GPT ----
def review_homework(text):
    prompt = f"""
    You are a teacher grading a student's homework.
    Return JSON ONLY in this format:

    {{
      "score": <0-100>,
      "feedback": "<constructive advice>",
      "ai_percentage": <0-100>,
      "summary": "<brief summary>"
    }}

    The homework is about history point of view.
    Students should provide their own opinions and analysis on the war and its impact.

    Homework:
    {text}
    """

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": prompt}]
    )

    content = response.choices[0].message.content.strip()

    try:
        review = json.loads(content)
    except Exception:
        review = {"score": None, "feedback": content, "ai_percentage": None, "summary": ""}

    return review


# ---- Step 3: Grade and write to declared columns ----
def main():
    # Load shared class config
    config = ClassConfig.load(CONFIG_PATH)

    print(f"Class: {config.class_info.name} ({config.class_info.year} S{config.class_info.semester})")
    print(f"Students: {len(config.students)}")
    print(f"Spreadsheet: {config.google_sheets.spreadsheet_name}")
    print(f"Columns: {list(config.columns.keys())}")
    print()

    # Get column indices from config
    col_score = config.get_col_index("SCORE")
    col_feedback = config.get_col_index("FEEDBACK")
    col_ai_pct = config.get_col_index("AI_PERCENTAGE")
    col_summary = config.get_col_index("SUMMARY")

    print(f"Writing to columns: SCORE={config.get_col('SCORE')}, "
          f"FEEDBACK={config.get_col('FEEDBACK')}, "
          f"AI%={config.get_col('AI_PERCENTAGE')}, "
          f"SUMMARY={config.get_col('SUMMARY')}")
    print()

    # Connect to Google Sheets
    sheet = config.get_worksheet()

    row = config.google_sheets.start_row

    for file in os.listdir(PDF_FOLDER):
        if file.endswith(".pdf"):
            pdf_path = os.path.join(PDF_FOLDER, file)
            print(f"📖 Reviewing {file} ...")

            text = extract_text_from_pdf(pdf_path)
            review = review_homework(text)

            score = review.get("score")
            feedback = review.get("feedback")
            ai_pct = review.get("ai_percentage")
            summary = review.get("summary", "")

            # Write to declared columns
            sheet.update_cell(row, col_score, score)
            sheet.update_cell(row, col_feedback, feedback)
            if ai_pct is not None:
                sheet.update_cell(row, col_ai_pct, ai_pct)
            if summary:
                sheet.update_cell(row, col_summary, summary)

            print(f"   → row {row}: score={score}, AI%={ai_pct}")
            row += 1

    print("\n✅ All homework reviewed and saved to Google Sheets!")


if __name__ == "__main__":
    main()
