"""Importación idempotente Fase 1: Routers y Tarjetas SIM asociadas (Freshservice -> NetBox)."""

from dataclasses import dataclass, field
import ipaddress
import re
from typing import Any, Dict, List, Optional

from freshservice_sync.client import FreshserviceClient
from netbox_core.client import NetBoxClient

ROUTER_ROLE_ID = 3  # Router Celular / IoT (mapeado a FS AssetType 53000444105)
MFG_TELTONIKA_ID = 2
MFG_GENERIC_ID = 10

FS_FIELD_NETBOX_ID = "netbox_id_53000444092"
FS_FIELD_SIM = "sim_53000955664"
FS_FIELD_PROVIDER = "proveedor_53000955664"
FS_FIELD_TARIFF = "tarifa_53000955664"
FS_FIELD_STATE_LINE = "estado_53000955664"
FS_FIELD_FIXED_IP = "direccin_ip_53000955667"
FS_FIELD_SERIAL = "serial_number_53000444092"
FS_FIELD_STATE_HW = "asset_state_53000444092"
FS_FIELD_MAC = "mac_address_53000444105"
FS_FIELD_FW = "firmware_53000444105"

REQUIRED_DEVICE_TYPES: List[Dict[str, Any]] = [
    {
        "manufacturer_id": MFG_TELTONIKA_ID,
        "model": "RUTX11",
        "slug": "rutx11",
        "fs_product_id": 53000125519,
        "interfaces": [],  # Ya existe con mobile0, WAN, LAN1-3, wlan0
    },
    {
        "manufacturer_id": MFG_TELTONIKA_ID,
        "model": "RUT360",
        "slug": "rut360",
        "fs_product_id": 53000125546,
        "interfaces": [
            {"name": "mobile0", "type": "lte"},
            {"name": "WAN", "type": "100base-tx"},
            {"name": "LAN", "type": "100base-tx"},
        ],
    },
    {
        "manufacturer_id": MFG_TELTONIKA_ID,
        "model": "RUT361",
        "slug": "rut361",
        "fs_product_id": 53000127238,
        "interfaces": [
            {"name": "mobile0", "type": "lte"},
            {"name": "WAN", "type": "100base-tx"},
            {"name": "LAN", "type": "100base-tx"},
        ],
    },
    {
        "manufacturer_id": MFG_GENERIC_ID,
        "model": "WNC WLD71-T1",
        "slug": "wnc-wld71-t1",
        "fs_product_id": None,
        "interfaces": [
            {"name": "mobile0", "type": "lte"},
            {"name": "LAN", "type": "1000base-t"},
        ],
    },
    {
        "manufacturer_id": MFG_GENERIC_ID,
        "model": "Router Wireless 4G",
        "slug": "router-wireless-4g",
        "fs_product_id": None,
        "interfaces": [
            {"name": "mobile0", "type": "lte"},
            {"name": "LAN", "type": "1000base-t"},
        ],
    },
]

