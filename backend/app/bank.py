from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from fastapi import APIRouter, Query

from .schemas import BankOut, Question
from .topics import get_topic  # raises HTTPException(400) on unknown topic

BANKS_DIR = Path(__file__).resolve().parent.parent / "data" / "banks"


@lru_cache(maxsize=16)
def load_bank(topic_id: str) -> list[Question]:
    # Validate topic exists; raises HTTP 400 if not.
    get_topic(topic_id)
    path = BANKS_DIR / f"{topic_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"bank file missing for topic '{topic_id}': {path}")
    raw = yaml.safe_load(path.read_text())
    return [Question(**item) for item in raw]


def bank_index(topic_id: str) -> dict[str, Question]:
    return {q.id: q for q in load_bank(topic_id)}


def intro_questions(topic_id: str, limit: int = 4) -> list[Question]:
    return [q for q in load_bank(topic_id) if "intro" in q.tags][:limit]


router = APIRouter()


@router.get("/bank", response_model=BankOut)
def get_bank(topic: str = Query(..., description="topic id, e.g. 'strands'")) -> BankOut:
    return BankOut(questions=load_bank(topic))
