"""
keyword_engine.py — Map-Reduce Keyword Engine for the LongText Grading Pipeline.

Map Phase:
  - For each student, call Gemini to extract 5-10 core keywords from the essay.
  - Write keywords back to the control Sheet immediately (incremental).

Reduce Phase:
  - Aggregate all students' keywords into one list.
  - Call Gemini to deduplicate, cluster, and produce a class keyword report.
  - Save report to a markdown file for instructor reference.
"""

import json
import os
import time
import sys
from typing import Optional

import gspread

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# ── Prompts ──────────────────────────────────────────────────────

MAP_SYSTEM_PROMPT = """你是一位資深助教。你的任務是從學生的作業中抽取關鍵概念。
請只輸出一個合法的 JSON 陣列，包含 5 到 10 個關鍵字或核心概念（名詞或短語）。
不需要評分或評價，只要列出關鍵字。

輸出格式（純 JSON，不要加 markdown）：
["關鍵字1", "關鍵字2", "關鍵字3", ...]"""

MAP_USER_TEMPLATE = """請閱讀以下學生的作業並抽取關鍵字：

{student_text}

請只以 JSON 陣列格式回覆，不要有任何其他文字。"""


REDUCE_SYSTEM_PROMPT = """你是一位資深教授。你將收到這堂課所有學生提到的關鍵字總表。
請進行以下工作：
1. 歸納與去重（Deduplication）：合併語意相近的詞
2. 分類（Clustering）：將關鍵字歸入 3-6 個主題群
3. 指出哪些概念是大多數同學都有提到的（「共有概念」）
4. 指出哪些是較少人注意到的獨特概念（「稀有概念」）
5. 給老師一份簡短的班級學習分析（100-200字）

請以結構化 Markdown 格式輸出報告，使用繁體中文。"""

REDUCE_USER_TEMPLATE = """以下是這次班級作業中，所有學生提到的關鍵字總表（共 {n_keywords} 個，來自 {n_students} 位學生）：

{keywords_list}

請產出班級關鍵字總集報告。"""


# ── Gemini Caller ────────────────────────────────────────────────

def _call_gemini(
    system_prompt: str,
    user_prompt: str,
    model_name: str,
    provider: str,
    max_retries: int = 5,
    retry_delay: float = 3.0,
) -> tuple[str, Optional[str]]:
    """Call Gemini (or gemini_cli) and return (raw_text, error)."""
    for attempt in range(max_retries):
        try:
            if provider == "gemini_cli":
                import subprocess
                full_prompt = f"{system_prompt}\n\n{user_prompt}"
                cmd = ["gemini", "-p", full_prompt, "-m", model_name, "--raw-output"]
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(f"gemini cli failed: {res.stderr}")
                raw = res.stdout.strip()

            elif provider == "gemini":
                from google import genai
                from google.genai import types
                gemini_key = os.environ.get("GEMINI_API_KEY", "")
                if gemini_key == "":
                    gemini_key = None # Let genai fallback to ADC
                client = genai.Client(api_key=gemini_key)
                response = client.models.generate_content(
                    model=model_name,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.3,
                    ),
                )
                raw = response.text.strip()

            else:
                return "", f"Unsupported provider for keyword engine: {provider}"

            # Strip markdown code fences if present
            for fence in ("```json", "```"):
                if raw.startswith(fence):
                    raw = raw[len(fence):]
            if raw.endswith("```"):
                raw = raw[:-3]
            return raw.strip(), None

        except Exception as e:
            err_msg = str(e)
            if "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg:
                print(f"  ⚠ Rate limit (attempt {attempt + 1}), waiting 60s...")
                time.sleep(60)
            elif attempt < max_retries - 1:
                print(f"  ⚠ Error (attempt {attempt + 1}): {e}, retrying...")
                time.sleep(retry_delay)
            else:
                return "", str(e)
    return "", "All retries exhausted"


# ── Column Utility ───────────────────────────────────────────────

def _col_letter_to_index(letter: str) -> int:
    result = 0
    for ch in letter.upper():
        result = result * 26 + (ord(ch) - ord("A") + 1)
    return result


# ── Map Phase ────────────────────────────────────────────────────

