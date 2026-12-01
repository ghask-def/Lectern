import {
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  useRoomContext,
  useTrackToggle,
  useVoiceAssistant,
} from "@livekit/components-react";
import { Track } from "livekit-client";
import { sceneAt, useFrameView } from "../visuals/frames.js";
import Stage from "../visuals/Stage.jsx";
import { useLectureEvents } from "./useLectureEvents.js";
import "./LectureView.css";

const CAPTION_LENGTH = 170;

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
  const { modules, status, cue } = useLectureEvents();
  const { state: agentState, agentTranscriptions } = useVoiceAssistant();
  const microphone = useTrackToggle({ source: Track.Source.Microphone });

  const view = useFrameView(modules, cue);
  // While the lecturer has a sketch up, the header still shows the part being taught.
  const sketching = view.module === "sketch";
  const moduleIndex = (sketching ? status.module : view.module) ?? status.module ?? 0;
  const shown = sketching ? modules.sketch : modules[moduleIndex];
  const scene = shown && (sketching || view.module === moduleIndex) ? sceneAt(shown.frames, view.frame) : null;
  const started = Object.keys(modules).length > 0;

  const caption = latestCaption(agentTranscriptions);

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
            {sketching && <span className="lecture-sketch-badge">Sketch</span>}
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
        <p className="lecture-caption" aria-live="off">
          {caption}
        </p>
        <div className="lecture-controls">
          <StartAudio label="Click to turn on sound" className="lecture-button lecture-button-primary" />
          <button
            type="button"
            className={`lecture-button ${microphone.enabled ? "" : "is-muted"}`}
            onClick={() => microphone.toggle()}
            aria-pressed={!microphone.enabled}
          >
            <MicIcon off={!microphone.enabled} />
            {microphone.enabled ? "Mic on" : "Mic off"}
          </button>
          <span className="lecture-hint">
            {microphone.enabled ? "Just start talking to ask a question." : "Turn your mic on to ask questions."}
          </span>
          <button type="button" className="lecture-button lecture-leave" onClick={() => room.disconnect()}>
            Leave
          </button>
        </div>
      </footer>
    </div>
  );
}

function latestCaption(transcriptions) {
  const text = transcriptions?.at(-1)?.text?.trim() ?? "";
  if (text.length <= CAPTION_LENGTH) return text;
  const tail = text.slice(-CAPTION_LENGTH);
  return `…${tail.slice(tail.indexOf(" ") + 1)}`;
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

function MicIcon({ off }) {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
      {off && <path d="M4 4l16 16" />}
    </svg>
  );
}
