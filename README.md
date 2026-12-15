# course-services

Платформа для учебных курсов: преподаватели ведут курсы и задания, студенты сдают решения ссылкой на репозиторий, решения автоматически проверяются, а финальную оценку ставит преподаватель.

| Сервис | Назначение | Статус |
|---|---|---|
| `course-service` | Курсы, запись студентов, задания, сдачи, оценки | реализован |
| `code-coordinator` | Запускает автоматическую проверку репозитория и присылает результат вебхуком | внешний, в репо — фейк для разработки |
| `plagiarism-service` | Проверка решений на заимствования | запланирован |
| `bff` | Backend for frontend: агрегирует API для клиента | запланирован |

## course-service

Роли приходят в JWT (`sub` — id пользователя, `role` — `admin` / `professor` / `student`):

- **admin** создаёт и удаляет курсы, назначает преподавателя, записывает студентов;
- **professor** управляет своими курсами и заданиями, видит сдачи и ставит оценки после дедлайна;
- **student** видит опубликованные курсы, на которые записан, отправляет решения (до `attempts_limit` раз в окне `date_start`–`date_end` по Москве) и видит свои оценки.

Контракт: [`course-service/openapi.yaml`](course-service/openapi.yaml). Swagger: `http://127.0.0.1:8888/docs`.

### Запуск локально

```bash
cd course-service
uv sync
cp .env.example .env
```

