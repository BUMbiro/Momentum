# 🤔 Momentum: бэкенд трекера полезных привычек

[![Checks](https://github.com/BUMbiro/Momentum/actions/workflows/ci.yml/badge.svg)](https://github.com/BUMbiro/Momentum/actions/workflows/ci.yml)

Бэкенд SPA-приложения **Momentum** на Django REST Framework. Идея взята из книги «Атомные привычки»:
пользователь создаёт привычки «я буду [ДЕЙСТВИЕ] в [ВРЕМЯ] в [МЕСТО]», а бот в Telegram
присылает напоминания. Проект включает JWT-авторизацию, пагинацию, интеграцию с Telegram и Celery.

---

## 🛠 Стек

- **Python 3.12**, **Django 5.2.8** (LTS), **Django REST Framework 3.16.1**
- **PostgreSQL** (через `psycopg[binary]`, порт **5433** во избежание конфликтов)
- **Celery 5.5.3** + **Redis 5.2.1** — фоновые задачи и расписание
- **aiogram 3.20.0** — Telegram-бот
- **drf-spectacular 0.28.0** — документация OpenAPI 3 (Swagger UI, ReDoc)
- **djangorestframework-simplejwt 5.5.1** — JWT-авторизация
- **django-cors-headers 4.7.0** — CORS
- **Pillow 11.3.0** — аватары
- **python-dotenv 1.1.1** — чтение `.env`
- **flake8** + **coverage** — качество кода (порог покрытия 80%)

---

## 📦 Быстрый старт

### 1. Установите зависимости

```bash
pip install -r requirements.txt
```

### 2. Создайте `.env`

```bash
cp .env.template .env
```

Заполните `DJANGO_SECRET_KEY`, параметры PostgreSQL и `TELEGRAM_BOT_TOKEN`. Полный список
переменных — ниже.

### 3. Поднимите PostgreSQL и Redis

> **Важно:** Проект настроен на использование порта PostgreSQL **5433** 
> (чтобы не конфликтовать с другими локальными БД). Убедитесь, что в вашем `.env` установлено `POSTGRES_PORT=5433`, 
> а в `docker-compose.yml` проброшен порт `"5433:5432"`.

```bash
docker compose up -d db redis
```

### 4. Примените миграции и создайте администратора

```bash
python manage.py migrate
python manage.py createsuperuser
```

### 5. Запустите процессы (каждый в отдельном терминале)

```bash
# API
python manage.py runserver

# Telegram-бот (polling)
python manage.py run_telegram_bot

# Воркер Celery (на Windows обязателен пул solo)
celery -A config worker -l info --pool=solo

# Планировщик celery-beat
celery -A config beat -l info
```

- Документация API: **http://127.0.0.1:8000/api/docs/** (Swagger) и **http://127.0.0.1:8000/api/redoc/**.

---

## 🗄 Модели

**Пользователи (User)**
- Кастомная модель (`AbstractBaseUser`): авторизация по `email`.
- Доп. поля: `first_name`, `avatar` (ImageField), `is_active`, `is_staff`, `date_joined`.

**Привычки (Habit)**
- `user` (FK → User), `place` (место), `time` (время), `action` (действие).
- `is_pleasant` (приятная), `linked_habit` (FK → Habit, связь с приятной привычкой).
- `periodicity` (1–7 дней), `reward` (вознаграждение), `duration` (1–120 сек).
- `is_public` (публичность), `telegram_chat_id` (для бота).
- `last_completed` (отметка выполнения), `last_notified_at` (служебное поле для Celery).
- **Защита на уровне БД**: `CheckConstraint` на `duration` и `periodicity`, уникальные индексы.

---
## 🔗 Эндпоинты

| Метод | URL | Описание | Доступ |
|---|---|---|---|
| `POST` | `/api/users/register/` | Регистрация (email + пароль + подтверждение) | Все |
| `POST` | `/api/token/` | Получение JWT по `email` и `password` | Все |
| `POST` | `/api/token/refresh/` | Обновление `access`-токена | Все |
| `GET, PATCH` | `/api/users/me/` | Профиль текущего пользователя | Владелец |
| `GET, POST` | `/api/habits/` | Список своих привычек (пагинация) + создание | Владелец |
| `GET, PUT, PATCH, DELETE` | `/api/habits/{id}/` | Чтение, редактирование, удаление | Владелец |
| `POST` | `/api/habits/{id}/complete/` | Отметка выполнения | Владелец |
| `GET` | `/api/habits/public/` | Публичные привычки, только чтение | Все |

**Пагинация:** параметры `limit` и `offset`. По умолчанию 5 элементов, максимум 50.
Ответ: `count`, `limit`, `offset`, `next`, `previous`, `results`.

**Авторизация:** заголовок `Authorization: Bearer <access>`.

---

## ✅ Правила привычек (валидаторы)

- Нельзя одновременно указывать **связанную привычку** и **вознаграждение**.
- Время на выполнение — **от 1 до 120 секунд**.
- Связанная привычка должна быть **приятной** и принадлежать **тому же пользователю**.
- У приятной привычки нет вознаграждения и связанной привычки.
- Периодичность — **от 1 до 7 дней**: привычку нельзя выполнять реже раза в неделю.
- Нельзя не выполнять привычку **дольше 7 дней** (контролируется через `is_overdue`).

Валидаторы реализованы в `habits/validators.py` и вызываются на трёх уровнях: модель (`clean`),
сериализатор API и админка.

---

## 📬 Напоминания в Telegram

1. Напишите боту `/start` — он покажет ваш `chat_id`.
2. Укажите `chat_id` в поле `telegram_chat_id` привычки.
3. При создании или изменении привычки ставится **отложенная задача Celery** на ближайшее время `time`.
4. **Celery Beat** каждую минуту проверяет привычки; повтор напоминания — не чаще, чем раз в `periodicity` дней.

### Задачи Celery

| Задача | Что делает |
|---|---|
| `habits.tasks.send_habit_reminder` | Отправляет напоминание по `eta`. Защита от дублей: `select_for_update`, проверка `stale`/`not_due`, сброс `chat_id` при блокировке бота |
| `habits.tasks.check_habit_reminders` | Периодический опрос (каждую минуту): ставит отправку для привычек, время которых наступило |

Текст напоминания формируется в `telegram_bot.services.format_reminder`, отправка — через
`send_message` (временные ошибки Telegram вызывают повтор задачи через `autoretry_for`).

### 💡 Почему используется Polling, а не Webhook?
В текущей реализации выбран метод **Polling** (`dispatcher.start_polling`), так как это идеальное решение для локальной 
разработки и тестирования. Он не требует публичного IP-адреса, настройки HTTPS-сертификатов и проброса 
портов через `ngrok`. 

В **production** окружении рекомендуется перейти на **Webhook** для снижения нагрузки на сервер и более быстрой 
доставки сообщений (требуется настроенный домен и SSL). Текущая архитектура позволяет легко заменить polling на webhook
без переписывания бизнес-логики.

---

## 🔐 Авторизация и права

- Регистрация и получение токенов доступны без авторизации.
- Пользователь работает **только со своими привычками** (фильтрация в `get_queryset` + проверка `IsOwner`).
- Список публичных привычек открыт всем, **только на чтение** (создание/изменение/удаление запрещено).
- В публичном виде скрыты `user`, `telegram_chat_id` и связи с приватными привычками.

---

## 🌐 CORS

Настроен в `config/settings.py`:

- `CORS_ALLOW_ALL_ORIGINS` — по умолчанию `False` (для production-безопасности). Разрешенные домены задаются явно через 
`CORS_ALLOWED_ORIGINS`. Для локальной разработки можно временно включить в `.env`.
- Авторизация идёт через заголовок `Authorization`, поэтому `CORS_ALLOW_CREDENTIALS = False`.

---

## 🧪 Тесты и качество

В проекте **84 теста** (`APITestCase` + `TestCase` + `SimpleTestCase` + `IsolatedAsyncioTestCase`):

| Файл | Тестов | Что покрыто |
|---|---|---|
| `habits/tests.py` | 57 | Валидаторы, модель, расчёт времени напоминания, задачи Celery, API, права, пагинация, публичный список, схема |
| `users/tests.py` | 15 | Регистрация, JWT, профиль, менеджер пользователей, CORS-заголовки |
| `telegram_bot/tests.py` | 12 | Отправка сообщений, статусы (`sent`/`blocked`/`failed`), форматирование, команда `/start`, команда `run_telegram_bot` |

Запуск и проверка:

```bash
flake8
coverage run manage.py test
coverage report
```

- `flake8` не должен выводить ничего.
- Покрытие проекта (Coverage): 97%. Порог в 80% (fail_under = 80 в .coveragerc) с запасом пройден.
- Скорость тестов: в тестовом режиме используется MD5PasswordHasher (см. config/settings.py), а также флаг --keepdb. 
Все 84 теста пролетают за ~1.5 секунды.
- В тестах **Telegram замокан** — реальные сообщения не отправляются.

---

## 🔧 Переменные окружения

Все параметры описаны в `.env.template`, файл `.env` **не коммитится** в git.

| Переменная | Назначение |
|---|---|
| `DJANGO_SECRET_KEY` | Секретный ключ Django (обязательно длинный, не дефолтный) |
| `DJANGO_DEBUG` | Режим отладки (`True`/`False`) |
| `DJANGO_ALLOWED_HOSTS` | Разрешённые хосты через запятую |
| `DJANGO_TIME_ZONE` | Таймзона (по умолчанию `Europe/Moscow`) |
| `LOG_LEVEL` | Уровень логирования (`INFO` и т.д.) |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_HOST` / `POSTGRES_PORT` | Параметры подключения к PostgreSQL |
| `REDIS_URL` | Адрес Redis-брокера |
| `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | Брокер и бэкенд результатов Celery |
| `CELERY_TASK_ALWAYS_EAGER` | Если `True`, задачи выполняются синхронно (удобно для тестов) |
| `TELEGRAM_BOT_TOKEN` | Токен бота от @BotFather |
| `CORS_ALLOW_ALL_ORIGINS` | Разрешить все источники (`True`/`False`) |
| `CORS_ALLOWED_ORIGINS` | Явный список разрешённых доменов |
| `JWT_ACCESS_MINUTES` | Время жизни `access`-токена (минуты) |
| `JWT_REFRESH_DAYS` | Время жизни `refresh`-токена (дни) |

---

## 📁 Структура проекта

```text
Momentum/
├── .github/
│   └── workflows/
│       └── ci.yml           # CI: PostgreSQL, flake8, тесты, покрытие
├── config/                  # Настройки, Celery, WSGI/ASGI, документация
│   ├── __init__.py          # Подключение Celery
│   ├── celery.py            # Инстанс Celery
│   ├── settings.py          # Все настройки + чтение .env
│   ├── urls.py              # Маршруты API + /api/docs/, /api/redoc/, /api/schema/
│   ├── asgi.py
│   └── wsgi.py
├── users/                   # Пользователи, регистрация, JWT, профиль
│   ├── migrations/
│   ├── admin.py
│   ├── apps.py
│   ├── models.py            # User (авторизация по email)
│   ├── serializers.py       # RegisterSerializer, UserProfileSerializer
│   ├── tests.py             # 15 тестов (регистрация, JWT, CORS)
│   ├── urls.py
│   └── views.py             # RegisterView, MeView
├── habits/                  # Привычки: модель, API, валидаторы, Celery-задачи
│   ├── migrations/
│   ├── admin.py
│   ├── apps.py
│   ├── models.py            # Habit + индексы + CheckConstraint
│   ├── pagination.py        # HabitPagination (limit/offset, 5 по умолчанию)
│   ├── permissions.py       # IsOwner
│   ├── serializers.py       # HabitSerializer, PublicHabitSerializer
│   ├── services.py          # Расчёт времени напоминания, планирование задач
│   ├── tasks.py             # send_habit_reminder, check_habit_reminders
│   ├── tests.py             # 57 тестов (API, валидаторы, задачи Celery)
│   ├── urls.py
│   ├── validators.py        # Бизнес-правила привычек
│   └── views.py             # HabitViewSet, PublicHabitListView
├── telegram_bot/            # Telegram-бот и сервис отправки сообщений
│   ├── management/
│   │   └── commands/
│   │       └── run_telegram_bot.py
│   ├── __init__.py
│   ├── bot.py               # Обработчик /start
│   ├── services.py          # send_message, format_reminder, SendStatus
│   └── tests.py             # 12 тестов (отправка, статусы, /start)
├── htmlcov/                 # HTML-отчёт покрытия
├── .coveragerc              # Порог покрытия 80%
├── .env.template            # Шаблон переменных окружения
├── .flake8                  # Настройки линтера
├── .gitignore
├── coverage.txt             # Текстовый отчёт покрытия
├── docker-compose.yml       # PostgreSQL и Redis
├── manage.py
├── README.md
└── requirements.txt
```
---

## 👨‍🌾 Об авторе

Александр **(BUMbiro)** — студент курса **Python-разработки**.
Проект создан в рамках курсовой работы по **Django REST Framework**.

**Стек:** Django · DRF · SimpleJWT · Celery · Redis · aiogram · PostgreSQL · drf-spectacular · Pillow

---

## 📝 Лицензия

Учебный проект. Не предназначен для коммерческого использования.