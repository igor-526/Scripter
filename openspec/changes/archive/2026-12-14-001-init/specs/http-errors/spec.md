## MODIFIED Requirements

### Requirement: Текущее отображение исключений
Backend SHALL нормализовать все HTTP ошибки только в 400 ClientError или
404 NoFoundError. Тело SHALL содержать ровно `detail` (непустая безопасная
человекочитаемая строка) и `error` (ClientError либо NoFoundError).
Middleware SHALL защищать framework/debug и неожиданные ошибки.

#### Scenario: Ошибка очереди
- **WHEN** Celery dispatcher преобразует ошибку соединения в ServiceUnavailableError
- **THEN** клиент получает 400 ClientError с безопасной строкой detail вместо 503;
  traceback и credentials не попадают в ответ, подробности логируются с маскированием.

#### Scenario: Неверный UUID
- **WHEN** параметр task_id не проходит проверку UUID
- **THEN** ответ 400 ClientError содержит строку detail без validation input/ctx.

#### Scenario: Ошибки вне доменных обработчиков
- **WHEN** маршрут не найден, метод не поддержан или происходит неожиданное исключение
- **THEN** неизвестный маршрут даёт 404 NoFoundError, остальные ошибки — 400
  ClientError, без raw exception и debug traceback; подробности остаются в логах.

#### Scenario: Неверный UUID и метод
- **WHEN** UUID невалиден или метод для маршрута не поддержан
- **THEN** клиент получает 400 с error ClientError и строкой detail, не 422/405.

#### Scenario: Отсутствующий маршрут
- **WHEN** маршрут не существует или поднят NoFoundError / HTTPException 404
- **THEN** клиент получает 404 и ровно `{"detail":"Ресурс не найден","error":"NoFoundError"}`.

#### Scenario: Неверное имя скрипта
- **WHEN** файл не входит в доступный каталог или не содержит подходящего класса
- **THEN** возвращается 400 ClientError, задача не отправляется.

#### Scenario: Инфраструктура или задача недоступна
- **WHEN** брокер/Redis недоступен либо задача FAILURE/REVOKED
- **THEN** возвращается 400 ClientError, а не прежние 409/503; подробности не попадают в тело.

#### Scenario: Неожиданное исключение
- **WHEN** приложение выбрасывает RuntimeError, response validation ошибку
  или framework формирует другой ошибочный статус, включая 500
- **THEN** middleware отдаёт 400 ClientError с безопасным сообщением независимо
  от DEBUG; подробности остаются в логах, повторный выброс не ломает HTTP ответ.

#### Scenario: Успешные ответы не меняются
- **WHEN** health, список или чтение результата успешны либо скрипт поставлен в очередь
- **THEN** сохраняются соответственно 200 и 202 с прежним успешным DTO.

#### Scenario: Неизвестный UUID остаётся PENDING
- **WHEN** Celery не располагает метаданными корректного UUID
- **THEN** ответ остаётся 200 с null временами и пустым result, не 404;
  клиенту не обещается факт существования запуска.
