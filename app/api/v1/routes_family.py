# app/api/v1/routes_family.py
"""
La seule route ouverte par une clé de la famille. Elle ne reçoit pas le fournisseur
Hyundai : elle ne pourrait pas lui parler.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, Security, status

from app.api.v1.routes_vehicles import Db
from app.core.security import api_key_header
from app.db.models.family import FamilyAccess
from app.schemas.family import FamilyView
from app.services import family

router = APIRouter()


def _person(db: Db, key: Annotated[str | None, Security(api_key_header)]) -> FamilyAccess:
    access = family.identify(db, key)
    if access is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Accès absent, invalide ou retiré.")
    return access


@router.get("/family", response_model=FamilyView, summary="État de la voiture, pour un proche")
def read_family(person: Annotated[FamilyAccess, Depends(_person)], db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return FamilyView(person=person.name, cars=family.cars(db, person))
