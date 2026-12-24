import { type FormEvent, useRef, useState } from "react";
import { type Category, deleteCategory, imageUrl, type Item, saveCategory } from "./api.ts";
import { type Kind, KIND_LIST, KINDS, NO_CATEGORY } from "./labels.ts";
import { Sheet } from "./Sheet.tsx";

type Props = {
  /** null: thêm loại mới. */
  category: Category | null;
  items: Item[];
  onChanged: () => Promise<void>;
  onClose: () => void;
};

export function CategoryDialog({ category, items, onChanged, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Món đang ở loại này lên đầu, rồi tới món chưa phân loại. Giữ nguyên thứ tự lúc mở, chọn không làm nhảy chỗ.
  const [choices] = useState(() => {
    const rank = (item: Item) => (item.category === null ? 1 : item.category.id === category?.id ? 0 : 2);
    return items.filter((item) => item.status === "ready").sort((a, b) => rank(a) - rank(b));
  });
  const [before] = useState(() => new Set(choices.filter((item) => category && item.category?.id === category.id).map((item) => item.id)));
  const [selected, setSelected] = useState<ReadonlySet<string>>(before);

  function toggle(id: string) {
    const next = new Set(selected);
    if (!next.delete(id)) next.add(id);
    setSelected(next);
  }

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
    void run(() =>
      saveCategory(category?.id ?? null, {
        name: String(form.get("name")).trim(),
        kind: String(form.get("kind")) as Kind,
        add_item_ids: [...selected].filter((id) => !before.has(id)),
        remove_item_ids: [...before].filter((id) => !selected.has(id)),
      }),
    );
  }

  function remove(target: Category) {
    const kept = target.item_count > 0 ? ` ${target.item_count} món trong đó vẫn còn trong tủ, chỉ thành chưa phân loại.` : "";
    if (window.confirm(`Xoá loại "${target.name}"?${kept}`)) void run(() => deleteCategory(target.id));
  }

  return (
    <Sheet ref={dialog} label={category ? `Sửa loại ${category.name}` : "Thêm loại"} onClose={onClose}>
      <h2>{category ? "Sửa loại" : "Thêm loại"}</h2>
      <button type="button" className="close" onClick={() => dialog.current?.close()}>Đóng</button>
      <form id="category-form" onSubmit={save}>
        <label>
          Tên
          <input name="name" required maxLength={40} defaultValue={category?.name} placeholder="Áo hai dây" autoComplete="off" />
        </label>
        <label>
          Dùng như
          <select name="kind" defaultValue={category?.kind ?? "top"}>
            {KIND_LIST.map((kind) => <option key={kind} value={kind}>{KINDS[kind]}</option>)}
          </select>
          <small>Để app biết ghép loại này vào chỗ nào trong bộ đồ.</small>
        </label>
      </form>

      {choices.length > 0 && (
        <section>
          <p>Chạm để thêm hoặc bỏ món đồ, đang có {selected.size} món</p>
          <ul className="picker">
            {choices.map((item) => (
              <li key={item.id}>
                <button type="button" aria-pressed={selected.has(item.id)} onClick={() => toggle(item.id)}>
                  <img src={imageUrl(item)} alt="" loading="lazy" decoding="async" />
                  <span>{item.category?.name ?? NO_CATEGORY}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions">
        {category && <button type="button" className="danger" disabled={saving} onClick={() => remove(category)}>Xoá</button>}
        <button type="submit" form="category-form" className="primary" disabled={saving}>Lưu</button>
      </div>
    </Sheet>
  );
}
