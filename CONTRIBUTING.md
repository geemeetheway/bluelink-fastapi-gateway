# Contributing to Bluelink FastAPI Gateway

Thank you for your interest in contributing to **Bluelink FastAPI Gateway**!  
This project aims to provide a clean, modern, extensible backend gateway for interacting with Hyundai/Kia Bluelink APIs, built with **FastAPI**, **SQLAlchemy**, **Alembic**, and **Docker**.

---

## 🧭 Project Structure Overview

```
app/
 ├── api/          # FastAPI routers (HTTP endpoints)
 ├── core/         # Settings, configuration, startup logic
 ├── db/           # Database models, migrations, sessions
 ├── schemas/      # Pydantic schemas
 ├── services/     # Business logic and Bluelink API wrappers
 └── main.py       # FastAPI entrypoint
```

---

## 🧱 How to Contribute

### 1. Fork the repository  
Create your own fork on GitHub to work independently.

### 2. Clone and set up your environment

```bash
git clone https://github.com/YOUR_USER/bluelink-fastapi-gateway.git
cd bluelink-fastapi-gateway
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Work goes to the `develop` branch. `main` only receives what is ready for release.

### 3. Use Docker during development

```bash
docker compose up --build
```

### 4. Run Alembic migrations

```bash
alembic upgrade head
```

### 5. Code Format & Quality

**ruff** handles formatting, linting and import order. Before submitting your changes:

```bash
ruff format .
ruff check .
```

### 6. Testing

```bash
pytest -q
```

### 7. Commit & Push

Follow commit naming conventions:

```
feat: add new VIN validation logic  
fix: correct status update endpoint  
docs: update API usage  
refactor: clean service architecture  
```

### 8. Submit a Pull Request to `develop`

Explain:

- what the change does  
- why it is needed  
- how to test it  

By contributing, you agree that your work is shared under the project's [MIT license](LICENSE).

Never include credentials, a PIN, a token, a real serial number or a position, in code, tests, issues or screenshots.

---

## 🧩 What You Can Work On

- Seat heating and scheduled charging
- Per-user accounts
- Improve error handling
- Implement rate limiting
- Add Redis caching layer

---

## ❤️ Code of Conduct

Be respectful, constructive, and collaborative.  
All contributions are reviewed with kindness and professionalism.

---

Thank you for helping improve the project!
