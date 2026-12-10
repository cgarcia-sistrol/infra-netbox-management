"""Reconciliación idempotente unidireccional NetBox -> Freshservice CMDB (Roles, Products, Assets)."""

from dataclasses import dataclass, field
import ipaddress
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

DEFAULT_FS_MANAGED_GROUP_ID = 53000176041

CF_ROLE_ASSET_TYPE = "freshservice_asset_type_id"
CF_DTYPE_PRODUCT = "freshservice_product_id"
CF_DEVICE_ASSET = "freshservice_asset_id"
CF_SITE_LOCATION = "freshservice_location_id"
CF_SITE_SYNC = "sync_with_freshservice"

FS_HW_TYPE_ID = 53000444092
FS_FIELD_PRODUCT = "product_53000444092"
FS_FIELD_STATE = "asset_state_53000444092"
FS_FIELD_SERIAL = "serial_number_53000444092"
FS_FIELD_NETBOX_ID = "netbox_id_53000444092"

FS_TYPE_FIREWALL = 53000444108
FS_TYPE_SWITCH = 53000444106
FS_TYPE_AP = 53000444107
FS_TYPE_ROUTER = 53000444105
FS_TYPE_SERVER = 53000444136

DEFAULT_ROLE_ASSET_TYPE_MAP: Dict[str, int] = {
    "Firewall / UTM": FS_TYPE_FIREWALL,
    "Switch": FS_TYPE_SWITCH,
    "Wireless Access Point": FS_TYPE_AP,
    "Hypervisor / Server": FS_TYPE_SERVER,
    "Router Celular / IoT": FS_TYPE_ROUTER,
    "Wireless Router": FS_TYPE_ROUTER,
}

STATUS_TO_FS_STATE: Dict[str, str] = {
    "active": "In Use",
    "staged": "In Stock",
    "planned": "In Stock",
    "inventory": "In Stock",
    "offline": "In Stock",
    "failed": "In Stock",
    "decommissioning": "Retired",
}

NETWORK_FIELDS_BY_ASSET_TYPE: Dict[int, Dict[str, str]] = {
    FS_TYPE_FIREWALL: {
        "ip": "ip_address_53000444108",
        "mask": "subnet_mask_53000444108",
        "firmware": "firmware_53000444108",
    },
    FS_TYPE_SWITCH: {
        "ip": "ip_address_53000444106",
        "mask": "subnet_mask_53000444106",
        "firmware": "firmware_53000444106",
    },
    FS_TYPE_AP: {
        "ip": "ip_address_53000444107",
        "mask": "subnet_mask_53000444107",
        "firmware": "firmware_53000444107",
        "mac": "mac_address_53000444107",
        "firmware_version": "firmware_version_53000444107",
    },
    FS_TYPE_ROUTER: {
        "ip": "ip_address_53000444105",
        "mask": "subnet_mask_53000444105",
        "firmware": "firmware_53000444105",
    },
    FS_TYPE_SERVER: {
        "ip": "computer_ip_address_53000444097",
        "firmware": "os_53000444097",
    },
}

_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
_FW_RE = re.compile(r"Firmware:\s*(\S+)")

_CUSTOM_FIELD_SPECS: List[Dict[str, Any]] = [
    {
        "name": CF_ROLE_ASSET_TYPE,
        "label": "Freshservice Asset Type ID",
        "type": "integer",
        "object_types": ["dcim.devicerole"],
        "description": "ID del Asset Type correspondiente en Freshservice CMDB",
        "required": False,
    },
    {
        "name": CF_DTYPE_PRODUCT,
        "label": "Freshservice Product ID",
        "type": "integer",
        "object_types": ["dcim.devicetype"],
        "description": "ID del Product correspondiente en Freshservice CMDB",
        "required": False,
    },
    {
        "name": CF_DEVICE_ASSET,
        "label": "Freshservice Asset ID",
        "type": "integer",
        "object_types": ["dcim.device"],
        "description": "display_id del Asset correspondiente en Freshservice CMDB",
        "required": False,
    },
]


def normalize_product_name(name: str) -> str:
    """Normaliza nombres de producto/modelo para comparación tolerante a guiones/espacios."""
    return re.sub(r"[^a-z0-9]+", "", (name or "").casefold())


