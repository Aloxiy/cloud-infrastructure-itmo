# ЛР №8. Elasticsearch и Kibana

Логи сервисов «ТехноМаркет»: 36 исходных тестовых записей и 9 дополнительных для проверки ротации. Все записи синтетические, а операции с ними выполняются в настоящем Elasticsearch.

## Запуск

```bash
cd lab8
sudo docker compose up -d
sudo docker compose ps
```

- Elasticsearch: http://localhost:9200
- Kibana: http://localhost:5601
- Prometheus: http://localhost:19098
- Grafana: http://localhost:13008

Порты доступны только на localhost. Отключённая аутентификация относится только к учебному стенду.

## Индекс и запросы

```bash
python3 scripts/setup.py
python3 scripts/load_logs.py initial
python3 scripts/run_queries.py
```

[Маппинг](elasticsearch/mapping.json), [шаблон](elasticsearch/index-template.json) и [ILM-политика](elasticsearch/ilm-policy.json) лежат в `elasticsearch/`. Первый индекс создаётся с одной репликой: статус yellow, так как на единственном узле нельзя разместить обе копии шарда. Для green с сохранением реплики нужен второй узел. На учебном стенде число реплик уменьшено до 0:

```bash
curl -X PUT 'http://localhost:9200/technomarket-logs-000001/_settings' \
  -H 'Content-Type: application/json' -d '{"index":{"number_of_replicas":0}}'
```

В Kibana создана диаграмма Lens по полю `level`. Воспроизвести data view и диаграмму можно импортом [сохранённых объектов](kibana/visualization.ndjson) в Stack Management → Saved Objects. На исходных 36 записях диаграмма показывает 21 INFO, 8 WARN и 7 ERROR. После проверки ротации для отображения именно этих 36 записей используйте диапазон 24.12.2026 23:45:00–23:53:45 UTC.

## Rollover

Политика срабатывает при достижении 40 документов, 1 МБ на primary shard или возраста 1 день. После ротации старый индекс удаляется через сутки.

```bash
python3 scripts/load_logs.py rollover
curl 'http://localhost:9200/_cat/indices/technomarket-logs-*?v'
curl 'http://localhost:9200/_cat/aliases/technomarket-logs?v'
```

После автоматического rollover в новый write-индекс:

```bash
python3 scripts/load_logs.py after
```

Проверено: ILM автоматически создал новый индекс, 44 записи остались в старом, одна записана в новый через alias.

## Мониторинг

Три [правила алертинга](prometheus/alerts.yml): красный статус кластера (недоступен primary shard), heap > 80% (нехватка памяти) и свободное место < 1 GiB (риск блокировки записи). Графики и пояснения в отчёте.

Фазы загрузки выполняются по одному разу на свежем стенде. Остановка без удаления данных: `sudo docker compose stop`.

[Отчёт с результатами запросов, автоматической ротации и мониторинга](report.md).
