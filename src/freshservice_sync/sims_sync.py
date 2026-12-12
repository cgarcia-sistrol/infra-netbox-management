"""Reconciliación idempotente Fase 2: Tarjetas SIM (4G Line Fixed IP) Freshservice -> NetBox + CMDB."""

from collections import Counter
from dataclasses import dataclass, field
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from freshservice_sync.client import FreshserviceClient
from freshservice_sync.routers_sims_import import (
    FS_FIELD_FIXED_IP,
    FS_FIELD_PROVIDER,
    FS_FIELD_SIM,
    FS_FIELD_STATE_LINE,
    FS_FIELD_TARIFF,
    ROUTER_ROLE_ID,
    map_fs_sim_status,
    normalize_iccid,
    normalize_ipv4_host,
    normalize_msisdn,
    resolve_provider_id,
)
from netbox_core.client import NetBoxClient

FS_TYPE_4G_FIXED_IP = 53000955667
FS_TYPE_ROUTER = 53000444105
FS_REL_TYPE_ROUTER_SIM = 53000151687
DEFAULT_TICKET_EMAIL = "carlos.garciapastor@edison.es"

# Duplicado real confirmado de ASSET-4395 (Verallia Sevilla, misma línea/ICCID/IP)
EXCLUDED_FS_ASSET_IDS: Set[int] = {4405}


def map_sim_status_to_ip_status(sim_status: str) -> str:
    """Mapea estado de sim_card a estado nativo de ipam.ipaddress en NetBox."""
    if sim_status == "active":
        return "active"
    if sim_status == "stock":
        return "reserved"
    return "deprecated"


def clean_html_description(raw_html: Optional[str]) -> str:
    """Limpia HTML básico de descripciones de Freshservice sin exponer líneas vacías."""
    if not raw_html:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(raw_html))
    text = text.replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", text).strip()


def resolve_iccid_for_asset(
    raw_sim: Any,
    display_id: int,
    colliding_iccids: Set[str],
) -> Tuple[str, Optional[str]]:
    """Resuelve ICCID único para NetBox y devuelve (iccid, nota_anomalia_opcional)."""
    base = normalize_iccid(raw_sim)
    if not base:
        return (
            f"PENDING-ICCID-FS{display_id}",
            f"Sin ICCID en Freshservice ASSET-{display_id}; asignado placeholder temporal.",
        )
    if base in colliding_iccids:
        return (
            f"{base}-FS{display_id}",
            f"ICCID truncado/redondeado en Freshservice ({base}); desambiguado con sufijo -FS{display_id}.",
        )
    return base, None


def _extract_rel_id(val: Any) -> Optional[int]:
    if val is None:
        return None
    if isinstance(val, dict):
        return int(val["id"]) if val.get("id") is not None else None
    return int(val)


def _extract_status_val(val: Any) -> str:
    if isinstance(val, dict):
        return str(val.get("value") or "")
    return str(val or "")


@dataclass
class SimsSyncReport:
    """Resumen estructurado de la sincronización Freshservice <-> NetBox de Tarjetas SIM."""

    dry_run: bool
    only_with_ip: bool
    total_fs_assets: int = 0
    excluded_duplicates: List[int] = field(default_factory=list)
    skipped_without_ip: int = 0
    ips_created: List[Dict[str, Any]] = field(default_factory=list)
    ips_reused: List[Dict[str, Any]] = field(default_factory=list)
    ips_status_updated: List[Dict[str, Any]] = field(default_factory=list)
    sims_created: List[Dict[str, Any]] = field(default_factory=list)
    sims_updated: List[Dict[str, Any]] = field(default_factory=list)
    sims_retired: List[Dict[str, Any]] = field(default_factory=list)
    sims_existing: List[Dict[str, Any]] = field(default_factory=list)
    iccid_anomalies: List[Dict[str, Any]] = field(default_factory=list)
    unmapped_locations: List[Dict[str, Any]] = field(default_factory=list)
    cmdb_relationships_created: List[Dict[str, Any]] = field(default_factory=list)
    cmdb_router_change_alerts: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


