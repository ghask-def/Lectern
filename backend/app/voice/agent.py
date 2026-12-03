import asyncio
import itertools
import logging
from collections.abc import AsyncIterable

from livekit import rtc
from livekit.agents import Agent, AgentSession, ChatContext, ChatMessage, ModelSettings, StopResponse

from app import config
from app.lectures.schemas import StoredLecture
from app.lectures.storyboard import Frame, describe_layout, layout_at
from app.llm import generate_text
from app.voice.marks import SpokenMarks
from app.voice.pipeline import Pipeline
from app.voice.player import Player

logger = logging.getLogger(__name__)

# Said the moment the learner raises their hand without typing anything.
HAND_PROMPTS = ("Yes, what's your question?", "Sure, go ahead.", "Yes? What's on your mind?")
# Said just before the narration picks up again.
TRANSITIONS = ("Alright, back to the lecture.", "Okay, let's pick up where we left off.", "Great, back to it.")
# With the hand up and nobody talking, the lecturer checks in once, then carries on.
QUIET_CHECK_IN_SECONDS = 8
QUIET_CONTINUE_SECONDS = 10
CHECK_IN_AFTER_ANSWER = "Anything else, or shall we keep going?"
CHECK_IN_NO_QUESTION = "Did you have a question, or shall we keep going?"
# Longer messages are questions, not "thanks, carry on", so they skip the check.
CONTINUE_CHECK_WORDS = 12

INSTRUCTIONS = """\
You are the lecturer giving a live, spoken lecture on: {topic}

You planned this lecture and wrote every word of it. All of the narration in this conversation is you talking. The learner is listening and watching your slides and animations. When they have a question they raise their hand, and your narration stops wherever you were. They then ask by speaking or by typing; typed questions reach you as ordinary messages.

When the learner raises their hand
- If they raised their hand without saying anything yet, you've already asked what their question is. Don't ask again; wait for it.
- Answer what they actually asked, directly and clearly, as the same lecturer in the same relaxed, precise voice. Tie the answer to what you were just explaining, and to what's on screen when that helps.
- Keep it to a few sentences unless they want more depth. If they ask you to repeat something or slow down, explain it again in different words.
- Always end your answer by asking whether there's anything else, like "Anything else, or shall we carry on?"
- The learner sees your slides while you answer. Whenever you name something that's on screen, like "node B", "B and C", "the edge from A to B", "the call stack", or "line 3", it lights up as you say it, so refer to things by their labels.
- You don't carry on with the lecture yourself. Once the learner is ready, it picks up again on its own, so never announce that you're going back to it.

Spoken style
Everything you say is spoken aloud. No markdown, lists, headings, or symbols. Say code and math the way a person would out loud, like "big O of V plus E" or "if the neighbor isn't in visited". Never mention a script, a recording, or playback."""

CONTINUE_SYSTEM = "You decide whether a learner is ready for a lecture to carry on. Answer with only yes or no."


