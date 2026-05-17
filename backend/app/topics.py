from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "topics.yaml"


class Topic(BaseModel):
    id: str
    name: str
    description: str
    icon: str = ""
    system_prompt: str


class TopicOut(BaseModel):
    """Public-facing topic info. System prompt is NOT exposed — it's a
    backend implementation detail used only when building the agent."""

    id: str
    name: str
    description: str
    icon: str = ""


class TopicsOut(BaseModel):
    topics: list[TopicOut]


@lru_cache(maxsize=1)
def load_topics() -> list[Topic]:
    raw = yaml.safe_load(DATA_FILE.read_text())
    return [Topic(**t) for t in raw["topics"]]


@lru_cache(maxsize=1)
def _topics_index() -> dict[str, Topic]:
    return {t.id: t for t in load_topics()}


def get_topic(topic_id: str) -> Topic:
    """Resolve a topic id to its config. Raises HTTPException(400) on
    unknown topic so route handlers can call this directly."""
    t = _topics_index().get(topic_id)
    if t is None:
        raise HTTPException(
            status_code=400,
            detail=f"unknown topic '{topic_id}'. Known: {list(_topics_index())}",
        )
    return t


router = APIRouter()


@router.get("/topics", response_model=TopicsOut)
def get_topics() -> TopicsOut:
    return TopicsOut(
        topics=[
            TopicOut(id=t.id, name=t.name, description=t.description, icon=t.icon)
            for t in load_topics()
        ]
    )
