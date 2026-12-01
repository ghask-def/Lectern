"""The visual side of a lecture: shared graph assets and each module's sequence of frames.

The storyboard model describes a module as a few shots (slides, algorithm simulations, and
step-by-step changes). Code expands those into numbered frames. A frame either puts a new
layout on screen or changes the one already there, so animation is just flipping frames.
"""

from collections import deque
from typing import Literal, Union

from pydantic import BaseModel, Field

from app.lectures.visuals import (
    ArrayView,
    Bullets,
    Change,
    Code,
    Element,
    Graph,
    GraphEdge,
    GraphNode,
    Heading,
    Math,
    Table,
    Text,
    element_ids,
    element_problems,
)

MAX_ASSET_NODES = 12
MAX_ELEMENTS_PER_LAYOUT = 4
SIMULATION_ALGORITHMS = ("bfs", "dfs")


# What the storyboard model writes.

class AssetNode(BaseModel):
    id: str = Field(description="node- plus the label in lowercase, like node-a.")
    label: str = Field(description="One or two characters or a short word.")


class AssetEdge(BaseModel):
    id: str = Field(description="edge-<source label>-<target label> in lowercase, like edge-a-b.")
    source: str
    target: str
    label: str | None


class GraphAssetSpec(BaseModel):
    id: str = Field(description="Short lowercase id, like g1 or deps.")
    directed: bool
    root: str | None = Field(description="Node id to draw at the top, usually where traversals start.")
    nodes: list[AssetNode]
    edges: list[AssetEdge] = Field(description="Listed in the order neighbors should be explored.")


class GraphRef(BaseModel):
    kind: Literal["graph"]
    asset: str = Field(description="Id of a graph asset, existing or defined in new_assets.")


SpecElement = Union[Heading, Text, Bullets, Code, GraphRef, ArrayView, Table, Math]


class Shot(BaseModel):
    kind: Literal["slide", "simulation", "changes"]
    caption: str = Field(description="A few words on what this shows.")
    layout: Literal["stack", "split", "scene"] | None = Field(
        description="slide only. stack: top to bottom. split: heading, then two elements side by side. "
                    "scene: heading, a graph or code large on the left, and up to two arrays or tables beside it."
    )
    elements: list[SpecElement] | None = Field(description="slide only.")
    hidden: list[str] | None = Field(description="slide only: ids that start hidden, to reveal later with changes shots.")
    algorithm: Literal["bfs", "dfs"] | None = Field(description="simulation only.")
    asset: str | None = Field(description="simulation only: the graph asset to run on.")
    start: str | None = Field(description="simulation only: id of the start node.")
    title: str | None = Field(description="simulation only: heading shown above it.")
    changes: list[Change] | None = Field(description="changes only: what changes on the current screen.")


class StoryboardSpec(BaseModel):
    new_assets: list[GraphAssetSpec] = Field(
        description="Graphs this module introduces. Reuse existing assets for the same example instead of redefining them."
    )
    shots: list[Shot]


# What the rest of the system uses.

class Layout(BaseModel):
    kind: Literal["title", "stack", "split", "scene"]
    elements: list[Element]
    hidden: list[str] = Field(default_factory=list)


class Frame(BaseModel):
    index: int
    caption: str
    layout: Layout | None = None
    changes: list[Change] = Field(default_factory=list)


# Graph layout.

