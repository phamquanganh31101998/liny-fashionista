# Kiến trúc

```
Điện thoại ──► web (nginx) ──/api──► api (FastAPI) ──► Postgres : món đồ, bộ đồ
                                       │          └──► storage  : ảnh (S3 API)
                                       │ gửi job
                                       ▼
                                     Redis ──► worker (Celery) : tách nền, gọi AI
```

## Database

Định nghĩa ở [api/app/models.py](../api/app/models.py), migration ở `api/migrations/`. `make up` tự chạy migration trước khi bật API.

- **`items`**: món đồ. Trạng thái `pending → processing → ready`, hoặc `failed`. Database không cho món đồ thành `ready` khi còn thiếu ảnh tách nền, độ ấm, độ trang trọng hoặc thông tin đi mưa. Loại thì được để trống (chưa phân loại), món đó sẽ không được gợi ý.
- **`categories`**: loại quần áo, người dùng tự thêm, sửa, xoá. Mỗi món thuộc tối đa một loại; xoá loại thì món đồ vẫn còn. Mỗi loại có một vai trò (`kind`: áo mặc trong, quần, váy liền...) để phần gợi ý biết một bộ đã đủ món chưa, dù tên loại là gì.
- **`users`**, **`login_sessions`**: người đăng nhập được và các thiết bị đang đăng nhập. Mọi tài khoản dùng chung một tủ đồ.
- **`ai_calls`**: mỗi lần gọi AI một dòng, để theo dõi token và chi phí. Xoá món đồ thì chi phí vẫn còn.
- **`suggestions`**: mỗi lần hỏi "hôm nay mặc gì" một dòng, kèm mong muốn, thời tiết, dịp lễ lúc hỏi và các bộ đồ AI chọn (`jsonb`).
- **`wear_logs`**, **`outfit_ratings`**: bộ đã mặc theo ngày, và bộ thích hoặc không thích. Một bộ được nhận ra bằng danh sách id món đồ đã sắp xếp, không gắn với lần gợi ý nào, nên gợi ý lại đúng bộ đó thì đánh giá vẫn hiện.
- **`illustrations`**: tranh đầu mèo, mỗi bộ đồ (danh sách id món đồ đã sắp xếp) một tranh. Xoá một món thì xoá luôn các tranh có món đó.
- **`feedback`**: góp ý gửi từ app, trạng thái `pending → sent` hoặc `failed`, kèm địa chỉ thẻ Trello.

Loại và trạng thái lưu bằng `text` kèm `CHECK`, không dùng `ENUM` của Postgres, vì bớt một giá trị trong `ENUM` rất phiền.

## Quyết định

