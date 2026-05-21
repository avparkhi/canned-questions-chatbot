# Canned-Questions Chatbot — Design Document

> A topic-routed FAQ chatbot where every clickable question comes from a
> curated YAML bank, an LLM **picks** but never **invents** them, and a
> per-session journey-graph plans the trajectory of what to surface next.

**Live at**: https://github.com/avparkhi/canned-questions-chatbot

---

## TL;DR

```
[User] picks a topic ──► chats ──► clicks a curated chip ──► gets streamed answer
                                                 │
                                                 ▼
                                       LLM picks the next 3-4 chips
                                       from a YAML bank (it cannot
                                       invent text) using the user's
                                       journey graph (what they've
                                       already covered, prereqs,
                                       cognitive variety).
```

Three production-grade properties enforced by design:

1. **The LLM cannot invent questions** — Bedrock's forced `tool_choice` returns IDs that must exist in our YAML; any unknown ID is dropped server-side.
2. **Each topic owns its own world** — separate bank, separate system prompt, separate session history, separate journey state. Per-topic isolation by directory + by-keying.
3. **The next chips are planned, not just picked** — a per-session journey records covered concepts, prereqs gate hard topics until foundations are met, and a "kind" taxonomy (intro / depth / counterfactual / etc.) is mixed for cognitive variety.

---

## §1 Problem

Building a chat experience where:

- The user can **explore a bounded topic** (e.g. "AWS Strands Agents") by clicking suggested questions.
- The suggestions feel **adaptive** — each click moves the conversation forward, never sideways or backwards.
- The product team controls exactly what questions are askable — no LLM hallucinations of features that don't exist.
- Three topics ship at launch (Strands / LangGraph / CrewAI), with clean separation and no cross-talk.

Stock chatbot UX (a single composer + free-form answers) fails on multiple fronts:

| Problem | Why it happens |
|---|---|
| Users don't know what to ask | They lack the vocabulary to query the topic |
| Suggestions hallucinate | LLM-generated chips can ask about features that don't exist |
| Suggestions repeat | No memory of what's been covered → same chips reappear |
| Suggestions overwhelm | All "drill-down" with no breadth, after a heavy answer |

This design solves all four.

---

## §2 Goals & non-goals

### Goals

- **Curated trust**: every chip text traces to a YAML entry the product team owns.
- **Adaptive surfaces**: the LLM still chooses *which* chips show next, given the conversation so far.
- **Topic-scoped**: switching topics gives a fresh chat scoped to that topic, with its own grounding.
- **Cognitive trajectory**: chip choices follow a DAG (prereqs + concept coverage + kind variety).
- **Smooth UX**: chips never disappear into a blank area; selector latency is masked.
- **Swappable infrastructure**: every box scales independently (cf. §10).

### Non-goals (v3.1)

- LLM-generated question text (deliberately ruled out)
- RAG over external docs (the LLM is grounded by topic system prompts, not retrieval)
- Multi-tenant authentication
- Cross-topic comparison answers in a single conversation
- Visualization of the concept DAG to the end user

---

## §3 High-level architecture

