.DEFAULT_GOAL := help
COMPOSE := docker compose
TEST_DB := postgresql+psycopg://test:test@localhost:5433/fashionista_test

.PHONY: help env up monitoring check-monitoring down logs ps phone smoke try-photos check check-api check-worker check-web test-db migration user users reclassify feedback eval psql clean

help: ## Liệt kê các lệnh
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

env: ## Tạo file .env (nếu chưa có)
	@test -f .env || (cp .env.example .env && echo "Đã tạo .env")

up: env ## Build và chạy toàn bộ stack
	$(COMPOSE) up -d --build --wait

monitoring: env ## Bật thêm Prometheus và Grafana (theo dõi lỗi, tốc độ, chi phí AI)
	$(COMPOSE) --profile monitoring up -d --build --wait
	@echo "Grafana: http://$$($(COMPOSE) port grafana 3000)"

check-monitoring: ## Test cảnh báo, rồi kiểm tra Prometheus và Grafana đang chạy
	./scripts/check-monitoring.sh

down: ## Dừng stack (giữ dữ liệu)
	$(COMPOSE) --profile "*" down

logs: ## Xem log (vd: make logs s=worker)
	$(COMPOSE) logs -f $(s)

ps: ## Trạng thái các container
	$(COMPOSE) ps

phone: ## In địa chỉ mở app trên điện thoại (chung Wi-Fi)
	@echo "http://$$(ipconfig getifaddr en0 || ipconfig getifaddr en1):$$($(COMPOSE) port web 8080 | cut -d: -f2)"

smoke: ## Kiểm tra stack đang chạy: web, api, worker
	./scripts/smoke.sh

try-photos: ## Tách nền các ảnh trong samples/private/ để xem chất lượng
	./scripts/try-photos.sh

check: ## Lint + test cả ba service, chạy song song (trước khi push)
	@$(MAKE) -j3 check-api check-worker check-web

check-api: test-db

check-api check-worker: check-%:
	cd $* && uv sync --locked -q && uv run ruff check . && uv run ruff format --check . && uv run pytest

check-web:
	cd web && npm ci --silent && npm run lint && npm run build

test-db: ## Bật Postgres riêng cho test
	@$(COMPOSE) up -d --wait postgres-test

migration: test-db ## Tạo migration từ thay đổi trong models.py (vd: make migration m="add outfits")
	@test -n "$(m)" || (echo 'Thiếu mô tả: make migration m="add outfits"' >&2; exit 1)
	cd api && export DATABASE_URL=$(TEST_DB) && uv run alembic downgrade base && uv run alembic upgrade head \
	  && uv run alembic revision --autogenerate -m "$(m)" && uv run ruff format migrations

user: ## Tạo tài khoản hoặc đổi mật khẩu (vd: make user u=linh)
	@test -n "$(u)" || (echo 'Thiếu tên: make user u=linh' >&2; exit 1)
	@$(COMPOSE) exec api python -m app.users set "$(u)"

users: ## Liệt kê tài khoản
	@$(COMPOSE) exec -T api python -m app.users list

reclassify: ## Phân loại lại bằng AI thật các món đang có kết quả giả hoặc bị lỗi
	@$(COMPOSE) exec -T worker python -m app.reclassify

feedback: ## Gửi lại lên Trello các góp ý chưa gửi được
	@$(COMPOSE) exec -T worker python -m app.resend_feedback

eval: ## Chấm điểm phần gợi ý bằng AI thật, trên tủ đồ mẫu (tốn vài xu)
	@$(COMPOSE) exec -T worker python -m app.evals

psql: ## Mở psql vào database
	$(COMPOSE) exec postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

clean: ## Dừng stack và XOÁ toàn bộ dữ liệu (volumes)
	$(COMPOSE) --profile "*" down -v --remove-orphans
