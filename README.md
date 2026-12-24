# liny-fashionista

Pet project để **học DevOps và AI**: chụp ảnh quần áo → tách nền → AI phân loại → mỗi ngày gợi ý 3–4 bộ đồ theo thời tiết và mong muốn.

Hiện mới có khung và bảng trong database, chưa có chức năng.

## Chạy local

Cần Docker và `make`.

```bash
make up
```

- App: <http://localhost:8090> (trên điện thoại chung Wi-Fi: `make phone`)
- API: <http://localhost:8000/healthz>, Swagger: <http://localhost:8090/api/docs>

Các lệnh khác: `make help`. `make check` cần thêm [uv](https://docs.astral.sh/uv/) và Node 22.

Mặc định `AI_PROVIDER=mock`, không tốn tiền. Muốn gọi OpenAI thật thì sửa trong `.env`.

## Sửa bảng trong database

```bash
# 1. Sửa api/app/models.py
make migration m="add outfits"   # 2. Tạo migration, rồi đọc lại file vừa sinh ra
make check                       # 3. Test chạy migration trên Postgres riêng, không đụng dữ liệu đang có
```

Alembic không tự nhận ra thay đổi ở `CHECK` (vd thêm loại quần áo), phần đó phải tự viết vào migration.

## CI

Mỗi PR chạy [ci.yml](.github/workflows/ci.yml), chỉ phần có thay đổi:

- **Lint + test** từng service. API test với Postgres thật.
- **Smoke test + quét bảo mật:** build image, chạy cả stack với AI mock (không cần API key), rồi quét bằng Trivy. Lỗ hổng HIGH/CRITICAL đã có bản vá sẽ làm CI đỏ.
- **CI passed:** check tổng hợp, dùng cho branch protection.

Merge vào `main` thì CI chạy hết rồi push image (amd64 + arm64) lên `ghcr.io/phamquanganh31101998/liny-fashionista-{api,worker,web}`, tag `sha-<commit>` và `main`.

Trước khi push: `make check` (lint + test), `make smoke` (kiểm tra stack đang chạy).

## Cấu trúc repo

| Thư mục | Nội dung |
|---|---|
| `api/` | REST API (Python, FastAPI) |
| `worker/` | Xử lý ảnh và gọi AI (Python, Celery) |
| `web/` | Web app (React, Vite), nginx phục vụ file tĩnh và chuyển `/api` sang API |
| `scripts/` | Script dùng chung cho máy dev và CI |
| `infra/` | Cấu hình chạy trên server, làm ở Phase 2 |
| `docs/` | [Kiến trúc](docs/architecture.md) |

**Repo này public:** không commit `.env`, API key hay ảnh chụp trong nhà. Ảnh thật để thử thì đặt ở `samples/private/` (đã có trong `.gitignore`).
