from __future__ import annotations

import json
import logging
import os
import re
from functools import lru_cache

import boto3
from fastapi import APIRouter

from .bank import bank_index, intro_questions, load_bank
from .schemas import SuggestIn, SuggestOut

log = logging.getLogger(__name__)

router = APIRouter()

MIN_PICKS = 3
MAX_PICKS = 4

# Drop any chip whose text is too similar to a question the user already asked.
SIMILARITY_DROP_THRESHOLD = 0.55

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "of", "to", "in", "on", "at", "for", "with", "by", "from", "about",
    "and", "or", "but", "if", "then", "else", "as", "than", "that", "this",
    "these", "those", "it", "its", "i", "you", "he", "she", "we", "they",
    "what", "which", "who", "whom", "when", "where", "why", "how",
    "do", "does", "did", "can", "could", "would", "should", "will", "tell",
    "me", "us", "give", "show", "explain", "describe",
}

SELECTOR_TOOL = {
    "toolSpec": {
        "name": "select_next_questions",
        "description": (
            "Pick the IDs of 3 to 4 questions from the provided bank that the user "
            "would most naturally ask NEXT — i.e., adjacent topics they have not "
            "yet covered. Do not invent IDs. Do not pick IDs whose text is just a "
            "rewording of what the user just asked."
        ),
        "inputSchema": {
            "json": {
                "type": "object",
                "properties": {
                    "question_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": MIN_PICKS,
                        "maxItems": MAX_PICKS,
                    }
                },
                "required": ["question_ids"],
            }
        },
    }
}


@lru_cache(maxsize=1)
def bedrock_client():
    return boto3.client("bedrock-runtime", region_name=os.environ["AWS_REGION"])


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if w not in _STOPWORDS and len(w) > 2}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _build_prompt(
    topic_id: str,
    current_question: str,
    previous_questions: list[str],
    last_answer: str,
) -> str:
    bank = [{"id": q.id, "text": q.text, "tags": q.tags} for q in load_bank(topic_id)]

    answer_block = (
        "The assistant just answered:\n"
        f"  {last_answer!r}\n\n"
        if last_answer.strip()
        else ""
    )

    return (
        f"You are picking follow-up questions for a chat scoped to the topic "
        f"'{topic_id}'.\n\n"
        "The user just asked:\n"
        f"  {current_question!r}\n\n"
        f"{answer_block}"
        "Previously in this session they asked:\n"
        f"  {json.dumps(previous_questions, indent=2)}\n\n"
        "Here is the full curated question bank for this topic. You MUST pick "
        f"{MIN_PICKS}-{MAX_PICKS} IDs from this bank only:\n"
        f"{json.dumps(bank, indent=2)}\n\n"
        "Rules for your picks:\n"
        "  1. Treat the user's current question as ALREADY ANSWERED. Do NOT pick\n"
        "     IDs whose text is essentially the same question reworded.\n"
        "  2. Look at the assistant's answer above. If it already covered a\n"
        "     bank entry in depth, do NOT pick that entry.\n"
        "  3. Pull on threads the answer mentioned but did not fully unpack —\n"
        "     concepts dropped in passing, named entities, deferrals.\n"
        "  4. Pick questions on DIFFERENT, ADJACENT topics within this topic.\n"
        "  5. Maximize topical diversity across the picks.\n"
        "  6. Never pick IDs whose text matches any of the previous questions.\n\n"
        "Call select_next_questions with your chosen IDs."
    )


def _select_via_bedrock(
    topic_id: str,
    current_question: str,
    previous_questions: list[str],
    last_answer: str,
) -> list[str]:
    response = bedrock_client().converse(
        modelId=os.environ["MODEL_ID_SELECTOR"],
        messages=[
            {
                "role": "user",
                "content": [
                    {"text": _build_prompt(topic_id, current_question, previous_questions, last_answer)}
                ],
            }
        ],
        toolConfig={
            "tools": [SELECTOR_TOOL],
            "toolChoice": {"tool": {"name": "select_next_questions"}},
        },
        inferenceConfig={"maxTokens": 400, "temperature": 0.2},
    )
    for block in response["output"]["message"]["content"]:
        if "toolUse" in block:
            ids = block["toolUse"]["input"].get("question_ids", [])
            if isinstance(ids, list):
                return [str(x) for x in ids]
    return []


@router.post("/suggestions", response_model=SuggestOut)
def suggestions(body: SuggestIn) -> SuggestOut:
    # Empty-thread case: no LLM call, just return intro-tagged questions
    # from THIS topic's bank.
    if not body.current_question.strip():
        return SuggestOut(
            question_ids=[q.id for q in intro_questions(body.topic_id, MAX_PICKS)]
        )

    try:
        ids = _select_via_bedrock(
            body.topic_id,
            body.current_question,
            body.previous_questions,
            body.last_answer,
        )
    except Exception:  # noqa: BLE001
        log.exception("selector call failed; falling back to intro questions")
        ids = [q.id for q in intro_questions(body.topic_id, MAX_PICKS)]

    bank = bank_index(body.topic_id)

    forbidden_token_sets = [
        _tokenize(t) for t in [*body.previous_questions, body.current_question]
    ]
    if body.last_answer.strip():
        forbidden_token_sets.append(_tokenize(body.last_answer))
    previous_texts = {p.strip().lower() for p in body.previous_questions}

    filtered: list[str] = []
    rejected: list[tuple[str, str, float]] = []
    for qid in ids:
        q = bank.get(qid)
        if q is None:
            continue
        if q.text.strip().lower() in previous_texts:
            continue
        if qid in filtered:
            continue
        chip_tokens = _tokenize(q.text)
        worst = max((_jaccard(chip_tokens, f) for f in forbidden_token_sets), default=0.0)
        if worst >= SIMILARITY_DROP_THRESHOLD:
            rejected.append((qid, q.text, worst))
            continue
        filtered.append(qid)

    if rejected:
        log.info("suggestions[%s]: dropped %d near-duplicate picks: %s",
                 body.topic_id, len(rejected), rejected)

    if len(filtered) < MIN_PICKS:
        for q in load_bank(body.topic_id):
            if q.id in filtered:
                continue
            if q.text.strip().lower() in previous_texts:
                continue
            chip_tokens = _tokenize(q.text)
            worst = max((_jaccard(chip_tokens, f) for f in forbidden_token_sets), default=0.0)
            if worst >= SIMILARITY_DROP_THRESHOLD:
                continue
            filtered.append(q.id)
            if len(filtered) >= MIN_PICKS:
                break

    return SuggestOut(question_ids=filtered[:MAX_PICKS])
