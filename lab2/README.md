# ЛР №2. Мониторинг Orders API

Заглушка сервиса заказов из проекта «ТехноМаркет». В Docker Compose поднимаются FastAPI, Prometheus, Grafana, Loki/Promtail, Jaeger, Alertmanager, webhook и Node Exporter. Дашборд и источники данных Grafana подключаются автоматически.

## Запуск

Debian 13, Docker 26.1.5, Compose 2.26.1.

```bash
cd lab2
sudo docker compose config --quiet
sudo docker compose up -d --build
sudo docker compose ps
curl http://localhost:18000/health
```

Если Docker настроен для обычного пользователя, sudo не нужен.

| Интерфейс | Адрес |
|---|---|
| Orders API | http://localhost:18000 |
| Grafana | http://localhost:13000 |
| Prometheus | http://localhost:19090 |
| Alertmanager | http://localhost:19093 |
| Jaeger | http://localhost:16686 |

Grafana: учебная учётная запись admin/admin. Все порты привязаны к 127.0.0.1. Не публиковать стенд в интернете; для удалённой VM можно использовать локальный SSH-туннель.

## Проверка

На странице Orders API есть три кнопки: «Создать ошибку», «Создать задержку», «Нагрузка». Повторить соответствующие сценарии и подождать, пока Prometheus накопит метрики и выполнится условие for: 30s.

Дашборд Grafana «ТехноМаркет — Orders API (RED)» показывает RPS, долю ответов 5xx, p95 и скорость создания заказов по статусам. Для логов в Explore выбрать Loki и выполнить `{container="orders-api"} | json | level = "error"`. По полю trace_id можно найти запрос в Jaeger.

Алерты:
- **OrdersHighErrorRate**: доля ошибок > 5% за 5 минут. Оформление заказов начинает массово падать.
- **OrdersHighLatencyP95**: p95 > 0,3 с за 5 минут. Значительная часть клиентов ждёт дольше обычного.
- **OrdersTrafficBurst**: RPS > 0,5 за минуту. Рост запросов может вызвать перегрузку.

Пороги подобраны для небольшого учебного стенда. Alertmanager отправляет уведомления локальному webhook; результат виден в `sudo docker compose logs alert-webhook`.

[Отчет о проверке со скриншотами](report.md).

Остановка: `sudo docker compose down` (данные в томах сохраняются).
