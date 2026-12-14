# Бриф: 004_run_worker

## Общий контекст — владелец router
- Задача: `docs/tasks/004_run_worker.md`; change: `004-run-worker`.
- Область: периодический диспетчер, расписания скриптов и история запусков.
- Исходный HEAD: `5b37a851eba1ce663e26b71424bcf247ce356a3b`; `git status`: только `?? docs/tasks/004_run_worker.md`, staged/unstaged diff пуст.
- SHA-256: `Makefile` — `0adf800227b70d7fb8cf25dfc37e7c94d9344274eb5c412dce1bfebaa8dbe990`; `services/backend/Makefile` — `e5ad664251641a5a76d3a1308b875d399d89705e7f67bbd37fa4d8cb67cee594`.
- SHA-256: `services/backend/.env` — `8784ba44cfcc8ad8aaa0067844f67eacde684172d947118072690541e242082f`; `docs/tasks/004_run_worker.md` — `942cbf643c0472eeb4cdf8899d0d1b3d3ca332e82fb0498cf49c336ab193cdb9`.
- Окружение: checkout `/srv/scripter`, дата сессии 14.12.2026; адреса smoke обнаруживаются динамически.
- Makefile, исходная задача и пользовательские скрипты не меняются. PASS не закрывает change и не разрешает релиз.

## Router
### Проход 1 — 14.12.2026
- Маршрут: planner → backend → quality_gate. Передача planner: change и секция Planner; реализация и финализация вне scope.
- Planner сообщил, что строгая валидация change прошла, вопросов нет. Backend запущен сразу по handoff; общий `make format` согласован без параллельных правок продукта. Далее — независимый quality_gate.
- Первый spawn backend (Pascal) завершился ошибкой инфраструктуры 503 до handoff; частичные файлы продукта уже появились в дереве. Повторный spawn backend с поручением продолжить от текущего состояния без отката.
- Backend (Faraday) вернул handoff: format/lint/test 0, coverage 93.83%, PostgreSQL schema/гонки подтверждены с host; console smoke заблокирован сетью API→DB/Redis и отсутствием restart worker/beat. Независимый quality_gate запущен. Чужие артефакты `005_main_frontend*` не в scope.
- Quality_gate (Hubble) проход 1: **не PASS**. Unit/контракт/OpenSpec/PostgreSQL schema+гонки подтверждены независимо; console smoke/Beat — блокер сети контейнеров (TCP timeout API/worker ↔ db/redis на `scripter_network`) и отсутствия beat / старого процесса worker. Владелец инфры — router.
- Восстановление runtime: down backend+infra без `-v`, recreate внешней сети `scripter_network`, up infra затем backend (включая `backend-beat`), проверка TCP и повторный quality_gate.
- После recreate: TCP API→db/redis OK; `/health` 200, `/scripts` 200 (3); worker healthy с `run-dispatcher`/`scripts.run_tracked_script`/`scripts.run_script`; `backend-beat` Up. Повторный quality_gate запущен.
- Quality_gate проход 2: **PASS**. Unit/format/lint/test/coverage, OpenSpec, PostgreSQL schema+гонки и console smoke (manual + Beat scheduled + cooldown) подтверждены. Change готов к отдельной команде завершения; sync/archive/commit/release не выполнялись.
- Completion по команде пользователя: финальная sync delta→main specs (validate --specs 0), archive `openspec/changes/archive/2026-12-14-004-run-worker` (`openspec archive -y --skip-specs`). Коммит только файлов 004; артефакты `005_main_frontend*` и CORS/frontend правки вне коммита. Без выпуска/tag/push.

