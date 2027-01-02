# API Reference — Bluelink FastAPI Gateway

Base URL (local): `http://localhost:8000/api/v1`. Interactive documentation: `http://localhost:8000/docs`.

Every route except `GET /health` requires the header `X-API-Key`, set to the `API_KEY` value from `.env`. Routes under `/admin` require `ADMIN_API_KEY` instead, `GET /family` a family key, and `POST /parking/alert` the token of an alert.

## Connection to Hyundai

| Route | Purpose |
|---|---|
| `GET /bluelink` | Connection state; makes no call to Hyundai |
| `POST /bluelink/login` | Sign in with the `.env` credentials; may answer `code_required: true` |
| `POST /bluelink/code/send` | `{"method": "email"}` or `{"method": "sms"}` |
| `POST /bluelink/code/verify` | `{"code": "123456"}` |
| `POST /bluelink/vehicles/import` | Add or update the vehicles of the account |

## Vehicles and status

| Route | Purpose |
|---|---|
| `GET /vehicles` | List vehicles |
| `POST /vehicles` | Add one by hand: `external_id`, `vin`, `nickname`, all optional |
| `GET /vehicles/{id}` | Read one vehicle |
| `GET /vehicles/{id}/status/latest` | Last stored status; makes no call to Hyundai |
| `GET /vehicles/{id}/statuses?limit=100` | History, newest first |
| `POST /vehicles/{id}/status/refresh` | Read from Hyundai's servers and store |
| `POST /vehicles/{id}/status/refresh?wake_car=true` | Ask the car itself: slower, and draws on the 12 V battery |

In a status, `null` means that Hyundai did not provide the value. `timestamp` is when the car reported the status, in UTC. A reading is stored once: refreshing before the car reports again updates it.

## Commands

Each command answers `202` with an `action_id`. Follow it with `GET /vehicles/{id}/commands/{action_id}` until `state` is no longer `pending`: `success`, `failed` or `unknown`.

| Route | Body |
|---|---|
| `POST /vehicles/{id}/commands/lock` | none |
| `POST /vehicles/{id}/commands/unlock` | none |
| `POST /vehicles/{id}/commands/climate/start` | `{"temperature": 21, "duration_minutes": 10, "defrost": false, "heated_wheel": false}` |
| `POST /vehicles/{id}/commands/climate/stop` | none |
| `POST /vehicles/{id}/commands/charge/start` | none |
| `POST /vehicles/{id}/commands/charge/stop` | none |
| `POST /vehicles/{id}/commands/charge/limits` | `{"ac": 80, "dc": 80}` |

Temperature: 17 to 27 °C, in steps of 0.5. Duration: 1 to 30 minutes. Charge limits: 50 to 100 %, in steps of 10.

## Voice

`POST /assistant/say` with `{"text": "verrouille l'auto", "vehicle_id": 1}` (`vehicle_id` is optional) understands the sentence, acts, and answers once the car has confirmed, up to about 90 seconds later:

```json
{"ok": true, "intent": "lock", "needs_confirmation": false, "message": "C'est fait, la voiture est verrouillée."}
```

It accepts `API_KEY` or `ASSIST_API_KEY`. A request to unlock is never carried out: it answers `needs_confirmation: true`. When in doubt, it does nothing and asks to repeat.

For the arrival time at a saved destination, `message` is meant for the driver and `share` holds the text to send to someone. Nothing is sent by the server.

## Widget

`GET /widget` returns the last stored status: `name`, `battery_level`, `range_km`, `doors_locked`, `is_charging` and `read_at`. It makes no call to Hyundai, and accepts `API_KEY`, `ASSIST_API_KEY` or `READ_API_KEY`. The last one opens no other route.

## Home Assistant

`GET /home-assistant` returns `configured` (`MQTT_HOST` is set), `connected` and `problem`, in French, when the connection does not work. The setting `home_assistant.allow_unlock` of `PUT /vehicles/{id}/settings` is `false` by default.

The rest goes through MQTT, always with the number of the vehicle. Messages from the gateway are retained.

| Topic | Content |
|---|---|
| `homeassistant/device/bluelink_1/config` | The device and its entities, for the automatic discovery of Home Assistant |
| `bluelink/1/state` | One JSON object with every value; `null` means unknown |
| `bluelink/1/available` | `offline` when the values can no longer be trusted |
| `bluelink/status` | `offline` when the gateway stops or disappears |
| `bluelink/1/command/lock` | Received: `LOCK` or `UNLOCK` |
| `bluelink/1/command/climate`, `bluelink/1/command/charge` | Received: `ON` or `OFF` |
| `bluelink/1/command/temperature` | Received: 17 to 27, in steps of 0.5 |

A retained command is ignored. In `state`, `result` and `outcome` say what became of the last command received.

