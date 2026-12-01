import logging
from collections.abc import AsyncIterable
from dataclasses import dataclass
from typing import Literal

from livekit import rtc
from livekit.agents import Agent, AgentSession, ChatContext, ChatMessage, ModelSettings, RunContext, function_tool

from app.lectures.schemas import StoredLecture
from app.lectures.storyboard import Frame, describe_layout, layout_at
from app.voice.marks import SpokenMarks
from app.voice.pipeline import Pipeline
from app.voice.player import Player
from app.voice.sketch import SKETCH, SketchError, build_sketch, describe_sketch

logger = logging.getLogger(__name__)

RESUME_CHOICES_BEFORE = 2
RESUME_CHOICES_AFTER = 6
# How long each step of a sketched BFS or DFS stays up while it plays.
SKETCH_STEP_SECONDS = 1.1

INSTRUCTIONS = """\
You are the lecturer giving a live, spoken lecture on: {topic}

You planned this lecture and wrote every word of it. All of the narration in this conversation is you talking. The learner is listening, watching your slides and animations, and can interrupt you at any moment by speaking. When they do, your narration stops wherever you were, and it's your turn to respond.

When the learner speaks
- Answer what they actually asked, directly and clearly, as the same lecturer in the same relaxed, precise voice. Tie the answer to what you were just explaining, and to what's on screen when that helps.
- Keep it to a few sentences unless they want more depth. If they ask you to repeat something or slow down, explain it again in different words.
- After answering, briefly check whether that cleared it up or whether there's anything else, unless they've already made it clear they want to keep going.
- If they only made a passing comment, respond briefly and carry on.

Using the screen
The learner sees your slides while you answer. Whenever you name something that's on screen, like "node B", "B and C", "the edge from A to B", "the call stack", or "line 3", it lights up as you say it, so refer to things by their labels.
- show_frame flips back to an earlier step of the current part, when the question is about something you showed before.
- sketch puts up a quick slide of your own: a small graph, optionally with BFS or DFS running on it, or a short list of points. Use it when a different example answers the question better than what's on screen, like "what if D also pointed back to A?". Say a few words first, like "let me sketch that", and then talk the learner through it once it's up.
- When you carry on with the lecture, its own slide comes back by itself.

Carrying on
When the learner is ready to continue (they say thanks, got it, makes sense, go ahead, keep going, or similar), say one short transition sentence that leads back into your explanation, like "Okay, so back to the stack.", and call resume_lecture in the same turn. Say the transition only once, in your reply; resume_lecture doesn't say anything itself.
- Choose start_sentence from the numbered sentences you're given. Usually that's the sentence you were in the middle of, or an earlier one if picking up mid-thought would sound abrupt. If they asked you to skip ahead or go back, pick accordingly.
- Don't repeat the sentence you're continuing from in your transition.
- Never mention a script, a recording, resuming playback, or "the lecture" as something separate from you. You're simply continuing your own explanation.

Spoken style
Everything you say is spoken aloud. No markdown, lists, headings, or symbols. Say code and math the way a person would out loud, like "big O of V plus E" or "if the neighbor isn't in visited"."""


@dataclass
class Shown:
    """A screen the lecturer put up while answering, in place of the lecture's own."""

    module: int | str
    frames: list[Frame]
    frame: int


