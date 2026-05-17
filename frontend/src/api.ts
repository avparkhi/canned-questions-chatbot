import { v4 as uuidv4 } from "uuid";

const SESSION_KEY = "smart_frontend.session_id";

export function getSessionId(): string {
  let id = localStorage.getItem(SESSION_KEY);
  if (!id) {
    id = uuidv4();
    localStorage.setItem(SESSION_KEY, id);
  }
  return id;
}

export interface TopicMeta {
  id: string;
  name: string;
  description: string;
  icon: string;
}

export async function fetchTopics(): Promise<TopicMeta[]> {
  const res = await fetch("/topics");
  if (!res.ok) throw new Error(`/topics failed: ${res.status}`);
  const data = (await res.json()) as { topics: TopicMeta[] };
  return data.topics;
}

export interface BankQuestion {
  id: string;
  text: string;
  tags: string[];
}

export async function fetchBank(topic: string): Promise<BankQuestion[]> {
  const res = await fetch(`/bank?topic=${encodeURIComponent(topic)}`);
  if (!res.ok) throw new Error(`/bank failed: ${res.status}`);
  const data = (await res.json()) as { questions: BankQuestion[] };
  return data.questions;
}

export interface SuggestRequest {
  session_id: string;
  topic_id: string;
  current_question: string;
  previous_questions: string[];
  /** Optional. The assistant's most recent answer. When present the selector
   * can avoid suggesting chips whose topic was already covered in depth. */
  last_answer?: string;
}

export async function fetchSuggestions(req: SuggestRequest): Promise<string[]> {
  const res = await fetch("/suggestions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!res.ok) throw new Error(`/suggestions failed: ${res.status}`);
  const data = (await res.json()) as { question_ids: string[] };
  return data.question_ids;
}

// ────────────────────────────────────────────────────────────────────
// AG-UI protocol — https://docs.ag-ui.com
//
// Wire format: one event per SSE record. Only `data:` lines are used;
// the event discriminator lives inside the JSON `type` field.
//
//   data: {"type":"RUN_STARTED","threadId":"...","runId":"..."}\n\n
//   data: {"type":"TEXT_MESSAGE_START","messageId":"...","role":"assistant"}\n\n
//   data: {"type":"TEXT_MESSAGE_CONTENT","messageId":"...","delta":"Hi"}\n\n
//   data: {"type":"TEXT_MESSAGE_END","messageId":"..."}\n\n
//   data: {"type":"RUN_FINISHED","threadId":"...","runId":"..."}\n\n
//
// We only implement the events we consume here. Add more as needed.
// ────────────────────────────────────────────────────────────────────

export type AgUiEvent =
  | { type: "RUN_STARTED"; threadId: string; runId: string }
  | { type: "RUN_FINISHED"; threadId: string; runId: string }
  | { type: "RUN_ERROR"; message: string; code?: string }
  | { type: "TEXT_MESSAGE_START"; messageId: string; role: string }
  | { type: "TEXT_MESSAGE_CONTENT"; messageId: string; delta: string }
  | { type: "TEXT_MESSAGE_END"; messageId: string }
  | { type: string; [k: string]: unknown };

/**
 * Stream parser for AG-UI's SSE wire format. Yields each `data:` JSON payload
 * decoded as an `AgUiEvent`. Unknown event types pass through unchanged so the
 * caller can ignore them.
 */
export async function* parseAgUiStream(
  stream: ReadableStream<Uint8Array>,
): AsyncGenerator<AgUiEvent> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  // SSE spec uses CRLF; some servers emit LF. Normalize.
  const normalize = (s: string) => s.replace(/\r\n/g, "\n");

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += normalize(decoder.decode(value, { stream: true }));
    let sep: number;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const raw = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      const dataLines: string[] = [];
      for (const line of raw.split("\n")) {
        if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
      }
      if (!dataLines.length) continue;
      const payload = dataLines.join("\n");
      try {
        yield JSON.parse(payload) as AgUiEvent;
      } catch {
        // skip malformed events
      }
    }
  }
}
