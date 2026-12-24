# Kiến trúc

```
Điện thoại ──► web (nginx) ──/api──► api (FastAPI) ──► Postgres : món đồ, bộ đồ
                                       │          └──► storage  : ảnh (S3 API)
                                       │ gửi job
                                       ▼
                                     Redis ──► worker (Celery) : tách nền, gọi AI
```

Đây là thiết kế đích. Hiện tại API mới kiểm tra kết nối và tạo bucket, worker mới có job `ping`.

## Quyết định

- **`api` và `worker` là hai image riêng.** Thư viện tách nền nặng, chỉ worker cần. API giữ nhẹ để build và khởi động nhanh, và hai bên scale độc lập.
- **API gửi job theo tên task**, không import code của worker.
- **`/healthz` không kiểm tra phụ thuộc, `/readyz` thì có.** Postgres chập chờn thì API ngừng nhận request chứ không bị restart.
- **Storage local là SeaweedFS**, không xác thực. Code dùng S3 API chuẩn, lên server chỉ đổi endpoint và khoá.
