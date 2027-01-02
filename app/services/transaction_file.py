# app/services/transaction_file.py
"""
Lire le fichier CSV d'un réseau de bornes, sans en connaître le format.

Aucun réseau ne documente le sien. Une colonne se reconnaît donc à son nom ET à ce
qu'elle contient. Rien n'est deviné en silence : ce qui a été compris est montré avant
d'être enregistré. Voir `charge_import.py`.
"""

from __future__ import annotations

import codecs
import csv
import io
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, time, timedelta, timezone

MAX_ROWS = 5000
# Lignes regardées pour reconnaître le séparateur, les titres et les colonnes
SAMPLE = 200
TITLE_WITHIN = 20


class Unreadable(Exception):
    """Le message est montré tel quel."""


@dataclass(frozen=True)
class Table:
    header: list[str]
    # Numéro de la ligne dans le fichier, et ses cases, autant que de titres
    rows: list[tuple[int, list[str]]]

    def column(self, index: int) -> list[str]:
        return [cells[index] for _, cells in self.rows]


@dataclass(frozen=True)
class Columns:
    start: int | None = None
    # Seulement si l'heure est dans une colonne à part
    time: int | None = None
    cost: int | None = None
    energy: int | None = None
    place: int | None = None


# ----------------------------------------------------------------------
# Du fichier au tableau
# ----------------------------------------------------------------------
def read_table(data: bytes) -> Table:
    text = _decode(data)
    found = [table for delimiter in ";,\t|" if (table := _table(text, delimiter))]
    if not found:
        raise Unreadable("Aucune colonne dans ce fichier. Est-ce bien un CSV ?")
    # Des montants « 12,50 » imitent des colonnes : le bon séparateur ne coupe pas les nombres.
    table = max(found, key=_sense)
    if len(table.rows) > MAX_ROWS:
        raise Unreadable(
            f"Ce fichier dépasse {MAX_ROWS} lignes. Choisis une période plus courte."
        )
    if not table.rows:
        raise Unreadable("Ce fichier ne contient aucune transaction.")
    return table


def _decode(data: bytes) -> str:
    if data.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        raise Unreadable("C'est un classeur Excel. Enregistre-le en CSV, puis réessaie.")
    try:
        utf16 = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
        text = data.decode("utf-16" if utf16 else "utf-8-sig")
    except UnicodeDecodeError:
        # Ce qu'Excel écrit sous Windows
        text = data.decode("cp1252", errors="replace")
    if "\0" in text:
        raise Unreadable("Ce fichier n'est pas un CSV.")
    return text


def _table(text: str, delimiter: str) -> Table | None:
    """Ce que donne ce séparateur. Nul : il n'y a pas de colonnes."""
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    lines = []
    try:
        for cells in reader:
            cells = [cell.strip() for cell in cells]
            if any(cells):
                lines.append((reader.line_num, cells))
    except csv.Error:
        return None
    widths = Counter(len(cells) for _, cells in lines[:SAMPLE] if len(cells) > 1)
    if not widths:
        return None
    # Un titre, une période ou une adresse précèdent parfois les colonnes.
    top = next(
        (i for i, (_, cells) in enumerate(lines[:TITLE_WITHIN]) if _titles(cells) >= 2), None
    )
    if top is None:
        width = max(widths, key=widths.get)
        top = next(i for i, (_, cells) in enumerate(lines) if len(cells) == width)
    header, rows = lines[top][1], lines[top + 1 :]
    if any(map(_is_date, header)):
        # Pas de titres : cette ligne est déjà une transaction.
        header, rows = [""] * len(header), lines[top:]
    size = len(header)
    return Table(
        header=[name or f"Colonne {i + 1}" for i, name in enumerate(header)],
        rows=[(line, (cells + [""] * size)[:size]) for line, cells in rows],
    )


# ----------------------------------------------------------------------
# Reconnaître les colonnes
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Kind:
    # Du nom le plus sûr au plus vague
    names: tuple[str, ...]
    never: str
    fits: Callable[[str], bool]


def _is_date(text: str) -> bool:
    return bool(parse_date(text, True) or parse_date(text, False))


_NOT_START = (
    r"\b(fin|end|ended|stop|factur\w*|paiement|payment|billing|creat\w*|duree|duration)\b"
)
_PLACES = r"\b(borne|station|site|parc|park|lieu|location|emplacement|charger)\b"
_NAME = r"\b(nom|name)\b"

