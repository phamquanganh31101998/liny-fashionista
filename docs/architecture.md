# Kiến trúc

```
Điện thoại ──► web (nginx) ──/api──► api (FastAPI) ──► Postgres : món đồ, bộ đồ
                                       │          └──► storage  : ảnh (S3 API)
                                       │ gửi job
                                       ▼
                                     Redis ──► worker (Celery) : tách nền, gọi AI
```

Đây là thiết kế đích. Hiện tại đã có bảng trong Postgres, nhưng API mới kiểm tra kết nối và tạo bucket, worker mới có job `ping`.

## Database

Định nghĩa ở [api/app/models.py](../api/app/models.py), migration ở `api/migrations/`. `make up` tự chạy migration trước khi bật API.

- **`items`**: món đồ. Trạng thái `pending → processing → ready`, hoặc `failed`. Database không cho món đồ thành `ready` khi còn thiếu ảnh tách nền, loại, độ ấm, độ trang trọng hoặc thông tin đi mưa.
- **`ai_calls`**: mỗi lần gọi AI một dòng, để theo dõi token và chi phí. Xoá món đồ thì chi phí vẫn còn.

Loại và trạng thái lưu bằng `text` kèm `CHECK`, không dùng `ENUM` của Postgres, vì bớt một giá trị trong `ENUM` rất phiền.

Bảng bộ đồ và lịch sử mặc sẽ thêm ở Phase 3, khi đã rõ cách gợi ý.

## Quyết định

- **`api` và `worker` là hai image riêng.** Thư viện tách nền nặng, chỉ worker cần. API giữ nhẹ để build và khởi động nhanh, và hai bên scale độc lập.
- **API gửi job theo tên task**, không import code của worker.
- **`/healthz` không kiểm tra phụ thuộc, `/readyz` thì có.** Postgres chập chờn thì API ngừng nhận request chứ không bị restart.
- **Storage local là SeaweedFS**, không xác thực. Code dùng S3 API chuẩn, lên server chỉ đổi endpoint và khoá.
