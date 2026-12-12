"""Tests unitarios para el Custom Script diario SyncFreshserviceSimsDaily."""

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from netbox_automation.custom_scripts.sync_freshservice_sims_daily import (
    SyncFreshserviceSimsDaily,
)


class _QS:
    def __init__(self, items: List[Any]):
        self._items = items

    def all(self) -> List[Any]:
        return list(self._items)


class _Manager:
    def __init__(self, items: List[Any], factory):
        self._items = items
        self._factory = factory

    def all(self) -> List[Any]:
        return list(self._items)

    def create(self, **kwargs: Any) -> Any:
        obj = self._factory(**kwargs)
        self._items.append(obj)
        return obj


class _FakeModel:
    def __init__(self, items: List[Any], factory):
        self.objects = _Manager(items, factory)


class _Obj(SimpleNamespace):
    def save(self) -> None:
        pass


class _TestableSyncSimsScript(SyncFreshserviceSimsDaily):
    def __init__(self, providers, sites, ips, sims, fs_responses):
        self.providers = providers
        self.sites = sites
        self.ips = ips
        self.sims = sims
        self.fs_responses = fs_responses
        self.fs_calls: List[Dict[str, Any]] = []
        self.emails: List[Dict[str, Any]] = []
        self._next_id = 500

    def _get_provider_model(self):
        return SimpleNamespace(objects=_QS(self.providers))

    def _get_site_model(self):
        return SimpleNamespace(objects=_QS(self.sites))

    def _get_ip_model(self):
        def factory(**kw):
            self._next_id += 1
            return _Obj(id=self._next_id, **kw)
        return _FakeModel(self.ips, factory)

    def _get_sim_model(self):
        def factory(**kw):
            self._next_id += 1
            ip_obj = kw.get("ip_address")
            site_obj = kw.get("site")
            op_obj = kw.get("operator")
            return _Obj(
                id=self._next_id,
                ip_address_id=ip_obj.id if ip_obj else None,
                site_id=site_obj.id if site_obj else None,
                operator_id=op_obj.id if op_obj else None,
                device=None,
                **kw,
            )
        return _FakeModel(self.sims, factory)

    def _fs_call(self, session, base_url, method, endpoint, params=None, json_data=None):
        self.fs_calls.append({"method": method, "endpoint": endpoint, "params": params, "json_data": json_data})
        if method == "GET" and endpoint == "assets":
            q = (params or {}).get("query", "")
            if "53000444105" in q:
                return {"assets": self.fs_responses.get("routers", [])}
            return {"assets": self.fs_responses.get("sims", [])}
        if method == "GET" and endpoint == "locations":
            return {"locations": self.fs_responses.get("locations", [])}
        if method == "GET" and endpoint.endswith("/relationships"):
            did = int(endpoint.split("/")[1])
            return {"relationships": self.fs_responses.get("rels", {}).get(did, [])}
        if method == "POST" and endpoint == "tickets":
            return {"ticket": {"id": 88001}}
        return {}

    def _send_email(self, subject, body, from_email, to_emails, region):
        self.emails.append({"subject": subject, "body": body, "to": to_emails})


def test_daily_script_creates_sim_cmdb_ticket_and_sends_ses(monkeypatch):
    monkeypatch.setenv("FRESHSERVICE_DOMAIN", "example.freshservice.com")
    monkeypatch.setenv("FRESHSERVICE_API_KEY", "dummy")
    monkeypatch.setenv("SES_TO_EMAILS", "netops@example.com")

    prov = _Obj(id=1, slug="telefonica-movistar")
    site = _Obj(id=33, custom_field_data={"freshservice_location_id": 53000230529})
    new_router = _Obj(id=140, name="Router Nuevo", custom_field_data={"freshservice_asset_id": 4052})
    existing_ip = _Obj(id=10, address="88.28.189.213/32", status="active")
    existing_sim = _Obj(
        id=3,
        iccid="8934076700158894531",
        msisdn="+34626888393",
        status="active",
        tariff="Tarifa A",
        operator_id=1,
        site_id=33,
        ip_address_id=10,
        ip_address=existing_ip,
        freshservice_asset_id=4033,
        device=new_router,
    )

    fs_responses = {
        "locations": [{"id": 53000230529, "name": "Guijuelo Fonz"}],
        "routers": [{"display_id": 4051}, {"display_id": 4052}],
        "sims": [
            {
                "display_id": 4033,
                "name": "626888393",
                "location_id": 53000230529,
                "type_fields": {
                    "sim_53000955664": 8934076700158894531,
                    "direccin_ip_53000955667": "88.28.189.213",
                    "estado_53000955664": "En uso",
                    "proveedor_53000955664": "Telefónica",
                    "tarifa_53000955664": "Tarifa A",
                },
            }
        ],
        "rels": {4033: [{"primary_id": 4051, "secondary_id": 4033}]},
    }

    script = _TestableSyncSimsScript([prov], [site], [existing_ip], [existing_sim], fs_responses)
    summary = script.run(
        {"only_with_ip": True, "sync_cmdb_relationships": True, "send_email_notification": True},
        commit=True,
    )

    assert "Relaciones CMDB creadas:  1" in summary
    assert "Avisos cambio de router:  1" in summary
    assert "Ticket Freshservice: #88001" in summary
    assert len(script.emails) == 1
    assert "#88001" in script.emails[0]["body"]
