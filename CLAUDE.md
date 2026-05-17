# Smart_Frontend — agent instructions

Canned-question chatbot: React (Vite + assistant-ui) frontend, FastAPI + AWS Strands backend, Bedrock for both Sonnet (answers) and Haiku (selector).

## Hard invariants — do not violate

1. **Questions are NEVER invented by the LLM.** The bank lives in `backend/data/questions.yaml` and the selector returns IDs only. The display text is always looked up from the bank, never read from the LLM response.
2. **Two LLM calls per turn**, both on Bedrock, fired **in parallel** from the frontend:
   - `/chat` → Strands Agent with `FileSessionManager` (Sonnet, streamed via SSE).
   - `/suggestions` → stateless boto3 Converse call with forced tool use (Haiku).
3. **The selector sees the user's question, not the agent's answer.** Input is `current_question + previous_questions`. Don't pass message history that includes assistant turns into the selector.
4. **Defensive ID filter** in `suggestions.py` drops any returned ID not in the bank. Even with schema-enforced tool use, keep this — it's the curation guarantee.

## File map

```
backend/
  app/
    main.py          FastAPI app, CORS for :5173
    chat.py          /chat — Strands Agent + SSE
    suggestions.py   /suggestions — Bedrock Converse + tool_choice forced
    bank.py          load_bank, bank_index, intro_questions, GET /bank
    schemas.py       Pydantic models
  data/
    questions.yaml   the bank — edit text/tags here, NEVER hardcode in Python
  pyproject.toml
  .env.example       MODEL_ID_ANSWER, MODEL_ID_SELECTOR, AWS_REGION

frontend/
  src/
    App.tsx                       mounts ChatPage, fetches bank + intro chips on load
    runtime.ts                    useLocalRuntime(answerAdapter)
    adapters/answerAdapter.ts     SSE consumer; fires /suggestions in parallel
    components/Thread.tsx         assistant-ui primitives — message list + composer
    components/ChipBar.tsx        reads chipIds from store; on click → runtime.thread.append
    store.ts                      Zustand: bank + chipIds + loading
    api.ts                        session_id (uuid in localStorage), SSE parser
```

## Common changes

- **Add/remove questions**: edit `questions.yaml`. Restart uvicorn. Frontend re-fetches via `GET /bank` on page reload.
- **Change selector model**: `MODEL_ID_SELECTOR` in `.env`. Must be a Claude model that supports tool use on Bedrock.
- **Change answer model**: `MODEL_ID_ANSWER` in `.env`.
- **Selector prompt tuning**: `_build_prompt` in `backend/app/suggestions.py`. Keep "MUST pick from this bank only" language — the model otherwise will sometimes try to write a new question into the tool args.

## Pitfalls observed

- Strands requires `region_name` set explicitly on `BedrockModel` (issue #732) — already wired through `AWS_REGION`.
- The SSE consumer parses `event:` + `data:` records separated by double-newlines. Don't switch to fetch streaming without re-implementing that.
- `useChatStore.getState()` is used from inside the adapter (non-React context). Don't try to use `useChatStore()` hook there — it will throw.

## Running

See `README.md`. Two terminals: `uvicorn` for backend, `npm run dev` for frontend.
