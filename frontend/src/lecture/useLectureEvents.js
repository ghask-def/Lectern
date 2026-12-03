import { useRoomContext } from "@livekit/components-react";
import { useEffect, useState } from "react";

const TOPICS = ["lecture.module", "lecture.state", "lecture.cue", "lecture.hand"];

// Listens to what the lecturer agent sends: each module as it's ready, the lecture's
// status, every cue at the moment its words are spoken, and whether the learner's hand is up.
export function useLectureEvents() {
  const room = useRoomContext();
  const [modules, setModules] = useState({});
  const [status, setStatus] = useState({ status: "preparing", module: 0 });
  const [cue, setCue] = useState(null);
  const [handUp, setHandUp] = useState(false);

  useEffect(() => {
    let sequence = 0;
    const handlers = {
      "lecture.module": (module) => setModules((current) => ({ ...current, [module.index]: module })),
      "lecture.state": setStatus,
      "lecture.cue": (event) => setCue({ ...event, sequence: ++sequence }),
      "lecture.hand": (hand) => setHandUp(Boolean(hand.up)),
    };
    for (const topic of TOPICS) {
      room.registerTextStreamHandler(topic, async (reader) => {
        try {
          handlers[topic](JSON.parse(await reader.readAll()));
        } catch {
          // A malformed message shouldn't break the lecture.
        }
      });
    }
    return () => TOPICS.forEach((topic) => room.unregisterTextStreamHandler(topic));
  }, [room]);

  return { modules, status, cue, handUp };
}
