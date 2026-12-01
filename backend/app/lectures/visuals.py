from typing import Literal, Union

from pydantic import BaseModel, Field

MAX_BULLETS = 5
MAX_CODE_LINES = 16
MAX_GRAPH_NODES = 12


class Heading(BaseModel):
    kind: Literal["heading"]
    id: str
    text: str


class Text(BaseModel):
    kind: Literal["text"]
    id: str
    text: str
    style: Literal["body", "emphasis", "caption"]


class BulletItem(BaseModel):
    id: str
    text: str


class Bullets(BaseModel):
    kind: Literal["bullets"]
    id: str
    items: list[BulletItem]


class CodeLine(BaseModel):
    id: str
    text: str


class Code(BaseModel):
    kind: Literal["code"]
    id: str
    language: str
    lines: list[CodeLine]


class GraphNode(BaseModel):
    id: str
    label: str
    x: float = Field(description="0 (left) to 100 (right).")
    y: float = Field(description="0 (top) to 100 (bottom).")


class GraphEdge(BaseModel):
    id: str
    source: str = Field(description="Id of the node the edge starts at.")
    target: str = Field(description="Id of the node the edge ends at.")
    label: str | None


class Graph(BaseModel):
    kind: Literal["graph"]
    id: str
    directed: bool
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class ArrayCell(BaseModel):
    id: str
    value: str


class ArrayView(BaseModel):
    kind: Literal["array"]
    id: str
    label: str | None
    cells: list[ArrayCell]


class TableRow(BaseModel):
    id: str
    cells: list[str]


class Table(BaseModel):
    kind: Literal["table"]
    id: str
    columns: list[str]
    rows: list[TableRow]


class Math(BaseModel):
    kind: Literal["math"]
    id: str
    latex: str


Element = Union[Heading, Text, Bullets, Code, Graph, ArrayView, Table, Math]


class Change(BaseModel):
    target: str
    state: Literal["default", "active", "visited", "done", "highlight", "muted", "error"] | None
    text: str | None = Field(description="New label or value for the target, or null to keep it.")
    visible: bool | None = Field(description="Show or hide the target, or null to leave it.")


def element_ids(element: Element) -> list[str]:
    ids = [element.id]
    if isinstance(element, Bullets):
        ids += [item.id for item in element.items]
    elif isinstance(element, Code):
        ids += [line.id for line in element.lines]
    elif isinstance(element, Graph):
        ids += [node.id for node in element.nodes] + [edge.id for edge in element.edges]
    elif isinstance(element, ArrayView):
        ids += [cell.id for cell in element.cells]
    elif isinstance(element, Table):
        ids += [row.id for row in element.rows]
    return ids


def element_problems(element: Element, where: str) -> list[str]:
    problems = []
    if isinstance(element, Bullets) and len(element.items) > MAX_BULLETS:
        problems.append(f"{where}: {len(element.items)} bullets; keep it to {MAX_BULLETS} or fewer.")
    if isinstance(element, Code) and len(element.lines) > MAX_CODE_LINES:
        problems.append(f"{where}: {len(element.lines)} code lines; keep it to {MAX_CODE_LINES} or fewer.")
    if isinstance(element, Graph):
        if len(element.nodes) > MAX_GRAPH_NODES:
            problems.append(f"{where}: {len(element.nodes)} graph nodes; keep it to {MAX_GRAPH_NODES} or fewer.")
        node_ids = {node.id for node in element.nodes}
        for edge in element.edges:
            if edge.source not in node_ids or edge.target not in node_ids:
                problems.append(f"{where}: edge {edge.id!r} connects nodes that don't exist.")
        for node in element.nodes:
            if not (0 <= node.x <= 100 and 0 <= node.y <= 100):
                problems.append(f"{where}: node {node.id!r} is outside the 0 to 100 grid.")
    return problems
