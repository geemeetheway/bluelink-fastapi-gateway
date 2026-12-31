# app/services/telematics/__init__.py
from functools import lru_cache

from app.core.config import settings
from app.services.telematics.base import TelematicsProvider


@lru_cache(maxsize=1)
def get_provider() -> TelematicsProvider:
    """Fournisseur unique : la session Hyundai vit en mémoire dans ce processus."""
    from app.services.operations import RecordingProvider

    return RecordingProvider(_real_provider())


def _real_provider() -> TelematicsProvider:
    if settings.BLUELINK_IMPL == "python":
        from app.services.telematics.hyundai import HyundaiProvider

        return HyundaiProvider(settings)
    from app.services.telematics.demo import DemoProvider

    return DemoProvider()
