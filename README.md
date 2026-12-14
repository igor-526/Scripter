# Scripter

Самостоятельно размещаемый backend для ручного асинхронного запуска Python-скриптов
на личном сервере или компьютере. Это не многопользовательский сервис.
UI пока нет; инструкции описывают только HTTP API и консоль. Авторизация и
frontend в текущую реализацию не входят; периодический диспетчер запусков — да.

## Архитектура и границы

- `services/backend/src/api` — FastAPI: каталог, постановка запуска, чтение результата;
  `/health` в `main.py` проверяет только доступность HTTP приложения.
- `core` — DTO, исключения, сервис каталога и протоколы `ScriptDispatcher` /
  `ScriptRunReader`; `depends` связывает сервисы с адаптерами `utils`.
- API → Celery broker → отдельный worker → `BaseScript.run()`; результат и UTC
  времена хранятся в Redis (TTL 24 часа). HTTP 202 не означает выполнения.
- PostgreSQL хранит каталог файлов, UUID, версии и хеш снимка; схема управляется
  Alembic. Запуск принимает UUID каталога, результат — прежние имя файла и UUID
  задачи. История запусков и расписания хранятся в PostgreSQL; legacy GET результата читает Redis. Неизвестный UUID задачи на старом маршруте остаётся PENDING.
- `src/scripts/base_script.py` — коробочная абстракция; остальные скрипты —
  локальное пользовательское расширение. Сервисы, модели и repositories — точки
  развития, не обещание уже реализованных бизнес-функций. Sentry опционален.

Обработанные HTTP-ошибки 400/404/500 содержат только строковый `detail`.
Неожиданный сбой — 500 «На сервере произошла ошибка» без traceback при любом
`DEBUG`. Успех — 200/202 без обёртки.
Ошибки сети или внешнего reverse proxy не являются ответами backend.

## Запуск

Нужны Docker с Compose v2; для локальной разработки — Python 3.14 и uv.
Из корня подготовьте `.docker-compose/.env` по безопасному
`.docker-compose/.env.example` и локальный `services/backend/.env` с настройками
из [backend README](services/backend/README.md). Не публикуйте секреты.
Внешняя сеть `scripter_network` должна существовать:

```sh
docker network inspect scripter_network >/dev/null 2>&1 || docker network create scripter_network
make infra
make build
docker compose -p scripter-backend -f .docker-compose/docker-compose.backend.yml --env-file services/backend/.env run --rm backend-migration
make be
```

В уже работающей тестовой среде повторно поднимать окружение не нужно.
Фактический API адрес определяйте через `compose port`, не фиксируйте 8010:
[smoke и адреса](docs/instructions/smoke.md). После изменения пользовательского
скрипта перезапустите worker: `make be-worker-restart`.

## Разработка и инструкции

- [Backend: настройки, локальный запуск, тесты](services/backend/README.md).
- API: [каталог](docs/instructions/api-list-scripts.md),
  [запуск](docs/instructions/api-run-script.md),
  [результат](docs/instructions/api-script-result.md),
  [health](docs/instructions/api-health.md).
- [Написание скриптов](docs/instructions/scripts.md),
  [все команды обоих Makefile](docs/instructions/makefile.md),
  [консольный smoke](docs/instructions/smoke.md).
- [Агентный процесс и CLI discovery](docs/instructions/agents.md),
  [вход для агентов](AGENTS.md), [изменения](docs/CHANGELOG.md).

`make test` предназначен для изолированных unit/in-process API тестов без Docker,
БД, Redis, worker, сети и реальных `.env`. Обязательный порог — >=90%
строк всего `src`, без исключения исходников ради процента. Smoke и infrastructure
проверки выполняются отдельно. После реализации обязательны последовательно
`make format`, `make lint`, `make test` в согласованном scope. `make format`
**изменяет** файлы: сравните diff и контрольные суммы пользовательских
gitignored scripts до/после. Изменения вне scope передайте владельцу;
не откатывайте чужие правки и не пропускайте форматирование. Read-only
проверка дополняет, а не заменяет обязательный format.

`docs/tasks` — постановки; `openspec/changes` — согласуемые изменения;
`openspec/specs` — основная спецификация; `docs/briefs/<имя задачи>.md` — факты
по ролям. README и инструкции обновляются вместе с изменением контракта.
PASS gate — готовность, не разрешение закрыть change или выпустить релиз.

### Диспетчер запусков

Compose-сервис `backend-beat` публикует задачу `run-dispatcher` по crontab
`CELERY_RUN_DISPATCHER_MINUTE` (UTC, по умолчанию каждую минуту). Worker
переиндексирует каталог, резервирует совпавшие слоты и публикует tracked-задачи.
Миграция `20261214_0003` должна быть применена до включения Beat/API с новыми
производителями. API расписаний и истории: `docs/instructions/api-schedules.md`,
`docs/instructions/api-run-history.md`.
