// Khớp với `Category` trong api/app/models.py, theo thứ tự hiện ở bộ lọc.
export const CATEGORIES = {
  t_shirt: "Áo cộc tay",
  long_sleeve: "Áo dài tay",
  sweater: "Áo len",
  jacket: "Áo khoác",
  puffer: "Áo phao",
  trousers: "Quần âu",
  jeans: "Quần jean",
  skirt: "Chân váy",
  dress: "Váy liền",
  shoes: "Giày",
  bag: "Túi",
  accessory: "Phụ kiện",
};

export type Category = keyof typeof CATEGORIES;

export const CATEGORY_LIST = Object.keys(CATEGORIES) as Category[];

// Mức 1 đến 5, như trong database.
export const WARMTH = ["Rất mát", "Mát", "Vừa", "Ấm", "Rất ấm"];
export const FORMALITY = ["Ở nhà", "Thường ngày", "Gọn gàng", "Lịch sự", "Trang trọng"];
