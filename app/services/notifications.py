# app/services/notifications.py
"""Alertes envoyées aux appareils abonnés, par les notifications Web standard."""

from __future__ import annotations

import base64
import json
import logging
import os
from functools import lru_cache
from typing import Any

import requests
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models.history import PushSubscription
from app.schemas.history import PushSubscriptionCreate
from app.services.operations import utcnow

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _vapid() -> Vapid02:
    """Clé qui identifie ce serveur, créée au premier usage."""
    path = settings.PUSH_KEY_FILE
    if path.exists():
        return Vapid02.from_file(str(path))
    vapid = Vapid02()
    vapid.generate_keys()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(vapid.private_pem())
    return vapid


def public_key() -> str:
    raw = _vapid().public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def device_label(user_agent: str) -> str:
    """« Chrome sur Android », à partir de ce que le navigateur annonce."""
    browsers = (
        ("Edg", "Edge"),
        ("SamsungBrowser", "Samsung Internet"),
        ("Firefox", "Firefox"),
        ("Chrome", "Chrome"),
        ("Safari", "Safari"),
    )
    systems = (
        ("Android", "Android"),
        ("iPhone", "iPhone"),
        ("iPad", "iPad"),
        ("Windows", "Windows"),
        ("Macintosh", "Mac"),
        ("Linux", "Linux"),
    )
    browser = next((name for mark, name in browsers if mark in user_agent), "Navigateur")
    system = next((name for mark, name in systems if mark in user_agent), None)
    return f"{browser} sur {system}" if system else browser


def subscribe(db: Session, data: PushSubscriptionCreate, user_agent: str = "") -> None:
    row = db.scalars(
        select(PushSubscription).where(PushSubscription.endpoint == data.endpoint)
    ).first()
    if row is None:
        row = PushSubscription(endpoint=data.endpoint, created_at=utcnow())
        db.add(row)
    row.p256dh, row.auth = data.keys.p256dh, data.keys.auth
    row.label = device_label(user_agent)
    db.commit()


def unsubscribe(db: Session, endpoint: str) -> None:
    row = db.scalars(
        select(PushSubscription).where(PushSubscription.endpoint == endpoint)
    ).first()
    if row is not None:
        db.delete(row)
        db.commit()


def notify(db: Session, title: str, body: str, url: str = "/", **options: Any) -> int:
    """
    Envoie à tous les appareils. Retourne le nombre d'envois réussis. Toucher
    l'alerte ouvre `url`. `options` : boutons et autres réglages lus par sw.js.
    """
    sent = 0
    for row in list(db.scalars(select(PushSubscription))):
        try:
            webpush(
                {"endpoint": row.endpoint, "keys": {"p256dh": row.p256dh, "auth": row.auth}},
                data=json.dumps({"title": title, "body": body, "url": url, **options}),
                vapid_private_key=_vapid(),
                vapid_claims={"sub": settings.PUSH_CONTACT},
                ttl=3600,
                headers={"Urgency": "high"},
                timeout=10,
            )
            sent += 1
            row.last_sent_at = utcnow()
            db.commit()
        except WebPushException as exc:
            gone = exc.response is not None and exc.response.status_code in (404, 410)
            if gone:
                # L'appareil s'est désabonné.
                db.delete(row)
                db.commit()
            else:
                logger.warning("Alerte non envoyée à l'appareil %s", row.id)
        except requests.RequestException:
            logger.warning("Service d'alertes injoignable")
    return sent
