# ЛР №3. Сетевая архитектура «ТехноМаркет»

Сеть уже выбрана в ЛР №1. Сейчас задача — проверить, что приём заказа, платёжный callback и доступ менеджера идут к нужным компонентам, а при отказе одного NAT другая зона не теряет связь. Это проектная проверка; AWS-ресурсы не разворачивались. HTTP-стенд Orders из ЛР №2 используется отдельно от production-схемы.

## 1. CIDR и подсети

VPC 10.250.0.0/16, AWS us-east-1. Маска /20 даёт 4096 адресов на подсеть, из которых в AWS 4091 доступны ресурсам. 9 блоков занимают 36 864 адреса; свободно 28 672. Следующий незанятый блок — 10.250.144.0/20. Офис 10.10.0.0/16, VPN 10.67.0.0/24 и резервная VPC 10.251.0.0/16 не пересекаются с основной в рамках допущений ЛР №1.

| AZ | Public | Private | Data |
|---|---|---|---|
| A | 10.250.0.0/20 | 10.250.16.0/20 | 10.250.32.0/20 |
| B | 10.250.48.0/20 | 10.250.64.0/20 | 10.250.80.0/20 |
| C | 10.250.96.0/20 | 10.250.112.0/20 | 10.250.128.0/20 |

В public — узлы Public ALB и NAT. В private — Web, Gateway, прикладные и внутренние админ-сервисы. В data — PostgreSQL, Redis, Kafka, Elasticsearch и внутреннее объектное хранилище. Для Kafka и PostgreSQL сетевой доступ не означает возможность произвольной записи: авторизация и выбор активного primary решаются отдельно.

## 2. Маршрутизация

| Route table | Ассоциация | Назначение | Target |
|---|---|---|---|
| rt-public | все public | 10.250.0.0/16 | local |
| rt-public | все public | 0.0.0.0/0 | IGW |
| rt-private-a / rt-data-a | private-a/data-a | 10.250.0.0/16 | local |
| те же | private-a/data-a | S3 prefix list | S3 gateway endpoint |
| те же | private-a/data-a | 0.0.0.0/0 | NAT-A |
| rt-private-b / rt-data-b | private-b/data-b | 10.250.0.0/16 | local |
| те же | private-b/data-b | S3 prefix list | S3 gateway endpoint |
| те же | private-b/data-b | 0.0.0.0/0 | NAT-B |
| rt-private-c / rt-data-c | private-c/data-c | 10.250.0.0/16 | local |
| те же | private-c/data-c | S3 prefix list | S3 gateway endpoint |
| те же | private-c/data-c | 0.0.0.0/0 | NAT-C |

В таблицы внутренних ресурсов при необходимости добавляются более специфичные офисные/VPN-маршруты к virtual/transit gateway с согласованным обратным путём. Маршрут S3 ведёт запросы к Amazon S3 через AWS, а HTTPS к внешнему платёжному API использует NAT своей зоны; локальный трафик между зонами остаётся в VPC. Interface endpoints Secrets Manager/ECR — отдельные private IP/DNS, а не замена default route.

## 3. Схема и потоки

