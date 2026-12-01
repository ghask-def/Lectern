import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from app import config
from app.lectures import prompts, storage
from app.lectures.planner import timed
from app.lectures.schemas import GeneratedModule, StoredLecture
from app.lectures.script import ParsedScript, clean_speech, pacing, parse_script, style_problems
from app.lectures.storyboard import (
    Frame,
    StoryboardSpec,
    asset_problems,
    describe_frames,
    describe_layout,
    expand,
    layout_at,
    layout_graph,
)
from app.lectures.visuals import Bullets, Graph, Heading, Text
from app.llm import LLMError, generate_structured, stream_text

SCRIPT_EFFORT = "medium"
STORYBOARD_EFFORT = "low"
MIN_FRAMES_PER_MINUTE = 3.5
WORDS_PER_MINUTE = 150

logger = logging.getLogger(__name__)


def generate_modules(lecture: StoredLecture, limit: int) -> list[GeneratedModule]:
    limit = min(limit, len(lecture.plan.modules))
    while len(lecture.modules) < limit:
        lecture.modules.append(generate_module(lecture, len(lecture.modules)))
        storage.save(lecture)
    return lecture.modules


def generate_module(lecture: StoredLecture, index: int) -> GeneratedModule:
    started = time.perf_counter()
    timings: dict[str, float] = {}
    previous = lecture.modules[:index]
    frames = timed(timings, "storyboard", lambda: build_storyboard(
        lecture, index, previous[-1].frames if previous else None
    ))
    written = write_script(lecture, index, previous, frames)
    written.timings = {**timings, **written.timings, "total": round(time.perf_counter() - started, 1)}
    return assemble(written)


@dataclass
class WrittenScript:
    index: int
    title: str
    parsed: ParsedScript
    frames: list[Frame]
    timings: dict[str, float] = field(default_factory=dict)

    @property
    def spoken_text(self) -> str:
        return self.parsed.spoken_text


def assemble(written: WrittenScript) -> GeneratedModule:
    parsed = written.parsed
    logger.info("Module %d ready %s", written.index + 1, written.timings)
    return GeneratedModule(
        index=written.index,
        title=written.title,
        script=parsed.script,
        spoken_text=parsed.spoken_text,
        cues=parsed.cues,
        segments=parsed.segments,
        frames=written.frames,
        word_count=parsed.word_count,
        estimated_minutes=round(parsed.word_count / WORDS_PER_MINUTE, 1),
        timings=written.timings,
        pacing=pacing(parsed, WORDS_PER_MINUTE),
    )


# Storyboard

def build_storyboard(lecture: StoredLecture, index: int, previous_frames: list[Frame] | None) -> list[Frame]:
    """Designs the module's frames and adds any new graph assets to the lecture."""
    existing = {asset.id: asset for asset in lecture.assets}
    minimum = max(4, round(lecture.plan.modules[index].minutes * MIN_FRAMES_PER_MINUTE))
    previous_screens = [frame.caption for frame in previous_frames or [] if frame.layout is not None]
    previous_screen = None
    if previous_frames:
        layout = layout_at(previous_frames, len(previous_frames) - 1)
        if layout is not None:
            previous_screen = f"{describe_layout(layout)}. Last change: {previous_frames[-1].caption}."

    def attempt(problems: list[str] | None):
        spec = generate_structured(
            config.LECTURE_STORYBOARD_MODEL,
            StoryboardSpec,
            system=prompts.STORYBOARD_SYSTEM,
            prompt=prompts.storyboard_prompt(
                lecture, index, describe_assets(existing.values()), previous_screens, previous_screen, problems
            ),
            effort=STORYBOARD_EFFORT,
        )
        new_assets: dict[str, Graph] = {}
        found: list[str] = []
        for asset in spec.new_assets:
            if asset.id in existing:
                continue
            asset_issues = asset_problems(asset, existing)
            found += asset_issues
            if not asset_issues:
                new_assets[asset.id] = layout_graph(asset)
        frames, expand_issues = expand(spec, {**existing, **new_assets})
        found += expand_issues
        if index == 0 and frames and not _shows_example(frames[0]):
            found.append(
                "The lecture opens on a screen of text. Open on the main example instead (the graph, code, or "
                "structure being taught) with a heading naming the topic, and let the narration define it over the example."
            )
        if frames and len(frames) < minimum:
            found.append(
                f"There are only {len(frames)} frames for a {lecture.plan.modules[index].minutes} minute module. "
                f"Aim for at least {minimum}, adding changes shots that reveal, highlight, or mark things as the explanation moves along."
            )
        return frames, new_assets, found

    frames, new_assets, problems = attempt(None)
    if problems:
        logger.info("Storyboard for module %d needs another try: %s", index + 1, " ".join(problems))
        frames, new_assets, problems = attempt(problems)
        if len(frames) < minimum / 2:
            # Usually a broken slide took the changes shots after it down too.
            logger.info("Storyboard for module %d came back thin, one more try: %s", index + 1, " ".join(problems))
            frames, new_assets, problems = attempt(problems)
        if not frames:
            raise LLMError("The storyboard didn't hold together: " + " ".join(problems))
        if problems:
            logger.warning("Storyboard for module %d kept problems: %s", index + 1, " ".join(problems))

    lecture.assets += list(new_assets.values())
    logger.info("Storyboard for module %d: %d frames", index + 1, len(frames))
    return frames