```
┌──────────────────────────── BROWSER (:5173) ─────────────────────────────┐
│                                                                          │
│   React 19 + Vite + assistant-ui + Zustand + Tailwind                    │
│                                                                          │
│   App.tsx                                                                │
│     ├─ no ?topic= in URL ──► TopicPicker (3 cards)                       │
│     └─ ?topic=X present  ──► ChatPage(topic=X)                           │
│           • TopicSwitcher pill in header                                 │
│           • Thread shows user + assistant bubbles                        │
│           • ChipBar shows 4 buttons or 4 ▒▒ skeletons                    │
│           • answerAdapter: POST /chat (SSE)                              │
│                            then POST /suggestions                        │
└──────────────────────────────────┬───────────────────────────────────────┘
                                   │  Vite proxies /topics, /bank,
                                   │  /chat, /suggestions
                                   ▼
┌──────────────── FASTAPI (:8000) ─────────────────────────────────────────┐
│                                                                          │
│   GET  /topics       ◄── topics.yaml registry                            │
│   GET  /bank?topic=  ◄── data/banks/{topic}.yaml                         │
│   POST /chat   (SSE) ◄── Strands Agent (Sonnet 4.6) + AG-UI protocol     │
│                          per-topic system_prompt + FileSessionManager    │
│   POST /suggestions  ◄── Bedrock Haiku 4.5, forced tool_choice           │
│                          + journey.json (per topic, per session)         │
│                          + concept-coverage + prereq gates + Jaccard     │
└──────────────────────────────────┬───────────────────────────────────────┘
                                   │  boto3
                                   ▼
                       ┌────── AWS BEDROCK ──────┐
                       │ Sonnet 4.6 — answers    │
                       │ Haiku  4.5 — selector   │
                       └─────────────────────────┘
                                   │
                                   ▼
                       ┌────── LOCAL DISK ───────┐
                       │ data/topics.yaml        │
                       │ data/banks/*.yaml       │
                       │ sessions/{topic}/...    │
                       │   chat history + journey│
                       └─────────────────────────┘
```

### Per-turn data flow

```
1.  user clicks chip
2.  answerAdapter:
      clearChips + suggestionsLoading=true   →  4 skeletons appear
      yield empty content                    →  empty assistant bubble + ▌
3.  POST /chat {topic, session, message}    →  AG-UI SSE stream
4.  tokens append to bubble in real time
5.  RUN_FINISHED  →  selector kick:
      POST /suggestions {topic, session, current_q, prev_qs, last_answer}
6.  selector returns 3-4 IDs
7.  chip texts looked up from cached bank
8.  skeleton swaps to real buttons
9.  loop forever
```

---

## §4 Evolution: v1 → v2 → v3 → v3.1

```
v1   single-topic chatbot (AWS Strands)
     • LLM selects from one bank
     • SSE streaming
     • assistant-ui chip UX

v2   multi-topic (Strands / LangGraph / CrewAI)
     • per-topic bank, system prompt, session dir
     • topic picker + header switcher
     • URL ?topic= + localStorage mirror
     • AG-UI protocol adopted on /chat
     • Sonnet 4.6 (grounded), Haiku 4.5 (selector)

v3   curiosity engine
     • bank becomes a DAG: concept + kind + prereqs + unlocks per Q
     • per-(topic, session) journey.json tracks covered + asked + kinds
     • selector becomes a trajectory planner
     • server-side gates: concept-covered, unmet-prereqs, Jaccard dedupe

v3.1 polish from production-grade prior art
     • FollowupQG-aligned kind taxonomy (counterfactual, creative,
       definition, interpretation, relating added)
     • Open WebUI's "user-POV" framing fragment in selector prompt
     • Open Assistant's ≤12-word hard cap enforced via lint script
```

---

## §5 Data model

### Topic registry — `backend/data/topics.yaml`

One file, the source of truth for what topics exist and how the answer agent is grounded for each.

```yaml
topics:
  - id: strands
    name: AWS Strands Agents
    description: AWS's open-source Python SDK for building agents on Bedrock.
    icon: "⚙️"
    system_prompt: |
      You are an expert on AWS Strands Agents, the open-source Python SDK
      for building AI agents on Amazon Bedrock (launched mid-2025). ...
      ~300 tokens of authoritative facts that ground every answer.

  - id: langgraph
    name: LangGraph
    ...

  - id: crewai
    name: CrewAI
    ...
```

The `system_prompt` is what makes the answer agent topic-aware. Sonnet's training cutoff is fuzzy on newer frameworks; the system prompt makes up the difference.

### Question bank — `backend/data/banks/{topic}.yaml`

One file per topic. Each entry is a node in the curiosity DAG.

