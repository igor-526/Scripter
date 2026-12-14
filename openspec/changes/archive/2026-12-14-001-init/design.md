## Context

FastAPI включает `/scripts` и `/health`; постановка и чтение Celery отделены
протоколами. В исходной базе AppError может дать 500, специальные классы —
409/503, validation возвращает массив detail, framework ошибки не нормализуются.
Подробный снимок находится в `openspec/specs/**`; ошибки этого снимка не являются
желаемым контрактом. PostgreSQL пока не хранит бизнес-данные запусков.

## Goals / Non-Goals

**Goals:** все ошибки только 400/404; безопасное тело; неизменные 200/202;
unit/in-process без инфраструктуры, >=90% строк всего src; актуальная документация;
переносимый агентный процесс. Согласованные решения не требуют новых уточнений.

**Non-Goals:** frontend, scheduler, auth, новые endpoints, таблица реестра задач,
изменение Makefile, автоматический релиз/коммит/тег/архивирование/закрытие.

## Decisions

### 1. Публичная ошибка

Тело ровно `{"detail":"Понятное безопасное сообщение","error":"ClientError"}`
с HTTP 400 либо `{"detail":"Ресурс не найден","error":"NoFoundError"}` с HTTP 404.
`detail` — непустая строка, `error` — ровно один из двух литералов; никаких
traceback, validation input/ctx, внутренних типов, DSN, токенов, raw exception.
Сообщения по-русски. Успешные DTO не получают обёртку.

| Источник | Публичный код / error | Безопасное сообщение |
|---|---|---|
| Неизвестный маршрут, явный NoFoundError, HTTPException 404 | 404 / NoFoundError | Ресурс не найден |
| Неверный файл или отсутствующий класс | 400 / ClientError | Скрипт недоступен |
| UUID/параметры не прошли валидацию | 400 / ClientError | Проверьте параметры запроса |
| Framework 405/другие HTTP >=400, кроме 404 | 400 / ClientError | Запрос не может быть выполнен |
| Недоступны брокер/хранилище результатов | 400 / ClientError | Сервис выполнения временно недоступен |
| FAILURE/REVOKED | 400 / ClientError | Выполнение скрипта завершилось ошибкой или отменено |
| Результат принадлежит другому скрипту | 400 / ClientError | Запуск не относится к указанному скрипту |
| Неожиданная ошибка, неверный response DTO, старый AppError 500 | 400 / ClientError | Не удалось выполнить запрос. Попробуйте позже |

Существующие внутренние классы можно сохранить как подтипы, но их HTTP статусы
больше не выходят наружу. Неизвестный UUID Celery PENDING — НЕ NoFoundError:
200, null для обоих времён, `result: {}`; состояние в DTO не добавляем.

### 2. Защитная граница

Добавить единый error DTO и обработчики ожидаемых ошибок, затем защитный HTTP
middleware, который нормализует также framework ответы и неожиданные исключения.
Граница должна находиться снаружи стандартного error/debug механизма Starlette
либо эквивалентно перехватывать его ответы до отправки. Недостаточно одного
`exception_handler(Exception)` внутри стека: debug/ServerErrorMiddleware может
сформировать или повторно выбросить 500. Не возвращать исходное тело ошибки.
Для текущих JSON endpoints перехватить статус до отправки заголовков; не вводить
новые streaming/background API. Уже начатый сетевой ответ технически нельзя
переотправить: сбой после отправки логируется, не обещать HTTP замену после обрыва.

Убрать утечки debug независимо от DEBUG=true/false, лишние error headers
и сырой текст HTTPException. Подробный traceback — в логах с контролем доступа
и маскированием секретов; не логировать целиком .env/credentials/тело запроса.
Проверять логи через caplog, публичные ответы — на отсутствие контрольного секрета.

### 3. Unit, coverage и изоляция

Не менять Makefile. Backend добавляет pytest-cov в dev и lock, в pytest addopts
задаёт `--cov=src --cov-report=term-missing --cov-fail-under=90`.
Источник — весь `services/backend/src`; нельзя повышать процент исключением
миграций, инфраструктурных адаптеров или трудных файлов, либо сужать `--cov`.
Порог — line coverage; branch coverage допустимо дополнительно, не обязательно.
Маркер infrastructure сохраняется вне `make test`; smoke не становится pytest тестом.

В тестах Celery delay/AsyncResult, Redis, SQLAlchemy engine/session, Sentry,
Alembic context и clocks подменяются на границах. ASGI/TestClient — in-process,
dependency_overrides очищаются после тестов. Внешние соединения запрещены,
реальные `.env`/DSN не читаются как тестовые настройки; задавать безопасные
значения и отключать env_file при целевом тестировании Settings.
Проверить обходы middleware при DEBUG true/false и TestClient с обычной
политикой повторного выброса, чтобы скрытое исключение не роняло тест.

