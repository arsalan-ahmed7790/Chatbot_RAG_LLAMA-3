# uet chatbot ..

The university admission chatbot is a useful tool designed to provide assistance and information by answering general student queries during university admissions using state-of-the-art language models and vector stores.

## Prerequisites

Before you can start using the ChatBot, make sure you have the following prerequisites installed on your system:

- Python 3.12 or higher
- A Google Gemini API key from https://aistudio.google.com/apikey

Gemini is used for both the embeddings and the answers. FAISS stores the search index.

## Installation

Run these in the `backend` folder:

1. Create a virtual environment and install the packages:

   ```bash
   python -m venv venv
   venv\Scripts\python -m pip install -r requirements-dev.txt
   ```

2. Copy `.env.example` to `.env` and set `GOOGLE_API_KEY`. Never commit `.env`.

3. Build the search index. Run this again whenever the files in `data/` change.
   PDFs (also scanned ones) and images (PNG, JPG, WEBP) are supported, and the file name is shown to users as the source:

   ```bash
   venv\Scripts\python create_embeddings.py
   ```

## Run API on local server

```bash
venv\Scripts\python -m uvicorn main:app --reload
```

## API endpoints

- /docs -> You will see the automatic interactive API documentation
- /llm_on_cpu -> POST Method

## Update the website data

`venv\Scripts\python crawl_website.py` downloads the public pages, notices and documents of uetpeshawar.edu.pk.
Then run `venv\Scripts\python create_embeddings.py`. The free Gemini tier embeds 1000 texts per day, and the live
chatbot shares that limit. If it stops, run it again after the limit resets: finished work is saved.

## Check the answers

`venv\Scripts\python evaluate.py` asks questions with known answers. Update them when the prospectus changes.

## Put it live on Vercel

Import this repository twice, as two projects:

| Project | Root Directory | Environment variables |
| --- | --- | --- |
| Backend | `backend` | `GOOGLE_API_KEY`, `ALLOWED_ORIGINS` (the website's address) |
| Website | `frontend` | `VITE_API_URL` (the backend's address) |

Redeploy a project after changing its variables. In the backend project's Firewall, add a rate limit rule for
the path `/llm_on_cpu`, for example 15 requests per 60 seconds per IP.
