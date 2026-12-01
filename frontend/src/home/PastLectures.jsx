import { useState } from "react";

const COLLAPSED_COUNT = 5;

const dayFormat = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });
const yearFormat = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" });

function formatDate(value) {
  const date = new Date(value);
  const now = new Date();
  const days = Math.floor((now - date) / 86_400_000);
  if (days < 1 && date.getDate() === now.getDate()) return "Today";
  if (days < 2 && now.getDate() - date.getDate() === 1) return "Yesterday";
  return date.getFullYear() === now.getFullYear() ? dayFormat.format(date) : yearFormat.format(date);
}

export default function PastLectures({ state, onOpen, onRetry, disabled }) {
  const [expanded, setExpanded] = useState(false);

  if (state.status === "loading") {
    return (
      <section className="past" aria-label="Your lectures" aria-busy="true">
        <h2 className="past-heading">Your lectures</h2>
        <ul className="past-list">
          {[0, 1, 2].map((index) => (
            <li key={index} className="past-skeleton" />
          ))}
        </ul>
      </section>
    );
  }

  if (state.status === "failed") {
    return (
      <section className="past" aria-label="Your lectures">
        <h2 className="past-heading">Your lectures</h2>
        <p className="past-message">
          Couldn't load your past lectures.{" "}
          <button type="button" className="past-link" onClick={onRetry}>
            Try again
          </button>
        </p>
      </section>
    );
  }

  if (state.items.length === 0) return null;

  const visible = expanded ? state.items : state.items.slice(0, COLLAPSED_COUNT);
  const hidden = state.items.length - visible.length;

  return (
    <section className="past" aria-label="Your lectures">
      <h2 className="past-heading">Your lectures</h2>
      <ul className="past-list">
        {visible.map((lecture) => (
          <li key={lecture.id}>
            <button type="button" className="past-item" disabled={disabled} onClick={() => onOpen(lecture)}>
              <span className="past-play" aria-hidden="true">
                <svg width="12" height="12" viewBox="0 0 12 12">
                  <path d="M3 1.8v8.4L10 6z" fill="currentColor" />
                </svg>
              </span>
              <span className="past-text">
                <span className="past-title">{lecture.title}</span>
                <span className="past-meta">
                  {formatDate(lecture.created_at)} · {lecture.total_minutes} min · {lecture.module_count} parts
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      {(hidden > 0 || expanded) && (
        <button type="button" className="past-link past-more" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show fewer" : `Show ${hidden} more`}
        </button>
      )}
    </section>
  );
}
