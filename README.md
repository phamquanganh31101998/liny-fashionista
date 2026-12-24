# liny-fashionista

Pet project để **học DevOps và AI**: chụp ảnh quần áo → tách nền → AI phân loại → mỗi ngày gợi ý 3–4 bộ đồ theo thời tiết và mong muốn.

Hiện mới có khung: các service chạy và nối được với nhau, chưa có chức năng.

## Chạy local

Cần Docker và `make`.

```bash
make up
```

- App: <http://localhost:8090> (trên điện thoại chung Wi-Fi: `make phone`)
- API: <http://localhost:8000/healthz>, Swagger: <http://localhost:8090/api/docs>

Các lệnh khác: `make help`. `make check` cần thêm [uv](https://docs.astral.sh/uv/) và Node 22.

Mặc định `AI_PROVIDER=mock`, không tốn tiền. Muốn gọi OpenAI thật thì sửa trong `.env`.

## Cấu trúc repo

| Thư mục | Nội dung |
|---|---|
| `api/` | REST API (Python, FastAPI) |
| `worker/` | Xử lý ảnh và gọi AI (Python, Celery) |
| `web/` | Web app (React, Vite), nginx phục vụ file tĩnh và chuyển `/api` sang API |
| `infra/` | Cấu hình chạy trên server, làm ở Phase 2 |
| `docs/` | [Kiến trúc](docs/architecture.md) |

**Repo này public:** không commit `.env`, API key hay ảnh chụp trong nhà. Ảnh thật để thử thì đặt ở `samples/private/` (đã có trong `.gitignore`).
