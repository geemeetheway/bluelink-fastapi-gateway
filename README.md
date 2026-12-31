# Bluelink FastAPI Gateway

Self-hosted gateway to a Hyundai car through **Bluelink Canada**, built with **FastAPI**, **SQLAlchemy**, **Alembic**, **PostgreSQL** and a small **React** dashboard.

It reads the car's status (battery, range, doors, charging, location), keeps a history, and sends commands: lock/unlock, climate, charging and charge limits. A **simulated car** is the default, so the whole project can be tried without a Hyundai account.

> The connection relies on [`hyundai_kia_connect_api`](https://github.com/Hyundai-Kia-Connect/hyundai_kia_connect_api), a community library with no official link to Hyundai. If Hyundai changes its servers, updating that library is usually the fix.
>
> It is covered by automated tests against a fake Hyundai server. It has **not yet been tried on a real car**.

---

## Features

- Sign-in with Hyundai's verification code (email or text message); the session survives restarts
- Status history, with an automatic read every 30 minutes that does not wake the car
- Live read on demand: pull the page down on a touch screen, or use the button
- Commands with follow-up until the car confirms them
- API key required on every route except the health check
- React dashboard, with a confirmation step before unlocking

Not available through Bluelink Canada in this library: windows, charge port door, hazard lights and horn.

---

## Tech Stack

- **Language**: Python 3.13
- **Web framework**: FastAPI
- **ORM**: SQLAlchemy
- **Migrations**: Alembic
- **Database**: PostgreSQL 16
- **Containerization**: Docker & Docker Compose
- **Configuration**: `.env` + Pydantic Settings
- **Schemas**: Pydantic v2
- **Car connection**: hyundai_kia_connect_api
- **Frontend**: React, TypeScript, Vite

---

## Getting Started

### 1. Configure

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"   # paste as API_KEY
```

Leave `BLUELINK_IMPL=mock` to try the simulated car.

### 2. Start the API and the database

```bash
docker compose up --build
```

Migrations run on startup. The API listens on http://localhost:8000 (docs at `/docs`, use **Authorize** to enter the key). Both ports are reachable from this computer only.

### 3. Start the dashboard

```bash
cd frontend-react
npm install
npm run dev
```

Open http://localhost:5173 and enter the `API_KEY`. With the simulated car, the verification code is `123456`.

### 4. Connect the real car

In `.env`, set `BLUELINK_IMPL=python` and fill in `MYBLUELINK_USERNAME`, `MYBLUELINK_PASSWORD` and `MYBLUELINK_PIN`. Then run `docker compose up -d --force-recreate api` and sign in from the dashboard.

Start by reading the status, then try **lock** before any other command. If Hyundai refuses the password or the PIN, fix `.env` before trying again: repeated failures lock the account.

---

## Tests

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
```

Tests use an in-memory SQLite database. Set `TEST_DATABASE_URL` to an **empty, disposable** PostgreSQL database to run them there: its tables are dropped each time.

See [API_REFERENCE.md](API_REFERENCE.md), [ARCHITECTURE.md](ARCHITECTURE.md) and [SECURITY.md](SECURITY.md).

---

## Author

**Jimmy Lavoie**  
Backend / Full-stack Developer  
GitHub: https://github.com/geemeetheway  
Website: https://jimmylavoie.com
