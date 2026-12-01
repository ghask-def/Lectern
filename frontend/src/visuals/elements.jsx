import katex from "katex";
import "katex/dist/katex.min.css";

import GraphView from "./GraphView.jsx";
import { stateClasses } from "./state.js";

export default function Element({ element, look, wide }) {
  const own = look(element.id);
  const className = stateClasses(own, `viz-el viz-${element.kind}`);
  const note = own.note && <Note text={own.note} />;

  switch (element.kind) {
    case "heading":
      return (
        <h2 className={className} data-viz-id={element.id}>
          {own.text ?? element.text}
          {note}
        </h2>
      );
    case "text":
      return (
        <p className={`${className} viz-text-${element.style}`} data-viz-id={element.id}>
          {own.text ?? element.text}
          {note}
        </p>
      );
    case "bullets":
      return (
        <ul className={className} data-viz-id={element.id}>
          {element.items.map((item) => (
            <Part key={item.id} as="li" id={item.id} look={look} base="viz-bullet">
              {(text) => text ?? item.text}
            </Part>
          ))}
          {note}
        </ul>
      );
    case "code":
      return (
        <div className={className} data-viz-id={element.id}>
          <pre>
            {element.lines.map((line, index) => (
              <Part key={line.id} as="div" id={line.id} look={look} base="viz-code-line">
                {(text) => (
                  <>
                    <span className="viz-code-number" aria-hidden="true">
                      {index + 1}
                    </span>
                    <code>{text ?? (line.text || " ")}</code>
                  </>
                )}
              </Part>
            ))}
          </pre>
          {note}
        </div>
      );
    case "graph":
      return (
        <div className={className} data-viz-id={element.id}>
          <GraphView graph={element} look={look} wide={wide} />
        </div>
      );
    case "array":
      return (
        <div className={className} data-viz-id={element.id}>
          {element.label && <span className="viz-array-label">{element.label}</span>}
          <div className="viz-array-cells">
            {element.cells.map((cell, index) => (
              <Part key={cell.id} as="div" id={cell.id} look={look} base="viz-cell">
                {(text) => (
                  <>
                    <span key={text ?? cell.value} className="viz-cell-value">
                      {text ?? cell.value}
                    </span>
                    <span className="viz-cell-index">{index}</span>
                  </>
                )}
              </Part>
            ))}
          </div>
          {note}
        </div>
      );
    case "table":
      return (
        <div className={className} data-viz-id={element.id}>
          <table>
            <thead>
              <tr>
                {element.columns.map((column, index) => (
                  <th key={index}>{column}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {element.rows.map((row) => (
                <Part key={row.id} as="tr" id={row.id} look={look} base="viz-row">
                  {(text) =>
                    (text === null ? row.cells : text.split(" | ")).map((cell, index) => (
                      <td key={`${index}:${cell}`}>{cell}</td>
                    ))
                  }
                </Part>
              ))}
            </tbody>
          </table>
          {note}
        </div>
      );
    case "math":
      return (
        <div className={className} data-viz-id={element.id}>
          <span
            dangerouslySetInnerHTML={{
              __html: katex.renderToString(element.latex, { displayMode: true, throwOnError: false }),
            }}
          />
          {note}
        </div>
      );
    default:
      return null;
  }
}

function Part({ as: Tag, id, look, base, children }) {
  const own = look(id);
  return (
    <Tag className={stateClasses(own, base)} data-viz-id={id}>
      {children(own.text)}
      {own.note && Tag !== "tr" && <Note text={own.note} />}
    </Tag>
  );
}

function Note({ text }) {
  return <span className="viz-note">{text}</span>;
}