## Family

`GET /family` opens only with a family key, which opens no other route. It makes no call to Hyundai. It returns `person` and `cars`, the last stored reading of each visible car: `name`, `battery_level`, `range_km`, `charge_limit`, `is_charging`, `is_plugged`, `remaining_charge_minutes`, `doors_locked`, `read_at`, `latitude` and `longitude`. The last two are `null` unless the position is shared with that person.

## History, settings and alerts

| Route | Purpose |
|---|---|
| `GET /vehicles/{id}/history/charges?days=90` | Estimated charging sessions and monthly totals |
| `GET /vehicles/{id}/history/consumption?days=90` | Consumption per day and by temperature |
| `GET /vehicles/{id}/history/eco` | Eco-driving score for the last 30 days, per week, per month and per day, with the four causes in kWh per 100 km, and where the energy goes |
| `GET /vehicles/{id}/history/battery?days=730` | Estimated battery capacity per month |
| `GET /vehicles/{id}/history/standby` | Loss while parked: usual percentage and kWh per day, by temperature, and the last stays of 8 hours or more, with `unusual` |
| `GET /vehicles/{id}/history/battery-12v?days=90` | 12 V battery: `ok`, `falling`, `check`, `low` or `unknown`, usual level, pause, and lowest level per day |
| `GET /vehicles/{id}/trip-estimate?distance_km=240` | Is the battery charged enough? `enough`, `tight`, `short` or `null` |
| `GET /vehicles/{id}/tomorrow?destination=` | Is the battery enough for the next day? `verdict` is `enough`, `tight`, `plug`, `raise` (the limit, up to `charge_to`) or `short`; `null` with the reason in `missing`. Also what it rests on, and the last predictions next to what happened. Without `destination`, the one saved in `tomorrow` in the settings counts; an empty one means the usual day |
| `GET /vehicles/{id}/arrival?distance_km=50&duration_minutes=40` | Arrival time, battery level expected, and a message ready to send. Optional: `leave_in` in minutes, `place` to name the destination, `battery=false` to leave it out |
| `GET /vehicles/{id}/reports?months=13` | One report per month, newest first |
| `GET /vehicles/{id}/trips?days=90` | Trips deduced from the odometer, newest first |
| `GET /vehicles/{id}/trips/export?days=730` | The same as CSV, for a French Excel: `;` and decimal comma |
| `DELETE /vehicles/{id}/trips/{trip_id}` | Erase one trip and the position where it ended |
| `DELETE /vehicles/{id}/trips` | Erase every trip and every stored position |
| `GET /vehicles/{id}/recalls` | Safety recalls for the model, the answer noted for this car, and the date of the last successful check |
| `POST /vehicles/{id}/recalls/check` | Ask Transport Canada now, at most once a minute. Sends the make and model year only |
| `PUT /vehicles/{id}/recalls/{number}` | Note Hyundai's answer: `{"answer": "clear"}`, `"to_repair"`, or `{"answer": "repaired", "repaired_on": "2025-02-14"}`; `null` erases it |
| `POST /vehicles/{id}/recalls/vin-check` | Note that the serial number was checked today; `409` while a recall has no answer |
| `GET /vehicles/{id}/maintenance` | What is due (`ok`, `soon`, `late`), kilometres per set of tires, season change, and the log |
| `POST /vehicles/{id}/maintenance/items`, `PUT` or `DELETE …/items/{item_id}` | Follow an item: `every_km`, `every_months` or both, with `since_on` and `since_km` |
| `POST /vehicles/{id}/maintenance/tires`, `PUT` or `DELETE …/tires/{set_id}` | A set of tires: `winter`, `summer` or `all_year`. A set already used can be retired, not deleted |
| `POST /vehicles/{id}/maintenance/log`, `PUT` or `DELETE …/log/{entry_id}` | A line in the log. With `item_id`, the work is done; with `tire_set_id`, that set goes on the car |
| `PUT /vehicles/{id}/maintenance/log/{entry_id}/receipt` | The file itself as the body: JPEG, PNG, WebP or PDF, 5 MB at most |
| `GET`, `DELETE /vehicles/{id}/maintenance/log/{entry_id}/receipt` | Read or remove it. Each line of the log gives the type of its document in `receipt` |
| `GET /vehicles/{id}/maintenance/export` | The log as CSV, for a French Excel |
| `GET /vehicles/{id}/resale?section=battery&section=recalls` | Resale file as a PDF. Sections: `kilometres`, `battery`, `charging`, `maintenance`, `recalls`; all of them by default. `vin=true` adds the serial number, `receipts=true` the documents of the log |
| `GET /vehicles/{id}/storm` | Storm mode: amount expected, new and usual preheating times, or `null`. Cancel one night with `storm.cancelled_on` in the settings |
| `GET /planner` | Trip planner: state of the road map (`stage` while it is prepared) and of the list of fast chargers |
| `POST`, `DELETE /planner/map` | Download and prepare the map, or update it; stop the preparation, or erase the map |
| `POST /planner/places` | `{"text": "Gaspé"}`: search a place by name. Only this text leaves the server |
| `POST /vehicles/{id}/trip-plan` | `{"origin": "car", "destination": {"latitude": 48.83, "longitude": -64.48}}`; `origin` is `car`, `home` or a point. Optional: `start_level`, `arrival_level`, `departs_at`. Returns `cheapest` and `balanced`, each with its stops. A stop without `cost` has an unknown price. Nothing is stored |
| `GET /vehicles/{id}/agenda?refresh=false` | Preheating planned from the calendar over seven days: appointment, departure, start and `state` (`planned`, `covered` by another one, or `cancelled`). Cancel one by adding its `appointment_at` to `agenda.cancelled` in the settings |
| `GET /vehicles/{id}/charge-alert` | Plugged in but never started charging: level and expected start, or `null` |
| `GET /vehicles/{id}/events?limit=30` | Journal of automations and alerts |
| `GET /vehicles/{id}/settings` | Settings; everything automatic is off by default, except the check for recalls and the maintenance reminders |
| `PUT /vehicles/{id}/settings` | Replace the settings |
| `POST /vehicles/{id}/settings/home` | Use the last known position as home |
| `GET /push/key` | Public key used to subscribe a browser |
| `POST /push/subscriptions` | Subscribe this device to alerts |
| `POST /push/subscriptions/remove` | Unsubscribe a device |
| `POST /push/test` | Send a test alert |

