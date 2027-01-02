# Security Policy — Bluelink FastAPI Gateway

This document describes the security considerations and guidelines for running and extending the **Bluelink FastAPI Gateway**.

> ⚠️ Important: This project is a personal/portfolio backend and must be secured properly before any production use.

---

## Supported Versions

Security fixes are only guaranteed for the latest main branch of this repository.  
Older commits may contain outdated dependencies or vulnerable configurations.

---

## Secrets Management

The application uses environment variables (e.g. `.env`) to configure:

- `API_KEY`
- `DATABASE_URL`
- `MYBLUELINK_USERNAME`, `MYBLUELINK_PASSWORD`, `MYBLUELINK_PIN`

The file `data/bluelink_session.json` holds the Hyundai session token. It gives access to the car: it is ignored by Git and readable by its owner only.

**Guidelines:**

- Never commit `.env` files or secrets into Git repositories.
- Use `.gitignore` to exclude local configuration files.
- In production, use:
  - Docker secrets
  - Environment variables managed by the hosting platform
  - A secrets manager (e.g. AWS Secrets Manager, Vault)

---

## Authentication & Authorization

Current state:

- Every route except `/api/v1/health` requires the `X-API-Key` header.
- Routes under `/api/v1/admin` require `ADMIN_API_KEY`, which does not command the car.
- `ASSIST_API_KEY`, meant for phone shortcuts, only opens `/assistant/say`: read, lock and climate, never unlock. Its answers can name your saved destinations.
- `READ_API_KEY`, meant for the widget, only opens `/widget`: battery, range and doors, without the position.
- Home Assistant has no key: the gateway signs in to its MQTT server, with the login in `.env`. **Anyone who can write to that server can lock the car, run the climate and control charging**, and unlock it if you turned that on (`home_assistant.allow_unlock`, off by default). Create a login for this gateway alone. Commands kept by the server, older than two minutes or beyond 12 an hour are dropped.
- A family key only opens `/family`. There is one per person, 256 random bits, created in the administration page and shown once. The database keeps its SHA-256 fingerprint, and the data export leaves that out. It is looked up on every request, so a removed access stops at once. The position is left out of the answer unless it is turned on for that person.
- The buttons of a parking alert work from a locked phone, without an API key. Each alert carries its own random token, encrypted for the device. It can only extend or cancel that reminder, works once, and stops working as soon as the reminder changes. The database keeps its fingerprint only.
- If two keys from `.env` are identical, everything answers 503.
- Without an `API_KEY` of at least 16 characters, those routes answer 503.
- Docker publishes the API and the database on `127.0.0.1` only.

The family link carries its key after the `#`, a part of the address that browsers do not send to the server. The page stores the key on the device and removes it from the address bar. The message you sent still contains it: anyone who reads that message and can reach your computer sees the car, until you remove the access.

Someone you share the computer with reaches the same address as you, so only the keys separate them from the commands. Attempts are not limited: use long random keys, and limit what invited people can reach, as the README explains.

This protects a gateway used at home by one person and the family they invite. **Anyone with `API_KEY` can unlock the car.** Do not expose the gateway to the Internet as is; for remote access, use a private network such as Tailscale (see the README), and never `tailscale funnel`. A public deployment would also need HTTPS, per-user accounts and rate limiting.

---

## Personal Data

The database keeps the car's positions, which reveal where you live and your habits. It stays on your computer. Four things leave it, only if you turn them on or ask for them:

- the position rounded to about 10 km, sent to Open-Meteo for the weather;
- alerts, encrypted for your device, through its browser's push service (Google for Chrome);
- the state of the car, without its position or serial number, sent to your own Home Assistant, whose MQTT server keeps the last one;
- the area shown on the maps of trips and zones, since their images are requested from OpenStreetMap by your browser.

The trip planner computes routes on this server. The departure, destination and stops are sent in the body of the requests, so they stay out of the server's logs, and nothing of a trip is stored, except the time of a departure you ask to preheat. Searching a destination by name sends that text, and nothing else, to Nominatim (OpenStreetMap); set `GEOCODER_URL=off` to choose on the map only. With the weather on, the departure, rounded to about 10 km, goes to Open-Meteo; the destination does not. Showing the trip on the map requests images of that area from OpenStreetMap, and opening it in Google Maps gives Google the destination and the stops: both need a tap. The button that opens the app of a charging network sends it nothing: the address is only copied to your clipboard. Any web page can use the same link of the Android widget, but it only opens one of two apps written in `Apps.java`. The list of chargers is downloaded whole.