Полная схема подсетей и шлюзов — [ЛР №1](../lab1/report.md#3-схема-сети). Ниже детализация связей для Orders, Payments и Backoffice. Все три public/private/data-группы в схеме распределены по зонам A, B, C, как в таблице.

```mermaid
flowchart LR
    customer["Браузер покупателя"] --> igw["IGW"]
    bank["Платёжный webhook"] --> igw
    manager["Менеджер через VPN"] --> internal
    subgraph vpc["VPC 10.250.0.0/16"]
      subgraph public["Public A/B/C"]
        alb["ALB · host/path"]
        natA["NAT-A"]
        natB["NAT-B"]
        natC["NAT-C"]
      end
      subgraph private["Private A/B/C"]
        web["Web ×3"]
        gateway["API Gateway ×3"]
        orders["Orders ×3"]
        payment["Payments ×3"]
        internal["Internal ALB"]
        ops["Admin / Backoffice"]
      end
      subgraph data["Data A/B/C"]
        pgA["PG-A · writer"]
        pgB["PG-B · sync standby"]
        pgC["PG-C · async replica"]
        kafka["Kafka · 3 AZ"]
        ep["S3 endpoint"]
      end
      alb -->|30| web
      alb -->|20/21| gateway
      alb -->|10| payment
      gateway --> orders
      gateway --> payment
      internal --> ops
      orders -->|5432 writer| pgA
      payment -->|payment status| orders
      orders --> kafka
      pgA -->|sync| pgB
      pgA -->|async| pgC
      pgA -. backups .-> ep
      payment -. egress via own AZ .-> natA
      payment -. egress via own AZ .-> natB
      payment -. egress via own AZ .-> natC
    end
    igw --> alb
    natA --> igw
    natB --> igw
    natC --> igw
    ep --> s3["S3 backups"]
    igw --> ext["API платёжного провайдера"]
```

[Файл схемы](scheme/network.mmd).

Пример заказа: браузер → IGW → ALB → API Gateway → Orders → активный PG writer. Платёжный webhook приходит на выделенную target group Payments; сервис проверяет подпись и идемпотентность. Orders публикует событие, которое забирает Notification. Backoffice доступен через Internal ALB по VPN. Порты PostgreSQL и брокера не публикуются.

Для статики предусмотрено отдельное объектное хранилище и CDN (в ЛР №5). Например, изображение с версией в имени можно кэшировать долго. Для цен каталога — короткий согласованный TTL (условно 60 с), для истории заказа и платежей — Cache-Control: no-store.

## 4. Балансировщики

Public ALB и Internal ALB работают на L7: обработка по домену и пути. На 80 — только redirect к HTTPS 443; production target groups используют HTTPS на своих портах. Имена доменов учебные. Для Web и Payments беру Round Robin, для Gateway и Admin — Least Outstanding Requests. Это название алгоритма AWS ALB, учитывающего незавершённые запросы.

| Приоритет | ALB | Host | Path | Target |
|---|---|---|---|---|
| 10 | Public | api.technomarket.ru | /api/v1/payments/webhook, /api/v1/payments/webhook/* | Payments 8000 |
| 11 | Public | technomarket.ru | эти же два пути | 404 |
| 20 | Public | technomarket.ru, api.technomarket.ru | /api/*, /orders/* | Gateway 8000 |
| 21 | Public | оба публичных домена | /api, /orders | Gateway 8000 |
| 30 | Public | technomarket.ru | /* | Web 3000 |
| 10 | Internal | admin.technomarket.ru | /api/v1, /api/v1/* | Admin 8000 |
| 20 | Internal | admin.technomarket.ru | /* | Backoffice 8080 |
| default | оба | иначе | — | 404 |

Webhook проверяется раньше общего API. Запрос /orders или /orders/* теперь тоже направляется в Gateway; /api/v1/ws проходит по правилу 20. Остальное на витринном домене — Web.

| Target group | Health check (HTTP 200) | Алгоритм |
|---|---|---|
| Web | GET / | Round Robin |
| Gateway | GET /api-gateway/ready | Least Outstanding Requests |
| Payments | GET /payments/health | Round Robin |
| Admin | GET /health | Least Outstanding Requests |
| Backoffice | GET /health | Round Robin |

Interval 10 с, timeout 3 с, healthy threshold 2, unhealthy threshold 3 для всех. Если одна цель недоступна, после трёх неуспешных проверок ALB исключает её при наличии здоровых целей. При отказе всех целей возможен fail-open, поэтому предусматривается алерт. Для сырого TCP NLB подходит лучше ALB, например для пула read-only PostgreSQL после проверки роли. В текущей схеме write-primary выбирается механизмом failover и логическим адресом, обычный NLB не используется.

### Проверка маршрутизации

Сверяю запросы с правилами листенера в порядке их приоритетов.

| Запрос | Ожидаемая группа | Правило |
|---|---|---|
| technomarket.ru /img/tv.webp | Web | 30 |
| technomarket.ru /api/catalog | Gateway | 20 |
| technomarket.ru /orders | Gateway | 21 |
| api.technomarket.ru /api/v1/payments/webhook/event | Payments | 10 |
| technomarket.ru /api/v1/payments/webhook/event | HTTP 404 | 11 |
| api.technomarket.ru /api/v1/ws | Gateway | 20 |
| Публичный запрос к admin.technomarket.ru | HTTP 404, если направлен на Public ALB | default |

API и статика разделены, webhook перехватывается до общего API. Сама админка доступна только через Internal ALB из VPN. Проверка выполнена по схеме и таблице, без запуска облачной инфраструктуры.

## 5. Связность и отказоустойчивость

IGW один на VPC. У каждого NAT своя Elastic IP; A, B и C не разделяют один зональный шлюз. Для приватных ресурсов входящий поток извне не может начаться через NAT. При отказе зоны B приложение в A/C использует их шлюзы. При отказе только NAT-B можно вручную обновить default surviving подсети на NAT-A или NAT-C после диагностики; такой путь временный.

Условный офис связан через Direct Connect, резервный путь — Site-to-Site VPN с двумя туннелями и независимым роутером/интернет-каналом. BGP получает основной и резервный маршруты; при отзыве основного выбирает доступный резерв. Внутренний ALB принимает административный трафик из VPN 10.67.0.0/24, публичный DNS не выдаёт его за внешний вход.

| Отказ | Что проверять |
|---|---|
| Один Web в A | ALB исключает его; клиенты попадают в B/C |
| NAT-A, но сама зона A жива | Egress A недоступен; S3 endpoint и NAT B/C остаются независимыми |
| AZ-A с PostgreSQL primary | Проверить fencing старого writer, состояние sync standby и смену логического адреса PG перед восстановлением записи |
| Direct Connect | Доступность внутренней сети и обратных маршрутов через VPN |

Фактические времена переключения и потери заказов не измерялись в облаке. План DR и модель времени восстановления относятся к ЛР №11.

## 6. Безопасность и Flow Logs

Ниже выборочные пары правил, полная матрица SG сохранена в [ЛР №1](../lab1/report.md#6-security-groups-и-журналирование).

| Отправитель → цель | TCP | Проверка допуска |
|---|---|---|
| Интернет → Public ALB | 443 | allow на ALB |
| Public ALB → Web | 3000 | allow web только от ALB |
| Public ALB → Gateway и Payments | 8000 | соответствующие входы и исходы |
| Gateway → Orders; Gateway → Payments | 8000 | источник Gateway в SG целей |
| Orders ↔ Payments | 8000 | обе стороны допускают необходимые запросы |
| Orders → PostgreSQL | 5432 | db разрешает нужную backend SG |
| PostgreSQL → standby | 5432 | self-reference sg-db для реплик |
| Internal ALB → Admin/Backoffice | 8000 / 8080 | админ-трафик |
| Admin → Orders | 8000 | явно разрешено |
| Internet или Web → PostgreSQL | 5432 | нет разрешения, у БД нет публичного IP |

NAT Gateway AWS не принимает SG. На инициаторах задаются необходимые outbound правила, в route tables — NAT соответствующей AZ, в NACL — пропуск разрешённого трафика и возвратных ephemeral ports перед deny. Учитываются обе стороны соединений: SG stateful, NACL stateless.

Flow Logs — проектом для всей VPC, ALL (ACCEPT и REJECT), CloudWatch Logs. Для проблемы с заказом сначала смотрю потоки между Orders и PG на 5432: адреса, ENI, действие, время. Если есть REJECT — проверяю SG/NACL; если поток разрешён, проверяю DB auth, подключение и логи приложения. Flow Logs не содержат payload и не являются доказательством конкретной причины.

## 7. Выводы

В ЛР №3 сохранена исходная сеть и уточнены маршруты. Платёжный callback направляется в Payments раньше общего API; запрос к базе возможен из разрешённых прикладных сервисов, а исходящий трафик зоны идёт через свой NAT.

- [x] CIDR и 3 × 3 подсети, route tables, IGW/NAT, S3 endpoint.
- [x] ALB L7, health checks, NLB рассмотрен для TCP.
- [x] Раздельный доступ к API, базе, админке; предусмотрены Flow Logs.
- [x] Direct Connect/VPN и схема; маршруты проверены по таблице.
- [ ] Реальные AWS-ресурсы не создавались и не тестировались.

## Контрольные вопросы

1. VXLAN растягивает L2 overlay над IP underlay (UDP, 24-битный VNI); VLAN ограничен 12-битным идентификатором.
2. Для проверки URL/host, gRPC (HTTP/2) и WebSocket ALB подходит; NLB работает с TCP и не разделяет HTTP-методы по пути.
3. Без Cache-Control зависит от политики CDN. Долгий TTL цены приводит к устаревшему каталогу, общий кэш персонального заказа — к риску раскрытия данных.
4. Для выбранной зональной схемы три NAT — по одному на AZ; две зоны не зависят от третьей.
5. SG stateful на ENI и только allow, NACL stateless на подсети с упорядоченным allow/deny.
6. Базу не нужно публиковать в Internet; ошибка SG при наличии публичного IP создаст возможность прямого доступа.
7. Flow Logs дают метаданные сетевого трафика для диагностики отказов и аномалий, но не SQL и не содержимое пакетов.

## Источники

- [Методичка ЛР3](https://github.com/KeladKaal/cloud-infrastructure/blob/main-rus/lecture-3-cloud-networking/lab.md).
- [AWS — route tables](https://docs.aws.amazon.com/vpc/latest/userguide/route-table-options.html), [NAT Gateway](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-basics.html).
- [ALB conditions](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/rule-condition-types.html), [target health checks](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html).
- [SG rules](https://docs.aws.amazon.com/vpc/latest/userguide/security-group-rules.html), [Flow Logs](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs.html).
