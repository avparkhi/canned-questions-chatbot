from __future__ import annotations

import json
import logging
import os
import re
from functools import lru_cache

import boto3
from fastapi import APIRouter

from .bank import bank_index, intro_questions, load_bank
from .journey import (
    load_journey,
    persist_journey,
    update_journey_from_question,
)
from .schemas import JourneyState, Question, SuggestIn, SuggestOut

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
            "would most naturally ask NEXT. Plan a coherent trajectory: avoid "
            "concepts already covered, respect prereqs, and mix question KINDS "
            "(don't pile on more depth after a depth turn). Do not invent IDs."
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


def _bank_entry_for_prompt(q: Question) -> dict:
    """Shape one bank entry for the selector prompt. Includes v3 fields
    only when present so the model isn't confused by null fields on
    unannotated entries."""
    out: dict = {"id": q.id, "text": q.text, "tags": q.tags}
    if q.concept:
        out["concept"] = q.concept
    if q.kind:
        out["kind"] = q.kind
    if q.prereqs:
        out["prereqs"] = q.prereqs
    return out


def _build_prompt(
    topic_id: str,
    current_question: str,
    previous_questions: list[str],
    last_answer: str,
    journey: JourneyState,
) -> str:
    bank = [_bank_entry_for_prompt(q) for q in load_bank(topic_id)]

    answer_block = (
        "The assistant just answered:\n"
        f"  {last_answer!r}\n\n"
        if last_answer.strip()
        else ""
    )

    # v3 journey block — only shown when there's something to report. On
    # an empty/unannotated journey we fall back to the v2 prompt shape.
    journey_block = ""
    if journey.covered_concepts or journey.kind_history:
        journey_block = (
            "User's learning journey so far:\n"
            f"  covered concepts: {json.dumps(journey.covered_concepts)}\n"
            f"  recent kinds:     {json.dumps(journey.kind_history[-5:])}\n"
            f"  turn count:       {journey.turn_count}\n\n"
        )

    return (
        f"You are picking follow-up questions for a chat scoped to the topic "
        f"'{topic_id}'.\n\n"
        "The user just asked:\n"
        f"  {current_question!r}\n\n"
        f"{answer_block}"
        "Previously in this session they asked:\n"
        f"  {json.dumps(previous_questions, indent=2)}\n\n"
        f"{journey_block}"
        # User-POV framing — borrowed from Open WebUI's task-model template.
        # Without it, selectors sometimes pick bank entries phrased as
        # assistant statements; this one line keeps picks user-shaped.
        "All picks must be questions the USER would ask the assistant "
        "(not statements the assistant would make).\n\n"
        "Here is the full curated question bank for this topic. Each entry "
        "may carry curiosity-graph metadata (`concept`, `kind`, `prereqs`); "
        f"use it when present. You MUST pick {MIN_PICKS}-{MAX_PICKS} IDs from "
        "this bank only:\n"
        f"{json.dumps(bank, indent=2)}\n\n"
        "Rules for your picks (trajectory planning):\n"
        "  1. Treat the user's current question as ALREADY ANSWERED. Do NOT pick\n"
        "     IDs whose text is essentially the same question reworded.\n"
        "  2. If the assistant's answer already covered a bank entry in depth,\n"
        "     do NOT pick that entry — it would just repeat what the user heard.\n"
        "  3. CONCEPT COVERAGE: do NOT pick IDs whose `concept` is in the\n"
        "     'covered concepts' list above. Those concepts are already known.\n"
        "  4. PREREQS: do NOT pick IDs whose `prereqs` are not ALL in the\n"
        "     'covered concepts' list. Wait until prereqs are met to suggest.\n"
        "  5. KIND VARIETY / pacing: if the recent kinds are mostly 'depth',\n"
        "     prefer 'adjacent' or 'synthesis' or 'compare' next. After 'intro',\n"
        "     OK to go 'depth'. Aim for a mix across the 3-4 picks.\n"
        "  6. Pull on threads the answer mentioned but did not fully unpack —\n"
        "     concepts dropped in passing, named entities, deferrals.\n"
        "  7. Maximize NEW concepts unlocked across your picks (breadth).\n"
        "  8. Never pick IDs whose text matches any of the previous questions.\n\n"
        "Call select_next_questions with your chosen IDs."
    )


