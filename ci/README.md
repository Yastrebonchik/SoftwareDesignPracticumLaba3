# Jenkins для Notes API

Две задачи используют приложение и роль `app` из лабораторной по Ansible. `notes-build` собирает JAR на Java 21, запускает тесты, сохраняет отчёты JUnit и Allure и ждёт результата Quality Gate в SonarQube. После успешных проверок задача публикует JAR и его SHA-256 в Nexus и вызывает `notes-deploy`. Идентификатор версии состоит из номера сборки и полного Git SHA.

`notes-deploy` выбирает плейбук из коммита этой версии, скачивает JAR из Nexus, проверяет контрольную сумму и по SSH запускает `ansible/site.yml` для группы `appservers`. Роль запускает приложение на Ubuntu и проверяет `/health`, который обращается к PostgreSQL. В лабораторном стенде SSH-пользователь `notes` управляет файлами приложения в `/opt/notes` без sudo.

## Запуск в виртуальной машине

Нужны Ubuntu 24.04, Docker с Compose v2, SSH-сервер, Git, Python 3, OpenSSL и sudo. Выполняйте команды в гостевой системе. Понадобится интернет для загрузки контейнеров, плагинов и Maven-зависимостей. На использованной Lima с двумя эмулированными x86 CPU и 4 ГиБ ОЗУ выделено ещё 4 ГиБ swap. Для QEMU TCG скрипт включает `compose.tcg.yaml` с настройками JVM и привязкой к ядрам. Оставьте свободными порты 18080, 18081, 19000, 18083 и 15432. Для Elasticsearch проверьте `sysctl vm.max_map_count` (в использованном стенде 1048576).

```bash
git clone -b lab-jenkins https://github.com/Yastrebonchik/SoftwareDesignPracticumLaba3.git
cd SoftwareDesignPracticumLaba3
bash ci/prepare-host.sh
cd ci
sudo docker compose up -d sonar nexus notes-db
python3 configure-services.py
sudo docker compose up -d --build jenkins
```

Для публикации JAR Nexus Community Edition требует принять [соглашение Sonatype](https://links.sonatype.com/products/nxrm/ce-eula). Подтвердите согласие в локальном интерфейсе Nexus или, если вы принимаете условия, выполните из каталога `ci` команду `python3 configure-services.py --accept-nexus-eula`.

Скрипт подготовки создаёт служебную учётную запись, SSH-ключ и пароли в `ci/.state/` и `ci/.env`. Сохраните эти файлы вместе с томами стенда для повторного запуска. Для другой ветки или форка задайте `LAB_BRANCH` и `LAB_REPO` в `ci/.env` перед запуском Jenkins. Код обеих задач Jenkins читает из указанной ветки.

| Сервис | Адрес внутри Lima | Доступ |
| --- | --- | --- |
| Jenkins | http://127.0.0.1:18080 | Пользователь `lab-admin`, пароль в `.state/jenkins/admin` |
| SonarQube | http://127.0.0.1:19000 | Проект `notes-api`, пароль `admin` в `.state/sonar-admin` |
| Nexus | http://127.0.0.1:18081 | Raw-репозиторий `notes-releases`, пароль `admin` в `.state/nexus-admin` |
| Notes API | http://127.0.0.1:18083/health | Проверка приложения и его БД |

## Проверка из Jenkins

1. Откройте `notes-build` и выберите **Build Now**. В успешной сборке доступны результаты JUnit и скачиваемый автономный отчёт `app/target/allure-report/index.html`. Идентификатор версии показан в описании сборки.
2. В истории `notes-deploy` проверьте причину запуска **Started by upstream project "notes-build"**. В журнале видны проверка SHA-256, результат Ansible и проверка здоровья приложения.
3. Для повторного деплоя откройте **Build with Parameters** в `notes-deploy`, вставьте тот же идентификатор в `RELEASE` и нажмите **Build**. Jenkins повторно возьмёт артефакт из Nexus.
4. Из Lima выполните `curl -fsS http://127.0.0.1:18083/health`. Ожидаемое значение поля `status` — `UP`.

Эти же два сценария проверяет `python3 ci/verify.py` из корня репозитория. Скрипт вызывает Jenkins через HTTP, сверяет причины запуска, версию и SHA-256 установленного JAR и запрашивает здоровье после каждого деплоя.

Чтобы проверить уже выполненную сборку №1 и ещё раз развернуть её артефакт, выполните `python3 ci/verify.py --build 1`. Результаты проверки на Lima сохранены в [verification.json](verification.json).
