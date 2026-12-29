# 🤔 Momentum: бэкенд трекера полезных привычек

[![Checks](https://github.com/BUMbiro/Momentum/actions/workflows/ci.yml/badge.svg)](https://github.com/BUMbiro/Momentum/actions/workflows/ci.yml)

Бэкенд SPA-приложения **Momentum** на Django REST Framework. Идея взята из книги «Атомные привычки»:
пользователь создаёт привычки «я буду [ДЕЙСТВИЕ] в [ВРЕМЯ] в [МЕСТО]», а бот в Telegram
присылает напоминания. Проект включает JWT-авторизацию, пагинацию, интеграцию с Telegram, Celery,
Docker Compose, Nginx и CI/CD через GitHub Actions.

---

## 🛠 Стек

- **Python 3.12**, **Django 5.2.8** (LTS), **Django REST Framework 3.16.1**
- **PostgreSQL 16** (`psycopg[binary]`)
- **Celery 5.5.3** + **Redis 7** — фоновые задачи и расписание
- **aiogram 3.20.0** — Telegram-бот
- **drf-spectacular 0.28.0 + sidecar** — документация OpenAPI 3 (Swagger UI, ReDoc) без внешних CDN
- **djangorestframework-simplejwt 5.5.1** — JWT-авторизация
- **django-cors-headers 4.7.0** — CORS
- **Pillow 11.3.0** — аватары
- **Gunicorn 23.0.0** — WSGI-сервер
- **Nginx 1.27** — reverse proxy, статика и медиа
- **Docker / Docker Compose** — запуск всех сервисов одной командой
- **GitHub Actions + GHCR** — CI/CD и хранение Docker-образов
- **flake8** + **coverage** — качество кода (порог покрытия 80%)

---

## 🐳 Быстрый старт (локально, одна команда)

### 1. Подготовьте `.env`

```bash
cp .env.template .env
```

Заполните `DJANGO_SECRET_KEY` и `TELEGRAM_BOT_TOKEN` (реальный токен от @BotFather).
Остальные значения по умолчанию уже настроены на Docker Compose (`POSTGRES_HOST=db`,
`POSTGRES_PORT=5432`, `REDIS_URL=redis://redis:6379/0` и т.д.).

### 2. Поднимите все сервисы одной командой

```bash
docker compose up --build -d
```

Будут запущены:

| Сервис | Назначение |
|---|---|
| `db` | PostgreSQL 16 |
| `redis` | Redis 7 |
| `migrate` | миграции + `collectstatic` (одноразово) |
| `web` | Django + Gunicorn (`:8000` внутри сети) |
| `bot` | Telegram-бот (polling) |
| `celery_worker` | Celery worker |
| `celery_beat` | Celery beat (напоминания каждую минуту) |
| `nginx` | Reverse proxy на `web:8000`, порт `80` |

> Для контейнера `bot` нужен реальный `TELEGRAM_BOT_TOKEN`. Без него `bot` будет перезапускаться,
> остальные сервисы при этом работают.

### 3. Создайте администратора

```bash
docker compose exec web python manage.py createsuperuser
```

Django спросит **email** (не username) и пароль.

### 4. Проверьте работу

- Swagger UI: **http://127.0.0.1/api/docs/**
- ReDoc: **http://127.0.0.1/api/redoc/**
- OpenAPI-схема: **http://127.0.0.1/api/schema/**
- Админка: **http://127.0.0.1/admin/**

### 5. Остановка

```bash
docker compose down
```

Данные PostgreSQL, Redis, статика и медиа хранятся в volumes `pgdata`, `redisdata`,
`staticfiles`, `media`.

---

## 💻 Локальный запуск без Docker (для разработки)

Если нужно запускать Django/Celery напрямую из `.venv`:

1. В `.env` укажите `POSTGRES_HOST=localhost`, `POSTGRES_PORT=5433`,
   `REDIS_URL=redis://localhost:6379/0`, `CELERY_BROKER_URL=redis://localhost:6379/0`,
   `CELERY_RESULT_BACKEND=redis://localhost:6379/1`.
2. Поднимите только БД и Redis (порты нужно пробросить в compose или использовать локальные сервисы).
3. Выполните:

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
python manage.py run_telegram_bot
celery -A config worker -l info
celery -A config beat -l info
```

---

## 🗄 Модели

**Пользователи (User)**
- Кастомная модель (`AbstractBaseUser`): авторизация по `email`.
- Доп. поля: `first_name`, `avatar`, `is_active`, `is_staff`, `date_joined`.

**Привычки (Habit)**
- `user`, `place`, `time`, `action`.
- `is_pleasant`, `linked_habit`, `periodicity` (1–7), `reward`, `duration` (1–120).
- `is_public`, `telegram_chat_id`, `last_completed`, `last_notified_at`.
- Ограничения на уровне БД: `CheckConstraint` на `duration` и `periodicity`.

---

## 🔗 Эндпоинты

| Метод | URL | Описание | Доступ |
|---|---|---|---|
| `POST` | `/api/users/register/` | Регистрация | Все |
| `POST` | `/api/token/` | JWT по email + password | Все |
| `POST` | `/api/token/refresh/` | Обновление access | Все |
| `GET, PATCH` | `/api/users/me/` | Профиль текущего пользователя | Владелец |
| `GET, POST` | `/api/habits/` | Свои привычки + создание | Владелец |
| `GET, PUT, PATCH, DELETE` | `/api/habits/{id}/` | Чтение/редактирование/удаление | Владелец |
| `POST` | `/api/habits/{id}/complete/` | Отметка выполнения | Владелец |
| `GET` | `/api/habits/public/` | Публичные привычки (только чтение) | Все |

**Пагинация:** `?limit=N&offset=M` (по умолчанию 5, максимум 50).

---

## ✅ Правила привычек (валидаторы)

- Нельзя одновременно указывать связанную привычку и вознаграждение.
- Время выполнения — от 1 до 120 секунд.
- Связанная привычка должна быть приятной и принадлежать тому же пользователю.
- У приятной привычки нет вознаграждения и связанной привычки.
- Периодичность — от 1 до 7 дней.
- Нельзя не выполнять привычку дольше 7 дней (`is_overdue`).

Валидаторы в `habits/validators.py`, вызываются в модели (`clean`), сериализаторе и админке.

---

## 📬 Напоминания в Telegram

1. Напишите боту `/start` — он покажет `chat_id`.
2. Укажите `chat_id` в поле `telegram_chat_id` привычки.
3. При создании/изменении привычки ставится отложенная задача Celery.
4. Celery Beat каждую минуту проверяет привычки и ставит отправку при наступлении времени.

| Задача | Что делает |
|---|---|
| `habits.tasks.send_habit_reminder` | Отправляет напоминание, защита от дублей |
| `habits.tasks.check_habit_reminders` | Периодический опрос каждую минуту |

Бот работает в режиме **polling** (удобно для локального запуска и контейнера без внешнего домена/SSL).

---

## 🔐 Авторизация и права

- Регистрация и JWT — без авторизации.
- Пользователь работает только со своими привычками.
- Публичный список открыт всем, только на чтение.
- В публичном виде скрыты `user`, `telegram_chat_id` и связи.

---

## 🌐 CORS

`CORS_ALLOW_ALL_ORIGINS=False` по умолчанию; разрешённые домены — в `CORS_ALLOWED_ORIGINS`.
Авторизация через `Authorization`, поэтому `CORS_ALLOW_CREDENTIALS = False`.

---

## 🧪 Тесты и качество

В проекте **84 теста** (`APITestCase`, `TestCase`, `SimpleTestCase`, `IsolatedAsyncioTestCase`):

| Файл | Тестов |
|---|---|
| `habits/tests.py` | 57 |
| `users/tests.py` | 15 |
| `telegram_bot/tests.py` | 12 |

Запуск:

```bash
flake8
coverage run manage.py test
coverage report
```

- `flake8` — без вывода.
- Покрытие — **97%** (порог 80% в `.coveragerc`).
- Telegram в тестах замокан.

---

## 🔧 Переменные окружения

Все параметры — в `.env.template`; `.env` не коммитится.

| Переменная | Назначение |
|---|---|
| `DJANGO_SECRET_KEY` | Секретный ключ Django |
| `DJANGO_DEBUG` | Режим отладки |
| `DJANGO_ALLOWED_HOSTS` | Разрешённые хосты через запятую |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Доверенные origin для CSRF (например, `http://<IP>`) |
| `DJANGO_TIME_ZONE` | Таймзона |
| `LOG_LEVEL` | Уровень логирования |
| `POSTGRES_*` | Подключение к PostgreSQL |
| `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Redis и Celery |
| `CELERY_TASK_ALWAYS_EAGER` | Синхронный Celery для тестов |
| `TELEGRAM_BOT_TOKEN` | Токен бота |
| `CORS_ALLOW_ALL_ORIGINS`, `CORS_ALLOWED_ORIGINS` | CORS |
| `JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS` | Время жизни JWT |

---

## ⚙️ CI/CD (GitHub Actions)

Workflow `.github/workflows/ci.yml` запускается при push в `main`, `develop`,
`feature/docker-ci-cd` и при pull request в `develop`/`main`:

1. **test** — PostgreSQL 16 service, `makemigrations --check`, 84 теста + coverage (порог 80%).
2. **lint** — `flake8`.
3. **build** — сборка Docker-образа; при push — публикация в
   `ghcr.io/bumbiro/momentum:latest` и `ghcr.io/bumbiro/momentum:<sha>`.
4. **deploy** — только при push в `develop` или `main`: SSH на сервер, обновление кода,
   запись `.env` из секрета `ENV_FILE`, `docker compose pull && up -d --no-build`,
   health-check `http://localhost/api/schema/`.

**GitHub Secrets:**

| Secret | Значение |
|---|---|
| `SSH_HOST` | Публичный IP сервера |
| `SSH_USER` | Пользователь SSH (на Yandex Cloud Ubuntu обычно `ubuntu`) |
| `SSH_KEY` | Приватный SSH-ключ целиком |
| `ENV_FILE` | Полный production `.env` |

---

## 🚀 Деплой на сервер (Yandex Cloud)

### 1. Виртуальная машина

1. Активируйте **Yandex Cloud** (стартовый баланс 1000 ₽).
2. Создайте ВМ:
   - ОС: **Ubuntu 24.04 LTS**;
   - 2 vCPU, 2 ГБ RAM, 20–30 ГБ SSD;
   - публичный IP-адрес;
   - SSH-ключ: вставьте публичный ключ (можно использовать `agro_deploy.pub`).
3. В **Security Group** (сетевые настройки ВМ) разрешите входящие TCP-порты **22, 80, 443**,
   исходящие — все. Привяжите группу к ВМ.
4. Подключитесь:

```powershell
ssh -i "$env:USERPROFILE\.ssh\agro_deploy" ubuntu@IP_СЕРВЕРА
```

> Если в вашем образе пользователь другой (например, `yc-user`), используйте его и укажите
> его же в `SSH_USER`.

### 2. Подготовка сервера

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ufw curl git nano

sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable

curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
```

Выйдите из SSH (`exit`) и подключитесь заново, чтобы применилась группа `docker`.
Проверьте:

```bash
docker --version
docker compose version
```

### 3. Production `.env` для секрета `ENV_FILE`

```env
DJANGO_SECRET_KEY=длинная_случайная_строка_не_короче_32_символов
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=IP_СЕРВЕРА,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=http://IP_СЕРВЕРА
DJANGO_TIME_ZONE=Europe/Moscow
LOG_LEVEL=INFO

POSTGRES_DB=habits
POSTGRES_USER=habits
POSTGRES_PASSWORD=сложный_пароль
POSTGRES_HOST=db
POSTGRES_PORT=5432

REDIS_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/1
CELERY_TASK_ALWAYS_EAGER=False

TELEGRAM_BOT_TOKEN=реальный_токен_бота

CORS_ALLOW_ALL_ORIGINS=False
CORS_ALLOWED_ORIGINS=http://IP_СЕРВЕРА,http://localhost:3000,http://127.0.0.1:3000

JWT_ACCESS_MINUTES=30
JWT_REFRESH_DAYS=7
```

### 4. Деплой и проверка

После merge PR в `develop` или `main` workflow автоматически соберёт образ,
запушит его в GHCR и задеплоит проект в `~/momentum` на сервере.
Push в ветки `feature/*` запускает только проверки и сборку без деплоя.

Проверка:

```powershell
curl http://IP_СЕРВЕРА/api/schema/
```

В браузере:
- `http://IP_СЕРВЕРА/api/docs/`
- `http://IP_СЕРВЕРА/api/redoc/`
- `http://IP_СЕРВЕРА/admin/`

Создание суперпользователя на сервере:

```bash
ssh -i "$env:USERPROFILE\.ssh\agro_deploy" ubuntu@IP_СЕРВЕРА
cd ~/momentum
docker compose exec web python manage.py createsuperuser
```

### 5. Экономия средств

Виртуальная машина Yandex Cloud тарифицируется посуточно (до ~100 ₽/сутки). Пока наставник
проверяет работу — не останавливайте ВМ. После полного утверждения **остановите или удалите
ВМ в консоли Yandex Cloud**, чтобы не расходовать стартовый баланс 1000 ₽.

---

## 📁 Структура проекта

```text
Momentum/
├── .github/
│   └── workflows/
│       └── ci.yml               # CI/CD: test → lint → build → deploy
├── config/                      # Настройки, Celery, WSGI/ASGI, документация
│   ├── __init__.py
│   ├── celery.py
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
├── users/                       # Пользователи, регистрация, JWT, профиль
├── habits/                      # Привычки, API, валидаторы, Celery-задачи
├── telegram_bot/                # Telegram-бот (aiogram) и сервис отправки
├── nginx/
│   └── momentum.conf            # Reverse proxy + /static/ + /media/
├── htmlcov/                     # HTML-отчёт покрытия
├── .coveragerc
├── .dockerignore
├── .env.template
├── .flake8
├── .gitignore
├── coverage.txt
├── Dockerfile                   # Python 3.12 + Gunicorn
├── docker-compose.yml           # db, redis, migrate, web, bot, celery_worker, celery_beat, nginx
├── manage.py
├── README.md
└── requirements.txt
```

---

## 👨‍🌾 Об авторе

Александр **(BUMbiro)** — студент курса **Python-разработки**.
Проект создан в рамках курсовой работы по **Django REST Framework**.

**Стек:** Django · DRF · SimpleJWT · Celery · Redis · aiogram · PostgreSQL · drf-spectacular · Pillow · Docker · Nginx

---

## 📝 Лицензия

Учебный проект. Не предназначен для коммерческого использования.