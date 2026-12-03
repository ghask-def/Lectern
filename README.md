# Lectern

Lectern turns any topic into a live, spoken lecture. You type what you want to learn. Lectern then plans the lecture, writes it, and presents it with a voice and animated slides. Raise your hand at any point to ask a question. The lecturer stops and answers, then picks up where it left off.

## What it does

- **Plans the lecture.** Your topic becomes an outline of modules. You can review the outline before you start.
- **Teaches with visuals.** Slides, diagrams, code, and step-by-step algorithm animations (BFS, DFS) stay in sync with the narration. Things light up as they're mentioned.
- **Speaks naturally.** Narration streams to a text-to-speech voice, so the lecture starts before the whole script exists.
- **Takes questions.** Press "Raise hand" and the narration stops. Ask out loud or type your question. When you're done, say "thanks" or press "Continue lecture" to go back to the lecture.
- **Saves lectures.** Past lectures are stored per account.

## How it works

```
frontend (React + Vite)  ──HTTP──▶  backend API (FastAPI)  ──▶  Supabase (auth, lectures)
        │                                  │
        └──WebRTC (LiveKit room)──▶  voice agent (LiveKit Agents)
```

**Generation (`backend/app/lectures`)**
1. `planner.py` drafts a plan of modules for the topic.
2. `storyboard.py` turns each module into frames: slides and graph assets with a fixed layout, reused across modules. `simulators.py` computes algorithm animations exactly; no model is involved in those steps.
3. `script.py` writes narration against those frames. Inline cues like `[[next]]`, `[[point B]]`, and `[[trace A-B]]` drive the screen.

**Live lecture (`backend/app/voice`)**
- `worker.py` runs a LiveKit agent that joins the learner's room.
- `pipeline.py` generates modules in the background. `player.py` speaks each paragraph and sends frame and cue events to the browser at the moment the words are spoken.
- `agent.py` handles hand raises. The mic stays muted until the hand is up. Questions go to a fast model with context about where the lecture stopped and what's on screen. A short check decides when the learner is ready to continue.
- Speech uses Deepgram (speech to text) and Cartesia (text to speech).

**Frontend (`frontend/src`)**
- `home/` holds the topic composer and past lectures. `lectures/` holds the plan review.
- `lecture/` holds the live view: it connects to the LiveKit room and has the hand and question controls.
- `visuals/` rebuilds any frame from the event stream and animates the changes between frames.

## Running locally

Copy `backend/.env.example` to `backend/.env` and fill in the keys: Supabase, OpenAI or Anthropic, LiveKit, Deepgram, and Cartesia. Copy `frontend/.env.example` to `frontend/.env` too. Run `backend/supabase/lectures.sql` once in your Supabase project.

```bash
# API
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload

# Voice agent (second terminal)
cd backend && source .venv/bin/activate
python -m app.voice.worker dev

# Frontend (third terminal)
cd frontend && npm install && npm run dev
```

Then open http://localhost:5173.
