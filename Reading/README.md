# Reading Homework Grading System (4-Engine Architecture)

This folder contains the automated grading system for reading assignments. It is built using a modular, four-engine architecture designed to fetch student submissions from Google Sheets, grade them using an LLM (OpenAI, Gemini, Ollama, or local CLI), and write the scores and feedback back to the spreadsheet automatically.

## Architecture Overview

The pipeline is orchestrated by `grade.py` and consists of 4 decoupled engines:

1. **Data Engine (`data_engine.py`)**  
   Connects to Google Sheets using the service account credentials, reads the specific homework worksheet, and converts the structured Q&A columns into a clean Markdown string ready for the LLM.

2. **Prompt Engine (`prompt_engine.py`)**  
   Takes the student's Markdown submission and wraps it in a strict grading rubric. It supports a default prompt or injecting custom custom prompts (e.g., `strict_prompt.md`).

3. **Model Engine (`model_engine.py`)**  
   Sends the final prompt to the selected LLM provider.
   - **Supported providers:** `openai`, `gemini`, `ollama` (local), and `gemini_cli` (via local terminal subprocess for unlimited quota).
   - Enforces JSON-only output to safely extract `"score"` and `"feedback"`.
   - Includes automatic rate-limit handling (429 errors) and retries.

4. **Write Back Engine (`writeback_engine.py`)**  
   Performs batched updates to Google Sheets, writing the final `score` and `feedback` into the designated columns.

---

## Configuration Files

- **`../class_config.yaml`**: Root class configuration. Contains the active student roster file path and the Google Service Account JSON path.
- **`hw_config.yaml`**: Per-assignment configuration. Defines the target spreadsheet name, worksheet name, question columns (e.g. `你選擇的歷史事件: "D"`), and output columns (e.g. `score: "N"`).
- **`strict_prompt.md`**: An example of a custom LLM instruction file enforcing strict historical accuracy and grading standards. (Set in `hw_config.yaml` via `prompt_file`).

---

## Usage

Activate the virtual environment and ensure API keys (if using `openai` or `gemini`) are exported via `source run.sh`.

```bash
# 1. Preview mode (Dry Run) — Does NOT write to Google Sheets
python grade.py --dry-run
python grade.py --dry-run --student "王小明"

# 2. Grade all students & incrementally save
python grade.py

# 3. Grade a specific student and save to Sheet
python grade.py --student "B同學"

# 4. Resume grading from a specific student (Skip already graded ones)
python grade.py --start-from "A同學"

# 5. Grade a specific slice of students
python grade.py --start-from "A同學" --end-at "B同學"

# 6. Preview the compiled LLM grading instructions
python grade.py --preview-prompt
```

## Model Providers

You can switch the LLM backend anytime by editing `model.provider` in `hw_config.yaml`:
- `"openai"` (requires `OPENAI_API_KEY`)
- `"gemini"` (requires `GEMINI_API_KEY`)
- `"ollama"` (requires local Ollama server running, e.g., `qwen2.5:7b`)
- `"gemini_cli"` (uses your local paid Terminal CLI for unlimited quota)