The calendar address in `.env` is a secret that opens the whole calendar. It is never logged, returned by the API or included in an error message, and it must use HTTPS. Titles and times stay in the memory of the server, and the title is shown in the app. Nothing of an appointment is written in the database or the journal, except its start time: for a day once it is handled, or in the settings if you cancel its preheating.

The weekly check for safety recalls is on by default, but it only sends the make and model year to Transport Canada. The serial number is never sent: the page copies it, and you paste it into Hyundai's tool yourself.

Receipts can show a name, a place or part of a card number. They need the main API key, are checked by their content rather than their name, and are never cached. Photos sent from the page lose their hidden data, including the position; a PDF, or a file sent directly to the API, is stored as is. The same goes for the documents of the maintenance log.

The resale file is made on request and never stored. `app/services/resale.py` picks what goes into it, and positions, trips, charging networks, costs, notes and the nickname of the car are not handed to the page layout. The serial number and the documents of the log need an explicit choice each time. Photos are re-encoded, which drops their hidden position, but what a document shows is not checked: it may hold a name, an address or the serial number. Titles of the log and names of tires are copied as written.

Watched zones are places you saved, like your home: they are kept until you remove them, whatever the retention. The alert, the journal and the state of the rule hold the name of the zone and the time, never a position.

An imported file of charging sessions is read in memory and not kept. Only the date, amount, energy and place of each session are stored, with a fingerprint of the line to recognize it later.

A saved parking spot is erased when the car leaves. Its position and note are never written in the journal. The note is part of the alert, so it can show on a locked screen. Opening the walking directions sends the spot to Google Maps.

Erase one trip or all of them from **Historique → Trajets**, or set how long positions are kept. This also removes them from the stored readings, together with Hyundai's raw answer. Database backups you made yourself are not touched.

`data/push_key.pem` identifies this server to that service. It is ignored by Git and readable by its owner only.

---

## Transport Security (HTTPS/TLS)

For local development:

- HTTP (`http://localhost:8000`) is acceptable.

The connection to the MQTT server is not encrypted by default: on a home network, other devices could read the login and the state of the car. If your server supports TLS with a recognized certificate, set `MQTT_TLS=true` and its port. Never open that server to the Internet.

For any remote deployment:

- Use HTTPS termination (reverse proxy such as Traefik, Nginx or a cloud load balancer).
- Ensure TLS certificates are valid and auto-renewed (e.g. Let’s Encrypt).

The FastAPI application should normally run behind a reverse proxy rather than being exposed directly.

---

## Database Security

- Use separate PostgreSQL users and strong passwords.
- Restrict network access to the database (only from the application / internal network).
- Do not expose the database port (5432) to the public Internet.
- Use migrations (Alembic) instead of manual schema changes.

In Docker setups, prefer:

- An internal Docker network for app ↔ DB communication.
- No external port mapping for PostgreSQL in production.

---

## Dependencies

The project relies on Python dependencies listed in `requirements.txt`.

Recommendations:

- Regularly update dependencies to benefit from security fixes.
- Use tools like `pip-audit` or `safety` to scan for vulnerable packages.
- Pin dependency versions to avoid unexpected breaking changes.

Example:

```bash
pip install --upgrade pip
pip install pip-audit
pip-audit
```

---

## Logging & Monitoring

- Avoid logging sensitive data (access tokens, API keys, personal data).
- Log only what is necessary for debugging and observability.
- For production, integrate with:
  - Centralized logging (e.g. ELK, Loki)
  - Metrics (e.g. Prometheus + Grafana)
  - Alerting on errors and abnormal traffic patterns

---

## Reporting a Vulnerability

If you discover a vulnerability or security issue in this project:

- Do **not** open a public GitHub issue with sensitive details.
- Instead, contact the maintainer privately (e.g. via email or private message).

Provide as much detail as possible:

- Description of the vulnerability
- Steps to reproduce
- Potential impact
- Suggested fix if you have one

The maintainer will:

1. Acknowledge receipt.
2. Investigate the issue.
3. Prepare a fix and release a patch.
4. Optionally credit you if you wish.

---

## Hardening Checklist (Before Production)

If this gateway is ever deployed for real-world use:

- [ ] Use HTTPS everywhere
- [x] Add authentication on all endpoints (shared API key)
- [ ] Rotate and protect all secrets (DB, tokens, keys)
- [ ] Restrict database access (network + credentials)
- [ ] Configure proper CORS policies
- [ ] Add rate limiting / basic DDoS protection
- [ ] Enable structured logging and monitoring
- [ ] Keep dependencies up to date
