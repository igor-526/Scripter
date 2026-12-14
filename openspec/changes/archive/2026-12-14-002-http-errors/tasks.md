## 1. Backend

- [x] 1.1 Backend: обновить `services/backend/src/main.py`, исключения и их места вызова в `src`; удалить `src/utils/http_errors.py`, `ErrorDto`, ссылки на него и raw/public split. Нормализовать только указанные исключения; синхронизировать OpenAPI.
- [x] 1.2 Backend: в `services/backend/tests/` проверить точные 400/404 с переданным сообщением, validation/405/routing 404, ручной ответ без переписывания, 200/202/PENDING и OpenAPI. Изолированно проверить неожиданный 500 при обоих `DEBUG`, без текста исключения и traceback; не добавлять endpoint в продукт.
- [x] 1.3 Backend: точечно обновить HTTP-контракт в обоих README (`README.md` и `services/backend/README.md`), затронутые `docs/instructions/`, устаревшие критерии ошибок в skill `project-pipeline` и «Не выпущено» в `docs/CHANGELOG.md`; записать в свою секцию brief результаты `make format`, `make lint`, `make test` (coverage всего src ≥90%) и проверить diff на выход за scope.

## 2. Quality_gate

- [x] 2.1 Quality_gate: независимо сверить diff и тесты с дельтами, проверками backend и baseline; не редактировать `001-init`, main specs или Makefile.
- [x] 2.2 Quality_gate: отдельный минимальный HTTP smoke через доступный API: `GET /health` → 200, отсутствующий маршрут → 404, невалидный UUID на маршруте результата → 400. Для 400/404 проверить ровно строковый `detail`. Не провоцировать 500 в runtime, не запускать и не чинить worker/инфраструктуру; зафиксировать результаты в brief.