def layout_graph(spec: GraphAssetSpec) -> Graph:
    """Lays the graph out in layers by distance from the root, ordered to reduce crossings."""
    ids = [node.id for node in spec.nodes]
    neighbors = {node_id: [] for node_id in ids}
    for edge in spec.edges:
        if edge.source in neighbors and edge.target in neighbors:
            neighbors[edge.source].append(edge.target)
            neighbors[edge.target].append(edge.source)

    depth: dict[str, int] = {}
    if spec.directed and spec.root in neighbors:
        # Follow the arrows first, so a node sits below the node that points to it.
        forward = {node_id: [] for node_id in ids}
        for edge in spec.edges:
            if edge.source in forward and edge.target in forward:
                forward[edge.source].append(edge.target)
        depth[spec.root] = 0
        queue = deque([spec.root])
        while queue:
            current = queue.popleft()
            for other in forward[current]:
                if other not in depth:
                    depth[other] = depth[current] + 1
                    queue.append(other)
        queue = deque(sorted(depth, key=depth.get))
        while queue:
            current = queue.popleft()
            for other in neighbors[current]:
                if other not in depth:
                    depth[other] = depth[current] + 1
                    queue.append(other)
    roots = ([spec.root] if spec.root in neighbors else []) + ids
    for root in roots:
        if root in depth:
            continue
        depth[root] = (max(depth.values()) + 1) if depth else 0
        queue = deque([root])
        while queue:
            current = queue.popleft()
            for other in neighbors[current]:
                if other not in depth:
                    depth[other] = depth[current] + 1
                    queue.append(other)

    layers: list[list[str]] = [[] for _ in range(max(depth.values(), default=0) + 1)]
    for node_id in ids:
        layers[depth[node_id]].append(node_id)

    order = {node_id: index for layer in layers for index, node_id in enumerate(layer)}
    for _ in range(4):
        for layer in layers[1:]:
            def barycenter(node_id: str) -> float:
                above = [order[other] for other in neighbors[node_id] if depth[other] < depth[node_id]]
                return sum(above) / len(above) if above else order[node_id]
            layer.sort(key=barycenter)
            for index, node_id in enumerate(layer):
                order[node_id] = index

    widest = max(len(layer) for layer in layers)
    positions = {}
    for level, layer in enumerate(layers):
        y = 50.0 if len(layers) == 1 else 10 + 80 * level / (len(layers) - 1)
        span = 80 * (len(layer) - 1) / max(1, widest - 1) if widest > 1 else 0
        for index, node_id in enumerate(layer):
            x = 50.0 if len(layer) == 1 else 50 - span / 2 + span * index / (len(layer) - 1)
            positions[node_id] = (round(x, 1), round(y, 1))

    return Graph(
        kind="graph",
        id=spec.id,
        directed=spec.directed,
        nodes=[GraphNode(id=node.id, label=node.label, x=positions[node.id][0], y=positions[node.id][1])
               for node in spec.nodes],
        edges=[GraphEdge(id=edge.id, source=edge.source, target=edge.target, label=edge.label)
               for edge in spec.edges],
    )


def asset_problems(spec: GraphAssetSpec, existing: dict[str, Graph]) -> list[str]:
    where = f"Asset {spec.id!r}"
    problems = []
    if spec.id in existing:
        problems.append(f"{where} already exists. Reference it instead of redefining it.")
    if not spec.nodes:
        problems.append(f"{where} has no nodes.")
    if len(spec.nodes) > MAX_ASSET_NODES:
        problems.append(f"{where} has {len(spec.nodes)} nodes; keep it to {MAX_ASSET_NODES} or fewer.")
    node_ids = [node.id for node in spec.nodes]
    if len(set(node_ids)) != len(node_ids):
        problems.append(f"{where} repeats a node id.")
    edge_ids = [edge.id for edge in spec.edges]
    if len(set(edge_ids)) != len(edge_ids):
        problems.append(f"{where} repeats an edge id.")
    for edge in spec.edges:
        if edge.source not in node_ids or edge.target not in node_ids:
            problems.append(f"{where}: edge {edge.id!r} connects nodes that don't exist.")
    if spec.root is not None and spec.root not in node_ids:
        problems.append(f"{where}: root {spec.root!r} isn't one of its nodes.")
    return problems


# Expanding shots into frames.

def expand(spec: StoryboardSpec, assets: dict[str, Graph]) -> tuple[list[Frame], list[str]]:
    """Turns shots into frames. `assets` must already include the spec's new assets."""
    from app.lectures.simulators import simulate

    frames: list[Frame] = []
    problems: list[str] = []
    current_ids: set[str] | None = None

    for number, shot in enumerate(spec.shots, start=1):
        where = f"Shot {number} ({shot.kind})"
        if shot.kind == "slide":
            elements, element_issues = _resolve_elements(shot.elements or [], assets, where)
            problems += element_issues
            if not elements:
                problems.append(f"{where} has no elements.")
                continue
            if len(elements) > MAX_ELEMENTS_PER_LAYOUT:
                problems.append(f"{where} has {len(elements)} elements; keep it to {MAX_ELEMENTS_PER_LAYOUT} or fewer.")
            side_by_side = [element for element in elements if not isinstance(element, Heading)]
            if shot.layout == "scene" and not any(isinstance(element, (Graph, Code)) for element in elements):
                problems.append(f"{where} is a scene without a graph or code to put on the left; use stack or split.")
            if shot.layout == "split" and len(side_by_side) > 2:
                problems.append(f"{where} is a split with {len(side_by_side)} elements side by side; a split holds a heading and two.")
            ids = [element_id for element in elements for element_id in element_ids(element)]
            duplicates = sorted({element_id for element_id in ids if ids.count(element_id) > 1})
            if duplicates:
                problems.append(f"{where} uses these ids more than once: {', '.join(duplicates)}.")
            unknown_hidden = sorted(set(shot.hidden or []) - set(ids))
            if unknown_hidden:
                problems.append(f"{where} hides ids it doesn't contain: {', '.join(unknown_hidden)}.")
            current_ids = set(ids)
            layout = Layout(kind=shot.layout or "stack", elements=elements, hidden=list(shot.hidden or []))
            frames.append(Frame(index=len(frames), caption=shot.caption, layout=layout))

        elif shot.kind == "simulation":
            graph = assets.get(shot.asset or "")
            if graph is None:
                problems.append(f"{where} runs on asset {shot.asset!r}, which doesn't exist.")
                continue
            if shot.algorithm not in SIMULATION_ALGORITHMS:
                problems.append(f"{where} needs an algorithm: one of {', '.join(SIMULATION_ALGORITHMS)}.")
                continue
            if shot.start not in {node.id for node in graph.nodes}:
                problems.append(f"{where} starts at {shot.start!r}, which isn't a node of {graph.id}.")
                continue
            simulated = simulate(shot.algorithm, graph, shot.start, shot.title or shot.caption)
            for frame in simulated:
                frames.append(frame.model_copy(update={"index": len(frames)}))
            current_ids = {element_id for element in simulated[0].layout.elements for element_id in element_ids(element)}

        else:
            if current_ids is None:
                problems.append(f"{where} comes before anything is on screen.")
                continue
            if not shot.changes:
                problems.append(f"{where} doesn't change anything.")
                continue
            unknown = sorted({change.target for change in shot.changes} - current_ids)
            if unknown:
                problems.append(f"{where} changes ids that aren't on screen: {', '.join(unknown)}.")
                continue
            frames.append(Frame(index=len(frames), caption=shot.caption, changes=shot.changes))

    if not frames:
        problems.append("The storyboard has no frames.")
    return frames, problems


