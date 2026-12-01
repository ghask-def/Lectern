"""Quick slides the lecturer puts up while answering a question: a small graph, optionally with
BFS or DFS running on it, or a short list of points."""

import re

from app.lectures.simulators import simulate
from app.lectures.storyboard import (
    MAX_ASSET_NODES,
    AssetEdge,
    AssetNode,
    Frame,
    GraphAssetSpec,
    Layout,
    describe_layout,
    layout_graph,
)
from app.lectures.visuals import MAX_BULLETS, BulletItem, Bullets, Heading

SKETCH = "sketch"
_EDGE = re.compile(r"^\s*(\S+?)\s*(?:->|-|>|\s+to\s+|\s+|,)\s*(\S+)\s*$")


class SketchError(ValueError):
    pass


def build_sketch(title: str, nodes: list[str], edges: list[str], directed: bool, run: str,
                 start: str | None, points: list[str]) -> list[Frame]:
    heading = Heading(kind="heading", id="sketch-title", text=title)
    if not nodes and not edges:
        items = [point.strip() for point in points if point.strip()][:MAX_BULLETS]
        if not items:
            raise SketchError("A sketch needs nodes and edges for a graph, or points for a list.")
        bullets = Bullets(kind="bullets", id="points",
                          items=[BulletItem(id=f"point-{number}", text=text) for number, text in enumerate(items, 1)])
        return [Frame(index=0, caption=title, layout=Layout(kind="stack", elements=[heading, bullets]))]

    labels = list(dict.fromkeys(label.strip() for label in nodes if label.strip()))
    pairs = []
    for edge in edges:
        match = _EDGE.match(edge)
        if match is None:
            raise SketchError(f"Couldn't read the edge {edge!r}. Write edges like 'A-B'.")
        pairs.append(match.groups())
        labels += [label for label in match.groups() if label not in labels]
    if len(labels) > MAX_ASSET_NODES:
        raise SketchError(f"Keep a sketch to {MAX_ASSET_NODES} nodes or fewer.")

    node_id = {label: "node-" + re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-") for label in labels}
    asset_edges, seen = [], set()
    for source, target in pairs:
        edge_id = f"edge-{node_id[source][5:]}-{node_id[target][5:]}"
        key = (source, target) if directed else frozenset((source, target))
        if key in seen or source == target:
            continue
        seen.add(key)
        asset_edges.append(AssetEdge(id=edge_id, source=node_id[source], target=node_id[target], label=None))

    start_id = node_id.get((start or "").strip()) or node_id[labels[0]]
    graph = layout_graph(GraphAssetSpec(
        id="sketch-graph", directed=directed, root=start_id,
        nodes=[AssetNode(id=node_id[label], label=label) for label in labels], edges=asset_edges,
    ))
    if run in ("bfs", "dfs"):
        return simulate(run, graph, start_id, title)
    return [Frame(index=0, caption=title, layout=Layout(kind="stack", elements=[heading, graph]))]


def describe_sketch(frames: list[Frame]) -> str:
    lines = [f"It shows: {describe_layout(frames[0].layout)}."]
    if len(frames) > 1:
        lines.append("It plays these steps on its own while you talk:")
        lines += [f"{number}. {frame.caption}" for number, frame in enumerate(frames, 1)]
    return "\n".join(lines)
