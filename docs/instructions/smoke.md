# Консольный smoke в тестовой среде

Это проверка уже работающего API/worker, отдельно от `make test`.
UI нет. Не создавайте shell/Python scripts: команды выполняются прямо
в терминале из корня проекта. Нужны Docker Compose, curl, jq и доступ
к тестовому окружению. Не используйте production для mock действий.
Старые порты и сообщения healthy из brief не гарантируют текущее состояние.

## Адрес API

```sh
docker compose -p scripter-backend -f .docker-compose/docker-compose.backend.yml --env-file services/backend/.env ps
API_BIND=$(docker compose -p scripter-backend -f .docker-compose/docker-compose.backend.yml --env-file services/backend/.env port backend-service 8000)
BASE_URL="http://127.0.0.1:${API_BIND##*:}"
curl --max-time 10 --fail-with-body -sS "$BASE_URL/health"
```

Ожидается 200 `{"status":"ok"}`. Для HTTP кода можно добавить
`-w '\nHTTP %{http_code}\n'`. При пустом/ошибочном `API_BIND` дальше не идите.
Loopback подходит для локального Docker daemon с wildcard/loopback публикацией.
Для удалённого daemon используйте согласованный доступный host или туннель,
а не автоматически `127.0.0.1`. В контейнере API/БД адреса другие.

Наличие healthy контейнера не доказывает TCP доступность между контейнерами.
При таймауте broker/Redis сообщите router источник/направление сбоя и безопасный
текст диагностики. Не удаляйте сеть, контейнеры или volumes ради проверки
ошибок, не поднимайте второй Compose проект. Восстановление окружения —
отдельное согласованное действие, не часть HTTP smoke.

## Каталог, запуск и завершение worker

```sh
CATALOG=$(curl --max-time 10 --fail-with-body -sS "$BASE_URL/scripts")
printf '%s\n' "$CATALOG" | jq .
SCRIPT_ID=$(printf '%s' "$CATALOG" | jq -er --arg name "$SAFE_FILE" '.[] | select(.file_name == $name) | .id')
```

Должен быть HTTP 200 и массив активных записей в порядке `file_name`: проверьте
UUID `id`, строковую версию, дату первого обнаружения и сверку с БД.
Заранее задайте `SAFE_FILE` — имя согласованного безопасного тестового
скрипта с `.py`. Не запускайте произвольные пользовательские действия без понимания
эффекта. Если каталог пуст, скрипты gitignored и не гарантированы после clone:
это блокер smoke запуска, а не HTTP ошибка каталога. Подготовку локального
скрипта согласуйте отдельно по [инструкции](scripts.md); сам smoke файлы не пишет.
Если `SCRIPT_ID` не получен, следующие команды не выполняйте.

```sh
RUN_RESPONSE=$(curl --max-time 10 --fail-with-body -sS -w '\n%{http_code}' -X POST "$BASE_URL/scripts/$SCRIPT_ID/run")
RUN_CODE=$(printf '%s\n' "$RUN_RESPONSE" | tail -n 1)
printf 'HTTP %s\n' "$RUN_CODE"
RUN=$(printf '%s\n' "$RUN_RESPONSE" | sed '$d')
printf '%s\n' "$RUN" | jq .
TASK_ID=$(printf '%s' "$RUN" | jq -er '.task_id')
SCRIPT_NAME=$(printf '%s' "$RUN" | jq -er '.script_name')
```

Ожидается 202, UUID, то же имя файла, null времена и `{}`. При ином коде/невалидном JSON/UUID
остановите этот проход, не объявляйте 202 или один `task_id` успехом worker.
Не публикуйте потенциально чувствительный пользовательский `result`.

Опросите ограниченное время (не более 30 запросов с паузой; каждый запрос
имеет timeout). Любая ошибка/незаполненный `finished_at` — не PASS:

```sh
COMPLETED=0
for ATTEMPT in $(seq 1 30); do
  RESULT=$(curl --max-time 2 --fail-with-body -sS "$BASE_URL/scripts/$SCRIPT_NAME/runs/$TASK_ID") || break
  if printf '%s' "$RESULT" | jq -e '.started_at != null and .finished_at != null and (.result | type == "object")' >/dev/null; then
    COMPLETED=1
    break
  fi
  sleep 1
done
test "$COMPLETED" = 1
```

Зафиксируйте последний exit code, HTTP 200 чтения, наличие UTC времён и
ожидаемые значения результата выбранного безопасного скрипта. Само наличие
JSON object не проверяет его бизнес-содержимое. Результат должен соответствовать
контракту скрипта. TTL Redis 24 часа. Подготовка worker после изменений —
отдельное согласованное действие до smoke, не между POST и чтением.

## Отрицательные проверки

Для ответов 400/404 проверяйте HTTP код и **ровно одно** поле `detail`
со строкой, без секретов и traceback. Для scoped smoke `002-http-errors`
достаточно `GET /health`, неизвестного маршрута и невалидного UUID:
не запускайте worker и не запрашивайте результат по корректному UUID.

```sh
curl --max-time 10 -i -sS "$BASE_URL/route-that-does-not-exist"
curl --max-time 10 -i -sS -X POST "$BASE_URL/scripts/$SCRIPT_NAME/run"
curl --max-time 10 -i -sS -X POST "$BASE_URL/scripts/not-a-uuid/run"
curl --max-time 10 -i -sS "$BASE_URL/scripts/$SCRIPT_NAME/runs/not-a-uuid"
curl --max-time 10 -i -sS -X PUT "$BASE_URL/health"
UNKNOWN_ID=$(cat /proc/sys/kernel/random/uuid)
curl --max-time 10 -i -sS -X POST "$BASE_URL/scripts/$UNKNOWN_ID/run"
curl --max-time 10 -i -sS "$BASE_URL/scripts/not-present.py/runs/$UNKNOWN_ID"
curl --max-time 10 -i -sS "$BASE_URL/scripts/$SCRIPT_NAME/runs/$UNKNOWN_ID"
```

