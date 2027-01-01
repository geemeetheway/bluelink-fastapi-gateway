from datetime import UTC, date, datetime, timedelta

import pytest

from app.db.models.maintenance import MaintenanceEntry, MaintenanceItem, TireSet
from app.db.models.vehicle import Vehicle
from app.schemas.history import MaintenanceWatch, VehicleConfig
from app.schemas.maintenance import EntryWrite, ItemWrite, TireSetWrite
from app.services import maintenance
from tests.test_automations import TORONTO, world  # noqa: F401

TODAY = date(2026, 12, 28)


@pytest.fixture
def garage(world, session_factory, monkeypatch):  # noqa: F811
    """La voiture à 24 000 km le 1er janvier 2026, puis à l'odomètre voulu."""
    clock = {"today": TODAY}
    monkeypatch.setattr(maintenance.history, "local_today", lambda: clock["today"])

    class Garage:
        alerts = world.alerts
        configure = staticmethod(world.configure)

        def drive_to(self, km, day=TODAY):
            at = datetime(day.year, day.month, day.day, 9, tzinfo=TORONTO)
            world.reading(at=at, odometer_km=float(km))

        def tick(self, day=TODAY, hour=12):
            clock["today"] = day
            world.tick(datetime(day.year, day.month, day.day, hour, tzinfo=TORONTO))

        def see(self, day=TODAY, **rule):
            with session_factory() as db:
                return maintenance.overview(
                    db, db.get(Vehicle, 1), MaintenanceWatch(**rule), day
                )

        def item(self, name="Permutation", on=date(2026, 1, 1), km=24_000, **every):
            payload = ItemWrite(name=name, since_on=on, since_km=km, **every)
            with session_factory() as db:
                maintenance.save_item(db, 1, None, payload)
            return self.see().items[-1].id

        def tires(self, name, season, **values):
            with session_factory() as db:
                payload = TireSetWrite(name=name, season=season, **values)
                maintenance.save_tires(db, 1, None, payload)
                return db.query(TireSet.id).order_by(TireSet.id.desc()).first()[0]

        def log(self, on, km, entry=None, **values):
            payload = EntryWrite(done_on=on, odometer_km=km, **values)
            with session_factory() as db:
                row = db.get(MaintenanceEntry, entry) if entry else None
                maintenance.save_entry(db, 1, row, payload)
                return db.query(MaintenanceEntry.id).order_by(-MaintenanceEntry.id).first()[0]

    garage = Garage()
    garage.drive_to(24_000, date(2026, 1, 1))
    return garage


# --- Échéances --------------------------------------------------------
@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2026, 1, 31), 1, date(2026, 2, 28)),
        (date(2026, 12, 15), 12, date(2027, 12, 15)),
        (date(2024, 2, 29), 48, date(2028, 2, 29)),
        (date(2026, 11, 30), 3, date(2027, 2, 28)),
    ],
)
def test_add_months(day, months, expected):
    assert maintenance.add_months(day, months) == expected


@pytest.mark.parametrize(
    ("km", "every", "state"),
    [
        (30_000, {"every_km": 13_000}, "ok"),
        (36_000, {"every_km": 13_000}, "soon"),
        (37_000, {"every_km": 13_000}, "late"),
        (30_000, {"every_months": 24}, "ok"),
        (30_000, {"every_months": 12}, "soon"),
        (30_000, {"every_months": 11}, "late"),
        # Le premier des deux atteint
        (30_000, {"every_km": 13_000, "every_months": 11}, "late"),
        (37_500, {"every_km": 13_000, "every_months": 24}, "late"),
    ],
)
def test_first_limit_reached(garage, km, every, state):
    garage.drive_to(km)
    garage.item(**every)
    [item] = garage.see().items
    assert item.state == state


def test_marking_as_done_moves_the_next_date(garage):
    garage.drive_to(37_500)
    item = garage.item(every_km=13_000, every_months=12)
    entry = garage.log(TODAY, 37_500, item_id=item, cost=49.95)
    [done] = garage.see().items
    assert (done.state, done.remaining_km, done.due_km) == ("ok", 13_000, 50_500)
    assert done.due_on == date(2027, 12, 28)

    # Corriger la ligne corrige l'échéance.
    garage.log(date(2026, 12, 20), 37_200, entry=entry, item_id=item)
    [fixed] = garage.see().items
    assert (fixed.due_km, fixed.due_on) == (50_200, date(2027, 12, 20))