- **Đăng nhập bằng phiên lưu trong Postgres**, không dùng JWT: xoá một dòng là đăng xuất được thiết bị đó ngay. Database chỉ giữ hash của mã phiên, mật khẩu băm bằng Argon2.
- **Cookie `HttpOnly`, `SameSite=Lax`, `Secure`.** `compose.yml` tắt `Secure` vì local chạy HTTP; lên server phải để mặc định.
- **Giới hạn 10 lần thử mỗi 15 phút theo tên đăng nhập**, đếm trong Redis. Người biết tên có thể cố tình làm khoá tạm việc đăng nhập, nhưng thiết bị đã đăng nhập vẫn dùng bình thường. Redis hỏng thì không cho đăng nhập.
- **Ảnh đi qua API nên cũng cần đăng nhập**, không cần link có hạn.
- **App là PWA, không phải app native.** Không tốn 99 USD/năm cho Apple và deploy server là có bản mới. Đổi lại, phải tự thêm vào màn hình chính và không làm được widget.
- **Chưa có service worker.** iPhone không cần nó để cài app, mà trình duyệt chỉ cho chạy qua HTTPS. Khi cần thông báo buổi sáng (sau Phase 2) mới thêm.
- **App hỏi lại danh sách mỗi 2 giây** khi còn món đang xử lý, xong thì dừng. Với hai người dùng thì chưa cần WebSocket.
- **`api` và `worker` là hai image riêng.** Thư viện tách nền nặng, chỉ worker cần. API giữ nhẹ để build và khởi động nhanh, và hai bên scale độc lập.
- **API gửi job theo tên task** (`process_item`, tham số là id món đồ), không import code của worker. Job nằm ở queue `images`. Món đồ có thể bị xoá trước hoặc trong khi job chạy, worker bỏ qua và dọn ảnh thừa.
- **Ảnh được chuẩn hoá ngay lúc nhận:** xoay đúng chiều, thu về tối đa 2048px, lưu JPEG và bỏ EXIF. Ảnh chụp ở nhà có toạ độ GPS, nên không bao giờ lưu file gốc.
- **Không gửi được job thì xoá luôn món đồ vừa tạo** và trả `503`, thay vì để nó chờ mãi.
- **Tách nền chạy trên CPU của mình**, bằng model IS-Net của rembg, không tốn tiền API. Worker gọi thẳng `onnxruntime` thay vì cài `rembg`: cùng model, nhưng ít RAM và thư viện hơn (số đo ở dưới). Model đóng sẵn trong image, có kiểm tra checksum.
- **Job chạy lại được nhiều lần** mà không hỏng dữ liệu. Tắt worker bình thường thì làm nốt job đang chạy, job còn lại chờ trong Redis; bị kill đột ngột thì sau 10 phút job được giao lại. Lỗi kết nối thử lại 3 lần (sau 5, 10, 20 giây), lỗi khác thì `failed` ngay. Job quá 45 giây bị dừng (vẽ tranh thì 140 giây); nếu phải kill ở giây 55 thì món đồ kẹt ở `processing`, cần xoá và chụp lại.
- **Phân loại luôn trả về một dạng cố định** (`Classification` trong [worker/app/classify.py](../worker/app/classify.py)), dù là mock hay AI thật. AI chọn loại theo số thứ tự trong bảng `categories`; không loại nào hợp thì để trống. Loại người dùng tự chọn lúc chụp thì AI không ghi đè.
- **Mỗi lần phân loại ghi một dòng vào `ai_calls`**, kể cả khi lỗi hoặc dùng mock (`model = 'mock'`, giá 0). Nhờ vậy lọc được món nào đang mang kết quả giả để phân loại lại (`make reclassify`).
- **Phân loại bằng `gpt-6-luna`**, model rẻ nhất của OpenAI nhận được ảnh (12/2026). Tên model và giá nằm cạnh nhau trong [worker/app/openai_provider.py](../worker/app/openai_provider.py), đổi thì đổi cả hai.
- **Ảnh gửi OpenAI được thu về tối đa 1024px và đặt lên nền xám.** Nền trong suốt có thể bị hiểu thành đen, làm mất đồ màu đen.
- **Giới hạn số lần gọi trong 24 giờ** (`AI_DAILY_LIMIT`), đếm từ `ai_calls`, tính cả lần lỗi. Hết lượt, hết tiền hoặc sai key thì món đồ `failed` kèm lý do, ảnh tách nền vẫn giữ để phân loại lại.
- **AI chọn đồ theo số thứ tự, code kiểm tra lại.** Bộ có món không tồn tại, thiếu món (cần áo với quần hoặc chân váy, hoặc váy liền) hay trùng thì bị bỏ. Không còn bộ nào thì hỏi lại đúng một lần. Luật dựa trên vai trò của loại, nằm ở cả api và worker.
- **Mong muốn ngoài chủ đề thì bị chặn.** AI xét ngay trong lần gọi chọn đồ (`off_topic`), nên không tốn thêm lần gọi nào; bị chặn thì không hỏi lại. Câu bị chặn vẫn tính một lượt AI. Bản mock không chặn.
- **Chấm điểm gợi ý bằng luật trong code** (`make eval`), không nhờ AI chấm AI. Luật chỉ bắt lỗi rõ ràng: rét mà thiếu áo ấm, đám cưới mà mặc xuề xoà, chặn nhầm hoặc bỏ sót chủ đề. Bộ có đẹp không thì phải nhờ người xem.
- **Tránh bộ đã mặc trong 7 ngày và bộ không thích.** AI được dặn, rồi code lọc lại theo món chính (áo, quần, váy): chỉ đổi giày thì vẫn là bộ cũ. Lọc xong không còn bộ nào thì vẫn đưa ra, vì tủ ít đồ mà không gợi ý gì thì tệ hơn.
- **API lấy thời tiết, worker gọi AI.** Thời tiết từ Open-Meteo (miễn phí cho dự án phi thương mại, phải ghi nguồn), cache 30 phút trong Redis. Không lấy được thì vẫn gợi ý và app báo là thiếu. Ngày lễ âm và dương lịch lấy từ thư viện `holidays`.
- **Gợi ý có queue riêng** (`suggestions`). Worker lấy luân phiên hai queue, nên vừa thêm 20 ảnh thì gợi ý chỉ phải chờ ảnh đang làm dở.
- **Vẽ bằng `gpt-image-2.6-flare`, chất lượng thấp, 1024×1536.** Các món được ghép thành một ảnh rồi mới gửi, vì mỗi ảnh gửi lên đều tính tiền. Giá và model nằm trong [worker/app/illustrate.py](../worker/app/illustrate.py).
- **Vẽ chỉ tự thử lại khi chắc chưa mất tiền** (429, 5xx, lỗi trước khi gọi). Chờ quá 120 giây thì báo lỗi, vì OpenAI có thể đã vẽ và tính tiền. Vẽ có queue riêng, nhưng với `WORKER_CONCURRENCY=1` thì ảnh và gợi ý vẫn phải chờ tranh đang vẽ.
- **Góp ý lưu vào Postgres trước, worker đưa lên Trello sau**, nên Trello hỏng hay chưa cấu hình thì góp ý vẫn còn, `make feedback` gửi bù. Lỗi tạm thời thử lại 3 lần (sau 30, 60, 120 giây). Trello không chống gửi trùng: nếu mất mạng đúng lúc Trello đã tạo thẻ thì có thể ra hai thẻ, chấp nhận được. Key và token nằm ở header, không nằm trong địa chỉ.
- **Số liệu ở cổng riêng (9000), không phải `/metrics` trên cổng chính**, vì nginx chuyển mọi đường dẫn `/api` ra ngoài. Cổng này chỉ các container trong stack gọi được.
- **Chi phí AI, số món đồ, hàng đợi do API đọc từ Postgres và Redis** mỗi lần Prometheus hỏi (15 giây), nên restart không mất số. Thời gian chạy job và chờ AI thì worker tự đo, restart là đếm lại từ 0. Cổng số liệu chỉ hợp với một process API mỗi container.
- **Chi phí là số tự tính** từ token và bảng giá trong [worker/app/ai.py](../worker/app/ai.py). OpenAI đổi giá mà chưa sửa file thì số sẽ lệch.
- **`/healthz` không kiểm tra phụ thuộc, `/readyz` thì có.** Postgres chập chờn thì API ngừng nhận request chứ không bị restart.
- **Storage local là SeaweedFS**, không xác thực. Code dùng S3 API chuẩn, lên server chỉ đổi endpoint và khoá.

## Số đo tách nền

Đo ngày 2026-12-24 trên MacBook (arm64), ảnh **vẽ bằng máy** 1536×2048, container giới hạn 2 CPU. Chưa đo trên ảnh thật và trên server.

| Cách chạy | Mỗi ảnh | RAM cao nhất | RAM lúc nghỉ |
|---|---|---|---|
| `rembg` + `isnet-general-use` | 2,2s | 1674MB | không đo |
| `rembg` + `silueta` | 0,4s | 1119MB | không đo |
| `onnxruntime` + `isnet-general-use`, giữ RAM | 2,1s | 1224MB | 1224MB |
| **`onnxruntime` + `isnet-general-use`, trả RAM (đang dùng)** | 2,1s | 870MB | 344MB |

Cả container worker trong stack thật: mỗi job khoảng 2,5 giây, RAM cao nhất 955MB, khoảng 400–500MB sau khi xong. Image 559MB, trong đó model 170MB.

`silueta` nhanh gấp 5 lần, để dành nếu server yếu. Chọn model nào thì phải xem trên ảnh thật: `make try-photos`.