def _ensure_ip_for_sim(
    nb: NetBoxClient,
    nb_ip_by_addr: Dict[str, Dict[str, Any]],
    cidr: str,
    sim_status: str,
    msisdn: str,
    did: int,
    dry_run: bool,
    report: SimsSyncReport,
) -> Optional[int]:
    host_ip = cidr.split("/")[0]
    desired_ip_status = map_sim_status_to_ip_status(sim_status)

    if host_ip in nb_ip_by_addr:
        ip_obj = nb_ip_by_addr[host_ip]
        ip_id = int(ip_obj["id"])
        cur_ip_status = _extract_status_val(ip_obj.get("status"))
        # Solo actualizar estado de IP si es una /32 dedicada a SIM
        if ip_obj.get("address", "").endswith("/32") and cur_ip_status != desired_ip_status:
            if not dry_run:
                nb.patch("ipam/ip-addresses", ip_id, {"status": desired_ip_status})
                ip_obj["status"] = {"value": desired_ip_status}
            report.ips_status_updated.append(
                {
                    "ip_id": ip_id,
                    "address": ip_obj["address"],
                    "old_status": cur_ip_status,
                    "new_status": desired_ip_status,
                }
            )
        else:
            report.ips_reused.append(
                {"fs_display_id": did, "ip": ip_obj["address"], "nb_ip_id": ip_id}
            )
        return ip_id

    if dry_run:
        report.ips_created.append(
            {"fs_display_id": did, "address": cidr, "status": desired_ip_status}
        )
        return -did

    created_ip = nb.post(
        "ipam/ip-addresses",
        {
            "address": cidr,
            "status": desired_ip_status,
            "description": f"SIM 4G {msisdn} (ASSET-{did})",
        },
    )
    ip_id = int(created_ip["id"])
    nb_ip_by_addr[host_ip] = created_ip
    report.ips_created.append(
        {"fs_display_id": did, "address": cidr, "id": ip_id, "status": desired_ip_status}
    )
    return ip_id