def _shows_example(frame: Frame) -> bool:
    return frame.layout is not None and any(
        not isinstance(element, (Heading, Text, Bullets)) for element in frame.layout.elements
    )


def describe_assets(assets) -> str:
    lines = []
    for asset in assets:
        label = {node.id: node.label for node in asset.nodes}
        nodes = ", ".join(f"{node.label} ({node.id})" for node in asset.nodes)
        arrow = "->" if asset.directed else "-"
        edges = ", ".join(f"{edge.id} ({label[edge.source]}{arrow}{label[edge.target]})" for edge in asset.edges)
        kind = "directed" if asset.directed else "undirected"
        lines.append(f"{asset.id}, {kind}: nodes {nodes}; edges in exploration order {edges}")
    return "\n".join(lines)


# Narration

def write_script(lecture: StoredLecture, index: int, previous: Sequence, frames: list[Frame],
                 on_paragraphs: Callable[[ParsedScript], None] | None = None) -> WrittenScript:
    """Streams the narration. `on_paragraphs` gets the parsed script each time another paragraph
    is complete, so speech can start before the whole module is written. `previous` holds the
    earlier modules, as WrittenScript or GeneratedModule."""
    timings: dict[str, float] = {}
    target_words = lecture.plan.modules[index].minutes * WORDS_PER_MINUTE
    prompt = prompts.module_prompt(lecture, index, list(previous), describe_frames(frames), target_words)

    started = time.perf_counter()
    text = ""
    complete = 0
    for chunk in stream_text(config.LECTURE_SCRIPT_MODEL, system=prompts.SCRIPT_SYSTEM, prompt=prompt, effort=SCRIPT_EFFORT):
        text += chunk
        if on_paragraphs is None:
            continue
        finished = text.rstrip().rfind("\n\n")
        paragraphs = text[:finished].strip().count("\n\n") + 1 if finished > 0 else 0
        if paragraphs > complete:
            if not complete:
                timings["script_first_paragraph"] = round(time.perf_counter() - started, 1)
            complete = paragraphs
            on_paragraphs(parse_script(clean_speech(text[:finished].strip()), frames))
    timings["script"] = round(time.perf_counter() - started, 1)

    parsed = parse_script(clean_speech(text.strip()), frames)
    if not parsed.word_count:
        raise LLMError("The module narration came back empty.")
    if on_paragraphs is not None:
        on_paragraphs(parsed)

    if parsed.errors:
        logger.info("Module %d dropped cues: %s", index + 1, " ".join(parsed.errors))
    problems = style_problems(parsed, target_words)
    if problems:
        logger.info("Module %d narration notes: %s", index + 1, " ".join(problems))
    explicit = sum(1 for cue in parsed.cues if not cue.auto)
    logger.info(
        "Module %d: %d words, %d cues (%d automatic), pacing %s",
        index + 1, parsed.word_count, len(parsed.cues), len(parsed.cues) - explicit, pacing(parsed, WORDS_PER_MINUTE),
    )
    return WrittenScript(index, lecture.plan.modules[index].title, parsed, frames, timings)