In `history/eco`, `score` is 100 for the usual consumption and `null` without enough similar days. `effects` holds `temperature`, `distance`, `heating` and `driving`; they add up to the difference from `usual_per_100_km`, and only the last two change the score. `main` is the cause that cost the most and `advice` the one worth acting on, or `null` under 0.5 kWh per 100 km.

## Public charging

| Route | Purpose |
|---|---|
| `POST /vehicles/{id}/public-charges` | `{"at": "2026-12-20T12:30:00Z", "cost": 9.87, "energy_kwh": 24.1, "network": "FLO", "note": null}`; only `at` and `cost` are required, and 0 means free |
| `PUT /vehicles/{id}/public-charges/{charge_id}` | Same body, to correct it |
| `DELETE /vehicles/{id}/public-charges/{charge_id}` | Erase the payment and its receipt |
| `PUT /vehicles/{id}/public-charges/{charge_id}/receipt` | The file itself as the body: JPEG, PNG, WebP or PDF, 5 MB at most |
| `GET`, `DELETE /vehicles/{id}/public-charges/{charge_id}/receipt` | Read or remove the receipt |
| `POST /vehicles/{id}/public-charges/import` | A CSV file as the body, 2 MB and 5000 lines at most. Shows what it contains; adds the payments only with `?save=true` |
| `DELETE /vehicles/{id}/public-charges/import/{batch}` | Undo an import: its payments and their receipts |

The import recognizes the columns by itself, unless `start` and `cost` are given: the numbers of the columns, from 0. `time`, `energy` and `place` are optional. `day_first` settles dates such as 05/12/2026, and is required when `unsure_date` is not `null`. `utc` is for files in universal time; otherwise the time zone of the server applies. `network` is `Circuit électrique` by default. Each line has a `state`: `new` is the only one that is added; `known` is already there, `home` was made at home, `conflict` has another amount entered by hand, in `by_hand`, and `skipped` gives its `reason`. `batch` is the number to undo the import, or `null` when nothing was added.

Payments appear in `GET /vehicles/{id}/history/charges`, in the `charges` of their session. A session without `from_level` is a payment that matches no detected session. Months and reports give `home` and `public`, each with `sessions`, `energy_kwh`, `cost` and `cents_per_kwh`, plus `unknown_sessions` and `unknown_energy_kwh`.

## Parking

| Route | Purpose |
|---|---|
| `GET /vehicles/{id}/parking` | Saved spot and its reminder, or `null` |
| `PUT /vehicles/{id}/parking` | Save the spot: `{"latitude": 46.81, "longitude": -71.21, "accuracy_m": 12}`, or `{}` to rely on the car's last position. Replaces the previous spot and reminder |
| `DELETE /vehicles/{id}/parking` | Erase the spot and its reminder |
| `PUT /vehicles/{id}/parking/note` | `{"note": "P2, row C"}` |
| `PUT /vehicles/{id}/parking/reminder` | `{"minutes": 90, "lead_minutes": 15}` or `{"until": "15:30"}`, the next time it is that hour |
| `POST /vehicles/{id}/parking/reminder/extend` | `{"minutes": 30}`, added to the planned end, or to now if it has passed |
| `DELETE /vehicles/{id}/parking/reminder` | Cancel the reminder and keep the spot |
| `POST /parking/alert` | Buttons of the alert: `{"action": "extend"}` or `{"action": "cancel"}`. Uses the `X-Parking-Token` header sent inside the alert instead of an API key |

