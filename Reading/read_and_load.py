"""
read_and_load.py — Read homework PDFs, grade with GPT, POST to Google Apps Script.

Uses ClassConfig for student list and group mapping.
Falls back to Apps Script URL from config (instead of hardcoding).
"""

import os
import sys

import pdfplumber
import requests
from openai import OpenAI

# Add project root to path for shared config
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from class_config import ClassConfig

# ========= Settings =========
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "class_config.yaml")
PDF_FOLDER = os.path.join(os.path.dirname(__file__), "HW")
# ============================

# Initialize OpenAI
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))


# Extract PDF text
def extract_text_from_pdf(pdf_path):
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            if page.extract_text():
                text += page.extract_text() + "\n"
    return text


# Grade homework via OpenAI
def review_homework(text):
    prompt = f"""
    You are a teacher reviewing a student's homework.
    Please provide:
    1. A score (0-100).
    2. Constructive feedback about the work.
    3. Give a % estimation of AI involvement in the writing.
    4. A brief summary of the student's work.

    The homework is about history point of view.
    Students should provide their own opinions and analysis on the war and its impact.

    Homework:
    {text}
    """

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}]
    )

    return response.choices[0].message.content


# Main
def main():
    config = ClassConfig.load(CONFIG_PATH)

    apps_script_url = (
        config.google_sheets.apps_script_url
        or os.environ.get("APPS_SCRIPT_URL", "")
    )

    if not apps_script_url:
        print("[ERROR] No Apps Script URL configured. "
              "Set it in class_config.yaml or APPS_SCRIPT_URL env var.")
        sys.exit(1)

    print(f"Class: {config.class_info.name}")
    print(f"Students: {len(config.students)}")
    print(f"Apps Script URL: {apps_script_url[:60]}...")
    print()

    for file in os.listdir(PDF_FOLDER):
        if file.endswith(".pdf"):
            text = extract_text_from_pdf(os.path.join(PDF_FOLDER, file))
            review = review_homework(text)

            # Determine group from filename (e.g., group1_xxx.pdf → 1)
            try:
                group_num = int(file.split("_")[0].replace("group", ""))
            except Exception:
                group_num = 1

            sheet_name = config.group_name(group_num)

            payload = {
                "student_file": file,
                "group": group_num,
                "review": review,
                "sheet": sheet_name,
            }

            r = requests.post(apps_script_url, json=payload)
            print(f"{file} → {sheet_name} → {r.text}")


if __name__ == "__main__":
    main()
