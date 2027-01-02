# app/services/resale_pdf.py
"""Mise en page du dossier de revente. Aucune donnée n'est lue ici."""

from __future__ import annotations

import io
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter
from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
)
from reportlab.platypus import Image as Picture

from app.schemas.history import BatteryHealth, BatteryMonth
from app.schemas.maintenance import MaintenanceOverview
from app.schemas.recall import RecallOverview, RecallRead
from app.services import history
from app.services.maintenance import long_date
from app.services.reports import MONTHS, first_of_month, whole
from app.services.resale import Charging, Document, Gap, Resale

FONTS = Path(__file__).parent.parent / "assets" / "fonts"
TEXT, BOLD = "Figtree-Regular", "Figtree-SemiBold"
for _name in (TEXT, BOLD):
    pdfmetrics.registerFont(TTFont(_name, FONTS / f"{_name}.ttf"))
GLYPHS = pdfmetrics.getFont(TEXT).face.charToGlyph

MARGIN = 0.75 * inch
WIDTH, PAGE_HEIGHT = letter[0] - 2 * MARGIN, letter[1] - 2 * MARGIN
# Place gardée au-dessus d'une image : trois lignes au plus
CAPTION = 70
INK, MUTED = HexColor("#191f24"), HexColor("#59636c")
HAIRLINE, GAP_FILL = HexColor("#d9dde1"), HexColor("#eceef1")
SERIES = HexColor("#257de0")

BODY = ParagraphStyle("body", fontName=TEXT, fontSize=10.5, leading=15, textColor=INK)
STYLES = {
    "title": ParagraphStyle("title", BODY, fontName=BOLD, fontSize=25, leading=34),
    "subtitle": ParagraphStyle("subtitle", BODY, fontSize=12, leading=18, textColor=MUTED),
    "h1": ParagraphStyle("h1", BODY, fontName=BOLD, fontSize=15, leading=20, spaceBefore=24),
    "h2": ParagraphStyle("h2", BODY, fontName=BOLD, fontSize=11, spaceBefore=12),
    "body": ParagraphStyle("text", BODY, spaceBefore=5),
    "note": ParagraphStyle(
        "note", BODY, fontSize=9, leading=12.5, textColor=MUTED, spaceBefore=6
    ),
    "cell": BODY,
    "number": ParagraphStyle("number", BODY, alignment=2),
    "head": ParagraphStyle("head", BODY, fontSize=9, leading=12, textColor=MUTED),
    "head-number": ParagraphStyle(
        "head-number", BODY, fontSize=9, leading=12, textColor=MUTED, alignment=2
    ),
}
# Un côté plus long n'apporte rien à l'impression.
MAX_SIDE = 2000
SEASONS = {"winter": "Hiver", "summer": "Été", "all_year": "Quatre saisons"}
ANSWERS = {
    "clear": "Ne touche pas cette voiture",
    "to_repair": "À réparer",
    "repaired": "Réparé le {}",
    None: "Pas vérifié",
}


def render(data: Resale) -> bytes:
    annexes = [_Annexe(n, document) for n, document in enumerate(data.documents, 1)]
    # Le nombre de pages n'est connu qu'une fois la mise en page faite.
    _, count = _build(data, _story(data, annexes), [])
    following = count + 1
    for annexe in annexes:
        annexe.first = following
        following += annexe.pages
    images = [annexe for annexe in annexes if annexe.image]
    numbers = [*range(1, count + 1), *(annexe.first for annexe in images)]
    footers = [f"Page {number} de {following - 1}" for number in numbers]
    content, _ = _build(data, [*_story(data, annexes), *_pictures(images)], footers)
    return _insert(content, annexes)


# ----------------------------------------------------------------------
# Assemblage
# ----------------------------------------------------------------------
class _Annexe:
    """Un document joint : une image sur sa page, ou les pages d'un PDF, intactes."""

    def __init__(self, number: int, document: Document):
        self.number = number
        self.entry = document.entry
        self.first = 0  # Page où il commence
        self.image: bytes | None = None
        self.pdf: bytes | None = None
        self.pages = 0  # 0 : illisible
        # Un fichier abîmé ne doit pas empêcher le reste du dossier.
        try:
            if document.content_type == "application/pdf":
                self.pages = _count_pages(document.data)
                self.pdf = document.data
            else:
                self.image = _clean_image(document.data)
                self.pages = 1
        except Exception:
            self.pages = 0

    @property
    def caption(self) -> str:
        return f"{self.entry.title}, {long_date(self.entry.done_on)}"

    @property
    def place(self) -> str:
        if not self.pages:
            return "Fichier illisible, à remettre à part"
        if self.pages == 1:
            return f"Page {self.first}"
        link = "et" if self.pages == 2 else "à"
        return f"Pages {self.first} {link} {self.first + self.pages - 1}"


