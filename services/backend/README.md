# Backend Scripter

FastAPI API и отдельный Celery worker для пользовательских Python-скриптов.
UI отсутствует. Общая [архитектура и Docker запуск](../../README.md),
[инструкции команд](../../docs/instructions/makefile.md).

## Структура

`api` принимает HTTP; `core/services` проверяет каталог и имя файла;
`core/protocols` отделяет очередь/чтение результатов от бизнес-логики;
`depends` собирает зависимости; `utils` реализует Celery/Redis адаптеры,
загрузчик скриптов, database и Sentry; `tasks` выполняет работу в worker.
`scripts/base_script.py` — контракт расширения, `models`, `repositories`,
`migration` — слой каталога в PostgreSQL. БД не является реестром задач.

## Настройки и запуск

Из `services/backend` выполните `uv sync`. Python: >=3.14,<3.15.
Создайте локальный `.env` по `src/settings.py` (готовый backend `.env.example`
не предполагается). Не копируйте сюда реальные секреты:

| Переменные | Назначение |
|---|---|
| `ENVIRONMENT`, `DEBUG`, `APP_TITLE` | Окружение, debug, заголовок приложения |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB` | Подключение приложения к PostgreSQL |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Redis broker / результаты (раздельные DB 0/1 по умолчанию) |
| `CELERY_TASK_DEFAULT_QUEUE` | Очередь, по умолчанию `scripts` |
| `SENTRY_ENABLED`, `SENTRY_DSN`, `SENTRY_ENVIRONMENT`, `SENTRY_TRACES_SAMPLE_RATE`, `SENTRY_RELEASE` | Необязательный Sentry; при включении нужен DSN |

В Docker используйте внутренние адреса `db:5432` и `redis:6379`. При запуске
на хосте найдите опубликованные порты; Redis в текущем infra Compose не
публикует host порт. Для локального worker нужен отдельно доступный Redis,
не используйте внутреннее Docker DNS имя с хоста. `.docker-compose/.env`
настраивает инфраструктуру (`POSTGRES_NAME` преобразуется в `POSTGRES_DB`
контейнера); backend `.env` — отдельный источник параметров приложения.
Подробности безопасного [подключения к БД](../../docs/instructions/smoke.md).

При доступной инфраструктуре из этой директории:

```sh
uv run alembic -c src/alembic.ini upgrade head
uv run uvicorn main:app --app-dir src --reload
PYTHONPATH=src uv run celery -A utils.celery_app:celery_app worker --loglevel=info --concurrency=2
```

Перед запуском новой версии API примените `upgrade head`: ревизия `20261214_0002`
после `20260710_0001` создаёт пустой каталог и строку состояния с `NULL`-хешем.
Миграция не импортирует скрипты; записи создаёт первый запрос к каталогу или
валидный POST по UUID. Для отката сначала остановите новый API и при необходимости
сделайте backup: `uv run alembic -c src/alembic.ini downgrade 20260710_0001`
удаляет оба объекта и теряет UUID, версии и хеши каталога, но не файлы и не
результаты Celery. Затем запускайте прежний API.

API и worker — разные долгоживущие процессы (последняя команда — в другом
терминале). Для Docker см. [порядок запуска](../../README.md#запуск);
перезапуск worker — `make be-worker-restart`.
Файлы скриптов должны быть доступны обоим процессам по одинаковым именам.

## HTTP контракт

| Операция | Успех | Инструкция |
|---|---|---|
| `GET /health` | 200 `{"status":"ok"}` | [Health](../../docs/instructions/api-health.md) |
| `GET /scripts` | 200 массив метаданных | [Каталог](../../docs/instructions/api-list-scripts.md) |
| `POST /scripts/{script_id}/run` | 202 `ScriptRunOutDto` | [Запуск](../../docs/instructions/api-run-script.md) |
| `GET /scripts/{script_name}/runs/{task_id}` | 200 `ScriptRunOutDto` | [Результат](../../docs/instructions/api-script-result.md) |

В обработанных ошибках одно поле — строковый `detail`. `ClientError` (400) и
`NotFoundError` (404) передают безопасное сообщение из места `raise` без изменений.
Некорректные UUID/метод/скрипт, известные сбои очереди/хранилища результатов и
FAILURE/REVOKED дают 400. Неизвестный или удалённый UUID каталога при запуске
даёт 404 `{"detail":"Скрипт не найден"}`; неизвестный маршрут — 404
`{"detail":"Ресурс не найден"}`.
Неожиданная ошибка — 500 `{"detail":"На сервере произошла ошибка"}`, без
исходного исключения и traceback при любом `DEBUG`. OpenAPI описывает 400/404/500
без автоответа 422. Health не проверяет worker/БД/Redis.

`ScriptRunOutDto`: `task_id`, `script_name` (имя файла с `.py`), `started_at`,
`finished_at`, `result` (JSON mapping). Времена UTC; при постановке оба null,
результат `{}`. Дождитесь `finished_at`: 202 не подтверждает успех выполнения.
Результаты хранятся 24 часа; неизвестный/истёкший UUID имеет PENDING,
200 с null временами и `{}`, не 404 и не доказательство существования задачи.

## Тесты и расширение

После реализации из корня обязательны по порядку `make format`, `make lint`,
`make test`; из backend — одноимённые цели. Выполнение согласуйте с владельцем
write scope, команды не запускают параллельно чужим правкам.
`make test` запускает только unit/in-process API без инфраструктуры и секретов;
обязательный критерий >=90% строк всего `src` задаётся pytest/coverage, не Makefile.
Не повышайте процент через omit исходников. Fake границы заменяют БД/Redis/Celery.
`make test-infra` существует только внутри backend; smoke выполняется отдельно
по [инструкции](../../docs/instructions/smoke.md). Описанный критерий
не является отчётом о прохождении тестов: результаты хранятся в brief.

`make format` изменяет код, `make lint` — mypy/flake8. После format проверьте
diff и контрольные суммы пользовательских gitignored scripts (Git их не покажет):
вне-scope изменения передайте владельцу или согласуйте изоляцию нужных путей,
не откатывайте чужую dirty базу и не пропускайте форматирование.
Дополнительно, без изменения файлов: `uv run ruff check .` и
`uv run ruff format --check .`; они не заменяют обязательный `make format`.

[Новый скрипт](../../docs/instructions/scripts.md) не требует правки API.
`src/scripts/*` игнорируется Git, исключение — `base_*`; демонстрационные
локальные файлы не гарантированы после clone. `seed_mock*.sql` тоже игнорируются.
Для коробочного функционала расширяйте core/протоколы/адаптеры с тестами;
не коммитьте пользовательские скрипты или credentials через `git add -f`.

### Диспетчер запусков

Compose-сервис `backend-beat` публикует задачу `run-dispatcher` по crontab
`CELERY_RUN_DISPATCHER_MINUTE` (UTC, по умолчанию каждую минуту). Worker
переиндексирует каталог, резервирует совпавшие слоты и публикует tracked-задачи.
Миграция `20261214_0003` должна быть применена до включения Beat/API с новыми
производителями. API расписаний и истории: `docs/instructions/api-schedules.md`,
`docs/instructions/api-run-history.md`.

