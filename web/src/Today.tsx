import { type FormEvent, useCallback, useEffect, useState } from "react";
import { drawOutfit, illustrationUrl, imageUrl, type Item, type Outfit, readToday, setLiked, setWorn, type Today as TodayInfo } from "./api.ts";
import { FeedbackDialog } from "./FeedbackDialog.tsx";
import { useItems } from "./useItems.ts";
import { useSuggestion } from "./useSuggestion.ts";

const IDEAS = ["Đi làm", "Đi ăn cưới", "Muốn mặc màu sắc", "Mặc thật ấm", "Thoải mái là được"];

const dayFormat = new Intl.DateTimeFormat("vi-VN", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });

/** Ngày và thời tiết; tải lại khi mở lại app, vì có thể đã sang ngày khác. */
function useToday() {
  const [today, setToday] = useState<TodayInfo | null>(null);
  const reload = useCallback(() => {
    // Lỗi thì bỏ qua: các phần khác của màn hình đã báo khi mất kết nối.
    if (!document.hidden) readToday().then(setToday, () => undefined);
  }, []);
  useEffect(() => {
    reload();
    document.addEventListener("visibilitychange", reload);
    return () => document.removeEventListener("visibilitychange", reload);
  }, [reload]);
  return { today, reload };
}

function Weather({ weather }: { weather: TodayInfo["weather"] }) {
  if (!weather) return <p className="weather muted">Chưa lấy được thời tiết. Vẫn gợi ý được, nhưng không tính tới nóng lạnh hay mưa.</p>;
  const { condition, low, high, rain_chance: rain } = weather;
  return (
    <section className="weather" aria-label="Thời tiết">
      <strong>{weather.temperature}°</strong>
      <div>
        <p>{condition}, {low} đến {high}°{rain === null ? "" : `, khả năng mưa ${rain}%`}</p>
        <p>{weather.place}, cảm giác như {weather.feels_like}°. Nguồn: <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a></p>
      </div>
    </section>
  );
}

type CardProps = { outfit: Outfit; items: Item[]; onChanged: () => Promise<void> };

function OutfitCard({ outfit, items, onChanged }: CardProps) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { worn, liked, illustration } = outfit;
  const drawing = illustration?.status === "pending";
  const drawn = illustration?.status === "ready";

  async function save(action: Promise<void>) {
    setSaving(true);
    setError(null);
    try {
      await action;
      await onChanged();
    } catch (cause) {
      setError((cause as Error).message);
    }
    setSaving(false);
  }

  return (
    <li>
      {drawn && <img className="illustration" src={illustrationUrl(illustration)} alt={`Minh hoạ bộ ${outfit.title}`} decoding="async" />}
      <div className="pieces" data-count={items.length}>
        {items.map((item) => (
          <figure key={item.id}>
            <img src={imageUrl(item)} alt="" decoding="async" />
            <figcaption>{item.category?.name}</figcaption>
          </figure>
        ))}
      </div>
      <h2>{outfit.title}</h2>
      <p>{outfit.reason}</p>
      <div className="choices">
        <button type="button" aria-pressed={worn} disabled={saving} onClick={() => void save(setWorn(outfit, !worn))}>Đã mặc</button>
        <button type="button" aria-pressed={liked === true} disabled={saving} onClick={() => void save(setLiked(outfit, liked === true ? null : true))}>Thích</button>
        <button type="button" aria-pressed={liked === false} disabled={saving} onClick={() => void save(setLiked(outfit, liked === false ? null : false))}>Không thích</button>
        {(!drawn || illustration.is_mock) && (
          <button type="button" disabled={saving || drawing} onClick={() => void save(drawOutfit(outfit))}>
            <span role="status">{drawing ? "Đang vẽ…" : illustration ? "Vẽ lại" : "Vẽ minh hoạ"}</span>
          </button>
        )}
      </div>
      {(error ?? illustration?.error) && <p className="error" role="alert">{error ?? illustration?.error}</p>}
    </li>
  );
}

export function Today({ onOpenWardrobe }: { onOpenWardrobe: () => void }) {
  const { today, reload: reloadToday } = useToday();
  const { items, error: itemsError, reload: reloadItems } = useItems();
  const { suggestion, busy, error, reload, ask } = useSuggestion();
  const [typed, setTyped] = useState<string | null>(null);
  const [givingFeedback, setGivingFeedback] = useState(false);
  const wish = typed ?? suggestion?.wish ?? "";

  function reloadAll() {
    reloadToday();
    void reloadItems();
    void reload();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(wish);
  }

  // Bộ có món vừa bị xoá khỏi tủ thì không mặc được nữa, ẩn đi.
  const byId = new Map(items?.map((item) => [item.id, item]));
  const outfits = (suggestion?.outfits ?? []).flatMap((outfit) => {
    const found = outfit.item_ids.flatMap((id) => byId.get(id) ?? []);
    return found.length === outfit.item_ids.length ? [{ outfit, found }] : [];
  });
  const failed = suggestion?.status === "failed" ? suggestion.error : null;
  const problem = error ?? itemsError ?? (busy ? null : failed);

  return (
    <main>
      <header className="day">
        <h1>Hôm nay</h1>
        <button type="button" onClick={() => setGivingFeedback(true)}>Góp ý</button>
        {today && <p>{dayFormat.format(new Date(today.day))}{today.holiday && `, ${today.holiday}`}</p>}
      </header>

      {today && <Weather weather={today.weather} />}

      {items?.length === 0 ? (
        <div className="empty">
          <h2>Tủ còn trống</h2>
          <p>Thêm vài món đồ rồi quay lại đây để được gợi ý.</p>
          <button type="button" className="primary" onClick={onOpenWardrobe}>Mở tủ đồ</button>
        </div>
      ) : (
        <form className="wish" onSubmit={submit}>
          <label>
            Hôm nay bạn muốn mặc thế nào?
            <textarea
              rows={2}
              maxLength={300}
              value={wish}
              onChange={(event) => setTyped(event.target.value)}
              placeholder="Vd: đi ăn cưới, trời lạnh, thích màu sáng. Bỏ trống cũng được"
            />
          </label>
          <div role="group" className="filters" aria-label="Ý có sẵn">
            {IDEAS.map((idea) => (
              <button key={idea} type="button" aria-pressed={wish === idea} onClick={() => setTyped(wish === idea ? "" : idea)}>{idea}</button>
            ))}
          </div>
          <button type="submit" className="primary" disabled={busy || !items}>
            <span role="status">{busy ? "Đang chọn đồ…" : outfits.length > 0 ? "Gợi ý bộ khác" : "Gợi ý cho tôi"}</span>
          </button>
        </form>
      )}

      {problem && (
        <div className="notice" role="alert">
          <p>{problem}</p>
          {(error ?? itemsError) && (
            <button type="button" onClick={reloadAll}>Tải lại</button>
          )}
        </div>
      )}

      <ul className="outfits">
        {outfits.map(({ outfit, found }) => (
          <OutfitCard key={outfit.item_ids.join()} outfit={outfit} items={found} onChanged={reload} />
        ))}
      </ul>

      {givingFeedback && <FeedbackDialog onClose={() => setGivingFeedback(false)} />}
    </main>
  );
}
