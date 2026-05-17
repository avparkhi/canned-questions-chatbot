import { useLocalRuntime } from "@assistant-ui/react";
import { answerAdapter } from "./adapters/answerAdapter";

export function useChatRuntime() {
  return useLocalRuntime(answerAdapter);
}
