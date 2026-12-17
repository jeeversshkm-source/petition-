# Government Grievance AI — Petition Triage Engine

An AI-powered citizen grievance and petition triage web application built for government clerks to ingest multilingual petitions (English, Tamil, Hindi, Telugu), extract text from pasted text/images/PDFs, detect repeated or paraphrased complaints, score urgency & internal SLA targets, and play back verbatim transcripts and clerk voice-over briefings.

## Key Features
- **Pending-Only Triage Dashboard (`/`):**
  - Displays live Pending workload KPIs (`Pending Cases`, `Critical Pending`, `Repeated Pending`, `High Priority Pending`) and a clickable **Pending Queue**.
  - Supports pasting text, **direct image pasting (`Ctrl+V`)**, drag-and-drop, and file uploads (`.txt`, `.pdf` via `pypdf`, and images via Windows Built-in OCR / optional OpenAI Vision).
  - Automatic **duplicate/identical-content prevention** across stored cases.
- **Verbatim Transcript & Neural Voice Playback (`app/voice.py`):**
  - Generates an English transcript of what the applicant wrote and serves MP3 audio via `edge-tts` (`en-IN`, `ta-IN`, `hi-IN`, `te-IN`) with playback modes for **English Transcript**, **Original Language Voice**, and **Clerk A-to-Z Briefing** (plus browser TTS fallback).
- **ML Classification & Vector Duplicate Detection (`app/ml_engine.py`):**
  - Trains `TF-IDF + LogisticRegression` classifiers on a seeded **240-petition zero-PII synthetic dataset** across **8 departments** (`100.0%` department accuracy, `93.75%` urgency accuracy on 80/20 split).
  - Detects paraphrased and cross-lingual repeats using bilingual vector cosine similarity (`100.0%` duplicate-pair recall across 30 intentional duplicate pairs).
  - Includes optional `USE_HF_MODELS=1` support for `sentence-transformers` (`paraphrase-multilingual-MiniLM-L12-v2`) and `ai4bharat` (`IndicBERT` / `IndicTrans2` / `IndicVoices`) hooks.
- **Human-in-the-Loop Clerk Workflow (`/cases`, `/profile`, `/reports`, `/settings`):**
  - **My Cases (`/cases`):** Filter, search, **Process**, or **Delete** petitions, plus one-click duplicate cleanup.
  - **Clerk Profiles (`/profile`):** Switch active clerks (`CLK-101`, `CLK-102`, `CLK-103`), edit clerk profiles, and track per-clerk resolved cases.
  - **Reports (`/reports`):** Live SQLite analytics by priority, language, scheme/department, clerk workload, and ML benchmark metrics.
  - **Settings (`/settings`):** Configure internal SLA target days, load all 240 synthetic petitions into SQLite, or reset to clean starter cases.

## Tech Stack
- **Backend:** FastAPI, Uvicorn, SQLAlchemy, SQLite (`data/grievances.db`), Pydantic
- **ML & NLP:** `scikit-learn` (TF-IDF + LogisticRegression + Cosine Similarity), optional `sentence-transformers` / OpenAI (`OPENAI_API_KEY` in `.env`)
- **OCR & Document Parsing:** `pypdf`, Windows Built-in OCR (`app/win_ocr.ps1`)
- **Voice & Translation:** `edge-tts`, `deep-translator`
- **Frontend:** Jinja2 HTML templates + Vanilla JS

## Setup & Run (Windows PowerShell)
```powershell
py -m venv grievance_env
.\grievance_env\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python scripts/generate_dataset.py
python -m uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000** in your browser.

If PowerShell blocks script activation:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\grievance_env\Scripts\Activate.ps1
```

## Project Structure
```text
gov-grievance-ai/
├── app/
│   ├── main.py           # FastAPI routes & API endpoints
│   ├── database.py       # SQLite engine & schema helpers
│   ├── models.py         # Petition & ClerkProfile ORM models
│   ├── schemas.py        # Pydantic triage JSON output schema
│   ├── triage.py         # Multilingual triage, routing & SLA scoring
│   ├── ml_engine.py      # TF-IDF classifiers & cosine duplicate detection
│   ├── extractor.py      # TXT, PDF & image OCR extraction
│   ├── voice.py          # Translation transcript & edge-tts MP3 synthesis
│   ├── win_ocr.ps1       # Windows.Media.Ocr helper script
│   └── templates/        # Dashboard, My Cases, Detail, Profile, Reports, Settings
├── scripts/
│   └── generate_dataset.py  # Seeded 240-petition synthetic dataset generator
├── data/
│   ├── synthetic_petitions.json
│   └── synthetic_petitions.csv
├── requirements.txt
└── .env.example
```

## Important Limitations
This is a hackathon prototype, not an official government SLA engine. Heuristic/ML routing and internal `3/7/15/30` day targets are decision-support aids; clerks must verify official scheme rules, jurisdiction, and evidence before taking action.