## Planner
### Проход 1 — 14.12.2026
- Исходный HEAD: `5b37a851eba1ce663e26b71424bcf247ce356a3b`; до правок были только untracked исходная задача и этот brief, staged/unstaged изменений не было. Хеши задачи, обоих Makefile и `services/backend/.env` совпали с Router; `.docker-compose/.env` до/после — `b74042855d952e60ecf2c82a5ec62f34273bc6ef28014825270997f53e4749fc`, агрегат файлов каталога (без `__pycache__`) — `aa5a8a7b9f7136ca938c3098d967306206d01c89b915f4150eee4d38a1ab55b1`. Содержимое `.env` не считывалось.
- Факты baseline: `api/scripts.py` публикует прежнюю задачу только по имени после сверки каталога; legacy GET проверяет доступность файла и читает Redis, PENDING не подтверждает существование. `ScriptCatalog` использует singleton lock и короткую транзакцию сверки. В Compose есть API, prefork worker и migration job; Beat нет. Последняя ревизия каталога — `20261214_0002`.
- Артефакты: `openspec/changes/004-run-worker/{proposal,design,tasks}.md` и пять `specs/*/spec.md` в этом change: `script-scheduling`, `script-execution`, `script-catalog`, `runtime`, `project-documentation`. Основные specs не менялись. Решения: UTC-слот/AND внутри правила, OR между правилами; cooldown от последнего `started_at` любого источника, повторная проверка перед плановым стартом; уникальный слот и условный claim; retry плановой публикации с тем же UUID; старый HTTP/Redis-контракт и очередь legacy сообщений остаются.
- Проверка: `openspec list --json` → 0, локальный root и отсутствие активного change до создания; `openspec new change 004-run-worker` → 0. Первый `openspec validate 004-run-worker --strict` → 1 (четыре переименованных заголовка сценариев baseline), заголовки сохранены; повтор → 0. `openspec status --change 004-run-worker --json` → 0, `isPlanningComplete: true`, четыре артефакта `done`; `openspec show 004-run-worker --json --deltas-only` → 0, 13 дельт в пяти capabilities. Unit, PostgreSQL integration и smoke не запускались: это проверки реализации, а не результат planning.
- Handoff backend через router, без запроса нового согласия: входы — исходная задача, секция Planner, proposal/design/tasks/deltas и baseline `openspec/specs`. Порядок `tasks.md`: миграция и транзакционные примитивы → совместимый manual/worker/history → CRUD/dispatcher/Beat → проверки и передача gate.
- Write scope backend: `services/backend/src/**` кроме `services/backend/src/scripts/**`, `services/backend/tests/**`, существующий `.docker-compose/docker-compose.backend.yml`, `README.md`, `services/backend/README.md`, затронутые API/эксплуатационные инструкции под `docs/instructions/`, верхнее «Не выпущено» в `docs/CHANGELOG.md`, чекбоксы `openspec/changes/004-run-worker/tasks.md` и секция Backend этого brief. Не менять исходную задачу, `.env`, оба Makefile, пользовательские скрипты или main specs; требования возвращать через router к Planner.
- Критерии передачи gate: `make lint` и `make test` (unit/in-process без сети и сервисов, покрытие всего `src` ≥90%); отдельно реальный PostgreSQL upgrade/downgrade и два соединения для проверки reserve/claim и видимости ручного старта. Консольный smoke с динамическими адресами: legacy 202/200/PENDING и ошибки; manual и реальный scheduled из Beat до терминальной записи, CRUD, две попытки одного слота и следующий совпадающий слот внутри cooldown. Для выбранного скрипта исключить посторонние правила, дождаться окончания паузы после manual до первой плановой резервации; менять только своё тестовое правило, не файл. Команды, exit codes, результаты и возможные ошибки окружения — в секцию Backend, затем независимый quality_gate.
- Блокеров planning нет. Остаточный риск ограничен документированными окнами `queued`/`running` при гибели процесса или потере брокерной доставки; автоматического повтора уже начатого исполнения нет. Sync/archive/commit/release не выполнялись и не входят в handoff.

