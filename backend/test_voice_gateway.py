import base64
import hashlib
import hmac
import json
import time

from fastapi.testclient import TestClient

import main
from voice_gateway import _caller_from_sip_headers, _valid_owner_pin, _verify_webhook
from auth import pwd_context


def test_owner_voice_route_is_registered():
    with TestClient(main.app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        assert "/webhooks/openai/voice" in response.json()["paths"]


def test_extracts_only_e164_sip_from_header():
    assert _caller_from_sip_headers([
        {"name": "To", "value": "sip:+989991112233@sip.example"},
        {"name": "From", "value": "sip:+989121234567@carrier.example"},
    ]) == "+989121234567"
    assert _caller_from_sip_headers([{"name": "From", "value": "anonymous"}]) is None
    assert _caller_from_sip_headers("not-a-list") is None


def test_openai_webhook_signature_and_timestamp_validation():
    secret_key = b"v" * 32
    secret = "whsec_" + base64.b64encode(secret_key).decode()
    body = json.dumps({"type": "live.transport.incoming"}).encode()
    delivery_id = "wh_test_delivery"
    timestamp = str(int(time.time()))
    digest = hmac.new(
        secret_key,
        f"{delivery_id}.{timestamp}.".encode() + body,
        hashlib.sha256,
    ).digest()
    signature = "v1," + base64.b64encode(digest).decode()
    headers = {
        "webhook-id": delivery_id,
        "webhook-timestamp": timestamp,
        "webhook-signature": signature,
    }
    assert _verify_webhook(body, headers, secret)
    assert not _verify_webhook(body + b"tampered", headers, secret)
    headers["webhook-timestamp"] = str(int(time.time()) - 600)
    assert not _verify_webhook(body, headers, secret)



def test_owner_pin_requires_numeric_length_and_valid_hash():
    pin_hash = pwd_context.hash("482731")
    assert _valid_owner_pin("482731", pin_hash)
    assert not _valid_owner_pin("482730", pin_hash)
    assert not _valid_owner_pin("123", pin_hash)
    assert not _valid_owner_pin("123456", "")
    assert not _valid_owner_pin("12A456", pin_hash)
