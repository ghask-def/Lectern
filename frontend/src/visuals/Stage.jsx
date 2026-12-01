import { useLayoutEffect, useRef, useState } from "react";

import Element from "./elements.jsx";
import { makeLook } from "./state.js";
import "./visuals.css";

const PRIMARY_KINDS = new Set(["graph", "code"]);

export default function Stage({ scene, marks }) {
  const look = makeLook(scene.state, marks);
  const stageRef = useRef(null);
  const target = marks?.focus ?? marks?.spot?.at(-1) ?? null;
  return (
    <div className="viz-stage" ref={stageRef}>
      {scene.layout.kind === "scene" ? (
        <SceneView key={scene.layoutIndex} layout={scene.layout} look={look} />
      ) : (
        <SlideView key={scene.layoutIndex} layout={scene.layout} look={look} />
      )}
      <Pointer stageRef={stageRef} target={target} layoutIndex={scene.layoutIndex} />
    </div>
  );
}

// The lecturer's cursor: glides to whatever is being pointed at or named.
function Pointer({ stageRef, target, layoutIndex }) {
  const [spot, setSpot] = useState(null);

  useLayoutEffect(() => {
    const stage = stageRef.current;
    if (!stage) return undefined;
    const place = () => {
      const element = target && stage.querySelector(`[data-viz-id="${CSS.escape(target)}"]`);
      if (!element) {
        setSpot((current) => current && { ...current, shown: false });
        return;
      }
      const box = stage.getBoundingClientRect();
      const rect = element.getBoundingClientRect();
      // The arrow's tip rests on the lower right of a node or cell, so the label stays readable.
      // Wide things like a line of code or a row get it near their right end, clear of the text.
      const wide = rect.width > rect.height * 3;
      setSpot({
        x: (wide ? rect.right - rect.height * 1.5 : rect.left + rect.width * 0.78) - box.left,
        y: (wide ? rect.top + rect.height / 2 : rect.top + rect.height * 0.78) - box.top,
        shown: true,
      });
    };
    place();
    // A new screen animates in, so measure again once it has settled.
    const settle = setTimeout(place, 320);
    const observer = new ResizeObserver(place);
    observer.observe(stage);
    return () => {
      clearTimeout(settle);
      observer.disconnect();
    };
  }, [stageRef, target, layoutIndex]);

  if (!spot) return null;
  return (
    <div
      className={`viz-pointer${spot.shown ? " is-shown" : ""}`}
      style={{ transform: `translate(${spot.x}px, ${spot.y}px)` }}
      aria-hidden="true"
    >
      <svg viewBox="0 0 14 20">
        <path d="M1 1 L1 16 L4.8 12.4 L7.6 18.6 L10.2 17.4 L7.5 11.3 L12.6 11.3 Z" />
      </svg>
    </div>
  );
}

function SlideView({ layout, look }) {
  const [first, ...rest] = layout.elements;
  const splitWithHeading = layout.kind === "split" && first?.kind === "heading";

  return (
    <div className={`viz-slide viz-layout-${layout.kind}`}>
      {splitWithHeading ? (
        <>
          <Element element={first} look={look} />
          <div className="viz-split">
            {rest.map((element) => (
              <Element key={element.id} element={element} look={look} wide={false} />
            ))}
          </div>
        </>
      ) : layout.kind === "split" ? (
        <div className="viz-split">
          {layout.elements.map((element) => (
            <Element key={element.id} element={element} look={look} wide={false} />
          ))}
        </div>
      ) : (
        layout.elements.map((element) => <Element key={element.id} element={element} look={look} wide />)
      )}
    </div>
  );
}

// A working scene, like an algorithm running: the graph or code large on the left, and the
// structures it updates (queue, table, call stack) beside it.
function SceneView({ layout, look }) {
  const headings = layout.elements.filter((element) => element.kind === "heading");
  const isCaption = (element) => element.kind === "text" && element.style === "caption";
  const captions = layout.elements.filter(isCaption);
  const main = layout.elements.filter((element) => element.kind !== "heading" && !isCaption(element));
  const primary = main.filter((element) => PRIMARY_KINDS.has(element.kind));
  const side = main.filter((element) => !PRIMARY_KINDS.has(element.kind));
  const columns = primary.length > 0 && side.length > 0;

  return (
    <div className="viz-slide viz-layout-scene">
      {headings.map((element) => (
        <Element key={element.id} element={element} look={look} />
      ))}
      {columns ? (
        <div className="viz-main viz-columns">
          <div className="viz-column">
            {primary.map((element) => (
              <Element key={element.id} element={element} look={look} wide={false} />
            ))}
          </div>
          <FitColumn>
            {side.map((element) => (
              <Element key={element.id} element={element} look={look} />
            ))}
          </FitColumn>
        </div>
      ) : (
        <div className="viz-main viz-column">
          {main.map((element) => (
            <Element key={element.id} element={element} look={look} wide={main.length === 1} />
          ))}
        </div>
      )}
      {captions.length > 0 && (
        <div className="viz-captions">
          {captions.map((element) => (
            <Element key={element.id} element={element} look={look} />
          ))}
        </div>
      )}
    </div>
  );
}

function FitColumn({ children }) {
  const outerRef = useRef(null);
  const innerRef = useRef(null);

  useLayoutEffect(() => {
    const outer = outerRef.current;
    const inner = innerRef.current;
    const fit = () => {
      inner.style.transform = "";
      inner.style.width = "";
      const first = outer.clientHeight / inner.offsetHeight;
      if (first >= 1) return;
      // Lay the content out wider, then shrink it back to the column's width.
      inner.style.width = `${100 / first}%`;
      const scale = Math.max(0.45, Math.min(first, outer.clientHeight / inner.offsetHeight));
      inner.style.width = `${100 / scale}%`;
      inner.style.transform = `scale(${scale})`;
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(outer);
    return () => observer.disconnect();
  });

  return (
    <div ref={outerRef} className="viz-side">
      <div ref={innerRef} className="viz-column viz-fit">
        {children}
      </div>
    </div>
  );
}