def reconcile_cmdb_relationships(
    nb: NetBoxClient,
    fs: FreshserviceClient,
    dry_run: bool = True,
    report: Optional[SimsSyncReport] = None,
    ticket_email: Optional[str] = None,
) -> SimsSyncReport:
    """Sincroniza NetBox -> Freshservice las relaciones CMDB Router <-> SIM."""
    if report is None:
        report = SimsSyncReport(dry_run=dry_run, only_with_ip=True)

    email = ticket_email or os.getenv("FRESHSERVICE_TICKET_EMAIL", DEFAULT_TICKET_EMAIL)

    routers_nb = nb.get_all("dcim/devices", params={"role_id": ROUTER_ROLE_ID})
    router_fs_by_nb_id: Dict[int, Tuple[int, str]] = {}
    for d in routers_nb:
        fid = (d.get("custom_fields") or {}).get("freshservice_asset_id")
        if fid is not None:
            router_fs_by_nb_id[int(d["id"])] = (int(fid), d["name"])

    fs_routers = fs.get_assets_by_type(FS_TYPE_ROUTER, include_type_fields=False)
    fs_router_ids: Set[int] = {int(r["display_id"]) for r in fs_routers}

    sims_nb = nb.get_all("plugins/custom-objects/sim-cards")
    for sim in sims_nb:
        sim_fs_id = sim.get("freshservice_asset_id")
        dev_nb_id = _extract_rel_id(sim.get("device"))
        if sim_fs_id is None or dev_nb_id is None:
            continue
        if dev_nb_id not in router_fs_by_nb_id:
            continue

        sim_fs_id = int(sim_fs_id)
        router_fs_id, router_name = router_fs_by_nb_id[dev_nb_id]

        try:
            rels = fs._request("GET", f"assets/{sim_fs_id}/relationships").get("relationships", [])
        except Exception as exc:
            report.errors.append(f"CMDB GET rels ASSET-{sim_fs_id}: {exc}")
            continue

        already_linked = False
        other_router_ids: List[int] = []
        for rel in rels:
            pid = int(rel.get("primary_id") or 0)
            sid = int(rel.get("secondary_id") or 0)
            peer = sid if pid == sim_fs_id else (pid if sid == sim_fs_id else 0)
            if peer == router_fs_id:
                already_linked = True
            elif peer in fs_router_ids and peer not in other_router_ids:
                other_router_ids.append(peer)

        if already_linked:
            continue

        if not dry_run:
            try:
                fs._request(
                    "POST",
                    "relationships/bulk-create",
                    json_data={
                        "relationships": [
                            {
                                "relationship_type_id": FS_REL_TYPE_ROUTER_SIM,
                                "primary_id": router_fs_id,
                                "primary_type": "asset",
                                "secondary_id": sim_fs_id,
                                "secondary_type": "asset",
                            }
                        ]
                    },
                )
            except Exception as exc:
                report.errors.append(
                    f"CMDB POST rel ASSET-{router_fs_id} <-> ASSET-{sim_fs_id}: {exc}"
                )
                continue

        report.cmdb_relationships_created.append(
            {
                "router_fs_id": router_fs_id,
                "router_name": router_name,
                "sim_fs_id": sim_fs_id,
                "msisdn": sim.get("msisdn"),
            }
        )

        if other_router_ids:
            old_list = ", ".join(f"ASSET-{rid}" for rid in other_router_ids)
            ticket_id: Any = "dry-run"
            if not dry_run:
                try:
                    t_res = fs._request(
                        "POST",
                        "tickets",
                        json_data={
                            "email": email,
                            "subject": f"Revisar cambio de router para SIM {sim.get('msisdn') or sim.get('iccid')} (ASSET-{sim_fs_id})",
                            "description": (
                                f"<p>En NetBox la tarjeta SIM <b>{sim.get('msisdn') or sim.get('iccid')}</b> "
                                f"(<code>ASSET-{sim_fs_id}</code>) ha sido reasignada al router "
                                f"<b>{router_name}</b> (<code>ASSET-{router_fs_id}</code>).</p>"
                                f"<p>Se ha creado automáticamente la nueva relación CMDB en Freshservice, pero "
                                f"persiste una relación anterior con: <b>{old_list}</b>.</p>"
                                f"<p>Revisar y eliminar la relación CMDB obsoleta si procede.</p>"
                            ),
                            "category": "Infraestructura",
                            "status": 2,
                            "priority": 1,
                            "source": 2,
                            "workspace_id": 2,
                            "assets": [
                                {"display_id": sim_fs_id},
                                {"display_id": router_fs_id},
                            ],
                        },
                    )
                    ticket_id = (t_res.get("ticket") or t_res).get("id")
                except Exception as exc:
                    report.errors.append(
                        f"Ticket cambio router SIM ASSET-{sim_fs_id}: {exc}"
                    )
            msg = (
                f"SIM {sim.get('msisdn')} (ASSET-{sim_fs_id}) movida a {router_name} "
                f"(ASSET-{router_fs_id}); relación previa con {old_list}. Ticket Freshservice: #{ticket_id}"
            )
            report.cmdb_router_change_alerts.append(
                {
                    "sim_fs_id": sim_fs_id,
                    "new_router_fs_id": router_fs_id,
                    "old_router_fs_ids": other_router_ids,
                    "ticket_id": ticket_id,
                    "message": msg,
                }
            )

    return report


