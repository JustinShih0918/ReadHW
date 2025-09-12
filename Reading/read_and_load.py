import os
import pdfplumber
from openai import OpenAI
import requests

# 設定 OpenAI API
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
APPS_SCRIPT_URL = os.environ.get("APPS_SCRIPT_URL")
if APPS_SCRIPT_URL is None:
    # Default value from run.sh
    APPS_SCRIPT_URL = "https://script.google.com/a/macros/gapp.nthu.edu.tw/s/AKfycbyZqPt6H_NK50tc7p5U9CA0PpEb1Vtf1WGWSMuZc3qqjBxbPLe_C-uGsM0Vu-3jtCH_0Q/exec"
    print(f"Using default APPS_SCRIPT_URL: {APPS_SCRIPT_URL}")

# 分組對應表（第1組 → one，第2組 → two … 第19組 → nineteen）
group_map = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
    11: "eleven",
    12: "twelve",
    13: "thirteen",
    14: "fourteen",
    15: "fifteen",
    16: "sixteen",
    17: "seventeen",
    18: "eighteen",
    19: "nineteen"
}

# 抽取 PDF 文字
def extract_text_from_pdf(pdf_path):
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            if page.extract_text():
                text += page.extract_text() + "\n"
    return text

# 改作業（呼叫 OpenAI）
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

# 主程式
pdf_folder = "../HW/"  # 學生作業資料夾

for file in os.listdir(pdf_folder):
    if file.endswith(".pdf"):
        # 抽取 PDF 內容
        text = extract_text_from_pdf(os.path.join(pdf_folder, file))

        # 改作業
        review = review_homework(text)

        # 假設分組資訊可以從檔名判斷（例如 "group1_xxx.pdf"）
        # 你可以改成從別的地方讀分組
        try:
            group_num = int(file.split("_")[0].replace("group", ""))  # e.g. group1_abc.pdf → 1
        except:
            group_num = 1  # 預設丟到第一組

        sheet_name = group_map.get(group_num, "one")

        # POST 到 Google Sheet
        payload = {
            "student_file": file,
            "group": group_num,
            "review": review,
            "sheet": sheet_name
        }

        r = requests.post(APPS_SCRIPT_URL, json=payload)
        print(f"{file} → {sheet_name} → {r.text}")
