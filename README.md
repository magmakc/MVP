# StoryForge MVP // 1

Текстовая ролевая игра с ИИ-ведущим через **[OpenRouter](https://openrouter.ai/)** (модели вроде **Qwen** в формате OpenAI Chat Completions). Backend: FastAPI + SQLite; frontend: HTML/CSS/vanilla JS.

## Возможности // Change in feature

- **Авторизация и аутентификация** — регистрация, вход/выход через JWT (http-only cookies)
- **Хеширование паролей** — bcrypt с автоматическим salt
- **Управление профилем** — просмотр характеристик персонажа, инвентаря, списка сессий
- **Разграничение прав** — роли `user` и `admin`
- **Ручное сохранение** — ручное сохранение игрового мира
- **Автосохранение** — фоновое автосохранение каждые N минут
- **Выбор сессий** — загрузка предыдущих игровых сессий из профиля

## Требования

- Python 3.13+

## Установка и запуск

1. Скопируйте каталог `storyforge_mvp` или клонируйте репозиторий.

2. Создайте виртуальное окружение:

   ```bash
   python -m venv venv
   ```

3. Активируйте окружение и установите зависимости:

   **Windows (PowerShell):**

   ```powershell
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

   **Linux/macOS:**

   ```bash
   source venv/bin/activate
   pip install -r requirements.txt
   ```

4. Создайте файл `.env` в корне `storyforge_mvp` на основе `.env.example`:

   ```env
   OPENROUTER_API_KEY=sk-or-v1-...
   JWT_SECRET=случайная-строка-для-продакшена
   ```

   Ключ создаётся в [OpenRouter — Keys](https://openrouter.ai/keys). По желанию укажите модель `OPENROUTER_MODEL`.

5. Запуск:

   ```bash
   uvicorn main:app --reload
   ```

6. Откройте [http://localhost:8000](http://localhost:8000).

Данные чата хранятся в `storyforge.db` в каталоге приложения.

## Дефолтный администратор

При первом запуске автоматически создаётся пользователь:
- **Логин:** `admin`
- **Пароль:** `admin`

> ⚠️ Смените пароль в продакшене!

## Маршруты API

### Аутентификация
| Метод | Маршрут | Описание |
|-------|---------|----------|
| `POST` | `/api/auth/register` | Регистрация |
| `POST` | `/api/auth/login` | Вход |
| `POST` | `/api/auth/logout` | Выход |
| `GET` | `/api/auth/me` | Проверка текущей сессии |

### Профиль
| Метод | Маршрут | Описание |
|-------|---------|----------|
| `GET` | `/api/profile` | Профиль + список сессий |
| `GET` | `/api/profile/sessions` | Список сессий пользователя |

### Сохранения
| Метод | Маршрут | Описание |
|-------|---------|----------|
| `POST` | `/api/saves/{session_id}` | Ручное сохранение |
| `GET` | `/api/saves/{session_id}` | Список сохранений сессии |
| `POST` | `/api/saves/load/{save_id}` | Загрузка данных сохранения |
| `POST` | `/api/saves/restore/{save_id}` | Восстановление сессии из сохранения |

## Переменные окружения

| Переменная | Описание |
|------------|----------|
| `OPENROUTER_API_KEY` | Обязательно: секретный ключ API OpenRouter |
| `OPENROUTER_BASE_URL` | Необязательно: база API |
| `OPENROUTER_MODEL` | Необязательно: идентификатор модели |
| `OPENROUTER_REASONING` | Необязательно: `true`/`false` |
| `JWT_SECRET` | Обязательно: секретный ключ для JWT |
| `JWT_EXPIRE_HOURS` | Необязательно: время жизни токена (часы), по умолчанию `72` |
| `AUTOSAVE_INTERVAL_MINUTES` | Необязательно: интервал автосохранения (минуты), по умолчанию `30` |

## Структура проекта

- `main.py` — FastAPI, маршруты (auth, profile, saves, chat)
- `database.py` — SQLite (aiosqlite), таблицы users/sessions/messages/saves
- `auth.py` — хеширование bcrypt, JWT, зависимости FastAPI
- `saves.py` — фоновая задача автосохранения
- `llm_client.py` — вызов OpenRouter (httpx), промпт ведущего
- `models.py` — Pydantic-схемы
- `templates/` — HTML-шаблоны (включая login.html, profile.html)
- `static/` — CSS и JS (включая auth.js, profile.js)