На не-Linux получите случайный UUID через `uuidgen`.

| Проверка | Ожидается |
|---|---|
| Unknown route | 404 `{"detail":"Ресурс не найден"}` |
| Отсутствующий файл при чтении результата | 400 `{"detail":"Скрипт недоступен"}` |
| Имя файла в POST или неверный UUID | 400 `{"detail":"Проверьте параметры запроса"}` |
| Неизвестный или мягко удалённый UUID каталога в POST | 404 `{"detail":"Скрипт не найден"}` |
| Неподдержанный метод | 400 `{"detail":"Запрос не может быть выполнен"}` |
| Корректный неизвестный UUID для существующего скрипта | 200, null времена, `{}` — PENDING, не 404 |

Случайное имя `not-present.py` предварительно убедитесь, что отсутствует
в каталоге. Неожиданный 500 `{"detail":"На сервере произошла ошибка"}` и известные
отказы инфраструктуры проверяйте изолированно; не провоцируйте их в работающем API.

## БД и mock данные без утечки credentials

Список и запуск актуализируют каталог в БД; таблицы запусков нет. Запросы,
меняющие каталог, направляйте только в разрешённую тестовую среду.
Mock данные там разрешены и не требуют очистки. Не меняйте пользовательские данные.
Источник credentials инфраструктуры — локальный `.docker-compose/.env`:
`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_NAME`; Compose задаёт
контейнеру `POSTGRES_DB` из `POSTGRES_NAME`. В backend `.env` свои настройки
приложения, они не гарантируют совпадения host порта.

```sh
docker compose -p scripter-infra -f .docker-compose/docker-compose.infra.yml --env-file .docker-compose/.env port db 5432
docker compose -p scripter-infra -f .docker-compose/docker-compose.infra.yml --env-file .docker-compose/.env exec db sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Вторая команда получает имя пользователя/БД из env внутри контейнера,
не печатает пароль и не передаёт DSN в аргументах на хосте. Для host psql
используйте опубликованный порт первой команды и парольный prompt `-W`
(или локальный `.pgpass` с правами 0600), не URI с паролем и не shell history.
Не включайте `set -x`, не публикуйте `.env`, `docker inspect` env или полный
`docker compose config`: они могут раскрыть секреты. Подключение контейнера
использует внутренний 5432, опубликованный host порт для него не нужен.

## Ревизия, конкурентная сверка и rollback схемы

- На согласованной тестовой БД сначала проверьте `alembic_version`. Для проверки
  перехода подготовьте БД на `20260710_0001`, выполните `upgrade head` и до
  первого HTTP-запроса подтвердите `20261214_0002`, пустую `scripts` и одну
  строку `script_catalog_state` с `id=1` и `snapshot_hash IS NULL`.
- Сверьте активный список с `SELECT id, script_file_name, version, created_at FROM scripts WHERE NOT is_deleted ORDER BY script_file_name;`.
  На изолированной копии каталога с тестовым файлом зафиксируйте исходный UUID
  и версию. После одной правки его байтов отправьте параллельно два `GET /scripts`
  (`curl ... &` для каждого, затем `wait`); оба ответа и строка БД должны
  показать тот же UUID и ровно одно повышение версии. Файлы рабочей среды не меняйте.
- После проверки worker на изолированной копии удалите тестовый файл и проверьте
  404 POST по старому UUID, отсутствие в списке и сохранённую мягко удалённую запись.
- `downgrade 20260710_0001` выполняйте только на отдельной тестовой БД и без API,
  подключённого к ней. Проверьте ревизию и отсутствие обеих таблиц каталога. Откат
  теряет UUID/версии каталога; файлы и результаты Celery от него не зависят.

## Отчёт

В свою секцию `docs/briefs/<имя задачи>.md` узким patch запишите дату/время,
способ обнаружения адресов, безопасные команды, exit/HTTP коды, фактическое
завершение worker, отрицательную матрицу и риски. Результаты unit/coverage
отмечайте отдельно. Сообщения router о восстановлении сети — чужое
наблюдение, не собственная smoke проверка.


## Расписания и история (004-run-worker)

Дополнительно к базовой матрице на согласованном безопасном тестовом скрипте:

1. Убедитесь, что migration head включает `20261214_0003`, API/worker/beat запущены.
2. Создайте **своё** временное правило через POST schedules (UTC-календарь и
   короткий cooldown), не меняя файлы скриптов и чужие правила.
3. Manual: POST `/scripts/{id}/run` → 202 → старый GET runs до `finished_at` →
   `GET .../run-history/{task_id}` с тем же UUID и итогом.
4. Дождитесь реального tick Beat (`run-dispatcher`) либо наблюдайте появление
   scheduled-записи; дождитесь терминального `success`/`error`/`skipped` в
   history. 202 и живые процессы сами по себе не PASS.
5. Два прохода одного слота и окно cooldown: один плановый запуск на слот;
   внутри паузы нового планового `started_at` нет (проверка API/БД).
6. Удалите только своё временное правило (DELETE).

Недоступную инфраструктуру или отсутствие безопасного скрипта фиксируйте как
блокер с доказательством, не объявляйте PASS.
