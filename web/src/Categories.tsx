import { useState } from "react";
import type { Category } from "./api.ts";
import { CategoryDialog } from "./CategoryDialog.tsx";
import { KIND_LIST, KINDS } from "./labels.ts";
import { useCategories } from "./useCategories.ts";
import { useItems } from "./useItems.ts";

/** Màn hình quản lý các loại quần áo. */
export function Categories() {
  const { categories, error, reload } = useCategories();
  const { items, error: itemsError, reload: reloadItems } = useItems();
  const [open, setOpen] = useState<Category | "new" | null>(null);

  async function reloadAll() {
    await Promise.all([reload(), reloadItems()]);
  }

  const problem = error ?? itemsError;
  const groups = KIND_LIST.map((kind) => ({ kind, members: categories?.filter((c) => c.kind === kind) ?? [] }));

  return (
    <>
      <main>
        <header>
          <h1>Phân loại</h1>
          {categories && <p>{categories.length} loại</p>}
        </header>

        {problem && (
          <div className="notice" role="alert">
            <p>{problem}</p>
            <button type="button" onClick={() => void reloadAll()}>Thử lại</button>
          </div>
        )}

        {categories?.length === 0 && (
          <div className="empty">
            <h2>Chưa có loại nào</h2>
            <p>Thêm vài loại để xếp đồ. Đồ chưa phân loại thì không được gợi ý.</p>
          </div>
        )}

        {groups.filter(({ members }) => members.length > 0).map(({ kind, members }) => (
          <section key={kind} className="group">
            <h2>{KINDS[kind]}</h2>
            <ul>
              {members.map((category) => (
                <li key={category.id}>
                  <button type="button" disabled={!items} onClick={() => setOpen(category)}>
                    <span>{category.name}</span>
                    <span>{category.item_count} món</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </main>

      <footer>
        <button type="button" className="primary" disabled={!items} onClick={() => setOpen("new")}>Thêm loại</button>
      </footer>

      {open && items && (
        <CategoryDialog
          key={open === "new" ? "new" : open.id}
          category={open === "new" ? null : open}
          items={items}
          onChanged={reloadAll}
          onClose={() => setOpen(null)}
        />
      )}
    </>
  );
}
