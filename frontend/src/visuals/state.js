// How one element looks right now: its state from the frames, plus whatever the lecturer has
// pointed at, highlighted, labeled, or traced on top of it.
export function makeLook(state, marks) {
  return (id) => {
    const entry = state?.get(id) ?? {};
    return {
      state: entry.state ?? "default",
      text: entry.text ?? null,
      visible: entry.visible ?? true,
      focused: marks?.focus === id,
      spotted: marks?.spot?.includes(id) ?? false,
      highlighted: marks?.highlights.includes(id) ?? false,
      note: marks?.notes[id] ?? null,
      trace: marks?.trace?.target === id ? marks.trace.key : null,
      traceReverse: marks?.trace?.target === id && marks.trace.reverse === true,
    };
  };
}

export function stateClasses(look, base) {
  return [
    base,
    `st-${look.state}`,
    look.focused && "is-focused",
    look.spotted && "is-spotted",
    look.highlighted && "is-highlighted",
    !look.visible && "is-hidden",
  ]
    .filter(Boolean)
    .join(" ");
}