def test_an_older_line_added_later_changes_nothing(garage):
    garage.drive_to(37_500)
    item = garage.item(every_km=13_000)
    garage.log(TODAY, 37_500, item_id=item)
    garage.log(date(2026, 6, 1), 30_000, item_id=item)
    assert garage.see().items[0].due_km == 50_500


def test_without_an_odometer_only_the_date_counts(world, session_factory):  # noqa: F811
    with session_factory() as db:
        db.add(
            MaintenanceItem(
                vehicle_id=1,
                name="Filtre",
                every_km=100,
                every_months=24,
                since_on=date(2026, 1, 1),
                since_km=0,
            )
        )
        db.commit()
        found = maintenance.overview(db, db.get(Vehicle, 1), MaintenanceWatch(), TODAY)
    [item] = found.items
    assert (found.odometer_km, item.remaining_km, item.state) == (None, None, "ok")


# --- Fautes de frappe -------------------------------------------------
@pytest.mark.parametrize(
    ("on", "km", "allowed"),
    [
        (TODAY, 30_000, True),
        (TODAY, 30_400, True),
        (TODAY, 300_000, False),
        (TODAY, 3_000, False),
        (date(2026, 6, 1), 27_000, True),
        (date(2026, 6, 1), 31_000, False),
        (date(2026, 6, 1), 20_000, False),
        # Avant le premier relevé : seul le maximum est connu.
        (date(2025, 6, 1), 12_000, True),
        (date(2025, 6, 1), 25_000, False),
        (TODAY + timedelta(days=1), 30_000, False),
    ],
)
def test_the_odometer_must_match_the_readings(garage, on, km, allowed):
    garage.drive_to(30_000)
    if allowed:
        garage.log(on, km, title="Lavage")
    else:
        with pytest.raises(maintenance.Refused):
            garage.log(on, km, title="Lavage")


# --- Pneus ------------------------------------------------------------
def test_tires_match_the_odometer(garage):
    """Ensemble, les jeux ont fait exactement la distance de la voiture."""
    summer = garage.tires("Michelin", "summer", start_km=5_000)
    winter = garage.tires("Nokian", "winter")
    garage.log(date(2026, 1, 1), 24_000, tire_set_id=winter)
    garage.log(date(2026, 4, 20), 28_500, tire_set_id=summer)
    garage.log(date(2026, 11, 10), 39_100, tire_set_id=winter)
    garage.drive_to(41_234)

    found = garage.see().tires
    km = {tires.name: tires.km for tires in found}
    assert km == {"Nokian": 4_500 + 2_134, "Michelin": 5_000 + 10_600}
    assert sum(km.values()) - 5_000 == 41_234 - 24_000
    assert [(t.name, t.mounted, t.mounted_on) for t in found] == [
        ("Nokian", True, date(2026, 11, 10)),
        ("Michelin", False, date(2026, 4, 20)),
    ]


def test_a_forgotten_change_can_be_added(garage):
    summer, winter = garage.tires("Été", "summer"), garage.tires("Hiver", "winter")
    garage.drive_to(41_000)
    garage.log(date(2026, 1, 1), 24_000, tire_set_id=winter)
    garage.log(date(2026, 4, 20), 28_000, tire_set_id=summer)
    assert {t.name: t.km for t in garage.see().tires} == {"Hiver": 4_000, "Été": 13_000}

    with pytest.raises(maintenance.Refused, match="déjà posé"):
        garage.log(date(2026, 5, 1), 29_000, tire_set_id=summer)
    with pytest.raises(maintenance.Refused, match="contredisent"):
        garage.log(date(2026, 4, 1), 29_000, tire_set_id=winter)
    garage.log(date(2026, 11, 10), 39_000, tire_set_id=winter)
    assert {t.name: t.km for t in garage.see().tires} == {"Hiver": 6_000, "Été": 11_000}


def test_mounted_tires_cannot_be_retired(garage, session_factory):
    worn, fresh = garage.tires("Usés", "winter"), garage.tires("Neufs", "winter")
    garage.log(date(2026, 1, 1), 24_000, tire_set_id=worn)
    retired = TireSetWrite(name="Usés", season="winter", retired=True)
    with session_factory() as db:
        with pytest.raises(maintenance.Refused, match="sur la voiture"):
            maintenance.save_tires(db, 1, db.get(TireSet, worn), retired)
        with pytest.raises(maintenance.Refused, match="au carnet"):
            maintenance.delete_tires(db, db.get(TireSet, worn))
    garage.drive_to(30_000)
    garage.log(TODAY, 30_000, tire_set_id=fresh)
    with session_factory() as db:
        maintenance.save_tires(db, 1, db.get(TireSet, worn), retired)
    with pytest.raises(maintenance.Refused, match="retiré"):
        garage.log(TODAY, 30_001, tire_set_id=worn)
    assert {t.name: t.km for t in garage.see().tires} == {"Neufs": 0, "Usés": 6_000}


