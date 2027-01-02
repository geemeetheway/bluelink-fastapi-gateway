# Bluelink FastAPI Gateway — Architecture Documentation

This document describes the internal architecture of the **Bluelink FastAPI Gateway**, the roles of each component, and how new features should integrate with the system.

---

# 🏛 High-Level Architecture

```
            ┌──────────────────────────────────────────┐
            │     React dashboard (frontend-react)      │
            │               or external apps            │
            └──────────────────────────────────────────┘
                             │ REST API
                             ▼
                ┌──────────────────────────────┐
                │         FastAPI API          │
                │  (app/api/v1/routes_*.py)    │
                └──────────────────────────────┘
                             │ Calls services
                             ▼
           ┌────────────────────────────────────────┐
           │               Services Layer            │
           │   (business logic + Bluelink wrapper)  │
           └────────────────────────────────────────┘
                             │ Uses ORM models
                             ▼
           ┌────────────────────────────────────────┐
           │       SQLAlchemy ORM Models            │
           │             (app/db/models)            │
           └────────────────────────────────────────┘
                             │ Via SessionLocal
                             ▼
           ┌────────────────────────────────────────┐
           │              PostgreSQL DB              │
           └────────────────────────────────────────┘

             Alembic handles database migrations.
```

---

# 📦 Directory Responsibilities

## `app/main.py`
- Creates FastAPI application  
- Registers routers  
- Serves the compiled React page, on the same address as the API  
- Starts the automatic status read  

---

## `app/api/v1/*`
Contains the public HTTP endpoints.  
Each router handles:

- Request validation (via Pydantic schemas)
- Calling the services layer
- Returning clean API responses

Routers *must never* contain business logic directly.

---

## `app/services/*`
Contains reusable business logic and external integrations, for example:

- Vehicle CRUD logic  
- Vehicle status processing  
- Hyundai Bluelink communication (`telematics/`)  
- Automatic periodic read (`sync.py`)

This layer isolates the domain logic from HTTP concerns.

---

## `app/schemas/*`
Pydantic v2 schemas used for:

- Validating incoming data  
- Serializing outgoing responses  
- Ensuring strong typing  

---

## `app/db/models/*`
SQLAlchemy declarative models that represent database tables.

Example:

```python
class Vehicle(Base):
    __tablename__ = "vehicles"

    id = Column(Integer, primary_key=True)
    vin = Column(String, unique=True, index=True)
```

---

## `app/db/session.py`
Provides the database session factory:

```python
SessionLocal = sessionmaker(...)
```

The API layer injects a session via FastAPI dependencies.

---

## `alembic/`
Includes:

- `env.py` (migration runtime configuration)
- `versions/*.py` (generated migration scripts)

Developers should follow this workflow:

```bash
alembic revision --autogenerate -m "your message"
alembic upgrade head
```

---

# 🧠 Domain Entities

### Vehicle
Represents a car associated with a user or account.

Fields include:

- `external_id`
- `vin`
- `nickname`
- `is_active`

### VehicleStatus
Stores time‑series status snapshots:

- battery, range, charging and charge limits  
- doors, climate, odometer, location  
- `openings`: what is open, by name; a missing name was not reported  
- raw Hyundai answer, for diagnosis  

### Eco-driving score
Nothing is stored: `app/services/eco.py` computes it from `DailyDriving`, which keeps the split given by Hyundai. Similar days are picked in equal numbers on each side of the temperature, otherwise the coldest days would only be compared with milder ones and look bad. Days less than a week apart are never compared, because cold comes in waves and a bad week would hide itself. Medians keep one odd day from moving the others.

### Loss while parked
Computed from the readings by `app/services/standby.py`, never stored. A stay is a run of readings with the same odometer; only the intervals where the car rests at both ends count. Each interruption adds one point of rounding to the margin. Stays already unusual for any car are left out of the reference, so a lasting problem does not become normal. Parked days get a temperature through a `DailyDriving` row with no distance, which averages ignore.

### Prediction
One row per day, written in the evening by `app/services/tomorrow.py`. It keeps the consumption before correction, so the correction learned from past days does not feed on itself. The reminder to plug in and the page use the same function, and the reminder replaces the row with what it announced.

### PublicCharge and ChargeReceipt
Charging sessions are computed from the readings and never stored, so a payment cannot point to one. `app/services/public_charges.py` attaches each payment to the closest session in time, never one at home, and turns the others into sessions of their own. Every total then counts them without a special case.