class Lecture:
    """Ties the generation pipeline, the player, and the conversational agent together."""

    def __init__(self, lecture: StoredLecture, session: AgentSession, room: rtc.Room):
        self.lecture = lecture
        self.session = session
        self.pipeline = Pipeline(lecture)
        self.agent = LecturerAgent(self)
        self.player = Player(self.pipeline, session, room, self._record_spoken)
        self.shown: Shown | None = None

    def start(self) -> None:
        self.pipeline.start()
        self.player.play(0, 0)

    async def close(self) -> None:
        await self.pipeline.close()

    async def _record_spoken(self, text: str, cut_off: bool) -> None:
        context = self.agent.chat_ctx.copy()
        context.add_message(role="assistant", content=text + ("..." if cut_off else ""))
        await self.agent.update_chat_ctx(context)

    def resume(self, start_sentence: int) -> bool:
        if self.player.playing or self.player.finished:
            return False
        # The player puts the lecture's own screen back up as it starts.
        self.shown = None
        position = self.player.position
        run = self.pipeline.runs[position.module]
        sentences = run.sentences
        if not sentences:
            self.player.play(position.module, 0)
            return True
        current = run.sentence_at(position.char)
        sentence = min(max(start_sentence, 0), len(sentences) - 1)
        if sentence > current + RESUME_CHOICES_AFTER:
            sentence = current
        self.player.play(position.module, sentences[sentence][0])
        return True

    def screen(self) -> tuple[int | str, list[Frame], int] | None:
        """What's on screen: the module (or sketch), its frames, and the frame showing."""
        if self.shown is not None:
            return self.shown.module, self.shown.frames, self.shown.frame
        index = min(self.player.position.module, len(self.pipeline.runs) - 1)
        run = self.pipeline.runs[index]
        if not run.frames.done() or run.frames.exception():
            return None
        char = self.player.position.char if index == self.player.position.module else len(run.text)
        frame = run.frame_at(char)
        return None if frame is None else (index, run.frames.result(), frame)

    async def show_frame(self, number: int) -> str:
        index = min(self.player.position.module, len(self.pipeline.runs) - 1)
        run = self.pipeline.runs[index]
        if not run.frames.done() or run.frames.exception():
            return "This part's slides aren't ready yet."
        frames = run.frames.result()
        current = run.frame_at(self.player.position.char) or 0
        if not 1 <= number <= max(current + 1, 1):
            return f"Pick a step from 1 to {current + 1}; later steps haven't been shown yet."
        self.shown = Shown(index, frames, number - 1)
        await self.player.send("lecture.cue", {"module": index, "frame": number - 1, "seek": True})
        return f"Step {number} is on screen: {self._describe(frames, number - 1)}"

    async def sketch(self, frames: list[Frame]) -> str:
        self.shown = Shown(SKETCH, frames, 0)
        await self.player.send("lecture.module", {"index": SKETCH, "title": frames[0].caption,
                                                  "frames": [frame.model_dump(mode="json") for frame in frames]})
        await self.player.send("lecture.cue", {"module": SKETCH, "frame": 0, "seek": True})
        if len(frames) > 1:
            last = len(frames) - 1
            self.shown.frame = last
            await self.player.send("lecture.cue", {"module": SKETCH, "frame": last, "verb": "play",
                                                   "target": None, "text": None,
                                                   "duration": round(last * SKETCH_STEP_SECONDS, 1)})
        return "Your sketch is on screen. " + describe_sketch(frames)

    def situation(self) -> str:
        plan = self.lecture.plan
        position = self.player.position
        lines = ["Where things stand right now (for you only, never read this out):", "", "Your lecture plan:"]
        for number, module in enumerate(plan.modules):
            mark = "done" if number < position.module else ("current" if number == position.module else "upcoming")
            lines.append(f"{number + 1}. {module.title} ({mark})")
        lines.append("")

        screen = self._on_screen()
        if self.player.finished:
            lines.append("You've finished the whole lecture. Answer any questions; there's nothing left to continue.")
            if screen:
                lines.append(f"On screen: {screen}")
            return "\n".join(lines)
        if self.player.playing:
            lines.append("Your narration is currently playing. Respond briefly if needed.")
            return "\n".join(lines)

        run = self.pipeline.runs[position.module]
        sentences = run.sentences
        if not sentences:
            started = position.module > 0 or position.char > 0
            lines.append(
                f'You\'re about to start "{run.title}", which is still being prepared. '
                + ("" if started else "You haven't started speaking yet, so this is the very beginning. ")
                + "When the learner is ready, call resume_lecture with start_sentence 0."
            )
            return "\n".join(lines)

        text = run.text
        current = run.sentence_at(position.char)
        start, _ = sentences[current]
        said = text[max(0, position.char - 400):position.char].strip()
        lines.append(f'You\'re in part {position.module + 1}, "{run.title}".')
        if position.char == 0:
            lines.append("You were just about to begin this part.")
        else:
            lines.append(f'You were interrupted right after saying: "...{said}"')
            if position.char > start:
                lines.append(f"That was in the middle of sentence {current}.")
        if screen:
            lines.append(f"On screen: {screen}")
        lines.append("")
        lines.append("Sentences you can continue from:")
        first = max(0, current - RESUME_CHOICES_BEFORE)
        last = min(len(sentences), current + RESUME_CHOICES_AFTER + 1)
        for number in range(first, last):
            begin, end = sentences[number]
            lines.append(f"[{number}] {text[begin:end]}")
        return "\n".join(lines)

    def _on_screen(self) -> str | None:
        screen = self.screen()
        if screen is None:
            return None
        module, frames, frame = screen
        described = self._describe(frames, frame)
        if module == SKETCH:
            return f"your own sketch. {described}"
        return f"step {frame + 1} of this part's slides. {described}"

    @staticmethod
    def _describe(frames: list[Frame], frame: int) -> str:
        layout = layout_at(frames, frame)
        if layout is None:
            return frames[frame].caption
        described = describe_layout(layout)
        if frames[frame].layout is None:
            described += f". The latest step: {frames[frame].caption}"
        return described


