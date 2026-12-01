"""Keeps each paragraph's synthesized speech in Supabase Storage, so a lecture plays back from
storage instead of being synthesized again. Audio is stored as Opus with the paragraph's
character timings in front of it."""

import hashlib
import io
import json
import logging
from functools import cache

import av
import numpy as np

from app import config
from app.lectures.storage import _client
from app.voice.tts import SAMPLE_RATE, Segment

BUCKET = "lecture-audio"
BITRATE = 48000

logger = logging.getLogger(__name__)


def _path(lecture_id: str, text: str) -> str:
    # The voice is part of the key, so switching voices synthesizes fresh audio.
    voice = (config.TTS_PROVIDER, config.CARTESIA_VOICE_ID, config.CARTESIA_MODEL) \
        if config.TTS_PROVIDER == "cartesia" else (config.TTS_PROVIDER, config.ELEVENLABS_VOICE_ID, config.ELEVENLABS_MODEL)
    digest = hashlib.sha256("\n".join([*voice, text]).encode()).hexdigest()[:40]
    return f"{lecture_id}/{digest}.bin"


@cache
def _bucket():
    storage = _client().storage
    if not any(bucket.name == BUCKET for bucket in storage.list_buckets()):
        storage.create_bucket(BUCKET, options={"public": False})
    return storage.from_(BUCKET)


def load(lecture_id: str, text: str) -> Segment | None:
    try:
        blob = _bucket().download(_path(lecture_id, text))
    except Exception:
        return None
    header, _, audio = blob.partition(b"\n")
    starts = json.loads(header)["char_starts"]
    return Segment(text=text, pcm=decode(audio), char_starts=starts)


def save(lecture_id: str, segment: Segment) -> None:
    header = json.dumps({"char_starts": [round(start, 3) for start in segment.char_starts]}).encode()
    _bucket().upload(
        _path(lecture_id, segment.text),
        header + b"\n" + encode(segment.pcm),
        {"content-type": "application/octet-stream", "upsert": "true"},
    )


def encode(pcm: bytes) -> bytes:
    buffer = io.BytesIO()
    with av.open(buffer, "w", format="ogg") as container:
        stream = container.add_stream("libopus", rate=SAMPLE_RATE, layout="mono")
        stream.bit_rate = BITRATE
        samples = np.frombuffer(pcm, dtype=np.int16).reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = SAMPLE_RATE
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return buffer.getvalue()


def decode(data: bytes) -> bytes:
    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    chunks = []
    with av.open(io.BytesIO(data)) as container:
        for frame in container.decode(audio=0):
            chunks += [out.to_ndarray().tobytes() for out in resampler.resample(frame)]
    chunks += [out.to_ndarray().tobytes() for out in resampler.resample(None)]
    return b"".join(chunks)
