import { useEffect, useRef, useState } from "react";

import { NO_MARKS, sceneAt, viewAtCue } from "../visuals/frames.js";
import Stage from "../visuals/Stage.jsx";
import "./ModulePreview.css";

const PLAY_INTERVAL = 450;

function cueLabel(cue) {
  switch (cue.verb) {
    case "frame":
      return `frame ${cue.frame + 1}`;
    case "play":
      return `play to ${cue.frame + 1}`;
    case "note":
      return `note ${cue.target}: “${cue.text}”`;
    case "point":
    case "highlight":
    case "trace":
      return `${cue.verb} ${cue.target}`;
    default:
      return cue.verb;
  }
}

export default function ModulePreview({ module }) {
  const [frame, setFrame] = useState(0);
  const [marks, setMarks] = useState(NO_MARKS);
  const [activeCue, setActiveCue] = useState(null);
  const [playing, setPlaying] = useState(false);
  const timerRef = useRef(null);

  const last = module.frames.length - 1;
  const scene = sceneAt(module.frames, frame);

  useEffect(() => () => clearInterval(timerRef.current), []);

  function stopPlaying() {
    clearInterval(timerRef.current);
    setPlaying(false);
  }

  function go(next) {
    stopPlaying();
    setMarks(NO_MARKS);
    setActiveCue(null);
    setFrame(Math.max(0, Math.min(next, last)));
  }

  function play() {
    stopPlaying();
    setMarks(NO_MARKS);
    setActiveCue(null);
    let current = frame >= last ? 0 : frame;
    setFrame(current);
    setPlaying(true);
    timerRef.current = setInterval(() => {
      current += 1;
      setFrame(Math.min(current, last));
      if (current >= last) stopPlaying();
    }, PLAY_INTERVAL);
  }

  function jumpToCue(index) {
    stopPlaying();
    setActiveCue(index);
    const view = viewAtCue(module, index);
    setFrame(view.frame ?? 0);
    setMarks(view.marks);
  }

  const explicit = module.cues.filter((cue) => !cue.auto).length;

  return (
    <section className="module-card">
      <header className="module-header">
        <p className="module-eyebrow">
          Module {module.index + 1} · {module.word_count} words · about {Math.round(module.estimated_minutes * 2) / 2} min
          · {module.frames.length} frames · {explicit} cues + {module.cues.length - explicit} automatic
          {module.pacing?.longest_still_seconds !== undefined &&
            ` · screen changes every ${module.pacing.seconds_per_frame_change}s, longest still ${module.pacing.longest_still_seconds}s`}
        </p>
        <h3 className="module-title">{module.title}</h3>
      </header>

      {scene && (
        <div className="module-viewer">
          <Stage scene={scene} marks={marks} />
          <div className="module-controls">
            <span className="module-position">
              Frame {frame + 1} of {module.frames.length} · {module.frames[frame].caption}
            </span>
            <div className="module-buttons">
              <ControlButton onClick={() => go(frame - 1)} disabled={frame === 0}>
                Back
              </ControlButton>
              <ControlButton onClick={() => go(frame + 1)} disabled={frame >= last}>
                Next
              </ControlButton>
              <ControlButton primary onClick={playing ? stopPlaying : play}>
                {playing ? "Pause" : "Play"}
              </ControlButton>
            </div>
          </div>
        </div>
      )}

      <div className="module-script">
        <p className="module-script-label">Narration · click a cue to see that moment</p>
        <div className="module-script-text">
          {module.segments.map((segment, index) => {
            if (segment.type === "text") return <span key={index}>{segment.text}</span>;
            const cue = module.cues[segment.cue];
            return (
              <button
                key={index}
                type="button"
                className={`cue-chip cue-${cue.verb} ${cue.auto ? "cue-auto" : ""}`}
                aria-pressed={activeCue === segment.cue}
                onClick={() => jumpToCue(segment.cue)}
              >
                {cueLabel(cue)}
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}

function ControlButton({ primary, children, ...props }) {
  return (
    <button type="button" className={primary ? "module-button module-button-primary" : "module-button"} {...props}>
      {children}
    </button>
  );
}
