import {
  ThreadPrimitive,
  MessagePrimitive,
  ComposerPrimitive,
  MessagePartPrimitive,
} from "@assistant-ui/react";
import { useChatStore } from "../store";

// Empty-state heading derived from the current topic — works for any topic
// without hard-coding "Strands" anywhere.
function EmptyState() {
  const { topics, currentTopic } = useChatStore();
  const t = topics.find((x) => x.id === currentTopic);
  return (
    <div className="text-center text-neutral-500 mt-8">
      <h2 className="text-xl font-semibold text-neutral-700">
        Ask anything about {t?.name ?? "this topic"}
      </h2>
      <p className="text-sm mt-1">Pick a question below to get started.</p>
    </div>
  );
}

export function Thread() {
  return (
    <ThreadPrimitive.Root className="flex-1 min-h-0 flex flex-col">
      <ThreadPrimitive.Viewport className="flex-1 min-h-0 overflow-y-auto px-4 py-6">
        <ThreadPrimitive.Empty>
          <EmptyState />
        </ThreadPrimitive.Empty>

        <ThreadPrimitive.Messages
          components={{
            UserMessage,
            AssistantMessage,
          }}
        />
      </ThreadPrimitive.Viewport>

      <Composer />
    </ThreadPrimitive.Root>
  );
}

// Renderer for a single text part inside a message. Explicit so we know
// exactly what's drawn for both user and assistant turns.
const TextPart = () => (
  <span className="whitespace-pre-wrap">
    <MessagePartPrimitive.Text />
    <MessagePartPrimitive.InProgress>
      <span className="opacity-50 ml-1">▌</span>
    </MessagePartPrimitive.InProgress>
  </span>
);

function UserMessage() {
  return (
    <MessagePrimitive.Root className="flex justify-end my-3">
      <div className="max-w-[80%] rounded-2xl bg-neutral-900 text-white px-4 py-2">
        <MessagePrimitive.Parts components={{ Text: TextPart }} />
      </div>
    </MessagePrimitive.Root>
  );
}

function AssistantMessage() {
  return (
    <MessagePrimitive.Root className="flex justify-start my-3">
      <div className="max-w-[80%] rounded-2xl bg-white border border-neutral-200 px-4 py-2 text-neutral-900">
        <MessagePrimitive.Parts components={{ Text: TextPart }} />
      </div>
    </MessagePrimitive.Root>
  );
}

function Composer() {
  return (
    <ComposerPrimitive.Root className="border-t border-neutral-200 bg-white p-3 flex gap-2">
      <ComposerPrimitive.Input
        placeholder="Type a question…"
        autoFocus
        className="flex-1 resize-none border border-neutral-300 rounded-md px-3 py-2 text-sm outline-none focus:border-neutral-500"
      />
      <ComposerPrimitive.Send className="px-4 py-2 bg-neutral-900 text-white rounded-md text-sm hover:bg-neutral-800">
        Send
      </ComposerPrimitive.Send>
    </ComposerPrimitive.Root>
  );
}
