.DEFAULT_GOAL := help
COMPOSE := docker compose

.PHONY: help env up down logs ps phone ping check check-api check-worker check-web psql clean

help: ## Liệt kê các lệnh
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

env: ## Tạo file .env (nếu chưa có)
	@test -f .env || (cp .env.example .env && echo "Đã tạo .env")

up: env ## Build và chạy toàn bộ stack
	$(COMPOSE) up -d --build --wait

down: ## Dừng stack (giữ dữ liệu)
	$(COMPOSE) down

logs: ## Xem log (vd: make logs s=worker)
	$(COMPOSE) logs -f $(s)

ps: ## Trạng thái các container
	$(COMPOSE) ps

phone: ## In địa chỉ mở app trên điện thoại (chung Wi-Fi)
	@echo "http://$$(ipconfig getifaddr en0 || ipconfig getifaddr en1):$$($(COMPOSE) port web 8080 | cut -d: -f2)"

ping: ## Gửi một job thử qua Redis tới worker
	$(COMPOSE) exec worker celery -A app.celery_app call ping
	@sleep 2; $(COMPOSE) logs --tail 5 worker

check: ## Lint + test cả ba service, chạy song song (trước khi push)
	@$(MAKE) -j3 check-api check-worker check-web

check-api check-worker: check-%:
	cd $* && uv sync --locked -q && uv run ruff check . && uv run ruff format --check . && uv run pytest

check-web:
	cd web && npm ci --silent && npm run lint && npm run build

psql: ## Mở psql vào database
	$(COMPOSE) exec postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

clean: ## Dừng stack và XOÁ toàn bộ dữ liệu (volumes)
	$(COMPOSE) down -v --remove-orphans