```yaml
- id: q_06
  text: "What is FileSessionManager and when should I use it?"
  tags: [strands, sessions]
  concept: file_session_manager        # primary concept this Q is "about"
  kind: depth                          # role in the journey
  prereqs: [sessions]                  # must be covered first
  unlocks: [file_session_manager, persistence]  # added to journey on ask
```

#### Kind taxonomy (v3.1 — FollowupQG-aligned)

The taxonomy is borrowed from the FollowupQG paper (arXiv 2309.05007), which studied ~3K real human follow-up questions on Reddit ELI5. Their finding: humans use a *mix* of cognitive strategies; LLMs collapse to ~80% deeper-explanation. Our kind values nudge the selector toward that diversity.

| Kind | What it does | Example |
|---|---|---|
| `intro` / `definition` | Cold-start; introduces a concept | "What is Strands?" |
| `depth` / `interpretation` | Drills into a known concept | "How does FileSessionManager work?" |
| `adjacent` | Lateral exploration | "How do I stream a Strands response?" |
| `compare` / `relating` | Contrasts two things | "Strands vs LangChain?" |
| `synthesis` | Connects ≥2 prior concepts | "How do I build multi-agent with hooks?" |
| `counterfactual` | What-if scenarios | "What if my agent loop runs forever?" |
| `creative` | New applications / extensions | "Could a Strands agent control a robot?" |

### Journey state — `backend/sessions/{topic}/{session_id}/journey.json`

```json
{
  "covered_concepts":     ["strands_intro", "sessions", "file_session_manager"],
  "asked_question_ids":   ["q_01", "q_05", "q_06"],
  "kind_history":         ["intro", "intro", "depth"],
  "turn_count":           3,
  "updated_at":           "2026-05-21T14:38:02+00:00"
}
```

Updated by `suggestions.py` on each call, before the selector runs. The user's current question is reverse-text-matched against the bank; if matched, its `unlocks` are added to `covered_concepts`.

---

## §6 Component walkthrough

### Backend (`backend/app/`)

| File | Responsibility |
|---|---|
| `main.py` | FastAPI app, CORS, router mounting |
| `topics.py` | Loads `topics.yaml`, exposes `GET /topics` and `get_topic(id)` |
| `bank.py` | Loads `data/banks/{topic}.yaml` per request (`lru_cache(16)`); `GET /bank?topic=` |
| `chat.py` | `POST /chat` — builds a per-(topic, session) Strands Agent and streams its answer as AG-UI events |
| `suggestions.py` | `POST /suggestions` — the trajectory planner. Loads journey, updates it, builds rich prompt, calls Haiku, filters server-side, persists journey |
| `journey.py` | Pure file I/O for journey.json + reverse text-match helper |
| `schemas.py` | Pydantic models (`Question`, `JourneyState`, request/response types) |

### Frontend (`frontend/src/`)

| File | Responsibility |
|---|---|
| `App.tsx` | Reads `?topic=` from URL/localStorage; routes to TopicPicker or ChatPage |
| `runtime.ts` | `useLocalRuntime(answerAdapter)` from assistant-ui |
| `adapters/answerAdapter.ts` | The brain. POSTs /chat (SSE), consumes AG-UI events, then POSTs /suggestions with timeout + fallback |
| `api.ts` | HTTP clients, AG-UI stream parser, session_id management |
| `store.ts` | Zustand: topics, currentTopic, bank, chipIds, suggestionsLoading |
| `components/TopicPicker.tsx` | 3-card landing screen |
| `components/TopicSwitcher.tsx` | Header pill + dropdown to switch topics |
| `components/Thread.tsx` | assistant-ui primitives: messages + composer + topic-aware empty state |
| `components/ChipBar.tsx` | Renders 4 buttons or 4 ▒▒ skeleton pulses |

### Scripts

| Script | Purpose |
|---|---|
| `backend/scripts/lint_banks.py` | Author-time validator: max 12 words per Q, ID uniqueness, prereq referential integrity, at least one cold-start intro entry |

---

## §7 The 7 smart techniques that matter most

### 1. Two-LLM split (Sonnet for answers, Haiku for routing)

