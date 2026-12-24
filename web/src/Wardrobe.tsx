import { type ChangeEvent, useState } from "react";
import { imageUrl, type Item, logout, uploadItem } from "./api.ts";
import { ItemDialog } from "./ItemDialog.tsx";
import { NO_CATEGORY } from "./labels.ts";
import { UploadSheet } from "./UploadSheet.tsx";
import { useCategories } from "./useCategories.ts";
import { isBusy, useItems } from "./useItems.ts";

function itemLabel(item: Item): string {
  if (isBusy(item)) return "Đang xử lý…";
  if (item.status === "failed") return "Chưa xử lý được";
  return item.category?.name ?? NO_CATEGORY;
}

export function Wardrobe() {
  const { items, error, reload } = useItems();
  const { categories: allCategories, error: categoriesError, reload: reloadCategories } = useCategories();
  // id của loại, hoặc NO_CATEGORY.
  const [filter, setFilter] = useState<string | null>(null);
  const [chosen, setChosen] = useState<File[]>([]); // ảnh vừa chụp, chờ chọn cách phân loại
  const [openId, setOpenId] = useState<string | null>(null);
  const [upload, setUpload] = useState<{ current: number; total: number } | null>(null);
  const [problems, setProblems] = useState<string[]>([]);

  function choosePhotos(event: ChangeEvent<HTMLInputElement>) {
    setChosen(Array.from(event.target.files ?? []));
    event.target.value = ""; // để chọn lại đúng ảnh vừa lỗi vẫn được
    void reloadCategories();
  }

  async function addPhotos(files: File[], categoryId: string | null) {
    setProblems([]);
    setFilter(null); // đang lọc thì có thể không thấy món mới
    const errors: string[] = [];
    // Gửi lần lượt: ảnh nặng, gửi cùng lúc dễ nghẽn mạng điện thoại.
    for (const [index, file] of files.entries()) {
      setUpload({ current: index + 1, total: files.length });
      try {
        await uploadItem(file, categoryId);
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

  function reloadAll() {
    void reload();
    void reloadCategories();
  }

  // Chỉ hiện loại đang có món. Món chưa xử lý xong mà chưa có loại thì chưa tính là "chưa phân loại".
  const filterOf = (item: Item) => item.category?.id ?? (item.status === "ready" ? NO_CATEGORY : null);
  const filters = [...(allCategories ?? []), { id: NO_CATEGORY, name: NO_CATEGORY }]
    .filter(({ id }) => items?.some((item) => filterOf(item) === id));
  const activeFilter = filters.some(({ id }) => id === filter) ? filter : null;
  const shown = items?.filter((item) => !activeFilter || filterOf(item) === activeFilter) ?? [];
  const problem = error ?? categoriesError;
  const openItem = items?.find((item) => item.id === openId);

  return (
    <>
      <main>
        <header>
          <h1>Tủ đồ</h1>
          {items && items.length > 0 && <p>{items.length} món</p>}
          <button type="button" onClick={() => void signOut()}>Đăng xuất</button>
        </header>

        {problem && (
          <div className="notice" role="alert">
            <p>{problem}</p>
            <button type="button" onClick={reloadAll}>Thử lại</button>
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

        {filters.length > 1 && (
          <div role="group" className="filters" aria-label="Lọc theo loại">
            <button type="button" aria-pressed={!activeFilter} onClick={() => setFilter(null)}>Tất cả</button>
            {filters.map(({ id, name }) => (
              <button key={id} type="button" aria-pressed={activeFilter === id} onClick={() => setFilter(id)}>{name}</button>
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
          <input type="file" accept="image/*" multiple disabled={upload !== null} onChange={choosePhotos} />
          <span role="status">
            {upload ? `Đang gửi ảnh ${upload.current}/${upload.total}…` : "Thêm đồ"}
          </span>
        </label>
      </footer>

      {chosen.length > 0 && (
        <UploadSheet
          files={chosen}
          categories={allCategories ?? []}
          onChoose={(categoryId) => void addPhotos(chosen, categoryId)}
          onClose={() => setChosen([])}
        />
      )}

      {openItem && allCategories && (
        <ItemDialog key={openItem.id} item={openItem} categories={allCategories} onChanged={reload} onClose={() => setOpenId(null)} />
      )}
    </>
  );
}
