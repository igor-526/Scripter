# Среда выполнения — текущее состояние

## Purpose
Описать уже реализованную техническую основу, без выдуманного CRUD и планировщика.

## Requirements

### Requirement: HTTP приложение и health
FastAPI приложение SHALL подключать router `/scripts`, читать title из
Settings и возвращать `GET /health` → `200 {"status":"ok"}`.
HTTP-ответы SHALL не раскрывать debug traceback при любом `DEBUG`; обработка
неожиданных исключений описана в спецификации HTTP-ошибок.
Health SHALL быть проверкой HTTP процесса, а не проверкой PostgreSQL/Redis/worker.

#### Scenario: Проверка живости
- **WHEN** запрошен `/health`
- **THEN** возвращается status ok без обращения к инфраструктуре;
  lifespan при завершении приложения освобождает database engine.

### Requirement: Настройки и наблюдаемость
Settings SHALL читать переменные окружения и `.env`, задавать development defaults,
настройки PostgreSQL/Celery и отключённый по умолчанию Sentry. При включённом
Sentry SHALL требоваться DSN и подключаться FastAPI/SQLAlchemy integrations.

#### Scenario: Sentry выключен
- **WHEN** sentry_enabled false
- **THEN** configure_sentry не инициализирует SDK.

#### Scenario: Sentry включен без DSN
- **WHEN** создаются Settings с включённым Sentry и пустым DSN
- **THEN** валидация настроек завершается ошибкой до обслуживания запросов.

### Requirement: Основа хранения
SQLAlchemy SHALL предоставлять async engine с pool_pre_ping и фабрику сессий
без autoflush/expire_on_commit. get_session SHALL коммитить успешный scope,
откатывать при исключении и закрывать сессию. Alembic SHALL поддерживать
offline/online режимы; начальная ревизия не создаёт таблиц.

#### Scenario: Текущая модель данных
- **WHEN** изучается исходная схема приложения
- **THEN** есть общая metadata, Entity с UUID по умолчанию, TimestampMixin с UTC
  created_at и optional updated_at, базовые Pydantic схемы с from_attributes,
  но нет реализованного бизнес-CRUD или таблицы запусков.

### Requirement: Compose разделение
Compose SHALL описывать API, worker и отдельную миграцию в scripter-backend,
PostgreSQL и Redis в scripter-infra, объединённые внешней сетью scripter_network.

#### Scenario: Определение доступного адреса
- **WHEN** нужно обратиться к тестовому API или PostgreSQL с хоста
- **THEN** соответствующий опубликованный порт определяется через compose port;
  текущие значения 8010/5463 не считаются стабильным API контрактом.
