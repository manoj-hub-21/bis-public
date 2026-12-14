# BIS Sahayak (public, no login)
Flask + Gemini. Deploy on Render: Build `pip install -r requirements.txt`, Start `gunicorn app:app --workers 1 --threads 4 --timeout 90`.
Environment variable: GEMINI_API_KEY (required). Optional: GEMINI_MODEL, PER_IP_HOUR, GLOBAL_DAY.
Run locally: `pip install -r requirements.txt`, set GEMINI_API_KEY, then `flask --app app run`.
AI answers must be verified on bis.gov.in.
