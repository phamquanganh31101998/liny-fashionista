import type { Kind } from "./labels.ts";

export type Category = { id: string; name: string; kind: Kind; item_count: number };

export type CategoryInput = {
  name: string;
  kind: Kind;
  add_item_ids: string[];
  remove_item_ids: string[];
};

export type Item = {
  id: string;
  status: "pending" | "processing" | "ready" | "failed";
  error: string | null;
  has_cutout: boolean;
  /** null khi chưa phân loại. */
  category: Pick<Category, "id" | "name"> | null;
  colors: string[];
  pattern: string | null;
  warmth: number | null;
  formality: number | null;
  rain_ok: boolean | null;
};

export type ItemPatch = Pick<Item, "colors" | "pattern" | "warmth" | "formality" | "rain_ok"> & { category_id: string | null };

export type Today = {
  day: string;
  holiday: string | null;
  weather: {
    place: string;
    condition: string;
    temperature: number;
    feels_like: number;
    low: number;
    high: number;
    rain_chance: number | null;
  } | null;
};

/** `is_mock`: tranh giả khi chưa bật OpenAI, vẽ lại được. */
export type Illustration = { id: string; status: "pending" | "ready" | "failed"; error: string | null; is_mock: boolean };

export type Outfit = { title: string; reason: string; item_ids: string[]; worn: boolean; liked: boolean | null; illustration: Illustration | null };

export type Suggestion = {
  id: string;
  status: "pending" | "ready" | "failed";
  error: string | null;
  wish: string;
  weather: Today["weather"];
  outfits: Outfit[];
};

/** Sự kiện trên `window` khi API báo chưa đăng nhập. */
export const SIGNED_OUT = "signed-out";

/** Gọi API, lỗi thì ném ra câu tiếng Việt để hiện thẳng cho người dùng. */
async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new Error("Không kết nối được máy chủ");
  }
  if (response.ok) return response;
  if (response.status === 401) window.dispatchEvent(new Event(SIGNED_OUT));
  if (response.status === 413) throw new Error("Ảnh tối đa 10MB");
  // API trả `detail` là câu tiếng Việt, riêng lỗi 422 là danh sách kỹ thuật.
  const body = await response.json().catch(() => null);
  if (typeof body?.detail === "string") throw new Error(body.detail);
  throw new Error(response.status === 422 ? "Thông tin chưa hợp lệ" : "Máy chủ gặp lỗi, thử lại sau");
}

export async function login(username: string, password: string): Promise<void> {
  await request("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
}

export async function logout(): Promise<void> {
  await request("/auth/logout", { method: "POST" });
  window.dispatchEvent(new Event(SIGNED_OUT));
}

export async function listItems(): Promise<Item[]> {
  return (await request("/items")).json();
}

/** `categoryId` là null thì để AI phân loại. */
export async function uploadItem(image: File, categoryId: string | null): Promise<void> {
  const body = new FormData();
  body.append("image", image);
  if (categoryId) body.append("category_id", categoryId);
  await request("/items", { method: "POST", body });
}

export async function updateItem(id: string, patch: ItemPatch): Promise<void> {
  await request(`/items/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export async function deleteItem(id: string): Promise<void> {
  await request(`/items/${id}`, { method: "DELETE" });
}

export async function listCategories(): Promise<Category[]> {
  return (await request("/categories")).json();
}

/** `id` là null thì tạo loại mới. */
export async function saveCategory(id: string | null, input: CategoryInput): Promise<void> {
  await request(id ? `/categories/${id}` : "/categories", {
    method: id ? "PUT" : "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteCategory(id: string): Promise<void> {
  await request(`/categories/${id}`, { method: "DELETE" });
}

export async function readToday(): Promise<Today> {
  return (await request("/today")).json();
}

/** Lần gợi ý mới nhất của hôm nay, hoặc null. */
export async function latestSuggestion(): Promise<Suggestion | null> {
  return (await request("/suggestions/latest")).json();
}

export async function askSuggestion(wish: string): Promise<Suggestion> {
  const response = await request("/suggestions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ wish }),
  });
  return response.json();
}

/** Đánh dấu hôm nay có mặc bộ này, hoặc bỏ đánh dấu. */
export async function setWorn(outfit: Outfit, worn: boolean): Promise<void> {
  await putOutfit("worn", { item_ids: outfit.item_ids, worn });
}

/** Một bộ đã mặc. Có thể có món đã bị xoá khỏi tủ. */
export type Worn = Pick<Outfit, "item_ids" | "illustration"> & { day: string };

/** Một năm qua, mới nhất trước. */
export async function listWorn(): Promise<Worn[]> {
  return (await request("/outfits/worn")).json();
}

/** null là bỏ đánh giá. */
export async function setLiked(outfit: Outfit, liked: boolean | null): Promise<void> {
  await putOutfit("rating", { item_ids: outfit.item_ids, liked });
}

async function putOutfit(path: string, body: object): Promise<void> {
  await request(`/outfits/${path}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Worker vẽ sau; tranh hiện trong lần gợi ý khi xong. */
export async function drawOutfit(outfit: Outfit): Promise<void> {
  await request("/illustrations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ item_ids: outfit.item_ids }),
  });
}

export function illustrationUrl(illustration: Illustration): string {
  return `/api/illustrations/${illustration.id}/image`;
}

export type FeedbackKind = "bug" | "idea";

export async function sendFeedback(kind: FeedbackKind, message: string): Promise<void> {
  await request("/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, message }),
  });
}

export function imageUrl(item: Item): string {
  return `/api/items/${item.id}/${item.has_cutout ? "cutout" : "image"}`;
}