# Plan acordado Fase 1: 10 routers de Freshservice -> NetBox
PHASE1_ROUTERS: List[Dict[str, Any]] = [
    {
        "fs_display_id": 4051,
        "name": "Router 4G Fonz",
        "device_type_slug": "rutx11",
        "site_id": 33,  # Guijuelo Fonz
        "status": "active",
        "primary_ip": "88.28.189.213",
        "extra_comments": None,
    },
    {
        "fs_display_id": 4053,
        "name": "Router POT (PO Tudela)",
        "device_type_slug": "rut360",
        "site_id": 69,  # Plastic Omnium Tudela
        "status": "staged",
        "primary_ip": "88.28.190.56",
        "extra_comments": "Router Fotovoltaica (Freshservice: Reserved / Teltonika RT360)",
    },
    {
        "fs_display_id": 4054,
        "name": "Router 4G Monzon",
        "device_type_slug": "rutx11",
        "site_id": 35,  # Guijuelo Monzón
        "status": "active",
        "primary_ip": "88.28.189.205",
        "extra_comments": None,
    },
    {
        "fs_display_id": 4058,
        "name": "Router 4G - San Millan",
        "device_type_slug": "rutx11",
        "site_id": 36,  # Guijuelo San Millan
        "status": "active",
        "primary_ip": "88.28.189.206",
        "extra_comments": None,
    },
    {
        "fs_display_id": 4059,
        "name": "Router 4G - Milagros",
        "device_type_slug": "rutx11",
        "site_id": 34,  # Guijuelo Milagros
        "status": "active",
        "primary_ip": "81.60.210.108",  # SIM activa Vodafone ASSET-4295
        "extra_comments": "IP actualizada a SIM activa Vodafone (ASSET-4295). SIM antigua Telefónica (ASSET-4036) en estado suspended.",
    },
    {
        "fs_display_id": 4122,
        "name": "Router ATB (Alstom)",
        "device_type_slug": "rut361",
        "site_id": 103,  # Alstom
        "status": "active",
        "primary_ip": "95.124.246.192",
        "extra_comments": "Router ATB Fotovoltaica",
    },
    {
        "fs_display_id": 4404,
        "name": "Router 4G - Verallia Sevilla",
        "device_type_slug": "rutx11",
        "site_id": 118,  # Verallia Sevilla VES
        "status": "active",
        "primary_ip": "88.28.222.189",
        "extra_comments": "Nota: en Freshservice el producto es Teltonika RUTX11 pero la descripción menciona modelo RUT241 (pendiente verificar físicamente).",
    },
    {
        "fs_display_id": 4308,
        "name": "Router 4G VEZ",
        "device_type_slug": "rutx11",
        "site_id": 117,  # Verallia Zaragoza VEZ
        "status": "active",
        "primary_ip": "2.140.248.97",
        "extra_comments": None,
    },
    {
        "fs_display_id": 4411,
        "name": "Router Acceso Fijo Movistar",
        "device_type_slug": "wnc-wld71-t1",
        "site_id": 1,  # Oficina Madrid - Esplandiú
        "status": "inventory",
        "primary_ip": None,
        "extra_comments": "IMEI: 354715081739471 (en stock en Esplandiú)",
    },
    {
        "fs_display_id": 4412,
        "name": "Router Wireless 4G",
        "device_type_slug": "router-wireless-4g",
        "site_id": 1,  # Oficina Madrid - Esplandiú
        "status": "inventory",
        "primary_ip": None,
        "extra_comments": "IMEI: 357700086401423 (en stock en Esplandiú)",
    },
]

# Plan acordado Fase 1: 9 SIMs asociadas a los routers (deduplicado ASSET-4405 -> ASSET-4395)
PHASE1_SIMS: List[Dict[str, Any]] = [
    {"fs_display_id": 4033, "router_fs_id": 4051, "site_id": 33, "status_override": "active", "assign_to_router_iface": True},
    {"fs_display_id": 4052, "router_fs_id": 4053, "site_id": 69, "status_override": "active", "assign_to_router_iface": True},
    {"fs_display_id": 4034, "router_fs_id": 4054, "site_id": 35, "status_override": "active", "assign_to_router_iface": True},
    {"fs_display_id": 4035, "router_fs_id": 4058, "site_id": 36, "status_override": "active", "assign_to_router_iface": True},
    {"fs_display_id": 4295, "router_fs_id": 4059, "site_id": 34, "status_override": "active", "assign_to_router_iface": True},
    {"fs_display_id": 4036, "router_fs_id": 4059, "site_id": 34, "status_override": "under_review", "assign_to_router_iface": False},
    {"fs_display_id": 4120, "router_fs_id": 4122, "site_id": 103, "status_override": "active", "assign_to_router_iface": True},
    {"fs_display_id": 4395, "router_fs_id": 4404, "site_id": 118, "status_override": "active", "assign_to_router_iface": True},
    {"fs_display_id": 4303, "router_fs_id": 4308, "site_id": 117, "status_override": "active", "assign_to_router_iface": True},
]


