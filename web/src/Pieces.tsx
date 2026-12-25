import { imageUrl, type Item } from "./api.ts";
import { NO_CATEGORY } from "./labels.ts";

/** Các món của một bộ đồ, xếp cạnh nhau. */
export function Pieces({ items }: { items: Item[] }) {
  return (
    <div className="pieces" data-count={items.length}>
      {items.map((item) => (
        <figure key={item.id}>
          <img src={imageUrl(item)} alt="" loading="lazy" decoding="async" />
          <figcaption>{item.category?.name ?? NO_CATEGORY}</figcaption>
        </figure>
      ))}
    </div>
  );
}