Матрица: health; сортировка/фильтрация/загрузка каталога; запуск/неверное имя;
STARTED/SUCCESS/PENDING/FAILURE/REVOKED/другой скрипт; broker/Redis ошибки;
невалидный UUID; unknown path; 405; HTTPException 422/500/503; неожиданный
exception и response validation; безопасные логи; настройки Celery/Sentry;
database commit/rollback/dispose и Alembic online/offline без подключения.

### 4. Документация и skills

Backend создаёт `docs/instructions/` с отдельными инструкциями для четырёх HTTP
операций, написания скрипта, команд обоих Makefile, smoke и процесса агентов;
актуализирует backend README и корневой README, если он отсутствует — создаёт.
В API/OpenAPI описываются общий DTO и только 400/404 ошибки, без автодокументируемого
422. `/health` явно не проверяет зависимости. Для PENDING не обещать существование.

Проектные правила — отдельные общие skills в `.agents/skills/`, не правки
OpenSpec workflow skills. `agents/*.md`, будущие AGENTS/Cursor/CLI адаптеры —
тонкие ссылки на них, не копии правил. OpenSpec 2.3.0 уже создал общий путь
`.agents/skills/` для Codex и Cursor; `.openspec-target` содержит оба инструмента.
Не создавать лишние IDE инструкции ради наличия файлов. Содержательный текст
по-русски; ключи frontmatter/schema, обязательные заголовки и SHALL/WHEN/THEN
сохраняются как машинный синтаксис.

### 5. DAG и владение файлами

router → planner → backend → quality_gate. Gate возвращает дефекты через router
владельцу кода/плана, после исправления запускается снова. Общий brief называется
`001_init.md`, каждый пишет только собственную секцию отдельным patch.
Planner владеет `openspec/**`, согласованным дополнением задачи и секцией planner;
backend — кодом, tests, зависимостями/lock, README, docs/instructions,
проектными skills и agents/адаптерами. После handoff backend может править
checkbox задач OpenSpec по факту реализации, но не менять требования без
возврата planner. OpenSpec-generated skills остаются planner, пересечений нет.
Gate проверяет, но не архивирует и не выпускает релиз.

### 6. Smoke в уже запущенном тестовом окружении

Router подтвердил running API/worker/DB/Redis. Не поднимать параллельное окружение.
Команды выполнять непосредственно в консоли, не создавать shell/Python scripts.
Из корня найти порт:

```sh
docker compose -p scripter-backend -f .docker-compose/docker-compose.backend.yml --env-file services/backend/.env ps
API_BIND=$(docker compose -p scripter-backend -f .docker-compose/docker-compose.backend.yml --env-file services/backend/.env port backend-service 8000)
BASE_URL="http://127.0.0.1:${API_BIND##*:}"
curl --fail-with-body -sS "$BASE_URL/health"
curl --fail-with-body -sS "$BASE_URL/scripts"
curl -i -sS -X POST "$BASE_URL/scripts/script_1.py/run"
```

Взять task_id из ответа, опрашивать `GET /scripts/script_1.py/runs/<task_id>`
до finished_at с ограничением ожидания (например, 30 секунд). Проверить HTTP
202/200 и значения результата, не считать одну только постановку успехом worker.
Отдельно проверить unknown route →404; неверный файл, UUID, PUT /health →400;
случайный корректный UUID →200 с пустыми данными. 500/недоступность инфраструктуры
принудительно проверять unit подменами, не останавливать общие контейнеры ради smoke.
После изменений worker перезапустить существующей командой `make be-worker-restart`.

Для БД порт искать так:

```sh
docker compose -p scripter-infra -f .docker-compose/docker-compose.infra.yml --env-file .docker-compose/.env port db 5432
docker compose -p scripter-infra -f .docker-compose/docker-compose.infra.yml --env-file .docker-compose/.env exec db sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Источники credentials: `.docker-compose/.env` и env контейнера db;
backend `.env` содержит параметры приложения, не обязательно host порт.
Не выводить пароли/DSN в brief, аргументы команд или логи. Mock данные допустимы
только здесь, очищать не требуется. Для существующих scripts БД данные не нужны.
В brief фиксировать время, команды, HTTP коды и обезличенные результаты отдельно
от make test. Этот план не является утверждением о выполненном smoke.

## Risks / Trade-offs

- Искусственное 400 для инфраструктурных и внутренних сбоев нетипично, но это
  прямое решение пользователя; observability остаётся в логах, не в HTTP 500.
- Celery PENDING неоднозначен; без нового реестра нельзя достоверно вернуть 404.
- >=90% всего src требует тестов адаптеров и миграций, а не живой инфраструктуры.
- Исходный dirty Makefile неприкосновенен; coverage настраивается в pytest.
- OpenSpec CLI update может перегенерировать английские workflow templates;
  общие русские правила в config сохраняются, локализацию generated файлов
  проверять после update. Не обновлять автоматически в середине реализации.

## Open Questions

Нет. Все продуктовые решения подтверждены пользователем. Реальный новый блокер
фиксируется с фактом/командой, а не заменяется повторным запросом readiness.
