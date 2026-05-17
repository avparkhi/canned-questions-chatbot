import { useAssistantRuntime } from "@assistant-ui/react";
import { useChatStore } from "../store";

// Width hints for the skeleton chips. Matches roughly the variety of question
// lengths in the bank so the layout doesn't jump when real text replaces them.
const SKELETON_WIDTHS = ["w-56", "w-72", "w-64", "w-80"];

export function ChipBar() {
  const runtime = useAssistantRuntime();
  const { chipIds, bank, suggestionsLoading } = useChatStore();

  const chips = chipIds.map((id) => bank[id]).filter(Boolean);

  const handleClick = (text: string) => {
    runtime.thread.append({
      role: "user",
      content: [{ type: "text", text }],
    });
  };

  // Three states:
  //   1. Loading + no chips yet → render shimmer skeletons.
  //   2. Have chips → render them.
  //   3. Idle, no chips → render nothing.
  const showSkeleton = suggestionsLoading && chips.length === 0;
  if (!showSkeleton && chips.length === 0) return null;

  return (
    <div className="px-4 py-3 border-t border-neutral-200 bg-white">
      <div className="flex flex-wrap gap-2">
        {showSkeleton
          ? SKELETON_WIDTHS.map((w, i) => (
              <div
                key={`skel-${i}`}
                className={`h-9 ${w} rounded-full bg-neutral-200/70 animate-pulse`}
                aria-hidden="true"
              />
            ))
          : chips.map((q) => (
              <button
                key={q.id}
                type="button"
                onClick={() => handleClick(q.text)}
                className="text-left px-3 py-2 rounded-full border border-neutral-300 bg-neutral-50 hover:bg-neutral-100 hover:border-neutral-400 text-sm text-neutral-800 transition"
              >
                {q.text}
              </button>
            ))}
      </div>
    </div>
  );
}
