# Бриф: 002_http_errors

## Общий контекст — владелец router

Задача `docs/tasks/002_http_errors.md`, change `002-http-errors`.
Контракт HTTP-ошибок уточнён пользователем; другие решения `001-init` сохраняются.
Оба Makefile и исходные правки вне области задачи защищены.

## Router

### Проход 1 — 2026-12-14

Planner подготовил изменение, backend реализовал и проверил его.
Независимый gate подтвердил HTTP-контракт, тесты и smoke, но вернул вопрос
области документации: корневой README тоже содержал старый контракт. Передано
planner для явного уточнения области, затем — повторный gate.

Повторный gate — **PASS**: уточнение принято, продукт не менялся между
проверками, все 5 задач выполнены. Change остаётся открытым. Архивирование,
синхронизация основных спецификаций и коммиты не выполнялись.

### Синхронизация и архив — 14 декабря 2026

По прямой команде пользователя дельты применены после `001-init`, change
перенесён в `openspec/changes/archive/2026-12-14-002-http-errors/` (5/5 задач).
Итоговый `openspec validate --specs --strict --no-interactive`: 6 прошли,
0 ошибок; `openspec list --json`: активных changes нет. Сохранён актуальный
контракт 400/404 и безопасный 500 с единственным `detail` для обработанных
ошибок. Коммит, тег и выпуск не выполнялись.

## Planner
### Проход 1 — 2026-12-14
- Вход: `docs/tasks/002_http_errors.md`, change `002-http-errors`; реализацию не начинали. Текущая граница переписывает ответы и маскирует неожиданные исключения под 400; `DEBUG` по умолчанию true.
- Baseline: HEAD `b07d6457291b017d4bdac862981faf461e986863`; исходный `git status --porcelain=v1 -uall`: 90 строк, SHA-256 вывода `c7346d7f007f9613ff25b01db97cdc6ab49c95d7576298d31d78f85cee894877`.
- Защищены `Makefile` (`0adf800227b70d7fb8cf25dfc37e7c94d9344274eb5c412dce1bfebaa8dbe990`) и `services/backend/Makefile` (`e5ad664251641a5a76d3a1308b875d399d89705e7f67bbd37fa4d8cb67cee594`).
- `openspec validate 001-init --strict` до правок: exit 0. Backend-тесты и smoke в planning не запускались. По сообщению пользователя API healthy, worker unhealthy до задачи; это не результат проверки planner.
- Handoff router → backend: использовать proposal/design/deltas/tasks 002, затем передать gate. Приоритет 002 только по контракту ошибок; оба change оставить открытыми. Smoke только API, неожиданный 500 только изолированным тестом. В этом проходе продукт и субагенты не запускаются.

### Проход 2 — 2026-12-14
- По замечанию gate и решению пользователя в 1.3 явно включена точечная синхронизация HTTP-контракта в обоих README: корневой тоже описывал старый контракт 001. Пункт остаётся выполненным; README и продукт в этом проходе не менялись.
- `openspec validate 002-http-errors --strict` — exit 0. Handoff router → quality_gate: повторно сверить область правки README; остальные критерии без изменений.

## Backend
### Проход 1 — 2026-12-14
- Реализованы прямые обработчики в `services/backend/src/main.py`: 400/404 передают `str(exc)`, validation/405/routing 404 нормализованы, остальные framework-статусы и готовые ответы не меняются. Стандартный обработчик `Exception` возвращает 500 `{"detail":"На сервере произошла ошибка"}`; публичный ASGI debug выключен, серверное логирование не перехватывается.
- Удалены `ErrorBoundary`/`http_errors.py`, `ErrorDto` и raw/public split. Известные ошибки Celery/скриптов получают безопасный текст на месте `raise`. OpenAPI описывает строковый `detail` для 400/404/500; существующий override убирает автоответ 422 без пустой записи в `responses`. Актуализированы README, API/smoke-инструкции, «Не выпущено» и критерий HTTP в `project-pipeline`.
- Финальные `make format`, `make lint`, `make test` — exit 0: 95 тестов, 91,87% всего `src`, порог 90% пройден. Первый lint (exit 2) выявил тип тестовой переменной, исправлено. Тесты создают приложение с `DEBUG=false` и `DEBUG=true` из env и подтверждают одинаковый JSON 500 без текста исключения и traceback; 200/202/PENDING сохранены.
- `openspec validate 002-http-errors --strict`, `openspec validate 001-init --strict`, `git diff --check` — exit 0. HEAD остался `b07d6457291b017d4bdac862981faf461e986863`; исходный SHA-256 `git status --porcelain=v1 -uall` в начале этого прохода — `c98c0af7469a226292f69861e49cfb47d786e7931168505e5df271421b1a1aca`. Сравнение tracked diff и untracked хешей вне scope, SHA-256 обоих Makefile и контрольные суммы gitignored пользовательских скриптов — без изменений; `001-init`, main specs и история не редактировались.
- Scoped live smoke, 14 декабря 2026, около 10:53 MSK: `docker compose … ps` / `port backend-service 8000` (exit 0) показали healthy API на `127.0.0.1:8010` через опубликованный порт и ранее нездоровый worker. `curl` с проверками JSON/HTTP (exit 0): `GET /health` → 200 `{"status":"ok"}`, `GET /route-that-does-not-exist` → 404 `{"detail":"Ресурс не найден"}`, `GET /scripts/script_1.py/runs/not-a-uuid` → 400 `{"detail":"Проверьте параметры запроса"}`. Не провоцировали live 500, не запрашивали Redis, не запускали и не чинили worker.
- Handoff router → quality_gate: backend 1.1–1.3 выполнены; требуется независимая проверка 2.1–2.2. Проверка выполнения задач worker вне scope; архив, коммит и релиз не выполнялись.

