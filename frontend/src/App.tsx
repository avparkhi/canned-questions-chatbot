import { useEffect } from "react";
import { AssistantRuntimeProvider } from "@assistant-ui/react";
import { useChatRuntime } from "./runtime";
import { useChatStore } from "./store";
import { fetchBank, fetchSuggestions, fetchTopics, getSessionId } from "./api";
import { Thread } from "./components/Thread";
import { ChipBar } from "./components/ChipBar";
import { TopicPicker } from "./components/TopicPicker";
import { TopicSwitcher } from "./components/TopicSwitcher";

function ChatPage() {
  const runtime = useChatRuntime();

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <div className="h-full flex flex-col max-w-3xl mx-auto bg-white shadow-sm">
        <header className="px-4 py-3 border-b border-neutral-200 flex items-center justify-between gap-3">
          <TopicSwitcher />
          <p className="text-xs text-neutral-500 hidden sm:block">
            Curated bank · LLM picks · LLM never invents
          </p>
        </header>
        <Thread />
        <ChipBar />
      </div>
    </AssistantRuntimeProvider>
  );
}

export default function App() {
  const {
    topics,
    setTopics,
    currentTopic,
    setBank,
    setChipIds,
    setSuggestionsLoading,
  } = useChatStore();

  // 1) Load topic registry once on mount. Drives both the picker and the
  //    header switcher.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const t = await fetchTopics();
        if (!cancelled) setTopics(t);
      } catch (e) {
        console.error("Failed to load topics", e);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [setTopics]);

  // 2) Whenever the current topic changes (initial pick OR switch), load
  //    THAT topic's bank and intro chips. Bank + chip state were cleared
  //    inside selectTopic so this re-fills them.
  useEffect(() => {
    if (!currentTopic) return;
    let cancelled = false;

    (async () => {
      try {
        const bank = await fetchBank(currentTopic);
        if (cancelled) return;
        setBank(bank);
      } catch (e) {
        console.error(`Failed to load bank for ${currentTopic}`, e);
        return;
      }

      setSuggestionsLoading(true);
      try {
        const ids = await fetchSuggestions({
          session_id: getSessionId(),
          topic_id: currentTopic,
          current_question: "",
          previous_questions: [],
        });
        if (!cancelled) setChipIds(ids);
      } catch (e) {
        console.error("Failed to load intro suggestions", e);
      } finally {
        if (!cancelled) setSuggestionsLoading(false);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [currentTopic, setBank, setChipIds, setSuggestionsLoading]);

  // 3) Render: picker if no topic yet, chat if topic is set.
  //    Wait for topics to load before deciding — otherwise we briefly
  //    flash the picker even when ?topic=… is in the URL.
  if (topics.length === 0) {
    return <div className="h-full flex items-center justify-center text-neutral-500">Loading…</div>;
  }
  if (!currentTopic) {
    return <TopicPicker />;
  }
  // Force ChatPage to fully remount when topic changes so the runtime
  // (and its in-memory message history) resets cleanly for the new topic.
  return <ChatPage key={currentTopic} />;
}
