"""Les fichiers sont inventés : aucun réseau ne documente le sien."""

from datetime import UTC, date, datetime, time, timedelta

import pytest

from app.api.v1 import routes_public_charges
from app.db.models.public_charge import ChargeReceipt, PublicCharge
from app.services import charge_import, transaction_file
from app.services.transaction_file import (
    Columns,
    Unreadable,
    day_comes_first,
    guess_columns,
    parse_date,
    parse_number,
    parse_time,
    read_table,
)
from tests.test_public_charges import NOON, road  # noqa: F401
from tests.test_reports import AWAY, HOME, charge

URL = "/vehicles/1/public-charges"

# À l'heure du Québec : la recharge détectée va de 7 h à 7 h 30, le 20 décembre.
FRENCH = """\
Relevé des sessions
Période;2026-12-01;2026-12-31

No de session;Nom du parc;Borne;Début;Fin;Durée;Énergie (kWh);Sous-total;TPS;TVQ;Montant total ($)
9001;Halte de Drummondville;CEA-10;2026-12-20 07:04;2026-12-20 07:29;00:25:00;31,42;14,10;0,71;1,41;16,22
9002;Marché Jean-Talon;CEA-22;2026-12-22 18:40;2026-12-22 20:10;01:30:00;9,8;2,61;0,13;0,26;3,00
Total;;;;;;41,22;16,71;0,84;1,67;19,22
"""  # noqa: E501
ENGLISH = """\
Session ID,Start Date,Start Time,End Time,Station Name,Energy Delivered,Price per kWh,Total Cost
A1,12/20/2026,7:04 AM,7:29 AM,"Drummondville, rest area",31.42 kWh,$0.45,$16.22
A2,12/22/2026,6:40 PM,8:10 PM,Jean-Talon,9.8 kWh,$0.27,$3.00
"""  # noqa: E501


@pytest.fixture
def send(client, road):  # noqa: F811
    def send(text, **choice):
        data = text if isinstance(text, bytes) else text.encode()
        return client.post(f"{URL}/import", content=data, params=choice)

    return send


def lines(answer):
    assert answer.status_code == 200, answer.text
    return [(line["state"], line["cost"]) for line in answer.json()["lines"]]


def payments(road):  # noqa: F811
    road.expire_all()
    return road.query(PublicCharge).order_by(PublicCharge.at, PublicCharge.id).all()


# --- Le fichier ---------------------------------------------------------
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "utf-16"])
def test_a_french_file_is_understood(encoding):
    table = read_table(FRENCH.encode(encoding))
    assert table.header[1] == "Nom du parc"
    assert table.rows[0][0] == 5
    assert guess_columns(table) == Columns(start=3, cost=10, energy=6, place=1)


def test_an_english_file_is_understood():
    table = read_table(ENGLISH.encode())
    assert guess_columns(table) == Columns(start=1, time=2, cost=7, energy=5, place=4)


@pytest.mark.parametrize("delimiter", [";", "\t", "|"])
def test_decimal_commas_are_not_columns(delimiter):
    rows = [["Date", "Montant", "kWh"], ["2026-12-20 07:04", "16,22", "31,42"]]
    text = "\r\n".join(delimiter.join(row) for row in rows)
    table = read_table(text.encode())
    assert table.rows == [(2, rows[1])]


def test_commas_in_the_titles_and_the_places():
    text = "Date\tLieu, ville\tMontant, total\n2026-12-20\tL’Islet, QC\t16,22\n"
    table = read_table(text.encode("cp1252"))
    assert table.rows == [(2, ["2026-12-20", "L’Islet, QC", "16,22"])]


def test_lines_before_the_titles_are_not_titles():
    text = "Date du relevé;2026-12-31\nDate;Montant\n2026-12-20;5\n"
    assert read_table(text.encode()).header == ["Date", "Montant"]


def test_decimal_commas_without_known_titles():
    for title in ("Quand\tCombien\tCombien de jus\n", ""):
        text = f"{title}2026-12-20\t16,22\t31,42\n2026-12-22\t3,00\t9,80\n"
        table = read_table(text.encode())
        assert table.column(1) == ["16,22", "3,00"]


def test_a_column_is_judged_on_most_of_its_lines():
    text = "Date,Total,Montant\n2026-12-20,oui,5\n2026-12-21,non,6\n2026-12-22,3,7\n"
    assert guess_columns(read_table(text.encode())).cost == 2