@pytest.mark.parametrize(
    ("mounted", "day", "expected"),
    [
        ("summer", date(2026, 10, 31), None),
        ("summer", date(2026, 11, 1), ("winter", "soon")),
        ("summer", date(2026, 11, 24), ("winter", "late")),
        ("summer", date(2026, 12, 1), ("winter", "late")),
        ("summer", date(2027, 3, 15), ("winter", "late")),
        # Permis dès le 16 mars
        ("summer", date(2027, 3, 16), None),
        ("winter", date(2027, 4, 14), None),
        ("winter", date(2027, 4, 15), ("summer", "soon")),
        ("winter", date(2026, 12, 1), None),
        ("all_year", date(2026, 12, 1), None),
    ],
)
def test_season_change(garage, mounted, day, expected):
    garage.log(date(2026, 1, 1), 24_000, tire_set_id=garage.tires("Jeu", mounted))
    change = garage.see(day).tire_change
    assert (change and (change.to, change.state)) == expected


def test_season_dates_can_be_moved(garage):
    garage.log(date(2026, 1, 1), 24_000, tire_set_id=garage.tires("Jeu", "summer"))
    assert garage.see(date(2026, 10, 15)).tire_change is None
    assert garage.see(date(2026, 10, 15), winter_on="10-15").tire_change.to == "winter"


@pytest.mark.parametrize(
    "dates",
    [
        {"winter_on": "12-15"},
        {"summer_on": "03-15"},
        {"winter_on": "11-31"},
        {"winter_on": "x"},
    ],
)
def test_impossible_dates_are_refused(dates):
    with pytest.raises(ValueError):
        VehicleConfig(maintenance=dates)


# --- Alertes ----------------------------------------------------------
def test_one_alert_per_stage(garage):
    garage.item("Permutation", every_km=13_000)
    for day in range(1, 29):
        garage.drive_to(30_000 + day * 300, date(2026, 12, day))
        for hour in (9, 15):
            garage.tick(date(2026, 12, day), hour)
    # 36 000 km le 20, 37 000 km le 24 : deux alertes en un mois, pas une par jour.
    assert garage.alerts == [
        "Permutation : dans 1\u202f000 km.",
        "Permutation : dépassé de 200 km.",
    ]


def test_a_new_cycle_alerts_again(garage):
    garage.drive_to(37_500)
    item = garage.item("Permutation", every_km=13_000)
    garage.tick()
    garage.log(TODAY, 37_500, item_id=item)
    garage.tick()
    assert len(garage.alerts) == 1
    later = date(2027, 10, 1)
    garage.drive_to(50_500, later)
    garage.tick(later)
    assert garage.alerts[1:] == ["Permutation : à faire maintenant."]


def test_several_items_make_one_alert(garage):
    garage.drive_to(37_120)
    garage.item("Permutation", every_km=13_000, every_months=11)
    garage.item("Filtre", every_months=12, every_km=13_500)
    garage.tick()
    assert garage.alerts == [
        "Permutation : dépassé de 120 km, à faire depuis le 1er décembre 2026. "
        "Filtre : dans 380 km ou d'ici le 1er janvier 2027."
    ]


def test_a_known_reminder_is_not_repeated_with_a_new_one(garage):
    garage.drive_to(37_120)
    garage.item("Permutation", every_km=13_000)
    garage.item("Filtre", every_km=14_500)
    garage.tick()
    garage.drive_to(37_600, date(2026, 12, 29))
    garage.tick(date(2026, 12, 29))
    assert garage.alerts == [
        "Permutation : dépassé de 120 km.",
        "Filtre : dans 900 km.",
    ]


def test_winter_is_announced_twice_then_silent(garage):
    garage.log(date(2026, 1, 1), 24_000, tire_set_id=garage.tires("Jeu", "summer"))
    day = date(2026, 10, 1)
    while day < date(2027, 3, 20):
        garage.tick(day)
        day += timedelta(days=1)
    assert len(garage.alerts) == 2
    assert "dès le 1er décembre" in garage.alerts[0]
    assert "ne sont pas posés" in garage.alerts[1]


