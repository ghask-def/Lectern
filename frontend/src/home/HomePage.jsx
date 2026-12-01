import { Fragment, useEffect, useRef, useState } from "react";

import Logo, { LogoMark } from "../components/Logo.jsx";
import LectureView from "../lecture/LectureView.jsx";
import { createLecture, createSession, getLecture, listLectures } from "../lectures/api.js";
import LecturePlanCard from "../lectures/LecturePlanCard.jsx";
import Composer from "./Composer.jsx";
import PastLectures from "./PastLectures.jsx";
import UserMenu from "./UserMenu.jsx";
import "./HomePage.css";

const SUGGESTIONS = [
  "Breadth-first search and shortest paths",
  "How Dijkstra's algorithm works",
  "Dynamic programming for coding interviews",
  "How hash tables handle collisions",
];

function greeting() {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export default function HomePage({ email, accessToken, onLogout }) {
  const [lectures, setLectures] = useState([]);
  const [draft, setDraft] = useState("");
  const [liveLecture, setLiveLecture] = useState(null);
  const [past, setPast] = useState({ status: "loading", items: [] });
  const latestTopicRef = useRef(null);
  const composerInputRef = useRef(null);

  const planning = lectures.some((lecture) => lecture.status === "planning");

  async function loadPast() {
    setPast((current) => ({ ...current, status: "loading" }));
    try {
      setPast({ status: "ready", items: await listLectures(accessToken) });
    } catch (error) {
      if (error.status === 401) {
        onLogout();
        return;
      }
      setPast({ status: "failed", items: [] });
    }
  }

  useEffect(() => {
    loadPast();
    // Only on first load; the list is refreshed by hand after that.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    latestTopicRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [lectures]);

  function updateLecture(id, changes) {
    setLectures((current) =>
      current.map((lecture) => (lecture.id === id ? { ...lecture, ...changes } : lecture)),
    );
  }

  async function requestPlan(id, topic) {
    updateLecture(id, { status: "planning", error: null });
    try {
      const result = await createLecture(topic, accessToken);
      updateLecture(id, { status: "ready", plan: result.plan, lectureId: result.id });
      startLecture(id, result.id);
    } catch (error) {
      if (error.status === 401) {
        onLogout();
        return;
      }
      updateLecture(id, {
        status: "failed",
        error: error.message || "Something went wrong while planning this lecture.",
      });
    }
  }

  async function startLecture(id, lectureId) {
    updateLecture(id, { sessionStatus: "connecting", sessionError: null });
    try {
      const session = await createSession(lectureId, accessToken);
      updateLecture(id, { sessionStatus: "live" });
      setLiveLecture({ id, session });
    } catch (error) {
      if (error.status === 401) {
        onLogout();
        return;
      }
      updateLecture(id, {
        sessionStatus: "failed",
        sessionError: error.message || "Something went wrong while starting this lecture.",
      });
    }
  }

  async function openPastLecture(summary, existingId = null) {
    const id = existingId ?? crypto.randomUUID();
    if (existingId) {
      updateLecture(id, { status: "opening", error: null });
    } else {
      setLectures((current) => [...current, { id, topic: summary.title, status: "opening" }]);
    }
    try {
      const result = await getLecture(summary.id, accessToken);
      updateLecture(id, { status: "ready", plan: result.plan, lectureId: result.id });
      startLecture(id, result.id);
    } catch (error) {
      if (error.status === 401) {
        onLogout();
        return;
      }
      updateLecture(id, {
        status: "failed",
        error: error.message || "Couldn't open that lecture.",
        retry: () => openPastLecture(summary, id),
      });
    }
  }

  function leaveLecture() {
    if (!liveLecture) return;
    updateLecture(liveLecture.id, { sessionStatus: "left" });
    setLiveLecture(null);
  }

  function submitTopic() {
    const topic = draft.trim();
    if (!topic || planning) return;
    const id = crypto.randomUUID();
    setLectures((current) => [...current, { id, topic, status: "planning" }]);
    setDraft("");
    requestPlan(id, topic);
  }

  const composer = (
    <Composer
      value={draft}
      onChange={setDraft}
      onSubmit={submitTopic}
      inputRef={composerInputRef}
      busy={planning}
      placeholder={lectures.length ? "Plan another lecture…" : "Enter a topic you want to learn…"}
    />
  );

  const live = liveLecture && lectures.find((lecture) => lecture.id === liveLecture.id);

  return (
    <div className="home">
      {live && <LectureView plan={live.plan} session={liveLecture.session} onLeave={leaveLecture} />}
      <header className="topbar">
        <Logo size={28} />
        <UserMenu email={email} onLogout={onLogout} />
      </header>

      {lectures.length === 0 ? (
        <main className={`welcome ${past.items.length || past.status === "loading" ? "has-past" : ""}`}>
          <p className="welcome-eyebrow">{greeting()}</p>
          <h1 className="welcome-title">What do you want to learn today?</h1>
          {composer}
          <div className="suggestions">
            {SUGGESTIONS.map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                className="suggestion"
                onClick={() => {
                  setDraft(suggestion);
                  composerInputRef.current.focus();
                }}
              >
                {suggestion}
              </button>
            ))}
          </div>
          <PastLectures state={past} onOpen={openPastLecture} onRetry={loadPast} disabled={Boolean(liveLecture)} />
        </main>
      ) : (
        <main className="thread-layout">
          <div className="thread">
            <div className="thread-inner">
              {lectures.map((lecture, index) => (
                <Fragment key={lecture.id}>
                  <div
                    className="message-user"
                    ref={index === lectures.length - 1 ? latestTopicRef : null}
                  >
                    {lecture.topic}
                  </div>
                  <div className="message-assistant">
                    <LogoMark size={26} />
                    <div className="message-body">
                      {lecture.status === "opening" && (
                        <WorkingIndicator label="Opening your lecture" hint="Loading the plan you made earlier." />
                      )}
                      {lecture.status === "planning" && (
                        <WorkingIndicator
                          label="Planning your lecture"
                          hint="Working out the structure, examples and visuals. This usually takes about a minute."
                        />
                      )}
                      {lecture.status === "ready" && (
                        <div className="lecture-stack">
                          <LecturePlanCard plan={lecture.plan} />
                          {lecture.sessionStatus === "connecting" && (
                            <WorkingIndicator label="Starting your lecture" hint="Connecting to your lecturer." />
                          )}
                          {(lecture.sessionStatus === "left" || lecture.sessionStatus === "live") && (
                            <div className="lecture-rejoin">
                              <p>{lecture.sessionStatus === "live" ? "Your lecture is open." : "You left this lecture."}</p>
                              <button
                                type="button"
                                className="plan-retry"
                                disabled={Boolean(liveLecture)}
                                onClick={() => startLecture(lecture.id, lecture.lectureId)}
                              >
                                Start again from the beginning
                              </button>
                            </div>
                          )}
                          {lecture.sessionStatus === "failed" && (
                            <div className="plan-error" role="alert">
                              <p>{lecture.sessionError}</p>
                              <button
                                type="button"
                                className="plan-retry"
                                onClick={() => startLecture(lecture.id, lecture.lectureId)}
                              >
                                Try again
                              </button>
                            </div>
                          )}
                        </div>
                      )}
                      {lecture.status === "failed" && (
                        <div className="plan-error" role="alert">
                          <p>{lecture.error}</p>
                          <button
                            type="button"
                            className="plan-retry"
                            disabled={planning}
                            onClick={() => (lecture.retry ? lecture.retry() : requestPlan(lecture.id, lecture.topic))}
                          >
                            Try again
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                </Fragment>
              ))}
            </div>
          </div>
          <div className="thread-composer">{composer}</div>
        </main>
      )}
    </div>
  );
}

function WorkingIndicator({ label, hint }) {
  return (
    <div className="planning" role="status">
      <span className="planning-label">
        {label}
        <span className="planning-dots" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
      </span>
      <span className="planning-hint">{hint}</span>
    </div>
  );
}
