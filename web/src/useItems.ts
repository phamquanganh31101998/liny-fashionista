import { useCallback, useEffect, useRef, useState } from "react";
import { type Item, listItems } from "./api.ts";

const POLL_MS = 2000;

export function isBusy(item: Item): boolean {
  return item.status === "pending" || item.status === "processing";
}

/** Danh sách món đồ. Tự tải lại khi có món đang xử lý và khi mở lại app. */
export function useItems() {
  const [items, setItems] = useState<Item[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const started = useRef(0);
  const applied = useRef(0);

  const reload = useCallback(async () => {
    const id = ++started.current;
    let next: Item[] | null = null;
    let message: string | null = null;
    try {
      next = await listItems();
    } catch (cause) {
      message = (cause as Error).message;
    }
    // Câu trả lời cũ về muộn thì bỏ, để không hiện lại món vừa xoá.
    if (id < applied.current) return;
    applied.current = id;
    if (next) setItems(next);
    setError(message);
  }, []);

  useEffect(() => {
    const onVisible = () => {
      if (!document.hidden) void reload();
    };
    void reload();
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [reload]);

  const polling = items?.some(isBusy) ?? false;
  useEffect(() => {
    if (!polling) return;
    const timer = setInterval(() => {
      if (!document.hidden) void reload();
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [polling, reload]);

  return { items, error, reload };
}
