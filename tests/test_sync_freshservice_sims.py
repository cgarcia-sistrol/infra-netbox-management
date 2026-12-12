"""Tests unitarios para la sincronización Fase 2 de Tarjetas SIM (Freshservice -> NetBox)."""

import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from freshservice_sync.sims_sync import (
    clean_html_description,
    map_sim_status_to_ip_status,
    reconcile_sims,
    resolve_iccid_for_asset,
)


def test_map_sim_status_to_ip_status():
    assert map_sim_status_to_ip_status("active") == "active"
    assert map_sim_status_to_ip_status("stock") == "reserved"
    assert map_sim_status_to_ip_status("under_review") == "deprecated"
    assert map_sim_status_to_ip_status("suspended") == "deprecated"
    assert map_sim_status_to_ip_status("retired") == "deprecated"


def test_resolve_iccid_for_asset():
    colliding = {"34568422400091300"}
    iccid1, note1 = resolve_iccid_for_asset(34568422400091300, 2781, colliding)
    assert iccid1 == "34568422400091300-FS2781"
    assert note1 is not None

    iccid2, note2 = resolve_iccid_for_asset(None, 4078, colliding)
    assert iccid2 == "PENDING-ICCID-FS4078"
    assert note2 is not None

    iccid3, note3 = resolve_iccid_for_asset(8934076700158894531, 4033, colliding)
    assert iccid3 == "8934076700158894531"
    assert note3 is None


def test_clean_html_description():
    assert clean_html_description("<div>Planta&nbsp;<b>Test</b></div>") == "Planta Test"
    assert clean_html_description(None) == ""


class _FakeFS:
    def __init__(
        self,
        assets: List[Dict[str, Any]],
        locations: List[Dict[str, Any]],
        routers: List[Dict[str, Any]] | None = None,
        rels_by_asset: Dict[int, List[Dict[str, Any]]] | None = None,
    ):
        self._assets = assets
        self._locations = locations
        self._routers = routers or []
        self._rels = rels_by_asset or {}
        self.created_rels: List[Dict[str, Any]] = []
        self.created_tickets: List[Dict[str, Any]] = []

    def get_assets_by_type(self, asset_type_id: int, include_type_fields: bool = True):
        if asset_type_id == 53000444105:
            return self._routers
        return self._assets

    def get_locations(self):
        return self._locations

    def _request(self, method: str, endpoint: str, params=None, json_data=None):
        if method == "GET" and endpoint.endswith("/relationships"):
            did = int(endpoint.split("/")[1])
            return {"relationships": self._rels.get(did, [])}
        if method == "POST" and endpoint == "relationships/bulk-create":
            for rel in (json_data or {}).get("relationships", []):
                self.created_rels.append(rel)
            return {"job_id": "test-job"}
        if method == "POST" and endpoint == "tickets":
            self.created_tickets.append(json_data)
            return {"ticket": {"id": 99001}}
        return {}


