from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# v3 curiosity-engine fields. All optional — if absent, behavior falls back
# to v2 (purely topical selection). A question is "annotated" once it has
# at least `concept` and `kind`; `prereqs`/`unlocks` are softer additions.
#
# Taxonomy extended from FollowupQG (arXiv 2309.05007) — a study of ~3K
# real human follow-up questions on Reddit ELI5. Their finding: humans
# use a MIX of cognitive strategies, but LLMs collapse to ~80% deeper-
# explanation ("interpretation"). Naming our kinds after their taxonomy
# nudges the selector to span the same diversity.
#
#   intro / depth / adjacent / synthesis / compare   (v3 originals — kept)
#   counterfactual                                    (NEW — "what if X were Y?")
#   creative                                          (NEW — "could X be used for…")
#   definition                                        (NEW — alias for intro; clarifies
#                                                       a term rather than introduces a
#                                                       new concept)
#   interpretation                                    (NEW — alias for depth; "why
#                                                       does X work this way?")
#   relating                                          (NEW — alias for compare;
#                                                       "how does X relate to Z?")
QuestionKind = Literal[
    "intro",
    "depth",
    "adjacent",
    "synthesis",
    "compare",
    # ── extended (FollowupQG-aligned) ────────────────────────────────────
    "counterfactual",
    "creative",
    "definition",
    "interpretation",
    "relating",
]


class Question(BaseModel):
    id: str
    text: str
    tags: list[str] = Field(default_factory=list)
    # ── v3 fields ───────────────────────────────────────────────────────
    concept: str | None = None
    kind: QuestionKind | None = None
    prereqs: list[str] = Field(default_factory=list)
    unlocks: list[str] = Field(default_factory=list)


class BankOut(BaseModel):
    questions: list[Question]


class JourneyState(BaseModel):
    """Per-(topic, session) record of what the user has been exposed to.

    Persisted alongside Strands' chat history at
    sessions/{topic_id}/{session_id}/journey.json. Updated by
    suggestions.py at the start of each /suggestions call (right before
    the selector picks new chips).
    """

    covered_concepts: list[str] = Field(default_factory=list)
    asked_question_ids: list[str] = Field(default_factory=list)
    kind_history: list[str] = Field(default_factory=list)
    turn_count: int = 0
    updated_at: str = ""


class ChatIn(BaseModel):
    session_id: str
    topic_id: str
    message: str


class SuggestIn(BaseModel):
    session_id: str
    topic_id: str
    current_question: str = ""
    previous_questions: list[str] = Field(default_factory=list)
    # The assistant's answer to current_question. Optional — selector falls
    # back to question-only logic if empty. Used to (1) steer chips toward
    # threads the answer mentioned and (2) avoid suggesting chips whose
    # answers would just repeat what the user already heard.
    last_answer: str = ""


class SuggestOut(BaseModel):
    question_ids: list[str]
