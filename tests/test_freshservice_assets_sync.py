"""Tests unitarios para la sincronización NetBox -> Freshservice CMDB (Roles, Products, Assets)."""

from pathlib import Path
import sys
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from freshservice_sync.assets_sync import (
    CF_DEVICE_ASSET,
    CF_DTYPE_PRODUCT,
    CF_ROLE_ASSET_TYPE,
    FS_FIELD_NETBOX_ID,
    FS_FIELD_PRODUCT,
    FS_FIELD_SERIAL,
    FS_FIELD_STATE,
    FS_TYPE_AP,
    FS_TYPE_FIREWALL,
    FS_TYPE_SERVER,
    FS_TYPE_SWITCH,
    reconcile_assets,
)
from netbox_automation.custom_scripts.sync_freshservice_assets_daily import (
    SyncFreshserviceAssetsDaily,
)


class FakeNetBoxClient:
    """Mock en memoria de NetBoxClient para tests de assets_sync."""

    def __init__(
        self,
        roles: List[Dict[str, Any]],
        sites: List[Dict[str, Any]],
        device_types: List[Dict[str, Any]],
        devices: List[Dict[str, Any]],
        existing_cfs: Optional[List[str]] = None,
    ) -> None:
        self.base_url = "https://netbox.example.test"
        self.roles = roles
        self.sites = sites
        self.device_types = device_types
        self.devices = devices
        self.existing_cfs = set(existing_cfs or [])
        self.posts: List[tuple] = []
        self.patches: List[tuple] = []

    def get(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if endpoint == "extras/custom-fields":
            name = (params or {}).get("name")
            if name in self.existing_cfs:
                return {"results": [{"name": name}]}
            return {"results": []}
        raise AssertionError(f"GET inesperado: {endpoint}")

    def post(self, endpoint: str, data: Dict[str, Any]) -> Dict[str, Any]:
        self.posts.append((endpoint, data))
        if endpoint == "extras/custom-fields":
            self.existing_cfs.add(data["name"])
        return data

    def patch(self, endpoint: str, object_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
        self.patches.append((endpoint, object_id, data))
        collection = {
            "dcim/device-roles": self.roles,
            "dcim/device-types": self.device_types,
            "dcim/devices": self.devices,
        }[endpoint]
        for item in collection:
            if item["id"] == object_id:
                cfs = dict(item.get("custom_fields") or {})
                cfs.update(data.get("custom_fields") or {})
                item["custom_fields"] = cfs
                return item
        raise AssertionError(f"ID {object_id} no encontrado en {endpoint}")

    def get_all(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        mapping = {
            "dcim/device-roles": self.roles,
            "dcim/sites": self.sites,
            "dcim/device-types": self.device_types,
            "dcim/devices": self.devices,
        }
        return list(mapping[endpoint])


class FakeFreshserviceClient:
    """Mock en memoria de FreshserviceClient para tests de assets_sync."""

    def __init__(
        self,
        products: Optional[List[Dict[str, Any]]] = None,
        assets: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self.products = list(products or [])
        self.assets = list(assets or [])
        self._next_prod_id = 9000
        self._next_display_id = 5000
        self.created_products: List[Dict[str, Any]] = []
        self.created_assets: List[Dict[str, Any]] = []
        self.updated_assets: List[tuple] = []

    def get_products(self) -> List[Dict[str, Any]]:
        return list(self.products)

    def create_product(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        self._next_prod_id += 1
        obj = dict(payload, id=self._next_prod_id)
        self.products.append(obj)
        self.created_products.append(obj)
        return obj

    def get_assets_by_type(
        self, asset_type_id: int, include_type_fields: bool = True
    ) -> List[Dict[str, Any]]:
        return [a for a in self.assets if int(a.get("asset_type_id", 0)) == asset_type_id]

    def create_asset(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        self._next_display_id += 1
        obj = dict(payload, id=self._next_display_id + 100000, display_id=self._next_display_id)
        self.assets.append(obj)
        self.created_assets.append(obj)
        return obj

    def update_asset(self, display_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        self.updated_assets.append((display_id, payload))
        for a in self.assets:
            if int(a["display_id"]) == int(display_id):
                for k in ("name", "asset_type_id", "location_id", "group_id", "description"):
                    if k in payload:
                        a[k] = payload[k]
                if "type_fields" in payload:
                    tf = dict(a.get("type_fields") or {})
                    tf.update(payload["type_fields"])
                    a["type_fields"] = tf
                return a
        raise AssertionError(f"Asset {display_id} no encontrado")


def _sample_dataset() -> FakeNetBoxClient:
    roles = [
        {"id": 1, "name": "Firewall / UTM", "custom_fields": {}},
        {"id": 2, "name": "Switch", "custom_fields": {}},
        {"id": 4, "name": "Wireless Access Point", "custom_fields": {}},
        {"id": 6, "name": "Management / NMS", "custom_fields": {}},
        {"id": 7, "name": "Hypervisor / Server", "custom_fields": {}},
    ]
    sites = [
        {
            "id": 15,
            "name": "Delegación Alcalá",
            "custom_fields": {"freshservice_location_id": 53000219501, "sync_with_freshservice": True},
        },
        {
            "id": 99,
            "name": "Site No Sync",
            "custom_fields": {"freshservice_location_id": None, "sync_with_freshservice": False},
        },
    ]
    device_types = [
        {"id": 2, "model": "FortiGate-60F", "manufacturer": {"name": "Fortinet"}, "custom_fields": {}},
        {"id": 17, "model": "U7 Pro", "manufacturer": {"name": "Ubiquiti"}, "custom_fields": {}},
        {"id": 28, "model": "ProLiant DL360p Gen8", "manufacturer": {"name": "HPE"}, "custom_fields": {}},
        {"id": 99, "model": "Unused Model", "manufacturer": {"name": "D-Link"}, "custom_fields": {}},
    ]
    devices = [
        {
            "id": 9,
            "name": "FGT60F-ADH",
            "site": {"id": 15, "name": "Delegación Alcalá"},
            "role": {"id": 1, "name": "Firewall / UTM"},
            "device_type": {"id": 2, "model": "FortiGate-60F"},
            "platform": {"name": "FortiOS"},
            "status": {"value": "active"},
            "serial": "FGT60FTK2209DPDW",
            "primary_ip4": {"address": "10.157.17.126/25"},
            "description": "Firewall sede",
            "comments": "",
            "custom_fields": {},
        },
        {
            "id": 92,
            "name": "ADH-02",
            "site": {"id": 15, "name": "Delegación Alcalá"},
            "role": {"id": 4, "name": "Wireless Access Point"},
            "device_type": {"id": 17, "model": "U7 Pro"},
            "platform": {"name": "UniFi"},
            "status": {"value": "offline"},
            "serial": "94:2A:6F:BA:8E:F8",
            "primary_ip4": {"address": "10.157.17.3/25"},
            "description": "",
            "comments": "Adoptado en UniFi Network.\nFirmware: 8.7.11.19419",
            "custom_fields": {},
        },
        {
            "id": 132,
            "name": "hostvmjesp",
            "site": {"id": 15, "name": "Delegación Alcalá"},
            "role": {"id": 7, "name": "Hypervisor / Server"},
            "device_type": {"id": 28, "model": "ProLiant DL360p Gen8"},
            "platform": None,
            "status": {"value": "active"},
            "serial": "",
            "primary_ip4": None,
            "description": "Proxmox",
            "comments": "",
            "custom_fields": {},
        },
        {
            "id": 200,
            "name": "NMS-IGNORED",
            "site": {"id": 15, "name": "Delegación Alcalá"},
            "role": {"id": 6, "name": "Management / NMS"},
            "device_type": {"id": 28, "model": "ProLiant DL360p Gen8"},
            "status": {"value": "active"},
            "serial": "",
            "custom_fields": {},
        },
        {
            "id": 201,
            "name": "NOSYNC-DEV",
            "site": {"id": 99, "name": "Site No Sync"},
            "role": {"id": 1, "name": "Firewall / UTM"},
            "device_type": {"id": 2, "model": "FortiGate-60F"},
            "status": {"value": "active"},
            "serial": "ABC",
            "custom_fields": {},
        },
    ]
    return FakeNetBoxClient(roles=roles, sites=sites, device_types=device_types, devices=devices)


def test_dry_run_makes_zero_mutations() -> None:
    nb = _sample_dataset()
    fs = FakeFreshserviceClient(
        products=[{"id": 53000103646, "name": "FortiGate 60F", "asset_type_id": FS_TYPE_FIREWALL}]
    )

    report = reconcile_assets(nb, fs, dry_run=True)

    assert report.dry_run is True
    assert len(report.cfs_created) == 3
    assert len(report.roles_linked) == 4
    assert len(report.products_linked) == 1
    assert len(report.products_created) == 2
    assert len(report.assets_created) == 3
    assert len(report.devices_skipped) == 2
    assert nb.posts == []
    assert nb.patches == []
    assert fs.created_products == []
    assert fs.created_assets == []
    assert fs.updated_assets == []


def test_apply_creates_products_assets_and_is_idempotent() -> None:
    nb = _sample_dataset()
    fs = FakeFreshserviceClient(
        products=[{"id": 53000103646, "name": "FortiGate 60F", "asset_type_id": FS_TYPE_FIREWALL}]
    )

    r1 = reconcile_assets(nb, fs, dry_run=False)

    assert len(r1.cfs_created) == 3
    assert len(r1.roles_linked) == 4
    assert len(r1.products_linked) == 1
    assert r1.products_linked[0]["product_id"] == 53000103646
    assert len(r1.products_created) == 2
    assert len(r1.assets_created) == 3

    fw = next(a for a in fs.assets if a["name"] == "FGT60F-ADH")
    assert fw["group_id"] == 53000176041
    assert fw["type_fields"][FS_FIELD_NETBOX_ID] == 9
    assert fw["type_fields"][FS_FIELD_PRODUCT] == 53000103646
    assert fw["type_fields"][FS_FIELD_STATE] == "In Use"
    assert fw["type_fields"]["ip_address_53000444108"] == "10.157.17.126"
    assert fw["type_fields"]["subnet_mask_53000444108"] == "255.255.255.128"
    assert "https://netbox.example.test/dcim/devices/9/" in fw["description"]

    ap = next(a for a in fs.assets if a["name"] == "ADH-02")
    assert ap["asset_type_id"] == FS_TYPE_AP
    assert ap["type_fields"][FS_FIELD_STATE] == "In Stock"
    assert ap["type_fields"]["mac_address_53000444107"] == "94:2A:6F:BA:8E:F8"
    assert ap["type_fields"]["firmware_version_53000444107"] == "8.7.11.19419"

    srv = next(a for a in fs.assets if a["name"] == "hostvmjesp")
    assert srv["asset_type_id"] == FS_TYPE_SERVER
    assert srv["type_fields"][FS_FIELD_NETBOX_ID] == 132

    # Verificar que NetBox recibió freshservice_asset_id
    nb_fw = next(d for d in nb.devices if d["id"] == 9)
    assert nb_fw["custom_fields"][CF_DEVICE_ASSET] == fw["display_id"]

    # Segunda ejecución: 0 cambios
    r2 = reconcile_assets(nb, fs, dry_run=False)
    assert r2.cfs_created == []
    assert r2.roles_linked == []
    assert r2.products_linked == []
    assert r2.products_created == []
    assert r2.assets_created == []
    assert r2.assets_updated == []
    assert len(r2.assets_unchanged) == 3

    # Cambio de estado en NetBox -> actualiza Asset en Freshservice
    nb_fw["status"] = {"value": "decommissioning"}
    r3 = reconcile_assets(nb, fs, dry_run=False)
    assert len(r3.assets_updated) == 1
    assert f"type_fields.{FS_FIELD_STATE}" in r3.assets_updated[0]["changed_fields"]
    assert fw["type_fields"][FS_FIELD_STATE] == "Retired"


def test_orphan_in_freshservice_is_marked_retired_and_not_repeated() -> None:
    nb = _sample_dataset()
    fs = FakeFreshserviceClient(
        products=[{"id": 53000103646, "name": "FortiGate 60F", "asset_type_id": FS_TYPE_FIREWALL}],
        assets=[
            {
                "display_id": 777,
                "name": "OLD-FW-DELETED",
                "asset_type_id": FS_TYPE_FIREWALL,
                "location_id": 53000219501,
                "type_fields": {
                    FS_FIELD_NETBOX_ID: 9999,
                    FS_FIELD_STATE: "In Use",
                    FS_FIELD_SERIAL: "OLD123",
                },
            }
        ],
    )

    r1 = reconcile_assets(nb, fs, dry_run=False)
    assert len(r1.assets_retired_orphans) == 1
    assert r1.assets_retired_orphans[0]["display_id"] == 777
    assert r1.assets_retired_orphans[0]["already_retired"] is False
    assert fs.assets[0]["type_fields"][FS_FIELD_STATE] == "Retired"

    # Segunda pasada: ya estaba Retired, no debe repetir PUT
    fs.updated_assets.clear()
    r2 = reconcile_assets(nb, fs, dry_run=False)
    assert len(r2.assets_retired_orphans) == 1
    assert r2.assets_retired_orphans[0]["already_retired"] is True
    assert fs.updated_assets == []


class _FakeQS(list):
    def select_related(self, *args: Any) -> "_FakeQS":
        return self

    def all(self) -> "_FakeQS":
        return self


class _FakeObj:
    def __init__(self, **kwargs: Any) -> None:
        self.saved = False
        for k, v in kwargs.items():
            setattr(self, k, v)

    def save(self) -> None:
        self.saved = True


def test_custom_script_daily_runs_and_notifies(monkeypatch: Any) -> None:
    monkeypatch.setenv("FRESHSERVICE_DOMAIN", "example.freshservice.com")
    monkeypatch.setenv("FRESHSERVICE_API_KEY", "dummy-key")
    monkeypatch.setenv("SES_TO_EMAILS", "ops@example.com")

    role_fw = _FakeObj(id=1, name="Firewall / UTM", custom_field_data={CF_ROLE_ASSET_TYPE: FS_TYPE_FIREWALL})
    mfr = _FakeObj(name="Fortinet")
    dt_60f = _FakeObj(id=2, model="FortiGate-60F", manufacturer=mfr, custom_field_data={CF_DTYPE_PRODUCT: 53000103646})
    site = _FakeObj(id=15, name="Sede A", custom_field_data={"freshservice_location_id": 53000219501, "sync_with_freshservice": True})
    dev = _FakeObj(
        id=9,
        name="FGT60F-A",
        site=site,
        role=role_fw,
        device_type=dt_60f,
        platform=_FakeObj(name="FortiOS"),
        status="active",
        serial="FGT60F123",
        primary_ip4=_FakeObj(address="10.0.0.1/24"),
        description="",
        comments="",
        custom_field_data={},
    )

    script = SyncFreshserviceAssetsDaily()
    script._get_role_model = lambda: SimpleNamespace(objects=_FakeQS([role_fw]))  # type: ignore
    script._get_dtype_model = lambda: SimpleNamespace(objects=_FakeQS([dt_60f]))  # type: ignore
    script._get_device_model = lambda: SimpleNamespace(objects=_FakeQS([dev]))  # type: ignore

    emails_sent: List[tuple] = []
    script._send_email = lambda **kw: emails_sent.append(kw)  # type: ignore

    def fake_fs_call(session: Any, base_url: str, method: str, endpoint: str, params: Any = None, json_data: Any = None) -> Dict[str, Any]:
        if method == "GET" and endpoint == "products":
            return {"products": [{"id": 53000103646, "name": "FortiGate 60F", "asset_type_id": FS_TYPE_FIREWALL}]}
        if method == "GET" and endpoint == "assets":
            return {"assets": []}
        if method == "POST" and endpoint == "assets":
            return {"asset": {"display_id": 8888}}
        raise AssertionError(f"Llamada inesperada: {method} {endpoint}")

    script._fs_call = fake_fs_call  # type: ignore

    summary = script.run({"send_email_notification": True}, commit=True)

    assert "Assets creados:       1" in summary
    assert dev.saved is True
    assert dev.custom_field_data[CF_DEVICE_ASSET] == 8888
    assert len(emails_sent) == 1
