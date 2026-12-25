import { useCallback, useEffect, useState } from "react";
import { illustrationUrl, listWorn, type Worn } from "./api.ts";
import { Pieces } from "./Pieces.tsx";
import { useItems } from "./useItems.ts";

const dayFormat = new Intl.DateTimeFormat("vi-VN", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

export function History() {
  const { items, error: itemsError, reload: reloadItems } = useItems();
  const [history, setHistory] = useState<Worn[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setHistory(await listWorn());
      setError(null);
    } catch (cause) {
      setError((cause as Error).message);
    }
  }, []);
  useEffect(() => void reload(), [reload]);

  const problem = error ?? itemsError;
  const byId = new Map(items?.map((item) => [item.id, item]));
  // Một ngày có thể có vài bộ: hai người dùng chung tủ, hoặc thay đồ đi tối.
  const days = [...new Set(history?.map((worn) => worn.day))];

  return (
    <main>
      <header>
        <h1>Lịch sử</h1>
        {history && history.length > 0 && <p>{days.length} ngày</p>}
      </header>

      {problem && (
        <div className="notice" role="alert">
          <p>{problem}</p>
          <button type="button" onClick={() => { void reload(); void reloadItems(); }}>Thử lại</button>
        </div>
      )}
      {(!history || !items) && !problem && <p className="empty">Đang mở lịch sử…</p>}
      {history?.length === 0 && (
        <div className="empty">
          <h2>Chưa có ngày nào</h2>
          <p>Bấm “Đã mặc” dưới một bộ ở màn hình Hôm nay, bộ đó sẽ hiện ở đây.</p>
        </div>
      )}

      {items && days.map((day) => (
        <section key={day} className="worn-day">
          <h2>{dayFormat.format(new Date(day))}</h2>
          <ul className="outfits">
            {history?.filter((worn) => worn.day === day).map((worn) => {
              const found = worn.item_ids.flatMap((id) => byId.get(id) ?? []);
              const gone = worn.item_ids.length - found.length;
              return (
                <li key={worn.item_ids.join()}>
                  {worn.illustration?.status === "ready" && (
                    <img className="illustration" src={illustrationUrl(worn.illustration)} alt="Minh hoạ bộ đã mặc" loading="lazy" decoding="async" />
                  )}
                  {found.length > 0 && <Pieces items={found} />}
                  {gone > 0 && <p className="muted">{gone} món đã bị xoá khỏi tủ</p>}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </main>
  );
}
