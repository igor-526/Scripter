# 002_http_errors — упростить HTTP-ошибки

Реализовать [002-http-errors](../../openspec/changes/archive/2026-12-14-002-http-errors/proposal.md)
поверх текущего dirty baseline, сохранив открытый `001-init` и все его
несвязанные решения. Контракт 002 имеет приоритет на пересечении с 001.

- `raise ClientError(message)` / `raise NotFoundError(message)` → 400 / 404,
  ровно `{"detail": message}`. Сообщение ожидаемой ошибки сразу безопасно;
  известные ошибки брокера/результата могут остаться 400 при явном `ClientError`.
- Неожиданное исключение → 500 с общей строкой `detail`, без исходной ошибки
  и traceback в ответе при любом `DEBUG`. Validation и framework 405 → 400,
  routing 404 → 404; ручные ответы, успехи 200/202 и Celery PENDING не менять.
- Удалить `src/utils/http_errors.py`, `ErrorDto` и raw/public detail split.
  OpenAPI: 400/404/500 с единственным строковым `detail`, без 422/ErrorDto.
- Приёмка и область записи: [tasks.md](../../openspec/changes/archive/2026-12-14-002-http-errors/tasks.md).
  Никаких изменений Makefile, исправлений worker/инфраструктуры, архива или коммита.
