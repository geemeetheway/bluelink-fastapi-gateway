# app/services/routing.py
"""
Itinéraire calculé sur ce serveur, avec Valhalla et une carte d'OpenStreetMap.

Le départ et l'arrivée ne sortent pas d'ici. Chaque calcul est un programme à part :
s'il plante ou manque de mémoire, l'application qui commande la voiture continue.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import requests

from app.core.config import settings

logger = logging.getLogger(__name__)

# Pendant la préparation, par rapport à la taille de la carte téléchargée
SPACE_FACTOR = 5
ROUTE_TIMEOUT = 60
DOWNLOAD_CHUNK = 1024 * 1024
# Réponses de Valhalla
OFF_MAP = {170, 171}
NO_ROUTE = {154, 442}


class Unavailable(Exception):
    """Le message est montré à l'utilisateur."""


class OffMap(Unavailable):
    pass


@dataclass(frozen=True)
class Step:
    """Un bout de route à vitesse à peu près égale."""

    km: float
    minutes: float


@dataclass(frozen=True)
class Leg:
    steps: list[Step]
    shape: list[tuple[float, float]]

    @property
    def km(self) -> float:
        return sum(step.km for step in self.steps)

    @property
    def minutes(self) -> float:
        return sum(step.minutes for step in self.steps)


@dataclass(frozen=True)
class Route:
    legs: list[Leg]
    ferry: bool


@dataclass(frozen=True)
class MapState:
    """`stage` : ce qui est en cours. Nul : rien."""

    built_at: datetime | None
    name: str
    stage: str | None
    percent: int | None
    error: str | None


class Cancelled(Exception):
    pass


# ----------------------------------------------------------------------
# Programmes de Valhalla
# ----------------------------------------------------------------------
def _package() -> Path:
    """Le dossier du module, sans le charger dans ce programme-ci."""
    found = importlib.util.find_spec("valhalla")
    if found is None or not found.submodule_search_locations:
        raise Unavailable("Le calcul d'itinéraire n'est pas installé.")
    return Path(found.submodule_search_locations[0])


def _program(name: str) -> str:
    return str(_package() / "bin" / name)


def _write_config(folder: Path, work: Path) -> Path:
    """La configuration d'origine, avec nos dossiers, et sans vélo ni piétons."""
    made = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, valhalla; "
            "print(json.dumps(valhalla.get_config(tile_extract='', tile_dir='')))",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    config = json.loads(made.stdout.splitlines()[-1])
    config["mjolnir"].update(
        tile_dir=str(work / "tiles"),
        tile_extract=str(folder / "tiles.tar"),
        include_bicycle=False,
        include_pedestrian=False,
    )
    path = work / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