def test_a_file_without_titles():
    table = read_table(b"2026-12-20 07:04,16.22\n2026-12-22 18:40,3.00\n")
    assert table.header == ["Colonne 1", "Colonne 2"]
    assert len(table.rows) == 2
    assert guess_columns(table) == Columns()


def test_unknown_titles_are_kept_for_the_person():
    table = read_table(b"Quand,Combien\n2026-12-20 07:04,16.22\n")
    assert table.header == ["Quand", "Combien"]
    assert guess_columns(table) == Columns()


def test_a_short_or_long_line_does_not_break_the_others():
    table = read_table(b"Date,Montant,kWh\n2026-12-20,5\n2026-12-21,6,7,8\n\n")
    assert [cells for _, cells in table.rows] == [
        ["2026-12-20", "5", ""],
        ["2026-12-21", "6", "7"],
    ]


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"PK\x03\x04classeur", "Excel"),
        (b"\xd0\xcf\x11\xe0ancien", "Excel"),
        (b"", "Aucune colonne"),
        (b"bonjour\nle monde\n", "Aucune colonne"),
        (b"%PDF-1.7\0\0;\0", "pas un CSV"),
        (b"Date,Montant\n", "aucune transaction"),
        (b"Date,Montant\n" + b"2026-12-20,5\n" * 5001, "5000 lignes"),
        (b'Date,Montant\n"' + b"x" * 200_000, "Aucune colonne"),
    ],
)
def test_what_cannot_be_read_is_explained(data, why):
    with pytest.raises(Unreadable, match=why):
        read_table(data)


@pytest.mark.parametrize(
    ("titles", "cells", "expected"),
    [
        # Le nom ne suffit pas : la colonne doit contenir ce qu'elle annonce.
        ("Date|Total|Montant", "2026-12-20|oui|5", {"start": 0, "cost": 2}),
        # Avec les taxes plutôt que sans
        (
            "Date|Montant avant taxes|Montant taxes incluses",
            "2026-12-20|4|5",
            {"start": 0, "cost": 2},
        ),
        ("Date|Total taxes|Total", "2026-12-20|1|5", {"start": 0, "cost": 2}),
        ("Date|Solde|Coût|Tarif", "2026-12-20|90|5|0,45", {"start": 0, "cost": 2}),
        ("Date|Durée totale|Montant", "2026-12-20|45|5", {"start": 0, "cost": 2}),
        ("Date|Total énergie|Total", "2026-12-20|9|5", {"start": 0, "energy": 1, "cost": 2}),
        ("Date|Coût ($/kWh)|Coût ($)", "2026-12-20|0,4|5", {"start": 0, "cost": 2}),
        # Le début, pas la fin ni la facture
        (
            "Date de facturation|Fin|Date de début|Montant",
            "2026-12-31|2026-12-21|2026-12-20|5",
            {"start": 2, "cost": 3},
        ),
        (
            "startTime|endTime|cost",
            "2026-12-20 7:00|2026-12-20 8:00|5",
            {"start": 0, "cost": 2},
        ),
        ("start_time|amount_paid", "2026-12-20 7:00|5", {"start": 0, "cost": 1}),
        # Une colonne ne sert qu'une fois
        ("Date|Coût de la borne", "2026-12-20|5 CAD", {"start": 0, "cost": 1}),
        # L'heure est déjà dans la date.
        ("Date|Heure|Montant", "2026-12-20 7:04|12:04|5", {"start": 0, "cost": 2}),
        # Ni un numéro, ni un état
        (
            "Date|Montant|No de borne|Type de borne|Adresse",
            "2026-12-20|5|A12|BRCC|1, rue X",
            {"start": 0, "cost": 1, "place": 4},
        ),
    ],
)
def test_columns_by_name_and_content(titles, cells, expected):
    table = read_table(f"{titles}\n{cells}\n".encode())
    assert guess_columns(table) == Columns(**expected)


# --- Montants et dates --------------------------------------------------
@pytest.mark.parametrize(
    ("text", "value"),
    [
        *(("12,50 $", 12.5), ("$1,234.56", 1234.56), ("1\u202f234,56", 1234.56)),
        *(("CA$12.50", 12.5), ("12.50 CAD", 12.5), ("31.42 kWh", 31.42), ("12,345", 12.345)),
        *(("-3,00 $", -3), ("(3.00)", -3), ("\u22124,00", -4), ("3.00-", -3), ("0", 0)),
        *(
            ("", None),
            ("gratuit", None),
            ("1.2.3", None),
            ("2026-12-20", None),
            ("7:04", None),
        ),
    ],
)
def test_amounts(text, value):
    assert parse_number(text) == value


