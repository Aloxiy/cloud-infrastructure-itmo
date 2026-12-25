# ЛР №10. GitLab для команды «ТехноМаркет»

Внутренний GitLab CE с Keycloak SSO, Nginx и мониторингом Nginx в Grafana. Для CI используется Orders API из ЛР №2.

## Выбор раннеров до запуска

- Постоянный Docker runner (static-docker): последовательная сборка и публикация Docker-образа, чтобы пользоваться локальным Docker-кэшем.
- Kubernetes runner (dynamic-k8s): две независимые проверки синтаксиса и API идут параллельно в отдельных временных подах. Подготовка подов требует времени, но рабочая среда каждой задачи изолирована и после выполнения удаляется.

## Конфигурация

Выполнить `python3 scripts/init.py` для создания отдельных локальных паролей, realm и самоподписанного сертификата. Файлы .env и runtime не коммитятся.

В учебной VM добавить в hosts (только для локальной демонстрации):

```text
127.0.0.1 gitlab.tm-lab.test registry.tm-lab.test sso.tm-lab.test grafana.tm-lab.test
```

Открыть в браузере:

- https://gitlab.tm-lab.test
- https://sso.tm-lab.test
- https://grafana.tm-lab.test

Самоподписанный сертификат предназначен только для отдельного стенда. Внешний доступ к GitLab, Keycloak и Grafana идёт через Nginx, порты 80/443 проброшены только на loopback. Доступ к /admin разрешён с адреса 172.30.10.20, на /users/sign_in действует ограничение частоты. Kubernetes и Docker socket используются только внутри учебной VM.

```bash
sudo docker compose up -d
sudo docker compose ps
```

Для CI используется профиль `ci` после подготовки конфигураций раннеров. Первоначальный запуск GitLab может занять несколько минут.

## Подготовка раннеров

После настройки SSO и запуска GitLab создать в локальном контейнере временный API-токен пользователя root со scopes `api, create_runner` и сохранить значение в `runtime/root-token`. Это делается один раз через Rails runner, поскольку до регистрации раннеров нужен API-доступ. Не публиковать токен.

```bash
umask 077
sudo docker compose exec -T gitlab gitlab-rails runner \
  "u=User.find_by_username('root'); t=u.personal_access_tokens.create!(name:'lab10-bootstrap',scopes:[:api,:create_runner],expires_at:2.days.from_now); puts t.token" > runtime/root-token
```

Для публикации в локальный registry Docker-демон учебной VM сначала должен доверять `runtime/certs/lab.crt`:

```bash
sudo install -D -m644 runtime/certs/lab.crt /etc/docker/certs.d/registry.tm-lab.test/ca.crt
python3 scripts/enroll.py
sudo bash scripts/setup-k3s.sh
sudo docker compose --profile ci up -d runner-static runner-dynamic
python3 scripts/enroll.py publish
sudo docker compose --profile ci exec -T k3s kubectl get pods -n lab10-ci -w
```

Конфиги раннеров генерируются из шаблонов с токенами локального GitLab. Kubeconfig хранится только в runtime.

## Единый вход и проверка nginx

Realm `technomarket` объединяет учётные записи команды. Клиенты `gitlab` и `grafana` имеют свои redirect URI и секреты. При входе с помощью OIDC приложение отправляет браузер в Keycloak, а после проверки пароля получает код. Приложение меняет код на токены, проверяет их и создаёт локальную сессию. Пароль пользователя остаётся в Keycloak.

В обоих приложениях проверил вход с одной учётной записью `lab-dev`. В Grafana ей назначена роль Viewer.

- [Форма Keycloak при входе в GitLab](screenshots/gitlab-keycloak.png), [профиль GitLab](screenshots/gitlab-sso-result.png).
- [Форма Keycloak при входе в Grafana](screenshots/grafana-keycloak.png), [профиль Grafana](screenshots/grafana-sso-result.png).

Проверка nginx:

| Запрос | Результат |
|---|---|
| HTTP на GitLab | 301 на HTTPS |
| Обычная страница входа по HTTPS | 200 |
| `/admin` извне разрешённого IP | 403, [скриншот](screenshots/nginx-admin-denied.png) |
| `/admin` с разрешённого IP без входа в GitLab | 404 от GitLab (ограничение nginx пройдено, прав на админку всё ещё нет) |
| 12 одновременных запросов к странице входа | 4 с кодом 200, 8 с кодом 429 |

Для повторения проверок (из каталога lab10):