# ----------------------------------------------------------------------
# Carte
# ----------------------------------------------------------------------
class MapStore:
    """La carte, téléchargée et préparée à la demande seulement."""

    def __init__(self, folder: Path | None = None, url: str | None = None) -> None:
        self._folder = folder
        self._url = url
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._process: subprocess.Popen | None = None
        self._cancelled = threading.Event()
        self._stage: str | None = None
        self._percent: int | None = None
        self._error: str | None = None

    @property
    def folder(self) -> Path:
        return self._folder or settings.ROUTING_DIR

    @property
    def url(self) -> str:
        return self._url or settings.ROUTING_MAP_URL

    def state(self) -> MapState:
        return MapState(self._built_at(), map_name(self.url), *self._progress())

    def _progress(self) -> tuple[str | None, int | None, str | None]:
        return self._stage, self._percent, self._error

    def _built_at(self) -> datetime | None:
        try:
            info = json.loads((self.folder / "map.json").read_text(encoding="utf-8"))
            return datetime.fromisoformat(info["built_at"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    @property
    def ready(self) -> bool:
        return self._built_at() is not None

    def start(self) -> None:
        """Sans effet si une préparation est en cours. L'ancienne carte sert jusqu'à la fin."""
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._cancelled.clear()
            self._stage, self._percent, self._error = "download", 0, None
            self._thread = threading.Thread(target=self._prepare, daemon=True)
            self._thread.start()

    def wait(self, seconds: float) -> None:
        if self._thread:
            self._thread.join(seconds)

    def cancel(self) -> None:
        self._cancelled.set()
        if process := self._process:
            process.terminate()

    def remove(self) -> None:
        """Libère le disque."""
        self.cancel()
        self.wait(30)
        self._error = None
        for name in ("map.json", "config.json", "tiles.tar"):
            (self.folder / name).unlink(missing_ok=True)

    def _prepare(self) -> None:
        work = self.folder / "work"
        try:
            shutil.rmtree(work, ignore_errors=True)
            (work / "tiles").mkdir(parents=True)
            source = self._download(work)
            self._build(work, source)
        except Cancelled:
            pass
        except Unavailable as exc:
            self._error = str(exc)
        except requests.RequestException:
            self._error = "La carte ne se télécharge pas. Réessaie plus tard."
        except OSError as exc:
            logger.warning("Préparation de la carte : %s", exc)
            self._error = "La carte n'a pas pu être enregistrée. Reste-t-il de l'espace ?"
        except Exception:
            logger.exception("Préparation de la carte")
            self._error = "La préparation de la carte a échoué."
        finally:
            shutil.rmtree(work, ignore_errors=True)
            self._stage = self._percent = None

    def _download(self, work: Path) -> Path:
        path, digest = work / "map.osm.pbf", hashlib.md5(usedforsecurity=False)
        with requests.get(self.url, stream=True, timeout=30) as response:
            response.raise_for_status()
            total = int(response.headers.get("Content-Length") or 0)
            self._check_space(total)
            done = 0
            with path.open("wb") as out:
                for chunk in response.iter_content(DOWNLOAD_CHUNK):
                    if self._cancelled.is_set():
                        raise Cancelled
                    out.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    self._percent = round(done / total * 100) if total else None
        expected = self._published_digest()
        if (total and done != total) or (expected and expected != digest.hexdigest()):
            raise Unavailable("La carte reçue est incomplète. Réessaie.")
        return path

    def _check_space(self, size: int) -> None:
        needed = size * SPACE_FACTOR
        if shutil.disk_usage(self.folder).free < needed:
            raise Unavailable(
                f"Il faut environ {max(1, round(needed / 1e9))} Go libres pour préparer "
                "la carte."
            )

    def _published_digest(self) -> str | None:
        """Somme de contrôle publiée par Geofabrik. Un autre site n'en a pas toujours."""
        try:
            answer = requests.get(f"{self.url}.md5", timeout=30)
            found = re.match(r"[0-9a-f]{32}\b", answer.text) if answer.ok else None
        except requests.RequestException:
            return None
        return found[0] if found else None

    def _build(self, work: Path, source: Path) -> None:
        self._stage, self._percent = "build", None
        config = _write_config(self.folder, work)
        self._run(_program("valhalla_build_tiles"), "-c", str(config), str(source))
        source.unlink()
        self._stage = "pack"
        packed = work / "tiles.tar"
        # Un seul fichier : plus rapide à ouvrir, et remplacé d'un coup.
        made = json.loads(config.read_text(encoding="utf-8"))
        made["mjolnir"]["tile_extract"] = str(packed)
        packing = work / "pack.json"
        packing.write_text(json.dumps(made), encoding="utf-8")
        self._run(
            sys.executable, str(_package() / "valhalla_build_extract.py"), "-c", str(packing)
        )
        if not packed.is_file():
            raise Unavailable("La carte préparée est vide.")
        os.replace(packed, self.folder / "tiles.tar")
        os.replace(config, self.folder / "config.json")
        info = {"built_at": datetime.now(UTC).isoformat(), "source": self.url}
        (self.folder / "map.json").write_text(json.dumps(info), encoding="utf-8")

    def _run(self, *command: str) -> None:
        """Après l'application qui commande la voiture : la préparation peut attendre."""
        if self._cancelled.is_set():
            raise Cancelled
        gently = ("nice", "-n", "10") if shutil.which("nice") else ()
        self._process = subprocess.Popen(
            (*gently, *command),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
        )
        try:
            _, errors = self._process.communicate()
            code = self._process.returncode
        finally:
            self._process = None
        if self._cancelled.is_set():
            raise Cancelled
        if code == 0:
            return
        logger.warning("Carte : %s, code %s, %s", Path(command[0]).name, code, errors[-500:])
        if code in (-9, 137):
            raise Unavailable(
                "La mémoire a manqué pendant la préparation. Donne plus de mémoire à Docker."
            )
        raise Unavailable("La préparation de la carte a échoué.")


def map_name(url: str) -> str:
    """« quebec-latest.osm.pbf » devient « quebec »."""
    return re.sub(r"(-latest)?\.osm\.pbf$", "", url.rsplit("/", 1)[-1])


store = MapStore()


# ----------------------------------------------------------------------
# Itinéraire
# ----------------------------------------------------------------------
def route(points: list[tuple[float, float]], maps: MapStore | None = None) -> Route:
    """Par ces points, dans l'ordre. Une étape entre chacun."""
    maps = maps or store
    if not maps.ready:
        raise Unavailable("La carte n'est pas encore préparée.")
    request = {
        "locations": [{"lat": lat, "lon": lon} for lat, lon in points],
        "costing": "auto",
        "units": "kilometers",
        "directions_type": "maneuvers",
    }
    try:
        answer = subprocess.run(
            [
                _program("valhalla_service"),
                str(maps.folder / "config.json"),
                "route",
                json.dumps(request),
            ],
            capture_output=True,
            text=True,
            timeout=ROUTE_TIMEOUT,
        )
        found = json.loads(answer.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        # Sans détail : la demande contient les positions.
        logger.warning("Calcul d'itinéraire : %s", type(exc).__name__)
        raise Unavailable("Le calcul d'itinéraire a échoué. Réessaie.") from exc
    if code := found.get("error_code"):
        if code in OFF_MAP:
            raise OffMap(
                f"Cet endroit n'est pas sur la carte «\u00a0{map_name(maps.url)}\u00a0»."
            )
        if code in NO_ROUTE:
            raise Unavailable("Aucune route ne relie ces endroits sur la carte.")
        logger.warning("Calcul d'itinéraire : erreur %s", code)
        raise Unavailable("Le calcul d'itinéraire a échoué.")
    return _read(found["trip"])


def _read(trip: dict) -> Route:
    return Route(
        legs=[
            Leg(
                steps=[
                    Step(step["length"], step["time"] / 60)
                    for step in leg["maneuvers"]
                    if step["length"] > 0
                ],
                shape=decode(leg["shape"]),
            )
            for leg in trip["legs"]
        ],
        ferry=bool(trip["summary"].get("has_ferry")),
    )


def decode(shape: str) -> list[tuple[float, float]]:
    """Polyligne compressée, à six décimales."""
    points, values, shift, result = [], [0, 0], 0, 0
    which = 0
    for letter in shape:
        value = ord(letter) - 63
        result |= (value & 0x1F) << shift
        shift += 5
        if value >= 0x20:
            continue
        values[which] += ~(result >> 1) if result & 1 else result >> 1
        if which:
            points.append((values[0] / 1e6, values[1] / 1e6))
        which, shift, result = 1 - which, 0, 0
    return points