Sonnet 4.6 writes the answer (smart, expensive). Haiku 4.5 picks the next chips (cheap, fast, <500ms). Selector cost is ~10× lower than the answer it serves, so the curiosity engine adds <5% to per-turn spend.

### 2. Forced `tool_choice` for schema-enforced output

Selector calls Bedrock Converse API with:

```python
toolConfig = {
    "tools": [SELECTOR_TOOL],
    "toolChoice": {"tool": {"name": "select_next_questions"}},
}
```

The model is **forced** to return JSON matching:

```json
{ "question_ids": { "type": "array", "items": {"type": "string"},
                    "minItems": 3, "maxItems": 4 } }
```

No prose, no markdown, no chip text. Just IDs. Combined with a server-side filter that drops IDs not in the bank, this makes "the LLM cannot invent a question" structurally impossible to violate.

### 3. AG-UI streaming protocol (open standard)

`/chat` emits standard AG-UI events:

```
RUN_STARTED → TEXT_MESSAGE_START → TEXT_MESSAGE_CONTENT × N
            → TEXT_MESSAGE_END   → RUN_FINISHED
```

Any AG-UI-compatible frontend (CopilotKit, the AG-UI Dojo, etc.) can consume this stream without changes. The protocol's specifics — single `data:` lines per event, JSON payloads keyed by `type` — are handled by `ag_ui.encoder.EventEncoder` on the backend and a small CRLF-normalizing parser on the frontend.

### 4. Concept-DAG bank + journey-graph planning

Each Q has `prereqs` (gates) and `unlocks` (writes). Each session has a `journey.json` recording `covered_concepts`. The selector's prompt receives both, so it picks chips that:

- have all their `prereqs` in `covered_concepts`
- have `concept` NOT in `covered_concepts`
- span different `kind`s (not all-depth)

Server-side filters re-apply the gates as a belt-and-suspenders check.

### 5. Cognitive-load pacing

The selector prompt explicitly tells Haiku:

> "If the recent kinds are mostly 'depth', prefer 'adjacent' or 'synthesis' or 'compare' next. After 'intro', OK to go 'depth'."

This is the FollowupQG insight enforced at prompt time: real humans mix Interpretation, Definition, Counterfactual, Creative, and Relating across a conversation. The selector is nudged to do the same.

### 6. Three-layer defensive filtering

```
1. Schema (Bedrock)         → enforces IDs-only output
2. Server-side ID filter    → drops IDs not in this topic's bank
3. Server-side gates (v3)   → drops concept-covered + unmet-prereqs
4. Server-side Jaccard      → drops near-duplicate text (0.55 threshold)
5. Backfill from bank       → ensures ≥3 chips even after aggressive filtering
```

Any single layer failing is non-fatal because the others catch it.

### 7. Skeleton chips + 8s timeout + client fallback

The user **never** sees a blank chip area. While `/suggestions` is in flight, 4 pulsing skeleton pills hold the layout. If the call exceeds 8 seconds (rare; Haiku is fast), `answerAdapter.ts` falls back to 3 random un-asked chips from the locally cached bank. The chip area degrades gracefully.

---

## §8 Comparison to alternatives

I studied three reference implementations of "follow-up question suggestions" in chat UIs before settling on the curated-bank approach. The comparison is instructive — they all generate questions with an LLM and have no DAG.

|  | Open WebUI | FollowupQG (paper) | Open Assistant | **This system** |
|---|---|---|---|---|
| Question source | LLM-generated from chat history | LLM-generated from (Q, answer) | LLM-generated (proposed) | **Curated YAML** |
| Bank guarantee | ❌ | ❌ | ❌ | **Schema-enforced tool_choice** |
| Memory across turns | Last 6 messages | None | Unspecified | **journey.json with concepts + kinds + asked-IDs** |
| Prereq gating | ❌ | ❌ | ❌ | **DAG-enforced** |
| Per-topic isolation | ❌ | ❌ | ❌ | **Separate banks, prompts, sessions, journeys** |
| Cognitive variety | Prompt-vibes only | Measured but not enforced | ❌ | **kind-mixing rule in selector prompt + 7-kind taxonomy** |
| Hard length cap | ❌ | ❌ | ✓ ≤10 words | **lint enforces ≤12 words at edit time** |
| Answerability guarantee | ❌ | ❌ | ✓ (proposed) | **Partial — system prompt grounds Sonnet on topic facts** |