## Backend
### Проход 1 — 14.12.2026
- Продолжение после сбоя предыдущего агента (503). Исходный dirty diff сохранён и доведён: модели/миграция `20261214_0003`, `ScriptRuns`, tracked Celery `scripts.run_tracked_script`, `run-dispatcher`, CRUD schedules + run-history, Beat в compose, настройки `CELERY_RUN_DISPATCHER_MINUTE`.
- Write scope: `services/backend/src/**` (кроме `src/scripts/**`), `services/backend/tests/**`, `.docker-compose/docker-compose.backend.yml`, README, `docs/instructions/*`, `docs/CHANGELOG.md` «Не выпущено», `openspec/changes/004-run-worker/tasks.md`, эта секция.
- Файлы (ключевые): `models/runs.py`, `migration/versions/20261214_0003_script_runs.py`, `repositories/script_runs.py`, `tasks/script_runs.py`, `api/scripts.py`, `core/schemas/api/runs.py`, `utils/celery_app.py`, `utils/script_dispatcher.py`, `settings.py`, `depends/services.py`, docs `api-schedules.md` / `api-run-history.md` (+ правки run/result/smoke), тесты `tests/test_script_runs.py` и обновления API/execution.
- Команды (exit codes):
  - `make format` → 0
  - `make lint` → 0
  - `make test` → 0; 142 passed, 1 deselected; coverage всего `src` **93.83%** (≥90%)
  - SHA-256 неизменны: Makefile `0adf800227b70d7fb8cf25dfc37e7c94d9344274eb5c412dce1bfebaa8dbe990`; `services/backend/Makefile` `e5ad664251641a5a76d3a1308b875d399d89705e7f67bbd37fa4d8cb67cee594`; `.env` `8784ba44cfcc8ad8aaa0067844f67eacde684172d947118072690541e242082f`; задача `942cbf643c0472eeb4cdf8899d0d1b3d3ca332e82fb0498cf49c336ab193cdb9`. Контрольные суммы `src/scripts/*.py` до/после format совпали.
- PostgreSQL (host `127.0.0.1:5463`, без вывода секретов):
  - `alembic upgrade head` → 0; current `20261214_0003`
  - offline SQL unit: upgrade/downgrade fragments для `script_schedules`/`script_runs` (в `make test`)
  - real downgrade `20261214_0003→20261214_0002` → 0 и upgrade head → 0; UUID каталога `11111111-1111-1111-1111-111111111111` сохранён
  - proof reserve/claim двумя конкурентными вызовами + видимость manual после commit: `PG_RACE_PROOF=PASS` (reserve_winners=1, claim_winners=1, manual_visible_status=queued), exit 0
  - `pytest -m infrastructure` skip из‑за `conftest` (`patch.dict(..., clear=True)` + mock `create_async_engine`); доказательство гонок — отдельный host-скрипт, не `make test`
- Smoke: **блокер окружения, не PASS**
  - `GET /health` → 200 (`http://127.0.0.1:8010`)
  - `GET /scripts` timeout; в логах API `TimeoutError` к PostgreSQL (`asyncpg` connect) → `Script catalog synchronization failed`
  - `backend-worker` unhealthy: health/broker timeout к Redis; в старом процессе зарегистрирован только `scripts.run_script` (без tracked/dispatcher) — нужен согласованный restart worker после обновления кода
  - `backend-beat` в compose добавлен, контейнер не запущен
  - docker `compose run backend-migration` зависал на connect из контейнерной сети; host-side alembic к published port успешен
- Риски: окна `queued`/`running` при гибели процесса/потере брокерной доставки без авто-retry исполнения; smoke/Beat требуют восстановления сети API→DB и Redis + restart worker/beat.
- Handoff router → quality_gate: реализация и unit-доказательства готовы; PostgreSQL schema/гонки подтверждены с host; console smoke не подтверждён из‑за сетевых блокеров runtime. Sync/archive/commit/release не выполнялись.

## Quality_gate

