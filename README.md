# Сервис поиска научных лабораторий

FastAPI, SQLAlchemy 2 (asyncpg), PostgreSQL, React. Match Score = 0,4 × правила + 0,6 × эмбеддинги Gemini.

## Запуск (Docker Desktop)
    cp .env.example .env
    docker compose run --rm backend alembic revision --autogenerate -m init
    docker compose run --rm backend alembic upgrade head
    docker compose run --rm backend python -m app.cli admin admin@example.kz СвойПароль123
    docker compose up

Сайт http://localhost:5173, Swagger http://localhost:8000/docs, админка http://localhost:8000/admin.
Тестовые данные (в пустую базу): docker compose run --rm backend python -m app.cli seed
Тесты: docker compose run --rm backend python -m pytest tests
Файл миграции из backend/migrations/versions добавьте в Git.

## Администратору
- Навыки, теги, направления: Skills (тип skill, tag, direction) или CSV на странице «Отчёты».
- Модерация: Vacancies, статус pending заменить на published, либо на draft с причиной.
- Блокировка: Users, поля blocked и block_reason.
- Журнал изменений: Audit Logs.

## Пользователю
Студент заполняет навыки в профиле и откликается из каталога. Лаборатория заполняет профиль,
создаёт вакансию, отправляет на модерацию и разбирает отклики.

## Деплой
Render: PostgreSQL и Web Service из backend (Docker); переменные DATABASE_URL, SECRET_KEY, GEMINI_API_KEY,
CORS_ORIGINS, SMTP_*. Vercel: Root Directory frontend, VITE_API_URL=https://<имя>.onrender.com/api.
Ограничения частоты запросов хранятся в памяти каждого процесса.
