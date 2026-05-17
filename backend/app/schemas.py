from __future__ import annotations

from pydantic import BaseModel, Field


class Question(BaseModel):
    id: str
    text: str
    tags: list[str] = Field(default_factory=list)


class BankOut(BaseModel):
    questions: list[Question]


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