def _count_pages(data: bytes) -> int:
    """Avec un essai complet : certains défauts n'apparaissent qu'à la copie."""
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(data)), import_outline=False)
    writer.write(io.BytesIO())
    return len(writer.pages)


def _clean_image(data: bytes) -> bytes:
    """
    L'image refaite, à l'endroit, sans ses renseignements cachés : une photo de
    téléphone contient souvent la position où elle a été prise.
    """
    with Image.open(io.BytesIO(data)) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    page = Image.new("RGB", image.size, "white")
    page.paste(image, mask=image)
    out = io.BytesIO()
    page.save(out, "JPEG", quality=85)
    return out.getvalue()


def _insert(content: bytes, annexes: list[_Annexe]) -> bytes:
    pdfs = [annexe for annexe in annexes if annexe.pdf and annexe.pages]
    if not pdfs:
        return content
    writer = PdfWriter(clone_from=io.BytesIO(content))
    for annexe in pdfs:
        writer.merge(annexe.first - 1, io.BytesIO(annexe.pdf), import_outline=False)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _build(data: Resale, story: list[Flowable], footers: list[str]) -> tuple[bytes, int]:
    """Le PDF et son nombre de pages. Sans `footers`, c'est un essai."""
    name = _name(data)

    def footer(canvas, _) -> None:
        if not footers:
            return
        canvas.setFont(TEXT, 8.5)
        canvas.setFillColor(MUTED)
        y = 0.45 * inch
        canvas.drawString(MARGIN, y, _plain(f"{name}, {long_date(data.prepared_on)}"))
        canvas.drawRightString(MARGIN + WIDTH, y, footers[canvas.getPageNumber() - 1])

    out = io.BytesIO()
    document = BaseDocTemplate(
        out, pagesize=letter, title=_plain(f"{name}, dossier du véhicule"), lang="fr-CA"
    )
    frame = Frame(MARGIN, MARGIN, WIDTH, PAGE_HEIGHT, 0, 0, 0, 0)
    document.addPageTemplates(PageTemplate(frames=[frame], onPage=footer))
    document.build(story)
    return out.getvalue(), document.page


def _pictures(annexes: list[_Annexe]) -> list[Flowable]:
    story: list[Flowable] = []
    for annexe in annexes:
        width, height = ImageReader(io.BytesIO(annexe.image)).getSize()
        scale = min(1, WIDTH / width, (PAGE_HEIGHT - CAPTION) / height)
        story += [
            PageBreak(),
            _text(f"Annexe {annexe.number} : {annexe.caption}", "h2"),
            Spacer(0, 10),
            Picture(io.BytesIO(annexe.image), width * scale, height * scale, hAlign="LEFT"),
        ]
    return story


# ----------------------------------------------------------------------
# Texte et tableaux
# ----------------------------------------------------------------------
def _plain(text: str) -> str:
    """Un caractère absent de la police donnerait un carré vide."""
    text = text.replace("\u202f", "\xa0")
    return "".join(
        c if ord(c) in GLYPHS or c == "\n" else "?" if c.isalpha() else "" for c in text
    )


def _text(text: str, style: str = "body") -> Paragraph:
    return Paragraph(escape(_plain(text)), STYLES[style])


