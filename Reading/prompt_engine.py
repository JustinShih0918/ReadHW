"""
prompt_engine.py — Prompt Engine for the Reading Homework Grading Pipeline.

Responsibilities:
  - Provide a default grading prompt for the assignment
  - Support loading custom prompts from file
  - Merge student markdown into the prompt
  - Return the final prompt string ready for LLM
"""

import os
from typing import Optional

import yaml

# ── Default Prompt ──────────────────────────────────────────────

DEFAULT_SYSTEM_PROMPT = """你是一位歷史課助教，正在批改學生的「歷史那一秒」作業。

這份作業要求學生選擇明清以降（含明清）的中國史或台灣史事件，
挑選一個精確的「那一秒」瞬間，並用感官細節去描繪那個場景。

請根據以下標準進行評分（1-5 分）：

### 評分標準
1. **歷史準確性**（事件、時間、地點是否符合史實）
2. **場景描繪能力**（身體感受、視覺焦點、光影色調是否有細節，能讓人有畫面感）
3. **歷史錯誤檢核**（學生是否提供了可信的歷史細節來證明這是歷史時期）
4. **選擇動機與意義反思**（是否能表達為什麼選擇這一秒、代表什麼意義）
5. **整體投入程度**（整體文字品質、用心程度、是否有查閱資料的痕跡）

### 分數說明
- 5 分：非常優秀，細節豐富且準確，有獨到見解
- 4 分：良好，大部分細節準確，有一定程度的場景描繪
- 3 分：合格，基本完成作業要求，但描繪較為表面
- 2 分：不足，多處缺漏或錯誤，描繪缺乏細節
- 1 分：極不完整，幾乎未完成或內容與要求無關

### 輸出格式
請嚴格以 JSON 格式回覆，不要包含其他文字：
```json
{
  "score": <1-5 的整數>,
  "feedback": "<繁體中文評語，50-100字，具體指出優缺點>"
}
```"""

DEFAULT_USER_PROMPT_TEMPLATE = """請批改以下學生的作業：

{student_markdown}

請根據評分標準給出 1-5 分的分數和繁體中文評語。
嚴格以 JSON 格式回覆。"""


def load_prompt_from_file(filepath: str) -> str:
    """Load a custom prompt template from a text file."""
    with open(filepath, "r", encoding="utf-8") as f:
        return f.read().strip()


def build_prompt(
    student_markdown: str,
    hw_config: dict,
    custom_prompt: Optional[str] = None,
) -> tuple[str, str]:
    """Build the system prompt and user prompt for LLM grading.

    Args:
        student_markdown: The formatted markdown of the student's answers.
        hw_config: The homework config dict.
        custom_prompt: Optional custom system prompt override.

    Returns:
        Tuple of (system_prompt, user_prompt).
    """
    # System prompt
    if custom_prompt:
        system_prompt = custom_prompt
    else:
        prompt_file = hw_config.get("prompt_file")
        if prompt_file:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            system_prompt = load_prompt_from_file(os.path.join(base_dir, prompt_file))
        else:
            system_prompt = DEFAULT_SYSTEM_PROMPT

    # User prompt
    user_prompt = DEFAULT_USER_PROMPT_TEMPLATE.format(
        student_markdown=student_markdown,
    )

    return system_prompt, user_prompt


def get_prompt_preview(hw_config: dict) -> str:
    """Return a preview of the prompt that will be used (for dry-run)."""
    prompt_file = hw_config.get("prompt_file")
    if prompt_file:
        return f"[Custom prompt from: {prompt_file}]"
    else:
        return DEFAULT_SYSTEM_PROMPT


# ── CLI test ────────────────────────────────────────────────────
if __name__ == "__main__":
    sample_md = """## 學生：王小明（110021118）— 數學系
    
### 你選擇的歷史事件
鴉片戰爭

### 特定的「那一秒」是什麼時候
1839年6月3日正午，林則徐在虎門銷煙的第一把火點燃的瞬間
"""
    sys_p, user_p = build_prompt(sample_md, {})
    print("=== SYSTEM PROMPT ===")
    print(sys_p[:200], "...")
    print("\n=== USER PROMPT ===")
    print(user_p)
