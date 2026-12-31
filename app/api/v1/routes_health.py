# app/api/v1/routes_health.py
from fastapi import APIRouter

router = APIRouter()


@router.get("/health", summary="Vérifier que l'API répond")
def health_check():
    return {"status": "ok"}