If the parking is shorter than twice `lead_minutes`, the alert comes halfway through. `position_source` says whether the position comes from the `phone` or the `car`, and `position_at` gives its time.

## Car wash

| Route | Purpose |
|---|---|
| `GET /vehicles/{id}/wash` | Wash in progress, or finished less than three hours ago; `null` otherwise |
| `PUT /vehicles/{id}/wash` | Start, or check again. Pauses preheating and the unlocked-doors alert for 30 minutes |
| `POST /vehicles/{id}/wash/finish` | End the pause now |
| `DELETE /vehicles/{id}/wash` | Dismiss it once everything is back in place |

`PUT` does not read the car: follow it with `POST /vehicles/{id}/status/refresh?wake_car=true`, then `GET`. `verdict` is `closed`, `open`, `partial` (nothing open, but the car did not report everything) or `stale` (no reading since the request, or too old). It stops being valid at `valid_until`. `parts` gives the `state` of each part (`closed`, `open`, `unknown`), and is empty when the verdict is `stale`. For `locks`, `open` means unlocked.

## Reading pace

The `pace` settings of `GET` and `PUT /vehicles/{id}/settings` hold `minutes` (5 or more), `awake`, `wake_at`, `sleep_at`, `away` and `both`, which asks for the two conditions at once. `GET /vehicles/{id}/pace` returns the pace in use: `state` (`off`, `usual`, `fast` or `slowed`), `minutes`, `usual_minutes` and `slowed_until`.

## Zones

Zones are part of `GET` and `PUT /vehicles/{id}/settings`, under `zones`: `enabled`, `places` (`name`, `latitude`, `longitude`, `radius_m`), `all_day`, `start`, `end`, `days` (0 is Monday, the day the watch begins), `paused_until` and `acknowledged`.

`GET /vehicles/{id}/zones` returns the names of the zones the car is `inside`, the current or next watch (`window_start`, `window_end`), the `exit` to show (`names`, and `at`, the time of the reading) and `sync_minutes`. To pause, write `window_end` in `paused_until`. To dismiss an exit, write its `at` in `acknowledged`.

## Administration

| Route | Purpose |
|---|---|
| `GET /admin/health` | Verdict (`ok`, `warn`, `down`), the reasons, and recent errors |
| `GET /admin/activity?days=30` | Reads, wakes and commands per day, with failures |
| `GET /admin/vehicles/{id}/days?days=90` | Charging, cost, distance, consumption and 12 V battery per day |
| `GET /admin/journal` | Requests and automations merged. Filters: `kind` (repeatable), `failed`, `since`, `until`; next page: `before` |
| `GET /admin/vehicles` | Every vehicle, hidden ones included |
| `PATCH /admin/vehicles/{id}` | `{"nickname": "...", "is_active": true}`, both optional |
| `DELETE /admin/vehicles/{id}` | Delete a vehicle and all its data |
| `GET /admin/devices`, `DELETE /admin/devices/{id}` | Devices that receive alerts |
| `GET /admin/family` | Family accesses, with the last use, to the minute |
| `POST /admin/family` | `{"name": "...", "show_position": false}`; the answer holds `key`, given this once |
| `PATCH /admin/family/{id}` | `{"name": "...", "show_position": true}`, both optional |
| `DELETE /admin/family/{id}` | Remove an access, effective at once |
| `GET /admin/retention`, `PUT /admin/retention` | Days kept: `operations_days`, `events_days`, `readings_days`; `null` keeps everything |
| `GET /admin/export` | All data as a ZIP of JSON files |

No route returns a password, a PIN or a Hyundai token. The export does contain the serial number and the positions: keep that file private.

## Errors

Errors use `{"detail": "..."}`.

| Code | Meaning |
|---|---|
| 401 | Missing or wrong API key, or family access removed |
| 404 | Unknown vehicle, or no stored status |
| 409 | Sign-in to Hyundai required, or duplicate vehicle |
| 422 | Value out of range, wrong verification code, refused PIN, or unsupported command |
| 429 | Hyundai limits requests, or another command is in progress |
| 502 | Error or unexpected answer from Hyundai |
| 503 | A key or the Bluelink credentials are missing from `.env`, or two keys are identical |
| 504 | No answer from the car; a command may still have run, so check the status first |
