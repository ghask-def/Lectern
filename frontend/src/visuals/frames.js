import { useEffect, useRef, useState } from "react";

// focus: what the lecturer pointed at on purpose. spot: what the narration just named, which
// lights up for a moment and fades.
export const NO_MARKS = { focus: null, spot: [], highlights: [], notes: {}, trace: null };
const FRAME_VERBS = new Set(["frame", "next", "play"]);
const MIN_FLIP_MS = 140;
const MAX_FLIP_MS = 900;
const SPOT_MS = 2600;

export function layoutIndexAt(frames, index) {
  for (let current = Math.min(index, frames.length - 1); current >= 0; current -= 1) {
    if (frames[current].layout) return current;
  }
  return -1;
}

// The full picture at a frame: the most recent layout, plus every change made since it went up.
export function sceneAt(frames, index) {
  if (!frames || index === null || index === undefined || index < 0) return null;
  const start = layoutIndexAt(frames, index);
  if (start < 0) return null;
  const { layout } = frames[start];
  const state = new Map(layout.hidden.map((id) => [id, { visible: false }]));
  for (const frame of frames.slice(start, index + 1)) {
    for (const change of frame.changes) {
      const current = { ...state.get(change.target) };
      if (change.state !== null) current.state = change.state;
      if (change.text !== null) current.text = change.text;
      if (change.visible !== null) current.visible = change.visible;
      state.set(change.target, current);
    }
  }
  return { layout, layoutIndex: start, state, caption: frames[index].caption };
}

function applyCue(view, cue, frames) {
  if (cue.seek) return { module: cue.module, frame: cue.frame, marks: NO_MARKS };

  const sameFrame = view.module === cue.module && view.frame === cue.frame;
  const marks = sameFrame ? view.marks : NO_MARKS;
  const next = { module: cue.module, frame: cue.frame, marks };

  // Marks describe the moment they were made, so moving to another frame clears them.
  if (FRAME_VERBS.has(cue.verb)) {
    next.marks = NO_MARKS;
  } else if (cue.auto && cue.verb === "point") {
    next.marks = { ...marks, spot: cue.join ? [...marks.spot, cue.target] : [cue.target] };
  } else if (cue.verb === "point") {
    next.marks = { ...marks, focus: cue.target, spot: [] };
  } else if (cue.verb === "highlight") {
    next.marks = { ...marks, focus: null, highlights: [...marks.highlights, cue.target] };
  } else if (cue.verb === "note") {
    next.marks = { ...marks, focus: cue.target, notes: { ...marks.notes, [cue.target]: cue.text } };
  } else if (cue.verb === "trace") {
    next.marks = {
      ...marks,
      focus: cue.auto ? marks.focus : null,
      trace: { target: cue.target, key: cue.sequence, reverse: cue.text === "reverse" },
    };
  } else if (cue.verb === "clear") {
    next.marks = NO_MARKS;
  }
  return next;
}

// Follows the lecture's cue events: which module and frame is on screen and what's marked on it.
// A play cue flips through its frames over the time the narration gives it.
export function useFrameView(modules, event) {
  const [view, setView] = useState({ module: null, frame: null, marks: NO_MARKS });
  const viewRef = useRef(view);
  const timerRef = useRef(null);
  const spotTimerRef = useRef(null);
  const playingRef = useRef(null);
  viewRef.current = view;

  useEffect(() => {
    if (!event) return;
    const current = viewRef.current;
    // Marks from a live answer have no frame of their own: they land on whatever is showing.
    let cue = event;
    if (cue.frame === null && !cue.seek) {
      if (current.module !== cue.module) return;
      cue = { ...cue, frame: playingRef.current?.to ?? current.frame };
    }
    const frames = modules[cue.module]?.frames;
    if (!frames) return;
    const target = applyCue(current, cue, frames);

    // Whatever the narration names lights up briefly, then fades unless it's named again.
    if (cue.auto && cue.verb === "point") {
      clearTimeout(spotTimerRef.current);
      spotTimerRef.current = setTimeout(() => {
        setView((latest) => ({ ...latest, marks: { ...latest.marks, spot: [] } }));
      }, SPOT_MS);
    }

    // Pointing while frames are still flipping marks the screen without cutting the flip short.
    if (playingRef.current && !cue.seek && !FRAME_VERBS.has(cue.verb) && cue.frame === playingRef.current.to) {
      const marks = applyCue({ ...target, frame: cue.frame, marks: playingRef.current.marks }, cue, frames).marks;
      playingRef.current.marks = marks;
      setView((latest) => ({ ...latest, marks }));
      return;
    }
    clearInterval(timerRef.current);
    playingRef.current = null;
    const from = current.module === cue.module && current.frame !== null ? current.frame : -1;
    const steps = cue.frame - from;

    if (cue.verb !== "play" || cue.seek || steps <= 1) {
      setView(target);
      return;
    }
    const interval = Math.min(MAX_FLIP_MS, Math.max(MIN_FLIP_MS, ((cue.duration ?? 3) * 1000) / steps));
    let frame = from + 1;
    playingRef.current = { to: cue.frame, marks: target.marks };
    setView({ ...target, frame });
    timerRef.current = setInterval(() => {
      frame += 1;
      setView((latest) => ({ ...latest, frame: Math.min(frame, cue.frame) }));
      if (frame >= cue.frame) {
        clearInterval(timerRef.current);
        playingRef.current = null;
      }
    }, interval);
    // Every cue gets a new sequence number, which is exactly when this should run.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [event?.sequence]);

  useEffect(
    () => () => {
      clearInterval(timerRef.current);
      clearTimeout(spotTimerRef.current);
    },
    [],
  );

  return view;
}

// The view right after cue `upTo` fires, found by replaying the module's cues from the start.
export function viewAtCue(module, upTo) {
  let view = { module: module.index, frame: null, marks: NO_MARKS };
  module.cues.slice(0, upTo + 1).forEach((cue, sequence) => {
    view = applyCue(view, { ...cue, module: module.index, sequence }, module.frames);
  });
  return view;
}