def _decimal(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def _moment(at: datetime) -> str:
    """Tard le soir, la date en UTC est déjà celle du lendemain."""
    return long_date(at.astimezone(history.local_zone()).date())


def _share(part: float, total: float) -> str:
    return f"{part / total * 100:.0f} %" if total else "—"


def _month(month: str) -> str:
    return f"{MONTHS[int(month[5:]) - 1].capitalize()} {month[:4]}"


def _table(head: list[str], rows: list[list], widths: list[float], numbers: int = 0) -> Table:
    """Les `numbers` dernières colonnes sont alignées à droite. Largeurs en parts."""
    first = len(head) - numbers

    def line(cells: list, text: str, number: str) -> list:
        return [
            cell
            if isinstance(cell, list)
            else _text(str(cell), number if index >= first else text)
            for index, cell in enumerate(cells)
        ]

    lines = [line(head, "head", "head-number")] if any(head) else []
    table = Table(
        [*lines, *(line(row, "cell", "number") for row in rows)],
        colWidths=[WIDTH * width / sum(widths) for width in widths],
        repeatRows=len(lines),
        spaceBefore=8,
        hAlign="LEFT",
    )
    table.setStyle(
        [
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, HAIRLINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (0, -1), 0),
            ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]
    )
    return table


def _section(title: str, *content: Flowable) -> list[Flowable]:
    """Le titre ne reste jamais seul au bas d'une page."""
    return [KeepTogether([_text(title, "h1"), *content[:2]]), *content[2:]]


# ----------------------------------------------------------------------
# Contenu
# ----------------------------------------------------------------------
def _name(data: Resale) -> str:
    return " ".join(str(part) for part in ("Hyundai", data.model, data.model_year) if part)


def _story(data: Resale, annexes: list[_Annexe]) -> list[Flowable]:
    story = _cover(data)
    if data.kilometres is not None:
        story += _kilometres(data, data.kilometres)
    if data.battery:
        story += _battery(data, data.battery)
    if data.charging:
        story += _charging(data.charging)
    if data.maintenance:
        story += _maintenance(data.maintenance, annexes)
    if data.recalls:
        story += _recalls(_name(data), data.recalls)
    if annexes:
        story += _annexes(annexes)
    return story


def _cover(data: Resale) -> list[Flowable]:
    facts = [["Odomètre", "Inconnu"]]
    if data.odometer is not None:
        facts = [["Odomètre", f"{whole(data.odometer)} km"]]
    if data.vin:
        facts.append(["Numéro de série", data.vin])
    period = "Aucune"
    if data.period:
        first, last = data.period
        period = f"Du {long_date(first)} au {long_date(last)}. Rien n'a été enregistré avant."
    facts.append(["Données de la voiture", period])
    return [
        _text(_name(data), "title"),
        _text(f"Dossier du véhicule, préparé le {long_date(data.prepared_on)}", "subtitle"),
        Spacer(0, 8),
        _table(["", ""], facts, [1, 2.4]),
        _text(
            "Ce dossier vient des données que la voiture a envoyées à une application "
            "installée par le propriétaire, et du carnet qu'il y tient. Hyundai ne l'a pas "
            "produit. Il ne remplace pas une inspection.",
        ),
        *(_gaps(data.gaps) if data.period else []),
    ]


def _gaps(gaps: list[Gap]) -> list[Flowable]:
    title = _text("Périodes sans données", "h2")
    if not gaps:
        return [
            KeepTogether([title, _text("Aucune interruption de plus de sept jours.", "body")])
        ]
    return [
        KeepTogether(
            [
                title,
                _text(
                    "Plus de sept jours entre deux relevés. Une auto stationnée peut ne rien "
                    "envoyer."
                ),
            ]
        ),
        _table(
            ["Du", "Au", "Distance faite pendant ce temps"],
            [
                [
                    long_date(gap.first),
                    long_date(gap.last),
                    "Inconnue" if gap.km is None else f"{whole(gap.km)} km",
                ]
                for gap in gaps
            ],
            [1, 1, 1.3],
            numbers=1,
        ),
    ]


def _kilometres(data: Resale, days: list[tuple[date, float]]) -> list[Flowable]:
    if len(days) < 2:
        return _section("Kilomètres", _text("Pas assez de relevés pour montrer l'évolution."))
    (first, start), (last, end) = days[0], days[-1]
    length = (last - first).days
    summary = f"{whole(end - start)} km du {long_date(first)} au {long_date(last)}"
    if length >= 30:
        summary += f", soit environ {whole((end - start) / length * 30.4)} km par mois"
    return _section(
        "Kilomètres",
        _text(f"{summary}. L'odomètre indiquait {whole(start)} km au premier relevé."),
        _odometer_chart(days, data),
        *([_text("En gris : périodes sans données.", "note")] if data.gaps else []),
    )


