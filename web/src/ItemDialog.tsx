import { type FormEvent, useEffect, useRef, useState } from "react";
import { deleteItem, imageUrl, type Item, updateItem } from "./api.ts";
import { CATEGORIES, CATEGORY_LIST, type Category, FORMALITY, WARMTH } from "./labels.ts";
import { isBusy } from "./useItems.ts";

type Props = { item: Item; onChanged: () => Promise<void>; onClose: () => void };

function LevelSelect({ name, label, levels, value }: { name: string; label: string; levels: string[]; value: number | null }) {
  return (
    <label>
      {label}
      <select name={name} defaultValue={value ?? 3}>
        {levels.map((text, index) => <option key={text} value={index + 1}>{text}</option>)}
      </select>
    </label>
  );
}

export function ItemDialog({ item, onChanged, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);

  async function run(action: () => Promise<void>) {
    setSaving(true);
    setError(null);
    try {
      await action();
      await onChanged();
      dialog.current?.close();
    } catch (cause) {
      setError((cause as Error).message);
      setSaving(false);
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim();
    const colors = text("colors").split(",").map((color) => color.trim()).filter(Boolean);
    if (colors.length > 5) {
      setError("Chỉ ghi tối đa 5 màu");
      return;
    }
    void run(() =>
      updateItem(item.id, {
        category: text("category") as Category,
        colors,
        pattern: text("pattern") || null,
        warmth: Number(text("warmth")),
        formality: Number(text("formality")),
        rain_ok: form.has("rain_ok"),
      }),
    );
  }

  function remove() {
    if (window.confirm("Xoá món đồ này? Ảnh cũng bị xoá, không lấy lại được.")) {
      void run(() => deleteItem(item.id));
    }
  }

  return (
    <dialog
      ref={dialog}
      aria-label="Chi tiết món đồ"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === dialog.current) dialog.current.close(); // chạm ra ngoài
      }}
    >
      <div className="sheet">
        <button type="button" className="close" onClick={() => dialog.current?.close()}>Đóng</button>
        <img src={imageUrl(item)} alt="Ảnh món đồ" />

        {isBusy(item) && <p>Đang tách nền và phân loại, thường mất vài giây.</p>}
        {item.status === "failed" && (
          <div>
            <p className="error">{item.error ?? "Chưa xử lý được ảnh này"}</p>
            <p>Bạn xoá món này rồi chụp lại nhé.</p>
          </div>
        )}

        {item.status === "ready" && (
          <form id="item-form" onSubmit={save}>
            <label>
              Loại
              <select name="category" defaultValue={item.category ?? undefined}>
                {CATEGORY_LIST.map((category) => (
                  <option key={category} value={category}>{CATEGORIES[category]}</option>
                ))}
              </select>
            </label>
            <label>
              Màu, cách nhau bằng dấu phẩy
              <input name="colors" defaultValue={item.colors.join(", ")} autoComplete="off" />
            </label>
            <label>
              Hoạ tiết
              <input name="pattern" defaultValue={item.pattern ?? ""} maxLength={50} placeholder="Trơn" autoComplete="off" />
            </label>
            <div className="pair">
              <LevelSelect name="warmth" label="Độ ấm" levels={WARMTH} value={item.warmth} />
              <LevelSelect name="formality" label="Độ trang trọng" levels={FORMALITY} value={item.formality} />
            </div>
            <label className="check">
              <input type="checkbox" name="rain_ok" defaultChecked={item.rain_ok ?? false} />
              Mặc được khi trời mưa
            </label>
          </form>
        )}

        {error && <p className="error" role="alert">{error}</p>}
        <div className="actions">
          <button type="button" className="danger" disabled={saving} onClick={remove}>Xoá</button>
          {item.status === "ready" && (
            <button type="submit" form="item-form" className="primary" disabled={saving}>Lưu</button>
          )}
        </div>
      </div>
    </dialog>
  );
}
