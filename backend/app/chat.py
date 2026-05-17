from __future__ import annotations

import logging
import os
import uuid
from pathlib import Path

from ag_ui.core import (
    EventType,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
)
from ag_ui.encoder import EventEncoder
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from strands import Agent
from strands.models import BedrockModel
from strands.session.file_session_manager import FileSessionManager

from .schemas import ChatIn
from .topics import get_topic  # raises HTTPException(400) on unknown topic

log = logging.getLogger(__name__)
router = APIRouter()

SESSIONS_DIR = Path(os.environ.get("SESSIONS_DIR", "./sessions")).resolve()
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)


def build_agent(topic_id: str, session_id: str) -> Agent:
    """Per-topic, per-session agent. The system prompt comes from the topic
    registry; session state lives in sessions/{topic_id}/{session_id}/ so
    switching topics doesn't bleed conversation history between them."""
    topic = get_topic(topic_id)
    model = BedrockModel(
        model_id=os.environ["MODEL_ID_ANSWER"],
        region_name=os.environ["AWS_REGION"],
        temperature=0.3,
    )
    topic_sessions_dir = SESSIONS_DIR / topic_id
    topic_sessions_dir.mkdir(parents=True, exist_ok=True)
    session_manager = FileSessionManager(
        session_id=session_id,
        storage_dir=str(topic_sessions_dir),
    )
    return Agent(
        model=model,
        system_prompt=topic.system_prompt,
        session_manager=session_manager,
    )


@router.post("/chat")
async def chat(body: ChatIn) -> StreamingResponse:
    """Stream a Strands Agent response using the AG-UI protocol.

    Wire format (per https://docs.ag-ui.com):
        data: {"type": "RUN_STARTED", "threadId": "...", "runId": "..."}\\n\\n
        data: {"type": "TEXT_MESSAGE_START", "messageId": "...", "role": "assistant"}\\n\\n
        data: {"type": "TEXT_MESSAGE_CONTENT", "messageId": "...", "delta": "Hello "}\\n\\n
        ...
        data: {"type": "TEXT_MESSAGE_END", "messageId": "..."}\\n\\n
        data: {"type": "RUN_FINISHED", "threadId": "...", "runId": "..."}\\n\\n
    """
    agent = build_agent(body.topic_id, body.session_id)
    encoder = EventEncoder()

    thread_id = f"{body.topic_id}:{body.session_id}"
    run_id = uuid.uuid4().hex
    message_id = uuid.uuid4().hex

    async def event_gen():
        yield encoder.encode(
            RunStartedEvent(
                type=EventType.RUN_STARTED,
                thread_id=thread_id,
                run_id=run_id,
            )
        )
        yield encoder.encode(
            TextMessageStartEvent(
                type=EventType.TEXT_MESSAGE_START,
                message_id=message_id,
                role="assistant",
            )
        )

        try:
            async for event in agent.stream_async(body.message):
                if isinstance(event, dict) and "data" in event:
                    chunk = event["data"]
                    if chunk:
                        yield encoder.encode(
                            TextMessageContentEvent(
                                type=EventType.TEXT_MESSAGE_CONTENT,
                                message_id=message_id,
                                delta=chunk,
                            )
                        )
            yield encoder.encode(
                TextMessageEndEvent(
                    type=EventType.TEXT_MESSAGE_END,
                    message_id=message_id,
                )
            )
            yield encoder.encode(
                RunFinishedEvent(
                    type=EventType.RUN_FINISHED,
                    thread_id=thread_id,
                    run_id=run_id,
                )
            )
        except Exception as e:  # noqa: BLE001
            log.exception("chat stream failed")
            yield encoder.encode(
                RunErrorEvent(
                    type=EventType.RUN_ERROR,
                    message=str(e),
                    code="agent_error",
                )
            )

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
