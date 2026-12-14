# Оба Makefile: реальные команды

Запрещено менять оба Makefile без прямой просьбы пользователя. Ниже описаны
текущие рецепты, не предлагаются новые одноразовые цели. Запуск — из корня,
кроме явно указанных команд `make -C services/backend ...`.

## Корневой Makefile

| Команда | Что выполняет |
|---|---|
| `make` / `make build` | Первая цель `build` → `be-build`, сборка backend image |
| `make build-nc` | `be-build-nc`, сборка без build cache |
| `make be-build` | Backend Compose `build` |
| `make be-build-nc` | Backend Compose `build --no-cache` |
| `make infra` | Infra Compose `up -d` (PostgreSQL/Redis) |
| `make be` | Backend Compose `up -d` (API/worker) |
| `make be-attach` | Backend Compose `up` с присоединённым выводом |
| `make be-worker-restart` | Backend Compose `restart backend-worker` |
| `make test` | Делегирует внутреннюю цель `test` |
| `make lint` | Делегирует внутреннюю цель `lint` |
| `make format` | Делегирует внутреннюю цель `format`, **изменяет файлы** |
| `make full-check` | Зависимости `format lint test`; не read-only проверка |
| `make check` / `make check-backend` | Только объявлены `.PHONY`, рецептов и зависимостей нет: проверок не выполняют |

`full-check` не объявлен `.PHONY`; не выдавайте его за отдельный CI контракт.
Не используйте `make -j full-check`: format не должен работать параллельно с
lint/test. Корневого `test-infra` нет.

Переменные: `COMPOSE_DIR=.docker-compose`, `SERVICES_DIR=services`,
`SERVICES_MANIFEST ?= services.manifest` (сейчас рецептами не используется).
`COMPOSE_BE` / `COMPOSE_INFRA` указывают на compose YAML этих окружений.
`DC_BE` использует project `scripter-backend`, backend YAML и
`services/backend/.env`; `DC_INFRA` — `scripter-infra`, infra YAML и
`.docker-compose/.env`. Оба файла окружения локальные; не публикуйте их вывод.
Внешнюю сеть `scripter_network` Compose сам не создаёт: см. [запуск](../../README.md).

## Внутренний services/backend/Makefile

| Команда из корня | Что выполняет |
|---|---|
| `make -C services/backend` / `make -C services/backend format` | Первая цель `format`: `uv run ruff check . --fix`, `uv run ruff format .`, затем `sh scripts/check-format-excludes.sh` |
| `make -C services/backend lint` | `uv run mypy src tests`, затем `uv run flake8 src tests` |
| `make -C services/backend test` | `uv run pytest -m "not infrastructure"`; coverage/порог задаёт pytest config |
| `make -C services/backend test-infra` | `uv run pytest -m infrastructure`; код 5 («нет тестов») преобразует в успех с сообщением, остальные коды сохраняет |

Внутренние четыре цели объявлены `.PHONY`. Команда `format` вызывает уже
существующий helper; smoke при этом не требует и не создаёт scripts.
`make test` должен оставаться unit/in-process, без сервисов и настоящих `.env`;
критерий >=90% строк всего `src` не обходится исключением файлов.
Infrastructure и [smoke](smoke.md) не входят в эту команду.
После реализации обязательны последовательно `make format`, `make lint`,
`make test` в согласованном scope. До/после format сравните diff и контрольные
суммы gitignored пользовательских scripts: обычный git diff их не показывает.
Рецепт format охватывает весь backend, поэтому при узком scope заранее
согласуйте его выполнение с владельцем кода. При небезопасных изменениях
вне scope верните вопрос владельцу или согласуйте изоляцию нужных путей,
не откатывайте чужую базу и не пропускайте обязательное форматирование.
Для **дополнительной** read-only проверки из backend: `uv run ruff check .`
и `uv run ruff format --check .`; они не заменяют `make format`, их не надо
добавлять в Makefile.
