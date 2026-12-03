import asyncio
import json
import logging
import time
from dataclasses import dataclass

from livekit import rtc
from livekit.agents import AgentSession
from livekit.agents.voice.io import PlaybackFinishedEvent, PlaybackStartedEvent

from app.lectures.schemas import Cue
from app.voice.pipeline import ModuleRun, Paragraph, Pipeline
from app.voice.tts import Segment

logger = logging.getLogger(__name__)

# Start a resumed sentence a touch early so its first syllable isn't clipped.
RESUME_LEAD = 0.08
# Even a play cue right before another frame change gets a moment to flip through its frames.
MIN_PLAY_SECONDS = 1.2
# How long a stop waits for the narration to report where it was cut off.
STOP_TIMEOUT = 3.0


@dataclass
class Position:
    """Where the lecture is: a character offset into a module's spoken text."""

    module: int
    char: int


class Player:
    """Plays the lecture module by module through session.say, firing each visual cue
    at the moment its words are spoken. Stops when the learner raises their hand."""

    def __init__(self, pipeline: Pipeline, session: AgentSession, room: rtc.Room, on_spoken, on_finished):
        self.pipeline = pipeline
        self.session = session
        self.room = room
        self.on_spoken = on_spoken
        self.on_finished = on_finished
        self.position = Position(0, 0)
        self.status = "preparing"
        self._task: asyncio.Task | None = None
        self._handle = None
        self._sent_modules: dict[int, dict] = {}

    @property
    def playing(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def finished(self) -> bool:
        return self.status == "finished"

    def play(self, module: int, char: int) -> None:
        if self.playing:
            self._task.cancel()
        self.position = Position(module, char)
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        """Stops the narration and waits until where it stopped has been recorded."""
        if not self.playing:
            return
        if self._handle is not None and not self._handle.done():
            self._handle.interrupt(force=True)
            try:
                await asyncio.wait_for(asyncio.shield(self._task), timeout=STOP_TIMEOUT)
                return
            except TimeoutError:
                logger.warning("Narration didn't stop in time, cancelling it")
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        await self._set_status("paused", self.position.module)

    async def _run(self) -> None:
        try:
            for index in range(self.position.module, len(self.pipeline.runs)):
                run = self.pipeline.runs[index]
                if not run.frames.done():
                    await self._set_status("preparing", index)
                frames = await run.frames
                await self._send_module(run, frames)
                start = self.position.char if index == self.position.module else 0
                self.position = Position(index, start)
                await self.send("lecture.cue", {"module": index, "frame": run.frame_at(start), "seek": True})

                if not await self._play_module(run, start):
                    await self._set_status("paused", index)
                    return
                self.position = Position(index + 1, 0)

            await self._set_status("finished", len(self.pipeline.runs) - 1)
            await self.on_finished()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.exception("Lecture playback failed")
            await self.send("lecture.state", {"status": "error", "message": str(error)})
            self.status = "error"

    async def _play_module(self, run: ModuleRun, start: int) -> bool:
        """Plays from a character offset to the end of the module, waiting for paragraphs that
        are still being written. Returns False if interrupted."""
        number = 0
        while (paragraph := await run.paragraph(number)) is not None:
            number += 1
            if paragraph.end <= start:
                continue
            if not paragraph.audio.done() and self.status != "preparing":
                await self._set_status("preparing", run.index)
            segment = await paragraph.audio
            if self.status != "playing":
                await self._set_status("playing", run.index)
            begin = max(start, paragraph.start)
            reached = await self._play_paragraph(run.index, paragraph, segment, begin)
            self.position = Position(run.index, reached)
            spoken = run.text[begin:reached].strip()
            if spoken:
                await self.on_spoken(spoken, reached < paragraph.end)
            if reached < paragraph.end:
                return False
        return True

    async def _play_paragraph(self, module: int, paragraph: Paragraph, segment: Segment, begin: int) -> int:
        """Says one paragraph from `begin` and returns the character offset playback reached."""
        local_begin = begin - paragraph.start
        offset = max(0.0, segment.time_at(local_begin) - (RESUME_LEAD if local_begin else 0.0))
        remaining = segment.duration - offset
        cues = [cue for cue in paragraph.cues if cue.char_offset >= begin]
        times = [max(0.0, segment.time_at(cue.char_offset - paragraph.start) - offset) for cue in cues]
        timed_cues = []
        for number, (cue, at) in enumerate(zip(cues, times)):
            # A play cue flips frames until the next frame-moving cue, or the end of the paragraph.
            until = next((times[later] for later in range(number + 1, len(cues))
                          if cues[later].verb in ("frame", "next", "play")), remaining)
            timed_cues.append((at, _cue_event(module, cue, max(MIN_PLAY_SECONDS, until - at))))

        output = self.session.output.audio
        started = asyncio.Event()
        finished: asyncio.Future[PlaybackFinishedEvent] = asyncio.get_running_loop().create_future()
        timers: list[asyncio.Task] = []

        def on_started(_: PlaybackStartedEvent) -> None:
            if not started.is_set():
                started.set()
                timers.extend(asyncio.create_task(self._cue_at(delay, event)) for delay, event in timed_cues)

        def on_finished(event: PlaybackFinishedEvent) -> None:
            if not finished.done():
                finished.set_result(event)

        output.on("playback_started", on_started)
        output.on("playback_finished", on_finished)
        try:
            handle = self._handle = self.session.say(
                segment.text[local_begin:],
                audio=segment.frames(offset),
                allow_interruptions=True,
                add_to_chat_ctx=False,
            )
            await handle
            try:
                event = await asyncio.wait_for(finished, timeout=2)
                played = event.playback_position
                interrupted = handle.interrupted or event.interrupted
            except TimeoutError:
                played, interrupted = remaining, handle.interrupted
        finally:
            output.off("playback_started", on_started)
            output.off("playback_finished", on_finished)
            for timer in timers:
                timer.cancel()

        if not interrupted:
            return paragraph.end
        return paragraph.start + max(local_begin, segment.char_at(offset + played))

    async def _cue_at(self, delay: float, event: dict) -> None:
        await asyncio.sleep(delay)
        await self.send("lecture.cue", event)

    async def _send_module(self, run: ModuleRun, frames) -> None:
        if run.index in self._sent_modules:
            return
        payload = {"index": run.index, "title": run.title, "frames": [frame.model_dump(mode="json") for frame in frames]}
        self._sent_modules[run.index] = payload
        await self.send("lecture.module", payload)

    async def resend(self) -> None:
        """Sends everything a freshly joined viewer needs to catch up."""
        for index in sorted(self._sent_modules):
            await self.send("lecture.module", self._sent_modules[index])
        await self.send("lecture.state", {"status": self.status, "module": self.position.module})
        if self._sent_modules:
            run = self.pipeline.runs[self.position.module]
            await self.send("lecture.cue", {"module": run.index, "frame": run.frame_at(self.position.char), "seek": True})

    async def _set_status(self, status: str, module: int) -> None:
        self.status = status
        await self.send("lecture.state", {"status": status, "module": module, "at": time.time()})

    async def send(self, topic: str, payload: dict) -> None:
        try:
            await self.room.local_participant.send_text(json.dumps(payload), topic=topic)
        except Exception:
            logger.warning("Couldn't send %s to the room", topic, exc_info=True)


def _cue_event(module: int, cue: Cue, duration: float) -> dict:
    event = {"module": module, "frame": cue.frame, "verb": cue.verb, "target": cue.target, "text": cue.text}
    if cue.auto:
        event["auto"] = True
        event["join"] = cue.join
    if cue.verb == "play":
        event["duration"] = round(duration, 2)
    return event
