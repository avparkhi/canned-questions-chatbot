import { create } from "zustand";
import type { BankQuestion, TopicMeta } from "./api";

const TOPIC_KEY = "smart_frontend.topic";

/** Read topic from URL `?topic=` (preferred — shareable) or localStorage. */
function readInitialTopic(): string | null {
  if (typeof window === "undefined") return null;
  const fromUrl = new URLSearchParams(window.location.search).get("topic");
  if (fromUrl) return fromUrl;
  return window.localStorage.getItem(TOPIC_KEY);
}

/** Write topic to both URL (history.replaceState to avoid navigation) and
 * localStorage so deep-links work and the choice survives reloads. */
function persistTopic(topic: string | null): void {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (topic) {
    url.searchParams.set("topic", topic);
    window.localStorage.setItem(TOPIC_KEY, topic);
  } else {
    url.searchParams.delete("topic");
    window.localStorage.removeItem(TOPIC_KEY);
  }
  window.history.replaceState({}, "", url.toString());
}

interface State {
  topics: TopicMeta[];
  setTopics: (t: TopicMeta[]) => void;

  currentTopic: string | null;
  /** Switch topic (or clear it with null). Persists to URL + localStorage
   * and resets chips so we don't show stale chips from the previous topic. */
  selectTopic: (id: string | null) => void;

  bank: Record<string, BankQuestion>;
  setBank: (items: BankQuestion[]) => void;

  chipIds: string[];
  setChipIds: (ids: string[]) => void;
  clearChips: () => void;

  suggestionsLoading: boolean;
  setSuggestionsLoading: (v: boolean) => void;
}

export const useChatStore = create<State>((set) => ({
  topics: [],
  setTopics: (t) => set({ topics: t }),

  currentTopic: readInitialTopic(),
  selectTopic: (id) => {
    persistTopic(id);
    set({ currentTopic: id, chipIds: [], bank: {} });
  },

  bank: {},
  setBank: (items) => {
    const idx: Record<string, BankQuestion> = {};
    for (const q of items) idx[q.id] = q;
    set({ bank: idx });
  },

  chipIds: [],
  setChipIds: (ids) => set({ chipIds: ids }),
  clearChips: () => set({ chipIds: [] }),

  suggestionsLoading: false,
  setSuggestionsLoading: (v) => set({ suggestionsLoading: v }),
}));