def _battery(data: Resale, battery: BatteryHealth) -> list[Flowable]:
    reference = f"{_decimal(battery.reference_kwh)} kWh"
    method = [
        _text("Comment cette estimation est faite", "h2"),
        _text(
            "La voiture donne l'énergie utilisée chaque jour et le niveau de la batterie. "
            "L'application divise cette énergie par la baisse du niveau, d'une recharge à "
            "l'autre, quand le niveau baisse d'au moins 20 %. Elle retient la médiane du "
            "mois s'il y a au moins trois mesures. La marge est leur écart type, d'au moins "
            "0,5 kWh. Les jours de grand froid, sous −5 °C en moyenne, sont laissés de côté.",
        ),
        _text(
            "C'est une estimation de l'application, pas une mesure de Hyundai. Elle varie "
            "d'un mois à l'autre, surtout avec la température. Elle ne remplace pas un test "
            "de batterie fait par un concessionnaire.",
        ),
    ]
    if not battery.months:
        return _section(
            "Capacité estimée de la batterie",
            _text("Pas assez de mesures pour donner une estimation."),
            *method,
        )
    latest = battery.months[0]
    found = {month.month: month for month in battery.months}
    rows = [_battery_row(month, found.get(month)) for month in _months(data)]
    chart = []
    if len(found) > 1:
        legend = (
            f"Ligne pointillée : capacité de référence, {reference}. Traits verticaux : marge."
        )
        if data.gaps:
            legend += " En gris : périodes sans données."
        chart = [_battery_chart(battery, data), _text(legend, "note")]
    return _section(
        "Capacité estimée de la batterie",
        _text(
            f"Environ {_decimal(latest.capacity_kwh)} kWh, à {_decimal(latest.margin_kwh)} "
            f"kWh près, en {_month(latest.month).lower()}. C'est {latest.percent} % de la "
            f"capacité de référence, {reference}.",
        ),
        *chart,
        KeepTogether(method),
        Spacer(0, 6),
        _table(
            ["Mois", "Capacité estimée", "De la référence", "Mesures"],
            rows,
            [1.3, 1.3, 1, 0.7],
            numbers=3,
        ),
    )


def _battery_row(month: str, found: BatteryMonth | None) -> list[str]:
    if found is None:
        return [_month(month), "Pas assez de mesures", "—", "—"]
    return [
        _month(month),
        f"{_decimal(found.capacity_kwh)} ± {_decimal(found.margin_kwh)} kWh",
        f"{found.percent} %",
        str(found.windows),
    ]


def _months(data: Resale) -> list[str]:
    """Tous les mois de la période, du plus récent au plus ancien."""
    first, month = first_of_month(data.period[0]), first_of_month(data.prepared_on)
    months = []
    while month >= first:
        months.append(month.strftime("%Y-%m"))
        month = first_of_month(month, 1)
    return months


def _charging(charging: Charging) -> list[Flowable]:
    if not charging.sessions:
        return _section("Habitudes de recharge", _text("Aucune recharge dans les données."))
    places = [
        ("À la maison", charging.home),
        ("Ailleurs", charging.public),
        ("Lieu inconnu", charging.unknown),
    ]
    energy = sum(place.energy_kwh for _, place in places)
    levels = zip(("80 % ou moins", "81 à 90 %", "91 à 100 %"), charging.levels, strict=True)
    return _section(
        "Habitudes de recharge",
        _table(
            ["Lieu", "Recharges", "Énergie", "Part de l'énergie"],
            [
                [
                    name,
                    whole(place.sessions),
                    f"{whole(place.energy_kwh)} kWh",
                    _share(place.energy_kwh, energy),
                ]
                for name, place in places
                if place.sessions
            ],
            [1.4, 1, 1, 1],
            numbers=3,
        ),
        Spacer(0, 6),
        _table(
            ["Niveau à la fin", "Recharges", "Part des recharges"],
            [
                [name, whole(count), _share(count, sum(charging.levels))]
                for name, count in levels
            ],
            [2.4, 1, 1],
            numbers=2,
        ),
        _text(
            "L'application déduit les recharges de la hausse du niveau entre deux relevés. "
            "L'énergie est estimée, sauf si la borne l'a facturée. Une recharge faite pendant "
            "une période sans données n'est pas comptée. Les données ne disent pas si une "
            "borne était rapide.",
            "note",
        ),
    )


