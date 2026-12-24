# ЛР №1. Облачная сеть «ТехноМаркет»

«ТехноМаркет» — интернет-магазин электроники. Покупатель должен оформить заказ даже при отказе одного веб-сервера, а менеджер — иметь доступ к заказам только через внутреннюю сеть. Для проекта выбрана AWS, регион us-east-1. Облачные ресурсы не создавались.

## 1. Обоснование CIDR

VPC: `10.250.0.0/16`, 65 536 адресов. Деление на /20 даёт 16 блоков по 4096 адресов. Использую девять (по public, private и data в каждой из трёх AZ); остаются семь свободных блоков, или 28 672 адреса. В каждом /20 AWS резервирует пять адресов, доступны 4091. Для нынешнего магазина это запас; если появятся новые сервисы и дополнительные ENI контейнеров, не придётся перенумеровывать подсети.

В учебном проекте считаю существующими офисную сеть `10.10.0.0/16` и административную VPN `10.67.0.0/24`. С выбранной VPC они не пересекаются. Под резервный регион оставляю `10.251.0.0/16`. В реальной компании эти диапазоны предварительно сверяются с IPAM.

## 2. Подсети

| AZ | Подсеть | CIDR | Тип | Маршрут по умолчанию |
|---|---|---|---|---|
| A | public-a | 10.250.0.0/20 | public | IGW |
| A | private-a | 10.250.16.0/20 | private | NAT-A |
| A | data-a | 10.250.32.0/20 | data | NAT-A |
| B | public-b | 10.250.48.0/20 | public | IGW |
| B | private-b | 10.250.64.0/20 | private | NAT-B |
| B | data-b | 10.250.80.0/20 | data | NAT-B |
| C | public-c | 10.250.96.0/20 | public | IGW |
| C | private-c | 10.250.112.0/20 | private | NAT-C |
| C | data-c | 10.250.128.0/20 | data | NAT-C |

Все route tables: `10.250.0.0/16 → local`. В публичных подсетях узлы внешнего ALB и NAT с EIP. Web, API Gateway, сервисы и Internal ALB находятся в private. БД, кэш, брокеры и поисковый индекс — в data. Для доступа к Amazon S3 из private/data добавляется маршрут к gateway endpoint; для прочих разрешённых внешних адресов используется NAT своей зоны. Внутренний MinIO использует локальный маршрут, не S3 gateway endpoint.

## 3. Схема сети

```mermaid
flowchart TB
    buyer["Покупатели / платёжная система"] --> igw["Internet Gateway"]
    emp["Менеджеры · VPN 10.67.0.0/24"] --> entry["Приватная связность"]
    office["Офис 10.10.0.0/16"] --> dx["Direct Connect"]
    office -. резерв .-> vpn["Site-to-Site VPN"]
    dx --> entry
    vpn --> entry
    subgraph VPC["VPC 10.250.0.0/16 · us-east-1"]
        ALB["Public ALB · public A/B/C"]
        intALB["Internal ALB · private A/B/C"]
        subgraph A["AZ A"]
            a1["public 10.250.0.0/20 · NAT-A + EIP"]
            a2["private 10.250.16.0/20 · Web/API/Admin"]
            a3["data 10.250.32.0/20 · PG primary"]
            a2 -. исходящий .-> a1
            a3 -. исходящий .-> a1
        end
        subgraph B["AZ B"]
            b1["public 10.250.48.0/20 · NAT-B + EIP"]
            b2["private 10.250.64.0/20 · Web/API/Admin"]
            b3["data 10.250.80.0/20 · PG sync standby"]
            b2 -. исходящий .-> b1
            b3 -. исходящий .-> b1
        end
        subgraph C["AZ C"]
            c1["public 10.250.96.0/20 · NAT-C + EIP"]
            c2["private 10.250.112.0/20 · Web/API/Admin"]
            c3["data 10.250.128.0/20 · PG async replica"]
            c2 -. исходящий .-> c1
            c3 -. исходящий .-> c1
        end
        writer["Логический адрес PG writer"]
        ALB --> a2
        ALB --> b2
        ALB --> c2
        intALB --> a2
        intALB --> b2
        intALB --> c2
        a2 --> writer
        b2 --> writer
        c2 --> writer
        writer --> a3
        a3 -->|sync WAL| b3
        a3 -->|async WAL| c3
        endpoint["S3 gateway endpoint"]
        a3 -.-> endpoint
        b3 -.-> endpoint
        c3 -.-> endpoint
    end
    igw --> ALB
    a1 --> igw
    b1 --> igw
    c1 --> igw
    entry --> intALB
    endpoint --> s3["S3 · копии"]
```

[Файл схемы](scheme/vpc.mmd). ALB на схеме — управляемые балансировщики, распределённые по трём AZ. Адрес PG writer — логическое имя для подключения к активному primary, а не отдельная ВМ.

