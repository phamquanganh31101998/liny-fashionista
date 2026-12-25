# liny-fashionista

Pet project để **học DevOps và AI**: chụp ảnh quần áo → tách nền → AI phân loại → mỗi ngày gợi ý 3–4 bộ đồ theo thời tiết và mong muốn.

Hiện đã chụp đồ, tách nền, phân loại, sửa được tủ đồ, và gợi ý bộ đồ theo thời tiết Hà Nội, mong muốn trong ngày, lịch sử mặc và gu. AI là OpenAI hoặc bản giả (mock).

## Chạy local

Cần Docker và `make`.

```bash
make up
```

Tạo tài khoản cho từng người (lệnh sẽ hỏi mật khẩu, ít nhất 10 ký tự):

```bash
make user u=linh
```

Không có trang đăng ký. Chạy lại lệnh này để đổi mật khẩu, mọi thiết bị của tài khoản đó sẽ bị đăng xuất. Xem danh sách: `make users`.

- App: <http://localhost:8090> (trên điện thoại chung Wi-Fi: `make phone`)
- API: <http://localhost:8000/healthz>, Swagger: <http://localhost:8090/api/docs>

Các lệnh khác: `make help`. `make check` cần thêm [uv](https://docs.astral.sh/uv/) và Node 22.

## AI

Mặc định là `AI_PROVIDER=mock`: **kết quả là giả, không nhìn vào ảnh**, không tốn tiền. Để dùng OpenAI, sửa `.env` rồi chạy `make up`:

```bash
AI_PROVIDER=openai
OPENAI_API_KEY=...    # không commit, repo này public
AI_DAILY_LIMIT=100    # số lần gọi tối đa trong 24 giờ
```

- Phân loại: chỉ ảnh **đã tách nền** được gửi cho OpenAI. Gợi ý: chỉ gửi mô tả các món (loại, màu...), thời tiết và mong muốn đã nhập, không gửi ảnh.
- Vẽ minh hoạ đầu mèo: chỉ khi bấm **Vẽ minh hoạ** dưới một bộ đồ, ước tính 0,03 USD mỗi tranh, tối đa `AI_IMAGE_DAILY_LIMIT` (mặc định 5) lần trong 24 giờ. Tranh được lưu lại, xem lại không tốn tiền. Gửi đi ảnh các món đã tách nền, không gửi ảnh người. OpenAI có thể đòi xác minh tổ chức (Organization settings) trước khi cho dùng model vẽ.
- `make reclassify` phân loại lại các món đang mang kết quả giả hoặc bị lỗi. Món đã sửa tay được giữ nguyên.
- Khi đang bật OpenAI, `make smoke` cũng gọi thật hai lần.
- Token và chi phí từng lần gọi nằm trong bảng `ai_calls` (`make psql`).

### Chấm điểm phần gợi ý

```bash
make eval
```

Hỏi AI thật các tình huống có sẵn trong [evals.py](worker/app/evals.py) (trời rét, đám cưới, câu ngoài chủ đề...) với một tủ đồ mẫu, rồi chấm bằng luật viết sẵn. Chạy sau khi sửa prompt hoặc đổi model. Không đụng tới tủ đồ của bạn, nhưng tính vào `AI_DAILY_LIMIT` và tốn tiền OpenAI; chi phí được in ở cuối. AI trả lời mỗi lần một khác nên điểm có thể lệch chút ít giữa hai lần chạy. CI không chạy lệnh này vì không có API key.

## Góp ý

Nút **Góp ý** ở màn hình "Hôm nay". Góp ý được lưu vào Postgres trước, rồi worker tạo thẻ Trello: báo lỗi vào một cột, ý tưởng vào một cột. Để bật phần Trello:

1. Vào <https://trello.com/power-ups/admin>, tạo một Power-Up rồi lấy **API key**.
2. Cạnh API key có đường dẫn tạo **token**, cần quyền ghi. Token vào được mọi board của bạn, nên giữ kín như mật khẩu.
3. Lấy id hai cột: mở một thẻ trong cột, thêm `.json` vào cuối địa chỉ, tìm `idList`.
4. Điền bốn biến `TRELLO_` trong `.env`, chạy `make up`, rồi `make feedback` để gửi các góp ý đã nhận trước đó.

`make feedback` cũng dùng để gửi bù khi Trello hỏng. Thẻ ghi tên đăng nhập của người gửi.

## Theo dõi

```bash
make monitoring
```

Bật thêm Prometheus và Grafana, tốn khoảng 300MB RAM. `make up` không bật hai phần này, `make down` thì tắt hết. Chỉ mở được trên máy đang chạy:

- Grafana: <http://localhost:3002>, có sẵn dashboard: tình trạng dịch vụ, chi phí AI, worker, API. Xem không cần đăng nhập; muốn sửa thì vào bằng `admin` và `GRAFANA_PASSWORD` trong `.env`.
- Prometheus: <http://localhost:9090>, để tự viết câu hỏi PromQL và xem cảnh báo ở mục Alerts.

Cảnh báo ([alerts.yml](monitoring/prometheus/alerts.yml)) **chỉ hiện trên hai trang này, chưa gửi tin nhắn đi đâu**. Sửa file trong `monitoring/prometheus/` xong thì chạy `docker compose restart prometheus`, rồi `make check-monitoring`.

Dashboard nằm trong [fashionista.json](monitoring/grafana/dashboards/fashionista.json). Sửa trên giao diện thì phải export JSON rồi chép đè vào file này.

## Cài lên iPhone

App là PWA: một trang web cài được ra màn hình chính, không qua App Store và không cần tài khoản Apple Developer.

1. Chạy `make phone` để lấy địa chỉ, mở bằng **Safari** trên iPhone chung Wi-Fi.
2. Bấm **Chia sẻ → Thêm vào MH chính**.
3. Mở app từ icon rồi đăng nhập. Mỗi lần đăng nhập giữ được 90 ngày.

Trước Phase 2, app chỉ dùng được ở nhà khi máy tính đang bật. Địa chỉ sẽ đổi khi lên server, lúc đó phải thêm lại vào màn hình chính.

## API

Gọi qua <http://localhost:8090/api>, thử nhanh bằng [Swagger](http://localhost:8090/api/docs). Trừ `/auth` và `/healthz`, `/readyz`, mọi đường dẫn đều cần đăng nhập, không thì trả `401`.

| Method | Path | Mô tả |
|---|---|---|
| `POST` | `/auth/login` | `{"username", "password"}` → cookie `session`. Sai 10 lần thì khoá tên đó 15 phút |
| `POST` | `/auth/logout` | Xoá phiên đang dùng |
| `POST` | `/items` | Field `image` (JPEG, PNG, WebP, HEIC, tối đa 10MB), `category_id` nếu tự chọn loại → `202`, món đồ ở trạng thái `pending` |
| `GET` | `/items` | Cả tủ, mới nhất trước. Lọc: `?category_id=...` |
| `GET` | `/categories` | Các loại, kèm số món |
| `POST`, `PUT` | `/categories`, `/categories/{id}` | `{"name", "kind", "add_item_ids", "remove_item_ids"}`: tạo hoặc sửa loại, thêm và bỏ món. Trùng tên thì trả `409` |
| `DELETE` | `/categories/{id}` | Xoá loại, các món trong đó thành chưa phân loại |
| `GET` | `/items/{id}` | Một món đồ |
| `GET` | `/items/{id}/image` | Ảnh gốc |
| `GET` | `/items/{id}/cutout` | Ảnh đã tách nền (WebP nền trong suốt), có khi `has_cutout` là `true` |
| `GET` | `/today` | Ngày, dịp lễ và thời tiết. `weather` là `null` nếu không lấy được |
| `POST` | `/suggestions` | `{"wish"}` → `202`, worker chọn đồ. `wish` không liên quan tới việc mặc gì thì lần gợi ý thành `failed` kèm lý do. Tủ chưa đủ một bộ thì trả `409` |
| `GET` | `/suggestions/latest` | Lần gợi ý mới nhất của hôm nay, hoặc `null` |
| `GET` | `/outfits/worn` | Các bộ đã mặc trong một năm qua, mới nhất trước |
| `PUT` | `/outfits/worn` | `{"item_ids", "worn"}`: hôm nay có mặc bộ này không |
| `PUT` | `/outfits/rating` | `{"item_ids", "liked"}`: `true`, `false`, hoặc `null` để bỏ đánh giá |
| `POST` | `/illustrations` | `{"item_ids"}` → `204`, worker vẽ. Đang vẽ hoặc đã có thì không vẽ lại |
| `GET` | `/illustrations/{id}/image` | Tranh (WebP). `id` nằm trong `outfits[].illustration` của `/suggestions/latest` |
| `POST` | `/feedback` | `{"kind": "bug" hoặc "idea", "message"}` → `204`, worker đưa lên Trello |
| `DELETE` | `/suggestions/{id}` | Xoá một lần gợi ý |
| `PATCH` | `/items/{id}` | Sửa thông tin AI đoán sai. Chỉ sửa được khi `ready`, còn lại trả `409` |
| `DELETE` | `/items/{id}` | Xoá món đồ và ảnh |

Với `curl`, đăng nhập trước bằng `-c cookies.txt` rồi gửi kèm `-b cookies.txt`:

```bash
curl -b cookies.txt -F "image=@samples/private/ao.heic" http://localhost:8090/api/items
```

Xem chất lượng tách nền trên ảnh thật: chép ảnh vào `samples/private/` rồi chạy `make try-photos`, kết quả nằm ở `samples/private/out/`.

## Sửa bảng trong database

```bash
# 1. Sửa api/app/models.py
make migration m="add outfits"   # 2. Tạo migration, rồi đọc lại file vừa sinh ra
make check                       # 3. Test chạy migration trên Postgres riêng, không đụng dữ liệu đang có
```

Alembic không tự nhận ra thay đổi ở `CHECK` (vd thêm một vai trò của loại quần áo), phần đó phải tự viết vào migration.

## CI

Mỗi PR chạy [ci.yml](.github/workflows/ci.yml), chỉ phần có thay đổi:

- **Lint + test** từng service. API test với Postgres thật.
- **Smoke test + quét bảo mật:** build image, chạy cả stack với AI mock (không cần API key), kiểm tra Prometheus và Grafana, rồi quét bằng Trivy. Lỗ hổng HIGH/CRITICAL đã có bản vá sẽ làm CI đỏ.
- **CI passed:** check tổng hợp, dùng cho branch protection.

Merge vào `main` thì CI chạy hết rồi push image (amd64 + arm64) lên `ghcr.io/phamquanganh31101998/liny-fashionista-{api,worker,web}`, tag `sha-<commit>` và `main`.

Trước khi push: `make check` (lint + test), `make smoke` (kiểm tra stack đang chạy).

## Cấu trúc repo

| Thư mục | Nội dung |
|---|---|
| `api/` | REST API (Python, FastAPI) |
| `worker/` | Xử lý ảnh và gọi AI (Python, Celery) |
| `web/` | App cho iPhone, dạng PWA (React, Vite), nginx phục vụ file tĩnh và chuyển `/api` sang API |
| `monitoring/` | Cấu hình Prometheus, cảnh báo, dashboard Grafana |
| `scripts/` | Script dùng chung cho máy dev và CI |
| `infra/` | Cấu hình chạy trên server, làm ở Phase 2 |
| `docs/` | [Kiến trúc](docs/architecture.md) |

**Repo này public:** không commit `.env`, API key hay ảnh chụp trong nhà. Ảnh thật để thử thì đặt ở `samples/private/` (đã có trong `.gitignore`).