### Проход 1 — 14.12.2026 14:17 MSK
- Независимая сверка change `004-run-worker` с diff/реализацией: маршруты schedules/run-history, tracked Celery, `run-dispatcher`/Beat в compose, миграция `20261214_0003`, docs/CHANGELOG «Не выпущено» — соответствуют proposal/design/tasks. Чужие untracked `005_main_frontend*` не трогались. Sync/archive/commit/release не выполнялись.
- Baseline (совпало с Router): HEAD `5b37a851eba1ce663e26b71424bcf247ce356a3b`; SHA-256 Makefile `0adf800227b70d7fb8cf25dfc37e7c94d9344274eb5c412dce1bfebaa8dbe990`; `services/backend/Makefile` `e5ad664251641a5a76d3a1308b875d399d89705e7f67bbd37fa4d8cb67cee594`; `services/backend/.env` `8784ba44cfcc8ad8aaa0067844f67eacde684172d947118072690541e242082f`; задача `942cbf643c0472eeb4cdf8899d0d1b3d3ca332e82fb0498cf49c336ab193cdb9`; `src/scripts/*.py` без изменений по хешам.
- Контракт/OpenAPI (код + unit): обработчики 400/404/500 со строковым `detail`; `RequestValidationError` → 400; OpenAPI без 422 (`test_openapi_only_documents_supported_errors`); legacy GET PENDING неизвестного UUID → 200 без 404. `openspec validate 004-run-worker --strict` → 0.
- Команды (exit codes):
  - read-only format: `uv run ruff check .` → 0; `uv run ruff format --check .` → 0 («66 files already formatted»); `scripts/check-format-excludes.sh` → 0
  - `make lint` → 0 (mypy 69 files, flake8)
  - `make test` → 0; 142 passed, 1 deselected; coverage всего `src` **93.83%** (≥90%), без omit ради процента; marker `not infrastructure`
- PostgreSQL host `127.0.0.1:5463` (без вывода секретов):
  - `alembic -c src/alembic.ini current` → 0, `20261214_0003 (head)`
  - downgrade `20261214_0003→20261214_0002` → 0; upgrade head → 0; UUID каталога `11111111-1111-1111-1111-111111111111` сохранён; таблицы `script_schedules`/`script_runs` снимаются и возвращаются
  - независимый proof reserve/claim/manual: `PG_RACE_PROOF=PASS` (reserve_winners=1, claim_winners=1, manual_visible_status=queued), exit 0
  - `pytest -m infrastructure` → skip (conftest `clear=True` + mock `create_async_engine`); доказательство гонок — host-скрипт, не `make test`
- Console smoke / Beat — **блокер окружения, не PASS**:
  - `GET /health` → 200 (`http://127.0.0.1:8010`)
  - `GET /scripts` → timeout (HTTP 000); в API `TimeoutError` asyncpg → `Script catalog synchronization failed`
  - из контейнера API TCP timeout к `scripter-db:5432` и `redis:6379` (DNS/алиасы на одной `scripter_network`, connect не проходит)
  - `backend-worker` unhealthy: health broker timeout к Redis; в старом процессе только `scripts.run_script` (без tracked/dispatcher) — нужен согласованный restart после обновления кода
  - `backend-beat` в compose есть, контейнер не запущен; критерии Beat/dispatcher/cooldown из change не наблюдались
- Секреты в brief/командах не печатались. Продуктовых дефектов по unit/контракту/схеме/гонкам не зафиксировано; **PASS запрещён** без успешного console smoke с завершением worker и delta Beat.

### Решение
**Не принято** к команде завершения. Требуется восстановление runtime (сеть API→PostgreSQL/Redis, запуск/restart worker с новым кодом и beat), затем повторный независимый quality_gate и полный console smoke по `docs/instructions/smoke.md` + delta change.

### Дефекты / блокеры
1. **Файл/команда:** `curl $BASE_URL/scripts` / TCP из `scripter-backend-service` к `scripter-db:5432`. **Наблюдаемое:** timeout, catalog sync failed. **Ожидаемое:** HTTP 200 каталог. **Владелец:** router (восстановление сети/инфры). **Проверка:** TCP OK из API-контейнера + `GET /scripts` 200.
2. **Файл/команда:** health `scripter-backend-worker` / broker Redis. **Наблюдаемое:** unhealthy, Timeout connecting to server; Redis без published host-port, из API/worker timeout к `redis:6379`. **Ожидаемое:** worker healthy, broker доступен. **Владелец:** router. **Проверка:** health worker OK + publish/consume.
3. **Файл/команда:** compose `backend-beat` / процесс worker. **Наблюдаемое:** beat не запущен; worker без `scripts.run_tracked_script`/`run-dispatcher`. **Ожидаемое:** beat публикует `run-dispatcher`, worker исполняет tracked tasks; smoke manual+scheduled до терминального статуса. **Владелец:** router (согласованный restart/up); backend — только если после инфры всплывут дефекты продукта. **Проверка:** полный console smoke + единственность слота/cooldown через API/БД.

