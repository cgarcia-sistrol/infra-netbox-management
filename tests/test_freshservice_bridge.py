"""Tests unitarios para el receptor FastAPI netbox-freshservice-bridge."""

import json
from typing import Any, Dict, List
from fastapi.testclient import TestClient

from freshservice_bridge.app import create_app
from freshservice_bridge.security import compute_signature
from freshservice_sync.locations_sync import CF_NAME, CF_SYNC_NAME

SECRET = "test-webhook-secret"


class FakeNB:
    def __init__(self) -> None:
        self.patches: List[Dict[str, Any]] = []

    def patch(self, endpoint: str, object_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
        self.patches.append({"endpoint": endpoint, "id": object_id, "data": data})
        return {"id": object_id, **data}


class FakeFS:
    def __init__(self) -> None:
        self.created: List[Dict[str, Any]] = []
        self.updated: List[Dict[str, Any]] = []

    def create_location(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        loc = {"id": 9001, **payload}
        self.created.append(loc)
        return loc

    def update_location(self, location_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        entry = {"id": location_id, **payload}
        self.updated.append(entry)
        return entry


def _post_signed(client: TestClient, payload: Dict[str, Any], secret: str = SECRET) -> Any:
    raw = json.dumps(payload).encode("utf-8")
    sig = compute_signature(raw, secret)
    return client.post(
        "/webhooks/netbox",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hook-Signature": sig},
    )


def test_health_endpoint_returns_ok() -> None:
    app = create_app(lambda: FakeNB(), lambda: FakeFS(), webhook_secret=SECRET)
    client = TestClient(app)

    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_webhook_rejects_invalid_signature() -> None:
    app = create_app(lambda: FakeNB(), lambda: FakeFS(), webhook_secret=SECRET)
    client = TestClient(app)

    resp = _post_signed(client, {"object_type": "dcim.site", "data": {}}, secret="wrong-secret")

    assert resp.status_code == 401


def test_webhook_ignores_service_user_to_prevent_loop() -> None:
    nb, fs = FakeNB(), FakeFS()
    app = create_app(lambda: nb, lambda: fs, webhook_secret=SECRET)
    client = TestClient(app)

    payload = {
        "username": "svc-freshservice-sync",
        "object_type": "dcim.site",
        "data": {"id": 10, "name": "Test Site", "custom_fields": {CF_SYNC_NAME: True, CF_NAME: None}},
    }
    resp = _post_signed(client, payload)

    assert resp.status_code == 200
    assert resp.json()["reason"] == "service_user_loop_guard"
    assert len(fs.created) == 0
    assert len(nb.patches) == 0


def test_webhook_ignores_site_with_sync_false() -> None:
    nb, fs = FakeNB(), FakeFS()
    app = create_app(lambda: nb, lambda: fs, webhook_secret=SECRET)
    client = TestClient(app)

    payload = {
        "username": "carlos.garciapastor@edison.es",
        "object_type": "dcim.site",
        "data": {"id": 82, "name": "Madrid CPD", "custom_fields": {CF_SYNC_NAME: False, CF_NAME: None}},
    }
    resp = _post_signed(client, payload)

    assert resp.status_code == 200
    assert resp.json()["reason"] == "sync_disabled"
    assert len(fs.created) == 0


def test_webhook_creates_location_with_flattened_addresses_and_patches_netbox() -> None:
    nb, fs = FakeNB(), FakeFS()
    app = create_app(lambda: nb, lambda: fs, webhook_secret=SECRET)
    client = TestClient(app)

    payload = {
        "event": "updated",
        "username": "carlos.garciapastor@edison.es",
        "object_type": "dcim.site",
        "data": {
            "id": 85,
            "name": "NemertMinds Algete",
            "physical_address": "Calle Mayor 10\n28110 Algete\nMadrid",
            "shipping_address": "Muelle B\nPolígono Río de Janeiro",
            "custom_fields": {CF_SYNC_NAME: True, CF_NAME: None},
        },
    }
    resp = _post_signed(client, payload)

    assert resp.status_code == 200
    assert resp.json()["status"] == "created"
    assert fs.created == [
        {
            "id": 9001,
            "name": "NemertMinds Algete",
            "address": {
                "line1": "Calle Mayor 10, 28110 Algete, Madrid",
                "line2": "Muelle B, Polígono Río de Janeiro",
            },
        }
    ]
    assert nb.patches == [{"endpoint": "dcim/sites", "id": 85, "data": {"custom_fields": {CF_NAME: 9001}}}]


def test_webhook_ignores_linked_site_when_only_irrelevant_fields_change() -> None:
    nb, fs = FakeNB(), FakeFS()
    app = create_app(lambda: nb, lambda: fs, webhook_secret=SECRET)
    client = TestClient(app)

    payload = {
        "event": "updated",
        "username": "carlos.garciapastor@edison.es",
        "object_type": "dcim.site",
        "data": {
            "id": 85,
            "name": "NemertMinds Algete",
            "physical_address": "Calle Mayor 10",
            "shipping_address": "",
            "comments": "Comentario nuevo",
            "custom_fields": {CF_SYNC_NAME: True, CF_NAME: 53000266019},
        },
        "snapshots": {
            "prechange": {
                "name": "NemertMinds Algete",
                "physical_address": "Calle Mayor 10",
                "shipping_address": "",
                "comments": "Comentario viejo",
            },
            "postchange": {
                "name": "NemertMinds Algete",
                "physical_address": "Calle Mayor 10",
                "shipping_address": "",
                "comments": "Comentario nuevo",
            },
        },
    }
    resp = _post_signed(client, payload)

    assert resp.status_code == 200
    assert resp.json()["reason"] == "no_relevant_fields_changed"
    assert len(fs.updated) == 0
    assert len(fs.created) == 0


def test_webhook_updates_freshservice_when_address_or_name_changes() -> None:
    nb, fs = FakeNB(), FakeFS()
    app = create_app(lambda: nb, lambda: fs, webhook_secret=SECRET)
    client = TestClient(app)

    payload = {
        "event": "updated",
        "username": "carlos.garciapastor@edison.es",
        "object_type": "dcim.site",
        "data": {
            "id": 85,
            "name": "NemertMinds Algete",
            "physical_address": "Avda. Industria 5\nAlgete",
            "shipping_address": "Puerta 2",
            "custom_fields": {CF_SYNC_NAME: True, CF_NAME: 53000266019},
        },
        "snapshots": {
            "prechange": {
                "name": "NemertMinds Algete",
                "physical_address": "",
                "shipping_address": "",
            },
            "postchange": {
                "name": "NemertMinds Algete",
                "physical_address": "Avda. Industria 5\nAlgete",
                "shipping_address": "Puerta 2",
            },
        },
    }
    resp = _post_signed(client, payload)

    assert resp.status_code == 200
    assert resp.json()["status"] == "updated"
    assert fs.updated == [
        {
            "id": 53000266019,
            "name": "NemertMinds Algete",
            "address": {
                "line1": "Avda. Industria 5, Algete",
                "line2": "Puerta 2",
            },
        }
    ]
