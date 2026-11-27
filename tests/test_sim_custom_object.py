"""Tests de validación para el Custom Object 'Tarjeta SIM' en NetBox."""

import pytest
from netbox_core.client import NetBoxClient


def test_sim_custom_object_type_exists():
    client = NetBoxClient()
    response = client.get("plugins/custom-objects/custom-object-types", params={"name": "sim_card"})
    results = response.get("results", [])
    assert len(results) == 1
    assert results[0]["name"] == "sim_card"
    assert results[0]["slug"] == "sim-cards"


def test_sim_custom_object_fields_complete():
    client = NetBoxClient()
    type_res = client.get("plugins/custom-objects/custom-object-types", params={"name": "sim_card"})
    cot_id = type_res["results"][0]["id"]

    response = client.get("plugins/custom-objects/custom-object-type-fields", params={"custom_object_type_id": cot_id})
    results = response.get("results", [])
    field_names = {f["name"] for f in results}
    expected = {"iccid", "msisdn", "operator", "apn", "imsi", "pin", "puk", "status", "device", "comments"}
    assert expected.issubset(field_names)


def test_sim_endpoint_available():
    client = NetBoxClient()
    response = client.get("plugins/custom-objects/sim-cards")
    assert "count" in response
    assert isinstance(response["results"], list)
