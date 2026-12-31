# app/api/v1/router.py
from fastapi import APIRouter, Depends

from app.api.v1 import (
    routes_admin,
    routes_bluelink,
    routes_health,
    routes_history,
    routes_vehicles,
)
from app.core.security import require_admin_key, require_api_key

api_router = APIRouter()

# Seule route publique
api_router.include_router(routes_health.router, tags=["health"])

# Tout le reste exige la clé d'API
protected = APIRouter(dependencies=[Depends(require_api_key)])
protected.include_router(routes_vehicles.router, tags=["vehicles"])
protected.include_router(routes_bluelink.router, tags=["bluelink"])
protected.include_router(routes_history.router, tags=["history"])
api_router.include_router(protected)

# Et l'administration, sa propre clé
api_router.include_router(
    routes_admin.router, tags=["admin"], dependencies=[Depends(require_admin_key)]
)
