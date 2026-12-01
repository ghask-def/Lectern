import re
from dataclasses import dataclass, field

from app.lectures.schemas import Cue, Segment
from app.lectures.storyboard import Frame, ids_at, layout_at
from app.lectures.visuals import ArrayView, Code, Graph, Table

CUE_PATTERN = re.compile(r"\[\[(.*?)\]\]", re.DOTALL)
_MARK = "\ue000"
_ID = r"[A-Za-z0-9][\w-]*"
_CUE_FORMS = {
    "frame": re.compile(r"frame\s+(\d+)"),
    "next": re.compile(r"next"),
    "play": re.compile(r"play\s+(\d+)"),
    "point": re.compile(rf"point\s+({_ID})"),
    "highlight": re.compile(rf"highlight\s+({_ID})"),
    "trace": re.compile(rf"trace\s+({_ID})"),
    "note": re.compile(rf'note\s+({_ID})\s+"([^"]+)"'),
    "clear": re.compile(r"clear"),
}
_ELEMENT_VERBS = {"point", "highlight", "trace", "note"}

_SPEECH_PROBLEMS = [
    (re.compile(r"`"), "backticks"),
    (re.compile(r"\*"), "asterisks"),
    (re.compile(r"(^|\n)\s*(#|-|\d+\.)\s"), "headings or list markers"),
    (re.compile(r"->|=>|==|!=|<=|>=|\+=|\+\+"), "code operators"),
    (re.compile(r"\b[A-Za-z]+\("), "function-call or big-O notation like f( or O("),
    (re.compile(r"\b\w+_\w+\b"), "snake_case identifiers"),
    (re.compile(r"\[|\]|\{|\}"), "brackets"),
]


@dataclass
class ParsedScript:
    script: str
    spoken_text: str
    cues: list[Cue]
    segments: list[Segment]
    word_starts: list[int]
    errors: list[str] = field(default_factory=list)

    @property
    def word_count(self) -> int:
        return len(self.word_starts)

    @property
    def actions(self) -> int:
        return sum(1 for cue in self.cues if cue.verb != "clear")


def parse_script(script: str, frames: list[Frame], start_frame: int | None = None) -> ParsedScript:
    """Splits narration into spoken text and cues. Cues that don't fit the storyboard are dropped
    and reported in `errors`. Pointing cues are added where the narration names something on
    screen without pointing at it."""
    matches = list(CUE_PATTERN.finditer(script))
    marked = CUE_PATTERN.sub(_MARK, script)

    words: list[str] = []
    paragraph_starts: set[int] = set()
    anchors: list[int] = []
    for paragraph in re.split(r"\n\s*\n", marked):
        first_word = True
        for token in paragraph.split():
            word = ""
            for position, piece in enumerate(token.split(_MARK)):
                if position:
                    anchors.append(len(words) + (1 if word else 0))
                word += piece
            if word and words and not first_word and not any(char.isalnum() for char in word):
                words[-1] += word
            elif word:
                if first_word and words:
                    paragraph_starts.add(len(words))
                first_word = False
                words.append(word)

    spoken = ""
    word_starts = []
    for index, word in enumerate(words):
        if index:
            spoken += "\n\n" if index in paragraph_starts else " "
        word_starts.append(len(spoken))
        spoken += word

    def offset_at(word_index: int) -> int:
        return word_starts[word_index] if word_index < len(word_starts) else len(spoken)

    cues, errors = _read_cues(matches, anchors, offset_at, frames, start_frame)
    cues = _add_auto_cues(spoken, word_starts, cues, frames, start_frame)
    return ParsedScript(script, spoken, cues, build_segments(spoken, word_starts, cues), word_starts, errors)


