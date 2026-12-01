import { stateClasses } from "./state.js";

const PAD = 10;
const RADIUS = 6;
const ARROW = 3.2;
const BEND = 7;
const DRAW_STAGGER = 35;

export default function GraphView({ graph, look, wide }) {
  const width = wide ? 160 : 100;
  const height = 100;
  const positions = new Map(
    graph.nodes.map((node) => [
      node.id,
      {
        x: PAD + (node.x / 100) * (width - 2 * PAD),
        y: PAD + (node.y / 100) * (height - 2 * PAD),
      },
    ]),
  );
  const edgeKeys = new Set(graph.edges.map((edge) => `${edge.source}>${edge.target}`));

  return (
    <svg className="viz-graph-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Graph">
      {graph.edges.map((edge, index) => {
        const from = positions.get(edge.source);
        const to = positions.get(edge.target);
        if (!from || !to) return null;
        const twoWay = graph.directed && edgeKeys.has(`${edge.target}>${edge.source}`);
        const blocked = passesThrough(from, to, edge, positions);
        return (
          <Edge
            key={edge.id}
            edge={edge}
            from={from}
            to={to}
            bend={twoWay ? BEND : blocked ? BEND * 2 : 0}
            directed={graph.directed}
            look={look(edge.id)}
            delay={index * DRAW_STAGGER}
          />
        );
      })}
      {graph.nodes.map((node, index) => {
        const own = look(node.id);
        const { x, y } = positions.get(node.id);
        return (
          <g
            key={node.id}
            className={stateClasses(own, "viz-node")}
            style={{ "--draw-delay": `${index * DRAW_STAGGER}ms` }}
          >
            {own.highlighted && <circle className="viz-highlight-ring" cx={x} cy={y} r={RADIUS + 2} />}
            {own.focused && <circle className="viz-focus-ring" cx={x} cy={y} r={RADIUS + 2.6} />}
            {own.spotted && <circle className="viz-spot-ring" cx={x} cy={y} r={RADIUS + 1.6} />}
            <circle className="viz-node-circle" data-viz-id={node.id} cx={x} cy={y} r={RADIUS} />
            <text className="viz-node-label" x={x} y={y} dy="0.35em">
              {own.text ?? node.label}
            </text>
            {own.note && <SvgNote x={x} y={y - RADIUS - 4.5} text={own.note} />}
          </g>
        );
      })}
    </svg>
  );
}

function Edge({ edge, from, to, bend, directed, look, delay }) {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const length = Math.hypot(dx, dy) || 1;
  const control = {
    x: (from.x + to.x) / 2 + (-dy / length) * bend,
    y: (from.y + to.y) / 2 + (dx / length) * bend,
  };
  const start = towards(from, control, RADIUS);
  const tip = towards(to, control, RADIUS + 0.6);
  const end = directed ? towards(tip, control, ARROW) : tip;
  const path = bend
    ? `M ${start.x} ${start.y} Q ${control.x} ${control.y} ${end.x} ${end.y}`
    : `M ${start.x} ${start.y} L ${end.x} ${end.y}`;
  const middle = bend
    ? { x: (start.x + 2 * control.x + end.x) / 4, y: (start.y + 2 * control.y + end.y) / 4 }
    : { x: (start.x + end.x) / 2, y: (start.y + end.y) / 2 };

  return (
    <g className={stateClasses(look, "viz-edge")} style={{ "--draw-delay": `${delay}ms` }}>
      {(look.focused || look.highlighted || look.spotted) && <path className="viz-edge-focus" d={path} />}
      <path className="viz-edge-line" data-viz-id={edge.id} d={path} pathLength="1" />
      {/* Remounts on every state change, so the new color draws itself along the edge. */}
      {look.state !== "default" && look.state !== "muted" && (
        <path key={look.state} className="viz-edge-ink" d={path} pathLength="1" />
      )}
      {look.trace !== null && (
        <path
          key={look.trace}
          className={`viz-edge-trace${look.traceReverse ? " is-reverse" : ""}`}
          d={path}
          pathLength="1"
        />
      )}
      {directed && <polygon className="viz-edge-arrow" points={arrowHead(tip, control)} />}
      {edge.label && (
        <text className="viz-edge-label" x={middle.x} y={middle.y} dy="0.35em">
          {edge.label}
        </text>
      )}
      {look.note && <SvgNote x={middle.x} y={middle.y - 4} text={look.note} />}
    </g>
  );
}

// Whether a straight edge would run through another node, which would make it read as two edges.
function passesThrough(from, to, edge, positions) {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const lengthSquared = dx * dx + dy * dy || 1;
  for (const [id, point] of positions) {
    if (id === edge.source || id === edge.target) continue;
    const along = ((point.x - from.x) * dx + (point.y - from.y) * dy) / lengthSquared;
    if (along <= 0 || along >= 1) continue;
    const distance = Math.hypot(from.x + along * dx - point.x, from.y + along * dy - point.y);
    if (distance < RADIUS * 1.4) return true;
  }
  return false;
}

function towards(point, target, distance) {
  const dx = target.x - point.x;
  const dy = target.y - point.y;
  const length = Math.hypot(dx, dy) || 1;
  return { x: point.x + (dx / length) * distance, y: point.y + (dy / length) * distance };
}

function arrowHead(tip, control) {
  const dx = tip.x - control.x;
  const dy = tip.y - control.y;
  const length = Math.hypot(dx, dy) || 1;
  const ux = dx / length;
  const uy = dy / length;
  const baseX = tip.x - ux * ARROW;
  const baseY = tip.y - uy * ARROW;
  const half = ARROW * 0.6;
  return [
    `${tip.x},${tip.y}`,
    `${baseX - uy * half},${baseY + ux * half}`,
    `${baseX + uy * half},${baseY - ux * half}`,
  ].join(" ");
}

function SvgNote({ x, y, text }) {
  const width = Math.max(12, text.length * 2.05 + 5);
  return (
    <g className="viz-svg-note">
      <rect x={x - width / 2} y={y - 3.4} width={width} height={6.8} rx={3.4} />
      <text x={x} y={y} dy="0.35em">
        {text}
      </text>
    </g>
  );
}