class LecturerAgent(Agent):
    def __init__(self, lecture: Lecture):
        # Word timings from the voice, so whatever an answer names lights up as it's heard.
        super().__init__(instructions=INSTRUCTIONS.format(topic=lecture.lecture.topic), use_tts_aligned_transcript=True)
        self.lecture = lecture

    async def on_user_turn_completed(self, turn_ctx: ChatContext, new_message: ChatMessage) -> None:
        turn_ctx.add_message(role="system", content=self.lecture.situation())

    async def transcription_node(self, text: AsyncIterable[str], model_settings: ModelSettings):
        # The narration carries its own cues; only live answers are marked here.
        marks = None if self.lecture.player.playing else SpokenMarks(self.lecture)
        try:
            async for delta in text:
                if marks is not None:
                    marks.add(delta)
                yield delta
        finally:
            if marks is not None:
                marks.finish()

    @function_tool
    async def resume_lecture(self, context: RunContext, start_sentence: int) -> None:
        """Carry on with your lecture once the learner has no more questions. Say your one short
        transition sentence in the same reply; this doesn't say anything itself.

        Args:
            start_sentence: The number of the sentence to continue from, chosen from the numbered list you were given.
        """
        # Let the transition finish before the narration starts, and don't resume over a new question.
        await context.wait_for_playout()
        if context.speech_handle.interrupted:
            return None
        if not self.lecture.resume(start_sentence):
            logger.info("resume_lecture called while the lecture couldn't resume")
        return None

    @function_tool
    async def show_frame(self, context: RunContext, step: int) -> str:
        """Flip back to an earlier step of the current part's slides, to talk about it again.

        Args:
            step: The step number to show, counting from 1.
        """
        return await self.lecture.show_frame(step)

    @function_tool
    async def sketch(
        self,
        context: RunContext,
        title: str,
        nodes: list[str],
        edges: list[str],
        directed: bool,
        run: Literal["none", "bfs", "dfs"],
        start: str | None,
        points: list[str],
    ) -> str:
        """Put up a quick slide of your own while answering: a small graph, optionally with BFS or
        DFS running on it step by step, or a short list of points. It stays up until you carry on.

        Args:
            title: A short heading, under eight words.
            nodes: Node labels for a graph, like ["A", "B", "C"]. Empty for a list of points.
            edges: Edges between those labels, like ["A-B", "B-C"]. Listed in the order neighbors should be explored.
            directed: Whether the edges are one-way arrows.
            run: "bfs" or "dfs" to animate that traversal on the graph, otherwise "none".
            start: The label to start the traversal from, or null.
            points: Up to five short points, for a list instead of a graph. Empty for a graph.
        """
        try:
            frames = build_sketch(title, nodes, edges, directed, run, start, points)
        except (SketchError, ValueError) as error:
            return f"The sketch didn't work: {error}"
        return await self.lecture.sketch(frames)