### What we borrowed

- From **FollowupQG**: the kind taxonomy (`counterfactual`, `creative`, `definition`, `interpretation`, `relating`) grounded in 3K real human follow-ups.
- From **Open WebUI**: the explicit "user-POV, directed to the assistant" framing line in the selector prompt.
- From **Open Assistant** issue #3010: the hard length cap, enforced at author time via `lint_banks.py`.

### What we did NOT borrow

- Open WebUI's `MESSAGES:END:6` pattern — strictly less powerful than `journey.json`.
- FollowupQG's seq2seq generation — generates question text from scratch, exactly what our curated-bank approach rules out.
- Open Assistant's "show one at a time" — they assumed a linear chat; our chips are a multi-button bar.

---

## §9 Tradeoffs locked

### Curated bank vs. LLM-generated

**Curated** wins for this product because:

- The product team owns the question space → editorial control, A/B testing
- Zero risk of "unanswerable question" failure (LLM hallucinates a question the agent can't answer)
- Consistent tone, length, framing
- The selector job is much simpler: pick from K options, not generate text

**Cost**: someone has to author and maintain `data/banks/*.yaml`. At ~30 entries per topic this is a one-day exercise per topic.

### Single shared session_id across topics (vs. per-topic uuid)

We use **one** `session_id` per browser in localStorage, but the backend keys session files by `(topic, session_id)`. Switching topics gives you a fresh conversation, but the same identity. Cleaner for future analytics; equivalent UX to per-topic uuids.

### Selector sees the full answer (vs. only the user's question)

**Sees the answer.** Adds ~500-2000 tokens to the selector prompt (~30% increase), but lets the selector:

- Avoid chips whose topic was already covered in depth by the answer
- Pull on threads the answer dropped in passing (named entities, "we'll cover X later")

At Haiku rates this is still <$0.001/turn. Worth it.

### Selector fires **after** the answer fully streams (not in parallel)

This was a deliberate trade. Early versions fired both in parallel for speed, but the selector picked weaker chips because it only saw the question, not the answer. v3 makes the selector wait. To mask the latency we (a) keep skeleton chips visible the whole time and (b) have an `EARLY_FIRE_CHARS = 2000` safety valve that fires `/suggestions` during the stream for very long answers.

---

## §10 Scaling roadmap

The architecture is local-dev today but every box swaps in place. To get to ~hundreds of concurrent users:

| When this breaks | Fix | Effort |
|---|---|---|
| 2+ backend instances | Swap `FileSessionManager` → `S3SessionManager` (one import change in `chat.py`) | 30 min |
| 10+ concurrent users | `slowapi` middleware + per-session token bucket | 30 min |
| 30+ topics or 100+ Qs/topic | Move YAML → DynamoDB (`topics` + `questions` + `journeys` tables) + tiny admin UI | 1-2 days |
| Multi-user product | Cognito or Auth0 + per-user session keying + per-user journeys | 1 day |
| Production deploy | CDK stack: ECS Fargate + ALB + S3 (sessions) + CloudFront/S3 (frontend) + Secrets Manager | 4-6 hrs |
| Cost monitoring | CloudWatch metric filters per topic, per model | 1 hr |

None of these require an architecture rewrite — they're targeted swaps. The selector / answer split, AG-UI protocol, and curiosity-graph schema all stay.

---

## §11 Future work

### Easy wins (low risk, high value)

- **Per-topic selector style** — add `selector_style: pragmatist|explorer|tutor` to `topics.yaml`; inject a small style block into the selector prompt. Same DAG, different "personality" per topic.
- **CI integration of `lint_banks.py`** — fail PRs that introduce >12-word questions or break the DAG.
- **LLM-tagged concept extraction from answers** — currently only the question's `unlocks` mark coverage. A small Haiku post-pass over each answer could detect "FileSessionManager was mentioned in passing" and update `covered_concepts` more aggressively.

### Medium investments

- **Embedding-based bank pre-filter** — at >50 entries per topic, Titan embedding similarity narrows the candidate pool before the LLM call. Keeps selector latency flat as the bank grows.
- **Pre-defined learning paths** — opt-in linear sequences ("Strands fundamentals path"). Selector falls back to the path when uncertain.
- **Visible journey indicator** — header chip showing "5/30 concepts covered" + a hover panel of covered concepts. Currently hidden by design (per the v3 plan), worth re-evaluating with users.

### Bigger pivots (if scope expands)

- **"Talk to your PDF/video" product** — RAG over user-uploaded content. The bank becomes auto-extracted per source; the curiosity engine generalizes. The infrastructure changes are real (vector DB, ingestion pipeline), but the selector/answer split, gates, and journey concepts transfer.
- **Multi-language support** — `system_prompt` per (topic, language) + bank entries translated. The selector logic is language-agnostic.

---

## §12 Repository structure

```
canned-questions-chatbot/
├── DESIGN.md                      ◄── this document
├── README.md                      ◄── quickstart
├── CLAUDE.md                      ◄── instructions for AI agents working on this repo
├── .gitignore
│
├── backend/
│   ├── pyproject.toml             ◄── strands-agents, fastapi, ag-ui-protocol
│   ├── .env.example               ◄── AWS_REGION, MODEL_ID_ANSWER, MODEL_ID_SELECTOR
│   │
│   ├── app/
│   │   ├── main.py                ◄── FastAPI app + CORS + router mount
│   │   ├── topics.py              ◄── GET /topics; loads topics.yaml
│   │   ├── bank.py                ◄── GET /bank?topic=; loads banks/{topic}.yaml
│   │   ├── chat.py                ◄── POST /chat (SSE) — Strands Agent + AG-UI
│   │   ├── suggestions.py         ◄── POST /suggestions — selector + filters
│   │   ├── journey.py             ◄── load/persist journey.json + reverse text-match
│   │   └── schemas.py             ◄── Pydantic models
│   │
│   ├── data/
│   │   ├── topics.yaml            ◄── topic registry + per-topic system prompts
│   │   └── banks/
│   │       ├── strands.yaml       ◄── 31 questions, fully annotated
│   │       ├── langgraph.yaml     ◄── 17 questions, fully annotated
│   │       └── crewai.yaml        ◄── 17 questions, fully annotated
│   │
│   ├── scripts/
│   │   └── lint_banks.py          ◄── author-time validator
│   │
│   └── sessions/                  ◄── (gitignored) per-(topic, session) state
│       └── {topic}/{session_id}/
│           ├── …Strands chat history files…
│           └── journey.json
│
└── frontend/
    ├── package.json
    ├── vite.config.ts             ◄── proxies /topics /bank /chat /suggestions
    ├── tsconfig.json
    ├── tailwind.config.js
    │
    └── src/
        ├── main.tsx
        ├── App.tsx                ◄── routes between TopicPicker and ChatPage
        ├── runtime.ts             ◄── useLocalRuntime(answerAdapter)
        ├── api.ts                 ◄── HTTP clients + AG-UI parser
        ├── store.ts               ◄── Zustand state
        │
        ├── adapters/
        │   └── answerAdapter.ts   ◄── the brain — SSE consumer + selector kick
        │
        └── components/
            ├── TopicPicker.tsx
            ├── TopicSwitcher.tsx
            ├── Thread.tsx
            └── ChipBar.tsx
```

---

## Appendix A — API reference

### `GET /topics`

```json
{
  "topics": [
    { "id": "strands",   "name": "AWS Strands Agents",
      "description": "...", "icon": "⚙️" },
    { "id": "langgraph", "name": "LangGraph",
      "description": "...", "icon": "🔗" },
    { "id": "crewai",    "name": "CrewAI",
      "description": "...", "icon": "👥" }
  ]
}
```

### `GET /bank?topic={id}`

```json
{
  "questions": [
    {
      "id": "q_01",
      "text": "What is AWS Strands Agents?",
      "tags": ["strands", "intro"],
      "concept": "strands_intro",
      "kind": "intro",
      "prereqs": [],
      "unlocks": ["strands_intro"]
    }
  ]
}
```

### `POST /chat` (Server-Sent Events)

Request:
```json
{ "session_id": "uuid", "topic_id": "strands", "message": "..." }
```

Response — `Content-Type: text/event-stream` with AG-UI events:
```
data: {"type":"RUN_STARTED","threadId":"strands:uuid","runId":"..."}\n\n
data: {"type":"TEXT_MESSAGE_START","messageId":"...","role":"assistant"}\n\n
data: {"type":"TEXT_MESSAGE_CONTENT","messageId":"...","delta":"..."}\n\n
...
data: {"type":"TEXT_MESSAGE_END","messageId":"..."}\n\n
data: {"type":"RUN_FINISHED","threadId":"...","runId":"..."}\n\n
```

### `POST /suggestions`

Request:
```json
{
  "session_id": "uuid",
  "topic_id": "strands",
  "current_question": "How does Strands handle sessions?",
  "previous_questions": ["What is Strands?"],
  "last_answer": "Strands handles sessions via session managers..."
}
```

Response:
```json
{ "question_ids": ["q_06", "q_17", "q_07"] }
```

---

## Appendix B — How to add a topic

```bash
# 1. Add a new topic to data/topics.yaml
- id: pydantic_ai
  name: Pydantic AI
  description: ...
  icon: "🐍"
  system_prompt: |
    You are an expert on Pydantic AI ...

# 2. Create data/banks/pydantic_ai.yaml with ~15+ questions
#    Each entry needs: id, text, tags, concept, kind, prereqs, unlocks

# 3. Lint it
cd backend && .venv/bin/python -m scripts.lint_banks

# 4. Restart uvicorn (YAML changes don't auto-reload)
# 5. Refresh the frontend → the new topic appears in the picker
```

No code changes required.

---

## Appendix C — How to verify the system is working

```bash
# A. Schema check
curl -s 'localhost:8000/bank?topic=strands' | jq '.questions[0]'
# expect: id, text, tags, concept, kind, prereqs, unlocks all present

# B. Intro chips (no LLM call)
curl -s -X POST localhost:8000/suggestions \
  -H 'Content-Type: application/json' \
  -d '{"session_id":"x","topic_id":"strands","current_question":"","previous_questions":[]}' \
  | jq
# expect: 4 IDs, all kind=intro with prereqs=[]

# C. Trajectory check
SESS=$(uuidgen | tr A-Z a-z)
rm -rf backend/sessions/strands/session_$SESS

# turn 1
curl -s -X POST localhost:8000/suggestions \
  -H 'Content-Type: application/json' \
  -d "{\"session_id\":\"$SESS\",\"topic_id\":\"strands\",
       \"current_question\":\"What is AWS Strands Agents?\",
       \"previous_questions\":[],\"last_answer\":\"...\"}" | jq

cat backend/sessions/strands/session_$SESS/journey.json
# expect: covered=[strands_intro], asked=[q_01], turn_count=1

# turn 2 — ask sessions
# … journey.covered grows to [strands_intro, sessions]
# … now q_06 (prereqs=[sessions]) becomes selectable
```

---

*— end of design —*

> Repo: https://github.com/avparkhi/canned-questions-chatbot
> Built with Strands Agents, AG-UI protocol, assistant-ui, AWS Bedrock (Sonnet 4.6 + Haiku 4.5).