### Importing a file of charging sessions
`app/services/transaction_file.py` turns any CSV file into a table, then recognizes its columns by title and by content; it knows no network. `app/services/charge_import.py` compares each line with the payments and sessions already there. The same function shows the result and saves it, so what is added is what was shown. Each imported payment keeps the SHA-256 of its line (`import_key`), unique per vehicle, which survives a correction of the amount; when the file itself changes, the minute and the amount recognize it. An ambiguous date, such as 03/04/2026, is never guessed: the import is refused until someone answers.

### MaintenanceReceipt and the resale file
Documents of the maintenance log have their own table, so lists never load them. `app/services/receipts.py` and `app/api/v1/receipt_files.py` check and serve them, as for public charging.

`app/services/resale.py` gathers the chosen data in one object, and `app/services/resale_pdf.py` only lays it out: what is missing from that object cannot end up in the file. The layout runs twice, because the page numbers of the documents depend on the length of the rest. PDF documents are inserted untouched with `pypdf`; one that cannot be read is listed as such instead of stopping the file. The font comes from the same package as the page, as static files, since a PDF needs a fixed weight.

### Trip planner
No table: a plan is computed on request and forgotten. `app/services/routing.py` prepares the map in a thread and runs Valhalla as a separate program for each route, so a crash or a lack of memory never takes down the process that commands the car; the module is never imported. The new map replaces the old one only once it is complete. In Docker it lives in its own volume.

`app/services/trip_planner.py` walks the stations in order along the direct route and keeps, at each one, the arrivals worth continuing: more battery, or a better score, where money and time are added at $5 an hour when relaxed and $30 when hurried. Distances between stations are first estimated, then every leg of the winning plan is measured on the real road and the search runs again with what was learned, until it only uses measured legs. Levels are rounded down. `fast_charge.py` computes time and price one percent at a time, since both depend on the power the battery accepts at that level.

### ParkingSpot
Where the car is parked now: one row per vehicle, erased when it leaves. `app/services/parking.py` follows the opposite rule from commands: in doubt, the reminder stays and the alert goes out. A reading taken before the arrival shows a lower odometer, so the distance the car could have driven before parking is never taken for a departure. `alerted_for` holds the alert time already honoured, so a new time is due by itself even if it is chosen while the previous alert is leaving.

### CarWash
One row per vehicle, from the first check to the moment it is dismissed. `app/services/wash.py` never answers "closed" in doubt: the reading must be newer than the last one known when the user asked (`seen_at`), made after the request, and less than five minutes old. Each route and the page compute freshness again, so an old answer cannot linger. Readings without a time from Hyundai carry no `openings`.

### Reading pace
`app/services/pace.py` decides how often each car is read, and `sync_due` in `sync.py` reads those whose turn has come. The turn is counted before the reading, so a failure waits for the next one. The dates of the last readings and the slowdowns live in memory: a restart begins at the usual pace.

### Zones
Zones live in the settings of the vehicle. `app/services/zones.py` computes the watched hours and the position of the car; the rule in `automations.py` remembers, for each zone the car is in, the odometer of the last reading inside. It compares the latest stored reading every minute, so a position filled in later for the same reading still counts.

The Canadian client of `hyundai_kia_connect_api` asks for the position only when the odometer has grown, and keeps the old one if that request fails. `HyundaiProvider` then reports the position as unknown and allows one more attempt, no more, because each attempt sends the PIN.

### Calendar
`app/services/agenda.py` keeps the next appointments in memory only, in one reader shared by the background task and the page. `recurring-ical-events` expands the repetitions, with their exceptions and time zones. The plan is computed again each minute from that reading, so there is nothing to keep in step when an appointment moves. The state of the vehicle only remembers the times already handled, for a day, and `preheat_until`, set by every automatic preheating, which keeps two rules from serving the same departure.

### Home Assistant
`app/services/home_assistant.py` describes the entities and computes their values; `mqtt_bridge.py` holds the connection. The values are computed from the database, not from the events: the last reading, corrected by the commands confirmed since, wherever they came from. A command still waiting shows as such for two minutes, then as unknown. Every ten seconds, and at once after a command, one thread compares what Home Assistant should know with what was already sent, and sends only the difference. That same thread runs the commands one by one, so two requests from Home Assistant never reach the car together. The MQTT session is new at each connection: a command sent while the gateway was away is lost rather than carried out later. The last will of the connection makes everything unavailable if this computer disappears.

### FamilyAccess
A person who can see the car and nothing else. `routes_family.py` has its own key check and does not receive the Hyundai provider, so this page cannot reach the car even by mistake. `tests/test_family.py` tries a family key on every route of the API: a new route is covered without changing the test.

---