def test_silent_at_night_when_disabled_or_empty(garage):
    garage.tick()
    garage.drive_to(40_000)
    garage.item(every_km=13_000)
    garage.tick(hour=3)
    garage.configure(maintenance={"enabled": False})
    garage.tick()
    assert garage.alerts == []


# --- API --------------------------------------------------------------
@pytest.fixture
def api(client, world):  # noqa: F811
    now = datetime.now(UTC)
    world.reading(at=now - timedelta(minutes=5), odometer_km=30_000.4)

    def call(method="GET", path="", expected=200, **body):
        response = client.request(method, f"/vehicles/1/maintenance{path}", json=body or None)
        assert response.status_code == expected, response.text
        return response.json() if "json" in response.headers["content-type"] else response.text

    return call


def test_full_path_through_the_api(api):
    today = datetime.now(TORONTO).date().isoformat()
    last = {"since_on": "2024-06-01", "since_km": 0}
    seen = api("POST", "/items", name=" Filtre ", every_km=26_000, **last)
    [item] = seen["items"]
    assert (item["name"], item["state"], seen["odometer_km"]) == ("Filtre", "late", 30_000)

    done = {"done_on": today, "odometer_km": 30_000}
    seen = api("POST", "/log", item_id=item["id"], cost=35.5, note="=1+1", **done)
    assert (seen["items"][0]["state"], seen["log"][0]["title"]) == ("ok", "Filtre")

    seen = api("POST", "/tires", name="Nokian", season="winter")
    tires = seen["tires"][0]["id"]
    seen = api("POST", "/log", tire_set_id=tires, **done)
    assert seen["tires"][0]["mounted"] is True
    api("DELETE", f"/tires/{tires}", expected=422)

    # Retirer le suivi garde le carnet.
    seen = api("DELETE", f"/items/{item['id']}")
    assert (seen["items"], [e["title"] for e in seen["log"]]) == (
        [],
        ["Pose : Nokian", "Filtre"],
    )
    lines = api(path="/export").lstrip("\ufeff").split("\r\n")
    assert lines[0] == "Date;Odomètre (km);Travail;Coût ($);Note"
    assert lines[2] == f"{today};30000;Filtre;35,50;'=1+1"


def test_bad_requests(api):
    last = {"since_on": "2024-06-01", "since_km": 0}
    done = {"done_on": "2024-06-01", "odometer_km": 10}
    api("POST", "/items", expected=422, name="Filtre", **last)
    api("POST", "/items", expected=422, name="  ", every_km=1000, **last)
    api("POST", "/log", expected=422, **done)
    api("POST", "/log", expected=422, item_id=99, **done)
    api("PUT", "/log/99", expected=404, title="x", **done)
    api("DELETE", "/items/99", expected=404)


def test_another_car_is_out_of_reach(api, client, session_factory):
    with session_factory() as db:
        db.add(Vehicle(nickname="Autre"))
        db.commit()
    [tires] = api("POST", "/tires", name="Nokian", season="winter")["tires"]
    url = f"/vehicles/2/maintenance/tires/{tires['id']}"
    assert client.delete(url).status_code == 404
    body = {"tire_set_id": tires["id"], "done_on": "2024-06-01", "odometer_km": 1}
    assert client.post("/vehicles/2/maintenance/log", json=body).status_code == 422


@pytest.mark.parametrize(
    ("model", "year", "count"),
    [("IONIQ 5", 2024, 6), ("IONIQ 5 N", 2024, 0), ("IONIQ 5", 2026, 0), (None, None, 0)],
)
def test_suggestions_only_for_the_right_manual(garage, session_factory, model, year, count):
    with session_factory() as db:
        car = db.get(Vehicle, 1)
        car.model, car.model_year = model, year
        db.commit()
    assert len(garage.see().suggestions) == count
    if count:
        garage.item("liquide de frein", every_months=48)
        assert len(garage.see().suggestions) == count - 1


def test_everything_leaves_with_the_vehicle(garage, session_factory):
    garage.item(every_km=13_000)
    garage.log(date(2026, 1, 1), 24_000, tire_set_id=garage.tires("Jeu", "winter"))
    with session_factory() as db:
        db.delete(db.get(Vehicle, 1))
        db.commit()
        for model in (MaintenanceItem, TireSet, MaintenanceEntry):
            assert db.query(model).count() == 0
