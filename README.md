# Job portal API

FastAPI backend for the Next.js job board. It stores users, jobs, and applications in SQLite and serves uploaded CV files.

## Requirements

- Python 3.11+ (3.12 recommended)

## Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```bash
source .venv/bin/activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8005
```

The frontend expects the API at `http://127.0.0.1:8005` by default (`NEXT_PUBLIC_API_URL` in the Next app). If you change the port, set `NEXT_PUBLIC_API_URL` accordingly.

Alternative (uses `HOST` / `PORT` from environment via `app.config`):

```bash
python -m app.main
```

## API docs (Swagger)

With the server running:

- **Swagger UI:** [http://127.0.0.1:8005/docs](http://127.0.0.1:8005/docs)
- **ReDoc:** [http://127.0.0.1:8005/redoc](http://127.0.0.1:8005/redoc)
- **OpenAPI JSON:** [http://127.0.0.1:8005/openapi.json](http://127.0.0.1:8005/openapi.json)

Use **Authorize** in Swagger UI and paste `Bearer <your_access_token>` after registering or logging in.

## Environment variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `SECRET_KEY` | dev placeholder | JWT signing; **set a strong value in production** |
| `ACCESS_TOKEN_EXPIRE_DAYS` | `7` | JWT lifetime |
| `DATABASE_URL` | `sqlite:///…/backend/data/app.db` | SQLAlchemy database URL |
| `PORTAL_DATA_DIR` | `backend/data` | SQLite file and upload root |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated browser origins |
| `HOST` | `127.0.0.1` | Bind address when using `python -m app.main` |
| `PORT` | `8005` | Port when using `python -m app.main` |

## Data on disk

- SQLite database: under `PORTAL_DATA_DIR` (default `data/app.db` inside this folder).
- CV uploads: `data/uploads/` (created on startup).

Both paths are ignored by git via `backend/.gitignore`.

## Main HTTP routes (summary)

| Method | Path | Notes |
|--------|------|--------|
| POST | `/register` | Create account; returns JWT + user |
| POST | `/login` | Returns JWT + user |
| GET | `/jobs` | Query params: `q`, `location`, `job_type` |
| GET | `/jobs/{id}` | Public job detail |
| POST | `/jobs` | Employer; Bearer token |
| PUT | `/jobs/{id}` | Employer; owner only |
| DELETE | `/jobs/{id}` | Employer; owner only |
| POST | `/apply` | Job seeker; `multipart/form-data` |
| GET | `/applications` | Job seeker’s applications |
| GET | `/employer/jobs` | Employer’s jobs |
| GET | `/jobs/{id}/applications` | Employer; owner only |
| GET | `/applications/{id}/cv` | Download CV (seeker or employer for that job) |

Errors use FastAPI’s `{ "detail": "..." }` shape so the frontend can show messages consistently.