# 🔌 Hyundai Bluelink

`app/services/telematics/base.py` defines `TelematicsProvider`, the only contract known by the rest of the application. `BLUELINK_IMPL` selects the implementation:

- `mock` → `demo.py`, a simulated car
- `python` → `hyundai.py`, the real car through `hyundai_kia_connect_api`

Design points:

- The Hyundai session lives in the memory of the process: run **one** API worker only.
- The session token is saved in `data/bluelink_session.json`, without the password or the PIN.
- When Hyundai refuses a sign-in, the session is dropped and nothing retries by itself, to avoid locking the account.
- The automatic read uses Hyundai's cached status and never wakes the car.

Every call goes through `RecordingProvider` (`app/services/operations.py`), a wrapper that writes the time, duration and result of each read, wake, command and sign-in to the `operations` table. The rest of the code does not log anything itself. If the log cannot be written, the command still goes through.

# ⏱ Background task

`app/services/sync.py` runs every minute inside the API process: timed rules first, then the periodic read. The rules live in `app/services/automations.py` and follow four principles:

- off until the user turns them on;
- a command is recorded as tried **before** it is sent, so a restart never repeats it;
- when in doubt (weather unavailable, unknown state), do nothing;
- every action leaves a line in the `events` table.

Charging sessions (`history.py`), trip estimates (`trip_estimate.py`) and battery capacity (`battery_health.py`) are computed on demand from the stored readings, not stored.

Trips are the exception (`trips.py`): they are stored when a new reading arrives, so that one can be erased. Hyundai repeats the last position until the car moves, so an erased reading is marked `position_erased` and later reads never fill it again.

The 12 V watch (`battery_12v.py`) runs first after each reading, because the other rules obey the pause it decides. A pause blocks what wakes the car without being asked: preheating, the unlocked-doors check and changes to the night window. It never blocks charging or a command sent by a person. One fall gives one alert, until the lowest level stays normal for two days or drops by another 10 points.

Safety recalls are split in two. `transport_canada.py` only reads the service: it raises `Unavailable` for any missing or unreadable answer, so that a failure can never look like "no recall". `recalls.py` keeps what is known, per vehicle: a known recall never disappears, `announced_at` is written before the alert is sent, and the answers about this car are only ever entered by a person. Its progress lives in `recall_checks`, apart from the memory of the automations, because a slow call must not overwrite it.

Maintenance (`maintenance.py`) stores only what a person entered: items, sets of tires and the log. Due dates and kilometres per set are computed from the log and the odometer each time, never stored, so correcting one line corrects everything. A tire change is a line in the log that names a set. Reminders compare a signature (last time, interval, state) with the one already announced: a new alert goes out only when it changes.

Storm mode (`storm.py`) computes, and the automations act. The evening forecast is only an announcement: the decision is made at the earlier time, with a fresh forecast, or the evening one if it is missing. Whenever it does not act, for any reason, the usual preheating runs as if storm mode did not exist. The usual time is skipped only once the car has confirmed the early session. Cancelling one night is a setting rather than automation memory, so that a running automation cannot overwrite it.

The evening reminder to plug in decides once per evening. The stored reading is checked first, at no cost; only a car that should be plugged in leads to one read of Hyundai's servers and one forecast. The evening is marked as done before these calls, so a failure never repeats them every minute.

Plugged in but not charging (`charge_watch.py`) is worked out from the readings since the car was plugged in, whose first one identifies the plug-in. Both schedules count, the one this app wrote and the one read from the car (`charge_schedule_*`): while either says to wait, nothing is checked. An alert based on an old reading says so instead of claiming the car is not charging.

Night charging (`charge_plan.py`) never starts or stops a charge. It writes a window into the car, always at least the night the user chose, and rewrites it only when that window is not enough: at most 10 times a day, one hour apart after a failure, 24 hours after a refused PIN.

---

# 📐 Architectural Principles

1. **Single Responsibility Principle**  
2. **Separation of Concerns**  
3. **Dependency Injection** via FastAPI  
4. **Single API process**, since the Hyundai session is kept in memory  
5. **Migrations-driven DB evolution** using Alembic  
6. **Docker-first deployment**  

---

# 🚀 Deployment Overview

You run the full stack using:

```bash
docker compose up --build
```

Services included:

- `bluelink-api` (FastAPI app)
- `bluelink-db` (PostgreSQL 16)

Environment variables come from `.env`.

---

# 📅 Future Roadmap

- OAuth2/JWT authentication  
- Redis caching  
- WebSocket real-time events  
- Notifications on status change  
- Multi-user support
