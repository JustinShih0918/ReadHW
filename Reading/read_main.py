import os
import pdfplumber
from openai import OpenAI
import pandas as pd
client = OpenAI(api_key=os.environ.get('OPENAI_API_KEY'))

def extract_text_from_pdf(pdf_path):
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text += page.extract_text() + "\n"
    return text


def review_homework(text):
    prompt = f"""
    You are a teacher reviewing a student's homework.
    Please provide:
    1. A score (0-100).
    2. Constructive feedback about the work.
    3. give a % that how much the ai involves in the writing.
    given a brief summary of the student's works, too.

    this homework is about history point of view, student should be able to provide their own oppinions and analysis to the war and its impact.

    Homework:
    {text}
    """

    response = client.chat.completions.create(
        model="gpt-4o-mini",  
        messages=[{"role": "user", "content": prompt}]
    )
    
    return response.choices[0].message.content

results = []

pdf_folder = "../HW/"
for file in os.listdir(pdf_folder):
    if file.endswith(".pdf"):
        text = extract_text_from_pdf(os.path.join(pdf_folder, file))
        print(text)
        review = review_homework(text)
        
        results.append({"student_file": file, "review": review})

# Save as Excel/CSV
df = pd.DataFrame(results)
df.to_csv("homework_reviews.csv", index=False)