def parse_ipv4(cidr: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Extrae (ip, netmask) desde una cadena IPv4 con o sin máscara CIDR."""
    if not cidr:
        return None, None
    try:
        iface = ipaddress.IPv4Interface(str(cidr).strip())
        return str(iface.ip), str(iface.netmask)
    except ValueError:
        return None, None


def is_mac_address(value: str) -> bool:
    """True si la cadena tiene formato MAC XX:XX:XX:XX:XX:XX o XX-XX-XX-XX-XX-XX."""
    return bool(_MAC_RE.match((value or "").strip()))


def extract_firmware_version(comments: str) -> Optional[str]:
    """Extrae la versión de firmware desde comments (p. ej. 'Firmware: 8.7.11.19419')."""
    if not comments:
        return None
    match = _FW_RE.search(comments)
    return match.group(1).strip() if match else None


def build_asset_description(nb_desc: str, nb_base_url: str, device_id: int) -> str:
    """Construye la descripción del Asset incluyendo siempre la URL de NetBox."""
    url = f"{nb_base_url.rstrip('/')}/dcim/devices/{device_id}/"
    clean_desc = (nb_desc or "").strip()
    if clean_desc:
        return f"{clean_desc}\nNetBox: {url}"
    return f"NetBox: {url}"


@dataclass
class AssetsSyncReport:
    """Resumen estructurado de la reconciliación de dispositivos NetBox -> Freshservice."""

    dry_run: bool
    cfs_created: List[str] = field(default_factory=list)
    roles_linked: List[Dict[str, Any]] = field(default_factory=list)
    products_linked: List[Dict[str, Any]] = field(default_factory=list)
    products_created: List[Dict[str, Any]] = field(default_factory=list)
    assets_created: List[Dict[str, Any]] = field(default_factory=list)
    assets_updated: List[Dict[str, Any]] = field(default_factory=list)
    assets_linked_only: List[Dict[str, Any]] = field(default_factory=list)
    assets_unchanged: List[Dict[str, Any]] = field(default_factory=list)
    assets_retired_orphans: List[Dict[str, Any]] = field(default_factory=list)
    devices_skipped: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[Dict[str, Any]] = field(default_factory=list)


def ensure_custom_fields(nb_client: Any, dry_run: bool = False) -> List[str]:
    """Asegura la existencia de los Custom Fields de enlace en NetBox."""
    created: List[str] = []
    for spec in _CUSTOM_FIELD_SPECS:
        res = nb_client.get("extras/custom-fields", params={"name": spec["name"]})
        if res.get("results"):
            continue
        if not dry_run:
            nb_client.post("extras/custom-fields", spec)
        created.append(spec["name"])
    return created


def _extract_id(obj_or_id: Any) -> Optional[int]:
    if obj_or_id is None:
        return None
    if isinstance(obj_or_id, dict):
        val = obj_or_id.get("id")
        return int(val) if val is not None else None
    return int(obj_or_id)


def _find_matching_product(
    model: str,
    manufacturer: str,
    asset_type_id: int,
    fs_products: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    candidates = {
        normalize_product_name(model),
        normalize_product_name(f"{manufacturer} {model}"),
    }
    for prod in fs_products:
        if int(prod.get("asset_type_id") or 0) != asset_type_id:
            continue
        if normalize_product_name(str(prod.get("name", ""))) in candidates:
            return prod
    return None


def _build_asset_payload(
    device: Dict[str, Any],
    asset_type_id: int,
    location_id: int,
    product_id: Optional[int],
    nb_base_url: str,
    group_id: Optional[int] = None,
) -> Dict[str, Any]:
    device_id = int(device["id"])
    status_val = ((device.get("status") or {}).get("value") or "active").strip().lower()
    fs_state = STATUS_TO_FS_STATE.get(status_val, "In Stock")

    type_fields: Dict[str, Any] = {
        FS_FIELD_NETBOX_ID: device_id,
        FS_FIELD_STATE: fs_state,
    }
    if product_id is not None:
        type_fields[FS_FIELD_PRODUCT] = int(product_id)

    serial = (device.get("serial") or "").strip()
    if serial:
        type_fields[FS_FIELD_SERIAL] = serial

    field_map = NETWORK_FIELDS_BY_ASSET_TYPE.get(asset_type_id, {})
    primary_ip4 = device.get("primary_ip4")
    cidr = primary_ip4.get("address") if isinstance(primary_ip4, dict) else None
    ip_addr, netmask = parse_ipv4(cidr)
    if ip_addr and "ip" in field_map:
        type_fields[field_map["ip"]] = ip_addr
    if netmask and "mask" in field_map:
        type_fields[field_map["mask"]] = netmask

    platform = device.get("platform")
    platform_name = platform.get("name") if isinstance(platform, dict) else None
    if platform_name and "firmware" in field_map:
        type_fields[field_map["firmware"]] = str(platform_name).strip()

    if asset_type_id == FS_TYPE_AP:
        if serial and is_mac_address(serial) and "mac" in field_map:
            type_fields[field_map["mac"]] = serial
        fw_ver = extract_firmware_version(str(device.get("comments") or ""))
        if fw_ver and "firmware_version" in field_map:
            type_fields[field_map["firmware_version"]] = fw_ver

    payload: Dict[str, Any] = {
        "name": str(device["name"]).strip(),
        "asset_type_id": asset_type_id,
        "location_id": location_id,
        "description": build_asset_description(
            str(device.get("description") or ""),
            nb_base_url,
            device_id,
        ),
        "type_fields": type_fields,
    }
    if group_id is not None:
        payload["group_id"] = int(group_id)
    return payload


def _diff_asset_payload(
    existing: Dict[str, Any], desired: Dict[str, Any]
) -> List[str]:
    """Devuelve la lista de campos que difieren entre el Asset en Freshservice y el deseado."""
    changed: List[str] = []
    for root_key in ("name", "asset_type_id", "location_id", "group_id", "description"):
        if root_key not in desired:
            continue
        cur_val = existing.get(root_key)
        des_val = desired.get(root_key)
        if root_key in ("asset_type_id", "location_id", "group_id") and cur_val is not None:
            cur_val = int(cur_val)
        if (cur_val or "") != (des_val or ""):
            changed.append(root_key)

    existing_tf = existing.get("type_fields") or {}
    for tf_key, des_val in (desired.get("type_fields") or {}).items():
        cur_val = existing_tf.get(tf_key)
        if isinstance(des_val, int) and cur_val is not None:
            try:
                cur_val = int(cur_val)
            except (TypeError, ValueError):
                pass
        if cur_val != des_val:
            changed.append(f"type_fields.{tf_key}")
    return changed


def reconcile_assets(
    nb_client: Any,
    fs_client: Any,
    dry_run: bool = True,
    netbox_base_url: Optional[str] = None,
    managed_group_id: Optional[int] = None,
) -> AssetsSyncReport:
    """Reconcilia Roles, Products y Devices de NetBox hacia Freshservice CMDB."""
    report = AssetsSyncReport(dry_run=dry_run)
    if managed_group_id is None:
        managed_group_id = int(
            os.getenv("FRESHSERVICE_MANAGED_GROUP_ID", str(DEFAULT_FS_MANAGED_GROUP_ID))
        )
    nb_url = (
        netbox_base_url
        or getattr(nb_client, "base_url", "https://netbox.infra.edison.es")
    ).rstrip("/")

    report.cfs_created = ensure_custom_fields(nb_client, dry_run=dry_run)

    # 1. Roles
    nb_roles = nb_client.get_all("dcim/device-roles")
    role_asset_type_by_id: Dict[int, Optional[int]] = {}
    for role in nb_roles:
        rid = int(role["id"])
        rname = str(role["name"]).strip()
        cfs = role.get("custom_fields") or {}
        current_at = cfs.get(CF_ROLE_ASSET_TYPE)
        if current_at is not None:
            role_asset_type_by_id[rid] = int(current_at)
            continue

        mapped_at = DEFAULT_ROLE_ASSET_TYPE_MAP.get(rname)
        if mapped_at is not None:
            if not dry_run:
                nb_client.patch(
                    "dcim/device-roles",
                    rid,
                    {"custom_fields": {CF_ROLE_ASSET_TYPE: mapped_at}},
                )
            role_asset_type_by_id[rid] = mapped_at
            report.roles_linked.append(
                {"role_id": rid, "role_name": rname, "asset_type_id": mapped_at}
            )
        else:
            role_asset_type_by_id[rid] = None

    # 2. Sites, Device Types, Devices
    nb_sites = {int(s["id"]): s for s in nb_client.get_all("dcim/sites")}
    nb_dtypes = {int(dt["id"]): dt for dt in nb_client.get_all("dcim/device-types")}
    nb_devices = nb_client.get_all("dcim/devices")

    all_nb_device_ids: Set[int] = {int(d["id"]) for d in nb_devices}
    eligible_devices: List[Tuple[Dict[str, Any], int, int]] = []

    for dev in nb_devices:
        dev_id = int(dev["id"])
        dev_name = str(dev["name"])
        site_id = _extract_id(dev.get("site"))
        site = nb_sites.get(site_id) if site_id is not None else None
        if not site:
            report.devices_skipped.append(
                {"device_id": dev_id, "device_name": dev_name, "reason": "missing_site"}
            )
            continue

        site_cfs = site.get("custom_fields") or {}
        if site_cfs.get(CF_SITE_SYNC) is not True:
            report.devices_skipped.append(
                {
                    "device_id": dev_id,
                    "device_name": dev_name,
                    "site_name": site["name"],
                    "reason": "site_not_synced",
                }
            )
            continue

        fs_loc_id = site_cfs.get(CF_SITE_LOCATION)
        if fs_loc_id is None:
            report.devices_skipped.append(
                {
                    "device_id": dev_id,
                    "device_name": dev_name,
                    "site_name": site["name"],
                    "reason": "site_missing_fs_location_id",
                }
            )
            continue

        role_id = _extract_id(dev.get("role"))
        asset_type_id = role_asset_type_by_id.get(role_id) if role_id is not None else None
        if asset_type_id is None:
            role_name = (dev.get("role") or {}).get("name")
            report.devices_skipped.append(
                {
                    "device_id": dev_id,
                    "device_name": dev_name,
                    "role_name": role_name,
                    "reason": "role_unmapped",
                }
            )
            continue

        eligible_devices.append((dev, int(asset_type_id), int(fs_loc_id)))

    # 3. Products (solo para device_types con dispositivos elegibles)
    fs_products = fs_client.get_products()
    fs_product_ids: Set[int] = {int(p["id"]) for p in fs_products}
    dtype_to_fs_product: Dict[Tuple[int, int], Optional[int]] = {}

    needed_pairs: Set[Tuple[int, int]] = set()
    for dev, asset_type_id, _ in eligible_devices:
        dt_id = _extract_id(dev.get("device_type"))
        if dt_id is not None:
            needed_pairs.add((dt_id, asset_type_id))

    for dt_id, asset_type_id in sorted(needed_pairs):
        dt = nb_dtypes.get(dt_id)
        if not dt:
            continue
        dt_cfs = dt.get("custom_fields") or {}
        existing_prod_id = dt_cfs.get(CF_DTYPE_PRODUCT)
        if existing_prod_id is not None and int(existing_prod_id) in fs_product_ids:
            dtype_to_fs_product[(dt_id, asset_type_id)] = int(existing_prod_id)
            continue

        model = str(dt.get("model", "")).strip()
        mfr = str((dt.get("manufacturer") or {}).get("name", "")).strip()
        matched_prod = _find_matching_product(model, mfr, asset_type_id, fs_products)

        if matched_prod is not None:
            prod_id = int(matched_prod["id"])
            if not dry_run:
                nb_client.patch(
                    "dcim/device-types",
                    dt_id,
                    {"custom_fields": {CF_DTYPE_PRODUCT: prod_id}},
                )
            dtype_to_fs_product[(dt_id, asset_type_id)] = prod_id
            report.products_linked.append(
                {
                    "device_type_id": dt_id,
                    "model": model,
                    "manufacturer": mfr,
                    "asset_type_id": asset_type_id,
                    "product_id": prod_id,
                    "product_name": matched_prod["name"],
                }
            )
        else:
            new_prod_id: Optional[int] = None
            if not dry_run:
                created_prod = fs_client.create_product(
                    {
                        "name": model,
                        "asset_type_id": asset_type_id,
                        "manufacturer": mfr,
                        "status": "In Production",
                        "mode_of_procurement": "Both",
                    }
                )
                new_prod_id = int(created_prod["id"])
                fs_products.append(created_prod)
                fs_product_ids.add(new_prod_id)
                nb_client.patch(
                    "dcim/device-types",
                    dt_id,
                    {"custom_fields": {CF_DTYPE_PRODUCT: new_prod_id}},
                )
            dtype_to_fs_product[(dt_id, asset_type_id)] = new_prod_id
            report.products_created.append(
                {
                    "device_type_id": dt_id,
                    "model": model,
                    "manufacturer": mfr,
                    "asset_type_id": asset_type_id,
                    "product_id": new_prod_id,
                }
            )

    # 4. Assets existentes en Freshservice (todos los tipos gestionados)
    managed_asset_types: Set[int] = {
        at_id for at_id in role_asset_type_by_id.values() if at_id is not None
    }
    fs_assets_by_display: Dict[int, Dict[str, Any]] = {}
    for at_id in sorted(managed_asset_types):
        for asset in fs_client.get_assets_by_type(at_id, include_type_fields=True):
            did = asset.get("display_id")
            if did is not None:
                fs_assets_by_display[int(did)] = asset

    fs_by_nb_id: Dict[int, Dict[str, Any]] = {}
    fs_by_type_serial: Dict[Tuple[int, str], Dict[str, Any]] = {}
    for asset in fs_assets_by_display.values():
        tf = asset.get("type_fields") or {}
        nb_id_val = tf.get(FS_FIELD_NETBOX_ID)
        if nb_id_val is not None:
            try:
                fs_by_nb_id[int(nb_id_val)] = asset
            except (TypeError, ValueError):
                pass
        ser_val = str(tf.get(FS_FIELD_SERIAL) or "").strip()
        if ser_val and asset.get("asset_type_id") is not None:
            fs_by_type_serial[(int(asset["asset_type_id"]), ser_val.casefold())] = asset

    # 5. Upsert Devices -> Assets
    for dev, asset_type_id, fs_loc_id in eligible_devices:
        dev_id = int(dev["id"])
        dev_name = str(dev["name"])
        dt_id = _extract_id(dev.get("device_type"))
        product_id = (
            dtype_to_fs_product.get((dt_id, asset_type_id)) if dt_id is not None else None
        )
        payload = _build_asset_payload(
            device=dev,
            asset_type_id=asset_type_id,
            location_id=fs_loc_id,
            product_id=product_id,
            nb_base_url=nb_url,
            group_id=managed_group_id,
        )

        dev_cfs = dev.get("custom_fields") or {}
        cf_asset_id = dev_cfs.get(CF_DEVICE_ASSET)
        existing_asset: Optional[Dict[str, Any]] = None
        if cf_asset_id is not None:
            existing_asset = fs_assets_by_display.get(int(cf_asset_id))
        if existing_asset is None:
            existing_asset = fs_by_nb_id.get(dev_id)
        if existing_asset is None:
            serial = (dev.get("serial") or "").strip()
            if serial:
                existing_asset = fs_by_type_serial.get(
                    (asset_type_id, serial.casefold())
                )

        try:
            if existing_asset is None:
                new_display_id: Optional[int] = None
                if not dry_run:
                    created_asset = fs_client.create_asset(payload)
                    new_display_id = int(created_asset["display_id"])
                    nb_client.patch(
                        "dcim/devices",
                        dev_id,
                        {"custom_fields": {CF_DEVICE_ASSET: new_display_id}},
                    )
                report.assets_created.append(
                    {
                        "device_id": dev_id,
                        "device_name": dev_name,
                        "asset_type_id": asset_type_id,
                        "location_id": fs_loc_id,
                        "display_id": new_display_id,
                    }
                )
                continue

            display_id = int(existing_asset["display_id"])
            changed_fields = _diff_asset_payload(existing_asset, payload)
            needs_nb_link = cf_asset_id is None or int(cf_asset_id) != display_id

            if changed_fields:
                if not dry_run:
                    fs_client.update_asset(display_id, payload)
                    if needs_nb_link:
                        nb_client.patch(
                            "dcim/devices",
                            dev_id,
                            {"custom_fields": {CF_DEVICE_ASSET: display_id}},
                        )
                report.assets_updated.append(
                    {
                        "device_id": dev_id,
                        "device_name": dev_name,
                        "display_id": display_id,
                        "changed_fields": changed_fields,
                        "linked_in_netbox": needs_nb_link,
                    }
                )
            elif needs_nb_link:
                if not dry_run:
                    nb_client.patch(
                        "dcim/devices",
                        dev_id,
                        {"custom_fields": {CF_DEVICE_ASSET: display_id}},
                    )
                report.assets_linked_only.append(
                    {
                        "device_id": dev_id,
                        "device_name": dev_name,
                        "display_id": display_id,
                    }
                )
            else:
                report.assets_unchanged.append(
                    {
                        "device_id": dev_id,
                        "device_name": dev_name,
                        "display_id": display_id,
                    }
                )
        except Exception as exc:
            report.errors.append(
                {"device_id": dev_id, "device_name": dev_name, "error": str(exc)}
            )

    # 6. Huérfanos en Freshservice (netbox_id ya no existe en NetBox)
    for display_id, asset in sorted(fs_assets_by_display.items()):
        tf = asset.get("type_fields") or {}
        nb_id_val = tf.get(FS_FIELD_NETBOX_ID)
        if nb_id_val is None:
            continue
        try:
            nb_id = int(nb_id_val)
        except (TypeError, ValueError):
            continue

        if nb_id in all_nb_device_ids:
            continue

        current_state = str(tf.get(FS_FIELD_STATE) or "")
        already_retired = current_state in ("Retired", "Destruido")
        if not already_retired and not dry_run:
            fs_client.update_asset(display_id, {"type_fields": {FS_FIELD_STATE: "Retired"}})
        report.assets_retired_orphans.append(
            {
                "display_id": display_id,
                "name": asset.get("name"),
                "netbox_id": nb_id,
                "previous_state": current_state,
                "already_retired": already_retired,
            }
        )

    return report
