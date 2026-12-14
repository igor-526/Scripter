# Выполнение скриптов — текущее состояние

## Purpose
Зафиксировать реализованный путь API → протокол → Celery → Redis и чтение
результата. Статусы ошибок этого снимка изменяются только в change 001-init.

## Requirements

### Requirement: Асинхронная постановка
`POST /scripts/{script_name}/run` SHALL проверять имя файла и наличие класса,
ставить задачу через ScriptDispatcher и возвращать 202 с `task_id`, `script_name`,
`started_at: null`, `finished_at: null`, `result: {}`. ScriptDispatcher SHALL
скрывать конкретный механизм очереди от ScriptsService.

#### Scenario: Успешная постановка
- **WHEN** передано имя доступного файла, например `script_1.py`, и брокер доступен
- **THEN** Celery адаптер вызывает `run_script_task.delay(script_name=...)`,
  API возвращает идентификатор задачи, а не ждёт её завершения.

#### Scenario: Неверный файл
- **WHEN** имя не найдено в каталоге или нет подходящего класса
- **THEN** сервис поднимает ClientError; задача не отправляется.

### Requirement: Метаданные и результат worker
Задача `scripts.run_script` SHALL сохранять STARTED с `script_name` и временем
UTC `started_at`, вызывать общую утилиту выполнения и завершаться словарём
с `finished_at` UTC и `result` из возвращённого Mapping.

#### Scenario: Выполнение завершено
- **WHEN** run возвращает JSON-сериализуемое отображение
- **THEN** worker сохраняет имя, оба времени ISO 8601 и словарь результата.

### Requirement: Чтение запуска
`GET /scripts/{script_name}/runs/{task_id}` SHALL проверять имя скрипта и UUID,
читать результат через ScriptRunReader и возвращать 200 с тем же набором полей,
что при постановке. Поле состояния задачи в DTO отсутствует.

#### Scenario: Доступные метаданные
- **WHEN** Redis возвращает Mapping с подходящим `script_name`
- **THEN** адаптер валидирует DTO и возвращает времена и результат;
  несовпадающее имя вызывает ClientError.

#### Scenario: Неизвестный или истёкший UUID
- **WHEN** Celery считает UUID PENDING и полезных метаданных нет
- **THEN** API возвращает 200, запрошенные идентификаторы, null для обоих времён
  и пустой результат; это не подтверждение существования задачи и не 404.

#### Scenario: Отказ или отмена
- **WHEN** состояние задачи FAILURE или REVOKED
- **THEN** адаптер поднимает ScriptRunFailedError; RedisError преобразуется
  в ServiceUnavailableError. HTTP отображение описано в http-errors.

### Requirement: Конфигурация Celery
Celery SHALL брать broker/result backend/очередь из Settings.celery, принимать
и сохранять только JSON, отслеживать старт, хранить результаты 86400 секунд,
использовать prefetch 1, отключать повтор публикации и ограничивать сетевые ожидания.

#### Scenario: Отдельный worker
- **WHEN** запускается worker с приложением `utils.celery_app:celery_app`
- **THEN** он регистрирует модуль tasks.scripts и исполняет задачи отдельно от HTTP API.