def normalize_msisdn(raw_name: str) -> str:
    """Extrae y normaliza el número de teléfono español (+34XXXXXXXXX) desde el nombre del asset."""
    digits_match = re.search(r"(\+?\d{9,15})", (raw_name or "").replace(" ", ""))
    if not digits_match:
        return (raw_name or "").strip()
    num = digits_match.group(1)
    if num.startswith("+"):
        return num
    if len(num) == 9 and num[0] in ("6", "7", "8", "9"):
        return f"+34{num}"
    return num


def normalize_iccid(raw_sim: Any) -> str:
    """Normaliza ICCID a cadena limpia sin espacios."""
    if raw_sim is None:
        return ""
    return re.sub(r"\s+", "", str(raw_sim).strip())


def normalize_ipv4_host(raw_ip: Optional[str]) -> Optional[str]:
    """Valida una IPv4 y devuelve formato host CIDR (/32)."""
    if not raw_ip:
        return None
    text = str(raw_ip).strip().split("/")[0]
    try:
        addr = ipaddress.IPv4Address(text)
        return f"{addr}/32"
    except ValueError:
        return None


def map_fs_sim_status(fs_state: Optional[str]) -> str:
    """Mapea estado de línea Freshservice a choices de sim_card en NetBox."""
    val = (fs_state or "").strip().casefold()
    if val in ("en uso", "in use", "activa", "active"):
        return "active"
    if val in ("en revisión", "en revision", "under_review"):
        return "under_review"
    if val in ("suspendida", "suspended"):
        return "suspended"
    if val in ("inactivo", "baja", "baja provisional", "retired"):
        return "retired"
    return "stock"


def resolve_provider_id(provider_name: Optional[str], providers_by_slug: Dict[str, int]) -> Optional[int]:
    """Resuelve el ID de circuits.provider desde el nombre de proveedor en Freshservice."""
    val = (provider_name or "").strip().casefold()
    if not val:
        return None
    if "telef" in val or "movistar" in val:
        return providers_by_slug.get("telefonica-movistar")
    if "vodafone" in val:
        return providers_by_slug.get("vodafone")
    if "masorange" in val:
        return providers_by_slug.get("masorange")
    if "orange" in val:
        return providers_by_slug.get("orange")
    if "sarenet" in val:
        return providers_by_slug.get("sarenet")
    return None


def build_router_comments(fs_tf: Dict[str, Any], extra_comments: Optional[str]) -> str:
    """Construye comentarios limpios del router (firmware, MAC, notas) sin credenciales."""
    parts: List[str] = []
    fw = str(fs_tf.get(FS_FIELD_FW) or "").strip()
    mac = str(fs_tf.get(FS_FIELD_MAC) or "").strip()
    if fw:
        parts.append(f"Firmware: {fw}")
    if mac:
        parts.append(f"MAC: {mac}")
    if extra_comments:
        parts.append(extra_comments.strip())
    return "\n".join(parts)


@dataclass
class Phase1ImportReport:
    """Resumen estructurado de la importación Fase 1."""

    dry_run: bool
    device_types_created: List[str] = field(default_factory=list)
    device_types_linked: List[str] = field(default_factory=list)
    routers_created: List[Dict[str, Any]] = field(default_factory=list)
    routers_existing: List[Dict[str, Any]] = field(default_factory=list)
    ips_created: List[Dict[str, Any]] = field(default_factory=list)
    ips_existing: List[Dict[str, Any]] = field(default_factory=list)
    sims_created: List[Dict[str, Any]] = field(default_factory=list)
    sims_existing: List[Dict[str, Any]] = field(default_factory=list)
    fs_assets_linked: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


