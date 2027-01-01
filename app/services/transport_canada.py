# app/services/transport_canada.py
"""
Base de données des rappels de Transports Canada (données ouvertes, sans compte).

Elle se cherche par marque et par année, pas par numéro de série : elle dit quels
modèles sont visés, jamais si une voiture précise l'est. Seules la marque et
l'année sont envoyées; le modèle est trié ici.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime

import requests

logger = logging.getLogger(__name__)

URL = "https://data.tc.gc.ca/v1.3/api/eng/vehicle-recall-database"
PAGE = "https://recalls-rappels.canada.ca/fr/avis-rappel/numero-rappel-transports-canada-{}-{}"
MAKE = "HYUNDAI"
# Sans limite précisée, le service ne retourne que 25 lignes.
MAX_ROWS = 3000


class Unavailable(Exception):
    """Aucune réponse, ou une réponse illisible. Ne veut jamais dire « aucun rappel »."""


@dataclass(frozen=True)
class ListedRecall:
    number: str
    model: str
    day: date | None


@dataclass(frozen=True)
class RecallDetails:
    system: str | None
    sections: dict[str, str]
    replaces: list[str] = field(default_factory=list)
    replaced_by: str | None = None


def _rows(path: str) -> list[dict[str, str]]:
    try:
        response = requests.get(
            f"{URL}/{path}", params={"format": "json", "limit": MAX_ROWS}, timeout=10
        )
        response.raise_for_status()
        return [
            {
                _letters(item["Name"]): str(item["Value"]["Literal"] or "").strip()
                for item in row
            }
            for row in response.json()["ResultSet"]
        ]
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("Rappels de Transports Canada indisponibles : %s", type(exc).__name__)
        raise Unavailable from exc


def _letters(name: str) -> str:
    return re.sub(r"[^A-Z]", "", name.upper())


def _find(row: dict[str, str], *parts: str) -> str:
    return next((v for name, v in row.items() if all(p in name for p in parts)), "")


def _day(text: str) -> date | None:
    for pattern in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(re.split(r"[ T]", text)[0], pattern).date()
        except ValueError:
            continue
    return None


def list_recalls(year: int) -> list[ListedRecall]:
    rows = _rows(f"recall/make-name/{MAKE}/year-range/{year}-{year}")
    found = [
        ListedRecall(number, model, _day(_find(row, "RECALLDATE")))
        for row in rows
        if (number := re.sub(r"\D", "", _find(row, "RECALLNUMBER")))
        and (model := _find(row, "MODELNAME"))
    ]
    if rows and not found:
        logger.warning("Rappels de Transports Canada : format de réponse inconnu")
        raise Unavailable
    return found


def get_details(number: str) -> RecallDetails:
    rows = _rows(f"recall-summary/recall-number/{number}")
    if not rows:
        raise Unavailable
    row = rows[0]
    text = _description(row)
    if not text:
        raise Unavailable
    return RecallDetails(
        system=_find(row, "SYSTEMTYPE", "FTXT") or _find(row, "SYSTEMTYPE") or None,
        sections=split_text(text),
        replaces=_numbers(text, r"\b(?:remplace|replaces|supersedes)\b"),
        replaced_by=next(
            iter(_numbers(text, r"\b(?:remplacé|replaced|superseded)\s+(?:par|by)\b")), None
        ),
    )


def _description(row: dict[str, str]) -> str:
    """Le texte français, sinon l'anglais, même si le champ change de nom."""
    titled = [value for value in row.values() if _HEADING.search(value)]
    french = [value for value in titled if re.search(r"problème|mesures? corr", value, re.I)]
    choices = [_find(row, "COMMENT", "FTXT"), *french, *titled, _find(row, "COMMENT")]
    return next(filter(None, choices), "")


HEADINGS = {
    "issue": r"problème|issue",
    "note": r"remarque|nota|note",
    "risk": r"risques? pour la sécurité|safety risk",
    "remedy": r"mesures? correctives?|corrective actions?",
}
_HEADING = re.compile(
    r"(?:^|(?<=[\s.]))(?:"
    + "|".join(f"(?P<{key}>{names})" for key, names in HEADINGS.items())
    + r")\s*:\s*",
    re.IGNORECASE,
)


def split_text(text: str) -> dict[str, str]:
    """
    Sépare problème, remarque, risque et réparation. Ce qui n'a pas de titre reste
    avec le problème : rien du texte officiel n'est perdu.
    """
    parts: dict[str, list[str]] = {}
    key, start = "issue", 0
    for heading in _HEADING.finditer(text):
        parts.setdefault(key, []).append(text[start : heading.start()])
        key, start = heading.lastgroup or "issue", heading.end()
    parts.setdefault(key, []).append(text[start:])
    joined = {name: " ".join(" ".join(found).split()) for name, found in parts.items()}
    return {name: content for name, content in joined.items() if content}


def _numbers(text: str, verb: str) -> list[str]:
    """Numéros de rappel cités dans une phrase qui contient ce verbe."""
    found = re.findall(verb + r"([^.;\n]*)", text, re.IGNORECASE)
    numbers = re.findall(r"\b(\d{4})-?(\d{3})\b", " ".join(found))
    return list(dict.fromkeys("".join(number) for number in numbers))


def same_model(wanted: str, listed: str) -> bool:
    """
    « IONIQ 5 » reconnaît « Ioniq5 » et « IONIQ 5 N », mais pas « IONIQ » ni
    « IONIQ 6 ». Un nom plus précis que le nôtre est gardé : mieux vaut un rappel
    à vérifier de trop qu'un rappel manqué.
    """
    ours, theirs = (re.findall(r"[A-Z]+|\d+", name.upper()) for name in (wanted, listed))
    return bool(ours) and theirs[: len(ours)] == ours


def page(number: str) -> str:
    return PAGE.format(number, MAKE.lower())
