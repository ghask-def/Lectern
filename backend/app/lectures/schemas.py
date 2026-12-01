from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.lectures.storyboard import Frame
from app.lectures.visuals import Graph

MAX_TOPIC_LENGTH = 2000


class LectureRequest(BaseModel):
    topic: str

    @field_validator("topic")
    @classmethod
    def clean_topic(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter a topic.")
        if len(value) > MAX_TOPIC_LENGTH:
            raise ValueError(f"Keep the topic under {MAX_TOPIC_LENGTH} characters.")
        return value


class CursorCue(BaseModel):
    action: Literal["point", "highlight", "annotate"]
    target: str = Field(
        description="The exact element on the visualization, e.g. 'the 7 in row 2' or 'line 4 of the code'."
    )
    note: str | None = Field(
        description="Short temporary text or label to place on the visual. Null when the cue needs no text."
    )


class Beat(BaseModel):
    explanation: str = Field(
        description="What the lecturer actually says and explains in this step, concise but complete, in a natural voice."
    )
    visualization_id: str | None = Field(
        description="Id of a visualization from this module shown during this beat, or null."
    )
    cursor: list[CursorCue] = Field(
        description="Cursor actions on the shown visualization during this beat. Empty when not useful or when no visualization is shown."
    )


class Visualization(BaseModel):
    id: str = Field(description="Unique across the lecture, e.g. 'm2-v1'.")
    kind: Literal["slides", "animation"]
    title: str
    purpose: str = Field(description="What this visual helps the learner see or understand.")
    spec: str = Field(
        description="Concrete build spec. For slides: each slide's content, including exact code or text. For an animation: the starting state and each step of what changes."
    )


class Module(BaseModel):
    title: str
    goal: str = Field(description="What the learner understands by the end of this module.")
    minutes: int
    visualizations: list[Visualization]
    beats: list[Beat]
    transition: str | None = Field(
        description="How this module hands off to the next one. Null for the final module."
    )


class LecturePlan(BaseModel):
    title: str
    summary: str = Field(description="Two or three sentences on what the lecture covers and why it's worth watching.")
    audience: str = Field(description="Background the lecture assumes.")
    learning_objectives: list[str]
    total_minutes: int
    modules: list[Module]


class Cue(BaseModel):
    verb: str
    target: str | None
    text: str | None
    frame: int | None
    play_to: int | None
    auto: bool
    # An automatic mark that joins the one just before it, as in "B and C".
    join: bool = False
    word_index: int
    char_offset: int
    raw: str


class Segment(BaseModel):
    type: Literal["text", "cue"]
    text: str | None = None
    cue: int | None = None


class GeneratedModule(BaseModel):
    index: int
    title: str
    script: str
    spoken_text: str
    cues: list[Cue]
    segments: list[Segment]
    frames: list[Frame]
    word_count: int
    estimated_minutes: float
    timings: dict[str, float]
    pacing: dict[str, float] = Field(default_factory=dict)


class StoredLecture(BaseModel):
    id: str
    user_id: str
    topic: str
    created_at: datetime
    draft_model: str
    structure_model: str
    draft: str
    plan: LecturePlan
    timings: dict[str, float]
    assets: list[Graph] = Field(default_factory=list)
    modules: list[GeneratedModule] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def drop_old_modules(cls, data):
        # Modules saved before the storyboard existed can't be played, so they're regenerated.
        if isinstance(data, dict) and data.get("modules"):
            modules = [module for module in data["modules"] if isinstance(module, dict) and "frames" in module]
            if len(modules) != len(data["modules"]):
                data = {**data, "modules": [], "assets": []}
        return data


class LectureSummary(BaseModel):
    id: str
    topic: str
    title: str
    total_minutes: int
    module_count: int
    modules_ready: int
    created_at: datetime


class LectureResponse(BaseModel):
    id: str
    plan: LecturePlan


class LectureSessionResponse(BaseModel):
    url: str
    token: str
    room: str
