import json
from datetime import UTC, date, datetime, timedelta

import pytest
import requests
from pydantic import SecretStr

from app.core.config import settings
from app.services import charging_stations
from app.services.charging_stations import Offer, StationStore, Unavailable

NOW = datetime(2027, 1, 2, 12, tzinfo=UTC)


def unit(level="dc_fast", **connectors):
    return {
        "charging_level": level,
        "connectors": {
            name: {"power_kw": power, "port_count": count}
            for name, (power, count) in connectors.items()
        },
    }


def row(**changes):
    return {
        "id": 1,
        "station_name": "Halte inventée",
        "street_address": "1 rue Inventée",
        "city": "Ville",
        "latitude": 46.5,
        "longitude": -72.1,
        "ev_network": "Circuit électrique",
        "ev_pricing": None,
        "access_days_time": "24 hours daily",
        "date_last_confirmed": "2026-12-20",
        "restricted_access": False,
        "ev_connector_types": ["J1772COMBO"],
        "ev_dc_fast_num": 2,
        "ev_charging_units": [unit(J1772COMBO=(180, 1)), unit(J1772COMBO=(180, 1))],
        **changes,
    }


class Service:
    def __init__(self):
        self.rows, self.status, self.calls, self.down = [row()], 200, [], False

    def get(self, url, params, timeout):
        self.calls.append((url, params))
        if self.down:
            raise requests.ConnectionError(f"{url}?api_key=secret")
        response = requests.Response()
        response.status_code = self.status
        response._content = json.dumps({"fuel_stations": self.rows}).encode()
        return response


@pytest.fixture
def service(monkeypatch):
    service = Service()
    monkeypatch.setattr(charging_stations.requests, "get", service.get)
    monkeypatch.setattr(settings, "STATIONS_API_KEY", SecretStr("cle-inventee"))
    return service


@pytest.fixture
def store(service, tmp_path):
    return StationStore(tmp_path / "bornes")


def test_reads_a_station(store):
    [station] = store.get(NOW).stations
    assert station.offers == (Offer("ccs", 180, 2),)
    assert (station.network, station.address) == (
        "Circuit électrique",
        "1 rue Inventée, Ville",
    )
    assert (station.confirmed_on, station.hours) == (date(2026, 12, 20), "24 h sur 24")


def test_one_offer_per_plug_and_power(service, store):
    service.rows = [
        row(
            ev_charging_units=[
                unit(J1772COMBO=(50, 1), CHADEMO=(50, 1)),
                unit(J1772COMBO=(180, 1)),
                unit(J1772COMBO=(180, 1), TESLA=(180, 1)),
                unit("2", J1772=(7, 4), J1772COMBO=(7, 4)),
            ]
        )
    ]
    [station] = store.get(NOW).stations
    assert station.offers == (
        Offer("ccs", 50, 1),
        Offer("ccs", 180, 2),
        Offer("tesla", 180, 1),
    )


def test_french_comes_first(service, store):
    service.rows = [
        row(access_days_time_fr="De 8 h à 20 h", ev_pricing_fr="Gratuit", ev_pricing="Free"),
        row(id=2, access_days_time=None),
    ]
    first, second = store.get(NOW).stations
    assert (first.hours, first.pricing) == ("De 8 h à 20 h", "Gratuit")
    assert second.hours is None


def test_a_station_without_details(service, store):
    service.rows = [row(ev_charging_units=None, ev_dc_fast_num=3, ev_network="Non-Networked")]
    [station] = store.get(NOW).stations
    assert station.offers == (Offer("ccs", None, 3),)
    assert station.network is None


def test_useless_stations_are_left_out(service, store):
    service.rows = [
        row(id=2, restricted_access=True),
        row(id=3, ev_connector_types=["CHADEMO"], ev_charging_units=[unit(CHADEMO=(50, 1))]),
        row(id=4, latitude=None),
        row(id=5),
    ]
    assert [station.id for station in store.get(NOW).stations] == [5]


def test_asks_for_the_whole_country_once_a_day(service, store):
    """Rien dans la demande ne dit où on va."""
    store.get(NOW)
    store.get(NOW + timedelta(hours=23))
    [(_, params)] = service.calls
    assert params == {
        "api_key": "cle-inventee",
        "country": "CA",
        "fuel_type": "ELEC",
        "ev_charging_level": "dc_fast",
        "status": "E",
        "access": "public",
        "limit": "all",
    }
    store.get(NOW + timedelta(hours=24))
    assert len(service.calls) == 2


def test_the_list_survives_a_restart_and_a_failure(service, store, tmp_path, caplog):
    first = store.get(NOW)
    service.down = True
    again = StationStore(tmp_path / "bornes")
    assert again.known() == first
    late = NOW + timedelta(days=3)
    assert again.get(late) == first
    assert again.get(late + timedelta(minutes=9)) == first
    assert len(service.calls) == 2
    service.down = False
    assert again.get(late + timedelta(minutes=10)).fetched_at == late + timedelta(minutes=10)
    assert "secret" not in caplog.text and "cle-inventee" not in caplog.text


@pytest.mark.parametrize(
    ("status", "rows", "message"),
    [
        (403, [], "refusée"),
        (429, [], "trop servi"),
        (500, [], "ne répond pas"),
        (200, [], "ne répond pas"),
        (200, [{"id": 1}], "ne répond pas"),
        (200, "abc", "ne répond pas"),
    ],
)
def test_a_failure_is_never_an_empty_country(service, store, status, rows, message):
    service.status, service.rows = status, rows
    with pytest.raises(Unavailable, match=message):
        store.get(NOW)
    # Le prochain essai n'attend pas : il n'y a rien à montrer.
    service.status, service.rows = 200, [row()]
    assert len(store.get(NOW).stations) == 1


def test_without_a_key(service, store, monkeypatch):
    monkeypatch.setattr(settings, "STATIONS_API_KEY", None)
    with pytest.raises(Unavailable, match="clé gratuite"):
        store.get(NOW)
    assert service.calls == []
