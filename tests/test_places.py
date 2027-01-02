import json

import pytest
import requests

from app.core.config import Settings, settings
from app.services import places
from app.services.places import Unavailable


class Service:
    def __init__(self):
        self.calls, self.status = [], 200
        self.rows = [{"display_name": "Gaspé, Québec", "lat": "48.83", "lon": "-64.48"}]

    def get(self, url, params, headers, timeout):
        self.calls.append((params, headers))
        response = requests.Response()
        response.status_code = self.status
        response._content = json.dumps(self.rows).encode()
        return response


@pytest.fixture
def service(monkeypatch):
    service = Service()
    monkeypatch.setattr(places.requests, "get", service.get)
    clock = {"now": 100.0}
    service.slept = []

    def sleep(seconds):
        service.slept.append(seconds)
        clock["now"] += seconds

    monkeypatch.setattr(places.time, "sleep", sleep)
    monkeypatch.setattr(places.time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(places, "_last", 0.0)
    places._search.cache_clear()
    return service


def test_only_the_text_is_sent(service):
    [found] = places.search("  Gaspé   centre ")
    assert (found.name, found.latitude, found.longitude) == ("Gaspé, Québec", 48.83, -64.48)
    [(params, headers)] = service.calls
    assert params == {
        "q": "gaspé centre",
        "format": "jsonv2",
        "limit": 5,
        "countrycodes": "ca,us",
        "accept-language": "fr-CA,fr",
    }
    assert "bluelink-fastapi-gateway" in headers["User-Agent"]


def test_one_request_per_second_and_never_twice_the_same(service):
    places.search("gaspé")
    places.search("GASPÉ ")
    places.search("matane")
    assert len(service.calls) == 2
    assert service.slept == [0, 1]


@pytest.mark.parametrize(("status", "rows"), [(500, []), (200, {"error": "x"}), (200, [{}])])
def test_a_failure_is_not_remembered(service, status, rows, caplog):
    known = service.rows
    service.status, service.rows = status, rows
    with pytest.raises(Unavailable):
        places.search("gaspé")
    service.status, service.rows = 200, known
    assert places.search("gaspé")
    assert "gasp" not in caplog.text.lower()


def test_can_be_turned_off(service, monkeypatch):
    assert Settings(GEOCODER_URL="off").GEOCODER_URL == ""
    monkeypatch.setattr(settings, "GEOCODER_URL", "")
    with pytest.raises(Unavailable, match="désactivée"):
        places.search("gaspé")
    assert service.calls == []