def build_segments(spoken: str, word_starts: list[int], cues: list[Cue]) -> list[Segment]:
    def offset_at(word_index: int) -> int:
        return word_starts[word_index] if word_index < len(word_starts) else len(spoken)

    segments, cursor = [], 0
    for number, cue in enumerate(cues):
        if cue.word_index > cursor:
            segments.append(Segment(type="text", text=spoken[offset_at(cursor):offset_at(cue.word_index)]))
            cursor = cue.word_index
        segments.append(Segment(type="cue", cue=number))
    if cursor < len(word_starts):
        segments.append(Segment(type="text", text=spoken[offset_at(cursor):]))
    return segments


def _read_cues(matches, anchors, offset_at, frames: list[Frame], start_frame: int | None):
    cues: list[Cue] = []
    errors: list[str] = []
    current = start_frame
    last = len(frames) - 1

    for match, anchor in zip(matches, anchors):
        raw = match.group(0)
        body = match.group(1).strip().replace("\u201c", '"').replace("\u201d", '"')
        verb = body.split(maxsplit=1)[0].lower() if body else ""
        form = _CUE_FORMS.get(verb)
        parsed = form.fullmatch(body) if form else None
        target = text = play_to = None

        if parsed is None:
            errors.append(f"{raw} isn't a valid cue.")
            continue
        if verb == "frame":
            number = int(parsed.group(1)) - 1
            if not 0 <= number <= last:
                errors.append(f"{raw}: there's no frame {number + 1}.")
                continue
            current = number
        elif verb == "next":
            if current is not None and current >= last:
                errors.append(f"{raw} comes after the last frame.")
                continue
            current = 0 if current is None else current + 1
        elif verb == "play":
            number = int(parsed.group(1)) - 1
            if not 0 <= number <= last or (current is not None and number <= current):
                errors.append(f"{raw} doesn't play forward to a real frame.")
                continue
            play_to = number
            current = number
        elif verb in _ELEMENT_VERBS:
            target = parsed.group(1)
            text = parsed.group(2) if verb == "note" else None
            if current is None:
                errors.append(f"{raw} points at something before anything is on screen.")
                continue
            if target not in ids_at(frames, current):
                errors.append(f"{raw}: {target} isn't on screen at frame {current + 1}.")
                continue

        cues.append(Cue(
            verb=verb, target=target, text=text, frame=current, play_to=play_to, auto=False,
            word_index=anchor, char_offset=offset_at(anchor), raw=raw,
        ))
    return cues, errors


@dataclass
class _Mention:
    pattern: re.Pattern
    target: str
    verb: str = "point"
    reverse: bool = False


_NUMBER_WORDS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
                 "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen"]


def _label_pattern(label: str) -> str:
    escaped = re.escape(label)
    if len(label) == 1 and label.isupper():
        # A lone capital letter only counts as "node B", "B's", mid-sentence ("from B"), or at the
        # start of a sentence. "A" and "I" at a sentence start are ordinary words.
        forms = [rf"nodes?\s+{escaped}\b", rf"{escaped}(?=['\u2019]s\b)", rf"(?<=[a-z,] ){escaped}\b"]
        if label not in ("A", "I"):
            forms.append(rf"(?:(?<=[.!?] )|(?<=\n)|(?<!.)){escaped}\b")
        return "|".join(forms)
    return rf"{escaped}\b"


def _hidden_at(frames: list[Frame], frame: int) -> set[str]:
    hidden: set[str] = set()
    for current in range(frame, -1, -1):
        if frames[current].layout is not None:
            hidden = set(frames[current].layout.hidden)
            for later in frames[current:frame + 1]:
                for change in later.changes:
                    if change.visible is True:
                        hidden.discard(change.target)
                    elif change.visible is False:
                        hidden.add(change.target)
            break
    return hidden


