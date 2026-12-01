import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BACKEND_DIR / ".env")

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_ANON_KEY = os.environ["SUPABASE_ANON_KEY"]
# Server-side only: lets the backend and the voice worker read and write the lectures table.
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
FRONTEND_URL = os.environ["FRONTEND_URL"]

LECTURE_DRAFT_MODEL = os.getenv("LECTURE_DRAFT_MODEL", "anthropic:claude-sonnet-5-5")
LECTURE_STRUCTURE_MODEL = os.getenv("LECTURE_STRUCTURE_MODEL", "anthropic:claude-haiku-5-5")
LECTURE_SCRIPT_MODEL = os.getenv("LECTURE_SCRIPT_MODEL", LECTURE_DRAFT_MODEL)
LECTURE_STORYBOARD_MODEL = os.getenv("LECTURE_STORYBOARD_MODEL", LECTURE_STRUCTURE_MODEL)
LECTURE_MODULE_LIMIT = int(os.getenv("LECTURE_MODULE_LIMIT", "1"))

LIVEKIT_URL = os.getenv("LIVEKIT_URL", "")
LIVEKIT_API_KEY = os.getenv("LIVEKIT_API_KEY", "")
LIVEKIT_API_SECRET = os.getenv("LIVEKIT_API_SECRET", "")
# Which service speaks the lecture and the live answers: "cartesia" or "elevenlabs".
TTS_PROVIDER = os.getenv("TTS_PROVIDER", "cartesia").lower()
CARTESIA_API_KEY = os.getenv("CARTESIA_API_KEY", "")
# "Daniel", a calm US English voice from Cartesia's recommended voices.
CARTESIA_VOICE_ID = os.getenv("CARTESIA_VOICE_ID", "47c38ca4-5f35-497b-b1a3-415245fb35e1")
CARTESIA_MODEL = os.getenv("CARTESIA_MODEL", "sonic-3.6")
ELEVEN_API_KEY = os.getenv("ELEVEN_API_KEY", "")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "hpp4J3VqNfWAUOO0d1Us")
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_flash_v2_5")
LECTURE_VOICE_MODEL = os.getenv("LECTURE_VOICE_MODEL", "gpt-5.4-mini")
