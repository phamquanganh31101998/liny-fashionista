# Kiến trúc

```
Điện thoại ──► web (nginx) ──/api──► api (FastAPI) ──► Postgres : món đồ, bộ đồ
                                       │          └──► storage  : ảnh (S3 API)
                                       │ gửi job
                                       ▼
                                     Redis ──► worker (Celery) : tách nền, gọi AI
```

Đây là thiết kế đích. Hiện tại API đã nhận ảnh và gửi job, nhưng worker mới có job `ping`.

## Database

Định nghĩa ở [api/app/models.py](../api/app/models.py), migration ở `api/migrations/`. `make up` tự chạy migration trước khi bật API.

- **`items`**: món đồ. Trạng thái `pending → processing → ready`, hoặc `failed`. Database không cho món đồ thành `ready` khi còn thiếu ảnh tách nền, loại, độ ấm, độ trang trọng hoặc thông tin đi mưa.
- **`ai_calls`**: mỗi lần gọi AI một dòng, để theo dõi token và chi phí. Xoá món đồ thì chi phí vẫn còn.

Loại và trạng thái lưu bằng `text` kèm `CHECK`, không dùng `ENUM` của Postgres, vì bớt một giá trị trong `ENUM` rất phiền.

Bảng bộ đồ và lịch sử mặc sẽ thêm ở Phase 3, khi đã rõ cách gợi ý.

## Quyết định

- **`api` và `worker` là hai image riêng.** Thư viện tách nền nặng, chỉ worker cần. API giữ nhẹ để build và khởi động nhanh, và hai bên scale độc lập.
- **API gửi job theo tên task** (`process_item`, tham số là id món đồ), không import code của worker. Job nằm ở queue `images`; worker chưa đọc queue này, nên job sẽ chờ ở đó cho tới khi có phần tách nền. Món đồ có thể đã bị xoá trước khi job chạy, worker phải bỏ qua trường hợp đó.
- **Ảnh được chuẩn hoá ngay lúc nhận:** xoay đúng chiều, thu về tối đa 2048px, lưu JPEG và bỏ EXIF. Ảnh chụp ở nhà có toạ độ GPS, nên không bao giờ lưu file gốc.
- **Không gửi được job thì xoá luôn món đồ vừa tạo** và trả `503`, thay vì để nó chờ mãi.
- **`/healthz` không kiểm tra phụ thuộc, `/readyz` thì có.** Postgres chập chờn thì API ngừng nhận request chứ không bị restart.
- **Storage local là SeaweedFS**, không xác thực. Code dùng S3 API chuẩn, lên server chỉ đổi endpoint và khoá.