### Проход 2 — 14.12.2026 14:26 MSK
- Независимый повтор после восстановления runtime router (сеть без wipe volumes; infra+backend+beat). Чужой отчёт прохода 1 не принимался как доказательство. `005_main_frontend*` не трогались. Sync/archive/commit/release не выполнялись. Продукт не чинился.
- Baseline: HEAD `5b37a851eba1ce663e26b71424bcf247ce356a3b`; SHA-256 Makefile `0adf800227b70d7fb8cf25dfc37e7c94d9344274eb5c412dce1bfebaa8dbe990`; `services/backend/Makefile` `e5ad664251641a5a76d3a1308b875d399d89705e7f67bbd37fa4d8cb67cee594`; `services/backend/.env` `8784ba44cfcc8ad8aaa0067844f67eacde684172d947118072690541e242082f`; задача `942cbf643c0472eeb4cdf8899d0d1b3d3ca332e82fb0498cf49c336ab193cdb9`; `src/scripts/*.py` без изменений по хешам (совпало с проходом 1).
- Runtime (собственное наблюдение): `backend-service`/`backend-worker` healthy; `backend-beat` Up; Redis/DB Up; published API `0.0.0.0:8010` → `BASE_URL=http://127.0.0.1:8010` (compose port). Celery registered: `run-dispatcher`, `scripts.run_script`, `scripts.run_tracked_script`.
- Контракт/OpenAPI: live OpenAPI без `422`; negatives 400/404 со строковым `detail`; legacy GET неизвестного UUID → 200 PENDING-поля. `openspec validate 004-run-worker --strict` → 0.
- Команды (exit codes):
  - read-only format (`services/backend`): `uv run ruff check .` → 0; `uv run ruff format --check .` → 0 («66 files already formatted»); `bash scripts/check-format-excludes.sh` → 0
  - `make lint` → 0 (mypy 69 files, flake8)
  - `make test` → 0; 142 passed, 1 deselected; coverage всего `src` **93.83%** (≥90%), marker `not infrastructure`
- PostgreSQL `127.0.0.1:5463` / контейнерный alembic (без вывода секретов):
  - current / psql `alembic_version` → `20261214_0003 (head)`
  - round-trip из `backend-service`: downgrade `20261214_0003→20261214_0002` → 0 (таблицы `script_schedules`/`script_runs` сняты); upgrade head → 0 (таблицы вернулись); UUID каталога `11111111-1111-1111-1111-111111111111` сохранён
  - независимый host proof `/tmp/pg_race_proof.py` (`PYTHONPATH=src`): `PG_RACE_PROOF=PASS` (reserve_winners=1, claim_winners=1, manual_visible_status=queued) → 0
  - host-side `alembic` к published port периодически давал `ConnectionError: unexpected connection_lost()`; доказательство схемы — контейнерный alembic + psql, не host CLI
- Console smoke (`docs/instructions/smoke.md` + delta 004):
  - `GET /health` → 200; `GET /scripts` → 200 (3 активных)
  - negatives: POST по имени/`not-a-uuid`/невалидный UUID → 400; unknown script UUID → 404; `not-present.py` → 400; random UUID legacy GET → 200
  - manual `script_1.py` (`9d18ff49-…`): POST `/run` → 202 `adc28a74-…` → legacy GET до `finished_at` → 200; `GET .../run-history/{task_id}` → 200, тот же UUID, `trigger=manual`, `status=success`
  - временное правило на `script_2.py`: POST schedules minutes `[24,25,26]`, cooldown `2` → 201 `4cdc024c-…`
  - реальный Beat tick 11:24:07Z → scheduled `2b52dd61-…` `scheduled_for=2026-12-14T11:24:00Z` → `success` с итогом (worker `scripts.run_tracked_script`)
  - слот/cooldown: после старта 11:24:07Z ticks Beat 11:25:05Z и 11:26:02Z (`run-dispatcher` succeeded) **без** нового планового `started_at`; в API/БД одна scheduled-строка на слот 11:24; SLOT25 пуст
  - DELETE своего правила → 204; GET schedules → `[]` 200
- Вердикт: **PASS**. Блокеров прохода 1 (сеть/DB/Redis/beat) в этом проходе не воспроизведено. Handoff → router.
