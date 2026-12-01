import asyncio
import json
import logging

from livekit import rtc
from livekit.agents import AgentServer, AgentSession, JobContext, JobProcess, cli
from livekit.plugins import cartesia, deepgram, elevenlabs, openai, silero
from livekit.plugins.turn_detector.multilingual import MultilingualModel

from app import config
from app.lectures import storage
from app.voice.agent import Lecture

logger = logging.getLogger("lecturer")


def prewarm(process: JobProcess) -> None:
    process.userdata["vad"] = silero.VAD.load()


server = AgentServer(setup_fnc=prewarm)


def _live_voice():
    """The voice for live answers, matching the one that narrates the lecture."""
    if config.TTS_PROVIDER == "cartesia":
        return cartesia.TTS(api_key=config.CARTESIA_API_KEY, model=config.CARTESIA_MODEL, voice=config.CARTESIA_VOICE_ID)
    return elevenlabs.TTS(voice_id=config.ELEVENLABS_VOICE_ID, model=config.ELEVENLABS_MODEL)


@server.rtc_session(agent_name="lecturer")
async def entrypoint(ctx: JobContext) -> None:
    lecture_id = json.loads(ctx.job.metadata or "{}").get("lecture_id")
    stored = await asyncio.to_thread(storage.load, lecture_id) if lecture_id else None
    if stored is None:
        logger.error("No lecture found for job metadata %r", ctx.job.metadata)
        return

    session = AgentSession(
        stt=deepgram.STT(model="nova-3"),
        llm=openai.LLM(model=config.LECTURE_VOICE_MODEL, reasoning_effort="low"),
        tts=_live_voice(),
        vad=ctx.proc.userdata["vad"],
        turn_handling={"turn_detection": MultilingualModel()},
    )
    lecture = Lecture(stored, session, ctx.room)

    catch_up: set[asyncio.Task] = set()

    @ctx.room.on("participant_connected")
    def _catch_up(_: rtc.RemoteParticipant) -> None:
        task = asyncio.create_task(lecture.player.resend())
        catch_up.add(task)
        task.add_done_callback(catch_up.discard)

    ctx.add_shutdown_callback(lecture.close)
    await session.start(agent=lecture.agent, room=ctx.room)
    lecture.start()


if __name__ == "__main__":
    cli.run_app(server)