def _select_via_bedrock(
    topic_id: str,
    current_question: str,
    previous_questions: list[str],
    last_answer: str,
    journey: JourneyState,
) -> list[str]:
    response = bedrock_client().converse(
        modelId=os.environ["MODEL_ID_SELECTOR"],
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "text": _build_prompt(
                            topic_id,
                            current_question,
                            previous_questions,
                            last_answer,
                            journey,
                        )
                    }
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


def _passes_v3_gates(
    q: Question,
    covered: set[str],
    forbid_concept: bool = True,
    forbid_unmet_prereqs: bool = True,
) -> bool:
    """Server-side curiosity-graph filters. Each check no-ops when the
    relevant field is absent on q, so unannotated banks behave like v2."""
    if forbid_concept and q.concept and q.concept in covered:
        return False
    if forbid_unmet_prereqs and q.prereqs:
        if not all(p in covered for p in q.prereqs):
            return False
    return True


@router.post("/suggestions", response_model=SuggestOut)
def suggestions(body: SuggestIn) -> SuggestOut:
    # ── v3 — load + update journey BEFORE building the prompt ───────────
    # Journey records what concepts the user has been exposed to.
    # update_journey_from_question() looks up the user's question text
    # in the topic's bank; if matched, it adds that question's `unlocks`
    # to covered_concepts and bumps kind_history/turn_count.
    bank_list = load_bank(body.topic_id)
    journey = load_journey(body.topic_id, body.session_id)
    journey, matched = update_journey_from_question(
        journey, bank_list, body.current_question
    )
    if matched is not None:
        persist_journey(body.topic_id, body.session_id, journey)
        log.info(
            "journey[%s/%s]: +%s (concept=%s, kind=%s), covered=%d, turn=%d",
            body.topic_id,
            body.session_id[:8],
            matched.id,
            matched.concept,
            matched.kind,
            len(journey.covered_concepts),
            journey.turn_count,
        )

    covered = set(journey.covered_concepts)

    # Empty-thread case: no LLM call, just return intro-tagged questions
    # from THIS topic's bank. Skip prereq gating — by definition the user
    # has covered nothing on first load, so intros (even ones we author
    # with prereqs=[strands_intro] to encode "follow-up to intro") need
    # to be allowed through. We still respect concept-coverage so that if
    # someone re-triggers the empty path mid-session we don't re-show
    # what they've already seen.
    if not body.current_question.strip():
        intros = [
            q
            for q in intro_questions(body.topic_id, MAX_PICKS * 2)
            if _passes_v3_gates(q, covered, forbid_unmet_prereqs=False)
        ]
        return SuggestOut(question_ids=[q.id for q in intros[:MAX_PICKS]])

    try:
        ids = _select_via_bedrock(
            body.topic_id,
            body.current_question,
            body.previous_questions,
            body.last_answer,
            journey,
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
    rejected: list[tuple[str, str, str]] = []
    for qid in ids:
        q = bank.get(qid)
        if q is None:
            continue
        if q.text.strip().lower() in previous_texts:
            rejected.append((qid, q.text, "previous-text"))
            continue
        if qid in filtered:
            continue
        # v3 curiosity-graph gates
        if not _passes_v3_gates(q, covered):
            reason = (
                "concept-covered"
                if q.concept and q.concept in covered
                else "unmet-prereqs"
            )
            rejected.append((qid, q.text, reason))
            continue
        # v2 Jaccard near-duplicate filter
        chip_tokens = _tokenize(q.text)
        worst = max(
            (_jaccard(chip_tokens, f) for f in forbidden_token_sets), default=0.0
        )
        if worst >= SIMILARITY_DROP_THRESHOLD:
            rejected.append((qid, q.text, f"jaccard={worst:.2f}"))
            continue
        filtered.append(qid)

    if rejected:
        log.info(
            "suggestions[%s]: dropped %d picks: %s",
            body.topic_id,
            len(rejected),
            rejected,
        )

    if len(filtered) < MIN_PICKS:
        for q in bank_list:
            if q.id in filtered:
                continue
            if q.text.strip().lower() in previous_texts:
                continue
            if not _passes_v3_gates(q, covered):
                continue
            chip_tokens = _tokenize(q.text)
            worst = max(
                (_jaccard(chip_tokens, f) for f in forbidden_token_sets), default=0.0
            )
            if worst >= SIMILARITY_DROP_THRESHOLD:
                continue
            filtered.append(q.id)
            if len(filtered) >= MIN_PICKS:
                break

    return SuggestOut(question_ids=filtered[:MAX_PICKS])