def _maintenance(upkeep: MaintenanceOverview, annexes: list[_Annexe]) -> list[Flowable]:
    numbers = {annexe.entry.id: annexe.number for annexe in annexes}

    def work(entry) -> str:
        number = numbers.get(entry.id)
        return f"{entry.title} (annexe {number})" if number else entry.title

    intro = _text(
        "Selon le carnet du propriétaire. Un travail qu'il n'y a pas noté n'apparaît pas ici."
        if upkeep.log
        else "Aucun travail n'est noté au carnet du propriétaire."
    )
    story = [intro]
    if upkeep.log:
        story.append(
            _table(
                ["Date", "Travail", "Odomètre"],
                [
                    [long_date(e.done_on), work(e), f"{whole(e.odometer_km)} km"]
                    for e in upkeep.log
                ],
                [1.2, 2.8, 0.9],
                numbers=1,
            )
        )
    section = _section("Entretien", *story)
    if upkeep.tires:
        section.append(
            KeepTogether(
                [
                    _text("Pneus", "h2"),
                    _table(
                        ["Jeu", "Saison", "État", "Distance faite"],
                        [
                            [
                                tires.name,
                                SEASONS[tires.season],
                                "Sur la voiture"
                                if tires.mounted
                                else "Ne sert plus"
                                if tires.retired
                                else "Rangé",
                                f"{whole(tires.km)} km",
                            ]
                            for tires in upkeep.tires
                        ],
                        [1.8, 1, 1, 1],
                        numbers=1,
                    ),
                ]
            )
        )
    return section


def _recalls(name: str, found: RecallOverview) -> list[Flowable]:
    if found.checked_at is None:
        return _section(
            "Rappels de sécurité",
            _text("La liste de Transports Canada n'a pas encore été consultée."),
        )
    source = (
        f"Liste de Transports Canada pour la {name}, consultée le {_moment(found.checked_at)}."
    )
    if not found.recalls:
        return _section("Rappels de sécurité", _text(f"{source} Aucun rappel trouvé."))
    checked = (
        f"Numéro de série vérifié chez Hyundai le {_moment(found.vin_checked_at)}, "
        "selon le propriétaire."
        if found.vin_checked_at
        else "Le numéro de série n'a pas été vérifié chez Hyundai."
    )
    return _section(
        "Rappels de sécurité",
        _text(
            f"{source} Un rappel vise un modèle, pas toujours chaque voiture : seul Hyundai "
            f"le sait, par le numéro de série. {checked}"
        ),
        _table(
            ["Rappel", "Sujet", "Cette voiture"],
            [[recall.number, _subject(recall), _answer(recall)] for recall in found.recalls],
            [0.8, 3, 1.4],
        ),
    )


def _subject(recall: RecallRead) -> list[Flowable]:
    lines = [_text(recall.system or "Détails non reçus", "cell")]
    if recall.day:
        lines.append(_text(long_date(recall.day), "head"))
    if recall.issue:
        lines.append(_text(recall.issue, "head"))
    return lines


def _answer(recall: RecallRead) -> str:
    if recall.replaced_by:
        return f"Remplacé par {recall.replaced_by}"
    return ANSWERS[recall.answer].format(
        long_date(recall.repaired_on) if recall.repaired_on else ""
    )


def _annexes(annexes: list[_Annexe]) -> list[Flowable]:
    return _section(
        "Annexes",
        _text("Documents joints par le propriétaire, reproduits tels quels."),
        _table(
            ["Annexe", "Travail", "Emplacement"],
            [[str(annexe.number), annexe.caption, annexe.place] for annexe in annexes],
            [0.6, 3, 1.4],
        ),
    )


# ----------------------------------------------------------------------
# Graphiques
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class _Plot:
    """Le temps en largeur, une seule mesure en hauteur."""

    drawing: Drawing
    x: Callable[[date], float]
    y: Callable[[float], float]


LEFT, BOTTOM, HEIGHT = 46, 20, 165


