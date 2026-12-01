# One image for both the voice worker (LiveKit Cloud) and the API (Railway).
# The default command runs the worker; Railway overrides it with the uvicorn command in railway.json.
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

CMD ["python", "-m", "app.voice.worker", "start"]
