import type { Category } from "./labels.ts";

export type Item = {
  id: string;
  status: "pending" | "processing" | "ready" | "failed";
  error: string | null;
  has_cutout: boolean;
  category: Category | null;
  colors: string[];
  pattern: string | null;
  warmth: number | null;
  formality: number | null;
  rain_ok: boolean | null;
};

export type ItemPatch = Pick<Item, "category" | "colors" | "pattern" | "warmth" | "formality" | "rain_ok">;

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

export async function uploadItem(image: File): Promise<void> {
  const body = new FormData();
  body.append("image", image);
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

export function imageUrl(item: Item): string {
  return `/api/items/${item.id}/${item.has_cutout ? "cutout" : "image"}`;
}
