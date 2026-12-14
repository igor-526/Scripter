# Tasks

## 1. Planner: исходная база и согласованный план

- [x] 1.1 Зафиксировать решения и write scope в задаче; результат — раздел согласованных решений без отката baseline.
- [x] 1.2 Установить OpenSpec и инициализировать Codex/Cursor; проверка — версия 2.3.0 и общий `.agents/skills/.openspec-target`.
- [x] 1.3 Описать dirty current-state и change proposal/design/spec delta; проверка — файлы в openspec и строгая validate перед handoff.
- [x] 1.4 Подготовить общий шаблон brief и handoff без секретов; проверка — `docs/briefs/EXAMPLE.md` и секция planner в `001_init.md`.

## 2. Backend: контракт ошибок

- [x] 2.1 Добавить единый error DTO, ClientError/NoFoundError и нормализацию старых классов; проверить unit точных кодов/полей, обновить API документацию и OpenAPI 400/404 без 422.
- [x] 2.2 Реализовать защитный middleware для domain/framework/debug/unexpected ошибок; проверить in-process unknown route, 405, UUID, HTTPException и RuntimeError/response validation при DEBUG true/false и отсутствие утечек.
- [x] 2.3 Обновить адаптеры и безопасные логи; проверить broker/Redis/FAILURE/REVOKED/mismatch, caplog с маскированием, прежние 200/202 и PENDING неизвестного UUID; описать ограничения в README/инструкциях.

## 3. Backend: изолированные тесты и coverage

- [x] 3.1 Добавить pytest-cov dev/lock и pytest addopts с coverage всего src >=90%, не трогая Makefile; проверить `make test` и отказ порога при недоборе, описать команду и изоляцию.
- [x] 3.2 Дополнить unit тесты каталога/загрузки/задачи/settings/Sentry/database/Alembic и остальных src модулей с fake границами; проверить отсутствие инфраструктуры/реальных .env и общий coverage без omit src.

## 4. Backend: документация и агентный процесс

- [x] 4.1 Создать/актуализировать корневой и backend README, отдельные инструкции четырёх HTTP операций, написания скрипта, обоих Makefile и smoke; проверить примеры против API/OpenAPI и реальные имена команд без правок Makefile.
- [x] 4.2 Создать русские общие проектные skills и тонкие role/CLI адаптеры с DAG и возвратами; проверить единый источник, ссылки Cursor/Codex/других CLI и запреты архивации/релиза без команды.
- [x] 4.3 Дополнить только секцию backend общего brief фактами, командами и результатами; сверить отсутствие секретов и сохранность исходного dirty diff.

## 5. Backend и quality_gate: проверка готовности без закрытия

- [x] 5.1 Backend: выполнить `make test`, `make lint`, read-only проверку форматирования и `openspec validate --all --strict --no-interactive`; зафиксировать коды, coverage и отдельно исходные несвязанные проблемы.
- [x] 5.2 Backend: выполнить консольный smoke уже running тестовой среды по design с динамическим портом и worker completion; занести обезличенные результаты отдельно от unit, не создавать scripts.
- [x] 5.3 Quality_gate: независимо сверить diff, Makefile hash, unit изоляцию/coverage, HTTP контракт, инструкции, skills, brief, smoke и OpenSpec; при дефектах вернуть владельцу через router и повторить gate.
- [x] 5.4 Quality_gate: записать решение в свою секцию brief и передать пользователю готовность без закрытия; проверить, что архивирование/релиз/коммиты/теги не выполнялись.

## Workflow follow-up

- Архивирование, финальная синхронизация main specs, коммиты, теги, выпуск версии и закрытие запрещены до отдельной прямой команды пользователя; это не задачи текущей реализации.
