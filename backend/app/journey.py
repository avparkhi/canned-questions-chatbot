"""Per-(topic, session) journey state — v3 curiosity engine.

A JSON sidecar that lives alongside Strands' own session files at
``sessions/{topic_id}/{session_id}/journey.json``. Records what concepts
the user has been exposed to so the selector can:

  • skip questions covering already-covered concepts
  • gate questions whose prereqs aren't satisfied yet
  • pace cognitive load via kind-history awareness

All journey updates happen INSIDE /suggestions handling (before the
selector call), keyed on exact text match between the user's question
and a bank entry. Composer-typed messages that don't match any bank
entry simply skip the update — the journey only grows when a known
question is asked, which is the desired safety property.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from .schemas import JourneyState, Question

log = logging.getLogger(__name__)

# Mirror chat.py's SESSIONS_DIR; computed lazily so test/dev overrides work.
SESSIONS_DIR = Path(os.environ.get("SESSIONS_DIR", "./sessions")).resolve()


def _journey_path(topic_id: str, session_id: str) -> Path:
    return SESSIONS_DIR / topic_id / f"session_{session_id}" / "journey.json"


def load_journey(topic_id: str, session_id: str) -> JourneyState:
    """Read journey.json for this (topic, session). Returns an empty
    JourneyState if the file doesn't exist yet — first turn of a new
    session, or unannotated bank."""
    path = _journey_path(topic_id, session_id)
    if not path.exists():
        return JourneyState()
    try:
        raw = json.loads(path.read_text())
        return JourneyState(**raw)
    except Exception:  # noqa: BLE001
        # Corrupt file: log + start fresh. Don't block the request.
        log.exception("journey: failed to load %s; starting fresh", path)
        return JourneyState()


def persist_journey(topic_id: str, session_id: str, journey: JourneyState) -> None:
    """Write journey.json atomically (write to .tmp + rename). Parent
    dirs are created if needed."""
    path = _journey_path(topic_id, session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(journey.model_dump_json(indent=2))
    tmp.replace(path)


def find_question_by_text(bank: list[Question], text: str) -> Question | None:
    """Reverse-lookup a bank entry by exact (case-insensitive, whitespace-
    trimmed) text match. Used so a chip click — which sends the question
    text, not its id — can still be linked back to the bank entry that
    declared it. Returns None for composer-typed text that doesn't match
    any bank entry; the journey simply skips that turn."""
    needle = text.strip().lower()
    if not needle:
        return None
    for q in bank:
        if q.text.strip().lower() == needle:
            return q
    return None


def update_journey_from_question(
    journey: JourneyState,
    bank: list[Question],
    current_question_text: str,
) -> tuple[JourneyState, Question | None]:
    """Pure update — given the user's question text, look it up in the
    bank and (if found) extend the journey with that question's
    `unlocks` concepts plus metadata.

    Returns ``(updated_journey, matched_question_or_None)``. The match
    is also returned so the caller can log what was recorded.

    No-ops (return the journey unchanged) if:
      • the question text doesn't match any bank entry
      • the matched entry has neither `concept` nor `unlocks`
        (i.e. the bank hasn't been v3-annotated yet)
    """
    matched = find_question_by_text(bank, current_question_text)
    if matched is None:
        return journey, None

    # Build the set of concepts to add. `unlocks` is canonical; if absent
    # fall back to the question's primary `concept`. This keeps the model
    # forgiving for partially-annotated banks.
    new_concepts: list[str] = []
    if matched.unlocks:
        new_concepts.extend(matched.unlocks)
    elif matched.concept:
        new_concepts.append(matched.concept)

    if not new_concepts and not matched.kind and matched.id in journey.asked_question_ids:
        # Already-asked + zero-info — skip entirely.
        return journey, matched

    # Merge, preserving order (set semantics but stable for debugging).
    covered = list(journey.covered_concepts)
    for c in new_concepts:
        if c not in covered:
            covered.append(c)

    asked = list(journey.asked_question_ids)
    if matched.id not in asked:
        asked.append(matched.id)

    kinds = list(journey.kind_history)
    if matched.kind:
        kinds.append(matched.kind)

    updated = JourneyState(
        covered_concepts=covered,
        asked_question_ids=asked,
        kind_history=kinds,
        turn_count=journey.turn_count + 1,
        updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    return updated, matched