KINDS = {
    "start": Kind(
        (
            r"\b(debut|start|started|begin)\b",
            r"date.*\b(heure|time)\b|horodat|timestamp",
            r"^date\b",
            r"\bdate\b",
            r"^(heure|time)\b",
        ),
        _NOT_START,
        _is_date,
    ),
    "energy": Kind(
        (r"kwh", r"energ", r"consomm", r"\bwh\b"),
        r"[$/]|\b(prix|cout|price|cost|tarif|rate|montant|amount|par|per)\b",
        lambda text: parse_number(text) is not None,
    ),
    "cost": Kind(
        (
            r"total.*\b(ttc|incl\w*|avec|with)\b",
            r"^(grand |montant |cout |amount |cost )?total\b",
            r"\btotal\b",
            r"\b(montant|amount|cout|cost|paye|paid|price|prix)\b|\$",
        ),
        r"kwh|energ|/|unit|subtotal|\b(tps|tvq|tvh|gst|qst|hst)\b|^(total (des )?)?tax"
        r"|\b(tarif|rate|solde|balance|duree|duration|temps|time|minutes?|sous|sub)\b"
        r"|\b(avant|before|hors|sans|excl\w*)\b.*tax",
        lambda text: parse_number(text) is not None,
    ),
    "place": Kind(
        (
            f"{_NAME}.*{_PLACES}|{_PLACES}.*{_NAME}",
            _PLACES,
            r"\b(adresse|address|ville|city)\b",
        ),
        r"\b(id|no|numero|number|type|etat|status|statut|puissance|power)\b",
        lambda text: any(char.isalpha() for char in text),
    ),
    "time": Kind(
        (r"\b(heure|time)\b", r"\b(debut|start)\b"),
        _NOT_START,
        lambda text: parse_time(text) is not None,
    ),
}


def _plain(name: str) -> str:
    """« StartTime », « start_time » et « Start time » se valent."""
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).replace("_", " ")
    letters = unicodedata.normalize("NFD", spaced)
    return " ".join(
        "".join(c for c in letters if not unicodedata.combining(c)).lower().split()
    )


def _named(kind: Kind, name: str, pattern: str) -> bool:
    return bool(re.search(pattern, name)) and not re.search(kind.never, name)


def _titles(cells: list[str]) -> int:
    """Combien de sortes de colonnes cette ligne nomme."""
    names = [_plain(cell) for cell in cells]
    return sum(
        any(_named(kind, name, pattern) for pattern in kind.names for name in names)
        for key, kind in KINDS.items()
        if key != "time"
    )


def _sense(table: Table) -> tuple[int, int]:
    """Combien de ses colonnes sont faites de dates ou de nombres, puis combien en tout."""
    size = len(table.header)
    clean = sum(
        _mostly(table.column(i), lambda text: _is_date(text) or parse_number(text) is not None)
        for i in range(size)
    )
    return clean, size


def guess_columns(table: Table) -> Columns:
    found: dict[str, int] = {}
    for key in ("start", "energy", "cost", "place"):
        _guess(table, key, found)
    if "start" in found and not _mostly(table.column(found["start"]), _has_time):
        _guess(table, "time", found)
    return Columns(**found)


def _guess(table: Table, key: str, found: dict[str, int]) -> None:
    kind = KINDS[key]
    names = [_plain(name) for name in table.header]
    for pattern in kind.names:
        for index, name in enumerate(names):
            if index in found.values() or not _named(kind, name, pattern):
                continue
            if _mostly(table.column(index), kind.fits):
                found[key] = index
                return


def _mostly(values: Iterable[str], test: Callable[[str], bool]) -> bool:
    filled = [value for value in values if value][:SAMPLE]
    return sum(map(test, filled)) * 2 > len(filled)


def _has_time(text: str) -> bool:
    found = parse_date(text, True) or parse_date(text, False)
    return found is not None and found.time is not None


def says_utc(name: str) -> bool:
    return bool(re.search(r"\b(utc|gmt)\b", _plain(name)))


# ----------------------------------------------------------------------
# Nombres
# ----------------------------------------------------------------------
def parse_number(text: str) -> float | None:
    """« 12,50 $ », « $1,234.56 », « 1 234,56 » ou « (3.00) », qui est négatif."""
    bare = re.sub(r"(?i)cad|ca(?=\$)|kwh|wh|[$\s']", "", text.replace("\u2212", "-"))
    negative = bare.startswith(("-", "(")) or bare.endswith("-")
    bare = bare.strip("-+()")
    if not re.fullmatch(r"\d[\d.,]*|[.,]\d+", bare):
        return None
    if {".", ","} <= set(bare):
        # Le dernier des deux marque les décimales, l'autre les milliers.
        last = max(bare.rfind("."), bare.rfind(","))
        whole, decimals = re.sub(r"[.,]", "", bare[:last]), bare[last + 1 :]
        bare = f"{whole}.{decimals}"
    bare = bare.replace(",", ".")
    if bare.count(".") > 1:
        return None
    return -float(bare) if negative else float(bare)


