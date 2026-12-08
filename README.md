# ELIO Backend — Execution Instructions

Python 3.12+ · FastAPI · MySQL 8.4 · PyMySQL.

Live deployment: https://eliolms.me

## Prerequisites

- **Python 3.12+**
- **Docker** with **Compose v2** (start Docker Desktop before running)

## 1. Install & Configure

Run from the `elio-backend` folder (containing `pyproject.toml`):

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.lock.txt
python -m pip install --no-deps --no-build-isolation -e .
cp .env.example .env
```

_Windows PowerShell:_

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.lock.txt
python -m pip install --no-deps --no-build-isolation -e .
Copy-Item .env.example .env
```

The default `.env.example` works out of the box with `compose.yaml` (MySQL 8.4 on `127.0.0.1:3307`).

## 2. Start Database, Migrate & Seed

```sh
docker compose up -d --wait
python -m scripts.migrate
python -m scripts.seed
```

To stop MySQL later: `docker compose stop` (use `docker compose down -v` only if you want to wipe the database).

## 3. Start the API Server

```sh
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Health check:** http://127.0.0.1:8000/health/ready
- **Swagger / OpenAPI docs:** http://127.0.0.1:8000/docs

## 4. Optional: Background Workers (PDF Import & Quiz Finalizer)

Open a second terminal in `elio-backend` with `.venv` activated:

```sh
# PDF import worker (offline FakeProvider for local testing)
ELIO_PDF_PROVIDER=fake python -m app.worker --serve-pdf-imports

# Or use Gemini Free Tier:
# ELIO_PDF_PROVIDER=gemini ELIO_GEMINI_API_KEY=<YOUR_KEY> python -m app.worker --serve-pdf-imports
```

Manual one-shot commands for expired quiz auto-submission and staging cleanup:

```sh
python -m app.worker --process-quizzes
python -m app.worker --cleanup-staging
```

## 5. Demo Accounts (Local Seed)

Password for all seeded local accounts is **`12345678`**:

| Role       | Email                                     |
| ---------- | ----------------------------------------- |
| Admin      | `admin@gmail.com`                         |
| Instructor | `teacher@gmail.com`, `teacher2@gmail.com` |
| Student    | `student@gmail.com`, `student2@gmail.com` |

Sample course join codes: `ELIO26`, `SQL261`, `WEB261`, `TST261`.

## 6. Run Automated Tests (Optional)

Tests require a disposable MySQL 8.4 database whose name ends with `_test`:

```sh
docker run -d --name elio-mysql-test -p 127.0.0.1:13307:3306 \
  -e MYSQL_ROOT_PASSWORD=elio_test_root -e MYSQL_DATABASE=elio_test \
  -e MYSQL_USER=elio_test -e MYSQL_PASSWORD=elio_test_password mysql:8.4

export ELIO_ENVIRONMENT=test
export ELIO_DATABASE_URL='mysql://elio_test:elio_test_password@127.0.0.1:13307/elio_test'
export ELIO_TEST_DATABASE_URL="$ELIO_DATABASE_URL"
python -m scripts.migrate
python -m pytest -q -rs --tb=short
ruff check . && ruff format --check .
```

### Quick test commands

If `.env` already sets `ELIO_TEST_DATABASE_URL` to a migrated `_test` database, pytest reads it
from `.env` directly (no exports needed) and creates its own temporary file folders. Docker must be
running (`docker compose start`), otherwise the MySQL tests fail to connect.

```sh
python -m pytest -q                                                    # everything
python -m pytest tests/test_quizzes.py -q                              # one file
python -m pytest tests/test_quizzes.py::test_publish_freezes_the_quiz  # one test
python -m pytest -k "late or window" -v                                # filter by test name
python -m pytest --lf -x                                               # rerun last failures, stop at first
python -m pytest -v -rs                                                # list every test + skip reasons
```

Production deployment and Azure Blob backup/restore instructions are in [deploy/README.md](deploy/README.md).