def _mentions(frames: list[Frame], frame: int) -> list[_Mention]:
    """Phrases that name something on screen, longest first: edges ("from A to B"), then nodes,
    structures ("the queue"), and lines of code ("line 3")."""
    layout = layout_at(frames, frame)
    if layout is None:
        return []
    hidden = _hidden_at(frames, frame)
    edges: list[_Mention] = []
    found: list[_Mention] = []
    for element in layout.elements:
        if element.id in hidden:
            continue
        if isinstance(element, Graph):
            label = {node.id: node.label for node in element.nodes}
            for edge in element.edges:
                if edge.id in hidden or edge.source not in label or edge.target not in label:
                    continue
                directions = [(edge.source, edge.target, False)]
                if not element.directed:
                    directions.append((edge.target, edge.source, True))
                for source, target, reverse in directions:
                    a, b = re.escape(label[source]), re.escape(label[target])
                    edges.append(_Mention(re.compile(rf"(?:from|edge)\s+(?:node\s+)?{a}\s+(?:to|into|over to)\s+(?:node\s+)?{b}\b"),
                                          edge.id, "trace", reverse))
                    edges.append(_Mention(re.compile(rf"between\s+(?:nodes?\s+)?{a}\s+and\s+{b}\b"), edge.id))
            for node in element.nodes:
                if node.id not in hidden:
                    found.append(_Mention(re.compile(_label_pattern(node.label)), node.id))
        elif isinstance(element, ArrayView) and element.label:
            full = element.label.lower()
            last = full.split()[-1]
            names = "|".join(dict.fromkeys(re.escape(name) for name in (full, last)))
            found.append(_Mention(re.compile(rf"the (?:{names})\b", re.IGNORECASE), element.id))
        elif isinstance(element, Table):
            found.append(_Mention(re.compile(r"the (?:distance |parent )?table\b", re.IGNORECASE), element.id))
        elif isinstance(element, Code):
            for number, line in enumerate(element.lines[:len(_NUMBER_WORDS)], start=1):
                if line.id not in hidden:
                    found.append(_Mention(re.compile(rf"line (?:{number}|{_NUMBER_WORDS[number - 1]})\b", re.IGNORECASE), line.id))
    return edges + found


# An automatic mark gives way to an explicit cue on the same thing this close ahead (in characters).
EXPLICIT_AHEAD_CHARS = 40
# "B and C" or "B, C, and D": names this close together light up as one group.
JOIN_WORDS = 5
_CLAUSE_BREAK = re.compile(r"[.!?;:]\s")


def _add_auto_cues(spoken: str, word_starts: list[int], cues: list[Cue], frames: list[Frame],
                   start_frame: int | None) -> list[Cue]:
    """Marks what the narration names: a node, an edge, a structure, a line of code. Names said
    together are joined into one group, so "B and C" lights both."""
    if not frames:
        return cues
    explicit = [(cue.char_offset, cue.target) for cue in cues if cue.verb in _ELEMENT_VERBS]
    patterns: dict[int, list[_Mention]] = {}
    added: list[Cue] = []
    cue_index, frame = 0, start_frame
    group: set[str] = set()
    last: tuple[int, int] | None = None

    for word_index, start in enumerate(word_starts):
        while cue_index < len(cues) and cues[cue_index].char_offset <= start:
            cue = cues[cue_index]
            if cue.frame != frame or cue.verb in ("frame", "next", "play", "clear"):
                group, last = set(), None
            frame = cue.frame
            cue_index += 1
        if frame is None:
            continue
        if frame not in patterns:
            patterns[frame] = _mentions(frames, frame)
        for mention in patterns[frame]:
            match = mention.pattern.match(spoken, start)
            if match is None:
                continue
            target = mention.target
            if any(other == target and 0 <= offset - start <= EXPLICIT_AHEAD_CHARS for offset, other in explicit):
                break
            if mention.verb == "trace":
                # Following an edge starts a fresh group with the nodes it names.
                group, last = set(), None
            together = (last is not None and word_index - last[0] <= JOIN_WORDS
                        and not _CLAUSE_BREAK.search(spoken, last[1], start))
            if together and target in group:
                last = (word_index, match.end())
                break
            if not together:
                group = set()
            if mention.verb == "point":
                group.add(target)
                last = (word_index, match.end())
            added.append(Cue(
                verb=mention.verb, target=target, text="reverse" if mention.reverse else None, frame=frame,
                play_to=None, auto=True, join=together and mention.verb == "point",
                word_index=word_index, char_offset=start, raw=f"[[{mention.verb} {target}]]",
            ))
            break

    return sorted(cues + added, key=lambda cue: (cue.word_index, cue.auto))


