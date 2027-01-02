# app/api/v1/router.py
from fastapi import APIRouter, Depends

from app.api.v1 import (
    routes_admin,
    routes_assistant,
    routes_bluelink,
    routes_family,
    routes_health,
    routes_history,
    routes_home_assistant,
    routes_maintenance,
    routes_parking,
    routes_planner,
    routes_public_charges,
    routes_recalls,
    routes_resale,
    routes_vehicles,
    routes_wash,
    routes_widget,
)
from app.core.security import require_admin_key, require_api_key, require_key

api_router = APIRouter()

# Seule route publique
api_router.include_router(routes_health.router, tags=["health"])

# Tout le reste exige la clé d'API
protected = APIRouter(dependencies=[Depends(require_api_key)])
protected.include_router(routes_vehicles.router, tags=["vehicles"])
protected.include_router(routes_bluelink.router, tags=["bluelink"])
protected.include_router(routes_history.router, tags=["history"])
protected.include_router(routes_home_assistant.router, tags=["home-assistant"])
protected.include_router(routes_recalls.router, tags=["recalls"])
protected.include_router(routes_maintenance.router, tags=["maintenance"])
protected.include_router(routes_parking.router, tags=["parking"])
protected.include_router(routes_planner.router, tags=["planner"])
protected.include_router(routes_planner.trip_router, tags=["planner"])
protected.include_router(routes_public_charges.router, tags=["history"])
protected.include_router(routes_resale.router, tags=["history"])
protected.include_router(routes_wash.router, tags=["wash"])
api_router.include_router(protected)

# Accès limités : une clé perdue avec un raccourci ou un widget n'ouvre pas l'auto
api_router.include_router(
    routes_assistant.router,
    tags=["assistant"],
    dependencies=[Depends(require_key("API_KEY", "ASSIST_API_KEY"))],
)
api_router.include_router(
    routes_widget.router,
    tags=["widget"],
    dependencies=[Depends(require_key("API_KEY", "ASSIST_API_KEY", "READ_API_KEY"))],
)

# La famille : une clé par personne, vérifiée par la route elle-même
api_router.include_router(routes_family.router, tags=["family"])

# Les boutons de l'alerte de stationnement : un jeton par alerte
api_router.include_router(routes_parking.alert_router, tags=["parking"])

# Et l'administration, sa propre clé
api_router.include_router(
    routes_admin.router, tags=["admin"], dependencies=[Depends(require_admin_key)]
)
