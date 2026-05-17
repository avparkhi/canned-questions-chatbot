import { useChatStore } from "../store";

/** Landing screen shown when no topic is selected. Cards for each topic
 *  from the backend's /topics registry. Clicking a card writes the topic
 *  to URL + localStorage and unmounts this component. */
export function TopicPicker() {
  const { topics, selectTopic } = useChatStore();

  return (
    <div className="min-h-full flex flex-col items-center justify-center p-6 bg-neutral-50">
      <div className="w-full max-w-3xl">
        <header className="text-center mb-8">
          <h1 className="text-3xl font-semibold text-neutral-900">
            Pick a topic to chat about
          </h1>
          <p className="text-sm text-neutral-500 mt-2">
            Each topic has its own curated question bank and its own
            conversation history — switch any time.
          </p>
        </header>

        {topics.length === 0 ? (
          <div className="text-center text-neutral-500">Loading topics…</div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            {topics.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => selectTopic(t.id)}
                className="
                  group text-left p-5 bg-white border border-neutral-200
                  rounded-xl shadow-sm hover:shadow-md hover:border-neutral-400
                  transition focus:outline-none focus:ring-2 focus:ring-neutral-400
                "
              >
                <div className="text-3xl mb-3">{t.icon}</div>
                <div className="font-semibold text-neutral-900 mb-1">
                  {t.name}
                </div>
                <div className="text-sm text-neutral-600 leading-snug">
                  {t.description}
                </div>
                <div className="mt-4 text-xs text-neutral-400 group-hover:text-neutral-700 transition">
                  Start chatting →
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