def auto_marks(text: str, frames: list[Frame], frame: int) -> list[Cue]:
    """The marks for free text spoken over a frame, like the lecturer's live answers."""
    word_starts = [match.start() for match in re.finditer(r"\S+", text)]
    return _add_auto_cues(text, word_starts, [], frames, frame)


def pacing(parsed: ParsedScript, words_per_minute: float) -> dict[str, float]:
    """How lively the screen is while this narration plays, measured in seconds of speech."""
    seconds_per_word = 60 / words_per_minute
    moves = [cue.word_index for cue in parsed.cues if cue.verb in ("frame", "next", "play")]
    marks = [cue for cue in parsed.cues if cue.verb in _ELEMENT_VERBS]

    def longest_gap(points: list[int]) -> float:
        edges = sorted({0, parsed.word_count, *points})
        return round(max((later - earlier for earlier, later in zip(edges, edges[1:])), default=0) * seconds_per_word, 1)

    minutes = max(parsed.word_count * seconds_per_word / 60, 1e-9)
    return {
        "frame_changes": len(moves),
        "seconds_per_frame_change": round(parsed.word_count * seconds_per_word / max(1, len(moves)), 1),
        "longest_still_seconds": longest_gap(moves),
        "longest_quiet_seconds": longest_gap(moves + [cue.word_index for cue in marks]),
        "marks_per_minute": round(len(marks) / minutes, 1),
        "automatic_marks_per_minute": round(sum(1 for cue in marks if cue.auto) / minutes, 1),
    }


def style_problems(parsed: ParsedScript, target_words: int) -> list[str]:
    problems = []
    for pattern, label in _SPEECH_PROBLEMS:
        found = [match.group(0).strip() for match in pattern.finditer(parsed.spoken_text)]
        if found:
            problems.append(f"The spoken text contains {label} ({', '.join(dict.fromkeys(found[:3]))}).")
    low, high = round(target_words * 0.7), round(target_words * 1.35)
    if not low <= parsed.word_count <= high:
        problems.append(f"The narration is {parsed.word_count} words; the target was about {target_words}.")
    return problems


def clean_speech(script: str) -> str:
    """Strips stray markdown that would otherwise be read aloud, leaving cues untouched."""
    pieces = CUE_PATTERN.split(script)
    for index in range(0, len(pieces), 2):
        pieces[index] = re.sub(r"[`*]", "", pieces[index])
        pieces[index] = re.sub(r"(^|\n)[ \t]*#+[ \t]*", r"\1", pieces[index])
    return "".join(
        piece if index % 2 == 0 else f"[[{piece}]]" for index, piece in enumerate(pieces)
    )


_SENTENCE_END = re.compile(r"""[.!?]+["'\u201d\u2019)]*(?=\s)""")


def paragraph_spans(spoken_text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for match in re.finditer(r"\n\n", spoken_text):
        spans.append((start, match.start()))
        start = match.end()
    if start < len(spoken_text):
        spans.append((start, len(spoken_text)))
    return spans


def sentence_spans(spoken_text: str) -> list[tuple[int, int]]:
    spans = []
    for paragraph_start, paragraph_end in paragraph_spans(spoken_text):
        start = paragraph_start
        paragraph = spoken_text[paragraph_start:paragraph_end]
        for match in _SENTENCE_END.finditer(paragraph):
            end = paragraph_start + match.end()
            spans.append((start, end))
            start = end + 1
        if start < paragraph_end:
            spans.append((start, paragraph_end))
    return spans