def reconcile_sims(
    nb: NetBoxClient,
    fs: FreshserviceClient,
    dry_run: bool = True,
    only_with_ip: bool = True,
    excluded_ids: Optional[Set[int]] = None,
    sync_cmdb_relationships: bool = False,
) -> SimsSyncReport:
    """Importa y reconcilia de forma idempotente líneas 4G de Freshservice hacia sim_card en NetBox."""
    excluded = excluded_ids if excluded_ids is not None else EXCLUDED_FS_ASSET_IDS
    report = SimsSyncReport(dry_run=dry_run, only_with_ip=only_with_ip)

    fs_assets = fs.get_assets_by_type(FS_TYPE_4G_FIXED_IP, include_type_fields=True)
    report.total_fs_assets = len(fs_assets)

    fs_locs = {int(loc["id"]): loc["name"] for loc in fs.get_locations()}
    providers_by_slug = {p["slug"]: p["id"] for p in nb.get_all("circuits/providers")}

    site_by_fs_loc: Dict[int, Dict[str, Any]] = {}
    for s in nb.get_all("dcim/sites"):
        fid = (s.get("custom_fields") or {}).get("freshservice_location_id")
        if fid is not None:
            site_by_fs_loc[int(fid)] = s

    nb_ip_by_addr: Dict[str, Dict[str, Any]] = {}
    nb_ip_by_id: Dict[int, Dict[str, Any]] = {}
    for ip_obj in nb.get_all("ipam/ip-addresses"):
        nb_ip_by_id[int(ip_obj["id"])] = ip_obj
        addr = str(ip_obj.get("address") or "").split("/")[0]
        if addr and addr not in nb_ip_by_addr:
            nb_ip_by_addr[addr] = ip_obj

    existing_sims = nb.get_all("plugins/custom-objects/sim-cards")
    sim_by_fs_id: Dict[int, Dict[str, Any]] = {
        int(s["freshservice_asset_id"]): s
        for s in existing_sims
        if s.get("freshservice_asset_id") is not None
    }
    sim_by_iccid: Dict[str, Dict[str, Any]] = {
        str(s.get("iccid") or "").strip(): s
        for s in existing_sims
        if s.get("iccid")
    }

    active_assets: List[Dict[str, Any]] = []
    for asset in fs_assets:
        did = int(asset["display_id"])
        if did in excluded:
            report.excluded_duplicates.append(did)
            continue
        active_assets.append(asset)

    iccid_counts = Counter(
        normalize_iccid((a.get("type_fields") or {}).get(FS_FIELD_SIM))
        for a in active_assets
    )
    colliding_iccids = {k for k, v in iccid_counts.items() if k and v > 1}

    seen_fs_ids: Set[int] = set()
    for asset in active_assets:
        did = int(asset["display_id"])
        tf = asset.get("type_fields") or {}

        cidr = normalize_ipv4_host(tf.get(FS_FIELD_FIXED_IP))
        if only_with_ip and not cidr:
            report.skipped_without_ip += 1
            continue

        seen_fs_ids.add(did)
        msisdn = normalize_msisdn(asset.get("name", ""))
        iccid, iccid_note = resolve_iccid_for_asset(
            tf.get(FS_FIELD_SIM), did, colliding_iccids
        )
        if iccid_note:
            report.iccid_anomalies.append(
                {"fs_display_id": did, "msisdn": msisdn, "iccid": iccid, "note": iccid_note}
            )

        loc_id = asset.get("location_id")
        site_id: Optional[int] = None
        unmapped_loc_note: Optional[str] = None
        if loc_id is not None:
            matched_site = site_by_fs_loc.get(int(loc_id))
            if matched_site:
                site_id = int(matched_site["id"])
            else:
                loc_name = fs_locs.get(int(loc_id), f"ID {loc_id}")
                unmapped_loc_note = f"Ubicación FS sin Site en NetBox: {loc_name}"
                report.unmapped_locations.append(
                    {"fs_display_id": did, "msisdn": msisdn, "location_fs": loc_name}
                )

        sim_status = map_fs_sim_status(tf.get(FS_FIELD_STATE_LINE))
        provider_id = resolve_provider_id(tf.get(FS_FIELD_PROVIDER), providers_by_slug)
        tariff = str(tf.get(FS_FIELD_TARIFF) or "").strip()

        existing_sim = sim_by_fs_id.get(did) or sim_by_iccid.get(iccid)
        if existing_sim:
            sim_id = int(existing_sim["id"])
            ip_id: Optional[int] = _extract_rel_id(existing_sim.get("ip_address"))
            if cidr:
                ip_id = _ensure_ip_for_sim(
                    nb, nb_ip_by_addr, cidr, sim_status, msisdn, did, dry_run, report
                )

            patch_payload: Dict[str, Any] = {}
            if str(existing_sim.get("iccid") or "") != iccid:
                patch_payload["iccid"] = iccid
            if str(existing_sim.get("msisdn") or "") != msisdn:
                patch_payload["msisdn"] = msisdn
            if _extract_status_val(existing_sim.get("status")) != sim_status:
                patch_payload["status"] = sim_status
            if str(existing_sim.get("tariff") or "") != tariff:
                patch_payload["tariff"] = tariff
            if _extract_rel_id(existing_sim.get("operator")) != provider_id and provider_id is not None:
                patch_payload["operator"] = provider_id
            if site_id is not None and _extract_rel_id(existing_sim.get("site")) != site_id:
                patch_payload["site"] = site_id
            if ip_id is not None and ip_id > 0 and _extract_rel_id(existing_sim.get("ip_address")) != ip_id:
                patch_payload["ip_address"] = ip_id
            if existing_sim.get("freshservice_asset_id") != did:
                patch_payload["freshservice_asset_id"] = did

            if patch_payload:
                if not dry_run:
                    try:
                        nb.patch("plugins/custom-objects/sim-cards", sim_id, patch_payload)
                    except Exception as exc:
                        report.errors.append(f"PATCH SIM {sim_id} (ASSET-{did}): {exc}")
                        continue
                report.sims_updated.append(
                    {
                        "fs_display_id": did,
                        "nb_id": sim_id,
                        "msisdn": msisdn,
                        "changed_fields": list(patch_payload.keys()),
                    }
                )
            else:
                report.sims_existing.append(
                    {"fs_display_id": did, "nb_id": sim_id, "iccid": iccid, "msisdn": msisdn}
                )
            continue

        ip_id_new: Optional[int] = None
        if cidr:
            ip_id_new = _ensure_ip_for_sim(
                nb, nb_ip_by_addr, cidr, sim_status, msisdn, did, dry_run, report
            )

        comment_parts = [f"Importada desde Freshservice ASSET-{did} (PIN/PUK omitidos por seguridad)."]
        if unmapped_loc_note:
            comment_parts.append(unmapped_loc_note)
        if iccid_note:
            comment_parts.append(iccid_note)
        fs_desc = clean_html_description(asset.get("description"))
        if fs_desc:
            comment_parts.append(f"FS desc: {fs_desc}")

        if dry_run:
            report.sims_created.append(
                {
                    "fs_display_id": did,
                    "iccid": iccid,
                    "msisdn": msisdn,
                    "status": sim_status,
                    "site_id": site_id,
                    "ip": cidr,
                }
            )
            continue

        payload: Dict[str, Any] = {
            "iccid": iccid,
            "msisdn": msisdn,
            "status": sim_status,
            "freshservice_asset_id": did,
            "tariff": tariff,
            "comments": "\n".join(comment_parts),
        }
        if provider_id is not None:
            payload["operator"] = provider_id
        if site_id is not None:
            payload["site"] = site_id
        if ip_id_new is not None and ip_id_new > 0:
            payload["ip_address"] = ip_id_new

        try:
            created_sim = nb.post("plugins/custom-objects/sim-cards", payload)
            sim_by_fs_id[did] = created_sim
            sim_by_iccid[iccid] = created_sim
            report.sims_created.append(
                {
                    "fs_display_id": did,
                    "nb_id": created_sim["id"],
                    "iccid": iccid,
                    "msisdn": msisdn,
                    "status": sim_status,
                }
            )
        except Exception as exc:
            report.errors.append(f"ASSET-{did} ({msisdn}): {exc}")

    # Detección de bajas: SIMs en NetBox con freshservice_asset_id ausentes en Freshservice
    for fid, sim in sorted(sim_by_fs_id.items()):
        if fid in seen_fs_ids or fid in excluded:
            continue
        cur_status = _extract_status_val(sim.get("status"))
        if cur_status == "retired":
            continue
        sim_id = int(sim["id"])
        if not dry_run:
            nb.patch("plugins/custom-objects/sim-cards", sim_id, {"status": "retired"})
            ip_rel_id = _extract_rel_id(sim.get("ip_address"))
            if ip_rel_id and ip_rel_id in nb_ip_by_id:
                ip_obj = nb_ip_by_id[ip_rel_id]
                if str(ip_obj.get("address", "")).endswith("/32") and _extract_status_val(ip_obj.get("status")) != "deprecated":
                    nb.patch("ipam/ip-addresses", ip_rel_id, {"status": "deprecated"})
        report.sims_retired.append(
            {
                "fs_display_id": fid,
                "nb_id": sim_id,
                "msisdn": sim.get("msisdn"),
                "previous_status": cur_status,
            }
        )

    if sync_cmdb_relationships:
        reconcile_cmdb_relationships(nb=nb, fs=fs, dry_run=dry_run, report=report)

    return report
