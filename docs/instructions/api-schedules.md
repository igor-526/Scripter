# Расписания скриптов

Только API, UI нет. Адрес: [smoke](smoke.md). Правила хранятся отдельно от
истории; у одного скрипта может быть несколько правил. Имена файлов и UUID
скрипта в теле не передаются — `script_id` берётся из пути.

```sh
SCRIPT_ID=7515576c-5577-4896-ab2f-de0fc9cf9c37
curl -i -sS "$BASE_URL/scripts/$SCRIPT_ID/schedules"
curl -i -sS -X POST "$BASE_URL/scripts/$SCRIPT_ID/schedules" \
  -H 'content-type: application/json' \
  -d '{"days_of_month":[31],"days_of_week":[1],"hours":[12],"minutes":[5],"cooldown_minutes":10}'
curl -i -sS -X PUT "$BASE_URL/scripts/$SCRIPT_ID/schedules/$SCHEDULE_ID" \
  -H 'content-type: application/json' \
  -d '{"minutes":[0,30],"cooldown_minutes":0}'
curl -i -sS -X DELETE "$BASE_URL/scripts/$SCRIPT_ID/schedules/$SCHEDULE_ID"
```

Поля правила (все optional кроме `cooldown_minutes`, default 0):

- `days_of_month`: 1–31
- `days_of_week`: 1–7 (ISO, понедельник=1)
- `hours`: 0–23
- `minutes`: 0–59
- `cooldown_minutes`: ≥0

Внутри одного правила поля связаны логикой «И»; `null`/отсутствие поля —
wildcard. Между правилами — «ИЛИ». Время слота — UTC, минута начала прохода
`run-dispatcher`. Пример: 31-е ∧ понедельник ∧ 12:05 совпадает только если
понедельник выпадает на 31-е число; в месяцах без 31-го стартов по правилу нет.

`cooldown_minutes` — пауза после **фактического** `started_at` того же скрипта
(включая ручной и упавший старт). Без предыдущего старта паузы нет. Граница
сравнивается без округления. Изменение/удаление правила не отменяет уже
зарезервированный слот; следующие резервации читают новые правила. Удаление
правила не удаляет историю.

GET/DELETE доступны для известного неактивного скрипта; POST/PUT для
неактивного — 404. Неверные поля/дубликаты значений — 400. Чужое или
отсутствующее правило — 404.