@pytest.mark.parametrize(
    "text",
    [
        *("2026-12-20 13:05", "2026-12-20T13:05:00", "2026/12/20 13 h 05", "20/12/2026 13:05"),
        *("20/12/26 1:05 PM", "20 déc. 2026 à 13:05", "dimanche 20 décembre 2026, 13 h 05"),
        *(
            "Dec 20, 2026 1:05 p.m.",
            "Sun, December 20th, 2026 at 1:05 PM",
            "20-Dec-2026 13:05",
        ),
    ],
)
def test_dates(text):
    found = parse_date(text, True)
    assert (found.day, found.time) == (date(2026, 12, 20), time(13, 5))


@pytest.mark.parametrize("number", range(1, 13))
def test_every_month_in_both_languages(number):
    french = "janvier février mars avril mai juin juillet août septembre octobre novembre"
    english = "January February March April May June July August September October November"
    for names in (f"{french} décembre", f"{english} December"):
        name = names.split()[number - 1]
        for written in (name, name[: 4 if name.startswith("jui") else 3]):
            assert parse_date(f"2 {written} 2026", True).day == date(2026, number, 2)


@pytest.mark.parametrize(
    "text",
    ["", "x", "2026-02-30", "32/12/2026", "2026-12-20 25:00", "3 brumaire 2026", "12.50"],
)
def test_not_dates(text):
    assert parse_date(text, True) is None


@pytest.mark.parametrize(
    ("text", "value"),
    [("12:30 AM", time(0, 30)), ("12:30 PM", time(12, 30)), ("13:30 PM", None), ("7", None)],
)
def test_times(text, value):
    assert parse_time(text) == value


@pytest.mark.parametrize(
    ("values", "answer"),
    [
        (["05/12/2026", "20/12/2026"], (True, None)),
        (["12/05/2026", "12/20/2026"], (False, None)),
        # Le 1er février 2027 n'est pas encore arrivé.
        (["02/01/2027"], (True, None)),
        (["01/02/2027"], (False, None)),
        (["03/04/2026", "05/06/2026"], (None, "03/04/2026")),
        (["04/04/2026", "2026-12-20", ""], (True, None)),
    ],
)
def test_the_order_of_day_and_month(values, answer):
    assert day_comes_first(values, date(2027, 1, 2)) == answer


# --- Montrer, puis enregistrer -----------------------------------------
def test_nothing_is_saved_before_asking(send, road):  # noqa: F811
    report = send(FRENCH).json()
    assert payments(road) == []
    assert report["batch"] is None
    first, second, total = report["lines"]
    assert first == {
        "line": 5,
        "state": "new",
        "reason": None,
        "at": "2026-12-20T12:04:00Z",
        "has_time": True,
        "cost": 16.22,
        "energy_kwh": 31.42,
        "place": "Halte de Drummondville",
        "detected": True,
        "by_hand": None,
    }
    assert (second["state"], second["detected"]) == ("new", False)
    assert (total["state"], total["reason"]) == ("skipped", "Date illisible.")
    assert (report["start"], report["cost"], report["energy"]) == (3, 10, 6)
    assert report["example"][1] == "Halte de Drummondville"


@pytest.mark.parametrize("text", [FRENCH, ENGLISH])
def test_payments_join_the_detected_charge(send, road, text):  # noqa: F811
    assert send(text, save=True).json()["batch"] == 1
    alone, paid = road.sessions()
    assert (paid.cost, paid.energy_kwh, paid.from_level) == (16.22, 31.4, 50)
    assert paid.charges[0].network == "Circuit électrique"
    # Montrée même sans recharge correspondante
    assert (alone.cost, alone.energy_kwh, alone.from_level) == (3, 9.8, None)
    assert alone.ended_at == datetime(2026, 12, 22, 23, 40, tzinfo=UTC)


def test_the_same_file_twice_adds_nothing(send, road):  # noqa: F811
    send(FRENCH, save=True)
    again = send(FRENCH, save=True)
    assert lines(again) == [("known", 16.22), ("known", 3), ("skipped", None)]
    assert again.json()["batch"] is None
    assert len(payments(road)) == 2


