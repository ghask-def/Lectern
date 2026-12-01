import asyncio
import time

from livekit.agents.voice.io import PlaybackFinishedEvent, PlaybackStartedEvent

from app.lectures.script import auto_marks

# Used to place a word in time when the voice gives no timestamp for it.
CHARS_PER_SECOND = 15
_SENTENCE_ENDS = (". ", "? ", "! ", "\n")


class SpokenMarks:
    """Lights up what the lecturer names during a live answer ("B and C", "from A to B", "the
    stack") at the moment each word is heard. Text arrives ahead of the audio, one sentence is
    scanned at a time, and each mark is timed from the word timestamps the voice provides."""

    def __init__(self, lecture):
        self.lecture = lecture
        self.text = ""
        self.word_times: list[tuple[int, float]] = []
        self.scanned = 0
        self.waiting: list[tuple[float, dict]] = []
        self.started_at: float | None = None
        self.timers: list[asyncio.Task] = []
        self.output = lecture.session.output.audio
        self.output.on("playback_started", self._on_started)
        self.output.on("playback_finished", self._on_finished)

    def add(self, delta: str) -> None:
        start = getattr(delta, "start_time", None)
        if isinstance(start, (int, float)):
            self.word_times.append((len(self.text) + len(delta) - len(delta.lstrip()), float(start)))
        self.text += delta
        end = max(self.text.rfind(mark) for mark in _SENTENCE_ENDS)
        if end >= self.scanned:
            self._scan(end + 1)

    def finish(self) -> None:
        if not self.text.strip():
            self.close()
            return
        self._scan(len(self.text))

    def _scan(self, end: int) -> None:
        piece, base = self.text[self.scanned:end], self.scanned
        self.scanned = end
        screen = self.lecture.screen()
        if screen is None or not piece.strip():
            return
        module, frames, frame = screen
        for cue in auto_marks(piece, frames, frame):
            event = {"module": module, "frame": None, "verb": cue.verb, "target": cue.target,
                     "text": cue.text, "auto": True, "join": cue.join}
            self._schedule(self._time_of(base + cue.char_offset), event)

    def _time_of(self, offset: int) -> float:
        before = [(word, seconds) for word, seconds in self.word_times if word <= offset]
        if not before:
            return offset / CHARS_PER_SECOND
        word, seconds = before[-1]
        return seconds + (offset - word) / CHARS_PER_SECOND

    def _schedule(self, seconds: float, event: dict) -> None:
        if self.started_at is None:
            self.waiting.append((seconds, event))
            return
        delay = max(0.0, self.started_at + seconds - time.time())
        self.timers.append(asyncio.create_task(self._send_later(delay, event)))

    async def _send_later(self, delay: float, event: dict) -> None:
        await asyncio.sleep(delay)
        await self.lecture.player.send("lecture.cue", event)

    def _on_started(self, event: PlaybackStartedEvent) -> None:
        if self.started_at is not None:
            return
        self.started_at = event.created_at
        waiting, self.waiting = self.waiting, []
        for seconds, cue in waiting:
            self._schedule(seconds, cue)

    def _on_finished(self, event: PlaybackFinishedEvent) -> None:
        if self.started_at is None:
            return
        if event.interrupted:
            for timer in self.timers:
                timer.cancel()
        self.close()

    def close(self) -> None:
        self.output.off("playback_started", self._on_started)
        self.output.off("playback_finished", self._on_finished)