Базовый масштаб для последующих оценок: три Web t3.medium и три API-host t3.large, по одному в каждой зоне. Прикладные сервисы могут жить в контейнерах с отдельными ENI и SG (например ECS awsvpc). PostgreSQL — три m6i.large: primary, синхронная standby и асинхронная read-replica. Redis, Kafka и Elasticsearch распределяются между зонами с репликацией и нужным кворумом. MinIO — внутренний/локальный S3-совместимый вариант, долговременные копии — Amazon S3. Цель — сохранить работу двух оставшихся зон при отказе третьей; запас мощности и автоматическое переключение ещё предстоит проверять.

## 4. Балансировщики

Public ALB обслуживает витрину и API. Internal ALB — Backoffice/Admin из VPN. Условные домены: technomarket.ru, api.technomarket.ru и admin.technomarket.ru. ALB L7 нужен для выбора цели по host и path, а не только по IP и порту.

| ALB · приоритет | Host | Path | Цель |
|---|---|---|---|
| Public · 10 | api.technomarket.ru | /api/v1/payments/webhook (и /*) | Payments:8000 |
| Public · 11 | technomarket.ru | тот же webhook | HTTP 404 |
| Public · 20 | оба публичных домена | /api/*, /orders/* | API Gateway:8000 |
| Public · 21 | оба публичных домена | /api, /orders | API Gateway:8000 |
| Public · 30 | technomarket.ru | /* | Web:3000 |
| Internal · 10 | admin.technomarket.ru | /api/v1, /api/v1/* | Admin:8000 |
| Internal · 20 | admin.technomarket.ru | /* | Backoffice:8080 |
| default | любой другой host/path | — | HTTP 404 |

Меньший числовой приоритет проверяется первым. Для webhook на API-домене Payments проверяет подпись и идемпотентность события. Запрос к /api/v1/ws проходит через Gateway.

| Целевая группа | Алгоритм | Health check |
|---|---|---|
| Web, 3000 | Round Robin | GET / |
| API Gateway, 8000 | Least Outstanding Requests | GET /api-gateway/ready |
| Payments, 8000 | Round Robin | GET /payments/health |
| Admin, 8000 | Least Outstanding Requests | GET /health |
| Backoffice, 8080 | Round Robin | GET /health |

Для всех: интервал 10 с, timeout 3 с, 2 успешные / 3 неуспешные проверки, HTTP 200. Короткие запросы распределяю равномерно; переменная длительность API делает полезным выбор цели с меньшим числом незавершённых запросов. Для WebSocket предусмотрено повторное соединение при отключении target. При потере всех здоровых целей ALB может перейти в fail-open, поэтому отдельный мониторинг необходим.

Вход HTTP/80 перенаправляется на HTTPS/443. TLS завершается на ALB; в рабочей схеме target groups используют HTTPS до приложения. AWS ALB не проверяет сертификаты HTTPS targets, поэтому при необходимости строгой аутентификации внутри сервиса применяются отдельные механизмы (в ЛР №7). Локальная HTTP-заглушка из ЛР №2 остаётся тестовой. NLB L4 мог бы обслуживать TCP к read-only репликам PostgreSQL, но не выбирает корректного write-primary. Для записи используется логический адрес активного primary.

## 5. Связность и резервирование

Один IGW прикреплён к VPC. Public route table: `0.0.0.0/0 → IGW`. Для каждой private/data: default через NAT той же зоны и отдельный маршрут S3 → endpoint. NAT Gateway преобразует исходящие IPv4-адреса и пропускает ответы; новые входящие соединения он не принимает. При отказе NAT-A две оставшиеся зоны выходят через собственные NAT. Если сама AZ A работает, временно изменить default на NAT-B можно после диагностики; это не автоматическое переключение и добавляет межзонный трафик.

Для связи с условным офисом основной канал — Direct Connect через один граничный маршрутизатор, резерв — Site-to-Site VPN (два туннеля, другой маршрутизатор и интернет-канал). На стороне AWS применяются virtual private gateway/TGW; BGP выбирает основной путь при согласованных атрибутах и переключается после отзыва маршрута. Нужно проверить обратные маршруты и вернуть основной канал после восстановления. Админ-доступ сотрудников ограничивается `10.67.0.0/24`.

## 6. Security Groups и журналирование

SG задаются на ENI балансировщиков, ВМ и контейнерных задач. Ниже порты TCP. Сокращённые имена обозначают соответствующие sg-группы; незаявленных разрешений нет. Stateful означает, что для ответов на уже разрешённый запрос отдельное правило не нужно.

| SG | Входящие | Исходящие |
|---|---|---|
| sg-public-alb | 443 Internet, 80 redirect | web:3000; api-gateway/payments:8000 |
| sg-internal-alb | 443 от VPN 10.67.0.0/24 | backoffice:8080; admin:8000 |
| sg-web | 3000 от public-alb | HTTPS 443 только необходимые внешние источники |
| sg-api-gateway | 8000 от public-alb | 8000 к user, catalog, cart, orders, payments, search, media, notification, delivery |
| sg-backoffice | 8080 от internal-alb | HTTPS 443 к разрешённым источникам |
| sg-admin | 8000 от internal-alb | catalog и orders:8000 |
| sg-user | 8000 от api-gateway | db:5432; redis:6379; kafka:9092 |
| sg-catalog | 8000 от api-gateway/admin | db:5432; redis:6379; elasticsearch:9200; kafka:9092 |
| sg-cart | 8000 от api-gateway | db:5432; redis:6379 |
| sg-orders | 8000 от api-gateway/admin/payments | db:5432; redis:6379; kafka:9092; payments/delivery:8000 |
| sg-payments | 8000 от public-alb/api-gateway/orders | db:5432; kafka:9092; orders:8000; HTTPS к платёжному API |
| sg-search | 8000 от api-gateway | elasticsearch:9200; kafka:9092 |
| sg-media | 8000 от api-gateway | minio:9000; db:5432; S3 endpoint:443 |
| sg-notification | 8000 от api-gateway | kafka:9092; HTTPS к провайдеру уведомлений |
| sg-delivery | 8000 от api-gateway/orders | db:5432; kafka:9092; HTTPS к API доставки |
| sg-db | 5432 от user/catalog/cart/orders/payments/media/delivery; от sg-db для репликации | 5432 к sg-db; S3 endpoint:443; minio:9000 при внутреннем бэкапе |
| sg-redis | 6379 от user/catalog/cart/orders; 6379/26379 от sg-redis | 6379/26379 к sg-redis |
| sg-kafka | 9092 от user/catalog/orders/payments/search/notification/delivery; 9092/9093 от sg-kafka | 9092/9093 к sg-kafka |
| sg-elasticsearch | 9200 от search/catalog; 9300 от sg-elasticsearch | 9300 к sg-elasticsearch |
| sg-minio | 9000 от media/db/sg-minio; 9001 только из VPN | 9000 к sg-minio; S3 endpoint:443 при резервировании |

Внешние HTTPS-назначения конкретизируются CIDR/управляемым прокси при выборе реального партнёра; произвольный домен нельзя указать в SG напрямую. NAT в AWS не имеет SG: контролируем исходящий трафик через SG приложений, маршрут и NACL. NACL разрешает нужные внутренние соединения и обратные порты перед общим deny. У БД нет публичного IP и разрешения входа от Web или ALB.

VPC Flow Logs: вся VPC, ACCEPT и REJECT, CloudWatch Logs, условное хранение 30 суток. В журнал входят IP, порты, байты и действие, но не содержимое HTTP и SQL. Повторяющиеся REJECT по 5432 помогают найти ошибочные разрешения; необычный объём egress — повод проверить приложение. Причина отказа определяется по SG, NACL и маршрутам, а не только по значению REJECT.

## 7. Выводы

Покупатель видит витрину через Public ALB, менеджер — через Internal ALB. БД не находится в публичной подсети. Заказ направляется в активный PostgreSQL, а отдельные NAT уменьшают зависимость зон друг от друга. Дальнейшие работы уточняют маршруты, хранение, защиту и восстановление, не меняя базовый CIDR.

- [x] CIDR и девять подсетей, три AZ, маршруты local/IGW/NAT/S3.
- [x] Выбор ALB и NLB, правила и health checks.
- [x] SG, изоляция БД, Flow Logs, Direct Connect + VPN.
- [x] Схема и пояснения приложены; ресурсы AWS не создавались.

## Контрольные вопросы

1. **VXLAN и VLAN.** VLAN делит L2-сеть с 12-битным идентификатором (4094 обычных VLAN). VXLAN инкапсулирует кадры в UDP поверх L3 и использует 24-битный VNI, что даёт до 16,7 млн сегментов.
2. **gRPC/WebSocket.** ALB для HTTP/2, gRPC и маршрутизации по пути; WebSocket после upgrade связан с target. NLB — когда приложение обрабатывает сам TCP и не нужен анализ HTTP.
3. **Cache-Control.** Без заголовка действует TTL политики CDN. Для каталога короткий TTL защищает актуальность цен; персональные заказы и платежи нельзя отдавать из общего кэша.
4. **NAT.** По одному зональному шлюзу в каждой из трёх AZ: нет общей зависимости от NAT одной зоны.
5. **SG и NACL.** SG stateful, только allow, на интерфейсе; NACL stateless, allow/deny по порядку, на подсети, отдельно разрешается ответный трафик.
6. **БД в public.** Данные клиентов и заказов не должны иметь публичного сетевого пути. Ошибка доступа в публичной подсети увеличивает риск утечки.
7. **Flow Logs.** Показывают метаданные соединений и отклонённые потоки; используются для поиска ошибочной фильтрации и необычного трафика.

## Источники

- [AWS: CIDR подсетей](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html), [маршруты](https://docs.aws.amazon.com/vpc/latest/userguide/route-table-options.html), [NAT gateway](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-basics.html).
- [ALB listener rules](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/listener-rules.html), [условия](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/rule-condition-types.html), [target groups](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-target-groups.html), [алгоритмы и draining](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-target-group-attributes.html), [health checks](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html).
- [AWS: SG](https://docs.aws.amazon.com/vpc/latest/userguide/security-group-rules.html), [Flow Logs](https://docs.aws.amazon.com/vpc/latest/userguide/flow-log-records.html).
