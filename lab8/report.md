# ЛР №8. Elasticsearch и Kibana для «ТехноМаркета»

## 1. Запуск

Elasticsearch и Kibana 8.19.24 развернуты локально в Debian 13 через [Docker Compose](docker-compose.yml). Для мониторинга используются Elasticsearch Exporter, Prometheus и Grafana. Кластер состоит из одного узла es01 с JVM heap 512 MiB. Интерфейсы привязаны к localhost, авторизация отключена только на учебном стенде.

```bash
sudo docker compose up -d
sudo docker compose ps
curl 'http://localhost:9200/_cluster/health?pretty'
```

До создания индекса кластер был green. После загрузки логов в первый индекс с `number_of_shards=1` и `number_of_replicas=1` статус стал yellow. Основной шард доступен, один replica shard не распределён: Elasticsearch не помещает реплику на тот же узел, что и primary.

![Статус yellow](screenshots/cluster-yellow.png)

Чтобы получить green с сохранением копии данных, нужен второй узел. Для учебного стенда число реплик уменьшено до 0:

```bash
curl -X PUT 'http://localhost:9200/technomarket-logs-000001/_settings' \
  -H 'Content-Type: application/json' -d '{"index":{"number_of_replicas":0}}'
```

После завершения инициализации Kibana все шарды распределены, кластер green. Это не делает одноузловой кластер отказоустойчивым.

![Статус green](screenshots/cluster-green.png)

## 2. Индекс, данные и поиск

Подготовлены [тестовые JSON-логи](data/logs.ndjson) для подсистем магазина: web, catalog, cart, orders, payments, delivery, notification, postgresql, media, search и admin. События синтетические, но поиск и агрегации выполнены в работающем Elasticsearch.

[Маппинг](elasticsearch/mapping.json) задаёт типы:

| Поле | Тип |
|---|---|
| timestamp | date |
| level | keyword |
| service | keyword |
| message | text |
| trace_id | keyword |

Индекс `technomarket-logs-000001` создан с помощью [скрипта настройки](scripts/setup.py) и [шаблона](elasticsearch/index-template.json). Первоначальные 36 записей загружены Bulk API через alias `technomarket-logs`.

```bash
python3 scripts/setup.py
python3 scripts/load_logs.py initial
python3 scripts/run_queries.py
```

### Полнотекстовый поиск

```json
{
  "query": {
    "match": {"message": {"query": "payment timeout", "operator": "and"}}
  }
}
```

В поле message найдены два сообщения об ошибке платежного шлюза: заказы TM-3126 и TM-3130. В Kibana Discover тот же результат получен поиском фразы `message: "payment gateway timeout"`.

![Полнотекстовый поиск](screenshots/search-fulltext.png)

### Фильтр ошибок по времени

```json
{
  "query": {
    "bool": {
      "filter": [
        {"term": {"level": "ERROR"}},
        {"range": {"timestamp": {"gte": "2026-12-24T23:45:00Z", "lt": "2026-12-24T23:51:00Z"}}}
      ]
    }
  }
}
```

Найдены 4 ошибки: payments, search, delivery и postgresql. На скриншоте Discover время отображается в часовом поясе UTC+3, в запросе используется UTC.

![Ошибки за заданный период](screenshots/search-errors.png)

### Поиск по trace_id

```json
{"query": {"term": {"trace_id": "order-3126"}}, "sort": [{"timestamp": "asc"}]}
```

По одному trace_id найдено 7 записей. Видна цепочка: заказ принят, запрошена оплата, тайм-аут, повторная попытка, успешная оплата, задача на доставку и уведомление.

![Логи заказа TM-3126](screenshots/search-trace.png)

### Агрегация

```json
{"size": 0, "aggs": {"by_level": {"terms": {"field": "level"}}}}
```

Агрегация исходного набора вернула INFO — 21, WARN — 8, ERROR — 7. В Kibana создан data view `technomarket-logs-*` и столбчатая диаграмма Lens: количество документов по полю level. Её [экспорт](kibana/visualization.ndjson) приложен.

![Диаграмма количества логов по level](screenshots/kibana-levels.png)

## 3. ILM и rollover

В [ILM-политике](elasticsearch/ilm-policy.json) настроен rollover при достижении любого из порогов:

- 40 документов;
- 1 MiB на primary shard;
- 1 день с создания индекса.

Фаза delete удаляет старый индекс через сутки после rollover. Для демонстрации интервал проверки ILM установлен в 10 секунд.

Политика и rollover alias подключены через [index template](elasticsearch/index-template.json). Первый индекс создан с `is_write_index: true`. Приложению достаточно адресовать запись в alias, оно не зависит от номера текущего индекса.

```bash
python3 scripts/load_logs.py rollover
curl 'http://localhost:9200/_cat/indices/technomarket-logs-*?v'
curl 'http://localhost:9200/_cat/aliases/technomarket-logs?v'
```

После добавления ещё 8 записей в первом индексе стало 44. ILM автоматически создал `technomarket-logs-000002` и переключил alias. Ручного вызова rollover не было. Затем через тот же alias загружена ещё одна запись:

```bash
python3 scripts/load_logs.py after
```

![Список индексов: 44 и 1 документ](screenshots/rollover-indices.png)

![Write alias после ротации](screenshots/rollover-alias.png)

Первый индекс сохранил 44 документа, новый содержит один. По alias доступны все 45 записей, запись направляется только в 000002. Удаление по истечении суток не ожидалось, проверен автоматический rollover.

## 4. Мониторинг

Elasticsearch Exporter собирает метрики кластера, Prometheus опрашивает его каждые 5 секунд. На дашборде Grafana шесть графиков: статус кластера, нераспределённые шарды, процент занятого JVM heap, свободное место, число логов и размер индексов.

![Дашборд Elasticsearch](screenshots/dashboard.png)

На графиках видно переключение yellow → green, снижение количества неназначенных шардов до 0 и рост числа логов 36 → 44 → 45. Во время итоговой проверки heap был занят примерно на 52%, свободно около 24 GiB.

В [alerts.yml](prometheus/alerts.yml) настроены три правила:

| Метрика | Условие | Зачем |
|---|---|---|
| `elasticsearch_cluster_health_status{color="red"}` | red в течение 30 с | Потерян primary shard, часть логов недоступна |
| `elasticsearch_jvm_memory_used_bytes / elasticsearch_jvm_memory_max_bytes` | Heap > 80% в течение минуты | Нехватка памяти, медленные запросы и риск OOM |
| `elasticsearch_filesystem_data_available_bytes` | Свободно < 1 GiB в течение минуты | Заполнение диска может привести к блокировке записи и потере новых логов |

Проверено, что Prometheus вычисляет все правила без ошибок. При нормальной работе стенда пороги не превышались, поэтому активных алертов не было.

## Вывод

Elasticsearch позволяет найти ошибки и проследить один заказ через несколько сервисов магазина. ILM автоматически переключает запись на следующий индекс, а мониторинг показывает состояние шардов, ресурсов и объём логов.