class _FakeNB:
    def __init__(self):
        self.created_ips: List[Dict[str, Any]] = []
        self.created_sims: List[Dict[str, Any]] = []
        self.patched_sims: List[Dict[str, Any]] = []
        self.patched_ips: List[Dict[str, Any]] = []
        self._next_id = 1000
        self.existing_sims: List[Dict[str, Any]] = [
            {
                "id": 3,
                "freshservice_asset_id": 4033,
                "iccid": "8934076700158894531",
                "msisdn": "+34626888393",
                "status": "active",
                "tariff": "Tarifa A",
                "operator": 1,
                "site": 33,
                "ip_address": 500,
                "device": 134,
            }
        ]
        self.routers: List[Dict[str, Any]] = [
            {"id": 134, "name": "Router Fonz", "custom_fields": {"freshservice_asset_id": 4051}},
            {"id": 135, "name": "Router Nuevo", "custom_fields": {"freshservice_asset_id": 4052}},
        ]

    def get_all(self, endpoint: str, params=None):
        if endpoint == "circuits/providers":
            return [{"id": 1, "slug": "telefonica-movistar"}, {"id": 2, "slug": "vodafone"}]
        if endpoint == "dcim/sites":
            return [{"id": 33, "custom_fields": {"freshservice_location_id": 53000230529}}]
        if endpoint == "ipam/ip-addresses":
            return [
                {"id": 500, "address": "88.28.189.213/32", "status": {"value": "active"}},
                {"id": 379, "address": "95.124.248.126/30", "status": {"value": "active"}},
                {"id": 402, "address": "80.27.6.140/8", "status": {"value": "active"}},
            ]
        if endpoint == "plugins/custom-objects/sim-cards":
            return self.existing_sims
        if endpoint == "dcim/devices":
            return self.routers
        return []

    def post(self, endpoint: str, data: Dict[str, Any]):
        self._next_id += 1
        obj = dict(data, id=self._next_id)
        if endpoint == "ipam/ip-addresses":
            self.created_ips.append(obj)
        elif endpoint == "plugins/custom-objects/sim-cards":
            self.created_sims.append(obj)
        return obj

    def patch(self, endpoint: str, object_id: int, data: Dict[str, Any]):
        if endpoint == "plugins/custom-objects/sim-cards":
            self.patched_sims.append({"id": object_id, **data})
        elif endpoint == "ipam/ip-addresses":
            self.patched_ips.append({"id": object_id, **data})
        return {"id": object_id, **data}


def test_reconcile_sims_edge_cases():
    fs_assets = [
        # Ya existente de Fase 1 (sin cambios)
        {"display_id": 4033, "name": "626888393", "location_id": 53000230529, "type_fields": {"sim_53000955664": 8934076700158894531, "direccin_ip_53000955667": "88.28.189.213", "estado_53000955664": "En uso", "proveedor_53000955664": "Telefónica", "tarifa_53000955664": "Tarifa A"}},
        # Duplicado excluido
        {"display_id": 4405, "name": "608645572", "location_id": None, "type_fields": {"sim_53000955664": 8934075700131346253, "direccin_ip_53000955667": "88.28.222.189"}},
        # Sin IP fija -> omitido con only_with_ip=True
        {"display_id": 5001, "name": "600000001", "location_id": None, "type_fields": {"sim_53000955664": 8934070000000000001, "estado_53000955664": "En uso"}},
        # IP existente /30 reutilizada + sede antigua -> site=None + nota en comments
        {"display_id": 3303, "name": "682444710", "location_id": 999999, "type_fields": {"sim_53000955664": 8934070000000000002, "direccin_ip_53000955667": "95.124.248.126", "estado_53000955664": "En uso", "proveedor_53000955664": "Telefónica"}},
        # Colisión ICCID Vodafone
        {"display_id": 2781, "name": "697533520", "location_id": 53000230529, "type_fields": {"sim_53000955664": 34568422400091300, "direccin_ip_53000955667": "81.60.210.55", "estado_53000955664": "En uso", "proveedor_53000955664": "Vodafone"}},
        {"display_id": 2782, "name": "697533559", "location_id": 53000230529, "type_fields": {"sim_53000955664": 34568422400091300, "direccin_ip_53000955667": "81.60.211.63", "estado_53000955664": "En uso", "proveedor_53000955664": "Vodafone"}},
        # Sin ICCID
        {"display_id": 4078, "name": "608479177", "location_id": 53000230529, "type_fields": {"direccin_ip_53000955667": "88.28.190.219", "estado_53000955664": "En uso", "proveedor_53000955664": "Telefónica"}},
    ]
    fs_locs = [
        {"id": 53000230529, "name": "Guijuelo Fonz"},
        {"id": 999999, "name": "Oficina Madrid - Dr Esquerdo"},
    ]
    nb = _FakeNB()
    report = reconcile_sims(nb=nb, fs=_FakeFS(fs_assets, fs_locs), dry_run=False, only_with_ip=True)

    assert report.excluded_duplicates == [4405]
    assert report.skipped_without_ip == 1
    assert len(report.sims_existing) == 1
    assert len(report.sims_created) == 4
    assert len(report.ips_reused) == 2
    assert any(r["nb_ip_id"] == 379 for r in report.ips_reused)
    assert len(report.ips_created) == 3

    sim_3303 = next(s for s in nb.created_sims if s["freshservice_asset_id"] == 3303)
    assert "site" not in sim_3303
    assert sim_3303["ip_address"] == 379
    assert "Oficina Madrid - Dr Esquerdo" in sim_3303["comments"]

    iccids_created = {s["iccid"] for s in nb.created_sims}
    assert "34568422400091300-FS2781" in iccids_created
    assert "34568422400091300-FS2782" in iccids_created
    assert "PENDING-ICCID-FS4078" in iccids_created


