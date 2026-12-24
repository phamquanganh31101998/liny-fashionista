import { type ChangeEvent, useState } from "react";
import { imageUrl, type Item, logout, uploadItem } from "./api.ts";
import { ItemDialog } from "./ItemDialog.tsx";
import { CATEGORIES, CATEGORY_LIST, type Category } from "./labels.ts";
import { isBusy, useItems } from "./useItems.ts";

function itemLabel(item: Item): string {
  if (isBusy(item)) return "Đang xử lý…";
  if (item.status === "failed" || !item.category) return "Chưa xử lý được";
  return CATEGORIES[item.category];
}

export function Wardrobe() {
  const { items, error, reload } = useItems();
  const [filter, setFilter] = useState<Category | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [upload, setUpload] = useState<{ current: number; total: number } | null>(null);
  const [problems, setProblems] = useState<string[]>([]);

  async function addPhotos(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    event.target.value = ""; // để chọn lại đúng ảnh vừa lỗi vẫn được
    if (files.length === 0) return;
    setProblems([]);
    setFilter(null); // món mới chưa có loại, đang lọc thì sẽ không thấy
    const errors: string[] = [];
    // Gửi lần lượt: ảnh nặng, gửi cùng lúc dễ nghẽn mạng điện thoại.
    for (const [index, file] of files.entries()) {
      setUpload({ current: index + 1, total: files.length });
      try {
        await uploadItem(file);
        void reload();
      } catch (cause) {
        const which = files.length > 1 ? `Ảnh ${index + 1}: ` : "";
        errors.push(which + (cause as Error).message);
      }
    }
    setUpload(null);
    setProblems(errors);
  }

  async function signOut() {
    try {
      await logout();
    } catch (cause) {
      setProblems([(cause as Error).message]);
    }
  }

  const categories = CATEGORY_LIST.filter((category) => items?.some((item) => item.category === category));
  const activeFilter = filter && categories.includes(filter) ? filter : null;
  const shown = items?.filter((item) => !activeFilter || item.category === activeFilter) ?? [];
  const openItem = items?.find((item) => item.id === openId);

  return (
    <>
      <main>
        <header>
          <h1>Tủ đồ</h1>
          {items && items.length > 0 && <p>{items.length} món</p>}
          <button type="button" onClick={() => void signOut()}>Đăng xuất</button>
        </header>

        {error && (
          <div className="notice" role="alert">
            <p>{error}</p>
            <button type="button" onClick={() => void reload()}>Thử lại</button>
          </div>
        )}
        {problems.length > 0 && (
          <div className="notice" role="alert">
            <div>{problems.map((message) => <p key={message}>{message}</p>)}</div>
            <button type="button" onClick={() => setProblems([])}>Đóng</button>
          </div>
        )}

        {!items && !error && <p className="empty">Đang mở tủ đồ…</p>}
        {items?.length === 0 && (
          <div className="empty">
            <h2>Tủ còn trống</h2>
            <p>Trải món đồ lên nền trơn, khác màu với đồ, rồi chụp từ trên xuống.</p>
          </div>
        )}

        {categories.length > 1 && (
          <div role="group" className="filters" aria-label="Lọc theo loại">
            <button type="button" aria-pressed={!activeFilter} onClick={() => setFilter(null)}>Tất cả</button>
            {categories.map((category) => (
              <button
                key={category}
                type="button"
                aria-pressed={activeFilter === category}
                onClick={() => setFilter(category)}
              >
                {CATEGORIES[category]}
              </button>
            ))}
          </div>
        )}

        <ul className="grid">
          {shown.map((item) => (
            <li key={item.id}>
              <button type="button" className="card" onClick={() => setOpenId(item.id)}>
                <img
                  src={imageUrl(item)}
                  alt=""
                  loading="lazy"
                  decoding="async"
                  className={item.has_cutout ? "cutout" : "original"}
                  data-busy={isBusy(item)}
                />
                <span data-failed={item.status === "failed"}>{itemLabel(item)}</span>
              </button>
            </li>
          ))}
        </ul>
      </main>

      <footer>
        {/* iPhone tự hiện menu: chụp ảnh, hoặc chọn nhiều ảnh trong thư viện. */}
        <label className="primary" data-disabled={upload !== null}>
          <input type="file" accept="image/*" multiple disabled={upload !== null} onChange={(e) => void addPhotos(e)} />
          <span role="status">
            {upload ? `Đang gửi ảnh ${upload.current}/${upload.total}…` : "Thêm đồ"}
          </span>
        </label>
      </footer>

      {openItem && (
        <ItemDialog key={openItem.id} item={openItem} onChanged={reload} onClose={() => setOpenId(null)} />
      )}
    </>
  );
}
