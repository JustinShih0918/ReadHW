import os
import json
import pdfplumber
import gspread
from openai import OpenAI
from google.oauth2.service_account import Credentials

# ========= 設定 =========
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
SERVICE_ACCOUNT_FILE = "history-score-20ed744e1921.json"
PDF_FOLDER = "HW"

SPREADSHEET_NAME = "分組與計分"   # Google Sheet 名稱
WORKSHEET_NAME = "one"            # 子表名稱

START_ROW = 2   # 從第幾行開始寫，假設第 1 行是標題
MODEL_NAME = "gpt-4o-mini"
# ========================

# 初始化 OpenAI
client = OpenAI(api_key=OPENAI_API_KEY)

# 初始化 Google Sheets
SCOPES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/spreadsheets"]
creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPES)
gs_client = gspread.authorize(creds)
sheet = gs_client.open(SPREADSHEET_NAME).worksheet(WORKSHEET_NAME)


# ---- Step 1: 讀取 PDF ----
def extract_text_from_pdf(pdf_path):
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            if page.extract_text():
                text += page.extract_text() + "\n"
    return text.strip()


# ---- Step 2: 丟給 GPT 評分 ----
def review_homework(text):
    prompt = f"""
    You are a teacher grading a student's homework.
    Return JSON ONLY in this format:

    {{
      "score": <0-100>,
      "feedback": "<constructive advice>"
    }}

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
    except:
        review = {"score": None, "feedback": content}

    return review


# ---- Step 3: 批改並寫入指定欄位 ----
def main():
    row = START_ROW

    for file in os.listdir(PDF_FOLDER):
        if file.endswith(".pdf"):
            pdf_path = os.path.join(PDF_FOLDER, file)
            print(f"📖 Reviewing {file} ...")

            text = extract_text_from_pdf(pdf_path)
            review = review_homework(text)

            score = review.get("score")
            feedback = review.get("feedback")

            # 分數 -> D 欄，評語 -> E 欄
            sheet.update_cell(row, 4, score)     # D = 第 4 欄
            sheet.update_cell(row, 5, feedback)  # E = 第 5 欄

            row += 1

    print("All homework reviewed and saved to Google Sheets!")


if __name__ == "__main__":
    main()