В `.env` поменяйте `AUTH__JWT_SECRET` и `WEBHOOK__SECRET` на случайные строки (не короче 32 символов), например `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

```bash
uv run alembic upgrade head
uv run python -m scripts.seed
uv run uvicorn src.main:app --host 127.0.0.1 --port 8888 --env-file ".env" --workers 1 --log-level info --no-access-log --log-config log-config.yaml
```

`scripts.seed` наполняет базу демо-данными и печатает токены для всех ролей. Отдельный токен: `uv run python -m scripts.issue_token professor`.

Чтобы увидеть полный цикл проверки сдачи (SUBMITTED → PROCESSING → COMPLETED/FAILED), в соседнем терминале запустите фейковый code-coordinator:

```bash
uv run uvicorn scripts.fake_code_coordinator:app --port 8001
```

### Тесты и линтеры

```bash
uv run pytest
uv run pytest -m "not integration"
uv run pylint ./src --rcfile pyproject.toml
uv run mypy ./src --config-file pyproject.toml
uv run ruff check ./src --config pyproject.toml
uv run black --check ./src
uv run isort ./src --check
uv run radon cc src -s
```

Тесты с меткой `integration` поднимают нестабильный сервис из лабораторной 6 отдельным процессом и проверяют поведение клиента при отказах.

### Миграции

```bash
uv run alembic upgrade head
uv run alembic downgrade -1
uv run alembic history
uv run alembic current
uv run alembic check
```

`0001` создаёт таблицы, `0002` добавляет индексы для фильтров списков и выборки outbox.

### Данные

![ER-диаграмма](course-service/docs/er-diagram.svg)

Пользователей в базе нет: они живут в провайдере идентификации, сервис хранит только их id из JWT.

## Архитектурные решения (ADR)

### ADR-001. Слоистая архитектура с портами и адаптерами

**Контекст.** Сервис — HTTP API без собственного UI, с бизнес-правилами (кто что видит, окна сдачи, лимит попыток, оценка после дедлайна), с базой данных и внешним сервисом проверки. Хранилище в течение семестра меняется: сначала в памяти, потом SQLAlchemy.

**Рассмотренные варианты.**

| Паттерн | Почему подходит или нет |
|---|---|
| MVC / MVP / MVVM | Паттерны для разделения UI и логики. У сервиса нет представления, кроме JSON, роль View/ViewModel выполняют pydantic-схемы. Не выбран |
| Layered Architecture | Простое разделение на слои, но слой данных оказывается «внизу», и бизнес-логика зависит от ORM |
| Hexagonal (порты и адаптеры) | Ядро общается с миром через интерфейсы, адаптеры (HTTP, БД, HTTP-клиент) заменяемы |
| Clean Architecture | То же правило зависимостей, плюс явное разделение на сущности и use case'ы |

**Решение.** Слои `domain` → `application` → `infrastructure` / `web`, зависимости направлены только внутрь (Clean / Hexagonal):

- `domain` — dataclass-сущности и их правила (`Assignment.is_open`, `Submission.finish_check`), ошибки без HTTP-кодов;
- `application` — use case'ы (`CourseService`, `SubmissionService`, ...) и порты: `Protocol` для репозиториев и шлюза проверки, `ABC` для Unit of Work;
- `infrastructure` — адаптеры: хранилище в памяти, SQLAlchemy, HTTP-клиент к code-coordinator;
- `web` — FastAPI: роуты, pydantic-схемы, JWT, middleware, перевод ошибок в HTTP.

**Последствия.** Use case'ы тестируются без FastAPI и без БД на хранилище в памяти (`tests/unit`). Замена хранилища не трогает use case'ы. Плата — маппинг ORM ↔ домен в репозиториях и DTO (`NewCourse`, `CourseChanges`) между web и application.

### ADR-002. Unit of Work и граница транзакции

Одна бизнес-операция — один `async with uow:`. Успешный выход фиксирует транзакцию, исключение откатывает (Template Method в `UnitOfWork.__aexit__`). Ошибки БД переводятся в ошибки домена: `StaleDataError` и `IntegrityError` → `ConflictError` → HTTP 409. Сущности с версией (`courses`, `assignments`, `submissions`, `reviews`) защищены оптимистичной блокировкой через `version_id_col`.

### ADR-003. Transactional Outbox и Inbox

Сдача и событие `submission.created` записываются в одной транзакции. Фоновый relay (`OutboxProcessor`) читает события, вызывает code-coordinator и повторяет доставку с экспоненциальной задержкой. После `OUTBOX__MAX_ATTEMPTS` неудач сдача получает статус `FAILED`. Доставка at-least-once, поэтому code-coordinator получает `Idempotency-Key` = id события. Входящие вебхуки дедуплицируются по `event_id` в таблице `inbox_events`, которая пишется в той же транзакции, что и результат проверки.

### ADR-004. Идемпотентность POST

Каждый `POST` требует заголовок `Idempotency-Key` (UUID). `IdempotencyMiddleware` хранит успешный ответ по ключу (токен + путь + ключ) и возвращает его при повторе с заголовком `Idempotent-Replayed: true`. Тот же ключ с другим телом даёт 422 `IDEMPOTENCY_KEY_REUSED`. Одновременные дубликаты ждут друг друга на `asyncio.Lock` ключа. Хранилище в памяти процесса — решение рассчитано на запуск с `--workers 1`, для нескольких воркеров его нужно перенести в общую базу или Redis.

### GoF-паттерны

| Паттерн | Где |
|---|---|
| Template Method | `UnitOfWork.__aexit__`: алгоритм commit/rollback фиксирован, шаги реализуют наследники |
| Repository (Fowler) + Unit of Work | `application/ports.py`, `infrastructure/memory`, `infrastructure/db` |
| Adapter | `SqlCourseRepository` и др. адаптируют SQLAlchemy к портам; `CodeCoordinatorClient` — HTTP к `CodeCheckerGateway` |
| Facade | `ResilientHttpClient` прячет timeout, retry, circuit breaker и bulkhead за одним `request()` |
| State | `CircuitBreaker` (closed / open / half-open) и переходы статуса сдачи |
| Strategy | `RetryPolicy`, `Clock`: поведение передаётся параметром и подменяется в тестах |
| Factory Method | `create_app`, `build_code_coordinator`, `page_query` |
| Singleton | `get_settings()` через `lru_cache` |
| Chain of Responsibility | Цепочка ASGI-middleware и обработчиков исключений |

### Принципы

- **SOLID.** Use case зависит от абстракций (DIP); две реализации UoW взаимозаменяемы (LSP); у каждого класса одна причина меняться (SRP): правила доступа — `access.py`, HTTP-устойчивость — `http.py`, перевод ошибок — `web/errors.py`.
- **GRASP.** Information Expert: окно сдачи проверяет `Assignment`, переходы статусов — `Submission`. Controller: роуты только переводят HTTP в вызов use case.
- **DRY / KISS / YAGNI.** Общие проверки доступа в одном модуле; хранилище в памяти — простые словари под одной блокировкой; `plagiarism-service` и пользователи не реализованы, пока они не нужны.

## Интеграции

| Сервис | Направление | Вызовы |
|---|---|---|
| code-coordinator | course-service → code-coordinator | `POST /api/v1/checks` — запустить проверку сдачи |
| code-coordinator | code-coordinator → course-service | `POST /api/v1/webhooks/code-coordinator` — результат проверки |
| plagiarism-service | запланирован | будет вызываться тем же relay после успешной проверки |

Политики для code-coordinator (все значения — переменные `CODE_COORDINATOR__*`):

| Паттерн | Правило |
|---|---|
| Timeout | 1 с на соединение, 3 с на запрос целиком, включая чтение тела |
| Retry | до 3 попыток при сетевых ошибках, таймаутах, 5xx и 429; экспоненциальная задержка 0.2 → 2 с со случайным разбросом; 4xx не повторяются; POST повторяется только с `Idempotency-Key` |
| Circuit Breaker | после 5 подряд неудач цепь размыкается на 30 с, затем пропускается один пробный запрос |
| Bulkhead | не больше 10 одновременных вызовов, ожидание свободного места до 1 с |

Ответы code-coordinator переводятся в понятия домена на границе (ACL): `external_id` → id сдачи, `result: passed/failed` → `COMPLETED`, `result: error` → `FAILED`, ошибки транспорта → `ExternalServiceError`.

Вебхук защищён:

- **от подмены** — HMAC-SHA256 подпись `X-Signature` от `timestamp + "." + body` с общим секретом `WEBHOOK__SECRET`, сравнение через `hmac.compare_digest`;
- **от повторов** — `X-Signature-Timestamp` не старше `WEBHOOK__TOLERANCE_SECONDS` и дедупликация по `event_id`;
- **от потерь** — сервис отвечает 2xx только после коммита; при 5xx и сетевых ошибках отправитель повторяет доставку.