def test_a_longer_period_adds_only_what_is_new(send, road):  # noqa: F811
    send(FRENCH, save=True)
    more = "9003;Lévis;CEA-3;2026-12-24 10:00;;;5;;;;2,00\nTotal;"
    longer = send(FRENCH.replace("Total;", more), save=True)
    assert [state for state, _ in lines(longer)] == ["known", "known", "new", "skipped"]
    assert [p.cost for p in payments(road)] == [16.22, 3, 2]


def test_a_corrected_payment_does_not_come_back(send, road, client):  # noqa: F811
    send(FRENCH, save=True)
    first = payments(road)[0]
    body = {"at": "2026-12-20T12:04:00Z", "cost": 20, "network": "FLO"}
    client.put(f"{URL}/{first.id}", json=body)
    assert lines(send(FRENCH, save=True))[0][0] == "known"
    assert [(p.cost, p.network) for p in payments(road)][0] == (20, "FLO")


def test_the_same_transactions_in_another_file(send, road):  # noqa: F811
    """Autre langue, autres colonnes : l'empreinte change, pas le moment ni le montant."""
    send(FRENCH, save=True)
    assert lines(send(ENGLISH, save=True)) == [("known", 16.22), ("known", 3)]
    assert len(payments(road)) == 2


def test_two_close_transactions_are_both_kept(send, road):  # noqa: F811
    text = (
        "Date,Montant,kWh\n2026-12-20 07:04,5,9\n2026-12-20 07:05,5,9\n2026-12-20 07:20,5,9\n"
    )
    assert [state for state, _ in lines(send(text, save=True))] == ["new"] * 3
    assert lines(send(text, save=True)) == [("known", 5)] * 3
    [session] = road.sessions()
    assert (session.cost, session.energy_kwh) == (15, 27)


def test_a_known_payment_stands_for_its_own_line_only(send, road):  # noqa: F811
    """Même minute et même montant, mais deux bornes : ce sont deux paiements."""
    first = "Date,Montant,Borne\n2026-12-20 07:04,5,Borne A\n"
    send(first, save=True)
    both = first + "2026-12-20 07:04,5,Borne B\n"
    assert [state for state, _ in lines(send(both))] == ["known", "new"]


@pytest.mark.parametrize("later", ["2026-12-20 07:20,6", "2026-12-20 07:20,5"])
def test_another_transaction_of_the_same_charge(send, road, later):  # noqa: F811
    """Un paiement importé n'est pas un montant inscrit à la main."""
    send("Date,Montant\n2026-12-20 07:04,5\n", save=True)
    [line] = send(f"Date,Montant\n{later}\n").json()["lines"]
    assert (line["state"], line["detected"]) == ("new", True)


def test_a_payment_alone_is_not_a_detected_charge(send, road):  # noqa: F811
    road.pay(NOON + timedelta(days=2), cost=9)
    [line] = send("Date,Montant\n2026-12-22 07:04,5\n").json()["lines"]
    assert (line["state"], line["detected"], line["by_hand"]) == ("conflict", False, 9)


def test_a_charge_that_ended_just_before_midnight(send, road):  # noqa: F811
    charge(road, datetime(2026, 12, 24, 4, 0), AWAY)  # de 23 h à 23 h 30, le 23
    road.commit()
    [line] = send("Date,Montant\n2026-12-24 00:10,5\n").json()["lines"]
    assert line["detected"] is True


def test_a_line_repeated_in_the_file_counts_once(send, road):  # noqa: F811
    text = "Date,Montant\n" + "2026-12-20 07:04,5\n" * 2
    report = send(text, save=True).json()
    assert [line["state"] for line in report["lines"]] == ["new", "known"]
    assert report["lines"][1]["reason"] == "En double dans le fichier."
    assert len(payments(road)) == 1


def test_each_car_has_its_own(send, road, client):  # noqa: F811
    client.post("/vehicles", json={"external_id": "b"})
    send(FRENCH, save=True)
    answer = client.post(
        "/vehicles/2/public-charges/import", content=FRENCH.encode(), params={"save": True}
    )
    assert [state for state, _ in lines(answer)][:2] == ["new", "new"]
    client.delete("/vehicles/2/public-charges/import/1")
    assert [p.vehicle_id for p in payments(road)] == [1, 1]


# --- Ce qui a été inscrit à la main ------------------------------------
@pytest.mark.parametrize("hours", [0, 0.5, 11, -11])
def test_a_payment_already_written_by_hand(send, road, hours):  # noqa: F811
    road.pay(NOON + timedelta(hours=hours), cost=16.22)
    assert lines(send(FRENCH, save=True))[:2] == [("known", 16.22), ("new", 3)]


