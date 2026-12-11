# FastAPI Template

Пустой шаблон FastAPI с Clean Architecture, PostgreSQL и эндпоинтом проверки состояния.

## Стек

- Python 3.14.6
- FastAPI
- SQLAlchemy Core + asyncpg
- PostgreSQL 17
- Alembic
- Sentry (опционально)

## Архитектура

```text
src/
├── api/             # HTTP-контракты
├── core/            # сущности, схемы, протоколы и бизнес-логика
├── depends/         # сборка зависимостей FastAPI
├── models/          # SQLAlchemy Core tables
├── repositories/    # реализации repository protocols
├── migration/       # Alembic
├── utils/           # База данных и инфраструктурные утилиты
├── main.py
└── settings.py
```

## Запуск в Docker

```bash
cd /srv/scripter
make be
```

Перед запуском настройте `services/backend/.env`, запустите инфраструктуру через `make infra`
и соберите образы через `make be-build`.
API доступен на `http://localhost:8010`, Swagger — на `http://localhost:8010/docs`.
Каталог `services/backend/src` подключён как bind mount. В Docker Compose включён Uvicorn
с `--reload --reload-dir /app/src`: изменения Python-файлов в `src` автоматически
перезапускают приложение без пересборки образа. Команда в Dockerfile остаётся без autoreload.
При изменении зависимостей пересоберите образы через `make be-build` и выполните `make be`.

## Локальная разработка

```bash
cp .env.example .env
uv sync
docker compose up -d db
uv run alembic -c src/alembic.ini upgrade head
uv run uvicorn main:app --app-dir src --reload
```

```bash
make format
make lint
make test
```

## API

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/health` | Healthcheck |

Пакеты `api`, `core`, `depends`, `models` и `repositories` оставлены как точки расширения для новых бизнес-фич.

Sentry включается через `SENTRY_ENABLED=true` и `SENTRY_DSN`. Prometheus в шаблон не входит.