def _plot(data: Resale, low: float, high: float) -> _Plot:
    first, last = data.period[0], data.prepared_on
    step = _step(high - low)
    low, high = low // step * step, -(-high // step) * step
    drawing = Drawing(WIDTH, BOTTOM + HEIGHT + 18)

    def x(day: date) -> float:
        # Le dernier point garde la place de sa pastille.
        part = (day - first).days / max(1, (last - first).days)
        return LEFT + part * (WIDTH - LEFT - 8)

    def y(value: float) -> float:
        return BOTTOM + (value - low) / (high - low) * HEIGHT

    for gap in data.gaps:
        left, right = x(gap.first), x(gap.last)
        drawing.add(
            Rect(left, BOTTOM, right - left, HEIGHT, fillColor=GAP_FILL, strokeColor=None)
        )
    for index in range(round((high - low) / step) + 1):
        value = low + index * step
        drawing.add(_rule(LEFT, y(value), WIDTH, y(value)))
        drawing.add(_label(LEFT - 8, y(value) - 3, whole(value), "end"))
    for day, text in _dates(first, last):
        drawing.add(_rule(x(day), BOTTOM, x(day), BOTTOM - 4))
        drawing.add(_label(x(day), 4, text, "end" if day == last else "start"))
    return _Plot(drawing, x, y)


def _step(span: float) -> float:
    """Quelques lignes seulement, à des valeurs rondes."""
    size = 10 ** (len(str(int(max(span, 1)))) - 1)
    for step in (size * 2, size, size / 2, size / 5):
        if span / step >= 2.5:
            return max(step, 1)
    return max(size / 10, 1)


def _dates(first: date, last: date) -> list[tuple[date, str]]:
    """Au plus six premiers du mois, avec la place d'écrire, ou les deux bouts."""
    starts = []
    month = first_of_month(last)
    while month >= first:
        starts.append(month)
        month = first_of_month(month, 1)
    starts.reverse()
    step = max(1, -(-len(starts) // 6))
    shown = [day for day in starts[::step] if last - day >= (last - first) / 8]
    if len(shown) < 2:
        return [(first, long_date(first)), (last, long_date(last))]
    return [(day, f"{MONTHS[day.month - 1]} {day.year}") for day in shown]


def _rule(x1: float, y1: float, x2: float, y2: float) -> Line:
    return Line(x1, y1, x2, y2, strokeColor=HAIRLINE, strokeWidth=0.5)


def _label(x: float, y: float, text: str, anchor: str) -> String:
    return String(
        x, y, _plain(text), fontName=TEXT, fontSize=8.5, fillColor=MUTED, textAnchor=anchor
    )


def _dot(x: float, y: float) -> Circle:
    return Circle(x, y, 3.5, fillColor=SERIES, strokeColor=white, strokeWidth=1.5)


def _odometer_chart(days: list[tuple[date, float]], data: Resale) -> Drawing:
    plot = _plot(data, days[0][1], max(days[-1][1], days[0][1] + 10))
    silent = {gap.first for gap in data.gaps}
    line: list[float] = []
    for day, km in days:
        line += [plot.x(day), plot.y(km)]
        # Rien n'est tracé là où rien n'est connu.
        if day in silent or day == days[-1][0]:
            plot.drawing.add(
                PolyLine(line, strokeColor=SERIES, strokeWidth=2, strokeLineJoin=1)
            )
            line = []
    plot.drawing.add(_dot(plot.x(days[-1][0]), plot.y(days[-1][1])))
    return plot.drawing


def _battery_chart(battery: BatteryHealth, data: Resale) -> Drawing:
    reference = battery.reference_kwh
    low = min(reference * 0.85, *(m.capacity_kwh - m.margin_kwh for m in battery.months))
    high = max(reference, *(m.capacity_kwh + m.margin_kwh for m in battery.months))
    plot = _plot(data, low, high + 2)
    at = plot.y(reference)
    plot.drawing.add(
        Line(LEFT, at, WIDTH, at, strokeColor=MUTED, strokeWidth=1.5, strokeDashArray=(6, 4))
    )
    for month in battery.months:
        day = date.fromisoformat(f"{month.month}-15")
        x = plot.x(min(max(day, data.period[0]), data.prepared_on))
        margin = [plot.y(month.capacity_kwh + sign * month.margin_kwh) for sign in (-1, 1)]
        plot.drawing.add(Line(x, margin[0], x, margin[1], strokeColor=SERIES, strokeWidth=2))
        plot.drawing.add(_dot(x, plot.y(month.capacity_kwh)))
    return plot.drawing
