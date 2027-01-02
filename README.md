# Bluelink FastAPI Gateway

Self-hosted gateway to a Hyundai car through **Bluelink Canada**, built with **FastAPI**, **SQLAlchemy**, **Alembic**, **PostgreSQL** and a small **React** dashboard.

It reads the car's status (battery, range, doors, charging, location), keeps a history, and sends commands: lock/unlock, climate, charging and charge limits. A **simulated car** is the default, so the whole project can be tried without a Hyundai account.

> [!WARNING]
> **Unofficial project, used at your own risk.** It is not made, approved or supported by Hyundai.
>
> - It uses an unofficial connection. Hyundai can change or block it at any time, and could suspend an account. Read the Bluelink terms of use and decide for yourself.
> - It sends real commands to a real car, unlocking included. Check the car itself whenever safety or theft is at stake.
> - Alerts can be late or missing. Do not rely on them for safety, a recall or a deadline.
> - Host it yourself, for your own car. Never hand your Hyundai credentials to someone else's server, and never expose yours to the Internet. See [SECURITY.md](SECURITY.md).
>
> The software comes without any warranty: see [LICENSE](LICENSE).

<details>
<summary><strong>Avertissement en français</strong></summary>

**Projet non officiel, à utiliser à vos risques.** Il n'est ni conçu, ni approuvé, ni soutenu par Hyundai.

- Il utilise une connexion non officielle. Hyundai peut la changer ou la bloquer en tout temps, et pourrait suspendre un compte. Lisez les conditions d'utilisation de Bluelink et décidez vous-même.
- Il envoie de vraies commandes à une vraie voiture, y compris le déverrouillage. Vérifiez la voiture elle-même quand la sécurité ou le vol est en jeu.
- Les alertes peuvent arriver en retard, ou ne pas arriver. Ne comptez pas sur elles pour la sécurité, un rappel ou une échéance.
- Hébergez-le vous-même, pour votre propre voiture. Ne donnez jamais vos identifiants Hyundai au serveur de quelqu'un d'autre, et n'exposez jamais le vôtre à Internet.

Le logiciel est fourni sans aucune garantie. Seul le texte anglais de la [licence](LICENSE) fait foi.

</details>

