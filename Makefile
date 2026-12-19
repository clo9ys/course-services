SERVICE := course-service
SOURCES := src tests scripts migrations
RUN := cd $(SERVICE) && uv run

.DEFAULT_GOAL := up
.PHONY: up down ps logs seed migrate unit test e2e lint format

up:
	docker compose up -d --build
	docker compose up -d --wait course-service

down:
	docker compose down

ps:
	docker compose ps -a

logs:
	docker compose logs -f course-service worker

seed:
	docker compose exec code-coordinator python -m scripts.seed

migrate:
	docker compose run --rm migrate

unit:
	$(RUN) pytest tests/unit -q --no-cov

test:
	$(RUN) pytest

e2e:
	set -a && . ./.env && set +a && $(RUN) pytest tests/e2e -m e2e --no-cov

lint:
	$(RUN) ruff check $(SOURCES)
	$(RUN) black --check $(SOURCES)
	$(RUN) isort --check $(SOURCES)
	$(RUN) mypy src tests scripts
	$(RUN) pylint src --rcfile pyproject.toml

format:
	$(RUN) isort $(SOURCES)
	$(RUN) black $(SOURCES)
