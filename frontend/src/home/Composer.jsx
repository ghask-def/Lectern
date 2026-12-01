import { useLayoutEffect, useRef } from "react";

import { ArrowUpIcon } from "../components/icons.jsx";

const MAX_HEIGHT = 220;

export default function Composer({ value, onChange, onSubmit, placeholder, inputRef, busy }) {
  const localRef = useRef(null);
  const textareaRef = inputRef ?? localRef;
  const canSubmit = !busy && value.trim().length > 0;

  // Grow with the content up to MAX_HEIGHT, then scroll.
  useLayoutEffect(() => {
    const textarea = textareaRef.current;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, MAX_HEIGHT)}px`;
  }, [value]);

  function handleKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      if (canSubmit) onSubmit();
    }
  }

  function handleSubmit(event) {
    event.preventDefault();
    if (canSubmit) onSubmit();
    textareaRef.current.focus();
  }

  return (
    <form className="composer" onSubmit={handleSubmit} onClick={() => textareaRef.current.focus()}>
      <textarea
        ref={textareaRef}
        rows={1}
        value={value}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        aria-label="Topic to learn"
        autoFocus
      />
      <div className="composer-footer">
        <span className="composer-hint">Shift + Enter for a new line</span>
        <button type="submit" className="send-button" disabled={!canSubmit} aria-label="Send topic">
          <ArrowUpIcon size={18} />
        </button>
      </div>
    </form>
  );
}
