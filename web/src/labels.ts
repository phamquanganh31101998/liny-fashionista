// Khớp với `CategoryKind` trong api/app/models.py, theo thứ tự hiện trong app.
export const KINDS = {
  top: "Áo mặc trong",
  outer: "Áo khoác ngoài",
  bottom: "Quần, chân váy",
  dress: "Váy liền",
  shoes: "Giày dép",
  bag: "Túi",
  accessory: "Phụ kiện",
};

export type Kind = keyof typeof KINDS;

export const KIND_LIST = Object.keys(KINDS) as Kind[];

export const NO_CATEGORY = "Chưa phân loại";

// Mức 1 đến 5, như trong database.
export const WARMTH = ["Rất mát", "Mát", "Vừa", "Ấm", "Rất ấm"];
export const FORMALITY = ["Ở nhà", "Thường ngày", "Gọn gàng", "Lịch sự", "Trang trọng"];
