# ReadHW History Grading Automation Pipeline

This project contains an automated pipeline designed to help Teaching Assistants grade homework submissions and conduct photo verifications at scale. 

## System Usage (Docker + tmux)

To ensure grading runs smoothly over SSH without being interrupted by network disconnections or when you close your computer, this project runs via Docker and `tmux`.

### 1. Build and Start the Docker Container
```bash
docker compose build
docker compose up -d
```
This starts the `hw_grading_bot` container in the background, keeping it alive continuously.

### 2. Run Commands in a Persistent Session
1. **Start `tmux`**:
   ```bash
   tmux
   ```
2. **Execute your grading script via Docker**:
   ```bash
   docker exec -it hw_grading_bot python LongText/grade_longtext.py
   ```
   *(Replace with the specific script you want to run, see Sub-Modules below)*

### 3. Safely Disconnect and Reconnect
- You can safely close your SSH session or laptop while the script is running inside `tmux`.
- To re-attach and check progress when you log back in:
  ```bash
  tmux attach
  ```
*(To temporarily detach without closing the terminal: Press `Ctrl+B`, release, then press `D`)*

## Sub-Modules

### [1. Reading Homework Grading System](./Reading/README.md)
A fully automated, 4-engine pipeline (Data, Prompt, Model, Write-Back) that reads student text submissions from Google Sheets, uses LLMs (Local CLI, Gemini, OpenAI, Ollama) to evaluate historical accuracy and provide personalized feedback, and automatically writes the scores back to the spreadsheet. 

### [2. LongText Grading System](./LongText/README.md)
A grading orchestrator specifically tailored for long markdown files and document extraction. Follows a Map-Reduce approach to extract student keywords before evaluating the text. 

### [3. Photo Verification System](./PhotoCheck/README.md)
*(Check the submodule README for detailed vision verification documentation).*