def _resolve_elements(elements: list, assets: dict[str, Graph], where: str) -> tuple[list[Element], list[str]]:
    resolved, problems = [], []
    for element in elements:
        if isinstance(element, GraphRef):
            graph = assets.get(element.asset)
            if graph is None:
                problems.append(f"{where} shows asset {element.asset!r}, which doesn't exist.")
                continue
            resolved.append(graph)
        else:
            problems += element_problems(element, where)
            resolved.append(element)
    return resolved, problems


# Helpers for describing frames to the writer and the agent.

def layout_at(frames: list[Frame], index: int) -> Layout | None:
    for frame in reversed(frames[:index + 1]):
        if frame.layout is not None:
            return frame.layout
    return None


def ids_at(frames: list[Frame], index: int) -> set[str]:
    layout = layout_at(frames, index)
    if layout is None:
        return set()
    return {element_id for element in layout.elements for element_id in element_ids(element)}


def describe_layout(layout: Layout) -> str:
    parts = []
    for element in layout.elements:
        if isinstance(element, Heading):
            parts.append(f'heading "{element.text}" (id {element.id})')
        elif isinstance(element, Text):
            parts.append(f'text "{element.text}" (id {element.id})')
        elif isinstance(element, Bullets):
            items = "; ".join(f'{item.id}: "{item.text}"' for item in element.items)
            parts.append(f"bullets (id {element.id}) with {items}")
        elif isinstance(element, Code):
            lines = "; ".join(f"{line.id}: {line.text.strip()}" for line in element.lines if line.text.strip())
            parts.append(f"{element.language} code (id {element.id}), lines {lines}")
        elif isinstance(element, Graph):
            nodes = ", ".join(f"{node.label} ({node.id})" for node in element.nodes)
            edges = ", ".join(edge.id for edge in element.edges)
            kind = "directed graph" if element.directed else "graph"
            parts.append(f"{kind} {element.id} with nodes {nodes}; edges {edges}")
        elif isinstance(element, ArrayView):
            label = f' "{element.label}"' if element.label else ""
            parts.append(f"array{label} (id {element.id}), cells {element.cells[0].id} to {element.cells[-1].id}"
                         if element.cells else f"array{label} (id {element.id})")
        elif isinstance(element, Table):
            rows = ", ".join(row.id for row in element.rows)
            parts.append(f"table (id {element.id}) with columns {', '.join(element.columns)}; rows {rows}")
        elif isinstance(element, Math):
            parts.append(f"formula (id {element.id})")
    if layout.hidden:
        parts.append(f"starting hidden: {', '.join(layout.hidden)}")
    return "; ".join(parts)


def describe_frames(frames: list[Frame]) -> str:
    lines = []
    for frame in frames:
        if frame.layout is not None:
            lines.append(f"Frame {frame.index + 1}: NEW SCREEN, {frame.caption}. Shows: {describe_layout(frame.layout)}")
        else:
            lines.append(f"Frame {frame.index + 1}: {frame.caption}")
    return "\n".join(lines)