# ----------------------------------------------------------------------
# Dates
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Moment:
    day: date
    time: time | None
    zone: timezone | None


_CLOCK = (
    r"(?P<hour>\d{1,2})\s*[:hH]\s*(?P<minute>\d{2})(?:\s*[:m]\s*(?P<second>\d{2})(?:[.,]\d+)?)?"
    r"\s*(?P<half>[aApP]\.?\s?[mM]\.?)?"
)
_ZONE = r"(?P<zone>Z|UTC|GMT|[+-]\d{2}:?\d{2})"
_AFTER = rf"(?:[\sT,]+(?:à\s+|at\s+)?{_CLOCK}\s*{_ZONE}?\s*[A-Z]{{0,4}})?"
_YEAR_FIRST = re.compile(rf"(?P<y>\d{{4}})[-/.](?P<m>\d{{1,2}})[-/.](?P<d>\d{{1,2}}){_AFTER}")
_YEAR_LAST = re.compile(
    rf"(?P<a>\d{{1,2}})[-/.](?P<b>\d{{1,2}})[-/.](?P<y>\d{{4}}|\d{{2}}){_AFTER}"
)
_WEEKDAY = r"(?:[^\W\d]+\.?,?\s+)?"
_DAY_MONTH = re.compile(
    rf"{_WEEKDAY}(?P<d>\d{{1,2}})(?:er)?[\s-](?P<name>[^\W\d]+)\.?,?[\s-]"
    rf"(?P<y>\d{{4}}){_AFTER}"
)
_MONTH_DAY = re.compile(
    rf"{_WEEKDAY}(?P<name>[^\W\d]+)\.?\s(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s"
    rf"(?P<y>\d{{4}}){_AFTER}"
)
# Français et anglais, sans accents
_MONTHS = (
    r"jan",
    r"fe[vb]",
    r"mar",
    r"a[vp]r",
    r"ma[iy]",
    r"ju?in|jun",
    r"juil|jul",
    r"aou|aug",
    r"sep",
    r"oct",
    r"nov",
    r"dec",
)


def parse_date(text: str, day_first: bool) -> Moment | None:
    """`day_first` ne sert qu'aux dates comme 05/12/2026."""
    text = " ".join(text.split())
    if found := _YEAR_FIRST.fullmatch(text):
        year, month, day = found["y"], found["m"], found["d"]
    elif found := _YEAR_LAST.fullmatch(text):
        day, month = (found["a"], found["b"]) if day_first else (found["b"], found["a"])
        year = found["y"] if len(found["y"]) == 4 else f"20{found['y']}"
    elif found := _DAY_MONTH.fullmatch(text) or _MONTH_DAY.fullmatch(text):
        name = _plain(found["name"])
        month = next((i for i, m in enumerate(_MONTHS, 1) if re.match(m, name)), 0)
        year, day = found["y"], found["d"]
    else:
        return None
    try:
        return Moment(
            date(int(year), int(month), int(day)),
            _clock(found) if found["hour"] else None,
            _zone(found["zone"]),
        )
    except ValueError:
        return None


def parse_time(text: str) -> time | None:
    found = re.fullmatch(_CLOCK, text.strip())
    try:
        return _clock(found) if found else None
    except ValueError:
        return None


def _clock(found: re.Match) -> time:
    hour = int(found["hour"])
    if found["half"]:
        if not 1 <= hour <= 12:
            raise ValueError("heure impossible")
        hour = hour % 12 + (12 if found["half"][0] in "pP" else 0)
    return time(hour, int(found["minute"]), int(found["second"] or 0))


def _zone(text: str | None) -> timezone | None:
    if text is None:
        return None
    if text[0] not in "+-":
        return UTC
    gap = timedelta(hours=int(text[1:3]), minutes=int(text[-2:]))
    return timezone(-gap if text[0] == "-" else gap)


def day_comes_first(values: list[str], today: date) -> tuple[bool | None, str | None]:
    """L'ordre du jour et du mois. Nul, avec un exemple, si les deux sont possibles."""
    tested = [(v, parse_date(v, True), parse_date(v, False)) for v in values]
    # Une date future trahit le mauvais ordre. Un jour de marge, pour les fuseaux.
    limit = today + timedelta(days=1)
    day_first = sum(d is not None and d.day <= limit for _, d, _ in tested)
    month_first = sum(m is not None and m.day <= limit for _, _, m in tested)
    if day_first != month_first:
        return day_first > month_first, None
    example = next((v for v, d, m in tested if d and m and d.day != m.day), None)
    return (True, None) if example is None else (None, example)
