"""
Avec le vrai Valhalla et un petit réseau inventé, à peu près à l'échelle du Québec :
quelques grandes routes entre des villes, et un quadrillage de rues dans chacune.
"""

import hashlib
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
import requests

from app.services import history, routing
from app.services.routing import MapStore, OffMap, Unavailable

FILE = Path(__file__).parent / "maps" / "routes_inventees.osm.pbf"
MAP = FILE.read_bytes()
QUEBEC, MONTREAL = (46.8139, -71.2080), (45.5089, -73.5617)
VICTORIAVILLE = (46.17, -71.96)
URL = "https://exemple.ca/quebec-latest.osm.pbf"


class Site:
    """Ce que répond le site des cartes."""

    def __init__(self):
        self.content, self.length, self.digest, self.status = MAP, len(MAP), None, 200
        self.gate = threading.Event()
        self.gate.set()
        self.urls = []

    def get(self, url, **_):
        self.urls.append(url)
        answer = requests.Response()
        if url.endswith(".md5"):
            answer.status_code = 200 if self.digest else 404
            answer._content = f"{self.digest}  quebec-latest.osm.pbf".encode()
            return answer
        answer.status_code = self.status
        answer.headers["Content-Length"] = str(self.length)
        answer.iter_content = self._chunks
        answer.close = lambda: None
        return answer

    def _chunks(self, _):
        half = len(self.content) // 2
        yield self.content[:half]
        self.gate.wait(10)
        yield self.content[half:]


@pytest.fixture
def site(monkeypatch):
    site = Site()
    monkeypatch.setattr(routing.requests, "get", site.get)
    return site


@pytest.fixture
def maps(site, tmp_path):
    return MapStore(tmp_path / "carte", URL)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Une seule préparation pour tous les calculs d'itinéraire."""
    store, site = MapStore(tmp_path_factory.mktemp("carte"), URL), Site()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(routing.requests, "get", site.get)
        store.start()
        store.wait(60)
    assert store.ready, store.state()
    return store


def prepare(maps):
    maps.start()
    maps.wait(60)
    return maps.state()


# --- Carte ----------------------------------------------------------------
def test_nothing_is_downloaded_by_itself(maps, site):
    assert maps.state() == routing.MapState(None, "quebec", None, None, None)
    with pytest.raises(Unavailable, match="pas encore préparée"):
        routing.route([QUEBEC, MONTREAL], maps)
    assert site.urls == []


def test_prepares_then_cleans_up(maps, site):
    site.digest = hashlib.md5(MAP).hexdigest()
    state = prepare(maps)
    assert state.built_at and not state.error and not state.stage
    files = sorted(path.name for path in maps.folder.iterdir())
    assert files == ["config.json", "map.json", "tiles.tar"]
    maps.remove()
    assert not maps.ready and list(maps.folder.iterdir()) == []


def test_shows_the_progress_and_can_stop(maps, site):
    site.gate.clear()
    maps.start()
    while maps.state().percent != 50:
        assert maps.state().stage == "download"
    maps.start()  # Sans effet : déjà en cours
    threading.Timer(0.1, site.gate.set).start()
    maps.cancel()
    maps.wait(10)
    assert maps.state() == routing.MapState(None, "quebec", None, None, None)
    assert len(site.urls) == 1
    assert prepare(maps).built_at


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"digest": "0" * 32}, "incomplète"),
        ({"length": len(MAP) + 1}, "incomplète"),
        ({"status": 404}, "ne se télécharge pas"),
        ({"content": b"pas une carte", "length": 13}, "a échoué"),
        ({"length": 10**15}, "Go libres"),
    ],
)
def test_a_failed_update_keeps_the_old_map(maps, site, changes, message):
    first = prepare(maps)
    vars(site).update(changes)
    state = prepare(maps)
    assert message in state.error
    assert state.built_at == first.built_at
    assert routing.route([QUEBEC, MONTREAL], maps).legs
    assert not (maps.folder / "work").exists()


def test_a_lack_of_memory_is_explained(maps, monkeypatch, tmp_path):
    """Docker arrête ainsi un programme qui prend trop de mémoire."""
    killed = tmp_path / "tue"
    killed.write_text("#!/bin/sh\nkill -9 $$\n")
    killed.chmod(0o755)
    monkeypatch.setattr(routing, "_program", lambda _: str(killed))
    assert "mémoire" in prepare(maps).error


# --- Itinéraire -------------------------------------------------------------
def test_a_route(built):
    found = routing.route([QUEBEC, MONTREAL], built)
    [leg] = found.legs
    straight = history.distance_km(*QUEBEC, *MONTREAL)
    assert straight < leg.km < straight * 1.3
    assert 60 < leg.km / leg.minutes * 60 < 110
    assert history.distance_km(*leg.shape[0], *QUEBEC) < 1
    assert history.distance_km(*leg.shape[-1], *MONTREAL) < 1
    assert not found.ferry


def test_one_leg_between_each_point(built):
    found = routing.route([QUEBEC, VICTORIAVILLE, MONTREAL], built)
    direct = routing.route([QUEBEC, MONTREAL], built).legs[0]
    first, second = found.legs
    assert history.distance_km(*first.shape[-1], *VICTORIAVILLE) < 1
    assert first.km + second.km == pytest.approx(direct.km, rel=0.05)


def test_outside_the_map(built):
    with pytest.raises(OffMap, match="quebec"):
        routing.route([QUEBEC, (43.0, -79.0)], built)


@pytest.mark.parametrize("failure", ["bad", "slow", "missing"])
def test_a_crash_stays_apart(built, monkeypatch, caplog, failure):
    def run(*_, **__):
        if failure == "slow":
            raise subprocess.TimeoutExpired(["valhalla", str(QUEBEC)], 1)
        if failure == "missing":
            raise FileNotFoundError
        return subprocess.CompletedProcess([], -11, stdout="", stderr="46.8139")

    monkeypatch.setattr(routing.subprocess, "run", run)
    with pytest.raises(Unavailable, match="Réessaie"):
        routing.route([QUEBEC, MONTREAL], built)
    assert "46.8" not in caplog.text


def test_valhalla_is_never_loaded_here():
    """Un plantage de ce module emporterait l'application."""
    code = "import sys, app.main; print('valhalla' in sys.modules)"
    found = subprocess.run(
        [shutil.which("python"), "-c", code], capture_output=True, text=True, check=True
    )
    assert found.stdout.strip().endswith("False")