> The connection relies on [`hyundai_kia_connect_api`](https://github.com/Hyundai-Kia-Connect/hyundai_kia_connect_api), a community library with no official link to Hyundai. If Hyundai changes its servers, updating that library is usually the fix.
>
> It is covered by automated tests against a fake Hyundai server. It has **not yet been tried on a real car**.

---

## Features

- Sign-in with Hyundai's verification code (email or text message); the session survives restarts
- Status history, with an automatic read every 30 minutes that does not wake the car
- Live read on demand: pull the page down on a touch screen, or use the button
- Commands with follow-up until the car confirms them
- Charging history with estimated energy and cost, and real consumption by outside temperature
- "Before leaving" check: is the charge enough for a saved destination, given your own consumption at this temperature
- Eco-driving score: each day compared with similar days of your own car, what cost range, and one piece of advice at a time
- Arrival time in one tap: a ready message with the time and the battery level expected, sent from your phone to whoever you choose
- Tomorrow: in the evening, is the battery enough for the next day, and if not, what to do
- Battery capacity followed month by month, as an estimate
- What the battery loses while parked, compared with its own habits, with an alert when it is unusual
- 12 V battery compared with its own usual level, with an alert before it fails
- Safety recalls for your model, checked every week with Transport Canada, and a reminder to ask Hyundai about your own car
- Maintenance by distance or date, a service log, and the kilometres on each set of tires, with a reminder before winter and in spring
- Parking: save your spot in one tap, get an alert before the meter runs out, and walk back to the car
- Car wash: see what was left open before you go in, a short list of what to set by hand, and automations paused meanwhile
- Fresher data when it matters: more frequent readings while you are awake, while the car is away from home, or both
- Zones: an alert when the car leaves home, or any place you choose, during the hours you choose
- Trip log with a map of the stops, CSV export, and erasing of one trip or all of them
- Public charging: what each session cost, with the network and a photo of the receipt, or imported from the file of the network, compared with home
- Monthly report: distance, energy, cost, previous month, and savings compared with a gas car of your choice
- Trip planner: where to stop to charge, for how long and at what price, the cheapest way or the quickest for the money, computed at home
- Resale file: a PDF with the kilometres, estimated battery capacity, charging habits, maintenance and recalls, without any position
- Storm mode: preheating starts earlier, with defrost, when snow or freezing rain is forecast
- Calendar preheating: the car is warm when it is time to leave for an appointment
- Automations that act on the car, all off by default: scheduled preheating, charging below a chosen level, and night charging
- Voice commands in French, from the page or from a home screen shortcut; unlocking always needs a tap
- Home Assistant: sensors, lock, climate and charging, created automatically through MQTT
- Android home screen widget, with a key that can only read
- Read-only access for family, one link per person, removable at any time; the position is hidden unless you share it
- Phone alerts: plug in the car before a cold night, doors left unlocked, plugged in but not charging, charging stopped early, Hyundai session closed
- API key required on every route except the health check
- Administration page with dashboards: health, activity, car, full journal, data export and retention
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
- **Home Assistant**: MQTT, with paho-mqtt
- **Frontend**: React, TypeScript, Vite

---

## Getting Started

### 1. Configure

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"   # paste as API_KEY
```

Leave `BLUELINK_IMPL=mock` to try the simulated car.

### 2. Start

```bash
docker compose up --build -d
```

Migrations run on startup. Open http://localhost:8000 and enter the `API_KEY`. With the simulated car, the verification code is `123456`.

The interactive API documentation is at `/docs` (use **Authorize** to enter the key). Both Docker ports are reachable from this computer only.

### 3. Connect the real car

In `.env`, set `BLUELINK_IMPL=python` and fill in `MYBLUELINK_USERNAME`, `MYBLUELINK_PASSWORD` and `MYBLUELINK_PIN`. Then run `docker compose up -d --force-recreate api` and sign in from the dashboard.

Start by reading the status, then try **lock** before any other command. If Hyundai refuses the password or the PIN, fix `.env` before trying again: repeated failures lock the account.

### 4. Use it from a phone, anywhere

[Tailscale](https://tailscale.com) links your own devices in a private, encrypted network. Nothing is opened on the home router and nothing is published on the Internet.

1. Install Tailscale on the computer that runs Docker, and sign in.
2. On that computer, run `tailscale serve --bg 8000`. The first time, it gives a link to turn on HTTPS for your network. It then prints the address, such as `https://my-pc.example.ts.net`.
3. Install Tailscale on the phone, sign in with the **same account**, and turn it on.
4. Open that address on the phone and enter the `API_KEY`. Tick the box to keep the key on the phone, only if the phone is locked.

Good to know:

- The computer must be on, awake and online. The phone only displays the page.
- `tailscale serve status` shows what is shared; `tailscale serve reset` stops it.
- Never use `tailscale funnel` for this: it publishes the address to the whole Internet.
- If the phone is lost, remove it in the Tailscale admin console, then change `API_KEY` in `.env` and run `docker compose up -d --force-recreate api`.

```mermaid
flowchart LR
  phone[Phone] <-- "Tailscale, private" --> pc["Your computer<br/>page, API, database"]
  pc <-- "Internet" --> hyundai[Hyundai servers]
  hyundai <-- "Cellular network" --> car[Car]
```

The car never talks to your computer directly, even when it is parked next to it: Hyundai's servers always stand in between.

### 5. History, automations and alerts

- **History** fills up from the first reading. Bluelink Canada does not give the energy added while charging: it is estimated from the battery level, the capacity set in the app and 10 % of losses. Choose your battery capacity in **Automatisations**.
- **Before leaving** answers only after three driving days and 100 km. It keeps the reserve set in the app, 10 % by default.
- **Sharing your arrival time** is under **Avant de partir**. It adds the duration you set for the destination to the departure, now or in a while, and prepares a message with the time, rounded up to five minutes, the battery level expected, and the time of the calculation. Your phone's share sheet then lets you pick the person and the app; on a computer, the message is copied. Nothing is sent by the server, and the other person needs no account. The message never holds your position, and names the destination only if you turn that on. The time does not follow traffic or a charging stop: adjust the duration when it matters. It is not live tracking either; map apps offer that. Send it before you leave.
- **The trip planner** is under **Avant de partir → Planifier un long trajet**. It asks where you go, the battery level, and **whether you are in a hurry**. If not, it picks the cheapest stops; if so, the best balance of cost and time, counting an hour as $30. The other plan is always shown next to it, so you can see what the time costs. The plan never goes below the reserve, even with the caution margin you choose (10 % by default), and every leg is measured on the real road before it is proposed. When a trip does not fit, it says how far you would get and which starting level would be enough.
  1. **The road map.** The route is computed on your computer, by [Valhalla](https://github.com/valhalla/valhalla), so the trip is not sent to anyone. The first time, press **Télécharger la carte**: about 1 GB for Quebec from [Geofabrik](https://download.geofabrik.de/north-america/canada/quebec.html), 6 GB free while it is prepared. On a test map of 390 MB, this took one minute and 0.8 GB of memory with two processors; expect about three times more for Quebec, which could not be tried here. For another region, set `ROUTING_MAP_URL`.
  2. **The list of fast chargers.** Ask for a free key at [developer.nlr.gov](https://developer.nlr.gov/signup/), the [station database](https://afdc.energy.gov/stations/charging-networks) of the US Department of Energy, and put it after `STATIONS_API_KEY=` in `.env`. It covers Canada and receives the Circuit électrique and FLO every day. The whole list is downloaded, once a day at most.
  3. Run `docker compose up --build -d`.

  Consumption comes from your own days at a similar temperature, long ones first. Otherwise it adds up to 20 % for the highway, and 1.5 % per degree for a cold your data has never seen. Charging times follow the curve of an Ioniq 5 with the 77.4 kWh battery, slower when it is cold. Prices are those [published by the Circuit électrique](https://www.lecircuitelectrique.com/tarifs), with the date they were read, and change every year in `app/services/fast_charge.py`; other networks are shown as unknown. Tesla Superchargers are included by default, since a 2024 Ioniq 5 needs the adapter: turn them off in **Réglages du voyage** if you do not have it, and check in Tesla's app that the station accepts other cars. **Traffic, hills, wind, ferries and road closures are not counted, and the plan does not know whether a charger is free or working.** On each Circuit électrique or Tesla stop, **Libre ?** opens the app of the network and copies the address, to paste in its search: neither app documents a way to open it at a given station. On Android this needs version 1.1 of the [widget](android/README.md); without it, the Play Store page opens. A computer gets the map on the network's website. **It has not been tried on a real trip yet.**
- **Battery capacity** compares the energy used with the drop in level between two charges. A month appears once it has three drops of 20 % or more, outside deep cold. Hyundai's own battery health figure is not available in Canada: treat this one as a trend, not a diagnosis.
- **The eco-driving score**, in **Historique → Écoconduite**, compares your car with itself: 100 is your usual consumption, and higher is better. Each day of 5 km or more is set against 6 to 10 days of the past year with a similar distance, within 5 °C, half of them slightly colder and half slightly milder. Cold weather therefore does not lower the score by itself, and a day colder than all the others gets none. The difference from your usual consumption is divided into four causes: outside temperature and distance, which stay out of the score, then heating or air conditioning, and driving. That last one holds everything Hyundai does not report: speed, wind, snow, tires. It is a probable cause, not a certainty, and the score says nothing about safety. It needs the weather option and several weeks of driving, more if your distances vary a lot. In simulations with 5 % of random variation, a single day moved by about 6 points and a month by up to 4: trust the weeks and months.
- **Trips** come from the odometer: when it has grown between two readings, the car has moved. Bluelink Canada gives no route and no departure time, so the time shown is the arrival, and a short stop can be missed. Erasing a trip also erases its position from the stored readings. **Garder les lieux** erases positions automatically after 30 days, 90 days or a year; by default they are kept.
- **Parking** saves the position of your phone in one tap, with a note such as the floor. If the phone gives none, the car's last known position is used, with the time it dates from. Choose a duration or an end time, and how long before it to be told. From the alert, two buttons add 30 minutes to the reminder or cancel it; some browsers do not show these buttons: tap the alert to do it in the app. Extending the reminder does not pay the meter. The reminder is cancelled, with a message, once the odometer shows that the car has left. The odometer is read every 30 minutes by default and once more just before the alert, without waking the car. In doubt the alert goes out anyway. The spot is erased when the car leaves, and follows **Garder les lieux**. **The alert comes from your computer: if it is off or offline, nothing arrives.** When a ticket is at stake, set an alarm too. It was tested against a simulated car; how soon the real one reports its arrival and departure is not known yet.
- **Car wash** checks and reminds; it cannot close anything. **Vérifier la voiture** wakes the car and lists its doors, locks, windows, hood, trunk and sunroof. The verdict needs a reading made after your request and expires five minutes after that reading, even if the page stays open without a network. What the car does not say moves to the list to check by hand, with the mirrors, the wipers and the charging door, which it never reports. Scheduled preheating and the unlocked-doors alert are paused for 30 minutes from the last check, or until you tap **Lavage fini**; without that tap, an alert reminds you to unfold the mirrors and set the wipers back. The steps to stay in neutral on a conveyor come from the [Ioniq 5 manual](https://manuals.hyundai.co.uk/umanuals/ioniq-5/ioniq-5-2022-driving-your-vehicle.pdf) (2022, United Kingdom): **check them against yours**. Some newer Hyundai cars have a [car wash mode](https://ownersmanual.hyundai.com/ivi/ccNC_Lite/AV/MID/English/Washmode.html) on their own screen, which closes the windows and folds the mirrors: if yours does, use it. Which openings a real car reports, and how it answers while it is running, have not been tried yet.
- **Readings** ask Hyundai what it already knows, without waking the car, every 30 minutes by default (`BLUELINK_SYNC_MINUTES`). In **Automatisations → Lectures**, you can read more often, down to every 5 minutes, during the hours you are awake, while the car is away from home, or only when both are true. The screen shows the pace in use and how many readings a day it can mean. No official limit was found for Canada, and each reading takes several requests. After a failed reading, the usual pace returns for two hours, or until midnight if Hyundai answered that there were too many requests. Reading more often helps only once the car has sent something new to Hyundai, and that delay has not been measured on a real car yet.
- **Zones** are off by default, in **Automatisations → Zones surveillées**. Choose up to ten places, from your home, the car's position or a tap on the map, each with a radius of 200 m or more, then the days and hours to watch. You get one alert when the car leaves, with the time of the reading, and the car's page then links to its last known position. Leaving is accepted only if the position is clearly outside, more than 100 m past the edge, and the odometer has grown; an unclear or missing position does nothing. One tap on the car's page pauses the watch until the end of the night for a planned trip. The rule uses stored readings only and never wakes the car.
- **Zones are not an anti-theft system.** Readings come every 30 minutes by default, and whether the car sends its position while driving is not known yet. **A towed car is not seen**: for Canada, the library asks for the position again only when the odometer has grown. At night, the Do Not Disturb mode of your phone can silence the alert. Tested against a simulated car only.
- **Public charging costs** are entered in **Historique → Recharge**, on the session itself: the amount paid, and if you wish the energy, the network, a note and the receipt as a photo or a PDF. The energy on the receipt replaces the estimate. A payment belongs to the detected session at the same time, within an hour; without one, for example when your computer was off, it is listed as not detected and still counts. The monthly report then compares home and public charging: share, cost and price per kWh. Photos are resized and re-encoded by your browser, which also removes the hidden position of the phone. Receipts are stored in the database, included in the data export, and deleted with the payment or the vehicle.
- **Importing a file of charging sessions**, from the Circuit électrique or another network, is under **Historique → Recharge → Importer un fichier de recharges**. Nothing is saved before you see what was understood: how many sessions, how much, which ones match a session the car reported, and which lines were left aside and why. Columns are recognized by their title and their content; if the file is not recognized, you pick the date and the amount once, and the browser remembers. The same file, or a longer period, can be imported again: known sessions are skipped, those you corrected included. A payment already entered by hand is not counted twice. An import can be undone right after. The file itself is not kept. **No network documents its CSV file, and this has only been tried with invented ones**: check the amounts the first time. For the Circuit électrique, [the file comes from the Sessions page of your account](https://lecircuitelectrique.com/en/advices/exporter-ses-transactions-de-recharge).
- **The monthly report** compares with gas once you enter the consumption of a gas car and the price per litre. Hyundai does not give the price of public charging: until you enter it, the report says how many sessions have no known cost instead of guessing. The alert goes out on the 1st at 8:00, or up to the 7th if the server was off.
- **The maps** load only when you ask for them. Their images come from [OpenStreetMap](https://www.openstreetmap.org/copyright), which then sees the area displayed and the address of your page. The trips themselves are not sent.
- **Automations** run on the server, so it must be on. Preheating is tried once, within ten minutes of the chosen time. Everything done automatically leaves a line in the journal.
- **Night charging** writes the hours into the car itself, so it still charges every night if the server is off. It replaces the schedule set in the car. When the night is too short to reach the limit before departure, the window grows, earlier first; the night hours come back once the car is unplugged. It only saves money with a time-of-use rate. The default hours, 23:00 to 6:00, are the night hours Hydro-Québec proposed for its *tarif D différencié dans le temps*; check whether that rate is offered before turning this on. If charging below a chosen level is also on, that rule starts right away, day or night.
- **Storm mode** is off by default, in **Automatisations → Préchauffage**, and needs scheduled preheating. From 19:00 the evening before, it adds up the snow forecast over the 12 hours before departure. At 2 cm, adjustable, or with any freezing rain, preheating starts up to 30 minutes earlier with defrost, and you get a message with the amount and the new time. You can cancel for one night from the car's page. The forecast is checked again just before leaving early, so a storm that misses you changes nothing, and without a forecast the usual time is kept. A session lasts 30 minutes at most, so a second one may follow; it is skipped if the car has left or if you stopped the first from this app. When the car is unplugged, it never starts a session expected to go below the level you choose, based on a cautious estimate of 5 kW. If you have a garage, say so and nothing changes at home. Defrosting melts a thin layer: it does not replace a brush. **Whether the car accepts a second session in a row has not been tried on a real one.**
- **Calendar preheating** is off by default, in **Automatisations → Préchauffage**. It warms the car before you leave for an appointment: departure is the start of the appointment minus the travel time, one value for all, or `#auto 45` written in the appointment for 45 minutes. Choose which ones count: those with a place, those marked `#auto`, or all of them. All-day, cancelled and declined ones never count, nor do online meetings unless marked. The calendar is read every 15 minutes and once more just before starting, so moving or deleting an appointment moves or cancels the preheating, as soon as the calendar service publishes the change. One preheating serves departures close together, the usual schedule included, and there are at most four a day. You can cancel a single one from the car's page. To set it up:
  1. In [Google Calendar](https://support.google.com/calendar/answer/37648) on a computer, open the settings of your calendar, then **Integrate calendar**, and copy the **Secret address in iCal format**. Other services that give a private iCal address over `https` should work too.
  2. Paste it after `CALENDAR_URL=` in `.env`. **It opens your whole calendar to anyone who has it**: treat it like a password, and reset it in Google if it leaks. A calendar kept for the car alone exposes less.
  3. Run `docker compose up --build -d`.
- **The evening reminder to plug in** is off by default in **Automatisations → Alertes**. At the time you choose, 20:00 to start, it tells you if the car is at home, unplugged and below a level you set. It can wait for a cold night, using the lowest temperature forecast until 8:00, or run every evening without the weather. If the forecast is missing, it decides on the level alone and says so. It never wakes the car: it reads Hyundai's servers once, just before, and gives the time of the reading. There is one reminder per evening, and a car that comes home late is still caught for two hours. It needs the home position.
- **Tomorrow**, on the car's page, says in the evening whether the battery is enough for the next day, or whether to plug in, to raise the charge limit, or to plan a stop. The distance is the one you stay under four times out of five on that weekday, over the last twelve weeks; with fewer than four such days, weekdays or weekends as a whole are used. You can also pick a saved destination, as a round trip. The consumption is that of your days at a similar temperature, using the forecast average when the weather is on, and your last month otherwise. What the battery loses overnight and your reserve are counted, and a car left plugged in is assumed to charge until the departure time set for night charging, at the power of your charger. Every evening at 20:00 the prediction is stored, then compared with what happened; after five comparisons, the consumption is corrected by 20 % at most. The answer shows what it rests on, and stays empty when data is missing. To get it in the evening, choose **Pas assez pour demain** in the reminder to plug in: it replaces the battery level rule, so there is never more than one such alert. Wind, snow and a day unlike the others are not foreseen.
- **Plugged in, but not charging** is off by default in **Automatisations → Alertes**. After 30 minutes, adjustable, the car is woken once to check, then you get one alert per plug-in, with what to look at and a button to try starting the charge. Another alert follows when it finally starts. It waits for the night hours, and for a schedule set on the car's own screen, which is read with each status. It stays silent when the limit is reached, when charging had already started, or when it was stopped from this app. With a schedule, that means one wake per night. The car must have reported that it is plugged in, and a charge stopped on the car's screen before any reading cannot be told apart from a failure.
- **Loss while parked**, in **Historique → Batterie**, adds up what the main battery loses while the car does not move. Time spent plugged in, charging or heated remotely is left out. What is normal comes from your own car, at a similar temperature, once it has rested three days in total; until then, 1 % per day is assumed. The alert is off by default, in **Automatisations → Alertes**: one per parking, for a loss of at least 3 %, clearly above normal. It allows 1 % for rounding, and 2 % more under 0 °C or when the temperature is unknown, because a battery that cools down shows a little less. Hyundai does not say what uses the energy: the app lists causes to check, including how many times it woke the car itself. A loss is only seen once the car sends a new reading, which has not been measured on a real car parked for several days.
- **The 12 V battery** is off by default in **Automatisations → Alertes**. It alerts below a level you choose, once two readings at least 30 minutes apart confirm it, or after three days clearly under the car's usual level, learned from at least seven days of readings. A single low reading wakes the car once to check. While the level is low, automatic wakes, preheating and changes to the night schedule are paused, and resume by themselves. Charging is never paused, since it also recharges the 12 V battery. Hyundai gives a percentage, not a voltage: start at 50 % and adjust to your car. This does not replace an inspection or a recall repair.
- **Safety recalls** answer two separate questions. *Is this model recalled?* Once a week, the server asks Transport Canada's open database for the recalls of the make and model year, keeps those of your model, and sends one alert per new recall. *Is this car affected?* Only Hyundai knows, by serial number: **Historique → Rappels** copies it and opens [Hyundai Canada's tool](https://recall.hyundaicanada.com), then you note the answer for each recall. The app never sends the serial number, and reminds you to check again every six months. An unfinished repair stays visible, with one alert per month. If Transport Canada does not answer, the screen shows the date of the last successful check, never "no recall". It is on by default, since it does not touch the car; turn it off in **Automatisations → Alertes**. It was written from the service's public documentation and tested against imitated answers, **not yet against the live service**.
- **Maintenance** stays empty until you add something in **Historique → Entretien**. Each item comes due by distance, by date, or at whichever comes first. Marking it as done writes a line in the log, and the next date follows from that line, so correcting the log corrects the schedule. One alert goes out at 1,000 km or 30 days before the limit, and one when it is reached. For a 2024 Ioniq 5, the screen suggests the intervals of Hyundai's [US manual](https://ownersmanual.hyundai.com/full_webhelp/NE1/2024/en_US/id638b3ce41d6.html), the only complete table that could be read: **check them against your Canadian manual**. Other models start with no suggestion. A bill or a report, as a photo or a PDF, can be attached to each line of the log.
- **The resale file** is a PDF to hand to a buyer, made in **Historique → Rapport**. You choose the sections: kilometres, estimated battery capacity, charging habits, maintenance and tires, recalls. It states its date, the period covered and every gap of more than seven days between two readings, with the distance driven meanwhile. The capacity is given as an estimate, with its margin and its method: it comes from this app, not from Hyundai, and **does not replace a battery test by a dealer**, which you can attach to the log. The file never includes a position, a trip, a charging station, a cost or a note. The serial number and the documents of the log are added only if you ask. Documents are added as they are and may show your name or address, and titles of the log are copied as you wrote them: read the file before handing it over. It cannot rebuild what happened before the app was installed.
- **Tires** are counted from one change to the next, using the odometer: together, your sets always add up to the distance driven by the car. The winter reminder starts on November 1 and the spring one on April 15, both adjustable. Winter tires are [mandatory in Quebec](https://www.quebec.ca/transports/circulation-securite-routiere/periode-hivernale/pneus-hiver) from December 1 to March 15. An odometer that contradicts the car's readings is refused, to catch typing errors.
- **Alerts** need the `https` address given by Tailscale. The unlocked-doors alert depends on the automatic read, every 30 minutes by default, so it can come 10 to 40 minutes after you leave the car. It wakes the car once to check, at most 8 times a day.
- **Weather** is optional. It sends the car's position, rounded to about 10 km, to [Open-Meteo](https://open-meteo.com) (free for non-commercial use, data under CC BY 4.0).

These rules are tested against a simulated car, not yet on a real one.

### 6. Voice and home screen shortcuts

**In the page**, **À la voix** listens, sends the command, and says the result once the car has confirmed it. It understands locking, climate, battery level, the state of the doors and your arrival time (« à quelle heure j'arrive au chalet », « … si je pars dans 20 minutes »), in everyday Quebec French. For the arrival time, it prepares the message and leaves you to send it. It needs the `https` address and a browser with speech recognition, such as Chrome, which sends your voice to Google for transcription. The sentence itself is interpreted on your server.

**From the home screen**, an app that sends HTTP requests, such as the open-source [HTTP Shortcuts](https://github.com/Waboodoo/HTTP-Shortcuts), can place a button on the phone. Set `ASSIST_API_KEY` in `.env`, different from the other keys, then create a shortcut:

- Method and address: `POST https://my-pc.example.ts.net/api/v1/assistant/say`
- Headers: `X-API-Key` with that key, and `Content-Type: application/json`
- Body: `{"text": "verrouille l'auto"}`
- Timeout: two minutes, since the answer waits for the car

The answer is `{"ok": true, "message": "..."}`. This key can read, lock and control the climate. It cannot unlock.

**A widget** for Android shows the battery, range and doors on the home screen, and lets the trip planner open the apps of the charging networks: see [android/README.md](android/README.md).

**"Hey Google"** is not supported. Google retired Assistant from Android phones in September 2026 in favour of Gemini, and an official integration would mean opening this gateway to the Internet.

### 7. Administration

Set `ADMIN_API_KEY` in `.env`, different from `API_KEY`, then run `docker compose up -d --force-recreate api`. The page opens from **Administration**, at the bottom of the screen.

- **Santé** says whether everything works and, if not, why.
- **Activité** and **Voiture** chart reads, wakes, commands, charging, cost, consumption and the 12 V battery.
- **Journal** lists everything asked of Hyundai and everything done automatically, with filters.
- **Gestion** renames, hides or deletes vehicles, gives access to family, removes alert devices, sets how long data is kept, and downloads everything as a ZIP file.

The two keys never replace each other: the everyday key, kept on a phone, cannot delete data, and the administration key cannot command the car. The page forgets its key when the tab is closed. By default, requests to Hyundai are kept 90 days, the journal of automations one year, and readings forever.

### 8. Share with family

Each person gets a link to a simple page: battery, range, charging, doors and the time of the reading. It cannot command, change or wake anything, and never calls Hyundai: it shows the last stored reading.

**First, let the person reach your computer.** They need their own free Tailscale account and the app on their phone.

1. In the [Tailscale admin console](https://login.tailscale.com/admin/machines), open the menu of this computer, choose **Share**, and send the invitation. They see this one machine, not your other devices. See [Tailscale's guide](https://tailscale.com/docs/features/sharing).
2. Close everything except this page. A rule whose source is `*`, like the one Tailscale starts with, also applies to the people you invite, so they could reach the other services of this computer, such as shared folders. Under **Access controls**, replace that rule with these two:

```json
"grants": [
  {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
  {"src": ["autogroup:shared"], "dst": ["*"], "ip": ["tcp:443"]}
]
```

The first keeps your own devices as they were. If your policy already has other rules, or devices with tags, adapt them instead of replacing everything.

**Then, give the access.**

1. Open **Administration → Gestion** with your `https` address, not `localhost`: the link is made from the address you are on.
2. Under **Famille**, type a name, then copy the link and send it to that person only. It is shown once. The server keeps only a fingerprint of the key, so a lost link is replaced, not found again.
3. **Montrer la position** is off for everyone until you turn it on, person by person.

To take an access back, press **Retirer l'accès**: it stops working at once, and the others keep theirs. Also revoke the share in Tailscale if the person no longer needs to reach your computer.

The page itself was tried with separate browsers. **Sharing through Tailscale has not been tried yet**, including whether the `https` address opens without a warning for an invited person.

### 9. Home Assistant

The car appears in [Home Assistant](https://www.home-assistant.io) as one device: battery, range, charging time left, 12 V battery, plug, doors, windows, hood, trunk, climate and time of the reading. It can lock, start and stop the climate, and start and stop charging. The gateway calls Home Assistant through MQTT, so nothing has to be opened on this computer, and nothing is created by hand.

1. In Home Assistant, install the **Mosquitto broker** app and the [MQTT integration](https://www.home-assistant.io/integrations/mqtt/).
2. In the configuration of Mosquitto, under **Logins**, add one for this gateway only, with a long password. Removing it cuts the access without touching anything else.
3. In `.env`, set `MQTT_HOST` to the IP address of Home Assistant on your network, then `MQTT_USERNAME` and `MQTT_PASSWORD`. A name such as `homeassistant.local` does not work from Docker. If Home Assistant runs on this same computer, use `host.docker.internal`.
4. Run `docker compose up --build -d`. **Automatisations → Home Assistant** says whether the connection works and, if not, why.

What to expect:

- **A command shows as done only once the car has confirmed it.** The lock shows *locking* until then, and the switches stay where they were. `sensor.voiture_derniere_commande` says what became of the last one, with the reason of a refusal. Without an answer, the value becomes *unknown* until the next reading.
- **Unlocking is refused** until you turn it on in **Automatisations → Home Assistant**. Anyone, and any automation, in your Home Assistant can then open the car.
- **Everything becomes unavailable** when this computer is off or asleep (within a minute), when the Hyundai session is closed, and when no reading has worked for two hours, rather than showing old values. With `BLUELINK_SYNC_MINUTES=0`, that last check is off: look at the time of the reading.
- Home Assistant reads what the gateway already knows. Showing the car adds no request to Hyundai and never wakes it. Commands from Home Assistant are limited to 12 an hour, and the climate does not start during a 12 V pause or a car wash.
- The temperature is the one of the preheating settings, and so are its duration, defrost and heated wheel.
- The position of the car is not sent.

The [kia_uvo](https://github.com/Hyundai-Kia-Connect/kia_uvo) integration does a similar job without this gateway, and supports Canada. **Do not use both**: each would sign in to the same account, and the requests and wakes would add up.

Examples, for `automations.yaml`. Replace `notify.notify` with your phone.

```yaml
- alias: Auto pas branchée le soir
  triggers:
    - trigger: time
      at: "21:00:00"
  conditions:
    - condition: state
      entity_id: binary_sensor.voiture_branchee
      state: "off"
    - condition: numeric_state
      entity_id: sensor.voiture_batterie
      below: 50
  actions:
    - action: notify.notify
      data:
        message: "L'auto est à {{ states('sensor.voiture_batterie') }} %, et elle n'est pas branchée."

- alias: Verrouiller l'auto pour la nuit
  triggers:
    - trigger: time
      at: "23:00:00"
  conditions:
    - condition: state
      entity_id: lock.voiture_serrure
      state: unlocked
  actions:
    - action: lock.lock
      target:
        entity_id: lock.voiture_serrure

- alias: Commande de l'auto sans succès
  triggers:
    - trigger: state
      entity_id: sensor.voiture_derniere_commande
      to:
        - Refusée
        - Sans réponse
  actions:
    - action: notify.notify
      data:
        message: >-
          {{ state_attr('sensor.voiture_derniere_commande', 'commande') }} :
          {{ state_attr('sensor.voiture_derniere_commande', 'raison') }}
```

This was tried with Home Assistant 2026.12 and Mosquitto 2.0, with the simulated car. **It has not been tried with a real car yet.**

### Working on the dashboard

```bash
cd frontend-react
npm install
npm run dev
```

Vite serves the page at http://localhost:5173 and it calls the API on port 8000.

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

## License

[MIT](LICENSE): anyone may use, change and share this code, provided the copyright notice stays with it.

The libraries it installs keep their own licenses. Road maps are © OpenStreetMap contributors, under the [ODbL](https://www.openstreetmap.org/copyright). The Figtree font, in `app/assets/fonts`, is under the [SIL Open Font License](app/assets/fonts/LICENSE-Figtree.txt). The free [Open-Meteo](https://open-meteo.com) service, used for the outside temperature, is limited to non-commercial use. Recalls contain information licensed under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada).

Hyundai, Bluelink and IONIQ are trademarks of their owners. They are named here only to say which car and service this project works with.

---

## Author

**Jimmy Lavoie**  
Backend / Full-stack Developer  
GitHub: https://github.com/geemeetheway  
Website: https://jimmylavoie.com