def _ensure_device_types(
    nb: NetBoxClient, dry_run: bool, report: Phase1ImportReport
) -> Dict[str, int]:
    """Asegura los device_types necesarios y sus interface-templates + fs_product_id."""
    dt_by_slug: Dict[str, Dict[str, Any]] = {
        dt["slug"]: dt for dt in nb.get_all("dcim/device-types")
    }
    slug_to_id: Dict[str, int] = {}

    for spec in REQUIRED_DEVICE_TYPES:
        slug = spec["slug"]
        dt = dt_by_slug.get(slug)
        if not dt:
            if dry_run:
                report.device_types_created.append(f"{spec['model']} ({slug})")
                slug_to_id[slug] = -1
                continue
            payload: Dict[str, Any] = {
                "manufacturer": spec["manufacturer_id"],
                "model": spec["model"],
                "slug": slug,
            }
            if spec["fs_product_id"] is not None:
                payload["custom_fields"] = {"freshservice_product_id": spec["fs_product_id"]}
            dt = nb.post("dcim/device-types", payload)
            report.device_types_created.append(f"{spec['model']} (ID={dt['id']})")
            for iface in spec["interfaces"]:
                nb.post(
                    "dcim/interface-templates",
                    {"device_type": dt["id"], "name": iface["name"], "type": iface["type"]},
                )
        else:
            current_pid = (dt.get("custom_fields") or {}).get("freshservice_product_id")
            if spec["fs_product_id"] is not None and current_pid != spec["fs_product_id"]:
                if not dry_run:
                    nb.patch(
                        "dcim/device-types",
                        dt["id"],
                        {"custom_fields": {"freshservice_product_id": spec["fs_product_id"]}},
                    )
                report.device_types_linked.append(
                    f"{spec['model']} (ID={dt['id']}) -> FS Product {spec['fs_product_id']}"
                )
        slug_to_id[slug] = dt["id"]

    return slug_to_id


def _ensure_ip_address(
    nb: NetBoxClient,
    cidr: str,
    status: str,
    description: str,
    assigned_iface_id: Optional[int],
    dry_run: bool,
    report: Phase1ImportReport,
) -> Optional[int]:
    """Crea o reutiliza una ipam.ipaddress (/32) y opcionalmente la asigna a una interfaz."""
    existing = nb.get("ipam/ip-addresses", params={"address": cidr}).get("results", [])
    if existing:
        ip_obj = existing[0]
        ip_id = ip_obj["id"]
        needs_assign = (
            assigned_iface_id is not None
            and assigned_iface_id > 0
            and ip_obj.get("assigned_object_id") != assigned_iface_id
        )
        if needs_assign and not dry_run:
            nb.patch(
                "ipam/ip-addresses",
                ip_id,
                {
                    "assigned_object_type": "dcim.interface",
                    "assigned_object_id": assigned_iface_id,
                },
            )
        report.ips_existing.append({"address": cidr, "id": ip_id})
        return ip_id

    if dry_run:
        report.ips_created.append({"address": cidr, "status": status, "iface_id": assigned_iface_id})
        return -1

    payload: Dict[str, Any] = {
        "address": cidr,
        "status": status,
        "description": description,
    }
    if assigned_iface_id is not None and assigned_iface_id > 0:
        payload["assigned_object_type"] = "dcim.interface"
        payload["assigned_object_id"] = assigned_iface_id
    created = nb.post("ipam/ip-addresses", payload)
    report.ips_created.append({"address": cidr, "id": created["id"], "status": status})
    return created["id"]


