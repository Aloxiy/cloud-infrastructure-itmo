# Проверка готовности к распродаже

В «ТехноМаркете» перед акцией менеджер каталога уточняет доступные остатки у склада, а инженер эксплуатации проверяет работу каталога, заказов и оплаты. Эти сведения находятся в разных системах. Автоматизация собирает их по ID акции и выдаёт рекомендацию для согласования: READY, HOLD или REVIEW.

Вебхук → проверка ID → три запроса MCP → агент Qwen → проверка рекомендации → сохранение JSON. Запуск акции не выполняется автоматически. Все исходные данные тестовые.

## Запуск

Нужны Docker Compose, Python 3, curl и место для образов и модели. Из каталога `lab12/sale-readiness`:

```bash
sudo bash scripts/start.sh
```

При первом запуске создать локальный аккаунт владельца в n8n (http://localhost:5678); скрипт подождёт и импортирует [workflow](workflow.json) и локальный адрес Ollama. После импорта workflow публикуется. На уже настроенном стенде достаточно `sudo docker compose up -d`. Все опубликованные порты привязаны к loopback VM; при доступе с хоста можно использовать SSH-туннель.

- n8n: http://localhost:5678
- Grafana: http://localhost:13012
- Prometheus: http://localhost:19012

Пример запуска:

```bash
curl -sS -H 'Content-Type: application/json' \
  -d '{"campaign_id":"TM-WINTER-01"}' \
  http://localhost:5678/webhook/sale-readiness
curl -sS -H 'Content-Type: application/json' \
  -d '{"campaign_id":"TM-WINTER-02"}' \
  http://localhost:5678/webhook/sale-readiness
```

Первый запрос возвращает READY, второй HOLD. Отчёты сохраняются в runtime/reports. Модель Qwen3 1.7B работает через Ollama на CPU, внешние AI API не используются.

## Мониторинг

| Метрика | Условие алерта | Причина |
|---|---|---|
| sale_checks_total (HOLD или REVIEW) | прирост за 5 минут > 0 | Акцию нельзя согласовать без проверки |
| sale_last_duration_seconds | > 120 с 30 секунд | Слишком долгая обработка, возможна перегрузка модели |
| up для n8n или sale-reports | 0 в течение 15 с | Недоступен компонент процесса |

[Конфигурация алертов](monitoring/alerts.yml), [дашборд](monitoring/grafana/dashboards/sale-readiness.json), [правила агента](SKILL.md).

Проверены оба итоговых запуска, №7 и №8: [READY](results/ready.json), [HOLD](results/hold.json). Подробности и скриншоты в [отчёте](../report.md).

После проверки можно остановить контейнеры без удаления томов: `sudo docker compose stop -t 30`.