def test_a_payment_by_hand_stands_for_one_line_only(send, road):  # noqa: F811
    road.pay(NOON, cost=5)
    text = "Date,Montant\n2026-12-20 07:04,5\n2026-12-20 15:00,5\n"
    assert [state for state, _ in lines(send(text))] == ["known", "new"]


def test_the_same_amount_another_day_is_another_payment(send, road):  # noqa: F811
    road.pay(NOON - timedelta(hours=13), cost=16.22)
    assert lines(send(FRENCH))[0] == ("new", 16.22)


def test_another_amount_by_hand_is_not_counted_twice(send, road):  # noqa: F811
    road.pay(NOON + timedelta(minutes=30), cost=16)
    report = send(FRENCH, save=True).json()
    assert (report["lines"][0]["state"], report["lines"][0]["by_hand"]) == ("conflict", 16)
    assert sorted(p.cost for p in payments(road)) == [3, 16]


def test_a_charge_at_home_is_already_counted(send, road):  # noqa: F811
    at = NOON + timedelta(days=1)
    charge(road, at, HOME)
    road.commit()
    text = "Date,Montant,kWh\n2026-12-21 07:10,0,9\n2026-12-21 09:10,0,9\n"
    assert [state for state, _ in lines(send(text))] == ["home", "new"]


# --- Heures et dates du fichier ----------------------------------------
def test_universal_time(send):
    assert send("Début (UTC),Montant\n2026-12-20 12:04,5\n").json()["utc"] is True
    text = "Date,Montant\n2026-12-20 12:04,5\n"
    [local] = send(text).json()["lines"]
    [universal] = send(text, start=0, cost=1, utc=True).json()["lines"]
    assert (local["at"], local["detected"]) == ("2026-12-20T17:04:00Z", False)
    assert (universal["at"], universal["detected"]) == ("2026-12-20T12:04:00Z", True)


def test_a_written_zone_wins(send):
    text = "Date,Montant\n2026-12-20T07:04:00-05:00,5\n2026-07-01 07:04,6\n"
    found = [line["at"] for line in send(text).json()["lines"]]
    # L'été, le Québec a une heure de moins de décalage.
    assert found == ["2026-12-20T12:04:00Z", "2026-07-01T11:04:00Z"]


def test_an_unclear_date_must_be_settled(send, road):  # noqa: F811
    text = "Date,Montant\n03/04/2026 08:00,5\n"
    report = send(text).json()
    assert (report["day_first"], report["unsure_date"]) == (None, "03/04/2026 08:00")
    refused = send(text, save=True)
    assert refused.status_code == 422
    assert "l'ordre du jour" in refused.json()["detail"]
    for day_first, day in ((True, "2026-04-03"), (False, "2026-03-04")):
        report = send(text, day_first=day_first).json()
        assert report["lines"][0]["at"].startswith(day)
        # La question reste, pour changer d'avis.
        assert (report["day_first"], bool(report["unsure_date"])) == (day_first, True)
    assert send(text, day_first=False, save=True).json()["batch"] == 1


def test_a_file_without_hours_uses_the_charge_of_that_day(send, road):  # noqa: F811
    charge(road, NOON + timedelta(hours=5), AWAY, 40, 45)
    road.commit()
    text = "Date,Montant,kWh\n2026-12-20,5,29\n2026-12-22,3,9\n"
    found = send(text).json()["lines"]
    # Deux recharges ce jour-là : celle dont l'énergie ressemble le plus
    assert (found[0]["at"], found[0]["detected"]) == ("2026-12-20T12:30:00Z", True)
    assert (found[1]["at"], found[1]["detected"]) == ("2026-12-22T17:00:00Z", False)
    assert not any(line["has_time"] for line in found)


# --- Lignes qui ne sont pas des recharges ------------------------------
@pytest.mark.parametrize(
    ("row", "why"),
    [
        ("2099-01-01 07:00,5,9", "futur"),
        ("2026-12-20 07:00,,9", "Montant illisible"),
        ("2026-12-20 07:00,-5,9", "Remboursement"),
        ("2026-12-20 07:00,0,0", "Ni énergie"),
        ("2026-12-20 07:00,50,", "sans énergie"),
        ("2026-12-20 07:00,5000,9", "impossible"),
        ("2026-12-20 07:00,5,900", "impossible"),
    ],
)
def test_lines_left_aside_say_why(send, road, row, why):  # noqa: F811
    text = f"Date,Montant,kWh\n2026-12-25 07:00,4,8\n{row}\n"
    _, line = send(text, save=True).json()["lines"]
    assert line["state"] == "skipped"
    assert why in line["reason"]
    assert len(payments(road)) == 1


