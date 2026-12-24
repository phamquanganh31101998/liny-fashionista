import { useEffect, useState } from "react";

type Status = "checking" | "ok" | "error";

const MESSAGES: Record<Status, string> = {
  checking: "Đang kết nối…",
  ok: "Đã kết nối máy chủ. Chưa có món đồ nào.",
  error: "Không kết nối được máy chủ. Tải lại trang để thử lại.",
};

export function App() {
  const [status, setStatus] = useState<Status>("checking");

  useEffect(() => {
    fetch("/api/readyz")
      .then((response) => setStatus(response.ok ? "ok" : "error"))
      .catch(() => setStatus("error"));
  }, []);

  return (
    <main>
      <h1>Tủ đồ</h1>
      <p role="status">{MESSAGES[status]}</p>
    </main>
  );
}