def run_map_phase(
    submissions: list,   # list[LongTextSubmission]
    hw_config: dict,
    worksheet: gspread.Worksheet,
    dry_run: bool = False,
) -> None:
    """Extract keywords for each student and write to Sheet.

    Modifies submission.keywords in-place.
    Writes incrementally to the Sheet after each student.

    Args:
        submissions:  List of LongTextSubmission with plain_text populated.
        hw_config:    Loaded hw config dict.
        worksheet:    gspread Worksheet (control console).
        dry_run:      If True, print keywords but don't write to Sheet.
    """
    model_cfg = hw_config.get("model", {})
    provider  = model_cfg.get("provider", "gemini")
    model_name = model_cfg.get("model_name", "gemini-2.0-flash")
    kw_col    = _col_letter_to_index(hw_config["columns"]["keywords"])

    total = len(submissions)
    for i, sub in enumerate(submissions, 1):
        if sub.error or not sub.plain_text:
            print(f"  [{i}/{total}] ⚠ Skipping {sub.name} (no text)")
            continue

        print(f"  [{i}/{total}] 🔑 Extracting keywords: {sub.name}...")
        user_prompt = MAP_USER_TEMPLATE.format(student_text=sub.plain_text)
        raw, err = _call_gemini(MAP_SYSTEM_PROMPT, user_prompt, model_name, provider)

        if err:
            print(f"    ❌ Error: {err}")
            sub.error = f"Keyword extraction failed: {err}"
            continue

        # Parse JSON array
        try:
            keywords_list = json.loads(raw)
            if not isinstance(keywords_list, list):
                raise ValueError("Expected a JSON array")
            keywords_str = "、".join(str(k).strip() for k in keywords_list)
        except (json.JSONDecodeError, ValueError) as e:
            # Fallback: treat the raw text as a comma-separated list
            keywords_str = raw.replace("\n", "、").strip()
            print(f"    ⚠ JSON parse failed, using raw text: {e}")

        sub.keywords = keywords_str
        print(f"    ✅ Keywords: {keywords_str[:80]}")

        # Write back to Sheet
        if not dry_run:
            worksheet.update_cell(sub.row_number, kw_col, keywords_str)

        # Rate-limit buffer between calls
        if i < total:
            delay = 5.0 if provider == "gemini_cli" else 2.0
            time.sleep(delay)


# ── Reduce Phase ─────────────────────────────────────────────────

def run_reduce_phase(
    submissions: list,   # list[LongTextSubmission] with .keywords populated
    hw_config: dict,
    output_file: Optional[str] = None,
    dry_run: bool = False,
) -> str:
    """Aggregate all keywords and produce a class keyword report.

    Args:
        submissions:  List of submissions (keywords field must be populated).
        hw_config:    Loaded hw config dict.
        output_file:  File path to save the report markdown. If None, uses
                      keyword_report_file from hw_config.
        dry_run:      If True, print report but don't write file.

    Returns:
        The class keyword report as a markdown string.
    """
    model_cfg  = hw_config.get("model", {})
    provider   = model_cfg.get("provider", "gemini")
    model_name = model_cfg.get("model_name", "gemini-2.0-flash")

    # Collect all keywords (skip students with no keywords)
    all_keywords = []
    student_count = 0
    for sub in submissions:
        if sub.keywords:
            kws = [k.strip() for k in sub.keywords.replace("、", ",").split(",") if k.strip()]
            all_keywords.extend(kws)
            student_count += 1

    if not all_keywords:
        return "（無關鍵字資料可供彙整）"

    keywords_list_str = "\n".join(f"- {kw}" for kw in all_keywords)
    user_prompt = REDUCE_USER_TEMPLATE.format(
        n_keywords=len(all_keywords),
        n_students=student_count,
        keywords_list=keywords_list_str,
    )

    print(f"\n🔮 Reduce phase: {len(all_keywords)} keywords from {student_count} students → calling Gemini...")
    raw, err = _call_gemini(REDUCE_SYSTEM_PROMPT, user_prompt, model_name, provider)

    if err:
        report = f"# 班級關鍵字總集報告\n\n❌ 生成失敗: {err}\n"
    else:
        report = f"# 班級關鍵字總集報告\n\n{raw}\n"

    print(f"  ✅ Report generated ({len(report)} chars)")

    # Save to file
    if not dry_run:
        if output_file is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            report_filename = hw_config.get("keyword_report_file", "class_keyword_report.md")
            output_file = os.path.join(base_dir, report_filename)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"  💾 Report saved to: {output_file}")

    return report


# ── CLI test ─────────────────────────────────────────────────────

if __name__ == "__main__":
    """Quick test: read Sheet, fetch texts, run map phase (dry-run)."""
    import argparse

    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    CONFIG_PATH = os.path.join(BASE_DIR, "..", "class_config.yaml")
    HW_CONFIG_PATH = os.path.join(BASE_DIR, "hw_config_longtext.yaml")

    parser = argparse.ArgumentParser(description="Test keyword_engine standalone")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--student", type=str, default=None)
    args = parser.parse_args()

    from class_config import ClassConfig
    from docs_engine import load_hw_config, fetch_submissions, populate_text, connect_sheet

    config = ClassConfig.load(CONFIG_PATH)
    hw_cfg = load_hw_config(HW_CONFIG_PATH)

    print("📊 Fetching submissions...")
    subs = fetch_submissions(config, hw_cfg, target_student=args.student)
    print(f"   {len(subs)} submissions\n")

    print("📄 Loading local markdown files...")
    populate_text(subs, hw_cfg)

    ws = connect_sheet(config, hw_cfg) if not args.dry_run else None

    print("\n🔑 Running Map phase...")
    run_map_phase(subs, hw_cfg, ws, dry_run=args.dry_run)

    print("\n🔮 Running Reduce phase...")
    report = run_reduce_phase(subs, hw_cfg, dry_run=args.dry_run)
    print("\n=== Report Preview ===")
    print(report[:500])