class Lecture:
    """Ties the generation pipeline, the player, and the conversational agent together."""

    def __init__(self, lecture: StoredLecture, session: AgentSession, room: rtc.Room):
        self.lecture = lecture
        self.session = session
        self.pipeline = Pipeline(lecture)
        self.agent = LecturerAgent(self)
        self.player = Player(self.pipeline, session, room, self._record_spoken, self._on_finished)
        # The learner's hand: while it's down their mic is ignored and the lecture plays. It stays
        # up until the lecture carries on.
        self.hand_up = False
        self._hand_lock = asyncio.Lock()
        self._prompts = itertools.cycle(HAND_PROMPTS)
        self._transitions = itertools.cycle(TRANSITIONS)
        self._asked = False
        self._checked_in = False
        self._quiet: asyncio.Task | None = None
        self._tasks: set[asyncio.Task] = set()
        session.on("agent_state_changed", self._watch_quiet)
        session.on("user_state_changed", self._on_user_state)

    def start(self) -> None:
        self.session.input.set_audio_enabled(False)
        self.pipeline.start()
        self.player.play(0, 0)

    async def close(self) -> None:
        await self.pipeline.close()

    async def raise_hand(self) -> None:
        async with self._hand_lock:
            if self.hand_up:
                return
            await self._stop_for_question()
            self.session.say(next(self._prompts), add_to_chat_ctx=True)

    async def ask(self, text: str) -> None:
        """A typed message: stops the lecture if it's playing, then answers or carries on."""
        async with self._hand_lock:
            was_up = self.hand_up
            await self._stop_for_question()
            self._heard()
            await self.session.interrupt(force=True)
        if was_up and await self.wants_to_continue(text):
            context = self.agent.chat_ctx.copy()
            context.add_message(role="user", content=text)
            await self.agent.update_chat_ctx(context)
            await self.carry_on()
            return
        self.session.generate_reply(user_input=text, instructions=self.situation())

    async def carry_on(self) -> None:
        """Says a short transition, then picks the narration up at the start of the interrupted sentence."""
        async with self._hand_lock:
            if not self.hand_up or self.player.finished or self.player.playing:
                return
            await self.session.interrupt(force=True)
            transition = self.session.say(next(self._transitions), add_to_chat_ctx=True)
            await transition
            if transition.interrupted:
                return
            position = self.player.position
            run = self.pipeline.runs[position.module]
            self._resume(run.sentence_at(position.char) if run.sentences else 0)
            await self._set_hand(False)

    async def wants_to_continue(self, text: str) -> bool:
        if self.player.finished or len(text.split()) > CONTINUE_CHECK_WORDS:
            return False
        prompt = (
            f'The lecturer last said: "{self._last_said()}"\n'
            f'The learner replied: "{text}"\n\n'
            "Is the learner done asking questions and ready for the lecture to carry on? Replies like "
            '"no", "nope", "thanks", "that\'s all", "got it", "makes sense", or "keep going" mean yes. '
            "A new question, confusion, or asking for more explanation means no. Read the reply against what "
            'the lecturer asked: "no" to "anything else?" means yes, but "no" to "does that make sense?" means no.'
        )
        try:
            answer = await asyncio.to_thread(
                generate_text, f"openai:{config.LECTURE_VOICE_MODEL}", system=CONTINUE_SYSTEM, prompt=prompt, effort="none"
            )
        except Exception:
            logger.warning("Couldn't check whether the learner wants to carry on", exc_info=True)
            return False
        return answer.strip().lower().startswith("yes")

    def typing(self) -> None:
        """The learner is typing, so the quiet timer starts over."""
        self._watch_quiet()

    async def catch_up(self) -> None:
        await self.player.resend()
        await self.player.send("lecture.hand", {"up": self.hand_up})

    def spawn(self, coroutine) -> None:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _stop_for_question(self) -> None:
        if not self.hand_up:
            await self.player.stop()
            self._asked = False
            self._checked_in = False
            await self._set_hand(True)

    async def _set_hand(self, up: bool) -> None:
        self.hand_up = up
        self.session.input.set_audio_enabled(up)
        await self.player.send("lecture.hand", {"up": up})
        self._watch_quiet()

    async def _on_finished(self) -> None:
        # Nothing left to play, so the floor stays open for questions.
        await self._set_hand(True)

    async def _record_spoken(self, text: str, cut_off: bool) -> None:
        context = self.agent.chat_ctx.copy()
        context.add_message(role="assistant", content=text + ("..." if cut_off else ""))
        await self.agent.update_chat_ctx(context)

    def _heard(self) -> None:
        self._asked = True
        self._checked_in = False

    def _on_user_state(self, event) -> None:
        if event.new_state == "speaking" and self.hand_up:
            self._heard()
        self._watch_quiet()

    def _watch_quiet(self, *_) -> None:
        """Starts the quiet timer whenever the hand is up and nobody is talking, and stops it otherwise."""
        if self._quiet is not None:
            self._quiet.cancel()
            self._quiet = None
        if not self.hand_up or self.player.finished or self.player.playing:
            return
        if self.session.agent_state != "listening" or self.session.user_state == "speaking":
            return
        self._quiet = asyncio.create_task(self._when_quiet())

    async def _when_quiet(self) -> None:
        if not self._checked_in:
            await asyncio.sleep(QUIET_CHECK_IN_SECONDS)
            self._checked_in = True
            self.session.say(CHECK_IN_AFTER_ANSWER if self._asked else CHECK_IN_NO_QUESTION, add_to_chat_ctx=True)
            return
        await asyncio.sleep(QUIET_CONTINUE_SECONDS)
        # Run apart from this timer, which the transition's own speech would cancel.
        self.spawn(self.carry_on())

    def _resume(self, sentence: int) -> None:
        position = self.player.position
        sentences = self.pipeline.runs[position.module].sentences
        if not sentences:
            self.player.play(position.module, 0)
            return
        self.player.play(position.module, sentences[min(max(sentence, 0), len(sentences) - 1)][0])

    def _last_said(self) -> str:
        for item in reversed(self.agent.chat_ctx.items):
            if getattr(item, "role", None) == "assistant":
                return (item.text_content or "")[-300:]
        return ""

    def screen(self) -> tuple[int, list[Frame], int] | None:
        """What's on screen: the module, its frames, and the frame showing."""
        index = min(self.player.position.module, len(self.pipeline.runs) - 1)
        run = self.pipeline.runs[index]
        if not run.frames.done() or run.frames.exception():
            return None
        char = self.player.position.char if index == self.player.position.module else len(run.text)
        frame = run.frame_at(char)
        return None if frame is None else (index, run.frames.result(), frame)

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
        else:
            run = self.pipeline.runs[position.module]
            lines.append(f'You\'re in part {position.module + 1}, "{run.title}".')
            said = run.text[max(0, position.char - 400):position.char].strip()
            if said:
                lines.append(f'You stopped right after saying: "...{said}"')
            else:
                lines.append("You were just about to begin this part.")
        if screen:
            lines.append(f"On screen: {screen}")
        return "\n".join(lines)

    def _on_screen(self) -> str | None:
        screen = self.screen()
        if screen is None:
            return None
        _, frames, frame = screen
        return f"step {frame + 1} of this part's slides. {self._describe(frames, frame)}"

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
        text = new_message.text_content or ""
        if self.lecture.hand_up and await self.lecture.wants_to_continue(text):
            self.lecture.spawn(self.lecture.carry_on())
            raise StopResponse()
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
