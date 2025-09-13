# AI-Powered Excel Mock Interviewer

This project automates Excel skill screening interviews using **Streamlit** and **Google Gemini**.

## Folder Structure
```
ai_excel_mock_interviewer/
├── planning_documents.md   # Hat 1: Planner documents
├── README.md               # Run instructions
├── requirements.txt        # Dependencies
└── src/
    └── app.py              # Hat 2: Streamlit app
```

## Setup & Installation
1. Clone the repository or extract the zip.
2. Create a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate   # macOS/Linux
   venv\Scripts\activate    # Windows
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Running the App
1. Set your Google Gemini API key:
   ```bash
   export GEMINI_API_KEY="your_api_key_here"   # macOS/Linux
   setx GEMINI_API_KEY "your_api_key_here"     # Windows
   ```
   Or add it in **Streamlit Secrets** if deploying.
2. Start the Streamlit app:
   ```bash
   streamlit run src/app.py
   ```

## Features
- Structured Excel mock interview flow.
- LLM-based evaluation with rubric scoring.
- Offline heuristic fallback for cold-start.
- Final JSON report with strengths, risks, and recommendation.
- Deployable on **Streamlit Community Cloud**.
