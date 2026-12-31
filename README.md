# Bluelink FastAPI Gateway

> [!WARNING]
> **Unofficial project, used at your own risk.** It is not made, approved or supported by Hyundai.
>
> This `main` branch is a demonstration that does not talk to a real car, and its API has no access key. The version that connects to a Hyundai is on the [`develop`](https://github.com/geemeetheway/bluelink-fastapi-gateway/tree/develop) branch, still in progress. The points below apply to it:
>
> - It uses an unofficial connection. Hyundai can change or block it at any time, and could suspend an account. Read the Bluelink terms of use and decide for yourself.
> - It sends real commands to a real car, unlocking included. Check the car itself whenever safety or theft is at stake.
> - Alerts can be late or missing. Do not rely on them for safety, a recall or a deadline.
> - Host it yourself, for your own car. Never hand your Hyundai credentials to someone else's server, and never expose yours to the Internet.
>
> The software comes without any warranty: see [LICENSE](LICENSE).

<details>
<summary><strong>Avertissement en français</strong></summary>

**Projet non officiel, à utiliser à vos risques.** Il n'est ni conçu, ni approuvé, ni soutenu par Hyundai.

Cette branche `main` est une démonstration : elle ne communique pas avec une vraie voiture, et son API n'a pas de clé d'accès. La version qui se connecte à une Hyundai est sur la branche [`develop`](https://github.com/geemeetheway/bluelink-fastapi-gateway/tree/develop), encore en travaux. Les points suivants la concernent :

- Il utilise une connexion non officielle. Hyundai peut la changer ou la bloquer en tout temps, et pourrait suspendre un compte. Lisez les conditions d'utilisation de Bluelink et décidez vous-même.
- Il envoie de vraies commandes à une vraie voiture, y compris le déverrouillage. Vérifiez la voiture elle-même quand la sécurité ou le vol est en jeu.
- Les alertes peuvent arriver en retard, ou ne pas arriver. Ne comptez pas sur elles pour la sécurité, un rappel ou une échéance.
- Hébergez-le vous-même, pour votre propre voiture. Ne donnez jamais vos identifiants Hyundai au serveur de quelqu'un d'autre, et n'exposez jamais le vôtre à Internet.

Le logiciel est fourni sans aucune garantie. Seul le texte anglais de la [licence](LICENSE) fait foi.

</details>

Backend demonstration project built with **Python**, **FastAPI**, **SQLAlchemy**, **Alembic** and **PostgreSQL**.

The goal of this project is to model a simple **vehicle telemetry gateway** inspired by Hyundai / Kia Bluelink (E-GMP platform).  
It exposes a REST API to manage vehicles and their status over time (battery level, doors lock state, odometer, etc.).

This project is also used as a **portfolio piece** to showcase backend skills aligned with stacks similar to:

- Python / FastAPI
- SQLAlchemy + Alembic
- PostgreSQL
- Docker / Docker Compose
- Clean service / router / schema separation

---

## Features

- FastAPI application with a clear modular structure:
  - `app/core` → configuration
  - `app/db` → SQLAlchemy models, session management, Alembic integration
  - `app/schemas` → Pydantic v2 schemas (from_attributes)
  - `app/services` → business logic / service layer
  - `app/api/v1` → API routers and endpoints
- SQLAlchemy ORM models:
  - `Vehicle`
  - `VehicleStatus`
- Alembic migrations:
  - Initial schema migration applied automatically on startup
- PostgreSQL database running in Docker
- REST API endpoints:
  - Health check
  - CRUD-like operations for vehicles
  - Creation and history of vehicle status (telemetry)
- Ready for extension:
  - Integration with real external Bluelink-like APIs
  - Authentication (JWT)
  - Background tasks and data pipelines

---

## Tech Stack

- **Language**: Python 3.12
- **Web framework**: FastAPI
- **ORM**: SQLAlchemy
- **Migrations**: Alembic
- **Database**: PostgreSQL 16
- **Containerization**: Docker & Docker Compose
- **Configuration**: `.env` + Pydantic Settings
- **Schemas**: Pydantic v2 (`ConfigDict(from_attributes=True)`)

---

## Architecture Overview

```
app/
├─ api/
│  └─ v1/
│     ├─ routes_health.py      # Health check endpoint
│     └─ routes_vehicles.py    # Vehicle + status endpoints
├─ core/
│  └─ config.py                # Settings, DATABASE_URL, API prefix, etc.
├─ db/
│  ├─ base.py                  # Base model
│  ├─ models/
│  │  ├─ vehicle.py            # Vehicle model
│  │  └─ vehicle_status.py     # VehicleStatus model
│  └─ session.py               # SessionLocal, get_db dependency
├─ schemas/
│  └─ vehicle.py               # Pydantic v2 schemas (Vehicle, VehicleStatus)
├─ services/
│  └─ vehicles.py              # Business logic for vehicles and statuses
└─ main.py                     # FastAPI application, routers wiring

alembic/
├─ env.py                      # Alembic configuration
└─ versions/
   └─ c9a8516ab1ca_init_schema.py  # Initial schema migration
```

---

## Getting Started (Docker)

### Prerequisites

- Docker
- Docker Compose

### 1. Environment variables

Create a `.env` file at the project root:

```env
API_V1_STR=/api/v1
DATABASE_URL=postgresql+psycopg2://postgres:postgres@db:5432/bluelink
```

> Note: in a real deployment, credentials would be stored in a secure secrets manager or environment variables, not committed.

### 2. Build and run with Docker Compose

From the project root:

```bash
docker compose up --build
```

This will:

- start a PostgreSQL 16 instance (`db` service)
- build and start the FastAPI app (`api` service)
- apply Alembic migrations on startup
- expose the API on port `8000`

### 3. Open API docs

Once running, open your browser at:

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

---

## API Endpoints

### Health Check
**GET** `/api/v1/health`

---

### Vehicles

**POST** `/api/v1/vehicles`  
Create a vehicle.

**GET** `/api/v1/vehicles`  
List vehicles.

**GET** `/api/v1/vehicles/{vehicle_id}`  
Get a vehicle by ID.

---

### Vehicle Status (Telemetry)

**POST** `/api/v1/vehicles/{vehicle_id}/status`  
Create a new status entry.

**GET** `/api/v1/vehicles/{vehicle_id}/statuses`  
List all statuses.

**GET** `/api/v1/vehicles/{vehicle_id}/status/latest`  
Get the latest known status.

---

## Possible Next Steps

- External Bluelink API integration  
- Background polling tasks  
- JWT authentication  
- GitHub Actions CI/CD  
- PostGIS for geolocation  

---

## License

[MIT](LICENSE): anyone may use, change and share this code, provided the copyright notice stays with it. The libraries it installs keep their own licenses.

Hyundai, Kia, Bluelink and IONIQ are trademarks of their owners. They are named here only to say which cars and service this project relates to.

---

## Author

**Jimmy Lavoie**  
Backend / Full-stack Developer  
GitHub: https://github.com/geemeetheway  
Website: https://jimmylavoie.com
