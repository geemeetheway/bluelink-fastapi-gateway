import pytest

from app.services import fast_charge

CIRCUIT = "Circuit électrique"


def session(power, network=CIRCUIT, plug="ccs", outside=None, pricing=None):
    return fast_charge.session(plug, power, network, pricing, 77.4, outside)


@pytest.mark.parametrize(("power", "minutes"), [(350, 18), (150, 25), (50, 73)])
def test_times_published_by_hyundai(power, minutes):
    assert session(power).between(10, 80).minutes == pytest.approx(minutes, abs=1)


def test_tesla_and_cold_slow_the_charge():
    assert session(250, plug="tesla").between(10, 80).minutes == pytest.approx(30, abs=1)
    # Trois essais entre -5 et 0 °C : 30 minutes, à 150 comme à 350 kW
    for power in (150, 350):
        for outside in (-5, 0, 5):
            minutes = session(power, outside=outside).between(10, 80).minutes
            assert minutes == pytest.approx(30, abs=1)
    assert session(350, outside=6).between(10, 80).minutes < 19
    assert session(350, outside=-10).between(10, 80).minutes > 40
    # Une borne lente ne ralentit pas davantage.
    assert session(50, outside=-20).between(10, 80) == session(50).between(10, 80)


def test_the_end_is_slower():
    whole = session(350)
    assert whole.between(90, 100).minutes > whole.between(10, 50).minutes
    assert whole.between(50, 50).minutes == 0


@pytest.mark.parametrize(
    ("station", "power", "slow", "dollars"),
    [
        (24, 10, False, 8.14),
        (24, 20, False, 20 * 0.38),
        (50, 20, False, 13.80),
        (50, 20, True, 27.59),
        (50, 21, True, 21 * 0.38),
        (50, 45, False, 45 * 0.38),
        (100, 20, False, 17.00),
        (100, 20, True, 34.00),
        (100, 50, False, 50 * 0.49),
        (100, 51, False, 51 * 0.44),
        (120, 20, False, 19.22),
        (180, 20, True, 38.46),
        (180, 50, False, 50 * 0.55),
        (180, 90, False, 90 * 0.44),
        (180, 91, False, 91 * 0.55),
        (350, 180, False, 180 * 0.55),
        (350, 181, False, 181 * 0.62),
    ],
)
def test_one_hour_at_each_step_of_the_price_list(station, power, slow, dollars):
    assert fast_charge.circuit_price(station, power, power, 1, slow) == pytest.approx(dollars)


def test_the_price_counts_what_is_lost():
    """54,2 kWh dans la batterie, 5 % de plus à la borne."""
    found = session(50).between(10, 80)
    assert found.kwh == pytest.approx(77.4 * 0.7 * 1.05)
    assert found.cost == pytest.approx(77.4 * 0.7 * 1.05 * 0.38, abs=0.01)


def test_the_last_percents_cost_double():
    """Sous 20 kW après 90 % : au tarif horaire le plus haut."""
    end = session(50).between(98, 100)
    assert end.cost == pytest.approx(end.minutes / 60 * 27.59, abs=0.01)


def test_an_unknown_price_is_never_given():
    for found in (session(100, "FLO"), session(100, None), session(None)):
        charge = found.between(20, 60)
        assert charge.cost is None
        assert charge.weight > 0
    assert session(100, "FLO", pricing="Gratuit").between(20, 60).cost == 0
    assert session(100, pricing="Free").between(20, 60).weight == 0
    assert session(100, "FLO", pricing="Free parking").between(20, 60).cost is None


@pytest.mark.parametrize(
    "name", ["Circuit électrique", "CIRCUIT ELECTRIQUE", "Circuit électrique "]
)
def test_the_network_is_recognized(name):
    assert session(50, name).priced


def test_an_unknown_power_is_counted_as_slow():
    assert session(None).between(10, 80).minutes == session(50).between(10, 80).minutes


def test_another_battery_keeps_the_same_rhythm():
    small = fast_charge.session("ccs", 350, None, None, 58, None).between(10, 80)
    assert small.minutes == pytest.approx(18, abs=1)
