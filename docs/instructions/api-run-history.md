# GET /scripts/{script_id}/run-history — история запусков

Только API, UI нет. Адрес: [smoke](smoke.md). `script_id` — UUID активной или
известной записи каталога из [`GET /scripts`](api-list-scripts.md). Каталог
при чтении истории не актуализируется.

```sh
SCRIPT_ID=7515576c-5577-4896-ab2f-de0fc9cf9c37
curl -i -sS "$BASE_URL/scripts/$SCRIPT_ID/run-history?limit=50&offset=0"
curl -i -sS "$BASE_URL/scripts/$SCRIPT_ID/run-history/$TASK_ID"
```

Список сортируется по `created_at`, затем `task_id` (убывание). Поля:

- `task_id`, `script_id`, `script_name` (снимок имени файла)
- `trigger`: `manual` | `scheduled`
- `status`: `queued` | `running` | `success` | `error` | `skipped`
- UTC `created_at`, `scheduled_for` (только scheduled), `started_at`, `finished_at`
- `result`: JSON-объект; непустой только при `success`

`queued`/`running` не означают завершение. `skipped` бывает у плановых запусков
без старта (cooldown или деактивация к моменту claim). История начинается с
нового механизма; backfill из Redis отсутствует.

Неизвестный скрипт или чужой/`отсутствующий` `task_id` — 404 со строковым
`detail`. Неверный UUID/`limit`/`offset` — 400. Неожиданный сбой — 500.