## Quality_gate
### Проход 1 — 2026-12-14
- Независимые проверки: `make test` — exit 0, 95 passed, 91,87% всего `src` при пороге 90%. `make lint`, read-only `ruff check .` и `ruff format --check .` через `uv run --no-sync`, `sh scripts/check-format-excludes.sh` — exit 0. Учитываю успешный `make format` из handoff backend; сам записывающий форматтер не запускал.
- `src/main.py` и тесты подтверждают прямые обработчики `ClientError`/`NotFoundError` (400/404 с точным текстом, только строковый `detail`), validation/405 → 400 и routing 404; ручные ответы и другие framework-статусы не переписываются. Одинаковый безопасный JSON 500 при `DEBUG=false/true` проверен только in-process. 200/202/PENDING сохранены; OpenAPI описывает 400/404/500 только со строковым `detail`, без автоответа 422 и `ErrorDto`. `utils/http_errors.py`, `ErrorDto` и raw/public split в продукте отсутствуют.
- `openspec validate 002-http-errors --strict`, `openspec validate 001-init --strict` и `git diff --check` — exit 0. HEAD `b07d6457291b017d4bdac862981faf461e986863`; SHA-256 `git status --porcelain=v1 -uall` до записи секции: `0fb2691554aaa315b6bef5dc580676befd42e07ed63b0e5bc5944f7f446c3f07`. Сверка dirty diff и untracked-хешей со снимками backend показала, что `001-init`, main specs и инфраструктура не изменились. `sha256sum -c --quiet /tmp/scripter-002-scripts.sha` — exit 0; оба Makefile совпадают с brief: `0adf800227b70d7fb8cf25dfc37e7c94d9344274eb5c412dce1bfebaa8dbe990` и `e5ad664251641a5a76d3a1308b875d399d89705e7f67bbd37fa4d8cb67cee594` соответственно.
- Отдельный live smoke 2026-12-14 10:55:22 MSK: `docker compose -p scripter-backend -f .docker-compose/docker-compose.backend.yml --env-file services/backend/.env ps backend-service` и `port backend-service 8000` — exit 0; API healthy, публикация `0.0.0.0:8010`, запросы на `127.0.0.1:8010`. `curl --noproxy '*' --max-time 10` с проверкой HTTP-кода и равенства всего JSON — exit 0: `GET /health` → 200 `{"status":"ok"}`, `GET /quality-gate-002-nonexistent` → 404 `{"detail":"Ресурс не найден"}`, `GET /scripts/script_1.py/runs/not-a-uuid` → 400 `{"detail":"Проверьте параметры запроса"}`. Live 500 не провоцировал; worker и Redis не трогал.
- **Не PASS — возврат router, владелец backend (planner при расширении scope).** По `diff -u /tmp/scripter-002-start-untracked.sha /tmp/scripter-002-gate.dzScVf/untracked-and-scripts` корневой `README.md` отличается от baseline: SHA-256 `c3c051c441e8ef1652dcd24b04f0095e0e25f29e8b3c42c59484fbea0a3e1b62` → `75906f56e139495006720c2e462ae6d94852684c651164d3d368e5ada63129b8`; текущий HTTP-блок начинается на строке 22. Пункт 1.3 разрешает обновление backend README, не корневого. Ожидаю восстановления только правки 002 в корневом README с сохранением dirty baseline либо явного согласования расширения scope, затем повторного gate. Продукт не редактировал; 2.1/2.2 оставлены открытыми.

### Проход 2 — 2026-12-14
- Повторно сверил scope: пункт 1.3 теперь явно включает точечное обновление HTTP-контракта в `README.md` и `services/backend/README.md`; согласование записано в секции Planner. Замечание первого прохода устранено.
- Сравнил `git diff --binary HEAD`, статус и SHA-256 untracked файлов/пользовательских скриптов со снимком первого gate (`cmp`, exit 0 с исключением brief и `tasks.md` из сравнения хешей). Продукт, оба README, Makefile, `001-init` и main specs не изменились; HEAD прежний. `openspec validate 002-http-errors --strict`, `openspec validate 001-init --strict` и `git diff --check` — exit 0.
- **PASS — handoff router.** Отметил 2.1/2.2. Для неизменной реализации приняты независимые результаты первого прохода: 95 тестов, 91,87% покрытия, lint и read-only format, live smoke 200/404/400. Эти проверки не повторял. Change оставлен открытым; архивации, коммита и релиза нет.