def test_a_free_charge_counts(send):
    assert lines(send("Date,Montant,kWh\n2026-12-20 07:00,0,9\n")) == [("new", 0)]


def test_a_network_that_writes_its_debits_as_negative(send):
    text = "Date,Montant\n2026-12-20 07:00,-5\n2026-12-21 07:00,0\n"
    assert lines(send(text)) == [("new", 5), ("new", 0)]


@pytest.mark.parametrize(("title", "cell"), [("Énergie (Wh)", "9500"), ("Energie", "9500 Wh")])
def test_energy_in_watt_hours(send, title, cell):
    [line] = send(f"Date,Montant,{title}\n2026-12-20 07:00,5,{cell}\n").json()["lines"]
    assert line["energy_kwh"] == 9.5


# --- Choisir les colonnes ----------------------------------------------
def test_columns_chosen_by_hand(send, road):  # noqa: F811
    text = "Quand,Combien,Où\n2026-12-20 07:04,16.22,Drummondville\n"
    report = send(text).json()
    assert (report["start"], report["cost"], report["lines"]) == (None, None, [])
    assert send(text, save=True).status_code == 422
    assert send(text, start=0).json()["lines"] == []
    answer = send(text, start=0, cost=1, place=2, network=" FLO ", save=True)
    assert lines(answer) == [("new", 16.22)]
    [payment] = payments(road)
    assert (payment.network, payment.note, payment.energy_kwh) == (
        "FLO",
        "Drummondville",
        None,
    )


@pytest.mark.parametrize("choice", [{"start": 0, "cost": 9}, {"start": -1}, {"network": ""}])
def test_impossible_choices(send, choice):
    assert send("Date,Montant\n2026-12-20 07:04,5\n", **choice).status_code == 422


# --- Annuler, et limites ------------------------------------------------
def test_an_import_can_be_undone(send, road, client):  # noqa: F811
    by_hand = road.pay(NOON - timedelta(days=5), cost=7)
    send(FRENCH, save=True)
    later = send("Date,Montant\n2026-12-26 07:04,5\n", save=True).json()["batch"]
    assert later == 2
    first = next(p for p in payments(road) if p.import_batch == 1)
    client.put(
        f"{URL}/{first.id}/receipt",
        content=b"%PDF-1.7 recu",
        headers={"Content-Type": "application/pdf"},
    )
    assert client.delete(f"{URL}/import/1").status_code == 204
    assert [p.cost for p in payments(road)] == [7, 5]
    assert road.get(PublicCharge, by_hand.id)
    assert road.query(ChargeReceipt).count() == 0
    assert client.delete(f"{URL}/import/1").status_code == 404
    assert client.delete("/vehicles/9/public-charges/import/2").status_code == 404
    # Annulé, le même fichier peut revenir.
    assert [state for state, _ in lines(send(FRENCH))][:2] == ["new", "new"]


def test_two_imports_at_once(send, road, monkeypatch):  # noqa: F811
    """Le deuxième ne voit pas encore les paiements du premier."""
    send(FRENCH, save=True)
    monkeypatch.setattr(charge_import, "_compare", lambda *_: None)
    assert send(FRENCH, save=True).status_code == 409
    assert len(payments(road)) == 2


def test_a_heavy_file_is_refused(send, monkeypatch):
    monkeypatch.setattr(routes_public_charges, "MAX_FILE_BYTES", 100)
    answer = send("x" * 101)
    assert (answer.status_code, "2 Mo" in answer.json()["detail"]) == (413, True)


def test_a_large_file_stays_quick(monkeypatch):
    rows = "\n".join(f"2026-12-20 07:{i % 60:02},{i},9,Borne {i}" for i in range(4999))
    began = datetime.now()
    table = read_table(f"Date,Montant,kWh,Borne\n{rows}".encode())
    guess_columns(table)
    assert len(table.rows) == 4999
    assert datetime.now() - began < timedelta(seconds=5)


def test_an_unknown_car(client):
    assert client.post("/vehicles/9/public-charges/import", content=b"a,b").status_code == 404


def test_the_module_has_no_network_name():
    """Un réseau de plus ne demande aucun code."""
    source = open(transaction_file.__file__).read().lower()
    assert "circuit" not in source
