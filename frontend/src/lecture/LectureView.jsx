import {
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  useLocalParticipant,
  useRoomContext,
  useVoiceAssistant,
} from "@livekit/components-react";
import { useEffect, useRef, useState } from "react";
import { sceneAt, useFrameView } from "../visuals/frames.js";
import Stage from "../visuals/Stage.jsx";
import { useLectureEvents } from "./useLectureEvents.js";
import "./LectureView.css";

// How often typing tells the lecturer you're still writing, so it doesn't carry on without you.
const TYPING_PING_MS = 3000;

export default function LectureView({ plan, session, onLeave }) {
  return (
    <div className="lecture-view">
      <LiveKitRoom
        serverUrl={session.url}
        token={session.token}
        connect
        audio
        video={false}
        onDisconnected={onLeave}
        className="lecture-room"
      >
        <RoomAudioRenderer />
        <LectureScreen plan={plan} />
      </LiveKitRoom>
    </div>
  );
}

function LectureScreen({ plan }) {
  const room = useRoomContext();
  const { modules, status, cue, handUp } = useLectureEvents();
  const { state: agentState, agent } = useVoiceAssistant();

  const view = useFrameView(modules, cue);
  const moduleIndex = view.module ?? status.module ?? 0;
  const shown = modules[moduleIndex];
  const scene = shown && view.module === moduleIndex ? sceneAt(shown.frames, view.frame) : null;
  const started = Object.keys(modules).length > 0;

  return (
    <div className="lecture-screen">
      <header className="lecture-header">
        <div className="lecture-heading">
          <p className="lecture-eyebrow">
            {started ? `Part ${moduleIndex + 1} of ${plan.modules.length}` : `${plan.total_minutes} minute lecture`}
          </p>
          <h1 className="lecture-title">{started ? plan.modules[moduleIndex]?.title : plan.title}</h1>
        </div>
        <StatusPill lectureStatus={status.status} agentState={agentState} />
      </header>

      <Progress count={plan.modules.length} current={moduleIndex} started={started} />

      <main className="lecture-main">
        {started ? (
          <div className="lecture-stage">
            {scene ? (
              <Stage scene={scene} marks={view.marks} />
            ) : (
              <TitleCard number={moduleIndex + 1} title={plan.modules[moduleIndex]?.title} />
            )}
          </div>
        ) : (
          <Preparing plan={plan} failed={status.status === "error" ? status.message : null} />
        )}
      </main>

      <footer className="lecture-footer">
        <StartAudio label="Click to turn on sound" className="lecture-button lecture-button-primary" />
        <LearnerControls
          agent={agent}
          handUp={handUp}
          finished={status.status === "finished"}
          answering={agentState === "speaking" || agentState === "thinking"}
        />
        <button type="button" className="lecture-button lecture-leave" onClick={() => room.disconnect()}>
          Leave
        </button>
      </footer>
    </div>
  );
}

// The hand doubles as the mic switch: while it's down the mic is muted and the lecture plays.
// Raising it stops the lecture; it stays up until the lecture carries on. Typing a question raises it too.
function LearnerControls({ agent, handUp, finished, answering }) {
  const room = useRoomContext();
  const { isMicrophoneEnabled } = useLocalParticipant();
  const [question, setQuestion] = useState("");
  const [waiting, setWaiting] = useState(false);
  const lastPing = useRef(0);

  useEffect(() => {
    if (isMicrophoneEnabled !== handUp) room.localParticipant.setMicrophoneEnabled(handUp).catch(() => {});
  }, [room, handUp, isMicrophoneEnabled]);

  async function call(method, payload = "") {
    if (!agent) return;
    setWaiting(true);
    try {
      await room.localParticipant.performRpc({ destinationIdentity: agent.identity, method, payload });
    } catch {
      // The hand's state comes back from the lecturer, so a failed call just leaves it as it was.
    } finally {
      setWaiting(false);
    }
  }

  function type(text) {
    setQuestion(text);
    if (!handUp || !agent || Date.now() - lastPing.current < TYPING_PING_MS) return;
    lastPing.current = Date.now();
    room.localParticipant
      .performRpc({ destinationIdentity: agent.identity, method: "lecture.typing", payload: "" })
      .catch(() => {});
  }

  function send(event) {
    event.preventDefault();
    const text = question.trim();
    if (!text) return;
    setQuestion("");
    call("lecture.ask", text);
  }

  // Continuing mid-answer would cut the lecturer off, and there's nothing to go back to once it's over.
  const locked = !agent || waiting || (handUp && (answering || finished));

  return (
    <div className="lecture-learner">
      <button
        type="button"
        className={`lecture-hand ${handUp ? "is-up" : ""}`}
        onClick={() => call(handUp ? "lecture.continue" : "lecture.raise_hand")}
        disabled={locked}
        aria-pressed={handUp}
      >
        <HandIcon />
        {handUp ? (finished ? "Mic live" : "Continue lecture") : "Raise hand"}
        {handUp && <span className="lecture-hand-live" aria-label="Mic live" />}
      </button>
      <form className="lecture-ask" onSubmit={send}>
        <input
          type="text"
          value={question}
          onChange={(event) => type(event.target.value)}
          placeholder={handUp ? "Type your question…" : "Type a question to stop and ask…"}
          aria-label="Ask a question"
          maxLength={1000}
          disabled={!agent}
        />
      </form>
    </div>
  );
}

function StatusPill({ lectureStatus, agentState }) {
  let label = "Lecturing";
  let tone = "speaking";
  if (lectureStatus === "error") {
    label = "Something went wrong";
    tone = "error";
  } else if (agentState === "thinking") {
    label = "Thinking";
    tone = "thinking";
  } else if (lectureStatus === "preparing") {
    label = "Preparing";
    tone = "thinking";
  } else if (lectureStatus === "paused" || lectureStatus === "finished") {
    label = agentState === "speaking" ? "Answering" : lectureStatus === "finished" ? "Finished" : "Listening";
    tone = agentState === "speaking" ? "speaking" : "listening";
  }
  return (
    <span className={`lecture-status lecture-status-${tone}`} role="status">
      <span className="lecture-status-dot" aria-hidden="true" />
      {label}
    </span>
  );
}

function Progress({ count, current, started }) {
  return (
    <div className="lecture-progress" aria-hidden="true">
      {Array.from({ length: count }, (_, index) => (
        <span
          key={index}
          className={
            !started ? "" : index < current ? "is-done" : index === current ? "is-current" : ""
          }
        />
      ))}
    </div>
  );
}

function TitleCard({ number, title }) {
  return (
    <div className="lecture-title-card">
      <span className="lecture-title-card-number">Part {number}</span>
      <h2>{title}</h2>
    </div>
  );
}

function Preparing({ plan, failed }) {
  return (
    <div className="lecture-preparing">
      {failed ? (
        <>
          <h2>We couldn't start this lecture</h2>
          <p className="lecture-preparing-error">{failed}</p>
        </>
      ) : (
        <>
          <span className="spinner" aria-hidden="true" />
          <h2>{plan.title}</h2>
          <p>Writing the opening and recording it. You'll hear it start in a moment.</p>
          <ol className="lecture-outline">
            {plan.modules.map((module, index) => (
              <li key={index}>
                <span>{index + 1}</span>
                {module.title}
              </li>
            ))}
          </ol>
        </>
      )}
    </div>
  );
}

function HandIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M18 11V6a2 2 0 0 0-4 0v5M14 10V4a2 2 0 0 0-4 0v6M10 10.5V6a2 2 0 0 0-4 0v8" />
      <path d="M18 8a2 2 0 0 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15" />
    </svg>
  );
}
