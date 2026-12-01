import asyncio
import logging
import time
from dataclasses import dataclass, field

import httpx

from app.lectures import storage
from app.lectures.modules import assemble, build_storyboard, write_script
from app.lectures.schemas import Cue, GeneratedModule, StoredLecture
from app.lectures.script import paragraph_spans, sentence_spans
from app.lectures.storyboard import Frame
from app.voice import audio_cache
from app.voice.tts import Segment, synthesize

logger = logging.getLogger(__name__)


@dataclass
class Paragraph:
    start: int
    end: int
    cues: list[Cue]
    audio: asyncio.Future[Segment]


@dataclass
class ModuleRun:
    """One module as the pipeline produces it. Paragraphs arrive while the narration is still
    being written, so the player can start speaking long before the module is finished."""

    index: int
    title: str
    frames: asyncio.Future[list[Frame]] = field(default_factory=asyncio.Future)
    module: asyncio.Future[GeneratedModule] = field(default_factory=asyncio.Future)
    text: str = ""
    paragraphs: list[Paragraph] = field(default_factory=list)
    complete: bool = False
    error: Exception | None = None
    _changed: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def sentences(self) -> list[tuple[int, int]]:
        return sentence_spans(self.text)

    def sentence_at(self, char: int) -> int:
        sentences = self.sentences
        for number, (_, end) in enumerate(sentences):
            if char < end:
                return number
        return max(0, len(sentences) - 1)

    def frame_at(self, char: int) -> int | None:
        """The frame on screen once the narration reaches `char`."""
        frame = None
        for paragraph in self.paragraphs:
            for cue in paragraph.cues:
                if cue.char_offset > char:
                    return frame
                frame = cue.frame
        return frame

    async def paragraph(self, number: int) -> Paragraph | None:
        """Waits for paragraph `number`. None once the module is complete without it."""
        while True:
            if number < len(self.paragraphs):
                return self.paragraphs[number]
            if self.error is not None:
                raise self.error
            if self.complete:
                return None
            await self._changed.wait()

    def notify(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()


class Pipeline:
    """Produces modules in order. Each module is storyboarded, then its narration streams in
    paragraph by paragraph, and every finished paragraph goes straight to speech synthesis.
    The next module's storyboard is designed while the current narration is being written."""

    def __init__(self, lecture: StoredLecture):
        self.lecture = lecture
        self.runs = [ModuleRun(index, module.title) for index, module in enumerate(lecture.plan.modules)]
        self._finished: dict[int, GeneratedModule] = {}
        self._tasks: set[asyncio.Task] = set()
        self._http = httpx.AsyncClient()
        self._saving = asyncio.Lock()

    def start(self) -> asyncio.Task:
        return self._spawn(self._produce_all())

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await self._http.aclose()

    def _spawn(self, coroutine) -> asyncio.Task:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _saved(self, index: int) -> GeneratedModule | None:
        return next((module for module in self.lecture.modules if module.index == index), None)

    async def _produce_all(self) -> None:
        loop = asyncio.get_running_loop()
        previous: list = []
        frames: list[Frame] | None = None
        upcoming: asyncio.Task | None = None

        for run in self.runs:
            try:
                saved = self._saved(run.index)
                if saved:
                    frames = saved.frames
                    run.frames.set_result(frames)
                    self._add_paragraphs(run, saved.spoken_text, saved.cues, final=True)
                    self._spawn(self._synthesize(run))
                    previous.append(saved)
                    self._finish(run, saved)
                    upcoming = None
                    continue

                started = time.perf_counter()
                board = upcoming or self._spawn(asyncio.to_thread(build_storyboard, self.lecture, run.index, frames))
                frames = await board
                run.frames.set_result(frames)
                logger.info("Module %d storyboard ready after %.1fs", run.index + 1, time.perf_counter() - started)

                following = run.index + 1
                upcoming = None
                if following < len(self.runs) and not self._saved(following):
                    upcoming = self._spawn(asyncio.to_thread(build_storyboard, self.lecture, following, frames))

                self._spawn(self._synthesize(run))
                written = await asyncio.to_thread(
                    write_script, self.lecture, run.index, list(previous), frames,
                    lambda parsed, run=run: loop.call_soon_threadsafe(
                        self._add_paragraphs, run, parsed.spoken_text, parsed.cues, False
                    ),
                )
                self._add_paragraphs(run, written.spoken_text, written.parsed.cues, final=True)
                previous.append(written)
                self._finish(run, assemble(written))
            except Exception as error:
                logger.exception("Producing module %d failed", run.index + 1)
                self._fail_from(run.index, error)
                return

    def _add_paragraphs(self, run: ModuleRun, spoken: str, cues: list[Cue], final: bool) -> None:
        if run.complete:
            return
        spans = paragraph_spans(spoken)
        for number in range(len(run.paragraphs), len(spans)):
            start, end = spans[number]
            last = final and number == len(spans) - 1
            own = [cue for cue in cues if start <= cue.char_offset < end or (last and cue.char_offset >= end)]
            run.paragraphs.append(Paragraph(start, end, own, asyncio.get_running_loop().create_future()))
        if final and run.paragraphs:
            # Cues after the last word only exist in the finished script.
            last = run.paragraphs[-1]
            known = {(cue.char_offset, cue.raw) for cue in last.cues}
            last.cues += [cue for cue in cues if cue.char_offset >= last.end and (cue.char_offset, cue.raw) not in known]
        run.text = spoken
        run.complete = final
        run.notify()

    async def _synthesize(self, run: ModuleRun) -> None:
        started = time.perf_counter()
        number = 0
        while True:
            try:
                paragraph = await run.paragraph(number)
            except Exception:
                return
            if paragraph is None:
                break
            try:
                segment = await self._speech(run, paragraph)
            except Exception as error:
                logger.exception("Synthesizing module %d failed", run.index + 1)
                paragraph.audio.set_exception(error)
                run.error = error
                run.notify()
                return
            paragraph.audio.set_result(segment)
            if number == 0:
                logger.info("Module %d first audio %.1fs after its narration began", run.index + 1,
                            time.perf_counter() - started)
            number += 1
        logger.info("Module %d audio done in %.1fs", run.index + 1, time.perf_counter() - started)

    async def _speech(self, run: ModuleRun, paragraph: Paragraph) -> Segment:
        """The paragraph's audio from storage if it was spoken before, otherwise freshly synthesized
        and stored for next time."""
        text = run.text[paragraph.start:paragraph.end]
        try:
            stored = await asyncio.to_thread(audio_cache.load, self.lecture.id, text)
        except Exception:
            logger.warning("Couldn't read stored audio", exc_info=True)
            stored = None
        if stored is not None:
            return stored
        segment = await synthesize(self._http, text, run.text[:paragraph.start].strip(), "")
        self._spawn(self._store(segment))
        return segment

    async def _store(self, segment: Segment) -> None:
        try:
            await asyncio.to_thread(audio_cache.save, self.lecture.id, segment)
        except Exception:
            logger.warning("Couldn't store audio", exc_info=True)

    def _finish(self, run: ModuleRun, module: GeneratedModule) -> None:
        self._finished[run.index] = module
        run.module.set_result(module)
        # Save modules in order, so the stored lecture never has a gap.
        saved = {module.index for module in self.lecture.modules}
        index = len(self.lecture.modules)
        changed = False
        while index in self._finished:
            if index not in saved:
                self.lecture.modules.append(self._finished[index])
                changed = True
            index += 1
        if changed:
            self._spawn(self._save())

    async def _save(self) -> None:
        try:
            # One save at a time, so an older snapshot never lands after a newer one.
            async with self._saving:
                await asyncio.to_thread(storage.save, self.lecture)
        except Exception:
            logger.exception("Saving the lecture failed")

    def _fail_from(self, index: int, error: Exception) -> None:
        for run in self.runs[index:]:
            run.error = error
            for future in (run.frames, run.module):
                if not future.done():
                    future.set_exception(error)
            run.notify()