```bash
curl -I http://gitlab.tm-lab.test
curl --cacert runtime/certs/lab.crt -o /dev/null -s -w '%{http_code}\n' https://gitlab.tm-lab.test/admin
seq 1 12 | xargs -P 12 -I{} curl --cacert runtime/certs/lab.crt -s -o /dev/null -w '%{http_code}\n' https://gitlab.tm-lab.test/users/sign_in | sort | uniq -c
```

Административную часть имеет смысл ограничить отдельной доверенной сетью, чтобы уменьшить число доступных снаружи административных маршрутов. Rate limit снижает частоту запросов при переборе паролей; он не заменяет MFA и саму аутентификацию.

## Мониторинг

Nginx отдаёт `stub_status` во внутренней сети, nginx-prometheus-exporter переводит его в формат Prometheus. Grafana отображает доступность, RPS, активные соединения, принятые и обработанные соединения, чтение/запись/ожидание и общее количество запросов. [Дашборд](screenshots/nginx-dashboard.png).

Для алертов выбраны три метрики:

- `nginx_up` — недоступность прокси означает, что команда не может попасть во внутренние инструменты.
- `nginx_connections_active` — большое число одновременных соединений может указывать на перегрузку.
- `rate(nginx_http_requests_total[1m])` — резкий рост потока запросов может быть вызван роботами либо всплеском нагрузки.

Prometheus обнаружил таргет nginx в состоянии UP, все три правила успешно вычислялись. Пороговые значения учебные; для рабочей установки их нужно подобрать под обычную нагрузку.

На VM с 4 ГБ оперативной памяти проверки SSO и мониторинга проводились до запуска Kubernetes. После получения скриншотов остановил Keycloak, Grafana и сбор метрик, чтобы освободить память для CI. Для одновременной работы всех компонентов желательно больше памяти. После остановки CI можно вернуть основную систему командами `sudo docker compose --profile ci stop k3s runner-static runner-dynamic`, `sudo docker compose up -d` и `sudo docker compose restart nginx`.

## Результаты CI/CD

В GitLab создан закрытый проект `root/technomarket-orders` и зарегистрированы два проектных раннера. [Конфигурация pipeline](.gitlab-ci.yml), [Docker runner](runners/static.toml), [Kubernetes runner](runners/dynamic.toml). K3s запускается в отдельном контейнере только для лабораторной; `setup-k3s.sh` создаёт namespace, сохраняет локальный kubeconfig и загружает образ с зависимостями для smoke test.

На первом запуске smoke test упал: DNS внутри пода не позволял обратиться к PyPI. Для повторяемости собрал [образ с зависимостями](service/Dockerfile.ci) и загрузил его в k3s перед pipeline. В smoke test не используется Jaeger из второй лабы: в финальном запуске отключил семплирование трассировок. Код API при этом не менял.

Финальный pipeline №3, коммит `8113d955`, завершился за 68 секунд:

| Job | Runner | Результат | Время |
|---|---|---|---:|
| syntax | dynamic-k8s | Passed | 32,9 с |
| smoke | dynamic-k8s | Passed | 34,0 с |
| publish | static-docker | Passed | 33,9 с |

Обе задачи проверки шли одновременно. Во время них `kubectl get pods -n lab10-ci` показал два пода в состоянии Running (2/2), после завершения namespace был пуст. Docker runner продолжал работать тем же контейнером, пока Kubernetes удалял рабочие поды.

- [Пайплайн в процессе](screenshots/pipeline-running.png)
- [Результат pipeline](screenshots/pipeline-success.png), [jobs с тегами](screenshots/pipeline-runners.png)
- [Вывод kubectl во время и после CI](screenshots/pods-lifecycle.png); [исходный вывод во время](screenshots/pods-running.txt), [после](screenshots/pods-after.txt)
- [Smoke test](screenshots/dynamic-job.png), [публикация образа](screenshots/registry-publish.png)

Встроенный registry через API показал новый тег `registry.tm-lab.test/root/technomarket-orders:8113d955`. Изоляция динамических задач полезна для независимых проверок и пиков нагрузки; статический runner остаётся доступным между сборками, позволяет использовать кэш Docker и удобен для публикации образов. Для динамического варианта при первом запуске заметна задержка загрузки образов; если образы и зависимости уже на узле, она меньше. На одном учебном узле проверил параллельность и удаление подов, а не масштабирование кластера на несколько машин.

После демонстрации остановить стенд без удаления томов: `sudo docker compose --profile ci stop -t 60`.

Подробный [отчёт](report.md).
