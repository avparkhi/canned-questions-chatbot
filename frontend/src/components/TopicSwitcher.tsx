import { useState, useRef, useEffect } from "react";
import { useChatStore } from "../store";

/** Header pill showing the current topic. Click toggles a dropdown of
 *  the OTHER topics; picking one calls selectTopic which rewrites URL +
 *  localStorage and resets the chip area for the new topic's bank. */
export function TopicSwitcher() {
  const { topics, currentTopic, selectTopic } = useChatStore();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement | null>(null);

  // Close on outside click
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const current = topics.find((t) => t.id === currentTopic);
  if (!current) return null;
  const others = topics.filter((t) => t.id !== currentTopic);

  return (
    <div ref={ref} className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="
          inline-flex items-center gap-2 px-3 py-1.5 rounded-full
          border border-neutral-300 bg-neutral-50 hover:bg-neutral-100
          text-sm text-neutral-800 transition
        "
      >
        <span className="text-base leading-none">{current.icon}</span>
        <span className="font-medium">{current.name}</span>
        <span className="text-neutral-400 text-xs">▾</span>
      </button>

      {open && (
        <div
          className="
            absolute z-10 mt-1 left-0 min-w-[16rem]
            bg-white border border-neutral-200 rounded-lg shadow-lg
            py-1
          "
        >
          {others.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                selectTopic(t.id);
                setOpen(false);
              }}
              className="
                w-full text-left px-3 py-2 hover:bg-neutral-50
                flex items-start gap-2
              "
            >
              <span className="text-lg leading-none mt-0.5">{t.icon}</span>
              <span>
                <div className="text-sm font-medium text-neutral-900">{t.name}</div>
                <div className="text-xs text-neutral-500 leading-snug">
                  {t.description}
                </div>
              </span>
            </button>
          ))}
          <div className="border-t border-neutral-200 my-1" />
          <button
            type="button"
            onClick={() => {
              selectTopic(null);
              setOpen(false);
            }}
            className="w-full text-left px-3 py-2 hover:bg-neutral-50 text-xs text-neutral-500"
          >
            ← back to topic picker
          </button>
        </div>
      )}
    </div>
  );
}
