"""
model_engine.py — Model Engine for the Reading Homework Grading Pipeline.

Responsibilities:
  - Abstract LLM interaction (OpenAI API)
  - Accept system + user prompts, call the LLM
  - Parse JSON response → GradeResult
  - Handle retries and error fallback
"""

import json
import os
import time
from dataclasses import dataclass
from typing import Optional

from openai import OpenAI
from google import genai
from google.genai import types

@dataclass
class GradeResult:
    """Result of LLM grading for one student."""
    score: Optional[int] = None
    feedback: str = ""
    raw_response: str = ""
    error: Optional[str] = None


def grade_student(
    system_prompt: str,
    user_prompt: str,
    model_name: str = "gpt-4o-mini",
    provider: str = "openai",
    max_retries: int = 10,
    retry_delay: float = 2.0,
    score_min: int = 1,
    score_max: int = 5,
) -> GradeResult:
    """Send prompts to LLM and parse the grading result.

    Args:
        system_prompt: The system-level grading instructions.
        user_prompt: The user-level prompt containing student answers.
        model_name: Model name to use.
        provider: 'openai', 'ollama', or 'gemini'.
        max_retries: Number of retry attempts on failure.
        retry_delay: Seconds to wait between retries.

    Returns:
        GradeResult with score, feedback, and raw response.
    """
    for attempt in range(max_retries):
        try:
            if provider == "gemini_cli":
                import subprocess
                full_prompt = f"{system_prompt}\n\n{user_prompt}\n\n請務必只輸出合法的 JSON 格式，不要包含 Markdown 語法或任何其他文字。"
                cmd = ["gemini", "-p", full_prompt, "-m", model_name, "--raw-output"]
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(f"gemini cli failed: {res.stderr}")
                raw = res.stdout.strip()
                # Clean up if it outputs markdown json blocks
                if raw.startswith("```json"):
                    raw = raw[7:]
                if raw.startswith("```"):
                    raw = raw[3:]
                if raw.endswith("```"):
                    raw = raw[:-3]
                raw = raw.strip()
            elif provider == "gemini":
                gemini_key = os.environ.get("GEMINI_API_KEY")
                if not gemini_key:
                    return GradeResult(error="GEMINI_API_KEY not set. Please export it or run 'source run.sh'")
                
                client = genai.Client(api_key=gemini_key)
                response = client.models.generate_content(
                    model=model_name,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.3,
                        response_mime_type="application/json",
                    ),
                )
                raw = response.text.strip()
            else:
                if provider == "ollama":
                    client = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama")
                else:
                    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

                response = client.chat.completions.create(
                    model=model_name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0.3,
                    response_format={"type": "json_object"},
                )
                raw = response.choices[0].message.content.strip()

            # Parse JSON
            result = json.loads(raw)
            score = result.get("score")
            feedback = result.get("feedback", "")

            # Validate score range
            if score is not None:
                score = int(score)
                score = max(score_min, min(score_max, score))  # clamp to configured range

            return GradeResult(
                score=score,
                feedback=feedback,
                raw_response=raw,
            )

        except json.JSONDecodeError as e:
            if attempt < max_retries - 1:
                print(f"  ⚠ JSON parse error (attempt {attempt + 1}), retrying...")
                time.sleep(retry_delay)
            else:
                return GradeResult(
                    raw_response=raw if 'raw' in locals() else "",
                    error=f"JSON parse failed after {max_retries} attempts: {e}",
                )

        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg or "RESOURCE_EXHAUSTED" in error_msg:
                # API limit reached, wait 60s
                print(f"  ⚠ Rate limit exceeded (attempt {attempt + 1}), waiting 60s...")
                time.sleep(60)
            elif attempt < max_retries - 1:
                print(f"  ⚠ API error (attempt {attempt + 1}): {e}, retrying...")
                time.sleep(retry_delay)
            else:
                return GradeResult(
                    error=f"API call failed after {max_retries} attempts: {e}",
                )

    return GradeResult(error="Unexpected: all retries exhausted")


# ── CLI test ────────────────────────────────────────────────────
if __name__ == "__main__":
    result = grade_student(
        system_prompt="You are a helpful assistant. Reply in JSON: {\"score\": 3, \"feedback\": \"test\"}",
        user_prompt="Hello, this is a test.",
        model_name="gpt-4o-mini",
    )
    print(f"Score: {result.score}")
    print(f"Feedback: {result.feedback}")
    print(f"Raw: {result.raw_response}")
    if result.error:
        print(f"Error: {result.error}")