def run_phase1_import(
    nb: NetBoxClient,
    fs: FreshserviceClient,
    dry_run: bool = True,
) -> Phase1ImportReport:
    """Ejecuta la importación idempotente de los 10 routers y sus 9 SIMs asociadas."""
    report = Phase1ImportReport(dry_run=dry_run)

    # 1. Asegurar device_types y providers
    dt_ids = _ensure_device_types(nb, dry_run, report)
    providers_by_slug = {p["slug"]: p["id"] for p in nb.get_all("circuits/providers")}

    # 2. Cargar dispositivos existentes en NetBox (por fs_asset_id y por nombre)
    nb_devices = nb.get_all("dcim/devices", params={"role_id": ROUTER_ROLE_ID})
    dev_by_fs_id: Dict[int, Dict[str, Any]] = {}
    dev_by_name: Dict[str, Dict[str, Any]] = {}
    for d in nb_devices:
        dev_by_name[d["name"].casefold()] = d
        fid = (d.get("custom_fields") or {}).get("freshservice_asset_id")
        if fid is not None:
            dev_by_fs_id[int(fid)] = d

    # 3. Importar los 10 routers
    router_nb_id_by_fs_id: Dict[int, int] = {}
    router_iface_by_fs_id: Dict[int, Optional[int]] = {}
    ip_id_by_cidr: Dict[str, int] = {}

    for spec in PHASE1_ROUTERS:
        fs_did = spec["fs_display_id"]
        fs_asset = fs._request("GET", f"assets/{fs_did}", params={"include": "type_fields"}).get("asset", {})
        tf = fs_asset.get("type_fields") or {}
        serial = str(tf.get(FS_FIELD_SERIAL) or "").strip()
        comments = build_router_comments(tf, spec["extra_comments"])

        existing_dev = dev_by_fs_id.get(fs_did) or dev_by_name.get(spec["name"].casefold())
        if existing_dev:
            dev_id = existing_dev["id"]
            report.routers_existing.append({"fs_display_id": fs_did, "nb_id": dev_id, "name": existing_dev["name"]})
        elif dry_run:
            dev_id = -fs_did
            report.routers_created.append(
                {
                    "fs_display_id": fs_did,
                    "name": spec["name"],
                    "site_id": spec["site_id"],
                    "device_type": spec["device_type_slug"],
                    "status": spec["status"],
                }
            )
        else:
            payload = {
                "name": spec["name"],
                "device_type": dt_ids[spec["device_type_slug"]],
                "role": ROUTER_ROLE_ID,
                "site": spec["site_id"],
                "status": spec["status"],
                "serial": serial,
                "comments": comments,
                "custom_fields": {"freshservice_asset_id": fs_did},
            }
            created_dev = nb.post("dcim/devices", payload)
            dev_id = created_dev["id"]
            report.routers_created.append(
                {
                    "fs_display_id": fs_did,
                    "nb_id": dev_id,
                    "name": created_dev["name"],
                    "site_id": spec["site_id"],
                }
            )

        router_nb_id_by_fs_id[fs_did] = dev_id

        # Localizar o crear interfaz mobile0 del router
        iface_id: Optional[int] = None
        if dev_id > 0:
            ifaces = nb.get("dcim/interfaces", params={"device_id": dev_id, "name": "mobile0"}).get("results", [])
            if ifaces:
                iface_id = ifaces[0]["id"]
            elif not dry_run:
                iface_id = nb.post(
                    "dcim/interfaces", {"device": dev_id, "name": "mobile0", "type": "lte"}
                )["id"]
        router_iface_by_fs_id[fs_did] = iface_id

        # Asignar IP primaria si aplica
        cidr = normalize_ipv4_host(spec["primary_ip"])
        if cidr:
            ip_id = _ensure_ip_address(
                nb=nb,
                cidr=cidr,
                status="active",
                description=f"WAN 4G {spec['name']}",
                assigned_iface_id=iface_id,
                dry_run=dry_run,
                report=report,
            )
            if ip_id is not None:
                ip_id_by_cidr[cidr] = ip_id
            if not dry_run and dev_id > 0 and ip_id and ip_id > 0:
                current_dev = existing_dev or {}
                cur_pip = (current_dev.get("primary_ip4") or {}).get("id")
                if cur_pip != ip_id:
                    nb.patch("dcim/devices", dev_id, {"primary_ip4": ip_id})

        # Enlazar netbox_id en Freshservice (bidireccional seguro)
        current_nb_id_fs = tf.get(FS_FIELD_NETBOX_ID)
        if dev_id != current_nb_id_fs and (dry_run or dev_id > 0):
            if not dry_run:
                fs.update_asset(
                    fs_did,
                    {"type_fields": {FS_FIELD_NETBOX_ID: dev_id}},
                )
            report.fs_assets_linked.append(
                {"fs_display_id": fs_did, "nb_device_id": dev_id, "name": spec["name"]}
            )

    # 4. Importar las 9 SIMs asociadas
    existing_sims = nb.get_all("plugins/custom-objects/sim-cards")
    sim_by_iccid = {str(s.get("iccid") or "").strip(): s for s in existing_sims}
    sim_by_fs_id = {
        int(s["freshservice_asset_id"]): s
        for s in existing_sims
        if s.get("freshservice_asset_id") is not None
    }

    for sspec in PHASE1_SIMS:
        fs_did = sspec["fs_display_id"]
        fs_asset = fs._request("GET", f"assets/{fs_did}", params={"include": "type_fields"}).get("asset", {})
        tf = fs_asset.get("type_fields") or {}

        iccid = normalize_iccid(tf.get(FS_FIELD_SIM))
        msisdn = normalize_msisdn(fs_asset.get("name", ""))
        provider_id = resolve_provider_id(tf.get(FS_FIELD_PROVIDER), providers_by_slug)
        tariff = str(tf.get(FS_FIELD_TARIFF) or "").strip()
        status = sspec["status_override"] or map_fs_sim_status(tf.get(FS_FIELD_STATE_LINE))
        router_nb_id = router_nb_id_by_fs_id.get(sspec["router_fs_id"])

        # Asegurar IP de la SIM en IPAM (incluso para la SIM suspended 4036 -> deprecated sin asignar a mobile0)
        sim_cidr = normalize_ipv4_host(tf.get(FS_FIELD_FIXED_IP))
        sim_ip_id: Optional[int] = None
        if sim_cidr:
            if sim_cidr in ip_id_by_cidr:
                sim_ip_id = ip_id_by_cidr[sim_cidr]
            else:
                ip_status = "active" if status == "active" else "deprecated"
                sim_ip_id = _ensure_ip_address(
                    nb=nb,
                    cidr=sim_cidr,
                    status=ip_status,
                    description=f"SIM 4G {msisdn} (ASSET-{fs_did})",
                    assigned_iface_id=(
                        router_iface_by_fs_id.get(sspec["router_fs_id"])
                        if sspec["assign_to_router_iface"]
                        else None
                    ),
                    dry_run=dry_run,
                    report=report,
                )
                if sim_ip_id is not None:
                    ip_id_by_cidr[sim_cidr] = sim_ip_id

        existing_sim = sim_by_fs_id.get(fs_did) or sim_by_iccid.get(iccid)
        if existing_sim:
            report.sims_existing.append(
                {"fs_display_id": fs_did, "nb_id": existing_sim["id"], "iccid": iccid, "msisdn": msisdn}
            )
            continue

        if dry_run:
            report.sims_created.append(
                {
                    "fs_display_id": fs_did,
                    "iccid": iccid,
                    "msisdn": msisdn,
                    "status": status,
                    "router_fs_id": sspec["router_fs_id"],
                    "site_id": sspec["site_id"],
                    "ip": sim_cidr,
                }
            )
            continue

        sim_payload: Dict[str, Any] = {
            "iccid": iccid,
            "msisdn": msisdn,
            "status": status,
            "site": sspec["site_id"],
            "freshservice_asset_id": fs_did,
            "tariff": tariff,
            "comments": f"Importada desde Freshservice ASSET-{fs_did} (PIN/PUK omitidos por seguridad).",
        }
        if provider_id is not None:
            sim_payload["operator"] = provider_id
        if router_nb_id is not None and router_nb_id > 0:
            sim_payload["device"] = router_nb_id
        if sim_ip_id is not None and sim_ip_id > 0:
            sim_payload["ip_address"] = sim_ip_id

        created_sim = nb.post("plugins/custom-objects/sim-cards", sim_payload)
        report.sims_created.append(
            {
                "fs_display_id": fs_did,
                "nb_id": created_sim["id"],
                "iccid": iccid,
                "msisdn": msisdn,
                "status": status,
            }
        )

    return report
