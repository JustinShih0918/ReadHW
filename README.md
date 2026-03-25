# ReadHW History Grading Automation Pipeline

This project contains an automated pipeline designed to help Teaching Assistants grade homework submissions and conduct photo verifications at scale. 

## Sub-Modules

### [1. Reading Homework Grading System](./Reading/README.md)
A fully automated, 4-engine pipeline (Data, Prompt, Model, Write-Back) that reads student text submissions from Google Sheets, uses LLMs (Local CLI, Gemini, OpenAI, Ollama) to evaluate historical accuracy and provide personalized feedback, and automatically writes the scores back to the spreadsheet. 

### [2. Photo Verification System](./PhotoCheck/README.md)
*(Check the submodule README for detailed vision verification documentation).*
