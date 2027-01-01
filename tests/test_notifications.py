"""Le vrai chiffrement des alertes, devant un faux service."""

import base64
import json
import stat
from types import SimpleNamespace

import http_ece
import pytest
import pywebpush
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.core.config import settings
from app.services import notifications

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc"


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@pytest.fixture
def phone(client, tmp_path, monkeypatch):
    """Un téléphone abonné, avec ses propres clés."""
    monkeypatch.setattr(settings, "PUSH_KEY_FILE", tmp_path / "data" / "push.pem")
    notifications._vapid.cache_clear()
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    auth = b"0123456789abcdef"
    requests, answer = [], {"status": 201}

    def post(url, data, headers, **_):
        requests.append(SimpleNamespace(url=url, data=data, headers=headers))
        code = answer["status"]
        return SimpleNamespace(status_code=code, text="", reason="", headers={})

    monkeypatch.setattr(pywebpush.requests, "post", post)
    body = {"endpoint": ENDPOINT, "keys": {"p256dh": b64(public), "auth": b64(auth)}}
    assert client.post("/push/subscriptions", json=body).status_code == 204
    yield SimpleNamespace(key=key, auth=auth, requests=requests, answer=answer)
    notifications._vapid.cache_clear()


def test_alert_is_encrypted_for_the_phone(client, phone):
    assert client.post("/push/test").json() == {"sent": 1}
    [request] = phone.requests
    assert request.url == ENDPOINT
    assert b"alertes" not in request.data
    clear = http_ece.decrypt(
        request.data, private_key=phone.key, auth_secret=phone.auth, version="aes128gcm"
    )
    content = json.loads(clear)
    assert (content["body"], content["url"]) == ("Les alertes fonctionnent.", "/")


def test_server_key_is_private_and_stable(client, phone):
    first = client.get("/push/key").json()["key"]
    assert stat.S_IMODE(settings.PUSH_KEY_FILE.stat().st_mode) == 0o600
    notifications._vapid.cache_clear()
    assert client.get("/push/key").json()["key"] == first


def test_unsubscribed_phone_is_forgotten(client, phone):
    phone.answer["status"] = 410
    assert client.post("/push/test").json() == {"sent": 0}
    phone.answer["status"] = 201
    assert client.post("/push/test").json() == {"sent": 0}


def test_service_outage_keeps_the_phone(client, phone):
    phone.answer["status"] = 500
    assert client.post("/push/test").json() == {"sent": 0}
    phone.answer["status"] = 201
    assert client.post("/push/test").json() == {"sent": 1}


def test_unsubscribe(client, phone):
    assert (
        client.post("/push/subscriptions/remove", json={"endpoint": ENDPOINT}).status_code
        == 204
    )
    assert client.post("/push/test").json() == {"sent": 0}
