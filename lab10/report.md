# ЛР №10. Внутренний GitLab команды «ТехноМаркет»

## 1. Стенд и единый вход

Для команды разработки магазина развёрнут GitLab CE 18.11.0, Keycloak 26.4.7, Grafana 11.2.0 и Nginx. Всё работает в учебной Debian VM. [Docker Compose](docker-compose.yml), [настройка GitLab](gitlab/gitlab.rb), [шаблон realm](keycloak/realm-template.json).

В Keycloak создан realm `technomarket` и два клиента OIDC:

| Client | Redirect URI |
|---|---|
| gitlab | https://gitlab.tm-lab.test/users/auth/openid_connect/callback |
| grafana | https://grafana.tm-lab.test/login/generic_oauth |

Приложение перенаправляет браузер в Keycloak. После успешной аутентификации браузер возвращается на redirect URI с кодом, который приложение обменивает на токены. Таким образом, пароли пользователей не надо хранить отдельно в GitLab и Grafana.

Вход в GitLab выполнен с помощью Keycloak (пользователь `lab-dev`).

![Keycloak при входе в GitLab](screenshots/gitlab-keycloak.png)

![Профиль GitLab](screenshots/gitlab-sso-result.png)

Тот же логин использован для Grafana. В профиле видны данные, синхронизированные через OAuth; у обычного разработчика роль Viewer.

![Keycloak при входе в Grafana](screenshots/grafana-keycloak.png)

![Профиль Grafana](screenshots/grafana-sso-result.png)

## 2. Reverse proxy

Внешний [Nginx](nginx/nginx.conf) завершает TLS на порту 443. Сертификат самоподписанный, с доменами учебного стенда. HTTP на порту 80 перенаправляется на HTTPS. GitLab и остальные сервисы не публикуют свои внутренние порты наружу.

Выбраны два ограничения:

- `/admin` открыт на уровне прокси только с IP 172.30.10.20 (выделенное рабочее место администратора в сети стенда). Проверка прав в GitLab остаётся обязательной.
- `/users/sign_in` ограничен двумя запросами в секунду с burst 3. Это уменьшает поток запросов к странице входа при переборе паролей.

| Проверка | Результат |
|---|---|
| HTTP GitLab | 301 |
| HTTPS, страница входа | 200 |
| Админка с обычного адреса | 403 |
| Админка с 172.30.10.20 без аутентификации | 404 от GitLab |
| 12 одновременных запросов к логину | 4 × 200, 8 × 429 |

![Запрет доступа к админке](screenshots/nginx-admin-denied.png)

## 3. Раннеры и CI/CD

Сервис — Orders API из ЛР №2. Для него создан закрытый проект `root/technomarket-orders` в локальном GitLab.

До создания pipeline выбраны два типа выполнения:

- Статический Docker runner (`static-docker`) постоянно запущен и собирает и публикует образ. Слои Docker могут использоваться повторно.
- Динамический Kubernetes executor (`dynamic-k8s`) создаёт отдельный pod под каждую проверку. Две независимые задачи можно выполнять параллельно.

Раннеры зарегистрированы через GitLab API; их конфигурация генерируется из [шаблона Docker](runners/static.toml) и [шаблона Kubernetes](runners/dynamic.toml). K3s запускается с namespace `lab10-ci`, в котором выполняются только CI jobs. [Конфигурация pipeline](.gitlab-ci.yml) содержит две стадии: verify и package.

Первый запуск выявил проблему DNS в k3s. Smoke test не смог получить зависимости из PyPI, поэтому создан дополнительный [CI-образ](service/Dockerfile.ci) с зависимостями из requirements.txt. Он загружается в k3s заранее. Тесты всё равно выполняются над текущей версией кода из GitLab. В последнем запуске семплирование трассировок выключено, поскольку Jaeger в стенд ЛР №10 не входит.

![Две проверки выполняются одновременно](screenshots/pipeline-running.png)

Во время работы проверок две строки в выводе `kubectl get pods -n lab10-ci` имели состояние Running 2/2. После окончания задач namespace снова пуст. Ниже сохранённый вывод команды до и после; исходный текст также приложен: [во время](screenshots/pods-running.txt), [после](screenshots/pods-after.txt).

![Жизненный цикл подов](screenshots/pods-lifecycle.png)

Финальный pipeline №3 (коммит `8113d955`):

| Job | Executor | Что проверяет или делает | Результат |
|---|---|---|---|
| syntax | Kubernetes | py_compile | Passed, 32,9 с |
| smoke | Kubernetes | HTTP 200 на /health и /api/catalog | Passed, 34,0 с |
| publish | Docker | docker build и docker push | Passed, 33,9 с |

Общее время pipeline 1 минута 8 секунд. Проверки идут параллельно, стадия package начинается после их завершения.

![Успешный pipeline](screenshots/pipeline-success.png)

![Jobs с тегами раннеров](screenshots/pipeline-runners.png)

![Результат smoke test](screenshots/dynamic-job.png)

Во встроенном Container Registry опубликован образ `registry.tm-lab.test/root/technomarket-orders:8113d955`. Тег дополнительно проверен через GitLab API.

![Публикация образа](screenshots/registry-publish.png)

Вывод: для небольших независимых проверок полезны временные поды, их окружение не остаётся после выполнения и не мешает другим jobs. При первом запуске дополнительное время уходит на подготовку контейнеров. Для последовательной сборки и push удобно оставить постоянный runner с кэшем Docker; при повторной публикации уже существующие слои не пересылались. Масштабирование на несколько узлов на данном стенде не проверялось.

## 4. Мониторинг

Для мониторинга выбрана внешняя точка входа Nginx. Экспортер считывает `stub_status` и отдаёт метрики в Prometheus; Grafana использует тот же SSO.

[Конфигурация Prometheus](monitoring/prometheus/prometheus.yml) и [дашборд](monitoring/grafana/dashboards/nginx.json).

![Дашборд nginx](screenshots/nginx-dashboard.png)

На графиках доступность равна 1, принятые и обработанные соединения совпадают, счётчик запросов растёт при работе с приложениями.

Для короткой учебной нагрузки заданы три [правила алертов](monitoring/prometheus/alerts.yml):

| Метрика | Условие | Причина |
|---|---|---|
| nginx_up / up | 0 в течение 15 с | Прокси или экспортер недоступен |
| nginx_connections_active | >20 в течение 30 с | Много открытых соединений, возможна перегрузка |
| rate(nginx_http_requests_total[1m]) | >10 в секунду в течение 15 с | Необычный поток запросов |

Таргет Prometheus был UP и все три правила имели статус ok. Срабатывание алертов искусственно не вызывалось; значения подобраны для учебного стенда, в рабочей среде их надо определять по наблюдаемой нагрузке.

Из-за ограничений памяти VM (4 ГБ) сначала проверены SSO, правила Nginx и мониторинг, затем часть сервисов временно остановлена для запуска k3s и CI. Конфигурации всех компонентов сохранены; для полного стенда одновременно желательно выделить больше оперативной памяти. Порядок запуска приведён в [README](README.md).
