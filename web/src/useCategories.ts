import { useCallback, useEffect, useState } from "react";
import { type Category, listCategories } from "./api.ts";

/** Các loại quần áo. Tải lại khi mở lại app, vì người kia có thể vừa sửa. */
export function useCategories() {
  const [categories, setCategories] = useState<Category[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setCategories(await listCategories());
      setError(null);
    } catch (cause) {
      setError((cause as Error).message);
    }
  }, []);

  useEffect(() => {
    const onVisible = () => {
      if (!document.hidden) void reload();
    };
    void reload();
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [reload]);

  return { categories, error, reload };
}
