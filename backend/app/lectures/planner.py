import logging
import time
from dataclasses import dataclass, field

from app import config
from app.lectures import prompts
from app.lectures.schemas import LecturePlan
from app.llm import LLMError, generate_structured, generate_text

DRAFT_EFFORT = "medium"
STRUCTURE_EFFORT = "low"
MIN_MINUTES = 10
MAX_MINUTES = 30
MIN_BEATS_PER_MINUTE = 1.5
BEAT_SLACK = 1

logger = logging.getLogger(__name__)


@dataclass
class PlanResult:
    draft: str
    plan: LecturePlan
    timings: dict[str, float] = field(default_factory=dict)


def plan_lecture(topic: str) -> PlanResult:
    timings = {}
    started = time.perf_counter()

    draft = timed(timings, "draft", lambda: generate_text(
        config.LECTURE_DRAFT_MODEL,
        system=prompts.DRAFT_SYSTEM,
        prompt=prompts.draft_prompt(topic),
        effort=DRAFT_EFFORT,
    ))

    plan = timed(timings, "structure", lambda: _structure(topic, draft))
    problems = pacing_problems(plan)
    if problems:
        logger.info("Plan failed pacing checks, retrying: %s", " ".join(problems))
        plan = timed(timings, "structure_retry", lambda: _structure(topic, draft, problems))
        problems = pacing_problems(plan)
        if problems:
            raise LLMError("The lecture plan didn't hold together: " + " ".join(problems))

    timings["total"] = round(time.perf_counter() - started, 1)
    logger.info("Planned %r in %.1fs %s", topic, timings["total"], timings)
    return PlanResult(draft=draft, plan=plan, timings=timings)


def timed(timings: dict[str, float], stage: str, call):
    started = time.perf_counter()
    try:
        return call()
    finally:
        timings[stage] = round(time.perf_counter() - started, 1)


def _structure(topic: str, draft: str, problems: list[str] | None = None) -> LecturePlan:
    return generate_structured(
        config.LECTURE_STRUCTURE_MODEL,
        LecturePlan,
        system=prompts.STRUCTURE_SYSTEM,
        prompt=prompts.structure_prompt(topic, draft, problems),
        effort=STRUCTURE_EFFORT,
    )


def pacing_problems(plan: LecturePlan) -> list[str]:
    problems = []

    if not MIN_MINUTES <= plan.total_minutes <= MAX_MINUTES:
        problems.append(
            f"total_minutes is {plan.total_minutes}, but it must be between "
            f"{MIN_MINUTES} and {MAX_MINUTES}."
        )

    if not plan.modules:
        problems.append("The plan has no modules.")
        return problems

    module_minutes = sum(module.minutes for module in plan.modules)
    if abs(module_minutes - plan.total_minutes) > 1:
        problems.append(
            f"Module minutes add up to {module_minutes}, but total_minutes is {plan.total_minutes}."
        )

    seen_ids = set()
    for number, module in enumerate(plan.modules, start=1):
        label = f'Module {number} ("{module.title}")'
        if module.minutes <= 0:
            problems.append(f"{label} has no time allotted.")
        min_beats = round(module.minutes * MIN_BEATS_PER_MINUTE)
        if len(module.beats) < min_beats - BEAT_SLACK:
            problems.append(
                f"{label} has {len(module.beats)} beats for {module.minutes} minutes. "
                f"Split it into at least {min_beats} beats with one idea each."
            )

        module_ids = set()
        for visualization in module.visualizations:
            if visualization.id in seen_ids:
                problems.append(f"Visualization id {visualization.id!r} is used more than once.")
            seen_ids.add(visualization.id)
            module_ids.add(visualization.id)

        for beat in module.beats:
            if beat.visualization_id is None:
                if beat.cursor:
                    problems.append(f"{label} has cursor cues on a beat that shows no visualization.")
            elif beat.visualization_id not in module_ids:
                problems.append(
                    f"{label} has a beat showing {beat.visualization_id!r}, "
                    "which isn't one of that module's visualizations."
                )

    return problems