def test_reconcile_updates_retires_and_cmdb_router_change():
    nb = _FakeNB()
    nb.existing_sims.append(
        {
            "id": 9,
            "freshservice_asset_id": 4999,
            "iccid": "8934079999999999999",
            "msisdn": "+34699999999",
            "status": "active",
            "ip_address": 500,
        }
    )
    # 4033 cambia de estado (En revisión -> under_review) y tarifa, y su router en NB cambia a 135 (FS 4052) mientras FS tiene rel con 4051
    nb.existing_sims[0]["device"] = 135
    fs_assets = [
        {
            "display_id": 4033,
            "name": "626888393",
            "location_id": 53000230529,
            "type_fields": {
                "sim_53000955664": 8934076700158894531,
                "direccin_ip_53000955667": "88.28.189.213",
                "estado_53000955664": "En revisión",
                "proveedor_53000955664": "Telefónica",
                "tarifa_53000955664": "Tarifa Nueva",
            },
        }
    ]
    fs = _FakeFS(
        assets=fs_assets,
        locations=[{"id": 53000230529, "name": "Guijuelo Fonz"}],
        routers=[{"display_id": 4051}, {"display_id": 4052}],
        rels_by_asset={4033: [{"primary_id": 4051, "secondary_id": 4033}]},
    )

    report = reconcile_sims(
        nb=nb, fs=fs, dry_run=False, only_with_ip=True, sync_cmdb_relationships=True
    )

    assert len(report.sims_updated) == 1
    assert set(report.sims_updated[0]["changed_fields"]) == {"status", "tariff"}
    assert "device" not in nb.patched_sims[0]
    assert len(report.ips_status_updated) == 1
    assert nb.patched_ips[0]["status"] == "deprecated"
    assert len(report.sims_retired) == 1
    assert report.sims_retired[0]["fs_display_id"] == 4999
    assert len(report.cmdb_relationships_created) == 1
    assert len(fs.created_rels) == 1
    assert fs.created_rels[0]["primary_id"] == 4052
    assert len(fs.created_tickets) == 1
    assert len(report.cmdb_router_change_alerts) == 1
    assert "#99001" in report.cmdb_router_change_alerts[0]["message"]


def test_reconcile_preserves_manual_site_when_fs_location_is_none():
    nb = _FakeNB()
    fs_assets = [
        {
            "display_id": 4033,
            "name": "626888393",
            "location_id": None,
            "type_fields": {
                "sim_53000955664": 8934076700158894531,
                "direccin_ip_53000955667": "88.28.189.213",
                "estado_53000955664": "En uso",
                "proveedor_53000955664": "Telefónica",
                "tarifa_53000955664": "Tarifa A",
            },
        }
    ]
    report = reconcile_sims(nb=nb, fs=_FakeFS(fs_assets, []), dry_run=False, only_with_ip=True)
    assert len(report.sims_updated) == 0
    assert len(report.sims_existing) == 1
    assert len(nb.patched_sims) == 0
