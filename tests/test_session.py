from app.db.models.history import VehicleSettings
from app.db.models.vehicle import Vehicle
from app.db.session import get_or_create


def test_the_second_request_takes_the_row_of_the_first(session_factory, monkeypatch):
    with session_factory() as db, session_factory() as other:
        other.add(Vehicle(nickname="Ioniq"))
        other.commit()
        real_get, hidden = db.get, [True]

        def get(*args, **kwargs):
            """L'autre demande crée la ligne juste après notre lecture."""
            if hidden:
                hidden.clear()
                other.add(
                    VehicleSettings(vehicle_id=1, config={"reserve_percent": 15}, state={})
                )
                other.commit()
                return None
            return real_get(*args, **kwargs)

        monkeypatch.setattr(db, "get", get)
        row = get_or_create(db, VehicleSettings, 1, config={}, state={})
        assert row.config == {"reserve_percent": 15}
