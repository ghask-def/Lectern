# One image for both the voice worker (LiveKit Cloud) and the API (Railway).
# It runs the worker unless APP_MODE=api, which Railway sets to serve the API instead.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Compilers in case a dependency has no prebuilt wheel for this platform.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

# Bake the Silero VAD and turn-detector models into the image so sessions start without downloading.
# app.config reads these variables at import time; placeholders are enough here, since nothing connects
# to Supabase during the download. The real values are supplied as secrets at runtime.
RUN SUPABASE_URL=https://placeholder.supabase.co SUPABASE_ANON_KEY=placeholder FRONTEND_URL=http://localhost \
    python -m app.voice.worker download-files

CMD ["sh", "-c", "if [ \"$APP_MODE\" = api ]; then exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}; else exec python -m app.voice.worker start; fi"]
