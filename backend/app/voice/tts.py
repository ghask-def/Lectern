import asyncio
import base64
import bisect
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
from livekit import rtc

from app import config

SAMPLE_RATE = 24000
FRAME_MS = 20
_SAMPLES_PER_FRAME = SAMPLE_RATE * FRAME_MS // 1000
_ELEVENLABS_ENDPOINT = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps"
_CARTESIA_ENDPOINT = "https://api.cartesia.ai/tts/sse"
_CARTESIA_VERSION = "2026-08-14"


class TTSError(Exception):
    pass


@dataclass
class Segment:
    """One paragraph of synthesized speech, with a start time for every character of its text."""

    text: str
    pcm: bytes
    char_starts: list[float]

    @property
    def duration(self) -> float:
        return len(self.pcm) / 2 / SAMPLE_RATE

    def time_at(self, char_index: int) -> float:
        if char_index <= 0 or not self.char_starts:
            return 0.0
        if char_index >= len(self.char_starts):
            return self.duration
        return self.char_starts[char_index]

    def char_at(self, seconds: float) -> int:
        """Index of the first character that hadn't started playing at this time."""
        return bisect.bisect_right(self.char_starts, seconds)

    async def frames(self, start_seconds: float = 0.0) -> AsyncIterator[rtc.AudioFrame]:
        offset = int(start_seconds * SAMPLE_RATE) * 2
        step = _SAMPLES_PER_FRAME * 2
        for position in range(offset, len(self.pcm), step):
            chunk = self.pcm[position:position + step]
            yield rtc.AudioFrame(
                data=chunk,
                sample_rate=SAMPLE_RATE,
                num_channels=1,
                samples_per_channel=len(chunk) // 2,
            )


async def synthesize(client: httpx.AsyncClient, text: str, previous_text: str, next_text: str) -> Segment:
    """Synthesizes one paragraph, retrying when the provider is busy or rate limiting. Requests
    go out one at a time so a lecture never trips the provider's concurrency limit on its own."""
    attempt = _cartesia if config.TTS_PROVIDER == "cartesia" else _elevenlabs
    async with _one_at_a_time:
        for number in range(RETRIES + 1):
            try:
                return await attempt(client, text, previous_text, next_text)
            except _Retryable as error:
                if number == RETRIES:
                    raise TTSError(str(error)) from error
                await asyncio.sleep(error.wait or 2 ** number)
    raise AssertionError("unreachable")


RETRIES = 4
_one_at_a_time = asyncio.Semaphore(1)


class _Retryable(Exception):
    def __init__(self, message: str, wait: float | None = None):
        super().__init__(message)
        self.wait = wait


def _check(response: httpx.Response, provider: str, body: str) -> None:
    if response.status_code == 200:
        return
    message = f"{provider} returned {response.status_code}: {body[:300]}"
    if response.status_code == 429 or response.status_code >= 500:
        retry_after = response.headers.get("retry-after", "")
        raise _Retryable(message, float(retry_after) if retry_after.replace(".", "", 1).isdigit() else None)
    raise TTSError(message)


async def _cartesia(client: httpx.AsyncClient, text: str, previous_text: str, next_text: str) -> Segment:
    if not config.CARTESIA_API_KEY:
        raise TTSError("CARTESIA_API_KEY isn't set in backend/.env.")
    body = {
        "model_id": config.CARTESIA_MODEL,
        "transcript": text,
        "voice": {"id": config.CARTESIA_VOICE_ID},
        "output_format": {"container": "raw", "encoding": "pcm_s16le", "sample_rate": SAMPLE_RATE},
        "language": "en",
        "add_timestamps": True,
    }
    headers = {"Authorization": f"Bearer {config.CARTESIA_API_KEY}", "Cartesia-Version": _CARTESIA_VERSION}
    pcm = bytearray()
    words: list[str] = []
    starts: list[float] = []
    try:
        async with client.stream("POST", _CARTESIA_ENDPOINT, json=body, headers=headers, timeout=60) as response:
            if response.status_code != 200:
                _check(response, "Cartesia", (await response.aread()).decode(errors="replace"))
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                event = json.loads(line[5:])
                kind = event.get("type")
                if kind == "chunk":
                    pcm += base64.b64decode(event["data"])
                elif kind == "timestamps":
                    words += event["word_timestamps"]["words"]
                    starts += event["word_timestamps"]["start"]
                elif kind == "error":
                    message = f"Cartesia failed: {event.get('title')}: {event.get('message')}"
                    if event.get("status_code") == 429 or (event.get("status_code") or 0) >= 500:
                        raise _Retryable(message)
                    raise TTSError(message)
    except httpx.HTTPError as error:
        raise _Retryable(f"Couldn't reach Cartesia: {error}") from error

    duration = len(pcm) / 2 / SAMPLE_RATE
    return Segment(text=text, pcm=bytes(pcm), char_starts=_from_words(text, words, starts, duration))


def _from_words(text: str, words: list[str], starts: list[float], duration: float) -> list[float]:
    """Gives every character the start time of the word it belongs to. Spaces and punctuation
    between words keep the previous word's time."""
    if not words:
        return [duration * index / max(1, len(text)) for index in range(len(text))]
    result = [0.0] * len(text)
    cursor, last = 0, 0.0
    for word, start in zip(words, starts):
        found = text.find(word, cursor)
        if found < 0 or found - cursor > 40:
            continue
        for index in range(cursor, found):
            result[index] = last
        for index in range(found, found + len(word)):
            result[index] = start
        cursor, last = found + len(word), start
    for index in range(cursor, len(text)):
        result[index] = last
    return result


async def _elevenlabs(client: httpx.AsyncClient, text: str, previous_text: str, next_text: str) -> Segment:
    if not config.ELEVEN_API_KEY:
        raise TTSError("ELEVEN_API_KEY isn't set in backend/.env.")
    body = {"text": text, "model_id": config.ELEVENLABS_MODEL}
    if previous_text:
        body["previous_text"] = previous_text[-1000:]
    if next_text:
        body["next_text"] = next_text[:1000]
    try:
        response = await client.post(
            _ELEVENLABS_ENDPOINT.format(voice=config.ELEVENLABS_VOICE_ID),
            params={"output_format": f"pcm_{SAMPLE_RATE}"},
            headers={"xi-api-key": config.ELEVEN_API_KEY},
            json=body,
            timeout=60,
        )
    except httpx.HTTPError as error:
        raise _Retryable(f"Couldn't reach ElevenLabs: {error}") from error
    _check(response, "ElevenLabs", response.text)

    data = response.json()
    pcm = base64.b64decode(data["audio_base64"])
    return Segment(text=text, pcm=pcm, char_starts=_char_starts(text, data.get("alignment"), len(pcm) / 2 / SAMPLE_RATE))


def _char_starts(text: str, alignment: dict | None, duration: float) -> list[float]:
    if not alignment:
        return [duration * index / max(1, len(text)) for index in range(len(text))]
    characters = alignment["characters"]
    times = alignment["character_start_times_seconds"]
    if len(characters) == len(text):
        return list(times)

    # The alignment can drop or merge characters, so match it up greedily and let
    # unmatched characters inherit the previous time.
    starts, cursor, last = [], 0, 0.0
    for char in text:
        lookahead = cursor
        while lookahead < len(characters) and lookahead - cursor < 4 and characters[lookahead] != char:
            lookahead += 1
        if lookahead < len(characters) and characters[lookahead] == char:
            cursor = lookahead
            last = times[cursor]
            cursor += 1
        starts.append(last)
    return starts
