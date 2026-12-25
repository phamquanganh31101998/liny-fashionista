import { useCallback, useEffect, useState } from "react";
import { askSuggestion, latestSuggestion, type Suggestion } from "./api.ts";

const POLL_MS = 2000;

/** Lần gợi ý mới nhất của hôm nay. `undefined` khi chưa tải xong, `null` khi hôm nay chưa hỏi. */
export function useSuggestion() {
  const [suggestion, setSuggestion] = useState<Suggestion | null>();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setSuggestion(await latestSuggestion());
      setError(null);
    } catch (cause) {
      setError((cause as Error).message);
    }
  }, []);

  const pending = suggestion?.status === "pending";
  const drawing = suggestion?.outfits.some((outfit) => outfit.illustration?.status === "pending") ?? false;
  // Đang gửi thì không tải lại, để câu trả lời cũ không đè lên lần hỏi mới.
  useEffect(() => {
    if (asking) return;
    const onVisible = () => {
      if (!document.hidden) void reload();
    };
    document.addEventListener("visibilitychange", onVisible);
    const timer = pending || drawing ? setInterval(onVisible, POLL_MS) : undefined;
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      clearInterval(timer);
    };
  }, [asking, pending, drawing, reload]);

  useEffect(() => void reload(), [reload]);

  async function ask(wish: string) {
    setAsking(true);
    setError(null);
    try {
      setSuggestion(await askSuggestion(wish));
    } catch (cause) {
      setError((cause as Error).message);
    }
    setAsking(false);
  }

  return { suggestion, busy: asking || pending, error, reload, ask };
}
