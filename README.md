# Google Maps Scrapper

This repository now has a split layout:

- `backend/` contains the Django app, Celery worker, templates, and the legacy scraper CLI.
- `frontend/` contains the Vite + React UI.

## Backend

Install dependencies and run Django from `backend/`:

```bash
uv sync
cd backend
uv run python manage.py migrate
uv run python manage.py runserver
```

The backend is PostgreSQL-only now. Set `DATABASE_URL` in the repo root `.env` based on
`.env.example`.

Legacy scraper CLI:

```bash
cd backend
uv run python main.py -s "dentistry los angeles" -t 1000 -o ../berlin_restaurants.csv
```

## Docker Compose

The repo includes a local stack with Django, Celery, PostgreSQL, and Redis:

```bash
docker compose up --build
```

Services:

- `backend` on `http://localhost:8000`
- `db` on `localhost:5432`
- `redis` on `localhost:6379`
