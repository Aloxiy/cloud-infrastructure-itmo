# ЛР №4. Kafka для заказов «ТехноМаркет»

Orders API публикует событие `order-created`, Delivery Worker читает его в группе `delivery-workers`. Kafka работает в KRaft-режиме. Топик и его параметры применяет контейнер `topic-init` через Admin API.

## Запуск

```bash
cd lab4
sudo docker compose up -d --build
sudo docker compose ps -a
```

| Компонент | Адрес |
|---|---|
| Kafka UI | http://localhost:8080 |
| Orders API | http://localhost:8081 |
| Delivery 1 | http://localhost:8082 |
| Delivery 2 (sale) | http://localhost:8083 |
| Delivery 3 (overflow) | http://localhost:8084 |
| Prometheus | http://localhost:19094 |
| Grafana | http://localhost:13004 |

## Проверка

Исходное число партиций — 1. Для увеличения до 2 и запуска второго обработчика:

```bash
sudo docker compose --env-file scenarios/sale.env --profile sale up -d
```

Третий обработчик запускается с дополнительным профилем `overflow`. Остановка обработчиков не затрагивает брокер; перед сбросом offset в Kafka UI группа должна быть неактивна.

Короткий retention задаётся через `scenarios/expiry.env` (только для тестовых сообщений). После опыта нужно вернуть `scenarios/sale.env`:

```bash
sudo docker compose --env-file scenarios/sale.env --profile sale up -d topic-init
```

[Результаты всех шести сценариев, мониторинг и скриншоты](report.md).

Остановка стенда с сохранением томов:

```bash
sudo docker compose --profile sale --profile overflow stop
```
