import type { ChatModelAdapter } from "@assistant-ui/react";
import { getSessionId, fetchSuggestions, parseAgUiStream } from "../api";
import { useChatStore } from "../store";

// Safety-valve threshold: if a streaming answer ever grows past this many
// chars, fire /suggestions in the background so the chips don't wait forever
// on a very long answer. For typical answers (~500-1500 chars) we don't hit
// this threshold and the selector fires only at end-of-stream — so it sees
// the FULL answer, not a partial snapshot. This was the behavior we want:
// next questions should be based on the complete answer.
const EARLY_FIRE_CHARS = 2000;

// Hard cap on selector latency. If /suggestions doesn't return inside this
// window we fall back to a client-side random pick from the bank so the chip
// area is never empty and never pulses forever.
const SUGGEST_TIMEOUT_MS = 8000;

function extractText(content: unknown): string {
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) return "";
  let out = "";
  for (const part of content) {
    if (part && typeof part === "object" && "type" in part && part.type === "text") {
      out += String((part as { text: string }).text);
    }
  }
  return out;
}

/** Pick up to 3 IDs from the cached bank that aren't the current question
 *  and weren't previously asked. Used as last-resort chips when /suggestions
 *  errors or times out. Random order so repeated failures don't show the
 *  same set every time. */
function fallbackChipIds(previousTexts: string[], currentText: string): string[] {
  const bank = useChatStore.getState().bank;
  const asked = new Set(
    [...previousTexts, currentText].map((s) => s.trim().toLowerCase()),
  );
  const pool = Object.values(bank).filter(
    (q) => !asked.has(q.text.trim().toLowerCase()),
  );
  // Fisher-Yates partial shuffle
  for (let i = 0; i < Math.min(3, pool.length); i++) {
    const j = i + Math.floor(Math.random() * (pool.length - i));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  return pool.slice(0, 3).map((q) => q.id);
}

export const answerAdapter: ChatModelAdapter = {
  async *run({ messages, abortSignal }) {
    const last = messages[messages.length - 1];
    const userText = extractText(last?.content);
    const previousUserTexts = messages
      .slice(0, -1)
      .filter((m) => m.role === "user")
      .map((m) => extractText(m.content))
      .filter(Boolean);

    const session_id = getSessionId();
    const topic_id = useChatStore.getState().currentTopic;
    if (!topic_id) {
      throw new Error("no topic selected — runtime invoked before topic picker");
    }

    // Skeleton chips for the WHOLE round trip. Cleared and replaced by real
    // chips (or fallback) once /suggestions resolves — possibly mid-stream.
    useChatStore.getState().clearChips();
    useChatStore.getState().setSuggestionsLoading(true);

    yield { content: [{ type: "text", text: "" }] };

    const res = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ session_id, topic_id, message: userText }),
      signal: abortSignal,
    });
    if (!res.ok || !res.body) {
      throw new Error(`/chat failed: ${res.status}`);
    }

    // Selector kicker — fires at most once per turn. We call it when the
    // streamed answer crosses EARLY_FIRE_CHARS, and also at end-of-stream
    // as a safety net for short answers that never reach the threshold.
    // Runs in the background; chip state lands in Zustand whenever the
    // selector resolves (often well before the answer stream finishes).
    let accumulated = "";
    let suggestionsKicked = false;

    const kickSuggestions = () => {
      if (suggestionsKicked) return;
      suggestionsKicked = true;
      const answerSnapshot = accumulated;

      Promise.race<string[]>([
        fetchSuggestions({
          session_id,
          topic_id,
          current_question: userText,
          previous_questions: previousUserTexts,
          last_answer: answerSnapshot,
        }),
        new Promise<string[]>((_, reject) =>
          setTimeout(
            () => reject(new Error("suggestions timeout")),
            SUGGEST_TIMEOUT_MS,
          ),
        ),
      ])
        .then((ids) => {
          if (ids.length === 0) throw new Error("empty ids");
          useChatStore.getState().setChipIds(ids);
        })
        .catch((err) => {
          console.warn("[suggestions] falling back:", err?.message ?? err);
          useChatStore
            .getState()
            .setChipIds(fallbackChipIds(previousUserTexts, userText));
        })
        .finally(() => {
          useChatStore.getState().setSuggestionsLoading(false);
        });
    };

    // Consume the AG-UI event stream and render tokens. The selector is
    // kicked mid-stream once we have ~400 chars of answer to send it.
    for await (const evt of parseAgUiStream(res.body)) {
      switch (evt.type) {
        case "TEXT_MESSAGE_CONTENT": {
          const delta = (evt as { delta: string }).delta;
          if (typeof delta === "string" && delta.length) {
            accumulated += delta;
            yield { content: [{ type: "text", text: accumulated }] };
            if (accumulated.length >= EARLY_FIRE_CHARS) kickSuggestions();
          }
          break;
        }
        case "RUN_ERROR": {
          const message = (evt as { message: string }).message ?? "agent error";
          accumulated += `\n\n[error: ${message}]`;
          yield { content: [{ type: "text", text: accumulated }] };
          break;
        }
        case "RUN_FINISHED":
          break;
      }
    }

    // Short answers may never have crossed the threshold — kick now so the
    // skeleton always resolves.
    kickSuggestions();
  },
};
